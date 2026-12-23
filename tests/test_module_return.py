"""Where a module's run ends (runtime/system/cart_modules.py, `Spine.end_run`):
a cart with `modules` whose own main opened a file re-runs as that file's
module, and leaving that run lands on the main again, a library on its list.
The cart is tests/fixtures/elf/elf_game.moy built for the host, its one
module its own main (B quits, A traps), its file a ROM in the Roms folder.
"""

import json
import shutil

import pytest

from runtime import intents as I
from tests.test_elf_player import DT, built  # noqa: F401 -- the fixture
from ws_helpers import make_drv, open_cart

ROM = "application/x-gameboy-rom"
ITEM = "Roms/tiny.gb"
TITLE = "Game Native"


def _store(tmp_path, built):
    carts = tmp_path / "carts"
    carts.mkdir()
    dst = carts / "elf_game.moy"
    shutil.copytree(built, str(dst))
    man = json.loads((dst / "manifest.json").read_text())
    man["moybyte"]["handles"] = [ROM]
    man["moybyte"]["modules"] = {"main": {"types": [ROM], "native": ["host"]}}
    (dst / "manifest.json").write_text(json.dumps(man))
    return str(carts)


class _Console:
    """A console and the feeds that drive it."""

    def __init__(self, ws):
        if "elf" not in ws.runtimes:
            pytest.skip("no host native tier")
        self.ws = ws
        self.drv = make_drv(ws)
        ws.carts_store.save_file("roms", "tiny.gb", b"\0" * 64, ws.carts_root)
        I.INTENTS.reset()
        self.frames()

    def frames(self, n=3):
        for _ in range(n):
            self.drv.frame(DT)

    def key(self, name):
        self.drv.press(name)
        self.frames(2)

    def end(self):
        I.INTENTS.reset()
        lua = self.ws.run.player.lua
        if lua is not None:
            lua.close()


@pytest.fixture
def hand(tmp_path, built):  # noqa: F811 -- the fixture
    from runtime.host_app import build_workstation
    c = _Console(build_workstation(_store(tmp_path, built)))
    yield c
    c.end()


@pytest.fixture
def desk(tmp_path, built):  # noqa: F811 -- the fixture
    from runtime.host_app import build_workstation
    c = _Console(build_workstation(_store(tmp_path, built), sys_size=(1024, 600),
                                   font_scale=1, windowed=True))
    yield c
    c.end()


def _library(c):
    """The cart's own main, opened from the home."""
    open_cart(c.ws, TITLE)
    assert c.ws.run.player.cart_error is None, c.ws.run.player.cart_error
    c.frames()
    assert _on_main(c.ws)


def _pick(c):
    """The main opens a ROM, as a library's pick does (`moybyte.open_with`):
    the cart re-runs as the ROM's module."""
    assert I.INTENTS.open_with(c.ws.run.player.pid, ITEM)
    c.frames()
    assert _in_game(c.ws), (c.ws.screen, c.ws.cart)


def _on_main(ws):
    c = ws.cart
    return (c is not None and c.get("title") == TITLE and not c.get("opened")
            and ws.wm.top_is_player() and ws.run.player.cart_error is None
            and ws.run.player.lua is not None and not ws.pause.open)


def _in_game(ws):
    c = ws.cart
    return (c is not None and str(c.get("opened") or "").endswith("/Roms/tiny.gb")
            and ws.wm.top_is_player() and ws.run.player.lua is not None)


def _card(c, row):
    """The pause card's `row`, chosen with the pad. Over a game in a desk
    window the console's key is the system menu's, and the card is the
    touch pad's to open."""
    if c.ws.plays_fullscreen():
        c.drv.system_key()
    else:
        c.ws.pause.show()
    c.frames(1)                     # the card's first frame: its rows are stops
    card = c.ws.pause
    assert card.open and row in card.rows, card.rows
    for _ in range(card.rows.index(row)):
        c.key("down")
    assert card.focused() == row, card.focused()
    c.key("a")


