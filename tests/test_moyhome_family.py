"""Moy Home lived with as a family does: steps thrown by a fixed dice -- apps opened and left every
way there is, pages dragged half and back, themes, a lost network, notices, warnings, the
night clock, the bar -- and after each one Home is asked for whole (`Family.wrong`): its page, its room (the
window's own), each tile by the engine's own list, the picture against the page drawn anew, and
nothing left over.

A fault says the dice and the steps, and the line that repeats it. The suite takes the short walks;
the long one, by hand or at night:

    MOYBYTE_FAMILY=3600 .venv/bin/python -m pytest tests/test_moyhome_family.py -k long -s
    MOYBYTE_FAMILY_DICE=7 ...                       # from another dice
"""

import gc
import os
import random
import re
import tempfile
import time

import front_page
import notifications
import pytest

from runtime import host_app, ticks
from runtime.scheduler import SCHED
from runtime.toolkit import ui_draw
from pictures import apart
from test_moyhome_pages import Hand
from ws_helpers import hold_ticks, no_unlock_banner

SMOKE = "binary_sensor.hall_smoke"
FRAME = 33                          # ms of the console's clock a frame takes
LONG = int(os.environ.get("MOYBYTE_FAMILY") or 0)
DICE = int(os.environ.get("MOYBYTE_FAMILY_DICE") or 2)

# A tile by what the engine lists for it, with a value of the pretend home's.
TILE = {
    "clock": r"text='\{time\}' = '\d\d:\d\d'",
    "weather": r"text='\{sky_now\}' = '16°'",
    "temps": r"= 'Kitchen'  value='\{\.now\}' = '22°'|text='\{t1_note\}' = 'Offline'",
    "music": r"text='\{song\}' = 'Paper Boats'",
    "ask": r"button 'ask' ",
    "paint": r"button 'open_app/artwork' ",
    "art": r"button 'open_app/myart' ",
}
ALL = frozenset(TILE)

# (size, how it stands): on the desk the whole glass or a window, or a small board's.
# With each, the tiles Home has there.
STANDS = {
    ("800x1280", "glass"): ALL,
    ("1280x800", "glass"): ALL,
    ("800x1280", "window"): ALL - {"ask", "paint", "art"},
    ("1280x800", "window"): ALL,
    ("480x320", "hand"): ALL,
    ("320x240", "hand"): frozenset({"clock"}),
}


def _exec(home, src):
    assert home.lua.exec(src, "ask") is None


