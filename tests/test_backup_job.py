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
