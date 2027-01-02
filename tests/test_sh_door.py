"""The C shell's door into the console (runtime/shell/sh_door.py): the
verbs native/moy_sh/moy_sh_board.c crosses with, answered over the console's
own process rows and devfs; the commands it serves (runtime/shell/sh_roles.py)
and the installed ones, over a real console and on the desktop MicroPython."""

import types
import json
import os
import subprocess

import pytest

from runtime import devfs
from runtime import moy_log as L
from runtime import scheduler as S
from runtime.shell_servers import SH_DOOR, RoleDoor
from runtime.sh_door import ABSENT, EPERM, ESRCH, RUNNING, ShellDoor


class _Procs:
    def __init__(self):
        self.closed, self.stopped = [], []

    def rows(self):
        return [("desktop", "Coin Quest", "game", "running", None, None, 12),
                ("svc:13", "Clock", "service", "running", None, None, 13)]

    def stop_service(self, pid):
        self.stopped.append(pid)


class _WS:
    def __init__(self):
        self.procs = _Procs()
        self.carts = types.SimpleNamespace(synced=None, all=[])
        self.dirty = False

    def mark_dirty(self):
        self.dirty = True

    def tasks_close(self, key):
        self.procs.closed.append(key)


def _door(monkeypatch):
    ws = _WS()
    monkeypatch.setattr(devfs._sched.SCHED, "procs", {})   # another test's services
    monkeypatch.setattr(devfs, "RUNS", lambda: [(12, "Coin Quest", "game", "running")])
    return ws, ShellDoor(ws)


def call(door, *fields):
    """A door crossing; a role command started (`role JOB ...`) and stepped
    to its end, as the session does between frames."""
    if fields[:1] == ("role",):
        fields = ("role", "t") + fields[1:]
    r = door(b"\0".join(f.encode() for f in fields))
    while fields[0] == "role" and r == RUNNING:
        r = door(b"step\0t")
    return r


def test_ps_names_the_console_and_its_runs(monkeypatch):
    _ws, door = _door(monkeypatch)
    assert call(door, "ps") == ("1 0 shell running 0 - shell\n"
                                "12 1 game running 0 - Coin_Quest\n")


def test_kill_ends_a_run_as_the_task_manager_does(monkeypatch):
    ws, door = _door(monkeypatch)
    assert call(door, "kill", "1", "15") == EPERM
    assert call(door, "kill", "99", "15") == ESRCH
    assert call(door, "kill", "12", "0") == 0 and ws.procs.closed == []
    assert call(door, "kill", "12", "15") == 0 and ws.procs.closed == ["desktop"]
    assert call(door, "kill", "13", "9") == 0 and ws.procs.stopped == [13]
    assert call(door, "status", "12") == "running"
    assert call(door, "status", "99") == ABSENT


def test_rescan_hands_sftp_s_cart_folders_to_the_shelf(monkeypatch):
    """`rescan NAME...` (native/moy_tty/moy_tty_sftp.c): the folders by name,
    as the browser sync's on_sync hands them; none, every folder."""
    ws, door = _door(monkeypatch)
    seen = []
    ws.carts.synced = seen.append
    assert call(door, "rescan", "a.moy", "b.moy") == 0
    assert door(b"rescan") == 0
    assert seen == [["a.moy", "b.moy"], None]


def test_proc_reads_and_lists_through_devfs(monkeypatch):
    _ws, door = _door(monkeypatch)
    assert call(door, "list", "/proc") == "1/\n12/\nconsole\n"
    assert call(door, "list", "/proc/12") == "log\nstatus\n"
    assert call(door, "list", "/") == ABSENT
    assert call(door, "list", "/nowhere") == ABSENT
    assert b"Name:\tCoin Quest" in call(door, "read", "/proc/12/status")
    assert call(door, "read", "/proc/77/status") == ABSENT


def test_unknown_verbs_and_roles_are_absent(monkeypatch):
    _ws, door = _door(monkeypatch)
    assert call(door, "role", "nonsense") == ABSENT
    assert call(door, "nonsense") == ABSENT


def test_the_role_door_hands_the_shell_row_to_the_shell(monkeypatch):
    ws, _door_ = _door(monkeypatch)
    rd = RoleDoor(ws, {}, [])
    assert rd(0, SH_DOOR, b"lookup\0x") == 0


# -- the served commands: a door over a real console ---------------------------------


