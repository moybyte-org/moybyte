"""Capability-gated Bluetooth Settings panel (P4): the paired devices, each
with its page (Connect, Forget), and the ones a scan found."""

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class FakeBluetoothKeyboard:
    settings_capable = True

    def __init__(self):
        self.enabled = True
        self.state = "choose"
        self.name = "Pocket Keys"
        self.preferred = (0, b"\x01\x02\x03\x04\x05\x06")
        self.error = None
        self.rows = [
            (self.preferred, "Pocket Keys", -36, True, False),
            ((1, b"\x11\x12\x13\x14\x15\x16"), "Tiny Board", -51,
             False, False),
        ]
        self.calls = []

    def settings_status(self):
        return self.enabled, self.state, self.name, self.preferred, self.error

    def set_game_mode(self, _on):
        return

    def pairing_page(self, _on):
        return

    def settings_devices(self):
        return tuple(self.rows)

    def set_enabled(self, on):
        self.enabled = bool(on)
        self.state = "idle" if self.enabled else "disabled"
        self.calls.append(("enabled", self.enabled))
        return self.enabled

    def discover_devices(self):
        self.state = "scanning"
        self.calls.append(("scan",))
        return True

    def connect_device(self, address):
        self.preferred = address
        self.name = next(row[1] for row in self.rows if row[0] == address)
        self.state = "connecting"
        self.calls.append(("connect", address))
        return True

    def forget_device(self, address):
        self.rows = [r for r in self.rows if r[0] != address]
        self.calls.append(("forget", address))
        return True


def _ws(tmp_path):
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"),
                                    sys_size=(1024, 600), font_scale=1,
                                    windowed=True)
    ws.keyboard = FakeBluetoothKeyboard()
    ws.open_settings()
    return ws


def test_bluetooth_row_is_capability_gated(tmp_path):
    from runtime import host_app
    ordinary = host_app.build_workstation(str(tmp_path / "ordinary"))
    assert "bluetooth" not in [row[0] for row in ordinary.settings_layer._settings_rows()]

    ws = _ws(tmp_path)
    rows = ws.settings_layer._settings_rows()
    keys = [row[0] for row in rows]
    assert keys[:3] == ["wifi", "bluetooth", "appearance"]
    assert rows[1][1:] == ("BLUETOOTH", "bluetooth")


def test_the_picker_is_a_page_the_keys_walk(tmp_path):
    """The panel's page: the input switch first, then the paired devices,
    then each one found, then Scan; the keys walk it and A uses the focused
    device."""
    from runtime import host_app
    ws = _ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    sl = ws.settings_layer
    svc = ws.keyboard
    sl.open_page("bt")
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert sl.bt_msg == "Pick a device."
    for want in ("bp0/bt_device", "bt1/bt_use"):
        drv.press("down")
        drv.frame(1 / 30)
        drv.frame(1 / 30)
        assert sl._sub.focused() == want
    drv.press("a")
    drv.frame(1 / 30)
    assert svc.calls[-1] == ("connect", svc.rows[1][0])
    drv.press("b")
    drv.frame(1 / 30)
    assert not sl.showing("bt"), "B backs out to the rows"


def test_picker_actions_toggle_scan_select_save_and_forget(tmp_path):
    ws = _ws(tmp_path)
    sl = ws.settings_layer
    svc = ws.keyboard
    sl.open_page("bt")

    sl._bt_action("toggle")
    assert svc.calls[-1] == ("enabled", False)
    sl._bt_action("toggle")
    assert svc.calls[-1] == ("enabled", True)
    sl._bt_action("scan")
    assert svc.calls[-1] == ("scan",)
    sl.bt_sel = 1
    sl._bt_action("connect")
    assert svc.calls[-1] == ("connect", svc.rows[1][0])
    assert svc.preferred == svc.rows[1][0]
    assert sl.bt_msg == "Connecting and saving..."
    forgotten = svc.rows[0][0]
    sl._bt_action("forget", forgotten)
    assert svc.calls[-1] == ("forget", forgotten)
    assert [d[0] for d in sl.bt_devices] == [svc.rows[0][0]]


def test_a_first_keyboard_is_picked_by_touch_alone(tmp_path):
    """A touch board with nothing picked connects no keyboard on its own
    (moy_hid.h's RECONNECT): the panel says to scan, and Scan, then a tap on
    a keyboard found, picks it -- no key pressed anywhere."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"),
                                    sys_size=(1024, 600), font_scale=2,
                                    windowed=False)
    svc = ws.keyboard = FakeBluetoothKeyboard()
    found = svc.rows
    svc.rows, svc.preferred, svc.name = [], None, None
    ws.open_settings()
    drv = host_app.ConsoleDriver(ws)
    sl = ws.settings_layer

    def tap(host, id):
        drv.frame(1 / 30)
        x, y, w, h = host.box(id)
        drv.click(x + w // 2, y + h // 2)
        drv.frame(1 / 30)
        drv.frame(1 / 30)

    tap(sl._host, "bluetooth")
    assert sl.showing("bt") and sl.bt_msg == "Scan, then pick a device."
    tap(sl._sub, "bt_scan")
    assert svc.calls[-1] == ("scan",)
    svc.rows, svc.state = found, "choose"       # the picker's scan heard two
    tap(sl._sub, "bt1/bt_use")
    assert svc.calls[-1] == ("connect", found[1][0])
    assert sl.bt_msg == "Connecting and saving..."


def test_a_chosen_paired_device_connects_and_forgets(tmp_path):
    """Choosing a paired device shows its group, focus on it: Connect while
    it has no link, and Forget this device, which forgets that one alone."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"),
                                    sys_size=(1024, 600), font_scale=2,
                                    windowed=False)
    svc = ws.keyboard = FakeBluetoothKeyboard()
    pad = ((1, b"\x21\x22\x23\x24\x25\x26"), "Pad", -127, True, True)
    svc.rows = [svc.rows[0], pad, svc.rows[1]]
    ws.open_settings()
    drv = host_app.ConsoleDriver(ws)
    sl = ws.settings_layer

    def tap(host, id):
        drv.frame(1 / 30)
        x, y, w, h = host.box(id)
        drv.click(x + w // 2, y + h // 2)
        drv.frame(1 / 30)
        drv.frame(1 / 30)

    tap(sl._host, "bluetooth")
    assert sl._sub.box("bt_forget") is None       # nothing chosen: no Forget
    def press(key):
        drv.press(key)
        drv.frame(1 / 30)
        drv.frame(1 / 30)

    tap(sl._sub, "bp0/bt_device")
    drv.frame(1 / 30)                             # focus lands the frame after it is asked
    assert sl._sub.focused() == "bt_connect"      # the chosen one's group
    press("a")
    assert svc.calls[-1] == ("connect", svc.rows[0][0])
    press("down")
    assert sl._sub.focused() == "bt_forget"
    press("a")
    assert svc.calls[-1] == ("forget", (0, b"\x01\x02\x03\x04\x05\x06"))
    assert sl.showing("bt") and sl._sub.box("bt_forget") is None
    tap(sl._sub, "bp0/bt_device")                 # the pad, online: no Connect
    drv.frame(1 / 30)
    assert sl.bt_devices[sl.bt_sel][1] == "Pad"
    assert sl._sub.box("bt_connect") is None and sl._sub.box("bt_forget") is not None
