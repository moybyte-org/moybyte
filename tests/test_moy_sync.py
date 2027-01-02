"""The 3.4 sync push's two halves in isolation (runtime/carts/moy_sync.py).

The convergence harness (test_sync_convergence.py) proves two whole stores
agree; this file proves the PIECES are trustworthy on their own -- above all
`apply_ops`, which is the one function that takes paths from the NETWORK and
writes flash with them. Every refusal here is a line of defense the board
relies on, so each is pinned by name.
"""

import json
from tests import journal_files as jf
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from runtime import moy_sync, moy_sync_watch                    # noqa: E402
from runtime.moy_sync import (apply_ops, parse_batch,           # noqa: E402
                              PART_MAX, BATCH_BUDGET,
                              FILES_ROOT_ID)
from runtime.moy_sync_watch import StoreWatcher                 # noqa: E402


def _store(tmp_path, name="carts"):
    root = tmp_path / name
    (root / "hop.moy").mkdir(parents=True)
    (root / "hop.moy" / "main.py").write_text("def _draw():\n    cls(1)\n")
    (root / "hop.moy" / "manifest.json").write_text('{"title": "Hop"}')
    (root / "hop.moy" / "scenes").mkdir()
    (root / "hop.moy" / "scenes" / "a.moyscene").write_text("{}")
    return root


def _bump_mtime(path):
    """Make a rewrite LOOK changed to the stat fast path -- the sweep's
    same-second hot-set handles real same-second writes, but tests should not
    depend on wall-clock races."""
    st = os.stat(path)
    os.utime(path, (st.st_atime, st.st_mtime + 2))


def _drain_batches(w):
    """Every wire batch the watcher produces, acked ok -- the worker's pump."""
    out = []
    while True:
        body = w.take_json()
        if not body:
            return out
        out.append(json.loads(body))
        w.ack(True)


def test_no_batch_overshoots_the_transport_request_cap(tmp_path):
    """A whole-file op subtracts from the budget AFTER it is appended, so an
    unguarded take() could pack ~48KB into one batch -- which, JSON-escaped, can
    breach the receiver's 64KB request cap and wedge the client on a permanent
    400/requeue. Each batch's ENCODED body must stay under the cap, and every
    file must still arrive."""
    root = tmp_path / "carts"
    (root / "big.moy").mkdir(parents=True)
    w = StoreWatcher(str(root))              # baseline is the empty cart dir
    for i in range(6):
        # 15KB each: two fit a 32KB batch, a third would overshoot.
        (root / "big.moy" / ("f%d.txt" % i)).write_text("x" * 15000)
    w.sweep()
    batches = _drain_batches(w)
    assert len(batches) >= 3, "the files must span batches, or the test is moot"
    for doc in batches:
        body = json.dumps(doc)
        assert len(body) <= 65536, "a batch breached the 64KB transport cap: %d" % len(body)
    got = set()
    for doc in batches:
        for op in doc["ops"]:
            if op.get("t") is not None and op.get("part") is None:
                got.add(op["p"])
    assert got == {"big.moy/f%d.txt" % i for i in range(6)}, got


def test_a_delete_cart_is_not_re_emitted_across_a_multi_batch_file(tmp_path):
    """A dc emitted in a batch that then starts a big file must not ride again
    in the next batch -- a no-op if the cart stays gone, but a wrong re-delete
    if it was recreated between the two batches."""
    root = tmp_path / "carts"
    (root / "keep.moy").mkdir(parents=True)
    (root / "gone.moy").mkdir()
    (root / "gone.moy" / "main.py").write_text("z")
    w = StoreWatcher(str(root))              # baseline: keep.moy empty, gone.moy present
    # A big new file that spans batches AND a whole-cart delete, both pending
    # in the same sweep -- the batch that starts the file must not re-ship the dc.
    (root / "keep.moy" / "big.lua").write_text("y" * (BATCH_BUDGET + PART_MAX * 2))
    import shutil
    shutil.rmtree(root / "gone.moy")
    w.sweep()
    dc_ops = 0
    for doc in _drain_batches(w):
        for op in doc["ops"]:
            if op.get("dc"):
                assert op["p"] == "gone.moy", op
                dc_ops += 1
    assert dc_ops == 1, "the dc rode %d times, not once" % dc_ops


# ---------------------------------------------------------------------------
# Store-walk resilience -- a removable card can EIO under a socket-paced pull.
# ---------------------------------------------------------------------------


def test_a_transient_card_read_is_retried_not_dropped(tmp_path):
    """A removable store (the Guition's TF card) can EIO a read that lands
    seconds into a socket-paced pull; the walk must RETRY, because an aborted
    store stream truncates the browser's whole carts.json. A permanent
    non-OSError (a binary file) is NOT retried -- it is skipped as before."""
    import builtins
    import pytest

    calls = [0]

    def flaky():
        calls[0] += 1
        if calls[0] < moy_sync_watch._IO_RETRIES:
            raise OSError(5, "EIO")
        return "recovered"
    assert moy_sync_watch._retry_io(flaky, "DEFAULT") == "recovered"
    assert moy_sync_watch._retry_io(
        lambda: (_ for _ in ()).throw(OSError(5, "EIO")), "DEFAULT") == "DEFAULT"
    with pytest.raises(ValueError):          # only I/O is transient
        moy_sync_watch._retry_io(lambda: (_ for _ in ()).throw(ValueError()), "D")

    # _read_text retries a real flaky open and returns the bytes, not None.
    p = tmp_path / "hop.moy" / "boom.py"
    p.parent.mkdir(parents=True)
    p.write_text("def _draw():\n    cls(3)\n")
    state = {"n": 0}
    orig = builtins.open

    def eio_once(path, *a, **k):
        if str(path).endswith("boom.py") and state["n"] < 1:
            state["n"] += 1
            raise OSError(5, "EIO")
        return orig(path, *a, **k)
    builtins.open = eio_once
    try:
        assert moy_sync_watch._read_text(str(p)).endswith("cls(3)\n")
    finally:
        builtins.open = orig





# ---------------------------------------------------------------------------
# safe_segments -- the path trust boundary.
# ---------------------------------------------------------------------------


def _refused(tmp_path, path):
    root = tmp_path / "refusals"
    root.mkdir(exist_ok=True)
    applied, errors, _ = apply_ops(str(root), [{"p": path, "t": "x"}])
    return applied == 0 and errors == [(0, "bad path")]


def test_paths_from_the_network_are_shape_checked(tmp_path):
    root = _store(tmp_path)
    assert apply_ops(str(root), [{"p": "hop.moy/scenes/b.moyscene", "t": "{}"}])[0] == 1
    for bad in ("", "/abs/path", "a//b", "a/../b", "..", ".", "a/.", "a/",
                "a\\b/c", "a/b\0c", "a/b\nc", None, 3, "x" * 300,
                "a.moy/" + "é" * 255):
        assert _refused(tmp_path, bad), bad


def test_the_skip_set_is_refused_as_a_path_too(tmp_path):
    """A client asking to write journal/, a store backup or a .tmp is malformed by
    definition -- those never cross the wire in either direction, and .tmp is
    also the receiver's own chunk staging."""
    for bad in ("hop.moy/journal/journal.jsonl", "hop.moy/journal.jsonl",
                "hop.moy/.main.py.moybak", "hop.moy/main.py.tmp",
                "hop.moy/thumbs/wp.mct"):
        assert _refused(tmp_path, bad), bad


# ---------------------------------------------------------------------------
# apply_ops -- the receiving half.
# ---------------------------------------------------------------------------


def test_apply_writes_atomically_and_makes_parent_dirs(tmp_path):
    root = _store(tmp_path)
    applied, errors, shelf = apply_ops(str(root), [
        {"p": "hop.moy/main.py", "t": "def _draw():\n    cls(7)\n"},
        {"p": "new.moy/sub/deep.json", "t": "{}"},
    ])
    assert (applied, errors) == (2, [])
    assert (root / "hop.moy" / "main.py").read_text().endswith("cls(7)\n")
    assert (root / "new.moy" / "sub" / "deep.json").read_text() == "{}"
    assert shelf, "a NEW cart folder appeared -- the shelf must re-scan"


def test_a_bad_op_skips_and_never_aborts_the_batch(tmp_path):
    """The client clears an answered batch whatever `err` says, so an abort
    would let one poison op starve its neighbours forever."""
    root = _store(tmp_path)
    applied, errors, _ = apply_ops(str(root), [
        {"p": "../escape.py", "t": "evil"},
        {"p": "hop.moy/ok.py", "t": "fine"},
        {"p": "system.json", "t": "not yours"},     # top-level = system state
        {"p": "hop.moy/journal/j.jsonl", "t": "no"},
        "not even an op",
        {"p": "hop.moy/huge.py", "t": "x" * (PART_MAX * 2 + 1)},
    ])
    assert applied == 1
    assert [i for i, _ in errors] == [0, 2, 3, 4, 5]
    assert (root / "hop.moy" / "ok.py").read_text() == "fine"
    assert not (tmp_path / "escape.py").exists()
    assert not (root.parent / "escape.py").exists()


