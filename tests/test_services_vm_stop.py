"""A service on a task of its own runs on through an S3's VM stop, whoever
wrote it (docs/os_2026-11/processes.md section 5; runtime/system/
scheduler.py, ACROSS A VM STOP): a Lua, a WASI and an ELF service keep their
pid and their timers (one set again from its own tick, and a Lua alarm,
the kernel's), a message between processes on their own tasks is
answered during the stop, a call that needs Python waits and is answered
once the VM is back, and the next VM's scheduler takes each back from the
kernel's tables with no second start. A Python service still pauses: it is
TERMed before the stop and started again after it, a new process.

The host stands the stop in as the board's teardown and return start do it:
the resume record written and the pause run (`Pace.stop_for`), the
VM's queues closed and its door gone, the VM down for the queue of calls
(moy_kernel_vm_down), the kernel's frame serving the hops meanwhile; then
the VM up, the app ABI's run grants ended but the kept services'
(console._app_abi), the door back and a new scheduler that reads the record
and takes back at its first frame (scheduler.boot). The stepped Lua tier has
no task to run on, so the stop's frame steps it in its place."""

import ctypes
import json
import os
import shutil
import time

import pytest

from runtime import (app_keys, moy_docs, moy_evq, moy_loop, moybyte, moycore, native_build, os_log,
                     scheduler as S, wallclock)
from runtime import sched_python
from runtime import sched_lua
from runtime import moy_log as L
from runtime.notifications import NOTES
from test_scheduler import _clear
from ws_helpers import build_ws

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LUA_SVC = '''
n = 0
moybyte.every(5, function() n = n + 1 end)
moybyte.on("note", function()
    print("noted " .. tostring(moybyte.notify("Ticker", "twenty")))
end)
moybyte.on("key", function() print("keyed " .. #moybyte.key_make("k")) end)
moybyte.on("count", function(who) moybyte.send(who, "counted", n) end)
moybyte.on("alarm", function()
    moybyte.at(moybyte.clock() + 1, function() print("rang") end)
    print("alarm set")
end)
'''

PY_SVC = '''
def moy_start():
    moybyte.every(1000, lambda: None)
    print("started")
'''


def _cart(root, cid, entry, src, perms=()):
    d = root / ("%s.moy" % cid)
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({
        "title": cid, "id": cid, "canvas": "320x240",
        "moybyte": {"type": "app", "permissions": list(perms),
                    "entries": {"service": entry}}}))
    (d / "main.py").write_text("def _init():\n    pass\n")
    (d / "config.json").write_text("{}")
    (d / entry).write_text(src)


def _shelf(ws, cid):
    return next(c for c in ws.carts.all if c.get("id") == cid)


def _texts(since, pid):
    return [t for _s, _t, _l, q, t in os_log.records(since, 256) if q == pid]


@pytest.fixture
def fresh(monkeypatch):
    """The scheduler a test's console starts on, and the VM's state put back
    after it."""
    wakes = moybyte.WAKES
    _clear(wakes)
    while moy_evq.woke():               # an alarm of an earlier test, which no frame took
        pass
    s = S.Scheduler()
    monkeypatch.setattr(S, "SCHED", s)
    door = moy_loop._ROLE[0]
    yield s
    moy_evq.vm(True)
    moy_loop.role(door)
    S.SCHED.reset()
    _clear(wakes)


def _stop(ws, s):
    """The VM stops: what the board's Player and teardown do, the record
    answered."""
    rec = json.loads(ws.home.resume_record())
    s.pause()
    moy_evq.vm_stop()
    door = moy_loop._ROLE[0]
    moy_loop.role(None)
    moy_evq.vm(False)
    return rec, door


def _during(ms, step=None):
    """The kernel's frame with no VM for `ms`: its jobs run (the hops
    served, the timers posted), and the stepped Lua tier stepped in its
    tasks' place."""
    t0 = time.monotonic()
    while (time.monotonic() - t0) * 1000 < ms:
        moy_evq.serve()
        moy_evq.timers_run()
        if step is not None:
            step()
        time.sleep(0.005)


def _back(ws, rec, door, monkeypatch):
    """The return start: the next VM's scheduler, after its first frame."""
    moy_evq.vm(True)
    ws.app_abi.stop_end([r[0] for r in S.kept_of(rec)])
    moy_loop.role(door)
    s = S.Scheduler()
    monkeypatch.setattr(S, "SCHED", s)
    ws.home.resume_launcher(json.dumps(rec))
    started = S.boot(ws)
    return s, started


def _polled(s, cond, secs=5.0):
    t0 = time.monotonic()
    while not cond():
        if time.monotonic() - t0 >= secs:
            return False
        s.poll()
        time.sleep(0.005)
    return True


def _lua_step():
    moycore.svc_step()


@pytest.mark.skipif(sched_lua.runtime() is None, reason="no Lua runtime on this host")
def test_a_lua_service_keeps_its_pid_and_timers_and_its_call_waits_for_the_vm(
        tmp_path, fresh, monkeypatch):
    _cart(tmp_path / "carts", "t.tick", "service.lua", LUA_SVC,
          ("notifications", "autostart", "alarms"))
    ws = build_ws(tmp_path)
    since = L.next()
    pid = S.boot(ws)[0]
    p = fresh.procs[pid]
    h = p.native
    assert h and fresh.find("t.tick") is p
    peer = L.spawn("peer")
    assert moy_evq.open(peer, "t.tick", "", False) == moy_evq.OK
    assert moy_evq.listen(peer, "counted", True) == moy_evq.OK
    assert moy_evq.send(peer, "t.tick", "alarm", "[]")[0] == 1
    assert _polled(fresh, lambda: "alarm set" in _texts(since, pid))
    woke = []
    monkeypatch.setattr(moybyte.WAKES, "woke", woke.append)
    rec, door = _stop(ws, fresh)
    path = _shelf(ws, "t.tick")["path"]
    assert rec["keep"] == [[pid, path, h]] and path not in rec["svc"]
    assert p.state == S.BACKGROUND, "the pause leaves it running"
    _during(30, _lua_step)
    # Its timers run on, and a message between processes on their own tasks
    # is answered meanwhile.
    assert moy_evq.send(peer, "t.tick", "count", "[]")[0] == 1
    got, t0 = None, time.monotonic()
    while got is None:
        assert time.monotonic() - t0 < 5, "a message during the stop is answered"
        _during(10, _lua_step)
        got = moy_evq.take(peer)
    assert got[2] == "counted" and json.loads(got[3])[0] >= 2
    # Its alarm, the kernel's, rings during the stop, and its notify is
    # answered; a call only the console answers waits for the VM.
    t0 = time.monotonic()
    while "rang" not in _texts(since, pid):
        assert time.monotonic() - t0 < 3, "its alarm rings during the stop"
        _during(20, _lua_step)
    assert moy_evq.send(peer, "t.tick", "note", "[]")[0] == 1
    _during(100, _lua_step)
    assert any(t.startswith("noted ") for t in _texts(since, pid))
    assert moy_evq.send(peer, "t.tick", "key", "[]")[0] == 1
    _during(100, _lua_step)
    assert moycore.svc_info(h)[:2] == (2, 0)            # RUNNING (moycore_svc.h)
    assert moy_evq.next_call() is not None
    assert "keyed 64" not in _texts(since, pid)
    s, started = _back(ws, rec, door, monkeypatch)
    q = s.procs[pid]
    assert started[0] == pid and q.native == h and q.state == S.BACKGROUND
    assert [r.pid for r in s.services() if r.name == "t.tick"] == [pid], \
        "the autostart started no second one"
    assert _polled(s, lambda: "keyed 64" in _texts(since, pid))
    assert "taken back t.tick" in _texts(since, pid)
    s.tick()
    assert woke == [pid], "the alarm's screen wake reaches the console's next frame"
    assert s.stop(pid) and q.state == S.EXITED
    moy_evq.close(peer)


