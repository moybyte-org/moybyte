"""What stays behind after a run (#456, phase 6): a cart of every kind is
started, played and ended in every way it can end, on the handheld and on the
desk, and the Player, the run and the console are compared, field by field,
with how they were before (stays_behind.py, which names no field but the few
that may last, `LASTS` and `HOLDS`). Then the next cart starts, and runs as it does on a
console that ran none before it.

A row here reads `<path> was X, is Y`, `<path> holds the run's <thing>` or
`the next cart runs with <path> Y, not X`: whoever set it ends it where the
run ends (`Player.release_world`), or it is a row of the lists with why it
lasts and what ends it."""

import gc
import json
import os
import re
import shutil
import sys
import time

import pytest

import stays_behind as S
from test_wasm_cart import _binding_or_skip, _wat_cart
from ws_helpers import build_desktop_ws, build_ws, hold_ticks, make_drv, settle_badges

DT = 1 / 30
HERE = os.path.dirname(os.path.abspath(__file__))

# The cart that runs next, and before: it asks for nothing.
NEXT = '''
n = [0]
def _init():
    n[0] = 1
def _update(dt):
    n[0] += 1
def _draw():
    cls(n[0] % 2)
    print("next", 8, 8, 7)
'''
# A game that asks for what a run can be given; its A stops it.
GAME = '''
n = [0]
world = None
def chosen():
    n[0] += 1
def _init():
    global world
    textmode(True)
    view(160, 120)
    menuitem(1, "Row", chosen)
    world = make_layer(64, 64)
    world.cls(3)
    background(3)
    camera(3, 4)
    pmem(3, 44)
    music(0)
    sfx(0)
def _update(dt):
    n[0] += 1
    if btnp("a"):
        raise ValueError("boom")
    btn("b"); keyp(); touch()
def _draw():
    draw_layer(world)
    spr(1, 4, 4)
'''
LUA = '''
local n = 0
function _init()
  textmode(true)
  view(160, 120)
  menuitem(1, "Row", function() n = n + 1 end)
  pmem(3, 44)
  music(0)
  sfx(0)
end
function _update(dt)
  n = n + 1
  if btnp("a") then error("boom") end
end
function _draw()
  cls(2)
  spr(1, 4, 4)
end
'''
WASM = """
(module
  (import "moy" "cls" (func $cls (param i32)))
  (import "moy" "btnp" (func $btnp (param i32 i32) (result i32)))
  (memory (export "memory") 1 1)
  (func (export "_init"))
  (func (export "_update") (param f32)
    (if (call $btnp (i32.const 4) (i32.const 0)) (then unreachable)))
  (func (export "_draw") (call $cls (i32.const 8))))
"""
# An app that lays out and draws its own page; its A stops it.
PANEL = '''
w = h = 0
def _layout(width, height, fs):
    global w, h
    w, h = width, height
def _update(dt):
    if btnp("a"):
        raise ValueError("boom")
def _draw():
    cls(1)
    print("panel", 8, 8, 7)
'''
# An app of the UI tree; A on a row stops it.
APP = '''
s = ui.state(items=ui.model(key="name", name=""), cur=ui.row_of("items"))
ui.app("Lister", icon="list")
def opened():
    s.items = [{"name": "Item %d" % n} for n in range(1, 21)]
def pick(row):
    s.cur = row
    raise ValueError("boom")
ui.hook("opened", opened)
ui.action("pick", "Pick", pick, takes="row")
def build():
    with ui.page("Lister"):
        with ui.rows("items", cur="cur"):
            ui.link("pick", label="{.name}")
'''
SCRIPT = '''
print("hi")
def _update(dt):
    pass
'''
SERVICE = '''
def moy_start():
    moybyte.on("ping", lambda sender, n: None)
    moybyte.every(1, boom)
def boom():
    raise ValueError("boom")
'''
PAPER = '''
world = make_layer(32, 32)
def _update(dt):
    pass
def _draw():
    cls(4)
    draw_layer(world)
'''


