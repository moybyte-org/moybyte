"""A text field's Done and Cancel (owner call, 2026-10-18): while a field's
edit is open (Enter opened it, owner 2026-11-24), Enter is Done -- the text
kept, the edit ended (Settings' Name moves focus on) -- and Cancel puts back
the text it had when the edit began and ends it, focus staying on the
field. The T-Deck's Cancel is Mic+Backspace, its back inside text (its K
and Backspace type there); a Mic tap is the console's key, inside a field
too (owner, 2026-12-07). Esc and a pad's B cancel too, and the first back
in Settings' Name field cancels it rather than leaving Settings with what
was typed (design review N3-13)."""

import pytest

from runtime import ui_draw
from ws_helpers import build_ws, make_drv
from test_system_key import MIC, _mic, mic_backspace
from test_hint_inputs import _strip

_DT = 1 / 30


@pytest.fixture(autouse=True)
def _keys_after():
    yield
    ui_draw.input_kind("keys")


def _name_field(tmp_path, stored="Ada"):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.system.set("name", stored)
    ws.open_settings()
    sl = ws.settings_layer
    sl.show_row("name")
    for _ in range(3):
        drv.frame(_DT)
    assert not sl.typing(), "a focused field is a stop until Enter"
    drv.press("run")
    for _ in range(2):
        drv.frame(_DT)
    assert sl.typing() and ws.input.text_mode
    return ws, drv, sl


def _type(drv, text):
    for ch in text:
        drv.type_char(ord(ch))
        drv.frame(_DT)
        drv.frame(_DT)


def test_enter_keeps_the_text_and_leaves_the_field(tmp_path):
    ws, drv, sl = _name_field(tmp_path)
    _type(drv, "x")
    drv.type_char(13)
    drv.frame(_DT)
    drv.frame(_DT)
    assert ws.system.get("name") == "Adax"
    assert not sl.typing(), "Done leaves the field"


def test_the_tdecks_mic_backspace_cancels_the_field_and_puts_its_text_back(tmp_path):
    ws, drv, sl = _name_field(tmp_path)
    _type(drv, "xyz")
    ui_draw.input_kind("tdeck")
    mic_backspace(ws)
    assert not ws.sysmenu.open, "the chord opens no menu"
    drv.frame(_DT)
    drv.frame(_DT)
    assert ws.system.get("name") == "Ada"
    assert not sl.typing() and ws.screen == "settings"


def test_the_strip_follows_focus_out_of_the_field_in_the_same_frame(tmp_path, monkeypatch):
    """Once the field is cancelled the next frame's strip names the row
    focus moved to, not the field's Done and Cancel (seen on glass: the
    page settled with the field's strip under Brightness)."""
    from runtime import settings_layer
    ws, drv, sl = _name_field(tmp_path)
    from ui_said import said
    _type(drv, "q")
    ui_draw.input_kind("tdeck")
    mic_backspace(ws)
    ws.mark_dirty()
    with said() as got:
        drv.frame(_DT)
    drawn = [e[1] for e in got if e[0] == "hints"]
    assert drawn and drawn[-1] != tuple(settings_layer._HINT_TYPE), drawn


def test_mic_inside_a_field_is_the_console_key(tmp_path):
    """Mic never changes meaning (owner, 2026-12-07): in a field's edit its
    tap opens the system menu, and the edit is still open under it."""
    ws, drv, sl = _name_field(tmp_path)
    _type(drv, "q")
    ui_draw.input_kind("tdeck")
    _mic(ws, MIC, text=True)
    assert ws.sysmenu.open
    ws.sysmenu.close()
    drv.frame(_DT)
    assert sl.typing()


def test_undo_brings_back_the_typing_a_cancel_dropped(tmp_path):
    """Leaving text never throws typing away (owner, 2026-12-07): a one-line
    field's cancel puts its old text back, and Ctrl+Z on the field then
    brings what was typed back."""
    ws, drv, sl = _name_field(tmp_path)
    _type(drv, "xyz")
    ws.input_policy.back()
    drv.frame(_DT)
    drv.frame(_DT)
    assert ws.system.get("name") == "Ada" and ws.screen == "settings"
    drv.type_char(0x1A)
    drv.frame(_DT)
    drv.frame(_DT)
    drv.press("run")
    for _ in range(2):
        drv.frame(_DT)
    drv.type_char(13)
    drv.frame(_DT)
    drv.frame(_DT)
    assert ws.system.get("name") == "Adaxyz"


def test_esc_cancels_first_then_leaves(tmp_path):
    ws, drv, sl = _name_field(tmp_path)
    _type(drv, "q")
    ws.input_policy.back()                      # Esc, B, the bar's chevron
    drv.frame(_DT)
    drv.frame(_DT)
    assert ws.screen == "settings" and ws.system.get("name") == "Ada"
    ws.input_policy.back()                      # This console's page, then Settings
    assert ws.screen == "settings" and not sl.rows.over()
    ws.input_policy.back()
    assert ws.screen != "settings"


def test_mic_backspace_cancels_the_wifi_password_prompt(tmp_path):
    class _Wifi:
        def status(self):
            return (False, None, None)

        def scan(self):
            return [("Cafe", 60, True)]

        def known(self):
            return []
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.wifi = _Wifi()
    ws.open_settings()
    sl = ws.settings_layer
    sl.open_page("wifi")
    sl._wifi_ask("Cafe")
    for _ in range(3):
        drv.frame(_DT)
    _type(drv, "abc")
    assert sl.typing()
    ui_draw.input_kind("tdeck")
    mic_backspace(ws)
    assert sl.wifi_pick is None and not ws.sysmenu.open


def test_the_home_search_is_a_field_mic_backspace_cancels(tmp_path):
    ws = build_ws(tmp_path)
    make_drv(ws).frame(_DT)
    ws.home.open_search()
    ws.home.set_search_query("sta")
    ui_draw.input_kind("tdeck")
    mic_backspace(ws)
    assert not ws.search_typing and ws.search_query == "" and not ws.sysmenu.open


def test_a_fields_hints_read_done_and_cancel_with_each_inputs_keys():
    from runtime import settings_layer
    from runtime import chrome
    th = chrome.theme_colors("night")
    assert settings_layer._HINT_TYPE == ("confirm", "Done", "cancel", "Cancel")
    for kind, keys in (("tdeck", "Mic backspace"), ("keys", "Esc"), ("pad", "B")):
        assert _strip(th, ("cancel", "Cancel"), kind) == _strip(th, (keys, "Cancel"), kind)
    assert _strip(th, ("confirm", "Done", "cancel", "Cancel"), "tdeck")[0] \
        == _strip(th, ("enter", "Done", "Mic backspace", "Cancel"), "tdeck")[0]
