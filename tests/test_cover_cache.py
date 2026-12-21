"""`CoverCache` direct (#209 landing C, docs/history/console_architecture_2026-08.md).

The cover pipeline is the FRAME-HOT collaborator, so what has to be pinned here
is not "does a cover render" -- `tests/test_cover_pipeline.py` and the goldens
already do that -- but the four things the extraction put at risk and the one
bug it fixes:

  * **the #186 free order.** Payloads live off the gc heap on device, an
    in-flight `_CoverJob` aliases both a cover file and the shared decode
    scratch, and the invariant is that jobs are dropped BEFORE anything is
    freed. It used to be two hand-copies (`carts.apply` and the diet release);
    it is one body now, so it gets a perturbation test rather than a comment --
    including the reversed order EXECUTED, so the leak it causes is on the
    record rather than asserted about.
  * **the icon cache is invalidated.** It was written at one site and cleared
    at none, so a re-seed or a browser sync kept stale desk icons and a deleted
    cart's Image leaked. And the clear has an ORDER of its own: `carts.slim`
    bakes each icon and then deletes the sprite art, so a clear that ran after
    it would leave a slimmed cart with no icon and nothing to rebuild from.
  * **`gen` has one author and three bump sites**, because eight launcher keys
    and the picker's retained bands pin it.
  * **the frame loop's two touches**, whose semantics (a TIME budget reset, a
    take-once drain) are what keep a deferred cover landing on the next frame
    instead of never or forever.

The tracker stands in for `moy_mem` (the cache's and the canvas's): its `buf`
hands back memoryviews, its `free` refuses a foreign or double free as the
ledger does, and it records, at every free, how many jobs were still in flight
-- which is the order assertion itself, not a proxy for one.
"""

from pathlib import Path
from ws_helpers import shelf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

from runtime import cover_cache, cover_png, moy_carts  # noqa: E402
from ws_helpers import build_ws, cover_bytes  # noqa: E402
import pytest
from ws_helpers import boot_on_fixture
from tools.board_config import runtime_file

@pytest.fixture(autouse=True)
def _on_the_night_fixture(monkeypatch):
    """Every workstation here boots on the `night` fixture (ws_helpers): a
    palette theme with no look, drawn in the default's look flat."""
    boot_on_fixture(monkeypatch)


class _TrackedBuf(bytearray):
    """A tracked buffer: a moy_mem.Buf's bytes, `live` and holds."""
    live = True

    def hold(self):
        return self

    def unhold(self):
        pass


class _Tracker:
    """Single-owner off-heap storage, plus a free-time job census."""

    Buf = _TrackedBuf
    COVER = 8

    def __init__(self):
        self.live = {}
        self.freed = 0
        self.jobs_at_free = []
        self.covers = None      # set once the console exists

    def buf(self, n):
        v = _TrackedBuf(n)
        self.live[id(v)] = v
        return v

    def cache(self, n, order):
        return self.buf(n)

    def epoch(self):
        return 0

    def take(self, payload):
        v = self.buf(len(payload))
        v[:] = payload
        return v

    def free(self, buf):
        if self.covers is not None:
            self.jobs_at_free.append(len(self.covers._jobs))
        if id(buf) not in self.live:
            raise AssertionError("freed a foreign or already-freed buffer")
        del self.live[id(buf)]
        self.freed += 1


def _mk_cart(tmp_path, name="Covered", value=5):
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create(name, root, src="def _draw():\n    pass\n")
    moy_carts.save_cover(cart, cover_bytes(value))
    return cart


def _tracked_ws(tmp_path, monkeypatch):
    import importlib
    from runtime.host_canvas import install
    install()
    tr = _Tracker()
    monkeypatch.setattr(cover_cache, "_mem", tr)
    # The canvas a cover's bakes come from: the live module a board stages.
    monkeypatch.setattr(importlib.import_module("device_canvas"), "_mem", tr)
    ws = build_ws(tmp_path)
    tr.covers = ws.covers
    return ws, tr


def _land(ws, cart, div=cover_cache.BASE, frames=300):
    """Step the per-frame budget until this (cart, div) cover lands."""
    for _ in range(frames):
        ws.covers.begin_frame()
        img = ws.covers.cover_for(cart, div)
        if img is not None:
            return img
    raise AssertionError("cover never landed")


class _FakeJob:
    """An in-flight decode holding a payload -- what a mid-scroll rescan sees."""

    def __init__(self, src=None, pix=None):
        self.src = src
        self.pix = pix
        self.done = False

    def drop(self):
        pass                    # it holds no picture of its own


# -- the #186 free order --------------------------------------------------------

