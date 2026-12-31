// moycore_svc: the Lua tier's services (docs/os_2026-11/processes.md
// sections 1 and 5, tiers.md section 2). A service is a Lua state of its own,
// with no console and no canvas, that sleeps on its timers between callbacks
// and lives until it is stopped, exits or strikes out, whatever app is on
// screen.
//
// It is the Lua face of the one service model (docs/os_2026-11/processes.md
// section 1): its timers and its messages are its process's event queue's
// (native/moy_kernel/moy_evq.h; the kernel's timers are every tier's), its
// `moybyte` table the one every Lua program holds (moycore_moybyte.h), its
// rungs the one supervisor's (moy_super.h) and its calls into the console
// the VM's queue (moy_vmq.h).
//
// WHERE IT RUNS. On a board each service runs on a task of its own at
// MOYCORE_SVC_PRIO, pinned to core 0 on the P4s and to core 1 on the S3s,
// whose stack is in PSRAM there: the task makes the state, runs the chunk and
// `moy_start`, then runs the kernel's timers itself (moy_evq_timers_run,
// which marks its own that are due) and blocks in the one kernel wait
// (moy_evq_wait) until the next deadline that run answers, a message, an
// answer or a stop, and runs what is due, so a callback never runs on the
// VM's task and a timer is not quantised to the console's frame. The host
// and the desktop MicroPython have no task to give: their services run when
// moycore_svc_step is called (the scheduler's poll, every POLL_MS), on the
// caller's task, the same code, the kernel's timers run first.
//
// THE STATE is the tier's one sandbox (moycore_lua_sandbox, a cart's: base
// with no load, dofile, loadfile or collectgarbage, since a binary chunk
// would reach the kernel's memory, coroutine, table, string and math), with
// `os.time` and `os.clock` (the service's own time), the role names its
// app's run grants (below), and `moybyte` (moycore_moybyte.h), whose
// wakes' ids are the kernel's one counter's:
//   moybyte.every(ms, fn) -> id    fn every `ms` (1 at least), from now
//   moybyte.after(ms, fn) -> id    fn once, `ms` from now
//   moybyte.at(t, fn) -> id        fn once at wall time `t` (Unix seconds),
//                                  under `alarms`: the kernel's alarm, which
//                                  goes off through a VM stop
//   moybyte.cancel(id)
//   moybyte.log(severity, text)    the OS log under the service's pid
//   moybyte.exit(code)             the service ends with `code`
//   moybyte.on(name, fn) -> id     fn(sender, ...) for each message `name`
//                                  on its event queue, `sender` the app id
//                                  the OS stamped on it ("system" for the
//                                  OS's own: "net" and "ble" are
//                                  fn("system", up, why) as WiFi or BLE comes
//                                  up or goes down); a message wake, which
//                                  `cancel` ends too
//   moybyte.notify(summary[, body[, icon]]) -> id
//                                  a notification, the console's
//                                  moybyte.notify under the service's pid
//   moybyte.open_with(item[, choose]) -> bool
//   moybyte.share(data, mime) -> bool
//                                  an item (a URL or a user file's path, "Documents/todo.md") or
//                                  text routed to the app that opens it, the
//                                  console's own (runtime/system/intents.py)
//   moybyte.send(app, name, ...) -> n
//                                  message `name` to the processes of app
//                                  `app` that listen on it, under the rule
//                                  (moy_evq.h): how many took it, or nil
//                                  and "full" (BACKPRESSURE); the kernel's
//                                  send on the service's own task, no
//                                  console call
// and `print`, which logs at info. Its allocator counts every byte it holds,
// in PSRAM on a board, so the task manager's figure is exact
// (moycore_svc_info's `heap`), and refuses past MOYCORE_SVC_HEAP_MAX.
//
// MESSAGES are its process's event queue's (moy_evq.h), opened by the OS at
// its start with its app id and its manifest's `receives` (the start opens
// one with its id alone where none is open, and closes that one at its end).
// Each `on` listens on its name; a message taken from the queue is handed to
// each of its wakes on the name, its JSON array decoded into the handler's
// arguments after the sender; a timer's MOY_EVQ_TIMER and an alarm's
// MOY_EVQ_AT to the callback of the id it carries. The service runs them at
// its next step: on its task, at once (a post wakes it).
//
// CONSOLE CALLS. What the console hands a service at its start (`env`, the
// JSON array [values, calls]): each of `values`' members a global, and each
// name in `calls` a global function whose call the console answers, as
// `moybyte.notify` is (its name "moybyte.notify"). Such a call enters the
// console, so it runs on the VM's task (`moybyte.open_with` and
// `moybyte.share` are such calls too): the service's call yields its
// coroutine with the call posted on the VM's queue (moy_vmq_post: its name
// and its arguments as a JSON array), the VM's task takes it (moy_vmq_next),
// runs it and answers (moy_vmq_answer: a JSON value, or none where the
// console refused, which the call answers as nil and why), which wakes the
// service, and its next step resumes it with the answer. A call waits its
// answer apart from its budget: the abort counts the time it runs, not the
// time the VM takes to answer, and through a VM stop it waits for the next
// VM (moy_vmq.h, WITH NO VM), its service's timers and messages held behind
// it meanwhile. A call from a coroutine the service made itself, or from
// where it cannot yield, is an error.
//
// ITS APP'S ROLES. The run a start is handed (native/moy_app/moy_app_run.h:
// the service's own grant, made from its permissions as its app's
// foreground run's is, owned by its pid) opens the same names a Lua app's
// state opens (native/moy_app/moy_app_lua.h): `files`, `io` and
// `os.remove`/`os.rename` with files, `prefs`, `set_theme`, `open_app`, and
// none it is not granted. A row the table answers here (how "here" in MOY_APP_LUA_NAMES:
// the store's and the settings') runs on the service's own task, its time
// not counted against the call's budget, and hops where it answers that it
// needs the VM. Every other row runs on the VM's task: on the service's own
// task the binding's hop is a hop on the VM's queue (moy_vmq_hop) and the
// task waits until the VM's task runs it at its next moy_vmq_serve (the
// scheduler's poll), its wait not counted against the call's budget; a
// stepped service is on the VM's task already and calls the row in place.
//
// THE LIFE. The chunk, then `moy_start()` where it is defined, each under
// its start's limit (MOYCORE_SVC_STOP_MS unless its start names one): an error ends the service with exit 1, and one that
// leaves no wake (a timer or a message wake: MOY_EVQ_TIMERS and
// MOYCORE_MB_ONS at most) ends it with 0. Each due timer's callback runs
// under MOY_SUPER_ABORT_US and is charged to the one supervisor
// (moy_super.h): an overrun of MOY_SUPER_SLICE_US or an abort is a
// rung, and a suspended service serves none of its timers or messages until
// it is resumed; an error ends it with 1. A message's handler is a callback
// alike. A stop (TERM) runs
// `moy_stop()` under MOYCORE_SVC_STOP_MS: 0 when it returns, 137 (KILL) when
// it is aborted. A service whose last wake is gone has exited, 0. The state
// is closed on the service's task as it ends.
//
// THE ABORT. Every Lua call (the chunk, a hook, a callback) runs on a fresh
// coroutine with a count hook; past its budget the hook yields the coroutine,
// which is never resumed again, so a `pcall` in the service cannot catch the
// abort. Inside a C function that cannot yield (a sort's comparator) the hook
// raises instead, and yields at the first Lua instruction after it.
//
// Calls from the VM's task: start, stop, info, reap, reset; step is the
// stepping caller's. A row's state, exit, heap and cpu are written by the
// service's task and read by the VM's; messages, console calls and hops pass
// through the kernel's queues, each under its own lock; a row is reaped (its
// slot freed) only after it has exited and its task is done.

