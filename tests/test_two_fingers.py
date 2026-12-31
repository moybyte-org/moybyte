"""Two fingers on the glass (runtime/shell/two_fingers.py, #242): moved
together they scroll what the wheel scrolls and pan the views that zoom,
spread or pinched they zoom those views, and the first finger's press they
take never draws, selects or taps. A game keeps the raw contacts.

The first finger is the harness's pointer (`touch`, `touch_drag`); the
second is a contact of a source of its own, as a board's second finger is
a contact the pointer does not follow."""
import os
import sys

import pytest

from web_host import import_web_boot

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from runtime import host_app                # noqa: E402
from runtime import moy_input as mi         # noqa: E402
from runtime import ui_draw                 # noqa: E402
from ws_helpers import install_shape        # noqa: E402

DT = 1 / 30
TOUCH = (("touch", "touch"), ("ble", "keys"))      # the P4's inputs: its glass, a keyboard


@pytest.fixture(autouse=True)
def _keys_after():
    yield
    ui_draw.input_kind("keys")
    ui_draw.hint_kind("keys")


@pytest.fixture
def desk(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.use_inputs(list(TOUCH))
    ws.home.open_desk()
    ws.open_in_editor(install_shape(ws, "sky_run"))
    drv = host_app.ConsoleDriver(ws)
    for _ in range(3):
        drv.frame(DT)
    return ws, drv


def _key(drv, code, mods=0):
    if mods:
        drv.set_mods(mods)
        drv.frame(DT)
    drv.key_down(code, mods)
    drv.frame(DT)
    drv.key_up(code, mods)
    drv.frame(DT)
    if mods:
        drv.set_mods(0)
        drv.frame(DT)


class Hand:
    """Two fingers as a board's touch driver reports them: one source's
    contacts, the first PRIMARY (the pointer, which the harness places as
    the driver's sample does), the second a contact the pointer does not
    follow."""

    def __init__(self, ws, drv):
        self.ws = ws
        self.drv = drv
        self.src = ws.input.source("glass")
        self.ids = [0, 0]
        self.at = [None, None]

    def _write(self, edge=(False, False)):
        rows = []
        for k in range(2):
            if self.at[k] is not None:
                f = (mi.C_PRIMARY if k == 0 else 0) | (mi.C_EDGE if edge[k] else 0)
                rows.append((self.at[k][0], self.at[k][1], self.ids[k], f))
        self.src.contacts(rows)

    def frames(self, n=1):
        for _ in range(n):
            self.drv.frame(DT)

    def first(self, a):
        self.ids[0] = mi.contact_id()
        self.at[0] = a
        self._write((True, False))
        self.drv.touch(*a)

    def second(self, b):
        self.ids[1] = mi.contact_id()
        self.at[1] = b
        self._write((False, True))

    def down(self, a, b, apart=1):
        """The first finger down at `a`, the second at `b` `apart` frames
        later (0: in the same frame)."""
        self.first(a)
        if apart:
            self.frames(apart)
        self.second(b)
        self.frames()

    def move(self, a, b, frames=1):
        self.at = [a, b]
        self._write()
        self.drv.touch_drag(*a)
        self.frames(frames)

    def glide(self, a, b, d, steps):
        """Both fingers moved by (dx, dy) a step, `steps` frames."""
        for k in range(1, steps + 1):
            self.move((a[0] + d[0] * k, a[1] + d[1] * k), (b[0] + d[0] * k, b[1] + d[1] * k))

    def up(self):
        self.at = [None, None]
        self._write()
        self.drv.touch_up()
        self.frames(3)


def _pane(d, content):
    return next(r for pane, r, _p in d.panes() if content in pane)


def _middle(d, r):
    ox, oy = d._origin()
    return ox + r[0] + r[2] // 2, oy + r[1] + r[3] // 2


# -- the text views ---------------------------------------------------------------------


@pytest.mark.parametrize("apart", [0, 1])
def test_two_fingers_scroll_the_code_and_leave_the_caret(desk, apart):
    ws, drv = desk
    _key(drv, ord("3"), 1)                       # Code
    d = ws.editor_desk
    ed = ws.editor
    ed.set_text("\n".join("v%d = 1" % i for i in range(300)))
    for _ in range(3):
        drv.frame(DT)
    x, y = _middle(d, _pane(d, "code"))
    h = Hand(ws, drv)
    a, b = (x - 40, y + 100), (x + 40, y + 100)
    h.down(a, b, apart)
    assert ws.input.fingers is not None and ws.fingers.taken
    h.glide(a, b, (0, -20), 10)                  # both up 200 px: the code down
    h.up()
    for _ in range(20):
        drv.frame(DT)
    assert ed.top > 0, "two fingers moved up did not scroll the code"
    assert (ed.row, ed.col) == (0, 0) and not ed.has_selection(), "the press reached the code"
    assert ws.input.fingers is None and not ws.fingers.taken


# -- Paint --------------------------------------------------------------------------------


@pytest.fixture
def paint(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.use_inputs(list(TOUCH))
    ws.home.open_desk()
    drv = host_app.ConsoleDriver(ws)
    drv.frame(DT)
    assert ws.spine.open_app(ws.app("artwork"))
    for _ in range(3):
        drv.frame(DT)
    app = ws.app("artwork")
    ws.ach.toast = None
    x, y, w, h = ws.wm.windows["artwork"].content_rect()
    return ws, drv, app, (x + w // 2, y + h // 2)


@pytest.mark.parametrize("apart", [0, 1])
def test_two_fingers_pan_the_drawing_and_draw_nothing(paint, apart):
    ws, drv, app, (x, y) = paint
    d = app.doc
    app.zoom = 16                               # 4x: room to pan
    app.pan[0] = app.pan[1] = 200
    drv.frame(DT)
    before = bytes(d.pix)
    marks = len(d.history)
    pan = list(app.pan)
    h = Hand(ws, drv)
    a, b = (x - 60, y), (x + 60, y)
    h.down(a, b, apart)
    h.glide(a, b, (10, 6), 10)
    h.up()
    from runtime.paint_app import UNIT
    q = app._scale()
    assert abs((pan[0] - app.pan[0]) - 100 * UNIT // q) <= 1 \
        and abs((pan[1] - app.pan[1]) - 60 * UNIT // q) <= 1, "the drawing did not follow the fingers"
    assert bytes(d.pix) == before and len(d.history) == marks, "the press drew"


def test_two_fingers_spread_zoom_the_drawing_in_and_pinched_out(paint):
    ws, drv, app, (x, y) = paint
    z = app._scale()
    h = Hand(ws, drv)
    h.down((x - 40, y), (x + 40, y))
    for k in range(1, 11):
        h.move((x - 40 - 12 * k, y), (x + 40 + 12 * k, y))
    assert app._scale() > z, "spread fingers did not zoom in"
    zin = app._scale()
    for k in range(9, -1, -1):
        h.move((x - 40 - 12 * k, y), (x + 40 + 12 * k, y))
    h.up()
    assert app._scale() < zin, "pinched fingers did not zoom out"


def test_one_finger_still_draws_after_its_wait(paint):
    ws, drv, app, (x, y) = paint
    d = app.doc
    before = bytes(d.pix)
    h = Hand(ws, drv)
    h.first((x, y))
    h.frames(1)
    assert bytes(d.pix) == before, "the press did not wait for a second finger"
    h.frames(3)
    h.at = [(x + 30, y), None]
    h._write()
    drv.touch_drag(x + 30, y)
    h.frames(2)
    h.up()
    assert bytes(d.pix) != before, "one finger drew nothing"


# -- a page of rows (the toolkit's engine) -------------------------------------------------


def _settings(tmp_path):
    from test_settings_scroll import _band, _drv, _ws
    ws = _ws(tmp_path, ota=True)
    ws.use_inputs(list(TOUCH))
    drv = _drv(ws)
    lay = ws.layout
    for _ in range(3):
        drv.frame(1 / 30)
    _x, y, _w, h = ws.settings_layer._host.box("wifi")
    wifi = (lay.cx + lay.cw // 2, y + h // 2)
    return ws, drv, wifi, lambda: _band(ws)


def _opened(ws):
    sl = ws.settings_layer
    return any(sl.showing(k) for k in ("wifi", "bt", "crash", "tz"))


@pytest.mark.parametrize("apart", [0, 1, 3])
def test_two_fingers_on_a_row_tap_nothing(tmp_path, apart):
    """However late the second finger lands -- in the first finger's wait,
    or after the row saw the press (`apart` 3 is past HOLD_MS) -- the
    release opens nothing."""
    ws, drv, (x, y), _band = _settings(tmp_path)
    h = Hand(ws, drv)
    h.down((x, y), (x + 80, y), apart)
    h.frames(3)
    h.up()
    assert not _opened(ws), "two fingers tapped the row"


def test_one_finger_lifted_in_its_wait_still_taps(tmp_path):
    ws, drv, (x, y), _band = _settings(tmp_path)
    h = Hand(ws, drv)
    h.first((x, y))
    h.frames(1)
    h.up()
    assert ws.settings_layer.showing("wifi"), "a quick tap was lost in the wait"


@pytest.mark.parametrize("held", [1, 4])
def test_a_press_the_driver_cancels_taps_nothing(tmp_path, held):
    """A palm the touch driver rejects after its first contact pressed (the
    pointer's `cancel`): in the press's wait (1 frame) it is never seen, and
    a press the row already holds (4, past HOLD_MS) releases tapping nothing."""
    ws, drv, (x, y), _band = _settings(tmp_path)
    h = Hand(ws, drv)
    h.first((x, y))
    h.frames(held)
    h.at = [None, None]
    h._write()
    drv.touch_cancel()
    h.frames(3)
    assert not _opened(ws), "the rejected press tapped the row"


def test_two_fingers_scroll_the_rows(tmp_path):
    ws, drv, (x, y), band = _settings(tmp_path)
    lay = ws.layout
    top = band()
    y = lay.cy + lay.ch * 2 // 3
    h = Hand(ws, drv)
    a, b = (x - 50, y), (x + 50, y)
    h.down(a, b, 0)
    h.glide(a, b, (0, -12), 10)
    h.up()
    for _ in range(30):
        drv.frame(DT)
    assert band() != top, "two fingers did not scroll the rows"
    assert not _opened(ws)


# -- the map, the scene and the sprite on the desk ----------------------------------------


def _spread(h, x, y, frames=10, by=12, start=40):
    h.down((x - start, y), (x + start, y))
    for k in range(1, frames + 1):
        h.move((x - start - by * k, y), (x + start + by * k, y))


def test_two_fingers_zoom_and_pan_the_map(desk):
    ws, drv = desk
    d = ws.editor_desk
    _key(drv, ord("4"), 1)                       # Art: the Map beside the Sprite
    x, y = _middle(d, _pane(d, "map"))
    mu = ws.map_ui
    z = mu.map_zoom
    h = Hand(ws, drv)
    _spread(h, x, y)
    h.up()
    assert mu.map_zoom > z, "spread fingers did not zoom the map in"
    me = mu.mapedit
    me.cam_x = me.cam_y = 8
    cam = (me.cam_x, me.cam_y)
    a, b = (x - 60, y), (x + 60, y)
    h.down(a, b)
    h.glide(a, b, (-15, -15), 10)                # the map dragged up and left
    h.up()
    assert me.cam_x > cam[0] and me.cam_y > cam[1], "the map did not follow the fingers"


def test_two_fingers_pan_the_scene_and_pinch_it_out(desk):
    ws, drv = desk
    d = ws.editor_desk
    _key(drv, ord("5"), 1)                       # World
    x, y = _middle(d, _pane(d, "scene"))
    su = ws.scene_ui
    su.scene_zoom = len(su.layout.zooms) - 1     # zoomed in: room to pan
    se = su.sceneedit
    se.cam_x = se.cam_y = 0
    h = Hand(ws, drv)
    a, b = (x - 60, y), (x + 60, y)
    h.down(a, b)
    h.glide(a, b, (-12, 0), 10)
    h.up()
    assert se.cam_x > 0, "the scene did not follow the fingers"
    z = su.scene_zoom
    h.down((x - 200, y), (x + 200, y))
    for k in range(1, 11):
        h.move((x - 200 + 16 * k, y), (x + 200 - 16 * k, y))
    h.up()
    assert su.scene_zoom < z, "pinched fingers did not zoom the scene out"


def test_two_fingers_zoom_the_sprite_grid_and_draw_nothing(desk):
    ws, drv = desk
    d = ws.editor_desk
    _key(drv, ord("4"), 1)                       # Art: the Sprite
    pe = ws.paint
    pe.size = pe.SIZES[-1]                       # the largest: a spread steps it down
    drv.frame(DT)
    pane, r = next((p, r) for p, r, _p in d.panes() if "paint" in p)
    body = d._body(r, d._unit(), pane)
    ox, oy = d._origin()
    g = ws.paint_layer.rect_of("grid")
    x, y = ox + body[0] + g[0] + g[2] // 2, oy + body[1] + g[1] + g[3] // 2
    before = bytes(pe.sheet.pix)
    gen = pe.sheet.gen
    size = pe.size
    h = Hand(ws, drv)
    _spread(h, x, y, by=8)
    h.up()
    assert pe.size < size, "spread fingers did not zoom the sprite grid in"
    assert bytes(pe.sheet.pix) == before and pe.sheet.gen == gen, "the press drew"


# -- a game keeps its fingers ---------------------------------------------------------------


def test_a_game_gets_both_fingers_raw_and_no_gesture(tmp_path):
    from test_cart_needs import PY_SRC, _glass, _play, _slots_py
    ws, drv = _play(tmp_path, "Slots", PY_SRC)
    h = Hand(ws, drv)
    a, b = _glass(ws, 40, 50), _glass(ws, 200, 120)
    h.first(a)
    h.frames(1)
    assert _slots_py(ws)[0] is not None and _slots_py(ws)[0][3], "the game's press waited"
    h.second(b)
    h.frames(2)
    got = _slots_py(ws)
    assert got[0][3] and got[1] == (200, 120, False, True), got
    assert not ws.fingers.taken and ws.input.fingers is None
    h.move(_glass(ws, 60, 50), _glass(ws, 220, 120), 2)
    assert ws.input.wheel_y == 0 and ws.input.wheel_x == 0
    h.up()


def test_a_host_whose_pointer_is_no_contact_reads_its_pointer(desk):
    """The pointer placed by its host alone (no PRIMARY contact), the second
    finger a contact: the fingers still scroll, and where the recogniser
    left the pointer stands for a first finger that sent no news."""
    ws, drv = desk
    _key(drv, ord("3"), 1)
    d = ws.editor_desk
    ed = ws.editor
    ed.set_text("\n".join("v%d = 1" % i for i in range(300)))
    drv.frame(DT)
    x, y = _middle(d, _pane(d, "code"))
    src = ws.input.source("finger2")
    cid = mi.contact_id()
    drv.touch(x - 40, y + 100)
    src.contacts([(x + 40, y + 100, cid, mi.C_EDGE)])
    drv.frame(DT)
    assert ws.fingers.taken
    for k in range(1, 11):
        drv.touch_drag(x - 40, y + 100 - 20 * k)
        src.contacts([(x + 40, y + 100 - 20 * k, cid, 0)])
        drv.frame(DT)
        drv.frame(DT)                            # a frame the first finger sent nothing
    src.contacts([])
    drv.touch_up()
    for _ in range(20):
        drv.frame(DT)
    assert ed.top > 0 and (ed.row, ed.col) == (0, 0)
    assert not ws.fingers.taken


# -- the browser's page ------------------------------------------------------------------


def test_a_pages_two_fingers_scroll_the_code(desk):
    """The page's pointer events and its contacts (web_input.PageContacts)
    as the worker applies them: the same fingers, the same scroll."""
    for p in ("firmware/web_runner", "device", "runtime"):
        d = os.path.join(ROOT, p)
        if d not in sys.path:
            sys.path.insert(0, d)
    try:
        web_boot = import_web_boot()
    except Exception as exc:  # noqa: BLE001 -- a wasm-only dep would skip, not fail
        pytest.skip("web_boot not importable on the host: %s" % exc)
    from runtime import web_input
    ws, drv = desk
    _key(drv, ord("3"), 1)
    d = ws.editor_desk
    ed = ws.editor
    ed.set_text("\n".join("v%d = 1" % i for i in range(300)))
    drv.frame(DT)
    page = web_input.PageContacts(ws.input.source("touch"), 5)
    sink = web_boot._PointerSink(drv)

    def send(*events):
        web_input.apply_events(list(events), drv.input, sink, on_touch=page.heard)
        drv.frame(DT)

    x, y = _middle(d, _pane(d, "code"))
    y += 100
    send({"type": "down", "x": x - 40, "y": y},
         {"type": "tdown", "id": 1, "x": x - 40, "y": y, "p": True})
    send({"type": "tdown", "id": 2, "x": x + 40, "y": y})
    assert ws.fingers.taken
    for k in range(1, 11):
        send({"type": "move", "x": x - 40, "y": y - 20 * k},
             {"type": "tmove", "id": 1, "x": x - 40, "y": y - 20 * k},
             {"type": "tmove", "id": 2, "x": x + 40, "y": y - 20 * k})
    send({"type": "tup", "id": 2})
    send({"type": "up"}, {"type": "tup", "id": 1})
    for _ in range(20):
        drv.frame(DT)
    assert ed.top > 0 and (ed.row, ed.col) == (0, 0)
    assert not ws.fingers.taken and not ws.pointer.down


def test_two_fingers_on_the_sheet_pick_no_sprite(desk):
    ws, drv = desk
    d = ws.editor_desk
    for n in "123456":
        _key(drv, ord(n), 1)
        if any("sheet" in p for p, _r, _p in d.panes()):
            break
    else:
        pytest.skip("no workspace shows the Sheet")
    x, y = _middle(d, _pane(d, "sheet"))
    cur = d._cur_sprite()
    h = Hand(ws, drv)
    a, b = (x - 30, y), (x + 30, y)
    h.down(a, b)
    h.glide(a, b, (0, -8), 6)
    h.up()
    assert d._cur_sprite() == cur, "two fingers on the sheet picked a sprite"


def test_a_finger_on_the_touch_pad_stays_the_pads(tmp_path):
    """Beside a desk game window the pad's stick takes the first finger at
    once (no wait), and a second finger beside it makes no gesture."""
    from test_touch_pad import COUNTER, _play
    ws, drv = _play(tmp_path, title="Counter", src=COUNTER, console=False)
    tp = ws.tpad
    assert tp.shows()
    h = Hand(ws, drv)
    h.first((tp.cx, tp.cy))
    h.frames(1)
    assert tp.grab != 0, "the pad's press waited"
    h.second((tp.cx + 200, tp.cy))
    h.frames(2)
    assert not ws.fingers.taken and ws.input.fingers is None and tp.grab != 0
    h.up()
