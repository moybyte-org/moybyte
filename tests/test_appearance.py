"""`Appearance` direct (#209 landing D, docs/history/console_architecture_2026-08.md).

The LOOK cluster is the one the pixel goldens cover best -- 97 whole-screen
hashes x 5 configs plus 298 sub-surface hashes are, between them, a very
thorough test of "does the shell still draw the night colorway at 1x". What
they cannot see is everything below, and it is most of what this object does:

  * **a switch moves `look_gen`.** Every cache whose pixels read the look
    folds that one integer (docs/theme_and_shell_2026-11.md §5), so a switch that
    forgot to publish would leave the launcher painting the old colorway until
    something else happened to dirty it, which no single-frame hash would
    catch. tests/test_theme_look_gen.py walks every cache it reaches.

  * **the wallpaper is the theme's (D6).** Showing one coordinates the roster
    (rehydrate/re-slim, with the #66 diet's fat-cart exception) and the
    backdrop component (clear/compile); a pick is a change to the theme,
    landing in `custom`, and only a pick earns "Home Decorator".

  * **`custom` (phase 6 step 5).** The first change on a seed or a package
    makes it, a change on it re-derives from its source, a change from another
    theme replaces it, it carries its fonts and picture, and it is written
    once the changes settle or at an exit -- never per press, never idle.

  * **Edit theme… (phase 6 step 6, look step 33).** It opens custom in the
    Editor's theme mode (a seed made into `custom` first), whose Config is
    its theme.json; a save the loader takes is shown at the next frame and a
    hand-edited colour drops `from`; a refused one is badged with the
    loader's note and moves nothing.

  * **`set_font_scale` must land on the ROOT canvas**, not on whatever window
    buffer is installed while Settings draws (2026-07-26: "changing it while
    running messes it up, if I change and reboot it looks great").

  * **`set_icon_sheet` clears a cache it does not own** -- `ws.bar_img_cache`
    stays kernel because it backs the shared draw toolkit, so the one write
    across that line is pinned here.

  * **persistence is per-verb.** Every setter takes `persist=`, and `False` must
    write NOTHING: the boot cascade calls all of them that way, and a setter
    that persisted anyway would re-write the store on every boot (and, for the
    wallpaper, hand out an achievement for booting).
"""

import ast
import inspect
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

from runtime import appearance, moy_carts, ui_draw  # noqa: E402
from runtime.chrome import THEME_NAMES, live_colors, theme_colors  # noqa: E402
from runtime.theme_custom import CUSTOM  # noqa: E402
from ws_helpers import build_desktop_ws, build_ws, use_theme  # noqa: E402

_THEME_BYTES = appearance._THEME_BYTES


def test_the_size_cap_is_style_jsons():
    import json
    with open(Path(__file__).resolve().parent.parent / "native" / "moy_ui" / "style.json") as f:
        assert json.load(f)["theme"]["bytes"] == _THEME_BYTES


def _notes(ws):
    """Record every badge of its own the shell awards, without the store."""
    seen = []
    ws.ach.award = lambda name: seen.append(name)
    return seen


def _stored(ws):
    return moy_carts.load_system(ws.carts_root)


# -- the state moved, with no mirror behind it --------------------------------

def test_the_kernel_keeps_no_look_state(tmp_path):
    """Five attributes moved and none was left as a second copy. A mirror here
    would be worse than in landing C's roster: these are written by SETTERS a
    caller can reach directly, so two copies would diverge on the first pick."""
    ws = build_ws(tmp_path)
    for name in ("theme_name", "theme_variant", "font_scale",
                 "wallpaper_id", "icon_sheet"):
        assert not hasattr(ws, name), name
        assert hasattr(ws.look, name), name
    src = ROOT.joinpath("runtime/shell/console.py").read_text(encoding="utf-8")
    for gone in ("self.theme_name", "self.theme_variant",
                 "self.wallpaper_id", "self.icon_sheet"):
        assert gone not in src, gone


def test_the_tokens_stay_a_flat_kernel_attribute_with_one_author(tmp_path):
    """3e's temperature row: ~70 surface sites read `ws.theme_colors` per draw,
    so it stays a plain attribute on the kernel -- and `look.set_theme` is the
    only thing in the tree that writes it."""
    ws = build_ws(tmp_path)
    assert isinstance(ws.theme_colors, dict)
    assert not isinstance(type(ws).theme_colors if hasattr(type(ws), "theme_colors")
                          else None, property)
    writers = set()
    for path in sorted(ROOT.joinpath("runtime").rglob("*.py")):
        for i, line in enumerate(path.read_text(encoding="utf-8").split("\n")):
            if ".theme_colors =" in line or "self.theme_colors=" in line:
                writers.add(path.name)
    assert writers == {"appearance.py"}, sorted(writers)


# -- theme --------------------------------------------------------------------

def test_set_theme_swaps_the_tokens_pushes_the_grids_and_persists(tmp_path):
    ws = build_ws(tmp_path)
    gen = ws.look.look_gen
    key = ws.bar_layer._cart_bar_key("home")
    ws.look.set_theme("blocks")
    assert ws.look.theme_name == "blocks"
    assert ws.theme_colors == live_colors("blocks", "light").tokens
    assert ws.launcher.theme is ws.theme_colors          # the selection accent
    assert ws.look.look_gen > gen                        # the look moved
    assert ws.bar_layer._cart_bar_key("home") != key     # the cached strip repaints
    assert ws.frame_state.dirty
    assert _stored(ws)["theme"] == "blocks"


def test_a_switch_moves_the_shelf_key_through_look_gen(tmp_path):
    """Both home layers' statics keys (one shared base, `_statics_base`) fold
    `look_gen`, and no key in the shell reads a theme dict's or an icon
    sheet's identity (docs/theme_and_shell_2026-11.md §5: a freed object's id() is
    reused)."""
    ws = build_ws(tmp_path)
    for f in sorted(ROOT.joinpath("runtime").rglob("*.py")):
        src = f.read_text(encoding="utf-8")
        assert "id(ws.theme_colors)" not in src and "id(ws.look." not in src, f.name
    cv = ws.sys_canvas
    ws.projects_grid = ws.home._home_grid("grid", [])
    before = (ws.launcher_layer._statics_key(cv), ws.projects_layer._statics_key(cv))
    ws.look.set_theme("contrast", persist=False)
    assert ws.launcher_layer._statics_key(cv) != before[0]
    assert ws.projects_layer._statics_key(cv) != before[1]


def test_an_unknown_theme_falls_back_and_an_unknown_variant_too(tmp_path):
    ws = build_ws(tmp_path)
    ws.look.set_theme("no-such-theme", persist=False)
    assert ws.look.theme_name == THEME_NAMES[0]
    ws.look.set_theme_variant("chartreuse", persist=False)
    assert ws.look.theme_variant == "light"


def test_set_theme_variant_keeps_the_family_and_persists(tmp_path):
    ws = build_ws(tmp_path)
    ws.look.set_theme("blocks", persist=False)
    ws.look.set_theme_variant("light")
    assert (ws.look.theme_name, ws.look.theme_variant) == ("blocks", "light")
    assert ws.theme_colors == live_colors("blocks", "light").tokens
    assert _stored(ws)["theme"] == "blocks"
    assert _stored(ws)["theme_variant"] == "light"


def test_set_theme_with_no_variant_keeps_the_current_one(tmp_path):
    """The `variant=None` contract every name-only caller relies on."""
    ws = build_ws(tmp_path)
    ws.look.set_theme("blocks", persist=False, variant="light")
    ws.look.set_theme("contrast", persist=False)
    assert ws.look.theme_variant == "light"


def test_cycle_theme_steps_the_catalog_and_wraps(tmp_path):
    ws = build_ws(tmp_path)
    names = [n for n in THEME_NAMES]
    ws.look.set_theme(names[-1], persist=False)
    ws.look.cycle_theme(1)
    assert ws.look.theme_name == names[0]
    ws.look.cycle_theme(-1)
    assert ws.look.theme_name == names[-1]
    assert _stored(ws)["theme"] == names[-1]             # cycle always persists


