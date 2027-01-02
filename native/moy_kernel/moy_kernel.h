// moy_kernel: the kernel's entry, its crash intake and its recovery floor, as
// the binding (modmoy_kernel.c) reaches them. moy_kernel.c has the entry's
// design; this header holds the rules every kernel module keeps. The kernel's
// decisions (its language, why the apps stay Python) are this directory's
// README.
//
// HANDLES, NOT OBJECTS. Kernel state holds no runtime's object beyond a call.
// A runtime holds integer handles -- index plus generation, moy_htab.h --
// validated against a live table on every use, so a handle that outlived its
// VM fails loudly ("loud beats corrupt"). That is what makes a VM stop safe.
// (The surface model's graveyard buried per-object generations because a web
// client's cache aliased a recreated surface; here the table's owner checks
// every use and there is no remote cache.)
//
// RESULT CODES. 0 is OK: every module's MOY_<M>_OK is 0
// (tests/test_os_table.py holds it), and a code is the module's own, in its
// own enum. A function that answers only how it went answers its code; one
// that answers a value (a count, a length, a handle) answers it, or a
// refusal below 0, and its header says which: the app ABI's rows answer
// -MOY_APP_<code> (moy_app.h), moy_crypto.h's bodies their MOY_CRYPTO_E*.
// What a compiled program reads for the app ABI's and the event queue's
// codes is a column of native/os_calls.json (its errors and evq_errors),
// generated into moy_app_err.h and moy_evq_codes.h for both tiers'
// numberings: no tier maps a code by hand.
//
// KERNEL DATA IS PSRAM. Moving state out of the GC heap into C can be a net
// internal SRAM loss (.bss, task stacks and small mallocs land internal, and
// the S3's internal budget is shared with WiFi, BLE and the panel's DMA), so
// kernel data is placed in PSRAM unless it is latency-bound (on a board built
// without PSRAM that placement is the one internal heap: moy_platform.h). Every block is
// one moy_kalloc call that states its lifetime and whose flags name its
// placement (moy_kmem.h);
// tests/test_native_platform.py holds every native allocation to it. The
// kernel's share is configuration (native/moy_play/moy_play.h, "the shares").
//
// STOPPING THE VM. The VM runs the console; the kernel stops it for a run
// that needs no VM when moy_play.h's verdict says so, and a board without the
// lever (the P4s) never stops it. EMBED, NOT FORK (owner, 2026-10-05): MicroPython is a service
// the kernel starts and stops on its own task inside the esp32 port's build
// (MICROPY_ESP_IDF_ENTRY renames the port's app_main). A fork would rebase a
// multi-hunk patch over mp_task on every tag bump and inherit a teardown list
// wrong for a stop with the kernel up; the embed links against the port's
// functions, so a rename fails the build, and mp_task_calls.txt with
// tools/mp_task_calls.py fails it when the tag's call list moves (v1.29.0
// drops machine_timer_deinit_all, so the stop stops timers itself). The ORDER
// of a stop: the app's close(); the cooperative stops (threads joined,
// moycore's close() -- which ends a wasm session and frees the Lua state, the
// Lua services on their tasks kept (moycore_svc_vm_stop) -- the flush feeder drained and
// the fold disarmed, async copies waited, the compositor a run covers on
// forgotten: moy_glass_vm_stop); the port's
// deinit list, with the pin sweep replaced by one that removes only the pins
// a Python handler holds, so the kernel's GPIO ISRs survive; gc_sweep_all,
// whose finalisers close files, sockets, I2S and SD and return the glass rows
// Python held (moy_glass_vm_swept; the theme fonts, moy_text_vm_stop); the
// VM's processes' event queues closed (moy_evq_vm_stop) and the input
// table's readers freed (moy_input_vm_stop); the native-code arena freed;
// mp_deinit; the VM's leases dropped (moy_lease_vm_stop, a soft reset's
// too), which closes the drivers a VM process held (the microphone, the LoRa
// radio, the BLE central's scan and connection); the root section ZEROED (a stale root would mark whatever sits
// at its address in the next first area); the first heap area freed; the
// console's stdin ring and the interrupt character taken by the kernel, which
// drains the ring and re-polls the USB FIFO while no VM runs (a host writing
// through a stop otherwise stalls the console's input for good). The VM's task
// is NOT deleted: it drives the kernel's frame with no VM until the stop's run
// ends, then starts the next VM (a RETURN start). What C owns survives: the
// input task, the BLE central, the ESP-NOW link and its ring, the WiFi station
// and its rows of the lease table, the card's FATFS and the internal flash volume, the
// driver buffers and native tasks (the audio task silences the cart's sound). A
// stop is refused while a Python owner holds a WiFi lease or a hardware lease
// (moy_lease.h's MOY_LEASE_VM) or an OTA write runs.
// An app that is stopped comes back from persisted state: close() is the
// leaving hook, commit() the forced save, open() re-enters.

