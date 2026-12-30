"""Gamepads on both transports (#26, #83), EXECUTED: published and recorded
report maps (tests/fixtures/gamepads/, its README names each one's source)
through the one report-map parser (native/moy_input/moy_hidrep.c), their
reports decoded, the decoded pad made the console's buttons by THE PAD
(native/moy_input/moy_hid.h) -- the browser page's and the simulator's
mapping -- and both transports' paths into the kernel table: the USB host's
machine on the host's stand-in bus (native/moy_usb, each pad its own
source) and the BLE central's machine over a fake stack (moy_hid.c, the
report map read on the encrypted link). The pads coming and going join the
console's inputs (device/wire_input.PadWatch); a pad drives the desk and a
game's btn() through the real Workstation at the end."""

import ctypes
import itertools
import sys
import types
from pathlib import Path

import pytest

from runtime import moy_input as mi
from runtime import moy_usb as N
from runtime.host import usb_sim

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "gamepads"
HID = 1
HAS_KEYS, HAS_MOUSE, HAS_CONSUMER, HAS_PAD = 1, 2, 4, 8
HAT_NONE = 8
ANDROID, NINTENDO, SONY = 0, 1, 2


def _fix(name):
    return (FIX / name).read_bytes()


class _In(ctypes.Structure):
    _fields_ = [("has", ctypes.c_uint8), ("mods", ctypes.c_uint8),
                ("keys", ctypes.c_uint8 * 10), ("nkeys", ctypes.c_uint8),
                ("buttons", ctypes.c_uint8), ("dx", ctypes.c_int16), ("dy", ctypes.c_int16),
                ("wheel", ctypes.c_int16), ("pan", ctypes.c_int16), ("usage", ctypes.c_uint16),
                ("pad", ctypes.c_uint32), ("axis", ctypes.c_int8 * 4), ("hat", ctypes.c_uint8)]


def _lib():
    from runtime.host import host_native
    lib = ctypes.CDLL(host_native.build())
    lib.moy_hidrep_parse.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p]
    lib.moy_hidrep_decode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                      ctypes.POINTER(_In)]
    lib.moy_hidrep_decode.restype = ctypes.c_bool
    lib.moy_hidpad_held.argtypes = [ctypes.POINTER(_In), ctypes.c_uint8]
    lib.moy_hidpad_held.restype = ctypes.c_uint32
    lib.moy_hidpad_layout.argtypes = [ctypes.c_uint16, ctypes.c_uint16]
    lib.moy_hidpad_layout.restype = ctypes.c_uint8
    return lib


class Map:
    """A report map parsed, and its reports decoded."""

    def __init__(self, desc):
        self.lib = _lib()
        self.m = ctypes.create_string_buffer(4096)
        self.n = self.lib.moy_hidrep_parse(desc, len(desc), self.m)
        self.has = self.m.raw[40 * 20 + 2] if self.n >= 0 else 0

    def decode(self, report):
        o = _In()
        ok = self.lib.moy_hidrep_decode(self.m, bytes(report), len(report), ctypes.byref(o))
        return o if ok else None


def _names(bits):
    return {n for i, n in enumerate(mi.NAMES) if bits & (1 << i)}


def held(o, layout=ANDROID):
    """The console's names a decoded report holds, and its shoulders (the
    `l` and `r` buttons) apart."""
    names = _names(_lib().moy_hidpad_held(ctypes.byref(o), layout))
    return names - {"l", "r"}, {n.upper() for n in names & {"l", "r"}}


# -- the reports, built as each pad lays them out ---------------------------------------

def ds4(buttons=0, hat=8, x=0x80, y=0x80):
    """A DualShock 4's report 1 by cable: X Y Z Rz, the hat's nibble under
    buttons 1-4, buttons 5-14 after."""
    b = buttons
    return bytes((0x01, x, y, 0x80, 0x80, hat | (b & 0xF) << 4, b >> 4 & 0xFF, b >> 12 & 0x3,
                  0, 0)) + bytes(54)


def dualsense(buttons=0, hat=8):
    """A DualSense's report 1 by cable: X Y Z Rz Rx Ry, a counter, the hat
    under buttons 1-4."""
    b = buttons
    return bytes((0x01, 0x80, 0x80, 0x80, 0x80, 0, 0, 0, hat | (b & 0xF) << 4, b >> 4 & 0xFF,
                  b >> 12 & 0x7)) + bytes(53)


def xbox(buttons=0, hat=0, x=0x8000, y=0x8000, record=False):
    """The Xbox Wireless Controller's report 1 over BLE: four 16-bit axes,
    two 10-bit triggers, the hat 1..8 (0 centred), 15 buttons, Record."""
    return (bytes((0x01,)) + x.to_bytes(2, "little") + y.to_bytes(2, "little")
            + (0x8000).to_bytes(2, "little") * 2 + bytes(4)
            + bytes((hat, buttons & 0xFF, buttons >> 8 & 0x7F, 1 if record else 0)))


def luna(buttons=0, back=False):
    """The Luna's report 1 over BLE: the Xbox's layout with AC Back and AC
    Search after its buttons."""
    return (bytes((0x01,)) + (0x8000).to_bytes(2, "little") * 4 + bytes(4)
            + bytes((0, buttons & 0xFF, buttons >> 8 & 0x7F, 1 if back else 0)))


# -- the parser over the fixtures ---------------------------------------------------------

@pytest.mark.parametrize("name", ["dualsense_usb.bin", "dualshock4_usb.bin", "xbox_series_ble.bin",
                                  "stadia_ble.bin", "luna_ble.bin", "switch_pro_usb.bin",
                                  "8bitdo_micro_dinput_usb.bin"])
