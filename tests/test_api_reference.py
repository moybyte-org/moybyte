"""docs/api_reference.md is the one list of what a cart, an app and the shell
can call, and what it says is so.

Its facts are written from the tables by tools/gen_os_table.py, which
tests/test_os_table.py holds it to: a table's name with no row does not
generate. Here is what no table knows: that the Python and the Lua a run
really holds are what the page's `in` says, that no name a program finds is
missing from it, that its examples run, and that the level beside a name is
the one tools/api_level.py finds in a cart that uses it.
"""

import ast
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import api_level  # noqa: E402
import gen_os_table  # noqa: E402
from gen_os.reference import PAGE, cells, row_names  # noqa: E402

LANG = re.compile(r"[A-Za-z]+")


def rows():
    """[{table, names, in, needs, since, example, call}] of the marked tables."""
    out, table, head = [], None, None
    with open(PAGE, encoding="utf-8") as f:
        for line in f.read().split("\n"):
            m = re.match(r"<!-- names: (\w+) -->", line)
            if m:
                table, head = m.group(1), None
            elif table and line.startswith("|"):
                row = cells(line)
                if head is None:
                    head = row
                elif not set(row[0]) <= set("-: "):
                    r = dict(zip(head, row))
                    r.update(table=table, call=row[0], names=row_names(row[0]))
                    out.append(r)
            elif line.strip() and head:
                table = None
    return out


ROWS = rows()


def held(lang, *tables):
    """The names the page says `lang` has, of the tables named."""
    return [n for r in ROWS if r["table"] in tables for n in r["names"]
            if r["in"] == "all" or lang in LANG.findall(re.sub(r"`[^`]*`", "", r["in"]))]


def example(r):
    m = re.match(r"^`(.*)`$", r.get("example", ""))
    return m.group(1).replace("\\|", "|") if m else None


def is_c(r):
    langs = LANG.findall(re.sub(r"`[^`]*`", "", r["in"]))
    return r["in"] != "all" and not {"Python", "Lua"} & set(langs) and "game" not in langs


# -- the facts -----------------------------------------------------------------

def _cart(tmp_path, name, runtime, src, typ, perms, ext=(), world=None, files=()):
    d = tmp_path / "carts" / (name + ".moy")
    d.mkdir(parents=True)
    ven = {"type": typ, "permissions": list(perms)}
    if world is not None:
        ven["world"] = world
    ven["assets"] = {"scenes": ["level1", "level2"]}
    main = "main.lua" if runtime == "lua" else "main.py"
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": name, "id": "test." + name.lower(), "runtime": runtime, "main": main,
        "canvas": "320x240", "extensions": list(ext), "writable": ["save/"], "moybyte": ven}))
    (d / main).write_text(src)
    (d / "scenes").mkdir()
    for s in ("level1", "level2"):
        (d / "scenes" / (s + ".moyscene")).write_text(json.dumps(
            {"format": "moyscene-1", "name": s, "sheet": None, "tilemap": None, "actors": [
                {"tag": "hero", "tile": 1, "x": 40, "y": 40}, {"tag": "coin", "tile": 2, "x": 80, "y": 40}]}))
    for rel, text in files:
        (d / rel).parent.mkdir(exist_ok=True)
        (d / rel).write_text(text)
    return d


def _play(tmp_path, title, frames=3):
    from runtime.host_app import build_workstation
    from ws_helpers import select_on_home
    ws = build_workstation(str(tmp_path / "carts"))
    ws.consent.made("test." + title.lower())
    if "lua" not in ws.runtimes:
        pytest.skip("no host Lua tier")
    assert select_on_home(ws, title) is not None
    ws.open(plan="solo")
    for _ in range(frames):
        ws.input.begin_frame()
        ws.mark_dirty()
        ws.frame(1.0 / 30)
    return ws


PERMS = ("files", "prefs", "clipboard", "appearance", "launch", "notifications", "alarms", "front", "installed", "signin", "house", "screen",
         "multiplayer", "lease", "http")


def _missing_lua(ws):
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return ws.run.player.lua.get_global("GONE")


