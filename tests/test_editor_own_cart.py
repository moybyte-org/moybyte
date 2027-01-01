"""What the Editor writes goes into the cart it shows, whichever game's run is
in front: every tab, every way a save starts, and the undo journal of it.

Three copies of one game are on the shelf. The Editor is open on the first, the
others run beside it, and their folders are held byte for byte."""

import json
import re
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


# a second edit, on the tabs whose first one made again changes nothing
AGAIN = {
    "cards": lambda ws: ws.run.project.config.update(fps=13),
    "paint": lambda ws: ws.sheet.pset(1, 0, 7),
    "map": lambda ws: ws.run.project.tilemap.mset(1, 0, 1),
}


def _whole(cart):
    """The cart's files as they are, its journal without the hours."""
    return {k: re.sub(rb'"ts": ?\d+', b'"ts": 0', v) for k, v in _held(cart).items()}


@pytest.mark.parametrize("front", ["left", "held"])
@pytest.mark.parametrize("tab", TABS)
def test_the_files_are_those_one_window_alone_writes(tmp_path, tab, front):
    """The cart's folder whole, its sounds, map, scenes and flags as well as
    the edit, beside another game in front and with none."""
    got = []
    for name, windows in (("beside", True), ("alone", False)):
        ws = build_desktop_ws(tmp_path / name)
        drv = make_drv(ws)
        a, b, _c = _three(ws)
        ws.home.open_desk()
        _frames(drv)
        if windows:
            for cart in (b, _c):
                ws.open(cart)
                _frames(drv)
        ws.open_in_editor(a)
        _frames(drv, 8)
        ws.text.set_menu_view(tab)
        _frames(drv)
        TAB_EDITS[tab][1](ws)
        if windows and front == "left":
            _behind(ws, drv, b)
        elif windows:
            ws.run = next(p.run for p in ws.procs.list if p.title() == "Bbb")
        ws.wm.close_window_kind("menu")
        _frames(drv, 30)
        ws.carts_store.saves_wait()
        got.append(_whole(a))
    assert got[0] == got[1]


@pytest.mark.parametrize("tab", TABS)
def test_an_older_run_of_the_same_cart_is_not_what_is_saved(tmp_path, tab):
    """The Editor's cart runs in a window too, on a Project from before the
    edit: whichever of its windows had the focus, the edit is what is saved."""
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    a, b, c = _three(ws)
    ws.home.open_desk()
    _frames(drv)
    for cart in (a, b, c):              # the Editor takes the last one's place
        ws.open(cart)
        _frames(drv)
    ws.open_in_editor(a)
    _frames(drv, 8)
    ws.text.set_menu_view(tab)
    _frames(drv)
    old = next(p.run.project for p in ws.procs.list if p.title() == "Aaa")
    assert old is not ws.editor_app.project
    _ = old.sheet, old.tilemap, old.flags           # built from before the edit
    key, make = TAB_EDITS[tab]
    before = _part(a, key)
    make(ws)
    for front in (b, a):
        _behind(ws, drv, front)
        ws.wm.move_focus("menu")
        _frames(drv)
    assert ws.run.project is ws.editor_app.project is not old
    _wrote(ws, drv, tab, before)
    once = _part(a, key)
    assert once != before
    AGAIN.get(tab, make)(ws)
    _behind(ws, drv, a)
    ws.home.go_home()
    _wrote(ws, drv, tab, before)
    assert _part(a, key) not in (before, once), "both edits, one over the other"


@pytest.mark.parametrize("way", sorted(set(WAYS) - {"play", "game"}))
@pytest.mark.parametrize("tab", TABS)
def test_no_save_changes_the_front_run(desk, monkeypatch, tab, way):
    """A save on the Editor's own cart starts, ends and swaps no run: what
    `served` puts back is what was there."""
    ws, drv, a, b, c = desk
    ws.text.set_menu_view(tab)
    _frames(drv)
    TAB_EDITS[tab][1](ws)
    app, inside, seen = ws.editor_app, [], []
    served = app.served

    def watched(fn, *args, **kw):
        inside.append(fn)
        try:
            return served(fn, *args, **kw)
        finally:
            inside.pop()
    monkeypatch.setattr(app, "served", watched)
    for at, name in ((ws.procs, "promote"), (ws.procs, "detach"), (ws.procs, "close"),
                     (ws, "start"), (ws, "restart")):
        def spy(*args, _was=getattr(at, name), _name=name, **kw):
            if inside:
                seen.append(_name)
            return _was(*args, **kw)
        monkeypatch.setattr(at, name, spy, raising=False)
    ws.run = next(p.run for p in ws.procs.list if p.title() == "Bbb")
    WAYS[way](ws, drv)
    _frames(drv, 10)
    assert seen == []