class _IO:
    """moy_sh's door streams: fd 1 and 2 kept, fd 0 read from `stdin`."""

    def __init__(self, stdin=b""):
        self.stdin = stdin
        self.fds = {1: b"", 2: b""}

    def write(self, fd, data):
        self.fds[fd] += bytes(data)
        return len(data)

    def read(self, fd, n):
        assert fd == 0
        got, self.stdin = self.stdin[:n], self.stdin[n:]
        return got

    @property
    def out(self):
        return self.fds[1].decode()

    @property
    def err(self):
        return self.fds[2].decode()


HELLO = """
def main(argv):
    print("hello", *argv[1:])
    name = input("who? ")
    print("hi", name, file=None)
    return 3
"""

FAILS = """
def main(argv):
    raise ValueError("no luck")
"""

EXITS = """
import moybyte
def main(argv):
    from runtime import scheduler, moy_log
    me = scheduler.SCHED.procs[moy_log.current()]
    print(me.kind, me.name, " ".join(me.granted))
    moybyte.every(1000, lambda: None)
    raise SystemExit(5)
"""

SVC = """
import moybyte
def moy_start():
    moybyte.every(1000, lambda: None)
"""


def _cart(root, cid, kind, src, perms=(), req=()):
    d = root / (cid + ".moy")
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": cid, "id": cid, "runtime": "python",
        "main": "main.py", "moybyte": {"type": kind, "permissions": list(perms),
                                       "required": list(req)}}))
    (d / "main.py").write_text(src)


def _asks(io):
    """`io` as a session that asks questions (moy_sh.h's moy_sh_ask): the
    lines typed, each for the question asked last, and the questions."""
    typed, asked = [], []
    io.ask = lambda prompt, secret, about: asked.append(about)
    io.answer = lambda about: typed.pop(0) if typed and asked[-1] == about else (typed.clear() or None)
    return typed, asked


@pytest.fixture
def console(tmp_path):
    from runtime.host_app import build_workstation
    root = tmp_path / "carts"
    _cart(root, "local.hello", "command", HELLO)
    _cart(root, "other.hello", "command", FAILS)
    _cart(root, "local.fails", "command", FAILS)
    _cart(root, "local.exits", "command", EXITS, ["http", "notifications"])
    _cart(root, "local.needy", "command", HELLO, ["mic"], ["mic"])
    _cart(root, "local.svc", "service", SVC, ["http"])
    S.SCHED.reset()
    ws = build_workstation(str(root))

    def door(stdin=b""):
        io = _IO(stdin)
        return io, ShellDoor(ws, io)
    yield ws, door
    S.SCHED.reset()


def test_bin_lists_the_command_carts_and_lookup_finds_them(console):
    _ws, door = console
    _io, d = door()
    assert call(d, "list", "/bin") == "exits\nfails\nhello\nneedy\n"
    assert call(d, "lookup", "hello") == 1
    assert call(d, "lookup", "other.hello/hello") == 1
    assert call(d, "lookup", "svc") == 0
    assert call(d, "lookup", "local.svc/svc") == 0
    assert call(d, "spawn", "0", "nothing") == ABSENT


def test_a_command_runs_main_over_the_session_streams(console):
    _ws, door = console
    io, d = door(b"Ada\nmore\n")
    assert call(d, "spawn", "0", "hello", "a", "b") == 3
    assert io.out == "hello a b\nwho? hi Ada\n"
    assert io.stdin == b""              # read in LINE-sized gulps, kept by the run
    io, d = door()
    assert call(d, "spawn", "0", "hello") == 1      # input() at the end: EOFError
    assert "EOFError" in io.err
    io, d = door()
    assert call(d, "spawn", "0", "other.hello/hello") == 1
    assert "ValueError: no luck" in io.err


def test_a_command_is_a_process_under_its_own_consent(console):
    _ws, door = console
    io, d = door()
    before = {id(w) for w in moybyte_wakes()}
    assert call(d, "spawn", "0", "exits") == 5
    kind, name, granted = io.out.split(" ", 2)
    assert (kind, name) == ("command", "exits")
    assert granted.split() == ["http", "notifications"]
    assert not [p for p in S.SCHED.procs.values() if p.kind == S.COMMAND]
    assert not [w for w in moybyte_wakes() if id(w) not in before
                and w[1] not in (1,) and w[1] not in S.SCHED.procs]   # its wakes swept
    io, d = door()
    assert call(d, "spawn", "0", "needy") == 126
    assert io.err.startswith('needy: needs "mic"')


