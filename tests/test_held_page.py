"""The page held under a dialog (`ui_host.Hold`, docs/surface_model_v1.md
§14.5): while the pause or stop card stands over a run, a frame puts the
frame under it back washed instead of drawing it and its wash.

Each case runs a scripted session twice, on one and two buffers presented in
turn, as a board's framebuffers are: once as it ships, and once with the
hold off and the dialog washing the page itself (every frame draws the
page, as before there was a hold), and holds the first's
glass, picture by picture, to the second's bytes -- and that the hold put
the page back on most of the session's frames, so it cannot silently stop."""

import pytest

from runtime import host_app, ui_draw, ui_host
from ws_helpers import no_unlock_banner, open_cart, quiesce

# A game whose frames are a function of its frame count alone.
_GAME = (
    "t = 0\n"
    "def _update(dt):\n"
    "    global t\n"
    "    t += 1\n"
    "def _draw():\n"
    "    cls(1)\n"
    "    for i in range(8):\n"
    "        rect((t * 3 + i * 40) % 300, i * 28, 30, 20, 8 + i)\n")


class _Key:
    last_key = 0

    def __init__(self, n):
        self.n = n

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, n):
        return n == self.n


def _cart(ws, title):
    for cart in ws.carts.all:
        if cart.get("title") == title:
            return cart
    raise AssertionError(title)


def _console(tmp_path, monkeypatch, bufs, ref, windowed, force=True):
    """A console whose presented frames are kept (`shots`) on `bufs`
    buffers presented in turn; `ref`: the page drawn on every frame and
    the dialog washing it. `force`: every frame paints (else only those
    the gate lets through, as on a board). `puts` counts the frames that
    put the held page back, the first frames that took the page from the
    last frame (`Hold.last`), and the dialogs' rows frames, which left
    the page as it was (`ui_host.Hold`)."""
    puts = [0, 0, 0]
    real = ui_draw.Hold.put
    real_last = ui_draw.Hold.last

    def put(self, *a, **k):
        if ref:
            return False
        got = real(self, *a, **k)
        puts[0] += got
        return got

    def last(self, *a, **k):
        if ref:
            return False
        got = real_last(self, *a, **k)
        puts[1] += got
        return got
    monkeypatch.setattr(ui_draw.Hold, "put", put)
    monkeypatch.setattr(ui_draw.Hold, "last", last)
    if ref:
        # the dialog washes the page itself, as one with no held page did,
        # and draws whole on every frame
        monkeypatch.setattr(ui_host, "wash_page", lambda *a: (0, 0, 0, 0))
        monkeypatch.setattr(ui_host, "NO_WASH", None)
        monkeypatch.setattr(ui_draw.Hold, "ok", lambda self, plan: False)
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    host_app.moy_carts.create("Stripes", carts, src=_GAME, type="game")
    if windowed:
        ws = host_app.build_workstation(carts, sys_size=(1024, 600),
                                        font_scale=1, windowed=True, panel_diagonal_in=7.0)
    else:
        ws = host_app.build_workstation(carts)
    ws.bar_layer.clock_text = lambda: "10:30"
    no_unlock_banner(ws)
    quiesce(ws)
    drv = host_app.ConsoleDriver(ws)
    root = ws.wm.root_canvas if windowed else ws.sys_canvas
    root.RETAINED_FRAMES = bufs
    held = [bytes(root._buf)]
    shots = []

    def frame(n=1):
        for _ in range(n):
            k = ws.frame_state.frames_drawn
            if force:
                ws.mark_dirty()
            drv.frame(1 / 30)
            if ws.frame_state.frames_drawn == k:
                continue
            if ws.frame_change == "rows":
                puts[2] += 1
            held.append(bytes(root._buf))
            shots.append(held[-1])
            if bufs > 1:
                root._comp.last = held[-1]
                root._buf[:] = held[-bufs] if len(held) > bufs else held[0]
            del held[:-bufs]
    frame.drv = drv
    return ws, frame, shots, puts


def _cards(ws, frame):
    """The pause card over a running game moved along, resumed; then the
    stop card over a run that crashed, moved along."""
    open_cart(ws, "Stripes")
    frame(6)
    ws.pause.show()
    frame(3)
    for n in ("down", "down", "up"):
        ws.pause.handle_input(_Key(n))
        frame(2)
    ws.pause.close()
    frame(4)
    ws.cart_error = "boom"
    frame(4)
    assert ws.pause.open and ws.pause.stopped
    for n in ("down", "up", "down"):
        ws.pause.handle_input(_Key(n))
        frame(2)


