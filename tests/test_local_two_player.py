"""LOCAL two-player: a paired Bluetooth keyboard is player two (#65 Phase 1).

Two kids, two real keyboards, one screen, and no radio between consoles. The
whole mechanism is the #26 source model doing exactly what it was built for: a
source carries a player, two sources disagreeing IS multiplayer, so `players()`
reports 2 with no transport, no session and no netcode anywhere in this file.

It is capability-gated to a board with a SECOND keyboard -- the T-Deck's paired
Bluetooth one alongside the physical C3 it already has. On the touch-only boards
a BLE keyboard IS `ws.keyboard`, the only one there is, so handing it to player
two would leave player one with nothing to press.
"""

import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

from runtime import moy_input as _mi  # noqa: E402
from runtime import players as players_mod  # noqa: E402


class _Stack:
    """NimBLE reduced to accepting every request."""

    def __getattr__(self, name):
        return lambda *a: 0

    def ms(self):
        return 1000


class _FakeBle:
    """The kernel's BLE keyboard machine (native/moy_input/moy_hid.c), a
    keyboard picked, over a stack that accepts everything: `state` drives it to ready or away, and
    the two verbs the console calls are the machine's."""

    ADDR = (0, b"\x01\x02\x03\x04\x05\x06")

    def __init__(self, table, connected=True):
        self.m = _mi.HidMachine(table, _Stack(), paired=[(self.ADDR, "Keys")])
        self.src = self.m.src
        self.m.started(True)
        if connected:
            self.state = "ready"

    @property
    def state(self):
        return self.m.state

    @state.setter
    def state(self, value):
        m = self.m
        if value == "ready":
            m.scan_result(self.ADDR, -40, bytes((3, 0x03, 0x12, 0x18)))
            m.on_scan_done()
            m.connected(3, self.ADDR)
            m.on_svc(3, 1, 12, _mi.HID_SERVICE)
            m.on_svc_done(3, 0)
            m.on_chr(3, 2, 3, _mi.HID_NOTIFY, _mi.HID_REPORT)
            m.on_chr_done(3, 0)
            m.on_dsc(3, 4, _mi.HID_CCCD)
            m.on_dsc_done(3, 0)
            m.on_write_done(3, 4, 0)
        else:
            m.on_disconnect(3)

    def set_player(self, slot):
        self.m.set_player(slot)

    def poll(self):
        self.m.frame()


class _Prefs:
    """The slice of `SystemStore` the setting touches: the rows `ws.system`
    aliases, over a save hook that writes nowhere."""

    def __init__(self):
        from runtime.moy_spine import Settings
        self.rows = Settings(lambda text: True)


class _Ws:
    """The slice of the Workstation the setting touches."""

    two_player = False

    def __init__(self, keyboard=None, ble=None):
        self.keyboard = keyboard
        self.ble_keyboard = ble
        self.prefs = _Prefs()
        self.system = self.prefs.rows



def _ws(**kw):
    from runtime.console_settings import SettingsToggles
    w = _Ws(**kw)
    # The real service over the stand-in: the setter's tail (mirror, repaint
    # mark, persisted copy) is the one body every SETTINGS_TOGGLES verb shares
    # since #209 section 7, and the keyboard hand-over is this setter's own.
    w.frame_state = types.SimpleNamespace(dirty=False)
    w.toggles = SettingsToggles(w)
    return w


# -- the mechanism ----------------------------------------------------------

def test_a_connected_bluetooth_keyboard_becomes_player_two():
    inp = _mi.InputTable()
    kbd = inp.source("kbd")                 # the board's own keyboard
    ble = _FakeBle(inp)
    router = players_mod.PlayerRouter(inp)
    assert router.count() == 1, "both keyboards drive one player to begin with"

    ble.set_player(1)
    kbd.set_button("left", True)
    ble.src.set_button("right", True)
    inp.begin_frame()

    assert router.count() == 2, "a source with a player IS a player"
    assert router.held("left", 0) is True and router.held("right", 0) is False
    assert router.held("right", 1) is True and router.held("left", 1) is False
    # The OS view is still the union: either keyboard drives the shell.
    assert inp.held("left") is True and inp.held("right") is True


def test_an_unconnected_keyboard_does_not_hold_a_player_slot():
    """A cart must not field a second character nobody can move. The slot is an
    INTENT resolved against the live connection, not a latch."""
    inp = _mi.InputTable()
    inp.source("kbd")
    ble = _FakeBle(inp, connected=False)
    router = players_mod.PlayerRouter(inp)

    ble.set_player(1)
    inp.begin_frame()
    assert router.count() == 1, "not connected, not a player"

    ble.state = "ready"                     # it pairs
    ble.poll()                              # what a frame does
    inp.begin_frame()
    assert router.count() == 2

    ble.state = "idle"                      # ...and walks away again
    ble.poll()
    inp.begin_frame()
    assert router.count() == 1, "the slot is released, not stranded"


