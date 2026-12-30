// moy_play: the kernel's Player (#224 sprint 4). What a cart's run is, decided
// and driven below the VM.
//
// THE VM-FREE RULE, one function the census and the Player both call,
// decided from the catalogue entry, and for a compiled app from its module's
// imports too:
//   1. the runtime is "lua" or "wasm" and this image has its row (moy_rt_get);
//   2. the type is "game" (a manifest that names none is a game when it is a
//      spec cart, an app otherwise: runtime/carts/moy_carts.py's rule), or "app"
//      with the runtime "wasm" where the image carries native/moy_app (a
//      compiled game declaring the app extension is read as such an app);
//   3. every permission is in the native set: graphics, input, audio,
//      multiplayer -- or, for a native or compiled game, `full_access`, which
//      decides only whether an unsigned module loads, and a folder grant
//      (`files:<folder>`), which the run reads through its files in C
//      (native/moy_store/moy_files.h, A FOLDER GRANT); or, for a native game,
//      one whose every row answers in C on the game's own thread (`files`,
//      `prefs`, `clipboard`, `notifications`, `alarms`, `network`, a device
//      API's, a `lease:<row>`: ELF_PERMS in moy_play_rule.c); or, for a compiled
//      app, a role's permission or a
//      `lease:<row>`, which pass when every row the module imports from the
//      app extension is C-served (moy_play_vm_free_at): the kernel's device
//      table takes a compiled program's leases without MOY_LEASE_VM, and a
//      lease a VM process holds keeps the VM at the stop's verdict instead
//      (moy_play_stop.c). A permission the kernel does not know keeps the VM.
//      A compiled cart declaring `moybyte.scenes`, `moybyte.images` or
//      `moybyte.prefs` keeps it too (WHY_IMPORT, the extension named): the
//      Python console hands its scenes and paint images to the run, and makes
//      the grant its prefs are served from.
// A compiled cart that carries a native module too ("moybyte": {"native":
// [chips]}) runs one of the two, which the Python console picks
// (runtime/shell/app_perms.py's tier_of): rule 1 reads the launch's choice
// (MOY_PLAY_WASM, MOY_PLAY_ELF) and keeps the VM where none was made (the
// census's verdict). Its wasm module's run is any compiled cart's. Its
// native module's keeps the VM (WHY_NATIVE: the game's process is the
// Python Player's, runtime/run/elf_run.py) and passes rules 2 and 3, which
// let its frames run in the kernel's front (THE NATIVE GAME IN FRONT, below);
// a native cart with no wasm module is the same run. Its VM is up, so what one
// of its calls leaves for Python (a notification's banner) runs at the frame's
// tail. `launch` and `front` stay out: what they open opens in the console's
// own frame, which a run in front skips. So do `appearance`, `console`,
// `autostart` and the shipped apps' markers, which no native game's call reaches.
// A cart that fails it runs with the VM up, and `why` names the first clause
// it failed. Everything outside the native set keeps the VM, by name:
// `console`; `network`, `pins`, `files` and `prefs` but a native game's, and every
// `files:<folder>` but a native or compiled game's; and
// every role permission runtime/shell/system_api.py grants. The census pins the
// verdict against every seed cart's and PICO-8 import's real manifest.
//
// THE LUA SUPERSET, name by name (runtime/run/cart_verbs.py's names outside
// libmoy's table):
//   make_layer, draw_layer       native: libmoy's verbs over the Display seam
//                                (moycore_run.c); a layer is a BUF row the run owns
//   image, Image                 native: an IMAGE row over the cart's image,
//                                decoded by the C port of moyimg
//   scene, load_scene            native: the scene texts parsed in C
//   col, W, H                    native: globals set at open
//   pin_write, pin_read          keep the VM: behind pins
//   open_editor, the app roles,
//   the console verbs            keep the VM: granted only to app, tool and
//                                script carts (rule 2)
//   trace                        absent with no VM: the host harness's
// A cart that keeps the VM runs under the same Player with its non-native
// names as trampolines, counted APP upcalls; the names a cart sees are the
// same either way. A Lua cart with no VM runs on the VM service task over
// moy_load's arena and moycore's pool. A wasm cart with no VM runs on its
// session thread; its file requests are C over the kernel's volume
// (native/moy_store/moy_files.h), run on the VM service task through
// moy_wasm_on_vm inside the bus gate. A Python cart always keeps the VM: its
// runtime row turns open, tick and draw into APP upcalls.
//
// THE CRASH RECORD. `launch` arms the
// record's GAME role with the cart's id (its folder's stem) before the runtime
// opens, and `end` clears it; a Python run's is its process's name
// (moy_play_ticking), from its start to its end. A fault or a hang inside a
// run names its cart and is not counted as the console's own (moy_crash.h's
// THE CRASH COUNT), and the role earns no strikes (no ledger counts it). The board's kernel
// is what arms it (moy_kernel_arm); an image without one arms nothing.
//
// THE PLAYER (moy_play.c). MOY_PLAY_RUNS runs at once, each a row named by a
// handle that is refused (STALE) once it ended; a launch with every row live
// ends the oldest run for its own. Each run's frame makes its runtime's row
// current (moycore_lua.h) and the crash record names the run that ticked
// last. `launch`, before the runtime loads, reads
// the cart's catalogue entry for its runtime and verdict, takes that
// runtime's row from the map and mints the run's OWNER row in the glass
// (moy_buf.h), which a Lua run's layer and image pixels are loans to;
// `bind` gives the run its input table, its audio session and the tick model
// a paced run notes its costs into; `open` asks the row whether its runtime
// is open. `frame` runs the ticks the tick model planned: each takes the
// latched press edges (a paced run), fills the snapshot the cart reads from
// the input table and the pointer `input` published (its press edge kept
// until a tick reads it, so a frame that runs none loses no tap), runs the row's tick,
// notes its update half, and plays the audio it queued straight into the
// session; a quit() ends the frame where it stands. `end` closes the books:
// the run's upcalls by class since its launch, kept with its info for `state`,
// and ends its OWNER row, returning any loan the runtime's close left.
//
// The binding builds the run's console over Python's buffers before `open`,
// and closes it after `end`. A VM-free Lua run on a board whose compositor
// gives the kernel a front is the loop's foreground (below), and so is a
// compiled run or a native game with the VM up where the board takes it;
// every other run is driven by the console's frame upcall.

#ifndef MOY_PLAY_H
#define MOY_PLAY_H

#include <stdbool.h>
#include <stdint.h>

#include "moy_cat.h"

// The Player's answers, beside MOY_HTAB_*'s (moy_route.h's shape).
enum {
    MOY_PLAY_OK = 0, MOY_PLAY_STALE = 1, MOY_PLAY_FULL = 2, MOY_PLAY_NOMEM = 3,
    MOY_PLAY_NOCART = 4,    // no such cart, or it will not load
    MOY_PLAY_NORT = 5,      // its runtime is not in this image
    MOY_PLAY_NEWER = 6,     // a compiled cart imports what this console lacks
    MOY_PLAY_FIT = 7,       // a compiled cart's footprint is over what is free
    MOY_PLAY_RAISED = 8,    // the load, _init or a frame raised: the error panel
    MOY_PLAY_ENDED = 9,     // the run is over; its route is decided
    MOY_PLAY_NEEDS_VM = 10, // a Python-row call while no VM runs
};

