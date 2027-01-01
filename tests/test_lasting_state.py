"""A session leaves nothing behind on the Python heap that it did not leave
the first time.

MicroPython's collector never moves a block. A Python object the shell makes
mid-session and keeps -- a new ui context per app visit, a cache's list made
again on a hit, a record per cart played, an entry kept for a cart that is
gone -- stands where first fit put it until the board restarts, and every
one of them splits the free run it landed in for good. On the boards that is
a gc heap whose largest free run shrinks visit by visit until a big
allocation fails with megabytes free (#456: the P4s' and the S3s'
`end heap gc largest`). The board metric that found it is a fifty-minute
pass and noisy; this finds the same class on the host, on the branch that
makes it.

It boots a console on the desktop MicroPython in the boards' object model
(tests/test_frame_alloc.py's `_run`: the real run_desktop over fakes of the
hardware) on each of TIERS and plays ROUNDS rounds of one session. On the
T-Deck's fullscreen console: every shipped app opened and closed, Settings
and its pages, the bar's popovers, the Editor, the browser console's and
SSH's status lit and put out, and carts of each tier the host runs (Python,
Lua, and the compiled tier's frame probe). On the windowed desk, at the
Waveshare P4's 1024x600: the same, each in a desk window moved by its title
strip, its window menu opened, full screen and back, minimised from its
strip and restored from its taskbar chip, the window behind brought forward
by its chip and Alt+Tab, then closed by its X; a game from full screen into
a window and back; and the system menu beside the bar's popovers.
After each round it collects and reads the heap block by block
(native/moy_kernel/moy_gcwalk.c, the board's gc walk built into the host):
the live blocks, their bytes, and the largest free run. The buffers outside
that heap (`moy_mem.bufs`: a page's drawing context) count among the live.

WHAT IT PINS. From the second round (the first makes what a first visit
makes once: the lasting state each app keeps by design) to the last:

  * the live blocks and their bytes do not grow by more than SLACK_BLOCKS
    and SLACK_BYTES;
  * the largest free run does not shrink by more than RUN_SLACK (the better
    of the last two rounds: a block a round makes again can land at the
    run's edge one round and elsewhere the next, while a run that keeps
    shrinking shrinks in both);
  * what the later rounds make again and keep (alive at the end, not alive
    after round 2: a page's rows, a layer built again per open)
    stays within MADE_AGAIN (the desk's DESK_MADE_AGAIN), pinned with
    MADE_AGAIN_FROM, the reasoned list of what does so today.

What it names when one fails: what changed by type, and every block alive at
the end that was not alive after the second round, by type, size and the
path that holds it (a module's attribute, a dict's key, a list's place).
MicroPython keeps no allocation site, so the holder's path is the site;
LASTING_SKIP leaves steps out of the session to find the one that keeps it.

MADE_AGAIN and DESK_MADE_AGAIN only shrink: a total that falls well under
its pin fails until the pin is lowered and what went is taken out of its
_FROM list, as tests/test_mem_ratchet.py's pins do.
"""

import os
import shutil

import pytest

from test_frame_alloc import P4, ROOT, TDECK, _run, _stage_fonts

# MicroPython's collector reads the C stacks and the heap's blocks word by
# word, and a word left over, or a number, that reads as an address keeps what
# stands there: a dead page, hundreds of blocks, held from some round on. Which
# word does is chance, new in each process with the addresses the loader gives
# it, on a loaded machine or not. What the code keeps it keeps at every address,
# so a session past a pin is played again in a new process, and a test fails
# when each of TRIES is past its own pin: chance may put one session past one
# pin and the next past another.
TRIES = 3

ROUNDS = 4

# What may differ between the second round and the last, in bytes and in
# blocks: the diag ring's lines filling toward their cap (Get Carts' catalog
# has no route here, so each of its opens logs a line: 2 blocks a round), the
# census's own answer, a dict that crosses its growth threshold once (a table
# doubled). Measured 2026-12-21: 4 to 15 blocks and 160 to 336 B over the two
# rounds compared; a step that keeps something each round shows far above it
# (the System log's lines kept by its closed page: 150 blocks).
SLACK_BYTES = 768
SLACK_BLOCKS = 16

