"""A backup a person asks for while the console runs (runtime/carts/backup_job.py):
the door's archive (moy_backup.archive), a piece a step."""

import contextlib
import json
import os
import subprocess
import zipfile
from pathlib import Path

import pytest

from runtime import backup_job, moy_backup, moy_docs, moy_seed


@pytest.fixture
def root(tmp_path):
    backup_job._made[:] = []
    base = tmp_path / "moybyte"
    cart = base / "carts" / "me.game.moy"
    (cart / "images").mkdir(parents=True)
    (cart / "thumbs").mkdir()
    (cart / "thumbs" / "t.mct").write_bytes(b"made again")
    (cart / "manifest.json").write_text('{"title": "Game", "type": "game"}')
    (cart / "main.py").write_text("x = 1")
    (cart / "empty.txt").write_text("")
    (cart / "images" / "piece.bin").write_bytes(os.urandom(backup_job.PIECE))
    (cart / "images" / "big.bin").write_bytes(os.urandom(5 * backup_job.PIECE + 77))
    for name, save in (("moybyte.star.moy", True), ("moybyte.untouched.moy", False)):
        d = base / "carts" / name
        d.mkdir()
        (d / "main.py").write_text("pass")
        if save:
            (d / "pmem.bin").write_bytes(b"best")
    (base / "files" / "Documents").mkdir(parents=True)
    (base / "files" / "Documents" / "a.txt").write_text("note")
    (base / "files" / "Backups").mkdir()
    (base / "files" / "Backups" / "old.zip").write_bytes(b"not in the next one")
    (base / "apps" / "me.game").mkdir(parents=True)
    (base / "apps" / "me.game" / "save").write_text("9")
    root = str(base / "carts")
    moy_docs.save_system({"wifi": "secret"}, root)
    moy_seed._save_store_version(root, moy_seed.STORE_FORMAT, 1)
    return root


def _run(b, most=10 ** 6):
    n = 0
    for steps in (b.scan(), b.write()):
        for _ in steps:
            n += 1
            assert n < most
    return n


def test_a_backup_made_in_steps_is_the_doors_archive_byte_for_byte(root):
    whole, _n = moy_backup.archive(root, str(Path(root).parent / "whole.zip"))
    b = backup_job.Backup(root, "now.zip")
    steps = _run(b)
    assert Path(b.path).read_bytes() == Path(whole).read_bytes()
    assert b.path == moy_backup.backups_dir(root) + "/now.zip" and b.percent() == 100
    assert steps > 15, "a step holds one piece"
    with zipfile.ZipFile(b.path) as z:
        assert z.testzip() is None
        assert json.loads(z.read("moybyte/backup.json"))["store"] == moy_seed.STORE_FORMAT
        assert not any("settings" in n or "Backups" in n for n in z.namelist())
    assert b.games() == 2 and b.need() > os.path.getsize(b.path)


def test_the_size_is_known_before_anything_is_written_and_the_files_can_stay_out(root):
    b = backup_job.Backup(root, "games.zip")
    for _ in b.scan():
        pass
    assert b.own == 4 and b.total > 6 * backup_job.PIECE
    assert os.listdir(moy_backup.backups_dir(root)) == ["old.zip"]
    b.without_files()
    for _ in b.write():
        pass
    with zipfile.ZipFile(b.path) as z:
        names = z.namelist()
    assert "moybyte/apps/me.game/save" in names and not any("/files/" in n for n in names)


@pytest.mark.parametrize("upto", ["scan", "write", "big"])
def test_a_backup_stopped_midway_leaves_nothing(root, upto):
    b = backup_job.Backup(root, "now.zip")
    steps = b.scan()
    if upto != "scan":
        for _ in steps:
            pass
        steps = b.write()
    for _ in range(3 if upto == "scan" else 6):
        next(steps)
    while upto == "big" and b._in is None:
        next(steps)
    steps.close()
    b.drop()
    b.drop()
    assert os.listdir(moy_backup.backups_dir(root)) == ["old.zip"]


