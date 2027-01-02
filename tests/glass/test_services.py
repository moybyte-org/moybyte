# Map (grep -n a name to jump there):
#   the_shell_answers_with_the_vm_down            the shell while a VM-off game plays
#   the_event_rings_keep_their_records            the kernel's event rings
#   the_scheduler_stops_a_runaway_service         a service that never yields
#   a_lua_service_runs_on_a_task_of_its_own       Lua services, their timers and an app's every-tick
#   an_alarm_wakes_the_screen_and_at_logs         `at` and the alarms
#   alarm_service                                 an alarm of a Lua service
#   rang                                          when it went off
#   a_gpio_lease_loses_no_tap                     a pin's lease under a burst
#   a_lease_runs_a_driver_and_a_crash_leaves_it_safe  a leased driver
#   stale_handle_is_refused_loudly                a handle that outlived its thing
#   a_service_that_faults_the_board_is_turned_off  the crash guard: two crashes, then off
#   the_console_starts_in_the_app_picked          Settings' "Start in", and the ways out of it
#   an_updated_app_s_service_comes_back           an update under a running service
"""Services and the scheduler, the kernel's leases and handles: the shell
with the VM down, the event rings, a runaway service, Lua services and an
app's every-tick beside Python's, an alarm, a GPIO lease and a leased
driver, and a stale handle."""

import sys


import glass
from glass import check, needs
from on_glass import (RESCAN, ROOT, cart_up, _desk_back, _line_since, _push_folder, _said_since,
                      _sh, push_fixture, wasm_build)


def an_alarm_wakes_the_screen_and_at_logs(board):
    """docs/os_2026-11/between_apps.md section 3 on glass: `at` runs its line
    as a process (`at`) whose output is in the OS log, and an alarm that
    wakes (`moybyte.at`'s, made here as the registry's) lights the screen from the idle ladder's sleep, the BLANK
    rung `power off` takes, with nothing said on the line meanwhile (any
    serial word is input and would wake it): the log then says the alarm
    woke it, after the job ran. Both alarms are on the wall clock as it
    reads, synced or not."""
    st, out = _sh(board, "at now + 4 seconds echo on-glass-at")
    assert st == 0 and out and out[0].startswith("job "), out
    line = board.cmd('py __import__("moybyte").WAKES.alarm(__import__("wallclock").now() + 6, '
                     'lambda: None) and 1', wait_for="PY ")
    assert line is not None and line.startswith("PY "), line
    seq = board.pyval('__import__("moy_log").next()', strict=True)
    board.cmd("power off", wait_for="REMOTE power")
    board.drain(9.0)                       # say nothing: the alarms are the stimulus
    try:
        n0 = len(board.lines)
        end = board.cmd("log info +%d" % seq, wait_for="LOG end")
        assert end is not None, board.lines[n0:]
        got = [l for l in board.lines[n0:] if l.startswith("LOG ")]
        ran = [i for i, l in enumerate(got) if " at/" in l and "on-glass-at" in l]
        woke = [i for i, l in enumerate(got) if "an alarm woke the screen" in l]
        assert len(ran) == 2 and any(" at/" in l and "exit 0" in l for l in got), got
        assert woke and woke[0] > ran[-1], got
        assert board.state()["psave"][0] is False
    finally:
        board.cmd("power on", wait_for="REMOTE power")


RINGS = ("local at = moybyte.clock() + %d\n"
         "moybyte.at(at, function() moybyte.log(moybyte.INFO, '%s rang ' .. moybyte.clock() - at) end)\n")


def alarm_service(board, name, secs):
    """A Lua service that sets an alarm `secs` on and logs when it went off."""
    board.pyexec("import scheduler as S, moy_log\n"
                 "ws._aq = moy_log.next()\n"
                 "ws._ap = S.SCHED.start({'id': 't.alarm', 'title': 'alarm', 'runtime': 'lua', "
                 "'src': %r, 'permissions': ['alarms']})" % (RINGS % (secs, name)), strict=True)
    return board.pyval("ws._aq", strict=True)


def rang(board, name, since, seconds):
    """The seconds past its time `name`'s alarm went off, None where it did not in `seconds`."""
    import time
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = board.pyval("[r[4] for r in __import__('moy_log').read(%d, 2000) if r[4].startswith('%s rang ')]"
                          % (since, name), strict=True)
        if got:
            return int(got[0].split()[-1])
        board.drain(0.5)
    return None


def the_shell_answers_with_the_vm_down(board, title="Doom"):
    """docs/os_2026-11.md P3.1's check: with the VM stopped for a compiled
    run, `ps`, `log` and `kill` answer over the serial face from the kernel
    -- the console stopped, the run in front its own row -- the console's
    commands say "needs the console", and `kill` of the run ends it and the
    VM comes back."""
    line = board.cmd("vmstop force", wait_for="REMOTE vmstop")
    assert line is not None and "force" in line, line
    try:
        at = len(board.lines)
        board.ser.write(("run %s\r\n" % title.lower()).encode())
        board.ser.flush()
        line, at = _line_since(board, at, "STOP 1/1 down", 60)
        assert line is not None, "the VM never stopped"
        assert _said_since(board, at, "STOP running", 60), "the run never started"
        st, ps = _sh(board, "ps")
        rows = [r.split() for r in ps[1:]]
        assert st == 0 and ["1", "0", "shell", "stopped", "console"] in rows, ps
        run = [r for r in rows if r[2] == "app" and r[3] == "running"]
        assert len(run) == 1, ps
        pid = run[0][0]
        st, log = _sh(board, "log %s" % run[0][4])
        assert st == 0, log
        st, out = _sh(board, "perm list")
        assert st == 1 and out == ["perm: needs the console"], out
        at = len(board.lines)
        assert _sh(board, "kill %s" % pid, retry=False)[0] == 0
        assert _said_since(board, at, "STOP 1/1 ended", 30), "kill did not end the run"
        _desk_back(board)
        st, ps = _sh(board, "ps")
        assert ["1", "0", "shell", "running", "shell"] in [r.split()[:5] for r in ps[1:]], ps
    finally:
        board.cmd("vmstop need", wait_for="REMOTE vmstop")