ASKS_SVC = '''
local mine
moybyte.on("make", function() mine = moybyte.key_make("node"); print("made " .. mine) end)
moybyte.on("ask", function(_, peer)
    local t, here = moybyte.clock(), moybyte.clock(true)
    prefs.set("heard", { at = t })
    print("clock " .. (here - t) .. " name " .. moybyte.name())
    print("key " .. tostring(moybyte.key_public("node") == mine) .. " none "
          .. tostring(moybyte.key_public("other")))
    print("shared " .. moybyte.key_shared("node", peer))
    print("prefs " .. prefs.get("heard").at - t)
    local id = moybyte.notify("Bench", "one", "bubble", { "ch0", "Open" }, 1, 0)
    print("notes " .. moybyte.notify("Bench", "two", "bubble", { "ch0", "Open" }, 1, id) - id)
end)
'''


@pytest.mark.skipif(sched_lua.runtime() is None, reason="no Lua runtime on this host")
def test_a_lua_service_goes_on_asking_through_a_vm_stop(tmp_path, fresh, monkeypatch):
    """What a mesh node asks of the console for each packet, answered while no
    VM runs: the local time and the console's name, which the console left as
    it stopped (Pace.stop_for), the app's keys, a prefs write, which is in the
    app's file before the VM is back, and its notifications with their action,
    the second in the first's place, which the console shows as it is back."""
    _cart(tmp_path / "carts", "t.asks", "service.lua", ASKS_SVC, ("prefs", "autostart", "notifications"))
    ws = build_ws(tmp_path)
    ws.toggles.set_time_zone("CET-1CEST,M3.5.0,M10.5.0/3")
    ws.system.set("name", "Kitchen")
    since = L.next()
    pid = S.boot(ws)[0]
    peer = L.spawn("peer")
    assert moy_evq.open(peer, "t.asks", "", False) == moy_evq.OK
    try:
        assert moy_evq.send(peer, "t.asks", "make", "[]")[0] == 1
        assert _polled(fresh, lambda: any(t.startswith("made ") for t in _texts(since, pid)))
        other = app_keys.make(str(tmp_path / "carts"), "t.other", "k")
        shared = app_keys.shared(str(tmp_path / "carts"), "t.asks", "node", other)
        ws.run.player.pace._leave()
        rec, door = _stop(ws, fresh)
        assert moy_evq.send(peer, "t.asks", "ask", json.dumps([other]))[0] == 1
        t0 = time.monotonic()
        while not any(t.startswith("notes ") for t in _texts(since, pid)):
            assert time.monotonic() - t0 < 5, _texts(since, pid)
            _during(10, _lua_step)
        said = _texts(since, pid)
        assert "prefs 0" in said and not [n for n in NOTES.list if n.pid == pid]
        assert "clock %d name Kitchen" % wallclock.offset(wallclock.now()) in said
        assert "key true none nil" in said and "shared " + shared in said
        held = ws.carts_store.load_prefs(ws.carts_root)
        assert [ns for ns, text in held if '"at"' in text] == ["t.asks"]
        s, _started = _back(ws, rec, door, monkeypatch)
        NOTES.drain()
        assert [(n.summary, n.body, n.icon, n.actions) for n in NOTES.list if n.pid == pid] == [
            ("Bench", "two", "bubble", (("ch0", "Open"),))]
        assert s.stop(pid)
    finally:
        moy_evq.close(peer)
        wallclock.set_zone(wallclock.UTC)


def test_a_prefs_file_that_would_not_read_is_not_written_with_no_vm(tmp_path):
    ws = build_ws(tmp_path)
    assert ws.prefs.whole()
    moy_docs._UNREAD.add(moy_docs.prefs_path("t.bad", str(tmp_path / "carts")))
    try:
        assert not ws.prefs.whole()
    finally:
        moy_docs._UNREAD.clear()


RADIO_SVC = '''
local h = moybyte.dev_open("lora", "sf=7")
moybyte.on("lora", function(_, ev)
    if ev ~= 1 then return end
    local p = moybyte.dev_read(h)
    print("heard " .. p)
    moybyte.dev_write(h, "re:" .. p)
end)
'''


@pytest.mark.skipif(sched_lua.runtime() is None, reason="no Lua runtime on this host")
def test_a_lua_service_hears_and_answers_its_radio_through_a_vm_stop(
        tmp_path, fresh, monkeypatch):
    """A Lua service's radio is the kernel's handle and its wake the kernel's
    message "lora" (native/moy_net/moy_lora.c), so it hears a packet and
    sends its answer while no VM runs (the Mesh app's service)."""
    from runtime import moy_lora as N
    from runtime.host import lora_sim
    lora_sim.install()
    try:
        _cart(tmp_path / "carts", "t.radio", "service.lua", RADIO_SVC, ("autostart", "lora"))
        ws = build_ws(tmp_path)
        since = L.next()
        pid = S.boot(ws)[0]
        assert N.owner() == pid
        rec, door = _stop(ws, fresh)
        assert [k[0] for k in rec["keep"]] == [pid]
        assert lora_sim.air(b"ping", 868100000, 7)
        N.step(0)
        t0 = time.monotonic()
        while "heard ping" not in _texts(since, pid):
            assert time.monotonic() - t0 < 3, "the packet wakes it during the stop"
            _during(10, _lua_step)
        N.step(0)
        assert lora_sim.sent()[0] == b"re:ping"
        s, _started = _back(ws, rec, door, monkeypatch)
        assert s.procs[pid].native and N.owner() == pid
        assert s.stop(pid)
    finally:
        while N.owner():
            moybyte.end(N.owner())
        lora_sim.remove()