# What the largest free run may lose from round 2 to the better of the last
# two. On this heap the run is the one above the highest live block, so it
# moves with where a block made again lands: a block at the edge one round
# and lower the next (41696 B alternating, two runs in eight beside seven
# others: up to 50 KiB, measured 2026-12-21 when a visit made an 8928 B
# context). A block kept each round moves it every round and the live bytes
# with it, which SLACK_BYTES holds.
RUN_SLACK = 64 * 1024

# What the rounds after the second make again and keep (alive at the end,
# not alive after round 2), in bytes. An object made again is a block placed
# anew mid-session, the class #456 is about, and these have not been rid of
# it yet; what makes it, each step measured alone with LASTING_SKIP, the
# popovers and the status lights in every one (so the parts overlap and do
# not add up to the whole). About 5 KiB of either tier's total is the census's
# own answer (`types`). On the T-Deck, measured 2027-01-01 over nine runs:
# 24,448 to 26,208 B over the whole session.
MADE_AGAIN_FROM = (
    # about 16 KiB: a cart's run, its Project and the run's records, kept
    # until the next run replaces them
    "carts",
    # about 14 KiB: Settings' rows' dicts and the time zone page's lists,
    # made again on each open
    "settings",
    # about 12 KiB: an app's page rows (its uitree state's values) written
    # again on each open, and the home carousel's lists
    "apps",
    # about 10 KiB: the Editor's head row's engine and its pages' rows, made
    # again per visit
    "editor",
)
MADE_AGAIN = 26 * 1024
# On the desk, measured 2027-01-01 over eleven runs on a crowded PC: 33,488 to
# 38,016 B over the whole session. Of 34 runs on 2026-12-30 six were far out,
# 85 to 166 KB: a page chance kept (TRIES).
DESK_MADE_AGAIN_FROM = (
    # about 61 KiB alone, more than the whole: Music, built again at each
    # open and kept built while its session holds work (`holds_work`), and
    # each window's buffer canvas (a SystemCanvas and its sprite batch
    # table, 5.5 KiB) made at its window's open: the one the last frame was
    # painted to stays, and the last closed one, with no holder on the heap
    # (a root the walk does not name)
    "apps",
    # about 25 KiB: the open cart's Project, the Config tab's rows and
    # pictures, and its window's canvas
    "editor",
    # about 17 KiB: Settings' rows, as on the T-Deck
    "settings",
    # about 12 KiB: a cart's run and its records, and the last run's audio
    # session with its Project, which only going home closes and a desk
    # never goes home
    "carts",
)
# A block counts when it stands at an address free after round 2, so the total
# moves with where a remade canvas lands while the live bytes stay; a context
# kept each round is SLACK_BYTES' to fail (its buffer counts as live).
DESK_MADE_AGAIN = 36 * 1024
# ...and what the total may move from run to run: the wall clock's frames (a
# toast's end, the settle) and the driver's own answers; on the desk also
# whether a closed window's buffer canvas (5.5 KiB) is still alive.
MADE_AGAIN_NOISE = {"handheld": 3 * 1024, "desk": 6 * 1024}
# A total this far under its pin means an entry is gone: take it out.
MADE_AGAIN_FALL = 8 * 1024

# The tiers a session runs on: the T-Deck's fullscreen console, and the
# windowed desk (test_frame_alloc._run's `desk`).
TIERS = ("handheld", "desk")
# What the console's top is after a round, and the windows the desk keeps.
TOP = {"handheld": "launcher", "desk": "desk"}
DESK_KEEP = ()

# The carts a round plays, one of each tier the host runs: (title, tier).
CARTS = (("Star Catcher", "python"), ("Calc", "python"), ("Notes", "python"),
         ("Sakura Lua", "lua"), ("Bullet Storm", "lua"), ("Frame Probe", "wasm"))

# The Settings pages a round opens (settings_layer._PAGES), those a console
# with no radio, card or password set shows.
PAGES = ("achievements", "licences", "log", "permissions", "tz", "crash", "services")

