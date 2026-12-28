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
  tints    {setting: {"ranges": [[at, count], ...], "colors": {name:
           "#rrggbb"}}}: while the setting is one of the names, or a
           "#rrggbb" of its own, the colours in the ranges take that one,
           each as light or dark as it was, faded to.
  moves    {name: {"at", "count", "rate"[, "blend", "sway", "by"]}}: `count`
           colours (127 at the most) from `at` that turn `rate` places a second, `by` the
           setting that says how fast in hundredths. `sway` turns them back
           and forth as they go; `blend` false steps from one to the next.

The setting is read as each picture is made, so one that changes in the
Editor shows at the next."""

import json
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


def _rgb(v):
    """(r, g, b) of a "#rrggbb", or None."""
    if type(v) is not str or len(v) != 7 or v[0] != "#":
        return None
    try:
        c = int(v[1:], 16)
    except ValueError:
        return None
    return (c >> 16 & 255, c >> 8 & 255, c & 255)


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
    tints = {}
    for key, t in d.get("tints", {}).items():
        ranges = [(int(at), int(count)) for at, count in t["ranges"]]
        if any(at < 0 or count < 1 or at + count > 256 for at, count in ranges):
            raise ValueError("tint %s" % key)
        colors = {}
        for name, c in t["colors"].items():
            colors[name] = _rgb(c)
            if colors[name] is None:
                raise ValueError("tint %s: %s" % (key, name))
        tints[key] = (ranges, colors)
    moves = []
    for name in sorted(d["moves"]):
        m = d["moves"][name]
        at, count = int(m["at"]), int(m["count"])
        if at < 0 or not 0 < count < 128 or at + count > 256:
            raise ValueError("move %s" % name)
        moves.append((name, at, count, float(m["rate"]), bool(m.get("blend", True)),
                      m.get("sway"), m.get("by")))
    return {"lights": bytes(lights), "day": day, "moves": moves, "other": other, "tints": tints,
            "hours": {k: float(v) for k, v in d.get("hours", {}).items()}}


class Living:
    """What a moving picture's 256 colours are now. `cfg` is the cart's
    settings, the dict the Editor writes."""

    def __init__(self, data, cfg):
        self.data = data
        self.cfg = cfg
        self.words = array("I", [0] * 256)
        self.hour = data["hours"].get(cfg.get("light"), 12.0)
        self._fade = {}
        for key in data["other"]:
            self._fade[key] = 1.0 if self._is_other(key) else 0.0
        self._mix = array("h", [0] * (4 + 4 * len(self._fade)))
        self._mixed = None          # the hour `_mix` was made for
        mv, sp = [], []
        for _n, at, count, rate, blend, sway, _by in data["moves"]:
            mv += (at, count, 0, 1 if blend else 0)
            sp += (0.0, rate, sway or 0.0)
        self._moves = array("h", mv)    # moy_gfx's `table`'s and `spin`'s
        self._spins = array("f", sp)
        self._by = {}               # each setting a move goes by, as it stood
        for m in data["moves"]:
            if m[6] is not None:
                self._by[m[6]] = 100
        self._dt = 0.0
        ti = []
        self._tinted = {}           # each tint's colour now and its share: r, g, b, 0..1
        for key in data["tints"]:
            to = self._tint_of(key)
            self._tinted[key] = [0, 0, 0, 0.0] if to is None else [to[0], to[1], to[2], 1.0]
            for at, count in data["tints"][key][0]:
                ti += (at, count, 0, 0, 0, 0)
        self._tints = array("h", ti)
        self._put_tints()

    def _tint_of(self, key):
        v = self.cfg.get(key)
        colors = self.data["tints"][key][1]
        return colors[v] if type(v) is str and v in colors else _rgb(v)

    def _put_tints(self):
        i = 0
        for key in self.data["tints"]:
            now = self._tinted[key]
            for _r in self.data["tints"][key][0]:
                for k in range(3):
                    self._tints[i + 2 + k] = int(now[k] + 0.5)
                self._tints[i + 5] = int(256 * now[3] + 0.5)
                i += 6

    def _fade_tints(self, dt):
        """Each tint on its way to what its setting says."""
        moved = False
        for key in self._tinted:
            to = self._tint_of(key)
            now = self._tinted[key]
            if to is None:
                if now[3] > 0:
                    now[3] = max(0.0, now[3] - dt / FADE_S)
                    moved = True
                continue
            if now[3] < 1:
                if now[3] == 0:
                    now[0], now[1], now[2] = to
                now[3] = min(1.0, now[3] + dt / FADE_S)
                moved = True
            for k in range(3):
                d = to[k] - now[k]
                if d:
                    step = 255 * dt / FADE_S
                    now[k] = to[k] if abs(d) <= step else now[k] + (step if d > 0 else -step)
                    moved = True
        if moved:
            self._put_tints()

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
            to = 1.0 if self._is_other(key) else 0.0
            if f != to:
                self._fade[key] = min(1.0, f + dt / FADE_S) if to else max(0.0, f - dt / FADE_S)
                self._mixed = None
        if self._tinted:
            self._fade_tints(dt)
        for key in self._by:
            v = self._number(key, 100)
            if v != self._by[key]:
                self._by[key] = v
                i = 1
                for m in self.data["moves"]:
                    if m[6] == key:
                        self._spins[i] = m[3] * v / 100
                    i += 3
        self._dt += dt

    def make(self, gfx):
        """`words`, the table for now, by moy_gfx's `table`."""
        if self._mixed is None or abs(self._mixed - self.hour) >= 0.01:
            self._weigh()
            self._mixed = self.hour
        dt, self._dt = self._dt, 0.0
        if not gfx.spin(self._moves, self._spins, dt):
            raise ValueError("living moves")
        if not gfx.table(self.words, self.data["lights"], self._mix, self._tints,
                         self._moves):
            raise ValueError("living table")
        return self.words

    def _weigh(self):
        """The lights' weights for the hour and the fades."""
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