@pytest.mark.first_run
def test_a_command_that_arrived_as_files_asks_in_its_terminal_first(console):
    """A command with no consent record (copied in) asks with the install
    prompt's lines before its first run in the foreground; a no runs
    nothing and records nothing, the background never asks, and a yes
    records its permissions, as an install does, and runs it."""
    from runtime import app_perms
    ws, door = console
    io, d = door(b"n\n")
    assert call(d, "spawn", "0", "exits") == 126
    lines = app_perms.prompt({"permissions": ["http", "notifications"]})
    assert io.out == "".join(ln + "\n" for ln in lines) + "Open it? [y/N] "
    assert io.err == "exits: %s\n" % app_perms.UNASKED_REFUSAL
    assert ws.consent.get("local.exits") is None
    io, d = door(b"y\n")
    assert call(d, "spawn", "1", "exits") == 126 and io.out == ""
    io, d = door(b"y\n")
    assert call(d, "spawn", "0", "exits") == 5
    assert io.out.endswith("Open it? [y/N] command exits http notifications\n")
    assert ws.consent.get("local.exits") == {"perms": ["http", "notifications"], "off": []}
    io, d = door()
    assert call(d, "spawn", "0", "exits") == 5 and "Open it?" not in io.out


@pytest.mark.first_run
@pytest.mark.parametrize("how", ["bytes", "module", "permissions", "restored"])
def test_a_yes_in_the_terminal_is_for_the_command_that_was_asked_about(console, how):
    """The question waits as long as the person likes: another program in the
    command's place by then is asked about again."""
    ws, door = console
    io, d = door()
    answers, asked = _asks(io)
    where = next(c for c in ws.carts.all if c.get("id") == "local.exits")["path"]

    def other():
        if how == "bytes":
            st = os.stat(where + "/main.py")
            with open(where + "/main.py", "r+") as f:
                f.write("#")                # as long, and as old
            os.utime(where + "/main.py", ns=(st.st_atime_ns, st.st_mtime_ns))
        elif how == "module":
            with open(where + "/more.py", "w") as f:
                f.write("x = 1\n")
        elif how == "permissions":
            with open(where + "/manifest.json") as f:
                m = json.load(f)
            m["moybyte"]["permissions"].append("full_access")
            with open(where + "/manifest.json", "w") as f:
                json.dump(m, f)
        else:
            ws.consent.forget("local.exits")
        ws.carts.rescan()
    call(d, "spawn", "0", "exits")
    assert len(asked) == 1
    other()
    answers.append("y")
    said = len(io.out)
    call(d, "spawn", "0", "exits")
    assert len(asked) == 2 and ws.consent.get("local.exits") is None and "Python" in io.out[said:]
    answers.append("y")
    call(d, "spawn", "0", "exits")
    assert len(asked) == 2 and ws.consent.get("local.exits") is not None


@pytest.mark.first_run
def test_an_old_yes_in_another_session_is_not_for_the_new_command(console):
    """Two sessions ask about one command, another takes its place, and the
    first one is asked again: the second one's yes is still for the old."""
    ws, door = console
    faces = []
    for _ in range(2):
        io, d = door()
        faces.append((d,) + _asks(io))
        call(d, "spawn", "0", "exits")
    ws.consent.forget("local.exits")
    for d, answers, asked in faces:
        answers.append("y")
        call(d, "spawn", "0", "exits")
        assert len(asked) == 2 and ws.consent.get("local.exits") is None


@pytest.mark.first_run
def test_a_run_that_waited_for_its_answer_is_refused_where_the_command_changed(console):
    ws, door = console
    io, d = door()

    def read(fd, n):
        ws.consent.forget("local.exits")
        return b"y\n"
    io.read = read
    assert call(d, "spawn", "0", "exits") == 126 and ws.consent.get("local.exits") is None


def test_a_lua_command_runs_on_the_lua_tier(tmp_path):
    """tests/fixtures/apps/hello_lua.moy: its main.lua run as Lua (never as
    Python text), `print` and `input` over the session's streams, main's
    answer the exit code, a Lua error its crash."""
    import os
    import shutil
    from runtime.host_app import build_workstation
    from runtime import sched_lua
    if sched_lua.runtime() is None:
        pytest.skip("no host Lua tier")
    root = tmp_path / "carts"
    root.mkdir()
    here = os.path.dirname(os.path.abspath(__file__))
    shutil.copytree(os.path.join(here, "fixtures", "apps", "hello_lua.moy"),
                    str(root / "local.hello_lua.moy"))
    S.SCHED.reset()
    ws = build_workstation(str(root))
    try:
        io = _IO(b"Ada\n")
        d = ShellDoor(ws, io)
        assert call(d, "spawn", "0", "hello_lua", "a", "b") == 3, io.err
        assert io.out == "hello\ta b\nwho? hi\tAda\n"
        assert not [p for p in S.SCHED.procs.values() if p.kind == S.COMMAND]
        io = _IO()
        d = ShellDoor(ws, io)
        assert call(d, "spawn", "0", "hello_lua") == 1
        assert "no name" in io.err
    finally:
        S.SCHED.reset()


