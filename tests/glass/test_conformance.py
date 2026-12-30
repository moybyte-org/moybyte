"""The C build on the chip against the host's: the painter, the sprites,
the picker kernel, the last-frame shifts, fonts, layouts, themes and the
glyph lane, each a corpus the host's frame is the reference for."""

import glass
from glass import needs, chaos
from on_glass import (FONT_PROBE, GLYPH_CASES, PAINTER_SCENES, SPRITE_FIXTURE, SPRITE_SCENES,
                      _SPRITE_THEME, _home_desk, _painter_src, font_answer,
                      font_corpus, known_look, painter_host_frames, sprite_host_frames)


_PAINTER_HELPER = """
import ui_draw, chrome, moy_ui, device_canvas, binascii
def _paint_scene(src, rect):
    cv = (ws.sys_canvas or ws.run.canvas).new_layer(16, 12)
    try:
        assert moy_ui.theme_install(src)[0] == 0
        ui_draw.use_shape('painted')
        cv.cls(9)
        assert ui_draw.paint(cv, chrome.theme_colors('night'), rect, 'desk')
        px = device_canvas.to_indices(cv._buf, cv._wire)
        return binascii.hexlify(bytes(px)).decode()
    finally:
        cv.release()
        ui_draw.use_shape(ws.look.theme_name)
"""


def painter_matches_host(board):
    """Every painter scene, painted by this board's moy_ui into a scratch
    layer and read back as palette indices, is the host's frame byte for
    byte: the painter, its corner masks and the pattern lane are one C body
    on every tier. The live theme's shape is put back after each scene."""
    want = painter_host_frames()
    board.pyexec(_PAINTER_HELPER, strict=True)
    for (text, metrics, rect), frame in zip(PAINTER_SCENES, want):
        got = board.pyval("ws._g['_paint_scene'](%r, %r)" % (_painter_src(text, metrics), rect),
                          strict=True)
        assert bytes.fromhex(got) == frame, (text, metrics, rect)
    import moy_ui
    name = board.pyval("ws.look.theme_name", strict=True)
    assert board.pyval("__import__('moy_ui').theme_shape(%r)[2]" % name,
                       strict=True) == moy_ui.theme_shape(name)[2]


_SPRITE_HELPER = """
import ui_draw, chrome, moy_ui, device_canvas, binascii
def _scale(cv, fs):
    cv.font_scale = fs
    cv._gate_state[device_canvas._ST_FONT_SCALE] = fs
def _sprite_scene(src, what, args, fs):
    sheet = _SPRITE_SHEET
    cv = (ws.sys_canvas or ws.run.canvas).new_layer(48, 40)
    was = getattr(cv, 'font_scale', 1)
    try:
        assert moy_ui.theme_install(src)[0] == 0
        ui_draw.use_shape('spr')
        ui_draw.use_depth('spr', False)
        assert ui_draw.sheet_load(sheet) == 0
        _scale(cv, fs)
        th = chrome.theme_colors('spr')
        cv.cls(9)
        if what == 'paint':
            assert ui_draw.paint(cv, th, args[2], args[0], args[1])
        else:
            ui_draw.frame(cv, th, args[0], args[1], '', args[2], True, fs)
        px = device_canvas.to_indices(cv._buf, cv._wire)
        return binascii.hexlify(bytes(px)).decode()
    finally:
        _scale(cv, was)
        cv.release()
        chrome.forget_themes()
        ws.look._sheet_key = None
        ws.look.set_theme(ws.look.theme_name, persist=False)
"""


