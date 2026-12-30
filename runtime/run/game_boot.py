"""A native game in a start of its own, with no Python and the P4's whole L2
cache (native/moy_kernel/moy_game_boot.c). A module asks for it in its cart's
manifest (`"start": "own"`, runtime/system/cart_modules.py): what ElfGame hands
moy_elf.game goes into one launch file (native/moy_kernel/moy_game_file.h), and
the console restarts; where that can't be, the game plays beside the console. The
console's next start is a RETURN start (Pace.reopen_main, reopen_failed),
which reads how the game ended."""

import struct

try:
    import moy_kernel
except ImportError:                     # host CPython: no start but the one
    moy_kernel = None

PATH = "/.gameboot"
PARTS = 13
UNSIGNED, PAD, TOP = 1, 2, 4            # moy_game_file.h's flags
ART = 320                               # the cover's longest side the quiet screen takes
END_CRASH = 3
OK = "own_ok"                           # a run's mark: its start was answered
TESTS = ("", "fault", "hang", "leave", "card", "restart", "buttons")   # moy_game_file.h's MOY_GAME_TEST_*
test = ""                               # the dev channel's, for the next start alone


def able():
    """Whether this console has a start for one game."""
    return getattr(moy_kernel, "game", None) is not None


def wanted(cart, player):
    """Whether `cart`'s run gets a start of its own: its module asks, and
    nobody plays along (a match's link is the console's)."""
    return cart.get("start") == "own" and able() and player.netplay is None


ABOUT = ("This game runs faster when it has the console to itself.",
         "The screen goes quiet for a few seconds before and after.",
         "Wi-Fi, music and other apps stop until you quit.")
PAUSED = "%s closes. What it has not saved is lost."
DEAF = "While you play, notifications such as the doorbell or a warning won't reach you."
OUTSIDE = ("http", "lora", "ble", "multiplayer")        # what news from elsewhere comes over


def listens():
    """Whether a service runs that tells the person what it hears from elsewhere."""
    from devices import may
    from scheduler import SCHED
    for pid in SCHED.procs:
        if may(pid, "notifications"):
            for perm in OUTSIDE:
                if may(pid, perm):
                    return True
    return False


def asks_first(ws, cart, again, *args):
    """Whether something is said or asked before `cart` gets its start: what
    could not be saved, which keeps it from starting; once a console, what
    the start does, and once that no news comes meanwhile where a service
    tells some; and each game held behind this one, which goes with the restart. `again(*args)` opens it once Open answers."""
    if cart.get(OK) or not wanted(cart, ws):
        return False
    left = ws.keep_everything()
    if left:
        ws.confirm.tell("Can't start yet", [("%s could not be saved." % t, "plain") for t in left]
                        + [("Nothing was closed.", "dim")])
        return True
    path = cart.get("path")
    held = [p.title() for p in ws.procs.list if (p.run.project.cart or {}).get("path") != path]
    told = ws.system.get("own_start_told", False)
    deaf = listens()
    if told and not held and (not deaf or ws.system.get("own_start_deaf", False)):
        return False
    lines = [(PAUSED % t, "plain") for t in held] + ([(DEAF, "plain")] if deaf else [])
    if not told:
        lines = [(t, "plain") for t in ABOUT] + lines

    def then():
        ws.system.set("own_start_told", True)
        if deaf:
            ws.system.set("own_start_deaf", True)
        cart[OK] = True
        again(*args)


    def no():
        # A list that opened the file waits to be left, and is told of no
        # answer: it begins again, on the row it was on.
        import cart_modules
        main = cart_modules.main_of(cart, ws.carts.all)
        if main is not None and (ws.run.project.cart or {}).get("path") == main.get("path"):
            ws.run.player.release_world()
            ws.open(main, counted=True)
    ws.confirm.offer("Start %s?" % str(cart.get("title") or "the game")[:18], lines, then, no=no)
    return True


def _text(s):
    return s.encode() + b"\0" if s else b""


def _cover(ws, cart):
    """The cart's cover as the home drew it: w, h and its RGB565 words, b""
    where none is decoded."""
    covers = getattr(ws, "covers", None)
    ready = getattr(covers, "ready_for", None)
    if ready is None:
        return b""
    from cover_cache import BASE, HALF
    for div in (BASE, HALF):
        im = ready(cart, div)
        if im and 0 < im.w <= ART and 0 < im.h <= ART:
            return struct.pack("<HH", im.w, im.h) + bytes(memoryview(im.pix)[:2 * im.w * im.h])
    return b""


def packed(head, parts, crc):
    """The launch file's bytes: `head` (w, h, flags, volume, the check asked for, ring, buttons,
    the bezel's colour) and its parts in order, each at a multiple of four, summed by `crc`:
    (the bytes, the sum)."""
    w, h, flags, volume, asked, ring, buttons, bezel = head
    size = 36 + 4 * PARTS
    body = b"".join([p + bytes(-len(p) & 3) for p in parts[:-1]]) + parts[-1]
    rest = struct.pack("<HHHHBBBBiiHH%dI" % PARTS, 1, size, w, h, 3, flags, volume, asked, ring,
                       buttons, bezel, 0, *[len(p) for p in parts]) + body
    s = crc(rest)
    return struct.pack("<4sII", b"GMB1", 12 + len(rest), s) + rest, s


