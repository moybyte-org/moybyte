"""Moybyte Guition P4 device backend: the shared console on the Guition
JC8012P4A1C (ESP32-P4 + C6, 10.1" 800x1280 MIPI-DSI, GSL3680 touch).

The Waveshare 7B's backend (#58) on the second ESP32-P4 board, and the port
that moved the P4 silicon tier out of that board's tree (2026-09-06): the DSI
compositor (the kernel's, `native/moy_glass`), the SYSTEM canvas with its PPA
composite hooks (`device/p4_canvas.py`) and the four C modules (`native/p4/`)
are TAKEN,
so what this file owns is exactly what this glass decides --

  * the SYSTEM canvas is 1280x800 LANDSCAPE on portrait-native glass (owner
    call 2026-09-06). The P4's DSI scans the framebuffer continuously, so the
    rotation is the compositor's: the kernel's `moy_glass.RotatedCompositor`
    (`native/moy_glass/moy_present_rot.c`, whose header carries the design;
    the README the measured costs) paints a persistent landscape buffer and
    rotates it onto the panel with the PPA -- the whole frame when chrome
    painted, one rect on a quiet game frame.
  * the touch driver is the GSL3680 (the kernel's, native/moy_input, its
    firmware uploaded at boot from `boards/MOYBYTE_GUITION_P4/gsl_fw_jc8012.c`)
    instead of a GT911.
  * the backlight is GPIO23 active-high (the `MOY_DSI_BL_*` defines
    `moy_glass.backlight` drives), and up is ROTATION below.

Everything else -- the 320x240 GAME canvas, the windowed WM, the BLE keyboard
over the C6, OTA on the internal VFS, the dev channel, the frame loop -- is the
Waveshare's, by import.

Carts live on the TF card when one is in the slot and mounts (FAT32 or exFAT),
and on the INTERNAL flash VFS (the tail of the 16MB chip after the app slots)
when not. The slot is wired like the Waveshare's (SDMMC slot 0 on LDO4);
`device/p4_desktop.py` owns the mount and `device/card_store.py` the choice.
"""

# The seed roster, generated from system_carts/ at build time and PACKED: one
# raw-deflate blob per cart, inflated ONE AT A TIME by `moy_carts.seed_any`.
from carts_data import CARTS_Z as CARTS

GAME_W, GAME_H = 320, 240
FONT_SCALE = 1                     # 1x, the Waveshare's call carried over: this
                                   # 10.1" 800x1280 is ~150 PPI against the 7"
                                   # 1024x600's ~170 -- the same legibility
                                   # class; Settings FONT SIZE persists overrides
PANEL_DIAGONAL_IN = 10.1       # the glass, in inches -- board.toml [panel] is the
                               # authority and tests/test_board_toml.py pins the
                               # two together. It buys the #203 chrome tap-target
                               # floor: at ~150 PPI a 16px bar icon is 2.7mm, so
                               # interactive geometry lays out at scale 2 while
                               # every glyph stays at FONT_SCALE (owner, from the
                               # desk, 2026-09-06: "too tiny", not "too small to read").
# Internal-flash store root, the one a card-less boot uses. NOT "/moybyte/..." --
# a root-level dir named like an importable module SHADOWS the frozen module of
# that name (the Waveshare's hardware-learned rule, 2026-07-08; same MicroPython,
# same rule).
CARTS_ROOT = "/moy/carts"
# The OTA directory (#53) -- a copied image, the pending marker, the C6's
# image: the internal VFS whether or not a card holds the carts, NOT under
# /moy/carts (the store scans that directory). A WiFi firmware update streams
# into the inactive slot and stages nothing here.
OTA_UPDATE_DIR = "/moy/update"


# Which way is up: 270 counter-clockwise (the PPA's convention); 90 turns the
# desk the other way, live as `py comp.set_angle(90)`.
ROTATION = 270


def P4Compositor():
    """The kernel's rotated DSI compositor over this glass: the landscape desk
    rotated onto the portrait panel on the PPA, dark until the first composed
    frame."""
    import moy_dsi
    import moy_glass
    import moy_ppa
    return moy_glass.RotatedCompositor(moy_dsi, moy_ppa, angle=ROTATION)


