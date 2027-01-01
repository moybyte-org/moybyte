"""The glass around a game the kernel has in front, in every buffer.

A DSI board shows its two or three buffers in turn, and the front draws the
game alone into each: what stands around it is what the console's last
frames left there (or the bezel the bind cleared them to). A folding board
shows its last frame's glass around the game. So the front may
take a game once every buffer holds the same surround, and these tests turn
a ring of buffers as the panel does, run the board's binder over it, and
compare the buffers around the game once the front has it: the touch pad
going for a key and coming back for a touch, and a game that changes the
size of its picture, which moves it.
"""

import array

import pytest

import test_front_bind as front
from runtime import ui_draw
from test_front_bind import _keys_after, mp  # noqa: F401 -- fixtures
from ws_helpers import open_cart

DT = front.DT

P4 = {"sys_size": (1024, 600), "windowed": True, "panel_diagonal_in": 7.0}
UPRIGHT = {"sys_size": (800, 1280), "windowed": True, "panel_diagonal_in": 10.1}
S3 = {"sys_size": (320, 480), "panel_diagonal_in": 3.5}
# the glass, its buffers, and whether the game plays on the desk or in console mode
GLASSES = {
    "folded": (S3, 2, False),
    "folded, sideways": (dict(S3, sys_size=(480, 320)), 2, False),
    "upright, three": (UPRIGHT, 3, False),
    "upright, two": (UPRIGHT, 2, False),
    "upright, three, desk": (UPRIGHT, 3, True),
    "upright, two, desk": (UPRIGHT, 2, True),
    "sideways, three": (P4, 3, False),
    "sideways, three, desk": (P4, 3, True),
}

SIZES = """
n = 0
function _update() n = n + 1 end
function _draw() cls(8 + n % 4) end
"""
MANIFEST = ('{"format": "moy-1", "title": "Sizes", "main": "main.lua", '
            '"canvas": "320x240", "fps": 30, "input": ["buttons"]}')


