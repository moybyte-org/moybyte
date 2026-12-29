"""Host tests for native/moy_kernel/moy_boot_anim.c (Concept 6, Kinetic Block
Bridge): builds the portable C renderer through ctypes, verifies exact pixel
handover to moy_boot_logo_render on every console geometry and theme palette,
checks framebuffer bounds with patterned guards, and writes key-beat PNGs under
.build/boot_anim/.
"""

import ctypes
import os
import struct
import time
import zlib

import pytest

from runtime import native_build

ROOT = native_build.ROOT
KERNEL = os.path.join(ROOT, "native", "moy_kernel")
GFX = os.path.join(ROOT, "native", "moy_gfx")
LIBMOY = os.path.join(GFX, "libmoy")
SPINE = os.path.join(ROOT, "native", "moy_spine")
OUT_DIR = os.path.join(ROOT, ".build", "boot_anim")

u16, u32 = ctypes.c_uint16, ctypes.c_uint32

# Same console geometries as tests/test_moy_kernel.py:
# (logical w, h, rotation, byte-swapped framebuffer).
CONSOLES = {
    "tdeck": (320, 240, 0, 1),
    "guition_s3": (320, 480, 0, 1),
    "p4": (1024, 600, 0, 0),
    "guition_p4": (1280, 800, 270, 0),
    "elecrow_p4": (1024, 600, 0, 0),
}
BAND_ROWS = 8
SCRATCH = 12288

MOY_NIGHT = (u16 * 6)(0x0884, 0xEF9F, 0xA539, 0xB55E, 0x31CB, 0x31CB)


class Geom(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int) for n in ("w", "h", "fb_w", "fb_h", "rot", "swap", "touch")] \
        + [("band", ctypes.c_void_p), ("band_rows", ctypes.c_int),
           ("scratch", ctypes.c_void_p), ("scratch_n", ctypes.c_size_t),
           ("band_out", ctypes.c_void_p), ("band_ctx", ctypes.c_void_p)]


def _lib():
    so = native_build.build(
        "moy_boot_anim_host",
        os.path.join(KERNEL, "moy_boot_anim.c"),
        ["moy_boot_anim.h", "moy_boot.c", "moy_boot.h",
         "moy_recovery.c", "moy_recovery.h", "moy_crash.c", "moy_crash.h",
         "moy_scr.c", "moy_scr.h", "moy_path.c", "moy_path.h", "moy_path_faces.h", "moy_text.h",
         "moy_gfx_base.h", "moy_gfx_base.c",
         "moy_str.h", "moy_str.c", "moy_str_table.h", "moy_str_table.c",
         "moy.h", "moy_pixel.h", "moy_canvas.c", "moy_sprite.c", "moy_data.c"],
        os.path.join(ROOT, ".build", "host_boot_anim"),
        cflags=native_build.BASE_CFLAGS + ["-Wall", "-Wextra", "-Werror", "-DMOY_PIXEL_RGB565=1"],
        libmoy_dir=[KERNEL, GFX, LIBMOY, SPINE],
        link_flags=["-lm"],
    )
    if so is None:
        pytest.skip("no C compiler")
    lib = ctypes.CDLL(so)
    lib.moy_rgeom_init.argtypes = [ctypes.POINTER(Geom), ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int]
    lib.moy_boot_logo_render.argtypes = [ctypes.c_void_p, ctypes.POINTER(Geom), ctypes.c_void_p]
    lib.moy_boot_logo_render.restype = ctypes.c_int
    lib.moy_boot_anim_duration_ms.argtypes = []
    lib.moy_boot_anim_duration_ms.restype = u32
    lib.moy_boot_anim_done.argtypes = [u32]
    lib.moy_boot_anim_done.restype = ctypes.c_bool
    lib.moy_boot_anim_frame.argtypes = [ctypes.c_void_p, ctypes.POINTER(Geom),
                                        ctypes.c_void_p, u32]
    lib.moy_boot_anim_frame.restype = ctypes.c_int
    return lib


@pytest.fixture(scope="module")
def lib():
    return _lib()


_MEM = {}


