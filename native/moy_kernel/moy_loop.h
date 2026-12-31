// moy_loop: the console's frame, the kernel's (#224 sprint 3). One function,
// every tier: a board's VM service calls moy_loop_run()
// where the port would enter its REPL, the browser's worker and the host call
// moy_loop_step() once a frame, and Python is what the frame calls UP into.
//
// THE ORDER is the invariant the Python FrameLoop guarded, now one copy in C:
//
//   pump head -> inputs (EVERY source, the merge, the pointer's place) ->
//   dev channel -> idle ladder (after every input, so the waking touch is
//   swallowed) -> pointer (click latch + tick) -> present (pre-frame buffer
//   work: the P4's present_pending) -> the three console upcalls
//   (handle_input, handle_pointer, then `landed` -- the composites that landed
//   meanwhile shown -- and frame) -> the first-frame backlight gate ->
//   pump tail (first light's report, the OTA confirm) -> tail (the per-frame
//   services) -> pace -> account (PERF, the stage meters' window) -> the
//   watchdog feed -> the pacing sleep.
//
// Draws over the console (the perf HUD, runtime/system/perf_hud.py) land inside the
// frame upcall, through the system canvas, before its end_frame: the P4's
// last-write rule (#58).
//
// WHAT RUNS IT. A tier gives the loop its stages as an ops table (every entry
// optional: a stage with no op is never metered, so it reads as absent, not
// as free) and its upcalls through one dispatcher (moy_loop_set_upcall). The
// upcalls themselves are the binding's: on a VM they are root pointers the
// console's boot registered, cleared when the VM goes, and refused while none
// runs. The loop's state is one static struct, so the task or thread that
// calls step() may change between any two frames.
//
// WHY IT IS SAFE (2026-10-07). A VM cannot tear itself down with its own
// frames under a loop, so on a board moy_loop_run is the OUTERMOST frame of
// the VM service task: the console's Python boot registers the upcalls and
// RETURNS, the service calls moy_loop_run() where mp_task would enter its REPL,
// and the loop calls Python back on the same task. No Python frame is below
// the loop, so the teardown list runs with nothing of the loop's on the stack.
// Across a soft reset's window a small kernel task, moy_loop_task (internal
// stack, the VM's core), drives the frame, so the glass keeps presenting while
// the VM restarts. A VM STOP is not that window: the VM service task itself,
// never deleted, steps the loop with no VM until the stop's run ends, and
// moy_loop_task is not created. So the loop adds no task while the VM runs,
// and the kernel holds no more internal SRAM stopped than running; and both
// tasks that may drive the loop have internal stacks, so an internal-flash
// write from the loop needs no deferral. In the browser and on the host each
// frame is one moy_loop_step of the DRIVER tier (moy_loop.drive: no stages but
// the clock, the three console upcalls, an upcall's exception handed back to
// the harness), under runtime/run/host_api.py's ConsoleDriver.frame.
//
// THE PUMP is FramePump in C: the clamped dt, the cadence debt, the
// sleep-overshoot slack against the 10 ms FreeRTOS tick, and the published
// slot the stage budgets are cut from (moy_loop_pump, moy_loop_pace).
//
// UPCALLS ARE COUNTED BY CLASS, per frame and in total: CONSOLE is the draw
// stack's three and the console's dev words; APP an app's hooks; DRIVER a
// tier's harness; SERVICE a kernel service calling Python (the webhost's
// Python routes, the link's netplay drain) -- zero on a frame where nothing
// asked for it, which is the gate. REFUSED is an upcall attempted while no VM
// runs or nothing is registered for it: answered ABSENT, and counted, so a
// path that still reaches for Python shows on a run that has none. ROLE is a
// compiled app's call of a role row the Python console serves (the ROLE door,
// moy_loop_role), one per call.

#ifndef MOY_LOOP_H
#define MOY_LOOP_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_idle.h"
#include "moy_perf.h"

// moy_loop_step's answers.
enum {
    MOY_LOOP_OK = 0,
    MOY_LOOP_QUIT = 1,          // the dev channel asked for the REPL
    MOY_LOOP_INTERRUPT = 2,     // a Ctrl-C reached an upcall
    MOY_LOOP_STOPPED = 3,       // no stages, or a VM with no upcalls registered
    MOY_LOOP_EXIT = 4,          // a SystemExit reached an upcall: the VM's soft reset
    MOY_LOOP_STOP = 5,          // the kernel stops the VM (moy_kernel_stop)
};

// The upcalls the loop makes, and their classes.
enum {
    MOY_UP_INPUT = 0,           // ws.router.handle_input()
    MOY_UP_POINTER = 1,         // ws.router.handle_pointer()
    MOY_UP_FRAME = 2,           // ws.frame(dt) -> the console's frames drawn
    MOY_UP_WORD = 3,            // a dev-channel line the kernel's words left
    MOY_UP_SERVICE = 4,         // a kernel service's Python half
    MOY_UP_COUNT = 5,
};

