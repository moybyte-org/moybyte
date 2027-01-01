"""Shared workstation-test helpers (2026-08-18).

Some 27 test files each carried their own copy of one or more of these -- a
2-line `_ws`, a 12-line `_open_cart`, the cursor/toast quiesce -- and the
copies had begun to vary in ways nobody chose (three different `_open_cart`
miss behaviours, one of them a silent no-op on whatever the launcher had
selected). The exact duplicates import ONE body now; a file with a genuine
variant (a clock-pinning quiesce, a frame-first driver) keeps its local
wrapper, ideally calling these.
"""

import time
from pathlib import Path

from runtime import host_app, ticks


# The fixture theme packages (tests/fixtures/themes/<name>.moy): the seeds
# the 2026-10 look deleted (docs/history/look_2026-10.md step 27), each standalone
# with no look of its own (so the default's, flat: step 33), for the tests
# that draw a palette theme or a frame style; `mint`, a colours-only package.
FIXTURE_THEMES = Path(__file__).resolve().parent / "fixtures" / "themes"

# The carts of a particular shape a mechanism's test needs and no seed cart
# has (tests/fixtures/shape_carts/<name>.moy), copied onto a console's shelf
# by `install_shape`:
#   sky_run       every asset an Editor tab edits (a sprite sheet, a map wider
#                 than any glass's overview, a scene, a sound bank) and
#                 `"fps": 60`: the Editor's tabs and panes, the map overview's
#                 pan, the sixty-tick pace
#   night_glass   a static wallpaper drawn per glass (`"glass": true`): W/H,
#                 QUIET and the SUBJECT a window keeps clear of
SHAPE_CARTS = Path(__file__).resolve().parent / "fixtures" / "shape_carts"


class _HeldTime:
    """`time` as `runtime/toolkit/ticks.py` reads it, its `ticks_ms` held at
    `now[0]`; every other name is the real module's."""

    def __init__(self, now):
        self._now = now

    def ticks_ms(self):
        return self._now[0]

    def __getattr__(self, name):
        return getattr(time, name)


def hold_ticks(monkeypatch, now, us=False):
    """The console's tick clock held at `now[0]` for this test, in every
    module, loaded now or later: each `_ticks_ms` in the runtime is
    `ticks._ticks_ms` (the host face's reads it on every call), which looks
    `time` up in its own module at each tick. `_ticks_us` stays the real
    clock, unless `us` holds it at the same instant: a cart's pace reads what
    its ticks cost there, so its frames follow how busy the machine is."""
    monkeypatch.setattr(ticks, "time", (_StoppedTime if us else _HeldTime)(now))


class _StoppedTime(_HeldTime):
    """`_HeldTime` with `ticks_us` held too, at the same instant."""

    def ticks_us(self):
        return self._now[0] * 1000


class stopped_clock:
    """`with stopped_clock(ms):` the console's tick clock, milliseconds and
    microseconds alike, stands still at `ms` -- the machine as fast as it
    can be. Every time slice then runs to its end inside one frame (a cover
    decode, the scheduler's background budget), a cart's tick costs nothing,
    and nothing that expires on the clock expires: what a frame draws
    follows from the frames and their `dt` alone, never from how busy the
    machine running the test is."""

    def __init__(self, ms):
        self._time = _StoppedTime([ms])

    def __enter__(self):
        self._was = ticks.time
        ticks.time = self._time
        return self

    def __exit__(self, *exc):
        ticks.time = self._was


def fresh_icon_caches(monkeypatch):
    """runtime/toolkit/iconsets.py's module caches, empty for this test alone: what a
    test loads under an image it substitutes (no icon sets, another board's
    `fonts_data`) leaves with the substitution instead of answering the next
    test in the process -- a pixel set cached as absent drew the bar's Moy
    from the IconSheet in every later test in that xdist worker. The mask
    fonts already loaded stay (a copy of `_FONTS`: a load takes a font slot,
    so it is never repeated), and what the test adds goes with it."""
    from runtime import iconsets
    for name, val in list(vars(iconsets).items()):
        if name.startswith("_") and name.isupper() and type(val) in (dict, list):
            fresh = dict(val) if name == "_FONTS" else type(val)()
            monkeypatch.setattr(iconsets, name, fresh)


def image_without_icon_sets(monkeypatch):
    """The host as an image that carries no icon set's files."""
    from runtime import fontset
    monkeypatch.setattr(fontset, "icon_file", lambda name: None)
    fresh_icon_caches(monkeypatch)


