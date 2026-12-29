"""The page's boot animation (firmware/web_runner/boot_anim.js) draws the
kernel's (native/moy_kernel/moy_boot_anim.c) to the pixel: every frame of
the timeline on the glasses a page lays out (the handheld's, a phone's, the
Guition S3's, the desk's at several sizes and a portrait one), on the light,
the dark and the derived palettes, each frame's sha1 against the C built
with MicroPython's lib/libm float functions (the ones every tier computes
alike). And its progress bar is the splash's own (moy_scr.c's
splash_paint with a permille), drawn where the splash without one has its
wordmark, so the logo keeps its place.

Needs node, a C compiler and a MicroPython tree's lib/libm (the unix build's,
`make unix-micropython`, or the browser build's); under CI a missing one fails.
"""

import ctypes
import hashlib
import json
import os
import shutil
import subprocess

import pytest

from runtime.host import native_build

ROOT = native_build.ROOT
KERNEL = os.path.join(ROOT, "native", "moy_kernel")
GFX = os.path.join(ROOT, "native", "moy_gfx")
LIBMOY = os.path.join(GFX, "libmoy")
SPINE = os.path.join(ROOT, "native", "moy_spine")
RUNNER = os.path.join(ROOT, "firmware", "web_runner")
LIBM_TREES = (os.path.join(ROOT, ".build", "unix_micropython", "micropython", "lib", "libm"),
              os.path.join(RUNNER, ".build", "micropython", "lib", "libm"))
# The float functions a frame calls, as the kernel's micropython.mk compiles them.
LIBM = ["sf_sin.c", "sf_cos.c", "sf_tan.c", "kf_sin.c", "kf_cos.c", "kf_tan.c",
        "ef_rem_pio2.c", "kf_rem_pio2.c", "math.c", "fdlibm.h", "libm.h"]

u16 = ctypes.c_uint16
DAY = (0xEF7E, 0x10A3, 0x5B2F, 0x49FA, 0xB5B8, 0xB5B8)
NIGHT = (0x0884, 0xEF9F, 0xA539, 0xB55E, 0x52AF, 0x52AF)
LIGHT = (0xFFFF, 0x0000, 0x7BEF, 0x001F, 0xC618, 0x8410)    # light, not Moy Day, edged
PALS = {"day": DAY, "night": NIGHT, "light": LIGHT}
# (w, h, every how many ms): the handheld, a phone held sideways (240 tall at
# its aspect), the Guition S3, the desk, a wide desk and a portrait window.
GLASSES = [(320, 240, 5), (427, 240, 10), (480, 320, 10), (1024, 600, 25),
           (1366, 705, 50), (700, 900, 50)]
BEATS = (0, 1, 499, 500, 799, 800, 801, 1160, 1290, 1420, 1460, 2520, 2550, 3000,
         3549, 3550, 3800, 4000)

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


class Geom(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int) for n in ("w", "h", "fb_w", "fb_h", "rot", "swap", "touch")] \
        + [("band", ctypes.c_void_p), ("band_rows", ctypes.c_int),
           ("scratch", ctypes.c_void_p), ("scratch_n", ctypes.c_size_t),
           ("band_out", ctypes.c_void_p), ("band_ctx", ctypes.c_void_p)]


def _libm():
    env = os.environ.get("MOYBYTE_MPY_LIBM")
    for d in ((env,) if env else LIBM_TREES):
        if d and all(os.path.isfile(os.path.join(d, n)) for n in LIBM):
            return d
    if os.environ.get("CI") or os.environ.get("MOYBYTE_REQUIRE_UNIX_MP"):
        pytest.fail("no MicroPython lib/libm: run `make unix-micropython`")
    pytest.skip("no MicroPython lib/libm (make unix-micropython)")


