"""The console's own USB keyboards and mice (#83), EXECUTED: real report
descriptors through the one report-map parser (native/moy_input/moy_hidrep.c)
-- a boot keyboard, a mouse with a wheel and AC Pan, a composite receiver's
three interfaces, a bitmap (NKRO) keyboard -- and their reports through the
USB host's machine (native/moy_usb/moy_usb.c) on the host's stand-in bus
into the kernel table's "usbhid" source (native/moy_input/moy_hid.h's
moy_hidin_t, the BLE keyboard's too): key events, chords, the pointer's
motion, buttons and wheel, media keys, hot-unplug and replug, and the port
given to the USB drive and back. The class driver over ESP-IDF's host
library (moy_usb_host.c) is pinned at the end; the bus itself on glass."""

import ctypes
from array import array
from pathlib import Path

import pytest

from runtime import moy_input as mi
from runtime import moy_usb as N
from runtime.host import native_build
from runtime.host import usb_sim

ROOT = Path(__file__).resolve().parents[1]

# A wired keyboard's interface: the HID specification's boot keyboard (B.1)
# with its LED output report, as most plain keyboards give it.
KEYBOARD = bytes((
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7, 0x15, 0x00,
    0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02, 0x95, 0x01, 0x75, 0x08, 0x81, 0x01,
    0x95, 0x05, 0x75, 0x01, 0x05, 0x08, 0x19, 0x01, 0x29, 0x05, 0x91, 0x02, 0x95, 0x01,
    0x75, 0x03, 0x91, 0x01, 0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x25, 0x65, 0x05, 0x07,
    0x19, 0x00, 0x29, 0x65, 0x81, 0x00, 0xC0,
))

# A five-button mouse in its report protocol: 16-bit X and Y, a wheel, AC Pan.
MOUSE = bytes((
    0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, 0x09, 0x01, 0xA1, 0x00, 0x05, 0x09, 0x19, 0x01,
    0x29, 0x05, 0x15, 0x00, 0x25, 0x01, 0x95, 0x05, 0x75, 0x01, 0x81, 0x02, 0x95, 0x01,
    0x75, 0x03, 0x81, 0x01, 0x05, 0x01, 0x09, 0x30, 0x09, 0x31, 0x16, 0x01, 0x80, 0x26,
    0xFF, 0x7F, 0x75, 0x10, 0x95, 0x02, 0x81, 0x06, 0x09, 0x38, 0x15, 0x81, 0x25, 0x7F,
    0x75, 0x08, 0x95, 0x01, 0x81, 0x06, 0x05, 0x0C, 0x0A, 0x38, 0x02, 0x95, 0x01, 0x81,
    0x06, 0xC0, 0xC0,
))

# A wireless receiver's second interface (the Logitech Unifying receiver's,
# which its first interface's boot keyboard sits beside): report 2 a mouse
# with 16 buttons and 12-bit X and Y, report 3 consumer keys as an array,
# report 4 system control, report 8 a vendor channel.
RECEIVER_MOUSE = bytes((
    0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, 0x85, 0x02, 0x09, 0x01, 0xA1, 0x00,
    0x05, 0x09, 0x19, 0x01, 0x29, 0x10, 0x15, 0x00, 0x25, 0x01, 0x95, 0x10, 0x75, 0x01,
    0x81, 0x02, 0x05, 0x01, 0x16, 0x01, 0xF8, 0x26, 0xFF, 0x07, 0x75, 0x0C, 0x95, 0x02,
    0x09, 0x30, 0x09, 0x31, 0x81, 0x06, 0x15, 0x81, 0x25, 0x7F, 0x75, 0x08, 0x95, 0x01,
    0x09, 0x38, 0x81, 0x06, 0x05, 0x0C, 0x0A, 0x38, 0x02, 0x95, 0x01, 0x81, 0x06, 0xC0,
    0xC0,
    0x05, 0x0C, 0x09, 0x01, 0xA1, 0x01, 0x85, 0x03, 0x75, 0x10, 0x95, 0x02, 0x15, 0x01,
    0x26, 0xFF, 0x02, 0x19, 0x01, 0x2A, 0xFF, 0x02, 0x81, 0x00, 0xC0,
    0x05, 0x01, 0x09, 0x80, 0xA1, 0x01, 0x85, 0x04, 0x75, 0x02, 0x95, 0x01, 0x15, 0x01,
    0x25, 0x03, 0x09, 0x82, 0x09, 0x81, 0x09, 0x83, 0x81, 0x60, 0x75, 0x06, 0x81, 0x03,
    0xC0,
    0x06, 0xBC, 0xFF, 0x09, 0x88, 0xA1, 0x01, 0x85, 0x08, 0x19, 0x01, 0x29, 0xFF, 0x15,
    0x01, 0x26, 0xFF, 0x00, 0x75, 0x08, 0x95, 0x01, 0x81, 0x00, 0xC0,
))

