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

It boots the T-Deck's console on the desktop MicroPython in the boards'
object model (tests/test_frame_alloc.py's `_run`: the real run_desktop over
fakes of the hardware) and plays ROUNDS rounds of one session: every shipped
app opened and closed, Settings and its pages, the bar's popovers, the
Editor, the browser console's and SSH's status lit and put out, and carts of
each tier the host runs (Python, Lua, and the compiled tier's frame probe).
After each round it collects and reads the heap block by block
(native/moy_kernel/moy_gcwalk.c, the board's gc walk built into the host):
the live blocks, their bytes, and the largest free run.

WHAT IT PINS. From the second round (the first makes what a first visit
makes once: the lasting state each app keeps by design) to the last:

  * the live blocks and their bytes do not grow by more than SLACK_BLOCKS
    and SLACK_BYTES;
  * the largest free run does not shrink by more than RUN_SLACK (the better
    of the last two rounds: a block a round makes again can land at the
    run's edge one round and elsewhere the next, while a run that keeps
    shrinking shrinks in both);
  * what the later rounds make again and keep (alive at the end, not alive
    after round 2: a new ui context per visit, a layer built again per open)
    stays within MADE_AGAIN, pinned with MADE_AGAIN_FROM, the reasoned list
    of what does so today.

What it names when one fails: what changed by type, and every block alive at
the end that was not alive after the second round, by type, size and the
path that holds it (a module's attribute, a dict's key, a list's place).
MicroPython keeps no allocation site, so the holder's path is the site;
LASTING_SKIP leaves steps out of the session to find the one that keeps it.

MADE_AGAIN only shrinks: a total that falls well under it fails until the
pin is lowered and what went is taken out of MADE_AGAIN_FROM, as
tests/test_mem_ratchet.py's pins do.
"""

import os
import shutil

import pytest

from test_frame_alloc import ROOT, _run

# The session runs on the wall clock (a swipe's pointer feed, a toast's end,
# the settle between steps), and a loaded machine stretches it past timers a
# machine to itself never reaches: one run in eight beside seven others made
# a different session. It runs alone.
pytestmark = pytest.mark.serial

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
# moves with where a block made again lands: an 8928 B context or Paint's
# layer at the edge one round and lower the next (41696 B alternating, two
# runs in eight beside seven others: up to 50 KiB). A block kept each round
# moves it every round and the live bytes with it, which SLACK_BYTES holds.
RUN_SLACK = 64 * 1024

# What the rounds after the second make again and keep (alive at the end,
# not alive after round 2), in bytes, measured 2026-12-21 over eight runs at
# once: 128 to 132 KiB. An object made again is a block placed anew
# mid-session, the class #456 is about, and these have not been rid of it
# yet; what makes it, each step measured alone with LASTING_SKIP (the parts
# overlap, so they do not add up to the whole):
MADE_AGAIN_FROM = (
    # about 97 KiB: Paint builds its app layer, engine, document and its
    # AppContext's ui context (an 8928 B bytearray) again on each open, and
    # ArtworkService keeps the last ones
    "paint",
    # about 26 KiB: the Editor's CardsLayer and its page host each make a ui
    # context on each open
    "editor",
    # about 10 KiB: one other app's AppContext makes a ui context on each open
    "apps",
    # about 7 KiB: a cart's run, its Project and the run's records
    "carts",
    # about 5 KiB: Settings' pages, their rows' dicts made again on each open
    "settings",
)
MADE_AGAIN = 132 * 1024
# ...and what the total may move from run to run: the wall clock's frames (a
# toast's end, the settle) and the driver's own answers. A new 8928 B
# context per visit shows above it.
MADE_AGAIN_NOISE = 3 * 1024
# A total this far under MADE_AGAIN means an entry is gone: take it out.
MADE_AGAIN_FALL = 8 * 1024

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
    """Steps until no toast, coast or deferred cover is owed, at most 600."""
    ws = loop.ws
    for _ in range(600):
        now = time.ticks_ms()
        if not (ws.toast_until and time.ticks_diff(ws.toast_until, now) > 0):
            break
        loop.step()


SKIP = @SKIP@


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
    _settle(loop)
    _steps(loop, 10)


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
    ws = loop.ws
    ws.cart_net = _Net(json.load(open(ROOT + "/net/routes.json")))
    _steps(loop, 30)
    _settle(loop)
    errs = {}
    got = array.array("i", [0] * (4 * LASTING_ROUNDS))
    types2 = None
    for r in range(LASTING_ROUNDS):
        _round(loop, errs)
        if r == 1:
            # read twice, so the read that stays counts itself as the last
            # round's read will (made before the census that counts it)
            types2 = G.types()
            types2 = G.types()
        c = G.census()
        got[4 * r] = c[0]
        got[4 * r + 1] = c[1]
        got[4 * r + 2] = c[2]
        got[4 * r + 3] = c[3]
        c = None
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
                                   "top": ws.wm.top_kind()}))
'''


def _stage_more(dest):
    """Every shipped app and the carts a round plays, beside what _run
    stages."""
    from runtime.shell.app_decls import APPS
    names = [a["folder"] for a in APPS] + ["moybyte.calc", "moybyte.sakura_lua",
                                           "moybyte.bullet_storm"]
    for name in names:
        d = dest / "carts" / (name + ".moy")
        if not d.exists():
            shutil.copytree(ROOT / "system_carts" / (name + ".moy"), d)


@pytest.fixture(scope="module")
def session(tmp_path_factory, once):
    from runtime.shell.app_decls import APPS
    driver = (DRIVER.replace("@ROUNDS@", str(ROUNDS))
              .replace("@APPS@", repr(tuple(a["id"] for a in APPS)))
              .replace("@PAGES@", repr(PAGES))
              .replace("@CARTS@", repr(CARTS))
              .replace("@SKIP@", repr(tuple(os.environ.get("LASTING_SKIP", "").split(",")))))

    def run():
        info, text = _run(tmp_path_factory.mktemp("lasting"), entry="lasting", more=driver,
                          stage=_stage_more,
                          why="This is the only check that a session keeps nothing new "
                              "on the boards' Python heap round after round; a board finds "
                              "it only as a shrinking largest free run, fifty minutes in.")
        return info, text
    return once("lasting_state", run)


def _rounds(info):
    r = info["rounds"]
    return [tuple(r[i:i + 4]) for i in range(0, len(r), 4)]


def test_every_step_of_the_session_ran(session):
    """Each app, page, popover and cart opened, ran and closed, and no frame
    raised: a step that fails every round logs every round, which reads as
    growth."""
    info, text = session
    assert not info["errs"], info["errs"]
    raised = [ln for ln in text.splitlines() if "error" in ln.lower() and "Traceback" not in ln]
    assert "Traceback" not in text, "a frame raised:\n" + "\n".join(sorted(set(raised))[:20])
    assert info["top"] == "launcher", info["top"]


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


def test_a_round_keeps_nothing_the_round_before_did_not(session):
    info, _text = session
    rounds = _rounds(info)
    blocks2, bytes2 = rounds[1][0], rounds[1][1]
    blocks, nbytes = rounds[-1][0], rounds[-1][1]
    assert blocks - blocks2 <= SLACK_BLOCKS and nbytes - bytes2 <= SLACK_BYTES, (
        "after round 2: %d blocks, %d B live; after round %d: %d blocks, %d B. Make what "
        "lasts once at the start, or reuse it in place.\n%s\nrounds (blocks, bytes, "
        "largest free run, free): %s"
        % (blocks2, bytes2, len(rounds), blocks, nbytes, _born_text(info), rounds))


def test_the_largest_free_run_holds_from_round_two(session):
    info, _text = session
    rounds = _rounds(info)
    best = max(rounds[-1][2], rounds[-2][2])
    assert best >= rounds[1][2] - RUN_SLACK, (
        "the largest free run fell from %d B after round 2 to %d B at best after rounds "
        "%d and %d.\n%s\nrounds (blocks, bytes, largest free run, free): %s"
        % (rounds[1][2], best, len(rounds) - 1, len(rounds), _born_text(info), rounds))


def test_what_a_round_makes_again_stays_within_its_list(session):
    info, _text = session
    pinned = MADE_AGAIN
    got = info["born_bytes"]
    assert got <= pinned + MADE_AGAIN_NOISE, (
        "the rounds after the second made again and kept %d B, over MADE_AGAIN's %d B: "
        "something now makes a lasting block anew on each visit. Make it once and reuse "
        "it in place.\n%s" % (got, pinned, _born_text(info)))
    assert got >= pinned - MADE_AGAIN_FALL, (
        "the rounds after the second made again and kept %d B, well under MADE_AGAIN's "
        "%d B: a fix has landed. Lower MADE_AGAIN to what the session makes now and "
        "take what went out of MADE_AGAIN_FROM (LASTING_SKIP measures each step "
        "alone)." % (got, pinned))