LUA_ASK = """GONE = "?"
function _init()
  local gone = {}
  for _, path in ipairs({%s}) do
    local v = _G
    for key in path:gmatch("[^.]+") do v = v and v[key] end
    if v == nil then gone[#gone + 1] = path end
  end
  GONE = table.concat(gone, " ")
end
function _draw() end
"""


@pytest.mark.parametrize("typ", ("game", "app"))
def test_a_lua_cart_holds_every_name_the_page_gives_lua(tmp_path, typ):
    if typ == "game":
        names = [n for n in held("Lua", "game") if not n.startswith("pin_")]     # a permission's
        perms = ()
    else:
        # the device objects are their devices', test_device_objects.py's
        devices = {"moybyte." + d["name"] for d in gen_os_table.load()["devices"]}
        names = [n for n in held("Lua", "call", "own") if n.rpartition(".")[0] not in devices and n not in devices]
        perms = PERMS
    assert len(names) > 40
    _cart(tmp_path, "Ask", "lua", LUA_ASK % ", ".join('"%s"' % n for n in names), typ, perms)
    assert _missing_lua(_play(tmp_path, "Ask")) in ("", b"")


def test_a_lua_world_cart_holds_every_name_of_the_event_world(tmp_path):
    names = held("Lua", "world")
    _cart(tmp_path, "Ask", "lua", LUA_ASK % ", ".join('"%s"' % n for n in names), "game", (),
          ext=("moybyte.world",), world={"view": "side"})
    assert _missing_lua(_play(tmp_path, "Ask")) in ("", b"")


def test_python_holds_every_name_the_page_gives_it_and_no_more():
    """An app's globals under every permission, and the moybyte module's
    calls: each is on the page, and each name of the page is one of them."""
    from runtime import cart_verbs, moybyte, system_api
    page = set(held("Python", "call", "own", "game"))
    # The module's own machinery: what the console calls it with.
    shell = {"Wakes", "bind", "end", "hand_item", "on_end", "own_queue", "panel_of", "status_panel"}
    calls = {"moybyte." + n for n, f in vars(moybyte).items()
             if not n.startswith("_") and callable(f) and getattr(f, "__module__", "") == moybyte.__name__
             and n not in shell}
    faces = {"moybyte." + n for n in ("http", "socket", "mic", "lora", "ble", "usb", "midi", "camera", "media", "leds", "house")}
    said = {n for n in page if n.startswith("moybyte.")}
    import living_sprites
    picture = {"moybyte.picture." + n for n in vars(living_sprites.Picture) if not n.startswith("_")}
    assert said == calls | faces | picture | {"moybyte.house.pair"}
    src = open(system_api.__file__, encoding="utf-8").read()
    given = set(re.findall(r'ns\["(\w+)"\]', src)) - {"files", "prefs", "clipboard"}
    files = {"files." + n for n, f in vars(system_api.ScopedFiles).items() if not n.startswith("_")} | {"files.kind"}
    rest = {n for n in page if not n.startswith("moybyte.")} - set(cart_verbs.CART_VERBS)
    assert rest == given | files | {"prefs.get", "prefs.set", "prefs.clear", "clipboard.put_text",
                                    "clipboard.text", "clipboard.kind", "clipboard.seq"}


# What a device's face has for the console alone.
FACE_OWN = {"present", "sweep"}
CONSOLE_OWN = {"http": {"take", "dial", "settle"}, "mic": {"frame"},
               "media": {"attach", "frame", "listen", "where", "held", "running"}}