def sprites_match_host(board):
    """Every sprite scene, drawn by this board's moy_ui from the fixture
    sheet into a scratch layer and read back as palette indices, is the
    host's frame byte for byte: the sheet reader, the slot table and the
    blit are one C body on every tier. Each scene draws in the fixture
    theme's shape and depth (none), whatever the live theme's are; the live
    theme, its shape, depth and sheet are put back after each scene."""
    want = sprite_host_frames()
    with open(SPRITE_FIXTURE, "rb") as f:
        sheet = f.read()
    board.pyexec("_SPRITE_SHEET = %r\n" % sheet + _SPRITE_HELPER, strict=True)
    for (what, args, fs), frame in zip(SPRITE_SCENES, want):
        got = board.pyval("ws._g['_sprite_scene'](%r, %r, %r, %r)"
                          % (_SPRITE_THEME, what, args, fs), strict=True)
        assert bytes.fromhex(got) == frame, (what, args, fs)


# The picker kernel's cases, run as this text on the host and on a board: a
# sheet from an LCG both tiers compute, then per case the same ground, state
# and call drawn through sspr into one layer and blit_indices_scale into
# another. A case answers whether the two layers are byte-equal on that tier,
# and the crc32 of the scaled one's palette indices, which the host's must
# equal.
_PICKER_CASES = """
import binascii, device_canvas
class _PkSheet:
    pass
def _pk_sheet():
    s = _PkSheet()
    s.w, s.h = 128, 256
    pix = bytearray(128 * 256)
    v = 7
    for i in range(len(pix)):
        v = (v * 1103515245 + 12345) & 0x7FFFFFFF
        r = v >> 16
        pix[i] = 0 if r % 10 < 3 else r % 64
    s.pix = pix
    return s
def _pk_state(cv, st):
    cv.pal()
    cv.palt()
    cv.clip()
    cv.camera()
    for y in range(0, 72, 5):
        for x in range(0, 96, 7):
            cv.rect(x, y, 7, 5, (x // 7 + y // 5) % 64)
    if st == 1:
        cv.clip(9, 7, 70, 51)
        cv.camera(-5, 3)
    elif st == 2:
        for i in range(0, 64, 3):
            cv.pal(i, (i * 5 + 1) % 64)
        cv.palt(17, True)
def _pk_cases(make, scales=(1, 2, 3, 5)):
    sheet = _pk_sheet()
    out = []
    for scale in scales:
        for st in (0, 1, 2):
            for ck in (-1, 0):
                for sx, sy, sw, sh, dx, dy in ((0, 0, 8, 8, 3, 2),
                                               (5, 40, 21, 13, -7, 9),
                                               (100, 230, 28, 26, 60, 40)):
                    a = make(96, 72)
                    b = make(96, 72)
                    try:
                        _pk_state(a, st)
                        _pk_state(b, st)
                        a.sspr(sheet, sx, sy, sw, sh, dx, dy, sw * scale, sh * scale, ck)
                        b.blit_indices_scale(sheet, sx, sy, sw, sh, dx, dy, scale, ck)
                        same = bytes(a._buf) == bytes(b._buf)
                        px = device_canvas.to_indices(b._buf, b._wire)
                        out.append((same, binascii.crc32(bytes(px)) & 0xFFFFFFFF))
                    finally:
                        for c in (a, b):
                            if hasattr(c, 'release'):
                                c.release()
    return out
"""


def picker_kernel_matches_sspr(board):
    """The picker kernel (moy_gfx.blit_indices_scale, this board's C) draws
    sspr's pixels on glass at every scale, state and colorkey of the cases,
    and its frames are the host's: the scaled lane is one body on every tier
    (docs/history/scroll_and_text_2026-10.md §13)."""
    from runtime import host_canvas
    host_canvas.install()
    env = {}
    exec(_PICKER_CASES, env)                       # noqa: S102 -- fixed text
    want = env["_pk_cases"](host_canvas.make_system_canvas)
    assert all(same for same, _ in want)
    board.pyexec(_PICKER_CASES, strict=True)
    got = []
    for scale in (1, 2, 3, 5):      # one scale a command: all 72 trip an S3's task watchdog late in a suite
        got += board.pyval("ws._g['_pk_cases'](lambda w, h: "
                           "(ws.sys_canvas or ws.run.canvas).new_layer(w, h), (%d,))" % scale,
                           timeout=60.0, strict=True)
    assert [same for same, _ in got] == [True] * len(want)
    assert [crc for _, crc in got] == [crc for _, crc in want]


