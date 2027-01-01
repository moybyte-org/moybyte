"""Input devices: the real pointer feed, the pointer's controller, the
microphone, the battery the bar reads and the LEDs a process holds."""

import glass
from glass import needs, check
from on_glass import _sh, _push_folder, RESCAN


def home_shelf_fling(board, x0, x1, y):
    """A horizontal fling over the home shelf: the gesture machinery (press
    edge, held interpolation, real release) through the same pointer the glass
    feeds -- and the console is still on home afterwards, so the suite's
    leave-it-where-you-found-it contract holds.

    The coordinates come from the caller because they are the one thing here
    that is not shared: this tier's glass is a different size per board."""
    frames0 = board.state(keys=("frames",))["frames"]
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
    screen = board.pyval("ws.toggles.screen()", strict=True)
    if screen is not None and screen[0].startswith("portrait") != (size[1] > size[0]):
        size = size[::-1]          # turned this start (Settings' Screen)
    assert list(got) == [True, 0] + list(size), got


@needs("console")
def test_a_menus_row_acts_as_the_finger_lifts_on_it(board):
    """The shell's press rule (`ui_host.AppHost.point`) in the control center: a finger that
    slides off its Wi-Fi row opens nothing, one that rests on it opens nothing either, and its
    lift there does."""
    shown = "ws.sysmenu.open and ws.sysmenu.widget"
    board.pyexec("ws.widget_tap('control')", strict=True)
    try:
        board.drain(1.0)
        assert board.pyval(shown, strict=True) == "control"
        box = board.pyval("ws.sysmenu.comp.host.box('wifi')", strict=True)
        if box is None:
            return                          # no radio to list
        x, y = box[0] + box[2] // 2, box[1] + box[3] // 2
        board.swipe(x, y, x, y + 4 * box[3], frames=20)
        board.drain(0.5)
        assert board.pyval(shown, strict=True) == "control", "a drag pressed the row it began on"
        box = board.pyval("ws.sysmenu.comp.host.box('wifi')", strict=True)
        y = box[1] + box[3] // 2
        board.swipe_async(x, y, x, y, frames=120)
        board.drain(0.6)
        held = board.pyval("(%s, ws.pointer.down)" % shown, strict=True)
        board.wait_line("swipe done", 20.0)
        board.drain(0.6)
        assert list(held) == ["control", True], "the row acted under a resting finger: %s" % (held,)
        assert board.pyval(shown, strict=True) == "wifi"
    finally:
        board.pyexec("ws.close_popover()", strict=True)


# An app page of two panes, its divider 100 units in, and the size the divider left.
PANES = {"manifest.json": '{"title": "Rest Panes", "id": "restpanes", "runtime": "lua", "main": "main.lua", '
                          '"extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}',
         "main.lua": """ui.app("Rest Panes", { icon = "calc" })
local s = ui.state { side = ui.opt(0) }
ui.page("p", function()
  ui.panes("row", "ws", function()
    ui.pane("left", { size = "side", start = 100, title = "Left" }, function() ui.label("left") end)
    ui.pane("right", { grow = true, title = "Right" }, function() ui.label("right") end)
  end)
end)
function held() return tostring(s.side) end
"""}


