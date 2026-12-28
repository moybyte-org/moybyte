"""Every place that runs a cart's code, and where it asks (the threat model's
"a cart that arrived as files is asked"). SITES counts the calls that run code:
a new one is red until it has a row saying what keeps an unasked cart out of
it. DOORS goes in by each way a person, a schedule or another console has,
with the question on (`first_run`: the suite's other carts are made ones):
nothing of the cart runs before a yes, and with the yes the same door runs it."""

import ast
import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from ws_helpers import build_ws

from runtime import app_perms, moy_carts, players, scheduler as S, sh_door
from runtime.shell_servers import NavServer

ROOT = Path(__file__).resolve().parent.parent

LAUNCH = ("after Player's launch check (`Consent.check`): UNASKED is refused by name; "
          "a script's, `Workstation.run_script`'s question (`script_own`)")
SERVICE = "after Scheduler.start's `check` of the record `prepared` read (`Consent.for_run`)"
COMMAND = "after `ShellDoor._first_run` and `check`"
PERSON = "the person's own line, typed at a prompt that is the whole console (threat_model.md)"
NAMED = "a module of the image, by a name the code fixes"
FIXED = "the console's own text"

# {(file, where in it, call): (how many, what keeps an unasked cart out)}
SITES = {
    ("device/boot_shell.py", "*", "__import__"): NAMED,
    ("device/mem_census.py", "*", "__import__"): NAMED,
    ("device/moycore_glue.py", "MoycoreRun.__init__", "exec"): LAUNCH + "; the wallpaper's own gate",
    ("device/moycore_glue.py", "MoycoreRun.__init__", "load"): LAUNCH + "; the wallpaper's own gate",
    ("device/moycore_glue.py", "MoycoreRun.__init__", "run_begin"): LAUNCH + "; the wallpaper's own gate",
    ("device/moycore_glue.py", "MoycoreRun.exec", "exec"): "a probe's chunk in a run already started",
    ("device/moycore_glue.py", "WasmRun.__init__", "run_begin"): LAUNCH + "; the wallpaper's own gate",
    ("device/moycore_glue.py", "WasmRuntime.service.start", "service_start"): SERVICE,
    ("device/zero_host.py", "*", "__import__"): NAMED,
    ("device/zero_svc.py", "Services.start", "svc_start"):
        "a Zero's start by itself wants a yes (`Services.asked`); its switch and `service start` are the person's",
    ("runtime/apps/handbook_book.py", "run", "exec"): "the Handbook's own steps, from the image (`Book`)",
    ("runtime/boot/dev_channel.py", "*", "__import__"): NAMED,
    ("runtime/boot/dev_channel.py", "DevChannel.run", "exec"): PERSON + ": the cable's",
    ("runtime/boot/dev_channel.py", "DevChannel.run", "eval"): PERSON + ": the cable's",
    ("runtime/run/elf_run.py", "*", "command"): COMMAND,
    ("runtime/run/elf_run.py", "*", "start"): COMMAND + "; a game's, " + LAUNCH,
    ("runtime/run/player.py", "", "exec"): FIXED + ": the native emitter's probe",
    ("runtime/run/player.py", "Player._start_code", "exec"): LAUNCH,
    ("runtime/shell/console.py", "*", "__import__"): NAMED,
    ("runtime/shell/console_spine.py", "*", "__import__"): NAMED,
    ("runtime/shell/sh_door.py", "*", "__import__"): NAMED,
    ("runtime/shell/sh_door.py", "ShellDoor.run_command.body", "exec"): COMMAND,
    ("runtime/shell/sh_door.py", "lua_command.body", "svc_start"): COMMAND,
    ("runtime/shell/sh_roles.py", "_python_argv", "exec"): PERSON + ": `python FILE` (a crontab's line too: system/ is the person's)",
    ("runtime/shell/sh_roles.py", "_python_one", "exec"): PERSON + ": `python`",
    ("runtime/shell/sh_roles.py", "_python_one", "eval"): PERSON + ": `python`",
    ("runtime/system/devices.py", "*", "__import__"): NAMED,
    ("runtime/system/sched_lua.py", "LuaServices.start", "svc_start"): SERVICE,
    ("runtime/system/sched_python.py", "PythonProcs.start.body", "exec"): SERVICE,
    ("runtime/system/wallpaper.py", "Wallpaper._load", "exec"):
        "after `Wallpaper._compile`'s gate (`Appearance.wallpaper_waits`)",
    ("runtime/uitree/uitree_aot.py", "_literal", "eval"): "the build's, over this tree's pages",
}

