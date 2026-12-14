"""The moyimg codec: the ``moyimg-v1`` indexed-bitmap blob, and the content
stamp the store's sidecars are keyed on.

encode/decode_moyimg is ONE format, the one every user picture and a cart's
images/ are written in. A cart's COVER is not one of them: it is `cover.png`
(runtime/carts/cover_png.py, SPEC.md 3.6). `text_sig` is the cheap stamp a history
sidecar and a preview sidecar both validate against.

The store's half of what was moy_image.py: this file crosses with the store
(docs/history/native_kernel_2026-09.md, sprint 1b); `Image` and the wallpaper-preview
sidecar stay in moy_image.py. MicroPython-safe (json + binascii + deflate).

A cart may carry its paint images in one file, `images.moypak` (PACK_FILE):
the same .moyimg texts, one after another, behind a directory of where each
one is. `pack_images` writes one, `pack_directory` reads its directory into
the references a cart's `images` holds, and every reader of a cart's image
(`decode_moyimg`, `image_text`, the C tiers' image_put) takes a reference as
it takes a text, reading only that image's bytes from the file.
"""

import gc
import json

def _b64_encode(data):
    """MicroPython/CPython-compatible base64 text without a trailing newline."""
    try:
        import ubinascii as _binascii
    except ImportError:  # pragma: no cover - CPython
        import binascii as _binascii
    out = _binascii.b2a_base64(data)
    if not isinstance(out, str):
        out = out.decode("ascii")
    return out.strip()


def _b64_decode(text):
    try:
        import ubinascii as _binascii
    except ImportError:  # pragma: no cover - CPython
        import binascii as _binascii
    return _binascii.a2b_base64(text)


# --- the one wire form -------------------------------------------------------
#
# A ``.moyimg`` is a JSON header {format, w, h, data} where `data` is base64 of
# a ZLIB stream of w*h MOY64 palette indices, one byte per pixel. This is the
# ONE format: an uncompressed RLE codec (`codec: "rle"`, retired 2026-09-07)
# was 2.5-10x BIGGER on every shipped image -- a 320x240 cover 72 KB against
# 26, and big flat strings are what the S3 heap fails on first. There is no RLE
# READER anywhere: the decoders below speak one format, and a blob still in the
# retired codec reads as an absent picture (None), which every caller on every
# tier already draws as a placeholder.
#
# The compressor is native/moy_store's (`moy_ufiles.deflate`) on a board that
# carries it. Without it the seam is the two tiers the packed seed roster reads
# through (`moy_carts._packed_stream`): MicroPython replaced `zlib` with
# `deflate` in v1.21, so a board has DeflateIO and no zlib, and CPython has
# zlib and no deflate. Unlike the roster's raw stream this one is standard
# ZLIB-framed, so an asset written by a CPython tool reads as it is.
#
# WBITS is pinned on the WRITE side only: a zlib header carries its own window
# size, so a reader that asks for none takes the stream's. That is what lets a
# 15-bit stream written by an old CPython tool and a 12-bit one written by Paint
# on a board read identically on every tier. 12 is measured, not chosen: across
# every image this repo ships it lands within 0.4% of the best ratio any window
# reaches (92,081 B total against 91,745 at 13 and 92,321 at 15) for a 4 KB
# window instead of 32 KB -- and the window is a live heap allocation on a board
# that is compressing a kid's drawing.
MOYIMG_WBITS = 12


def _board_deflate():
    """The C compressor (`moy_ufiles.deflate`, native/moy_store) where the
    image carries it. MicroPython's own DeflateIO compares every position
    against its whole window, and on a flat picture every candidate matches to
    the end: a blank 320x240 page holds the VM for longer than the task
    watchdog allows. The C one is a bounded hash-chain matcher."""
    try:
        import moy_ufiles
    except ImportError:
        return None
    return getattr(moy_ufiles, "deflate", None)


def _deflate(data):
    """`data` -> a zlib stream at MOYIMG_WBITS: the board's C compressor, then
    `deflate` (a board without one), then CPython's zlib. `deflate` before
    `zlib`: the browser build freezes a decompress-only `zlib` shim that would
    answer the import and then have no `compress`."""
    fast = _board_deflate()
    if fast is not None:
        return fast(data)
    try:
        import deflate
    except ImportError:                  # CPython (host suites, the tools)
        import zlib
        comp = zlib.compressobj(9, zlib.DEFLATED, MOYIMG_WBITS)
        return comp.compress(data) + comp.flush()
    import io as _io
    buf = _io.BytesIO()
    stream = deflate.DeflateIO(buf, deflate.ZLIB, MOYIMG_WBITS)
    stream.write(data)
    stream.close()                       # the deflate tail; `buf` stays open
    return buf.getvalue()