@pytest.fixture(scope="module")
def lib():
    libm = _libm()
    so = native_build.build(
        "moy_boot_anim_libm",
        os.path.join(KERNEL, "moy_boot_anim.c"),
        ["moy_boot_anim.h", "moy_boot.c", "moy_boot.h", "moy_libm.h",
         "moy_recovery.c", "moy_recovery.h", "moy_crash.c", "moy_crash.h",
         "moy_scr.c", "moy_scr.h", "moy_path.c", "moy_path.h", "moy_path_faces.h", "moy_text.h",
         "moy_gfx_base.h", "moy_gfx_base.c",
         "moy_str.h", "moy_str.c", "moy_str_table.h", "moy_str_table.c",
         "moy.h", "moy_pixel.h", "moy_canvas.c", "moy_sprite.c", "moy_data.c"] + LIBM,
        os.path.join(ROOT, ".build", "host_boot_anim_libm"),
        # No builtins: gcc would fold a sinf and a cosf of one angle into the
        # C library's sincosf. -Bsymbolic: the frame calls lib/libm's, never
        # the process's libm.
        cflags=native_build.BASE_CFLAGS + ["-DMOY_PIXEL_RGB565=1", "-fno-builtin",
                                           "-ffp-contract=off", "-include", "moy_libm.h",
                                           "-w"],
        libmoy_dir=[KERNEL, GFX, LIBMOY, SPINE, libm],
        link_flags=["-Wl,-Bsymbolic", "-lm"],
    )
    if so is None:
        pytest.skip("no C compiler")
    lib = ctypes.CDLL(so)
    lib.moy_boot_anim_frame.argtypes = [ctypes.c_void_p, ctypes.POINTER(Geom),
                                        ctypes.c_void_p, ctypes.c_uint32]
    lib.moy_boot_anim_frame.restype = ctypes.c_int
    lib.moy_splash_buf.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p,
                                   ctypes.c_size_t]
    lib.moy_splash_buf.restype = ctypes.c_int
    return lib


