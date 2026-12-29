"""One device program in every language (native/os_calls.json's `devices`):
each program below is a list of calls on a device's object, written out as a
Python app, a Lua app, a Lua service and one C source built to a wasm module
and to a native one, run on the console against the device's stand-in, and
every front says the same after each call.

A step is (call, its arguments, what it answers): OK is success with nothing
to say (Python's None, Lua's true, C's 0 or more), a CODE's name a refusal
(OSError, nil and the name, a number below 0), SOME a number, a handle. INTO(n)
stands where Python fills a buffer of n bytes, Lua takes the count and C both.
OF(k) is what step k answered, and "k.name" a method of it. A step that is a
function is the stand-in's far end acting between the program's turns. C skips a call it has by another way (`own` in the table)."""

import errno
import http.server
import json
import os
import sys
import threading
from pathlib import Path

import pytest

from runtime import app_perms, dev_http, devices, host_app, leases, moybyte, music_app
from runtime import moy_http, moy_input, moy_lease, moy_leds, moy_lora, moy_mic
from runtime import moy_log as L
from runtime.host import gatt_sim, lease_sim, lora_sim, mic_sim, midi_sim, usb_sim
from tools import elf_cart, wasm_cart
from tools import gen_os_table as G
from tools.gen_os import devices as V
from test_lua_services import _cart, _frames, desk  # noqa: E402,F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = G.load()
CALLS = {"%s.%s" % (d["name"], c["name"]): (d, c) for d, c in V.dev_calls(SRC)}
CODES = {e["code"]: e["n"] for e in SRC["errors"]}
ERRNO = {13: "DENIED", errno.EPERM: "DENIED", errno.EBUSY: "BUSY", errno.EINVAL: "BAD", errno.EBADF: "ABSENT",
         errno.ENODEV: "ABSENT", errno.ENOTCONN: "ABSENT", errno.ENOENT: "ABSENT",
         errno.ENOSPC: "FULL", errno.EMFILE: "FULL", errno.EIO: "IO"}

TONE = Path(ROOT) / "tests" / "fixtures" / "media" / "tone_1k.mp3"
OK, SOME = "ok", "some"


class INTO(int):
    """How many bytes a call may answer."""


class CODE(str):
    """A refusal's name."""


class OF(int):
    """What step k answered: a port's number, a request."""


class URL(str):
    """A path of the web server the http program asks."""


# -- the programs ---------------------------------------------------------------------

KEYS = "aa:bb:cc:dd:ee:01"
HANDLE = 0x0021
MIDI_IO = "7772e5db-3868-4112-a1a9-f2669d106bf3"


def _air():
    assert lora_sim.air(b"ping", 868100000, 7, rssi=-97, snr=-26)
    moy_lora.step(0)


def _hum():
    mic_sim.push(range(-4, 4))


def _mouse():
    usb_sim.plug(5, 1, 2, 0x046D, 0xC077, "Mouse")
    usb_sim.plug(6, 2, 0, 0x1A86, 0x7523, "Serial")


def _typed():
    usb_sim.send(6, b"hello")


def _keyed():
    midi_sim.wire(0, b"\x90\x3c\x64\xc1\x05")


def _notify():
    gatt_sim.notify(KEYS, HANDLE, b"\x01\x02")


def _served():
    from runtime import moy_http
    moy_http.run()


def _pumped():
    from runtime import audio_binding, moy_media
    moy_media.pump()
    audio_binding.get().render(bytearray(1024), 512)


def _played():
    for _ in range(32):
        _pumped()


SAMPLES = b"".join(v.to_bytes(2, "little", signed=True) for v in range(-4, 4))

