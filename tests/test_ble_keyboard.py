"""The BLE HID keyboard central (native/moy_input/moy_hid.c), EXECUTED: the
report decode and keymap, the level state with its one-frame make edges, and
the scan / connect / pair / discover / subscribe machine, over a fake stack
through the host's binding (runtime/host/moy_input.py's HidMachine). A board runs
the same machine on NimBLE's host task (moy_ble_task.c); its wiring is pinned
at the end, and the radio itself on glass."""

import pytest
import re
from array import array
from pathlib import Path

from runtime import moy_input as mi
from tools import board_config

ROOT = Path(__file__).resolve().parents[1]
ADDR = (0, b"\x01\x02\x03\x04\x05\x06")
HID_ADV = bytes((3, 0x03, 0x12, 0x18))


class FakeStack:
    """NimBLE as the machine sees it: every request recorded, every one
    accepted, a clock the test moves."""

    def __init__(self):
        self.calls = []
        self.t = 1000
        self.saved = []

    def _rec(self, *call):
        self.calls.append(call)
        return 0

    def scan(self, picker):
        return self._rec("scan", picker)

    def scan_stop(self):
        return self._rec("scan_stop")

    def connect(self, addr):
        return self._rec("connect", addr)

    def disconnect(self, conn):
        return self._rec("disconnect", conn)

    def pair(self, conn):
        return self._rec("pair", conn)

    def disc_svcs(self, conn):
        return self._rec("services", conn)

    def disc_chrs(self, conn, start, end):
        return self._rec("chars", conn, start, end)

    def disc_dscs(self, conn, start, end):
        return self._rec("descriptors", conn, start, end)

    def write(self, conn, handle, data, response):
        return self._rec("write", conn, handle, data, response)

    def forget_bonds(self):
        return self._rec("forget")

    def forget_bond(self, addr):
        return self._rec("forget_bond", addr)

    def save(self, machine):
        self.saved.append((machine.enabled, [(a, n) for a, n, _link in machine.paired()]))

    def ms(self):
        return self.t


def _machine(cart=True, **kw):
    """A machine over a table where a game owns the keys (`cart`), so its
    letters are the cart's buttons too."""
    table = mi.InputTable()
    table.cart_keys = cart
    stack = FakeStack()
    m = mi.HidMachine(table, stack, **kw)
    return table, stack, m


def _pick(m, addr=ADDR):
    """Settings' flow: the radio up, the picker's scan hears `addr`, a kid
    picks it, and the scan's end starts its connection."""
    m.started(True)
    m.discover()
    m.scan_result(addr, -40, HID_ADV)
    assert m.pick(addr)
    m.on_scan_done()


