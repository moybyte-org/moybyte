# Map (grep -n a name to jump there):
#   FakeWifi                      the simulator's radio, scripted
#   make_wifi                     ...the one a console takes
#   ConsoleDriver                 a harness's console: its input and its frame
#   ConsoleDriver.key_down        a desk keyboard's key
#   ConsoleDriver.escape          Esc, as a board's keyboard sends it
#   ConsoleDriver.frame           one frame: the input merged, the loop's step, the scheduler
#   ConsoleDriver.rgb888          what the glass shows
"""The HOST side of the cart-API backend: the driver + fake services, plus the
re-export of THE make_api.

make_api itself moved to `runtime/run/cart_api.py` on 2026-08-17 -- it existed here
and in device/device_api.py as ~80% line-identical twins, and the twin killed
that day had already drifted (the device's layer verbs lost `tline`, the host's
multi-tile spr had lost the #63 cache). What REMAINS here is what is genuinely
the host's: FakeWifi (the recordable service fake), ConsoleDriver
(the sim/web per-frame driver), _NullComp. host_app.py imports this back and
re-exports every name, so `host_app.make_api` / `.ConsoleDriver` / ... are
unchanged for the sim, the web console, and the tests. Everything stays
portable Python: no pygame, no sockets, no threading (#151: the web runner
freezes this module under MicroPython-WASM).
"""

import moy_loop as _loop  # a VM: the kernel's frame loop
from cart_api import (CART_BUTTONS, _Layer,  # noqa: F401 -- re-exports
                      _decode_moyimg, make_api)
import moy_input as _mi  # a VM: the native module
import moybyte as _moybyte
from scheduler import SCHED as _sched

# A desk keyboard's keys on a host (the simulator's and the browser page's),
# in one place: the button each presses beside what it types. The arrows and
# Enter press theirs on every surface; the letters and Space only while a cart
# owns the keys (`input.cart_keys`) and is not taking text, so S in the
# sprite tab selects and never shifts. A BLE keyboard's twin is moy_hid.c's
# moy_hid_buttons_for_key; tests/test_tdeck_keymap.py holds the two equal.
DESK_KEYS = {_mi.KEY_LEFT: "left", _mi.KEY_RIGHT: "right", _mi.KEY_UP: "up",
             _mi.KEY_DOWN: "down", 0x0D: "run"}
CART_KEYS = {0x77: "up", 0x61: "left", 0x73: "down", 0x64: "right",
             0x7A: "a", 0x20: "a", 0x78: "b",
             0x63: "x", 0x76: "y", 0x71: "l", 0x65: "r", 0x09: "select"}
_CHORD = _mi.CTRL | _mi.ALT | _mi.SUPER
_KEY_F11 = _mi.KEY_F1 + 10


def _fold(code):
    """A letter's key whichever case it typed: Shift may change between its
    down and its up."""
    return code | 0x20 if 0x41 <= code <= 0x5A else code


PAN_SPEED = 6            # px/frame the arrow-keys-as-trackball nudge the cursor


def _pan_px(d):
    """The cursor's nudge for `d` pulses of the arrows-as-trackball."""
    return d * PAN_SPEED


# --- WiFi (#38): host fake backend ------------------------------------------
# The device wraps network.WLAN; on the PC there is no radio, so this fake gives
# the Settings WIFI panel and a "network" cart something to drive in the
# simulator. It mirrors the device backend's interface exactly --
# scan/connect/status/forget/known -- with canned scan results, a fake connect
# (records creds + reports connected), and a fake IP, so both are fully
# assertable headlessly.
#
# Credentials persist through the SAME store the device uses (moy_carts
# load_wifi/remember_wifi/forget_wifi over wifi.json), so a connect() the kid
# makes in the sim survives a reload -- the host story matches the device story.


