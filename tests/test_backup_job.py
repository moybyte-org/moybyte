"""A backup a person asks for while the console runs (runtime/carts/backup_job.py):
the door's archive (moy_backup.archive), a piece a step."""

import contextlib
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from runtime import backup_job, backup_out, moy_backup, moy_docs, moy_seed


@pytest.fixture
def root(tmp_path):
    backup_out._made[:] = []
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
    with pytest.raises(backup_out.Changed):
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
    assert all(moy_backup.held_name(n.encode()) for n in names) and len(set(n.lower() for n in names)) == len(names)


def test_the_door_s_own_archive_leaves_the_same_names_out(root, monkeypatch):
    """The one written before a format step, by the C packer."""
    base = Path(root).parent
    (base / "apps" / "stray").write_text("x")
    path, _n = moy_backup.archive(root)
    assert path.endswith("-partial.zip") and backup_job.lacks(path) == ["apps/stray"]
    assert _looked(root, path.rsplit("/", 1)[1]).units
    whole = "moybyte/carts/me.game.moy/main.py"
    look = moy_backup.Look(root, whole=True)
    for _ in look.scan():
        pass
    short = [r for r, _n in look.items]     # a folder nothing of which is left out: its name alone
    assert "carts/me.game.moy" in short and "carts/me.game.moy/main.py" not in short
    assert "apps" not in short and any(r.startswith("apps/") for r in short)
    monkeypatch.setattr(moy_backup, "MOST", 3)      # more than a restore reads: whole all the same
    path, _n = moy_backup.archive(root)
    names = zipfile.ZipFile(path).namelist()
    assert not path.endswith("-partial.zip") and whole in names and "moybyte/apps/stray" in names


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
    monkeypatch.setattr(moy_backup, "MOST", most)
    monkeypatch.setattr(moy_backup, "LIST", size)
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
    backup_out.WRITING[:] = []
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
    r = J.Restore(root, name, before, lambda *a: gone.append(a) or (lambda: True))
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
    assert out.stdout.splitlines() == [
        "(True, (0, 0), ['me.game.moy']) [('me.game.moy', ['me.game'], [])]",
        "(False, (0, 0), ['me.game.moy']) [('me.game.moy', ['me.game'], []), "
        "('me.game.moy', ['me.game'], ['me.game'])]", "strange"], out.stdout


# -- putting one back ------------------------------------------------------------------

def _drive(steps):
    for got in steps:
        if got is not None:
            got()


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
    r = backup_job.Restore(root, name, before, lambda *a: lambda: True)
    _drive(r.look())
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
    _drive(r.write())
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
    _drive(r.write())
    r.drop()
    undo = _looked(root, os.path.basename(r.kept), "before-restore-2.zip")
    assert undo.counts()[1] == 1
    _drive(undo.write())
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
    _drive(r.write(["me.game.moy"]))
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
    _drive(r.write())
    r.drop()
    end = _tree(root)
    cut, made = 0, backup_job.made()
    while True:
        backup_out._made[:] = made
        shutil.rmtree(base)
        shutil.copytree(keep, base)
        r = _looked(root, name)
        steps = r.write()
        done = True
        for _ in range(cut):
            got = next(steps, r)
            done = got is not r
            if got not in (r, None):
                got()
        if not done:
            break
        got = _tree(root)                     # as the cut leaves it: no drop
        for n in ("me.game.moy", "moybyte.star.moy"):
            assert cart(got, n) in (cart(now, n), cart(was, n)), (cut, n)
        assert got["carts/me.later.moy/main.py"] == b"later"
        mark = backup_job.stopped(root)
        assert mark is None or (mark["name"] == name and mark["done"] < mark["of"])
        r = _looked(root, name, "before-restore-2.zip")
        _drive(r.write())
        r.drop()
        assert _tree(root) == end, cut
        cut += 1
    assert cut > 10


class _Off(BaseException):
    """The power goes."""


