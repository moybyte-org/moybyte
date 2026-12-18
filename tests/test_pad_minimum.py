"""The minimum controller (#275): the d-pad, A, B and Start drive every
surface. X, Y and the shoulders are shortcuts a pad may lack (a custom-built
board's), so what they do is reached with the four as well: the tabs by
going up to the tab row and choosing there, a page's X (its menu) and Y (its
more) through the system menu Start opens, which offers each as a row
(`Layer.pad_roles`), as it offers the home card's verbs X opens.

The walker drives each system app and each Editor tab with the four alone
and fails the first surface whose band names a pad-only verb
(`ui_draw.PAD_ROLES`) the system menu does not offer.
"""

import pytest

from ws_helpers import build_desktop_ws, build_ws, install_shape, open_cart
from test_pad_journeys import Pad, _roles_app

FOUR = {"left", "right", "up", "down", "a", "b", "start"}


class Four(Pad):
    """A pad of the d-pad, A, B and Start, and nothing else."""

    def tap(self, *buttons, n=4):
        assert set(buttons) <= FOUR, "%s is not on the minimum controller" % (buttons,)
        super().tap(*buttons, n=n)

    def shoulder(self, side, n=4):
        raise AssertionError("the minimum controller has no shoulders")

    def menu_rows(self):
        m = self.ws.sysmenu
        return [r[1] for r in m.items if r[0] == "item"] if m.open else []

    def choose(self, label):
        """Start, the system menu's row `label` walked to, and A."""
        self.tap("start")
        assert label in self.menu_rows(), self.menu_rows()
        self.menu_to(label)
        self.tap("a", n=6)
        assert not self.ws.sysmenu.open


def _four(ws):
    ws.use_inputs([("touch", "touch")])
    return Four(ws)


@pytest.fixture
def handheld(tmp_path):
    return _four(build_ws(tmp_path, pad=True))


@pytest.fixture
def desk(tmp_path):
    ws = build_desktop_ws(tmp_path, pad=True)
    ws.home.open_desk()
    return _four(ws)


class _Bands:
    """Every band a frame drew, the toolkit's (`ui_draw.hints`, which chrome
    and the hand-made layers draw) and the UI tree's (its engine's)."""

    def __init__(self, monkeypatch):
        import ui_draw
        self.drawn = []
        real = ui_draw.hints

        def spy(cv, th, rect, items, *a, **k):
            if type(items) is not bytes:
                self.drawn.append(tuple(items))
            return real(cv, th, rect, items, *a, **k)
        monkeypatch.setattr(ui_draw, "hints", spy)

    def of(self, p):
        """The (verb, words) of the bands the holder's last frames drew."""
        ws = p.ws
        self.drawn = []
        ws.mark_dirty()
        p.frames(2)
        s = ws.input_policy.holder()
        eng = getattr(s, "engine", None) or getattr(s, "page", None)
        if not hasattr(eng, "hints"):
            eng = None
        if eng is None and type(s).__name__ == "_PlayerLayer" and ws.run.player.tree is not None:
            eng = ws.run.player.tree.engine
        bands = list(self.drawn) + ([tuple(eng.hints())] if eng is not None else [])
        return [(b[k], b[k + 1]) for b in bands for k in range(0, len(b) - 1, 2)]


def _offered(p, bands, where):
    """Each pad-only verb the surface's band names is a row of Start's menu."""
    import ui_draw
    pad_only = {v for v, _ in ui_draw.PAD_ROLES}
    named = {w for v, w in bands.of(p) if v in pad_only}
    s = p.ws.input_policy.holder()
    offered = {w for w, _ in (s.pad_roles() if s is not None else ())}
    assert named <= offered, "%s: the band names %s on X or Y, the system menu offers %s" % (
        where, sorted(named), sorted(offered))
    if named:
        p.tap("start")
        rows = p.menu_rows()
        p.tap("b")
        assert {w.upper() for w in named} <= set(rows), (where, rows)
    return named


