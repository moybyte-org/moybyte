"""Host<->device seed-cart parity (#15/#19, refactored to build-time codegen).

The device does NOT ship system_carts/ -- it seeds from an embedded `CARTS` list
and falls back to it when SD is unavailable. That list used to be ~1800 lines of
cart bodies hand-copied into moy_runtime.py, and it drifted (stale src, wrong
colorkey, missing sheets). It is now GENERATED from system_carts/ at build time
(tools/gen_device_carts.py -> modules/carts_data.py), and moy_runtime does
`from carts_data import CARTS`.

So `_load_moy_runtime` here registers the same generated data and execs the real
device module, and these tests verify the generated CARTS faithfully mirror the
host source of truth (system_carts/):

  * every system_carts/<cart>/main.py    == the matching CARTS entry "src"
  * every system_carts/<cart>/sprites.moygfx == "sprites"  (or both absent)
  * every manifest "edit" / "config"     == the entry "edit" / "cfg"

Plus: the refactor invariants (moy_runtime imports carts_data, holds no inline
cart constants, and build.sh runs the generator), the generated module round-
trips as valid Python, and seed_builtins() still WRITEs sprites.moygfx + a complete
manifest for a seed that carries them.
"""

import importlib.util
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import gen_device_carts as _gdc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

FW = ROOT / "firmware" / "lilygo_t_deck_plus_mainline"
SYSTEM_CARTS = ROOT / "system_carts"

# Embedded CARTS title -> the system_carts folder it mirrors.
#
# DERIVED, not written. This was a hand-maintained 34-entry map, and it was one
# of the five lists that made adding a system app an eight-file job -- the only
# one of the five that failed LOUDLY (a KeyError), which is why it survived
# while the silent ones caused real on-glass bugs. The manifests carry the
# titles; `gen_device_carts` reads them for the device seed, so the parity check
# reads them from exactly the same place rather than from a second copy that can
# drift. Proven equal to the hand-written map before it replaced it.
TITLE_TO_FOLDER = _gdc.title_to_folder(str(SYSTEM_CARTS))


def _load_moy_runtime():
    # The device does `from console import ...`: on the host that bare name is
    # runtime.console (runtime.FlatFinder).
    # moy_runtime also imports the device-only leaves (device_api, device_canvas,
    # moy_lua_glue, ...). conftest's _DeviceModuleFinder resolves those from the
    # authored modules/ tree on demand, so there is deliberately no list here --
    # the one that used to live here omitted moy_lua_glue and made this file fail
    # standalone while passing in a full run.
    # moy_runtime now does `from carts_data import CARTS`; on device that module is
    # build-generated from system_carts/. Register the same generated data here so
    # exec succeeds AND this test exercises the real generator -> moy_runtime path.
    sys.path.insert(0, str(ROOT / "tools"))
    import gen_device_carts
    sys.modules["carts_data"] = gen_device_carts.as_module(str(SYSTEM_CARTS))
    from tools import board_config
    sys.modules["board_values"] = board_config.board_values_as_module(FW)
    spec = importlib.util.spec_from_file_location(
        "moy_runtime", FW / "modules" / "moy_runtime.py")
    module = importlib.util.module_from_spec(spec)
    # its board-only imports (tdeck_input) sit beside it: on the path here, not
    # by whichever other file happened to put them there first
    fw_modules = str(FW / "modules")
    sys.path.insert(0, fw_modules)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(fw_modules)
    return module


def _carts_by_title():
    """The carts the DEVICE holds, inflated back to dicts.

    Since 2026-08-30 every board freezes the packed roster, so `moy_runtime.CARTS`
    is `[(title, version, blob)]`. Inflating it here through the real
    `moy_carts.unpack_seed` means these parity checks now also prove the pack ->
    freeze -> inflate round trip preserves every cart byte for byte -- the
    compression cannot quietly lose a sprite sheet without failing this file.
    """
    import moy_carts
    return {c["title"]: c
            for c in moy_carts.embedded_floor(_load_moy_runtime().CARTS)}


def _manifest(folder):
    return json.loads((SYSTEM_CARTS / (folder + ".moy") / "manifest.json").read_text(encoding="utf-8"))


# -- every system cart has a faithful embedded mirror -----------------------

