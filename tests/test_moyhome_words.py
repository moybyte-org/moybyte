"""Every page of Moy Home (tests/fixtures/apps/moyhome.moy) at the boards' sizes of glass and at
every text size each offers: no two texts lie over each other, and none is cut but a name, which
gives way to what it says with an ellipsis (moy_ui.h's fit tap: each text as the toolkit drew it).

MOYHOME_WORDS_SHOTS=DIR keeps a picture of each page there."""

import ctypes as c
import json
import os
import time

import pytest

import fake_home

from runtime.toolkit import layout_base, ui_draw
from test_moyhome_source import App
from ws_helpers import no_unlock_banner

# (glass, the panel's inches): the T-Deck's, the Guition S3's, the P4s'
GLASS = (("320x240", 2.8), ("480x320", 3.5), ("320x480", 3.5), ("1024x600", 7.0), ("800x1280", 10.1), ("1280x800", 10.1))
RUNS = [(size, inches, fs, theme) for size, inches in GLASS
        for fs in layout_base.font_scales(*map(int, size.split("x")))
        for theme in ("moy:light", "window:light", "printed:light")]       # Printed's words are capitals, the widest

WHOLE, ELLIPSIS, CUT = 0, 1, 2          # moy_ui.h's MOY_UI_FIT_*
TAP = c.CFUNCTYPE(None, c.c_void_p, c.c_void_p, c.c_size_t, c.c_int, c.c_int, c.c_int, c.c_int,
                  c.POINTER(c.c_int32), c.c_int, c.c_int)

# An action by its name, as a press runs it, and how often a page or a part of one was built.
SPY = """moybyte.http, moybyte.socket = nil, nil           -- the service holds the home's line, never the window
ACTS, BUILT = {}, 0
local function told(build) return function(...) BUILT = BUILT + 1 return build(...) end end
local page, switch = ui.page, ui.switch
ui.page = function(name, build, ...) return page(name, told(build), ...) end
ui.switch = function(name, ways, ...)
    local all = {}
    for k, build in pairs(ways) do all[k] = type(build) == "function" and told(build) or build end
    return switch(name, all, ...)
end
local declare = ui.action
ui.action = function(name, label, run, ...)
    ACTS[name] = run
    return declare(name, label, run, ...)
end
ui.hook("spy", function() SPY() end)
"""
# What the home or the person named: it may give way, as long as some of it is left.
NAMES = {"Paper Boats", "The Pretend Band", "Pancakes for four", "The Pretend Band \u00b7 Living room"}
LEFT = 4                                # letters
CARD = 150                              # pixels at text size 1


