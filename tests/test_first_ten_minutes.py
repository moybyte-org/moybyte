"""The first ten minutes on a P4 (#129, #354 step 3): a brand-new console,
played from its first frame to a first thing made by the inputs a person has.

A fresh store on the P4's desk as the shell goldens build it (1024x600 at
the desk's unit of 2, a 7" glass, the board's shelf), with the board's
declared inputs. A journey is a list of steps, each a person's reach for a
control they can SEE: its rect is asked of the surface that drew it (a
desk icon, a menu row, a Settings stop, a Projects button, a picture tile,
an on-screen key, a touch pad control), it must lie on the glass with
something drawn in it, and the tap goes through the console's real
pointer feed. No step reaches into a layer to call a verb: what the test
asks a surface is only WHERE a control is.

  touch     the trial's glass by finger alone: taps, the on-screen keyboard,
            the touch pad beside the game with two fingers
  keyboard  the trial's stand: a USB mouse's clicks and a USB keyboard's
            keys, the game played by the arrows and Z

The journey: boot to the desk with the first-run setup over it
(runtime/system/setup_ui.py, a new store's, `build_workstation(setup=True)`);
Hello; a look picked (touch) or kept (keyboard); Wi-Fi joined with a
password typed on Settings' Wi-Fi page, which comes back to the setup;
the Name typed; a console password skipped (touch) or set twice on
Settings' Console password page, which comes back to the setup
(keyboard); the kids desk left off; the setup's Make a game, which hands
the kid's own copy of Moy's Jump over to Editor Junior; Level 2's gap
fixed by one rule ("A pressed -> jump") in three picks; Play, the gap
jumped and Level 3 reached, the rule saved in the copy and the built-in
as it shipped. The T-Deck's 320x240 handheld tier walks the same setup by
its trackball and keyboard, and the CoreS3's by its gamepad alone, each to
Moy's Jump played as it ships; quit, its card's Change opens the copy in the full Editor, where Moy is made faster by touch (his
walk's 2 made a 4) and played. Every step's taps,
keys and frames and its smallest control as drawn (in mm of glass; the
desk's title-strip buttons hit wider than they draw, `_strip_button_hit`)
are recorded, the taps and keys pinned in `TAPS`, and nothing
may error on the way (the OS log's err and crit records, a traceback on
stdout, a cart's error).

`MOYBYTE_JOURNEY_SHOTS=<dir>` writes a PNG of the glass after each step.
"""

import os
import re
import time

import pytest

import sched_python

from runtime import console_home
from runtime import host_app
from runtime import moy_input as mi
from runtime import os_log
from runtime import setup_ui
from runtime import ssh_service
from runtime.console_osk import K_CHAR, K_ENTER, K_PAGE, K_SHIFT, K_SPACE
from blocks_helpers import slot_spans
from ws_helpers import ship_shelf

DT = 1 / 30
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JUMP_COPY = "Moy's Jump copy"
SHOTS = os.environ.get("MOYBYTE_JOURNEY_SHOTS")

# The P4 as its board wires it (device/p4_desktop.py, wire_input's
# TOUCH_BLE_INPUTS): touch in use from boot, and a keyboard's keys, on the
# source its USB and Bluetooth keyboards and mice share ("ble",
# native/moy_usb/moy_usb_host.c), which is the host driver's "local".
P4_INPUTS = (("touch", "touch"), ("local", "keys"))

# The T-Deck Plus (firmware/lilygo_t_deck_plus_mainline): its keyboard and
# trackball, which the hints name ("tdeck"), and its touch panel.
TDECK_INPUTS = (("local", "tdeck"), ("touch", "touch"))

# The CoreS3 SE with its gamepad (firmware/m5stack_cores3_se, INPUT_KINDS):
# the pad, the touch panel.
PAD_INPUTS = (("pad", "pad"), ("touch", "touch"))

NAME = "Kitchen Moy"
WIFI = "Home WiFi"
WIFI_PW = "sunflower"
CONSOLE_PW = "moonbeam42"

# Each step's taps (or clicks) and keys, per hand: what a person spends on
# it. A step that grows a tap is a step that got harder; move the pin on
# purpose.
TAPS = {
    "touch": {
        "boot": (0, 0),
        "hello": (1, 0),                  # Start
        "pick a look": (2, 0),            # the Blocks card, Next
        "join wi-fi": (13, 0),            # Choose a network, the network, 9 letters, Enter; Next
        "name the console": (14, 0),      # Shift, 7 letters, Space, Shift, 3; Enter
        "skip the password": (1, 0),      # Skip
        "keep the full desk": (1, 0),     # Skip: no kids desk
        "make a game": (1, 0),            # Make a game: Moy's Jump in Junior
        "add a rule": (4, 0),             # + rule, A pressed, its +, jump
        "play it": (7, 0),                # Play; the stick held as A is tapped five times
    },
    "keyboard": {
        "boot": (0, 0),
        "hello": (1, 0),
        "pick a look": (1, 0),            # the look kept: Next
        "join wi-fi": (3, 10),            # Choose a network, the network; 9 letters, Enter; Next
        "name the console": (0, 12),      # the name, Enter
        "set a password": (3, 23),        # Choose a password, the field; 10 letters, Enter,
                                          # Enter, 10 letters, Enter; Next
        "keep the full desk": (1, 0),
        "make a game": (1, 0),
        "add a rule": (4, 0),
        "play it": (1, 6),                # Play; Right held as Z is pressed five times
    },
    # Through the desk: the setup's Make put off, the first make found on
    # the desk's Projects (touch on a kids desk, keyboard on the grown-up one).
    "touch desk": {
        "boot": (0, 0),
        "hello": (1, 0),                  # Start
        "pick a look": (1, 0),            # Next
        "skip wi-fi": (1, 0),             # Skip
        "name the console": (5, 0),       # Shift, 3 letters, Enter
        "skip the password": (1, 0),      # Skip
        "a kids desk": (2, 0),            # its switch, Next
        "not now": (1, 0),                # Not now: the desk
        "open projects": (1, 0),          # the desk's Projects
        "change moy's jump": (2, 0),      # Moy's Jump's card, Change
        "add a rule": (4, 0),
        "play it": (7, 0),
    },
    "keyboard desk": {
        "boot": (0, 0),
        "hello": (1, 0),
        "pick a look": (1, 0),
        "skip wi-fi": (1, 0),
        "name the console": (0, 4),       # 3 letters, Enter
        "skip the password": (1, 0),
        "keep the full desk": (1, 0),     # Skip
        "not now": (1, 0),
        "open projects": (1, 0),
        "change moy's jump": (2, 0),
        "add a rule": (4, 0),
        "play it": (1, 6),
    },
    "tdeck": {
        "boot": (0, 0),
        "hello": (0, 1),                  # Enter on Start
        "pick a look": (0, 1),            # Enter on Next
        "join wi-fi": (0, 14),            # up to Choose a network, Enter; Enter on the network,
                                          # 9 letters, Enter; Enter on Next
        "name the console": (0, 12),      # the name, Enter
        "skip the password": (0, 1),      # Enter on Skip
        "keep the full desk": (0, 1),     # Enter on Skip
        "play moy's jump": (0, 2),        # Enter on Play Moy's Jump; Right held
        "quit": (0, 5),                   # Mic, down to Quit, Enter
        "change moy's jump": (0, 1),      # C on its card
        "make Moy faster": (4, 0),        # the moy tab, its walk twice, the 4
        "play it": (1, 0),                # the Editor's Play
    },
    "pad": {
        "boot": (0, 0),
        "hello": (0, 1),                  # A on Start
        "pick a look": (0, 1),            # A on Next
        "join wi-fi": (0, 1),             # A on Skip
        "name the console": (0, 1),       # Start, the keyboard's Enter
        "skip the password": (0, 1),      # A on Skip
        "keep the full desk": (0, 1),     # A on Skip
        "play moy's jump": (0, 2),        # A on Play Moy's Jump; right held
        "quit": (0, 5),                   # Start, down to Quit, A
        "change moy's jump": (1, 1),      # X, the menu's Change
        "make Moy faster": (4, 0),
        "play it": (1, 0),
    },
}


