# Map (grep -n a name to jump there):
#   build_desktop      the boot, in its one order
#   Desktop            what it made; `run` hands it to the kernel's loop
#   _front_binder      a run in front bound to the kernel's glass
#   make_service       the services' Python half, one upcall a frame
#   bt_command         the dev channel's `bt`
#   wire_usb_drive     the store as a computer's drive
"""The console desktop's boot spine: ONE body for every console board.

Four boards boot the same console, and the ORDER they boot it in is the
payload -- the boot splash before the store, the store before the Workstation,
the console in `console.build_console`'s one order (the windowed WM
after the boot loads), the OTA verdict before anything can overwrite it, the
kernel's frame loop last. `build_desktop` is that order written once;
`Desktop.run` hands the console to the kernel's loop
(native/moy_kernel/moy_loop.c) and returns. What a board supplies is its HARDWARE, as
arguments and hooks:

  name / link_id       the serial prefix on every line, the ESP-NOW board id
  comp / sys_canvas    the board's compositor and its SYSTEM canvas, already
                       constructed -- which class, at what size, is the glass's
  set_backlight        the panel light (GPIO and polarity are the board's)
  inp                  the board's InputState; its keyboards write into it
  inputs()             builds the board's pointer source and returns it (the
                       touch driver), called AFTER the splash's first frame so
                       a slow part -- the GSL3680's firmware upload -- happens
                       behind a lit screen. A board with more input hardware
                       builds the rest of it here too
  keyboard             the console's keyboard, or None: a BLE HID keyboard on
                       the touch-only boards, the C3 matrix on the T-Deck. It
                       is started after the WM if it can be
  ble_keyboard         an OPTIONAL SECOND keyboard beside a physical one
  face                 the board's Faces bus (moy_input.gamepad()), whose
                       Keyboard3 is the console's own keyboard while it is on
  pad_top              the touch pad's stick on top of a game where Settings
                       says nothing (touch_pad.py, ON TOP)
  input_kinds          the board's inputs as the hints know them: pairs of an
                       input source's name and its kind, the first in use at
                       boot (Workstation.use_inputs); None declares none
  power_save_ms        the idle blank, None for POWER_SAVE_MS (below)
  game_wh              the GAME canvas size, or None when the system canvas
                       IS the game canvas (the 320x240 tier)
  load_carts           `load_carts(boot, store) -> (carts, carts_root,
                       update_dir)`: the board's store, on its card or its
                       internal flash (device/card_store.py's carts_loader)
  with_sd              the store gate the web console's writes go through,
                       where the store shares a bus with the panel
  before_slim          board glue between the store hookup and the cart diet
  after_services       board glue once every shared service is wired
  wm                   the presentation tier to install over the fullscreen
                       stack, where the glass is a desk at its font scale
                       (`Workstation.place_tier`)
  c6_updater           the companion radio's updater class, where there is one
  extras / serial      the dev channel's board-only commands, and whether the
                       channel is built at all
  log(tag, msg)        the boot's line sink; None prints with the board's name

The frame's stages are the kernel's C; what a board passes to `run()` is
which input hardware its stage reads (the T-Deck's trackball, its input task
kicked at the frame's tail) and a per-frame Python hook of its own.
"""

from console import build_console
from device_boot import DeviceBoot, report_update
from chrome import _cursor_delta
from idle_ladder import IdleLadder
from device_api import make_api
from device_canvas import DeviceCanvas, _LayerComp, _owner_h
import moy_input
import wire_input
import wire_links
import moybyte
import scheduler
import open_guard
from mem_census import mark as _census
from wm import bezel as _wm_bezel