DRIVER = r'''
LASTING_ROUNDS = @ROUNDS@


def _steps(loop, n):
    for _ in range(n):
        loop.step()


def _settle(loop):
    """Steps until no toast is owed, for at most ten seconds of the wall
    clock its end is timed on."""
    ws = loop.ws
    t0 = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t0) < 10000:
        now = time.ticks_ms()
        if not (ws.toast_until and time.ticks_diff(ws.toast_until, now) > 0):
            break
        loop.step()


SKIP = @SKIP@


DESK = @DESK@


def _round(loop, errs):
    ws = loop.ws
    import moy_loop
    W, H = ws.sys_canvas.w, ws.sys_canvas.h
    for app_id in @APPS@:
        if "apps" in SKIP or app_id in SKIP:
            continue
        try:
            a = ws.app(app_id)
            if a is None:
                continue
            ws.spine.open_app(a)
            _steps(loop, 12)
            moy_loop.swipe(W // 2, H * 3 // 4, W // 2, H // 4, 6)
            _steps(loop, 6)
        except Exception as e:
            errs["app " + app_id] = repr(e)
        ws.spine.exit()
        _steps(loop, 6)
    try:
        if "settings" in SKIP:
            raise StopIteration
        ws.open_settings()
        _steps(loop, 10)
        sl = ws.settings_layer
        for page in @PAGES@:
            sl.open_page(page)
            _steps(loop, 6)
            sl.close_page()
            _steps(loop, 4)
    except StopIteration:
        pass
    except Exception as e:
        errs["settings"] = repr(e)
    ws.exit_settings()
    _steps(loop, 6)
    for widget in ("clock", "control"):
        try:
            ws.toggle_popover(widget)
            _steps(loop, 8)
        except Exception as e:
            errs["popover " + widget] = repr(e)
        ws.close_popover()
        _steps(loop, 4)
    for title, tier in @CARTS@:
        if "carts" in SKIP or title in SKIP:
            continue
        try:
            if ws.home.launch_named(title) != title:
                errs["cart " + title] = "not on the shelf"
                continue
            _steps(loop, 20)
            if ws.cart_error and ("cart " + title) not in errs:
                errs["cart " + title] = str(ws.cart_error)
            moy_loop.swipe(W // 2, H * 3 // 4, W // 2, H // 4, 6)
            _steps(loop, 6)
        except Exception as e:
            errs["cart " + title] = repr(e)
        ws.spine.exit()
        _steps(loop, 10)
    try:
        if "editor" in SKIP:
            raise StopIteration
        ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
        _steps(loop, 12)
    except StopIteration:
        pass
    except Exception as e:
        errs["editor"] = repr(e)
    ws.spine.exit()
    _steps(loop, 6)
    _net(loop, errs)
    _settle(loop)
    _steps(loop, 10)


def _tap(r):
    import moy_loop
    moy_loop.tap(r[0] + r[2] // 2, r[1] + r[3] // 2)


def _strip(loop, win, name):
    """Its title strip's `name` button (min, max, close) tapped."""
    r = dict(loop.ws.wm._strip_buttons(win)).get(name)
    if r is None:
        raise RuntimeError("no %s on its strip" % name)
    _tap(r)
    _steps(loop, 4)


def _chip(loop, kind):
    """The taskbar chip of window `kind` tapped."""
    for k, r, _l in loop.ws.wm.chip_rects():
        if k == kind:
            _tap(r)
            _steps(loop, 4)
            return
    raise RuntimeError("no chip for " + kind)


def _handled(loop, kind):
    """Window `kind` dragged by its title strip and back, its window menu
    opened and closed, full screen and back, minimised from its strip and
    restored from its chip."""
    import moy_loop
    ws = loop.ws
    wm = ws.wm
    win = wm.windows.get(kind)
    if win is None:
        raise RuntimeError("no window for " + kind)
    x, y = win.x + 40, win.y + max(6, win.title_h // 2)
    # (the frames run faster than the wall clock: a press on a strip inside
    # DOUBLE_MS of the last on one of its kind is its double click, which
    # fills the glass)
    wm._strip_press = None
    moy_loop.swipe(x, y, x + 64, y + 32, 6)
    _steps(loop, 8)
    wm._strip_press = None
    moy_loop.swipe(x + 64, y + 32, x, y, 6)
    _steps(loop, 8)
    if win.saved is not None:
        raise RuntimeError("its drags left it full screen")
    if not wm.window_menu(win, (x, y)):
        raise RuntimeError("no window menu")
    _steps(loop, 3)
    ws.close_popover()
    _steps(loop, 2)
    if wm.full_key():
        _steps(loop, 4)
        wm.full_key()
        _steps(loop, 4)
    _strip(loop, win, "min")
    if not win.minimized:
        raise RuntimeError("its strip's min left it up")
    _chip(loop, kind)
    if win.minimized:
        raise RuntimeError("its chip left it down")


def _close(loop, kind, errs, what):
    """Window `kind` closed by its strip's X."""
    wm = loop.ws.wm
    win = wm.windows.get(kind)
    if win is None:
        return
    try:
        _strip(loop, win, "close")
        _steps(loop, 4)
    except Exception as e:
        errs[what] = repr(e)
    if kind in wm.windows:
        errs.setdefault(what, "its X left it open")
        wm.close_window_kind(kind)
        _steps(loop, 6)


def _desk_round(loop, errs):
    ws = loop.ws
    wm = ws.wm
    import moy_loop
    W, H = ws.sys_canvas.w, ws.sys_canvas.h
    prev = None
    for app_id in @APPS@:
        if "apps" in SKIP or app_id in SKIP:
            continue
        try:
            a = ws.app(app_id)
            if a is None:
                continue
            ws.spine.open_app(a)
            _steps(loop, 8)
            kind = wm.focus_key
            _handled(loop, kind)
            win = wm.windows[kind]
            cx = win.x + win.w // 2
            moy_loop.swipe(cx, win.y + win.h * 3 // 4, cx, win.y + win.h // 2, 6)
            _steps(loop, 8)
            if prev is not None and prev != kind and prev in wm.windows:
                _chip(loop, prev)               # the taskbar brings the one behind forward
                if wm.focus_key != prev:
                    errs["app " + app_id] = "its chip left %s behind" % prev
                wm.cycle(1)                     # Alt+Tab back
                _steps(loop, 4)
                wm.cycle_end()
                if wm.focus_key != kind:
                    errs["app " + app_id] = "Alt+Tab left %s in front" % wm.focus_key
                _chip(loop, prev)               # in front again, to close by its X
                _close(loop, prev, errs, "app " + app_id)
            prev = kind
        except Exception as e:
            errs["app " + app_id] = repr(e)
    if prev is not None:
        _close(loop, prev, errs, "apps")
    _steps(loop, 6)
    try:
        if "settings" in SKIP:
            raise StopIteration
        ws.open_settings()
        _steps(loop, 10)
        _handled(loop, "settings")
        sl = ws.settings_layer
        for page in @PAGES@:
            sl.open_page(page)
            _steps(loop, 6)
            sl.close_page()
            _steps(loop, 4)
    except StopIteration:
        pass
    except Exception as e:
        errs["settings"] = repr(e)
    _close(loop, "settings", errs, "settings")
    _steps(loop, 6)
    for widget in ("clock", "control", "menu"):
        try:
            if widget == "menu":
                ws.toggle_sysmenu()
            else:
                ws.toggle_popover(widget)
            _steps(loop, 8)
            if not ws.sysmenu.open:
                errs["popover " + widget] = "not open"
        except Exception as e:
            errs["popover " + widget] = repr(e)
        ws.close_popover()
        _steps(loop, 4)
    for i, (title, tier) in enumerate(@CARTS@):
        if "carts" in SKIP or title in SKIP:
            continue
        try:
            if ws.home.launch_named(title) != title:
                errs["cart " + title] = "not on the shelf"
                continue
            _steps(loop, 20)
            if ws.cart_error and ("cart " + title) not in errs:
                errs["cart " + title] = str(ws.cart_error)
            if wm.game_full():                  # a game opens full screen, an app's cart in a window
                moy_loop.swipe(W // 2, H * 3 // 4, W // 2, H // 4, 6)
                _steps(loop, 6)
                if not wm.play_in_window():
                    raise RuntimeError("no window to play in")
                _steps(loop, 10)
            _handled(loop, "desktop")
            if i % 2:
                _close(loop, "desktop", errs, "cart " + title)
                continue
            wm.full_key()                       # back to full screen, left from there
            _steps(loop, 10)
        except Exception as e:
            errs["cart " + title] = repr(e)
        ws.spine.exit()
        _steps(loop, 10)
    try:
        if "editor" in SKIP:
            raise StopIteration
        ws.open_in_editor(next(c for c in ws.carts.all if c.get("title") == "Star Catcher"))
        _steps(loop, 12)
        _handled(loop, "menu")
    except StopIteration:
        pass
    except Exception as e:
        errs["editor"] = repr(e)
    _close(loop, "menu", errs, "editor")
    for kind in list(wm.windows):
        if kind not in @DESK_KEEP@:
            _close(loop, kind, errs, "window " + kind)
    _net(loop, errs)
    _settle(loop)
    _steps(loop, 10)


def _net(loop, errs):
    """The browser console's and SSH's status lit and put out."""
    ws = loop.ws
    try:
        import net_item
        import ssh_service
        was = ws.webhost
        ws.webhost = _NetHost()
        ssh_service._N = _NetServer()
        ssh_service._state["serving"] = True
        net_item.NET.attach(ws)
        _steps(loop, 6)
        ssh_service._state["serving"] = False
        ssh_service._N = None
        ws.webhost = was
        _steps(loop, 4)
    except Exception as e:
        errs["net"] = repr(e)


def _namer(ws):
    """name(at, bytes, type): the block's path from the console (`ws`) or a
    module, climbing its holders (moy_gcwalk.refs) to one of them or a VM
    root."""
    import moy_gcwalk as G
    named = {G.at(ws): ("ws", ws)}
    for n, m in sys.modules.items():
        a = G.at(m)
        if a is not None:
            named[a] = (n, m)
        d = getattr(m, "__dict__", None)
        a = G.at(d) if d is not None else None
        if a is not None:
            named[a] = (n, m)

    def kids(o):
        d = o if type(o) is dict else getattr(o, "__dict__", None)
        if isinstance(d, dict):
            dot = type(o) is not dict
            for k, v in d.items():
                yield (".%s" % k if dot and isinstance(k, str) else "[%r]" % (k,)), v
        if isinstance(o, (list, tuple)):
            for i, v in enumerate(o):
                yield "[%d]" % i, v

    def chain(at):
        c, seen, cur = [], {at}, at
        for _ in range(24):
            up = None
            for r in G.refs(cur, 8) or ():
                if r[0] == 0:
                    c.append(r)
                    return c
                if r[0] not in seen and r[2] != "int":
                    up = r
                    break
            if up is None:
                return c
            c.append(up)
            seen.add(up[0])
            if up[0] in named:
                return c
            cur = up[0]
        return c

    def name(at, n, t):
        o = G.obj(at) if t is not None else None
        what = ""
        if o is not None and t in ("tuple", "list", "str", "dict", "bytes"):
            what = " = " + repr(o)[:60]
        return where(at, n, t) + what

    def where(at, n, t):
        c = chain(at)
        top = None
        for i in range(len(c) - 1, -1, -1):
            if c[i][0] in named:
                top = i
                break
        if top is None:
            return " < ".join(r[2] or ("root" if r[0] == 0 else "block") for r in c) or "unheld"
        p, o = named[c[top][0]]
        steps = [r for r in reversed(c[:top]) if r[2] is not None] + [(at, 0, t or "block")]
        for s, r in enumerate(steps):
            for k, v in kids(o):
                if G.at(v) == r[0]:
                    p, o = p + k, v
                    break
            else:
                return p + " > " + " > ".join(x[2] for x in steps[s:])
        return p
    return name


def lasting(loop):
    import array
    import moy_gcwalk as G
    import moy_loop
    import moy_mem
    ws = loop.ws
    # The loop paces a frame to no less than a millisecond, not the
    # board's 60 a second: the session's frames are counted, and its
    # dt is FRAME_S whatever the wall clock (test_frame_alloc's _Loop).
    moy_loop.fps(1000)
    ws.cart_net = _Net(json.load(open(ROOT + "/net/routes.json")))
    if DESK:
        ws.home.open_desk()
    _steps(loop, 30)
    _settle(loop)
    errs = {}
    one = _desk_round if DESK else _round
    got = array.array("i", [0] * (4 * LASTING_ROUNDS))
    types2 = None
    for r in range(LASTING_ROUNDS):
        one(loop, errs)
        if r == 1:
            # read twice, so the read that stays counts itself as the last
            # round's read will (made before the census that counts it)
            types2 = G.types()
            types2 = G.types()
        c = G.census()
        held = [n for _at, n in moy_mem.bufs()]     # the buffers outside the heap
        got[4 * r] = c[0] + len(held)
        got[4 * r + 1] = c[1] + sum(held)
        got[4 * r + 2] = c[2]
        got[4 * r + 3] = c[3]
        c = held = None
        if r == 1:
            G.snap()
    types = G.types()
    count, nbytes, rows = G.born(32)
    name = _namer(ws)
    born = [(n, t or "-", name(at, n, t)) for at, n, t in rows]
    # the types that grew, a few of each
    was = {}
    for t, n, b in types2:
        was[t] = n
    grew = sorted(((n - was.get(t, 0), t) for t, n, b in types if n > was.get(t, 0)),
                  key=lambda r: -r[0])[:6]
    for _d, t in grew:
        for at, n, tt in G.born(12, t if t is not None else "")[2]:
            born.append((n, tt or "-", name(at, n, tt)))
    print("RESULT " + json.dumps({"rounds": list(got), "errs": errs, "born": born,
                                   "types2": types2, "types": types,
                                   "born_count": count, "born_bytes": nbytes,
                                   "top": ws.wm.top_kind(),
                                   "windows": sorted(getattr(ws.wm, "windows", {}))}))
'''