def test_a_rescan_frees_a_blob_an_in_flight_job_was_reading(tmp_path, monkeypatch):
    """The invariant, stated as its outcome: the drop paths clear the jobs
    first, so the alias guard has nothing to decline and the blob really goes.

    The guard exists for the LRU, which evicts under a live job and must leak
    rather than free (the file eviction test pins that half). A wholesale drop is the
    other case: the job is going away in the same breath, so the payload must
    not survive it."""
    cart = _mk_cart(tmp_path)
    ws, tr = _tracked_ws(tmp_path, monkeypatch)
    _land(ws, cart)
    blob = ws.covers._src_get(cart["path"])
    assert id(blob) in tr.live
    ws.covers._jobs[("half-built", 1)] = _FakeJob(src=blob)

    ws.covers.invalidate()

    assert id(blob) not in tr.live, (
        "the file outlived the cart -- the frees ran before the jobs were dropped")
    assert ws.covers._jobs == {}


def test_a_folder_rescan_drops_that_carts_cover_first_and_keeps_the_rest(
        tmp_path, monkeypatch):
    """`invalidate(paths)`: the named cart's job goes before its blob is
    freed, and every other cart's decoded cover stays warm -- an install or a
    removal must not make the whole shelf pop in again."""
    one = _mk_cart(tmp_path, "One", value=3)
    two = _mk_cart(tmp_path, "Two", value=4)
    ws, tr = _tracked_ws(tmp_path, monkeypatch)
    _land(ws, one)
    kept = _land(ws, two)
    blob = ws.covers._src_get(one["path"])
    ws.covers._jobs[(one["path"], 7)] = _FakeJob(src=blob)
    ws.covers._none["elsewhere"] = True

    ws.covers.invalidate([one["path"]])

    assert id(blob) not in tr.live, "the job outlived its blob's free"
    assert ws.covers._jobs == {}
    assert ws.covers.ready_for(one) is False
    assert ws.covers.ready_for(two) is kept
    assert ws.covers._none == {"elsewhere": True}


def test_the_reversed_order_leaks_the_blob(tmp_path, monkeypatch):
    """The perturbation, EXECUTED. This is the body `_drop_payloads` must never
    become, run against the same state as the test above: free first, drop the
    jobs after, and `_free_src`'s alias guard declines every free while the
    LRU discards the entries anyway. Nothing raises; the memory is simply gone
    for the session, which is why the order needed a test and not a comment."""
    cart = _mk_cart(tmp_path)
    ws, tr = _tracked_ws(tmp_path, monkeypatch)
    _land(ws, cart)
    covers = ws.covers
    blob = covers._src_get(cart["path"])
    covers._jobs[("half-built", 1)] = _FakeJob(src=blob)

    for entry in list(covers._src.values()):       # <- the mutant: frees FIRST
        covers._free_src(entry)
    covers._src = {}
    covers._src_used = {}
    covers._jobs = {}                              # ...jobs after

    assert id(blob) in tr.live      # leaked, silently -- exactly the #186 defect


def test_no_payload_is_freed_while_a_job_is_still_in_flight(tmp_path, monkeypatch):
    """The order asserted directly rather than through its effect: the tracker
    counts the jobs still registered at every single free. Both drop paths, and
    the scratch buffer as well -- which has NO alias guard, so freeing it under
    a job that is decoding into it is a use-after-free rather than a leak."""
    a = _mk_cart(tmp_path, "CoverA", 5)
    b = _mk_cart(tmp_path, "CoverB", 9)
    ws, tr = _tracked_ws(tmp_path, monkeypatch)
    _land(ws, a)
    _land(ws, b)
    covers = ws.covers
    # The host decodes with no scratch (the native reader is the one that
    # takes it), so hand it one: it is the free with no guard at all.
    if covers._buf is None:
        covers._buf = tr.buf(cover_png.WORK)
    scratch = covers._buf

    covers._jobs[("half-built", 1)] = _FakeJob(src=None, pix=scratch)
    covers.diet_release()
    covers._jobs[("half-built", 2)] = _FakeJob(src=None)
    covers.invalidate()

    assert tr.jobs_at_free, "nothing was freed -- the test proves nothing"
    assert set(tr.jobs_at_free) == {0}, (
        "a payload was freed while %d job(s) could still alias it"
        % max(tr.jobs_at_free))


