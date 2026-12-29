// moy_crash: the crash record and the boot decision. Portable C: the board
// build compiles it into the kernel, and the host compiles it for
// tests/test_moy_kernel.py through ctypes, so nothing here may name the IDF or
// MicroPython.
//
// THE RECORD is one 128-byte struct (64 held neither the backtrace nor the
// text). The panic wrapper (moy_kernel.c, -Wl,--wrap=esp_panic_handler, in
// IRAM, writing only RTC memory) fills it in RTC_NOINIT memory -- LP SRAM on
// the P4s, static-asserted -- which a panic, both watchdogs and a software
// reset keep; power-on and brownout do not, and leave only the reset reason.
// It reads the task name, the uptime and the text only while the flash cache
// is on, so a panic inside a flash operation still leaves PC, cause, address
// and backtrace. The next boot's intake adds the reset reason, copies it to
// NVS (every board's table has an nvs partition) and clears the RTC copy.
// After the wrapper, the IDF's panic handler writes the whole core dump to
// the coredump partition on a board whose table has one (moy_kernel_dump,
// tools/coredump.py). `crc` covers every byte after itself, so a record
// is either whole or absent: power-on garbage, or a wrapper that died
// half-way, reads as none. A VM that dies with the board up is recorded by the
// VM service; a hang is the task watchdog's panic (moy_kernel.c).
//
// A RESET WITH NO RECORD. The interrupt watchdog's first stage is an interrupt,
// and its handler ends in the wrapper; where no core can take it (each with
// its interrupts off, or stalled on its bus) the second stage resets the chip
// by hardware and nothing runs. So each core NOTES at every tick, in RTC
// memory, the task the tick interrupted and where it was (moy_note_t), and the
// intake of a watchdog's reset that left no record makes one of them
// (moy_crash_noted): the core whose notes stopped first, with what the ledger
// held OPEN, and the other core beside it. A note is of the tick before the
// stop, up to 10 ms old: a task that woke in that tick and stopped its core
// inside it is not the one named, but the one it took over from.
//
// SHOWN after the reboot: the console's first painted frame
// (device_boot.boot_ok) takes the record once and the notice banner names what
// was running and why it stopped; the dev channel's `state` carries it as
// `crash`, Settings' diagnostics row shows it, and the recovery screen
// (moy_recovery.h) shows it when the console cannot come up.
//
// THE STRIKE LEDGER is CrashGuard: runtime/shell/crash_guard.py the reference,
// native/moy_spine/moy_ledger.c under moy_spine.CrashGuard on the native
// spine's consoles, over the settings rows (tests/test_ledger_twin.py holds the
// two to the same answers and bytes). Its armed id is mirrored here per role
// at `arm` (moy_crash.arm(role, id)) and cleared at the heal and the release,
// which is how a record names what was running.
//
// WHAT THE BOOT STARTS BY ITSELF (a service, the wallpaper) would run again at
// the next boot, and the ledger lets go of it after three frames. So a record
// names it to the end of its life (moy_crash_name: the process whose task or
// callback the crash was in, else the backdrop where the console itself was
// drawing), and says whether it was `alone`: nobody had opened anything since
// the boot. A crash that was alone is the boot's own doing: it counts below,
// and runtime/shell/crash_guard.py's Autorun leaves what it names out of the
// boot after the second. A service the console started less than
// MOY_CRASH_YOUNG_MS before is `young`: its start took the console down,
// however long that was up (a crashed service's restart comes a minute after
// the boot and later). Nothing is written or timed while all is well.
//
// THE BOOT STATE (moy_kstate_t) sits beside it in RTC memory: the boot
// sequence, the VM starts since the console last proved itself (`unproven`),
// the one-shot choice the recovery screen made for the next boot, a dev test
// flag, and the ids the strike ledger holds OPEN, which the wrapper copies into
// the record. moy_boot_decide is the whole policy, and it is pure.

#ifndef MOY_CRASH_H
#define MOY_CRASH_H

#include <stddef.h>
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define MOY_CRASH_MAGIC     0x4D4F5943u      // "MOYC"
#define MOY_CRASH_VERSION   2
#define MOY_KSTATE_MAGIC    0x4D4F594Bu      // "MOYK"

// What stopped the console. FAULT..DEBUG come from the panic handler; RESET is
// an unclean reset that left no record (brownout, a watchdog no core served),
// its task and place from the cores' notes where it has them; VM is a VM
// that died with the board up (a console that never proved itself, an
// nlr_jump_fail), recorded by the VM service before it restarts.
enum {
    MOY_CRASH_NONE = 0,
    MOY_CRASH_FAULT,
    MOY_CRASH_ABORT,
    MOY_CRASH_IWDT,
    MOY_CRASH_TWDT,
    MOY_CRASH_DEBUG,
    MOY_CRASH_RESET,
    MOY_CRASH_VM,
    MOY_CRASH_KINDS
};

