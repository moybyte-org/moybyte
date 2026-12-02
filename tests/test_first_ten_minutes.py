"""The first ten minutes on a P4 (#28, #86 step 3): a brand-new console,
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

The journey: boot to the desk; the Moy menu, Settings; Name typed; Wi-Fi
joined with a password typed; a console password left unset (touch) or set
in the Terminal (keyboard: the only place one can be set today, #28);
Projects, Moy's Jump, Change, which opens Editor Junior; Level 2's gap
fixed by one rule ("A pressed -> jump") in three picks; Play, the gap
jumped and Level 3 reached. The T-Deck's 320x240 handheld tier walks the
same Settings and opens Moy's Jump in its full Editor. Every step's taps,
keys and frames and its smallest control as drawn (in mm of glass; the
desk's title-strip buttons hit wider than they draw, `_strip_button_hit`)
are recorded, the taps and keys pinned in `TAPS`, and nothing
may error on the way (the OS log's err and crit records, a traceback on
stdout, a cart's error).

`MOYBYTE_JOURNEY_SHOTS=<dir>` writes a PNG of the glass after each step.
"""

import os
import re

import pytest

from runtime import host_app
from runtime import moy_input as mi
from runtime import os_log
from runtime import ssh_service
from runtime.console_osk import K_CHAR, K_ENTER, K_PAGE, K_SHIFT, K_SPACE
from ws_helpers import ship_shelf

DT = 1 / 30
SHOTS = os.environ.get("MOYBYTE_JOURNEY_SHOTS")

# The P4 as its board wires it (device/p4_desktop.py, wire_input's
# TOUCH_BLE_INPUTS): touch in use from boot, and a keyboard's keys, on the
# source its USB and Bluetooth keyboards and mice share ("ble",
# native/p4/moy_usb/moy_usb_host.c), which is the host driver's "local".
P4_INPUTS = (("touch", "touch"), ("local", "keys"))

# The T-Deck Plus (firmware/lilygo_t_deck_plus_mainline): its keyboard and
# trackball, which the hints name ("tdeck"), and its touch panel.
TDECK_INPUTS = (("local", "tdeck"), ("touch", "touch"))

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
        "open settings": (2, 0),
        "name the console": (15, 0),      # the field; Shift, 7 letters, Space, Shift, 3; Enter
        "join wi-fi": (12, 0),            # Wi-Fi, the network, 9 letters, Enter
        "skip the password": (0, 0),
        "back to the desk": (1, 0),
        "open moy's jump": (3, 0),        # Projects, the card, Change
        "add a rule": (4, 0),             # + rule, A pressed, its +, jump
        "play it": (7, 0),                # Play; the stick held as A is tapped five times
    },
    "keyboard": {
        "boot": (0, 0),
        "open settings": (2, 0),
        "name the console": (1, 12),      # the field; the name with its Shifts, Enter
        "join wi-fi": (2, 10),
        "set a password": (2, 29),        # Terminal; `passwd`, Enter, then moonbeam42 and Enter twice; its X
        "back to the desk": (1, 0),
        "open moy's jump": (3, 0),
        "add a rule": (4, 0),
        "play it": (1, 6),                # Play; Right held as Z is pressed five times
    },
    "tdeck": {
        "boot": (0, 0),
        "open settings": (1, 6),          # the bar's Moy; down past the card's verbs; Enter
        "name the console": (0, 19),      # down to Name, Enter, the name, Enter
        "join wi-fi": (0, 17),            # up to Wi-Fi, Enter, Enter on the network, 9 letters, Enter
        "back to the home": (2, 0),       # the bar's back, twice
        "open moy's jump": (0, 9),        # E to Make thrice, Right five times, C
    },
}


