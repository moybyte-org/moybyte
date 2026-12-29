"""#154: the Editor's commit rides the idle debounce on EVERY tab, not just code.

A commit is the dearest thing the Editor does (serialize + store write + journal
append). On six of the seven tabs it used to fall on a TAB SWITCH or on PLAY --
inside the interaction, where the kid feels all of it. These pin that it now
lands in the gap the kid already left, that it does not land while they are
still working, and that the hard exit paths (test_autosave_exit) keep theirs.

Driven through the same shared console the device runs."""

import pytest

from runtime.history_router import DRAW_TABS
from runtime.ticks import _ticks_ms
from ws_helpers import build_ws as _ws
from ws_helpers import hold_ticks


def _editable(ws):
    while not ws.launcher.items[ws.launcher.sel].get("path"):
        ws.launcher.sel += 1
    cart = ws.launcher.items[ws.launcher.sel]
    ws.open_in_editor()
    return cart["path"]


def _lua_editable(ws):
    """A seeded `runtime: "lua"` cart, open on the Code tab. Its source is not
    valid PYTHON, which is the whole point of the tests below."""
    cart = next(c for c in ws.carts.all if c.get("runtime") == "lua")
    ws.open_in_editor(cart)
    ws.text.set_menu_view("code")
    return cart["path"]


def _quiet_ms(ws):
    """The quiet window the ACTIVE tab's commit waits out -- the drawing tabs wait
    far longer than the typed ones (a pause between strokes is not the end of the
    work), so a test that ages a debounce has to age it past the right one."""
    return (ws.history.draw_debounce_ms if ws.menu_view in DRAW_TABS
            else ws.history.edit_debounce_ms)


def _go_idle(ws):
    """Age the debounce past the active tab's window and run the frame hook."""
    ws.history.edit_ms = _ticks_ms() - _quiet_ms(ws) - 1
    ws.history.idle_tick()


def _still_working(ws):
    ws.history.edit_ms = _ticks_ms()
    ws.history.idle_tick()


def _paint_a_pixel(ws, color=11):
    ws.text.open_paint()
    pe = ws.paint
    pe.n = 0
    pe.color = color
    pe.paint(0, 0)


# -- the tab ladder ---------------------------------------------------------

def test_a_paint_edit_commits_on_the_debounce_without_leaving_the_tab(tmp_path):
    from runtime import moy_carts
    from runtime.editors_sheet import SpriteSheet
    ws = _ws(tmp_path)
    path = _editable(ws)
    _paint_a_pixel(ws)
    assert ws.sheet.dirty is True

    _go_idle(ws)

    assert ws.sheet.dirty is False               # the tab is clean now
    assert ws.menu_view == "paint"               # ...and nobody left it
    sheet = SpriteSheet.from_hex(moy_carts.load(path)["sprites"])
    assert sheet.tget(0, 0, 0) == 11


def test_the_debounce_does_not_fire_while_the_kid_is_still_painting(tmp_path):
    ws = _ws(tmp_path)
    _editable(ws)
    _paint_a_pixel(ws)

    _still_working(ws)

    assert ws.sheet.dirty is True                # nothing was written mid-stroke
    assert ws.history.edit_ms is not None        # ...and the debounce is still armed


# -- the drawing tabs wait out a LONG pause ---------------------------------
#
# Owner, T-Deck 2026-09-06: "paint tab seems slower than before". A kid pauses
# between strokes constantly, and on the typing window every one of those pauses
# bought a whole-sheet to_hex plus an SD write -- a freeze per pause, where the
# commit-on-leave it replaced charged once.

def test_a_pause_between_two_strokes_does_not_commit(tmp_path):
    """Two seconds of looking at the drawing is not the end of it."""
    ws = _ws(tmp_path)
    _editable(ws)
    _paint_a_pixel(ws)

    ws.history.edit_ms = _ticks_ms() - 2000       # the kid stopped to look
    ws.history.idle_tick()
    assert ws.sheet.dirty is True                 # nothing written into the pause
    assert ws.history.edit_ms is not None         # ...still armed for the real gap

    _paint_a_pixel(ws, color=12)                  # and the next stroke lands
    ws.history.edit_ms = _ticks_ms()
    ws.history.idle_tick()
    assert ws.sheet.dirty is True


