"""A compiled cart's face of the 2D event world (native/moycore/
moycore_world_wasm.h, sdk/include/moybyte/cart.h): the module "moybyte.world" on
the host's WAMR, whose C is the boards' and the browser's. The parity cart in C
has the Lua one's world after every tick."""

import json
import os

import pytest

from runtime import host_app
from test_world2d import _played
from tools import jet_cart, wasm_cart
from ws_helpers import make_drv, open_cart

HEAD = '''
#include "moybyte/cart.h"
#define S(s) s, (uint32_t)(sizeof(s) - 1)
static int32_t t;
static world_actor_t a, b;
'''


def needs_compiler():
    from runtime import moy_wasm
    if not moy_wasm.available() or jet_cart.wasi_sdk() is None:
        pytest.skip("no host wasm binding, or no wasi-sdk")


def c_ws(tmp_path, body, extensions=("moybyte.world",), world=None, scene=None, fps=60):
    """A workstation with one compiled cart run, `body` its C after HEAD, and
    its driver."""
    needs_compiler()
    src = tmp_path / "src.moy"
    (src / "src").mkdir(parents=True)
    (src / "src" / "main.c").write_text(HEAD + body)
    man = {"format": "moy-2", "title": "World C", "id": "local.world_c", "runtime": "wasm", "main": "main.wasm",
           "memory": 2, "fps": fps, "extensions": list(extensions),
           "moybyte": {"type": "game", "world": world or {}}}
    if scene is not None:
        (src / "scenes").mkdir()
        (src / "scenes" / "one.moyscene").write_text(json.dumps(scene))
        man["moybyte"]["assets"] = {"scenes": ["one"]}
        man["scenes"] = ["one"]
    (src / "manifest.json").write_text(json.dumps(man))
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    wasm_cart.build(str(src), os.path.join(carts, "world_c.moy"))
    ws = host_app.build_workstation(carts)
    open_cart(ws, "World C")
    return ws, make_drv(ws)


def test_a_compiled_cart_plays_the_lua_ones_world_tick_by_tick(tmp_path):
    needs_compiler()
    shots = [], []
    lua = _played(tmp_path / "lua", "lua", 600, shots[0])
    wasm = _played(tmp_path / "wasm", "wasm", 600, shots[1])
    assert [i for i in range(600) if lua[i] != wasm[i]][:3] == []
    assert shots[0] == shots[1] and len(set(shots[0])) > 50


QUIET = "void draw(void) {}\n"
STILL = QUIET + "void world_event(int32_t id, world_actor_t self, int32_t with) {}\n"


@pytest.mark.parametrize("init, update, words", (
    ('world_kind(S("a"), S("{\\"hp\\": 3}"));', "", 'world.kind("a"): no prop is named "hp"'),
    ('world_kind(S("a"), S("w=3"));', "", "world_kind: its props are not a JSON object"),
    ('world_kind(S("a"), S("{\\"solid\\": 1}"));', "", 'world.kind("a"): solid takes'),
    ('world_spawn(S("nobody"), 0, 0);', "", "nobody"),
    ('world_on(1, S("ghosts"), S("touch"), S(""));', "", "ghosts"),
    ('world_load_scene(S("nowhere"), 0, 0);', "", "world_load_scene: no scene has that name"),
    ('world_kind(S("a"), S("")); a = world_spawn(S("a"), 0, 0);',
     "if (t == 2) world_remove(a); if (t == 3) world_get(a, WORLD_X);", "world_get: this actor was removed"),
    ('world_kind(S("a"), S("")); a = world_spawn(S("a"), 0, 0);', "world_get(a, WORLD_SAY);",
     "world_get: that is no field with a number"),
    ('world_kind(S("a"), S("")); a = world_spawn(S("a"), 0, 0);', "world_set(a, WORLD_CX, 1);", "is only read"),
))
def test_what_the_scripts_refuse_is_a_trap_in_the_same_words(tmp_path, init, update, words):
    ws, drv = c_ws(tmp_path, "void init(void) { %s }\nvoid update(float dt) { t++; %s }\n" % (init, update) + STILL)
    for _ in range(5):
        if ws.run.player.cart_error is None:
            drv.frame(1 / 60)
    assert words in str(ws.run.player.cart_error)


def test_a_module_that_hears_events_exports_world_event(tmp_path):
    ws, drv = c_ws(tmp_path, '''
void init(void) {
    world_kind(S("a"), S(""));
    world_on(1, S("a"), S("start"), S(""));
    world_spawn(S("a"), 0, 0);
}
void update(float dt) {}
''' + QUIET)
    drv.frame(1 / 60)
    drv.frame(1 / 60)
    assert "the module exports no world_event" in str(ws.run.player.cart_error)