def fixture_theme(name):
    """Fixture package `name`'s theme.json bytes."""
    return (FIXTURE_THEMES / (name + ".moy") / "theme.json").read_bytes()


def install_theme(name):
    """Put fixture package `name` in the loader's install slot (conftest
    drops it after the test), so `theme_colors(name)` and `set_theme(name)`
    reach it."""
    import moy_ui
    from runtime import chrome
    rc = moy_ui.theme_install(fixture_theme(name))[0]
    assert rc == 0, (name, rc)
    chrome.forget_themes()


def fixture_colors(name, variant="dark"):
    """Fixture package `name`'s `theme_colors` in `variant`, the slot left
    empty after."""
    import moy_ui
    from runtime import chrome
    install_theme(name)
    try:
        return dict(chrome.theme_colors(name, variant))
    finally:
        moy_ui.theme_uninstall()
        chrome.forget_themes()


# The default look's two variants, Moy Day and Moy Night: a page the three
# runtimes draw alike is checked under both.
MOY_VARIANTS = ("light", "dark")


def use_theme(ws, name, variant=None, store=False):
    """`ws` on fixture package `name`, in `variant` (None keeps the current
    one): in the install slot, or with `store` copied into its store as a
    theme a kid installed (its fonts from its own folder), which a change
    in Appearance makes `custom` from."""
    if store:
        import shutil
        dst = Path(ws.carts_root) / (name + ".moy")
        if not dst.exists():
            shutil.copytree(FIXTURE_THEMES / (name + ".moy"), dst)
            ws.carts.rescan()
    else:
        install_theme(name)
    ws.look.set_theme(name, persist=False, variant=variant)


def boot_on_fixture(monkeypatch, name="night", variant="dark", store=False):
    """Every workstation the test builds boots on fixture package `name` in
    `variant` (`use_theme`'s `store`): for the suites that pin a palette
    theme's bar, its layout's context X and the 320x240 coordinates under
    the default's look drawn flat. A store that names a theme boots it."""
    real = host_app.build_workstation

    def build(*a, **kw):
        ws = real(*a, **kw)
        if ws.system.get("theme") is None:
            use_theme(ws, name, variant, store)
        return ws
    monkeypatch.setattr(host_app, "build_workstation", build)


def build_ws(tmp_path, **kw):
    """A workstation over a fresh seeded store under tmp_path/carts."""
    return host_app.build_workstation(str(tmp_path / "carts"), **kw)


def build_desktop_ws(tmp_path, **kw):
    """The windowed-desktop tier (the P4 shape) the WM suites drive."""
    kw.setdefault("sys_size", (1024, 600))
    kw.setdefault("font_scale", 1)
    kw.setdefault("windowed", True)
    return host_app.build_workstation(str(tmp_path / "carts"), **kw)


class Gauge:
    """A battery gauge reading `lvl` percent and charging `chg` (None: the
    board cannot tell)."""

    def __init__(self, lvl=80, chg=None):
        self.lvl, self.chg = lvl, chg

    def level(self):
        return self.lvl

    def charging(self):
        return self.chg


def full_cluster(ws):
    """The bar's status cluster as a board with a cell and a link shows it:
    the battery and the Wi-Fi glyph laid out (a gauge, the radio held and
    linked),
    the layout resolved again. The host alone draws neither, and the
    control center's icon in their place (`Appearance._status_bars`)."""
    ws.battery = Gauge()
    if ws.wifi is not None:
        ws.spine.wifi_hold("link")          # a holder keeps the radio, and its link, up
        ws.wifi.connect("Home WiFi", "pw")
    ws.look.apply_layout()
    return ws


def select_on_home(ws, title):
    """Bring the cart titled `title` up on the home -- the tab that holds it
    (Games, Mine or Apps, docs/theme_and_shell_2026-11.md §8.10), then its card --
    and return it; None when no tab holds it. A list a test set on the
    launcher itself is searched first."""
    for i, c in enumerate(ws.launcher.items):
        if c.get("title") == title:
            ws.launcher.sel = i
            return c
    cart = next((c for c in ws.carts.all if c["title"] == title), None)
    if cart is None or not ws.home.select_cart(cart):
        return None
    return ws.launcher.selected()