def test_the_drawing_tabs_wait_longer_than_the_typed_ones(tmp_path):
    """One quiet window per KIND of tab, and the drawing one is the longer.
    Pinned as a relation, not as two numbers: what matters is that a stroke gap
    cannot be mistaken for a typing gap."""
    ws = _ws(tmp_path)
    assert ws.history.draw_debounce_ms > ws.history.edit_debounce_ms
    assert DRAW_TABS == ("paint", "map", "scene", "music")


def test_the_long_quiet_period_commits_once(tmp_path, monkeypatch):
    """Past the drawing window the commit lands, exactly once -- the debounce
    disarms with it, so a static editor screen does not re-write every frame."""
    from runtime import moy_carts, moy_catalogue
    from runtime.editors_sheet import SpriteSheet
    ws = _ws(tmp_path)
    path = _editable(ws)
    _paint_a_pixel(ws, color=14)

    writes = []
    real = moy_catalogue.save_step
    monkeypatch.setattr(moy_catalogue, "save_step", lambda *a, **k: (writes.append(1), real(*a, **k))[1])

    ws.history.edit_ms = _ticks_ms() - ws.history.draw_debounce_ms - 1
    ws.history.idle_tick()
    ws.history.idle_tick()                        # the frames that follow it
    ws.history.idle_tick()

    assert writes == [1]
    assert ws.history.edit_ms is None
    sheet = SpriteSheet.from_hex(moy_carts.load(path)["sprites"])
    assert sheet.tget(0, 0, 0) == 14


def test_a_held_finger_holds_the_commit_off_until_the_release(tmp_path):
    """A quiet window can elapse UNDER a finger -- a kid holding still mid-stroke
    is not idle, and a commit there is a freeze in the middle of the drawing. The
    tick stays armed and lands the write once the finger comes up."""
    ws = _ws(tmp_path)
    _editable(ws)
    _paint_a_pixel(ws)

    ws.history.pointer_down = True
    ws.history.edit_ms = _ticks_ms() - ws.history.draw_debounce_ms - 1
    ws.history.idle_tick()
    assert ws.sheet.dirty is True                 # nothing written under the finger
    assert ws.history.edit_ms is not None         # ...and it did NOT disarm

    ws.history.pointer_down = False               # the finger comes up
    ws.history.idle_tick()
    assert ws.sheet.dirty is False


def test_the_pointer_frame_is_what_stores_the_held_finger(tmp_path):
    """The flag is the kernel's one attribute store per pointer frame, and it is
    written whether or not the Editor is up -- a gesture that ended somewhere else
    must not leave it stale True, which would stall every later commit."""
    ws = _ws(tmp_path)
    _editable(ws)
    ws.text.open_paint()

    ws.pointer.x, ws.pointer.y = 40, 120
    ws.pointer.down = True
    ws.pointer.click = True
    ws.router.handle_pointer()
    assert ws.history.pointer_down is True

    ws.pointer.down = False
    ws.pointer.click = False
    ws.router.handle_pointer()
    assert ws.history.pointer_down is False


def test_the_whole_ladder_commits_on_the_debounce(tmp_path):
    """Each editing tab in turn: make it dirty, go idle, and it is clean --
    reached through save_current, so there is one commit ladder, not two."""
    ws = _ws(tmp_path)
    _editable(ws)

    ws.text.open_map()
    ws.run.project.tilemap.mset(0, 0, 4)
    assert ws.run.project.tilemap.dirty is True
    _go_idle(ws)
    assert ws.run.project.tilemap.dirty is False

    ws.text.open_scene()
    se = ws.scene_ui.sceneedit
    se.place(16, 16)
    assert se.dirty is True
    _go_idle(ws)
    assert se.dirty is False

    ws.text.open_music()
    me = ws.music_ui.musicedit
    me.nudge_pitch(1)
    assert me.dirty is True
    _go_idle(ws)
    assert me.dirty is False


def test_a_config_edit_commits_on_the_debounce(tmp_path):
    from runtime import moy_carts
    ws = _ws(tmp_path)
    path = _editable(ws)
    ws.text.set_menu_view("cards")
    ws.run.project.config["fps"] = 12

    _go_idle(ws)

    assert moy_carts.load(path)["cfg"]["fps"] == 12