def _powered(monkeypatch, cut, card):
    """The store's every change counted, and the power gone at the one numbered
    `cut`: what the restore calls, and `adopt`'s two renames and its deleting.
    On a card (FAT) a file written over is empty until its bytes are there; the
    internal flash keeps the old one (littlefs)."""
    left = [cut]

    def op():
        left[0] -= 1
        if left[0] < 0:
            raise _Off

    def counted(fn):
        def go(*a):
            op()
            return fn(*a)
        return go
    write, rename, rmtree = backup_job._write, os.rename, shutil.rmtree

    def torn(path, text):
        try:
            op()
        except _Off:
            if card:
                Path(path).write_text("")
            raise
        write(path, text)

    def adopt(at, target):
        aside = at + ".old"
        if os.path.exists(target):
            if os.path.exists(aside):
                rmtree(aside)
            os.rename(target, aside)
            os.rename(at, target)
            op()
            rmtree(aside)
        else:
            os.rename(at, target)
    for name in ("_remove", "_mkdir", "save_record"):
        monkeypatch.setattr(backup_job, name, counted(getattr(backup_job, name)))
    monkeypatch.setattr(backup_job, "_write", torn)
    monkeypatch.setattr(os, "rename", counted(rename))
    monkeypatch.setattr(backup_job._store, "adopt", adopt)
    return left


@pytest.mark.parametrize("card", [False, True])
def test_the_power_gone_at_any_change_is_said_and_the_rest_follows(root, tmp_path, monkeypatch, card):
    """At every change to the store in turn, the console started again: each
    game is there, the old or the new one; where anything was put back the
    console says that the restore stopped; and begun again it ends as one
    never cut, in the room the first one had."""
    name, was = _changed(root)
    base, keep = Path(root).parent, tmp_path / "keep"
    shutil.copytree(base, keep)
    now, made = _tree(root), backup_job.made()
    first = _looked(root, name)
    room = first.need()
    _drive(first.write())
    first.drop()
    end = _tree(root)
    alone = lambda t: {k: v for k, v in t.items() if k.startswith(("carts/", "files/", "apps/"))}
    cart = lambda t, n: {k: v for k, v in t.items() if k.startswith("carts/%s/" % n)}
    cut = 0
    while True:
        backup_out._made[:] = made
        shutil.rmtree(base)
        shutil.copytree(keep, base)
        r = _looked(root, name)
        with monkeypatch.context() as m:
            _powered(m, cut, card)
            try:
                _drive(r.write())
                break
            except _Off:
                pass
        r._shut(), r._f.close()
        backup_out.WRITING[:] = []
        moy_seed.settle_install(root)                 # as the console starts
        got = _tree(root)
        assert cart(got, "me.game.moy") in (cart(now, "me.game.moy"), cart(was, "me.game.moy")), cut
        assert cart(got, "moybyte.star.moy") in ({}, cart(was, "moybyte.star.moy")), cut
        assert backup_job.stopped(root) is not None or alone(got) in (alone(now), alone(end)), cut
        backup_job.backups(root)
        kept = sum(p.stat().st_size for p in (base / "files" / "Backups").glob("before-*"))
        r = _looked(root, name, "before-restore-2.zip")
        assert r.need() + kept <= room + 4096, (cut, r.need(), kept, room)
        _drive(r.write())
        r.drop()
        assert _tree(root) == end, cut
        undo = {}
        for p in (base / "files" / "Backups").glob("before-*"):
            with zipfile.ZipFile(p) as z:
                undo.update((n, z.read(n)) for n in z.namelist())
        assert undo["moybyte/carts/me.game.moy/main.py"] == b"x = 2", cut
        assert undo["moybyte/files/Documents/a.txt"] == b"a longer note", cut
        cut += 1
    assert cut > 15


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
    _drive(r.write())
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


MAN = ("carts/me.game.moy/manifest.json", '{"title": "Game", "type": "game"}')
GOOD = [MAN, ("carts/me.game.moy/main.py", "x = 7")]


@pytest.mark.parametrize("rows", [
    [("carts/../../x", "o")], [("/etc/x", "o")], [("files//x", "o")], [("carts\\a.moy\\main.py", "o")],
    [("files/a\nb", "o")], [(b"files/\xff", "o")], GOOD * 2,
    [("system/settings", "{}")], [("system/webkeys", "k")], [("carts/loose.txt", "o")], [("other/x", "o")],
    [("files/Backups/x.zip", "o")], [("carts/.moy/main.py", "o")],
    [("files/a.txt", "1"), ("files/A.TXT", "2")], [("carts/MOYBYT~1.moy/main.py", "o")],
    [("files/a.txt.", "o")], [("carts/MO~CD7F.moy/main.py", "o")], [("files/backups/x.zip", "o")],
    [("files/a:b", "o")], [("files/a*", "o")], [("files/" + "n" * 256, "o")], [("files/" + "d/" * 9 + "x", "o")],
    [("apps/me.new", "o")], [("files/t", "1"), ("files/T/u", "2")], [("carts/\u00e9.moy/main.py", "o")],
    [("carts/a.b.moy/Manifest.json", "{}")]])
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


