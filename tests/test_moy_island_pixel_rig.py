"""The Moy Island pixel character library is generated, MOY64 and grounded.

`docs/design/moy_island_characters/pixel_rig.py` builds every sheet from one
rig; these tests rebuild it in memory and hold the committed outputs to it, so
a hand-edited or stale sheet fails here.
"""

import importlib.util
import json
import pathlib
import re

import pytest
from PIL import Image

from tools.board_config import runtime_file

ROOT = pathlib.Path(__file__).resolve().parents[1]
CHAR_DIR = ROOT / "docs" / "design" / "moy_island_characters"
PIXEL_DIR = CHAR_DIR / "pixel"


@pytest.fixture(scope="module")
def rig():
    spec = importlib.util.spec_from_file_location("moy_island_pixel_rig", CHAR_DIR / "pixel_rig.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def built(rig):
    return rig.build()


def test_palette_is_the_device_palette(rig):
    src = (ROOT / "device" / "device_canvas.py").read_text()
    body = re.search(r"MOY64_RGB = bytes\.fromhex\(((?:\s*\"[0-9a-f]+\")+)\)", src).group(1)
    device = bytes.fromhex("".join(re.findall(r"\"([0-9a-f]+)\"", body)))
    assert bytes.fromhex(rig.MOY64_HEX) == device


def test_every_pixel_is_a_moy64_index(rig, built):
    images, _ = built
    for name, im in images.items():
        assert im.mode == "P", name
        assert max(im.tobytes()) <= rig.TRANSPARENT, name
        assert im.info["transparency"] == rig.TRANSPARENT, name


def test_committed_sheets_match_the_rig(rig, built):
    images, doc = built
    committed = sorted(p.name for p in PIXEL_DIR.glob("*.png") if not p.name.endswith("review.png"))
    assert committed == sorted(images)
    for name, im in images.items():
        disk = Image.open(PIXEL_DIR / name)
        assert disk.mode == "P", name
        assert disk.size == im.size, name
        assert disk.tobytes() == im.tobytes(), f"{name} differs from pixel_rig.py"
        assert disk.getpalette()[:64 * 3] == im.getpalette()[:64 * 3], name
        assert disk.info.get("transparency") == rig.TRANSPARENT, name
    assert (PIXEL_DIR / "sheets.json").read_text() == rig.sheets_json(doc)
    for name in rig.CHARS:
        assert (PIXEL_DIR / f"{name}_review.png").is_file()
    assert (PIXEL_DIR / "lineup_review.png").is_file()


def test_every_character_has_the_common_poses_at_every_size(rig, built):
    _, doc = built
    counts = {"hop": 5, "walk": 4, "run": 4}
    for name in rig.CHARACTERS:
        for size in rig.SIZE_NAMES:
            rows = {r["pose"]: r["frames"] for r in doc["characters"][name][size]["rows"]}
            for pose in rig.COMMON_POSES:
                assert rows.get(pose), f"{name} {size} lacks {pose}"
            for pose, n in counts.items():
                assert len(rows[pose]) == n, f"{name} {size} {pose}"


def test_cells_grow_only_by_headroom_and_margin(rig, built):
    """A character's taller or wider cell keeps the body where the size puts it:
    headroom rows go on top (the ground line moves down by as many) and margin
    columns pad both sides; sheets.json records the cell and ground it got."""
    images, doc = built
    for name in rig.CHARACTERS:
        ch = rig.CHARS[name]
        for size in rig.SIZE_NAMES:
            e = doc["characters"][name][size]
            head = ch.get("headroom", {}).get(size, 0)
            side = ch.get("margin", {}).get(size, 0)
            bw, bh = rig.SIZES[size]["cell"]
            assert e["cell"] == [bw + 2 * side, bh + head], f"{name} {size}"
            assert e["ground_y"] == rig.SIZES[size]["ground"] + head, f"{name} {size}"
            ncol = max(len(r["frames"]) for r in e["rows"])
            assert images[e["file"]].size == (e["cell"][0] * ncol, e["cell"][1] * len(e["rows"]))
    assert doc["characters"]["grim"]["close"]["cell"][1] > rig.SIZES["close"]["cell"][1]


def test_grounded_frames_stand_on_the_ground_line(rig, built):
    _, doc = built
    for name in rig.CHARACTERS:
        for size in rig.SIZE_NAMES:
            ground = doc["characters"][name][size]["ground_y"]
            cw, ch = doc["characters"][name][size]["cell"]
            for row in doc["characters"][name][size]["rows"]:
                for i, fr in enumerate(row["frames"]):
                    ax, ay = fr["anchor"]
                    assert 0 <= ax < cw and 0 <= ay <= ch
                    if fr["grounded"]:
                        assert ay == ground, f"{name} {size} {row['pose']}[{i}]"
                    else:
                        assert ay < ground, f"{name} {size} {row['pose']}[{i}]"


def test_wide_moy_is_the_shell_mascot(rig):
    """The 16 px Moy idle is chrome.py's "moy" icon, pixel for pixel."""
    src = runtime_file("chrome.py").read_text()
    block = re.search(r"\"moy\": \(((?:\s*\"[0-9a-f.]{16}\",?)+)\s*\)", src).group(1)
    ref = re.findall(r"\"([0-9a-f.]{16})\"", block)
    assert len(ref) == 16
    g, _ = rig.render("moy", rig.pose(), "wide")
    x0, y0, _, _ = g.bbox()
    x0, y0 = x0 - 1, y0 - 1          # the icon's empty first row and column
    got = ["".join("." if g.get(x0 + x, y0 + y) == rig.TRANSPARENT else "%x" % g.get(x0 + x, y0 + y)
                   for x in range(16)) for y in range(16)]
    assert got == ref


def test_sheets_json_is_valid_json(built, rig):
    _, doc = built
    assert json.loads(rig.sheets_json(doc)) == json.loads(json.dumps(doc))


def test_the_map_markers_hop_divides_the_maps_loop(built):
    """The film's held map loops every 20 s (240 ticks at 12 fps): the wide Moy's hop row, its marker, fits it a
    whole number of times."""
    _, doc = built
    hop = next(r for r in doc["characters"]["moy"]["wide"]["rows"] if r["pose"] == "hop")
    assert 240 % sum(f["hold"] for f in hop["frames"]) == 0