def test_every_system_cart_has_an_embedded_entry():
    """Every seed cart but a test fixture or an official cart no store is
    seeded with, which no image carries (gen_device_carts.in_image)."""
    carts = _carts_by_title()
    for folder in sorted(p.name[:-4] for p in SYSTEM_CARTS.glob("*.moy")):
        man = _manifest(folder)
        if not _gdc.in_image(man):
            assert man["title"] not in carts, "an image carries " + folder
            continue
        assert man["title"] in carts, "no embedded CARTS entry mirrors " + folder
        assert TITLE_TO_FOLDER[man["title"]] == folder


def test_embedded_src_matches_main_byte_for_byte():
    # The manifest's "main" names the source file (#67: main.lua for a lua cart).
    carts = _carts_by_title()
    for title, cart in carts.items():
        folder = TITLE_TO_FOLDER[title]
        mainf = _manifest(folder).get("main", "main.py")
        main = (SYSTEM_CARTS / (folder + ".moy") / mainf).read_text(encoding="utf-8")
        assert cart["src"] == main, "embedded src drifted from " + folder + "/" + mainf
        assert cart.get("main", "main.py") == mainf
        assert cart.get("runtime", "python") == _manifest(folder).get("runtime", "python")


def test_embedded_sprites_match_sheet_or_both_absent():
    carts = _carts_by_title()
    for title, cart in carts.items():
        folder = TITLE_TO_FOLDER[title]
        sheet = SYSTEM_CARTS / (folder + ".moy") / "sprites.moygfx"
        if sheet.exists():
            assert cart.get("sprites") == sheet.read_text(encoding="utf-8"), \
                "embedded sprites drifted from " + folder + "/sprites.moygfx"
            assert cart["sprites"]                              # non-empty
        else:
            assert "sprites" not in cart, folder + " has no sheet but embeds one"


def test_embedded_sounds_match_sounds_json_or_both_absent():
    # The audio bank (#16) mirrors system_carts/<cart>/sounds.json byte-for-byte
    # (parsed): the device seeds it from the embedded entry, so any drift fails here.
    carts = _carts_by_title()
    for title, cart in carts.items():
        folder = TITLE_TO_FOLDER[title]
        path = SYSTEM_CARTS / (folder + ".moy") / "sounds.json"
        if path.exists():
            assert cart.get("sounds") == json.loads(path.read_text(encoding="utf-8")), \
                "embedded sounds drifted from " + folder + "/sounds.json"
            assert cart["sounds"]                               # non-empty
        else:
            assert "sounds" not in cart, folder + " has no sounds.json but embeds one"


def test_embedded_map_matches_kmap_or_both_absent():
    # The tilemap (#32) mirrors system_carts/<cart>/map.moymap byte-for-byte: the
    # device seeds it from the embedded entry, so any drift fails here. Only carts
    # that ship a map.moymap carry a "map" key.
    carts = _carts_by_title()
    for title, cart in carts.items():
        folder = TITLE_TO_FOLDER[title]
        path = SYSTEM_CARTS / (folder + ".moy") / "map.moymap"
        if path.exists():
            assert cart.get("map") == path.read_text(encoding="utf-8"), \
                "embedded map drifted from " + folder + "/map.moymap"
            assert cart["map"]                                  # non-empty
        else:
            assert "map" not in cart, folder + " has no map.moymap but embeds one"


def test_embedded_images_match_or_both_absent():
    # Paint-image assets (#63 Fold 3) mirror system_carts/<cart>/images/*.moyimg
    # byte-for-byte: gen_device_carts reads the images/ folder into cart["images"]
    # ({name: blob}), and seed_builtins writes them back, so any drift fails here.
    # sakura ships images/bg.moyimg; carts without an images/ folder carry no key.
    carts = _carts_by_title()
    for title, cart in carts.items():
        folder = TITLE_TO_FOLDER[title]
        idir = SYSTEM_CARTS / (folder + ".moy") / "images"
        on_disk = {}
        if idir.is_dir():
            for p in sorted(idir.iterdir()):
                if p.suffix == ".moyimg":
                    on_disk[p.stem] = p.read_text(encoding="utf-8")
        if on_disk:
            assert cart.get("images") == on_disk, \
                "embedded images drifted from " + folder + "/images/"
        else:
            assert "images" not in cart, folder + " has no images/ but embeds one"