class FakeWifi:
    """Host WiFi backend: a faithful stand-in for the device network.WLAN service.

    `store`/`root` are the moy_carts credential store + its carts dir; when given,
    connect()/forget() persist to wifi.json and known() reads it back (so the sim
    exercises the real persistence path). With no store it stays in-memory only."""

    # Canned access points the sim "sees" (ssid, signal%, locked?). A real radio
    # returns far more; this is enough for the manager cart's list UI.
    FAKE_APS = (
        ("Home WiFi", 88, True),
        ("Coffee Shop", 60, False),
        ("Neighbor 5G", 42, True),
        ("Library Guest", 30, False),
    )
    FAKE_IP = "192.168.1.42"

    def __init__(self, store=None, root=None):
        self._store = store
        self._root = root
        self._connected = False
        self._ssid = None
        # The radio's power state, the DeviceWifi `wlan is not None` twin: up
        # on first use or on a lease, down when the last holder lets go.
        self.radio = False
        self.radio_offs = 0

    # -- the injected `wifi` API surface (host == device) ----------------
    def scan(self):
        """List nearby networks as (ssid, signal, locked) tuples."""
        self.radio = True
        return [tuple(ap) for ap in self.FAKE_APS]

    def scan_poll(self):
        """DeviceWifi's polled scan: the fake radio's scan ends at once."""
        return self.scan()

    def join(self, ssid, password=""):
        """DeviceWifi's join: the fake radio associates at once."""
        return self.connect(ssid, password)

    def joined(self):
        return self._connected

    def _stored_password(self, ssid):
        """The password wifi.json holds for `ssid`, else None.

        DeviceWifi's helper of the same name, so both backends draw the same
        distinction between "this network is open" and "the store could not
        tell us".
        """
        if self._store is None or self._root is None:
            return None
        try:
            for n in self._store.load_wifi(self._root):
                if n["ssid"] == ssid:
                    return n.get("password", "") or ""
        except Exception:  # noqa: BLE001 -- a store hiccup reads as "unknown"
            pass
        return None

    def connect(self, ssid, password=""):
        """'Associate' with `ssid` (fake: always succeeds), remember the creds, and
        report connected. Returns True. The link lasts as long as the radio's
        lease does (Spine.wifi_hold / wifi_release, host == device); the
        creds persist to disk for autoconnect. An EMPTY
        password resolves to the stored one first (the DeviceWifi contract): the
        panel's known-network reconnect passes "", and remembering that "" used
        to overwrite the saved password in wifi.json.

        The remember condition is DeviceWifi's verbatim (stored when the radio
        associated, or when it is a new non-blank password) so the rule has one
        reading, not two -- the fake radio always associates, so it never bites
        here."""
        ok = True                       # the fake radio always associates
        self.radio = True
        self._ssid = str(ssid)
        stored = self._stored_password(self._ssid)
        if not password and stored:
            password = stored
        self._connected = ok
        self._net(ok)
        if (ok or (password and password != stored)) \
                and self._store is not None and self._root is not None:
            try:
                self._store.remember_wifi(ssid, password, self._root)
            except Exception as exc:  # noqa: BLE001 -- a save failure must not crash the cart
                print("Moybyte wifi remember failed:", exc)
        return ok

    def disconnect(self):
        self._connected = False
        self._ssid = None
        self._net(False)

    def _net(self, up):
        """The link's change as the board's driver posts it: NET up or down on
        the input table the wakes read (moy_input.h, the radios)."""
        t = _moybyte.WAKES.table
        if t is not None and hasattr(t, "radio"):
            t.radio(_mi.EV_NET, up, 0)

    def radio_on(self):
        self.radio = True
        return True

    def radio_off(self):
        self.disconnect()
        self.radio = False
        self.radio_offs += 1

    def link(self):
        """The link as the bar's Wi-Fi glyph shows it (DeviceWifi.link): down
        with the radio off, linked once it joined, up with no link else."""
        if not self.radio:
            return 0
        return 3 if self._connected else 1

    def status(self):
        """(connected, ssid, ip): the live link state other features read."""
        if self._connected:
            return (True, self._ssid, self.FAKE_IP)
        return (False, None, None)

    def forget(self, ssid):
        """Drop a saved network; disconnect if it's the active one."""
        ssid = str(ssid)
        if self._store is not None and self._root is not None:
            try:
                self._store.forget_wifi(ssid, self._root)
            except Exception as exc:  # noqa: BLE001
                print("Moybyte wifi forget failed:", exc)
        if self._ssid == ssid:
            self.disconnect()
        return True

    def known(self):
        """The remembered SSIDs (for the manager's 'saved' markers + autoconnect)."""
        if self._store is not None and self._root is not None:
            try:
                return [n["ssid"] for n in self._store.load_wifi(self._root)]
            except Exception as exc:  # noqa: BLE001
                print("Moybyte wifi known failed:", exc)
        return []


