"""What Moy Home's window and its service say to each other (watch.lua), and when the service tells a
person itself (service.lua): the words alone, with no console and no home."""

import json
import re
from pathlib import Path

import pytest

CART = Path(__file__).parent / "fixtures" / "apps" / "moyhome.moy"
STUB = """
SENT, DUE, ON, NOTED, HERE, NOW = {}, {}, {}, {}, 1, 1000
prefs = { get = function(k) return k == "address" and "http://h" or k == "things" and THINGS or nil end }
moybyte = {
  clock = function() return NOW end, at = function() end, exit = function() LEFT = true end, signed_in = function() end,
  secret_has = function() return true end, service_start = function() STARTED = (STARTED or 0) + 1 end,
  send = function(_, name, ...) SENT[#SENT + 1] = { name, ... } return HERE end,
  after = function(ms, fn) DUE[#DUE + 1] = { ms, fn } end, every = function(_, fn) BEAT = fn end,
  on = function(name, fn) ON[name] = fn end, notify = function(a) NOTED[#NOTED + 1] = a end,
}
ui = { post = function(n) POSTED = n end }
function RUN(most)                      -- the timers due within `most` ms, those they make too
  local i = 1
  while DUE[i] do
    if DUE[i][1] <= most then table.remove(DUE, i)[2]() i = 1 else i = i + 1 end
  end
end
function ROWS() local out = {} for _, m in ipairs(SENT) do if m[1] == "now" then for _, r in ipairs(m[3]) do out[#out + 1] = r.say end end end
  return table.concat(out, " ") end
"""


@pytest.fixture
def lua():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("no Lua runtime on this host")
    run = lua_binding.HostLuaRun(bytearray(32 * 32 * 2), 32, 32)

    def do(src, get=None):
        assert (e := run.exec(src, "ask")) is None, e
        if get:
            assert (e := run.exec("__R = JSON.text(%s)" % get, "ask")) is None, e
            return json.loads(run.get_global("__R"))
    do(STUB)
    for f in ("json.lua", "warns.lua", "watch.lua"):
        do((CART / f).read_text())
    yield do
    run.close()


@pytest.fixture
def rows(lua):
    lua("R = Rows({ row = function(it) return it end, gone = function() GONE = true end }) R.opens(true)")
    return lua


@pytest.fixture
def service(lua):
    """The service with its line up; HEAR(it) an item the home says."""
    lua("""THINGS = { { id = "lamp", name = "Lamp", kind = "lamp" }, { id = "smoke", name = "Hall", kind = "warns" }, { id = "bell", name = "Door", kind = "bell" } }
        function Housing() end
        """)
    lua((CART / "service.lua").read_text())
    lua("""function HomeAssistant(o) HEAR = o.heard
          HOME = { link = "ok", line = { up = true }, watch = function() end, want = function() end, tick = function() end, busy = function() end, close = function() end } return HOME end
        moy_start() RUN(1)
        function SMOKE(on) HEAR({ id = "smoke", name = "Hall", kind = "warns", of = "Smoke", there = true, on = on, say = on and "smoke" or "clear" }) end
        function RING(at) HEAR({ id = "bell", name = "Door", kind = "bell", there = true, on = at }) end
        SMOKE(false) RING(false)""")
    return lua


def test_only_the_service_can_reach_a_home():
    """No script the window runs has a word for a connection."""
    man = json.loads((CART / "manifest.json").read_text())
    window = [n for n in man["sources"] if n.endswith(".lua")]
    assert "service.lua" not in window and {p.name for p in CART.glob("*.lua")} == {*window, "service.lua"}
    for name in window:
        code = re.sub(r"--.*", "", (CART / name).read_text())
        assert not re.search(r"\bsocket\b|\bhttp\b(?!s?://)|moybyte\s*\[|HomeAssistant|HomeLine", code), name


OPEN = """ON.tell("moyhome", "open", true, {}) RUN(1)
    READ = function() for i = #SENT, 1, -1 do if SENT[i][1] == "now" then return ON.tell("moyhome", "got", SENT[i][2]) end end end
    READ() RUN(1) READ() RUN(1)"""


def test_a_thing_goes_as_it_stands_now_and_an_event_never_folds(rows):
    rows("""R.put({ id = "a", kind = "lamp", say = "a0" }) RUN(1)
        for i = 1, 5 do R.put({ id = "a", kind = "lamp", say = "a" .. i }) end
        R.put({ id = "bell", kind = "ring", say = "ring1" }) R.put({ id = "bell", kind = "ring", say = "ring2" })
        R.put({ id = "s", kind = "warns", say = "on" }) R.put({ id = "s", kind = "warns", say = "off" })
        RUN(1)""")
    assert rows("", "#SENT") == 1, "one batch under way at a time"
    assert rows("R.got(1) RUN(1)", "ROWS()") == "a0 a5 ring1 ring2 on off"


