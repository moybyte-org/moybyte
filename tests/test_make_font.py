"""The font converter, tools/make_font.py (docs/history/look_2026-10.md step 3):
TrueType at a fixed size into a font file, version 2.

* The checked-in fixture (tests/fixtures/fonts/inter_subset.ttf, a subset of
  Inter, its licence beside it) rebuilds to the committed sample_v2_*.fnt
  byte for byte under the FreeType and raqm versions the set was built with,
  and to the same bytes twice under any.
* The byte map the converter writes is the one the reader decodes.
* The set: every built-in theme's role faces and the mono, per tier; the
  freezable module a board takes carries exactly its tier's faces and their
  families' licences.
"""

import json
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FIX = os.path.join(ROOT, "tests", "fixtures", "fonts")
CHARS = "AVTayo.,0123456789Hi−…é"

PIL = pytest.importorskip("PIL")
from tools import make_font  # noqa: E402


def _raqm():
    from PIL import features
    return features.check("raqm")


def _built_with():
    with open(os.path.join(ROOT, "native", "moy_ui", "fonts", "set.json")) as f:
        return json.load(f)["built_with"]


@pytest.mark.parametrize("bpp", [1, 2, 4])
def test_the_fixture_rebuilds(bpp):
    if not _raqm():
        pytest.skip("Pillow without raqm: the converter refuses to run")
    ttf = os.path.join(FIX, "inter_subset.ttf")
    a = make_font.build_face(ttf, 13, 500, bpp, CHARS)
    assert a == make_font.build_face(ttf, 13, 500, bpp, CHARS)
    assert a[:6] == b"MFNT\x02" + bytes([bpp])
    if make_font.versions() == _built_with():
        with open(os.path.join(FIX, "sample_v2_%d.fnt" % bpp), "rb") as f:
            assert a == f.read()
    else:
        pytest.skip("FreeType/raqm %s, not the set's %s: the bytes are only held equal "
                    "under the hinter that made them" % (make_font.versions(), _built_with()))


def test_the_fixture_carries_its_licence():
    with open(os.path.join(FIX, "inter_subset.txt"), "rb") as f:
        assert b"SIL Open Font License" in f.read()


def test_the_byte_map_is_the_readers():
    text = open(os.path.join(ROOT, "native", "moy_gfx", "moy_text.h")).read()
    bmap = make_font.byte_map()
    assert len(bmap) <= 32 and 0x2026 in bmap
    ell = int(re.search(r"#define MOY_FONT_ELLIPSIS (0x[0-9A-Fa-f]+)", text).group(1), 16)
    assert make_font.to_byte(0x2026, bmap) == ell
    assert make_font.to_byte(0xE9, bmap) == 0xE9 and make_font.to_byte(0x41, bmap) == 0x41
    assert make_font.to_byte(0x0100, bmap) is None and make_font.to_byte(0x85, bmap) is None


def test_the_set_is_every_themes_roles_and_the_mono():
    faces, tiers = make_font.faces()
    assert set(tiers) == {"handheld", "desktop", "tap"}
    for tier, names in tiers.items():
        assert "jbmono-11-400-2" in names
        for fam in ("daysans", "inter", "atkinson"):
            assert any(n.startswith(fam + "-") for n in names)
        # A theme draws in at most MOY_FONT_SLOTS faces at once.
        assert len([n for n in names if n.startswith("inter-")]) + 1 <= 16
    assert faces["inter-44-600-4"][4] and not faces["inter-15-400-4"][4]   # Calc's subset
    with open(os.path.join(ROOT, "native", "moy_ui", "fonts", "set.json")) as f:
        meta = json.load(f)
    assert meta["tiers"] == tiers and set(meta["faces"]) == set(faces)