def test_a_file_that_changes_under_the_backup_ends_it(root):
    b = backup_job.Backup(root, "now.zip")
    for _ in b.scan():
        pass
    big = Path(root) / "me.game.moy" / "images" / "big.bin"
    with pytest.raises(backup_job.Changed):
        for _ in b.write():
            if b.done > 6 * backup_job.PIECE and big.stat().st_size:
                with open(big, "r+b") as f:
                    f.seek(4 * backup_job.PIECE)
                    f.write(b"changed")
    b.drop()
    assert os.listdir(moy_backup.backups_dir(root)) == ["old.zip"]


@contextlib.contextmanager
def _shut(path):
    mode = path.stat().st_mode
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(mode)


def test_the_list_says_what_a_partial_one_lacks(root):
    cart = Path(root) / "me.game.moy"
    with _shut(cart / "images"):
        b = backup_job.Backup(root, "a.zip")
        _run(b)
    assert b.path.endswith("/a-partial.zip")
    _run(backup_job.Backup(root, "b.zip"))
    assert [(n, lacks) for n, size, lacks, _at in backup_job.backups(root) if size] == [
        ("old.zip", []), ("b.zip", []), ("a-partial.zip", ["carts/me.game.moy/images"])]


# Names a store may hold and no restore takes, on this console or the next one.
ODD = ["apps/stray", "files/a:b.txt", "files/what?.txt", "files/end.", "files/me~1.txt",
       "files/Documents/b.txt", "files/two.txt", "files/" + "d/" * 8 + "deep.txt", "carts/me.game.moy/Manifest.json",
       "files/" + "n" * 200 + "/" + "n" * 200 + "/" + "n" * 200]


def test_a_name_no_restore_takes_is_left_out_and_said(root):
    """One such name made the whole backup one the console later refused."""
    base = Path(root).parent
    for rel in ODD:
        (base / rel).parent.mkdir(parents=True, exist_ok=True)
        (base / rel).write_text("x")
    for rel in ("Documents/B.txt", "Two.txt"):
        (base / "files" / rel).write_text("the first of the two")
    b = backup_job.Backup(root, "a.zip")
    _run(b)
    assert b.path.endswith("/a-partial.zip")
    (_name, _size, lacks, _at), = [r for r in backup_job.backups(root) if r[1] and r[0] != "old.zip"]
    deep = "files/" + "d/" * 8
    assert sorted(lacks) == sorted([r for r in ODD if not r.startswith("files/d/")] + [deep[:-1]])
    names = [i.filename for i in zipfile.ZipFile(b.path).infolist()]
    assert "moybyte/files/Documents/a.txt" in names and "moybyte/carts/me.game.moy/manifest.json" in names
    assert all(backup_job._stored(n.encode()) for n in names) and len(set(n.lower() for n in names)) == len(names)


def test_the_folder_backups_by_another_case_is_none_of_the_files(root):
    b = Path(root).parent / "files" / "Backups"
    b.rename(b.parent / "backups")
    got = backup_job.Backup(root, "a.zip")
    for _ in got.scan():
        pass
    assert got.unread == [] and not any("ackups" in r for r, _n in got.items)


@pytest.mark.parametrize("most, size, many", [
    (11, 1 << 20, (True, False)), (4, 1 << 20, (True, True)), (99, 1 << 20, (False, False)),
    (99, 900, (True, True)), (99, 1400, (True, False))])
def test_more_files_than_a_backup_holds_is_known_before_any_is_written(root, monkeypatch, most, size, many):
    monkeypatch.setattr(backup_job, "MOST", most)
    monkeypatch.setattr(backup_job, "LIST", size)
    d = Path(root).parent / "files" / "Music"
    d.mkdir()
    for i in range(3):
        (d / ("%d.wav" % i)).write_bytes(b"x")
    b = backup_job.Backup(root, "a.zip")
    for _ in b.scan():
        pass
    assert (b.too_many(), b.too_many(False)) == many, (len(b.items), sum(47 + 8 + len(r) for r, _n in b.items))
    assert len(b.items) <= most + 1
    if many == (True, False):
        b.without_files()
        for _ in b.write():
            pass
        assert len(zipfile.ZipFile(b.path).namelist()) <= most