def test_embedded_cover_matches_cover_png_or_both_absent(tmp_path):
    """A seed's cover.png (SPEC.md 3.6) rides the roster as base64 -- the one
    binary file a seed carries -- and seed_builtins writes the same BYTES
    back, so a board shows the cover the source folder holds."""
    import base64
    from runtime import moy_carts
    carts = _carts_by_title()
    covered = 0
    for title, cart in carts.items():
        folder = TITLE_TO_FOLDER[title]
        path = SYSTEM_CARTS / (folder + ".moy") / "cover.png"
        if path.exists():
            covered += 1
            assert base64.b64decode(cart.get("cover", "")) == path.read_bytes(), \
                "embedded cover drifted from " + folder + "/cover.png"
            root = str(tmp_path / folder)
            moy_carts.ensure_dirs(root)
            moy_carts.seed_builtins([cart], root)
            seeded = moy_carts.scan(root)[0]
            assert moy_carts.load_cover(seeded["path"]) == path.read_bytes()
        else:
            assert "cover" not in cart, folder + " has no cover.png but embeds one"
    assert covered >= 13, "the seed covers went missing"


def test_embedded_edit_and_cfg_match_manifest():
    carts = _carts_by_title()
    for title, cart in carts.items():
        man = _manifest(TITLE_TO_FOLDER[title])
        assert cart["edit"] == man["moybyte"]["edit"], "edit schema drifted for " + title
        assert cart["cfg"] == man["moybyte"]["config"], "config drifted for " + title


def test_embedded_blocks_match_blocks_json_or_both_absent():
    # A block-authored cart (#29: Tap Only Red) carries its blocks.json into the bundle
    # (parsed) so the on-device block editor opens it as blocks; a code-only cart has
    # no "blocks" key. Drift fails here.
    carts = _carts_by_title()
    for title, cart in carts.items():
        folder = TITLE_TO_FOLDER[title]
        path = SYSTEM_CARTS / (folder + ".moy") / "blocks.json"
        if path.exists():
            assert cart.get("blocks") == json.loads(path.read_text(encoding="utf-8")), \
                "embedded blocks drifted from " + folder + "/blocks.json"
            assert cart["blocks"]                               # non-empty
        else:
            assert "blocks" not in cart, folder + " has no blocks.json but embeds one"


def test_embedded_carry_canvas_and_permissions_for_seed_builtins():
    # seed_builtins (Task 1) writes these into the device manifest, so every
    # embedded entry must carry them.
    for cart in _carts_by_title().values():
        assert "canvas" in cart, cart["title"] + " missing canvas"
        assert "permissions" in cart, cart["title"] + " missing permissions"


def test_a_device_seeded_cart_loads_as_its_folder_does(tmp_path):
    """host == device for the CART: a seed the device writes from its
    embedded entry loads to the cart its system_carts/ folder loads to, every
    field but where it lives. A field the entry or the writer drops is a cart
    that runs on the host and fails on every board: Notes lost its
    `extensions`, so a board ran it with no `ui`."""
    from runtime import moy_carts

    carts = _carts_by_title()
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    moy_carts.seed_builtins(list(carts.values()), root)
    for title in carts:
        folder = moy_carts.load(str(SYSTEM_CARTS / (TITLE_TO_FOLDER[title] + ".moy")))
        seeded = moy_carts.load(root + "/moybyte." + moy_carts.slug(title) + ".moy")
        apart = sorted(k for k in set(folder) | set(seeded)
                       if k not in ("path", "h") and folder.get(k) != seeded.get(k))
        assert not apart, "%s seeds differently: %s" % (title, apart)


# -- the refactor invariants: codegen, no inline duplication ----------------

def test_moy_runtime_imports_generated_carts_with_no_inline_duplication():
    src = (FW / "modules" / "moy_runtime.py").read_text(encoding="utf-8")
    assert "from carts_data import CARTS" in src
    # the ~1800 lines of hand-copied cart bodies must be GONE
    assert "_SRC = \"\"\"" not in src, "inline cart source constants are back"
    assert "_GFX = \"\"\"" not in src and "_GFX =\"\"\"" not in src
    assert "\nCARTS = [" not in src, "inline CARTS list is back"