def test_every_fixture_reads_as_a_pad_and_nothing_else(name):
    """A pad's collection is read as a pad's alone: its buttons are no
    mouse's, its Record, Play/Pause or Search no media key."""
    m = Map(_fix(name))
    assert m.n > 0 and m.has == HAS_PAD, (name, m.n, m.has)


def test_a_dualshock4_decodes_its_sticks_hat_and_buttons():
    m = Map(_fix("dualshock4_usb.bin"))
    o = m.decode(ds4())
    assert o.has == HAS_PAD and o.pad == 0 and o.hat == HAT_NONE
    assert list(o.axis) == [0, 0, 0, 0]
    o = m.decode(ds4(buttons=1 << 1, hat=2, x=0, y=0xFF))     # Cross, right, stick down-left
    assert o.pad == 1 << 1 and o.hat == 2
    assert (o.axis[0], o.axis[1]) == (-127, 127)
    o = m.decode(ds4(buttons=1 << 12))                         # PS
    assert o.pad == 1 << 12


def test_a_dualsense_reads_its_fifteen_buttons_past_its_counter_byte():
    m = Map(_fix("dualsense_usb.bin"))
    o = m.decode(dualsense(buttons=1 << 14, hat=0))           # mute
    assert o.pad == 1 << 14 and o.hat == 0


def test_an_xbox_controllers_hat_starts_at_one_and_its_record_is_no_media_key():
    m = Map(_fix("xbox_series_ble.bin"))
    o = m.decode(xbox())
    assert o.has == HAS_PAD and o.hat == HAT_NONE and o.usage == 0
    o = m.decode(xbox(buttons=1, hat=1, record=True))
    assert o.pad == 1 and o.hat == 0 and o.usage == 0         # A, up
    o = m.decode(xbox(hat=8, x=0))
    assert o.hat == 7 and o.axis[0] == -127                    # up-left, stick left


def test_the_lunas_view_button_is_ac_back_and_reads_as_button_eleven():
    m = Map(_fix("luna_ble.bin"))
    o = m.decode(luna(back=True))
    assert o.pad == 1 << 10
    assert held(o) == ({"select"}, set())


def test_the_stadias_buttons_out_of_order_each_read_as_their_own_number():
    m = Map(_fix("stadia_ble.bin"))
    # its hat's nibble first, then buttons 18 17 20 19 13 12 11 15 14 8 7 5 4 2 1
    r = bytearray(10)
    r[0] = 0x03
    r[1] = 0x08                                                # hat centred
    r[3] = 0x40                                                # bit 22: button 1
    o = m.decode(bytes(r))
    assert o.pad == 1 and o.hat == HAT_NONE
    r[2] = 0x40                                                # bit 14: button 11
    assert m.decode(bytes(r)).pad == 1 | 1 << 10


def test_a_switch_pro_maps_as_a_joystick_though_it_sends_nothing_without_its_handshake():
    """Its report 0x30 comes only after the handshake its USB protocol asks
    for, which the console does not send: the map reads, the pad stays mute
    (docs/controllers.md)."""
    m = Map(_fix("switch_pro_usb.bin"))
    o = m.decode(bytes((0x30,)) + bytes(63))
    assert o.has == HAS_PAD and o.pad == 0


def micro(buttons=0, hat=0x0F):
    """The 8BitDo Micro's report 3 in D-input: the hat's nibble (0..7, none
    outside), X Y Z Rz, two triggers, 16 buttons, its battery byte."""
    return bytes((0x03, hat, 0x80, 0x80, 0x80, 0x80, 0, 0, buttons & 0xFF, buttons >> 8, 100))


def test_the_8bitdo_micro_recorded_off_the_guition_reads_its_d_pad_and_buttons():
    m = Map(_fix("8bitdo_micro_dinput_usb.bin"))
    o = m.decode(micro())
    assert o.has == HAS_PAD and o.pad == 0 and o.hat == HAT_NONE
    assert list(o.axis) == [0, 0, 0, 0]
    o = m.decode(micro(buttons=1 << 1 | 1 << 11, hat=6))      # B (bottom), Start, left
    assert held(o, NINTENDO) == ({"a", "start", "left"}, set())
    o = m.decode(micro(buttons=1 << 0 | 1 << 6))               # A (right), L
    assert held(o, NINTENDO) == ({"b"}, {"L"})


# -- THE PAD: one mapping, three layouts ---------------------------------------------------

def _pad(pad=0, hat=HAT_NONE, x=0, y=0):
    o = _In()
    o.has, o.pad, o.hat = HAS_PAD, pad, hat
    o.axis[0], o.axis[1] = x, y
    return o


@pytest.mark.parametrize("layout,button,name", [
    (ANDROID, 1, "a"), (ANDROID, 2, "b"), (ANDROID, 4, "x"), (ANDROID, 5, "y"),
    (ANDROID, 11, "select"), (ANDROID, 12, "start"), (ANDROID, 13, "home"),
    (NINTENDO, 1, "b"), (NINTENDO, 2, "a"), (NINTENDO, 4, "y"), (NINTENDO, 5, "x"),
    (NINTENDO, 11, "select"), (NINTENDO, 12, "start"), (NINTENDO, 13, "home"),
    (SONY, 1, "x"), (SONY, 2, "a"), (SONY, 3, "b"), (SONY, 4, "y"),
    (SONY, 9, "select"), (SONY, 10, "start"), (SONY, 13, "home"),
])
def test_each_layouts_face_buttons_go_by_place(layout, button, name):
    """The bottom face button is `a` and the right one `b`, whatever the pad
    prints on them, as the Gamepad API's standard mapping (page_tail.js's
    GP_BTN) and SDL's (simulate_desktop.PAD_BUTTONS) have them."""
    assert held(_pad(1 << (button - 1)), layout) == ({name}, set())


