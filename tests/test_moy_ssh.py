"""The SSH server (native/moy_ssh) on the host: the board's server, its face
and shell (native/moy_tty over native/moy_sh's board table, the VM stopped) built
with the host's compiler (host/ssh_main.c), and a real OpenSSH client and
ssh-copy-id against it.

What it holds (docs/os_2026-11.md phase 4, item 1): a session that signs in
by neither a password nor a key is refused, and so is every session while no
password is set; a password signs in and a wrong one is refused; a key that
ssh-copy-id installed signs in; `password_auth = no` in system/ssh refuses
the password and still takes the key. Past the sign-in: an `exec` runs on the
shell with the channel as its stdin and ends with its status; a terminal
session is the face's line discipline; `top` and `edit` run on the
alternate screen; an exec that leaves its stdin unread still sends its
output whole; and a session's every allocation goes when it ends. The
run (moy_ssh_run.c): `passwd -d` over SSH stops the server once its session
ends, its tasks report parked only after it, and `passwd x` in the same
session withdraws that stop. A new connection that signs in ends the
session served, whose terminal reads why, and is served in turn; a wrong
password or a connection that never signs in ends nothing. While the web
terminal holds the face, a session reads why and ends with status 1.
"""

import fcntl
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import termios
import time

import pytest

import test_moy_sh as SH
from net_ports import free_port
from runtime.host import seal_binding

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD = os.path.join(ROOT, "native", "moy_ssh")
DB = os.path.join(MOD, "dropbear")
TTY = os.path.join(ROOT, "native", "moy_tty")
TTY_SOURCES = ("moy_tty.c", "moy_tty_sys.c", "moy_tty_sh.c", "moy_tty_ws.c", "moy_tty_live.c",
               "moy_tty_sftp.c")
PASSWORD = "moybyte-test"
SALT = "00112233445566778899aabbccddeeff"
FILES = "sd/moybyte/files"

pytestmark = pytest.mark.skipif(
    shutil.which("cc") is None or shutil.which("ssh") is None
    or shutil.which("ssh-keygen") is None,
    reason="needs a C compiler and OpenSSH's client")


def _cflags():
    """The flags the board's build gives Dropbear and the face."""
    native = os.path.join(ROOT, "native")
    return ["-Os", "-ffunction-sections", "-fdata-sections", "-w", "-g",
            "-include", os.path.join(MOD, "port", "moy_ssh_names.h"),
            "-I" + os.path.join(MOD, "port"), "-I" + MOD,
            "-I" + os.path.join(DB, "src"),
            "-I" + os.path.join(DB, "libtomcrypt", "src", "headers"),
            "-I" + os.path.join(DB, "libtommath"),
            "-I" + TTY, "-I" + os.path.join(native, "moy_net"),
            "-I" + os.path.join(native, "moy_sh"), "-I" + os.path.join(native, "moy_store"),
            "-I" + os.path.join(native, "moy_kernel"),
            "-DDROPBEAR_SERVER", "-DDROPBEAR_CLIENT", "-DLOCALOPTIONS_H_EXISTS", "-DLTC_SOURCE",
            "-D_GNU_SOURCE", "-U_FORTIFY_SOURCE", "-D_FORTIFY_SOURCE=0"]


def _build(out, face=()):
    """The server (ssh_main), `face` the flags its face's shell (moy_tty_sh.c)
    adds, and beside it ssh_main_plain: a board's with no
    toolkit (the Zeros'), the console's palette its own file
    (moy_sh_palette.c). (Their face's 12 KiB arena is a 32-bit board's:
    dash's blocks on this 64-bit host need 14.)"""
    cc = shutil.which("cc")
    shell = [o for o in SH._objects(cc, str(out))
             if os.path.basename(o) not in ("sh_main.o", "board_main.o")]
    srcs = [os.path.join(d, f) for top in ("src", "libtommath", "libtomcrypt")
            for d, _dirs, files in os.walk(os.path.join(DB, top))
            for f in files if f.endswith(".c")]
    srcs += [os.path.join(MOD, f)
             for f in ("moy_ssh.c", "moy_ssh_run.c", "moy_ssh_cli.c", "host/ssh_main.c")]
    srcs += [os.path.join(TTY, f) for f in TTY_SOURCES]
    flags = _cflags()
    objs, procs = [], []
    for i, src in enumerate(srcs):
        obj = str(out / ("ssh%d.o" % i))
        f = list(flags)
        if "/libtomcrypt/" not in src:
            f.remove("-DLTC_SOURCE")
        if src.endswith("moy_tty_sh.c"):
            f += list(face)
        procs.append(subprocess.Popen([cc] + f + ["-c", src, "-o", obj]))
        objs.append(obj)
    palette = str(out / "ssh_palette.o")
    procs.append(subprocess.Popen([cc, "-c", os.path.join(SH.SH, "moy_sh_palette.c"),
                                   "-o", palette]))
    assert all(p.wait() == 0 for p in procs)
    link = [cc] + SH.CFLAGS + ["-Wl,--gc-sections", "-Wl,--wrap=moy_tty_pair", "-Wl,--wrap=send"]
    exe = str(out / "ssh_main")
    subprocess.run(link + ["-o", exe] + objs + shell
                   + [seal_binding.archive(), "-lpthread"], check=True)
    subprocess.run(link + ["-o", exe + "_plain"] + objs + [palette]
                   + [o for o in shell if os.path.basename(o) != "moy_ui_tables.o"]
                   + [seal_binding.archive(), "-lpthread"], check=True)
    return exe


@pytest.fixture(scope="module")
def built(tmp_path_factory, once):
    """A folder of this worker's, and the server, built once a run."""
    exe = once("moy_ssh", lambda: _build(tmp_path_factory.mktemp("moy_ssh_exe")))
    return tmp_path_factory.mktemp("moy_ssh"), exe


@pytest.fixture(scope="module")
def straight(tmp_path_factory):
    """A server whose face shows a full-screen app straight, as a board without
    PSRAM builds it (native/moy_tty/moy_tty_sh.c's MOY_TTY_STRAIGHT)."""
    out = tmp_path_factory.mktemp("moy_ssh_straight")
    h = serve(_build(out, face=["-DMOY_TTY_STRAIGHT=1"]), out / "main")
    yield h
    end(h)


def serve(exe, out, store="sd/moybyte"):
    """A server of its own over a fresh tree whose console keeps its store in
    `store` (the card's, or "moy": the internal flash's), its password
    PASSWORD."""
    tree = out / "tree"
    system = tree / store / "system"
    system.mkdir(parents=True)
    for sub in ("carts", "files"):
        (tree / store / sub).mkdir(parents=True)
    port = free_port()
    out.mkdir(parents=True, exist_ok=True)
    # Appended to: the server writes through this handle's open file, whose
    # offset the test's seek(0) moves, so a line it wrote between a seek and
    # the read after it would land over the log's start and be lost.
    (out / "server.log").write_text("")
    log = open(out / "server.log", "a+")
    env = dict(os.environ, MOY_SH_ROOT=str(tree), ASAN_OPTIONS="detect_leaks=0")
    server = subprocess.Popen([exe, str(port), str(system)], stdin=subprocess.PIPE, stdout=log,
                              stderr=subprocess.STDOUT, env=env)
    for _ in range(200):
        log.seek(0)
        if "listening" in log.read():
            break
        time.sleep(0.05)
    home = out / "home"
    (home / ".ssh").mkdir(parents=True)
    askpass = out / "askpass.sh"
    askpass.write_text("#!/bin/sh\necho \"$MOY_SSH_PW\"\n")
    askpass.chmod(0o700)
    key = home / ".ssh" / "id_ed25519"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    h = {"port": port, "askpass": askpass, "log": log, "system": system, "home": home,
         "key": key, "out": out, "server": server}
    set_password(h, PASSWORD)
    return h


def end(h):
    h["server"].kill()
    h["server"].wait()
    h["server"].stdin.close()
    h["log"].close()