def run_touch_calibrate():
    """Touch calibration aid: corner + center targets on the glass, every
    GSL3680 sample printed to serial as raw + mapped coords + the live knob
    state. Run it from the REPL (Ctrl-C out of the desktop first):

        import moy_runtime; moy_runtime.run_touch_calibrate()

    Tap each numbered box; read which box the MAPPED coords land in. The knobs
    are live attributes on the kernel's touch driver -- `py touch.raw_x0 = 12`
    over the dev channel, or on the REPL's driver -- and once mapped == tapped
    everywhere, bake the winners into mpconfigboard.h's MOY_INPUT_TOUCH_*. The
    body is `device/p4_desktop.run_touch_calibrate`, shared with the
    Waveshare."""
    from moy_glass import backlight as set_backlight
    from moy_input import touch as Touch
    from p4_desktop import run_touch_calibrate as _calibrate

    _calibrate("Moybyte Guition P4", P4Compositor, set_backlight, Touch,
               lambda touch: "swap=%s flip_x=%s flip_y=%s"
               % (touch.swap_xy, touch.flip_x, touch.flip_y))


def run_ppa_smoke(scale=2, iters=60):
    """A/B the PPA vs the CPU composite on this board's glass -- the body is
    device/p4_canvas.run_ppa_smoke (one copy for both P4 boards); this hands
    it the compositor and the backlight. Ctrl-C the desktop first, then:

        import moy_runtime; moy_runtime.run_ppa_smoke()
    """
    from moy_glass import backlight as set_backlight
    from p4_canvas import run_ppa_smoke as _smoke
    _smoke(P4Compositor(), set_backlight, scale=scale, iters=iters,
           game_w=GAME_W, game_h=GAME_H)


# Idle screen blank (#58): milliseconds of NO INPUT before the panel goes dark,
# so the board can sit plugged in for days without a lit screen. 0 disables it.
# Overridable before boot (`import moy_runtime; moy_runtime.POWER_SAVE_MS = ...`)
# and at runtime over the serial `power` command.
#
# This is a DARK SCREEN, not a suspend, and deliberately so: the loop keeps
# running, a cart mid-run keeps ticking, and the serial dev channel stays live,
# because the on-glass harness (#156) has to reach a board that has been idle
# for hours.
POWER_SAVE_MS = 300000          # 5 minutes
# A layer's in-place shift (DeviceCanvas.LAYER_SHIFT_COST, measured in #58):
# the CPU's copy through PSRAM, about what its rows cost to draw. The 2D-DMA
# (moy_ppa.shift_in) mostly refuses it here: the previous frame's rotate
# holds the engine when a frame's shift comes.
LAYER_SHIFT_COST = 900
# No SLIDE_MS (DeviceCanvas.SLIDE_MS): a screen switch cuts here, where the
# slide's frames, rotated onto the portrait glass, came too few to read as
# one (2026-12-06).


def run_desktop(fps_cap=60):
    """Boot the shared console on the Guition P4: launcher-as-desktop under
    WindowedWM, 1280x800 landscape rotated onto the portrait glass, GSL3680
    touch as the pointer, a BLE HID keyboard over the companion C6, and carts
    on the TF card when one mounts, internal flash when not. Ctrl-C over the
    USB-Serial/JTAG REPL interrupts the loop.

    The BODY is `device/p4_desktop.py`, shared with the Waveshare (2026-09-09):
    two P4 boards running the same console over the same silicon tier had two
    copies of it, differing in fifty lines of which all but five were this
    board's name in a print string. What is left here is what this glass
    decides -- its compositor, its touch, its constants."""
    from moy_glass import backlight as set_backlight
    from moy_input import touch as Touch
    from p4_desktop import run_desktop as _run_desktop

    return _run_desktop(
        name="Moybyte Guition P4", link_id="guition_p4",
        compositor=P4Compositor, set_backlight=set_backlight, touch_cls=Touch,
        font_scale=FONT_SCALE, panel_diagonal_in=PANEL_DIAGONAL_IN, seed_carts=CARTS,
        store_root=CARTS_ROOT, ota_dir=OTA_UPDATE_DIR,
        power_save_ms=POWER_SAVE_MS, game_wh=(GAME_W, GAME_H), fps_cap=fps_cap,
        layer_shift_cost=LAYER_SHIFT_COST)