def test_both_drop_paths_are_the_same_body():
    """One mechanism, one implementation: the two callers differ only in how
    much they keep and whether the decode scratch goes with it. Pinned as
    "who assigns `self._jobs`", because a second body would have to."""
    import ast
    src = runtime_file("cover_cache.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    cls = next(n for n in tree.body
               if isinstance(n, ast.ClassDef) and n.name == "CoverCache")
    writers = set()
    for fn in cls.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        for node in ast.walk(fn):
            targets = getattr(node, "targets", [])
            for tgt in targets:
                if (isinstance(tgt, ast.Attribute) and tgt.attr == "_jobs"
                        and isinstance(tgt.value, ast.Name)
                        and tgt.value.id == "self"):
                    writers.add(fn.name)
    assert writers == {"__init__", "_drop_payloads"}, sorted(writers)
    assert "self._drop_payloads(0)" in src                      # invalidate
    assert "self._drop_payloads(_COVER_DIET_KEEP, scratch=True)" in src


# -- the icon cache: the bug this landing fixes ---------------------------------

def _icon_pixels(img):
    return None if img is None else bytes(img.pix)


def _tile0(nibble):
    """A .moygfx blob whose tile 0 -- the icon's SPEC 3.4 default -- is one
    flat colour. A short blob lands in the TOP rows, so eight lines is a tile."""
    return "\n".join([nibble * 8] * 8)


def test_a_rescan_rebuilds_the_icon_from_the_new_art(tmp_path):
    """The rev-2 item 10 bug: `_icon_cache` was written by `sheet_icon` and
    cleared by nothing, so an edited cart kept the icon it had before the edit
    for the rest of the session -- on the shelf card and the desk column both.

    Driven end to end through the real re-scan path, because the fix is as much
    about ORDER as about clearing: `carts.apply` clears BEFORE `carts.slim`,
    which is what bakes the icon and then deletes the sprite art."""
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    made = moy_carts.create("Iconic", root, src="def _draw():\n    pass\n")
    moy_carts.save_sprites(made, _tile0("5"))
    ws = build_ws(tmp_path)
    cart = next(c for c in ws.carts.all if c["title"] == "Iconic")
    before = _icon_pixels(ws.covers.icon_sheet_for(cart))
    assert before is not None, "seed cart drew no icon -- the test proves nothing"

    stored = next(c for c in moy_carts.scan(root) if c["title"] == "Iconic")
    moy_carts.save_sprites(stored, _tile0("e"))      # repaint the icon's tile
    ws.carts.apply(shelf(root))

    fresh = next(c for c in ws.carts.all if c["title"] == "Iconic")
    after = _icon_pixels(ws.covers.icon_sheet_for(fresh))
    assert after is not None, (
        "the icon was cleared with nothing left to rebuild it from -- the clear "
        "ran AFTER carts.slim deleted the art")
    assert after != before, "the stale icon survived the re-scan"


def test_a_deleted_carts_icon_does_not_outlive_it(tmp_path):
    """The leak half of the same bug: the cache is keyed by path, so a cart
    that goes away used to leave its Image live forever."""
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("Doomed", root, src="def _draw():\n    pass\n")
    ws = build_ws(tmp_path)
    live = next(c for c in ws.carts.all if c["title"] == "Doomed")
    ws.covers.icon_sheet_for(live)
    key = live.get("path") or live.get("title")
    assert key in ws.covers.icons

    moy_carts.delete(cart)
    ws.carts.apply(shelf(root))

    assert key not in ws.covers.icons


def test_the_kernel_holds_no_cover_state(tmp_path):
    """One owner. A `ws._cover_*` attribute coming back is a second author for
    something this object already has."""
    ws = build_ws(tmp_path)
    strays = sorted(n for n in vars(ws)
                    if n.startswith("_cover") or n == "_icon_cache"
                    or n == "cover_diet" or n == "_covers_deferred")
    assert strays == []


# -- gen: one author, three bump sites ------------------------------------------

def test_gen_bumps_on_a_build_a_diet_release_and_a_rescan(tmp_path):
    """The three ways the cache can change under a reader that has already
    keyed a retained band on it (launcher_layer's home + picker, eight sites).
    A bump nobody makes is a torn shelf; a bump on something that changed
    nothing is a full band repaint for free."""
    cart = _mk_cart(tmp_path)
    ws = build_ws(tmp_path)
    covers = ws.covers

    at_boot = covers.gen
    _land(ws, cart)                            # _finish
    after_build = covers.gen
    assert after_build > at_boot

    covers.diet_release()
    after_diet = covers.gen
    assert after_diet > after_build

    ws.carts.apply(shelf(str(tmp_path / "carts")))   # invalidate
    assert covers.gen > after_diet


def test_a_definitive_miss_bumps_gen_too(tmp_path):
    """A cart that turns out to have no cover art changes what the card draws
    (glyph, not a pending cover), so the band it sits in has to repaint."""
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    bare = moy_carts.create("Bare", root, src="def _draw():\n    pass\n")
    ws = build_ws(tmp_path)
    cart = next(c for c in ws.carts.all if c["path"] == bare["path"])
    before = ws.covers.gen
    ws.covers.begin_frame()
    assert ws.covers.cover_for(cart) is None
    assert ws.covers.gen > before