# Where every console board keeps its store, and when its panel goes dark,
# unless its hardware gives a reason not to. The internal-flash store root a
# card-less boot uses. NOT "/moybyte/..." -- a root-level dir named like an
# importable module SHADOWS the frozen module of that name ('' precedes
# '.frozen' on sys.path), and a first boot's seeded /moybyte dir broke the
# next boot's `from moybyte.input import ...` (hardware-learned 2026-07-08).
CARTS_ROOT = "/moy/carts"
# The OTA directory (#53) -- a copied image, the pending marker, the C6's
# image -- on the internal VFS whether or not a card holds the carts: it is
# the device's own, and a card can be pulled out. NOT under CARTS_ROOT: the
# store scans that directory. A WiFi firmware update streams into the
# inactive slot and stages nothing here.
OTA_UPDATE_DIR = "/moy/update"
# A card's store, `moy_carts.CARTS_DIR`: the system documents beside the
# carts (system/settings, wifi.json, shared.moygfx) land in /sd/moybyte, not
# at the card's root.
SD_CARTS_ROOT = "/sd/moybyte/carts"
# The idle ladder's blank rung (native/moy_kernel/moy_idle.c): milliseconds
# of NO INPUT before the panel goes dark, so a board can sit plugged in for
# days without a lit screen; 0 disables it. A dark screen, not a suspend:
# the loop, a cart mid-run and the serial dev channel keep running, because
# the on-glass harness (#156) has to reach a board idle for hours.
# Overridable before boot (`import desktop_spine; desktop_spine.POWER_SAVE_MS
# = ...`), at runtime over the dev channel (`power <secs>`, `power off`), and
# by a board's `build_desktop(power_save_ms=...)`.
POWER_SAVE_MS = 300000          # 5 minutes