ALARM_SVC = '''
local ids = {}
moybyte.on("set", function(_, secs, tag)
    ids[tag] = moybyte.at(moybyte.clock() + secs, function() print("rang " .. tag) end)
    print("set " .. tag)
end)
moybyte.on("unset", function(_, tag) moybyte.cancel(ids[tag]); print("unset " .. tag) end)
'''


@pytest.mark.skipif(sched_lua.runtime() is None, reason="no Lua runtime on this host")
def test_a_kernel_alarm_keeps_its_wall_time_through_a_clock_step_and_a_cancel_frees_it(
        tmp_path, fresh, running_clock):
    """The wall clock steps (the board's NTP answer, moy_wifi.c's
    sntp_sync_time, tells the kernel): an alarm keeps its wall time, rung
    soon after a step forward past most of its wait, held through a step
    back. A Lua service's cancel cancels the kernel's alarm."""
    _cart(tmp_path / "carts", "t.alarm", "service.lua", ALARM_SVC, ("autostart", "alarms"))
    ws = build_ws(tmp_path)
    since = L.next()
    pid = S.boot(ws)[0]
    peer = L.spawn("peer")
    assert moy_evq.open(peer, "t.alarm", "", False) == moy_evq.OK

    def ask(name, *args):
        assert moy_evq.send(peer, "t.alarm", name, json.dumps(list(args)))[0] == 1

    def until(text, secs):
        t0 = time.monotonic()
        while text not in _texts(since, pid):
            if time.monotonic() - t0 >= secs:
                return False
            fresh.poll()
            moy_evq.timers_run()
            _lua_step()
            time.sleep(0.005)
        return True

    try:
        ask("set", 600, "far")
        assert until("set far", 5) and moy_evq.timers(pid) == 1
        assert not until("rang far", 0.3)
        moy_evq.clock(598_500)      # ten minutes on, but 1.5 to 2.5 s
        t0 = time.monotonic()
        assert until("rang far", 5), "the alarm keeps its wall time"
        assert time.monotonic() - t0 > 0.5, "the step moved it by the step, not past it"
        assert moy_evq.timers(pid) == 0
        ask("set", 1, "near")
        assert until("set near", 5)
        moy_evq.clock(-60_000)      # the clock set back a minute
        assert not until("rang near", 2.5), "its wall time is a minute further off"
        moy_evq.clock(60_000)
        assert until("rang near", 3)
        ask("set", 600, "gone")
        assert until("set gone", 5) and moy_evq.timers(pid) == 1
        ask("unset", "gone")
        assert until("unset gone", 5)
        assert moy_evq.timers(pid) == 0, "the cancel gave the kernel's slot back"
        moy_evq.clock(600_000)
        assert not until("rang gone", 0.3)
    finally:
        moy_evq.close(peer)
        fresh.stop(pid)


def test_a_python_service_is_stopped_and_started_again(tmp_path, fresh, monkeypatch):
    _cart(tmp_path / "carts", "t.py", "service.py", PY_SVC)
    ws = build_ws(tmp_path)
    since = L.next()
    pid = S.start_cart(ws, _shelf(ws, "t.py"), fresh)
    rec, door = _stop(ws, fresh)
    assert _shelf(ws, "t.py")["path"] in rec["svc"] and rec["keep"] == []
    assert fresh.procs[pid].state == S.EXITED
    s, started = _back(ws, rec, door, monkeypatch)
    again = s.find("t.py")
    assert again is not None and again.pid != pid and again.pid in started
    assert "start t.py" in _texts(since, again.pid)


def test_the_record_and_the_kept_grants_read_back():
    assert S.kept_of({"keep": [[5, "/c/a.moy", 0], ["x", 1, 2], [6, "/c/b.moy"]]}) == (
        (5, "/c/a.moy", 0),)
    assert S.kept_of({}) == () and S.kept_of(None) == ()


# -- the compiled services ----------------------------------------------------------


@pytest.fixture(scope="module")
def elf_built(tmp_path_factory):
    if native_build.cc() is None:
        pytest.skip("no C compiler")
    from tools import elf_cart
    dst = str(tmp_path_factory.mktemp("elfsvc") / "elf_svc.moy")
    elf_cart.build(os.path.join(ROOT, "tests", "fixtures", "elf", "elf_svc.moy"), dst,
                   ["host"], signed=False)
    return dst


@pytest.fixture(scope="module")
def wasi_built(tmp_path_factory):
    if native_build.cc() is None:
        pytest.skip("no C compiler")
    from runtime import moy_wasm, wasm_binding
    from tools import jet_cart, wasm_cart
    if not moy_wasm.available():
        pytest.skip("no host wasm binding: %s" % (wasm_binding.why_unavailable() or "?"))
    try:
        jet_cart.wasi_sdk(fetch=True)
    except Exception as exc:  # noqa: BLE001
        pytest.skip("no wasi-sdk: %s" % exc)
    dst = str(tmp_path_factory.mktemp("wasisvc") / "wasi_svc.moy")
    wasm_cart.build(os.path.join(ROOT, "tests", "fixtures", "wasm", "wasi_svc.moy"), dst)
    return dst


def _compiled_ws(tmp_path, built, name):
    from runtime.host_app import build_workstation
    carts = tmp_path / "carts"
    carts.mkdir()
    shutil.copytree(built, str(carts / name))
    return build_workstation(str(carts))


