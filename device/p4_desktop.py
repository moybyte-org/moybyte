"""The P4 tier's desktop: what both ESP32-P4 boards add over the shared spine.

The Waveshare 7B (#58) and the Guition 10.1" (#220) run the same console on
the same silicon over the same shared tier -- `native/p4/` (moy_dsi, moy_ppa,
moy_c6), the kernel's DSI compositors (`native/moy_glass`),
`device/p4_canvas.py` -- and the
boot itself is every console board's (`device/desktop_spine.py`). What is the
P4 tier's, and lives here once for both boards:

  * the SYSTEM canvas is a `P4SystemCanvas` drawing straight into the DSI
    scan-out buffer, with the PPA composite hooks enabled at boot;
  * the presentation tier is the WINDOWED WM (#73): the launcher is the desk,
    every app a floating window, the PLAY icon the way to the fullscreen
    Library;
  * a BLE HID keyboard over the companion C6 is the console's keyboard, and
    the C6 has an updater of its own (Settings -> UPGRADE C6 RADIO);
  * the cart store is the TF card when one mounts and the board's internal
    flash when not (`device/card_store.py`), the slot being SDMMC slot 0 on
    LDO channel 4 on both boards;
  * the deferred present (#58 composite-overlap) is the kernel loop's present
    stage, and the PPA's overlap counters ride its PERF line;
  * three dev-channel extras: `bt` (the keyboard), `union` and `cache` (the
    windowed WM's two A/B levers).

A board passes what its own glass decides -- its name, its compositor, its
touch driver, its constants -- and takes the rest.
"""

from card_store import carts_loader
from desktop_spine import (build_desktop, bt_command, CARTS_ROOT, OTA_UPDATE_DIR,
                           SD_CARTS_ROOT)
from device_util import _ticks_ms, _ticks_diff
from moy_input import kick
from p4_canvas import P4SystemCanvas
import wire_input
import wire_links


# The TF slot, wired the same on both boards: SDMMC slot 0 on GPIO39-44 (each
# board.toml's `sdmmc0` row), powered by LDO4; slot 1 is the C6's transport.
# Its store, the internal-flash root without a card, the OTA directory and
# the idle blank are every console board's (desktop_spine's SD_CARTS_ROOT,
# CARTS_ROOT, OTA_UPDATE_DIR and POWER_SAVE_MS).
#
# The system font scale: 1x on every P4 glass (owner call, 2026-07-12): a
# 1024x600 or 800x1280 desk fits CONTENT, not magnification -- geometry is
# resolution-driven; persisted system/settings still overrides (Settings FONT
# SIZE).
FONT_SCALE = 1

# What a layer's in-place shift costs on a screen turned onto its glass (per
# mille of a row's raster, DeviceCanvas.LAYER_SHIFT_COST; measured in #58):
# the frame before is still being turned when a shift comes, and that holds
# the 2D-DMA, so the CPU makes the move.
TURNED_SHIFT_COST = 900


def shift_cost(cost, rot):
    """`cost`, the board's own (board.toml's [canvas] layer_shift_cost: the
    2D-DMA's), on a screen turned by `rot` degrees; None unmeasured."""
    return cost if cost is None or not rot else max(cost, TURNED_SHIFT_COST)


def p4_card():
    """The TF card as the store's own volume (native/moy_store's card over
    moy_sd's SDMMC slot): `moy_sd.up()` switches LDO4 on and brings the slot
    up once, never torn down -- native/moy_sd's C, which the kernel's
    recovery floor calls with no VM -- so the store's FATFS outlives anything
    the VM frees. Raises when there is no card."""
    import moy_sd
    import moy_store
    return moy_store.card(moy_sd.up())


def P4Compositor():
    """The kernel's DSI compositor for the way this start's screen stands
    (Settings' Screen, moy_kernel.screen_rot): the glass's own scan drawn in
    its three buffers and the PPA's fences (native/moy_glass/moy_present.h),
    or, for a screen turned onto it, painted in one buffer of its own and
    turned by the PPA (native/moy_glass/moy_present_rot.c). Dark until the
    first composed frame."""
    import moy_dsi
    import moy_glass
    import moy_kernel
    import moy_ppa
    rot = moy_kernel.screen_rot()
    if rot:
        return moy_glass.RotatedCompositor(moy_dsi, moy_ppa, angle=rot)
    return moy_glass.DsiCompositor(moy_dsi, moy_ppa)


