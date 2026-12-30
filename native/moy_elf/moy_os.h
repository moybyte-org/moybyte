// moy_os: a native module's process and the OS table's rows
// (docs/os_2026-11/tiers.md section 1; native/moy_elf/README.md).
//
// A MODULE is a loaded ELF (moy_elf.h's loader on a board, the host's dlopen):
// one entry the OS calls with the table and what to run (sdk/src/moyos_crt.c).
// The module imports nothing by name; its calls into the OS are the table's
// rows, by ordinal (moy_os_table.h, generated from native/os_calls.json).
//
// A PROCESS is a module run: its pid, its row of the process table
// (moy_proc.h, tier ELF), its threads and its registrations. The OS creates
// every thread of it, a task with the process's caps (a priority, a core,
// a stack in PSRAM); the table exports no task, timer or ISR primitive.
// pthread_create is the one thread verb, and it makes another such task.
// Every registration (a mutex, an open folder, a descriptor, a socket) is a
// handle in the process's record, swept at its end with
// the leases its pid holds (moy_lease_sweep), however it ends.
//
// A COMMAND is main(argc, argv) in a shell session (moy_sh.h's spawn), as a
// WASI command is its _start: it runs on its own task, and every row that
// touches the session (its files, its streams, its folder, its terminal)
// runs on the task that serves it -- moy_os_command's caller, which waits out
// the whole run, or the shell door's, which serves it a step at a time
// (moy_os_command_step) so the console's frame goes on between the steps. Its files are the folders its permissions grant
// and its streams in the background the OS log's (moy_sh_prog.h, WASI's
// rules). Ctrl-C ends it with 130 and its budget with 137, at the next row it
// calls; a board also ends one that calls none.
//
// A SERVICE is main(argc, argv) on its task, argv its cart's id: a loop that
// blocks in poll on its EVENT DESCRIPTOR, MOY_EVQ_FD, with its nearest
// deadline as the timeout, and reads each message it is woken for
// (docs/os_2026-11/processes.md section 1, the service model). The
// descriptor is the process's event queue (moy_evq.h): readable while an
// event is queued, each read one record (moy_evq_read), never blocking
// (EAGAIN), MOY_EVQ_BATCH reads a wake (the poll is the queue's step). It
// listens with moy_on and sends with moy_send, both the kernel's, under the
// queue's rule; a send BACKPRESSURE refuses is EAGAIN. Its stop makes the descriptor hang up
// (poll's POLLHUP, a read's end of file), as its queue closed under it does,
// and main returns within MOY_OS_STOP_US or the process is killed. A command whose process has a
// queue reads the same descriptor. Each wake, from the poll's return to its
// next poll of the descriptor, is charged to the one supervisor
// (moy_super.h); a suspended process's poll waits, unserved, until it is
// resumed. Native code is not aborted where it stands: a wake that never
// polls again is struck by the watchdog (moy_os_watch) and killed once it
// strikes out. A service has no session, so its file and stdin rows answer
// EACCES and its stdout and stderr are the OS log's lines; its app calls
// are hops on the VM's queue (moy_vmq.h), answered at the scheduler's poll.
//
// MEMORY. mmap's anonymous mappings (the SDK's malloc takes its arenas so)
// are PSRAM on a board, each in its process's record and freed at its end.
// A board that takes native/moy_exec lets a process publish a mapping as code
// (moy_code_publish; on a P4 moy_umode.h's THE CODE): a JIT's; elsewhere that
// row answers ENOTSUP.
//
// SOCKETS (the `network` permission, MOY_OS_NET). The rows are BSD sockets
// over the console's stack: lwIP's on a board, the host's own on the host,
// each under its own headers' layout. A socket is a handle, its descriptor
// MOY_OS_SOCK_FD + the handle's slot (below the C library's FD_SETSIZE, so
// select takes it), read, written and closed by the file rows too, swept at
// the end. Underneath every socket is non-blocking: a blocking call waits in
// slices of MOY_OS_SLICE_US, so Ctrl-C and the budget end it there. The
// first socket a process opens holds the network for it, on the task that
// serves its session (the net hook, moy_os_set_net), and the process's end
// lets it go. A row that needs the link (connect, sendto, a name lookup)
// waits for it MOY_OS_LINK_US at most. A service has no session to hold the
// network from, and its socket rows answer EACCES.
//
// ENDING. A row's wait is sliced, so a thread inside a row notices the end
// within MOY_OS_SLICE_US and leaves; a thread in the module's own code is
// deleted (a board) where it stands. A thread past MOY_OS_REAP_US, a write a
// slow card still holds or a host's in the module's own code, is left running
// and its process's memory with it (moy_os_stats' `leaked`); once it is gone
// the console's frame ends the process (moy_os_late).