def test_a_run_put_in_front_inside_a_save_stays_there(desk):
    ws, drv, a, b, c = desk
    ws.run = other = next(p.run for p in ws.procs.list if p.title() == "Bbb")
    third = ws.procs.idle_run(other.project)

    def swap():
        assert ws.run.project is ws.editor_app.project
        ws.run = third
    ws.editor_app.served(swap)
    assert ws.run is third
    ws.run = other
    ws.editor_app.served(lambda: None)
    assert ws.run is other


@pytest.mark.parametrize("tab", TABS)
def test_a_save_refused_behind_a_game_is_told_and_tried_again(desk, monkeypatch, tab):
    """The store refuses the Editor's cart as another game comes in front: the
    person is told, the game shows no error of it, and once the store takes it
    the edit is saved with that game still in front."""
    ws, drv, a, b, c = desk
    ws.text.set_menu_view(tab)
    _frames(drv)
    key, make = TAB_EDITS[tab]
    before, others = _part(a, key), ((b, _held(b)), (c, _held(c)))
    make(ws)
    full, told = [True], []
    for name in ("write_text", "save_code", "follow_blocks"):
        def refuse(cart, *args, _was=getattr(ws.carts_store, name), **kw):
            if full[0] and cart.get("path") == a["path"]:
                raise OSError(28)
            return _was(cart, *args, **kw)
        monkeypatch.setattr(ws.carts_store, name, refuse)
    writable = ws.carts.writable
    monkeypatch.setattr(ws.carts, "writable",
                        lambda cart: writable(cart) and not (full[0] and cart.get("path") == a["path"]))
    notice = ws.notices.notice
    monkeypatch.setattr(ws.notices, "notice", lambda *x, **k: (told.append(x[0]), notice(*x, **k)))
    _behind(ws, drv, b)
    _frames(drv, 10)
    assert "Your last change isn't saved" in told
    assert ws.run.player.cart_error is None and _wrote(ws, drv, tab, before, *others) == {
        "Aaa": False, "Bbb": [], "Ccc": []}
    full[0] = False
    for _ in range(3):
        if ws.history.edit_ms is not None:
            ws.history.edit_ms = ws.history._again_ms = _ticks_ms() - 600000
        _frames(drv, 10)
    assert ws.cart["title"] == "Bbb"
    assert _wrote(ws, drv, tab, before, *others) == SAVED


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


def test_a_handhelds_editor_whose_cart_cannot_be_read_again_says_so(tmp_path, monkeypatch):
    """Back at the Editor behind another game, its cart gone from the heap and
    not read again: the person is told, once, and the game goes on."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    a, b, _c = _three(ws)
    ws.open_in_editor(a)
    _frames(drv)
    ws.open(b)
    _frames(drv)
    ws.editor_app.project.cart.pop("src", None)
    monkeypatch.setattr(ws.carts, "rehydrate", lambda cart: cart)
    told, notice = [], ws.notices.notice
    monkeypatch.setattr(ws.notices, "notice", lambda *x, **k: (told.append(x[0]), notice(*x, **k)))
    ws.wm.stack.remove("desktop")
    assert ws.wm.input_kind() == "menu"
    for _ in range(5):
        drv.frame(1 / 30)
    assert told == ["Couldn't open Aaa. Try again."]
    assert ws.wm.stack.kinds() == ["launcher", "menu", "desktop"] and ws.cart["title"] == "Bbb"
    assert ws.run.player.ns is not None and ws.run.player.cart_error is None
    monkeypatch.undo()
    ws.screen = "menu"
    _frames(drv)
    assert ws.wm.input_kind() == "menu" and ws.cart["title"] == "Aaa"       # read again, it opens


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