def test_a_code_edit_still_waits_for_source_that_parses(tmp_path):
    """Code keeps its own gate: a mid-edit syntax error waits (no nag, no
    half-written program journaled), and the save lands once it parses."""
    from runtime import moy_carts
    ws = _ws(tmp_path)
    path = _editable(ws)
    ws.text.set_menu_view("code")
    ws.editor.set_text("def _draw(:\n")
    ws.editor.dirty = True

    _go_idle(ws)
    assert "def _draw(:" not in moy_carts.load(path)["src"]

    ws.editor.set_text("def _draw():\n    cls(7)\n")
    ws.editor.dirty = True
    _go_idle(ws)
    assert "cls(7)" in moy_carts.load(path)["src"]


def test_the_debounce_still_refuses_source_that_does_not_parse(tmp_path):
    """The SOFT half of the split gate (#154). The hard exits write half-typed
    Python (test_autosave_exit); the debounce must not, or every pause inside a
    line would publish a broken cart -- and it must not move the caret either."""
    from runtime import moy_carts
    ws = _ws(tmp_path)
    path = _editable(ws)
    ws.text.set_menu_view("code")
    ws.editor.set_text("def _draw():\n    cls(3)\n")
    assert ws.saves.save_code() is True
    good = moy_carts.load(path)["src"]

    ws.editor.set_text("def _draw():\n    cls(3)\n    x = (\n")
    ws.editor.dirty = True
    ws.editor.row, ws.editor.col = 0, 3
    _go_idle(ws)

    assert moy_carts.load(path)["src"] == good   # the good file still stands
    assert (ws.editor.row, ws.editor.col) == (0, 3)


# -- the gate is the cart's RUNTIME's (#154/#67) ----------------------------

def test_the_parse_gate_answers_per_runtime(tmp_path):
    """The store verb every commit path asks. Python is compile()d; a lua cart
    answers ok UNCHECKED, because neither tier has a syntax-only Lua entry --
    so the gate degrades to COMMIT, never to never-commit."""
    from runtime import moy_carts
    py, lua = {"runtime": "python"}, {"runtime": "lua"}
    assert moy_carts.runtime_compile_check(py, "def _draw():\n    cls(7)\n")[0] is True
    assert moy_carts.runtime_compile_check(py, "def _draw(:\n")[0] is False
    assert moy_carts.runtime_compile_check(lua, "function _draw() cls(7) end\n")[0] is True
    assert moy_carts.runtime_compile_check(lua, "function _draw(\n")[0] is True
    assert moy_carts.runtime_compile_check(None, "def _draw(:\n")[0] is False


def test_a_lua_code_edit_commits_on_the_debounce(tmp_path):
    """Found on glass on the Guition: a Lua cart's Code tab sat dirty through
    the whole pause and main.lua came back byte-unchanged, because the idle
    commit asked the PYTHON compiler about Lua source."""
    from runtime import moy_carts
    ws = _ws(tmp_path)
    path = _lua_editable(ws)
    ws.editor.set_text("function _draw() cls(9) end\n")
    ws.editor.dirty = True

    _go_idle(ws)

    assert ws.editor.dirty is False
    assert ws.menu_view == "code"                 # ...and nobody left the tab
    assert "cls(9)" in moy_carts.load(path)["src"]
    assert ws.cart_error is None                  # no Python syntax error shown


def test_a_broken_lua_chunk_commits_and_hard_commits(tmp_path):
    """The recorded degradation: with no Lua parse gate on either tier, half-typed
    Lua persists rather than being held back. Pinned so that giving moycore and
    the host binding a compile-only entry is a deliberate change to this line, and
    so that the hard path stays a path -- it used to refuse EVERY Lua commit."""
    from runtime import moy_carts
    ws = _ws(tmp_path)
    path = _lua_editable(ws)
    ws.editor.set_text("function _draw( cls(9)\n")
    ws.editor.dirty = True

    _go_idle(ws)
    assert "function _draw( cls(9)" in moy_carts.load(path)["src"]

    ws.editor.set_text("function _draw( cls(4)\n")
    ws.editor.dirty = True
    ws.text.set_menu_view("cards")                     # tab leave: the commit is owed
    ws.frame(1 / 30)                              # ...and this frame pays it
    assert "cls(4)" in moy_carts.load(path)["src"]


# -- what the debounce must NOT do ------------------------------------------