// What a record's id names: the strike ledger's two roles
// (runtime/shell/crash_guard.py's KEY, WALLPAPER_KEY), and a game the kernel's
// Player armed at its launch (native/moy_play/moy_play.h), and a process
// beside the front run (a service, a command). A game
// is named and earns no strikes: no ledger counts it.
enum { MOY_ROLE_NONE = 0, MOY_ROLE_APP, MOY_ROLE_WALLPAPER, MOY_ROLE_GAME, MOY_ROLE_SERVICE };

#define MOY_CRASH_YOUNG_MS  60000u
#define MOY_CRASH_ID_LEN    24
#define MOY_CRASH_TASK_LEN  16
#define MOY_CRASH_WHAT_LEN  28

typedef struct {
    uint32_t magic;
    uint16_t version;
    uint16_t size;
    uint32_t crc;                    // crc32 of every byte after this field
    uint32_t boot;                   // the boot sequence it happened in
    uint32_t uptime_ms;
    uint32_t build;                  // the firmware build it happened on
    uint32_t pc;
    uint32_t cause;                  // EXCCAUSE (Xtensa), MCAUSE (RISC-V)
    uint32_t addr;                   // EXCVADDR (Xtensa), MTVAL (RISC-V)
    uint32_t bt[4];                  // the next frames' PCs; RISC-V: RA, then 0
    uint8_t kind;                    // MOY_CRASH_*
    uint8_t core : 4;
    uint8_t alone : 1;               // nobody had opened anything since the boot
    uint8_t young : 1;               // its service had just started (MOY_CRASH_YOUNG_MS)
    uint8_t role;                    // MOY_ROLE_* of `id`
    uint8_t reset;                   // esp_reset_reason(), set at intake
    uint32_t pid;                    // the process `id` ran as (moy_log.h's), 0 unknown
    char task[MOY_CRASH_TASK_LEN];
    char id[MOY_CRASH_ID_LEN];       // what the ledger held OPEN
    char what[MOY_CRASH_WHAT_LEN];   // the abort message, exception name or VM error
} moy_crash_rec_t;

// What a core was at when its last tick came. A boot's notes carry its
// sequence, so an older boot's, and power-on's garbage, are none.
#define MOY_NOTE_MAGIC      0x4D4F594Eu      // "MOYN"
#define MOY_CRASH_CORES     2
typedef struct {
    uint32_t boot;                   // the boot, over MOY_NOTE_MAGIC
    uint32_t at;                     // the clock, us / 1024
    uint32_t pc;
    char task[MOY_CRASH_TASK_LEN];
} moy_note_t;

// What the next boot does.
enum {
    MOY_BOOT_NONE = 0,               // `next` empty: decide from the counters
    MOY_BOOT_START,                  // the console, as usual
    MOY_BOOT_SAFE,                   // the console with its settings ignored
    MOY_BOOT_REPL,                   // the VM with main.py skipped
    MOY_BOOT_RECOVERY,               // the recovery screen, no VM
};

// Why the recovery screen is up.
enum {
    MOY_WHY_NONE = 0,
    MOY_WHY_VM_START,                // the console's boot ended before boot_ok
    MOY_WHY_BOOT_LOOP,               // MOY_BOOT_LOOP_STARTS starts, none proven
    MOY_WHY_HEAP,                    // the VM's first heap area was not there
    MOY_WHY_CRASHES,                 // the console crashed `crash_limit` boots in a row
};

// Dev-only one-shots, armed over the dev channel for the gate.
enum { MOY_TEST_NONE = 0, MOY_TEST_VM_START, MOY_TEST_HEAP, MOY_TEST_WAKE,
       MOY_TEST_TURN, MOY_TEST_HANG };

// THE CRASH COUNT: a boot whose intake takes a record of the console's own
// (a crash no app, wallpaper or game was open in: role NONE or SERVICE, a
// record the panic wrapper or the VM service wrote) or one that was `alone`
// counts one; a clean boot starts the
// count over; any other, an app's, a wallpaper's or a run's (the GAME role: any cart that
// started or ticked last, moy_play.h) leaves it, the strike ledger's to count
// or nobody's. At `crash_limit` crashes in a row (MOY_CRASH_LIMIT
// unless the console set another, 0 never) the next boot opens the recovery
// console, and a choice made there starts the count over.
#define MOY_CRASH_LIMIT 3

// Four starts in a row with no boot_ok send the next boot to the recovery
// screen. Four, not three: a wallpaper that kills the board strikes out in the
// ledger after three boots and the fourth boots without it (#160), so the
// guard trips only once the ledger has had its turn.
#define MOY_BOOT_LOOP_STARTS 4