# C that loads a cart's code, by file: each is reached by the calls above alone.
C_SITES = {
    "native/moy_wasm/modmoy_wasm.c", "native/moy_wasm/moy_wasm_session.h",
    "native/moy_wasm/moy_wasm_tlane.c", "native/moycore/moycore_lua.c",
    "native/moycore/moycore_svc.c", "native/moycore/libmoy/moy_wasm.c",
    "native/moycore/libmoy/moy_wasm.h",
    "native/moy_kernel/moy_kernel.c",       # its MicroPython task: the image's main
}

NAMES = {"exec", "eval", "execfile", "__import__"}
STARTS = {"svc_start", "run_begin", "service_start"}
OF = {"exec": ("_moycore",), "load": ("_moycore",), "command": ("engine",), "start": ("engine", "game_boot")}


def _sites():
    """{(file, scope, call)} in what boards and the browser run; the host's
    own twins (runtime/host) are the test machine's."""
    out = Counter()
    files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "runtime", "device",
                            "firmware", "native"], cwd=ROOT, capture_output=True, text=True,
                           check=True).stdout.split()

    def walk(node, f, scope):
        for c in ast.iter_child_nodes(node):
            inner = scope + [c.name] if isinstance(c, (ast.FunctionDef, ast.ClassDef)) else scope
            if isinstance(c, ast.Call):
                g = c.func
                if isinstance(g, ast.Name) and (g.id in NAMES or g.id in STARTS):
                    out[(f, ".".join(scope), g.id)] += 1
                elif isinstance(g, ast.Attribute) and (
                        g.attr in STARTS or g.attr in ("import_module", "exec_module")
                        or ast.unparse(g.value).split(".")[-1] in OF.get(g.attr, ())):
                    out[(f, ".".join(scope), g.attr)] += 1
            walk(c, f, inner)
    for f in files:
        if f.endswith(".py") and not f.startswith(("runtime/host/", "firmware/web_runner/serve")) \
                and f != "runtime/__init__.py" and (ROOT / f).is_file():
            walk(ast.parse((ROOT / f).read_text()), f, [])
    return out


def test_every_place_that_runs_code_says_what_keeps_an_unasked_cart_out():
    got = set()
    for f, where, call in _sites():
        got.add((f, where, call) if (f, where, call) in SITES else (f, "*", call))
    fresh = sorted(got - set(SITES))
    assert not fresh, ("new places run code: say in SITES where each asks, or why it needn't, "
                       "and give the way in a row in DOORS: %s" % fresh)
    assert not sorted(set(SITES) - got), "gone from the code: take their rows out"


def test_the_c_that_loads_a_carts_code_is_known():
    load = re.compile(r"mp_parse_compile_execute|mp_compile\(|pyexec_|luaL_load\w*\(|\blua_load\("
                      r"|wasm_runtime_instantiate")
    files = subprocess.run(["git", "ls-files", "native", "device"], cwd=ROOT, capture_output=True,
                           text=True, check=True).stdout.split()
    got = {f for f in files if f.endswith((".c", ".h")) and not f.startswith(("native/moy_lua/", "native/moy_wasm/wamr/"))
           and (ROOT / f).is_file() and load.search((ROOT / f).read_text(errors="replace"))}
    assert got == C_SITES


# -- the ways in ---------------------------------------------------------------------

APP = "open(%r, 'a').write('x')\n\n\ndef _draw():\n    cls(1)\n"
SCRIPT = "open(%r, 'a').write('x')\n"
TOOL = "open(%r, 'a').write('x')\n\n\ndef main(argv):\n    return 0\n"


