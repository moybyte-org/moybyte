"""Tests for the seed game cartridges (#5, #19): Star Catcher, Harpoon Pop and
Tap Only Red (the touch mini-game made with blocks, whose play
tests/test_blocks.py drives). Each loads through the SHARED
console via host_app (the same code path the device runs) and is driven headless
for several frames -- exercising attract-mode auto-play and, where relevant, the
input contract. Kept in its own file so it doesn't
collide with the existing test_v04_userland.py suite.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

import canvas_probe as probe  # noqa: E402  (pixel-width-agnostic "it drew" probes)

SYSTEM_CARTS = ROOT / "system_carts"

NEW_CARTS = ("Star Catcher", "Tap Only Red")


from ws_helpers import open_cart as _open_cart


def _run(ws, frames, dt=1 / 30):
    for _ in range(frames):
        ws.input.begin_frame()
        ws.frame(dt)


# -- the carts exist as well-formed .moy folders --------------------------

def test_seed_cart_folders_present_and_valid():
    import json

    for folder in ("moybyte.star_catcher", "moybyte.harpoon_pop"):
        d = SYSTEM_CARTS / (folder + ".moy")
        assert (d / "manifest.json").is_file(), folder
        assert (d / "main.py").is_file(), folder
        man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        assert man["format"] == "moy-1"          # SPEC.md 3.1
        assert man["moybyte"]["type"] == "game"
        assert man["main"] == "main.py"
        assert man["moybyte"]["edit"], folder + " has no Make-it-mine cards"
        # main.py must at least define the cart entrypoints + be compilable
        src = (d / "main.py").read_text(encoding="utf-8")
        compile(src, str(d / "main.py"), "exec")
        assert "_init" in src and "_update" in src and "_draw" in src


def test_a_seed_game_that_lists_no_touch_reads_none():
    """A list without "touch" gives the touch pad's stick the picture's left
    half (runtime/shell/touch_pad.py, ON TOP), so a finger the game still
    read would answer on the other half alone."""
    import json
    import re

    listed = []
    for d in sorted(SYSTEM_CARTS.glob("*.moy")):
        man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        if "input" in man and "touch" not in man["input"]:
            listed.append(d.name)
            src = (d / man["main"]).read_text(encoding="utf-8")
            assert not re.search(r"\btouch(ed|_x|_y)?\(|\bon_tap\b", src), d.name
    assert {"moybyte.harpoon_pop.moy", "moybyte.bullet_storm.moy"} <= set(listed)


# -- each loads through the shared console + runs headless without error ----

def test_all_new_carts_open_and_run_headless(tmp_path):
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    titles = {c["title"] for c in ws.launcher.items}
    for title in NEW_CARTS:
        assert title in titles, "seed cart missing from gallery: " + title

    for title in NEW_CARTS:
        _open_cart(ws, title)
        assert ws.screen == "desktop", title  # _start succeeded (else still launcher)
        assert ws.ns is not None and ws.run.player.update and ws.run.player.draw
        _run(ws, 90)                            # attract-mode auto-play, no crash
        assert probe.drew_something(ws.run.canvas), title + " drew nothing"
        ws.home.go_home()


def test_carts_are_lively_in_attract_mode(tmp_path):
    # AUTOPLAY now defaults OFF (the kid plays), so the attract self-play is an
    # opt-in: turn it on, then the cart must animate itself with no input -- this
    # is the path the simulator demo GIF uses.
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    for title in NEW_CARTS:
        _open_cart(ws, title)
        ws.run.project.config["autoplay"] = 1
        ws.saves.apply()
        snaps = set()
        for _ in range(120):
            ws.input.begin_frame()
            ws.frame(1 / 30)
            snaps.add(probe.pixel_sample(ws.run.canvas, 97))   # cheap sparse snapshot
        assert len(snaps) > 3, title + " is static in attract mode"
        ws.home.go_home()


# -- character art lives in EDITABLE sprite-sheet tiles (#15 follow-up) ------
#
# The carts whose characters used to be inline ASCII Images in main.py now keep
# them in the cart's sprites.moygfx, so the paint/sprite editor actually shows art
# to edit (the original bug: "I don't see the sprites that the games use"). These
# assert the sheet the editor loads is non-empty and the cart still runs.

# Folder -> the sprite tile ids its sprites.moygfx must paint (the editor surface).
# The first pass converted the HEROES; the 2026-09 pass converted what the hero
# interacts with -- the collectible, the obstacle and the goal were still circ/rect
# in code, which is the same defect one rung down.
CONVERTED_SHEETS = {
    "moybyte.star_catcher": (0, 1, 2, 3, 6),   # catchers, star, basket span, life heart
    "moybyte.harpoon_pop": (0, 2, 5, 8, 12, 64),   # both hunters, then one tile per bubble size
    "moybyte.letter_blitz": (1, 2, 3, 16, 18),     # brick, turret, star, the two tank spans
    "moybyte.tap_only_red": (1, 2, 3, 4, 5),       # the red bubble, then the four lures
    # The bench twins' folded ray scene: one wall texture per maze tile id, and
    # +16 is that wall's dim side-on face (they were ray_test/ray_lua's tiles).
    "moybyte.bench": (64, 65, 66, 67, 80, 81, 82, 83),
    "moybyte.bench_lua": (64, 65, 66, 67, 80, 81, 82, 83),
}
# Letter Blitz is the partial case worth stating: its PROPS are sheet tiles above,
# but its 26 letters deliberately stay LETTER_ART, dot pictures as text in
# main.py -- the trace bonus reads which dots are ink, so the letters are data
# the code reads, kept in one place.
GLYPH_DATA_CARTS = {"moybyte.letter_blitz": 'LETTER_ART = """'}

