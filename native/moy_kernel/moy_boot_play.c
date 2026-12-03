// moy_boot_play: the boot animation's task and its chime. moy_boot.h's THE BOOT
// ANIMATION has the design.

#include "moy_kernel_int.h"

#include <string.h>

#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "moy_boot.h"
#include "moy_boot_anim.h"
#include "moy_chime.h"
#include "moy_kmem.h"
#include "moy_tasks.h"

// The mix the chime plays through, where the image has it. Where it has
// none, its functions resolve NULL (the weak names below) and the chime never
// starts, so the type and the state only let this file compile.
#if !__has_include("moy_aud.h")
typedef void (*moy_aud_bg_fn)(int16_t *out, int n, int console, int duck);
#define MOY_AUD_OUT_RUNNING 1
#endif
#if __has_include("moy_aud.h")
#include "moy_aud.h"
#else
void moy_aud_bg(moy_aud_bg_fn fn);
void moy_aud_bg_end(moy_aud_bg_fn fn);
void moy_aud_volume(int level);
int moy_aud_out_start(void);
int moy_aud_out_rate(void);
int moy_aud_out_channels(void);
int moy_aud_out_lead_ms(void);
bool moy_aud_out_clock(uint32_t *frame, int64_t *heard_us);
uint32_t moy_aud_rendered(void);
#endif
#pragma weak moy_aud_bg
#pragma weak moy_aud_bg_end
#pragma weak moy_aud_volume
#pragma weak moy_aud_out_start
#pragma weak moy_aud_out_rate
#pragma weak moy_aud_out_channels
#pragma weak moy_aud_out_lead_ms
#pragma weak moy_aud_out_clock
#pragma weak moy_aud_rendered

#if defined(MOY_KERNEL_PANEL) && MOY_KERNEL_BOOT_PLAY

// A board with no panel (the headless Zeros) stages no moy_gfx.
#include "moy_scr.h"

#ifndef MOY_BOOT_PLAY_SCAN
#define MOY_BOOT_PLAY_SCAN 0
#endif
#if MOY_BOOT_PLAY_SCAN
#include "driver/ppa.h"
#include "esp_async_memcpy.h"
#include "esp_cache.h"
// The band's alignment: a whole number of cache lines, which the DMA's
// writes into the cached scan buffer need.
#define BAND_ALIGN 128
#else
// A band's columns are summed in pieces of SPAN pixels, each piece's sum kept
// to ship of a band only the run of pieces that changed since the frame
// before, and nothing of a band that did not.
#define SPAN 32
#define BAND_ALIGN 4
void moy_store_lock(void);
void moy_store_unlock(void);
#endif
#ifndef MOY_BOOT_PLAY_FPS
#define MOY_BOOT_PLAY_FPS 30
#endif
#define PERIOD_US (1000000u / MOY_BOOT_PLAY_FPS)
// The band a frame is drawn through (moy_scr.h): internal SRAM, so the
// frame's overdraw never reaches PSRAM, which the VM booting beside it
// lives in; each row is copied out once.
#define BAND_ROWS 16
#if !MOY_BOOT_PLAY_SCAN
_Static_assert(SPAN % 8 == 0 && BAND_ROWS % 8 == 0
               && MOY_KERNEL_PANEL_W % 8 == 0 && MOY_KERNEL_PANEL_H % 8 == 0,
               "a band's every edge on the 8-pixel grid MOY_KERNEL_PANEL(band) takes");
#endif
#define BAND_AT(p) ((uint16_t *)(((uintptr_t)(p) + BAND_ALIGN - 1u) & ~(uintptr_t)(BAND_ALIGN - 1u)))

