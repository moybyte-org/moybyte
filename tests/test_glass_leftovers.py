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
import push_cart  # noqa: E402 -- on the path on_glass puts tools/ on
from test_on_glass_fixture import TDECK, _install  # noqa: E402

KNOWN = gl.fixtures()
LUA = "moybyte.brick_siege_lua.moy"


def _sha(folder):
    return sorted(KNOWN[folder])[0]


def test_the_fixtures_are_the_carts_no_image_carries():
    assert {LUA, "stuck_lua.moy"} | set(gl.REAL) <= set(KNOWN)
    assert "moybyte.brick_siege.moy" not in KNOWN, "an image installs it"
    assert "local.my_game.moy" not in KNOWN, "a trial store's cart, named as a person's"


def test_a_fixture_goes_by_its_name_and_its_bytes():
    assert gl.sort_out({LUA: _sha(LUA)}, ()) == ([LUA], [])
    assert gl.sort_out({LUA: "0" * 12}, ()) == ([], [LUA]), "an edited copy is somebody's"
    assert gl.sort_out({LUA: _sha(LUA)}, (LUA,)) == ([], []), "an install is the owner's"


def test_a_cart_nobody_knows_stays_and_is_not_named():
    found = {"doom.moy": "1" * 12, "local.my_game.moy": "2" * 12, "zbench.mine.moy": None}
    assert gl.sort_out(found, (), since=()) == ([], [])


@pytest.mark.parametrize("folder", gl.REAL)
def test_a_fixture_a_person_can_install_goes_only_by_the_list(folder):
    found = {folder: _sha(folder)}
    assert gl.sort_out(found, ()) == ([], [folder])
    assert gl.sort_out(found, (), since=[folder]) == ([], [folder])
    assert gl.sort_out(found, (), since=["doom.moy"]) == ([folder], [])


def test_every_bench_cart_of_the_web_suite_is_known():
    src = (gl.ROOT / "tests" / "glass" / "test_web.py").read_text(encoding="utf-8")
    stems = set(re.findall(r'_bench_cart\(\s*tmp_path, "(\w+)"', src))
    stems |= set(re.findall(r'_across\(zero, ssh, tmp_path, "(\w+)"', src))
    assert gl.BENCH == tuple(sorted("zbench.%s.moy" % s for s in stems))
    assert gl.sort_out({gl.BENCH[0]: None}, ()) == ([gl.BENCH[0]], [])


def test_the_digest_is_the_one_a_board_answers(tmp_path):
    scope = {"ws": object()}
    exec(push_cart.HELPERS, scope)
    (tmp_path / "manifest.json").write_bytes(b'{"id": "x"}')
    assert scope["_sha"](str(tmp_path / "manifest.json")) == gl.digest(b'{"id": "x"}')


def test_a_session_takes_the_leftovers_off_before_it_records_the_store(monkeypatch, capsys):
    _install(monkeypatch, attach_only=True,
             store=("doom.moy", LUA, "partypack.moy", "stuck_lua.moy"),
             manifests={LUA: _sha(LUA), "partypack.moy": _sha("partypack.moy"),
                        "stuck_lua.moy": "0" * 12})
    with on_glass.session("/dev/ttyACM2", board_dir=TDECK) as b:
        assert b.store_before == ["doom.moy", "partypack.moy", "stuck_lua.moy"]
    assert b.deleted == [LUA]
    said = capsys.readouterr().out
    assert "taken off the store: " + LUA in said
    assert "not ours to take off: partypack.moy, stuck_lua.moy" in said


class Store:
    """A Zero's store as `_take_leftovers` drives it (zero_glass.Repl)."""

    def __init__(self, files):
        self.files = dict(files)

    def read(self, path):
        return self.files.get(path)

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
                  keys + "doom/k": b"k"})
    if killed:
        files[web.FOUND] = json.dumps([web.CARTS, carts + "doom.moy"]).encode()
    r = Store(files)
    web._take_leftovers(r)
    left = {carts + "doom.moy/manifest.json", keys + "doom/k"}
    if not killed:
        left |= {carts + "partypack.moy/manifest.json", keys + "moymesh/node"}
    assert set(r.files) == left
    assert LUA in capsys.readouterr().out
