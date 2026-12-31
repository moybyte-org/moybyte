"""A wallpaper or a theme is put in use wherever its cart is opened, and never
run (runtime/shell/cart_uses.py): on a handheld's screen and on a desk."""

import json
from pathlib import Path

import pytest

from test_getcarts_app import _In

from runtime import cart_uses, host_app

SKY, LATE, LUA = "a.sky", "a.late", "function _draw() cls(3) end\n"


def _put(root, name, title, src=("lua", LUA), **vendor):
    d = Path(root) / (name + ".moy")
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps(
        {"format": "moy-1", "id": name, "title": title, "runtime": src[0], "main": "main.py" if src[0] == "python" else "main.lua",
         "moybyte": dict({"type": "wallpaper"}, **vendor)}))
    (d / ("main.py" if src[0] == "python" else "main.lua")).write_text(src[1])


@pytest.fixture(params=["small", "large"])
def ws(request, tmp_path):
    carts = tmp_path / "carts"
    big = {"sys_size": (1024, 600), "panel_diagonal_in": 7.0, "font_scale": 1, "windowed": True}
    ws = host_app.build_workstation(str(carts), **(big if request.param == "large" else {}))
    _put(carts, SKY, "Sky")
    _put(carts, LATE, "Late Sky", ("python", "def _draw():\n    cls(3)\n"))
    _put(carts, "a.huge", "Huge Sky", min_screen=[4000, 3000])
    ws.carts.rescan()
    for n in (SKY, "a.huge"):
        ws.consent.record(n, [])
    if request.param == "large":
        ws.home.open_desk()
    ws.pointer.visible = False
    _frames(ws)
    return ws


def _frames(ws, n=4):
    for _ in range(n):
        ws.mark_dirty()
        ws.frame(1 / 30)


def _cart(ws, name):
    return next(c for c in ws.carts.all if str(c.get("path")).endswith("/%s.moy" % name))


def _open(ws, app):
    ws.spine.open_app(ws.app(app))
    _frames(ws)
    return ws.app(app)


def test_opening_a_wallpaper_puts_it_on_and_runs_nothing(ws):
    before = ws.wm.top_kind()
    assert cart_uses.in_use(ws, _cart(ws, SKY)) is False
    ws.open(_cart(ws, SKY))
    assert cart_uses.in_use(ws, _cart(ws, SKY)) is True, "it says so before the next frame"
    _frames(ws)
    assert ws.look.wallpaper_id == SKY and ws.cart is None and ws.wm.top_kind() == before
    assert ws.notice_up[:2] == ("Sky", "is your wallpaper now")
    ws.notice_up = None
    ws.open(_cart(ws, SKY))
    assert ws.notice_up is None, "it was on already"
    game = next(c for c in ws.carts.all if c.get("title") == "Star Catcher")
    assert cart_uses.in_use(ws, game) is None and not cart_uses.use(ws, game)


@pytest.mark.first_run
def test_one_that_arrived_as_files_is_asked_about_first(ws):
    ws.open(_cart(ws, LATE))
    _frames(ws)
    assert ws.confirm.open and ws.confirm.title == "Use Late Sky?" and ws.look.wallpaper_id != LATE
    ws.confirm.answer()
    _frames(ws)
    assert ws.look.wallpaper_id == LATE and ws.notice_up[:2] == ("Late Sky", "is your wallpaper now")


def test_one_for_a_larger_screen_says_so(ws):
    was = ws.look.wallpaper_id
    ws.open(_cart(ws, "a.huge"))
    _frames(ws)
    assert ws.look.wallpaper_id == was and ws.cart is None
    assert ws.notice_up[0] == "Can't use Huge Sky" and ws.notice_up[1]


def test_get_carts_says_use_and_then_in_use(ws):
    app = _open(ws, "getcarts")
    app.cur = {"cart": {"folder": SKY + ".moy", "runtime": "lua", "name": "Sky", "assets": [{"size": 1}], "version": "1",
                        "licence": {"spdx": "MIT"}, "author": "me"},
               "state": "installed", "plan": {"store_bytes": 1, "download_bytes": 1, "external": [], "assets": [], "slow": False,
                                             "console_only": False}, "runs": True}
    app._go("cart")
    st = app.engine.s
    host = app.page_host()
    _frames(ws)
    assert app._verbs() == ("REMOVE", "USE") and st._v["v_use"] and not st._v["v_play"]
    assert not st._v["in_use"] and host.box("use") is not None
    app._focus = "use"
    app._damage.all()
    _frames(ws)
    app.handle_input(_In("a"))
    _frames(ws)
    assert ws.look.wallpaper_id == SKY and ws.wm.top_kind() == "getcarts" and ws.cart.get("title") == "Get Carts"
    assert st._v["in_use"] and st._v["v_use"]
    ws.notice_up = None
    app.handle_input(_In("a"))
    _frames(ws)
    assert app.engine.focus_key == "use" and ws.notice_up is None and not app.asking, "Enter again does nothing"
    ws.look.select_wallpaper(None)
    _frames(ws)
    assert not st._v["in_use"], "another pick, and it is offered again"