def install_shape(ws, name):
    """Copy the shape cart `name` (SHAPE_CARTS) onto `ws`'s shelf, as a push
    does, and return its cart."""
    import json
    import shutil
    src = SHAPE_CARTS / (name + ".moy")
    dst = Path(ws.carts_root) / (name + ".moy")
    if not dst.exists():
        shutil.copytree(src, dst)
        ws.carts.rescan()
    title = json.loads((src / "manifest.json").read_text())["title"]
    return next(c for c in ws.carts.all if c["title"] == title)


def ship_shelf(ws, target):
    """`ws`'s shelf as the build for `target` ("device", "web") ships it: a
    seed cart the target's roster leaves out (a test fixture,
    tools/gen_device_carts.roster), which the host seeds for its own tests,
    is taken off the live roster. Returns `ws`."""
    import os
    from tools import gen_device_carts as gen
    seeds = set(gen.cart_order())
    ships = set(gen.roster(target))
    keep = [c for c in ws.carts.all
            if os.path.basename((c.get("path") or "").rstrip("/"))[:-len(".moy")]
            not in seeds - ships]
    if len(keep) != len(ws.carts.all):
        ws.carts.apply(keep)
    return ws


def shelf_cart(ws, title):
    """The cart titled `title` on `ws`'s shelf: a seeded one, else the shape
    cart of that title, installed (`install_shape`)."""
    import json
    cart = next((c for c in ws.carts.all if c.get("title") == title), None)
    if cart is not None:
        return cart
    for d in sorted(SHAPE_CARTS.iterdir()):
        if json.loads((d / "manifest.json").read_text())["title"] == title:
            return install_shape(ws, d.name[:-len(".moy")])
    raise AssertionError("no cart titled %r on the shelf or among the shape carts" % title)


def editor_row(ws):
    """What the handheld Editor's head row shows in the bar's lent zone, left
    to right: a tab's name, an action's sentinel, None for Play
    (`EditorApp.zone_cells`)."""
    bl = ws.bar_layer
    zone = bl.lent_zone("menu", bl.cell("menu", "zone")[0])
    return [t for t, _g, _r in ws.editor_app.zone_cells(zone)]


def open_calc(ws):
    """Calc, a cart, opened as the desk's icon and the home's Apps tab open
    it: full screen on a handheld, the run window on the desk. Its crash
    guard's strikes are cleared first: a workstation built on a test's
    `tmp_path` keeps its settings beside it, in the session's shared folder,
    where each abandoned run (never ended, so never healed) left one, and a
    third would turn Calc off for every later test."""
    cart = next(c for c in ws.carts.all if c["title"] == "Calc")
    ws.app_guard.forgive(ws.spine.app_cart_id(cart))
    ws.open(cart)


def things(ws, tag):
    """The actors of kind `tag` in the running cart's event world."""
    return list(ws.run.player.world.each(tag))


def open_cart(ws, title, plan="solo"):
    """Open a seeded cart by TITLE. Games, the kid's carts and apps live in
    the home's tabs; a WALLPAPER leaves them (spec shell_ux_v1.md) but stays
    a real editable cart in the store, so fall back to opening it by
    reference (as ws.open() does). A missing title is an AssertionError,
    never a silent open of whatever the launcher had selected."""
    if select_on_home(ws, title) is not None:
        ws.open(plan=plan)
        return
    cart = next((c for c in ws.carts.all if c["title"] == title), None)
    assert cart is not None, "seed cart not found: " + title
    ws.open_workspace(cart, plan=plan)
    ws.spine.play(ws.launcher_layer)


def make_drv(ws):
    return host_app.ConsoleDriver(ws)


def frames_until(frame, seen, secs=30):
    """`frame()` until `seen()` answers true, and its answer. A native game
    runs on a thread of its own: how many frames it takes to read one and
    show what it made of it is the machine's, so a test waits for what the
    game shows. A game that never shows it is the red, after `secs`."""
    till = time.monotonic() + secs
    while not seen() and time.monotonic() < till:
        frame()
    return seen()


def settle_badges(ws=None):
    """Serve the achievements process's queued events now (the console's
    next frames would, before they draw, a queue's MOY_EVQ_BATCH a frame),
    and write what its row holds unwritten (the write it makes SAVE_MS
    later): an unlock banner they raise is then up before a test takes it
    down, and the row reads what the events made it. One that waits for a
    game or an Editor to go (`Notices.badge_step`) is dropped."""
    from runtime import scheduler
    s = scheduler.SCHED
    for _ in range(64):
        s.mail()
        if not s.wakes.queued and not s.svc_mail:
            break
    for p in list(s.procs.values()):
        ns = p.ns
        if p.state != scheduler.EXITED and ns and "SAVE_MS" in ns and "_later" in ns:
            s.python._guarded(p.pid, ns["_later"])
    if ws is not None:
        ws.notices.badges.clear()
    return ws


