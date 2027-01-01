"""Moy Home asks before it moves a lock, a garage door or an alarm (doors.lua): the question by
itself, and on the glass against a pretend home (tests/fake_home.py)."""

import json
from pathlib import Path

import pytest

from fake_home import CODE
from test_moyhome_pages import Hand, _set_up, _until
from test_moyhome_words import SPY

CART = Path(__file__).parent / "fixtures" / "apps" / "moyhome.moy"
LOCK = "{ id = 'lock.a', name = 'Front door', there = true, of = 'lock', is = '%s', can = 0 }"
ALARM = "{ id = 'alarm', name = 'House alarm', there = true, of = 'alarm', is = '%s', can = 3, code = 'digits', arms = %s }"


@pytest.fixture
def ask():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("no Lua runtime on this host")
    run = lua_binding.HostLuaRun(bytearray(32 * 32 * 2), 32, 32)

    def do(src):
        assert (e := run.exec(src, "ask")) is None, e

    def value(src):
        do("__R = tostring(%s)" % src)
        return run.get_global("__R")
    do((CART / "doors.lua").read_text())
    do("""SENT, SAID, CLOSED = {}, {}, 0
          G = Guards({ told = function() end, closed = function(line) CLOSED = CLOSED + 1 SAID[#SAID + 1] = line end,
                       said = function(line) SAID[#SAID + 1] = line end,
                       send = function(id, verb, code, done) SENT[#SENT + 1] = id .. ' ' .. verb .. ' ' .. tostring(code) DONE = done end })
          function LAST() return SAID[#SAID] end""")
    do.value = value
    do("G.heard(%s)" % (LOCK % "locked"))
    return do


def test_yes_counts_only_after_a_moment_and_once(ask):
    assert ask.value("G.raise('lock.a', 'unlock')") == "true"
    assert ask.value("G.now().ask") == "Unlock Front door?" and ask.value("G.now().is") == "Now: Locked"
    assert ask.value("G.yes('')") == "false"            # a second tap
    ask("G.tick(750)")
    assert ask.value("G.yes('')") == "false" and ask.value("#SENT") == "0"
    ask("G.tick(250)")
    assert ask.value("G.yes('')") == "true" and ask.value("G.yes('')") == "false"
    assert ask.value("#SENT") == "1" and ask.value("SENT[1]") == "lock.a unlock nil"


@pytest.mark.parametrize("over", ["G.drop()", "for i = 1, 80 do G.tick(250) end",
                                  "G.heard(%s)" % (LOCK % "unlocked"), "G.heard({ id = 'lock.a', kind = 'guard' })"],
                         ids=["no", "time", "moved", "gone"])
def test_a_question_that_is_over_sends_nothing(ask, over):
    ask("G.raise('lock.a', 'unlock') G.tick(2000)")
    ask(over)
    assert ask.value("G.now()") == "nil" and ask.value("CLOSED") == "1"
    assert ask.value("G.yes('')") == "false" and ask.value("#SENT") == "0"


def test_it_tells_what_became_of_it(ask):
    def asked(then):
        ask("SAID = {} G.heard(%s) G.raise('lock.a', 'unlock') G.tick(1000) G.yes('')" % (LOCK % "locked"))
        ask(then)
        return ask.value("LAST()")
    assert asked("") == "Asked. Waiting for Front door"
    assert asked("DONE(nil, 'home_assistant_error')") == "Home Assistant said no. Front door: Locked"
    assert asked("DONE(nil, 'unauthorized')") == "This screen's account may not do that"
    assert asked("DONE(nil, 'no answer')") == asked("DONE(nil, 'lost')") == "No answer. Look at Front door yourself"
    assert asked("DONE(true) G.heard(%s) G.heard(%s)" % (LOCK % "unlocking", LOCK % "unlocked")) == ""
    assert asked("G.heard(%s) G.heard(%s)" % (LOCK % "unlocking", LOCK % "jammed")) == "Front door is jammed"
    assert asked("G.heard(%s) G.heard(%s)" % (LOCK % "unlocking", LOCK % "locked")) == "It went back. Front door: Locked"
    assert asked("DONE(true) for i = 1, 180 do G.tick(250) end") == "Nothing moved. Front door: Locked"
    assert asked("DONE(true) G.heard(%s) for i = 1, 400 do G.tick(250) end" % (LOCK % "unlocking")) == "Asked. Waiting for Front door"
    # Asked again before the news of the first: the question that news ends says why it went.
    assert asked("G.raise('lock.a', 'unlock') G.heard(%s)" % (LOCK % "unlocked")) == "It moved meanwhile. Front door: Unlocked"


