// moy_rows565 (moy_rows565.h): the P4s'.
//
// THE ORDER. The rows of `src` are written back, so the DMA reads what the
// CPU drew; `dst`'s lines are dropped before it, so none is written over the
// DMA's words later, and after it, so the CPU reads those.
//
// THE LISTS. A picture's rows are a list of the read side, an item a row, and
// its words one of the write side. Making one writes each item through the
// uncached side of PSRAM, so the last few stay: a game turns between two
// places of its video memory and a module between its few pictures.
#include "moy_rows565.h"

#include <errno.h>
#include <stdatomic.h>
#include <string.h>

#include "driver/bitscrambler.h"
#include "esp_cache.h"
#include "esp_err.h"
#include "esp_private/bitscrambler.h"
#include "esp_private/gdma.h"
#include "esp_private/gdma_link.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "hal/bitscrambler_ll.h"

#include "moy_l2.h"

// Made by ESP-IDF's tools/bsasm.py of (two pixels a step, the unset bits 0):
//   cfg prefetch true
//   cfg eof_on upstream
//   cfg trailing_bytes 8
//   loop:
//     set 0..4 10..14, set 6..10 5..9, set 11..15 0..4,
//     set 16..20 26..30, set 22..26 21..25, set 27..31 16..20,
//     read 32, write 32, jmp loop
static const uint32_t PROGRAM[] = {
    0x01030001, 0x01020000, 0x00010040, 0xe1a3058a, 0x070c16f0, 0x10100244,
    0x0d9a080c, 0x56f1e3a7, 0x064c172c, 0x284c9112, 0x3c01005f, 0x00000000,
};

#define KEPT 4                          // lists a side
#define WAIT pdMS_TO_TICKS(50)
#define SPAN 3968u                      // an item's most bytes: whole bursts
#define WROTE ((MOY_ROWS565_W * MOY_ROWS565_H_MAX * 2u + SPAN - 1u) / SPAN)

typedef struct {
    gdma_link_list_handle_t list;
    uintptr_t at;
    size_t pitch, w, h;
    uint32_t used;                      // 0: nothing mounted
} kept_t;

static struct {
    bitscrambler_handle_t bits, back;
    gdma_channel_handle_t out, in;      // PSRAM's read side, and its write side
    kept_t from[KEPT], to[KEPT];
    uint32_t clock, pid;
    bool ready, dead;                   // dead: a run did not end
} s;
static SemaphoreHandle_t s_done;        // given as a run's last word is written
static atomic_flag s_busy = ATOMIC_FLAG_INIT;

static bool ended(gdma_channel_handle_t chan, gdma_event_data_t *event, void *ctx) {
    (void)chan;
    (void)event;
    (void)ctx;
    BaseType_t woken = pdFALSE;
    xSemaphoreGiveFromISR(s_done, &woken);
    return woken == pdTRUE;
}

static void give_back(void) {
    gdma_channel_handle_t chans[] = {s.in, s.out};
    for (int i = 0; i < 2; i++) {
        if (chans[i] != NULL) {
            gdma_disconnect(chans[i]);
            gdma_del_channel(chans[i]);
        }
    }
    for (int i = 0; i < KEPT; i++) {
        if (s.from[i].list != NULL) {
            gdma_del_link_list(s.from[i].list);
        }
        if (s.to[i].list != NULL) {
            gdma_del_link_list(s.to[i].list);
        }
    }
    if (s.ready) {
        bitscrambler_ll_enable_loopback(BITSCRAMBLER_LL_GET_HW(0), false);
        bitscrambler_disable(s.bits);
    }
    if (s.bits != NULL) {
        bitscrambler_free(s.bits);
    }
    if (s.back != NULL) {
        bitscrambler_free(s.back);
    }
    bool dead = s.dead;
    memset(&s, 0, sizeof s);
    s.dead = dead;
}

#define TRY(x) do { if ((x) != ESP_OK) return false; } while (0)

