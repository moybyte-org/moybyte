"""The browser draws what the boards draw: each of its two arrangements lays
out on the metric class of the board whose arrangement it is, and its image
carries the faces and the icon sets those boards freeze, so a theme's fonts
and its icon set resolve in the wasm as they do on the glass.

The handheld 320x240 is the T-Deck's (no glass declared, the handheld's
class); a phone's touch page is the Guition S3's portrait handheld (its
3.5-inch glass at any phone's size: `touch_glass`, the handheld's class at
that board's tap floor); the 1024x600 desk is the Waveshare P4's (its 7-inch glass, the desk's
class: `layout_base.desk_diagonal_in` over its board.toml's `desk_glass`, the
P4's glass at the P4's density). `tools/make_font.py module` writes each
image's `fonts_data` from its board.toml (`font_tier`, else `tier`); the
module the browser freezes is held here against each board's, and
`iconsets.carried` -- what the bar, the Editor's ladder and the C parts draw
from -- is evaluated under each image's module for every seed theme in both
variants.

Under MOYBYTE_WEB_E2E the real wasm console (dist/, booted in node) is held
to the host's workstation built in each board's arrangement -- the shell the
goldens pin -- frame for frame: the home, the desk, the Editor's Config tab,
Settings, Files and Appearance under the seed themes, pixel for pixel; the
console page awards achievements as a board does (the one-cart player keeps
none); and its pages run on the C engine from the compiled pages it carries. tests/test_editor_ladder_icons.py and tests/test_web_fonts.py
run the wasm too.
"""

import ast
import glob
import json
import os
import subprocess
import sys
import tempfile
import types
from pathlib import Path

import pytest

from runtime import fontset, iconsets, layout_base
from ws_helpers import build_ws, fresh_icon_caches

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import board_config, make_font  # noqa: E402

FW = ROOT / "firmware"
WEB = FW / "web_runner"
TDECK = FW / "lilygo_t_deck_plus_mainline"
P4 = FW / "esp32_p4_wifi6_touch_lcd_7b"
S3 = FW / "guition_jc3248w535"
# Every board that freezes a font set: the console boards, the browser aside.
CONSOLES = sorted(Path(p).parent for p in glob.glob(str(FW / "*" / "build.sh"))
                  if "make_font.py\" module" in Path(p).read_text()
                  and Path(p).parent != WEB)
SEEDS = sorted(Path(p).stem for p in glob.glob(str(ROOT / "native" / "moy_ui" / "themes" / "*.json")))
VARIANTS = ("dark", "light")
# The browser's arrangements: (the board whose arrangement it is, the glass
# web_boot declares for it at that board's own size, the font tier of its
# class, and the tiers its board freezes). A phone's is a touch page's, below
# the desk's room, at the tap floor, whose faces the S3 freezes beside the
# handheld's.
ARRANGEMENTS = {"handheld": (TDECK, lambda: None, "handheld", ("handheld",)),
                "phone": (S3, lambda: _web_glass(320, 480, True), "handheld",
                          ("handheld", "tap")),
                "desk": (P4, lambda: _web_glass(), "desktop", ("desktop",))}


def _image(board):
    """The `fonts_data` board `board`'s image freezes, as a module."""
    ns = types.ModuleType("fonts_data")
    src = make_font.render_module(make_font.board_fonts(str(board)))
    exec(compile(src, "fonts_data", "exec"), ns.__dict__)
    return ns


def _tiers(board):
    t = make_font.board_fonts(str(board))
    return (t,) if isinstance(t, str) else t


# The glass the browser's desk declares (its board.toml's [panel] desk_glass):
# the Waveshare P4's, which its staged board_values carries.
DESK_GLASS = board_config.board_values(WEB)["DESK_GLASS"]
# ...and the one a touch page below the desk's room declares (`touch_glass`):
# the Guition S3's.
TOUCH_GLASS = board_config.board_values(WEB)["TOUCH_GLASS"]


def _web_glass(w=1024, h=600, touch=False):
    """The diagonal web_boot declares for a `w` x `h` page glass, a `touch`
    page's or a pointer's."""
    return _glass_in()(w, h, touch)


def test_the_console_boards_are_found():
    names = sorted(b.name for b in CONSOLES)
    assert names == ["elecrow_crowpanel_p4_10_1", "esp32_p4_wifi6_touch_lcd_7b",
                     "guition_jc3248w535", "guition_jc8012p4a1c",
                     "lilygo_t_deck_plus_mainline", "m5stack_cores3_se"], names