@pytest.mark.parametrize("bufs", (1, 2))
def test_the_cards_over_a_run_keep_its_frame_washed(tmp_path, monkeypatch, bufs):
    got = []
    for ref in (False, True):
        ws, frame, shots, puts = _console(tmp_path / str(ref), monkeypatch, bufs, ref,
                                          False)
        _cards(ws, frame)
        got.append((shots, puts[0]))
    (shots, puts), (want, _none) = got
    assert len(shots) == len(want)
    for i, (a, b) in enumerate(zip(shots, want)):
        assert a == b, "frame %d of %d differs from the frame washed" % (i, len(shots))
    assert puts >= 12, "the washed frame was put back on %d frames" % puts


def test_the_held_page_is_held_under_its_card_and_a_card_mints_it_again(tmp_path, monkeypatch):
    """The frame under the pause card is a ledger cache (moy_mem.HELD_PAGE),
    held while the card is up: the drops pass it then, take it once the
    card closes, and the next card makes it again."""
    from runtime import moy_mem as mm
    ws, frame, shots, puts = _console(tmp_path, monkeypatch, 1, False, False)
    open_cart(ws, "Stripes")
    frame(3)
    ws.pause.show()
    frame(2)
    kept = ws.held_pages[2]
    assert kept is not None and kept.live
    while mm.drop_next():
        pass
    assert kept.live, "held while the card is up"
    ws.pause.close()
    frame(2)
    while mm.drop_next():
        pass
    assert not kept.live
    ws.pause.show()
    frame(2)                            # the frame washed, and held again
    assert ws.held_pages[2] is not None and ws.held_pages[2].live


def test_a_held_layer_with_no_room_is_asked_once_a_modal(tmp_path, monkeypatch):
    """A hold layer the ledger has no headroom for: the modal draws as one
    with no held page does, and the layer is not asked for again until the
    modal closes -- each refusal is counted, and the idle frames before a
    card and every still frame of a dialog ask -- after which the next
    modal asks once more."""
    from runtime import moy_mem as mm
    ws, frame, shots, puts = _console(tmp_path, monkeypatch, 1, False, False, force=False)
    cv = ws.sys_canvas
    asks = []
    real = cv.new_cache

    def new_cache(w, h, order):
        if (w, h) == (cv.w, cv.h):
            asks.append(1)
            mm.chaos(mm.CHAOS_REFUSE)
            try:
                return real(w, h, order)
            finally:
                mm.chaos(mm.CHAOS_OFF)
        return real(w, h, order)
    monkeypatch.setattr(cv, "new_cache", new_cache)
    ws.launcher_layer._lib_unsupported = True     # the home's own mint: not a hold's
    open_cart(ws, "Stripes")
    frame(3)
    ws.pause.show()
    frame(2)
    opened = len(asks)
    assert opened == 2, asks           # the card's first frame: the frame kept, the page washed
    frame(4)
    ws.mark_dirty()
    frame(4)
    for _ in range(10):
        frame.drv.frame(1 / 30)        # idle frames: the card's mint asks on them
    assert len(asks) == opened, asks
    # the paused run's frame, which nothing draws again, is kept all the same:
    # a required layer while the card is up
    assert ws.held_pages[2] is not None and ws.held_pages[2].live
    assert ws.held_pages[0] is None and puts[0] == 0
    ws.pause.close()
    frame(3)
    ws.pause.show()                     # the next modal asks once more
    frame(4)
    for _ in range(10):
        frame.drv.frame(1 / 30)
    assert len(asks) == opened + 1, asks
    ws.pause.close()
    frame(2)


def test_the_desk_root_reads_no_last_buffer_as_the_desk_boards_do(tmp_path):
    """A wash over the last frame reads that frame's buffer in place only
    where the compositor names it (the S3s' banded one). The P4s' DSI and
    rotated compositors copy it out instead, so the host's desk root has no
    `last_buffer` either and every desk ring above runs the boards' path."""
    from runtime import glass_binding
    for comp in (glass_binding.DsiCompositor, glass_binding.RotatedCompositor):
        assert getattr(comp, "copy_last", None) is not None
        assert getattr(comp, "last_buffer", None) is None
    desk = host_app.build_workstation(str(tmp_path / "desk"), sys_size=(1024, 600),
                                      font_scale=1, windowed=True)
    root = desk.wm.root_canvas
    assert getattr(root, "last_buffer", None) is None
    assert getattr(root, "copy_last", None) is not None
    hand = host_app.build_workstation(str(tmp_path / "hand"))
    assert getattr(hand.sys_canvas, "last_buffer", None) is not None