def the_event_rings_keep_their_records(board):
    """The input table's event rings (native/moy_input/moy_event.h) in the
    real C on glass: the touch source's ring is POLL and in PSRAM (no internal
    cost), a reader that keeps up with a writer passing the ring's depth many
    times over loses nothing, a burst past the depth drops the oldest and the
    reader reads the gap as one LOST record, and reading allocates nothing.
    The records are posted on the `local` source, whose latch they leave
    alone. The read span stores no name the snippets' shared namespace
    (`ws._g`) lacks: a first store can grow that dict, which counts."""
    board.pyexec("import array, gc, moy_input as I\n"
                 "t = ws.input\n"
                 "s = t.source('local')\n"
                 "dbase = s.ring()[2]\n"
                 "ws._er = t.reader(1 << I.EV_EDGE)\n"
                 "ws._eb = array.array('i', [0] * (I.EV_FIELDS * 64))\n"
                 "kept = 0\n"
                 "for f in range(40):\n"
                 "    for i in range(24):\n"
                 "        s.post(I.EV_EDGE, i, 0, f)\n"
                 "    kept += t.events(ws._eb, ws._er)\n"
                 "d0 = s.ring()[2] - dbase\n"
                 "for i in range(100):\n"
                 "    s.post(I.EV_EDGE, i, 0, 1)\n"
                 "n = t.events(ws._eb, ws._er)\n"
                 "first = (ws._eb[I.EV_KIND], ws._eb[I.EV_B], ws._eb[I.EV_FIELDS + I.EV_A])\n"
                 "m0 = m1 = 0\n"
                 "gc.collect()\n"
                 "m0 = gc.mem_alloc()\n"
                 "for i in range(100):\n"
                 "    t.events(ws._eb, ws._er)\n"
                 "m1 = gc.mem_alloc()\n"
                 "t.reader_free(ws._er)\n"
                 "ws._eq = (kept, d0, n, first, m1 - m0, s.ring()[2] - dbase - d0, s.ring(), "
                 "t.source('touch').ring()[3:5], I.EV_LOST)",
                 strict=True)
    kept, d0, n, first, alloc, drops, ring, touch, lost = board.pyval("ws._eq", strict=True)
    depth, _count, _drops, prov, internal, _src = ring
    assert kept == 40 * 24 and d0 == 0, (kept, d0)
    assert n == depth + 1 and first == (lost, 100 - depth, 100 - depth), (n, first, depth)
    assert drops == 100 - depth, (drops, ring)
    assert (prov, internal) == (2, False), ring
    assert touch == (2, False), touch
    assert alloc == 0, alloc


# A test's services ended and its rows forgotten, then the scheduler given
# back as the console's first frame leaves it (`scheduler.boot`): attached to
# the console, its autostart services running. `reset` alone leaves it
# detached (`SCHED.ws` None), which no console that booted is, and the
# removal's own lookups of the console (`pkg.removed`) fail on it.
SCHED_BACK = "S.SCHED.reset()\nS.boot(ws)"


def the_scheduler_stops_a_runaway_service(board):
    """The cooperative scheduler (runtime/system/scheduler.py) over the real
    guard (native/moy_kernel/modmoy_guard.c) on glass: a service whose
    callback never returns is aborted by the guard's timer each time it runs,
    each abort a strike, and the third suspends it while the desk keeps
    drawing; its stop that never returns is killed. The limits are shortened
    for the test and put back."""
    import time
    board.pyexec("import scheduler as S, sched_proc as P, sched_python as Y, moy_guard\n"
                 "ws._sq = (Y.MOY_BG_ABORT_US, P.MOY_SERVICE_STOP_MS)\n"
                 "Y.MOY_BG_ABORT_US = 50000\n"
                 "SRC = 'import moybyte\\n"
                 "def spin():\\n    while True:\\n        pass\\n"
                 "def moy_start():\\n    moybyte.every(200, spin)\\n"
                 "def moy_stop():\\n    spin()\\n'\n"
                 "ws._sa = moy_guard.stats()[1]\n"
                 "ws._sp = S.SCHED.start({'id': 't.runaway', 'title': 'runaway', "
                 "'src': SRC, 'permissions': []})\n"
                 "ws._sf = ws.frame_state.frames_drawn",
                 strict=True)
    try:
        time.sleep(2.5)
        board.pyexec("import scheduler as S, sched_proc as P, moy_guard\n"
                     "p = S.SCHED.procs[ws._sp]\n"
                     "ws._sq2 = (p.strikes, p.state, moy_guard.can_abort())\n"
                     "P.MOY_SERVICE_STOP_MS = 100\n"
                     "S.SCHED.stop(ws._sp)\n"
                     "ws._sq2 = ws._sq2 + (moy_guard.stats()[1] - ws._sa, p.code, "
                     "S.SCHED.wakes.count(ws._sp))",
                     strict=True)
        strikes, state, can, aborts, code, left = board.pyval("ws._sq2", strict=True)
        assert can is True
        assert (strikes, state) == (3, "suspended"), (strikes, state, aborts)
        assert aborts == 4, aborts             # three in its wakes, one in its stop
        assert (code, left) == (137, 0), (code, left)
        line = board.cmd("state", wait_for="STATE ")
        assert line is not None, "the desk did not answer after the aborts"
    finally:
        board.pyexec("import scheduler as S, sched_proc as P, sched_python as Y\n"
                     "Y.MOY_BG_ABORT_US, P.MOY_SERVICE_STOP_MS = ws._sq\n" + SCHED_BACK,
                     strict=True)