#ifndef MOYCORE_SVC_H
#define MOYCORE_SVC_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum {
    MOYCORE_SVC_OK = 0,
    MOYCORE_SVC_STALE = 1,      // no service by that handle
    MOYCORE_SVC_FULL = 2,       // every row is taken
    MOYCORE_SVC_NOMEM = 3,
    MOYCORE_SVC_BAD = 4,        // a reap before its service has exited; a start of no scripts
};

// A service's states.
enum {
    MOYCORE_SVC_STARTING = 1,
    MOYCORE_SVC_RUNNING = 2,
    MOYCORE_SVC_STOPPING = 3,
    MOYCORE_SVC_EXITED = 4,
};

#include "moy_tasks.h"            // the task's stack and priority (MOY_TASK_SVC)

#define MOYCORE_SVCS 4u                 // services at once
#define MOYCORE_SVC_STOP_MS 2000u       // a start's or a stop's limit (TERM to KILL)
#define MOYCORE_SVC_HEAP_MAX (1024u * 1024u)
// THE BUDGET: the bytes every service's state holds at once, a board's
// board.toml [services] ram_kib (tools/board_config.py); a board without it
// holds each service to MOYCORE_SVC_HEAP_MAX alone. An allocation past it
// fails as one past the cap does (the state's "not enough memory").
#ifdef MOYCORE_SVC_BUDGET_KIB
#define MOYCORE_SVC_BUDGET ((uint32_t)MOYCORE_SVC_BUDGET_KIB * 1024u)
#endif
// THE POOL (#389). A service's state makes and frees small blocks for as
// long as it runs (a call's CallInfo, a string, a table's nodes), and made in
// PSRAM's one heap each was cut from wherever the free run then started:
// right after the cache or the run just made there, which that block's end
// then left parted from the rest (a T-Deck's soak, a 36-byte CallInfo after
// each dropped stamp, the room a paged load counts falling a stamp a round).
// Every block of a state of at most MOYCORE_SVC_POOL_MAX bytes comes from a
// pool of the services' own, made at boot before the VM's first area
// (moycore_svc_reserve, from the kernel's reserve, as its small-block pool
// is). States that outgrow it get further pieces of the same size, given back
// once a service has ended and they hold nothing (moycore_svc_pool.h): a small
// block past the pool would lie in the kernel's (moy_kmem.h, THE REGION), which
// is sized without them. A larger block comes from PSRAM, and so does one the
// pool has no piece for. A board without PSRAM keeps no pool: its states are
// internal RAM's.
#define MOYCORE_SVC_POOL_BYTES (128u * 1024u)
#define MOYCORE_SVC_POOL_PIECES 16u     // at most, the boot's among them
#define MOYCORE_SVC_POOL_MAX 2048u
void moycore_svc_reserve(void);
// (bytes in use at the high water, blocks the pool could not take); false,
// both 0, where there is no pool.
bool moycore_svc_pool_stats(size_t *high, uint32_t *misses);
// THE COST. On a board whose services run in internal RAM (no PSRAM), what
// a running service holds of it beside its state: its task's stack and
// control block, its event queue, its row, its scripts' list and its
// timers' and messages' rows (MOYCORE_SVC_COST); and what the first start
// makes for good: the app ABI's state, its grant table's first rows, the
// kernel's device table, the services host's settings rows and the live
// socket's prefs table (MOYCORE_SVC_FIRST). Both were measured with Moy
// Mesh on the C3 Zero (2026-12-09, the figures on #320) and are charged, with
// THE BUDGET's room, against THE FLOOR. Where a board has PSRAM they are 0:
// all of it lies there.
#ifndef MOY_HAS_PSRAM
#define MOYCORE_SVC_COST (MOYCORE_SVC_STACK + 4608u)
#define MOYCORE_SVC_FIRST (12u * 1024u)
#else
#define MOYCORE_SVC_COST 0u
#define MOYCORE_SVC_FIRST 0u
#endif
// THE FLOOR: the internal RAM a board keeps free of its services for the
// page it serves and its store host, board.toml's [services] floor_kib. A
// start is admitted only where the internal heap's free bytes, less the
// service's COST (and FIRST at the first start), less THE BUDGET's room, stay
// above it (device/zero_svc.py's `room`), so no service, however its state
// grows, takes what a page needs; the board's SSH server is held to it too
// (device/zero_shell.py). A board without it admits by THE BUDGET alone.
#ifdef MOYCORE_SVC_FLOOR_KIB
#define MOYCORE_SVC_FLOOR ((uint32_t)MOYCORE_SVC_FLOOR_KIB * 1024u)
#endif
#define MOYCORE_SVC_WHY 96u
// THE PACE: how a state's collector runs (lua_gc's LUA_GCINC). It starts its
// next cycle as the last one ends (a pause of 100; Lua's own is 200).
//
// With PSRAM it does a little for each KB made: a step of 2 to the 10 bytes,
// at Lua's least stepmul, some 128 slots marked or blocks swept. A cycle ends
// about when the heap has doubled, as at Lua's own pace, which did it in one or
// two steps: 11 to 17 ms of a callback's 20 on an S3, where a dead block's end
// is 4 us. tests/test_lua_services.py holds what one call may give back.
//
// On a board with no PSRAM a state is internal RAM, so it holds about what it
// uses and one cycle's garbage rather than twice that, and the budget is spent
// on what the service keeps. Moy Mesh's state on the boards' model
// (tests/test_code_area.py) holds about half at 100. Its steps are Lua's own,
// which walk about the whole heap for every 8 KB made. The PC's library goes by
// the PSRAM boards' steps (runtime/host/host_native.py).
#define MOYCORE_SVC_GC_PAUSE 100
#if defined(MOY_HAS_PSRAM)
#define MOYCORE_SVC_GC_MUL 1
#define MOYCORE_SVC_GC_STEP 10
#elif !defined(MOYCORE_SVC_GC_MUL)
#define MOYCORE_SVC_GC_MUL 0            // Lua's own
#define MOYCORE_SVC_GC_STEP 0
#endif

