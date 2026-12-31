"""The Workstation's SETTINGS verbs: the `SETTINGS_TOGGLES` setters
(`set_diag_live`/`set_diag_sd`/`set_steady`/`set_crisp_pixels`/
`set_show_fps`/`set_boot_anim`) over the one `_set_toggle` tail, the kids
desk (`set_kids_desk`), the
second-keyboard probe same-screen 2P rides on, the time zone and the OTA channel
choice. The
console's `ws.toggles`: each verb writes the flat mirror, marks the repaint and
persists through `prefs`. What the settings MEAN at boot (`load_system`'s
apply cascade) stays on the kernel.
"""

try:                        # a VM: the kernel's frame loop (native/moy_kernel)
    import moy_loop as _loop
except ImportError:         # host CPython: the host drives its own frames
    _loop = None
try:                        # a board's kernel, with or without a boot animation
    import moy_kernel as _kernel
except ImportError:
    _kernel = None

import wallclock as _wc
from console_home import Everyone, Kids


class SettingsToggles:

    def __init__(self, ws):
        self.ws = ws
        self._card = False          # card_keep's answer, once asked
        self._screen = _kernel      # what turns the screen, at the next start
        self._ways = None           # screen_ways' answer, once asked
        self._pad_top = False       # where the board has its stick, none stored

    def _set_toggle(self, key, on, persist):
        """The tail every SETTINGS_TOGGLES verb shares: the flat mirror, the
        repaint mark, and the persisted copy under the SAME name (#209 section
        7). What differs per toggle -- the phase reset, the canvas hook, the
        keyboard hand-over -- stays written out in the verb that calls this.

        The mirror is set with setattr, which is fine because this runs on a
        FLIP and at boot, never per frame; the READ side stays a plain
        attribute everywhere, and must -- both WMs read show_fps on every
        painted game frame on all three boards."""
        ws = self.ws
        setattr(ws, key, on)
        ws.frame_state.dirty = True
        if persist:
            ws.system.set(key, on)

    def set_diag_live(self, on, persist=True):
        """Flip the #68 diagnostics gate (Settings -> PERF DIAG) and persist it.
        On a tier whose frames are the kernel's, the capture meters and the
        PERF line follow it at the next frame -- no reboot."""
        ws = self.ws
        self._set_toggle("diag_live", bool(on), persist)
        if _loop is not None:
            ws.perf_capture = bool(on)
            _loop.capture(bool(on))

    def boot_anim_keep(self):
        """Where the next start reads the Boot animation switch before any
        VM, as a verb taking the switch: the kernel's NVS on a board whose
        image plays one (moy_kernel.boot_anim, native/moy_kernel/moy_boot.h),
        the page's own storage in a browser (`Workstation.page`'s
        `boot_anim`); None on the host, which plays none and keeps the
        switch in its settings alone, drawn as every console draws it."""
        keep = getattr(_kernel, "boot_anim", None)
        if keep is None:
            keep = getattr(getattr(self.ws, "page", None), "boot_anim", None)
        return keep

    def set_boot_anim(self, on, persist=True):
        """Settings -> Boot animation: whether the next start plays the boot
        animation and its chime (off: the still logo), kept where that start
        reads it (`boot_anim_keep`, written only when it changes)."""
        on = bool(on)
        self._set_toggle("boot_anim", on, persist)
        keep = self.boot_anim_keep()
        if keep is not None:
            keep(on)

    def set_phone_keys(self, on, persist=True):
        """Settings -> Phone keyboard: whether a phone's browser page types
        on the phone's own keyboard (`Osk.offered`) or on Moybyte's keys."""
        self._set_toggle("phone_keys", bool(on), persist)

    def card_keep(self):
        """Where the next start reads Use SD card before any store opens, as
        a verb (no argument: the kept switch; one: keep it): the kernel's
        NVS on a board with a card slot (moy_kernel.card,
        native/moy_kernel/moy_boot.h); None elsewhere, where Settings shows
        no row. Asked once: Settings' gate reads it every frame."""
        keep = self._card
        if keep is False:
            try:
                import moy_sd  # noqa: F401 -- the slot: board.toml's `sd`
                keep = getattr(_kernel, "card", None)
            except ImportError:
                keep = None
            self._card = keep
        return keep

    def set_use_card(self, on, persist=True):
        """Settings -> Use SD card: kept where the next start reads it, never
        in system/settings (the store it would live on is the one the switch
        chooses). The boot apply (`persist` False) reads the kept switch
        whatever the store says; a flip keeps it and takes effect at the next
        start."""
        keep = self.card_keep()
        if keep is not None:
            if persist:
                keep(bool(on))
            on = keep()
        self._set_toggle("use_card", bool(on), False)

    def screen_ways(self):
        """The ways the screen can stand, a name each ("portrait",
        "landscape", and either with "_flipped", the other way up): the
        kernel's (moy_kernel.screen_ways, native/moy_kernel/moy_screen.h),
        from the board.toml [panel] orientations and flips. () where it
        stands one way, and Settings shows no row. Asked once."""
        ways = self._ways
        if ways is None:
            ask = getattr(self._screen, "screen_ways", None)
            ways = ask() if ask is not None else ()
            self._ways = ways = ways if len(ways) > 1 else ()
        return ways

    def screen(self):
        """Settings -> Screen: (the way this start's screen stands, the next
        start's), or None where it stands one way."""
        if not self.screen_ways():
            return None
        return self._screen.screen_now(), self._screen.screen()

    def screen_native(self):
        """The quarter the glass scans by itself, "portrait" or "landscape",
        whose pictures cost no turn; None where the screen has one quarter."""
        ways = self.screen_ways()
        if "portrait" in ways and "landscape" in ways:
            return self._screen.screen_native()
        return None

    def set_screen(self, name):
        """Keep `name`, one of `screen_ways`, for the next start: the screen
        turns at a start alone, which the row says, offering one. The kernel
        reads it before the panel comes up."""
        if self.screen_ways():
            self._screen.screen(name)
            self.ws.frame_state.dirty = True

    def set_usb_pad(self, on, persist=True):
        """Settings -> USB gamepad (runtime/system/usb_gamepad.py): the mode
        on or off, the mirror its answer. Never kept (`persist` is the
        registry's and writes nothing): a start is always off."""
        ws = self.ws
        mode = getattr(ws, "usb_gamepad", None)
        on = mode.set(ws, bool(on)) if mode is not None else False
        setattr(ws, "usb_pad", on)
        ws.frame_state.dirty = True

    def set_diag_sd(self, on, persist=True):
        """Flip the periodic diag->SD write gate (Settings -> DIAG SD LOG) and
        persist it. Separate from PERF DIAG so a measurement session can stream
        serial samples WITHOUT the ~115ms 20s sdflush stutter; the offline
        play-then-read-diag.log workflow flips this ON too. Crash/cart-exit
        flushes are unconditional either way (the safety net)."""
        self._set_toggle("diag_sd", bool(on), persist)

    def set_steady(self, on, persist=True):
        """Flip the tick model's STEADY / FREE knob (#217, Settings -> STEADY)
        and persist it: how long the draw divisor remembers before it decides
        again. Relayed live into the running cart's scheduler."""
        ws = self.ws
        self._set_toggle("steady", bool(on), persist)
        pl = ws.run.player
        if pl is not None:
            pl.pace.steady_mode(on)

    def set_crisp_pixels(self, on, persist=True):
        """Flip Game picture's Sharp composite (Settings row, capability-gated) and
        persist it. The mode lives on the SYSTEM canvas (set_crisp_scale --
        the P4's P4SystemCanvas routes the game canvas's composite
        nearest-neighbour instead of the PPA's fixed-bilinear scaler, and
        leaves a compiled cart's direct-colour frame bilinear); a canvas without the hook
        never shows the row, so this setter is then only ever the boot apply
        of a stale system/settings key."""
        ws = self.ws
        on = bool(on)
        self._set_toggle("crisp_pixels", on, persist)
        if on and ws.game_large:
            self._set_toggle("game_large", False, persist)
        hook = getattr(ws.sys_canvas, "set_crisp_scale", None)
        if hook is not None:
            hook(on)

    def set_game_large(self, on, persist=True):
        """Settings -> Game picture's Large, which takes Sharp's place: a
        full-screen game as large as fits (`FullscreenStackWM.game_place`)."""
        self._set_toggle("game_large", bool(on), persist)
        if on and self.ws.crisp_pixels:
            self.set_crisp_pixels(False, persist)

    def game_picture(self):
        """The Game picture row's value: "normal", "sharp" or "large"."""
        ws = self.ws
        return "large" if ws.game_large else "sharp" if ws.crisp_pixels else "normal"

    def set_game_picture(self, name):
        if name == "normal":
            self.set_crisp_pixels(False)
            self.set_game_large(False)
        elif name == "sharp":
            self.set_crisp_pixels(True)
        else:
            self.set_game_large(True)

    def set_front_bar(self, on, persist=True):
        """Settings -> Hide the top bar: over an app that is a front page
        (runtime/shell/hidden_bar.py)."""
        self._set_toggle("front_bar", bool(on), persist)

    def set_pad_top(self, on, persist=True):
        """Settings -> Touch controls: the stick on top of the game, or
        beside it (touch_pad.py). A start's apply with nothing stored takes
        the board's own."""
        if not persist and self.ws.system.get("pad_top", None) is None:
            on = self._pad_top
        self._set_toggle("pad_top", bool(on), persist)

    def pad_top_default(self, on):
        """The board's own place for the stick, taken where none is stored."""
        self._pad_top = on
        self.set_pad_top(self.ws.pad_top, persist=False)

    def set_show_fps(self, on, persist=True):
        """Flip the in-game FPS chip (Settings -> SHOW FPS) and persist it.
        The chip is GAME-domain (it rides the cart's canvas and its composite
        scale -- 2x-big on a 128px cart, and fold-compatible for free, #190),
        so hiding it is purely cosmetic: the perf fields keep updating and
        PERF DIAG is untouched. Hiding also disables the chip's tap-to-toggle
        breakdown HUD, so clear that too rather than strand it on-screen."""
        ws = self.ws
        on = bool(on)
        if not on:
            ws.perf_hud = False
        self._set_toggle("show_fps", on, persist)

    def set_kids_desk(self, on):
        """The kids desk (#354, owner 2026-11-30: "a preset, not a policy"),
        offered at the end of the setup and turned off by Settings' plain
        Grown-up desk row, with no lock: fewer apps on the home and the desk
        (`Home.shown_apps`), a new make a Junior game
        (`Home.new_cart_and_edit`), and Settings' harmless rows
        alone (settings_rows.rows_page). It scales nothing (owner,
        2026-12-04: no larger text). Its row is `kids_desk`, true while on."""
        ws = self.ws
        on = bool(on)
        if on == ws.who.kids:
            return
        if on:
            ws.system.set("kids_desk", True)
        else:
            ws.system.delete("kids_desk")
        ws.who = Kids if on else Everyone
        ws.home.preset_moved()

    def set_time_zone(self, tz, persist=True):
        """The console's time zone, a POSIX TZ string (Settings -> Time zone,
        `wallclock.ZONES`), applied to the bar's clock from its next read
        and persisted as `tz`; one that does not parse is UTC. The NTP
        server, `ntp_server`, has no row: it is applied with the zone."""
        ws = self.ws
        tz = tz if isinstance(tz, str) and tz else _wc.UTC
        if not _wc.set_zone(tz):
            tz = _wc.UTC
        _wc.set_server(ws.system.get("ntp_server"))
        ws.bar_layer.clock_at = -1
        ws.frame_state.dirty = True
        if persist and ws.system.get("tz") != tz:
            ws.system.set("tz", tz)

    def ota_channel(self):
        """The selected OTA update channel ("stable" / "unstable" beta). Drives which
        manifest UPDATE ONLINE checks; persisted in system/settings once chosen.

        The default is the channel this FIRMWARE was built on, not a constant. A
        board that took a beta is running `unstable`, and defaulting it to
        `stable` meant every check compared the two, found them different, and
        offered the "update" -- a downgrade, on every check, forever, because
        installing it is the only thing that would make the two agree. Which
        channel you are on is a fact about the running image; the setting is a
        deliberate departure from it, so absence of a setting should mean "the
        one I am on"."""
        ws = self.ws
        saved = ws.system.get("ota_channel")
        if saved in ("stable", "unstable"):
            return saved
        u = ws.updater
        if u is not None:
            try:
                running = u.channel()
                if running in ("stable", "unstable"):
                    return running
            except Exception:            # a backend without channel(): fall through
                pass
        return "stable"

    def cycle_channel(self, d):
        """Toggle the OTA channel STABLE<->UNSTABLE and persist. Two channels, so any
        step flips. This only changes what UPDATE ONLINE checks -- the running firmware
        is unchanged until a manifest is actually installed (and the bootloader's
        rollback still guards a bad beta image)."""
        ws = self.ws
        ws.system.set(
            "ota_channel",
            "stable" if self.ota_channel() == "unstable" else "unstable")
