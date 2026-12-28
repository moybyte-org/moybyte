"""`dev`: the dev channel (runtime/boot/dev_channel.py) over an SSH session,
for `tools/board.py` with a console it has no cable to
(docs/os_2026-11/system.md §3).

It serves only a session signed in by a key on Settings' Computers page, and
only while that page's Developer access is on (`ssh_computers.dev_refusal`): a
password's session, and every console whose switch was never touched, is told
why not. What such a computer reaches it already reaches as a shell user
(`python -c` runs in the same VM), so the switch opens a face, not a right.

The session is lines, as on the cable: the first one says how the console
stands (`GREETING`), then each line from the computer is a word of WORDS and
its reply is what the channel prints for it. A word outside WORDS is refused:
the ones that end the console, crash it or take the line for bytes (`quit`,
`kcrash`, `khang`, `kfail`, `kstop`, `recv`, `moy-put`) are the cable's, where
a hand is near. `power on|off` is the panel's wake and blank. `bye`, a closed
connection or IDLE_MS with no line ends it.

A generator the shell's door steps (sh_roles.py), so the console's frame goes
on while it waits, and a line runs between two frames as the cable's does.
"""

import devices as _D
import ssh_computers as _pcs
import sh_door as _door
from ticks import _ticks_ms, _ticks_diff

try:
    import moy_loop as _loop
except ImportError:
    _loop = None

# quiet: seconds since a person used the console, -1 for never since it
# started; time: its clock, HH:MM, `-` while it is not set; doing: what goes on
# with no hand on it (`doing`), `-` for nothing
GREETING = "REMOTE dev quiet=%d time=%s doing=%s\n"
WORDS = ("state", "py", "run", "end", "open", "tap", "swipe", "drag", "power", "diag", "uncap",
         "mem", "heapcaps", "sram", "room", "code", "owners", "ledger", "verbs", "perfcnt", "cachecnt",
         "luaprof")
# These light a dark panel first, or its waking touch is swallowed; the rest
# leave it dark, where a line on the cable wakes it: nobody's room lights up
# because a computer read a log.
WAKE = ("run", "open", "tap", "swipe", "drag")
_STARTED = b"REMOTE run "
IDLE_MS = 10 * 60 * 1000
LINE_MAX = 64 * 1024
CHUNK = 4096                    # a reply goes out in pieces, one a frame past the first


_ran = [None, 0]                # the cart a computer started last, and when (`_mine`)


def _mine(ws):
    """The cart in front is one a computer started, no hand on it since."""
    cart = ws.cart
    if _ran[0] is None or cart is None or cart.get("title") != _ran[0]:
        return False
    ms = _loop.touched() if _loop is not None else -1
    return ms < 0 or ms > _ticks_diff(_ticks_ms(), _ran[1])


def doing(ws):
    """What a person may be at without touching anything: "match" for a game
    played with another console, "music" for the media service playing,
    "sound" for a cart that sounds at a volume above 0, else "-". Not the
    noise of a cart a computer started itself."""
    if ws.netplay is not None and not getattr(ws.netplay, "dead", False):
        return "match"
    import audio_session
    if audio_session.console_volume() == 0:
        return "-"
    if _D.MEDIA[0]:
        import dev_media
        now = dev_media.now()
        if now is not None and now["state"] in ("opening", "playing") and not now["paused"]:
            return "music"
    na = audio_session.native()
    try:
        if na is not None and na.active(0) and not _mine(ws):
            return "sound"
    except OSError:
        pass                    # no session is focused
    return "-"


def _one(ws, ch, line):
    """What `line` answers, as bytes."""
    word = line.split()[0]
    if word not in WORDS:
        return b"REMOTE ? %s: not over the network\n" % word.encode()
    if word == "power":
        on = line.split()[1:] != ["off"]
        if _loop is not None:
            _loop.power(on)
        return b"REMOTE power on\n" if on else b"REMOTE power off\n"
    if word == "end":
        ws.spine.exit()
        return b"REMOTE end\n"
    if word in WAKE and _loop is not None and _loop.idle_state():
        _loop.power(True)
    out = ch.answer(ws, line)
    if out.startswith(_STARTED):
        _ran[0] = out[len(_STARTED):].strip().decode()
        _ran[1] = _ticks_ms()
    return out


def greeting(ws):
    ms = _loop.touched() if _loop is not None else -1
    import wallclock
    t = wallclock.localtime()
    return GREETING % (ms // 1000 if ms >= 0 else -1, "%02d:%02d" % (t[3], t[4]) if t else "-",
                       doing(ws))


def dev(d, a):
    ws = d.ws
    if a:
        d.err("usage", "dev")
        return 2
    why = _pcs.dev_refusal(ws)
    ch = getattr(ws, "devch", None)
    if why is None and ch is None:
        why = "this console has no dev channel"
    if why is not None:
        d.err("dev", why)
        return 1
    return _serve(d, ws, ch)


def _serve(d, ws, ch):
    import sh_roles
    d.out(greeting(ws))
    buf = b""
    at = _ticks_ms()
    playing = None              # the gesture whose end the kernel reaches
    while True:
        if sh_roles.stopped(d):
            return _door.INTERRUPTED
        if playing is not None and not _loop.gesturing():
            d.out("REMOTE %s done\n" % playing)
            playing = None
        i = buf.find(b"\n")
        if i < 0:
            if _ticks_diff(_ticks_ms(), at) >= IDLE_MS or len(buf) > LINE_MAX:
                d.err("dev", "ended: no line in ten minutes")
                return 1
            got = d.io.read(0, CHUNK)
            if got:
                buf += got
                yield True
            else:
                yield
            continue
        line, buf = buf[:i].decode("utf-8", "replace").strip(), buf[i + 1:]
        at = _ticks_ms()
        if not line:
            continue
        if line == "bye":
            return 0
        if _pcs.dev_refusal(ws) is not None:
            d.err("dev", _pcs.dev_refusal(ws))
            return 1
        out = _one(ws, ch, line)
        for k in range(0, len(out), CHUNK):
            if k:
                yield
            d.io.write(1, out[k:k + CHUNK])
        if _loop is not None and line.split()[0] in ("swipe", "drag") and _loop.gesturing():
            playing = line.split()[0]
        yield
