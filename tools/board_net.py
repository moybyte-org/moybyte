"""A console over the home network, for `tools/board.py BOARD --net VERB`.

The console serves SSH (Settings, Running in the background) and lets this PC in by its key
(Settings, Computers with SSH access), with Developer access on there. This side keeps, outside
the repository (`~/.config/moybyte/`, or MOYBYTE_NET_DIR), the PC's own key for
consoles (`console_key`), their pinned host keys (`console_hosts`) and
`consoles.json`:

    {"guition_p4": {"host": "NAME.local", "port": 22, "hours": ["07:00", "22:00"]}}

and `address`, where its name last answered.

`tools/board.py BOARD pair`, with the console on its cable, writes all three.
No message names the host: an address of somebody's home stays out of logs.

THE RULES are this PC's, not the console's (`permit`):

  - a verb goes over the network only if it is named here: READ or CHANGE;
  - none while somebody uses the console -- touched it in the last BUSY_S, or
    music, a cart with sound or a match with another console goes on, whose
    person may touch nothing -- but with `--in-use`;
  - a CHANGE verb between `hours` (the console's own clock) only with
    `--asked`: its owner said yes to this very action.

`Line` is the serial-like object `P4Board` drives, over `ssh HOST dev`
(runtime/shell/remote_dev.py), so a verb's code and its output are the
cable's. `shell` runs one shell line instead (`sh`, `log`, `reboot`, and
`update`, tools/board_update.py).
"""

import json
import os
import queue
import re
import socket
import subprocess
import threading
import time

READ = ("state", "log", "shot", "mem", "sram", "psram", "pmem", "update status")
CHANGE = ("run", "leave", "desk", "push", "remove", "py", "tap", "swipe", "open", "sh", "reboot",
          "update try", "update keep", "update back")
BUSY_S = 5 * 60
HOURS = ("07:00", "22:00")      # a change in between needs --asked
SSH = ["ssh"]
KEY, HOSTS, CONSOLES = "console_key", "console_hosts", "consoles.json"
HELLO = re.compile(r"REMOTE dev quiet=(-?\d+) time=(\S+) doing=(\S+)")
DOING = {"match": "a game with another console is on", "music": "music is playing",
         "sound": "something with sound is on"}
# ssh's words for a session that was up and ended there: a restart's
ENDED = re.compile(r"closed by remote host|^Timeout, server|client_loop: .*(?:Broken pipe|reset by peer)")
HELLO_S = 30.0
PREFIX = "net:"


class NetRefused(RuntimeError):
    """The rules, or the console, say no: in words a person can act on."""


class Silent(NetRefused):
    """Let in, and no greeting came."""


def folder():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.environ.get("MOYBYTE_NET_DIR") or os.path.join(base, "moybyte")


def path(name):
    return os.path.join(folder(), name)


def consoles():
    try:
        with open(path(CONSOLES)) as f:
            got = json.load(f)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def console(board):
    got = consoles().get(board)
    if got is None or not got.get("host"):
        raise NetRefused("%s is not paired with this PC: put it on its cable and run "
                         "`tools/board.py %s pair`" % (board, board))
    return got


def _write(name, text, mode=0o600):
    os.makedirs(folder(), exist_ok=True)
    tmp = path(name) + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "w") as f:
        f.write(text)
    os.replace(tmp, path(name))


# -- the rules --------------------------------------------------------------------


def _minutes(t):
    m = re.fullmatch(r"(\d\d?):(\d\d)", t)
    if m is None:
        raise NetRefused("a time is HH:MM, not %r" % t)
    return int(m.group(1)) * 60 + int(m.group(2))


def allowed(verb):
    if verb not in READ and verb not in CHANGE:
        raise NetRefused("`%s` does not go over the network: %s do" % (
            verb, ", ".join(READ + CHANGE)))