def test_converted_carts_have_nonempty_sprite_sheets():
    from runtime.editors_sheet import SpriteSheet

    for folder, tiles in CONVERTED_SHEETS.items():
        f = SYSTEM_CARTS / (folder + ".moy") / "sprites.moygfx"
        assert f.is_file(), folder + " is missing sprites.moygfx"
        hexs = f.read_text(encoding="utf-8")
        sheet = SpriteSheet.from_hex(hexs)
        assert not sheet.is_blank(), folder + " sprite sheet is blank (editor shows nothing)"
        for n in tiles:                              # each expected character tile is painted
            pix = [sheet.tget(n, lx, ly) for ly in range(8) for lx in range(8)]
            assert any(pix), "%s tile %d is blank" % (folder, n)


def test_glyph_data_carts_keep_their_table_in_source():
    # The one table that must NOT become sheet tiles: the cart reads its pixels as
    # DATA, so the table stays the one source of the letters.
    for folder, marker in GLYPH_DATA_CARTS.items():
        src = (SYSTEM_CARTS / (folder + ".moy") / "main.py").read_text(encoding="utf-8")
        assert marker in src, "%s lost %s" % (folder, marker)


def test_converted_carts_draw_no_hand_rolled_art():
    # The pass this ratchet records: the collectible/obstacle/goal art moved out of
    # main.py, so these carts no longer reach for a primitive where a tile belongs.
    for folder in ("moybyte.star_catcher", "moybyte.harpoon_pop"):
        src = (SYSTEM_CARTS / (folder + ".moy") / "main.py").read_text(encoding="utf-8")
        assert "spr(" in src, folder + " draws no sprites"


def test_converted_carts_load_their_sheet_and_run_headless(tmp_path):
    from runtime import host_app

    title_for = {"moybyte.star_catcher": "Star Catcher", "moybyte.harpoon_pop": "Harpoon Pop",
                 "moybyte.letter_blitz": "Letter Blitz", "moybyte.bench": "Bench",
                 "moybyte.bench_lua": "Bench Lua", "moybyte.tap_only_red": "Tap Only Red"}
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    for folder, tiles in CONVERTED_SHEETS.items():
        _open_cart(ws, title_for[folder])
        assert ws.screen == "desktop", folder            # started cleanly
        assert ws.cart_error is None, folder
        # the editor would load THIS sheet -> it must carry the painted tiles
        assert ws.sheet is not None and not ws.sheet.is_blank(), folder
        for n in tiles:
            assert ws.sheet.tile_image(n).pix.count(0) < 64, "%s tile %d blank" % (folder, n)
        _run(ws, 90)                                     # attract mode, no crash
        assert ws.cart_error is None, folder
        assert probe.drew_something(ws.run.canvas), folder
        ws.home.go_home()