def test_build_sh_runs_the_generator():
    build = (FW / "build.sh").read_text(encoding="utf-8")
    assert "gen_device_carts.py" in build, "build.sh must generate carts_data.py"


def test_generated_module_is_valid_python_and_round_trips():
    import gen_device_carts
    carts = gen_device_carts.build_carts(str(SYSTEM_CARTS))
    text = gen_device_carts.render_module(carts)
    ns = {}
    exec(compile(text, "carts_data.py", "exec"), ns)   # must be valid Python
    assert ns["CARTS"] == carts                         # render -> parse round-trips


# -- the device seed path actually persists the sheet -----------------------

def test_seed_builtins_writes_sprites_kgfx_when_present(tmp_path):
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    hexs = "0123456789abcdef\n" * 4
    seed = [{
        "title": "Sheety Cart", "type": "game",
        "src": "def _draw():\n    cls(0)\n", "cfg": {"x": 1},
        "edit": [{"key": "x", "type": "int", "card": "X {value}"}],
        "sprites": hexs,
        "canvas": "160x120",
        "permissions": ["graphics", "input"],
    }]
    moy_carts.seed_builtins(seed, root)

    d = Path(root) / "moybyte.sheety_cart.moy"
    assert (d / "sprites.moygfx").read_text(encoding="utf-8") == hexs
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    assert man["canvas"] == "160x120"
    assert man["moybyte"]["permissions"] == ["graphics", "input"]
    assert man["moybyte"]["edit"] == seed[0]["edit"]

    # A reload sees the sheet (this is what the device paint editor loads).
    cart = moy_carts.load(str(d))
    assert cart["sprites"] == hexs


def test_seed_builtins_writes_map_kmap_when_present(tmp_path):
    # The tilemap (#32) is seeded the same way as sprites: a seed carrying a "map"
    # blob writes map.moymap, and a reload exposes it as cart["map"].
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    blob = "2 2\n0102\n0300\n"
    seed = [{
        "title": "Mappy Cart", "type": "game",
        "src": "def _draw():\n    cls(0)\n", "cfg": {}, "edit": [],
        "map": blob,
    }]
    moy_carts.seed_builtins(seed, root)
    d = Path(root) / "moybyte.mappy_cart.moy"
    assert (d / "map.moymap").read_text(encoding="utf-8") == blob
    assert moy_carts.load(str(d))["map"] == blob


def test_seed_builtins_writes_images_when_present(tmp_path):
    # Paint-image assets (#63) seed the same way as sprites/map: a seed carrying an
    # "images" dict writes images/<name>.moyimg, and a reload exposes them as
    # cart["images"] (what the make_api image() accessor decodes).
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    blob = '{"format": "moyimg-v1", "w": 2, "h": 1, "data": "eJxj5QQAABUADw=="}'
    seed = [{
        "title": "Arty Cart", "type": "game",
        "src": "def _draw():\n    cls(0)\n", "cfg": {}, "edit": [],
        "images": {"bg": blob},
    }]
    moy_carts.seed_builtins(seed, root)
    d = Path(root) / "moybyte.arty_cart.moy"
    assert (d / "images" / "bg.moyimg").read_text(encoding="utf-8") == blob
    assert moy_carts.load(str(d))["images"] == {"bg": blob}


def test_seed_builtins_skips_sheet_when_seed_has_none(tmp_path):
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    seed = [{"title": "Plain Cart", "type": "game",
             "src": "def _draw():\n    cls(0)\n", "cfg": {}, "edit": []}]
    moy_carts.seed_builtins(seed, root)
    d = Path(root) / "moybyte.plain_cart.moy"
    assert (d / "main.py").is_file()
    assert not (d / "sprites.moygfx").exists()        # nothing written for a sheet-less seed


def test_seed_builtins_leaves_existing_cart_untouched(tmp_path):
    # A cart already on SD is left untouched when the seed is NOT newer (here both
    # default to version 0): equal versions => skip, so on-device edits survive.
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    d = Path(root) / "moybyte.keep_me.moy"
    d.mkdir()
    (d / "manifest.json").write_text('{"title": "Keep Me"}', encoding="utf-8")
    seed = [{"title": "Keep Me", "type": "game", "src": "X", "cfg": {}, "edit": [],
             "sprites": "ffff"}]          # no "version" -> 0, same as the on-SD cart
    moy_carts.seed_builtins(seed, root)
    assert not (d / "sprites.moygfx").exists()        # pre-existing cart untouched
    assert (d / "manifest.json").read_text(encoding="utf-8") == '{"title": "Keep Me"}'