PROGRAMS = {
    "mic": [
        ("rate", (), None), ("drops", (), 0), ("open", (), 22050), _hum,
        ("rate", (), 22050), ("read", (INTO(8),), SAMPLES[:8]),
        ("read", (INTO(512),), SAMPLES[8:]), ("read", (INTO(512),), b""),
        ("close", (), OK), ("rate", (), None), ("close", (), OK)],
    "leds": [
        ("count", (), 10), ("open", (), 10), ("fill", (0x102030,), OK), ("set", (2, 0xFF0000), OK),
        ("set", (99, 1), CODE("BAD")), ("brightness", (300,), CODE("BAD")),
        ("brightness", (255,), OK), ("close", (), OK)],
    "lora": [
        ("busy", (), False), ("joined", (), None),
        ("config", (868100000, 7, 125000, 5, 14, 0x12, 8), OK),
        ("config", (868100000, 99, 125000, 5, 14, 0x12, 8), CODE("BAD")),
        ("listen", (True,), OK), ("recv", (INTO(64),), None), _air,
        ("recv", (INTO(64),), [b"ping", -97, -6.5]), ("busy", (), False),
        ("uplink", (2, b"x", False, 5), CODE("ABSENT")),
        ("join", (b"12345678", b"12345678", b"k" * 16, 5), OK), ("busy", (), True),
        ("send", (b"hi",), CODE("BUSY")), ("joined", (), None),
        ("close", (), OK), ("busy", (), False)],
    "ble": [
        ("connected", (), False), ("open", (), OK), ("scan", (100,), OK), lambda: None,
        ("devices", (), [[KEYS, -40, "Keys"]]),
        ("connect", ("a b",), CODE("BAD")), ("connect", (KEYS,), OK), lambda: None,
        ("connected", (), True), ("find", (0x2A19,), OK), lambda: None,
        ("read", (HANDLE,), OK), lambda: None, ("value", (INTO(64),), b"\x64"),
        ("subscribe", (HANDLE, True), OK), _notify,
        ("notified", (INTO(64),), [b"\x01\x02", HANDLE]), ("notified", (INTO(64),), None),
        ("write", (HANDLE, b"\x07", True), OK), ("subscribe", (HANDLE, False), OK),
        ("advertise", ("Moy 50%", b"\xff\xff", 200), OK), ("stop_advertising", (), OK),
        ("disconnect", (), OK), ("close", (), OK), ("connected", (), False)],
    "usb": [
        ("open", (), OK), ("devices", (), []), _mouse,
        ("devices", (), [[5, 1, 2, 0x046D, 0xC077, "Mouse"], [6, 2, 0, 0x1A86, 0x7523, "Serial"]]),
        ("serial", (6, 9600), OK), ("serial", (99, 9600), CODE("ABSENT")), ("write", (6, b"AT"), OK),
        _typed, ("read", (6, INTO(3)), b"hel"), ("read", (6, INTO(64)), b"lo"),
        ("read", (6, INTO(64)), b""), ("report", (5, INTO(8)), b""), ("close", (), OK)],
    "midi": [
        ("ports", (), []), ("uart", ("uart1", 31250), SOME), ("state", (OF(1),), "ready"),
        ("ports", (), [[SOME, 1, 1]]), ("send", (OF(1), b"\x90\x3c\x64"), OK),
        ("usb", (9,), CODE("ABSENT")), ("uart", ("uart9", 31250), CODE("BAD")),
        ("ble", (KEYS,), SOME), lambda: None, ("state", (OF(7),), "ready"),
        ("close", (OF(1),), OK), ("state", (OF(1),), CODE("ABSENT")), ("close", (), OK),
        ("ports", (), [])],
    "http": [
        ("tls", (), False), ("get", (URL("/hello"), 1024), SOME), ("1.state", (), None),
        ("get", ("ftp://x/", 1024), CODE("BAD")), ("get", (URL("/a b"), 1024), CODE("BAD")),
        _served, ("1.state", (), [200, 14]), ("1.read", (INTO(5),), b"hello"),
        ("1.read", (INTO(99),), b", moybyte"), ("1.body", (), b"hello, moybyte"),
        ("1.close", (), OK),
        ("stream", (URL("/hello"), 4096, 7, "-"), SOME), _served, ("11.state", (), [200, None]),
        ("11.available", (), 7), ("11.ended", (), True), ("11.read", (INTO(99),), b"moybyte"),
        ("11.close", (), OK),
        ("request", (URL("/echo"), "HEAD", "", b"", 1024, "-"), CODE("BAD")),
        ("request", (URL("/echo"), "POST", "Host: x", b"", 1024, "-"), CODE("BAD")),
        ("request", (URL("/echo"), "POST", "X-Say: a b\nX-Two: c", b"hi\0there", 1024, "-"), SOME),
        _served, ("20.state", (), [201, 26]), ("20.read", (INTO(99),), b"POST|a b|c|hi\0there|8|end."),
        ("20.close", (), OK),
        ("request", (URL("/echo"), "PUT", "X-Say: a", b"", 5, "-"), SOME), _served,
        ("25.state", (), CODE("FULL")), ("25.close", (), OK),
        ("request", (URL("/echo"), "GET", "", b"", 1024, "none"), CODE("DENIED"))],
    "media": [
        ("now", (), None), ("volume", (None,), None), ("stamp", (), None), ("next", (), False),
        ("seek", (3,), False), ("pause", (), OK), ("stop", (), OK), ("tls", (), False),
        ("play", ("none.mp3",), CODE("ABSENT")), ("probe", ("tone.mp3",), [2, "Tone", ""]),
        ("play", ("tone.mp3",), OK), _played,
        ("now", (), {"state": "playing", "paused": False, "title": "Tone", "artist": "",
                     "entry": 0, "entries": 1}),
        ("announce", ("tone.mp3", 30), OK), ("announce", ("none.mp3", 30), CODE("ABSENT")),
        ("volume", (40,), 40), ("pause", (), OK), ("next", (), False), ("stop", (), OK), _played,
        ("now", (), None), ("last", (), {"state": "idle", "err": 0})],
    "house": [
        ("state", (), "closed"), ("read", (), CODE("BAD")), ("open", (True, False, True), OK),
        ("state", (), "unpaired"), ("read", (), None), ("set", ("playing", 40, None, None, None), OK),
        ("set", ("loud", None, None, None, None), CODE("BAD")),
        ("set", (None, 101, None, None, None), CODE("BAD")),
        ("close", (), OK), ("state", (), "closed")],
}

