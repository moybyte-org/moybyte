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
void moy_aud_out_reserve(void);
int moy_aud_out_rate(void);
int moy_aud_out_channels(void);
int moy_aud_out_lead_ms(void);
bool moy_aud_out_clock(uint32_t *frame, int64_t *heard_us);
uint32_t moy_aud_rendered(void);
#endif
#if __has_include("moy_sd.h")
#include "moy_sd.h"
#pragma weak moy_sd_stats
#endif
#pragma weak moy_aud_bg
#pragma weak moy_aud_bg_end
#pragma weak moy_aud_volume
#pragma weak moy_aud_out_start
#pragma weak moy_aud_out_reserve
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
#include "esp_heap_caps.h"
// The band's alignment: a whole number of cache lines, which the DMA's
// writes into the cached scan buffer need.
#define BAND_ALIGN 128
#else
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
// lives in; each row is copied out once. A board may set fewer
// (MOY_BOOT_PLAY_BAND_ROWS): a band costs its frame a fixed overhead, and a
// scanning panel's two bands are internal SRAM of their own, taken beside
// the VM's boot.
#ifndef MOY_BOOT_PLAY_BAND_ROWS
#define MOY_BOOT_PLAY_BAND_ROWS 16
#endif
#define BAND_ROWS MOY_BOOT_PLAY_BAND_ROWS
#if !MOY_BOOT_PLAY_SCAN
_Static_assert(BAND_ROWS % 8 == 0
               && MOY_KERNEL_PANEL_W % 8 == 0 && MOY_KERNEL_PANEL_H % 8 == 0,
               "a band's every edge on the 8-pixel grid MOY_KERNEL_PANEL(band) takes");
#endif
#define BAND_AT(p) ((uint16_t *)(((uintptr_t)(p) + BAND_ALIGN - 1u) & ~(uintptr_t)(BAND_ALIGN - 1u)))