LONG_LUA = """
-- A Lua command that computes past a service start's 2 s of CPU.
function main(argv)
  local n = 0
  while os.clock() < 2.5 do n = n + 1 end
  print("done", os.clock() >= 2.5)
  return 0
end
"""


def test_a_lua_command_has_a_python_commands_budget(tmp_path):
    """A Lua command's start runs under COMMAND_MS of CPU, as a Python
    command does, not a service start's MOYCORE_SVC_STOP_MS (2 s): one that
    computes for 2.5 s of CPU finishes, its exit code main's."""
    import json
    from runtime.host_app import build_workstation
    from runtime import sched_lua, sh_door
    if sched_lua.runtime() is None:
        pytest.skip("no host Lua tier")
    assert sh_door.COMMAND_MS > 2500
    root = tmp_path / "carts"
    cart = root / "local.long_lua.moy"
    cart.mkdir(parents=True)
    (cart / "main.lua").write_text(LONG_LUA)
    (cart / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "local.long_lua", "id": "local.long_lua",
        "runtime": "lua", "main": "main.lua", "moybyte": {"type": "command"}}))
    S.SCHED.reset()
    ws = build_workstation(str(root))
    try:
        io = _IO()
        d = ShellDoor(ws, io)
        assert call(d, "spawn", "0", "long_lua") == 0, io.err
        assert io.out == "done\ttrue\n"
    finally:
        S.SCHED.reset()


def moybyte_wakes():
    from runtime import moybyte
    return moybyte.WAKES.list


def test_a_background_command_logs_and_answers_its_pid(console):
    _ws, door = console
    io, d = door()
    since = L.next()
    pid = call(d, "spawn", "1", "hello", "x")
    assert pid > 1 and io.out == "" and io.err == ""
    assert call(d, "status", str(pid)) == "exited 1"
    lines = [r[4] for r in L.read(since, 64) if r[3] == pid]
    assert "hello x" in lines and "exit 1" in lines


def test_python_runs_code_and_a_repl_over_stdin(console):
    _ws, door = console
    io, d = door()
    assert call(d, "role", "python", "-c", "print(6 * 7)") == 0 and io.out == "42\n"
    src = (b"x = 6\nx * 7\n'text'\nfor i in range(2):\n    print(i)\n\n"
           b"def f(a):\n    return a + 1\nf(1)\nd = {\n 'k': 1}\nd['k']\n"
           b"1 / 0\nraise SystemExit(4)\nprint('never')\n")
    io, d = door(src)
    assert call(d, "role", "python") == 4
    assert io.out == "42\n'text'\n0\n1\n2\n1\n"
    assert "ZeroDivisionError" in io.err
    io, d = door(b"1 / 0\n2\n")
    assert call(d, "role", "python") == 1 and io.out == "2\n"
    io, d = door()
    assert call(d, "role", "python", "-x") == 2


def test_python_runs_a_file_as_the_shell_crossed_it(console, tmp_path):
    """`python --file STORE NAME ARG...` (the shell's `python FILE ARG...`,
    moy_sh_board.c's python_file): the program read from STORE, `sys.argv`
    NAME and the ARGs, its exit status the program's; `-c` takes ARGs too."""
    _ws, door = console
    prog = tmp_path / "hi.py"
    prog.write_text("import sys\nprint(sys.argv, __file__)\nraise SystemExit(4)\n")
    io, d = door()
    assert call(d, "role", "python", "--file", str(prog), "hi.py", "a") == 4
    assert io.out == "['hi.py', 'a'] hi.py\n"
    io, d = door()
    assert call(d, "role", "python", "-c", "import sys; print(sys.argv)", "z") == 0
    assert io.out == "['-c', 'z']\n"
    io, d = door()
    assert call(d, "role", "python", "--file", str(tmp_path / "none.py"), "none.py") == 2
    assert io.err.startswith("python: none.py: ")
    io, d = door()
    assert call(d, "role", "python", "hi.py") == 2 and "usage" in io.err