@pytest.mark.parametrize("layout,left,right", [(ANDROID, 7, 8), (NINTENDO, 7, 8), (SONY, 5, 6)])
def test_the_shoulders_are_no_button_but_the_tab_keys(layout, left, right):
    assert held(_pad(1 << (left - 1) | 1 << (right - 1)), layout) == (set(), {"L", "R"})


def test_triggers_and_stick_clicks_are_nothing():
    assert held(_pad(1 << 8 | 1 << 9 | 1 << 13 | 1 << 14)) == (set(), set())


@pytest.mark.parametrize("hat,names", [
    (0, {"up"}), (1, {"up", "right"}), (2, {"right"}), (3, {"right", "down"}), (4, {"down"}),
    (5, {"down", "left"}), (6, {"left"}), (7, {"left", "up"}), (HAT_NONE, set()),
])
def test_the_hat_is_the_d_pad_diagonals_too(hat, names):
    assert held(_pad(hat=hat))[0] == names


def test_the_left_stick_is_the_d_pad_past_half_its_travel():
    assert held(_pad(x=-63, y=63))[0] == set()
    assert held(_pad(x=-64, y=64))[0] == {"left", "down"}
    assert held(_pad(x=127, y=-127))[0] == {"right", "up"}


def test_the_layout_follows_the_maker():
    lib = _lib()
    assert lib.moy_hidpad_layout(0x054C, 0x0CE6) == SONY        # DualSense
    assert lib.moy_hidpad_layout(0x054C, 0x09CC) == SONY        # DualShock 4
    assert lib.moy_hidpad_layout(0x2DC8, 0x9020) == NINTENDO    # 8BitDo Micro, D-input
    assert lib.moy_hidpad_layout(0x045E, 0x0B13) == ANDROID     # Xbox
    assert lib.moy_hidpad_layout(0, 0) == ANDROID               # BLE: unnamed


# -- the USB host: each pad its own source ------------------------------------------------

@pytest.fixture
def con():
    usb_sim.install()
    table = mi.kernel()
    assert N.console(True) == 0
    table.cart_keys = False
    table.text_mode = False
    yield table
    N.console(False)
    usb_sim.remove()
    table.cart_keys = False


def _frame(table):
    N.hidin_frame()
    N.pad_frame()
    table.begin_frame()


def _plug_pad(addr, desc, vid=0x054C, pid=0x09CC, iface=0):
    usb_sim.plug(addr, HID, 0, vid, pid, "pad")
    return N.sim_hid(addr, iface, 0, desc)


def test_a_usb_pad_writes_its_own_source(con):
    table = con
    assert N.pads() == 0
    assert _plug_pad(5, _fix("dualshock4_usb.bin")) == HAS_PAD
    assert N.pads() == 1
    N.sim_hid_in(5, 0, ds4(buttons=1 << 1, hat=0))             # Cross and up
    _frame(table)
    assert table.source("usbpad").held_names() == {"a", "up"}
    assert table.pressed("a") and table.held("up")
    assert table.source("usbhid").held_names() == set()
    N.sim_hid_in(5, 0, ds4())
    _frame(table)
    assert table.source("usbpad").held_names() == set()
    assert N.stats()[10] == 2                                   # pad reports


def test_a_press_and_release_between_frames_still_presses(con):
    table = con
    _plug_pad(5, _fix("dualshock4_usb.bin"))
    N.sim_hid_in(5, 0, ds4(buttons=1 << 9))                     # Options
    N.sim_hid_in(5, 0, ds4())
    _frame(table)
    assert table.pressed("start")
    _frame(table)
    assert not table.held("start")


def test_two_pads_are_two_sources_and_an_unplugged_one_lets_go(con):
    table = con
    _plug_pad(5, _fix("dualshock4_usb.bin"))
    _plug_pad(6, _fix("xbox_series_ble.bin"), vid=0x045E, pid=0x0B13)
    assert N.pads() == 3
    N.sim_hid_in(5, 0, ds4(buttons=1 << 3))                     # Triangle: top
    N.sim_hid_in(6, 0, xbox(buttons=1 << 3))                    # X: left
    _frame(table)
    assert table.source("usbpad").held_names() == {"y"}
    assert table.source("usbpad2").held_names() == {"x"}
    usb_sim.unplug(5)
    _frame(table)
    assert N.pads() == 2 and table.source("usbpad").held_names() == set()
    assert table.held("x")
    _plug_pad(7, _fix("dualsense_usb.bin"), pid=0x0CE6)         # a replug takes slot 0 again
    assert N.pads() == 3


def test_the_shoulders_are_the_l_and_r_buttons_and_type_nothing(con):
    """THE PAD's shoulders are `l` and `r` (the router makes them the tab
    keys outside a game, `_tab_key`), in a game and a field alike: no key is
    typed for them."""
    table = con
    _plug_pad(5, _fix("dualshock4_usb.bin"))
    for cart, text in ((False, False), (True, False), (False, True)):
        table.cart_keys, table.text_mode = cart, text
        for bit, name in ((4, "l"), (5, "r")):
            N.sim_hid_in(5, 0, ds4(buttons=1 << bit))
            _frame(table)
            assert table.pressed(name) and table.typed == 0 and table.last_key == 0
            N.sim_hid_in(5, 0, ds4())
            _frame(table)
    table.cart_keys = table.text_mode = False