# The home's modules: the layers, the arrangements and the band frame.
HOME_MODULES = ("launcher_layer.py", "home_band.py", "home_grid.py",
                "home_carousel.py", "home_icons.py", "home_search.py",
                "home_details.py", "home_hints.py", "home_zone.py")


def test_gen_has_no_ws_mirror(tmp_path):
    """One author per derived value (architecture doc 9). The consumers read
    `ws.covers.gen`; a mirror on the console would be a second one."""
    ws = build_ws(tmp_path)
    assert not hasattr(ws, "_cover_gen")
    launcher = "".join(runtime_file(n).read_text(encoding="utf-8")
                       for n in HOME_MODULES)
    windowed = "".join(p.read_text(encoding="utf-8")
                       for p in sorted((ROOT / "runtime").rglob("wm_*.py")))
    assert "_cover_gen" not in launcher and "_cover_gen" not in windowed
    # Four reads: the band's key (`_band_key`), the check that a cover
    # landed while the band drew (`_band_landed`), the retained frame's key
    # and the desk home's still parts.
    assert launcher.count("ws.covers.gen") == 4


# -- the grids reach covers through injected bound methods ----------------------

def test_both_grids_are_wired_to_the_collaborators_bound_method(tmp_path):
    """A card's paint costs ONE call, exactly what it cost with the method on
    the kernel -- no forward, no lookup chain (architecture doc 3e)."""
    ws = build_ws(tmp_path)
    for grid in (ws.launcher, ws.home._home_grid("grid", [])):
        assert grid.cover_for.__self__ is ws.covers
        assert grid.cover_for.__func__ is type(ws.covers).cover_for


# -- the frame loop's two touches -----------------------------------------------

def test_begin_frame_resets_a_time_budget_not_a_count(tmp_path, monkeypatch):
    """The budget is milliseconds spent, not builds done (2026-07-27): cheap
    builds all land on the same frame and an expensive one still yields. A
    reset that only cleared the flag would re-admit an unbounded frame."""
    ws = build_ws(tmp_path)
    covers = ws.covers
    covers._built = True
    covers._ms = 999
    covers.begin_frame()
    assert covers._built is False and covers._ms == 0


def test_a_second_build_past_the_budget_defers_and_re_arms_the_gate(tmp_path):
    """Over budget, `cover_for` returns None (the card keeps its glyph) and
    marks the frame deferred, which is what keeps frames coming until the
    remaining covers land."""
    a = _mk_cart(tmp_path, "CoverA", 5)
    b = _mk_cart(tmp_path, "CoverB", 9)
    ws = build_ws(tmp_path)
    covers = ws.covers
    _land(ws, a)                          # warm the files so a build is cheap
    _land(ws, b)
    covers._cache = {}
    covers._used = {}
    covers._bytes = 0

    covers.begin_frame()
    covers._ms = cover_cache._COVER_SLICE_MS + 1    # this frame is spent
    covers._built = True
    assert covers.cover_for(a, cover_cache.HALF) is None
    assert covers.take_deferred() is True


def test_take_deferred_is_take_once(tmp_path):
    """The frame tail reads AND clears in one call, so the flag has a single
    author: a draw sets it, the loop takes it, and a second frame does not
    inherit a re-arm nobody asked for."""
    ws = build_ws(tmp_path)
    covers = ws.covers
    assert covers.take_deferred() is False
    covers._deferred = True
    assert covers.take_deferred() is True
    assert covers.take_deferred() is False


def test_the_idle_prebuild_never_re_arms_the_paint_machinery(tmp_path):
    """The prebuild runs on frames that would otherwise do nothing, so a build
    it defers must not turn the NEXT painted frame into two."""
    _mk_cart(tmp_path)
    ws = build_ws(tmp_path)
    covers = ws.covers
    for _ in range(200):
        covers.begin_frame()
        covers.prefetch_tick()
        assert covers.take_deferred() is False, (
            "an idle prefetch frame re-armed the redraw gate")
        if not covers._seen:
            break


def test_the_frame_loop_touches_covers_exactly_twice(tmp_path):
    """The hot rule, pinned in the source: `frame()` binds the collaborator
    once and calls it at its top and its tail. Anything else that grew a
    per-frame reach into covers would show up here."""
    text = runtime_file("console.py").read_text(encoding="utf-8")
    body = text[text.index("\n    def frame(self, dt):"):]
    body = body[:body.index("\n    def arm_splash(")]
    assert body.count("covers = self.covers") == 1
    assert body.count("covers.begin_frame()") == 1
    assert body.count("covers.take_deferred()") == 1
    assert "self.covers" not in body.replace("covers = self.covers", "")


