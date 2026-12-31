"""The VM-free census (tools/vm_free_census.py): `moy_play_vm_free`, the
Player's rule in C (native/moy_play/moy_play_rule.c), over the catalogue
entry the store's C reads, pinned against the real manifests -- every seed
cart, the compiled carts' manifests, and the manifest the PICO-8 porter
writes for every import (native/moy_play/moy_play.h)."""

import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

from runtime import native_build  # noqa: E402

if native_build.cc() is None:
    pytest.skip("no C compiler: the Player's rule is C", allow_module_level=True)

import vm_free_census as census  # noqa: E402
from runtime import moy_play  # noqa: E402

# The seed carts the Player runs with no VM.
SEED_FREE = {"moybyte.bench_lua.moy", "moybyte.brick_siege_lua.moy",
             "moybyte.bullet_storm.moy", "moybyte.moybyte_island.moy", "moybyte.sakura_lua.moy",
             "moybyte.two_paddles.moy"}
# The seed carts that carry their source alone, which the census leaves out
# until a build: the compiled ones (the release builds them, tools/web_pack.py).
SEED_UNBUILT = {"moybyte.sakura_c.moy"}


def _cart(tmp_path, name, man, main="main.lua", extra=()):
    d = tmp_path / name
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps(man))
    (d / main).write_bytes(b"\0asm" if main.endswith(".wasm") else b"")
    for f in extra:
        (d / f).write_text("")
    return str(d)


def test_every_seed_cart_has_its_verdict():
    rows = census.census(sorted(
        os.path.join(ROOT, "system_carts", n) for n in os.listdir(os.path.join(ROOT, "system_carts"))
        if n.endswith(".moy")))
    assert len(rows) == len([n for n in os.listdir(os.path.join(ROOT, "system_carts"))
                             if n.endswith(".moy") and n not in SEED_UNBUILT])
    for name, rt, free, why in rows:
        if name in SEED_FREE:
            assert (rt, free, why) == ("lua", True, "free"), name
        else:
            assert (rt, free, why) == ("python", False, "runtime"), name


def test_a_pico8_import_runs_with_no_vm(tmp_path):
    import p8_lua_port
    for mouse in (False, True):
        man = p8_lua_port.build_manifest("Port", icon=3, fps=60, mouse=mouse)
        d = _cart(tmp_path, "p8_%d.moy" % mouse, man, extra=("p8.lua",))
        assert moy_play.census(d) == ("lua", True, "free")


def test_the_compiled_carts_run_with_no_vm(tmp_path):
    mans = [os.path.join(ROOT, "ports", "jet", n, "manifest.json") for n in ("teapot.moy", "esp88.moy")]
    fixtures = os.path.join(ROOT, "tests", "fixtures", "wasm")
    mans += [os.path.join(fixtures, n, "manifest.json") for n in sorted(os.listdir(fixtures))
             if os.path.exists(os.path.join(fixtures, n, "manifest.json"))]
    assert len(mans) > 4
    for i, path in enumerate(mans):
        with open(path) as fh:
            man = json.load(fh)
        if ((man.get("moybyte") or {}).get("type") == "app"
                or "moybyte.app" in (man.get("extensions") or ())):
            # a compiled app's verdict, and a game's declaring the app
            # extension, reads its module: test_wasm_app.py, test_wasm_game_ext.py
            continue
        d = _cart(tmp_path, "c%d.moy" % i, man, main=man.get("main", "main.wasm"))
        if (man.get("moybyte") or {}).get("type") in ("command", "service"):
            # a command runs in the shell and a service on a task of its own,
            # neither as the Player's run
            assert moy_play.census(d)[1:] == (False, "type"), path
            continue
        if {"moybyte.scenes", "moybyte.images"} & set(man.get("extensions") or ()):
            # the console hands the run its scenes and paint images
            got = moy_play.census(d)
            assert got[1] is False and got[2].startswith("import"), path
            continue
        assert moy_play.census(d) == ("wasm", True, "free"), path
        assert moy_play.census(d, wasm=False) == ("wasm", False, "absent"), path


def test_a_compiled_cart_carrying_a_native_module_keeps_the_vm(tmp_path):
    """The Python console picks which of its modules runs
    (runtime/shell/app_perms.py's tier_of)."""
    man = {"format": "moy-1", "title": "T", "runtime": "wasm", "main": "main.wasm",
           "moybyte": {"type": "game", "native": ["esp32p4"]}}
    assert moy_play.census(_cart(tmp_path, "n.moy", man, main="main.wasm")) \
        == ("wasm", False, "runtime")
    man["moybyte"]["native"] = []
    assert moy_play.census(_cart(tmp_path, "e.moy", man, main="main.wasm")) \
        == ("wasm", True, "free")