// Why a run keeps the VM: the rule's clauses, in the order they are tested.
enum {
    MOY_PLAY_FREE = 0,          // no reason: the run needs no VM
    MOY_PLAY_WHY_BROKEN = 1,    // the manifest would not read
    MOY_PLAY_WHY_RUNTIME = 2,   // the runtime is Python, or one no row runs VM-free, or
                                // a native module beside the wasm one, no module picked
    MOY_PLAY_WHY_NORT = 3,      // the runtime's row is not in this image
    MOY_PLAY_WHY_TYPE = 4,      // not a game
    MOY_PLAY_WHY_PERM = 5,      // a permission outside the native set
    MOY_PLAY_WHY_IMPORT = 6,    // a compiled app imports a row the Python console serves
    MOY_PLAY_WHY_NATIVE = 7,    // its native module runs: a game the front may take
    MOY_PLAY_WHY_COUNT = 8,
};

bool moy_play_vm_free(const moy_cat_entry_t *e, uint8_t *why);
// The verdict with the cart's folder: a compiled app ("runtime": "wasm",
// "type": "app") passes rule 2 where the image carries native/moy_app, and
// rule 3 maps each permission through the role table -- a role's permission,
// and a `lease:<row>`, passes when every import its module makes from the app extension
// (moybyte.app, native/moy_app/moy_app_wasm.h) is a C-served row, read from
// the head of its main; one that imports a shell-served row keeps the VM
// (WHY_IMPORT), the import named in `imp` ("moybyte.app.<name>"). WHY_PERM
// names the first permission outside the set there; any other verdict leaves
// it empty.
bool moy_play_vm_free_at(const char *path, const moy_cat_entry_t *e, uint8_t *why,
                         char *imp, size_t cap);
// The verdict of a launch: with its flags' choice of module (rule 1), `name`
// as `imp` above.
bool moy_play_vm_free_as(const char *path, const moy_cat_entry_t *e, uint32_t flags,
                         uint8_t *why, char *name, size_t cap);
// Rule 2 alone: the entry is a game, with the store's default.
bool moy_play_is_game(const moy_cat_entry_t *e);

// -- the Player ------------------------------------------------------------------

#include "moy_tick.h"

struct moy_input;                               // moy_input.h
struct moy_input_contact;

// Launch flags: on the tick model; the run's route is HOME (the launcher
// started it, and its exit lands there); the cart's consent admits an
// unsigned compiled module (moy_ota_admit_module's `consented`); the module
// the console picked for a cart that names native chips, its wasm one or its
// native one (rule 1).
enum {
    MOY_PLAY_PACED = 1u, MOY_PLAY_HOME = 2u, MOY_PLAY_UNSIGNED = 4u,
    MOY_PLAY_WASM = 8u, MOY_PLAY_ELF = 16u,
    // The verdict's own (moy_play_stop_again): the load found no room with
    // the VM up, so the fit reads as failing.
    MOY_PLAY_NOROOM = 32u,
};

// THE SHARES (2026-10-05; configuration, derived from #224's measurements,
// where each board's standing against them is kept). On each S3 board, at the
// Player's fit check, the worst of at least five boots, fresh and after the
// census's scripted session (tools/mem_census.py):
//   - a cart has AT LEAST 4 MiB of PSRAM free with a 3 MiB LARGEST BLOCK:
//     Doom's footprint, plus one area of the Python heap at its boot size, so
//     one growth of the heap before a cart starts cannot refuse it, rounded up
//     to whole MiB;
//   - native code (panel buffers, flush slots, audio, driver buffers, the game
//     canvas, the layer pool, the kernel's tables) and the Python heap, which
//     grows by areas of at most MOYBYTE_GC_GROW_MAX, hold the rest;
//     a board's MOY_GLASS_POOL_BYTES is cut from it;
//   - the kernel costs AT MOST 4 KiB of internal SRAM net against sprint 0's
//     baseline (free, largest block and low-water, all-internal and
//     DMA-capable, WiFi and BLE up) while the VM runs, and NOTHING net while it
//     is stopped (no second task's stack is alive: moy_loop.h).
// The T-Deck's DMA-capable low-water with both radios up is the tightest
// internal figure on either board. A board's image headroom floor is
// `[image] headroom_floor_kib` in its board.toml, with its reasons there.
//
// THE SHARES' ROWS (P2.1, 2026-11-04; configuration, KiB of PSRAM, read
// against the budget each board's spike measured in #246): one line per
// console board, named by its board.toml OTA id, and one row per kind of
// memory the OS hands out beside the VM:
//   PROCS  what the running set's apps hold together (admission,
//          runtime/run/player_fit.py: a compiled cart's load footprint, else
//          its canvas, and a Python world beside it), and the PSRAM the
//          services hold beside the VM's heap (runtime/system/scheduler.py,
//          THE SHARES: a compiled one's start and linear memory, a Lua one's
//          stack and heap), counted at a service's start and at a game's
//          admission. On the S3s it is the cart's floor above; on the P4s what a desk keeps free beside its
//          Python heap's room to grow with a game running;
//   MEDIA  the media service: its stream buffer, its decoded ring, and its
//          decoder's state and task stack where internal SRAM could not take
//          them (native/moy_media/moy_media.h, THE MEMORY);
//   RINGS  every ring a task writes (an ISR's ring is internal, under the
//          kernel's internal cap): the input table's event rings
//          (native/moy_input/moy_input.c) and the render-ahead audio rings;
//   ELF    loaded ELF text and data; a foreground C app's own counts in its
//          PROCS need;
//   LANES  the timed lanes' task stacks.
// A row a board has no budget for is ABSENT (MOY_SHARE_ABSENT), never 0: the
// ledger refuses every take from it, so nothing of that kind exists on
// that board. An S3's rows are cut from what its desk keeps free above the
// cart's floor after a game, WiFi up (a heap trace of both S3s, #246,
// 2026-11-04: about 1 MB on the T-Deck, about 500 KB on the Guition S3): ELF
// and LANES on both, MEDIA on the T-Deck alone. The CoreS3 takes the T-Deck's
// line: the same 8 MB and the same 320x240 desk, with a speaker. The Guition
// S3 is the "one running thing" tier for media (owner, 2026-11-04): it has no MEDIA row, and
// no speaker. A P4's line is what its desk keeps free with WiFi up,
// less 3 MiB for its Python heap's next two doublings: the Guition P4's
// rotated desk keeps about 10 MiB less than the Waveshare's, so its MEDIA and
// ELF rows are half the Waveshare's; the Elecrow P4's desk is the Waveshare's
// (the same unrotated 1024x600 over 32 MiB), and so is its line. The image's own line is the one its mpconfigboard.h
// names (MOY_SHARES_BOARD); a build that names none (the host, the browser,
// the Zero) has no shares, and the ledger refuses nothing there.
#define MOY_SHARE_ABSENT 0xFFFFFFFFu
#define MOY_SHARE_NONE 0xFFFFFFFEu      // the build has no shares line
enum {
    MOY_SHARE_PROCS = 0, MOY_SHARE_MEDIA = 1, MOY_SHARE_RINGS = 2,
    MOY_SHARE_ELF = 3, MOY_SHARE_LANES = 4, MOY_SHARE_ROWS = 5,
};
#define MOY_SHARES_LINES(X)                                         \
    /*  board          PROCS  MEDIA             RINGS ELF               LANES */ \
    X("tdeck",         4096,  192,              16,   256,              64)               \
    X("guition_s3",    4096,  MOY_SHARE_ABSENT, 16,   256,              64)               \
    X("cores3",        4096,  192,              16,   256,              64)               \
    X("p4",            7168,  1024,             256,  2048,             256)              \
    X("guition_p4",    7168,  512,              256,  1024,             256)              \
    X("elecrow_p4",    7168,  1024,             256,  2048,             256)