#ifndef MOY_OS_H
#define MOY_OS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// A process's app run is moy_app's (native/moy_app/moy_app_run.h). An image
// without native/moy_app serves no app calls (MOY_OS_APP 0: each
// answers ENOSYS) and keeps the run's shape alone, a run that is never live.
#if defined(__has_include)
#if __has_include("moy_app_run.h")
#include "moy_app_run.h"
#define MOY_OS_APP 1
#endif
#endif
#ifndef MOY_OS_APP
#define MOY_OS_APP 0
typedef struct moy_app_run {
    void *a;
    uint32_t sn;
    uint32_t g;
    uint32_t roles;
} moy_app_run_t;
#endif
#include "moy_os_table.h"
#include "moy_sh.h"

// What the OS asks a module's entry (sdk/src/moyos_crt.c). Ops 2 to 5 were
// a service's dispatched hooks, retired 2026-11-08, and are never reused.
enum { MOY_ELF_OP_BIND = 0, MOY_ELF_OP_MAIN };
// OP_BIND's answer: a bit per hook the module defines.
enum { MOY_ELF_H_MAIN = 1 };

typedef int (*moy_elf_entry_fn)(const moy_os_table_t *os, int op, int argc, char **argv,
                                const void *arg);

// A loaded module: its entry, and how its loader lets it go once its last
// thread has (NULL: nothing to do).
// A module the P4s run in U-mode (moy_umode.h) also carries its block (0
// elsewhere): [ulo, urx) RX from its gate on, [urx, uhi) RW, uvbase the address
// of its vaddr 0, its gate's table and return stub, and its constructors,
// which its first thread runs. One that runs in place (moy_xip.h) has its
// text at [utlo, uthi), RX, and its data's register us11; 0 for one the
// loader relocated into its block.
#define MOY_OS_INITS 16u
typedef struct {
    moy_elf_entry_fn entry;
    void *loaded;
    void (*unload)(void *loaded);
    uint32_t ulo, urx, uhi, uvbase, utable, uret;
    uint32_t utlo, uthi, us11;
    uint32_t uinit[MOY_OS_INITS];
    uint32_t uinits;
} moy_os_module_t;

// A process's caps: every thread of it is a task at `prio` on `core` (-1:
// either) with a stack of `stack` bytes, but a game's threads besides its
// first, which run on `lane_core` at `lane_prio` (MOY_OS_LANE_SAME: `core`
// and `prio`). A game's par lane (sdk/src/moycart.c's moy_par) on a P4 or an
// S3 has no core (-1, tskNO_AFFINITY), so FreeRTOS SMP runs it on whichever
// core is free, at the VM task's priority (owner, 2026-11-19): the
// compositor and present tasks, far above it, always win a contended core,
// and the VM waits out its par call while the lane runs. On a P4 the VM is
// one above that while the game is live (moy_os_proc.c, THE VM OVER A GAME'S
// LANES). One below the VM
// would be the idle task's priority on these boards, sharing each tick with
// idle (configIDLE_SHOULD_YIELD 0), so half a free core. IDF pins a task to the core it first
// uses the FPU on, so a lane that computes in float keeps that core.
#define MOY_OS_LANE_SAME (-2)
typedef struct {
    int prio;
    int core;
    uint32_t stack;
    int lane_core;
    int lane_prio;
} moy_os_caps_t;