def _through_a_stop(ws, s, monkeypatch, cid, tier, noted, rearm, ticks, listed):
    """A compiled service started, a VM stop and back: it keeps its pid, a
    ping from a process on its own task is answered during the stop, a timer
    it sets again from its own timer's message (`rearm`, the message that
    starts it) keeps going off meanwhile (`ticks(texts, got)` counts them),
    and its notify is answered on its own task too (the kernel's queue,
    native/moy_kernel/moy_notes.h), its notification taken into the list
    by the console's first frame back where it holds `notifications`
    (`listed`)."""
    since = L.next()
    cart = _shelf(ws, cid)
    pid = S.start_cart(ws, cart, s)
    rt = ws.runtimes[tier]
    peer = L.spawn("peer")
    assert moy_evq.open(peer, cid, "", False) == moy_evq.OK
    assert moy_evq.listen(peer, "pong", True) == moy_evq.OK
    assert moy_evq.listen(peer, "noted", True) == moy_evq.OK
    assert moy_evq.listen(peer, "timed", True) == moy_evq.OK
    got = []

    def heard():
        m = moy_evq.take(peer)
        while m is not None:
            got.append(m[2])
            m = moy_evq.take(peer)
        return noted(_texts(since, pid), got)
    assert _polled(s, lambda: any(t in ("listening", "started") for t in _texts(since, pid)))
    assert moy_evq.send(peer, cid, rearm[0], rearm[1])[0] == 1
    assert _polled(s, lambda: s.tick() >= 0 and (heard() or ticks(_texts(since, pid), got) > 0))
    rec, door = _stop(ws, s)
    assert rec["keep"] == [[pid, cart["path"], 0]]
    assert moy_evq.send(peer, cid, "ping", "[3]")[0] == 1
    t0 = time.monotonic()
    while not (heard() or "pong" in got):
        assert time.monotonic() - t0 < 5, "a ping during the stop is answered"
        _during(10)
    n = ticks(_texts(since, pid), got)
    t0 = time.monotonic()
    while not (heard() or ticks(_texts(since, pid), got) >= n + 3):
        assert time.monotonic() - t0 < 5, "its timer, set again from its tick, runs on"
        _during(10)
    assert moy_evq.send(peer, cid, "note", '["x"]')[0] == 1
    t0 = time.monotonic()
    while not heard():
        assert time.monotonic() - t0 < 5, "its notify is answered on its own task"
        _during(10)
    assert rt.figures(pid) is not None, "it runs on"
    assert not [n for n in NOTES.list if n.pid == pid], "the console takes it at its frame"
    s2, started = _back(ws, rec, door, monkeypatch)
    q = s2.procs[pid]
    assert started[0] == pid and q.rt is rt and q.state == S.BACKGROUND
    NOTES.drain()
    assert [n.pid for n in NOTES.list if n.pid == pid] == ([pid] if listed else []), \
        "...and lists it under its permission"
    assert s2.stop(pid) and q.state == S.EXITED and q.code == 0, "|".join(_texts(since, pid))
    moy_evq.close(peer)
    return _texts(since, pid)


def test_an_elf_service_runs_on_through_a_vm_stop(tmp_path, elf_built, fresh, monkeypatch):
    ws = _compiled_ws(tmp_path, elf_built, "elf_svc.moy")
    if "elf" not in ws.runtimes:
        pytest.skip("no ELF tier on this host")
    texts = _through_a_stop(ws, fresh, monkeypatch, "elf.svc", "elf",
                            lambda texts, got: "noted" in got, ("rearm", "[]"),
                            lambda texts, got: got.count("timed"), True)
    assert "taken back elf.svc" in texts and "ping 3" in texts, "|".join(texts)


def test_a_wasi_service_runs_on_through_a_vm_stop(tmp_path, wasi_built, fresh, monkeypatch):
    ws = _compiled_ws(tmp_path, wasi_built, "wasi_svc.moy")
    if "wasm" not in ws.runtimes:
        pytest.skip("no wasm tier on this host")
    texts = _through_a_stop(ws, fresh, monkeypatch, "wasi.svc", "wasm",
                            lambda texts, got: "noted" in texts,
                            ("wake", '["rearm"]'),
                            lambda texts, got: texts.count("rearmed"), False)
    note = next(i for i, t in enumerate(texts) if t.startswith("note "))
    assert note < texts.index("taken back wasi.svc"), "its notify was answered during the stop"
    assert texts[note].startswith("note -1 "), "...DENIED: it holds no `notifications`"
    assert "stopped after 1 pings, ticking" in texts


def test_an_elf_and_a_wasi_service_message_each_other_and_log_through_a_vm_stop(
        tmp_path, elf_built, wasi_built, fresh, monkeypatch):
    """`send` and `log` are the kernel's on each program's own task
    (native/os_calls.json, how "here"): with the VM down, a WASI service's
    ping reaches an ELF service of another app that receives it, the ELF
    service's pong reaches a process of the WASI service's app, and each
    service's log lines are written meanwhile."""
    from runtime.host_app import build_workstation
    carts = tmp_path / "carts"
    carts.mkdir()
    for built, name, hears in ((elf_built, "elf_svc.moy", "ping"),
                               (wasi_built, "wasi_svc.moy", "pong")):
        shutil.copytree(built, str(carts / name))
        man_path = carts / name / "manifest.json"
        man = json.loads(man_path.read_text())
        man["moybyte"]["receives"] = [hears]
        man_path.write_text(json.dumps(man))
    ws = build_workstation(str(carts))
    if "elf" not in ws.runtimes or "wasm" not in ws.runtimes:
        pytest.skip("no ELF or wasm tier on this host")
    s = fresh
    since = L.next()
    elf = S.start_cart(ws, _shelf(ws, "elf.svc"), s)
    wasi = S.start_cart(ws, _shelf(ws, "wasi.svc"), s)
    peer = L.spawn("peer")
    assert moy_evq.open(peer, "wasi.svc", "pong", False) == moy_evq.OK
    assert moy_evq.listen(peer, "pong", True) == moy_evq.OK
    assert _polled(s, lambda: all(any(t in ("listening", "started") for t in _texts(since, p))
                                  for p in (elf, wasi)))
    rec, door = _stop(ws, s)
    assert sorted(k[0] for k in rec["keep"]) == sorted((elf, wasi))
    assert moy_evq.send(peer, "wasi.svc", "wake", '["pass","elf.svc"]')[0] == 1
    got = []
    t0 = time.monotonic()
    while not got:
        assert time.monotonic() - t0 < 5, "the ELF service's pong reaches the WASI app"
        _during(10)
        m = moy_evq.take(peer)
        if m is not None:
            got.append(m)
    assert got[0][1:3] == ("elf.svc", "pong") and got[0][3] == '["wasi"]', got
    assert "passed 1" in _texts(since, wasi), _texts(since, wasi)
    assert "ping 8" in _texts(since, elf), _texts(since, elf)
    s2, _started = _back(ws, rec, door, monkeypatch)
    for p in (elf, wasi):
        assert s2.stop(p) and s2.procs[p].code == 0
    moy_evq.close(peer)


