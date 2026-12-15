"""A crash report as QR codes, the stop card's Tell its maker (#353): what a
cart's maker needs to find the bug, as plain text a phone's camera reads with
no network on either side. Nothing leaves the console unless someone scans it.

The report is a head (the cart's id and version, the board, the firmware)
and the error as the run raised it. It is cut into codes of at most
`moy_qr.capacity(moy_qr.MAX_VERSION)` bytes, each led by its place in the
set ("Moybyte crash 1/2"), at most PAGES of them: an error past that keeps
its last lines, where it raised, under the head.

MicroPython-safe: bytes and slices, no f-strings.
"""

import moy_qr

HEAD = "Moybyte crash"
PAGES = 4
# The least pixels a module is drawn at: what a phone reads off the smallest
# panel, a 2" 320x240 one, where a module is then 0.38 mm. moy_qr.MAX_VERSION
# is the largest symbol the stop card shows at it on 320x240.
MODULE_PX = 3
CUT = "...\n"


def _lead(i, n):
    return ("%s %d/%d\n" % (HEAD, i, n)).encode()


def _per_page():
    return moy_qr.capacity(moy_qr.MAX_VERSION) - len(_lead(PAGES, PAGES))


def _char_start(b, i):
    """`i` moved back onto the first byte of the character it falls in."""
    while 0 < i < len(b) and (b[i] & 0xC0) == 0x80:
        i -= 1
    return i


def report(cart_id, version, board, firmware, error, line=None):
    """The report's text, the head (with the cart's `line` where the run
    knows it) and as much of `error` as PAGES codes hold (its tail where it
    does not fit)."""
    head = "cart: %s v%s\nboard: %s\nfirmware: %s\n" % (
        cart_id or "?", version if version is not None else "?", board or "?", firmware or "?")
    if line:
        head += "line: %d\n" % line
    hb = head.encode()
    eb = str(error or "").strip().encode()
    room = PAGES * _per_page() - len(hb)
    if len(eb) > room:
        at = _char_start(eb, len(eb) - (room - len(CUT)))
        nl = eb.find(b"\n", at)
        if 0 <= nl < len(eb) - 1:
            at = nl + 1               # from a whole line
        eb = CUT.encode() + eb[at:]
    return (hb + eb).decode()


def pages(text):
    """`text` as the payloads of its codes, each led by its place in the
    set, a cut never inside a character."""
    b = text.encode() if isinstance(text, str) else bytes(text)
    per = _per_page()
    chunks = []
    at = 0
    while at < len(b):
        end = _char_start(b, at + per) if at + per < len(b) else len(b)
        chunks.append(b[at:end])
        at = end
    n = len(chunks) or 1
    if not chunks:
        chunks.append(b"")
    return [_lead(i + 1, n) + c for i, c in enumerate(chunks)]
