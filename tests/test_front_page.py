"""The front page (runtime/shell/front_page.py; owner, 2026-12-29): the app
Settings' "Start in" names opens by itself, at full screen over the home, and
never keeps anybody out of the console. The kernel's record is a fake here;
the restart, the reset and the crashes are tests/glass/test_front_page.py's."""

import json

import pytest

import moy_carts
from runtime import console_services, crash_guard, front_page, scheduler as S, settings_rows
from runtime.boot import device_boot
from test_autorun import Kernel

DT = 1 / 60
WALLBOARD = "local.wallboard"
GOOD = "import moybyte\n\ndef _update(dt):\n    pass\n\ndef _draw():\n    cls(3)\n"
BAD = "def _draw():\n    raise ValueError('no page today')\n"


def _app(root, cid, src, front=True, **ven):
    d = root / (cid + ".moy")
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": cid.split(".")[-1].title(), "id": cid,
        "runtime": "python", "main": "main.py",
        "moybyte": dict({"type": "app"}, **dict(ven, **({"start_page": True} if front else {})))}))
    (d / "main.py").write_text(src)


@pytest.fixture(params=["handheld", "desk"])
def board(request, tmp_path, monkeypatch):
    """boot() -> the console after its start; `kernel` the crash record's
    fake, `keys(ws)` runs once the console is wired, before its first frame."""
    from runtime.host_app import ConsoleDriver, build_workstation
    root = tmp_path / "carts"
    root.mkdir()
    _app(root, WALLBOARD, GOOD)
    _app(root, "local.plain", GOOD, front=False)
    k = Kernel()
    monkeypatch.setattr(crash_guard, "_native", k)
    desk = request.param == "desk"

    def fresh():
        S.SCHED.reset()
        for wid in list(S.SCHED._plain):        # the last console's minute holds that console
            S.SCHED.plain_cancel(wid)

    def boot(frames=30, before=None):
        fresh()
        ws = build_workstation(str(root), **({"sys_size": (1024, 600), "windowed": True} if desk else {}))
        drv = ConsoleDriver(ws)
        ws.drv = drv
        if before is not None:
            before(ws)
        drv.frame(DT)
        device_boot.boot_ok(ws, k)
        for _ in range(frames):
            drv.frame(DT)
        ws.prefs.write_now()
        return ws

    def pick(cid):
        ws = boot()
        ws.front_page.pick(cid)
        ws.prefs.write_now()
    boot.kernel, boot.root, boot.pick, boot.desk = k, root, pick, desk
    yield boot
    fresh()


def _up(ws):
    """Whether the front page is what shows, running."""
    return (ws.cart or {}).get("id") == WALLBOARD and ws.wm.top_is("desktop") \
        and ws.run.player.cart_error is None


def _home(ws):
    return ws.wm.top_is(ws.wm.root_kind())


def test_nothing_starts_until_somebody_picks(board):
    ws = board()
    assert _home(ws) and not board.kernel.open
    assert [c["id"] for c in ws.front_page.choices()] == [WALLBOARD]


def test_the_pick_opens_by_itself_over_the_home_and_its_close_leads_there(board):
    board.pick(WALLBOARD)
    ws = board()
    assert _up(ws)
    assert not board.kernel.open, "nobody opened anything"
    if board.desk:
        assert ws.wm.windows["desktop"].full()
        assert not ws.system.get("win_full"), "what the person left windows at stays theirs"
    ws.spine.exit_to_caller()
    for _ in range(5):
        ws.drv.frame(DT)
    assert _home(ws)
    ws.front_page.pick(None)
    ws.prefs.write_now()
    assert _home(board())


def test_the_home_is_painted_first(board):
    board.pick(WALLBOARD)
    ws = board(frames=1)
    assert _home(ws) and ws.frame_state.frames_drawn


def test_the_home_key_leads_to_the_home(board):
    board.pick(WALLBOARD)
    ws = board()
    ws.home.home_key()
    for _ in range(5):
        ws.drv.frame(DT)
    assert not ws.wm.top_is("desktop") or ws.wm.windows["desktop"].minimized


@pytest.mark.parametrize("held", ["button", "finger"])
def test_a_key_or_a_finger_down_at_the_start_skips_it(board, held):
    board.pick(WALLBOARD)

    def down(ws):
        if held == "button":
            ws.drv.hold("a", True)
        else:
            ws.drv.touch(5, 5)
    ws = board(before=down)
    assert _home(ws) and ws.cart is None
    ws = board()
    assert _up(ws), "that start alone"


def test_an_app_that_kills_the_board_twice_is_not_started_the_third_time(board):
    k = board.kernel
    board.pick(WALLBOARD)
    for role in ("app", "wallpaper"):       # in the ledger's frames; past them, by the name the start left
        ws = board()
        assert _up(ws) and k.name == WALLBOARD
        k.crashed(role, WALLBOARD)
    ws = board()
    assert _home(ws) and ws.cart is None
    assert ws.notice_up[0] == "Wallboard is off after 2 crashes" and "Start in" in ws.notice_up[1]
    assert ws.front_page.picked() is None
    assert moy_carts.load_system(str(board.root)).get("autorun_guard") is None
    ws.front_page.pick(WALLBOARD)
    ws.prefs.write_now()
    assert _up(board()), "picked again, it is tried again"


def test_an_app_that_raises_twice_is_not_started_the_third_time(board):
    board.pick(WALLBOARD)
    _app(board.root, WALLBOARD, BAD)
    for n in (1, 2):
        ws = board()
        assert "no page today" in ws.run.player.cart_error
        assert not _home(ws), "its own panel says why, and its Close leads home"
        ws.autorun.heal()                   # the minute of that same boot forgives nothing
        assert ws.autorun._rows() == {"front:" + WALLBOARD: n}
    ws = board()
    assert _home(ws) and "off after 2 crashes" in ws.notice_up[0]


