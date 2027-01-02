// The journal (docs/history/kernel_store_2026-10.md section 7): a cart's durable
// undo history, on the medium as runtime/carts/moy_journal.py keeps it.
//
// moy_journal.py's header documents the format and the crash-safety story
// every call here follows: `journal/journal.jsonl` appended one line an entry,
// the entry's file under `journal/s/` put down first, the line next, the
// per-file position map (`cursor.json`, which exists only while something is
// rewound) last. A line is json.dumps's text, so a journal one tier writes
// reads the same on every other. A line that is not an object with an int
// "seq", a string "file" and one of the four kinds is dropped.
//
// THE ENTRIES. Each says what one file became:
//   snap     a full-file snapshot, the publish backup claimed where its stamp
//            matches, else written
//   absent   the file is not there; a walk to it removes the file
//   held     a recording: its bytes are in one place, the cart's file while
//            the entry is the one the file stands at, else `journal/s/`, moved
//            by a rename and never copied. The ones in the journal have a share
//            of their own, MOY_JOURNAL_MAX_HELD; past it the oldest's bytes go
//            and its entry stays, and a walk to it says so ("gone").
//   info     what the manifest says: "manifest.json" is its title and author,
//            "scenes" its list of scenes, and never the rest of it
// Firmware up to v0.26 reads only "snap" and drops the other lines when it
// next rewrites the log.
//
// THE STEPS. The entries of one save share a step (`moy_jstep_t`), and a walk
// takes a step whole: the newest one behind, or the nearest one ahead, that
// moved one of the files it is asked for, with every file still standing at
// it. An entry with no "step" is a step of its own. A new entry cuts what lies
// ahead of its own file and of its step's set.
//
// THE MARK (`journal/open.json`) is there while a save or a walk moves more
// than one file: put down once every file's state is in the journal, a line
// more where a save names more files as it goes, gone with moy_journal_done.
// A cart opened with one has a step the power cut: moy_journal_recover takes
// an unfinished save back whole, and brings an unfinished walk's files to
// where the positions say. A save the store refused leaves its line too, and is
// made again, by itself or in parts: so a save that is no part of a marked step
// drops every line that names one of its files as it begins. And a line says
// what each file was to become ("crc"): where one of them is neither that nor
// what it was before, somebody saved it since, and no file is moved.
//
// THE BUDGET is 64 entries or 512 KiB of snapshots. Past it two neighbours of
// the older half that wrote the same files are joined, and where no two did the
// oldest quarter of the steps goes: an undo then ends that much earlier. So each
// state an undo passes is one the cart was in, and an undo scoped to a tab's
// files moves no other tab's. The newest step stays, and the state before it.
//
// #136's reads: the entries of a file, a snapshot by its seq, and a restore,
// which appends the snapshot as a new commit, so history only grows.
//
// `cart` is the cart folder's path; `files` (n of them, NULL for every file)
// scopes a walk to an editor tab's files. Every call returns 0 or an errno
// value unless it says otherwise.

#ifndef MOY_JOURNAL_H
#define MOY_JOURNAL_H

#include <stddef.h>
#include <stdint.h>

#include "moy_fs.h"

#define MOY_JOURNAL_MAX_ENTRIES 64
#define MOY_JOURNAL_MAX_BYTES (512u * 1024u)

// Four full recordings (moy_carts.CLIP_MAX_BYTES, two seconds each): half of
// what a sound bank names at once, and a third of the snapshots' own budget.
#define MOY_JOURNAL_MAX_HELD (4u * 44100u)

// What the entries of one save share. `step` 0 opens a step and is the step's
// after its first entry; `at` is the step the editor's document came from
// (undone in RAM, then saved), or -1 for where the file stands; `exact` that it
// is that step's to the edit, so the step's own bytes go back into the file and
// no entry is made (a step the log has no more: a new one, as for any edit);
// `set` the files
// whose redo a new entry cuts beside its own; `note` a small JSON value kept
// with the step. `seq` is each call's answer: the new entry's, or 0 where the
// file already stood at this state.
typedef struct {
    int64_t ts, at;
    uint32_t step, seq;
    const char *const *set;
    size_t nset;
    const char *note;
    size_t note_n;
    int exact;
} moy_jstep_t;

// One file of a save: what it becomes (NULL: removed), and whether it is an
// entry's (`step`).
typedef struct {
    const char *file, *data;
    size_t n;
    int step;
} moy_jfile_t;

// Before a save writes `files` (the last `sounds` of them recordings): each
// one's state now, where the journal does not stand at it (a file with no
// entry yet, or one changed outside the Editor). `mark` puts THE MARK down,
// with what each is to become where `what` tells it (as many, in their order;
// NULL: not told); without it a mark an earlier save of one of them left goes.
// `*step` is the newest step they stand at, and the files `set` with them: the
// editor's document is made of all of those, whichever of them the save writes.
// With a `set`, none in it too, the document's first save asks: that step is to
// have left them all so. Where one was undone and another saved since, what lies
// ahead of the undone one goes, as it does with any save after an undo.
int moy_journal_base(const char *cart, const char *const *files, size_t nfiles,
                     size_t sounds, const char *const *set, size_t nset, int mark,
                     const moy_jfile_t *what, int64_t ts, uint32_t *step);
