"""The input conventions (#60), each driven through the real input path on
every path a desk keyboard and mouse take (`test_desk_keys.Keyboard`: the
simulator's driver, the browser page's events through
`web_input.apply_events`, a BLE keyboard's HID reports), and each answered
by the shared layer that owns it, not by one app.
"""

import pytest

from runtime import moy_input as mi, ui_draw
from test_desk_keys import Keyboard, _code, _px, _sprite, path  # noqa: F401 (the fixture)


# -- Ctrl+Shift+Z is redo, beside Ctrl+Y ----------------------------------------------

def test_ctrl_shift_z_types_ctrl_ys_byte():
    """The one place a key event becomes the byte every undo reads."""
    assert mi.typed(ord("Z") | (mi.CTRL | mi.SHIFT) << mi.MODS_AT) == 0x19
    assert mi.typed(ord("z") | mi.CTRL << mi.MODS_AT) == 0x1A


def test_ctrl_shift_z_redoes_on_the_sprite_tab(tmp_path, path):
    ws, kb = _sprite(tmp_path, path)
    kb.tap(ord("z"), mi.CTRL)
    assert _px(ws, 0, 0) == 0
    kb.tap(ord("Z"), mi.CTRL | mi.SHIFT)
    assert _px(ws, 0, 0) == 7, "Ctrl+Shift+Z redid the stroke"


def test_ctrl_shift_z_redoes_in_the_code_tab(tmp_path, path):
    ws, kb, ed = _code(tmp_path, path, "")
    for c in "ab":
        kb.tap(ord(c))
    kb.tap(ord("z"), mi.CTRL)
    assert ed.text() != "ab"
    kb.tap(ord("Z"), mi.CTRL | mi.SHIFT)
    assert ed.text() == "ab", "Ctrl+Shift+Z redid the typing"
