"""The 2D event world a cart opts into (`moybyte.world`): its Python run
through the Player, over native/moy_world (docs/moy_cart_api.md, "The event
world"). tests/test_world2d_core.py holds the core alone."""

import json
import os
import subprocess
import sys

import pytest

from runtime import host_app

from cart_verbs import WORLD_DROPS, WORLD_TABLE, WORLD_VERBS
from ws_helpers import build_ws_with_cart, make_drv, open_cart


STAR = '''
world.kind("basket", tile=3, tw=3, scale=2, w=44, h=20, ox=-2)
world.kind("star", tile=2, body="area", leave="event", worth=1)
log = []

def _init():
    stage.score = 0
    stage.lives = 3
    stage.basket = spawn("basket", W / 2 - 22, H - 38)
    for i in range(cfg("star_count", 5)):
        drop(spawn("star", 0, 0))

def drop(star):
    star.x = rnd(W - 8)
    star.y = -8 - rnd(H / 2)
    star.vy = cfg("fall_speed", 70) * (0.7 + rnd(0.6)) * (1 + stage.score * 0.02)

def _update(dt):
    b = stage.basket
    b.vx = 200 if btn("right") else -200 if btn("left") else 0
    b.x = min(max(0, b.x), W - 44)

@on("star", "touch", "basket")
def caught(self, basket):
    stage.score += self.worth
    drop(self)

@on("star", "leave")
def missed(self):
    stage.lives -= 1
    drop(self)
    if stage.lives == 0:
        log.append("over")
        world.reset()
        _init()

def _draw():
    cls(1)
    draw_scene()
    print(stage.score, 8, 8, 7)
'''


def world_ws(tmp_path, src, title="World", world=None, fps=30, type="game", **kw):
    """A workstation with one world cart of source `src` run, and its driver;
    `world` is the manifest's field."""
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    kept = None if world is None else {"world": world}
    host_app.moy_carts.create(title, carts, src=src, type=type, format="moy-1", fps=fps,
                              extensions=["moybyte.world"], vendor_kept=kept, **kw)
    ws = host_app.build_workstation(carts)
    open_cart(ws, title)
    return ws, make_drv(ws)


def test_the_star_catcher_of_the_design_plays(tmp_path):
    ws, drv = world_ws(tmp_path, STAR)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    ns = ws.run.player.ns
    for _ in range(600):
        drv.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    st = ns["stage"]
    assert ns["log"] or st.lives < 3
    assert ns["world"].count("star") == 5


def _names(ws):
    return set(k for k in ws.run.player.ns if k[0] != "_")


def test_only_a_world_cart_gets_the_world_s_names(tmp_path):
    ws, _drv = world_ws(tmp_path, "def _draw():\n    cls(0)\n")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    world = _names(ws)
    assert set(WORLD_VERBS) <= world and not set(WORLD_DROPS) & world and "send" not in world
    assert set(k for k in vars(ws.run.player.ns["world"])) == set(WORLD_TABLE)
    ws = build_ws_with_cart(tmp_path / "plain", "def _draw():\n    cls(0)\n", type="game")
    plain = _names(ws)
    assert not set(WORLD_VERBS) & plain and set(WORLD_DROPS) <= plain
    assert plain - set(WORLD_DROPS) == world - set(WORLD_VERBS)
    assert ws.run.player.world is None


@pytest.mark.parametrize("man, why", [
    (dict(fps="free"), 'a world cart runs at "fps": 30 or 60'),
    (dict(type="wallpaper"), 'the world is for a "type": "game" cart'),
    (dict(world={"actor": 5}), 'world: no field is named "actor"'),
    (dict(world={"actors": 5000}), 'world: "actors" is a whole number, 1 to 1024'),
    (dict(world={"view": "iso"}), 'world: "view" is "side" or "top"'),
    (dict(world={"bounds": [0, 0, 0, 9]}), 'world: "bounds" is [x, y, w, h] in pixels'),
    (dict(world=[]), '"world" is an object'),
])
def test_a_manifest_the_world_cannot_honour_is_refused_by_name(tmp_path, man, why):
    ws, _drv = world_ws(tmp_path, "def _draw():\n    cls(0)\n", **man)
    assert ws.run.player.cart_error == why
    assert ws.run.player.world is None


