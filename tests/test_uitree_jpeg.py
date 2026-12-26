"""A page's JPEG (native/moy_uitree/moy_uitree_jpeg.c): the picture it shows,
and what a file that is none, a damaged one and one that never ends come to."""

import io
import os
import shutil
import struct
import subprocess

import pytest

Image = pytest.importorskip("PIL.Image")
ImageDraw = pytest.importorskip("PIL.ImageDraw")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CC = shutil.which("gcc") or shutil.which("cc")
pytestmark = pytest.mark.skipif(CC is None, reason="no C compiler")


@pytest.fixture(scope="module")
def tool(tmp_path_factory):
    out = str(tmp_path_factory.mktemp("jpeg") / "jpeg")
    inc = ["-I" + os.path.join(ROOT, "native", d) for d in ("moy_uitree", "moy_ui", "moy_gfx", "moy_spine")]
    subprocess.run([CC, "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined",
                    "-fno-sanitize-recover=all", *inc, os.path.join(ROOT, "tests", "jpeg_harness.c"), "-o", out], check=True)
    return out


def art(w, h):
    im = Image.new("RGB", (w, h), (40, 90, 160))
    d = ImageDraw.Draw(im)
    for y in range(h):
        d.line((0, y, w, y), fill=(40 + 180 * y // h, 90, 160 - 100 * y // h))
    d.ellipse((w // 4, h // 4, w // 2, h // 2), fill=(250, 220, 60))
    d.rectangle((w * 5 // 8, h // 8, w * 7 // 8, h * 7 // 8), fill=(20, 30, 40))
    return im


def jpeg(im, **kw):
    b = io.BytesIO()
    im.save(b, "JPEG", **dict({"quality": 90}, **kw))
    return b.getvalue()


def run(tool, tmp_path, data, w, h, *more):
    p = tmp_path / "f.jpg"
    p.write_bytes(data)
    r = subprocess.run([tool, str(w), str(h), str(p), *map(str, more)], capture_output=True, timeout=120)
    assert r.returncode == 0, r.stderr.decode()[-1500:]
    line, _, px = r.stdout.partition(b"\n")
    return line.decode(), px


def shown(px, w, h):
    im = Image.new("RGB", (w, h))
    im.putdata([((v >> 11) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31)
                for v in struct.unpack("<%dH" % (w * h), px)])
    return im


@pytest.mark.parametrize("size,at", [((640, 640), (190, 190)), ((300, 300), (190, 190)), ((640, 480), (100, 160)),
                                     ((97, 131), (64, 64)), ((64, 64), (150, 90)), ((1600, 1600), (40, 40))])
@pytest.mark.parametrize("kind", ["4:4:4", "4:2:2", "4:2:0", "grey", "restarts"])
def test_the_middle_of_it_fills_the_size_it_is_shown_at(tool, tmp_path, size, at, kind):
    im = art(*size)
    if kind == "grey":
        im = im.convert("L")
    data = jpeg(im, **{"restarts": {"restart_marker_blocks": 5}, "grey": {}}.get(kind, {"subsampling": kind}))
    line, px = run(tool, tmp_path, data, *at)
    assert line.split()[:2] == ["0", "2"], line
    w, h = at
    k = min(size[0] / w, size[1] / h)
    box = ((size[0] - k * w) / 2, (size[1] - k * h) / 2, (size[0] + k * w) / 2, (size[1] + k * h) / 2)
    want = im.convert("RGB").resize(at, Image.BOX, box=box).convert("RGB")
    a, b = shown(px, w, h).tobytes(), want.tobytes()
    assert sum(abs(x - y) for x, y in zip(a, b)) / len(a) < 7


def test_what_it_does_not_read_costs_no_memory(tool, tmp_path):
    good = jpeg(art(64, 64))
    at = good.index(b"\xff\xc0") + 5

    def sized(w, h):
        return good[:at] + struct.pack(">HH", h, w) + good[at + 4:]
    for data, why in ((jpeg(art(64, 64), progressive=True), "a progressive JPEG"),
                      (sized(65535, 65535), "a JPEG of 65535x65535"), (sized(0, 64), "a JPEG of 0x64"),
                      (sized(1601, 64), "a JPEG of 1601x64"), (good[:at], "a damaged JPEG"),
                      (good[:4], "a damaged JPEG"), (b"\xff\xd8\xff" + b"\xff" * 400, "a damaged JPEG"),
                      (b"GIF89a" * 9, "not a JPEG"), (b"", "not a JPEG")):
        line, _ = run(tool, tmp_path, data, 90, 90)
        assert line.startswith("1 0 " + why), line


def test_one_cut_short_is_no_picture_and_one_without_an_end_is_one(tool, tmp_path):
    good = jpeg(art(320, 320))
    assert good.endswith(b"\xff\xd9")
    assert run(tool, tmp_path, good[:len(good) * 2 // 3], 90, 90)[0].endswith("a damaged JPEG")
    # its data ends at a marker: the rest is the decoder's own filling, and it stops with the picture
    assert run(tool, tmp_path, good[:len(good) * 2 // 3] + b"\xff\xd9", 90, 90)[0][0] in "01"
    assert run(tool, tmp_path, good + b"\0" * 5000, 90, 90)[0][0] == "0"


@pytest.mark.parametrize("seed", range(6))
def test_cut_and_flipped_files_end_cleanly(tool, tmp_path, seed):
    """Under the sanitizers: no byte outside its buffers, none kept, whatever the file says."""
    im = art(96, 80)
    data = [jpeg(im), jpeg(im, subsampling="4:2:0"), jpeg(im.convert("L")), jpeg(im, restart_marker_blocks=3),
            jpeg(im, optimize=True, quality=30), jpeg(im, progressive=True)][seed]
    line, _ = run(tool, tmp_path, data, [40, 96, 17, 130, 1, 60][seed], [40, 80, 60, 90, 1, 45][seed], seed + 1, 3000)
    ok, refused = map(int, line.split())
    assert ok + refused == 3000 and refused > 0 and (ok > 0 or seed == 5)