def a_lua_service_runs_on_a_task_of_its_own(board):
    """A Lua service on glass (native/moycore/moycore_svc.h, WHERE IT RUNS):
    on its own task on every console board (the S3s' stack in PSRAM), its
    timer firing there while the desk draws, and its stop reaped into exit
    0."""
    import time
    board.pyexec("import scheduler as S, moycore\n"
                 "SRC = 'n = 0\\nfunction moy_start() moybyte.every(20, "
                 "function() n = n + 1 end) end\\n'\n"
                 "ws._lt = moycore.svc_tasks()\n"
                 "ws._lp = S.SCHED.start({'id': 't.lua_svc', 'title': 'lua svc', "
                 "'runtime': 'lua', 'src': SRC, 'permissions': []})",
                 strict=True)
    try:
        time.sleep(1.0)
        tasks, pid = board.pyval("(ws._lt, ws._lp)", strict=True)
        assert tasks is True and pid is not None, (tasks, pid)
        state, cpu = board.pyval(           # its figures read as the accounting reads them
            "(lambda S: S.SCHED.figures() or (lambda p: (p.state, p.cost_us))"
            "(S.SCHED.procs[ws._lp]))(__import__('scheduler'))",
            strict=True)
        assert state == "background", state
        assert cpu > 0, cpu                    # its timer ran on its task
        board.pyexec("import scheduler as S\nS.SCHED.stop(ws._lp)", strict=True)
        deadline = time.time() + 5
        while time.time() < deadline:
            state, code = board.pyval(
                "(lambda p: (p.state, p.code))(__import__('scheduler').SCHED.procs[ws._lp])",
                strict=True)
            if state == "exited":
                break
            time.sleep(0.2)
        assert (state, code) == ("exited", 0), (state, code)
        assert board.cmd("state", wait_for="STATE ") is not None
    finally:
        board.pyexec("import scheduler as S\n"
                     "p = S.SCHED.procs.get(ws._lp)\n"
                     "if p is not None and p.state != 'exited':\n"
                     "    S.SCHED.stop(ws._lp)",
                     strict=True)


def a_lua_service_s_timers_run_through_a_vm_stop(board, title, seconds=3.0):
    """One timer scheduler on glass (native/moy_kernel/moy_evq.h, TIMERS): a
    Lua service's `every` is the kernel's timer, run by the service's own
    task, so through a run's VM stop (`vmstop force` and the compiled cart
    `title`, native/moy_play/moy_play_stop.c) it goes on firing with no VM to
    serve it. Each tick logs its count under the service's pid (the OS log is
    the kernel's): one state counts on, never restarted, and no gap in the
    ticks is near the stop's length. The service has no cart, so the resume
    record does not name it and the console after the stop adopts it here.
    Only a run's stop keeps such a service: a kstop stop or a soft reset ends
    it (moy_kernel.c), since no console wrote a record of it."""
    import time
    board.pyexec("import scheduler as S, moy_log\n"
                 "SRC = 'n = 0\\nmoybyte.every(100, function() n = n + 1; "
                 "moybyte.log(moybyte.INFO, \"kept \" .. n); "
                 "if n >= 1200 then moybyte.exit(0) end end)\\n'\n"
                 "ws._kq = moy_log.next()\n"
                 "ws._kp = S.SCHED.start({'id': 't.keep', 'title': 'keep', "
                 "'runtime': 'lua', 'src': SRC, 'permissions': []})\n"
                 "ws._kh = S.SCHED.procs[ws._kp].native",
                 strict=True)
    seq, pid, h = board.pyval("(ws._kq, ws._kp, ws._kh)", strict=True)
    assert pid is not None and h, (pid, h)
    time.sleep(1.0)
    line = board.cmd("vmstop force", wait_for="REMOTE vmstop")
    assert line is not None and "force" in line, line
    try:
        # Written raw and waited for by the stop's own line: the stop can
        # print in the same burst as the run's echo, which `cmd` reads past.
        at = len(board.lines)
        board.ser.write(("run %s\r\n" % title.lower()).encode())
        board.ser.flush()
        line, at = _line_since(board, at, "STOP 1/1 down", 60)
        assert line is not None, "the VM never stopped"
        assert _said_since(board, at, "STOP running", 60), "the run never started"
        time.sleep(seconds)
        at = len(board.lines)
        board.cmd("end", wait_for="REMOTE end")
        assert _said_since(board, at, "STOP 1/1 ended", 30), "the run never ended"
        _desk_back(board)
    finally:
        board.cmd("vmstop need", wait_for="REMOTE vmstop")
    ticks = board.pyval(
        "[(r[1], r[4]) for r in __import__('moy_log').read(%d, 2000) "
        "if r[3] == %d and r[4].startswith('kept ')]" % (seq, pid), strict=True)
    board.pyexec("import scheduler as S\n"
                 "S.SCHED.adopt(%d, 't.keep', native=%d)\n"
                 "S.SCHED.stop(%d)" % (pid, h, pid), strict=True)
    ns = [int(t.split()[1]) for _, t in ticks]
    assert len(ns) > 10 * (seconds + 1), ns
    assert ns == list(range(ns[0], ns[0] + len(ns))), ns      # one state, counting on
    gap = max(b[0] - a[0] for a, b in zip(ticks, ticks[1:])) / 1e6
    print("\nKEPT TIMERS %d ticks through the stop, the longest gap %.2fs" % (len(ns), gap))
    assert gap < 1.0, "the timer stopped for %.1fs" % gap


def a_lua_app_s_every_runs_beside_a_python_app_s(board, title="Brick Siege Lua",
                                                 seconds=2.0):
    """One timer scheduler on glass (native/moy_kernel/moy_evq.h, TIMERS): a
    Lua run's `moybyte.every` (native/moycore/moycore_moybyte.h, served as
    each of the run's frames starts, wherever the frame runs) and a Python
    process's `every` are both rows of the kernel's table, and both go off
    while the run plays. Brick Siege Lua is a test fixture, pushed for the
    check (`push_fixture`)."""
    push_fixture(board, title)
    _lua_every_beside_python(board, title, seconds)


