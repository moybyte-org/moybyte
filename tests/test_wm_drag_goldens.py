"""A desk window's drag, frame by frame, on every buffer count.

The drag repaints little: each frame puts the desk back from its cache only
along the trail the window left in the buffer it draws into (the union of
the last N frames' extents, N the buffers the glass rotates through,
`WindowPaint._blit_backdrop_cache`), and stamps the windows from their own
buffers. Whatever that bookkeeping misses stays on the glass as a copy of
the window where it was: the ghosts an owner saw after a screen switch on
the Waveshare P4 (2026-12-06).

Two nets, over the two desk glasses as shipped (the Waveshare's 1024x600 and
the Guition's 1280x800, `test_shell_goldens.CONFIGS`) and 1, 2 and 3
presented buffers, each after a state that moves what the drag's restore
reads:

- the invariant: every frame of the drag, held, released and at rest, is the
  glass of a twin desk that draws the whole desk every frame
  (`backdrop_disabled`) into one buffer, so no buffer holds a stale copy of
  the window anywhere;
- the goldens: three of those frames (the drag halfway, its last held frame,
  the desk at rest after the release) hashed against bytes committed in
  `tests/shell_goldens/wm_drag.json`, the same on every buffer count.

The states: a desk with Calc's window (`calc`); the Editor's window opened
full screen and restored (`editor`); Settings full screen and the desk
shown again, by the board's switch (the Waveshare slides, the Guition cuts,
`screen`); the on-screen keyboard up under Settings (`keyboard`); Calc full
screen and restored (`restored`).

Re-baselining is a deliberate act, as the shell goldens':

    MOYBYTE_UPDATE_GOLDENS=1 .venv/bin/python -m pytest \
        tests/test_wm_drag_goldens.py -p no:xdist
"""

import json
import os
from pathlib import Path

import pytest

import pixel_goldens
from test_shell_goldens import CONFIGS as _ALL, UPDATE_ENV, _build, _cart_by_title, _quiesce
from ws_helpers import hold_ticks, make_drv, no_unlock_banner

GOLDEN_FILE = Path(__file__).resolve().parent / "shell_goldens" / "wm_drag.json"
REBASELINE_CMD = ("MOYBYTE_UPDATE_GOLDENS=1 .venv/bin/python -m pytest "
                  "tests/test_wm_drag_goldens.py -p no:xdist")