# A program's permissions beside its device's own.
NEEDS = {"midi": ("lease:uart1",)}

# What on(fn) hears, a program's events in order, for the two languages that
# call back: the call that starts it, then what the far end does.
HEARD = {
    "lora": ([("config", (868100000, 7, 125000, 5, 14, 0x12, 8), OK), ("listen", (True,), OK)],
             [_air], [[1, 4, -97, -6.5]]),
    "ble": ([("scan", (100,), OK)], [lambda: None], [[1, 0, -40], [2, 1, 0]]),
    "usb": ([("open", (), OK)], [_mouse, _typed],
            [[1, 5, 1], [1, 6, 2], [4, 6, 5]]),
    "midi": ([("uart", ("uart1", 31250), SOME)], [_keyed], [[SOME, 0x90, 0x3C, 0x64], [SOME, 0xC1, 5, 0]]),
}


# -- each language's text -------------------------------------------------------------

EVERY = 4           # the program takes a turn every so many frames


def _turns(steps):
    """The steps by turn, and the far end's act after each turn but the last."""
    turns, acts = [[]], []
    for k, s in enumerate(steps):
        if callable(s):
            acts.append(s)
            turns.append([])
        else:
            turns[-1].append((k, s))
    return turns, acts


# A request's methods, which C reads by its handle's rows.
METHODS = {"state": {"op": "state", "then": "length"}, "read": {"op": "R"}, "body": {"op": "own"},
           "available": {"op": "G", "then": "i"}, "ended": {"op": "G", "then": "b"},
           "close": {"op": "C"}}


def _op(dev, call):
    k, _, name = call.rpartition(".")
    return METHODS[name] if k else CALLS["%s.%s" % (dev, call)][1]


PY = '''import json
import moybyte
D = moybyte.%s
V = {}
N = 0


def J(v):
    if isinstance(v, (bytes, bytearray)):
        return {"x": bytes(v).hex()}
    if isinstance(v, str):
        return {"x": v.encode().hex()}
    if isinstance(v, (tuple, list)):
        return [J(x) for x in v]
    if isinstance(v, dict):
        return {k: J(x) for k, x in v.items()}
    return v


def say(k, fn, args, into=None):
    try:
        v = V[k] = fn(*args)
        if into is not None and v is not None:
            v = [bytes(into[:v[0]])] + list(v[1:]) if isinstance(v, tuple) else bytes(into[:v])
        v = J(v)
        if type(v).__name__ in ("Request", "Stream"):
            v = 1
    except OSError as e:
        v = {"e": e.args[0]}
    moybyte.log(6, "@%%s %%s" %% (k, json.dumps(v)))


def heard(*a):
    moybyte.log(6, "@on " + json.dumps(list(a)))


def _update(dt):
    global N
    N += 1
    t = N // %d - 1 if N %% %d == 0 else -1
%s

def _draw():
    pass
'''


def _py_text(dev, turns, hear):
    o = []
    for t, steps in enumerate(turns):
        o.append("    if t == %d:" % t)
        if hear and t == 0:
            o.append("        D.on(heard)")
        for k, (call, args, _w) in steps:
            size = next((a for a in args if isinstance(a, INTO) and "." not in call), None)
            if size is not None:
                o.append("        b = bytearray(%d)" % size)
            of, _, name = call.rpartition(".")
            o.append("        say(%d, lambda *a: %s.%s(*a), (%s), %s)" % (
                k, "V[%s]" % of if of else "D", name,
                "".join("%s, " % ("b" if isinstance(a, INTO) and size is not None else
                                  "V[%d]" % a if isinstance(a, OF) else repr(a)) for a in args),
                "b" if size is not None else "None"))
        o.append("        pass")
    return PY % (dev, EVERY, EVERY, "\n".join(o))


