"""Repo-wide pytest setup: bare imports of SHARED runtime modules must always
resolve to the canonical runtime/ source, never a build-staged copy.

Several test files put the firmware staging tree
(device) on sys.path to import the
AUTHORED device modules (moy_webhost, device canvas parity, diag, ...). That
same directory also holds BUILD-STAGED copies of the shared runtime/ sources
(console.py, editors_code.py, web_view.py, web_view_page.py, ... -- gitignored,
re-staged by every firmware build), and both the device modules and the shared
modules themselves import each other bare-first (the device freeze has no
`runtime` package). So once the staging dir is on sys.path, the FIRST bare
import of a shared name binds whatever the LAST firmware build staged --
yesterday's artifact silently shadowing today's runtime/ edit, with the winner
decided by pytest's collection order.

This bit for real (2026-07-10): a runtime/web_view_page.py fix made its
page-source guard (test_browser_page_sends_neutral_pan_on_arrow_release) pass
alone but fail in every full-suite run, because a since-deleted suite's
collection had already cached the pre-fix staged page under the bare
`web_view_page` name, and runtime/web_view.py's bare-first import picked it up.

The runtime package's own finder (`runtime.FlatFinder`, first on
sys.meta_path) routes any bare import whose name matches a runtime/ module (any
subfolder) to that runtime module object itself, so the repo source always wins
on the host no matter what staging dirs a test added or what order files were
collected in. This conftest imports the package before any test, adds the two
names a build stages under ANOTHER basename, and resolves the authored
device-only modules from their tree; the device itself is untouched by
definition (conftest never ships).
"""

import importlib
import importlib.util
import importlib.abc
import importlib.machinery
import os
import sys
import tempfile
import time

import pytest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The machine's timing log (tools/timings.py) records real runs only: a test
# that runs a timed tool writes nowhere unless it names its own log.
os.environ["MOYBYTE_TIMINGS"] = os.devnull
# A host run holds no board: the sessions its tools take (tools/board_session.py)
# lock files of their own, never a board a pass on this machine is holding.
if not os.environ.get("MOYBYTE_GLASS_BOARD"):
    os.environ["MOYBYTE_SESSION_DIR"] = tempfile.mkdtemp(prefix="moy-sessions-")
# A pack a test builds goes to a store of its own, never the machine's
# console store (tools/packsrv) that answers the boards' mirrors.
os.environ["MOYBYTE_CONSOLE_STORE"] = tempfile.mkdtemp(prefix="moy-console-")
# ONE repo-root sys.path insert for the whole suite (2026-08-18). 83 test
# files each carried the same four-line header for this; pytest imports
# conftest before collecting any of them, so this is the only copy now. Test
# files keep their OWN inserts only for EXTRA dirs some need (ROOT/"tools", a
# board modules tree, an experiments dir).
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

# Shared modules the build stages under a DIFFERENT bare name, and native
# modules whose host face is a ctypes binding under runtime/.
_RENAMED = {"moy_font": "font", "moy_net": "net_binding"}


class _RenamedRuntimeFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        name = _RENAMED.get(fullname)
        if name is None:
            return None
        import runtime
        return importlib.machinery.ModuleSpec(fullname,
                                              runtime._SameModule(name))


# Device-only modules: authored in the T-Deck modules/ tree with no runtime/
# counterpart, so the finder above deliberately ignores them. They import each
# other by bare name the way the frozen device build does (device_api does
# `from moy_lua_glue import ...`), which on the host resolves only if something
# already put that name in sys.modules.
#
# Test files used to do that by hand, listing the modules they expected to
# need. A list like that is wrong the moment a device module gains an import:
# test_device_seed_parity.py's omitted moy_lua_glue, so it passed in a full run
# -- where an earlier-collected file happened to have registered it -- and
# failed with 11 errors when run alone. That is the worst failure shape there
# is: it punishes exactly the person running the one file they just touched.
#
# Resolving them from the tree instead means the next device module needs no
# test change. Runtime modules still win: their names are subtracted, so a staged
# copy can never shadow the source of truth.
_DEVICE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "device")
# `_ota_build` is EXCLUDED: build.sh writes it (gitignored) with this machine's
# last build channel/version/label, and moy_ota imports it when present. Resolving
# it here made the suite read differently on a machine that had built firmware than
# on one that had not -- which is how a stale `LABEL="v2"` masked the FIRMWARE_NAME
# change locally and only failed in CI. Host tests see the committed source's
# identity, always; a test that wants a stamp sets the module globals itself.
_BUILD_STAMPED = {"_ota_build"}
_DEVICE_ONLY = set()     # filled once the runtime package is imported, below