def test_a_clean_tab_writes_nothing_when_the_debounce_fires(tmp_path, monkeypatch):
    """The clean-tab guard is what keeps a stray debounce free: a tab nobody
    touched must not pay a store write for having been looked at."""
    from runtime import moy_catalogue
    ws = _ws(tmp_path)
    _editable(ws)
    ws.text.open_paint()

    writes = []
    monkeypatch.setattr(moy_catalogue, "save_step",
                        lambda *a, **k: writes.append(a))
    _go_idle(ws)

    assert writes == []


def test_the_debounce_does_not_commit_once_the_editor_is_gone(tmp_path, monkeypatch):
    """A debounce armed in the Editor and left armed by a fast exit must not fire
    into a torn-down workspace -- the exit path already hard-committed."""
    ws = _ws(tmp_path)
    _editable(ws)
    _paint_a_pixel(ws)
    ws.history.edit_ms = _ticks_ms() - ws.history.edit_debounce_ms - 1

    ws.spine.exit()                                    # context-X: hard-commits, goes home
    assert ws.screen == "launcher"

    commits = []
    monkeypatch.setattr(ws.editor_app, "save_current",
                        lambda: commits.append(1))
    ws.history.idle_tick()                       # the stale timer fires here

    assert commits == []


# -- arming it --------------------------------------------------------------

def test_a_touch_in_an_editor_tab_arms_the_debounce(tmp_path):
    """paint/map/scene/music are drawn at, not typed at. Arming only on keys is
    what left them committing on the tab switch instead."""
    ws = _ws(tmp_path)
    _editable(ws)
    ws.text.open_paint()
    ws.history.edit_ms = None

    ws.pointer.x, ws.pointer.y = 40, 120
    ws.pointer.down = True
    ws.pointer.click = True
    ws.router.handle_pointer()

    assert ws.history.edit_ms is not None


def test_the_launcher_does_not_arm_the_debounce(tmp_path):
    ws = _ws(tmp_path)
    ws.history.edit_ms = None

    ws.pointer.x, ws.pointer.y = 40, 120
    ws.pointer.down = True
    ws.pointer.click = True
    ws.router.handle_pointer()

    assert ws.history.edit_ms is None


# -- the exit path the ladder did not have ----------------------------------

def test_the_ota_reboot_commits_an_open_editor_first(tmp_path):
    """Every other exit path hard-commits (test_autosave_exit). A reboot into a
    new image did not, and on the windowed tier an Editor window can be open
    beside the update screen with an edit still inside its debounce window."""
    from runtime import moy_carts
    from runtime.editors_sheet import SpriteSheet
    ws = _ws(tmp_path)
    path = _editable(ws)
    _paint_a_pixel(ws, color=13)

    class _Updater:
        def __init__(self):
            self.reset_called = False

        def reset(self):
            self.reset_called = True

    ws.updater = _Updater()
    layer = ws.update_ui
    layer._upd_phase = "done"
    layer._upd_at = _ticks_ms() - 5000        # past the "UPDATED!" pause
    layer._pump_update(1 / 30)

    assert ws.updater.reset_called is True
    sheet = SpriteSheet.from_hex(moy_carts.load(path)["sprites"])
    assert sheet.tget(0, 0, 0) == 13


# -- a commit the store refuses ----------------------------------------------

def _edit_code(ws):
    ws.text.set_menu_view("code")
    ws.editor.set_text("def _draw():\n    cls(9)\n")
    ws.editor.dirty = True
    return lambda cart: "cls(9)" in cart["src"]


def _edit_sprites(ws):
    _paint_a_pixel(ws)
    ws.sheet.dirty = True
    want = ws.sheet.to_hex()
    return lambda cart: cart["sprites"] == want


def _edit_flags(ws):
    ws.text.open_paint()
    ws.run.project.flags[3] = 5
    ws.run.project.flags_dirty = True
    return lambda cart: bytes.fromhex(cart["flags"])[3] == 5


def _edit_map(ws):
    ws.text.open_map()
    ws.run.project.tilemap.mset(0, 0, 4)
    want = ws.run.project.tilemap.to_hex()
    return lambda cart: cart["map"] == want


def _edit_config(ws):
    ws.text.set_menu_view("cards")
    ws.run.project.config["fps"] = 12
    return lambda cart: cart["cfg"]["fps"] == 12