# shift_last and copy_last_into on the live root (docs/history/scroll_and_text_2026-10.md
# §3.2, §13): a pattern frame presented, then the verb into the next one,
# held to a reference the snippet builds from row slices. Everything runs
# inside one `py` exchange, between two of the console's frames; the desk is
# repainted after.
_SHIFT_CASES = r"""
def _sl_rows(W, k):
    base = bytearray(4 * W)
    for i in range(2 * W):
        v = (i * 2654435761 + k * 40503) & 0xFFFF
        base[2 * i] = v & 255
        base[2 * i + 1] = v >> 8
    return memoryview(base)

def _sl_paint(buf, W, H, k):
    rows = _sl_rows(W, k)
    n = 2 * W
    for y in range(H):
        o = ((y * 7 + k * 5) % W) * 2
        buf[y * n:(y + 1) * n] = rows[o:o + n]

def _sl_block(W, H, x, y, w, h, dx, dy):
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    tx0, tx1 = x0 + max(dx, 0), x1 + min(dx, 0)
    ty0, ty1 = y0 + max(dy, 0), y1 + min(dy, 0)
    if tx0 >= tx1 or ty0 >= ty1:
        return None
    return (tx0, ty0, tx0 - dx, ty0 - dy, tx1 - tx0, ty1 - ty0)

def _sl_present(comp):
    comp.flush()
    pp = getattr(comp, 'present_pending', None)
    if pp is not None:
        pp()

def _sl_engine():
    try:
        import moy_ppa
        return moy_ppa
    except ImportError:
        return None

def _sl_check(back, W, H, kd, prev, b, extra=None):
    # Each row of `back` against the pattern painted into it, with the block
    # taken from `prev` (the last frame's buffer, unwritten since): no
    # picture-sized copy, which the S3s' heaps cannot spare.
    rows = _sl_rows(W, kd)
    n = 2 * W
    for y in range(H):
        o = ((y * 7 + kd * 5) % W) * 2
        want = bytearray(rows[o:o + n])
        if b is not None and b[1] <= y < b[1] + b[5]:
            s0 = ((y - b[1] + b[3]) * W + b[2]) * 2
            want[b[0] * 2:(b[0] + b[4]) * 2] = bytes(prev[s0:s0 + 2 * b[4]])
        if extra is not None and y == 0:
            want[0:2] = bytes(prev[0:2])
        if bytes(back[y * n:(y + 1) * n]) != want:
            return False
    return True

def _sl_cases(cases, k=0):
    cv = ws.sys_canvas or ws.run.canvas
    comp = cv._comp
    W, H = comp.size()
    ppa = _sl_engine()
    rot = getattr(comp, 'rotated', False)
    stats = ppa is not None and hasattr(ppa, 'fbcpy_stats')
    out = []
    for (x, y, w, h, dx, dy) in cases:
        k += 1
        prev = comp.framebuffer()
        _sl_paint(prev, W, H, k)
        _sl_present(comp)
        refused = None
        if rot:
            refused = comp.shift_last(x, y, w, h, dx, dy) is False
            ppa.sync()
        back = comp.framebuffer()
        _sl_paint(back, W, H, k + 500)      # the destination's lines dirty in the cache
        n0 = ppa.fbcpy_stats()[0] if stats else None
        ok = cv.shift_last(x, y, w, h, dx, dy)
        flying = ppa.fbcpy_busy() if stats else None
        if k % 2:
            cv.shift_fence()
        else:
            comp.copy_last(0, 0, 1, 1)      # a verb that reads the buffer fences it
        b = _sl_block(W, H, x, y, w, h, dx, dy)
        same = _sl_check(back, W, H, k + 500, prev, b, k % 2 == 0 or None)
        dma = ppa.fbcpy_stats()[0] - n0 if stats else None
        out.append((bool(ok), same, refused, flying, dma))
    return out

def _sl_into():
    cv = ws.sys_canvas or ws.run.canvas
    comp = cv._comp
    W, H = comp.size()
    ppa = _sl_engine()
    rot = getattr(comp, 'rotated', False)
    out = []
    prev = comp.framebuffer()
    _sl_paint(prev, W, H, 77)
    _sl_present(comp)
    if rot:
        ppa.sync()
    for lw in (96, 97):                     # whole cache-line rows, and not
        lay = cv.new_layer(lw, 61)
        try:
            for (x, y, lx, ly) in ((10, 20, 0, 0), (W - 50, H - 30, 3, 4), (-8, -5, 0, 0)):
                lay._buf[:] = bytes(len(lay._buf))
                ok = cv.copy_last_into(lay, x, y, lw, 61, lx, ly)
                want = bytearray(len(lay._buf))
                c0, c1 = max(lx, lx - x), min(lw, lx + W - x)
                for r in range(ly, 61):
                    sy = y + r - ly
                    if 0 <= sy < H and c1 > c0:
                        a = (r * lw + c0) * 2
                        s0 = (sy * W + x + c0 - lx) * 2
                        want[a:a + 2 * (c1 - c0)] = bytes(prev[s0:s0 + 2 * (c1 - c0)])
                out.append((bool(ok), bytes(lay._buf) == want, None, None, None))
        finally:
            lay.release()
    comp.flush()                            # the rotated one's noted damage goes
    return out
"""