@pytest.fixture(autouse=True)
def _no_local_build_stamp(monkeypatch):
    """The SECOND door onto the same bug the `_ota_build` exclusion above closed.

    build.sh stamps its identity in two places: the `_ota_build` module the device
    imports (excluded above) and `dist/current/ota_build.json`, which
    tools/gen_ota_manifest reads as `CLI > stamp > FIRMWARE_VERSION`. Nothing
    neutralized the second, so on a machine that had built firmware the manifest
    defaulted to THAT build's version and test_main_defaults_version_from_moy_ota
    failed -- while CI, with no dist/ tree, passed. Green or red by whether you
    had run build.sh, which is precisely what 867e676 set out to end.

    Stubbing the READER (not the OTA_BUILD_JSON constant) is deliberate:
    `def read_ota_build(path=OTA_BUILD_JSON)` binds that default at def time, so
    monkeypatching the constant is accepted in silence and changes nothing. A
    test that wants a stamp sets this back to `lambda *_: {...}` -- explicit,
    like the `_ota_build` rule above.

    THIRD door (2026-08-03): the finder exclusion above only stops THIS conftest
    from resolving `_ota_build` -- a test file that puts the firmware modules/
    dir on sys.path itself (a suite that does so at import time, for the
    whole process) re-opens it, and under xdist whichever test execs moy_ota.py
    on that worker afterwards reads the machine's last build stamp again
    (spotted as version_label()=='v2' from a stale bisect build). sys.modules
    [name]=None makes `import _ota_build` raise ImportError no matter what the
    path says, and moy_ota's try/except then keeps the committed identity."""
    monkeypatch.setitem(sys.modules, "_ota_build", None)
    try:
        import gen_ota_manifest
    except ImportError:      # tools/ not on the path for this test module
        return
    monkeypatch.setattr(gen_ota_manifest, "read_ota_build", lambda *a, **k: {})


class _DeviceModuleFinder(importlib.abc.MetaPathFinder):
    """Resolve a bare device-only import from the authored modules/ tree."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname not in _DEVICE_ONLY:
            return None
        return importlib.util.spec_from_file_location(
            fullname, os.path.join(_DEVICE_DIR, fullname + ".py"))


# Runtime names first: a device module must never shadow a shared one.
sys.meta_path.insert(0, _DeviceModuleFinder())
sys.meta_path.insert(0, _RenamedRuntimeFinder())

# A module this checkout no longer has fails here as it fails in CI: neither
# the shared venv's editable finder (which maps `runtime` to the MAIN
# checkout) nor a stale build-staged copy may stand in for it
# (tests/import_guard.py, pinned by tests/test_import_guard.py).
import import_guard  # noqa: E402  (tests/ is on sys.path for its conftest)

import_guard.drop_foreign_editable_finders(_REPO_ROOT)
sys.meta_path.insert(2, import_guard.StagedCopyRefusal(
    import_guard.staging_dirs(_REPO_ROOT)))

# The package's finder goes first on sys.meta_path as it imports.
import runtime  # noqa: E402

_DEVICE_ONLY.update({
    f[:-3] for f in os.listdir(_DEVICE_DIR)
    if f.endswith(".py") and f != "__init__.py"
} - runtime.FlatFinder.names - set(_RENAMED) - _BUILD_STAMPED)


def pytest_addoption(parser):
    """`--update-goldens` -- the explicit re-baseline switch for the shell
    pixel goldens (tests/test_shell_goldens.py, UI refactor Phase 0).

    Re-baselining must be a deliberate act, never a side effect of a run, so
    the harness rewrites tests/shell_goldens/hashes.json ONLY when this flag
    (or MOYBYTE_UPDATE_GOLDENS=1) is given. Registered here because pytest
    accepts pytest_addoption in initial conftests only, and pyproject's
    `testpaths = ["tests"]` makes this one initial for a bare `pytest` too."""
    parser.addoption("--update-goldens", action="store_true", default=False,
                     help="rewrite tests/shell_goldens/hashes.json from this "
                          "run (shell pixel goldens; run with -p no:xdist)")


def _pictures_said():
    """A failed `==` of two large buffers is said by tests/pictures.py. It
    stands before pytest's own words, not beside them as a
    pytest_assertrepr_compare hook does, for those are what takes minutes."""
    import pictures
    from _pytest.assertion import util
    theirs = util.assertrepr_compare

    def assertrepr_compare(op, left, right, **kw):
        lines = pictures.said(left, right) if op == "==" else None
        return ["the two are not one"] + lines if lines else theirs(op, left, right, **kw)

    util.assertrepr_compare = assertrepr_compare


def _audio_sessions():
    """The sessions holding a row of the kernel's table now."""
    au = sys.modules.get("runtime.audio_session")
    return list(au._LIVE) if au is not None else []


def _audio_reset(before=()):
    """Every session opened since `before` was taken closed, and the console's
    level full."""
    au = sys.modules.get("runtime.audio_session")
    if au is None:
        return
    for s in list(au._LIVE):
        if s not in before:
            s.close()
    na = au._NA[0]
    if na:
        na.volume(7)


