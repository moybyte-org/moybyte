"""A game beside another on the desk plays on a canvas of its own
(runtime/shell/procs.py, `_fresh`), and that canvas goes back once no run is
left, whatever the order the windows close in: what stands then is the front
Run on the stock canvas, and the memory ledger holds no run's canvas and not
the one the wallpaper moved to (`Wallpaper.rehome`). The Editor keeps its project through it, and a game put aside its run. A handheld,
whose runs all draw on the one glass, makes none."""

import gc
import itertools
import random
from types import CellType

import pytest

from runtime.host import glass_binding
from ws_helpers import build_desktop_ws, build_ws, make_drv, open_cart

GAMES = ("Star Catcher", "Brick Siege", "Pin Light")
EDITED = "Coin Quest"


def _held(ws):
    """{tag: bytes} of the canvases made for runs, by the glass's ledger."""
    return {t: sum(glass_binding.row(b)[0] for b in glass_binding.rows(h))
            for t, h in ws.sys_canvas._owners.items() if t.endswith(".world")}


def _frames(drv, n=3):
    for _ in range(n):
        drv.frame(1 / 30)


def _edit(ws, title=EDITED):
    ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == title))


def _key(ws, title):
    """The window key of the run of `title`, or None."""
    if "desktop" in ws.wm.windows and (ws.cart or {}).get("title") == title:
        return "desktop"
    return next((p.key for p in ws.procs.list if p.title() == title), None)


def _close(ws, what):
    """One of the windows closed by its own door, or the home gone to."""
    key = "menu" if what == "editor" else _key(ws, what)
    if what == "home":
        ws.home.go_home()
    elif key in ws.wm.windows:
        ws.wm.close_window_kind(key)


def _at_rest(ws, drv, stock):
    """Every window closed: no run, no canvas of one, and the front Run where the console's began."""
    def key():
        return next((k for k in ws.wm.windows if k in ("menu", "desktop") or k.startswith("run:")), None)
    while key():
        ws.wm.close_window_kind(key())
        _frames(drv, 1)
    _frames(drv)
    gc.collect()
    assert not ws.procs.list and ws.run.player.pid is None
    assert _held(ws) == {}, "a run's canvas is held with no run"
    assert "wallpaper.home" not in ws.sys_canvas._owners, "the wallpaper's canvas is held with no game"
    assert ws.run.canvas is stock and ws.run.canvas_tag is None, "the front Run is off the stock canvas"
    assert ws.procs.spare is None, "a Run is kept beside the front one"


@pytest.fixture
def desk(tmp_path):
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    _frames(drv)
    return ws, drv


@pytest.mark.parametrize("order", list(itertools.permutations(GAMES[:2] + ("editor",)))
                         + [("home",) + GAMES], ids=lambda o: ">".join(w.split()[0] for w in o))
@pytest.mark.parametrize("focus", [None, GAMES[0], GAMES[1]])
def test_no_canvas_outlives_the_last_run(desk, order, focus):
    ws, drv = desk
    stock = ws.run.canvas
    for _turn in range(2):
        for t in GAMES:
            open_cart(ws, t)
            _frames(drv)
        _edit(ws)
        _frames(drv)
        for key in (focus and _key(ws, focus), "menu"):
            if key:
                ws.wm.move_focus(key)
                _frames(drv)
        held = _held(ws)
        assert len(held) == 2 and set(held.values()) == {stock.w * stock.h * 2}, held
        for what in order:
            _close(ws, what)
            _frames(drv)
        _at_rest(ws, drv, stock)
        verbs = [c.cell_contents for c in ws.run.api.__closure__ or () if c != CellType()] if ws.run.api else []
        assert not [v for v in verbs if isinstance(v, type(stock)) and v is not stock], "a verb draws on one that went"


@pytest.mark.parametrize("seed", range(24))
def test_no_canvas_outlives_the_last_run_after_any_walk(desk, seed):
    """Games opened, focused, minimised, closed, started again, the Editor and the home between."""
    ws, drv = desk
    stock, rnd, did = ws.run.canvas, random.Random(seed), []
    for _ in range(25):
        what = rnd.choice(("open", "open", "edit", "focus", "focus", "hide", "close", "close", "home", "again"))
        title = rnd.choice(GAMES)
        key = rnd.choice([k for k in ws.wm.windows] or [None])
        did.append((what, title if what == "open" else key))
        if what == "open":
            open_cart(ws, title)
        elif what == "edit":
            _edit(ws)
        elif what == "home":
            ws.home.go_home()
        elif what == "again" and "desktop" in ws.wm.windows:
            ws.restart()
        elif key is not None and what == "focus":
            ws.wm.move_focus(key)
        elif key is not None and what == "hide":
            ws.wm.minimize(ws.wm.windows[key], True)
        elif key is not None and what == "close":
            ws.wm.close_window_kind(key)
        if ws.confirm.open:
            ws.confirm.cancel()
        _frames(drv, 2)
        runs = [ws.run] + [p.run for p in ws.procs.list] + ([ws.procs.spare] if ws.procs.spare else [])
        assert [r.canvas_tag for r in runs].count(None) == 1, did       # one Run alone is on the stock canvas
        assert sorted(r.canvas_tag for r in runs if r.canvas_tag) == sorted(_held(ws)), did
    _at_rest(ws, drv, stock)