_SCRATCH = (ctypes.c_uint64 * (65536 // 8))()


def _c_frame(lib, w, h, pal, t):
    g = Geom()
    g.w = g.fb_w = w
    g.h = g.fb_h = h
    g.scratch, g.scratch_n = ctypes.addressof(_SCRATCH), ctypes.sizeof(_SCRATCH)
    fb = (u16 * (w * h))()
    assert lib.moy_boot_anim_frame(fb, ctypes.byref(g), (u16 * 6)(*pal), t) == 0
    return fb


def _c_splash(lib, w, h, pal, pm):
    fb = (u16 * (w * h))()
    assert lib.moy_splash_buf(fb, w * h, w, 0, 0, w, h, 0, (u16 * 6)(*pal), pm, None, 0) == 0
    return fb


def _js(frames, raw=None):
    job = {"frames": frames}
    if raw:
        job["raw"] = raw
    r = subprocess.run(["node", "boot_anim_test.mjs"], cwd=RUNNER, input=json.dumps(job),
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-3000:]
    return r.stdout.split()


def _differs(a, b, w):
    bad = [i for i in range(len(a)) if a[i] != b[i]]
    return "%d pixels differ, the first at (%d, %d): C %04x, JS %04x" % (
        len(bad), bad[0] % w, bad[0] // w, a[bad[0]], b[bad[0]])


def _js_frame(tmp_path, job):
    raw = str(tmp_path / "frame.raw")
    _js([job], raw)
    with open(raw, "rb") as f:
        data = f.read()
    return (u16 * (len(data) // 2)).from_buffer_copy(data)


@pytest.mark.parametrize("glass", GLASSES, ids=["%dx%d" % g[:2] for g in GLASSES])
def test_every_frame_is_the_kernels(lib, tmp_path, glass):
    w, h, step = glass
    times = sorted(set(range(0, 3800, step)) | set(BEATS))
    jobs = [{"w": w, "h": h, "pal": list(pal), "t": t} for pal in PALS.values() for t in times]
    got = _js(jobs)
    assert len(got) == len(jobs)
    for job, sha in zip(jobs, got):
        fb = _c_frame(lib, w, h, job["pal"], job["t"])
        if hashlib.sha1(bytes(fb)).hexdigest() != sha:
            js = _js_frame(tmp_path, job)
            pytest.fail("%dx%d at %d ms on %s: %s" % (w, h, job["t"], job["pal"],
                                                      _differs(fb, js, w)))


@pytest.mark.parametrize("glass", GLASSES, ids=["%dx%d" % g[:2] for g in GLASSES])
def test_the_bar_is_the_splashs_under_a_logo_that_stays(lib, tmp_path, glass):
    """The bar's pixels are the splash's with a permille, moved up by what
    the bar adds to its block; everything else is the splash without one."""
    w, h, _ = glass
    for name, pal in PALS.items():
        still = _c_frame(lib, w, h, pal, 3550)
        for pm in (0, 1, 250, 999, 1000):
            barred = _c_splash(lib, w, h, pal, pm)
            desk = w >= 800 or (w >= 600 and h >= 800)
            scale = max(3, min(w, h) // 56)
            n = 16 * scale
            cap = ((40 if desk else (26 if w > 320 else 22)) * 7 + 5) // 10
            block = n + n // 4 + cap
            shift = (h - block) // 2 - (h - block - (34 if desk else 22)) // 2
            y = (h - block) // 2 + block + (28 if desk else 18)
            th = 6 if desk else 4
            want = (u16 * (w * h))()
            ctypes.memmove(want, still, ctypes.sizeof(want))
            for row in range(y, y + th):
                src = (row - shift) * w
                for x in range(w):
                    want[row * w + x] = barred[src + x]
            js = _js_frame(tmp_path, {"w": w, "h": h, "pal": list(pal), "pm": pm})
            assert bytes(js) == bytes(want), "%dx%d %s at %d: %s" % (
                w, h, name, pm, _differs(want, js, w))


def test_a_first_start_plays_on_moys_splash(lib):
    """Before any console has kept its palette, the page's start draws on
    Moy Day's splash or Moy Night's (MoyBoot.DAY, NIGHT): the themes'."""
    from runtime import chrome, console
    r = subprocess.run(["node", "-e", "require('vm').runInThisContext(require('fs').readFileSync("
                        "'boot_anim.js', 'utf-8')); console.log(JSON.stringify("
                        "[MoyBoot.DAY, MoyBoot.NIGHT]))"],
                       cwd=RUNNER, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    day, night = json.loads(r.stdout)
    assert bytes((u16 * 6)(*day)) == console.splash_pal(chrome.theme_colors("moy", "light"))
    assert bytes((u16 * 6)(*night)) == console.splash_pal(chrome.theme_colors("moy", "dark"))
    assert bytes((u16 * 6)(*day)) == bytes((u16 * 6).in_dll(lib, "moy_splash_day"))


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_pages_paint_the_splash_s_ground_before_their_first_frame():
    """Until its script draws the start's first frame, a page shows the
    ground of the splash its scheme picks: the loader's body (--b) and the
    console page's canvas (--cv), MoyBoot.DAY's first word under a light
    scheme and NIGHT's under a dark one, as MoyBoot.rgba expands them."""
    r = subprocess.run(["node", "-e", "require('vm').runInThisContext(require('fs').readFileSync("
                        "'boot_anim.js', 'utf-8')); const o = new Uint32Array(2); "
                        "MoyBoot.rgba([MoyBoot.DAY[0], MoyBoot.NIGHT[0]], o); "
                        "console.log(JSON.stringify(Array.from(o)))"],
                       cwd=RUNNER, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    day, night = ("#%02x%02x%02x" % (p & 255, p >> 8 & 255, p >> 16 & 255)
                  for p in json.loads(r.stdout))
    loader = open(os.path.join(RUNNER, "loader.html"), encoding="utf-8").read()
    light_root, dark = loader.split("@media(prefers-color-scheme:dark)", 1)
    assert "--b:%s;" % day in light_root.split(":root{", 1)[1].split("}", 1)[0]
    assert "--b:%s;" % night in dark.split("}", 1)[0]
    assert "background:var(--b)" in loader
    core = open(os.path.join(RUNNER, "page_core.html"), encoding="utf-8").read()
    assert core.count("--cv:%s;" % night) == 1 and core.count("--cv:%s;" % day) == 2
    assert ":root{--pg:#0b0f1a;--cv:%s;" % night in core
    assert "background:var(--cv)" in core
