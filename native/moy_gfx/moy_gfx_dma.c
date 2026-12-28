// moy_gfx_dma: moy_gfx_dma.h has the design.

#include "moy_gfx_dma.h"

#include <string.h>

#include "moy_canvas.h"
#include "moy_gfx_kernels.h"
#include "moy_platform.h"

#if defined(MOY_ON_BOARD) && CONFIG_IDF_TARGET_ESP32S3

#include "esp_cache.h"
#include "esp_memory_utils.h"
#include "esp_private/gdma.h"
#include "soc/gdma_channel.h"
#include "hal/dma_types.h"

#include "moy_kmem.h"

#define BLOCK 64u               // the PSRAM burst, two cache lines
#define PIECE 4032u             // one descriptor's bytes, whole blocks
#define ROW 512u                // the fill's source
#define LEAST (16u * BLOCK)     // below it a CPU fill is as fast
#define TIMEOUT_US 20000        // ten times a 320x240 canvas's fill

static gdma_channel_handle_t s_tx, s_rx;
static uint32_t *s_row;                 // ROW bytes of the colour
static dma_descriptor_align4_t *s_in;   // the destination's descriptors
static dma_descriptor_align4_t *s_out;  // the source's
static size_t s_cap;                    // of each, in pieces
static bool s_dead;                     // the engine did not finish once
static bool s_fly;
static bool s_lost;                     // a copy another call landed did not finish
static volatile dma_descriptor_align4_t *s_last;
static int64_t s_t0;
static uint16_t *s_fill_at;             // the fill in flight, for its CPU redo
static size_t s_fill_n;
static uint16_t s_fill_color;

static void vacate(void);

// THE NUMBER A MEMORY-TO-MEMORY PAIR GOES BY is a peripheral's, on an S3, and
// that peripheral's own channel is then refused; the SPI driver does not look
// at the refusal, and its bus moves nothing. The IDF calls free every number no
// channel has yet, which at the boot is SPI2's, the speaker's and AES's. So the
// ones given out here and to the IDF's async memcpy (native/moy_flush/moy_fold.c)
// are those of peripherals whose DMA no board of ours uses
// (micropython.cmake links with --wrap).
#define UNUSED_IDS ((1u << SOC_GDMA_TRIG_PERIPH_UHCI0) | (1u << SOC_GDMA_TRIG_PERIPH_ADC0) \
                    | (1u << SOC_GDMA_TRIG_PERIPH_RMT0))

esp_err_t __real_gdma_get_free_m2m_trig_id_mask(gdma_channel_handle_t chan, uint32_t *mask);
esp_err_t __wrap_gdma_get_free_m2m_trig_id_mask(gdma_channel_handle_t chan, uint32_t *mask) {
    esp_err_t err = __real_gdma_get_free_m2m_trig_id_mask(chan, mask);
    if (err == ESP_OK) {
        *mask &= UNUSED_IDS;
    }
    return err;
}

static bool pair(void) {
    if (s_rx != NULL) {
        return true;
    }
    if (s_dead) {
        return false;
    }
    gdma_channel_handle_t tx = NULL, rx = NULL;
    gdma_channel_alloc_config_t tc = {
        .flags.reserve_sibling = 1,
        .direction = GDMA_CHANNEL_DIRECTION_TX,
    };
    if (gdma_new_ahb_channel(&tc, &tx) != ESP_OK) {
        s_dead = true;
        return false;
    }
    gdma_channel_alloc_config_t rc = {
        .direction = GDMA_CHANNEL_DIRECTION_RX,
        .sibling_chan = tx,
    };
    uint32_t ids = 0;
    gdma_trigger_t on = GDMA_MAKE_TRIGGER(GDMA_TRIG_PERIPH_M2M, 0);
    // The source's owner bits stay as written: the fill's row is read again
    // and again through one descriptor.
    gdma_strategy_config_t st = {.eof_till_data_popped = true};
    gdma_transfer_config_t tr = {.max_data_burst_size = BLOCK, .access_ext_mem = true};
    bool ok = gdma_new_ahb_channel(&rc, &rx) == ESP_OK
        && gdma_get_free_m2m_trig_id_mask(tx, &ids) == ESP_OK && ids != 0;
    if (ok) {
        on.instance_id = __builtin_ctz(ids);
        ok = gdma_connect(rx, on) == ESP_OK && gdma_connect(tx, on) == ESP_OK
            && gdma_apply_strategy(tx, &st) == ESP_OK && gdma_apply_strategy(rx, &st) == ESP_OK
            && gdma_config_transfer(tx, &tr) == ESP_OK && gdma_config_transfer(rx, &tr) == ESP_OK;
    }
    if (!ok) {
        if (rx != NULL) {
            gdma_disconnect(rx);
            gdma_del_channel(rx);
        }
        gdma_disconnect(tx);
        gdma_del_channel(tx);
        s_dead = true;
        return false;
    }
    s_tx = tx;
    s_rx = rx;
    return true;
}