def test_the_home_s_code_goes_with_the_one_command(ask):
    ask("G.heard(%s) G.raise('alarm', 'off') G.tick(1000)" % (ALARM % ("armed_home", "false")))
    assert ask.value("G.now().code") == "digits"
    assert ask.value("G.yes('')") == "false" and ask.value("G.yes('77')") == "true"
    assert ask.value("SENT[1]") == "alarm off 77"
    ask("DONE(nil, 'service_validation_error')")
    assert ask.value("LAST()") == "Home Assistant didn't take that code"
    for arms, code in (("false", "nil"), ("true", "digits")):       # some want it to be turned on too
        ask("G.heard(%s) G.raise('alarm', 'away')" % (ALARM % ("disarmed", arms)))
        assert ask.value("G.now().code") == code and ask.value("G.now().ask") == "Turn on House alarm, away?"


def test_only_what_the_thing_can_do_now_is_asked(ask):
    acts = "(function() local t = {} for i, a in ipairs(G.acts('%s')) do t[i] = a[1] end return table.concat(t, ' ') end)()"
    for of, is_, can, want in (("lock", "locked", 0, "unlock"), ("lock", "jammed", 0, "unlock lock"), ("lock", "locking", 0, ""),
                               ("garage", "closed", 3, "open"), ("garage", "open", 1, ""), ("gate", "opening", 3, ""),
                               ("alarm", "disarmed", 5, "home night"), ("alarm", "triggered", 5, "off"), ("alarm", "arming", 5, "off")):
        ask("G.heard({ id = 'x', name = 'X', there = true, of = '%s', is = '%s', can = %d })" % (of, is_, can))
        assert ask.value(acts % "x") == want, (of, is_)
    ask("G.heard({ id = 'x', name = 'X', there = false, of = 'lock', is = 'unavailable', can = 0 })")
    assert ask.value(acts % "x") == "" and ask.value("G.word('x')") == "Not there now"


@pytest.mark.parametrize("form,code", [("number", "digits"), ("text", "text"), (r"^\d{4}$", "digits"), ("[0-9]{4,8}", "digits"),
                                       (r"^[a-z]+$", "text"), (None, "nil")])
def test_a_code_s_form_picks_its_keys(app, form, code):
    app.home.put("lock.front_door", "locked", code_format=form, supported_features=0, friendly_name="Front door")
    app.source()
    app.lua("H = {}; B = HomeAssistant({ address = %r, secret = 'home', all = { 'lock.front_door' },"
            " heard = function(it) H[it.id] = it end }); B:watch({ 'lock.front_door' })" % app.home.url)
    for _ in range(300):
        app.lua("B:tick(200)")
        app.frames()
        if app.value("H['lock.front_door'] ~= nil") == "true":
            break
    assert app.value("H['lock.front_door'].code") == code


@pytest.fixture
def app(tmp_path):
    a = Hand(tmp_path)
    yield a
    a.ws.spine.exit()
    a.home.close()


SHOWN = "home_now().shown."


def _run(a, src):
    a.lua("SPY = function() %s end; ui.post('spy')" % src)
    a.frames(4)