def test_persist_false_writes_nothing(tmp_path):
    """The boot cascade's contract: loading a setting must not re-write it."""
    ws = build_ws(tmp_path)
    moy_carts.save_system({}, ws.carts_root)
    try:
        ws.look.set_theme("blocks", persist=False)
        ws.look.set_theme_variant("light", persist=False)
        ws.look.set_font_scale(2, persist=False)
        ws.look.select_wallpaper(None, persist=False)
        assert _stored(ws) == {}
    finally:
        ui_draw.use_shape(None)          # process-wide state: never leak it


# -- font scale ---------------------------------------------------------------

def test_set_font_scale_clamps_relays_and_relayouts(tmp_path):
    ws = build_desktop_ws(tmp_path, sys_size=(1280, 800), font_scale=1)
    assert ws.look.font_scales() == (1, 2, 3)
    was = ws.layout
    ws.look.set_font_scale(3)
    assert ws.look.font_scale == 3
    assert ws.sys_canvas.font_scale == 3
    assert ws.layout is not was and ws.layout.fs == 3    # the kernel cascade ran
    assert _stored(ws)["font_scale"] == 3
    ws.look.set_font_scale(9, persist=False)             # past the offered: the largest
    assert ws.look.font_scale == 3
    ws.look.set_font_scale("two", persist=False)         # not an int at all
    assert ws.look.font_scale == 1


def test_cycle_font_scale_wraps_through_the_offered_and_persists(tmp_path):
    ws = build_desktop_ws(tmp_path, sys_size=(1024, 600), font_scale=1)
    assert ws.look.font_scales() == (1, 2)
    ws.look.cycle_font_scale(1)
    assert ws.look.font_scale == 2
    ws.look.cycle_font_scale(1)
    assert ws.look.font_scale == 1
    assert _stored(ws)["font_scale"] == 1


def test_a_shared_canvas_offers_1_alone(tmp_path):
    """A T-Deck-shaped console's text does not scale: it offers 1 alone, and
    a scale asked of it is 1, so the chrome geometry matches the 8px text
    framebuf actually draws."""
    ws = build_ws(tmp_path)                               # 320x240, one canvas
    assert ws.bound_sys_canvas is None
    assert ws.look.font_scales() == (1,)
    ws.look.set_font_scale(3, persist=False)
    assert ws.look.font_scale == 1
    assert ws.look.effective_font_scale() == 1
    assert ws.layout.fs == 1


def test_the_font_scale_lands_on_the_root_canvas_not_a_window_buffer(tmp_path):
    """2026-07-26, owner: "changing it while running messes it up, if I change
    and reboot it looks great". On the windowed tier `ws.bound_sys_canvas` is
    whatever WINDOW BUFFER is installed while that window's content draws or
    handles input -- and changing the font size from an open Settings window is
    exactly that. The scale then landed on a buffer `_relayout` immediately
    threw away, leaving the layout reflowed to the new size with the real
    canvas (and every future window buffer, which clones font_scale from the
    root in new_layer) still rendering at the old one."""
    ws = build_desktop_ws(tmp_path)
    root = ws.wm.root_canvas
    buf = root.new_layer(200, 120)
    assert buf is not root
    ws.bound_sys_canvas = buf                        # a window's content is installed
    try:
        ws.look.set_font_scale(2, persist=False)
    finally:
        ws.bound_sys_canvas = root
    assert root.font_scale == 2, "the scale went to the window buffer"
    assert ws.look.effective_font_scale() == 2


# -- wallpaper: the theme's (D6, docs/theme_and_shell_2026-11.md §3.9) ---------------

def test_wallpaper_options_are_the_wallpaper_carts(tmp_path):
    ws = build_ws(tmp_path)
    opts = ws.look.wallpaper_options()
    assert opts == [ws.look.wp_id_for(c) for c in ws.look.wallpaper_carts()]
    assert not hasattr(ws.look, "FILL_WALLPAPERS")
    assert ws.look.PICTURE in opts               # My Art stands for the picture
    for wp_id in opts:
        assert ws.look.wp_cart_by_id(wp_id) is not None
    assert ws.look.wp_cart_by_id("no-such-wallpaper") is None


def test_a_seed_brings_no_wallpaper_cart(tmp_path):
    """No seed names a wallpaper: the default, Moy, has a backdrop, so the
    desk shows it (no wallpaper cart), and a theme with neither shows its
    fill -- no wallpaper cart is core, so none is a default."""
    ws = build_ws(tmp_path)
    assert ws.look.theme_name in THEME_NAMES
    assert ws.look.wallpaper_id is None and ws.look.backdrop("desk")
    use_theme(ws, "night", store=True)
    assert ws.look.wallpaper_id is None


def test_select_wallpaper_falls_back_on_an_unknown_id(tmp_path):
    ws = build_ws(tmp_path)
    ws.look.select_wallpaper("moybyte.space_desktop", persist=False)
    assert ws.look.wallpaper_id == "moybyte.space_desktop"
    ws.look.select_wallpaper("no-such-wallpaper", persist=False)
    assert ws.look.wallpaper_id is None          # the theme's fill
    ws.look.select_wallpaper(None, persist=False)
    assert ws.look.wallpaper_id is None          # NONE: the theme's fill


def test_select_wallpaper_rehydrates_for_the_compile_then_re_slims(tmp_path):
    """The #66 live-set diet round trip: the backdrop compile bakes src+sheet
    into the wallpaper's own namespace, so the cart is fat for exactly that
    call and slim again afterwards."""
    ws = build_ws(tmp_path)
    cart = next(c for c in ws.look.wallpaper_carts()
                if c.get("path") and ws.look.wp_id_for(c) != ws.look.PICTURE)
    ws.carts.reslim(cart)
    assert cart.get("lazy") is True and "src" not in cart
    seen = []
    real = ws.wallpaper.compile
    ws.wallpaper.compile = lambda c: (seen.append("src" in c), real(c))
    ws.look.select_wallpaper(ws.look.wp_id_for(cart), persist=False)
    assert seen == [True], "the compile ran against a SLIMMED cart"
    assert cart.get("lazy") is True and "src" not in cart


def test_select_wallpaper_leaves_the_open_projects_cart_fat(tmp_path):
    """The exception in the diet: re-slimming the cart the Editor has open would
    empty the workspace under it."""
    ws = build_ws(tmp_path)
    cart = next(c for c in ws.look.wallpaper_carts()
                if c.get("path") and ws.look.wp_id_for(c) != ws.look.PICTURE)
    ws.open_workspace(cart)
    assert ws.run.fat_cart is cart
    ws.look.select_wallpaper(ws.look.wp_id_for(cart), persist=False)
    assert cart.get("lazy") is not True and "src" in cart


def test_none_clears_the_backdrop_and_compiles_nothing(tmp_path):
    ws = build_ws(tmp_path)
    seen = []
    ws.wallpaper.compile = lambda c: seen.append(c)
    ws.look.select_wallpaper(None, persist=False)
    assert seen == []
    assert ws.look.wallpaper_id is None


def test_only_a_pick_earns_home_decorator_and_it_lands_in_the_theme(tmp_path):
    """The boot shows the theme's wallpaper with nothing noted; a pick is a
    change to the theme, noted, and written into `custom` -- never into a
    setting of its own."""
    ws = build_ws(tmp_path)
    seen = _notes(ws)
    ws.look.select_wallpaper(None, persist=False)
    assert seen == []
    assert ws.look.select_wallpaper(None) == 0
    _settle(ws)
    assert seen == ["decorator"]
    assert ws.look.theme_name == CUSTOM and ws.look.wallpaper_id is None
    assert "wallpaper" not in _stored(ws)
    assert _package(ws)["wallpapers"] == {}