REFUSED = {"code": _edit_code, "sprites": _edit_sprites, "flags": _edit_flags, "map": _edit_map,
           "config": _edit_config}


@pytest.mark.parametrize("how", ["raised", "answered"])
@pytest.mark.parametrize("what", REFUSED)
def test_a_commit_the_store_refused_is_tried_again_and_not_every_frame(tmp_path, monkeypatch, what, how):
    """Each try waits twice as long as the one before, a minute at the most,
    the error it left goes with the one that lands, and a key after one that
    failed has the tab's own wait. The saver says so as it is asked, or in
    its answer."""
    from runtime import moy_carts, moy_catalogue, moy_journal
    now = [1000000]
    hold_ticks(monkeypatch, now)
    ws = _ws(tmp_path)
    path = _editable(ws)
    saved = REFUSED[what](ws)
    h = ws.history
    tries, groups = [], []

    def refused(*a, **k):
        tries.append(now[0])
        if how == "raised" or what == "code":
            raise OSError(28, "no space")
        groups.append((a[1], 0, 0, 28))

    def answers():
        out = list(groups)
        del groups[:]
        return out
    m = pytest.MonkeyPatch()
    m.setattr(*((ws.carts_store, "save_code") if what == "code" else (moy_catalogue, "save_step")), refused)
    m.setattr(moy_journal, "save_steps", answers)
    h.edit_ms = now[0]
    for _ in range(160):                    # three minutes
        now[0] += 1000
        h.idle_tick()
    quiet = _quiet_ms(ws) // 1000
    gaps = [(b - a) // 1000 for a, b in zip(tries, tries[1:])]
    assert gaps[:3] == [2 * quiet, 4 * quiet, 8 * quiet][:len(gaps[:3])] and len(gaps) >= 3, gaps
    assert max(gaps) <= 60
    assert "Can't save" in ws.cart_error
    h.edit_ms = now[0] + 1                  # a key: the tab's own wait
    now[0] += 1 + quiet * 1000
    n = len(tries)
    h.idle_tick()
    assert len(tries) == n + 1
    m.undo()
    now[0] += 61000
    h.idle_tick()
    assert saved(moy_carts.load(path))
    assert ws.cart_error is None and h.edit_ms is None
    n = len(tries)
    now[0] += 61000
    h.idle_tick()
    assert len(tries) == n


def test_a_check_with_no_memory_left_is_made_again(tmp_path, monkeypatch):
    from runtime import moy_carts
    now = [1000000]
    hold_ticks(monkeypatch, now)
    ws = _ws(tmp_path)
    path = _editable(ws)
    saved = _edit_code(ws)

    def full(cart, src):
        raise MemoryError

    with monkeypatch.context() as m:
        m.setattr(ws.carts_store, "runtime_compile_check", full)
        _go_idle(ws)
    assert not saved(moy_carts.load(path)) and ws.editor.dirty
    now[0] += 1000
    ws.history.idle_tick()
    assert ws.editor.dirty, "the next frame tries nothing"
    now[0] += 2 * _quiet_ms(ws)
    ws.history.idle_tick()
    assert saved(moy_carts.load(path)) and ws.history.edit_ms is None


def test_source_that_does_not_parse_waits_for_a_key(tmp_path, monkeypatch):
    ws = _ws(tmp_path)
    _editable(ws)
    ws.text.set_menu_view("code")
    ws.editor.set_text("def _draw(:\n")
    ws.editor.dirty = True
    _go_idle(ws)
    assert ws.history.edit_ms is None and ws.cart_error is None


def test_a_theme_the_store_refused_is_written_later(tmp_path, monkeypatch):
    now = [1000000]
    hold_ticks(monkeypatch, now)
    ws = _ws(tmp_path)
    assert ws.look.edit_file()
    ws.input.begin_frame()
    ws.frame(1 / 30)
    doc = ws.editor_app.theme
    doc.ed.set_text(doc.ed.text() + "\n")
    doc.ed.dirty = True
    with monkeypatch.context() as m:
        m.setattr(ws.look, "file_write", lambda *a, **k: "no space")
        _go_idle(ws)
    assert not doc.clean()
    now[0] += 1000
    ws.history.idle_tick()
    assert not doc.clean(), "the next frame tries nothing"
    now[0] += 2 * _quiet_ms(ws)
    ws.history.idle_tick()
    assert doc.clean() and ws.history.edit_ms is None
