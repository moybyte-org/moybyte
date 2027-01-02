"""The durable, per-project, reboot-surviving undo/redo journal (#7):
native/moy_store/moy_journal.c, through moy_carts' re-exported verbs.

Exercises the storage directly (no console): the append->undo->redo->new-commit-
truncates-tail walk, torn-tail recovery, the cap/compaction (oldest dropped + their
snapshots deleted), reboot survival (reload purely from the SD files), and that the
per-commit line append only adds bytes to the log.
"""

import json
import random
from tests import journal_files as jf
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# native/moy_store/moy_journal.h's budget.
MAX_ENTRIES = 64
MAX_BYTES = 512 * 1024


def _cart(tmp_path):
    """A minimal .moy folder with a live main.py to journal over."""
    from runtime import moy_carts
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    c = moy_carts.create("Journal Me", root, src="v0\n", type="app")
    return moy_carts, c["path"]


def _live(path, file="main.py"):
    return (Path(path) / file).read_text()


def _cursor(mc, path):
    """The scalar undo position. Read the way the journal reads it, because
    cursor.json exists only while something is REWOUND (#154): at rest there is
    no file, and the position is every file's newest entry."""
    return jf.cursor(path)


# -- (a) the walk: append -> undo -> redo -> new commit truncates the redo tail ----

def test_journal_walk_append_undo_redo_truncate(tmp_path):
    mc, path = _cart(tmp_path)

    # three durable commits of main.py
    mc.journal_append(path, "main.py", "v1\n"); (Path(path) / "main.py").write_text("v1\n")
    mc.journal_append(path, "main.py", "v2\n"); (Path(path) / "main.py").write_text("v2\n")
    mc.journal_append(path, "main.py", "v3\n"); (Path(path) / "main.py").write_text("v3\n")
    assert _live(path) == "v3\n"

    # undo twice: v3 -> v2 -> v1 (the live file is rewritten each step)
    assert mc.journal_undo(path)["files"] == ["main.py"]
    assert _live(path) == "v2\n"
    assert mc.journal_undo(path)["files"] == ["main.py"]
    assert _live(path) == "v1\n"

    # undo past the floor (the first snapshot) is a no-op
    assert mc.journal_undo(path) is None
    assert _live(path) == "v1\n"

    # redo steps forward again
    assert mc.journal_redo(path)["files"] == ["main.py"]
    assert _live(path) == "v2\n"

    # a NEW commit while rewound truncates the redo tail (Google-Docs rule): v3 is gone
    mc.journal_append(path, "main.py", "v4\n"); (Path(path) / "main.py").write_text("v4\n")
    assert _live(path) == "v4\n"
    assert mc.journal_redo(path) is None                # nothing ahead of v4 anymore

    # and undo now walks v4 -> v2 -> v1 (v3 was dropped, its snapshot deleted)
    assert mc.journal_undo(path)["files"] == ["main.py"] and _live(path) == "v2\n"
    _jdir, _log, _cur, snap_dir = jf.paths(path)
    snaps = sorted(p.name for p in Path(snap_dir).iterdir())
    assert not any("v3" in _read_snap(snap_dir, n) for n in snaps)


def _read_snap(snap_dir, name):
    return (Path(snap_dir) / name).read_text()


def test_journal_walk_is_multi_file(tmp_path):
    # ONE journal spans all of a cart's files: undo steps the GLOBAL timeline in reverse
    # chronological order and restores the file of the commit it's undoing to that file's
    # PREVIOUS snapshot -- leaving the other files untouched. Each file's floor is its own
    # first snapshot (finer undo stays in the editor's RAM).
    mc, path = _cart(tmp_path)
    (Path(path) / "sprites.moygfx").write_text("SP0\n")

    mc.journal_append(path, "main.py", "A\n"); (Path(path) / "main.py").write_text("A\n")
    mc.journal_append(path, "sprites.moygfx", "SP1\n"); (Path(path) / "sprites.moygfx").write_text("SP1\n")
    mc.journal_append(path, "main.py", "B\n"); (Path(path) / "main.py").write_text("B\n")
    mc.journal_append(path, "sprites.moygfx", "SP2\n"); (Path(path) / "sprites.moygfx").write_text("SP2\n")

    assert mc.journal_undo(path)["files"] == ["sprites.moygfx"]     # newest commit: SP2 -> SP1
    assert _live(path, "sprites.moygfx") == "SP1\n"
    assert _live(path, "main.py") == "B\n"               # main untouched

    assert mc.journal_undo(path)["files"] == ["main.py"]            # next back: B -> A
    assert _live(path, "main.py") == "A\n"
    assert _live(path, "sprites.moygfx") == "SP1\n"      # sprites untouched

    assert mc.journal_undo(path) is None                 # sprites' first commit = its floor


def test_journal_dedup_writes_nothing_when_unchanged(tmp_path):
    # A commit identical to the current state is a no-op (the snapshot-ceiling's core:
    # "a debounce that fires with nothing changed writes nothing").
    mc, path = _cart(tmp_path)
    assert mc.journal_append(path, "main.py", "same\n") == 1
    assert mc.journal_append(path, "main.py", "same\n") is None    # no new seq
    _jdir, _log, _cur, snap_dir = jf.paths(path)
    assert len(list(Path(snap_dir).iterdir())) == 1               # only ONE snapshot


# -- (b) torn-tail recovery: a corrupt last jsonl line is dropped at load ----------

def test_journal_torn_tail_line_is_dropped(tmp_path):
    mc, path = _cart(tmp_path)
    mc.journal_append(path, "main.py", "one\n")
    mc.journal_append(path, "main.py", "two\n")
    _jdir, log_path, _cur, _snap = jf.paths(path)

    # Simulate a power loss mid-append: a truncated final JSON line with no newline.
    with open(log_path, "a") as f:
        f.write('{"seq": 3, "ts": 0, "file": "main.py", "sn')   # torn -- no closing brace

    entries = jf.entries(log_path)
    assert [e["seq"] for e in entries] == [1, 2]        # the torn line was dropped
    # And undo still walks the two intact commits.
    (Path(path) / "main.py").write_text("two\n")
    assert mc.journal_undo(path)["files"] == ["main.py"]
    assert _live(path) == "one\n"


# -- (b2) F1: a torn/truncated snapshot is REFUSED, never copied over good work ------