@pytest.fixture
def glass(tmp_path, monkeypatch):
    import simulate_desktop as sim
    stage = sim._stage_named_cart

    def staged(*a):                     # with a way into the app's handlers
        dst = Path(stage(*a))
        m = json.loads((dst / "manifest.json").read_text())
        m["sources"].insert(m["sources"].index("window.lua") + 1, "spy.lua")
        (dst / "manifest.json").write_text(json.dumps(m))
        (dst / "spy.lua").write_text(SPY)
        return str(dst)
    monkeypatch.setattr(sim, "_stage_named_cart", staged)
    a = Hand(tmp_path)
    a.dir = tmp_path
    a.asked = lambda: [x for x in a.home.asked if x[1].startswith("/api/services/") and "weather" not in x[1]]
    _until(a, lambda: a.value(SHOWN + "link") == "ok")
    _run(a, "ACTS.to_house()")
    yield a
    a.ws.spine.exit()
    a.home.close()


def _open(a, id_):
    _run(a, "ACTS.guard_open({ id = '%s', name = '' })" % id_)


def _yes(a):
    _until(a, lambda: a.value(SHOWN + "yes_on") == "true")
    _run(a, "ACTS.guard_yes()")


def test_a_garage_door_opens_after_a_yes(glass):
    _open(glass, "cover.garage")
    assert glass.where()[1] == 1 and glass.value(SHOWN + "ask_first") == "Open Garage door?"
    _run(glass, "ACTS.guard_yes()")                     # the finger's second tap
    assert glass.where()[1] == 1 and not glass.asked()
    _yes(glass)
    _until(glass, lambda: glass.home.states["cover.garage"]["state"] == "open")
    assert glass.where()[:2] == ("house", 0)
    assert [x[1:] for x in glass.asked()] == [("/api/services/cover/open_cover", {"entity_id": "cover.garage"})]


def test_no_and_back_and_somebody_else_s_hand_send_nothing(glass):
    _open(glass, "lock.front_door")
    _run(glass, "ACTS.guard_no()")
    assert glass.where()[:2] == ("house", 0)
    _open(glass, "lock.front_door")
    _run(glass, "ui.pop()")
    _until(glass, lambda: glass.value("home_now().doors.now()") == "nil")      # (the beat hears of Back)
    assert glass.where()[:2] == ("house", 0)
    _open(glass, "lock.front_door")
    glass.home.states["lock.front_door"]["state"] = "unlocked"
    _until(glass, lambda: glass.where()[1] == 0)
    assert glass.value(SHOWN + "word") == "It moved meanwhile. Front door: Unlocked"
    assert not glass.asked()


@pytest.mark.parametrize("place", ["house", "home"])
def test_news_in_the_moment_a_question_opens_takes_the_question_alone(glass, place):
    _run(glass, "ACTS.to_%s()" % place)
    glass.frames(30)
    # The question and the news of its thing, one handler after the other in one frame.
    glass.lua("""SPY = function()
                     SPY = function()
                         home_now().doors.heard({ id = 'lock.front_door', kind = 'guard', name = 'Front door', there = true,
                                                  of = 'lock', is = 'unlocked', can = 0 })
                     end
                     ACTS.guard_open({ id = 'lock.front_door', name = '' })
                 end
                 ui.post('spy') ui.post('spy')""")
    glass.frames(30)
    assert glass.where()[:2] == (place, 0)
    assert glass.value(SHOWN + "ask_first") == "Unlock Front door?"
    assert glass.value(SHOWN + "word") == "It moved meanwhile. Front door: Unlocked"