class Journey:
    """One person's hand on a fresh console: on a P4, `hand` "touch" (finger
    taps, the on-screen keyboard) or "keyboard" (mouse clicks, typed keys);
    on a T-Deck, "tdeck" (its trackball and keyboard, a tap on the bar)."""

    def __init__(self, tmp_path, hand):
        self.hand = hand
        if hand == "tdeck":
            ws = self.ws = host_app.build_workstation(str(tmp_path / "carts"))
            ws.use_inputs(list(TDECK_INPUTS))
        else:
            ws = self.ws = host_app.build_workstation(
                str(tmp_path / "carts"), sys_size=(1024, 600), font_scale=1, windowed=True,
                panel_diagonal_in=7.0)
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
        if self.hand == "touch":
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
        if r is None:
            return None
        cx, cy = self.ws.wm.windows["settings"].content_rect()[:2]
        return (cx + r[0], cy + r[1], r[2], r[3])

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

    def key(self, code):
        """One key of a keyboard (the trackball's directions are the arrows,
        its click Enter): down, a frame, up, a frame."""
        self.drv.key_down(code)
        self.frame()
        self.drv.key_up(code)
        self.frame()
        self._step[2] += 1

    def walk(self, focused, want, code, what, limit=16):
        """The trackball rolled (`code`) until `focused()` is `want`, the
        focus a person watches move, then the stop it rests on seen."""
        for _ in range(limit):
            was = focused()
            if was == want:
                return
            self.key(code)
            for _ in range(8):                  # a carousel glides to its next card
                if focused() != was:
                    break
                self.frame()
        assert focused() == want, "%s: the trackball never reached %s" % (self._step[0], what)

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

    j.step("boot")
    j.until(lambda: ws.screen == "desk", "the desk")
    j.frame(2)

    j.step("open settings")
    j.tap(*j.bar("menu", "the bar's Moy"))
    j.until(lambda: ws.modal_layer() is not None, "the Moy menu")
    j.tap(*j.menu_row("Settings"))
    j.until(lambda: "settings" in ws.wm.windows, "the Settings window")
    j.frame(2)

    j.step("name the console")
    j.tap(*j.settings_row("name", "Name"))
    j.until(lambda: ws.input_policy.typing(), "the Name field typing")
    j.type(NAME)
    j.until(lambda: ws.system.get("name") == NAME, "the name kept")

    j.step("join wi-fi")
    j.tap(*j.settings_row("wifi", "Wi-Fi"))
    j.until(lambda: j.ws.settings_layer.page == "wifi", "the Wi-Fi page")
    j.until(lambda: list(ws.settings_layer.wifi.engine.s._v["nets"]), "the networks")
    j.frame(2)
    j.tap(*j.network(WIFI))
    j.until(lambda: ws.input_policy.typing(), "the password field typing")
    j.type(WIFI_PW)
    j.until(lambda: ws.wifi.status()[:2] == (True, WIFI), "the console on " + WIFI)
    assert {"ssid": WIFI, "password": WIFI_PW} in host_app.moy_carts.load_wifi(str(ws.carts_root))

    if j.hand == "touch":
        j.step("skip the password")
        assert not ssh_service.is_set(ws), "a fresh console has no password"

    j.step("back to the desk")
    j.tap(*j.window_x("settings"))
    j.until(lambda: "settings" not in ws.wm.windows, "Settings closed")

    if j.hand != "touch":
        j.step("set a password")
        j.tap(*j.desk_icon("Terminal"))
        j.until(lambda: ws.screen == "terminal", "the Terminal")
        j.frame(4)
        j.type("passwd")
        j.type(CONSOLE_PW)
        j.type(CONSOLE_PW)
        j.until(lambda: ssh_service.is_set(ws), "the password set")
        assert ssh_service.is_password(ws, CONSOLE_PW)
        j.tap(*j.window_x("terminal"))
        j.until(lambda: "terminal" not in ws.wm.windows, "the Terminal closed")

    j.step("open moy's jump")
    j.tap(*j.desk_icon("Projects"))
    j.until(lambda: "projects" in ws.wm.windows, "Projects")
    j.frame(2)
    j.tap(*j.card("Moy's Jump"))
    j.until(lambda: ws.projects_grid.items[ws.projects_grid.sel].get("title") == "Moy's Jump",
            "Moy's Jump picked")
    j.frame(2)
    j.tap(*j.verb("change"))
    j.until(lambda: getattr(ws, "editor_app", None) is not None and ws.editor_app.junior,
            "Editor Junior")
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