# The receiver's third interface: vendor reports only (HID++).
RECEIVER_VENDOR = bytes((
    0x06, 0x00, 0xFF, 0x09, 0x01, 0xA1, 0x01, 0x85, 0x10, 0x75, 0x08, 0x95, 0x06, 0x15,
    0x00, 0x26, 0xFF, 0x00, 0x09, 0x01, 0x81, 0x00, 0x09, 0x01, 0x91, 0x00, 0xC0,
))

# A keyboard's NKRO interface: report 1 modifiers and a bitmap of 0x00..0x67.
NKRO = bytes((
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x85, 0x01, 0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7,
    0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02, 0x19, 0x00, 0x29, 0x67,
    0x95, 0x68, 0x81, 0x02, 0xC0,
))

HID = 1
KBD, MOUSE_KIND = 1, 2
HAS_KEYS, HAS_MOUSE, HAS_CONSUMER = 1, 2, 4


# -- the parser and the decoder, by ctypes ---------------------------------------------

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
    lib.moy_hidrep_boot.argtypes = [ctypes.c_void_p, ctypes.c_uint8]
    return lib


MAP_BYTES = 4096        # past moy_hidrep_map_t's size


def _parse(desc):
    lib = _lib()
    m = ctypes.create_string_buffer(MAP_BYTES)
    n = lib.moy_hidrep_parse(desc, len(desc), m)
    return lib, m, n


def _decode(lib, m, report):
    o = _In()
    ok = lib.moy_hidrep_decode(m, bytes(report), len(report), ctypes.byref(o))
    return ok, o


def test_a_boot_keyboards_map_reads_its_modifiers_and_six_keys():
    lib, m, n = _parse(KEYBOARD)
    assert n == 2                                   # the modifier bits, the key array
    ok, o = _decode(lib, m, b"\x02\x00\x04\x05\x00\x00\x00\x00")
    assert ok and o.has == HAS_KEYS and o.mods == 0x02
    assert list(o.keys[:o.nkeys]) == [0x04, 0x05]


def test_rollover_keeps_the_keys_held():
    """ErrorRollOver in every slot is no key report: the keys held stay."""
    lib, m, _n = _parse(KEYBOARD)
    ok, o = _decode(lib, m, b"\x00\x00\x01\x01\x01\x01\x01\x01")
    assert not (o.has & HAS_KEYS)


def test_a_mouse_maps_buttons_motion_wheel_and_pan():
    lib, m, _n = _parse(MOUSE)
    ok, o = _decode(lib, m, bytes((0x05, 0xFE, 0xFF, 0x10, 0x00, 0x01, 0xFF)))
    assert ok and o.has == HAS_MOUSE
    assert (o.buttons, o.dx, o.dy, o.wheel, o.pan) == (0x05, -2, 16, 1, -1)


