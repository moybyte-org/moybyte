"""Settings' USB gamepad (docs/controllers.md, By cable): a pad on the USB
port of a board whose port is also its dev channel (the S3 handhelds, the
T-Deck and the CoreS3), read exactly as the P4s read theirs.

The board's driver (`lever`, the module `moy_usb`) runs its host only while
the console's input is on there (native/moy_usb/moy_usb.h, THE DEV CHANNEL'S
PORT): turning the mode on hands the PHY from USB-Serial/JTAG to the OTG
controller as a host, and the board's 5 V switch powers the port where it
has one and nothing outside already does (`power()`); turning it off stops
the host and hands the PHY back, so the serial console and the flasher
return. A restart hands it back too, and the mode starts off: it is never
kept. A pad that comes is the console's pad input from there
(`wire_input.PadWatch`).

It and the USB drive (runtime/system/usb_drive.py) take the same port, so
the drive refuses while the mode is on (`UsbDrive.refusal`), and the drive's
page holds the screen while the drive is on.

A board whose port is not its dev channel (the P4s) runs its host from the
start and has no `ws.usb_gamepad` (None): the row is absent.

THE STATUS LINE (`word`, Settings' row under the switch): what the port
holds while the mode is on, read once a frame by `watch` (PadWatch): a pad,
a device that is not one, a hub with no pad on it (ESP-IDF's hub driver
keeps a hub from the table, so it is `moy_usb.bus()` beyond `count()`), or
nothing. Each change is a line of the OS log (Settings, System log), which
outlives the mode that took the serial console. A board with no switch
on its port's 5 V (the T-Deck) says so while the mode is off.
"""

try:
    import moy_log as _L
except ImportError:  # pragma: no cover -- an image without the kernel
    _L = None

FAILED = "USB didn't start"
NO_POWER = "Needs a powered OTG adapter or hub"
NOTHING = "No device"
NOTHING_UNPOWERED = "No device: the port has no power"
HUB = "A hub, no pad on it"
XINPUT = "Not a pad: switch it to D-input"
NOT_PAD = "Not a pad (%04X:%04X)"
KEYBOARD = "Keyboard ready"
MOUSE = "Mouse ready"
PAD = "Pad ready"
PADS = "%d pads ready"

VENDOR = 0xFF                   # a vendor interface: a pad's Xbox (XInput) mode


class UsbGamepad(object):
    """The mode over `lever` (the module `moy_usb`)."""

    def __init__(self, lever):
        self.lever = lever
        self.on = False
        self.why = None             # the last refusal
        self.seen = None            # (pads, devices, bus) when `word` was made
        self.word = self.idle_word()

    def set(self, ws, on):
        """The mode to `on`: whether it is on after."""
        if on:
            return self.turn_on(ws)
        self.turn_off(ws)
        return False

    def turn_on(self, ws):
        if self.on:
            return True
        if self.lever.console(True) != 0:
            self.lever.console(False)
            self.why = FAILED
            self.word = FAILED
            return False
        self.on = True
        self.why = None
        self.seen = None
        self.watch()
        ws.request_frame()
        return True

    def turn_off(self, ws):
        if not self.on:
            return
        self.lever.console(False)
        self.on = False
        self.word = self.idle_word()
        ws.request_frame()

    def idle_word(self):
        """The status line while the mode is off: why it did not start, or
        that the port cannot power a pad, else none."""
        if self.why is not None:
            return self.why
        return NO_POWER if self.power() is None else ""

    def watch(self):
        """Read the port (each frame while the mode is on): True where the
        status line changed."""
        lever = self.lever
        seen = (lever.pads(), lever.count(), lever.bus())
        if seen == self.seen:
            return False
        self.seen = seen
        pads, n, bus = seen
        word = self.read(pads, n, bus)
        if _L is not None:
            dev = lever.device(0) if n else None
            _L.write(_L.INFO, None, "usb gamepad: %s (pads %d, devices %d, bus %d%s)"
                     % (word, pads, n, bus, "" if dev is None else
                        ", %04x:%04x class %d kind %d if %d" % (dev[4], dev[5], dev[1], dev[2], dev[3])))
        changed = word != self.word
        self.word = word
        return changed

    def read(self, pads, n, bus):
        k = (pads & 1) + (pads >> 1 & 1)
        if k:
            return PAD if k == 1 else PADS % k
        for i in range(n):
            d = self.lever.device(i)
            if d is None:
                continue
            if d[2] == 1:
                return KEYBOARD
            if d[2] == 2:
                return MOUSE
            if d[3] == VENDOR:
                return XINPUT
            return NOT_PAD % (d[4], d[5])
        if bus > n:
            return HUB
        return NOTHING_UNPOWERED if self.power() is None else NOTHING

    def power(self):
        """The port's 5 V: True the board drives it, False it does not, None
        where the board has no switch (a pad there needs a powered adapter)."""
        return self.lever.vbus()