@pytest.mark.parametrize("arrangement", sorted(ARRANGEMENTS))
def test_each_arrangement_lays_out_on_its_boards_class(arrangement):
    board, declares, tier, tiers = ARRANGEMENTS[arrangement]
    declared = board_config.load(board).get("panel", {}).get("diagonal_in")
    glass = declares()
    assert glass == declared, (arrangement, glass, declared)
    cls = layout_base.class_of(glass)
    assert cls == layout_base.class_of(declared)
    assert (cls == layout_base.DESK) == (tier == "desktop")
    assert _tiers(board) == tiers
    assert set(tiers) <= set(_tiers(WEB)), "the browser's image lacks the %s faces" % (tiers,)


def _glass_in():
    """web_boot.glass_in, executed over the host's layout_base."""
    tree = ast.parse((WEB / "web_boot.py").read_text())
    fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "glass_in"]
    ns = {"layout_base": layout_base, "DESK_GLASS": DESK_GLASS, "TOUCH_GLASS": TOUCH_GLASS}
    exec(compile(ast.Module(body=fn, type_ignores=[]), "web_boot", "exec"), ns)
    return ns["glass_in"]


def test_a_glass_of_its_own_declares_itself_to_the_workstation():
    src = (WEB / "web_boot.py").read_text()
    assert "panel_diagonal_in=glass_in(width, height, coarse)" in src
    assert 'ws.resize_glass(int(w), int(h), glass_in(int(w), int(h), _S["coarse"]))' in src
    assert src.count("panel_diagonal_in=") == 1, "one Workstation declares the glass"


@pytest.mark.parametrize("wh", [(320, 240), (345, 280), (450, 300), (569, 240), (1023, 600),
                                (1100, 599)])
def test_a_pointer_s_page_glass_without_the_desk_s_room_is_the_handheld_s(wh):
    """A small window's glass declares none, as the T-Deck: the
    handheld's class at chrome scale 1, never the desk's density lifting its
    16-pixel icons to 2 (the owner's 690x560 window, 2026-11-25)."""
    from runtime import chrome
    d = _glass_in()(*wh)
    assert d is None
    assert layout_base.class_of(d, *wh) == layout_base.HANDHELD
    assert chrome.chrome_scale_floor(wh[0], wh[1], d) == 1


@pytest.mark.parametrize("wh", [(320, 480), (320, 545), (320, 693), (427, 240), (519, 240),
                                (600, 240)])
def test_a_phone_s_touch_page_is_the_guition_s3_s_handheld(wh):
    """A phone's console is the Guition S3's portrait handheld (owner,
    2026-12-20, #466), so a touch page below the desk's room, upright or
    sideways, declares that board's glass at its density: the handheld's
    class at that board's tap floor, 2, and the touch pad's millimetres are
    that board's at any phone's size."""
    from runtime import chrome
    assert TOUCH_GLASS == board_config.glass(S3) == (3.5, 320, 480)
    d = _glass_in()(wh[0], wh[1], True)
    assert d == layout_base.desk_diagonal_in(wh[0], wh[1], TOUCH_GLASS)
    assert layout_base.class_of(d, *wh) == layout_base.HANDHELD
    floor = chrome.chrome_scale_floor(320, 480, board_config.glass(S3)[0])
    assert chrome.chrome_scale_floor(wh[0], wh[1], d) == floor == 2
    px_mm = (wh[0] ** 2 + wh[1] ** 2) ** 0.5 / (d * 25.4)
    assert abs(px_mm - (320 ** 2 + 480 ** 2) ** 0.5 / (3.5 * 25.4)) < 1e-6


@pytest.mark.parametrize("wh", [(1024, 600), (1100, 650), (1375, 812), (1920, 1080)])
@pytest.mark.parametrize("touch", [False, True])
def test_a_page_glass_with_the_desk_s_room_is_the_p4_s(wh, touch):
    d = _glass_in()(wh[0], wh[1], touch)
    assert d == layout_base.desk_diagonal_in(wh[0], wh[1], DESK_GLASS)
    assert layout_base.class_of(d, *wh) == layout_base.DESK


