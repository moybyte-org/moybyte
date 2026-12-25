"""The task manager (runtime/system/tasks_ui.py, docs/os_2026-11/processes.md
§6): the accounting held to a cart of known cost, the rows and their verbs,
the handheld's running set (the pause card's Minimise, a launch beside a
minimised game, Switch to) and the console's key held to open it."""

import subprocess
import gc
import tracemalloc

import pytest

from runtime import procs as procs_mod
from runtime import scheduler as S
from runtime import tasks_ui
from runtime.moy_input import InputTable
from unix_mp import require_unix_mp, runtime_tree
from ws_helpers import (build_desktop_ws, build_ws, build_ws_with_cart, boot_on_fixture,
                        make_drv, open_cart)

_DT = 1 / 30


@pytest.fixture(autouse=True)
def _night(monkeypatch):
    boot_on_fixture(monkeypatch)


# -- the accounting -------------------------------------------------------------

KNOWN = """
big = None
def _init():
    global big
    big = bytearray(200000)
def _update(dt=None):
    spend(2000)
def _draw():
    spend(1000)
    cls(1)
"""


def _clocked(monkeypatch):
    """The Player's microsecond clock and the running set's millisecond
    clock, moved only by the cart (`spend`) and the test."""
    from runtime import player as player_mod
    us = [10 ** 6]
    ms = [10 ** 4]
    monkeypatch.setattr(player_mod, "_ticks_us", lambda: us[0])
    monkeypatch.setattr(procs_mod, "_ticks_ms", lambda: ms[0])

    def spend(n):
        us[0] += n
    return us, ms, spend



def _rows(ws):
    """The task manager's rows but the achievements process's, the service
    every console runs (tests/test_achievements_proc.py holds its row)."""
    return [r for r in ws.procs.rows() if r[6] is None or r[6] != ws.ach.pid]

def test_a_cart_of_known_cost_reads_its_cpu_and_memory(tmp_path, monkeypatch):
    # The meter is the net allocation across the load; a cycle collection of an
    # earlier test's garbage inside that window reads as a negative allocation,
    # so the window opens on a collected heap and holds collection off.
    gc.collect()
    gc.disable()
    tracemalloc.start()
    try:
        ws = build_ws_with_cart(tmp_path, KNOWN.replace("spend(", "_spend("),
                                title="Known", type="game")
    finally:
        tracemalloc.stop()
        gc.enable()
    pl = ws.run.player
    assert 200000 <= pl.mem < 240000, pl.mem   # its `_init`'s bytearray, about
    us, ms, spend = _clocked(monkeypatch)
    pl.ns["_spend"] = spend
    drv = make_drv(ws)
    drv.frame(_DT)                     # the sample window opens here
    ms[0] += procs_mod.METER_MS
    ws.procs.account(ms[0])
    pl.us_upd = pl.us_draw = 0
    for _ in range(30):
        drv.frame(_DT)
    assert pl.us_upd == 30 * 2000 and pl.us_draw == 30 * 1000
    ms[0] += 1000
    ws.procs.account(ms[0] + procs_mod.METER_MS)   # one sample over 3000 ms
    assert pl.cpu == 90000 // (1000 + procs_mod.METER_MS)
    assert pl.us_upd == 0 and pl.us_draw == 0
    row = _rows(ws)[0]
    assert row[:4] == ("desktop", "Known", "game", "running")
    assert row[4] == pl.cpu and row[5] == pl.mem


def test_memory_is_absent_where_nothing_counts_it(tmp_path):
    assert not tracemalloc.is_tracing()
    ws = build_ws_with_cart(tmp_path, KNOWN.replace("spend(", "int("), title="Known",
                            type="game")
    assert ws.run.player.mem is None
    assert tasks_ui.mem_text(None) == "-" and tasks_ui.cpu_text(None) == "-"
    assert tasks_ui.mem_text(200000) == "~196K"
    assert tasks_ui.mem_text(3 << 20 | 1 << 19) == "~3.5M"
    assert tasks_ui.cpu_text(125) == "13%"


