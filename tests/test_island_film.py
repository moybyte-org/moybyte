"""Moybyte Island, the film as a cart (tools/island_film.py,
system_carts/moybyte.moybyte_island.moy): the frames a console shows are the film
viewer's own (docs/design/moy_island_look/index.html, run in node).

  * the stream's reference decoder replays every frame of the film exactly as
    the viewer draws it, rendered afresh through the viewer's other harness
    (build_assets.py's), which holds the tool's harness to it too;
  * the cart, built from its C and run on the host's WAMR, shows the frame its
    clock names: held at a time by cfg("at_ms"), the viewer's frame through
    the canvas's palette, at the film's first and last frames, either side of
    its longest frame and mid-shot; and left to its own clock, a frame
    of the film;
  * a cart with no stream says so and stops nothing;
  * a machine with no node warns and skips, and a run that expects the suite
    (CI, MOYBYTE_REQUIRE_NODE) fails.
"""

import json
import os
import shutil
import sys
import warnings
from array import array

import pytest

from runtime import host_app
from tools import island_film, wasm_cart
from ws_helpers import make_drv, no_unlock_banner, open_cart, quiesce

_DT = 1.0 / 30.0


def require_node():
    """node on PATH, or a loud absence (tests/unix_mp.py's doctrine)."""
    if shutil.which("node") is not None:
        return
    text = ("the check did not run: no node on PATH to run the film's viewer in "
            "(docs/design/moy_island_look/index.html)")
    if os.environ.get("CI") or os.environ.get("MOYBYTE_REQUIRE_NODE"):
        pytest.fail(text)
    warnings.warn(UserWarning(text), stacklevel=2)
    pytest.skip("no node (see the warning above)")


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    """(the stream's folder, the film's frames as [(shot id, seconds into
    it)]): the tool's export."""
    require_node()
    out = str(tmp_path_factory.mktemp("film"))
    return out, [r for shot in island_film.export(out) for r in shot]


def _viewer(reqs):
    """The viewer's frames for `reqs`, through build_assets.py's harness."""
    sys.path.insert(0, island_film.VIEWER)
    try:
        import build_assets
    finally:
        sys.path.remove(island_film.VIEWER)
    with open(os.path.join(island_film.VIEWER, "layers_bundle.js"), encoding="utf-8") as f:
        bundle = f.read()
    got = build_assets.render_viewer_frames_via_node(
        bundle, [(island_film.FRAMING, t, island_film.TOD, sid) for sid, t in reqs])
    assert {(w, h) for w, h, _ in got} == {(320, 240)}
    return [fb for _w, _h, fb in got]


def _files(out):
    with open(os.path.join(out, island_film.IDX), "rb") as f:
        idx = f.read()
    with open(os.path.join(out, island_film.MFS), "rb") as f:
        return idx, f.read()


def test_the_stream_replays_every_frame_the_viewer_draws(film):
    out, reqs = film
    idx, mfs = _files(out)
    want = _viewer(reqs)
    w, h, fps, firsts, offsets = island_film.header(idx)
    assert (w, h, fps, firsts) == (320, 240, island_film.FPS, [0])
    assert len(offsets) == len(want) + 1
    got = list(island_film.frames(idx, mfs))
    assert len(got) == len(want)
    assert [k for k in range(len(want)) if got[k] != want[k]] == []
    assert len(set(want)) == len(want)              # the shot moves on every frame


def test_the_clock_gives_each_shot_its_own_time():
    from fractions import Fraction
    got = island_film.plan([("a", Fraction("0.25")), ("b", Fraction("0.1")), ("c", Fraction(1, 30))], 30)
    assert [[sid for sid, _ in shot] for shot in got] == [["a"] * 8, ["b"] * 3, ["c"]]
    assert got[0][7][1] == pytest.approx(7 / 30)
    assert got[1][0][1] == pytest.approx(8 / 30 - 0.25)     # the film's clock, not the shot's
    assert got[2][0][1] == pytest.approx(11 / 30 - 0.35)


def test_a_record_is_the_changed_runs_and_never_longer_than_the_picture():
    prev = bytes(64)
    cur = bytearray(64)
    cur[3] = 7
    cur[6] = 9                                      # 2 pixels on: one run with the first
    cur[40] = 1
    assert island_film.record(prev, bytes(cur)) == bytes([3, 4, 7, 0, 0, 9, 33, 1, 1])
    assert island_film.record(prev, prev) == b""
    noisy = bytes(i % 5 == 0 for i in range(640))   # a run every fifth pixel: the shortest skips
    assert len(island_film.record(bytes(640), noisy)) <= 640 + 8
    assert island_film.record(bytes(640), bytes([1]) * 640) == b"\x00\x80\x05" + bytes([1]) * 640