class Family(Hand):
    def __init__(self, tmp_path, monkeypatch, size, how, dice):
        import try_moyhome
        self.size, self.how, self.dice, self.seed = size, how, random.Random(dice), dice
        self.w, self.h = map(int, size.split("x"))
        self.did = []
        self.ws, self.home = try_moyhome.console(size, font_scale=1, save_dir=str(tmp_path), desk=how != "hand")
        self.drv = host_app.ConsoleDriver(no_unlock_banner(self.ws))
        self.now = [ticks._ticks_ms()]      # from here: the console's making took the machine's time
        hold_ticks(monkeypatch, self.now)
        self.app = self.ws.run.player
        # Home's own time goes by the frame, the clock it shows stands at noon, and its picture is
        # still: what moves by itself is no fault.
        self.say("NOW, NOON = time(), 1767182400; time = function() return NOW end; "
                 "moybyte.clock = function(z) if TODO then local f = TODO; TODO = nil; f() end "
                 "return z and NOON or NOON + NOW // 1000 end")
        self.frames(60)
        if how != "hand" and bool(self.ws.wm.windows["desktop"].full()) != (how == "glass"):
            self.ws.wm.toggle_max(self.ws.wm.windows["desktop"])
        self.say("TODO = function() home_now().shown.moving = false; ui.post('moving_is') end")     # (on its beat)
        self.frames(3)
        self.ws.look.publish()          # (made anew, as `anew` makes it, the picture is the still one)
        self.tiles = STANDS[size, how]
        self.quiet()
        for _ in range(400):            # its line to the home
            if self.home.on:
                break
            self.frames()
        self.frames(20)
        self.pid, self.was = self.app.pid, self.left()

    # -- the console's own time, and what the page says --

    def frames(self, n=1):
        for _ in range(n):
            self.now[0] += FRAME
            self.say("NOW = NOW + %d" % FRAME)
            self.drv.frame(FRAME / 1000)
            assert self.app.cart_error is None, self.app.cart_error
        time.sleep(0.001)               # (the pretend home answers in threads of its own)

    def say(self, src):
        _exec(self.app, src)

    def value(self, what):
        self.say("__R = tostring(%s)" % what)
        return self.app.lua.get_global("__R")

    def front(self):
        return self.ws.run.player is self.app and self.ws.wm.top_is("desktop")

    def listed(self):
        """What the engine holds of the page, the case that shows alone."""
        text = self.value("ui._dump()")
        at = text.find("case 'case:yes'")
        no, yes = (text, "") if at < 0 else (text[:at], text[at:])
        return yes if yes and self.value("home_now().shown.over") == "yes" else no

    def quiet(self, most=400):
        """The home answered and is asked nothing more, its link and the strip over the page (a lost link's,
        a warning's, gone a beat after it) stand as they stood for 25 frames, in which the page has slid to
        its place, and the song's cover is there: it comes last.
        Home rights itself on beats of its own, a moment late: what it shows meanwhile is the known faults' below."""
        stood, since = None, 0
        for i in range(most):
            self.frames()
            stands = (len(self.home.asked), self.value("home_now().shown.link .. home_now().shown.over"))
            if stands != stood:
                stood, since = stands, i
            if i - since < 25:
                continue
            if i >= 45 and stands[1].startswith("ok") and self.missing() <= ALL - self.tiles \
                    and ("music" not in self.tiles or self.value("home_now().shown.cover ~= nil") == "true"):
                break

    def missing(self):
        text = self.listed() if self.front() else ""
        return {t for t, says in TILE.items() if not re.search(says, text)}

    def room(self):
        return self.value("(function() local _, _, w, h = content_rect() return w .. 'x' .. h end)()")

    def true_room(self):
        ws = self.ws
        w, h = (ws.app_window_size() if ws.run.app_window_canvas else (ws.sys_canvas.w, ws.sys_canvas.h)
                if ws.run.whole else ws.app_content_rect()[2:])
        return "%dx%d" % (w, h)

    def glass(self):
        return bytes(self.drv.rgb888())

    def kept(self, was):
        """Where the picture `was` and the glass now differ, both kept to be looked at."""
        from PIL import Image, ImageChops
        a, b = (Image.frombytes("RGB", (self.w, self.h), p) for p in (was, self.glass()))
        to = os.path.join(tempfile.gettempdir(), "family_%s_%s_%d" % (self.size, self.how, self.seed))
        a.save(to + "_was.png")
        b.save(to + "_anew.png")
        return "at %r (%s_*.png)" % (ImageChops.difference(a, b).getbbox(), to)

    def left(self):
        """What must be again what it was: runs, windows, services, sockets, what asks the home."""
        ws = self.ws
        socks = 0
        for fd in os.listdir("/proc/self/fd"):
            try:
                socks += os.readlink("/proc/self/fd/" + fd).startswith("socket:")
            except OSError:
                pass
        return {"runs": [p.run.project.cart["title"] for p in ws.procs.list], "windows": sorted(getattr(ws.wm, "windows", ())),
                "processes": sorted(p.name for p in SCHED.procs.values()), "sockets": socks,
                "lines": len(self.home.on), "modal": ws.modal_layer() is not None,
                "notice": ws.notice_up is not None}

    def over(self, back=False):
        """What is there more than before, or with `back` anything that isn't as it was."""
        def moved():
            now = self.left()
            return ["left over: %s %r, before %r" % (k, now[k], v) for k, v in self.was.items()
                    if now[k] != v and (back or type(v) is not int or now[k] > v)]
        for _ in range(2000 if back else 400):      # (a notice goes, a line closes, and later is back)
            if not moved():
                break
            self.frames()
        return moved()

    def anew(self):
        """The page drawn whole, over a canvas that holds none of it: a page at rest draws nothing until
        its look is made again."""
        ws, cv = self.ws, self.ws.run.canvas
        x, y, w, h = map(int, self.value("(function() local x, y, w, h = content_rect() "
                                         "return x .. ' ' .. y .. ' ' .. w .. ' ' .. h end)()").split())
        px, wide = memoryview(cv._buf).cast("B"), 2 * cv.w
        for row in range(y, y + h):
            at = row * wide + 2 * x
            px[at:at + 2 * w] = b"\x34\x12" * w
        ws.look.publish()
        ws.relayout()
        ws.mark_dirty()
        self.frames(6)

    # -- the check --

    def wrong(self):
        out = []
        if not self.front():
            return ["%s is in front, not Home" % ((self.ws.cart or {}).get("title") if self.ws.wm.top_is("desktop")
                                                 else self.ws.wm.top_kind())]
        title, at = ui_draw.page_title(ui_draw.RUN_UI), self.where()[:2]
        if at != ("home", 0) or title != "Home":
            out.append("the page is %r, and Home says %r" % (title, at))
        if self.app.pid != self.pid:
            out.append("another run of it")
        if self.room() != self.true_room():
            out.append("its room is %s and the window's %s" % (self.room(), self.true_room()))
        gone = self.missing() ^ (ALL - self.tiles)
        if gone:
            out.append("its tiles, there or gone in %s: %s" % (self.room(), ", ".join(sorted(gone))))
        out += self.over()
        if not out:
            shows = self.glass()
            self.anew()
            if self.glass() != shows:
                out.append("the picture isn't the page's: drawn anew it is another, %s" % self.kept(shows))
        return out

    # -- there and back --

    def finger(self, *at, hold=2):
        for i, (x, y) in enumerate(at):
            (self.drv.touch_drag if i else self.drv.touch)(x, y)
            self.frames(1 if len(at) > 1 else hold)
        self.drv.touch_up()
        self.frames(2)

    def across(self, x0, x1, back=False):
        xs = [x0 + (x1 - x0) * i // 6 for i in range(7)]
        self.finger(*((x, self.h // 2) for x in xs + (xs[::-1] if back else [])))

    def back_by(self):
        """One of the ways back from what is in front, by the dice."""
        ws, win = self.ws, None
        if self.how == "hand":
            way = self.dice.choice(("leave", "home"))
            if way == "home":
                ws.home.go_home()
                self.frames(3)
                ws.home.launch_named("Moy Home")
            elif ws.wm.top_is("desktop"):
                ws.spine.exit_to_caller()
            else:
                ws.spine.exit()
            return way
        win = ws.wm.windows[ws.wm.top_kind()]
        keys = dict(ws.wm._strip_buttons(win))
        if not keys or self.dice.random() < .4 and ws.hidden_bar.covers():      # its bar is hidden, or may be brought
            ws.hidden_bar.show()
            self.frames(3)
            keys = dict(ws.wm._strip_buttons(win))
        if not keys:                    # a game on the whole glass: out by its pause card
            ws.spine.exit_to_caller()
            return "quit"
        way = "back" if "back" in keys else "close"
        r = keys[way]
        self.finger((r[0] + r[2] // 2, r[1] + r[3] // 2))
        return way

    def app_there_and_back(self):
        what = self.dice.choice(("moybyte.calc.moy", "moybyte.harpoon_pop.moy", "artwork", "myart"))
        self.say("open_app(%r)" % what)
        self.frames(self.dice.choice((2, 5, 25)))
        said = [what]
        if self.front():
            raise AssertionError("%s didn't open" % what)
        if self.dice.random() < .5:
            # (a theme that changes while another window has the focus: a known fault below)
            said.append(self.dice.choice((self.notice, self.network) + (() if self.how == "window" else (self.theme,)))())
            self.frames(self.dice.choice((1, 12)))
        for _ in range(4):
            if self.front():
                break
            said.append(self.back_by())
            self.frames(10)
        return " ".join(said)

    def theme(self):
        name, variant = self.dice.choice(("window", "moy")), self.dice.choice(("light", "dark"))
        self.ws.look.set_theme(name, persist=False, variant=variant)
        return "theme %s %s" % (name, variant)

    def notice(self):
        self.ws.notices.notice("A notice", "over the page", "warn", ms=300)
        return "notice"

    def network(self):
        """The line drops, or the home is away for a while."""
        gone = self.dice.random() < .5
        self.home.up = not gone
        for c in list(self.home.on):
            try:
                c.s.shutdown(2)
            except OSError:
                pass
        self.frames(self.dice.choice((4, 40)))
        self.home.up = True
        return "the home away" if gone else "the line dropped"

    def drag(self):
        x = self.w // 6
        x0, x1 = self.dice.choice(((x, self.w - x), (self.w - x, x)))
        half = self.dice.random() < .5
        if half:
            self.across(x0, (x0 + x1) // 2, back=True)
        else:
            self.across(x0, x1)
            self.frames(self.dice.choice((1, 15)))
            self.across(x1, x0)
        return "dragged half and back" if half else "to the side and back"

    def page(self):
        shut = {"more": "more_close", "room_open2": "room_close", "ask": "ask_close"}
        name = self.dice.choice(("more", "ask"))
        self.say("ui._fire(%r)" % name)
        self.frames(self.dice.choice((4, 9, 25)))
        self.say("ui._fire(%r)" % shut[name])
        return "page " + name

    def night(self):
        """The night clock, and the touch that ends it."""
        self.say("ui._fire('more')")
        self.frames(12)
        self.say("ui._fire('night')")
        self.frames(self.dice.choice((18, 40)))
        for _ in range(3):              # (the first touch may only light the screen)
            if self.where()[1] == 0:
                break
            self.finger((self.w // 2, self.h // 2))
            self.frames(12)
        return "night clock"

    def ended(self):
        """An app waits behind Home, brought forward over it, and is ended in the task manager."""
        self.say("open_app(%r)" % self.dice.choice(("moybyte.calc.moy", "moybyte.harpoon_pop.moy")))
        self.frames(12)
        procs = self.ws.procs
        mine = [p for p in procs.list if p.player is self.app]
        assert mine, "Home doesn't wait behind the app it opened"
        procs.switch(mine[0])
        self.frames(self.dice.choice((1, 20)))
        kept = [p.key for p in procs.list]
        for key in kept:
            procs.close_key(key)
        return "%d ended behind Home" % len(kept)

    def alone(self):
        """Another app is in front and nobody there: the console, told to start in Home, brings it back."""
        fp = self.ws.front_page
        self.say("open_app('moybyte.calc.moy')")
        self.frames(12)
        fp.pick(self.app.run.project.cart["id"])
        secs, front_page._idle_secs = front_page._idle_secs, lambda: front_page.OVER_APP + 1
        try:
            fp._look()
        finally:
            front_page._idle_secs = secs
        for _ in range(400):
            self.frames()
            if self.front():
                break
        assert self.front(), "Home didn't come back"
        fp.pick(None)
        for p in list(self.ws.procs.list):
            self.ws.procs.close(p)
        return "left alone in Calc"

    def smoke(self):
        """A warning comes up once, over what covers Home too; seen, it comes up no second time."""
        away = self.dice.random() < .5
        if away:
            self.say("open_app('moybyte.calc.moy')")
            self.frames(12)
        told = [n for n in notifications.NOTES.list if "Smoke" in n.summary]
        self.home.states[SMOKE]["state"] = "on"
        for _ in range(600):
            self.frames()
            if self.where()[1] == 1 and (self.front() or self.how == "window"):
                break
        # (a window over Home's window leaves it in sight: it stands there)
        assert self.where()[1] == 1 and (self.front() or self.how == "window"), "smoke brought no page to the front"
        more = [n for n in notifications.NOTES.list if "Smoke" in n.summary]
        assert len(more) - len(told) <= 1, "smoke was told %d times" % (len(more) - len(told))
        self.say("ui._fire('warn_seen')")
        self.frames(self.dice.choice((30, 200)))
        assert self.where()[1] == 0, "smoke came up again, seen"
        self.home.states[SMOKE]["state"] = "off"
        if not self.front():
            self.back_by()
        for p in list(self.ws.procs.list):
            self.ws.procs.close(p)
        for _ in range(200):
            self.frames()
            if self.value("home_now().shown.warned") == "":
                break
        return "smoke" + (" over Calc" if away else "")

    STEPS = (("app_there_and_back", 6), ("drag", 3), ("theme", 1), ("notice", 1), ("network", 1), ("page", 2),
             ("night", 1), ("alone", 1), ("smoke", 2), ("ended", 2))

    def walk(self, steps=None, secs=None):
        names = [n for n, many in self.STEPS for _ in range(many)]
        end = time.time() + (secs or 1e9)
        i = 0
        while (steps is None or i < steps) and time.time() < end:
            i += 1
            name = self.dice.choice(names)
            self.did.append(name)
            try:
                self.did[-1] = getattr(self, name)()
                self.quiet()
                wrong = self.wrong()
            except AssertionError as e:
                wrong = [str(e)]
            if wrong:
                pytest.fail("Home isn't whole after step %d, %s, %s, dice %d:\n  %s\nthe steps:\n  %s\nagain: "
                            "MOYBYTE_FAMILY_DICE=%d .venv/bin/python -m pytest 'tests/test_moyhome_family.py' -k %r"
                            % (i, self.size, self.how, self.seed, "\n  ".join(wrong),
                               "\n  ".join("%d %s" % x for x in enumerate(self.did, 1)), self.seed,
                               "%s-%s" % (self.size, self.how)), pytrace=False)
        assert not self.over(back=True)
        return i

    def close(self):
        self.home.close()
        self.ws.spine.exit()


@pytest.fixture
def family(tmp_path, monkeypatch):
    made = []

    def go(size, how, dice=DICE):
        made.append(Family(tmp_path / str(len(made)), monkeypatch, size, how, dice))
        return made[-1]
    yield go
    for f in made:
        f.close()


@pytest.mark.parametrize("size,how", STANDS, ids=["%s-%s" % s for s in STANDS])
def test_home_is_whole_whatever_a_family_does(family, size, how):
    f = family(size, how)
    assert not f.wrong(), "as it opened"
    f.walk(steps=10)


def test_the_keyboard_leaves_the_desk_with_the_page_that_typed(family):
    """Over a window that stands clear of the keys nothing moves when they go: the desk they lay on
    is put back all the same."""
    f = family("800x1280", "window")
    before = f.glass()
    f.say("ui._fire('ask')")
    f.frames(9)
    assert f.ws.osk.shown
    f.say("ui._fire('ask_close')")
    f.frames(30)
    assert not f.ws.osk.shown and not apart(f.glass(), before, f.ws.sys_canvas.w)


# -- known faults: each is red until what is named ends it, and then says so -----------------------

def test_a_theme_that_changes_shows_at_once(family):
    f = family("800x1280", "glass")
    f.ws.look.set_theme("moy", persist=False, variant="dark")
    f.frames(3)
    soon = f.glass()
    f.quiet()
    assert not apart(soon, f.glass(), f.ws.sys_canvas.w)


def test_a_theme_that_changes_behind_another_window(family):
    f = family("1280x800", "window")
    f.say("open_app('moybyte.calc.moy')")
    f.frames(12)
    f.ws.look.set_theme("window", persist=False, variant="dark")
    f.frames(12)
    f.back_by()
    f.quiet()
    assert not f.wrong()


@pytest.mark.skipif(not LONG, reason="MOYBYTE_FAMILY=SECONDS walks that long")
@pytest.mark.parametrize("size,how", STANDS, ids=["%s-%s" % s for s in STANDS])
def test_home_is_whole_after_a_long_time(family, size, how):
    f = family(size, how)
    print("%s %s: %d steps" % (size, how, f.walk(secs=LONG / len(STANDS))))