LUA = '''local D = moybyte.%s
local N = 0
local function J(v)
  if v == nil then return "null" end
  if type(v) == "string" then return '{"x":"' .. v:gsub(".", function(c) return string.format("%%02x", c:byte()) end) .. '"}' end
  if type(v) == "number" then return string.format("%%.14g", v) end
  if type(v) ~= "table" then return tostring(v) end
  local o = {}
  if #v == 0 and next(v) then
    for k, x in pairs(v) do o[#o + 1] = '"' .. k .. '":' .. J(x) end
    return "{" .. table.concat(o, ",") .. "}"
  end
  for i = 1, #v do o[i] = J(v[i]) end
  return "[" .. table.concat(o, ",") .. "]"
end
local V = {}
local function say(k, ...)
  local n, v = select("#", ...), {...}
  local t
  V[k] = v[1]
  if type(v[1]) == "userdata" then v[1] = 1 end
  if n > 1 and v[1] == nil then t = '{"e":"' .. tostring(v[2]) .. '"}'
  elseif n > 1 then t = J(v) else t = J(v[1]) end
  moybyte.log(6, "@" .. k .. " " .. t)
end
local function heard(...) moybyte.log(6, "@on " .. J({...})) end
local T = {}
%s
function %s
  N = N + 1
  if N %% %d == 0 and T[N // %d] then T[N // %d]() end
end
'''


def _lua_lit(a):
    if isinstance(a, bytes):
        return '"%s"' % "".join("\\x%02x" % b for b in a)
    if isinstance(a, bool):
        return "true" if a else "false"
    if isinstance(a, OF):
        return "V[%d]" % a
    return "nil" if a is None else json.dumps(a)


def _lua_text(dev, turns, hear, hook="_update()", tail="function _draw() end\n"):
    o = []
    for t, steps in enumerate(turns):
        o.append("T[%d] = function()" % (t + 1))
        if hear and t == 0:
            o.append("  D.on(heard)")
        for k, (call, args, _w) in steps:
            of, _, name = call.rpartition(".")
            o.append("  say(%d, %s%s(%s))" % (k, "V[%s]:" % of if of else "D.", name,
                                              ", ".join(_lua_lit(a) for a in args)))
        o.append("end")
    return LUA % (dev, "\n".join(o), hook, EVERY, EVERY, EVERY) + tail


C = '''#include <stdint.h>
#include "moybyte/cart.h"
#include "moybyte/devices.h"
#ifdef __wasm__
int32_t moybyte_log(int32_t level, const char *text, uint32_t text_n) MOYBYTE_APP_ROW(moybyte_log);
#else
int moy_log(int level, const char *text);
#endif
static char line[700];
static uint32_t at;
static void c(int v) { line[at++] = (char)v; line[at] = 0; }
static void num(int32_t v) {
    char t[12];
    int k = 0;
    uint32_t u = v < 0 ? 0u - (uint32_t)v : (uint32_t)v;
    c(' ');
    if (v < 0) c('-');
    do t[k++] = (char)('0' + u %% 10u); while (u /= 10u);
    while (k) c(t[--k]);
}
static void say(int32_t k, int32_t r, const uint8_t *b, int32_t a0, int32_t a1) {
    at = 0;
    c('@');
    num(k); num(r); num(a0); num(a1);
    c(' '); c('x');
    for (int32_t i = 0; b && i < r; i++) { c("0123456789abcdef"[b[i] >> 4]); c("0123456789abcdef"[b[i] & 15]); }
#ifdef __wasm__
    moybyte_log(6, line, at);
#else
    moy_log(6, line);
#endif
}
static int32_t frames, v[64];
void init(void) {}
void update(float dt) {
    static uint8_t b[512];
    int32_t t = ++frames %% %d ? -1 : frames / %d - 1;
    int32_t a0 = 0, a1 = 0;
    float f1 = 0;
    (void)dt, (void)b, (void)a0, (void)a1, (void)f1;
%s
}
void draw(void) {}
'''


def _c_arg(a, conv):
    if conv == "h":
        return '"%s", %d' % ("".join("\\%03o" % b for b in a), len(a))
    if conv in "Dn":
        return '"%s", %d' % ("".join("\\%03o" % b for b in a), len(a))
    if conv == "u":
        return '"%04x"' % a if isinstance(a, int) else '"%s"' % a
    if conv in "seTt":
        return '"%s"' % a.replace("\n", "\\n")
    return "v[%d]" % a if isinstance(a, OF) else str(int(a))