def test_every_family_a_seed_names_carries_its_type_roles():
    """A seed's look `fam` (docs/history/look_2026-10.md step 26a) draws each role of
    `fontset.ROLES`, at the weight steps the look moves (`w_med`, `w_semi`,
    `w_bold`; step 26b) and the sizes it sets a role on a class
    (`sizes.hh`, `sizes.dk`; step 26c), in a face its class's tier carries,
    with the full character set (a Calc subset would draw a name's letters
    as spaces)."""
    from runtime import fontset
    faces, tiers = make_font.faces()
    named = set()
    themes = os.path.join(ROOT, "native", "moy_ui", "themes")
    for f in os.listdir(themes):
        if f.endswith(".json"):
            with open(os.path.join(themes, f)) as fh:
                look = json.load(fh).get("look", {})
            for mode in ("dark", "light"):
                part = dict(look)
                part.update(look.get(mode, {}))
                if "fam" in part:
                    steps = {w: part[k] for w, k in
                             ((500, "w_med"), (600, "w_semi"), (700, "w_bold")) if k in part}
                    sizes = tuple((cls, tuple(sorted(v.items())))
                                  for cls, v in sorted(part.get("sizes", {}).items()))
                    named.add((part["fam"], tuple(sorted(steps.items())), sizes))
    assert {fam for fam, _s, _z in named} >= {"daysans", "inter", "atkinson"}
    assert any(z for _f, _s, z in named), "a seed sizes a role (Contrast's titles)"
    for fam, steps, sizes in named:
        sizes = {cls: dict(v) for cls, v in sizes}
        for desk, tier in ((False, "handheld"), (True, "desktop")):
            sized = sizes.get("dk" if desk else "hh")
            for role in fontset.ROLES:
                face = fontset.role_face(fam, role, desk, dict(steps), sized)
                if face is None:
                    continue
                assert face[:-4] in tiers[tier], (fam, steps, role, tier)
                assert not faces[face[:-4]][4], (face, "a Calc subset")
            for role in fontset.CALC_ROLES:
                face = fontset.role_face(fam, role, desk, dict(steps), sized)
                assert face[:-4] in tiers[tier], (fam, steps, role, tier)
            n = len({fontset.role_face(fam, r, desk, dict(steps), sized)
                     for r in tuple(fontset.ROLES) + tuple(fontset.CALC_ROLES)} - {None})
            assert n + 1 <= 16, "a theme's faces and the mono fit MOY_FONT_SLOTS"


def test_a_board_module_carries_its_tier():
    src = make_font.render_module("handheld")
    ns = {}
    exec(compile(src, "fonts_data", "exec"), ns)
    _faces, tiers = make_font.faces()
    assert ns["TIER"] == "handheld" and sorted(ns["FACES"]) == tiers["handheld"]
    assert set(ns["LICENCES"]) == {"daysans", "inter", "atkinson", "jbmono"}
    assert make_font.board_fonts(os.path.join(ROOT, "firmware", "lilygo_t_deck_plus_mainline")) \
        == "handheld"
    assert make_font.board_fonts(os.path.join(ROOT, "firmware", "guition_jc8012p4a1c")) \
        == "desktop"


def test_the_browser_module_carries_both_classes_faces_and_icon_sets():
    """The browser lays out on the handheld's metrics in one arrangement and
    the desk's in the other (tests/test_web_fonts.py holds the classes), and
    draws the touch pad on a phone, so its `fonts_data` is the three tiers' faces and icon sets
    (tests/test_web_look_parity.py holds them to the boards')."""
    web = os.path.join(ROOT, "firmware", "web_runner")
    assert make_font.board_fonts(web) == ("handheld", "desktop", "tap")
    ns = {}
    exec(compile(make_font.render_module(make_font.board_fonts(web)), "fonts_data", "exec"), ns)
    _faces, tiers = make_font.faces()
    assert sorted(ns["FACES"]) == sorted(set(tiers["handheld"]) | set(tiers["desktop"]) | set(tiers["tap"]))
    assert ns["TIER"] == ("handheld", "desktop", "tap")
    assert "system_icons.moygfx" in set(ns["ICONS"]) | set(ns["ICONS_Z"])