#ifndef MOY_KERNEL_H
#define MOY_KERNEL_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_crash.h"

// How this boot started the VM: MOY_BOOT_START, SAFE or REPL.
int moy_kernel_mode(void);

// The console painted its first frame (DeviceBoot.first_frame), or a
// developer's Ctrl-C asked for the REPL: this start is not a failed one.
void moy_kernel_boot_ok(void);

// The guarded call's timer made (modmoy_guard.c), at the boot.
bool moy_guard_ready(void);

// What the console's boot said when it failed, for the record.
void moy_kernel_boot_failed(const char *what);

// The ledger's OPEN id for a role, mirrored into RTC memory.
void moy_kernel_arm(int role, const char *id);
// The process the armed GAME runs as: a record of the game names it.
void moy_kernel_arm_pid(uint32_t pid);
// What a crash now would name: its role (NONE: nothing), id and process.
int moy_kernel_armed(const char **id, uint32_t *pid);
// The crash count's limit (moy_crash.h's THE CRASH COUNT): `n` 0..32 sets it
// (0: never), -1 reads it; the limit, and the count so far at *count.
int moy_kernel_crash_limit(int n, int *count);

// The last crash this board recorded (NVS), or NULL. `fresh`: the record this
// boot's intake took, once.
const moy_crash_rec_t *moy_kernel_last_crash(void);
const moy_crash_rec_t *moy_kernel_take_crash(void);
// The same record while nobody has taken it.
const moy_crash_rec_t *moy_kernel_fresh_crash(void);

// An update in its first starts, which has not confirmed itself: a restart is
// the bootloader's word to go back.
bool moy_kernel_unconfirmed(void);

// Somebody opened a cart or an app: a crash from here on is not the boot's
// own doing. And the wallpaper cart the desk runs, NULL for none (moy_crash.h,
// WHAT THE BOOT STARTS BY ITSELF).
void moy_kernel_opened(void);
void moy_kernel_backdrop(const char *id);
// Service `pid` starts (moy_crash.h, a record's `young`).
void moy_kernel_service(uint32_t pid);

// The core dump the last panic wrote to flash: its size, 0 for none (no
// partition on this board's table, or a dump whose checksum fails). Clearing
// erases it: true once it is gone.
uint32_t moy_kernel_dump(void);
bool moy_kernel_dump_clear(void);

// This image: the first four bytes of its ELF's SHA-256, as a crash record
// names it (`build`), so a record kept in the store can say which image made it.
uint32_t moy_kernel_build(void);

const char *moy_kernel_reset_name(int reason);

// The task watchdog the console's frame feeds (#160): feed once per frame (the
// first subscribes the VM task), rest when the loop ends. watchdog() answers
// whether it is armed, its timeout, and the longest gap between two feeds and
// the feeds counted since armed (or since `reset`).
void moy_kernel_feed(void);
void moy_kernel_rest(void);
// The start, on a board with a panel: watched from before first light, a
// minute long, fed by the store's ticks; `watch_started` ends that, and the
// loop's first frame arms the frame's own.
void moy_kernel_watch_start(void);
void moy_kernel_watch_started(void);
bool moy_kernel_watchdog(uint32_t *timeout_ms, uint32_t *max_gap_ms, uint32_t *frames, bool reset);
// A wait on the VM task that ends by itself, may outlast the timeout and has
// no turn to feed in (lwIP's name lookup): off the watchdog around it. False
// where the caller's task is not the watched one, which then calls no `on`.
bool moy_kernel_watch_off(void);
void moy_kernel_watch_on(void);