def test_in_a_game_start_held_with_a_shoulder_holds_both(con):
    # Start with L or R steps the screens (runtime/shell/screens.py), a game
    # playing or not
    table = con
    _plug_pad(5, _fix("dualshock4_usb.bin"))
    table.cart_keys = True
    N.sim_hid_in(5, 0, ds4(buttons=1 << 9))                     # Options: start
    _frame(table)
    N.sim_hid_in(5, 0, ds4(buttons=(1 << 9) | (1 << 5)))        # ... and R1
    _frame(table)
    assert table.held("start") and table.pressed("r")
    N.sim_hid_in(5, 0, ds4())
    _frame(table)
    table.cart_keys = False


def test_a_pad_beside_a_keyboard_on_one_receiver_drives_both(con):
    """An interface whose map is a keyboard's and a pad's (the Steam
    Controller's lizard mode is a keyboard and a mouse): the pad's report to
    the pad's source, the keys to "usbhid"."""
    table = con
    kbd = bytes((0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x85, 0x01, 0x05, 0x07, 0x19, 0xE0,
                 0x29, 0xE7, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
                 0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x25, 0x65, 0x19, 0x00, 0x29, 0x65,
                 0x81, 0x00, 0xC0))
    pad = bytearray(_fix("xbox_series_ble.bin"))
    pad[pad.index(b"\x85\x01")+1] = 0x02                        # its report is ID 2 here
    assert _plug_pad(8, kbd + bytes(pad), vid=0x045E) == HAS_KEYS | HAS_PAD
    N.sim_hid_in(8, 0, b"\x01\x00\x04\x00\x00\x00\x00\x00")
    N.sim_hid_in(8, 0, b"\x02" + xbox(buttons=2)[1:])
    _frame(table)
    assert table.last_key == ord("a")
    assert table.source("usbpad").held_names() == {"b"}


def test_every_map_read_is_kept_for_the_bench(con):
    desc = _fix("dualsense_usb.bin")
    _plug_pad(5, desc, pid=0x0CE6)
    usb_sim.plug(9, HID, 0, 0x1234, 0x5678, "vendor")
    vendor = bytes((0x06, 0x00, 0xFF, 0x09, 0x01, 0xA1, 0x01, 0x75, 0x08, 0x95, 0x02, 0x81,
                    0x02, 0xC0))
    assert N.sim_hid(9, 1, 0, vendor) == 0                      # unread: kept all the same
    kept = [N.hid_map(i) for i in range(4)]
    assert (5, 0, desc) in kept and (9, 1, vendor) in kept
    for i in range(6):                                          # the oldest goes
        usb_sim.plug(20 + i, HID, 0, 0, 0, "x")
        N.sim_hid(20 + i, 0, 0, vendor)
    assert (5, 0, desc) not in [N.hid_map(i) for i in range(4)]


def test_the_bench_presses_a_pad_nobody_presses(con):
    """moy_usb_inject: a report through the pad's own map, its own reports
    unread meanwhile, so the press holds against a pad that reports idle."""
    table = con
    _plug_pad(5, _fix("dualshock4_usb.bin"))
    assert N.inject(5, 0, ds4(buttons=1 << 1), 60000) == 0
    N.sim_hid_in(5, 0, ds4())                                   # the pad's idle report: unread
    _frame(table)
    _frame(table)
    assert table.held("a")
    assert N.inject(5, 0, ds4(), 0) == 0
    N.sim_hid_in(5, 0, ds4())
    _frame(table)
    assert not table.held("a")
    assert N.inject(9, 0, ds4(), 0) < 0                         # no such interface


# -- the BLE central: the report map read on the encrypted link ---------------------------

class FakeStack:
    def __init__(self):
        self.calls = []
        self.t = 1000

    def _rec(self, *call):
        self.calls.append(call)
        return 0

    def __getattr__(self, name):
        if name in ("scan", "scan_stop", "connect", "disconnect", "pair", "disc_svcs",
                    "disc_chrs", "disc_dscs", "write", "read", "forget_bonds",
                    "forget_bond"):
            return lambda *a: self._rec(name, *a)
        raise AttributeError(name)

    def save(self, machine):
        pass

    def ms(self):
        return self.t


ADDR = (0, b"\x01\x02\x03\x04\x05\x06")
REPORT_MAP, REPORT_REF = 0x2A4B, 0x2908