def test_cycle_wallpaper_steps_the_carts_and_none(tmp_path):
    ws = build_ws(tmp_path)
    opts = ws.look.wallpaper_options()
    ws.look.select_wallpaper(opts[-1], persist=False)
    ws.look.cycle_wallpaper(1)
    _settle(ws)
    assert ws.look.wallpaper_id is None
    ws.look.cycle_wallpaper(1)
    _settle(ws)
    assert ws.look.wallpaper_id == opts[0]
    assert _package(ws)["wallpapers"] == {"desk": opts[0]}


def test_a_stored_wallpaper_row_reads_as_nothing(tmp_path):
    """The `wallpaper` row is gone with its reader (CLAUDE.md, no store
    migrations): a store that still carries one boots the theme's."""
    ws = build_ws(tmp_path)
    moy_carts.save_system({"wallpaper": "moybyte.sakura"}, ws.carts_root)
    ws2 = build_ws(tmp_path)
    assert ws2.look.wallpaper_id == ws2.look.theme_wallpaper()
    assert ws2.look.wallpaper_id != "moybyte.sakura"
    src = inspect.getsource(appearance) + inspect.getsource(
        type(ws2.spine).load_system)
    assert '"wallpaper")' not in src and "'wallpaper')" not in src


def test_picking_a_theme_brings_its_wallpaper(tmp_path):
    """The wallpaper travels with the theme: a package naming a cart shows it,
    one naming a cart that is not installed falls back to its picture, then to
    its fill; switching back to a seed brings the seed's."""
    ws = build_ws(tmp_path)
    opts = [o for o in ws.look.wallpaper_options() if o != ws.look.PICTURE]
    _store_package(ws, "sunset", {"wallpapers": {"desk": opts[-1]}})
    _store_package(ws, "gone", {"wallpapers": {"desk": "nobody.no_such"}})
    ws.look.set_theme("sunset")
    assert ws.look.wallpaper_id == opts[-1]
    ws.look.set_theme("gone")
    assert ws.look.wallpaper_id is None
    ws.look.set_theme("moy")
    assert ws.look.wallpaper_id is None          # Moy's backdrop


def test_a_picture_is_copied_into_the_package_and_drawn(tmp_path):
    """My Art is Paint's picture: picking it copies the wallpaper copy into
    `custom` as desk.moyimg, the theme names it in `images`, and the desk
    draws it from the package."""
    ws = build_ws(tmp_path)
    blob = _blob(8, 6)
    moy_carts.save_copy(blob, ws.carts_root)
    assert ws.look.select_wallpaper(ws.look.PICTURE) == 0
    _settle(ws)
    pkg = Path(ws.carts_root) / "custom.moy"
    assert (pkg / "desk.moyimg").read_bytes() == blob
    assert _package(ws)["images"] == {"desk": "desk.moyimg"}
    assert "wallpapers" not in _package(ws)
    assert ws.look.wallpaper_id == ws.look.PICTURE
    assert ws.look.picture() == blob
    assert ws.wallpaper.draw_picture(ws.sys_canvas) is True
    # A cart picked after drops the picture from the package.
    ws.look.select_wallpaper(ws.look.wallpaper_options()[0])
    _settle(ws)
    assert not (pkg / "desk.moyimg").exists()
    assert "images" not in _package(ws)


def test_no_picture_yet_refuses_the_pick(tmp_path):
    ws = build_ws(tmp_path)
    assert ws.look.select_wallpaper(ws.look.PICTURE) == ws.look.NO_FILE
    assert ws.look.theme_name == "moy"


# -- custom: a change to the theme (phase 6 step 5) -----------------------------

def _settle(ws, dt=0.0):
    """One frame's apply, then the debounce run out: the change shown and
    written, as a kid's would be once their hands leave the keys."""
    ws.look.tick(dt)
    ws.look.tick(ws.look.AUTOSAVE_S)


def _package(ws, name=CUSTOM):
    import json
    return json.loads((Path(ws.carts_root) / (name + ".moy") / "theme.json").read_bytes())


def _look(ws):
    import json
    return json.loads((Path(ws.carts_root) / "custom.moy" / "manifest.json")
                      .read_bytes())["moybyte"]["look"]


def _store_package(ws, name, keys):
    import json
    d = Path(ws.carts_root) / (name + ".moy")
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps(
        {"format": "moy-1", "title": name.title(), "runtime": "theme",
         "main": "theme.json", "moybyte": {"type": "theme"}}))
    pkg = {"format": 2, "name": name, "colors": {"dark": {"panel": 2}}}
    pkg.update(keys)
    (d / "theme.json").write_text(json.dumps(pkg))
    ws.carts.rescan()
    return d


def _blob(w, h):
    b = moy_carts.encode_image(w, h, bytes(i % 60 for i in range(w * h)))
    return b.encode() if isinstance(b, str) else b


def _accent(i):
    return ui_draw.theme_accents()[i][1]


def _writes(ws, monkeypatch):
    """Count the store's writes: custom's package and system/settings."""
    n = {"package": 0, "system": 0}
    real_pkg = moy_carts.save_package

    def pkg(*a):
        n["package"] += 1
        return real_pkg(*a)
    monkeypatch.setattr(moy_carts, "save_package", pkg)
    for name in ("save_system_file", "save_system_behind"):     # now, or by the saver
        def sys_(*a, real=getattr(moy_carts, name)):
            n["system"] += 1
            return real(*a)
        monkeypatch.setattr(moy_carts, name, sys_)
    return n


def test_the_first_change_on_a_seed_makes_custom_and_switches_to_it(tmp_path):
    ws = build_ws(tmp_path)
    moy = theme_colors("moy")
    assert ws.look.change("accent", _accent(3)) == 0
    assert ws.look.theme_name == "moy"          # shown at the next frame
    ws.look.tick(0.0)
    assert ws.look.theme_name == CUSTOM == ui_draw.theme_installed()
    assert ws.theme_colors["accent"] == _accent(3)
    assert theme_colors("moy") == moy, "the seed moved"
    assert not (Path(ws.carts_root) / "custom.moy").exists(), "written per change"
    ws.look.tick(ws.look.AUTOSAVE_S)
    assert _look(ws) == {"from": "moy", "accent": _accent(3)}
    assert _package(ws)["name"] == CUSTOM and "inherits" not in _package(ws)
    assert CUSTOM in ws.look.theme_names()
    assert _stored(ws)["theme"] == CUSTOM
    ws2 = build_ws(tmp_path)
    assert ws2.look.theme_name == CUSTOM
    assert ws2.theme_colors["accent"] == _accent(3)


def test_theme_mode_and_chrome_size_are_no_change(tmp_path):
    ws = build_desktop_ws(tmp_path)
    ws.look.set_theme("contrast")
    ws.look.set_theme_variant("light")
    scales = ws.chrome_scales
    if len(scales) > 1:
        ws.look.set_chrome_scale(scales[-1])
    _settle(ws)
    assert ws.look.theme_name == "contrast"
    assert not (Path(ws.carts_root) / "custom.moy").exists()
    assert ws.look._cust is None


def test_a_change_that_finds_no_memory_leaves_the_look_and_says_so(tmp_path, monkeypatch):
    """moy_theme_install's NOMEM (7): the theme worn stays, and a change once
    there is memory is worn."""
    ws, said = build_ws(tmp_path), []
    was = dict(ws.look.live.tokens)
    monkeypatch.setattr(ws.notices, "notice", lambda *a: said.append(a))
    with monkeypatch.context() as m:
        m.setattr(ui_draw, "theme_install", lambda src: (7, 0))
        ws.look.change("tint", "plum")
        ws.look.tick(0.1)
        assert dict(ws.look.live.tokens) == was
        ws.look.change("tint", "sand")
        ws.look.tick(0.1)
    assert len(said) == 2 and ws.look.theme_note == (CUSTOM, 7)
    ws.look.change("tint", "plum")
    _settle(ws)
    assert ws.look.theme_name == CUSTOM and dict(ws.look.live.tokens) != was