#define MOY_OS_PROCS 4u             // processes at once
#define MOY_OS_THREADS 8u           // threads a process has at once, its first included
#define MOY_OS_HANDLES 32u          // registrations a process holds at once
#define MOY_OS_SLICE_US 20000       // a row's wait between looks at the process's end
#define MOY_OS_REAP_US 2000000      // a stop's wait for the process's threads
#define MOY_OS_STOP_US 2000000      // moy_stop's budget, of the module's own time
#define MOY_OS_STOP_MOST_US 8000000 // ...and with what the console's answers took of it
#define MOY_OS_LINK_US 20000000     // a socket row's wait for the network's link
#define MOY_OS_SOCK_FD 32           // a socket's descriptor: this + its handle's slot

// moy_os_command's answers below 0.
#define MOY_OS_REFUSED (-3)         // it did not run: the reason in err
#define MOY_OS_RUNNING (-100)       // moy_os_command_step: main goes on

typedef struct moy_os_proc moy_os_proc_t;

// The caps a process gets on this console.
void moy_os_default_caps(moy_os_caps_t *caps);

// Command module `m` run as `argv` in session `s` (the session the calling
// task may touch), reaching the `roots` its permissions grant (NUL-separated,
// ending in an empty one, relative to the store; NULL: none), process `pid`,
// in the background when `bg_pid` is non-zero, ending at `budget_ms` (0: no
// limit), with what `flags` grants (MOY_OS_NET: the socket rows). `id` is
// the cart's id for its process row. Its exit status, or
// MOY_OS_REFUSED with the reason in `err`. `run` is the process's app run
// (moy_app_run.h), the grant its app calls are answered for (NULL: none,
// each answering EACCES). The module is unloaded (m->unload) before it
// answers, whatever it answers.
#define MOY_OS_NET 1u
// A loader's flag, read before the module is handed here: the cart's consent
// admits a module with no signature (moy_ota_admit_module's `consented`,
// app_perms.admits_unsigned: its `full_access` granted).
#define MOY_OS_UNSIGNED 2u
int moy_os_command(moy_sh_t *s, const moy_os_module_t *m, const moy_os_caps_t *caps,
                   int argc, const char *const *argv, const char *roots, uint32_t pid,
                   const char *id, uint32_t bg_pid, uint32_t budget_ms, uint32_t flags,
                   const moy_app_run_t *run, char *err, size_t errlen);

// The same run in steps, so the task that serves it can go on between them
// (the shell door's step, runtime/shell/sh_door.py): start answers 0 with
// the process running, or MOY_OS_REFUSED as moy_os_command does; each step
// serves its session's calls for `max_us` at most and answers MOY_OS_RUNNING
// while main goes on, else its exit status, the process gone; stop ends it
// as Ctrl-C does (130). Every step and the stop run on the task that may
// touch the session.
int moy_os_command_start(moy_sh_t *s, const moy_os_module_t *m, const moy_os_caps_t *caps,
                         int argc, const char *const *argv, const char *roots, uint32_t pid,
                         const char *id, uint32_t bg_pid, uint32_t budget_ms, uint32_t flags,
                         const moy_app_run_t *run, char *err, size_t errlen);
int moy_os_command_step(uint32_t pid, uint32_t max_us);
int moy_os_command_stop(uint32_t pid);

// The network's holder: net(ctx, pid, 1) when process `pid` opens its first
// socket, net(ctx, pid, 0) at its end, each on the task that serves its
// session (the console's, which holds the radio: runtime/run/elf_run.py).
// NULL: nothing holds it.
typedef void (*moy_os_net_fn)(void *ctx, uint32_t pid, int hold);
void moy_os_set_net(moy_os_net_fn net, void *ctx);