// The image's line: MOY_SHARES_BOARD, or the line `board` names when a host
// stands in for a board (NULL: back to the image's own). 0, or -1 for a name
// no line has (nothing changes).
int moy_share_use(const char *board);
// A row's cap in bytes on the line in use, MOY_SHARE_ABSENT, or MOY_SHARE_NONE.
uint32_t moy_share_cap(uint8_t row);
// `board`'s row (NULL: the line in use) in bytes, ABSENT or NONE.
uint32_t moy_share_row(const char *board, uint8_t row);
// What a run's takes hold of a refused row (MEDIA, RINGS, ELF, LANES) in the
// PSRAM ledger (native/moy_kernel/moy_mem.h, whose MOY_MEM_* kinds are these
// rows index for index): its rows' blocks and charges, which the ledger holds
// to the row's cap on the line in use (THE CAPS there). Any other row is 0
// here; moy_mem_held(kind) is everything a kind holds.
uint32_t moy_share_held(uint8_t row);
// THE KILL THRESHOLD: the PSRAM free below which the shares can no longer be
// kept, so a background process is killed (its moy_stop first): every
// present row's cap less what it holds, PROCS's held being `procs_held`, the
// running set's need. MOY_SHARE_NONE with no line.
uint32_t moy_share_kill_below(uint32_t procs_held);
//
// THE SRAM BUDGET (#320, 2026-12-11; configuration, KiB of the internal heap,
// read against #386's internal SRAM census): beside THE SHARES, one line per
// console board and one row per owner of internal SRAM, with the FLOOR the
// board keeps free of every start for what must stay internal whatever runs
// (the panel's and the radio's DMA buffers, lwIP's packets, IDF's own
// allocations). The S3s' floor holds two takes at one moment, measured with
// both radios up and music streaming (2026-12-23, the DMA-capable free sampled
// each millisecond, moy_kernel.sram_dip): the deepest dip a download makes and
// what a native cart holds while it runs. A least free of the heap since the
// boot is no such reading: it adds each region's own least, met at different
// moments. A row is what its owner's start takes of the heap, the S3s' measured
// as the DMA-capable free without the owner against the same with it:
//   DISPLAY  the panel flush's bounce slots and its feeder's stack (boot);
//   RADIO    the station's start: on a chip whose radio is its own, its
//            driver's receive buffers, task and queues, which its stop gives
//            back (native/moy_net/moy_wifi.c, driver_end); on a P4 the C6
//            link's tasks, made at boot;
//   AUDIO    the speaker's start, which the first music or sound makes and
//            which stays: the I2S DMA ring (a P4's four times an S3's: stereo
//            at twice the rate), the decode and the feeder's stack
//            lying in PSRAM (native/moy_media/moy_media.h, THE MEMORY). Music
//            beside a speaker that runs takes nothing more (moy_sram_spent);
//   LUA      a game's Lua heap in internal SRAM, MOYCORE_SRAM_CAP, which its
//            allocator takes only above the Lua floor and else serves from
//            PSRAM: it never crosses, so no start of it is refused;
//   SVCS     an app's service start: its task's control block and its rows
//            (its state and stack lie in PSRAM, moycore_svc.h, THE COST);
//   KERNEL   the kernel's internal tasks and allocator (boot);
//   BLE      Bluetooth's start: the controller's memory and NimBLE's host,
//            kept until the console restarts (Settings' switch leaves the
//            host up, moy_ble.h). ABSENT on a P4, whose C6 has the radio.
// A start of RADIO, AUDIO, SVCS or BLE is admitted only where the internal heap's
// free bytes, less its row, stay at or above FLOOR (moy_sram_fit); refused,
// the person is told "not enough memory" and nothing is made (the C3's
// services' refusal, moycore_svc.h's THE FLOOR, on a console): Wi-Fi's
// in moy_wifi.c, Bluetooth's in moy_ble_task.c and the music's in
// moy_media.c, all three through moy_sram_start, and a service's in the
// scheduler (runtime/system/scheduler.py, `sram_room`). A Lua run leaves the
// room of a radio that is set to be on and is not up yet
// (device/moycore_glue.py, `_radio_room`). A row a board lacks is ABSENT,
// and a build with no line (the host, the browser, the Zeros, whose floor is
// THE FLOOR's) admits every start.
enum {
    MOY_SRAM_DISPLAY = 0, MOY_SRAM_RADIO = 1, MOY_SRAM_AUDIO = 2, MOY_SRAM_LUA = 3,
    MOY_SRAM_SVCS = 4, MOY_SRAM_KERNEL = 5, MOY_SRAM_BLE = 6, MOY_SRAM_ROWS = 7,
};
#define MOY_SRAM_LINES(X)                                                          \
    /*  board          FLOOR DISPLAY           RADIO AUDIO             LUA SVCS KERNEL BLE */            \
    X("tdeck",         17,   48,               38,   8,                48, 1,   4, 49)                  \
    X("guition_s3",    17,   48,               38,   MOY_SHARE_ABSENT, 48, 1,   4, 49)                  \
    X("cores3",        17,   48,               38,   8,                48, 1,   4, 49)                  \
    X("p4",            48,   MOY_SHARE_ABSENT, 48,   28,               48, 4,   4, MOY_SHARE_ABSENT)    \
    X("guition_p4",    48,   MOY_SHARE_ABSENT, 48,   28,               48, 4,   4, MOY_SHARE_ABSENT)    \
    X("elecrow_p4",    48,   MOY_SHARE_ABSENT, 48,   28,               48, 4,   4, MOY_SHARE_ABSENT)
// `board`'s floor (NULL: the line in use, the shares' choice of line) in
// bytes, or MOY_SHARE_NONE with no line.
uint32_t moy_sram_floor(const char *board);
// `board`'s row in bytes, MOY_SHARE_ABSENT or MOY_SHARE_NONE.
uint32_t moy_sram_row(const char *board, uint8_t row);
// THE SRAM CHECK (pure): whether a start of `row`'s owner fits with `free_`
// bytes of the internal heap free on the line in use: MOY_PLAY_OK, or
// MOY_PLAY_FIT where free_ less the row would pass under the floor. An
// absent row has no start to refuse (OK), and with no line everything fits.
int moy_sram_fit(uint8_t row, uint32_t free_);
// A start of `row`'s owner asked with `free_` bytes free: whether it fits, and
// where it does not the person told, as the system, once until a start passes
// (`told`, the owner's): "Can't start <what>: not enough memory", under it the
// game that has the memory, which quit makes the room, or with none `help`. `waits`: the
// owner starts by itself once there is room (the radios'), and beside a game the
// line is "<what> starts after this game". moy_sram_words is
// the notice's text (pure), `game` NULL or "" for none.
bool moy_sram_start(uint8_t row, uint32_t free_, const char *what, const char *help, bool waits,
                    bool *told);
