"""Init restart policies (runtime/system/scheduler.py's RESTART POLICIES,
docs/os_2026-11/processes.md section 5): `never` leaves a service down,
`on-crash` starts it again after a nonzero end, `always` after any end, each
after the wait its ends in a row give it: a second, then a pause's steps, the
last for every later one; a stop asked for never restarts, a start by hand
forgives, and the policy is the person's in the settings, which the `service
policy` face sets and shows, else the one the manifest asks for."""

import ctypes
import json
import time
from types import SimpleNamespace

import pytest

from runtime import moybyte, os_log, scheduler as S
from runtime import moy_log as L
from runtime.host import face_ctypes
from test_scheduler import Guard, _clear


class Store:
    """The settings' face: get and set."""

    def __init__(self):
        self.rows = {}

    def get(self, key, default=None):
        return self.rows.get(key, default)

    def set(self, key, value):
        self.rows[key] = value


@pytest.fixture
def sched(monkeypatch):
    monkeypatch.setattr(S, "MOY_RESTART_WAITS_MS", (4, 8, 16, 32))
    wakes = moybyte.WAKES
    _clear(wakes)
    s = S.Scheduler(wakes, Guard())
    s.store = Store()
    yield s
    s.reset()
    _clear(wakes)
    wakes.ended = S.SCHED._ended
    wakes.opener = S.SCHED._open


CRASHER = '''
import moybyte
def boom():
    raise ValueError("bad")
moybyte.after(0, boom)
'''

QUITTER = '''
import moybyte
moybyte.after(0, lambda: None)
'''


def _cart(src, cid="t.svc"):
    return {"id": cid, "title": cid, "type": "service", "src": src,
            "runtime": "python", "permissions": [], "required": [],
            "path": "/carts/%s.moy" % cid}


def _run(s, ms):
    t0 = time.monotonic()
    while (time.monotonic() - t0) * 1000 < ms:
        time.sleep(0.001)
        s.tick(0)


def _until(s, done):
    """Ticked until `done`, however busy the machine is."""
    t0 = time.monotonic()
    while not done() and time.monotonic() - t0 < 20:
        _run(s, 1)
    assert done()


def _starts(s, name):
    return sorted(p.pid for p in s.procs.values() if p.name == name)


def test_never_is_the_default_and_leaves_it_down(sched):
    assert sched.policy("t.svc") == S.NEVER
    pid = sched.start(_cart(CRASHER))
    _run(sched, 60)
    assert sched.procs[pid].code == S.EXIT_CRASHED
    assert sched.find("t.svc") is None and not sched.pending


def test_on_crash_restarts_a_crash_after_its_back_off(sched):
    sched.set_policy("t.svc", S.ON_CRASH)
    assert sched.store.rows[S.RESTART_KEY] == {"t.svc": "on-crash"}
    since = L.next()
    first = sched.start(_cart(CRASHER))
    sched.tick(0)
    assert sched.procs[first].code == S.EXIT_CRASHED
    assert "t.svc" in sched.pending
    _until(sched, lambda: first not in sched.procs)
    again = [p for p in sched.procs.values() if p.name == "t.svc"]
    assert first not in sched.procs                 # the old row went at the restart
    assert again and again[0].pid != first
    texts = [t for _s, _t, _l, q, t in os_log.records(since, 64) if q == first]
    assert "on-crash: restart in 0 s (end 1 in a row)" in texts


def test_on_crash_leaves_a_clean_exit_down(sched):
    sched.set_policy("t.svc", S.ON_CRASH)
    pid = sched.start(_cart(QUITTER))
    _run(sched, 30)
    assert sched.procs[pid].code == S.EXIT_OK and not sched.pending
    assert _starts(sched, "t.svc") == [pid]


