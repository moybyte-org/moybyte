"""Moy Home's source (tests/fixtures/apps/moyhome.moy/service.lua) and its JSON
reader against the pretend home: what it finds and what it leaves out, what it
sends, a lost link and a refused token."""

import json
import os
import random
import socket
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir, "tools"))

CART = Path(__file__).resolve().parent / "fixtures" / "apps" / "moyhome.moy"


@pytest.fixture
def run():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("no Lua runtime on this host")
    r = lua_binding.HostLuaRun(bytearray(32 * 32 * 2), 32, 32)
    import try_moyhome
    for src in ((CART / "json.lua").read_text(), try_moyhome.source()):
        assert (e := r.exec(src, "ask")) is None, e
    yield r
    r.close()


def _lua(run, src):
    err = run.exec(src, "ask")
    assert err is None, err


VALUES = [
    {"a": 1, "b": [1.5, -2e3, True, False, "x"], "c": {}}, [], [[1], {"k": "v"}],
    {"t": 'quote " back \\ slash / tab \t line \n', "u": "Grüße, 21.4 °C, 😀"}, "alone", 0]


@pytest.mark.parametrize("ascii_", [True, False])
def test_what_json_writes_is_read(run, ascii_):
    for v in VALUES:
        _lua(run, "local v, why = JSON.read(%s); __R = why or JSON.text(v)" % _quote(json.dumps(v, ensure_ascii=ascii_)))
        got = json.loads(run.get_global("__R"))
        assert got == v or (v in ([], {}) and not got) or _same(got, v), (v, got)


def _same(a, b):
    """Equal, an empty list and an empty object one in Lua."""
    if not a and not b and isinstance(a, (list, dict)) and isinstance(b, (list, dict)):
        return True
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    return a == b


def _quote(text):
    return '"' + "".join("\\%03d" % b for b in text.encode()) + '"'


@pytest.mark.parametrize("bad", ["", "{", '{"a"}', '{"a":1,}', "[1 2]", '"open', "nul", "1 2", "[" * 40])
def test_what_is_no_json_is_an_error_and_never_a_stop(run, bad):
    _lua(run, "local v, why = JSON.read(%s); __R = tostring(v) .. '|' .. tostring(why ~= nil)" % _quote(bad))
    assert run.get_global("__R") == "nil|true"


def test_a_long_list_reads_the_same_however_it_is_cut(run):
    rows = [{"entity_id": "x.%d" % i, "s": 'a "q" \\ {brace} [list] é', "n": {"d": [i]}} for i in range(40)]
    text = json.dumps(rows).encode()
    dice = random.Random(3)
    for most in (1, 7, 64, 4096):
        cuts, at = [], 0
        while at < len(text):
            n = dice.randint(1, most)
            cuts.append(text[at:at + n])
            at += n
        _lua(run, "local t = {}; local f = JSON.each(function(o) t[#t + 1] = o end)\nfor _, p in ipairs({%s}) do "
                  "f(p) end\n__R = JSON.text(t)" % ",".join('"%s"' % "".join("\\%03d" % b for b in c) for c in cuts))
        assert json.loads(run.get_global("__R")) == rows, most


# -- the source, in the app's own run ----------------------------------------------

class App:
    """Moy Home open, and a source of its own beside the page's: `heard` keeps
    what came by its id."""

    def __init__(self, tmp_path, size="1280x800", **kw):
        import try_moyhome
        from runtime import host_app
        self.ws, self.home = try_moyhome.console(size, save_dir=str(tmp_path), **kw)
        self.drv = host_app.ConsoleDriver(self.ws)
        self.frames(12)
        self.source()
        self.lua("H = {}; A = HomeAssistant({ address = %r, secret = 'home', talker = 'conversation.kitchen_helper',"
                 " heard = function(it) H[it.id] = it end })"
                 % self.home.url)

    def source(self):
        """What the service has to ask a home with, in the window's state."""
        import try_moyhome
        self.lua(try_moyhome.source())

    def frames(self, n=1):
        for _ in range(n):
            self.drv.frame(1 / 30)
            assert self.ws.run.player.cart_error is None, self.ws.run.player.cart_error

    def lua(self, src, get=None):
        run = self.ws.run.player.lua
        err = run.exec(src, "ask")
        assert err is None, err
        return run.get_global(get) if get else None

    def value(self, what):
        return self.lua("__R = tostring(%s)" % what, "__R")

    def tick(self, ms=200, until=None, most=200):
        """The source's turns, each a frame long, until `until` is true in Lua."""
        for _ in range(most):
            self.lua("A:tick(%d)" % ms)
            self.frames()
            time.sleep(0.002)
            if until and self.value("not not (%s)" % until) == "true":
                return
        assert until is None, "never came: " + until

    def arrive(self):
        """Turns until nothing asked for before is still on its way to the home,
        which counts a request as it answers it."""
        n, quiet = -1, 0
        while quiet < 50:
            self.tick(most=1)
            quiet = quiet + 1 if len(self.home.asked) == n else 0
            n = len(self.home.asked)