@pytest.fixture(autouse=True)
def _banners_down():
    """The kernel's banners (native/moy_play/moy_chrome.h) are one per
    process and go by the real clock, so one a test raised, a badge's for
    MOY_CHROME_TOAST_MS, stood over the next test's game: each is taken down
    with its test."""
    yield
    mp = sys.modules.get("runtime.moy_play")
    if mp is not None and mp._CREADY[0]:
        mp.chrome_notice("", "", "check", 0)
        mp.chrome_toast_arm("", "", "", False, 0)
        mp.chrome_note("", "", "", 0)


@pytest.fixture(autouse=True)
def _steady_console():
    """What a console reads of the machine under it stands still in a test:
    a game's tick costs nothing, where one the machine was slow at has the
    game's scheduler leave frames undrawn (native/moy_play/moy_tick.c),
    and the wall clock stays at the test's start, where a minute that turns
    draws the bar's clock again. A test of either sets its own over this
    (`wallclock._now`, the Player's `sched`). The ticks still run
    (`ws_helpers.hold_ticks` holds them)."""
    with pytest.MonkeyPatch.context() as mp:        # its own: a test may undo `monkeypatch`
        player = sys.modules.get("runtime.player")
        if player is not None:
            class FreeTicks(player.TickScheduler):
                __slots__ = ()

                def plan(self, dt):
                    self.note_tick(0.0)
                    return super().plan(dt)

            mp.setattr(player, "TickScheduler", FreeTicks)
        wc = sys.modules.get("runtime.wallclock")
        if wc is not None:
            # (the machine's time, not `_now`'s: a test that set that through
            # `monkeypatch` may have left its own there)
            mp.setattr(wc, "_now", lambda now=int(time.time()): now)
        yield


@pytest.fixture
def running_clock(_steady_console):
    """The wall clock runs in this test, for one that holds it against the
    machine's own."""
    from runtime import wallclock
    with pytest.MonkeyPatch.context() as mp:        # its own: `monkeypatch` may be undone after
        mp.setattr(wallclock, "_now", lambda: int(time.time()))     # _steady_console, and leave its still clock to later tests
        yield


@pytest.fixture(autouse=True)
def _audio_back():
    """The kernel's audio is one per process (native/moy_audio's session table,
    the console's level, the mix's rate), as it is one per board. A test that
    turns the console down would silence every later test on the worker, so
    the level goes back to full after each. A session a test opened and
    dropped unclosed (a Junior page's audition cut off with its console) keeps
    its row of the table, which is SESSIONS long: the running set admits a run
    only to a row the other owners leave (`procs._rows`), so a later test on
    the worker was refused its fourth game. Each session a test opened is
    closed after it; those a wider fixture opened before it stay."""
    before = _audio_sessions()
    yield
    _audio_reset(before)


def _theme_reset():
    try:
        from runtime import ui_draw
    except ImportError:
        return
    ui_draw.use_shape(None)
    ui_draw.use_depth(None, False)
    ui_draw.theme_uninstall()
    ui_draw.cart_text(False)
    for role in ("ui", "title", "mono", "caption", "key", "op", "result", "tap",
                 "tap_caption"):
        ui_draw.use_font(role, 0)
    ui_draw.use_hero(0)
    ui_draw.print_font(0)
    # ...and the bars a look placed (its layout, its bar heights) are the
    # default's again, as the depth is
    from runtime import layout_base
    layout_base.place_bar_h()
    layout_base.place_bars(layout_base.DEFAULT_BARS)
    layout_base.place_class(layout_base.HANDHELD)
    layout_base.in_window(False)
    layout_base.in_pane(False)
    layout_base.dock_keys(0)
    ui_draw.input_kind("keys")
    ui_draw.marks(True, True)
    # the frames' clock is the console's, set each loop pass: a test that
    # begins frames itself starts with none (every glide lands at once)
    ui_draw.frame_dt(0)
    ui_draw.moving_take()


@pytest.fixture(autouse=True)
def _documents_closed():
    """The documents open are one list per process
    (runtime/system/open_guard.py), as they are one per console: one a test
    left open is closed with it, or the next test's console finds it in use."""
    yield
    guard = sys.modules.get("open_guard")
    if guard is not None:
        guard._docs.clear()


@pytest.fixture(autouse=True)
def _ledger_caches_back():
    """The PSRAM ledger is one per process (native/moy_kernel/moy_mem.c), as
    it is one per board: its chaos lever goes back off after each test, and
    the ledger's memory of a refused cache with it, so a refusal one test made
    is no later test's."""
    yield
    import sys
    mm = sys.modules.get("moy_mem")
    if mm is not None and hasattr(mm, "chaos"):
        mm.chaos(mm.CHAOS_OFF)