def test_perm_lists_and_turns_an_apps_permissions(console):
    ws, door = console
    io, d = door()
    assert call(d, "role", "perm", "list", "local.svc") == 0
    assert io.out == "local.svc http on\n"
    io, d = door()
    assert call(d, "role", "perm", "off", "local.svc", "http") == 0
    assert not ws.consent.is_on("local.svc", "http")
    io, d = door()
    assert call(d, "role", "perm") == 0
    assert "local.svc http off\n" in io.out and "local.exits notifications on\n" in io.out
    io, d = door()
    assert call(d, "role", "perm", "on", "local.svc", "mic") == 1
    assert io.err == "perm: local.svc does not ask for mic\n"
    assert call(d, "role", "perm", "on", "nobody", "mic") == 1
    assert call(d, "role", "perm", "flip") == 2


def test_notify_posts_lists_opens_and_clears(console, monkeypatch):
    from runtime import notifications as N
    monkeypatch.setattr(N, "NOTES", N.Notifications())
    _ws, door = console
    io, d = door()
    assert call(d, "role", "notify", "send", "Backup done", "42 files") == 0
    nid = int(io.out)
    assert N.NOTES.banner is not None and N.NOTES.banner.summary == "Backup done"
    io, d = door()
    assert call(d, "role", "notify", "send", "-u", "low", "Quiet") == 0
    io, d = door()
    assert call(d, "role", "notify") == 0
    assert io.out == "%d Moybyte: Quiet\n%d Moybyte: Backup done\n" % (nid + 1, nid)
    assert call(d, "role", "notify", "open", str(nid)) == 0
    assert [n.id for n in N.NOTES.list] == [nid + 1]
    assert call(d, "role", "notify", "clear", str(nid + 2)) == 1   # never issued
    assert call(d, "role", "notify", "clear") == 0 and N.NOTES.list == []
    assert call(d, "role", "notify", "send", "-u", "loud", "x") == 2


def test_notify_sees_a_compiled_programs_post_before_the_frame_takes_it(console, monkeypatch):
    """A note a compiled program queued in the kernel since the frame began
    is listed, opened and cleared by id at once: the verbs take the queue
    first, oldest first, so a later console post stays the newest."""
    from runtime import notifications as N
    monkeypatch.setattr(N, "NOTES", N.Notifications())
    waiting = []
    kernel_waiting, kernel_take = N._E.notes_waiting, N._E.notes_take
    monkeypatch.setattr(N._E, "notes_waiting", lambda: len(waiting) + kernel_waiting())
    monkeypatch.setattr(N._E, "notes_take", lambda: waiting.pop(0) if waiting else kernel_take())
    _ws, door = console
    first = N._E.notes_id()
    waiting.append((first, 0, "local.svc", "Queued", "", ""))
    io, d = door()
    assert call(d, "role", "notify", "send", "Posted") == 0
    assert [n.id for n in N.NOTES.list] == [int(io.out), first]
    second = N._E.notes_id()
    waiting.append((second, 0, "local.svc", "Again", "", ""))
    io, d = door()
    assert call(d, "role", "notify", "clear", str(second)) == 0
    assert not waiting and second not in [n.id for n in N.NOTES.list]


def test_service_starts_stops_and_says_its_state(console):
    _ws, door = console
    io, d = door()
    assert call(d, "role", "service", "status", "local.svc") == 3
    assert io.out.split() == ["-", "stopped", "local.svc"]
    assert call(d, "role", "service", "start", "local.svc") == 0
    pid = S.SCHED.find("local.svc").pid
    io, d = door()
    assert call(d, "role", "service", "status", str(pid)) == 0
    assert io.out.split() == [str(pid), "background", "local.svc"]
    assert call(d, "role", "service", "restart", "local.svc") == 0
    again = S.SCHED.find("local.svc").pid
    assert again != pid
    assert call(d, "role", "service", "stop", "local.svc") == 0
    assert S.SCHED.find("local.svc") is None
    io, d = door()
    assert call(d, "role", "service") == 0
    assert "-     exited 0   local.svc\n" in io.out
    assert call(d, "role", "service", "stop", "local.svc") == 1
    assert call(d, "role", "service", "start", "local.nope") == 1


@pytest.mark.first_run
def test_a_service_that_arrived_as_files_asks_in_its_terminal_first(console):
    """`service start` of a service with no consent record asks with the
    install prompt's lines, as a command's first run does: a no starts
    nothing and records nothing and says why; a yes records its permissions
    and starts it."""
    from runtime import app_perms
    ws, door = console
    io, d = door(b"n\n")
    assert call(d, "role", "service", "start", "local.svc") == 126
    assert io.out.endswith("Open it? [y/N] ")
    assert io.err == "service: local.svc: %s\n" % app_perms.UNASKED_REFUSAL
    assert S.SCHED.find("local.svc") is None and ws.consent.get("local.svc") is None
    io, d = door(b"y\n")
    assert call(d, "role", "service", "start", "local.svc") == 0
    assert S.SCHED.find("local.svc") is not None
    assert ws.consent.get("local.svc") == {"perms": ["http"], "off": []}


