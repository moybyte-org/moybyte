# Map (grep -n a name to jump there):
#   journal_list      a file's entries (#136's timeline)
#   journal_snap      one entry's snapshot
#   journal_restore   an old snapshot appended as a new commit
#   journal_base      what a save's files held before it
#   journal_follow    what a save the power cut left with no entry
#   journal_append    record what a save made of a file
#   journal_sound     a recording saved or taken away, with its entry
#   save_step         a save of several files with its entries, off the frame
#   save_steps        what became of the last ones
#   journal_undo      take the newest step back
#   journal_redo      take the next step again
#   journal_go        the files as a step left them
#   journal_look      the step undo or redo would take, nothing written
#   journal_can_both  can undo and can redo, read-only
#   journal_recover   a save or a walk the power cut, put right
#   journal_compact   thin the history to the budget
#   journal_gen       moves with every journal write made here
# The per-project undo/redo journal (#7), moy_carts re-exports every name here.
# Its body is native/moy_store/moy_journal.c on every tier (the module
# `moy_store`; CPython's face of it is runtime/host/moy_store_binding.py): what
# is here is the face and the format every tier's files are in.

import json

try:
    import time as _time
except ImportError:  # pragma: no cover
    _time = None

import moy_store as _native

#
# A durable, per-project, reboot-surviving undo history stored on SD BESIDE the
# cart's files, in <cart>.moy/journal/:
#
#   journal.jsonl  APPEND-ONLY -- one JSON line per commit event:
#                  {"seq": N, "ts": ..., "file": "main.py", "snap": "s/000N-main.py",
#                   "len": C, "crc": X}
#                  the entry points at a FULL-FILE snapshot under journal/s/ and
#                  carries that snapshot's STAMP (chars + crc32). Full snapshots, not
#                  diffs: MicroPython-safe (no difflib), and one bad snapshot loses one
#                  step, never the whole history. The stamp is what lets the NEXT
#                  commit's no-op check answer without reading the snapshot back.
#                  In the snapshot's place an entry may say `"absent": 1` (no such
#                  file), `"held": "s/..."` (a recording) or `"info": ...` (what the
#                  manifest says: "manifest.json" its title and author, "scenes" its
#                  list): moy_journal.h, THE ENTRIES. `"step"` is the seq of the first
#                  entry of the same save, and `"note"` that step's small value.
#   cursor.json    {"cursors": {file: seq, ...}, "seq": N, "bytes": B} -- a PER-FILE
#                  undo position map (#111: one cursor per journaled file, so an undo
#                  on one file/tab never walks another file's timeline, and redo only
#                  lights up on the tab that actually has something ahead). Plus a
#                  legacy scalar `seq` (= the max applied seq across files, kept purely
#                  for old readers/tools). A cursor with no "cursors" map, missing AND
#                  unrecoverable, or torn beyond recovery, defaults every file to its
#                  newest entry -- the safe 'everything applied' state, and no older
#                  cursor shape is read.
#                  The file EXISTS ONLY WHILE SOMETHING IS REWOUND: a commit whose map
#                  is that same default removes it instead of writing it, because an
#                  absent cursor already says exactly that and saying it costs three
#                  file opens on a card (#154). When it is written it goes through
#                  _write_atomic and comes back through _read_recover, which is the
#                  pair that makes it torn-write-proof -- the write alone is not: a
#                  plain read of a torn cursor never opens the backup beside it.
#   s/000N-<file>  the per-commit full-file snapshots. Usually not written at all:
#                  every commit_* verb publishes the same bytes through _write_atomic
#                  first, which leaves them in the live file's spent crash backup, and
#                  the snapshot CLAIMS that file with a rename (`_claim_bak`). Such an
#                  entry is marked `"stamped": 1` and keeps moy_fs's stamp line as its
#                  first line, so it is read back through `_read_stamped`. A caller
#                  whose bytes were never published -- the graduation BASELINE entry --
#                  fails the stamp check and gets a plain written snapshot.
#
# CADENCE (v1.1 pinned): the line APPEND is a raw open(path, "a") -- O(1), one line
# appended per commit -- and NEVER _write_atomic (which rewrites the whole file, so
# every commit would be O(n) in the journal's length). The only non-append rewrites
# are the RARE per-file redo-tail truncation (a commit of file F after an undo of F)
# and journal_compact (rotation) -- both between-frames like every SD op.
#
# TORN-WRITE ORDERING GUARANTEE (must survive any edit to journal_append): a commit
# puts the SNAPSHOT down first, THEN raw-appends the log line, THEN settles the cursor.
# So a power loss can only ever leave (a) an UNREFERENCED orphan snapshot or (b) a torn
# last log line -- both dropped at load (json.loads-guarded), never a cursor pointing at
# a half-written entry. Neither the per-file cursor MAP nor the two cheaper shapes the
# steps now take change that: the snapshot may arrive as a RENAME of the publish backup
# rather than a write, and the cursor may be REMOVED rather than written (an absent one
# reads as the same map) -- but each still happens in this order, and the cursor is only
# ever advanced to seqs whose snapshot and log line are already durable.
#
# OPEN (`open.json`): the files a save or a walk of more than one is moving, there
#   until it is whole; `journal_recover`, as the cart loads, takes a save cut part way
#   back whole and finishes a walk.
#
# WALK (#111 PER-FILE): each file F carries its own cursor C[F] = the seq of F's applied
#   (live) entry, and the entries of one save are one STEP. A walk takes an OPTIONAL
#   `files` filter (a tuple of journal file names; None = every file):
#   undo  = the newest step that moved a filtered file taken back whole: every file
#           still standing at it goes to the entry before it (floor = what a file held
#           before the first save; finer, in-session undo stays in the editor's RAM).
#   redo  = the nearest step ahead of a filtered file, taken again whole.
#   a NEW commit of file F while F is rewound TRUNCATES F's redo tail and that of the
#   `files` it names (Google-Docs rule; other files' redo tails survive).
#
# ROTATION: a per-project cap of 64 entries OR 512KB of snapshots (whichever first,
# measured by summing the entries' own recorded `len` -- derived, so it cannot drift
# and costs no os.stat per snapshot), past which two neighbours of the older half that
# wrote the same files are joined, and where no two did the oldest quarter goes, so an
# undo passes only states the cart was in and moves no file but its tab's
# (a full journal.jsonl rewrite + snapshot deletes -- the one place the journal is not
# append-only). The newest step, the state before it and the
# redo tail stay. Recordings have a share of their own
# (MOY_JOURNAL_MAX_HELD): past it the oldest's bytes go and its entry stays.