@pytest.fixture(autouse=True)
def _services_ended():
    """The scheduler is one per process (runtime/system/scheduler.py's SCHED),
    as it is one per board: a service a test left, running or ended, is a row
    a later test's console meets, whose game then asks first because a
    service listens (runtime/run/game_boot.py). The rows a test made go
    with it; those a wider fixture made before it stay, with its console, and
    a stand-in for a row is its test's own to take back."""
    m = sys.modules.get("scheduler")
    before = m is not None and bool(m.SCHED.procs)
    yield
    m = sys.modules.get("scheduler")
    rows = getattr(getattr(m, "SCHED", None), "procs", None) or {}
    if not before and any(isinstance(p, m.Proc) for p in rows.values()):
        m.SCHED.reset()


# The module globals that hold a console one per process, as a board holds
# one: (module, what lets it go). Each keeps the last console a test built,
# and with it every canvas row and ledger cache that console made, until a
# later test's console replaces it; a worker that ran a dozen consoles' tests
# held a dozen consoles' caches and filled the ledger's slots
# (MOY_MEM_CACHES), after which every cache a test asked for was refused.
def _strip_reset(m):
    m.reset()                       # its own: the strip's layers, canvas and page


def _code_ui_reset(m):
    m._ws[0] = None


def _editor_ui_reset(m):
    m._host[0] = None


def _storybook_reset(m):
    m._LAYER[0] = None


def _bar_engine_reset(m):
    m._PAGE[0] = None


def _devices_reset(m):
    m.console = m.grants = m.cart_of = None


def _handbook_reset(m):
    m.s._v["part"] = m.PARTS[0]     # the part the book was left on, which its next open keeps
    m._mode[0] = m._mode[1] = False  # the rail beside the page, as the last console's window laid it
    m.s._v["code"].ed.clip = None   # the console's clipboard, which `open` lends it


def _paint_reset(m):
    m._pause(None)


def _music_reset(m):
    m.STREAM.on_change = None       # the app's frame-owed callback, its layer bound
    m.STREAM._end()                 # what a test left playing: Music keeps its page while something does


def _editor_settings_reset(m):
    m._put[0] = ()                  # the pickers' pictures, their renders the host's


def _moycore_reset(m):
    for h in list(m._RUNS):         # a Lua run the test left open, and its console
        m._CUR[0] = h
        m.close()


_CONSOLE_GLOBALS = (("wm_strip", _strip_reset), ("code_ui", _code_ui_reset),
                    ("editor_ui", _editor_ui_reset), ("storybook_app", _storybook_reset),
                    ("bar_engine", _bar_engine_reset),
                    ("devices", _devices_reset), ("handbook_app", _handbook_reset),
                    ("music_app", _music_reset), ("paint_app", _paint_reset),
                    ("editor_settings", _editor_settings_reset),
                    ("moycore", _moycore_reset))

# A host's ledger has no PSRAM to run short of: a cache it refuses for want
# of a slot or a table entry is a console some test kept, never the headroom
# rule, and the test that met it fails saying so.
_LEAK_WHY = ("every cache slot is taken", "the block table is full")
# A console is a web of cycles, so the caches of one a test let go stay
# booked until the collector's oldest generation runs, which a file of
# console tests outpaces: past this many live caches (a quarter of
# MOY_MEM_CACHES) a test's teardown collects.
_CACHES_COLLECT = 64
# The tests after which more caches than before stayed live through a
# collection, on this worker: (the caches, the test). What holds them is
# theirs or their file's, and a later test is the one that finds no slot.
_CACHES_KEPT = []


@pytest.fixture(autouse=True)
def _console_globals_back(request):
    """After each test, the module globals that hold a console let it go
    (`_CONSOLE_GLOBALS`), so its canvas rows and ledger caches go with the
    test's references; and a test whose cache the ledger refused for a slot
    or a table entry fails, naming the reason, instead of drawing without
    it and failing downstream on what it did not draw."""
    mm = sys.modules.get("moy_mem")
    st = mm.stats() if mm is not None and hasattr(mm, "stats") else None
    yield
    for name, reset in _CONSOLE_GLOBALS:
        m = sys.modules.get(name)
        if m is not None:
            try:
                reset(m)
            except AttributeError:      # a test's stand-in for the module
                pass
    mm = sys.modules.get("moy_mem")
    if st is None and mm is not None and hasattr(mm, "stats"):
        st = (0,) * 16
    if st is not None:
        now = mm.stats()
        if now[14] > _CACHES_COLLECT:
            import gc
            gc.collect()
            live = mm.stats()[14]
            if live <= _CACHES_COLLECT:
                _CACHES_KEPT.clear()
            elif live > (_CACHES_KEPT[-1][0] if _CACHES_KEPT else _CACHES_COLLECT):
                _CACHES_KEPT.append((live, request.node.nodeid))
        why = mm.why()
        if now[9] > st[9] and any(w in why for w in _LEAK_WHY):
            pytest.fail("the ledger refused %d cache(s) this test asked for: %s (%d caches "
                        "live): a module global or fixture still holds an earlier "
                        "test's console. Still live after: %s"
                        % (now[9] - st[9], why, now[14], "; ".join("%d %s" % k for k in _CACHES_KEPT[-8:])
                           or "none, so they are this test's own"), pytrace=False)


