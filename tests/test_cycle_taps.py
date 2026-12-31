"""A cycle row's two sides ("‹ value ›", ui.seg's look="cycle"): the left half
takes the value before and the rest of the row the next, with a mouse and with
a finger, at every size, each side a finger wide."""

import json
import os

import pytest

import ws_helpers

SRC = '''s = ui.state(v=ui.enum("a", "b", "c", "d", init="b"), n=0, two=ui.enum("no", "yes", init="no"), at=5)
ui.app("Sides", icon="calc")
ui.labels("words", {"a": "One", "b": "A second one", "c": "3", "d": "D, longer than its row has room for at any size of a page or a window, however wide"})
ui.labels("twos", {"no": "Off", "yes": "On"})


def moved():
    s.n += 1


def step(d):
    s.at += d


ui.hook("moved", moved)
ui.action("less", "Less", lambda: step(-1))
ui.action("more", "More", lambda: step(1))


def build():
    with ui.page("Sides"):
        with ui.group("Group"):
            ui.seg("Pick", "v", labels="words", look="cycle", on="moved")
            ui.seg("Two", "two", labels="twos", look="cycle", on="moved")
        ui.stepper("at {at}", "less", "more")
'''

SIZES = {"tdeck": {"sys_size": (320, 240)}, "upright": {"sys_size": (320, 480)},
         "big": {"sys_size": (960, 720), "font_scale": 3},
         "window": {"sys_size": (1024, 600), "windowed": True, "panel_diagonal_in": 7.0}}


TEXTS = {}          # each text the page fitted, its box where it was drawn last


@pytest.fixture(params=sorted(SIZES))
def app(tmp_path, request, monkeypatch):
    from runtime import host_app
    import uitree_c
    new, paint = uitree_c._New, uitree_c.CEngine.paint

    def armed(*a):
        x = new(*a)
        x.fits_on(True)
        return x

    def seen(self, *a):
        r = paint(self, *a)
        TEXTS.update((f[-1], f[3:7]) for f in self.fits() or ())
        return r
    monkeypatch.setattr(uitree_c, "_New", armed)
    monkeypatch.setattr(uitree_c.CEngine, "paint", seen)
    TEXTS.clear()
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    folder = os.path.join(carts, "local.sides.moy")
    os.makedirs(folder)
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "id": "local.sides", "title": "Sides", "runtime": "python", "main": "main.py",
                   "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}, f)
    with open(os.path.join(folder, "main.py"), "w") as f:
        f.write(SRC)
    ws = host_app.build_workstation(carts, **SIZES[request.param])
    drv = host_app.ConsoleDriver(ws)
    ws_helpers.open_cart(ws, "Sides")
    ws_helpers.quiesce(ws)
    for _ in range(10):
        drv.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    yield ws, drv, SIZES[request.param].get("font_scale", 1)
    ws.spine.exit()





def _origin(ws):
    """Where the page's own (0, 0) stands on the glass."""
    win = getattr(ws.wm, "windows", {}).get("desktop")
    return win.content_rect()[:2] if win is not None else (0, 0)


def _text(ws, word):
    x, y, w, h = [b for t, b in TEXTS.items() if t.startswith(word)][0]
    ox, oy = _origin(ws)
    return ox + x, oy + y, w, h


def _value(app):
    """The value drawn on the row, its box on the glass."""
    ws, drv, fs = app
    word = {"a": "One", "b": "A second one", "c": "3", "d": "D, longer"}[ws.run.player.ns["s"].v]
    return _text(ws, word)


def _tap(app, x, y, kind):
    ws, drv, fs = app
    drv.hover(x, y)
    drv.frame(1 / 30)
    drv.touch(x, y)
    for _ in range(3):
        drv.frame(1 / 30)
    drv.touch_up()
    if kind == "touch":
        ws.pointer.touched = False
    for _ in range(4):
        drv.frame(1 / 30)


def _chevron(app, side):
    """The middle of the drawn chevron at `side` (-1, 1) of the value: the ink past the value's end."""
    ws, drv, fs = app
    x, y, w, h = _value(app)
    gw, px = ws.glass_canvas.w, bytes(drv.rgb888())

    def ink(at):
        return len({px[3 * (r * gw + at):3 * (r * gw + at) + 3] for r in range(y, y + h)}) > 1
    if ws.run.player.ns["s"].v == "d":              # cut: its end is the chevron's place on the row above
        two = [b for t, b in TEXTS.items() if t in ("Off", "On")][0]
        w = two[0] + two[2] - (x - _origin(ws)[0])
    near = x - 1 if side < 0 else x + w
    while not ink(near):
        near += side
    far = near
    while ink(far + side):
        far += side
    assert abs(far - near) < 12 * fs and abs(near - x) < w + 16 * fs, "no chevron beside the value"
    return (near + far) // 2, y + h // 2


@pytest.mark.parametrize("kind", ["keys", "touch"])
def test_each_side_of_a_cycle_goes_its_own_way(app, kind):
    import ui_draw
    ws, drv, fs = app
    ui_draw.input_kind(kind)
    s = ws.run.player.ns["s"]
    for _ in range(4):
        drv.frame(1 / 30)
    order = "abcd"

    def went(x, y, d):
        was, n = s.v, s.n
        _tap(app, x, y, kind)
        assert s.v == order[(order.index(was) + d) % 4] and s.n == n + 1, (was, s.v, x, y, d)
    for _ in range(5):                              # round past both ends
        went(*_chevron(app, -1), -1)
    for _ in range(5):
        went(*_chevron(app, 1), 1)
    while s.v != "b":
        went(*_chevron(app, 1), 1)
    for side in (-1, 1):                            # a finger beside the chevron, and the value's halves
        for off in (8 * fs * side, -10 * fs * side):
            x, y = _chevron(app, side)
            x = min(x + off, ws.glass_canvas.w - 1)
            went(x, y, side)
            went(*_chevron(app, -side), -side)
    x, y, w, h = _value(app)
    went(x - 90 * fs, y + h // 2, 1)                # the row past its label


def test_a_short_value_has_a_finger_on_each_side(app):
    """"3" between its chevrons: a tap a finger's half off either way is that side's."""
    ws, drv, fs = app
    s = ws.run.player.ns["s"]
    while s.v != "c":
        _tap(app, *_chevron(app, 1), "keys")
    x, y, w, h = _value(app)
    _tap(app, x + w // 2 - 18 * fs, y + h // 2, "keys")
    assert s.v == "b"
    _tap(app, *_chevron(app, 1), "keys")
    x, y, w, h = _value(app)
    _tap(app, x + w // 2 + 2 * fs, y + h // 2, "keys")
    assert s.v == "d"


@pytest.mark.parametrize("kind", ["keys", "touch"])
def test_a_stepper_has_the_same_two_sides(app, kind):
    import ui_draw
    ws, drv, fs = app
    ui_draw.input_kind(kind)
    s = ws.run.player.ns["s"]
    for side in (-1, -1, 1, 1, 1):
        x, y, w, h = _text(ws, "at %d" % s.at)
        was = s.at
        _tap(app, x + w // 2 + side * (w // 2 + 8 * fs), y + h // 2, kind)
        assert s.at == was + side
