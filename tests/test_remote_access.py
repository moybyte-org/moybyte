"""A console over the home network (docs/os_2026-11/system.md §3): who SSH
lets in by a key (runtime/system/ssh_computers.py), `dev`
(runtime/shell/remote_dev.py), the mark on the glass while a computer is
signed in, and this PC's side of it (tools/board_net.py under
tools/board.py), whose `ssh` here is tests/remote_peer.py."""

import base64
import json
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import board                                                    # noqa: E402
import board_net                                                # noqa: E402
from runtime import devices, host_app, moy_sync, net_item       # noqa: E402
from runtime import remote_dev, scheduler, sh_roles, ssh_computers as C, ssh_service as S  # noqa: E402

DT = 1 / 30


def key(v, name="nora@workshop", options=""):
    blob = b"\0\0\0\x0bssh-ed25519\0\0\0 " + bytes([v]) * 32
    return "%sssh-ed25519 %s %s" % (options, base64.b64encode(blob).decode(), name)


class Server:
    """moy_ssh as the console reads it."""

    def __init__(self):
        self.fp = None                  # what signed in: None nobody, "" the password
        self.starts = 0

    def start(self, _path):
        self.starts += 1

    def stop(self):
        self.fp = None

    def parked(self):
        return True

    def in_session(self):
        return self.fp is not None

    signed_in = in_session

    def who(self):
        return self.fp


@pytest.fixture
def ws(tmp_path, monkeypatch):
    w = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(800, 480))
    w.server = Server()
    monkeypatch.setattr(S, "_N", w.server)
    monkeypatch.setitem(S._state, "serving", True)
    monkeypatch.setitem(S._state, "name", "moybyte-beef")
    frames(w)
    yield w
    devices.REMOTE[0] = 0
    scheduler.SCHED.reset()


def frames(ws, n=3):
    for _ in range(n):
        ws.frame(DT)


# -- the computers -------------------------------------------------------------------


def test_a_key_waits_until_the_console_lets_it_in(ws):
    a, b = key(1), key(2, "old laptop", options='from="10.0.0.1",no-pty ')
    assert C.ask(ws, a) == "waiting" and C.ask(ws, a) == "waiting" and C.ask(ws, b) == "waiting"
    (fa, na), (fb, nb) = C.waiting(ws)
    assert (na, nb) == ("nora@workshop", "old laptop") and fa.startswith("SHA256:") and fa != fb
    assert C.keys(ws) == []
    assert C.admit(ws, fb) and C.keys(ws) == [(fb, nb)] and C.waiting(ws) == [(fa, na)]
    with open(S._path(ws, C.KEYS)) as f:
        assert f.read() == b + "\n"         # the line whole, its options with it
    assert C.ask(ws, b) == "in"
    assert C.refuse(ws, fa) and C.waiting(ws) == []
    assert not C.admit(ws, fa)
    for junk in ("", "# ssh-ed25519 AAAA", "ssh-ed25519 !!", "ssh-ed25519 AAAA x", a + "\n" + b):
        assert C.ask(ws, junk) is None, junk


def test_a_removed_key_ends_its_own_session_and_keeps_the_rest(ws):
    S._write(ws, C.KEYS, "")
    with open(S._path(ws, C.KEYS), "w") as f:
        f.write("# mine\n%s\n%s" % (key(1), key(2, "old laptop")))
    one, two = C.keys(ws)
    ws.server.fp = two[0]
    ws.system.set(S.SWITCH, True)
    assert C.forget(ws, one[0]) and ws.server.fp == two[0]
    assert C.forget(ws, two[0]) and ws.server.fp is None
    with open(S._path(ws, C.KEYS)) as f:
        assert f.read() == "# mine\n"


def test_the_password_may_be_kept_out_of_ssh(ws):
    """The server's own file: its other lines stay, and a session the password
    opened ends with it; a computer's goes on."""
    conf = S._path(ws, C.CONF)
    ws.system.set(S.SWITCH, True)
    assert C.password_in(ws) is True
    S._write(ws, C.CONF, "# mine\nfrom_outside = yes\npassword_auth=yes\n")
    ws.server.fp = "SHA256:one"
    C.set_password_in(ws, False)
    assert C.password_in(ws) is False and ws.server.fp == "SHA256:one"
    with open(conf) as f:
        assert f.read() == "# mine\nfrom_outside = yes\npassword_auth = no\n"
    C.set_password_in(ws, True)
    assert C.password_in(ws) is True
    ws.server.fp = ""
    C.set_password_in(ws, False)
    assert ws.server.fp is None
    S._write(ws, C.CONF, "password_auth = off\n")     # as the server reads it
    assert C.password_in(ws) is False


