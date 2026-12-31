// moy_loop_board: the loop's stages on a VM -- the ops table a console
// board's VM service hands moy_loop.c (native/moy_kernel/moy_loop.h),
// and the same stages on the desktop MicroPython, which drives a staged
// console's frames through them (tests/test_frame_alloc.py). What only a
// board has -- the stdin ring, the OTA slot, the watchdog, PSRAM, the
// webhost's state -- is behind MOY_ON_BOARD (moy_platform.h).
//
// Every stage is a C call into the module that owns it: the input stage is
// moy_input's (over the pointer and drivers the console bound with
// moy_input.loop_bind), present and the fence and the light are moy_glass's
// (over the compositor bound with moy_glass.loop_bind), the dev channel reads
// the stdin ring the console's RX ISR feeds, the webhost's state is moy_net's,
// the watchdog is the kernel's. A module an image does not take resolves to
// no call (weak), and its stage is absent.
//
// The loop runs as the OUTERMOST frame of the VM service task: the console's
// boot registered its upcalls and returned, and moy_kernel.c's copy of mp_task
// calls moy_loop_board_run() where the port enters its REPL. Python is called
// back on the same task; a pending exception that surfaces outside an upcall
// (a Ctrl-C reaching the pacing sleep) is caught here.

#include "moy_platform.h"

#include <stdio.h>
#include <string.h>

#include <stdlib.h>

#include "py/gc.h"
#include "py/mphal.h"
#include "py/runtime.h"

#ifdef MOY_ON_BOARD
#include "py/ringbuf.h"
#include "shared/runtime/interrupt_char.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_ota_ops.h"
#include "moy_kernel.h"
#endif
#include "moy_kmem.h"
#include "moy_tasks.h"
#include "moy_trial.h"

#include "moy_devch.h"
#include "moy_evq.h"
#include "moy_loop.h"

// The modules' loop entries (weak: an image without the module has none).
#if __has_include("moy_input.h")
#include "moy_input.h"
#else
void moy_input_loop_inputs(uint32_t now, bool *click, bool *active);
void moy_input_loop_pointer(uint32_t now, bool click, bool swallow);
void moy_input_loop_point(int32_t x, int32_t y, bool down, bool edge);
void moy_input_loop_tail(void);
#endif
#pragma weak moy_input_loop_inputs
#pragma weak moy_input_loop_pointer
#pragma weak moy_input_loop_point
#pragma weak moy_input_loop_tail
#if __has_include("moy_match.h")
#include "moy_match.h"
#else
void moy_match_kernel_poll(uint32_t now);
#endif
#pragma weak moy_match_kernel_poll
#if __has_include("moy_tty.h")
#include "moy_tty.h"
#else
void moy_tty_tail(void);
#endif
#pragma weak moy_tty_tail
// A radio start that waits for room (native/moy_net/moy_net.h).
void moy_wifi_frame(void);
#pragma weak moy_wifi_frame
// The console's lines (moy_conline.h): a board's alone.
void moy_conline_tick(void);
#pragma weak moy_conline_tick
#if __has_include("moy_glass_loop.h")
#include "moy_glass_loop.h"
#else
void moy_glass_loop_present(void);
void moy_glass_loop_landed(void);
void moy_glass_loop_fence(void);
void moy_glass_loop_idle(void);
void moy_glass_loop_cursor(void);
bool moy_glass_loop_light(int level);
bool moy_glass_loop_overlap(uint32_t v[7], uint8_t *has);
#endif
#pragma weak moy_glass_loop_present
#pragma weak moy_glass_loop_landed
#pragma weak moy_glass_loop_fence
#pragma weak moy_glass_loop_idle
#pragma weak moy_glass_loop_cursor
#pragma weak moy_glass_loop_light
#pragma weak moy_glass_loop_overlap
#if __has_include("moy_buf.h")
#include "moy_buf.h"
#else
void moy_glass_kernel_bump(void);
#endif
#pragma weak moy_glass_kernel_bump
extern uint32_t moybyte_gc_pause[3] __attribute__((weak));

#if MOY_ON_BOARD && defined(MOY_NET_WIFI) && MOY_NET_WIFI
#include "moy_net.h"
#endif

// The kernel's clock: esp_timer's ms, which moy_chrome_ms reads too
// (moy_chrome.h, THE CLOCK); the port's divide, out of the hot code.
static uint32_t b_ms(void) {
    return (uint32_t)mp_hal_ticks_ms();
}

