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

        def vbus(self):
            return False

    ws = _Ws(Lever())
    assert ws.usb_gamepad.turn_on(ws) is False
    assert not ws.usb_gamepad.on and ws.usb_gamepad.why == usb_gamepad.FAILED
    assert ws.usb_gamepad.word == usb_gamepad.FAILED  # the status line says so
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


# -- the status line under the switch ------------------------------------------

def _log_tail(n=4):
    import moy_log
    return [r[4] for r in moy_log.read(0, 4096)][-n:]


def test_the_status_line_says_what_the_port_holds(dev_port):
    ws = _Ws(N)
    mode = ws.usb_gamepad
    assert mode.word == usb_gamepad.NO_POWER        # the stand-in has no switch, as the T-Deck
    mode.set(ws, True)
    assert mode.word == usb_gamepad.NOTHING_UNPOWERED
    assert mode.watch() is False                    # nothing moved, nothing read twice
    usb_sim.plug(3, HID, 0, 0x2DC8, 0x9020, "8BitDo Micro")
    assert mode.watch() and mode.word == "Not a pad (2DC8:9020)"   # its map not read yet
    N.sim_hid(3, 0, 0, (FIX / "8bitdo_micro_dinput_usb.bin").read_bytes())
    assert mode.watch() and mode.word == usb_gamepad.PAD
    assert "usb gamepad: Pad ready (pads 1, devices 1, bus 1, 2dc8:9020" in _log_tail(1)[0]
    usb_sim.unplug(3)
    assert mode.watch() and mode.word == usb_gamepad.NOTHING_UNPOWERED
    mode.set(ws, False)
    assert mode.word == usb_gamepad.NO_POWER


class _Port:
    """A port as the board's driver answers it: `devs` the table's rows
    (addr, cls, kind, iface_class, vid, pid, name), `hubs` what the bus
    holds beyond them, `power` its 5 V."""

    def __init__(self, devs=(), hubs=0, pads=0, power=True):
        self.devs, self.hubs, self._pads, self.power = list(devs), hubs, pads, power

    def console(self, on):
        return 0

    def vbus(self):
        return self.power

    def pads(self):
        return self._pads

    def count(self):
        return len(self.devs)

    def bus(self):
        return len(self.devs) + self.hubs

    def device(self, i):
        return self.devs[i] if i < len(self.devs) else None


def _word(port):
    ws = _Ws(port)
    ws.usb_gamepad.set(ws, True)
    return ws.usb_gamepad.word


def test_the_status_line_tells_a_hub_an_xbox_mode_pad_and_a_keyboard_apart():
    assert _word(_Port()) == usb_gamepad.NOTHING
    assert _word(_Port(hubs=1)) == usb_gamepad.HUB
    xinput = (2, 0, 0, 0xFF, 0x2DC8, 0x3106, "8BitDo")
    assert _word(_Port([xinput], hubs=1)) == usb_gamepad.XINPUT
    assert _word(_Port([(2, HID, 1, 3, 1, 2, "Keys")])) == usb_gamepad.KEYBOARD
    assert _word(_Port([(2, HID, 0, 3, 1, 2, "")] * 2, pads=3)) == "2 pads ready"
    board = _Ws(_Port(power=False))
    assert board.usb_gamepad.word == ""             # a board with a switch says nothing while off


def test_settings_shows_the_status_line_under_the_switch(dev_port, tmp_path):
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.usb_gamepad = usb_gamepad.UsbGamepad(N)
    ws.open_settings()
    import settings_rows
    assert settings_rows.s.has_usb_pad and settings_rows.s.usb_pad_said
    assert settings_rows.s.usb_pad_word == usb_gamepad.NO_POWER


# The boards whose USB host has a port a user plugs into: the two P4s with a
# host socket and the S3 handhelds' USB-C (the Elecrow P4's host is not routed).
HOST_PORTS = ("esp32_p4_wifi6_touch_lcd_7b", "guition_jc8012p4a1c",
              "lilygo_t_deck_plus_mainline", "m5stack_cores3_se")


def test_every_board_with_a_usb_host_port_takes_a_hub():
    """CONFIG_USB_HOST_HUBS_SUPPORTED where a user plugs in: a powered hub
    is how a pad is powered where the port gives none (the T-Deck)."""
    import tools.board_config as bc
    for name in HOST_PORTS:
        fw = ROOT / "firmware" / name
        assert "moy_usb" in bc.native_takes(fw), name
        cfg = "".join(p.read_text() for p in fw.glob("boards/*/sdkconfig.board"))
        assert "CONFIG_USB_HOST_HUBS_SUPPORTED=y" in cfg, name
