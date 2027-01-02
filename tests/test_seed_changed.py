"""A newer image's built-in is never written over one a person changed
(native/moy_store/moy_seed.h, moy_seed_changed): that one stays whole at its
version, its undo history with it, and every other is made new as ever, its
saves and settings kept. The power cut at every write is
tests/store_cuts/writers.py's ("a newer image, one game changed")."""

import json
import os
import sys
from pathlib import Path

import pytest
from cart_store_fixtures import MemNet, Repo
from test_cart_store import BASE, _cart, _install
from ws_helpers import build_ws

from runtime import cart_index as ci
from runtime import moy_carts, moy_catalogue, moy_journal, moy_seed

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

MINE = "mine = 1\n"


def _roster(version):
    return [{"title": "Hop", "type": "game", "version": version, "src": "v = %d\n" % version,
             "cfg": {"speed": version}, "edit": [], "sprites": "0" * (100 + version)}]


def _files(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _by_roster(root, version):
    moy_catalogue.seed(_roster(version), root, moy_catalogue.catalogue(root))


def _by_pack(root, version):
    moy_seed.seed_packed([moy_seed._pack(c) for c in _roster(version)], root)


def _by_folders(root, version):
    served = Path(root).parent / ("served%d" % version)
    if not served.exists():
        served.mkdir()
        moy_seed.seed_builtins(_roster(version), str(served))
    moy_seed.seed_folders(str(served), root, record=False)


def _journaled(name, text):
    def do(d):
        moy_journal.journal_base(str(d), [name])
        moy_carts._write_atomic(str(d / name), text)
        moy_journal.journal_append(str(d), name, text)
    return do


def _manifest(title=None, **ven):
    def do(d):
        man = json.loads((d / "manifest.json").read_text())
        man["title"] = title or man["title"]
        man["moybyte"].update(ven)
        moy_carts._write_atomic(str(d / "manifest.json"), json.dumps(man))
    return do


def _file(name, data=b"x"):
    def do(d):
        (d / name).parent.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(data)
    return do


CHANGED = {"code": _journaled("main.py", MINE), "art alone": _journaled("sprites.moygfx", "1" * 99),
           "blocks": _journaled("blocks.json", "{}"),
           "blocks with no history": _file("blocks.json", b'{"vars": [], "made": "0a1b2c"}'),
           "blocks owed": _file("blocks.json", b'{"vars": [], "owed": 1}'), "its name": _manifest(title="Hop Hop"),
           "out of Junior": _manifest(editor="grown"), "its own code": _manifest(graduated=True),
           "a theme not done": _file("theme.draft"), "a save under way": _file("journal/open.json"),
           "a save with no line yet": _file("journal/s/0001-main.py")}
NOT = {"nothing": lambda d: None, "a setting": _journaled("config.json", '{"speed": 9}'),
       "the console's": lambda d: [_file(n)(d) for n in ("thumbs/t", "cover.png", ".main.py.moybak")],
       "a seed's blocks": _file("blocks.json", b'{"vars": ["made"]}'),
       "opened in Junior": _manifest(editor="junior"), "its history empty": _file("journal/journal.jsonl", b"")}
WAYS = {"roster": _by_roster, "pack": _by_pack, "folders": _by_folders}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("what", CHANGED)
def test_a_changed_built_in_is_left_whole_at_its_version(tmp_path, what, way):
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    WAYS[way](root, 1)
    d = Path(root) / "moybyte.hop.moy"
    (d / "pmem.bin").write_bytes(b"saves")
    CHANGED[what](d)
    was = _files(d)
    for _start in range(2):
        WAYS[way](root, 2)
        assert _files(d) == was
    assert os.listdir(root) == [d.name]


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("what", NOT)
def test_an_unchanged_one_is_made_new_and_keeps_its_saves_and_settings(tmp_path, what, way):
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    WAYS[way](root, 1)
    d = Path(root) / "moybyte.hop.moy"
    (d / "pmem.bin").write_bytes(b"saves")
    NOT[what](d)
    cfg = (d / "config.json").read_bytes()
    WAYS[way](root, 2)
    assert (d / "main.py").read_text() == "v = 2\n" and moy_carts.load(str(d))["version"] == 2
    assert (d / "pmem.bin").read_bytes() == b"saves" and (d / "config.json").read_bytes() == cfg


def test_a_changed_one_whose_manifest_is_damaged_is_no_seed_the_power_cut(tmp_path):
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    _by_roster(root, 1)
    d = Path(root) / "moybyte.hop.moy"
    _journaled("main.py", MINE)(d)
    (d / "manifest.json").write_text("{")
    moy_carts._forget_bak(str(d / "manifest.json"))
    was = _files(d)
    for way in WAYS.values():
        way(root, 2)
        assert _files(d) == was


def test_a_start_inflates_no_seed_for_a_changed_one(tmp_path):
    """It is asked at every start, since its version stays behind."""
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    _by_roster(root, 1)
    _journaled("main.py", MINE)(Path(root) / "moybyte.hop.moy")
    have = {"moybyte.hop.moy": 1}
    assert moy_seed.seed_any([("Hop", 2, b"no seed")], root, have) == []


@pytest.mark.parametrize("edit", ["code", "paint", "setting"])
def test_what_the_editor_saves_is_what_the_next_image_sees(tmp_path, edit):
    """The Editor's own saves, not a journal made by hand, over a real game."""
    from runtime import host_app
    root = tmp_path / "carts"
    game = root / "moybyte.star_catcher.moy"
    ws = build_ws(tmp_path)
    ws.frame(1 / 30)
    ws.open_in_editor(next(c for c in ws.carts.all if c["path"] == str(game)))
    ws.frame(1 / 30)
    p = ws.run.project
    assert not p.read_only
    if edit == "code":
        p.commit_code(MINE + (game / "main.py").read_text(), "main.py")
    elif edit == "paint":
        ws.sheet.pset(3, 3, 9)
        p.commit_sprites()
    else:
        p.config["star_count"] = 2
        p.commit_config()
    for _ in range(60):
        ws.frame(1 / 30)
    man = json.loads((game / "manifest.json").read_text())
    now, man["version"] = man["version"], man["version"] - 1    # as the release before seeded it
    moy_carts._write_atomic(str(game / "manifest.json"), json.dumps(man))
    was = _files(game)
    host_app.build_workstation(str(root)).frame(1 / 30)         # the new image's first start
    if edit == "setting":
        assert json.loads((game / "manifest.json").read_text())["version"] == now
        assert json.loads((game / "config.json").read_text())["star_count"] == 2
    else:
        got = _files(game)
        assert {n: got[n] for n in was if "thumbs" not in n} == {
            n: b for n, b in was.items() if "thumbs" not in n}


@pytest.mark.parametrize("what", ["code", "blocks with no history"])
def test_the_one_left_behind_is_taken_new_from_get_carts(tmp_path, what):
    """Its update there says it has the person's own changes, by the signs the
    seed goes by; removed and got again, it is the new one."""
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    repo = Repo(BASE)
    repo.add("jet", version=2)
    cart = dict(_cart(repo, "jet"), official=True)
    assert _install(cart, root, MemNet(repo.routes())).error is None
    ci.save_record(root, {})                    # a seed's: no record of it
    d = Path(root) / cart["folder"]
    man = json.loads((d / "manifest.json").read_text())
    (d / "manifest.json").write_text(json.dumps(dict(man, version=1)))
    CHANGED[what](d)
    was = _files(d)
    at = ci.cart_state(cart, ci.plan(cart, "esp32s3", 2), None, True,
                       json.loads((d / "manifest.json").read_text()))
    assert at == "update"
    assert _install(cart, root, MemNet(repo.routes())).error == ci.CHANGED
    assert _files(d) == was
    ci.remove(root, cart["folder"])
    assert not d.exists()
    assert _install(cart, root, MemNet(repo.routes())).error is None
    assert not (d / "journal").exists() and not (d / "blocks.json").exists()
    assert ci.load_record(root)[cart["folder"]]["version"] == 2
