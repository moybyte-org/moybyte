"""The blocks' pictures: a block's 16x16 one-ink picture
(native/moy_ui/icons/blocks/block_picture_art.py, packed by
tools/make_icons.py into the icon file `blocks.pic`), as a blittable in a
colour index and drawn at a whole scale, the pixel icon set's way
(`iconsets.pixel_image`). The Blocks editor draws one beside each block's
word; Editor Junior's tiles draw them grown.

  image(name, ink) -> blittable | None    picture `name` in colour index `ink`
  draw(cv, name, x, y, ink, scale) -> bool    False where there is none
  names() -> tuple                        the names pictured, in the file's order
"""

import fontset as _fontset
from editors_sheet import _SheetSprite

SIZE = 16
CLEAR = 255                   # the clear pixel: past every palette's last index
_MAX_IMAGES = 256             # (name, ink) blittables kept before the cache starts over

_FILE = [None]                # [(names, bytes of the pictures)] once read; () where there is none
_AT = {}                      # name -> its picture's offset in the bytes
_IMAGES = {}                  # picture's offset << 8 | ink -> blittable


def _read():
    got = _FILE[0]
    if got is None:
        got = ()
        src = _fontset.icon_file("blocks.pic")
        if src is not None and src[:10] == b"MOYPIC 16\n":
            end = src.find(b"\n", 10)
            if end > 0:
                names = tuple(src[10:end].decode().split())
                body = src[end + 1:]
                if len(body) == 32 * len(names):
                    got = (names, body)
                    for i, n in enumerate(names):
                        _AT[n] = 32 * i
        _FILE[0] = got
    return got


def names():
    got = _read()
    return got[0] if got else ()


def image(name, ink):
    """Picture `name` as a SIZE x SIZE blittable, its ink pixels colour
    index `ink` and the rest clear; None where there is no such picture."""
    got = _read()
    at = _AT.get(name)
    if not got or at is None:
        return None
    key = at << 8 | ink           # a small int: a row's draw allocates nothing
    img = _IMAGES.get(key)
    if img is not None:
        return img
    body = got[1]
    pix = bytearray(SIZE * SIZE)
    i = 0
    for r in range(SIZE):
        v = body[at + 2 * r] << 8 | body[at + 2 * r + 1]
        for b in range(15, -1, -1):
            pix[i] = ink if v >> b & 1 else CLEAR
            i += 1
    if len(_IMAGES) >= _MAX_IMAGES:
        _IMAGES.clear()
    img = _IMAGES[key] = _SheetSprite(SIZE, SIZE, pix, CLEAR)
    return img


def draw(cv, name, x, y, ink, scale=1):
    """Picture `name` with its top left at (x, y), each pixel `scale`
    square, in colour index `ink`; False where there is no such picture."""
    img = image(name, ink)
    if img is None:
        return False
    cv.spr(img, x, y, scale)
    return True