def _written(data):
    """The launch file on the flash, one raw deflate stream: its pictures are
    most of it and flat. Its size. The packer looks at every byte of its
    window for every byte it packs: 32 bytes of it pack 430 KB in 0.3 s to a
    tenth, 4 KB of it run into the watchdog for a third less to write."""
    import io
    import deflate
    out = io.BytesIO()
    with deflate.DeflateIO(out, deflate.RAW, 5) as z:
        z.write(data)
    buf = out.getvalue()
    with open(PATH, "wb") as f:
        f.write(struct.pack("<4sI", b"GMBZ", len(data)))
        f.write(buf)
    return 8 + len(buf)


def _resumes(text):
    """The resume record with the services the restart ends, those on tasks of
    their own among them, all to start again."""
    import json
    try:
        rec = json.loads(text)
    except ValueError:
        return ""
    rec["svc"] = list(rec.get("svc") or ()) + [k[1] for k in rec.get("keep") or ()]
    rec["keep"] = []
    return json.dumps(rec)


def start(ws, cart, path, unsigned, w, h, data, writable, resume):
    """Write the launch file and restart into the game. Returns only when it
    could not: why, and the run goes on beside the console. `data` and
    `writable` are None for a game that opens neither (elf_run.channels)."""
    global test
    from binascii import crc32
    import moy_loop
    import game_card
    import ui_draw as _ui
    from settings_model import level
    from wm import bezel
    left = ws.keep_everything()         # it goes with the restart (player_pace.py)
    if left:
        return "can't save " + " and ".join(left)
    canvas = ws.run.canvas
    sc = ws.sys_canvas
    wire = struct.pack("<64H", *[int(canvas._wire[i]) & 0xffff for i in range(64)])
    pmem = getattr(getattr(ws.run.project, "pmem", None), "path", None)
    # where the kernel puts the game (moy_view_up): whole pixels, in the middle
    k = min(sc.w // w, sc.h // h)
    around = bezel(ws)
    tp = ws.tpad
    # in the shell's colours: the run's setting cuts them to a cart's
    was = _ui.cart_text(False)
    try:
        pads = tp.packed(around, (sc.w - w * k) // 2, (sc.h - h * k) // 2, w * k, h * k)
        edge = sc._col(around)
    finally:
        _ui.cart_text(was)
    flags = (UNSIGNED if unsigned else 0) | (PAD if tp.on else 0) | (TOP if ws.pad_top and pads[1] else 0)
    title = cart.get("title") or ""
    buf, crc = packed(
        (w, h, flags, level(ws, "volume")[0], TESTS.index(test), int(cart.get("audio_ring") or 0),
         int(getattr(ws.run, "cart_buttons", 0) or 0), edge),
        [_text(path), _text(cart.get("id") or "game"), _text(title), _text(cart.get("path")),
         _text(pmem), _text(_resumes(resume)),
         b"\0".join([e.encode() for e in writable]) + b"\0" if writable else b"",
         wire, bytes(data or b""), _cover(ws, cart), game_card.packed(ws, title, pads[0] and pads[1])]
        + pads, crc32)
    test = ""
    try:
        n = _written(buf)
    except OSError as exc:
        return "its launch file: %s" % exc
    print("PLAY boot: %s gets a start of its own" % (title or "cart"))
    moy_kernel.game(moy_loop.light_top(), n, crc)
    return "this update has not proved itself yet"


def settle(ws):
    """What the pause card of the game this start comes from changed, taken
    over: the volume, the light and where the touch pad's stick stands. One
    that stands as it did stays as it is stored, or not stored at all."""
    back = getattr(moy_kernel, "game_back", None)
    got = back() if back is not None else None
    if got is None:
        return
    from settings_model import level, set_level, set_toggle
    for key, v in (("volume", got[5]), ("brightness", got[6])):
        if v >= 0 and v != level(ws, key)[0]:
            set_level(ws, key, v)
    if got[7] >= 0 and (got[7] == 1) != bool(ws.pad_top):
        set_toggle(ws, "pad_top", got[7] == 1)


def ended():
    """How the game's start this one comes from ended, as moy_play.info
    answers a run the VM was stopped for: its error at 7, its end at 10, that
    the VM was down at 12, whose words they are at 15; None for any other start."""
    back = getattr(moy_kernel, "game_back", None)
    got = back() if back is not None else None
    if got is None:
        return None
    state, end, _code, err = got[:4]
    info = [None] * 16
    info[12] = True
    if state != 3:                      # it never said it ended: a crash, a hang
        end, err = END_CRASH, err or "The game crashed and the console started again."
    info[7] = err or None
    info[10] = end
    info[15] = -1                       # the words are the error's own
    return tuple(info)