# -- the wallpaper carts also moved to editable sprite tiles (#15/#18) --------
#
# Space Desktop (frog/robot pet) used to hardcode its character as an inline
# image() ASCII blob in main.py; now it keeps it in the cart's sprites.moygfx and draws with spr(<int tile id>, ...). These assert the
# sheet the editor loads is non-empty and the draw is a real sprite-tile draw.
import re  # noqa: E402

# Folder -> the sprite tile ids its sprites.moygfx must paint.
WALLPAPER_SHEETS = {
    "moybyte.space_desktop": (0, 1),    # frog / robot pet faces (copied from star_catcher, #18)
}


def test_wallpaper_carts_have_nonempty_sprite_sheets():
    from runtime.editors_sheet import SpriteSheet

    for folder, tiles in WALLPAPER_SHEETS.items():
        f = SYSTEM_CARTS / (folder + ".moy") / "sprites.moygfx"
        assert f.is_file(), folder + " is missing sprites.moygfx"
        sheet = SpriteSheet.from_hex(f.read_text(encoding="utf-8"))
        assert not sheet.is_blank(), folder + " sprite sheet is blank (editor shows nothing)"
        for n in tiles:
            pix = [sheet.tget(n, lx, ly) for ly in range(8) for lx in range(8)]
            assert any(pix), "%s tile %d is blank" % (folder, n)


def test_wallpaper_carts_draw_via_integer_sprite_tile():
    # The character is no longer an inline image(): main.py must spr() an integer
    # tile id (and not reference the old image()/FROG/ROBOT/FISH blobs).
    for folder in WALLPAPER_SHEETS:
        src = (SYSTEM_CARTS / (folder + ".moy") / "main.py").read_text(encoding="utf-8")
        assert "image(" not in src, folder + " still builds an inline image()"
        # at least one spr() call whose first arg is an int literal or the `pet` var
        assert re.search(r"spr\(\s*(?:\d+|pet)\b", src), folder + " has no spr(<int tile>, ...)"


def test_wallpaper_carts_load_their_sheet_and_run_headless(tmp_path):
    from runtime import host_app

    title_for = {"moybyte.space_desktop": "Space Desktop"}
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    for folder, tiles in WALLPAPER_SHEETS.items():
        _open_cart(ws, title_for[folder])
        assert ws.screen == "desktop", folder
        assert ws.cart_error is None, folder
        assert ws.sheet is not None and not ws.sheet.is_blank(), folder
        for n in tiles:
            assert ws.sheet.tile_image(n).pix.count(0) < 64, "%s tile %d blank" % (folder, n)
        _run(ws, 90)                                     # attract mode, no crash
        assert ws.cart_error is None, folder
        assert probe.drew_something(ws.run.canvas), folder
        ws.home.go_home()


def test_space_pet_picker_selects_a_sprite_tile(tmp_path):
    from runtime import host_app
    from ws_helpers import picker_tile, settings_box, tap_box

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Space Desktop")
    ws.text.open_menu()
    pet = [f for f in ws.cart["edit"] if f["key"] == "pet"][0]
    assert pet["display"] == "sprite-tiles"
    assert len(pet["choices"]) == 2
    tap_box(ws, picker_tile(ws, settings_box(ws, "pet/k"), 2, 1))   # the card takes the tile tapped
    assert ws.run.project.config["pet"] == 1
    ws.saves.apply()
    assert ws.cart_error is None
    assert ws.ns["pet"] == 1                             # the running cart uses the picked tile


# -- Harpoon Pop (#79 stage 1: single-player seed cart) -------------------

def test_harpoon_pop_opens_and_is_lively(tmp_path):
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Harpoon Pop")
    assert ws.screen == "desktop"                        # _start succeeded
    ws.run.project.config["autoplay"] = 1
    ws.saves.apply()
    snaps = set()
    for _ in range(150):
        ws.input.begin_frame()
        ws.frame(1 / 30)
        snaps.add(probe.pixel_sample(ws.run.canvas, 97))     # bubbles always move -> lively
    assert len(snaps) > 3, "Harpoon Pop is static in attract mode"