typedef struct {
    moy_rgeom_t g;
    const uint16_t *pal;
    uint16_t *buf[2];               // a scanning panel's two frames
    void *band;                     // internal SRAM the DMA reaches; the band
                                    // is its first BAND_ALIGN boundary (over
                                    // a bus, in the glass's slot)
    #if MOY_BOOT_PLAY_SCAN
    async_memcpy_handle_t mcp;      // the band's copy into the scan buffer
    // A turned screen's: two bands, one drawn while the PPA turns the other
    // into the scan buffer.
    void *band2;
    uint16_t *bands[2];
    ppa_client_handle_t srm;
    volatile bool turning[2];
    #else
    int slots, slot_used;           // the glass's slots taken, of the last its bytes
    uint32_t *sum;                  // each band's pieces' sums, as last shipped
    int spans;                      // pieces a band row has
    bool shipped;                   // every band has been, once
    uint32_t skipped;               // bands that did not change, not shipped
    uint32_t px_sent;               // pixels shipped
    #endif
    TaskHandle_t task, starter;
    esp_timer_handle_t tick;
    int64_t t0_us;
    volatile bool started, lit;
    moy_boot_play_stats_t st;
    // The chime, mixed on the speaker's feeder task.
    moy_chime_t chime;
    int ch, rate;
    volatile bool chime_on, chime_over;
    volatile bool at_set;
    volatile uint32_t at_frame;     // the output frame its first sample is
    // The picture's lead: how long after its draw starts a frame is seen.
    uint32_t lead_us;
    uint32_t last_t;
} play_t;

// The player's state, a PSRAM block made at the first START boot's first
// light and kept (its figures are read after the play): a board that never
// plays keeps a pointer of internal SRAM for it, not the state.
static play_t *s_play;
#define P (*s_play)

static const uint16_t BEATS[4] = MOY_BOOT_PLAY_BEATS;

bool moy_boot_play_started(void) {
    return s_play != NULL && P.started;
}

bool moy_boot_play_stats(moy_boot_play_stats_t *out) {
    if (!moy_boot_play_started()) {
        return false;
    }
    *out = P.st;
    return true;
}

static uint32_t since_t0_us(void) {
    return (uint32_t)(moy_now_us() - P.t0_us);
}

static void tick_fn(void *arg) {
    (void)arg;
    xTaskNotifyGive(P.task);
}

// Sleep until `at_us` after the first frame; always yields the core.
static void sleep_until(uint32_t at_us) {
    uint32_t now = since_t0_us();
    uint32_t d = at_us > now ? at_us - now : 0u;
    if (P.tick == NULL || d < 200u) {
        taskYIELD();
        return;
    }
    if (esp_timer_start_once(P.tick, d) != ESP_OK) {
        vTaskDelay(1);
        return;
    }
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
}

// The mix's background stream while the chime plays (moy_aud.h): the speaker's
// feeder adds it at the console's level.
static void chime_mix(int16_t *out, int n, int console, int duck) {
    (void)duck;
    if (!P.at_set) {
        P.at_frame = moy_aud_rendered();
        P.at_set = true;
    }
    if (!moy_chime_mix(&P.chime, out, n, P.ch, console)) {
        P.chime_over = true;
    }
}

// The speaker started with the level kept for it, or not at all: whether the
// chime will play.
static bool chime_ready(void) {
    if (P.st.chime <= 0 || moy_aud_out_start == NULL || moy_aud_bg == NULL
        || moy_aud_volume == NULL) {
        return false;
    }
    moy_aud_volume(P.st.chime);
    if (moy_aud_out_start() != MOY_AUD_OUT_RUNNING) {
        return false;
    }
    P.ch = moy_aud_out_channels();
    P.rate = moy_aud_out_rate();
    moy_chime_start(&P.chime, P.rate);
    return true;
}

// When the chime's first sample is heard (moy_now_us's clock), from the
// speaker's clock (moy_aud.h): false until the mix has rendered it.
static bool chime_heard_at(int64_t *at) {
    uint32_t f;
    int64_t h;
    if (!P.chime_on || !P.at_set || P.rate <= 0 || moy_aud_out_clock == NULL
        || moy_aud_rendered == NULL || !moy_aud_out_clock(&f, &h)) {
        return false;
    }
    *at = h + (int64_t)(int32_t)(P.at_frame - f) * 1000000 / P.rate;
    return true;
}

// THE ANIMATION'S CLOCK, us: the chime's while it plays -- its first sample
// heard is MOY_BOOT_ANIM_CHIME_MS, so the frame that lands on it is the one
// on the glass when the note is heard -- else the task's own from first
// light; never backwards.
static uint32_t anim_us(void) {
    uint32_t t = since_t0_us();
    int64_t at;
    if (chime_heard_at(&at)) {
        int64_t c = (int64_t)MOY_BOOT_ANIM_CHIME_MS * 1000 + (moy_now_us() - at);
        t = c < 0 ? 0u : (uint32_t)c;
    }
    if (t < P.last_t) {
        t = P.last_t;
    }
    P.last_t = t;
    return t;
}

