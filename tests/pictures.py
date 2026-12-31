"""Two pictures held against each other, and what is said when they are not one.

`assert not apart(got, want, w)` says how many pixels differ, the first of them
and the box round them. A plain `==` of two buffers is said by `said`, which
tests/conftest.py gives pytest: pytest's own words for it are a line-by-line
difference of both, and two glasses kept a run standing for 35 minutes.
"""

import ctypes

LARGE = 1024                # bytes, or numbers in a list: past it no buffer is written out


def apart(got, want, w, bpp=3):
    """"" where both are the same picture, `w` pixels wide, `bpp` bytes each."""
    got, want = bytes(got), bytes(want)
    if got == want:
        return ""
    if len(got) != len(want):
        return "%d bytes of picture, not %d" % (len(got), len(want))
    n, first, box, row = 0, None, None, w * bpp
    for y in range(-(-len(got) // row)):
        a, b = got[y * row:(y + 1) * row], want[y * row:(y + 1) * row]
        if a == b:
            continue
        xs = [i // bpp for i in range(0, len(a), bpp) if a[i:i + bpp] != b[i:i + bpp]]
        n += len(xs)
        if first is None:
            first, box = (xs[0], y), (xs[0], y, xs[-1], y)
        box = (min(box[0], xs[0]), box[1], max(box[2], xs[-1]), y)
    return "%d pixels differ, the first at %r, all in %r" % (n, first, box)


def _large(v):
    if isinstance(v, memoryview):
        return v.nbytes > LARGE
    if isinstance(v, (bytes, bytearray, ctypes.Array)):
        return len(v) > LARGE
    return isinstance(v, (list, tuple)) and len(v) > LARGE and all(isinstance(x, int) for x in v)


def said(got, want, at=""):
    """The lines for `got == want` where a large buffer is in both, or None."""
    if _large(got) and _large(want):
        if len(got) != len(want):
            return ["%slarge buffers: %d long, not %d" % (at, len(got), len(want))]
        bad = [i for i, (a, b) in enumerate(zip(got, want)) if a != b]
        if bad:
            return ["%slarge buffers: %d of %d places differ, the first %d, the last %d"
                    % (at, len(bad), len(got), bad[0], bad[-1])]
        return ["%slarge buffers: the same numbers, %s and %s"
                % (at, type(got).__name__, type(want).__name__)]
    if isinstance(got, (list, tuple)) and isinstance(want, (list, tuple)):
        pairs = list(zip(range(len(got)), got, want))
    elif isinstance(got, dict) and isinstance(want, dict):
        pairs = [(k, got[k], want[k]) for k in got if k in want]
    else:
        return None
    lines = [s for k, a, b in pairs for s in said(a, b, "%s[%r] " % (at, k)) or () if a != b]
    if lines and len(got) != len(want):
        lines.append("%s%d of them, not %d" % (at, len(got), len(want)))
    return lines or None