static bool lists(kept_t *kept, uint32_t items) {
    const gdma_link_list_config_t cfg = {.num_items = items, .item_alignment = 8,
                                         .flags = {.items_in_ext_mem = 1}};
    for (int i = 0; i < KEPT; i++) {
        TRY(gdma_new_link_list(&cfg, &kept[i].list));
    }
    return true;
}

// The BitScrambler's loop is LCD_CAM's, which no board of ours has a use for:
// both channels and both its ends are on that trigger.
static bool take(void) {
    const bitscrambler_config_t bits = {.dir = BITSCRAMBLER_DIR_TX, .attach_to = SOC_BITSCRAMBLER_ATTACH_LCD_CAM};
    const bitscrambler_config_t back = {.dir = BITSCRAMBLER_DIR_RX, .attach_to = SOC_BITSCRAMBLER_ATTACH_LCD_CAM};
    static StaticSemaphore_t done;
    if (s_done == NULL) {
        s_done = xSemaphoreCreateBinaryStatic(&done);
    }
    TRY(bitscrambler_new(&bits, &s.bits));
    TRY(bitscrambler_new(&back, &s.back));
    TRY(bitscrambler_load_program(s.bits, PROGRAM));
    const gdma_channel_alloc_config_t out = {.direction = GDMA_CHANNEL_DIRECTION_TX, .flags.reserve_sibling = 1};
    TRY(gdma_new_axi_channel(&out, &s.out));
    const gdma_channel_alloc_config_t in = {.direction = GDMA_CHANNEL_DIRECTION_RX, .sibling_chan = s.out};
    TRY(gdma_new_axi_channel(&in, &s.in));
    TRY(gdma_connect(s.out, GDMA_MAKE_TRIGGER(GDMA_TRIG_PERIPH_LCD, 0)));
    TRY(gdma_connect(s.in, GDMA_MAKE_TRIGGER(GDMA_TRIG_PERIPH_LCD, 0)));
    const gdma_strategy_config_t how = {.auto_update_desc = false, .owner_check = false, .eof_till_data_popped = true};
    TRY(gdma_apply_strategy(s.out, &how));
    TRY(gdma_apply_strategy(s.in, &how));
    const gdma_transfer_config_t move = {.max_data_burst_size = 128, .access_ext_mem = true};
    TRY(gdma_config_transfer(s.out, &move));
    TRY(gdma_config_transfer(s.in, &move));
    gdma_rx_event_callbacks_t on = {.on_recv_eof = ended};
    TRY(gdma_register_rx_event_callbacks(s.in, &on, NULL));
    if (!lists(s.from, MOY_ROWS565_H_MAX) || !lists(s.to, WROTE)) {
        return false;
    }
    TRY(bitscrambler_enable(s.bits));
    bitscrambler_ll_select_peripheral(BITSCRAMBLER_LL_GET_HW(0), BITSCRAMBLER_DIR_RX, SOC_BITSCRAMBLER_ATTACH_LCD_CAM);
    bitscrambler_ll_enable_loopback(BITSCRAMBLER_LL_GET_HW(0), true);
    s.ready = true;
    return true;
}

// The list kept for this place, or the oldest, `*made` false: to be mounted.
static kept_t *kept(kept_t *all, uintptr_t at, size_t pitch, size_t w, size_t h, bool *made) {
    kept_t *old = all;
    for (int i = 0; i < KEPT; i++) {
        kept_t *k = all + i;
        if (k->used != 0 && k->at == at && k->pitch == pitch && k->w == w && k->h == h) {
            k->used = ++s.clock;
            *made = true;
            return k;
        }
        if (k->used < old->used) {
            old = k;
        }
    }
    *old = (kept_t){old->list, at, pitch, w, h, 0};
    *made = false;
    return old;
}