def test_the_desk_keeps_the_p4s_density_at_any_size():
    """1024x600 is the P4's own 7 inches; a bigger page is a bigger panel at
    the same density, so its chrome is not lifted the way a 7-inch 1920x1080
    panel's would be."""
    from runtime import chrome
    assert DESK_GLASS == board_config.glass(P4) == (7.0, 1024, 600)
    assert layout_base.desk_diagonal_in(1024, 600, DESK_GLASS) == 7.0
    for w, h in ((1024, 600), (1280, 800), (1920, 1080), (2560, 1440)):
        assert chrome.chrome_scale_floor(w, h, _web_glass(w, h)) == 1, (w, h)


def _icons(img):
    """{name: bytes} of an image's icon files, packed ones inflated."""
    from runtime.toolkit import fontset
    out = dict(img.ICONS)
    for name, packed in getattr(img, "ICONS_Z", {}).items():
        out[name] = fontset.inflate(packed, img.ICONS_WBITS)
    return out


def test_the_browser_carries_what_its_boards_freeze():
    web = _image(WEB)
    web_icons = _icons(web)
    faces, icons = set(), set()
    for board in CONSOLES:
        if not set(_tiers(board)) <= set(_tiers(WEB)):
            continue
        img = _image(board)
        assert set(img.FACES) <= set(web.FACES), board.name
        for name, data in _icons(img).items():
            assert web_icons.get(name) == data, (board.name, name)
            icons.add(name)
        faces |= set(img.FACES)
    assert sorted(web.FACES) == sorted(faces), "the browser carries a face no board does"
    assert sorted(web_icons) == sorted(icons), "the browser carries an icon file no board does"
    assert "system_icons.moygfx" in web_icons


@pytest.fixture(scope="module")
def theme_specs(tmp_path_factory):
    """{(theme, variant): the icon set its look names}, uncarried."""
    ws = build_ws(tmp_path_factory.mktemp("parity"))
    out = {}
    for name in SEEDS:
        for variant in VARIANTS:
            ws.look.set_theme(name, persist=False, variant=variant)
            out[(name, variant)] = iconsets.spec(ws.look.live.look)
    return out


def _carried(monkeypatch, board, specs):
    monkeypatch.setattr(fontset, "_data", _image(board))
    fresh_icon_caches(monkeypatch)
    return {k: iconsets.carried(s) for k, s in specs.items()}


@pytest.mark.parametrize("arrangement", sorted(ARRANGEMENTS))
def test_every_seed_theme_draws_its_boards_icon_set_in_the_browser(
        monkeypatch, theme_specs, arrangement):
    assert SEEDS == ["blocks", "contrast", "moy", "printed", "window"], SEEDS    # a new seed joins this net
    assert theme_specs[("moy", "dark")] == ("smooth", "default", None)
    board = ARRANGEMENTS[arrangement][0]
    on_glass = _carried(monkeypatch, board, theme_specs)
    web = _carried(monkeypatch, WEB, theme_specs)
    assert web == on_glass
    assert web[("moy", "dark")] == ("smooth", "default", None)



@pytest.mark.skipif(not os.environ.get("MOYBYTE_WEB_E2E"),
                    reason="MOYBYTE_WEB_E2E not set (boots the built wasm console)")
