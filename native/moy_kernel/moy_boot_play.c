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
#include "moy_scr.h"
#include "moy_kmem.h"
#include "moy_tasks.h"

// The mix the chime plays through, where the image has it.
#if __has_include("moy_aud.h")
#include "moy_aud.h"
#else
typedef void (*moy_aud_bg_fn)(int16_t *out, int n, int console, int duck);
void moy_aud_bg(moy_aud_bg_fn fn);
void moy_aud_bg_end(moy_aud_bg_fn fn);
void moy_aud_volume(int level);
int moy_aud_out_start(void);
int moy_aud_out_rate(void);
int moy_aud_out_channels(void);
int moy_aud_out_lead_ms(void);
#define MOY_AUD_OUT_RUNNING 1
#endif
#pragma weak moy_aud_bg
#pragma weak moy_aud_bg_end
#pragma weak moy_aud_volume
#pragma weak moy_aud_out_start
#pragma weak moy_aud_out_rate
#pragma weak moy_aud_out_channels
#pragma weak moy_aud_out_lead_ms

#if defined(MOY_KERNEL_PANEL) && MOY_KERNEL_BOOT_PLAY

#ifndef MOY_BOOT_PLAY_SCAN
#define MOY_BOOT_PLAY_SCAN 0
#endif
#if MOY_BOOT_PLAY_SCAN
#include "esp_async_memcpy.h"
#include "esp_cache.h"
#include "esp_heap_caps.h"
// The band's alignment: a whole number of cache lines, which the DMA's
// writes into the cached scan buffer need.
#define BAND_ALIGN 128
#endif
#ifndef MOY_BOOT_PLAY_FPS
#define MOY_BOOT_PLAY_FPS 30
#endif
#define PERIOD_US (1000000u / MOY_BOOT_PLAY_FPS)
// The band a frame is drawn through (moy_scr.h): internal SRAM, so the
// frame's overdraw never reaches PSRAM, which the VM booting beside it
// lives in; each row is copied out once.
#define BAND_ROWS 16

static struct {
    moy_rgeom_t g;
    const uint16_t *pal;
    uint16_t *buf[2];
    uint16_t *band;                 // internal SRAM, or NULL: drawn in place
    #if MOY_BOOT_PLAY_SCAN
    async_memcpy_handle_t mcp;      // the band's copy into the scan buffer
    #endif
    TaskHandle_t task, starter;
    esp_timer_handle_t tick;
    int64_t t0_us;
    volatile bool started, lit;
    moy_boot_play_stats_t st;
    // The chime, mixed on the speaker's feeder task.
    moy_chime_t chime;
    int ch;
    volatile bool chime_on, chime_over;
} P;

bool moy_boot_play_started(void) {
    return P.started;
}