def test_the_editor_comes_back_to_its_cart_when_every_window_is_closed(desk):
    """The front Run the Editor stands on changes its canvas and keeps the
    Editor's Project: what is typed then goes to its cart, and its cart plays."""
    ws, drv = desk
    stock = ws.run.canvas
    for t in GAMES[:2]:
        open_cart(ws, t)
        _frames(drv)
    _edit(ws)
    _frames(drv)
    ed = ws.editor_app
    project = ed.project
    for t in GAMES[:2]:
        ws.wm.move_focus(_key(ws, t) or "menu")
        _frames(drv)
    for t in GAMES[:2]:
        _close(ws, t)
        _frames(drv)
    ws.wm.move_focus("menu")
    _frames(drv)
    assert "menu" in ws.wm.windows and ed.project.cart["title"] == EDITED == ws.cart["title"]
    assert ed.project is ws.run.project and ed.project.cart is project.cart
    assert ws.run.player.pid is not None and len(_held(ws)) == 1, "the premise: ready for PLAY on a made canvas"
    project = ed.project
    ed.leave()
    _frames(drv)
    ws.spine.exit_to_caller()           # Quit: the run ends, the Editor stays
    _frames(drv)
    assert _held(ws) == {} and ws.run.canvas is stock and ws.procs.spare is None
    assert "menu" in ws.wm.windows and ed.project is project is ws.run.project
    ws.text.set_menu_view("code")
    _frames(drv)
    ws.editor.goto_row(0, 0)
    ws.editor.insert("#back ")
    ed.save_current()
    assert "#back " in ed.project.cart["src"]
    ed.leave()
    _frames(drv)
    pl = ws.run.player
    assert pl.cart_error is None and pl.pid is not None and pl.draw is not None
    assert any(stock.pix(x, y) for x in range(0, stock.w, 8) for y in range(0, stock.h, 8)), "it draws there"


@pytest.mark.parametrize("closed", GAMES[:2])
def test_a_game_put_aside_is_as_it_was(desk, closed):
    """The other one closed from the front: the game hidden keeps its run, its canvas and its picture."""
    ws, drv = desk
    for t in GAMES[:2]:
        open_cart(ws, t)
        _frames(drv)
    kept = GAMES[1 - GAMES.index(closed)]
    ws.wm.move_focus(_key(ws, closed))
    _frames(drv)
    p, = [p for p in ws.procs.list if p.title() == kept]
    ws.wm.minimize(ws.wm.windows[p.key], True)
    _frames(drv)
    run, ns, canvas, picture = p.run, p.player.ns, p.run.canvas, bytes(p.run.canvas._buf)
    _close(ws, closed)
    assert run.player.ns is ns and run.canvas is canvas and bytes(canvas._buf) == picture
    _frames(drv)
    ws.wm.bring_to_front(_key(ws, kept))
    _frames(drv)
    assert ws.run is run and run.player.ns is ns and run.player.cart_error is None and not run.player.pace.paused


def test_a_cart_wallpaper_keeps_the_canvas_it_plays_on(desk):
    """It moved there from the stock canvas and plays on: the canvas goes at the first run's end after it."""
    ws, drv = desk
    cart = dict(next(c for c in ws.carts.all if c.get("title") == "Bench"), type="wallpaper", src=(
        "n = [0]\ndef _update(dt):\n    n[0] += 1\ndef _draw():\n    cls(n[0] % 16)\n"))
    ws.wallpaper.compile(cart)
    _frames(drv)
    stock = ws.run.canvas
    for t in GAMES[:2]:
        open_cart(ws, t)
        _frames(drv)
    for t in GAMES[:2]:
        _close(ws, t)
        _frames(drv)
    home, n = ws.wallpaper._home, ws.wallpaper._wp_ns["n"]
    assert _held(ws) == {} and ws.run.canvas is stock and home is not None
    was = n[0]
    ws.mark_dirty()
    _frames(drv, 6)
    assert n[0] > was and ws.wallpaper._home is home and home.pix(5, 5) == n[0] % 16
    ws.wallpaper.clear()
    open_cart(ws, GAMES[0])
    _frames(drv)
    _at_rest(ws, drv, stock)


def test_a_handhelds_runs_share_its_one_canvas(tmp_path):
    """No canvas is made, and the emptied Run stays the spare."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    stock = ws.run.canvas
    for _turn in range(2):
        for t in GAMES[:2]:
            open_cart(ws, t)
            _frames(drv)
            assert ws.run.canvas is stock and not _held(ws)
            ws.procs.minimise()
            _frames(drv)
        assert len(ws.procs.list) == 2
        for p in list(ws.procs.list):
            run = p.run
            ws.procs.switch(p)
            _frames(drv)
            assert ws.run is run and not _held(ws)
            ws.spine.exit_to_caller()
            _frames(drv)
        ws.home.go_home()
        _frames(drv)
        assert not ws.procs.list and not _held(ws) and ws.run.canvas is stock
        assert ws.procs.spare is not None and ws.procs.spare.canvas is stock
