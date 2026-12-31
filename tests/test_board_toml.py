"""`board.toml` -- the board declaration, and the reader that has to be trusted.

#161 Phase 3 moved each board's staged module list out of its `build.sh` and
into a declarative file, as a DENYLIST with the reason beside every denial.
`tests/test_staging_closure.py` consumes that file to decide what a fresh build
freezes; this one checks the file and its reader are worth consuming.

THE READER. `tools/board_config.py` parses TOML itself instead of importing
one. That is a real decision with a real cost, so it is tested rather than
asserted: `requires-python` is >=3.10, `tomllib` landed in 3.11, `tomli` is not
a declared dependency of this project, and `build.sh` may be running on nothing
but the system `python3` (BUILD_PYTHON falls back to it when there is no venv).
A third-party import in the build path would mean a board that cannot be built
without `make setup`. So the parser is stdlib, and the test below runs the REAL
implementation beside it on the actual board files -- an independent parser
being the only thing that can tell "my subset is right" from "my subset agrees
with itself". pytest depends on `tomli` below 3.11, so this check runs in CI
rather than being skipped where it matters.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools import board_config

ROOT = Path(__file__).resolve().parent.parent
TDECK = ROOT / "firmware" / "lilygo_t_deck_plus_mainline"
P4 = ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b"
GUITION = ROOT / "firmware" / "guition_jc3248w535"
# The HEADLESS fourth target (#41), a build target since 2026-08-29. It is in
# BOARDS because every check in this file is about the DECLARATION and its
# reader -- the parser agreeing with a real TOML implementation, build.sh
# obeying board.toml instead of restating it, the flash facts being shaped like
# flash facts -- and none of that cares whether a board has a screen. The two
# tests that do care about a console say so where they narrow.
ZERO = ROOT / "firmware" / "seeed_xiao_esp32s3_zero"
C3_ZERO = ROOT / "firmware" / "esp32c3_zero"
GUITION_P4 = ROOT / "firmware" / "guition_jc8012p4a1c"
ELECROW_P4 = ROOT / "firmware" / "elecrow_crowpanel_p4_10_1"
BOARDS = {"tdeck": TDECK, "p4": P4, "guition-s3": GUITION, "zero": ZERO,
          "guition-p4": GUITION_P4, "c3-zero": C3_ZERO,
          "elecrow-p4": ELECROW_P4}

try:                                    # 3.11+
    import tomllib as _real_toml
except ImportError:                     # pytest's own dep below 3.11
    try:
        import tomli as _real_toml
    except ImportError:
        _real_toml = None


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_the_stdlib_parser_agrees_with_a_real_toml_implementation(board):
    if _real_toml is None:
        pytest.skip("no tomllib/tomli available to check against")
    text = (BOARDS[board] / "board.toml").read_text(encoding="utf-8")
    assert board_config.loads(text) == _real_toml.loads(text)


def test_the_parser_handles_the_shapes_the_board_files_use():
    """A direct exercise of the subset, so a regression names itself instead of
    surfacing as "the board stages the wrong modules"."""
    cfg = board_config.loads('''
# a comment
[a]
s = "plain"
esc = "a\\"b\\nc"
n = 3
yes = true
arr = ["x", "y"]
multi = [
  "p",     # trailing comma + comment inside an array
  "q",
]
long = """
first
second"""

[a.b]
deep = "yes"

[[a.items]]
k = "1"

[[a.items]]
k = "2"
''')
    assert cfg["a"]["s"] == "plain"
    assert cfg["a"]["esc"] == 'a"b\nc'
    assert cfg["a"]["n"] == 3 and cfg["a"]["yes"] is True
    assert cfg["a"]["arr"] == ["x", "y"] and cfg["a"]["multi"] == ["p", "q"]
    assert cfg["a"]["long"] == "first\nsecond"       # one leading NL trimmed
    assert cfg["a"]["b"]["deep"] == "yes"
    assert [i["k"] for i in cfg["a"]["items"]] == ["1", "2"]


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_build_sh_reads_the_declaration_instead_of_restating_it(board):
    """The declaration is only true if the build obeys it.

    Both halves matter: build.sh must CALL the stager, and it must no longer
    carry a hand-written list of shared modules beside it -- a build that does
    both would drift, silently, in the direction of whichever one a person
    remembered to edit.
    """
    sh = (BOARDS[board] / "build.sh").read_text(encoding="utf-8")
    assert "tools/board_config.py" in sh and "stage" in sh, (
        "%s/build.sh no longer stages via the board declaration" % board)
    stale = [line for line in sh.splitlines()
             if "${REPO_ROOT}/runtime/" in line and line.strip().startswith("cp ")]
    assert not stale, (
        "%s/build.sh hand-copies runtime modules again: %s" % (board, stale))


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_stage_produces_the_declared_set_and_prunes_strays(tmp_path, board):
    """The stager, end to end, against a throwaway `modules/`.

    The prune half is the one worth exercising: the frozen manifest freezes the
    whole modules/ DIRECTORY rather than the list build.sh copied, and that
    directory is gitignored and never cleaned -- so before this landed, a module
    that stopped being staged kept being frozen forever on every tree that had
    built before. It was not theoretical: `canvas.py`, `palette.py` and (on the
    P4) `moy_lua_glue.py` were all still sitting in `modules/`, and therefore
    still in the image, well after the last build that produced them.
    """
    src = BOARDS[board]
    work = tmp_path / src.name
    work.mkdir()
    shutil.copy(src / "board.toml", work / "board.toml")
    dest = work / "modules"
    dest.mkdir()
    # The `keep` names are the board's OWN, so this reads the declaration
    # rather than assuming one -- a hard-coded name here would assert "the
    # prune ate a generated file" about a file some board never produces.
    # (Every board generates a `carts_data.py` since 2026-08-30, but they are
    # not the same file: the console boards' is the plain roster and the
    # Zero's is the packed one -- tests/test_seed_pack.py owns that half.)
    keep = board_config.load(src).get("modules", {}).get("keep", [])
    assert keep, "%s declares no generated files to keep" % board
    generated = keep[0]
    (dest / "palette.py").write_text("# a stray from an older build\n")
    (dest / generated).write_text("# generated by the build\n")
    (dest / "moy_runtime.py").write_text("# board-authored, TRACKED\n")
    subprocess.run(["git", "init", "-q"], cwd=work, check=True)
    subprocess.run(["git", "add", "modules/moy_runtime.py"], cwd=work, check=True)

    wanted, removed = board_config.stage(work, ROOT, quiet=True)

    assert "palette.py" in removed, "the stale stray survived the prune"
    assert (dest / generated).exists(), "prune ate a generated file"
    assert (dest / "moy_runtime.py").exists(), (
        "prune ate a TRACKED board-authored module -- the one outcome that "
        "must be impossible, since modules/ holds the board's own sources too")
    headless = board_config.load(src)["board"]["tier"] == "headless"
    if not headless:
        # The console tier: every board that HAS a console stages it, and stages
        # the font under the name device_canvas imports. The Zeros stage neither
        # -- they have no console at all -- which their own rows below pin instead.
        assert (dest / "console.py").exists() and (dest / "moy_font.py").exists()
    assert not (dest / "font.py").exists(), "font.py must stage RENAMED only"
    if board in ("tdeck", "guition-s3") or headless:
        assert not (dest / "wm_windowed.py").exists()      # no desktop to window
    else:
        assert (dest / "wm_windowed.py").exists()          # the two P4 desks
    values = dest / board_config.BOARD_VALUES
    assert values.read_text() == board_config.board_values_module(src)
    on_disk = {p.name for p in dest.glob("*.py")} - {generated, "moy_runtime.py",
                                                      board_config.BOARD_VALUES}
    assert on_disk == set(wanted)


def test_the_p4_stages_the_windowed_tier_and_the_s3_does_not():
    """The one real difference between the two boards' shared module sets.

    Stated here as well as in `test_staging_closure.py` because this is the
    claim `docs/surface_model_v1.md` L6 rests on: `wm.py` and `console.py` are
    frozen verbatim on the S3, so the windowed WM must not be reachable there
    at all. (The surface table it signals is the kernel's, native/moy_glass,
    since §15.)
    """
    tdeck = set(board_config.staged_modules(TDECK, ROOT))
    p4 = set(board_config.staged_modules(P4, ROOT))
    guition = set(board_config.staged_modules(GUITION, ROOT))
    assert "wm_windowed.py" in p4
    assert "wm_windowed.py" not in tdeck | guition
    assert "surface.py" not in tdeck | guition | p4


def test_the_board_identity_matches_the_ota_stamp():
    """#161's actual thesis, in miniature: the same fact in two files.

    An OTA payload is an app-partition image, so the board is inside the signed
    manifest and a board handed the other one writes a valid image that cannot
    boot. `[board].ota` is that identity; it must agree with what the firmware
    actually stamps -- the P4's build.sh writes it into `_ota_build.py`, and the
    T-Deck's comes from `moy_ota.BOARD`'s default.
    """
    # The stamp is ONE implementation in the shared build lib (2026-08-17):
    # moybyte_ota_identity writes BOARD="${board_id}" into _ota_build.py, and
    # each build.sh passes its [board].ota as that argument -- so the pin is
    # the call site, plus the lib actually stamping what it is handed.
    lib = (ROOT / "tools" / "esp32_build_lib.sh").read_text(encoding="utf-8")
    assert 'BOARD = "${board_id}"' in lib

    p4_sh = (P4 / "build.sh").read_text(encoding="utf-8")
    p4_id = board_config.load(P4)["board"]["ota"]
    assert "moybyte_board_variant %s\n" % p4_id in p4_sh
    assert 'moybyte_ota_identity "${BOARD_ID}" ' in p4_sh

    tdeck_sh = (TDECK / "build.sh").read_text(encoding="utf-8")
    tdeck_id = board_config.load(TDECK)["board"]["ota"]
    assert "moybyte_ota_identity %s " % tdeck_id in tdeck_sh
    assert p4_id != tdeck_id

    guition_sh = (GUITION / "build.sh").read_text(encoding="utf-8")
    guition_id = board_config.load(GUITION)["board"]["ota"]
    assert "moybyte_ota_identity %s " % guition_id in guition_sh
    assert guition_id not in (p4_id, tdeck_id)

    # ...and moy_ota.py's own BOARD default (what runs when the generated
    # _ota_build.py is missing) agrees with the T-Deck's id -- read from the
    # TRACKED device/ source, not a gitignored staged copy.
    ota = (ROOT / "device" / "moy_ota.py").read_text(encoding="utf-8")
    assert 'BOARD = "%s"' % tdeck_id in ota


def test_the_panel_diagonal_is_declared_once_and_reaches_the_console():
    """The #203 tap-target floor's one input: `[panel].diagonal_in`, which
    the staging hands the runtime as `board_values.PANEL_DIAGONAL_IN`
    (test_board_values_carry_what_board_toml_says) and the boot path hands
    the Workstation.

    Declaring a diagonal is the OPT-IN, so the silences are asserted too --
    each is a decision recorded in `chrome.chrome_scale_floor`'s docstring, and
    a board that grows a `[panel]` block should be a red test read by a human
    rather than a chrome scale that doubled on somebody's glass."""
    from runtime.chrome import chrome_scale_floor

    declared = {b: board_config.load(d).get("panel", {}).get("diagonal_in")
                for b, d in BOARDS.items()}
    assert {b for b, v in declared.items() if v} == {
        "guition-s3", "guition-p4", "p4", "elecrow-p4"}, (
        "the set of boards opting in to the chrome tap-target floor changed: "
        "%s. Read chrome_scale_floor's docstring before updating this."
        % sorted(b for b, v in declared.items() if v))

    # ...and each number does the job it was declared for: the handheld's
    # glass floors its chrome a size above its font; the desks' glass makes
    # them desks, whose 32px icons need no floor (layout_base.class_of).
    for name, board_dir, glass, floor in (
            ("guition-s3", GUITION, (320, 480), 2),
            ("guition-p4", GUITION_P4, (1280, 800), 1),
            ("p4", P4, (1024, 600), 1),
            ("elecrow-p4", ELECROW_P4, (1024, 600), 1)):
        diag = declared[name]
        runtime_py = (board_dir / "modules" / "moy_runtime.py").read_text(
            encoding="utf-8")
        assert "panel_diagonal_in=PANEL_DIAGONAL_IN" in runtime_py, name
        assert chrome_scale_floor(glass[0], glass[1], diag) == floor, name

    # The T-Deck's silence is the one that was ARGUED (2026-09-06): the owner
    # asked for the floor there, it was built and rendered, and it was declined
    # because at 320px wide cs 2 leaves the bar's lent zone too narrow for the
    # Editor's tab ladder. Its glass floors at 2 like everything else, so the
    # arithmetic cannot be what stops a later re-declaration -- this can.
    assert declared["tdeck"] is None
    assert chrome_scale_floor(320, 240, 2.8) == 2
    tdeck_toml = (TDECK / "board.toml").read_text(encoding="utf-8")
    assert "NO [panel] BLOCK, AND THAT IS A DECISION" in tdeck_toml