def test_a_change_on_custom_edits_it_in_place_from_its_source(tmp_path):
    """Each change re-derives from `from`'s rows, never from the last result:
    a tint quantises, and quantising a quantised row drifts."""
    ws = build_ws(tmp_path)
    ws.look.change("tint", "plum")
    _settle(ws)
    once = _package(ws)
    ws.look.change("tint", "sand")
    ws.look.change("tint", "plum")
    _settle(ws)
    assert _package(ws) == once
    assert _look(ws) == {"from": "moy", "tint": "plum"}
    rc, want = ui_draw.theme_custom("moy", None, "plum")
    assert rc == 0 and _package(ws) == __import__("json").loads(want)


def test_a_change_from_another_theme_replaces_custom(tmp_path):
    ws = build_ws(tmp_path)
    use_theme(ws, "night", store=True)
    ws.look.change("accent", _accent(1))
    _settle(ws)
    pkg = Path(ws.carts_root) / "custom.moy"
    assert (pkg / "tiny5.fnt").exists()            # night names its fonts
    ws.look.set_theme("contrast")
    ws.look.change("tint", "grey")
    _settle(ws)
    assert _look(ws) == {"from": "contrast", "tint": "grey"}
    assert ws.theme_colors["accent"] == live_colors("contrast", "light").tokens["accent"]
    # contrast takes its fonts through the default seed, as custom does now:
    # nothing of the custom before it is left in the folder.
    assert "ui" not in _package(ws).get("fonts", {}) and not (pkg / "tiny5.fnt").exists()
    assert ui_draw.theme_fonts(CUSTOM) == ui_draw.theme_fonts("contrast")


def test_custom_carries_the_font_files_its_fonts_name(tmp_path):
    """A theme's fonts come only from its own folder (§4.7): every file
    custom's `fonts` names is copied in with its licence -- a seed's from the
    image, a package's from its folder -- and a file it stops naming goes."""
    ws = build_ws(tmp_path)
    use_theme(ws, "night", store=True)
    names = {f for _r, f in ui_draw.theme_fonts("night")}
    ws.look.change("accent", _accent(2))
    _settle(ws)
    pkg = Path(ws.carts_root) / "custom.moy"
    assert names == {"tiny5.fnt", "petme128"} and _package(ws)["fonts"]
    names.discard("petme128")                    # the built-in, no file
    for f in names:
        assert (pkg / f).read_bytes() == ui_draw.font_file(f)
        lic = f[:-4] + ".txt"
        assert (pkg / lic).read_bytes() == ui_draw.font_file(lic)
    d = _store_package(ws, "pixel", {"fonts": {"ui": "pixel.fnt"}})
    (d / "pixel.fnt").write_bytes(ui_draw.font_file("tiny5.fnt"))
    ws.look.set_theme("pixel")
    ws.look.change("tint", "sand")
    _settle(ws)
    assert (pkg / "pixel.fnt").exists() and not (pkg / "tiny5.fnt").exists()
    ws.look.change("font", {"ui": "tiny5.fnt", "title": "tiny5.fnt"})
    _settle(ws)
    assert not (pkg / "pixel.fnt").exists()
    assert (pkg / "tiny5.fnt").exists() and (pkg / "tiny5.txt").exists()
    assert _package(ws)["fonts"] == {"ui": "tiny5.fnt", "title": "tiny5.fnt"}
    assert ws.look.change("font", {"ui": "nowhere.fnt"}) == ws.look.NO_FILE


def test_a_change_from_a_store_package_copies_its_files(tmp_path):
    from runtime.theme_custom import PICTURE_FILE
    ws = build_ws(tmp_path)
    d = _store_package(ws, "sunset", {"fonts": {"ui": "tiny5.fnt"},
                                      "images": {"desk": PICTURE_FILE}})
    blob = _blob(4, 4)
    (d / "tiny5.fnt").write_bytes(ui_draw.font_file("tiny5.fnt"))
    (d / PICTURE_FILE).write_bytes(blob)
    ws.look.set_theme("sunset")
    assert ws.look.wallpaper_id == ws.look.PICTURE
    ws.look.change("accent", _accent(5))
    _settle(ws)
    pkg = Path(ws.carts_root) / "custom.moy"
    assert (pkg / "tiny5.fnt").exists() and (pkg / PICTURE_FILE).read_bytes() == blob
    assert _look(ws) == {"from": "sunset", "accent": _accent(5)}
    assert (d / "theme.json").exists(), "the source is never written"
    assert ws.look.wallpaper_id == ws.look.PICTURE


def test_ten_changes_land_where_one_would(tmp_path, monkeypatch):
    """A held key: a change per press, one install per frame, no store write
    while it is held, and exactly one once it settles."""
    ws = build_ws(tmp_path)
    n = _writes(ws, monkeypatch)
    installs = []
    real = ui_draw.theme_install
    monkeypatch.setattr(ui_draw, "theme_install", lambda b: installs.append(1) or real(b))
    for i in range(10):
        ws.look.change("accent", _accent(i))
        ws.look.change("accent", _accent(i + 1))
        ws.look.tick(1.0 / 30)
    assert len(installs) == 10, "one install a frame"
    assert n == {"package": 0, "system": 0}, "a write while held"
    for _ in range(int(ws.look.AUTOSAVE_S * 30) + 2):
        ws.look.tick(1.0 / 30)
    assert n["package"] == 1 and n["system"] == 1
    assert _look(ws)["accent"] == _accent(10)


def test_a_change_to_custom_forgets_custom_alone(tmp_path):
    """A change re-reads `custom`'s tokens, look and modes, and keeps every
    other theme's shared dicts: a package inherits nothing, so its bytes move
    no other theme. The kept dicts are what a fresh read answers."""
    from runtime import chrome
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(1))
    ws.look.tick(0.0)
    seeds = {(n, v): (theme_colors(n, v), chrome.theme_look(n, v), live_colors(n, v),
                      chrome.theme_modes(n))
             for n in THEME_NAMES for v in ("dark", "light")}
    mine = theme_colors(CUSTOM, ws.look.theme_variant)
    ws.look.change("accent", _accent(2))
    ws.look.tick(0.0)
    assert theme_colors(CUSTOM, ws.look.theme_variant) is not mine
    assert ws.look.custom_look()["accent"] == _accent(2)
    for (n, v), got in seeds.items():
        now = (theme_colors(n, v), chrome.theme_look(n, v), live_colors(n, v),
               chrome.theme_modes(n))
        assert all(a is b for a, b in zip(got, now)), (n, v)
    chrome.forget_themes()
    for (n, v), got in seeds.items():
        assert theme_colors(n, v) == got[0] and chrome.theme_look(n, v) == got[1]
        assert chrome.theme_modes(n) == got[3]


def test_the_list_of_themes_does_not_resolve_the_custom_just_installed(tmp_path, monkeypatch):
    """A change installs custom's bytes, which is the loader's answer that
    they resolve: the themes' list (Appearance's cards) does not resolve
    them again, and a full ask for the package still reads them."""
    from runtime import chrome
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(1))
    ws.look.tick(0.0)
    ws.look.change("accent", _accent(2))
    ws.look.tick(0.0)
    asked = []
    real = ui_draw._C.theme_resolve
    monkeypatch.setattr(ui_draw._C, "theme_resolve", lambda b: asked.append(1) or real(b))
    assert CUSTOM in chrome.theme_names() and asked == []
    assert chrome.package(CUSTOM)[0] == 0 and asked == [1]


def test_idle_frames_write_nothing(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(4))
    _settle(ws)
    for _ in range(100):
        ws.frame(1.0 / 30)                     # the wallpaper guard heals
    n = _writes(ws, monkeypatch)
    for _ in range(200):
        ws.frame(1.0 / 30)
    assert n == {"package": 0, "system": 0}