def test_the_device_objects_list_every_call_of_their_faces():
    with open(PAGE, encoding="utf-8") as f:
        text = f.read()
    from runtime import dev_http
    folder = os.path.dirname(dev_http.__file__)
    for name in ("http", "socket", "mic", "lora", "ble", "usb", "midi", "camera", "media", "leds", "house"):
        part = re.search(r"^### `moybyte\.%s`\n(.*?)(?=^#)" % name, text, re.M | re.S).group(1)
        said = {}
        for line in part.split("\n"):
            if line.startswith("| `"):
                for code in re.findall(r"`([^`]+)`", cells(line)[0]):
                    said[code.split("(")[0]] = code
        with open(os.path.join(folder, "dev_%s.py" % name), encoding="utf-8") as f:
            fns = {n.name: n.args for n in ast.parse(f.read()).body
                   if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")}
        assert set(said) == set(fns) - FACE_OWN - CONSOLE_OWN.get(name, set()), name
        for fn, code in said.items():
            want = len([a for a in fns[fn].args if a.arg != "pid"])
            got = len(ast.parse(code.replace("...", "0"), mode="eval").body.args) + len(
                ast.parse(code.replace("...", "0"), mode="eval").body.keywords)
            assert got == want, (name, code)


# -- the levels ----------------------------------------------------------------

def test_every_row_has_its_level_and_no_script_needs_a_later_one(tmp_path):
    from runtime.moy_store_base import API_LEVEL
    for i, r in enumerate(ROWS):
        levels = [int(x) for x in re.findall(r"\b\d+\b", re.sub(r"`[^`]*`", "", r["since"]))]
        assert levels and max(levels) <= API_LEVEL, r["call"]
        code = example(r)
        if code is None or is_c(r):
            continue
        d = tmp_path / str(i)
        d.mkdir()
        (d / "main.py").write_text(code + "\n")
        assert api_level.source_level(str(d))[0] <= max(levels), r["call"]


# -- the examples --------------------------------------------------------------

# What the examples raise lands here, past a run another app takes the place of.
WRONG = []

RUN = '''
import sys
WRONG = sys.modules["%s"].WRONG


def _try(code, env):
    g = dict(globals())
    g.update(env)
    try:
        exec(code, g)
    except SystemExit:
        pass
    except Exception as e:
        WRONG.append((code, type(e).__name__, str(e)))
''' % __name__


def _scripts(*tables):
    """[(names, example)] a script runs: not C's, and not a hook's."""
    return [(r["names"], example(r)) for r in ROWS
            if r["table"] in tables and example(r) is not None and not is_c(r)]


def _wrong(ws):
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    got, WRONG[:] = list(WRONG), []
    return got


def test_the_examples_name_what_they_are_of():
    for r in ROWS:
        code = example(r)
        if code is not None and r["names"] != ["case"]:       # a `switch` makes it
            heads = [n.rpartition(".")[2] for n in r["names"]]
            assert any(re.search(r"(?<![a-z])%s\b" % re.escape(h), code) for h in heads), r["call"]


def test_a_game_s_examples_run(tmp_path):
    from runtime.moyimg import encode_moyimg
    todo = [c for _n, c in _scripts("hook", "game")
            if not c.startswith("pin_") and "pin_read" not in c and "prefs" not in c and "def moy" not in c]
    assert len(todo) > 55
    src = RUN + ("def _draw():\n    if WRONG or time() < 0:\n        return\n"
                 "    for code in TODO:\n        _try(code, {})\nTODO = %r\n" % (todo,))
    _cart(tmp_path, "Examples", "python", src, "game", (),
          files=(("levels/1.txt", "one"), ("images/hero.moyimg", encode_moyimg(8, 8, bytes(64)))))
    assert _wrong(_play(tmp_path, "Examples", 1)) == []


def test_an_event_world_s_examples_run(tmp_path):
    todo = [c for _n, c in _scripts("world")]
    first = [c for c in todo if "world.kind" in c]
    todo = [c for c in todo if c not in first and not c.startswith("@")]
    assert len(todo) > 20
    src = RUN + '''
world.kind("hero", tile=1)
world.kind("coin", tile=2, body="area")
for code in FIRST: _try(code, {})
def _update(dt):
    if stage.done: return
    stage.done = True
    for code in TODO:
        _try(code, {"hero": spawn("hero", 40, 40), "coin": spawn("coin", 40, 40)})
def _init():
    stage.done = False
@on("hero", "touch", "coin")
def met(self, coin): pass
'''
    src = "FIRST, TODO = %r, %r\n" % (first, todo) + src
    _cart(tmp_path, "Examples", "python", src, "game", (), ext=("moybyte.world",), world={"view": "side"})
    assert _wrong(_play(tmp_path, "Examples", 2)) == []


# a moving wallpaper's names: tests/test_living_sprites.py runs their examples
WALLPAPER = r"moybyte\.picture\b"


def test_an_app_s_examples_run(tmp_path):
    """Under every permission, on a radio with nobody near: a call refused
    by this console (an OSError) is not the example's fault."""
    todo = [c for _n, c in _scripts("call", "own")
            if not re.match(r"(\w+ = )?moybyte\.(mic|lora|ble|usb|midi|camera|leds|media|house|http|lease)\b", c)
            and "theme." not in c.split("(")[0] and "status_" not in c and "dev_xfer" not in c
            and not re.search(WALLPAPER, c)]
    assert len(todo) > 55
    src = ("import moybyte\nfrom array import array\nTODO = %r\n" % (todo,) + RUN +
           "def _init():\n    h = None\n    for code in TODO:\n        _try(code, {'h': H})\n    "
           "WRONG[:] = [w for w in WRONG if w[1] not in ('OSError', 'PermissionError')]\n"
           "try:\n    H = moybyte.dev_open('net', 'port=9')\nexcept OSError:\n    H = 0\ndef _draw():\n    cls(0)\n")
    _cart(tmp_path, "Examples", "python", src, "app", PERMS)
    from runtime import moy_store_base  # noqa: F401 -- the console's modules, before the run
    ws = _play(tmp_path, "Examples", 1)
    assert _wrong(ws) == []


UI = '''
s = ui.state(count=2, busy=False, loud=False, name="Ada", log="a", mode=ui.enum("a", "b", init="a"), pic=ui.IMAGE, day=0,
             items=ui.model(key="id", id="", name=""), keys=ui.model(key="k", k="", label=""),
             doc=ui.doc("hi", "plain"))
ui.app("Page")
ui.labels("MODES", {"a": "One", "b": "Two"})
ui.action("add", "Add", lambda: None)
ui.action("close", "Close", lambda: None)
ui.action("open", "Open", lambda row: None, takes="row")
ui.action("move", "Move", lambda a, b: None, takes="cells")


def paint(cv, w, h): cv.cls(0)


'''


def test_the_ui_kinds_examples_build(tmp_path):
    """A page each, in one app tools/uitree_check.py reads. A game's `items`
    stands on a game's page alone, and `panes` holds a page of its own."""
    import subprocess
    src, n = UI, 0
    for r in ROWS:
        name, code = r["names"][0], example(r)
        if r["table"] != "kind" or name in ("items", "panes"):
            continue
        n += 1
        src += "\n\ndef page_%s():\n    " % name + (
            code if name == "page" else 'with ui.page("Page"):\n        ' + code) + "\n"
    src += "\n\nbuild = page_page\n"
    d = _cart(tmp_path, "Page", "python", src, "app", (), ext=("moybyte.uitree",))
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "uitree_check.py"), str(d)],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0 and "%d pages" % n in r.stdout, r.stdout + r.stderr[-600:]


# -- the documents -------------------------------------------------------------

def test_every_link_into_the_page_lands():
    with open(PAGE, encoding="utf-8") as f:
        text = f.read()
    anchors = {re.sub(r"[^a-z0-9 _-]", "", h.lower()).strip().replace(" ", "-")
               for h in re.findall(r"^#+ (.*)$", text, re.M)}
    found = 0
    for base, _dirs, names in os.walk(os.path.join(ROOT, "docs")):
        if "history" in base or "issues" in base:
            continue
        for n in names:
            if n.endswith(".md"):
                with open(os.path.join(base, n), encoding="utf-8") as f:
                    body = f.read()
                for a in re.findall(r"api_reference\.md#([\w-]+)", body) + (
                        re.findall(r"\]\(#([\w-]+)\)", body) if n == "api_reference.md" else []):
                    found += 1
                    assert a in anchors, (n, a)
    assert found > 15