def test_a_battery_divider_is_declared_once_and_reaches_the_gauge():
    """A cell behind a divider (device/battery.py's `Battery`): the board's
    `battery` row holds its pin, divider and charger's hold, which the
    staging hands the runtime as BATTERY_* for the one gauge. A board whose
    row names no pin (the CoreS3's power manager) constructs none of it."""
    dividers = {}
    for decl in ALL_DECLS:
        v = board_config.board_values(decl.parent)
        rt = decl.parent / "modules" / "moy_runtime.py"
        runtime_py = rt.read_text(encoding="utf-8") if rt.exists() else ""
        if v["BATTERY_ADC"] is None:
            assert not re.search(r"\bBattery\(", runtime_py), decl.parent.name
            continue
        dividers[v["BOARD"]] = (v["BATTERY_ADC"], v["BATTERY_RATIO"], v["BATTERY_HOLD_MV"])
        hold = "" if v["BATTERY_HOLD_MV"] is None else ", hold_mv=BATTERY_HOLD_MV"
        assert "Battery(BATTERY_ADC, BATTERY_RATIO%s)" % hold in runtime_py, decl.parent.name
    assert dividers == {"tdeck": (4, 2, None), "p4": (20, 3, 4150)}


def test_board_values_carry_what_board_toml_says(tmp_path):
    """board_values.py, which the staging writes beside every board's modules,
    carries board.toml's constants, every name on every board and None where
    the board names none; and no board's own module restates one of them: a
    board's runtime imports what it reads from board_values."""
    import ast
    names = None
    for decl in ALL_DECLS:
        board_dir = decl.parent
        cfg = board_config.load(board_dir)
        ns = {}
        exec(board_config.board_values_module(board_dir), ns)
        got = {k: v for k, v in ns.items() if k.isupper()}
        names = names or set(got)
        assert set(got) == names, board_dir.name
        panel, canvas = cfg.get("panel", {}), cfg.get("canvas", {})
        bat = [r for r in cfg.get("hardware", {}).get("resource", [])
               if r.get("name") == "battery" and r.get("api") == "battery"
               and isinstance(r.get("pins"), dict)]
        bat = bat[0] if bat else {}
        assert got == {
            "BOARD": cfg["board"].get("ota"),
            "PANEL_DIAGONAL_IN": panel.get("diagonal_in"),
            "LAYER_SHIFT_COST": canvas.get("layer_shift_cost"),
            "SLIDE_MS": canvas.get("slide_ms"),
            "PAGE_SLIDE": canvas.get("page_slide"),
            "BATTERY_ADC": bat.get("pins", {}).get("adc"),
            "BATTERY_RATIO": bat.get("ratio"),
            "BATTERY_HOLD_MV": bat.get("hold_mv"),
            "DESK_GLASS": (board_config.glass(board_dir.parent / panel["desk_glass"])
                           if "desk_glass" in panel else None),
            "TOUCH_GLASS": (board_config.glass(board_dir.parent / panel["touch_glass"])
                            if "touch_glass" in panel else None),
        }, board_dir.name
        mod = board_dir / "modules" / "moy_runtime.py"
        if mod.exists():
            tree = ast.parse(mod.read_text(encoding="utf-8"))
            for node in tree.body:
                for t in (node.targets if isinstance(node, ast.Assign) else []):
                    assert getattr(t, "id", None) not in names, (
                        "%s restates %s, which board.toml states" % (mod, t.id))
            used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} & names
            imported = {a.asname or a.name for n in ast.walk(tree)
                        if isinstance(n, ast.ImportFrom) and n.module == "board_values"
                        for a in n.names}
            assert used <= imported, (mod, used - imported)
    d = tmp_path / "b"
    d.mkdir()
    (d / "board.toml").write_text('[board]\nota = "x"\n[canvas]\nslide = 180\n')
    with pytest.raises(ValueError):
        board_config.board_values(d)


def test_every_desk_states_its_lua_floor_and_the_spine_sets_it(tmp_path):
    """The Lua heap's internal-SRAM floor once the desk is up (#371 item 3) is
    board.toml's `[lua] desk_floor_kib` on every board that builds the desk
    (stages device/desktop_spine.py): a number measured per board, never one
    inherited by omission. It reaches moycore as MOYCORE_DESK_FLOOR_KIB
    (moycore's DESK_SRAM_FLOOR), the spine sets it, and no board runtime sets
    a floor of its own."""
    floors = {}
    for decl in ALL_DECLS:
        board_dir = decl.parent
        desk = "desktop_spine.py" in board_config.staged_modules(board_dir)
        got = dict(board_config.lua_defines(board_dir))
        if not desk:
            assert got == {}, board_dir.name
            continue
        assert "MOYCORE_DESK_FLOOR_KIB" in got, (
            "%s builds the desk and states no [lua] desk_floor_kib" % board_dir.name)
        floors[board_dir.name] = got["MOYCORE_DESK_FLOOR_KIB"]
        rt = board_dir / "modules" / "moy_runtime.py"
        if rt.exists():
            assert "set_sram_floor" not in rt.read_text(encoding="utf-8"), board_dir.name
    assert floors["lilygo_t_deck_plus_mainline"] == 24
    assert all(16 < kb <= 256 for kb in floors.values()), floors
    spine = (ROOT / "device" / "desktop_spine.py").read_text(encoding="utf-8")
    assert 'getattr(moycore, "DESK_SRAM_FLOOR", None)' in spine
    mod = (ROOT / "native" / "moycore" / "modmoycore.c").read_text(encoding="utf-8")
    assert "MP_ROM_INT(MOYCORE_DESK_FLOOR_KIB)" in mod
    d = tmp_path / "b"
    d.mkdir()
    (d / "board.toml").write_text('[board]\nota = "x"\n[lua]\nfloor = 24\n')
    with pytest.raises(ValueError):
        board_config.lua_defines(d)


# -- the [board] header, and where a declared key has a reader ----------------
#
# Every board.toml in the tree, the web runner's included: these two are about
# the DECLARATION itself, and the runner declares the same shapes.
ALL_DECLS = sorted((ROOT / "firmware").glob("*/board.toml"))

TIERS = ("handheld", "desktop", "headless", "browser")


def test_every_declaration_names_its_board_and_its_tier():
    """`[board]` is the header every other section is read under. `tier` is
    the word the module sets are argued from -- every `wm_windowed.py` denial
    in the tree points at `tier_why` -- so an unspelled or unexplained tier
    leaves those denials pointing at nothing."""
    assert len(ALL_DECLS) >= 6, "declaration discovery found %d" % len(ALL_DECLS)
    for toml in ALL_DECLS:
        cfg = board_config.load(toml.parent)["board"]
        assert cfg["name"] == toml.parent.name, (
            "%s: [board] name is the directory's, and the build prints it" % toml)
        assert cfg["tier"] in TIERS, (
            "%s: tier %r is not one of %s" % (toml, cfg.get("tier"), TIERS))
        assert len(cfg.get("tier_why", "").split()) >= 10, (
            "%s: tier_why must ARGUE the tier -- the denials cite it" % toml)


