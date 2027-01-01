"""Moy Home with everything going wrong at once, by chance: the wire to its home cut, frozen, shut and answered by
others, a home whose things change, go and come back, a person who presses, and a console that puts other apps in front
and ends its page and its service. Then all is let be, and what the page shows must be how the home stands, what was
pressed must have been done once, in time and in its order, or said, and what calls somebody must have called.

    .venv/bin/python tests/test_moyhome_random.py --seeds 1-50 --rounds 30 [--real]

goes on for longer, `--real` with the pauses between two tries a home really gets."""

import argparse
import json
import math
import os
import random
import socket
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if __name__ == "__main__":
    sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from moyhome_glass import LAMP, LOCK, PLAYER, Glass  # noqa: E402
from runtime.system import notifications  # noqa: E402
from runtime.system import scheduler as S  # noqa: E402
from test_moyhome_pages import _title  # noqa: E402
from test_moyhome_service import ALARM, BELL, SMOKE, _iso, _its_time_runs  # noqa: E402,F401

SEEDS = range(1, 4)
if os.environ.get("MOYHOME_SEEDS"):
    first, _, last = os.environ["MOYHOME_SEEDS"].partition("-")
    SEEDS = range(int(first), int(last or first) + 1)
ROUNDS = int(os.environ.get("MOYHOME_ROUNDS", 4))
REAL = os.environ.get("MOYHOME_REAL") == "1"
LONG = 25.0 if REAL else 3.0            # seconds the wire may hang or be away
LATE = 5 + 4 + 3                        # a press: as long as it may wait in the app, and for a frame that took long

SINK, GARAGE, TEMP, DAMP, SKY = "binary_sensor.kitchen_sink", "cover.garage", "sensor.kitchen_temperature", "sensor.kitchen_humidity", "weather.home"
LAMPS = (LAMP, "light.kitchen_island", "light.bedroom_lamp", "light.hall_light", "light.porch")
WORDS = {"locked": "Locked", "unlocked": "Unlocked", "jammed": "Jammed", "open": "Open", "closed": "Closed", "opening": "Opening",
         "disarmed": "Off", "armed_home": "On, at home", "arming": "Turning on", "triggered": "Alarm!"}
WATCH = """ACTED, SAID, RANG = {}, {}, s.rang ~= '' and 1 or 0
local act, guard, say, ring = src.act, src.guard, tell, rang
local function kept(id, verb, v) ACTED[#ACTED + 1] = { type(id) == 'table' and 'light' or id, verb, v or 0, moybyte.clock() } end
src.act = function(h, id, verb, v, done) kept(id, verb, v) return act(h, id, verb, v, done) end
src.guard = function(h, id, verb, code, done) kept(id, verb) return guard(h, id, verb, code, done) end
tell = function(line) SAID[#SAID + 1] = { line, moybyte.clock() } return say(line) end
rang = function(it) RANG = RANG + 1 return ring(it) end
function SHOWS()
    local out = { on = {}, ids = {}, line = s.warned }
    for _, it in ipairs(warns.on) do out.on[#out.on + 1] = it.id end
    for _, it in ipairs(chosen_things()) do
        if not it.off then out.ids[#out.ids + 1] = it.id end
        local l = lights.at[it.id]
        if it.kind == 'lamp' and not it.off then out[it.id] = not (l and l.there) and 'gone' or l.on and l.level or 'off' end
        if it.kind == 'guard' and not it.off then out[it.id] = doors.word(it.id) end
    end
    for i, r in ipairs(have.rooms) do if i <= FIGURES and r.temp then out[r.temp] = s['t' .. i] end end
    out.player, out['weather.home'] = { s.room_k, s.song, s.volume, s.playing }, s.sky_now
    return JSON.text(out)
end"""