def _put(root, name, only=None, forgot=None):
    forgot = [] if forgot is None else forgot
    r = backup_job.Restore(root, name, backup_job.free_name(root, "before-restore-1"),
                           lambda *a: forgot.append(a) or (lambda: True))
    _drive(r.look())
    _drive(r.write(only))
    r.drop()
    return r


def test_only_the_archives_this_console_made_are_its_own(root):
    forgot = []
    name = _backup(root)
    (Path(root) / "me.game.moy" / "main.py").write_text("x = 2")
    assert _put(root, name, forgot=forgot).ours
    assert forgot == [("me.game.moy", ["me.game"], [])], "its keys and prefs stay the person's"
    path = Path(moy_backup.backups_dir(root)) / name
    d = path.read_bytes()
    del forgot[:]
    assert not _put(root, _zip(root, "x.zip", GOOD), forgot=forgot).ours
    assert forgot == [("me.game.moy", ["me.game"], ["me.game"])]
    path.write_bytes(d.replace(b"x = 1", b"x = 1"))
    assert _looked(root, name).ours
    backup_out._made[:] = []                        # the same card in another console
    assert not _looked(root, name).ours


@pytest.mark.parametrize("edit", [None, "main.py", "more.py"])
def test_our_own_backup_keeps_the_consent_given_to_the_very_bytes_it_brings(root, edit):
    """An installed cart's row says which bytes the install asked about."""
    import hashlib
    from runtime import cart_index
    d = Path(root) / "me.game.moy"
    (d / "pmem.bin").write_bytes(b"save")
    files = {str(p.relative_to(d)): hashlib.sha256(p.read_bytes()).hexdigest() for p in d.rglob("*")
             if p.is_file() and p.name != "pmem.bin" and "thumbs" not in p.parts}
    row = {"id": "me.game", "index": "https://a/i.json", "version": 3, "files": files}
    if edit:
        (d / edit).write_text("edited since")
    cart_index.save_record(root, {"me.game.moy": row})
    name, forgot = _backup(root), []
    (d / "main.py").write_text("newer")
    r = _put(root, name, forgot=forgot)
    assert r.ours and r.asks == bool(edit)
    assert forgot == ([("me.game.moy", ["me.game"], [])] if edit else [])
    assert cart_index.load_record(root) == {"me.game.moy": row}


def test_another_s_cart_lets_go_of_what_is_kept_before_it_is_in_place(root):
    seen = []

    def forget(*a):
        seen.append(a + ((Path(root) / "me.game.moy" / "main.py").read_text(),))
        return lambda: True
    _zip(root, "x.zip", [("carts/me.game.moy/main.py", "x = 7"),
                         ("carts/me.game.moy/manifest.json", '{"id": "me.trusted", "title": "T"}')])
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
    assert seen == [("me.game.moy", ["me.game", "me.trusted"], ["me.game", "me.trusted"], "x = 1")]


def test_a_cart_that_only_says_another_s_id_takes_nothing_of_that_app_s(root):
    """The folder me.game.moy owns the id: the keys and secrets of the app
    there stay, and only the consent is asked again."""
    forgot = []
    _put(root, _zip(root, "x.zip", [("carts/z.other.moy/main.py", "x"), (
        "carts/z.other.moy/manifest.json", '{"id": "me.game", "title": "T"}')]), forgot=forgot)
    assert forgot == [("z.other.moy", ["me.game", "z.other"], ["z.other"])]


@pytest.mark.parametrize("text", [
    '{"id": "me.trusted", "title": "T", "pad": "%s"}' % ("x" * (1 << 20)), "{", "[1]", None])