def test_strategy_is_declared_only_where_something_reads_it():
    """`strategy` is read in ONE place -- `board_config.shared_strategy`, over
    `[modules.shared]`. It sat under `[native.shared]`, `[native.p4]` and
    `[modules.device]` too, where an `allowlist` would have been obeyed by
    nothing and the build would have compiled everything anyway: a declaration
    that reads as a decision and is inert."""
    for toml in ALL_DECLS:
        cfg = board_config.load(toml.parent)
        for sect, body in sorted(_tables(cfg)):
            if "strategy" not in body:
                continue
            assert sect == "modules.shared", (
                "%s: [%s] declares strategy = %r, which no reader consumes"
                % (toml, sect, body["strategy"]))
            assert body["strategy"] in ("denylist", "allowlist"), toml
        assert (board_config.shared_strategy(toml.parent)
                == cfg["modules"]["shared"]["strategy"])


def _tables(cfg, prefix=""):
    """(dotted name, table) for every table in a parsed board.toml."""
    for key, val in cfg.items():
        if isinstance(val, dict):
            name = prefix + key
            yield name, val
            for sub in _tables(val, name + "."):
                yield sub


# -- the [native] declaration (#161: the C-module list is data too) -----------


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_native_denial_names_a_module_and_says_why(board):
    """The C twin of the shared denylist's contract: a denial with no reason is
    an allowlist wearing a costume, and a denial naming a module that does not
    exist is a decision about nothing (or a rename nobody followed)."""
    for name, entry in board_config.native_denials(BOARDS[board]).items():
        assert entry.get("why", "").strip(), (
            "%s denies native module %r without a why" % (board, name))
        assert (ROOT / "native" / name / "micropython.cmake").exists(), (
            "%s denies native module %r which does not exist under native/"
            % (board, name))


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_native_take_names_a_module_and_says_why(board):
    """A take is a written yes, held to a denial's standard: a module that
    exists, and a reason."""
    for name, entry in board_config.native_takes(BOARDS[board]).items():
        assert entry.get("why", "").strip(), (
            "%s takes native module %r without a why" % (board, name))
        assert (ROOT / "native" / name / "micropython.cmake").exists(), (
            "%s takes native module %r which does not exist under native/"
            % (board, name))
        assert name not in board_config.native_denials(BOARDS[board]), name


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_the_ssh_server_comes_with_its_face_and_the_face_with_its_shell(board):
    """SSH opens the stream face (native/moy_tty) and the face runs moy_sh's
    session: a board that takes one takes what it stands on."""
    staged = set(board_config.native_modules(BOARDS[board], ROOT))
    if "moy_ssh" in staged:
        assert "moy_tty" in staged, board
    if "moy_tty" in staged:
        assert "moy_sh" in staged, board


# -- THE VARIANT (tools/board_config.py): one board, two kinds of its chip -----


def test_a_variant_is_the_board_with_another_id_and_its_own_images(monkeypatch):
    """Nothing of the board moves but the id and the images' name, no other
    board notices, and without the variable there is only the first kind."""
    plain = board_config.load(P4)
    monkeypatch.setenv("MOYBYTE_VARIANT", "v3")
    v3 = board_config.load(P4)
    assert (v3["board"]["ota"], v3["flash"]["image"]) == ("p4_v3", "dist/p4_v3/moybyte_p4_v3.bin")
    assert board_config.headroom_floor(P4)[0] == "p4_v3"
    v3["board"]["ota"], v3["flash"]["image"] = plain["board"]["ota"], plain["flash"]["image"]
    assert v3 == plain
    assert board_config.load(GUITION)["board"]["ota"] == "guition_s3"
    monkeypatch.setenv("MOYBYTE_VARIANT", "nope")
    assert board_config.load(P4) == plain and board_config.variant(P4) is None


def test_every_variant_has_an_id_of_its_own_and_its_fragment():
    ids = [board_config.load(t.parent)["board"].get("ota") for t in ALL_DECLS]
    for toml in ALL_DECLS:
        for name, v in board_config.load(toml.parent).get("variant", {}).items():
            assert sorted(v) == sorted(board_config.VARIANT_KEYS), (toml, name)
            assert ids.count(v["ota"]) == 0, "%s is a board's own id" % v["ota"]
            ids.append(v["ota"])
            assert (ROOT / v["sdkconfig"]).is_file(), v["sdkconfig"]
            assert "moybyte_board_variant " in (toml.parent / "build.sh").read_text(), toml


def test_the_two_p4_kinds_name_ranges_that_never_meet():
    """What makes the bootloader, esptool and the site refuse the wrong
    image: each image's header carries its revision range, and the fragments
    choose it (ESP-IDF: below v3 up to v1.99, from v3 up to v3.99)."""
    frag = (ROOT / "native" / "p4" / "sdkconfig.v3").read_text()
    assert "\nCONFIG_ESP32P4_SELECTS_REV_LESS_V3=\n" in frag
    assert "\nCONFIG_ESP32P4_REV_MIN_301=y\n" in frag
    for toml in ALL_DECLS:
        if board_config.load(toml.parent)["board"].get("chip") == "esp32p4":
            own = next((toml.parent / "boards").glob("*/sdkconfig.board")).read_text()
            assert "\nCONFIG_ESP32P4_SELECTS_REV_LESS_V3=y\n" in own, toml


def test_a_p4_image_is_linked_for_the_largest_cache_and_sized_at_its_start():
    """native/moy_kernel/moy_l2.c is compiled where a v1.x board's fragment
    names 512 KB; a v3.x and the installer have no start of it, so each names
    the size it runs at."""
    big, right = "\nCONFIG_CACHE_L2_CACHE_512KB=y\n", "\nCONFIG_CACHE_L2_CACHE_256KB=y\n"
    for toml in ALL_DECLS:
        if board_config.load(toml.parent)["board"].get("chip") == "esp32p4":
            own = next((toml.parent / "boards").glob("*/sdkconfig.board")).read_text()
            assert big in own and right not in own, toml
    for path in ("native/p4/sdkconfig.v3", "native/moy_installer/app/sdkconfig.installer"):
        text = (ROOT / path).read_text()
        assert right in text and "\nCONFIG_CACHE_L2_CACHE_512KB=\n" in text, path
    cmake = (ROOT / "native" / "moy_kernel" / "micropython.cmake").read_text()
    for name in ("cache_hal_init", "soc_get_available_memory_regions"):
        assert "--wrap=" + name in cmake
        assert "__real_%s(" % name in (ROOT / "native" / "moy_kernel" / "moy_l2.c").read_text()


# The WebAssembly tier ships on every console board or on none
# (native/moy_wasm/README.md), so its engine is the one shared module
# whose default "yes" is not enough: every board file decides it in writing.
CONSOLE_BOARDS = ("tdeck", "p4", "guition-s3", "guition-p4", "elecrow-p4")


def test_a_zeros_floor_rings_before_its_slot_is_full():
    """The two boards whose slot is tight keep a floor above 0: with none, the
    XIAO's image grew to 2 KB short of its slot and every build passed."""
    for name in ("seeed_xiao_esp32s3_zero", "esp32c3_zero"):
        assert board_config.headroom_floor(ROOT / "firmware" / name)[1] > 0, name


def test_every_board_with_an_ota_slot_carries_its_headroom_floor():
    """Globbed, not BOARDS: a board added without a floor would otherwise
    build with no floor at all. The size guard is handed the value through
    `board_config.py headroom-floor`, which refuses a missing one."""
    found = {}
    for toml in sorted((ROOT / "firmware").glob("*/board.toml")):
        if not board_config.load(toml.parent).get("board", {}).get("ota"):
            continue
        ota, floor = board_config.headroom_floor(toml.parent)
        assert floor == 0 or floor >= 64 * 1024, (
            "%s: a floor of %d bytes guards nothing" % (ota, floor))
        found[ota] = floor
    assert set(found) >= {"tdeck", "p4", "guition_s3", "guition_p4",
                          "xiao_zero"}, sorted(found)


def test_a_board_without_a_floor_is_refused(tmp_path):
    (tmp_path / "board.toml").write_text(
        '[board]\nname = "x"\nota = "x"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="headroom_floor_kib"):
        board_config.headroom_floor(tmp_path)
    (tmp_path / "board.toml").write_text(
        '[board]\nota = "x"\n[image]\nheadroom_floor_kib = "512"\n',
        encoding="utf-8")
    with pytest.raises(ValueError, match="non-negative integer"):
        board_config.headroom_floor(tmp_path)
    (tmp_path / "board.toml").write_text(
        '[board]\nota = "x"\n[image]\nheadroom_floor_kib = -1\n',
        encoding="utf-8")
    with pytest.raises(ValueError, match="non-negative integer"):
        board_config.headroom_floor(tmp_path)
    (tmp_path / "board.toml").write_text(
        '[board]\nota = "x"\n[image]\nheadroom_floor_kib = 0\n',
        encoding="utf-8")
    assert board_config.headroom_floor(tmp_path) == ("x", 0)
    (tmp_path / "board.toml").write_text(
        '[board]\nota = "x"\n[image]\nheadroom_floor_kib = 512\n',
        encoding="utf-8")
    assert board_config.headroom_floor(tmp_path) == ("x", 512 * 1024)
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "board_config.py"),
                        "headroom-floor", str(tmp_path)],
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.split() == ["524288", "x"]


