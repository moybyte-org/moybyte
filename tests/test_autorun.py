"""What the console starts by itself is left off after the second crash it was
in (runtime/shell/crash_guard.py, `Autorun`; native/moy_kernel/moy_crash.h,
WHAT THE BOOT STARTS BY ITSELF): a service that faults the board after every
start, and a wallpaper whose code has long proved itself, boot after boot over
one store. The kernel's record is a fake here; its C half is
tests/test_moy_kernel.py's, the whole of it on glass tests/glass/test_services.py's."""

import json

import pytest

import moy_carts
from runtime import crash_guard, scheduler as S
from runtime.boot import device_boot

DT = 1 / 60
SVC = "import moybyte\nmoybyte.every(20, lambda: None)\n"
WALL = "def _update(dt):\n    pass\n\ndef _draw():\n    cls(3)\n"


class Kernel:
    """moy_crash's face over the boots of one board."""

    def __init__(self):
        self.rec = None
        self.name = self.asked = None
        self.open = False

    def crashed(self, role, cid, uptime_ms=9000, alone=True, young=False):
        self.rec = {"role": role, "id": cid and cid[:23], "uptime_ms": uptime_ms,
                    "alone": alone, "young": young, "kind": "fault", "what": "", "task": "mp_task"}

    def fresh(self):
        self.asked = (self.asked or 0) + 1
        return self.rec

    def take(self):
        rec, self.rec = self.rec, None
        return rec

    def last(self):
        return self.rec

    def arm(self, role, cid):
        pass

    def opened(self):
        self.open = True

    def service(self, pid):
        self.started = pid

    def backdrop(self, cid):
        self.name = cid

    def dump(self):
        return None

    def boot_ok(self):
        pass


@pytest.fixture
def board(tmp_path, monkeypatch):
    """boot() -> the console after its first frames, `kernel` the record's."""
    from runtime.host_app import ConsoleDriver, build_workstation
    root = tmp_path / "carts"
    for cid, kind, src in (("local.a_service_with_a_long_name", "service", SVC),
                           ("local.well", "service", SVC), ("dunes", "wallpaper", WALL)):
        d = root / (cid + ".moy")
        d.mkdir(parents=True)
        (d / "manifest.json").write_text(json.dumps({
            "format": "moy-1", "title": cid.split(".")[-1].title(), "id": cid,
            "runtime": "python", "main": "main.py",
            "moybyte": {"type": kind,
                        "permissions": ["autostart"] if kind == "service" else []}}))
        (d / "main.py").write_text(src)
    k = Kernel()
    monkeypatch.setattr(crash_guard, "_native", k)

    def boot(frames=6):
        S.SCHED.reset()
        ws = build_workstation(str(root))
        drv = ConsoleDriver(ws)
        drv.frame(DT)
        device_boot.boot_ok(ws, k)
        for _ in range(frames):
            drv.frame(DT)
        ws.prefs.write_now()
        ws.drv = drv
        return ws
    boot.kernel, boot.root = k, str(root)
    yield boot
    S.SCHED.reset()


LONG = "local.a_service_with_a_long_name"


def _running():
    return {p.name for p in S.SCHED.services() if p.state != S.EXITED} - {"moybyte.achievements"}


def _row(board):
    return (moy_carts.load_system(board.root) or {}).get("autorun_guard")


def test_a_service_is_turned_off_after_the_second_crash_and_the_notice_says_where(board):
    board()
    assert _running() == {LONG, "local.well"}
    board.kernel.crashed("service", LONG)
    ws = board()
    assert _row(board) == {"service:" + LONG[:23]: 1}
    assert _running() == {LONG, "local.well"}, "one crash may be anybody's"
    assert "restarted" in ws.notice_up[0]

    board.kernel.crashed("service", LONG)
    ws = board()
    assert _running() == {"local.well"}, "the others start"
    assert _row(board) is None, "it is off where a person turns it on, and nowhere else"
    assert S.SCHED.choice(LONG) is False
    title, sub = ws.notice_up[:2]
    assert title.endswith("is off after 2 crashes") and "Settings, Running in the background" in sub

    ws = board()
    assert _running() == {"local.well"} and ws.notice_up is None
    from runtime.system import console_services
    console_services.turn(ws, "app:" + LONG, True)
    ws.prefs.write_now()
    board()
    assert _running() == {LONG, "local.well"}


def test_a_proven_wallpaper_is_struck_out_in_its_own_ledger_and_a_pick_brings_it_back(board):
    from ws_helpers import wallpaper_on_store
    wallpaper_on_store(board.root, "dunes")
    ws = board()
    assert board.kernel.name == "dunes", "named past the ledger's three frames"
    assert ws.wallpaper._wp_draw is not None and ws.wallpaper_guard.strikes("dunes") == 0
    board.kernel.crashed("wallpaper", "dunes")
    assert board().wallpaper._wp_draw is not None
    board.kernel.crashed("wallpaper", "dunes")
    ws = board()
    assert ws.wallpaper._wp_draw is None and board.kernel.name is None
    assert ws.wallpaper_guard.disabled("dunes") and _row(board) is None
    assert ws.notice_up[0] == "Dunes is off after 2 crashes" and "Theme and wallpaper" in ws.notice_up[1]
    assert _running() == {LONG, "local.well"}
    assert ws.spine.forgive_wallpaper(next(c for c in ws.carts.all if c["id"] == "dunes"))
    ws.prefs.write_now()
    assert board().wallpaper._wp_draw is not None