def shift_last_matches_the_reference(board, p4=False, rotated=False):
    """shift_last on the root, every sign and an edge clip, against the
    reference; copy_last_into into a layer, clipped. On a P4 each shift is
    the 2D-DMA's, queued (flying after the call) and fenced by shift_fence or
    by the next verb that reads the buffer, read back through destination
    lines the CPU had cached; on the rotated compositor a shift answers False
    while the frame's rotate flies. On an S3 the copy runs while the feeder
    ships its source."""
    w, h = board.pyval("(ws.sys_canvas or ws.run.canvas)._comp.size()", strict=True)
    rw, rh = min(400, w - 80), min(220, h - 60)
    cases = [(40, 30, rw, rh, 0, 8), (40, 30, rw, rh, 0, -8), (40, 30, rw, rh, 0, 1),
             (40, 30, rw, rh, 0, -1), (40, 30, rw, rh, 6, 0), (40, 30, rw, rh, -6, 0),
             (40, 30, rw, rh, 5, -37), (40, 30, rw, rh, 0, rh - 1), (40, 30, rw, rh, 0, 0),
             (-12, -9, rw, rh, 0, 13), (w - rw + 30, h - rh + 20, rw, rh, -3, -11),
             (0, 0, w, h, 0, 24)]
    board.pyexec(_SHIFT_CASES, strict=True)
    got = []
    try:
        for i, case in enumerate(cases):     # one a command: the loop runs between
            got += board.pyval("ws._g['_sl_cases'](%r, %d)" % ([case], i), timeout=60.0,
                               strict=True)
        got += board.pyval("ws._g['_sl_into']()", timeout=60.0, strict=True)
    finally:
        board.pyexec("ws.mark_dirty()", strict=True)
        _home_desk(board)
    shifts, into = got[:len(cases)], got[len(cases):]
    assert [ok for ok, *_ in shifts] == [True] * len(cases), shifts
    assert [same for _, same, *_ in shifts] == [True] * len(cases), shifts
    assert into and all(ok and same for ok, same, *_ in into), into
    if p4:
        assert all(fly and dma == 1 for *_, fly, dma in shifts[:9]), shifts
    if rotated:
        assert all(refused for _, _, refused, *_ in shifts), shifts