def _seed(title, version, src, **extra):
    s = {"title": title, "type": "game", "src": src, "cfg": {}, "edit": []}
    if version is not None:
        s["version"] = version
    s.update(extra)
    return s


def test_seed_builtins_overwrites_when_version_is_newer(tmp_path):
    # The #47 re-seed: a built-in whose version is newer than the on-SD copy
    # REPLACES it wholesale (destructive). Bumping the version is how a content
    # change reaches an already-seeded device without a manual carts-dir wipe.
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)

    moy_carts.seed_builtins([_seed("Hop", 1, "OLD", sprites="aaaa")], root)
    d = Path(root) / "moybyte.hop.moy"
    assert (d / "main.py").read_text(encoding="utf-8") == "OLD"
    # a v2 seed with new code and NO sprite blob must overwrite + drop the stale sheet
    moy_carts.seed_builtins([_seed("Hop", 2, "NEW")], root)
    assert (d / "main.py").read_text(encoding="utf-8") == "NEW"
    assert not (d / "sprites.moygfx").exists()        # code/art wholesale replace
    assert moy_carts.load(str(d))["version"] == 2


def test_seed_builtins_preserves_saves_and_config_across_version_bump(tmp_path):
    # A re-seed replaces code/art but keeps the kid's data: pmem.bin (high scores /
    # save state) and config.json (Make-it-mine tuning) survive the bump.
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    moy_carts.seed_builtins([_seed("Hop", 1, "v1")], root)
    d = Path(root) / "moybyte.hop.moy"

    cart = moy_carts.load(str(d))                    # the kid plays + tunes the cart
    moy_carts.save_config({**cart, "cfg": {"speed": 9}})   # Make-it-mine edit
    moy_carts.save_pmem(cart, [4242] + [0] * 255)          # a high score

    moy_carts.seed_builtins([_seed("Hop", 2, "v2")], root)  # content update
    assert (d / "main.py").read_text(encoding="utf-8") == "v2"     # code refreshed
    assert moy_carts.load(str(d))["cfg"]["speed"] == 9            # tuning kept
    from ws_helpers import saved_pmem
    assert saved_pmem(d)[0] == 4242                                # save kept


def test_seed_builtins_skips_when_version_not_newer(tmp_path):
    # An equal-or-older built-in never clobbers the on-SD cart (so a kid's edits to
    # a built-in survive every boot until you actually bump the version).
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    moy_carts.seed_builtins([_seed("Hop", 5, "MINE")], root)
    d = Path(root) / "moybyte.hop.moy"
    moy_carts.seed_builtins([_seed("Hop", 5, "SAME")], root)   # equal -> skip
    assert (d / "main.py").read_text(encoding="utf-8") == "MINE"
    moy_carts.seed_builtins([_seed("Hop", 3, "OLDER")], root)  # older -> skip
    assert (d / "main.py").read_text(encoding="utf-8") == "MINE"


def test_seed_builtins_refreshes_a_preversion_cart(tmp_path):
    # The real-device case: an existing unversioned cart (version 0) is refreshed by
    # any version>=1 built-in -- this is what auto-fixes stale carts after a bump.
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    d = Path(root) / "moybyte.hop.moy"
    d.mkdir()
    (d / "manifest.json").write_text('{"title": "Hop"}', encoding="utf-8")  # no version
    (d / "main.py").write_text("STALE", encoding="utf-8")
    moy_carts.seed_builtins([_seed("Hop", 1, "FRESH")], root)
    assert (d / "main.py").read_text(encoding="utf-8") == "FRESH"
    assert moy_carts.load(str(d))["version"] == 1


def test_every_system_cart_is_versioned():
    # Every built-in carries a version>=1 so it supersedes a pre-versioning on-SD copy
    # (and the generator propagates it into the embedded seed).
    for cart in _carts_by_title().values():
        assert cart.get("version", 0) >= 1, cart["title"] + " missing manifest version"


