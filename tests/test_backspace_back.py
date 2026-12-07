"""The T-Deck's Backspace is back wherever no text is typed (owner,
2026-12-07: the one keyboard without Esc): `InputPolicy.back`, the
chevron's, Esc's and B's step. Inside text it deletes, and the T-Deck goes
back there by Mic+Backspace. A desk keyboard's Backspace is the page's, its
back Esc. A game holding the keys reads it as any other key. The T-Deck's
hints draw the back key as the one that does it there."""

import pytest

from runtime import ui_draw
from ws_helpers import build_ws, hold_ticks, make_drv, open_cart
from test_field_cancel import _name_field, _type
from test_tdeck_input import _frame, _keyboard
from ui_checks import action_keys

_DT = 1 / 30
_NOW = [100000]
MIC, BSP = 0x40, 0x08            # the T-Deck's matrix: d0 bit 6 Mic, d4 bit 3 Backspace


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    hold_ticks(monkeypatch, _NOW)
    yield
    ui_draw.input_kind("keys")
    ui_draw.hint_text(False)


def _frames(drv, n=3):
    for _ in range(n):
        _NOW[0] += 33
        drv.ws.mark_dirty()
        drv.frame(_DT)


def test_the_tdecks_backspace_outside_text_leaves_a_surface(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.open_settings()
    _frames(drv)
    assert ws.screen == "settings"
    ui_draw.input_kind("tdeck")
    key = _tdeck(ws)
    key(d4=BSP)
    key()
    _frames(drv)
    assert ws.screen != "settings"


def test_a_desk_keyboards_backspace_is_the_pages(tmp_path, monkeypatch):
    """A desk keyboard has Esc: its Backspace never leaves a page."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.open_settings()
    _frames(drv)
    backs = []
    monkeypatch.setattr(ws.input_policy, "back", lambda *a: backs.append(a))
    drv.type_char(0x08)
    _frames(drv)
    assert backs == [] and ws.screen == "settings"


def test_a_held_backspace_is_back_once(tmp_path, monkeypatch):
    """The T-Deck's Backspace held past its repeat delay is one back: a
    repeat is never taken as back (owner, 2026-12-07)."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.open_settings()
    _frames(drv)
    backs = []
    monkeypatch.setattr(ws.input_policy, "back", lambda *a: backs.append(a))
    ui_draw.input_kind("tdeck")
    key = _tdeck(ws)
    key()
    for _ in range(45):                       # 1.5 s held
        key(d4=BSP)
    key()
    assert len(backs) == 1


def test_backspace_inside_text_deletes(tmp_path):
    ws, drv, sl = _name_field(tmp_path)
    assert ui_draw.hint_text(), "the hints know the keys type text"
    _type(drv, "xy\b")
    assert sl.typing() and ws.screen == "settings"
    drv.type_char(13)
    _frames(drv, 2)
    assert ws.system.get("name") == "Adax"
    assert not ui_draw.hint_text()


def test_a_game_holding_the_keys_reads_backspace(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    open_cart(ws, "Star Catcher")
    _frames(drv)
    run = ws.run
    drv.type_char(0x08)
    _frames(drv)
    assert ws.run is run and not ws.pause.open


def _tdeck(ws):
    """The T-Deck's keyboard on the raw matrix, a frame at a time through
    the console's router (test_system_key's `_tdeck_frame`, kept across
    frames so a held key stays held)."""
    table, kdrv, fake = _keyboard(raw=True, cart=False)

    def frame(d0=0, d4=0):
        table.text_mode = ws.input_policy.typing()
        fake.frames = bytes([d0, 0, 0, 0, d4])
        _frame(kdrv, table)
        was = ws.input
        ws.input = table
        try:
            ws.router.handle_input()
        finally:
            ws.input = was
        _NOW[0] += 33
    return frame


def test_the_tdecks_mic_and_backspace_is_back_inside_text(tmp_path):
    ws, drv, sl = _name_field(tmp_path)
    _type(drv, "xyz")
    ui_draw.input_kind("tdeck")
    key = _tdeck(ws)
    key()
    key(d4=BSP)                               # Backspace alone types in the field
    key()
    assert sl.typing()
    key(d0=MIC)
    key(d0=MIC, d4=BSP)                       # Mic held, Backspace: back
    key(d0=MIC)
    key()
    _frames(drv, 2)
    assert not sl.typing() and ws.system.get("name") == "Ada", "back ends the edit, text put back"
    assert ws.screen == "settings" and not ws.sysmenu.open, "the chord opens no menu"


def test_the_tdecks_hints_show_backspace_outside_text_and_mic_backspace_inside():
    assert action_keys("tdeck", "back") == "backspace"
    ui_draw.hint_text(True)
    assert action_keys("tdeck", "back") == "Mic backspace"
    assert action_keys("keys", "back") == "Esc", "a desk keyboard keeps Esc"
    assert action_keys("tdeck", "clear") == "backspace", "the sprite tab's clear"


def test_calc_takes_backspace_and_its_back_stays_esc(tmp_path):
    """Calc is the exception (owner, 2026-12-06): its page takes Backspace
    (an action's `chars="\\b"`, `Layer.takes_char`), so Backspace and Del
    drop the entry's last digit, on every keyboard; Esc and the T-Deck's
    Mic+Backspace are its back."""
    from runtime import calc_app
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.spine.open_app(ws.app("calc"))
    _frames(drv)
    for ch in "123\b":
        drv.type_char(ord(ch))
        _frames(drv, 2)
    assert calc_app.s.entry == "12" and ws.screen == "calc"
    assert ui_draw.hint_text(), "the T-Deck's back hint there is Mic+Backspace"
    drv.type_char(0x7F)
    _frames(drv, 2)
    assert calc_app.s.entry == "1"
    ui_draw.input_kind("tdeck")
    key = _tdeck(ws)
    key(d4=BSP)                               # the T-Deck's Backspace: a digit too
    key()
    _frames(drv, 2)
    assert calc_app.s.entry == "0" and ws.screen == "calc"
    key(d0=MIC)
    key(d0=MIC, d4=BSP)                       # Mic held, Backspace: back
    key(d0=MIC)
    key()
    _frames(drv, 2)
    assert ws.screen != "calc" and not ws.sysmenu.open
    assert not ui_draw.hint_text()
    ws.spine.open_app(ws.app("calc"))
    _frames(drv)
    drv.escape()
    _frames(drv)
    assert ws.screen != "calc"


def test_the_tdecks_backspace_clears_the_sprite_and_stays(tmp_path):
    """The sprite tab takes Backspace for its clear (`PaintLayer.takes_char`),
    the one key the T-Deck has for it; its back is Mic+Backspace there."""
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    ws.launcher.sel = 0
    ws.open()
    ws.text.open_paint()
    pe = ws.paint
    pe.color = 7
    pe.begin_stroke()
    pe.paint(0, 0)
    pe.end_stroke()
    _frames(drv)
    ox, oy = ws.sheet.tile_origin(pe.n)
    assert ws.sheet.pget(ox, oy) == 7
    ui_draw.input_kind("tdeck")
    key = _tdeck(ws)
    key(d4=BSP)
    key()
    _frames(drv, 2)
    assert ws.menu_view == "paint" and ws.sheet.pget(ox, oy) == 0
    assert action_keys("tdeck", "back") == "Mic backspace"