_FONT_HELPER = """
import moy_ui, binascii
def _font_probe(hx, off):
    b = bytearray(off) + binascii.unhexlify(hx)
    rc, fid = moy_ui.font_load(memoryview(b)[off:])
    if rc != 0:
        return (rc, None, None)
    try:
        return (rc, moy_ui.font_info(fid), (moy_ui.text_width(%r, 1, fid),
                                            moy_ui.text_width(%r, 2, fid)))
    finally:
        moy_ui.font_free(fid)
""" % (FONT_PROBE, FONT_PROBE)


def fonts_match_host(board, n=48):
    """A fuzzed font corpus loaded by this board's moy_ui answers as the
    host's does: every malformed, truncated or misaligned file refused with
    the host's code and no fault, every good one measured alike. Each file
    is handed over at an odd offset as well, so the reader meets a source
    that is not word-aligned (an S3 faults on an unaligned 16- or 32-bit
    load; the host and wasm do not)."""
    import binascii
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    board.pyexec(_FONT_HELPER, strict=True)
    for src in font_corpus(n):
        want = font_answer(moy_ui, src)
        hx = binascii.hexlify(src).decode()
        for off in (0, 1):
            got = board.pyval("ws._g['_font_probe'](%r, %d)" % (hx, off), strict=True)
            assert got == want, (off, len(src), got, want)
    assert board.pyval("__import__('moy_ui').font_info(0)", strict=True) == moy_ui.font_info(0)


# -- the glyph lane (docs/history/look_2026-10.md step 4) ---------------------------------

def glyph_lane_matches_host(board, tier, n=24):
    """The board's glyph lane draws the host's bytes: GLYPH_CASES over three
    faces of the tier's set, each case's buffer by CRC, the host's words
    byte-swapped where the board's wire order is canonical (the P4's DPI)."""
    import json
    import zlib
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    from runtime import appearance
    from runtime.host_canvas import make_system_canvas
    with open(glass.ROOT / "native" / "moy_ui" / "fonts" / "set.json") as f:
        names = [n + ".fnt" for n in json.load(f)["tiers"][tier][:3]]
    cases = GLYPH_CASES.replace("@SEED@", "11").replace("@N@", str(n))
    swapped = board.pyval("__import__('device_canvas').WIRE_SWAPPED", strict=True)
    board.pyexec(cases + """
import device_canvas as _dc, appearance as _ap, binascii as _ba, moy_ui


class _GlyphComp:
    def __init__(self, w, h):
        self._w, self._h = w, h
        self._buf = bytearray(w * h * 2)

    def size(self):
        return (self._w, self._h)

    def framebuffer(self):
        return self._buf

    def gfx(self):
        import moy_gfx
        return moy_gfx


def _glyph_run():
    got = []
    glyph_cases(lambda w, h, fs: _dc.SystemCanvas(_GlyphComp(w, h), font_scale=fs),
        lambda i, b: got.append(_ba.crc32(b)), [_ap.font_file(n) for n in %r])
    return got
""" % (names,), strict=True)
    got = board.pyval("ws._g['_glyph_run']()", strict=True, timeout=120)
    want = []

    def crc(i, b):
        if not swapped:
            w = bytearray(b)
            w[0::2], w[1::2] = b[1::2], b[0::2]
            b = bytes(w)
        want.append(zlib.crc32(b))

    g = {"moy_ui": moy_ui}
    exec(cases, g)
    g["glyph_cases"](lambda w, h, fs: make_system_canvas(w, h, font_scale=fs), crc,
             [appearance.font_file(n) for n in names])
    assert list(got) == want


# -- the theme layout (docs/theme_and_shell_2026-11.md §8.3) ---------------------------

