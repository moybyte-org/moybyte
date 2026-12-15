"""A cart's paint images in one file, images.moypak (runtime/carts/moyimg.py,
docs/moy_cart_api.md "Images"):

  * the pack holds each .moyimg whole behind a directory, and its reader
    answers a reference per image, reading only that image's bytes;
  * a cart's `images` holds a loose images/<name>.moyimg as its text and a
    packed one as its reference, the loose one winning a name both have;
  * every tier draws a packed image as it draws the loose one: Python's
    image(name), a Lua run's (whose C reads it from the pack at each decode,
    so a decode past the cache's budget reads it again) and a compiled run's
    moybyte.images;
  * a pack that is no pack, or torn, is fewer images, never a failure.
"""

import os
import shutil

import pytest

from runtime import host_app, host_canvas
from runtime import lua_binding as lb
from runtime.cart_api import make_api
from runtime.input import InputState
from runtime.lua_ext import run_prelude
from runtime.moyimg import PACK_FILE, decode_moyimg, encode_moyimg, image_text, pack_images

W, H = 64, 40
PW, PH = 9, 7


def _texts(n=3):
    return {"p%d" % k: encode_moyimg(PW, PH, bytes((x * 5 + y * 3 + k * 11) % 60 + 1
                                                   for y in range(PH) for x in range(PW)))
            for k in range(n)}


def _cart(tmp_path, texts, loose=()):
    """A Lua cart folder whose images are packed, but `loose`'s, which are
    images/<name>.moyimg files (as they are and in the pack too)."""
    d = tmp_path / "carts" / "packed.moy"
    (d / "images").mkdir(parents=True)
    (d / "manifest.json").write_text('{"format": "moy-1", "title": "Packed", "runtime": "lua", '
                                     '"main": "main.lua", "extensions": ["moybyte.images"]}')
    (d / "main.lua").write_text("function _draw() end\n")
    (d / PACK_FILE).write_bytes(pack_images(sorted(texts.items())))
    for name in loose:
        (d / "images" / (name + ".moyimg")).write_text(texts[name])
    return str(d)


def _refs(folder):
    """The cart's packed images: the references its load answers (the pack's
    directory read in C, native/moy_store/moy_cat.c)."""
    imgs = host_app.moy_carts.load(folder)["images"]
    return {k: v for k, v in imgs.items() if isinstance(v, tuple)}


def test_the_pack_answers_a_reference_per_image_and_reads_only_its_bytes(tmp_path):
    texts = _texts()
    folder = _cart(tmp_path, texts)
    refs = _refs(folder)
    assert sorted(refs) == sorted(texts)
    data = (tmp_path / "carts" / "packed.moy" / PACK_FILE).read_bytes()
    for name, (f, at, n) in refs.items():
        assert f == folder and data[at:at + n] == texts[name].encode()
        assert image_text(refs[name]) == texts[name].encode()
        assert decode_moyimg(refs[name]) == decode_moyimg(texts[name])
    os.remove(os.path.join(folder, PACK_FILE))
    assert _refs(folder) == {}, "no pack: no images"


@pytest.mark.parametrize("cut", [0, 5, 12, 40, -10])
def test_a_torn_or_foreign_pack_is_fewer_images(tmp_path, cut):
    texts = _texts()
    folder = _cart(tmp_path, texts)
    p = os.path.join(folder, PACK_FILE)
    with open(p, "rb") as f:
        data = f.read()
    with open(p, "wb") as f:
        f.write(data[:cut] if cut else b"not a pack at all")
    refs = _refs(folder)
    assert set(refs) < set(texts)
    for ref in refs.values():
        assert decode_moyimg(ref) is not None


def test_a_carts_images_are_its_loose_texts_and_its_packs_references(tmp_path):
    texts = _texts()
    other = encode_moyimg(2, 2, bytes([1, 2, 3, 4]))
    folder = _cart(tmp_path, texts, loose=("p1",))
    with open(os.path.join(folder, "images", "p1.moyimg"), "w") as f:
        f.write(other)
    imgs = host_app.moy_carts.load(folder)["images"]
    assert imgs["p1"] == other, "the loose image wins its name"
    assert isinstance(imgs["p0"], tuple) and isinstance(imgs["p2"], tuple)
    assert decode_moyimg(imgs["p2"]) == decode_moyimg(texts["p2"])


def _python_drawn(images, names):
    cv = host_canvas.make_canvas(W, H)
    ns = make_api(cv, InputState(), {}, images=images)
    cv.cls(0)
    for i, name in enumerate(names):
        ns["sspr"](ns["image"](name), 0, 0, PW, PH, i * (PW + 1), 3, PW * 2, PH * 2, -1, i % 2)
    return bytes(cv._buf)


def test_python_draws_a_packed_image_as_the_loose_one(tmp_path):
    texts = _texts()
    refs = _refs(_cart(tmp_path, texts))
    assert _python_drawn(refs, sorted(texts)) == _python_drawn(texts, sorted(texts))


needs_lua = pytest.mark.skipif(not lb.HostLuaRun.available(),
                               reason="no C compiler for the host lua binding")


@needs_lua
def test_a_lua_run_draws_a_packed_image_and_reads_it_again_past_its_budget(tmp_path):
    texts = _texts(4)
    refs = _refs(_cart(tmp_path, texts))
    names = sorted(texts)
    want = {}
    for name in names:
        want[name] = _python_drawn(texts, [name])
    canvas = host_canvas.make_canvas(W, H)
    make_api(canvas, InputState(), {})
    run = lb.HostLuaRun(canvas._buf, W, H, wire=canvas._wire)
    budget = run.image_cache()
    try:
        for name in names:
            run.image_put(name, refs[name])
        assert run_prelude(run.exec) is None
        run.image_cache(PW * PH + 1)          # this tick's and the last one's images alone
        assert run.exec("I = {}\nN = 'p0'\nfunction _draw()\n  cls(0)\n"
                        "  I[N] = I[N] or image(N)\n"
                        "  sspr(I[N], 0, 0, %d, %d, 0, 3, %d, %d, -1, 0)\nend\n"
                        % (PW, PH, PW * 2, PH * 2), "@probe") is None
        for name in names + names:
            assert run.exec("N = %r" % name, "@probe") is None
            assert run.tick(1 / 30) is None
            assert run.image_held() <= 2 * (PW * PH + 1)
            assert bytes(canvas._buf) == want[name], name
    finally:
        run.image_cache(budget)
        run.close()


def test_a_compiled_run_places_a_packed_paint_image(tmp_path):
    """tests/test_wasm_game_ext.py's game with its images/ packed: the same pixels."""
    import test_wasm_game_ext as g
    ws = g._ws(tmp_path)
    folder = os.path.join(str(tmp_path / "carts"), "game_ext.moy")
    d = os.path.join(folder, "images")
    items = []
    for n in sorted(os.listdir(d)):
        with open(os.path.join(d, n)) as f:
            items.append((n[:-len(".moyimg")], f.read()))
    with open(os.path.join(folder, PACK_FILE), "wb") as f:
        f.write(pack_images(items))
    shutil.rmtree(d)
    from ws_helpers import make_drv, open_cart
    open_cart(ws, "Game Ext Wasm")
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    assert all(isinstance(v, tuple) for v in ws.run.project.images.values())
    drv = make_drv(ws)
    for _ in range(3):
        drv.frame(g._DT)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    try:
        g.test_a_compiled_game_places_its_paint_image((ws, drv))
    finally:
        ws.spine.exit()
