"""Input's provider: the console's input sources and its pointer, constructed
in one place for every console board (docs/history/kernel_survival_2026-10.md section
2 item 1).

`build_desktop` (device/desktop_spine.py) calls `wire_pointer` behind the
splash and `start_keyboards` once the presentation tier is up (a board with
a USB host starts its USB keyboards and mice there too); a board whose
keyboard is a BLE HID one (the P4 desk, the Guition S3) builds its input state
with `ble_keyboard_input`. The table is the kernel's (`moy_input.kernel()`),
the one its drivers write. What is a board's own hardware -- the T-Deck's
keyboard, trackball and GT911 -- is its board module's
(`modules/tdeck_input.py`).
"""

from console import Pointer


# The inputs of a touch board with a BLE HID keyboard, as the hints know them
# (Workstation.use_inputs): touch, in use from boot, and the keyboard's keys.
TOUCH_BLE_INPUTS = (("touch", "touch"), ("ble", "keys"))


def ble_keyboard_input():
    """(inp, keyboard): the kernel's input table and its BLE HID keyboard
    (native/moy_input's central, its bonds in NVS), or None where the board
    takes no BLE. The radio is started by `start_keyboards`, after the
    Workstation's boot allocations."""
    import moy_input
    return moy_input.kernel(), moy_input.ble()


def wire_pointer(inp, inputs, w, h):
    """(touch, pointer): the board's pointer source, built by its `inputs()`,
    and the screen-space pointer it feeds, published on `inp` so a
    touch-driven cart reads it through the api's touch()."""
    touch = inputs()
    pointer = Pointer(w, h)
    inp.pointer = pointer
    return touch, pointer


def picked_keyboard(ble):
    """Has keyboard input on and a Bluetooth keyboard picked in Settings?"""
    try:
        status = ble.settings_status()
    except Exception:  # noqa: BLE001 -- a radio error is no keyboard
        return False
    return bool(status[0]) and status[3] is not None


def start_keyboards(ws, keyboard, ble_keyboard, _census):
    """The second keyboard attached, and the console's keyboard started."""
    if ble_keyboard is not None:
        # A second keyboard beside the physical one (#26). Both write into the
        # same InputState, so the console never asks which one a key came
        # from; Settings finds it because its bt role (BtServer) checks ws.ble_keyboard
        # before ws.keyboard. Its radio starts here only for a keyboard
        # picked in Settings, so that one reconnects from boot; with none
        # picked, Settings starts it when the panel opens.
        ws.ble_keyboard = ble_keyboard
        if picked_keyboard(ble_keyboard):
            try:
                ble_keyboard.start()
            except Exception:  # noqa: BLE001 -- the board's own keyboard still types
                pass
            _census("ble keyboard")
    if keyboard is not None and getattr(keyboard, "start", None) is not None:
        # A BLE keyboard starts its radio only now, after the Workstation's
        # boot allocations; a keyboard that answers from __init__ has no
        # start(). Failure is touch-only, never a boot failure.
        keyboard.start()
        _census("keyboard")
    start_usb_input(ws, _census)


def start_usb_input(ws, _census):
    """The console's own USB keyboards and mice (#10): the board's USB host
    (native/p4/moy_usb) started with no holder, its HID reports the kernel
    table's "usbhid" source, which the kernel's frame takes. `ws.usb_input`
    is the driver module, or None where the image has no USB host -- the
    lever ABSENT, never off. A host that does not start (the USB drive has
    the port) starts when the drive lets it go."""
    ws.usb_input = None
    try:
        import moy_usb
    except ImportError:
        return
    if not moy_usb.present():
        return
    ws.usb_input = moy_usb
    moy_usb.console(True)
    _census("usb input")