def layout_corpus(n, seed=5):
    """Theme packages around `layout`: §5's fuzz cases (a string for bars,
    five bars, two on one edge, a size of 0 and of 10000, an unknown widget,
    a 200-character text, no `menu`, `zone` in a vertical bar only), a full
    two-bar layout, and byte mutants of them."""
    import json
    import random
    req = ["menu", "zone", "close"]
    cases = ["top",
             [{"edge": e, "left": req} for e in ("top", "bottom", "left", "right", "top")],
             [{"edge": "top", "left": req}, {"edge": "top", "right": ["clock"]}],
             [{"edge": "bottom", "size": 0, "left": req}],
             [{"edge": "right", "size": 10000, "left": ["clock"] + req}],
             [{"edge": "top", "left": req + ["teapot", "text"], "text": ["x" * 200]}],
             [{"edge": "top", "left": ["zone", "close"]}],
             [{"edge": "top", "left": ["menu", "close"]}, {"edge": "left", "left": ["zone"]}],
             [{"edge": "top", "size": 20, "left": ["title", "text"], "right": req,
               "text": ["moy"]},
              {"edge": "bottom", "size": 22,
               "left": ["menu", "separator", "chips", "zone", "spacer", "text"],
               "right": ["close", "wifi", "battery", "clock"], "text": ["a!"]}]]
    good = [json.dumps({"format": 2, "name": "fz", "inherits": "berry",
                        "layout": {"bars": c}}).encode() for c in cases]
    rng = random.Random(seed)
    out = list(good)
    while len(out) < n:
        b = bytearray(rng.choice(good))
        for _m in range(rng.randint(1, 3)):
            if not b:
                break                  # truncated to nothing: nothing to mutate
            i = rng.randrange(len(b))
            op = rng.randrange(3)
            if op == 0:
                b[i] = rng.choice(b'{}[]":,0123456789-x ')
            elif op == 1:
                del b[i]
            else:
                b = b[:i]
        out.append(bytes(b))
    return out


_LAYOUT_HELPER = """
import moy_ui, binascii
def _layout_probe(hx):
    rc, notes = moy_ui.theme_install(binascii.unhexlify(hx))
    return (rc, notes, moy_ui.theme_layout(moy_ui.theme_installed()) if rc == 0 else None)
"""


def layouts_match_host(board, n=40):
    """A fuzzed corpus of theme layouts installed by this board's moy_ui
    answers as the host's does: the same refusal or the same notes, and the
    same bars after the loader's caps, clamps and required-set rule."""
    import binascii
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    board.pyexec(_LAYOUT_HELPER, strict=True)
    for src in layout_corpus(n):
        rc, notes = moy_ui.theme_install(src)
        want = (rc, notes, moy_ui.theme_layout(moy_ui.theme_installed()) if rc == 0 else None)
        got = board.pyval("ws._g['_layout_probe'](%r)" % binascii.hexlify(src).decode(),
                          strict=True)
        assert got == want, (src, got, want)
    for name in moy_ui.themes():
        assert board.pyval("__import__('moy_ui').theme_layout(%r)" % name,
                           strict=True) == moy_ui.theme_layout(name), name


_CUSTOM_HELPER = """
import moy_ui
def _custom_digest(src, accents, tints):
    try:
        from binascii import crc32
        h, kind = 0, 'crc'
    except ImportError:
        import hashlib
        h, kind = hashlib.sha256(), 'sha'
    n = 0
    for a in accents:
        for t in tints:
            rc, b = moy_ui.theme_custom(src, a, t)
            chunk = bytes([rc]) + (b or b'')
            n += len(chunk)
            if kind == 'crc':
                h = crc32(chunk, h)
            else:
                h.update(chunk)
    return (kind, n, h & 0xffffffff if kind == 'crc' else __import__('binascii').hexlify(h.digest()).decode())
"""