def test_a_wasi_service_listens_and_its_alarm_rings_through_a_vm_stop(
        tmp_path, wasi_built, fresh, monkeypatch):
    """`on` and `at` are the kernel's on the program's own task
    (native/os_calls.json, how "here"): with the VM down, a WASI service
    listens on a name and hears it, puts a status item in the bar and sets its
    state (native/moy_kernel/moy_status.h), and an alarm it sets then rings,
    the screen's wake reaching the console's first frame back, whose bar
    shows the item; the service's end sweeps it. Without `alarms` its alarm
    is refused (DENIED, its errno EACCES)."""
    from runtime.status_items import ITEMS, PAUSED
    ws = _two_ws(tmp_path, [(wasi_built, "wasi_svc.moy",
                             {"permissions": ["alarms"], "receives": ["wake", "ring"]})])
    s = fresh
    since = L.next()
    pid = S.start_cart(ws, _shelf(ws, "wasi.svc"), s)
    peer = L.spawn("peer")
    assert moy_evq.open(peer, "t.peer", "", False) == moy_evq.OK
    assert _polled(s, lambda: "listening" in _texts(since, pid))
    woke = []
    monkeypatch.setattr(moybyte.WAKES, "woke", woke.append)
    rec, door = _stop(ws, s)
    assert moy_evq.send(peer, "wasi.svc", "wake", '["kernel"]')[0] == 1
    t0 = time.monotonic()
    while "at.kernel 1 errno 0" not in _texts(since, pid):
        assert time.monotonic() - t0 < 5, _texts(since, pid)
        _during(10)
    assert "on.ring 0 errno 0" in _texts(since, pid)
    assert any(t.startswith("status.kernel ") and t.endswith(" 0 errno 0")
               for t in _texts(since, pid)), _texts(since, pid)
    assert moy_evq.status_get(1) is not None or moy_evq.status_get(2) is not None
    assert moy_evq.send(peer, "wasi.svc", "ring", "[]")[0] == 1
    t0 = time.monotonic()
    while not any(t.startswith("moybyte.at from system") for t in _texts(since, pid)):
        assert time.monotonic() - t0 < 5, "its alarm rings during the stop: %r" % _texts(
            since, pid)
        _during(20)
    assert "rung" in _texts(since, pid)
    s2, _started = _back(ws, rec, door, monkeypatch)
    s2.tick()
    assert woke == [pid], "the alarm's screen wake reaches the console's next frame"
    assert [(it.pid, it.icon, it.state) for it in ITEMS.shown] == [(pid, "pulse", PAUSED)]
    assert s2.stop(pid) and s2.procs[pid].code == 0
    assert ITEMS.count() == 0, "its end sweeps its item"
    moy_evq.close(peer)


def test_a_compiled_program_stops_its_app_s_services_through_a_vm_stop(
        tmp_path, elf_built, wasi_built, fresh, monkeypatch):
    """`service_stop` is the kernel's where a kernel tier runs the service
    (native/os_calls.json, how "here"): with the VM down, a compiled
    program's stop hangs up its app's ELF, WASI and Lua service on its own
    task, each runs its own stop and ends, and `service_running` no longer
    finds it. The next VM's scheduler ends each as a stop asked (moy_evq.h,
    THE STOPS ASKED): exited 0, under a restart policy of "always" too,
    started again by none."""
    import moy_app
    carts = tmp_path / "carts"
    carts.mkdir()
    for built, name in ((elf_built, "elf_svc.moy"), (wasi_built, "wasi_svc.moy")):
        shutil.copytree(built, str(carts / name))
    _cart(carts, "t.tick", "service.lua", LUA_SVC)
    from runtime.host_app import build_workstation
    ws = build_workstation(str(carts))
    if not all(t in ws.runtimes for t in ("elf", "wasm")) or sched_lua.runtime() is None:
        pytest.skip("no ELF, wasm or Lua tier on this host")
    s = fresh
    since = L.next()
    lua = S.start_cart(ws, _shelf(ws, "t.tick"), s)
    elf = S.start_cart(ws, _shelf(ws, "elf.svc"), s)
    wasi = S.start_cart(ws, _shelf(ws, "wasi.svc"), s)
    for name in ("elf.svc", "wasi.svc", "t.tick"):
        s.set_policy(name, S.ALWAYS)
    assert _polled(s, lambda: all(any(t in ("listening", "started") for t in _texts(since, p))
                                  for p in (elf, wasi)))
    peer = L.spawn("peer")
    rec, door = _stop(ws, s)
    app = ws.app_abi
    here = moy_app._lib.moy_app_role_here
    here.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                     ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    here.restype = ctypes.c_int32
    stop = moy_app.table().index("moybyte.service_stop")
    running = moy_app.table().index("moybyte.service_running")
    for name, pid in (("elf.svc", elf), ("wasi.svc", wasi), ("t.tick", lua)):
        g = app.grant(name, [], run=True, owner=peer)
        assert here(app._p, g, running, None, 0, None, 0) == pid, name
        assert here(app._p, g, stop, None, 0, None, 0) == 1, name
        assert here(app._p, g, running, None, 0, None, 0) == -9, name    # NEEDS_VM
        assert here(app._p, g, stop, None, 0, None, 0) == -9, name
        app.end(g)
    t0 = time.monotonic()
    while not (any(t.startswith("stop ") for t in _texts(since, elf))
               and any(t.startswith("stopped after") for t in _texts(since, wasi))):
        assert time.monotonic() - t0 < 5, "each runs its own stop during the VM stop"
        _during(10, _lua_step)
    s2, _started = _back(ws, rec, door, monkeypatch)
    for p in (elf, wasi, lua):
        assert _polled(s2, lambda: s2.procs[p].state == S.EXITED), p
        assert s2.procs[p].code == 0, (p, _texts(since, p))
        assert "stop" in _texts(since, p), "its end is a stop asked"
    s2.tick()
    assert [(r.pid, r.name) for r in s2.services() if r.state != S.EXITED
            and r.name in ("elf.svc", "wasi.svc", "t.tick")] == [], \
        "a stop asked restarts nothing"


def test_a_compiled_program_s_alarm_needs_alarms(tmp_path, wasi_built, fresh):
    ws = _two_ws(tmp_path, [(wasi_built, "wasi_svc.moy", {"receives": ["wake"]})])
    since = L.next()
    pid = S.start_cart(ws, _shelf(ws, "wasi.svc"), fresh)
    peer = L.spawn("peer")
    assert moy_evq.open(peer, "t.peer", "", False) == moy_evq.OK
    assert _polled(fresh, lambda: "listening" in _texts(since, pid))
    assert moy_evq.send(peer, "wasi.svc", "wake", '["kernel"]')[0] == 1
    assert _polled(fresh, lambda: any(t.startswith("at.kernel") for t in _texts(since, pid)))
    said = next(t for t in _texts(since, pid) if t.startswith("at.kernel"))
    assert said.startswith("at.kernel 0 errno ") and not said.endswith(" 0"), said
    assert moy_evq.timers(pid) == 0
    assert fresh.stop(pid)
    moy_evq.close(peer)


def _two_ws(tmp_path, items):
    """A console over compiled service carts: (built, folder, what to set in
    its manifest's "moybyte") each."""
    from runtime.host_app import build_workstation
    carts = tmp_path / "carts"
    carts.mkdir()
    for built, name, sets in items:
        shutil.copytree(built, str(carts / name))
        man_path = carts / name / "manifest.json"
        man = json.loads(man_path.read_text())
        man["moybyte"].update(sets)
        man_path.write_text(json.dumps(man))
    ws = build_workstation(str(carts))
    if not all(t in ws.runtimes for t in ("elf", "wasm")):
        pytest.skip("no ELF or wasm tier on this host")
    return ws