// Room for `n` descriptors on each side; the row's comes with the first.
static bool room(size_t n) {
    if (s_row == NULL) {
        uint8_t *p = moy_kalloc(ROW + BLOCK, MOY_LIFE_KEPT,
                                MOY_KMEM_INTERNAL | MOY_KMEM_DMA | MOY_KMEM_ZERO);
        if (p == NULL) {
            return false;
        }
        s_row = (uint32_t *)(((uintptr_t)p + BLOCK - 1u) & ~(uintptr_t)(BLOCK - 1u));
    }
    if (n <= s_cap) {
        return true;
    }
    dma_descriptor_align4_t *d = moy_kalloc(2u * n * sizeof(*d), MOY_LIFE_KEPT,
                                            MOY_KMEM_INTERNAL | MOY_KMEM_DMA);
    if (d == NULL) {
        return false;
    }
    moy_kfree(s_in);
    s_in = d;
    s_out = d + n;
    s_cap = n;
    return true;
}

void moy_gfx_dma_reserve(size_t npix) {
    if (pair()) {
        (void)room((npix * 2u + PIECE - 1u) / PIECE);
    }
}

static size_t chain(dma_descriptor_align4_t *d, const uint8_t *at, size_t n, bool in) {
    size_t k = 0;
    while (n > 0) {
        size_t z = n < PIECE ? n : PIECE;
        n -= z;
        d[k] = (dma_descriptor_align4_t){
            .dw0 = {.size = z, .length = in ? 0 : z, .suc_eof = !in && n == 0, .owner = 1},
            .buffer = (void *)at,
            .next = n > 0 ? &d[k + 1] : NULL,
        };
        at += z;
        k++;
    }
    return k;
}

// The destination's descriptors over `n` bytes, and both engines let go.
static void go(uint8_t *dst, size_t n) {
    size_t k = chain(s_in, dst, n, true);
    s_last = &s_in[k - 1];
    esp_cache_msync(dst, n, ESP_CACHE_MSYNC_FLAG_DIR_M2C);
    gdma_reset(s_rx);
    gdma_reset(s_tx);
    s_t0 = moy_now_us();
    s_fly = true;
    gdma_start(s_rx, (intptr_t)s_in);
    gdma_start(s_tx, (intptr_t)s_out);
}

static void land_fill(void) {
    moy_gfx_dma_land();
}

bool moy_gfx_dma_fill(uint16_t *dst, size_t npix, uint16_t color) {
    vacate();
    uint8_t *a = (uint8_t *)(((uintptr_t)dst + BLOCK - 1u) & ~(uintptr_t)(BLOCK - 1u));
    uint8_t *b = (uint8_t *)((uintptr_t)(dst + npix) & ~(uintptr_t)(BLOCK - 1u));
    if (b < a + LEAST || !esp_ptr_external_ram(dst) || !pair()) {
        return false;
    }
    size_t n = (size_t)(b - a);
    if (!room((n + PIECE - 1u) / PIECE)) {
        return false;
    }
    mg_fill_run(dst, (size_t)((uint16_t *)a - dst), color);
    mg_fill_run((uint16_t *)b, (size_t)(dst + npix - (uint16_t *)b), color);
    if (s_fill_color != color) {             // the row starts zeroed, as this does
        mg_fill_run((uint16_t *)s_row, ROW / 2u, color);
    }
    s_out[0] = (dma_descriptor_align4_t){
        .dw0 = {.size = ROW, .length = ROW, .owner = 1}, .buffer = s_row, .next = &s_out[0]};
    s_fill_at = (uint16_t *)a;
    s_fill_n = n / 2u;
    s_fill_color = color;
    moy_fill_land = land_fill;
    moy_fill_flying = true;
    go(a, n);
    return true;
}