def test_the_module_is_for_a_cart_that_declares_the_world(tmp_path):
    ws, _drv = c_ws(tmp_path, 'void init(void) { world_reset(); }\nvoid update(float dt) {}\n' + STILL,
                    extensions=())
    assert "moybyte.world" in str(ws.run.player.cart_error)
    ws, _drv = c_ws(tmp_path / "rate", 'void init(void) {}\nvoid update(float dt) {}\n' + STILL, fps="free")
    assert '"fps": 30 or 60' in str(ws.run.player.cart_error)


def test_a_scene_s_rows_the_stage_and_the_tools(tmp_path, capfd):
    """load_scene's actors come in the order of the rows, with the flags the
    engine has; a press, a timer and a message reach the stage; what a handler
    raises is this frame's error; quit() in one ends the run; the log has the
    scripts' lines."""
    ws, drv = c_ws(tmp_path, '''
static world_actor_t got[4];
void init(void) {
    world_kind(S("a kind of a long name"), S("{\\"tile\\": 1, \\"groups\\": [\\"g\\", \\"h\\"]}"));
    moy_pmem(0, world_load_scene(S(""), got, 8), 1);
    moy_pmem(1, (int32_t)world_get(got[0], WORLD_X) * 1000 + (int32_t)world_get(got[1], WORLD_X), 1);
    moy_pmem(2, (int32_t)world_get(got[0], WORLD_HIDDEN) * 1000 + (int32_t)world_get(got[1], WORLD_SIZE), 1);
    moy_pmem(3, got[2], 1);
    char tag[8] = {0};
    moy_pmem(4, world_get_text(got[0], WORLD_TAG, tag, 4) * 1000 + tag[3] + tag[4], 1);
    moy_pmem(5, world_count(S("h")) * 10 + world_each(S("g"), 0, 0), 1);
    world_on(7, S(""), S("press"), S("a"));
    world_on(8, S(""), S("timer"), S("tick"));
    world_on(9, S(""), S("receive"), S("bye"));
    world_later(WORLD_STAGE, 0.05f, S("tick"));
    world_log(1);
}
void update(float dt) {}
void world_event(int32_t id, world_actor_t self, int32_t with) {
    moy_pmem(id, moy_pmem(id, 0, 0) + (self == WORLD_STAGE) + 10 * (with + 1), 1);
    if (id == 7) world_send(S("bye"));
    if (id == 9) moy_quit();
}
''' + QUIET, scene=[
        {"tag": "a kind of a long name", "x": 12, "y": 3, "flags": {"hidden": True, "mood": "blue"}},
        {"tag": "a kind of a long name", "x": 34, "y": 3, "flags": {"size": 150}},
        {"tag": "bush", "x": 50, "y": 3}], extensions=("moybyte.world", "moybyte.app"))
    pl = ws.run.player
    assert pl.cart_error is None, pl.cart_error
    cells = pl.lua.pmem_cells()
    assert list(cells[:3]) == [3, 12034, 1150] and cells[3] == 0
    assert cells[4] == 21 * 1000 + ord("i") and cells[5] == 22
    for _ in range(6):
        drv.frame(1 / 60)
    assert pl.lua.pmem_cells()[8] == 11
    ws.input.set_held("a", True)
    drv.frame(1 / 60)
    assert pl.lua.pmem_cells()[7] == 11
    drv.frame(1 / 60)
    assert ws.wm.top_is("launcher"), "quit() did not end the run"
    import ctypes
    ctypes.CDLL(None).fflush(None)
    said = [ln for ln in capfd.readouterr().out.splitlines() if ln.startswith("Moybyte world:")]
    assert len(said) == 3 and "timer tick" in said[0] and "press a" in said[1] and "receive bye" in said[2], said


def test_the_header_and_the_rows_say_one_thing():
    """sdk/include/moybyte/cart.h declares each import the console has at its
    type, and numbers the fields and the marks as the C does."""
    import re
    from tools import api_level
    with open(os.path.join(api_level.ROOT, "sdk", "include", "moybyte", "cart.h")) as f:
        h = f.read()
    table = api_level.world_table()["compiled"]
    code = {"void": "", "world_actor_t": "i", "int32_t": "i", "uint32_t": "i", "float": "f"}
    declared = []
    for ret, name, args in re.findall(r"^(\w+) (world_\w+)\(([^)]*)\)\s*MOYBYTE_WORLD\(\2\);", h, re.M):
        sig = ""
        for arg in [] if args == "void" else [a.strip() for a in args.split(",")]:
            sig += "*" if "*" in arg else "~" if sig.endswith("*") else code[arg.split()[0]]
        declared.append([name, "(%s)%s" % (sig, code[ret])])
    assert sorted(declared) == table["imports"]
    fields, at = {}, 0
    for body in re.findall(r"enum \{([^}]*WORLD_(?:X|ROT)\b[^}]*)\}", h):
        for item in body.replace("\n", " ").split(","):
            name, _eq, n = item.strip().partition(" = ")
            at = int(n) if n else at
            fields[at] = name[len("WORLD_"):].lower().replace("_body", "")
            at += 1
    assert [fields[i] for i in range(len(fields))] == table["fields"]
