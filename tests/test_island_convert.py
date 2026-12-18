"""Moybyte Island as a draw list (tools/island_convert.py): the viewer's frames
(docs/design/moy_island_look/index.html, run in node) rebuilt from scene.json
and the images the converter writes, with nothing but clears, keyed image
draws, rects, lines, circles and surface carries, each image draw and shape
inside a clip.

  * a frame where no effect's pixels show (none drawn, or all drawn over by
    the ops after it) replays pixel for pixel, and Shot 12 has such frames;
  * with the effects left effects, every pixel a replayed frame gets wrong
    lies under one the draw list names (the effects are the residual, and
    nothing else is);
  * the images are 64-colour indexed PNGs whose index 64 is the key, every one
    the scene names, and nothing else;
  * a patterned fill draws as fillp's pattern does;
  * no frame draws over BUDGET ops but Shot 10's drain (its shapes drawn as
    images where a frame would), the blueprint unrolls through one sheet's
    columns, the game's picture is its pieces;
  * Shot 05's shaken frames draw the backdrop and glass of the frames at rest, the dither following the
    art, and differ from the film only where those draw (--screen-dither keeps the film's);
  * every shot replays exactly, its bake inserts as their frames' images (a
    few frames of each shot, the layers learned from those frames), with no
    tint: Shot 10's drain
    drawn again through its table, the inside view's screen glass an overlay
    that differs from the film only where it draws; with the film's tints kept
    (--tint), the glass and the drain replay exactly given those;
  * a machine with no node warns and skips, and a run that expects the suite
    (CI, MOYBYTE_REQUIRE_NODE) fails.
"""

import json
import os
import shutil
import warnings

import pytest

from tools import island_convert

SHOT = "shot12"
# A few frames of each shot: the boot insert, the god rays, the game on the glass with its tear and blocks,
# the buffering ring, the knocked dots, the terrace machine's frozen screen, the comets, the road peeling and
# its dust, the tide and the staves, the drain, the blueprint, the CRT bezel and the tinks, the iris
# (film frames at island_convert.FPS)
PICK = {"shot01": [50, 225, 400], "shot02": [25, 150, 225], "shot03": [25, 100], "shot04": [50, 150],
        "shot05": [25, 100, 150, 155], "shot06": [0, 50, 200], "shot07": [0, 30], "shot08": [25, 75, 150],
        "shot09": [25, 125], "shot10": [10, 50, 150], "shot11": [50, 125], "shot12": [50, 150],
        "shot13": [50, 95, 125, 250, 350], "shot14": [25, 100, 200], "shot15": [50, 200], "shot16": [0, 10, 100]}
GLASS = ("shot02", "shot03", "shot04", "shot05")                # the screen glass
TINTED = GLASS + ("shot10",)                                    # ...and the drain


def _node():
    if shutil.which("node") is None:
        text = ("the check did not run: no node on PATH to run the film's viewer in "
                "(docs/design/moy_island_look/index.html)")
        if os.environ.get("CI") or os.environ.get("MOYBYTE_REQUIRE_NODE"):
            pytest.fail(text)
        warnings.warn(UserWarning(text), stacklevel=2)
        pytest.skip("no node (see the warning above)")


@pytest.fixture(scope="module")
def converted(tmp_path_factory):
    """(the output folder, its scene, the Trace, the replay's report) for SHOT."""
    _node()
    out = str(tmp_path_factory.mktemp("island"))
    tr = island_convert.trace((SHOT,))
    doc = island_convert.write(tr, out)
    return out, doc, tr, island_convert.verify(out, tr)


@pytest.fixture(scope="module")
def picked(tmp_path_factory):
    """{TINT: (scene, report)} of PICK's frames, without the film's tints and with them."""
    _node()
    tr, got = island_convert.trace(tuple(PICK), PICK), {}
    for tint in (False, True):
        out = str(tmp_path_factory.mktemp("island_pick"))
        island_convert.TINT = tint
        try:
            doc = island_convert.write(tr, out)
        finally:
            island_convert.TINT = False
        got[tint] = doc, island_convert.verify(out, tr)
    return got


def _ops(doc, shot):
    return {o["op"] for s in doc["shots"] if s["id"] == shot for f in s["frames"] for o in f["ops"]}


def test_a_frame_no_effect_shows_in_replays_exactly(converted):
    out, doc, tr, report = converted
    rp = island_convert.Replay(out)
    rp.start()
    n = tr.w * tr.h
    plain = exact = k = 0
    for entry in doc["shots"][0]["frames"]:
        for _ in range(entry["hold"]):
            fxs = [o for o in tr.frames[k]["ops"] if o["op"] == "fx"]
            for o in entry["ops"]:
                rp.op(o, fxs[o["fx"]], 1) if o["op"] == "fx" else rp.op(o, None, 1)
            if not any(rp.taint[0]):
                plain += 1
                exact += rp.surf[0] == tr.pixels[k][:n]
            k += 1
    assert k == report[SHOT]["frames"] == 4 * island_convert.FPS          # Shot 12's 4 s
    assert plain > 0 and exact == plain
    assert report[SHOT]["exact"] >= plain


def test_every_wrong_pixel_lies_under_a_named_effect(converted, tmp_path, monkeypatch):
    _out, _doc, tr, _report = converted
    monkeypatch.setattr(island_convert, "DEFAULT", "fx")       # every effect left an effect
    island_convert.write(tr, str(tmp_path))
    r = island_convert.verify(str(tmp_path), tr)[SHOT]
    assert r["unattributed"] == 0
    assert r["residual"] > 0 and sum(r["causes"].values()) >= r["residual"]