ROOM = '''
world.kind("hero", w=8, h=8, tile=1, hp=3)
world.kind("lamp", body="area", tile=2, layer=-1)
heard = []

@on("hero", "start")
def born(self):
    heard.append((self.tag, self.hp, self.hidden))

@on("hero", "touch", "lamp")
def lit(self, lamp):
    heard.append(lamp.x)

@on(stage, "press", "a")
def again(self, player):
    load_scene("room")

def _init():
    sheet_pixels()
    load_scene("room")

def sheet_pixels():
    for i in range(64):
        sset(8 + i % 8, i // 8, 8)
        sset(16 + i % 8, i // 8, 9)
        sset(24 + i % 8, i // 8, 11)

def _draw():
    cls(0)
    camera(10, 0)
    draw_scene()
    camera()
'''

SCENE = ('[{"tag":"hero","x":50,"y":40,"flags":{"hp":7}},{"tag":"lamp","x":54,"y":40},'
         '{"tag":"bush","tile":3,"x":100,"y":40}]')


def test_a_scene_s_rows_are_spawned_by_kind_and_drawn(tmp_path):
    ws, drv = world_ws(tmp_path, ROOM, scenes={"room": SCENE}, scene_order=["room"])
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    pl = ws.run.player
    assert pl.cart_error is None, pl.cart_error
    ns = pl.ns
    assert ns["heard"] == [("hero", 7, False), 54.0]
    cv = ws.run.canvas
    # the lamp's layer is under the hero's; the bush has no kind
    assert [cv.pix(x, 44) for x in (41, 46, 50, 91, 100)] == [8, 8, 9, 11, 0]
    ns["world"].boxes(True)
    drv.frame(1 / 30)
    assert cv.pix(40, 40) == 8 and cv.pix(44, 47) == 8


def test_the_log_names_the_event_the_handler_and_its_line(tmp_path, capsys):
    ws, drv = world_ws(tmp_path, ROOM.replace("def _init():", "def _init():\n    world.log(True)"),
                       scenes={"room": SCENE}, scene_order=["room"])
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    said = [ln for ln in capsys.readouterr().out.splitlines() if "Moybyte world:" in ln]
    assert said == ["Moybyte world: tick 1: hero 0 start -> born (line 7)",
                    "Moybyte world: tick 1: hero 0 touch lamp 1 -> lit (line 11)"]


def test_an_error_in_a_handler_is_the_cart_s_at_its_line(tmp_path):
    ws, drv = world_ws(tmp_path, '''world.kind("a")

@on("a", "start")
def born(self):
    self.mana = 1

def _init():
    spawn("a", 0, 0)
''')
    drv.frame(1 / 30)
    drv.frame(1 / 30)
    assert "declares no field 'mana'" in str(ws.run.player.cart_error)
    assert ws.run.player.world is None or ws.run.player.update is None


def test_the_world_is_in_the_desync_check_s_text_and_goes_with_the_run(tmp_path):
    from runtime.players import world_text
    ws, drv = world_ws(tmp_path, STAR)
    pl = ws.run.player
    a = world_text(pl.ns, (), pl.world)
    assert "\nstage={'basket':?,'lives':3,'score':0}\nworld=" in a
    drv.frame(1 / 30)
    b = world_text(pl.ns, (), pl.world)
    assert b != a and b == world_text(pl.ns, (), pl.world)
    w = pl.world.w
    pl.ns["stage"].basket.x += 1
    assert world_text(pl.ns, (), pl.world) != b
    pl.release_world()
    assert pl.world is None and w.w is None


# -- the Lua face --------------------------------------------------------------------

PARITY = os.path.join(os.path.dirname(__file__), "fixtures", "world2d", "parity")
PARITY_SCENE = ('[{"tag":"hero","x":80,"y":20,"flags":{"hp":9,"name":"row","mood":1}},'
                '{"tag":"crate","x":120,"y":50},{"tag":"bush","tile":3,"x":100,"y":40,"flip":1},'
                '{"tag":"coin","x":60,"y":30,"flags":{"hidden":true}}]')