@pytest.fixture(autouse=True)
def _theme_shape_back():
    """The toolkit's installed shape is one per process (native/moy_ui), as it
    is one per board, and a workstation installs its theme's at boot. A test
    that built one would restyle every widget a later test on the worker
    draws, so before and after each test the empty shape is in force, the
    depth and the marks are the default theme's in its dark mode (the shape
    does not carry them; a workstation's `_go_live` installs its own), no
    theme package is installed (a later test's Settings would list its
    layout), every font role and the print font are petme128, the bars are
    the default's, and the input in use, the marks' focus switch and the
    metric class are a fresh process's (keys, on, the handheld's): a
    workstation places its class as it boots, and a test that left the
    desk's or touch in force would lay out and mark every later test's parts
    as that one's."""
    _theme_reset()
    yield
    _theme_reset()


@pytest.fixture(autouse=True)
def _console_state_fresh():
    """The toolkit's per-console state (the painted frame, what was drawn
    over it, the windowed WM's word, the host holding the keys) is one per
    process, as the console is one per board, and every workstation a test
    builds counts its frames from 0. A frame number a test left behind
    names a frame of the next test's: the FPS chip one drew over frame 2
    read as drawn over the next one's page at frame 2, whose frame then drew
    whole, so a draw budget or a shift frame's kind held only on the workers
    no such test had run on. Each test starts with a fresh process's
    (`ui_draw.console_reset`)."""
    try:
        from runtime import ui_draw
    except ImportError:
        yield
        return
    ui_draw.console_reset()
    yield
    ui_draw.console_reset()


# What one test may grow its process's resident memory by. The suite's largest
# grows it by under 200 MB; a test that keeps every frame it paints (a root
# buffer is up to 2 MB, a desk paints hundreds) passes 500 MB, and a dozen
# xdist workers holding that much is more memory than a workstation has.
_GROWTH_MB = 320


def _rss_kb():
    if os.environ.get("MOYHOST_ASAN"):
        # tools/asan_pytest.sh: the sanitizer keeps freed blocks in its
        # quarantine (1 GB there), so a test's frees do not bring the process
        # back down. Not measured.
        return None
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except OSError:                     # no procfs: not measured
        return None


@pytest.fixture(autouse=True)
def _lua_key_given_back():
    """A tool's main arms web_pack's Lua key for its process
    (`web_pack.sign_lua`), and a test that runs one would leave every later
    pack in its worker signing: the key each copy held is put back."""
    packs = [m for m in (sys.modules.get("web_pack"), sys.modules.get("tools.web_pack")) if m]
    held = [(m, m.LUA_KEY) for m in packs]
    yield
    for m, key in held:
        m.LUA_KEY = key
    for name in ("web_pack", "tools.web_pack"):
        m = sys.modules.get(name)
        if m is not None and m not in packs:
            m.LUA_KEY = None


@pytest.fixture(autouse=True)
def _memory_bounded():
    """A test leaves its process at most _GROWTH_MB larger than it found it."""
    before = _rss_kb()
    yield
    if before is not None:
        grown = (_rss_kb() - before) // 1024
        if grown > _GROWTH_MB:
            pytest.fail("the test grew its process by %d MB (at most %d): what does it "
                        "keep?" % (grown, _GROWTH_MB), pytrace=False)


# The on-glass suite (tests/glass) drives the board MOYBYTE_GLASS_BOARD names;
# a host run, which names none, does not collect it.
collect_ignore = [] if os.environ.get("MOYBYTE_GLASS_BOARD") else ["glass"]


def pytest_configure(config):
    _pictures_said()
    config.addinivalue_line(
        "markers", "serial: the test needs the wall clock to itself; `make test`, "
        "tools/preflight.sh and CI run the serial tests alone after the rest")
    config.addinivalue_line(
        "markers", "apart: each of the file's tests runs in a process of its own, a fork of one "
        "that has run no test (tests/apart.py)")
    config.addinivalue_line(
        "markers", "first_run: the test's carts are asked before their first run "
        "(app_perms.asks_first), as a cart that arrived as files is")
    config.addinivalue_line(   # here, not tests/glass/'s: a host test imports `glass`
        "markers", "chaos: the board pass's chaos stage runs the check too (MOYBYTE_GLASS_CHAOS)")


from apart import pytest_runtest_protocol, pytest_sessionfinish  # noqa: E402,F401 -- its hooks
from red_now import pytest_runtest_logreport, pytest_sessionstart  # noqa: E402,F401 -- its hooks


def pytest_runtest_setup(item):
    """A pixel test's moved frames (`pixel_goldens`) are its last run's; a
    test file's first test notes the canvas rows live as it begins."""
    import pixel_goldens
    pixel_goldens.clear(item.nodeid)
    if _ROWS[0] != item.path:
        _ROWS[0], _ROWS[1] = item.path, _canvas_rows()