// The telling alone, for a start that found no memory past its check.
void moy_sram_tell(const char *what, const char *help, bool waits, bool *told);
void moy_sram_words(const char *what, const char *game, const char *help, bool waits,
                    char *summary, size_t sn, char *body, size_t bn);
// The title of the game launched last that still lives, "" for none.
const char *moy_play_title(void);
// `free_` with `row`'s bytes added back, for a start whose owner holds them
// already: it takes nothing more, and still leaves the floor.
uint32_t moy_sram_spent(uint8_t row, uint32_t free_);
// The internal heap's free bytes now (DMA-capable, the tightest of them on
// every board): MOY_SHARE_NONE off a board.
uint32_t moy_sram_free(void);
// A test's lever on a board: `n` bytes of the internal heap held (0: given
// back), so a start can be brought to the floor on glass: the bytes held,
// in pieces of the largest free block; 0 off a board.
uint32_t moy_sram_hold(uint32_t n);
//
// THE STOP VERDICT: whether the launch stops the VM for the run, and when it
// does not, the first clause that kept it, which the run's `info` names. The
// policy is `need`: a VM-free run stops the VM only when its fit check fails
// with the VM up. Only a launcher launch may stop it (KEEP_PLACE): a return
// start rebuilds the launcher alone, and no other surface comes back after a
// stop (owner, 2026-10-10; native/moy_app/README.md). A Python owner's WiFi
// lease refuses a stop; the kernel's own holders (the link, the run, the media
// service's run) do not. The media service plays on through a stop, so its
// MEDIA row is not what a stop gives back: a cart that fits only with it too
// is KEEP_MEDIA, and the console asks before it stops the music.
enum {
    MOY_PLAY_STOPS = 0,         // the VM stops; the load follows the stop
    MOY_PLAY_KEEP_RULE = 1,     // the cart fails the VM-free rule
    MOY_PLAY_KEEP_LEVER = 2,    // the board has no stop (the P4s: ABSENCE)
    MOY_PLAY_KEEP_FITS = 3,     // it fits with the VM up, or has no fit to check
    MOY_PLAY_KEEP_PLACE = 4,    // its route is not HOME: only the launcher comes back
    MOY_PLAY_KEEP_LEASE = 5,    // a Python owner holds a WiFi lease or a hardware lease
    MOY_PLAY_KEEP_OTA = 6,      // an update is being written
    MOY_PLAY_KEEP_FRONT = 7,    // the board's kernel present cannot show its canvas
    MOY_PLAY_KEEP_BIG = 8,      // it would not fit with the VM stopped either: the
                                // fit notice, with the VM up
    MOY_PLAY_KEEP_MEDIA = 9,    // it fits with the VM stopped only with the media
                                // service's memory too: the console asks first
    MOY_PLAY_STOP_WHYS = 10,
};
const char *moy_play_stop_name(uint8_t why);
// THE STOP'S FIT, the verdict's last clauses (pure, so the host tests them):
// a compiled cart needing `total` bytes, `block` of them in one piece,
// against PSRAM `free_` and its `largest` block with the VM up; `held` is
// what a stop gives back (the VM's heap, the shell's idle session), `media`
// what the media service's run holds (moy_share_held of its row, 0 with no
// run). KEEP_FITS as it stands (never with `force`), STOPS with the stop's
// bytes, KEEP_MEDIA with the music's too, else KEEP_BIG.
uint8_t moy_play_stop_fit(uint64_t total, uint64_t block, uint64_t free_, uint64_t largest,
                          uint64_t held, uint64_t media, bool force);
// THE VERDICT'S RESERVATION: moy_play_stop_fit, where a cart fits with the VM
// up only with `beside` as well, what the console makes for its run ahead of
// the load; and KEEP_FITS holds what it read -- both reserved as it is
// returned (moy_mem_need, the PROCS row), so nothing else made between the
// verdict and the load grows into them; what the ledger cannot reserve does
// not fit. The run's end gives it back (moy_play_end), however far the run got.
uint8_t moy_play_stop_hold(uint64_t total, uint64_t block, uint64_t beside, uint64_t free_,
                           uint64_t largest, uint64_t held, uint64_t media, bool force);
// The part of `beside` that is the frame's: the scratch a `w` x `h` compiled
// run's frames go to the glass through (device_canvas.frame_scratch), at
// `bpp` bytes a pixel, 2 where the module can leave a direct-colour frame
// (moy_play_direct) and 1 where every frame is indices.
#define MOY_PLAY_FRAME_BYTES(w, h, bpp) \
    ((uint32_t)(bpp) * (uint32_t)(w) * (uint32_t)(h) + 128u + 512u + 8192u)
// What a stop gives a compiled cart back (the VM's heap, the shell's idle
// session), the verdict's `held`; weak: an image without the stop has none.
uint64_t moy_play_stop_gives(void);
// The board's half of the verdict (native/moy_play/moy_play_stop.c, a board
// with the stop): every clause but the rule's. Weak: an image without it
// keeps the VM (KEEP_LEVER). `fit` gets the fit check's reading with the VM
// up when the verdict reached it (moy_play_info_t's `fit`).
uint8_t moy_play_stop_verdict(const moy_cat_entry_t *e, const char *path, uint32_t flags,
                              uint32_t fit[5]);
// The verdict asked again for run `run`, whose load found no room although
// the verdict said it fits: `*why` is STOPS or KEEP_MEDIA where the stop
// makes the room, and the run's own verdict from here on; any other answer
// leaves the run's as it was. MOY_PLAY_STALE for a run that has ended.
int moy_play_stop_again(uint32_t run, uint8_t *why);
// THE SCRIPTS (moy_play_scripts.c, #320): a Lua cart's window run's scripts
// as its state loads them, read from the cart's folder -- its manifest's
// window order (native/moy_store/moy_cat.h's moy_cat_lua_order: its
// "sources", or its main alone), each a script's name and, where the code
// area holds its signed chunk (or can be given it: moy_code_lua, each image
// built after the scripts' before it), that extent's offset, else 0: a
// script the run reads out of the folder as it parses. Main's chunk is named
// "@cart" (the crash-to-code panel's), every other script's after its file.
// The Lua run takes the cart's folder and nothing else from Python
// (moycore's run_begin and load, runtime/host/moyhost_lua.c's hl_load).
// The scripts, or -1 with the reason in `err`: the folder holds no cart, no
// script, or more than MOY_PLAY_SCRIPTS, which is libmoy's ceiling (a
// PICO-8 import has a script for each of its editor's tabs).
#define MOY_PLAY_SCRIPTS 24
#define MOY_PLAY_SCRIPT_MAX 64      // moy_cat.h's MOY_CAT_SCRIPT_MAX
typedef struct moy_play_scripts {
    char folder[192];
    uint8_t n;
    uint8_t main;                   // main's index, 0xFF none
    uint32_t at[MOY_PLAY_SCRIPTS];
    char name[MOY_PLAY_SCRIPTS][MOY_PLAY_SCRIPT_MAX];
} moy_play_scripts_t;
int moy_play_scripts(const char *folder, moy_play_scripts_t *s, char *err, size_t en);