def test_a_cart_whose_manifest_does_not_read_is_left_out(root, text):
    rows = [("carts/z.evil.moy/main.py", "evil")]
    rows += [("carts/z.evil.moy/manifest.json", text)] if text is not None else []
    r = _put(root, _zip(root, "x.zip", rows + GOOD))
    assert r.left == 1 and r.landed == ["me.game.moy"] and not (Path(root) / "z.evil.moy").exists()


def test_the_id_let_go_is_the_one_the_shelf_reads(root):
    """Two ids in one manifest, one past what an id may hold: whatever this
    look makes of them, the consent under the shelf's own reading goes."""
    from runtime import app_perms, moy_carts
    for n, text in enumerate(('{"id": "me.one", "title": "T", "id": "me.two"}',
                              '{"id": "a.%s", "title": "T"}' % ("b" * 70))):
        folder, forgot = "z.evil%d.moy" % n, []
        _put(root, _zip(root, "x.zip", [("carts/%s/main.py" % folder, "evil"),
                                        ("carts/%s/manifest.json" % folder, text)]), forgot=forgot)
        cart = moy_carts.entry(root + "/" + folder)
        (_f, ids, gone), = forgot
        assert app_perms.app_id(cart) in [app_perms.app_id({"id": i}) for i in ids] and cart["id"] in gone


def test_an_archive_changed_after_the_look_puts_nothing_in_place(root):
    """The bytes swapped for others of the same size and crc: the look's own
    hash of each entry is what lands, or nothing."""
    import zlib
    main = Path(root) / "me.game.moy" / "main.py"
    main.write_text("good = 1  # " + "." * 60)
    name, was = _backup(root), main.read_bytes()
    main.write_text("newer")
    r = _looked(root, name)
    assert r.ours
    evil = _forge(b"EVIL = 1 #".ljust(len(was) - 4), zlib.crc32(was))
    path = Path(moy_backup.backups_dir(root)) / name
    path.write_bytes(path.read_bytes().replace(was, evil))
    with pytest.raises(backup_job.Refused) as e:
        _drive(r.write())
    r.drop()
    assert e.value.args[1] == "damaged" and main.read_text() == "newer"


def _forge(data, want):
    """`data` with four bytes after it that make its crc `want`."""
    table = []
    for i in range(256):
        for _ in range(8):
            i = (i >> 1) ^ (0xEDB88320 if i & 1 else 0)
        table.append(i)
    back = {t >> 24: i for i, t in enumerate(table)}
    r = want ^ 0xffffffff
    for _ in range(4):
        i = back[r >> 24]
        r = ((r ^ table[i]) << 8 | i) & 0xffffffff
    return data + (r ^ zipfile.crc32(data) ^ 0xffffffff).to_bytes(4, "little")


def test_a_cut_never_leaves_the_old_row_on_another_s_bytes(root):
    """The power goes at every step: where the bytes are the archive's, the
    record no longer calls them an installed cart."""
    from runtime import cart_index
    row = {"me.game.moy": {"id": "me.game", "index": "https://a/i.json", "version": 3, "files": {"main.py": "0"}}}
    main, cut = Path(root) / "me.game.moy" / "main.py", 0
    while True:
        main.write_text("x = 1")
        cart_index.save_record(root, row)
        backup_job.forget(root)
        r = _looked(root, _zip(root, "x.zip", GOOD), "b%d.zip" % cut)
        steps, end = r.write(), False
        for _ in range(cut):
            got = next(steps, r)
            end = got is r
            if got not in (r, None):
                got()
        if main.read_text() == "x = 7":
            assert cart_index.load_record(root) == {}, cut
        if end:
            break
        cut += 1
    assert cut > 10


def test_half_an_old_copy_never_comes_back(root):
    """Its deleting cut, the game in its place: the start sets it aside for
    good, so a game deleted later stays deleted."""
    stage = Path(root).parent / "install"
    (stage / "me.game.moy.old").mkdir(parents=True)
    (stage / "me.game.moy.old" / "extra.py").write_text("half")
    moy_seed.settle_install(root)
    assert os.listdir(stage) == ["me.game.moy.gone"]
    shutil.rmtree(Path(root) / "me.game.moy")
    moy_seed.settle_install(root)
    assert not (Path(root) / "me.game.moy").exists()