def _lua_every_beside_python(board, title, seconds):
    line = board.cmd("run %s" % title.lower(), wait_for="REMOTE run", timeout=60)
    assert line is not None and "no cart match" not in line, line
    try:
        assert cart_up(board, title).get("cart") == title
        board.pyexec("import scheduler as S, moy_evq\n"
                     "SRC = 'import moybyte\\nn = [0]\\ndef tick():\\n    n[0] += 1\\n"
                     "moybyte.every(30, tick)\\n'\n"
                     "ws._ep = S.SCHED.start({'id': 't.py_every', 'title': 'py every', "
                     "'src': SRC, 'permissions': []})\n"
                     "ws._en = S.SCHED.procs[ws._ep].ns\n"
                     "ws._ee = ws.run.player.lua.exec('N = 0\\nmoybyte.every(30, "
                     "function() N = N + 1 end)', 'probe')\n"
                     "ws._et = (moy_evq.timers(ws.run.player.pid), moy_evq.timers(ws._ep))",
                     strict=True)
        err, timers = board.pyval("(ws._ee, ws._et)", strict=True)
        assert err is None and timers == (1, 1), (err, timers)
        board.drain(seconds)
        n_lua, n_py = board.pyval("(ws.run.player.lua.get_global('N'), ws._en['n'][0])",
                                  strict=True)
    finally:
        board.pyexec("import scheduler as S\n"
                     "p = S.SCHED.procs.get(getattr(ws, '_ep', 0))\n"
                     "if p is not None and p.state != 'exited':\n"
                     "    S.SCHED.stop(ws._ep)")
        board.leave_cart()
    print("\nONE SCHEDULER %s: Lua every %d, Python every %d in %.0fs"
          % (title, n_lua, n_py, seconds))
    assert n_lua >= 10 * seconds and n_py >= 10 * seconds, (n_lua, n_py)


def lease_pin(board_dir):
    """A pin of the board's `lease` row (board.toml [hardware]): free, so a
    test may drive it. Never GPIO54, which MicroPython's port treats as input
    only (a leased `Pin` there refuses OUT, `pin can only be input`)."""
    sys.path.insert(0, str(ROOT / "tools"))
    import board_config
    rows = board_config.hardware(str(ROOT / "firmware" / board_dir))[2]
    return max(p for r in rows if r["class"] == "lease" for p in r["pins"] if p < 54)


LOST_TAP = """\
import array, gc, time, moy_input as I
t = I.kernel()
def burst(depth, n, period):
    e = I.edge(PIN, depth, True)
    r = t.reader(1 << I.EV_EDGE)
    b = array.array('i', [0] * (I.EV_FIELDS * (n + 8)))
    junk = [bytearray(48) for _ in range(3000)]
    e.drive(n, period)
    c0 = time.ticks_us()
    junk = None
    gc.collect()
    gc_us = time.ticks_diff(time.ticks_us(), c0)
    a0 = gc.mem_alloc()
    while e.driving():
        pass
    # the drive counts its last change before it makes it, and that edge's
    # interrupt may run on the other core, deferred while a flash write
    # holds the cache off: its record lands within the wait
    time.sleep_ms(20)
    a1 = gc.mem_alloc()
    k = t.events(b, r)
    recs = [tuple(b[i * I.EV_FIELDS:(i + 1) * I.EV_FIELDS]) for i in range(k)]
    ring = e.ring()
    name = t.src_name(ring[5])
    e.close()
    t.reader_free(r)
    edges = [x for x in recs if x[I.EV_KIND] == I.EV_EDGE]
    lost = sum(x[I.EV_B] for x in recs if x[I.EV_KIND] == I.EV_LOST)
    gaps = [time.ticks_diff(y[I.EV_T], x[I.EV_T]) for x, y in zip(edges, edges[1:])]
    lv = [x[I.EV_B] for x in edges]
    return (len(edges), lost, ring[2], ring[3], ring[4], name, t.src_name(ring[5]), gc_us,
            min(gaps) if gaps else 0, max(gaps) if gaps else 0,
            all(lv[i] != lv[i + 1] for i in range(len(lv) - 1)),
            all(x[I.EV_A] == PIN for x in edges), a1 - a0)
"""


def a_gpio_lease_loses_no_tap(board, board_dir):
    """The lost-tap test (docs/os_2026-11.md phase 2 step 2) on the stand-in
    GPIO source a lease will adopt (native/moy_input/moy_edge.h), in the real
    C: a free pin of the board's lease row looped back on itself, its level
    changed at 2 kHz by an esp_timer while the console's frame collects its
    heap, 400 times or as many as the board's ISR ring holds at most
    (`EV_ISR_DEPTH_MAX`, board.toml [input] isr_ring_max: 64 on an S3 by
    default, its internal RAM's). A ring that covers the burst reads every
    edge, levels alternating, each stamped ISR when the pin moved -- stamps a
    period apart, through the collection -- with nothing lost; a ring of 32
    drops the oldest and reads the gap as LOST, the source counting each drop
    once. Waiting out the drive allocates nothing, and a closed source is
    gone."""
    pin = lease_pin(board_dir)
    cap = board.pyval("__import__('moy_input').EV_ISR_DEPTH_MAX", strict=True)
    edges = min(400, cap)
    board.pyexec(LOST_TAP.replace("PIN", str(pin))
                 + "ws._lt = (burst(512, %d, 500), burst(32, %d, 500))" % (edges, edges),
                 timeout=60.0, strict=True)
    whole, shallow = board.pyval("ws._lt", strict=True)
    n, lost, drops, prov, internal, name, after, gc_us, lo, hi, alt, pins, alloc = whole
    assert (n, lost, drops) == (edges, 0, 0), "%r" % (whole,)
    assert (prov, internal, name, after) == (0, True, "gpio%d" % pin, None), whole
    assert alt and pins, whole
    # Stamped when the pin moved, through the collection: no gap past 1500 us.
    # The drive is an esp_timer task whose ticks are a period apart at least,
    # so the shortest gap measures the ISR's latency against that task's.
    assert 0 < lo and hi <= 1500, whole
    assert alloc == 0, whole
    n, lost, drops = shallow[:3]
    # the whole reply, untruncated: its gaps and levels tell an edge that came
    # late from two changes one latched interrupt read
    assert (n, lost, drops) == (32, edges - 32, edges - 32), "%r" % (shallow,)


