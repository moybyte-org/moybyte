"""Moybyte Guition JC3248W535 device backend (#202): the shared console on the
board the port kit was built for.

The first FULLSCREEN-tier board where the system canvas is not the game
canvas: the system surface is the PORTRAIT 320x480 glass, held upright as a
handheld (the panel's own orientation, which moy_axs ships straight), or
480x320 LANDSCAPE where Settings' Screen turned it at the start (the size is
moy_axs's, the kernel's screen this start; the #39 responsive layouts run at
native res exactly as they do in a P4 window), and the game stays a fixed
320x240 DeviceCanvas that `wm.FullscreenStackWM`'s composite_game puts 1:1
in the top half with the touch pad under it, or centred when turned --
the seam the P4 runs windowed, run fullscreen for the first time, with no new
code on this side of it: the base `SystemCanvas` already carries
blit_game/blit_cover, the WM already computes the viewport, and this file
only constructs the pieces.

Input is the P4's shape (touch-only, no input task, no keyboard modes),
the panel is this board's own (`moy_glass.BandedCompositor` over
`moy_axs`), the store is a TF card when one is in the slot and internal flash
when not. Everything else -- the boot order, the service set, the frame loop
-- is the shared spine (`device/desktop_spine.py`).
"""

from mem_census import mark as _census
from card_store import carts_loader
from desktop_spine import (build_desktop, bt_command, CARTS_ROOT, OTA_UPDATE_DIR,
                           SD_CARTS_ROOT)
from wire_input import TOUCH_BLE_INPUTS
# The seed roster, generated from system_carts/ at build time and PACKED
# (2026-08-30): one raw-deflate blob per cart, inflated ONE AT A TIME by
# `moy_carts.seed_any`, which reads the roster's form rather than being told.
# Named CARTS because that is what it is to everything downstream -- the
# compression is a storage detail of this one import.
from carts_data import CARTS_Z as CARTS
from device_canvas import SystemCanvas
# This board's board.toml constants: its id and its glass, whose diagonal buys
# the #203 chrome tap-target floor (at ~165 PPI a 16px bar icon is 2.5mm, so
# interactive geometry lays out at scale 2 while every glyph stays at
# FONT_SCALE).
from board_values import BOARD, PANEL_DIAGONAL_IN

_census("imports")

GAME_W, GAME_H = 320, 240
FONT_SCALE = 1                 # 2x was BUILT AND REVERTED on owner verdict
                               # (2026-08-19, same day): text at 1x reads fine on
                               # this glass and 2x "looks bad" -- the real problem
                               # is TAP TARGETS, and PANEL_DIAGONAL_IN is the
                               # lever that answers them. Do not re-flip this
                               # constant to solve tap size.

# A TF card, when present, IS the cart store (the T-Deck model -- removable,
# kid-swappable carts) at the spine's SD_CARTS_ROOT; no card, an unreadable one
# or a store that cannot be seeded there all degrade to the internal-flash root
# (the spine's CARTS_ROOT), exactly the store this board shipped with. The mount
# is `device/card_store.py`'s, once at boot; what is this board's is how the
# card is CONSTRUCTED. The slot is on its OWN SPI3 pins (community map, verified
# on this glass), nothing shared with the panel's QSPI on SPI2, so none of the
# T-Deck's bus-sharing machinery applies: `tf_card` opens the bus once and
# mounts the store's card volume over it. The OTA directory and the BLE bond
# store stay on the INTERNAL VFS (device identity, not cart data).


def tf_card():
    """The TF card on SPI3, as the store's own volume (native/moy_store's
    card over moy_sd): `moy_sd.up()` initialises the bus once, from the
    board.toml `spi3` row, and never tears it down -- native/moy_sd's C, which
    the kernel's recovery floor calls with no VM -- so the store's FATFS
    outlives anything the VM frees."""
    import moy_sd
    import moy_store
    return moy_store.card(moy_sd.up())


def run_desktop(fps_cap=60):
    """Boot the shared console: launcher + carts under FullscreenStackWM,
    AXS15231 touch as the pointer, a BLE HID keyboard on the S3's own radio,
    carts on the card or internal flash. The REPL stays alive under the
    desktop (#201's console arrangement), so Ctrl-C interrupts and the dev
    channel takes complete lines."""
    import moy_axs
    import moy_glass
    from guition_input import make_input, make_touch

    # The kernel's banded compositor over moy_axs's transport: the bands
    # ship a portrait frame straight or turn a landscape one, and the game
    # window ships the game rect alone (moy_axs's notes).
    comp = moy_glass.BandedCompositor(moy_axs, nfbs=2)
    set_backlight = comp.set_backlight
    gfx = comp.gfx()
    print("Moybyte Guition display up (%dx%d, gfx=%s)"
          % (comp.size()[0], comp.size()[1], "native" if gfx else "NONE"))
    # The layer copy by GDMA, as on the T-Deck: this panel's DMA reads internal
    # SRAM alone too.
    sys_canvas = SystemCanvas(comp, font_scale=FONT_SCALE, layer_copy_async=True)
    _census("panel")
    inp, keyboard = make_input()

    d = build_desktop("Moybyte Guition", BOARD, comp, sys_canvas,
                      set_backlight, inp,
                      inputs=lambda: make_touch(sys_canvas.w, sys_canvas.h),
                      keyboard=keyboard,
                      game_wh=(GAME_W, GAME_H),
                      input_kinds=TOUCH_BLE_INPUTS,
                      font_scale=FONT_SCALE,
                      panel_diagonal_in=PANEL_DIAGONAL_IN,
                      load_carts=carts_loader(tf_card, CARTS, SD_CARTS_ROOT,
                                              CARTS_ROOT, OTA_UPDATE_DIR),
                      extras={"bt": bt_command(keyboard)}, fps_cap=fps_cap)

    return d.run()