def _ready(m, conn=3, handle=3):
    """Picked, then through connect, discovery and the one subscription to
    ready, with a Report-only keyboard whose input report is `handle`."""
    _pick(m)
    m.connected(conn, ADDR)
    m.on_svc(conn, 1, 12, mi.HID_SERVICE)
    m.on_svc_done(conn, 0)
    m.on_chr(conn, 2, handle, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr_done(conn, 0)
    m.on_dsc(conn, handle + 1, mi.HID_CCCD)
    m.on_dsc_done(conn, 0)
    m.on_write_done(conn, handle + 1, 0)
    m.on_enc_change(conn, True, True)
    assert m.state == "ready"


def _frame(m, table):
    m.frame()
    table.begin_frame()


# -- the pure parts --------------------------------------------------------------

def test_advertisement_recognises_hid_service_and_name():
    payload = bytes((2, 0x01, 0x06, 3, 0x03, 0x12, 0x18, 9, 0x09)) + b"Air Mini"
    assert mi.adv_has_hid(payload)
    assert mi.adv_name(payload) == "Air Mini"
    assert not mi.adv_has_hid(bytes((3, 0x03, 0x0F, 0x18)))
    assert mi.adv_has_hid(bytes((5, 0x16, 0x12, 0x18, 0, 0)))       # service data


def test_a_razer_orochi_v2s_pairing_advertisement_is_a_hid_device():
    """The Orochi V2's advertisement in Bluetooth pairing mode, as the
    Waveshare P4 heard it (2026-12-08, random static address, an empty scan
    response): Appearance mouse, flags, HIDS, Swift Pair, its name."""
    adv = bytes.fromhex("0319c2030201050303121806ff06000300800a094f726f636869205632")
    assert mi.adv_has_hid(adv)
    assert mi.adv_name(adv) == "Orochi V2"


def test_boot_report_and_ascii_mapping_cover_typing_shortcuts_and_symbols():
    assert mi.decode_report(b"\x02\x00\x04\x00\x00\x00\x00\x00") == (0x02, (0x04,))
    assert mi.decode_report(b"\x07\x02\x00\x04\x00\x00\x00\x00\x00") == (0x02, (0x04,))
    assert mi.decode_report(b"\x00\x01\x04\x00\x00\x00\x00\x00") is None
    assert mi.decode_report(b"\x00\x00\x01\x04\x04\x00\x00\x00") == (0, (0x04,))

    assert mi.usage_to_keycode(0x04) == ord("a")
    assert mi.usage_to_keycode(0x04, 0x02) == ord("A")
    assert mi.usage_to_keycode(0x04, 0, True) == ord("A")
    assert mi.usage_to_keycode(0x04, 0x02, True) == ord("a")
    assert mi.usage_to_keycode(0x1D, 0x01) == 0x1A              # Ctrl+Z
    assert mi.usage_to_keycode(0x1E, 0x02) == ord("!")
    assert mi.usage_to_keycode(0x2F, 0x02) == ord("{")
    assert mi.usage_to_keycode(0x28) == 0x0D
    assert mi.usage_to_keycode(0x2A) == 0x08


def test_the_arrow_host_scheme():
    """Arrows + Z/X, PICO-8's and every emulator's (owner call 2026-08-14);
    the T-Deck's L/K scheme is pinned in tests/test_tdeck_keymap.py. The
    letters are buttons only while a game owns the keys; Enter and Esc are
    the shell's confirm and back on every surface."""
    assert mi.hid_buttons_for_key(ord("z")) == ("a",)
    assert mi.hid_buttons_for_key(ord(" ")) == ("a",)
    assert mi.hid_buttons_for_key(ord("x")) == ("b",)
    assert mi.hid_buttons_for_key(ord("W")) == ("up",)
    assert mi.hid_buttons_for_key(0x0D) == ("run",)
    assert mi.hid_buttons_for_key(0x08) == ()        # Backspace is a plain key
    assert mi.hid_buttons_for_key(ord("l")) == ()
    for k in b"wasdzx ":
        assert mi.hid_buttons_for_key(k, cart=False) == (), chr(k)
    assert mi.hid_buttons_for_key(0x0D, cart=False) == ("run",)
    assert mi.hid_buttons_for_key(0x1B, cart=False) == ("stop",)


def test_outside_a_cart_the_letters_are_keys_and_nothing_else():
    """S in the sprite tab selects; it must not also shift the sprite down."""
    table, _stack, m = _machine(cart=False)
    _ready(m)
    m.notify(3, 3, b"\x00\x00\x16\x00\x00\x00\x00\x00")      # S make
    _frame(m, table)
    assert table.last_key == ord("s") and not table.held("down")
    m.notify(3, 3, bytes(8))
    _frame(m, table)
    m.notify(3, 3, b"\x00\x00\x28\x00\x00\x00\x00\x00")      # Enter
    _frame(m, table)
    assert table.pressed("run")


# -- the level state ---------------------------------------------------------------

def test_report_level_state_gives_real_hold_edges_and_text_mode_suppression():
    table, _stack, m = _machine()
    _ready(m)
    m.notify(3, 3, b"\x00\x00\x1a\x00\x00\x00\x00\x00")      # W make
    _frame(m, table)
    assert table.last_key == ord("w")
    assert table.held("up") and table.pressed("up")
    _frame(m, table)
    assert table.held("up") and not table.pressed("up")
    m.notify(3, 3, bytes(8))                                  # W break
    _frame(m, table)
    assert table.last_key == 0 and table.released("up")
    # Text mode types W and fires no game alias; the arrows stay directional.
    table.text_mode = True
    m.notify(3, 3, b"\x00\x00\x1a\x00\x00\x00\x00\x00")
    _frame(m, table)
    assert table.last_key == ord("w") and not table.held("up")
    m.notify(3, 3, b"\x00\x00\x50\x00\x00\x00\x00\x00")
    _frame(m, table)
    assert table.last_key == 0 and table.held("left")


def test_super_tapped_is_the_start_button_in_every_mode():
    """Either GUI key (Super, the Windows key) tapped is `start`, the
    console's system key (docs/history/look_2026-10.md step 25a), on its RELEASE, and
    types nothing."""
    table, _stack, m = _machine()
    _ready(m)
    for text in (False, True):
        table.text_mode = text
        for gui in (0x08, 0x80):
            m.notify(3, 3, bytes((gui, 0, 0, 0, 0, 0, 0, 0)))
            _frame(m, table)
            assert not table.held("start") and table.last_key == 0
            assert table.mods == mi.SUPER
            m.notify(3, 3, bytes(8))
            _frame(m, table)
            assert table.pressed("start")
            _frame(m, table)
            assert not table.held("start")


def test_a_super_tap_between_frames_is_still_a_tap():
    table, _stack, m = _machine()
    _ready(m)
    m.notify(3, 3, bytes((0x08, 0, 0, 0, 0, 0, 0, 0)))
    m.notify(3, 3, bytes(8))
    _frame(m, table)
    assert table.pressed("start")


def test_super_leads_a_chord_and_then_opens_nothing():
    """Super+key is a chord: the key event carries SUPER, types nothing,
    and Super's release is no tap."""
    table, _stack, m = _machine(cart=False)
    _ready(m)
    m.notify(3, 3, bytes((0x08, 0, 0, 0, 0, 0, 0, 0)))
    _frame(m, table)
    m.notify(3, 3, bytes((0x08, 0, 0x1B, 0, 0, 0, 0, 0)))  # Super+X
    _frame(m, table)
    assert table.key_event == mi.event(ord("x"), mi.SUPER) and table.last_key == 0
    m.notify(3, 3, bytes((0x08, 0, 0, 0, 0, 0, 0, 0)))
    _frame(m, table)
    m.notify(3, 3, bytes(8))
    _frame(m, table)
    assert not table.pressed("start") and not table.held("start")
    m.notify(3, 3, bytes((0x08, 0, 0, 0, 0, 0, 0, 0)))  # and the next tap is one
    _frame(m, table)
    m.notify(3, 3, bytes(8))
    _frame(m, table)
    assert table.pressed("start")


@pytest.mark.parametrize("report, event, typed", [
    (b"\x01\x00\x1d", mi.event(ord("z"), mi.CTRL), 0x1A),           # Ctrl+Z
    (b"\x03\x00\x1d", mi.event(ord("Z"), mi.CTRL | mi.SHIFT), 0x19),  # redo
    (b"\x01\x00\x1e", mi.event(ord("1"), mi.CTRL), 0),              # Ctrl+1
    (b"\x01\x00\x28", mi.event(0x0D, mi.CTRL), 0),                  # Ctrl+Enter
    (b"\x01\x00\x2b", mi.event(0x09, mi.CTRL), 0),                  # Ctrl+Tab
    (b"\x02\x00\x2b", mi.event(0x09, mi.SHIFT), 0x09),              # Shift+Tab
    (b"\x01\x00\x37", mi.event(ord("."), mi.CTRL), 0),              # Ctrl+.
    (b"\x04\x00\x1b", mi.event(ord("x"), mi.ALT), 0),               # Alt+X
    (b"\x40\x00\x1b", mi.event(ord("x"), mi.ALT), 0),               # AltGr side
    (b"\x00\x00\x3f", mi.KEY_F1 + 5, 0),                            # F6
    (b"\x02\x00\x3f", mi.event(mi.KEY_F1 + 5, mi.SHIFT), 0),        # Shift+F6
    (b"\x00\x00\x4c", 0x7F, 0x7F),                                  # Delete
])
def test_a_key_event_carries_its_modifiers(report, event, typed):
    table, _stack, m = _machine(cart=False)
    _ready(m)
    m.notify(3, 3, report + bytes(8 - len(report)))
    _frame(m, table)
    assert table.key_event == event and table.last_key == typed
    assert table.mods == event >> mi.MODS_AT


def test_an_arrow_with_ctrl_held_is_a_chords_key_event_not_the_d_pad():
    """As the host's and the page's: an arrow alone is the d-pad, one with
    Ctrl, Alt or Super held is its key event (the Code tab's word steps,
    the desk Editor's dividers)."""
    table, _stack, m = _machine(cart=False)
    _ready(m)
    m.notify(3, 3, b"\x01\x00\x50\x00\x00\x00\x00\x00")      # Ctrl+Left
    _frame(m, table)
    assert not table.pressed("left") and table.mods == mi.CTRL
    assert table.key_event == mi.event(mi.KEY_LEFT, mi.CTRL)
    m.notify(3, 3, b"\x02\x00\x50\x00\x00\x00\x00\x00")      # Shift+Left
    _frame(m, table)
    assert table.pressed("left") and table.key_event == 0


def test_make_and_break_between_frames_preserves_one_press_then_release():
    table, _stack, m = _machine()
    _ready(m)
    m.notify(3, 3, b"\x00\x00\x1a\x00\x00\x00\x00\x00")
    m.notify(3, 3, bytes(8))                    # the whole tap before a frame
    _frame(m, table)
    assert table.held("up") and table.pressed("up")
    _frame(m, table)
    assert not table.held("up") and table.released("up")


def test_an_idle_keyboard_writes_its_source_once_then_rests():
    """#220: with nothing held and nothing arriving, a frame writes nothing --
    and a key after any number of resting frames still lands, and so does its
    release."""
    table, _stack, m = _machine()
    _ready(m)
    for _ in range(5):
        _frame(m, table)
    assert not table.held("up")
    m.notify(3, 3, b"\x00\x00\x1a\x00\x00\x00\x00\x00")
    _frame(m, table)
    assert table.held("up") and table.pressed("up")
    m.notify(3, 3, bytes(8))
    _frame(m, table)
    assert not table.held("up") and table.last_key == 0


def test_caps_lock_toggles_on_its_make():
    table, _stack, m = _machine()
    _ready(m)
    m.notify(3, 3, b"\x00\x00\x39\x00\x00\x00\x00\x00")       # Caps make
    m.notify(3, 3, bytes(8))
    m.notify(3, 3, b"\x00\x00\x04\x00\x00\x00\x00\x00")       # a
    _frame(m, table)
    assert m.caps
    _frame(m, table)
    assert table.last_key == ord("A")


def test_a_report_on_another_handle_is_not_input():
    table, _stack, m = _machine()
    _ready(m)
    m.notify(3, 9, b"\x00\x00\x1a\x00\x00\x00\x00\x00")
    _frame(m, table)
    assert not table.held("up") and m.notify_count == 0


# -- the machine -------------------------------------------------------------------

def test_the_machine_scans_pairs_discovers_subscribes_and_feeds_input():
    table, stack, m = _machine()
    m.started(True)
    m.discover()
    assert m.state == "scanning" and ("scan", True) in stack.calls
    m.scan_result(ADDR, -40, HID_ADV)
    assert m.state == "scanning" and ("connect", ADDR) not in stack.calls
    assert m.pick(ADDR) and ("scan_stop",) in stack.calls
    m.on_scan_done()
    assert ("connect", ADDR) in stack.calls
    m.connected(3, ADDR)
    assert ("pair", 3) in stack.calls and ("services", 3) in stack.calls
    m.on_svc(3, 1, 12, mi.HID_SERVICE)
    m.on_svc_done(3, 0)
    assert ("chars", 3, 1, 12) in stack.calls
    m.on_chr(3, 2, 3, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr_done(3, 0)
    m.on_dsc(3, 4, mi.HID_CCCD)
    m.on_dsc_done(3, 0)
    assert ("write", 3, 4, b"\x01\x00", True) in stack.calls
    m.on_write_done(3, 4, 0)
    assert m.state == "ready" and m.protocol == "report"
    m.on_enc_change(3, True, True)
    # Left Shift + A -> upper-case A and the held `left` alias.
    m.notify(3, 3, b"\x02\x00\x04\x00\x00\x00\x00\x00")
    _frame(m, table)
    assert table.last_key == ord("A") and table.held("left") and table.pressed("left")
    m.notify(3, 3, bytes(8))
    _frame(m, table)
    assert table.last_key == 0 and table.released("left")
    m.tick()
    assert stack.saved[-1] == (True, [(ADDR, "BLE device")])


def test_boot_keyboard_is_selected_and_protocol_mode_is_written():
    _table, stack, m = _machine()
    _pick(m)
    m.connected(4, ADDR)
    m.on_svc(4, 1, 12, mi.HID_SERVICE)
    m.on_svc_done(4, 0)
    m.on_chr(4, 2, 3, 0x04, mi.HID_PROTOCOL)
    m.on_chr(4, 4, 5, mi.HID_NOTIFY, mi.HID_BOOT_KBD)
    m.on_chr(4, 7, 8, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr_done(4, 0)
    m.on_dsc(4, 6, mi.HID_CCCD)
    m.on_dsc(4, 9, mi.HID_CCCD)
    m.on_dsc_done(4, 0)
    assert m.protocol == "boot"
    assert ("write", 4, 3, b"\x00", False) in stack.calls
    assert ("write", 4, 6, b"\x01\x00", True) in stack.calls
    # The Report beside it is subscribed after the keyboard, for media keys.
    assert not any(c[:3] == ("write", 4, 9) for c in stack.calls)
    m.on_write_done(4, 6, 0)
    assert ("write", 4, 9, b"\x01\x00", True) in stack.calls


def test_security_gated_cccd_is_retried_after_encryption():
    _table, stack, m = _machine()
    _pick(m)
    m.connected(9, ADDR)
    m.on_svc(9, 1, 50, mi.HID_SERVICE)
    m.on_svc_done(9, 0)
    m.on_chr(9, 42, 43, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr_done(9, 0)
    m.on_dsc(9, 44, mi.HID_CCCD)
    m.on_dsc_done(9, 0)
    stack.calls.clear()
    m.on_write_done(9, 44, 5)                   # rejected before encryption
    assert m.state == "subscribe-retry"
    assert not any(c[:3] == ("write", 9, 44) for c in stack.calls)
    m.on_enc_change(9, True, True)
    assert ("write", 9, 44, b"\x01\x00", True) in stack.calls
    m.on_write_done(9, 44, 0)
    assert m.state == "ready"


def test_a_report_is_input_only_on_an_encrypted_link():
    """A device that takes the picked keyboard's address has no bond to
    encrypt the link with, so its reports must type nothing; a link whose
    encryption fails is dropped and says why."""
    table, stack, m = _machine()
    _pick(m)
    m.connected(3, ADDR)
    m.on_svc(3, 1, 12, mi.HID_SERVICE)
    m.on_svc_done(3, 0)
    m.on_chr(3, 2, 3, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr_done(3, 0)
    m.on_dsc(3, 4, mi.HID_CCCD)
    m.on_dsc_done(3, 0)
    m.on_write_done(3, 4, 0)
    assert m.state == "ready"
    m.notify(3, 3, b"\x00\x00\x1a\x00\x00\x00\x00\x00")      # W, in the clear
    _frame(m, table)
    assert table.last_key == 0 and not table.held("up") and m.notify_count == 0
    m.on_enc_change(3, False, False)
    assert ("disconnect", 3) in stack.calls and "pairing failed" in m.error
    m.on_disconnect(3)
    assert m.state != "ready"


def test_with_none_picked_a_heard_keyboard_is_not_connected():
    """The owner's rule (2026-11-09, #246): a Bluetooth keyboard is picked in
    Settings; the console never connects the first HID keyboard it hears.
    With none picked the radio comes up and waits, scanning for nothing."""
    _table, stack, m = _machine()
    m.started(True)
    assert m.state == "choose" and not any(c[0] == "scan" for c in stack.calls)
    stack.t += 60000
    m.tick()
    assert m.state == "choose" and not any(c[0] == "scan" for c in stack.calls)
    assert not m.scan()                         # the dev channel's `bt scan` too
    m.scan_result(ADDR, -30, HID_ADV)           # a keyboard advertising nearby
    m.discover()                                # the picker hears it ...
    m.scan_result(ADDR, -30, HID_ADV)
    m.on_scan_done()
    assert m.state == "choose" and [d[0] for d in m.devices()] == [ADDR]
    assert not any(c[0] == "connect" for c in stack.calls)   # ... and waits
    m.set_enabled(False)
    m.set_enabled(True)
    assert m.state == "choose" and not any(c[0] == "connect" for c in stack.calls)


def test_picker_lists_all_hid_devices_and_connects_only_the_picked_one():
    _table, stack, m = _machine()
    m.started(True)
    m.discover()
    assert m.state == "scanning" and ("scan", True) in stack.calls
    addr_b = (1, b"\x11\x12\x13\x14\x15\x16")
    m.scan_result(ADDR, -35, HID_ADV)
    m.scan_result(addr_b, -48, HID_ADV)
    m.on_scan_done()
    assert m.state == "choose"
    assert [d[0] for d in m.devices()] == [ADDR, addr_b]
    assert m.pick(addr_b)
    assert ("connect", addr_b) in stack.calls and ("connect", ADDR) not in stack.calls
    assert m.preferred == addr_b


def test_a_picked_keyboard_is_the_only_one_reconnected():
    _table, stack, m = _machine(paired=[((1, b"\x11\x12\x13\x14\x15\x16"), "Air")])
    m.started(True)
    assert ("scan", False) in stack.calls
    m.scan_result(ADDR, -30, HID_ADV)           # another keyboard, closer
    assert m.state == "scanning"
    m.scan_result((1, b"\x11\x12\x13\x14\x15\x16"), -60, HID_ADV)
    assert m.state == "found"


def test_a_picked_keyboard_reconnects_after_a_reboot():
    """What a pick saves (enabled, address, name) is what the next boot
    loads: the new machine scans for that address alone and connects it."""
    _table, stack, m = _machine()
    _ready(m, conn=7)
    m.tick()
    enabled, paired = stack.saved[-1]
    assert (enabled, [a for a, _n in paired]) == (True, [ADDR])
    _table, stack, m = _machine(enabled=enabled, paired=paired)
    m.started(True)
    assert m.state == "scanning" and ("scan", False) in stack.calls
    other = (1, b"\x11\x12\x13\x14\x15\x16")
    m.scan_result(other, -30, HID_ADV)
    m.scan_result(ADDR, -60, HID_ADV)
    m.on_scan_done()
    assert ("connect", ADDR) in stack.calls and ("connect", other) not in stack.calls
    assert m.name == paired[0][1]


def test_forgetting_the_keyboard_stops_its_reconnection():
    _table, stack, m = _machine()
    _ready(m, conn=7)
    m.forget()
    m.on_disconnect(7)
    m.tick()
    assert stack.saved[-1][1] == []             # the next boot has none paired
    stack.calls.clear()
    stack.t += 60000
    m.tick()
    m.scan_result(ADDR, -40, HID_ADV)
    assert m.state == "choose" and stack.calls == []
    _table, stack, m = _machine(paired=stack.saved[-1][1])
    m.started(True)
    m.scan_result(ADDR, -40, HID_ADV)
    assert m.state == "choose" and stack.calls == []


def test_disable_disconnects_without_forgetting_and_enable_rescans():
    table, stack, m = _machine()
    _ready(m, conn=7)
    m.set_enabled(False)
    m.notify(7, 3, b"\x00\x00\x50\x00\x00\x00\x00\x00")   # before the link's end
    _frame(m, table)
    assert not table.held("left")
    assert ("disconnect", 7) in stack.calls
    assert (m.enabled, m.state) == (False, "disabled")
    assert m.preferred == ADDR and ("forget",) not in stack.calls
    m.on_disconnect(7)
    m.set_enabled(True)
    assert m.enabled and m.state == "scanning"


def test_forget_drops_the_keyboard_and_every_bond():
    _table, stack, m = _machine()
    _ready(m, conn=7)
    m.forget()
    assert ("forget",) in stack.calls and ("disconnect", 7) in stack.calls
    assert m.preferred is None and m.devices() == [] and m.state == "choose"


def test_timeouts_retry_and_a_stalled_discovery_disconnects():
    _table, stack, m = _machine(paired=[(ADDR, "Keys")])
    m.started(True)
    m.on_scan_done()                            # nothing found
    assert m.state == "idle"
    stack.t += 5000
    m.tick()
    assert m.state == "scanning"
    m.scan_result(ADDR, -40, HID_ADV)
    m.on_scan_done()
    m.connected(3, ADDR)
    stack.t += 15001
    m.tick()
    assert ("disconnect", 3) in stack.calls


def test_the_player_slot_is_held_only_while_connected():
    table, _stack, m = _machine(paired=[(ADDR, "Keys")])
    m.set_player(1)
    m.started(True)
    m.frame()
    assert m.src.player == 0
    m.scan_result(ADDR, -40, HID_ADV)
    m.on_scan_done()
    m.connected(3, ADDR)
    m.on_svc(3, 1, 12, mi.HID_SERVICE)
    m.on_svc_done(3, 0)
    m.on_chr(3, 2, 3, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr_done(3, 0)
    m.on_dsc(3, 4, mi.HID_CCCD)
    m.on_dsc_done(3, 0)
    m.on_write_done(3, 4, 0)
    m.frame()
    assert m.src.player == 1
    m.on_disconnect(3)
    m.frame()
    assert m.src.player == 0


def test_a_boot_mouse_is_subscribed_beside_the_keyboard_and_its_motion_taken():
    """#26 (owner 2026-10-07): a boot mouse is the second report shape over the
    same central -- buttons and deltas, taken by the frame for the pointer."""
    table, stack, m = _machine()
    _pick(m)
    m.connected(5, ADDR)
    m.on_svc(5, 1, 20, mi.HID_SERVICE)
    m.on_svc_done(5, 0)
    m.on_chr(5, 2, 3, 0x04, mi.HID_PROTOCOL)
    m.on_chr(5, 4, 5, mi.HID_NOTIFY, mi.HID_BOOT_KBD)
    m.on_chr(5, 7, 8, mi.HID_NOTIFY, mi.HID_BOOT_MOUSE)
    m.on_chr_done(5, 0)
    m.on_dsc(5, 6, mi.HID_CCCD)
    m.on_dsc(5, 9, mi.HID_CCCD)
    m.on_dsc_done(5, 0)
    assert ("write", 5, 3, b"\x00", False) in stack.calls
    m.on_write_done(5, 6, 0)
    m.on_write_done(5, 9, 0)
    m.on_enc_change(5, True, True)
    assert m.state == "ready"
    p = mi.Pointer(320, 240)
    p.place(100, 100)
    m.notify(5, 8, bytes((1, 5, 0xFE)))           # left down, +5, -2
    m.notify(5, 8, bytes((1, 3, 0x01)))
    assert m.apply_mouse(p)
    _frame(m, table)
    assert (p.x, p.y) == (108, 99) and p.hovers
    assert table.pointer_buttons == mi.PB_PRIMARY == table.pointer_pressed
    assert m.apply_mouse(p)                       # taken once: the button stays held
    _frame(m, table)
    assert (p.x, p.y) == (108, 99) and table.pointer_buttons == mi.PB_PRIMARY
    assert not table.pointer_pressed
    m.notify(5, 5, b"\x00\x00\x04\x00\x00\x00\x00\x00")
    _frame(m, table)
    assert table.last_key == ord("a")             # the keyboard beside it


def _boot_mouse(table, m):
    """A mouse alone, its Boot Mouse Input (value 8) subscribed, ready."""
    _pick(m)
    m.connected(5, ADDR)
    m.on_svc(5, 1, 20, mi.HID_SERVICE)
    m.on_svc_done(5, 0)
    m.on_chr(5, 2, 3, 0x04, mi.HID_PROTOCOL)
    m.on_chr(5, 7, 8, mi.HID_NOTIFY, mi.HID_BOOT_MOUSE)
    m.on_chr_done(5, 0)
    m.on_dsc(5, 9, mi.HID_CCCD)
    m.on_dsc_done(5, 0)
    m.on_write_done(5, 9, 0)
    m.on_enc_change(5, True, True)
    assert m.state == "ready" and m.protocol == "boot"


# The Razer Orochi V2's Report Map (Report Map value 51), as the Waveshare P4
# read it (2026-12-08). Report ID 1 is the mouse: six buttons, two constant
# bits, two vendor bytes (an 8-bit copy of the motion, clamped at +-127), the
# wheel, then X and Y as signed 16-bit. IDs 2-6 are consumer, system control,
# two vendor and a keyboard report.
OROCHI_MAP = bytes.fromhex(
    "05010902a10185010901a100050919012906150025017501950681020600ff75"
    "01950281030940750895021581257f8102050109381581257f75089501810609"
    "30093116008026ff7f751095028106c0c0050c0901a101850219002a3c021500"
    "263c02950175108100950575088101c005010980a10185031981298315002501"
    "75019503810295058101750795088101c005010900a10185040903150026ff00"
    "350046ff00750895088100c005010900a10185050903150026ff00350046ff00"
    "750895088100c005010906a1018506050719e029e71500250175019508810205"
    "0719002aff00150026ff00750895068100c0")


def _orochi(m, attrs_out=None):
    """The Orochi V2's HID service (#26): Protocol Mode 25, six Reports at
    27..47 (CCCD +1, Report Reference +2), the Report Map 51, the Boot Mouse
    Input 53 (CCCD 54), HID Information 56, HID Control Point 58. Find
    Information names every attribute in it, declarations and values too."""
    _pick(m)
    m.connected(5, ADDR)
    m.on_svc(5, 23, 58, mi.HID_SERVICE)
    m.on_svc_done(5, 0)
    decl, ref = 0x2803, 0x2908
    m.on_chr(5, 24, 25, 0x06, mi.HID_PROTOCOL)
    attrs = [(24, decl), (25, mi.HID_PROTOCOL)]
    for h in range(26, 50, 4):
        m.on_chr(5, h, h + 1, 0x1A, mi.HID_REPORT)
        attrs += [(h, decl), (h + 1, mi.HID_REPORT), (h + 2, mi.HID_CCCD), (h + 3, ref)]
    m.on_chr(5, 50, 51, 0x02, 0x2A4B)
    m.on_chr(5, 52, 53, 0x1A, mi.HID_BOOT_MOUSE)
    m.on_chr(5, 55, 56, 0x02, 0x2A4A)
    m.on_chr(5, 57, 58, 0x04, 0x2A4C)
    attrs += [(50, decl), (51, 0x2A4B), (52, decl), (53, mi.HID_BOOT_MOUSE), (54, mi.HID_CCCD),
              (55, decl), (56, 0x2A4A), (57, decl), (58, 0x2A4C)]
    m.on_chr_done(5, 0)
    for handle, uuid in attrs[2:]:
        m.on_dsc(5, handle, uuid)
    m.on_dsc_done(5, 0)
    return attrs


def _cccd_writes(stack):
    return [c[2] for c in stack.calls if c[0] == "write" and c[3] == b"\x01\x00"]


def test_a_mouse_alone_with_a_map_is_read_in_report_protocol_through_it():
    """#26: the Orochi V2 notifies its Reports alone, never its Boot Mouse
    Input, Protocol Mode written or not (a capture on the Waveshare P4,
    2026-12-10). A mouse alone with a map stays in Report protocol, its
    Reports subscribed, and its motion, buttons and wheel come through the
    map -- X and Y the map's 16-bit fields, not the clamped vendor bytes."""
    table, stack, m = _machine(cart=False)
    stack.read = lambda conn, handle: stack._rec("read", conn, handle)
    _orochi(m)
    assert m.protocol == "report" and m.error is None
    assert not [c for c in stack.calls if c[0] == "write" and c[2] == 25]   # no Protocol Mode
    assert _cccd_writes(stack) == [28]
    for cccd in (28, 32, 36, 40, 44, 48):
        m.on_write_done(5, cccd, 0)
    assert _cccd_writes(stack) == [28, 32, 36, 40, 44, 48]                 # not the boot 54
    m.on_enc_change(5, True, True)
    assert m.state == "ready"
    p = mi.Pointer(320, 240)
    p.place(160, 120)
    m.notify(5, 27, bytes.fromhex("00ba0800baff0800"))
    assert not m.apply_mouse(p)                   # before its map, a report is nothing
    m.read_done(5, 51, OROCHI_MAP)
    for ref, rid in zip(range(29, 50, 4), range(1, 7)):
        m.read_done(5, ref, bytes((rid, 1)))      # each Report's ID, input
    m.notify(5, 27, bytes.fromhex("00ba0800baff0800"))      # X -70, Y +8
    assert m.apply_mouse(p)
    table.begin_frame()
    assert (p.x, p.y) == (90, 128) and table.pointer_buttons == 0
    m.notify(5, 27, bytes.fromhex("017fe000a600e0ff"))      # left down, X +166, Y -32
    assert m.apply_mouse(p)
    table.begin_frame()
    assert (p.x, p.y) == (256, 96) and table.pointer_buttons == mi.PB_PRIMARY
    m.notify(5, 27, bytes.fromhex("0200000100000000"))      # right down, the wheel up
    assert m.apply_mouse(p)
    table.begin_frame()
    assert table.pointer_buttons == mi.PB_SECONDARY and (p.x, p.y) == (256, 96)


def test_a_mouse_alone_whose_map_is_unreadable_is_read_through_its_boot_input():
    """Find Information over the HID service names every attribute in it, so
    the Orochi's Boot Mouse CCCD sits past the descriptor table's size: only
    CCCDs and Report References are kept, and it is still found. A mouse
    alone whose map is never read falls back to Boot protocol: Protocol Mode
    = 0, and its Boot Mouse Input subscribed and read."""
    table, stack, m = _machine(cart=False)
    stack.read = lambda conn, handle: stack._rec("read", conn, handle)
    attrs = _orochi(m)
    assert len(attrs) > 24 and attrs.index((54, mi.HID_CCCD)) >= 24
    for cccd in (28, 32, 36, 40, 44, 48):
        m.on_write_done(5, cccd, 0)
    m.on_enc_change(5, True, True)
    m.read_done(5, 51, b"", status=5)
    m.read_done(5, 51, b"", status=5)             # tried again, and given up on
    assert m.protocol == "boot"
    assert ("write", 5, 25, b"\x00", False) in stack.calls
    assert _cccd_writes(stack)[-1] == 54
    m.on_write_done(5, 54, 0)
    assert m.state == "ready"
    p = mi.Pointer(320, 240)
    p.place(10, 10)
    m.notify(5, 27, bytes.fromhex("0000000000000000"))     # its Reports are no input now
    m.notify(5, 53, bytes((0x01, 3, 2, 0)))
    assert m.apply_mouse(p)
    table.begin_frame()
    assert (p.x, p.y) == (13, 12) and table.pointer_buttons == mi.PB_PRIMARY


def _mouse_frame(m, table, p, *reports):
    for r in reports:
        m.notify(5, 8, bytes(r))
    assert m.apply_mouse(p)
    table.begin_frame()


def test_a_ble_mouses_right_and_middle_buttons_and_wheel_are_the_pointers():
    """#242 over #26: the boot report's buttons 2 and 3 are the pointer's
    SECONDARY and MIDDLE (the right click InputPolicy.context routes) and its
    fourth byte the wheel, a notch away from the user one up, on the same
    pointer frame the simulator and the browser page drive."""
    table, _stack, m = _machine(cart=False)
    _boot_mouse(table, m)
    p = mi.Pointer(320, 240)
    _mouse_frame(m, table, p, (0x02, 0, 0, 0))
    assert table.pointer_buttons == mi.PB_SECONDARY == table.pointer_pressed
    _mouse_frame(m, table, p, (0x00, 0, 0, 0))
    assert table.pointer_buttons == 0
    _mouse_frame(m, table, p, (0x04, 0, 0, 0))
    assert table.pointer_buttons == mi.PB_MIDDLE == table.pointer_pressed
    _mouse_frame(m, table, p, (0x04, 0, 0, 0x01), (0x04, 0, 0, 0x01))
    assert (table.wheel_x, table.wheel_y) == (0, -2)
    assert table.pointer_buttons == mi.PB_MIDDLE and not table.pointer_pressed
    _mouse_frame(m, table, p, (0x00, 0, 0, 0xFF))
    assert (table.wheel_y, table.pointer_buttons) == (1, 0)
    _mouse_frame(m, table, p)
    assert table.wheel_y == 0                     # notches are the frame's alone
    _mouse_frame(m, table, p, (0x07 | 0x18, 0, 0, 0))   # back and forward read as nothing
    assert table.pointer_buttons == mi.PB_PRIMARY | mi.PB_SECONDARY | mi.PB_MIDDLE


def test_a_boot_mouse_with_no_wheel_byte_still_points_and_clicks():
    """The boot report is three bytes at least; a mouse that sends no fourth
    has no wheel, never a stale one."""
    table, _stack, m = _machine(cart=False)
    _boot_mouse(table, m)
    p = mi.Pointer(320, 240)
    p.place(10, 10)
    _mouse_frame(m, table, p, (0x02, 4, 0xFD))
    assert (p.x, p.y, table.wheel_y) == (14, 7, 0)
    assert table.pointer_buttons == mi.PB_SECONDARY


def test_a_ble_mouse_gone_lets_its_buttons_go():
    table, _stack, m = _machine(cart=False)
    _boot_mouse(table, m)
    p = mi.Pointer(320, 240)
    _mouse_frame(m, table, p, (0x02, 0, 0, 0))
    assert table.pointer_buttons == mi.PB_SECONDARY
    m.on_disconnect(5)
    assert not m.apply_mouse(p)
    table.begin_frame()
    assert table.pointer_buttons == 0


def _media(table, r):
    """The MEDIA records reader `r` has waiting, as (usage, down)."""
    into = array("i", bytes(4 * mi.EV_FIELDS * 16))
    n = table.events(into, r)
    out = []
    for i in range(n):
        f = into[i * mi.EV_FIELDS:(i + 1) * mi.EV_FIELDS]
        assert f[mi.EV_KIND] == mi.EV_MEDIA
        out.append((f[mi.EV_A], f[mi.EV_B]))
    return out


def test_a_consumer_report_is_a_media_record_down_and_up_and_no_key():
    """A media key is a two-byte Consumer Control report on a Report
    characteristic: its usage going down and up is a MEDIA record each on
    the source's ring, and no key, button or typed byte, a game owning the
    keys or not."""
    table, _stack, m = _machine()
    _ready(m)
    r = table.reader(1 << mi.EV_MEDIA)
    m.notify(3, 3, b"\xcd\x00")                         # Play/Pause down
    _frame(m, table)
    assert table.last_key == 0 and not table.any_pressed()
    m.notify(3, 3, b"\x00\x00")
    m.notify(3, 3, b"\xe9\x00")                         # Volume Increment
    m.notify(3, 3, b"\xe9\x00")                         # held: no change
    m.notify(3, 3, b"\xea\x00")                         # straight to Decrement
    _frame(m, table)
    assert _media(table, r) == [(0xCD, 1), (0xCD, 0), (0xE9, 1), (0xE9, 0), (0xEA, 1)]
    m.notify(3, 3, b"\x00\x00\x04\x00\x00\x00\x00\x00")   # the keyboard's report still types
    _frame(m, table)
    assert table.last_key == ord("a") and _media(table, r) == []


def test_beside_a_boot_keyboard_its_reports_are_read_for_media_keys_alone():
    """A boot keyboard's Report characteristics are subscribed after it, read
    for consumer reports alone (a keyboard report there types nothing twice),
    and one that refuses its subscription leaves the keyboard connected."""
    table, stack, m = _machine()
    _pick(m)
    m.connected(4, ADDR)
    m.on_svc(4, 1, 20, mi.HID_SERVICE)
    m.on_svc_done(4, 0)
    m.on_chr(4, 2, 3, 0x04, mi.HID_PROTOCOL)
    m.on_chr(4, 4, 5, mi.HID_NOTIFY, mi.HID_BOOT_KBD)
    m.on_chr(4, 7, 8, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr(4, 10, 11, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr_done(4, 0)
    for cccd in (6, 9, 12):
        m.on_dsc(4, cccd, mi.HID_CCCD)
    m.on_dsc_done(4, 0)
    m.on_write_done(4, 6, 0)
    m.on_write_done(4, 9, 5)                    # refused: skipped, the link kept
    assert ("write", 4, 12, b"\x01\x00", True) in stack.calls
    m.on_write_done(4, 12, 0)
    m.on_enc_change(4, True, True)
    assert m.state == "ready" and m.protocol == "boot"
    r = table.reader(1 << mi.EV_MEDIA)
    m.notify(4, 11, b"\x00\x00\x04\x00\x00\x00\x00\x00")  # a keyboard report: not here
    _frame(m, table)
    assert table.last_key == 0
    m.notify(4, 11, b"\xb5\x00")                        # Scan Next
    m.notify(4, 5, b"\x00\x00\x05\x00\x00\x00\x00\x00")   # the boot keyboard types
    _frame(m, table)
    assert table.last_key == ord("b") and _media(table, r) == [(0xB5, 1)]


def test_a_keyboard_with_no_mouse_has_no_mouse_to_take():
    _table, _stack, m = _machine()
    _ready(m)
    assert not m.apply_mouse(mi.Pointer(320, 240))


# -- several peripherals at once (#26) -------------------------------------------------

PAD = (1, b"\x21\x22\x23\x24\x25\x26")
MOUSE = (0, b"\x31\x32\x33\x34\x35\x36")


def _up(m, conn, addr, handle=3):
    """`addr` connected on `conn` and brought to ready, encrypted, its one
    Report-only keyboard report on `handle` (the same handles on every
    peripheral, as two units of one model have)."""
    m.connected(conn, addr)
    m.on_svc(conn, 1, 12, mi.HID_SERVICE)
    m.on_svc_done(conn, 0)
    m.on_chr(conn, 2, handle, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr_done(conn, 0)
    m.on_dsc(conn, handle + 1, mi.HID_CCCD)
    m.on_dsc_done(conn, 0)
    m.on_write_done(conn, handle + 1, 0)
    m.on_enc_change(conn, True, True)


def _links(m):
    return {a: link for a, _n, link in m.paired()}


def test_every_paired_peripheral_reconnects_from_boot():
    """The saved list is what a boot loads: a background scan finds each in
    turn, the radio connects one and scans again for the rest."""
    _table, stack, m = _machine(paired=[(ADDR, "Keys"), (PAD, "Pad")])
    m.started(True)
    assert m.state == "scanning" and ("scan", False) in stack.calls
    m.scan_result(PAD, -50, HID_ADV)
    assert m.state == "found"
    m.on_scan_done()
    assert ("connect", PAD) in stack.calls
    stack.calls.clear()
    _up(m, 4, PAD)
    assert ("scan", False) in stack.calls        # the radio, free again, looks for the rest
    m.scan_result(ADDR, -40, HID_ADV)
    m.on_scan_done()
    assert ("connect", ADDR) in stack.calls
    _up(m, 5, ADDR)
    assert _links(m) == {ADDR: "ready", PAD: "ready"} and m.links_up == 2
    stack.calls.clear()
    stack.t += 60000
    m.tick()
    assert not any(c[0] == "scan" for c in stack.calls)   # nothing left to look for
    assert m.state == "ready"


def test_two_peripherals_type_into_one_source_without_undoing_each_other():
    """Two links report on the same handle: each report stream is its own
    slot, so one keyboard letting go leaves the other's key held, and a link
    gone lets go of its keys alone."""
    table, _stack, m = _machine(paired=[(ADDR, "Keys"), (PAD, "Pad")])
    m.started(True)
    m.scan_result(ADDR, -40, HID_ADV)
    m.on_scan_done()
    _up(m, 4, ADDR)
    m.scan_result(PAD, -40, HID_ADV)
    m.on_scan_done()
    _up(m, 5, PAD)
    m.notify(4, 3, b"\x00\x00\x50\x00\x00\x00\x00\x00")     # left arrow
    m.notify(5, 3, b"\x00\x00\x4f\x00\x00\x00\x00\x00")     # right arrow
    _frame(m, table)
    assert table.held("left") and table.held("right")
    m.notify(5, 3, bytes(8))
    _frame(m, table)
    assert table.held("left") and not table.held("right")
    m.notify(5, 3, b"\x00\x00\x4f\x00\x00\x00\x00\x00")
    _frame(m, table)
    m.on_disconnect(4)
    _frame(m, table)
    assert not table.held("left") and table.held("right")
    assert m.state == "ready" and _links(m)[ADDR] == "off"


def test_a_link_that_drops_is_looked_for_again_beside_the_others():
    _table, stack, m = _machine(paired=[(ADDR, "Keys"), (PAD, "Pad")])
    m.started(True)
    m.scan_result(ADDR, -40, HID_ADV)
    m.on_scan_done()
    _up(m, 4, ADDR)
    m.scan_result(PAD, -40, HID_ADV)
    m.on_scan_done()
    _up(m, 5, PAD)
    m.on_disconnect(5)
    assert m.state == "ready" and _links(m) == {ADDR: "ready", PAD: "off"}
    stack.calls.clear()
    stack.t += 5000
    m.tick()
    assert ("scan", False) in stack.calls
    m.scan_result(PAD, -40, HID_ADV)
    m.on_scan_done()
    assert ("connect", PAD) in stack.calls


def test_the_pickers_scan_leaves_the_links_up_and_a_pick_adds_one():
    _table, stack, m = _machine(paired=[(ADDR, "Keys")])
    m.started(True)
    m.scan_result(ADDR, -40, HID_ADV)
    m.on_scan_done()
    _up(m, 4, ADDR)
    stack.calls.clear()
    m.discover()
    assert ("scan", True) in stack.calls and m.state == "scanning"
    assert not any(c[0] == "disconnect" for c in stack.calls)
    m.scan_result(PAD, -40, HID_ADV)
    m.on_scan_done()
    assert m.state == "ready"                     # the keyboard's link stands
    assert [d[0] for d in m.devices()] == [ADDR, PAD]
    assert m.pick(PAD) and ("connect", PAD) in stack.calls
    _up(m, 5, PAD)
    assert _links(m) == {ADDR: "ready", PAD: "ready"}
    m.tick()
    assert [a for a, _n in stack.saved[-1][1]] == [ADDR, PAD]


def test_with_one_link_a_pick_takes_the_link_from_the_oldest():
    """The S3s' NimBLE holds one connection: two peripherals pair, one is
    connected at a time, and picking the other moves the link to it."""
    _table, stack, m = _machine(paired=[(ADDR, "Keys"), (PAD, "Pad")], links=1)
    assert m.budget == (1, 4)
    m.started(True)
    m.scan_result(ADDR, -40, HID_ADV)
    m.on_scan_done()
    _up(m, 4, ADDR)
    stack.calls.clear()
    stack.t += 60000
    m.tick()
    assert not any(c[0] == "scan" for c in stack.calls)   # no link free: no scan
    m.discover()
    m.scan_result(PAD, -40, HID_ADV)
    m.on_scan_done()
    assert m.pick(PAD) and ("disconnect", 4) in stack.calls
    assert ("connect", PAD) not in stack.calls    # the link's end starts it
    m.on_disconnect(4)
    assert ("connect", PAD) in stack.calls
    _up(m, 5, PAD)
    assert _links(m) == {ADDR: "off", PAD: "ready"}


def test_a_full_list_refuses_a_pick_and_forgetting_one_makes_room():
    _table, stack, m = _machine(paired=[(ADDR, "Keys"), (PAD, "Pad")], peers=2)
    m.started(True)
    m.discover()
    assert ("scan_stop",) in stack.calls          # the background scan gives way ...
    m.on_scan_done()
    assert ("scan", True) in stack.calls          # ... to the picker's
    m.scan_result(MOUSE, -40, HID_ADV)
    m.on_scan_done()
    assert not m.pick(MOUSE) and not any(c[:2] == ("connect", MOUSE) for c in stack.calls)
    assert m.forget_peer(PAD) and ("forget_bond", PAD) in stack.calls
    assert ("forget",) not in stack.calls         # every other bond stays
    assert m.pick(MOUSE)
    assert [a for a, _n, _l in m.paired()] == [ADDR, MOUSE]


def test_forgetting_one_drops_its_link_and_bond_and_leaves_the_rest():
    table, stack, m = _machine(paired=[(ADDR, "Keys"), (PAD, "Pad")])
    m.started(True)
    m.scan_result(ADDR, -40, HID_ADV)
    m.on_scan_done()
    _up(m, 4, ADDR)
    m.scan_result(PAD, -40, HID_ADV)
    m.on_scan_done()
    _up(m, 5, PAD)
    m.notify(4, 3, b"\x00\x00\x50\x00\x00\x00\x00\x00")
    _frame(m, table)
    assert m.forget_peer(PAD)
    assert ("disconnect", 5) in stack.calls and ("forget_bond", PAD) in stack.calls
    assert ("disconnect", 4) not in stack.calls
    m.on_disconnect(5)
    _frame(m, table)
    assert table.held("left") and _links(m) == {ADDR: "ready"}
    assert PAD not in [d[0] for d in m.devices()]
    m.tick()
    assert stack.saved[-1] == (True, [(ADDR, "Keys")])
    assert not m.forget_peer(PAD)


def test_a_forgotten_peripheral_that_connects_anyway_is_let_go():
    _table, stack, m = _machine(paired=[(ADDR, "Keys")])
    m.started(True)
    m.scan_result(ADDR, -40, HID_ADV)
    m.on_scan_done()
    m.forget_peer(ADDR)
    m.connected(4, ADDR)                          # the attempt was already out
    assert ("disconnect", 4) in stack.calls and m.links_up == 0


def test_the_budget_is_clamped_to_what_the_machine_can_name():
    _table, _stack, m = _machine(links=9, peers=0)
    assert m.budget == (4, 1)


# -- the boards' wiring --------------------------------------------------------------
class _BleService:
    """moy_input.ble() as the boot sees it: its saved settings, and start()."""

    def __init__(self, enabled, preferred):
        self.status = (enabled, "off", None, preferred, None)
        self.started = 0

    def settings_status(self):
        return self.status

    def start(self):
        self.started += 1


@pytest.mark.parametrize("enabled,preferred,starts", [
    (True, ADDR, 1), (True, None, 0), (False, ADDR, 0)])
def test_a_second_keyboards_radio_starts_at_boot_only_for_a_picked_keyboard(
        monkeypatch, enabled, preferred, starts):
    """The T-Deck's Bluetooth keyboard beside its own: a picked one
    reconnects from boot; with none picked the radio waits for Settings."""
    import sys
    import types
    monkeypatch.syspath_prepend(str(ROOT / "device"))
    monkeypatch.setitem(sys.modules, "console", types.SimpleNamespace(Pointer=None))
    monkeypatch.delitem(sys.modules, "wire_input", raising=False)
    import wire_input
    ws, ble, census = types.SimpleNamespace(), _BleService(enabled, preferred), []
    wire_input.start_keyboards(ws, None, ble, census.append)
    assert ws.ble_keyboard is ble and ble.started == starts
    assert census == ["ble keyboard"] * starts



def test_a_start_beside_a_game_moves_once_nobody_uses_it():
    """THE MOVE: a host that came up beside a game stops and starts again with
    the game gone and nothing linked, linking or being paired."""
    _table, _stack, m = _machine()
    assert not m.moves()                    # the host is not up
    m.started(True)
    assert m.state == "choose" and m.moves()
    assert not m.moves(beside=False)        # a start at the desk stays
    assert not m.moves(game=True)           # the game, or the next one right after it
    assert not m.moves(page=True)           # the pairing page open
    m.discover()
    assert m.state == "scanning" and not m.moves()          # the picker's scan
    m.scan_result(ADDR, -40, HID_ADV)
    assert m.pick(ADDR) and not m.moves()   # picked, its scan not over yet
    m.on_scan_done()
    assert m.state == "connecting" and not m.moves()
    m.on_connect_failed()
    assert m.moves()


def test_a_start_beside_a_game_stays_while_a_device_is_linked():
    _table, _stack, m = _machine()
    _pick(m)
    m.connected(3, ADDR)
    assert m.state == "discovering" and not m.moves()
    m.on_disconnect(3)
    assert m.moves()                        # its background scan is nobody's
    _table, _stack, m = _machine()
    _ready(m)
    assert not m.moves()
    m.on_disconnect(3)
    assert m.moves()


def test_settings_says_when_its_pairing_page_is_open(monkeypatch):
    import settings_layer
    svc = type("Svc", (), {"said": [], "start": lambda s: True,
                           "pairing_page": lambda s, on: s.said.append(on)})()
    layer = object.__new__(settings_layer.SettingsLayer)
    layer._bt = type("Bt", (), {"keyboard": lambda s: svc})()
    layer._bt_refresh = lambda: None
    monkeypatch.setattr(settings_layer.SettingsLayer, "pages",
                        type("Pages", (), {"open": lambda s, name: None})())
    layer._bt_open()
    layer._bt_leave()
    assert svc.said == [True, False]
    assert settings_layer._PAGES["bt"][2] is settings_layer.SettingsLayer._bt_leave


def test_every_console_takes_the_kernels_central_and_no_bluetooth_module():
    for board in ("lilygo_t_deck_plus_mainline", "guition_jc3248w535",
                  "esp32_p4_wifi6_touch_lcd_7b", "guition_jc8012p4a1c"):
        d = ROOT / "firmware" / board
        header = next((d / "boards").glob("*/mpconfigboard.h")).read_text()
        cmake = next((d / "boards").glob("*/mpconfigboard.cmake")).read_text()
        sdk = next((d / "boards").glob("*/sdkconfig.board")).read_text()
        assert re.search(r"#define MOY_INPUT_BLE\s+\(1\)", header), board
        assert "MICROPY_PY_BLUETOOTH=1" not in cmake, board
        if "p4" in board:
            assert "MICROPY_PY_BLUETOOTH=0" in cmake, board
            assert re.search(r"#define MOY_INPUT_BLE_HOSTED\s+\(1\)", header), board
        else:
            assert re.search(r"#define MICROPY_PY_BLUETOOTH\s+\(0\)", header), board
        assert "CONFIG_BT_NIMBLE_NVS_PERSIST=y" in sdk, board
        required = [s.assignment for s in board_config.sdkconfig_required(d)]
        assert "CONFIG_BT_NIMBLE_NVS_PERSIST=y" in required, board


def test_the_p4_silicon_tier_carries_no_python_ble_fast_path():
    assert not (ROOT / "native" / "p4" / "moy_ble_hid").exists()
    assert not (ROOT / "patches" / "p4_modbluetooth_ble_hid_fastpath.patch").exists()
    lib = (ROOT / "tools" / "esp32_build_lib.sh").read_text()
    assert "ble_hid_fastpath" not in lib
    for board in ("esp32_p4_wifi6_touch_lcd_7b", "guition_jc8012p4a1c"):
        assert "ble_hid_fastpath" not in (ROOT / "firmware" / board / "build.sh").read_text()


def test_the_frame_half_polls_before_the_merge():
    """The central runs no Python (tests/test_no_vm_calls_in_drivers.py holds
    its sources); its frame half takes the reports into the source before the
    merge, or the table answers a frame late."""
    stage = (ROOT / "native" / "moy_input" / "modmoy_input.c").read_text()
    body = stage[stage.index("void moy_input_loop_inputs("):]
    merge = body.index("moy_input_begin_frame(t, now);")
    assert body.index("moy_ble_frame(h);") < merge
    assert body.index("moy_hidin_frame(usb, t, src);") < merge     # the USB host's, likewise