def _geom(lib, w, h, rot, swap):
    g = Geom()
    lib.moy_rgeom_init(ctypes.byref(g), w, h, rot, swap)
    key = (w, rot)
    if key not in _MEM:
        _MEM[key] = ((u16 * (w * BAND_ROWS))(), (ctypes.c_uint64 * (SCRATCH // 8))())
    band, scratch = _MEM[key]
    if rot:
        g.band, g.band_rows = ctypes.addressof(band), BAND_ROWS
    g.scratch, g.scratch_n = ctypes.addressof(scratch), SCRATCH
    return g


def _rgb888_rows(fb, w, h, rot, swap):
    fw, fh = (h, w) if rot in (90, 270) else (w, h)
    rows = []
    for y in range(fh):
        row = bytearray(b"\0")
        base = y * fw
        for x in range(fw):
            p = fb[base + x]
            if swap:
                p = ((p >> 8) | (p << 8)) & 0xFFFF
            row.append(((p >> 11) & 31) * 255 // 31)
            row.append(((p >> 5) & 63) * 255 // 63)
            row.append((p & 31) * 255 // 31)
        rows.append(bytes(row))
    return fw, fh, rows


def _write_png(path, fb, w, h, rot=0, swap=0):
    fw, fh, rows = _rgb888_rows(fb, w, h, rot, swap)
    os.makedirs(os.path.dirname(path), exist_ok=True)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", fw, fh, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(b"".join(rows), 6))
                + chunk(b"IEND", b""))


def test_headless_build_compiles_without_raster():
    """Headless boards deny moy_gfx (MOY_KERNEL_SCR == 0): moy_boot_anim.c
    still compiles cleanly with its timing helpers and omits the raster."""
    so = native_build.build(
        "moy_boot_anim_headless",
        os.path.join(KERNEL, "moy_boot_anim.c"),
        ["moy_boot_anim.h", "moy_recovery.h", "moy_crash.h"],
        os.path.join(ROOT, ".build", "host_boot_anim_headless"),
        cflags=native_build.BASE_CFLAGS + ["-Wall", "-Wextra", "-Werror"],
        libmoy_dir=[KERNEL, SPINE],
    )
    if so is None:
        pytest.skip("no C compiler")
    headless = ctypes.CDLL(so)
    headless.moy_boot_anim_duration_ms.restype = u32
    headless.moy_boot_anim_done.argtypes = [u32]
    headless.moy_boot_anim_done.restype = ctypes.c_bool
    assert headless.moy_boot_anim_duration_ms() == 3800
    assert not headless.moy_boot_anim_done(0)
    assert headless.moy_boot_anim_done(3800)
    assert not hasattr(headless, "moy_boot_anim_frame")


def test_duration_and_done_contract(lib):
    dur = lib.moy_boot_anim_duration_ms()
    assert dur == 3800
    assert not lib.moy_boot_anim_done(0)
    assert not lib.moy_boot_anim_done(dur - 1)
    assert lib.moy_boot_anim_done(dur)
    assert lib.moy_boot_anim_done(dur + 2000)


@pytest.mark.parametrize("board", sorted(CONSOLES))
@pytest.mark.parametrize("theme_name,pal", [("day", None), ("night", MOY_NIGHT)])
def test_last_frame_matches_boot_logo_to_the_pixel(lib, board, theme_name, pal):
    """THE HANDOVER: on every console geometry (including rotated Guition P4
    and byte-swapped S3 panels) and on Moy Day or a stored theme palette, the
    final animation frame equals moy_boot_logo_render to the pixel."""
    w, h, rot, swap = CONSOLES[board]
    g = _geom(lib, w, h, rot, swap)
    n = g.fb_w * g.fb_h
    fb_anim = (u16 * n)()
    fb_logo = (u16 * n)()
    pal_ptr = ctypes.byref(pal) if pal is not None else None

    dur = lib.moy_boot_anim_duration_ms()
    assert lib.moy_boot_logo_render(fb_logo, ctypes.byref(g), pal_ptr) == 0
    assert lib.moy_boot_anim_frame(fb_anim, ctypes.byref(g), pal_ptr, dur) == 0
    assert bytes(fb_anim) == bytes(fb_logo), f"{board}/{theme_name}: final frame differs from logo"

    # Past-end timestamps stay locked on the exact handover frame.
    fb_past = (u16 * n)()
    assert lib.moy_boot_anim_frame(fb_past, ctypes.byref(g), pal_ptr, dur + 500) == 0
    assert bytes(fb_past) == bytes(fb_logo)


@pytest.mark.parametrize("rot", [90, 180, 270])
def test_rotation_matches_flat_logical_frame(lib, rot):
    """A turned panel draws the exact same 3D climax frame rotated through
    moy_scr's counter-clockwise PPA convention."""
    w, h = 320, 240
    g0 = _geom(lib, w, h, 0, 0)
    gr = _geom(lib, w, h, rot, 0)
    flat = (u16 * (w * h))()
    turned = (u16 * (gr.fb_w * gr.fb_h))()
    assert lib.moy_boot_anim_frame(flat, ctypes.byref(g0), None, 1920) == 0
    assert lib.moy_boot_anim_frame(turned, ctypes.byref(gr), None, 1920) == 0

    fw = gr.fb_w
    for y in range(0, h, 7):
        for x in range(0, w, 7):
            fx, fy = {90: (y, w - 1 - x), 180: (w - 1 - x, h - 1 - y),
                      270: (h - 1 - y, x)}[rot]
            assert turned[fy * fw + fx] == flat[y * w + x], (rot, x, y)
    assert sorted(turned) == sorted(flat)


def test_byte_swap_matches_canonical_frame(lib):
    w, h = 320, 240
    g0 = _geom(lib, w, h, 0, 0)
    g1 = _geom(lib, w, h, 0, 1)
    plain = (u16 * (w * h))()
    swapped = (u16 * (w * h))()
    assert lib.moy_boot_anim_frame(plain, ctypes.byref(g0), None, 1920) == 0
    assert lib.moy_boot_anim_frame(swapped, ctypes.byref(g1), None, 1920) == 0
    assert [((p >> 8) | (p << 8)) & 0xFFFF for p in swapped] == list(plain)


def test_every_frame_stays_inside_guarded_framebuffer(lib):
    """No frame writes a single word before or after the framebuffer on any
    console geometry or portrait geometry, verified with a patterned guard."""
    guard_words = 1024
    pattern = [(0xA55A if (i & 1) == 0 else 0x5AA5) ^ ((i * 131) & 0xFFFF)
               for i in range(guard_words)]
    beats = (0, 200, 420, 650, 800, 840, 1160, 1290, 1360, 1420, 1920,
             2550, 2900, 3450, 3500, 3550, 3800, 4500)
    geoms = list(CONSOLES.items()) + [("portrait", (240, 320, 0, 0))]

    for name, (w, h, rot, swap) in geoms:
        g = _geom(lib, w, h, rot, swap)
        n = g.fb_w * g.fb_h
        arena = (u16 * (guard_words + n + guard_words))()
        for i in range(guard_words):
            arena[i] = pattern[i]
            arena[guard_words + n + i] = pattern[i]
        fb_ptr = ctypes.addressof(arena) + guard_words * 2

        crcs = set()
        for t_ms in beats:
            rc = lib.moy_boot_anim_frame(fb_ptr, ctypes.byref(g), None, t_ms)
            assert rc == 0, (name, t_ms, rc)
            # Verify guard patterns untouched before and after the framebuffer.
            for i in range(guard_words):
                assert arena[i] == pattern[i], f"underrun on {name} at t={t_ms}ms idx={i}"
                assert arena[guard_words + n + i] == pattern[i], (
                    f"overrun on {name} at t={t_ms}ms idx={i}"
                )
            if t_ms in (420, 840, 1360, 1920, 3800):
                fb_bytes = ctypes.string_at(fb_ptr, n * 2)
                crcs.add(zlib.crc32(fb_bytes))
        assert len(crcs) == 5, f"{name}: key beats should be visually distinct"


def test_handover_transition_is_continuous(lib):
    """The last 3D frame (3500 ms, flatten=1) aligns cleanly onto moy_boot_logo_render
    (3800 ms) with no jump, colour cut, or layout shift."""
    for board in ("p4", "tdeck"):
        w, h, rot, swap = CONSOLES[board]
        g = _geom(lib, w, h, rot, swap)
        n = g.fb_w * g.fb_h
        f3d = (u16 * n)()
        f2d = (u16 * n)()
        assert lib.moy_boot_anim_frame(f3d, ctypes.byref(g), None, 3500) == 0
        assert lib.moy_boot_anim_frame(f2d, ctypes.byref(g), None, 3800) == 0
        # Almost all pixels match identically (only sub-pixel silhouette edges differ).
        diff = sum(1 for a, b in zip(f3d, f2d) if a != b)
        frac = diff / n
        assert frac < 0.015, f"{board}: handover diff too large ({diff} px = {frac:.3%})"


def test_render_key_beats_to_png_and_benchmark(lib):
    """Render Concept 6 key beats at 1024x600 (P4) and 320x240 (S3) to PNGs
    under .build/boot_anim/ for visual inspection, and time frames on the host."""
    os.makedirs(OUT_DIR, exist_ok=True)
    beats = (
        ("0420_roll", 420),
        ("0840_da", 840),
        ("1360_e3g3", 1360),
        ("1520_twirl", 1520),
        ("1920_b3_climax", 1920),
        ("3500_pre_handover", 3500),
        ("3650_handover", 3650),
        ("3800_final", 3800),
    )

    for tag, (w, h, rot, swap) in (("1024x600", CONSOLES["p4"]), ("320x240", CONSOLES["tdeck"])):
        g = _geom(lib, w, h, rot, swap)
        fb = (u16 * (g.fb_w * g.fb_h))()
        for label, t_ms in beats:
            assert lib.moy_boot_anim_frame(fb, ctypes.byref(g), None, t_ms) == 0
            path = os.path.join(OUT_DIR, f"{tag}_{label}.png")
            _write_png(path, fb, w, h, rot, swap)
            assert os.path.getsize(path) > 500

    # Also render a Moy Night climax frame to verify stored-theme adaptation.
    w, h, rot, swap = CONSOLES["p4"]
    g = _geom(lib, w, h, rot, swap)
    fb = (u16 * (g.fb_w * g.fb_h))()
    assert lib.moy_boot_anim_frame(fb, ctypes.byref(g), ctypes.byref(MOY_NIGHT), 1920) == 0
    _write_png(os.path.join(OUT_DIR, "1024x600_1920_night.png"), fb, w, h, rot, swap)

    # Quick host timing sanity check at peak complexity (1920 ms).
    for tag, (w, h, rot, swap), iters in (
        ("p4_1024x600", CONSOLES["p4"], 50),
        ("tdeck_320x240", CONSOLES["tdeck"], 200),
    ):
        g = _geom(lib, w, h, rot, swap)
        fb = (u16 * (g.fb_w * g.fb_h))()
        lib.moy_boot_anim_frame(fb, ctypes.byref(g), None, 1920)
        t0 = time.perf_counter()
        for _ in range(iters):
            lib.moy_boot_anim_frame(fb, ctypes.byref(g), None, 1920)
        ms = (time.perf_counter() - t0) * 1000.0 / iters
        assert ms < 50.0, f"{tag}: unexpected slow host frame ({ms:.2f} ms)"


# -- the boot chime (native/moy_kernel/moy_chime.c) --------------------------------

def test_still_frames_are_the_last_frame(lib):
    """From MOY_BOOT_ANIM_STILL_MS every frame is the last one, so the player
    draws it once and holds it (moy_boot_play.c)."""
    w, h, rot, swap = CONSOLES["tdeck"]
    g = _geom(lib, w, h, rot, swap)
    n = g.fb_w * g.fb_h
    still, last = (u16 * n)(), (u16 * n)()
    assert lib.moy_boot_anim_frame(still, ctypes.byref(g), None, 3550) == 0
    assert lib.moy_boot_anim_frame(last, ctypes.byref(g), None, 3800) == 0
    assert bytes(still) == bytes(last)


class Chime(ctypes.Structure):
    _fields_ = [("step", u32), ("frac", u32), ("next", u32), ("pred", ctypes.c_int32),
                ("idx", ctypes.c_int32), ("a", ctypes.c_int16), ("b", ctypes.c_int16)]


@pytest.fixture(scope="module")
def chime():
    so = native_build.build(
        "moy_chime_host",
        os.path.join(KERNEL, "moy_chime.c"),
        ["moy_chime.h", "moy_chime_data.h"],
        os.path.join(ROOT, ".build", "host_chime"),
        cflags=native_build.BASE_CFLAGS + ["-Wall", "-Wextra", "-Werror"],
        libmoy_dir=[KERNEL],
    )
    if so is None:
        pytest.skip("no C compiler")
    c = ctypes.CDLL(so)
    c.moy_chime_ms.restype = u32
    c.moy_chime_start.argtypes = [ctypes.POINTER(Chime), ctypes.c_int]
    c.moy_chime_mix.argtypes = [ctypes.POINTER(Chime), ctypes.c_void_p, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int]
    c.moy_chime_mix.restype = ctypes.c_bool
    return c


def _gen_chime():
    import importlib.util
    spec = importlib.util.spec_from_file_location("gen_chime", os.path.join(ROOT, "tools", "gen_chime.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _play(chime, rate, ch, level, block=256, base=None):
    """Every frame the chime adds at `rate`, `ch` channels, over `base`."""
    st = Chime()
    chime.moy_chime_start(ctypes.byref(st), rate)
    out = []
    for _ in range(10000):
        buf = (ctypes.c_int16 * (block * ch))(*([base or 0] * (block * ch)))
        more = chime.moy_chime_mix(ctypes.byref(st), buf, block, ch, level)
        out.extend(buf)
        if not more:
            return out
    raise AssertionError("the chime never ends")


def test_the_chime_header_is_the_recording():
    """moy_chime_data.h is GENERATED from chime_moy_chosen.wav: a recording
    changed without it, or a hand edit, fails here."""
    gen = _gen_chime()
    with open(gen.OUT) as f:
        assert f.read() == gen.render(), "run tools/gen_chime.py"


def test_the_chime_decodes_to_the_reference_at_its_own_rate(chime):
    """At 22,050 Hz mono and the full level the C decoder adds exactly the
    generator's reference decode, then silence, then ends; it keeps 30 dB of
    the recording through the coding."""
    gen = _gen_chime()
    pcm = gen.mono_22k()
    with open(gen.OUT) as f:
        text = f.read()
    data = bytes(int(x, 16) for x in text.split("{", 1)[1].split("}", 1)[0].replace(",", " ").split())
    ref = gen.adpcm_decode(data, len(pcm))
    out = _play(chime, 22050, 1, 7)
    assert out[:len(ref)] == ref
    assert not any(out[len(ref):])
    assert len(out) - len(ref) <= 256 + 2
    err = sum((a - b) ** 2 for a, b in zip(pcm, ref))
    sig = sum(a * a for a in pcm)
    assert 10 * __import__("math").log10(sig / err) > 30
    assert chime.moy_chime_ms() == 3000


def test_the_chime_follows_the_level_rate_and_channels(chime):
    """Level 0 adds nothing and still plays through; a stereo output twice the
    rate (the P4s') carries it twice as long, both channels alike, and a mix
    already loud saturates instead of wrapping."""
    assert not any(_play(chime, 22050, 1, 0))
    mono = _play(chime, 22050, 1, 7)
    st = _play(chime, 44100, 2, 7)
    left, right = st[0::2], st[1::2]
    assert left == right
    assert abs(len(left) - 2 * len(mono)) <= 2 * 256 + 4
    assert left[::2][1000:1010] == mono[1000:1010]
    half = _play(chime, 22050, 1, 3)
    peak = max(abs(x) for x in mono)
    assert abs(max(abs(x) for x in half) - peak * 3 // 7) <= 1
    loud = _play(chime, 22050, 1, 7, base=30000)
    assert max(loud) == 32767 and min(loud) >= -32768


@pytest.mark.parametrize("t_ms", (0, 840, 1920, 3500, 3800))
def test_an_unturned_frame_drawn_through_a_band_is_the_same(lib, t_ms):
    """The player draws through a band in internal SRAM (moy_boot_play.c) so
    the overdraw stays out of PSRAM: the picture is the one drawn in place."""
    w, h, rot, swap = CONSOLES["tdeck"]
    flat = _geom(lib, w, h, rot, swap)
    banded = _geom(lib, w, h, rot, swap)
    band = (u16 * (w * 16))()
    banded.band, banded.band_rows = ctypes.addressof(band), 16
    n = flat.fb_w * flat.fb_h
    a, b = (u16 * n)(), (u16 * n)()
    assert lib.moy_boot_anim_frame(a, ctypes.byref(flat), None, t_ms) == 0
    assert lib.moy_boot_anim_frame(b, ctypes.byref(banded), None, t_ms) == 0
    assert bytes(a) == bytes(b)


class _Scr(ctypes.Structure):
    _fields_ = [("fb", ctypes.c_void_p), ("fb_w", ctypes.c_int), ("w", ctypes.c_int),
                ("h", ctypes.c_int), ("rot", ctypes.c_int), ("swap", ctypes.c_int),
                ("band", ctypes.c_void_p), ("band_rows", ctypes.c_int),
                ("out", ctypes.c_void_p), ("out_ctx", ctypes.c_void_p),
                ("scratch", ctypes.c_void_p), ("scratch_n", ctypes.c_size_t),
                ("px", ctypes.c_void_p), ("stride", ctypes.c_int), ("y0", ctypes.c_int),
                ("y1", ctypes.c_int), ("dx0", ctypes.c_int), ("dx1", ctypes.c_int),
                ("fails", ctypes.c_int)]


class _Keep(ctypes.Structure):
    _fields_ = [("held", ctypes.c_bool), ("c1", u16), ("c2", u16),
                ("lo", ctypes.c_int16 * 80), ("hi", ctypes.c_int16 * 80)]


@pytest.mark.parametrize("board,targets", [("p4", 2), ("tdeck", 1), ("guition_p4", 2),
                                           ("guition_s3", 1)])
def test_a_kept_target_drawn_only_where_it_moved_is_every_frame(lib, board, targets):
    """A player keeps what each target holds (moy_boot_anim_keep_t): a P4's
    two scan buffers in turn, a bus panel's one glass. Drawn into a kept
    target, a frame paints of each band only the columns that moved since
    the target's last frame, and the target is then the frame to the pixel,
    at 60 a second and at an uneven cadence, through the colour fade and
    into the splash; most of the columns are never drawn."""
    w, h, rot, swap = CONSOLES[board]
    g = _geom(lib, w, h, rot, swap)
    band = (u16 * (w * 16))()
    g.band, g.band_rows = ctypes.addressof(band), 16
    lib.moy_boot_anim_frame_kept.argtypes = [ctypes.c_void_p, ctypes.POINTER(Geom),
                                             ctypes.c_void_p, u32, ctypes.POINTER(_Keep)]
    lib.moy_boot_anim_frame_kept.restype = ctypes.c_int
    n = g.fb_w * g.fb_h
    fbs = [(u16 * n)() for _ in range(targets)]
    keeps = [_Keep() for _ in range(targets)]
    want = (u16 * n)()
    full = _geom(lib, w, h, rot, swap)
    times = list(range(0, 3600, 17)) + [3700, 3800]
    times += [t + (t * 7919) % 23 for t in range(0, 3600, 41)]
    drawn = []

    @ctypes.CFUNCTYPE(None, ctypes.POINTER(_Scr), ctypes.c_void_p)
    def out(sp, ctx):
        s = sp.contents
        drawn.append(max(0, s.dx1 - s.dx0) * (s.y1 - s.y0))
        assert s.dx0 % 8 == 0 and (s.dx1 % 8 == 0 or s.dx1 == w)
        for j in range(s.y0, s.y1):
            if s.dx1 > s.dx0:
                ctypes.memmove(s.fb + (j * w + s.dx0) * 2, s.px + ((j - s.y0) * w + s.dx0) * 2,
                               (s.dx1 - s.dx0) * 2)

    for i, t in enumerate(times):
        k = i % targets
        assert lib.moy_boot_anim_frame_kept(fbs[k], ctypes.byref(g), None, t,
                                            ctypes.byref(keeps[k])) == 0
        assert lib.moy_boot_anim_frame(want, ctypes.byref(full), None, t) == 0
        assert bytes(fbs[k]) == bytes(want), (board, t)
    if rot:
        return
    g.band_out = ctypes.cast(out, ctypes.c_void_p)
    for i, t in enumerate(range(0, 3550, 17)):
        k = i % targets
        assert lib.moy_boot_anim_frame_kept(fbs[k], ctypes.byref(g), None, t,
                                            ctypes.byref(keeps[k])) == 0
        assert lib.moy_boot_anim_frame(want, ctypes.byref(full), None, t) == 0
        assert bytes(fbs[k]) == bytes(want), (board, t)
    assert sum(drawn) < 0.6 * w * h * len(range(0, 3550, 17))


def test_a_band_out_receives_every_row_once(lib):
    """Given a band output (moy_scr.h's `out`: a P4 copies each band to its
    scan buffer by DMA), every band reaches it, rows [y0, y1) in order, and
    together they are the frame; the framebuffer is not written."""
    w, h, rot, swap = CONSOLES["p4"]
    g = _geom(lib, w, h, rot, swap)
    rows = 16
    band = (u16 * (w * rows))()
    g.band, g.band_rows = ctypes.addressof(band), rows
    got = (u16 * (w * h))()
    spans = []

    @ctypes.CFUNCTYPE(None, ctypes.POINTER(_Scr), ctypes.c_void_p)
    def out(s, ctx):
        s = s.contents
        spans.append((s.y0, s.y1))
        n = (s.y1 - s.y0) * w
        ctypes.memmove(ctypes.addressof(got) + s.y0 * w * 2, s.px, n * 2)

    g.band_out = ctypes.cast(out, ctypes.c_void_p)
    fb = (u16 * (w * h))()
    assert lib.moy_boot_anim_frame(fb, ctypes.byref(g), None, 1920) == 0
    assert not any(fb)
    assert spans == [(y, min(y + rows, h)) for y in range(0, h, rows)]
    flat = _geom(lib, w, h, rot, swap)
    want = (u16 * (w * h))()
    assert lib.moy_boot_anim_frame(want, ctypes.byref(flat), None, 1920) == 0
    assert bytes(got) == bytes(want)


def test_a_turned_screen_through_two_bands_is_the_kernels_turn(lib):
    """A turned screen's band output may draw the next band into another
    buffer (moy_scr.h's `out`): the Guition P4's PPA turns one band into the
    scan buffer while the next is drawn into the other (moy_boot_play.c's
    band_turn). Each band placed where band_turn places it, rows become the
    columns from h - y1, turned counter-clockwise by 270, and the frame is
    the kernel's own turn of it."""
    w, h, rot, swap = CONSOLES["guition_p4"]
    g = _geom(lib, w, h, rot, swap)
    rows = 16
    bands = [(u16 * (w * rows))(), (u16 * (w * rows))()]
    g.band, g.band_rows = ctypes.addressof(bands[0]), rows
    fw, fh = g.fb_w, g.fb_h
    got = (u16 * (fw * fh))()
    used = []

    @ctypes.CFUNCTYPE(None, ctypes.POINTER(_Scr), ctypes.c_void_p)
    def out(sp, ctx):
        s = sp.contents
        k = int(s.band == ctypes.addressof(bands[1]))
        used.append(k)
        n = s.y1 - s.y0
        px = (u16 * (w * n)).from_address(s.px)
        bx = h - s.y1
        for j in range(n):
            for i in range(w):
                # the engine's 270: block row j, column i -> out (n - 1 - j, i)
                got[i * fw + bx + (n - 1 - j)] = px[j * w + i]
        s.band = ctypes.addressof(bands[k ^ 1])

    g.band_out = ctypes.cast(out, ctypes.c_void_p)
    fb = (u16 * (fw * fh))()
    assert lib.moy_boot_anim_frame(fb, ctypes.byref(g), None, 1920) == 0
    assert used[:4] == [0, 1, 0, 1]
    turned = _geom(lib, w, h, rot, swap)
    band = (u16 * (w * BAND_ROWS))()
    turned.band, turned.band_rows = ctypes.addressof(band), BAND_ROWS
    want = (u16 * (fw * fh))()
    assert lib.moy_boot_anim_frame(want, ctypes.byref(turned), None, 1920) == 0
    assert bytes(got) == bytes(want)