static uint32_t b_us(void) {
    return (uint32_t)mp_hal_ticks_us();
}

#if __has_include("moy_play.h")
#include "moy_play.h"
#else
bool moy_play_front_live(void);
bool moy_play_interrupt_pending(void);
#endif
#pragma weak moy_play_front_live
#pragma weak moy_play_interrupt_pending

#if MOY_ON_BOARD
#include "moy_front_wait.h"

// A pending Ctrl-C is the front's next frame's to take, never a callback's.
static bool f_due(void) {
    return MP_STATE_VM(sched_state) == MP_SCHED_PENDING
           && !(moy_play_interrupt_pending != NULL && moy_play_interrupt_pending());
}

static void f_run(void) {
    mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_ONLY);
}

// The interrupt that schedules a callback notifies this task (the port's
// mp_hal_wake_main_task_from_isr); Python's other threads have the GIL
// meanwhile.
static bool f_wait(uint32_t ms) {
    MP_THREAD_GIL_EXIT();
    bool woken = ulTaskNotifyTake(pdTRUE, moy_ticks_by(ms)) != 0;
    MP_THREAD_GIL_ENTER();
    return woken;
}

static const moy_front_wait_t FRONT_WAIT = { b_ms, f_due, f_run, f_wait };

// A frame with no time left (a P4's waits for its glass) lets Python's other
// threads in once, at their priority where a game raised this task's. Asked
// for by the port's name for them ten times a second: with none the frame
// gives nothing up. With one, a native game's busy thread is level with this
// task for the yield, and may take a tick of it.
#define PY_THREADS_MS 100

static void f_threads(void) {
    static uint32_t asked;
    static bool any;
    uint32_t now = b_ms();
    if (now - asked >= PY_THREADS_MS) {
        asked = now;
        any = moy_kernel_py_threads();
    }
    if (!any) {
        return;
    }
    MP_THREAD_GIL_EXIT();
    UBaseType_t prio = uxTaskPriorityGet(NULL);
    vTaskPrioritySet(NULL, ESP_TASK_PRIO_MIN + 1);      // mpthreadport.c's MP_THREAD_PRIORITY
    taskYIELD();
    vTaskPrioritySet(NULL, prio);
    MP_THREAD_GIL_ENTER();
}
#endif

static void b_sleep(uint32_t ms) {
    #if MOY_ON_BOARD
    if (moy_play_front_live != NULL && moy_play_front_live()) {
        moy_front_wait(ms, &FRONT_WAIT);
        if (ms == 0) {
            f_threads();
        }
        return;
    }
    #endif
    mp_hal_delay_ms(ms);
}

static void b_inputs(uint32_t now, bool *click, bool *active) {
    moy_input_loop_inputs(now, click, active);
}

// The quiet collect. A collection is a whole-heap mark and sweep inside
// whichever frame's allocation set it off, a tab switch or a keypress as
// often as not (#66 has its cost), so a board takes one where nobody waits
// when the heap is close to needing one: once a pause -- a frame that drew
// nothing, QUIET_MS after the last input (the idle ladder's activity, the
// dev channel's lines with it) and the last drawn frame -- it reads the heap
// (a walk of the allocation table) and collects when more than 3/4 of it is
// allocated or its longest free run is under QUIET_RUN. The heap's growth
// stays the allocator's: below that mark nothing is collected early. A
// collect that leaves the heap over the mark found it live, not garbage (a
// one-area heap a fresh boot left 4/5 full of the shelf), and the next can
// reclaim at most what was allocated since: none is taken until the heap
// has allocated another 1/32 of itself or another collect has run, or
// every pause after a keypress would mark and sweep the whole heap for
// nothing. A cart that draws every frame is never quiet, and a screen
// nobody touches is read once.
#if MOY_ON_BOARD
#define QUIET_MS 1000u
#define QUIET_RUN (16u * 1024u)
static uint32_t s_drew_at, s_checked_at;
static size_t s_retry_used;
static uint32_t s_retry_n;

static uint32_t collections(void) {
    return &moybyte_gc_pause != NULL ? moybyte_gc_pause[0] : 0u;
}

static bool over_mark(const gc_info_t *info) {
    return info->used > info->total - info->total / 4
        || info->max_free * MICROPY_BYTES_PER_GC_BLOCK < QUIET_RUN;
}
#endif