def _walk(p, bands, where):
    seen = set(_offered(p, bands, where))
    for d, k in (("down", 10), ("right", 4), ("up", 4)):
        for i in range(k):
            p.tap(d)
            seen |= _offered(p, bands, "%s after %s x%d" % (where, d, i + 1))
    return seen


APPS = ("artwork", "myart", "appearance", "storybook", "files", "handbook", "getcarts", "jukebox", "terminal")


def test_every_app_offers_its_pad_only_verbs_in_the_system_menu(handheld, monkeypatch):
    p, ws = handheld, handheld.ws
    bands = _Bands(monkeypatch)
    seen = {}
    for app in APPS:
        ws.spine.open_app(ws.app(app))
        p.frames(4)
        assert ws.wm.input_kind() == app
        seen[app] = _walk(p, bands, app)
        _hide_keys(p)
        p.choose("HOME")
        assert ws.wm.input_kind() == "launcher", app
    assert "More" in seen["artwork"], seen


def test_every_editor_tab_offers_its_pad_only_verbs_and_is_reached_by_the_bar(handheld, monkeypatch):
    p, ws = handheld, handheld.ws
    bands = _Bands(monkeypatch)
    ws.open_in_editor()
    p.frames(4)
    tabs = [ws.editor_app.tab]
    for _ in range(8):
        _walk(p, bands, "the Editor's %s tab" % tabs[-1])
        _next_tab(p)
        if ws.editor_app.tab in tabs:
            break
        tabs.append(ws.editor_app.tab)
    assert len(tabs) >= 5, tabs


def _hide_keys(p):
    """The on-screen keyboard's Hide key, walked to with the d-pad and
    pressed with A, where the keyboard shows."""
    import console_osk
    osk = p.ws.osk
    if not osk.shown:
        return
    for _ in range(6):
        p.tap("down", n=1)
    for _ in range(12):
        if osk.keys[osk.focus][4] == console_osk.K_HIDE:
            break
        p.tap("right", n=1)
    p.tap("a")
    assert not osk.shown


def _next_tab(p):
    """Up onto the Editor's tab row (a held up: the music grid's highest
    note is its top; the code's first line), right and A: the next tab."""
    ws = p.ws
    bl = ws.bar_layer
    tab = ws.editor_app.tab
    _hide_keys(p)
    assert p.until("up", lambda: bl.focus is not None, most=90), "up reaches the tab row from %s" % tab
    p.tap("right")
    p.tap("a", n=6)


def test_the_homes_tabs_are_the_bars_and_its_card_verbs_are_starts(handheld):
    p, ws = handheld, handheld.ws
    want = {r[1] for r in ws.menu_ui.card_rows() if r[0] == "item"}
    p.tap("start")
    rows = p.menu_rows()
    p.tap("b")
    assert want and want <= set(rows), (want, rows)
    bl = ws.bar_layer
    tab = ws.launcher.tab
    assert p.until("up", lambda: bl.focus is not None), "up reaches the tab row"
    p.tap("right")
    p.tap("a")
    assert ws.launcher.tab != tab, "the d-pad and A choose a tab"


def test_files_row_menu_from_the_system_menu(handheld):
    p, ws = handheld, handheld.ws
    open_cart(ws, "Notes")
    p.frames(4)
    ws.run.player.tree.act("new")       # a note for Files to list
    p.frames(4)
    p.tap("a")                          # the keyboard's focused key types
    p.tap("start", n=6)                 # its Enter: Make
    _hide_keys(p)
    p.choose("HOME")
    ws.spine.open_app(ws.app("files"))
    p.frames(4)
    eng = ws.app("files").engine
    assert p.until("down", lambda: eng.focused_id() == "documents/open_place")
    p.tap("a")
    assert ("options", "Menu") == tuple(eng.hints()[2:4]), eng.hints()
    p.choose("MENU")
    p.frames(2)
    assert eng.s.menu, "the system menu's row opens the row's menu, as X does"
    p.tap("b")
    assert not eng.s.menu