def test_an_exit_writes_a_change_still_settling(tmp_path):
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(6))
    ws.look.tick(0.0)
    assert not (Path(ws.carts_root) / "custom.moy").exists()
    ws.home.go_home()
    assert _look(ws)["accent"] == _accent(6)


def test_a_theme_switch_writes_custom_before_it_leaves(tmp_path):
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(7))
    ws.look.tick(0.0)
    ws.look.set_theme("blocks")
    assert _look(ws)["accent"] == _accent(7)
    ws.look.set_theme(CUSTOM)
    assert ws.theme_colors["accent"] == _accent(7)
    assert ws.look.custom_look() == {"from": "moy", "accent": _accent(7)}


# -- Edit theme… (phase 6 step 6, look step 33) --------------------------------

class _Config:
    """The theme mode's Config tab as these tests drive it: its buffer, its
    saves (`ThemeDoc.save_config`) and its badge."""

    def __init__(self, doc):
        self.doc = doc

    def text(self):
        return self.doc.ed.text()

    def set_text(self, t):
        self.doc.ed.set_text(t)
        self.doc.ed.dirty = True

    def save(self, soft=False):
        return self.doc.save_config(soft)

    def badge(self):
        return self.doc.badge


def _edit(ws):
    """Edit theme…, and the frame the Editor opens on: its Config tab over
    custom's theme.json."""
    assert ws.look.edit_file()
    ws.input.begin_frame()
    ws.frame(1 / 30)
    assert ws.wm.top_is("menu") and ws.menu_view == "theme_config"
    return _Config(ws.editor_app.theme)


def _hand_edit(ed, **dark):
    import json
    d = json.loads(ed.text())
    d["colors"]["dark"].update(dark)
    ed.set_text(json.dumps(d, indent=2))
    return d


def _custom_files(ws):
    d = Path(ws.carts_root) / "custom.moy"
    return {p.name: p.read_bytes() for p in d.iterdir() if p.is_file()}


def test_edit_file_on_a_seed_makes_custom_and_opens_its_file(tmp_path):
    """A seed is firmware: Edit theme… copies it to `custom`, switches to it
    and opens custom's theme.json -- in the Editor's theme mode, not as a
    project; Done comes back."""
    import json
    ws = build_ws(tmp_path)
    ws.look.set_theme("contrast")
    contrast = theme_colors("contrast")
    ed = _edit(ws)
    assert ws.look.theme_name == CUSTOM == ui_draw.theme_installed()
    assert theme_colors("contrast") == contrast, "the seed moved"
    assert _look(ws) == {"from": "contrast"}
    assert _stored(ws)["theme"] == CUSTOM
    assert ed.doc.note == "Contrast is built in: this is your copy, custom"
    assert json.loads(ed.text()) == _package(ws)
    assert ws.cart is None, "the package opened as a project"
    ws.editor_app.close_theme()
    assert ws.wm.top_kind() != "menu" and ws.editor_app.theme is None


def test_edit_file_on_custom_writes_its_change_first(tmp_path):
    import json
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(5))
    ws.look.tick(0.0)
    ed = _edit(ws)
    assert _look(ws) == {"from": "moy", "accent": _accent(5)}
    assert json.loads(ed.text())["colors"]["dark"]["accent"] == _accent(5)


def test_a_saved_role_moves_the_look_and_drops_from(tmp_path):
    """A colour saved by hand is custom from then on: shown at the next
    frame, `from` (and the accent and tint with it) dropped, and a later
    TINT derived from the file as saved, not from the old source."""
    ws = build_ws(tmp_path)
    use_theme(ws, "night", "dark", store=True)
    ws.look.change("accent", _accent(2))
    ws.look.tick(0.0)
    ed = _edit(ws)
    panel = (ws.theme_colors["panel"] + 5) % 64
    _hand_edit(ed, panel=panel)
    gen = ws.look.look_gen
    # saved, whatever its note says of a palette under the default's marks
    assert ed.save(soft=True)[0] is True
    ws.frame(1 / 30)
    assert ws.look.look_gen > gen
    assert ws.theme_colors["panel"] == panel
    assert _look(ws) == {}
    saved = (Path(ws.carts_root) / "custom.moy" / "theme.json").read_bytes()
    assert saved == ed.text().encode()
    assert ws.look.custom_look() == {}

    ws.editor_app.close_theme()
    assert ws.look.change("tint", "plum") == 0
    _settle(ws)
    rc, want = ui_draw.theme_custom(saved, None, "plum")
    assert rc == 0 and _package(ws) == __import__("json").loads(want)
    assert _look(ws) == {"tint": "plum"}


def test_a_save_of_a_key_over_the_source_keeps_it(tmp_path):
    """`frame`, `fonts`, `wallpapers` and `images` are set over the source,
    so a hand edit of one alone keeps `from`, and a later ACCENT keeps it."""
    import json
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(9))
    ws.look.tick(0.0)
    ed = _edit(ws)
    d = json.loads(ed.text())
    d["frame"] = {"style": "platinum"}
    ed.set_text(json.dumps(d, indent=2))
    assert ed.save(soft=True)[0]
    ws.frame(1 / 30)
    assert _look(ws) == {"from": "moy", "accent": _accent(9)}
    ws.editor_app.close_theme()
    assert ws.look.change("accent", _accent(1)) == 0
    _settle(ws)
    assert _package(ws)["frame"] == {"style": "platinum"}
    assert _look(ws) == {"from": "moy", "accent": _accent(1)}


def test_a_save_of_a_metric_drops_the_source(tmp_path):
    import json
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(9))
    ws.look.tick(0.0)
    ed = _edit(ws)
    d = json.loads(ed.text())
    d.setdefault("metrics", {})["radius"] = 3
    ed.set_text(json.dumps(d, indent=2))
    assert ed.save(soft=True)[0]
    ws.frame(1 / 30)
    assert _look(ws) == {}


def test_a_file_over_the_cap_as_typed_is_written_minified(tmp_path):
    import json
    ws = build_ws(tmp_path)
    use_theme(ws, "mint", store=True)
    ed = _edit(ws)
    d = json.loads(ed.text())
    ed.set_text(json.dumps(d, indent=24))
    assert _THEME_BYTES < len(ed.text()) <= ws.look.max_chars   # Config's cap
    assert ed.save(soft=True) == (True, "")
    saved = (Path(ws.carts_root) / "custom.moy" / "theme.json").read_bytes()
    assert len(saved) <= _THEME_BYTES and json.loads(saved) == d


@pytest.mark.parametrize("name", THEME_NAMES)
def test_every_built_in_theme_opens_whole_saves_and_loads_again(tmp_path, name):
    """However long its theme.json is laid out, no end of it is cut."""
    import json
    from runtime import text_modes as modes
    ws = build_ws(tmp_path)
    ws.look.set_theme(name)
    ed = _edit(ws)
    whole = _package(ws)
    assert json.loads(ed.text()) == whole and len(ed.text()) <= ws.look.max_chars
    mode = "dark" if "dark" in whole["colors"] else "light"
    whole["colors"][mode]["accent"] = "#2468ac"
    ed.set_text(modes.pretty(modes.JSON, json.dumps(whole), ws.look.max_chars))
    ed.doc.ed.dirty = True
    ws.editor_app.close_theme()                  # an exit's hard save
    ws.frame(1 / 30)
    assert _package(ws) == whole
    again = build_ws(tmp_path)
    assert again.look.theme_name == CUSTOM and ui_draw.theme_installed() == CUSTOM