@pytest.fixture
def app(tmp_path):
    a = App(tmp_path)
    yield a
    a.ws.spine.exit()
    a.home.close()


def _asked(home, path):
    return [a for a in home.asked if a[1].startswith(path)]


def test_it_finds_what_it_can_show_in_a_large_house_and_nothing_else(app):
    app.home.big(900)
    app.lua("A:look(function(list, why) LIST = list; WHY = why end)")
    app.tick(until="LIST ~= nil or WHY ~= nil")
    kinds = json.loads(app.lua("local t = {}; for i, it in ipairs(LIST) do t[i] = it.id end; __R = JSON.text(t)", "__R"))
    assert kinds == ["alarm_control_panel.house", "binary_sensor.hall_smoke", "binary_sensor.kitchen_sink", "conversation.home_assistant", "conversation.kitchen_helper",
                     "cover.garage",
                     "light.all_lights", "light.bedroom_lamp", "light.hall_light", "light.kitchen_ceiling",
                     "light.kitchen_island", "light.kitchen_window", "light.living_room_floor_lamp",
                     "light.living_room_shelf", "light.porch", "lock.front_door", "media_player.kitchen", "media_player.living_room", "sensor.bedroom_temperature",
                     "sensor.kitchen_humidity", "sensor.kitchen_temperature", "sensor.living_room_humidity",
                     "sensor.living_room_temperature", "weather.home"]
    assert {"cover.bedroom_blind", "valve.water", "switch.heater"} <= set(app.home.states), "nothing to leave out"


def test_it_asks_for_the_watched_things_alone(app):
    app.lua("A:watch({ 'sensor.kitchen_temperature', 'weather.home' })")
    app.home.asked.clear()
    app.tick(until="H['weather.home'] and H['weather.home'].days and H['weather.home'].hours and "
                   "H['sensor.kitchen_temperature']")
    assert app.value("H['sensor.kitchen_temperature'].value") == str(
        float(app.home.states["sensor.kitchen_temperature"]["state"]))
    assert int(app.value("#H['weather.home'].days")) >= 5


def _the_weather(app):
    """A source of the weather alone, in Lua."""
    from runtime.scheduler import SCHED
    app.lua("moybyte.service_start = function() end")   # (Home's own service asks for the weather too)
    SCHED.stop(SCHED.find("moyhome").pid)
    return ("H = {}; A = HomeAssistant({ address = %r, secret = 'home', all = { 'weather.home' },"
            " heard = function(it) H[it.id] = it end }); A:watch({ 'weather.home' })" % app.home.url)


def test_the_weather_is_asked_anew_as_it_changes_and_soon_from_a_home_that_starts(app):
    sky, new = app.home.states.pop("weather.home"), _the_weather(app)
    app.lua(new)
    asked = lambda: len([a for a in app.home.asked if a[1] == "/api/states/weather.home"])  # noqa: E731
    app.tick(until="A.line.up and A.due['weather.home'] > 0 and not A.r")
    assert app.value("A.due['weather.home'] - A.now <= 20000") == "true" and asked()        # it said it has none
    app.home.states["weather.home"] = sky
    app.tick(until="H['weather.home'] and H['weather.home'].days")
    app.lua("A:close() " + new)
    app.tick(until="A.line.up and H['weather.home'] and H['weather.home'].days")
    app.tick(most=10)
    before = asked()
    sky["state"] = "pouring"
    app.tick(until="H['weather.home'].look == 'pouring'")
    sky["attributes"]["humidity"] = 71                  # what the page has no use for
    app.tick(most=20)
    assert asked() == before + 1