def _c_text(dev, turns):
    o = []
    for t, steps in enumerate(turns):
        o.append("    if (t == %d) {" % t)
        for k, (call, args, _w) in steps:
            c = _op(dev, call)
            if not V.holds(c, "c"):
                continue
            of, _, name = call.rpartition(".")
            if of:
                h = "v[%s]" % of
                o.append("        { int32_t r = %s; say(%d, r, %s, a0, 0); }" % (
                    {"R": "moy_dev_read(%s, b, %d)" % (h, args[0] if args else 0),
                     "C": "moy_dev_close(%s)" % h,
                     "G": 'moybyte_dev_number(%s, "%s")' % (h, name),
                     "state": 'moybyte_dev_number(%s, "status"); a0 = moybyte_dev_number(%s, '
                              '"length")' % (h, h)}[c["op"]], k, "b" if c["op"] == "R" else "0"))
                continue
            if None in args:
                continue            # C has no default
            convs = [m[0] for m in V.CONV.findall(c.get("words", ""))]
            given = ["b, %d" % a if isinstance(a, INTO) else _c_arg(a, v)
                     for a, v in zip(args, convs)]
            then = (c.get("then") or "").split(",") if c["op"] in "RQ" and c.get("then") else []
            given += ["&f1" if "/" in n else "&a%d" % i for i, n in enumerate(then)]
            o.append("        { int32_t r = v[%d] = moy_%s_%s(%s); say(%d, r, %s, a0, %s); }" % (
                k, dev, call, ", ".join(given), k, "b" if c["op"] == "R" else "0",
                "(int32_t)(f1 * 4)" if any("/" in n for n in then) else "a1"))
        o.append("    }")
    return C % (EVERY, EVERY, "\n".join(o))


# -- what each says, as one answer ----------------------------------------------------

def _plain(v):
    if isinstance(v, dict) and "x" in v:
        return bytes.fromhex(v["x"])
    if isinstance(v, dict) and "e" not in v:
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, dict):
        return CODE(v["e"] if isinstance(v["e"], str) else ERRNO[v["e"]])
    return [_plain(x) for x in v] if isinstance(v, list) else v


def _wanted(v):
    if isinstance(v, (tuple, list)):
        return [_wanted(x) for x in v]
    if isinstance(v, dict):
        return {k: _wanted(x) for k, x in v.items()}
    return v.encode() if isinstance(v, str) and not isinstance(v, CODE) and v not in (OK, SOME) else v


def _same(want, got):
    if want == OK:
        return got is None or got is True
    if want == SOME:
        return type(got) is int and got >= 0
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and _same(x, got[k]) for k, x in want.items())
    if isinstance(want, list) and want[-1:] == [None]:      # Lua's nil ends its answers
        want, got = want[:-1], got[:-1] if isinstance(got, list) and got[-1:] == [None] else got
    if isinstance(want, list):
        return isinstance(got, list) and len(want) == len(got) and all(map(_same, want, got))
    return want == got and isinstance(want, bool) == isinstance(got, bool)


def _c_same(c, want, r, a0, a1, body):
    if r < 0:
        return isinstance(want, CODE) and CODES[want] == -r
    if isinstance(want, CODE):
        return False
    if c["op"] in "ON":
        return r > 0
    if want is None or want is False:
        return r == 0
    if want is True:
        return r == 1
    if c["op"] == "state":
        return [r, a0 or None] == want
    if isinstance(want, list):
        then = c["then"].split(",")
        nums = [a / 4 if "/" in n else a for a, n in zip((a0, a1), then)]
        return ([body] + nums if c["op"] == "R" else nums) == want
    return want == OK or c["op"] == "S" or (body if c["op"] == "R" else r) == want


# -- the consoles ---------------------------------------------------------------------

def _install(dev):
    if dev == "mic":
        mic_sim.install(22050)
    elif dev == "leds":
        moy_leds.reset()
        moy_leds.sim(10)
    elif dev == "lora":
        lora_sim.install()
    elif dev == "usb":
        usb_sim.install()
    elif dev == "ble":
        gatt_sim.install()
        gatt_sim.device(KEYS, "Keys", rssi=-40)
        gatt_sim.chr(KEYS, 0x2A19, HANDLE, b"\x64")
    elif dev == "midi":
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import board_config
        leases.stand_in(lease_sim, board_config.lease_spec(
            os.path.join(ROOT, "firmware", "esp32_p4_wifi6_touch_lcd_7b")))
        lease_sim.reset()
        gatt_sim.install()
        gatt_sim.device(KEYS, "Keys", rssi=-40)
        gatt_sim.chr(KEYS, MIDI_IO, HANDLE, b"")
    elif dev == "http":
        dev_http.auto_run = False


RUNS = []           # the consoles _start made, ended with their test


@pytest.fixture
def stand_ins():
    was = moybyte.WAKES.table
    yield _install
    while RUNS:                     # a native game holds one of the speaker's streams
        RUNS.pop().spine.exit()
    for pid in range(2, 400):
        if not (moy_mic.owner() or moy_leds.owner() or moy_lora.owner()):
            break
        moybyte.end(pid)
    mic_sim.remove()
    moy_leds.sim(0)
    moy_leds.reset()
    lora_sim.remove()
    usb_sim.remove()
    gatt_sim.remove()
    midi_sim.remove()
    for pid in list(leases.LEASES.held):
        leases.LEASES.sweep(pid)
    moy_lease.reset()
    leases.stand_in(None, None)
    dev_http.auto_run = True
    moy_http.reset()
    music_app.STREAM._end()         # Music's status item, which a media program puts up
    music_app.STREAM.section = None
    devices.grants = None
    moybyte.WAKES.table = None
    if was is not None:
        moybyte.bind(was)


