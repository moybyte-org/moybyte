"""#154: the store's publish scheme (native/moy_store/moy_fs.c, the module
`moy_store` on every tier, runtime/carts/moy_fs.py's names for it) -- what a
read makes of each state a power loss can leave, built by hand on real
files. The cut at every block write, on FAT and littlefs, is the power-cut
matrix's (tests/test_moy_store.py, tools/native_check.py --component fs)."""

import os

import pytest

from runtime import moy_fs
import moy_store

OLD = "print('old')\n"
NEW = "print('a rather longer new file')\n"


@pytest.fixture
def d(tmp_path):
    return str(tmp_path)


@pytest.fixture
def rooted(tmp_path):
    """A store root, the way moy_carts.ensure_dirs registers one -- so the
    reader is on the marker path rather than the per-file fallback. The
    table is the process's, eight roots long, so it starts empty."""
    moy_store._roots_clear()
    moy_fs.set_publish_root(str(tmp_path))
    return str(tmp_path)


def _put(path, text):
    with open(path, "w") as f:
        f.write(text)


def _get(path):
    with open(path) as f:
        return f.read()


def test_a_save_leaves_a_marker_a_backup_and_the_payload(rooted):
    p = rooted + "/main.py"
    moy_fs._write_atomic(p, NEW)
    assert _get(p) == NEW
    assert _get(moy_store.bak_path(p)) == moy_fs._stamp_line(NEW) + NEW
    n, crc = moy_fs._stamp_of(NEW)
    assert _get(rooted + "/" + moy_fs._PUBLISH) == "#moyfs1 %d %d %s\n" % (n, crc, p)


def test_a_save_outside_every_root_writes_no_marker(d):
    moy_fs._write_atomic(d + "/main.py", NEW)
    assert sorted(os.listdir(d)) == [".main.py.moybak", "main.py"]


def test_a_stepped_save_is_the_same_save(rooted):
    p = rooted + "/a.py"
    steps = moy_fs._write_atomic_steps(p, NEW)
    next(steps)
    assert not os.path.exists(p) and _get(moy_store.bak_path(p)).endswith(NEW)
    with pytest.raises(StopIteration):
        next(steps)
    assert _get(p) == NEW and moy_fs._read_recover(p) == NEW


def test_a_marker_naming_a_file_whose_backup_is_torn_trusts_the_file(rooted):
    p = rooted + "/main.py"
    moy_fs._write_atomic(p, OLD)
    moy_fs._write_atomic(p, NEW)
    _put(p, OLD)
    _put(moy_store.bak_path(p), (moy_fs._stamp_line(NEW) + NEW)[:-6])     # torn
    moy_store._reboot()
    assert moy_fs._read_recover(p) == OLD


def test_a_stale_marker_from_a_previous_process_reads_the_file(rooted):
    p = rooted + "/main.py"
    moy_fs._write_atomic(p, NEW)
    moy_store._reboot()
    assert moy_fs._read_recover(p) == NEW


def test_a_torn_backup_keeps_the_published_file(d):
    p = d + "/main.py"
    moy_fs._write_atomic(p, OLD)
    _put(moy_store.bak_path(p), (moy_fs._stamp_line(NEW) + NEW)[:9])
    assert moy_fs._read_recover(p) == OLD


@pytest.mark.parametrize("cut", (0, 5, len(NEW) - 1))
def test_a_truncated_publish_is_finished_from_the_backup(rooted, cut):
    """A FAT open-for-write truncates and then grows the file, so an
    interrupted publish leaves a PREFIX of the new bytes."""
    p = rooted + "/main.py"
    moy_fs._write_atomic(p, OLD)
    moy_fs._write_atomic(p, NEW)
    _put(p, NEW[:cut])
    moy_store._reboot()
    assert moy_fs._read_recover(p) == NEW
    assert _get(p) == NEW                     # healed on disk


def test_a_crash_between_the_two_writes_keeps_the_previous_save(d):
    p = d + "/main.py"
    moy_fs._write_atomic(p, OLD)
    _put(moy_store.bak_path(p), moy_fs._stamp_line(NEW) + NEW)
    assert moy_fs._read_recover(p) == OLD
    assert not os.path.exists(moy_store.bak_path(p))