class Wire:
    """Between the app and the pretend home, both on 127.0.0.1. `way`: "open", "frozen" (no byte moves) or "shut"
    (each connection is closed at once); `cut_at`: the home's line is cut after so many bytes."""

    def __init__(self, to):
        self.to, self.way, self.cut_at, self.pairs = to, "open", None, []
        self.s = socket.create_server(("127.0.0.1", 0))
        self.url = "http://127.0.0.1:%d" % self.s.getsockname()[1]
        threading.Thread(target=self._take, daemon=True).start()

    def _take(self):
        while True:
            try:
                a, _ = self.s.accept()
            except OSError:
                return
            if self.way == "shut":
                a.close()
            else:
                threading.Thread(target=self._pair, args=(a,), daemon=True).start()

    def _pair(self, a):
        try:
            b = socket.create_connection(("127.0.0.1", self.to))
        except OSError:
            return a.close()
        self.pairs.append((a, b))
        threading.Thread(target=self._pipe, args=(a, b, False), daemon=True).start()
        self._pipe(b, a, True)

    def _pipe(self, a, b, homes):
        n = 0
        try:
            while got := a.recv(4096):
                while self.way == "frozen":
                    time.sleep(0.02)
                n += len(got)
                if homes and self.cut_at is not None and n >= self.cut_at:
                    break
                b.sendall(got)
        except OSError:
            pass
        self._end(a, b)

    @staticmethod
    def _end(*ends):
        for s in ends:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def cut(self):
        pairs, self.pairs = self.pairs, []
        for pair in pairs:
            self._end(*pair)