# -- the diet release (the RAM-tight tier) --------------------------------------

def test_the_diet_release_keeps_the_newest_entries_of_both_lrus(tmp_path):
    """Owner ask 2026-08-03, "I'd rather not have pop-in": the covers on screen
    when PLAY was tapped are the most recently touched, so the exact view the
    kid comes back to is still warm and only cards scrolled in later rebuild."""
    ws = build_ws(tmp_path)
    covers = ws.covers
    keep = cover_cache._COVER_DIET_KEEP
    carts = [_mk_cart(tmp_path, "Cover%d" % i, i + 1) for i in range(keep + 3)]
    ws.carts.apply(shelf(str(tmp_path / "carts")))
    live = {c["path"]: c for c in ws.carts.all}
    order = [live[c["path"]] for c in carts]
    for cart in order:
        _land(ws, cart)
    assert len(covers._cache) == len(order)

    covers.diet_release()

    assert len(covers._cache) == keep
    assert len(covers._src) == keep
    newest = [(c["path"], cover_cache.BASE) for c in order[-keep:]]
    assert sorted(covers._cache) == sorted(newest)
    assert sorted(covers._src) == sorted(c["path"] for c in order[-keep:])


def test_the_diet_release_hands_back_the_decode_scratch_and_re_arms(tmp_path):
    """The scratch is the decode's whole working set and nothing reads it while
    a game owns the glass; `_seen` re-arms so the walk home warms the shelf
    again."""
    cart = _mk_cart(tmp_path)
    ws = build_ws(tmp_path)
    covers = ws.covers
    _land(ws, cart)
    import moy_mem
    if covers._buf is None:
        covers._buf = moy_mem.buf(cover_png.WORK)
    covers._seen = False
    covers.diet_release()
    assert covers._buf is None
    assert covers._seen is True


def test_a_run_releases_the_caches_only_on_the_diet_tier(tmp_path):
    """The flag is the board's, the `if` is the shell's: `_start` reads
    `covers.diet` and the P4/host keep their covers warm (windows leave the
    desk visible, and RAM is not scarce there)."""
    cart = _mk_cart(tmp_path)
    ws = build_ws(tmp_path)
    _land(ws, cart)
    live = next(c for c in ws.carts.all if c["path"] == cart["path"])
    ws.open_workspace(live)
    assert ws.covers.diet is False
    warm = ws.covers.gen
    ws.start()
    assert ws.covers.gen == warm            # nothing dropped

    ws.covers.diet = True
    ws.start()
    assert ws.covers.gen > warm             # ...and now it did


# -- invalidate's own contract ----------------------------------------------

def test_a_rescan_forgets_that_a_cart_had_no_cover(tmp_path):
    """The cover-less set is a probe saved (22ms of flash per miss), but a
    re-scan is exactly when a cart can have GAINED art -- so it goes with the
    rest. (The diet release keeps it, deliberately: that is RAM pressure, not
    staleness.)"""
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    bare = moy_carts.create("Bare", root, src="def _draw():\n    pass\n")
    ws = build_ws(tmp_path)
    cart = next(c for c in ws.carts.all if c["path"] == bare["path"])
    ws.covers.begin_frame()
    assert ws.covers.cover_for(cart) is None
    assert cart["path"] in ws.covers._none

    ws.covers.diet_release()
    assert cart["path"] in ws.covers._none          # RAM pressure keeps it

    stored = next(c for c in moy_carts.scan(root) if c["path"] == bare["path"])
    moy_carts.save_cover(stored, cover_bytes(7))
    ws.carts.apply(shelf(root))
    assert ws.covers._none == {}

    fresh = next(c for c in ws.carts.all if c["path"] == bare["path"])
    assert _land(ws, fresh) is not None


# -- the three decodes, and the one scratch ---------------------------------------

def test_one_base_per_cover_and_two_reductions_beside_it(tmp_path):
    """The base is the 128x128 picture in the system canvas's byte order --
    what the shelf draws at a whole-number scale; HALF is the grid's interim
    64x64, ICON a 16x16 sprite in palette indices. All three from the one
    file, which is read once."""
    cart = _mk_cart(tmp_path, value=9)
    ws = build_ws(tmp_path)
    ws.costs.clear()
    base = _land(ws, cart)
    half = _land(ws, cart, cover_cache.HALF)
    icon = _land(ws, cart, cover_cache.ICON)
    assert ws.costs.get("cover.blob.read") == 1
    order = (cover_png.RGB565_SW if ws.sys_canvas.swapped565
             else cover_png.RGB565)
    data = moy_carts.load_cover(cart["path"])
    assert (base.w, base.h) == (128, 128)
    assert bytes(base.pix) == cover_png.decode(data, 1, order)
    assert (half.w, half.h) == (64, 64)
    assert bytes(half.pix) == cover_png.decode(data, 2, order)
    assert (icon.w, icon.h) == (16, 16)
    assert set(bytes(icon.pix)) == {9}            # a palette cover maps exactly