class Pages(App):
    def __init__(self, tmp_path, monkeypatch, size, inches, fs, theme):
        import simulate_desktop as sim
        from runtime import lua_binding
        stage = sim._stage_named_cart

        def staged(*a):
            dst = stage(*a)
            path = os.path.join(dst, "manifest.json")
            with open(path) as f:
                m = json.load(f)
            m["sources"].insert(m["sources"].index("window.lua") + 1, "spy.lua")
            with open(path, "w") as f:
                json.dump(m, f)
            with open(os.path.join(dst, "spy.lua"), "w") as f:
                f.write(SPY)
            return dst
        monkeypatch.setattr(sim, "_stage_named_cart", staged)
        super().__init__(tmp_path, size=size, font_scale=fs, theme=theme, inches=inches)
        no_unlock_banner(self.ws)
        self.fs = fs
        self.w, self.h = map(int, size.split("x"))
        self.names = NAMES | {e["attributes"]["friendly_name"] for e in self.home.states.values()}
        rooms = "Living room", "Kitchen", "Bedroom", "Hall", "Porch"
        self.names |= {n[len(room) + 1:] for n in self.names for room in rooms if n.startswith(room + " ")} | set(rooms)
        self.frames(150)                # the badge its opening found
        self.drew, self.found, self.at = [], [], ""
        lib = lua_binding._lib()
        lib.moy_ui_fit_tap.argtypes = [c.c_void_p, c.c_void_p]
        self._tap, self._lib = TAP(self._told), lib
        self._listen()
        import uitree_c
        paint = uitree_c.CEngine.paint

        def painted(*a):                # a page of the shell's own hears its texts itself, then nobody
            try:
                return paint(*a)
            finally:
                self._listen()
        monkeypatch.setattr(uitree_c.CEngine, "paint", painted)

    def _listen(self):
        self._lib.moy_ui_fit_tap(c.cast(self._tap, c.c_void_p), None)

    def close(self):
        self._listen = lambda: self._lib.moy_ui_fit_tap(None, None)
        self._listen()
        self.ws.spine.exit()
        self.home.close()

    def _told(self, _ud, p, n, x, y, w, h, clip, room, how):
        self.drew.append((c.string_at(p, n).decode("utf-8", "replace"), x, y, w, h,
                          tuple(clip[:4]) if clip else None, room, how))

    def run(self, src):
        """`src` in a handler of the app's own."""
        self.lua("SPY = function() %s end; ui.post('spy')" % src)
        self.frames(4)

    def until(self, what, most=15.0):
        t = time.time()
        while self.value("not not (%s)" % what) != "true":
            assert time.time() - t < most, (self.at, what)
            self.frames()
            time.sleep(0.004)

    def _frame(self):
        """Every text of the page as it stands. A page at rest draws none of them; one the
        pointer is drawn over draws them all."""
        self.frames(12)
        del self.drew[:]
        pointer = self.ws.pointer
        shown, pointer.visible = pointer.visible, True
        self.ws.mark_dirty()
        self.frames()
        pointer.visible = shown
        return list(dict.fromkeys(self.drew))

    def page(self, name, over=None, xs=(1 / 12, 7 / 12), still=False):
        """The page in front, from its head to its end, wherever it scrolls under a wheel at `xs`;
        `over` the first words of a dialog, whose texts alone are looked at,
        and `still` a page whose lists stand still and may go on under their cell. A page built anew
        during the look (its room or its strip moved, on a beat of the wall clock's) is looked at again:
        its lists are at their heads then, and moved under no wheel yet."""
        self.at = name
        before = len(self.found)
        for _ in range(6):
            built = self.value("BUILT")
            self._look(name, over, xs, still)
            if self.value("BUILT") == built:
                return
            del self.found[before:]
        raise AssertionError(name + " never comes to rest")

    def _look(self, name, over, xs, still):
        under, partly, seen = {}, {}, None      # under each clip, what stood where
        down = True
        for turn in range(40):
            texts = self._frame()
            if turn == 0:
                assert texts, name + " drew no text"
                self._shot(name)
            if over:
                texts = texts[[t[0].lower() for t in texts].index(over.lower()):]
            there = {t[:3] for t in texts if t[5] and t[5][1] <= t[2] and t[2] + t[4] <= t[5][3]}
            here = {}
            for t in texts:
                if t[5]:
                    here.setdefault(t[5], set()).add(t[:3])
            for clip, stood in here.items():
                under.setdefault(clip, set()).add(frozenset(stood))
            for t in texts:
                self._cut(t)
                text, x, y, w, h, clip, _room, how = t
                if clip is None or how != WHOLE or y + h // 8 >= clip[3] or y + h - h // 8 <= clip[1]:
                    continue
                if x < clip[0] or x + w > clip[2]:
                    self._say("%r is cut at its container's side: %r" % (text, t))
                if (y + h // 8 < clip[1] or y + h - h // 8 > clip[3]) and t[:3] not in there:
                    partly[text, clip] = t
            self._over(texts)
            if not down:
                break
            down = texts != seen            # at its end once back, which moves whatever scrolls
            seen = texts
            for x in xs:
                for y in (self.h * 5 // 9, self.h * 3 // 5, self.h * 9 // 10)[0 if self.h < 300 else 1:]:
                    self.drv.hover(int(self.w * x), y)
                    self.drv.wheel(0, 1 if down else -1)
                    self.frames(8)
        self.frames(30)                 # a notch glides
        self.ws.use_inputs([("local", "touch")])
        for (text, clip), t in () if still else partly.items():
            # nothing in it moved: it doesn't scroll; and what is as narrow as a card is no list
            if len(under[clip]) == 1 or clip[2] - clip[0] < CARD * self.fs:
                self._say("%r is cut by its container: %r" % (text, t))

    def _say(self, what):
        line = "%s: %s" % (self.at, what)
        if line not in self.found:
            self.found.append(line)

    def _cut(self, t):
        text, _x, _y, w, _h, _clip, room, how = t
        if how == WHOLE:
            if text.endswith("\u2026") and len(text) > 1 and not text.startswith("Looking for"):
                self._say("%r is cut" % text)           # (a key cuts its label before it draws it)
            return
        name = text.lower() in {n.lower() for n in self.names}
        if how == CUT or not name or room * len(text) < LEFT * w:
            self._say("%r is cut: %d px in a room of %d" % (text, w, room))

    def _over(self, texts):
        shown = []
        for text, x, y, w, h, clip, room, how in texts:
            if clip is None or text in ("\u2026", "..."):
                continue
            if how == ELLIPSIS:
                w = min(w, room)
            a, b = max(x, clip[0]), max(y, clip[1])
            box = a, b, min(x + w, clip[2]), min(y + h, clip[3])
            if box[2] > box[0] and box[3] > box[1]:
                shown.append((text, box, h))
        for i, (one, p, h) in enumerate(shown):
            for two, q, k in shown[i + 1:]:
                deep = min(p[3], q[3]) - max(p[1], q[1])        # (a line's rows reach a little into the next's)
                if p[0] < q[2] and q[0] < p[2] and deep * 10 > 3 * min(h, k) and (one, p[0]) != (two, q[0]):
                    self._say("%r at %r and %r at %r lie over each other" % (one, p, two, q))

    def _shot(self, name):
        out = os.environ.get("MOYHOME_WORDS_SHOTS")
        if out:
            import look_shots
            look_shots._image(self.ws).convert("RGB").save(
                os.path.join(out, "%s_%s.png" % (self.tag, name.replace(" ", "_"))))


LONG = {"Living room": "Wohnzimmer oben", "Kitchen": "Kinderbadezimmer", "Bedroom": "Hauswirtschaftsraum"}


@pytest.mark.parametrize("size,inches,fs,theme", [r for r in RUNS if r[0] != "320x240"] + [
    ("800x1280", 10.1, 2, "blocks:light"), ("320x480", 3.5, 1, "contrast:light"), ("480x800", 4.3, 1, "moy:light")],
    ids=lambda v: str(v).split(":")[0])
def test_a_room_s_long_name_stands_whole_on_home(tmp_path, monkeypatch, size, inches, fs, theme):
    """German length: on two lines where one hasn't the room, a hyphen at the break, and none cut."""
    begin = fake_home.Home.__init__

    def named(self, *a, **k):
        begin(self, *a, **k)
        for e in self.states.values():
            name = e["attributes"].get("friendly_name", "")
            for short, long in LONG.items():
                if name.startswith(short):
                    e["attributes"]["friendly_name"] = long + name[len(short):]
        self.areas = {id_: LONG.get(room, room) for id_, room in self.areas.items()}
    monkeypatch.setattr(fake_home.Home, "__init__", named)
    p = Pages(tmp_path, monkeypatch, size, inches, fs, theme)
    try:
        p.until("home_now().sky and home_now().shown.link == 'ok'")
        texts = [(t[0], t[7]) for t in p._frame()]
        shown = "".join(t.lower() for t, _ in texts).replace("-", "").replace(" ", "").replace("\u00a0", "")
        # one that two lines of the smallest cards can't hold says so by its ellipsis
        tight = (size, fs) in (("1024x600", 2), ("1280x800", 3)) or (size, theme) == ("320x480", "printed:light") \
            or (size, fs, theme) == ("800x1280", 2, "printed:light")
        for name in LONG.values() if size != "480x320" else ():         # (a list there, which scrolls)
            name = name.lower().replace(" ", "")
            assert name in shown or tight and any(name[:n] + "\u2026" in shown for n in range(10, len(name))), (name, shown)
    finally:
        p.close()


@pytest.mark.parametrize("size,inches,fs,theme", RUNS, ids=["%s-%d-%s" % (r[0], r[2], r[3].split(":")[0]) for r in RUNS])
def test_every_page_s_words_stand_whole_and_apart(tmp_path, monkeypatch, size, inches, fs, theme):
    p = Pages(tmp_path, monkeypatch, size, inches, fs, theme)
    p.tag = "%s_%d_%s" % (size, fs, theme.split(":")[0])
    try:
        shown = "home_now().shown."
        p.until("home_now().sky and %slink == 'ok'" % shown)
        p.until("%sl2 ~= '--' and home_now().shown.time ~= '--:--'" % shown)
        assert p.value("FS") == str(fs)
        p.page("home")
        p.run("ACTS.to_house()")
        p.page("house")
        p.run("ACTS.to_apps()")
        p.page("apps")
        p.run("ACTS.to_home()")
        for i in range(1, int(p.value("#home_now().rooms")) + 1):
            if p.value("#home_now().rooms[%d].lamps" % i) != "0":
                p.run("ACTS.room_open%d()" % i)
                p.page("room %d" % i)
                p.run("ui.pop()")
        p.run("home_now().doors.tick = function() end")         # its questions stand as long as they are looked at
        for name, id_ in (("a garage door's question", "cover.garage"), ("an alarm's question", "alarm_control_panel.house")):
            p.run("ACTS.guard_open({ id = '%s', name = '' })" % id_)
            p.page(name)
            p.run("ACTS.guard_no()")
        p.home.states["alarm_control_panel.house"]["state"] = "disarmed"
        p.until("#home_now().doors.acts('alarm_control_panel.house') == 2")
        p.run("ACTS.guard_open({ id = 'alarm_control_panel.house', name = '' })")
        p.page("an alarm's ways")
        p.run("ACTS.guard_shut()")
        p.run("ACTS.ask()")
        p.page("ask")
        # nothing is asked yet: an answer that came during the look would be scrolled by its wheel
        p.run("%sasked, home_now().shown.waiting, home_now().shown.said = 'What can I cook?', thinking(9), 'wait'; "
              "ui.focus('ask_close')" % shown)
        p.page("ask, waiting")
        assert p.value(shown + "said") == "wait"
        p.run("ACTS.ask_try(1)")
        p.until("%ssaid ~= 'wait'" % shown)
        steps = int(p.value(shown + "steps"))
        for i in range(1, steps + 1):
            head = [t for t in p._frame() if t[0].lower() == "step %d of %d" % (i, steps)]
            assert head and head[0][2] >= head[0][5][1], ("a step starts at its head", p.drew)
            p.page("recipe %d" % i)
            if p.value(shown + "step_secs") != "0":
                p.run("ACTS.timer_key()")
                p.page("recipe %d, timed" % i)
            p.run("ACTS.step_next()" if i < steps else "ui.pop()")
        p.page("home, timed")
        p.run("ACTS.timer_open()")
        p.page("timer")
        p.run("ACTS.timer_stop()")
        p.run("ACTS.ask()")
        p.run("ACTS.ask_try(2)")
        p.until("%ssaid ~= 'wait'" % shown)
        p.page("ask, answered")
        for k, says in enumerate(("No answer. It may still happen.", "No connection to your home.", "This console has no Wi-Fi.",
                                  "This screen's account may not do that",
                                  "Your home no longer takes this screen's token. Open Setup and sign in.")):
            p.run("%sanswer = \"%s\"; ui.pop(); ui.push('ask')" % (shown, says))
            p.page("ask, no answer %d" % k)
        p.run("ui.pop()")
        p.run("ACTS.timer_open(); home_now().shown.rung_is, home_now().shown.timer_says = 'up', \"Time's up\"")
        p.page("rung")
        p.run("ACTS.rung_ok()")
        p.run("ACTS.more()")                # behind the gear
        p.run("ACTS.arrange()")
        p.page("arrange", still=True)
        p.run("ACTS.cut_beside()")
        p.page("arrange, beside", p.value(shown + "adding"), (1 / 3,))
        p.run("ACTS.add_close()")
        p.run("ACTS.cell_swap()")
        p.page("arrange, instead", p.value(shown + "adding"), (1 / 3,))
        p.run("ACTS.add_close()")
        p.run("ACTS.arranged()")
        p.frames(10)
        p.run("ACTS.more()")
        p.run(shown + "news = '12 new things'")
        p.page("more")
        p.run("ACTS.house_open()")
        p.run(shown + "housed, home_now().shown.house_new, home_now().shown.house_is = true, true, 'Not added yet.'")
        p.page("in Home Assistant, new")
        p.run(shown + "house_new, home_now().shown.house_is = false, \"Added. Home Assistant isn't connected right now.\"")
        p.page("in Home Assistant, away")
        p.run("ACTS.more_close()")
        p.run("ACTS.more()")
        p.run("ACTS.night()")
        p.page("night", xs=())
        p.run("home_now().shown.rang = 'Front door' ui.post('bell', 'ring1')")
        p.until("ACTS.bell_seen and home_now().shown.rang ~= ''")
        p.page("doorbell")
        p.run("ACTS.bell_seen()")
        p.run("ui.push('admin')")
        p.page("admin")
        p.run("ui.pop()")
        for id_ in ("kitchen_sink", "hall_smoke"):
            p.home.states["binary_sensor." + id_]["state"] = "on"
        p.until("%swarned ~= ''" % shown, 40)
        p.frames(20)
        p.page("warning")
        p.run("ACTS.warn_seen()")
        for _ in range(4):
            if ui_draw.page_title(ui_draw.RUN_UI) != "Home":
                p.run("ui.pop()")
        assert ui_draw.page_title(ui_draw.RUN_UI) == "Home"
        p.until("%sover == 'yes'" % shown)
        p.page("home, warned")
        p.run("%swarned = 'Carbon monoxide: Living room, and 2 more warnings'" % shown)
        p.page("home, warned more")
        for id_ in ("kitchen_sink", "hall_smoke"):
            p.home.states["binary_sensor." + id_]["state"] = "off"
        p.until("%swarned == ''" % shown, 40)
        p.run("ACTS.more()")
        p.run("ACTS.again_open()")
        p.page("setup, typed")
        for offer in ("sign", "signed", "typing"):
            p.run("%soffer, home_now().shown.fresh = '%s', true" % (shown, offer))
            p.page("setup, " + offer)
        p.run("%strouble = 'That address or token can\\'t be used.'" % shown)
        p.page("setup, trouble")
        p.run("%strouble, home_now().shown.offer, home_now().shown.fresh = '', 'typed', false; ACTS.connect()" % shown)
        p.until("FOUND and #FOUND > 0")
        p.frames(10)
        p.page("found")
        p.run("ACTS.found_moved({ id = 'light.hall_light', on = true })")
        p.page("place")
    finally:
        p.close()
    assert not p.found, "%d:\n  " % len(p.found) + "\n  ".join(p.found)