def say(h, line, answer, wait=10.0):
    """`line` to the harness's standard input; its `answer` line, once the
    log has it."""
    def log():
        with open(h["log"].name) as f:
            return f.read()
    seen = log().count(answer)
    h["server"].stdin.write(line.encode() + b"\n")
    h["server"].stdin.flush()
    deadline = time.time() + wait
    while time.time() < deadline:
        text = log()
        if text.count(answer) > seen:
            return text[text.rindex(answer):].split("\n", 1)[0]
        time.sleep(0.05)
    raise AssertionError("the harness never answered %r to %r" % (answer, line))


@pytest.fixture(scope="module")
def harness(built):
    out, exe = built
    h = serve(exe, out / "main")
    yield h
    end(h)


def hashed(password):
    """The password's record (moy_seal.h's THE PASSWORD), as passwd writes it."""
    from runtime.host import net_binding
    return net_binding.pw_hash(password, SALT)


def set_password(h, password):
    p = h["system"] / "password"
    if password is None:
        if p.exists():
            p.unlink()
    else:
        p.write_text(hashed(password) + "\n")


def options(h):
    return ["-p", str(h["port"]), "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
            "-o", "NumberOfPasswordPrompts=1", "-F", "/dev/null"]


def env_of(h, password):
    return dict(os.environ, SSH_ASKPASS=str(h["askpass"]), SSH_ASKPASS_REQUIRE="force",
                DISPLAY="moy", MOY_SSH_PW=password or "", HOME=str(h["home"]))


def ssh(h, password, *args, key=False, methods=None, stdin=None, timeout=30):
    auth = ["-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password"]
    if key:
        auth = ["-i", str(h["key"]), "-o", "IdentitiesOnly=yes",
                "-o", "PreferredAuthentications=publickey"]
    if methods is not None:
        auth = ["-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=" + methods]
    cmd = ["ssh"] + options(h) + auth + list(args)
    return subprocess.run(cmd, env=env_of(h, password), input=stdin, capture_output=True,
                          timeout=timeout,
                          stdin=None if stdin is not None else subprocess.DEVNULL)


def stats(h, wait=10.0):
    """The harness's last whole STATS line: a loaded host reads the log
    before the first one is out, or while one is being written."""
    deadline = time.time() + wait
    while True:
        h["log"].seek(0)
        lines = [l for l in h["log"].read().splitlines(True)
                 if l.startswith("STATS ") and l.endswith("\n")]
        if lines or time.time() >= deadline:
            return dict(kv.split("=") for kv in lines[-1].split()[1:]) if lines else {}
        time.sleep(0.05)


def test_a_session_that_does_not_sign_in_is_refused(harness):
    r = ssh(harness, None, "moy@127.0.0.1", "ls", methods="none,keyboard-interactive")
    assert r.returncode == 255
    assert b"Permission denied" in r.stderr
    r = ssh(harness, "not-it", "moy@127.0.0.1", "ls")
    assert r.returncode == 255
    assert b"Permission denied" in r.stderr