# The canvas rows a test file may leave live, garbage collected, past those
# live as it began: its last console's few stay reachable from the module
# globals that name it and no teardown lets go (`ui_draw.UI_TARGET`; those
# `_CONSOLE_GLOBALS` names are let go); the glass has MOY_GLASS_ROWS (256). The rows an earlier
# file's console still holds, through a global this file never rebinds, are
# that file's, so the count a file begins with is where it is measured from.
CANVAS_ROWS_A_FILE_LEAVES = 64
_ROWS = [None, None]      # the file whose first test began last, the rows live then


def _canvas_rows():
    """The glass's live canvas rows after a collect, None before its library
    loads (`glass_binding`, under whichever package name imported it)."""
    for m in list(sys.modules.values()):
        lib = getattr(m, "_LIB", None)
        if (type(lib) is list and lib and lib[0]
                and (getattr(m, "__file__", None) or "").endswith("glass_binding.py")):
            import gc
            gc.collect()
            return lib[0].moy_canvas_count()
    return None


def pytest_runtest_teardown(item, nextitem):
    """A test file that leaves canvas rows reachable fails at its last test,
    before the rows it kept fill the glass's table under a later file on the
    same worker (`MemoryError: the glass's canvas table is full`)."""
    if nextitem is not None and nextitem.path == item.path:
        return
    if _ROWS[0] != item.path:
        return                  # none of its tests was set up (each skipped by its mark): it ran no console
    n = _canvas_rows()
    if n is None:
        return
    was = _ROWS[1] if _ROWS[0] == item.path and _ROWS[1] is not None else 0
    assert n - was <= CANVAS_ROWS_A_FILE_LEAVES, (
        "%s leaves %d canvas rows live past the %d it began with (at most %d): "
        "a module global, a fixture or a closed app still holds a console's canvases"
        % (item.path.name, n - was, was, CANVAS_ROWS_A_FILE_LEAVES))


# The `device_canvas` the process's canvases are made from: one module a
# process, as it is one a board. The host's canvas class is built from it once
# (runtime/host/host_canvas.py, `_SYSTEM_CLS`) and its state is reached by its
# name, so another module left under the name, or none, parts the two for every
# later test on the worker.
_CANVAS_MODULE = [None]


def _canvas_module_kept(nodeid):
    """Fail the test that left `sys.modules["device_canvas"]` another module
    than the one the tests before it imported, and put that one back."""
    was, now = _CANVAS_MODULE[0], sys.modules.get("device_canvas")
    if was is None:
        _CANVAS_MODULE[0] = now
        return
    if now is not was:
        sys.modules["device_canvas"] = was
    assert now is was, (
        "%s left sys.modules['device_canvas'] %s: the canvases every later test "
        "draws on are made from the module it replaced. Hold the module a fresh "
        "import replaces and put it back (tests/test_moy_spec_cart.py), or "
        "monkeypatch.setitem a stand-in"
        % (nodeid, "empty" if now is None else "another module"))


def _ssh_left_off(nodeid):
    """Fail the test that left SSH serving (`runtime.ssh_service`, one a
    process as it is one a board), and end it: every later console on the
    worker would hold its status item, and the boot of a test's second
    console takes the first one's down, whose desk then paints whole."""
    S = sys.modules.get("runtime.ssh_service")
    if S is None or not (S._N is not None or S._state["serving"] or S._state["name"]):
        return
    was = dict(S._state)
    S._N = None                     # a host has no server of its own
    S._state["serving"] = False
    S._state["name"] = None
    raise AssertionError(
        "%s left SSH's stand-in server in place (%r): monkeypatch ssh_service._N and "
        "_state, or put them back where the test ends" % (nodeid, was))


@pytest.hookimpl(specname="pytest_runtest_teardown", wrapper=True)
def pytest_runtest_teardown_process_state(item, nextitem):
    """After the test's fixtures are torn down (a monkeypatched stand-in is
    back out by then)."""
    res = yield
    _canvas_module_kept(item.nodeid)
    _ssh_left_off(item.nodeid)
    return res


# Whether the running test is marked `first_run` (`_carts_are_made_here`).
_FIRST_RUN = [False]


@pytest.fixture(autouse=True, scope="session")
def _carts_are_made_here():
    """A test writes its carts as files (`moy_carts.create`, a fixture copied
    into the store), which on a console is a cart that arrived as files and
    is asked for its permissions on its first run (`app_perms.asks_first`).
    Every test's carts, a module fixture's included, stand for carts made on
    the console, never asked; a test of the first-run prompt is marked
    `first_run` (`_first_run_marked`)."""
    try:
        from runtime import app_perms
    except ImportError:
        yield
        return
    real = app_perms.asks_first
    own = app_perms.script_own
    app_perms.asks_first = lambda cart, rec: _FIRST_RUN[0] and real(cart, rec)
    app_perms.script_own = lambda *a: not _FIRST_RUN[0] or own(*a)
    yield
    app_perms.asks_first = real
    app_perms.script_own = own