def lease_driver_pins(board_dir):
    """(sck, mosi, miso, dc, res, cs) for the leased-driver check: the board's
    `spi2` row's three pins, and three more of its `gpio` lease row for the
    display's lines -- 45, 46 and 2 where the row has them (the Waveshare's
    and the Guition's), the row's first three left over otherwise."""
    sys.path.insert(0, str(ROOT / "tools"))
    import board_config
    rows = board_config.hardware(str(ROOT / "firmware" / board_dir))[2]
    spi = next(r for r in rows if r["name"] == "spi2" and r["class"] == "lease")["pins"]
    sck, mosi, miso = spi                  # the row's order: sck, mosi, miso
    free = sorted(p for r in rows if r["name"] == "gpio" and r["class"] == "lease"
                  for p in r["pins"] if p not in (sck, mosi, miso))
    dc, res, cs = (45, 46, 2) if {45, 46, 2} <= set(free) else free[:3]
    return sck, mosi, miso, dc, res, cs


SSD1306 = ("lib", "micropython-lib", "micropython", "drivers", "display", "ssd1306", "ssd1306.py")

LEASED_DRIVER = """\
import moy_lease as N, moy_log, moybyte, leases
mod = {'__name__': 'ssd1306'}
exec(DRIVER, mod)
pid = moy_log.spawn('t.oled')
was = moy_log.current()
grants = leases.LEASES.grants
leases.LEASES.grants = None         # a process the console runs no row for
moy_log.current(pid)
try:
    spi = moybyte.lease('spi2', baudrate=1000000)
    dc, res, cs = moybyte.lease('gpioDC'), moybyte.lease('gpioRES'), moybyte.lease('gpioCS')
    oled = mod['SSD1306_SPI'](128, 64, spi, dc, res, cs)
    oled.fill(0)
    oled.text('moybyte', 0, 0, 1)
    oled.show()
    rows = leases.LEASES.rows()
    held = ([N.pin_state(p) & N.PIN_PERIPH for p in (SCK, MOSI)], cs.value(), N.held(N.VM),
            [r[3] for r in rows if r[0] in ('spi2', 'gpioDC')])
finally:
    moy_log.current(was)
    leases.LEASES.grants = grants
moybyte.end(pid)
safe = [N.pin_state(p) for p in (SCK, MOSI, MISO, DC, RES, CS)]
try:
    oled.show()
    kept = 'showed'
except OSError as e:
    kept = e.errno
ws._ld = (held, safe, kept, len([h for h in N.leases() if N.get(h)[0] == pid]))
"""

LEASE_CRASH = """\
import moy_lease as N, scheduler as S, app_perms
SRC = ('import moybyte, leases\\n'
       'p = moybyte.lease(\\'gpioPIN\\', mode=leases.Pin.OUT, value=1)\\n'
       'def boom():\\n    p.on()\\n    raise ValueError(\\'crash\\')\\n'
       'moybyte.every(50, boom)\\n')
ws._lp = S.SCHED.start({'id': 't.lease', 'title': 'lease', 'type': 'service', 'src': SRC,
                        'runtime': 'python', 'permissions': ['lease:gpio'], 'required': []},
                       None, app_perms.services(ws))
ws._lc = (N.pin_state(PIN), N.sim_get(PIN),
          len([h for h in N.leases() if N.get(h)[0] == ws._lp]))
"""


def a_lease_runs_a_driver_and_a_crash_leaves_it_safe(board, board_dir):
    """Leases on glass (docs/os_2026-11/hardware.md section 1, the lease table
    in the real C): micropython-lib's SSD1306 driver, unchanged, on a leased
    SPI2 and three leased pins (no panel attached: SPI has no ack), its
    process ending with its SPI's pins driven by the peripheral and its pins
    then read back safe from the GPIO matrix, and the driver kept past its
    process raising EBADF; then a service holding a pin it drove high crashes
    in its wake, and the sweep leaves that pin an input with no pull. Each
    count is of the process's own leases: the console's may hold others (the
    radio's row while the SSH server serves)."""
    import time
    mp = ROOT / "firmware" / board_dir / ".build" / "micropython"
    src = (mp.joinpath(*SSD1306)).read_text()
    pins = lease_driver_pins(board_dir)
    code = LEASED_DRIVER
    for name, pin in zip(("SCK", "MOSI", "MISO", "DC", "RES", "CS"), pins):
        code = code.replace(name, str(pin))
    board.pyexec("DRIVER = %r\n" % src + code, timeout=60.0, strict=True)
    held, safe, kept, left = board.pyval("ws._ld", strict=True)
    periph, cs, n_held, holders = held
    assert periph == [16, 16] and cs == 1 and n_held == 4, held
    assert holders == ["t.oled", "t.oled"], holders
    assert safe == [1] * 6, safe                    # PIN_SAFE: an input, nothing else
    assert kept == 9 and left == 0, (kept, left)
    pin = lease_pin(board_dir)
    try:
        board.pyexec(LEASE_CRASH.replace("PIN", str(pin)), strict=True)
        state, level, n = board.pyval("ws._lc", strict=True)
        assert state & 2 and level == 1 and n == 1, (state, level, n)
        time.sleep(1.0)
        board.pyexec("import moy_lease as N, scheduler as S\n"
                     "ws._lc = (S.SCHED.procs[ws._lp].code, N.pin_state(%d),\n"
                     "          len([h for h in N.leases() if N.get(h)[0] == ws._lp]))" % pin,
                     strict=True)
        code, state, n = board.pyval("ws._lc", strict=True)
        assert (code, state, n) == (1, 1, 0), (code, state, n)
    finally:
        board.pyexec("import scheduler as S\n" + SCHED_BACK, strict=True)


def stale_handle_is_refused_loudly(board):
    """Sprint 2's gate (#224): the spine refuses a dead handle out loud, on this
    board, and the board runs the native spine. `kstale` hands it a released, a
    forged, a wrong-kind and a zero handle; the same refusal is then asked for
    through a plain `py` call on the live app registry, whose answer is the
    StaleHandle itself."""
    line = board.cmd("kstale", wait_for="REMOTE kstale", timeout=15.0)
    assert line is not None and "REMOTE kstale ok" in line, line
    assert "impl=native" in line, "the console is not on the native spine: " + line
    for name in ("released", "forged", "kind", "zero"):
        assert "%s=stale app handle " % name in line, line
    live = board.pyval("ws.apps.handles()[0]", strict=True)
    forged = live ^ (1 << 12)                    # the generation moved on
    assert board.pyval("ws.apps.title(%d)" % forged) is None
    assert "StaleHandle" in board.last_error, board.last_error
    assert "stale app handle %d" % forged in board.last_error, board.last_error
    assert board.pyval("ws.apps.title(%d)" % live, strict=True)