@pytest.fixture
def pins():
    """The Waveshare P4's lease rows offered by the host's stand-in, its
    uart1 looped back in the buses' twin."""
    import sys
    from runtime import leases
    from runtime import moy_lease as N
    from runtime.host import bus_sim, lease_sim
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import board_config
    leases.stand_in(lease_sim, board_config.lease_spec(
        os.path.join(ROOT, "firmware", "esp32_p4_wifi6_touch_lcd_7b")))
    lease_sim.reset()
    bus_sim.reset()
    bus_sim.loopback(1, True)
    yield N
    for p in list(leases.LEASES.held):
        leases.LEASES.sweep(p)
    N.reset()
    leases.stand_in(None, None)


def test_compiled_services_hold_device_handles_through_a_vm_stop(
        tmp_path, elf_built, wasi_built, fresh, monkeypatch, pins):
    """The device handles the kernel owns (native/moy_kernel/moy_dev.h) are
    served on each program's own task: with the VM down, an ELF service
    drives a gpio handle's pin and reads it back, `service_running` finds
    each service by its app's id in its tier's table, and a WASI service reads
    the edges a pin made during the stop from its handle, whose reader the
    stop kept, writes a UART it opened before the stop and reads back its
    peer's bytes and its own (native/moy_kernel/moy_devbus.h's twin, looped
    back), and puts text on the clipboard (native/moy_kernel/moy_lock.h);
    each lease the kernel took is no VM's, and a service's end closes its
    handles."""
    import moy_app
    from runtime import moy_input
    from runtime.host import bus_sim
    N = pins
    perms = ["full_access", "lease:gpio"]
    ws = _two_ws(tmp_path, ((elf_built, "elf_svc.moy", {"permissions": perms}),
                            (wasi_built, "wasi_svc.moy",
                             {"permissions": ["lease:gpio", "lease:uart1", "clipboard"]})))
    s = fresh
    since = L.next()
    elf = S.start_cart(ws, _shelf(ws, "elf.svc"), s)
    wasi = S.start_cart(ws, _shelf(ws, "wasi.svc"), s)
    peer_e, peer_w = L.spawn("peer"), L.spawn("peer")
    assert moy_evq.open(peer_e, "elf.svc", "", False) == moy_evq.OK
    assert moy_evq.listen(peer_e, "pinned", True) == moy_evq.OK
    assert moy_evq.open(peer_w, "wasi.svc", "", False) == moy_evq.OK
    assert _polled(s, lambda: all(any(t in ("listening", "started") for t in _texts(since, p))
                                  for p in (elf, wasi)))
    assert moy_evq.send(peer_w, "wasi.svc", "wake", '["edges"]')[0] == 1
    assert _polled(s, lambda: "edges 0 errno 0" in _texts(since, wasi)), _texts(since, wasi)
    assert moy_evq.send(peer_w, "wasi.svc", "wake", '["uart"]')[0] == 1
    assert _polled(s, lambda: "uart 4 ping errno 0" in _texts(since, wasi)), _texts(since, wasi)
    assert N.held(N.VM) == 0, "the kernel's leases hold no VM stop off"
    rec, door = _stop(ws, s)
    moy_input._lib().moy_input_vm_stop()
    app = ws.app_abi
    row = moy_app.table().index("moybyte.service_running")
    here = moy_app._lib.moy_app_role_here
    here.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                     ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    here.restype = ctypes.c_int32
    for name, pid in (("elf.svc", elf), ("wasi.svc", wasi), ("none.svc", -9)):
        g = app.grant(name, [], run=True, owner=peer_e)
        assert here(app._p, g, row, None, 0, None, 0) == pid, name  # -9: NEEDS_VM
        app.end(g)
    N.sim_level(5, 1)
    N.sim_level(5, 0)
    bus_sim.feed(1, b"far")
    assert moy_evq.send(peer_w, "wasi.svc", "wake", '["read"]')[0] == 1
    assert moy_evq.send(peer_w, "wasi.svc", "wake", '["uart"]')[0] == 1
    assert moy_evq.send(peer_e, "elf.svc", "wake", '["pin"]')[0] == 1
    assert moy_evq.send(peer_w, "wasi.svc", "wake", '["clip"]')[0] == 1
    got = []
    t0 = time.monotonic()
    while not (got and "clip" in "|".join(_texts(since, wasi))):
        assert time.monotonic() - t0 < 5, (_texts(since, wasi), got)
        _during(10)
        m = moy_evq.take(peer_e)
        if m is not None:
            got.append(m)
    assert got[0][2:] == ("pinned", "[1,1,0]"), got
    assert "read 2 1 0 errno 0" in _texts(since, wasi), _texts(since, wasi)
    assert "uart 4 farping errno 0" in _texts(since, wasi), _texts(since, wasi)
    assert bus_sim.sent(1) == b"pingping"
    assert "clip 0 clipped errno 0" in _texts(since, wasi), _texts(since, wasi)
    assert N.held() == 2, "the WASI service's pin and UART, the ELF one's closed"
    s2, _started = _back(ws, rec, door, monkeypatch)
    for p in (elf, wasi):
        assert s2.stop(p)
    assert N.held() == 0, "its end closed its handle"
    moy_evq.close(peer_e)
    moy_evq.close(peer_w)