def run_desktop(name, link_id, set_backlight, touch_cls,
                panel_diagonal_in, seed_carts, game_wh=(320, 240), fps_cap=60,
                layer_shift_cost=None, battery=None, slide_ms=None, page_slide=None,
                pad_top=False):
    """Boot the shared console on a P4 board: launcher-as-desktop under
    WindowedWM, this board's glass, its touch as the pointer, a BLE HID
    keyboard over the companion C6, and carts on the TF card when one mounts
    (CARTS_ROOT, on the board's internal flash, when not), at FONT_SCALE,
    its panel dark after the spine's POWER_SAVE_MS of no input. Ctrl-C over the
    board's REPL interrupts the loop. `layer_shift_cost`: what this board's
    in-place shift of a layer costs on a screen not turned onto its glass
    (`shift_cost`);
    `battery`: the board's gauge (device/battery.py), None where it has
    none; `slide_ms`: the slide between two screens on this glass
    (DeviceCanvas.SLIDE_MS, its two frames layers of the glass's size in
    PSRAM), None where the switch cuts; `page_slide`: whether an app's page
    slides to the one beside it (DeviceCanvas.PAGE_SLIDE), on a screen not
    turned onto its glass; `pad_top`: the touch pad's stick on
    top of a game where Settings says nothing."""
    import moy_kernel
    from wm_windowed import WindowedWM

    comp = P4Compositor()
    gfx = comp.gfx()
    print("%s display up (%dx%d, gfx=%s)"
          % (name, comp.size()[0], comp.size()[1], "native" if gfx else "NONE"))
    sys_canvas = P4SystemCanvas(comp, font_scale=FONT_SCALE)
    sys_canvas.shift_costs(None, shift_cost(layer_shift_cost, moy_kernel.screen_rot()))
    sys_canvas.SLIDE_MS = slide_ms
    # Never on a turned screen: each frame is copied again to turn it, and a
    # slide keeps under the 25 frames a second it takes to follow a finger.
    sys_canvas.PAGE_SLIDE = bool(page_slide) and not moy_kernel.screen_rot()
    # Hardware compositing (#58): the PPA offloads the game->window scale blit
    # + the drag backdrop-cache copy from the CPU. CPU kernel if it fails to
    # register.
    print("%s PPA:" % name,
          "enabled" if P4SystemCanvas.enable_ppa() else "CPU-only")
    inp, keyboard = wire_input.ble_keyboard_input()

    def _union_cmd(ws, parts, line):
        on = not (len(parts) == 2 and parts[1] == "0")
        ws.wm.union_disabled = not on
        print("REMOTE union %s" % ("on" if on else "off"))

    def _cache_cmd(ws, parts, line):
        on = not (len(parts) == 2 and parts[1] == "0")
        ws.wm.backdrop_disabled = not on
        print("REMOTE cache %s" % ("on" if on else "off"))

    d = build_desktop(name, link_id, comp, sys_canvas, set_backlight, inp,
                      inputs=lambda: touch_cls(sys_canvas.w, sys_canvas.h),
                      keyboard=keyboard,
                      game_wh=game_wh,
                      input_kinds=wire_input.TOUCH_BLE_INPUTS,
                      font_scale=FONT_SCALE,
                      panel_diagonal_in=panel_diagonal_in,
                      load_carts=carts_loader(p4_card, seed_carts, SD_CARTS_ROOT,
                                              CARTS_ROOT, OTA_UPDATE_DIR),
                      wm=WindowedWM,
                      c6_updater=wire_links.c6_updater_class(),
                      extras={"bt": bt_command(keyboard, comp),
                              "union": _union_cmd, "cache": _cache_cmd},
                      fps_cap=fps_cap, pad_top=pad_top)
    d.ws.battery = battery
    # The deferred present (#58 composite-overlap) is the kernel's stage
    # (moy_glass's present_pending, before the canvases re-point).
    return d.run()


def run_touch_calibrate(name, set_backlight, touch_cls, knobs):
    """Touch calibration aid: corner + center targets on the glass, every
    sample printed to serial as raw + mapped coords + the live knob state.
    `knobs(touch)` returns that state as text -- the board says where its
    knobs live (module globals read per poll, or attributes on the driver).

    Run it from the REPL (Ctrl-C out of the desktop first):

        import moy_runtime; moy_runtime.run_touch_calibrate()

    Tap each numbered box; read which box the MAPPED coords land in; flip the
    knobs and re-run until mapped == tapped everywhere, then bake the winners
    into the board's input module. Ctrl-C exits."""
    import time

    comp = P4Compositor()
    canvas = P4SystemCanvas(comp, font_scale=2)
    touch = touch_cls(canvas.w, canvas.h)
    w, h = canvas.w, canvas.h
    targets = ((60, 60, "1 TOP-LEFT"), (w - 61, 60, "2 TOP-RIGHT"),
               (60, h - 61, "3 BOT-LEFT"), (w - 61, h - 61, "4 BOT-RIGHT"),
               (w // 2, h // 2, "5 CENTER"))

    def _draw(msg, mx=-1, my=-1):
        canvas.cls(0)
        for (cx, cy, label) in targets:
            canvas.rectb(cx - 20, cy - 20, 40, 40, 10)          # yellow box
            canvas.print(label, max(4, min(w - 180, cx - 40)), cy + 26, 7)
        canvas.print("TOUCH CALIBRATE - tap the boxes, watch serial",
                     20, h // 2 - 60, 7)
        canvas.print(msg, 20, h // 2 + 40, 6)
        if mx >= 0:
            canvas.rect(mx - 4, my - 4, 9, 9, 8)                # red: mapped landing
        comp.flush()

    _draw(knobs(touch))
    set_backlight(True)
    print("%s touch calibrate: available=%s %s (Ctrl-C to exit)"
          % (name, touch.available, knobs(touch)))
    last_print = 0
    while True:
        kick()
        tp = touch.poll()
        now = _ticks_ms()
        if tp is not None and (tp[2] or _ticks_diff(now, last_print) > 250):
            last_print = now
            raw = touch.raw or (-1, -1)
            print("TAP%s mapped=(%d,%d) raw=(%d,%d) %s"
                  % ("*" if tp[2] else " ", tp[0], tp[1], raw[0], raw[1],
                     knobs(touch)))
            if tp[2]:
                _draw("last mapped=(%d,%d) raw=(%d,%d)"
                      % (tp[0], tp[1], raw[0], raw[1]), tp[0], tp[1])
        time.sleep_ms(20)