def _write(carts, front, dev, text):
    title = "Dev " + front
    name = {"python": "main.py", "lua": "main.lua"}.get(front)
    out = carts / (title.replace(" ", "") + ".moy")
    d = out if name else carts.parent / "src" / out.name
    (d / "src").mkdir(parents=True)
    man = {"format": "moy-6", "title": title, "id": "t.dev_" + front, "canvas": "320x240",
           "runtime": front if name else "wasm", "main": name or "main.wasm",
           "moybyte": {"type": "app" if name else "game", "permissions": [dev] + list(NEEDS.get(dev, ()))}}
    if not name:
        man.update(memory=4, extensions=["moybyte.app"])
        man["moybyte"]["native"] = []
    (d / "manifest.json").write_text(json.dumps(man))
    (d / (name or "src/main.c")).write_text(text)
    (d / "config.json").write_text("{}")
    if dev == "media":
        (d / "tone.mp3").write_bytes(TONE.read_bytes())
    if not name:
        try:
            wasm_cart.build(str(d), str(out), [], signed=False)
        except wasm_cart.ToolchainMissing as exc:
            pytest.skip(str(exc))
        elf_cart.build(str(out), str(out), ["host"], signed=False)
    return title


def _start(tmp_path, front, dev, text):
    from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce
    root = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(root))
    title = _write(root, front, dev, text)
    ws = no_unlock_banner(host_app.build_workstation(str(root)))
    RUNS.append(ws)
    app = app_perms.app_id({"id": "t.dev_" + front, "title": title})
    ws.consent.made(app)
    if front == "native":
        ws.consent.opt(app, "full_access", True, asked=(dev,) + NEEDS.get(dev, ()))
    quiesce(ws)
    since = L.next()
    open_cart(ws, title)
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    assert type(p.lua).__name__ == {"wasm": "WasmRun", "native": "ElfGame"}.get(
        front, type(p.lua).__name__)
    return ws, p, make_drv(ws), since


def _run(ws, p, drv, acts):
    for act in list(acts) + [None]:
        for _ in range(EVERY):
            ws.mark_dirty()
            drv.frame(1.0 / 30)
        assert p.cart_error is None, p.cart_error
        if act is not None:
            act()
    for _ in range(2):
        drv.frame(1.0 / 30)


def _said(since, pid):
    from runtime import os_log
    return [t[1:].strip().split(" ", 1) for _s, _t, _l, q, t in os_log.records(since, 512)
            if q == pid and t[:1] == "@"]


class _Web(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 -- the stdlib's name
        body = b"hello, moybyte"
        first = int((self.headers.get("Range") or "bytes=0-")[6:-1])
        self.send_response(200)
        self.send_header("Content-Length", str(len(body) - first))
        self.end_headers()
        self.wfile.write(body[first:])

    def do_POST(self):  # noqa: N802
        """What was sent, told back."""
        sent = self.rfile.read(int(self.headers["Content-Length"]))
        body = b"|".join([self.command.encode()] + [(self.headers.get(k) or "-").encode()
                                                    for k in ("X-Say", "X-Two")]
                         + [sent, b"%d" % len(sent), b"end."])
        self.send_response(201)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_PUT = do_POST    # noqa: N815

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def web():
    s = http.server.HTTPServer(("127.0.0.1", 0), _Web)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % s.server_address[1]
    s.shutdown()


FRONTS = ("python", "lua", "wasm", "native")


@pytest.mark.parametrize("front", FRONTS)
@pytest.mark.parametrize("dev", sorted(PROGRAMS))
def test_one_program_reads_the_same_in_every_language(dev, front, tmp_path, stand_ins, web):
    stand_ins(dev)
    turns, acts = _turns([s if callable(s) else
                          (s[0], tuple(web + a if isinstance(a, URL) else a for a in s[1]), s[2])
                          for s in PROGRAMS[dev]])
    text = (_py_text(dev, turns, False) if front == "python" else
            _lua_text(dev, turns, False) if front == "lua" else _c_text(dev, turns))
    ws, p, drv, since = _start(tmp_path, front, dev, text)
    _run(ws, p, drv, acts)
    said = dict(_said(since, p.pid))
    wrong = []
    for turn in turns:
        for k, (call, args, want) in turn:
            c = _op(dev, call)
            want = _wanted(want)
            raw = said.get(str(k))
            if front in ("wasm", "native"):
                if raw is None:
                    assert not V.holds(c, "c") or None in args, call
                    continue
                r, a0, a1, body = raw.split(" ")
                good = _c_same(c, want, int(r), int(a0), int(a1), bytes.fromhex(body[1:]))
            else:
                raw = _plain(json.loads(raw)) if raw is not None else "nothing"
                good = _same(want, raw)
            if not good:
                wrong.append("%d %s%r: %r, not %r" % (k, call, args, raw, want))
    assert not wrong, "\n" + "\n".join(wrong)


@pytest.mark.parametrize("lang", ("py", "lua", "c"))
def test_the_glass_suites_program_runs_here(lang, tmp_path, stand_ins):
    """tests/glass/test_devices.py's small program, on the stand-ins of every
    device at once."""
    from glass import test_devices as G
    from tools import wasm_cart
    from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce
    for dev in G.DEVICES:
        stand_ins(dev)
    root = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(root))
    src = G.program(lang, list(G.DEVICES), str(tmp_path / "src.moy" if lang == "c" else root / "d.moy"))
    if lang == "c":
        wasm_cart.build(src, str(root / "d.moy"), [], signed=False)
    ws = no_unlock_banner(host_app.build_workstation(str(root)))
    ws.consent.made(app_perms.app_id({"id": "local.devices_" + lang, "title": "Devices " + lang}))
    quiesce(ws)
    since = L.next()
    open_cart(ws, "Devices " + lang)
    drv = make_drv(ws)
    for _ in range(60):
        mic_sim.push(b"\0" * 128)
        ws.mark_dirty()
        drv.frame(1.0 / 30)
        _pumped()
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    from runtime import os_log
    assert G.said([r[4] for r in os_log.records(since, 128)]) == G.wanted(G.DEVICES)


