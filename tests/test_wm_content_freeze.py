"""The focused-window CONTENT FREEZE (wm_windowed._content_static -- the first
slice of the surface-granularity damage model, docs/surface_model_v1.md §14.1).

A painted frame that provably did not change the focused window's content skips
its re-render and presents the retained win.buf stamp instead (the map tab's
draw is ~70ms on P4 glass, the stamp ~14ms). "Provably" = nothing marked the UI
dirty, no pointer down/click this frame or last (the drag-driven handlers --
paint strokes, map pans, scrolls -- mutate content WITHOUT marking dirty and
rely on pointer-state arming), the buffer isn't stale, and the content isn't a
self-animating surface (music preview / bluetooth panel / update screen).

These pin:
  * a cursor-move-only paint does NOT re-render the focused content;
  * pixels of that frozen frame == a live re-render (the freeze is invisible);
  * dirty, pointer-down, and release-edge frames DO re-render;
  * a stale buffer (fresh build / _direct_render bypass) forces one refill;
  * the self-animating exclusions re-render on animation-armed frames.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


from ws_helpers import build_desktop_ws


def _ws(tmp_path, **kw):
    ws = build_desktop_ws(tmp_path, **kw)
    ws.launcher.sel = next(i for i, it in enumerate(ws.launcher.items)
                           if it.get("path"))
    return ws


from ws_helpers import make_drv as _drv


from ws_helpers import quiesce as _quiesce
import pytest
from ws_helpers import boot_on_fixture

@pytest.fixture(autouse=True)
def _on_the_night_fixture(monkeypatch):
    """Every workstation here boots on the `night` fixture (ws_helpers): a
    palette theme with no look, drawn in the default's look flat."""
    boot_on_fixture(monkeypatch)


def _count_draws(ws, kind):
    """Wrap the content Layer's draw with a counter (instance-attr shadow)."""
    layer = ws._content_layers[kind]
    calls = [0]
    orig = layer.draw
    layer.draw = lambda dt: (calls.__setitem__(0, calls[0] + 1), orig(dt))[1]
    return calls


def _settled_settings(tmp_path):
    """Settings open in its window, one dirty paint settled, toast quiesced.
    Returns (ws, drv, win)."""
    ws = _ws(tmp_path)
    drv = _drv(ws)
    ws.open_settings()
    drv.frame(0.0)
    _quiesce(ws)
    ws.mark_dirty()
    drv.frame(0.0)                    # settle: buf filled, _buf_stale cleared
    return ws, drv, ws.wm.windows["settings"]


def test_cursor_move_skips_focused_content_render(tmp_path):
    ws, drv, win = _settled_settings(tmp_path)
    assert win._buf_stale is False
    calls = _count_draws(ws, "settings")
    drawn = ws.frame_state.frames_drawn
    drv.pan(1, 0)                     # trackball nudge: visible cursor moves
    drv.frame(0.0)
    drv.pan(0, 0)
    assert ws.frame_state.frames_drawn == drawn + 1   # the frame DID paint (not gated off)
    assert calls[0] == 0                   # ...but the content did not re-render


def test_frozen_frame_matches_live_render(tmp_path):
    """The freeze is invisible: a cursor-armed frozen frame's pixels equal a
    forced live re-render of the same frame (same pointer position)."""
    ws, drv, _win = _settled_settings(tmp_path)
    drv.pan(1, 0)
    drv.frame(0.0)                    # frozen paint (content stamped from buf)
    drv.pan(0, 0)
    frozen = bytes(ws.sys_canvas._buf)
    ws.mark_dirty()
    drv.frame(0.0)                    # live re-render, identical pointer state
    live = bytes(ws.sys_canvas._buf)
    assert frozen == live


def test_dirty_frame_rerenders(tmp_path):
    ws, drv, _win = _settled_settings(tmp_path)
    calls = _count_draws(ws, "settings")
    ws.mark_dirty()
    drv.frame(0.0)
    assert calls[0] == 1