def test_a_wasi_service_reads_lora_and_the_mic_through_a_vm_stop(
        tmp_path, wasi_built, fresh, monkeypatch, pins):
    """The device APIs the kernel's handle table owns (native/moy_kernel/
    moy_dev.h's lora and mic) answer on the program's own task: a WASI
    service opens the radio and the microphone before the stop, the VM's end
    (moy_lease_vm_stop) keeps both its devices, and with the VM down it reads
    a packet heard during the stop and the samples the
    microphone pushed; its end lets both go."""
    from runtime import moy_lora, moy_mic
    from runtime.host import lora_sim, mic_sim
    N = pins
    lora_sim.install()
    mic_sim.install(22050)
    try:
        ws = _two_ws(tmp_path, ((wasi_built, "wasi_svc.moy",
                                 {"permissions": ["lora", "mic"]}),))
        s = fresh
        since = L.next()
        wasi = S.start_cart(ws, _shelf(ws, "wasi.svc"), s)
        peer = L.spawn("peer")
        assert moy_evq.open(peer, "wasi.svc", "", False) == moy_evq.OK
        assert _polled(s, lambda: any(t in ("listening", "started") for t in _texts(since, wasi)))
        assert moy_evq.send(peer, "wasi.svc", "wake", '["radio"]')[0] == 1
        assert _polled(s, lambda: "radio 0  mic 0 errno 0" in _texts(since, wasi)), \
            _texts(since, wasi)
        assert moy_lora.owner() == wasi and moy_mic.owner() == wasi
        rec, door = _stop(ws, s)
        assert N.vm_stop() == 0, "a handle's devices are not the VM's"
        assert moy_lora.owner() == wasi and moy_mic.owner() == wasi
        assert lora_sim.air(b"ping", 868100000, 7, rssi=-97, snr=-26)
        moy_lora.step(0)
        mic_sim.push([1, -2, 3])
        assert moy_evq.send(peer, "wasi.svc", "wake", '["radio"]')[0] == 1
        t0 = time.monotonic()
        while "radio 4 ping mic 6 errno 0" not in _texts(since, wasi):
            assert time.monotonic() - t0 < 5, _texts(since, wasi)
            _during(10)
        s2, _started = _back(ws, rec, door, monkeypatch)
        assert s2.stop(wasi)
        assert moy_lora.owner() == 0 and moy_mic.owner() == 0, "its end let both go"
        moy_evq.close(peer)
    finally:
        mic_sim.remove()
        lora_sim.remove()


def _files_services(tmp_path, elf_built, wasi_built):
    """A console whose shelf holds the ELF and the WASI service, granted files
    and prefs, each hearing its files round's message."""
    from runtime.host_app import build_workstation
    carts = tmp_path / "carts"
    carts.mkdir()
    for built, name, perms, hears in (
            (elf_built, "elf_svc.moy", ["full_access", "files", "prefs"], "files"),
            (wasi_built, "wasi_svc.moy", ["files", "prefs"], "wake")):
        shutil.copytree(built, str(carts / name))
        man_path = carts / name / "manifest.json"
        man = json.loads(man_path.read_text())
        man["moybyte"]["permissions"] = perms
        man["moybyte"]["receives"] = [hears]
        man_path.write_text(json.dumps(man))
    ws = build_workstation(str(carts))
    if "elf" not in ws.runtimes or "wasm" not in ws.runtimes:
        pytest.skip("no ELF or wasm tier on this host")
    return carts, ws


def test_an_elf_and_a_wasi_service_work_files_and_prefs_on_their_own_tasks_through_a_vm_stop(
        tmp_path, elf_built, wasi_built, fresh, monkeypatch):
    """`files.*` and `prefs.*` run on each program's own task (native/os_calls.json,
    how "here", under the store's lock): with the VM down and nothing serving
    the hops, an ELF and a WASI service each save, load back, rename, load
    again and list documents and set a pref. Once the VM is back the documents
    read back from the store, and the console's next frame saves both prefs,
    each into its app's own prefs file."""
    from runtime.carts.moy_docs import load_prefs, parse_settings
    rounds = 6
    carts, ws = _files_services(tmp_path, elf_built, wasi_built)
    s = fresh
    since = L.next()
    elf = S.start_cart(ws, _shelf(ws, "elf.svc"), s)
    wasi = S.start_cart(ws, _shelf(ws, "wasi.svc"), s)
    peer = L.spawn("peer")
    assert moy_evq.open(peer, "t.peer", "", False) == moy_evq.OK
    assert _polled(s, lambda: all(any(t in ("listening", "started") for t in _texts(since, p))
                                  for p in (elf, wasi)))
    rec, door = _stop(ws, s)
    assert moy_evq.send(peer, "elf.svc", "files", "[%d]" % rounds)[0] == 1
    assert moy_evq.send(peer, "wasi.svc", "wake", '["files",%d]' % rounds)[0] == 1

    def said(pid):
        return [t for t in _texts(since, pid) if t.startswith("files ")]
    t0 = time.monotonic()
    while not (said(elf) and said(wasi)):
        assert time.monotonic() - t0 < 20, "a files round runs with nothing serving the hops: %r" % (
            _texts(since, elf) + _texts(since, wasi))
        time.sleep(0.01)
    for pid in (elf, wasi):
        ok, listed = (int(x) for x in said(pid)[0].split()[1:])
        assert ok == rounds and listed >= rounds, _texts(since, pid)
    s2, _started = _back(ws, rec, door, monkeypatch)
    bodies = {}
    for dirpath, _dirs, names in os.walk(str(tmp_path)):
        for n in names:
            if n.startswith(("elf_r", "wasi_r")):
                with open(os.path.join(dirpath, n)) as fh:
                    bodies[n.rsplit(".", 1)[0]] = fh.read()
    for tier in ("elf", "wasi"):
        for i in range(rounds):
            assert bodies.get("%s_r%d" % (tier, i)) == "%s body %d" % (tier, i), sorted(bodies)
    ws.app_abi.files_end_all()
    kept = {}
    for _ns, text in load_prefs(str(carts)):
        kept.update(parse_settings(text))
    for tier in ("elf", "wasi"):
        assert kept.get(tier) == rounds - 1, kept
    for p in (elf, wasi):
        assert s2.stop(p) and s2.procs[p].code == 0
    moy_evq.close(peer)


def test_a_wake_waiting_on_the_store_s_lock_is_not_struck(tmp_path, elf_built, wasi_built, fresh):
    """A row answered here spends the console's time, not its wake's
    (native/moy_elf/moy_os.c's THE WATCHDOG, moy_wasi_watch): with the store's
    lock held past three abort budgets, an ELF and a WASI service's files
    rounds wait on it and are not struck; each round completes once it is
    let go."""
    import ctypes
    from runtime.host import host_native
    lib = ctypes.CDLL(host_native.build())
    _carts, ws = _files_services(tmp_path, elf_built, wasi_built)
    s = fresh
    since = L.next()
    elf = S.start_cart(ws, _shelf(ws, "elf.svc"), s)
    wasi = S.start_cart(ws, _shelf(ws, "wasi.svc"), s)
    peer = L.spawn("peer")
    assert moy_evq.open(peer, "t.peer", "", False) == moy_evq.OK
    assert _polled(s, lambda: all(any(t in ("listening", "started") for t in _texts(since, p))
                                  for p in (elf, wasi)))
    hold = 3.5 * sched_python.MOY_BG_ABORT_US / 1e6
    lib.moy_store_lock()
    try:
        assert moy_evq.send(peer, "elf.svc", "files", "[1]")[0] == 1
        assert moy_evq.send(peer, "wasi.svc", "wake", '["files",1]')[0] == 1
        t0 = time.monotonic()
        while time.monotonic() - t0 < hold:
            s.poll()
            time.sleep(0.01)
        for pid in (elf, wasi):
            assert not any(t.startswith("files ") for t in _texts(since, pid)), "the lock was not held"
    finally:
        lib.moy_store_unlock()
    assert _polled(s, lambda: all(any(t.startswith("files ") for t in _texts(since, p))
                                  for p in (elf, wasi)), 10)
    for pid in (elf, wasi):
        texts = _texts(since, pid)
        assert "files 1 1" in texts, texts
        assert not any(t.startswith(("strike", "killed")) for t in texts), texts
        assert s.procs[pid].state == S.BACKGROUND
    for pid in (elf, wasi):
        assert s.stop(pid)
    moy_evq.close(peer)