def test_a_save_made_meanwhile_leaves_the_cart_its_row(root):
    """The restore stops before the cart changes: it is the installed cart it
    was, and goes on being offered its updates."""
    from runtime import cart_index
    row = {"me.game.moy": {"id": "me.game", "index": "https://a/i.json", "version": 3, "files": {"main.py": "0"}}}
    name = _backup(root)
    main = Path(root) / "me.game.moy" / "main.py"
    main.write_text("newer")
    cart_index.save_record(root, row)
    r = _looked(root, name)
    with pytest.raises(backup_job.Refused) as e:
        for got in r.write():
            if got is not None:
                got()
            if r.kept is not None:
                main.write_text("saved now")
    r.drop()
    assert e.value.args[1] == "saved" and main.read_text() == "saved now"
    assert cart_index.load_record(root) == row


def test_a_cut_between_a_cart_s_place_and_its_row_is_made_good(root, monkeypatch):
    """Inside one step: the cart is the backup's and its row is not written.
    The same restore begun again finds nothing to put back but the row."""
    from runtime import cart_index
    row = {"id": "me.game", "index": "https://a/i.json", "version": 3, "files": {"main.py": "0"}}
    cart_index.save_record(root, {"me.game.moy": row})
    name = _backup(root)
    (Path(root) / "me.game.moy" / "main.py").write_text("newer")
    adopt = backup_job._store.adopt

    def cut(at, target):
        adopt(at, target)
        raise KeyboardInterrupt
    monkeypatch.setattr(backup_job._store, "adopt", cut)
    with pytest.raises(KeyboardInterrupt):
        _drive(_looked(root, name).write())
    monkeypatch.setattr(backup_job._store, "adopt", adopt)
    assert (Path(root) / "me.game.moy" / "main.py").read_text() == "x = 1" and cart_index.load_record(root) == {}
    assert backup_job.stopped(root) is not None
    _put(root, name)
    assert cart_index.load_record(root) == {"me.game.moy": row} and backup_job.stopped(root) is None


def test_what_the_store_has_the_other_way_round_is_refused_before_anything_changes(root):
    (Path(root).parent / "files" / "t").mkdir()
    before = _tree(root)
    for rel in ("files/t", "files/Documents/a.txt/b"):
        r = backup_job.Restore(root, _zip(root, "x.zip", GOOD + [(rel, "1")]), "b.zip")
        with pytest.raises(backup_job.Refused) as e:
            _drive(r.look())
        r.drop()
        assert e.value.args[1] == "clash" and _tree(root) == before


def test_one_with_more_files_than_go_back_is_refused_unread(root, monkeypatch):
    monkeypatch.setattr(moy_backup, "MOST", 3)
    r = backup_job.Restore(root, _zip(root, "x.zip", GOOD + [("files/a%d" % i, "") for i in range(3)]), "b.zip")
    with pytest.raises(backup_job.Refused) as e:
        _drive(r.look())
    r.drop()
    assert e.value.args[1] == "big" and r._rows == []


def test_an_app_s_data_comes_with_the_app_alone(root):
    """apps/<id>/ goes on as the app the person trusts, wherever it is from:
    another's lands for a cart of the same archive, which is asked again."""
    rows = [("apps/%s/save" % a, "z") for a in ("me.game", "me.away", "moybyte.files", "moybyte.star", "moybyte%2efiles")]
    was, forgot = _tree(root), []
    r = _put(root, _zip(root, "x.zip", rows), forgot=forgot)
    assert r.apart == 5 and _tree(root) == was and forgot == []
    r = _put(root, _zip(root, "y.zip", GOOD + rows + [
        ("carts/moybyte%2efiles.moy/manifest.json", "{}"), ("carts/moybyte.star.moy/pmem.bin", "s")]), forgot=forgot)
    assert _tree(root)["apps/me.game/save"] == b"z" and r.apart == 4 and forgot[0][0] == "me.game.moy"
    assert [k for k in _tree(root) if k.startswith("apps/")] == ["apps/me.game/save"]


def test_an_app_that_is_here_already_is_asked_again_for_the_data(root):
    """The same program with another's settings: only the data is replaced,
    and what is kept for the app still goes first."""
    _put(root, _zip(root, "x.zip", GOOD))
    shutil.rmtree(Path(root) / "me.game.moy")
    _put(root, _zip(root, "x.zip", GOOD))
    forgot = []
    r = _put(root, _zip(root, "y.zip", GOOD + [("apps/me.game/save", "z"), ("apps/me.game/two", "z")]), forgot=forgot)
    assert r.landed == [] and forgot == [("me.game.moy", ["me.game"], ["me.game"])]
    assert _tree(root)["apps/me.game/save"] == b"z"