def _ble_pad(encrypt_first=False):
    """A BLE pad connected and subscribed: the HID service's Report Map at
    handle 3, one input Report at 5 with its CCCD at 6 and its reference
    at 7."""
    table = mi.InputTable()
    stack = FakeStack()
    m = mi.HidMachine(table, stack)
    m.started(True)
    m.discover()
    m.scan_result(ADDR, -40, bytes((3, 0x03, 0x12, 0x18)))
    assert m.pick(ADDR)
    m.on_scan_done()
    m.connected(3, ADDR)
    m.on_svc(3, 1, 12, mi.HID_SERVICE)
    m.on_svc_done(3, 0)
    m.on_chr(3, 2, 3, 0x02, REPORT_MAP)
    m.on_chr(3, 4, 5, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr_done(3, 0)
    m.on_dsc(3, 6, mi.HID_CCCD)
    m.on_dsc(3, 7, REPORT_REF)
    m.on_dsc_done(3, 0)
    if encrypt_first:
        m.on_enc_change(3, True, True)
    m.on_write_done(3, 6, 0)
    return table, stack, m


def _reads(stack):
    return [c[2] for c in stack.calls if c[0] == "read"]


def test_a_ble_pads_map_is_read_once_its_link_is_encrypted():
    table, stack, m = _ble_pad()
    assert m.state == "ready" and _reads(stack) == []          # not before encryption
    m.on_enc_change(3, True, True)
    assert _reads(stack) == [3]
    m.read_done(3, 3, _fix("xbox_series_ble.bin"))
    assert _reads(stack) == [3, 7]                               # then the report's reference
    assert not m.pad()
    m.read_done(3, 7, b"\x01\x01")                               # ID 1, input
    assert m.pad() and m.pads() == 1                             # its own source, "blepad"
    src = table.source("blepad")
    m.notify(3, 5, xbox(buttons=1, hat=4)[1:])                   # A, down-right: no ID byte
    m.frame()
    table.begin_frame()
    assert src.held_names() == {"a", "down", "right"}
    m.notify(3, 5, xbox(buttons=1 << 6)[1:])                     # LB
    m.frame()
    table.begin_frame()
    assert src.held_names() == {"l"} and table.last_key == 0


def test_a_map_refused_before_encryption_is_read_again_once_it_is():
    table, stack, m = _ble_pad(encrypt_first=True)
    assert _reads(stack) == [3]
    m.read_done(3, 3, b"", status=5)                             # insufficient authentication
    m.on_enc_change(3, True, True)
    assert _reads(stack) == [3, 3]
    m.read_done(3, 3, _fix("dualshock4_usb.bin"))
    m.read_done(3, 7, b"\x01\x01")
    assert m.pad()


def test_a_ble_keyboard_without_a_readable_map_still_types_its_boot_shaped_reports():
    table, stack, m = _ble_pad(encrypt_first=True)
    m.read_done(3, 3, b"", status=5)                             # tried again at once: encrypted
    m.read_done(3, 3, b"", status=5)
    assert _reads(stack) == [3, 3]                               # and given up on
    m.notify(3, 5, b"\x00\x00\x04\x00\x00\x00\x00\x00")
    m.frame()
    table.begin_frame()
    assert table.last_key == ord("a") and not m.pad()


def test_a_disconnected_pad_is_no_pad():
    table, stack, m = _ble_pad(encrypt_first=True)
    m.read_done(3, 3, _fix("xbox_series_ble.bin"))
    m.read_done(3, 7, b"\x01\x01")
    assert m.pad()
    m.on_disconnect(3)
    assert not m.pad()


# -- several BLE peripherals: each link reads its own map, one read at a time ---------------

KEYS, PAD2, PAD3 = ((0, b"\x0a\x0b\x0c\x0d\x0e\x0f"), (0, b"\x11\x12\x13\x14\x15\x16"),
                    (0, b"\x21\x22\x23\x24\x25\x26"))
KEYBOARD_MAP = bytes((                  # the boot keyboard's, in the report protocol
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7, 0x15, 0x00,
    0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02, 0x95, 0x01, 0x75, 0x08, 0x81, 0x01,
    0x95, 0x05, 0x75, 0x01, 0x05, 0x08, 0x19, 0x01, 0x29, 0x05, 0x91, 0x02, 0x95, 0x01,
    0x75, 0x03, 0x91, 0x01, 0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x25, 0x65, 0x05, 0x07,
    0x19, 0x00, 0x29, 0x65, 0x81, 0x00, 0xC0,
))


def _several(*paired, links=4):
    table = mi.InputTable()
    stack = FakeStack()
    m = mi.HidMachine(table, stack, paired=paired, links=links)
    m.started(True)
    return table, stack, m


def _mapped(m, conn, addr):
    """`addr` linked on `conn`, subscribed and encrypted: its Report Map at
    handle 3, one input Report at 5 (CCCD 6, reference 7) -- the same handles
    on every peripheral, as two units of one model have."""
    m.connected(conn, addr)
    m.on_svc(conn, 1, 12, mi.HID_SERVICE)
    m.on_svc_done(conn, 0)
    m.on_chr(conn, 2, 3, 0x02, REPORT_MAP)
    m.on_chr(conn, 4, 5, mi.HID_NOTIFY, mi.HID_REPORT)
    m.on_chr_done(conn, 0)
    m.on_dsc(conn, 6, mi.HID_CCCD)
    m.on_dsc(conn, 7, REPORT_REF)
    m.on_dsc_done(conn, 0)
    m.on_write_done(conn, 6, 0)
    m.on_enc_change(conn, True, True)


def _out(stack):
    """The reads asked for, (conn, handle) each."""
    return [(c[1], c[2]) for c in stack.calls if c[0] == "read"]


def _held(m, table, name):
    m.frame()
    table.begin_frame()
    return table.source(name).held_names()


def _pad_up(m, conn, addr):
    """A pad's link up and its map and reference read, none other out."""
    _mapped(m, conn, addr)
    m.read_done(conn, 3, _fix("xbox_series_ble.bin"))
    m.read_done(conn, 7, b"\x01\x01")


def test_a_keyboard_and_a_pad_each_read_their_own_map_in_turns():
    """Two links come up together: the stack has one read out at a time,
    the links take turns, and each report decodes through its own link's
    map -- the keyboard's keys into "ble", the pad's buttons into its own
    source, both on the same GATT handle."""
    table, stack, m = _several((KEYS, "Keys"), (ADDR, "Pad"))
    _mapped(m, 4, KEYS)
    assert _out(stack) == [(4, 3)]
    _mapped(m, 5, ADDR)
    assert _out(stack) == [(4, 3)], "one read out at a time"
    m.read_done(4, 3, KEYBOARD_MAP)
    assert _out(stack) == [(4, 3), (5, 3)], "the other link's map next"
    m.read_done(5, 3, _fix("xbox_series_ble.bin"))
    assert _out(stack)[2:] == [(4, 7)]
    m.read_done(4, 7, b"\x00\x01")                              # no report IDs
    assert _out(stack)[3:] == [(5, 7)] and not m.pad()
    m.read_done(5, 7, b"\x01\x01")
    assert len(_out(stack)) == 4 and m.pad() and m.pads() == 1
    m.notify(4, 5, b"\x00\x00\x04\x00\x00\x00\x00\x00")       # the keyboard's `a`
    m.notify(5, 5, xbox(buttons=1, hat=4)[1:])                    # the pad's A, down-right
    assert _held(m, table, "blepad") == {"a", "down", "right"}
    assert table.source("ble").held_names() == set() and table.last_key == ord("a")
    m.notify(4, 5, bytes(8))
    m.notify(5, 5, xbox()[1:])
    assert _held(m, table, "blepad") == set()


def test_a_link_dropping_mid_map_read_hands_the_read_to_the_next():
    table, stack, m = _several((ADDR, "Pad"), (PAD2, "Pad 2"))
    _mapped(m, 4, ADDR)
    _mapped(m, 5, PAD2)
    assert _out(stack) == [(4, 3)]
    m.on_disconnect(4)
    assert _out(stack) == [(4, 3), (5, 3)]
    m.read_done(4, 3, _fix("xbox_series_ble.bin"))               # a late answer: unheard
    assert len(_out(stack)) == 2 and not m.pad()
    m.read_done(5, 3, _fix("xbox_series_ble.bin"))
    m.read_done(5, 7, b"\x01\x01")
    assert m.pads() == 1                                         # the free source, "blepad"
    m.notify(5, 5, xbox(buttons=1 << 1)[1:])
    assert _held(m, table, "blepad") == {"b"}


def test_forgetting_a_peripheral_while_its_map_reads():
    """Its disconnect is asked for, its read stays the one out until the
    stack ends it (as NimBLE does when the link breaks), it is not tried
    again, and the next link's read follows; its pad never joins."""
    table, stack, m = _several((ADDR, "Pad"), (KEYS, "Keys"))
    _mapped(m, 4, ADDR)
    _mapped(m, 5, KEYS)
    m.read_done(4, 3, _fix("xbox_series_ble.bin"))
    assert _out(stack) == [(4, 3), (5, 3)]
    m.read_done(5, 3, KEYBOARD_MAP)
    assert _out(stack)[2:] == [(4, 7)]                           # the pad's reference out
    assert m.forget_peer(ADDR)
    assert ("disconnect", 4) in stack.calls and ("forget_bond", ADDR) in stack.calls
    assert len(_out(stack)) == 3 and not m.pad()
    m.read_done(4, 7, b"", status=7)                             # the link broke under it
    assert _out(stack)[3:] == [(5, 7)]
    m.on_disconnect(4)
    m.read_done(5, 7, b"\x00\x01")
    assert len(_out(stack)) == 4 and m.pads() == 0
    m.notify(5, 5, b"\x00\x00\x05\x00\x00\x00\x00\x00")
    m.frame()
    table.begin_frame()
    assert table.last_key == ord("b")


def test_forgetting_a_pad_lets_its_source_go_and_keeps_the_others():
    table, stack, m = _several((ADDR, "Pad"), (PAD2, "Pad 2"))
    _pad_up(m, 4, ADDR)
    _pad_up(m, 5, PAD2)
    assert m.pads() == 3
    m.notify(4, 5, xbox(buttons=1)[1:])
    m.notify(5, 5, xbox(buttons=1 << 1)[1:])
    assert _held(m, table, "blepad") == {"a"}
    assert table.source("blepad2").held_names() == {"b"}
    assert m.forget_peer(ADDR)
    assert m.pads() == 2                                         # gone as its disconnect goes out
    m.on_disconnect(4)
    assert _held(m, table, "blepad") == set()
    assert table.source("blepad2").held_names() == {"b"}


def test_two_ble_pads_are_two_sources_and_a_third_reads_into_ble():
    """Each pad's own source, so SAME SCREEN seats two; a third pad with no
    pad source free is read into "ble", as before there were pad sources."""
    table, stack, m = _several((ADDR, "Pad"), (PAD2, "Pad 2"), (PAD3, "Pad 3"))
    _pad_up(m, 4, ADDR)
    _pad_up(m, 5, PAD2)
    _pad_up(m, 6, PAD3)
    assert m.pads() == 1 | 2 | 4
    m.notify(4, 5, xbox(hat=7)[1:])                              # left
    m.notify(5, 5, xbox(hat=3)[1:])                              # right
    m.notify(6, 5, xbox(buttons=1)[1:])
    assert _held(m, table, "blepad") == {"left"}
    assert table.source("blepad2").held_names() == {"right"}
    assert table.source("ble").held_names() == {"a"}
    m.on_disconnect(4)
    assert m.pads() == 2 | 4 and _held(m, table, "blepad") == set()
    _pad_up(m, 7, ADDR)
    assert m.pads() == 1 | 2 | 4, "the pad back takes the free source"


def test_the_player_asked_of_the_ble_central_is_its_pads_too():
    """A board whose second controller is "the BLE one" (the T-Deck's)
    seats a BLE pad by the central's slot; a pad source with no pad
    holds slot 0."""
    table, stack, m = _several((ADDR, "Pad"), (PAD2, "Pad 2"))
    _pad_up(m, 4, ADDR)
    m.set_player(1)
    m.frame()
    assert table.source("ble").player == 1 and table.source("blepad").player == 1
    m.on_disconnect(4)
    m.frame()
    assert table.source("blepad").player == 0


# -- the console: pads join and leave, a pad drives the desk and a game ----------------------

class _Ws:
    def __init__(self, kinds):
        self.input_kinds = dict(kinds)
        self.log = []

    def input_joined(self, source, kind):
        self.log.append(("joined", source, kind))

    def input_left(self, source, back=None):
        self.log.append(("left", source, back))


def _wire_input(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "device"))
    monkeypatch.setitem(sys.modules, "console", types.SimpleNamespace(Pointer=None))
    monkeypatch.delitem(sys.modules, "wire_input", raising=False)
    import wire_input
    return wire_input