def test_a_receivers_mouse_interface_reads_its_report_ids():
    lib, m, _n = _parse(RECEIVER_MOUSE)
    # report 2: button 2 down, X 5 and Y -3 packed in 12 bits each, wheel -1
    ok, o = _decode(lib, m, bytes((0x02, 0x02, 0x00, 0x05, 0xD0, 0xFF, 0xFF, 0x00)))
    assert ok and o.has == HAS_MOUSE
    assert (o.buttons, o.dx, o.dy, o.wheel, o.pan) == (0x02, 5, -3, -1, 0)
    ok, o = _decode(lib, m, bytes((0x03, 0xCD, 0x00, 0x00, 0x00)))   # Play/Pause
    assert ok and o.has == HAS_CONSUMER and o.usage == 0xCD
    ok, o = _decode(lib, m, bytes((0x03, 0x00, 0x00, 0x00, 0x00)))   # let go
    assert ok and o.usage == 0
    assert not _decode(lib, m, bytes((0x04, 0x01)))[0]               # system control: unread
    assert not _decode(lib, m, bytes((0x08, 0x42)))[0]               # vendor: unread
    assert not _decode(lib, m, bytes((0x09, 0x00, 0x00)))[0]         # no such report


def test_a_vendor_interface_has_nothing_the_console_reads():
    lib, m, n = _parse(RECEIVER_VENDOR)
    assert n == 0


