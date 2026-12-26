"""The kernel's chrome (native/moy_play/moy_chrome.c): one body per piece,
drawn two ways -- replayed through the shell's canvas, and rasterised by the
kernel into a frame it draws with no VM -- and the two must agree pixel for
pixel. The shell's goldens hold the replay to the pixels the Python bodies
drew before they crossed; this holds the raster to the replay."""

import ctypes
from collections import Counter

import pytest

from runtime import chrome_ops as ui, moy_play
from runtime import ui_draw as toolkit
from runtime.chrome import NAMES
from ws_helpers import build_ws, use_theme


@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    try:
        moy_play._clib()
    except RuntimeError:
        pytest.skip("no host Player (a C compiler builds it)")
    # a palette theme (the `night` fixture): the raster's palette here is MOY64's
    ws = build_ws(tmp_path_factory.mktemp("chrome"))
    use_theme(ws, "night", "dark")
    return ws


def _both(ws, piece, *args):
    """The canvas after a replay, and a raw buffer after the raster, from the
    same cleared start."""
    cv = ws.run.canvas
    cv.cls(0)
    mp = ui.chrome_inks(ws.theme_colors, NAMES)
    ops = getattr(mp, piece)(*args)
    # The raster draws petme128, the kernel's own font, with no VM and no
    # theme; the replay prints in the shell's print font, so it is compared
    # in petme128.
    was = toolkit.print_font(0)
    ui.replay(ops, cv, ws)
    toolkit.print_font(was)
    got = bytes(cv._buf)
    pal = [cv._wire[cv._pal_map[i]] for i in range(64)]
    raw = (ctypes.c_uint16 * (cv.w * cv.h))(*([pal[0]] * (cv.w * cv.h)))
    getattr(mp, piece)(*args, raster=(raw, cv.w, cv.h, pal, getattr(cv, "font_scale", 1)))
    return ops, got, bytes(raw)


@pytest.mark.parametrize("notice,text", [
    (False, "cart:12: attempt to index a nil value (global 'player')"),
    (True, "This cart needs 5.2 MB and this console has 3.1 MB free."),
    (False, "a-very-long-token-that-must-be-hard-split-across-the-panel-lines "
            "and\nsecond paragraph   with  gaps"),
])
def test_the_panel_rasters_as_the_canvas_draws_it(ws, notice, text):
    ops, canvas, raster = _both(ws, "chrome_panel", 320, 240, notice, "Too big.", text)
    assert ops and canvas == raster


def test_a_minimal_bars_title_is_in_the_chrome_ink(ws):
    """The title the tool/app bar prints reads in `chrome_ink`, the role the
    other bars' titles use: the dim ink is pale under an RGB theme's light
    bar, where it all but vanished."""
    th = dict(ws.theme_colors)
    th["chrome_ink"], th["chrome_ink_dim"] = 11, 22
    mp = ui.chrome_inks(th, NAMES)
    ops = mp.chrome_strip_cell("title", (40, 0, 160, 18), 1, 0, "Appearance", False)
    inks = {c for op, c, sc, x, y, w, h, t in ops if op == 3}
    assert inks == {11}


def test_the_strip_draws_in_the_inks_the_theme_names(ws):
    """A role may be an index of the shell's block (64-127: a theme's RGB
    colour), and the strip's cells draw in exactly the role they name -- the
    title, the clock and the menu glyph the bar's bright ink (the clock's
    since docs/history/look_2026-10.md step 27a, the title's beside it) -- for
    every theme and mode. (The inks were masked to 6 bits, so Moy's,
    Blocks' and Contrast's Calc bar on a handheld drew another colour.)"""
    placed = 0
    for name in ws.look.theme_names():
        for variant in ("dark", "light"):
            ws.look.set_theme(name, persist=False, variant=variant)
            th = ws.theme_colors
            mp = ui.chrome_inks(th, NAMES)
            for kind, s, role in (("title", "Calc", "chrome_ink"),
                                  ("clock", "14:32", "chrome_ink")):
                ops = mp.chrome_strip_cell(kind, (30, 0, 120, 18), 1, 0, s, False)
                assert ops and {op[1] for op in ops} == {th[role]}, (name, variant, kind)
            ops = mp.chrome_strip_cell("menu", (0, 0, 28, 18), 1, 0, None, False)
            assert {op[1] for op in ops} == {th["chrome_ink"]}, (name, variant, "menu")
            placed += th["chrome_ink_dim"] >= 64
    assert placed, "no theme here places its ink in the shell's block"


def test_a_run_the_kernel_drives_shows_the_banners_until_their_deadlines(ws):
    """The kernel's copies of the notice and the unlock banner draw over a
    run's frame in the look of the theme chrome_inks handed over until each
    deadline, and nothing after -- whatever theme the toolkit's ring of
    looks holds in which slot. The unlock banner is the badge's
    (moy_ui_badge), at the frame's foot."""
    cv = ws.run.canvas
    w, h = cv.w, cv.h
    pal = [cv._wire[cv._pal_map[i]] for i in range(64)]
    use_theme(ws, "night", "dark")      # a test above leaves another theme up
    th = ws.theme_colors
    for _ in range(toolkit._RING_MAX + 1):
        toolkit.state_colors({"surface": 8, "panel": 8, "ink": 8}, "row", toolkit.REST)
    # The kernel's banners are process state: a notice an earlier test armed
    # may still be up.
    moy_play.chrome_notice("", "", "check", 0)
    ui.chrome_inks(th, NAMES)
    moy_play.chrome_toast_arm("You found a badge!", "Map Maker", "map", False, 2600)
    now = moy_play.kernel_ms()
    raw = (ctypes.c_uint16 * (w * h))()
    assert moy_play.chrome_overlay_draw(raw, w, h, pal, now)
    top = [i for i in range(w * h) if raw[i]]
    assert top and min(top) // w > h - 70, "the badge banner stands at the foot of the frame"
    face = Counter(raw[i] for i in top).most_common(1)[0][0]
    assert face == pal[th["surface"]], "the banner's plate is the handed theme's surface"
    raw = (ctypes.c_uint16 * (w * h))()
    assert not moy_play.chrome_overlay_draw(raw, w, h, pal, now + 2601)
    assert not any(raw)
    moy_play.chrome_toast_arm("", "", "", False, 0)


