"""The text chords a keyboard without Ctrl makes (docs/history/input_review_2026-12.md
§5.2, changes 12 and 14): the T-Deck's Mic held with Z, Y, X, C, V or A
inside text, and a board's Super with C, V, X, Z, A or F, are that letter's
Ctrl chord (`InputRouter._mic_ctrl`, `_super_ctrl`)."""

from runtime import moy_input as mi, ui_draw
from test_notes_cart import _open, _press, _s, _seed, _type
from runtime import host_app
from ws_helpers import build_ws

def _note(tmp_path):
    ws = build_ws(tmp_path)
    _seed(ws, "one")
    ns, drv = _open(ws)
    _press(drv, "a")
    assert _s(ws)["view"] == "note" and ws.input.text_mode
    return ws, drv, _s(ws)["note"]


def _mic(drv, ch):
    """Mic (the console's key, `start`) held, `ch` typed under it, let go."""
    drv.hold("start", True)
    drv.frame(1 / 30)
    drv.type_char(ord(ch))
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    drv.hold("start", False)
    drv.frame(1 / 30)


def test_the_tdecks_mic_with_a_letter_in_text_is_its_ctrl_chord(tmp_path, monkeypatch):
    monkeypatch.setattr(host_app, "InputState", mi.InputTable)     # the boards' names: start
    ws, drv, doc = _note(tmp_path)
    ui_draw.input_kind("tdeck")
    try:
        _mic(drv, "a")                          # Mic+A: everything selected
        assert doc.field("sel") == len(doc.text()) > 0
        _mic(drv, "x")                          # Mic+X: cut
        assert doc.text() == ""
        _mic(drv, "v")                          # Mic+V: pasted back
        assert doc.text() != ""
        _mic(drv, "z")                          # Mic+Z: the paste undone
        assert doc.text() == "" and not ws.sysmenu.open, "a chord opens no menu"
    finally:
        ui_draw.input_kind("keys")


def test_a_boards_super_with_a_letter_is_its_ctrl_chord(tmp_path):
    ws, drv, doc = _note(tmp_path)
    for code in (ord("a"), ord("x")):
        drv.key_down(code, mi.SUPER)
        drv.frame(1 / 30)
        drv.key_up(code, mi.SUPER)
        drv.frame(1 / 30)
    assert doc.text() == "", "Super+A and Super+X selected all and cut it"
    drv.key_down(ord("z"), mi.SUPER)
    drv.frame(1 / 30)
    drv.key_up(ord("z"), mi.SUPER)
    drv.frame(1 / 30)
    assert doc.text() != "", "Super+Z undid the cut"