def _deflate_pieces(pieces):
    """The same stream from a raster handed over PIECE BY PIECE. The C
    compressor takes the raster whole, so on that path the pieces are joined
    first; the streaming compressors take them as they come."""
    fast = _board_deflate()
    if fast is not None:
        raster = bytearray()
        for piece in pieces:
            raster.extend(piece)
        return fast(raster)
    try:
        import deflate
    except ImportError:                  # CPython (host suites, the tools)
        import zlib
        comp = zlib.compressobj(9, zlib.DEFLATED, MOYIMG_WBITS)
        out = bytearray()
        for piece in pieces:
            got = comp.compress(piece)
            if got:
                out.extend(got)
        out.extend(comp.flush())
        return bytes(out)
    import io as _io
    buf = _io.BytesIO()
    stream = deflate.DeflateIO(buf, deflate.ZLIB, MOYIMG_WBITS)
    for piece in pieces:
        stream.write(piece)
    stream.close()
    return buf.getvalue()


def _inflate(raw, n):
    """A zlib stream -> its `n` bytes, with the window the STREAM declares, or
    None when it holds another count.

    ONE allocation the size of the whole raster -- 76,800 bytes for a 320x240
    picture -- filled a piece at a time: DeflateIO's read() of a whole stream
    regrows its result as it goes (4.2 s for a 614 KB picture on an S3, against
    0.3 s into the buffer). Only a reader that genuinely needs pixels calls
    this."""
    try:
        import deflate
    except ImportError:                  # CPython
        import zlib
        out = zlib.decompress(raw)
        return out if len(out) == n else None
    import io as _io
    s = deflate.DeflateIO(_io.BytesIO(raw), deflate.ZLIB)
    out = bytearray(n)
    mv = memoryview(out)
    got = 0
    while got < n:
        k = s.readinto(mv[got:got + 4096])
        if not k:
            return None
        got += k
    if s.read(1):
        return None
    return out


def _blob_header(text):
    """A ``.moyimg``'s ``(w, h, zlib stream)``, or None when it is not one.

    The base64 STRING (as big again as the stream it carries) is dropped HERE
    rather than held alive across the inflate. MemoryError is the one exception that goes on
    through: "this board could not read it just now" and "this is not a picture"
    are different answers, and only the second one is permanent."""
    try:
        meta = json.loads(text)
        w = int(meta["w"])
        h = int(meta["h"])
        if w <= 0 or h <= 0:
            return None
        return (w, h, _b64_decode(meta["data"]))
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 -- a corrupt or foreign blob is not a picture
        return None


def encode_moyimg(width, height, indices):
    """Encode an indexed bitmap as a portable ``moyimg-v1`` blob."""
    w = int(width)
    h = int(height)
    if w <= 0 or h <= 0 or len(indices) != w * h:
        raise ValueError("bad artwork size")
    if not isinstance(indices, (bytes, bytearray, memoryview)):
        indices = bytes(bytearray(indices))   # a list of ints from a cart
    return json.dumps({
        "format": "moyimg-v1", "w": w, "h": h,
        "data": _b64_encode(_deflate(indices)),
    })


# --- a cart's images in one file ------------------------------------------
#
# images.moypak: PACK_MAGIC (8 bytes), the entry count and the directory's
# length in bytes (two u32, little-endian), the directory -- each entry its
# name's length (u8), its name (UTF-8, the image's name in `image(name)`), and
# its text's offset from the file's start and length in bytes (two u32) --
# then the texts, each a whole .moyimg. A loose images/<name>.moyimg of the
# same name wins over the packed one (moy_carts.load). One file where a cart
# has many images: a store's install record and index entry name it once.
PACK_FILE = "images.moypak"
PACK_MAGIC = b"moypak1\n"
PACK_MAX = 255                           # entries: a run holds at most 256 images


def pack_images(items):
    """The bytes of an images.moypak holding `items`, [(name, .moyimg text)],
    in that order."""
    import struct
    if len(items) > PACK_MAX:
        raise ValueError("a pack holds at most %d images" % PACK_MAX)
    names = [n.encode("utf-8") for n, _t in items]
    texts = [t.encode("utf-8") if isinstance(t, str) else bytes(t) for _n, t in items]
    if any(not 0 < len(n) < 256 for n in names):
        raise ValueError("an image's name is 1 to 255 bytes")
    dir_n = sum(1 + len(n) + 8 for n in names)
    at = len(PACK_MAGIC) + 8 + dir_n
    head = [PACK_MAGIC, struct.pack("<II", len(items), dir_n)]
    for n, t in zip(names, texts):
        head.append(bytes([len(n)]) + n + struct.pack("<II", at, len(t)))
        at += len(t)
    return b"".join(head + texts)