def test_always_restarts_a_clean_exit(sched):
    sched.set_policy("t.svc", S.ALWAYS)
    pid = sched.start(_cart(QUITTER))
    sched.tick(0)
    assert sched.procs[pid].code == S.EXIT_OK and "t.svc" in sched.pending
    _until(sched, lambda: pid not in sched.procs)
    assert _starts(sched, "t.svc")


def test_one_that_always_crashes_is_started_ever_more_seldom(sched, monkeypatch):
    """The bound: the last wait stands for every later end, and nothing is
    left of the starts before."""
    monkeypatch.setattr(S, "MOY_RESTART_WAITS_MS", (1000, 60000, 300000, 1800000))
    waits, real = [], sched.wakes.after
    monkeypatch.setattr(sched.wakes, "after", lambda ms, fn: (waits.append(ms), real(0 if ms >= 1000 else ms, fn))[1])
    sched.set_policy("t.svc", S.ON_CRASH)
    sched.start(_cart(CRASHER))
    _until(sched, lambda: len([ms for ms in waits if ms >= 1000]) > 6)
    waits = [ms for ms in waits if ms >= 1000]
    assert waits[:4] == [1000, 60000, 300000, 1800000] and len(waits) > 6 and set(waits[4:]) == {1800000}
    assert len(_starts(sched, "t.svc")) == 1 and len(sched.pending) <= 1


def test_a_long_run_starts_the_count_afresh(sched, monkeypatch):
    sched.set_policy("t.svc", S.ON_CRASH)
    sched.down["t.svc"] = 3
    monkeypatch.setattr(S, "MOY_RESTART_HEAL_MS", 0)
    sched.start(_cart(CRASHER))
    sched.tick(0)
    assert sched.down["t.svc"] == 1 and "t.svc" in sched.pending


def test_a_stop_asked_for_never_restarts(sched):
    sched.set_policy("t.svc", S.ALWAYS)
    pid = sched.start(_cart("import moybyte\nmoybyte.every(5, lambda: None)\n"))
    assert sched.stop(pid)
    _run(sched, 20)
    assert not sched.pending and sched.find("t.svc") is None


def test_a_start_by_hand_forgives(sched):
    sched.set_policy("t.svc", S.ON_CRASH)
    sched.start(_cart(CRASHER))
    sched.tick(0)
    assert sched.down["t.svc"] == 1 and "t.svc" in sched.pending
    assert sched.forgive("t.svc")
    assert "t.svc" not in sched.down and not sched.pending
    assert not sched.forgive("t.svc")


def test_a_bad_policy_is_refused(sched):
    with pytest.raises(ValueError):
        sched.set_policy("t.svc", "sometimes")
    sched.store.rows[S.RESTART_KEY] = {"t.svc": "sometimes"}   # by hand: absent
    assert sched.policy("t.svc") == S.NEVER


# -- what the manifest asks for ------------------------------------------------


def _asking(tmp_path, asks, src=CRASHER):
    folder = tmp_path / "t.svc.moy"
    folder.mkdir(exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps({"id": "t.svc", "moybyte": {"restart": asks}}))
    return dict(_cart(src), path=str(folder))


def test_the_manifest_asks_and_the_person_decides(sched, tmp_path):
    cart = _asking(tmp_path, "on-crash")
    assert sched.policy("t.svc", cart) == S.ON_CRASH
    sched.set_policy("t.svc", S.NEVER)
    assert sched.policy("t.svc", cart) == S.NEVER, "a no stands before the manifest"
    sched.start(cart)
    _run(sched, 30)
    assert sched.find("t.svc") is None and not sched.pending
    for asks in ("sometimes", True, None, "never"):
        assert S.Scheduler().policy("t.svc", _asking(tmp_path, asks)) == S.NEVER


def _console(told):
    return SimpleNamespace(notices=SimpleNamespace(went_down=told.append))


