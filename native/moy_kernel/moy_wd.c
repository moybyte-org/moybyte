// moy_wd: the task watchdog the console's frame feeds (moy_kernel.h, #160),
// and a Zero's serving loop once a turn (device/zero_host.py's pump). A frame
// or turn that never ends panics the board through moy_kernel.c's wrapper,
// whose record names this file's reason.

#include "moy_kernel_int.h"

// DRAM, because the panic wrapper reads it with the flash cache possibly off.
DRAM_ATTR char moy_k_twdt_what[MOY_CRASH_WHAT_LEN] = "task watchdog";
static bool s_wd_armed;
static bool s_wd_start;             // the start's watch: START_S, no frame yet
static uint32_t s_wd_last_us, s_wd_max_gap_ms, s_wd_frames;

// ESP-IDF makes the watched task's entry on its heap at each subscription, for
// as long as the VM runs: made where it falls, beside a stream that plays, its
// 16 bytes halve the largest free block once the stream is gone. Where the boot
// makes the first (moy_kernel_watch_start), among the blocks that last, its
// place is held whenever nobody is watched, for the next. A Zero's first is
// its serving loop's, made late: its place is no better than another.
#define ENTRY 16u                   // twdt_entry_t (ESP-IDF's task_wdt.c)
static void *s_wd_place;
static bool s_wd_from_boot;

static bool watch(void) {
    moy_kfree(s_wd_place);
    s_wd_place = NULL;
    return esp_task_wdt_add(NULL) == ESP_OK;
}

static bool unwatch(void) {
    if (esp_task_wdt_delete(NULL) != ESP_OK) {
        return false;
    }
    if (s_wd_from_boot && s_wd_place == NULL) {
        s_wd_place = moy_kalloc(ENTRY, MOY_LIFE_BOARD, MOY_KMEM_LIBC);
    }
    return true;
}

// The timeout of whoever is watched: the frame's by the board's sdkconfig, the
// start's wider, since its store work has nothing but the store's own ticks
// (moy_store_tick) to say it goes on.
#define START_S 60

static void timeout_s(uint32_t s) {
    const esp_task_wdt_config_t cfg = {.timeout_ms = s * 1000u, .trigger_panic = true};
    esp_task_wdt_reconfigure(&cfg);
    moy_str_fmt(moy_k_twdt_what, sizeof(moy_k_twdt_what), MOY_S_RECOVERY_HUNG, (unsigned)s);
}

// The VM task watched from before first light until the start proves itself
// (moy_kernel_boot_ok) or ends (moy_kernel_rest).
void moy_kernel_watch_start(void) {
    if (s_wd_armed || !watch()) {
        return;
    }
    timeout_s(START_S);
    s_wd_armed = s_wd_start = s_wd_from_boot = true;
    s_wd_last_us = (uint32_t)moy_now_us();
}

// One call per console frame. The first subscribes the VM task (it runs on it)
// and the record's reason; every call resets the watchdog and keeps the longest
// gap between two (the worst frame the console took), which the gate reads.
// A call from another task once it is armed (a worker's network wait, which
// feeds through the client's tick) is not the VM's frame and changes nothing.
void moy_kernel_feed(void) {
    // The clock's low 32 bits: a gap under 71 minutes subtracts true, and
    // nothing here divides 64 bits once a frame.
    uint32_t now = (uint32_t)moy_now_us();
    if (s_wd_armed && esp_task_wdt_status(NULL) != ESP_OK) {
        return;
    }
    if (!s_wd_armed) {
        if (!watch()) {
            return;
        }
        moy_str_fmt(moy_k_twdt_what, sizeof(moy_k_twdt_what), MOY_S_RECOVERY_HUNG,
                    (unsigned)CONFIG_ESP_TASK_WDT_TIMEOUT_S);
        s_wd_armed = true;
        s_wd_max_gap_ms = 0;
        s_wd_frames = 0;
    } else if ((now - s_wd_last_us) / 1000u > s_wd_max_gap_ms) {
        s_wd_max_gap_ms = (now - s_wd_last_us) / 1000u;
    }
    s_wd_last_us = now;
    s_wd_frames++;
    esp_task_wdt_reset();
}

// The console's loop ended (a quit, a Ctrl-C): nothing feeds the watchdog now.
void moy_kernel_rest(void) {
    if (s_wd_armed) {
        unwatch();
        s_wd_armed = false;
    }
    if (s_wd_start) {
        s_wd_start = false;
        timeout_s(CONFIG_ESP_TASK_WDT_TIMEOUT_S);
    }
}

void moy_kernel_watch_started(void) {
    if (s_wd_start) {
        moy_kernel_rest();
    }
}

bool moy_kernel_watch_off(void) {
    return s_wd_armed && esp_task_wdt_status(NULL) == ESP_OK && unwatch();
}

void moy_kernel_watch_on(void) {
    watch();
    moy_kernel_feed();
}

bool moy_kernel_watchdog(uint32_t *timeout_ms, uint32_t *max_gap_ms, uint32_t *frames, bool reset) {
    bool armed = s_wd_armed;
    *timeout_ms = (s_wd_start ? START_S : (uint32_t)CONFIG_ESP_TASK_WDT_TIMEOUT_S) * 1000u;
    *max_gap_ms = s_wd_max_gap_ms;
    *frames = s_wd_frames;
    if (reset) {
        s_wd_max_gap_ms = 0;
        s_wd_frames = 0;
    }
    return armed;
}