def test_shelf_dirty_names_exactly_what_the_launcher_shows(tmp_path):
    root = _store(tmp_path)
    _, _, shelf = apply_ops(str(root), [{"p": "hop.moy/main.py", "t": "x=1"}])
    assert not shelf, "a code edit changes nothing the shelf renders"
    _, _, shelf = apply_ops(str(root), [
        {"p": "hop.moy/manifest.json", "t": '{"title": "Hop!"}'}])
    assert shelf
    _, _, shelf = apply_ops(str(root), [{"p": "hop.moy", "dc": 1}])
    assert shelf


def test_cart_delete_takes_the_journal_and_thumbs_with_it(tmp_path):
    """dc removes what never crossed the wire too -- a deleted cart's history
    dies with it, same as the on-device picker's delete."""
    root = _store(tmp_path)
    (root / "hop.moy" / "journal").mkdir()
    (root / "hop.moy" / "journal" / "journal.jsonl").write_text("{}\n")
    applied, errors, _ = apply_ops(str(root), [{"p": "hop.moy", "dc": 1}])
    assert (applied, errors) == (1, [])
    assert not (root / "hop.moy").exists()
    # ...and dc is CART-shaped only: never a nested dir, never the root.
    _, errors, _ = apply_ops(str(root), [{"p": "a/b", "dc": 1}])
    assert errors


def test_chunked_files_assemble_and_publish_atomically(tmp_path):
    root = _store(tmp_path)
    big = "line\n" * 5000
    a, b = big[:9000], big[9000:]
    applied, errors, _ = apply_ops(str(root), [
        {"p": "hop.moy/big.lua", "t": a, "part": 0},
        {"p": "hop.moy/big.lua", "t": b, "part": 1},
    ])
    assert (applied, errors) == (2, [])
    assert not (root / "hop.moy" / "big.lua").exists(), \
        "nothing publishes until the pub op"
    applied, errors, _ = apply_ops(str(root), [
        {"p": "hop.moy/big.lua", "pub": 1}])
    assert (applied, errors) == (1, [])
    assert (root / "hop.moy" / "big.lua").read_text() == big
    assert not (root / "hop.moy" / "big.lua.tmp").exists()
    # A retry restarts at part 0: the first part TRUNCATES the staging tmp.
    apply_ops(str(root), [{"p": "hop.moy/big.lua", "t": "v2", "part": 0},
                          {"p": "hop.moy/big.lua", "pub": 1}])
    assert (root / "hop.moy" / "big.lua").read_text() == "v2"


def test_publish_without_staged_tmp_is_an_error_not_a_truncation(tmp_path):
    root = _store(tmp_path)
    applied, errors, _ = apply_ops(str(root), [{"p": "hop.moy/main.py",
                                                "t": "", "pub": 1}])
    assert applied == 0 and errors
    assert (root / "hop.moy" / "main.py").read_text().endswith("cls(1)\n")


def test_parse_batch_refuses_malformed_bodies():
    none = (None, None)
    assert parse_batch(b"not json") == none
    assert parse_batch(b"[1,2]") == none
    assert parse_batch(json.dumps({"v": 99, "ops": []})) == none
    assert parse_batch(json.dumps({"v": 1, "ops": {}})) == none
    ops, root = parse_batch(json.dumps({"v": 1, "pin": "77", "ops": []}))
    assert (ops, root) == ([], "carts"), "a field the envelope no longer has is read past"


# ---------------------------------------------------------------------------
# StoreWatcher -- the browser half.
# ---------------------------------------------------------------------------


def _drain(w):
    """Every pending op, acked ok -- what the worker's pump does over time."""
    out = []
    while True:
        ops = w.take()
        if not ops:
            return out
        out.extend(ops)
        w.ack(True)


def test_watcher_baseline_is_quiet_and_a_commit_is_noticed(tmp_path):
    root = _store(tmp_path)
    w = StoreWatcher(str(root))
    assert not w.sweep(), "the freshly pulled store has nothing to tell"
    p = root / "hop.moy" / "main.py"
    p.write_text("def _draw():\n    cls(9)\n")
    _bump_mtime(p)
    assert w.sweep()
    ops = _drain(w)
    assert ops == [{"p": "hop.moy/main.py", "t": "def _draw():\n    cls(9)\n"}]
    assert not w.sweep(), "shipped means settled"


def test_byte_identical_rewrite_ships_nothing(tmp_path):
    """The reload path rewrites every pulled file; the crc is what keeps that
    from re-shipping the whole store."""
    root = _store(tmp_path)
    w = StoreWatcher(str(root))
    p = root / "hop.moy" / "main.py"
    p.write_text(p.read_text())
    _bump_mtime(p)
    w.sweep()
    assert w.take() is None


def test_watcher_skips_what_never_crosses(tmp_path):
    root = _store(tmp_path)
    w = StoreWatcher(str(root))
    (root / "hop.moy" / "journal").mkdir()
    (root / "hop.moy" / "journal" / "journal.jsonl").write_text("{}\n")
    (root / "hop.moy" / ".main.py.moybak").write_text("old")
    (root / "loose.txt").write_text("top-level system state")
    w.sweep()
    assert w.take() is None


def test_a_site_mode_watcher_sweeps_the_journal_and_a_board_one_never_does(
        tmp_path):
    """THE JOURNAL LIVES WITH THE STORE OF RECORD (2026-08-25), and the whole
    of the site-mode half is this one argument.

    In mode 1 the browser's OPFS is where the cart durably lives, so its undo
    history has to ride the same sweep or die at the next reload. In board mode
    the board is of record and journals the pushes itself -- so the DEFAULT
    watcher must stay byte-identical, which is what the second half asserts.
    A regression either way is silent: a lost history, or a board handed
    somebody else's."""
    root = _store(tmp_path)
    (root / "hop.moy" / "journal").mkdir()
    (root / "hop.moy" / "journal" / "journal.jsonl").write_text('{"seq": 1}\n')
    (root / "hop.moy" / "journal" / "s").mkdir()
    (root / "hop.moy" / "journal" / "s" / "0001-main.py").write_text("x = 1\n")
    (root / "hop.moy" / ".main.py.moybak").write_text("crash-safety leftovers")
    (root / "hop.moy" / "thumbs").mkdir()
    (root / "hop.moy" / "thumbs" / "wp1x1.mct").write_text("cache")

    board = StoreWatcher(str(root))
    board.sweep()
    assert board.take() is None, "a board must never be sent a journal"

    site = StoreWatcher(str(root), skip=moy_sync.skip_keep_journal)
    assert not site.sweep(), "the baseline adopts the store as it stands"
    p = root / "hop.moy" / "journal" / "journal.jsonl"
    p.write_text('{"seq": 1}\n{"seq": 2}\n')
    _bump_mtime(p)
    site.sweep()
    paths = [op["p"] for op in _drain(site)]
    assert "hop.moy/journal/journal.jsonl" in paths
    # ...and only the journal was let through: the crash-safety artifacts and
    # the regenerable cache stay home in BOTH modes.
    assert not any(x.endswith(".moybak") or "/thumbs/" in x for x in paths), paths


def test_the_receiver_journals_a_push_and_only_when_asked(tmp_path):
    """The board half of the same doctrine: a browser commit lands in the
    cart's own journal, in the shape `Project.commit_*` writes, so the
    console's on-glass UNDO can walk back through it.

    `journal=False` is the default and stays the default -- a receiver that is
    a scratch directory should not grow a history nobody walks."""
    from runtime import moy_journal

    root = _store(tmp_path)
    cart = str(root / "hop.moy")

    apply_ops(str(root), [{"p": "hop.moy/main.py", "t": "cls(2)\n"}])
    assert not (root / "hop.moy" / "journal").exists(), "unasked-for history"

    apply_ops(str(root), [{"p": "hop.moy/main.py", "t": "cls(3)\n"}],
              journal=True)
    apply_ops(str(root), [{"p": "hop.moy/main.py", "t": "cls(4)\n"}],
              journal=True)
    entries = jf.entries(
        str(root / "hop.moy" / "journal" / "journal.jsonl"))
    # what the file held before the first push, then the two
    assert [e["file"] for e in entries] == ["main.py"] * 3, entries
    # The commit is REAL: an undo walks the live file back a step.
    assert moy_journal.journal_can_undo(cart, ("main.py",))
    assert moy_journal.journal_undo(cart, ("main.py",))["files"] == ["main.py"]
    assert (root / "hop.moy" / "main.py").read_text() == "cls(3)\n"