FAULTY = "local.glass_faulty"
# Its fault comes long after its start: past the shell's own ledgers, and late
# enough for the check to have the board's port again after the boot.
FAULTY_MS = 25000
FAULTY_SRC = """import moybyte


def fault():
    __import__("moy_crash").panic("fault")


moybyte.after(%d, fault)
""" % FAULTY_MS
# One that ends by itself twice after every boot, so the console starts it a
# second and then a minute later (scheduler.py's RESTART POLICIES), and faults
# the board in that third start.
LATE_SRC = """import moybyte

moybyte.GLASS_STARTS = n = getattr(moybyte, "GLASS_STARTS", 0) + 1


def fault():
    if n < 3:
        raise ValueError("start %d" % n)
    __import__("moy_crash").panic("fault")


moybyte.after(200 if n < 3 else 3000, fault)
"""


NO_CRASH = glass.NO_CRASH + "__import__('moy_crash').clear_dump()\n"


def _booted_again(board, last=None, timeout=90.0):
    """The console back by itself after a crash that is not the one in record
    `last`, its port opened again where the restart moved it: its record."""
    import time
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        time.sleep(2.0)
        try:
            rec = board.pyval("(__import__('moy_crash').last(), ws.frame_state.frames_drawn)",
                              timeout=6)
            if rec and rec[0] and rec[1] and (last is None or rec[0]["boot"] != last["boot"]):
                return rec[0]
        except Exception:  # noqa: BLE001 -- its port went with the restart
            try:
                board.reopen()
            except Exception:  # noqa: BLE001 -- not there yet
                pass
    raise AssertionError("the board did not come back after its fault")


def a_service_that_faults_the_board_is_turned_off(board, tmp_path, late=False):
    """What the boot starts by itself, on glass (runtime/shell/crash_guard.py,
    Autorun): a service turned on in Settings, Running in the background, stores to
    address 0 from its callback 25 s after every start. Its first crash is a strike
    that names it, the second turns its switch off, and the board, which
    nobody touched, stands again with a notice that says where the switch
    is. `late`: it faults in its third start of a boot instead (LATE_SRC),
    past the boot's minute, and is struck as one that had just started.
    Called from the file of one S3 and one P4 (tests/glass/boards)."""
    import json
    import time
    d = tmp_path / FAULTY
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Faulty", "id": FAULTY, "runtime": "python",
        "main": "main.py", "moybyte": dict({"type": "service", "permissions": []},
                                           **({"restart": "on-crash"} if late else {}))}))
    (d / "main.py").write_text(LATE_SRC if late else FAULTY_SRC)
    after = 61000 if late else FAULTY_MS
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    choice = "__import__('scheduler').SCHED.choice(%r)" % FAULTY
    row = "ws.system.get('autorun_guard')"
    was = board.pyval("ws.system.get('service_run')", strict=True)
    try:
        _push_folder(board, board.board_dir, str(d), "%s/%s.moy" % (root, FAULTY))
        board.pyval(RESCAN, timeout=60)
        board.pyval("(__import__('scheduler').attach(ws), __import__('scheduler').SCHED"
                    ".set_choice(%r, True), ws.prefs.write_now()) and 1" % FAULTY, strict=True)
        board.pyexec(NO_CRASH, strict=True)
        glass.reboot(board)
        assert board.pyval(row, strict=True) is None
        assert board.pyval("__import__('moy_crash').last()", strict=True) is None

        rec = _booted_again(board, timeout=90.0 + after / 1000)
        assert (rec["role"], rec["id"], rec["alone"]) == ("service", FAULTY, True), rec
        assert rec["kind"] == "fault" and rec["uptime_ms"] > after, rec
        assert rec["young"] is True, rec
        assert board.pyval(row, strict=True) == {"service:" + FAULTY: 1}

        rec = _booted_again(board, rec, timeout=90.0 + after / 1000)
        assert (rec["role"], rec["id"]) == ("service", FAULTY), rec
        board.drain(1.0)
        assert board.pyval(choice, strict=True) is False
        assert board.pyval(row, strict=True) is None
        up = board.pyval("ws.notice_up", strict=True)
        assert up and up[0] == "Faulty is off after 2 crashes" and "Running in the background" in up[1], up
        assert board.pyval("__import__('scheduler').SCHED.find(%r)" % FAULTY, strict=True) is None
        time.sleep(FAULTY_MS / 1000 + 10)       # past where it would fault again
        now = board.pyval("__import__('moy_crash').last()", strict=True)
        assert now["boot"] == rec["boot"]
    finally:
        board.pyval("[ws.system.%s, ws.system.delete('autorun_guard'), "
                    "ws.autorun.turned('service', %r), ws.prefs.write_now()] and 1"
                    % ("delete('service_run')" if was is None else "set('service_run', %r)" % was,
                       FAULTY), timeout=30)
        board.pyexec(NO_CRASH, strict=True)
        glass.reboot(board)


PAGE = "local.glass_page"
PAGE_SRC = """import moybyte
seen = [0]


def _update(dt):
    seen[0] += 1


def _draw():
    cls(3)
"""
# Its fault comes past the ledger's three frames, once the check has the port.
PAGE_FAULT = PAGE_SRC + """

def fault():
    __import__("moy_crash").panic("fault")


moybyte.after(25000, fault)
"""
PAGE_HANG = PAGE_SRC + """

def hang():
    while True:
        pass


moybyte.after(8000, hang)
"""


def _page_up(board, timeout=60.0):
    """The app of the check in front, by itself, at full screen."""
    import time
    end = time.monotonic() + timeout
    while True:
        got = board.pyval("((ws.cart or {}).get('id'), ws.wm.top_is('desktop'), "
                          "ws.run.player.cart_error, getattr(ws.wm, 'windows', {}).get('desktop') is None "
                          "or ws.wm.windows['desktop'].full())", strict=True)
        if got[0] == PAGE and got[1]:
            assert got[2] is None and got[3], got
            return
        assert time.monotonic() < end, got
        time.sleep(0.5)