# -- the cart ------------------------------------------------------------------

def _built(tmp_path, out):
    """The cart built once, without its film, then a copy a title in `out`
    ({title: (config, with the film)}) in a store; the workstation over it."""
    from runtime import wasm_host
    if not wasm_host.available():
        pytest.skip("no host wasm binding")
    root = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(root)
    built = str(tmp_path / "built.moy")
    try:
        wasm_cart.build(island_film.CART, built, [], signed=False)
    except wasm_cart.ToolchainMissing as exc:
        pytest.skip(str(exc))
    for n, (title, (cfg, stream)) in enumerate(sorted(out.items())):
        dst = os.path.join(root, "island_%d.moy" % n)
        shutil.copytree(built, dst)
        if stream:
            for name in (island_film.IDX, island_film.MFS):
                shutil.copy(os.path.join(stream, name), dst)
        mp = os.path.join(dst, "manifest.json")
        with open(mp) as f:
            man = json.load(f)
        man["id"], man["title"] = "local.island_%d" % n, title
        man["moybyte"]["config"] = cfg
        with open(mp, "w") as f:
            json.dump(man, f)
    return no_unlock_banner(host_app.build_workstation(root))


def _shown(ws, title, frames=3):
    """The canvas after `frames` frames of the cart `title`."""
    quiesce(ws)
    open_cart(ws, title)
    p = ws.run.player
    assert p.cart_error is None, p.cart_error
    drv = make_drv(ws)
    for _ in range(frames):
        drv.frame(_DT)
    assert p.cart_error is None, p.cart_error
    assert type(p.lua).__name__ == "WasmHostRun"
    px = bytes(ws.run.canvas._buf)
    ws.input.cart_quit = True
    for _ in range(2):
        drv.frame(_DT)
    return px


def _on_canvas(fb):
    """The viewer's frame `fb` as the canvas holds it: each index's colour."""
    import device_canvas
    wire = device_canvas._PAL565_WIRE_BUF
    return array("H", [wire[i] for i in fb]).tobytes()


def _ms(frame):
    """A time the cart's clock names `frame` at."""
    return (frame * 1000 + island_film.FPS - 1) // island_film.FPS


def test_the_cart_shows_the_viewers_frame_at_its_time(tmp_path, film):
    stream, reqs = film
    last = len(reqs) - 1
    offsets = island_film.header(_files(stream)[0])[4]
    cut = max(range(1, last + 1), key=lambda k: offsets[k + 1] - offsets[k])     # its longest frame
    at = {"first": 0, "second": 1, "mid": last // 2, "before": cut - 1, "cut": cut, "last": last}
    want = dict(zip(at, _viewer([reqs[k] for k in at.values()])))
    ws = _built(tmp_path, {"Island " + name: ({"at_ms": _ms(k)}, stream) for name, k in at.items()})
    try:
        for name, k in at.items():
            got = _shown(ws, "Island " + name)
            assert got == _on_canvas(want[name]), "%s: frame %d at %d ms" % (name, k, _ms(k))
    finally:
        ws.spine.exit()


def test_the_cart_on_its_own_clock_shows_a_frame_of_the_film(tmp_path, film):
    stream, _reqs = film
    ws = _built(tmp_path, {"Island": ({}, stream)})
    try:
        film_frames = {_on_canvas(fb) for fb in island_film.frames(*_files(stream))}
        assert _shown(ws, "Island", frames=6) in film_frames
    finally:
        ws.spine.exit()


def test_a_cart_with_no_stream_says_so(tmp_path):
    ws = _built(tmp_path, {"Island": ({}, None)})
    try:
        px = array("H", _shown(ws, "Island"))
        assert len(set(px)) == 2                    # the words on an empty frame
    finally:
        ws.spine.exit()


@pytest.mark.parametrize("env, fails", [({}, False), ({"CI": "true"}, True),
                                        ({"MOYBYTE_REQUIRE_NODE": "1"}, True)])
def test_no_node_is_a_warning_here_and_a_failure_where_the_suite_is_expected(monkeypatch, env, fails):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    for key in ("CI", "MOYBYTE_REQUIRE_NODE"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    if fails:
        with pytest.raises(pytest.fail.Exception, match="no node"):
            require_node()
    else:
        with pytest.warns(UserWarning, match="no node"), pytest.raises(pytest.skip.Exception):
            require_node()
    with pytest.raises(island_film.NodeMissing):
        island_film.viewer_shots()