# The desk glasses as shipped, and each board's screen switch (ms of slide,
# None: a cut), as its moy_runtime.py names it (tests/test_screens.py pins those).
BOARDS = {
    "waveshare": ("p4_1024x600_cs2_fs1_windowed", 180),
    "guition": ("guition_p4_1280x800_windowed", None),
}
STATES = ("calc", "editor", "screen", "keyboard", "restored")
STEPS = 8                   # the drag's held moves
MOVE = (-64, 40)            # where the last one leaves the pointer
SHOTS = {"mid": STEPS // 2, "held": STEPS}   # held move -> golden name
REST = 6                    # frames after the release

_DT = 1 / 30
_NOW = [100000]


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """One clock for both desks, a frame's worth a frame."""
    hold_ticks(monkeypatch, _NOW)
    yield


class _Desk:
    """A console whose glass presents `bufs` buffers in turn: what each painted
    frame left is the glass, and the next frame draws into the buffer
    presented `bufs` frames back."""

    def __init__(self, tmp_path, config, slide, bufs, whole):
        ws = self.ws = _build(_ALL[config], tmp_path / "carts")
        no_unlock_banner(ws)
        ws.wallpaper.is_animating = lambda dt: False
        ws.home.open_desk()
        root = ws.wm.root_canvas
        root.SLIDE_MS = slide
        root.RETAINED_FRAMES = bufs
        ws.wm.backdrop_disabled = whole
        self.drv = make_drv(ws)
        self.bufs = bufs
        self.held = [bytes(root._buf)]

    def frame(self):
        ws = self.ws
        k = ws.frame_state.frames_drawn
        _quiesce(ws)
        self.drv.frame(_DT)
        if ws.frame_state.frames_drawn == k or self.bufs < 2:
            return
        root = ws.wm.root_canvas
        h = self.held
        h.append(bytes(root._buf))
        root._comp.last = h[-1]
        root._buf[:] = h[-self.bufs] if len(h) > self.bufs else h[0]
        del h[:-self.bufs]

    def glass(self):
        return self.held[-1] if self.bufs > 1 else bytes(self.ws.wm.root_canvas._buf)


def _frames(desks, n=8):
    for _ in range(n):
        _NOW[0] += 33
        for d in desks:
            d.frame()


def _each(desks, fn):
    for d in desks:
        fn(d.ws, d.drv)


def _full_and_back(ws, kind):
    win = ws.wm.windows[kind]
    if win.saved is None:
        ws.wm.toggle_max(win)
    return win


def _set_up(state, desks):
    """Bring both desks to `state`; the key of the window the drag moves."""
    if state == "editor":
        _each(desks, lambda ws, drv: ws.open_in_editor(_cart_by_title(ws, "Star Catcher")))
        _frames(desks)
        kind = desks[0].ws.wm.z_order[-1]
        assert desks[0].ws.wm.windows[kind].saved is not None, "the Editor opens full screen"
        _each(desks, lambda ws, drv: ws.wm.toggle_max(ws.wm.windows[kind]))
        _frames(desks)
        return kind
    if state == "keyboard":
        def name_row(ws, drv):
            ws.use_inputs([("touch", "touch"), ("ble", "keys")])
            ws.system.set("name", "")
            ws.open_settings()
            ws.settings_layer.show_row("name")
        _each(desks, name_row)
        _frames(desks)
        _each(desks, lambda ws, drv: drv.press("a"))     # the Name field's edit
        _frames(desks)
        assert all(d.ws.osk.shown for d in desks)
        return "settings"
    _each(desks, lambda ws, drv: ws.open(_cart_by_title(ws, "Calc")))   # Calc, a cart
    _frames(desks)
    if state == "screen":
        _each(desks, lambda ws, drv: ws.open_settings())
        _frames(desks)
        _each(desks, lambda ws, drv: _full_and_back(ws, "settings"))
        _frames(desks)
        _each(desks, lambda ws, drv: ws.screens.go(0))
        for _ in range(40):
            _frames(desks, 1)
            if not desks[0].ws.screens.slide.phase:
                break
        _frames(desks)
        assert desks[0].ws.screens.current() == 0
    elif state == "restored":
        _each(desks, lambda ws, drv: _full_and_back(ws, "desktop"))
        _frames(desks)
        _each(desks, lambda ws, drv: ws.wm.toggle_max(ws.wm.windows["desktop"]))
        _frames(desks)
    return "desktop"


def _drag(desks, kind, shot):
    """The window `kind` dragged by its title, every frame held to the
    twin's; `shot(name, glass)` takes the golden frames."""
    ws = desks[0].ws
    win = ws.wm.windows[kind]
    x0, y0 = win.x, win.y
    gx, gy = win.x + win.w // 2, win.y + win.title_h // 2
    _each(desks, lambda w, drv: drv.touch(gx, gy))
    _frames(desks, 1)
    names = {v: k for k, v in SHOTS.items()}
    for i in range(1, STEPS + REST + 2):
        if i <= STEPS:
            x, y = gx + MOVE[0] * i // STEPS, gy + MOVE[1] * i // STEPS
            _each(desks, lambda w, drv: drv.touch_drag(x, y))
        elif i == STEPS + 1:
            _each(desks, lambda w, drv: drv.touch_up())
        _frames(desks, 1)
        _same(desks, kind, i)
        if i in names:
            shot(names[i], desks[0].glass())
    shot("rest", desks[0].glass())
    assert win.x < x0 and win.y > y0, "the drag moved the window"


def _same(desks, kind, i):
    got, want = desks[0].glass(), desks[1].glass()
    if got == want:
        return
    ws = desks[0].ws
    w = ws.wm.root_canvas.w
    at = next(j for j in range(0, len(got), 2) if got[j:j + 2] != want[j:j + 2]) // 2
    x, y = at % w, at // w
    win = ws.wm.windows[kind]
    where = ("inside" if win.x <= x < win.x + win.w and win.y <= y < win.y + win.h
             else "OUTSIDE")
    raise AssertionError(
        "drag frame %d (%s, %d buffers) differs from the desk drawn whole at "
        "(%d, %d), %s the window's rect %r: a buffer holds what the drag "
        "should have put back" % (i, "held" if i <= STEPS else "released",
                                  desks[0].bufs, x, y, where,
                                  (win.x, win.y, win.w, win.h)))


def _updating(request):
    return bool(os.environ.get(UPDATE_ENV)
                or request.config.getoption("--update-goldens", default=False))


@pytest.mark.parametrize("bufs", (1, 2, 3))
@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("board", sorted(BOARDS))
def test_a_drag_shows_the_whole_desk_on_every_buffer(tmp_path, request, board, state, bufs):
    config, slide = BOARDS[board]
    desks = [_Desk(tmp_path / "drag", config, slide, bufs, False),
             _Desk(tmp_path / "whole", config, None, 1, True)]
    _frames(desks)
    kind = _set_up(state, desks)
    _same(desks, kind, 0)
    key = "%s/%s" % (board, state)
    got = {}
    frames = {}

    def shot(name, glass):
        got[name] = pixel_goldens.digest(glass)
        frames[name] = glass
    _drag(desks, kind, shot)

    table = json.loads(GOLDEN_FILE.read_text()) if GOLDEN_FILE.exists() else {}
    if _updating(request):
        assert not hasattr(request.config, "workerinput"), (
            "re-baselining under xdist has every worker rewrite the file:\n    "
            + REBASELINE_CMD)
        table[key] = got
        GOLDEN_FILE.write_text(json.dumps(table, indent=1, sort_keys=True) + "\n")
        return
    want = table.get(key)
    assert want is not None, "no drag goldens for %s; record them:\n    %s" % (key, REBASELINE_CMD)
    w, h = _ALL[config]["sys_size"]
    pngs = [pixel_goldens.check(name, got[name], want.get(name),
                                lambda b=frames[name]: pixel_goldens.rgb565_rows(b, w, h), w, h)
            for name in sorted(got)]
    moved = [name for name in sorted(got) if got[name] != want.get(name)]
    assert not moved, (
        "the drag's frames moved (%s, %s, %d buffers): %s. Re-baseline only if "
        "you can say which pixel moved and why:\n    %s%s"
        % (board, state, bufs, ", ".join(moved), REBASELINE_CMD, pixel_goldens.message(pngs)))


def test_the_goldens_file_covers_exactly_the_matrix(request):
    if _updating(request):
        pytest.skip("re-baselining")
    table = json.loads(GOLDEN_FILE.read_text())
    assert sorted(table) == sorted("%s/%s" % (b, s) for b in BOARDS for s in STATES)
    for key, shots in table.items():
        assert sorted(shots) == sorted(list(SHOTS) + ["rest"]), key