// Service module `m` started as process `pid` (`id` its cart's id): the
// process, its main running on its own task, or NULL with the reason in
// `err` (the module unloaded). Its event queue is the one the OS opened for
// `pid`, or one opened here with `id` as its app, closed at its end. `run` is
// its app run (NULL: none), its app calls hopping to the VM's task.
moy_os_proc_t *moy_os_service(const moy_os_module_t *m, const moy_os_caps_t *caps,
                              uint32_t pid, const char *id, const moy_app_run_t *run,
                              char *err, size_t errlen);

// A GAME is main(argc, argv) on its task, argv its cart's id, as a service's
// is: a loop over its event descriptor, hearing the system's message
// MOY_OS_FRAME once a frame while it has read since the last, its arguments
// [held, pressed, ms]: the buttons held and those pressed since the last
// frame message, a bit each in libmoy's moy_button order, and the frame's
// milliseconds, then the frame's input words where the console gives them
// (an app's: MOY_OS_FRAME_IN_*). Its screen is w x h pixels of `depth`
// bytes, row by row: palette indices (1, a game's) or RGB565 (2, an app's).
// moy_screen answers
// its size, and moy_present copies a whole screen from the module into the
// process's frame, which the console draws at its frame. Its stop
// is a service's, the descriptor hung up. It has no process row of its own:
// `pid` is its Player run's, and the scheduler never reaps or stops it.
#define MOY_OS_FRAME "frame"
// `data` (n bytes, copied; NULL: none) is what moy_game_data reads: the
// console's hand-over to a game built from a compiled cart's source
// (sdk/include/moybyte/cart.h, sdk/src/moycart.c: its sprites, map, flags,
// config, scenes and paint images, runtime/run/elf_run.py's game_data).
// `dir` (NULL: none) is that cart's folder and `writable` (`wn` bytes,
// NUL-joined) its manifest's "writable" entries: its files (A GAME'S
// CHANNELS), opened here, on the console's task. A depth of
// MOY_SCREEN_SLOT_MIXED is such a game's: each frame it presents is palette
// indices, a palette frame or little-endian RGB565 (moy_screen_slot.h), and
// the frame call says which. `snd` and `s` are its sound's sink and stream
// (NULL, 0: none), there before its thread, whose init may already sound.
typedef uint32_t (*moy_os_snd_fn)(int s, const uint8_t *pcm, uint32_t n);
moy_os_proc_t *moy_os_game(const moy_os_module_t *m, const moy_os_caps_t *caps, uint32_t pid,
                           const char *id, int w, int h, int depth, const moy_app_run_t *run,
                           const void *data, size_t n, const char *dir, const char *writable,
                           size_t wn, moy_os_snd_fn snd, int s, char *err, size_t errlen);