enum {
    MOY_UPC_CONSOLE = 0,
    MOY_UPC_APP = 1,
    MOY_UPC_DRIVER = 2,
    MOY_UPC_SERVICE = 3,
    MOY_UPC_REFUSED = 4,
    MOY_UPC_ROLE = 5,
    MOY_UPC_CLASSES = 6,
};

// What an upcall answers: >= 0 is its value (the frame's: the console's
// frames-drawn counter), these are its failures.
#define MOY_UP_RAISED (-1)       // an exception, reported and survived
#define MOY_UP_INTERRUPTED (-2)  // KeyboardInterrupt: the loop ends
#define MOY_UP_ABSENT (-3)       // nothing registered, or no VM
#define MOY_UP_EXIT (-4)         // SystemExit: the loop ends, the VM resets

// The stages, metered against shares of the pacing slot (#210). Same names
// and budgets as the Python meter this replaces.
enum {
    MOY_ST_INPUTS, MOY_ST_DEV, MOY_ST_IDLE, MOY_ST_POINTER, MOY_ST_PRESENT,
    MOY_ST_FRAME, MOY_ST_BACKLIGHT, MOY_ST_PUMP_TAIL, MOY_ST_TAIL, MOY_ST_PACE,
    MOY_ST_ACCOUNT, MOY_ST_COUNT,
};

typedef struct {
    uint32_t (*ticks_ms)(void);
    uint32_t (*ticks_us)(void);
    void (*sleep_ms)(uint32_t ms);
    // Every input source, the merge, the pointer's place: the frame's click
    // and whether anything was touched (the idle ladder's activity).
    void (*inputs)(uint32_t now, bool *click, bool *active);
    // The next byte the dev channel's line reader may take, or -1.
    int (*getc)(void);
    // The click into the pointer and its tick; `swallow`: the press that woke
    // the screen is dropped.
    void (*pointer)(uint32_t now, bool click, bool swallow);
    void (*present)(void);
    // Before the console's frame upcall draws: show the frames whose
    // composites landed since `present` (NULL: none).
    void (*landed)(void);
    // The panel light, 0..255. Answers false where a level between off and
    // full is not possible (the dim rung is then absent).
    bool (*backlight)(int level);
    // No panel transfer in flight (the fence before first light).
    void (*fence)(void);
    // The idle ladder asks for a repaint: move the kernel epoch.
    void (*repaint)(void);
    // The first frame reached the glass, `ms` after the loop started.
    void (*first_light)(uint32_t ms);
    // The per-frame services at the tail; `drew` says a frame went out.
    void (*tail)(uint32_t now, bool drew);
    // The board's frame accounting beside the kernel's (its diag lines).
    void (*account)(uint32_t now, uint32_t elapsed, uint32_t sleep_ms);
    // The OTA confirm's two questions answered; called once.
    void (*healthy)(void);
    void (*feed)(void);
    // A line for serial (the loop's own reports, the kernel words' answers).
    void (*say)(const char *line);
    // The PERF line, where a board sends it somewhere besides serial too.
    void (*perf_line)(const char *line);
    // The compositor's overlap counters and the collector's pauses, for the
    // PERF line; false (or NULL) where the board has none.
    bool (*overlap)(moy_perf_overlap_t *out);
    bool (*gc_pauses)(uint32_t out[3]);
    // A dev-channel gesture's pointer sample into the channel's input source.
    void (*point)(int32_t x, int32_t y, bool down, bool edge);
    // The loop's own memory (PSRAM on a board); NULL: malloc.
    void *(*alloc)(size_t n);
    // The kernel services that want their Python half this frame (a bit
    // each, MOY_SVC_*), beside the ones the console asked for.
    uint32_t (*services)(void);
} moy_loop_ops_t;

// The services a frame's tail calls up into while they are live: the
// webhost's Python routes while it serves or says goodbye, the OTA confirm's
// marker once, the background scheduler while a timer that went off waits for
// it (moy_evq_rung) or a wake reads a ring (runtime/system/scheduler.py), and
// the scheduler's `woken` while a process on a task of its own wants the VM
// (a board's, moy_evq.h's THE VM'S WAKE).
// One upcall a frame carries every bit; none while no bit is set. (The
// radio link's drain is C, moy_match: no bit.)
enum {
    MOY_SVC_WEB = 1u << 0,
    MOY_SVC_UPDATE = 1u << 2,
    MOY_SVC_HEALTHY = 1u << 3,
    MOY_SVC_DIAG = 1u << 4,
    MOY_SVC_SCHED = 1u << 5,
    MOY_SVC_TASKS = 1u << 6,
};
#define MOY_SVC_BITS 7