def own_calls(build):
    """What `build()` answers, each console it built in this process serving
    its own game's calls in its frames: the kernel's loop holds one console's
    door (`moy_loop.role`) and `moybyte` one console's hooks."""
    import moy_loop
    from runtime import moybyte, scheduler
    doors, role = [], moy_loop.role
    moy_loop.role = lambda door: (doors.append(door), role(door))[1]
    try:
        out = build()
    finally:
        moy_loop.role = role
    for door in doors:
        if door is None:
            continue
        ws = door._ws

        def frame(dt, door=door, ws=ws, real=ws.frame):
            moy_loop.role(door)
            moybyte.WAKES.digest = ws.procs.match_digest
            real(dt)
            scheduler.SCHED.poll()
        ws.frame = frame
    return out


def quiesce(ws):
    """Hide the cursor + take down the achievement toast so a rendered frame is
    deterministic chrome. (Suites that also pin the OS bar's live clock keep
    their own extended copy.)

    The DEADLINE is what takes an overlay down (#209 landing B) -- the shell's
    own flat field, not the payload on `ws.ach`, which is read only while that
    deadline is up. The badges' queued events run first (`settle_badges`)."""
    settle_badges(ws)
    ws.pointer.visible = False
    ws.toast_until = 0


def no_unlock_banner(ws):
    """Every badge already found and no unlock banner up, the one of a cart
    opened before this included, so none (achievements_ui) covers the pixels
    a test reads, its card at the foot of the glass and its shine moving with
    the clock."""
    from runtime import achievements, chrome_ops
    settle_badges(ws)
    ws.ach.seed({a["id"]: 0 for a in achievements.SHELL})
    if ws.toast_until:
        ws.toast_until = 0
        chrome_ops._moy_play().chrome_toast_arm("", "", "", False, 0)     # the kernel's copy
        ws.mark_dirty()
    return ws


def hb_world(src):
    """What a new game has that a cart of source `src` needs: the event
    world's extension and a rate where it names its kinds (`create`'s
    fields)."""
    return dict(extensions=["moybyte.world"], fps=30) if "world.kind(" in src else {}


def build_ws_with_cart(tmp_path, src, title="Cart", type="app", edit=None,
                       editor=False, **fields):
    """A workstation over a store holding ONE hand-authored cart, opened.

    `editor=True` lands in the Editor (`open_in_editor`) instead of RUNNING the
    cart. A title the launcher does not carry is an AssertionError, like
    `open_cart`: a select loop that falls through in silence opens whatever the
    launcher had selected, which reads as a passing test against a seed cart."""
    from runtime import host_app
    carts_dir = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts_dir)
    host_app.moy_carts.create(title, carts_dir, src=src, type=type,
                              edit=edit or [], **fields)
    ws = host_app.build_workstation(carts_dir)
    assert select_on_home(ws, title) is not None, \
        "created cart not on the launcher: " + title
    if editor:
        ws.open_in_editor()
    else:
        ws.open()
    return ws


def build_ws_with_shelf(tmp_path, n):
    """A workstation whose launcher holds at least `n` carts -- more than one
    viewport, which is the precondition every shelf-scrolling suite needs --
    topped up through the real store, parked at the head."""
    from runtime import host_app, moy_carts

    carts_dir = str(tmp_path / "carts")
    ws = host_app.build_workstation(carts_dir)        # seeds the system carts
    while len(ws.launcher.items) < n:                 # top up with extra games:
        i = len(ws.launcher.items)                    # the Games tab's shelf
        moy_carts.create("Extra %02d" % i, carts_dir,
                         src="def _draw():\n    cls(1)\n", type="game")
        ws.launcher.items = [c for c in shelf(carts_dir) if c.get("type") == "game"]
    ws.launcher.sel = 0
    ws.launcher.scroll = 0
    return ws


def device_frames(ws, n=1, dt=1 / 30):
    """`n` whole frames in the DEVICE lane: the boards' InputState needs
    `handle_input`/`handle_pointer` driven by hand, where the host driver does
    it for you (`game_pointer`, the tuple a cart's `touch()` reads, is only
    refreshed by `handle_pointer`)."""
    for _ in range(n):
        ws.input.begin_frame()
        ws.router.handle_input()
        ws.router.handle_pointer()
        ws.frame(dt)


