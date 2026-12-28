# Map (grep -n a name to jump there):
#   read_living       a picture cart's living.json, checked
#   Living            the picture's colours over time
#   Living.advance    the clocks moved on, by the cart's settings
#   Living.make       the table's words for now
"""A moving wallpaper that draws nothing: a picture of 256 colours whose
colours move (docs/surface_model_v1.md §14.8).

A picture cart (`"moybyte": {"pictures": ...}`) with a `living.json` beside
its manifest keeps its picture still in memory, one byte a pixel, and what
moves is the table those bytes are read through (native/moy_gfx/moy_table.h).
The file says how, and the cart's settings (`config`) how much:

  lights   base64, 768 bytes each: 256 colours of r, g, b. The ways the
           picture is lit.
  day      [[hour, light], ...] from 0 to 24: the light at each hour, eased
           between two.
  hours    {name: hour}: what the setting `light` may name besides "clock"
           (the console's own hour) and "day" (a day every DAY_S seconds).
  other    {setting: {"value": v, "lights": [...]}}: while the setting is
           `v`, the light in the list's place for each of `day`'s, faded to.
  moves    {name: {"at", "count", "rate"[, "blend", "sway", "by"]}}: `count`
           colours (127 at the most) from `at` that turn `rate` places a second, `by` the
           setting that says how fast in hundredths. `sway` turns them back
           and forth as they go; `blend` false steps from one to the next.

The setting is read as each picture is made, so one that changes in the
Editor shows at the next."""

import json
import math
from array import array

FILE = "living.json"
DAY_S = 150                 # a day that goes by itself
FADE_S = 1.2                # one way of being lit to the other
LIGHT = 768


def _b64(text):
    try:
        import ubinascii as b
    except ImportError:  # pragma: no cover - CPython
        import binascii as b
    return b.a2b_base64(text)


def read_living(text):
    """`living.json`'s text as the dict Living takes, or a ValueError that
    says what is wrong with it."""
    d = json.loads(text)
    lights = bytearray()
    for t in d["lights"]:
        b = _b64(t)
        if len(b) != LIGHT:
            raise ValueError("a light is %d bytes" % LIGHT)
        lights.extend(b)
    n = len(lights) // LIGHT
    day = [(float(h), int(k)) for h, k in d["day"]]
    if len(day) < 2 or day[0][0] != 0 or day[-1][0] != 24 \
            or any(a[0] >= b[0] for a, b in zip(day, day[1:])):
        raise ValueError("day goes from 0 to 24")
    other = {}
    for key, o in d.get("other", {}).items():
        other[key] = (o["value"], [int(k) for k in o["lights"]])
    for ks in [[k for _h, k in day]] + [o[1] for o in other.values()]:
        if any(k < 0 or k >= n for k in ks):
            raise ValueError("no such light")
    if any(k >= len(o[1]) for _h, k in day for o in other.values()):
        raise ValueError("a light has no other")
    moves = []
    for name in sorted(d["moves"]):
        m = d["moves"][name]
        at, count = int(m["at"]), int(m["count"])
        if at < 0 or not 0 < count < 128 or at + count > 256:
            raise ValueError("move %s" % name)
        moves.append((name, at, count, float(m["rate"]), bool(m.get("blend", True)),
                      m.get("sway"), m.get("by")))
    return {"lights": bytes(lights), "day": day, "moves": moves, "other": other,
            "hours": {k: float(v) for k, v in d.get("hours", {}).items()}}


class Living:
    """What a moving picture's 256 colours are now. `cfg` is the cart's
    settings, the dict the Editor writes."""

    def __init__(self, data, cfg):
        self.data = data
        self.cfg = cfg
        self.words = array("I", [0] * 256)
        self.hour = data["hours"].get(cfg.get("light"), 12.0)
        self._turns = [0.0] * len(data["moves"])
        self._fade = {}
        for key in data["other"]:
            self._fade[key] = 1.0 if self._is_other(key) else 0.0
        self._mix = array("h", [0] * (4 + 4 * len(self._fade)))
        self._moves = array("h", [0] * (4 * len(data["moves"])))

    def _is_other(self, key):
        return self.cfg.get(key) == self.data["other"][key][0]

    def _number(self, key, default):
        v = self.cfg.get(key, default)
        return v if type(v) in (int, float) else default

    def advance(self, dt, now=None):
        """`dt` seconds on; `now` the console's hour (0..24), None while it
        has none."""
        light = self.cfg.get("light", "clock")
        hours = self.data["hours"]
        if light in hours:
            to = hours[light]
            d = (to - self.hour + 36) % 24 - 12     # the short way round the day
            step = 6 * dt
            self.hour = to if abs(d) <= step else (self.hour + (step if d > 0 else -step)) % 24
        elif light == "clock" and now is not None:
            self.hour = now
        else:
            self.hour = (self.hour + 24 * dt / DAY_S) % 24
        for key in self._fade:
            f = self._fade[key]
            self._fade[key] = min(1.0, f + dt / FADE_S) if self._is_other(key) \
                else max(0.0, f - dt / FADE_S)
        i = 0
        for _n, _at, count, rate, _b, _s, by in self.data["moves"]:
            if by is not None:
                rate = rate * self._number(by, 100) / 100
            # (whole rounds dropped, but a sway's, which its phase counts)
            t = self._turns[i] + rate * dt
            self._turns[i] = t % (count * 64)
            i += 1

    def make(self, gfx):
        """`words`, the table for now, by moy_gfx's `table`."""
        day = self.data["day"]
        i = 0
        while i < len(day) - 2 and self.hour > day[i + 1][0]:
            i += 1
        h0, a = day[i]
        h1, b = day[i + 1]
        t = min(1.0, max(0.0, (self.hour - h0) / (h1 - h0)))
        t = t * t * (3 - 2 * t)
        mix = self._mix
        left = 1.0
        n = 2
        for key, f in self._fade.items():
            ks = self.data["other"][key][1]
            w = f * left
            left -= w
            mix[2 * n] = ks[a]
            mix[2 * n + 1] = int(256 * w * (1 - t) + 0.5)
            mix[2 * n + 2] = ks[b]
            mix[2 * n + 3] = int(256 * w * t + 0.5)
            n += 2
        mix[0] = a
        mix[1] = int(256 * left * (1 - t) + 0.5)
        mix[2] = b
        mix[3] = 0
        total = 0
        for k in range(n):
            total += mix[2 * k + 1]
        mix[3] = 256 - total
        mv = self._moves
        j = 0
        for k in range(len(self._turns)):
            _n, at, count, _r, blend, sway, _by = self.data["moves"][k]
            o = self._turns[k]
            if sway:
                o += sway * math.sin(o / 3)
            mv[j] = at
            mv[j + 1] = count
            mv[j + 2] = int((o % count) * 256)
            mv[j + 3] = 1 if blend else 0
            j += 4
        if not gfx.table(self.words, self.data["lights"], mix, mv):
            raise ValueError("living table")
        return self.words

    def near(self, palette):
        """The entry of `palette` ((r, g, b) each) nearest each of the 256
        colours: what a picture of the console's own colours shows of it."""
        out = bytearray(256)
        for i in range(256):
            c = self.words[i]
            r, g, b = c >> 16 & 255, c >> 8 & 255, c & 255
            best = None
            for k in range(len(palette)):
                p = palette[k]
                dr, dg, db = p[0] - r, p[1] - g, p[2] - b
                d = 3 * dr * dr + 6 * dg * dg + db * db
                if best is None or d < best:
                    best = d
                    out[i] = k
        return out