def _staged_font_boards():
    """The board dirs whose build stages a `fonts_data` (tools/make_font.py
    module), the browser's included."""
    fw = os.path.join(ROOT, "firmware")
    return sorted(d for d in os.listdir(fw)
                  if os.path.isfile(os.path.join(fw, d, "build.sh"))
                  and "make_font.py\" module" in open(os.path.join(fw, d, "build.sh")).read())


@pytest.mark.parametrize("board", _staged_font_boards())
def test_each_image_stages_the_font_set_of_its_tiers(board, monkeypatch):
    """What an image freezes as `fonts_data` is the faces set.json names for
    each tier its board.toml takes, byte for byte the host's, with each
    family's licence, and `fontset` serves exactly those (the boards' suites
    once read this off the glass)."""
    from runtime import fontset
    fonts = os.path.join(ROOT, "native", "moy_ui", "fonts")
    tiers = make_font.board_fonts(os.path.join(ROOT, "firmware", board))
    tiers = (tiers,) if isinstance(tiers, str) else tiers
    with open(os.path.join(fonts, "set.json")) as f:
        meta = json.load(f)["tiers"]
    want = sorted({n for t in tiers for n in meta[t]})
    data = type(sys)("fonts_data")
    exec(compile(make_font.render_module(make_font.board_fonts(
        os.path.join(ROOT, "firmware", board))), "fonts_data", "exec"), data.__dict__)
    monkeypatch.setattr(fontset, "_data", data)
    assert list(fontset.names()) == want
    for n in want:
        with open(os.path.join(fonts, n + ".fnt"), "rb") as f:
            assert fontset.file(n + ".fnt") == f.read(), n
        with open(os.path.join(fonts, n.split("-")[0] + ".txt"), "rb") as f:
            assert fontset.file(n + ".txt") == f.read(), n
    # its icon files, the packed ones inflated, are the host's byte for byte
    icons = sorted(set(data.ICONS) | set(data.ICONS_Z))
    assert data.ICONS_Z and not set(data.ICONS) & set(data.ICONS_Z)
    served = {n: fontset.icon_file(n) for n in icons}
    monkeypatch.setattr(fontset, "_data", None)
    for n in icons:
        assert served[n] is not None and served[n] == fontset.icon_file(n), n


def test_every_packed_icon_and_face_inflates_on_micropython(tmp_path):
    """The boards and the browser inflate a packed icon file and every face
    through `deflate.DeflateIO` at the module's window: each comes out the
    host's file, byte for byte."""
    from unix_mp import require_unix_mp, runtime_tree
    from runtime import fontset
    exe = require_unix_mp(why="Without it no icon file is inflated the way a board does.")
    ns = {}
    src = make_font.render_module(("handheld", "desktop"))
    exec(compile(src, "fonts_data", "exec"), ns)
    (tmp_path / "fonts_data.py").write_text(src)
    want = {n: fontset.icon_file(n) for n in ns["ICONS_Z"]}
    faces = {n + ".fnt": fontset.file(n + ".fnt") for n in ns["FACES"]}
    whole = [n for n, b in ns["FACES"].items() if b[:4] == b"MFNT"]
    assert whole and all(len(faces[n + ".fnt"]) >= make_font.WHOLE for n in whole)
    (tmp_path / "want_icons.py").write_text("W = %r\nF = %r\n" % (want, faces))
    script = tmp_path / "inflate.py"
    script.write_text(
        "import sys\nsys.path.insert(0, %r)\nsys.path.insert(0, %r)\n"
        "import fontset, want_icons\n"
        "print(sorted(n for n in want_icons.W if fontset.icon_file(n) != want_icons.W[n])\n"
        "      + sorted(n for n in want_icons.F if fontset.file(n) != want_icons.F[n]))\n"
        % (runtime_tree(), str(tmp_path)))
    run = subprocess.run([exe, str(script)], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr[-2000:] or run.stdout[-2000:]
    assert run.stdout.strip() == "[]" and len(want) > 1 and len(faces) > 1