JOURNAL_DIR = "journal"
JOURNAL_LOG = "journal.jsonl"
JOURNAL_CURSOR = "cursor.json"
JOURNAL_SNAP_DIR = "s"


# Seconds from 1970 to `time.time()`'s epoch (2000 on a board's MicroPython),
# so an entry's "ts" is Unix seconds on every tier, as a synced file's entry
# is (native/moy_kernel/moy_platform.h, moy_unix_time).
_EPOCH = 946684800 if _time is not None and _time.gmtime(0)[0] == 2000 else 0


def _journal_ts():
    if _time is None:
        return 0
    try:
        return int(_time.time()) + _EPOCH
    except Exception:  # noqa: BLE001 -- ts is informational; never let it break a commit
        return 0


def _files(files):
    return None if files is None else list(files)


_GEN = [0]


def journal_gen():
    """An int that moves with every write to any cart's journal, a sync's and
    another window's too, and with every cart deleted (`journal_moved`): an
    answer of `journal_can_both` keyed on it, the cart and the files is the
    answer while it holds."""
    return _native.journal_gen() + _GEN[0]


def journal_moved():
    """A cart was deleted: its journal went with it."""
    _GEN[0] += 1


def journal_base(cart_dir, files, sounds=(), mark=False, walk=None, what=None):
    """Before a save writes `files` and the recordings `sounds`: each one's
    state now, where the journal does not stand at it. `mark`: the save moves
    more than one file, so a cut in it is taken back as the cart next opens
    (`journal_recover`) unless `journal_done` said it was whole. The newest
    step they stand at, and the files `walk` with them: all the document is
    made of, whichever of them the save writes. With `walk`, as its first save
    asks, that step left them all so: what was undone in one of them, with
    another saved since, goes. `what`: what each
    becomes, the files and then the recordings (None: removed), by which a
    cut save is told from one somebody saved over."""
    return _native.journal_base(cart_dir, list(files) + list(sounds), len(sounds),
                    mark, _journal_ts(), _files(walk), what)


def journal_follow(cart_dir, files=None):
    """Before an undo is asked for in a cart just opened: a file of `files` the
    journal has entries of, left by a save the power cut with none for what it
    holds, gets one."""
    _native.journal_follow(cart_dir, _files(files), _journal_ts())


def journal_done(cart_dir):
    """The step begun by a `journal_base` with `mark`, or by a walk that says
    it is `marked`, is whole."""
    _native.journal_done(cart_dir)


def journal_append(cart_dir, file, data, grad=None, step=0, at=None, files=None,
                   note=None, exact=False):
    """After a save wrote `file`: `data` is what it became, None where it was
    removed; for manifest.json, JSON holding its title and author. The entry's
    seq, or None where the file already stood at this state. `grad` is the
    graduation rider (a bool, None for none). `step` is the seq of the
    save's first entry, 0 for that one; `at` the step the
    document came from where the editor went back in RAM, `exact` where it
    is that step's to the edit, whose own bytes go back; `files` those whose
    redo goes with a new entry, beside `file`'s; `note` a small value kept
    with the step."""
    return _native.journal_append(cart_dir, file, data,
                    None if grad is None else int(grad),
                    _journal_ts(), step, at,
                    _files(files), None if note is None else json.dumps(note), exact)


