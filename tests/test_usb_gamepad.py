"""Settings' USB gamepad (runtime/system/usb_gamepad.py): the USB host on a
port that is the board's dev channel (native/moy_usb/moy_usb.h, THE DEV
CHANNEL'S PORT -- the S3 handhelds), on the host's stand-in bus told so.

  * the machine: nothing runs until the console turns its input on; a
    process's open is refused; off stops the host (on a board, the PHY back
    to USB-Serial/JTAG), and the pad on it leaves with it;
  * the mode and its Settings toggle: on and off through the registry's
    setter, never kept, refused by the USB drive while on, and the boot's
    wiring making the mode instead of starting the host;
  * the declarations it stands on: every board that takes the module, and
    the CoreS3's 5 V switch never driven while the port has power.
"""
import sys
import types
from pathlib import Path

import pytest

from runtime import moy_input as mi
from runtime import moy_usb as N
from runtime import usb_drive
from runtime import usb_gamepad
from runtime.host import usb_sim

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "gamepads"
HID = 1


@pytest.fixture
def dev_port():
    usb_sim.install()
    N.sim_dev_port(True)
    mi.kernel()
    yield
    N.console(False)
    usb_sim.remove()


def _plug_micro(addr=3):
    usb_sim.plug(addr, HID, 0, 0x2DC8, 0x9020, "8BitDo Micro")
    return N.sim_hid(addr, 0, 0, (FIX / "8bitdo_micro_dinput_usb.bin").read_bytes())


def test_the_dev_channels_port_runs_nothing_until_the_console_turns_it_on(dev_port):
    assert N.dev_port() and not N.console_on()
    assert N.open(7) == -16                         # a process: EBUSY, the console's alone
    assert N.owner() == 0 and not N.console_on()
    assert N.console(True) == 0 and N.console_on()
    assert N.open(7) == -16                         # still the console's while on
    assert _plug_micro() and N.pads() == 1
    assert N.console(False) == 0
    assert not N.console_on()                       # the host stopped: the PHY handed back
    assert N.pads() == 0                            # its pad left with it
    assert N.count() == 0


def test_a_port_that_is_not_the_dev_channel_keeps_its_host_when_the_input_goes_off():
    usb_sim.install()
    try:
        mi.kernel()
        assert not N.dev_port()
        assert N.console(True) == 0 and N.console(False) == 0
        assert N.console_on() is False              # the input's off ...
        assert N.open(7) == 0                       # ... a process still gets the host
        N.close(7)
    finally:
        usb_sim.remove()
    assert not N.dev_port()                         # reset puts the stand-in back


def test_the_stand_in_has_no_power_switch():
    assert N.vbus() is None


class _Ws:
    def __init__(self, lever):
        self.usb_gamepad = usb_gamepad.UsbGamepad(lever)
        self.usb_pad = False
        self.frames = 0
        self.frame_state = types.SimpleNamespace(dirty=False)

    def request_frame(self):
        self.frames += 1


def test_the_mode_turns_the_host_on_and_gives_the_port_back(dev_port):
    ws = _Ws(N)
    mode = ws.usb_gamepad
    assert mode.set(ws, True) is True and mode.on and N.console_on()
    assert mode.set(ws, True) is True               # on again is on
    assert mode.power() is None                     # no switch on the stand-in
    assert mode.set(ws, False) is False and not mode.on and not N.console_on()


def test_a_host_that_does_not_start_leaves_the_mode_off():
    calls = []

    class Lever:
        def console(self, on):
            calls.append(on)
            return -19 if on else 0

    ws = _Ws(Lever())
    assert ws.usb_gamepad.turn_on(ws) is False
    assert not ws.usb_gamepad.on and ws.usb_gamepad.why == usb_gamepad.FAILED
    assert calls == [True, False]                   # the half-start taken down