// THE COMPILED CART'S FILES (moy_play_cart.c, #320): what a compiled cart's
// run opens, read from its folder in C on every tier -- the run the kernel
// stopped the VM for (moy_play_stop.c), moycore's wasm_open, and the
// module `moy_play`'s `module`, `wasm_head` and `sha` for the console's
// other questions.
//
// The module this console loads is found by NAME, never opened to find out
// whether it matches (native/moy_wasm/README.md, "A cart survives its
// firmware"): `<folder>/<main stem>.<chip>.f<format>.aot`, which
// tools/wasm_cart.py's aot_name writes. With no file of that name, or no
// chip (an engine with no compiled-module tier), the module is main.wasm
// on the interpreter. False when main.wasm itself is not there either.
typedef struct moy_play_module {
    char main[192];                 // main.wasm's path
    char module[224];               // the file to load
    bool interp;                    // main.wasm itself, on the interpreter
    bool chip;                      // the console has a compiled-module tier
    uint32_t size;                  // the module file's
} moy_play_module_t;
bool moy_play_cart_module(const char *folder, const char *main, size_t main_n, const char *chip,
                     const char *format, moy_play_module_t *m);
// main.wasm up to the end of its memory section, which moy_wasm_check reads
// the declared memory from: a block of PSRAM the caller moy_kfree()s. 0, or
// the volume's errno.
int moy_play_head(const char *path, uint8_t **head, size_t *len);
// Whether the main.wasm at `path` can leave a direct-colour frame (it imports
// moy's blit565): the frame's scratch holds two bytes a pixel for it, and one
// for a module whose every frame is blit's indices. Answered from the last
// head read where it was this module's, as at a launch, whose imports the
// Player reads first; true for a module that cannot be read.
bool moy_play_direct(const char *path);
// A file's SHA-256 as 64 hex digits, streamed in pieces. 0, or the errno.
int moy_play_sha(const char *path, char hex[65]);
// Whether the engine's refusal `err` of the module this console loads
// leaves the cart main.wasm on the interpreter, and why (what the Player's
// notice says): NONE for TAMPER EVIDENCE -- signature bytes present that do
// not verify -- which stays the cart's hard refusal, and for an import the
// table does not hold at the module's type, which the interpreter links
// main.wasm against too (libmoy's moy_wasm_check), and for a load this
// console has no memory for ("out of memory: ..."), which ends as the fit
// notice: the interpreter keeps main.wasm beside its memory and plays a
// cart that size too slowly to show a frame. Every other refusal means
// only that THIS console's copy of the module is unusable: UNSIGNED (no
// signature, no consent to run it), FIRMWARE (it calls a helper this
// firmware's runtime does not register, #229), MISSING (anything else, as
// with no module at all).
enum {
    MOY_PLAY_INTERP_NONE = 0, MOY_PLAY_INTERP_MISSING, MOY_PLAY_INTERP_UNSIGNED,
    MOY_PLAY_INTERP_FIRMWARE
};
int moy_play_retry(const char *err);
// config.json as cfg() reads it (runtime/run/lua_ext.py's cfg_blob): its
// rows sorted by key, each `key\0value\0`. The bytes written, 0 for none.
size_t moy_play_cfg(const char *folder, char *out, size_t cap);

// The live run's folder and launch flags (the stopped run's load reads them).
const char *moy_play_path(void);
uint32_t moy_play_flags(void);
// The live run runs with the VM down: its info says so, and the front takes
// a compiled cart, whose frame the kernel's present shows from the canvas.
void moy_play_set_down(uint32_t run);
enum { MOY_PLAY_QUIT = 1u, MOY_PLAY_VIEW = 2u };    // what a frame reports
enum {                                          // why a run ended
    MOY_PLAY_END_QUIT = 1, MOY_PLAY_END_MENU = 2,
    MOY_PLAY_END_CRASH = 3, MOY_PLAY_END_LINK = 4, MOY_PLAY_END_SERIAL = 5,
};

// libmoy's seven buttons are the input table's first seven bits; its other six
// (SPEC.md 7.3: x y l r select start, at 7 to 12) are the table's x 8, y 9,
// l 16, r 17, select 13 and start 14, which moy_play_cart_mask moves to
// theirs. A cart reads start only when its "buttons" lists it (the info's
// `buttons`): it is the console's key otherwise. Which table bit its start
// reads is the console's, set as the input in use changes
// (`moy_play_cart_start`, runtime/run/cart_api.py's orders): a pad's start,
// or on keys `run` (Enter), or none (-1, as at boot).
#define MOY_PLAY_BUTTON_MASK 0x7Fu
#define MOY_PLAY_START_BIT 14           // moy_input's `start`: Super, the pause menu
#define MOY_PLAY_CART_START 12          // start's SPEC.md 7.3 index
// The buttons a press of which is the console's over a full-screen game: its pause,
// `start` and `stop` (Esc), and `full` (F11).
#define MOY_PLAY_PAUSE_BUTTONS (1u << MOY_PLAY_START_BIT | 1u << 10)
#define MOY_PLAY_CONSOLE_BUTTONS (MOY_PLAY_PAUSE_BUTTONS | 1u << 15)
uint32_t moy_play_cart_mask(uint32_t bits, int buttons);
void moy_play_cart_start(int bit);
// A run handle: its launch's number << 10 | its row << 8 | this.
#define MOY_PLAY_TAG 0x5Au
#define MOY_PLAY_RUNS 4u        // the runs at once: a power of two, the owner tags' count
#define MOY_PLAY_UPC 6          // MOY_UPC_CLASSES, the loop's crossing classes

typedef struct {
    int32_t x, y;               // the pointer in the cart's own coordinates
    int32_t touch;              // touch()'s flags: 1 live, 2 held, 4 the press edge
    int32_t face;               // how the run's ui frame draws: the console's
                                // AppFace.ui_face (moy_ui_run.h's FACE_*)
    int32_t room[4];            // an app's ui frame, its content_rect() (x, y, w, h);
                                // w 0, a game's: the whole canvas
} moy_play_in_t;

typedef struct {
    char runtime[12];           // the manifest's, with the store's default
    char error[192];            // what the cart raised, when it did
    uint32_t frames, ticks;
    uint32_t upcalls[MOY_PLAY_UPC];    // since the launch, frozen at the end
    // The driving task's stack high-water mark (bytes never used) after the
    // open and as of the last reading, taken at the first frame and every
    // 64th after (moy_play_frame); MOY_PLAY_NO_STACK where there is no meter
    // (off a board).
    uint32_t stack_open, stack_frame;
    uint8_t why;                // MOY_PLAY_FREE, or the rule's clause
    uint8_t end_why;
    uint8_t stop_why;           // MOY_PLAY_STOPS, or the clause that kept the VM
    bool vm_down;               // the run ran with the VM stopped
    bool vm_free;
    bool raised;
    bool ended;
    bool game;                  // the manifest's type, with the store's default
    int buttons;                // its "buttons" (moy_cat.h): what moy_play_cart_mask passes
    char title[48];             // the manifest's title, "" when it names none
    char id[24];                // the folder's stem: what the crash record names
    // The verdict's fit check, the VM up: the compiled cart's footprint (total,
    // block), PSRAM free and its largest block then, and the bytes a stop
    // would give back (the VM's heap and the serial shell's idle session).
    // All 0: the verdict did not reach the fit.
    uint32_t fit[5];
    bool stuck;                 // the runaway watch ended its tick
    // The panel words a run the kernel stopped the VM for failed under
    // (moy_play_fail: MOY_SAY_*), -1 for its error's own (a raise's title).
    int8_t say;
} moy_play_info_t;