// Before an undo is asked for in a cart just opened: each of `files` (NULL: every
// one) the journal has entries of stands at its state now. A save writes its file
// first and its entry after, so one of a single file (no mark) that the power cut
// between them leaves a state with no entry, and an undo from there would pass
// the step before it by. That save's `set` is not known any more: its entry cuts
// what was undone in every file. Not the manifest, which no save writes alone, nor a
// main.py the blocks make; nothing with a mark there.
int moy_journal_follow(const char *cart, const char *const *files, size_t nfiles, int64_t ts);
// Moves with every write made here to any cart's journal, whoever asked for it.
uint32_t moy_journal_gen(void);

// The step is whole: its mark goes.
int moy_journal_done(const char *cart);
// A SAVE whole, on any task the store takes: with BASE or MARK moy_journal_base
// for the files whose `step` is set (its step in `*opened`), each file written
// (moy_fs.h's publish in its two halves; NULL data: removed), its entry
// (moy_journal_append) where `step` is set, and with DONE moy_journal_done; DONE
// with no file closes the step that the saves before it made. It
// lets the store go between ops (moy_store_yield), so the VM and the T-Deck's
// next frame wait for one file op and never for the save. The first file
// refused ends it, with no entry and the mark left. `st->step` goes on
// with the step an earlier save of it opened; `st->seq` is this one's first
// new entry, 0 for none. With GO it is a walk instead: the files `st->set` as
// the step `st->at` left them (moy_journal_walk), and done.
enum { MOY_JSAVE_BASE = 1, MOY_JSAVE_MARK = 2, MOY_JSAVE_DONE = 4,
       MOY_JSAVE_GO = 8 };
#define MOY_JSAVE_FILES 24
int moy_journal_save(const char *cart, const moy_jfile_t *f, size_t n, int how,
                     moy_jstep_t *st, uint32_t *opened);
// 1 and what a walk answers in `out` where a mark was found and its files put
// right (the caller makes what follows from them, then moy_journal_done), 0
// where there was nothing to do, or a negative errno value.
int moy_journal_recover(const char *cart, moy_buf_t *out);

// After a save wrote `file`: `data` is what it became, NULL where it was
// removed; what the manifest says is read from it, whatever `data` is. `grad`
// is the graduation rider (0, 1, or -1 for none).
int moy_journal_append(const char *cart, const char *file, const char *data,
                       size_t n, int grad, moy_jstep_t *st);

// A recording's file saved (`data`) or taken from the cart (NULL), with its
// entry: it writes and removes the file itself.
int moy_journal_sound(const char *cart, const char *file, const void *data, size_t n,
                      moy_jstep_t *st);

// Undo and redo over `files` (NULL: every file), and GO, which puts them back as
// step `at` left them: 1 and {"files": [...], "gone": [...], "note": ...,
// "marked": ...} in `out` (moy_buf_free; marked: moy_journal_done is owed), 0 at
// the floor or the ceiling or over a damaged snapshot, which refuses the whole
// step, or a negative errno value. With `at` 0 or more an undo or a redo goes
// from there, the document's place, and not from where the files stand.
enum { MOY_JOURNAL_UNDO, MOY_JOURNAL_REDO, MOY_JOURNAL_GO };
int moy_journal_walk(const char *cart, int how, const char *const *files, size_t nfiles,
                     int64_t at, moy_buf_t *out);
// The undo or redo that walk would take, with no file written: `fn` gets the
// text of each file it moves, and `out` says "at", the step that leaves `files`
// so, for a GO to write it: NULL for a file that is not there, and for "scenes"
// the list. 0 also where the texts do not tell the step whole: a recording, the
// title or a file but `files` moved, or a graduation taken back.
typedef void (*moy_jtext_fn)(void *ctx, const char *file, const char *text, size_t n);
int moy_journal_look(const char *cart, int redo, const char *const *files, size_t nfiles,
                     int64_t at, moy_jtext_fn fn, void *ctx, moy_buf_t *out);
// Whether an undo (redo 0) or a redo (redo 1) would restore something: 1 or 0.
// redo 2 asks both of one read: bit 0 an undo, bit 1 a redo.
// With `at` 0 or more the files are taken to stand where step `at` left them:
// what a document undone in RAM and not saved yet stands at.
int moy_journal_can(const char *cart, int redo, const char *const *files,
                    size_t nfiles, int64_t at);
// Entries dropped to bring the journal within its budget (>= 0), or a
// negative errno value.
int moy_journal_compact(const char *cart);

// The entries of `file` (NULL: every file), oldest first: `fn` gets each
// line's text, and a nonzero return stops the walk and is returned.
typedef int (*moy_jent_fn)(void *ctx, uint32_t seq, const char *line, size_t n);
int moy_journal_list(const char *cart, const char *file, moy_jent_fn fn,
                     void *ctx);
// The snapshot of entry `seq`, checked as an undo checks it: 0 and the text,
// MOY_FS_NONE when there is none or it is damaged.
int moy_journal_snap(const char *cart, uint32_t seq, moy_buf_t *out);
// Entry `seq`'s snapshot published over its file and appended as a new
// commit: `*seq_out` the new seq (0: the file already held it), MOY_FS_NONE
// when the snapshot is gone or damaged.
int moy_journal_restore(const char *cart, uint32_t seq, int64_t ts,
                        uint32_t *seq_out);

// The manifest's "graduated" set to `value`, as moy_carts' setter does: 1
// written, 0 already so or no manifest that reads.
int moy_journal_graduate(const char *cart, int value);

#endif // MOY_JOURNAL_H