def test_pads_that_come_and_go_join_and_leave_the_consoles_inputs(monkeypatch):
    wire_input = _wire_input(monkeypatch)
    usb = types.SimpleNamespace(pads=lambda: state["usb"], keyboards=lambda: 0)
    ble = types.SimpleNamespace(pads=lambda: state["ble"])
    state = {"usb": 0, "ble": 0}
    ws = _Ws((("touch", "touch"), ("ble", "keys")))
    watch = wire_input.PadWatch(ws, usb, ble)
    watch()
    assert ws.log == []
    state["usb"] = 1
    watch()
    state["ble"] = 3
    state["usb"] = 3
    watch()
    watch()
    state["usb"] = 2
    state["ble"] = 1 | 4                                        # a third pad, read into "ble"
    watch()
    state["ble"] = 0
    watch()
    assert ws.log == [("joined", "usbpad", "pad"), ("joined", "usbpad2", "pad"),
                      ("joined", "blepad", "pad"), ("joined", "blepad2", "pad"),
                      ("left", "usbpad", None), ("left", "blepad2", None),
                      ("joined", "ble", "pad"), ("left", "blepad", None),
                      ("left", "ble", "keys")]


def test_the_board_watches_pads_where_it_has_a_usb_host_or_a_ble_central(monkeypatch):
    wire_input = _wire_input(monkeypatch)
    monkeypatch.setitem(sys.modules, "moy_usb", N)
    ws = types.SimpleNamespace(input_kinds=None)
    wire_input.start_keyboards(ws, None, None, lambda _w: None)
    assert ws.pad_watch is None                                  # neither
    wire_input.start_keyboards(ws, None, None, lambda _w: None, types.SimpleNamespace(keyboard=True))
    assert isinstance(ws.pad_watch, wire_input.PadWatch)         # a Faces bus
    usb_sim.install()
    try:
        wire_input.start_keyboards(ws, None, None, lambda _w: None)
        assert isinstance(ws.pad_watch, wire_input.PadWatch)
    finally:
        N.console(False)
        usb_sim.remove()