def _stage_more(dest, desk):
    """Every shipped app, the carts a round plays and the fonts of the
    tier's image, beside what _run stages."""
    _stage_fonts(dest, P4 if desk else TDECK)
    from runtime.shell.app_decls import APPS
    names = [a["folder"] for a in APPS] + ["moybyte.calc", "moybyte.sakura_lua",
                                           "moybyte.bullet_storm"]
    for name in names:
        d = dest / "carts" / (name + ".moy")
        if not d.exists():
            shutil.copytree(ROOT / "system_carts" / (name + ".moy"), d)


@pytest.fixture(scope="module", params=TIERS)
def session(request, tmp_path_factory, once):
    """(tier, the RESULT line's dicts, the last run's output) of one tier's
    session, played again while a pin has been passed in every one."""
    from runtime.shell.app_decls import APPS
    tier = request.param
    desk = tier == "desk"
    driver = (DRIVER.replace("@ROUNDS@", str(ROUNDS))
              .replace("@DESK@", repr(desk))
              .replace("@DESK_KEEP@", repr(DESK_KEEP))
              .replace("@APPS@", repr(tuple(a["id"] for a in APPS)))
              .replace("@PAGES@", repr(PAGES))
              .replace("@CARTS@", repr(CARTS))
              .replace("@SKIP@", repr(tuple(os.environ.get("LASTING_SKIP", "").split(",")))))

    def run():
        info, text = _run(tmp_path_factory.mktemp("lasting_" + tier), entry="lasting",
                          more=driver, stage=lambda dest: _stage_more(dest, desk), desk=desk,
                          why="This is the only check that a session keeps nothing new "
                              "on the boards' Python heap round after round; a board finds "
                              "it only as a shrinking largest free run, fifty minutes in.")
        return info, text

    def held():
        infos = []
        for _ in range(TRIES):
            info, text = run()
            infos.append(info)
            if not any(_in_each(said, infos) for said in (
                    _grown, _shrunk, lambda i: _made_again(tier, i))):
                break
        return infos, text
    infos, text = once("lasting_state_" + tier, held)
    return tier, infos, text