def test_a_minute_that_stands_forgets_a_strike_and_gives_the_wallpaper_its_name_back(board, monkeypatch):
    board.pick(WALLBOARD)
    board.kernel.crashed("wallpaper", WALLBOARD)
    ws = board()
    assert ws.autorun.owed() and _up(ws)
    monkeypatch.setattr(crash_guard.Autorun, "WINDOW_MS", 0)
    ws.drv.frame(DT)
    assert not ws.front_page.state and board.kernel.name is None
    ws.autorun.heal()
    assert not ws.autorun.owed()


def test_an_app_that_is_gone_leaves_the_home_and_says_so(board):
    import shutil
    board.pick(WALLBOARD)
    shutil.rmtree(str(board.root / (WALLBOARD + ".moy")))
    ws = board()
    assert _home(ws) and ws.notice_up[0] == "wallboard isn't on this console"
    assert "Start in" in ws.notice_up[1]


def test_an_app_nobody_allowed_yet_is_not_started(board, monkeypatch):
    board.pick(WALLBOARD)
    monkeypatch.setattr("runtime.shell.console_notices.Notices.asks", lambda self, cart: True)
    ws = board()
    assert _home(ws) and ws.notice_up[0] == "Wallboard waits for your yes" and not ws.confirm.open


def test_an_update_is_confirmed_before_the_app_starts(board, monkeypatch):
    board.pick(WALLBOARD)
    monkeypatch.setattr(front_page, "ASK_MS", 0)
    said = [True]
    monkeypatch.setattr(front_page, "_unconfirmed", lambda: said[0])
    ws = board()
    assert _home(ws) and ws.front_page.state
    said[0] = False
    for _ in range(5):
        ws.drv.frame(DT)
    assert _up(ws)


@pytest.mark.parametrize("why", ["setup", "restore", "dialog", "kids"])
def test_what_waits_for_the_person_comes_first(board, why):
    board.pick(WALLBOARD)

    def before(ws):
        if why == "setup":
            ws.system.set("setup", "due")
        elif why == "restore":
            ws.notices.restore_left(True)
        elif why == "dialog":
            ws.confirm.tell("The card can't be read", (("why", "dim"),))
        else:
            ws.toggles.set_kids_desk(True)
    ws = board(before=before)
    assert ws.cart is None or ws.cart.get("id") != WALLBOARD
    assert not ws.front_page.state


def test_a_console_with_no_pick_reads_one_row_and_no_frame_asks(board, monkeypatch):
    calls = []
    monkeypatch.setattr(front_page.FrontPage, "frame", lambda self: calls.append(1))
    ws = board()
    assert not calls and ws.front_page.state == 0


def test_settings_offers_the_apps_that_can_be_it(board):
    ws = board()
    ws.open_settings()
    ws.drv.frame(DT)
    from runtime.system import settings_rows
    s = settings_rows.s
    assert s.has_front and s.has_start_in and not s.front
    assert [r.v for r in s.fronts] == ["", WALLBOARD]
    assert [r.word for r in s.fronts] == ["Desk" if board.desk else "Home", "Wallboard"]
    ws.settings_layer.show_row("front")
    ws.drv.frame(DT)
    for down in (True, False):
        ws.drv.hold("right", down)
        ws.drv.frame(DT)
    assert ws.front_page.picked() == WALLBOARD


def _serves(board):
    return any(WALLBOARD in str(p) for p in S.SCHED.running_paths())


SVC = "import moybyte\nmoybyte.every(20, lambda: None)\n"


@pytest.mark.parametrize("why", ["starts", "kids"])
@pytest.mark.parametrize("roles", [("service", "service"), ("service", "app"), ("app", "app")])
def test_the_front_pages_own_service_is_left_off_when_it_is_what_crashes(board, why, roles):
    """An app that is the front page and has a service of its own: the board
    goes down in the service. The kernel names it by the app's id, as the app
    while that is in front."""
    _app(board.root, WALLBOARD, GOOD, entries={"service": "svc.py"}, permissions=["autostart"])
    (board.root / (WALLBOARD + ".moy") / "svc.py").write_text(SVC)
    board.pick(WALLBOARD)
    before = (lambda ws: ws.toggles.set_kids_desk(True)) if why == "kids" else None
    ws = board(before=before)
    assert _serves(board), "it runs"
    for role in roles:
        board.kernel.crashed(role, WALLBOARD)
        ws = board(before=before)
    assert not _serves(board), "off after the second crash"
    if why == "starts":
        assert ws.front_page.picked() is None and ws.system.get("autorun_guard") is None
        assert ws.notice_up[:2] == (ws.front_page.choices()[0]["title"] + " is off after 2 crashes",
                                    "See Settings: Running in the background, Start in"), ws.notice_up
        assert _why_off(ws) == (True, "It is off: it failed twice at the start.")
        ws = board()                    # the notice is gone, the reason is not
        assert ws.notice_up is None and all(_why_off(ws))
        ws.front_page.pick(WALLBOARD)
        console_services.turn(ws, "app:" + WALLBOARD, True)
        assert ws.system.get("autorun_off") is None and _why_off(ws) == (False, "")


def _why_off(ws):
    """(whether Settings says why no page is picked, the service's line)."""
    ws.open_settings()
    ws.drv.frame(DT)
    row, = [r for r in console_services.listed(ws) if r["id"] == "app:" + WALLBOARD]
    return "failed twice" in settings_rows.s.front_off, row["need"]