@pytest.fixture(autouse=True)
def _first_run_marked(request):
    _FIRST_RUN[0] = request.node.get_closest_marker("first_run") is not None
    yield
    _FIRST_RUN[0] = False


# What `_cover_budget_unbounded` raises the cover slice to: every cover builds
# inside the frame that asks for it.
COVER_SLICE_UNBOUNDED = 10 ** 9


@pytest.fixture(autouse=True)
def _cover_budget_unbounded(monkeypatch):
    """A cover build spends a per-frame TIME slice (`cover_cache._COVER_SLICE_MS`),
    so on a loaded machine a cover lands a frame or three later than on an idle
    one, and two renders a test compares (a live edit and a cold boot, a window
    and its fresh render, an idle frame count) differ by how busy the machine
    was. Every test builds each cover in its own frame; a test of the budget
    sets the slice itself."""
    try:
        from runtime import cover_cache
    except ImportError:
        return
    monkeypatch.setattr(cover_cache, "_COVER_SLICE_MS", COVER_SLICE_UNBOUNDED)


@pytest.fixture(autouse=True)
def _webhost_switched_off():
    """The kernel's webhost and its switch are one per process (native/moy_net),
    as they are one per board, and a host's `handle_http` keeps whatever store,
    sign-in and routes a switch still on its port was configured with ("never
    re-point a kernel host that serves"). A test that left the switch joining,
    serving or in its goodbye window handed a later test on the worker another
    host's sign-in and routes (a 401 for an unsealed /gpio batch, a 404 for
    /console.json), or a 503 `closing`. After each test the switch is off, the
    host stopped now with its sign-in off (its sessions, keys and wrong tries
    forgotten) and the browser's end (tests/seal_client.py) signed out, as a
    fresh process has them; a process that never loaded the library has
    neither."""
    yield
    nb = sys.modules.get("runtime.net_binding")
    if nb is None or nb._LIB[0] is None:
        return
    nb.wc_off()
    nb.web_stop()
    nb.web_auth(None)            # the next folder starts its backoff afresh
    nb._LIB[0].moy_sw_reset()
    nb.web_forget()
    nb.wc_poll()                 # a switch in its goodbye sees the host stopped


def _processes_reset():
    B = sys.modules.get("runtime.elf_binding")
    if B is not None and B._LIB[0]:
        B.services_end()            # a compiled service's or game's task, before its queue goes
    P = sys.modules.get("runtime.moy_play")
    if P is not None and P._SET[0] is not None:
        P._SET[0].moy_kernel_arm(0, b"")    # the crash record names no run a test left open
        P.spine_reset()             # the running set's rows (moy_play.h), the shell current
    L = sys.modules.get("runtime.moy_log")
    if L is not None:
        L.current(L.SHELL)
    for name in ("runtime.leases", "runtime.devices"):
        m = sys.modules.get(name)
        if m is not None:
            gate = getattr(m, "LEASES", m)
            gate.grants = None
    D = sys.modules.get("runtime.devices")
    if D is not None:
        D.MIC[0] = D.MEDIA[0] = 0   # the microphone's and the media stream's holders
    F = sys.modules.get("runtime.front")
    if F is not None:
        F.FRONT.bind(None, None)
    N = sys.modules.get("runtime.notifications")
    if N is not None and (N.NOTES.list or N.NOTES.banner is not None):
        N.NOTES.reset()
    E = sys.modules.get("runtime.moy_evq")
    if E is not None and sys.modules["runtime.face_ctypes"].loaded():
        E.notes_reset()             # the kernel's notifications and badges (moy_notes.h)
        E.items_reset()             # ...and the items handed to processes (moy_items.h)
        E.reset()                   # ...and every process's queue and timers (moy_evq.h)
    SI = sys.modules.get("runtime.status_items")
    if SI is not None:
        SI.ITEMS.sync()
        for it in SI.ITEMS.slots:
            if it.pid:
                SI.ITEMS._free(it)
    DM = sys.modules.get("runtime.dev_media")
    if DM is not None:
        DM._HEARD[0] = None
    NI = sys.modules.get("runtime.net_item")
    if NI is not None:
        NI.NET.attach(None)
    SL = sys.modules.get("runtime.shell_layout")
    if SL is not None:
        SL.ITEMS[0] = 0
    A = sys.modules.get("runtime.achievements")
    if A is not None:
        A.end()
    S = sys.modules.get("runtime.scheduler")
    if S is not None:
        sched = S.SCHED
        w = sched.wakes
        w.ended, w.opener = sched._ended, sched._open
        w.service = sched.own
        for pid in [p.pid for p in sched.procs.values() if p.state == S.EXITED]:
            del sched.procs[pid]