// A crash's exit status; a kill's is the process table's MOY_PROC_KILLED
// (moy_proc_exit.h).
#define MOYCORE_SVC_EXIT_CRASHED 1

typedef struct {
    uint8_t state;
    uint8_t strikes;            // the supervisor's (moy_super.h)
    int32_t exit;               // once EXITED
    uint32_t heap;              // bytes its state holds now
    uint32_t cpu_us;            // its calls' time, summed (wrapping)
    uint32_t pid;
    char why[MOYCORE_SVC_WHY];  // the error that ended it, "" for none
    uint8_t wakes;              // its timers and message wakes
    uint8_t mail;               // the messages queued on its event queue
    uint32_t need;              // once EXITED for memory (its state's "not enough
                                // memory"): the most bytes its state asked to hold
                                // that its cap or THE BUDGET refused; else 0
} moycore_svc_info_t;

// One script of a service: `n` bytes of Lua source `src`, and the name its
// chunk runs under (`@mesh.lua`); NULL names it after the service (`=id`).
// `fixed`: `src` is instead an installed Lua extent's chunk where it lies in
// the code area (moy_code_chunk, native/moy_store/code_area.md section 5),
// which the release signed and the area's writer verified, kept there for
// the service while its state lives (moycore_svc_start's `code`): it is not
// copied, and loads in mode "bf" with its code in place.
// `rom`: a fixed chunk's image where its extent holds one (moy_code_image,
// native/moy_lua/lua/lrom.h): its functions whole beside it, which the
// service's state holds from its making (in the scripts' order, each built
// after the ones before it and held only beside them) and runs with none of
// them in its heap; NULL, or an image the state does not hold, loads the
// chunk as above. Every other chunk is source text, loaded in mode "t".
typedef struct {
    const char *src;
    size_t n;
    const char *name;
    bool fixed;
    const void *rom;
} moycore_svc_chunk_t;