// MOY_TEST_TURN's card gate, on a board whose card shares the panel's bus.
void moy_lcd_card_gate(int on);
// Dev only: arm a MOY_TEST_* one-shot and restart; crash the board now, or
// `after_us` from now while the caller goes on (from the esp_timer task).
void moy_kernel_test_restart(int test);
// Every core locked up where no interrupt reaches it, till the watchdog's
// second stage resets the chip (moy_crash.h, A RESET WITH NO RECORD).
void moy_kernel_lock(void);
void moy_kernel_test_crash(bool abort_not_fault, uint32_t after_us);
// A P4's restart with the other core amid a cache sync: moy_kernel.test("sync").
void moy_kernel_test_sync(void);

// kstop: N soft resets of the VM service, counted (the dev channel's word),
// heapcaps printed before and after each. Test-only, never in a kid's
// vocabulary: the executable guard that a teardown leaves the kernel's drivers
// alive, with moy_loop_task presenting across each window. `kstop N stop` runs
// N real VM stops instead, each printing a third line, `KSTOP i/n down`, with
// the heaps read while no VM runs and the route and lease set before the stop
// read back (`route=kstop lease=kstop`); the start after it is a RETURN start.
// When the kernel lit the glass with the logo, ms after the app's start
// (esp_timer's clock, moy_kernel_app_ms); 0: it did not.
uint32_t moy_kernel_lit_ms(void);
// When app_main began, ms after a power-on on the RTC's clock: the ROM, the
// bootloader's image check and load, and the IDF's start before it; 0 after
// any other reset. The other times here (the stamps, first light) are on
// esp_timer, which starts a few ms before app_main.
uint32_t moy_kernel_app_ms(void);
void moy_kernel_kstop(int n);
// The console proved itself again: true while kstop has a reset left to run.
bool moy_kernel_kstop_next(void);

// THE VM STOP (docs/history/kernel_cartpath_2026-10.md section 5). moy_kernel_stop
// makes the next teardown a stop -- MOY_STOP_RUN for the run the Player
// launched, MOY_STOP_KSTOP for `kstop N stop` -- and ends the loop with
// MOY_LOOP_STOP at the frame's end. How the running VM started: BOOT (power-on,
// a soft reset) or RETURN (after a stop: the kernel's tables and the resume
// record are as the stopped VM left them).
enum { MOY_STOP_NONE = 0, MOY_STOP_KSTOP = 1, MOY_STOP_RUN = 2 };
enum { MOY_START_BOOT = 0, MOY_START_RETURN = 1 };
void moy_kernel_stop(int why);
int moy_kernel_stop_pending(void);
int moy_kernel_start(void);
// `kstop N stop`: N real stops and starts with no cart, each with a route and
// a lease set on the kernel's tables before it and read back after.
void moy_kernel_kstop_stop(int n);
// The resume record: what the launcher writes before a stop and reads at the
// return start (its place on the shelf, the Python services to start again and
// the services the stop kept running), PSRAM, never flash.
#define MOY_KERNEL_RESUME_MAX 512
void moy_kernel_resume_set(const char *text, size_t n);
size_t moy_kernel_resume(const char **text);
// A line out through the kernel's serial path, with no VM's stream.
void moy_kernel_say(const char *line);
// One line of the heaps: `tag 1/1 when psram=FREE/LARGEST int=... dma=...`
// and `extra` (the gate's PSRAM reading after a stop is "STOP 1/1 down").
void moy_kernel_heaps(const char *tag, const char *when, const char *extra);
// DEV: PSRAM's large blocks by address (`HEAPWALK tag used|free ADDR SIZE`),
// now, or (`at_stop`) before every heaps line read at a stop's down point and
// at its run's end; `all` lists every used block, not only the large.
void moy_kernel_heapwalk(const char *tag);
void moy_kernel_heapwalk_int(const char *tag);
void moy_kernel_heapwalk_all(const char *tag);     // every block of PSRAM, free ones too
void moy_kernel_heapwalk_at_stop(bool on, bool all);
// THE GAPS (moy_kernel.c): PSRAM's free blocks that can hold a page, and the
// used blocks that part them.
void moy_kernel_heapwalk_gaps(const char *tag);
// Start THE TRACE (moy_kernel.c): 1 started, 0 refused, -1 not in this image.
int moy_kernel_heapwalk_trace(void);
int moy_kernel_heapwalk_made(const char *tag);     // the records held, or -1