def _carts(root):
    from runtime import host_app
    store = host_app.moy_carts
    store.ensure_dirs(root)
    store.create("Next", root, src=NEXT, type="game")
    store.create("Game", root, src=GAME, type="game")
    store.create("Lua", root, src=LUA, type="game", runtime="lua", main="main.lua")
    store.create("Panel", root, src=PANEL, type="app")
    store.create("Paper", root, src=PAPER, type="wallpaper")
    store.create("Torn", root, src=PAPER.replace("pass", "raise ValueError('boom')"), type="wallpaper")
    store.create("Torn service", root, src=SERVICE, type="service")
    _wat_cart("Compiled", WASM, 1)(root)
    shutil.copytree(os.path.join(HERE, "fixtures", "apps", "echo_lua.moy"),
                    os.path.join(root, "echo_lua.moy"))
    d = os.path.join(root, "lister.moy")
    os.makedirs(d)
    with open(os.path.join(d, "main.py"), "w") as f:
        f.write(APP)
    with open(os.path.join(d, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "title": "Lister", "id": "local.lister", "runtime": "python",
                   "main": "main.py", "extensions": ["moybyte.uitree"],
                   "moybyte": {"type": "app", "permissions": []}}, f)


@pytest.fixture(params=["hand", "desk"])
def ws(request, tmp_path, monkeypatch):
    """A handheld's console and a P4's desk, their covers loaded, on a clock
    that moves with their frames: what a slice of time gets done is the same
    however busy the machine is."""
    now = [1000000]
    hold_ticks(monkeypatch, now, us=True)
    world = sys.modules.get("moy_world")
    if world is not None:
        world._NOW[0] = None        # one for the process: an earlier test's may stand
    play = sys.modules.get("moy_play")
    if play is not None:
        del play._BOUND[:]          # as the C run a test left open holds it, until the next one ends
    _carts(str(tmp_path / "carts"))
    ws = build_ws(tmp_path) if request.param == "hand" else \
        build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    ws.shape = request.param
    ws.clock = now
    ws.drv = make_drv(ws)
    if ws.shape == "desk":
        ws.home.open_desk()
    frames(ws, 40)
    return ws


def frames(ws, n=3):
    for _ in range(n):
        ws.clock[0] += 33
        ws.drv.frame(DT)


def rested(ws):
    settle_badges(ws)
    frames(ws, 4)


def cart(ws, title):
    return next(c for c in ws.carts.all if c["title"] == title)


def opened(ws, title):
    ws.open(cart(ws, title))
    frames(ws, 4)
    assert ws.cart_error is None, ws.cart_error


# -- the ways a run ends -------------------------------------------------------

def _choose(ws, row):
    ws.pause.show()
    frames(ws, 2)
    ws.pause.choose(ws.pause.rows.index(row))


def _quit(ws):
    _choose(ws, "Quit")


def _restart(ws):
    _choose(ws, "Restart")
    frames(ws)
    _quit(ws)


def _stop(ws, row):
    ws.drv.press("a")
    frames(ws, 4)
    assert ws.pause.open and ws.pause.stopped, "the cart did not stop"
    ws.pause.choose_row(row)
    frames(ws)


def _crash(ws):
    _stop(ws, ws.pause.HOME)


def _crash_again(ws):
    _stop(ws, ws.pause.RESTART)
    _quit(ws)


def _own_quit(ws):
    ws.input.cart_quit = True       # the cart's quit()
    ws.mark_dirty()
    frames(ws, 2)


def _tasks(ws):
    ws.open_tasks()
    frames(ws, 2)
    ws.tasks_close("desktop")
    frames(ws)
    ws.close_tasks()


def _others(ws):
    """Every run beside the front one closed."""
    for p in list(ws.procs.list):
        ws.procs.close(p)
    frames(ws)


def _replaced(ws):
    opened(ws, "Next")
    _others(ws)                     # the desk's opens beside it
    _quit(ws)


def _itself(ws):
    ws.open(ws.cart)
    frames(ws)
    _quit(ws)


def _aside(ws):
    """Behind another run, and closed there."""
    if ws.shape == "hand":
        assert ws.procs.minimise()
        frames(ws)
    else:
        opened(ws, "Next")
        _quit(ws)
        frames(ws)
    _others(ws)
    if ws.run.player.pid is not None:       # closing Next brought it back in front
        _window(ws)


def _home(ws):
    ws.home.go_home()
    _others(ws)


def _window(ws):
    ws.wm.toggle_max(ws.wm.windows["desktop"])
    frames(ws)
    ws.wm.close_window_kind("desktop")


ENDS = {"quit": _quit, "restart": _restart, "crash": _crash, "crash, restart": _crash_again,
        "its own quit": _own_quit, "task manager": _tasks, "replaced": _replaced,
        "opened again": _itself, "put aside": _aside, "home": _home, "window": _window}