def test_service_policy_sets_and_shows_and_lives_in_the_settings(console):
    ws, door = console
    io, d = door()
    assert call(d, "role", "service", "policy", "local.svc") == 0
    assert io.out.split() == ["never", "local.svc"]
    assert call(d, "role", "service", "policy", "local.svc", "on-crash") == 0
    assert ws.system.get(S.RESTART_KEY) == {"local.svc": "on-crash"}
    io, d = door()
    assert call(d, "role", "service", "policy") == 0
    assert "on-crash  local.svc\n" in io.out
    assert call(d, "role", "service", "policy", "local.svc", "sometimes") == 2
    assert call(d, "role", "service", "policy", "local.nope") == 1
    S.SCHED.pending["local.svc"] = S.SCHED.wakes.after(10000, lambda: None)
    io, d = door()
    assert call(d, "role", "service", "status", "local.svc") == 3
    assert io.out.split() == ["-", "restarting", "local.svc"]
    assert call(d, "role", "service", "stop", "local.svc") == 0   # the wait dropped
    assert not S.SCHED.pending


def test_settings_list_writes_the_file_from_the_rows_c_copy(console):
    """`settings list` is the file's text, written from the rows' own copy
    (`Settings.file_view`) and never built in the Python heap: a session may
    list it while an app runs."""
    ws, door = console
    ws.system.set("name", "Ada")
    io, d = door()
    assert call(d, "role", "settings", "list") == 0
    assert io.out == ws.system.file() and 'name = "Ada"' in io.out


class _Req:
    def __init__(self, status, body):
        self.st, self.b, self.closed, self.polls = (status, len(body)), body, False, 0

    def state(self):
        self.polls += 1
        return self.st if self.polls > 2 else None

    def body(self):
        return self.b

    def close(self):
        self.closed = True


class _Http:
    CAP_MAX = 65536

    def __init__(self, status):
        self.status, self.reqs = status, []

    def get(self, url, cap):
        self.reqs.append((url, cap, _Req(self.status, b"<html>" + url.encode())))
        return self.reqs[-1][2]


class _Media:
    def __init__(self):
        self.calls = []
        self.vol = 50
        self.end = None

    def last(self):
        return self.end

    def play(self, src):
        self.calls.append(("play", src))

    def stop(self):
        self.calls.append(("stop",))

    def now(self):
        return {"state": "playing", "volume": self.vol} if self.calls else None

    def volume(self, v=None):
        if v is not None:
            self.vol = v
        return self.vol

    def next(self):
        return False

    def seek(self, s):
        self.calls.append(("seek", s))
        return s < 60


def _faces(monkeypatch, **faces):
    from runtime import devices
    monkeypatch.setattr(devices, "api", lambda name: faces.get(name))


def test_device_faces_answer_through_the_door(console, monkeypatch):
    http, media = _Http(200), _Media()
    _faces(monkeypatch, http=http, media=media)
    _ws, door = console
    io, d = door()
    assert call(d, "role", "http", "get", "http://example.com/") == 0
    assert io.out == "<html>http://example.com/" and http.reqs[0][1] == 65536
    assert http.reqs[0][2].closed
    http.status = 404
    io, d = door()
    assert call(d, "role", "http", "get", "http://x/", "10") == 1
    assert io.err == "http: status 404\n" and http.reqs[1][1] == 10
    assert call(d, "role", "http", "http://x/") == 2
    io, d = door()
    assert call(d, "role", "media") == 0 and io.out == "state idle\n"
    media.end = {"state": "failed", "err": 101, "pid": 9, "client": 1}
    io, d = door()
    assert call(d, "role", "media") == 0
    assert io.out == "client 1\nerr 101\npid 9\nstate failed\nwhy no network\n"
    assert call(d, "role", "media", "play", "/music/a.mp3") == 0
    io, d = door()
    assert call(d, "role", "media", "volume", "30") == 0 and io.out == "30\n"
    assert call(d, "role", "media", "next") == 1
    assert call(d, "role", "media", "seek", "30") == 0
    assert call(d, "role", "media", "seek", "90") == 1
    assert call(d, "role", "media", "stop") == 0
    assert media.calls == [("play", "/music/a.mp3"), ("seek", 30), ("seek", 90), ("stop",)]