def test_the_build_hands_the_size_guard_the_boards_floor():
    lib = (ROOT / "tools" / "esp32_build_lib.sh").read_text(encoding="utf-8")
    collect = lib.partition("moybyte_build_and_collect() {")[2].partition("\n}")[0]
    assert "headroom-floor" in collect
    call = collect.partition("moybyte_app_size_guard")[2]
    assert '"${floor}" "${board_id}"' in call.split("echo", 1)[0]


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_board_decides_the_wasm_engine(board):
    takes = board_config.native_takes(BOARDS[board])
    denies = board_config.native_denials(BOARDS[board])
    assert "moy_wasm" in takes or "moy_wasm" in denies, (
        "%s/board.toml neither takes nor denies moy_wasm" % board)
    staged = "moy_wasm" in board_config.native_modules(BOARDS[board], ROOT)
    assert staged == (board in CONSOLE_BOARDS), (
        "%s: the wasm tier is on every console board or on none" % board)


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_board_decides_code_a_module_makes_and_the_consoles_take_it(board):
    """native/moy_exec, executable memory for a native module
    (native/moy_elf/README.md, Code a module makes), goes with the native
    tier's process model and a PSRAM to make code in: every console takes it
    and each Zero denies it with a why."""
    takes = board_config.native_takes(BOARDS[board])
    denies = board_config.native_denials(BOARDS[board])
    assert "moy_exec" in takes or "moy_exec" in denies, (
        "%s/board.toml neither takes nor denies moy_exec" % board)
    staged = "moy_exec" in board_config.native_modules(BOARDS[board], ROOT)
    assert staged == (board in CONSOLE_BOARDS), "%s: code a module makes is every console's" % board


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_board_decides_the_kernel_entry(board):
    """Taking native/moy_kernel hands app_main to the kernel
    (docs/history/kernel_spine_2026-10.md §8): every ESP32 board takes it, the Zero
    with a serial-only floor (docs/history/kernel_survival_2026-10.md section 6.5)."""
    takes = board_config.native_takes(BOARDS[board])
    denies = board_config.native_denials(BOARDS[board])
    assert "moy_kernel" in takes or "moy_kernel" in denies, (
        "%s/board.toml neither takes nor denies moy_kernel" % board)
    staged = "moy_kernel" in board_config.native_modules(BOARDS[board], ROOT)
    assert staged == (board in CONSOLE_BOARDS or "zero" in board), (
        "%s: the kernel is the entry on every ESP32 board" % board)


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_console_takes_the_player_and_the_zero_denies_it(board):
    """native/moy_play is the kernel's Player (native/moy_play/moy_play.h): every console takes it; the Zero, which runs no carts, denies it."""
    takes = board_config.native_takes(BOARDS[board])
    denies = board_config.native_denials(BOARDS[board])
    assert "moy_play" in takes or "moy_play" in denies, (
        "%s/board.toml neither takes nor denies moy_play" % board)
    staged = "moy_play" in board_config.native_modules(BOARDS[board], ROOT)
    assert staged == (board in CONSOLE_BOARDS), (
        "%s: the Player is on every console and only there" % board)


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_board_takes_the_app_abi(board):
    """native/moy_app is the app ABI's kernel half
    (docs/history/kernel_appabi_2026-10.md): every console takes it, and both
    Zeros for the apps' services they run (device/zero_svc.py, #256; the C3
    over moycore's services part, #320)."""
    takes = board_config.native_takes(BOARDS[board])
    denies = board_config.native_denials(BOARDS[board])
    assert "moy_app" in takes or "moy_app" in denies, (
        "%s/board.toml neither takes nor denies moy_app" % board)
    staged = "moy_app" in board_config.native_modules(BOARDS[board], ROOT)
    assert staged, "%s: the app ABI is on every board" % board


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_console_takes_the_toolkit_and_the_zero_denies_it(board):
    """native/moy_ui is the widget toolkit (docs/history/kernel_toolkit_2026-10.md):
    every console takes it; the Zero, which runs no apps, denies it."""
    takes = board_config.native_takes(BOARDS[board])
    denies = board_config.native_denials(BOARDS[board])
    assert "moy_ui" in takes or "moy_ui" in denies, (
        "%s/board.toml neither takes nor denies moy_ui" % board)
    staged = "moy_ui" in board_config.native_modules(BOARDS[board], ROOT)
    assert staged == (board in CONSOLE_BOARDS), (
        "%s: the toolkit is on every console and only there" % board)


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_image_links_the_native_spine_and_no_board_names_a_twin(board):
    """The spine is native on every image (docs/history/kernel_spine_2026-10.md): no
    board declares a twin hook for it, and no image freezes a Python spine
    (the twin is the suites' oracle, tests/spine_twin.py)."""
    assert "MOY_SPINE_IMPL" not in board_config.impls(BOARDS[board])
    assert "moy_spine.py" not in board_config.staged_modules(BOARDS[board], root=ROOT)
    assert "moy_spine.py" not in board_config.shared_sources(ROOT / "runtime")