def test_every_system_app_claims_its_device_seeded_folder(tmp_path):
    """host == device for APP IDENTITY: the host store copies each cart's
    folder from system_carts/ and the device's seed_builtins names it from the
    TITLE slug; both are `moybyte.<slug>.moy`, and every registered system app
    claims it under either path."""
    from runtime import host_app, moy_carts

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    assert ws.app_layers, "no system apps registered"
    for app in ws.app_layers:
        claimed = [c for c in ws.carts.all if app.is_app(c)]
        assert len(claimed) == 1, \
            "%s claims %d carts on the host store" % (app.id, len(claimed))
        cart = dict(claimed[0])
        root, _, _base = cart["path"].replace("\\", "/").rpartition("/")
        # Re-path it exactly the way the device's seed_builtins would name it.
        cart["path"] = root + "/moybyte." + moy_carts.slug(cart["title"]) + ".moy"
        assert app.is_app(cart), \
            "%s does not claim its DEVICE-seeded folder %s" % (app.id,
                                                               cart["path"])


# -- seeds that no longer ship (2026-09-06) ----------------------------------
#
# #47 versioning can say "this cart got newer" and could never say "this cart is
# gone", so a retired built-in lived on every flashed board's shelf forever.
# moy_carts.RETIRED + prune_retired is that missing half; these pin the two
# things it must get right -- it removes them, and it removes them ONCE.

def _retired_folder(moy_carts, root):
    """The first retired title's folder under `root` -- by the list rather than
    by name, so these keep testing the mechanism as the list moves on."""
    return Path(root) / (moy_carts.slug(moy_carts.RETIRED[0]) + ".moy")


def test_a_retired_seed_leaves_the_store(tmp_path):
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    body = "def _draw():\n    cls(0)\n"
    seed = [{"title": moy_carts.RETIRED[0], "type": "game", "src": body,
             "cfg": {}, "edit": []},
            {"title": "Bench", "type": "game", "src": body,
             "cfg": {}, "edit": []}]
    moy_carts.seed_builtins(seed, root, ns=None)  # a store seeded before the fold
    gone = _retired_folder(moy_carts, root)
    assert gone.is_dir()

    assert moy_carts.prune_retired(root) == 1
    assert not gone.exists()
    assert (Path(root) / "bench.moy").is_dir()   # nothing else is touched


def test_the_sweep_runs_once_so_a_kids_own_cart_survives(tmp_path):
    """The generation marker is the whole design: a title is swept when a store
    is behind and never again, so a kid who later makes a cart of their own
    under a retired title keeps it."""
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    assert moy_carts.prune_retired(root) == 0    # nothing there: still marks
    assert moy_carts.load_retired_version(root) == moy_carts.RETIRED_GEN

    mine = _retired_folder(moy_carts, root)
    mine.mkdir()
    (mine / "manifest.json").write_text(
        '{"title": "%s", "version": 1}' % moy_carts.RETIRED[0])
    assert moy_carts.prune_retired(root) == 0
    assert mine.is_dir()
    # ...until the list itself moves on, which is what the generation counts
    assert moy_carts.prune_retired(root, generation=moy_carts.RETIRED_GEN + 1) == 1
    assert not mine.exists()


def test_the_seed_mesh_leaves_a_store_the_installed_mesh_does_not(tmp_path):
    """The seed Mesh (moybyte.mesh.moy) left the seed set for moybyte-org/
    carts, whose Mesh installs as mesh.moy: a store swept at generation 7 loses
    the seed's folder at the next and keeps the installed one."""
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    seeded, installed = Path(root) / "moybyte.mesh.moy", Path(root) / "mesh.moy"
    for d in (seeded, installed):
        d.mkdir()
        (d / "manifest.json").write_text('{"title": "Mesh"}')
    with open(moy_carts.store_version_path(root), "w") as f:
        f.write("moystore 1 7\n")
    assert moy_carts.sweep_store(root) == 1
    assert not seeded.exists() and installed.is_dir()
    assert moy_carts.load_retired_version(root) == moy_carts.RETIRED_GEN