@pytest.fixture(autouse=True)
def _services_on_their_own_time(monkeypatch):
    """A service's callback is charged the processor time it took, not the
    wall's: a loaded machine takes the processor away in the middle of a
    callback of a millisecond, and the supervisor struck it for 27. One that
    works past its slice is struck here as on a board."""
    monkeypatch.setattr(sched_python, "_ticks_us", lambda: time.thread_time_ns() // 1000)


class Journey:
    """One person's hand on a new console, its first-run setup due: on a
    P4, `hand` "touch" (finger taps, the on-screen keyboard) or "keyboard"
    (mouse clicks, typed keys); on the handheld tier, "tdeck" (the T-Deck's
    trackball and keyboard) or "pad" (the CoreS3's gamepad)."""

    def __init__(self, tmp_path, hand):
        self.hand = hand
        if hand in ("tdeck", "pad"):
            # pad=True: the boards' sixteen buttons, Start among them
            ws = self.ws = host_app.build_workstation(str(tmp_path / "carts"), setup=True,
                                                      pad=hand == "pad")
            ws.use_inputs(list(TDECK_INPUTS if hand == "tdeck" else PAD_INPUTS))
        else:
            ws = self.ws = host_app.build_workstation(
                str(tmp_path / "carts"), sys_size=(1024, 600), font_scale=1, windowed=True,
                panel_diagonal_in=7.0, setup=True)
            ws.use_inputs(list(P4_INPUTS))
        ship_shelf(ws, "device")
        self.drv = host_app.ConsoleDriver(ws)
        self.mm = ws.tpad.per_mm()
        self.since = os_log.next_seq()
        self.log = []                   # (step, taps, keys, frames, smallest mm)
        self._step = None

    # -- the record -----------------------------------------------------------

    def step(self, name):
        if self._step is not None:
            self.end()
        self._step = [name, 0, 0, 0, None]

    def end(self):
        s = self._step
        self.log.append(tuple(s))
        self._step = None
        self.errors(s[0])
        if SHOTS:
            self.shot(s[0])

    def frame(self, n=1):
        for _ in range(n):
            self.drv.frame(DT)
            self._step[3] += 1

    def until(self, cond, what, limit=90):
        """Frames until `cond()` holds, `limit` at most, and the frame that
        draws it: the step's answer, on the glass."""
        for _ in range(limit):
            if cond():
                self.frame()
                return
            self.frame()
        assert cond(), "%s: %s did not happen in %d frames" % (self._step[0], what, limit)

    def errors(self, name):
        bad = [(lvl, text) for _s, _t, lvl, _p, text in os_log.records(self.since, 128) if lvl <= 3]
        assert not bad, "%s: the OS log holds %r" % (name, bad)
        run = getattr(self.ws.run, "player", None)
        assert getattr(run, "cart_error", None) is None, "%s: %r" % (name, run.cart_error)

    def shot(self, name):
        import pixel_goldens
        from tools import pngwrite
        cv = self.ws.glass_canvas
        os.makedirs(SHOTS, exist_ok=True)
        pngwrite.write_png(os.path.join(SHOTS, "%s_%02d_%s.png" % (
            self.hand, len(self.log), re.sub(r"\W+", "_", name))),
            pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h), cv.w, cv.h)

    # -- seeing a control ----------------------------------------------------

    def seen(self, rect, what):
        """`rect` is a control on the glass a person can see: inside the
        glass, with more than one colour drawn in it."""
        assert rect is not None, "%s: %s is not on the glass" % (self._step[0], what)
        x, y, w, h = rect
        cv = self.ws.glass_canvas
        assert w > 0 and h > 0 and x >= 0 and y >= 0 and x + w <= cv.w and y + h <= cv.h, \
            "%s: %s at %r is off the glass" % (self._step[0], what, rect)
        buf, row = cv._buf, cv.w * 2
        inks = set()
        for yy in range(y, y + h, max(1, h // 8)):
            a = yy * row + x * 2
            seg = bytes(buf[a:a + w * 2])
            inks.update(seg[i:i + 2] for i in range(0, len(seg), 2 * max(1, w // 16)))
        assert len(inks) > 1, "%s: nothing is drawn where %s is (%r)" % (self._step[0], what, rect)
        mm = min(w, h) / self.mm
        s = self._step
        s[4] = mm if s[4] is None else min(s[4], mm)

    def tap(self, rect, what):
        """A tap (touch) or a click (keyboard: the mouse) on the middle of
        `rect`, a control the glass shows."""
        self.seen(rect, what)
        x, y = rect[0] + rect[2] // 2, rect[1] + rect[3] // 2
        drv = self.drv
        if self.hand != "keyboard":                 # the handhelds' glass is touch too
            drv.touch(x, y)
            self.frame()
            drv.touch_up()
            self.frame()
        else:
            drv.click(x, y)
            self.frame()
        self._step[1] += 1

    # -- where a control is, asked of the surface that drew it -------------------

    def bar(self, cell, what):
        return self.ws.layout._cell(cell), what

    def desk_icon(self, label):
        for _key, box, _lr, lab, _cart in self.ws.wm._backdrop_layer._icon_rects():
            if lab == label:
                return box, "the desk's %s" % label
        raise AssertionError("no desk icon %r" % label)

    def menu_row(self, label):
        return self.ws.menu_ui._host.box(label), "the menu's %s" % label

    def _settings_at(self, r):
        """A Settings stop's rect on the glass: in its desk window on a P4,
        where it drew on a handheld."""
        if r is None or self.hand in ("tdeck", "pad"):
            return r
        cx, cy = self.ws.wm.windows["settings"].content_rect()[:2]
        return (cx + r[0], cy + r[1], r[2], r[3])

    def setup(self, key, label):
        """A stop of the setup's page."""
        return self._settings_at(self.ws.settings_layer._sub.box(key)), "Set up's %s" % label

    def settings_row(self, sid, label):
        return self._settings_at(self.ws.settings_layer._host.box(sid)), "Settings' %s" % label

    def settings_sub(self, sid, label):
        return self._settings_at(self.ws.settings_layer._sub.box(sid)), "Settings' %s" % label

    def network(self, ssid):
        e = self.ws.settings_layer.wifi.engine
        for row in e.s._v["nets"]:
            if row.name == ssid:
                return self.settings_sub("%s/join" % row.id, ssid)
        raise AssertionError("no network %r listed" % ssid)

    def window_x(self, kind):
        """A window's close button, as its title strip draws it."""
        w = self.ws.wm.windows[kind]
        for name, rect, _right in self.ws.wm._frame_buttons(w):
            if name == "close":
                return tuple(rect), "%s's X" % kind
        raise AssertionError("%s has no X" % kind)

    def card(self, title):
        g = self.ws.projects_grid
        i = [it.get("title") for it in g.items].index(title)
        cx, cy = self.ws.wm.windows["projects"].content_rect()[:2]
        r = g.tile_rect(i)
        return (r and (cx + r[0], cy + r[1], r[2], r[3])), "the %s card" % title

    def verb(self, verb):
        cx, cy = self.ws.wm.windows["projects"].content_rect()[:2]
        for v, r, _kind in self.ws.wm.content_for("projects")._desk_buttons():
            if v == verb:
                return (cx + r[0], cy + r[1], r[2], r[3]), "Projects' %s" % verb
        raise AssertionError("Projects shows no %s" % verb)

    def tile(self, target):
        d = self.ws.editor_desk
        ox, oy = d._origin()
        for (x, y, w, h), t in d.junior_view()._targets:
            if t == target:
                return (ox + x, oy + y, w, h), "Junior's %r" % (target,)
        raise AssertionError("Junior shows no %r: %r" % (target, [t for _r, t in d.junior_view()._targets]))

    def object_tab(self, name):
        """The full Editor's Blocks tab for object `name`: the tabs as the
        page lays them out (`BlockEditorUI._objects`, the Stage first)."""
        from runtime import ui_font
        u = self.ws.block_ui
        fs = u.block_layout.fs
        x, y, _w, h = u._host.box("obj")
        for tag in ["Stage"] + list(u._tags):
            w = ui_font.print_size(tag, fs)[0] + 20 * fs
            if tag == name:
                return (x + w // 2 - 4, y, 8, h), "the %s tab" % name
            x += w
        raise AssertionError("the Blocks tab shows no %s: %r" % (name, u._tags))

    def block_number(self, i):
        """The first argument of row `i` of the Blocks outline, where the
        row draws it (`BlockEditorUI._seg_layout`) on the row its table
        lays out."""
        u = self.ws.block_ui
        be = u.blocks_ed
        row = be.rows[i]
        b = row.block
        x0, x1 = slot_spans(u, b, u._row_x(row) + u._text_off(u._is_hat_block(b)))[0]
        y = u._host.box("lines")[1]
        rh = int(u.s.row_h)
        return (x0, y + i * rh, x1 - x0, rh), "row %d's number" % i

    def pick_cell(self, value):
        """The number picker's cell for `value`."""
        u = self.ws.block_ui
        p = u.blk_pick
        x, y = u._host.box("pick_pad")[:2]
        cx, cy, cw, ch = u._pick_cell(p, value - p["lo"])
        return (x + cx, y + cy, cw, ch), "the picker's %d" % value

    def editor_play(self):
        """The full Editor's Play on its bar."""
        ws = self.ws
        bar = ws.bar_layer.cell("menu", "zone")[0]
        zone = ws.bar_layer.lent_zone("menu", bar)
        r = ws.editor_app._head().box("play", None, zone)
        return (r and (bar[1][0] + r[0], bar[1][1] + r[1], r[2], r[3])), "the Editor's Play"

    def key(self, code):
        """One key of a keyboard (the trackball's directions are the arrows,
        its click Enter): down, a frame, up, a frame."""
        self.drv.key_down(code)
        self.frame()
        self.drv.key_up(code)
        self.frame()
        self._step[2] += 1

    def pad(self, name):
        """One press of the gamepad's `name` (a, b, up, down, ...)."""
        self.drv.hold(name, True, source="pad")
        self.frame()
        self.drv.hold(name, False, source="pad")
        self.frame()
        self._step[2] += 1

    def super(self):
        """The T-Deck's Mic key tapped."""
        self.drv.set_mods(mi.SUPER)
        self.frame()
        self.drv.set_mods(0)
        self.frame()
        self._step[2] += 1

    def walk(self, focused, want, code, what, limit=16):
        """The trackball rolled (`code`) until `focused()` is `want`, the
        focus a person watches move, then the stop it rests on seen."""
        for _ in range(limit):
            was = focused()
            if was == want:
                return
            if self.hand == "pad":
                self.pad(code)
            else:
                self.key(code)
            for _ in range(8):                  # a carousel glides to its next card
                if focused() != was:
                    break
                self.frame()
        assert focused() == want, "%s: the %s never reached %s" % (
            self._step[0], "pad" if self.hand == "pad" else "trackball", what)

    # -- typing -------------------------------------------------------------------

    def _key(self, kind, label=None):
        for k in self.ws.osk.keys:
            if k[4] == kind and (label is None or k[5] == label):
                return tuple(k[:4]), "the key %s" % (label or kind)
        return None

    def type(self, text, enter=True):
        """`text` typed: on the on-screen keyboard (touch), a Shift before a
        capital and the page turned for a digit; else on the keyboard. A
        person reads what came up first: two frames."""
        self.frame(2)
        if self.hand != "touch":
            for c in text + ("\r" if enter else ""):
                code = ord(c)
                self.drv.key_down(code)
                self.frame()
                self.drv.key_up(code)
                self._step[2] += 1
            self.frame()
            return
        osk = self.ws.osk
        assert osk.shown, "%s: no keyboard came up to type with" % self._step[0]
        for c in text:
            if c == " ":
                self.tap(*self._key(K_SPACE))
                continue
            low = c.lower()
            got = self._key(K_CHAR, low)
            if got is None:                          # a digit or a sign: the next page
                self.tap(*self._key(K_PAGE))
                got = self._key(K_CHAR, low)
            if c != low:
                self.tap(*self._key(K_SHIFT))
            self.tap(*got)
        if enter:
            self.tap(*self._key(K_ENTER))
        self.frame(2)

    def table(self):
        lines = ["%-20s %5s %5s %7s %8s" % ("step", "taps", "keys", "frames", "min mm")]
        for name, taps, keys, frames, mm in self.log:
            lines.append("%-20s %5d %5d %7d %8s" % (name, taps, keys, frames,
                                                   "-" if mm is None else "%.1f" % mm))
        return "\n".join(lines)


def _first_ten_minutes(j):
    ws = j.ws
    sl = ws.settings_layer

    j.step("boot")
    j.until(lambda: ws.screen == "settings" and sl.page == "setup", "the setup over the desk")
    assert ws.wm.desk_open(), "the setup is a window on the desk"
    assert ws.system.get("setup") is None, "asked once: the row went as it opened"
    j.frame(2)

    j.step("hello")
    j.tap(*j.setup("next", "Start"))
    j.until(lambda: setup_ui.s.step == "look", "the looks")
    j.frame(2)

    j.step("pick a look")
    if j.hand == "touch":
        j.tap(*j.setup("blocks/use_theme", "Blocks"))
        j.until(lambda: ws.look.theme_name == "blocks", "Blocks on")
        assert ws.system.get("theme") == "blocks"
    j.tap(*j.setup("next", "Next"))
    j.until(lambda: setup_ui.s.step == "wifi", "the Wi-Fi step")
    j.frame(2)

    j.step("join wi-fi")
    j.tap(*j.setup("wifi_open", "Choose a network"))
    j.until(lambda: sl.page == "wifi", "Settings' Wi-Fi page")
    assert sl.back_title == "Set up \xb7 3 of 7", "the setup's step, on the page it opened"
    j.until(lambda: list(sl.wifi.engine.s._v["nets"]), "the networks")
    j.frame(2)
    j.tap(*j.network(WIFI))
    j.until(lambda: ws.input_policy.typing(), "the password field typing")
    j.type(WIFI_PW)
    j.until(lambda: ws.wifi.status()[:2] == (True, WIFI), "the console on " + WIFI)
    assert {"ssid": WIFI, "password": WIFI_PW} in host_app.moy_carts.load_wifi(str(ws.carts_root))
    j.until(lambda: sl.page == "setup" and setup_ui.s.connected, "back on the setup, joined")
    j.frame(2)
    j.tap(*j.setup("next", "Next"))
    j.until(lambda: setup_ui.s.step == "name", "the Name step")

    j.step("name the console")
    j.until(lambda: ws.input_policy.typing(), "the Name field typing")
    j.type(NAME)
    j.until(lambda: ws.system.get("name") == NAME, "the name kept")
    j.until(lambda: setup_ui.s.step == "password", "the password step")
    j.frame(2)

    if j.hand == "touch":
        j.step("skip the password")
        j.tap(*j.setup("next", "Skip"))
        assert not ssh_service.is_set(ws), "a new console has no password"
    else:
        j.step("set a password")
        j.tap(*j.setup("password_open", "Choose a password"))
        j.until(lambda: sl.page == "password", "Settings' Console password page")
        j.frame(2)
        j.tap(*j.settings_sub("pw", "Password"))
        j.until(lambda: ws.input_policy.typing(), "the Password field typing")
        j.type(CONSOLE_PW)
        j.until(lambda: sl._sub.focused() == "again", "on to Again")
        j.key(0x0D)                                 # its edit begun
        j.type(CONSOLE_PW)
        j.until(lambda: ssh_service.is_set(ws), "the password set")
        assert ssh_service.is_password(ws, CONSOLE_PW)
        j.until(lambda: sl.page == "setup" and setup_ui.s.pw_set, "back on the setup, set")
        j.tap(*j.setup("next", "Next"))
    j.until(lambda: setup_ui.s.step == "kids", "the kids desk step")
    j.frame(2)

    j.step("keep the full desk")
    j.tap(*j.setup("next", "Skip"))
    j.until(lambda: setup_ui.s.step == "make", "the Make step")
    assert not ws.kids_desk
    j.frame(2)

    j.step("make a game")
    j.tap(*j.setup("make", "Make a game"))
    j.until(lambda: getattr(ws, "editor_app", None) is not None and ws.editor_app.junior,
            "Editor Junior")
    j.until(lambda: "settings" not in ws.wm.windows, "Settings closed behind the setup")
    _own_jump(ws)
    j.until(lambda: ws.editor_app.playing(), "the game beside the rules")
    jr = ws.editor_desk.junior_view()
    assert jr.level == 1, "the starter opens on Level 2, the gap"
    j.frame(4)

    j.step("add a rule")
    j.tap(*j.tile(("rule", -1, -1)))
    j.until(lambda: jr.pick is not None, "the triggers")
    j.tap(*j.tile(("pick", "press:a")))
    j.until(lambda: [s.when for s in jr.strips()] == ["held:lr", "press:a", "always"],
            "the A rule")
    j.tap(*j.tile(("add", 1, -1)))
    j.until(lambda: jr.pick is not None, "the actions")
    j.tap(*j.tile(("pick", "jump")))
    j.until(lambda: jr.pick is None and jr.restarted, "the jump kept and the level restarted")

    j.step("play it")
    j.tap(*j.tile(("play",)))
    j.until(lambda: not ws.editor_app.playing() and ws.run.player.ns.get("level") == 1,
            "the game full screen")
    ns = ws.run.player.ns
    j.frame(10)
    _over_the_gap(j, ns)
    assert ns["level"] == 2, "Level 3: the gap was jumped"
    _built_in_as_shipped(ws)
    with open(os.path.join(ws.cart["path"], "blocks.json")) as f:
        made = f.read()
    with open(os.path.join(ws.home.starter()["path"], "blocks.json")) as f:
        assert made != f.read(), "the rule is saved in the kid's copy"


def _through_the_desk(j):
    """The setup's Make put off ("Not now"), then the first make found on
    the desk as a stranger finds it: the desk's Projects, Moy's Jump's
    card, Change, which opens the kid's own copy (the built-in stays as
    it shipped), one rule and Play. Touch on a kids desk, the keyboard and
    mouse on the grown-up one. Milestones: the setup done, on the desk, a
    game made (the one cart of the kid's own), the game running."""
    ws = j.ws
    sl = ws.settings_layer
    kids = j.hand == "touch"

    j.step("boot")
    j.until(lambda: ws.screen == "settings" and sl.page == "setup", "the setup over the desk")
    j.frame(2)
    j.step("hello")
    j.tap(*j.setup("next", "Start"))
    j.until(lambda: setup_ui.s.step == "look", "the looks")
    j.frame(2)
    j.step("pick a look")
    j.tap(*j.setup("next", "Next"))
    j.until(lambda: setup_ui.s.step == "wifi", "the Wi-Fi step")
    j.frame(2)
    j.step("skip wi-fi")
    j.tap(*j.setup("next", "Skip"))
    j.until(lambda: setup_ui.s.step == "name" and ws.input_policy.typing(),
            "the Name field typing")
    j.step("name the console")
    j.type("Moy")
    j.until(lambda: setup_ui.s.step == "password", "the password step")
    assert ws.system.get("name") == "Moy"
    j.frame(2)
    j.step("skip the password")
    j.tap(*j.setup("next", "Skip"))
    j.until(lambda: setup_ui.s.step == "kids", "the kids desk step")
    j.frame(2)
    if kids:
        j.step("a kids desk")
        j.tap(*j.setup("kids", "the Kids desk switch"))
        j.until(lambda: ws.kids_desk, "the kids desk on")
        j.frame(2)
        j.tap(*j.setup("next", "Next"))
    else:
        j.step("keep the full desk")
        j.tap(*j.setup("next", "Skip"))
    j.until(lambda: setup_ui.s.step == "make", "the Make step")
    j.frame(2)

    j.step("not now")
    j.tap(*j.setup("next", "Not now"))
    # The setup done: Settings gone, nothing made, the desk as chosen.
    j.until(lambda: "settings" not in ws.wm.windows and ws.wm.desk_open(), "the desk")
    assert sl.page != "setup" and ws.system.get("setup") is None
    assert not any(ws.carts.is_own(c) for c in ws.carts.all), "Not now makes nothing"
    # On the desk: the column the desk chose, Projects among it.
    icons = [lab for _k, _b, _lr, lab, _c in ws.wm._backdrop_layer._icon_rects()]
    assert "Make" in icons, icons
    assert ("Terminal" not in icons) == kids, icons
    j.frame(2)

    j.step("open projects")
    j.tap(*j.desk_icon("Make"))
    j.until(lambda: "projects" in ws.wm.windows and ws.projects_grid.tab == "make",
            "Projects on Make")
    j.frame(2)

    j.step("change moy's jump")
    j.tap(*j.card("Moy's Jump"))
    j.until(lambda: (ws.projects_grid.selected() or {}).get("title") == "Moy's Jump",
            "Moy's Jump picked")
    j.frame(2)
    j.tap(*j.verb("change"))
    j.until(lambda: getattr(ws, "editor_app", None) is not None and ws.editor_app.junior
            and ws.cart.get("title") == JUMP_COPY, "the kid's copy in Editor Junior")
    _own_jump(ws)
    j.until(lambda: ws.editor_app.playing(), "the game beside the rules")
    jr = ws.editor_desk.junior_view()
    assert jr.level == 1, "the copy opens on Level 2, the gap"
    j.frame(4)

    j.step("add a rule")
    j.tap(*j.tile(("rule", -1, -1)))
    j.until(lambda: jr.pick is not None, "the triggers")
    j.tap(*j.tile(("pick", "press:a")))
    j.until(lambda: [s.when for s in jr.strips()] == ["held:lr", "press:a", "always"],
            "the A rule")
    j.tap(*j.tile(("add", 1, -1)))
    j.until(lambda: jr.pick is not None, "the actions")
    j.tap(*j.tile(("pick", "jump")))
    j.until(lambda: jr.pick is None and jr.restarted, "the jump kept and the level restarted")

    j.step("play it")
    j.tap(*j.tile(("play",)))
    j.until(lambda: not ws.editor_app.playing() and ws.run.player.ns.get("level") == 1,
            "the game full screen")
    ns = ws.run.player.ns
    j.frame(10)
    _over_the_gap(j, ns)
    assert ns["level"] == 2, "Level 3: the gap was jumped"
    _built_in_as_shipped(ws)
    owns = [c["path"] for c in ws.carts.all if ws.carts.is_own(c)]
    assert owns == [ws.cart["path"]], owns
    j.end()


def _own_jump(ws):
    """What the setup's Make opened is the kid's own copy of Moy's Jump, made
    on the console and opening in the Editor the built-in names."""
    path = ws.cart.get("path")
    assert ws.cart.get("title") == JUMP_COPY, ws.cart.get("title")
    assert path != ws.home.starter()["path"] and ws.carts.is_own(ws.cart), path
    assert host_app.moy_carts.editor_of(path) == "junior"


def _built_in_as_shipped(ws):
    """Moy's Jump on the store is the seed's, byte for byte, whatever the
    kid made."""
    seed = os.path.join(ROOT, "system_carts", console_home.STARTER)
    store = ws.home.starter()["path"]
    for name in ("blocks.json", "main.py"):
        with open(os.path.join(seed, name), "rb") as a, open(os.path.join(store, name), "rb") as b:
            assert a.read() == b.read(), "the built-in's %s changed" % name


def _over_the_gap(j, ns):
    """Walk right and jump until Level 2 is behind: by the touch pad's stick
    with A tapped by a second finger, or by Right held as Z is pressed."""
    ws, drv = j.ws, j.drv
    if j.hand == "touch":
        tp = ws.tpad
        assert tp.shows(), "the touch pad stands beside the game"
        j.seen((tp.cx - tp.ring, tp.cy - tp.ring, 2 * tp.ring, 2 * tp.ring), "the stick")
        j.seen(tp.a, "A")
        drv.touch(tp.cx, tp.cy)
        j.frame()
        drv.touch_drag(tp.cx + tp.ring, tp.cy)
        j._step[1] += 1
        finger = ws.input.source("finger2")
        ax, ay = tp.a[0] + tp.a[2] // 2, tp.a[1] + tp.a[3] // 2
        for k in range(300):
            if k % 24 == 0:
                finger.contacts([(ax, ay, mi.contact_id(), mi.C_EDGE)])
                j._step[1] += 1
            elif k % 24 == 10:
                finger.contacts([])
            j.frame()
            if ns["level"] != 1:
                break
        finger.contacts([])
        drv.touch_up()
    else:
        drv.key_down(mi.KEY_RIGHT)
        j._step[2] += 1
        for k in range(300):
            if k % 24 == 0:
                drv.key_down(ord("z"))
                j._step[2] += 1
            elif k % 24 == 10:
                drv.key_up(ord("z"))
            j.frame()
            if ns["level"] != 1:
                break
        drv.key_up(ord("z"))
        drv.key_up(mi.KEY_RIGHT)
    j.frame(4)


def _handheld(j):
    """The setup on the handheld tier, 320x240, a full-screen page under the
    bar, by the stops focus walks: the T-Deck Plus's trackball and keyboard
    (`tdeck`), or the CoreS3's gamepad alone (`pad`), which skips the Wi-Fi
    and keeps the default name (its on-screen keyboard's Enter), the steps
    a pad can skip with one press. Its hand-over plays Moy's Jump, to the
    gap that ends the unfinished game; Change on its card then opens the
    kid's copy in the full Editor (Junior is the big screens',
    docs/junior_learning_2026-12.md Q11), where `_moy_faster` is."""
    ws = j.ws
    sl = ws.settings_layer
    sub = sl._sub
    pad = j.hand == "pad"
    up, down = ("up", "down") if pad else (mi.KEY_UP, mi.KEY_DOWN)

    def press():
        j.pad("a") if pad else j.key(0x0D)

    j.step("boot")
    j.until(lambda: ws.screen == "settings" and sl.page == "setup", "the setup")
    j.frame(2)

    j.step("hello")
    j.walk(sub.focused, "next", down, "Start")
    j.seen(*j.setup("next", "Start"))
    press()
    j.until(lambda: setup_ui.s.step == "look", "the looks")

    j.step("pick a look")
    j.walk(sub.focused, "next", down, "Next")
    press()
    j.until(lambda: setup_ui.s.step == "wifi", "the Wi-Fi step")

    j.step("join wi-fi")
    if pad:
        j.walk(sub.focused, "next", down, "Skip")
        press()
    else:
        j.walk(sub.focused, "wifi_open", up, "Choose a network")
        j.seen(*j.setup("wifi_open", "Choose a network"))
        press()
        j.until(lambda: sl.page == "wifi" and sub.focused() is not None, "the Wi-Fi page")
        j.walk(sub.focused, "net0/join", down, WIFI)
        j.seen(sub.box("net0/join"), WIFI)
        press()
        j.until(lambda: ws.input_policy.typing(), "the password field typing")
        j.type(WIFI_PW)
        j.until(lambda: ws.wifi.status()[:2] == (True, WIFI), "the console on " + WIFI)
        j.until(lambda: sl.page == "setup" and sub.focused() == "next", "back on the setup")
        press()
    j.until(lambda: setup_ui.s.step == "name", "the Name step")

    j.step("name the console")
    j.until(lambda: ws.input_policy.typing(), "the Name field typing")
    if pad:
        assert ws.osk.shown, "the on-screen keyboard came up for the Name"
        j.pad("start")                              # the keyboard's Enter: nothing typed, on
    else:
        j.type(NAME)
        j.until(lambda: ws.system.get("name") == NAME, "the name kept")
    j.until(lambda: setup_ui.s.step == "password", "the password step")

    j.step("skip the password")
    j.walk(sub.focused, "next", down, "Skip")
    press()
    j.until(lambda: setup_ui.s.step == "kids", "the kids desk step")
    assert not ssh_service.is_set(ws)

    j.step("keep the full desk")
    j.walk(sub.focused, "next", down, "Skip")
    press()
    j.until(lambda: setup_ui.s.step == "make", "the Make step")
    assert not ws.kids_desk

    j.step("play moy's jump")
    j.walk(sub.focused, "play", up, "Play Moy's Jump")
    j.seen(*j.setup("play", "Play Moy's Jump"))
    press()
    j.until(lambda: ws.screen == "desktop" and ws.run.player.ns.get("level") == 0,
            "Level 1 full screen")
    assert ws.cart["path"] == ws.home.starter()["path"], "the built-in, no copy made"
    ns = ws.run.player.ns
    if pad:
        j.drv.hold("right", True, source="pad")
    else:
        j.drv.key_down(mi.KEY_RIGHT)
    j._step[2] += 1
    j.until(lambda: ns["level"] == 1, "Level 2, the gap", limit=300)
    if pad:
        j.drv.hold("right", False, source="pad")
    else:
        j.drv.key_up(mi.KEY_RIGHT)

    j.step("quit")
    if pad:
        j.pad("start")
    else:
        j.super()
    j.until(lambda: ws.pause.open, "the pause menu")
    for _ in range(3):
        j.pad("down") if pad else j.key(mi.KEY_DOWN)
    press()
    j.until(lambda: ws.screen == "launcher", "the home")
    assert ws.launcher.selected()["title"] == "Moy's Jump", "its card, where it was left"

    j.step("change moy's jump")
    if pad:
        j.pad("x")
        j.until(lambda: ws.menu_ui._host.box("Change") is not None, "the card's menu")
        j.tap(*j.menu_row("Change"))
    else:
        j.key(ord("c"))
    j.until(lambda: ws.screen == "menu" and ws.cart.get("title") == JUMP_COPY, "the Editor")
    _own_jump(ws)
    assert not ws.editor_app.junior, "a handheld makes in the full Editor"
    _moy_faster(j)
    j.end()


def _rows(ws):
    u = ws.block_ui
    return [u._blk_row_text(r.block, r.is_else) if r.kind == "block" else "+"
            for r in u.blocks_ed.rows]


def walk_speed(ws):
    """Moy's walk on its page of the program the Editor holds."""
    i = _walk_row(ws)
    return None if i is None else ws.block_ui.blocks_ed.rows[i].block["p"]["args"][0]


def _walk_row(ws):
    for i, row in enumerate(ws.block_ui.blocks_ed.rows):
        b = row.block if row.kind == "block" else None
        if b and b.get("t") == "call" and b["p"].get("name") == "walk":
            return i
    return None


def _moy_faster(j):
    """The first make on a handheld (#129's "make the cat faster"): Moy's
    page, its walk's 2 tapped and 4 picked, then Play, which keeps the
    change in the kid's copy and plays it."""
    ws = j.ws
    u = ws.block_ui
    j.step("make Moy faster")
    j.until(lambda: u._host.box("obj") is not None, "the Blocks page")
    j.tap(*j.object_tab("moy"))
    j.until(lambda: walk_speed(ws) is not None, "Moy's rules")
    assert walk_speed(ws) == 2, _rows(ws)
    i = _walk_row(ws)
    j.tap(*j.block_number(i))                       # the row picked
    j.tap(*j.block_number(i))                       # and its number opened
    j.until(lambda: u.blk_pick is not None, "the number picker")
    j.frame(4)                                      # the popover settles where it opens
    j.tap(*j.pick_cell(4))
    j.until(lambda: walk_speed(ws) == 4, "Moy walking at 4")

    j.step("play it")
    j.tap(*j.editor_play())
    j.until(lambda: ws.screen != "menu" and ws.run.player.ns.get("level") == 0, "the game on Level 1")
    j.frame(10)
    _built_in_as_shipped(ws)
    with open(os.path.join(ws.cart["path"], "blocks.json")) as f:
        prog = f.read()
    assert _saved_walk(prog) == 4, "Moy's 4 is saved in the kid's copy"


def _saved_walk(text):
    """The walk's speed in a blocks.json's text: its first call of walk."""
    import json

    def calls(node):
        if isinstance(node, dict):
            if node.get("t") == "call" and node.get("p", {}).get("name") == "walk":
                yield node["p"]["args"][0]
            for v in node.values():
                yield from calls(v)
        elif isinstance(node, list):
            for v in node:
                yield from calls(v)
    return next(calls(json.loads(text)), None)


@pytest.mark.parametrize("hand", ["tdeck", "pad"])
def test_the_first_ten_minutes_on_a_handheld(tmp_path, capfd, hand):
    j = Journey(tmp_path, hand)
    _handheld(j)
    e = j.ws.settings_layer.setup.engine
    assert e.pics is None and e._x is None, "the setup, asked once, holds nothing once done"
    out = capfd.readouterr()
    with capfd.disabled():
        print("\nthe first ten minutes on a handheld, by %s:\n%s" % (hand, j.table()))
    assert "Traceback" not in out.out + out.err, out.out + out.err
    assert {s[0]: (s[1], s[2]) for s in j.log} == TAPS[hand], j.table()


@pytest.mark.parametrize("hand", ["touch", "keyboard"])
def test_the_first_ten_minutes_on_a_p4(tmp_path, capfd, hand):
    j = Journey(tmp_path, hand)
    _first_ten_minutes(j)
    j.end()
    out = capfd.readouterr()
    with capfd.disabled():
        print("\nthe first ten minutes on a P4, by %s:\n%s" % (hand, j.table()))
    assert "Traceback" not in out.out + out.err, out.out + out.err
    assert {s[0]: (s[1], s[2]) for s in j.log} == TAPS[hand], j.table()


@pytest.mark.parametrize("hand", ["touch", "keyboard"])
def test_the_first_ten_minutes_through_the_desk(tmp_path, capfd, hand):
    j = Journey(tmp_path, hand)
    _through_the_desk(j)
    out = capfd.readouterr()
    with capfd.disabled():
        print("\nthe first ten minutes through the %s desk, by %s:\n%s" % (
            "kids" if hand == "touch" else "grown-up", hand, j.table()))
    assert "Traceback" not in out.out + out.err, out.out + out.err
    assert {s[0]: (s[1], s[2]) for s in j.log} == TAPS[hand + " desk"], j.table()


def _in_window(j, target, fx, fy):
    """The point (fx, fy) of Junior's `target`, in fractions of it."""
    (x, y, w, h), _w = j.tile(target)
    return x + int(w * fx), y + int(h * fy)


def _stage(ws):
    """The box of what stands on the game's own frame: every pixel that is
    not its sky's, the top left one's; None where it is all sky."""
    cv = ws.run.canvas
    px = memoryview(bytes(cv._buf)).cast("H")
    at = [divmod(i, cv.w) for i in range(cv.w * cv.h) if px[i] != px[0]]
    return (min(x for _y, x in at), min(y for y, _x in at),
            max(x for _y, x in at), max(y for y, _x in at)) if at else None


@pytest.mark.parametrize("hand", ["touch", "keyboard"])
def test_a_new_game_on_the_kids_desk_takes_moys_three_steps(tmp_path, capfd, hand):
    """New game, an empty one: someone drawn, put on the level and made to
    move, each where Moy's hand points and nowhere else, then played: the
    stage shows them, and Right moves them."""
    j = Journey(tmp_path, hand)
    ws = j.ws
    ws.toggles.set_kids_desk(True)
    ws.settings_layer.setup_done()
    j.step("make")
    j.until(lambda: ws.screen == "desk", "the desk")
    j.tap(*j.desk_icon("Make"))
    j.until(lambda: ws.projects_grid is not None, "Make's window")
    j.frame(3)
    j.tap(*j.verb("new"))
    j.until(lambda: ws.editor_app is not None and ws.editor_app.junior and ws.editor_app.playing(),
            "an empty game in Junior")
    jr = ws.editor_desk.junior_view()
    ox, oy = ws.editor_desk._origin()

    def pointed(what):
        j.until(lambda: jr.hints.pointed() is not None, what)
        (x, y, w, h), _ring = jr.hints.pointed()
        return (ox + x, oy + y, w, h), what

    def says(n):
        assert jr.hints.current() == ("first", n, 2), jr.hints.current()

    def draw_line(target, a, b):
        x0, y0 = _in_window(j, target, *a)
        x1, y1 = _in_window(j, target, *b)
        j.drv.touch(x0, y0)
        j.frame()
        for k in range(1, 9):
            j.drv.touch_drag(x0 + (x1 - x0) * k // 8, y0 + (y1 - y0) * k // 8)
            j.frame()
        j.drv.touch_up()
        j.frame()

    j.step("draw someone")
    says(0)
    j.until(lambda: ws.run.player.ns.get("started") == 1, "the empty game running")
    assert (ws.run.canvas.w, ws.run.canvas.h) == (160, 120) and _stage(ws) is None, "plain sky"
    j.tap(*pointed("the Paint tab"))
    j.until(lambda: jr.tab == "paint", "Paint")
    says(0)
    pointed("the picture")
    draw_line(("grid",), (0.2, 0.2), (0.8, 0.8))
    says(0)                                         # a line is not someone yet
    draw_line(("grid",), (0.8, 0.2), (0.2, 0.8))

    j.step("put them on the level")
    j.until(lambda: jr.hints.current() == ("first", 1, 2), "the second step")
    j.tap(*pointed("the Map tab"))
    j.until(lambda: jr.tab == "map", "the Map")
    j.tap(*pointed("the level"))

    j.step("make them move")
    j.until(lambda: jr.hints.current() == ("first", 2, 2), "the third step")
    for what in ("the Rules tab", "their page", "+ rule", "Right held", "its +", "move right"):
        j.tap(*pointed(what))
    j.until(lambda: jr.hints.current() is None and jr.hints.pointed() is None, "Moy is done")
    assert [s.when for s in jr.strips()] == ["held:right"]

    j.step("play it")
    j.tap(*j.tile(("play",)))
    j.until(lambda: not ws.editor_app.playing() and ws.run.player.ns.get("started") == 1,
            "the game full screen")
    j.frame(4)
    was = _stage(ws)
    assert was and 3 <= was[2] - was[0] < 8 and 3 <= was[3] - was[1] < 8, "not on the stage: %r" % (was,)
    if hand == "touch":
        tp = ws.tpad
        j.drv.touch(tp.cx, tp.cy)
        j.frame()
        j.drv.touch_drag(tp.cx + tp.ring, tp.cy)
        j.frame(20)
        j.drv.touch_up()
    else:
        j.drv.key_down(mi.KEY_RIGHT)
        j.frame(20)
        j.drv.key_up(mi.KEY_RIGHT)
    now = _stage(ws)
    assert now[0] > was[0] + 8 and now[1] == was[1], "Right moved them: %r, then %r" % (was, now)
    j.end()
    out = capfd.readouterr()
    assert "Traceback" not in out.out + out.err, out.out + out.err


@pytest.mark.parametrize("mode", ["drop", "refuse"])
@pytest.mark.parametrize("hand", ["tdeck", "touch"])
def test_the_first_ten_minutes_under_the_chaos_lever(tmp_path, capfd, hand, mode):
    """The journeys with the ledger's chaos lever pulled
    (native/moy_kernel/memory_budget.md 7): every unheld cache dropped at
    each take, or every cache refused. The shell runs without its caches,
    each tap as many as with them, and nothing raises."""
    from runtime import moy_mem as mm
    was = mm.stats()
    mm.chaos(mm.CHAOS_DROP if mode == "drop" else mm.CHAOS_REFUSE)
    try:
        j = Journey(tmp_path, hand)
        if hand == "tdeck":
            _handheld(j)
        else:
            _first_ten_minutes(j)
            j.end()
    finally:
        mm.chaos(mm.CHAOS_OFF)
    out = capfd.readouterr()
    assert "Traceback" not in out.out + out.err, out.out + out.err
    assert {s[0]: (s[1], s[2]) for s in j.log} == TAPS[hand], j.table()
    now = mm.stats()
    pulled = now[10] - was[10] if mode == "drop" else now[9] - was[9]
    assert pulled > 0, "the lever reached no cache"


def test_the_starter_is_made_once(tmp_path):
    """Moy's Jump's Change and the setup's Make open one copy, the kid's
    own, however often: the first is remembered (`Home.own_starter`), a
    removed one is made again, and the built-in is never opened to change."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    font_scale=1, windowed=True, panel_diagonal_in=7.0)
    ship_shelf(ws, "device")
    opened = []
    ws.open_in_editor = lambda cart, *a, **k: opened.append(cart["path"])
    g = ws.launcher
    starter = ws.home.starter()
    g.sel = [it.get("path") for it in g.items].index(starter["path"])
    ws.home.change_selected(g)
    ws.home.change_selected(g)
    assert len(set(opened)) == 1 and opened[0] != starter["path"], opened
    owns = [c["path"] for c in ws.carts.all if ws.carts.is_own(c)]
    assert owns == opened[:1], owns
    assert ws.home.own_starter()["path"] == opened[0]
    ws.carts.delete(ws.home.own_starter())
    assert not any(ws.carts.is_own(c) for c in ws.carts.all)
    again = ws.home.own_starter()
    assert again is not None and ws.carts.is_own(again) and os.path.isdir(again["path"])


def test_calc_opens_read_only_and_make_my_own_makes_the_users_app(tmp_path):
    """Calc, the pilot of shipped apps the user makes their own (#452): the
    Apps tab offers Look inside on it, and Look inside -- or Make's tap --
    opens Calc itself read-only, copying nothing. Make my own makes one
    copy, the user's own, however often; the shipped Calc stays as it
    shipped, and the copy is an app beside it on Apps and the desk's column,
    not a game on Mine, with Change on it."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    font_scale=1, windowed=True, panel_diagonal_in=7.0)
    ship_shelf(ws, "device")
    calc = next(c for c in ws.carts.all if c["path"].endswith("/moybyte.calc.moy"))
    with open(os.path.join(calc["path"], "main.py"), "rb") as f:
        shipped = f.read()
    opened = []
    ws.open_in_editor = lambda cart, read_only=None: opened.append(
        (cart["path"], ws.looks_inside(cart) if read_only is None else read_only))
    g = ws.launcher
    ws.home.set_home_tab("apps")
    g.sel = [it.get("path") for it in g.items].index(calc["path"])
    assert ws.launcher_layer.zone_verbs() == ("open", "inside")
    ws.home.change_selected(g)
    ws.home.set_home_tab("make")
    g.sel = [it.get("path") for it in g.items].index(calc["path"])
    ws.home.launch_selected(g)
    assert opened == [(calc["path"], True)] * 2, opened
    assert not any(ws.carts.is_own(c) for c in ws.carts.all)
    ws.home.make_own(calc)
    ws.home.make_own(calc)
    assert len(opened) == 4 and opened[2] == opened[3] and opened[2][0] != calc["path"], opened
    assert opened[2][1] is False
    own = next(c for c in ws.carts.all if c["path"] == opened[2][0])
    assert ws.carts.is_own(own) and own.get("type") == "app"
    assert ws.system.get("own_copies") == {
        "moybyte.calc.moy": own["path"].rstrip("/").rsplit("/", 1)[-1]}
    with open(os.path.join(calc["path"], "main.py"), "rb") as f:
        assert f.read() == shipped
    apps = [c.get("path") for c in ws.home.launcher_items(ws.carts.all, "apps")]
    assert calc["path"] in apps and own["path"] in apps, apps
    assert own["path"] not in [c.get("path") for c in ws.home.launcher_items(ws.carts.all, "mine")]
    column = [c.get("path") for _k, _l, c in ws.wm._backdrop_layer._icon_catalog() if c]
    assert calc["path"] in column and own["path"] in column, column
    ws.home.set_home_tab("apps")
    g.sel = [it.get("path") for it in g.items].index(own["path"])
    assert ws.launcher_layer.zone_verbs() == ("open", "change")
    ws.home.change_selected(g)
    assert opened[-1] == (own["path"], False) and len(opened) == 5, opened


def test_the_users_copy_wears_the_icon_of_the_app_it_copies(tmp_path):
    """The desk's tile for the user's copy of Calc wears Calc's icon, by
    the row that keeps the copy (`Home.original_id`); a cart of the user's
    own that copies nothing keeps its own id."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    font_scale=1, windowed=True, panel_diagonal_in=7.0)
    ship_shelf(ws, "device")
    calc = next(c for c in ws.carts.all if c["path"].endswith("/moybyte.calc.moy"))
    own = ws.home.own_copy(calc)
    assert ws.home.original_id(own) == "moybyte.calc"
    assert ws.home.original_id(calc) == "moybyte.calc"
    desk = ws.wm._backdrop_layer
    key = next(k for k, _l, c in desk._icon_catalog() if c is not None and c["path"] == own["path"])
    assert key == own["id"] and desk._icon_of(key, own) == "calc"
    other = ws.carts.dup(calc)
    assert ws.home.original_id(other) == other["id"]
    assert desk._icon_of(other["id"], other) == other["id"]


@pytest.mark.parametrize("renamed", [False, True])
def test_a_copy_made_before_the_row_is_adopted(tmp_path, renamed):
    """A console set up before `starter_copy` was kept has the kid's copy of
    Moy's Jump and no row: its first Change opens that copy, by the Junior
    field the copy carries (renamed or not), and keeps the row from then
    on; no second copy is made."""
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    font_scale=1, windowed=True, panel_diagonal_in=7.0)
    ship_shelf(ws, "device")
    starter = ws.home.starter()
    old = ws.carts.dup(starter)                      # the setup's Make before the row
    if renamed:
        made = os.path.join(old["path"], "manifest.json")
        with open(made) as f:
            man = f.read()
        with open(made, "w") as f:
            f.write(man.replace(JUMP_COPY, "Moy Flies"))
        ws.carts.rescan([old["path"]])
    ws.carts.dup([c for c in ws.carts.all if c["path"].endswith("brick_siege.moy")][0])
    assert ws.system.get("starter_copy") is None
    opened = []
    ws.open_in_editor = lambda cart, *a, **k: opened.append(cart["path"])
    g = ws.launcher
    g.sel = [it.get("path") for it in g.items].index(starter["path"])
    ws.home.change_selected(g)
    assert opened == [old["path"]], opened
    assert ws.system.get("starter_copy") == old["path"].rstrip("/").rsplit("/", 1)[-1]
    owns = sorted(c["path"] for c in ws.carts.all if ws.carts.is_own(c))
    assert len(owns) == 2 and old["path"] in owns, owns


def test_a_service_that_works_past_its_slice_still_fails_a_journey(tmp_path):
    """On its own time, and no less: the first overrun is a warning, the
    second the strike a journey's record refuses."""
    from scheduler import SCHED

    def work():
        t0 = time.thread_time_ns()
        while time.thread_time_ns() - t0 < 25000000:
            pass
    j = Journey(tmp_path, "tdeck")
    SCHED.python._guarded(4242, lambda: time.sleep(0.03))
    j.errors("asleep")
    SCHED.python._guarded(4242, work)
    SCHED.python._guarded(4242, work)
    with pytest.raises(AssertionError, match="strike 1 of 3"):
        j.errors("at work")