static void quiet_collect(uint32_t now, bool drew) {
    #if MOY_ON_BOARD
    if (drew) {
        s_drew_at = now;
        return;
    }
    uint32_t touched = moy_loop_idle()->idle_at;
    if (!moy_loop_vm() || (int32_t)(touched - s_checked_at) <= 0
        || now - touched < QUIET_MS || now - s_drew_at < QUIET_MS) {
        return;
    }
    s_checked_at = now;
    gc_info_t info;
    gc_info(&info);
    if (!over_mark(&info)) {
        s_retry_used = 0;
        return;
    }
    if (info.used < s_retry_used && collections() == s_retry_n) {
        return;
    }
    gc_collect();
    gc_info(&info);
    s_retry_used = over_mark(&info) ? info.used + info.total / 32 : 0;
    s_retry_n = collections();
    #else
    (void)now;
    (void)drew;
    #endif
}

#if MOY_ON_BOARD
#if MICROPY_HW_ESP_USB_SERIAL_JTAG
#include "usb_serial_jtag.h"
#endif

// The next byte off the stdin ring the console's RX ISR feeds. The USB
// Serial/JTAG ISR stops taking bytes while the ring is full and waits for a
// reader to pull the FIFO again (what the port's stdio poll does), so an
// empty ring re-polls it before it answers none.
static int b_getc(void) {
    int c = ringbuf_get(&stdin_ringbuf);
    #if MICROPY_HW_ESP_USB_SERIAL_JTAG
    if (c < 0) {
        usb_serial_jtag_poll_rx();
        c = ringbuf_get(&stdin_ringbuf);
    }
    #endif
    return c;
}
#endif

static void b_pointer(uint32_t now, bool click, bool swallow) {
    moy_input_loop_pointer(now, click, swallow);
}

static void b_present(void) {
    moy_glass_loop_present();
}

static void b_landed(void) {
    moy_glass_loop_landed();
}

static bool b_light(int level) {
    return moy_glass_loop_light(level);
}

static void b_fence(void) {
    moy_glass_loop_fence();
}

static void b_repaint(void) {
    if (moy_glass_kernel_bump != NULL) {
        moy_glass_kernel_bump();
    }
}

static void b_tail(uint32_t now, bool drew) {
    // ESP-IDF's lines an open console line held back (moy_conline.h).
    if (moy_conline_tick != NULL) {
        moy_conline_tick();
    }
    if (moy_input_loop_tail != NULL) {
        moy_input_loop_tail();
    }
    // The radio link's drain and beacon (moy_play's moy_match), in C: a
    // match's protocol makes no crossing.
    if (moy_match_kernel_poll != NULL) {
        moy_match_kernel_poll(now);
    }
    if (moy_wifi_frame != NULL) {
        moy_wifi_frame();
    }
    // A stream face's hop (native/moy_tty: SSH's and the web terminal's):
    // what its shell does in the store or across the door into Python runs
    // on this task.
    if (moy_tty_tail != NULL) {
        moy_tty_tail();
    }
    // The idle-band drain: the overlapped flush returns with bands queued,
    // and a frame the console's gate skipped never reaches the flush that
    // would drain them, so an idle frame leaves nothing in flight before
    // whatever comes next (the card, a sleep, a word). A banded compositor's
    // alone: a DSI one scans, and its fence would wait out the PPA.
    if (!drew && moy_glass_loop_idle != NULL) {
        moy_glass_loop_idle();
    }
    // The pointer's plane, every loop: the scanned buffer catches up with the
    // pointer the frame took, over a run in the kernel's front too (its
    // follower moves it between loops, moy_cursor.h's FOLLOW).
    if (moy_glass_loop_cursor != NULL) {
        moy_glass_loop_cursor();
    }
    quiet_collect(now, drew);
}

#if MOY_ON_BOARD
// The installer's request, forgotten once the OS runs (moy_ota.h, THE
// INSTALLER): weak, for an image without the network.
void moy_installer_forget(void);
#pragma weak moy_installer_forget

// The OTA confirm: the image proved itself (painted, and kept looping). One on
// trial is confirmed by `update keep` alone (moy_trial.h).
static void b_healthy(void) {
    if (moy_trial_on()) {
        return;
    }
    if (esp_ota_mark_app_valid_cancel_rollback() == ESP_OK) {
        const esp_partition_t *p = esp_ota_get_running_partition();
        printf("Moybyte OTA: marked app valid (slot %s)\n", p ? p->label : "?");
    }
    if (moy_installer_forget != NULL) {
        moy_installer_forget();
    }
}