// The Player's row and the front's chrome list, made by `alloc` ahead of the
// first launch: a board's kernel makes them before the VM's first area, so
// neither a launch with the VM up nor a stopped run allocates anything that
// outlives it inside the free run a stop leaves. Otherwise the first launch
// and the first front make them.
void moy_play_reserve(void *(*alloc)(size_t n));
// `main`, where not NULL, is the module the run loads in place of the
// manifest's own (a cart's module for the file it was opened with,
// runtime/system/cart_modules.py): the rule reads its imports.
int  moy_play_launch(const char *cart, const char *main, const char *caller, uint32_t flags,
                     uint32_t *run);
int  moy_play_bind(uint32_t run, struct moy_input *in, uint32_t audio, moy_tick_t *tick);
int  moy_play_open(uint32_t run);
int  moy_play_input(uint32_t run, const moy_play_in_t *in);
// The frame's contacts besides the pointer, in the cart's canvas, C_OUT on
// each that is not the game's, into the run's touch(1)..touch(4)
// (moy_input.h, CART SLOTS); the next tick reads them. STALE with no such run.
int  moy_play_contacts(uint32_t run, const struct moy_input_contact *c, uint8_t n);
// `ticks` logic ticks of `dt`, the last drawing when `render`; `out` gets
// MOY_PLAY_QUIT and MOY_PLAY_VIEW. OK, RAISED (the error in `info`), ENDED,
// NEEDS_VM or STALE.
int  moy_play_frame(uint32_t run, uint8_t ticks, float dt, bool render, uint32_t *out);
int  moy_play_end(uint32_t run, int why);
// A run the kernel stopped the VM for that was refused or raised
// (moy_play_stop.c): `text` becomes its error, read as raised, under the
// panel words `say` (MOY_SAY_*, -1 the error's own). Called before its end;
// the next VM's console shows it on the Player's panel
// (runtime/run/player_pace.py's `reopen_failed`). STALE with no such run.
int  moy_play_fail(uint32_t run, int say, const char *text);
// A run whose cart was deleted saves its pmem nowhere while it plays on.
int  moy_play_pmem_off(uint32_t run);
// A run held aside reads no input (`on`): its snapshot's buttons, key and
// pointer read nothing until it is given back. STALE with no such run.
int  moy_play_mute(uint32_t run, bool on);
// A pause of `ms` the run did not live through (the pause menu): its time()
// resumes where it stopped. STALE with no such run.
int  moy_play_hold(uint32_t run, uint32_t ms);
// A run's info, live or ended, while its row has hosted no later run.
int  moy_play_info(uint32_t run, moy_play_info_t *out);
uint32_t moy_play_current(void);       // the run launched last while live, or 0
uint32_t moy_play_runs(void);          // how many runs are live
uint32_t moy_play_run_at(uint32_t slot);   // row `slot`'s live run, or 0
// A live Lua or compiled run's process row (native/moy_kernel/moy_proc.h), or
// 0: a VM run, or none.
uint32_t moy_play_proc(uint32_t run);
// The calling task's stack high-water mark in bytes, MOY_PLAY_NO_STACK off a
// board. FreeRTOS keeps the task's lifetime minimum, so a reading falls only
// when the cart's path goes deeper than anything the task ran before it.
#define MOY_PLAY_NO_STACK 0xFFFFFFFFu
uint32_t moy_play_stack_free(void);
uint32_t moy_play_last(void);          // the last run launched, live or ended
// THE RUNAWAY WATCH (docs/history/kernel_cartpath_2026-10.md §8.2, #212's rider).
// Each tick runs under a budget: MOY_PLAY_STUCK_SLOTS of the run's pacing
// slot (30 Hz unpaced), within [MOY_PLAY_STUCK_MIN_MS, MOY_PLAY_STUCK_MAX_MS],
// which is under every board's task-watchdog timeout. A watcher on another
// task -- an esp_timer on a board, a thread on the host; the browser's one
// thread has none -- polls every MOY_PLAY_WATCH_POLL_MS while a run is live,
// and ends a tick past its budget through moycore_stuck: a Lua run's count
// hook, installed from C outside the cart's reach, raises at its next
// instruction on the line it is on; a wasm cart is terminated and stops at
// its next import call or, on the interpreter, its next branch back to a
// loop. The run then reads as raised with `stuck` set, its error the panel's stuck words (moy_chrome_stuck_text) and the panel
// titled "stuck" (moy_chrome_crash_title), and the board says
// "PLAY stuck: <id>: <error>". A compiled loop that calls none cannot be
// stopped (native/moy_wasm/README.md): the task watchdog resets the board,
// and the crash record names the cart through the GAME role armed above.
//
// A PYTHON RUN IS A GUEST of the same watch (moy_play_watch_guest): its start
// and each tick run on the VM, under the budgets of a compiled cart's start
// and of a tick. The watcher stops it in two stages. First an exception the
// VM takes at its next jump, a native loop's next turn (mp_native_go,
// tools/patch_native_lines.py), a socket's wait or a sleep: it is no
// Exception, so a cart's `except Exception` lets it by, and it names the line.
// MOY_PLAY_WATCH_HARD_MS after the VM took it, where a bare `except:` or a
// scheduled callback swallowed it, the VM abort, which no handler takes. A
// Wi-Fi scan's wait is the console's own and gives its time back, up to
// MOY_PLAY_WATCH_HOLD_MS a tick (moy_play_watch_hold). A service's callback
// has its own guard (modmoy_guard.c). What nothing stops is C that never
// looks. A lookup of a name (tools/patch_socket_wait.py) is off the task
// watchdog and the run stops as it returns; any other such call has the task
// watchdog, whose record names the run.
#define MOY_PLAY_WATCH_HARD_MS 1000u
#define MOY_PLAY_WATCH_HOLD_MS 30000u
#define MOY_PLAY_STUCK_SLOTS 120u
#define MOY_PLAY_STUCK_MIN_MS 4000u
#define MOY_PLAY_STUCK_MAX_MS 10000u
#define MOY_PLAY_WATCH_POLL_MS 100u
// The watcher's poll: ends the live tick when it is past its budget; true
// when this poll fired. It reads the clock under the lock the tick's start
// is written under, so a tick begun while it waited is never older than now.
bool moy_play_watch(void);
// Whether a tick begun at `since` is past `budget` at `now_ms`: wrap-safe,
// and a `now_ms` before `since` is never past it.
bool moy_play_watch_over(uint32_t now_ms, uint32_t since, uint32_t budget);
// A Python run's tick at `rate` (0: unpaced), or its start (rate < 0), begins:
// its budget in ms, or 0 inside a tick already watched, which has no end of
// its own. `stop(1)`, then `stop(2)`, from the watcher's task; `stop(0)` asks
// whether the first is still to be taken. The end answers the stages fired.
uint32_t moy_play_watch_guest(int rate, bool (*stop)(int stage));
int moy_play_watch_guest_end(void);
// A wait of the console's own begins, or ends, inside a tick.
void moy_play_watch_hold(bool on);
// The budget the next launch's ticks run under, in ms; 0 restores the slots'
// rule. The tests' lever.
void moy_play_watch_budget(uint32_t ms);
// A compiled cart's `_layout` and `_init` run under the watch as one tick
// (moycore_wasm_begin): the console's task waits for them and feeds no task
// watchdog meanwhile, and main.wasm on the interpreter can take longer than
// its timeout to boot. A start that loads a big cart from a card is slow by
// right, so their budget is all the task watchdog gives: its timeout,
// counted from a feed as they start, less MOY_PLAY_OPEN_SPARE_MS for the
// watcher's poll and the cart's way to its next import (13 s on the boards'
// 15; MOY_PLAY_OPEN_MS where no watchdog is armed). A cart that loads
// across its frames, a loading screen drawn meanwhile, is each tick's
// budget, and a native game starts on its own thread beside the console's
// frames: neither is this watch's. `moy_play_watch_shut` answers whether
// the watcher ended them, and then writes the stuck words to `err`.
#define MOY_PLAY_OPEN_SPARE_MS 2000u
#define MOY_PLAY_OPEN_MS 13000u
uint32_t moy_play_watch_open_ms(void);
void moy_play_watch_open(void);
bool moy_play_watch_shut(char *err, size_t n);
// A LOCKSTEP MATCH (moy_match.h) over the run, when the kernel's link has a
// live session: the frame's inputs are drained from the ring, and one advance
// runs when the session's tick is due or a stall retries (the newest packet
// is resent between ticks). `*ticks` is 1 when this frame simulates: the
// snapshot then reads the session's two global players, and libmoy's random
// stream starts from the frame's seed. False: no match, the run is solo.
bool moy_play_lockstep(uint32_t run, uint32_t now, uint8_t *ticks);
// The seed a matched run's console starts from (its _init draws from it):
// true while the kernel's link has a live session.
bool moy_play_lock_seed(uint32_t *seed);
// THE KERNEL RUN AS THE LOOP'S FOREGROUND (docs/history/kernel_cartpath_2026-10.md
// §4). While a run is in front the loop's frame stage calls
// moy_play_front_frame and makes no console upcall: the run's input (the
// pointer), its ticks (the tick model's plan, or
// the match's lockstep), the chrome over it (the banner, the toast:
// moy_chrome's raster) and the board's present are all C. A board's
// compositor gives the front its two ends (moy_front_ops_t); an image whose
// board gives none keeps the console's foreground, which drives the same
// Player through its frame upcall.
//
// A compiled run's frame is the canvas too, unless the board shows it from
// the cart's memory (`frame`): its blits then leave their frames where the
// cart made them (moycore_lua.h's hand-off), the board scales or folds one
// to the glass from there and keeps a copy, and the front writes a frame
// into the canvas only where it must (a banner over it, a layout the board
// does not show). With the VM up the front takes such a run only from a
// board that shows its frames: the console's own composite is what shows
// them otherwise (CartFrame).
//
// THE NATIVE GAME IN FRONT. A native module's game (rule 1's WHY_NATIVE,
// runtime/run/elf_run.py's ElfGame) keeps the VM, its process the Python
// Player's, and the Player hands the run its game (`program`: the game's
// pid, the frame words its messages carry, which the front fills with the
// pointer and the key typed, the console's 64 wire colours and where its
// pmem saves). In front,
// each loop frame is the game's frame call (moy_os_game_frame: the buttons,
// the pointer, the milliseconds since its last message, its next present
// waited for), its audio verbs into the run's session, its pmem saved as a
// compiled run's is (MOYCORE_PMEM_SAVE_MS, moy_save.h), and the frame it
// presented shown from its screen (moy_screen_slot.h) through the board's
// `frame` op, or written into the canvas in the wire order where the op
// refuses it, a banner is up, or the board has none. Its presents lend their
// pixels while it is in front (moy_screen_slot.h's THE LEND): the board's
// `frame` op reads them where they lie, as a compiled cart's memory, and the
// game has them back once the op's copy is fenced. A SIZED frame
// (moy_screen_slot.h) goes to the board's `frame_sized` op, which scales it
// from where it lies; a board with none, or a banner up, has the slot's own
// copy of it, scaled into the screen, as its frame. The board's fence runs
// before every frame call, which may hand the screen to the game's next
// present. A game that ends hands the frame back, and the console's next
// frame reports how, from its own frame call: the front takes it no more. A
// match is never a native game's front.
//
// The front hands the frame back to the console -- the run still live --
// when the run needs it: the cart declared a view the board's present does
// not compose (its `view` op), it raised (the console's next frame reports it), or the link
// asked for a cart. It ENDS the run, freezing its books, when the run is
// over: quit() (END_QUIT), a Ctrl-C (END_SERIAL), the
// dev channel's `end` (END_MENU). The console's next frame takes the route.
typedef struct {
    // The run's canvas this frame: its pixels and size (a banded board's
    // back buffer, which the cart draws straight into).
    uint16_t *(*canvas)(void *ctx, int *w, int *h);
    void (*present)(void *ctx, bool drew);
    // A panel point into the run's canvas; false when outside it.
    bool (*map)(void *ctx, int32_t *x, int32_t *y);
    void *ctx;
    // A compiled run's owed frame shown from the cart's memory, and
    // presented: `px` is the canvas's size, little-endian RGB565 words, or
    // with `lut` (its 256 wire colours) an index byte a pixel. True when the
    // board showed it, `*kept` then the copy it keeps (alive until the cart's
    // next blit, the canvas written from it if the cart draws before then)
    // or NULL; false: the front writes the frame into the canvas and
    // presents that. NULL: the board shows only its canvas.
    bool (*frame)(void *ctx, const uint8_t *px, const uint16_t *lut, const uint8_t **kept);
    // Nothing still reads the cart's memory or writes the copy `frame`
    // kept: before the cart's next hook, and before the run leaves the front.
    void (*frame_fence)(void *ctx);
    // The cart's declared view (`w` x `h`, 0 x 0 for none) is the one this
    // front was bound for, composed as the console composes it: the rows
    // [`*sy`, `*sy` + `*vh`) of the canvas reach the glass. False: the run
    // goes back to the console. NULL: the front composes no view, and a run
    // that declares one stays the console's.
    bool (*view)(void *ctx, int w, int h, int *sy, int *vh);
    // The show `frame` left running past its fence comes to its end: what
    // it queued has landed and is on its way to the glass. The front calls
    // it once the cart's next frame is under way (a game's frame message
    // posted: the wait is beside the game's work), before a compiled cart's
    // next hook, and before the run leaves the front. NULL: `frame` leaves
    // nothing running past `frame_fence`.
    void (*frame_show)(void *ctx);
    // A game's SIZED frame (moy_screen_slot.h), from its memory: `px` its
    // g[0] x g[1] RGB565 words, shown scaled into the rectangle (g[2], g[3],
    // g[4], g[5]) of the canvas and the rest of the canvas black. `frame`'s
    // answers and fences. NULL, or false: the slot's own copy of it, scaled
    // into the canvas, is what the front shows.
    bool (*frame_sized)(void *ctx, const uint8_t *px, const int *g, const uint8_t **kept);
    // The glass `frame_sized` scales for: the canvas's scale there in
    // sixteenths, which the slot's own copy follows (moy_screen_slot_glass).
    int sized_s16;
    // A canvas that is the board's own buffers (moy_present.h, THE RUN'S
    // GROUND): the pixels to draw into once everything is about to be painted
    // over, and once the front is about to draw over the run's frame, whose
    // next one starts with a cover where `sure`. NULL: the canvas is the
    // run's alone, and `canvas` answered them.
    uint16_t *(*cover)(void *ctx);
    uint16_t *(*over)(void *ctx, bool sure);
    // A game's frame that stays as it is until its next one is taken
    // (moy_screen_slot.h's THE HOLD), `frame`'s arguments: shown from where it
    // lies, read past this call and past `frame_fence`. False: `frame` shows
    // it. NULL: the board copies every frame.
    bool (*frame_held)(void *ctx, const uint8_t *px, const uint16_t *lut);
    // The board reads that frame no more: a bounded wait, after which the
    // game's memory may go whether or not the panel took it.
    void (*held_done)(void *ctx);
} moy_front_ops_t;
#define MOY_PLAY_FREE_DT 0.1f           // a free-running cart's dt clamp
void moy_play_front_ops(const moy_front_ops_t *ops);
// A native game's run (THE NATIVE GAME IN FRONT): game `pid`, its `n` frame
// words (MOY_OS_FRAME_IN_*, copied; the front writes the pointer and key
// words), the console's 64 wire colours and the pmem.bin its pmem saves to
// while it plays (NULL or "": none). NORT: the run is not a native game's,
// or the image has no native tier.
#define MOY_PLAY_PROG_IN 16
int moy_play_program(uint32_t run, uint32_t pid, const int32_t *in, int n,
                     const uint16_t *wire64, const char *pmem);