def test_a_layout_past_the_cap_is_tighter_and_never_cut():
    import json
    from runtime import text_modes as modes
    doc = {"a": [[1, 2, 3]] * 40, "b": {"c": "d"}}
    text = json.dumps(doc)
    wide = modes.pretty(modes.JSON, text)
    assert wide == json.dumps(doc, indent=2) == modes.pretty(modes.JSON, text, len(wide))
    tight = modes.pretty(modes.JSON, text, len(wide) - 1)
    assert json.loads(tight) == doc and "[1, 2, 3],\n" in tight
    assert modes.pretty(modes.JSON, text, 50) == text


def _big(d):
    d["notes"] = "x" * (_THEME_BYTES + 200)
    return d


def _inherits(d):
    d["inherits"] = "moy"
    return d


def _renamed(d):
    d["name"] = "mine"
    return d


@pytest.mark.parametrize("edit,note", [
    (None, None),
    (_big, "theme.why_big"),
    (_inherits, "theme.why_chain"),
    (_renamed, "theme.why_name"),
], ids=["bad-json", "over-the-cap", "inherits", "bad-name"])
def test_a_refused_save_shows_the_note_and_changes_nothing(tmp_path, edit, note):
    """The soft save refuses and badges; the hard exit keeps the text as
    typed beside the last good theme.json, which stays: it is what the next
    start shows, the next Edit theme… opens the text, and a good save of it
    is the theme again."""
    import json
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(4))
    ws.look.tick(0.0)
    ed = _edit(ws)
    before = _custom_files(ws)
    colors, gen = dict(ws.theme_colors), ws.look.look_gen
    held = ws.look._cust.theme
    text = "{" + ed.text() if edit is None else json.dumps(edit(json.loads(ed.text())))
    ed.set_text(text)
    ok, badge = ed.save(soft=True)
    assert not ok and badge.startswith("INVALID ")
    if note is not None:
        assert badge == "INVALID " + ui_draw.s(note)
    assert ed.badge() == badge
    ws.frame(1 / 30)
    assert _custom_files(ws) == before
    assert ed.save() == (True, badge)            # the hard exit keeps it
    assert ws.notice_up[0] == "Theme unfinished"
    ws.frame(1 / 30)
    after = _custom_files(ws)
    base = appearance.text_sum(before["theme.json"]).encode()
    assert after.pop("theme.draft") == base + b"\n" + text.encode() and after == before
    assert ws.theme_colors == colors and ws.look.look_gen == gen
    assert ws.look._cust.theme == held and ui_draw.theme_installed() == CUSTOM
    ws.editor_app.close_theme()

    again = build_ws(tmp_path)
    assert again.look.theme_name == CUSTOM and again.theme_colors == colors
    ed = _edit(again)
    typed = ed.text()
    assert typed.strip() and "Unfinished" in ed.doc.status()
    assert typed == text if edit is None else json.loads(typed) == json.loads(text)
    ed.set_text(held.decode())
    assert ed.save(soft=True)[0]
    assert "theme.draft" not in _custom_files(again)


def test_an_empty_text_or_a_new_copy_leaves_no_draft(tmp_path):
    ws = build_ws(tmp_path)
    ed = _edit(ws)
    good = _custom_files(ws)["theme.json"]
    for text, there in (("{", True), (" \n", False), ("{", True)):
        ed.set_text(text)
        assert ed.save()[0]
        files = _custom_files(ws)
        assert ("theme.draft" in files) == there and files["theme.json"] == good
    ws.editor_app.close_theme()
    use_theme(ws, "mint", store=True)
    _edit(ws)                                    # a copy of another theme
    assert "theme.draft" not in _custom_files(ws)


def _left_then_changed(tmp_path):
    """A text left in Edit theme…, then another accent picked in Appearance,
    and Edit theme… again: (ws, its Config, the package's files)."""
    ws = build_ws(tmp_path)
    ed = _edit(ws)
    good = ed.text()
    ed.set_text("{" + good)
    assert ed.save()[0]
    ws.editor_app.close_theme()
    ws.look.change("accent", _accent(3))
    _settle(ws)
    files = _custom_files(ws)
    assert "theme.draft" in files
    ed = _edit(ws)
    assert ed.text() == "{" + good and "has changed" in ed.doc.status()
    assert ws.confirm.open and ws.confirm.verb == "choose"
    return ws, ed, files, good


def test_a_text_left_behind_by_its_theme_writes_nothing_over_it_unasked(tmp_path):
    import json
    ws, ed, files, good = _left_then_changed(tmp_path)
    ws.confirm.cancel()                          # not answered
    ws.frame(1 / 30)
    ed.set_text(good)                            # and now it is a theme
    assert ed.save(soft=True) == (False, "Not saved")
    ws.editor_app.close_theme()
    assert "has changed" in ws.notice_up[0]
    after = _custom_files(ws)
    assert after["theme.json"] == files["theme.json"]
    assert after["theme.draft"].partition(b"\n")[2].decode() == good
    assert after["theme.draft"].partition(b"\n")[0] == files["theme.draft"].partition(b"\n")[0]

    ed = _edit(ws)                               # asked again: the text goes on
    ws.confirm.picked(0)
    ws.frame(1 / 30)
    assert "replaces" in ed.doc.status()
    ws.editor_app.close_theme()
    ws.frame(1 / 30)
    after = _custom_files(ws)
    assert "theme.draft" not in after and json.loads(after["theme.json"]) == json.loads(good)


def test_a_text_left_behind_by_its_theme_may_go(tmp_path):
    import json
    ws, ed, files, _good = _left_then_changed(tmp_path)
    ws.confirm.picked(1)
    ws.frame(1 / 30)
    assert json.loads(ed.text()) == json.loads(files["theme.json"]) and ed.doc.clean()
    files.pop("theme.draft")
    assert _custom_files(ws) == files


def test_a_draft_open_while_its_theme_changes_asks_before_it_is_written(tmp_path):
    ws = build_ws(tmp_path)
    ed = _edit(ws)
    good = ed.text()
    ed.set_text("{")
    assert ed.save()[0]
    ws.look.change("accent", _accent(3))
    _settle(ws)
    now = _custom_files(ws)["theme.json"]
    ed.set_text(good)
    assert ed.save()[1] == "Not saved" and _custom_files(ws)["theme.json"] == now
    ws.frame(1 / 30)
    assert ws.confirm.open and ws.confirm.verb == "choose"


@pytest.mark.parametrize("moved", [False, True])
def test_a_text_left_unfinished_follows_its_theme_to_a_name_and_back(tmp_path, moved):
    """NAME… takes the draft into the named theme's folder; the next Edit
    theme… on that one opens it in the copy, and it is there once."""
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(3))
    _settle(ws)
    ed = _edit(ws)
    text = "{" + ed.text()
    ed.set_text(text)
    assert ed.save()[0]
    ws.editor_app.close_theme()
    assert ws.look.name_custom("mine") is None
    mine = Path(ws.carts_root) / "mine.moy"
    assert (mine / "theme.draft").is_file()
    if moved:                                    # another theme.json, as an update brings one
        (mine / "theme.json").write_bytes((mine / "theme.json").read_bytes() + b"\n")
    ed = _edit(ws)
    assert ws.look.theme_name == CUSTOM and ed.text() == text
    assert "theme.draft" in _custom_files(ws) and not (mine / "theme.draft").exists()
    assert ed.doc.stale == ws.confirm.open == moved
    assert ("has changed" if moved else "Unfinished") in ed.doc.status()


def test_a_draft_is_its_persons_alone_and_in_their_backup(tmp_path):
    """No page is sent one and no package has one, but a backup does, and so
    does a browser's own store, which a reload reads again: the text left was
    said to be kept."""
    import zipfile
    from runtime import backup_job, moy_sync
    from runtime.carts import moy_pack
    ws = build_ws(tmp_path)
    ed = _edit(ws)
    ed.set_text("{ not finished")
    assert ed.save()[0]
    ws.editor_app.close_theme()
    job = backup_job.Backup(ws.carts_root, "all.zip")
    for steps in (job.scan(), job.write()):
        for _ in steps:
            pass
    with zipfile.ZipFile(job.path) as z:
        assert [z.read(n) for n in z.namelist() if n.endswith("/theme.draft")] \
            == [_custom_files(ws)["theme.draft"]] != []
    assert moy_pack.pack_skip("theme.draft") and not moy_pack.pack_skip("theme.json")
    assert not moy_sync.skip_keep_journal("theme.draft")