def test_quit_in_a_game_its_library_opened_lands_on_the_library(hand):
    from runtime import elf_binding
    ws = hand.ws
    _library(hand)
    _pick(hand)
    game = ws.run.player.lua.pid
    assert elf_binding.info(game) is not None
    # The game's run is closed before the library's begins: its process has
    # ended (the console's stop, which lets its main return and waits for
    # it) by the time the main is opened, so what the module writes as it
    # ends is written.
    ended, opened = [], ws.open
    ws.open = lambda cart, *a, **k: (ended.append(elf_binding.info(game) is None),
                                     opened(cart, *a, **k))[1]
    _card(hand, "Quit")
    ws.open = opened
    assert ended == [True]
    assert _on_main(ws), (ws.screen, ws.cart and ws.cart.get("opened"))
    assert ws.run.player.lua.pid != game


def test_quit_in_the_library_leaves_the_cart(hand):
    ws = hand.ws
    _library(hand)
    _card(hand, "Quit")
    assert ws.screen == "launcher", ws.screen
    # ...and after a game too: the library's own Quit is the cart's
    _library(hand)
    _pick(hand)
    _card(hand, "Quit")
    assert _on_main(ws)
    _card(hand, "Quit")
    assert ws.screen == "launcher", ws.screen


def test_the_games_own_quit_lands_on_the_library(hand):
    ws = hand.ws
    _library(hand)
    _pick(hand)
    hand.key("b")                   # the fixture's quit()
    hand.frames()
    assert _on_main(ws), (ws.screen, ws.cart and ws.cart.get("opened"))
    hand.key("b")
    hand.frames()
    assert ws.screen == "launcher", ws.screen


def test_restart_plays_the_game_again_and_keeps_the_way_back(hand):
    ws = hand.ws
    _library(hand)
    _pick(hand)
    _card(hand, "Restart")
    hand.frames()
    assert _in_game(ws) and not ws.pause.open
    _card(hand, "Quit")
    assert _on_main(ws)


def test_a_stopped_games_home_lands_on_the_library(hand):
    ws = hand.ws
    _library(hand)
    _pick(hand)
    hand.key("a")                   # the fixture's trap
    hand.frames()
    card = ws.pause
    assert card.open and card.stopped and ws.run.player.cart_error
    card.choose_row(card.RESTART)
    hand.frames()
    assert _in_game(ws) and ws.run.player.cart_error is None
    hand.key("a")
    hand.frames()
    assert card.open and card.stopped
    hand.key("b")                   # B on a stop card: Home
    hand.frames()
    assert _on_main(ws), (ws.screen, ws.cart and ws.cart.get("opened"))


def test_a_minimised_game_brought_back_still_ends_at_the_library(hand):
    ws = hand.ws
    _library(hand)
    _pick(hand)
    game = ws.run
    _card(hand, "Minimise")
    hand.frames()
    assert ws.wm.top_kind() == "launcher" and ws.procs.list
    assert ws.procs.screen_go(game)
    hand.frames()
    assert _in_game(ws)
    _card(hand, "Quit")
    assert _on_main(ws)


@pytest.mark.parametrize("board", ["hand", "desk"])
def test_a_rom_files_opened_ends_at_files(board, request):
    """A file another app opened is no pick of the library's: its run ends
    where that app's opens end, on Files' own surface (a desk board's
    window of it)."""
    c = request.getfixturevalue(board)
    ws = c.ws
    if board == "desk":
        ws.home.open_desk()
    ws.open(next(x for x in ws.carts.all if x.get("title") == "Files"))
    c.frames()
    assert ws.wm.top_kind() == "files"
    assert I.INTENTS.open_with(I.SHELL, ITEM)
    c.frames()
    assert _in_game(ws)
    _card(c, "Quit")
    assert ws.wm.top_kind() == "files", ws.wm.stack.kinds()
    assert not ws.wm.stack.has("desktop")


@pytest.mark.parametrize("mode", ["console", "full", "window"])
def test_on_a_desk_board_quit_lands_on_the_library_where_the_game_showed(desk, mode):
    """The desk boards: from the console mode's home, and on the desk full
    screen and in a window, where the library comes back in the game's
    window."""
    ws = desk.ws
    if mode != "console":
        ws.home.open_desk()
    _library(desk)
    if mode == "window":
        ws.wm.play_in_window()
        desk.frames()
        assert ws.wm.windows["desktop"].own
    _pick(desk)
    assert ("desktop" in ws.wm.windows and not ws.plays_fullscreen()) == (mode == "window")
    _card(desk, "Quit")
    assert _on_main(ws), (ws.wm.stack.kinds(), ws.cart and ws.cart.get("opened"))
    assert ("desktop" in ws.wm.windows and not ws.plays_fullscreen()) == (mode == "window")
    _card(desk, "Quit")
    assert ws.cart is None or not ws.wm.stack.has("desktop")