def test_a_native_twin_the_board_names_is_py_or_c(tmp_path):
    (tmp_path / "board.toml").write_text(
        '[native]\n[native.impl]\nindex = "rust"\nwhy = "no"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="py or c"):
        board_config.impls(tmp_path)


def test_a_build_exports_a_boards_twin_and_the_environment_wins(tmp_path):
    """The lib exports the board's [native.impl] hooks before anything reads
    them, and a build that sets a hook itself keeps its own: a board naming
    the index's Python twin freezes runtime/carts/moy_index.py, and the
    environment's `c` takes it out again."""
    bd = tmp_path / "board"
    bd.mkdir()
    toml = (TDECK / "board.toml").read_text(encoding="utf-8")
    (bd / "board.toml").write_text(
        toml + '\n[native.impl]\nindex = "py"\nwhy = "the twin, for the test"\n',
        encoding="utf-8")

    def frozen(**env):
        script = (
            "set -euo pipefail\nsource tools/esp32_build_lib.sh\n"
            "BUILD_PYTHON='%s' REPO_ROOT='%s' SCRIPT_DIR='%s'\n"
            "moybyte_board_impls\n"
            "echo \"hook=${MOY_INDEX_IMPL:-}\"\n"
            "'%s' tools/board_config.py list '%s' | grep -c '^moy_index.py$' || true\n"
            % (sys.executable, ROOT, bd, sys.executable, bd))
        e = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), **env}
        out = subprocess.run(["bash", "-c", script], cwd=str(ROOT), env=e,
                             capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
        return out.stdout.split()
    assert frozen() == ["hook=py", "1"]                 # the board's twin, frozen
    assert frozen(MOY_INDEX_IMPL="c") == ["hook=c", "0"]


def test_a_module_both_taken_and_denied_is_refused(tmp_path):
    (tmp_path / "board.toml").write_text(
        '[native]\n[native.shared]\nsource = "native"\n'
        '[[native.shared.deny]]\nmodule = "moy_wasm"\nwhy = "no"\n'
        '[[native.shared.take]]\nmodule = "moy_wasm"\nwhy = "yes"\n',
        encoding="utf-8")
    with pytest.raises(ValueError):
        board_config.native_modules(tmp_path, ROOT)


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_build_sh_stages_native_via_the_declaration(board):
    """No hand-written native list in build.sh -- the same both-halves check
    as the Python side: the script must reach the stager (via the shared build
    lib's moybyte_stage_native, which runs `board_config.py stage-native`) and
    must not carry `cp` lines over the shared native/ tree beside it."""
    sh = (BOARDS[board] / "build.sh").read_text(encoding="utf-8")
    assert "moybyte_stage_native" in sh or "stage-native" in sh, (
        "%s/build.sh no longer stages native modules via board.toml" % board)
    lib = (ROOT / "tools" / "esp32_build_lib.sh").read_text(encoding="utf-8")
    assert "stage-native" in lib
    stale = [line for line in sh.splitlines()
             if "${REPO_ROOT}/native/" in line
             and line.strip().startswith("cp ")]
    assert not stale, (
        "%s/build.sh hand-copies shared native modules again: %s"
        % (board, stale))


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_stage_native_produces_the_declared_tree(tmp_path, board):
    """stage-native writes exactly the declared modules plus one generated
    cmake whose include list names each of them -- and a re-run DEMOLISHES a
    stray, because nothing in .staged/ is authored."""
    src = BOARDS[board]
    work = tmp_path / "board"
    work.mkdir()
    shutil.copyfile(src / "board.toml", work / "board.toml")
    mods = board_config.stage_native(work, ROOT, quiet=True)
    assert mods == board_config.native_modules(src, ROOT)
    staged = work / "native" / ".staged"
    dirs = sorted(p.name for p in staged.iterdir() if p.is_dir())
    assert dirs == mods
    cmake = (staged / "micropython.cmake").read_text(encoding="utf-8")
    for m in mods:
        assert "/%s/micropython.cmake" % m in cmake
    # The ELF is the same from every checkout (tools/repro_check.py).
    assert '"-ffile-prefix-map=${MOY_TREE}=." APPEND' in cmake
    assert '"-gno-column-info" APPEND' in cmake
    # The qstr scan sees the hardware defines the C compiles with, so a
    # module one gates (moy_net's `lora`) is scanned as it is built.
    for define, v in board_config.hw_defines(src):
        assert "list(APPEND MICROPY_CPP_DEF_EXTRA %s=%d)" % (define, v) in cmake
    # A stray from an older declaration must not survive the next stage.
    (staged / "moy_stray").mkdir()
    board_config.stage_native(work, ROOT, quiet=True)
    assert not (staged / "moy_stray").exists()


def test_a_generated_file_is_not_staged_with_its_old_timestamp(
        tmp_path, monkeypatch):
    """A removed web bundle shipped as the old blob. The desktop build leaves
    `moy_web_blob.gen.c` in `native/moy_web/` (here the empty table, written
    long ago); the stager copied it with its mtime, the generator found its text
    already right and left it, and ninja -- seeing a source older than the
    object a previous board build made from the full blob -- kept that object.
    The staged tree carries no generated file, so the generator writes a new
    one and it is newer than any object built before it."""
    import os
    import time
    from tools import gen_web_blob

    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setenv("MOYBYTE_REQUIRE_WEB_BUNDLE", "0")
    root = tmp_path / "root"
    shutil.copytree(ROOT / "native" / "moy_web", root / "native" / "moy_web")
    empty = tmp_path / "no_dist"
    empty.mkdir()
    source = root / "native" / "moy_web" / "moy_web_blob.gen.c"
    assert gen_web_blob.main(["--dist", str(empty), "--out", str(source),
                              "--quiet"]) == 0
    os.utime(source, (1, 1))

    work = tmp_path / "board"
    work.mkdir()
    (work / "board.toml").write_text('[native.shared]\nsource = "native"\n',
                                     encoding="utf-8")
    assert board_config.stage_native(work, root, quiet=True) == ["moy_web"]
    staged = work / "native" / ".staged" / "moy_web"
    assert (staged / "modmoy_web.c").exists()
    assert not (staged / "moy_web_blob.gen.c").exists(), \
        "a generated file was staged with the mtime it was last written at"

    object_built_at = time.time() - 100
    out = staged / "moy_web_blob.gen.c"
    assert gen_web_blob.main(["--dist", str(empty), "--out", str(out),
                              "--quiet"]) == 0
    assert out.stat().st_mtime > object_built_at, \
        "the generated file is older than the object built before it"


def test_the_p4_denies_exactly_its_missing_hardware():
    """The P4's denials: no banded flush at all -- its MIPI-DSI panel scans
    a PSRAM framebuffer continuously, so moy_flush's feeder + bounce slots
    would be dead code and dead SRAM, and no SPI panel for moy_lcd. Its ES8311 audio is moy_audio's (#82). Its card takes
    moy_sd (SDMMC slot 0 under the store's card volume). The T-Deck denies
    nothing. If this changes, it should be because a board's hardware story
    changed -- update board.toml first, this pin second."""
    assert sorted(board_config.native_denials(P4)) == ["moy_flush", "moy_lcd"]
    assert sorted(board_config.native_denials(TDECK)) == []
    # The Guition's denial is a bring-up staging decision (audio is a stage of
    # its own, docs/board_port_guide.md step 10), named in board.toml; its
    # card opens through moy_sd (the store's card volume). Update there first,
    # this pin second. The media service plays into that mix, and THE SHARES
    # give this board no MEDIA row, so it denies moy_media too. USB mass
    # storage is the P4s' and the T-Deck's (docs/os_2026-11/between_apps.md §2),
    # and the USB host the P4s' and the S3 handhelds' with a battery.
    assert sorted(board_config.native_denials(GUITION)) == ["moy_audio", "moy_lcd", "moy_media",
                                                             "moy_usb", "moy_usbdisk"]


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_board_decides_the_usb_host_and_the_drive_stands_on_it(board):
    """The USB host (native/moy_usb) is decided in writing on every board:
    on the P4s from the start, on the S3 handhelds with a battery for
    Settings' USB gamepad (owner, 2026-12-05). The drive's PHY is the host
    module's (moy_usb_phy.h), so a board with the drive takes the host."""
    takes = board_config.native_takes(BOARDS[board])
    denies = board_config.native_denials(BOARDS[board])
    assert "moy_usb" in takes or "moy_usb" in denies, (
        "%s/board.toml neither takes nor denies moy_usb" % board)
    staged = set(board_config.native_modules(BOARDS[board], ROOT))
    if "moy_usbdisk" in staged:
        assert "moy_usb" in staged, board
    if "moy_usb" in staged:
        assert "moy_input" in staged, board


@pytest.mark.parametrize("board", ("p4", "guition-p4", "elecrow-p4"))
def test_a_p4_with_the_usb_host_says_so_in_every_file(board):
    """A P4 that takes the host (native/moy_usb) serves the `usb` device API
    (a `class` row naming it) and builds the host's three ESP-IDF patches;
    one that denies it does neither. The Elecrow once took the module while
    its build.sh declined the patches as "not routed": its J16 carries the
    OTG port's data pair and takes 5 V without giving it, a port a powered
    adapter makes a host's, as on the T-Deck."""
    d = BOARDS[board]
    takes = "moy_usb" in board_config.native_modules(d, ROOT)
    apis = {a for r in board_config.hardware(d)[2] if r["class"] == "class"
            for a in r["api"]}
    assert ("usb" in apis) == takes, board
    build = (d / "build.sh").read_text(encoding="utf-8")
    for fn in ("moybyte_patch_p4_usb_fsls_only", "moybyte_patch_p4_usb_hcd_buffer_flash",
               "moybyte_patch_p4_usb_keep"):
        called = re.search(r"^%s(\s|$)" % fn, build, re.M) is not None
        assert called == takes, (board, fn)


# -- the [flash]/[monitor] declaration (#202 Phase A) -------------------------


def _table_has_otadata(board_dir):
    """True when the board's own partition table (its sdkconfig.board names
    the CSV) has an otadata row."""
    for frag in board_dir.glob("boards/*/sdkconfig.board"):
        m = re.search(r'^CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="([^"]+)"',
                      frag.read_text(), re.M)
        if m:
            rows = (frag.parent / m.group(1)).read_text().splitlines()
            return any(r.split(",")[0].strip() == "otadata" for r in rows)
    return True


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_flash_facts_are_declared_and_shaped(board):
    """Every board declares its cable-flash facts; tools/board_flash.py reads
    them and the Makefile targets are two lines. The shapes matter: offsets are
    hex strings an esptool command takes verbatim, the image path is
    repo-relative, and the otadata pair exists because skipping that erase on
    an OTA'd board makes a flash look like it did nothing. A board whose table
    has no otadata (the C3 Zero's one slot) declares no pair: there is nothing
    to erase."""
    cfg = board_config.load(BOARDS[board])
    fl = cfg.get("flash")
    assert fl, "%s has no [flash] section" % board
    for key in ("image", "offset", "baud"):
        assert key in fl, "%s [flash] lacks %s" % (board, key)
    int(str(fl["offset"]), 16)
    if _table_has_otadata(BOARDS[board]):
        for key in ("otadata_offset", "otadata_size"):
            assert key in fl, "%s [flash] lacks %s" % (board, key)
        int(str(fl["otadata_offset"]), 16)
        int(str(fl["otadata_size"]), 16)
    else:
        assert "otadata_offset" not in fl, "%s has no otadata to erase" % board
    assert not str(fl["image"]).startswith("/")
    assert fl.get("stub", 2) in (1, 2), "%s [flash] stub is 1 or 2" % board
    assert cfg.get("monitor", {}).get("baud"), "%s has no [monitor] baud" % board


def test_every_board_leaves_the_loader_by_hard_reset():
    """`after` is optional and means "hard_reset": an RTS pulse that boots the
    app and, on a USB-Serial/JTAG board, keeps the USB device. A watchdog
    reset re-enumerates the device while the board boots, and a port opened
    in that window wedged the XIAO's USB until a replug (its board.toml)."""
    for name in BOARDS:
        fl = board_config.load(BOARDS[name])["flash"]
        assert fl.get("after", "hard_reset") == "hard_reset", name


def test_board_flash_takes_the_after_from_the_declaration():
    """The reader half. A hardcoded --after is what this key replaced, so the
    literal must not come back: the only `hard_reset` left in the writer is the
    DEFAULT in the lookup."""
    src = (ROOT / "tools" / "board_flash.py").read_text()
    assert 'fl.get("after", "hard_reset")' in src
    assert '"--after", "hard_reset"' not in src


def test_each_board_erases_the_otadata_its_table_has():
    """The per-board fact this section exists for: otadata sat at 0x1d000 on
    one table and 0xd000 on another -- one transposed digit apart, and erasing
    the wrong one on the other board has already happened once by hand
    (2026-08-17, the day this became data). Each board's declaration is its
    own table's row."""
    seen = 0
    for toml in sorted((ROOT / "firmware").glob("*/board.toml")):
        fl = board_config.load(toml.parent).get("flash", {})
        if "otadata_offset" not in fl:
            continue
        name = board_config.sdkconfig_get(toml.parent, "CONFIG_PARTITION_TABLE_CUSTOM_FILENAME")
        csv = board_config.sdkconfig_path(toml.parent).parent / name
        rows = [[c.strip() for c in ln.split("#", 1)[0].split(",")]
                for ln in csv.read_text().splitlines()]
        ota = [r for r in rows if r[0] == "otadata"]
        assert ota, csv
        assert (int(fl["otadata_offset"], 0), int(fl["otadata_size"], 0)) == \
            (int(ota[0][3], 0), int(ota[0][4], 0)), toml
        seen += 1
    assert seen >= 2


def test_makefile_flashes_via_the_declaration():
    """Both halves, as ever: the canonical flash/monitor targets must CALL
    tools/board_flash.py, and must no longer restate any flash fact (a chip, a
    bare offset, a baud) beside the declaration."""
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert mk.count("tools/board_flash.py flash") >= 2
    assert mk.count("tools/board_flash.py monitor") >= 2
    # The canonical targets carry no inline esptool write_flash of their own --
    # the legacy lilygo variants (parts flash / full-erase / no-reset) keep
    # theirs and are the deliberate exceptions.
    for target in ("firmware-flash-tdeck-mainline:", "firmware-flash-p4:"):
        body = mk.split(target, 1)[1].split("\n\n", 1)[0]
        assert "write_flash" not in body, "%s restates flash facts" % target
        assert "board_flash.py" in body


def test_every_target_the_makefile_suggests_exists():
    """A hint that names a missing target is worse than no hint.

    `PORT is not set -- ... (try: make device-port)` shipped pointing at a
    target nobody had written, so the one message a person sees at exactly the
    moment they do not know the answer sent them to `No rule to make target`.
    Any `make <x>` this file offers has to be a real target.
    """
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    # Targets are the `name:` at the start of a line (skip the `.PHONY:` etc).
    defined = set(re.findall(r"^([a-zA-Z][\w.-]*):", mk, re.M))
    assert "device-port" in defined, "the PORT hint's target is missing"
    # Only what the Makefile SAYS to a person: the body of an `echo` and the
    # `## ` help text. Scanning all prose instead catches things like "what
    # make does", which is a sentence, not a suggestion.
    advice = " ".join(re.findall(r'echo "([^"]*)"', mk)
                      + re.findall(r"##\s*(.*)$", mk, re.M))
    suggested = set(re.findall(r"\bmake ([a-z][\w-]*)", advice))
    assert suggested, "no `make <target>` advice found -- the scan missed it"
    for name in suggested:
        assert name in defined, (
            "the Makefile tells people to run `make %s`, which is not a target"
            % name)


# -- [serial]: the cart-push transport, as data (tools/push_cart.py) ----------

# Every board with real silicon behind it -- the [serial] and sdkconfig checks
# below are about hardware facts and their store, which the headless Zero has
# exactly as much of as the others (it is the module STAGING checks that care
# whether a board has a console, and they use BOARDS above).
_DEVICE_BOARDS = {"tdeck": TDECK, "p4": P4, "guition-s3": GUITION,
                  "zero": ZERO, "guition-p4": GUITION_P4, "c3-zero": C3_ZERO,
                  "elecrow-p4": ELECROW_P4}


@pytest.mark.parametrize("board", sorted(_DEVICE_BOARDS))
def test_every_device_board_declares_its_serial_transport(board):
    """`tools/push_cart.py` refuses a board with no [serial] block rather than
    guessing, because both wrong guesses are silent: opening a USB-Serial/JTAG
    part with the lines LOW chip-resets it mid-write, and an over-long line on
    the P4's unflow-controlled UART is dropped as noise with no error."""
    ser = board_config.load(str(_DEVICE_BOARDS[board])).get("serial")
    assert ser, "%s/board.toml has no [serial] section" % board
    for key in ("dtr", "rts", "attach_only", "chunk"):
        assert key in ser, "%s [serial] is missing %r" % (board, key)
    assert isinstance(ser["chunk"], int) and ser["chunk"] > 0


def test_the_soc_usb_boards_are_attach_only_and_the_external_uart_is_not():
    """The line-state rule is INVERTED between the two part families, and each
    half was learned on glass. The S3 boards' USB-Serial/JTAG is ON the SoC, so
    a reset re-enumerates the device under an open handle (rst:0x15, 2026-08-17)
    -- attach, never pulse. The P4's CH343 is external, so an explicit reset is
    safe and dtr/rts LOW at open never glitches its auto-reset circuit.

    The Zero is the THIRD combination and not a mistake. It took the
    USB-Serial/JTAG promotion on 2026-08-30 (its mpconfigboard.h carries the
    evidence: on TinyUSB CDC there was no software path into the ROM loader at
    all), so it opens lines-HIGH like the console S3s -- but a reset is
    perfectly safe on it, because nothing there holds state a reset loses, so it
    is NOT attach_only. Lines-asserted is therefore not the tell for
    attach_only; the part behind them is.

    Worth keeping about the switch: the two line VALUES did not move, and their
    reason inverted. On CDC, DTR had to be asserted or the REPL was silent. On
    USB-Serial/JTAG, opening with both LOW is a chip reset and both HIGH
    attaches cleanly. Same `true`, opposite fact -- which is the argument for
    these being data with a comment rather than a habit.
    """
    for name in ("tdeck", "guition-s3"):
        ser = board_config.load(str(_DEVICE_BOARDS[name]))["serial"]
        assert ser["dtr"] is True and ser["rts"] is True, name
        assert ser["attach_only"] is True, name
    p4 = board_config.load(str(P4))["serial"]
    assert p4["dtr"] is False and p4["rts"] is False
    assert p4["attach_only"] is False
    zero = board_config.load(str(ZERO))["serial"]
    assert zero["dtr"] is True and zero["rts"] is True
    assert zero["attach_only"] is False
    assert zero["usb"] == "303a:1001", (
        "the Zero shows the S3's USB-Serial/JTAG id since 2026-08-30; 303a:4001 "
        "would mean its image went back to TinyUSB CDC, which takes the "
        "software route into the ROM loader with it")
    # ...and it now SHARES that id with the two console boards, which is the one
    # cost of the switch: `find_port` can no longer tell them apart by id alone,
    # and this board has no dev channel to answer an identity probe.
    assert zero["usb"] == board_config.load(
        str(_DEVICE_BOARDS["guition-s3"]))["serial"]["usb"]
    # The C3 Zero opens as the XIAO does: its USB-Serial/JTAG is on the chip.
    c3 = board_config.load(str(C3_ZERO))["serial"]
    assert c3["dtr"] is True and c3["rts"] is True
    assert c3["attach_only"] is False
    assert c3["usb"] == "303a:1001"


def test_the_p4s_chunk_and_window_fit_the_ring_its_build_gives_it():
    """The Waveshare P4's serial is a UART with no flow control, so a byte
    that arrives with the stdin ring full is dropped with no error: a `py`
    line and a `recv` window each have to fit the ring whole. The ring is the
    one tools/patch_stdin_ring.py gives this board's build -- on the stock 260
    bytes a chunk of 768 corrupted a push five times running (2026-08-19). A
    chunk's %r escaping can nearly double it, behind a ~40-byte prefix, and a
    ring holds one byte less than its size."""
    from tools import patch_stdin_ring
    build = (P4 / "build.sh").read_text(encoding="utf-8")
    assert re.search(r"^moybyte_patch_stdin_ring$", build, re.M), \
        "the P4 build no longer takes the stdin ring its [serial] is sized for"
    ser = board_config.load(str(P4))["serial"]
    holds = patch_stdin_ring.RING_BYTES - 1
    assert 2 * ser["chunk"] + 64 <= holds, (ser["chunk"], holds)
    assert ser["window"] <= holds, (ser["window"], holds)


def test_a_grown_stdin_ring_holds_a_window_and_never_meets_a_uart_isr():
    """MOY_SERIAL_RING_BYTES moves a board's stdin ring into PSRAM so the
    window the host sends on an ack lands while the store writes. It has to
    hold a whole window, fit the ring's 16-bit count, and stay off a console
    whose RX ISR runs with the cache off: the Waveshare P4's UART ISR is IRAM
    and fills the ring during a flash write, which is why its ring is in TCM."""
    found = {}
    for name, d in _DEVICE_BOARDS.items():
        for h in (d / "boards").glob("*/mpconfigboard.h"):
            m = re.search(r"^#define MOY_SERIAL_RING_BYTES\s+\((\d+)\)",
                          h.read_text(encoding="utf-8"), re.M)
            if m:
                found[name] = int(m.group(1))
    assert set(found) == {"tdeck", "guition-s3", "guition-p4"}, found
    for name, ring in found.items():
        ser = board_config.load(str(_DEVICE_BOARDS[name]))["serial"]
        assert 2 * ser["window"] <= ring <= 65535, (name, ring, ser["window"])
        build = (_DEVICE_BOARDS[name] / "build.sh").read_text(encoding="utf-8")
        assert not re.search(r"^moybyte_patch_stdin_ring$", build, re.M), name


def test_push_cart_holds_no_per_board_branch():
    """The board differences are DATA (#202 Phase A). The tool may name the
    board dirs in its BOARDS map; it may not branch on which board it is."""
    src = (ROOT / "tools" / "push_cart.py").read_text()
    for marker in ('== "p4"', "== 'p4'", '== "tdeck"', "== 'tdeck'",
                   '== "guition"', "== 'guition'"):
        assert marker not in src, "push_cart.py branches on the board: %s" % marker


def test_the_on_glass_suite_reads_the_declaration_instead_of_retyping_it():
    """The last hand-written copies of these facts (#206). The suite drives a
    real board, so it is hardware-gated and CI never runs it -- which is
    exactly why what is typed inside it rots unseen. The per-board suites
    each hand-wrote `dtr=True, rts=True` under a comment restating the
    measurement its board.toml already carries, and none read `attach_only`
    at all: the fact that stops a reset stranding the handle was data with no
    consumer. The one suite opens the board it is named, at the board dir
    its id resolves to, and types none of its `[serial]` block."""
    conftest = (ROOT / "tests" / "glass" / "conftest.py").read_text()
    assert "on_glass.session(glass.PORT, board_dir=glass.BOARD_DIR)" in conftest
    for f in sorted((ROOT / "tests" / "glass").rglob("*.py")) + [ROOT / "tests" / "on_glass.py"]:
        src = f.read_text()
        for typed in ("dtr=", "rts=", "chunk="):
            assert typed not in src, (
                "%s retypes a [serial] fact (%s) the board file states" % (f, typed))


def test_attach_only_is_a_fact_with_teeth():
    """Declaring it is not enough -- it has to REFUSE. `P4Board.reset()` pulses
    RTS, which on a SoC-USB board re-enumerates the device under the open handle
    and every read returns nothing forever, reading exactly like a dead board."""
    sys.path.insert(0, str(ROOT / "tools"))
    from p4_autotest import declared_serial
    for name in ("tdeck", "guition-s3"):
        assert declared_serial(_DEVICE_BOARDS[name])["attach_only"] is True
    assert declared_serial(P4)["attach_only"] is False
    src = (ROOT / "tools" / "p4_autotest.py").read_text()
    body = src.split("def reset(", 1)[1].split("\n    def ", 1)[0]
    assert "if self.attach_only:" in body and "raise" in body, (
        "P4Board.reset() no longer refuses a board that declares attach_only")


# -- the sdkconfig fragment, read as data --------------------------------------
#
# `boards/<BOARD>/sdkconfig.board` is the store of a board's decided IDF
# settings and STAYS the store (docs/board_ports_2026-08.md declines moving it
# into TOML); build.sh's stale-sdkconfig guard DERIVES its option list from it.
# These checks pin that derivation, not the facts -- a hand-typed subset is how
# a setting comes to silently no-op on a warm build dir.


@pytest.mark.parametrize("board", sorted(_DEVICE_BOARDS))
def test_build_sh_carries_no_hand_written_sdkconfig_list(board):
    """The both-halves check, same shape as the native/staging ones: the script
    must reach the shared guard, and must not name CONFIG_ options beside it."""
    sh = (_DEVICE_BOARDS[board] / "build.sh").read_text(encoding="utf-8")
    assert "moybyte_sdkconfig_guard" in sh, (
        "%s/build.sh no longer applies its sdkconfig fragment via the "
        "shared guard" % board)
    assert "moybyte_partition_and_sdkconfig_guard" not in sh
    stale = [ln.strip() for ln in sh.splitlines() if "'CONFIG_" in ln]
    assert not stale, (
        "%s/build.sh spells out sdkconfig options again -- they belong in "
        "boards/*/sdkconfig.board, which the guard reads: %s" % (board, stale))


@pytest.mark.parametrize("board", sorted(_DEVICE_BOARDS))
def test_the_guard_checks_what_the_fragment_decided(board):
    """Every positive assignment in the fragment reaches the guard's list, and
    the required list is exactly the non-disabling half."""
    d = _DEVICE_BOARDS[board]
    settings = board_config.sdkconfig_settings(d)
    required = board_config.sdkconfig_required(d)
    assert settings, "%s: no settings parsed out of sdkconfig.board" % board
    assert ([s.assignment for s in required]
            == [s.assignment for s in settings if not s.disables])
    assert all(s.assignment.startswith(s.option + "=") for s in required)
    # A generated sdkconfig never carries a bare `CONFIG_X=` line -- and it
    # renders `=n` as `# CONFIG_X is not set` -- so a disable in the required
    # list would demand a line no build can have. The `=n` case is not
    # hypothetical: CONFIG_BT_HCI_LOG_DEBUG_EN=n rode the required list for a
    # day and failed every CI p4 build while local builds only warned.
    assert not any(a.endswith("=") or a.endswith("=n")
                   for a in (s.assignment for s in required))


def test_an_equals_n_disable_never_reaches_the_required_list():
    """The exact 2026-08-25 CI failure, pinned: the P4 fragment spells one
    disable `CONFIG_BT_HCI_LOG_DEBUG_EN=n` (the idiomatic Kconfig form), the
    generated config renders it `# ... is not set`, and a guard that greps for
    the literal `=n` line reports it inert forever."""
    d = _DEVICE_BOARDS["p4"]
    settings = {s.option: s for s in board_config.sdkconfig_settings(d)}
    # Asserted, never skipped: the option going away is the one event that
    # would leave this pin passing while covering nothing.
    s = settings["CONFIG_BT_HCI_LOG_DEBUG_EN"]
    assert s.disables, "=n is a disable spelling"
    assert s.assignment not in [
        q.assignment for q in board_config.sdkconfig_required(d)]


@pytest.mark.parametrize("board", sorted(_DEVICE_BOARDS))
def test_every_decided_setting_carries_its_prose(board):
    """The `why` beside a value is what the build prints when ESP-IDF refuses
    the setting, so a value with no prose is a value nobody can review. Same
    contract as a board.toml denial with no reason."""
    for s in board_config.sdkconfig_settings(_DEVICE_BOARDS[board]):
        assert s.why.strip(), (
            "%s sets %s at sdkconfig.board:%d with no comment block above it"
            % (board, s.option, s.line))


def test_last_assignment_wins():
    """Both S3 fragments set FLASHFREQ_80M=y as the board fact up top and turn
    it off again in the 120MHz MSPI block. A guard reading the FIRST would
    demand a line the build must not have, and would delete the generated
    sdkconfig on every single build."""
    for name in ("tdeck", "guition-s3"):
        settings = {s.option: s for s in
                    board_config.sdkconfig_settings(_DEVICE_BOARDS[name])}
        assert settings["CONFIG_ESPTOOLPY_FLASHFREQ_80M"].disables, name
        assert settings["CONFIG_ESPTOOLPY_FLASHFREQ_120M"].value == "y", name
        assert "CONFIG_ESPTOOLPY_FLASHFREQ_80M=y" not in [
            s.assignment for s in board_config.sdkconfig_required(
                _DEVICE_BOARDS[name])], name


@pytest.mark.parametrize("board", sorted(_DEVICE_BOARDS))
def test_the_partition_table_is_named_once(board):
    """The CSV filename lives in the one setting that has to state it, and the
    build reads it back out (the guard exports BOARD_PARTITION_CSV)."""
    d = _DEVICE_BOARDS[board]
    csv = board_config.sdkconfig_get(d, "CONFIG_PARTITION_TABLE_CUSTOM_FILENAME")
    assert (board_config.sdkconfig_path(d).parent / csv).exists(), (
        "%s names a partition table that is not beside its board def: %s"
        % (board, csv))
    sh = (d / "build.sh").read_text(encoding="utf-8")
    assert csv not in sh, (
        "%s/build.sh restates the partition table filename %r, which "
        "sdkconfig.board already has to name" % (board, csv))
    assert "${BOARD_PARTITION_CSV}" in sh


def test_every_console_board_imports_its_frozen_modules_first():
    """Each import walks `sys.path` in order, and MicroPython's default puts the
    flash root ('') ahead of '.frozen': every frozen module paid a failed stat
    of the flash per name first. The console boards' boot.py reorders it, and
    this runs each one against the default path. The headless Zero keeps the
    default."""
    import types
    consoles = [t.parent for t in ALL_DECLS
                if board_config.load(t.parent)["board"]["tier"]
                in ("handheld", "desktop")]
    assert len(consoles) >= 4, consoles
    for d in consoles:
        fake_sys = types.SimpleNamespace(path=["", ".frozen", "/lib"])
        mods = {"sys": fake_sys, "gc": types.SimpleNamespace(collect=lambda: 0)}
        real_import = __import__

        def _import(name, *a, **kw):
            return mods[name] if name in mods else real_import(name, *a, **kw)

        src = (d / "modules" / "boot.py").read_text(encoding="utf-8")
        exec(compile(src, str(d / "boot.py"), "exec"),
             {"__builtins__": dict(__builtins__ if isinstance(__builtins__, dict)
                                   else vars(__builtins__),
                                   __import__=_import, print=lambda *a: None)})
        assert fake_sys.path == [".frozen", "", "/lib"], (d.name, fake_sys.path)


# Sprint 3's kernel modules (docs/history/kernel_survival_2026-10.md section 2 item 6):
# every board decides each in writing, and every console takes all three.
@pytest.mark.parametrize("board", sorted(BOARDS))
@pytest.mark.parametrize("module", ("moy_glass", "moy_input", "moy_net"))
def test_every_board_decides_the_survival_modules(board, module):
    takes = board_config.native_takes(BOARDS[board])
    denies = board_config.native_denials(BOARDS[board])
    assert module in takes or module in denies, (
        "%s/board.toml neither takes nor denies %s" % (board, module))
    if board in CONSOLE_BOARDS:
        assert module in takes, "%s does not take %s" % (board, module)


# -- the hardware (docs/os_2026-11/hardware.md section 1) -------------------------

@pytest.mark.parametrize("board", sorted(BOARDS))
def test_every_board_puts_each_pad_of_its_chip_in_exactly_one_row(board):
    """board_config.hardware checks the table: each GPIO of the chip in one
    row or `unused`, a why on every os and never row, a device API on every
    class row, no strapping, flash, PSRAM or USB pad leased."""
    chip, unused, rows = board_config.hardware(BOARDS[board])
    assert chip == board_config.load(BOARDS[board])["board"]["chip"]
    assert rows


def test_the_browser_has_no_hardware_of_its_own():
    assert board_config.hardware(ROOT / "firmware" / "web_runner") is None


def _hw(tmp_path, body):
    (tmp_path / "board.toml").write_text('[hardware]\nchip_gpio = "esp32s3"\n'
                                         'unused = []\n' + body)
    return tmp_path


_ALL_S3 = ", ".join(str(p) for p in board_config.CHIP_GPIO["esp32s3"]["gpio"]
                    if p not in (0, 21))


@pytest.mark.parametrize("body, says", [
    # a pad in no row
    ('[[hardware.resource]]\nname = "gpio"\nclass = "lease"\npins = [21]\n', "in no row"),
    # a pad twice
    ('[[hardware.resource]]\nname = "x"\nclass = "never"\nwhy = "w"\npins = [%s, 0, 21, 21]\n'
     % _ALL_S3, "is in"),
    # a pad the chip lacks
    ('[[hardware.resource]]\nname = "x"\nclass = "never"\nwhy = "w"\npins = [%s, 0, 21, 22]\n'
     % _ALL_S3, "not a pad"),
    # an os row with no why
    ('[[hardware.resource]]\nname = "x"\nclass = "os"\npins = [%s, 0, 21]\n' % _ALL_S3,
     "says no why"),
    # a class row naming no device API
    ('[[hardware.resource]]\nname = "x"\nclass = "class"\napi = "teleport"\npins = [%s, 0, 21]\n'
     % _ALL_S3, "not a device API"),
    # a strapping pad leased
    ('[[hardware.resource]]\nname = "x"\nclass = "never"\nwhy = "w"\npins = [%s]\n'
     '[[hardware.resource]]\nname = "g"\nclass = "lease"\npins = [0, 21]\n' % _ALL_S3,
     "strapping"),
    # a class no one knows
    ('[[hardware.resource]]\nname = "x"\nclass = "maybe"\npins = []\n', "class"),
])
def test_a_table_that_breaks_a_rule_is_refused(tmp_path, body, says):
    with pytest.raises(ValueError, match=says):
        board_config.hardware(_hw(tmp_path, body))


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_a_class_row_names_a_device_api_the_image_stages(board):
    staged = board_config.staged_modules(BOARDS[board])
    for row in board_config.hardware(BOARDS[board])[2]:
        for api in row["api"]:
            module = board_config.DEVICE_APIS[api]
            if module is not None:
                assert module in staged, (board, row["name"], api)


def _pin_keys():
    """What a define that names a GPIO ends in: each pin key a board.toml row
    gives (its last word), and GPIO and PINS."""
    keys = {"GPIO", "PINS"}
    for d in BOARDS.values():
        for _row, pin, _gpio in board_config.profile_pins(d):
            keys.add(pin.upper().rsplit("_", 1)[-1])
    return keys


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_no_board_header_hand_writes_a_pin(board):
    """A pin reaches C from board.toml alone (the board profile,
    board_config.profile_pins, and lease_defines): a `MOY_*` define in mpconfigboard.h that names one is a
    second copy of the row, and copies drift."""
    keys = _pin_keys()
    for header in (BOARDS[board] / "boards").glob("*/mpconfigboard.h"):
        hand = [m.group(1) for m in re.finditer(r"^#define\s+(MOY_\w+)", header.read_text(), re.M)
                if m.group(1).rsplit("_", 1)[1] in keys]
        assert not hand, "%s: pins belong in board.toml [hardware]: %s" % (header, hand)


def test_the_zeros_pin_allowlist_is_its_lease_row():
    """A Zero's `/gpio` route serves its `gpio` lease row, emitted as
    MOY_LEASE_GPIO_PINS; a console's lease rows are leases, not a route."""
    assert board_config.lease_defines(ZERO) == [("MOY_LEASE_GPIO_PINS", "1,2,4,5,6,21")]
    assert board_config.lease_defines(C3_ZERO) == [("MOY_LEASE_GPIO_PINS", "0,1,3,4,5,6,7,10")]
    for board, d in BOARDS.items():
        text = "".join(h.read_text() for h in (d / "boards").glob("*/mpconfigboard.h"))
        assert ("#define MOY_NET_GPIO_ROUTE" in text) == (board in ("zero", "c3-zero")), board


@pytest.mark.parametrize("board", ("p4", "guition-p4", "elecrow-p4"))
def test_a_p4_readme_lists_its_free_pins_as_its_lease_row(board):
    lease = sorted(p for r in board_config.hardware(BOARDS[board])[2]
                   if r["class"] == "lease" and not r.get("bus") for p in r["pins"])
    text = (BOARDS[board] / "README.md").read_text()
    m = re.search(r"^## Free pins\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    assert m, "%s/README.md has no Free pins section" % board
    listed = sorted({int(p) for p in re.findall(r"GPIO(\d+)", m.group(1))})
    assert listed == lease


_GPIO_ROW = ('[[hardware.resource]]\nname = "x"\nclass = "never"\nwhy = "w"\npins = [%s]\n'
             '[[hardware.resource]]\nname = "gpio"\nclass = "lease"\npins = [1, 2, 21]\n'
             % ", ".join(str(p) for p in board_config.CHIP_GPIO["esp32s3"]["gpio"]
                         if p not in (1, 2, 21)))


@pytest.mark.parametrize("row, says", [
    ('name = "i2c0"\nclass = "lease"\nbus = "gpio"\npins = {sda = 1, scl = 2}\n',
     "not gpio, uart<n> or spi<n>"),
    ('name = "uart1"\nclass = "lease"\npins = {tx = 1, rx = 2}\n', "rides a bus"),
    ('name = "uart1"\nclass = "lease"\nbus = "gpio"\npins = {rx = 1, tx = 2}\n', "rides a bus"),
    ('name = "spi2"\nclass = "lease"\nbus = "gpio"\npins = {sck = 1, mosi = 2, miso = 4}\n',
     "holding its pins"),
    ('name = "uart1"\nclass = "lease"\nbus = "nope"\npins = {tx = 1, rx = 2}\n',
     "holding its pins"),
    ('name = "spi2"\nclass = "os"\nwhy = "the panel"\npins = []\n'
     '[[hardware.resource]]\nname = "spi2"\nclass = "lease"\nbus = "gpio"\n'
     'pins = {sck = 1, mosi = 2, miso = 21}\n', "a unit an os row drives"),
    ('name = "spi1"\nclass = "lease"\nbus = "gpio"\npins = {sck = 1, mosi = 2, miso = 21}\n',
     "the flash's SPI host"),
])
def test_a_unit_lease_row_rides_the_gpio_row_and_names_its_pins(tmp_path, row, says):
    with pytest.raises(ValueError, match=says):
        board_config.hardware(_hw(tmp_path, _GPIO_ROW + "[[hardware.resource]]\n" + row))


def test_the_lease_rows_are_the_boards_offer_spec(tmp_path):
    body = _GPIO_ROW + ('[[hardware.resource]]\nname = "uart1"\nclass = "lease"\nbus = "gpio"\n'
                        'pins = {tx = 2, rx = 1}\n')
    assert board_config.lease_spec(_hw(tmp_path, body)) == "gpio:1,2,21/uart1:2,1"
    assert board_config.lease_spec(BOARDS["tdeck"]) is None


def test_the_class_rows_are_the_drivers_defines():
    """A class row's API and the named pins of a class or os row reach the C:
    the API and each pin's presence as defines (board_config.hw_defines,
    staged into the board's cmake), each pin's GPIO as the board profile's
    (board_config.profile_pins): the T-Deck's SX1262 and ES7210, the Zero's
    SX1262, a P4's mic sharing the speaker's clocks."""
    def pins(b):
        return {"%s.%s" % (r, p): g for r, p, g in board_config.profile_pins(BOARDS[b])}
    d = dict(board_config.hw_defines(BOARDS["tdeck"]))
    assert d["MOY_API_LORA"] == d["MOY_API_MIC"] == d["MOY_API_HTTP"] == d["MOY_API_BLE"] == 1
    assert d["MOY_HAS_LORA_RST"] == d["MOY_HAS_SPI2_RADIO_CS"] == d["MOY_HAS_MIC_SCK"] == 1
    t = pins("tdeck")
    assert (t["lora.rst"], t["lora.busy"], t["lora.irq"]) == (17, 13, 45)
    assert t["spi2.radio_cs"] == 9
    assert (t["mic.mclk"], t["mic.sck"], t["mic.lrck"], t["mic.din"]) == (48, 47, 21, 14)
    for b in ("p4", "guition-p4"):
        p4 = dict(board_config.hw_defines(BOARDS[b]))
        assert pins(b)["mic.din"] == 11 and "MOY_HAS_MIC_SCK" not in p4
        assert "MOY_API_LORA" not in p4
    assert "MOY_API_MIC" not in dict(board_config.hw_defines(BOARDS["guition-s3"]))
    # The Zero's Wio-SX1262 names its own SPI pins, so its driver owns the bus
    # (no panel, no band-gap gate) and switches the RX path itself.
    z = dict(board_config.hw_defines(BOARDS["zero"]))
    assert z["MOY_API_LORA"] == 1 and "MOY_HAS_SPI2_RADIO_CS" not in z
    zp = pins("zero")
    assert tuple(zp["lora." + k] for k in ("sck", "miso", "mosi", "cs", "rst", "busy", "irq",
                                           "rxen")) == (7, 8, 9, 41, 42, 40, 39, 38)
    assert "MOY_HAS_LORA_SCK" not in d and z["MOY_HAS_LORA_SCK"] == 1
    assert not any(k.startswith("MOY_HW_") for k in list(d) + list(z))


# -- THE SHARES' lines (native/moy_play/moy_play.h) ----------------------------------

def _shares_lines():
    text = (ROOT / "native" / "moy_play" / "moy_play.h").read_text()
    return re.findall(r'X\("(\w+)",', text)


@pytest.mark.parametrize("board", sorted(BOARDS))
def test_each_console_image_names_its_shares_line_by_its_ota_id(board):
    """A console's mpconfigboard.h names its line (MOY_SHARES_BOARD) by its
    OTA id, and moy_play.h has that line; the Zero names none."""
    cfg = board_config.load(BOARDS[board])
    ota = cfg["board"]["ota"]
    headers = list((BOARDS[board] / "boards").glob("*/mpconfigboard.h"))
    named = re.findall(r'#define MOY_SHARES_BOARD\s+"(\w+)"', headers[0].read_text())
    if board in CONSOLE_BOARDS:
        assert named == [ota]
        assert ota in _shares_lines()
    else:
        assert named == [] and ota not in _shares_lines()


def test_a_screen_the_other_way_up_is_the_panels_own_scan_and_declared(tmp_path):
    """[panel] flips: the boards whose panel flips itself, carried in the
    image's profile; the T-Deck's keyboard is fixed under its screen."""
    flips = {d.parent.name for d in ALL_DECLS if board_config.flips(d.parent)}
    assert flips >= {"guition_jc8012p4a1c", "esp32_p4_wifi6_touch_lcd_7b", "elecrow_crowpanel_p4_10_1",
                     "m5stack_cores3_se"}
    assert not flips & {"lilygo_t_deck_plus_mainline", GUITION.name}
    for d in ALL_DECLS:
        if (d.parent / "boards").is_dir():
            assert (".flips = true," in board_config.profile_header(d.parent)) == (d.parent.name in flips)
    (tmp_path / "board.toml").write_text((GUITION / "board.toml").read_text(encoding="utf-8").replace(
        "flips = false", 'flips = "yes"'), encoding="utf-8")
    with pytest.raises(ValueError, match="flips"):
        board_config.flips(tmp_path)


def test_the_quarter_a_glass_scans_itself_comes_from_its_board_header(tmp_path):
    """MOY_KERNEL_PANEL_NATIVE_TURNED (native/moy_kernel/moy_screen.h) over each
    board's own angles: the quarter Settings calls fastest where a screen
    has two."""
    from tools import installer_build
    native = {}
    for d in ALL_DECLS:
        ways = board_config.orientations(d.parent)
        if not ways:
            continue
        header, = d.parent.glob("boards/*/mpconfigboard.h")
        rot = installer_build.header_defines(header, ("MOY_KERNEL_PANEL_ROT", "MOY_KERNEL_PANEL_ROT_TURNED"))
        src = tmp_path / "n.c"
        src.write_text('#include "moy_screen.h"\nint main(void) { return MOY_KERNEL_PANEL_NATIVE_TURNED; }\n')
        subprocess.run(["cc", "-I", str(ROOT / "native" / "moy_kernel"), str(src), "-o", str(tmp_path / "n")]
                       + ["-D%s=%d" % kv for kv in rot.items()], check=True)
        native[board_config.load(d.parent)["board"]["ota"]] = ways[subprocess.run([str(tmp_path / "n")]).returncode]
    assert native == {"guition_p4": "portrait", "guition_s3": "portrait",
                      "p4": "landscape", "elecrow_p4": "landscape"}


def test_a_screen_that_turns_is_declared_in_board_toml_alone(tmp_path):
    """[panel] orientations (Settings' Screen): the board's own first, as its
    glass is, then the one it turns to; the image's profile carries it as
    `turns` (native/moy_kernel/moy_board.h), and a board that names none
    turns not at all."""
    turns = {d.parent.name for d in ALL_DECLS if board_config.orientations(d.parent)}
    assert turns == {GUITION.name, "guition_jc8012p4a1c", "esp32_p4_wifi6_touch_lcd_7b",
                     "elecrow_crowpanel_p4_10_1"}
    for d in ALL_DECLS:
        if d.parent.name in turns:
            want = ("portrait", "landscape") if d.parent == GUITION else ("landscape", "portrait")
            assert board_config.orientations(d.parent) == want, d.parent.name
    for d in ALL_DECLS:
        if (d.parent / "boards").is_dir():
            assert (".turns = true," in board_config.profile_header(d.parent)) == (
                d.parent.name in turns), d.parent.name
    board = tmp_path / "b"
    board.mkdir()
    text = (GUITION / "board.toml").read_text(encoding="utf-8")
    for bad in ('["landscape", "portrait"]', '["portrait"]', '["portrait", "upside"]'):
        (board / "board.toml").write_text(text.replace('["portrait", "landscape"]', bad),
                                          encoding="utf-8")
        with pytest.raises(ValueError, match="orientations"):
            board_config.orientations(board)