def test_a_tinted_cover_is_made_from_the_base_and_leaves_with_it(tmp_path, monkeypatch):
    """`tinted` (docs/history/look_2026-10.md step 15): the whole BASE with a colour
    over it, made by the canvas's tint and kept in the decodes' LRU -- asked
    twice it is the same picture, and the diet that drops the decodes frees
    it too. Before the BASE lands there is none."""
    cart = _mk_cart(tmp_path, value=9)
    ws, tr = _tracked_ws(tmp_path, monkeypatch)
    c, alpha = 1, 77
    base = _land(ws, cart)
    got = ws.covers.tinted(cart, c, alpha)
    assert (got.w, got.h) == (128, 128)
    want = bytearray(2 * 128 * 128)
    ws.sys_canvas.tint565(want, base.pix, base.w, 0, 0, 128, 128, c, alpha)
    assert bytes(got.pix) == bytes(want)
    assert ws.covers.tinted(cart, c, alpha) is got
    assert (cart["path"], c, alpha) in ws.covers._cache
    for _ in range(cover_cache._COVER_DIET_KEEP + 2):
        other = _mk_cart(tmp_path, name="Other%d" % _, value=3)
        _land(ws, other)
    ws.covers.diet_release()
    assert (cart["path"], c, alpha) not in ws.covers._cache
    assert got.pix is None                         # freed, not merely dropped


def test_no_tinted_cover_before_its_base_lands(tmp_path):
    cart = _mk_cart(tmp_path, value=9)
    ws = build_ws(tmp_path)
    assert ws.covers.tinted({"path": None}, 1, 77) is None
    got = None
    for _ in range(300):
        ws.covers.begin_frame()
        got = ws.covers.tinted(cart, 1, 77)
        if got is not None:
            break
    assert got is not None and (got.w, got.h) == (128, 128)


def test_a_cart_naming_no_icon_draws_its_cover_as_its_desk_icon(tmp_path):
    """SPEC.md 3.4 says a host may draw the cover where a cart names no icon,
    so the desk does: the ICON reduction, once it lands -- the sheet's own
    icon until then. A cart that names one keeps it."""
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    made = moy_carts.create("Iconless", root, src="def _draw():\n    pass\n")
    moy_carts.save_sprites(made, _tile0("5"))
    moy_carts.save_cover(made, cover_bytes(12))
    ws = build_ws(tmp_path)
    cart = next(c for c in ws.carts.all if c["title"] == "Iconless")
    assert not cart.get("icon")
    for _ in range(50):
        ws.covers.begin_frame()
        img = ws.covers.icon_sheet_for(cart)
        if img is not None and (img.w, img.h) == (16, 16):
            break
    assert (img.w, img.h) == (16, 16) and set(bytes(img.pix)) == {12}

    named = dict(cart, icon=(0, 1, 1))
    assert ws.covers.icon_sheet_for(named) is ws.covers.sheet_icon(named)


def test_one_decode_at_a_time_and_the_next_ask_finishes_it(tmp_path, monkeypatch):
    """There is ONE scratch, so one decode is in flight: whoever asks next
    steps the one already going -- its card may have scrolled away, and
    nothing else would ever finish it -- before starting its own."""
    a = _mk_cart(tmp_path, "CoverA", 5)
    b = _mk_cart(tmp_path, "CoverB", 9)
    ws = build_ws(tmp_path)
    covers = ws.covers
    monkeypatch.setattr(cover_cache, "_COVER_ROWS", 1)
    monkeypatch.setattr(cover_cache, "_COVER_SLICE_MS", 0)
    covers.begin_frame()
    assert covers.cover_for(a) is None
    assert list(covers._jobs) == [(a["path"], cover_cache.BASE)]
    for _ in range(400):
        covers.begin_frame()
        covers.cover_for(b)
        assert len(covers._jobs) <= 1
        if (b["path"], cover_cache.BASE) in covers._cache:
            break
    assert (a["path"], cover_cache.BASE) in covers._cache
    assert (b["path"], cover_cache.BASE) in covers._cache


