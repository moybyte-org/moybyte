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


def start_keyboards(ws, keyboard, ble_keyboard, _census, face=None):
    """The second keyboard attached, and the console's keyboard started.
    `face` is the board's Faces bus (moy_input.gamepad())."""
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
    ble = keyboard if hasattr(keyboard, "apply_mouse") else ble_keyboard
    if ws.usb_input is not None or ble is not None or face is not None:
        ws.pad_watch = PadWatch(ws, ws.usb_input, ble, face)


class PadWatch:
    """The pads that come and go (#26, #83), read once a frame (the board's
    handle_input): the USB host's two (moy_usb.pads(): the sources "usbpad"
    and "usbpad2") and the BLE central's (ble.pads(): "blepad" and
    "blepad2", and the "ble" source, a keyboard's otherwise, for a pad no
    pad source was free for). A pad that comes joins the console's inputs as
    the pad kind (Workstation.input_joined: its focus and its keys show, and
    the play sheet's SAME SCREEN counts it); one that goes is let go
    (input_left), the "ble" source back to the kind the board gave it. A
    frame with no change reads three ints, and while Settings' USB gamepad is
    on, its port (`UsbGamepad.watch`, the status line) three more. On the
    Faces bus (`face`, the CoreS3's) a Keyboard3 in the Gamepad3's place is
    the console's own keyboard, of the T-Deck's kind: its source "kbd" joins
    and the board's "pad" leaves, and back once it is gone. A USB keyboard's
    source "usbhid" joins as keys with its first key, and goes with it: a
    mouse's or a pad's dongle has a keyboard's interface nobody types on
    (moy_usb.keyboards())."""

    SOURCES = ((1, "usbpad"), (2, "usbpad2"), (4, "blepad"), (8, "blepad2"), (16, "ble"))

    KEYS = 32                   # the mask's bit of a Keyboard3
    TYPED = 64                  # and of a USB keyboard that typed

    def __init__(self, ws, usb=None, ble=None, face=None):
        self.ws = ws
        self.usb_pads = usb.pads if usb is not None else None
        self.usb_keyboards = usb.keyboards if usb is not None else None
        self.ble_pads = getattr(ble, "pads", None)
        self.ble_kind = (getattr(ws, "input_kinds", None) or {}).get("ble")
        self.gamepad = getattr(ws, "usb_gamepad", None)
        self.face = face
        self.was = 0

    def __call__(self):
        gp = self.gamepad
        if gp is not None and gp.on and gp.watch():
            self.ws.request_frame()
        m = 0
        if self.usb_pads is not None:
            m = self.usb_pads() | (self.TYPED if self.usb_keyboards() else 0)
        if self.ble_pads is not None:
            m |= self.ble_pads() << 2
        if self.face is not None and self.face.keyboard:
            m |= self.KEYS
        if m != self.was:
            self.changed(self.was, m)
            self.was = m

    def changed(self, was, now):
        ws = self.ws
        for bit, name in self.SOURCES:
            if now & bit and not was & bit:
                ws.input_joined(name, "pad")
            elif was & bit and not now & bit:
                ws.input_left(name, self.ble_kind if name == "ble" else None)
        if (now ^ was) & self.TYPED:
            if now & self.TYPED:
                ws.input_joined("usbhid", "keys")
            else:
                ws.input_left("usbhid")
        if (now ^ was) & self.KEYS:
            if now & self.KEYS:
                ws.input_left("pad")
                ws.input_joined("kbd", "tdeck")
            else:
                ws.input_left("kbd")
                ws.input_joined("pad", "pad")


def start_usb_input(ws, _census):
    """The console's own USB keyboards, mice and pads (#83): the board's USB
    host (native/moy_usb) started with no holder, its HID reports the kernel
    table's "usbhid" source, which the kernel's frame takes. `ws.usb_input`
    is the driver module, or None where the image has no USB host -- the
    lever ABSENT, never off. A host that does not start (the USB drive has
    the port) starts when the drive lets it go. Where the host's port is the
    dev channel's (an S3, `moy_usb.dev_port()`), nothing starts here:
    `ws.usb_gamepad` is Settings' USB gamepad, which runs the host while it
    is on (runtime/system/usb_gamepad.py)."""
    ws.usb_input = None
    ws.pad_watch = None
    try:
        import moy_usb
    except ImportError:
        return
    if not moy_usb.present():
        return
    ws.usb_input = moy_usb
    if moy_usb.dev_port():
        from usb_gamepad import UsbGamepad
        ws.usb_gamepad = UsbGamepad(moy_usb)
        _census("usb gamepad")
        return
    moy_usb.console(True)
    _census("usb input")