def test_the_images_are_the_ones_the_scene_names(converted):
    from PIL import Image
    out, doc, tr, _report = converted
    named = {o["img"] for f in doc["shots"][0]["frames"] for o in f["ops"] if o["op"] == "img"}
    assert named == set(doc["images"])
    files = {os.path.relpath(os.path.join(d, f), out) for d, _, fs in os.walk(os.path.join(out, "images")) for f in fs}
    assert files == {m["file"] for m in doc["images"].values()}
    pal = [v for rgb in tr.palette for v in rgb]
    for m in doc["images"].values():
        with Image.open(os.path.join(out, m["file"])) as im:
            assert im.mode == "P" and (im.width, im.height) == (m["w"], m["h"])
            assert im.info["transparency"] == island_convert.KEY
            assert im.getpalette()[:192] == pal
            assert max(im.tobytes()) <= island_convert.KEY
    with open(os.path.join(out, "scene.json"), encoding="utf-8") as f:
        assert json.load(f) == doc
    assert {m["kind"] for m in doc["images"].values()} <= {"background", "layer", "char", "prop", "game", "art", "overlay", "mask"}


@pytest.mark.parametrize("screen", (False, True))
def test_shot05_s_dither_follows_the_art_unless_it_keeps_the_screen_s(tmp_path, monkeypatch, screen):
    _node()
    tr = island_convert.trace(("shot05",), {"shot05": [150, 155]})      # shaken two rows down, then at rest
    monkeypatch.setattr(island_convert, "SCREEN_DITHER", screen)
    monkeypatch.setattr(island_convert, "TINT", True)
    doc = island_convert.write(tr, str(tmp_path))
    r = island_convert.verify(str(tmp_path), tr)["shot05"]
    names = {o["img"] for f in doc["shots"][0]["frames"] for o in f["ops"] if "img" in o}
    masks = {i for i in names if doc["images"][i]["kind"] == "mask"}
    assert r["residual"] == 0
    if screen:
        assert r["exact_tint"] == 2 and "inside_backdrop~o2~sea3~p02" in names and len(masks) == 6
    else:
        assert r["accepted"][0] == 1 and r["exact_tint"] == 1 and r["accepted"][1] > 0
        assert "inside_backdrop~o2~sea3~p02" not in names and len(masks) == 3


def test_a_pattern_is_fillp_s():
    """The replay leaves a hole where fillp's pattern sets bit 15 - ((y & 3) * 4 + (x & 3))."""
    assert island_convert.fillp(0xA5A5) == 0x5A5A and island_convert.fillp(0x0001) == 0x7FFF
    rp = island_convert.Replay.__new__(island_convert.Replay)
    rp.dims = {0: (8, 8)}
    rp.start()
    rp.op({"op": "rect", "s": 0, "x": 0, "y": 0, "w": 8, "h": 8, "c": 5, "fill": 1, "pat": 0x7FFF ^ 0x0400})
    assert {(i % 8, i // 8) for i, c in enumerate(rp.surf[0]) if c} == {
        (x, y) for x0, y0 in ((0, 0), (1, 1)) for x in (x0, x0 + 4) for y in (y0, y0 + 4)}


@pytest.mark.parametrize("shot", sorted(PICK))
def test_the_shot_replays_exactly(picked, shot):
    doc, report = picked[False]
    r = report[shot]
    assert r["frames"] == len(PICK[shot])
    assert r["residual"] == 0 and r["unattributed"] == 0
    ops = _ops(doc, shot)
    assert not {"fx", "tint"} & ops
    kinds = {doc["images"][o["img"]]["kind"] for s in doc["shots"] if s["id"] == shot
             for f in s["frames"] for o in f["ops"] if o["op"] == "img"}
    if shot in GLASS:
        assert r["accepted"][0] == r["frames"] and "overlay" in kinds
    else:
        assert r["exact"] == r["frames"] and "overlay" not in kinds
    assert ("bake" in kinds) == (shot in ("shot01", "shot08", "shot09"))
    if shot != "shot10":                # the drain's redraw through its table is up to 147 draws of its own
        assert r["draws"] <= island_convert.BUDGET


def test_the_blueprint_and_the_game_draw_from_shared_pieces(picked):
    doc, _report = picked[False]
    draws = {s["id"]: [o for f in s["frames"] for o in f["ops"] if o["op"] == "img"] for s in doc["shots"]}
    sheets = [o for o in draws["shot13"] if o["img"].startswith("blueprint_sheet")]
    assert any("src" in o and o["src"][2] < doc["images"][o["img"]]["w"] for o in sheets)
    game = [o for o in draws["shot02"] if doc["images"][o["img"]]["kind"] == "game"]
    assert len(game) > 5 * len(PICK["shot02"]) and len({o["img"] for o in game}) < len(game) / 5


@pytest.mark.parametrize("shot", TINTED)
def test_the_film_s_tints_replay_exactly(picked, shot):
    doc, report = picked[True]
    r = report[shot]
    assert r["residual"] == 0 and r["unattributed"] == 0
    assert r["exact_tint"] + r["accepted"][0] == r["frames"] and "tint" in _ops(doc, shot)
    assert r["exact"] < r["frames"]
