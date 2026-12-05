"""A QR encoder small enough to freeze into every board image (#197).

Its callers: the web console's connection screen (a pairing url) and the stop
card's Tell its maker (a crash report, `crash_qr.py`).

WHY THIS EXISTS AT ALL. The web console's link is `http://<ip>/#t=TOKEN&b=ID`
-- an IP, a single-use pairing token and the board's id, some 60 characters a
kid would otherwise get from a 320x240 panel into a phone. Typed, it is a
transcription error waiting to happen; scanned, it is a camera gesture. So the
connection screen draws the link as a QR code, and drawing one means encoding
one here: there is no library on a board, and the token is minted each time
the screen draws it.

THE SUBSET, and why each bound is where it is:

  * BYTE mode only. The payload is a url, which alphanumeric mode cannot spell
    (it has no lowercase and no `?`), so the denser modes would never fire.
  * ERROR CORRECTION LEVEL L. The code is read off a lit panel at arm's length
    with no print damage and no smudges -- the failure mode EC exists for does
    not occur here -- and L buys the most payload per module, which is what
    keeps the code small enough to draw at a legible module size on a 320x240
    canvas.
  * VERSIONS 1..MAX_VERSION (21x21 up). A paired url on the default port is
    ~30 bytes and lands in version 2 (32 at L). A crash report wants all the
    room there is, and the bound is the smallest panel: MAX_VERSION is the
    largest symbol a 320x240 console's stop card shows at 3 pixels a module
    with its quiet zone, the card's foot under it and nothing scrolled
    (`crash_qr.MODULE_PX`; tests/test_crash_qr.py measures it on the card):
    version 8, 49 modules, 171 pixels with the quiet zone.
    From version 6 an EC level's codewords split into BLOCKS, each with its
    own check codewords, interleaved codeword by codeword (`_interleave`);
    from version 7 the symbol carries more alignment patterns and its version
    in two 18-bit blocks (version 10's 16-bit byte count is past the bound).
    `encode` raises rather than silently truncating.
  * ONE MASK, pattern 0 (`(row + col) % 2 == 0`), and the format bits say so.
    The spec lets an encoder pick any of the eight; picking the BEST one means
    rendering all eight and scoring each against four penalty rules, which is
    ~30ms of MicroPython on a board and buys nothing measurable for a payload
    of this shape. Mask 0 is the checkerboard: it cannot produce the long
    same-colour runs penalty rule 1 punishes, nor the solid blocks rule 2
    punishes. What is NOT optional is that the 15 format bits describe the mask
    actually applied -- a scanner unmasks with what they say, so a mismatch
    yields a code that looks right and decodes to noise. `test_moy_qr.py` pins
    the format words against the published table for exactly that reason.

MicroPython shape: bytearrays and small ints throughout, no f-strings, no
comprehension over the module grid, and the GF(256) tables are built once at
import (512 + 256 bytes) rather than stored as source literals.

    rows = moy_qr.encode("http://10.0.0.5/#t=q1w2e3r4t5y6u7i8o9p0aa&b=zxcvbnmasdf")
    size = len(rows)            # rows[r][c] is 1 for a DARK module

The returned matrix carries NO quiet zone -- the caller knows what it is
drawing on and how many pixels a module is worth, and the four-module margin
the spec asks for is a drawing decision, not an encoding one.
"""

# Per version (index = version - 1), error correction level L, ISO/IEC 18004
# table 9: (check codewords per block, blocks, data codewords each, blocks of
# one more data codeword). The byte-mode payload capacity is the data less 2:
# the header (a 4-bit mode indicator and an 8-bit count) and the 4-bit
# terminator land together on a byte boundary.
_BLOCKS = ((7, 1, 19, 0), (10, 1, 34, 0), (15, 1, 55, 0), (20, 1, 80, 0),
           (26, 1, 108, 0), (18, 2, 68, 0), (20, 2, 78, 0), (24, 2, 97, 0))