def test_a_banner_armed_for_0_ms_is_down_at_any_frame_s_now(ws):
    """A notice withdrawn (console_notices' withdraw arms the kernel's copy
    for 0 ms) and a toast armed for 0 are down at once: a frame whose `now`
    was taken before the arm draws neither, and neither does one long
    before the kernel's clock, as a test's made-up frame times are."""
    cv = ws.run.canvas
    w, h = cv.w, cv.h
    pal = [cv._wire[cv._pal_map[i]] for i in range(64)]
    ui.chrome_inks(ws.theme_colors, NAMES)
    moy_play.chrome_note("", "", "", 0)
    moy_play.chrome_toast_arm("", "", "", False, 0)
    ws.notices.notice("Importing c.p8", "Writing the cart", "busy")
    now = moy_play.kernel_ms()
    raw = (ctypes.c_uint16 * (w * h))()
    assert moy_play.chrome_overlay_draw(raw, w, h, pal, now), "the notice is up"
    ws.notices.withdraw("Importing c.p8")
    moy_play.chrome_toast_arm("You found a badge!", "Map Maker", "map", False, 0)
    for at in (now - 1, now - (1 << 30), 1033):
        raw = (ctypes.c_uint16 * (w * h))()
        assert not moy_play.chrome_overlay_draw(raw, w, h, pal, at & 0xFFFFFFFF), at
        assert not any(raw)


def test_a_busy_notice_s_tile_shows_work_going_on(ws):
    """A notice's kind names its tile, on the shell's banner and the
    kernel's copy alike (console_notices.notice_icon): a check, a warning,
    and the Music app's opening icon for work going on (a browser's
    PICO-8 import, worker.js THE CONVERTER), each tile its own."""
    import console_notices
    assert [console_notices.notice_icon(k) for k in ("ok", "busy", "bad")] == \
        ["check", "pulse", "warn"]
    cv = ws.run.canvas
    w, h = cv.w, cv.h
    pal = [cv._wire[cv._pal_map[i]] for i in range(64)]
    ui.chrome_inks(ws.theme_colors, NAMES)
    moy_play.chrome_toast_arm("", "", "", False, 0)     # an earlier test's, taken down
    moy_play.chrome_note("", "", "", 0)
    drawn, shell = {}, {}
    for kind in ("ok", "busy", "bad", "busy"):
        ws.notices.notice("Importing c.p8", "Writing the cart", kind)
        raw = (ctypes.c_uint16 * (w * h))()
        assert moy_play.chrome_overlay_draw(raw, w, h, pal, moy_play.kernel_ms())
        drawn.setdefault(kind, []).append(bytes(raw))
        ws.sys_canvas._buf[:] = bytes(len(ws.sys_canvas._buf))  # its edges blend over what is under
        assert ws.notices._draw_notice() is not None
        shell.setdefault(kind, []).append(bytes(ws.sys_canvas._buf))
    for got in (drawn, shell):
        assert got["busy"][0] == got["busy"][1]
        assert len({got["ok"][0], got["busy"][0], got["bad"][0]}) == 3
    ws.notices.withdraw("Importing c.p8")
    assert not moy_play.chrome_overlay_draw((ctypes.c_uint16 * (w * h))(), w, h, pal,
                                            moy_play.kernel_ms() + 1)


def test_a_key_notice_draws_its_cap_on_the_shell_and_in_the_kernel(ws):
    """A KEY_KINDS notice is a picture and a key's cap (moy_ui_key_banner),
    the kernel's copy the shell's pixels."""
    import console_notices
    cv = ws.run.canvas
    w, h = cv.w, cv.h
    pal = [cv._wire[cv._pal_map[i]] for i in range(64)]
    ui.chrome_inks(ws.theme_colors, NAMES)
    moy_play.chrome_toast_arm("", "", "", False, 0)
    moy_play.chrome_note("", "", "", 0)
    seen = set()
    for key, kind in (("Mic", "key_pause"), ("Start", "key_pause"), ("Mic", "key_moy"), ("Mic", "ok")):
        ws.notices.notice(key, "", kind)
        raw = (ctypes.c_uint16 * (w * h))()
        assert moy_play.chrome_overlay_draw(raw, w, h, pal, moy_play.kernel_ms())
        seen.add(bytes(raw))
        if kind in console_notices.KEY_KINDS:
            x, _y, bw, _h = ws.notices._draw_notice()
            cols = [i % w for i, v in enumerate(raw) if v]
            assert min(cols) <= x and max(cols) >= x + bw - 1, "the shell's card's width"
    assert len(seen) == 4
    ws.notices.withdraw("Mic")
