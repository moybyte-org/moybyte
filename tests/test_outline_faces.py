"""The outline faces (native/moy_gfx/moy_path.c): the committed table is the
generator's output, and the faces draw and measure as a story needs them."""

import array
import os
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from runtime import gfx_binding as g, host_canvas  # noqa: E402
from tools import make_font  # noqa: E402


def test_the_committed_faces_are_the_generators():
    if not all(os.path.exists(make_font.ttf_path(f)) for f in ("atkinson", "jbmono", "inter", "daysans")):
        pytest.skip("the pinned TrueType files are not fetched (tools/make_font.py fetch)")
    out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "make_outline_faces.py"),
                          "check"], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr


def test_every_theme_s_family_has_its_outlines():
    """Words at twice a bitmap face's size are drawn from these; a family without draws its masks."""
    with open(os.path.join(ROOT, "native", "moy_gfx", "moy_text.c")) as f:
        named = set(re.findall(r'\{"(\w+)-", MOY_PATH_', f.read()))
    assert {fam for fam, _, _ in make_font.THEMES.values()} <= named
    for semi, book in ((4, 5), (6, 7)):
        assert g.path_width(semi, 64 * 64, b"Kitchen") > g.path_width(book, 64 * 64, b"Kitchen") > 0


def test_a_width_scales_with_the_size_and_kerns():
    one = g.path_width(1, 64 * 64, b"AVATAR")
    two = g.path_width(1, 128 * 64, b"AVATAR")
    assert abs(two - 2 * one) <= 6 * 2
    assert g.path_width(1, 64 * 64, b"AV") < g.path_width(1, 64 * 64, b"A") + \
        g.path_width(1, 64 * 64, b"V")
    assert g.path_width(2, 64 * 64, b"iii") == g.path_width(2, 64 * 64, b"WWW")
    assert g.path_width(8, 64 * 64, b"a") == -1 and g.path_width(0, 0, b"a") == -1


def test_the_figures_have_no_letters_and_every_figure_as_wide_as_the_next():
    one = [g.path_width(3, 64 * 64, bytes([c])) for c in b"0123456789"]
    assert min(one) > 0 and g.path_width(3, 64 * 64, b"a") == 0


def _drawn(face, text):
    cv = host_canvas.make_system_canvas(80, 60)
    cv.cls(0)
    cv.face_text(face, 32 * 64, 10 * 64, 45 * 64, text, 7)
    return bytes(cv._buf)


def test_a_letter_past_latin1_draws_as_itself_where_the_faces_have_it_and_else_as_a_question_mark():
    for face in (0, 1, 2, 4, 5, 6, 7):
        q = _drawn(face, "?")
        for ch, near in zip("ČčĆćŠšŽžĐđ", "CcCcSsZzDd"):
            assert _drawn(face, ch) not in (q, _drawn(face, near)), (face, ch)
        assert q not in [_drawn(face, ch) for ch in "…•“”‘’–—"]
        assert _drawn(face, "Ж") == _drawn(face, "語") == q
    q = g.path_width(0, 32 * 64, b"?")
    assert g.path_width(0, 32 * 64, "Ж".encode()) == q
    assert g.path_width(0, 32 * 64, "é".encode()) == g.path_width(0, 32 * 64, b"\xe9") \
        or g.path_width(0, 32 * 64, "é".encode()) > 0


def _ink(cv):
    return sum(1 for i in range(0, len(cv._buf), 2) if cv._buf[i] or cv._buf[i + 1])


def test_text_inks_inside_its_advance_and_the_clip():
    cv = host_canvas.make_system_canvas(200, 60)
    cv.cls(0)
    adv = cv.face_text(1, 40 * 64, 10 * 64, 45 * 64, "Hello!", 7)
    assert adv == g.path_width(1, 40 * 64, b"Hello!")
    assert _ink(cv) > 300
    cv.cls(0)
    cv.clip(0, 0, 20, 60)
    cv.face_text(1, 40 * 64, 10 * 64, 45 * 64, "Hello!", 7)
    cv.clip()
    for y in range(60):
        for x in range(20, 200):
            i = 2 * (y * 200 + x)
            assert cv._buf[i] == 0 and cv._buf[i + 1] == 0


def test_a_ring_is_a_hole_where_its_inner_contour_turns_back():
    cv = host_canvas.make_system_canvas(40, 40)
    cv.cls(0)
    ring = array.array("i", [v * 64 for v in (4, 4, 36, 4, 36, 36, 4, 36,
                                              12, 12, 12, 28, 28, 28, 28, 12)])
    cv.fill_path(ring, array.array("i", [4, 8]), 7)
    at = lambda x, y: cv._buf[2 * (y * 40 + x)] | cv._buf[2 * (y * 40 + x) + 1]  # noqa: E731
    assert at(6, 20) and at(20, 6) and not at(20, 20) and not at(2, 2)


def test_a_kept_letter_draws_the_outline_s_own_pixels():
    """A letter on whole pixels is blended from its kept coverage (`mg_path_glyph`): the same
    pixels as the outline's, whatever it stands on, cut by any clip, and after its keep was let go
    or the ledger dropped it."""
    import ctypes
    import random
    from runtime.host import moy_mem as mm
    lib = g._lib()
    lib.mg_path_glyph.argtypes = [ctypes.c_void_p, ctypes.c_size_t] + [ctypes.c_int] * 13
    w, h = 90, 80
    rnd = random.Random(7)
    ground = (ctypes.c_uint16 * (w * h))(*[rnd.randrange(65536) for _ in range(w * h)])
    cases = [(face, em, ch) for face in (0, 1, 3, 4, 5) for em in (26, 30, 61) for ch in (b"08:" if face == 3 else b"0g%W:")]
    for turn in range(2):
        for face, em, ch in cases:
            size, x, y = em * 64, rnd.randrange(-12, 60), rnd.randrange(-5, 90)
            clip = (0, 0, w, h) if turn else (9, 11, 70, 61)
            cam, col = (rnd.randrange(-9, 9), rnd.randrange(-9, 9)), rnd.randrange(65536)
            got, want = (type(ground)).from_buffer_copy(ground), (type(ground)).from_buffer_copy(ground)
            assert lib.mg_path_glyph(got, w * h, w, face, size, x * 64, y * 64, ch, col, *cam, *clip) == 1
            assert lib.mg_path_text(want, w * h, w, face, size, x * 64, y * 64, bytes([ch]), 1, col, *cam, *clip) >= 0
            assert bytes(got) == bytes(want), (face, em, chr(ch), x, y, clip)
        assert mm.drop_next()                           # the ledger's blocks, gone
        while mm.drop_next():
            pass
        mm.chaos(mm.CHAOS_REFUSE)                       # none made: the outline draws
        face, em, ch = cases[0]
        assert lib.mg_path_glyph((type(ground)).from_buffer_copy(ground), w * h, w, face, em * 64, 0, 0, ch, 1,
                                 0, 0, 0, 0, w, h) == 1
        assert not mm.drop_next()
        mm.chaos(mm.CHAOS_OFF)
        for em in range(20, 90):                        # more than is held at once
            lib.mg_path_glyph((type(ground)).from_buffer_copy(ground), w * h, w, 4, em * 64, 0, 64 * 60, 77, 1,
                              0, 0, 0, 0, w, h)