def _in_each(said, infos):
    """What `said` says of the last session when it says something of each,
    else None."""
    each = [said(info) for info in infos]
    return each[-1] if all(each) else None


def _rounds(info):
    r = info["rounds"]
    return [tuple(r[i:i + 4]) for i in range(0, len(r), 4)]


def test_every_step_of_the_session_ran(session):
    """Each app, page, popover and cart opened, ran and closed, and no frame
    raised: a step that fails every round logs every round, which reads as
    growth."""
    tier, infos, text = session
    info = infos[-1]
    assert not info["errs"], "\n".join("%s: %s" % kv for kv in sorted(info["errs"].items()))
    raised = [ln for ln in text.splitlines() if "error" in ln.lower() and "Traceback" not in ln]
    assert "Traceback" not in text, "a frame raised:\n" + "\n".join(sorted(set(raised))[:20])
    assert info["top"] == TOP[tier], info["top"]
    if tier == "desk":
        assert set(info["windows"]) <= set(DESK_KEEP), info["windows"]


def _born_text(info):
    grown = _types_grown(info)
    return ("by type, what changed from round 2 (blocks, bytes):\n%s\n"
            "alive at the end and not after round 2 (%d blocks, %d B; with what a round "
            "makes again among it), the largest first and the largest of each type that "
            "grew, by the path that holds each:\n%s\n"
            "LASTING_SKIP=apps,settings,carts,editor or a title leaves steps out of the "
            "session, to find the one that keeps it."
            % ("\n".join("  %+5d %+8d B  %s" % (d, b, t) for t, d, b in grown),
               info["born_count"], info["born_bytes"],
               "\n".join("  %6d B %-10s %s" % tuple(b) for b in info["born"])))