def _arena(tmp_path, size, x, y, vx=0.0, vy=0.0):
    """Harpoon Pop in play with one bubble of `size`, its middle at x, y:
    the console, the cart's `stage` and the one hunter."""
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Harpoon Pop")
    ns = ws.ns
    ns["stage"].mode = "play"
    _bubble(ws, size, x, y, vx, vy)
    return ws, ns["stage"], ns["stage"].hunters[0]


def _bubble(ws, size, x, y, vx=0.0, vy=0.0):
    """The room's bubbles replaced with that one."""
    ns = ws.ns
    for b in ns["world"].each("bubble"):
        ns["remove_actor"](b)
    ns["blow"](size, x, y, vx).vy = vy


def _step(ws, *held):
    for b in held:
        ws.input.set_held(b, True)
    ws.input.begin_frame()
    ws.frame(1 / 30)
    for b in held:
        ws.input.set_held(b, False)


def test_harpoon_pop_harpoon_pops_and_splits(tmp_path):
    # A harpoon fired under a size-2 bubble pops it (scores) and splits it into
    # two smaller (size-1) bubbles -- the core split mechanic.
    ws, st, hu = _arena(tmp_path, 2, 160.0, 120.0)
    hu.x = 160 - ws.ns["PW"] / 2                         # player directly under it
    _step(ws, "a")                                       # fire
    for _ in range(60):                                  # let the harpoon rise and hit
        _step(ws)
        if st.score > 0:
            break
    assert st.score == 15, "harpoon never popped the bubble"
    halves = list(ws.ns["world"].each("bubble"))
    assert [b.tag for b in halves] == ["bubble1", "bubble1"], "it splits into two, one size smaller"
    assert halves[0].vx == -halves[1].vx != 0, "one each way"


def test_harpoon_pop_smallest_bubble_pops_outright(tmp_path):
    ws, st, hu = _arena(tmp_path, 0, 160.0, 120.0)
    hu.x = 160 - ws.ns["PW"] / 2
    _step(ws, "a")
    for _ in range(60):
        _step(ws)
        if st.mode == "clear":
            break
    assert st.score == 30 and st.mode == "clear", "the smallest bubble must vanish, not split"


def test_harpoon_pop_contact_costs_a_life(tmp_path):
    ws, st, hu = _arena(tmp_path, 1, 160.0, 120.0)
    over = (hu.x + ws.ns["PW"] / 2, hu.y + 2)
    _bubble(ws, 1, *over)
    _step(ws)
    assert hu.lives == 2 and hu.down and hu.hidden, "touching a bubble must cost a life"
    _step(ws)
    for _ in range(30):
        _step(ws)
        assert hu.lives == 2, "one touch, one life"
    assert not hu.down and hu.safe > 0

    # While he blinks a bubble costs nothing, and he walks out of it.
    _bubble(ws, 1, *over)
    x = hu.x
    _step(ws, "left")
    assert hu.lives == 2 and hu.x < x

    # Losing the last life stays on Game Over past the 1.6s countdown instead
    # of falling through into empty bouncing bubbles, and A restarts cleanly.
    hu.lives = 1
    hu.safe = 0.0
    _bubble(ws, 1, hu.x + ws.ns["PW"] / 2, hu.y + 2)
    _step(ws)
    assert st.mode == "over"
    for _ in range(90):
        _step(ws)
    assert st.mode == "over", "Game Over must stay up until a button is pressed"
    _step(ws, "a")
    assert st.mode == "title"


def test_harpoon_pop_high_score_persists(tmp_path):
    # The best score rides pmem(0), so it survives a restart of the cart.
    ws, st, hu = _arena(tmp_path, 0, 160.0, 120.0)     # pop one -> scores -> new best
    hu.x = 160 - ws.ns["PW"] / 2
    _step(ws, "a")
    for _ in range(60):
        _step(ws)
        if st.score > 0:
            break
    assert st.score > 0
    assert st.best == st.score
    assert ws.ns["pmem"](0) == st.best, "best score must be written to pmem"


