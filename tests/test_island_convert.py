"""Moybyte Island as a draw list (tools/island_convert.py): the viewer's frames
(docs/design/moy_island_look/index.html, run in node) rebuilt from scene.json
and the images the converter writes, with nothing but clears, keyed image
draws, rects, lines, circles and surface carries.

  * a frame where no effect's pixels show (none drawn, or all drawn over by
    the ops after it) replays pixel for pixel, and Shot 12 has such frames;
  * every pixel a replayed frame gets wrong lies under an effect the draw list
    names (the effects are the residual, and nothing else is);
  * the images are 64-colour indexed PNGs whose index 64 is the key, every one
    the scene names, and nothing else;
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


@pytest.fixture(scope="module")
def converted(tmp_path_factory):
    """(the output folder, its scene, the Trace, the replay's report) for SHOT."""
    if shutil.which("node") is None:
        text = ("the check did not run: no node on PATH to run the film's viewer in "
                "(docs/design/moy_island_look/index.html)")
        if os.environ.get("CI") or os.environ.get("MOYBYTE_REQUIRE_NODE"):
            pytest.fail(text)
        warnings.warn(UserWarning(text), stacklevel=2)
        pytest.skip("no node (see the warning above)")
    out = str(tmp_path_factory.mktemp("island"))
    tr = island_convert.trace((SHOT,))
    doc = island_convert.write(tr, out)
    return out, doc, tr, island_convert.verify(out, tr)


def test_a_frame_no_effect_shows_in_replays_exactly(converted):
    out, doc, tr, report = converted
    rp = island_convert.Replay(out)
    rp.start()
    n = tr.w * tr.h
    plain = exact = k = 0
    for entry in doc["shots"][0]["frames"]:
        for _ in range(entry["hold"]):
            fxs = iter(o for o in tr.frames[k]["ops"] if o["op"] == "fx")
            for o in entry["ops"]:
                rp.op(o, next(fxs)["runs"], 1) if o["op"] == "fx" else rp.op(o)
            if not any(rp.taint[0]):
                plain += 1
                exact += rp.surf[0] == tr.pixels[k][:n]
            k += 1
    assert k == report[SHOT]["frames"] == 48
    assert plain > 0 and exact == plain
    assert report[SHOT]["exact"] >= plain


def test_every_wrong_pixel_lies_under_a_named_effect(converted):
    _out, _doc, _tr, report = converted
    r = report[SHOT]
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
    assert {m["kind"] for m in doc["images"].values()} <= {"background", "layer", "char", "prop"}