def test_a_bitmap_keyboard_reads_every_key_down():
    lib, m, _n = _parse(NKRO)
    bits = bytearray(14)
    for u in (0x04, 0x16, 0x2C, 0x52):              # a, s, Space, Up
        bits[u // 8] |= 1 << (u % 8)
    ok, o = _decode(lib, m, bytes((0x01, 0x01)) + bytes(bits))
    assert ok and o.mods == 0x01
    assert list(o.keys[:o.nkeys]) == [0x04, 0x16, 0x2C, 0x52]


def test_the_boot_layouts_are_the_same_parser_over_the_spec_descriptors():
    lib = _lib()
    m = ctypes.create_string_buffer(MAP_BYTES)
    lib.moy_hidrep_boot(m, HAS_MOUSE)
    ok, o = _decode(lib, m, bytes((0x01, 0x03, 0xFD)))             # no wheel byte
    assert ok and (o.buttons, o.dx, o.dy, o.wheel) == (1, 3, -3, 0)
    ok, o = _decode(lib, m, bytes((0x00, 0x00, 0x00, 0xFF)))
    assert o.wheel == -1
    lib.moy_hidrep_boot(m, HAS_KEYS)
    ok, o = _decode(lib, m, b"\x00\x00\x87\x00\x00\x00\x00\x00")   # a key past 0x65
    assert ok and list(o.keys[:o.nkeys]) == [0x87]


@pytest.mark.parametrize("desc", [b"\x05", b"\xFE\x02\x00\x00", b"\xB4", b"\x05\x01\x26\xFF"])
def test_a_malformed_descriptor_is_refused(desc):
    assert _parse(desc)[2] == -1


# -- the console's input over the stand-in bus -----------------------------------------

@pytest.fixture
def con():
    usb_sim.install()
    table = mi.kernel()
    assert N.console(True) == 0
    table.begin_frame()             # the process's one table: what another test left, merged
    yield table
    N.console(False)
    usb_sim.remove()


def _frame(table):
    N.hidin_frame()
    table.begin_frame()


def _plug(addr, *ifaces, name="dev"):
    """A HID device whose interfaces (iface, kind, map) enumerate."""
    usb_sim.plug(addr, HID, ifaces[0][1], name=name)
    return [N.sim_hid(addr, i, kind, desc) for i, kind, desc in ifaces]


def test_a_usb_keyboard_types_into_the_console(con):
    table = con
    assert _plug(1, (0, KBD, KEYBOARD)) == [HAS_KEYS]
    N.sim_hid_in(1, 0, b"\x00\x00\x04\x00\x00\x00\x00\x00")
    _frame(table)
    assert table.last_key == ord("a")
    N.sim_hid_in(1, 0, b"\x02\x00\x04\x00\x00\x00\x00\x00")       # Shift held
    _frame(table)
    assert table.last_key == ord("A")
    N.sim_hid_in(1, 0, bytes(8))
    _frame(table)
    assert table.last_key == 0
    N.sim_hid_in(1, 0, b"\x01\x00\x06\x00\x00\x00\x00\x00")       # Ctrl+C
    _frame(table)
    assert table.key_event == mi.event(ord("c"), mi.CTRL) and table.mods & mi.CTRL


def test_a_key_down_and_up_between_frames_still_types(con):
    table = con
    _plug(1, (0, KBD, KEYBOARD))
    N.sim_hid_in(1, 0, b"\x00\x00\x05\x00\x00\x00\x00\x00")
    N.sim_hid_in(1, 0, bytes(8))
    _frame(table)
    assert table.last_key == ord("b")


def test_a_usb_mouse_moves_the_pointer_with_its_buttons_and_wheel(con):
    assert _plug(2, (0, MOUSE_KIND, MOUSE)) == [HAS_MOUSE]
    assert N.mice() == 1
    N.sim_hid_in(2, 0, bytes((0x01, 0x03, 0x00, 0xFE, 0xFF, 0x00, 0x00)))
    N.sim_hid_in(2, 0, bytes((0x03, 0x02, 0x00, 0x00, 0x00, 0xFF, 0x01)))
    assert N.hidin_mouse() == (5, -2, -1, 1, 0x03)
    assert N.hidin_mouse() == (0, 0, 0, 0, 0x03)                  # taken once, held level


def test_a_usb_mouses_frame_is_the_pointers_with_its_right_middle_and_wheel(con):
    """The kernel frame's pointer step (moy_hidin_pointer), the BLE mouse's
    too: buttons 2 and 3 the pointer's SECONDARY and MIDDLE, the notches its
    wheel (away from the user, up), AC Pan across."""
    table = con
    _plug(2, (0, MOUSE_KIND, MOUSE))
    p = mi.Pointer(320, 240)
    p.place(50, 50)
    N.sim_hid_in(2, 0, bytes((0x02, 0x03, 0x00, 0xFE, 0xFF, 0x01, 0x01)))
    N.hidin_pointer(p)
    table.begin_frame()
    assert (p.x, p.y) == (53, 48)
    assert table.pointer_buttons == mi.PB_SECONDARY == table.pointer_pressed
    assert (table.wheel_x, table.wheel_y) == (1, -1)
    N.sim_hid_in(2, 0, bytes((0x04, 0, 0, 0, 0, 0xFF, 0)))
    N.hidin_pointer(p)
    table.begin_frame()
    assert table.pointer_buttons == mi.PB_MIDDLE and table.wheel_y == 1


def test_a_mouse_gone_with_its_button_down_lets_the_press_go(con):
    """The last mouse leaves (an unplug, a bench's end) between a report that
    pressed and the frame that would read its release: the press lets go
    where the pointer stands, and the pointer reads up from then on."""
    table = con
    _plug(2, (0, MOUSE_KIND, MOUSE))
    p = mi.Pointer(320, 240)
    p.place(50, 50)
    N.sim_hid_in(2, 0, bytes((0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00)))
    N.hidin_pointer(p)
    table.begin_frame()
    table.apply_pointer(p)
    assert p.down
    usb_sim.unplug(2)
    N.hidin_pointer(p)
    table.begin_frame()
    table.apply_pointer(p)
    assert not p.down and table.pointer_buttons == 0


def test_the_console_given_up_with_a_button_down_lets_the_press_go(con):
    """The console's input goes off (the port given to the USB drive) between
    a report that pressed and the frame that would read its release: no frame
    steps its mice after, so the press lets go there, and the first press
    after the console comes back is a press."""
    table = con
    _plug(2, (0, MOUSE_KIND, MOUSE))
    p = mi.Pointer(320, 240)
    p.place(50, 50)
    N.sim_hid_in(2, 0, bytes((0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00)))
    N.hidin_pointer(p)
    table.begin_frame()
    table.apply_pointer(p)
    assert p.down and table.pointer_buttons == mi.PB_PRIMARY | mi.PB_SECONDARY
    assert N.console(False) == 0
    table.begin_frame()
    table.apply_pointer(p)
    assert not p.down and table.pointer_buttons == 0
    assert N.console(True) == 0
    N.sim_hid_in(2, 0, bytes((0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00)))
    N.hidin_pointer(p)
    table.begin_frame()
    assert table.pointer_buttons == mi.PB_PRIMARY == table.pointer_pressed


def test_a_composite_receivers_keyboard_and_mouse_are_two_streams(con):
    table = con
    has = _plug(3, (0, KBD, KEYBOARD), (1, MOUSE_KIND, RECEIVER_MOUSE), (2, 0, RECEIVER_VENDOR),
                name="USB Receiver")
    assert has == [HAS_KEYS, HAS_MOUSE | HAS_CONSUMER, 0]
    assert N.mice() == 1
    N.sim_hid_in(3, 0, b"\x00\x00\x04\x00\x00\x00\x00\x00")
    N.sim_hid_in(3, 1, bytes((0x02, 0x01, 0x00, 0x05, 0x00, 0x00, 0x00, 0x00)))
    _frame(table)
    assert table.last_key == ord("a")                             # the mouse undid no key
    assert N.hidin_mouse()[0] == 5
    r = table.reader(1 << mi.EV_MEDIA)
    N.sim_hid_in(3, 1, bytes((0x03, 0xE9, 0x00, 0x00, 0x00)))      # Volume Increment
    _frame(table)
    assert _media(table, r) == [(0xE9, 1)]
    N.sim_hid_in(3, 2, bytes((0x10, 1, 2, 3, 4, 5, 6)))            # vendor: the holder's alone
    _frame(table)
    assert table.last_key == ord("a")


def test_two_keyboards_hold_their_own_keys(con):
    table = con
    _plug(1, (0, KBD, KEYBOARD))
    _plug(4, (0, KBD, KEYBOARD))
    N.sim_hid_in(1, 0, b"\x00\x00\x04\x00\x00\x00\x00\x00")
    N.sim_hid_in(4, 0, b"\x00\x00\x00\x00\x00\x00\x00\x00")        # the other one idle
    _frame(table)
    assert table.last_key == ord("a")


def test_an_unplugged_keyboard_lets_its_keys_go_and_a_replug_types_again(con):
    table = con
    _plug(1, (0, KBD, KEYBOARD))
    N.sim_hid_in(1, 0, b"\x00\x00\x07\x00\x00\x00\x00\x00")
    _frame(table)
    assert table.last_key == ord("d")
    usb_sim.unplug(1)
    _frame(table)
    _frame(table)
    assert table.last_key == 0
    _plug(1, (0, KBD, KEYBOARD))
    N.sim_hid_in(1, 0, b"\x00\x00\x08\x00\x00\x00\x00\x00")
    _frame(table)
    assert table.last_key == ord("e")


def test_an_unplugged_mouse_is_no_mouse(con):
    _plug(2, (0, MOUSE_KIND, MOUSE))
    usb_sim.unplug(2)
    assert N.mice() == 0


def test_a_boot_device_with_no_map_reads_through_the_boot_layout(con):
    table = con
    usb_sim.plug(5, HID, KBD)
    assert N.sim_hid(5, 0, KBD, b"") == HAS_KEYS
    N.sim_hid_in(5, 0, b"\x00\x00\x09\x00\x00\x00\x00\x00")
    _frame(table)
    assert table.last_key == ord("f")


def test_the_holder_still_gets_every_report(con):
    from runtime import moy_log as L
    _plug(1, (0, KBD, KEYBOARD))
    assert N.open(7) == 0
    try:
        N.sim_hid_in(1, 0, b"\x00\x00\x04\x00\x00\x00\x00\x00")
        buf = bytearray(64)
        assert N.report(7, 1, buf) == 8 and buf[2] == 0x04
    finally:
        N.close(7)
    del L


def test_the_drive_takes_the_port_only_from_no_holder_and_gives_it_back(con):
    _plug(1, (0, KBD, KEYBOARD))
    assert N.open(7) == 0
    assert N.port_yield() == -16                                   # EBUSY: a process holds it
    assert N.count() == 1
    N.close(7)
    assert N.port_yield() == 0
    assert N.count() == 0 and not N.console_on()                   # every device let go
    N.port_resume()
    assert N.console_on()


def test_off_the_console_takes_nothing(con):
    table = con
    _plug(1, (0, KBD, KEYBOARD))
    N.console(False)
    N.sim_hid_in(1, 0, b"\x00\x00\x04\x00\x00\x00\x00\x00")
    _frame(table)
    assert table.last_key == 0


def _media(table, r):
    into = array("i", bytes(4 * mi.EV_FIELDS * 16))
    n = table.events(into, r)
    return [(into[i * mi.EV_FIELDS + mi.EV_A], into[i * mi.EV_FIELDS + mi.EV_B])
            for i in range(n)
            if into[i * mi.EV_FIELDS + mi.EV_KIND] == mi.EV_MEDIA]


# -- the board's class driver, pinned ----------------------------------------------------

HOST_C = (ROOT / "native" / "moy_usb" / "moy_usb_host.c").read_text()


def test_the_class_driver_reads_each_hid_interfaces_map_before_choosing_its_protocol():
    up = HOST_C[HOST_C.index("static void hid_up("):HOST_C.index("static void take(")]
    get = up.index("0x2200")                            # GET_DESCRIPTOR: the report map
    assert get < up.index("SET_PROTOCOL: report") < up.index("SET_PROTOCOL: boot")
    assert "moy_usb_on_hid(" in up and "hid_in_cb" in up


def test_the_class_driver_hands_hid_reports_to_the_console_first():
    cb = HOST_C[HOST_C.index("static void hid_in_cb("):HOST_C.index("static void out_cb(")]
    assert "moy_usb_on_hid_in(" in cb


def test_the_drive_yields_the_port_and_takes_the_host_back():
    disk = (ROOT / "native" / "moy_usbdisk" / "moy_usbdisk.c").read_text()
    start = disk[disk.index("int moy_usbdisk_start(void)"):]
    assert start.index("moy_usb_yield()") < start.index("start_()")
    task = disk[disk.index("static void task(void *arg)"):disk.index("static int start_(void);")]
    assert task.index("phy_down();") < task.index("moy_usb_resume();")


def test_the_kernels_frame_takes_the_usb_input_before_the_merge():
    stage = (ROOT / "native" / "moy_input" / "modmoy_input.c").read_text()
    body = stage[stage.index("void moy_input_loop_inputs("):]
    assert body.index("moy_hidin_frame(usb, t, src);") < body.index("moy_input_begin_frame(t, now);")
    assert "moy_hidin_pointer(usb, moy_usb_hidin_mice() > 0" in body


def test_the_boot_starts_the_console_input_where_the_image_has_a_usb_host(monkeypatch):
    """`ws.usb_input` is the driver where the board has a USB host, started,
    and None (absent, never off) where it has none."""
    import sys
    import types
    monkeypatch.syspath_prepend(str(ROOT / "device"))
    monkeypatch.setitem(sys.modules, "console", types.SimpleNamespace(Pointer=None))
    monkeypatch.delitem(sys.modules, "wire_input", raising=False)
    import wire_input
    monkeypatch.setitem(sys.modules, "moy_usb", N)
    census = []
    ws = types.SimpleNamespace()
    wire_input.start_usb_input(ws, census.append)
    assert ws.usb_input is None and census == []                   # no host on this console
    usb_sim.install()
    try:
        wire_input.start_usb_input(ws, census.append)
        assert ws.usb_input is N and N.console_on() and census == ["usb input"]
    finally:
        N.console(False)
        usb_sim.remove()


def test_the_console_counts_what_it_took(con):
    _plug(2, (0, MOUSE_KIND, MOUSE))
    _plug(1, (0, KBD, KEYBOARD))
    N.sim_hid_in(2, 0, bytes((0x02, 0x00, 0x00, 0x00, 0x00, 0x02, 0x00)))
    N.sim_hid_in(1, 0, b"\x00\x00\x04\x05\x00\x00\x00\x00")
    keys, ptr, cons, buttons, wheel, held, mapped = N.stats()[:7]
    assert (keys, ptr, buttons, wheel, held) == (1, 1, 0x02, 2, 2) and mapped >= 2


def test_the_wait_from_a_report_to_the_frames_take_is_measured(con):
    import time
    _plug(1, (0, KBD, KEYBOARD))
    N.stats_clear()
    N.sim_hid_in(1, 0, b"\x00\x00\x04\x00\x00\x00\x00\x00")
    N.sim_hid_in(1, 0, bytes(8))                  # the wait runs from the first
    time.sleep(0.005)
    N.hidin_taken()
    N.hidin_taken()                               # nothing new: no wait
    frames, total, longest = N.stats()[7:10]
    assert frames == 1 and total == longest and longest >= 5000


def test_a_mouse_press_keeps_its_pointer_shown_and_a_notch_wakes_it(con):
    """A mouse presses where its pointer stands, so the press leaves the
    pointer shown (a finger's places it, hidden); a wheel notch or a button
    wakes a pointer the idle timeout hid, as a move does."""
    table = con
    _plug(2, (0, MOUSE_KIND, MOUSE))
    p = mi.Pointer(320, 240)
    N.sim_hid_in(2, 0, bytes((0x00, 0x05, 0x00, 0x05, 0x00, 0x00, 0x00)))
    N.hidin_pointer(p)
    table.begin_frame()
    table.apply_pointer(p)
    assert p.visible and (p.x, p.y) == (165, 125)
    N.sim_hid_in(2, 0, bytes((0x01, 0, 0, 0, 0, 0, 0)))
    N.hidin_pointer(p)
    table.begin_frame()
    table.apply_pointer(p)
    assert p.down and p.visible and (p.x, p.y) == (165, 125)
    N.sim_hid_in(2, 0, bytes(7))
    N.hidin_pointer(p)
    table.begin_frame()
    table.apply_pointer(p)
    assert not p.down and p.visible
    p.visible = False                       # the idle timeout's
    N.sim_hid_in(2, 0, bytes((0x00, 0, 0, 0, 0, 0xFF, 0)))
    N.hidin_pointer(p)
    assert p.visible


def test_a_touch_press_still_places_the_pointer_hidden(con):
    table = con
    p = mi.Pointer(320, 240)
    p.hovers = True                         # a mouse was here once
    src = table.source("touch")
    src.point(40, 60, True, True, True)
    table.begin_frame()
    table.apply_pointer(p)
    assert (p.x, p.y) == (40, 60) and not p.visible


@pytest.mark.parametrize("usage, name", [(0x29, "stop"), (0x28, "run"), (0x1D, "a")])
def test_a_key_held_as_text_mode_ends_is_no_button_until_it_is_let_go(con, usage, name):
    table = con
    table.cart_keys = usage == 0x1D
    held = b"\x00\x00" + bytes([usage]) + bytes(5)
    try:
        table.text_mode = True
        N.inject(0, 0, held, 0)
        _frame(table)
        table.text_mode = False
        for _ in range(3):
            _frame(table)
            assert not table.held(name)
        N.inject(0, 0, bytes(8), 0)
        _frame(table)
        N.inject(0, 0, held, 0)
        _frame(table)
        assert table.held(name)
    finally:
        N.inject(0, 0, b"", 0)
        table.text_mode = table.cart_keys = False


def test_the_bench_types_on_a_keyboard_nobody_plugged_in(con):
    """moy_usb_inject at address 0: a boot keyboard's report into the console's
    own keys, held until the next one."""
    table = con
    table.cart_keys = True
    assert N.inject(0, 0, b"\x00\x00\x29\x00\x00\x00\x00\x00", 0) == 0
    for _ in range(3):
        _frame(table)
    assert table.held("stop") and table.source("usbhid").held_names() == {"stop"}
    assert N.inject(0, 0, bytes(8), 0) == 0
    _frame(table)
    assert not table.held("stop")
    assert N.inject(0, 0, b"\x00", 0) == -2                      # no keyboard's report
    assert N.keyboards() == 1 and N.inject(0, 0, b"", 0) == 0 and N.keyboards() == 0
    table.cart_keys = False