@pytest.fixture(autouse=True)
def _processes_fresh():
    """Whose code runs, who grants what and what the processes posted are
    one per process, as they are one per board: the kernel's current process
    (`moy_log.current`), which a run's start makes its own until it ends,
    with the running set's rows (`moy_play.spine_reset`); the lease
    and device gates (`leases.LEASES.grants`, `devices.grants`), which a
    Workstation binds to its running set as it boots; the notifications
    (`notifications.NOTES`), whose banner stays up BANNER_MS of wall time;
    the apps' status items (`status_items.ITEMS`) with the count the bar
    packs for them (`shell_layout.ITEMS`), which a console brings level only
    at its next frame; and the achievements process (`achievements.end`),
    which serves its queue on whichever console frames next. A test that left a game running handed every later
    test on the worker that game's pid, one that built a Workstation handed
    it that console's grants, so the shell's own reads (a /dev file) and a
    bare process's lease were refused as another's; a badge an earlier
    test's achievements process posted into the next test's console stayed
    up as a banner, which keeps a console animating and draws over the bar;
    and an item freed after its console's last frame left the count at 1, so
    the next console's first layout placed the bar's cells around a status
    item it did not have; a badge the shell sent as a test ended was served
    in the next test's console, whose banner took a tap meant for the page. Each test starts, and leaves, the shell current,
    the gates unbound (the front's among them, `front.FRONT`), no holder of the
    microphone or the media stream (`devices.MIC`, `devices.MEDIA`, which the
    recording indicator and the media service read: a test whose process
    still held the microphone when its VM stopped drew the indicator into
    every later golden on the worker), no
    notification, no status item, no event queue and no achievements process, as a fresh VM has them before its
    console boots. The scheduler is one per VM too: a `Scheduler` built over
    the shared wakes takes their hooks (a badge's goal read from ITS rows, so
    a game of the next test's coalesced with no goal), and a crashed
    service's row stays until the task manager's Close (a later test's task
    list held another's crashed service); each test starts with `SCHED`'s
    hooks and no exited row."""
    _processes_reset()
    yield
    _processes_reset()


# -- the UI checks (#272 §2): every frame a test draws on a UI tree page ---------------------
#
# `ui_checks.check` runs after each frame a C engine page draws (`CEngine.paint`), with the
# engine's fit report armed, and a finding fails the test that drew the frame. A finding is a
# bug in the surface: fix it there.
# MOYBYTE_UI_CHECKS=log writes the findings to MOYBYTE_UI_CHECKS_LOG instead (a triage run).

_UI_FOUND = []


def _ui_checks_install():
    import uitree_c
    import ui_checks
    paint = uitree_c.CEngine.paint
    if getattr(paint, "_checked", False):
        return

    def checked(self, dt, cv, th, content, desk):
        x = self._x
        if x is not None and not getattr(x, "fits_armed", False):
            x.fits_on(True)
            x.fits_armed = True
        r = paint(self, dt, cv, th, content, desk)
        if x is not None and self._x is x:
            _UI_FOUND.extend(ui_checks.check(self, content, desk))
        return r

    checked._checked = True
    uitree_c.CEngine.paint = checked


@pytest.fixture(autouse=True)
def _ui_checks(request):
    _ui_checks_install()
    del _UI_FOUND[:]
    yield
    found = sorted(set(_UI_FOUND))
    del _UI_FOUND[:]
    if not found:
        return
    if os.environ.get("MOYBYTE_UI_CHECKS") == "log":
        with open(os.environ["MOYBYTE_UI_CHECKS_LOG"], "a") as f:
            for line in found:
                f.write("%s\t%s\n" % (request.node.nodeid, line))
        return
    pytest.fail("the UI checks found (tests/ui_checks.py):\n  " + "\n  ".join(found[:20])
                + ("\n  ... %d more" % (len(found) - 20) if len(found) > 20 else ""), pytrace=False)


@pytest.fixture(scope="session")
def once(tmp_path_factory):
    """`once(name, fn)`: `fn()`'s answer (JSON), computed by one worker of
    this run and read by the rest. Under xdist a module's tests land on
    several workers, and each would run a module fixture they share for
    itself: a two-minute measurement on the boards' MicroPython, twice. With
    no xdist it is `fn()`."""
    import fcntl
    import json
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return lambda name, fn: fn()
    shared = tmp_path_factory.getbasetemp().parent

    def get(name, fn):
        path = shared / ("once_%s.json" % name)
        with open(shared / ("once_%s.lock" % name), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.exists():
                return json.loads(path.read_text())
            got = fn()
            path.write_text(json.dumps(got))
            return json.loads(path.read_text())
    return get


@pytest.fixture
def services_on_their_own_time(monkeypatch):
    """A service's callback is charged the processor time it took, not the
    wall's: a loaded machine takes the processor away in the middle of a
    callback of a millisecond, and the supervisor struck it for 27. One that
    works past its slice is struck here as on a board. For a journey whose
    log must be clean."""
    import time
    import sched_python
    monkeypatch.setattr(sched_python, "_ticks_us", lambda: time.thread_time_ns() // 1000)