class _Stoppable:
    """An http face whose wait the session's Ctrl-C ends: `opened` until
    the role gives its request back."""

    CAP_MAX = 65536

    def __init__(self):
        self.opened = 0

    def get(self, url, cap):
        self.opened += 1
        face = self

        class R:
            def state(self):
                return None

            def close(self):
                face.opened -= 1
        return R()


def test_ctrl_c_ends_a_waiting_command_and_gives_back_its_device(console, monkeypatch):
    """A role command waiting on a device asks the session's face for Ctrl-C
    between polls (moy_sh.interrupted, the serial face's 0x03 or the screen
    face's keys): it exits 130 having closed what it opened."""
    face = _Stoppable()
    _faces(monkeypatch, http=face)
    _ws, door = console
    io, d = door()
    polls = []

    def interrupted():
        polls.append(1)
        return len(polls) > 3
    io.interrupted = interrupted
    assert call(d, "role", "http", "get", "http://x/") == 130
    assert face.opened == 0 and len(polls) == 4


def test_wifi_is_the_face_of_the_settings_panels_service(console):
    """`wifi` crosses to the WiFi service Settings' panel uses (here the
    host's FakeWifi, over the one store of saved networks): a scan or a join
    holds the radio under "sh" while it runs and lets it go on its way out;
    a join that leaves the network in use asks first, and the network in use
    cannot be forgotten."""
    ws, door = console
    io, d = door()
    assert call(d, "role", "wifi") == 0 and io.out == "not connected\n"
    io, d = door()
    assert call(d, "role", "wifi", "scan") == 0
    assert io.out.splitlines() == [" 88%  locked          Home WiFi",
                                   " 60%  open            Coffee Shop",
                                   " 42%  locked          Neighbor 5G",
                                   " 30%  open            Library Guest"]
    assert ws.leases.holders() == [] and ws.wifi.radio is False
    ws.spine.wifi_hold("ssh")                # a session over the network holds it
    io, d = door()
    assert call(d, "role", "wifi", "join", "Home WiFi", "pw1") == 0
    assert io.out == "joined Home WiFi (192.168.1.42)\n" and ws.leases.holders() == ["ssh"]
    io, d = door()
    assert call(d, "role", "wifi", "status") == 0
    assert io.out == "connected to Home WiFi (192.168.1.42)\n"
    io, d = door(b"n\n")
    assert call(d, "role", "wifi", "join", "Coffee Shop") == 1
    assert io.out == "Leave Home WiFi for Coffee Shop? [y/N] " and ws.wifi.status()[1] == "Home WiFi"
    io, d = door(b"y\n")
    assert call(d, "role", "wifi", "join", "Coffee Shop") == 0
    assert io.out.endswith("joined Coffee Shop (192.168.1.42)\n")
    io, d = door()
    assert call(d, "role", "wifi", "join", "-y", "Coffee Shop") == 0
    assert io.out == "already on Coffee Shop\n"
    io, d = door()
    assert call(d, "role", "wifi", "scan") == 0 and ws.leases.holders() == ["ssh"]
    assert " 88%  locked  saved   Home WiFi" in io.out
    assert " 60%  open    in use  Coffee Shop" in io.out
    io, d = door()
    assert call(d, "role", "wifi", "list") == 0
    assert sorted(io.out.splitlines()) == ["        Home WiFi", "in use  Coffee Shop"]
    io, d = door()
    assert call(d, "role", "wifi", "forget", "Coffee Shop") == 1
    assert io.err == "wifi: Coffee Shop is the network in use: join another first\n"
    assert call(d, "role", "wifi", "forget", "Nowhere") == 1
    assert io.err.endswith("wifi: Nowhere: not saved\n")
    assert call(d, "role", "wifi", "forget", "Home WiFi") == 0
    assert ws.wifi.known() == ["Coffee Shop"] and ws.wifi.status()[0]
    for bad in (("bogus",), ("forget",), ("join",), ("scan", "-y"), ("list", "x"),
                ("join", "a", "b", "c"), ("forget", "-y", "x")):
        io, d = door()
        assert call(d, "role", "wifi", *bad) == 2, bad
        assert io.err.startswith("usage: wifi ")
    ws.spine.wifi_release("ssh")


def test_wifi_scan_says_why_it_did_not_run(console, monkeypatch):
    ws, door = console

    def off():
        raise OSError(100, "the radio is off")
    monkeypatch.setattr(ws.wifi, "scan_poll", off)
    io, d = door()
    assert call(d, "role", "wifi", "scan") == 1
    assert io.out == "" and io.err == "wifi: the radio is off\n"
    assert ws.leases.holders() == []