def _ways(*names):
    return lambda ws: {n: ENDS[n] for n in names if n != "window" or ws.shape == "desk"}


# -- what runs -------------------------------------------------------------------

def _a(title):
    return lambda ws: opened(ws, title)


def _files(ws):
    ws.spine.open_app(ws.app("files"))
    frames(ws)


def _files_ends(ws):
    def replaced(ws):
        opened(ws, "Next")
        _quit(ws)
        frames(ws)
        if ws.shape == "desk":
            ws.wm.close_window_kind("files")
    ends = {"back": lambda ws: ws.spine.exit(), "home": _home, "replaced": replaced}
    if ws.shape == "desk":
        ends["window"] = lambda ws: ws.wm.close_window_kind("files")
    return ends


def _service(title):
    def start(ws):
        import scheduler
        assert scheduler.start_cart(ws, cart(ws, title)), "the service did not start"
        frames(ws)
        return list(scheduler.SCHED.services())[-1].pid
    return start


def _service_ends(ws):
    import scheduler
    stop = lambda ws: [ws.procs.stop_service(p.pid) for p in list(scheduler.SCHED.services())]  # noqa: E731
    return {"stopped": stop}


def _torn_ends(ws):
    import scheduler

    def crashed(ws):
        time.sleep(0.003)           # its wake comes due, and raises
        frames(ws)
        assert list(scheduler.SCHED.services())[-1].state == scheduler.EXITED, "it did not crash"
    return {"crash": crashed}


def _wallpaper(cid, runs=True):
    def start(ws):
        ws.look.select_wallpaper(cid, persist=False)
        frames(ws)
        assert (ws.wallpaper._wp_update is not None) is runs
    return start


def _paper_ends(ws):
    return {"put off": lambda ws: ws.look.select_wallpaper(None, persist=False)}


def _saver(ws):
    ws.saver_state(True)
    frames(ws)


def _junior(ws):
    ws.open_in_editor(cart(ws, "Moy's Jump"))
    frames(ws)
    assert ws.editor_app.junior
    if ws.shape == "hand":
        ws.editor_app.leave()
    else:
        ws.editor_app.junior_play()
    frames(ws)
    assert ws.run.player.update is not None


def _playtest(ws):
    ws.open_in_editor(cart(ws, "Game"))
    frames(ws)
    ws.text.set_menu_view("code")
    frames(ws)
    ws.text.leave_menu()
    frames(ws)
    assert ws.run.player.update is not None


def _editor_ends(ws):
    """The run ended back into the Editor, and the Editor left."""
    def left(end):
        def go(ws):
            end(ws)
            frames(ws)
            if ws.shape == "desk" and "menu" in ws.wm.windows:
                ws.wm.close_window_kind("menu")
            _home(ws)
        return go
    return {"quit": left(_quit), "restart": left(_restart), "its own quit": left(_own_quit), "home": _home}


def _editor_seen(ws):
    """The Editor built, on each page the runs start from."""
    for title in ("Moy's Jump", "Game"):
        ws.open_in_editor(cart(ws, title))
        frames(ws)
        if title == "Game":
            ws.text.set_menu_view("code")
            frames(ws)
        if ws.shape == "desk":
            ws.wm.close_window_kind("menu")
        _home(ws)
        frames(ws)


def _files_seen(ws):
    _files(ws)
    _home(ws)
    if ws.shape == "desk":
        ws.wm.close_window_kind("files")
    frames(ws)


def _script(ws):
    from runtime import moy_carts
    ok, why = ws.run_script("docs", moy_carts.save_file("docs", "hi.py", SCRIPT, ws.carts_root))
    assert ok, why
    frames(ws)


# {kind: (its start, its ends on a console, what the console has seen before)}
KINDS = {
    "python game": (_a("Game"), _ways(*ENDS), None),
    "lua game": (_a("Lua"), _ways(*ENDS), None),
    "compiled game": (_a("Compiled"), _ways("quit", "restart", "crash", "put aside", "window"), None),
    "world game": (_a("Star Catcher"), _ways("quit", "restart", "put aside"), None),
    "tree app": (_a("Lister"), _ways("quit", "crash", "task manager", "replaced", "home", "put aside", "window"), None),
    "verbs app": (_a("Panel"), _ways("quit", "crash", "its own quit", "home", "put aside", "window"), None),
    "script": (_script, _ways("its own quit", "home"), None),
    "junior": (_junior, _editor_ends, _editor_seen),
    "playtest": (_playtest, _editor_ends, _editor_seen),
    "system app": (_files, _files_ends, _files_seen),
    "service": (_service("Echo"), _service_ends, None),
    "service that crashes": (_service("Torn service"), _torn_ends, None),
    "wallpaper": (_wallpaper("local.paper"), _paper_ends, None),
    "wallpaper that crashes": (_wallpaper("local.torn", False), _paper_ends, None),
    "screensaver": (_saver, lambda ws: {"left": lambda ws: ws.saver_state(False)}, None),
}