def test_the_slot_is_resolved_every_poll_without_thrashing_the_source():
    inp = _mi.InputTable()
    ble = _FakeBle(inp)
    ble.set_player(1)
    before = inp.multi()
    for _ in range(5):
        ble.poll()                          # idempotent: no rescan storm
    assert inp.multi() == before
    assert ble.src.player == 1


def test_turning_it_off_returns_the_console_to_one_player():
    inp = _mi.InputTable()
    inp.source("kbd")
    ble = _FakeBle(inp)
    router = players_mod.PlayerRouter(inp)
    ble.set_player(1)
    inp.begin_frame()
    assert router.count() == 2

    ble.set_player(0)
    inp.begin_frame()
    assert router.count() == 1
    assert inp.player_count() == 1


def test_the_real_driver_carries_the_verbs_the_console_calls():
    """A frame resolves the slot -- a keyboard that disconnects mid-game would
    otherwise keep a player nobody can move."""
    src = (ROOT / "native" / "moy_input" / "moy_hid.c").read_text(encoding="utf-8")
    body = src[src.index("void moy_hid_frame(moy_hid_t *h) {"):]
    assert "sync_player(h);" in body[:200]
    binding = (ROOT / "native" / "moy_input" / "modmoy_input.c").read_text(encoding="utf-8")
    assert "MP_QSTR_set_player" in binding and "moy_hid_frame(" in binding


# -- the capability gate ----------------------------------------------------

def test_only_a_board_with_a_second_keyboard_can_do_this():
    inp = _mi.InputTable()
    ble = _FakeBle(inp)

    # The T-Deck: a physical keyboard, and a BLE one beside it.
    tdeck = _ws(keyboard=object(), ble=ble)
    assert tdeck.toggles.second_keyboard() is ble

    # A touch-only board: the BLE keyboard IS the only keyboard.
    guition = _ws(keyboard=ble, ble=ble)
    assert guition.toggles.second_keyboard() is None, (
        "handing the only keyboard to player two leaves player one with nothing")

    # No BLE at all.
    assert _ws(keyboard=object(), ble=None).toggles.second_keyboard() is None


def test_same_screen_chooser_is_player_one_and_clears_after_run():
    """#350 §5: the source that chose SAME SCREEN is player 1 (slot 0) and the
    other connected button source is player 2 (slot 1), for that run only."""
    from runtime import play_sheet as ps
    inp = _mi.InputTable()
    kbd = inp.source("kbd")
    ble = _FakeBle(inp)
    router = players_mod.PlayerRouter(inp)
    ws = _ws(keyboard=types.SimpleNamespace(src=kbd), ble=ble)
    ws.input = inp

    # Built-in keyboard chose SAME SCREEN -> kbd is P0, BLE is P1.
    assert ps.apply_same_screen(ws, chooser="kbd") is True
    inp.begin_frame()
    assert router.count() == 2
    assert kbd.player == 0 and ble.src.player == 1

    # BLE keyboard chose SAME SCREEN -> BLE is P0, kbd is P1.
    assert ps.apply_same_screen(ws, chooser="ble") is True
    inp.begin_frame()
    assert router.count() == 2
    assert ble.src.player == 0 and kbd.player == 1

    # Clearing at run end returns both sources to player 0.
    ps.clear_same_screen(ws)
    inp.begin_frame()
    assert router.count() == 1
    assert ble.src.player == 0 and kbd.player == 0


def test_same_screen_refuses_when_second_keyboard_disconnected_or_absent():
    from runtime import play_sheet as ps
    inp = _mi.InputTable()
    ble = _FakeBle(inp, connected=False)
    ws = _ws(keyboard=object(), ble=ble)
    ws.input = inp
    live, why, pair = ps.same_screen_sources(ws)
    assert live is False and pair is None and why
    assert ps.apply_same_screen(ws) is False

    # Touch-only board: BLE IS the only keyboard.
    ble_on = _FakeBle(inp, connected=True)
    guition = _ws(keyboard=ble_on, ble=ble_on)
    guition.input = inp
    live, why, pair = ps.same_screen_sources(guition)
    assert live is False and pair is None and "two" in why.lower()


def test_settings_has_no_two_player_row(tmp_path):
    """Settings -> 2 PLAYERS is gone (#350 §7 decision 3): even with a second
    keyboard attached, Settings carries no 2 PLAYERS row."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.keyboard = object()
    ws.ble_keyboard = _FakeBle(_mi.InputTable())
    rows = ws.settings_layer._settings_rows()
    assert not any(r[0] == "two_player" for r in rows)