def test_harpoon_pop_s_menu_is_a_page_over_the_title(tmp_path):
    """A opens the player pick over the title card, B comes back to it, and
    SINGLE PLAYER starts the game; nothing moves until then."""
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Harpoon Pop")
    st, page = ws.ns["stage"], ws.run.player.game_ui
    where = [(b.x, b.y) for b in ws.ns["world"].each("bubble")]
    _step(ws)
    assert st.mode == "title" and not page.pausing()
    _step(ws, "a")
    _step(ws)
    assert page.pausing()
    _step(ws, "b")
    _step(ws)
    assert not page.pausing() and st.mode == "title"
    _step(ws, "a")
    _step(ws)
    assert [(b.x, b.y) for b in ws.ns["world"].each("bubble")] == where
    _step(ws, "a")
    for _ in range(3):
        _step(ws)
    assert not page.pausing() and st.mode == "play"
    assert [(b.x, b.y) for b in ws.ns["world"].each("bubble")] != where


def test_harpoon_pop_s_menu_blips_and_lights_the_line_you_are_on(tmp_path):
    """Up and down in the menu make a sound each, and the line they are on is
    lit whatever was last used, a finger too; the menu opens on the first."""
    import ui_draw
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Harpoon Pop")
    was = ui_draw.input_kind()
    heard = []
    ws.ns["sfx"] = lambda n, *_a: heard.append(n)

    def lit():
        cv = ws.run.canvas              # the bar's blue at the left end of either line
        at = [bytes(cv._buf[(y * cv.w + 70) * 2:(y * cv.w + 70) * 2 + 2]) for y in (137, 159)]
        assert at[0] != at[1]
        return at.index(max(at))
    try:
        for kind in ("keys", "touch"):
            ui_draw.input_kind(kind)
            _step(ws)
            _step(ws, "a")
            _step(ws)
            _step(ws)
            assert lit() == 0 and heard == [0]
            for key, line in (("down", 1), ("up", 0), ("down", 1)):
                _step(ws, key)
                _step(ws)
                assert lit() == line
            assert heard == [0] * 4
            _step(ws, "b")
            _step(ws)
            assert ws.ns["stage"].mode == "title"
            del heard[:]
    finally:
        ui_draw.input_kind(was)


def test_harpoon_pop_runs_long_without_error(tmp_path):
    # A plain endurance smoke: 300+ frames in attract mode (spawns, splits,
    # bounces, level clears all fire) with no cart crash.
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Harpoon Pop")
    ws.run.project.config["autoplay"] = 1
    ws.saves.apply()
    for _ in range(360):
        ws.input.begin_frame()
        ws.frame(1 / 30)
    assert ws.cart_error is None, "Harpoon Pop crashed during a long run"


def test_harpoon_pop_is_deterministic_from_a_seed(tmp_path):
    # The #65/#7 lockstep contract this cart exists to prove out: two runs
    # seeded the same way must reach BIT-IDENTICAL state. The cart's own
    # randomness is 100% behind rnd(), which the host wires straight to
    # Python's random module (see host_app.make_api), so seeding that module
    # before each run pins the whole simulation -- spawn positions, split
    # directions, bounce timing, everything the attract-mode autopilot then
    # reacts to deterministically.
    import random

    from runtime import host_app

    def _play(tag, frames=300):
        random.seed(12345)
        ws = host_app.build_workstation(str(tmp_path / ("carts_" + tag)))
        _open_cart(ws, "Harpoon Pop")
        ws.run.project.config["autoplay"] = 1
        ws.saves.apply()
        for _ in range(frames):
            ws.input.begin_frame()
            ws.frame(1 / 60)                    # a tick each, however slow the host
        st = ws.ns["stage"]
        bubbles = tuple((b.x, b.y, b.vx, b.vy, b.tag) for b in ws.ns["world"].each("bubble"))
        hunters = tuple((hu.x, hu.lives, hu.safe, hu.down) for hu in st.hunters)
        return (hunters, st.score, st.level, bubbles)

    a = _play("a")
    b = _play("b")
    assert a == b, "same seed must replay to identical state (the stage-3 lockstep contract)"