// A frame drawn for `t_us` was seen at `seen_us` (moy_now_us), its draw
// begun at `own_us` on the task's own clock: the first frame for each of the
// chime's notes, by either clock, against when the note was heard.
static void sync_note(uint32_t t_us, int64_t seen_us, uint32_t own_us) {
    int64_t at;
    if (!chime_heard_at(&at)) {
        return;
    }
    for (int i = 0; i < 4; i++) {
        uint32_t b = (uint32_t)BEATS[i] * 1000u;
        int64_t heard = at + (int64_t)b - (int64_t)MOY_BOOT_ANIM_CHIME_MS * 1000;
        int32_t late = (int32_t)((seen_us - heard) / 1000);
        late = late > 32767 ? 32767 : (late < -32767 ? -32767 : late);
        if (P.st.beat_ms[i] == MOY_BOOT_SYNC_NONE && t_us >= b) {
            P.st.beat_ms[i] = (int16_t)late;
        }
        if (P.st.beat_own_ms[i] == MOY_BOOT_SYNC_NONE && own_us >= b) {
            P.st.beat_own_ms[i] = (int16_t)late;
        }
    }
}

#if MOY_BOOT_PLAY_SCAN
// Until band `k`'s turn has landed; a turn that never does (100 ms) is let go.
static void turn_wait(int k) {
    int64_t until = moy_now_us() + 100000;
    while (P.turning[k] && moy_now_us() < until) {
        __asm__ __volatile__("nop");
    }
    P.turning[k] = false;
}

static void turns_wait(void) {
    turn_wait(0);
    turn_wait(1);
}
#endif

// Draw the frame at `t_ms` and put it on the glass: where the panel scans,
// into `fb`, shown and waited out (the next frame is drawn into the buffer
// this one leaves only once it has left the glass); over a bus, band by band
// as each is drawn (band_send), so no frame of it is ever whole in memory.
static void frame(uint16_t *fb, uint32_t t_ms) {
    int64_t a = moy_now_us();
    P.st.fails += (uint32_t)moy_boot_anim_frame(fb, &P.g, P.pal, t_ms);
    uint32_t us = (uint32_t)(moy_now_us() - a);
    if (us > P.st.draw_us_max) {
        P.st.draw_us_max = us;
    }
    P.st.draw_us_sum += us;
    #if MOY_BOOT_PLAY_SCAN
    turns_wait();
    (void)MOY_KERNEL_PANEL(blit)(fb, true);
    #else
    P.shipped = true;
    #endif
}

static void bufs_give(void);

#if MOY_BOOT_PLAY_SCAN
static bool band_done(async_memcpy_handle_t h, async_memcpy_event_t *e, void *arg) {
    (void)h; (void)e; (void)arg;
    BaseType_t woken = pdFALSE;
    vTaskNotifyGiveFromISR(P.task, &woken);
    return woken == pdTRUE;
}

// A drawn band into the scan buffer by the AXI DMA, which leaves the L2
// cache to the VM: a CPU copy wrote 1.2 MB through it a frame, evicting the
// booting VM's heap and code (the boot ran a second longer at 22 fps,
// 2026-12-02). The CPU's copy where the DMA refuses.
static void band_out(moy_scr_t *s, void *ctx) {
    (void)ctx;
    uint16_t *dst = s->fb + (size_t)s->y0 * (size_t)s->fb_w;
    size_t n = (size_t)(s->y1 - s->y0) * (size_t)s->w * sizeof(uint16_t);
    if (P.mcp != NULL
        && esp_cache_msync(s->px, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M) == ESP_OK
        && esp_cache_msync(dst, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_INVALIDATE) == ESP_OK
        && esp_async_memcpy(P.mcp, dst, s->px, n, band_done, NULL) == ESP_OK) {
        if (ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(100)) != 0) {
            return;
        }
        P.mcp = NULL;           // a copy that never landed: the CPU's from now on
    }
    memcpy(dst, s->px, n);
}

static bool turned(ppa_client_handle_t c, ppa_event_data_t *e, void *user) {
    (void)c; (void)e;
    *(volatile bool *)user = false;
    return false;
}