def test_each_clause_keeps_the_vm_by_name(tmp_path):
    base = {"format": "moy-1", "title": "T", "runtime": "lua", "main": "main.lua"}

    def verdict(name, **ven):
        man = dict(base)
        if ven:
            man["moybyte"] = ven
        return moy_play.census(_cart(tmp_path, name, man))

    assert verdict("a.moy") == ("lua", True, "free")
    assert verdict("b.moy", type="app") == ("lua", False, "type")
    assert verdict("c.moy", type="tool") == ("lua", False, "type")
    for perm in ("network", "console", "pins", "files", "files:pictures", "prefs", "telepathy",
                 "lease:uart1"):
        assert verdict("p_%s.moy" % perm.replace(":", "_"),
                       permissions=["graphics", perm]) \
            == ("lua", False, "permission " + perm), perm
    assert verdict("d.moy", permissions=["graphics", "input", "audio", "multiplayer"]) \
        == ("lua", True, "free")
    assert verdict("e.moy", permissions="graphics") == ("lua", True, "free"), "no list names none"
    d = _cart(tmp_path, "f.moy", dict(base))
    assert moy_play.census(d, lua=False) == ("lua", False, "absent")


def test_the_store_defaults_decide_a_manifest_that_names_nothing(tmp_path):
    # A spec cart with no runtime is Lua and with no type a game; a manifest
    # with no "format" is a moybyte cart: Python, an app.
    spec = _cart(tmp_path, "s.moy", {"format": "moy-1", "title": "S", "main": "main.lua"})
    assert moy_play.census(spec) == ("lua", True, "free")
    old = _cart(tmp_path, "o.moy", {"title": "O", "runtime": "lua", "main": "main.lua"})
    assert moy_play.census(old) == ("lua", False, "type")
    py = _cart(tmp_path, "y.moy", {"title": "Y"}, main="main.py")
    assert moy_play.census(py) == ("python", False, "runtime")


def test_the_tool_prints_one_line_a_cart(capsys, tmp_path):
    shutil.copytree(os.path.join(ROOT, "system_carts", "moybyte.sakura_lua.moy"),
                    str(tmp_path / "moybyte.sakura_lua.moy"))
    assert census.main([str(tmp_path / "moybyte.sakura_lua.moy")]) == 0
    out = capsys.readouterr().out.split("\n")
    assert out[0].split() == ["moybyte.sakura_lua.moy", "lua", "free", "free"]
    assert out[1] == "1 carts, 1 VM-free"


def test_every_run_reports_the_census_verdict_for_its_cart(tmp_path):
    """The Player decides each run's verdict with the same rule over the same
    entry (player._verdict, moy_play.census), and `state` reports it beside
    the frame's upcalls: every seed game a kid launches from the shelf agrees
    with the census of its folder."""
    from runtime.dev_channel import _remote_state
    from ws_helpers import build_ws

    ws = build_ws(tmp_path)
    assert _remote_state(ws)["run"] is None
    games = [(i, c) for i, c in enumerate(ws.launcher.items)
             if c.get("type", "game") == "game" and c.get("path")]
    assert any(c["runtime"] == "lua" for _, c in games if "runtime" in c)
    seen = 0
    for i, cart in games:
        ws.launcher.sel = i
        ws.open(plan="solo")
        want = moy_play.census(cart["path"])
        run = _remote_state(ws)["run"]
        # Where the Player has the run, its stop verdict too: no seed game
        # stops the VM (the host has no stop; on a board the `need` policy
        # keeps it for every seed, which fits).
        stop = {k: run.pop(k) for k in ("stop", "vm_down", "fit") if k in run}
        assert stop in ({}, {"stop": "lever", "vm_down": False, "fit": None},
                        {"stop": "rule", "vm_down": False, "fit": None}), \
            (cart["title"], stop)
        assert run == {"runtime": want[0], "vm_free": want[1], "why": want[2]}, \
            (cart["title"], run, want)
        if os.path.basename(cart["path"].rstrip("/")) in SEED_FREE:
            assert run["vm_free"] is True, cart["title"]
            seen += 1
        ws.spine.exit()
    assert seen >= 3, "the shelf no longer carries the VM-free seed games"