@pytest.mark.parametrize("other", ("print('pushed from the PC')\n", "x" * len(NEW)))
def test_a_foreign_write_is_trusted_and_retires_the_stale_stamp(d, other):
    """tools/push_cart.py places a file over the dev channel; recovering the
    kid's version over it would undo a deliberate write. A same-length one is
    indistinguishable from it, the rule's honest cost."""
    p = d + "/main.py"
    moy_fs._write_atomic(p, NEW)
    _put(p, other)
    assert moy_fs._read_recover(p) == other
    assert not os.path.exists(moy_store.bak_path(p))


def test_a_missing_publish_recovers_from_the_backup(d):
    p = d + "/main.py"
    moy_fs._write_atomic(p, NEW)
    os.remove(p)
    assert moy_fs._read_recover(p) == NEW


def test_no_backup_at_all_still_reads_and_still_raises(d):
    _put(d + "/plain.py", OLD)
    assert moy_fs._read_recover(d + "/plain.py") == OLD
    with pytest.raises(OSError):
        moy_fs._read_recover(d + "/absent.py")


@pytest.mark.parametrize("bak", [OLD, "#moyfs1 nope\n" + OLD])
def test_a_backup_with_no_whole_stamp_is_none(d, bak):
    p = d + "/main.py"
    _put(p, NEW)
    _put(moy_store.bak_path(p), bak)
    assert moy_fs._read_recover(p) == NEW
    os.remove(p)
    with pytest.raises(OSError):
        moy_fs._read_recover(p)


def test_forget_bak_drops_a_stamp_a_foreign_writer_would_strand(d):
    p = d + "/main.py"
    moy_fs._write_atomic(p, OLD)
    moy_fs._forget_bak(p)
    _put(p, NEW)
    assert moy_fs._read_recover(p) == NEW


def test_a_multibyte_payload_round_trips(d):
    p = d + "/main.py"
    text = "# café — über\nprint('✓')\n"
    moy_fs._write_atomic(p, text)
    with open(p, "wb") as f:
        f.write(text.encode()[:4])
    assert moy_fs._read_recover(p) == text


def test_an_empty_payload_is_a_payload(d):
    p = d + "/main.py"
    moy_fs._write_atomic(p, "")
    assert moy_fs._read_recover(p) == ""
    os.remove(p)
    assert moy_fs._read_recover(p) == ""


def test_a_claimed_backup_moves_and_reads_back_stamped(d):
    p, dest = d + "/main.py", d + "/snap"
    moy_fs._write_atomic(p, NEW)
    assert not moy_fs._claim_bak(p, dest, (1, 2))
    assert moy_fs._claim_bak(p, dest, moy_fs._stamp_of(NEW))
    assert not os.path.exists(moy_store.bak_path(p)) and moy_fs._read_stamped(dest) == NEW


def test_a_users_bak_is_a_file_the_store_never_reads_or_removes(rooted):
    """A user's `report.bak` beside `report` is theirs: a read of `report`
    once it is gone never takes it, and forgetting report's backup leaves
    it."""
    p = rooted + "/report"
    moy_fs._write_atomic(p, OLD)
    _put(p + ".bak", moy_fs._stamp_line(NEW) + NEW)
    os.remove(p)
    moy_fs._forget_bak(p)
    with pytest.raises(OSError):
        moy_fs._read_recover(p)
    assert _get(p + ".bak") == moy_fs._stamp_line(NEW) + NEW
    assert not os.path.exists(moy_store.bak_path(p))


def test_a_file_removed_with_its_backup_stays_gone(rooted):
    p = rooted + "/notes.txt"
    moy_fs._write_atomic(p, NEW)
    os.remove(p)
    moy_fs._forget_bak(p)
    moy_store._reboot()
    with pytest.raises(OSError):
        moy_fs._read_recover(p)


def test_a_backup_the_marker_does_not_name_never_brings_a_file_back(rooted):
    """Under a root the marker names the one save in flight: another file's
    stamped backup, its file gone, is not that save."""
    p, q = rooted + "/a.txt", rooted + "/b.txt"
    moy_fs._write_atomic(p, OLD)
    moy_fs._write_atomic(q, NEW)
    os.remove(p)
    moy_store._reboot()
    with pytest.raises(OSError):
        moy_fs._read_recover(p)


def test_a_new_file_whose_publish_was_cut_comes_back_from_its_backup(rooted):
    """The marker and the backup landed and the file never did (littlefs
    commits a new file whole or not at all)."""
    p = rooted + "/new.txt"
    moy_fs._write_atomic(p, NEW)
    os.remove(p)
    moy_store._reboot()
    assert moy_fs._read_recover(p) == NEW and _get(p) == NEW


