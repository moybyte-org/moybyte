"""The screen turned a quarter by Settings' Screen (board.toml [panel]
orientations, native/moy_kernel/moy_screen.h): the start that takes the
other orientation, its panel's compositor, a game at its place and a drag,
then the orientation the console stood in before.

What a check cannot see is a person's: the picture upright and not mirrored
(`tools/board.py BOARD shot` reads the canvas, not the glass), and a finger
landing where it is put (tests/test_touch_mapping.py holds the map)."""

import glass
import on_glass
from glass import needs
from on_glass import _door
from glass.test_carts import cart_runs_and_exits

_SIZE = "(ws.sys_canvas.w, ws.sys_canvas.h)"


def _turn(board, name):
    if board.pyval("ws.toggles.screen()[1]", strict=True) != name:
        board.pyval("ws.toggles.set_screen(%r)" % name)
        assert board.pyval("ws.toggles.screen()[1]", strict=True) == name
    glass.reboot(board)


def _engine_is_clean(board):
    """No PPA operation waited out its fence and no scan ran dry."""
    if glass.has("ppa"):
        got = board.pyval("__import__('moy_ppa').stats()", strict=True)
        assert got[2] == 0, "PPA fences timed out: %r" % (got,)
        assert board.pyval("ws.sys_canvas._ppa is not None", strict=True) is True
    if glass.has("dsi"):
        assert board.pyval("comp.underruns()", strict=True) == 0


@needs("console", "turns")
def test_the_console_starts_turned_and_back(board):
    """The next start takes the kept orientation whole: the canvas's size,
    the compositor's angle, the tier, a game started and left, a window
    dragged with no engine fault; and the start after is as the console stood,
    whichever of the two that was."""
    size = list(glass.fact("panel", "canvas"))
    own = "portrait" if size[1] > size[0] else "landscape"
    was = board.pyval("ws.toggles.screen()[1]", strict=True)
    other = "landscape" if was.startswith("portrait") else "portrait"
    stood = list(board.pyval(_SIZE, strict=True))
    on_glass.keep_screen(board, was)
    try:
        _turn(board, other)
        assert list(board.pyval(_SIZE, strict=True)) == (size if other == own else size[::-1])
        turned = board.pyval("(getattr(comp, 'rotated', False), getattr(comp, 'angle', 0))",
                             strict=True)
        angle = glass.fact("panel", "rotated" if other == own else "rotated_turned", 0)
        if glass.has("dsi"):
            assert list(turned) == [bool(angle), angle], turned
        assert board.pyval("type(ws.wm).__name__", strict=True) == (
            "WindowedWM" if glass.has("windowed") else "FullscreenStackWM")
        cart_runs_and_exits(board, "Star Catcher", title="Star Catcher", **_door())
        if glass.has("windowed"):
            board.pyexec("ws.home.open_desk()")      # the cart left console mode
            board.open("settings")
            board.drain(1.0)
            n0 = len(board.lines)
            line = board.cmd("drag 80", wait_for="REMOTE drag ", timeout=15.0)
            assert line, "the drag did not start"
            assert any("drag done" in ln for ln in board.lines[n0:]) or board.wait_line("drag done", 30)
            board.pyexec("ws.wm.close_window_kind('settings')")
            board.drain(0.5)
        _engine_is_clean(board)
    finally:
        _turn(board, was)
        on_glass.keep_screen(board, None)
    assert list(board.pyval(_SIZE, strict=True)) == stood


# How each driver says which way its panel was told to scan: no buffer shows it.
_TOLD = {"dsi": "__import__('moy_dsi').mirrored()", "lcd": "__import__('moy_lcd').madctl()"}


@needs("console", "flips")
def test_the_console_starts_the_other_way_up_and_back(board):
    """The next start stands the kept way up: the panel is told the other scan,
    the touch map reads both axes backwards, and the canvas is the one it was;
    and the start after is as the console stood."""
    told = _TOLD["dsi" if glass.has("dsi") else "lcd"]
    touch = "(touch.swap_xy, touch.flip_x, touch.flip_y)" if glass.has("touch") else "(0, 0, 1)"

    def stands():
        return (board.pyval("ws.toggles.screen()[0]", strict=True), board.pyval(told, strict=True),
                list(board.pyval(touch, strict=True)), list(board.pyval(_SIZE, strict=True)))
    was = board.pyval("ws.toggles.screen()[1]", strict=True)
    stood = stands()
    other = was[:-len("_flipped")] if was.endswith("_flipped") else was + "_flipped"
    on_glass.keep_screen(board, was)
    try:
        _turn(board, other)
        way, scan, (swap, fx, fy), size = stands()
        assert way == other and size == stood[3]
        assert scan == (not stood[1] if isinstance(scan, bool) else stood[1] ^ 0xC0), (stood, scan)
        if glass.has("touch"):
            assert [swap, fx, fy] == [stood[2][0], not stood[2][1], not stood[2][2]]
        cart_runs_and_exits(board, "Star Catcher", title="Star Catcher", **_door())
        _engine_is_clean(board)
    finally:
        _turn(board, was)
        on_glass.keep_screen(board, None)
    assert stands() == stood