def test_the_first_ten_minutes_on_a_t_deck(tmp_path, capfd):
    """The same minutes on the handheld tier, 320x240, by the T-Deck Plus's
    trackball and keyboard and a tap on the bar: Settings by the Moy
    menu, Name, Wi-Fi, back to the home, Moy's Jump in the Editor from
    Make. A handheld makes in the full Editor (Junior is the big screens',
    docs/junior_learning_2026-12.md Q11), and its first make there, Level
    2's jump block, is not walked here (#28)."""
    j = Journey(tmp_path, "tdeck")
    ws = j.ws
    sl = ws.settings_layer
    down, up, right = mi.KEY_DOWN, mi.KEY_UP, mi.KEY_RIGHT

    j.step("boot")
    j.until(lambda: ws.screen == "launcher", "the home")
    j.frame(2)

    j.step("open settings")
    j.tap(*j.bar("menu", "the bar's Moy"))
    j.until(lambda: ws.modal_layer() is not None, "the Moy menu")
    j.walk(lambda: ws.sysmenu.items[ws.sysmenu.sel][-1], "Settings", down, "Settings")
    j.seen(ws.menu_ui._host.box("Settings"), "the menu's Settings")
    j.key(0x0D)
    j.until(lambda: ws.screen == "settings", "Settings")

    j.step("name the console")
    j.walk(sl._host.focused, "name", down, "Name")
    j.seen(sl._host.box("name"), "Settings' Name")
    j.key(0x0D)                                     # a focused field opens on Enter
    j.until(lambda: ws.input_policy.typing(), "the Name field typing")
    j.type(NAME)
    j.until(lambda: ws.system.get("name") == NAME, "the name kept")

    j.step("join wi-fi")
    j.walk(sl._host.focused, "wifi", up, "Wi-Fi")
    j.seen(sl._host.box("wifi"), "Settings' Wi-Fi")
    j.key(0x0D)
    j.until(lambda: sl.page == "wifi" and sl._sub.focused() is not None, "the Wi-Fi page")
    j.walk(sl._sub.focused, "net0/join", down, WIFI)
    j.seen(sl._sub.box("net0/join"), WIFI)
    j.key(0x0D)
    j.until(lambda: ws.input_policy.typing(), "the password field typing")
    j.type(WIFI_PW)
    j.until(lambda: ws.wifi.status()[:2] == (True, WIFI), "the console on " + WIFI)

    j.step("back to the home")
    for _ in range(2):                              # the Wi-Fi page, then Settings
        j.tap(ws.bar_layer.back_rect(ws.screen), "the bar's back")
        j.frame(2)
    j.until(lambda: ws.screen == "launcher", "the home")

    j.step("open moy's jump")
    j.walk(lambda: ws.launcher.tab, "make", ord("e"), "Make")    # the strip: "Q E Tabs"
    j.walk(lambda: ws.launcher.items[ws.launcher.sel].get("title"), "Moy's Jump", right,
           "Moy's Jump")
    j.key(ord("c"))                                 # the strip: "C Change"
    j.until(lambda: ws.screen == "menu" and ws.cart.get("title") == "Moy's Jump", "the Editor")
    assert not ws.editor_app.junior, "a handheld makes in the full Editor"
    j.end()
    out = capfd.readouterr()
    with capfd.disabled():
        print("\nthe first ten minutes, on a T-Deck:\n%s" % j.table())
    assert "Traceback" not in out.out + out.err, out.out + out.err
    assert {s[0]: (s[1], s[2]) for s in j.log} == TAPS["tdeck"], j.table()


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
