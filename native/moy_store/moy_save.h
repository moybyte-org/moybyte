// moy_save: THE SAVER. A running cart's pmem (moy_pmem.h's record) saved
// without the frame waiting for the medium where a task can take it -- what
// widgets.Pmem, a Lua or compiled run's image in native/moycore and the
// VM-stop path in native/moy_play save through.
//
// moy_save_pmem hands over the cells. Where the saver writes the path it
// copies them into the path's slot and returns: newer cells for a path whose
// save has not started replace the queued ones (the latest wins, many writes
// collapse into one save), and cells that come while that path is being
// written wait in the slot for the next. On a board one task (moy_tasks.h's
// SAVE row) writes them, under the store's lock and the bus gate
// (moy_vol_gate_enter), so the VM waits for one record's write at most, and
// only when it reaches the store at the same time. The task starts at the
// first record queued and ends after two seconds with none.
//
// The saver writes a record only to a volume whose writes leave the cache on:
// a card, or POSIX. On a card that shares the panel's bus (the T-Deck's) the
// record's one write holds the gate once, which delays one panel kick, never
// a frame by the write. Any other path is written at once, on the caller's
// task (as is one when all four slots hold other paths). On internal flash
// that is one record appended to the pmem log (moy_plog.h) where the board's
// table has one, else the file's slot: one short program, which stops both
// cores whichever task makes it. The callers make that write at a frame
// boundary, at most every widgets.Pmem.SAVE_MS.
//
// Whole files and steps (below) it writes to internal flash too, where the
// board has PSRAM: hundreds of programs and an erase for each 4 KB, one at a
// time through moy_kvfs_raw's door, with a rest after them as long as they
// took. A frame then waits for one of them at most. A board with no PSRAM
// (headless) writes them at once. Where there is no task (the browser, the
// unix port, the CPython host, a board image without the kernel's task table)
// every save is written at once.
//
// moy_save_file hands over a file's whole text, which the saver publishes
// (moy_fs_publish: the crash-safe write) where it writes `path`, as it writes
// a record: what the settings rows' write-behind saves through
// (runtime/shell/system_store.py), so the frame never waits for the card.
// The saver holds one file at a time (THE FILE, moy_save.c): newer text for
// the file it holds replaces text not yet started, and a text that comes
// while that file is being written waits for the next. Any other file, a
// path the saver does not write, or one it has no room to copy, is written at
// once, on the caller's task. moy_save_failed answers whether the saver's
// last write of `path` failed, and forgets it: a write-behind marks its rows
// dirty again.
//
// moy_save_step hands over a save of a cart's files with its undo entries
// (moy_journal.h's moy_journal_save, whose arguments it copies): queued behind
// the ones before it, never replaced, and written by the same task, which
// lets the store go between file ops. Jobs of one `group` are one undo step.
// MOY_ENODEV where the saver does not write the cart, MOY_ENOMEM or MOY_EBUSY
// (MOY_SAVE_STEPS wait already): the caller waits for the cart's jobs, then
// calls again with `now`, which writes it on the caller's task and answers 0.
// What became of each, whoever wrote it, waits for moy_save_steps, oldest
// first, for a caller that asks after each save it hands over (a DONE alone
// has no answer; saves queued behind a walk, MOY_JSAVE_GO, that failed fail
// with it until its answer is taken): `rc` of its files, the step they stood at before it (`opened`, asked
// for with MOY_JSAVE_BASE) and its first new entry (`seq`).
//
// moy_save_wait blocks until no save of `path` (NULL: of any path) is queued
// or being written: what an exit, a pause or a crash does before it reads the
// file. With NULL it waits for the games' own writes on their way too
// (moy_files_settle): what a restart does. Never call it while holding the
// store's lock: the saver needs it.

#ifndef MOY_SAVE_H
#define MOY_SAVE_H

#include <stddef.h>
#include <stdint.h>

#include "moy_journal.h"

#define MOY_SAVE_SLOTS 4
#define MOY_SAVE_STEPS 8
#define MOY_SAVE_DONE (MOY_SAVE_STEPS + 1)     // a full queue's answers and one written now
#define MOY_SAVE_PATH 224

typedef struct {
    uint32_t saves;         // records written
    uint32_t errors;        // writes the medium refused
    uint32_t replaced;      // queued records newer ones replaced before their write
    uint32_t last_us;       // the last save, queue (or call) to written
    uint32_t max_us;        // the longest
    uint32_t now;           // of `saves`, those written on the caller's task
    uint32_t busy;          // slots queued or being written now
} moy_save_stats_t;

// 0: queued, or written; else the write's code (MOY_EINVAL: a path of
// MOY_SAVE_PATH bytes or more).
int moy_save_pmem(const char *path, const int32_t *cells);
int moy_save_file(const char *path, const char *data, size_t n);
// The same, the text resting till `rest` ms have passed since the saver's last
// file, newer text for it replacing it meanwhile: for a writer beside a game,
// whose frames wait for the card. A moy_save_wait ends the rest.
int moy_save_file_rest(const char *path, const char *data, size_t n, uint32_t rest);
typedef struct {
    uint32_t group, opened, seq;
    int rc;
} moy_save_done_t;
int moy_save_step(const char *cart, uint32_t group, const moy_jfile_t *files, size_t n,
                  int how, const moy_jstep_t *st, int now);
size_t moy_save_steps(moy_save_done_t *out, size_t cap);
// Where no task saves: jobs queued until let go (a test's), or waited for.
void moy_save_hold(int on);
int moy_save_failed(const char *path);
// Whether a save of `path` (a cart: of any file of its steps; NULL: any) is queued or being written.
int moy_save_busy(const char *path);
void moy_save_wait(const char *path);
// THE LAST JOB (moy_save.c): the internal volume's blocks erased ahead, where
// it wants some; the loop asks at a moment to spare (moy_loop_spare).
void moy_save_ahead(void);
// The saver's task and its table, which last from the first save on, made now.
void moy_save_ready(void);
void moy_save_stats(moy_save_stats_t *out, int reset);

#endif // MOY_SAVE_H