@pytest.mark.parametrize("crash", [
    dict(alone=False),              # somebody had opened a cart, or an update's first boot
    dict(uptime_ms=61000),          # time to turn it off
    dict(uptime_ms=0),              # unknown
    dict(role="game"), dict(role="app"), dict(role=None, cid=None)])
def test_any_other_crash_is_no_strike(board, crash):
    for _ in range(3):
        board.kernel.crashed(**dict(dict(role="service", cid=LONG), **crash))
        board()
        assert _row(board) is None and LONG in _running()


def test_a_boot_that_stands_its_minute_forgets_the_strike(board, monkeypatch):
    board.kernel.crashed("service", LONG)
    monkeypatch.setattr(crash_guard.Autorun, "WINDOW_MS", 10000)
    ws = board()
    assert ws.autorun.owed()
    wid = [w for w in S.SCHED.wakes.by_id if S.SCHED._plain.get(w)]
    assert wid
    ws.autorun.heal()
    ws.prefs.write_now()
    assert _row(board) is None
    board.kernel.crashed("service", LONG)
    board()
    assert _row(board) == {"service:" + LONG[:23]: 1} and LONG in _running()


def test_a_service_that_takes_the_console_down_at_a_later_start_is_turned_off(board, monkeypatch):
    """It crashes softly twice, so its third start comes past the boot's
    minute: that boot stands, and the start is what counts."""
    from runtime import moybyte
    ms, wakes, rows = [0], moybyte._ticks_ms, S._ticks_ms
    monkeypatch.setattr(moybyte, "_ticks_ms", lambda: wakes() + ms[0])
    monkeypatch.setattr(S, "_ticks_ms", lambda: rows() + ms[0])

    def third_start(ws):
        for wait in (2000, 61000):
            S.SCHED._exit(S.SCHED.find(LONG), S.EXIT_CRASHED)
            before = S.SCHED.pending[LONG]
            ms[0] += wait - 1500
            for _ in range(3):
                ws.drv.frame(DT)
            assert S.SCHED.pending.get(LONG) == before
            ms[0] += 1500
            for _ in range(3):
                ws.drv.frame(DT)
        p = S.SCHED.find(LONG)
        assert p is not None and board.kernel.started == p.pid
        ws.prefs.write_now()
        board.kernel.crashed("service", LONG, uptime_ms=63000, alone=False, young=True)
    ws = board()
    S.SCHED.set_policy(LONG, S.ON_CRASH)
    third_start(ws)
    ws = board()
    assert _row(board) == {"service:" + LONG[:23]: 1} and LONG in _running()
    third_start(ws)
    assert _row(board) == {"service:" + LONG[:23]: 1}, "the boot's minute is not the service's"
    ws = board()
    assert _running() == {"local.well"} and _row(board) is None
    assert ws.notice_up[0].endswith("is off after 2 crashes")


def test_a_service_that_stands_its_own_minute_is_forgiven_then(board, monkeypatch):
    from runtime import moybyte
    ms, wakes, rows = [0], moybyte._ticks_ms, S._ticks_ms
    monkeypatch.setattr(moybyte, "_ticks_ms", lambda: wakes() + ms[0])
    monkeypatch.setattr(S, "_ticks_ms", lambda: rows() + ms[0])

    def ahead(s):
        ms[0] += s * 1000
        for _ in range(3):
            ws.drv.frame(DT)
        ws.prefs.write_now()
    board.kernel.crashed("service", LONG)
    ws = board()
    S.SCHED.set_policy(LONG, S.ON_CRASH)
    ahead(30)
    S.SCHED._exit(S.SCHED.find(LONG), S.EXIT_CRASHED)
    ahead(2)
    ahead(30)
    assert _row(board), "it runs for half a minute"
    ahead(61)
    assert _row(board) is None and LONG in _running()


def test_a_healthy_boot_asks_once_and_writes_nothing(board, monkeypatch):
    board()
    writes = []
    for name in ("save_system_file", "save_system_behind"):
        monkeypatch.setattr(moy_carts, name,
                            lambda *a, real=getattr(moy_carts, name): (writes.append(a), real(*a))[1])
    board.kernel.asked = 0
    plain = []
    real = S.SCHED._plain_wake
    monkeypatch.setattr(S.SCHED, "_plain_wake", lambda *a: (plain.append(a[1]), real(*a))[1])
    board()
    assert board.kernel.asked == 1 and writes == []
    assert crash_guard.Autorun.WINDOW_MS not in plain, "no timer either"


def test_opening_a_cart_or_an_app_ends_the_flag_and_settings_does_not(board):
    k = board.kernel
    ws = board()
    assert not k.open, "nothing the boot does opens anything"
    ws.open_settings()
    ws.drv.frame(DT)
    assert not k.open, "a person on the way to the switch"
    ws.home.go_home()
    ws.spine.open_app(ws.app("files"))
    assert k.open
    k.open = False
    ws.open(next(c for c in ws.carts.all if c.get("type") == "game"))
    assert k.open
