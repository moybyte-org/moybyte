"""tests/glass_leftovers.py: which folders of a store a suite may take off as
an earlier suite's, and that no cart of the owner's is ever one."""

import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glass_leftovers as gl  # noqa: E402
import on_glass  # noqa: E402
from test_on_glass_fixture import TDECK, _install  # noqa: E402

KNOWN = gl.fixtures()
LUA = "moybyte.brick_siege_lua.moy"


def test_the_fixtures_are_the_carts_no_image_carries():
    assert {LUA, "stuck_lua.moy"} | set(gl.REAL) <= KNOWN
    assert "moybyte.brick_siege.moy" not in KNOWN, "an image installs it"
    assert "local.my_game.moy" not in KNOWN, "a trial store's cart, named as a person's"


def test_a_fixture_goes_only_by_a_killed_session_s_list():
    assert gl.sort_out([LUA], ()) == ([], [LUA]), "left on the board to try"
    assert gl.sort_out([LUA], (), since=[LUA]) == ([], [LUA])
    assert gl.sort_out([LUA], (), since=["doom.moy"]) == ([LUA], [])
    assert gl.sort_out([LUA], (LUA,), since=[]) == ([], []), "an install is the owner's"


def test_an_edited_one_stays_under_any_name_and_is_told():
    names = [LUA, gl.BENCH[0]]
    assert gl.sort_out(names, (), since=[], edited=names) == ([], sorted(names))
    assert not [f for f in KNOWN | set(gl.BENCH) if f.startswith("local.")]


def test_a_cart_nobody_knows_stays_and_is_not_named():
    assert gl.sort_out(["doom.moy", "local.my_game.moy", "zbench.mine.moy"], (),
                       since=()) == ([], [])


@pytest.mark.parametrize("folder", gl.REAL)
def test_a_fixture_a_person_can_install_never_goes(folder):
    for since in (None, [folder], ["doom.moy"]):
        assert gl.sort_out([folder], (), since=since) == ([], [folder])


def test_every_bench_cart_of_the_web_suite_is_known():
    from glass import test_web as web
    src = (gl.ROOT / "tests" / "glass" / "test_web.py").read_text(encoding="utf-8")
    stems = set(re.findall(r'_bench_cart\(\s*tmp_path, "(\w+)"', src))
    stems |= set(re.findall(r'_across\(zero, ssh, tmp_path, "(\w+)"', src))
    named = {n for n in re.findall(r'"(zbench\.[^"]*\.moy)"', src) if n != "zbench.%s.moy"}
    assert named == {web.BACKUP_CART, web.MANY}, "a name made another way"
    made = {"zbench.%s.moy" % s for s in stems} | {web.BACKUP_CART}
    made |= {web.MANY % k for k in range(web.MANIES)}
    assert gl.BENCH == tuple(sorted(made))
    assert gl.sort_out([gl.BENCH[0]], ()) == ([gl.BENCH[0]], [])


def test_a_session_takes_the_leftovers_off_before_it_records_the_store(monkeypatch, capsys):
    _install(monkeypatch, attach_only=True,
             store=("doom.moy", LUA, "partypack.moy", "stuck_lua.moy", gl.BENCH[0]),
             marked=("stuck_lua.moy",))
    with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
        assert b.store_before == ["doom.moy", LUA, "partypack.moy"]
    assert b.deleted == ["stuck_lua.moy", gl.BENCH[0]]
    said = capsys.readouterr().out
    assert "at the opening, taken off: stuck_lua.moy, " + gl.BENCH[0] in said
    assert "not ours to take off: %s, partypack.moy" % LUA in said


class Store:
    """A Zero's store as `_take_leftovers` drives it (zero_glass.Repl)."""

    def __init__(self, files):
        self.files = dict(files)

    def read(self, path):
        return self.files.get(path)

    services = {}

    def eval(self, expr):
        assert "service_run" in expr
        return dict(self.services)

    def remove(self, path):
        self.files = {p: d for p, d in self.files.items()
                      if p != path and not p.startswith(path + "/")}

    def tree(self, root):
        out = {}
        for p, d in self.files.items():
            out[p] = len(d)
            while p.count("/") > root.count("/") + 1:
                p = p.rsplit("/", 1)[0]
                out[p] = -1
        return out


def _manifest(folder):
    return next(p for p in list((gl.ROOT / "tests" / "fixtures").rglob(folder + "/manifest.json"))
                + [gl.ROOT / "system_carts" / folder / "manifest.json"]
                if p.is_file()).read_bytes()


@pytest.mark.parametrize("killed", [False, True])
def test_a_zero_s_suite_takes_off_what_a_killed_one_left(killed, capsys):
    from glass import test_web as web
    carts = web.CARTS + "/"
    keys = web.STORE + "/system/keys/"
    files = {carts + f + "/manifest.json": _manifest(f) for f in (LUA, "partypack.moy")}
    files.update({carts + "doom.moy/manifest.json": b"{}", keys + "moymesh/node": b"k",
                  keys + "doom/k": b"k", keys + LUA[:-4] + "/k": b"k"})
    if killed:
        files[web.FOUND] = json.dumps([web.CARTS, carts + "doom.moy"]).encode()
    r = Store(files)
    web._take_leftovers(r)
    gone = {web.FOUND, carts + LUA + "/manifest.json", keys + LUA[:-4] + "/k"} if killed else set()
    assert set(r.files) == set(files) - gone, "a mesh cart's node key is nobody's leftover"
    assert LUA in capsys.readouterr().out