def test_a_batch_nobody_read_comes_again_and_a_window_reads_it_once(rows):
    rows("R.put({ id = 'a', kind = 'lamp', say = 'a' }) RUN(1) for _ = 1, 3 do R.beat() end")
    assert rows("", "{ #SENT, SENT[1][2], SENT[2][2] }") == [2, 1, 1]
    rows("""HEARD = 0
        H = Home({ heard = function() HEARD = HEARD + 1 end, known = function() return {} end, link = function() end })
        ON.now("moyhome", 1, SENT[1][3]) ON.now("moyhome", 1, SENT[1][3]) H.tell()""")
    assert rows("", "HEARD") == 1


def test_a_window_that_went_is_noticed_and_one_at_rest_is_told_only_what_calls(rows):
    rows("R.rests() R.put({ id = 'a', kind = 'lamp', say = 'a' }) R.put({ id = 's', kind = 'warns', say = 'on' }) RUN(1) R.got(1)")
    assert rows("", "ROWS()") == "on"
    rows("HERE = 0 for _ = 1, 3 do R.beat() end")
    assert rows("", "{ GONE, R.window == nil }") == [True, True]


@pytest.mark.parametrize("what, says", [("SMOKE(true)", "Smoke: Hall"), ("RING(true)", "Someone is at the door")], ids=["smoke", "ring"])
def test_the_window_s_word_in_time_is_enough_and_a_late_one_takes_nothing_back(service, what, says):
    key = "smoke" if "Hall" in says else "ring1"
    seen = "ON.tell('moyhome', 'seen', { '%s' })" % key
    service(OPEN)
    assert service(what + seen + "RUN(1500)", "NOTED") in ([], {}), "seen in time"
    if key == "smoke":
        service("SMOKE(false)")
    else:
        service("RING(false)")
        seen = seen.replace("ring1", "ring2")
    assert service(what + "RUN(1499)", "NOTED") in ([], {})
    assert service("RUN(1500)", "NOTED") == [says]
    assert service(seen + "for _ = 1, 4 do BEAT() end RUN(1500)", "NOTED") == [says], "late: it was told, and once"


@pytest.mark.parametrize("late", [0, 30])
def test_what_was_asked_of_a_service_that_stood_still_is_not_done_late(service, late):
    service(OPEN + """ THINGS[#THINGS + 1] = { id = "lock.a", name = "A", kind = "guard" }
        ON.tell("moyhome", "take") RUN(1) MOVED, SENT = {}, {}""")
    service("""HOME.guard = function(_, id) MOVED[#MOVED + 1] = id return true end HOME.act = HOME.guard
        local at = NOW NOW = NOW + %d
        ON.tell("moyhome", "do", 1, "guard", "lock.a", "unlock", nil, at) ON.tell("moyhome", "do", 2, "act", "lamp", "on", nil, at)""" % late)
    assert service("", "MOVED") in ([["lock.a", "lamp"]] if not late else ([], {}))


def test_with_no_window_it_is_told_at_once(service):
    assert service("HERE = 0 SMOKE(true) RING(true) RUN(100)", "NOTED") == ["Smoke: Hall", "Someone is at the door"]


def test_a_telling_that_was_cut_off_is_taken_up_by_the_beat(service):
    service("local n = moybyte.notify moybyte.notify = function() moybyte.notify = n error('cut') end SMOKE(true) pcall(RUN, 100)")
    assert service("BEAT() RUN(100)", "NOTED") == ["Smoke: Hall"]


def test_what_a_full_box_refused_is_said_again_in_its_order(lua):
    lua("""H = Home({ heard = function() end, known = function() return {} end, link = function() end })
        HERE = -2 H.open() H:act("lamp", "on") SENT = {}
        H.beat() TRIED = #SENT SENT, HERE = {}, 1 H.beat() H.beat()""")
    assert lua("", "{ TRIED, #SENT, SENT[1][2], SENT[2][2] }") == [1, 2, "open", "do"]


def test_a_service_that_ends_leaves_no_request_waiting(lua):
    lua("""H = Home({ heard = function() end, known = function() return {} end, link = function() LINK = H.link end })
        H.open() H:act("lamp", "on", nil, function(ok, why) DID = why end) ON.service("system", "down") H.tell()""")
    assert lua("", "{ DID, LINK }") == ["lost", "lost"]
    n = lua("", "#SENT")
    lua("ON.service('system', 'up')")
    assert lua("", "{ #SENT, SENT[#SENT][2] }") == [n + 1, "open"], "asked for no second time"