def test_the_backups_name_is_the_stores_alone():
    assert moy_store.bak_path("/moy/carts/a.moy/main.py") == "/moy/carts/a.moy/.main.py.moybak"
    assert moy_store.bak_path("main.py") == ".main.py.moybak"
    assert moy_store.skip(".main.py.moybak", False) and not moy_store.skip("main.py.bak", False)


def test_a_file_replaced_by_the_start_of_what_was_published_stays_so(rooted):
    """The marker still names the publish, whose backup the new bytes begin."""
    p = rooted + "/a.moygfx"
    moy_fs._write_atomic(p, NEW)
    moy_fs._write_bytes(p, NEW[:9].encode())
    moy_store._roots_clear()
    moy_fs.set_publish_root(rooted)
    assert moy_fs._read_recover(p) == NEW[:9]


def test_a_start_writes_only_where_a_save_was_cut(rooted):
    """The marker's file is made whole as its root is registered, for a reader
    that knows no marker; a start that finds it whole touches nothing."""
    p = rooted + "/main.py"
    moy_fs._write_atomic(p, NEW)

    def start():
        moy_store._roots_clear()
        moy_fs.set_publish_root(rooted)
        return {n: (os.stat(rooted + "/" + n).st_mtime_ns, os.stat(rooted + "/" + n).st_ino)
                for n in sorted(os.listdir(rooted))}
    os.chmod(rooted, 0o555)
    try:
        assert start() == start()
    finally:
        os.chmod(rooted, 0o755)
    _put(p, NEW[:5])
    start()
    assert _get(p) == NEW

@pytest.mark.parametrize("how", ["replace", "write", "removed and written", "let_go", "renamed away"])
def test_whoever_else_writes_a_file_ends_its_last_save(rooted, how):
    """The new text is the start of the saved one, which is what a cut save
    leaves: its backup goes with the save, or the next start puts it back."""
    p = rooted + "/a.txt"
    moy_fs._write_atomic(p, NEW)
    if how == "replace":
        _put(p + ".part", NEW[:9])
        moy_store.replace(p + ".part", p)
    elif how == "write":
        moy_fs._write(p, NEW[:9])
    elif how == "removed and written":
        moy_fs._remove(p)
        _put(p, NEW[:9])
    elif how == "renamed away":
        moy_store.replace(p, rooted + "/b.txt")
        _put(p, NEW[:9])
    else:                               # the card goes to a computer
        moy_store.let_go()
        _put(p, NEW[:9])
    assert not os.path.exists(moy_store.bak_path(p))
    moy_store._roots_clear()
    moy_fs.set_publish_root(rooted)
    assert _get(p) == NEW[:9] and moy_fs._read_recover(p) == NEW[:9]


def test_a_save_cut_short_is_whole_before_a_write_that_is_refused(rooted):
    """The start could not finish it (no memory, a card that would not read):
    a replace that then fails leaves the save, not half of it."""
    p = rooted + "/a.txt"
    moy_fs._write_atomic(p, NEW)
    _put(p, NEW[:9])
    moy_store._reboot()
    with pytest.raises(OSError):
        moy_store.replace(rooted + "/none.part", p)
    assert _get(p) == NEW


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root writes every file")
def test_a_save_that_cannot_be_finished_keeps_its_backup(rooted):
    """A full card: the file is cut short and its backup the only copy, and
    the write that comes is refused too."""
    p = rooted + "/a.txt"
    moy_fs._write_atomic(p, NEW)
    _put(p, "")
    moy_store._reboot()
    os.chmod(p, 0o444)
    with pytest.raises(OSError):
        moy_fs._write(p, "x")
    os.chmod(p, 0o644)
    assert moy_fs._read_recover(p) == NEW


def test_python_puts_no_file_in_place_by_os_rename():
    """os.rename leaves the last save's backup (moy_fs_foreign): a file goes
    in place by moy_store.replace. These move folders, or the store's own
    staged names."""
    import re
    from pathlib import Path
    may = {"carts/cart_index.py": 3, "carts/moy_seed.py": 4, "carts/moy_pack.py": 1}
    root = Path(__file__).resolve().parent.parent / "runtime"
    found = {}
    for f in root.rglob("*.py"):
        rel = str(f.relative_to(root))
        n = len(re.findall(r"\bos\.(?:rename|replace)\(", f.read_text()))
        if n and not rel.startswith("host/"):
            found[rel] = n
    assert found == may