def test_the_toggle_is_the_registrys_and_never_kept(dev_port):
    from runtime.console_settings import SettingsToggles
    from runtime.settings_layer import SETTINGS_TOGGLES
    entry = [t for t in SETTINGS_TOGGLES if t[0] == "usb_pad"]
    assert entry and entry[0][2] is False           # off by default
    gate = entry[0][4]
    ws = _Ws(N)
    written = []
    ws.system = types.SimpleNamespace(set=lambda k, v: written.append(k))
    assert gate(ws) and not gate(types.SimpleNamespace(usb_gamepad=None))
    toggles = SettingsToggles.__new__(SettingsToggles)
    toggles.ws = ws
    toggles.set_usb_pad(True)
    assert ws.usb_pad is True and N.console_on()
    toggles.set_usb_pad(False)
    assert ws.usb_pad is False and not N.console_on()
    assert written == []                            # a start is always off
    ws.usb_gamepad = None
    toggles.set_usb_pad(True)
    assert ws.usb_pad is False                      # no mode: the honest answer


def test_the_toggle_sits_in_general_under_the_usb_drive():
    from runtime import settings_rows
    assert settings_rows.GENERAL[0] == "usb_pad"
    src = (ROOT / "runtime" / "system" / "settings_rows.py").read_text()
    body = src[src.index('ui.link("usb_drive"'):]
    assert body.index("in GENERAL") < body.index('with ui.group(NAME_NO_KEYBOARD')


def test_the_drive_refuses_while_the_gamepad_has_the_port():
    drive = usb_drive.UsbDrive(None, lambda: None, lambda: None, lambda: True, dev_channel=True)
    ws = types.SimpleNamespace(usb_pad=True, procs=None)
    assert drive.refusal(ws) == usb_drive.PAD_ON
    ws.usb_pad = False
    assert drive.refusal(ws) is None


def _wire_input(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "device"))
    monkeypatch.syspath_prepend(str(ROOT / "runtime" / "system"))
    monkeypatch.setitem(sys.modules, "console", types.SimpleNamespace(Pointer=None))
    monkeypatch.delitem(sys.modules, "wire_input", raising=False)
    import wire_input
    return wire_input


def test_the_boot_makes_the_mode_on_a_dev_port_and_starts_nothing(dev_port, monkeypatch):
    wire_input = _wire_input(monkeypatch)
    monkeypatch.setitem(sys.modules, "moy_usb", N)
    ws = types.SimpleNamespace(input_kinds=None, usb_gamepad=None)
    seen = []
    wire_input.start_keyboards(ws, None, None, seen.append)
    assert ws.usb_gamepad is not None and ws.usb_input is N
    assert not N.console_on()                       # the dev channel stays
    assert isinstance(ws.pad_watch, wire_input.PadWatch)
    assert "usb gamepad" in seen and "usb input" not in seen


def test_the_s3_handhelds_take_the_host_and_the_guition_s3_waits_for_its_battery():
    import tools.board_config as bc
    fw = ROOT / "firmware"
    for board in ("lilygo_t_deck_plus_mainline", "m5stack_cores3_se"):
        assert "moy_usb" in bc.native_takes(fw / board), board
    assert "moy_usb" in bc.native_denials(fw / "guition_jc3248w535")


def test_the_cores3_never_drives_the_port_while_it_has_power():
    """moy_board_usb_vbus reads the AXP2101's VBUS-good bit before it sets
    USB_OTG_EN, which also cuts the port from the AXP2101's input, and the
    bring-up clears USB_OTG_EN whatever the expander kept through a reset."""
    src = (ROOT / "firmware" / "m5stack_cores3_se" / "native" / "moy_cores3"
           / "modmoy_cores3.c").read_text()
    body = src[src.index("int moy_board_usb_vbus(int on)"):]
    body = body[:body.index("\n}\n")]
    assert body.index("st & 0x20") < body.index("AW_P0_USB_OTG, 0)")
    up = src[src.index("esp_err_t moy_lcd_board_up(void)"):]
    assert "AW_P0_AMP, AW_P0_USB_OTG);" in up[:up.index("\n}\n")]