class StubInput:
    """The cart-facing input with nothing held and nothing pressed -- what
    `make_api` wants from a test with no opinion about buttons."""

    def held(self, n):
        return False

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, n):
        return False


def cover_bytes(value=5, stripes=None):
    """A cart cover (SPEC.md 3.6) in the profile: 128x128 console-palette
    indices, one flat colour `value` -- or, with `stripes`, a second colour on
    every other row, so a reduction or a wrong sample has something to show."""
    from runtime import cover_png
    pix = bytearray([value]) * (cover_png.SIDE * cover_png.SIDE)
    if stripes is not None:
        for y in range(1, cover_png.SIDE, 2):
            pix[y * cover_png.SIDE:(y + 1) * cover_png.SIDE] = (
                bytes([stripes]) * cover_png.SIDE)
    return cover_png.encode_indexed(bytes(pix), cover_png.moy64())


def shelf(root):
    """Every cart under `root` WHOLE, each carrying its store handle ("h") --
    what `moy_carts.scan` reads, through the interface the console holds carts
    by (`moy_catalogue`), so a list a test hands a workstation is one the
    console could have built itself."""
    from runtime import moy_catalogue as cat
    return [c for c in (cat.load(e["h"]) for e in cat.catalogue(str(root)))
            if c]


def select_first_game(ws):
    """Select the first GAME on the launcher and return it. The shelf sorts by
    folder, so `sel = 0` is whatever sorts first -- an app, today."""
    for i, it in enumerate(ws.launcher.items):
        if it.get("path") and it.get("type") == "game":
            ws.launcher.sel = i
            return it
    raise AssertionError("no game cart seeded")


def wallpaper_on_store(carts, wp_id):
    """The store a kid's wallpaper pick leaves (docs/theme_and_shell_2026-11.md D6):
    `custom`, the default seed's look naming `wp_id` (None: NONE), its fonts
    beside it, and the `theme` row on it -- what the next boot shows."""
    import json
    import moy_ui
    from runtime import moy_carts
    from runtime.theme_custom import font_files, manifest
    rc, src = moy_ui.theme_custom("moy", None, None)
    assert rc == 0
    pkg = json.loads(src)
    pkg["wallpapers"] = {"desk": wp_id} if wp_id is not None else {}
    d = Path(carts) / "custom.moy"
    d.mkdir(parents=True, exist_ok=True)
    (d / "theme.json").write_text(json.dumps(pkg))
    (d / "manifest.json").write_bytes(manifest({"from": "moy"}))
    for f in font_files(pkg.get("fonts")):
        data = moy_ui.font_file(f)
        if data is not None:
            (d / f).write_bytes(data)
    settings = moy_carts.load_system(carts) or {}
    settings["theme"] = "custom"
    moy_carts.save_system(settings, carts)
    return d