@pytest.fixture
def later():
    """Moves the clock the notices are counted by on, in seconds."""
    from runtime import moy_evq
    c = face_ctypes.lib(moy_evq._SIGS)
    ahead = ctypes.c_int64.in_dll(c, "moy_super_ahead_us")
    was = ahead.value
    moy_evq._lib().moy_super_reset()

    def on(s):
        ahead.value += s * 1000000
    yield on
    ahead.value = was
    moy_evq._lib().moy_super_reset()


def _crash_on(s, more=3):
    """`more` further ends of the service."""
    n = s.down.get("t.svc", 0)
    _until(s, lambda: s.down.get("t.svc", 0) >= n + more)


def test_a_run_of_crashes_is_told_once(sched, tmp_path, later, monkeypatch):
    told = []
    sched.start(_asking(tmp_path, "on-crash"))
    sched.ws = _console(told)
    sched.tick(0)
    assert sched.down["t.svc"] == 1 and told == [], "a chance crash costs a second and no word"
    _crash_on(sched)
    assert told == ["t.svc"]
    for _ in range(4):
        later(5 * 3600)                             # the night through
        _crash_on(sched)
    sched.forgive("t.svc")
    sched.start(_asking(tmp_path, "on-crash"))
    _crash_on(sched)
    assert told == ["t.svc"], "nor does a start by hand, or by its app, bring the word again"
    later(5 * 3600)
    _crash_on(sched)
    assert told == ["t.svc"] * 2, "after a day"
    with monkeypatch.context() as m:
        m.setattr(S, "MOY_RESTART_HEAL_MS", 0)      # a good run between
        _until(sched, lambda: sched.down.get("t.svc") == 1)
    _crash_on(sched)
    assert told == ["t.svc"] * 3
    _crash_on(sched)
    assert told == ["t.svc"] * 3


def test_a_clean_end_under_always_is_no_crash(sched, tmp_path, later):
    told = []
    sched.start(_asking(tmp_path, "always", QUITTER))
    sched.ws = _console(told)
    _until(sched, lambda: sched.down.get("t.svc", 0) > 3 and "t.svc" in sched.pending)
    assert told == [] and not sched.crashed("t.svc")


def test_a_start_that_is_refused_waits_its_next_turn(sched, tmp_path, monkeypatch):
    """A game holds the memory at the restart: the service comes once it is over."""
    asked = []
    monkeypatch.setattr(S, "tell_no_room", lambda ws, title: asked.append(title))
    sched.start(_asking(tmp_path, "on-crash", QUITTER.replace("lambda: None", "lambda: 1 / 0")))
    sched.tick(0)
    room = [False]
    monkeypatch.setattr(S, "sram_room", lambda *a: room[0])
    _until(sched, lambda: sched.down["t.svc"] > 1)
    assert sched.find("t.svc") is None and "t.svc" in sched.pending
    assert asked == [], "nobody asked for this start"
    room[0] = True
    first = set(sched.procs)
    _until(sched, lambda: set(sched.procs) - first)


def test_a_no_while_it_waits_leaves_it_down(sched, tmp_path):
    """The wait may be half an hour: it isn't started once more, nor again after that."""
    sched.start(_asking(tmp_path, "on-crash"))
    sched.tick(0)
    assert "t.svc" in sched.pending
    sched.set_policy("t.svc", S.NEVER)
    assert not sched.pending
    _run(sched, 40)
    assert not sched.pending and [p.code for p in sched.procs.values()] == [S.EXIT_CRASHED]


def test_one_that_ends_well_in_its_restart_is_done(sched, tmp_path, monkeypatch):
    """`on-crash` starts it again after a crash alone, though the clean end comes in the start itself."""
    monkeypatch.setattr(S, "ONCE", [1], raising=False)
    src = """
import moybyte, scheduler
def boom():
    raise ValueError("bad")
if scheduler.ONCE:
    scheduler.ONCE.pop()
    moybyte.after(0, boom)
"""
    first = sched.start(_asking(tmp_path, "on-crash", src))
    _until(sched, lambda: first not in sched.procs)
    _run(sched, 40)
    assert [p.code for p in sched.procs.values()] == [S.EXIT_OK] and not sched.pending