// A turned screen's drawn band into the scan buffer by the PPA, which turns
// it as it copies: its rows land as the columns (90, 270) or the rows (180)
// moy_scr's turn puts them in. The next band is drawn into the other buffer
// meanwhile, once the turn before has read it.
static void band_turn(moy_scr_t *s, void *ctx) {
    (void)ctx;
    int k = s->band == P.bands[1];
    int rows = s->y1 - s->y0;
    int bx = 0, by = 0, bh = rows;
    ppa_srm_rotation_angle_t a = PPA_SRM_ROTATION_ANGLE_180;
    if (s->rot == 90) {
        bx = s->y0;
        bh = s->w;
        a = PPA_SRM_ROTATION_ANGLE_90;
    } else if (s->rot == 270) {
        bx = s->h - s->y1;
        bh = s->w;
        a = PPA_SRM_ROTATION_ANGLE_270;
    } else {
        by = s->h - s->y1;
    }
    ppa_srm_oper_config_t op = {
        .in = {
            .buffer = s->px,
            .pic_w = (uint32_t)s->w,
            .pic_h = (uint32_t)rows,
            .block_w = (uint32_t)s->w,
            .block_h = (uint32_t)rows,
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .out = {
            .buffer = s->fb + (size_t)by * (size_t)s->fb_w,
            .buffer_size = (uint32_t)((size_t)bh * (size_t)s->fb_w * sizeof(uint16_t)),
            .pic_w = (uint32_t)s->fb_w,
            .pic_h = (uint32_t)bh,
            .block_offset_x = (uint32_t)bx,
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .rotation_angle = a,
        .scale_x = 1.0f,
        .scale_y = 1.0f,
        .alpha_update_mode = PPA_ALPHA_NO_CHANGE,
        .mode = PPA_TRANS_MODE_NON_BLOCKING,
        .user_data = (void *)&P.turning[k],
    };
    P.turning[k] = true;
    if (ppa_do_scale_rotate_mirror(P.srm, &op) != ESP_OK) {
        P.turning[k] = false;
        s->fails++;
    }
    turn_wait(k ^ 1);
    s->band = P.bands[k ^ 1];
}
#endif

#if !MOY_BOOT_PLAY_SCAN
// A drawn band onto the glass, straight from the band: the frame never
// touches PSRAM, which the VM booting beside it lives in. Of a band only the
// run of SPAN-pixel pieces whose sums moved since the frame before is
// shipped, packed in place, and nothing of one that did not move, which
// leaves the bus, shared with the card the VM reads, to the card.
static void band_send(moy_scr_t *s, void *ctx) {
    (void)ctx;
    int rows = s->y1 - s->y0;
    int w = s->w;
    uint32_t *was = P.sum + (size_t)(s->y0 / s->band_rows) * (size_t)P.spans;
    uint32_t now[512 / SPAN];
    for (int c = 0; c < P.spans; c++) {
        now[c] = 2166136261u;
    }
    for (int r = 0; r < rows; r++) {
        const uint32_t *row = (const uint32_t *)(s->px + (size_t)r * (size_t)w);
        for (int c = 0; c < P.spans; c++) {
            uint32_t h = now[c];
            int i1 = (c + 1) * SPAN < w ? (c + 1) * SPAN / 2 : w / 2;
            for (int i = c * SPAN / 2; i < i1; i++) {
                h = (h ^ row[i]) * 16777619u;
            }
            now[c] = h;
        }
    }
    int c0 = 0, c1 = P.spans - 1;
    if (P.shipped) {
        while (c0 < P.spans && now[c0] == was[c0]) {
            c0++;
        }
        if (c0 == P.spans) {
            P.skipped++;
            return;
        }
        while (now[c1] == was[c1]) {
            c1--;
        }
    }
    int x = c0 * SPAN;
    int n = ((c1 + 1) * SPAN < w ? (c1 + 1) * SPAN : w) - x;
    if (n < w) {
        for (int r = 0; r < rows; r++) {
            memmove(s->px + (size_t)r * (size_t)n, s->px + (size_t)r * (size_t)w + (size_t)x,
                    (size_t)n * sizeof(uint16_t));
        }
    }
    bool ok = MOY_KERNEL_PANEL(band)(s->px, x, s->y0, n, rows) == 0;
    for (int c = c0; c <= c1; c++) {
        was[c] = ok ? now[c] : ~now[c];
    }
    P.px_sent += (uint32_t)(n * rows);
}
#endif

static void play_task(void *arg) {
    (void)arg;
    MOY_KERNEL_PANEL(lend)();
    #if MOY_BOOT_PLAY_SCAN
    async_memcpy_config_t mc = ASYNC_MEMCPY_DEFAULT_CONFIG();
    mc.backlog = 1;
    mc.dma_burst_size = 64;
    if (P.g.rot != 0) {
        if (P.srm != NULL) {
            P.g.band_out = band_turn;
        }
    } else if (esp_async_memcpy_install_gdma_axi(&mc, &P.mcp) == ESP_OK) {
        P.g.band_out = band_out;
    } else {
        P.mcp = NULL;
    }
    #else
    P.g.band_out = band_send;
    #endif
    esp_timer_create_args_t ta = {.callback = tick_fn, .name = "moy_boot"};
    if (esp_timer_create(&ta, &P.tick) != ESP_OK) {
        P.tick = NULL;
    }
    // First light: the first frame on the glass, then the light.
    frame(P.buf[0], 0);
    MOY_KERNEL_PANEL(backlight)(255);
    P.t0_us = moy_now_us();
    P.st.lit_ms = (uint32_t)(P.t0_us / 1000);
    P.st.frames = 1;
    P.lit = true;
    xTaskNotifyGive(P.starter);

    bool chime = chime_ready();
    uint32_t ring_us = chime && moy_aud_out_lead_ms != NULL
                       ? (uint32_t)moy_aud_out_lead_ms() * 1000u : 0u;
    uint32_t chime_at = MOY_BOOT_ANIM_CHIME_MS * 1000u;
    chime_at = chime_at > ring_us ? chime_at - ring_us : 0u;
    uint32_t still_us = MOY_BOOT_ANIM_STILL_MS * 1000u;
    uint32_t last_slot = 0, last_us = 0, last_td = 0;
    int i = 1;
    for (;;) {
        uint32_t t = since_t0_us();
        if (chime && !P.chime_on && t >= chime_at) {
            moy_aud_bg(chime_mix);
            P.chime_on = true;
        }
        uint32_t ta = anim_us();
        if (ta >= still_us) {
            break;
        }
        // Drawn for when it will be seen.
        uint32_t td = ta + P.lead_us;
        int64_t a = moy_now_us();
        frame(P.buf[i], td / 1000u);
        int64_t b = moy_now_us();
        // Seen: switched in whole where the panel scans; over a bus, band by
        // band, so half way through on the average.
        int64_t seen = MOY_BOOT_PLAY_SCAN ? b : a + (b - a) / 2;
        uint32_t lead = (uint32_t)(seen - a);
        P.lead_us = P.lead_us == 0u ? lead : (P.lead_us * 3u + lead) / 4u;
        sync_note(td, seen, t);
        i ^= 1;
        P.st.frames++;
        uint32_t slot = t / PERIOD_US;
        if (slot > last_slot + 1u) {
            P.st.dropped += slot - last_slot - 1u;
        }
        if (t - last_us > P.st.gap_ms_max * 1000u) {
            P.st.gap_ms_max = (t - last_us) / 1000u;
            P.st.gap_at_ms = last_td / 1000u;
        }
        last_slot = slot;
        last_us = t;
        last_td = td;
        uint32_t next = (slot + 1u) * PERIOD_US;
        sleep_until(next < still_us ? next : still_us);
    }
    // The last frame, the splash to the pixel, held to the end and then
    // given the console's frame owed.
    #if MOY_BOOT_PLAY_SCAN
    frame(MOY_KERNEL_PANEL(fbn)(0), MOY_BOOT_ANIM_DURATION_MS);
    #else
    frame(NULL, MOY_BOOT_ANIM_DURATION_MS);
    #endif
    sleep_until(MOY_BOOT_ANIM_DURATION_MS * 1000u);
    while (since_t0_us() < MOY_BOOT_ANIM_DURATION_MS * 1000u) {
        vTaskDelay(1);
    }
    const uint16_t *owed;
    while ((owed = MOY_KERNEL_PANEL(back)()) != NULL) {
        #if !MOY_BOOT_PLAY_SCAN
        // The engine still lent, a card transfer's drain does not wait for
        // this frame: the store's lock keeps the card off the bus until it
        // is out.
        moy_store_lock();
        #endif
        MOY_KERNEL_PANEL(blit)(owed, true);
        #if !MOY_BOOT_PLAY_SCAN
        moy_store_unlock();
        #endif
        P.st.owed++;
    }
    P.st.played_ms = since_t0_us() / 1000u;
    P.st.done = true;
    bufs_give();
    moy_k_printf("KERNEL boot play frames=%u dropped=%u fps=%u gap_max=%u ms draw_max=%u us"
                 " owed=%u chime=%d lit=%u ms\r\n",
                 (unsigned)P.st.frames, (unsigned)P.st.dropped,
                 (unsigned)(P.st.frames * 1000u / MOY_BOOT_ANIM_STILL_MS),
                 (unsigned)P.st.gap_ms_max, (unsigned)P.st.draw_us_max,
                 (unsigned)P.st.owed, (int)P.st.chime, (unsigned)P.st.lit_ms);
    #if !MOY_BOOT_PLAY_SCAN
    moy_k_printf("KERNEL boot play bands skipped=%u shipped=%u%% stack_free=%u\r\n",
                 (unsigned)P.skipped,
                 (unsigned)(P.px_sent / (P.st.frames * (uint32_t)(P.g.w * P.g.h) / 100u + 1u)),
                 (unsigned)uxTaskGetStackHighWaterMark(NULL));
    #endif
    // The chime rings past the picture: the stream is let go once it ends.
    while (P.chime_on && !P.chime_over) {
        vTaskDelay(pdMS_TO_TICKS(100));
    }
    if (P.chime_on && moy_aud_bg_end != NULL) {
        moy_aud_bg_end(chime_mix);
    }
    if (P.tick != NULL) {
        esp_timer_delete(P.tick);
        P.tick = NULL;
    }
    P.task = NULL;
    moy_task_delete(MOY_TASK_BOOT, NULL);
}

// The frames played into: on a board whose panel scans its own buffers
// (MOY_BOOT_PLAY_SCAN: the P4s' DSI), its buffers 1 and 2, buffer 0 the
// console's first and the last frame's; over a bus none, each band shipped
// as it is drawn, which needs the screen unturned.
static bool bufs_take(const moy_rgeom_t *g) {
    #if MOY_BOOT_PLAY_SCAN
    (void)g;
    P.buf[0] = MOY_KERNEL_PANEL(fbn)(1);
    P.buf[1] = MOY_KERNEL_PANEL(fbn)(2);
    return P.buf[0] != NULL && P.buf[1] != NULL;
    #else
    P.buf[0] = P.buf[1] = NULL;
    return g->rot == 0 && g->band == NULL && g->fb_w == g->w;
    #endif
}

static void bufs_give(void) {
    #if MOY_BOOT_PLAY_SCAN
    if (P.mcp != NULL) {
        esp_async_memcpy_uninstall(P.mcp);
        P.mcp = NULL;
    }
    if (P.srm != NULL) {
        turns_wait();
        ppa_unregister_client(P.srm);
        P.srm = NULL;
    }
    moy_kfree(P.band2);
    P.band2 = NULL;
    moy_kfree(P.band);
    #else
    P.sum = NULL;
    P.slots = 0;
    P.slot_used = 0;
    #endif
    P.band = NULL;
    P.g.band = NULL;
    P.g.band_out = NULL;
    P.buf[0] = P.buf[1] = NULL;
}

#if !MOY_BOOT_PLAY_SCAN
// `n` bytes of the glass's slots, word-aligned, after what is taken; NULL
// where none has room.
static void *slot_take(size_t n) {
    n = (n + 3u) & ~(size_t)3u;
    for (;;) {
        size_t sz = 0;
        uint8_t *s = MOY_KERNEL_PANEL(slot)(P.slots, &sz);
        if (s == NULL) {
            return NULL;
        }
        if ((size_t)P.slot_used + n <= sz) {
            void *p = s + P.slot_used;
            P.slot_used += (int)n;
            return p;
        }
        P.slots++;
        P.slot_used = 0;
    }
}
#endif

bool moy_boot_play_begin(const moy_rgeom_t *g, const uint16_t *pal, int level) {
    if (s_play == NULL) {
        s_play = moy_kalloc(sizeof(play_t), MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE | MOY_KMEM_ZERO);
        if (s_play == NULL) {
            return false;
        }
    }
    if (!bufs_take(g)) {
        bufs_give();
        return false;
    }
    P.g = *g;
    #if MOY_BOOT_PLAY_SCAN
    // The band in internal SRAM, in place of the kernel's in PSRAM; a turned
    // screen's PPA reads internal SRAM four times as fast (modmoy_ppa.c's
    // rotate_bounce has the numbers).
    size_t bn = (size_t)g->w * BAND_ROWS * sizeof(uint16_t) + BAND_ALIGN - 1u;
    P.band = moy_kalloc(bn, MOY_KMEM_INTERNAL | MOY_KMEM_DMA);
    if (P.band != NULL) {
        P.g.band = BAND_AT(P.band);
        P.g.band_rows = BAND_ROWS;
    }
    if (g->rot != 0) {
        P.band2 = P.band != NULL ? moy_kalloc(bn, MOY_KMEM_INTERNAL | MOY_KMEM_DMA) : NULL;
        if (P.band2 == NULL) {
            bufs_give();
            return false;
        }
        P.bands[0] = P.g.band;
        P.bands[1] = BAND_AT(P.band2);
        // The turn's PPA client, made here on the VM's core: the first
        // client makes the 2D-DMA pool, whose interrupts stay for the
        // session on the core that made it, and the console's turns, whose
        // completions wake the VM, are slower with them on the other.
        ppa_client_config_t pc = {.oper_type = PPA_OPERATION_SRM, .max_pending_trans_num = 2};
        ppa_event_callbacks_t cb = {.on_trans_done = turned};
        if (ppa_register_client(&pc, &P.srm) != ESP_OK) {
            P.srm = NULL;
        } else if (ppa_client_register_event_callbacks(P.srm, &cb) != ESP_OK) {
            ppa_unregister_client(P.srm);
            P.srm = NULL;
        }
    }
    #else
    // The band, its sums and the outline faces' scratch in the glass's own
    // internal SRAM (MOY_KERNEL_PANEL(slot)), idle while the engine is lent:
    // the frame never touches PSRAM, which the VM booting beside it lives
    // in, and takes no internal SRAM from it. A block taken here would sit
    // under the VM's lasting ones and split the free heap after the play.
    P.spans = (g->w + SPAN - 1) / SPAN;
    size_t bn = (size_t)g->w * BAND_ROWS * sizeof(uint16_t);
    size_t sn = (size_t)((g->h + BAND_ROWS - 1) / BAND_ROWS) * (size_t)P.spans * sizeof(uint32_t);
    P.band = slot_take(bn);
    P.sum = slot_take(sn);
    if (P.band == NULL || P.sum == NULL || P.spans > 512 / SPAN) {
        bufs_give();
        return false;
    }
    P.g.band = P.band;
    P.g.band_rows = BAND_ROWS;
    // Where no slot has room, the kernel's scratch, in PSRAM.
    void *scratch = slot_take(g->scratch_n);
    if (scratch != NULL) {
        P.g.scratch = scratch;
    }
    #endif
    P.pal = pal;
    P.st.chime = level;
    for (int i = 0; i < 4; i++) {
        P.st.beat_ms[i] = P.st.beat_own_ms[i] = MOY_BOOT_SYNC_NONE;
    }
    P.starter = xTaskGetCurrentTaskHandle();
    P.started = true;
    if (!moy_task_spawn(MOY_TASK_BOOT, play_task, NULL, &P.task)) {
        P.started = false;
        bufs_give();
        return false;
    }
    // Lit, or a second gone by: the VM goes on either way.
    ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(1000));
    return P.lit;
}

void moy_boot_play_wait(void) {
    #if MOY_BOOT_PLAY_SCAN
    while (moy_boot_play_started() && !P.st.done) {
        vTaskDelay(1);
    }
    #endif
}

#else

bool moy_boot_play_started(void) {
    return false;
}

bool moy_boot_play_stats(moy_boot_play_stats_t *out) {
    (void)out;
    return false;
}

void moy_boot_play_wait(void) {
}

#endif
