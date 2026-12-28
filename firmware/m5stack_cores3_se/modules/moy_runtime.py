"""Moybyte CoreS3 SE device backend: the shared console on the M5Stack CoreS3 SE
with the Faces Bottom3 and the Faces Gamepad3 or Keyboard3.

The T-Deck's tier (320x240, one canvas, its panel pushed by the shared
native/moy_lcd) with a gamepad for its keys: the shared spine
(`device/desktop_spine.py`) owns the boot, the services and the hand-over to
the kernel's frame loop; what is here is this board's hardware. The rails,
the panel's reset and its light are native/moy_cores3's C, which moy_lcd's
bring-up calls; the faces and the FT6336U are the kernel's input drivers;
the card shares the panel's SPI2, so the store is `device/bus_store.py`'s, the
T-Deck's.
"""

from mem_census import mark as _census
from desktop_spine import build_desktop, CARTS_ROOT, OTA_UPDATE_DIR
from bus_store import BusStore
from carts_data import CARTS_Z as CARTS
from device_canvas import SystemCanvas
from board_values import BOARD          # this board's id, its board.toml's

_census("imports")

# The inputs as the hints know them (Workstation.use_inputs): the Gamepad3
# writes "pad", in use from boot; the FT6336U is touch, under which the hints
# keep the pad's keys; a paired BLE keyboard is a desk keyboard. A Keyboard3
# in the Gamepad3's place writes "kbd" and is a T-Deck's (wire_input.PadWatch).
INPUT_KINDS = (("pad", "pad"), ("touch", "touch"), ("ble", "keys"))


class CoreS3Input:
    """Every input source on this board, the kernel's drivers: the face
    and the BLE HID keyboard at once, the touch behind the splash. The BLE
    keyboard is a second keyboard beside the face, as on the T-Deck: its
    radio starts at boot only for a keyboard picked in Settings
    (wire_input.start_keyboards), so a CoreS3 with none keeps the BLE
    stack's internal SRAM for what starts mid-run."""

    def __init__(self):
        import moy_input
        self.face = moy_input.gamepad()
        self.ble_keyboard = moy_input.ble()
        self.touch = None

    def build(self, w, h):
        """The FT6336U, mapped onto the w x h system canvas."""
        import moy_input
        self.touch = moy_input.touch(w, h)
        return self.touch


def run_desktop(fps_cap=60):
    """Boot the shared console: launcher + carts, the face and the touch,
    carts on the card or internal flash, the clock from the BM8563."""
    import moy_cores3
    import moy_glass
    import moy_input
    import moy_lcd
    from battery import PmicBattery

    comp = moy_glass.BandedCompositor(moy_lcd, nfbs=2)
    # The layer copy by the GDMA: moy_lcd's panel DMA reads internal SRAM alone.
    canvas = SystemCanvas(comp, layer_copy_async=True)
    _census("panel")
    # The clock chip holds the time across power-off; NTP answers go back to it.
    if not moy_cores3.clock_restore():
        print("Moybyte CoreS3: the clock chip has no time")

    inp = moy_input.kernel()
    pads = CoreS3Input()
    store = BusStore(comp, CARTS, CARTS_ROOT, OTA_UPDATE_DIR)

    def _before_slim(ws):
        ws.with_sd = store.session
        store.ws = ws

    d = build_desktop("Moybyte CoreS3", BOARD, comp, canvas, comp.set_backlight, inp,
                      inputs=lambda: pads.build(canvas.w, canvas.h),
                      keyboard=None, ble_keyboard=pads.ble_keyboard, face=pads.face,
                      load_carts=store.load, with_sd=store.session,
                      before_slim=_before_slim,
                      input_kinds=INPUT_KINDS, fps_cap=fps_cap, pad_top=True)
    d.ws.battery = PmicBattery(moy_cores3.pmic)
    return d.run(kick_at_tail=True)