# -- the comparison -----------------------------------------------------------------

def _shell_alone(ws):
    """What a console shows with no cart running."""
    _home(ws)
    frames(ws)
    ws.open_settings()
    frames(ws)
    ws.spine.exit()
    frames(ws)
    ws.open_tasks()
    frames(ws, 2)
    ws.close_tasks()
    frames(ws, 2)
    rested(ws)


class Before:
    """The console before the runs: `fresh`, one that ran nothing; `next`,
    the cart Next running; `moved`, the paths the shell moves with no cart
    running, and `ticks`, those that differ between two runs of Next."""

    def __init__(self, ws, seen):
        self.fresh = S.console(ws).let_go()
        if seen is not None:
            seen(ws)
        runs = []
        for _ in range(2):
            opened(ws, "Next")
            runs.append(S.console(ws).let_go())
            _quit(ws)
            rested(ws)
            quiet = S.console(ws)
            _shell_alone(ws)
            self.now = S.console(ws)
        self.next = runs[1]
        self.open = False           # whether the last run's workspace stood open (S.WORKSPACE)
        self.moved = {p for p, _a, _b in S.differ(quiet, self.now) if S.head(p) not in S.RUN}
        self.ticks = {p for p, _a, _b in S.differ(*runs)}


def _case(ws, was, start, over, workspace):
    """One run started and ended: the rows of what stayed behind."""
    pid = start(ws) or ws.run.player.pid
    mine = S.of_run(ws, was.now)
    kept = S.Kept(mine)
    over(ws)
    rested(ws)
    pl = ws.run.player
    assert not ws.procs.list and pl.ns is None and pl.lua is None and pl.pid is None, "the run goes on"
    now = S.console(ws)
    rows = [("%s was %r, is %r" % r, r[0]) for r in S.differ(was.now, now)
            if r[0] not in was.moved and S.head(r[0]) not in S.RUN and S.state(r)]
    rows += [("%s was %r, is %r" % r, r[0]) for r in S.differ(was.fresh, now) if S.head(r[0]) in S.RUN]
    rows = [t for t, p in rows if not S.lasts(p, workspace or was.open)]
    rows += ["%s holds %s" % r for r in S.held(mine, now) if not S.may_hold(r[0], workspace or was.open)]
    ids = set(now.ids)
    mine.clear()
    was.now.let_go()
    was.now = now
    rows += ["%s holds %s" % r for r in kept.rows(ids)]
    rows += S.wakes_of(pid) if pid else []
    was.open = workspace
    opened(ws, "Next")
    on = S.console(ws)
    rows += ["the next cart runs with %s %r, not %r" % (p, b, a) for p, a, b in S.differ(was.next, on)
            if p not in was.moved and p not in was.ticks and not S.lasts(p, started=True)
            and (S.head(p) in S.RUN or S.state((p, a, b)))]
    _quit(ws)
    rested(ws)
    return rows


@pytest.mark.parametrize("kind", KINDS)
def test_a_run_leaves_nothing_behind(ws, kind):
    if kind == "compiled game":
        _binding_or_skip()
    start, ends, seen = KINDS[kind]
    was = Before(ws, seen)
    found = {}
    for end, over in ends(ws).items():
        for row in _case(ws, was, start, over, ws.shape == "desk" or end == "task manager"):
            found.setdefault(row.split(" was ")[0], [row, []])[1].append(end)
    assert not found, "%s, %s: %d places\n%s" % (kind, ws.shape, len(found), "\n".join(
        "  %.240s   (%s)" % (row, ", ".join(e)) for row, e in found.values()))


# -- pages ------------------------------------------------------------------------

PAGES = ("achievements_ui", "appearance_ui", "cc_ui", "confirm_ui", "log_ui", "month_ui", "pause_ui",
         "perms_ui", "services_ui", "settings_rows", "settings_ui", "tasks_ui")


