"""A message arrives as it was sent (docs/app_api_v1.md section 8): text as text in every language, and a
string that is no text, a picture's or a sound's, as its bytes, in every pair of tiers and nested."""

import json
import subprocess
import textwrap

import pytest

from runtime import moybyte, scheduler as S
from unix_mp import require_unix_mp, runtime_tree
from ws_helpers import build_ws, make_drv

ALL = bytes(range(256))
TEXTS = ["Küche", "Кухиња", "ž", "台所 \U0001f35d", 'say "hi" \\ back\n\ttab', "", "\\udc00 as typed"]
RAW = [ALL, b"\x80", b"\xff\xd8\xff\xe0 JFIF", b"\xed\xb0\x80 no text either", b"caf\xe9", ALL * 40]

LUA = '''
local ME = "local.both"
GOT = {}
local function hex(v)
    if type(v) == "table" then return "T" .. hex(v[1]) .. (v.k and hex(v.k) or "") end
    return (v:gsub(".", function(c) return ("%02x"):format(c:byte()) end))
end
local function unhex(s) return (s:gsub("..", function(h) return string.char(tonumber(h, 16)) end)) end
'''
LUA_ECHO = LUA + '''
moybyte.on("there", function(_, v) moybyte.send(ME, "back", v) end)
moybyte.on("hex", function(_, h) moybyte.send(ME, "back", unhex(h)) end)
'''
PY_ECHO = '''
import moybyte
def there(_, v):
    moybyte.send("local.both", "back", v)
moybyte.on("there", there)
moybyte.on("hex", lambda _, h: moybyte.send("local.both", "back", bytes.fromhex(h)))
'''
LUA_WIN = LUA + '''
moybyte.on("back", function(_, v) GOT = hex(v) end)
function say(h) GOT = "none" moybyte.send(ME, "there", unhex(h)) end
function ask(h) GOT = "none" moybyte.send(ME, "hex", h) end
function _update() end
function _draw() end
'''
PY_WIN = '''
import moybyte
got = []
def _init():
    moybyte.on("back", lambda _, v: got.append(v))
def _update(dt):
    pass
def _draw():
    pass
'''


def _console(tmp_path, win, svc):
    root = tmp_path / "carts" / "both.moy"
    root.mkdir(parents=True)
    ext = {"lua": "lua", "python": "py"}
    (root / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Both", "id": "local.both", "runtime": win,
        "main": "main." + ext[win],
        "moybyte": {"type": "app", "entries": {"service": "svc." + ext[svc]}}}))
    (root / ("main." + ext[win])).write_text(LUA_WIN if win == "lua" else PY_WIN)
    (root / ("svc." + ext[svc])).write_text(LUA_ECHO if svc == "lua" else PY_ECHO)
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    S.attach(ws)
    cart = next(c for c in ws.carts.all if c.get("id") == "local.both")
    ws.open(cart)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    S.start_cart(ws, cart)

    def turn(n=5):
        for _ in range(n):
            drv.frame(1 / 60)
            S.SCHED.tick(10000)
            S.SCHED.poll()
    turn()
    return ws.run.player, turn


@pytest.mark.parametrize("svc", ["lua", "python"])
def test_a_lua_window_gets_back_the_bytes_it_sent(tmp_path, svc):
    pl, turn = _console(tmp_path, "lua", svc)
    for b in [t.encode() for t in TEXTS] + RAW:
        for verb in ("say", "ask"):
            assert pl.lua.exec('%s("%s")' % (verb, b.hex()), "t") is None
            turn()
            assert pl.lua.get_global("GOT") == b.hex(), (verb, b[:20])


@pytest.mark.parametrize("svc", ["lua", "python"])
def test_a_python_window_gets_text_as_str_and_bytes_as_bytes(tmp_path, svc):
    pl, turn = _console(tmp_path, "python", svc)
    pid = pl.pid
    # through Python bytes stay bytes; a Lua string is text where it is UTF-8
    sent = TEXTS + RAW + ([b"plain ascii", b""] if svc == "python" else [])
    for v in sent:
        for value in (v, [v, 1], {"k": [v]}):
            moybyte.WAKES.send(pid, "local.both", "there", (value,))
            turn()
            got = pl.ns["got"].pop()
            assert got == value and repr(got) == repr(value)
            assert not pl.ns["got"]


def test_a_message_with_no_bytes_is_the_json_it_was():
    args = (1, "Küche", [None, True, {"a": 1.5}])
    assert moybyte.to_message(args) == json.dumps(list(args))


def test_the_same_on_the_boards_python(tmp_path):
    """MicroPython's str, json and queue: a message past 4 KB too, which a Python process of a board's
    could not take off its queue."""
    exe = require_unix_mp("moy_evq", "moy_log")
    src = textwrap.dedent("""
        import sys
        sys.path.insert(0, %r)
        import moybyte, moy_evq as E, moy_log as L
        a, b = L.spawn("a"), L.spawn("b")
        for p in (a, b):
            E.open(p, "app", "", True)
        E.listen(b, "m", True)
        full = bytes(range(256))
        texts = ["K\\u00fcche", "\\u041a\\u0443\\u0445\\u0438\\u045a\\u0430", "\\u017e", 'q"\\\\ \\n', ""]
        raw = [full, b"\\x80", b"\\xed\\xb0\\x80x", b"plain", b"", full * 40]
        for v in texts + raw:
            for args in ((v,), (1, [v, 2]), ({"k": v},)):
                assert E.send(a, "app", "m", moybyte.to_message(args))[0] == 1
                E.step(b) if hasattr(E, "step") else None
                ev = E.take(b)
                got = moybyte.from_message(ev[3])
                assert repr(got) == repr(list(args)), (repr(got)[:80], repr(args)[:80])
        assert E.take(b) is None
        print("ok")
    """) % (runtime_tree(),)
    f = tmp_path / "t.py"
    f.write_text(src)
    out = subprocess.run([exe, "-X", "heapsize=8M", str(f)], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "ok", out.stdout + out.stderr