def _played(tmp_path, name, ticks, digest, pixels):
    """The parity cart in its language `name`, played `ticks` ticks with A and
    LEFT pressed now and then: its world's digest after each, and every tenth
    frame's pixels."""
    with open(os.path.join(PARITY, name)) as f:
        src = f.read()
    lua = name.endswith(".lua")
    ws, drv = world_ws(tmp_path, src, fps=60, scenes={"room": PARITY_SCENE}, scene_order=["room"],
                       world={"view": "side", "actors": 64}, runtime="lua" if lua else "python", main=name)
    pl = ws.run.player
    assert pl.cart_error is None, pl.cart_error
    out = []
    for i in range(ticks):
        ws.input.set_held("a", i % 11 < 3)
        ws.input.set_held("left", i % 17 < 5)
        drv.frame(1 / 60)
        assert pl.cart_error is None, (i, pl.cart_error)
        out.append(digest(pl))
        if i % 10 == 0:
            pixels.append(bytes(ws.run.canvas._buf[:320 * 2 * 130]))    # over the console's toast
    return out


def test_the_two_tiers_play_one_world_tick_by_tick(tmp_path):
    import moy_world
    import moycore
    shots = [], []
    py = _played(tmp_path / "py", "main.py", 600, lambda pl: moy_world.digest(pl.world.w), shots[0])
    lua = _played(tmp_path / "lua", "main.lua", 600, lambda pl: moycore.world2d_digest(), shots[1])
    assert len(set(py)) == 600
    assert [i for i in range(600) if py[i] != lua[i]][:3] == []
    assert shots[0] == shots[1] and len(set(shots[0])) > 50