def test_a_file_that_does_not_decode_is_no_cover_at_any_size(tmp_path):
    """A cover.png in the profile's shape whose data is broken reads, then
    fails at the decode -- and is then known cover-less, so neither size is
    tried again and the card keeps its icon or glyph."""
    cart = _mk_cart(tmp_path)
    data = bytearray(moy_carts.load_cover(cart["path"]))
    idat = bytes(data).index(b"IDAT") + 4
    data[idat + 2] ^= 0xFF                       # the first deflate block
    moy_carts.save_cover(cart, bytes(data))
    ws = build_ws(tmp_path)
    live = next(c for c in ws.carts.all if c["path"] == cart["path"])
    for _ in range(20):
        ws.covers.begin_frame()
        ws.covers.cover_for(live)
    assert live["path"] in ws.covers._none
    assert ws.covers.cover_for(live, cover_cache.HALF) is None


def test_a_blank_icon_tile_is_no_art():
    """Tile 0 is blank by convention, and a cart whose sheet has art but no
    icon there drew a black square as its card's art (Coin Quest)."""
    from runtime.editors_sheet import SpriteSheet
    assert SpriteSheet.icon_from_rows((8, 8, ["0" * 8] * 8)) is None
    img = SpriteSheet.icon_from_rows((8, 8, ["0" * 8] * 7 + ["0000000a"]))
    assert img is not None and img.w == 8