def test_a_windows_x_closes_the_cart_whatever_it_runs(desk):
    ws = desk.ws
    ws.home.open_desk()
    _library(desk)
    ws.wm.play_in_window()
    desk.frames()
    _pick(desk)
    ws.wm.close_window_kind("desktop")
    desk.frames()
    assert "desktop" not in ws.wm.windows and not ws.wm.stack.has("desktop")


def test_a_match_keeps_the_way_back_of_the_run_it_starts_over(tmp_path):
    """A match's start re-runs the module (players.launch_cart): over the
    library a guest joined from, or over a game the library opened, the
    match's Quit lands on the library; started from the console's own
    Multiplayer screen it ends where every match does."""
    from runtime import cart_modules
    from runtime import players
    folder = tmp_path / "local.retro.moy"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps(
        {"title": "Retro", "moybyte": {"modules": {"gb": {"types": [ROM]}}}}))
    main = {"title": "Retro", "path": str(folder), "main": "main.wasm"}

    class _Ws:
        play_sheet = procs = None
        cart = None

        class launcher:
            items = [main]
            sel = 0

        def __init__(self):
            self.opened = []

        def open(self, cart, plan=None):
            self.opened.append(cart)

    def launched(front):
        ws = _Ws()
        ws.cart = front
        assert players.launch_cart(ws, "Retro", "/f/Roms/other.gb")
        return ws.opened[0]

    assert cart_modules.FROM_MAIN not in launched(None)
    assert launched(dict(main))[cart_modules.FROM_MAIN], "over the library"
    game = cart_modules.run_of(main, ROM, "/f/Roms/tiny.gb")
    assert cart_modules.FROM_MAIN not in launched(dict(game)), "over a game Files opened"
    assert launched(cart_modules.follows(dict(game), main))[cart_modules.FROM_MAIN]
    assert cart_modules.FROM_MAIN not in launched({"title": "Other", "path": "/x"})
    assert cart_modules.main_of(launched(dict(main)), [game, main]) is main
    assert cart_modules.main_of(game, [main]) is None


def test_a_run_the_vm_stopped_for_comes_back_on_the_library(hand, monkeypatch):
    """A board that stops the VM for the game (native/moy_play/
    moy_play_stop.c) starts the next console when the run ends: the resume
    record says the run was a module's its main opened, and that console
    opens the main where the game ended by its own door, its quit() or the
    hold's Quit; a run the cable ended, and a game Files opened, leave the
    home."""
    import sys
    import types
    from runtime import cart_modules, scheduler
    from runtime import moy_play as mp
    ws = hand.ws
    _library(hand)
    _pick(hand)
    game = ws.cart
    path = game["path"]
    pl = ws.run.player

    # the stop's half: the record it writes
    kernel = types.ModuleType("moy_kernel")
    recs = []
    kernel.resume = recs.append
    kernel.stop = lambda: None
    monkeypatch.setitem(sys.modules, "moy_kernel", kernel)
    monkeypatch.setattr(scheduler.SCHED, "pause", lambda: None)
    monkeypatch.setattr(pl, "_stop_grant", lambda cart: None)
    stops = (None,) * 11 + ("stops", False)
    assert pl.pace.stop_for(1, game, stops)
    filed = {k: v for k, v in game.items() if k != cart_modules.FROM_MAIN}
    assert pl.pace.stop_for(1, filed, stops)         # as Files opens it
    pl._stopping = False
    assert [json.loads(r).get("main") for r in recs] == [1, None]
    assert json.loads(recs[0])["run"] == path

    ws.spine.exit_to_caller()
    hand.frames()

    def back(rec, why):
        run = mp.launch(path, False)
        mp.set_down(run)
        mp.end(run, why)
        ws.home.resume_launcher(rec)
        hand.frames()

    for why in (mp.END_QUIT, mp.END_MENU):
        back(recs[0], why)
        assert _on_main(ws), why
        ws.spine.exit_to_caller()
        hand.frames()
    for rec, why in ((recs[0], mp.END_SERIAL), (recs[0], mp.END_LINK), (recs[1], mp.END_MENU)):
        back(rec, why)
        assert ws.screen == "launcher" and ws.cart is None, why