class Chance:
    def __init__(self, tmp_path, monkeypatch, seed):
        self.dice, self.did, self.reached, self.gone = random.Random(seed), [], [], {}
        self.mood, self.other, self.levels, self.hung = None, None, [], 0.0
        self.left = set()               # not in the home as "Make my home" was pressed: that home has them no more
        self.rings, self.rung, self.deaf = 0, 0, False
        self.used, self.theirs = set(), set()       # the levels this page set, and those an earlier one did

        def home(h):
            self.home, self.wire, self.real = h, Wire(h.server.server_address[1]), h.service
            h.url, h.service, h.instead = self.wire.url, self.service, self.instead

        def quicker(text):
            for pauses in ("{ 2000, 5000, 15000, 30000, 60000 }", "{ 2000, 5000, 10000, 30000, 60000 }"):
                assert pauses in text
                text = text if REAL else text.replace(pauses, "{ 500, 1000, 1000, 2000, 2000 }")
            assert "beats - sought > 30" in text
            return text if REAL else text.replace("beats - sought > 30", "beats - sought > 3")
        put = type(notifications.NOTES)._put

        def told(notes, n, pid, title, cart, summary, *a, **kw):
            self.rung += "at the door" in summary
            return put(notes, n, pid, title, cart, summary, *a, **kw)
        monkeypatch.setattr(type(notifications.NOTES), "_put", told)
        self.a = Glass(tmp_path, monkeypatch, home=home, service=quicker)
        self.a.whole = lambda: None             # (the service may be gone just now)
        self.window()

    # -- the home ------------------------------------------------------------

    def service(self, domain, name, data, wants):
        if domain != "weather":
            self.reached.append((time.time(), domain, name, data))
            if self.mood == "deaf":
                return 200, []
            if self.mood == "no":
                return 500, {"message": "no"}
        return self.real(domain, name, data, wants)

    def instead(self, handler, method, *a):
        if self.other is None or method == "LINE":
            return False
        status, body = self.other
        if status == 401:                       # one request's alone
            self.other = None
        handler._say(status, body, "text/html")
        return True

    def moves(self):
        d, a = self.dice, self.a
        id_ = d.choice((*LAMPS, LOCK, GARAGE, TEMP, TEMP, PLAYER, SKY, ALARM, SMOKE, SINK))
        if id_ not in self.home.states:
            return self.home.states.__setitem__(id_, self.gone.pop(id_))
        how = d.random()
        if how < 0.1:
            self.gone[id_] = self.home.states.pop(id_)
            return "goes"
        if how < 0.2:
            return a.say(id_, d.choice(("unavailable", "unknown")))
        if id_ in LAMPS:
            on, dims = d.random() < 0.6, "onoff" not in self.home.states[id_]["attributes"]["supported_color_modes"]
            a.say(id_, "on" if on else "off", brightness=d.randint(1, 255) if on and dims else None)
        elif id_ in (SMOKE, SINK):
            a.say(id_, d.choice(("on", "off", "off")))
        elif id_ == TEMP:
            a.say(id_, d.choice((str(round(d.uniform(-5, 35), 1)), "3.4028235e+38", "nan", "")))
        elif id_ == PLAYER:
            a.say(id_, d.choice(("playing", "paused", "idle")), media_title=d.choice(("Song %d" % d.randint(1, 99), 1979, None)),
                  volume_level=d.choice((None, d.randint(0, 100) / 100)))
        elif id_ == SKY:
            a.say(id_, d.choice(("sunny", "rainy")), temperature=d.choice((d.randint(-5, 35), 1e30)))
        else:
            a.say(id_, d.choice({LOCK: ("locked", "unlocked", "jammed"), GARAGE: ("open", "closed", "opening"),
                                 ALARM: ("disarmed", "armed_home", "arming", "triggered")}[id_]))
        return id_, self.home.states[id_]["state"]

    def moody(self):
        self.mood = self.dice.choice((None, "deaf", "no"))
        return self.mood

    def rings_(self):
        self.a.is_(BELL, _iso())
        self.rings += 1

    def counted(self):
        """The page's own rings, before it goes."""
        if self.a.window.lua is not None:
            self.rung += int(self.a.lua("(function() local n = RANG RANG = 0 return n end)()"))

    # -- the wire --------------------------------------------------------------

    def wired(self):
        d, w = self.dice, self.wire
        how = d.choice(("cut", "cut", "bytes", "frozen", "shut", "401", "502", "404"))
        if how == "bytes":
            w.cut_at = d.randint(0, 9000)
        elif how in ("frozen", "shut"):
            w.way, secs, t = how, d.uniform(0.2, LONG), time.time()
            if how == "shut":
                w.cut()
            self.a.rest(secs)
            self.hung += time.time() - t        # (a request made here holds the whole console up)
            w.way = "open"
            return how, round(secs, 1)
        elif how.isdigit():
            self.other = int(how), b"<html>Not your home</html>"
        w.cut()
        return how

    # -- a person --------------------------------------------------------------

    def front(self):
        a = self.a
        return a.window.lua is not None and a.window.cart_error is None and a.ws.run.player is a.window

    def window(self):
        """A page that has just begun."""
        self.a.window = self.a.ws.run.player
        assert self.a.window.lua.exec(WATCH, "watch") is None
        self.since = time.time()
        self.theirs, self.used = self.theirs | self.used, set()

    def level(self):
        """One no other press of these rounds sets."""
        self.used.add(self.levels[-1])
        return self.levels.pop()

    def presses(self):
        a, d = self.a, self.dice
        if not self.front():
            return None
        what = d.choice(("level", "level", "key", "volume", "play", "two", "door", "ask", "setup", "seen", "twice"))
        room = "home_now().rooms[%d]" % d.randint(1, int(a.lua("#home_now().rooms")))
        if what == "level":
            a.do("lights.room_level(%s, %d, true)" % (room, self.level()))
        elif what in ("key", "twice"):
            a.do(("lights.press(%s) " % room) * (2 if what == "twice" else 1))
        elif what == "volume":
            a.do("s.volume = %d HOOKS.set_volume()" % self.level())
        elif what == "play":
            a.do("ACTS.play()")
        elif what == "two":
            a.do("s.lev1 = %d HOOKS.lev_moved1() s.lev2 = %d HOOKS.lev_moved2()" % (self.level(), self.level()))
        elif what == "door":
            a.do("ACTS.guard_open({ id = '%s', name = '' })" % d.choice((LOCK, GARAGE)))
            a.rest(d.choice((0.1, 1.2, 1.2)))
            a.do(d.choice(("ACTS.guard_yes()", "ACTS.guard_yes()", "ACTS.guard_no()")))
        elif what == "ask":
            a.do("ACTS.ask() ACTS.ask_try(1)")
            a.rest(d.uniform(0, 0.5))
            self.back()
        elif what == "setup":
            a.do("ACTS.again_open()")
            if d.random() < 0.7:
                a.do("ACTS.connect()")
                a.rest(d.uniform(0, 1.5))
            if _title() == "Your home" and d.random() < 0.5:
                a.do("ACTS.found_done()")
                self.left |= set(self.gone)
                self.deaf = True
            self.back()
        elif what == "seen" and _title() == "Warning":
            a.do("ACTS.warn_seen()")
        return what

    def back(self):
        a = self.a
        for _ in range(8):
            if not a.lua("where_now()").split()[1] == "1":
                return
            if _title() == "Warning":
                a.do("ACTS.warn_seen()")
            else:
                a.ws.run.player.face.back()
            a.rest(0.1)

    # -- the console -------------------------------------------------------------

    def consoles(self):
        a, d = self.a, self.dice
        how = d.choice(("aside", "aside", "close", "stop", "start", "crash"))
        self.counted()
        self.deaf = self.deaf or how == "stop"
        if how == "aside" and self.front():
            a.ws.notices.open_beside(next(c for c in a.ws.carts.all if c["title"] == "Star Catcher"))
        elif how == "close" and self.front():
            a.ws.spine.exit_to_caller()
        elif how == "stop" and a.svc():
            S.SCHED.stop(a.svc().pid)
        elif how == "start" and not a.svc():
            S.start_cart(a.ws, next(c for c in a.ws.carts.all if c["title"] == "Moy Home"))
        elif how == "crash" and self.front():
            a.window.lua.exec("_update = function() error('gone') end", "crash")
        a.rest(d.uniform(0, 1))
        if how != "stop" and d.random() < 0.7:
            self.opened()
        return how

    def opened(self):
        a = self.a
        if self.front():
            return
        a.ws.home.launch_named("Moy Home")
        a.rest(0.1)
        a.window = a.ws.run.player
        if a.lua("SHOWS") == "nil":
            self.window()

    # -- what must hold --------------------------------------------------------------

    def states(self, id_):
        e = self.home.states.get(id_)
        return None if e is None or e["state"] in ("unavailable", "unknown") else e

    def stands(self):
        """What the page must show, by what stands in the home now."""
        want = {}
        for id_ in LAMPS:
            e = self.states(id_)
            b = e and e["attributes"].get("brightness")
            want[id_] = "gone" if not e else "off" if e["state"] != "on" else max(1, math.floor(b / 2.55 + 0.5)) if b else 100
        for id_ in (LOCK, GARAGE, ALARM):
            want[id_] = WORDS[self.states(id_)["state"]] if self.states(id_) else "Not there now"

        def degrees(v):
            try:
                v = float(v)
            except (TypeError, ValueError):
                return "--"
            return "%d\u00b0" % math.floor(v + 0.5) if abs(v) < 1e6 else "--"
        want[TEMP] = degrees((self.states(TEMP) or {}).get("state"))
        want[SKY] = degrees(self.home.states[SKY]["attributes"]["temperature"] if SKY in self.home.states else None)
        return want

    def differs(self):
        a = self.a
        got, want = json.loads(a.lua("SHOWS()")), self.stands()
        not_shown = {*LAMPS, LOCK, GARAGE, ALARM, SMOKE, SINK, TEMP, SKY} - set(got["ids"])
        assert not_shown <= self.left, ("left out", not_shown - self.left)
        bad = {k: (v, got.get(k)) for k, v in want.items() if got.get(k) != v and k not in not_shown}
        for id_ in {SMOKE, SINK, ALARM} - not_shown:
            e = self.states(id_)
            on = e and e["state"] == ("triggered" if id_ == ALARM else "on")
            if e and on != (id_ in got["on"]):
                bad[id_] = on, got["on"]
        if bool(got["on"]) != bool(got["line"]):
            bad["strip"] = got["on"], got["line"]
        room, song, volume, playing = got["player"]
        e = self.states(room)
        if e:
            title = e["attributes"].get("media_title")
            title = "" if title is None else str(title)
            loud = e["attributes"].get("volume_level")
            want = (title or ("Playing" if e["state"] == "playing" else "Nothing playing"), math.floor((loud or 0) * 100 + 0.5), e["state"] == "playing")
            if (song, volume, playing) != want:
                bad["player"] = want, (song, volume, playing)
        return bad

    def settles(self):
        a, w = self.a, self.wire
        w.way, w.cut_at, self.other, self.mood = "open", None, None, None
        self.opened()
        a.until(lambda: a.svc() is not None, 70)
        most = 75 if REAL else 20
        t = time.time()
        bad = "its link"
        while time.time() - t < most:
            a.frame()
            if a.link() == "ok" and a.lines() <= (2 if REAL else 1) and not (bad := self.differs()):       # (Setup's own stays a while)
                break
        assert a.window.cart_error is None and not bad, (bad, a.stands())
        a.rest(0.3)
        up = a.lua("warns.waits()") == "true"
        assert not up or _title() == "Warning", "a warning nobody has read is not on the page"
        a.until(lambda: a.lua("src.asking() or ''") == '', 10)         # nobody waits for ever

    def presses_came_to(self):
        """Each press of this page's: reached the home once, in its order and in time, or it was said that it didn't."""
        a = self.a
        acted, said = json.loads(a.lua("JSON.text(ACTED)")) or [], json.loads(a.lua("JSON.text(SAID)")) or []
        late = LATE + self.hung
        for domain, key, tell in (("light", "brightness_pct", "The light didn't answer"), ("media_player", "volume_level", "The speaker didn't answer")):
            pressed = [(v, at) for id_, verb, v, at in acted if verb == ("level" if domain == "light" else "volume") and v > 0]
            came = [(round(data[key] * (1 if domain == "light" else 100)), t) for t, d, _, data in self.reached if d == domain and key in data and t >= self.since]
            came = [(v, t) for v, t in came if v not in self.theirs or t > self.since + late]       # (still on its way)
            order = [v for v, _ in came]
            assert order == [v for v, _ in pressed if v in order], ("their order", pressed, came)
            for v, at in pressed:
                there = [t for w, t in came if w == v]
                assert len(there) <= 1, ("twice", v, came)
                assert not there or there[0] - at < late, ("late by %.1f" % (there[0] - at), v)
                assert there or any(line == tell and t >= at for line, t in said), ("came to nothing, unsaid", v, at, said)
        for id_ in (LOCK, GARAGE):
            n = len([1 for x in acted if x[0] == id_])
            came = [t for t, d, _, data in self.reached if data.get("entity_id") == id_ and t >= self.since]
            assert len(came) <= n, ("a door told more than it was asked", id_, n, came)
            for line, t in said:
                if line.startswith("No answer. Look at") and came:
                    asked = max((x[3] for x in acted if x[0] == id_ and x[3] <= t), default=0)
                    assert not [c for c in came if c > t + 1 + self.hung and asked == max(x[3] for x in acted if x[0] == id_)], ("after it was said it wasn't", line)

    def round(self):
        self.did, self.hung, self.deaf, rings, rung = [], 0.0, False, self.rings, self.rung
        if len(self.levels) < 12:
            self.levels, self.used, self.theirs = self.dice.sample(range(2, 100), 98), set(), set()
        for _ in range(self.dice.randint(3, 6)):
            act = self.dice.choice((self.moves, self.moves, self.moves, self.wired, self.wired, self.presses, self.presses, self.presses,
                                    self.consoles, self.moody, self.rings_))
            self.did.append((act.__name__, act()))
            self.a.rest(self.dice.choice((0, 0.05, 0.4)))
        self.settles()
        self.presses_came_to()
        self.a.do("ACTED, SAID = {}, {}")
        self.since = time.time()
        self.back()
        self.counted()
        if self.rings > rings and self.rung == rung:            # (the service may be about to tell of it)
            self.a.rest(3)
            self.counted()
        assert self.rung <= 2 * self.rings, ("told of more rings than there were", self.rings, self.rung)
        assert self.rung > rung or self.deaf or self.rings == rings, "a ring nobody heard"


@pytest.mark.parametrize("seed", SEEDS)
def test_whatever_happens_the_page_is_right_once_it_is_over(tmp_path, monkeypatch, seed):
    c = Chance(tmp_path, monkeypatch, seed)
    try:
        for n in range(ROUNDS):
            try:
                c.round()
            except AssertionError as e:
                raise AssertionError("seed %d, round %d, after %s\n%s" % (seed, n + 1, c.did, e)) from e
    finally:
        c.a.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seeds", default="1-50")
    ap.add_argument("--rounds", type=int, default=20)
    ap.add_argument("--real", action="store_true")
    o = ap.parse_args()
    os.environ.update(MOYHOME_SEEDS=o.seeds, MOYHOME_ROUNDS=str(o.rounds), MOYHOME_REAL="1" if o.real else "0")
    sys.exit(pytest.main(["-q", "-p", "no:cacheprovider", "--tb=short", os.path.abspath(__file__)]))