def pack_directory(folder):
    """{name: (folder, offset, length)}: the references to the images of the
    cart in `folder`'s images.moypak, {} when it has none or it is not one
    (a cart then has fewer images, as with an unreadable loose one)."""
    import struct
    try:
        f = open(folder + "/" + PACK_FILE, "rb")
    except OSError:
        return {}
    out = {}
    try:
        head = f.read(len(PACK_MAGIC) + 8)
        if len(head) != len(PACK_MAGIC) + 8 or head[:len(PACK_MAGIC)] != PACK_MAGIC:
            return {}
        count, dir_n = struct.unpack("<II", head[len(PACK_MAGIC):])
        d = f.read(dir_n)
        size = f.seek(0, 2)
        p = 0
        for _ in range(count):
            ln = d[p]
            name = str(d[p + 1:p + 1 + ln], "utf-8")
            at, n = struct.unpack("<II", d[p + 1 + ln:p + 9 + ln])
            p += 9 + ln
            if at + n <= size:
                out[name] = (folder, at, n)
    except (MemoryError, KeyboardInterrupt):
        raise
    except Exception:  # noqa: BLE001 -- a torn directory: the entries read so far
        pass
    finally:
        f.close()
    return out


def image_text(blob):
    """A cart image's .moyimg text: `blob` itself, or for a pack's reference
    (pack_directory) its bytes read from the pack; None when they will not
    read."""
    if not isinstance(blob, tuple):
        return blob
    folder, at, n = blob
    try:
        with open(folder + "/" + PACK_FILE, "rb") as f:
            f.seek(at)
            data = f.read(n)
    except OSError:
        return None
    return data if len(data) == n else None


def decode_moyimg(text):
    """Decode a ``.moyimg`` into ``(w, h, bytes)``, or None when it is not one.

    None rather than a raise: a corrupt or foreign blob is treated as an absent
    picture by every caller, on every tier. MemoryError is the exception, and
    deliberately so -- it is the one failure that says nothing about the file.
    Swallowed as None it becomes "your drawing is gone", which the Paint and
    `image()` callers would then cache and act on; raised, it is a caller's
    choice to skip this one picture and try again later.

    The whole raster is still built here, because a caller that asks for pixels
    needs pixels -- and the retry after a collect is modmoy_store.c's `big_str`
    idiom for the same reason: it is one big CONTIGUOUS allocation on a heap that
    fragments over a session, so the run that serves it routinely exists and is
    merely not free yet. Costing nothing when the heap is fine is the point of
    doing it on the failure rather than before the attempt.

    `text` may be a pack's reference (pack_directory): its bytes are read
    first."""
    if isinstance(text, tuple):
        text = image_text(text)
        if text is None:
            return None
    got = _blob_header(text)
    if got is None:
        return None
    w, h, raw = got
    got = None                           # drop the tuple's hold on the stream
    try:
        try:
            pix = _inflate(raw, w * h)
        except MemoryError:
            gc.collect()
            pix = _inflate(raw, w * h)
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 -- a corrupt drawing is treated as absent
        return None
    if pix is None:
        return None
    return (w, h, pix)


def text_sig(text):
    """A cheap content stamp for a text blob (NOT a hash): its length mixed
    with head+tail character sums -- an edit virtually always moves one of
    them. A collision only ever means one stale sidecar, never a crash."""
    s = 0
    for ch in text[:64]:
        s += ord(ch)
    for ch in text[-64:]:
        s = (s * 3 + ord(ch)) & 0xFFFFFF
    return (len(text) * 2654435761 + s) & 0xFFFFFFFF


def bytes_sig(head, tail, n):
    """`text_sig` of a blob known by its first and last 64 bytes and its
    length -- the same stamp as text_sig of the text, without reading the
    text."""
    s = 0
    for b in head[:64]:
        s += b
    for b in tail[-64:]:
        s = (s * 3 + b) & 0xFFFFFF
    return (n * 2654435761 + s) & 0xFFFFFFFF


def file_sig(f):
    """`bytes_sig` of the open binary file `f`, which is left at its start."""
    n = f.seek(0, 2)
    f.seek(0)
    head = f.read(64)
    f.seek(n - 64 if n > 64 else 0)
    tail = f.read(64)
    f.seek(0)
    return bytes_sig(head, tail, n)


def cover_indices(src, sw, sh, dw, dh, out=None):
    """Nearest-neighbor cover crop: source cropped centered to the target
    aspect, then sampled to exactly dw x dh (the backdrop's and a copy's formula).

    `out` is a caller-supplied dw*dh buffer; None makes a bytearray. The
    formula is native/moy_store/moy_img.h's streamed reader's
    (`moy_ufiles.cover_image`), which samples as it reads a file."""
    if sw * dh > sh * dw:
        crop_h = sh
        crop_w = max(1, sh * dw // dh)
        sx0, sy0 = (sw - crop_w) // 2, 0
    else:
        crop_w = sw
        crop_h = max(1, sw * dh // dw)
        sx0, sy0 = 0, (sh - crop_h) // 2
    if out is None:
        out = bytearray(dw * dh)
    for y in range(dh):
        sy = sy0 + y * crop_h // dh
        so = sy * sw
        do = y * dw
        for x in range(dw):
            out[do + x] = src[so + sx0 + x * crop_w // dw]
    return out