def _types_grown(info):
    """[(type, blocks, bytes)] that changed from round 2 to the last, the
    most bytes first."""
    was = {t: (n, b) for t, n, b in info["types2"]}
    now = {t: (n, b) for t, n, b in info["types"]}
    out = []
    for t in set(was) | set(now):
        (n0, b0), (n, b) = was.get(t, (0, 0)), now.get(t, (0, 0))
        if (n, b) != (n0, b0):
            out.append((t or "(no type)", n - n0, b - b0))
    return sorted(out, key=lambda r: -r[2])


def _grown(info):
    """What the last round keeps that the second did not, in words, or None."""
    rounds = _rounds(info)
    blocks2, bytes2 = rounds[1][0], rounds[1][1]
    blocks, nbytes = rounds[-1][0], rounds[-1][1]
    if blocks - blocks2 <= SLACK_BLOCKS and nbytes - bytes2 <= SLACK_BYTES:
        return None
    return ("after round 2: %d blocks, %d B live; after round %d: %d blocks, %d B. Make what "
            "lasts once at the start, or reuse it in place.\n%s\nrounds (blocks, bytes, "
            "largest free run, free): %s"
            % (blocks2, bytes2, len(rounds), blocks, nbytes, _born_text(info), rounds))


def _shrunk(info):
    """What the largest free run lost since round 2, in words, or None."""
    rounds = _rounds(info)
    best = max(rounds[-1][2], rounds[-2][2])
    if best >= rounds[1][2] - RUN_SLACK:
        return None
    return ("the largest free run fell from %d B after round 2 to %d B at best after rounds "
            "%d and %d.\n%s\nrounds (blocks, bytes, largest free run, free): %s"
            % (rounds[1][2], best, len(rounds) - 1, len(rounds), _born_text(info), rounds))


