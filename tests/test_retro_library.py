"""Retro's list (experiments/retro_go/port/library.c) under the console that
opens what it picks: a game the player says no to leaves the list as it was,
and the next pick opens."""

import json
import os
import shutil
import types

import pytest

from runtime import game_boot, intents as I
from test_retro_leave import PORT, ROM, SOURCES, DT
from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce

TITLE = "Retro"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    from tools import elf_cart
    if not elf_cart.available("host"):
        pytest.skip("no host C compiler")
    out = tmp_path_factory.mktemp("library")
    elf_cart.build_module([os.path.join(PORT, "library.c")], "host", str(out / "main.host.elf"), cflags=["-I", PORT],
                          signed=False, cart=True)
    elf_cart.build_module(SOURCES, "host", str(out / "gbc.host.elf"), cflags=["-I", PORT], signed=False, cart=True)
    return out


class List:
    def __init__(self, tmp_path, built, **kw):
        import app_perms
        from runtime import host_app
        root = tmp_path / "carts"
        host_app.moy_carts.ensure_dirs(str(root))
        cart = root / "retro.moy"
        cart.mkdir()
        man = {"format": "moy-3", "title": TITLE, "id": "local.retro", "runtime": "wasm", "main": "main.wasm",
               "memory": 4, "canvas": "320x240", "input": ["buttons"], "writable": ["saves/", "states/"],
               "extensions": ["moybyte.app"], 
               "moybyte": {"type": "game", "native": ["host"], "permissions": ["files:roms", "multiplayer"], "handles": [ROM],
                           "modules": {"gbc": {"types": [ROM], "native": ["host"], "start": "own"}}}}
        (cart / "manifest.json").write_text(json.dumps(man))
        (cart / "main.wasm").write_bytes(b"\0asm\1\0\0\0")
        for f in os.listdir(str(built)):
            shutil.copy(str(built / f), str(cart / f))
        self.ws = ws = no_unlock_banner(host_app.build_workstation(str(root), **kw))
        if "elf" not in ws.runtimes:
            pytest.skip("no host native tier")
        [ws.consent.opt(app_perms.app_id(man), p, True) for p in ("full_access", "files:roms")]
        quiesce(ws)
        for i in range(3):
            ws.carts_store.save_file("roms", "rom%d.gb" % i, bytes([i]) * 64, ws.carts_root)
        self.drv = make_drv(ws)
        I.INTENTS.reset()
        self.frames()

    def frames(self, n=3):
        for _ in range(n):
            self.drv.frame(DT)
            assert self.ws.run.player.cart_error is None, self.ws.run.player.cart_error

    def key(self, name):
        self.drv.press(name)
        self.frames(3)

    def opened(self):
        return str((self.ws.cart or {}).get("opened") or "").rsplit("/", 1)[-1]

    def pick(self):
        """A on the row, as a keyboard's Enter is: whether the console asks."""
        self.key("a")
        self.frames(4)
        return self.ws.confirm.open


@pytest.fixture(params=["hand", "desk"])
def shelf(request, tmp_path, built, monkeypatch):
    """The console, whose own start asks first and then plays beside it."""
    monkeypatch.setattr(game_boot, "moy_kernel", types.SimpleNamespace(game=print, game_back=lambda: None))
    monkeypatch.setattr(game_boot, "wanted", lambda *a: any(
        isinstance(x, dict) and x.get("start") == "own" and not x.get(game_boot.OK) for x in a))
    kw = {} if request.param == "hand" else {"sys_size": (1024, 600), "font_scale": 1, "windowed": True}
    c = List(tmp_path, built, **kw)
    if kw:
        c.ws.home.open_desk()
    open_cart(c.ws, TITLE)
    c.frames(12)
    c.key("down")
    yield c
    I.INTENTS.reset()
    c.ws.spine.exit()


@pytest.mark.parametrize("then", ["the same", "another"])
def test_a_no_leaves_the_list_on_its_row(shelf, then):
    for _ in range(3):
        assert shelf.pick()
        shelf.key("b")
        shelf.frames(12)
        assert not shelf.ws.confirm.open and not shelf.opened()
        assert shelf.ws.run.player.lua is not None and shelf.ws.input.cart_keys
    if then == "another":
        shelf.key("down")
    assert shelf.pick()
    shelf.key("right")
    shelf.key("a")
    shelf.frames(12)
    assert shelf.opened() == ("rom0.gb" if then == "the same" else "rom1.gb")


def test_a_game_left_is_followed_by_another_by_key(shelf, monkeypatch):
    monkeypatch.setattr(game_boot, "wanted", lambda *a: False)
    for i in range(3):
        assert not shelf.pick()
        shelf.frames(12)
        assert shelf.opened() == "rom%d.gb" % i
        shelf.ws.spine.end_run()
        shelf.frames(12)
        assert not shelf.opened() and shelf.ws.input.cart_keys
        shelf.key("down")