def test_a_thing_of_a_kind_it_does_not_know_is_asked_for_by_nobody(app):
    app.lua("A:watch({ 'vacuum.robot', 'conversation.other', 'nothing', 'sensor.kitchen_temperature' })")
    app.tick(until="H['sensor.kitchen_temperature']")
    app.tick(most=20)
    assert not [a for a in app.home.asked if "vacuum" in a[1] or "nothing" in a[1] or "conversation" in a[1]]


@pytest.mark.parametrize("call", [
    "A:act('lock.front_door', 'play')", "A:act('media_player.kitchen', 'unlock')",
    "A:act('alarm_control_panel.home', 'volume', 3)", "A:act('cover.garage', 'join', 'x')",
    "A:act({ 'light.hall_light', 'lock.front_door' }, 'on')", "A:act({ 'switch.heater' }, 'on')",
    "A:act({ 'light.hall_light' }, 'toggle')", "A:act('lock.front_door', 'unlock')", "A:act({ 'lock.front_door' }, 'off')",
    "A:guard('switch.heater', 'open', nil, print)", "A:guard('valve.water', 'close', nil, print)",
    "A:guard('lock.front_door', 'open', nil, print)", "A:guard('light.hall_light', 'on', nil, print)",
    "A:guard({ 'lock.front_door' }, 'unlock', nil, print)", "A:act('light.hall_light', 'play')", "A:act({}, 'off')"])
def test_nothing_but_the_verbs_of_its_own_kind_is_ever_sent(app, call):
    app.home.asked.clear()
    assert app.value(call) == "false"
    app.tick(most=10)
    # the page asks for its forecast meanwhile
    assert not [a for a in _asked(app.home, "/api/services/") if "/weather/get_forecasts" not in a[1]]


def test_a_player_s_verbs_move_it(app):
    home, room = app.home, "media_player.kitchen"
    app.lua("A:watch({ '%s' })" % room)         # on the glass: told of by the line, once that is up
    app.lua("A:act('%s', 'volume', 45); A:act('%s', 'pick', 'Kitchen Jazz')" % (room, room))
    app.tick(until="H['%s'] and H['%s'].title == 'Kitchen Jazz' and H['%s'].volume == 45" % (room, room, room))
    assert home.states[room]["attributes"]["volume_level"] == 0.45
    app.lua("A:act('%s', 'volume', 900)" % room)
    app.tick(until="H['%s'].volume == 100" % room)
    app.lua("A:act('%s', 'join', 'media_player.living_room')" % room)
    app.tick(until="#H['%s'].group == 2" % room)


def test_lamps_move_together_in_one_request(app):
    home, two = app.home, "{ 'light.kitchen_ceiling', 'light.kitchen_window' }"
    app.lua("A:watch(%s)" % two)
    app.tick(until="H['light.kitchen_ceiling'] and H['light.kitchen_window']")
    ceiling = "H['light.kitchen_ceiling']."
    assert [app.value(ceiling + k) for k in ("level", "dims", "kelvin", "lo", "hi")] == ["80", "true", "2700", "2200", "6500"]
    assert app.value("H['light.kitchen_window'].lo") == "nil"
    home.asked.clear()
    app.lua("A:act(%s, 'level', 35)" % two)
    app.tick(until="H['light.kitchen_ceiling'].level == 35 and H['light.kitchen_window'].level == 35")
    assert len(_asked(home, "/api/services/light/")) == 1
    app.lua("A:act({ 'light.kitchen_ceiling' }, 'white', 4000)")
    app.tick(until=ceiling + "kelvin == 4000")
    app.lua("A:act(%s, 'off')" % two)
    app.tick(until="not %son and %sthere" % (ceiling, ceiling))
    assert app.value(ceiling + "level") == "nil"