def theme_custom_matches_host(board):
    """Every seed x accent (presets too) x tint (docs/theme_and_shell_2026-11.md §3.10): this
    board's moy_ui writes `custom`'s theme.json byte for byte as the host's
    does, each seed's answers digested on the board."""
    import binascii
    import hashlib
    import runtime  # noqa: F401  (registers the host's moy_ui)
    import moy_ui
    for verb in ("theme_accents", "theme_presets", "theme_tints"):
        assert board.pyval("__import__('moy_ui').%s()" % verb, strict=True) == \
            getattr(moy_ui, verb)(), verb
    board.pyexec(_CUSTOM_HELPER, strict=True)
    accents = [None] + [a for _n, a, _d in moy_ui.theme_accents() + moy_ui.theme_presets()]
    tints = [None] + [n for n, _r in moy_ui.theme_tints()]
    for name in moy_ui.themes():
        for accent in accents:          # a call an accent: all of a theme's outlast the task watchdog
            kind, n, got = board.pyval("ws._g['_custom_digest'](%r, %r, %r)" % (name, [accent], tints),
                                       strict=True, timeout=120)
            chunks = [bytes([rc]) + (b or b"") for rc, b in
                      (moy_ui.theme_custom(name, accent, t) for t in tints)]
            if kind == "crc":
                want = 0
                for ch in chunks:
                    want = binascii.crc32(ch, want)
            else:
                want = hashlib.sha256(b"".join(chunks)).hexdigest()
            assert (n, got) == (sum(map(len, chunks)), want), (name, accent)


def the_theme_font_is_installed(board):
    """The live theme's faces (docs/theme_and_shell_2026-11.md §3.7) are what this
    board's shell draws in: each role holds the face `appearance.role_fonts`
    names on the host for the same theme, variant and metric class, loaded
    once, and the print font is `ui`'s. Read under `known_look`: a saved
    `custom` names faces of its own. The bytes of each face are the host's
    (tests/test_make_font.py's staged set), and its metrics the conformance
    corpus's (`fonts_match_host`)."""
    import runtime  # noqa: F401  (registers the host's moy_ui)
    from runtime import appearance
    roles = ("ui", "title", "mono")
    with known_look(board):
        name, variant, desk, ids, pf, loaded = board.pyval(
            "(lambda a, u: (ws.look.theme_name, ws.look.theme_variant,"
            " ws.metric_class == __import__('layout_base').DESK,"
            " [u.font(r)[0] for r in %r], u.print_font(),"
            " sorted((v, k[0], k[1]) for k, v in a._FONTS.items())))"
            "(__import__('appearance'), __import__('moy_ui'))" % (roles,), strict=True)
    want = appearance.role_fonts(name, variant, desk)
    on = {fid: (pkg, f) for fid, pkg, f in loaded}
    assert len(on) == len(loaded), loaded
    got = {r: on.get(fid) for r, fid in zip(roles, ids) if fid}
    assert got == {r: want[r] for r in roles if r in want}, (name, variant, desk)
    assert ids[0] != 0 and pf == ids[0], (ids, pf)


@needs("console")
@chaos
def test_the_painter_matches_the_host(board):
    painter_matches_host(board)


@needs("console")
def test_the_sprites_match_the_host(board):
    sprites_match_host(board)


@needs("console")
def test_the_picker_kernel_matches_sspr(board):
    picker_kernel_matches_sspr(board)


@needs("console")
def test_shift_last_and_copy_last_into_match_the_reference(board):
    shift_last_matches_the_reference(board, p4=glass.has("esp32p4"),
                                     rotated=glass.rotated(board))


@needs("console")
def test_a_fuzzed_font_corpus_loads_as_on_the_host(board):
    fonts_match_host(board)


@needs("console")
def test_a_fuzzed_layout_corpus_reads_as_on_the_host(board):
    layouts_match_host(board)


@needs("console")
def test_custom_themes_derive_as_on_the_host(board):
    theme_custom_matches_host(board)


@needs("console")
def test_the_theme_font_is_installed(board):
    the_theme_font_is_installed(board)


@needs("console")
def test_the_glyph_lane_draws_the_hosts_bytes(board):
    glyph_lane_matches_host(board, "desktop" if glass.has("windowed") else "handheld")