MAX_VERSION = len(_BLOCKS)
MASK = 0                       # the one mask pattern, see the module docstring
QUIET = 4                      # modules of margin the SPEC asks a drawer for
# The palette's white and black (chrome.NAMES "white" and "black"): a code is
# drawn in them on every theme.
LIGHT = 7
DARK = 0

# GF(256) with the QR primitive polynomial x^8+x^4+x^3+x^2+1 and generator 2.
# _EXP is doubled to 512 entries so a log sum never needs a modulo.
_EXP = bytearray(512)
_LOG = bytearray(256)


def _init_gf():
    x = 1
    for i in range(255):
        _EXP[i] = x
        _LOG[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        _EXP[i] = _EXP[i - 255]


_init_gf()


def _gen_poly(n):
    """The degree-`n` generator polynomial, coefficients highest power first.

    Built rather than tabulated: the four we need (7/10/15/20) would be 56
    bytes of source constants that nothing could check, where this is the
    definition -- the product of (x - a^i) for i in 0..n-1."""
    g = bytearray(1)
    g[0] = 1
    for i in range(n):
        nxt = bytearray(len(g) + 1)
        root = _EXP[i]
        for j in range(len(g)):
            c = g[j]
            nxt[j] ^= c                              # the x term: shift up
            if c and root:
                nxt[j + 1] ^= _EXP[_LOG[c] + _LOG[root]]
        g = nxt
    return g


def _ec_codewords(data, n):
    """The `n` Reed-Solomon check codewords for `data` -- polynomial long
    division in GF(256), remainder only."""
    g = _gen_poly(n)
    rem = bytearray(n)
    for b in data:
        factor = b ^ rem[0]
        # Shift in place. NOT `del rem[0]` + append: a bytearray has no item
        # deletion on MicroPython, so that form raised TypeError for every url
        # on every board -- and `matrix()` catches Exception, so the only
        # symptom was the connection screen reading NO ADDRESS.
        for i in range(n - 1):
            rem[i] = rem[i + 1]
        rem[n - 1] = 0
        if factor:
            lf = _LOG[factor]
            for i in range(n):
                c = g[i + 1]
                if c:
                    rem[i] ^= _EXP[_LOG[c] + lf]
    return rem


def _data_count(version):
    """Data codewords of `version` at EC level L, every block's."""
    _ecn, n, d, n2 = _BLOCKS[version - 1]
    return n * d + n2 * (d + 1)


def capacity(version):
    """Byte-mode payload capacity of `version` at EC level L."""
    return _data_count(version) - 2


def _pick_version(n):
    for v in range(1, MAX_VERSION + 1):
        if n <= capacity(v):
            return v
    raise ValueError("qr: %d bytes exceeds version %d (%d)"
                     % (n, MAX_VERSION, capacity(MAX_VERSION)))


def _data_codewords(data, dcw):
    """Mode + count + payload + terminator + padding, as `dcw` codewords.

    The bit layout is fixed enough to write without a bit accumulator, and
    saying so is cheaper than one: the header is 4 bits of mode indicator
    (0100 = byte) and 8 bits of character count, so every payload byte lands
    straddling two codewords by exactly one nibble, and the 4-bit terminator
    fills the last half-byte. Then the spec's alternating 11101100 / 00010001
    pad bytes to the end of the data capacity."""
    n = len(data)
    out = bytearray(dcw)
    out[0] = 0x40 | (n >> 4)           # 0100 | the count's high nibble
    low = n & 0x0F                     # the count's low nibble, carried down
    i = 1
    for b in data:
        out[i] = (low << 4) | (b >> 4)
        low = b & 0x0F
        i += 1
    out[i] = low << 4                  # the last nibble + the 0000 terminator
    i += 1
    pad = 0xEC
    while i < dcw:
        out[i] = pad
        pad = 0x11 if pad == 0xEC else 0xEC
        i += 1
    return out


def _interleave(cw, version):
    """The data codewords `cw` split into the version's blocks, each given its
    check codewords, and read out a codeword of each block in turn: the data
    first (a short block sits out the last round), then the checks."""
    ecn, n, d, n2 = _BLOCKS[version - 1]
    blocks = []
    at = 0
    for i in range(n + n2):
        size = d if i < n else d + 1
        blocks.append(cw[at:at + size])
        at += size
    checks = [_ec_codewords(b, ecn) for b in blocks]
    out = bytearray()
    for i in range(d + 1):
        for b in blocks:
            if i < len(b):
                out.append(b[i])
    for i in range(ecn):
        for c in checks:
            out.append(c[i])
    return out


def version_bits(version):
    """The 18-bit version word a symbol of version 7 and up carries: the
    version, then a BCH(18,6) remainder over it (generator 0x1F25)."""
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    return (version << 12) | rem


def _align_centres(version, size):
    """The row (and column) centres of the version's alignment grid, the
    spec's evenly stepped positions from 6 to size - 7."""
    if version == 1:
        return ()
    n = version // 7 + 2
    step = (version * 4 + n * 2 + 1) // (n * 2 - 2) * 2
    out = [6]
    pos = size - 7
    for _ in range(n - 1):
        out.insert(1, pos)
        pos -= step
    return out


def format_bits(mask, ec=1):
    """The 15-bit format word for EC level `ec` (L = 1) and `mask`.

    A BCH(15,5) code over the 5 data bits, then XORed with 0x5412 so an
    all-zero format cannot render as an all-light region. The scanner reads
    THIS to learn which mask to undo, which is why it is derived from the mask
    argument rather than written down beside it."""
    data = (ec << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _draw_function(m, res, size, version):
    """The finder/separator/timing/alignment patterns, the always-dark module,
    and the reserved format strip. `res` marks every module the data walk must
    step over."""
    for r0, c0 in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            r = r0 + dr
            if r < 0 or r >= size:
                continue
            for dc in range(-1, 8):
                c = c0 + dc
                if c < 0 or c >= size:
                    continue
                res[r][c] = 1
                # The finder is a dark 7x7 ring around a light ring around a
                # dark 3x3 core; dr/dc of -1 or 7 is the light separator.
                dark = (0 <= dr <= 6 and 0 <= dc <= 6
                        and (dr == 0 or dr == 6 or dc == 0 or dc == 6
                             or (2 <= dr <= 4 and 2 <= dc <= 4)))
                m[r][c] = 1 if dark else 0
    for i in range(size):                      # timing: row 6 and column 6
        if not res[6][i]:
            res[6][i] = 1
            m[6][i] = 1 if (i % 2 == 0) else 0
        if not res[i][6]:
            res[i][6] = 1
            m[i][6] = 1 if (i % 2 == 0) else 0
    # The alignment patterns: one at every pair of grid centres but the three
    # that fall inside a finder pattern (versions 2..6 keep one, at
    # (size-7, size-7)). One on the timing row or column overwrites it, and
    # agrees with it there.
    centres = _align_centres(version, size)
    last = len(centres) - 1
    for i in range(len(centres)):
        for j in range(len(centres)):
            if (i == 0 and j == 0) or (i == 0 and j == last) or (i == last and j == 0):
                continue
            cr = centres[i]
            cc = centres[j]
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    res[cr + dr][cc + dc] = 1
                    far = dr if dr >= 0 else -dr
                    d2 = dc if dc >= 0 else -dc
                    if d2 > far:
                        far = d2
                    m[cr + dr][cc + dc] = 1 if far != 1 else 0
    if version >= 7:
        # The version word, twice: a 6x3 block above the bottom-left finder
        # and its transpose left of the top-right one, least significant bit
        # first.
        bits = version_bits(version)
        for i in range(18):
            bit = (bits >> i) & 1
            a = size - 11 + i % 3
            b = i // 3
            res[a][b] = 1
            m[a][b] = bit
            res[b][a] = 1
            m[b][a] = bit
    for i in range(9):                         # the reserved format strip
        if not res[8][i]:
            res[8][i] = 1
            m[8][i] = 0
        if not res[i][8]:
            res[i][8] = 1
            m[i][8] = 0
    for i in range(8):
        res[8][size - 1 - i] = 1
        m[8][size - 1 - i] = 0
        res[size - 1 - i][8] = 1
        m[size - 1 - i][8] = 0
    m[size - 8][8] = 1                         # the module that is always dark
    res[size - 8][8] = 1


def _draw_format(m, size, mask):
    """Both copies of the format word (the spec stores it twice so a damaged
    finder corner does not cost the reader the mask)."""
    bits = format_bits(mask)
    for i in range(6):
        m[i][8] = (bits >> i) & 1
    m[7][8] = (bits >> 6) & 1
    m[8][8] = (bits >> 7) & 1
    m[8][7] = (bits >> 8) & 1
    for i in range(9, 15):
        m[8][14 - i] = (bits >> i) & 1
    for i in range(8):
        m[8][size - 1 - i] = (bits >> i) & 1
    for i in range(8, 15):
        m[size - 15 + i][8] = (bits >> i) & 1


def _draw_data(m, res, size, cw, mask):
    """The codeword stream, walked up-and-down two-module columns from the
    bottom-right corner, masked as it lands."""
    total = len(cw) * 8
    i = 0
    col = size - 1
    up = True
    while col > 0:
        if col == 6:
            col = 5                    # step over the vertical timing column
        for k in range(size):
            row = (size - 1 - k) if up else k
            for c in (col, col - 1):
                if res[row][c]:
                    continue
                bit = 0
                if i < total:
                    bit = (cw[i >> 3] >> (7 - (i & 7))) & 1
                    i += 1
                if mask == 0 and ((row + c) % 2) == 0:
                    bit ^= 1
                m[row][c] = bit
        up = not up
        col -= 2


def encode(text, version=None):
    """`text` as a QR matrix: a list of `size` bytearrays, 1 = dark module.

    `text` may be str (encoded UTF-8) or bytes. `version` forces a size;
    omitted, the smallest version that holds the payload is chosen."""
    if not isinstance(text, (bytes, bytearray)):
        text = text.encode("utf-8")
    n = len(text)
    if version is None:
        version = _pick_version(n)
    elif n > capacity(version):
        raise ValueError("qr: %d bytes exceeds version %d (%d)"
                         % (n, version, capacity(version)))
    cw = _interleave(_data_codewords(text, _data_count(version)), version)
    size = 17 + 4 * version
    m = []
    res = []
    for _ in range(size):
        m.append(bytearray(size))
        res.append(bytearray(size))
    _draw_function(m, res, size, version)
    _draw_data(m, res, size, cw, MASK)
    _draw_format(m, size, MASK)
    return m


def draw(cv, rect, m):
    """The matrix `m` centred in `rect` (x, y, w, h) at the largest whole-pixel
    module size that fits with the four-module quiet zone, which is drawn as
    part of the light field rather than left to whatever is behind: dark runs
    of each row as one rect. The module size drawn, 0 where not even one
    pixel fits (nothing drawn). BLACK ON WHITE, never the theme's: `ink` is
    white on every dark theme, and an inverted code is one most scanners
    refuse."""
    light = LIGHT
    dark = DARK
    n = len(m) + 2 * QUIET
    scale = rect[2] // n
    if rect[3] // n < scale:
        scale = rect[3] // n
    if scale < 1:
        return 0
    side = n * scale
    ox = rect[0] + (rect[2] - side) // 2
    oy = rect[1] + (rect[3] - side) // 2
    cv.rect(ox, oy, side, side, light)
    ox += QUIET * scale
    oy += QUIET * scale
    for r in range(len(m)):
        row = m[r]
        y = oy + r * scale
        c = 0
        width = len(row)
        while c < width:
            if not row[c]:
                c += 1
                continue
            run = c
            while run < width and row[run]:
                run += 1
            cv.rect(ox + c * scale, y, (run - c) * scale, scale, dark)
            c = run
    return scale