def test_a_sign_in_is_noted_once_a_day(ws, monkeypatch):
    C.ask(ws, key(1))
    fp = C.waiting(ws)[0][0]
    C.admit(ws, fp)
    wrote = []
    real = S._write
    monkeypatch.setattr(S, "_write", lambda w, name, text: (wrote.append(name), real(w, name, text)))
    for _ in range(2):
        ws.server.fp = fp
        frames(ws)
        ws.server.fp = None
        frames(ws)
    assert list(C.used(ws)) == [fp] and wrote == [C.USED]


def test_developer_access_is_this_console_s_to_turn_on():
    """Settings that cross with a sync or a browser's page never carry it."""
    assert moy_sync.key_class(C.DEV) == moy_sync.BOARD
    assert moy_sync.key_class(C.DEV, headless=True) == moy_sync.BOARD


# -- dev -----------------------------------------------------------------------------


class Io:
    def __init__(self, lines=()):
        self.inp = b"".join(ln.encode() + b"\n" for ln in lines)
        self.out = self.err = b""
        self.gone = False

    def read(self, _fd, n):
        got, self.inp = self.inp[:n], self.inp[n:]
        return got

    def write(self, fd, b):
        if fd == 1:
            self.out += bytes(b)
        else:
            self.err += bytes(b)

    def interrupted(self):
        return self.gone


def door(ws, *lines):
    from runtime.sh_door import ShellDoor
    d = ShellDoor(ws, None)
    d.io = Io(lines)
    return d


def finish(r):
    if not hasattr(r, "send"):
        return r
    for _ in range(1000):
        try:
            next(r)
        except StopIteration as e:
            return e.value
    raise AssertionError("dev never ended")


@pytest.fixture
def opened(ws):
    """`ws` with its dev channel, a computer let in and signed in, and
    Developer access on."""
    from runtime.dev_channel import DevChannel
    DevChannel(ws, ws.pointer)
    C.ask(ws, key(1))
    C.admit(ws, C.waiting(ws)[0][0])
    C.set_dev(ws, True)
    ws.server.fp = C.keys(ws)[0][0]
    return ws


def test_dev_is_refused_to_everybody_the_console_did_not_let_in(opened):
    ws = opened

    def refused(words):
        d = door(ws, "py 1", "bye")
        assert finish(sh_roles.r_dev(d, [])) == 1
        assert words in d.io.err.decode() and d.io.out == b"", d.io.err
    ws.server.fp = ""
    refused("password")
    ws.server.fp = "SHA256:somebody"
    refused("removed")
    ws.server.fp = None
    refused("signed in over SSH")
    ws.server.fp = C.keys(ws)[0][0]
    C.set_dev(ws, False)
    refused("Developer access is off")


def test_a_console_nobody_touched_has_developer_access_off(ws):
    assert C.dev_on(ws) is False


def test_the_board_s_check_of_a_fresh_store_reads_the_real_modules(ws):
    """tests/glass/test_services.py's FRESH_STORE, run over the host's."""
    from glass.test_services import FRESH_STORE
    here = {"ws": ws}
    exec(FRESH_STORE, here)
    assert here["_fresh"]() == {"ssh": False, "password": False, "serves": False, "dev": False,
                                "computers": 0}


def test_dev_runs_the_channel_s_words_and_nothing_else(opened, capsys):
    d = door(opened, 'py 6 * 7', 'py print("hello") or 1', "state screen", "quit", "recv", "kcrash x",
             "nonsense", "py 1 / 0", "bye", "py 2")
    capsys.readouterr()
    assert finish(sh_roles.r_dev(d, [])) == 0
    out = d.io.out.decode().splitlines()
    assert out[0].startswith("REMOTE dev quiet=") and " time=" in out[0]
    assert out[1:4] == ["PY 42", "hello", "PY 1"]
    assert out[4] == 'STATE {"screen": "launcher"}'
    assert out[5:9] == ["REMOTE ? %s: not over the network" % w for w in ("quit", "recv", "kcrash", "nonsense")]
    assert out[9].startswith("PY ERR ZeroDivisionError") and len(out) == 10
    assert capsys.readouterr().out == ""            # nothing of it on the cable's line
    assert not opened.devch.quit
    print("the channel's print is the console's again")
    opened.devch.run(opened, "py 3")
    assert "PY 3" in capsys.readouterr().out