bool moy_boot_play_stats(moy_boot_play_stats_t *out) {
    if (!P.started) {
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
    moy_chime_start(&P.chime, moy_aud_out_rate());
    return true;
}

// Draw the frame at `t_ms` into `fb` and present it, waited out when `wait`
// (always where the panel scans: the next frame is drawn into the buffer
// this one leaves only once it has left the glass).
static int frame(uint16_t *fb, uint32_t t_ms, bool wait) {
    int64_t a = moy_now_us();
    (void)moy_boot_anim_frame(fb, &P.g, P.pal, t_ms);
    uint32_t us = (uint32_t)(moy_now_us() - a);
    if (us > P.st.draw_us_max) {
        P.st.draw_us_max = us;
    }
    P.st.draw_us_sum += us;
    return MOY_KERNEL_PANEL(blit)(fb, wait || MOY_BOOT_PLAY_SCAN);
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
static void band_out(const moy_scr_t *s, void *ctx) {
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
#endif

static void play_task(void *arg) {
    (void)arg;
    MOY_KERNEL_PANEL(lend)();
    #if MOY_BOOT_PLAY_SCAN
    async_memcpy_config_t mc = ASYNC_MEMCPY_DEFAULT_CONFIG();
    mc.backlog = 1;
    mc.dma_burst_size = 64;
    if (P.g.band != NULL && esp_async_memcpy_install_gdma_axi(&mc, &P.mcp) == ESP_OK) {
        P.g.band_out = band_out;
    } else {
        P.mcp = NULL;
    }
    #endif
    esp_timer_create_args_t ta = {.callback = tick_fn, .name = "moy_boot"};
    if (esp_timer_create(&ta, &P.tick) != ESP_OK) {
        P.tick = NULL;
    }
    // First light: the first frame on the glass, then the light.
    frame(P.buf[0], 0, true);
    MOY_KERNEL_PANEL(backlight)(255);
    P.t0_us = moy_now_us();
    P.st.lit_ms = (uint32_t)(P.t0_us / 1000);
    P.st.frames = 1;
    P.lit = true;
    xTaskNotifyGive(P.starter);

    bool chime = chime_ready();
    uint32_t lead_us = chime && moy_aud_out_lead_ms != NULL
                       ? (uint32_t)moy_aud_out_lead_ms() * 1000u : 0u;
    uint32_t chime_at = MOY_BOOT_ANIM_CHIME_MS * 1000u;
    chime_at = chime_at > lead_us ? chime_at - lead_us : 0u;
    uint32_t still_us = MOY_BOOT_ANIM_STILL_MS * 1000u;
    uint32_t last_slot = 0, last_us = 0;
    int i = 1;
    for (;;) {
        uint32_t t = since_t0_us();
        if (chime && !P.chime_on && t >= chime_at) {
            moy_aud_bg(chime_mix);
            P.chime_on = true;
        }
        if (t >= still_us) {
            break;
        }
        frame(P.buf[i], t / 1000u, false);
        i ^= 1;
        P.st.frames++;
        uint32_t slot = t / PERIOD_US;
        if (slot > last_slot + 1u) {
            P.st.dropped += slot - last_slot - 1u;
        }
        if (t - last_us > P.st.gap_ms_max * 1000u) {
            P.st.gap_ms_max = (t - last_us) / 1000u;
        }
        last_slot = slot;
        last_us = t;
        uint32_t next = (slot + 1u) * PERIOD_US;
        sleep_until(next < still_us ? next : still_us);
    }
    // The last frame, the splash to the pixel, held to the end and then
    // given the console's frame owed.
    #if MOY_BOOT_PLAY_SCAN
    frame(MOY_KERNEL_PANEL(fbn)(0), MOY_BOOT_ANIM_DURATION_MS, true);
    #else
    frame(P.buf[i], MOY_BOOT_ANIM_DURATION_MS, true);
    #endif
    sleep_until(MOY_BOOT_ANIM_DURATION_MS * 1000u);
    while (since_t0_us() < MOY_BOOT_ANIM_DURATION_MS * 1000u) {
        vTaskDelay(1);
    }
    const uint16_t *owed;
    while ((owed = MOY_KERNEL_PANEL(back)()) != NULL) {
        MOY_KERNEL_PANEL(blit)(owed, true);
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

// The two frames played into: on a board whose panel scans its own buffers
// (MOY_BOOT_PLAY_SCAN: the P4s' DSI), its buffers 1 and 2, buffer 0 the
// console's first and the last frame's; elsewhere two of the task's own.
static bool bufs_take(const moy_rgeom_t *g) {
    #if MOY_BOOT_PLAY_SCAN
    (void)g;
    P.buf[0] = MOY_KERNEL_PANEL(fbn)(1);
    P.buf[1] = MOY_KERNEL_PANEL(fbn)(2);
    return P.buf[0] != NULL && P.buf[1] != NULL;
    #else
    size_t n = (size_t)g->fb_w * (size_t)g->fb_h * sizeof(uint16_t);
    P.buf[0] = moy_kalloc(n, MOY_KMEM_PSRAM);
    P.buf[1] = moy_kalloc(n, MOY_KMEM_PSRAM);
    return P.buf[0] != NULL && P.buf[1] != NULL;
    #endif
}

static void bufs_give(void) {
    #if MOY_BOOT_PLAY_SCAN
    if (P.mcp != NULL) {
        esp_async_memcpy_uninstall(P.mcp);
        P.mcp = NULL;
    }
    heap_caps_free(P.band);
    #else
    moy_kfree(P.band);
    #endif
    P.band = NULL;
    P.g.band = NULL;
    P.g.band_out = NULL;
    #if !MOY_BOOT_PLAY_SCAN
    moy_kfree(P.buf[0]);
    moy_kfree(P.buf[1]);
    #endif
    P.buf[0] = P.buf[1] = NULL;
}

bool moy_boot_play_begin(const moy_rgeom_t *g, const uint16_t *pal, int level) {
    if (!bufs_take(g)) {
        bufs_give();
        return false;
    }
    P.g = *g;
    if (g->band == NULL) {
        size_t bn = (size_t)g->w * BAND_ROWS * sizeof(uint16_t);
        #if MOY_BOOT_PLAY_SCAN
        P.band = heap_caps_aligned_alloc(BAND_ALIGN, bn, MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA);
        #else
        P.band = moy_kalloc(bn, MOY_KMEM_INTERNAL);
        #endif
        if (P.band != NULL) {
            P.g.band = P.band;
            P.g.band_rows = BAND_ROWS;
        }
    }
    P.pal = pal;
    P.st.chime = level;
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
    while (P.started && !P.st.done) {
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