def test_the_glass_census_judges_verdict_and_crossings():
    """tools/vm_free_census.py --board's judgement: the run's verdict must be
    the host's, a VM-free run's books from launch to the exit's request hold
    no APP, SERVICE or REFUSED crossing, and no CONSOLE one when the kernel
    drove it, and the run then ends."""
    from tools.vm_free_census import judge
    want = ("lua", True, "free")
    run = {"runtime": "lua", "vm_free": True, "why": "free"}
    assert judge(want, run, [0, 0, 0, 0, 0, 0], True, True) == []
    assert judge(want, run, [40, 0, 0, 0, 0, 0], True, False) == []
    assert judge(want, run, [40, 0, 0, 0, 0, 0], True, True) == [
        "40 console crossings in a kernel-driven run"]
    assert judge(want, run, [0, 1, 0, 2, 3, 4], True, False) == [
        "1 app crossings", "2 service crossings", "3 refused crossings",
        "4 role crossings"]
    assert judge(want, run, [0, 0, 0, 0, 0, 0], False, True) == ["the run did not end"]
    assert judge(want, run, None, True, False) == ["no run in the kernel's Player"]
    assert judge(want, None, None, True, False)[0].startswith("verdict")
    assert judge(("python", False, "runtime"),
                 {"runtime": "python", "vm_free": False, "why": "runtime"},
                 None, True, False) == []


def test_a_compiled_game_holding_full_access_or_a_folder_runs_with_no_vm(tmp_path):
    """`full_access` decides only whether an unsigned module loads, and a
    folder grant is the run's files in C (moy_play_rule.c's clause 3): a
    compiled game holding them keeps no VM, where a Lua cart holding a folder
    grant still does."""
    man = {"format": "moy-1", "title": "T", "runtime": "wasm", "main": "main.wasm",
           "moybyte": {"type": "game", "permissions": ["files:roms", "full_access"]}}
    assert moy_play.census(_cart(tmp_path, "g.moy", man, main="main.wasm")) \
        == ("wasm", True, "free")
    lua = {"format": "moy-1", "title": "T", "runtime": "lua", "main": "main.lua",
           "moybyte": {"type": "game", "permissions": ["files:roms"]}}
    assert moy_play.census(_cart(tmp_path, "l.moy", lua)) \
        == ("lua", False, "permission files:roms")


def test_a_native_run_is_judged_as_the_launch_judges_it(tmp_path):
    """`census(tier=...)` is the launch's verdict for the module the console
    picked: a native game the front may take answers "native", and one
    holding a permission outside the set keeps the VM by its name."""
    man = {"format": "moy-1", "title": "T", "runtime": "wasm", "main": "main.wasm",
           "moybyte": {"type": "game", "native": ["esp32p4"],
                       "permissions": ["files:roms", "full_access"]}}
    d = _cart(tmp_path, "n.moy", man, main="main.wasm")
    assert moy_play.census(d, tier="elf") == ("elf", False, "native")
    assert moy_play.census(d, tier="wasm") == ("wasm", True, "free")
    man["moybyte"]["permissions"] = ["full_access", "launch"]
    d = _cart(tmp_path, "m.moy", man, main="main.wasm")
    assert moy_play.census(d, tier="elf") == ("elf", False, "permission launch")


# The permissions that take a native game off the kernel's front, and why.
OFF_FRONT = {
    "launch": "the app it opens opens in the console's own frame",
    "front": "it lets a launch through from the background: the same frame",
    "signin": "a Lua app's page of the console's; no native row",
    "screen": "a Lua or a Python cart's; no native row",
    "installed": "the list is the home's own, the console's Python",
    "appearance": "a theme is the console's; no native row",
    "console": "a script's print; no native row",
    "autostart": "a service's; a game is none",
}


def test_a_native_game_holds_every_permission_its_own_thread_serves(tmp_path):
    """Rule 3's native clause against the call table: a permission passes
    when no row it opens to a native module is the Python console's, and one
    that opens none is a device API's, a socket's, or named in OFF_FRONT. A
    permission added to native/os_calls.json lands in one or the other."""
    with open(os.path.join(ROOT, "native", "os_calls.json")) as f:
        table = json.load(f)
    python = set()
    for r in table["rows"]:
        if r.get("elf") is not None and r.get("perm") and r.get("server") not in (None, "c"):
            python.update([r["perm"]] if isinstance(r["perm"], str) else r["perm"])
    assert python == {"front", "installed"}
    for p in table["permissions"]:
        perm = "lease:uart1" if p["perm"] == "lease" else p["perm"]
        man = {"format": "moy-1", "title": "T", "runtime": "elf", "main": "main.elf",
               "moybyte": {"type": "game", "native": ["esp32p4"], "permissions": [perm]}}
        d = _cart(tmp_path, "g_%s.moy" % perm.replace(":", "_"), man, main="main.elf")
        off = perm in OFF_FRONT or p["grants"] == "marker"
        assert moy_play.census(d, tier="elf") \
            == ("elf", False, "permission " + perm if off else "native"), perm