def make_wifi(store=None, root=None):
    """Injected backend factory: the host FakeWifi over the moy_carts store.
    build_workstation hands this to the Workstation; the device injects DeviceWifi."""
    return FakeWifi(store, root)


class _NullComp:
    """The device flushes the panel via a compositor; the host reads the canvas
    directly, so this just satisfies Workstation.frame()'s flush() call."""
    def flush(self):
        pass


class ConsoleDriver:
    """Drives the shared console with the device's per-frame model (begin_frame ->
    handle_input -> handle_pointer -> frame), exposing the simulator's
    press/hold/type_char/click/frame/rgb888 interface so the pygame + headless
    loops stay simple."""

    def __init__(self, ws, own_repeat=False):
        """`own_repeat`: the keyboard feeding `key_down` repeats its own held
        keys (a browser's), each repeat a `key_down(..., repeat=True)`, and
        the table times none of them; else the table repeats what it holds."""
        self.ws = ws
        self.input = ws.input
        self.pointer = ws.pointer
        self._pending = []      # one-frame button presses
        self._held_ext = set()  # buttons held via hold() -- press cleanup must not
                                # release them
        self._typed = []        # queued typed chars; frame() feeds ONE per frame
        self._fed = 0           # the typed chars frame() has fed
        self._later = []        # (chars fed first, key, button): a text-mode key's
                                # press behind the chars typed before it
        self._key_held = 0      # physically held printable key (khold latch): in
                                # game mode it streams as last_key every frame,
                                # the web twin of the device raw-matrix hold
        self._key_prev = 0      # last frame's fed byte (repeats need a 0 gap)
        self._click = False
        self._cancel = False
        self._down = False      # touch/button currently held (for drag-scroll)
        self._tap = False       # click(): auto-release at the end of the frame
        self._pan = (0, 0)      # held-arrow trackball velocity (dx, dy in [-1,1])
        self._ball_click = False  # ball_click(): the trackball's click, next frame
        self._src = ws.input.source("local")    # the keys this driver types
        self._src.own_repeat = own_repeat
        self._reps = []         # the keyboard's own repeats: (button or None, key event)
        self._key_btn = {}      # a key held down -> the button it holds
        self._super = False     # Super is held...
        self._chord = False     # ...and another key went down meanwhile
        self._pb = 0            # the mouse's buttons held (moy_input PB_*)
        self._after = None      # where the pointer went after this frame's press
        self._router = None     # the router whose entries the frame loop calls
        self._entries = None    # (handle_input, handle_pointer), bound once
        self._dt = 0.0          # the frame's dt, for the loop's draw entry
        self._draw = self._draw_frame
        self._clock = 1.0       # the table's clock, ms: the frames' dt summed
        _loop.power(True)       # the loop is one a process: this console was not left alone

    # -- input the sim feeds in ---------------------------------------------
    def press(self, name):
        self._pending.append(name)

    def hold(self, name, down, source=None):
        """Button `name` held or let go; `source` names the input source
        that holds it (the page's gamepad is "pad"), else the table's own."""
        if down:
            self._held_ext.add(name)
        else:
            self._held_ext.discard(name)
        if source is None:
            self.input.set_held(name, down)
        else:
            self.input.source(source).set_button(name, down)

    def type_char(self, code):
        # QUEUE, not last-wins (#42 Thread 2): the console consumes ONE last_key per
        # frame, but a browser WS batch can carry many typed chars at once (a phone
        # soft keyboard swipe-typing/autocorrect-committing a whole word) -- a bare
        # `self._typed = code` kept only the final char ("hello" typed only "o").
        # frame() drains one char per frame, preserving order.
        self._typed.append(code)

    def key_down(self, code, mods=0, repeat=False):
        """A desk keyboard's key went down: `code` the byte it types with
        Shift applied and Ctrl not, or a moy_input KEY_* for a key that types
        none; `mods` the modifiers held with it. It presses its DESK_KEYS or
        CART_KEYS button, types its key event, and a printable one held
        streams to a cart (`key_hold`). F11 is `full_key`.

        `repeat` is the keyboard's own repeat of the key it holds (an
        own_repeat driver's): the next merge counts one repeat of the button
        it holds and of the key it types, as the table counts its own, and
        nothing presses or types again."""
        if repeat:
            self._reps.append((self._key_btn.get(_fold(code)),
                               code | (mods << _mi.MODS_AT)))
            return
        self.set_mods(mods)
        if self._super:
            self._chord = True
        ev = code | (mods << _mi.MODS_AT)
        typed = _mi.typed(ev)
        button = DESK_KEYS.get(code) if not mods & _CHORD else None
        if (button is None and typed and self.input.cart_keys
                and not getattr(self.input, "text_mode", False)):
            button = CART_KEYS.get(_fold(typed))
        if button is not None and button not in self.input.BUTTONS:
            button = None               # the simulator's table has the first eight
        if button is not None and self._key_btn.get(_fold(code)) != button:
            self._key_btn[_fold(code)] = button
            if self._typed and getattr(self.input, "text_mode", False):
                # The chars typed before it still wait, a frame each: its
                # press waits for them, or an Enter ends the edit they type
                # into before they land.
                self._later.append((self._fed + len(self._typed), _fold(code), button))
            else:
                self.hold(button, True)
                self._pending.append(button)    # a tap shorter than a frame still presses
        if _mi.KEY_LEFT <= code <= _mi.KEY_DOWN and not mods & _CHORD:
            return                      # an arrow alone is the d-pad; a chord's an event
        if code == _KEY_F11 and not mods:
            self.full_key()
            return
        self.type_char(ev)
        self._src.typing = ev           # held, it repeats (the table's, every tier's)
        if 0x20 <= typed <= 0x7E:
            self.key_hold(typed, True)

    def key_up(self, code, mods=0):
        """A desk keyboard's key came up: what it held lets go, and no key
        repeats until one goes down again."""
        self.set_mods(mods)
        self._src.typing = 0
        button = self._key_btn.pop(_fold(code), None)
        if button is not None and button not in self._key_btn.values():
            self.hold(button, False)
        if 0x20 <= code <= 0x7E:
            self.key_hold(code, False)

    def paste(self, text=""):
        """A paste from outside the console (the browser page's clipboard):
        the surface holding the keys types it whole where it can, else the
        console's Paste (Ctrl+V) takes it from the console's clipboard
        (`InputPolicy.paste`). With no text, the console's Paste alone."""
        if not text or not self.ws.input_policy.paste(str(text)):
            mods = self._src.mods
            self.key_down(0x76, mods | _mi.CTRL)
            self.key_up(0x76, mods)

    def set_mods(self, mods, tap=True):
        """The modifiers a desk keyboard holds now. Super acts on its
        release, and only when no other key went down while it was held, so
        it leads chords: its tap is `system_key`. `tap` False: they went
        without a release (the page lost the keyboard), so Super's is none."""
        self._src.mods = mods
        if mods & _mi.SUPER:
            if not self._super:
                self._super, self._chord = True, False
        elif self._super:
            self._super = False
            if not self._chord and tap:
                self.system_key()

    def media_key(self, usage):
        """A keyboard's media key pressed and let go: its consumer-page usage
        (moy_media.h's MOY_MEDIA_KEY_*) as a MEDIA record down and one up on
        this driver's source, which the media service answers; nothing a
        surface or a cart reads."""
        self._src.post(_mi.EV_MEDIA, usage, 0, 1)
        self._src.post(_mi.EV_MEDIA, usage, 0, 0)

    def wheel(self, dx, dy, mods=0):
        """A mouse wheel's (or a trackpad's) notches, across and down,
        positive right and down, with the modifiers held as it turned."""
        self.set_mods(mods)
        if self._super:
            self._chord = True
        self._src.scroll(dx, dy)

    def middle(self, x, y, down):
        """The middle button down or up at (x, y); moving it between is
        `hover`."""
        self.pointer.place(int(x), int(y))
        self.pointer.hovers = True
        self._buttons(_mi.PB_MIDDLE, down)

    def secondary(self, x, y, down):
        """The right button down or up at (x, y): never the finger, it asks
        for the menu of what is under it (`InputPolicy.context`)."""
        self.pointer.place(int(x), int(y))
        self.pointer.hovers = True
        self._buttons(_mi.PB_SECONDARY, down)

    def _buttons(self, bit, down):
        self._pb = (self._pb | bit) if down else (self._pb & ~bit)
        self._src.pointer_buttons = self._pb

    def key_hold(self, code, down):
        # The khold latch (web_view.apply_events routes {type:"khold"} here).
        # Release matches case-insensitively: shift down/up mid-hold changes
        # the browser's e.key case between the edges.
        c = int(code)
        if down:
            self._key_held = c
        elif self._key_held and (self._key_held == c or abs(self._key_held - c) == 32):
            self._key_held = 0

    def pan(self, dx, dy):
        # Arrow keys = the trackball, held: `frame` spends it each frame.
        self._pan = (dx, dy)

    def ball_click(self):
        """The trackball's click, spent by the next frame: Enter where a
        surface takes the keys, else a click where the cursor is."""
        self._ball_click = True

    def touch(self, x, y):
        # Mouse = the touchscreen: place the pointer absolutely (cursor hidden, like
        # a finger) and register a tap. It is the input "touch" where the console
        # declares one (Workstation.use_inputs); the sim's declares none.
        self.pointer.place(int(x), int(y))
        self._click = True
        self._down = True
        self._buttons(_mi.PB_PRIMARY, True)
        self.ws.input_used("touch")

    def touch_drag(self, x, y):
        self.pointer.place(int(x), int(y))   # drag with the button down (no tap)
        self._down = True

    def hover(self, x, y):
        """Pointer position with NO button down -- the mouse as a cursor.

        The exact twin of the browser's `hover` event (web_input.apply_events):
        `place` and nothing else. Deliberately not `touch_drag`, which asserts
        `down` and would fake a drag out of an idle mouse -- drag-scrolling a
        grid, or moving a window, just by crossing it.

        The shell has real hover feedback (the desk icon highlight, the cards
        grid's msel) and web_input's note claimed the pygame sim got it for free
        "because that loop reads the mouse every frame". It does not and never
        did -- it only placed the pointer while a button was down, so the sim's
        shell looked as dead under the cursor as the browser's did before 2026-
        07-31. Same fix, same shape, one tier late.
        """
        self.pointer.place(int(x), int(y))
        self.pointer.hovers = True   # a mouse has a position with nothing held

    def touch_up(self):
        self._down = False
        self._buttons(_mi.PB_PRIMARY, False)

    def touch_cancel(self):
        """The finger's press let go by the touch driver's palm rejection
        (the pointer's `cancel`): the lift taps nothing."""
        self.touch_up()
        self._cancel = True

    def click(self, x, y):
        """A full TAP for tests/scripts: the press edge this frame PLUS a release
        pass at the end of the same frame() call. Grid cards activate on release
        (Launcher.pointer_frame's drag/tap disambiguation), so a click must not
        leave the finger down the way touch() deliberately does -- touch()/
        touch_drag()/touch_up() remain the held-gesture verbs."""
        self.touch(x, y)
        self._tap = True

    @property
    def menu_view(self):
        return self.ws.menu_view

    def in_text_mode(self):
        # A RUNNING cart that opted into text input via textmode(True) (#38/#42).
        # The pygame loop routes typed unicode to the cart's key() when this is true
        # (as it does for the code editor), so a cart text field can be typed into.
        return (self.ws.screen == "desktop"
                and bool(getattr(self.ws.input, "text_mode", False)))

    def system_key(self):
        """Super: the system menu, or the pause menu over a fullscreen game
        (`Workstation.system_key`). The host's keyboard reaches it here, as a
        board's reaches it through its `start` button."""
        self.ws.system_key()

    def full_key(self):
        """F11: the focused desk window full screen, and back
        (`Workstation.full_key`)."""
        self.ws.full_key()

    def escape(self):
        """Esc, as a board's keyboard sends it (native/moy_input/moy_hid.c):
        on a text surface the typed byte 27, which its field takes; anywhere
        else the `stop` button, which is the console's back
        (`InputPolicy.back`): a menu steps back or closes, a fullscreen game
        pauses, a surface steps back a page or is left, the keys come off
        the shell's bar. The host's buttons are the first eight and carry no
        `stop`, so it calls what the router does with a board's."""
        policy = self.ws.input_policy
        bl = self.ws.bar_layer
        if bl.focus is not None and self.ws.modal_layer() is None and not self.ws.about:
            bl.focus_leave()
        elif self.input.text_mode:
            self.type_char(0x1B)
        elif (policy.takes_stop(policy.holder()) or self.ws.modal_layer() is not None
              or self.ws.about):
            policy.back()

    # -- per-frame tick ------------------------------------------------------
    def _draw_frame(self, _dt):
        """The loop's draw entry: the console's frame at the dt this harness
        was given; the frames it has drawn."""
        ws = self.ws
        ws.frame(self._dt)
        return ws.frame_state.frames_drawn

    def frame(self, dt):
        while self._later and self._later[0][0] <= self._fed:
            _at, key, button = self._later.pop(0)
            self._pending.append(button)
            if self._key_btn.get(key) == button:     # still down: it holds
                self.hold(button, True)
        for name in self._pending:
            self.input.set_held(name, True)
        # One queued byte per frame, written before the merge publishes its
        # press (`typed`) -- and in TEXT MODE, never the same byte in two
        # ADJACENT frames: the press is a byte that differs from the last
        # merge's (it models the T-Deck's discrete press edges and a BLE
        # keyboard's held level), so a queued repeat ("ll" in "hello",
        # backspace-backspace, a soft keyboard's delete autorepeat) ships a
        # 0 GAP frame between the two, or every second keystroke is dropped.
        # GAME mode keeps the raw contiguous stream: there a repeated byte IS
        # the held-key latch the key()/keyp() cart API reads.
        nxt = 0
        if self._typed:
            if (self._typed[0] != self._key_prev
                    or not getattr(self.input, "text_mode", False)):
                nxt = self._typed.pop(0)
                self._fed += 1
        if (nxt == 0 and self._key_held
                and not getattr(self.input, "text_mode", False)):
            nxt = self._key_held     # game mode: a held key streams every frame
        self._src.last_key = nxt
        self._key_prev = nxt
        # The table's clock is the frames' injected one, so a held key
        # repeats on the same frames on every run.
        self._clock += max(0.0, dt) * 1000.0
        self.input.begin_frame(int(self._clock))
        if self._reps:
            for button, ev in self._reps:
                if button is not None:
                    self.input.add_steps(button, 1)
                self.input.add_key_repeats(ev, 1)
            self._reps.clear()
        # The trackball (`pan`, `ball_click`), spent after the merge as the
        # T-Deck's is (`InputRouter.ball`): a surface's steps and Enter, a
        # caret's arrows, else the cursor's nudge and the pointer's click.
        dx, dy = self._pan
        bc = self._ball_click
        self._ball_click = False
        if dx or dy or bc or self.ws.ball_owed:
            took = self.ws.router.ball_frame(dx, dy, bc, self.pointer, _pan_px)
            if bc and not took & 2:
                self._click = True
        self.pointer.down = self._down
        self.pointer.click = self._click
        self.pointer.cancel = self._cancel
        self._cancel = False
        # The frame is the kernel's (native/moy_kernel/moy_loop.c) on this
        # tier too: one loop step over no stages but the clock, calling up
        # into the console's three entries in its order. This harness owns the
        # input (above) and the clock, so the frame keeps the dt it was given.
        # The entries are bound once (a router a rebuild swapped is bound
        # again): a frame that moves nothing allocates nothing here.
        r = self.ws.router
        if r is not self._router:
            self._router = r
            self._entries = (r.handle_input, r.handle_pointer)
        self._dt = dt
        if (nxt or self._down or self._click or self._pb or bc or dx or dy
                or self.input.any_held()):          # any source's: a gamepad at the page
            _loop.power(True)       # somebody is there (`moybyte.idle`)
        # The mix is pulled once a frame on this tier, which has no feeder
        # task: by the run's frame or a Music page's draw where one pulled it
        # (the sound it started this frame is in it), else here, after the
        # frame. A frame that draws nothing still moves the song on.
        au = self.ws.audio_out
        pulled = au.rendered if au is not None else 0
        _loop.drive(self._entries[0], self._entries[1], self._draw, dt)
        if au is not None and au.rendered == pulled:
            au.tick(dt)
        # The background scheduler after the frame, as a board's tail runs it:
        # this harness does not sleep, so its budget is the guaranteed slice.
        _sched.tick(0)
        for name in self._pending:
            if name not in self._held_ext:     # never release an explicit hold()
                self.input.set_held(name, False)
        if self._pending:
            self._pending = []
        self._click = False
        self._src.last_key = 0
        if self._after is not None:
            self.pointer.place(*self._after)
            self._after = None
        if self._tap:
            # click()'s release pass: lift the synthetic finger and route one
            # more pointer pass so release-activated surfaces (the home's
            # card grids) complete the tap within this frame() call.
            # The #44 gate's pointer snapshot never samples this intermediate
            # state (the next click restores it exactly), so mark the repaint
            # explicitly -- whatever the release changed must reach the pixels.
            self._tap = False
            self._down = False
            self._buttons(_mi.PB_PRIMARY, False)
            self.pointer.down = False
            self.pointer.click = False
            self.ws.router.handle_pointer()
            self.ws.mark_dirty()
            if self.ws.deferred:
                # #184: taps SCHEDULE their heavy transition now (run at the
                # next frame's tail, behind the LOADING paint). This release
                # pass ran after ws.frame(), so honor click()'s "the tap
                # completes within this frame() call" contract by draining
                # here -- click() is the tests/scripts verb; real mouse input
                # rides touch()/touch_up() and the normal frame cadence.
                self.ws.run_deferred()

    def rgb888(self):
        # The SYSTEM canvas is what the panel/window shows (the composited viewport +
        # responsive desktop chrome). When it's the same object as the game canvas
        # (320x240 degradation) this is exactly today's output (#39).
        return self.ws.glass_canvas.to_rgb888()

    def current_canvas(self):
        return self.ws.sys_canvas