@needs("console", "windowed")
def test_a_divider_follows_the_finger_on_a_page_at_rest(board, tmp_path):
    """A page that rests draws no frame, and a finger on its divider is no
    rest: the divider goes along, stays where it was let go, and then the
    page rests again (moy_ui_api_calm)."""
    for name, text in PANES.items():
        path = tmp_path / "restpanes.moy" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board.board_dir, str(tmp_path / "restpanes.moy"), root + "/restpanes.moy")
    board.pyval(RESCAN, timeout=60)
    held = "(ws.run.player.lua.exec('__R = held()', 'ask'), ws.run.player.lua.get_global('__R'))[1]"
    drawn = "ws.frame_state.frames_drawn"
    try:
        board.pyexec("ws.app_guard.forgive('restpanes')", strict=True)
        line = board.cmd("run restpanes", wait_for="REMOTE run")
        assert line is not None and "no cart match" not in line, line
        board.drain(4.0)                        # at rest
        assert board.pyval("ws.run.player.cart_error", strict=True) is None
        x, y, w, h = board.pyval("ws.wm.windows['desktop'].content_rect()", strict=True)
        assert board.pyval(held, strict=True) == "nil"

        def other(row):
            """The pointer's x, and where row `row` of the frame the panel took last has another
            colour than its first pixel: the divider's grip half way down, its line alone by the foot."""
            board.pyexec("ws._g['_row'] = bytearray(%d)\n"
                         "ws.comp.copy_last_into(ws._g['_row'], %d, %d, %d, %d, 1)"
                         % (2 * (w - 8), w - 8, x + 4, row, w - 8), strict=True)
            at, cols = board.pyval(
                "(lambda b: (ws.pointer.x, [i // 2 for i in range(0, len(b), 2) if b[i:i + 2] != b[:2]]))"
                "(ws._g['_row'])", strict=True)
            return at, [x + 4 + i for i in cols]

        row, far = y + h // 2, w // 7
        grip = other(row)[1]
        assert grip and grip[-1] - grip[0] < 30, grip
        at = (grip[0] + grip[-1]) // 2
        board.swipe_async(at, row, at + far, row, frames=240)
        board.drain(2.0)
        finger, line = other(y + h - 30)
        board.wait_line("swipe done", 20.0)
        board.drain(0.5)
        assert finger > at + 10 and line and all(abs(i - finger) <= 8 for i in line), (at, finger, line)
        side, now = board.pyval(held, strict=True), other(row)[1]
        assert side != "nil" and now and abs((now[0] + now[-1]) // 2 - at - far) <= 12, (at, far, side, now)
        board.drain(1.0)
        was = board.pyval(drawn, strict=True)
        board.drain(4.0)
        after = board.pyval(drawn, strict=True)
        assert after - was <= 4, "%d frames drawn in 4 s with no finger down" % (after - was)
    finally:
        board.pyexec("ws.wm.close_window_kind('desktop')", strict=True)
        board.drain(0.5)


# Two pages side by side, a list longer than the glass on the first.
ROWS = {"manifest.json": '{"format": "moy-1", "id": "local.restrows", "title": "restrows", "runtime": "lua", "main": "main.lua", '
                         '"extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}',
        "main.lua": """ui.app("restrows", { icon = "calc" })
S = ui.state { away = false }
ui.action("over", "Over", function() S.away = true ui.push("right") end,
          { keys = { "role:swipe_left" }, when = "!away", off = "hide" })
ui.action("home", "Home again", function() S.away = false ui.pop() end,
          { keys = { "role:swipe_right" }, when = "away", off = "hide" })
ui.page("home", function()
  ui.link("over") for i = 1, 80 do ui.label(i .. " Row " .. i * i) end
end, { title = "Home", beside = { "", "right" } })
ui.page("right", function() ui.label("Right") end, { title = "Right", beside = { "home", "" } })
"""}


@needs("console", "windowed")
def test_a_scrolled_list_stands_after_a_look_at_the_page_beside(board, tmp_path):
    """Where pages slide (PAGE_SLIDE, turned on here on a glass that has none), a console at rest
    draws the page beside for its picture, and again once that went: the list a finger left further
    down stays there."""
    for name, text in ROWS.items():
        path = tmp_path / "restrows.moy" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board.board_dir, str(tmp_path / "restrows.moy"), root + "/restrows.moy")
    board.pyval(RESCAN, timeout=60)
    slides = board.pyval("ws.glass_canvas.PAGE_SLIDE", strict=True)
    full, turn, grown = "ws.wm.windows['desktop'].full()", "ws.wm.toggle_max(ws.wm.windows['desktop'])", False
    try:
        board.pyexec("ws.app_guard.forgive('restrows')", strict=True)
        line = board.cmd("run restrows", wait_for="REMOTE run")
        assert line is not None and "no cart match" not in line, line
        board.drain(4.0)
        assert board.pyval("ws.run.player.cart_error", strict=True) is None
        grown = not board.pyval(full, strict=True)
        if grown:
            board.pyexec(turn, strict=True)
            board.drain(3.0)
        assert board.pyval(full, strict=True), "the app fills the glass"
        board.pyexec("ws.glass_canvas.PAGE_SLIDE = True\nws.run.player.face.owe()\nws.mark_dirty()", strict=True)
        board.drain(3.0)
        x, y, w, h = board.pyval("ws.wm.page_rect()", strict=True)

        def shown():
            """A check of the rows' left half as the panel took them last."""
            board.pyexec("ws._g['_row'] = bytearray(%d)\nws.comp.copy_last_into(ws._g['_row'], %d, %d, %d, %d, %d)"
                         % (2 * (w // 2) * 120, w // 2, x + 4, y + h // 2, w // 2, 120), strict=True)
            return board.pyval("__import__('binascii').crc32(ws._g['_row'])", strict=True)

        beside = "len(ws.screens.slide.kept)"
        top = shown()
        assert board.pyval(beside, strict=True) == 2, "a picture of each page"
        board.swipe_async(x + w // 2, y + h * 3 // 4, x + w // 2, y + h // 4, frames=40)
        board.wait_line("swipe done", 20.0)
        board.drain(3.0)
        down = shown()
        assert down != top, "it scrolled"
        for _ in range(2):
            board.pyexec("s = ws.screens.slide\nf = ws.run.player.face\n"
                         "[s.kept.pop(k)[0].release() for k in list(s.kept) if k != f.page_key()]\n"
                         "f.owe()\nws.mark_dirty()", strict=True)
            board.drain(3.0)
            assert board.pyval(beside, strict=True) == 2, "the page beside was looked at again"
            assert shown() == down, "the list left its place"
    finally:
        board.pyexec("ws.glass_canvas.PAGE_SLIDE = %r" % slides, strict=True)
        if grown:
            board.pyexec(turn, strict=True)     # (full or not is remembered)
        board.pyexec("ws._g.pop('_row', None)\nws.wm.close_window_kind('desktop')", strict=True)
        board.drain(0.5)


# A cart that keeps every press and lift `touch()` tells it of.
TAPS = {"manifest.json": '{"title": "Taps", "main": "main.py", "target": {"w": 320, "h": 240}}',
        "config.json": "{}",
        "main.py": """at = []
down = False
def _draw():
    global down
    cls(1)
    p = touch()
    if p and p[2]:
        at.append(("press", p[0], p[1]))
    if down and not (p and p[3]):
        at.append(("lift",))
    down = bool(p and p[3])
"""}
# A tap that begins and ends inside a frame of 200 ms, sliding 6 px.
IN_ONE_FRAME = """def _f():
    import time
    s = ws._g['_tap_src']
    time.sleep_ms(60)
    s.point(%d, %d, True, True)
    time.sleep_ms(40)
    s.point(%d, %d, True)
    s.point(%d, %d, False)
    time.sleep_ms(100)
_f()"""
# The touch controller's passes inside one frame of `ms`, read or skipped: one
# expression, so one command's frame.
PASSES = ("(lambda n, a: (__import__('time').sleep_ms(%d), n() - a)[1])"
          "(*(lambda n: (n, n()))(lambda: touch.stat_n + touch.stat_skipped))")


@needs("console")
def test_a_tap_shorter_than_a_frame_is_one_press_and_one_lift(board, tmp_path):
    """A press and its lift inside one long frame reach the game as a frame
    down, where the press began, then the lift (moy_input.h, THE POINTER). On
    a board with an input task the controller is read inside that frame, a
    bounded number of times (moy_input_task.c, OWN_MS), and not while the
    panel is dark."""
    for name, text in TAPS.items():
        path = tmp_path / "taps.moy" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board.board_dir, str(tmp_path / "taps.moy"), root + "/taps.moy")
    board.pyval(RESCAN, timeout=60)
    w, h = board.pyval("(ws.sys_canvas.w, ws.sys_canvas.h)", strict=True)
    try:
        # Starts of this cart that a reset or a flash cut short are strikes the
        # console keeps, and at three it is refused (crash_guard.py).
        board.pyexec("ws.app_guard.forgive('taps')", strict=True)
        line = board.cmd("run taps", wait_for="REMOTE run")
        assert line is not None and "no cart match" not in line, line
        board.drain(2.0)
        error = board.pyval("ws.run.player.cart_error", strict=True)
        assert error is None, "the cart did not run: %s" % error
        board.pyexec("ws._g['_tap_src'] = ws.input.source('ble')", strict=True)
        x, y = w // 2, h // 3
        for _ in range(3):
            board.pyexec("ws.run.player.ns['at'].clear()", strict=True)
            board.pyexec(IN_ONE_FRAME % (x, y, x + 6, y, x + 6, y), strict=True)
            board.drain(0.6)
            at = board.pyval("list(ws.run.player.ns['at'])", strict=True)
            assert [k[0] for k in at] == ["press", "lift"], at
            board.pyexec("ws.run.player.ns['at'].clear()", strict=True)
            board.pyexec("ws._g['_tap_src'].point(%d, %d, True, True)" % (x, y), strict=True)
            board.drain(0.3)
            board.pyexec("ws._g['_tap_src'].point(%d, %d, False)" % (x, y), strict=True)
            board.drain(0.3)
            still = board.pyval("list(ws.run.player.ns['at'])", strict=True)
            assert still[0][1:] == at[0][1:], (at, still)     # where it began
        if board.pyval("__import__('moy_input').task_stack_free()", strict=True):
            got = {ms: board.pyval(PASSES % ms, strict=True) for ms in (20, 200, 900)}
            assert got[20] <= 1 and 4 <= got[200] <= 7 and got[900] <= 9, got
            # Dark from its frame's end; the next command's frame, which wakes
            # the panel at its end, is the dark one.
            board.pyval("__import__('moy_loop').power(False)", strict=True)
            dark = board.pyval(PASSES % 200, strict=True)
            assert dark <= 1, dark
    finally:
        board.pyexec("ws._g.pop('_tap_src', None)")
        board.pyexec("__import__('moy_loop').power(True)")
        board.leave_cart()


# 1024 samples a quarter second into a recording, the ring's older ones thrown
# away (an ES7210 sends zeros as it powers up): (how many values they take, the
# least, the most).
MIC_HEARD = ("(lambda M, T, a, o: (M.open(o), T.sleep_ms(250), [M.read(o, a) for _ in range(16)],"
             " T.sleep_ms(150), M.read(o, a), M.close(o), (len(set(a)), min(a), max(a)))[-1])"
             "(__import__('moy_mic'), __import__('time'),"
             " __import__('array').array('h', bytes(2048)), 1 << 20)")


@needs("console")
@check("mic")
def test_the_microphone_reads_samples(board):
    """The kernel's mic driver, read over its lease by the shell's `mic
    read`: a quarter second of PCM16 at its rate, and a room's: the noise of
    a live microphone, never one value (the Guition P4 sent its ADC's set-up
    to its touch controller, and read zeros at the right rate)."""
    st, out = _sh(board, "mic")
    assert st == 0 and out and out[0].startswith("rate "), (st, out)
    rate = int(out[0].split()[1])
    assert rate > 0, out
    st, out = _sh(board, "mic read 250 | wc -c", timeout=20)
    assert st == 0, (st, out)
    assert int(out[-1].split()[0]) >= rate // 4 * 2 * 9 // 10, (rate, out)
    seen, low, high = board.pyval(MIC_HEARD, timeout=30, strict=True)
    print("MIC %d values, %d to %d" % (seen, low, high))
    assert seen >= 8, "the microphone reads %d values, %d to %d" % (seen, low, high)


# The reader task alone is 3.4 KB, and it and the least ring (4 x 256 mono
# frames) 5.4: what comes back is both.
MIC_HELD = 5000


@needs("console")
@check("mic")
def test_a_recording_gives_its_ring_back(board):
    """The mic's DMA ring is internal SRAM: held while a process records,
    free again once it lets go, also where the receive half shares the
    speaker's I2S and stays set up (native/moy_audio/moy_aud_out.c)."""
    opened, held, closed, after = board.pyval(
        "(lambda M, F, o: (M.open(o), F(), M.close(o), F()))("
        "__import__('moy_mic'), lambda: sum(r[1] for r in "
        "__import__('esp32').idf_heap_info(0x804)), 1 << 20)", timeout=20, strict=True)
    assert opened == closed == 0, (opened, closed)
    assert after - held >= MIC_HELD, (
        "the closed microphone keeps its ring: %d bytes came back" % (after - held))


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


# A frame that costs `ms`: the console's input step spins first (a CPU-bound
# paint, as a slow surface's is), and `ws._slow` puts it back.
_SLOW = """
import time
_r = ws.router
_h = _r.handle_input
def _slow():
    t = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t) < %d:
        pass
    _h()
_r.handle_input = _slow
ws._slow = lambda: setattr(_r, 'handle_input', _h)
"""


@needs("console", "windowed", "dsi", "usb_host")
def test_the_pointer_follows_the_mouse_while_a_frame_takes_100_ms(board):
    """The plane's follower (native/moy_glass/moy_cursor.h, FOLLOW): while
    every frame takes 100 ms the pointer still moves at the mouse's rate --
    the follower stamps the scanned buffer many times a frame -- and ends
    where the frames' pointer is."""
    if not board.pyval("__import__('moy_usb').console_on()", strict=True):
        import pytest
        pytest.skip("the USB host is lent to the drive")
    board.pyexec("ws.pointer.place(600, 300)", strict=True)
    s0 = board.pyval("ws.comp.cursor_state()", strict=True)
    board.pyexec(_SLOW % 100, strict=True)
    try:
        _mouse(board, 125, 250, 2)                      # two seconds, 128 px each way
    finally:
        board.pyexec("ws._slow()\ndel ws._slow", strict=True)
    board.drain(0.5)
    s1 = board.pyval("ws.comp.cursor_state()", strict=True)
    ticks, follows = s1[6] - s0[6], s1[7] - s0[7]
    assert follows >= 100, "%d follower stamps over %d loops in two seconds" % (follows, ticks)
    at = board.pyval("(ws.pointer.x, ws.pointer.y)", strict=True)
    assert s1[1] and (s1[2], s1[3]) == tuple(at), (s1, at)


# The kernel's own USB mouse (moy_usb.bench): reports applied as a mouse's
# are, `n` at `hz`, each moving `dx` (64 one way, 64 back), `b` held, `wheel`
# notches each, then one with nothing held.
def _mouse(board, hz, n, dx, b=0, wheel=0):
    rc = board.pyval("__import__('moy_usb').bench(%d, %d, %d, %d, %d)" % (hz, n, dx, b, wheel),
                     strict=True)
    assert rc == 0, rc
    board.drain(n / hz + 0.4)


_FULL = """
_wm = ws.wm
_n = [0, 0]
_pick = _wm.draw_stack
def _counted():
    s = _pick()
    _n[0] += 1
    if s is _wm.full_stack():
        _n[1] += 1
    return s
_wm.draw_stack = _counted
ws._glass_full = (_n, _pick)
"""


@needs("console", "windowed", "dsi", "usb_host")
def test_the_pointer_is_the_compositors_plane_through_moves_clicks_and_the_wheel(board):
    """On a DSI compositor the pointer is its plane (native/moy_glass/
    moy_cursor.h): a USB mouse moving over a desk window shows it at the
    pointer's place and draws no full-stack frame for it, and a click, a
    wheel notch and the frames after them leave it shown (a mouse presses
    where its pointer stands)."""
    if not board.pyval("__import__('moy_usb').console_on()", strict=True):
        import pytest
        pytest.skip("the USB host is lent to the drive")
    assert board.pyval("ws._plane is ws.comp", strict=True)
    had = board.pyval("'settings' in ws.wm.windows", strict=True)
    board.open("settings")
    board.drain(1.5)
    try:
        x, y, w, h, th = board.pyval(
            "(lambda v: (v.x, v.y, v.w, v.h, v.title_h))(ws.wm.windows['settings'])", strict=True)
        board.pyexec("ws.pointer.place(%d, %d)" % (x + w // 3, y + h // 2), strict=True)
        board.pyexec(_FULL, strict=True)
        try:
            _mouse(board, 250, 64, 2)                   # 128 px across the window
            frames, full = board.pyval("ws._glass_full[0]", strict=True)
        finally:
            board.pyexec("ws.wm.draw_stack = ws._glass_full[1]\ndel ws._glass_full", strict=True)
        assert full == 0, "%d of %d frames took the full stack" % (full, frames)
        bound, shown, px, py, _stamps, moves, _ticks, follows = board.pyval(
            "ws.comp.cursor_state()", strict=True)
        at = board.pyval("(ws.pointer.x, ws.pointer.y, ws.pointer.visible)", strict=True)
        assert bound and shown and (px, py) == tuple(at[:2]) and at[2], (bound, shown, px, py, at)
        assert moves + follows > 0, "nothing moved the plane between shows"
        board.pyexec("ws.pointer.place(%d, %d)" % (x + w // 2, y + th // 2), strict=True)
        _mouse(board, 100, 2, 1)                        # onto the title strip's middle
        _mouse(board, 100, 6, 0, b=1)                   # a click held six reports
        assert board.pyval("ws.pointer.visible", strict=True), "a click hid the pointer"
        assert board.pyval("ws.comp.cursor_state()[1]", strict=True), "the plane lost it"
        board.pyexec("ws.pointer.place(%d, %d)" % (x + w // 2, y + h // 2), strict=True)
        _mouse(board, 100, 2, 1)
        _mouse(board, 50, 3, 0, wheel=-1)
        assert board.pyval("ws.pointer.visible", strict=True), "a wheel notch hid the pointer"
        assert board.pyval("ws.comp.cursor_state()[1]", strict=True)
    finally:
        if not had:
            board.pyexec("ws.wm.close_window_kind('settings')", strict=True)
            board.drain(1.0)
