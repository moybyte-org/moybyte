"""An icon's line art as filled outlines (native/moy_ui/moy_ui_icon_paths.h):
what the C draws an icon from where it stands as tall as a display label's
line, and where a set has neither a mask nor a glyph for it
(moy_ui_parts.c's `icon_outline`). tools/make_icons.py builds and checks it.

A stroke of the default set's `smooth/default/<slot>.svg` becomes one closed
shape: its two offsets half the pen away, round at its ends and corners, as
two contours where the stroke is itself closed. A shape is what one
moy_path.h fill takes, so strokes that cross draw over one another.

The table is a run of signed bytes. An icon: its count of shapes; a shape: its
count of contours; a contour: its count of points, its first point's x and y
(each a 64s byte and what is left), then each other point's x and y less the
point before it, all in UNIT ths of the icon's 24. A step past a byte is
walked in two."""

import math
import re

# Slots drawn larger than a line of text: a weather part's, a clock app's.
OUTLINED = ("sun", "sleep", "cloud", "sun_cloud", "rain", "snow", "storm", "fog", "wind",
            "timer", "bell", "drop",
            # a large group's keys and rows (ui.group(size="large")): the way on and back, music, what
            # an app's page is set and asked with
            "back", "forward", "settings", "spark", "brush", "art", "music", "volume", "plus", "check",
            "prev", "play", "pause", "next")
UNIT = 24
TOL = 0.03                      # how far a chord may lie from its curve, in the icon's 24
CORNER = math.radians(35)       # a turn past it is a corner, rounded; under it a curve's


def _curves(d):
    """[(points, closed)] of a path's `d`, its curves as chords."""
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.svgLib.path import parse_path
    pen = RecordingPen()
    parse_path(d, pen)
    out, cur = [], []
    for op, a in pen.value:
        if op == "moveTo":
            cur = [a[0]]
        elif op == "lineTo":
            cur.append(a[0])
        elif op == "curveTo":
            p0, (p1, p2, p3) = cur[-1], a
            bend = max(math.dist((p0[0] + p2[0], p0[1] + p2[1]), (2 * p1[0], 2 * p1[1])),
                       math.dist((p1[0] + p3[0], p1[1] + p3[1]), (2 * p2[0], 2 * p2[1])))
            n = max(1, math.ceil(math.sqrt(0.75 * bend / TOL)))
            for i in range(1, n + 1):
                t, u = i / n, 1 - i / n
                cur.append(tuple(u**3 * p0[k] + 3 * u * u * t * p1[k] + 3 * u * t * t * p2[k]
                                 + t**3 * p3[k] for k in (0, 1)))
        elif op in ("closePath", "endPath"):
            closed = op == "closePath"
            if closed and math.dist(cur[0], cur[-1]) < 1e-6:
                cur.pop()
            out.append((cur, closed))
        else:
            raise SystemExit("icon_outlines: %s in %r" % (op, d))
    return out


def strokes(svg):
    """[(points, closed, pen width, filled)] of an icon's strokes; a pen 0 wide
    for a shape with a fill alone."""
    out = []
    for tag, body in re.findall(r"<(circle|path)\b([^>]*?)/?>", svg):
        at = dict(re.findall(r'([\w-]+)="([^"]*)"', body))
        full = at.get("fill", "none") != "none"
        w = float(at["stroke-width"]) if at.get("stroke", "none") != "none" else 0.0
        if not w and not full:
            raise SystemExit("icon_outlines: a shape with neither stroke nor fill")
        if tag == "circle":
            x, y, r = (float(at[k]) for k in ("cx", "cy", "r"))
            n = math.ceil(math.pi / math.acos(1 - TOL / (r + w / 2)))
            out.append(([(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n))
                         for i in range(n)], True, w, full))
        else:
            out += [(p, c, w, full) for p, c in _curves(at["d"])]
    if len(re.findall(r"<[a-z]", svg)) != len(re.findall(r"<(?:svg|circle|path)\b", svg)):
        raise SystemExit("icon_outlines: only circles and paths")
    return out


def _arc(c, r, a, b):
    """Points about `c` from angle `a` to `b`, both ends in."""
    n = max(1, math.ceil(abs(b - a) / (2 * math.acos(1 - TOL / r))))
    return [(c[0] + r * math.cos(a + (b - a) * i / n), c[1] + r * math.sin(a + (b - a) * i / n))
            for i in range(n + 1)]