def test_journal_undo_refuses_torn_snapshot(tmp_path):
    # A device power loss can leave a snapshot 0-byte / truncated (non-atomic writes,
    # no fsync). undo must validate it against the recorded `len` and REFUSE rather than
    # overwrite the live file with garbage -- "one bad snapshot loses one step, never the
    # whole history."
    mc, path = _cart(tmp_path)
    mc.journal_append(path, "main.py", "good-one\n"); (Path(path) / "main.py").write_text("good-one\n")
    mc.journal_append(path, "main.py", "good-two\n"); (Path(path) / "main.py").write_text("good-two\n")

    # Corrupt the snapshot undo WOULD restore (seq 1 = good-one): truncate it to garbage.
    _jdir, log_path, _cur, snap_dir = jf.paths(path)
    seq1 = jf.entries(log_path)[0]
    (Path(snap_dir) / Path(seq1["snap"]).name).write_text("go")   # len 2 != recorded 9

    assert mc.journal_undo(path) is None                # refused -- snapshot damaged
    assert _live(path) == "good-two\n"                  # the good live file is UNTOUCHED


def test_journal_undo_refuses_empty_snapshot(tmp_path):
    mc, path = _cart(tmp_path)
    mc.journal_append(path, "main.py", "keep-me\n"); (Path(path) / "main.py").write_text("keep-me\n")
    mc.journal_append(path, "main.py", "current\n"); (Path(path) / "main.py").write_text("current\n")
    _jdir, log_path, _cur, snap_dir = jf.paths(path)
    seq1 = jf.entries(log_path)[0]
    (Path(snap_dir) / Path(seq1["snap"]).name).write_text("")     # 0-byte snapshot

    assert mc.journal_undo(path) is None
    assert _live(path) == "current\n"                   # not blanked out


def test_journal_redo_refuses_torn_snapshot(tmp_path):
    mc, path = _cart(tmp_path)
    mc.journal_append(path, "main.py", "r1\n"); (Path(path) / "main.py").write_text("r1\n")
    mc.journal_append(path, "main.py", "r2\n"); (Path(path) / "main.py").write_text("r2\n")
    assert mc.journal_undo(path)["files"] == ["main.py"] and _live(path) == "r1\n"

    # Corrupt the redo target (seq 2 = r2) and confirm redo won't overwrite r1 with junk.
    _jdir, log_path, _cur, snap_dir = jf.paths(path)
    seq2 = jf.entries(log_path)[1]
    (Path(snap_dir) / Path(seq2["snap"]).name).write_text("XYZLONGER")   # len != recorded
    assert mc.journal_redo(path) is None
    assert _live(path) == "r1\n"                          # untouched


def test_journal_undo_restores_a_legit_empty_snapshot(tmp_path):
    # An entry that snapshotted a genuinely EMPTY file (len == 0) still restores -- the
    # length check must not reject a valid empty state.
    mc, path = _cart(tmp_path)
    mc.journal_append(path, "notes.txt", ""); (Path(path) / "notes.txt").write_text("")
    mc.journal_append(path, "notes.txt", "hello\n"); (Path(path) / "notes.txt").write_text("hello\n")
    assert mc.journal_undo(path)["files"] == ["notes.txt"]
    assert _live(path, "notes.txt") == ""                # restored the empty state cleanly


# -- (c) the cap / compaction: oldest entries + their snapshots are dropped ---------