def test_a_chunked_publish_is_journaled_from_what_landed(tmp_path):
    """The parts never were all resident here at once, so the snapshot has to
    come from the published FILE. Getting this wrong journals one chunk."""
    from runtime import moy_journal

    root = _store(tmp_path)
    big = "y" * 40
    apply_ops(str(root), [
        {"p": "hop.moy/big.lua", "t": big[:20], "part": 0},
        {"p": "hop.moy/big.lua", "t": big[20:], "part": 1},
        {"p": "hop.moy/big.lua", "pub": 1}], journal=True)
    assert (root / "hop.moy" / "big.lua").read_text() == big
    entries = jf.entries(
        str(root / "hop.moy" / "journal" / "journal.jsonl"))
    assert len(entries) == 1 and entries[0]["file"] == "big.lua"
    assert jf.read_snap(
        str(root / "hop.moy" / "journal"), entries[0]) == big, \
        "the snapshot is one chunk, not the file"


@pytest.mark.parametrize("way", ["text", "bytes", "parts"])
def test_a_picture_sent_by_the_browser_is_one_step_to_undo(tmp_path, way):
    """A cart's picture crosses as bytes, whole or in parts, and is work like
    its code: one step each time it is sent, with the map sent beside it."""
    from base64 import b64encode
    from runtime import moy_journal
    root = _store(tmp_path)
    d = root / "hop.moy"
    was, now = ("\n".join(c * 128 for c in cs) for cs in ("0123", "4567"))
    (d / "sprites.moygfx").write_text(was)
    b = lambda t: b64encode(t.encode()).decode()
    ops = {"text": [{"t": now}], "bytes": [{"b": b(now)}],
           "parts": [{"b": b(now[i * 200:i * 200 + 200]), "part": i} for i in range(3)] + [{"pub": 1}]}[way]
    applied, errors, _ = apply_ops(str(root), [dict(op, p="hop.moy/sprites.moygfx") for op in ops]
                                   + [{"p": "hop.moy/map.moymap", "t": "2 1\n0102\n"}], journal=True)
    assert not errors and (d / "sprites.moygfx").read_text() == now
    log = jf.entries(str(d / "journal" / "journal.jsonl"))
    mine = [e for e in log if e["file"] == "sprites.moygfx"]
    assert [jf.read_snap(str(d / "journal"), e) for e in mine] == [was, now]
    assert log[-1]["file"] == "map.moymap" and log[-1]["step"] == mine[1]["seq"]
    assert moy_journal.journal_undo(str(d), ("sprites.moygfx",))
    assert (d / "sprites.moygfx").read_text() == was
    assert not moy_journal.journal_can_undo(str(d), ("sprites.moygfx",))


def test_a_recording_sent_by_the_browser_has_no_step(tmp_path):
    from base64 import b64encode
    root = _store(tmp_path)
    for data in (b"\x00\x01", b"\xff\xfe"):
        assert not apply_ops(str(root), [{"p": "hop.moy/rec.pcm", "b": b64encode(data).decode()}], journal=True)[1]
    assert not (root / "hop.moy" / "journal").exists()


def test_a_files_push_is_never_journaled(tmp_path):
    """The #108 layer's undo is `files/.history/` op sidecars -- a different
    mechanism with a different shape, and deliberately not grown here. A
    drawing pushed from a browser lands as a file and nothing else."""
    _store(tmp_path)
    files = _files_store(tmp_path)
    apply_ops(str(files), [{"p": "Pictures/sunset.moyimg", "t": "0,1,"}],
              root_id=moy_sync.FILES_ROOT_ID, journal=True)
    assert (files / "Pictures" / "sunset.moyimg").read_text() == "0,1,"
    assert not (files / "Pictures" / "journal").exists()
    assert not any(p.name == "journal.jsonl" for p in files.rglob("*"))


def test_a_journal_that_cannot_be_written_never_costs_the_write(tmp_path):
    """The file has already landed by the time the journal is touched, so a
    journal failure is a missing history entry and must never be a lost edit."""
    root = _store(tmp_path)
    (root / "hop.moy" / "journal").write_text("a file where the folder goes")
    applied, errors, _ = apply_ops(
        str(root), [{"p": "hop.moy/main.py", "t": "cls(5)\n"}], journal=True)
    assert (applied, errors) == (1, [])
    assert (root / "hop.moy" / "main.py").read_text() == "cls(5)\n"


def test_new_and_deleted_files_and_carts(tmp_path):
    root = _store(tmp_path)
    w = StoreWatcher(str(root))
    (root / "hop.moy" / "extra.py").write_text("x=1")
    (root / "hop.moy" / "scenes" / "a.moyscene").unlink()
    w.sweep()
    ops = _drain(w)
    assert {"p": "hop.moy/extra.py", "t": "x=1"} in ops
    assert {"p": "hop.moy/scenes/a.moyscene", "d": 1} in ops
    # Whole-cart delete arrives as ONE dc, not a file spray.
    import shutil
    shutil.rmtree(root / "hop.moy")
    w.sweep()
    ops = _drain(w)
    assert ops == [{"p": "hop.moy", "dc": 1}]


def test_a_failed_send_requeues_everything_it_carried(tmp_path):
    root = _store(tmp_path)
    w = StoreWatcher(str(root))
    p = root / "hop.moy" / "main.py"
    p.write_text("v2")
    _bump_mtime(p)
    w.sweep()
    first = w.take()
    assert first and w.take() is None, "one batch in flight at a time"
    w.ack(False)
    again = w.take()
    assert again == first, "the drop-and-reattach path: nothing is lost"
    w.ack(True)
    assert w.take() is None