def settings_back(ws, drv):
    """Tap Settings' way out on the bar: the back chevron where the theme's
    look draws it, else the bar's context X."""
    bl = ws.bar_layer
    if bl.draws_back("settings"):
        x, y, w, h = bl.zone_rect("settings")
        bx, by = bl.cell("settings", "zone")[0][1][:2]
        drv.click(bx + x + h // 2, by + y + h // 2)
        return
    bar, (x, y, w, h) = bl.cell("settings", "close")
    drv.click(bar[1][0] + x + w // 2, bar[1][1] + y + h // 2)


def settings_box(ws, key):
    """The Config page's stop `key` (a door: "cart_info", "files"; a card:
    its field's key and its field, "speed/v") as its last frame drew it."""
    ws.input.begin_frame()
    ws.frame(1 / 30)
    return ws.cards_layer.page._ui.box(key)


def picker_tile(ws, box, n, k):
    """Tile `k` of the `n` of a seg of look="pictures" whose row is `box`,
    as a box: native/moy_ui's moy_ui_pics_tile (side, gap and right pad 48,
    12 and 16 px on the desk, 32, 8 and 10 units on a handheld)."""
    import layout_base
    fs = max(1, getattr(ws.sys_canvas, "font_scale", 1))
    desk = layout_base.metric_class() == layout_base.DESK
    side, gap, pad = (48 * fs, 12 * fs, 16 * fs) if desk else (32 * fs, 8 * fs, 10 * fs)
    x = box[0] + box[2] - pad - n * side - (n - 1) * gap + k * (side + gap)
    return (x, box[1] + (box[3] - side) // 2, side, side)


def tap_box(ws, box):
    """A tap in the middle of `box` on the Config page, its release, and
    the frames after."""
    cx, cy = box[0] + box[2] // 2, box[1] + box[3] // 2
    cl = ws.cards_layer
    ws.pointer.down = True
    cl.handle_pointer(cx, cy, True)
    for _ in range(3):
        ws.pointer.down = False
        cl.handle_pointer(cx, cy, False)
        ws.input.begin_frame()
        ws.frame(1 / 30)


def step_card(ws, d):
    """Step the Settings page's focused card (its first, on a fresh open)
    `d` steps with right (or left), as the keys do."""
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    for _ in range(abs(d)):
        drv.press("right" if d > 0 else "left")
        drv.frame(1 / 30)


def seed_stories(ws, n=14):
    """`n` stories in the console's user files, each its own first slide (a
    caption naming it on a ground of its own colour), dated a second apart
    in their names' order: Storybook lists them newest first, and two stores
    written in the same second would order them as the clock fell."""
    import os
    from runtime import moy_carts, story_doc as D
    for i in range(n):
        doc = D.new_doc("Story %02d" % i)
        s = doc["slides"][0]
        s["objects"].append(D.text_obj("Story %02d" % i, 64, 416, 896, 72, 1 + i % 14))
        if i % 3 == 0:
            doc["slides"].append(D.layout_slide("blank", 1 + (i * 5) % 15))
        moy_carts.save_file("stories", "story%02d/story.json" % i, D.write(doc), ws.carts_root)
    root = os.path.dirname(str(ws.carts_root).rstrip("/"))
    for dirpath, _dirs, files in os.walk(root):
        base = os.path.basename(dirpath)
        if base.startswith("story") and base[5:].isdigit():
            t = 1700000000 + int(base[5:])
            for f in files:
                os.utime(os.path.join(dirpath, f), (t, t))
            os.utime(dirpath, (t, t))


def hint_rects(layer):
    """{verb: rect on the glass} of a home layer's hint strip, its tabs'
    keys left out, as a frame draws it now: where a tap on the strip
    (`hint_tap`) does each verb."""
    ws = layer.ws
    ws.mark_dirty()
    ws.frame(1 / 30)
    out = {}
    for r in layer._hrows:
        if r[0] not in (None, "tabs"):
            rect = layer.hint_rect(r[0])
            if rect is not None:
                out[r[0]] = rect
    return out


def hint_tap(layer, x, y):
    """A tap at (x, y) on a home layer's hint strip: the press, the frame
    its strip takes it in (the verb it lands on runs behind that frame) and
    its release. Whether the strip took it."""
    ws = layer.ws
    ws.pointer.down = True
    took = layer.handle_pointer(x, y, True)
    ws.mark_dirty()
    ws.frame(1 / 30)
    ws.pointer.down = False
    layer.handle_pointer(x, y, False)
    return took


def paint_grid_at(pl):
    """The Sprites tab's grid top-left in SYSTEM coords: its canvas where the
    last frame placed it, inside the layout's margins (None before it drew)."""
    r = pl.rect_of("grid")
    return None if r is None else (r[0] + pl.layout.gm, r[1] + pl.layout.gmv)


def saved_pmem(folder):
    """The cells a cart folder's pmem.bin holds, as a list of 256 ints
    (moy_carts.load_pmem into a Pmem's buffer)."""
    from runtime import moy_carts
    from runtime.widgets import Pmem
    pm = Pmem()
    moy_carts.load_pmem(str(folder), pm.cells)
    return pm.values()


class ThemePage:
    """Settings' Theme and wallpaper as the console hands it keys and taps:
    the page itself (`appearance_ui.AppearancePage`) for all it holds."""

    def __init__(self, ws):
        self.__dict__["_sl"] = ws.settings_layer

    def __getattr__(self, name):
        return getattr(self._sl.appearance, name)

    def __setattr__(self, name, value):
        setattr(self._sl.appearance, name, value)

    def handle_input(self, inp):
        return self._sl.handle_input(inp)

    def handle_pointer(self, x, y, click):
        return self._sl.handle_pointer(x, y, click)

    def page_host(self):
        return self._sl._sub


def open_theme_page(ws):
    """Theme and wallpaper opened from outside Settings, as the desk's menu does."""
    ws.open_appearance()
    return ThemePage(ws)