def test_a_tap_lights_a_dark_panel_first_and_a_read_leaves_it_dark(opened, monkeypatch):
    from runtime import devch_input
    did = []
    loop = types.SimpleNamespace(touched=lambda: -1, idle_state=lambda: 3, gesturing=lambda: False,
                                 power=lambda on: did.append(("power", on)),
                                 tap=lambda x, y: did.append(("tap", x, y)))
    monkeypatch.setattr(remote_dev, "_loop", loop)
    monkeypatch.setattr(devch_input, "_loop", loop)
    finish(sh_roles.r_dev(door(opened, "state screen", "py 1", "bye"), []))
    assert did == []
    finish(sh_roles.r_dev(door(opened, "tap 5 6", "bye"), []))
    assert did == [("power", True), ("tap", 5, 6)]


def test_music_a_sounding_cart_and_a_match_are_use_without_a_touch(opened, monkeypatch):
    from runtime import audio_session, dev_media
    ws, level, voices, ms = opened, [5], [0], [-1]
    title = next(c["title"] for c in ws.carts.all if c.get("type") == "game")
    d = door(ws, "run " + title, "bye")
    finish(sh_roles.r_dev(d, []))
    frames(ws)
    assert remote_dev._ran[0] == title == ws.cart["title"], d.io.out
    ran = list(remote_dev._ran)
    monkeypatch.setattr(remote_dev, "_loop", types.SimpleNamespace(
        touched=lambda: ms[0], gesturing=lambda: False, idle_state=lambda: 0))
    monkeypatch.setattr(remote_dev, "_ran", [None, 0])
    monkeypatch.setattr(audio_session, "console_volume", lambda: level[0])
    monkeypatch.setattr(audio_session, "native", lambda: types.SimpleNamespace(active=lambda _h: voices[0]))
    now = {"state": "playing", "paused": False}
    monkeypatch.setattr(dev_media, "now", lambda: now)
    assert remote_dev.doing(ws) == "-"
    ws.netplay = types.SimpleNamespace(dead=False)
    assert remote_dev.doing(ws) == "match"
    ws.netplay = None
    try:
        devices.MEDIA[0] = 7
        assert remote_dev.doing(ws) == "music"
        now["paused"] = True
        assert remote_dev.doing(ws) == "-"
    finally:
        devices.MEDIA[0] = 0
    voices[0] = 16
    assert remote_dev.doing(ws) == "sound"
    level[0] = 0                                    # nobody hears it
    assert remote_dev.doing(ws) == "-"
    level[0] = 5
    # a cart a computer started is its own noise, until a hand takes it over
    monkeypatch.setattr(remote_dev, "_ran", ran)
    assert remote_dev.doing(ws) == "-"
    ms[0] = 0
    assert remote_dev.doing(ws) == "sound"


def test_dev_words_are_ones_the_channel_has():
    import inspect
    from runtime import dev_channel, devch_input
    src = inspect.getsource(dev_channel.DevChannel.run)
    for w in remote_dev.WORDS:
        assert w in ("end", "power") or '"%s"' % w in src or w in devch_input.WORDS, w


def test_a_session_ends_when_its_computer_goes_or_is_removed(opened):
    d = door(opened)
    gen = sh_roles.r_dev(d, [])
    next(gen)
    d.io.gone = True
    assert finish(gen) == 130
    d = door(opened)
    gen = sh_roles.r_dev(d, [])
    next(gen)
    C.set_dev(opened, False)
    d.io.inp = b"py 1\n"
    assert finish(gen) == 1 and b"PY" not in d.io.out