# -- on(fn) ---------------------------------------------------------------------------

@pytest.mark.parametrize("front", ("python", "lua"))
@pytest.mark.parametrize("dev", sorted(HEARD))
def test_on_hears_the_same_events_in_python_and_lua(dev, front, tmp_path, stand_ins):
    stand_ins(dev)
    steps, acts, want = HEARD[dev]
    turns = [list(enumerate(steps))]
    text = (_py_text if front == "python" else _lua_text)(dev, turns, True)
    ws, p, drv, since = _start(tmp_path, front, dev, text)
    moybyte.bind(moy_input.kernel())        # the table the drivers post to, a board's one
    _run(ws, p, drv, acts)
    heard = [json.loads(t) for k, t in _said(since, p.pid) if k == "on"]
    assert _same(want, heard), heard


# -- the microphone's rules, whoever asks -----------------------------------------------

@pytest.mark.parametrize("front", FRONTS)
def test_the_microphone_shows_has_one_holder_and_goes_with_it(front, tmp_path, stand_ins):
    """The recording indicator is up for a holder of any tier, another
    process is refused while it holds, and its end lets the microphone go."""
    stand_ins("mic")
    turns = [[(0, ("open", (), 22050))]]
    text = (_py_text("mic", turns, False) if front == "python" else
            _lua_text("mic", turns, False) if front == "lua" else _c_text("mic", turns))
    ws, p, drv, _since = _start(tmp_path, front, "mic", text)
    assert devices.MIC[0] == 0 and not ws.wm.overlay_sig() & 4096
    _run(ws, p, drv, ())
    assert moy_mic.owner() == p.pid
    assert devices.MIC[0] == p.pid and ws.wm.overlay_sig() & 4096
    assert moy_mic.open(L.spawn("t.other")) == -errno.EBUSY and devices.MIC[0] == p.pid
    ws.spine.exit()
    for _ in range(2):
        ws.mark_dirty()
        drv.frame(1.0 / 30)
    assert moy_mic.owner() == 0 and devices.MIC[0] == 0


# -- what the events cost ---------------------------------------------------------------

FLOOD = 200


def _flood(dev):
    """FLOOD records of device `dev`, none read."""
    for i in range(FLOOD):
        if dev == "usb":
            usb_sim.send(6, b"x")
        elif dev == "ble":
            gatt_sim.notify(KEYS, HANDLE, b"x")
        else:
            midi_sim.wire(0, b"\x90\x3c\x64")