// The binding's upcall dispatcher: run upcall `which` (MOY_UP_*), with `arg`
// (the frame's dt in microseconds; the word's line), and answer its value or
// a MOY_UP_* failure.
typedef int (*moy_loop_up_fn)(int which, uint32_t arg, const char *line);

// THE ROLE DOOR (native/moy_app/README.md): the upcall that
// carries arguments. A compiled app's call of a role row the Python console
// serves: the calling grant, the row (the role table's index, native/os_calls.json), the
// row's arguments packed in `arg` (n bytes, native/moy_app/moy_app.h's field
// encoding) and a buffer for its answer (cap bytes). The binding's dispatcher
// answers >= 0 (the row's number, or the length of the text or blob it wrote
// into `ans`) or a moy_app.h code negated. It enters Python, so its caller is
// the VM's task: a compiled cart's session thread reaches it only through the
// hop to that task (moy_wasm_on_vm).
typedef int32_t (*moy_loop_role_fn)(uint32_t grant, uint32_t row, const uint8_t *arg,
                                    size_t n, uint8_t *ans, size_t cap);
// What the door answers while no VM runs or no dispatcher is registered:
// moy_app.h's MOY_APP_NEEDS_VM, negated (counted REFUSED).
#define MOY_LOOP_ROLE_NEEDS_VM (-9)

// -- the tier's side ----------------------------------------------------------

void moy_loop_init(const moy_loop_ops_t *ops, int fps_cap);
// The stages swapped, nothing else: the counts, the meters and the idle
// ladder go on (a board's VM-down stages while its VM is stopped).
void moy_loop_set_ops(const moy_loop_ops_t *ops);
const moy_loop_ops_t *moy_loop_ops(void);
// A tier gave the loop its stages (moy_loop_init with an ops table).
bool moy_loop_has_ops(void);
void moy_loop_set_upcall(moy_loop_up_fn fn);
// Which of the three console upcalls are registered (a bit each); the loop
// runs only while all three are.
void moy_loop_set_registered(uint32_t bits);
uint32_t moy_loop_registered(void);
// A VM runs: registration and upcalls are allowed. A board clears it at the
// start of the VM's teardown and sets it once a fresh VM is up; the unix port
// and CPython never clear it.
void moy_loop_set_vm(bool up);
bool moy_loop_vm(void);

// One frame. With a VM, it runs only while the three console upcalls are
// registered (STOPPED otherwise). With none, every stage runs and each
// upcall the frame would make is refused and counted REFUSED: the kernel's
// run in front is the frame (docs/history/kernel_cartpath_2026-10.md section 4).
int moy_loop_step(void);
int moy_loop_run(void);

// A dev-channel line no kernel word took, to the console's words (counted
// CONSOLE); a kernel service's Python half (counted SERVICE).
// A frame whose work ran this long is a HITCH line (under PERF DIAG).
#define MOY_LOOP_HITCH_MS 80u
// A frame whose work ran past 30 fps's share: LOOP's `slow`.
#define MOY_LOOP_SLOW_MS 33u
// The HITCH and LOOP lines said since the last call, into `hitch` and `loop`
// (each `cap` bytes): bit 1 a HITCH, bit 2 a LOOP. For a board that keeps a
// ring of its diag lines beside serial.
int moy_loop_diag_take(char *hitch, char *loop, size_t cap);

// A kernel word ends the loop the way an upcall would (`kstop`: EXIT), from
// the frame's dev stage.
void moy_loop_end(int why);
int moy_loop_word(const char *line);
int moy_loop_service(uint32_t which);
// The ROLE door: counted ROLE when it crosses, REFUSED (answering
// MOY_LOOP_ROLE_NEEDS_VM) when it cannot. The binding registers its
// dispatcher with moy_loop_set_role, cleared with the VM's upcalls.
int32_t moy_loop_role(uint32_t grant, uint32_t row, const uint8_t *arg, size_t n,
                      uint8_t *ans, size_t cap);
void moy_loop_set_role(moy_loop_role_fn fn);
void moy_loop_say(const char *fmt, ...);
// A whole line as it is, however long (moy_loop_say formats into 384 bytes).
void moy_loop_say_line(const char *line);
void *moy_loop_alloc(size_t n);

// Jobs in C the frame runs at its tail, each once a frame while it answers
// true (the shell's runs that wait on the console: native/moy_sh/
// moy_sh_board.h; the compiled services' watchdogs, modmoy_wasm.c and
// modmoy_elf.c; the media service's file, native/moy_media/moy_media.h; the
// kernel's timers and notifications, which a program's own task arms).
// Any task may ask for one; asking for a job already there is idempotent, and
// one asked for while it runs stays though that run answers false. False
// when the MOY_LOOP_JOBS slots are taken.
#define MOY_LOOP_JOBS 8
typedef bool (*moy_loop_job_fn)(void *arg);
bool moy_loop_job(moy_loop_job_fn fn, void *arg);
void moy_loop_job_drop(moy_loop_job_fn fn, void *arg);
// Each job run once now, as the frame's tail runs them: a harness that steps
// no frames (the host's tests) pumps them so. Answers how many remain.
int moy_loop_jobs(void);