static void b_feed(void) {
    moy_kernel_feed();
}
#endif

static void b_say(const char *line) {
    mp_hal_stdout_tx_str(line);
    mp_hal_stdout_tx_str("\r\n");
}

static bool b_overlap(moy_perf_overlap_t *out) {
    if (moy_glass_loop_overlap == NULL) {
        return false;
    }
    return moy_glass_loop_overlap(out->v, &out->has);
}

static bool b_gc(uint32_t out[3]) {
    if (&moybyte_gc_pause == NULL) {
        return false;
    }
    out[0] = moybyte_gc_pause[0];
    out[1] = moybyte_gc_pause[1];
    out[2] = moybyte_gc_pause[2];
    moybyte_gc_pause[2] = 0;            // the longest since the last read
    return true;
}

static void b_point(int32_t x, int32_t y, bool down, bool edge) {
    if (moy_input_loop_point != NULL) {
        moy_input_loop_point(x, y, down, edge);
    }
}

// The loop's tables live for the board's life, made whenever they are first
// wanted (moy_loop_alloc has no free): the region (moy_kmem.h).
static void *b_alloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_BOARD, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK);
}

// The webhost wants its Python half while it joins, serves or says goodbye,
// and the scheduler its `woken` while a service's task wants the VM and its
// tick while a timer that went off waits for it.
static uint32_t b_services(void) {
    uint32_t bits = moy_evq_wants() != 0u ? MOY_SVC_TASKS : 0u;
    if (moy_evq_rung()) {
        bits |= MOY_SVC_SCHED;
    }
    #if MOY_ON_BOARD && defined(MOY_NET_WIFI) && MOY_NET_WIFI
    moy_wc_state_t wc;
    moy_wc_state(&wc);
    moy_web_state_t web;
    moy_web_state(&web);
    if (wc.state != MOY_WC_OFF || web.listening) {
        bits |= MOY_SVC_WEB;
    }
    #endif
    return bits;
}

#if MOY_ON_BOARD
// -- the board's words (docs/history/kernel_survival_2026-10.md §7.3) -----
//
// The words that read or act on kernel state, answered in C before any
// console word. The host and the browser keep runtime/boot/dev_channel.py's
// copies, which say `-` for what a host cannot read.

#if __has_include("moy_aud.h")
#include "moy_aud.h"
#else
void moy_aud_hush(void);
#endif
#pragma weak moy_aud_hush

static const uint32_t HEAP_CAPS[3] = {
    MALLOC_CAP_SPIRAM, MALLOC_CAP_INTERNAL, MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA,
};
static const char *const HEAP_NAMES[3] = {"psram", "sram", "dma"};

// HEAPCAPS psram=T/F/L/W sram=T/F/L/W dma=T/F/L/W gc=H/V/A: per heap_caps
// set its total, free, largest free block and low-water; the GC heap's bytes
// its areas hold and its areas (read before the collect), and the bytes live
// after it. A set with no region is `-`; with no VM the gc is `-/-/-`.
static bool w_heapcaps(int argc, char **argv, const char *line) {
    (void)argc; (void)argv; (void)line;
    char out[200];
    int n = snprintf(out, sizeof(out), "HEAPCAPS");
    for (int i = 0; i < 3; i++) {
        size_t tot = heap_caps_get_total_size(HEAP_CAPS[i]);
        if (tot == 0) {
            n += snprintf(out + n, sizeof(out) - n, " %s=-", HEAP_NAMES[i]);
            continue;
        }
        n += snprintf(out + n, sizeof(out) - n, " %s=%u/%u/%u/%u", HEAP_NAMES[i],
                      (unsigned)tot, (unsigned)heap_caps_get_free_size(HEAP_CAPS[i]),
                      (unsigned)heap_caps_get_largest_free_block(HEAP_CAPS[i]),
                      (unsigned)heap_caps_get_minimum_free_size(HEAP_CAPS[i]));
    }
    if (moy_loop_vm()) {
        size_t areas = 0, held = 0;
        for (mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL;) {
            areas++;
            held += (size_t)(a->gc_pool_end
                             - (a == &MP_STATE_MEM(area) ? a->gc_alloc_table_start : (byte *)a));
            #if MICROPY_GC_SPLIT_HEAP
            a = a->next;
            #else
            a = NULL;
            #endif
        }
        gc_collect();
        gc_info_t info;
        gc_info(&info);
        snprintf(out + n, sizeof(out) - n, " gc=%u/%u/%u", (unsigned)held,
                 (unsigned)info.used, (unsigned)areas);
    } else {
        snprintf(out + n, sizeof(out) - n, " gc=-/-/-");
    }
    moy_loop_say("%s", out);
    return true;
}