// Start service `pid` (the OS log's) named `id`, running the `count` scripts
// `chunks` in order, each its own chunk (an app's entry last, its cart's
// shared scripts ahead of it: docs/app_api_v1.md section 7), with what the
// console hands it in `env` (envn bytes, the JSON array [values, calls];
// NULL for nothing) and its app's run `app` (copied; NULL for none, no role
// names), its start (the chunk, then `moy_start`) under `start_ms` of CPU
// each (0: MOYCORE_SVC_STOP_MS, a service's; a command's run is the whole
// of its start, sh_door's COMMAND_MS): OK with *h, FULL, NOMEM, BAD where
// this chip runs none or `count` is 0. The start itself runs on the
// service's task, or at the next step.
// `code`: the code area's extents (native/moy_kernel/moy_code_uses.h) the
// caller kept for the fixed scripts it hands (NULL for none). A start that
// is OK takes them, leaving `code` empty: its service holds them and gives
// them back at its end, once its state has closed. A start that fails
// leaves them with the caller to give back.
struct moy_app_run;
struct moy_code_uses;
int moycore_svc_start(uint32_t pid, const char *id, const moycore_svc_chunk_t *chunks,
                      size_t count, const char *env, size_t envn,
                      const struct moy_app_run *app, uint32_t start_ms,
                      struct moy_code_uses *code, uint32_t *h);