def _at_home(board):
    """What the home says after a start that opened nothing."""
    import time
    end = time.monotonic() + 30
    while board.pyval("ws.front_page.state or ws._services_due", strict=True):
        assert time.monotonic() < end, "the start never decided"
        time.sleep(0.5)
    assert board.pyval("ws.home.bare() and ws.cart is None", strict=True) is True
    return board.pyval("ws.notice_up", strict=True)


def the_console_starts_in_the_app_picked(board, tmp_path):
    """Settings' "Start in" on glass (runtime/shell/front_page.py): the app
    picked opens by itself after a restart, at full screen, and closing it
    leads to the home. One that faults the board in its first minute, then
    hangs it at the next start, is two strikes by the kernel's record: the
    start after them stays in the home and says which app it was. Picked again
    and then deleted, the home says that. Called from the file of one S3 and one P4
    (tests/glass/boards)."""
    import json
    import time
    d = tmp_path / PAGE
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Glass Page", "id": PAGE, "runtime": "python",
        "main": "main.py", "moybyte": {"type": "app", "start_page": True, "permissions": []}}))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    row = "ws.system.get('autorun_guard')"
    strikes = "(%s or {}).get('front:%s')" % (row, PAGE[:23])
    was = board.pyval("ws.system.get('front_app')", strict=True)

    def push(src):
        (d / "main.py").write_text(src)
        _push_folder(board, board.board_dir, str(d), "%s/%s.moy" % (root, PAGE))
        board.pyval(RESCAN, timeout=60)

    def pick():
        board.pyval("(ws.front_page.pick(%r), ws.prefs.write_now()) and 1" % PAGE, strict=True)

    try:
        push(PAGE_SRC)
        assert board.pyval("[c['id'] for c in ws.front_page.choices()].count(%r)" % PAGE, strict=True) == 1
        pick()
        board.pyexec(NO_CRASH, strict=True)
        glass.reboot(board, window=True)
        _page_up(board)
        assert board.pyval(row, strict=True) is None
        board.pyval("ws.spine.exit_to_caller()", strict=True)
        time.sleep(1.0)
        assert board.pyval("ws.home.bare()", strict=True) is True

        push(PAGE_FAULT)
        glass.reboot(board, window=True)
        _page_up(board)
        push(PAGE_HANG)                         # what the next start finds
        rec = _booted_again(board)
        assert rec["id"] == PAGE and rec["alone"] and rec["kind"] == "fault", rec
        assert board.pyval(strikes, strict=True) == 1
        rec = _booted_again(board, rec)         # opened once more, and it hangs
        assert rec["id"] == PAGE and rec["alone"] and rec["kind"] == "task_wdt", rec
        up = _at_home(board)
        assert up and up[0] == "Glass Page is off after 2 crashes" and "Start in" in up[1], up
        assert board.pyval("(ws.front_page.picked(), %s)" % row, strict=True) == (None, None)

        pick()
        board.pyexec("_x = next(c for c in ws.carts.all if c.get('id') == %r)\n"
                     "ws.carts.delete(_x)\n" % PAGE, strict=True)
        glass.reboot(board)
        up = _at_home(board)
        assert up and "isn't on this console" in up[0] and "Start in" in up[1], up
    finally:
        board.pyval("[ws.front_page.pick(%r), ws.system.delete('autorun_guard'), ws.prefs.write_now()] and 1"
                    % (was,), timeout=30)
        board.pyexec(NO_CRASH, strict=True)
        glass.reboot(board)


@needs("console", "wasm", "vm_stop")
def test_the_shell_answers_with_the_vm_down(board, doom):
    the_shell_answers_with_the_vm_down(board, doom)


@needs("console")
def test_the_event_rings_keep_their_records(board):
    the_event_rings_keep_their_records(board)


@needs("console")
def test_the_scheduler_stops_a_runaway_service(board):
    the_scheduler_stops_a_runaway_service(board)


@needs("console", "lua")
def test_a_lua_service_runs_on_a_task_of_its_own(board):
    a_lua_service_runs_on_a_task_of_its_own(board)


@needs("console", "lua", "vm_stop", "wasm")
def test_a_lua_service_s_timers_run_through_a_vm_stop(board, wasm_carts):
    a_lua_service_s_timers_run_through_a_vm_stop(board, wasm_carts["hello"])


@needs("console", "lua")
def test_a_lua_app_s_every_runs_beside_a_python_app_s(board):
    a_lua_app_s_every_runs_beside_a_python_app_s(board)


@needs("console", "lua")
def test_a_lua_service_s_alarm_and_a_lua_page_s_go_off_at_their_second(board, tmp_path):
    """Lua's `moybyte.at` takes Unix seconds and a board's system clock counts from 2000
    (native/moy_kernel/moy_platform.h, THE WALL CLOCK): read bare, no alarm of a Lua program ever went off."""
    import shutil
    since = alarm_service(board, "service", 3)
    try:
        late = rang(board, "service", since, 10)
        assert late in (0, 1), late
    finally:
        board.pyexec("import scheduler as S\nS.SCHED.stop(ws._ap)", strict=True)
    page = tmp_path / "alarm_page.moy"
    shutil.copytree(ROOT / "tests" / "fixtures" / "apps" / "pinger_lua.moy", page)
    (page / "main.lua").write_text("function _init()\n" + RINGS % (3, "page") + "end\nfunction _draw() cls(0) end\n")
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board.board_dir, str(page), root + "/alarm_page.moy")
    board.pyval(RESCAN, timeout=60)
    since = board.pyval("__import__('moy_log').next()", strict=True)
    board.cmd("run pinger", wait_for="REMOTE run")
    try:
        assert cart_up(board, "Pinger").get("cart") == "Pinger"
        late = rang(board, "page", since, 10)
        assert late in (0, 1), late
    finally:
        board.leave_cart()