@pytest.fixture(scope="module")
def blobs():
    """The pages those tests show, compiled as an image carries them."""
    sys.path.insert(0, os.path.join(S.ROOT, "tools"))
    import uitree_compile as UC
    return UC.compile_modules(PAGES).pages


def _pages(ws):
    """{page: (its showing, its going)} of the shell's cards, questions,
    popovers, menus and Settings' pages; a showing `twice` is a second
    before the first has gone."""
    pause, sl = ws.pause, ws.settings_layer
    settings = {"settings " + p: (lambda p=p: sl.open_page(p), sl.close_page)
                for p in ("achievements", "log", "permissions", "tz", "crash", "services", "appearance")}
    menus = {w: (lambda w=w: ws.toggle_popover(w), ws.close_popover) for w in ("clock", "control", "menu")}
    return dict(settings, **menus, **{
        "the task manager": (ws.open_tasks, ws.close_tasks),
        "a question": (lambda: ws.confirm.ask(cart(ws, "Next")), ws.confirm.cancel),
        "the pause card": (pause.show, pause.close),
    })


@pytest.mark.parametrize("twice", [False, True], ids=["closed between", "over itself"])
def test_a_page_shown_again_leaves_nothing_behind(ws, blobs, twice, monkeypatch):
    """Loaded from its blob, as on a board: from the second round on, the
    engine's memory in C and every field of the console stand as after the
    round before."""
    import moy_uitree
    import uitree_aot
    loaded = set()
    load = uitree_aot.load
    monkeypatch.setattr(uitree_aot, "BLOBS", blobs)
    monkeypatch.setattr(uitree_aot, "load",
                        lambda eng, x, blob: (loaded.add(uitree_aot.key(eng.pages[0])), load(eng, x, blob))[1])
    ws.open_settings()
    frames(ws)
    found = []
    for name, (show, go) in _pages(ws).items():
        if name == "the pause card":
            opened(ws, "Next")
        was = None
        for n in range(3):
            for _ in range(1 + twice):
                show()
                frames(ws, 3)
            go()
            frames(ws, 3)
            gc.collect()
            now = (moy_uitree.mem()[0], moy_uitree.mem()[2])
            snap = S.console(ws).let_go() if n else None
            if n > 1:
                if now != was[0]:
                    found.append("%s: %+d bytes, %+d blocks in the pages' engine a showing"
                                 % (name, now[0] - was[0][0], now[1] - was[0][1]))
                found += ["%s: %s was %r, is %r" % ((name,) + r) for r in S.differ(was[1], snap) if S.state(r)]
            was = now, snap
    assert {k.split(".")[0] for k in loaded} == set(PAGES), sorted(loaded)
    assert not found, "\n".join(found)


def test_a_field_added_tomorrow_is_covered(ws, monkeypatch):
    """One on the Player, one on a service of the console's, a thing of the
    run's under a new name, one in a module's table and one the console has
    no path to: each is named, and nothing here or in the lists knows it."""
    import appearance
    was = Before(ws, None)
    apart = []

    def start(ws):
        opened(ws, "Game")
        pl = ws.run.player
        pl.tomorrow = 5
        ws.look.tomorrow = "a text"
        ws.home.tomorrow = pl.ns["world"]
        monkeypatch.setattr(appearance, "TOMORROW", [pl.ns["chosen"]], raising=False)
        apart.append(pl.ns["_draw"])
    rows = "\n".join(_case(ws, was, start, _quit, True))
    for path in ("player.tomorrow was", "ws.look.tomorrow was", "ws.home.tomorrow holds",
                 "appearance.TOMORROW", "(no path) holds the run's player.draw"):
        assert path in rows, (path, rows)


def test_each_row_of_the_list_names_a_field_there_is():
    """A row whose field is gone goes with it."""
    names = set()
    for m in ("runtime", "device"):
        for d, _dirs, files in os.walk(os.path.join(S.ROOT, m)):
            for f in files:
                if f.endswith(".py"):
                    with open(os.path.join(d, f)) as fh:
                        names |= set(re.findall(r"\w+", fh.read()))
    gone = [g for globs, _why, _until in S.LASTS + S.HOLDS + S.WORKSPACE + S.FOUND for g in globs.split()
            for last in [re.findall(r"\w+\*?", g)[-1]]
            if not (any(n.startswith(last[:-1]) for n in names) if last.endswith("*") else last in names)]
    assert not gone, "no such field: %s" % gone