def test_files_says_use_and_then_in_use(ws):
    app = _open(ws, "files")
    app.open_place("projects", show=True) if app.place != "projects" or app.level != "files" else None
    _frames(ws)

    def use(name):
        r = next(k for k, r in enumerate(app.rows) if r[0] == name or (r[4] or {}).get("title") == name)
        return app._model_row(r, app.rows[r], app.place, False)["use"]
    assert use("Sky") == "use" and use("Star Catcher") == "play"
    name = next(r[0] for r in app.rows if r[4].get("title") == "Sky")
    app._act("PLAY", name)
    _frames(ws)
    assert ws.look.wallpaper_id == SKY and ws.wm.top_kind() == "files" and ws.cart.get("title") == "Files"
    assert use("Sky") == "on"
    host = app.page_host()
    assert host.box("apply") is None and host.box("v_play") is None, "it says In use and takes no press"
    row = next(k for k, r in enumerate(app.rows) if r[0] == name)
    shown = lambda: [r.use for r in app._get("files")][row]
    assert shown() == "on"
    ws.look.select_wallpaper(None)
    _frames(ws)
    assert shown() == "use", "another pick, and it is offered again"


def test_the_projects_window_s_button_uses_it(ws):
    if ws.sys_canvas.w < 1024:
        pytest.skip("the desk's window")
    ws.home.open_projects()
    lay, g = ws._content_layers["projects"], ws.projects_grid

    def label(title):
        g.sel = next(i for i, it in enumerate(g.items) if it.get("title") == title)
        _frames(ws)
        assert "window" in lay._desk_verbs()
        return lay._dpage.s._v["l%d" % list(lay._desk_verbs()).index("window")]
    assert label("Star Catcher") == "Play" and label("Sky") == "Use"
    lay._do_verb("window")
    _frames(ws)
    assert ws.look.wallpaper_id == SKY and ws.cart is None
    assert label("Sky") == "In use" and label("Star Catcher") == "Play"


def test_a_theme_package_becomes_the_theme(ws):
    from ws_helpers import FIXTURE_THEMES
    import shutil
    src = next(p for p in sorted(FIXTURE_THEMES.iterdir()) if p.suffix == ".moy")
    shutil.copytree(src, Path(ws.carts_root) / src.name)
    ws.carts.rescan()
    cart = _cart(ws, src.name[:-4])
    assert cart_uses.in_use(ws, cart) is False
    ws.open(cart)
    _frames(ws)
    assert ws.look.theme_name == src.name[:-4] and cart_uses.in_use(ws, cart) is True and ws.cart is None


def test_a_wallpaper_too_large_for_the_desk_is_the_saver_where_it_has_one(ws, tmp_path):
    """Emerald Gorge: the wallpaper of a P4, the screensaver of a T-Deck, and
    Harbour Town, which has no saver, nothing for one."""
    from runtime import idle_ladder, moy_carts, moy_loop
    from test_idle_ladder import ROOT
    import shutil
    moy_loop.trace_init(30, False, 1000)
    ws.idle_ladder = idle_ladder.IdleLadder(ws, moy_loop, 300)
    gorge, town = [moy_carts.load(shutil.copytree(ROOT / "system_carts" / n, str(tmp_path / n)))
                   for n in ("moybyte.emerald_gorge.moy", "moybyte.harbour_town.moy")]
    ws.carts.all += [gorge, town]
    ws.carts.gen += 1
    small = ws.sys_canvas.w == 320
    assert ws.home.cannot_play(gorge) is None
    assert (ws.home.cannot_play(town) is None) is not small
    assert ("moybyte.emerald_gorge" in ws.look.wallpaper_options()) is not small
    ws.idle_ladder.set("idle_saver", 60)
    assert cart_uses.in_use(ws, gorge) is False, "the covers come until it is chosen"
    ws.idle_ladder.set("idle_saver", 0)
    ws.open(gorge)
    assert cart_uses.in_use(ws, gorge) is True, "it says so before the next frame"
    _frames(ws)
    assert ws.cart is None and ws.settings_layer.showing("saver") is small
    assert ws.system.get("saver") == ("moybyte.emerald_gorge" if small else None)
    assert (ws.look.wallpaper_next() == "moybyte.emerald_gorge") is not small
    if small:
        assert ws.idle_ladder.value("idle_saver") == 60
        ws.idle_ladder.set("idle_saver", 0)
        assert cart_uses.in_use(ws, gorge) is False, "chosen, and never coming"
        ws.open(town)
        assert ws.notice_up[:2] == ("Can't use Harbour Town", "Needs a screen of 1024 x 600 or larger")
        assert ws.system.get("saver") == "moybyte.emerald_gorge"