def test_a_lamp_that_does_not_answer_is_told_and_never_asked_twice(app):
    app.home.token = "another"
    app.lua("GONE = nil; A:act({ 'light.hall_light' }, 'off', nil, function(ok, why) GONE = ok == nil and why end)")
    app.tick(until="GONE ~= nil")
    assert app.value("GONE") == "refused"
    assert app.home.states["light.hall_light"]["state"] == "on"


def _forgets(home):
    """The home takes this screen's token no more, and closes what it let in with it."""
    home.token = "another"
    for c in list(home.on):
        c.s.shutdown(socket.SHUT_RDWR)


@pytest.mark.parametrize("length", [True, False])
def test_a_list_that_was_cut_off_is_no_list(app, length):
    """Setup would keep what was in it alone, and forget the rest of the home."""
    def instead(handler, method, path, *a):
        if path != "/api/states":
            return False
        whole = json.dumps(list(app.home.states.values())).encode()
        handler.send_response(200)
        if length:
            handler.send_header("Content-Length", str(len(whole)))
        handler.end_headers()
        handler.wfile.write(whole[:whole.index(b', {"entity_id"', len(whole) // 2)])
        handler.wfile.flush()
        handler._hang_up()
        return True
    app.home.instead = instead
    app.lua("A:look(function(items, why) N, WHY = items and #items or -1, tostring(why) end)")
    app.tick(until="N")
    assert app.value("N") == "-1", app.value("WHY")


def test_what_waits_as_the_home_refuses_is_told_so_and_so_is_what_comes_after(app):
    _forgets(app.home)
    app.lua("""TOLD = {}
        local function put(what) return function(got, why) TOLD[#TOLD + 1] = what .. (got == nil and " " .. tostring(why) or " got") end end
        A:act({ 'light.hall_light' }, 'off', nil, put('first')) A:say('pause the music', put('second')) A:look(put('third')) LATER = put('later')""")
    app.tick(until="#TOLD == 3 and A.link == 'refused'")
    assert sorted(app.value("table.concat(TOLD, ',')").split(",")) == ["first refused", "second refused", "third refused"]
    n = len(app.home.asked)
    app.lua("A:say('pause the music', LATER)")
    assert app.value("TOLD[4]") == "later refused"
    app.tick(ms=1000, most=10)
    assert not [a for a in app.home.asked[n:] if a[1].startswith("/api/conversation/")]


@pytest.mark.parametrize("what", ["/api/states/weather.home", "get_forecasts"])
def test_the_weather_is_asked_for_again_soon_where_its_answer_was_lost(app, what):
    """Its turn comes every ten minutes, and the line says all else."""
    app.lua(_the_weather(app))
    app.tick(until="A.line.up and H['weather.home'] and H['weather.home'].days and not A:busy()")
    lost = []

    def instead(handler, method, path, *a):
        if method == "LINE" or what not in path or len(lost) == 2:
            return False
        lost.append(path)
        handler._hang_up()
        return True
    app.home.instead = instead
    sky = app.home.states["weather.home"]
    sky["attributes"]["temperature"] = -5.0
    app.home.forecast = lambda kind: [{"datetime": "2027-01-02T00:00:00+00:00", "condition": "snowy", "temperature": -4.0, "templow": -9.0}]
    app.tick(until="H['weather.home'].value == -5 and H['weather.home'].days[1].lo == -9")
    assert len(lost) == 2


def test_a_lost_link_says_so_and_comes_back_by_itself(app):
    app.lua("A:watch({ 'sensor.kitchen_temperature' })")
    app.tick(until="A.link == 'ok'")
    app.home.up = False
    app.tick(ms=1000, until="A.link == 'lost'")
    app.home.up = True
    app.lua("H = {}")
    app.tick(ms=1000, until="A.link == 'ok' and H['sensor.kitchen_temperature']", most=40)


def test_all_of_it_is_asked_for_again_once_a_home_in_doubt_answers(app, monkeypatch):
    """Its answer took long and there is no line: the page shows nothing of what stood before."""
    from runtime.system import host_app
    app.lua("A.line:close() A.line = nil A:watch({ 'sensor.kitchen_temperature', 'light.hall_light' })")
    app.tick(until="H['sensor.kitchen_temperature'] and H['light.hall_light'] and not A.r")
    monkeypatch.setattr(host_app.dev_http, "auto_run", False)
    app.lua("A.due['light.hall_light'] = 0")
    app.tick(until="A.link == 'lost'")
    app.lua("H = {}")
    monkeypatch.setattr(host_app.dev_http, "auto_run", True)
    host_app.moy_http.run()
    app.tick(until="H['light.hall_light'] and H['sensor.kitchen_temperature']", most=20)        # (4 s; its turn is 30)


def test_what_a_person_asked_for_is_never_sent_again(app):
    app.home.up = False
    app.lua("A:say('pause the music', function(text, why) D = why end)")
    app.tick(until="D ~= nil")
    app.home.up = True
    app.home.asked.clear()
    app.tick(ms=1000, most=80)
    assert not _asked(app.home, "/api/conversation/")


def test_a_helper_that_thinks_for_a_minute_is_waited_for(app):
    """A request is given up after some seconds of silence, the line goes on."""
    asked = []
    app.home.instead = lambda handler, how, msg, *say: how == "LINE" and msg["type"] == "conversation/process" and not asked.append((msg, say))
    app.tick(until="A.line.up")
    app.lua("A:say('what time is it', function(text, why) D = text or why end, 'en')")
    app.tick(ms=5000, most=12)
    assert len(asked) == 1 and app.value("D") == "nil"
    msg, (say,) = asked[0]
    assert (msg["text"].split("\n")[0], msg["agent_id"], msg["language"]) == ("what time is it", "conversation.kitchen_helper", "en")
    say(id=msg["id"], type="result", success=True, result=app.home.converse(msg))
    app.tick(until="D ~= nil")
    assert app.value("D").startswith("It is ")


@pytest.mark.parametrize("line, how, why", [
    ("whole", "hangs", "no answer"), ("whole", "no", "no_valid_agent"), ("whole", "gone", "lost"),
    (None, "hangs", "no answer"), (None, "no", "answered 400"), (None, "garbage", "no answer"), (None, "gone", "lost")])
def test_a_question_says_whether_it_went_out_and_what_came_of_it(app, line, how, why):
    """"It may still happen" is for one that was sent and never answered, no other."""
    app.home.line = line
    app.lua("A:close() A = HomeAssistant({ address = A.address, secret = 'home', talker = 'conversation.kitchen_helper' })"
            " A:watch({ 'sensor.kitchen_temperature' })")
    app.tick(until="A.line.up" if line else "A.link == 'ok'")
    went = []

    def instead(handler, method, path, *more):
        msg = path if method == "LINE" else {}
        if msg.get("type") != "conversation/process" and "/conversation/" not in str(path):
            return False
        went.append(path)
        if how == "no" and msg:
            more[0](id=msg["id"], type="result", success=False, error={"code": why, "message": ""})
        elif how == "hangs":
            handler._hang_up()
        else:
            handler._say(*((400, {"message": "no"}) if how == "no" else (200, b"{")))
        return True
    app.home.instead = instead
    if how == "gone":
        app.lua("A.next = function() end if A.line then A.line:down() A.line.at = 1e12 end")
    app.lua("D = nil A:say('pause the music', function(text, w) D = tostring(w) end)")
    app.tick(until="D")
    assert app.value("D") == why and bool(went) == (how != "gone")


@pytest.mark.parametrize("line", ["whole", None])
def test_a_source_that_is_closed_tells_who_still_waits(app, line):
    """The service makes one anew by itself, as a sign-in is renewed."""
    app.home.instead = lambda handler, how, *a: how == "LINE"        # it answers nothing more
    app.home.line = line
    app.lua("A:close() A = HomeAssistant({ address = A.address, secret = 'home', talker = 'x' })")
    if line:
        app.tick(until="A.line.up")
    app.lua("""TOLD = {} local function put(what) return function(ok) TOLD[#TOLD + 1] = what .. tostring(ok) end end
        A:act({ 'light.hall_light' }, 'on', nil, put('lamp ')) A:guard('lock.front_door', 'lock', nil, put('door ')) A:say('hello', put('ask '))
        A:who(put('who ')) A:look(put('look ')) A:close()""")
    assert sorted(app.value("table.concat(TOLD, ',')").split(",")) == ["ask nil", "door nil", "lamp nil", "look nil", "who nil"]


def test_a_refused_token_stops_it_asking(app):
    _forgets(app.home)
    app.lua("A:watch({ 'sensor.kitchen_temperature' })")
    app.tick(until="A.link == 'refused'")
    app.arrive()
    n = len(app.home.asked)
    app.lua("A:look(function() end)")
    app.tick(ms=5000, most=40)
    asked = [a for a in app.home.asked[n:]]
    assert not [a for a in asked if a[1] == "/api/states/sensor.kitchen_temperature"], asked


def test_the_token_is_nowhere_the_app_keeps_things(app, tmp_path):
    word = app.home.token.encode()
    kept = [p for p in tmp_path.rglob("*") if p.is_file() and b"moyhome" not in p.name.encode()
            and "Bearer " .encode() + word in p.read_bytes()]
    assert not kept


# -- the home's own line ------------------------------------------------------

def _told(app, all_, **home):
    for k, v in home.items():
        setattr(app.home, k, v)
    app.lua("A:close(); H = {}; A = HomeAssistant({ address = A.address, secret = A.secret, talker = A.talker, "
            "heard = function(it) H[it.id] = it end, all = %s }); A:watch(%s)" % (all_, all_))


def _polls(home):
    """The things asked for one by one, but the weather, which the page asks for."""
    return [a for a in home.asked if a[0] == "GET" and "/states" in a[1] and "/weather." not in a[1]]


def test_what_changes_in_the_home_is_told_and_nothing_is_asked_for(app):
    _told(app, "{ 'sensor.kitchen_temperature', 'light.kitchen_ceiling' }")
    app.tick(until="A.line.up and H['sensor.kitchen_temperature']")
    app.home.asked.clear()
    app.home.states["sensor.kitchen_temperature"]["state"] = "25.5"
    app.tick(ms=20, until="H['sensor.kitchen_temperature'].value == 25.5")
    lamp = app.home.states["light.kitchen_ceiling"]
    lamp["state"] = "off"
    lamp["attributes"].pop("brightness")
    app.tick(ms=20, until="not H['light.kitchen_ceiling'].on")
    assert app.value("H['light.kitchen_ceiling'].level") == "nil"
    app.tick(ms=1000, most=40)
    assert not _polls(app.home)


BELL = "event.front_door"
NEWS = [("binary_sensor.hall_smoke", "on"), (BELL, "2026-12-30T12:00:00.000+00:00"),
        ("alarm_control_panel.house", "triggered"), ("lock.front_door", "unlocked"), ("cover.garage", "open"),
        ("light.kitchen_ceiling", "off"), ("media_player.living_room", "paused"), ("sensor.kitchen_temperature", "25.5")]


def test_an_answer_older_than_the_line_s_word_changes_nothing(app):
    """What is asked for while the line opens may be answered after the line has said that there is smoke."""
    app.home.put(BELL, "2026-12-30T08:00:00.000+00:00", device_class="doorbell", event_types=["ring"],
                 event_type="ring", friendly_name="Front door")
    ids = [id_ for id_, _new in NEWS]
    _told(app, "{ %s }" % ", ".join("'%s'" % i for i in ids))
    app.lua("OLD = {}")
    for id_ in ids:
        app.lua("OLD['%s'] = { A:poll('%s'), [==[%s]==] }" % (id_, id_, json.dumps(app.home.states[id_])))
    app.lua("function old(id) local was = H[id]; OLD[id][1].done(JSON.read(OLD[id][2])); return H[id] ~= was end")

    def taken():
        return [i for i in ids if app.value("old('%s')" % i) == "true"]
    assert taken() == ids                       # the first word of each: nothing else has said any
    app.tick(until="A.line.up")
    for id_, new in NEWS:
        app.lua("WAS = H['%s']" % id_)
        app.home.states[id_]["state"] = new
        app.tick(ms=20, until="H['%s'] ~= WAS" % id_)
    assert taken() == [] and app.value("H['%s'].on" % ids[0]) == "true"
    app.lua("A.line:down()")
    assert taken() == ids                       # with no line, what was asked for counts
    app.tick(ms=50, until="A.line.up", most=1200)       # ...and once it is back, what it says
    assert taken() == [] and app.value("H['%s'].on" % ids[0]) == "true"


def test_a_lamp_is_moved_by_the_line_and_its_new_state_comes_back(app):
    _told(app, "{ 'light.kitchen_ceiling' }")
    app.tick(until="A.line.up")
    app.home.asked.clear()
    app.lua("A:act({ 'light.kitchen_ceiling' }, 'level', 35)")
    app.tick(ms=20, until="H['light.kitchen_ceiling'].level == 35")
    assert [a[0] for a in app.home.asked if "/services/light/" in a[1]] == ["LINE"] and not _polls(app.home)


def test_a_line_that_broke_shows_nothing_old_and_opens_again(app):
    _told(app, "{ 'sensor.kitchen_temperature' }")
    app.tick(until="A.line.up")
    app.home.up = False
    app.tick(ms=1000, until="A.link == 'lost'")
    app.home.up = True
    app.lua("H = {}")
    app.tick(ms=50, until="A.line.up and A.link == 'ok' and H['sensor.kitchen_temperature']", most=1200)


def test_the_line_is_opened_as_soon_as_the_home_answers_again(app):
    """After a long while without the home its next try is a minute off, and by then the things come back one by one."""
    _told(app, "{ 'sensor.kitchen_temperature' }")
    app.tick(until="A.line.up")
    app.home.up = False
    app.tick(ms=1000, until="A.line.at - A.line.now > 50000", most=400)
    app.home.up = True
    app.lua("A.wait = 0")
    app.tick(ms=50, until="A.link == 'ok'", most=100)
    app.tick(ms=50, until="A.line.up", most=40)


@pytest.mark.parametrize("line", [None, "old"])
def test_a_home_without_the_line_is_asked_as_ever(app, line):
    _told(app, "{ 'sensor.kitchen_temperature', 'light.kitchen_ceiling' }", line=line)
    app.tick(until="H['sensor.kitchen_temperature'] and H['light.kitchen_ceiling']")
    assert app.value("A.line.up") == "false"
    app.lua("A:act({ 'light.kitchen_ceiling' }, 'level', 35)")
    app.tick(until="H['light.kitchen_ceiling'].level == 35")
    app.lua("A:look(function(list, why) LIST = list end)")
    app.tick(until="LIST ~= nil")
    assert app.value("LIST[1].room") == "nil"


def test_a_refused_token_is_never_tried_again_by_the_line(app):
    app.home.token = "another"
    app.home.lines.clear()
    _told(app, "{ 'sensor.kitchen_temperature' }")
    app.tick(ms=20, until="A.line.over and A.link == 'refused'")
    n = len(app.home.lines)
    app.tick(ms=5000, most=60)
    assert len(app.home.lines) == n and app.value("A.link") == "refused"


def test_the_home_says_which_room_a_thing_is_in(app):
    app.home.areas["light.porch"] = "Garden"
    app.lua("LIST = nil; A:look(function(list, why) LIST, BY = list, {}; for _, it in ipairs(list) do BY[it.id] = it end end)")
    app.tick(until="LIST ~= nil")
    assert [app.value("BY['light.%s'].room" % x) for x in ("hall_light", "porch", "all_lights")] == ["Hallway", "Garden", "nil"]
    assert app.value("rooms_of(LIST, {})[1].name") != "nil"


def test_the_rooms_of_a_large_house_are_asked_some_at_a_time(app):
    for i in range(60):
        app.home._lamp("extra_%d" % i, "Extra lamp %d" % i, 100)
        app.home.areas["light.extra_%d" % i] = "Room %d" % (i % 7)
    app.lua("MOST = 0; local rooms = A.line.rooms; A.line.rooms = function(l, ids, done) MOST = math.max(MOST, #ids) return rooms(l, ids, done) end"
            " LIST = nil; A:look(function(list, why) LIST, BY = list, {}; for _, it in ipairs(list) do BY[it.id] = it end end)")
    app.tick(until="LIST ~= nil")
    assert app.value("MOST") == "12"
    assert [app.value("BY['light.extra_%d'].room" % i) for i in range(60)] == ["Room %d" % (i % 7) for i in range(60)]


def test_a_long_message_is_read_in_short_calls(run):
    """A lamp with hundreds of effects: its state comes whole, and no call reads more than a part of it."""
    text = json.dumps({"id": 1, "type": "event", "event": {"a": {"light.a": {"s": "on", "a": {"effect_list": ["effect %d" % i for i in range(400)]}}}}})
    _lua(run, """STEPS, HEARD = 0, nil
        local box = { %s }
        moybyte = { socket = { open = function() return { state = function() return "open" end, send = function() return true end,
            close = function() end, read = function() return table.remove(box, 1) end } end } }
        L = HomeLine({ address = "http://h", step = function() STEPS = STEPS + 1 end, moved = function() end, heard = function(e) HEARD = e end })
        L:open({ "light.a" })
        for i = 1, 40 do L:talk() end
        __R = STEPS .. " " .. #HEARD.attributes.effect_list .. " " .. tostring(L.up)""" % _quote(text))
    steps, n, up = run.get_global("__R").split()
    assert int(steps) >= len(text) // 1100 and (n, up) == ("400", "true")


def test_a_message_whose_reading_was_cut_off_is_told_anew(run):
    """The console cuts a service's long call off where it is: the message it had taken is gone, and the
    line looks well."""
    assert (e := run.exec("""OPENED, HEARD, CUT, BOX = 0, {}, true, {}
        moybyte = { socket = { open = function()
            OPENED = OPENED + 1
            BOX = { '{"id":1,"type":"result","success":true}',
                    '{"id":1,"type":"event","event":{"a":{"binary_sensor.s":{"s":"on"}}}}' }
            return { state = function() return "open" end, send = function() return true end, close = function() end,
                     read = function() return table.remove(BOX, 1) end }
        end } }
        L = HomeLine({ address = "http://h", step = function() end, moved = function() end, heard = function(e)
            if CUT then CUT = false coroutine.yield() end
            HEARD[#HEARD + 1] = e.state
        end })
        L:open({ "binary_sensor.s" })
        for i = 1, 12 do coroutine.wrap(function() L:tick(1000) end)() end
        __R = OPENED .. " " .. tostring(L.up) .. " " .. table.concat(HEARD, ",")""", "ask")) is None, e
    assert run.get_global("__R") == "2 true on"


def test_a_picture_comes_in_parts_and_another_drops_the_rest(app):
    app.home.picture = b"\x89PNG" + bytes(random.Random(1).randrange(256) for _ in range(60000))
    app.lua("P, N, ENDS, READY = {}, 0, {}, false\n"
            "function PIC() A:picture('media_player.living_room', function(p) if p then P[#P + 1] = p N = N + #p end return READY end, "
            "function(ok, why) ENDS[#ENDS + 1] = why or 'whole' end) end PIC()")
    app.tick(most=30)
    assert app.value("N") == "0", "not before the last part was taken"
    app.lua("PIC() READY = true")
    app.tick(until="#ENDS == 2")
    assert app.value("table.concat(ENDS, ' ')") == "another whole" and app.value("N") == str(len(app.home.picture)) and int(app.value("#P")) > 1
    app.lua("ENDS = {} PIC() PIC()")                    # one that was not asked for yet is told so too
    assert app.value("table.concat(ENDS, ' ')") == "another"


def test_a_service_s_reading_is_cut_into_short_calls(run):
    """JSON.slowly: a forecast's length is read in steps, and as it is read at once."""
    text = json.dumps({"rows": [{"n": i, "t": "x" * 50} for i in range(200)]})
    _lua(run, "local step, n = JSON.slowly(JSON.read, %s), 0 repeat n = n + 1 through, got = step() until through __R = n .. ' ' .. JSON.text(got)" % _quote(text))
    n, back = run.get_global("__R").split(" ", 1)
    assert int(n) >= len(text) // 1100 and json.loads(back) == json.loads(text)
    _lua(run, "local step = JSON.slowly(JSON.read, '[1,') local through, got, why = step() __R = tostring(through and got == nil and why ~= nil)")
    assert run.get_global("__R") == "true"