def _made_again(tier, info):
    """The bytes the later rounds made again and kept against the tier's pin,
    in words, or None within it."""
    name = "MADE_AGAIN" if tier == "handheld" else "DESK_MADE_AGAIN"
    pinned = MADE_AGAIN if tier == "handheld" else DESK_MADE_AGAIN
    got = info["born_bytes"]
    if got > pinned + MADE_AGAIN_NOISE[tier]:
        return ("the rounds after the second made again and kept %d B, over %s's %d B: "
                "something now makes a lasting block anew on each visit. Make it once and reuse "
                "it in place.\n%s" % (got, name, pinned, _born_text(info)))
    if got < pinned - MADE_AGAIN_FALL:
        return ("the rounds after the second made again and kept %d B, well under %s's "
                "%d B: a fix has landed. Lower %s to what the session makes now and "
                "take what went out of %s_FROM (LASTING_SKIP measures each step "
                "alone)." % (got, name, pinned, name, name))
    return None


def test_a_round_keeps_nothing_the_round_before_did_not(session):
    _tier, infos, _text = session
    said = _in_each(_grown, infos)
    assert said is None, said


def test_the_largest_free_run_holds_from_round_two(session):
    _tier, infos, _text = session
    said = _in_each(_shrunk, infos)
    assert said is None, said


def test_what_a_round_makes_again_stays_within_its_list(session):
    tier, infos, _text = session
    said = _in_each(lambda info: _made_again(tier, info), infos)
    assert said is None, said