typedef struct {
    uint32_t magic;
    uint32_t boot;                   // +1 per boot that found the state valid
    uint8_t unproven;                // VM starts since the last boot_ok
    uint8_t next;                    // MOY_BOOT_*, consumed by the next decide
    uint8_t reason;                  // MOY_WHY_* that `next == RECOVERY` carries
    uint8_t test;                    // MOY_TEST_*, consumed by the next decide
    char open_app[MOY_CRASH_ID_LEN];
    char open_wallpaper[MOY_CRASH_ID_LEN];
    char open_game[MOY_CRASH_ID_LEN];
    uint32_t open_game_pid;          // the open game's process, 0 unknown
    uint8_t crashes;                 // the console's crashes in a row (THE CRASH COUNT)
    uint8_t crash_limit;             // the count that opens the recovery console, 0 never
    uint8_t opened;                  // somebody opened a cart or an app this boot
    char backdrop[MOY_CRASH_ID_LEN]; // the wallpaper cart the desk runs, "" for none
    uint32_t build;                  // the image whose starts and crashes are counted
    uint32_t svc_pid;                // the service started last this boot, 0 none
    uint32_t svc_ms;                 // and the uptime it started at
} moy_kstate_t;

typedef struct {
    uint8_t action;                  // MOY_BOOT_START / SAFE / REPL / RECOVERY
    uint8_t reason;                  // MOY_WHY_* when RECOVERY
    uint8_t test;                    // MOY_TEST_* this boot runs
} moy_boot_decision_t;

uint32_t moy_crash_crc32(uint32_t crc, const void *buf, size_t len);
void moy_crash_seal(moy_crash_rec_t *r);
int moy_crash_valid(const moy_crash_rec_t *r);
void moy_crash_strcpy(char *dst, size_t cap, const char *src);

const char *moy_crash_kind_name(int kind);
const char *moy_crash_why_name(int why);
const char *moy_crash_role_name(int role);

// A state that is not valid (power-on, brownout) starts over at boot 1.
void moy_kstate_open(moy_kstate_t *st);

// The image that boots, `build`: another one's failed starts, crashes and the
// screen it armed are not this one's. An image put back after a bad one
// starts as if nothing had happened, with nobody there to press Retry.
void moy_kstate_build(moy_kstate_t *st, uint32_t build);

// This boot's decision, from what the last boots left; consumes the
// one-shots and counts the start it decides on.
moy_boot_decision_t moy_boot_decide(moy_kstate_t *st);

// Whether the start just decided is a plain one: the still logo at the default
// light. A safe start, and one after a start that never proved itself, so the
// animation and the kept light can fail one start and not the next.
bool moy_boot_plain(const moy_kstate_t *st, uint8_t action);

// This boot's intake into the crash count: `rec` the record it took, NULL
// for a clean boot, `build` this image's. A record another image made (an
// update's first boot that crashed and was rolled back) counts nothing and is
// not `alone`: what it names is not to blame for that image.
void moy_kstate_intake(moy_kstate_t *st, moy_crash_rec_t *rec, uint32_t build);

// What the crash of `r` was in, past the OPEN id it has: process `pid`
// (0: none, the console itself), named `name`, a SERVICE, `young` by the
// record's uptime; else, on the VM's task (`vm`) and alone, the backdrop. An app the ledger holds OPEN stays named.
void moy_crash_name(moy_crash_rec_t *r, const moy_kstate_t *st, int vm, uint32_t pid,
                    const char *name);

// The record of a reset nothing recorded, from the cores' notes of the boot
// before, `boot`: the core whose last tick is the older, its task, its place
// and its clock; the other core's task after the reset's name in `what`, its
// place in bt[0]. False where `boot` left no note, and `r` is as it was.
bool moy_crash_noted(moy_crash_rec_t *r, const moy_note_t note[MOY_CRASH_CORES], uint32_t boot);

// The console painted its first frame: the boot-loop count starts over.
void moy_boot_proven(moy_kstate_t *st);

// The OPEN id for `role` (NULL or "" clears it), and which one a crash names:
// the app's when one is open, else the game's, else the wallpaper's.
void moy_kstate_arm(moy_kstate_t *st, int role, const char *id);
int moy_kstate_open_id(const moy_kstate_t *st, const char **id);
// The process the GAME role's id runs as (the kernel's Player arms it with
// the run that ticks), and the pid a record of `role` names: the game's for
// GAME, else 0.
void moy_kstate_arm_pid(moy_kstate_t *st, uint32_t pid);
// Service `pid` starts now, `ms` after the boot.
void moy_kstate_service(moy_kstate_t *st, uint32_t pid, uint32_t ms);
uint32_t moy_kstate_open_pid(const moy_kstate_t *st, int role);

#ifdef __cplusplus
}
#endif

#endif // MOY_CRASH_H