@needs("console", "wasm")
def test_a_compiled_program_s_alarm_goes_off_by_its_own_clock(board, tmp_path):
    """A WASI program's time() is the clock `moybyte.at` and `moybyte.clock` go by."""
    import json
    out = tmp_path / "wasi_probe.moy"
    wasm_build(ROOT / "tests" / "fixtures" / "wasm" / "wasi_probe.moy", out)
    man = json.loads((out / "manifest.json").read_text())
    man["id"], man["title"] = "wasi.alarm", "Alarm Wasi"
    man["moybyte"]["permissions"] = ["alarms"]
    (out / "manifest.json").write_text(json.dumps(man))
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    _push_folder(board, board.board_dir, str(out), root + "/wasi_alarm.moy")
    board.pyval(RESCAN, timeout=60)
    st, said = _sh(board, "wasi.alarm/alarm alarm", timeout=60)
    assert st == 0 and said[0] == "clocks agree" and said[1] in ("rang after 2", "rang after 3"), (st, said)


@needs("console")
def test_an_alarm_wakes_the_screen_and_at_logs(board):
    an_alarm_wakes_the_screen_and_at_logs(board)


@needs("console", "gpio")
@check("lease")
def test_a_gpio_lease_loses_no_tap(board):
    a_gpio_lease_loses_no_tap(board, glass.BOARD_DIR.name)


@needs("console", "lease:gpio", "lease:spi2")
def test_a_lease_runs_a_driver_and_a_crash_leaves_it_safe(board):
    a_lease_runs_a_driver_and_a_crash_leaves_it_safe(board, glass.BOARD_DIR.name)


OWN_MAIN = """function _init() moybyte.service_start() end
function _update(dt) end
function _draw() cls(1) end
"""
OWN_SVC = """local said
function moy_start()
    moybyte.every(200, function()
        if not said then
            moybyte.log(moybyte.INFO, "own %d " .. moybyte.service_running())
        end
        said = true
    end)
end
"""


def _own_push(board, tmp_path, name, version):
    """App `local.glass_<name>` with a service of its own, at `version`, on
    the store and read by the shelf: (its folder there, whether this made it)."""
    import json
    import push_cart
    d = tmp_path / ("%s-%d" % (name, version))
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Glass %s" % name, "id": "local.glass_" + name, "version": version,
        "runtime": "lua", "main": "main.lua",
        "moybyte": {"permissions": [], "entries": {"service": "svc.lua"}}}))
    (d / "main.lua").write_text(OWN_MAIN)
    (d / "svc.lua").write_text(OWN_SVC % version)
    folder = "glass_%s.moy" % name
    return folder, push_cart.push_folder(board, board.board_dir, str(d), folder)


def _own_said(board, name, version, seconds=15.0):
    """The pid of `name`'s running service once its version `version` asked
    the console after itself and was answered that pid."""
    import time
    end = time.monotonic() + seconds
    while True:
        pid, said = board.pyval(
            "(lambda p: (p and p.pid, p and [r[4] for r in __import__('moy_log').read(0, 2000) "
            "if r[3] == p.pid and r[4].startswith('own ')]))"
            "(__import__('scheduler').SCHED.find('local.glass_%s'))" % name, strict=True)
        if pid and said:
            assert said == ["own %d %d" % (version, pid)], (pid, said)
            return pid
        assert time.monotonic() < end, "%s's service, version %d: pid %s, said %s" % (
            name, version, pid, said)
        board.drain(0.3)


def _own_opened(board, name):
    """App `name` opened, which asks for its service, and left again."""
    line = board.cmd("run glass %s" % name, wait_for="REMOTE run", timeout=30)
    assert line is not None and "no cart match" not in line, line
    st = cart_up(board, "Glass " + name)
    assert st.get("cart") == "Glass " + name and not st.get("cart_error"), st
    board.leave_cart()
    return _own_said(board, name, 1)


def an_updated_app_s_service_comes_back(board, tmp_path):
    """An app updated while its service runs (runtime/shell/pkg.py, `landed`,
    the step Get Carts and `pkg` take once the new files are in its folder):
    the service ends and what landed starts, on the same console, which
    answers it; and another app's service still starts after it."""
    import push_cart
    made = []
    try:
        for name in ("one", "two"):
            folder, new = _own_push(board, tmp_path, name, 1)
            if new:
                made.append(folder)
        was = _own_opened(board, "one")
        folder, _ = _own_push(board, tmp_path, "one", 2)
        board.pyexec("import pkg, shell_servers\n"
                     "for _ in pkg.through(pkg.landed(shell_servers.ShellInstall(ws), "
                     "str(ws.carts_root).rstrip('/') + '/%s', None)): pass" % folder,
                     strict=True, timeout=60)
        assert _own_said(board, "one", 2) != was
        _own_opened(board, "two")
    finally:
        push_cart.drop_folders(board, made)
        board.pyexec("import scheduler as S\nS.attach(ws)")
    left = board.pyval("[n for n in ('one', 'two') if __import__('scheduler').SCHED.find('local.glass_' + n)]",
                       strict=True)
    assert left == [], left


# What a console decides on a store nobody set anything in: this board's spine,
# no settings and no system folder.
FRESH_STORE = """
def _fresh():
    import ssh_service as S, ssh_computers as C
    new = type("Fresh", (), {})()
    new.spine, new.system, new.carts_root = ws.spine, {}, "/moy/no_store_here/carts"
    return {"ssh": S.switched_on(new), "password": S.is_set(new), "serves": S.start(new),
            "dev": C.dev_on(new), "computers": len(C.keys(new)) + len(C.waiting(new))}
"""


@needs("console")
def test_nobody_reaches_a_fresh_console_over_the_network(board):
    """SSH and Developer access are a person's to turn on (#477): with
    nothing set the console serves no SSH, has no password and no computer it
    knows, and runs no `dev`."""
    board.pyexec(FRESH_STORE, strict=True)
    assert board.pyval("ws._g['_fresh']()", strict=True) == {
        "ssh": False, "password": False, "serves": False, "dev": False, "computers": 0}


@needs("console")
def test_a_stale_handle_is_refused_loudly(board):
    stale_handle_is_refused_loudly(board)


@needs("console", "lua")
def test_an_updated_app_s_service_comes_back(board, tmp_path):
    an_updated_app_s_service_comes_back(board, tmp_path)