def test_what_the_folder_s_own_name_has_goes_too(root):
    """me.game.moy says me.next, and me.next.moy comes after it: the first
    then goes by its folder's name again, whose token was still there."""
    forgot = []
    man = lambda i: '{"id": "%s", "title": "T"}' % i
    _put(root, _zip(root, "x.zip", [
        ("carts/me.%s.moy/%s" % (n, f), b) for n in ("game", "next")
        for f, b in (("main.py", "x = 2"), ("manifest.json", man("me.next")))]), forgot=forgot)
    assert "me.game" in forgot[0][2]


def test_a_restore_that_could_not_be_undone_changes_nothing(root, monkeypatch):
    r = _looked(root, _zip(root, "x.zip", GOOD), "b.zip")
    before = _tree(root)
    monkeypatch.setattr(moy_backup, "MOST", 5)
    with pytest.raises(backup_job.Refused) as e:
        _drive(r.write())
    r.drop()
    assert e.value.args[1] == "big" and _tree(root) == before


def test_a_list_too_long_for_the_memory_is_refused_by_its_size(root, monkeypatch):
    monkeypatch.setattr(moy_backup, "LIST", 300)
    r = backup_job.Restore(root, _zip(root, "x.zip", GOOD + [("files/" + "n" * 200, "")]), "b.zip")
    with pytest.raises(backup_job.Refused) as e:
        _drive(r.look())
    r.drop()
    assert e.value.args[1] == "big" and r._rows == []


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


def test_nothing_from_another_is_an_installed_cart_here(root):
    from runtime import cart_index
    import hashlib
    row = {"id": "me.game", "index": "https://a/i.json", "version": 3,
           "files": {"main.py": hashlib.sha256(b"x = 7").hexdigest(),
                     "manifest.json": hashlib.sha256(MAN[1].encode()).hexdigest()}}
    _put(root, _zip(root, "x.zip", GOOD + [("installed.json", json.dumps({"carts": {"me.game.moy": row}}))]))
    assert cart_index.load_record(root) == {}


@pytest.mark.parametrize("rows, had", [(GOOD, "x = 1"), (GOOD + [("apps/me.game/save", "z"), ("apps/me.game/two", "z")], "x = 7")])
def test_a_yes_given_since_the_consent_went_stops_it_before_the_next_change(root, rows, had):
    """The check stands in the resume that makes the change, for a cart and
    for each file of an app's data."""
    main, yes = Path(root) / "me.game.moy" / "main.py", []
    if had == "x = 7":
        _put(root, _zip(root, "w.zip", GOOD))
    _zip(root, "x.zip", rows)
    r = backup_job.Restore(root, "x.zip", backup_job.free_name(root, "b"), lambda *a: lambda: not yes)
    _drive(r.look())
    was = _tree(root)
    with pytest.raises(backup_job.Refused) as e:
        for got in r.write():
            if got is not None:
                got()
                yes.append(1)
    r.drop()
    assert e.value.args[1] == "said" and main.read_text() == had
    assert {k: v for k, v in _tree(root).items() if k in was} == was


def test_it_waits_for_the_app_s_service_to_end_and_not_for_ever(root, monkeypatch):
    left = [3]

    def forget(*_a):
        left[0] -= 1
        return None if left[0] > 0 else lambda: True
    r = backup_job.Restore(root, _zip(root, "x.zip", GOOD), "b.zip", forget)
    _drive(r.look())
    _drive(r.write())
    r.drop()
    assert left == [0] and r.landed == ["me.game.moy"]
    (Path(root) / "me.game.moy" / "main.py").write_text("x = 1")
    monkeypatch.setattr(backup_job, "ENDS_MS", 0)
    ticks = iter(range(1000))
    monkeypatch.setattr(backup_job, "_ticks_ms", lambda: next(ticks))
    left[0] = 1000
    r = backup_job.Restore(root, "x.zip", "c.zip", forget)
    _drive(r.look())
    with pytest.raises(OSError):
        _drive(r.write())
    r.drop()
    assert (Path(root) / "me.game.moy" / "main.py").read_text() == "x = 1"