// Take the loop's foreground for the live run: OK, NORT where the board has
// no front or the run's canvas is not the one its present composes.
int moy_play_front(uint32_t run);
bool moy_play_front_live(void);
// The console wants the frame of the run in front (a screen it opens over a
// game that asked for it: `moybyte.lobby()`): the front's next frame gives
// it back as Super's press does, before anything of the game runs. False
// with no run in front.
bool moy_play_front_back(void);
// One loop frame of the run in front, `dt_us` since the last: 1 drew, 0 did
// not, -1 the front gave the frame back (the run ended, or needs the console).
int moy_play_front_frame(uint32_t now, uint32_t dt_us);
// End the run in front (the dev channel's `end`, a Ctrl-C): false with none.
bool moy_play_front_end(int why);
// `state` while a run is in front: the kernel's JSON object, or "null" with
// none. The bytes written.
size_t moy_play_state_json(char *out, size_t n);
// A Ctrl-C is waiting for the VM (the board's: weak, none elsewhere).
bool moy_play_interrupt_pending(void);
// The map's rows this image has: lua and wasm where moycore and its engine
// are built, python where a VM registers it.
void moy_play_rows(bool lua, bool wasm, bool python);
// The reason's word, for `info`, `state` and the census: "free", "broken",
// "runtime", "absent", "type", "permission", "import".
const char *moy_play_why_name(uint8_t why);
// The census's line for an entry: "<runtime> <free|vm> <why>", the runtime
// with the store's default ("lua" for a spec cart that names none, "python"
// otherwise, "?" for one that is no string). snprintf's answer.
int moy_play_census_line(const moy_cat_entry_t *e, char *out, size_t n);
// The same with the cart's folder (moy_play_vm_free_at); a compiled app kept
// by an import reads "<runtime> vm import moybyte.app.<name>", and a cart kept
// by a permission "<runtime> vm permission <name>".
int moy_play_census_line_at(const char *path, const moy_cat_entry_t *e, char *out,
                            size_t n);