def check(verb, quiet, clock, doing="-", hours=HOURS, asked=False, in_use=False):
    """Raise NetRefused where the rules hold `verb` back: `quiet` the seconds
    since a person used the console (-1: never since it started), `clock` its
    HH:MM, `-` where its clock is not set (this PC's then), `doing` what goes on
    there with no hand on it."""
    allowed(verb)
    if 0 <= quiet < BUSY_S and not in_use:
        raise NetRefused("somebody used the console %s ago: wait until it has been left alone for "
                         "%d minutes, or --in-use" % (
                             "%d s" % quiet if quiet < 60 else "%d min" % (quiet // 60), BUSY_S // 60))
    if doing != "-" and not in_use:
        raise NetRefused("%s on the console: wait until it is over, or --in-use" % DOING.get(doing, doing))
    if verb in CHANGE and not asked:
        now = _minutes(clock if clock != "-" else time.strftime("%H:%M"))
        a, b = _minutes(hours[0]), _minutes(hours[1])
        if a <= now < b if a <= b else now >= a or now < b:
            raise NetRefused("`%s` changes the console, and between %s and %s that needs its owner's "
                             "yes: --asked says they gave it" % (verb, hours[0], hours[1]))


# What `tools/board.py` asked for, which every Line opened by its verb is held
# to: {board: (verb, asked, in_use)}. A tool that opens a console without it
# has no verb to check, and is refused.
_PERMITS = {}


def permit(board, verb, asked=False, in_use=False):
    allowed(verb)
    console(board)
    _PERMITS[board] = (verb, asked, in_use)


# -- the connection -----------------------------------------------------------------


def _lookup(host):
    return socket.getaddrinfo(host, None, socket.AF_INET)[0][4][0]


def address(board, tries=5):
    """Where the console is: what its name answers now, kept (`address`), or
    the one kept. A `.local` name can go unheard on a network that answers,
    and the pinned host key says whether it is the console that is there."""
    c = console(board)
    for _ in range(1 if c.get("address") else tries):
        try:
            at = _lookup(c["host"])
        except OSError:
            time.sleep(1)
            continue
        if at != c.get("address"):
            got = consoles()
            got[board]["address"] = at
            _write(CONSOLES, json.dumps(got, indent=1, sort_keys=True) + "\n")
        return at
    return c.get("address") or c["host"]


def argv(board, line=None):
    c = console(board)
    return SSH + [
        "-F", "/dev/null", "-i", path(KEY), "-p", str(c.get("port", 22)),
        "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "PreferredAuthentications=publickey",
        "-o", "StrictHostKeyChecking=yes", "-o", "UserKnownHostsFile=" + path(HOSTS),
        "-o", "HostKeyAlias=" + alias(board), "-o", "CheckHostIP=no", "-o", "LogLevel=ERROR",
        "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=6",
        "moy@" + address(board)] + ([line] if line else [])


def alias(board):
    return "moybyte-" + board


def said(board, err):
    """ssh's own words with the console's name for its address."""
    err = " ".join(err.split())
    host = consoles().get(board, {}).get("host")
    if host:
        err = err.replace("moy@" + host, board).replace(host, board)
    err = re.sub(r"\b\d{1,3}(\.\d{1,3}){3}\b", "ADDRESS", err)
    if "Permission denied" in err:
        return "%s does not let this PC in: Settings, Computers with SSH access on it adds it" % board
    if "Host key verification failed" in err or "IDENTIFICATION HAS CHANGED" in err:
        return ("%s answers with another host key than the paired one: pair it again by its cable "
                "if its card or store was replaced" % board)
    if "Could not resolve hostname" in err:
        return "%s was not found by its name on the network: it may be off" % board
    if not err or ENDED.search(err) and "kex_exchange" not in err:
        return "%s closed the connection" % board
    return err


class Line:
    """What pyserial's object is to `P4Board`: read, write, flush, in_waiting."""

    write_timeout = None
    baudrate = 0
    is_net = True

    def __init__(self, board, timeout=0.2):
        got = _PERMITS.get(board)
        if got is None:
            raise NetRefused("a console over the network is `tools/board.py`'s to open: %s has no "
                             "verb to check" % board)
        self.board, self.timeout = board, timeout
        self.port = PREFIX + board
        self._buf = b""
        self._q = queue.Queue()
        self._p = subprocess.Popen(argv(board, "dev"), stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._err = []
        for fn, pipe in ((self._take, self._p.stdout), (self._note, self._p.stderr)):
            threading.Thread(target=fn, args=(pipe,), daemon=True).start()
        try:
            quiet, clock, doing = self._hello()
            check(got[0], quiet, clock, doing, console(board).get("hours") or HOURS, *got[1:])
        except BaseException:
            self.close()
            raise

    def _take(self, pipe):
        while True:
            b = os.read(pipe.fileno(), 65536)
            self._q.put(b)
            if not b:
                return

    def _note(self, pipe):
        for raw in pipe:
            self._err.append(raw.decode("utf-8", "replace"))

    def _hello(self):
        end = time.time() + HELLO_S
        head = why = b""
        while time.time() < end:
            try:
                head += self.read(1)
            except NetRefused as exc:       # the session has one stream: a refusal is its last line
                why = (head or why).decode("utf-8", "replace").strip()
                raise NetRefused("%s: %s" % (self.board, why.replace("dev: ", "", 1))
                                 if why.startswith("dev: ") else str(exc)) from None
            if head.endswith(b"\n"):
                m = HELLO.match(head.decode("utf-8", "replace"))
                if m:
                    return int(m.group(1)), m.group(2), m.group(3)
                why, head = head, b""
        raise Silent("%s let this PC in and said nothing for %d s" % (self.board, HELLO_S))

    def _pull(self, wait):
        try:
            got = self._q.get(timeout=wait) if wait else self._q.get_nowait()
        except queue.Empty:
            return
        if not got:
            self._p.wait()
            time.sleep(0.05)            # its last words are the other thread's
            raise NetRefused(said(self.board, "".join(self._err)))
        self._buf += got

    @property
    def in_waiting(self):
        self._pull(0)
        return len(self._buf)

    def read(self, n=1):
        if not self._buf:
            self._pull(self.timeout)
        got, self._buf = self._buf[:n], self._buf[n:]
        return got

    def write(self, data):
        try:
            self._p.stdin.write(data)
        except OSError:
            self._pull(1.0)
            raise NetRefused("%s closed the connection" % self.board) from None
        return len(data)

    def flush(self):
        try:
            self._p.stdin.flush()
        except OSError:
            pass                        # `read` says why it ended

    def close(self):
        p = self._p
        if p.poll() is None:
            try:
                p.stdin.write(b"bye\n")
                p.stdin.close()
                p.wait(5)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                p.kill()
                p.wait()


def shell(board, line, stdout=None):
    """One line in the console's shell: its exit status, its output on this
    process's own streams (`stdout`: where else). The `dev` session before it
    checks the rules; one that `sh` opens says no word of its own."""
    try:
        Line(board).close()
    except Silent:
        Line(board).close()             # a link that stalled: nothing ran yet, so once more
    p = subprocess.Popen(argv(board, line), stdin=subprocess.DEVNULL, stdout=stdout,
                         stderr=subprocess.PIPE)
    try:
        err = p.communicate()[1].decode("utf-8", "replace")
    except KeyboardInterrupt:
        p.terminate()                   # `log -f`: the way out
        p.wait()
        return 130
    if p.returncode == 255:
        raise NetRefused(said(board, err))
    if err:
        import sys
        sys.stderr.write(err)
    return p.returncode


# -- pairing, by the cable -------------------------------------------------------------


def public_key():
    """This PC's key for consoles, made at its first pairing: its public half."""
    if not os.path.exists(path(KEY)):
        os.makedirs(folder(), exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C",
                        "board.py on " + socket.gethostname(), "-f", path(KEY)], check=True)
    with open(path(KEY) + ".pub") as f:
        return f.read().strip()


def remember(board, host, host_key, port=22):
    """The console's address and its pinned host key."""
    known = []
    try:
        with open(path(HOSTS)) as f:
            known = [ln for ln in f.read().splitlines() if ln.split()[:1] != [alias(board)]]
    except OSError:
        pass
    _write(HOSTS, "".join(ln + "\n" for ln in known + ["%s %s" % (alias(board), host_key)]))
    got = consoles()
    got[board] = dict(got.get(board) or {"hours": list(HOURS)}, host=host, port=port)
    _write(CONSOLES, json.dumps(got, indent=1, sort_keys=True) + "\n")