def test_the_frame_reads_the_pads_before_the_router():
    spine = (ROOT / "device" / "desktop_spine.py").read_text()
    body = spine[spine.index("def handle_input():"):spine.index("drawn = [0]")]
    assert body.index("pads()") < body.index("ws.router.handle_input()")


def test_the_kernels_frame_takes_each_pad_before_the_merge():
    stage = (ROOT / "native" / "moy_input" / "modmoy_input.c").read_text()
    body = stage[stage.index("void moy_input_loop_inputs("):]
    assert body.index("moy_hidin_frame(pad, t, src);") < body.index("moy_input_begin_frame(t, now);")


def test_a_usb_pad_steps_the_home_and_plays_star_catcher_with_btn(tmp_path, monkeypatch):
    """The whole path on the host's tier: the stand-in bus's DualShock 4
    through the parser, THE PAD and its "usbpad" source in the kernel's
    table, which this console reads: it joins as the pad kind, its d-pad steps
    the home's selection, Cross (the bottom button, `a`) plays the card, and
    its d-pad held is the game's btn("left")."""
    from ws_helpers import select_on_home
    from runtime import host_app
    usb_sim.install()
    table = mi.kernel()
    try:
        ws = host_app.build_workstation(str(tmp_path / "carts"), kernel_input=True, pad=True)
        drv = host_app.ConsoleDriver(ws)
        assert N.console(True) == 0
        _plug_pad(5, _fix("dualshock4_usb.bin"))
        watch = _wire_input(monkeypatch).PadWatch(ws, N, None)

        def frame(report=None, n=1):
            for _ in range(n):
                if report is not None:
                    N.sim_hid_in(5, 0, report)
                watch()
                N.pad_frame()
                drv.frame(1 / 30)

        frame(n=3)
        assert ws.input_kinds.get("usbpad") == "pad"
        assert select_on_home(ws, "Star Catcher") is not None
        sel = ws.launcher.sel
        frame(ds4(hat=6))                                       # left
        assert ws.input.held("left")
        frame(ds4(), n=30)                                      # the carousel settles
        assert ws.launcher.sel == sel - 1, "the d-pad steps the home"
        assert select_on_home(ws, "Star Catcher") is not None
        frame(ds4(buttons=1 << 1))                              # Cross: a
        frame(ds4(), n=10)
        assert ws.run.player.ns is not None and hasattr(ws.run.player.ns["stage"], "basket")
        assert ws.cart_error is None, ws.cart_error
        x = ws.run.player.ns["stage"].basket.x
        frame(ds4(hat=6), n=10)                                 # left, held
        assert ws.run.player.ns["stage"].basket.x < x, "btn('left') from the pad's d-pad"
        frame(ds4(), n=2)
    finally:
        N.console(False)
        usb_sim.remove()
        table.cart_keys = False
        table.text_mode = False