def test_the_browser_console_awards_achievements_as_a_board_does():
    from web_e2e import require
    require()
    if not (WEB / "dist" / "micropython.mjs").exists():
        pytest.skip("no built firmware/web_runner/dist")
    py = ("import json, web_boot\n"
          "_n0 = _ws.ach.count()\n"
          "web_boot.open_cart('Star Catcher')\n")
    report = ("print('ACH ' + json.dumps({'before': _n0, 'after': _ws.ach.count(),"
              " 'toast': _ws.ach.toast is not None}))\n")
    steps = [{"frames": 30}, {"py": py}, {"frames": 10}, {"py": report}]
    with tempfile.TemporaryDirectory() as tmp:
        scenario = Path(tmp) / "ach.json"
        scenario.write_text(json.dumps({"size": [320, 240], "windowed": False, "steps": steps}))
        r = subprocess.run(["node", "pageshot.mjs", str(scenario), str(Path(tmp) / "shots")],
                           cwd=WEB, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0 and "Traceback" not in r.stdout, r.stdout[-3000:] + r.stderr[-500:]
    line = [ln for ln in r.stdout.splitlines() if "ACH " in ln]
    assert line, r.stdout[-3000:]
    got = json.loads(line[0].split("ACH ", 1)[1])
    assert got["after"] > got["before"], got     # First Steps, as on a board


@pytest.mark.skipif(not os.environ.get("MOYBYTE_WEB_E2E"),
                    reason="MOYBYTE_WEB_E2E not set (boots the built wasm console)")
def test_the_browser_console_draws_its_pages_on_the_c_engine_from_compiled_pages():
    """The wasm carries native/moy_uitree and the console's compiled pages
    (firmware/web_runner/build.sh), so its pages run on the C engine as on a
    board, loaded from the compiled pages."""
    from web_e2e import require
    require()
    if not (WEB / "dist" / "micropython.mjs").exists():
        pytest.skip("no built firmware/web_runner/dist")
    report = ("import json, sys, uitree_aot\n"
              "print('UIT ' + json.dumps({'c': 'uitree_c' in sys.modules, 'pages': len(uitree_aot.BLOBS)}))\n")
    steps = [{"frames": 30}, {"py": "_ws.open_settings()\n"}, {"frames": 10}, {"py": report}]
    with tempfile.TemporaryDirectory() as tmp:
        scenario = Path(tmp) / "uit.json"
        scenario.write_text(json.dumps({"size": [320, 240], "windowed": False, "steps": steps}))
        r = subprocess.run(["node", "pageshot.mjs", str(scenario), str(Path(tmp) / "shots")],
                           cwd=WEB, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0 and "Traceback" not in r.stdout, r.stdout[-3000:] + r.stderr[-500:]
    line = [ln for ln in r.stdout.splitlines() if "UIT " in ln]
    assert line, r.stdout[-3000:]
    got = json.loads(line[0].split("UIT ", 1)[1])
    assert got["c"] and got["pages"] > 0, got


# -- the frames themselves -----------------------------------------------------
#
# Each scene runs on the host's workstation in the board's arrangement and in
# the real wasm console, and the two framebuffers are compared pixel for
# pixel. The clock reads a fixed time in both (the host's zone is not node's),
# the pointer is hidden (the page boots it hidden; the host draws the
# cursor), achievements stay quiet (a toast's slide is timed by the clock),
# Settings' About names no facts (the host names the board it stands in
# for, the browser none: rows below the fold the page's thumb measures), and
# the host has the browser's radio and light, none (its FakeWifi and a
# board's light would draw a Wi-Fi glyph and rows the browser does not).
_STEADY = ("_ws.bar_layer.clock_text = lambda: '12:00'\n"
           "_ws.settings_layer._read_about = lambda: ()\n"
           "_ws.pointer.visible = False\n"
           "_ws.ach.mute = True\n"
           "_ws.ach.toast = None\n"
           "_ws.wifi = None\n"
           "_ws.panel_light = False\n"
           "_ws.look.set_theme(%r, persist=False, variant=%r)\n")
_EDITOR = ("_ws.open_in_editor([c for c in _ws.carts.all if c.get('title') == 'Star Catcher'][0])\n"
           "_ws.text.set_menu_view('cards')\n")
_APP = "_ws.spine.open_app(_ws.app(%r))\n"
# Star Catcher played on an upright glass, the touch pad under it: the stick,
# A, B and pause. The scene is the glass under the game (ROOMS): the game's
# own frame is its dice's.
_GAME = ("_c = [c for c in _ws.carts.all if c.get('title') == 'Star Catcher'][0]\n"
         "_ws.open_workspace(_c)\n"
         "_ws.spine.play(_ws.launcher_layer)\n")
# The same game listing every other button a pad has (manifest "buttons",
# bits 7..12: x y l r select start): a pill each, in a row over the stick.
_PILLS = _GAME.replace("_ws.open_workspace", "_c['buttons'] = 0x1F80\n_ws.open_workspace")
# The rows of a scene's frame that are compared, where not all of them.
ROOMS = {"touchpad": (240, 480), "touchpills": (240, 480)}
# (arrangement, scene, theme, variant, what the scene does after the setup)
SCENES = [("handheld", "home", "moy", "dark", ""),
          ("handheld", "editor_config", "moy", "dark", _EDITOR),
          ("handheld", "settings", "moy", "light", "_ws.open_settings()\n"),
          ("handheld", "files", "contrast", "dark", _APP % "files"),
          ("handheld", "home", "blocks", "light", ""),
          ("phone", "home", "moy", "dark", ""),
          ("phone", "settings", "moy", "light", "_ws.open_settings()\n"),
          ("phone", "touchpad", "moy", "dark", _GAME),
          ("phone", "touchpills", "moy", "dark", _PILLS),
          ("desk", "desk", "moy", "dark", ""),
          ("desk", "editor_config", "moy", "light", _EDITOR),
          ("desk", "appearance", "moy", "dark", "_ws.open_appearance()\n"),
          ("desk", "desk", "contrast", "light", ""),
          ("desk", "settings", "blocks", "dark", "_ws.open_settings()\n")]
SIZES = {"handheld": (320, 240), "phone": (320, 480), "desk": (1024, 600)}
# A phone's page declares touch first (web_boot.WEB_TOUCH_INPUTS).
PHONE_INPUTS = [("touch", "touch"), ("local", "keys")]


def _host_frame(tmp_path, arrangement, src):
    from runtime import host_app
    from ws_helpers import device_frames, ship_shelf
    w, h = SIZES[arrangement]
    glass = None if arrangement == "handheld" else _web_glass(w, h, arrangement == "phone")
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(w, h),
                                    windowed=arrangement != "handheld",
                                    panel_diagonal_in=glass)
    if arrangement == "phone":
        ws.use_inputs(PHONE_INPUTS)
    ship_shelf(ws, "web")                  # the browser bundle's shelf
    device_frames(ws, 30)
    exec(src, {"_ws": ws})
    ws.mark_dirty()
    device_frames(ws, 20)
    cv = ws.glass if ws.glass is not None else ws.run.canvas
    assert (cv.w, cv.h) == (w, h)
    stride = getattr(cv, "_stride", 0) or cv.w
    buf = bytes(cv._buf)
    return [buf[2 * (y * stride + x)] << 8 | buf[2 * (y * stride + x) + 1]
            for y in range(h) for x in range(w)]


def _web_frame(tmp_path, arrangement, src):
    w, h = SIZES[arrangement]
    steps = [{"frames": 30}, {"py": src + "_ws.mark_dirty()\n"}, {"frames": 20},
             {"shot": "frame"}]
    tmp_path.mkdir(parents=True, exist_ok=True)
    scenario = tmp_path / "scene.json"
    scenario.write_text(json.dumps({"size": [w, h], "windowed": arrangement != "handheld",
                                    "coarse": arrangement == "phone", "steps": steps}))
    r = subprocess.run(["node", "pageshot.mjs", str(scenario), str(tmp_path / "shots")],
                       cwd=WEB, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0 and "Traceback" not in r.stdout, r.stdout[-3000:] + r.stderr[-500:]
    from PIL import Image
    img = Image.open(tmp_path / "shots" / "frame.png").convert("RGB")
    assert img.size == (w, h)
    return [(p[0] >> 3) << 11 | (p[1] >> 2) << 5 | (p[2] >> 3) for p in img.getdata()]


@pytest.mark.skipif(not os.environ.get("MOYBYTE_WEB_E2E"),
                    reason="MOYBYTE_WEB_E2E not set (boots the built wasm console)")
@pytest.mark.parametrize("arrangement,scene,theme,variant,src", SCENES,
                         ids=["%s-%s-%s-%s" % sc[:4] for sc in SCENES])
def test_the_browser_draws_the_boards_frame(tmp_path, arrangement, scene, theme, variant, src):
    from web_e2e import require
    require()
    pytest.importorskip("PIL")
    if not (WEB / "dist" / "micropython.mjs").exists():
        pytest.skip("no built firmware/web_runner/dist")
    full = _STEADY % (theme, variant) + src
    host = _host_frame(tmp_path / "host", arrangement, full)
    web = _web_frame(tmp_path / "web", arrangement, full)
    w = SIZES[arrangement][0]
    y0, y1 = ROOMS.get(scene, (0, SIZES[arrangement][1]))
    assert len(set(host[y0 * w:y1 * w])) > 3, "the scene drew nothing in its rows"
    diff = [(i % w, i // w) for i, (a, b) in enumerate(zip(host, web))
            if a != b and y0 <= i // w < y1]
    box = None
    if diff:
        xs = [p[0] for p in diff]
        ys = [p[1] for p in diff]
        box = (min(xs), min(ys), max(xs), max(ys))
    assert not diff, "%d pixels differ from the host's %s %s frame, in %s" % (
        len(diff), arrangement, scene, box)