// THE START'S STAMPS (docs/history/kernel_cartpath_2026-10.md section 5.5): ms after
// the app's start (esp_timer's clock; moy_kernel_app_ms is the boot before it)
// of each part of a VM's start. EXIT is the last VM's end -- the
// stopped run's end at a RETURN start, the teardown's first moment at a soft
// reset, 0 at a boot -- and clears the rest; VM is the next VM's mp_init;
// IMPORTS, WS and WIRED are the console's (desktop_spine: its build begins,
// the Workstation is built, the wiring is done); FRAME is boot_ok, the first
// frame the new VM drew (the first after each VM only). 0: not reached.
enum {
    MOY_STAMP_EXIT = 0, MOY_STAMP_VM = 1, MOY_STAMP_IMPORTS = 2, MOY_STAMP_WS = 3,
    MOY_STAMP_WIRED = 4, MOY_STAMP_FRAME = 5, MOY_STAMPS = 6,
};
void moy_kernel_stamp(int part);
const uint32_t *moy_kernel_stamps(void);

// THE KERNEL'S SMALL-BLOCK POOL (moy_kernel.c) is THE REGION (moy_kmem.h):
// the BOARD blocks of any size and the small KEPT ones (moy_kmem_route), made
// at the start below every area a VM holds, so a lasting block made while a
// VM is up does not split the free run a VM's stop gives the next cart (#224,
// native/moy_kernel/memory_lifetimes_2026-12.md). A board that measured its
// region's use (moy_kernel.kpool()'s high water over a full suite) sizes it
// with MOY_KPOOL_REGION in its
// mpconfigboard.h; another takes a MOY_KPOOL_SHARE'th of PSRAM and at least
// MOY_KPOOL_BYTES. A board built without PSRAM keeps no region
// (moy_platform.h): its 64 KB would be a fifth of the one internal heap WiFi
// shares.
#define MOY_KPOOL_BYTES (64u * 1024u)
#define MOY_KPOOL_SHARE 64u
// A zeroed block from the pool, or NULL: the pool full (a miss), or no pool.
void *moy_kpool_alloc(size_t n);
// Frees `p` when it is the pool's: false when it is not.
bool moy_kpool_free(void *p);
// The bytes a block of the pool holds, or 0 for a block the pool did not give.
size_t moy_kpool_size(const void *p);
// (its bytes, bytes in use at the high water, allocations the pool could not
// take); false, the size and high water 0, when there is no pool.
bool moy_kpool_stats(size_t *size, size_t *high, uint32_t *misses);
// The bytes in use now, 0 when there is no pool.
size_t moy_kpool_used(void);
// THE CABLE'S RING: the stdin ring a console takes from the pool at its first
// push over the cable and keeps until a restart (native/moy_serial, 32 KB
// where MOY_SERIAL_RING_BYTES asks for it). A console nobody pushes to never
// has it, and every on-glass suite does, so the pool's size is judged by the
// high water without it (tests/glass/test_perf.py), and both are recorded.
// moy_kpool_ring: a ring of `n` bytes was made when the high water was
// `before`.
void moy_kpool_ring(size_t before, size_t n);
size_t moy_kpool_high_less_ring(size_t high);

// Whether a Python thread beside the VM's own lives, by the port's name for
// them (mpthreadport.c).
bool moy_kernel_py_threads(void);

#endif // MOY_KERNEL_H