def test_notes_note_menu_from_the_system_menu(handheld):
    p, ws = handheld, handheld.ws
    open_cart(ws, "Notes")
    p.frames(4)
    eng = ws.run.player.tree.engine
    p.tap("a", n=6)                     # New note: the keyboard shows
    p.tap("a")                          # its focused key types
    p.tap("start", n=6)                 # its Enter: Make, the note opens
    _hide_keys(p)
    p.tap("b", n=6)                     # the note closes
    assert "options" in eng.hints(), eng.hints()
    p.choose("MENU")
    p.frames(2)
    assert eng.s.menu, "the system menu's row opens the note's menu, as X does"
    p.tap("b")
    assert not eng.s.menu


def test_music_player_and_tabs_with_the_four(handheld):
    from runtime import music_app
    p, ws = handheld, handheld.ws
    ws.spine.open_app(ws.app("jukebox"))
    p.frames(4)
    eng = ws.app("jukebox").engine
    p.tap("down")
    p.tap("a", n=6)                     # a station plays
    try:
        assert p.until("down", lambda: eng.focused_id() == "player", most=60), eng.focused_id()
        p.tap("a", n=6)
        assert eng.s.view == "now", "the strip's Player button opens the player"
        p.tap("b", n=6)
        assert eng.s.view != "now"
        tab = eng.s.tab
        assert p.until("up", lambda: eng.focused_id() == "tab", most=30), eng.focused_id()
        p.tap("right")
        assert eng.s.tab != tab, "the d-pad steps Music's tabs on their row"
    finally:
        music_app.STREAM.stop()


def test_paint_more_from_the_system_menu(handheld):
    p, ws = handheld, handheld.ws
    ws.spine.open_app(ws.app("artwork"))
    p.frames(4)
    app = ws.app("artwork")
    p.choose("MORE")
    p.frames(2)
    assert app.pop == "more"
    p.tap("b")
    assert app.pop is None


def test_the_sprite_tabs_more_from_the_system_menu(handheld):
    p, ws = handheld, handheld.ws
    ws.open_in_editor()
    p.frames(4)
    for _ in range(8):
        if ws.editor_app.tab == "paint":
            break
        _next_tab(p)
    assert ws.editor_app.tab == "paint"
    layer = ws.input_policy.holder()
    p.choose("MORE")
    p.frames(2)
    assert layer._pop is not None, "the system menu's row opens the sprite tab's more, as Y does"


def test_the_desks_system_menu_offers_a_windows_pad_verbs(desk):
    p, ws = desk, desk.ws
    ws.spine.open_app(ws.app("artwork"))
    p.frames(6)
    app = ws.app("artwork")
    p.choose("MORE")
    p.frames(2)
    assert app.pop == "more"


def test_the_desk_editors_workspaces_from_the_system_menu(tmp_path):
    """The desk Editor's workspaces, which a pad's L and R step, are rows of
    Start's menu under a pad."""
    ws = build_desktop_ws(tmp_path, pad=True, panel_diagonal_in=7.0)
    ws.home.open_desk()
    p = _four(ws)
    ws.open_in_editor(install_shape(ws, "sky_run"))
    p.frames(6)
    d = ws.editor_desk
    assert d.key == "settings"
    p.choose("CODE WORKSPACE")
    p.frames(3)
    assert d.key == "code"
    _hide_keys(p)                       # the code's keyboard takes Start as its Enter
    p.choose("SETTINGS WORKSPACE")
    p.frames(3)
    assert d.key == "settings"


@pytest.mark.parametrize("runtime", ["lua", "wasm"])
def test_a_lua_and_a_compiled_apps_roles_from_the_system_menu(tmp_path, runtime):
    p, trace = _roles_app(tmp_path, runtime)
    p.__class__ = Four

    def said():
        return [l.split("-> ")[1].split(" (")[0].strip("'") for l in trace() if l.startswith("state said")][-1:]
    p.choose("MORE")
    p.frames(2)
    assert said() == ["more"], trace()
    p.choose("MENU")
    p.frames(2)
    assert said() == ["menu a"], trace()