def test_a_zero_s_suite_leaves_what_a_person_made_or_edited_beside_it():
    from types import SimpleNamespace
    from glass import test_web as web
    carts = web.CARTS + "/"
    files = {carts + LUA + "/manifest.json": _manifest(LUA), carts + LUA + "/journal/journal.jsonl": b"{}",
             web.FOUND: json.dumps([web.CARTS]).encode()}
    r = Store(files)
    web._take_leftovers(r)
    assert set(r.files) == set(files) - {web.FOUND}, "a page's edits are in the journal"
    r.run = lambda _src: ""
    z = SimpleNamespace(name="zero", kept={}, benched=set(), edited={}, before_files={}, before_services={},
                        before_tree=r.tree(web.STORE), before_carts={}, made={carts + "local.new_cart.moy"})
    r.files[web.FOUND] = web._found(z)
    for f in ("local.new_cart.moy", "local.theirs.moy", "zbench.files.moy"):
        r.files[carts + f + "/main.py"] = b"x"
    left = web._give_back(z, r)
    assert {p for p, _size in left} == {carts + "local.theirs.moy", carts + "local.theirs.moy/main.py"}


@pytest.mark.parametrize("version, benched", [(7, True), (8, False)])
def test_a_cart_of_the_owner_s_comes_out_of_a_suite_as_it_was_or_as_it_was_released(version, benched):
    """Installed again at its version it is the start's copy; at a newer one the release's, and
    never with a check's hand in it."""
    from types import SimpleNamespace
    from glass import test_web as web
    folder = web.CARTS + "/moymesh.moy"
    man = folder + "/manifest.json"

    def manifest(v, *perms):
        return json.dumps({"id": "moymesh", "version": v, "moybyte": {"permissions": perms}}).encode()
    own, release = manifest(7, "lora", "own"), manifest(version, "lora", "autostart")
    r = Store({man: own, folder + "/main.lua": b"own"})
    r.run, r.mkdirs = (lambda _src: ""), (lambda _path: None)
    r.write = lambda p, data: r.files.__setitem__(p, data)
    z = SimpleNamespace(name="zero", kept={}, benched=set(), edited={}, before_files={}, before_services={},
                        before_tree=r.tree(web.STORE), before_carts=web._manifests(r, [man]))
    r.write(web.FOUND, web._found(z))
    web._bench_over(z, r, folder)
    r.files.update({man: release, folder + "/main.lua": b"release"})
    if not benched:                     # the Get Carts test's, of a newer install
        z.benched.discard(folder)
    z.edited[man] = release             # the radio test's, which takes `autostart` out
    r.write(man, manifest(version, "lora"))
    assert web._give_back(z, r) == []
    assert (r.read(man), r.read(folder + "/main.lua")) == ((own, b"own") if benched else (release, b"release"))


@pytest.mark.parametrize("was, now, put", [
    ({}, {"moymesh": True}, [("moymesh", None)]),
    ({"moymesh": True, "a": False}, {"b": True}, [("a", False), ("b", None), ("moymesh", True)]),
    ({"moymesh": True}, {"moymesh": True}, [])])
def test_a_service_a_killed_suite_switched_is_put_back(was, now, put, monkeypatch):
    from glass import test_web as web
    said = []
    monkeypatch.setattr(web, "_service_switch", lambda r, app, on: said.append((app, on)))
    r = Store({web.FOUND: json.dumps({"paths": [], "service_run": was}).encode()})
    r.services = now
    web._take_leftovers(r)
    assert said == put and web.FOUND not in r.files
    r = Store({})                       # the last one closed: the switches are the owner's
    r.services = now
    web._take_leftovers(r)
    assert said == put


@pytest.mark.parametrize("kept, now, starts", [
    (None, "landscape", False), ("portrait", "landscape", True), ("portrait", "portrait", False)])
def test_a_screen_a_killed_suite_turned_is_turned_back(kept, now, starts):
    import on_glass

    class System(dict):
        set = dict.__setitem__
        delete = dict.pop
        flushed = 0

        def flush(self):
            self.flushed += 1

    class Ws:
        system = System({} if kept is None else {on_glass.SCREEN: kept})
        way = [now]

        class toggles:
            screen = staticmethod(lambda: (0, Ws.way[0]))
            set_screen = staticmethod(lambda name: Ws.way.__setitem__(0, name))
        with_sd = staticmethod(lambda fn: fn())

    class Board:
        def pyval(self, text, timeout=0, strict=False):
            return eval(text, {"ws": Ws})

    assert on_glass.give_screen_back(Board()) is starts
    assert Ws.way == [kept or now] and not Ws.system
    assert Ws.system.flushed == (kept is not None)
    on_glass.keep_screen(Board(), "portrait")
    assert Ws.system == {on_glass.SCREEN: "portrait"}
