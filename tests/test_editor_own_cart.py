"""What the Editor writes goes into the cart it shows, whichever game's run is
in front: every tab, every way a save starts, and the undo journal of it.

Three copies of one game are on the shelf. The Editor is open on the first, the
others run beside it, and their folders are held byte for byte."""

import json
import shutil
from pathlib import Path

import pytest

from runtime import moy_carts
from runtime.ticks import _ticks_ms
from test_input_policy import TAB_EDITS
from ws_helpers import build_desktop_ws, build_ws, make_drv

DT = 1 / 30.0
TABS = sorted(TAB_EDITS)


def _frames(drv, n=4):
    for _ in range(n):
        drv.frame(DT)


def _three(ws):
    """Three games of the user's own, alike but for their names."""
    src = Path(next(c for c in ws.carts.all if c.get("title") == "Coin Quest")["path"])
    for name in ("Aaa", "Bbb", "Ccc"):
        d = Path(ws.carts_root) / ("local.%s.moy" % name.lower())
        shutil.copytree(src, d)
        man = json.loads((d / "manifest.json").read_text())
        man["id"], man["title"] = "local." + name.lower(), name
        (d / "manifest.json").write_text(json.dumps(man))
        ws.consent.made(man["id"])
    ws.carts.rescan()
    return [_cart(ws, n) for n in ("Aaa", "Bbb", "Ccc")]


def _cart(ws, title):
    return next(c for c in ws.carts.all if c.get("title") == title)


def _held(cart):
    """Every file of the cart's folder but the compiled copy a run may leave."""
    d = Path(cart["path"])
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*"))
            if p.is_file() and p.suffix != ".mpy"}


def _part(cart, key):
    """What the store holds of one tab; of a program not which code it made."""
    got = moy_carts.load(cart["path"]).get(key)
    return {k: v for k, v in got.items() if k not in ("made", "owed")} if key == "blocks" else got


def _journal(cart):
    p = Path(cart["path"]) / "journal" / "journal.jsonl"
    return p.read_text() if p.is_file() else ""


@pytest.fixture
def desk(tmp_path):
    """B and C run in windows, the Editor is open on A."""
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    a, b, c = _three(ws)
    ws.home.open_desk()
    _frames(drv)
    for cart in (b, c):
        ws.open(cart)
        _frames(drv)
        w = ws.wm.windows["desktop"]
        if w.saved is not None:
            ws.wm.toggle_max(w)
        _frames(drv)
    ws.open_in_editor(a)
    _frames(drv, 8)
    return ws, drv, a, b, c


def _behind(ws, drv, cart):
    """The focus goes to `cart`'s window, a running game's."""
    ws.wm.move_focus(next(p.key for p in ws.procs.list if p.title() == cart["title"]))
    _frames(drv)


def _wrote(ws, drv, tab, before, *others):
    """The files alone: whether the Editor's cart (its part `before`) moved,
    and what moved in each of `others`, (cart, its files before)."""
    _frames(drv, 30)
    getattr(ws.carts_store, "saves_wait", lambda: None)()
    a = _cart(ws, "Aaa")
    got = {"Aaa": _part(a, TAB_EDITS[tab][0]) != before}
    for cart, was in others:
        now = _held(cart)
        got[cart["title"]] = sorted(k for k in set(was) | set(now) if was.get(k) != now.get(k))
    return got


def _idle(ws, drv):
    r = ws.history
    r.edit_ms = _ticks_ms() - 600000
    _frames(drv, 30)


WAYS = {
    "idle": _idle,
    "tab": lambda ws, drv: (ws.text.set_menu_view(
        "code" if ws.menu_view != "code" else "paint"), _frames(drv, 6)),
    "window": lambda ws, drv: ws.wm.close_window_kind("menu"),
    "home": lambda ws, drv: ws.home.go_home(),
    "restart": lambda ws, drv: ws.leave_every_surface(),
    "sleep": lambda ws, drv: getattr(ws, "keep_everything", ws.leave_every_surface)(),
    "play": lambda ws, drv: ws.editor_app.leave(),
    "game": lambda ws, drv: ws.open(_cart(ws, "Ccc")),
}


SAVED = {"Aaa": True, "Bbb": [], "Ccc": []}


@pytest.mark.parametrize("front", ["again", "left", "held"])
@pytest.mark.parametrize("way", sorted(WAYS))
@pytest.mark.parametrize("tab", TABS)
def test_an_edit_is_saved_into_the_cart_the_editor_shows(desk, tab, way, front):
    """The other game's window was the front one before the edit (`again`), is
    as the save starts (`left`), or its run is, with no word to the Editor
    (`held`)."""
    ws, drv, a, b, c = desk
    ws.text.set_menu_view(tab)
    _frames(drv)
    key, make = TAB_EDITS[tab]
    before, others = _part(a, key), ((b, _held(b)), (c, _held(c)))
    if front == "again":
        _behind(ws, drv, b)
        ws.wm.move_focus("menu")
        _frames(drv)
    log = _journal(a)
    make(ws)
    if front == "left":
        _behind(ws, drv, b)
    elif front == "held":
        ws.run = next(p.run for p in ws.procs.list if p.title() == "Bbb")
    WAYS[way](ws, drv)
    assert _wrote(ws, drv, tab, before, *others) == SAVED
    assert _journal(a) != log