def _side(pts, closed, r):
    """The offset of `pts` by `r` to the left of its way: round where it turns
    away, by the corner itself where it turns in, so the shape stays whole."""
    out, n = [], len(pts)
    for i, p in enumerate(pts):
        a = pts[i - 1] if i or closed else None
        b = pts[(i + 1) % n] if i < n - 1 or closed else None
        way = [math.atan2(q[1] - o[1], q[0] - o[0]) for o, q in ((a, p), (p, b)) if o and q]
        left = [w - math.pi / 2 for w in way]
        turn = math.remainder(way[-1] - way[0], 2 * math.pi)
        if abs(turn) < CORNER:
            m, k = left[0] + turn / 2, r / math.cos(turn / 2)
            out.append((p[0] + k * math.cos(m), p[1] + k * math.sin(m)))
        elif turn > 0:
            out += _arc(p, r, left[0], left[0] + turn)
        else:
            for m in (left[0], None, left[0] + turn):
                out.append(p if m is None else (p[0] + r * math.cos(m), p[1] + r * math.sin(m)))
    return out


def _area(pts):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1])))


def shape(pts, closed, w, full=False):
    """The contours one stroke fills, and what it goes round where that is `full`."""
    r = w / 2
    if full and closed:
        return [max((_side(p, True, r) for p in (pts, pts[::-1])), key=_area) if r else pts]
    if not closed and all(math.dist(p, pts[0]) < 0.05 for p in pts):
        return [_arc(pts[0], r, 0, 2 * math.pi)[:-1]]
    if closed:
        return [_side(pts, True, r), _side(pts[::-1], True, r)]
    out = []
    for run in (pts, pts[::-1]):
        out += _side(run, False, r)
        e = math.atan2(run[-1][1] - run[-2][1], run[-1][0] - run[-2][0]) - math.pi / 2
        out += _arc(run[-1], r, e, e + math.pi)[1:-1]
    return [out]


def program(svg):
    """An icon's table bytes (signed)."""
    shapes = [shape(*s) for s in strokes(svg)]
    out = [len(shapes)]
    for s in shapes:
        out.append(len(s))
        for c in s:
            pts, last = [], None
            for p in c:
                q = (round(p[0] * UNIT), round(p[1] * UNIT))
                if q != last:
                    pts.append(q)
                    last = q
            at, n = pts[0], 1
            body = [at[0] // 64, at[0] % 64, at[1] // 64, at[1] % 64]
            for q in pts[1:]:
                while at != q:
                    d = [max(-127, min(127, q[k] - at[k])) for k in (0, 1)]
                    if any(abs(q[k] - at[k]) > 127 for k in (0, 1)):
                        far = max(abs(q[k] - at[k]) for k in (0, 1))
                        d = [int((q[k] - at[k]) * 127 / far) for k in (0, 1)]
                    body += d
                    at = (at[0] + d[0], at[1] + d[1])
                    n += 1
            if not 3 <= n <= 127:
                raise SystemExit("icon_outlines: a contour of %d points" % n)
            out += [n] + body
    return out


def header(slots, read):
    """moy_ui_icon_paths.h: `slots` in order, `read(slot)` its svg."""
    data, at, most = [], [], 0
    for n in OUTLINED:
        at.append((slots.index(n), len(data)))
        data += program(read(n))
    at.sort()
    for _slot, i in at:
        i += 1
        for _ in range(data[i - 1]):
            k, i, pts = data[i], i + 1, 0
            for _ in range(k):
                pts += data[i]
                i += 3 + 2 * data[i]
            most = max(most, pts)
    rows = ["    " + ", ".join(str(v) for v in data[i:i + 20]) + ","
            for i in range(0, len(data), 20)]
    return "\n".join(
        ["// Generated by tools/make_icons.py from icons/smooth/default (tools/icon_outlines.py",
         "// names the format); its `check` holds it. Do not edit.",
         "#ifndef MOY_UI_ICON_PATHS_H", "#define MOY_UI_ICON_PATHS_H", "",
         "#define ICON_PATH_UNIT %d" % (24 * UNIT),
         "#define ICON_PATH_POINTS %d       // the most one shape has" % most, "",
         "static const struct { uint8_t slot; uint16_t at; } ICON_PATHS[] = {",
         "    " + ", ".join("{%d, %d}" % p for p in at) + ",", "};", "",
         "static const int8_t ICON_PATH_DATA[%d] = {" % len(data)] + rows
        + ["};", "", "#endif", ""])