VM_SCRIPT = r'''
import sys
sys.path[:0] = [@TREE@]
import moy_input as I
import moybyte
moybyte.bind(I.HostInputTable())
import ssh_computers, remote_dev, sh_door
from dev_channel import DevChannel


class IO:
    def __init__(self, stdin):
        self.stdin, self.fds, self.top = stdin, {1: b"", 2: b""}, 0

    def write(self, fd, data):
        self.fds[fd] += bytes(data)
        self.top = max(self.top, len(data))
        return len(data)

    def read(self, fd, n):
        got, self.stdin = self.stdin[:n], self.stdin[n:]
        return got


class WS:
    wm = cart = netplay = None


ws = WS()
ssh_computers.dev_refusal = lambda ws: None
DevChannel(ws, None)
io = IO(b"py 6 * 7\npy ['h\xc3\xa9', (1, 2)]\npy print('a', 'b', sep='-') or 1\npy 1 / 0\nquit\n"
        b"py 'x' * 9000\nbye\n")
d = sh_door.ShellDoor(ws, io)
r = d(b"role\x00t\x00dev")
n = 0
while r == sh_door.RUNNING and n < 1000:
    r = d(b"step\x00t")
    n += 1
out = io.fds[1].decode()
print("END", r, n > 5, repr(io.fds[2]), io.top)
print(out[:200])
print("LONG", "PY '" + "x" * 9000 + "'\n" in out)
'''


def test_dev_runs_on_the_vm(tmp_path):
    from unix_mp import require_unix_mp, runtime_tree
    import subprocess
    exe = require_unix_mp("moy_input", "moy_log", "moy_guard", why="`dev`'s captured prints under MicroPython")
    script = tmp_path / "dev_vm.py"
    script.write_text(VM_SCRIPT.replace("@TREE@", repr(runtime_tree())))
    done = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=120)
    out = done.stdout
    assert done.returncode == 0, out + done.stderr
    assert "END 0 True b'' %d\n" % remote_dev.CHUNK in out, out
    assert "PY 42\nPY ['h\\xe9', (1, 2)]\na-b\nPY 1\nPY ERR ZeroDivisionError" in out, out
    assert "REMOTE ? quit: not over the network\n" in out and "LONG True" in out, out


# -- the mark ------------------------------------------------------------------------


def _start_game(ws):
    ws.home.launch_named(next(c["title"] for c in ws.carts.all if c.get("type") == "game"))
    frames(ws, 5)
    assert ws.wm.top_is_player()


def test_a_game_full_screen_wears_the_mark_while_a_computer_is_signed_in(ws, monkeypatch):
    now = [1000]
    monkeypatch.setattr(net_item, "_ticks_ms", lambda: now[0])
    _start_game(ws)
    frames(ws)
    assert ws.remote_layer not in ws.wm.draw_stack()
    ws.server.fp = ""                               # by the password too: any computer
    frames(ws)
    assert ws.remote_layer in ws.wm.draw_stack()
    ws.server.fp = None
    frames(ws)
    assert ws.remote_layer in ws.wm.draw_stack()    # it lingers over a tool's row of sessions
    now[0] += net_item.LINGER_MS + 1
    frames(ws)
    assert ws.remote_layer not in ws.wm.draw_stack()


def test_a_screen_with_a_bar_shows_the_item_and_no_mark(ws):
    ws.server.fp = ""
    frames(ws)
    assert devices.REMOTE[0] == 1 and ws.remote_layer not in ws.wm.draw_stack()
    assert net_item.NET.item.pid


def test_the_kernel_takes_no_game_in_front_while_a_computer_is_signed_in(ws):
    from runtime.player_pace import Pace
    pl = types.SimpleNamespace(play=1, _tool=False, cart_error=None, verdict=(0, True, "lua"), ws=ws,
                               _front_want=False)
    ws.front_bind = lambda: pytest.fail("the front was asked for")
    devices.REMOTE[0] = 1
    assert Pace.take_front(types.SimpleNamespace(pl=pl)) is False and pl._front_want
    del ws.front_bind