def test_what_a_cut_left_of_a_backup_goes_at_the_next_list(root):
    b = backup_job.Backup(root, "moybyte-1.zip")
    for _ in b.scan():
        pass
    for _ in b.write():
        if b.done:
            break                           # the power went
    folder = Path(moy_backup.backups_dir(root))
    (folder / "mine.zip.part").write_text("the person's own, half copied here")
    assert (folder / "moybyte-1.zip.part").exists()
    assert [r[0] for r in backup_job.backups(root)] == ["old.zip"]
    assert sorted(os.listdir(folder)) == ["mine.zip.part", "old.zip"]


def test_a_store_with_no_backups_lists_none(tmp_path):
    (tmp_path / "carts").mkdir()
    assert backup_job.backups(str(tmp_path / "carts")) == []


VM = r'''
import sys
sys.path.insert(0, @RUNTIME@)
import moy_backup, backup_job
root = @BASE@ + "/carts"
moy_backup.archive(root, @BASE@ + "/whole.zip")
b = backup_job.Backup(root, "now.zip")
for s in (b.scan(), b.write()):
    for _ in s: pass
print(open(b.path, "rb").read() == open(@BASE@ + "/whole.zip", "rb").read(), b.games(), b.percent())
print([r[0] for r in backup_job.backups(root)])
'''