// The kernel's VM stop (moy_play_stop.c): the run a stop was for, ended with
// no VM; a stop forced for every run (the dev channel's), and whether it is.
void moy_play_stopped_run(void);
void moy_play_stop_force(bool on);
bool moy_play_stop_forced(void);

// THE RUNNING SET (#320; owner, 2026-12-10: the kernel is C). Every run the
// console holds -- a game or an app in any tier, the front one and those in
// the running set beside it -- is a process (moy_log.h's pid) with a row
// here, from its start to its end, whatever the Player's run rows above do
// (a Python run has none; a Lua run's may end before the run, at its bind).
// A row's place is FRONT (the run the user focused last: at most one), BACK
// (minimised or throttled beside it) or OWN (a process no window holds: a
// wallpaper's compiled run). The console's Python keeps each run's UI objects
// (its Player, canvas, window) keyed by the run's pid, and no copy of the
// front or of the current process: it reads them here.
//
// THE CURRENT PROCESS (moy_log's `current`, whose leases, files and prints a
// call is filed under) is derived at every transition: the run being served
// (`serve`: a background run stepped or painted for one call), else the front
// run, else the shell. A scope that acts as another process for one call
// (moy_log_set_current, saved and put back) stays the caller's own.
//
// A RUN'S END (`close`): its row goes, the front with it, and the C half of a
// process's end sweep runs -- its device handles closed (moy_dev_sweep), its
// leases dropped (moy_lease_sweep), its event queue closed (moy_evq_close), its
// queued VM calls dropped (moy_vmq_drop) and its supervisor's wake forgotten
// (moy_super_forget). Any process's end runs the sweep through it, a service's
// or a command's as well as a run's (a pid with no row sweeps and logs
// nothing more); the kernel's and the shell's pids never end. The objects the
// VM made for the process (a Python lease's machine object, its wakes, its
// asyncio tasks) are the console's to end before it, and what reads its rows
// after (runtime/system/moybyte.py, END_ORDER). Every call is the VM's task's,
// or the kernel's while the VM is down.
enum { MOY_PLAY_AT_FRONT = 0, MOY_PLAY_AT_BACK = 1, MOY_PLAY_AT_OWN = 2 };
#define MOY_PLAY_SET 16u
// A run starts: a pid spawned and named `name`, its "start" record written,
// its row placed `at` (a FRONT start takes the front; a run still there goes
// BACK). The pid with no row when the set is full (FULL); 0 with no OS log.
int moy_play_begin(const char *name, uint8_t at, uint32_t *pid);
// The front run joins the running set (minimised, or under a fresh front):
// its row goes BACK and the front is none. STALE: no such row.
int moy_play_detach(uint32_t pid);
// Run `pid` is the front one; the run that was goes BACK. 0: none is.
int moy_play_promote(uint32_t pid);
// Run `pid` ticks, or starts: the crash record names it, by its name in the OS
// log. How a Python run is named, whose ticks are the VM's, not moy_play_frame.
void moy_play_ticking(uint32_t pid);
// The host's crash record (moy_play_host.c): the id named, and its process.
const char *moy_play_host_named(uint32_t *pid);
// Process `pid` ended, `why` its record ("exit", "restart", "declined"): its
// row out, the sweep above. STALE where it had no row (swept all the same).
int moy_play_close(uint32_t pid, const char *why);
// Serve run `pid` (0: none, the front's again) for one step or paint: the
// current process is its. The one served before, for the caller to put back.
uint32_t moy_play_serve(uint32_t pid);
// The front run's pid, 0 with none.
uint32_t moy_play_front_pid(void);
// The rows oldest first: row `i`'s pid and place; false past the last.
bool moy_play_set_at(uint32_t i, uint32_t *pid, uint8_t *place);
// A VM's start: the rows of the VM before it closed with their sweeps, the
// front none, the shell current.
void moy_play_set_reset(void);

#endif // MOY_PLAY_H