// A GAME'S CHANNELS: what a game hands the console, a compiled cart's module
// (sdk/src/moycart.c, where its wasm twin's binding would) and one that is
// native alone alike, each row copying what it hands across, so the module is
// never given a kernel pointer to write through. The console opens those whose
// rows the module calls (runtime/run/elf_run.py's `channels`).
//
// - THE SOUND. moy_game_sound(op, a, b) queues one of the cart's audio verbs,
//   MOY_OS_SOUND_* (moycore_run.h's AQ_*, in that order, with its a and b),
//   and moy_game_sfx(n, chan, offset, length) the sfx verb with all four of
//   its arguments; MOY_OS_SOUND_MAX at most unread, a verb past them dropped
//   as a Lua or wasm run's queue drops it; on the console's task
//   moy_os_game_sound drains them into `out`, MOY_OS_SOUND_ROW int32 a verb
//   (moycore_run.h's AQ row: the op and four words): how many. moy_game_snd(pcm, n)
//   queues n frames of the cart's stream (SPEC.md 16.9's snd) into the sink
//   and stream the game was started with, or moy_os_game_snd gave it since (the game's own render-ahead
//   stream into the speaker, moy_audio_snd.h): how many fitted, with n 0 the room; -1 (ENODEV) with
//   no sink, where the module drains its stream by the clock as libmoy's
//   binding does.
// - THE PMEM. moy_game_pmem(cells, n) leaves the module's pmem image (n cells,
//   256 at most) in the record, marked moved; moy_os_game_pmem copies the
//   record's 256 cells into `out`: 1 where they moved since the last ask, 0
//   where not, -1 for no such game and for one that has left no image (a
//   game that only read its pmem), `out` then as it was.
// - THE FILES. moy_game_read, moy_game_write, moy_game_erase and
//   moy_game_list are SPEC.md 9.1's verbs over the cart's files
//   (native/moycore/moycore_files.h: its folder and the written copies the
//   "writable" entries keep), with moycore_files' answers; each is a hop on
//   the VM's queue (moy_vmq.h), which the game's frame call serves, but a
//   write's work on the medium, which the calling thread does itself between
//   two hops where it can write the file's volume, a card's (moy_os.c, THE
//   WRITE OFF THE FRAME), so a frame does not wait for it. With no
//   files, a read is 0, a write -3 and an erase and a list -1.
#define MOY_OS_SOUND_SFX 0
#define MOY_OS_SOUND_MUSIC 1
#define MOY_OS_SOUND_BEEP 2             // a hertz, b milliseconds
#define MOY_OS_SOUND_MUSIC_STOP 3
#define MOY_OS_SOUND_STOP 4
#define MOY_OS_SOUND_VOLUME 5
#define MOY_OS_SOUND_MAX 32             // moycore_run.h's AQ_MAX
#define MOY_OS_SOUND_ROW 5              // moycore_run.h's AQ_SLOTS
int moy_os_game_sound(uint32_t pid, int32_t *out, int max);
int moy_os_game_snd(uint32_t pid, moy_os_snd_fn sink, int s);
int moy_os_game_pmem(uint32_t pid, int32_t out[256]);
// On the console's task, once a frame: its screen slot's frame call
// (native/moy_kernel/moy_screen_slot.h): the frame the last call took let
// go, the frame message said, over one that waits unread (its arguments
// followed by the `n_in` words at `in`, MOY_OS_FRAME_WORDS at most), then up to
// `max_us` waiting for a present, the game's hops served meanwhile. A mask, MOY_OS_FRAME_SENT where the message was posted and
// MOY_OS_FRAME_SHOWN where a frame was presented, taken until the next call;
// MOY_OS_ENDED once main has ended (moy_os_game_stop answers its status); -1
// for no such game.
#define MOY_OS_FRAME_SENT 1
#define MOY_OS_FRAME_SHOWN 2
#define MOY_OS_FRAME_DIRECT 4           // the frame shown is RGB565 (a MIXED screen's)
#define MOY_OS_FRAME_PALETTE 8          // ...indices and their 256 colours
#define MOY_OS_ENDED (-4)
// An app's input words: the pointer's x and y on the screen, its state
// (lua_ext.snap_shared's flags, 0 none), the key typed this frame (0 none),
// how its ui frame draws (native/moy_ui/moy_ui_run.h's MOYCORE_UI_FACE_*:
// a window's body, the desk's rows, the shell's look, the tap floor, the
// font scale), whether the console's RGB565 words are byte-swapped (its canvas's swapped565), the rect its ui frame lies
// in, its content_rect() (x, y, w, h: the screen less the host's bars), and
// the surface a responsive app lays out for, its `_layout`'s (w, h, fs): the
// window's or the screen's size and the font scale (0, 0, 0 for a game);
// then the frame's steps beyond its presses (moy_ui_api.h's MOY_UI_IN_REP,
// a held direction's repeats and the trackball's steps, and MOY_UI_IN_KEYREP,
// a held key's typing repeats); word 15 is 0.
#define MOY_OS_FRAME_IN 16
#define MOY_OS_FRAME_IN_X 0
#define MOY_OS_FRAME_IN_Y 1
#define MOY_OS_FRAME_IN_PTR 2
#define MOY_OS_FRAME_IN_KEY 3
#define MOY_OS_FRAME_IN_FACE 4
#define MOY_OS_FRAME_IN_SWAP 5
#define MOY_OS_FRAME_IN_ROOM_X 6
#define MOY_OS_FRAME_IN_ROOM_Y 7
#define MOY_OS_FRAME_IN_ROOM_W 8
#define MOY_OS_FRAME_IN_ROOM_H 9
#define MOY_OS_FRAME_IN_LAYOUT_W 10
#define MOY_OS_FRAME_IN_LAYOUT_H 11
#define MOY_OS_FRAME_IN_LAYOUT_FS 12
#define MOY_OS_FRAME_IN_REP 13
#define MOY_OS_FRAME_IN_KEYREP 14
// The words after them are the run's seats (sdk/include/moybyte/frame.h,
// THE SEATS): its players (0 or 1: one), a match frame's seed (0: none), and
// players 1 to MOY_OS_FRAME_PLAYERS_MAX - 1's buttons held and pressed. The
// words are only ever appended to, and a module parses the message's text
// into its own frame, reading those it knows: one built before the seats
// reads one player.
#define MOY_OS_FRAME_IN_PLAYERS 16
#define MOY_OS_FRAME_IN_SEED 17
#define MOY_OS_FRAME_IN_SEAT(p) (18 + 2 * ((p) - 1))
#define MOY_OS_FRAME_PLAYERS_MAX 4
#define MOY_OS_FRAME_WORDS MOY_OS_FRAME_IN_SEAT(MOY_OS_FRAME_PLAYERS_MAX)
int moy_os_game_frame(uint32_t pid, uint32_t held, uint32_t pressed, uint32_t ms,
                      uint32_t max_us, const int32_t *in, int n_in);