static bool run(uint8_t *dst, size_t bytes, const uint8_t *src, size_t pitch, size_t row, size_t h) {
    bool made;
    kept_t *from = kept(s.from, (uintptr_t)src, pitch, row, h, &made);
    if (!made) {
        for (size_t i = 0; i < h; i++) {
            const gdma_buffer_mount_config_t one = {
                .buffer = (void *)(src + i * pitch), .buffer_alignment = 1, .length = row,
                .flags = {.mark_eof = i + 1u == h, .bypass_buffer_align_check = 1,
                          .mark_final = i + 1u == h ? GDMA_FINAL_LINK_TO_NULL : GDMA_FINAL_LINK_TO_DEFAULT}};
            TRY(gdma_link_mount_buffers(from->list, (int)i, &one, 1, NULL));
        }
        from->used = ++s.clock;
    }
    kept_t *to = kept(s.to, (uintptr_t)dst, 0, bytes, 0, &made);
    if (!made) {
        const gdma_buffer_mount_config_t whole = {
            .buffer = dst, .buffer_alignment = 128, .length = bytes,
            .flags = {.bypass_buffer_align_check = 1, .mark_final = GDMA_FINAL_LINK_TO_NULL}};
        TRY(gdma_link_mount_buffers(to->list, 0, &whole, 1, NULL));
        to->used = ++s.clock;
    }
    TRY(gdma_reset(s.in));
    TRY(gdma_reset(s.out));
    TRY(bitscrambler_reset(s.bits));
    xSemaphoreTake(s_done, 0);
    bool ok = gdma_start(s.in, gdma_link_get_head_addr(to->list)) == ESP_OK
              && gdma_start(s.out, gdma_link_get_head_addr(from->list)) == ESP_OK
              && bitscrambler_start(s.bits) == ESP_OK && xSemaphoreTake(s_done, WAIT) == pdTRUE;
    if (!ok) {                          // whatever it still writes, it writes no more
        gdma_stop(s.out);
        gdma_stop(s.in);
        gdma_reset(s.out);
        gdma_reset(s.in);
        s.dead = true;                  // its end may yet be told, as a later run's
    }
    return ok;
}

int moy_rows565(uint32_t pid, void *dst, size_t room, const void *src, size_t pitch, int w, int h) {
    if (w < 2 || w > MOY_ROWS565_W || (w & 1) || h < 1 || h > MOY_ROWS565_H_MAX || (pitch & 1) || ((uintptr_t)src & 1)
        || pitch < (size_t)w * 2u || pitch > 65536u || ((uintptr_t)dst | room) & (MOY_L2_GAME_LINE - 1)) {
        return -EINVAL;
    }
    size_t row = (size_t)w * 2u, bytes = row * (size_t)h;
    size_t lines = (bytes + MOY_L2_GAME_LINE - 1u) & ~(size_t)(MOY_L2_GAME_LINE - 1);
    if (lines > room) {
        return -EINVAL;
    }
    if (atomic_flag_test_and_set(&s_busy)) {
        return -EBUSY;
    }
    int r = -EIO;
    s.pid = pid;
    if (!s.dead) {
        if (!s.ready && !take()) {
            give_back();
            s.dead = true;
        }
        if (s.ready
            && esp_cache_msync((void *)src, pitch * ((size_t)h - 1u) + row,
                               ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED) == ESP_OK
            && esp_cache_msync(dst, lines, ESP_CACHE_MSYNC_FLAG_DIR_M2C) == ESP_OK
            && run(dst, bytes, src, pitch, row, (size_t)h)
            && esp_cache_msync(dst, lines, ESP_CACHE_MSYNC_FLAG_DIR_M2C) == ESP_OK) {
            r = 0;
        }
    }
    atomic_flag_clear(&s_busy);
    return r;
}

void moy_rows565_free(uint32_t pid) {
    if (atomic_flag_test_and_set(&s_busy)) {
        return;
    }
    if (s.ready && s.pid == pid) {
        give_back();
    }
    atomic_flag_clear(&s_busy);
}