def test_a_lua_world_is_one_on_every_vm_and_its_ticks_allocate_nothing(tmp_path):
    """The parity cart through the module `moycore` on this host, the desktop
    MicroPython and the boards' object model; and a cart whose every tick
    spawns, loops, touches and removes leaves its VM's heap at the byte."""
    from unix_mp import require_unix_mp, runtime_tree
    folder = tmp_path / "parity.moy"
    os.makedirs(folder / "scenes")
    (folder / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Parity", "runtime": "lua", "main": "main.lua", "scenes": ["room"]}))
    (folder / "main.lua").write_text(open(os.path.join(PARITY, "main.lua")).read())
    (folder / "scenes" / "room.moyscene").write_text(PARITY_SCENE)
    with open(os.path.join(os.path.dirname(__file__), "world2d_lua_driver.py")) as f:
        body = "FOLDER = %r\nTICKS = 300\n" % str(folder) + f.read()
    script = tmp_path / "drive.py"
    script.write_text("import sys\nsys.path.insert(0, %r)\n" % runtime_tree() + body)
    host = tmp_path / "host.py"
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    host.write_text("import sys\nsys.path.insert(0, %r)\nimport runtime\n" % root + body)
    out = []
    for argv in ([sys.executable, str(host)], *([str(require_unix_mp("moy_world", board_model=b)), "-X",
                                                 "heapsize=16m", str(script)] for b in (False, True))):
        got = subprocess.run(argv, capture_output=True, text=True, timeout=120)
        assert got.returncode == 0, got.stdout[-500:] + got.stderr[-2000:]
        out.append(got.stdout.splitlines()[-301:])
    assert out[0] == out[1] == out[2]
    assert len(set(ln.split()[1] for ln in out[0][:300])) == 300
    assert out[0][300] == "HEAP 0 600 True"


def lua_ws(tmp_path, src, **kw):
    return world_ws(tmp_path, src, runtime="lua", main="main.lua", **kw)


def _global(name):
    import moycore
    return moycore.get_global(name)


def test_a_lua_world_cart_has_the_names_a_python_one_has(tmp_path):
    ws, _drv = lua_ws(tmp_path, '''
        function _draw() cls(0) end
        local t = {}
        for k in pairs(world) do t[#t + 1] = k end
        table.sort(t)
        NAMES = table.concat(t, " ")
        GONE = tostring(actors) .. tostring(move_actor_to) .. tostring(add_actor) .. tostring(send)
        HAS = type(on) .. type(spawn) .. type(stage)
        for _, f in ipairs({touching, move_actor, remove_actor, load_scene, draw_scene}) do HAS = HAS .. type(f) end
    ''')
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert _global("NAMES").split() == sorted(WORLD_TABLE)
    assert _global("GONE") == "nil" * 4
    assert _global("HAS") == "functionfunctiontable" + "function" * 5


def test_a_lua_actor_is_a_value_no_cart_can_forge(tmp_path):
    ws, drv = lua_ws(tmp_path, '''
        world.kind("a", {hp=3, name="x"})
        local a = spawn("a", 5, 6, {hp=4})
        local keep = {[a] = "key"}
        R = {}
        local function try(f, ...)
          local ok, why = pcall(f, ...)
          R[#R + 1] = ok and "ok" or why
        end
        R[1] = keep[a] .. a.hp .. a.name .. tostring(a) .. a.tag .. tostring(getmetatable(a)) .. type(a)
        try(function() return a.mana end)
        try(function() a.mana = 1 end)
        try(function() a.tag = "b" end)
        try(function() a.x = "far" end)
        try(remove_actor, 7)
        try(touching, nil, "a")
        local step, state = world.each("a")
        try(remove_actor, state)
        try(step, a)
        try(step, 5)
        R[#R + 1] = tostring(step(state)) .. tostring(step(state)) .. tostring(step(state))
        try(function() for b in world.each("a") do error("out") end end)
        for i = 1, 50 do for b in world.each("a") do break end end
        local held = {}
        for i = 1, 20 do held[i] = {world.each("a")} end
        R[#R + 1] = tostring(held[20][1](held[20][2]))
        remove_actor(a)
        R[#R + 1] = tostring(a) .. tostring(a.live)
        try(function() return a.hp end)
        a.hp = 5
        move_actor(a, 1, 1)
        try(spawn, "b", 1, 1)
        try(on, "a", "tuoch", function() end)
        try(on, "a", "press", "a")
        R = table.concat(R, "\\n")
        function _draw() end
    ''')
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    got = [ln.split("cart:", 1)[-1].split(": ", 1)[-1] if ln.startswith(("cart:", "[")) else ln
           for ln in _global("R").split("\n")]
    assert got[0] == "key4x<a 0>afalseuserdata"
    assert got[1] == got[2] == "the kind \"a\" declares no field 'mana'"
    assert got[3] == "an actor's tag is only read" and got[4] == "x takes a number"
    assert all("actor expected" in g for g in got[5:8]), got
    assert got[8:12] == ["ok", "ok", "<a 0>nilnil", "out"]
    assert got[12:14] == ["<a 0>", "<removed actor>false"]
    assert got[14] == "reading .hp: this actor was removed"
    assert "\"b\"" in got[15] and "tuoch" in got[16] and "function expected" in got[17]


def test_a_lua_handler_s_error_and_log_have_its_line(tmp_path, capfd):
    ws, drv = lua_ws(tmp_path, '''world.kind("a", {})
world.log(true)
on("a", "start", function(self)
  world.later(self, 0.05, "t")
end)
on("a", "timer", "t", function(self)
  self.mana = 1
end)
function _init() spawn("a", 0, 0) end
''')
    for _ in range(5):
        drv.frame(1 / 30)
    assert "cart:7: the kind \"a\" declares no field 'mana'" in str(ws.run.player.cart_error)
    import ctypes
    ctypes.CDLL(None).fflush(None)
    said = [ln for ln in capfd.readouterr().out.splitlines() if ln.startswith("Moybyte world:")]
    assert said == ["Moybyte world: tick 1: a 0 start -> line 3", "Moybyte world: tick 3: a 0 timer t -> line 6"]


def test_a_lua_world_makes_no_call_into_python(tmp_path, monkeypatch):
    import lua_binding
    calls = []
    real = lua_binding.HostLuaRun._dispatch
    monkeypatch.setattr(lua_binding.HostLuaRun, "_dispatch", lambda self, *a: calls.append(1) or real(self, *a))
    _played(tmp_path / "world", "main.lua", 120, lambda pl: None, [])
    assert calls == []
    _ws, drv = lua_ws(tmp_path / "other", 'function _draw() moybyte.menuitem(1, "Row") end')
    drv.frame(1 / 30)
    assert calls                                # a verb that does cross is counted