def test_wifi_says_a_console_with_no_station_has_none(console):
    ws, door = console
    ws.wifi = None
    io, d = door()
    assert call(d, "role", "wifi", "scan") == 1 and io.err == "wifi: this console has none\n"


def test_lease_lists_the_boards_rows(console, monkeypatch):
    from runtime import leases
    monkeypatch.setattr(leases, "pins", lambda: "uart1  17,18     -")
    _ws, door = console
    io, d = door()
    assert call(d, "role", "lease") == 0 and io.out == "uart1  17,18     -\n"


def test_a_role_runs_as_the_shell(console):
    _ws, door = console
    io, d = door()
    L.current(9)
    try:
        assert call(d, "role", "python", "-c",
                    "from runtime import moy_log; print(moy_log.current())") == 0
    finally:
        L.current(1)
    assert io.out == "1\n"


VM_SCRIPT = r'''
import sys
sys.path[:0] = [@TREE@]
import moy_input as I
import moybyte
import sh_door
moybyte.bind(I.HostInputTable())


class IO:
    def __init__(self, stdin=b""):
        self.stdin = stdin
        self.fds = {1: b"", 2: b""}

    def write(self, fd, data):
        self.fds[fd] += bytes(data)
        return len(data)

    def read(self, fd, n):
        got = self.stdin[:n]
        self.stdin = self.stdin[n:]
        return got


class Carts:
    def __init__(self, all):
        self.all = all

    def rehydrate(self, cart):
        return cart

    def borrow(self, cart):
        return False

    def give_back(self, cart, slim):
        pass


class WS:
    consent = None

    def __init__(self, carts):
        self.carts = Carts(carts)


HELLO = "def main(argv):\n    print('hello', *argv[1:], sep='-')\n    print(input('? '))\n    return 3\n"
SPIN = "def main(argv):\n    while True:\n        pass\n"
ws = WS([{"id": "local.hello", "type": "command", "src": HELLO},
         {"id": "local.spin", "type": "command", "src": SPIN}])


def door(stdin=b""):
    io = IO(stdin)
    return io, sh_door.ShellDoor(ws, io)


io, d = door(b"Ada\n")
print("LIST", repr(d(b"list\0/bin")), d(b"lookup\0hello"))
print("HELLO", d(b"spawn\x000\0hello\0a\0b"), repr(io.fds[1]))
sh_door.COMMAND_MS = 50
io, d = door()
print("SPIN", d(b"spawn\x000\0spin"), repr(io.fds[2]))
io, d = door(b"x = 6\nx * 7\nfor i in range(2):\n    print(i)\n\n1 / 0\nraise SystemExit(4)\n")
print("REPL", d(b"role\0t\0python"), repr(io.fds[1]), b"ZeroDivisionError" in io.fds[2])
'''


def test_on_the_vm_commands_and_the_repl_run_under_the_guard(tmp_path):
    from unix_mp import require_unix_mp, runtime_tree
    exe = require_unix_mp("moy_input", "moy_log", "moy_guard",
                          why="the shell's commands under MicroPython and its VM abort")
    script = tmp_path / "sh_vm.py"
    script.write_text(VM_SCRIPT.replace("@TREE@", repr(runtime_tree())))
    done = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=120)
    out = done.stdout
    assert done.returncode == 0, out + done.stderr
    assert "LIST 'hello\\nspin\\n' 1\n" in out, out
    assert "HELLO 3 b'hello-a-b\\n? Ada\\n'\n" in out, out
    assert "SPIN 137 b'killed: ran past 0 s\\n'\n" in out, out
    assert "REPL 4 b'42\\n0\\n1\\n' True\n" in out, out


def test_every_role_the_board_names_is_served():
    import os
    import re
    from runtime import sh_roles
    src = open(os.path.join(os.path.dirname(__file__), "..", "native", "moy_sh",
                            "moy_sh_board.c")).read()
    table = src[src.index("ROLES[] = {"):]
    names = re.findall(r'"([a-z]+)"', table[:table.index("NULL")])
    in_c = src[src.index("C_ROLES[] = {"):]
    in_c = re.findall(r'"([a-z]+)"', in_c[:in_c.index("NULL")])
    served = sorted(n[2:] for n in dir(sh_roles) if n.startswith("r_"))
    assert sorted(names) == sorted(served + in_c) and not set(in_c) & set(served)