class _Ring:
    """A console on a glass of `n` buffers shown in turn, `Sizes` playing
    full screen in the kernel's front."""

    def __init__(self, kind, tmp_path, mp, monkeypatch):
        kw, n, desk = GLASSES[kind]
        fold = not kw.get("windowed")
        monkeypatch.setitem(front.SHAPES, kind, (kw, fold))
        cart = tmp_path / "carts" / "sizes.moy"
        cart.mkdir(parents=True)
        (cart / "manifest.json").write_text(MANIFEST)
        (cart / "main.lua").write_text(SIZES)
        self.mp = mp
        self.ws, self.drv, self.glass = front._console(kind, tmp_path, mp, desk)
        ws = self.ws
        ws.pointer.visible = False
        ws.bar_layer.clock_text = lambda: "10:30"
        ws.wallpaper.is_animating = lambda dt: False
        ui_draw.input_kind("touch")
        sc = ws.sys_canvas
        sc.SCALE_16THS = not fold
        sc.RETAINED_FRAMES = n
        self.bufs = [bytearray(sc._buf) for _ in range(n)]
        self.back = 0
        bind = self.glass.front

        def board(comp, g, frames):
            took = bind(comp, g, frames)
            bezel, keep = g[7:9] if fold else g[6:8]
            if not keep:                # the bezel, every buffer once
                every = (array.array("H", [bezel]) * (len(sc._buf) // 2)).tobytes()
            elif fold:                  # every flush shows the last frame's glass
                every = sc._comp.last
            else:
                return took
            for b in (*self.bufs, sc._buf):
                b[:] = every
            return took

        self.glass.front = board
        self.frames(20)
        open_cart(ws, "Sizes")
        self.until_front()
        if desk:
            win = ws.wm.windows["desktop"]
            if not win.full():
                self.handed()
                ws.wm.full_key()
                self.frames(1)
                self.until_front()
            assert win.full()

    def frames(self, n):
        """`n` loop frames: the console's while the front has no game, each
        drawn one into the next buffer of the ring."""
        ws, sc = self.ws, self.ws.sys_canvas
        for _ in range(n):
            if self.mp.front_live():
                return
            was = ws.frame_state.frames_drawn
            self.drv.frame(DT)
            if ws.frame_state.frames_drawn == was:
                continue
            self.bufs[self.back][:] = sc._buf
            sc._comp.last = bytes(sc._buf)
            self.back = (self.back + 1) % len(self.bufs)
            sc._buf[:] = self.bufs[self.back]

    def until_front(self, n=40):
        """The console's frames till the front has the game again."""
        was = self.ws.frame_state.frames_drawn
        self.frames(n)
        assert self.ws.run.player.front and self.mp.front_live(), "not in the front"
        return self.ws.frame_state.frames_drawn - was

    def handed(self):
        """The front gives the console its frame back, as it does for an
        input of another kind taken up."""
        assert self.mp.front_back() and self.mp.front_frame(33, 33333) == -1

    def key(self, name):
        """`name` pressed on a keyboard, the input in use from then on."""
        self.handed()
        self.drv.hold(name, True, source="ble")
        self.frames(1)
        self.drv.hold(name, False, source="ble")

    def touch(self):
        """A tap on the middle of the game's picture."""
        self.handed()
        ox, oy, s = self.ws.wm.viewport()
        self.drv.touch(int(ox + 160 * s), int(oy + 120 * s))
        self.frames(1)
        self.drv.touch_up()

    def around(self):
        """Each buffer's pixels around the game's picture."""
        sc = self.ws.sys_canvas
        ox, oy, s = self.ws.wm.viewport()
        w, h = int(320 * s), int(240 * s)
        row = 2 * sc._stride
        out = []
        for b in self.bufs:
            out.append(b"".join(bytes(b[y * row:(y + 1) * row]) if not oy <= y < oy + h
                                else bytes(b[y * row:y * row + 2 * ox])
                                + bytes(b[y * row + 2 * (ox + w):(y + 1) * row])
                                for y in range(sc._bh)))
        return out

    def same(self):
        """The surround every buffer holds."""
        got = self.around()
        odd = [i for i in range(1, len(got)) if got[i] != got[0]]
        assert not odd, "buffers %s hold another surround than the first" % odd
        return got[0]

    def bare(self):
        """Every buffer holds one colour around the game."""
        px = self.same()
        assert px == px[:2] * (len(px) // 2), "something stands around the game"


@pytest.mark.parametrize("kind", sorted(GLASSES))
def test_the_pad_goes_from_every_buffer_for_a_key_and_comes_back(tmp_path, mp, monkeypatch, kind):
    r = _Ring(kind, tmp_path, mp, monkeypatch)
    tp = r.ws.tpad
    assert tp.shows()
    beside = r.same()
    for _ in range(3):
        r.key("left")
        r.until_front()
        assert not tp.on
        r.bare()
        r.touch()
        r.until_front()
        assert tp.shows()
        assert r.same() == beside


@pytest.mark.parametrize("touched", (True, False), ids=("touch", "keys"))
@pytest.mark.parametrize("kind", sorted(GLASSES))
def test_a_picture_of_another_size_leaves_nothing_around_the_game(tmp_path, mp, monkeypatch,
                                                                  kind, touched):
    r = _Ring(kind, tmp_path, mp, monkeypatch)
    if not touched:
        r.key("left")
        r.until_front()
    want = r.same()
    r.handed()
    for view in ((240, 160), None):
        r.ws.run.player._front_want = True
        r.ws.run.view = view            # what the run's `view` leaves
        r.frames(5)
    r.until_front()
    assert r.same() == want


@pytest.mark.parametrize("kind", [k for k in sorted(GLASSES) if k.endswith("desk")])
def test_a_game_in_a_window_leaves_no_old_picture_around_a_smaller_one(tmp_path, mp, monkeypatch,
                                                                       kind):
    """The console's own frames draw the game alone, but where its place moved."""
    r = _Ring(kind, tmp_path, mp, monkeypatch)
    ws = r.ws
    r.handed()
    ws.front_bind = lambda: False
    ws.wm.full_key()
    r.frames(12)
    win = ws.wm.windows["desktop"]
    assert not win.full() and not ws.frame_state.dirty
    ws.run.view = (300, 100)
    r.frames(12)
    sc = ws.sys_canvas
    cx, cy, cw, _ch = win.content_rect()
    assert ws.wm.viewport()[1] > cy, "the picture leaves rows of its window"
    for b in r.bufs:
        at = 2 * (cy * sc._stride + cx)
        assert bytes(b[at:at + 2 * cw]) == bytes(2 * cw), "the larger picture's first row"