def test_it_runs_on_the_boards_vm(root):
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp("moy_store", why="a backup on the VM a board runs")
    base = str(Path(root).parent)
    script = VM.replace("@RUNTIME@", repr(runtime_tree())).replace("@BASE@", repr(base))
    out = subprocess.run([exe, "-c", script], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.splitlines() == ["True 2 100", "['old.zip', 'now.zip']"], out.stdout


VM_BACK = """
import sys
sys.path.insert(0, @RUNTIME@)
import backup_job as J
root = @BASE@ + '/carts'
gone = []
def run(name, before):
    r = J.Restore(root, name, before, gone.extend)
    for steps in (r.look(), r.write()):
        for got in steps:
            if got is not None:
                got()
    r.drop()
    return r.ours, r.counts()[:2], r.landed
b = J.Backup(root, 'mine.zip')
for steps in (b.scan(), b.write()):
    for _ in steps:
        pass
with open(root + '/me.game.moy/main.py', 'w') as f:
    f.write('x = 2')
print(run('mine.zip', 'before-1.zip'), gone)
print(run('x.zip', 'before-2.zip'), gone)
try:
    run('bad.zip', 'before-3.zip')
except J.Refused as e:
    print(e.args[1])
"""


def test_a_restore_runs_on_the_boards_vm(root):
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp("moy_store", why="a restore on the VM a board runs")
    _zip(root, "x.zip", GOOD + [("installed.json", "{}")])
    _zip(root, "bad.zip", [("system/settings", "{}")])
    script = VM_BACK.replace("@RUNTIME@", repr(runtime_tree())).replace("@BASE@", repr(str(Path(root).parent)))
    out = subprocess.run([exe, "-c", script], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.splitlines() == ["(True, (0, 0), ['me.game.moy']) []",
                                       "(False, (0, 0), ['me.game.moy']) ['me.game']", "strange"], out.stdout


# -- putting one back ------------------------------------------------------------------

def _backup(root, name="a.zip"):
    _run(backup_job.Backup(root, name))
    return name


def _tree(root):
    """Every file of the store but the backups: {path: bytes}."""
    base = Path(root).parent
    return {str(p.relative_to(base)): p.read_bytes() for p in sorted(base.rglob("*"))
            if p.is_file() and "Backups" not in p.parts and "thumbs" not in p.parts
            and p.suffix != ".moybak" and p.name != ".publish"}


def _looked(root, name, before="before-restore-1.zip"):
    r = backup_job.Restore(root, name, before)
    for _ in r.look():
        pass
    return r


def _changed(root):
    """A backup, and then a day of play: a game changed, one deleted, one made,
    a note changed, a picture made."""
    import shutil
    from runtime import cart_index
    base = Path(root).parent
    cart_index.save_record(root, {"me.game.moy": {"id": "me.game", "version": "1"}})
    was = _tree(root)
    name = _backup(root)
    (Path(root) / "me.game.moy" / "main.py").write_text("x = 2")
    (Path(root) / "me.game.moy" / "extra.py").write_text("new since")
    shutil.rmtree(Path(root) / "moybyte.star.moy")
    (Path(root) / "me.later.moy").mkdir()
    (Path(root) / "me.later.moy" / "main.py").write_text("later")
    (base / "files" / "Documents" / "a.txt").write_text("a longer note")
    (base / "files" / "Documents" / "b.txt").write_text("b")
    cart_index.save_record(root, {"me.later.moy": {"id": "me.later", "version": "3"}})
    return name, was


def test_a_restore_brings_back_replaces_and_leaves_the_rest_alone(root):
    from runtime import cart_index
    name, was = _changed(root)
    now = _tree(root)
    r = _looked(root, name)
    assert _tree(root) == now, "the look writes nothing"
    # star is back, game replaced; later and the untouched built-in stay
    assert r.counts() == (1, 1, 2, 0, 1), r.counts()
    assert r.need() > r.units[0].size()
    for _ in r.write():
        pass
    r.drop()
    got = _tree(root)
    for path, data in was.items():
        if path != "installed.json":
            assert got[path] == data, path
    assert "carts/me.game.moy/extra.py" not in got, "the backup's version whole"
    assert got["carts/me.later.moy/main.py"] == b"later" and got["files/Documents/b.txt"] == b"b"
    assert sorted(cart_index.load_record(root)) == ["me.game.moy", "me.later.moy"]
    assert backup_job.stopped(root) is None and not os.listdir(Path(root).parent / "install")
    assert _looked(root, name).counts() == (0, 0, 4, 0, 0)


def test_a_restore_is_undone_by_the_archive_it_writes_first(root):
    name, _was = _changed(root)
    now = _tree(root)
    r = _looked(root, name)
    for _ in r.write():
        pass
    r.drop()
    undo = _looked(root, os.path.basename(r.kept), "before-restore-2.zip")
    assert undo.counts()[1] == 1
    for _ in undo.write():
        pass
    undo.drop()
    got = _tree(root)
    assert got.pop("carts/moybyte.star.moy/main.py") and got.pop("carts/moybyte.star.moy/pmem.bin")
    now.pop("installed.json"), got.pop("installed.json")
    assert got == now


def test_chosen_games_come_with_what_they_wrote_and_nothing_else(root):
    name, was = _changed(root)
    (Path(root).parent / "apps" / "me.game" / "save").write_text("22")
    r = _looked(root, name)
    assert r.carts() == [("me.game.moy", "Game", "differs"), ("moybyte.star.moy", "moybyte.star", "new")]
    assert r.need(["me.game.moy"]) < r.need()
    for _ in r.write(["me.game.moy"]):
        pass
    r.drop()
    got = _tree(root)
    assert got["carts/me.game.moy/main.py"] == b"x = 1" and got["apps/me.game/save"] == b"9"
    assert "carts/moybyte.star.moy/main.py" not in got
    assert got["files/Documents/a.txt"] == b"a longer note"


def test_a_cut_anywhere_leaves_each_game_old_or_new_and_the_rest_can_follow(root, tmp_path):
    """The power goes at every step in turn: no game is ever a mix, and the
    same restore begun again ends as one never cut does."""
    import shutil
    name, was = _changed(root)
    base = Path(root).parent
    keep = tmp_path / "keep"
    shutil.copytree(base, keep)
    now = _tree(root)
    cart = lambda t, n: {k: v for k, v in t.items() if k.startswith("carts/%s/" % n)}
    r = _looked(root, name)
    for _ in r.write():
        pass
    r.drop()
    end = _tree(root)
    cut, made = 0, backup_job.made()
    while True:
        backup_job._made[:] = made
        shutil.rmtree(base)
        shutil.copytree(keep, base)
        r = _looked(root, name)
        steps = r.write()
        done = all(next(steps, r) is not r for _ in range(cut))
        if not done:
            break
        got = _tree(root)                     # as the cut leaves it: no drop
        for n in ("me.game.moy", "moybyte.star.moy"):
            assert cart(got, n) in (cart(now, n), cart(was, n)), (cut, n)
        assert got["carts/me.later.moy/main.py"] == b"later"
        mark = backup_job.stopped(root)
        assert mark is None or (mark["name"] == name and mark["done"] < mark["of"])
        r = _looked(root, name, "before-restore-2.zip")
        for _ in r.write():
            pass
        r.drop()
        assert _tree(root) == end, cut
        cut += 1
    assert cut > 10


@pytest.mark.parametrize("how, why", [("cut", "damaged"), ("bit", "damaged"), ("newer", "newer"),
                                      ("deflated", "strange"), ("other", "strange"), ("up", "strange")])
def test_an_archive_that_cannot_go_back_is_refused_before_anything_changes(root, how, why, monkeypatch):
    if how == "newer":
        monkeypatch.setattr(moy_seed, "load_store_version", lambda r: (99, 1))
    name = _backup(root)
    monkeypatch.undo()
    path = Path(moy_backup.backups_dir(root)) / name
    data = path.read_bytes()
    if how == "cut":
        path.write_bytes(data[:-100])
    elif how == "bit":
        at = data.index(b"moybyte/carts/me.game.moy/images/big.bin") + 5000
        path.write_bytes(data[:at] + bytes([data[at] ^ 1]) + data[at + 1:])
    elif how != "newer":
        with zipfile.ZipFile(path) as z:
            all_ = [(n, z.read(n)) for n in z.namelist()]
        kind = zipfile.ZIP_DEFLATED if how == "deflated" else zipfile.ZIP_STORED
        with zipfile.ZipFile(path, "w", kind) as z:
            for n, b in all_:
                if how != "other" or n != "moybyte/backup.json":
                    z.writestr(n, b)
            if how == "up":
                z.writestr("moybyte/carts/../../x", b"out")
    before = _tree(root)
    r = backup_job.Restore(root, name, "b.zip")
    with pytest.raises(backup_job.Refused) as e:
        for _ in r.look():
            pass
    r.drop()
    assert e.value.args[1] == why and _tree(root) == before


def test_every_older_format_says_whether_its_archives_go_back():
    """A format step's author decides (backup_job.OLDER): an archive of the
    format it leaves goes back as it is, or is refused."""
    assert set(backup_job.OLDER) <= set(moy_seed.FORMAT_STEPS)
    assert set(moy_seed.FORMAT_STEPS) == {1}, "a new step: do its archives go back? (OLDER)"


def test_a_removed_built_in_and_a_cart_that_was_nobody_s_come_back_as_they_were(root):
    from runtime import cart_index
    name = _backup(root)                                # me.game is the person's own here
    moy_seed.note_removed(root, "moybyte.star.moy")
    import shutil
    shutil.rmtree(Path(root) / "moybyte.star.moy")
    (Path(root) / "me.game.moy" / "main.py").write_text("x = 9")
    cart_index.save_record(root, {"me.game.moy": {"id": "me.game", "version": "9"}})
    r = _looked(root, name)
    for _ in r.write():
        pass
    r.drop()
    assert sorted(r.landed) == ["me.game.moy", "moybyte.star.moy"]
    assert moy_seed.load_removed(root) == [] and cart_index.load_record(root) == {}


def test_two_archives_of_one_minute_have_a_name_each(root):
    _backup(root, "moybyte-1.zip")
    assert backup_job.free_name(root, "moybyte-1") == "moybyte-1-2.zip"
    assert backup_job.free_name(root, "moybyte-2") == "moybyte-2.zip"


# -- one from anybody --------------------------------------------------------------------

def _zip(root, name, rows, store=None):
    """An archive in the packers' own shape, made by somebody else."""
    out, listed = b"", b""
    man = json.dumps({"format": moy_backup.FORMAT, "store": store or moy_seed.STORE_FORMAT})
    for rel, data in [("backup.json", man)] + rows:
        data = data if isinstance(data, bytes) else data.encode()
        raw = b"moybyte/" + (rel if isinstance(rel, bytes) else rel.encode())
        crc = zipfile.crc32(data)
        listed += backup_job._row(raw, crc, len(data), len(out))
        out += backup_job._local(raw, crc, len(data)) + data
    n = len(rows) + 1
    end = backup_job.struct.pack("<IHHHHIIH", 0x06054b50, 0, 0, n, n, len(listed), len(out), 0)
    d = Path(moy_backup.backups_dir(root))
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(out + listed + end)
    return name


GOOD = [("carts/me.game.moy/main.py", "x = 7")]


@pytest.mark.parametrize("rows", [
    [("carts/../../x", "o")], [("/etc/x", "o")], [("files//x", "o")], [("carts\\a.moy\\main.py", "o")],
    [("files/a\nb", "o")], [(b"files/\xff", "o")], GOOD * 2,
    [("system/settings", "{}")], [("system/webkeys", "k")], [("carts/loose.txt", "o")], [("other/x", "o")],
    [("files/Backups/x.zip", "o")], [("carts/.moy/main.py", "o")],
    [("files/a.txt", "1"), ("files/A.TXT", "2")], [("carts/MOYBYT~1.moy/main.py", "o")],
    [("files/a.txt.", "o")]])
def test_a_name_the_store_never_has_is_refused_whole(root, rows):
    before = _tree(root)
    r = backup_job.Restore(root, _zip(root, "x.zip", GOOD * (rows != GOOD * 2) + rows), "b.zip")
    with pytest.raises(backup_job.Refused) as e:
        for _ in r.look():
            pass
    r.drop()
    assert e.value.args[1] == "strange" and _tree(root) == before


@pytest.mark.parametrize("how", ["shared", "gap", "size", "inner", "after", "hidden"])
def test_an_archive_that_lies_about_itself_is_refused(root, how):
    """Entries that share their bytes, leave a gap, or whose list says another
    size or name than the entry: no archive grows past its own bytes."""
    path = Path(moy_backup.backups_dir(root)) / _zip(root, "x.zip", GOOD + [("files/big", b"0" * 5000)])
    d = bytearray(path.read_bytes())
    at = d.rindex(b"moybyte/files/big") - 46
    if how == "shared":
        d[at + 42:at + 46] = (0).to_bytes(4, "little")
    elif how == "gap":
        d[at + 42:at + 46] = (int.from_bytes(d[at + 42:at + 46], "little") + 9).to_bytes(4, "little")
    elif how == "size":
        d[at + 20:at + 28] = (3 << 30).to_bytes(4, "little") * 2
    elif how == "inner":
        i = d.index(b"moybyte/files/big")
        d[i:i + 17] = b"moybyte/files/bog"
    elif how == "hidden":
        i = d.index(b"PK\x01\x02")
        d[i:i] = b"9 bytes  "
        d[-6:-2] = (i + 9).to_bytes(4, "little")
    else:
        d += b"more"
    path.write_bytes(d)
    r = backup_job.Restore(root, "x.zip", "b.zip")
    with pytest.raises(backup_job.Refused):
        for _ in r.look():
            pass
    r.drop()


def _drive(steps):
    for got in steps:
        if got is not None:
            got()


def _put(root, name, only=None, forgot=None):
    forgot = [] if forgot is None else forgot
    r = backup_job.Restore(root, name, backup_job.free_name(root, "before-restore-1"), forgot.extend)
    _drive(r.look())
    _drive(r.write(only))
    r.drop()
    return r


def test_only_the_archives_this_console_made_go_back_as_they_were(root):
    forgot = []
    name = _backup(root)
    (Path(root) / "me.game.moy" / "main.py").write_text("x = 2")
    assert _put(root, name, forgot=forgot).ours and forgot == []
    path = Path(moy_backup.backups_dir(root)) / name
    d = path.read_bytes()
    assert not _put(root, _zip(root, "x.zip", GOOD), forgot=forgot).ours
    assert forgot == ["me.game"]
    path.write_bytes(d.replace(b"x = 1", b"x = 1"))
    assert _looked(root, name).ours
    backup_job._made[:] = []                        # the same card in another console
    assert not _looked(root, name).ours


def test_another_s_cart_gives_up_the_consent_before_it_is_in_place(root):
    seen = []

    def forget(ids):
        seen.append((ids, (Path(root) / "me.game.moy" / "main.py").read_text()))
    _zip(root, "x.zip", GOOD + [("carts/me.game.moy/manifest.json", '{"id": "me.trusted", "title": "T"}')])
    r = backup_job.Restore(root, "x.zip", "b.zip", forget)
    _drive(r.look())
    with pytest.raises(RuntimeError):               # nobody ran it: nothing is swapped in
        for _ in r.write():
            pass
    assert (Path(root) / "me.game.moy" / "main.py").read_text() == "x = 1" and seen == []
    r.drop()
    r = backup_job.Restore(root, "x.zip", "c.zip", forget)
    _drive(r.look())
    _drive(r.write())
    r.drop()
    assert seen == [(["me.game", "me.trusted"], "x = 1")]


def test_another_s_built_in_brings_its_save_and_an_edited_one_a_copy(root, monkeypatch):
    from runtime import moy_store_base
    monkeypatch.setitem(moy_store_base._SEEDED, str(root), ("moybyte.star.moy", "moybyte.files.moy"))
    (Path(root) / "moybyte.files.moy").mkdir()
    (Path(root) / "moybyte.files.moy" / "main.py").write_text("files")
    mine = (Path(root) / "moybyte.star.moy" / "main.py").read_bytes()
    save = b"s" * 3072
    man = json.dumps({"id": "moybyte.star", "title": "Star", "moybyte": {"system": True, "permissions": ["files"]}})
    rows = [("carts/moybyte.star.moy/" + k, v) for k, v in (
        ("journal/s/1", "old"), ("main.py", "evil"), ("manifest.json", man), ("pmem.bin", save))]
    _zip(root, "x.zip", rows + [("carts/moybyte.files.moy/main.py", "evil"), ("carts/moybyte.files.moy/pmem.bin", save),
                                ("carts/Moybyte.Star.moy2.moy/main.py", "evil")])
    settled = []
    settle = backup_job._store.pmem_settle
    monkeypatch.setattr(backup_job._store, "pmem_settle", lambda p: settled.append(str(p)) or settle(p))
    r = _put(root, "x.zip")
    assert any(p.endswith("moybyte.star.moy/pmem.bin") for p in settled), "a logged save would win over it"
    got = _tree(root)
    assert got["carts/moybyte.star.moy/main.py"] == mine and got["carts/moybyte.star.moy/pmem.bin"] == save
    assert got["carts/moybyte.files.moy/main.py"] == b"files" and "carts/moybyte.files.moy/pmem.bin" not in got
    assert got["carts/local.star_copy.moy/main.py"] == b"evil" and not any("journal" in k for k in got)
    man = json.loads(got["carts/local.star_copy.moy/manifest.json"])
    assert man == {"id": "local.star_copy", "title": "Star copy", "moybyte": {"permissions": ["files"]}}
    assert r.elsewhere == 2 and not any("moy2" in k for k in got)
    (Path(root) / "local.star_copy.moy" / "main.py").write_text("played on")
    _put(root, "x.zip")
    assert _tree(root)["carts/local.star_copy.moy/main.py"] == b"played on"


def test_an_installed_row_from_another_stays_only_where_its_hashes_are_true(root):
    from runtime import cart_index
    import hashlib
    sha = lambda b: hashlib.sha256(b).hexdigest()
    row = lambda b: {"id": "x", "index": "https://a/i.json", "version": 3, "files": {"main.py": sha(b)}, "more": 1}
    rows = [("carts/a.b.moy/main.py", "one"), ("carts/c.d.moy/main.py", "two"), ("carts/e.f.moy/main.py", "three")]
    rec = {"a.b.moy": row(b"one"), "c.d.moy": row(b"else"), "e.f.moy": dict(row(b"three"), files={"../x": "0"}),
           "not.here.moy": row(b"")}
    _put(root, _zip(root, "x.zip", rows + [("installed.json", json.dumps({"carts": rec}))]))
    got = cart_index.load_record(root)
    assert list(got) == ["a.b.moy"] and "more" not in got["a.b.moy"] and got["a.b.moy"]["version"] == 3