# -- this PC's side ------------------------------------------------------------------


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """A PC paired with one console, whose ssh is tests/remote_peer.py."""
    monkeypatch.setenv("MOYBYTE_NET_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("MOYBYTE_SESSION_DIR", str(tmp_path / "sessions"))
    monkeypatch.setattr(board_net, "SSH", [sys.executable, os.path.join(ROOT, "tests", "remote_peer.py")])
    monkeypatch.setattr(board_net, "_PERMITS", {})
    monkeypatch.setattr(board_net, "_lookup", lambda host: "192.0.2.7")
    monkeypatch.setenv("PEER_QUIET", "-1")
    monkeypatch.setenv("PEER_CLOCK", "23:15")
    monkeypatch.setenv("PEER_LOG", str(tmp_path / "log"))
    monkeypatch.setenv("PEER_ROOT", str(tmp_path / "carts"))
    (tmp_path / "carts").mkdir()
    board_net.remember("guition_p4", "somewhere.local", "ssh-ed25519 AAAA")
    return types.SimpleNamespace(dir=tmp_path, env=monkeypatch.setenv,
                                 log=lambda: (tmp_path / "log").read_text().splitlines())


def run(*argv):
    return board.main(["guition_p4", "--net", *argv])


def test_a_verb_prints_over_the_network_what_it_prints_by_the_cable(pc, capsys):
    assert run("py", "1 + 1", "ws.cart") == 0
    out = capsys.readouterr().out
    assert out.split("\n")[0].endswith("2") and "None" in out
    assert run("state", "--keys", "desk,cart") == 0
    assert capsys.readouterr().out == "desk        true\ncart        null\n"
    assert run("run", "Brick Siege", "--settle", "0") == 0
    assert "running Brick Siege" in capsys.readouterr().out
    assert run("swipe", "1", "2", "3", "4") == 0
    assert "swiped" in capsys.readouterr().out


def test_a_shell_line_goes_as_one_after_the_rules(pc, capfd):
    assert run("sh", "ls /", "false") == 0
    assert run("sh", "false") == 3
    assert run("log", "-n", "5") == 0
    out = capfd.readouterr().out
    assert "ran ls /\nfalse" in out and "ran log | tail -n 5" in out
    assert pc.log()[0] == "dev"
    pc.env("PEER_QUIET", "10")
    assert run("sh", "reboot") == 2
    assert "ran reboot" not in capfd.readouterr().out


def test_a_change_by_day_needs_the_owner_s_yes_and_a_read_does_not(pc, capsys):
    pc.env("PEER_CLOCK", "12:00")
    assert run("state") == 0
    for verb in (("py", "1"), ("run", "Brick Siege"), ("tap", "1", "2"), ("sh", "ls"), ("reboot",)):
        assert run(*verb) == 2, verb
        assert "--asked" in capsys.readouterr().err
    assert run("--asked", "py", "1") == 0
    for t, ok in (("06:59", 0), ("07:00", 2), ("21:59", 2), ("22:00", 0)):
        pc.env("PEER_CLOCK", t)
        assert run("py", "1") == ok, t


def test_nothing_happens_while_somebody_uses_the_console(pc, capsys):
    pc.env("PEER_QUIET", "42")
    for verb in (("state",), ("shot", "/dev/null"), ("--asked", "run", "Brick Siege")):
        assert run(*verb) == 2, verb
        assert "42 s ago" in capsys.readouterr().err
    assert run("--in-use", "state") == 0
    pc.env("PEER_QUIET", "-1")
    for doing, says in (("match", "another console"), ("music", "music"), ("sound", "sound")):
        pc.env("PEER_DOING", doing)
        assert run("shot", "/dev/null") == 2
        assert says in capsys.readouterr().err
        assert run("--in-use", "state") == 0
    pc.env("PEER_DOING", "-")
    pc.env("PEER_QUIET", "299")
    assert run("state") == 2
    pc.env("PEER_QUIET", "300")
    assert run("state") == 0


def test_only_a_named_verb_goes_over_the_network(pc, capsys):
    for verb in (("flash",), ("c6", "http://x/y"), ("soak",), ("tail", "1"), ("perf", "x"), ("pair",),
                 ("wait",), ("port",), ("addon",)):
        assert run(*verb) == 2, verb
        assert "does not go over the network" in capsys.readouterr().err
    assert not (pc.dir / "log").exists()            # none of them reached the console
    known = set(board.ON_THE_CONSOLE) | {"push", "reboot", "update status", "update try", "update keep", "update back"}
    assert set(board_net.READ + board_net.CHANGE) <= known


def test_a_tool_beside_board_py_opens_no_console(pc):
    import p4_autotest
    with pytest.raises(board_net.NetRefused, match="verb to check"):
        p4_autotest.P4Board("net:guition_p4", board_dir=board.boards()["guition_p4"])


def test_a_push_lands_the_folder_and_says_so(pc, capsys):
    cart = pc.dir / "hello.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text(json.dumps({"format": "moy-1", "title": "Hello", "id": "me.hello",
                                                    "runtime": "python"}))
    big = os.urandom(30000)
    (cart / "cover.bin").write_bytes(big)
    (cart / "empty.txt").write_bytes(b"")
    run("push", "--internal", str(cart))
    out = capsys.readouterr().out
    there = pc.dir / "carts" / "hello.moy"
    assert (there / "cover.bin").read_bytes() == big, out
    assert (there / "empty.txt").read_bytes() == b"" and "3 files written" in out
    run("push", "--internal", str(cart))
    assert "3 already current" in capsys.readouterr().out