def journal_sound(cart_dir, file, pcm, step=0, at=None, files=None, note=None,
                  exact=False):
    """The recording `file` saved (`pcm`) or taken from the cart (None), with
    its entry, as `journal_append`; it writes and moves the file itself."""
    return _native.journal_sound(cart_dir, file, pcm, _journal_ts(), step, at,
                    _files(files), None if note is None else json.dumps(note), exact)


def _moved(text):
    return None if text is None else json.loads(text)


def save_step(cart_dir, group, files, base=False, mark=False, done=False, go=False, step=0,
              at=None, walk=None, note=None, exact=False):
    """One save of the cart's files, written with its undo entries by the
    store's saver, or now where no task saves (native/moy_store/moy_save.h).
    `files`: (name, its text or None to remove it, whether the journal keeps
    it). `base` and `mark` as `journal_base`, `done` as `journal_done`; `step`,
    `at`, `note` and `exact` as `journal_append`, `walk` its `files`; saves of
    one `group` are one step. `go`: the files `walk` as the step `at` left them
    instead (`journal_go`). What became of it is `save_steps`'."""
    _native.save_step(cart_dir, group, files, (1 if base else 0) | (2 if mark else 0)
                      | (4 if done else 0) | (8 if go else 0), _journal_ts(), step, at, _files(walk),
                      None if note is None else json.dumps(note), exact)


def save_steps():
    """[(group, the step its files stood at before it, its first entry's seq or 0,
    0 or an errno value)] of the `save_step`s done since the last call."""
    return _native.save_steps()


def journal_undo(cart_dir, files=None, at=None):
    """The newest step that moved one of `files` (None: any file) taken back
    whole: {"files": those it moved, "gone": the recordings whose bytes are no
    longer kept, "note": the step's, "marked": whether `journal_done` is owed
    once the caller has made what follows}. None at the floor or over a
    damaged snapshot. `at`: from where that step left the files, which a
    document undone in RAM stands at, whatever they hold."""
    return _moved(_native.journal_walk(cart_dir, 0, _files(files), at))


def journal_redo(cart_dir, files=None, at=None):
    """The nearest step ahead that moves one of `files`, as `journal_undo`."""
    return _moved(_native.journal_walk(cart_dir, 1, _files(files), at))


def journal_go(cart_dir, files, at):
    """`files` as step `at` left them, as `journal_undo`; what lies ahead of
    it stays."""
    return _moved(_native.journal_walk(cart_dir, 2, _files(files), at))


def journal_look(cart_dir, redo, files=None, at=None):
    """The step `journal_undo` or `journal_redo` would take, with nothing
    written: what they answer, and "at", the step that leaves `files` so
    (`journal_go` writes it), and "texts", {file: its text}. None also where
    texts do not tell it whole: a recording moved, or a file but `files`."""
    got = _native.journal_look(cart_dir, 1 if redo else 0, _files(files), at)
    if got is None:
        return None
    out = _moved(got[0])
    out["texts"] = got[1]
    return out


def journal_recover(cart_dir):
    """A save or a walk the power cut, put right: what it moved, as
    `journal_undo`, or None where there was none."""
    return _moved(_native.journal_recover(cart_dir))


def journal_can_undo(cart_dir, files=None):
    return _native.journal_can(cart_dir, False, _files(files), None)


def journal_can_redo(cart_dir, files=None):
    return _native.journal_can(cart_dir, True, _files(files), None)


def journal_can_both(cart_dir, files=None, at=None):
    """(can undo, can redo) of one read; `at`: as the files stood at that step."""
    bits = _native.journal_can(cart_dir, 2, _files(files), at)
    return (bool(bits & 1), bool(bits & 2))


def journal_compact(cart_dir):
    """The history thinned to the budget: how many entries went."""
    return _native.journal_compact(cart_dir)


def journal_list(cart_dir, file=None):
    """The entries of `file` (None: every file), oldest first."""
    return _native.journal_list(cart_dir, file)


def journal_snap(cart_dir, seq):
    """Entry `seq`'s snapshot, checked as an undo checks it, or None."""
    return _native.journal_snap(cart_dir, seq)


def journal_restore(cart_dir, seq):
    """Entry `seq`'s snapshot published over its file and appended as a new
    commit: the new seq, or None when the file already held it or the snapshot
    is gone."""
    return _native.journal_restore(cart_dir, seq, _journal_ts())