def test_a_connection_that_does_not_sign_in_is_closed_within_thirty_seconds(tmp_path):
    """The server serves one session at a time and lets one more sign in
    beside it, so one that never signs in holds its place until Dropbear's
    AUTH_TIMEOUT; the port's options set it, and Dropbear's own default
    (300 s) must not win."""
    src = tmp_path / "t.c"
    src.write_text('#include "includes.h"\n')
    flags = [f for f in _cflags() if f != "-DLTC_SOURCE"]
    r = subprocess.run([shutil.which("cc")] + flags + ["-E", "-dM", str(src)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    got = [ln.split()[2] for ln in r.stdout.splitlines()
           if ln.startswith("#define AUTH_TIMEOUT ")]
    assert got and 0 < int(got[0]) <= 30


def test_with_no_password_set_there_is_no_ssh(harness):
    set_password(harness, None)
    try:
        r = ssh(harness, PASSWORD, "moy@127.0.0.1", "echo in")
        assert r.returncode == 255
        assert b"in" not in r.stdout
    finally:
        set_password(harness, PASSWORD)


def test_a_password_signs_in_and_an_exec_runs_on_the_shell(harness):
    r = ssh(harness, PASSWORD, "moy@127.0.0.1", "ls /")
    assert r.returncode == 0, r.stderr
    assert b"etc/" in r.stdout.split()
    r = ssh(harness, PASSWORD, "moy@127.0.0.1", "exit 3")
    assert r.returncode == 3


def test_an_exec_reads_the_channel_as_its_stdin(harness):
    r = ssh(harness, PASSWORD, "moy@127.0.0.1", "cat > /etc/note && wc -l /etc/note",
            stdin=b"one\ntwo\n")
    assert r.returncode == 0, r.stderr
    assert (harness["system"] / "note").read_bytes() == b"one\ntwo\n"
    assert b"2" in r.stdout


def test_a_large_exec_s_output_arrives_whole_to_a_fast_and_a_slow_reader(harness):
    """The status is reaped while the output's tail is still crossing the
    pair (ssh_main.c's loopback): the channel reads it to the face's close."""
    data = os.urandom(1 << 20)
    (harness["system"] / "big").write_bytes(data)
    for _ in range(3):
        r = ssh(harness, PASSWORD, "moy@127.0.0.1", "cat /etc/big")
        assert r.returncode == 0, r.stderr
        assert len(r.stdout) == len(data) and r.stdout == data
    cmd = ["ssh"] + options(harness) + ["-o", "PubkeyAuthentication=no",
                                        "moy@127.0.0.1", "cat /etc/big"]
    slow = " ".join("'%s'" % c for c in cmd) + " | (sleep 0.5; cat)"
    r = subprocess.run(["sh", "-c", slow], env=env_of(harness, PASSWORD), capture_output=True,
                       timeout=60, stdin=subprocess.DEVNULL)
    assert r.stdout == data, len(r.stdout)
    (harness["system"] / "big").unlink()


def test_an_exec_that_leaves_its_stdin_unread_still_sends_its_output_whole(harness):
    """`ssh host 'cat /etc/big' < bigfile`: the client's bytes the command
    never read are still in the face's end when it ends. lwIP answers a close
    with bytes unread with a reset that drops the output not yet sent (the
    harness's pair does too), so the face drains to Dropbear's half-close."""
    junk = os.urandom(1 << 20)
    for size in (1 << 20, 20000):
        data = os.urandom(size)
        (harness["system"] / "big").write_bytes(data)
        for _ in range(3):
            r = ssh(harness, PASSWORD, "moy@127.0.0.1", "cat /etc/big", stdin=junk, timeout=60)
            assert r.returncode == 0, r.stderr
            assert len(r.stdout) == len(data) and r.stdout == data, len(r.stdout)
    (harness["system"] / "big").unlink()


def test_ssh_copy_id_installs_a_key_that_signs_in(harness):
    keys = harness["system"] / "authorized_keys"
    if keys.exists():
        keys.unlink()
    assert ssh(harness, "", "moy@127.0.0.1", "echo in", key=True).returncode == 255
    r = subprocess.run(["ssh-copy-id", "-i", str(harness["key"]) + ".pub"] + options(harness)
                       + ["moy@127.0.0.1"], env=env_of(harness, PASSWORD),
                       capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr
    pub = (harness["key"].parent / "id_ed25519.pub").read_text().strip()
    assert keys.read_text().strip() == pub
    r = ssh(harness, "", "moy@127.0.0.1", "echo in", key=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout == b"in\n"


# What a current ssh-copy-id (OpenSSH 9.x and later) runs on the server: no
# Dropbear case, the home's .ssh/authorized_keys, found through uname, dirname
# and tail's byte count. Kept as text so the test needs no particular client.
CURRENT_INSTALL = (
    "exec sh -c 'cd; umask 077; AUTH_KEY_FILE=\".ssh/authorized_keys\"; "
    "[ -f /etc/openwrt_release ] && [ \"$LOGNAME\" = \"root\" ] && "
    "AUTH_KEY_FILE=/etc/dropbear/authorized_keys; "
    "[ \"`uname -s`\" = \"Haiku\" ] && AUTH_KEY_FILE=config/settings/ssh/authorized_keys; "
    "AUTH_KEY_DIR=`dirname \"${AUTH_KEY_FILE}\"`; "
    "mkdir -p \"${AUTH_KEY_DIR}\" && "
    "{ [ -z \"`tail -1c \"${AUTH_KEY_FILE}\" 2>/dev/null`\" ] || "
    "echo >> \"${AUTH_KEY_FILE}\" || exit 1; } && "
    "cat >> \"${AUTH_KEY_FILE}\" || exit 1; "
    "if type restorecon >/dev/null 2>&1; then restorecon -F \"${AUTH_KEY_DIR}\" \"${AUTH_KEY_FILE}\"; fi'"
)


def test_a_current_ssh_copy_id_installs_its_key_where_the_server_reads(harness):
    keys = harness["system"] / "authorized_keys"
    keys.write_text("ssh-ed25519 AAAAold old@laptop")     # no trailing newline
    pub = (harness["key"].parent / "id_ed25519.pub").read_text().strip()
    r = ssh(harness, PASSWORD, "moy@127.0.0.1", CURRENT_INSTALL, stdin=(pub + "\n").encode())
    assert r.returncode == 0, r.stdout + r.stderr
    assert keys.read_text() == "ssh-ed25519 AAAAold old@laptop\n" + pub + "\n"
    r = ssh(harness, "", "moy@127.0.0.1", "echo in", key=True)
    assert r.returncode == 0, r.stderr
    keys.unlink()


def test_a_session_starts_in_the_files_folder_and_the_root_lists_what_is_there(harness):
    (harness["out"] / "tree" / "asdf.txt").write_text("hi\n")
    r = ssh(harness, PASSWORD, "moy@127.0.0.1", "pwd; echo $HOME; ls /")
    assert r.returncode == 0, r.stderr
    assert r.stdout.decode().split("\n")[:3] == ["/" + FILES, "/" + FILES,
                                                  "asdf.txt  bin/  dev/  etc/  proc/  sd/"]


def test_with_no_card_the_session_and_ssh_copy_id_use_the_internal_store(built, tmp_path):
    """No card: the console's store is the internal flash's (/moy), so a
    session starts in /moy/files, /etc is /moy/system, and ssh-copy-id's key
    lands in the folder the server signs in from."""
    _out, exe = built
    h = serve(exe, tmp_path, store="moy")
    try:
        assert h["system"] == tmp_path / "tree" / "moy" / "system"
        r = ssh(h, PASSWORD, "moy@127.0.0.1", "pwd; grep -c moy2 /etc/password")
        assert r.returncode == 0, r.stderr
        assert r.stdout.decode().split("\n")[:2] == ["/moy/files", "1"]
        pub = (h["key"].parent / "id_ed25519.pub").read_text().strip()
        r = ssh(h, PASSWORD, "moy@127.0.0.1", CURRENT_INSTALL, stdin=(pub + "\n").encode())
        assert r.returncode == 0, r.stdout + r.stderr
        assert (h["system"] / "authorized_keys").read_text() == pub + "\n"
        r = ssh(h, "", "moy@127.0.0.1", "echo in", key=True)
        assert r.returncode == 0 and r.stdout == b"in\n", r.stderr
    finally:
        end(h)


@pytest.mark.parametrize("said", ["no", "No", "off"])
def test_password_auth_no_refuses_the_password_and_keeps_the_key(harness, said):
    keys = harness["system"] / "authorized_keys"
    keys.write_text((harness["key"].parent / "id_ed25519.pub").read_text())
    conf = harness["system"] / "ssh"
    conf.write_text("# sshd_config-like\npassword_auth = %s\n" % said)
    try:
        r = ssh(harness, PASSWORD, "moy@127.0.0.1", "echo in")
        assert r.returncode == 255
        assert b"Permission denied" in r.stderr
        r = ssh(harness, "", "moy@127.0.0.1", "echo in", key=True)
        assert r.returncode == 0, r.stderr
    finally:
        conf.write_text("password_auth = yes\n")
    assert ssh(harness, PASSWORD, "moy@127.0.0.1", "echo in").returncode == 0


PROMPT = b"$ "          # the shell's PS1 ends so (moy_sh.c, `${PWD##*/}$ `)


def _read(fd, out, span):
    """What the session's `fd` writes in the next `span` seconds, onto `out`;
    False once it has closed."""
    end = time.monotonic() + span
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return True
        if select.select([fd], [], [], min(left, 0.05))[0]:
            got = os.read(fd, 65536)
            if not got:
                return False
            out += got


def _until(fd, out, want, at=0, wait=15.0):
    """Read `fd` onto `out` until `want` (bytes, or a function answering
    True) holds of what came after offset `at`."""
    end = time.monotonic() + wait
    held = (lambda: want()) if callable(want) else (lambda: want in out[at:])
    while not held():
        if time.monotonic() >= end or not (_read(fd, out, 0.05) or held()):
            raise AssertionError("no %r in %r" % (want, bytes(out[at:])))


def terminal(h, steps):
    """A `-tt` session, its first prompt waited for, fed `steps`, each
    (bytes, until): what to wait for once they are written -- bytes the
    session writes after them, a function of the store answering True, a
    span in seconds where the span itself is what a test measures, or None
    where nothing shows (the next bytes follow in order on the stream)."""
    r = subprocess.Popen(["ssh"] + options(h) + [
        "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password",
        "-tt", "moy@127.0.0.1"], env=env_of(h, PASSWORD), stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    fd, out = r.stdout.fileno(), bytearray()
    try:
        _until(fd, out, PROMPT)
        for chunk, until in steps:
            at = len(out)
            r.stdin.write(chunk)
            r.stdin.flush()
            if isinstance(until, float):
                _read(fd, out, until)
            elif until is not None:
                _until(fd, out, until, at)
        rest, _err = r.communicate(timeout=20)
    finally:
        if r.poll() is None:
            r.kill()
    return bytes(out) + rest


def sized_terminal(h, cols, rows, chunks):
    """terminal()'s session from a terminal of `cols` x `rows` (a pty), which
    the client's pty-req names; the session ends at its `exit`."""
    master, slave = os.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    r = subprocess.Popen(["ssh"] + options(h) + [
        "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password",
        "-tt", "moy@127.0.0.1"], env=env_of(h, PASSWORD), stdin=slave, stdout=slave,
        stderr=slave, start_new_session=True)
    os.close(slave)
    out = b""

    def read_for(secs):
        nonlocal out
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if select.select([master], [], [], 0.05)[0]:
                try:
                    out += os.read(master, 65536)
                except OSError:         # the client has gone: its pty is closed
                    return
    try:
        read_for(1.0)
        for chunk, wait in chunks:
            os.write(master, chunk)
            read_for(wait)
        r.wait(timeout=20)
        read_for(0.2)
    finally:
        r.kill()
        os.close(master)
    return out


def beside(out):
    """neofetch's lines with the SGR left out, and the one that says Board."""
    shown = re.sub(r"\x1b\[[0-9;]*m", "", out.decode("utf-8", "replace")).split("\r\n")
    return shown, next(ln for ln in shown if "Board: " in ln)


def test_neofetch_draws_moy_in_colour_beside_the_rows_from_44_columns(harness):
    """Moy is 15 columns, three more to the rows: from 44 columns (the
    T-Deck's Terminal) he stands beside them, as the client's pty-req sizes
    the face; on 43 the rows go alone."""
    out = sized_terminal(harness, 44, 30, [(b"neofetch\r", 1.0), (b"exit\r", 0.5)])
    shown, board = beside(out)
    assert board.index("Board: ") == 18 and "\u2588" in board[:15], shown
    assert b"\x1b[38;2;" in out
    out = sized_terminal(harness, 43, 30, [(b"neofetch\r", 1.0), (b"exit\r", 0.5)])
    shown, board = beside(out)
    assert board.startswith("Board: "), shown


def test_without_a_toolkit_neofetch_draws_moy_in_colour_beside_the_rows(built, tmp_path):
    """The Zeros' build (ssh_main_plain): no toolkit, the palette its own
    file, so Moy is drawn in the console's colours as on every console."""
    _out, exe = built
    h = serve(exe + "_plain", tmp_path)
    try:
        out = sized_terminal(h, 80, 30, [(b"neofetch\r", 1.0), (b"exit\r", 0.5)])
    finally:
        end(h)
    shown, board = beside(out)
    assert board.index("Board: ") == 18 and "\u2588" in board[:15], shown
    assert b"\x1b[38;2;131;118;156m" in out          # his body, the palette's 13


def test_a_terminal_session_is_the_face_s_line_discipline(harness):
    out = terminal(harness, ((b"echo hi\r", PROMPT), (b"ech\x7fho abd\r", PROMPT),
                             (b"sleep 5\r", b"sleep 5\r\n"), (b"\x03", PROMPT),
                             (b"exit\r", None)))
    assert b"echo hi\r\nhi\r\n" in out, out
    assert b"ech\b \bho abd\r\nabd\r\n" in out, out
    assert b"^C\r\n" in out, out


def test_a_secret_question_is_answered_unseen_and_kept_from_the_history(harness):
    """A role's secret question (the harness's `pkg ask`, pkg's password's
    stand-in) is a terminal session's prompt; what is typed to it is echoed by nothing, its
    erase moves nothing, Up while it is asked brings nothing back, and the
    line that asked runs again with the answer -- which Up after it does not
    bring back either."""
    out = terminal(harness, ((b"pkg ask\r", b"Password: "), (b"hunter22", None),
                             (b"\x1b[A", None), (b"\x7f", None), (b"2\r", PROMPT),
                             (b"\x1b[A", b"pkg ask"), (b"\x03", PROMPT), (b"exit\r", None)))
    assert b"hunter2" not in out, out
    assert b"Password: \r\n" in out and b"\b \b" not in out, out
    assert out.count(b"pkg ask") == 2, "the line typed, and Up's line after the answer: %r" % out
    harness["log"].seek(0)
    assert "ANSWER hunter22\n" in harness["log"].read()
    r = ssh(harness, PASSWORD, "moy@127.0.0.1", "pkg ask")
    assert r.returncode == 1 and b"Password" not in r.stdout, \
        "an exec asks no questions: its command reads its answers from stdin"


def test_an_exec_with_a_terminal_answers_its_command_s_question_there(harness):
    """`ssh -t host CMD`: a question CMD asks is the terminal's prompt, its
    answer typed unseen, and the session ends once the line asks nothing."""
    r = subprocess.Popen(["ssh"] + options(harness) + [
        "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password",
        "-tt", "moy@127.0.0.1", "pkg ask"], env=env_of(harness, PASSWORD),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    fd, head = r.stdout.fileno(), bytearray()
    try:
        _until(fd, head, b"Password: ")
        r.stdin.write(b"sesame42\r")
        r.stdin.flush()
        r.wait(timeout=20)              # the session ends by itself, its stdin still open
        rest, _err = r.communicate(timeout=20)
    finally:
        if r.poll() is None:
            r.kill()
    out = bytes(head) + rest
    assert r.returncode == 0, out
    assert b"Password: " in out and b"sesame" not in out, out
    harness["log"].seek(0)
    assert "ANSWER sesame42\n" in harness["log"].read()


def test_tab_completes_a_command_and_a_path_and_lists_what_it_cannot_choose(harness):
    """Tab is the Terminal's completion (moy_sh_cands): a command's name, a
    path's from its folder, and with nothing more to share the names listed
    under the line, the prompt and the line drawn again."""
    tree = harness["out"] / "tree" / FILES
    (tree / "tabby.txt").write_text("purr\n")
    (tree / "tabs").mkdir(exist_ok=True)
    (tree / "tabs" / "one.txt").write_text("1\n")
    (tree / "tabs" / "two.txt").write_text("2\n")
    try:
        out = terminal(harness, ((b"neofe\t\r", PROMPT), (b"cat tabb\t\r", PROMPT),
                                 (b"ls tabs/\t", b"two.txt\r\n"), (b"\x03", PROMPT),
                                 (b"exit\r", None)))
        assert b"neofetch \r\n" in out, out
        assert b"cat tabby.txt \r\npurr\r\n" in out, out
        assert b"one.txt  two.txt\r\n" in out, out
    finally:
        (tree / "tabby.txt").unlink()
        for n in ("one.txt", "two.txt"):
            (tree / "tabs" / n).unlink()
        (tree / "tabs").rmdir()


def test_a_command_s_output_leaves_the_face_in_few_segments_run_after_run(harness):
    """Each send on the face's end is a segment on a board's loopback (TCP_NODELAY),
    which queues at most LWIP_LOOPBACK_MAX_PBUFS (8) and drops the rest: neofetch
    written a few bytes at a time stopped after 379 bytes the second time it ran
    in one session. The face gathers a command's output and sends it in pieces of
    up to OUT_BYTES."""
    n = int(stats(harness)["ended"])
    sends = int(stats(harness).get("face_sends", 0))
    lines = (b"neofetch\r", b"neofetch\r", b"exit\r")
    out = terminal(harness, [(line, PROMPT) for line in lines[:-1]] + [(lines[-1], None)])
    s = ended(harness, n + 1)
    assert out.count(b"lab (192.168.1.2)") == 2, out
    assert out.count(b"moy_sh (dash)") == 2, out
    # the client sends a key a packet, and each key's echo is a send of its own
    keys = sum(len(line) for line in lines)
    used = int(s["face_sends"]) - sends - keys
    assert used <= 8, "%d sends for two neofetches (about 2 KB each) and their prompts" % used


def _sends_for(h, chunks):
    n = int(stats(h)["ended"])
    before = int(stats(h).get("face_sends", 0))
    out = terminal(h, chunks)
    return out, int(ended(h, n + 1)["face_sends"]) - before


@pytest.mark.serial             # two sessions' sends compared: a loaded PC splits one's start over more 250 ms ticks
def test_a_still_full_screen_app_sends_nothing_while_it_waits(harness):
    """The face shows a full-screen app each 250 ms tick: its changed rows,
    then its cursor only where the cursor moved. The two idle seconds are
    what is measured."""
    (harness["system"] / "still").write_text("hello\n")
    short, n_short = _sends_for(harness, ((b"edit /etc/still\r", b"hello"),
                                          (b"\x18", PROMPT), (b"exit\r", None)))
    long_, n_long = _sends_for(harness, ((b"edit /etc/still\r", b"hello"), (b"", 2.0),
                                         (b"\x18", PROMPT), (b"exit\r", None)))
    assert b"hello" in short and b"hello" in long_
    assert n_long - n_short <= 1, "%d sends over two idle seconds" % (n_long - n_short)


def test_top_and_edit_run_on_the_alternate_screen(harness):
    memo = harness["system"] / "memo"
    memo.write_text("hello\n")
    out = terminal(harness, ((b"top\r", b"PID"), (b"q", PROMPT), (b"edit /etc/memo\r", b"hello"),
                             (b"X", None), (b"\x13", lambda: memo.read_text() == "Xhello\n"),
                             (b"\x18", PROMPT), (b"exit\r", None)))
    assert out.count(b"\x1b[?1049h") >= 2, out
    assert out.count(b"\x1b[?1049l") >= 2, out
    assert b"PID" in out or b"pid" in out, out
    assert (harness["system"] / "memo").read_text() == "Xhello\n"
    # their titles in the palette's accent (base 12), never an ANSI ink
    assert out.count(b"\x1b[38;2;41;173;255m") >= 2, out
    assert not re.search(rb"\x1b\[[0-9;]*\b(3[0-7]|9[0-7])m", out), out


def test_a_straight_face_shows_its_apps_as_they_write_and_they_save(straight):
    """Where there is no PSRAM the face keeps no grid (moy_tty_sh.c,
    MOY_TTY_STRAIGHT): `edit`, `vi` and `top` open on the alternate screen
    and leave it, each step's writes inside a synchronized update that ends,
    and what is typed saves."""
    memo = straight["system"] / "memo"
    memo.write_text("hello\n")
    # vi takes an Esc alone only once its wait for the rest of a sequence has
    # passed, so the half second after it is the key's own
    out = terminal(straight, ((b"edit /etc/memo\r", b"hello"), (b"X", None),
                              (b"\x13", lambda: memo.read_text() == "Xhello\n"),
                              (b"\x18", PROMPT), (b"vi /etc/memo\r", b"Xhello"), (b"A!", None),
                              (b"\x1b", 0.5), (b":wq\r", PROMPT), (b"top\r", b"PID"),
                              (b"q", PROMPT), (b"exit\r", None)))
    assert out.count(b"\x1b[?1049h") == 3 and out.count(b"\x1b[?1049l") == 3, out
    begun, ended_ = out.count(b"\x1b[?2026h"), out.count(b"\x1b[?2026l")
    assert begun == ended_ and begun >= 6, out
    assert b"Xhello" in out and b"PID" in out, out
    assert memo.read_text() == "Xhello!\n"
    # what an app wrote last is on its own screen: the prompt after takes no mark
    assert b"\x1b[0;7m%" not in out, out


def ended(h, n, wait=10.0):
    """The STATS line once the server has ended `n` connections: a client
    returns at the channel's close, before the server has let its session
    go."""
    deadline = time.time() + wait
    while time.time() < deadline:
        s = stats(h)
        if int(s.get("ended", -1)) >= n:
            return s
        time.sleep(0.05)
    raise AssertionError("the server ended %s connections, not %d" % (stats(h).get("ended"), n))


def settled(h, quiet=0.5, wait=10.0):
    """The STATS line once no connection has ended for `quiet` seconds: the
    harness prints one per event, and a connection an earlier test left
    closing can end after a count was read."""
    deadline = time.time() + wait
    last, since = stats(h), time.time()
    while time.time() < deadline:
        time.sleep(0.05)
        s = stats(h)
        if s != last:
            last, since = s, time.time()
        elif time.time() - since >= quiet:
            return s
    return last


def test_every_session_gives_back_what_it_took(harness):
    n = int(settled(harness)["ended"])
    for i in range(3):
        assert ssh(harness, PASSWORD, "moy@127.0.0.1", "echo %d" % i).returncode == 0
    ended(harness, n + 3)
    held = int(settled(harness)["heap_now"])
    for i in range(3):
        assert ssh(harness, PASSWORD, "moy@127.0.0.1", "ls / | wc -l").returncode == 0
    ended(harness, n + 6)
    s = settled(harness)
    assert int(s["heap_now"]) == held
    assert int(s["session_peak"]) > 0


def opened(h):
    """A `-tt` session left open at its first prompt: its process, stdin
    still the test's, its output from after the prompt on."""
    p = subprocess.Popen(["ssh"] + options(h) + [
        "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password",
        "-tt", "moy@127.0.0.1"], env=env_of(h, PASSWORD), stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    head = bytearray()
    try:
        _until(p.stdout.fileno(), head, PROMPT)
    except AssertionError:
        p.kill()
        raise AssertionError(bytes(head) + p.communicate()[0])
    return p


TAKEN = b"another session signed in; this one is closing"


def test_a_new_sign_in_ends_the_session_served_and_tells_its_terminal_why(harness):
    n = int(settled(harness)["ended"])
    held = int(settled(harness)["heap_now"])
    first = opened(harness)
    try:
        r = ssh(harness, PASSWORD, "moy@127.0.0.1", "echo second")
        assert r.returncode == 0, r.stderr
        assert b"second" in r.stdout
        out, _ = first.communicate(timeout=10)
    finally:
        if first.poll() is None:
            first.kill()
    assert TAKEN in out, out
    ended(harness, n + 2)
    assert int(settled(harness)["heap_now"]) == held


def test_a_wrong_password_or_a_silent_connection_ends_nobody(harness):
    first = opened(harness)
    try:
        r = ssh(harness, "not-it", "moy@127.0.0.1", "echo second")
        assert r.returncode == 255 and b"Permission denied" in r.stderr
        with socket.create_connection(("127.0.0.1", harness["port"]), timeout=5) as c:
            c.recv(64)                  # its banner: the server took it beside the first
            # the first session answers while the silent one is held
            first.stdin.write(b"echo still here\r")
            first.stdin.flush()
            seen = bytearray()
            _until(first.stdout.fileno(), seen, b"still here\r\n")
        assert first.poll() is None
        first.stdin.write(b"exit\r")
        first.stdin.flush()
        out = bytes(seen) + first.communicate(timeout=10)[0]
    finally:
        if first.poll() is None:
            first.kill()
    assert b"still here" in out and TAKEN not in out, out


def test_the_session_that_took_over_is_taken_over_in_turn(harness):
    first = opened(harness)
    second = opened(harness)
    try:
        out, _ = first.communicate(timeout=10)
        assert TAKEN in out, out
        r = ssh(harness, PASSWORD, "moy@127.0.0.1", "echo third")
        assert r.returncode == 0 and b"third" in r.stdout, r.stderr
        out, _ = second.communicate(timeout=10)
        assert TAKEN in out, out
    finally:
        for p in (first, second):
            if p.poll() is None:
                p.kill()


def test_a_takeover_serves_on_the_session_globals_made_at_start(harness):
    """THE TAKEOVER'S PAIR (native/moy_ssh/moy_ssh.c): a second sign-in runs
    on the spare pair of session globals the server made at its start, and
    the pair it retires becomes the spare, so after each takeover the served
    globals are one of the two kept pairs, never a pair made mid-session (on
    a board without PSRAM that pair cut the free heap for good)."""
    seen = set()
    for _ in range(2):
        n = int(settled(harness)["ended"])
        first = opened(harness)
        try:
            r = ssh(harness, PASSWORD, "moy@127.0.0.1", "echo next")
            assert r.returncode == 0, r.stderr
            out, _ = first.communicate(timeout=10)
        finally:
            if first.poll() is None:
                first.kill()
        assert TAKEN in out, out
        ended(harness, n + 2)
        assert ssh(harness, PASSWORD, "moy@127.0.0.1", "true").returncode == 0
        ended(harness, n + 3)
        seen.add(settled(harness)["pair"])
    assert seen == {"0", "1"}, seen


BUSY = b"the terminal is open in a browser; close it there and try again"


def test_a_face_the_web_terminal_holds_tells_the_ssh_client_why(harness):
    """One face at a time (native/moy_tty/moy_tty.h): while the browser
    console's Terminal holds it, an exec and a terminal session each read
    why on their stderr, a terminal's line ending CR LF, and end with status
    1, the channel closed; once the page lets it go the next session runs,
    and the refused ones took nothing."""
    n = int(settled(harness)["ended"])
    held = int(settled(harness)["heap_now"])
    assert say(harness, "web", "WEB ") == "WEB 0"
    try:
        r = ssh(harness, PASSWORD, "moy@127.0.0.1", "echo in")
        assert (r.returncode, r.stdout, r.stderr) == (1, b"", BUSY + b"\n"), r
        r = ssh(harness, PASSWORD, "-tt", "moy@127.0.0.1")
        assert (r.returncode, r.stdout, r.stderr) == (1, b"", BUSY + b"\r\n"), r
    finally:
        assert say(harness, "noweb", "NOWEB") == "NOWEB"
    r = ssh(harness, PASSWORD, "moy@127.0.0.1", "echo in")
    assert (r.returncode, r.stdout) == (0, b"in\n"), r
    ended(harness, n + 3)
    assert int(settled(harness)["heap_now"]) == held


def _spilling(h):
    """A `-tt` session whose pipe has gone on in a file of the store
    (native/moy_sh/moy_sh_sys.c's SPILL, past the 4 KB of memory the shell's
    harness builds it with), its writer asleep; and the folder the spill is
    in."""
    files = h["system"].parent / "files"
    (files / "z").write_bytes(b"0123456789abcde\n" * 4096)
    pipes = h["system"] / "pipes"
    p = opened(h)
    p.stdin.write(b"{ cat z; sleep 30; } | wc -c\r")
    p.stdin.flush()
    deadline = time.time() + 10
    while time.time() < deadline and not (pipes.is_dir() and any(pipes.iterdir())):
        time.sleep(0.05)
    if not (pipes.is_dir() and any(pipes.iterdir())):
        p.kill()
        raise AssertionError("no spill: %r" % p.communicate()[0])
    return p, pipes


def _gone(path, wait=10.0):
    deadline = time.time() + wait
    while time.time() < deadline and path.exists():
        time.sleep(0.05)
    return not path.exists()


def test_a_spill_goes_when_its_session_is_closed_or_taken_over(harness):
    n = int(settled(harness)["ended"])
    first, pipes = _spilling(harness)
    try:
        r = ssh(harness, PASSWORD, "moy@127.0.0.1", "echo second")
        assert r.returncode == 0 and b"second" in r.stdout, r.stderr
        out, _ = first.communicate(timeout=10)
        assert TAKEN in out, out
    finally:
        if first.poll() is None:
            first.kill()
    ended(harness, n + 2)
    assert _gone(pipes)
    first, pipes = _spilling(harness)
    first.kill()
    first.wait()
    ended(harness, n + 3)
    assert _gone(pipes)


def refused(h, wait=3.0):
    """Whether the port refuses a connection within `wait` seconds."""
    deadline = time.time() + wait
    while time.time() < deadline:
        try:
            socket.create_connection(("127.0.0.1", h["port"]), timeout=1).close()
        except ConnectionRefusedError:
            return True
        except (ConnectionResetError, TimeoutError):
            pass                    # closed under this connect, or a busy listener: ask again
        time.sleep(0.1)
    return False


def test_passwd_in_a_session_stops_the_server_after_it_and_a_new_one_withdraws_the_stop(
        built, tmp_path):
    """`passwd -d` asked over SSH (inside a hop) cannot wait for the session
    it runs in, so the server stops when that session ends; `passwd x` in the
    same session withdraws the stop, and the server serves on (moy_ssh.h, THE
    RUN). The harness's VM answers `passwd` as ssh_service does."""
    _out, exe = built
    h = serve(exe, tmp_path)
    try:
        r = ssh(h, PASSWORD, "moy@127.0.0.1", "passwd -d; passwd other-pw; echo done")
        assert r.returncode == 0, r.stderr
        assert b"done" in r.stdout
        assert not refused(h, wait=1.5)
        r = ssh(h, "other-pw", "moy@127.0.0.1", "echo in")
        assert r.returncode == 0 and r.stdout == b"in\n", r.stderr
        assert stats(h)["listening"] == "1"
        r = ssh(h, "other-pw", "moy@127.0.0.1", "passwd -d")
        assert r.returncode == 0, r.stderr
        assert refused(h)
        # the harness prints its figures every 20 ms: the refusal can come first
        deadline = time.time() + 5
        while stats(h)["listening"] != "0" and time.time() < deadline:
            time.sleep(0.05)
        assert stats(h)["listening"] == "0"
    finally:
        end(h)


@pytest.mark.parametrize("what", ["terminal", "command", "silent"])
def test_the_console_s_stop_ends_the_session_served(built, tmp_path, what):
    """The console draws no frame while it stops the server, so the session
    served ends then, whatever it runs or before it signed in: not when its
    client chooses to. It is told why, and a start serves the next one."""
    _out, exe = built
    h = serve(exe, tmp_path)
    p = None
    try:
        if what == "terminal":
            p = opened(h)
        elif what == "command":
            p = subprocess.Popen(["ssh"] + options(h) + [
                "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password",
                "moy@127.0.0.1", "echo on; sleep 60"], env=env_of(h, PASSWORD),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            _until(p.stdout.fileno(), bytearray(), b"on\n")
        else:
            c = socket.create_connection(("127.0.0.1", h["port"]), timeout=5)
            c.recv(64)
        t0 = time.time()
        say(h, "stop", "RUN stop")
        assert time.time() - t0 < 4
        if p is not None:
            out = p.communicate(timeout=5)[0]
            assert b"the console closed this session" in out, out
        assert refused(h)
        say(h, "start", "RUN start")
        r = ssh(h, PASSWORD, "moy@127.0.0.1", "echo again")
        assert r.returncode == 0 and r.stdout == b"again\n", r.stderr
    finally:
        if p is not None and p.poll() is None:
            p.kill()
        end(h)


def test_a_stop_from_a_session_parks_only_once_that_session_has_ended(built, tmp_path):
    """The run reports the tasks parked (what ssh_service waits on to let the
    radio and the mDNS name go) only after the session that ran `passwd -d`
    has written its last byte and closed."""
    _out, exe = built
    h = serve(exe, tmp_path)
    try:
        assert stats(h)["parked"] == "0"
        cmd = ["ssh"] + options(h) + ["-o", "PubkeyAuthentication=no",
                                      "-o", "PreferredAuthentications=password",
                                      "moy@127.0.0.1", "passwd -d; cat; echo done"]
        p = subprocess.Popen(cmd, env=env_of(h, PASSWORD), stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.time() + 20
            while stats(h).get("listening") != "0" and time.time() < deadline:
                time.sleep(0.05)
            assert stats(h)["listening"] == "0"
            time.sleep(0.5)
            assert stats(h)["parked"] == "0"
            out, err = p.communicate(b"last\n", timeout=30)
        finally:
            p.kill()
        assert p.returncode == 0, err
        assert out == b"last\ndone\n"
        deadline = time.time() + 5
        while stats(h)["parked"] != "1" and time.time() < deadline:
            time.sleep(0.05)
        assert stats(h)["parked"] == "1"
        assert refused(h)
    finally:
        end(h)


ARROWS = {"up": (b"\x1b[A", b"\x1bOA"), "right": (b"\x1b[C", b"\x1bOC")}


def test_the_arrows_move_the_editor_s_caret_in_both_spellings_and_split(harness):
    """Right in `edit` moves the caret one character along the line, as
    `ESC [ C`, as the application-cursor `ESC O C`, and split across writes;
    the terminal's cursor is put at the caret's row, then its column (the
    title on row 1, the text from row 2)."""
    (harness["system"] / "memo").write_text("hello\nworld\n")
    csi, ss3 = ARROWS["right"]
    memo = harness["system"] / "memo"
    # the split arrow's pieces cross as three writes a tenth of a second apart
    out = terminal(harness, ((b"edit /etc/memo\r", b"\x1b[2;1H\x1b[?25h"), (csi, None),
                       (b"X", b"\x1b[2;3H\x1b[?25h"),
                       (ss3, None), (b"Y", None), (b"\x1b", 0.1), (b"[", 0.1), (b"C", None),
                       (b"Z", None), (b"\x13", lambda: memo.read_text() == "hXeYlZlo\nworld\n"),
                       (b"\x18", PROMPT), (b"exit\r", None)))
    assert memo.read_text() == "hXeYlZlo\nworld\n"
    opened = out.index(b"\x1b[?1049h")
    assert out.index(b"\x1b[2;1H\x1b[?25h", opened) < out.index(b"\x1b[2;3H\x1b[?25h", opened), out


def test_up_at_the_prompt_walks_the_lines_run_before(harness):
    csi, ss3 = ARROWS["up"]
    # the split Up's pieces cross as two writes a tenth of a second apart
    out = terminal(harness, ((b"echo one\r", PROMPT), (b"echo two\r", PROMPT),
                             (csi, b"echo two"), (b"\r", PROMPT), (ss3 + ss3, b"echo one"),
                             (b"\r", PROMPT), (b"\x1b", 0.1), (b"[A", b"echo one"),
                             (b"\x1b[D\x1b[D", None), (b"_\r", PROMPT), (b"exit\r", None)))
    lines = [ln for ln in out.replace(b"\r", b"").split(b"\n") if ln in (b"one", b"two", b"o_ne")]
    assert lines == [b"one", b"two", b"two", b"one", b"o_ne"], out


def test_the_consoles_fingerprint_is_the_one_ssh_sees(harness, monkeypatch):
    """`passwd` and Settings show the host key's fingerprint
    (ssh_service.fingerprint, read from the key file the server wrote) so a
    person can check a first connection reached this console: it is the one
    OpenSSH computes from the key the server offers."""
    from runtime.system import ssh_service
    r = ssh(harness, PASSWORD, "moy@127.0.0.1", "echo in")
    assert r.returncode == 0, r.stderr
    monkeypatch.setattr(ssh_service, "system_dir", lambda ws: str(harness["system"]))
    mine = ssh_service.fingerprint(None)
    scan = subprocess.run(["ssh-keyscan", "-t", "ed25519", "-p", str(harness["port"]),
                           "127.0.0.1"], capture_output=True, timeout=30)
    seen = subprocess.run(["ssh-keygen", "-lf", "-"], input=scan.stdout,
                          capture_output=True, timeout=30).stdout.decode()
    assert mine and mine.startswith("SHA256:") and mine in seen, (mine, seen)


# -- the client (moy_ssh.h, THE CLIENT; #119) --------------------------------------
#
# A second harness is the client: its `cli` line starts a session to the
# module's server, `clisend` types a line into it, and the log carries what
# the remote printed ("CLI out", hex) and the session's end ("CLI end").

@pytest.fixture(scope="module")
def client(built):
    out, exe = built
    h = serve(exe, out / "client")
    yield h
    end(h)


def cli_send(h, line):
    h["server"].stdin.write(line.encode() + b"\n")
    h["server"].stdin.flush()


def cli_log_of(h):
    with open(h["log"].name) as f:
        return f.read()


def cli_out(h):
    """What the client's sessions printed so far, decoded."""
    hexes = [line[8:] for line in cli_log_of(h).split("\n") if line.startswith("CLI out ")]
    return b"".join(bytes.fromhex(x) for x in hexes).decode(errors="replace")


def cli_until(fn, what, wait=20.0):
    deadline = time.time() + wait
    while time.time() < deadline:
        v = fn()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError(what)


def cli_session(h, server, password):
    """A client session to `server` started; the count of ends before it."""
    ends = cli_log_of(h).count("CLI end ")
    assert say(h, "cli %d %s" % (server["port"], password), "CLI start") == "CLI start 0"
    return ends


def cli_ended(h, ends):
    """The line of the session's end after `ends` earlier ones."""
    cli_until(lambda: cli_log_of(h).count("CLI end ") > ends, "the client's session never ended")
    text = cli_log_of(h)
    return text[text.rindex("CLI end "):].split("\n", 1)[0]


def test_the_client_signs_in_runs_a_shell_and_keeps_the_host_s_key(client, harness):
    known = client["system"] / "known_hosts"
    if known.exists():
        known.unlink()
    seen = cli_out(client).count("kept in known_hosts")
    ends = cli_session(client, harness, PASSWORD)
    cli_until(lambda: cli_out(client).count("kept in known_hosts") > seen, "no host key note")
    cli_send(client, "clisend echo moy$((40+2))moy")
    cli_until(lambda: "moy42moy" in cli_out(client), "the remote shell's output never came")
    cli_send(client, "clisend exit")
    assert "status=0" in cli_ended(client, ends)
    line = known.read_text().strip()
    assert line.startswith("127.0.0.1 %d SHA256:" % harness["port"]), line
    # a second session finds the key it kept, and says nothing of it
    ends = cli_session(client, harness, PASSWORD)
    cli_send(client, "clisend echo again$((1+1))")
    cli_until(lambda: "again2" in cli_out(client), "the second session's output never came")
    cli_send(client, "clisend exit")
    cli_ended(client, ends)
    assert cli_out(client).count("kept in known_hosts") == seen + 1
    assert known.read_text().strip() == line


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_known_hosts_that_will_not_read_are_not_written_over(client, harness):
    """A read that fails is no empty list: the new host is not kept, and the
    others stay."""
    known = client["system"] / "known_hosts"
    text = "elsewhere 22 SHA256:theirs\n"
    known.write_text(text)
    known.chmod(0)
    try:
        ends = cli_session(client, harness, PASSWORD)
        cli_send(client, "clisend exit")
        cli_ended(client, ends)
    finally:
        known.chmod(0o600)
    assert known.read_text() == text
    known.unlink()


SSH_TARGET = os.environ.get("MOYBYTE_SSH_TARGET", "")


@pytest.mark.skipif(not SSH_TARGET, reason="MOYBYTE_SSH_TARGET not set ([-p PORT] USER@HOST, "
                    "its password MOYBYTE_SSH_TARGET_PASSWORD)")
def test_the_client_runs_a_shell_on_another_host(client):
    """The client against a real host (an OpenSSH server, another board's
    Dropbear): its shell answers two commands, and `exit` ends the session."""
    words = SSH_TARGET.split()
    port = words[words.index("-p") + 1] if "-p" in words else "22"
    pw = os.environ.get("MOYBYTE_SSH_TARGET_PASSWORD", "")
    ends = cli_log_of(client).count("CLI end ")
    starts = cli_log_of(client).count("CLI start 0")
    cli_send(client, "cli %s %s %s" % (port, pw, words[-1]))   # a failure never shows it
    cli_until(lambda: cli_log_of(client).count("CLI start 0") > starts, "the client never started")
    cli_send(client, "clisend echo moy$((40+2))moy")
    cli_until(lambda: "moy42moy" in cli_out(client), "the remote shell never answered: %r"
              % cli_out(client)[-400:], wait=30)
    cli_send(client, "clisend echo again$((1+1))")
    cli_until(lambda: "again2" in cli_out(client), "the second command got no answer")
    cli_send(client, "clisend exit")
    assert "status=0" in cli_ended(client, ends)


def test_a_host_whose_key_changed_is_refused_before_the_password(client, harness):
    known = client["system"] / "known_hosts"
    # behind another host's line, so the message must name the right one
    known.write_text("10.0.0.9 22 SHA256:%s\n127.0.0.1 %d SHA256:%s\n"
                     % ("B" * 43, harness["port"], "A" * 43))
    ends = cli_session(client, harness, PASSWORD)
    line = cli_ended(client, ends)
    assert "changed" in line, line
    assert "delete line 2 of /etc/known_hosts" in line, line
    known.unlink()


def test_a_wrong_password_ends_the_client_s_session_saying_so(client, harness):
    ends = cli_session(client, harness, "not-" + PASSWORD)
    line = cli_ended(client, ends)
    assert "refused the password" in line, line


def test_a_connection_in_is_closed_while_the_client_s_session_runs(client, harness):
    ends = cli_session(client, harness, PASSWORD)
    cli_send(client, "clisend echo up$((2+2))")
    cli_until(lambda: "up4" in cli_out(client), "the session never came up")
    r = ssh(client, PASSWORD, "moy@127.0.0.1", "true")
    assert r.returncode != 0
    cli_send(client, "clisend exit")
    cli_ended(client, ends)
    r = ssh(client, PASSWORD, "moy@127.0.0.1", "true")
    assert r.returncode == 0, r.stderr


@pytest.fixture
def web_closed(client):
    """The client's web face closed at the test's end, passed or failed: the
    harness answers a second `webshell` with nothing while one is open, so a
    face left behind would fail every test after it."""
    yield
    cli_send(client, "noweb")


def web_out(h):
    """What the `webshell` face sent so far, its escapes dropped."""
    hexes = [line[8:] for line in cli_log_of(h).split("\n") if line.startswith("WEB out ")]
    text = b"".join(bytes.fromhex(x) for x in hexes).decode(errors="replace")
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)


def test_the_ssh_command_signs_in_through_its_app_and_lets_the_radio_go(client, harness, web_closed):
    """The shell's `ssh` (native/moy_sh/moy_sh_ssh.c) in a web face, typed as
    a terminal does: the password asked unseen, the remote's shell in front
    of the face as the ssh app, its end said until a key closes the app, and
    the radio held from the command to the app's close (the stand-in
    network's /.radio, native/moy_sh/host/net_fake.c)."""
    radio = client["out"] / "tree" / ".radio"
    assert say(client, "webshell", "WEBSHELL") == "WEBSHELL 0"
    cli_until(lambda: "$ " in web_out(client), "the face's shell never prompted")
    cli_send(client, "webtype ssh -p %d moy@127.0.0.1" % harness["port"])
    cli_until(lambda: "moy@127.0.0.1's password: " in web_out(client), "no password asked")
    cli_send(client, "webtype " + PASSWORD)
    cli_send(client, "webtype echo remote-$((6*7))")
    cli_until(lambda: "remote-42" in web_out(client), "the remote's shell never answered")
    assert PASSWORD not in web_out(client)
    assert radio.read_text().strip() == "1"
    cli_send(client, "webtype exit")
    cli_until(lambda: "a key closes this]" in web_out(client), "the session's end never showed")
    assert radio.read_text().strip() == "1"
    cli_send(client, "webkey 20")
    # the app's close lets the radio go; a key typed before it reaches the app
    cli_until(lambda: radio.read_text().strip() == "0", "the radio was never let go")
    cli_send(client, "webtype echo back-$((1+1))")
    cli_until(lambda: "back-2" in web_out(client), "the face's shell never came back")
    assert say(client, "noweb", "NOWEB") == "NOWEB"


def test_the_ssh_command_s_wrong_password_is_said_on_the_app_s_screen(client, harness, web_closed):
    assert say(client, "webshell", "WEBSHELL") == "WEBSHELL 0"
    cli_until(lambda: "$ " in web_out(client), "the face's shell never prompted")
    seen = web_out(client).count("refused the password")
    cli_send(client, "webtype ssh moy@127.0.0.1:%d" % harness["port"])
    cli_until(lambda: web_out(client).count("password: ") > 0, "no password asked")
    cli_send(client, "webtype not-" + PASSWORD)
    cli_until(lambda: web_out(client).count("refused the password") > seen,
              "the refusal never showed")
    cli_send(client, "webkey 20")
    assert say(client, "noweb", "NOWEB") == "NOWEB"


def test_the_ssh_app_s_tilde_dot_ends_its_session_here(client, harness, web_closed):
    """`~.` after an Enter, a key at a time, ends the session on the console's
    side (Dropbear's escape), whatever the remote is doing."""
    assert say(client, "webshell", "WEBSHELL") == "WEBSHELL 0"
    cli_until(lambda: "$ " in web_out(client), "the face's shell never prompted")
    cli_send(client, "webtype ssh -p %d moy@127.0.0.1" % harness["port"])
    cli_until(lambda: "password: " in web_out(client), "no password asked")
    cli_send(client, "webtype " + PASSWORD)
    cli_send(client, "webtype echo tilde-$((3*3))")
    cli_until(lambda: "tilde-9" in web_out(client), "the remote's shell never answered")
    for key in ("0d", "7e", "2e"):
        time.sleep(0.3)
        cli_send(client, "webkey " + key)
    cli_until(lambda: "exited: Terminated" in web_out(client), "~. never ended the session")
    cli_send(client, "webkey 20")
    assert say(client, "noweb", "NOWEB") == "NOWEB"


def test_a_face_that_ends_mid_session_leaves_the_next_ssh_its_own(client, harness, web_closed):
    """The face ending closes the app with its session running (the client
    stopped); the next face's `ssh` gets a session of its own, not the last
    one's end, and the radio goes back to none at each app's close."""
    radio = client["out"] / "tree" / ".radio"
    for word in ("first", "second"):
        assert say(client, "webshell", "WEBSHELL") == "WEBSHELL 0"
        cli_until(lambda: "$ " in web_out(client), "the face's shell never prompted")
        before = len(web_out(client))
        cli_send(client, "webtype ssh -p %d moy@127.0.0.1" % harness["port"])
        cli_until(lambda: "password: " in web_out(client)[before:], "no password asked")
        cli_send(client, "webtype " + PASSWORD)
        cli_send(client, "webtype echo %s-$((5+5))" % word)
        cli_until(lambda: "%s-10" % word in web_out(client)[before:],
                  "the %s session never answered" % word)
        assert "a key closes this" not in web_out(client)[before:]
        assert say(client, "noweb", "NOWEB") == "NOWEB"
        cli_until(lambda: radio.read_text().strip() == "0", "the radio was never let go")



def face_rows(h):
    """The rows a full-screen app shows through the face, each its last
    write (the face sends a changed row as `ESC [ ROW ;1H ... ESC [0m ESC [K`)."""
    hexes = [line[8:] for line in cli_log_of(h).split("\n") if line.startswith("WEB out ")]
    text = b"".join(bytes.fromhex(x) for x in hexes).decode(errors="replace")
    text = text[text.rfind("\x1b[?1049h"):]
    rows = {}
    for row, body in re.findall(r"\x1b\[(\d+);1H(.*?)\x1b\[0m\x1b\[K", text, re.S):
        rows[int(row)] = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", body)
    return rows


def test_a_remote_s_scroll_region_turns_inside_the_ssh_app(client, harness, web_closed):
    """The remote's escapes reach the app's grid (native/moy_sh/moy_term.c):
    a line feed at a scroll region's bottom turns the region's rows, the row
    above it stays, and the prompt comes back at the region's last row."""
    assert say(client, "webshell", "WEBSHELL") == "WEBSHELL 0"
    cli_until(lambda: "$ " in web_out(client), "the face's shell never prompted")
    cli_send(client, "webtype ssh -p %d moy@127.0.0.1" % harness["port"])
    cli_until(lambda: "password: " in web_out(client), "no password asked")
    cli_send(client, "webtype " + PASSWORD)
    cli_send(client, "webtype echo in-$((2*3))")
    cli_until(lambda: "in-6" in web_out(client), "the remote's shell never answered")
    cli_send(client, r"webtype printf '\033[2J\033[Htop\033[2;4r\033[2;1Hr2\033[3;1Hr3"
                     r"\033[4;1Hr4\n'")
    want = {1: "top", 2: "r3", 3: "r4"}

    def turned():
        rows = face_rows(client)
        return all(rows.get(r) == v for r, v in want.items()) and \
            rows.get(4, "").startswith("files$")
    cli_until(turned, "the region never turned")
    cli_send(client, "webtype exit")
    cli_until(lambda: "a key closes this]" in web_out(client), "the session's end never showed")
    cli_send(client, "webkey 20")



def test_a_board_that_builds_the_client_links_it():
    """The shell reaches the client only weakly (moy_sh_ssh.c), and a weak
    reference pulls no member out of a static archive: the T-Deck's first
    image with the client compiled linked none of it. Where moy_ssh's cmake
    builds moy_ssh_cli.c it pulls the object in with -u."""
    with open(os.path.join(MOD, "micropython.cmake"), encoding="utf-8") as f:
        cmake = f.read()
    gate = cmake.split("if(MOY_SSH_CLIENT)")
    assert "moy_ssh_cli.c" in gate[1].split("endif()")[0]
    assert any('"-Wl,-u,moy_ssh_cli_start"' in g.split("endif()")[0] for g in gate[1:])


# -- who signed in, and from where ---------------------------------------------------

def test_only_an_address_of_a_private_network_is_served(harness):
    """The internet through a router's port forward keeps the caller's public
    address; a network a VPN or a router joins to the console's is private."""
    def near(ip):
        return say(harness, "near " + ip, "NEAR ") == "NEAR 1"
    for ip in ("127.0.0.1", "10.1.2.3", "172.16.0.1", "172.31.255.254", "192.168.0.9", "169.254.1.1",
               "100.64.0.1", "100.127.255.255"):
        assert near(ip), ip
    for ip in ("8.8.8.8", "172.32.0.1", "172.15.0.1", "192.169.0.1", "11.0.0.1", "100.63.0.1", "100.128.0.1",
               "0.0.0.0"):
        assert not near(ip), ip


def test_the_server_says_which_key_signed_in(harness):
    keys = harness["system"] / "authorized_keys"
    keys.write_text((harness["home"] / ".ssh" / "id_ed25519.pub").read_text())
    want = subprocess.run(["ssh-keygen", "-lf", str(harness["key"]) + ".pub"], capture_output=True,
                          text=True, check=True).stdout.split()[1]
    try:
        for args, who in ((dict(key=True), "WHO 1 " + want), ({}, "WHO 1 ")):
            p = subprocess.Popen(["ssh"] + options(harness) + (
                ["-i", str(harness["key"]), "-o", "IdentitiesOnly=yes",
                 "-o", "PreferredAuthentications=publickey"] if args else
                ["-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password"])
                + ["moy@127.0.0.1", "echo in; cat"], env=env_of(harness, PASSWORD),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            try:
                assert p.stdout.readline() == b"in\n"
                assert say(harness, "who", "WHO ") == who
            finally:
                p.communicate(timeout=10)
        settled(harness)
        assert say(harness, "who", "WHO ") == "WHO 0 "
    finally:
        keys.unlink()