def test_a_card_without_a_cover_wears_its_generated_cover(tmp_path):
    """A coverless card on the handheld home wears a generated cover (design
    review D-13, owner 2026-10-19): its title's colour block across the
    card, the title's initial on it in the block's ink, inside the card."""
    from runtime import ui_draw
    from runtime.host_canvas import indices_of
    from runtime.host_canvas import make_system_canvas as SystemCanvas
    ws = build_ws(tmp_path)
    lw = ws.launcher
    assert lw.handheld()
    th = lw.theme
    it = {"title": "PIN", "type": "game", "path": None}
    w = h = 120
    cv = SystemCanvas(320, 240)
    cv.cls(th["desktop"])
    lw._draw_picture(cv, it, (20, 20, w, h), False)
    px = indices_of(cv, strict=False)            # the card's corners anti-alias
    block, ink_i = ui_draw.initial_block("PIN")
    assert px[(20 + h // 2) * 320 + 20 + 2] == block              # the block
    ink = [(i % 320, i // 320) for i in range(len(px)) if px[i] == ink_i]
    assert ink and all(20 < x < 20 + w and 20 < y < 20 + h for x, y in ink)

def test_held_is_every_payload_the_cache_holds_and_none_after_a_rescan(tmp_path):
    """`held`: the pictures, their files and the decode scratch, each buffer
    once -- what the memory cycle takes off the registry -- and nothing once
    a rescan has dropped them but the scratch it keeps."""
    one = _mk_cart(tmp_path, "One", value=3)
    two = _mk_cart(tmp_path, "Two", value=4)
    ws = build_ws(tmp_path)
    _land(ws, one)
    _land(ws, two)
    c = ws.covers
    scratch = len(c._buf) if c._buf is not None else 0
    assert c.held() == c._bytes + c._src_bytes + scratch > scratch
    c.invalidate()
    assert c.held() == scratch


# -- the payloads' owners -----------------------------------------------------------

def test_cover_payloads_live_off_heap(tmp_path, monkeypatch):
    cart = _mk_cart(tmp_path)
    ws, tr = _tracked_ws(tmp_path, monkeypatch)
    img = _land(ws, cart)
    src = ws.covers._src_get(cart["path"])
    assert src is not None
    assert id(img.pix) in tr.live and id(src) in tr.live    # the picture and the file


def test_rescan_frees_every_payload(tmp_path, monkeypatch):
    a = _mk_cart(tmp_path, "CoverA", 5)
    b = _mk_cart(tmp_path, "CoverB", 9)
    ws, tr = _tracked_ws(tmp_path, monkeypatch)
    _land(ws, a)
    _land(ws, b)
    assert tr.live                                       # payloads are warm
    ws.carts.apply(list(ws.carts.all))                   # the store re-scan
    assert tr.live == {}                                 # ...frees ALL of it


def test_cover_lru_eviction_frees_the_old_card(tmp_path, monkeypatch):
    cart = _mk_cart(tmp_path)
    ws, tr = _tracked_ws(tmp_path, monkeypatch)
    monkeypatch.setattr(cover_cache, "_COVER_CACHE_MAX_ENTRIES", 1)
    img1 = _land(ws, cart)
    freed_before = tr.freed
    _land(ws, cart, 2)                   # the second size evicts the first
    assert tr.freed > freed_before
    assert img1.pix is None              # nulled: a stale draw raises, loudly


def test_file_eviction_frees_unless_a_job_reads_it(tmp_path, monkeypatch):
    a = _mk_cart(tmp_path, "CoverA", 5)
    b = _mk_cart(tmp_path, "CoverB", 9)
    ws, tr = _tracked_ws(tmp_path, monkeypatch)
    _land(ws, a)
    blob_a = ws.covers._src_get(a["path"])
    # Shrink the byte cap so the next put evicts cart A's file.
    monkeypatch.setattr(cover_cache, "_COVER_SRC_MAX_BYTES", 1)
    ws.covers._jobs[("fake", 1)] = _FakeJob(src=blob_a)   # a decode holding the file
    # Store B's file the way a load does: the put evicts A's.
    ws.covers._src_put(b["path"], tr.take(moy_carts.load_cover(b["path"])))
    assert ws.covers._src_get(a["path"]) is None          # evicted from the LRU
    assert id(blob_a) in tr.live         # ...but NOT freed: the job reads it
    # With the job gone, the same eviction path frees.
    ws.covers._jobs = {}
    ws.covers._free_src(blob_a)
    assert id(blob_a) not in tr.live


def test_free_cover_img_is_alias_safe(tmp_path, monkeypatch):
    ws, tr = _tracked_ws(tmp_path, monkeypatch)
    img = cover_cache._CoverImage(4, 3, tr.take(b"\x01" * 12))
    img._rgb_i = img.pix                  # ALIASES the pixels
    ws.covers._free_img(img)              # a double free would raise (tracker)
    assert tr.live == {}
    assert img.pix is None and img._rgb_i is None


def test_a_job_dropped_mid_decode_gives_its_picture_back(tmp_path):
    """A decode decodes in place, into its picture's own buffer: a rescan
    that drops the job before it finishes gives that buffer back."""
    import moy_mem
    cart = _mk_cart(tmp_path)
    ws = build_ws(tmp_path)
    covers = ws.covers
    covers.invalidate()
    held = moy_mem.held(moy_mem.BUFS)
    src = covers._src_load(cart["path"])
    job = cover_cache._CoverJob(src, cover_cache.BASE, False, None, covers._take)
    assert job.out is not None
    covers._jobs[(cart["path"], cover_cache.BASE)] = job
    covers.invalidate()
    assert job.out is None and covers._jobs == {}
    assert moy_mem.held(moy_mem.BUFS) == held


def test_a_refused_cover_is_not_asked_for_again_until_a_layer_is_released(tmp_path):
    """A cover the ledger refuses for want of headroom is not asked for on
    every frame its card is drawn (the Guition S3's idle desk sits near its
    line, and refused the same 32 KB picture 90 times a suite): its size is
    asked again once a layer is released (DeviceCanvas.cache_bytes), and
    the cover then lands."""
    import moy_mem
    import device_canvas
    cart = _mk_cart(tmp_path)
    ws = build_ws(tmp_path)
    covers = ws.covers
    covers.invalidate()
    device_canvas._SHORT[0] = 0
    base = moy_mem.stats()[9]
    moy_mem.chaos(moy_mem.CHAOS_REFUSE)
    try:
        for _ in range(5):
            covers._ms = 0
            covers._built = False
            assert covers.cover_for(cart) is None
        assert moy_mem.stats()[9] == base + 1, "the refused size was asked again"
    finally:
        moy_mem.chaos(moy_mem.CHAOS_OFF)
    covers._ms = 0
    covers._built = False
    assert covers.cover_for(cart) is None, "asked again before any room came back"
    lay = ws.sys_canvas.new_layer(8, 8)
    lay.release()
    got = None
    for _ in range(20):
        covers._ms = 0
        covers._built = False
        got = covers.cover_for(cart)
        if got is not None:
            break
    assert got is not None and got.w == cover_cache.SIDE


def test_the_lru_stamps_keep_their_order_when_numbered_again(tmp_path, monkeypatch):
    """A hit writes a stamp into the LRU's dict; past _TICK_MAX both LRUs
    are numbered again in the order they had, so the oldest stays oldest."""
    monkeypatch.setattr(cover_cache, "_TICK_MAX", 6)
    ws = build_ws(tmp_path)
    covers = ws.covers
    covers._used = {}
    covers._src_used = {}
    covers._tick = 0
    for k in ("a", "b", "c"):
        covers._touch(covers._used, k)
    covers._touch(covers._src_used, "s")
    covers._touch(covers._used, "a")              # a is newest, b oldest
    assert cover_cache._oldest(covers._used) == "b"
    covers._touch(covers._used, "b")              # past the cap: renumbered
    assert covers._tick <= 6
    assert sorted(covers._used, key=covers._used.get) == ["c", "a", "b"]
    assert cover_cache._oldest(covers._used) == "c"
    assert covers._src_used["s"] < covers._tick