def test_no_message_says_where_the_console_is(pc, capsys):
    for words, want in (
            ("ssh: connect to host somewhere.local port 22: No route to host", "No route"),
            ("ssh: connect to host 192.168.7.9 port 22: Connection refused", "refused"),
            ("moy@somewhere.local: Permission denied (publickey).", "Settings, Computers with SSH access"),
            ("Host key verification failed.", "another host key")):
        pc.env("PEER_FAIL", words)
        assert run("state") == 2
        err = capsys.readouterr().err
        assert want in err and "somewhere" not in err and "192.168" not in err, err


def test_the_console_s_own_reason_is_what_is_said(pc, capsys):
    pc.env("PEER_WHY", "Developer access is off: Settings, Computers with SSH access turns it on, at the console")
    assert run("state") == 2
    err = capsys.readouterr().err
    assert "guition_p4: Developer access is off: Settings, Computers with SSH access turns it on" in err, err


def test_a_console_not_paired_says_how(pc, capsys):
    assert board.main(["tdeck", "--net", "state"]) == 2
    assert "tools/board.py tdeck pair" in capsys.readouterr().err


def test_pairing_asks_the_console_and_keeps_its_key(pc, monkeypatch, capsys, ws):
    """`pair` by the cable: the PC's public key among those that wait, the
    console's host key pinned; never the private half."""
    from runtime.dev_channel import DevChannel
    from test_board_cli import Wire, Clock
    import p4_autotest
    S._write(ws, S.HOST_KEY, "")
    with open(S._path(ws, S.HOST_KEY), "wb") as f:
        f.write((11).to_bytes(4, "big") + b"ssh-ed25519" + (64).to_bytes(4, "big") + bytes(range(64)))
    wire = Wire.__new__(Wire)
    wire.ws, wire.clock, wire.ch = ws, Clock(), DevChannel(ws, ws.pointer)
    wire.to_host, wire.pending, wire.sent, wire.fps, wire.next_perf = b"", b"", [], [], 1e12
    b = p4_autotest.P4Board(None, board_dir=board.boards()["guition_p4"], ser=wire)
    monkeypatch.setattr(board, "attach", lambda *a, **k: b)
    assert board.main(["guition_p4", "pair", "--host", "elsewhere.local"]) == 0
    out = capsys.readouterr().out
    assert "Settings, Computers with SSH access, Add" in out and "elsewhere" not in out
    assert len(C.waiting(ws)) == 1 and C.keys(ws) == []
    assert "no password now" in out and C.password_in(ws) is False
    key_file = pc.dir / "cfg" / board_net.KEY
    assert oct(key_file.stat().st_mode & 0o777) == "0o600"
    assert not any("PRIVATE" in line for line in wire.sent)
    assert (pc.dir / "cfg" / board_net.HOSTS).read_text() == "moybyte-guition_p4 %s\n" % C.host_key(ws)
    assert board_net.console("guition_p4")["host"] == "elsewhere.local"
    C.admit(ws, C.waiting(ws)[0][0])
    C.set_password_in(ws, True)
    assert board.main(["guition_p4", "pair", "--keep-password"]) == 0 and C.password_in(ws) is True
    out = capsys.readouterr().out
    assert "lets this PC in already" in out and "SSH is off" not in out
    monkeypatch.setitem(S._state, "serving", False)
    assert board.main(["guition_p4", "pair"]) == 0 and "SSH is off now" in capsys.readouterr().out
    assert board_net.console("guition_p4")["host"] == S.hostname(ws) + ".local"


def test_a_name_that_goes_unheard_leaves_the_address_it_had(pc, monkeypatch):
    asked = []

    def answer(host):
        asked.append(host)
        if len(asked) == 3:
            return "192.0.2.9"
        raise OSError("not known")
    monkeypatch.setattr(board_net, "_lookup", answer)
    monkeypatch.setattr(board_net, "time", types.SimpleNamespace(sleep=lambda s: None))
    assert board_net.address("guition_p4") == "192.0.2.9" and len(asked) == 3
    assert board_net.address("guition_p4") == "192.0.2.9" and len(asked) == 4
    assert board_net.argv("guition_p4")[-1] == "moy@192.0.2.9"