def test_pointer_down_and_release_edge_rerender(tmp_path):
    """Down frames and the release-edge frame after them must render live: the
    drag-driven handlers mutate content without marking dirty, and release
    handlers may consume p.click before the draw sees it -- only the NEXT
    position-only frame may freeze again."""
    ws, drv, win = _settled_settings(tmp_path)
    calls = _count_draws(ws, "settings")
    cx, cy, cw, ch = win.content_rect()
    drv.touch(cx + cw // 2, cy + ch - 4)   # press in the window's content
    drv.frame(0.0)
    down_calls = calls[0]
    assert down_calls >= 1                 # down frame rendered live
    drv.touch_up()
    drv.frame(0.0)                         # release edge: last frame was down
    assert calls[0] > down_calls
    _quiesce(ws)
    ws.mark_dirty()
    drv.frame(0.0)                         # settle whatever the tap changed:
    for _ in range(8):                     # a tapped stop's page may owe frames
        if not ws.settings_layer._host.owed:
            break
        drv.frame(0.0)
    assert not ws.settings_layer._host.owed
    drv.frame(0.0)                         # a frame with nothing to paint: the window's
    assert not win._buf_stale              # buffer, which its frames left behind the
                                           # glass, is refilled from it
    after_settle = calls[0]
    drv.pan(1, 0)
    drv.frame(0.0)                         # position-only: freeze resumes
    drv.pan(0, 0)
    assert calls[0] == after_settle


def test_stale_buffer_forces_one_refill(tmp_path):
    """A buffer left behind the truth (fresh _build_content, or a gesture's
    _direct_render that painted past it) forces ONE live render on the next
    paint, then the freeze resumes. A cursor's frame is quiet, so an app on
    the verbs renders that once straight into the glass (`_direct_render`)
    and its buffer stays behind until a frame with nothing to paint refills
    it from the glass (`refill_step`)."""
    ws, drv, win = _settled_settings(tmp_path)
    calls = _count_draws(ws, "settings")
    win._buf_stale = True
    drv.pan(1, 0)
    drv.frame(0.0)
    assert calls[0] == 1                   # the one live render
    drv.frame(0.0)                         # cursor still moving: frozen again
    drv.pan(0, 0)
    assert calls[0] == 1
    drv.frame(0.0)                         # nothing to paint: the buffer refills
    assert win._buf_stale is False
    drv.pan(1, 0)
    drv.frame(0.0)                         # and the freeze serves it
    drv.pan(0, 0)
    assert calls[0] == 1


def test_bluetooth_animation_excluded_from_freeze(tmp_path):
    """The settings window's async bluetooth states repaint themselves on
    animation-armed frames (nothing marks dirty) -- the freeze must not
    swallow them."""
    ws, drv, _win = _settled_settings(tmp_path)
    ws.settings_layer.open_page("bt")
    drv.frame(0.0)
    _quiesce(ws)
    calls = _count_draws(ws, "settings")
    ws.settings_layer.bluetooth_animating = lambda: True
    drv.frame(0.0)                         # animation-armed, pointer idle
    drv.frame(0.0)
    assert calls[0] == 2


def test_music_preview_excluded_from_freeze(tmp_path):
    """A playing music preview animates the Editor window's content (playhead +
    PLAY/STOP) without marking dirty -- _content_static must exclude it."""
    ws = _ws(tmp_path)
    drv = _drv(ws)
    ws.home.open_projects()
    drv.frame(0.0)
    g = ws.projects_grid
    g.sel = next(i for i, it in enumerate(g.items) if it.get("type") != "new")
    ws.home.launch_selected(g)
    drv.frame(0.0)
    ws.editor_app.set_tab("music")
    drv.frame(0.0)
    _quiesce(ws)
    ws.mark_dirty()
    drv.frame(0.0)                         # settle
    win = ws.wm.windows["menu"]
    assert win.kind == "menu"
    assert ws.wm._content_static(win) is True
    ws.music_ui.music_preview = object()
    assert ws.wm._content_static(win) is False
    ws.music_ui.music_preview = None
    assert ws.wm._content_static(win) is True


def test_drag_release_restarts_the_backdrop_restore(tmp_path):
    """Letting go of a fast window drag must restart the trail restore.

    Owner report 2026-08-02: "drag a window very fast and let go" leaves the
    window drawn twice; dwell before letting go and it does not. On glass the
    three framebuffers were captured mid-symptom holding the window at three
    DIFFERENT drag positions -- the panel shows whichever the rotation lands on.

    _BackdropLayer.draw skips the restore once _desk_streak >= _retained_n(),
    and a drag saturates it. Geometry is in the desk signature, which is tracked
    silently while a gesture is live, so release finds it equal and nothing
    restarts the streak: the next painted frame rotates onto a buffer holding
    the old position and skips the very restore that would erase it. Resetting
    the streak on release makes that frame restore instead.

    Bisected on hardware: this reset alone fixes it; forcing _full_debt as well
    (the first attempt) changed nothing and was dropped.
    """
    ws, drv, win = _settled_settings(tmp_path)
    wm = ws.wm
    x0, y0 = win.x + win.w // 2, win.y + win.title_h // 2

    ws.pointer.x, ws.pointer.y = x0, y0          # grab the title strip
    ws.pointer.down = True
    ws.pointer.click = True                      # the press EDGE arms the grab
    ws.router.handle_pointer()
    ws.pointer.click = False
    # No drv.frame() inside the gesture: the driver re-polls input and would
    # clear pointer.down, ending the drag before the release under test.
    for step in (60, 140, 240):                  # fast: big jumps per frame
        ws.pointer.x, ws.pointer.y = x0 - step, y0 + step // 2
        ws.router.handle_pointer()
    assert wm._drag is not None, "the title-strip grab did not start a drag"
    wm._desk_streak = wm.retained_n()           # a drag saturates the streak

    ws.pointer.down = False                      # let go
    ws.router.handle_pointer()
    assert wm._drag is None
    assert wm._desk_streak == 0, (
        "release left the restore skipped (streak %d): the buffers the drag "
        "never reached keep the old window" % wm._desk_streak)


def test_a_held_press_on_a_full_windows_row_head_keeps_the_freeze(tmp_path):
    """A full-screen window's row head (its icon and title, which the WM
    draws) is chrome, as a strip is: a press held there (short of the drag
    that restores the window) reaches no content, so the focused content
    stays frozen while it is held and on its release (its press edge marks
    the frame, as every press does). A press in the content renders live
    again."""
    from runtime import moy_input as _mi
    ws, drv, win = _settled_settings(tmp_path)
    wm = ws.wm
    wm.toggle_max(win)
    ws.input_used("touch")                       # the input a finger's press is
    ws.mark_dirty()
    drv.frame(0.0)
    drv.frame(0.0)
    assert win.saved is not None and win._buf_stale is False
    content = ws._content_layers["settings"]
    fed = [0]
    orig = content.handle_pointer

    def spy(px, py, click):              # a press or its drag; hovers are inert
        if click or ws.pointer.down:
            fed[0] += 1
        return orig(px, py, click)

    content.handle_pointer = spy
    calls = _count_draws(ws, "settings")
    x, y = win.x + 30, win.y + win.title_h // 2
    assert wm._on_row_head(win, x, y)
    drv.touch(x, y)
    drv._buttons(_mi.PB_PRIMARY, False)          # a finger: no mouse button held
    drv.frame(0.0)                               # the press edge: a dirty frame
    calls[0] = 0
    for dx in (1, 2, 3, 2):                      # held, short of a drag
        drv.touch_drag(x + dx, y)
        drv.frame(0.0)
    drv.touch_up()
    drv.frame(0.0)
    drv.frame(0.0)
    assert fed[0] == 0, "the row head's press reached the content"
    assert calls[0] == 0, "the content re-rendered under a press on chrome"
    cx, cy, cw, ch = win.content_rect()
    drv.touch(cx + cw // 2, cy + ch // 2)
    drv._buttons(_mi.PB_PRIMARY, False)
    drv.frame(0.0)
    assert fed[0] > 0 and calls[0] > 0, "a press in the content renders live"


def _settings_beside_a_throttled_game(tmp_path):
    """Two games on the desk -- Star Catcher in the running set, throttled,
    Brick Siege the front -- and Settings focused over neither, settled.
    Returns (ws, drv, win, proc)."""
    from ws_helpers import open_cart
    ws = _ws(tmp_path)
    drv = _drv(ws)
    ws.home.open_desk()
    drv.frame(0.0)
    for title in ("Star Catcher", "Brick Siege"):
        open_cart(ws, title)
        drv.frame(1 / 30)
        game = ws.wm.windows["desktop"]
        if game.saved is not None:
            ws.wm.toggle_max(game)
        drv.frame(1 / 30)
    proc = ws.procs.list[0]
    ws.open_settings()
    drv.frame(1 / 30)
    win = ws.wm.windows["settings"]
    ws.wm._move_window(win, 20, win.y)    # clear of both games
    _quiesce(ws)
    ws.mark_dirty()
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    return ws, drv, win, proc


def test_a_throttled_game_beside_leaves_the_freeze_as_it_was(tmp_path):
    """The throttle rule sits beside §14.1's freeze and replaces none of it
    (docs/os_2026-11/processes.md §1): with a game of the running set
    throttled on the desk, a cursor-move frame still presents the focused
    window's retained content, while the throttled game takes its update
    every frame and its draw every Nth."""
    ws, drv, win, proc = _settings_beside_a_throttled_game(tmp_path)
    assert ws.wm.focus_key == "settings" and proc.state == "throttled"
    assert win._buf_stale is False
    calls = _count_draws(ws, "settings")
    ups, draws = proc.ups, proc.draws
    for i in range(4):
        drv.pan(1 if i % 2 == 0 else -1, 0)
        drv.frame(1 / 30)
    drv.pan(0, 0)
    assert calls[0] == 0                       # the focused content froze
    assert proc.ups - ups == 4 * 2             # its world's 60 steps a second, in 30 frames
    assert proc.draws - draws == 4 // ws.procs.n
    ws.mark_dirty()
    drv.frame(1 / 30)
    assert calls[0] == 1                       # a change still renders live