// The pages a block of pages could be made of now (moy_pages.h); a build
// without a page window does not link it.
size_t moy_pages_room(void);
#pragma weak moy_pages_room

// ROOM psram=F/L/R sram=F/L gc=F/L: each heap's free bytes and its largest
// free block, and PSRAM's room, the most one block of it can hold now: its
// largest block, or where big blocks are pages (moy_pages.h) the whole pages
// its free blocks hold, if more. A heap's free bytes in pieces too small for
// what a session asks of it read here as room lost, which free alone does
// not show (#389). The gc heap's after a collect, its largest the longest
// run of free blocks in any one area. A heap this board lacks is `-`; with
// no VM the gc is `-/-`. Every other heap is one piece's: its room is its
// largest block. The code area's is the CODE line's.
static bool w_room(int argc, char **argv, const char *line) {
    (void)argc; (void)argv; (void)line;
    char out[160];
    int n = snprintf(out, sizeof(out), "ROOM");
    if (heap_caps_get_total_size(MALLOC_CAP_SPIRAM) == 0) {
        n += snprintf(out + n, sizeof(out) - n, " psram=-");
    } else {
        size_t big = heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
        size_t pages = moy_pages_room != NULL ? moy_pages_room() : 0u;
        n += snprintf(out + n, sizeof(out) - n, " psram=%u/%u/%u",
                      (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM), (unsigned)big,
                      (unsigned)(pages > big ? pages : big));
    }
    n += snprintf(out + n, sizeof(out) - n, " sram=%u/%u",
                  (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
                  (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL));
    if (moy_loop_vm()) {
        gc_collect();
        gc_info_t info;
        gc_info(&info);
        snprintf(out + n, sizeof(out) - n, " gc=%u/%u", (unsigned)info.free,
                 (unsigned)(info.max_free * MICROPY_BYTES_PER_GC_BLOCK));
    } else {
        snprintf(out + n, sizeof(out) - n, " gc=-/-");
    }
    moy_loop_say("%s", out);
    return true;
}

// mem: the GC heap after a collect.
static bool w_mem(int argc, char **argv, const char *line) {
    (void)argc; (void)argv; (void)line;
    if (!moy_loop_vm()) {
        moy_loop_say("REMOTE mem: no VM");
        return true;
    }
    gc_collect();
    gc_info_t info;
    gc_info(&info);
    moy_loop_say("REMOTE mem live=%uk free=%uk", (unsigned)(info.used / 1024),
                 (unsigned)(info.free / 1024));
    return true;
}

// kstop N [stop] (§7.5): the VM service's soft reset N times, the console
// booting between, a KSTOP line of the heaps before and after each teardown.
// `stop`: each a real stop and start instead (docs/history/kernel_cartpath_2026-10.md
// section 5), with a third line while the VM is down. DEV.
static bool w_kstop(int argc, char **argv, const char *line) {
    (void)line;
    int n = argc > 1 ? atoi(argv[1]) : 1;
    if (n < 1) {
        n = 1;
    }
    bool stop = argc > 2 && strcmp(argv[2], "stop") == 0;
    moy_loop_say("REMOTE kstop %d%s", n, stop ? " stop" : "");
    if (stop) {
        moy_kernel_kstop_stop(n);
    } else {
        moy_kernel_kstop(n);
    }
    moy_loop_end(MOY_LOOP_EXIT);
    return true;
}

// vmstop [force|need]: DEV. `force` makes the stop verdict's fit check read as
// failing (native/moy_play/moy_play_stop.c), so a board where a cart fits can
// still be made to stop the VM for it; `need` is the policy as it ships. Bare:
// which is in force.
#if __has_include("moy_play.h")
#include "moy_play.h"
#else
void moy_play_stop_force(bool on);
bool moy_play_stop_forced(void);
#endif
#pragma weak moy_play_stop_force
#pragma weak moy_play_stop_forced

static bool w_vmstop(int argc, char **argv, const char *line) {
    (void)line;
    if (moy_play_stop_force == NULL) {
        moy_loop_say("REMOTE vmstop: absent");
        return true;
    }
    if (argc > 1) {
        moy_play_stop_force(strcmp(argv[1], "force") == 0);
    }
    moy_loop_say("REMOTE vmstop %s", moy_play_stop_forced() ? "force" : "need");
    return true;
}

// heapwalk [int|all|gaps|who|split|trace|made|stop [all]|off]: DEV. PSRAM's large used and
// free blocks by address, now; `int` internal SRAM's; `all` every
// block of PSRAM, free ones too; `gaps` the used blocks
// that part PSRAM's free space (moy_kernel_heapwalk_gaps); `who` starts recording who
// makes each block of internal SRAM and `split` names the ones that part its
// free space (moy_kmem.h, THE SPLITTERS); `trace` starts naming each new block's
// maker (a debug image's) and `made` prints every one held; `stop` walks PSRAM again at each stop's down point
// and its run's end, `all` with every used block (moy_kernel_heapwalk).
static bool w_heapwalk(int argc, char **argv, const char *line) {
    (void)line;
    if (argc > 1 && strcmp(argv[1], "trace") == 0) {
        int t = moy_kernel_heapwalk_trace();
        moy_loop_say("REMOTE heapwalk trace %s",
                     t > 0 ? "on" : t == 0 ? "refused" : "not in this image");
        return true;
    }
    if (argc > 1 && strcmp(argv[1], "made") == 0) {
        moy_loop_say("REMOTE heapwalk made %d", moy_kernel_heapwalk_made("made"));
        return true;
    }
    if (argc > 1 && strcmp(argv[1], "all") == 0) {
        moy_kernel_heapwalk_all("all");
        moy_loop_say("REMOTE heapwalk all");
        return true;
    }
    if (argc > 1 && strcmp(argv[1], "gaps") == 0) {
        moy_kernel_heapwalk_gaps("gaps");
        moy_loop_say("REMOTE heapwalk gaps");
        return true;
    }
    if (argc > 1 && strcmp(argv[1], "who") == 0) {
        moy_loop_say("REMOTE heapwalk who %d", moy_kmem_who_start());
        return true;
    }
    if (argc > 1 && strcmp(argv[1], "split") == 0) {
        moy_loop_say("REMOTE heapwalk split %d", moy_kmem_splitters("now"));
        return true;
    }
    if (argc > 1 && strcmp(argv[1], "int") == 0) {
        moy_kernel_heapwalk_int("int");
        moy_loop_say("REMOTE heapwalk int");
        return true;
    }
    if (argc > 1) {
        bool on = strcmp(argv[1], "stop") == 0;
        bool all = on && argc > 2 && strcmp(argv[2], "all") == 0;
        moy_kernel_heapwalk_at_stop(on, all);
        moy_loop_say("REMOTE heapwalk at stop %s", on ? (all ? "all" : "on") : "off");
        return true;
    }
    moy_kernel_heapwalk("now");
    moy_loop_say("REMOTE heapwalk");
    return true;
}

// hush: every audio session silent from the next block; nothing is closed.
static bool w_hush(int argc, char **argv, const char *line) {
    (void)argc; (void)argv; (void)line;
    if (moy_aud_hush == NULL) {
        moy_loop_say("REMOTE hush: no audio on this board");
        return true;
    }
    moy_aud_hush();
    moy_loop_say("REMOTE hush");
    return true;
}

static const moy_devch_word_t BOARD_WORDS[] = {
    {"heapcaps", w_heapcaps},
    {"room", w_room},
    {"mem", w_mem},
    {"kstop", w_kstop},
    {"vmstop", w_vmstop},
    {"heapwalk", w_heapwalk},
    {"hush", w_hush},
};
#endif

static moy_loop_ops_t s_ops;

// A fresh VM is up: the loop's stages are the board's again.
#if MOY_ON_BOARD
static void window_end(void);
#endif

void moy_loop_board_vm_start(void) {
    #if MOY_ON_BOARD
    window_end();
    #endif
    memset(&s_ops, 0, sizeof(s_ops));
    s_ops.ticks_ms = b_ms;
    s_ops.ticks_us = b_us;
    s_ops.sleep_ms = b_sleep;
    s_ops.inputs = moy_input_loop_inputs != NULL ? b_inputs : NULL;
    #if MOY_ON_BOARD
    s_ops.getc = b_getc;
    s_ops.healthy = b_healthy;
    s_ops.feed = b_feed;
    #endif
    s_ops.pointer = moy_input_loop_pointer != NULL ? b_pointer : NULL;
    s_ops.present = moy_glass_loop_present != NULL ? b_present : NULL;
    s_ops.landed = moy_glass_loop_landed != NULL ? b_landed : NULL;
    s_ops.backlight = moy_glass_loop_light != NULL ? b_light : NULL;
    s_ops.fence = moy_glass_loop_fence != NULL ? b_fence : NULL;
    s_ops.repaint = b_repaint;
    s_ops.tail = b_tail;
    s_ops.say = b_say;
    s_ops.overlap = b_overlap;
    s_ops.gc_pauses = b_gc;
    s_ops.point = b_point;
    s_ops.alloc = b_alloc;
    s_ops.services = b_services;
    moy_loop_init(&s_ops, 60);
    #if MOY_ON_BOARD
    moy_devch_words(BOARD_WORDS, (int)(sizeof(BOARD_WORDS) / sizeof(BOARD_WORDS[0])));
    #endif
    moy_idle_t *d = moy_loop_idle();
    d->can_dim = s_ops.backlight != NULL;
    moy_loop_set_vm(true);
}

// The VM is going: no upcall from here on, and none of its objects held.
void moy_loop_vm_clear(void);
#if __has_include("moy_glass_loop.h")
#include "moy_glass_loop.h"
#else
void moy_glass_loop_clear(void);
#endif
#pragma weak moy_glass_loop_clear

void moy_loop_board_vm_stop(void) {
    moy_loop_set_vm(false);
    moy_loop_vm_clear();
    if (moy_glass_loop_clear != NULL) {
        moy_glass_loop_clear();
    }
}

// The console registered its upcalls: run its frames until the dev channel
// asks for the REPL, a Ctrl-C arrives, or the upcalls go. The interrupt
// character is armed for the loop's whole life: pyexec arms it only while
// main.py runs, and the loop runs after main.py returned. The serial ISR then
// takes a 0x03 as a scheduled KeyboardInterrupt (a run in the kernel's front
// ends with why SERIAL first), and `recv` disarms it for its payload.
int moy_loop_board_run(void) {
    #if MOY_ON_BOARD && MICROPY_KBD_EXCEPTION
    mp_hal_set_interrupt_char(3);       // Ctrl-C
    #endif
    for (;;) {
        nlr_buf_t nlr;
        int r;
        if (nlr_push(&nlr) == 0) {
            r = moy_loop_run();
            nlr_pop();
        } else {
            mp_obj_t exc = MP_OBJ_FROM_PTR(nlr.ret_val);
            if (mp_obj_is_subclass_fast(MP_OBJ_FROM_PTR(mp_obj_get_type(exc)),
                                        MP_OBJ_FROM_PTR(&mp_type_KeyboardInterrupt))) {
                r = MOY_LOOP_INTERRUPT;
            } else {
                mp_printf(&mp_plat_print, "Moybyte loop error: ");
                mp_obj_print_exception(&mp_plat_print, exc);
                continue;
            }
        }
        #if MOY_ON_BOARD
        #if MICROPY_KBD_EXCEPTION
        mp_hal_set_interrupt_char(-1);
        #endif
        moy_kernel_rest();      // a loop that ended is not a hang
        #endif
        return r;
    }
}

#if MOY_ON_BOARD
// THE LOOP TASK (native/moy_kernel/moy_loop.h): while no VM runs --
// the soft reset's window today, sprint 4's stops tomorrow -- a small kernel
// task drives the kernel's own frame, pinned to the VM's core at the VM's
// priority. It is created when the window opens (after the teardown has
// fenced the glass) and deletes itself when the next VM is up, so its stack
// is internal SRAM only while no VM runs, in place of the VM task's. Its
// frame makes no upcall: the kernel's plain web-console screen while the web
// console serves, and nothing else yet.
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/idf_additions.h"
#include "esp_task.h"

#define MOY_LOOP_TASK_PERIOD_MS 16

bool moy_kernel_plain_web(void);

static volatile bool s_window;      // no VM runs: the task drives the frame
static volatile bool s_task_up;     // the task exists
static uint32_t s_window_frames;

static void loop_task(void *arg) {
    (void)arg;
    bool drawn = false;
    while (s_window) {
        if (!drawn) {
            drawn = moy_kernel_plain_web();
        }
        s_window_frames++;
        vTaskDelay(pdMS_TO_TICKS(MOY_LOOP_TASK_PERIOD_MS));
    }
    s_task_up = false;
    moy_task_delete(MOY_TASK_LOOP, NULL);
}

void moy_loop_board_window(void) {
    // A stop's window is the VM task's own: it drives the kernel's frame
    // itself until the next VM (moy_loop_board_down).
    if (s_task_up || moy_kernel_stop_pending()) {
        return;
    }
    s_window = true;
    s_task_up = true;
    if (!moy_task_spawn(MOY_TASK_LOOP, loop_task, NULL, NULL)) {
        s_task_up = false;
        s_window = false;
    }
}

// The next VM is up: the task ends before anything of the VM's draws.
static void window_end(void) {
    s_window = false;
    for (int i = 0; s_task_up && i < 100; i++) {
        vTaskDelay(1);
    }
}

uint32_t moy_loop_board_window_frames(void) {
    return s_window_frames;
}

// -- the VM stopped (docs/history/kernel_cartpath_2026-10.md section 5.3) -------------
//
// The stages the VM service task drives while no VM runs: the kernel's input
// table, the dev channel over the stdin ring, the tail's services, the
// watchdog, and a line out through the C library's stdout (no GIL, no VM's
// stream). The interrupt character is the kernel's: 0x03 off the ring ends
// the run in front with why SERIAL, which starts the next VM. No present: the
// run in front presents its own frames.

#if __has_include("moy_play.h")
#include "moy_play.h"
#else
bool moy_play_front_end(int why);
#endif
#pragma weak moy_play_front_end

static bool s_serial;               // a Ctrl-C came while the VM was down

static int d_getc(void) {
    int c = b_getc();
    while (c == 3) {
        s_serial = true;
        if (moy_play_front_end != NULL) {
            moy_play_front_end(5);          // MOY_PLAY_END_SERIAL
        }
        c = b_getc();
    }
    return c;
}

// Whether a Ctrl-C came since the VM went down (the stopped run's end reads it).
bool moy_loop_board_serial(void) {
    return s_serial;
}

static void d_sleep(uint32_t ms) {
    if (ms > 0) {
        vTaskDelay(moy_ticks_by(ms));
    }
}

static void d_say(const char *line) {
    moy_kernel_say(line);
}

static moy_loop_ops_t s_down;

void moy_loop_board_down(void) {
    s_serial = false;
    // No VM: a shell's run is its caller's (moy_sh_board_run), never parked
    // on a loop job. The loop starts out with one, and the floor, which no
    // VM ever ran before, would otherwise park a run no frame resumes (#354).
    moy_loop_set_vm(false);
    memset(&s_down, 0, sizeof(s_down));
    s_down.ticks_ms = b_ms;
    s_down.ticks_us = b_us;
    s_down.sleep_ms = d_sleep;
    s_down.inputs = moy_input_loop_inputs != NULL ? b_inputs : NULL;
    s_down.getc = d_getc;
    s_down.feed = b_feed;
    s_down.tail = b_tail;
    s_down.say = d_say;
    s_down.point = b_point;
    s_down.alloc = b_alloc;
    #if MICROPY_KBD_EXCEPTION
    mp_hal_set_interrupt_char(-1);
    #endif
    moy_loop_set_ops(&s_down);
}

// The loop ended: say why, and answer whether the VM resets now (a
// SystemExit reached an upcall: `kstop`'s cycle). A Ctrl-C is a developer
// asking for the REPL, which proves this start as the first frame would have.
bool moy_loop_board_ended(int r) {
    if (r == MOY_LOOP_EXIT || r == MOY_LOOP_STOP) {
        return true;
    }
    if (r == MOY_LOOP_QUIT) {
        printf("Moybyte desktop: serial quit -> REPL\n");
    } else if (r == MOY_LOOP_INTERRUPT) {
        printf("Moybyte desktop interrupted -> REPL\n");
        moy_kernel_boot_ok();
    }
    return false;
}
#endif