def test_an_alarm_takes_the_home_s_code_and_nothing_keeps_it(glass):
    def off(code):
        _open(glass, "alarm_control_panel.house")
        assert glass.value(SHOWN + "ask_first") == "Turn off House alarm?"
        glass.frames(60)
        assert glass.value(SHOWN + "yes_on") == "false"         # none typed
        _run(glass, SHOWN + "code = '%s'" % code)
        _yes(glass)
        assert glass.value(SHOWN + "code") == ""
    off("1111")
    _until(glass, lambda: glass.value(SHOWN + "word") == "Home Assistant didn't take that code")
    off(CODE)
    _until(glass, lambda: glass.home.states["alarm_control_panel.house"]["state"] == "disarmed")
    kept = [p for p in glass.dir.rglob("*") if p.is_file() and CODE.encode() in p.read_bytes()]
    assert not [p for p in kept if p.parent.name != "moyhome.moy"], kept
    _until(glass, lambda: glass.value("home_now().doors.word('alarm_control_panel.house')") == "Off")    # (heard of)
    assert glass.where()[:2] == ("house", 0)                    # (the question is gone by itself)
    _open(glass, "alarm_control_panel.house")                   # off: more than one way to turn it on
    assert glass.value(SHOWN + "guard") == "House alarm" and glass.value(SHOWN + "guard_is") == "Off"
    _run(glass, "ACTS.guard_act({ id = 'away' })")
    assert glass.value(SHOWN + "ask_first") == "Turn on House alarm, away?"
    _yes(glass)                                                 # it wants no code for that
    _until(glass, lambda: glass.home.states["alarm_control_panel.house"]["state"] == "armed_away")
    glass.frames(10)
    assert glass.where()[:2] == ("house", 0)


def test_only_what_somebody_is_in_the_middle_of_holds_the_way_home(glass):
    """`stay=`: the console brings its start page back to Home (tests/test_start_page.py), but out of these."""

    def stays():
        glass.frames(4)
        return glass.where()[1], glass.ws.run.page_stays
    for page in ("more", "room_open1", "ask"):
        _run(glass, "ACTS.%s()" % page)
        assert stays() == (1, False), page
        if page != "ask":
            glass.ws.run.player.face.back()
            glass.frames(4)
    _run(glass, "home_now().shown.question = 'Turn on the'")
    assert stays() == (1, True), "half typed words"
    _run(glass, "home_now().shown.question = '' ACTS.ask_close() ACTS.night()")
    assert stays() == (1, True), "the night clock"


def test_the_setup_picks_none_by_itself(tmp_path):
    a = Hand(tmp_path, setup=True)
    try:
        _set_up(a)
        off = json.loads(a.lua("local t = {}; for _, it in ipairs(prefs.get('things')) do if it.kind == 'guard' then "
                               "t[#t + 1] = it.id .. (it.off and '' or ' shown') end end; __R = JSON.text(t)", "__R"))
        assert sorted(off) == ["alarm_control_panel.house", "cover.garage", "lock.front_door"]
    finally:
        a.ws.spine.exit()
        a.home.close()


def _asked_by_request(tmp_path, monkeypatch, run):
    """The garage door asked to open of a home with no line."""
    from moyhome_glass import Glass
    a = Glass(tmp_path, monkeypatch, home=lambda h: setattr(h, "line", None))
    try:
        a.until(lambda: a.lua("home_now().doors.word('%s')" % GARAGE) == "Closed")
        a.do("ACTS.guard_open({ id = '%s', name = '' })" % GARAGE)
        a.until(lambda: a.s("yes_on") == "true")
        run(a)
    finally:
        a.close()


GARAGE = "cover.garage"


def test_a_door_whose_home_broke_off_has_not_been_refused(tmp_path, monkeypatch):
    def run(a):
        def takes_it(handler, method, path, *more):
            if "/services/cover/" in path:
                a.home.states[GARAGE]["state"] = "open"
                return handler._hang_up() or True
        a.home.instead = takes_it
        a.do("ACTS.guard_yes()")
        a.until(lambda: a.s("word") == "No answer. Look at Garage door yourself", 5)
    _asked_by_request(tmp_path, monkeypatch, run)


def test_a_door_is_moved_now_or_not_at_all(tmp_path, monkeypatch):
    def run(a):
        a.slowly(10 ** 9)                       # the home hangs, over a request that was under way
        a.rest(1)
        a.do("ACTS.guard_yes()")
        a.until(lambda: a.s("word") == "No answer. Look at Garage door yourself", 6)
        a.slowly(0.05)
        a.rest(4)
        assert a.sent() == [] and a.home.states[GARAGE]["state"] == "closed"
    _asked_by_request(tmp_path, monkeypatch, run)