@pytest.mark.parametrize("dev", ("ble", "midi", "usb"))
def test_a_flood_is_one_message_and_none_to_a_program_that_never_asked(dev, stand_ins):
    """A device's records tell a process that listens, once until it looks:
    FLOOD of them put nothing in the queue of one that never called on(fn),
    and ask nothing of the VM, and one message in the queue of one that did."""
    from runtime import moy_evq
    stand_ins(dev)
    pid = L.spawn("t.flood")
    was = L.current()
    L.current(pid)
    try:
        moy_evq.open(pid, "t.flood", vm=True)
        if dev == "midi":
            devices.grants = leases.LEASES.grants = None
            moybyte.midi.uart("uart1")
        elif dev == "ble":
            moybyte.ble.connect(KEYS)
            moybyte.ble.subscribe(HANDLE)
        else:
            _mouse()
            moybyte.usb.serial(6)
        while moy_evq.wanted(3):
            pass
        _flood(dev)
        assert moy_evq.queued(pid) == 0 and moy_evq.wants() == 0
        moy_evq.listen(pid, dev, True)
        while moy_evq.wanted(3):
            pass
        _flood(dev)
        assert moy_evq.queued(pid) == 1
        assert moy_evq.take(pid)[2] == dev
        assert moy_evq.queued(pid) == 0
    finally:
        L.current(was)
        moybyte.end(pid)


def test_a_lua_program_that_reads_slowly_keeps_a_serial_devices_newest_bytes(tmp_path, stand_ins):
    """4,096 of them, whatever came: the oldest go."""
    stand_ins("usb")
    text = """
function _init()
  moybyte.usb.on(function(e, a, n) if e == moybyte.usb.EV_DATA then HEARD = (HEARD or 0) + 1 end end)
end
function _update() end
function _draw()
  if not READ and (HEARD or 0) >= 12 then
    READ = moybyte.usb.read(6, 1000) .. "|" .. moybyte.usb.read(6, 9999) .. "|" .. moybyte.usb.read(6)
  end
end
"""
    ws, p, drv, _since = _start(tmp_path, "lua", "usb", text)
    moybyte.bind(moy_input.kernel())
    sent = b"".join(b"%07d," % i for i in range(1200))

    def part(i):
        return lambda: usb_sim.send(6, sent[800 * i:800 * i + 800])
    _run(ws, p, drv, [_mouse] + [part(i) for i in range(12)])
    kept = sent[-4096:].decode()
    assert p.lua.get_global("READ") == kept[:1000] + "|" + kept[1000:] + "|"


def test_an_http_request_tells_its_program_it_is_done(tmp_path, stand_ins, web):
    """get's on_done(req), Lua's by the message "http", one asking for another, its
    wake given up with the last request that waits."""
    stand_ins("http")
    text = """
local function done(r)
  SAID = (SAID or "") .. r:state() .. r:body() .. ";"
  if not C then C = moybyte.http.get("%s/hello", 1024, done) end
end
function _init()
  A = moybyte.http.get("%s/hello", 1024, done)
  B = moybyte.http.get("%s/hello", 1024, done)
end
function _update() end
function _draw() end
""" % (web, web, web)
    ws, p, drv, _since = _start(tmp_path, "lua", "http", text)
    from runtime import moy_evq
    assert moy_evq.hears(p.pid, "http")
    _run(ws, p, drv, [_served])
    _run(ws, p, drv, [_served, _served])
    assert p.lua.get_global("SAID") == "200hello, moybyte;" * 3
    assert not moy_evq.hears(p.pid, "http")


def test_the_simulator_s_frames_serve_a_lua_app_s_request(tmp_path, stand_ins, web):
    """The native face queues a request and serves none, so the host's frame
    does; nothing else is called here."""
    stand_ins("http")
    dev_http.auto_run = True
    ws, p, drv, _since = _start(tmp_path, "lua", "http", """
function _init() A = moybyte.http.get("%s/hello", 1024) end
function _update()
  local s = A and A:state()
  if s then SAID = s .. A:body(); A = nil end
end
function _draw() end
""" % web)
    _run(ws, p, drv, [])
    assert p.lua.get_global("SAID") == "200hello, moybyte"


MEMORY = """
moybyte.every(1000, function() end)
%s
"""


def test_a_lua_program_without_a_device_holds_no_byte_for_them(desk, stand_ins):
    """A Lua service's bytes under no device permission are what they are with
    none of the objects; one that holds `leds` has the metatable alone until
    it reads moybyte.leds."""
    from runtime import moycore, scheduler
    stand_ins("leds")
    ws, drv = desk
    held = {}
    for name, perms, src in (("none", ["prefs"], ""), ("denied", ["prefs"], "LEDS = moybyte.leds"),
                             ("asked", ["prefs", "leds"], ""),
                             ("used", ["prefs", "leds"], "LEDS = moybyte.leds")):
        pid = scheduler.SCHED.start(dict(_cart(MEMORY % src, "t." + name), permissions=perms),
                                    have=("prefs", "leds"), ws=ws)
        _frames(drv, 20)
        held[name] = moycore.svc_info(scheduler.SCHED.procs[pid].native)[2]
        scheduler.SCHED.stop(pid)
    assert 0 < held["asked"] - held["none"] < 400 < held["used"] - held["none"]
