"""Several apps at once (runtime/shell/procs.py, docs/os_2026-11/processes.md
§1 and §6): the running set beside the front run, its window states, the
promotion a focus makes, and admission over the running set on each board's
share."""

import pytest

from ws_helpers import build_desktop_ws, make_drv, open_cart, boot_on_fixture


@pytest.fixture(autouse=True)
def _night(monkeypatch):
    boot_on_fixture(monkeypatch)


def _windowed(ws, drv):
    """The front game's window out of full screen, where the desk plays it."""
    drv.frame(1 / 30)
    win = ws.wm.windows["desktop"]
    if win.saved is not None:
        ws.wm.toggle_max(win)
    drv.frame(1 / 30)
    return win


def _two(tmp_path, a="Star Catcher", b="Brick Siege", **kw):
    ws = build_desktop_ws(tmp_path, **kw)
    drv = make_drv(ws)
    ws.home.open_desk()
    drv.frame(1 / 30)
    open_cart(ws, a)
    wa = _windowed(ws, drv)
    open_cart(ws, b)
    wb = _windowed(ws, drv)
    return ws, drv, wa, wb


def test_a_second_game_joins_the_running_set_in_its_own_window(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    assert [p.key for p in ws.procs.list] == ["run:1"]
    p = ws.procs.list[0]
    assert ws.wm.windows["run:1"] is wa and ws.wm.windows["desktop"] is wb
    assert p.title() == "Star Catcher" and ws.cart["title"] == "Brick Siege"
    assert ws.wm.stack.kinds()[-2:] == ["run:1", "desktop"]
    # its own owner tag, canvas and audio session
    assert p.player.owner != ws.run.player.owner
    assert p.run.canvas is not ws.run.canvas
    assert p.run.audio is not ws.run.audio
    # a background game reads no input
    assert p.player.detached and p.player.ns["btn"]("left") is False
    assert ws.wm._win_title(wa) == "Star Catcher"


def test_a_shown_game_is_throttled_and_presents_its_last_frame(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    p = ws.procs.list[0]
    assert ws.wm.game_shown(p.key)
    draws, ups = p.draws, p.ups
    for _ in range(40):
        drv.frame(1 / 60)
    assert p.state == "throttled"
    assert p.ups - ups == 40                  # every frame's update
    assert p.draws - draws == 40 // ws.procs.n  # every Nth draw
    assert ws.procs.n == 2


def test_a_hidden_game_is_held_and_hears_it(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    p = ws.procs.list[0]
    pl = p.player
    heard = []
    pl.ns["_minimise"] = lambda: heard.append("min")
    pl.ns["_restore"] = lambda: heard.append("res")
    ws.wm.minimize(wa, True)
    ups, draws = p.ups, p.draws
    for _ in range(20):
        drv.frame(1 / 20)
    assert p.state == "minimised" and heard == ["min"]
    assert p.draws == draws and p.ups == ups      # paused: no update, no draw
    assert pl.pace.paused                            # its clock held
    ws.wm.minimize(wa, False)
    drv.frame(1 / 30)
    assert heard == ["min", "res"] and p.state == "throttled"
    assert not pl.pace.paused and p.ups > ups


def _app_proc(ws, drv, p):
    """Make Proc `p` an app cart's run: its manifest says `"type": "app"`."""
    p.run.project.cart = dict(p.run.project.cart, type="app")
    p.named()
    assert p.app


def test_a_hidden_app_updates_every_frame_and_never_draws(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    p = ws.procs.list[0]
    _app_proc(ws, drv, p)
    ws.wm.minimize(wa, True)
    drv.frame(1 / 30)
    ups, draws = p.ups, p.draws
    for _ in range(20):
        drv.frame(1 / 60)
    assert p.state == "minimised" and not p.player.pace.paused
    assert p.ups - ups == 20 and p.draws == draws


def test_the_front_minimised_holds_a_game_and_steps_an_app(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    pl = ws.run.player
    n = [0]
    pl.update = lambda dt: n.__setitem__(0, n[0] + 1)
    ws.wm.minimize(wb, True)
    for _ in range(10):
        drv.frame(1 / 30)
    assert ws.procs.front_minimised() and pl.pace.paused and n[0] == 0
    ws.wm.minimize(wb, False)
    drv.frame(1 / 30)
    assert not pl.pace.paused and n[0] >= 1
    ws.cart["type"] = "app"
    ws.wm.minimize(wb, True)
    drv.frame(1 / 30)
    n[0] = 0
    for _ in range(10):
        drv.frame(1 / 30)
    assert not pl.pace.paused and n[0] == 10


def test_focusing_a_background_game_promotes_it(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    rect_a, rect_b = (wa.x, wa.y), (wb.x, wb.y)
    ws.wm.move_focus("run:1")
    assert ws.cart["title"] == "Star Catcher" and ws.wm.focus_key == "desktop"
    assert ws.wm.windows["desktop"] is wa and ws.wm.windows["run:1"] is wb
    assert (wa.x, wa.y) == rect_a and (wb.x, wb.y) == rect_b
    p = ws.procs.list[0]
    assert p.title() == "Brick Siege" and p.player.detached
    assert not ws.run.player.detached and ws.run.player.ns["btn"] is not None
    assert ws.run.player.ns["btn"].__name__ == "btn"
    drv.frame(1 / 30)
    assert ws.procs.list == [p]


def test_the_logs_current_process_is_the_promoted_runs(tmp_path):
    """A focus's promotion makes the promoted run the log's current process,
    and closing the run it displaced leaves that one current, alive."""
    import moy_log
    ws, drv, wa, wb = _two(tmp_path)
    star = ws.procs.list[0].player
    ws.wm.move_focus("run:1")
    drv.frame(1 / 30)
    assert ws.run.player is star and moy_log.current() == star.pid
    ws.wm.close_window_kind("run:1")
    drv.frame(1 / 30)
    assert ws.procs.list == [] and moy_log.current() == star.pid


def test_closing_a_background_game_releases_its_run(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    p = ws.procs.list[0]
    pl = p.player
    ws.wm.close_window_kind("run:1")
    drv.frame(1 / 30)
    assert ws.procs.list == [] and "run:1" not in ws.wm.windows
    assert pl.ns is None and not pl.detached
    assert ws.procs.spare is p.run          # kept for the next one
    assert ws.cart["title"] == "Brick Siege"
    assert "run:1" not in ws.wm.stack.kinds()


def test_quit_in_a_background_game_closes_it_alone(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    p = ws.procs.list[0]
    p.player.ns["_update"] = None
    p.player.update = lambda dt: p.player.ns["quit"]()
    drv.frame(1 / 30)
    assert ws.procs.list == [] and ws.cart["title"] == "Brick Siege"
    assert "desktop" in ws.wm.windows


def test_a_crash_in_a_background_game_closes_it_with_a_notice(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    p = ws.procs.list[0]

    def boom(dt):
        raise ValueError("boom")
    p.player.update = boom
    drv.frame(1 / 30)
    assert ws.procs.list == [] and ws.cart_error is None
    assert ws.notices.notice_active()


def test_launching_a_running_game_brings_it_forward(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    open_cart(ws, "Star Catcher")
    assert ws.cart["title"] == "Star Catcher" and len(ws.procs.list) == 1
    assert ws.procs.list[0].title() == "Brick Siege"


def test_the_fifth_run_is_refused_naming_the_oldest(tmp_path):
    ws, drv, wa, wb = _two(tmp_path)
    for t in ("Coin Quest", "Letter Blitz"):
        open_cart(ws, t)
        _windowed(ws, drv)
    assert len(ws.procs.list) == 3
    open_cart(ws, "Pin Light")
    assert ws.cart["title"] == "Letter Blitz" and len(ws.procs.list) == 3
    assert ws.confirm.open and ws.confirm.title == "Close Star Catcher?"
    assert ws.confirm.verb == "close"
    # Close closes it and opens the one refused
    act = ws.confirm._act
    ws.confirm.cancel()
    act()
    assert ws.cart["title"] == "Pin Light"
    assert sorted(p.title() for p in ws.procs.list) == [
        "Brick Siege", "Coin Quest", "Letter Blitz"]


def test_a_session_a_test_left_open_gives_its_row_back_after_it(tmp_path):
    """A Junior page's audition dropped with its console holds the
    music_editor row, which the running set cannot take: the per-test audio
    reset (conftest's `_audio_back`) closes it, so the next test's running
    set has every row."""
    from runtime import audio, audio_session
    from conftest import _audio_reset, _audio_sessions
    if audio_session.native() is None:
        pytest.skip("no moy_audio on this host")
    before = _audio_sessions()
    left = audio_session.AudioSession(audio.AudioBank.default(), "music_editor",
                                      focus=False)
    ws, drv, wa, wb = _two(tmp_path)
    assert ws.procs._rows() == audio_session.SESSIONS - 1
    _audio_reset(before)
    assert left.h == 0 and ws.procs._rows() == audio_session.SESSIONS


LUA_GAME = """
N = 0
function _update()
  N = N + 1
  if CRASH_AT and N >= CRASH_AT then error("boom at " .. N) end
end
function _draw() cls(%d) end
"""


def _lua_game(carts, title, colour, crash_at=None):
    import json
    d = carts / (title.lower().replace(" ", "_") + ".moy")
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps(
        {"title": title, "canvas": "160x120", "runtime": "lua", "main": "main.lua",
         "moybyte": {"type": "game", "permissions": ["graphics"]}}))
    src = LUA_GAME % colour
    if crash_at is not None:
        src = "CRASH_AT = %d\n" % crash_at + src
    (d / "main.lua").write_text(src)
    (d / "config.json").write_text("{}")


def _lua_desk(tmp_path, *games):
    carts = tmp_path / "carts"
    for g in games:
        _lua_game(carts, *g)
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    drv.frame(1 / 30)
    return ws, drv


def _n(pl):
    return pl.lua.get_global("N")


def test_a_lua_game_minimised_beside_a_python_game_keeps_its_state(tmp_path):
    """A Lua game joins the running set like a Python one: held while its
    window is hidden, its run (its own Lua state) as it was, and it goes
    on from there when it comes back."""
    ws, drv = _lua_desk(tmp_path, ("Lua Count", 8))
    open_cart(ws, "Lua Count")
    wl = _windowed(ws, drv)
    for _ in range(5):
        drv.frame(1 / 30)
    open_cart(ws, "Star Catcher")
    _windowed(ws, drv)
    assert [p.title() for p in ws.procs.list] == ["Lua Count"]
    p = ws.procs.list[0]
    assert p.player.lua is not None and p.player.detached
    ws.wm.minimize(wl, True)
    drv.frame(1 / 30)
    held = _n(p.player)
    for _ in range(20):
        drv.frame(1 / 30)
    assert p.state == "minimised" and p.player.pace.paused
    assert _n(p.player) == held, "a held Lua game ran"
    assert ws.run.player.lua is None and ws.cart["title"] == "Star Catcher"
    ws.wm.minimize(wl, False)
    for _ in range(4):
        drv.frame(1 / 30)
    assert p.state == "throttled" and not p.player.pace.paused
    assert _n(p.player) > held
    # brought to the front, it is the one that plays and reads the keys
    ws.wm.move_focus("run:1")
    assert ws.cart["title"] == "Lua Count" and not ws.run.player.detached
    n = _n(ws.run.player)
    drv.frame(1 / 30)
    assert _n(ws.run.player) > n


def test_two_lua_games_are_two_task_manager_rows_with_their_own_heaps(tmp_path):
    ws, drv = _lua_desk(tmp_path, ("Lua One", 3), ("Lua Two", 9))
    open_cart(ws, "Lua One")
    _windowed(ws, drv)
    open_cart(ws, "Lua Two")
    _windowed(ws, drv)
    for _ in range(6):
        drv.frame(1 / 30)
    one = ws.procs.list[0].player
    one.lua.exec("BIG = {} for i = 1, 4000 do BIG[i] = i end")
    rows = {r[1]: r for r in ws.procs.rows() if r[2] != "service"}
    assert set(rows) == {"Lua One", "Lua Two"}
    a, b = rows["Lua One"], rows["Lua Two"]
    assert a[6] != b[6] and a[6] is not None, "two runs, two pids"
    assert a[5] and b[5] and a[5] > b[5] + 16000, (a[5], b[5])
    assert a[5] == one.lua.heap()
    # each is a row of the kernel's process table: its pid, the Lua tier, a
    # game, running, its engine bound
    from runtime import moy_play
    rows = [moy_play.proc_row(p.player._run_handle) for p in ws.procs.list] + [
        moy_play.proc_row(ws.run.player._run_handle)]
    assert [r[:4] for r in rows] == [(p, 2, 2, 1) for p in (a[6], b[6])], rows
    assert all(r[4] for r in rows)


def test_a_crash_in_one_lua_game_names_its_pid_and_leaves_the_other_running(tmp_path):
    from runtime.system import os_log
    ws, drv = _lua_desk(tmp_path, ("Lua Steady", 3), ("Lua Boom", 9, 6))
    open_cart(ws, "Lua Boom")
    _windowed(ws, drv)
    boom = ws.run.player
    pid = boom.pid
    open_cart(ws, "Lua Steady")
    _windowed(ws, drv)
    steady = ws.run.player
    assert [p.title() for p in ws.procs.list] == ["Lua Boom"]
    for _ in range(30):
        drv.frame(1 / 30)
    assert ws.procs.list == [], "the crashed game kept its row"
    rec = os_log.crash_of(pid)
    assert rec is not None and "boom at" in rec[1], rec
    from runtime import moy_play
    assert moy_play.proc_row(boom._run_handle) is None, "the crashed run kept its process row"
    assert moy_play.proc_row(steady._run_handle)[:4] == (steady.pid, 2, 2, 1)
    assert steady.cart_error is None and ws.run.player is steady
    n = _n(steady)
    drv.frame(1 / 30)
    assert _n(steady) > n
    assert os_log.crash_of(steady.pid) is None


def _wasm_game(carts, title):
    """A compiled game counting its updates into pmem cell 1 (test_wasm_cart's
    COUNTER), built where the store finds it."""
    import json
    import os
    from tools import wat
    from test_wasm_cart import COUNTER
    d = carts / (title.lower().replace(" ", "_") + ".moy")
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps(
        {"format": "moy-1", "title": title, "runtime": "wasm", "main": "main.wasm",
         "memory": 1, "moybyte": {"type": "game"}}))
    (d / "main.wasm").write_bytes(wat.assemble(COUNTER))
    assert os.path.isfile(str(d / "main.wasm"))


def _ticks(pl):
    return pl.lua.pmem_cells()[1]


def test_two_compiled_games_run_side_by_side_each_in_its_session(tmp_path):
    """A compiled game joins the running set as a Lua one does: two at once,
    each its own engine session and process row, the held one's world as it
    was until it is given back."""
    from test_wasm_cart import _binding_or_skip
    from runtime import moy_play
    _binding_or_skip()
    carts = tmp_path / "carts"
    _wasm_game(carts, "Count One")
    _wasm_game(carts, "Count Two")
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    drv.frame(1 / 30)
    open_cart(ws, "Count One")
    w1 = _windowed(ws, drv)
    for _ in range(5):
        drv.frame(1 / 30)
    open_cart(ws, "Count Two")
    _windowed(ws, drv)
    assert [p.title() for p in ws.procs.list] == ["Count One"]
    one, two = ws.procs.list[0].player, ws.run.player
    assert ws.cart["title"] == "Count Two" and two.cart_error is None, two.cart_error
    rows = [moy_play.proc_row(pl._run_handle) for pl in (one, two)]
    assert [r[1:4] for r in rows] == [(3, 2, 1)] * 2 and rows[0][0] != rows[1][0], rows
    ws.wm.minimize(w1, True)
    drv.frame(1 / 30)
    held = _ticks(one)
    n2 = _ticks(two)
    for _ in range(10):
        drv.frame(1 / 30)
    assert _ticks(one) == held, "a held compiled game ran"
    assert _ticks(two) > n2
    ws.wm.minimize(w1, False)
    for _ in range(4):
        drv.frame(1 / 30)
    assert _ticks(one) > held


# -- admission on each board's share (player_fit.admit) ------------------------

MIB = 1 << 20


@pytest.mark.parametrize("board", ["tdeck", "guition_s3"])
def test_two_big_games_do_not_fit_an_s3(board):
    from runtime import player_fit as fit
    share = fit.board_share(board)
    assert share == 4 * MIB
    doom = 3 * MIB + 512 * 1024              # Doom's load footprint, about
    big = doom + fit.PY_WORLD
    assert fit.shares_runtime({"runtime": "wasm"})
    assert fit.admit((big, True), [], share, 4) is None
    assert fit.admit((big, True), [("desktop", big, True)], share, 4) == ["desktop"]
    # a big compiled game beside a Python one: the share names it
    py = fit.app_need({"title": "Star Catcher"})
    assert fit.admit((big, True), [("run:1", py, True)], share, 4) == ["run:1"]
    # two small compiled games fit: the share decides, not the tier
    small = 1 * MIB + fit.PY_WORLD
    assert fit.admit((small, True), [("desktop", small, True)], share, 4) is None
    # two Python games fit
    assert fit.admit((py, True), [("desktop", py, True)], share, 4) is None


def test_the_p4s_share_holds_a_big_compiled_game_beside_python_ones():
    from runtime import player_fit as fit
    share = fit.board_share("p4")
    big = 3 * MIB + 512 * 1024 + fit.PY_WORLD
    py = fit.app_need({"title": "Star Catcher"})
    run = [("run:1", py, True), ("desktop", py, True)]
    assert fit.admit((big, True), run, share, 4) is None
    assert fit.admit((py, True), run, share, 4) is None
    # two big compiled games are more than the share
    assert fit.admit((big, True), [("desktop", big, True)], share, 4) == ["desktop"]
    # a runtime that holds one run runs alone (the browser's compiled tier)
    assert fit.admit((big, False), run[:1], share, 4) == ["run:1"]
    assert fit.board_share("guition_p4") == share
    assert fit.board_share("xiao_zero") is None   # a board with no share


def test_the_share_closes_the_fewest_largest_first():
    from runtime import player_fit as fit
    run = [("run:1", 1 * MIB, True), ("run:2", 2 * MIB, True), ("desktop", 512 * 1024, True)]
    assert fit.admit((2 * MIB, True), run, 4 * MIB, 4) == ["run:2"]


@pytest.mark.parametrize("board", ["tdeck", "guition_s3"])
def test_a_services_psram_counts_in_an_s3s_share(board):
    """THE SHARES: what a service holds beside the VM's heap counts with the
    running set, so a WASI service leaves Doom no floor and is named among
    what to close, and a Lua service leaves room."""
    from runtime import player_fit as fit
    share = fit.board_share(board)
    big = 3 * MIB + 512 * 1024 + fit.PY_WORLD
    wasi = ("svc:7", 480 * 1024)
    lua = ("svc:8", 40 * 1024)
    assert fit.admit((big, True), [], share, 4, [wasi]) == ["svc:7"]
    assert fit.admit((big, True), [], share, 4, [lua]) is None
    py = fit.app_need({"title": "Star Catcher"})
    assert fit.admit((py, True), [], share, 4, [wasi, lua]) is None
    # a service counts in the share alone: no audio row, no tier
    assert fit.admit((py, False), [], share, 1, [wasi, lua]) is None


def test_a_launch_names_a_service_that_holds_its_floor_and_close_stops_it(tmp_path, monkeypatch):
    """The share counts the services' PSRAM (`Procs.holding`): a game that
    does not fit beside a service is refused naming it, Close stops the
    service and opens the game, and a service's start is counted beside the
    game that plays (`Procs.room`)."""
    from runtime import player_fit as fit, scheduler as S
    monkeypatch.setattr(fit, "board_share", lambda board=None: 4 * MIB)
    ws, drv, wa, wb = _two(tmp_path)
    sch = S.SCHED
    S.attach(ws)
    pid = sch.start({"id": "t.hog", "title": "Hog", "type": "service",
                     "src": "import moybyte\ndef moy_start():\n"
                            "    moybyte.every(1000, lambda: None)\n"})
    try:
        assert pid is not None
        sch.procs[pid].held = 4 * MIB - ws.procs.need() + 1
        assert ws.procs.room(sch.procs[pid].held).startswith("no room")
        assert ws.procs.room(0) is None
        open_cart(ws, "Coin Quest")
        assert ws.confirm.open and ws.confirm.title == "Close Hog?"
        act = ws.confirm._act
        ws.confirm.cancel()
        act()
        assert sch.procs[pid].state == S.EXITED and ws.cart["title"] == "Coin Quest"
    finally:
        sch.reset()


def test_the_audio_rows_refuse_a_fifth_source():
    from runtime import player_fit as fit
    run = [("run:%d" % i, MIB // 2, True) for i in range(3)]
    assert fit.admit((MIB // 2, True), run, None, 4) is None
    assert fit.admit((MIB // 2, True), run, None, 3) == ["run:0"]


def test_the_divisor_follows_the_loops_period(tmp_path):
    """The throttled games draw every Nth frame, N rising to THROTTLE_MAX
    while the loop misses the front's period and falling back to
    THROTTLE_MIN once it runs ahead of it: the period is the loop's `dt`."""
    from runtime import procs
    ws, drv, wa, wb = _two(tmp_path)
    for _ in range(40):
        drv.frame(1 / 10)
    assert ws.procs.n == procs.THROTTLE_MAX
    for _ in range(120):
        drv.frame(1 / 60)
    assert ws.procs.n == procs.THROTTLE_MIN


def _calc_tape(ws, drv, keys="7+5="):
    from ws_helpers import open_calc
    open_calc(ws)
    drv.frame(1 / 30)
    for k in keys:
        ws.run.player.tree.act("key", k)
    drv.frame(1 / 30)
    return [r.line for r in ws.run.player.ns["s"].tape]


def test_an_app_opened_again_comes_forward_as_it_was(tmp_path):
    """A shipped app's window opened again came forward with its state
    (`wm.bring_forward`); an app cart's run does the same, its process kept,
    where a game's own cart runs again."""
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    drv.frame(1 / 30)
    assert _calc_tape(ws, drv) == ["7 + 5 = 12"]
    ns = ws.run.player.ns
    from ws_helpers import open_calc
    open_calc(ws)
    drv.frame(1 / 30)
    assert ws.run.player.ns is ns
    assert [r.line for r in ns["s"].tape] == ["7 + 5 = 12"]


def test_two_app_carts_run_side_by_side_on_the_desk(tmp_path):
    """Apps are carts, so the running set holds them as it holds games:
    Notes opened beside Calc leaves Calc in its own window, its state kept,
    and focusing it brings it back to the front."""
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    drv.frame(1 / 30)
    _calc_tape(ws, drv)
    notes = next(c for c in ws.carts.all if c["title"] == "Notes")
    ws.app_guard.forgive(ws.spine.app_cart_id(notes))
    ws.open(notes)
    drv.frame(1 / 30)
    assert ws.cart["title"] == "Notes" and ws.run.player.cart_error is None
    assert [p.title() for p in ws.procs.list] == ["Calc"]
    p = ws.procs.list[0]
    assert p.app and p.key in ws.wm.windows
    assert [r.line for r in p.player.ns["s"].tape] == ["7 + 5 = 12"]
    from ws_helpers import open_calc
    open_calc(ws)
    drv.frame(1 / 30)
    assert ws.cart["title"] == "Calc"
    assert [r.line for r in ws.run.player.ns["s"].tape] == ["7 + 5 = 12"]
    assert [q.title() for q in ws.procs.list] == ["Notes"]


def test_an_app_held_aside_lays_out_in_its_own_window(tmp_path):
    """An app cart held aside in its window draws its page at that window's
    content size, never at the front app's: Calc's window is smaller than
    Notes', and Notes beside it was laid out to Calc's (a band of desk at its
    window's foot, on both P4s, 2026-12-09)."""
    ws = build_desktop_ws(tmp_path)
    drv = make_drv(ws)
    ws.home.open_desk()
    drv.frame(1 / 30)
    notes = next(c for c in ws.carts.all if c["title"] == "Notes")
    ws.app_guard.forgive(ws.spine.app_cart_id(notes))
    ws.open(notes)
    drv.frame(1 / 30)
    from ws_helpers import open_calc
    open_calc(ws)
    drv.frame(1 / 30)
    front = ws.wm.windows["desktop"]
    ws.wm.resize_window(front, front.w - 60, front.h - 40)
    for _ in range(4):
        drv.frame(1 / 30)
    assert ws.cart["title"] == "Calc"
    sw, sh = ws.wm.app_surface()

    def own(key):
        _x, _y, cw, ch = ws.wm.windows[key].content_rect()
        return (min(cw, sw), min(ch, sh))
    assert ws.app_window_size() == own("desktop")
    p = ws.procs.list[0]
    assert p.title() == "Notes" and own(p.key) != own("desktop")
    was = ws.procs._install(p)             # as its step and its paint serve it
    try:
        assert ws.app_window_size() == own(p.key)
        assert ws.bar_layer.content_rect("tool")[2:] == own(p.key)
    finally:
        ws.procs._uninstall(p, was)
    assert ws.app_window_size() == own("desktop")


@pytest.mark.parametrize("size", [None, 2])
def test_a_window_of_the_running_set_keeps_its_place_through_a_theme_change(tmp_path, size):
    """The desk makes its windows again for another theme or text size: one of the running set
    stands as it stood, full screen where it was, and is the front's again when that ends."""
    ws, drv, wa, wb = _two(tmp_path, sys_size=(2048, 1200))
    p = ws.procs.list[0]
    ws.wm.toggle_max(wa)
    drv.frame(1 / 30)
    ws.look.set_theme_variant("light" if ws.look.theme_variant != "light" else "dark")
    if size:
        ws.look.set_font_scale(size)
    for _ in range(3):
        drv.frame(1 / 30)
    win = ws.wm.windows[p.key]
    assert win is not wa and win.full() and not ws.wm.windows["desktop"].full()
    assert win.proc is p and win.kind == "desktop" and win.buf is None
    ws.wm.close_window_kind("desktop")
    for _ in range(3):
        drv.frame(1 / 30)
    assert ws.cart["title"] == "Star Catcher"
    assert ws.wm.windows["desktop"].full()