def test_a_board_too_busy_for_a_batch_gets_smaller_ones_down_to_one_op(tmp_path):
    """A board with no block of its heap for a batch answers it busy: the
    batch requeues and the ones after it carry less, down to one op each,
    and everything still arrives whole."""
    root = _store(tmp_path)
    w = StoreWatcher(str(root))
    for i in range(6):
        (root / "hop.moy" / ("f%d.lua" % i)).write_text(chr(97 + i) * (PART_MAX - 100))
    big = "x" * (PART_MAX * 3 + 5)
    (root / "hop.moy" / "big.lua").write_text(big)
    w.sweep()
    first = w.take()
    assert sum(len(o.get("t", "")) for o in first) > PART_MAX
    sizes = []
    w.ack(False)
    while w.smaller():
        sizes.append(w.budget)
    assert sizes == [BATCH_BUDGET // 2, BATCH_BUDGET // 4, 1], sizes
    got, parts = {}, []
    while True:
        ops = w.take()
        if not ops:
            break
        assert len([o for o in ops if "t" in o]) <= 1, ops
        for o in ops:
            if o.get("part") is not None:
                parts.append(o["t"])
            elif "t" in o:
                got[o["p"]] = o["t"]
        w.ack(True)
    assert "".join(parts) == big
    assert got["hop.moy/f5.lua"] == "f" * (PART_MAX - 100)


def test_a_batch_given_up_ships_again_only_once_it_changes(tmp_path):
    """A batch a board stayed too busy for is dropped, a file it was mid-way
    through with it: nothing of it replays until it changes again."""
    root = _store(tmp_path)
    w = StoreWatcher(str(root))
    big = root / "hop.moy" / "big.lua"
    big.write_text("x" * (BATCH_BUDGET + PART_MAX * 2))
    w.sweep()
    assert w.take()
    assert w.drop() == 1                 # mid-way through the big one
    assert w.take() is None and w.drop() == 0
    big.write_text("y" * 10)
    _bump_mtime(big)
    w.sweep()
    assert w.take() == [{"p": "hop.moy/big.lua", "t": "y" * 10}]


def test_a_big_file_spans_batches_and_survives_a_mid_file_drop(tmp_path):
    root = _store(tmp_path)
    w = StoreWatcher(str(root))
    big = "x" * (BATCH_BUDGET + PART_MAX * 2)
    p = root / "hop.moy" / "big.lua"
    p.write_text(big)
    w.sweep()
    ops1 = w.take()
    assert ops1 and all(o.get("part") is not None for o in ops1)
    assert sum(len(o.get("t", "")) for o in ops1) <= BATCH_BUDGET
    w.ack(False)                       # the connection died mid-file
    # The retry starts over at part 0 -- and the reassembly is still whole.
    parts = []
    published = False
    while True:
        ops = w.take()
        if not ops:
            break
        for o in ops:
            if o.get("part") is not None:
                assert o["p"] == "hop.moy/big.lua" and o["part"] == len(parts)
                parts.append(o["t"])
            elif o.get("pub"):
                published = True
        w.ack(True)
    assert published and "".join(parts) == big


def test_take_json_carries_the_protocol(tmp_path):
    root = _store(tmp_path)
    w = StoreWatcher(str(root))
    p = root / "hop.moy" / "main.py"
    p.write_text("v2")
    _bump_mtime(p)
    w.sweep()
    doc = json.loads(w.take_json())
    assert doc["v"] == moy_sync.PROTOCOL_V and "pin" not in doc
    assert "root" not in doc, "a carts batch stays byte-shaped as v1 boards read it"
    ops, root = parse_batch(json.dumps(doc))
    assert ops == doc["ops"] and root == "carts"


# ---------------------------------------------------------------------------
# The #108 files root: the second store the same protocol carries. Everything
# below is a refusal or a routing rule, which is the whole of what makes a
# files batch safe -- it is the same apply reaching a different tree.
# ---------------------------------------------------------------------------


def _files_store(tmp_path, name="files"):
    """A files root shaped like a real one: two kinds, a folder-valued
    recording, and the two directories that must never travel."""
    root = tmp_path / name
    (root / "Pictures").mkdir(parents=True)
    (root / "Pictures" / "sunset.moyimg").write_text("0,1,")
    (root / "Recordings" / "take_1").mkdir(parents=True)
    (root / "Recordings" / "take_1" / "part0.json").write_text("[1]")
    (root / ".history" / "drawings").mkdir(parents=True)
    (root / ".history" / "drawings" / "sunset.jsonl").write_text('{"t": "kf"}\n')
    (root / ".Trash" / "drawings").mkdir(parents=True)
    (root / ".Trash" / "drawings" / "gone.moyimg").write_text("9,")
    return root


def _files_batch(*ops):
    doc = {"v": moy_sync.PROTOCOL_V_ROOTED, "root": FILES_ROOT_ID,
           "ops": list(ops)}
    return json.dumps(doc)


def test_a_files_batch_names_its_root_and_a_v1_board_refuses_it():
    """The back-compat mechanism, and it is a SAFETY property. A board flashed
    before files sync checks `v != 1` and answers "bad batch"; without the bump
    its apply would read `drawings/sunset.moyimg` as a cart-relative path and
    write it into the CARTS root, inventing a `drawings` cart on the shelf."""
    body = _files_batch({"p": "Pictures/sunset.moyimg", "t": "0,"})
    ops, root = parse_batch(body)
    assert root == FILES_ROOT_ID and len(ops) == 1

    def old_parse_batch(doc):                # the shipped v1 receiver, verbatim
        return doc.get("v") == moy_sync.PROTOCOL_V

    assert not old_parse_batch(json.loads(body)), "a v1 board must refuse this"
    assert old_parse_batch({"v": 1, "ops": []}), \
        "...while the carts batch it already speaks keeps working"


def test_a_files_batch_misrouted_to_carts_would_have_made_a_bogus_cart(tmp_path):
    """The concrete damage the version bump prevents, pinned so nobody
    'simplifies' the two versions back into one."""
    root = _store(tmp_path)
    applied, errors, shelf = apply_ops(
        str(root), [{"p": "Pictures/sunset.moyimg", "t": "0,"}], "carts")
    assert (applied, errors) == (1, []) and shelf
    assert (root / "Pictures" / "sunset.moyimg").exists(), \
        "a carts receiver has no way to know this was never a cart"


def test_a_v1_batch_may_not_smuggle_another_root():
    """The version is what a v1 receiver checks, so the two must never be able
    to disagree about the same bytes."""
    assert parse_batch(json.dumps(
        {"v": 1, "root": "files", "ops": []})) == (None, None)
    assert parse_batch(json.dumps(
        {"v": 2, "root": "wifi", "ops": []})) == (None, None)
    assert parse_batch(json.dumps({"v": 2, "ops": []})) == (None, None)


def test_files_paths_must_start_with_a_kind_the_store_knows(tmp_path):
    """An ALLOWLIST over moy_carts.FILE_KINDS, which is also the ONE rule that
    keeps .history/ and trash/ off the wire -- neither is a kind."""
    root = _files_store(tmp_path)
    applied, errors, _ = apply_ops(str(root), [
        {"p": ".history/drawings/sunset.jsonl", "t": "no"},
        {"p": ".Trash/drawings/gone.moyimg", "t": "no"},
        {"p": "wifi.json", "t": "no"},
        {"p": "carts/hop.moy/main.py", "t": "no"},
        {"p": "Pictures/ok.moyimg", "t": "1,"},
    ], FILES_ROOT_ID)
    assert applied == 1
    assert [i for i, _ in errors] == [0, 1, 2, 3]
    assert (root / "Pictures" / "ok.moyimg").read_text() == "1,"
    assert (root / ".history" / "drawings" / "sunset.jsonl").read_text() \
        == '{"t": "kf"}\n'


def test_dc_deletes_an_item_and_never_a_whole_kind(tmp_path):
    """A recording is folder-valued and must die as a unit; a kind dir must
    not, or one item leaving our copy would wipe the peer's whole drawings."""
    root = _files_store(tmp_path)
    _, errors, _ = apply_ops(str(root), [{"p": "Pictures", "dc": 1}],
                             FILES_ROOT_ID)
    assert errors and (root / "Pictures").is_dir()
    applied, errors, shelf = apply_ops(
        str(root), [{"p": "Recordings/take_1", "dc": 1}], FILES_ROOT_ID)
    assert (applied, errors) == (1, [])
    assert not (root / "Recordings" / "take_1").exists()
    assert (root / "Recordings").is_dir(), "the kind dir survives its item"
    assert not shelf, "the launcher renders no recordings"


def test_a_files_batch_never_dirties_the_shelf(tmp_path):
    root = _files_store(tmp_path)
    for ops in ([{"p": "Pictures/new.moyimg", "t": "0,"}],
                [{"p": "Pictures/sunset.moyimg", "d": 1}],
                [{"p": "Documents/story.md", "t": "hi"}]):
        _, errors, shelf = apply_ops(str(root), ops, FILES_ROOT_ID)
        assert not errors and not shelf


def test_the_files_root_is_created_on_demand(tmp_path):
    """The carts root always exists; the files root does not until the kid
    makes something -- and the first thing a peer sends may BE that."""
    root = tmp_path / "files"
    applied, errors, _ = apply_ops(
        str(root), [{"p": "Pictures/first.moyimg", "t": "0,"}], FILES_ROOT_ID)
    assert (applied, errors) == (1, [])
    assert (root / "Pictures" / "first.moyimg").read_text() == "0,"


def test_the_files_watcher_walks_kinds_and_nothing_else(tmp_path):
    root = _files_store(tmp_path)
    w = StoreWatcher(str(root), root_id=FILES_ROOT_ID)
    assert not w.sweep(), "the freshly pulled files root has nothing to tell"
    shipped = {rel for rel in w._snap}
    assert shipped == {"Pictures/sunset.moyimg", "Recordings/take_1/part0.json"}
    assert not any(r.startswith(".history/") or r.startswith(".Trash/")
                   for r in shipped)
    # A write inside either stays invisible, sweep after sweep.
    p = root / ".Trash" / "drawings" / "gone.moyimg"
    p.write_text("still here")
    _bump_mtime(p)
    assert not w.sweep()
    assert w.take() is None


def test_a_page_that_keeps_its_files_takes_what_no_batch_carries(tmp_path):
    """A ROM renamed or deleted in a page that keeps its own store: the wire
    never carries one, so its deletion is an op and its new bytes are named
    for the page to write (`keeps`, `take_kept`). Without it the store kept
    the old name, and the next start brought the ROM back under it."""
    root = _files_store(tmp_path)
    roms = root / "Roms"
    roms.mkdir()
    for name in ("a.gb", "b.gb"):
        (roms / name).write_bytes(b"\xff\xfe" + name.encode())
    w = StoreWatcher(str(root), root_id=FILES_ROOT_ID,
                     keeps=moy_sync.FILES_ROOT.watch_keeps(True))
    assert not w.sweep() and w.take_kept() == [], "what the store holds is no change"
    (roms / "a.gb").rename(roms / "c.gb")
    (roms / "b.gb").unlink()
    w.sweep()
    assert w.take_kept() == ["Roms/c.gb"] and w.take_kept() == []
    assert w.take() is None, "neither goes before what came with it is there"
    w.landed("Roms/c.gb", True)
    assert w.take() == [{"p": "Roms/a.gb", "d": 1}, {"p": "Roms/b.gb", "d": 1}]
    w.ack(True)
    # Written over with other bytes, then with a text the wire does carry.
    (roms / "c.gb").write_bytes(b"\xff\xfd, and more")
    w.sweep()
    assert w.take_kept() == ["Roms/c.gb"] and w.take() is None
    (roms / "c.gb").write_text("a note")
    _bump_mtime(roms / "c.gb")
    w.sweep()
    assert w.take_kept() == [] and w.take() == [{"p": "Roms/c.gb", "t": "a note"}]


def test_a_rename_the_browser_has_no_room_for_leaves_it_the_old_file(tmp_path):
    """A ROM under BIG renamed goes by its bytes under the new name, which a
    full storage refuses: the old one stays there, whatever it is renamed to
    after, until one name of it has landed."""
    root = _files_store(tmp_path)
    (root / "Roms").mkdir()
    (root / "Roms/a.gb").write_bytes(b"\xff\xfea")
    w = StoreWatcher(str(root), root_id=FILES_ROOT_ID, keeps=True)

    def rename(a, b):
        (root / "Roms" / a).rename(root / "Roms" / b)
        w.sweep()
        return w.take_kept()

    assert rename("a.gb", "b.gb") == ["Roms/b.gb"]
    assert rename("b.gb", "c.gb") == ["Roms/c.gb"]
    w.landed("Roms/b.gb", True)             # written late, under the name between
    w.sweep()
    assert w.take() is None
    w.landed("Roms/c.gb", False)
    w.sweep()
    # What stood under the name between goes; the first name's file does not.
    assert w.take() in (None, [{"p": "Roms/b.gb", "d": 1}])
    w.ack(True)
    assert rename("c.gb", "d.gb") == ["Roms/d.gb"]
    w.landed("Roms/d.gb", True)
    assert "Roms/a.gb" not in [op["p"] for op in w.take() or ()]


def test_a_big_file_is_named_and_never_read(tmp_path):
    """From BIG on a file stays in the browser's storage, a text the wire could
    carry included: the sweep names it by its size and date alone, and its
    rename and deletion are the page's to follow (worker.js, THE BIG FILES)."""
    root = _files_store(tmp_path)
    docs = root / "Documents"
    docs.mkdir()
    (docs / "long.md").write_text("x" * moy_sync.BIG)
    read = []

    def reads(path):
        read.append(os.path.basename(path))
        return moy_sync_watch._read_payload(path)

    w = StoreWatcher(str(root), root_id=FILES_ROOT_ID, keeps=True, read=reads)
    (docs / "story.md").write_text("y" * moy_sync.BIG)
    (docs / "note.md").write_text("y" * (moy_sync.BIG - 1))
    w.sweep()
    assert w.take_kept() == ["Documents/story.md"]
    assert {op["p"] for op in w.take()} == {"Documents/note.md"}
    w.ack(True)
    (docs / "story.md").rename(docs / "tale.md")
    (docs / "long.md").unlink()
    w.sweep()
    assert w.take_kept() == ["Documents/tale.md"]
    assert not any(op.get("d") for op in w.take() or ())
    # One the page has not said it wrote may be there all the same.
    w.ack(True)
    w.landed("Documents/tale.md", True)
    assert w.take() == [{"p": "Documents/story.md", "d": 1}]
    assert not {"long.md", "story.md", "tale.md"} & set(read)


def test_a_big_text_still_crosses_to_a_board(tmp_path):
    """A page a board serves keeps nothing itself: the board gets a long
    document as it always did, in parts."""
    src, dst = _files_store(tmp_path), tmp_path / "board"
    w = StoreWatcher(str(src), root_id=FILES_ROOT_ID,
                     keeps=moy_sync.FILES_ROOT.watch_keeps(False))
    text = "a line\n" * (moy_sync.BIG // 4)
    (src / "Documents").mkdir()
    (src / "Documents" / "long.md").write_text(text)
    w.sweep()
    while True:
        ops = w.take()
        if not ops:
            break
        _, errors, _ = apply_ops(str(dst), ops, FILES_ROOT_ID)
        assert not errors
        w.ack(True)
    assert w.take_kept() == []
    assert (dst / "Documents" / "long.md").read_text() == text


class _Page:
    """A page's copy of a board's files, and the board: what the board sends
    is what tests/test_moy_webhost.py's pull says, by hand."""

    def __init__(self, tmp_path, files, theirs=()):
        self.here, self.board = _files_store(tmp_path, "here"), tmp_path / "board"
        for rel, data in dict(files, **dict(theirs)).items():
            for root in (self.board,) if rel in dict(theirs) else (self.here, self.board):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_bytes(data)
        self.w = StoreWatcher(str(self.here), root_id=FILES_ROOT_ID, theirs=dict(theirs))
        self.order = []

    def push(self, refuse=(), sweeps=3, batches=99):
        for _ in range(sweeps):
            self.w.sweep()
            while batches:
                ops = self.w.take()
                if not ops:
                    break
                batches -= 1
                out = [i for i, op in enumerate(ops) if op["p"] in refuse]
                self.order += [(op["p"], "d" if "d" in op or "dc" in op else "w") for op in ops]
                n, errors, _ = apply_ops(str(self.board), [op for i, op in enumerate(ops)
                                                          if i not in out], FILES_ROOT_ID)
                assert not errors
                self.w.ack(True, json.dumps({"ok": n, "err": [[i, "no"] for i in out]}))

    def on_board(self):
        return {p.relative_to(self.board).as_posix(): p.read_bytes()
                for p in self.board.rglob("*") if p.is_file() and ".moybak" not in p.name}


ROM = bytes(range(256)) * 400


def test_a_rename_reaches_the_board_new_name_first(tmp_path):
    """The old name goes once the whole of the new one is there, so a tab closed
    between two batches leaves the board the file, never neither."""
    p = _Page(tmp_path, {"Roms/z.bin": ROM, "Documents/a.md": b"a"})
    (p.here / "Roms/z.bin").rename(p.here / "Roms/b.bin")
    p.push(batches=1)
    assert p.on_board()["Roms/z.bin"] == ROM
    p.push()
    assert p.on_board() == {"Roms/b.bin": ROM, "Documents/a.md": b"a"}
    assert p.order[-1] == ("Roms/z.bin", "d")
    (p.here / "Documents/a.md").unlink()
    p.push()
    assert set(p.on_board()) == {"Roms/b.bin"}


def test_a_rename_the_board_refuses_leaves_it_the_old_file(tmp_path):
    p = _Page(tmp_path, {"Roms/z.bin": ROM, "Recordings/one/part0.pcm": ROM,
                         "Recordings/one/take.json": b"{}"})
    (p.here / "Roms/z.bin").rename(p.here / "Roms/b.bin")
    p.push(refuse=("Roms/b.bin",))
    assert p.on_board()["Roms/z.bin"] == ROM
    (p.here / "Recordings/one").rename(p.here / "Recordings/two")
    p.push(refuse=("Recordings/two/part0.pcm",))
    assert p.on_board()["Recordings/one/part0.pcm"] == ROM
    # An answer that names fewer errors than it counts refused may be any op.
    p.w.sweep()
    assert list(moy_sync_watch.refused('{"ok": 1, "err": [[0, "no"]]}', 3)) == [0, 1, 2]
    assert list(moy_sync_watch.refused("", 2)) == [0, 1]


def test_a_rename_to_a_name_no_batch_carries_leaves_the_board_its_file(tmp_path):
    """Files' rename of a `.bin` ROM drops the suffix, which is what lets its
    bytes cross: the board lost the file and got nothing."""
    p = _Page(tmp_path, {"Roms/z.bin": ROM, "Documents/a.md": b"a"})
    (p.here / "Roms/z.bin").rename(p.here / "Roms/mine")
    p.push()
    (p.here / "Roms/mine").rename(p.here / "Roms/again")
    p.push()
    assert p.on_board()["Roms/z.bin"] == ROM
    # Nothing else is written there, and its own bytes under it are no news.
    (p.here / "Roms/z.bin").write_bytes(b"other")
    p.push()
    assert p.w.take_blocked() == ["Roms/z.bin"] and p.on_board()["Roms/z.bin"] == ROM
    (p.here / "Roms/z.bin").unlink()
    p.push()
    (p.here / "Roms/again").rename(p.here / "Roms/z.bin")
    p.push()
    assert p.w.take_blocked() == []
    assert p.on_board() == {"Roms/z.bin": ROM, "Documents/a.md": b"a"}
    (p.here / "Roms/z.bin").rename(p.here / "Roms/y.bin")
    p.push()
    assert p.on_board() == {"Roms/y.bin": ROM, "Documents/a.md": b"a"}


def test_what_the_board_did_not_send_whole_is_never_written_nor_deleted(tmp_path):
    cut = b"text " * 1000 + b"\xff"
    p = _Page(tmp_path, {"Documents/a.md": b"a", "Recordings/one/take.json": b"{}"},
              theirs={"Roms/cut.gb": cut, "Documents/latin.txt": cut,
                      "Recordings/one/part0.pcm": ROM})
    (p.here / "Roms").mkdir()
    (p.here / "Roms/cut.gb").write_text("text")
    p.push()
    assert p.w.take_blocked() == ["Roms/cut.gb"]
    (p.here / "Roms/cut.gb").rename(p.here / "Roms/new.gb")
    p.push()
    (p.here / "Roms/new.gb").unlink()
    (p.here / "Documents/a.md").rename(p.here / "Documents/latin.txt")
    p.push()
    (p.here / "Recordings/one").rename(p.here / "Recordings/two")
    p.push()
    got = p.on_board()
    for rel, data in (("Roms/cut.gb", cut), ("Documents/latin.txt", cut),
                      ("Recordings/one/part0.pcm", ROM), ("Documents/a.md", b"a"),
                      ("Recordings/two/take.json", b"{}")):
        assert got[rel] == data, rel
    # The board's next pull has it whole: it is this page's to edit again.
    p.w.pulled(["Documents/latin.txt"])
    (p.here / "Roms/cut.gb").write_text("mine")
    p.push()
    assert p.on_board()["Roms/cut.gb"] == b"mine"


def test_which_files_stay_in_the_browsers_storage():
    """A person's, from BIG on, the Trash's included (moy_ufiles.h's folder,
    which the store reads back at the next start)."""
    big = moy_sync.BIG
    for rel in ("Roms/psx/disc.bin", ".Trash/roms/disc.bin"):
        assert moy_sync.local_big(FILES_ROOT_ID, rel, big)
        assert not moy_sync.local_big(FILES_ROOT_ID, rel, big - 1)
        assert moy_sync.local_folder(FILES_ROOT_ID, rel.rpartition("/")[0])
    for rel in ("disc.bin", "Roms/../x"):
        assert not moy_sync.local_big(FILES_ROOT_ID, rel, big)
    assert not moy_sync.local_big("carts", "x.moy/data.bin", big)


def test_a_watcher_over_a_boards_files_never_names_one_it_cannot_carry(tmp_path):
    """A page a board serves has no road for such a file: neither its bytes
    nor its deletion leave the page."""
    root = _files_store(tmp_path)
    p = root / "Roms" / "a.gb"
    p.parent.mkdir()
    p.write_bytes(b"\xff\xfe")
    assert not moy_sync.FILES_ROOT.watch_keeps(False)
    assert not moy_sync.CARTS_ROOT.watch_keeps(True)
    w = StoreWatcher(str(root), root_id=FILES_ROOT_ID)
    p.rename(p.with_name("b.gb"))
    w.sweep()
    assert w.take_kept() == [] and w.take() is None


def test_the_files_watcher_stamps_the_rooted_protocol(tmp_path):
    root = _files_store(tmp_path)
    w = StoreWatcher(str(root), root_id=FILES_ROOT_ID)
    p = root / "Pictures" / "sunset.moyimg"
    p.write_text("2,")
    _bump_mtime(p)
    w.sweep()
    doc = json.loads(w.take_json())
    assert doc["v"] == moy_sync.PROTOCOL_V_ROOTED
    assert doc["root"] == FILES_ROOT_ID
    ops, root_id = parse_batch(json.dumps(doc))
    assert root_id == FILES_ROOT_ID
    assert ops == [{"p": "Pictures/sunset.moyimg", "t": "2,"}]


def test_a_markdown_document_crosses_the_wire_both_ways(tmp_path):
    """Documents are plain `.md` (2026-09-07). The wire has no extension table
    -- `_skip` refuses the store's backups and `.tmp` and the kind allowlist does the rest -- so
    the file the board holds is the file the browser gets, byte for byte."""
    root = _files_store(tmp_path)
    applied, errors, shelf = apply_ops(
        str(root), [{"p": "Documents/story.md", "t": "# Chapter one\n\nIt began."}],
        FILES_ROOT_ID)
    assert (applied, errors, shelf) == (1, [], False)
    p = root / "Documents" / "story.md"
    assert p.read_text() == "# Chapter one\n\nIt began."
    w = StoreWatcher(str(root), root_id=FILES_ROOT_ID)
    w.sweep()                                  # the first sweep is the baseline
    p.write_text("# Chapter two")
    _bump_mtime(p)
    assert w.sweep()
    ops, root_id = parse_batch(w.take_json())
    assert root_id == FILES_ROOT_ID
    assert ops == [{"p": "Documents/story.md", "t": "# Chapter two"}]


def test_a_missing_files_root_is_an_empty_watcher_not_a_crash(tmp_path):
    """web_boot only builds this watcher when the pull made the directory, but
    a root can also vanish under a running sweep."""
    root = tmp_path / "nothing"
    w = StoreWatcher(str(root), root_id=FILES_ROOT_ID)
    assert not w.sweep() and w.take() is None


# ---------------------------------------------------------------------------
# The browser's TWO-ROOT pump (firmware/web_runner/web_boot.py). One batch is
# in flight at a time across BOTH roots, so which watcher took the batch the
# worker is answering is a fact somebody has to remember -- and the files
# watcher existing at all is a capability the pull decided.
# ---------------------------------------------------------------------------


def _web_boot():
    """web_boot imported for its sync verbs only -- no VM, no canvas."""
    import pytest
    for p in ("firmware/web_runner", "device", "runtime"):
        d = str(ROOT / p)
        if d not in sys.path:
            sys.path.insert(0, d)
    try:
        from web_host import import_web_boot
        web_boot = import_web_boot()
    except Exception as exc:  # noqa: BLE001 -- a wasm-only dep would skip, not fail
        pytest.skip("web_boot not importable on the host: %s" % exc)
    return web_boot


def _wired(tmp_path, files=True):
    """web_boot's `_S` wired the way boot() wires it: ONE watcher per registered
    sync root whose store is present -- carts always, a sibling root (files) only
    when the pull left its directory behind. Built through the same
    `_build_watchers` boot() calls, so the test can't drift from the wiring."""
    wb = _web_boot()
    carts = tmp_path / "carts"
    (carts / "hop.moy").mkdir(parents=True)
    (carts / "hop.moy" / "main.py").write_text("x = 1\n")
    if files:
        _files_store(tmp_path)
    wb._S["store_mode"] = None
    wb._S["watchers"] = wb._build_watchers(str(carts), False)
    wb._S.pop("sync_took", None)
    return wb, carts


def test_no_files_root_means_no_files_watcher(tmp_path):
    """The capability probe, and the reason one 404 cannot disable the carts
    push: worker.js creates the files root only when GET /files.json answered,
    so a board that predates files sync leaves nothing here to watch."""
    wb, _carts = _wired(tmp_path, files=False)
    watchers = wb._S["watchers"]
    assert moy_sync.CARTS_ROOT_ID in watchers
    assert moy_sync.FILES_ROOT_ID not in watchers
    assert wb.sync_poll_json() == "", "a quiet store says nothing either way"


def test_the_pump_drains_carts_first_then_files(tmp_path):
    """A cart edit is what the kid is looking at on the glass; a drawing
    landing a second later costs nobody anything."""
    wb, carts = _wired(tmp_path)
    p = carts / "hop.moy" / "main.py"
    p.write_text("x = 2\n")
    _bump_mtime(p)
    d = tmp_path / "files" / "Pictures" / "sunset.moyimg"
    d.write_text("9,")
    _bump_mtime(d)
    first = json.loads(wb.sync_poll_json())
    assert first["v"] == moy_sync.PROTOCOL_V and "root" not in first
    assert wb.sync_poll_json() == "", "one batch in flight across BOTH roots"
    wb.sync_ack(True)
    second = json.loads(wb.sync_poll_json())
    assert second["root"] == FILES_ROOT_ID
    assert second["ops"] == [{"p": "Pictures/sunset.moyimg", "t": "9,"}]
    wb.sync_ack(True)
    assert wb.sync_poll_json() == ""


def test_a_save_is_saved_once_the_console_has_it(tmp_path):
    """The page's word for a save (open_guard.saved_word): "saving" until
    the console answered for all there was to send, and never "saved" for one
    it refused; a console's own store owes nobody an answer."""
    wb, _carts = _wired(tmp_path)
    og = wb.open_guard
    was = og._owed[0]
    d = tmp_path / "files" / "Pictures" / "sunset.moyimg"

    def save(text):
        d.write_text(text)
        _bump_mtime(d)
        og.wrote()

    try:
        og.page_store(False)
        og.wrote()
        assert (og.saved_word(), og.owes()) == ("saved", False)
        og.page_store()
        save("9,")
        assert og.saved_word() == "saving"
        assert wb.sync_poll_json() and wb.sync_poll_json() == ""
        assert og.owes(), "the batch is on its way"
        wb.sync_ack(False)
        assert wb.sync_poll_json() and og.owes(), "it goes again"
        wb.sync_ack(True, '{"ok": 1, "err": []}')
        assert og.owes(), "there may be more to send"
        assert wb.sync_poll_json() == "" and og.saved_word() == "saved"
        save("8,8")
        wb.sync_poll_json()
        wb.sync_ack(True, '{"ok": 0, "err": [[0, "open on the board"]]}')
        assert og.saved_word() == og.NOT_KEPT and not og.owes()
        assert wb.sync_poll_json() == "" and og.saved_word() == og.NOT_KEPT
        save("7,")
        assert og.saved_word() == "saving"
        wb.sync_off()                        # the console refused this page
        assert og.saved_word() == og.NOT_KEPT
    finally:
        og._owed[0] = was


def test_the_ack_goes_back_to_the_watcher_that_took(tmp_path):
    """Acking the wrong root would strand its batch in flight forever and
    requeue nothing -- the edit would be silently dropped."""
    wb, _carts = _wired(tmp_path)
    d = tmp_path / "files" / "Pictures" / "sunset.moyimg"
    d.write_text("9,")
    _bump_mtime(d)
    batch = json.loads(wb.sync_poll_json())
    assert batch["root"] == FILES_ROOT_ID
    wb.sync_ack(False)                       # the POST never got an answer
    again = json.loads(wb.sync_poll_json())
    assert again["ops"] == batch["ops"], "the files edit requeued, not vanished"
    wb.sync_ack(True)
    assert wb.sync_poll_json() == ""


def test_sync_off_stops_both_roots(tmp_path):
    """This is the "there is no push half HERE" answer (a static host), which
    is a different thing from a board that has /sync and no files layer."""
    wb, _carts = _wired(tmp_path)
    wb.sync_off()
    assert wb._S["watchers"] == {}
    assert wb.sync_poll_json() == ""


# ---------------------------------------------------------------------------
# The console's own documents (moy_sync.SYSTEM_ROOT): a site-mode browser keeps
# system/settings, the badges and the edited icons in its OPFS. The JS half (the
# OPFS apply and its crash-safety) is firmware/web_runner/store_test.mjs; the
# reload itself is tests/test_web_system_persist.py. Their board half -- the
# per-key merge, the pull, the parked batch -- is tests/test_system_sync.py.
# ---------------------------------------------------------------------------


def _console_dir(tmp_path):
    """The directory a console keeps beside its carts: the carts and files
    folders, the console's own documents, and the siblings that stay home."""
    top = tmp_path / "moy"
    (top / "carts" / "hop.moy").mkdir(parents=True)
    (top / "carts" / "hop.moy" / "main.py").write_text("x = 1\n")
    (top / "files" / "Pictures").mkdir(parents=True)
    (top / "system").mkdir()
    (top / "system" / "settings").write_text('show_fps = false\ntheme = "dusk"\n')
    (top / "system.json").write_text('{"theme": "dusk"}')
    (top / "achievements.json").write_text('{"v": 2, "found": {}}')
    (top / "shared.moygfx").write_bytes(bytes(range(40)))
    (top / "wifi.json").write_text('[{"ssid": "Home", "pw": "secret"}]')
    (top / "installed.json").write_text("{}")
    (top / "system" / ".settings.moybak").write_text("x")
    (top / "system" / "sources").write_text("https://x/index.json\n")
    return top


def _system_watcher(top):
    r = moy_sync.SYSTEM_ROOT
    return StoreWatcher(r.path(str(top / "carts")), root_id=r.id, top=r.top)


def test_the_system_root_is_the_carts_folders_parent():
    assert moy_sync.SYSTEM_ROOT.path("/moy/carts") == "/moy"
    assert moy_sync.SYSTEM_ROOT.path("/sd/moybyte/carts") == "/sd/moybyte"
    assert moy_sync.SYSTEM_ROOT.endpoint == moy_sync.SYSTEM_PULL
    assert moy_sync.SYSTEM_ROOT.wire_top == ("system/settings",)


def test_the_system_files_are_the_stores_own_names():
    """The list names moy_carts' sibling stores, so a renamed store cannot
    leave the browser keeping a file nothing writes."""
    from runtime import moy_carts, moy_seed
    assert moy_sync.SYSTEM_FILES == (moy_carts.SETTINGS_NAME, moy_carts.SHARED_SHEET_NAME,
                                     moy_seed.STORE_VER_NAME)
    assert moy_carts.WIFI_STORE_NAME not in moy_sync.SYSTEM_FILES


def test_the_system_watcher_carries_its_named_files_and_nothing_else(tmp_path):
    top = _console_dir(tmp_path)
    w = _system_watcher(top)
    assert set(w._snap) == {"system/settings", "shared.moygfx"}
    assert not w.sweep(), "the store as seeded has nothing to tell"
    for name in ("wifi.json", "installed.json", "system.json", "system/.settings.moybak",
                 "system/sources", "achievements.json"):
        p = top / name
        p.write_text('{"changed": true}')
        _bump_mtime(p)
    c = top / "carts" / "hop.moy" / "main.py"
    c.write_text("x = 2\n")
    _bump_mtime(c)
    assert not w.sweep(), "a cart or a secret is not the console's own document"
    p = top / "system" / "settings"
    p.write_text('show_fps = false\ntheme = "night"\n')
    _bump_mtime(p)
    assert w.sweep()
    doc = json.loads(w.take_json())
    assert doc["v"] == moy_sync.PROTOCOL_V_ROOTED and doc["root"] == "system"
    assert doc["ops"] == [{"p": "system/settings",
                           "t": 'show_fps = false\ntheme = "night"\n'}]


def test_the_shared_sheet_crosses_as_its_bytes(tmp_path):
    top = _console_dir(tmp_path)
    w = _system_watcher(top)
    p = top / "shared.moygfx"
    p.write_bytes(bytes(range(50)))
    _bump_mtime(p)
    w.sweep()
    import base64
    assert w.take() == [{"p": "shared.moygfx",
                         "b": base64.b64encode(bytes(range(50))).decode()}]


def test_a_vanished_system_file_is_a_plain_delete_never_a_folder_one(tmp_path):
    """Each file is its own unit: `dc system/settings` would ask a store to remove
    a folder by that name."""
    top = _console_dir(tmp_path)
    w = _system_watcher(top)
    (top / "shared.moygfx").unlink()
    assert w.sweep()
    assert w.take() == [{"p": "shared.moygfx", "d": 1}]


def test_the_c_apply_refuses_every_op_of_a_system_batch(tmp_path):
    """A system batch parses as its own root and is never read as a carts
    batch with `system/settings` for a cart path: the C apply has no store for it,
    so nothing lands even where a caller hands it one (the VM merges it)."""
    body = json.dumps({"v": moy_sync.PROTOCOL_V_ROOTED, "root": "system",
                       "ops": [{"p": "system/settings", "t": ""}]})
    ops, root_id = parse_batch(body)
    assert root_id == "system" and ops == [{"p": "system/settings", "t": ""}]
    root = _store(tmp_path)
    applied, errors, _shelf = apply_ops(str(root), ops, root_id)
    assert applied == 0 and errors == [(0, "no such store")]
    assert not (root / "system").exists()
    assert not (tmp_path / "system").exists()


def test_a_board_page_watches_its_documents_only_when_the_board_served_them(
        tmp_path):
    """The system root's directory is there whatever the host serves, so the
    capability is the worker's word: a board that answered /console.json gets
    a watcher over the two documents it takes, one that did not (firmware
    before the root, which refuses the batch) gets none, and a page that never
    said gets none either."""
    wb = _web_boot()
    top = _console_dir(tmp_path)
    carts = str(top / "carts")
    assert "system" not in wb._build_watchers(carts, False)
    assert "system" not in wb._build_watchers(carts, False, ("carts", "files"))
    board = wb._build_watchers(carts, False, ("carts", "files", "system"))
    assert set(board) == {"carts", "files", "system"}
    assert board["system"].top == moy_sync.SYSTEM_WIRE_FILES
    site = wb._build_watchers(carts, True)
    assert set(site) == {"carts", "files", "system"}
    assert site["system"].top == moy_sync.SYSTEM_FILES


def test_a_site_mode_pump_drains_the_system_root_last(tmp_path):
    wb = _web_boot()
    top = _console_dir(tmp_path)
    wb._S["store_mode"] = "site"
    wb._S["watchers"] = wb._build_watchers(str(top / "carts"), True)
    wb._S.pop("sync_took", None)
    for p, text in ((top / "system" / "settings", 'theme = "night"\n'),
                    (top / "carts" / "hop.moy" / "main.py", "x = 3\n")):
        p.write_text(text)
        _bump_mtime(p)
    first = json.loads(wb.sync_poll_json())
    assert "root" not in first, "a cart edit goes first"
    wb.sync_ack(True)
    second = json.loads(wb.sync_poll_json())
    assert second["root"] == "system"
    assert second["ops"] == [{"p": "system/settings", "t": 'theme = "night"\n'}]
    wb.sync_ack(True)
    assert wb.sync_poll_json() == ""
    wb._S["store_mode"] = None


def test_same_second_second_write_is_caught_by_the_hot_set(tmp_path):
    """size+mtime alone cannot see a same-second same-size rewrite on a
    second-granularity VFS; files at the sweep's newest second re-read."""
    root = _store(tmp_path)
    w = StoreWatcher(str(root))
    p = root / "hop.moy" / "main.py"
    st = os.stat(p)
    p.write_text("def _draw():\n    cls(2)\n")          # same length as cls(1)
    os.utime(p, (st.st_atime, st.st_mtime))             # freeze size AND mtime
    w._hot = tuple(w._snap)             # what a real sweep marks after a write
    w.sweep()
    ops = _drain(w)
    assert {"p": "hop.moy/main.py", "t": "def _draw():\n    cls(2)\n"} in ops


def test_the_hot_set_cools_once_the_newest_second_is_past(tmp_path, monkeypatch):
    """A store nothing writes to stops re-reading its newest files: HOT_MS
    after their second was first seen, a sweep reads no file at all (a
    browser seeds every file in one second, and re-read them all each sweep
    while nothing wrote a newer one). A write after that still shows."""
    root = _store(tmp_path)
    reads = []

    def read(path):
        reads.append(path)
        return moy_sync_watch._read_payload(path)
    clock = [1000]
    monkeypatch.setattr(moy_sync_watch, "_ticks_ms", lambda: clock[0])
    w = StoreWatcher(str(root), read=read)
    w.sweep()
    assert w._hot, "the newest second is hot when first seen"
    clock[0] += moy_sync_watch.HOT_MS
    del reads[:]
    w.sweep()
    w.sweep()
    assert w._hot == () and reads == [], reads
    p = root / "hop.moy" / "main.py"
    p.write_text("def _draw():\n    cls(3)\n")
    _bump_mtime(p)
    w.sweep()
    assert {"p": "hop.moy/main.py", "t": "def _draw():\n    cls(3)\n"} in _drain(w)


# -- a cart's cover crosses as bytes (SPEC.md 3.6) ------------------------------

def _push_all(src, dst, journal=False):
    """Sweep `src`, apply every batch into `dst`; returns (ops, shelf_dirty)."""
    w = StoreWatcher(str(src))
    w._snap = {}                       # a fresh browser: everything is new
    w.sweep()
    sent = []
    dirty = False
    while True:
        body = w.take_json()
        if not body:
            return sent, dirty
        ops, rid = parse_batch(body)
        applied, errors, shelf = apply_ops(str(dst), ops, rid, journal=journal)
        assert not errors, errors
        dirty = dirty or shelf
        sent.extend(ops)
        w.ack(True)


def test_a_cover_crosses_the_wire_as_its_bytes(tmp_path):
    from ws_helpers import cover_bytes
    root = _store(tmp_path)
    data = cover_bytes(7, stripes=3)
    (root / "hop.moy" / "cover.png").write_bytes(data)
    dst = tmp_path / "board"
    dst.mkdir()
    ops, dirty = _push_all(root, dst, journal=True)
    cover = [o for o in ops if o["p"] == "hop.moy/cover.png"]
    assert cover and "b" in cover[0] and "t" not in cover[0]
    assert (dst / "hop.moy" / "cover.png").read_bytes() == data
    assert dirty, "a new cover is a change the shelf shows"
    journal = dst / "hop.moy" / "journal"
    if journal.exists():
        assert "cover.png" not in " ".join(
            p.read_text(errors="replace") for p in journal.rglob("*") if p.is_file())


_THEME = Path(__file__).resolve().parent / "fixtures" / "themes" / "dusk.moy"


def test_a_theme_packages_fonts_and_sheets_cross_as_their_bytes(tmp_path):
    """A theme package crosses as a cart does (docs/history/theming_2026-09.md §9
    phase 6 step 2): its theme.json and manifest as text, a font and a sheet
    as bytes (BINARY_SUFFIXES, the rule's four copies), byte-equal."""
    import shutil
    root = _store(tmp_path)
    shutil.copytree(_THEME, root / "dusk.moy")
    sheet = bytes((i * 29 + 3) & 255 for i in range(3000))
    (root / "dusk.moy" / "parts.moygfx").write_bytes(sheet)
    dst = tmp_path / "board"
    dst.mkdir()
    ops, _dirty = _push_all(root, dst)
    for name in ("tiny5.fnt", "parts.moygfx"):
        got = [o for o in ops if o["p"] == "dusk.moy/" + name]
        assert got and "b" in got[0] and "t" not in got[0], name
    assert [o for o in ops if o["p"] == "dusk.moy/theme.json"][0].get("t")
    for f in (root / "dusk.moy").iterdir():
        assert (dst / "dusk.moy" / f.name).read_bytes() == f.read_bytes(), f.name
    assert moy_sync_watch.is_binary("dusk.moy/ui.fnt") and moy_sync_watch.is_binary("a.moygfx")
    assert moy_sync_watch.is_binary("hop.moy/clip_00.pcm") and not moy_sync_watch.is_binary(".pcm")
    assert not moy_sync_watch.is_binary(".fnt") and not moy_sync_watch.is_binary("fnt")
    assert not moy_sync_watch.is_binary("dusk.moy/theme.json")


def test_a_carts_data_and_image_pack_cross_as_their_bytes(tmp_path):
    """A cart's data (`*.bin`, what its run reads, SPEC.md 9.1) and its image
    pack (`*.moypak`, runtime/carts/moyimg.py) cross as bytes, in BINARY_PART
    pieces past one, byte-equal; a module still stays home."""
    from runtime.moyimg import encode_moyimg, pack_images
    root = _store(tmp_path)
    film = bytes((i * 151 + (i >> 9)) & 255 for i in range(70000))
    pak = pack_images([("a%d" % k, encode_moyimg(3, 2, bytes([k + 1] * 6))) for k in range(40)])
    (root / "hop.moy" / "film.bin").write_bytes(film)
    (root / "hop.moy" / "images.moypak").write_bytes(pak)
    (root / "hop.moy" / "main.wasm").write_bytes(b"\0asm\1\0\0\0\xff")
    dst = tmp_path / "board"
    dst.mkdir()
    ops, _dirty = _push_all(root, dst)
    parts = [o for o in ops if o["p"] == "hop.moy/film.bin"]
    assert len(parts) > 2 and all("b" in o and len(o["b"]) <= PART_MAX for o in parts[:-1])
    assert (dst / "hop.moy" / "film.bin").read_bytes() == film
    assert (dst / "hop.moy" / "images.moypak").read_bytes() == pak
    assert not (dst / "hop.moy" / "main.wasm").exists()
    for name in ("film.bin", "pmem.bin", "a.moypak"):
        assert moy_sync_watch.is_binary("hop.moy/" + name), name
    assert not moy_sync_watch.is_binary(".bin") and not moy_sync_watch.is_binary("hop.moy/main.wasm")


def test_a_big_cover_crosses_in_parts_each_its_own_base64(tmp_path):
    """A cover past one part (any RGB cover in stored blocks is) is sent
    BINARY_PART bytes at a time -- PART_MAX characters of base64, so every
    piece decodes alone -- and published whole at `pub`."""
    root = _store(tmp_path)
    data = bytes((i * 131 + (i >> 7)) & 255 for i in range(60000))
    (root / "hop.moy" / "cover.png").write_bytes(data)
    dst = tmp_path / "board"
    dst.mkdir()
    ops, _dirty = _push_all(root, dst)
    parts = [o for o in ops if o["p"] == "hop.moy/cover.png"]
    assert len(parts) >= 5 and parts[-1] == {"p": "hop.moy/cover.png", "pub": 1}
    assert all(len(o["b"]) <= PART_MAX for o in parts[:-1])
    assert (dst / "hop.moy" / "cover.png").read_bytes() == data
    assert not (dst / "hop.moy" / "cover.png.tmp").exists()


def test_only_the_cover_crosses_as_bytes(tmp_path):
    """A compiled module stays home (native/moy_wasm/README.md), and a
    receiver refuses bytes under any other name."""
    root = _store(tmp_path)
    (root / "hop.moy" / "main.wasm").write_bytes(b"\0asm\1\0\0\0\xff")
    dst = tmp_path / "board"
    dst.mkdir()
    ops, _dirty = _push_all(root, dst)
    assert not [o for o in ops if o["p"].endswith("main.wasm")]
    applied, errors, _ = apply_ops(str(dst), [
        {"p": "hop.moy/main.py", "b": "AAAA"},
        {"p": "hop.moy/cover.png", "b": "not base64!"}])
    assert applied == 0
    assert [r for _i, r in errors] == ["not a binary file", "bad base64"]


def test_an_unchanged_cover_ships_nothing(tmp_path):
    from ws_helpers import cover_bytes
    root = _store(tmp_path)
    p = root / "hop.moy" / "cover.png"
    p.write_bytes(cover_bytes(5))
    w = StoreWatcher(str(root))
    p.write_bytes(cover_bytes(5))
    _bump_mtime(p)
    w.sweep()
    assert w.take() is None
    p.write_bytes(cover_bytes(6))
    _bump_mtime(p)
    w.sweep()
    assert [o["p"] for o in _drain(w)] == ["hop.moy/cover.png"]


def test_a_file_the_wire_cannot_carry_is_read_once_not_every_sweep(tmp_path):
    """A compiled cart's main.wasm, its data, a WAD: binary files that never
    cross. The sweep reads one when it first sees it or it moves, and passes
    it by stat otherwise -- a browser sweeping a store that holds Doom's 4 MB
    WAD read the WAD whole every second, and the cart drew a frame a second.
    It never becomes an op: not when it lands, not when it changes, not when
    it goes."""
    root = _store(tmp_path)
    wad = root / "hop.moy" / "game.wad"
    wad.write_bytes(bytes(range(256)) * 64)
    reads = []

    def read(path):
        reads.append(path.rsplit("/", 1)[1])
        return moy_sync_watch._read_payload(path)
    w = StoreWatcher(str(root), read=read)
    assert reads.count("game.wad") == 1
    for _ in range(3):
        w.sweep()
    assert reads.count("game.wad") == 1, reads
    assert w.take() is None
    wad.write_bytes(bytes(range(256)) * 65)
    _bump_mtime(wad)
    w.sweep()
    w.sweep()
    assert reads.count("game.wad") == 2, reads         # the move, once
    assert w.take() is None
    wad.unlink()
    w.sweep()
    assert w.take() is None, "a file that never crossed was deleted over the wire"