def test_no_built_in_theme_is_near_its_limits():
    """What stands in the image grows with the looks: a theme's file."""
    for name in THEME_NAMES:
        src = Path(ROOT, "native", "moy_ui", "themes", name + ".json").read_bytes()
        full = 100 * len(src) // _THEME_BYTES
        assert full <= 87, "%s fills %d%% of a theme.json" % (name, full)


def test_an_unreadable_pair_is_saved_and_noted(tmp_path):
    """A pair under the contrast floor never refuses (§7): the save lands
    and the badge says so."""
    ws = build_ws(tmp_path)
    use_theme(ws, "night", "dark", store=True)
    ed = _edit(ws)
    ink = ws.theme_colors["panel"]
    _hand_edit(ed, ink=ink)
    assert ed.save(soft=True) == (True, appearance.UNREADABLE)
    ws.frame(1 / 30)
    assert ws.theme_colors["ink"] == ink


def test_idle_frames_after_a_hand_edit_write_nothing(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    ed = _edit(ws)
    _hand_edit(ed, panel=(ws.theme_colors["panel"] + 3) % 64)
    assert ed.save(soft=True)[0]
    for _ in range(100):
        ws.frame(1 / 30)                     # the wallpaper guard heals
    n = _writes(ws, monkeypatch)
    for _ in range(200):
        ws.frame(1 / 30)
    assert n == {"package": 0, "system": 0}


# -- the icon sheet -----------------------------------------------------------

# -- NAME… (phase 6 step 8) -----------------------------------------------------

def _named(ws, name, accent=6):
    """`custom` made from night with one accent, then NAME… `name`."""
    assert ws.look.change("accent", _accent(accent)) == 0
    ws.look.tick(0.0)
    assert ws.look.name_custom(name) is None
    return Path(ws.carts_root) / (name + ".moy")


def test_name_renames_custom_into_a_theme_of_its_own(tmp_path):
    import json
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(6))
    ws.look.tick(0.0)
    colors = dict(ws.theme_colors)
    d = _named(ws, "bubblegum")
    assert not (Path(ws.carts_root) / "custom.moy").exists()
    assert _package(ws, "bubblegum")["name"] == "bubblegum"
    man = json.loads((d / "manifest.json").read_bytes())
    assert man["moybyte"] == {"type": "theme",
                              "look": {"from": "moy", "accent": _accent(6)}}
    assert man["title"] == "bubblegum"
    assert ws.look.theme_name == "bubblegum" == ui_draw.theme_installed()
    assert ws.theme_colors == colors, "naming moved the look"
    assert _stored(ws)["theme"] == "bubblegum"
    names = ws.look.theme_names()
    assert "bubblegum" in names and CUSTOM not in names
    paths = [c.get("path") for c in ws.carts.all]
    assert str(d) in paths and not any(
        str(p).endswith("/custom.moy") for p in paths)
    ch = ws.look.choices()
    assert (ch["theme"], ch["store"], ch["from"]) == ("bubblegum", True, None)


def test_a_change_on_a_named_theme_makes_a_new_custom(tmp_path):
    ws = build_ws(tmp_path)
    _named(ws, "bubblegum")
    assert ws.look.change("tint", "plum") == 0
    _settle(ws)
    assert ws.look.theme_name == CUSTOM
    assert _look(ws) == {"from": "bubblegum", "tint": "plum"}
    assert _package(ws, "bubblegum")["name"] == "bubblegum"
    assert set(ws.look.theme_names()) >= {"bubblegum", CUSTOM}


def test_a_named_theme_survives_a_reboot(tmp_path):
    ws = build_ws(tmp_path)
    _named(ws, "bubblegum")
    colors = dict(ws.theme_colors)
    ws2 = build_ws(tmp_path)
    assert ws2.look.theme_name == "bubblegum"
    assert ws2.theme_colors == colors


@pytest.mark.parametrize("name,why", [
    ("", "grammar"), ("Bubble", "grammar"), ("_x", "grammar"),
    ("a" * 25, "grammar"), ("a b", "grammar"), ("moy", "seed"),
    ("custom", "custom"), ("moybyte.calc", "grammar")])
def test_a_name_the_grammar_or_a_seed_refuses(tmp_path, name, why):
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(3))
    _settle(ws)
    before = _package(ws)
    assert ws.look.name_custom(name) == why
    assert ws.look.theme_name == CUSTOM and _package(ws) == before


def test_a_cart_folders_stem_refuses(tmp_path):
    import json
    ws = build_ws(tmp_path)
    d = Path(ws.carts_root) / "pong.moy"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps(
        {"format": "moy-1", "title": "Pong", "main": "main.py"}))
    (d / "main.py").write_text("def _draw():\n    pass\n")
    ws.carts.rescan()
    ws.look.change("accent", _accent(3))
    _settle(ws)
    assert ws.look.name_custom("pong") == "cart"
    assert ws.look.theme_name == CUSTOM


def test_a_name_off_custom_is_refused(tmp_path):
    ws = build_ws(tmp_path)
    assert ws.look.name_custom("bubblegum") == "none"


def test_an_installed_name_arms_replace(tmp_path):
    ws = build_ws(tmp_path)
    _store_package(ws, "sunset", {})
    ws.look.change("accent", _accent(9))
    _settle(ws)
    assert ws.look.name_check("sunset") == "taken"
    assert ws.look.name_custom("sunset") == "taken"
    assert _package(ws, "sunset")["colors"] == {"dark": {"panel": 2}}
    assert ws.look.name_custom("sunset", replace=True) is None
    assert ws.look.theme_name == "sunset"
    assert ws.theme_colors["accent"] == _accent(9)
    assert _package(ws, "sunset")["name"] == "sunset"
    assert not (Path(ws.carts_root) / "custom.moy").exists()
    assert [c for c in ws.carts.all
            if str(c.get("path")).endswith("/sunset.moy")].__len__() == 1


def test_a_change_on_a_named_theme_kept_by_replace(tmp_path):
    """The owner's ruling: a named theme copies like any other, and NAME…
    -> REPLACE keeps the change under its name."""
    ws = build_ws(tmp_path)
    _named(ws, "bubblegum")
    assert ws.look.change("tint", "plum") == 0
    _settle(ws)
    tinted = dict(ws.theme_colors)
    assert ws.look.name_custom("bubblegum", replace=True) is None
    assert ws.look.theme_name == "bubblegum"
    assert ws.theme_colors == tinted


def test_named_fonts_and_picture_travel_with_the_folder(tmp_path):
    ws = build_ws(tmp_path)
    assert ws.look.change("font", ws.look.preset("font", "tiny5")) == 0
    _settle(ws)
    d = _named(ws, "tiny")
    assert (d / "tiny5.fnt").exists()
    assert ws.look.choices()["font"] == "tiny5"


def test_set_icon_sheet_clears_the_kernels_bar_image_cache(tmp_path):
    """`_bar_img_cache` stays on the Workstation (it backs the shared draw
    toolkit `ws.icon`), so this is the one kernel field the look writes -- and
    a stale entry would keep blitting the previous theme's pixels."""
    ws = build_ws(tmp_path)
    assert ws.bar_image("home") is not None
    assert ws.bar_img_cache
    sheet = ws.look.icon_sheet
    ws.look.set_icon_sheet(sheet)
    assert ws.bar_img_cache == {}
    assert ws.look.icon_sheet is sheet