// -- what the console tells the loop ------------------------------------------

// The loop's own cadence: frames a second while nothing is paced.
void moy_loop_set_fps(int fps_cap);
// The running cart's logic tick (ms), 0 while nothing is paced (#217).
void moy_loop_set_tick(uint32_t tick_ms);
// Whether the console's frame is a game's, playing: services stand behind it
// (moy_behind.h), as they do behind a run in front.
void moy_loop_set_game(bool on);
// PERF DIAG: the stage meters and the PERF line follow it.
void moy_loop_set_capture(bool on);
bool moy_loop_capture(void);
// The OTA confirm is armed (an OTA build whose image is not yet valid).
void moy_loop_arm_health(bool on);
// The stage meters' window starts over, and the rest of this frame is not a
// sample of it (cart start and exit).
void moy_loop_meters_reset(void);
// The services the console holds live (the bits its service upcall answered
// with, or set here when one starts).
void moy_loop_set_services(uint32_t bits);
uint32_t moy_loop_services(void);
// The panel was lit before the loop (the boot splash did it).
void moy_loop_set_lit(bool lit);
// The light the idle ladder's full rung means (Settings' Brightness), 1..255:
// every level the loop gives the backlight is scaled to it, and a lit panel
// takes a new one at once. `top` <= 0 only reads it. -1 where the board's
// light cannot dim (no backlight stage, or the ladder's `can_dim` false).
int moy_loop_light_top(int top);
// The console's half of the PERF line, which it fills when a sample is due
// (moy_loop_perf_due: PERF DIAG is on and this frame closes the period). A
// fill marks the period's half pushed, which the sample waits for
// (moy_perf_account).
moy_perf_values_t *moy_loop_perf_console(void);
bool moy_loop_perf_due(void);

// -- the idle ladder -----------------------------------------------------------

moy_idle_t *moy_loop_idle(void);

// Milliseconds since a person last used the console (a touch, a key, a pad),
// -1 while nobody has since the start. The dev channel's lines and the
// gestures they play are nobody's hand.
int32_t moy_loop_touched(void);

// -- counts and meters ---------------------------------------------------------

// Upcalls by class: this frame's (the last finished frame's) and the total.
void moy_loop_count(int cls);
void moy_loop_upcalls(uint32_t frame[MOY_UPC_CLASSES], uint32_t total[MOY_UPC_CLASSES]);
// The service upcalls that carried each MOY_SVC_* bit (by bit number), in
// total: which service a MOY_UPC_SERVICE count was.
void moy_loop_service_counts(uint32_t out[MOY_SVC_BITS]);
uint32_t moy_loop_frames(void);         // loop iterations
uint32_t moy_loop_frame_at(void);       // the clock (ms) at the top of this frame
// The last finished frame's work (ms, the pacing sleep excluded) and sleep.
void moy_loop_last(uint32_t *elapsed, uint32_t *sleep);
uint32_t moy_loop_drawn(void);          // the console's frames drawn, last answer
// The glass stands still: frames were drawn, and none for a while. Work beside
// it (a page's, a file's) has no frame to give way to. Any task may ask.
bool moy_loop_glass_still(void);
// A MOMENT TO SPARE (moy_loop.c), and its rule with the store's quiet and the
// updater's word given; a board without PSRAM has neither.
bool moy_loop_spare(void);
bool moy_loop_spare_at(uint32_t quiet_ms, bool busy);

typedef struct {
    int32_t budget_us;                  // -1: no deadline
    uint32_t avg_us, last_us, max_us, misses, n;
} moy_loop_meter_t;

const char *moy_loop_stage_name(int i);
// One stage's meter; false when the stage was never sampled.
bool moy_loop_meter(int i, moy_loop_meter_t *out);
uint32_t moy_loop_slot(void);

typedef struct {
    uint32_t frame_ms, slot, debt, slack, tick_ms;
} moy_loop_pump_t;

void moy_loop_pump(moy_loop_pump_t *out);
// The pump's pacing arithmetic on an injected elapsed: how long to sleep.
uint32_t moy_loop_pace(uint32_t elapsed);
// The frame's slack so far: the microseconds the pace would still sleep if
// the frame ended now (its slot less the time since its top and the debt),
// 0 while the Player paces a game (that frame does not sleep). What the
// background scheduler may spend at the tail (runtime/system/scheduler.py).
uint32_t moy_loop_slack_us(void);

#endif // MOY_LOOP_H