def test_a_full_journal_is_thinned_and_keeps_its_first_state(tmp_path):
    mc, path = _cart(tmp_path)
    n = MAX_ENTRIES + 3
    for i in range(1, n + 1):
        mc.journal_append(path, "main.py", "V%d\n" % i)
        (Path(path) / "main.py").write_text("V%d\n" % i)

    entries = jf.entries(jf.paths(path)[1])
    seqs = [e["seq"] for e in entries]
    assert len(seqs) <= MAX_ENTRIES                     # rotated down to the cap
    assert seqs[-1] == n                                # the newest commit survives
    assert 1 in seqs and 2 not in seqs and 3 in seqs    # every second old one went, never the first
    assert seqs[-MAX_ENTRIES // 2:] == list(range(n - MAX_ENTRIES // 2 + 1, n + 1))

    # the dropped entries' snapshots are gone from disk (not just unlinked from the log)
    _jdir, _log, _cur, snap_dir = jf.paths(path)
    assert sorted(int(p.name[:4]) for p in Path(snap_dir).iterdir()) == seqs

    # the current state still undoes cleanly within the surviving window
    assert mc.journal_undo(path)["files"] == ["main.py"]
    assert _live(path) == "V%d\n" % (n - 1)


def test_journal_bytes_cap_triggers_compaction(tmp_path):
    # The 512 KiB cap fires independently of the 64-entry cap (whichever first).
    mc, path = _cart(tmp_path)
    size = 100 * 1024
    for i in range(8):
        text = ("%03d" % i) * (size // 3) + "\n"
        mc.journal_append(path, "main.py", text)
        (Path(path) / "main.py").write_text(text)

    _jdir, log_path, _cur, snap_dir = jf.paths(path)
    assert jf.total_len(jf.entries(log_path)) <= MAX_BYTES   # held under the byte cap
    assert len(jf.entries(log_path)) < 8                     # oldest rolled off


def test_journal_compact_keeps_current_state(tmp_path):
    # Compaction never drops the CURRENT state's snapshot -- undo/current always
    # resolves.
    mc, path = _cart(tmp_path)
    for i in range(MAX_ENTRIES + 4):
        mc.journal_append(path, "main.py", "S%d\n" % i)
        (Path(path) / "main.py").write_text("S%d\n" % i)
    entries = jf.entries(jf.paths(path)[1])
    assert entries
    cur = jf.current_snap(entries, _cursor(mc, path), "main.py")
    _jdir = jf.paths(path)[0]
    assert (Path(_jdir) / cur).read_text() == "S%d\n" % (MAX_ENTRIES + 3)


# -- (d) reboot survival: a fresh load sees only the SD files -----------------------

def test_journal_survives_reboot(tmp_path):
    import importlib
    mc, path = _cart(tmp_path)
    mc.journal_append(path, "main.py", "boot1\n"); (Path(path) / "main.py").write_text("boot1\n")
    mc.journal_append(path, "main.py", "boot2\n"); (Path(path) / "main.py").write_text("boot2\n")
    assert _cursor(mc, path) == 2

    # "Reboot": re-import the module fresh (no in-RAM state carries over) and keep going
    # purely off the on-SD journal/ files.
    import runtime.moy_carts as reloaded
    reloaded = importlib.reload(reloaded)
    assert reloaded.journal_undo(path)["files"] == ["main.py"]
    assert _live(path) == "boot1\n"
    assert reloaded.journal_redo(path)["files"] == ["main.py"]
    assert _live(path) == "boot2\n"


# -- (e) discipline proof: the per-commit line append is O(1), NOT _write_atomic ----

def test_journal_append_only_adds_to_the_log(tmp_path):
    # journal.jsonl grows by one line a commit: the existing prefix is byte-identical,
    # and a commit with nothing rewound writes no cursor at all (#154).
    mc, path = _cart(tmp_path)
    _jdir, log_path, cur, _snap = jf.paths(path)
    mc.journal_append(path, "main.py", "a\n")
    mc.journal_append(path, "main.py", "b\n")
    assert not Path(cur).exists()
    before = Path(log_path).read_bytes()
    mc.journal_append(path, "main.py", "c\n")
    after = Path(log_path).read_bytes()
    assert after.startswith(before)
    assert len(after) > len(before)


def test_journal_no_dir_until_first_append(tmp_path):
    # A cart that is only opened/played (never committed) grows no journal/ folder --
    # the journal is lazy, so a read-only session costs zero SD.
    mc, path = _cart(tmp_path)
    assert not (Path(path) / "journal").exists()
    mc.journal_append(path, "main.py", "x\n")
    assert (Path(path) / "journal" / "journal.jsonl").exists()


def test_a_no_op_append_writes_nothing(tmp_path):
    # A no-op append (the content-dedup skip) touches nothing in the journal.
    mc, path = _cart(tmp_path)
    mc.journal_append(path, "main.py", "same\n")
    jdir = Path(jf.paths(path)[0])
    before = sorted((str(p), p.stat().st_mtime_ns) for p in jdir.rglob("*"))
    assert mc.journal_append(path, "main.py", "same\n") is None
    assert sorted((str(p), p.stat().st_mtime_ns) for p in jdir.rglob("*")) == before


# -- (f) #111 PER-FILE cursors: a scoped undo/redo walks only the tab's file(s) --------

def _two_file_cart(tmp_path):
    """A cart with TWO journaled files, each committed twice (main.py: A,B; the map:
    M1,M2), the common shape behind the per-tab scoping tests below."""
    mc, path = _cart(tmp_path)
    mc.journal_append(path, "main.py", "A\n"); (Path(path) / "main.py").write_text("A\n")
    mc.journal_append(path, "main.py", "B\n"); (Path(path) / "main.py").write_text("B\n")
    mc.journal_append(path, "map.moymap", "M1\n"); (Path(path) / "map.moymap").write_text("M1\n")
    mc.journal_append(path, "map.moymap", "M2\n"); (Path(path) / "map.moymap").write_text("M2\n")
    return mc, path


def test_scoped_undo_on_one_file_never_touches_the_other(tmp_path):
    # The core #111 fix: an undo scoped to main.py reverts ONLY main.py, leaving the
    # map's newest commit intact -- even though the map committed LAST (higher seq).
    mc, path = _two_file_cart(tmp_path)
    assert mc.journal_undo(path, ("main.py",))["files"] == ["main.py"]
    assert _live(path, "main.py") == "A\n"           # code stepped back B -> A
    assert _live(path, "map.moymap") == "M2\n"       # the map is UNTOUCHED

    # A second scoped undo hits main.py's floor (its first snapshot) -> None, and the
    # map is STILL untouched (a floor on one file never spills onto another).
    assert mc.journal_undo(path, ("main.py",)) is None
    assert _live(path, "map.moymap") == "M2\n"


def test_scoped_redo_dim_is_per_file(tmp_path):
    # The exact reported symptom, at the storage layer: undo on one file lights ITS redo
    # while the OTHER file's redo stays dim (nothing was undone there).
    mc, path = _two_file_cart(tmp_path)
    assert mc.journal_can_redo(path, ("main.py",)) is False    # nothing undone yet
    assert mc.journal_can_redo(path, ("map.moymap",)) is False

    mc.journal_undo(path, ("main.py",))              # rewind ONLY main.py
    assert mc.journal_can_redo(path, ("main.py",)) is True      # its redo armed
    assert mc.journal_can_redo(path, ("map.moymap",)) is False  # the map stays DIM
    # ...and the whole-project (files=None) view sees the redo (compat).
    assert mc.journal_can_redo(path) is True
    # The bar's one read answers both, as the two checks do.
    from runtime import moy_journal
    for scope in (("main.py",), ("map.moymap",), None):
        assert moy_journal.journal_can_both(path, scope) == (
            mc.journal_can_undo(path, scope), mc.journal_can_redo(path, scope))


def test_per_file_truncation_preserves_the_other_files_redo_tail(tmp_path):
    # A commit of file F drops only F's redo tail; another file rewound in the same
    # session keeps its redo tail (they don't share one global cursor anymore).
    mc, path = _two_file_cart(tmp_path)
    mc.journal_undo(path, ("map.moymap",))           # map: M2 -> M1 (map redo = M2 armed)
    mc.journal_undo(path, ("main.py",))              # main: B -> A (main redo = B armed)

    # A NEW main.py commit truncates main's redo tail (B) -- but NOT the map's (M2).
    mc.journal_append(path, "main.py", "C\n"); (Path(path) / "main.py").write_text("C\n")
    assert mc.journal_can_redo(path, ("main.py",)) is False     # main's B was truncated
    assert mc.journal_can_redo(path, ("map.moymap",)) is True   # the map's M2 survived
    assert mc.journal_redo(path, ("map.moymap",))["files"] == ["map.moymap"]
    assert _live(path, "map.moymap") == "M2\n"


def test_a_cursor_without_a_map_loads_as_everything_applied(tmp_path):
    # No older cursor shape is read: a cursor.json carrying only a scalar `seq`
    # (the pre-#111 form) is the same as a missing one -- every file sits at its
    # newest entry, the safe 'everything applied' state.
    mc, path = _cart(tmp_path)
    mc.journal_append(path, "main.py", "A\n")            # seq 1
    mc.journal_append(path, "map.moymap", "M1\n")        # seq 2
    mc.journal_append(path, "main.py", "B\n")            # seq 3
    _jdir, _log, cur, _snap = jf.paths(path)
    Path(cur).write_text(json.dumps({"seq": 2, "bytes": 999}))

    entries = jf.entries(_log)
    assert jf.cursors(cur, entries) == {"main.py": 3, "map.moymap": 2}
    assert mc.journal_can_redo(path, ("main.py",)) is False

def test_missing_and_torn_cursor_default_to_newest(tmp_path):
    # A missing/torn cursor.json defaults every file to its newest entry (the safe
    # 'everything applied' state) -- so undo works and redo is dim.
    mc, path = _two_file_cart(tmp_path)
    _jdir, _log, cur, _snap = jf.paths(path)
    Path(cur).write_text("{ this is torn json")       # unparseable cursor

    entries = jf.entries(_log)
    assert jf.cursors(cur, entries) == {"main.py": 2, "map.moymap": 4}
    assert mc.journal_can_redo(path, ("main.py",)) is False   # already at the top
    assert mc.journal_can_undo(path, ("main.py",)) is True


# -- (h) the snapshot is the publish backup, claimed (#154) -----------------------

def _commit(store, path, text, file="main.py"):
    """Publish `text` the way every commit_* verb does -- _write_atomic first,
    then the journal line -- so the backup the snapshot claims is there."""
    from runtime import moy_fs
    moy_fs._write_atomic(str(Path(path) / file), text)
    return store.journal_append(path, file, text)


def test_a_published_commit_claims_its_backup_instead_of_writing_the_payload(tmp_path):
    """The bytes are already on the medium: _write_atomic left a stamped copy in
    its backup, and that file is spent the moment the publish completes. The
    snapshot RENAMES it rather than putting a 20KB main.py down a third time
    (#154) -- so the commit writes no snapshot payload at all, and the entry
    says `stamped` so the reader knows to come back through the stamp."""
    store, path = _cart(tmp_path)
    src = "def _draw():\n    cls(3)\n"

    _commit(store, path, "v0\n")               # the first commit builds journal/ + s/
    _commit(store, path, src)

    jdir = path + "/journal"
    entries = jf.entries(jdir + "/journal.jsonl")
    assert len(entries) == 2
    e = entries[-1]
    assert e.get("stamped") == 1, "a published commit claims its backup"
    assert not Path(path + "/.main.py.moybak").exists(), "the spent backup MOVED"
    # and what an undo would restore is exactly the source, stamp line stripped
    assert jf.read_snap(jdir, e) == src


def test_bytes_that_were_never_published_get_a_written_snapshot(tmp_path):
    """The graduation BASELINE entry journals source that is NOT what the live
    file holds, so there is no backup of it to claim. It must fall through to
    writing its own copy rather than claiming the WRONG bytes."""
    store, path = _cart(tmp_path)
    _commit(store, path, "live\n")                 # the published state
    store.journal_append(path, "main.py", "a baseline that was never published\n")

    jdir = path + "/journal"
    entries = jf.entries(jdir + "/journal.jsonl")
    assert entries[-1].get("stamped") is None
    assert jf.read_snap(jdir, entries[-1]) == \
        "a baseline that was never published\n"
    assert jf.read_snap(jdir, entries[0]) == "live\n"


def test_both_snapshot_kinds_walk(tmp_path):
    """A claimed snapshot and a written one sit in the same history; undo must
    cross from one to the other and restore each exactly."""
    store, path = _cart(tmp_path)
    _commit(store, path, "v1\n")                      # claimed
    store.journal_append(path, "main.py", "v2\n")     # written (never published)
    (Path(path) / "main.py").write_text("v2\n")
    _commit(store, path, "v3\n")                      # claimed

    assert store.journal_undo(path)["files"] == ["main.py"]
    assert _live(path) == "v2\n"
    assert store.journal_undo(path)["files"] == ["main.py"]
    assert _live(path) == "v1\n"
    assert store.journal_redo(path)["files"] == ["main.py"]
    assert _live(path) == "v2\n"


def test_a_torn_claimed_snapshot_is_refused(tmp_path):
    """The claimed snapshot's own stamp is a crc over its payload -- strictly more
    than `len` can see. A snapshot whose text was mangled without changing its
    length must NOT be copied over the kid's live file."""
    store, path = _cart(tmp_path)
    _commit(store, path, "v1-good\n")
    _commit(store, path, "v2\n")

    jdir = path + "/journal"
    entries = jf.entries(jdir + "/journal.jsonl")
    snap = Path(jdir) / entries[0]["snap"]
    head, rest = snap.read_text().split("\n", 1)
    snap.write_text(head + "\n" + "v1-BAD!\n")        # same length, wrong bytes
    assert jf.read_snap(jdir, entries[0]) is None
    assert store.journal_undo(path) is None            # refused
    assert _live(path) == "v2\n"                       # the live file is untouched


def test_a_torn_cursor_is_recovered_not_defaulted(tmp_path):
    """The cursor is written with the three-write publish; this is the read half
    that makes that mean something. A cursor torn mid-publish -- the FAT case:
    truncated, so a strict PREFIX of the backup -- must come back as the position
    it held, not as the safe 'everything applied' default (#154)."""
    store, path = _cart(tmp_path)
    for text in ("v1\n", "v2\n", "v3\n"):
        _commit(store, path, text)
    assert store.journal_undo(path)["files"] == ["main.py"]     # rewind: cursor is no longer newest
    assert _live(path) == "v2\n"

    _jdir, log, cur, _snap = jf.paths(path)
    whole = Path(cur).read_text()
    Path(cur).write_text(whole[:len(whole) // 2])    # a torn publish of the cursor

    entries = jf.entries(log)
    cursors = jf.cursors(cur, entries)
    assert cursors != jf.newest_by_file(entries), \
        "a recoverable cursor must not fall back to the default"
    assert cursors == {"main.py": 2}
    assert store.journal_can_redo(path, ("main.py",)) is True


def test_a_rewound_cursor_is_written(tmp_path):
    """The other half of the cursor rule (#154): a commit with nothing rewound
    writes no cursor, but an undo leaves a position nothing can recompute."""
    mc, path = _cart(tmp_path)
    _jdir, _log, cur, _snap = jf.paths(path)
    for text in ("a\n", "b\n"):
        mc.journal_append(path, "main.py", text)
        (Path(path) / "main.py").write_text(text)
    assert not Path(cur).exists(), "at rest the cursor is absent, not written"

    assert mc.journal_undo(path)["files"] == ["main.py"]
    assert Path(cur).exists()

    # ...and stepping back to the top removes it again -- the default needs no file
    assert mc.journal_redo(path)["files"] == ["main.py"]
    assert not Path(cur).exists()
    assert _live(path) == "b\n"


# -- steps (moy_journal.h, THE STEPS) ----------------------------------------------

def _save(path, files, sounds=(), walk=None, note=None, done=True):
    """One save of `files` ({name: text, or None for removed}) and `sounds`
    ({name: bytes or None}), as `ProjectStore._commit_asset` makes one."""
    from runtime import moy_journal as j
    sounds = dict(sounds)
    j.journal_base(path, list(files), list(sounds), mark=len(files) + len(sounds) > 1,
                   what=list(files.values()) + list(sounds.values()))
    step = 0
    for name, pcm in sounds.items():
        step = step or j.journal_sound(path, name, pcm, step=step, files=walk, note=note) or 0
    for name, text in files.items():
        f = Path(path) / name
        if text is None:
            f.unlink()
        else:
            f.parent.mkdir(exist_ok=True)
            f.write_text(text)
        seq = j.journal_append(path, name, text, step=step, files=walk, note=note)
        step = step or seq or 0
    if done:
        j.journal_done(path)
    return step


def _reads(path, *names):
    out = []
    for n in names:
        f = Path(path) / n
        out.append(f.read_bytes().decode("latin-1") if f.exists() else None)
    return out


def test_a_saves_files_go_back_and_forth_together(tmp_path):
    mc, path = _cart(tmp_path)
    (Path(path) / "main.py").write_text("a")
    _save(path, {"main.py": "b", "map.moymap": "m"}, note=["map", 3])
    _save(path, {"main.py": "c"})
    assert mc.journal_undo(path)["files"] == ["main.py"]
    # asked over one of its files, the step takes them all; the new file goes
    got = mc.journal_undo(path, ("map.moymap",))
    assert sorted(got["files"]) == ["main.py", "map.moymap"] and got["note"] == ["map", 3]
    assert _reads(path, "main.py", "map.moymap") == ["a", None]
    assert mc.journal_can_undo(path) is False
    got = mc.journal_redo(path, ("main.py",))
    assert got["note"] == ["map", 3]
    assert _reads(path, "main.py", "map.moymap") == ["b", "m"]


def test_a_step_waits_for_a_newer_change_of_one_of_its_files(tmp_path):
    """The step moved a file that has moved again since: undone over the
    other file, that file's step goes with the newer one left as it is."""
    mc, path = _cart(tmp_path)
    _save(path, {"a.txt": "1", "b.txt": "1"})
    _save(path, {"a.txt": "2"})
    assert mc.journal_undo(path, ("b.txt",))["files"] == ["b.txt"]
    assert _reads(path, "a.txt", "b.txt") == ["2", None]


def test_a_new_edit_ends_redo_over_the_whole_walk(tmp_path):
    mc, path = _cart(tmp_path)
    _save(path, {"a.txt": "1"})
    _save(path, {"b.txt": "1"})
    mc.journal_undo(path)
    _save(path, {"a.txt": "2"}, walk=("a.txt", "b.txt"))
    assert mc.journal_can_redo(path) is False
    assert mc.journal_redo(path) is None


def test_what_a_file_held_before_its_first_save_comes_back(tmp_path):
    mc, path = _cart(tmp_path)
    (Path(path) / "main.py").write_text("seeded")
    _save(path, {"main.py": "typed"})
    (Path(path) / "main.py").write_text("changed outside")
    _save(path, {"main.py": "typed again"})
    for was in ("changed outside", "typed", "seeded"):
        assert mc.journal_undo(path)
        assert _reads(path, "main.py") == [was]
    assert mc.journal_undo(path) is None


def test_a_document_saved_where_an_undo_brought_it_makes_no_entry(tmp_path):
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    one = _save(path, {"m.txt": "1"})
    _save(path, {"m.txt": "2"})
    n = len(mc.journal_list(path))
    (Path(path) / "m.txt").write_text("1 written another way")
    assert j.journal_append(path, "m.txt", "1 written another way", at=one, exact=True) is None
    assert _reads(path, "m.txt") == ["1"]
    assert len(mc.journal_list(path)) == n
    assert j.journal_can_both(path) == (True, True)
    assert mc.journal_redo(path) and _reads(path, "m.txt") == ["2"]


def test_a_recording_is_in_one_place(tmp_path):
    mc, path = _cart(tmp_path)
    pcm = bytes(range(256)) * 4
    snaps = Path(path) / "journal" / "s"
    _save(path, {"sounds.json": "{}"}, {"clip_00.pcm": pcm})
    assert not list(snaps.glob("*.pcm"))
    assert mc.journal_undo(path)["gone"] == []
    assert _reads(path, "sounds.json", "clip_00.pcm") == [None, None]
    assert [f.read_bytes() for f in snaps.glob("*.pcm")] == [pcm]
    mc.journal_redo(path)
    assert (Path(path) / "clip_00.pcm").read_bytes() == pcm and not list(snaps.glob("*.pcm"))


TABS = {"map": [("map.moymap",)],
        "paint": [("sprites.moygfx",), ("sprites.moygfx", "flags.moyflags"), ("flags.moyflags",)],
        "blocks": [("blocks.json", "main.py")],
        "scene": [("scenes/a.moyscene",)]}


@pytest.mark.parametrize("seed", range(8))
def test_a_tabs_undo_moves_no_other_tabs_files(tmp_path, seed):
    """Saves of tabs in turns of one to forty, far past the budget, then Undo
    in one tab to its end: no file of another tab moves, each state is one the
    tab was in, and Redo brings back the newest."""
    rnd = random.Random(seed)
    mc, path = _cart(tmp_path)
    (Path(path) / "main.py").write_text("-")
    names = sorted({f for sets in TABS.values() for s in sets for f in s})
    was, i = {t: [_reads(path, *names)] for t in TABS}, 0
    while i < 200:
        tab = rnd.choice(sorted(TABS))
        for _ in range(rnd.choice((1, 1, 2, 5, 40))):
            i += 1
            _save(path, {f: str(i) for f in rnd.choice(TABS[tab])})
            was[tab].append(_reads(path, *names))
    assert len(mc.journal_list(path)) <= MAX_ENTRIES
    end = _reads(path, *names)
    for tab, sets in TABS.items():
        own = sorted({f for s in sets for f in s})
        others = [f for f in names if f not in own]
        at = [names.index(f) for f in own]
        states = [[s[k] for k in at] for s in was[tab]]
        kept = _reads(path, *others)
        n = 0
        while mc.journal_undo(path, tuple(own)):
            n += 1
            assert _reads(path, *others) == kept, (tab, n)
            assert _reads(path, *own) in states, (tab, n)
        while mc.journal_redo(path, tuple(own)):
            pass
        assert _reads(path, *names) == end, tab


def _depth(mc, path, files=None):
    n = 0
    while mc.journal_undo(path, files):
        n += 1
    return n


def test_past_its_budget_the_history_gives_up_detail_first_then_its_start(tmp_path):
    """One tab's run of saves is thinned between its first state and its last;
    with tabs in turn no two neighbours wrote the same, and the oldest steps
    go instead, a quarter at a time."""
    mc, path = _cart(tmp_path)
    (Path(path) / "map.moymap").write_text("first")
    for i in range(200):
        _save(path, {"map.moymap": "m%d" % i})
    n = _depth(mc, path)
    assert n >= MAX_ENTRIES // 2 and _reads(path, "map.moymap") == ["first"]

    mc, path = _cart(tmp_path / "b")
    both = ("map.moymap", "sprites.moygfx")
    for f in both:
        (Path(path) / f).write_text("first")
    for i in range(200):
        _save(path, {both[i % 2]: "s%d" % i})
    n = _depth(mc, path)
    assert MAX_ENTRIES // 2 <= n < MAX_ENTRIES
    assert _reads(path, *both) == ["s%d" % (198 - n), "s%d" % (199 - n)] or \
        _reads(path, *both) == ["s%d" % (199 - n), "s%d" % (198 - n)]


def test_steps_of_other_files_are_never_joined(tmp_path):
    """A save of two files between saves of one: an undo over the one takes
    its own newest step, and the two go back together or not at all."""
    mc, path = _cart(tmp_path)
    for i in range(120):
        _save(path, {"a.txt": "a%d" % i, "b.txt": "b%d" % i} if i % 2 else {"a.txt": "a%d" % i})
    while True:
        b = _reads(path, "b.txt")
        got = mc.journal_undo(path, ("a.txt",))
        if not got:
            break
        now = _reads(path, "a.txt", "b.txt")
        if sorted(got["files"]) == ["a.txt"]:
            assert now[1:] == b
        else:
            assert int(now[0][1:]) == int(now[1][1:]) + 1


def test_the_manifest_gives_back_its_title_and_scenes_alone(tmp_path):
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    man = Path(path) / "manifest.json"

    def put(title, scenes, version):
        man.write_text(json.dumps({"title": title, "version": version,
                                   "moybyte": {"assets": {"scenes": scenes}, "edit": [1]}}))
    put("One", ["a", "b"], 1)
    j.journal_base(path, ("manifest.json", "scenes"))
    put("Two", ["b"], 2)
    step = j.journal_append(path, "manifest.json", "")
    j.journal_append(path, "scenes", "", step=step)
    assert sorted(j.journal_undo(path)["files"]) == ["manifest.json", "scenes"]
    assert json.loads(man.read_text()) == {
        "title": "One", "version": 2, "moybyte": {"assets": {"scenes": ["a", "b"]}, "edit": [1]}}


def test_a_save_cut_part_way_is_taken_back_whole(tmp_path):
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    (Path(path) / "map.moymap").write_text("m1")
    _save(path, {"scenes/a.moyscene": "[]", "map.moymap": "m2"}, done=False)
    assert j.journal_recover(path)
    j.journal_done(path)
    assert _reads(path, "scenes/a.moyscene", "map.moymap") == [None, "m1"]
    assert j.journal_recover(path) is None
    assert j.journal_can_both(path) == (False, False)


def test_thinning_never_parts_a_steps_files(tmp_path):
    """Steps of two files among steps of one, far past the budget: after every
    save, walking all the way back finds the two at the same number."""
    mc, path = _cart(tmp_path)
    for i in range(150):
        files = {"a.txt": "a%d" % i, "b.txt": "b%d" % i} if i % 3 else {"c.txt": "c%d" % i}
        _save(path, files)
    assert len(mc.journal_list(path)) <= MAX_ENTRIES
    pairs = []
    while mc.journal_undo(path):
        a, b = _reads(path, "a.txt", "b.txt")
        pairs.append((a, b))
        assert (a is None) == (b is None) and (a or "a")[1:] == (b or "b")[1:]
    assert len(set(pairs)) > 12


@pytest.mark.parametrize("seed", range(6))
def test_a_long_undo_shows_only_what_was(tmp_path, seed):
    """Saves of one to three files of five, far past the budget: the walk over
    all of them, as Junior's Undo is, passes only through states the cart was
    in, the newest two among them, and Redo comes back by the same. Joined
    steps keep a note of their own."""
    rnd = random.Random(seed)
    mc, path = _cart(tmp_path)
    names = ("config.moyconf", "map.moymap", "scenes/a.moyscene", "scenes/b.moyscene", "sprites.moygfx")
    was = [_reads(path, *names)]
    for i in range(160):
        files = rnd.sample(names, rnd.choice((1, 1, 2, 3)))
        _save(path, {f: str(i) for f in files}, walk=names, note=["step", i])
        was.append(_reads(path, *names))
    assert len(mc.journal_list(path)) <= MAX_ENTRIES
    seen, notes = [], []
    while True:
        got = mc.journal_undo(path, names)
        if not got:
            break
        seen.append(_reads(path, *names))
        notes.append(got["note"][1])
    assert [s for s in seen if s not in was] == []
    assert seen[0] == was[-2] and len(seen) > 12
    assert notes == sorted(notes, reverse=True)
    back = []
    while mc.journal_redo(path, names):
        back.append(_reads(path, *names))
    assert back == seen[-2::-1] + [was[-1]]


@pytest.mark.parametrize("seed", range(6))
def test_no_step_of_a_long_undo_changes_nothing(tmp_path, seed):
    """Edits there and back (a stamp and the eraser), far past the budget: two
    that undo each other are no step once they are joined."""
    rnd = random.Random(seed)
    mc, path = _cart(tmp_path)
    names = ("map.moymap", "scenes/a.moyscene", "sprites.moygfx")
    now, was = dict.fromkeys(names), [[None] * 3]
    for i in range(200):
        files = {f: rnd.choice([t for t in ("a", "b", None) if t != now[f]])
                 for f in rnd.sample(names, rnd.choice((1, 1, 2)))}
        _save(path, files, walk=names)
        now.update(files)
        was.append(_reads(path, *names))
    ends = []
    for walk in (mc.journal_undo, mc.journal_redo, mc.journal_undo):
        seen = [_reads(path, *names)]
        while walk(path, names):
            seen.append(_reads(path, *names))
        assert all(a != b for a, b in zip(seen, seen[1:])), seed
        assert len(seen) > 12 and all(s in was for s in seen)
        ends.append(seen[-1])
    assert ends == [ends[0], was[-1], ends[0]]


def test_a_walk_goes_from_the_step_the_document_was_undone_to(tmp_path):
    """The files stand at the newest step; the document went back in RAM to an
    earlier one, and nothing was saved: undo and redo go from there, and `go`
    puts the files at it, each in one walk and with no entry of its own."""
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    steps = [_save(path, {"m.txt": str(i), "n.txt": str(i)}) for i in range(5)]
    n = len(mc.journal_list(path))
    assert sorted(j.journal_undo(path, ("m.txt", "n.txt"), at=steps[3])["files"]) == ["m.txt", "n.txt"]
    assert _reads(path, "m.txt", "n.txt") == ["2", "2"]
    assert j.journal_redo(path, ("m.txt", "n.txt"), at=steps[0])["files"]
    assert _reads(path, "m.txt", "n.txt") == ["1", "1"]
    assert sorted(j.journal_go(path, ("m.txt", "n.txt"), steps[3])["files"]) == ["m.txt", "n.txt"]
    assert _reads(path, "m.txt", "n.txt") == ["3", "3"]
    # already there: it still says which files the document is to be read from
    assert sorted(j.journal_go(path, ("m.txt", "n.txt"), steps[3])["files"]) == ["m.txt", "n.txt"]
    assert j.journal_can_both(path) == (True, True) and len(mc.journal_list(path)) == n
    assert j.journal_redo(path) and _reads(path, "m.txt", "n.txt") == ["4", "4"]


def test_a_look_tells_the_step_and_writes_nothing(tmp_path):
    """`journal_look` answers what undo or redo would leave, and the step a `go`
    writes it by; a look goes on from the last one. A file but those asked for,
    or a recording, is not told."""
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    for i in range(4):
        _save(path, {"m.txt": str(i), "n.txt": str(i)})
    both = ("m.txt", "n.txt")
    one = j.journal_look(path, False, both)
    assert one["texts"] == {"m.txt": "2", "n.txt": "2"} and not one["marked"]
    two = j.journal_look(path, False, both, one["at"])
    assert two["texts"] == {"m.txt": "1", "n.txt": "1"}
    assert j.journal_look(path, True, both, two["at"])["texts"] == one["texts"]
    assert _reads(path, *both) == ["3", "3"]
    assert j.journal_look(path, False, ("m.txt",)) is None
    assert j.journal_go(path, both, two["at"]) and _reads(path, *both) == ["1", "1"]
    assert j.journal_redo(path) and _reads(path, *both) == ["2", "2"]
    assert j.journal_undo(path) and j.journal_undo(path)
    assert j.journal_look(path, False, both)["texts"] == {"m.txt": None, "n.txt": None}


def test_a_program_with_its_keys_in_another_order_is_the_same(tmp_path):
    """A board's dict keeps no order, so one program is written in several."""
    from runtime import moy_journal as j
    _, path = _cart(tmp_path)
    a = {"b": [{"t": "x", "p": {"n": 1, "m": [1, 2]}}, {"t": "y"}], "v": 3, "made": "q"}
    c = {"v": 3, "b": [{"p": {"m": [1, 2], "n": 1}, "t": "x"}, {"t": "y"}], "made": "r", "owed": 1}
    d = {"v": 3, "b": [{"p": {"m": [2, 1], "n": 1}, "t": "x"}, {"t": "y"}]}
    e = {"v": 3, "b": [{"t": "y"}, {"p": {"m": [1, 2], "n": 1}, "t": "x"}]}
    assert j.journal_append(path, "blocks.json", json.dumps(a))
    n = len(j.journal_list(path))
    assert not j.journal_append(path, "blocks.json", json.dumps(c))
    assert len(j.journal_list(path)) == n
    for other in (d, e, a):
        assert j.journal_append(path, "blocks.json", json.dumps(other))


# -- a save the power cut between its file and its entry ------------------------------

def _all_the_way_back(mc, path, file="main.py"):
    out = [_live(path, file)]
    while mc.journal_undo(path, (file,)):
        out.append(_live(path, file))
    return out[::-1]


def test_a_log_torn_at_any_byte_of_its_last_two_entries_costs_those_alone(tmp_path):
    """The file holds the newest state and the log ends anywhere in the last two
    lines: undo goes from that state through every one whose line is whole, and
    the next saves' entries are kept too."""
    import shutil
    mc, path = _cart(tmp_path)
    states = ["state %d\n" % i for i in range(5)]
    for s in states:
        _save(path, {"main.py": s})
    log = Path(path) / "journal" / "journal.jsonl"
    whole = log.read_bytes()
    lines = whole.splitlines(True)
    first = _live(path) and _all_the_way_back(mc, path)[0]
    while mc.journal_redo(path):
        pass
    kept = str(tmp_path / "kept")
    shutil.copytree(path, kept)
    for n in range(len(whole) - len(lines[-1]) - len(lines[-2]), len(whole) + 1):
        shutil.rmtree(path)
        shutil.copytree(kept, path)
        log.write_bytes(whole[:n])
        had = sum(1 for k in range(1, len(lines) + 1)
                  if n >= len(b"".join(lines[:k])) - 1)     # a line without its newline is whole
        want = [first] + states[:had - 1]
        want += [] if want[-1] == states[-1] else states[-1:]
        mc.journal_follow(path, ("main.py",))
        for s in ("after 1\n", "after 2\n"):
            (Path(path) / "main.py").write_text(s)
            mc.journal_append(path, "main.py", s)
        assert _all_the_way_back(mc, path) == want + ["after 1\n", "after 2\n"], n


def test_an_undo_after_a_cut_save_goes_to_the_state_before_it(tmp_path):
    mc, path = _cart(tmp_path)
    for s in ("1", "2"):
        _save(path, {"main.py": s})
    (Path(path) / "main.py").write_text("3")        # its entry never came
    n = len(mc.journal_list(path))
    mc.journal_follow(path, ("map.moymap",))        # not asked for
    assert len(mc.journal_list(path)) == n
    mc.journal_follow(path)
    mc.journal_follow(path)
    assert len(mc.journal_list(path)) == n + 1
    assert mc.journal_undo(path) and _live(path) == "2"
    assert mc.journal_undo(path) and _live(path) == "1"
    assert mc.journal_redo(path) and mc.journal_redo(path) and _live(path) == "3"


def test_a_cut_redo_or_undo_keeps_every_state_ahead(tmp_path):
    """The file moved and the position did not: the position follows it."""
    mc, path = _cart(tmp_path)
    for s in ("1", "2", "3", "4"):
        _save(path, {"main.py": s})
    for _ in range(2):
        mc.journal_undo(path)
    for at in ("3", "1"):                           # a redo cut, then an undo cut twice over
        (Path(path) / "main.py").write_text(at)
        mc.journal_follow(path)
        seen = [at]
        while mc.journal_redo(path):
            seen.append(_live(path))
        assert seen == [str(k) for k in range(int(at), 5)]
        while _live(path) != at:
            mc.journal_undo(path)


def test_a_follow_leaves_alone_what_no_save_of_one_file_writes(tmp_path):
    """The manifest, a main.py its blocks make, and a cart with a save's mark:
    `journal_recover` puts that one right."""
    mc, path = _cart(tmp_path)
    p = Path(path)
    (p / "blocks.json").write_text("{}")
    _save(path, {"blocks.json": '{"a": 1}', "main.py": "made"})
    from runtime import moy_journal as j
    j.journal_base(path, ("manifest.json",))
    n = len(mc.journal_list(path))
    man = json.loads((p / "manifest.json").read_text())
    (p / "manifest.json").write_text(json.dumps(dict(man, title="Another")))
    (p / "main.py").write_text("made by the next firmware")
    mc.journal_follow(path)
    assert len(mc.journal_list(path)) == n
    _save(path, {"blocks.json": '{"a": 2}', "map.moymap": "m"}, done=False)
    n = len(mc.journal_list(path))
    (p / "blocks.json").write_text('{"a": 3}')
    mc.journal_follow(path)
    assert len(mc.journal_list(path)) == n


def test_a_recording_a_cut_left_in_the_journal_comes_back(tmp_path):
    """Its old bytes moved aside and the new ones never written, or written with
    no entry."""
    mc, path = _cart(tmp_path)
    one, two = bytes(range(256)) * 4, bytes(range(255, -1, -1)) * 4
    _save(path, {}, {"clip_00.pcm": one})
    live, kept = Path(path) / "clip_00.pcm", Path(path) / "journal"
    held = kept / mc.journal_list(path, "clip_00.pcm")[-1]["held"]
    held.parent.mkdir()
    live.rename(held)
    mc.journal_follow(path)
    assert live.read_bytes() == one and not held.exists()
    live.rename(held)
    live.write_bytes(two)
    mc.journal_follow(path)
    assert mc.journal_undo(path, ("clip_00.pcm",)) and live.read_bytes() == one
    assert mc.journal_redo(path, ("clip_00.pcm",)) and live.read_bytes() == two


def test_files_of_a_document_stand_at_one_step(tmp_path):
    """One undone and the other saved since: the newest step of the two held
    what was undone, which a save of the document leaves behind."""
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    for name, text in (("a.txt", "1"), ("a.txt", "2"), ("b.txt", "1")):
        _save(path, {name: text})
    both = ("a.txt", "b.txt")
    assert mc.journal_undo(path, ("a.txt",)) and _reads(path, *both) == ["1", "1"]
    assert mc.journal_can_redo(path, ("a.txt",))
    j.journal_base(path, ("a.txt",))
    assert mc.journal_can_redo(path, ("a.txt",))        # (one file stands at its own step)
    _save(path, {"b.txt": "2"})
    at = j.journal_base(path, ("a.txt",), walk=both)
    assert at == max(e.get("step", e["seq"]) for e in mc.journal_list(path))
    _save(path, {"a.txt": "3"})
    assert j.journal_go(path, both, at) and _reads(path, *both) == ["1", "2"]


def test_a_document_of_two_files_stands_at_the_newer_ones_step(tmp_path):
    """Whichever of them its first save writes; the other gets no entry by it."""
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    _save(path, {"a.txt": "1"})
    _save(path, {"b.txt": "2"})
    newest = j.journal_base(path, ("b.txt",))
    (Path(path) / "b.txt").write_text("other")
    n = len(mc.journal_list(path))
    assert 0 < j.journal_base(path, ("a.txt",)) < newest
    assert j.journal_base(path, ("a.txt",), walk=("a.txt", "b.txt")) == newest
    assert len(mc.journal_list(path)) == n


def test_a_save_cut_after_an_undo_opens_where_the_undo_left_it(tmp_path):
    """Not at the undone state, which the redo still has."""
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    for s in ("1", "2"):
        _save(path, {"a.txt": s, "b.txt": s})
    mc.journal_undo(path)
    j.journal_done(path)
    j.journal_base(path, ("a.txt", "b.txt"), mark=True, what=("3", "3"))
    (Path(path) / "a.txt").write_text("3")
    assert j.journal_recover(path)
    j.journal_done(path)
    assert _reads(path, "a.txt", "b.txt") == ["1", "1"]
    assert mc.journal_redo(path) and _reads(path, "a.txt", "b.txt") == ["2", "2"]
    # and with the first file's entry in, its number no older one's
    mc.journal_undo(path)
    j.journal_done(path)
    j.journal_base(path, ("a.txt", "b.txt"), mark=True, what=("3", "3"))
    (Path(path) / "a.txt").write_text("3")
    mc.journal_append(path, "a.txt", "3", files=("a.txt", "b.txt"))
    assert j.journal_recover(path)
    j.journal_done(path)
    assert _reads(path, "a.txt", "b.txt") == ["1", "1"]


@pytest.mark.parametrize("told", [True, False])
@pytest.mark.parametrize("by", ["a save", "the store's saver", "another program"])
def test_what_was_saved_since_is_never_taken_back(tmp_path, by, told):
    """A step of two files the store refused, its first written: the second
    lands by itself, or somebody writes one of them. The mark is no more, or
    says nothing of what is there now."""
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    (Path(path) / "a.txt").write_text("1")
    (Path(path) / "b.txt").write_text("1")
    (Path(path) / "c.txt").write_text("1")
    j.journal_base(path, ("a.txt", "b.txt"), mark=True, what=("2", "2") if told else None)
    (Path(path) / "a.txt").write_text("2")
    j.journal_append(path, "a.txt", "2")
    text = "2" if by != "another program" else "3"
    if by == "the store's saver":
        j.save_step(path, 1, [("b.txt", "2", True)], base=True)
        j._native.save_wait(path) if hasattr(j._native, "save_wait") else None
        assert [r[3] for r in j.save_steps()] == [0]
    else:
        if by == "a save":
            j.journal_base(path, ("b.txt",))
        (Path(path) / "b.txt").write_text(text)
        if by == "a save":
            j.journal_append(path, "b.txt", text)
    assert j.journal_recover(path) is None
    assert _reads(path, "a.txt", "b.txt") == ["2", text]
    assert not (Path(path) / "journal" / "open.json").exists()


def test_a_save_drops_no_mark_but_its_files(tmp_path):
    """Two steps refused, each with its first file written: one of them made
    again leaves the other's mark, by which a cut takes it back."""
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    for f in "abcd":
        (Path(path) / (f + ".txt")).write_text("1")
    for one, two in (("a.txt", "b.txt"), ("c.txt", "d.txt")):
        j.journal_base(path, (one, two), mark=True, what=("2", "2"))
        (Path(path) / one).write_text("2")
    j.journal_base(path, ("b.txt",))
    (Path(path) / "b.txt").write_text("2")
    j.journal_append(path, "b.txt", "2")
    assert sorted(j.journal_recover(path)["files"]) == ["c.txt", "d.txt"]
    j.journal_done(path)
    assert _reads(path, "a.txt", "b.txt", "c.txt", "d.txt") == ["2", "2", "1", "1"]


def test_an_edit_the_power_cut_after_an_undo_ends_every_files_redo(tmp_path):
    """Two steps undone, a file written and its entry not: redo brings nothing
    undone back over the edit."""
    from runtime import moy_journal as j
    mc, path = _cart(tmp_path)
    for f, t in (("a.txt", "1"), ("a.txt", "2"), ("b.txt", "1"), ("b.txt", "2"), ("a.txt", "3")):
        _save(path, {f: t}, walk=("a.txt", "b.txt"))
    assert mc.journal_undo(path) and mc.journal_undo(path)
    assert _reads(path, "a.txt", "b.txt") == ["2", "1"]
    (Path(path) / "a.txt").write_text("4")
    j.journal_follow(path)
    assert mc.journal_undo(path) and _reads(path, "a.txt", "b.txt") == ["2", "1"]
    while mc.journal_redo(path):
        pass
    assert _reads(path, "a.txt", "b.txt") == ["4", "1"]


def test_a_step_closed_after_its_saves_leaves_no_mark(tmp_path):
    """The saver is handed a step's files as they come and its end alone: a mark
    left there took every save made since back at the next opening."""
    from runtime import moy_journal
    mc, path = _cart(tmp_path)
    moy_journal.save_step(path, 1 << 21, (("main.py", "v1\n", True),), base=True)
    moy_journal.save_step(path, (1 << 21) + 1, (("main.py", "v2\n", True),), mark=True)
    assert (Path(path) / "journal" / "open.json").exists()
    moy_journal.save_step(path, (1 << 21) + 1, (), done=True)
    assert not (Path(path) / "journal" / "open.json").exists()
    moy_journal.save_step(path, (1 << 21) + 2, (("main.py", "v3\n", True),))
    moy_journal.save_steps()
    moy_journal.journal_recover(path)
    assert _live(path) == "v3\n"