// The wait of moy_os_game_frame alone, for a frame whose message a call with
// `max_us` 0 posted: up to `max_us` for the game's present, its answers.
int moy_os_game_await(uint32_t pid, uint32_t max_us);
// The same frame call posting no message: the frame the last call took let
// go and up to `max_us` waiting for a present. A match's console makes it
// while its game has not read its last tick (runtime/run/elf_run.py's
// lockstep_ready), so a present that waits for room still lands. Its
// answer is moy_os_game_frame's, never MOY_OS_FRAME_SENT.
int moy_os_game_serve(uint32_t pid, uint32_t max_us);
// Game `pid`'s frame, w x h pixels of `depth` bytes, for the game's life (a
// frame call's SHOWN frame is what it holds until the next call); NULL for
// no such game.
const uint8_t *moy_os_game_screen(uint32_t pid, int *w, int *h, int *depth);
// Game `pid` stopped as a service is (moy_os_stop): its exit status, or -1.
int moy_os_game_stop(uint32_t pid);

// The pid of the live service started as `id` (n bytes, its cart's id): one
// neither stopping nor ended, else 0. Any task may ask (under the table's
// lock): moy_app's service_running row (native/moy_app/moy_app.c, svc_row).
uint32_t moy_os_service_of(const char *id, size_t n);
// The same service's event descriptor hung up (moy_os_stop's TERM, with no
// wait) from any task: its pid, 0 for none (moy_app's service_stop row).
uint32_t moy_os_service_term(const char *id, size_t n);