class _Usb:
    """A touch console of a P4's kind on the stand-in USB bus, its frame the board's."""
    KEYBOARD, DONGLE, PAD, SECOND = 5, 6, 7, 8

    def __init__(self, tmp_path, monkeypatch):
        from runtime import host_app
        self.table = mi.kernel()
        self.ws = host_app.build_workstation(str(tmp_path / "carts"), kernel_input=True)
        self.ws.use_inputs((("touch", "touch"), ("ble", "keys")))
        self.drv = host_app.ConsoleDriver(self.ws)
        assert N.console(True) == 0
        self.watch = _wire_input(monkeypatch).PadWatch(self.ws, N, None)
        self.frame()

    def frame(self, n=2):
        for _ in range(n):
            N.hidin_frame()             # the kernel's half of a frame, then Python's
            N.pad_frame()
            N.hidin_pointer(self.ws.pointer)
            self.watch()
            self.drv.frame(1 / 30)

    def plug(self, addr):
        if addr == self.PAD:
            _plug_pad(addr, _fix("dualshock4_usb.bin"))
        else:
            usb_sim.plug(addr, HID, 0, 1, 2, "keys")
            N.sim_hid(addr, 0, 1, b"")                  # a keyboard's interface
            if addr == self.DONGLE:
                N.sim_hid(addr, 1, 2, b"")              # and the mouse it is for
        self.frame()

    def key(self, addr, *usages):
        N.sim_hid_in(addr, 0, bytes([0, 0] + list(usages) + [0] * (6 - len(usages))))
        self.frame()

    def looks(self):
        """What a keyboard among the inputs changes."""
        from runtime import play_sheet, ui_draw
        ws = self.ws
        return (dict(ws.input_kinds), play_sheet.controllers(ws), ws.tpad.on, ws.osk.available(),
                ws.text.can_type(), ui_draw.input_kind())


@pytest.fixture
def usb(tmp_path, monkeypatch):
    usb_sim.install()
    u = None
    try:
        u = _Usb(tmp_path, monkeypatch)
        yield u
    finally:
        N.console(False)
        usb_sim.remove()
        mi.kernel().cart_keys = False
        mi.kernel().text_mode = False


def test_a_usb_keyboard_is_an_input_from_its_first_key_until_it_goes(usb):
    was = usb.looks()
    usb.plug(usb.KEYBOARD)
    usb.key(usb.KEYBOARD)                               # a report with no key
    assert usb.looks() == was
    usb.key(usb.KEYBOARD, 0x1D)
    kinds, seats, pad, _osk, _typing, kind = usb.looks()
    assert kinds["usbhid"] == "keys" and seats == ["usbhid"] and kind == "keys" and not pad
    usb_sim.unplug(usb.KEYBOARD)                        # its key still down
    usb.frame()
    assert usb.table.source("usbhid").held_names() == set() and not usb.table.last_key
    assert usb.looks()[:2] == was[:2] and usb.looks()[5] == "touch"


def test_a_dongles_keyboard_nobody_types_on_changes_nothing(usb):
    was = usb.looks()
    usb.plug(usb.DONGLE)
    usb.key(usb.DONGLE)
    N.sim_hid_in(usb.DONGLE, 1, bytes([0, 9, 9, 0]))    # its mouse moves
    usb.frame()
    assert usb.ws.tpad.mouse and usb.looks() == was
    N.sim_hid_in(usb.DONGLE, 1, bytes([1, 0, 0, 0]))    # and clicks
    usb.frame()
    assert usb.looks() == was
    usb.plug(usb.PAD)
    assert usb.looks()[1] == ["usbpad"], "one player, and no question who plays"


@pytest.mark.parametrize("order", list(itertools.permutations((5, 6, 7, 8))))
def test_a_hubs_devices_go_in_any_order_and_leave_no_key_down(usb, order):
    """A keyboard, a mouse's dongle, a pad and a second keyboard, the keyboards'
    keys down as each goes."""
    was = usb.looks()
    for addr in (5, 6, 7, 8):
        usb.plug(addr)
    usb.key(5, 0x1D)
    usb.key(8, 0x1B)
    left = {5, 6, 7, 8}
    for addr in order:
        usb_sim.unplug(addr)
        left.discard(addr)
        usb.frame()
        kinds, seats = usb.looks()[:2]
        assert ("usbhid" in kinds) == bool(left & {5, 8})
        assert ("usbpad" in kinds) == (7 in left)
        assert len(seats) == (7 in left) + bool(left & {5, 8})
        assert N.keyboards() == len(left & {5, 8})
    assert usb.table.source("usbhid").held_names() == set() and not usb.table.last_key
    assert usb.looks()[:2] == was[:2]


def test_a_hub_pulled_whole_leaves_the_console_as_it_was(usb):
    was = usb.looks()
    for addr in (5, 6, 7):
        usb.plug(addr)
    usb.key(5, 0x1D)
    for addr in (5, 6, 7):
        usb_sim.unplug(addr)
    usb.frame()
    assert usb.looks()[:2] == was[:2] and usb.table.source("usbhid").held_names() == set()