def test_the_legacy_written_folder_leaves_a_store_once(tmp_path):
    """`written/` beside the carts folder held a compiled cart's written files
    before `apps/<id>/`; the sweep takes it with what it holds, leaves
    `apps/` alone, and on a warm store reads only the generation."""
    from runtime import moy_carts

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    written, apps = tmp_path / "written", tmp_path / "apps"
    (written / "doom" / "saves").mkdir(parents=True)
    (written / "doom" / "saves" / "slot0").write_bytes(b"x" * 64)
    (written / "wasm_files").mkdir()
    (apps / "doom").mkdir(parents=True)
    with open(moy_carts.store_version_path(root), "w") as f:
        f.write("moystore 1 7\n")
    assert moy_carts.sweep_store(root) == 1
    assert not written.exists() and (apps / "doom").is_dir()
    written.mkdir()
    assert moy_carts.sweep_store(root) == 0 and written.is_dir()


def test_the_boot_sweeps_before_it_scans(tmp_path):
    # The boot's store step is the one that sweeps, or every board needs its
    # own remembering; and it sweeps BEFORE the scan, or the shelf shows a
    # retired seed the sweep has just removed.
    from runtime import moy_carts
    from runtime import moy_catalogue
    from runtime.boot_carts import BootCarts

    class Boot(BootCarts):
        def say(self, msg):
            pass

        def note(self, msg):
            pass

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    stale = _retired_folder(moy_carts, root)
    stale.mkdir()
    (stale / "manifest.json").write_text('{"title": "retired"}')
    (stale / "main.py").write_text("def _draw():\n    cls(0)\n")
    seed = [{"title": "Bench", "type": "game", "src": "def _draw():\n    cls(0)\n",
             "cfg": {}, "edit": []}]
    carts, _root = Boot().load_carts(moy_catalogue, seed, root=root)
    assert not stale.exists()
    assert (Path(root) / "moybyte.bench.moy").is_dir()
    assert [c["title"] for c in carts] == ["Bench"]


def test_the_rename_sweeps_the_bare_built_ins_once(tmp_path):
    """#162's seed bump: generation 5 removes each roster title's folder from
    before the namespace, and the seed writes it again as moybyte.<slug>.moy;
    a kid's own cart, and the store's other folders, are left."""
    from runtime import moy_carts
    from runtime import moy_catalogue
    from runtime.boot_carts import BootCarts

    class Boot(BootCarts):
        def say(self, msg):
            pass

        def note(self, msg):
            pass

    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    body = "def _draw():\n    cls(0)\n"
    seed = [{"title": "Bench", "type": "game", "src": body, "cfg": {}, "edit": [],
             "version": 2}]
    moy_carts.seed_builtins(seed, root, ns=None)     # a store from before #162
    mine = moy_carts.create("My Game", root, src=body)
    with open(moy_carts.store_version_path(root), "w") as f:
        f.write("moystore 1 4\n")
    carts, _root = Boot().load_carts(moy_catalogue, seed, root=root)
    names = sorted(p.name for p in Path(root).iterdir() if p.is_dir())
    assert names == ["local.my_game.moy", "moybyte.bench.moy"]
    assert mine["path"].endswith("/local.my_game.moy")
    assert sorted(c["id"] for c in carts) == ["local.my_game", "moybyte.bench"]
    assert moy_carts.load_retired_version(root) == moy_carts.RETIRED_GEN


# -- Moybyte's own manifest fields (SPEC.md 3.1) ------------------------------

def test_moybytes_own_fields_read_only_under_the_moybyte_key(tmp_path):
    """SPEC.md 3.1: an implementation's own fields go under one key named after
    it. A loose top-level `type`/`permissions`/`config` is not Moybyte's field
    and reads as absent; there is no migration."""
    import json
    from runtime import moy_carts
    root = tmp_path / "carts"
    for name, man in (("local.loose", {"title": "Loose", "type": "game",
                                       "permissions": ["network"],
                                       "config": {"speed": 3}}),
                      ("local.kept", {"title": "Kept", "moybyte": {
                          "type": "game", "permissions": ["network"],
                          "config": {"speed": 3}}})):
        d = root / (name + ".moy")
        d.mkdir(parents=True)
        (d / "manifest.json").write_text(json.dumps(man))
        (d / "main.py").write_text("def _draw():\n    cls(0)\n")
    loose = moy_carts.load(str(root / "local.loose.moy"))
    kept = moy_carts.load(str(root / "local.kept.moy"))
    assert (loose["type"], loose["permissions"], loose["cfg"]) == ("app", [], {})
    assert (kept["type"], kept["permissions"], kept["cfg"]) == \
        ("game", ["network"], {"speed": 3})