def test_a_program_s_prefs_and_the_console_s_settings_writes_interleave_and_both_survive(
        tmp_path, wasi_built, fresh):
    """A WASI service sets its pref on its own task (prefs.set, how "here")
    while the console's Python writes system/settings over and over: the
    settings lock keeps the rows whole, the pref written off the VM's task is
    saved by the console's next frame into the app's own prefs file, and the
    two files hold the last values."""
    from runtime.carts.moy_docs import load_prefs, parse_settings, system_store_path
    from runtime.host_app import build_workstation
    rounds = 40
    carts = tmp_path / "carts"
    carts.mkdir()
    shutil.copytree(wasi_built, str(carts / "wasi_svc.moy"))
    man_path = carts / "wasi_svc.moy" / "manifest.json"
    man = json.loads(man_path.read_text())
    man["moybyte"]["permissions"] = ["files", "prefs"]
    man["moybyte"]["receives"] = ["wake"]
    man_path.write_text(json.dumps(man))
    ws = build_workstation(str(carts))
    if "wasm" not in ws.runtimes:
        pytest.skip("no wasm tier on this host")
    s = fresh
    since = L.next()
    wasi = S.start_cart(ws, _shelf(ws, "wasi.svc"), s)
    peer = L.spawn("peer")
    assert moy_evq.open(peer, "t.peer", "", False) == moy_evq.OK
    assert _polled(s, lambda: "listening" in _texts(since, wasi))
    assert moy_evq.send(peer, "wasi.svc", "wake", '["files",%d]' % rounds)[0] == 1
    n = 0
    t0 = time.monotonic()
    while not any(t.startswith("files ") for t in _texts(since, wasi)):
        assert time.monotonic() - t0 < 20, _texts(since, wasi)
        ws.system.set("t_console", n)
        ws.app_abi.files_end_all()
        n += 1
    ws.system.set("t_console", n)
    ws.app_abi.files_end_all()
    assert "files %d %d" % (rounds, rounds) in _texts(since, wasi), _texts(since, wasi)
    assert n > 0
    with open(system_store_path(str(carts))) as fh:
        rows = dict(line.split(" = ", 1) for line in fh.read().splitlines() if " = " in line)
    assert rows["t_console"] == str(n), rows
    assert not [k for k in rows if k.endswith("_wasi")], rows
    kept = [parse_settings(text).get("wasi") for _ns, text in load_prefs(str(carts))]
    assert [v for v in kept if v is not None] == [rounds - 1], kept
    assert s.stop(wasi)
    moy_evq.close(peer)


# -- on the VM a board runs ---------------------------------------------------------

VM_STOP = """
import moycore, moy_evq, time
src = '''
n = 0
moybyte.every(5, function() n = n + 1 end)
moybyte.on("count", function(who) moybyte.send(who, "counted", n) end)
moybyte.on("ask", function() moybyte.exit(day()) end)
'''
h = moycore.svc_start(9, "t.tick", src, '[{}, ["day"]]')
print(moy_evq.open(8, "t.tick", "", False), moy_evq.listen(8, "counted", True))
moy_evq.vm(False)
rc, tid = moy_evq.timer(8, 0)
print(moy_evq.vm(), rc, 0 < tid <= 0x3FFFFFFF, moy_evq.timers(8))
moy_evq.timers_run()
m = moy_evq.take(8)
print(m[2], m[3] == "[%d]" % tid, moy_evq.timers(8))
for t in range(0, 50, 5):
    time.sleep_ms(6)
    moycore.svc_step()
print(moy_evq.send(8, "t.tick", "count", "[]")[0])
moycore.svc_step()
m = moy_evq.take(8)
print(m[2], int(m[3][1:-1]) >= 9)
import moy_app
a = moy_app.kernel(False)
g = a.grant("t.tick", [], run=True, owner=8)
print(a.role(g, moy_app.table().index("moybyte.service_running"), b"", 0)[0])
a.end(g)
moy_evq.send(8, "t.tick", "ask", "[]")
moycore.svc_step()
t = moy_evq.next_call()
moycore.svc_step()
print(t[1:], moycore.svc_info(h)[:2])
moy_evq.vm(True)
moy_evq.answer(t[0], "7")
moycore.svc_step()
print(moycore.svc_info(h)[:2], moy_evq.vm())
moycore.svc_reap(h)
"""


def test_on_the_vm_a_board_runs_a_lua_service_and_a_timer_run_on_with_no_vm(tmp_path):
    """The board's bindings with the VM down (moy_evq.vm): a kernel timer
    posts, a Lua service steps and answers a message, the kernel finds it by
    its app's id (`service_running`), and its console call waits, answered
    once the VM is up."""
    import subprocess
    from unix_mp import require_unix_mp
    exe = require_unix_mp("moycore", why="the services on the VM a board runs, with no VM")
    script = tmp_path / "stop.py"
    script.write_text(VM_STOP)
    done = subprocess.run([str(exe), str(script)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.splitlines() == [
        "0 0", "False 0 True 1", "moybyte.timer True 0", "1", "counted True", "9",
        "(9, 'day', '[]') (2, 0)", "(4, 7) True"], done.stdout


def test_a_soft_reset_ends_an_elf_service_with_its_exit_logged(tmp_path, elf_built, fresh):
    """A soft reset has no record to take a service back by, so the kernel
    stops each ELF service as a stop would (moy_os_services_end), its exit
    logged, nothing left running for the next VM."""
    from runtime import elf_binding
    ws = _compiled_ws(tmp_path, elf_built, "elf_svc.moy")
    if "elf" not in ws.runtimes:
        pytest.skip("no ELF tier on this host")
    since = L.next()
    pid = S.start_cart(ws, _shelf(ws, "elf.svc"), fresh)
    rt = ws.runtimes["elf"]
    assert _polled(fresh, lambda: "started" in _texts(since, pid))
    assert elf_binding.services_end() == 1
    assert rt.figures(pid) is None
    assert "exit 0 (a soft reset)" in _texts(since, pid)
    assert elf_binding.services_end() == 0
