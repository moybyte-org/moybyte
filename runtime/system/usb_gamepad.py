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
"""

FAILED = "USB didn't start"


class UsbGamepad(object):
    """The mode over `lever` (the module `moy_usb`)."""

    def __init__(self, lever):
        self.lever = lever
        self.on = False
        self.why = None             # the last refusal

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
            return False
        self.on = True
        self.why = None
        ws.request_frame()
        return True

    def turn_off(self, ws):
        if not self.on:
            return
        self.lever.console(False)
        self.on = False
        ws.request_frame()

    def power(self):
        """The port's 5 V: True the board drives it, False it does not, None
        where the board has no switch (a pad there needs a powered adapter)."""
        return self.lever.vbus()