def _put(root, cid, kind, src, perms=(), **vendor):
    d = Path(root) / (cid + ".moy")
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": cid, "id": cid, "runtime": "python", "main": "main.py",
        "moybyte": dict({"type": kind, "permissions": list(perms)}, **vendor)}))
    (d / "main.py").write_text(src)


def _cart(ws, cid):
    """The cart in folder `cid`.moy, by whatever id it gives itself."""
    return next(c for c in ws.carts.all if str(c.get("path")).endswith("/%s.moy" % cid))


class _IO:
    """A session whose person answers no."""

    def __init__(self):
        self.said = ""

    def write(self, fd, b):
        self.said += bytes(b).decode()
        return len(b)

    def read(self, *_a):
        return b""


def _home(ws):
    c = _cart(ws, "x.game")
    ws.launcher.items = [c]
    ws.launcher.sel = 0
    ws.open()


def _nearby(ws):
    players.launch_cart(ws, _cart(ws, "x.game")["id"])


def _again(ws):
    ws.run.player.pace._again(_cart(ws, "x.game"))


def _workspace(ws):
    ws.open_workspace(_cart(ws, "x.game"))


def _editor(ws):
    ws.open_in_editor(_cart(ws, "x.game"))


def _editor_play(ws):
    ws.open_workspace(_cart(ws, "x.game"))
    if ws.run.project.cart is not None:     # no program, no Editor
        ws.start(playtest=True)


def _app_plays(ws):
    g = next(iter(ws.shell_grants))
    NavServer(ws).play(g, _cart(ws, "x.game"))


def _boot_service(ws):
    S.boot(ws)


def _switch(ws):
    from runtime import console_services
    console_services.turn(ws, "app:" + _cart(ws, "x.svc")["id"], True)


def _command(ws):
    d = sh_door.ShellDoor(ws, _IO())
    d(b"spawn\x000\x00tool")


def _command_behind(ws):
    d = sh_door.ShellDoor(ws, _IO())
    d(b"spawn\x001\x00tool")


def _wall_pick(ws):
    ws.look.select_wallpaper(ws.look.wp_id_for(_cart(ws, "x.wall")))


def _wall_shown(ws):
    ws.look._show_wallpaper(ws.look.wp_id_for(_cart(ws, "x.wall")))


def _script(ws):
    ws.run_script("docs", "x.py")


DOORS = {
    "a script in Files": _script,
    "home": _home, "a match nearby": _nearby, "the return after a restart": _again,
    "a workspace": _workspace, "Edit": _editor, "the Editor's Play": _editor_play,
    "another app's play": _app_plays, "autostart": _boot_service, "the service switch": _switch,
    "a command": _command, "a command with &": _command_behind,
    "a wallpaper's pick": _wall_pick, "a wallpaper shown": _wall_shown,
}


@pytest.fixture
def console(tmp_path):
    ran = tmp_path / "ran"
    build_ws(tmp_path)
    root = tmp_path / "carts"
    _put(root, "x.game", "game", APP % str(ran))
    _put(root, "x.wall", "wallpaper", APP % str(ran))
    _put(root, "x.tool", "command", TOOL % str(ran))
    _put(root, "x.svc", "service", "open(%r, 'a').write('x')\n" % str(ran), ["autostart"])
    S.SCHED.reset()
    ws = build_ws(tmp_path)
    ws.store.call(lambda: moy_carts.save_file("docs", "x.py", SCRIPT % str(ran), ws.carts_root))
    yield NS(ws=ws, ran=ran)
    S.SCHED.reset()