def test_no_cart_can_claim_a_scripts_id(tmp_path):
    """A script's app id is `script:KIND/NAME` (console.SCRIPT_ID). A
    manifest naming one is ignored for the folder's name, a folder named
    with a ':' is no cart on the shelf, and an index entry with one is left
    out: no cart's id holds a ':'."""
    import json
    from runtime import cart_index, moy_carts
    from runtime.moy_store_base import is_cart_id
    assert not is_cart_id("script:docs/hi.py")
    root = tmp_path / "carts"
    for folder, man_id in (("local.mine.moy", "script:docs/hi.py"), ("script:x.moy", None)):
        d = root / folder
        d.mkdir(parents=True)
        man = {"title": "Hi"}
        if man_id:
            man["id"] = man_id
        (d / "manifest.json").write_text(json.dumps(man))
        (d / "main.py").write_text("")
    assert moy_carts.load(str(root / "local.mine.moy"))["id"] == "local.mine"
    ids = [c["id"] for c in moy_carts.scan(str(root))]
    assert ids == ["local.mine"]
    entry = {"id": "script:x", "name": "X", "folder": "script:x.moy", "runtime": "lua",
             "version": 1}
    assert cart_index.check_cart(entry) == "id 'script:x'"


def test_a_cart_id_is_two_lowercase_parts(tmp_path):
    """SPEC.md 3.1's id: `<author>.<name>`, each of a-z, 0-9 and _. A manifest
    id that is not one is ignored and the folder name stands; every id the
    store composes is one."""
    import json
    from runtime import moy_carts
    from runtime.moy_store_base import is_cart_id
    for good in ("kenny.star_catcher", "local.a1", "moybyte.x"):
        assert is_cart_id(good), good
    for bad in ("Kenny.star", "a.b.c", ".x", "x.", "kenny", "ké.x", "", None):
        assert not is_cart_id(bad), bad
    root = tmp_path / "carts"
    d = root / "local.mine.moy"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"title": "Mine", "id": "Not.An-Id"}))
    (d / "main.py").write_text("")
    assert moy_carts.load(str(d))["id"] == "local.mine"
    made = moy_carts.create("Café Racer!", str(root))
    assert made["id"] == "local.caf_racer" and is_cart_id(made["id"])
    man = json.loads((Path(made["path"]) / "manifest.json").read_text())
    assert man["id"] == "local.caf_racer" and man["moybyte"]["type"] == "app"


# The Moybyte fields a seeded manifest does not carry, each for its reason.
# Every other field of a seed's manifest reaches the device's copy, which the
# console reads: `editor` and `junior` were dropped by the regenerated
# manifest once, and every board opened Moy's Jump in the full Editor.
SEED_DROPS = {
    "system": "the build's roster mark: the seed IS the system set",
    "order": "the build's roster order: CARTS is already in it",
    "config": "written as the cart's config.json, not into the manifest",
    "targets": "the build's per-board choice of what an image carries",
    "app": "frozen into app_decls by the build, read from there",
    "seed": "an unseeded cart is in no roster at all",
    "fixture": "a fixture is in no roster at all",
    "native": "the release builds a native cart's module from it",
}


def test_a_seeded_manifest_keeps_every_field_the_console_reads(tmp_path):
    import runtime.carts.moy_carts as moy_carts
    for title, cart in _carts_by_title().items():
        src = _manifest(TITLE_TO_FOLDER[title])["moybyte"]
        root = str(tmp_path / TITLE_TO_FOLDER[title])
        moy_carts.ensure_dirs(root)
        moy_carts.seed_builtins([cart], root)
        seeded = moy_carts.scan(root)[0]
        got = json.loads(Path(seeded["path"], "manifest.json").read_text())["moybyte"]
        for key, value in src.items():
            if key not in SEED_DROPS:
                assert got.get(key) == value, title + " lost moybyte." + key + " in the seed"
