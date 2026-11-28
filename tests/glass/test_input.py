"""Input devices: the real pointer feed, the pointer's controller, the
microphone, the battery the bar reads and the LEDs a process holds."""

import glass
from glass import needs, check
from on_glass import _sh


def home_shelf_fling(board, x0, x1, y):
    """A horizontal fling over the home shelf: the gesture machinery (press
    edge, held interpolation, real release) through the same pointer the glass
    feeds -- and the console is still on home afterwards, so the suite's
    leave-it-where-you-found-it contract holds.

    The coordinates come from the caller because they are the one thing here
    that is not shared: this tier's glass is a different size per board."""
    frames0 = board.state()["frames"]
    board.swipe(x0, y, x1, y, frames=20)
    st = board.state()
    assert st["stack"][-1] == "launcher", st["stack"]
    assert st["frames"] > frames0, "the gesture drew no frames"
    # Swipe back so the shelf rests near where it started.
    board.swipe(x1, y, x0, y, frames=20)
    board.drain(0.8)                       # let the fling settle


@needs("console", "fullscreen")
def test_swipe_rides_the_real_pointer_feed(board):
    w, h = board.pyval("(ws.sys_canvas.w, ws.sys_canvas.h)", strict=True)
    x0, x1, y = glass.floor("SWIPE") or (w - w * 3 // 16, w * 3 // 16, h * 7 // 12)
    home_shelf_fling(board, x0, x1, y)


@needs("console")
@check("touch")
def test_the_touch_controller_answers(board):
    """The pointer's controller came up (`available`) and its poll answers
    with no finger on the glass, at the size the board declares
    (`check_size`, else its system canvas)."""
    got = board.pyval("(touch.available, touch.fingers, touch.w, touch.h)", strict=True)
    size = glass.fact("touch", "size") or list(board.pyval(
        "(ws.sys_canvas.w, ws.sys_canvas.h)", strict=True))
    assert list(got) == [True, 0] + list(size), got


@needs("console")
@check("mic")
def test_the_microphone_reads_samples(board):
    """The kernel's mic driver, read over its lease by the shell's `mic
    read`: a quarter second of PCM16 at its rate."""
    st, out = _sh(board, "mic")
    assert st == 0 and out and out[0].startswith("rate "), (st, out)
    rate = int(out[0].split()[1])
    assert rate > 0, out
    st, out = _sh(board, "mic read 250 | wc -c", timeout=20)
    assert st == 0, (st, out)
    assert int(out[-1].split()[0]) >= rate // 4 * 2 * 9 // 10, (rate, out)


@needs("console")
@check("battery")
def test_the_battery_reads_in_range(board):
    """The bar's battery (`ws.battery`): a level from 0 to 100, or none
    where no cell reads, never another value."""
    lvl = board.pyval("ws.battery.level()", strict=True)
    assert lvl is None or (isinstance(lvl, int) and 0 <= lvl <= 100), lvl


@needs("console")
@check("leds")
def test_the_led_bar_is_a_processs_and_dark_when_it_ends(board):
    """The LEDs through the `leds` device API (native/moy_leds over the
    board's hooks): as many as the row declares (`check_count`), a process
    holds them and lights them, another is refused, and its end -- the sweep
    every process end runs -- turns them dark and lets them go."""
    import errno
    n = glass.fact("leds", "count")
    got = board.pyval(
        "(lambda N, L, M: (lambda a, b: (N.count(), N.fill(a, 0x000010), N.owner() == a,"
        " N.open(b), (M.end(a), N.owner())[1], (lambda buf: (N.shown(buf), bytes(buf))[1])"
        "(bytearray(%d))))(L.spawn('t.leds.a'), L.spawn('t.leds.b')))"
        "(__import__('moy_leds'), __import__('moy_log'), __import__('moybyte'))" % (3 * n),
        timeout=20, strict=True)
    count, filled, held, other, after, shown = got
    assert count == n and filled == 0 and held is True, got
    assert other == -errno.EBUSY, got
    assert after == 0 and shown == bytes(3 * n), got
