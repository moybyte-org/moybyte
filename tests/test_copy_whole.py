"""A cart's copy is whole or it is not there (`moy_cat_copy`): every error of
the store comes back out of it, what was begun goes, and who asked is told.
Keep both deletes the original behind the copy, so a file passed over in
silence is a person's work gone."""

import json
import os
from pathlib import Path

import pytest
from cart_store_fixtures import MemNet, Repo
from test_cart_store import BASE, _cart, _install, _session
from ws_helpers import build_ws

from runtime import cart_index as ci
from runtime import moy_catalogue

refuses = pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0,
                             reason="root reads every file")


def _installed(tmp_path):
    root = tmp_path / "moybyte" / "carts"
    root.mkdir(parents=True)
    root = str(root)
    repo = Repo(BASE)
    repo.add("dm", name="Dungeon", modules=(), extra={"level.txt": b"one"})
    assert _install(_cart(repo, "dm"), root, MemNet(repo.routes())).error is None
    repo.add("dm", version=2, name="Dungeon", modules=(), extra={"level.txt": b"two"})
    return root, _cart(repo, "dm"), MemNet(repo.routes())


def _keeping_both(root, cart, net):
    from test_pkg import Inst

    import pkg
    row = next(c for c in moy_catalogue.catalogue(root) if c["path"].endswith("dm.moy"))
    inst = Inst(root)
    inst.find = lambda folder: row
    job = ci.Install(cart, ci.plan(cart, "esp32s3", 2), net, root, _session, (),
                     copy=lambda: pkg.keep_copy(inst, "dm.moy"))
    while job.step():
        pass
    return job


@refuses
def test_keep_both_never_takes_the_old_copy_while_the_new_one_lacks_a_file_of_it(tmp_path):
    """Keep both, and one file of the person's copy does not copy (the card,
    or no memory): the update ends there, the game stays and no copy is left."""
    root, cart, net = _installed(tmp_path)
    mine = Path(root) / "dm.moy" / "level.txt"
    mine.write_bytes(b"MINE")
    assert _install(cart, root, net).error == ci.CHANGED
    mine.chmod(0)                       # the card's word for it: it does not read
    job = _keeping_both(root, cart, net)
    kept = [p for p in Path(root).rglob("level.txt") if p.stat().st_size == len(b"MINE")]
    assert kept, "the person's file is nowhere: %s" % sorted(
        str(p.relative_to(root)) for p in Path(root).rglob("*") if p.is_file())
    assert job.error == ci.NOT_UPDATED and not job.path and not job.took
    mine.chmod(0o644)
    assert mine.read_bytes() == b"MINE" and os.listdir(root) == ["dm.moy"]
    assert _keeping_both(root, cart, net).error is None         # asked again, it works
    assert mine.read_bytes() == b"two"
    assert (Path(root) / "local.dungeon_copy.moy" / "level.txt").read_bytes() == b"MINE"


# What a person can put in a cart's folder, in the places a copy reaches.
MINE = {"level.txt": b"one", "s": b"an s", "cursor.json": b"{}", "journal_notes.txt": b"notes",
        "images/a.txt": b"art", "data/deep/er/map.txt": b"down here"}


def _cart_with(root, runtime="python"):
    made = moy_catalogue.new(root)
    d = Path(made["path"])
    for name, data in MINE.items():
        (d / name).parent.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(data)
    man = json.loads((d / "manifest.json").read_text())
    man["moybyte"]["editor"] = "junior"
    if runtime == "wasm":
        man.update(runtime="wasm", main="main.wasm")
        (d / "main.wasm").write_bytes(b"\0asm\1\0\0\0" + b"m" * 9000)
    (d / "manifest.json").write_text(json.dumps(man))
    (d / "config.json").write_text('{"speed": 9}')
    return d


@pytest.mark.parametrize("runtime", ["python", "wasm"])
def test_a_copy_has_every_file_but_the_ones_left_out_on_purpose(tmp_path, runtime):
    root = str(tmp_path / "carts")
    os.makedirs(root)
    d = _cart_with(root, runtime)
    # the console's own, which a copy leaves out, and need not read
    left = ["pmem.bin", "thumbs/t", "journal/journal.jsonl", "a.tmp", ".level.txt.moybak",
            "images/.a.txt.moybak", "images/b.tmp"]
    for name in left:
        (d / name).parent.mkdir(exist_ok=True)
        (d / name).write_bytes(b"x")
        (d / name).chmod(0)
    made = Path(moy_catalogue.duplicate(moy_catalogue.handle(str(d)), root)["path"])
    for name, data in MINE.items():
        assert (made / name).read_bytes() == data, name
    assert not [name for name in left if (made / name).exists()]
    assert json.loads((made / "config.json").read_text())["speed"] == 9
    assert json.loads((made / "manifest.json").read_text())["moybyte"]["editor"] == "junior"


@refuses
@pytest.mark.parametrize("runtime", ["python", "wasm"])
@pytest.mark.parametrize("name", ["level.txt", "images/a.txt", "images", "data/deep/er/map.txt",
                                  "data/deep", "config.json", "manifest.json",
                                  "main"])
def test_a_copy_that_lacks_something_is_an_error_and_no_cart(tmp_path, name, runtime):
    """Duplicate and Make my own (`CartManager.dup`) say it didn't work, and
    leave the shelf and the store as they were."""
    ws = build_ws(tmp_path)
    root = str(ws.carts_root)
    d = _cart_with(root, runtime)
    ws.carts.rescan()
    target = next(c for c in ws.carts.all if c["path"] == str(d))
    if name == "main":
        name = target["main"]
    was, n = sorted(os.listdir(root)), len(ws.carts.all)
    mode = (d / name).stat().st_mode
    (d / name).chmod(0)
    try:
        assert ws.carts.dup(target) is None
    finally:
        (d / name).chmod(mode)
    assert ws.notice_up == ("Can't copy", "It didn't work. Try again.", "warn")
    assert sorted(os.listdir(root)) == was and len(ws.carts.all) == n
    stage = Path(root).parent / "install"
    assert not stage.is_dir() or not [p for p in stage.iterdir() if p.name.endswith(".new")]
    assert ws.carts.dup(target) is not None


def test_a_listed_file_that_is_not_there_to_open_is_an_error(tmp_path):
    """A damaged card answers "no such file" for one it lists, and nothing
    else writes a cart while the store copies it: a name that leads nowhere
    is no whole copy either."""
    root = str(tmp_path / "carts")
    os.makedirs(root)
    d = _cart_with(root)
    (d / "gone.txt").symlink_to(d / "nowhere")
    with pytest.raises(OSError):
        moy_catalogue.duplicate(moy_catalogue.handle(str(d)), root)
    assert os.listdir(root) == [d.name]


def test_folders_that_never_end_are_an_error(tmp_path):
    """A damaged card can hold a folder that has itself below it."""
    root = str(tmp_path / "carts")
    os.makedirs(root)
    d = _cart_with(root)
    (d / "round").symlink_to(d)
    with pytest.raises(OSError):
        moy_catalogue.duplicate(moy_catalogue.handle(str(d)), root)
    assert os.listdir(root) == [d.name]