def test_a_game_that_cannot_wait_keeps_the_keys(desk, monkeypatch):
    """A linked match or a compiled game joins no running set: the Editor
    takes no key while its own cart can't be the front one."""
    ws, drv, a, b, c = desk
    ws.text.set_menu_view("cards")
    _behind(ws, drv, b)
    for p in list(ws.procs.list):
        if p.title() == "Aaa":
            ws.procs.close(p)
    monkeypatch.setattr(ws.procs, "_detachable", lambda: False, raising=False)
    game, asked, ask = ws.run, [], ws.confirm.ask_close
    monkeypatch.setattr(ws.confirm, "ask_close", lambda *a: (asked.append(a), ask(*a)))
    ws.wm.move_focus("menu")
    _frames(drv)
    assert ws.run is game and ws.cart["title"] == "Bbb" and ws.wm.input_kind() != "menu"
    assert ws.confirm.open and asked[0][0] == "Close Bbb?"
    asked[0][2]()                       # its Close
    _frames(drv)
    assert ws.cart["title"] == "Aaa" and ws.wm.input_kind() == "menu"
    assert "desktop" not in ws.wm.windows


# a second edit, on the tabs whose first one made again changes nothing
AGAIN = {
    "cards": lambda ws: ws.run.project.config.update(fps=13),
    "paint": lambda ws: ws.sheet.pset(1, 0, 7),
    "map": lambda ws: ws.run.project.tilemap.mset(1, 0, 1),
}


@pytest.mark.parametrize("tab", TABS)
def test_undo_takes_back_the_cart_the_editor_shows(desk, tab):
    ws, drv, a, b, c = desk
    ws.text.set_menu_view(tab)
    _frames(drv)
    key, make = TAB_EDITS[tab]
    others = (b, _held(b)), (c, _held(c))
    make(ws)
    _idle(ws, drv)
    before = _part(a, key)
    AGAIN.get(tab, make)(ws)
    _idle(ws, drv)
    assert _wrote(ws, drv, tab, before, *others) == SAVED
    _behind(ws, drv, b)
    ws.wm.move_focus("menu")
    _frames(drv)
    ws.history.undo()
    _idle(ws, drv)
    ws.home.go_home()
    assert _wrote(ws, drv, tab, before, *others) == {"Aaa": False, "Bbb": [], "Ccc": []}


@pytest.mark.parametrize("tab", TABS)
def test_a_game_from_the_shelf_leaves_the_editor_its_cart(desk, tab):
    """The Editor's window is still there once the game opens: it shows its
    own cart, on the tab it stood on, and what is typed goes there."""
    ws, drv, a, b, c = desk
    ws.text.set_menu_view(tab)
    _frames(drv)
    ws.procs.close(next(p for p in ws.procs.list if p.title() == "Bbb"))
    ws.open(b)
    _frames(drv, 10)
    key, make = TAB_EDITS[tab]
    before, others = _part(a, key), ((b, _held(b)), (c, _held(c)))
    ws.wm.move_focus("menu")
    _frames(drv, 6)
    assert (ws.cart["title"], ws.menu_view) == ("Aaa", tab)
    assert "Bbb" in [p.title() for p in ws.procs.list], "the game goes on beside it"
    make(ws)
    _idle(ws, drv)
    ws.home.go_home()
    assert _wrote(ws, drv, tab, before, *others) == SAVED


@pytest.mark.parametrize("tab", TABS)
def test_a_handheld_switching_games_saves_the_editors_tab(tmp_path, tab):
    """On one glass: the running games are switched between with the Editor's
    tab still holding its edit."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    a, b, c = _three(ws)
    for cart in (b, c):
        ws.open(cart)
        _frames(drv)
        ws.procs.detach()
        ws.home.go_home()
        _frames(drv)
    ws.open_in_editor(a)
    _frames(drv)
    ws.text.set_menu_view(tab)
    _frames(drv)
    key, make = TAB_EDITS[tab]
    before, others = _part(a, key), ((b, _held(b)), (c, _held(c)))
    make(ws)
    ws.procs.switch(ws.procs.list[0])
    _frames(drv, 10)
    ws.home.go_home()
    assert _wrote(ws, drv, tab, before, *others) == SAVED


def test_a_store_with_an_overwritten_game_opens_and_saves(tmp_path):
    """What v0.26 left of a game the Editor wrote another's code into: that
    code journaled as its first entry, with none of its own before it, and the
    power gone in the middle of the next. It opens, saves and undoes."""
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    a, b, c = _three(ws)
    (Path(b["path"]) / "blocks.json").unlink()
    ws.carts.rescan()
    ws.home.open_desk()
    ws.open_in_editor(_cart(ws, "Bbb"))
    _frames(drv, 8)
    ws.text.set_menu_view("code")
    _frames(drv)
    _code = TAB_EDITS["code"][1]
    _code(ws)
    _idle(ws, drv)
    ws.home.go_home()
    ws.carts_store.saves_wait()
    j = Path(b["path"]) / "journal"
    last = [e for e in _journal(b).splitlines() if '"main.py"' in e][-1]
    (j / "journal.jsonl").write_text(last + "\n" + last[:len(last) // 2])
    (j / "s" / "0099-main.py").write_text("half")

    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    others = [(x, _held(x)) for x in (_cart(ws, "Aaa"), _cart(ws, "Ccc"))]
    b = _cart(ws, "Bbb")
    was = _part(b, "src")
    ws.open_in_editor(b)
    _frames(drv, 8)
    ws.text.set_menu_view("code")
    _frames(drv)
    _code(ws)
    _idle(ws, drv)
    ws.carts_store.saves_wait()
    assert _part(b, "src") == "#" + was
    assert ws.history.undo()
    _idle(ws, drv)
    ws.home.go_home()
    ws.carts_store.saves_wait()
    assert _part(b, "src") == was
    ws.open(_cart(ws, "Bbb"))
    _frames(drv, 10)
    assert ws.run.player.cart_error is None
    assert [_held(x) for x, _h in others] == [h for _x, h in others]