class Desktop:
    """What `build_desktop` assembled, and `run()`, which hands it to the
    kernel's frame loop (native/moy_kernel/moy_loop.c)."""

    def __init__(self, name):
        self.name = name

    def run(self, ball=None, kick_at_tail=False, after_frame=None):
        """Hand the console to the kernel's loop and return this Desktop: the loop's stages
        are bound (the input stage over this console's pointer and drivers,
        the glass over its compositor), and the three console upcalls, the
        console's dev words and the services' Python half are registered as
        root pointers. The VM service runs the loop once main.py returns, as
        this task's outermost frame (docs/history/kernel_survival_2026-10.md 7.1).

        What each upcall carries beyond the console's own entry is the Python
        half of a stage the kernel cannot do for a VM object: the canvases
        re-pointed at the compositor's new back buffer (handle_input, after
        the kernel's present_pending), the trackball's pulses and click spent
        on a surface's keys, a caret or the cursor (handle_input, the
        T-Deck, `InputRouter.ball`), the boot's first-frame
        report and the console's PERF half (frame). `after_frame(drew)` is a
        board's per-frame Python inside the frame upcall (the T-Deck's offline
        diag), never an upcall of its own."""
        import moy_glass
        import moy_loop
        ws = self.ws
        boot = self.boot
        game = self.game
        sys_canvas = self.sys_canvas
        pointer = self.pointer
        nav = moy_input.nav if ball is not None else None
        ble = self.keyboard if self.keyboard is not None and hasattr(
            self.keyboard, "apply_mouse") else getattr(ws, "ble_keyboard", None)
        moy_input.loop_bind(pointer, touch=self.touch, ble=ble, ball=ball,
                            kick_at_tail=kick_at_tail)
        moy_glass.loop_bind(self.comp)
        if hasattr(moy_glass, "front"):
            ws.front_bind = _front_binder(ws, self.comp, game, sys_canvas, moy_glass,
                                          moy_loop)
        cursor = _cursor_delta
        pads = getattr(ws, "pad_watch", None)

        def handle_input():
            sys_canvas.sync_back()      # a game's own canvas: the Player's, as it ticks
            if nav is not None:
                n = nav()
                if n or ws.ball_owed:
                    dx = (n >> 12 & 4095) - 2048 if n else 0
                    dy = (n & 4095) - 2048 if n else 0
                    ws.router.ball_frame(dx, dy, n >> 24, pointer, cursor)
            if pads is not None:
                pads()
            ws.router.handle_input()

        drawn = [0]
        rung = [0]
        idle_state = moy_loop.idle_state
        fs = ws.frame_state

        def frame(dt):
            st = idle_state()
            if st != rung[0]:
                rung[0] = st
                ws.saver_state(st == moy_loop.SAVER)
                ws.idle_ladder.moved(st)
            ws.frame(dt)
            n = fs.frames_drawn
            if not boot.done:
                boot.first_frame(ws)
            if ws.perf_capture and moy_loop.perf_due():
                ws.perf.perf_push(moy_loop)
            if after_frame is not None:
                after_frame(n != drawn[0])
            drawn[0] = n
            return n

        serial = self.serial
        words = None
        if serial is not None:
            def words(line):
                return serial.word(ws, line)

        if serial is not None:
            # `pump.last` in the `py` scope: the clock at the top of the frame a
            # word runs in, which tools/p4_perf.py times the drawn-frame
            # counter against (the kernel's loop keeps it now).
            serial.env["pump"] = _FrameClock(moy_loop)
        service = make_service(ws, moy_loop)
        _want_sched(moy_loop)
        moy_loop.register(handle_input, ws.router.handle_pointer, frame, words, service)
        moy_loop.fps(self.fps_cap)
        moy_loop.lit(boot.lit)
        moy_loop.capture(ws.perf_capture)
        # The idle ladder's rungs: the system store's, the board's blank rung
        # the default (Settings rows over the kernel's ladder, idle_ladder.py).
        ws.idle_ladder = IdleLadder(ws, moy_loop, (self.power_save_ms or 0) // 1000)
        upd = getattr(ws, "updater", None)
        moy_loop.health(upd is not None and not getattr(upd, "confirmed", True))
        return self


def _front_binder(ws, comp, game, sys_canvas, glass, loop):
    """`ws.front_bind`: give the kernel's Player this compositor as the ends
    of a run in the loop's foreground (moy_glass.front), answering whether it
    took. A banded board whose game canvas IS the panel presents it as is; a
    banded panel larger than the game canvas folds it into console mode's
    rect through the flush (the scratch is the system canvas's fold
    snapshot, blit_game's), keeping the glass around it while the touch pad
    stands there; a DSI board scales the run's canvas into that
    rect. A compiled run's frame goes from the cart's memory where the run
    has a CartFrame and the system canvas a `frame_scratch` (the scratch its
    present_frame snapshots into, which the front's snapshot shares), which
    grows once such a run shows a frame of its own size past it
    (`ws.front_wider`, moy_glass.front_want). The
    rect is the WM's `play_viewport`: console mode's fullscreen game, or a
    game full screen on the desk once the glass around it is still, whose
    surround the bind keeps (no bezel cleared), as it keeps console mode's
    bands while the touch pad stands in them. The canvas
    is the run's own, a small one too, and the view the cart declares is the
    bind's: on a folding panel the console may show a band of the canvas's
    rows for it (a trim: `wm.view_rows`), elsewhere the whole canvas. The
    kernel keeps the run in front while the cart declares that view
    (moy_play.h's `view` op). A window's run and any other view leave the run
    to the console. A bind that took pushes
    the console's half of the PERF line once for the run: the console's
    frame does not run while it is in front."""
    fold = getattr(comp, "snap_scale_fold", None) is not None
    frame_scratch = getattr(sys_canvas, "frame_scratch", None)

    def wider():
        # a frame of the run's past the scratch gave the run back (front_want)
        cf = ws.run.cart_frame
        n = glass.front_want(False) if cf is not None else 0
        if n:
            cf.wide = n
        return n > 0

    # A fold, and a board with two buffers, show the slot's copy of a frame of
    # another size.
    ws.front_wider = (wider if not fold and hasattr(glass, "front_want")
                      and len(getattr(comp, "_fbs", ())) >= 3 else None)

    def frames():
        cf = ws.run.cart_frame
        if cf is None or frame_scratch is None:
            return None
        gc = ws.run.canvas
        if cf.wide is None:             # the run's first bind
            cf.wide = 0
            if ws.front_wider is not None:
                glass.front_want(True)
        if cf.wide:
            cf.still(comp)
            s = frame_scratch(cf, gc.w, gc.h, cf.wide)
            if s is not None:
                return s
            cf.wide = 0
        return frame_scratch(cf, gc.w, gc.h)

    def bind():
        gc = ws.run.canvas
        if gc is sys_canvas:
            if not fold:
                return False            # no game's: a P4 scales one from a canvas of its own
            took = glass.front(comp, None, frames())
        else:
            vp = getattr(ws.wm, "play_viewport", None)
            g = vp(fold) if vp is not None else None
            if g is None:
                return False
            r = getattr(ws, "render_scale", 1)
            ox, oy, scale = g[0] * r, g[1] * r, g[2] * r
            # the letterbox the console paints around a game (wm.bezel)
            sys_canvas.bezel = _wm_bezel(ws)
            bz = sys_canvas.bezel_wire()
            v = ws.run.view
            dw, dh = (int(v[0]), int(v[1])) if v else (0, 0)
            if fold:
                rows = ws.wm.view_rows()
                if rows is None:
                    return False
                # the touch pad standing in the bands is the glass the fold keeps
                scr = sys_canvas.front_scratch(gc.w, gc.h)
                took = glass.front(comp, (gc._buf, gc.w, gc.h, ox, oy, scale, scr,
                                          bz, ws.tpad.shows(), dw, dh, rows[0], rows[1]),
                                   frames())
            else:
                # the touch pad standing in the bands is the console's glass
                keep = getattr(ws.wm, "mode", None) == "desktop" or ws.tpad.shows()
                took = glass.front(comp, (gc._buf, gc.w, gc.h, ox, oy, scale, bz,
                                          keep, dw, dh), frames())
        if took:
            ws.perf.perf_push(loop, front=True)
        return took
    return bind


class _FrameClock:
    """`pump.last` and `pump.drawn` for the tools: the kernel loop's
    frame-top clock, and its drawn frames -- the console's and a kernel run's
    in front, the count PERF's `fps=` is taken from."""

    def __init__(self, loop):
        self._loop = loop

    @property
    def last(self):
        return self._loop.frame_at()

    @property
    def drawn(self):
        return self._loop.drawn()


def _want_sched(loop):
    """The scheduler's bit set whenever a wake is made, and now if one is."""
    services = loop.services

    def added():
        services(services() | SVC_SCHED)
    moybyte.WAKES.added = added
    if moybyte.WAKES.list or moybyte.WAKES.queued:
        added()


def make_service(ws, loop):
    """The services' Python half, one upcall a frame while any is live (the
    kernel's MOY_SVC_* bits): the webhost's routes while it joins, serves or
    says goodbye, the OTA confirm's pending marker, once, the browser
    console add-on's tidy (web_addon.AddonStep.tidy) from the confirm until
    the add-ons that do not fit this image are off the shelf, the
    scheduler's `woken` while a service's task wants the VM (MOY_SVC_TASKS,
    the loop's own bit), and the background scheduler while a wake reads a
    ring or a message is queued (the loop's own bit where a timer went off),
    with the frame's slack. Answers the bits it still wants."""
    slack = loop.slack
    wakes = moybyte.WAKES
    sched = scheduler.SCHED
    tick = sched.tick
    woken = sched.woken
    sched.kernel_woken()
    addon = getattr(ws, "addon", None)

    def service(bits):
        keep = 0
        if bits & SVC_WEB:
            wh = getattr(ws, "webhost", None)
            if wh is not None:
                try:
                    wh.poll()
                    open_guard.tick(ws)
                except Exception as exc:  # noqa: BLE001 -- never break a frame
                    print("WEB ERR %s: %s" % (type(exc).__name__, exc))
        if bits & SVC_HEALTHY:
            upd = getattr(ws, "updater", None)
            trial = getattr(upd, "trial", None)
            if upd is not None and not (trial and trial.live):   # one on trial confirms nothing
                try:
                    upd.confirmed_by_kernel()
                    if addon is not None:
                        addon.tidy()
                except Exception as exc:  # noqa: BLE001
                    print("Moybyte OTA: confirm failed: %s" % (exc,))
        if addon is not None and addon.phase == "clean":
            if not (bits & SVC_UPDATE) or addon.tick():
                keep |= SVC_UPDATE
        if bits & SVC_TASKS:
            woken()
        if bits & SVC_SCHED or wakes.queued:
            tick(slack())
        # `woken` may have made the first wake: a restart's. And a pause ends by itself.
        if sched.pausing() or wakes.queued or wakes.reading():
            keep |= SVC_SCHED
        return keep
    return service


SVC_WEB, SVC_UPDATE, SVC_HEALTHY, SVC_SCHED, SVC_TASKS = 1, 4, 8, 32, 64


def bt_command(keyboard, comp=None):
    """The `bt status|scan|forget|trace [0|1]` dev-channel extra over the BLE HID
    central: status names its links up and its budget (links at once,
    peripherals paired). `comp` adds the DSI underrun count where the
    compositor has one."""
    def _bt_cmd(ws, parts, line):
        action = parts[1] if len(parts) > 1 else "status"
        if action == "scan":
            print("REMOTE bt scan ->", keyboard.scan())
        elif action == "forget":
            keyboard.forget()
            print("REMOTE bt forgot every peripheral + local bonds")
        elif action == "status":
            st = keyboard.status()
            underruns = getattr(comp, "underruns", None)
            print("REMOTE bt status state=%s name=%s passkey=%s links=%s budget=%s "
                  "protocol=%s interval_ms=%s notify=%s fast=%s%s error=%s"
                  % (st[0], st[1], st[2], keyboard.links, keyboard.budget, keyboard.protocol,
                     keyboard.conn_interval_ms, keyboard.notify_count,
                     keyboard.fast_status(),
                     "" if underruns is None
                     else " dsi_underruns=%s" % underruns(),
                     keyboard.error))
        elif action == "trace":
            on = not (len(parts) > 2 and parts[2] == "0")
            print("REMOTE bt trace ->", keyboard.trace(on))
        else:
            print("REMOTE bt ? %s" % line)
    return _bt_cmd


def _kernel():
    """The kernel's binding (native/moy_kernel), or None off a board."""
    try:
        import moy_kernel
    except ImportError:
        return None
    return moy_kernel


def _stamp(kernel, part):
    """One of the console's parts of the start, stamped by the kernel
    (moy_kernel.h's MOY_STAMP_*); nothing on an image without the stamps."""
    stamp = getattr(kernel, "stamp", None)
    if stamp is not None:
        stamp(part)


def wire_usb_drive(ws, carts_root, with_sd, log):
    """`ws.usb_drive` (runtime/system/usb_drive.py) where the image has the
    driver (native/moy_usbdisk): the store held closed and reopened through
    the board's card gate, `with_sd`, which on the T-Deck drains the panel
    first. On the card only: a store on the internal flash has nothing to
    lend."""
    try:
        import moy_usbdisk
    except ImportError:
        return
    import usb_drive

    sd = with_sd if with_sd is not None else (lambda fn: fn())
    on_card = str(carts_root).startswith(usb_drive.MOUNT + "/")

    def volume():
        import moy_sd
        import moy_store
        return moy_store.card(moy_sd.up())

    ws.usb_drive = usb_drive.UsbDrive(
        moy_usbdisk,
        lambda: sd(usb_drive.hold_closed),
        lambda: sd(lambda: usb_drive.reopen(volume)),
        lambda: on_card,
        dev_channel=moy_usbdisk.SERIAL)
    log("boot", "usb drive %s" % ("ready" if on_card else "needs a card"))


def _desk_floor(log):
    """The Lua heap's desk floor (board.toml's [lua] desk_floor_kib, moycore's
    DESK_SRAM_FLOOR): set once everything needing boot-time internal SRAM has
    taken it, which is here. A board stating none keeps the boot floor."""
    try:
        import moycore
    except ImportError:
        return
    kb = getattr(moycore, "DESK_SRAM_FLOOR", None)
    if kb is not None:
        log("boot", "moycore sram floor=%dKB" % moycore.set_sram_floor(kb))


def _lasting():
    """What the console keeps for good but makes at a first use, made at the
    boot (native/moy_kernel/memory_lifetimes_2026-12.md, section 7): made
    mid-session instead, each lands wherever the gc heap's free space then
    starts and splits it for good."""
    import player_tree
    player_tree.cart_api()


def build_desktop(name, link_id, comp, sys_canvas, set_backlight, inp, inputs,
                  keyboard, load_carts, power_save_ms=None,
                  game_wh=None, font_scale=1, panel_diagonal_in=None,
                  with_sd=None,
                  before_slim=None, after_services=None,
                  ble_keyboard=None, wm=None, c6_updater=None, extras=None,
                  serial=True, log=None, fps_cap=60, input_kinds=None,
                  pad_top=False, face=None):
    """Boot the shared console on a board (the module docstring is the
    contract). Returns the Desktop; the caller's `run()` is the loop."""
    board_log = log
    if log is None:
        def log(tag, msg):
            print("%s %s: %s" % (name, tag, msg))
    _census("spine")
    kernel = _kernel()
    _stamp(kernel, 2)               # MOY_STAMP_IMPORTS: the console's build begins
    d = Desktop(name)
    gfx = comp.gfx()
    import moy_carts
    import moy_catalogue

    # DeviceBoot owns the boot splash + its progress bar, the cart seed/scan,
    # the Lua runtime probe and the "first frame in Nms" report. The panel
    # stays dark until a frame has composed (#45), so the splash is what
    # makes a slow boot legible on the glass and on the wire.
    boot = DeviceBoot(sys_canvas, comp, set_backlight, name)
    # A RETURN start (docs/history/kernel_cartpath_2026-10.md 5.4): the VM is back
    # after the kernel stopped it for a run. No splash and no OTA verdict; the
    # launcher lands where the resume record left it.
    returning = kernel is not None and getattr(kernel, "start", None) is not None \
        and kernel.start() == "return"
    if returning:
        boot.quiet = True
        boot.lit = True
    boot.note("starting")
    if game_wh is None:
        game = sys_canvas
    else:
        # The fixed GAME canvas (#39): off-screen RGB565 over the same native
        # kernel; the WM composites it onto the system canvas.
        game = DeviceCanvas(_LayerComp(game_wh[0], game_wh[1], gfx),
                            sys_canvas.layer_copy_async)
        game.shift_costs(sys_canvas.LAYER_SHIFT_COST,        # it shifts in place, as a layer
                         sys_canvas.LAYER_SHIFT_COST)
        sys_canvas.lend_fill(game)
    _census("splash")
    touch, pointer = wire_input.wire_pointer(inp, inputs, sys_canvas.w,
                                             sys_canvas.h)
    _census("inputs")

    boot.note("loading cartridges")
    carts, carts_root, update_dir = load_carts(boot, moy_catalogue)

    _census("store")
    boot.note("building the desktop")

    def _built(ws):
        # The panel whose touches at once (its driver's `max`, read when asked:
        # the probe that sets it may come later) a cart's `needs` is held to
        # (player_fit.touches).
        ws.touch_panel = touch
        _census("workstation")
        _stamp(kernel, 3)               # MOY_STAMP_WS
        # The bar strips a rotated compositor presents as rects of their own,
        # republished on every relayout.
        ws.bar_layer.publish_strips(sys_canvas)

    def _mk_game_canvas(w, h, owner=None):
        # Per-run cart canvas (SPEC.md 1/3.1): a cart declaring a smaller
        # raster plays on its own off-screen canvas, which blit_game upscales;
        # its pixels are on loan to `owner`, the run, and go back with it.
        # No native kernel -> None, so the Player refuses the cart cleanly
        # instead of crawling per-pixel.
        if gfx is None:
            return None
        own = 0 if owner is None else _owner_h(owner)
        cv = DeviceCanvas(_LayerComp(int(w), int(h), gfx, own),
                          sys_canvas.layer_copy_async)
        cv.shift_costs(sys_canvas.LAYER_SHIFT_COST,          # it shifts in place, as a layer
                       sys_canvas.LAYER_SHIFT_COST)
        sys_canvas.lend_fill(cv)
        return cv

    def _runtimes(ws):
        # The runtime probe's lines go to the boot's own sink unless the board
        # has a ring to route them through.
        rts = boot.runtimes(ws, log=None if board_log is None
                            else (lambda m: log("carts", m)))
        _census("runtimes")
        return rts

    def _services(ws):
        _census("wired")
        # The links: the radio, the updaters, Get Carts' network, the reboot
        # hook and the web console, in that order (device/wire_links.py).
        wire_links.wire_links(ws, link_id, update_dir, carts_root, with_sd,
                              c6_updater, log, _census)
        wire_usb_drive(ws, carts_root, with_sd, log)
        _desk_floor(log)
        if after_services is not None:
            after_services(ws)
        _census("services")

    # The console in its one order (console.build_console); the windowed tier
    # (#73) is placed after the boot loads, so the persisted font scale is
    # applied before the root layout context is captured.
    ws = build_console(comp, game, inp, carts, moy_carts, carts_root, make_api,
                       wire_links.make_wifi(moy_carts, carts_root),
                       sys_canvas=sys_canvas, font_scale=font_scale,
                       panel_diagonal_in=panel_diagonal_in, input_kinds=input_kinds,
                       game_canvas=_mk_game_canvas, built=_built,
                       runtimes=_runtimes, before_slim=before_slim,
                       pointer=pointer, keyboard=keyboard,
                       services=_services, windowed_wm=wm)
    ws.toggles.pad_top_default(pad_top)
    _census("wm")
    wire_input.start_keyboards(ws, keyboard, ble_keyboard, _census, face)
    # A soft reset under a serving browser console leaves the kernel's
    # webhost up (native/moy_net/moy_webhost.c): this VM takes its radio
    # lease, and the console serves on behind the desk.
    wh = getattr(ws, "webhost", None)
    try:
        if wh is not None and wh.adopt(ws):
            log("boot", "web console still serving: adopted")
    except Exception as exc:  # noqa: BLE001 -- the console boots regardless
        log("boot", "web console adopt failed: %s" % exc)

    serial_ch = None
    if serial:
        try:
            from dev_channel import DevChannel
            # env: what the `py` probe reaches beyond ws/wm/pointer. `touch`
            # is the board's live driver, so a finger on the glass and
            # `py touch.flip_x = True` calibrate without a REPL.
            serial_ch = DevChannel(ws, pointer, extra=extras,
                                   env={"comp": comp, "game": game,
                                        "boot": boot, "touch": touch})
            log("boot", "serial dev channel %s"
                % ("armed" if serial_ch.armed else "unavailable"))
        except Exception as exc:  # noqa: BLE001 -- remote input is optional sugar
            log("boot", "serial channel unavailable: %s" % exc)
            serial_ch = None
    _census("dev channel")

    import gc
    _lasting()
    gc.collect()
    # The OTA verdict before anything can overwrite the evidence (#53). The
    # rollback CONFIRM is not made here: reaching this line proves the desktop
    # was CONSTRUCTED, not that a pixel reached the glass (#56). The kernel's
    # loop fires it once frames are really going out.
    if returning:
        # The stopped run ended in the kernel: its radio leases, which the
        # kernel's table kept through the stop, go as a plain exit's do.
        ws.run.player.release_radio()
        import game_boot
        game_boot.settle(ws)
        rec = kernel.resume()
        if rec:
            ws.home.resume_launcher(rec)
        log("boot", "return start")
    else:
        report_update(ws, lambda m: log("OTA", m))
        ws.notices.card_trouble(boot.card_trouble, boot.card_why)
        ws.notices.seed_full(boot.seed_full)
        ws.notices.restore_left(boot.restore_left)
    print("%s desktop running (Ctrl-C for REPL)" % name)
    _census("ota check")
    boot.start_frames(ws)
    _census("frames")
    # The METERS and the PERF line both follow Settings -> PERF DIAG (#68 kid
    # mode).
    ws.perf_capture = bool(getattr(ws, "diag_live", False))

    d.comp = comp
    d.sys_canvas = sys_canvas
    d.game = game
    d.gfx = gfx
    d.inp = inp
    d.touch = touch
    d.keyboard = keyboard
    d.pointer = pointer
    d.set_backlight = set_backlight
    d.boot = boot
    d.ws = ws
    d.carts_root = carts_root
    d.serial = serial_ch
    d.power_save_ms = POWER_SAVE_MS if power_save_ms is None else power_save_ms
    d.fps_cap = fps_cap
    _census("spine done")
    _stamp(kernel, 4)               # MOY_STAMP_WIRED
    return d
