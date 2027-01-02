"""A file the power cut in the middle of its save (half of it on the card, its
backup and the store's marker whole) reads whole at the next start, whatever
writes and reads it, and also when another file was read and saved first."""
import json

import pytest

from runtime import moy_carts, moy_docs, moy_fs, moy_ufiles_binding

BIG = {"k%d" % i: "v%d" % i for i in range(40)}
TEXT = "hello " * 60


def _cart(root):
    return moy_carts.create("One", root, src="print(1)\n" * 30, cfg=dict(BIG))


def _at(root, name):
    return root + "/local.one.moy/" + name


def _config(root):
    cart = _cart(root)
    moy_carts.save_config(cart)
    return _at(root, "config.json")


def _map(root):
    moy_carts.save_map(_cart(root), "MAP 1 1\n" + "00" * 200)
    return _at(root, "map.moymap")


def _sprites(root):
    moy_carts.save_sprites(_cart(root), ("1" * 128 + "\n") * 8)
    return _at(root, "sprites.moygfx")


def _scene(root):
    cart = _cart(root)
    for n in (1, 4):                # the first save of a scene writes the manifest after it
        moy_carts.save_scene(cart, "a", json.dumps([{"tag": "hero", "tile": 1, "x": 3, "y": 4}] * n))
    return _at(root, "scenes/a.moyscene")


def _sounds(root):
    moy_carts.save_sounds(_cart(root), {"sfx": [{"speed": 8, "steps": [[60, 1, 3]] * 30}], "music": []})
    return _at(root, "sounds.json")


def _manifest(root):
    _cart(root)
    moy_carts.set_editor(root + "/local.one.moy", "junior")
    return _at(root, "manifest.json")


def _files():
    return moy_ufiles_binding.binding()


def _document(root):
    _files().save_file("docs", "a", TEXT, root)
    return None


def _clipboard(root):
    _files().save_copy(TEXT, root)
    return None


def _prefs(root):
    moy_docs.save_prefs_file("notes", json.dumps(BIG), root)
    return moy_docs.prefs_path("notes", root)


def _settings(root):
    moy_docs.save_system(dict(BIG), root)
    return moy_docs.system_store_path(root)


def _loaded(root):
    return moy_carts.load(root + "/local.one.moy")


WRITERS = {
    "config": (_config, lambda r: _loaded(r)["cfg"]),
    "map": (_map, lambda r: moy_carts.load_map(r + "/local.one.moy")),
    "sprites": (_sprites, lambda r: _loaded(r)["sprites"]),
    "scene": (_scene, lambda r: moy_carts.load_scene(r + "/local.one.moy", "a")),
    "sounds": (_sounds, lambda r: _loaded(r)["sounds"]),
    "manifest": (_manifest, lambda r: _loaded(r)["title"]),
    "a document": (_document, lambda r: _files().load_file("docs", "a", r)),
    "the clipboard": (_clipboard, lambda r: _files().load_copy(r)),
    "an app's prefs": (_prefs, lambda r: repr(moy_docs.load_prefs(r))),
    "settings": (_settings, lambda r: moy_docs.load_system(r)),
}


def _start(root):
    """The store as a start of the console finds it: nothing of it in RAM."""
    moy_ufiles_binding.library().moy_fs_roots_clear()
    moy_carts.ensure_dirs(root)


@pytest.mark.parametrize("first", ["read at once", "another file saved first"])
@pytest.mark.parametrize("what", list(WRITERS))
def test_a_save_the_power_cut_reads_whole(tmp_path, what, first):
    write, read = WRITERS[what]
    root = str(tmp_path / "moybyte" / "carts").replace("\\", "/")
    _start(root)
    third = str(tmp_path / "moybyte" / "third")
    moy_fs._write(third, "third")
    path = write(root)
    marked = (tmp_path / "moybyte" / ".publish").read_text().split(" ", 3)[3].strip()
    assert path in (None, marked), "the last save is not the one this tears"
    was = read(root)
    with open(marked, "rb") as f:
        whole = f.read()
    with open(marked, "wb") as f:
        f.write(whole[:len(whole) // 2])
    _start(root)
    if first != "read at once":
        assert moy_fs._read_recover(third) == "third"
        moy_fs._write_atomic(third, "more")
    assert read(root) == was


@pytest.mark.parametrize("n", [4, 12, 20])
def test_a_first_save_cut_in_its_backup_s_stamp_makes_no_file(tmp_path, n):
    """Nothing of it is there but the start of the backup's own first line,
    which is no file's text."""
    root = str(tmp_path / "moybyte" / "carts").replace("\\", "/")
    _start(root)
    path = root + "/map.moymap"
    moy_fs._write_atomic(path, TEXT)
    with open(root + "/.map.moymap.moybak", "rb") as f:
        stub = f.read()[:n]
    (tmp_path / "moybyte" / "carts" / "map.moymap").unlink()
    (tmp_path / "moybyte" / ".publish").unlink()
    with open(root + "/.map.moymap.moybak", "wb") as f:
        f.write(stub)
    _start(root)
    with pytest.raises(OSError):
        print(repr(moy_fs._read_recover(path)))
    assert not moy_fs._exists(path)