def test_a_services_callbacks_are_its_cpu_and_its_start_its_memory(tmp_path):
    import moybyte
    ws = build_ws(tmp_path)
    sched = S.SCHED
    tracemalloc.start()
    try:
        pid = sched.start({"id": "t.svc", "title": "Svc", "permissions": [],
                           "src": "import moybyte\nkeep = bytearray(50000)\n"
                                  "moybyte.every(1000, lambda: None)\n"})
    finally:
        tracemalloc.stop()
    try:
        sp = sched.procs[pid]
        assert 50000 <= sp.mem < 70000
        ws.procs._acct_t = 1
        ws.procs.account(1 + 2000)              # the sample its start's cost falls in
        sp.cost_us += 4000
        ws.procs.account(1 + 4000)
        assert sp.cpu == 2
        rows = [r for r in _rows(ws) if r[2] == "service"]
        assert rows == [("svc:%d" % pid, "Svc", "service", "background", 2, sp.mem, pid)]
        assert tasks_ui.verbs(rows[0]) == ["Stop"]
        ws.procs.stop_service(pid)
        assert [r for r in _rows(ws) if r[2] == "service"] == []
    finally:
        sched.reset()
        moybyte.WAKES.end(pid)


def test_a_crashed_service_offers_its_log(tmp_path):
    ws = build_ws(tmp_path)
    sched = S.SCHED
    try:
        pid = sched.start({"id": "t.bad", "title": "Bad", "permissions": [],
                           "src": "raise ValueError('no')\n"})
        assert pid is None
        sp = next(p for p in sched.procs.values() if p.name == "t.bad")
        row = next(r for r in _rows(ws) if r[2] == "service")
        assert row[3] == "crashed"
        assert tasks_ui.verbs(row) == ["Details", "Close"]
        opened = []
        ws.open_log = opened.append
        ws.tasks_layer._do("Details", row)
        assert opened == [sp.pid]
        ws.tasks_layer._do("Close", row)
        assert [r for r in _rows(ws) if r[2] == "service"] == []
    finally:
        sched.reset()