// On the console's task, at the scheduler's poll (a board's runs when an end
// or a kill wants the VM, moy_os_watch): every service that has ended swept -- main returned or exit called, or killed by the watchdog
// (moy_os.c's THE WATCHDOG: a wake struck out without a poll, or a start
// past MOY_OS_STOP_US, MOY_PROC_KILLED). The pids swept go to `ended` (up to
// `n`), with their exit statuses in `codes`; answers how many.
uint32_t moy_os_reap(uint32_t *ended, int32_t *codes, uint32_t n);
// On the console's task, once a frame while it answers true (a board's loop
// job, modmoy_elf.c): the watchdog run over the live services, and the VM
// wanted (moy_evq.h, THE VM'S WAKE) while one has ended and waits for its
// reap. Whether a service lives.
bool moy_os_watch(void);

// Stop service `pid`: its event descriptor hung up, main given
// MOY_OS_STOP_US of its own time to return (a call the console answers, a
// file's write among them, is none of it, up to MOY_OS_STOP_MOST_US in all),
// then every thread ended and every registration
// swept. Its exit status (137 when main ran out of time), or -1 for no such
// service.
int moy_os_stop(uint32_t pid);
// The processes left running whose last thread has gone since, ended (the
// VM's task's alone, as every end is); how many still run on.
uint32_t moy_os_late(void);
// Every service stopped as moy_os_stop stops one, its exit logged, and every
// game: a soft reset, whose next VM has no record to take them back by (a VM
// stop keeps them, docs/os_2026-11/processes.md section 5). How many it stopped.
uint32_t moy_os_services_end(void);

// What the OS knows of process `pid`: 0, or -1 for none.
typedef struct {
    uint32_t pid;
    uint32_t threads;           // live threads
    uint32_t handles;           // registrations held
    uint32_t wakes;             // polls of its event descriptor that returned
    uint32_t events;            // records it read from it
    uint8_t service;            // 1 a service, 0 a command
    uint8_t ending;
    uint8_t net;                // 1 while it holds the network
    uint32_t sockets;           // sockets open
    uint32_t mapped;            // bytes of its mappings
    uint32_t cpu_us;            // its wakes' cost, summed (wrapping)
    uint32_t to_rx, to_rw, cross; // its code's turns (moy_umode.h, THE CODE): 0 without
    uint32_t cores;             // two bits a thread slot, slot 0 lowest: MOY_OS_CORE_*
} moy_os_info_t;
// No thread; one that runs on either core; one pinned to core 0, to core 1.
#define MOY_OS_CORE_NONE 0u
#define MOY_OS_CORE_ANY 1u
#define MOY_OS_CORE_0 2u
int moy_os_info(uint32_t pid, moy_os_info_t *out);

// Counts since boot.
typedef struct {
    uint32_t started;           // processes
    uint32_t swept;             // registrations swept at a process's end
    uint32_t killed;            // threads deleted where they stood
    uint32_t leaked;            // processes left running for a thread that would not end in time
} moy_os_stats_t;
void moy_os_stats(moy_os_stats_t *out);
// Whether a game that ended since the last call left a file its storage
// refused, its last write being one (a card pulled out): told once.
bool moy_os_unsaved(void);

// The least free stack, in bytes, of any live thread's kernel stack (its
// FreeRTOS task's high-water mark), or UINT32_MAX with none: a board's.
uint32_t moy_os_stack_low(void);

// The last native faults since boot, newest first, n at most: a P4's U-mode
// module killed where it stood (moy_umode.h). cause is the core's mcause code,
// or 0x100 (no such row) or 0x200 | the row (a row given memory outside the
// process); pc is the module's own address (its ELF's vaddr) when inside it.
#define MOY_OS_FAULTS 4u
typedef struct {
    uint32_t pid;
    uint32_t cause;
    uint32_t pc;
    uint32_t addr;
    char name[24];
} moy_os_fault_t;
uint32_t moy_os_faults(moy_os_fault_t *out, uint32_t n);

#endif // MOY_OS_H