typedef struct {
    moy_rgeom_t g;
    const uint16_t *pal;
    int light;                      // the level the first frame is lit at
    uint16_t *buf[2];               // a scanning panel's two frames
    void *band;                     // internal SRAM the DMA reaches; the band
                                    // is its first BAND_ALIGN boundary
    // Two bands, one drawn while the other goes: copied by the DMA (or
    // turned by the PPA) into the scan buffer, or over the bus, there from
    // the glass's own slots (one, where its band copies the rows it ships).
    void *band2;
    uint16_t *bands[2];
    #if MOY_BOOT_PLAY_SCAN
    async_memcpy_handle_t mcp;      // the band's copy into the scan buffer
    ppa_client_handle_t srm;
    volatile bool turning[2];
    // Each band's copy in flight, for the CPU to make when its completion
    // never comes (turn_wait); dst NULL for a turn, which it cannot.
    struct {
        uint16_t *dst;
        const uint16_t *src;
        int rows, w, fb_w, dx0, dx1;
    } flying[2];
    #else
    int slots, slot_used;           // the glass's slots taken, of the last its bytes
    bool sent_all;                  // every band of the frame reached the glass
    uint32_t skipped;               // bands that did not change, not shipped
    uint32_t px_sent;               // pixels shipped
    #endif
    bool over;                      // a band timed out: no more of the play is shown (over a bus)
    // What each target holds (moy_boot_anim_keep_t): a scanning panel's
    // two frames, or the glass of one written over a bus.
    moy_boot_anim_keep_t keep[2];
    bool kept;                      // the band's out ships only the columns drawn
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

bool moy_boot_play_holds(void) {
    return moy_boot_play_started() && !P.st.done;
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

// The speaker started with the level kept for it, or its memory made and
// nothing more (moy_aud_out.c, MADE AT THE BOOT): whether the chime will play.
static bool chime_ready(void) {
    if (P.st.chime <= 0 || moy_aud_out_start == NULL || moy_aud_bg == NULL
        || moy_aud_volume == NULL) {
        if (moy_aud_out_reserve != NULL) {
            moy_aud_out_reserve();
        }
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
// A band's copy lands in well under a millisecond, and behind the console's
// own PPA work in at most ~14 ms (2026-12-09, the Waveshare's boots). Past
// this it is taken for lost and the CPU makes it from the band, which nothing
// has reused yet, counted as a failed band output (stats' fails): a frame more
// than its own slot, not a play that hangs. None is lost on a driver that
// decides under its lock whether the engine is free
// (patches/p4_ppa_idle_under_the_lock.patch): this task queues on core 0, and
// the engine's interrupt is on core 1.
#define TURN_LOST_US 20000

// Until band `k`'s copy or turn has landed.
static void turn_wait(int k) {
    int64_t until = moy_now_us() + TURN_LOST_US;
    while (P.turning[k] && moy_now_us() < until) {
        __asm__ __volatile__("nop");
    }
    if (P.turning[k]) {
        P.st.fails++;
        if (P.flying[k].dst != NULL) {
            uint16_t *dst = P.flying[k].dst;
            int x0 = P.flying[k].dx0, n = P.flying[k].dx1 - x0;
            for (int r = 0; r < P.flying[k].rows; r++) {
                memcpy(dst + (size_t)r * (size_t)P.flying[k].fb_w + (size_t)x0,
                       P.flying[k].src + (size_t)r * (size_t)P.flying[k].w + (size_t)x0,
                       (size_t)n * sizeof(uint16_t));
            }
            (void)esp_cache_msync(dst, (size_t)P.flying[k].rows * (size_t)P.flying[k].fb_w
                                  * sizeof(uint16_t), ESP_CACHE_MSYNC_FLAG_DIR_C2M);
        }
    }
    P.turning[k] = false;
}

static void turns_wait(void) {
    turn_wait(0);
    turn_wait(1);
}
#endif

// Draw the frame at `t_ms` and put it on the glass, of each band only what
// differs from what its target holds (`keep`; NULL: all of it): where the
// panel scans, into `fb`, shown and waited out (the next frame is drawn into
// the buffer this one leaves only once it has left the glass); over a bus,
// band by band as each is drawn (band_send), so no frame of it is ever whole
// in memory, the last band landed before the next frame.
static void frame(uint16_t *fb, uint32_t t_ms, moy_boot_anim_keep_t *keep) {
    int64_t a = moy_now_us();
    #if !MOY_BOOT_PLAY_SCAN
    P.sent_all = true;
    #endif
    P.st.fails += (uint32_t)moy_boot_anim_frame_kept(fb, &P.g, P.pal, t_ms, P.kept ? keep : NULL);
    #if !MOY_BOOT_PLAY_SCAN
    if (MOY_KERNEL_PANEL(land)() != 0 || !P.sent_all) {
        keep->held = false;         // a band that did not land: all of the next
    }
    #endif
    uint32_t us = (uint32_t)(moy_now_us() - a);
    if (us > P.st.draw_us_max) {
        P.st.draw_us_max = us;
    }
    P.st.draw_us_sum += us;
    #if MOY_BOOT_PLAY_SCAN
    turns_wait();
    (void)MOY_KERNEL_PANEL(show)(fb);
    #endif
}

static void bufs_give(void);
#if MOY_BOOT_PLAY_SCAN
static bool buf_clean(uint16_t *fb, const moy_rgeom_t *g);
#endif

#if MOY_BOOT_PLAY_SCAN
static bool band_done(async_memcpy_handle_t h, async_memcpy_event_t *e, void *arg) {
    (void)h; (void)e;
    *(volatile bool *)arg = false;
    return false;
}

// A drawn band's columns into the scan buffer: a whole band by the AXI DMA,
// which leaves the L2 cache to the VM (a CPU copy wrote 1.2 MB through it a
// frame, evicting the booting VM's heap and code: the boot ran a second
// longer at 22 fps, 2026-12-02), a block of its columns by the PPA, and none
// of a band where nothing moved. The next band is drawn into the other
// buffer meanwhile, once the copy before has read it. The CPU's copy where
// neither engine takes it.
static bool band_block(moy_scr_t *s, int k) {
    int rows = s->y1 - s->y0;
    ppa_srm_oper_config_t op = {
        .in = {
            .buffer = s->px,
            .pic_w = (uint32_t)s->w,
            .pic_h = (uint32_t)rows,
            .block_w = (uint32_t)(s->dx1 - s->dx0),
            .block_h = (uint32_t)rows,
            .block_offset_x = (uint32_t)s->dx0,
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .out = {
            .buffer = s->fb + (size_t)s->y0 * (size_t)s->fb_w,
            .buffer_size = (uint32_t)((size_t)rows * (size_t)s->fb_w * sizeof(uint16_t)),
            .pic_w = (uint32_t)s->fb_w,
            .pic_h = (uint32_t)rows,
            .block_offset_x = (uint32_t)s->dx0,
            .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
        },
        .rotation_angle = PPA_SRM_ROTATION_ANGLE_0,
        .scale_x = 1.0f,
        .scale_y = 1.0f,
        .alpha_update_mode = PPA_ALPHA_NO_CHANGE,
        .mode = PPA_TRANS_MODE_NON_BLOCKING,
        .user_data = (void *)&P.turning[k],
    };
    return P.srm != NULL && ppa_do_scale_rotate_mirror(P.srm, &op) == ESP_OK;
}

static void band_out(moy_scr_t *s, void *ctx) {
    (void)ctx;
    if (s->dx1 <= s->dx0) {
        return;
    }
    int k = s->band == P.bands[1];
    int rows = s->y1 - s->y0;
    uint16_t *dst = s->fb + (size_t)s->y0 * (size_t)s->fb_w;
    size_t n = (size_t)rows * (size_t)s->w * sizeof(uint16_t);
    P.flying[k].dst = dst;
    P.flying[k].src = s->px;
    P.flying[k].rows = rows;
    P.flying[k].w = s->w;
    P.flying[k].fb_w = s->fb_w;
    P.flying[k].dx0 = s->dx0;
    P.flying[k].dx1 = s->dx1;
    P.turning[k] = true;
    bool sent;
    if (s->dx0 == 0 && s->dx1 == s->w) {
        sent = P.mcp != NULL
               && esp_cache_msync(s->px, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M) == ESP_OK
               && esp_async_memcpy(P.mcp, dst, s->px, n, band_done, (void *)&P.turning[k]) == ESP_OK;
    } else {
        sent = band_block(s, k);
    }
    if (!sent) {
        P.turning[k] = false;
        for (int r = 0; r < rows; r++) {
            memcpy(dst + (size_t)r * (size_t)s->fb_w + (size_t)s->dx0,
                   s->px + (size_t)r * (size_t)s->w + (size_t)s->dx0,
                   (size_t)(s->dx1 - s->dx0) * sizeof(uint16_t));
        }
        (void)esp_cache_msync(dst, (size_t)rows * (size_t)s->fb_w * sizeof(uint16_t),
                              ESP_CACHE_MSYNC_FLAG_DIR_C2M);
    }
    turn_wait(k ^ 1);
    s->band = P.bands[k ^ 1];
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
    P.flying[k].dst = NULL;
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
// columns drawn (moy_boot_anim_frame_kept's: what moved) are shipped, packed
// in place, and nothing of one where nothing moved, which leaves the bus,
// shared with the card the VM reads, to the card.
static void band_send(moy_scr_t *s, void *ctx) {
    (void)ctx;
    int rows = s->y1 - s->y0;
    int w = s->w;
    int x = s->dx0, n = s->dx1 - s->dx0;
    if (n <= 0 || P.over) {
        P.skipped++;
        return;
    }
    if (n < w) {
        for (int r = 0; r < rows; r++) {
            memmove(s->px + (size_t)r * (size_t)n, s->px + (size_t)r * (size_t)w + (size_t)x,
                    (size_t)n * sizeof(uint16_t));
        }
    }
    int e = MOY_KERNEL_PANEL(band)(s->px, x, s->y0, n, rows);
    if (e != 0) {
        P.sent_all = false;
        P.over |= e == ESP_ERR_TIMEOUT;
    }
    P.px_sent += (uint32_t)(n * rows);
    s->band = P.bands[s->band == P.bands[0]];
}
#endif

static void play_task(void *arg) {
    (void)arg;
    MOY_KERNEL_PANEL(lend)();
    #if MOY_BOOT_PLAY_SCAN
    async_memcpy_config_t mc = ASYNC_MEMCPY_DEFAULT_CONFIG();
    mc.backlog = 2;
    mc.dma_burst_size = 64;
    if (P.g.rot != 0) {
        if (P.srm != NULL) {
            P.g.band_out = band_turn;
        }
    } else {
        if (esp_async_memcpy_install_gdma_axi(&mc, &P.mcp) != ESP_OK) {
            P.mcp = NULL;
        }
        P.g.band_out = band_out;
    }
    // A turn of the whole band is the PPA's: every column drawn there.
    P.kept = P.g.band_out != band_turn;
    #else
    P.g.band_out = band_send;
    P.kept = true;
    #endif
    esp_timer_create_args_t ta = {.callback = tick_fn, .name = "moy_boot"};
    if (esp_timer_create(&ta, &P.tick) != ESP_OK) {
        P.tick = NULL;
    }
    // First light: the first frame on the glass, then the light.
    frame(P.buf[0], 0, &P.keep[0]);
    MOY_KERNEL_PANEL(backlight)(P.light);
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
        if (ta >= still_us || P.over) {
            break;
        }
        // Drawn for when it will be seen.
        uint32_t td = ta + P.lead_us;
        int64_t a = moy_now_us();
        frame(P.buf[i], td / 1000u, &P.keep[MOY_BOOT_PLAY_SCAN ? i : 0]);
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
        #if !MOY_BOOT_PLAY_SCAN
        uint32_t next = (slot + 1u) * PERIOD_US;
        sleep_until(next < still_us ? next : still_us);
        #endif
    }
    // The last frame, the splash to the pixel, held to the end and then
    // given the console's frame owed.
    #if MOY_BOOT_PLAY_SCAN
    uint16_t *last = MOY_KERNEL_PANEL(fbn)(0);
    (void)buf_clean(last, &P.g);
    frame(last, MOY_BOOT_ANIM_DURATION_MS, NULL);
    #else
    if (!P.over) {
        frame(NULL, MOY_BOOT_ANIM_DURATION_MS, &P.keep[0]);
    }
    #endif
    if (!P.over) {
        sleep_until(MOY_BOOT_ANIM_DURATION_MS * 1000u);
    }
    while (!P.over && since_t0_us() < MOY_BOOT_ANIM_DURATION_MS * 1000u) {
        vTaskDelay(1);
    }
    const uint16_t *owed, *shown = NULL;
    while ((owed = MOY_KERNEL_PANEL(back)()) != NULL) {
        shown = owed;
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
    #if MOY_BOOT_PLAY_SCAN
    // The buffers it played in, black as the console made them (but the one
    // on glass now, a frame the console owed): the console's glass leaves
    // them alone while the animation holds them (moy_boot_play_holds), whose
    // frames draw only what moved.
    for (int k = 0; k < 2; k++) {
        if (P.buf[k] == shown) {
            continue;
        }
        size_t n = (size_t)P.g.fb_w * (size_t)P.g.fb_h * sizeof(uint16_t);
        memset(P.buf[k], 0, n);
        (void)esp_cache_msync(P.buf[k], n, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
    }
    #else
    (void)shown;
    #endif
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
    #if __has_include("moy_sd.h")
    // The bus the card shares with the panel: its longest hold so far.
    if (moy_sd_stats != NULL && moy_sd_stats(0)->hold_us != 0u) {
        moy_k_printf("KERNEL card longest hold=%u us cmd=%u\r\n",
                     (unsigned)moy_sd_stats(0)->hold_us, (unsigned)moy_sd_stats(0)->hold_cmd);
    }
    #endif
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

#if MOY_BOOT_PLAY_SCAN
// A scan buffer the engines are to write: nothing of it left in the cache to
// be written back over what they write (the frame then shown by `show`).
static bool buf_clean(uint16_t *fb, const moy_rgeom_t *g) {
    size_t n = (size_t)g->fb_w * (size_t)g->fb_h * sizeof(uint16_t);
    return fb != NULL
           && esp_cache_msync(fb, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_INVALIDATE) == ESP_OK;
}
#endif

// The frames played into: on a board whose panel scans its own buffers
// (MOY_BOOT_PLAY_SCAN: the P4s' DSI), its buffers 1 and 2, buffer 0 the
// console's first and the last frame's; over a bus none, each band shipped
// as it is drawn, which needs the screen unturned.
static bool bufs_take(const moy_rgeom_t *g) {
    #if MOY_BOOT_PLAY_SCAN
    P.buf[0] = MOY_KERNEL_PANEL(fbn)(1);
    P.buf[1] = MOY_KERNEL_PANEL(fbn)(2);
    if (P.buf[0] == NULL || P.buf[1] == NULL) {
        return false;
    }
    return buf_clean(P.buf[0], g) && buf_clean(P.buf[1], g);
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
    moy_kfree(P.band);
    #else
    P.slots = 0;
    P.slot_used = 0;
    #endif
    P.band = P.band2 = NULL;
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

#define LIT_WAIT_MS 1000

bool moy_boot_play_begin(const moy_rgeom_t *g, const uint16_t *pal, int level, int light) {
    if (s_play == NULL) {
        s_play = moy_kalloc(sizeof(play_t), MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE | MOY_KMEM_ZERO);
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
    // The bands lie at the top of the largest free block: what starts beside the
    // play and lasts (the USB host's records) goes below them, and the block is
    // whole again after it.
    size_t most = heap_caps_get_largest_free_block(MOY_KMEM_SRAM_CAPS);
    size_t top = 2u * (bn + 256u);      // a cache line and a header more, each
    void *below = most > top ? moy_kalloc(most - top, MOY_LIFE_BRIEF, MOY_KMEM_INTERNAL | MOY_KMEM_DMA) : NULL;
    P.band = moy_kalloc(bn, MOY_LIFE_KEPT, MOY_KMEM_INTERNAL | MOY_KMEM_DMA);
    if (P.band != NULL) {
        P.g.band = BAND_AT(P.band);
        P.g.band_rows = BAND_ROWS;
    }
    P.band2 = P.band != NULL ? moy_kalloc(bn, MOY_LIFE_KEPT, MOY_KMEM_INTERNAL | MOY_KMEM_DMA) : NULL;
    moy_kfree(below);
    if (P.band2 == NULL) {
        bufs_give();
        return false;
    }
    P.bands[0] = P.g.band;
    P.bands[1] = BAND_AT(P.band2);
    // The PPA's client, made here on the VM's core: the first client makes
    // the 2D-DMA pool, whose interrupts stay for the session on the core
    // that made it, and the console's turns, whose completions wake the VM,
    // are slower with them on the other.
    ppa_client_config_t pc = {.oper_type = PPA_OPERATION_SRM, .max_pending_trans_num = 2};
    ppa_event_callbacks_t cb = {.on_trans_done = turned};
    if (ppa_register_client(&pc, &P.srm) != ESP_OK) {
        P.srm = NULL;
    } else if (ppa_client_register_event_callbacks(P.srm, &cb) != ESP_OK) {
        ppa_unregister_client(P.srm);
        P.srm = NULL;
    }
    #else
    // The bands and the outline faces' scratch in the glass's own internal
    // SRAM (MOY_KERNEL_PANEL(slot)), idle while the engine is lent: the
    // frame never touches PSRAM, which the VM booting beside it lives in,
    // and takes no internal SRAM from it. A block taken here would sit
    // under the VM's lasting ones and split the free heap after the play.
    size_t bn = (size_t)g->w * BAND_ROWS * sizeof(uint16_t);
    P.bands[0] = slot_take(bn);
    P.bands[1] = slot_take(bn);
    if (P.bands[0] == NULL) {
        bufs_give();
        return false;
    }
    if (P.bands[1] == NULL) {
        // A glass that lends one slot copies the rows band ships before it
        // returns (MOY_KERNEL_PANEL(slot)): the next band is drawn in place.
        P.bands[1] = P.bands[0];
    }
    P.band = P.bands[0];
    P.g.band = P.bands[0];
    P.g.band_rows = BAND_ROWS;
    // Where no slot has room, the kernel's scratch, in PSRAM.
    void *scratch = slot_take(g->scratch_n);
    if (scratch != NULL) {
        P.g.scratch = scratch;
    }
    #endif
    P.pal = pal;
    P.st.chime = level;
    P.light = light;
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
    // Lit, or a second gone by: the VM goes on either way, the glass the
    // animation's from here. A wake alone says nothing: a host's byte on the
    // console wakes this task too (mp_hal_wake_main_task_from_isr).
    int64_t until = moy_now_us() + LIT_WAIT_MS * 1000;
    while (!P.lit && moy_now_us() < until) {
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(LIT_WAIT_MS));
    }
    if (!P.lit) {
        moy_k_printf("KERNEL boot play: no first picture in %d ms\r\n", LIT_WAIT_MS);
    }
    return true;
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

bool moy_boot_play_holds(void) {
    return false;
}

bool moy_boot_play_stats(moy_boot_play_stats_t *out) {
    (void)out;
    return false;
}

void moy_boot_play_wait(void) {
}

#endif