def test_a_none_sheet_reverts_the_bar_to_the_glyph_fallback(tmp_path):
    ws = build_ws(tmp_path)
    ws.look.set_icon_sheet(None)
    assert ws.look.icon_sheet is None
    assert ws.bar_image("home") is None
    assert ws.icon_image_keyed("home") is None


def test_load_icon_sheet_bakes_the_default_when_the_store_has_none(tmp_path):
    ws = build_ws(tmp_path)
    ws.look.set_icon_sheet(None)
    ws.look.load_icon_sheet()
    assert ws.look.icon_sheet is not None
    assert ws.look.icon_sheet.TILE == 16


# -- the per-draw gate --------------------------------------------------------

def test_light_chrome_tracks_the_live_variant(tmp_path):
    ws = build_ws(tmp_path)
    ws.look.set_theme("moy", persist=False, variant="dark")
    assert ws.look.light_chrome() is False
    ws.look.set_theme_variant("light", persist=False)
    assert ws.look.light_chrome() is True


def test_light_chrome_stays_one_flat_comparison():
    """3e: five editor surfaces and the bar call this per DRAW. It may grow no
    branches, no caching and no second call -- the body is one return."""
    src = textwrap.dedent(inspect.getsource(appearance.Appearance.light_chrome))
    body = [n for n in ast.parse(src).body[0].body
            if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    assert len(body) == 1 and isinstance(body[0], ast.Return)
    calls = [n for n in ast.walk(body[0]) if isinstance(n, ast.Call)]
    assert len(calls) == 1


def test_no_look_member_is_a_property():
    """The app-context convention, measured on this codebase: a plain hop is
    +0.5us, a property forward +5.1us."""
    for name, member in vars(appearance.Appearance).items():
        assert not isinstance(member, property), name


# -- the wiring ---------------------------------------------------------------

def test_the_boot_cascade_calls_the_collaborator_directly(tmp_path):
    """3b: the kernel calls collaborators, it does not keep forwards for its own
    use. `load_system` names `self.look` and `self.set_*` never."""
    src = inspect.getsource(type(build_ws(tmp_path).spine).load_system)
    for verb in ("set_font_scale", "set_theme"):
        assert ("ws.look." + verb) in src, verb
        assert ("ws." + verb) not in src.replace("ws.look." + verb, "")


def test_a_reboot_re_applies_every_persisted_look_setting(tmp_path):
    """End to end through the store, which is what `load_system`'s cascade is
    for -- and the only test here that would catch the cascade calling a verb
    that no longer exists."""
    ws = build_ws(tmp_path, sys_size=(640, 480))
    ws.look.set_theme("contrast", variant="light")
    ws.look.set_font_scale(2)
    try:
        ws2 = build_ws(tmp_path, sys_size=(640, 480))
        assert (ws2.look.theme_name, ws2.look.theme_variant) == ("contrast", "light")
        assert ws2.look.font_scale == 2
        assert ws2.look.wallpaper_id is None         # contrast: its fill
        assert ws2.theme_colors == live_colors("contrast", "light").tokens
    finally:
        ui_draw.use_shape(None)


def test_the_look_is_built_before_anything_reads_it(tmp_path):
    """3c's wiring-order trap. `Appearance` is constructed in `_init_canvases`,
    because the two lines under it -- the system canvas's font scale and the
    responsive `Layout` -- already ask it for one."""
    src = ROOT.joinpath("runtime/shell/console.py").read_text(encoding="utf-8")
    built = src.index("self.look = Appearance(")
    for reader in ("self.bound_sys_canvas.set_font_scale(self.look.font_scale)",
                   "self.look.effective_font_scale()"):
        assert src.index(reader) > built, reader
    ws = build_ws(tmp_path)
    assert ws.look.ws is ws


def test_an_archived_theme_imports_under_its_own_name(tmp_path):
    """The store's archive import lands a theme as `<name>.moy` (the loader
    takes it from no other folder), a taken name as the next `_2` stem with
    theme.json's `name` rewritten: the browser's rule (moy_store.mjs)."""
    import json
    ws = build_ws(tmp_path)
    d = _named(ws, "bubblegum")
    arc = str(tmp_path / "bubblegum.moy.zip")
    moy_carts.pack(str(d), arc)
    other = tmp_path / "other"
    (other / "carts").mkdir(parents=True)
    got = moy_carts.import_archive(arc, str(other / "carts"))
    assert got.endswith("/bubblegum.moy")
    assert json.loads(Path(got, "theme.json").read_bytes())["name"] == "bubblegum"
    again = moy_carts.import_archive(arc, str(other / "carts"))
    assert again.endswith("/bubblegum_2.moy")
    assert json.loads(Path(again, "theme.json").read_bytes())["name"] == "bubblegum_2"
    assert ui_draw.theme_resolve(Path(again, "theme.json").read_bytes())[0] == 0


# -- the Mode "Auto" ---------------------------------------------------------

def _hour(monkeypatch, h):
    monkeypatch.setattr(appearance._wc, "localtime", lambda t=None: None if h is None else (2026, 12, 29, int(h), int(h * 60) % 60, 0, 1, 363))
    monkeypatch.setattr(appearance._wc, "sun", lambda t=None: None if h is None else (474, 978))   # 7:54, 16:18


def test_by_the_sun_night_comes_by_itself_and_is_kept_as_the_mode(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    look = ws.look
    _hour(monkeypatch, 12)
    look.set_theme_variant("clock")
    assert (look.theme_variant, look.mode(), _stored(ws)["theme_variant"]) == ("light", "clock", "clock")
    for h, variant in ((16.2, "light"), (16.3, "dark"), (3, "dark"), (7.8, "dark"), (7.9, "light"), (None, "light")):
        _hour(monkeypatch, h)
        look.tick(look.HOUR_S)
        assert look.theme_variant == variant, h
    _hour(monkeypatch, 23)
    look.tick(look.HOUR_S / 2)
    assert look.theme_variant == "light", "it looks at the hour every HOUR_S alone"
    assert _stored(ws)["theme_variant"] == "clock"
    again = build_ws(tmp_path).look
    assert (again.theme_variant, again.mode()) == ("dark", "clock")
    again.set_theme("window")
    assert (again.theme_variant, again.mode()) == ("dark", "clock")
    again.set_theme_variant("light")
    again.tick(again.HOUR_S)
    assert (again.theme_variant, again.mode()) == ("light", "light")


def test_the_night_waits_for_a_game_and_for_somebody_who_types(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    look = ws.look
    _hour(monkeypatch, 12)
    look.set_theme_variant("clock")
    _hour(monkeypatch, 22)
    for busy, name in ((ws.procs, "playing"), (ws.input_policy, "typing")):
        with monkeypatch.context() as m:
            m.setattr(type(busy), name, lambda self: True)
            look.tick(look.HOUR_S)
            assert look.theme_variant == "light", name
    look.tick(look.HOUR_S)
    assert look.theme_variant == "dark"


def test_a_theme_of_one_mode_stands_still_by_the_sun(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    look = ws.look
    _hour(monkeypatch, 12)
    look.set_theme("blocks", variant="clock")
    gen = look.look_gen
    _hour(monkeypatch, 22)
    look.tick(look.HOUR_S)
    assert look.look_gen == gen


def test_a_wallpaper_is_written_at_the_next_frame_and_an_accent_once_it_settles(tmp_path):
    """A wallpaper is one press, kept whatever closes the console after it;
    an accent row's steps are written once they settle (AUTOSAVE_S)."""
    ws = build_ws(tmp_path)
    ws.look.change("accent", _accent(3))
    ws.look.tick(1 / 30)
    assert not (Path(ws.carts_root) / "custom.moy").exists()
    another = [w for w in ws.look.wallpaper_options() if w and w != ws.look.wallpaper_id][0]
    ws.look.change("wallpaper", another)
    ws.look.tick(1 / 30)
    assert _package(ws)["wallpapers"] == {"desk": another}