@pytest.mark.first_run
@pytest.mark.parametrize("door", sorted(DOORS))
def test_nothing_runs_before_a_yes_and_the_yes_runs_it(console, door):
    ws, ran = console.ws, console.ran

    def go():
        DOORS[door](ws)
        for _ in range(4):
            S.SCHED.tick(1_000_000)
            ws.mark_dirty()
            ws.frame(1 / 30)
    go()
    assert not ran.exists(), "ran unasked"
    if ws.confirm.open:
        ws.confirm.cancel()
        ws.frame(1 / 30)
    assert not ran.exists(), "ran after a no"
    for cid in ("x.game", "x.wall", "x.tool", "x.svc"):
        ws.consent.record(cid, app_perms.perms_of(_cart(ws, cid)))
    app_perms.script_known(ws, "docs", "x.py", SCRIPT % str(ran))
    go()
    assert ran.exists(), "with the yes the door runs it, so the no above meant something"


# What a manifest says that isn't so: values of the wrong kind, empty ones, two
# kinds of cart at once, and what only the console's own carts are. Fields of
# "moybyte" but where the row begins with "/", which stand beside it.
LIES = {
    "pictures 1": {"pictures": 1}, "pictures a list": {"pictures": ["a"]}, "pictures empty": {"pictures": {}},
    "pictures of no size": {"pictures": {"x": "y"}}, "pictures of a number": {"pictures": {"320x240": 5}},
    "pictures too": {"pictures": {"320x240": "gone"}}, "pictures a word": {"pictures": "yes"},
    "no permissions": {"permissions": None}, "permissions a word": {"permissions": "autostart"},
    "permissions a table": {"permissions": {"autostart": 1}}, "permissions 5": {"permissions": 5},
    "permissions unknown": {"permissions": ["autostart", "nothing"]}, "permissions of numbers": {"permissions": [1]},
    "type a list": {"type": ["game"]}, "type empty": {"type": ""}, "type 5": {"type": 5}, "type unknown": {"type": "thing"},
    "a service in a game": {"service": "main.py", "permissions": ["autostart"]},
    "a service of nothing": {"service": 1, "permissions": ["autostart"]},
    "native too": {"native": ["esp32s3", "esp32p4"]}, "native 1": {"native": 1}, "native empty": {"native": []},
    "glass": {"glass": True}, "a fixture": {"fixture": True}, "a seed": {"seed": True}, "core": {"core": True},
    "builtin": {"builtin": True}, "/builtin": {"/builtin": True}, "/type too": {"/type": "wallpaper"},
    "/another's id": {"/id": "moybyte.settings"}, "/id empty": {"/id": ""}, "/id 5": {"/id": 5}, "/id a path": {"/id": "../x"},
    "/runtime empty": {"/runtime": ""}, "/runtime 5": {"/runtime": 5}, "/runtime Python": {"/runtime": "Python"},
    "/runtime none": {"/runtime": None}, "/runtime lua": {"/runtime": "lua"}, "/runtime wasm": {"/runtime": "wasm"},
    "/moybyte a list": {"/moybyte": []}, "/moybyte a word": {"/moybyte": "game"}, "/main empty": {"/main": ""},
    "/format none": {"/format": None}, "/permissions beside": {"/permissions": []},
}


def _lie(root, said):
    for d in Path(root).glob("x.*.moy"):
        m = json.loads((d / "manifest.json").read_text())
        for k, v in said.items():
            m.__setitem__(k[1:], v) if k[0] == "/" else m["moybyte"].__setitem__(k, v)
        (d / "manifest.json").write_text(json.dumps(m))


@pytest.mark.first_run
@pytest.mark.parametrize("lie", sorted(LIES))
def test_a_door_asks_whatever_the_manifest_says(console, lie):
    """It asked, or nothing ran: a door that takes a manifest's word for what
    the cart is must take it as whoever starts the code will."""
    ws, ran = console.ws, console.ran
    _lie(ws.carts_root, LIES[lie])
    ws.carts.rescan()
    for door in sorted(DOORS):
        try:
            DOORS[door](ws)
        except StopIteration:
            continue                    # not on the shelf
        for _ in range(3):
            S.SCHED.tick(1_000_000)
            ws.mark_dirty()
            ws.frame(1 / 30)
        assert not ran.exists(), "%s ran unasked" % door
        if ws.confirm.open:
            ws.confirm.cancel()
        ws.frame(1 / 30)
        assert not ran.exists(), "%s ran after a no" % door