// The TERM: its `moy_stop` runs next on its task. OK, STALE.
int moycore_svc_stop(uint32_t h);
// The budget and the bytes the services hold now, summed: 0 where the board
// sets none (THE BUDGET).
uint32_t moycore_svc_budget(uint32_t *held);
// THE FLOOR as the board has it now: 1 with the internal heap's free bytes,
// the floor, COST and FIRST; 0 where the board sets no floor.
int moycore_svc_room(uint32_t *free, uint32_t *floor, uint32_t *cost, uint32_t *first);
int moycore_svc_info(uint32_t h, moycore_svc_info_t *out);
// An exited service's row freed: OK, STALE, or BAD while it has not exited.
int moycore_svc_reap(uint32_t h);
// The pid of the live service named `id` (n bytes, its cart's id): one
// starting or running whose stop nobody asked, else 0. Any task may ask (the
// table's rows go in and out under the kernel's lock): moy_app's
// service_running row (native/moy_app/moy_app.c, svc_row).
uint32_t moycore_svc_of(const char *id, size_t n);
// The same service's TERM asked (moycore_svc_stop's) from any task: its pid,
// 0 for none (moy_app's service_stop row).
uint32_t moycore_svc_term(const char *id, size_t n);
// The rows' handles, in slot order (0 where empty).
uint32_t moycore_svc_at(uint32_t slot);
// Whether each service has a task of its own here (a board).
bool moycore_svc_tasks(void);
// Where services have no task: the kernel's timers run, then what is due on
// every service. Answers the milliseconds to the next deadline (UINT32_MAX:
// none).
uint32_t moycore_svc_step(void);
// Every service ended where it stands and its row freed (a test's teardown;
// a stepped tier only).
void moycore_svc_reset(void);
// The VM is going, on the VM's task while the VM stands. A VM STOP (`keep`,
// an S3's stop for a compiled game, docs/os_2026-11/processes.md section 5)
// leaves every service running on its task: its rows are the kernel's, its
// console calls wait for the next VM (moy_vmq.h, WITH NO VM) and that VM's
// scheduler takes it back. A SOFT RESET (a fresh start) ends them: each is
// given until MOYCORE_SVC_STOP_MS to end, its console calls refused and its
// hops served meanwhile, and its row and its event queue freed, since no
// reaper outlives the VM; one that has not ended by then is freed by the
// first start after it ends. A stepped tier's are reset either way, its
// services having no task to run on.
void moycore_svc_vm_stop(bool keep);

#endif // MOYCORE_SVC_H