def test_on_the_vm_the_guard_counts_what_a_call_allocates(tmp_path):
    exe = require_unix_mp("moy_input", "moy_log", why="moy_guard.allocated on the VM")
    script = tmp_path / "alloc.py"
    script.write_text(
        "import sys\nsys.path[:0] = [%r]\nimport scheduler as S\n"
        "a = S.allocated()\nx = bytearray(100000)\nb = S.allocated()\n"
        "print('BIG', 100000 <= (b - a) & S.ALLOC_WRAP < 101000)\n"
        "def f():\n    a = S.allocated()\n    n = 0\n    while n < 1000:\n        n += 1\n"
        "    b = S.allocated()\n    return (b - a) & S.ALLOC_WRAP\n"
        "f()\nprint('NONE', f())\n" % runtime_tree())
    done = subprocess.run([str(exe), str(script)], capture_output=True, text=True,
                          timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "BIG True\n" in done.stdout and "NONE 0\n" in done.stdout, done.stdout


# -- the desk -------------------------------------------------------------------


def _desk_two(tmp_path):
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    drv.frame(_DT)
    for t in ("Star Catcher", "Brick Siege"):
        open_cart(ws, t)
        drv.frame(_DT)
        win = ws.wm.windows["desktop"]
        if win.saved is not None:
            ws.wm.toggle_max(win)
        drv.frame(_DT)
    return ws, drv


def test_the_desk_lists_both_games_and_switches_and_closes(tmp_path):
    ws, drv = _desk_two(tmp_path)
    ws.open_tasks()
    drv.frame(_DT)
    assert "tasks" in ws.wm.windows
    rows = _rows(ws)
    assert [(r[0], r[1], r[3]) for r in rows] == [
        ("desktop", "Brick Siege", "running"), ("run:1", "Star Catcher", "throttled")]
    assert tasks_ui.verbs(rows[0]) == ["Switch to", "Close"]
    assert tasks_ui.verbs(rows[1]) == ["Switch to", "Close"]
    ws.tasks_layer._do("Switch to", rows[1])
    assert ws.cart["title"] == "Star Catcher"
    ws.tasks_layer._do("Close", _rows(ws)[1])
    assert ws.procs.list == [] and ws.cart["title"] == "Star Catcher"
    ws.close_tasks()
    drv.frame(_DT)
    assert "tasks" not in ws.wm.windows


def test_the_system_menu_offers_the_task_manager(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    drv.frame(_DT)
    ws.toggle_sysmenu()
    row = next(r for r in ws.sysmenu.items if r[0] == "item" and r[4] == "Tasks")
    row[2]()
    drv.frame(_DT)
    assert ws.screen == "tasks"


# -- the handheld's running set -------------------------------------------------


def _hand(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    for _ in range(3):
        drv.frame(_DT)
    return ws, drv


def _minimise(ws, drv):
    ws.system_key()
    assert ws.pause.open and ws.pause.MINIMISE in ws.pause.rows
    ws.pause.choose(ws.pause.rows.index(ws.pause.MINIMISE))
    drv.frame(_DT)


def test_the_pause_cards_minimise_keeps_the_game_held_and_goes_home(tmp_path):
    ws, drv = _hand(tmp_path)
    open_cart(ws, "Star Catcher")
    for _ in range(3):
        drv.frame(_DT)
    pl = ws.run.player
    n = pl.ns["_update"]
    heard = []
    pl.ns["_minimise"] = lambda: heard.append("min")
    _minimise(ws, drv)
    assert ws.screen == "launcher" and not ws.pause.open
    assert [p.title() for p in ws.procs.list] == ["Star Catcher"]
    p = ws.procs.list[0]
    assert p.state == "minimised" and p.player.pace.paused and heard == ["min"]
    assert p.player.ns["_update"] is n and p.player is pl
    ups = p.ups
    for _ in range(10):
        drv.frame(_DT)
    assert p.ups == ups                      # a minimised game is paused


def test_a_handhelds_editor_play_never_leaves_its_editor(tmp_path):
    """A game the Editor's PLAY runs on a handheld is the Editor's (#354):
    its pause card offers no Minimise, the home's screen refuses to take
    it into the running set, and its Quit lands back on the Editor."""
    ws, drv = _hand(tmp_path)
    ws.open_in_editor(next(c for c in ws.carts.all if c["title"] == "Star Catcher"))
    for _ in range(3):
        drv.frame(_DT)
    ws.text.leave_menu()                     # PLAY
    for _ in range(3):
        drv.frame(_DT)
    assert ws.screen == "desktop" and not ws.procs._detachable()
    assert ws.screens.go(0) is False and ws.procs.list == []
    ws.system_key()
    assert ws.pause.open and ws.pause.MINIMISE not in ws.pause.rows
    ws.pause.choose(ws.pause.rows.index("Quit"))
    for _ in range(3):
        drv.frame(_DT)
    assert ws.screen == "menu" and ws.procs.list == []


def test_a_launch_beside_a_minimised_game_and_switching_back(tmp_path):
    ws, drv = _hand(tmp_path)
    open_cart(ws, "Star Catcher")
    drv.frame(_DT)
    _minimise(ws, drv)
    open_cart(ws, "Brick Siege")
    for _ in range(3):
        drv.frame(_DT)
    assert ws.cart["title"] == "Brick Siege" and ws.screen == "desktop"
    assert [p.title() for p in ws.procs.list] == ["Star Catcher"]
    ws.open_tasks()
    drv.frame(_DT)
    assert ws.screen == "tasks" and ws.run.player.pace.paused   # it holds the front game
    rows = _rows(ws)
    assert [(r[1], r[3]) for r in rows] == [("Brick Siege", "paused"),
                                            ("Star Catcher", "minimised")]
    assert tasks_ui.verbs(rows[1]) == ["Switch to", "Close"]
    ws.tasks_layer._do("Switch to", rows[1])
    drv.frame(_DT)
    assert ws.screen == "desktop" and ws.cart["title"] == "Star Catcher"
    assert not ws.run.player.pace.paused and not ws.run.player.detached
    assert [p.title() for p in ws.procs.list] == ["Brick Siege"]
    assert ws.procs.list[0].state == "minimised" and ws.procs.list[0].player.pace.paused
    n0 = ws.run.player.ns.get("score", 0)
    for _ in range(5):
        drv.frame(_DT)
    assert ws.screen == "desktop"
    # launching the minimised one again is a switch, not a second run
    ws.system_key()
    ws.pause.choose(ws.pause.rows.index("Quit"))
    drv.frame(_DT)
    open_cart(ws, "Brick Siege")
    drv.frame(_DT)
    assert ws.cart["title"] == "Brick Siege" and ws.procs.list == []
    assert n0 is not None


def test_the_task_manager_goes_back_to_the_game_it_held_and_home_keeps_it(tmp_path):
    ws, drv = _hand(tmp_path)
    open_cart(ws, "Star Catcher")
    drv.frame(_DT)
    ws.open_tasks()
    drv.frame(_DT)
    assert ws.run.player.pace.paused
    ws.input_policy.back()
    drv.frame(_DT)
    assert ws.screen == "desktop" and not ws.run.player.pace.paused
    ws.open_tasks()
    drv.frame(_DT)
    rows = _rows(ws)
    ws.tasks_layer._do("Home", rows[0])
    drv.frame(_DT)
    assert ws.screen == "launcher"
    assert [p.title() for p in ws.procs.list] == ["Star Catcher"]
    assert ws.procs.list[0].state == "minimised"


def test_closing_the_front_run_keeps_the_task_manager(tmp_path):
    ws, drv = _hand(tmp_path)
    open_cart(ws, "Star Catcher")
    drv.frame(_DT)
    ws.open_tasks()
    drv.frame(_DT)
    ws.tasks_layer._do("Close", _rows(ws)[0])
    drv.frame(_DT)
    assert ws.screen == "tasks" and _rows(ws) == []
    assert not ws.wm.stack.has("desktop")
    ws.input_policy.back()
    assert ws.screen == "launcher"


def test_a_minimised_app_keeps_updating_on_a_handheld(tmp_path):
    src = "n = 0\ndef _update(dt=None):\n    global n\n    n += 1\ndef _draw():\n    cls(1)\n"
    ws = build_ws_with_cart(tmp_path, src, title="Ticker", type="app")
    drv = make_drv(ws)
    drv.frame(_DT)
    assert ws.procs._detachable()
    assert ws.procs.detach()
    ws.home.go_home()
    p = ws.procs.list[0]
    assert p.app and p.state == "minimised" and not p.player.pace.paused
    n = p.player.ns["n"]
    for _ in range(10):
        drv.frame(_DT)
    assert p.player.ns["n"] == n + 10


def _menu_rows(ws):
    return [r[4] for r in ws.sysmenu.items if r[0] == "item"]


def _menu_pick(ws, drv, word):
    m = ws.sysmenu
    m.sel = next(i for i, r in enumerate(m.items) if r[0] == "item" and r[4] == word)
    m.activate()
    drv.frame(_DT)


def test_an_apps_minimise_on_a_handheld_keeps_its_run_and_home_ends_it(tmp_path):
    """The console key over an app opens the system menu, not the pause card,
    so the app's Minimise is that menu's: Calc joins the running set with its
    tape and its grants, comes back as it was, and Home ends its run
    (owner, 2026-12-09)."""
    from ws_helpers import open_calc
    ws, drv = _hand(tmp_path)
    open_calc(ws)
    drv.frame(_DT)
    for k in "7+5=":
        ws.run.player.tree.act("key", k)
    drv.frame(_DT)
    pl, pid = ws.run.player, ws.run.player.pid
    grants = ws.procs.granted(pid)
    assert grants
    ws.system_key()
    drv.frame(_DT)
    assert ws.sysmenu.open and not ws.pause.open
    assert _menu_rows(ws)[:2] == ["Home", "Minimise"]
    _menu_pick(ws, drv, "Minimise")
    assert ws.screen == "launcher" and not ws.sysmenu.open
    assert [(p.title(), p.state) for p in ws.procs.list] == [("Calc", "minimised")]
    assert ws.procs.list[0].player is pl and ws.procs.granted(pid) == grants
    open_calc(ws)
    drv.frame(_DT)
    assert ws.run.player is pl and ws.procs.list == [] and ws.screen == "desktop"
    assert [r.line for r in pl.ns["s"].tape] == ["7 + 5 = 12"]
    ws.system_key()
    drv.frame(_DT)
    _menu_pick(ws, drv, "Home")
    assert ws.screen == "launcher" and ws.procs.list == []
    assert ws.procs.granted(pid) == ()
    open_calc(ws)
    drv.frame(_DT)
    assert [r.line for r in ws.run.player.ns["s"].tape] == []


TIMED = """
import moybyte
def _init():
    moybyte.every(60000, lambda: None)
def _update(dt=None):
    pass
def _draw():
    cls(1)
"""


@pytest.mark.parametrize("kind", ["app", "game"])
def test_a_minimised_run_keeps_its_timers_and_an_ended_one_drops_them(tmp_path, kind):
    """An app minimised on a handheld keeps its process as a minimised game
    does: its kernel timers stay its rows until the run ends."""
    import moy_evq
    ws = build_ws_with_cart(tmp_path, TIMED, title="Timed", type=kind)
    drv = make_drv(ws)
    drv.frame(_DT)
    pid = ws.run.player.pid
    assert moy_evq.timers(pid) == 1
    assert ws.procs.minimise()
    drv.frame(_DT)
    assert [(p.title(), p.state) for p in ws.procs.list] == [("Timed", "minimised")]
    assert moy_evq.timers(pid) == 1
    ws.procs.close(ws.procs.list[0])
    drv.frame(_DT)
    assert not moy_evq.has(pid) or moy_evq.timers(pid) == 0


def test_an_app_that_goes_home_unminimised_drops_its_timers(tmp_path):
    import moy_evq
    ws = build_ws_with_cart(tmp_path, TIMED, title="Timed", type="app")
    drv = make_drv(ws)
    drv.frame(_DT)
    pid = ws.run.player.pid
    assert moy_evq.timers(pid) == 1
    ws.home.home_key()
    drv.frame(_DT)
    assert ws.screen == "launcher" and ws.procs.list == []
    assert not moy_evq.has(pid) or moy_evq.timers(pid) == 0


# -- the console's key held ------------------------------------------------------


def _start_frames(ws, monkeypatch, held_ms):
    from runtime import console_input
    now = [50000]
    monkeypatch.setattr(console_input, "_ticks_ms", lambda: now[0])
    was = ws.input
    i = InputTable()
    ws.input = i
    try:
        i.source("kbd").set_button("start", True)
        i.begin_frame()
        ws.router.handle_input()
        t = 0
        while t < held_ms:
            now[0] += 100
            t += 100
            i.begin_frame()
            ws.router.handle_input()
        i.source("kbd").set_button("start", False)
        i.begin_frame()
        ws.router.handle_input()
    finally:
        ws.input = was


def test_a_chord_under_the_console_key_never_ends_in_the_task_manager(tmp_path, monkeypatch):
    """The hold fires only if no other key came during it (owner,
    2026-12-07): Mic+Q, Start+L, Super+Left never end in the task manager."""
    from runtime import console_input
    ws, drv = _hand(tmp_path)
    now = [50000]
    monkeypatch.setattr(console_input, "_ticks_ms", lambda: now[0])
    was = ws.input
    i = ws.input = InputTable()
    kbd = i.source("kbd")
    try:
        for key in (ord("x"), ord("q")):        # a key that steps nothing, and a tab key
            kbd.set_button("start", True)
            i.begin_frame()
            ws.router.handle_input()
            kbd.key(key)
            i.begin_frame()
            ws.router.handle_input()
            for _ in range(8):
                now[0] += 100
                i.begin_frame()
                ws.router.handle_input()
            kbd.set_button("start", False)
            i.begin_frame()
            ws.router.handle_input()
            assert ws.screen != "tasks" and not ws.sysmenu.open, chr(key)
    finally:
        ws.input = was


def test_ctrl_shift_esc_opens_the_task_manager(tmp_path):
    from runtime import moy_input as mi
    ws, drv = _hand(tmp_path)
    drv.key_down(0x1B, mi.CTRL | mi.SHIFT)
    drv.frame(_DT)
    drv.key_up(0x1B)
    drv.frame(_DT)
    assert ws.screen == "tasks"


def test_holding_the_console_key_opens_the_task_manager(tmp_path, monkeypatch):
    ws, drv = _hand(tmp_path)
    open_cart(ws, "Star Catcher")
    drv.frame(_DT)
    _start_frames(ws, monkeypatch, 300)
    assert ws.pause.open and ws.screen == "desktop"     # a tap: the pause card
    ws.pause.close()
    _start_frames(ws, monkeypatch, 600)
    assert ws.screen == "tasks" and not ws.pause.open and not ws.sysmenu.open


def test_the_tdecks_mic_is_the_console_key_in_a_text_field(tmp_path, monkeypatch):
    """Held, the task manager; a tap, the system menu: Mic never cancels a
    field (owner, 2026-12-07)."""
    from runtime import ui_draw
    ws, drv = _hand(tmp_path)
    monkeypatch.setattr(ui_draw, "input_kind", lambda *a: "tdeck")
    _start_frames(ws, monkeypatch, 600)
    assert ws.screen == "tasks"
    ws.input_policy.back()
    _start_frames(ws, monkeypatch, 0)
    assert ws.sysmenu.open


def test_a_compile_beside_the_running_set_keeps_the_exec_arena(tmp_path, monkeypatch):
    """A board's native carts share one exec arena (Player._compile_python):
    a new cart's compile frees it only while no other world runs, or the
    minimised game's machine code is gone under it (a T-Deck panic,
    2026-11-03)."""
    import sys
    import types
    from runtime import player as player_mod
    freed = []
    gfx = sys.modules.get("moy_gfx")
    if gfx is None:
        gfx = types.ModuleType("moy_gfx")
        monkeypatch.setitem(sys.modules, "moy_gfx", gfx)
    monkeypatch.setattr(gfx, "native_code_free_all", lambda: freed.append(1), raising=False)
    monkeypatch.setattr(player_mod, "NATIVE_CARTS", True)
    monkeypatch.setattr(player_mod, "_micropython", types.SimpleNamespace(native=lambda f: f))
    monkeypatch.setattr(player_mod, "_CODE_CACHE", {})
    monkeypatch.setattr(player_mod, "_CODE_RUNS", set())
    ws, drv = _hand(tmp_path)
    open_cart(ws, "Star Catcher")
    drv.frame(_DT)
    assert freed == [1]
    _minimise(ws, drv)
    open_cart(ws, "Coin Quest")
    drv.frame(_DT)
    assert freed == [1], "the minimised game's code stays in the arena"
    ws.procs.close(ws.procs.list[0])
    assert freed == [1], "the game in front runs its code from the arena yet"
    drv.frame(_DT)
    ws.system_key()
    ws.pause.choose(ws.pause.rows.index("Quit"))
    assert freed == [1, 1], "the last run's end gives the arena back"
    open_cart(ws, "Brick Siege")
    assert freed == [1, 1, 1], "and a compile with no other world running frees it"


def test_a_chord_on_the_console_key_spends_it(tmp_path, monkeypatch):
    from runtime import console_input
    ws, drv = _hand(tmp_path)
    now = [70000]
    monkeypatch.setattr(console_input, "_ticks_ms", lambda: now[0])
    was = ws.input
    i = InputTable()
    ws.input = i
    try:
        i.source("kbd").set_button("start", True)
        i.begin_frame()
        ws.router.handle_input()
        i.source("kbd").set_button("up", True)      # another key while it is held
        now[0] += 100
        i.begin_frame()
        ws.router.handle_input()
        now[0] += 900
        i.begin_frame()
        ws.router.handle_input()
        i.source("kbd").set_button("start", False)
        i.source("kbd").set_button("up", False)
        i.begin_frame()
        ws.router.handle_input()
    finally:
        ws.input = was
    assert ws.screen == "launcher" and not ws.sysmenu.open


# -- a desk board in console mode ---------------------------------------------------
#
# A game played full screen from the launcher of a board that has a desk
# (a P4): no desk shows, so the task manager goes on top of the game and
# back to it, as on a handheld. The game is test_touch_pad's Shoulders, in
# the kernel's front beside the touch pad, driven by its model of the loop.

@pytest.mark.parametrize("tier", ["native", "compiled", "module"])
@pytest.mark.parametrize("by", ["pill", "key"])
@pytest.mark.parametrize("leave", ["close", "switch"])
def test_the_task_manager_over_a_console_mode_game_goes_back_to_it(tmp_path, monkeypatch, tier,
                                                                   by, leave):
    """Start held on its pill, or the console's key held, opens the task
    manager over a Lua game, a compiled one and a compiled cart's native
    module: the game is held under it, and closing it, or Switch to on the
    game's row, shows the game again, running, with the kernel's front
    taking it back."""
    import test_touch_pad as tp_tests
    from runtime import console_input
    ws, inp, _gc, _buf, mp = tp_tests._shoulders(tmp_path, tier)
    pl = ws.run.player
    loop = tp_tests._Loop(ws, inp, mp)
    monkeypatch.setattr(console_input, "_ticks_ms", lambda: loop.now)
    hold = console_input.START_HOLD_MS // 33 + 3
    try:
        loop.run(2)
        assert mp.front_live() and ws.wm.mode == "console" and not ws.wm.desk_open()
        if by == "pill":
            at = tp_tests._centre(tp_tests._pills(ws.tpad)["start"])
            loop.frame(at, edge=True)
            loop.run(hold, at)
        else:
            key = inp.source("kbd")
            key.set_button("start", True)
            loop.run(hold)
            key.set_button("start", False)
        assert ws.wm.top_is(ws.TASKS) and pl.pace.paused and not mp.front_live()
        loop.run(3)
        assert not inp.held("start")
        if leave == "close":
            ws.close_tasks()
        else:
            ws.tasks_layer._do("Switch to", _rows(ws)[0])
        loop.run(8)
        assert ws.wm.top_kind() == "desktop" and not ws.wm.stack.has(ws.TASKS)
        assert pl.cart_error is None and not pl.pace.paused
        assert pl.front and mp.front_live(), "the front has the game again"
        assert not inp.held("start") and not ws.tpad.holding()
        assert [p.title() for p in ws.procs.list] == [], "the game never left for the running set"
    finally:
        loop.done()


def test_the_task_manager_from_a_desk_boards_home_closes_to_home(tmp_path):
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    drv = make_drv(ws)
    ws.wm.enter_console()
    drv.frame(_DT)
    assert ws.screen == "launcher" and not ws.wm.desk_open()
    ws.open_tasks()
    drv.frame(_DT)
    assert ws.wm.top_is(ws.TASKS)
    ws.close_tasks()
    drv.frame(_DT)
    assert ws.screen == "launcher" and not ws.wm.stack.has(ws.TASKS)
    assert ws.procs.list == []


def test_closing_the_game_from_the_task_manager_over_it_goes_where_it_was_launched(tmp_path):
    """Close on the front game's row under the task manager, on a desk
    board in console mode: the game's exit is the window's, back at the
    launcher it was opened from, and the task manager holds nothing."""
    import test_touch_pad as tp_tests
    ws, inp, _gc, _buf, mp = tp_tests._shoulders(tmp_path, "native")
    loop = tp_tests._Loop(ws, inp, mp)
    try:
        loop.run(2)
        ws.open_tasks()
        loop.run(2)
        assert ws.wm.top_is(ws.TASKS) and ws.run.player.pace.paused
        ws.tasks_layer._do("Close", _rows(ws)[0])
        loop.run(2)
        assert ws.screen == "launcher" and not ws.wm.stack.has("desktop")
        assert not ws.tasks_layer.held and ws._tasks_return is None
    finally:
        loop.done()