def test_the_starts_that_are_refused_leave_one_row(sched, tmp_path, monkeypatch):
    sched.start(_asking(tmp_path, "on-crash"))
    sched.tick(0)
    monkeypatch.setattr(S, "sram_room", lambda *a: False)
    _until(sched, lambda: sched.down["t.svc"] > 5)
    assert len(_starts(sched, "t.svc")) == 1


def test_one_whose_source_does_not_read_keeps_its_place(sched, tmp_path):
    """A card that is out for a moment: it waits its next turn, and a VM stop meanwhile knows it."""
    cart = _asking(tmp_path, "on-crash")
    ws = SimpleNamespace(system=sched.store, notices=SimpleNamespace(went_down=lambda title: None))
    first = S.start_cart(ws, cart, sched)
    sched.tick(0)
    src, cart["src"] = cart["src"], None
    _until(sched, lambda: sched.down["t.svc"] > 2)
    assert sched.running_paths() == [cart["path"]]
    cart["src"] = src
    _until(sched, lambda: first not in sched.procs)


def test_one_that_waits_at_a_vm_stop_is_in_the_record(sched, tmp_path):
    cart = _asking(tmp_path, "on-crash")
    sched.start(cart)
    sched.tick(0)
    assert "t.svc" in sched.pending
    assert sched.running_paths() == [cart["path"]] == sched.pause()


# -- on the desktop MicroPython, both builds ----------------------------------

VM_SCRIPT = r'''
import sys
sys.path[:0] = [@TREE@]
import time
import moy_input as I
import moybyte
import scheduler as S
moybyte.bind(I.HostInputTable())
S.MOY_RESTART_WAITS_MS = (4,)

class St:
    def __init__(self):
        self.rows = {}
    def get(self, k, d=None):
        return self.rows.get(k, d)
    def set(self, k, v):
        self.rows[k] = v

s = S.SCHED
s.store = St()
s.set_policy("t.oncrash", S.ON_CRASH)
SRC = """
import moybyte, scheduler
def tick():
    if getattr(scheduler, "CRASH_NOW", 0):
        scheduler.CRASH_NOW = 0
        raise ValueError("forced")
moybyte.every(5, tick)
"""
first = s.start({"id": "t.oncrash", "title": "oncrash", "src": SRC, "permissions": []})
S.CRASH_NOW = 1
for _ in range(20):
    time.sleep_ms(1)
    s.tick(0)
    if s.procs[first].code is not None:
        break
print("FIRST", s.procs[first].code, "t.oncrash" in s.pending)
t0 = time.ticks_ms()
while time.ticks_diff(time.ticks_ms(), t0) < 60:
    time.sleep_ms(1)
    s.tick(0)
p = s.find("t.oncrash")
print("AGAIN", p is not None and p.pid != first, p.state if p else None)
'''


def test_on_crash_restarts_a_forced_crash_on_micropython(tmp_path):
    """The policy on the boards' Python: an `on-crash` service whose wake
    raises is started again after its back-off as a new process, which runs
    on in the background."""
    import subprocess
    from unix_mp import find_unix_mp, require_unix_mp, runtime_tree
    exe = require_unix_mp("moy_input", "moy_log", why="the restart policy on MicroPython")
    exes = [("desktop", exe)]
    board = find_unix_mp("moy_input", "moy_log", board_model=True)
    if board is not None:
        exes.append(("board", board))
    for tag, x in exes:
        script = tmp_path / ("restart_%s.py" % tag)
        script.write_text(VM_SCRIPT.replace("@TREE@", repr(runtime_tree())))
        done = subprocess.run([str(x), str(script)], capture_output=True, text=True,
                              timeout=120)
        out = done.stdout
        assert done.returncode == 0, (tag, out + done.stderr)
        assert "FIRST 1 True\n" in out, (tag, out)
        assert "AGAIN True background\n" in out, (tag, out)