bool moy_gfx_dma_copy(uint16_t *dst, const uint16_t *src, size_t npix) {
    vacate();
    if (((uintptr_t)dst ^ (uintptr_t)src) & (BLOCK - 1u)) {
        return false;
    }
    uint8_t *a = (uint8_t *)(((uintptr_t)dst + BLOCK - 1u) & ~(uintptr_t)(BLOCK - 1u));
    uint8_t *b = (uint8_t *)((uintptr_t)(dst + npix) & ~(uintptr_t)(BLOCK - 1u));
    if (b < a + LEAST || !esp_ptr_external_ram(dst) || !esp_ptr_external_ram(src) || !pair()) {
        return false;
    }
    size_t n = (size_t)(b - a);
    if (!room((n + PIECE - 1u) / PIECE)) {
        return false;
    }
    size_t head = (size_t)((uint16_t *)a - dst);
    memcpy(dst, src, head * 2u);
    memcpy(b, src + head + n / 2u, (npix - head) * 2u - n);
    esp_cache_msync((void *)(src + head), n, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
    chain(s_out, (const uint8_t *)(src + head), n, false);
    go(a, n);
    return true;
}

// Before the pair is used again: a copy that did not finish is still told to
// the caller that lands it.
static void vacate(void) {
    s_lost = !moy_gfx_dma_land();
}

bool moy_gfx_dma_land(void) {
    if (!s_fly) {
        bool lost = s_lost;
        s_lost = false;
        return !lost;
    }
    while (s_last->dw0.owner && moy_now_us() - s_t0 < TIMEOUT_US) {
    }
    bool ok = !s_last->dw0.owner;
    gdma_stop(s_tx);
    gdma_stop(s_rx);
    s_fly = false;
    s_dead = s_dead || !ok;
    if (s_dead) {
        gdma_disconnect(s_rx);
        gdma_del_channel(s_rx);
        gdma_disconnect(s_tx);
        gdma_del_channel(s_tx);
        s_rx = s_tx = NULL;
    }
    if (moy_fill_flying) {
        moy_fill_flying = false;
        if (!ok) {
            mg_fill_run(s_fill_at, s_fill_n, s_fill_color);
            return true;
        }
    }
    return ok;
}

#else

// No engine here: every fill and copy is the caller's. moy_gfx_dma_defer turns
// on one for the tests that begins a fill and writes nothing before it is
// landed, the latest an S3's may be: a path past the door shows.
static bool s_defer;
static struct { uint16_t *at; size_t n; uint16_t color; } s_due;

void moy_gfx_dma_defer(bool on) {
    moy_gfx_dma_land();
    s_defer = on;
}

void moy_gfx_dma_reserve(size_t npix) {
    (void)npix;
}

static void land_fill(void) {
    moy_gfx_dma_land();
}

bool moy_gfx_dma_fill(uint16_t *dst, size_t npix, uint16_t color) {
    moy_gfx_dma_land();
    if (!s_defer) {
        return false;
    }
    s_due.at = dst;
    s_due.n = npix;
    s_due.color = color;
    moy_fill_land = land_fill;
    moy_fill_flying = true;
    return true;
}

bool moy_gfx_dma_copy(uint16_t *dst, const uint16_t *src, size_t npix) {
    (void)dst; (void)src; (void)npix;
    return false;
}

bool moy_gfx_dma_land(void) {
    if (moy_fill_flying) {
        moy_fill_flying = false;
        mg_fill_run(s_due.at, s_due.n, s_due.color);
    }
    return true;
}

#endif
