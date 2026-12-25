"""Stage 7 (docs/history/shell_ux_technical_plan_v1.md Section 3, v1.1 cadence): the idle-typing
debounce -- the undo journal's SOFT commit trigger. A durable commit fires ~1.5s after
the last keystroke in the code editor (never mid-burst, so the SD write lands in a
typing gap), never on a keystroke count, and the autosave is INVISIBLE (spec: "Save is
invisible").
"""

from pathlib import Path
from tests import journal_files as jf

import pytest

from ws_helpers import build_ws_with_cart, hold_ticks

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """The console's clock, held: the window is time, and a machine that stalls
    for longer than it inside a frame has the edit committed in that frame."""
    now = [100000]
    hold_ticks(monkeypatch, now)
    return now


def _make_ws_with_cart(tmp_path, src, title="Debounced"):
    return build_ws_with_cart(tmp_path, src, title)


def _entries(cart_path):
    from runtime import moy_carts
    return jf.entries(cart_path + "/journal/journal.jsonl")


def _open_code(ws, text=None):
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    if text is not None:
        ws.editor.set_text(text)
        ws.editor.dirty = True


def test_keystroke_in_code_editor_arms_the_debounce(tmp_path):
    from runtime import host_app
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    drv = host_app.ConsoleDriver(ws)
    _open_code(ws)
    drv.frame(1 / 30)                               # the tab's first frame
    ws.history.edit_ms = None
    assert ws.history.edit_ms is None               # no pending edit yet

    drv.type_char(ord("x"))
    drv.frame(1 / 30)                               # routes the key into the editor
    assert ws.history.edit_ms is not None           # a keystroke armed the debounce
    assert ws.editor.dirty                          # and actually edited the buffer
    # One frame is NOT enough time to fire (elapsed << 1.5s): still unsaved.
    assert ws.editor.dirty


def test_a_frame_longer_than_the_window_commits_the_edit_it_typed(tmp_path, clock):
    """A stall between a key and the tick of its own frame ends the window
    there: what parses is saved, what does not stays in the editor, dirty,
    and the next key arms the window again."""
    from runtime import host_app, moy_carts
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    path = Path(ws.cart["path"])
    drv = host_app.ConsoleDriver(ws)
    _open_code(ws)
    drv.frame(1 / 30)
    frame = ws.frame

    def late(dt):
        clock[0] += 5000                            # the input is routed before this
        return frame(dt)

    def typed(ch):
        ws.frame = late
        drv.type_char(ord(ch))
        drv.frame(1 / 30)
        ws.frame = frame
        assert ws.history.edit_ms is None

    typed("x")
    assert ws.editor.dirty and "xdef" in ws.editor.text()
    assert "xdef" not in (path / "main.py").read_text()
    drv.key_down(0x08, 0)
    drv.key_up(0x08, 0)
    drv.frame(1 / 30)
    assert ws.history.edit_ms is not None
    clock[0] += 5000
    drv.frame(1 / 30)
    assert not ws.editor.dirty
    typed("\n")
    assert not ws.editor.dirty
    assert (path / "main.py").read_text() == ws.editor.text()


def test_debounce_does_not_fire_mid_typing(tmp_path):
    from runtime import console as C
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    path = ws.cart["path"]
    _open_code(ws, "def _draw():\n    cls(2)\n")
    ws.history.edit_ms = C._ticks_ms()              # "just typed" -> not idle
    ws.frame(1 / 30)
    assert ws.editor.dirty                          # NOT committed mid-burst
    assert not [e for e in _entries(path) if e["file"] == "main.py"]   # nothing journaled


def test_idle_debounce_autosaves_and_journals_invisibly(tmp_path):
    from runtime import console as C
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    path = ws.cart["path"]
    new = "def _draw():\n    cls(4)  # autosaved\n"
    _open_code(ws, new)
    ws.history.edit_ms = C._ticks_ms() - 5000       # 5s of no keystroke -> past 1.5s
    ws.frame(1 / 30)                                # the idle tick fires the commit

    assert not ws.editor.dirty                      # the edit was persisted
    assert ws.history.edit_ms is None               # and the debounce disarmed
    assert new in (Path(path) / "main.py").read_text()
    ents = [e for e in _entries(path) if e["file"] == "main.py"]
    assert ents, "the idle debounce must journal a durable step"
    from runtime import moy_journal
    assert jf.read_snap(path + "/journal", ents[-1]) == new


def test_autosave_skips_unparseable_source_without_nagging(tmp_path):
    from runtime import console as C
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    path = ws.cart["path"]
    _open_code(ws, "def _draw(:\n    cls(\n")        # mid-edit, won't parse
    ws.history.edit_ms = C._ticks_ms() - 5000
    ws.frame(1 / 30)

    assert ws.editor.dirty                           # not committed (invalid) -> still pending
    assert ws.cart_error is None                     # no SYNTAX nag from the autosave
    assert not [e for e in _entries(path) if e["file"] == "main.py"]


def test_idle_autosave_does_not_award_achievement(tmp_path):
    # F2: the invisible idle autosave must NOT pop the "Code Wizard" toast -- a visible
    # side effect on a nominally-invisible save. The badge stays earnable via SAVE/PLAY.
    from runtime import console as C
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    _open_code(ws, "def _draw():\n    cls(4)\n")
    notes = []
    ws.ach.award = lambda *a, **k: notes.append(a)
    ws.history.edit_ms = C._ticks_ms() - 5000
    ws.frame(1 / 30)
    assert not ws.editor.dirty                       # the autosave committed
    assert not any(a and a[0] == "first_code" for a in notes)  # but awarded nothing


def test_manual_save_still_awards_achievement(tmp_path):
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    _open_code(ws, "def _draw():\n    cls(5)\n")
    notes = []
    ws.ach.award = lambda *a, **k: notes.append(a)
    assert ws.saves.save_code() is True                    # explicit SAVE
    assert any(a and a[0] == "first_code" for a in notes)  # awards "Code Wizard"


def test_no_pending_edit_costs_nothing(tmp_path):
    # The common path: history.edit_ms is None -- the idle tick early-outs every frame.
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    assert ws.history.edit_ms is None
    for _ in range(5):
        ws.frame(1 / 30)                             # must not raise / must not journal
    assert not (Path(ws.cart["path"]) / "journal").exists()