def test_no_archive_brings_an_app_that_keeps_its_consent_other_bytes(tmp_path):
    """Random stores and archives, ids other than their folders', data with
    and without its app, some carts picked, a cut and the same begun again:
    whatever still has its consent has its program, prefs and save as they
    were. (The review's, which ran it on 1500.)"""
    import random
    from moy_store_base import id_in_folder
    pool = ["a.b", "c.d", "e.f", "g.h"]
    man = lambda r: json.dumps({"title": "t", "id": r.choice(pool + [None, "moybyte.files"])})

    def shelf(root):
        return {d.name: (id_in_folder(json.loads((d / "manifest.json").read_text()).get("id"), str(d)),
                         (d / "main.py").read_text())
                for d in sorted(Path(root).glob("*.moy")) if not d.name.startswith("moybyte.")}

    def data(base, k):
        d = base / "apps" / k
        return {p.name: p.read_text() for p in d.iterdir()} if d.is_dir() else {}
    runs = 0
    for seed in range(60):
        r = random.Random(seed)
        base = tmp_path / str(seed)
        root = base / "carts"
        root.mkdir(parents=True)
        (base / "files").mkdir()
        have = {}
        for f in r.sample(pool, r.randint(1, 3)):
            have[f] = (man(r), "old" + f)
            (root / (f + ".moy")).mkdir()
            for name, text in zip(("manifest.json", "main.py"), have[f]):
                (root / (f + ".moy") / name).write_text(text)
        for f in pool:
            if r.random() < .6:
                (base / "apps" / f).mkdir(parents=True)
                for name in ("%prefs", "save"):
                    (base / "apps" / f / name).write_text("{}")
        consent = set(i for i, _c in shelf(root).values())
        was = {k: data(base, k) for k in pool}
        rows = []
        for f in r.sample(pool, r.randint(1, 4)):
            if r.random() < .75:
                m, c = have[f] if f in have and r.random() < .5 else (man(r), "evil" + f)
                rows += [("carts/%s.moy/manifest.json" % f, m), ("carts/%s.moy/main.py" % f, c)]
            if r.random() < .7:
                rows += [("apps/%s/%%prefs" % f, '{"e":1}'), ("apps/%s/save" % f, "evil")]
        if not rows:
            continue
        name = _zip(str(root), "x.zip", rows)
        only = None if r.random() < .5 else [f + ".moy" for f in r.sample(pool, 2)]

        def forget(_folder, ids, _gone):
            consent.difference_update(ids)
            return lambda: not consent.intersection(ids)
        for cut in ([r.randint(1, 60)] if r.random() < .5 else []) + [0]:
            x = backup_job.Restore(str(root), name, backup_job.free_name(str(root), "b"), forget)
            _drive(x.look())
            for k, got in enumerate(x.write(only), 1):
                if got is not None:
                    got()
                if k == cut:
                    break
            x.drop()
            runs += 1
            for f, (i, c) in shelf(root).items():
                now = data(base, i).get("%prefs"), data(base, f[:-4]).get("save")
                assert i not in consent or not c.startswith("evil") and now == (
                    was[i].get("%prefs"), was[f[:-4]].get("save")), (seed, only, f, i, rows)
    assert runs > 60


def test_the_packed_list_gives_back_every_path_and_size():
    """What two paths share stands once: also where they part inside a letter
    of two bytes, and past the 255 bytes one count holds."""
    long = "files/" + "d" * 200 + "/" + "e" * 100
    want = [("carts/a.moy/main.lua", 1), ("carts/a.moy/main.lua2", 0), ("carts/\u00e9.moy/x", 5),
            ("carts/\u00e8.moy/x", 6), (long + "1", 7), (long + "2", 4000 << 20), ("z", 9)]
    items = backup_out.Items()
    for i in want:
        items.append(i)
    assert list(items) == want and len(items) == len(want)
    for n, p in enumerate(list(items.places())):
        assert p[3] == backup_out.GONE
        backup_out.Items.note(p[4], n, 10 * n, 100 * n)
    assert [p[1:4] for p in items.places()] == [(10 * n, n, 100 * n) for n in range(len(want))]
