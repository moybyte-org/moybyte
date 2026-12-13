"""The battery's charge where a board has a gauge: a cell behind a resistor
divider on an ADC pin (the T-Deck's GPIO4 behind 100k/100k, the Waveshare
P4's GPIO20 behind 200k/100k). A board with no gauge constructs none, and the
console's `battery_level` answers None. The pin, the divider and the hold
below are the board's `battery` row in board.toml.

`Battery(pin, ratio).level()` is the charge in percent, or None where no cell
reads (no ADC, or a voltage no cell rests at). It reads at most every
REFRESH_MS, since the bar and the popover ask every frame they draw, as the
mean of SAMPLES calibrated reads through a LiPo's resting curve, and answers
the lowest of its last WINDOW reads: a cell rests steady, while a socket with
none fitted reads the charger probing for one, a sawtooth that climbs from
about 0.6 V to as much as 3.5 V and falls back every two seconds or so (the
Waveshare P4, 2026-12-13), whose top one read can catch and show as a low
cell. A charger
holds the cell above its resting voltage, so on USB the level reads high: the
T-Deck has no charge-status line to tell the two apart.

`hold_mv` is a charger's hold where the board's node reads it: at or above it
the charger holds the node (the Waveshare's ETA6098 at its 4.2 V end of
charge), so the board is on USB and no cell's level reads there, with a cell
or without one. The node cannot tell a full cell on USB from no cell at all,
and a board with a battery socket is mostly run with none fitted (owner,
2026-12-05), so the gauge then answers nothing: level None and `charging()`
None, and the bar draws no battery. A cell alone, under the board's load,
reads below it, and its level shows. A read allocates nothing (tests/test_frame_alloc.py):
the bar asks on every frame it paints.

`PmicBattery(read)` is a power manager's own gauge (the CoreS3's AXP2101),
which also says whether the charger is charging.
"""

try:
    from time import ticks_ms as _ticks_ms, ticks_diff as _ticks_diff
except ImportError:  # host: CPython's time
    from time import monotonic as _mono

    def _ticks_ms():
        return int(_mono() * 1000)

    def _ticks_diff(a, b):
        return a - b

# A LiPo cell's resting voltage (mV) against its charge (%); linear between.
CURVE = ((3300, 0), (3500, 5), (3600, 10), (3700, 25), (3750, 40), (3800, 55),
         (3850, 65), (3900, 75), (4000, 85), (4100, 95), (4200, 100))
# Outside these no cell is being read: nothing rests below the one, and a
# LiPo is never above the other (a charger's rail can be).
NO_CELL_MV = 2500
NO_CELL_HIGH_MV = 4400
REFRESH_MS = 5000
SAMPLES = 8
WINDOW = 3


def percent(mv):
    """A cell's resting `mv` as its charge in percent, or None where no cell
    reads (below NO_CELL_MV or above NO_CELL_HIGH_MV)."""
    if mv < NO_CELL_MV or mv > NO_CELL_HIGH_MV:
        return None
    lo_mv, lo_p = CURVE[0]
    if mv <= lo_mv:
        return lo_p
    for i in range(1, len(CURVE)):      # by index: a slice of CURVE is a new tuple
        hi_mv, hi_p = CURVE[i]
        if mv <= hi_mv:
            return lo_p + (hi_p - lo_p) * (mv - lo_mv) // (hi_mv - lo_mv)
        lo_mv, lo_p = hi_mv, hi_p
    return CURVE[-1][1]


class Battery:
    """The gauge on ADC `pin`, the cell at `ratio` times the pin's voltage,
    the charger's hold at `hold_mv` where the node reads it (None: it does
    not). `adc` stands in for the pin's ADC (anything with `read_uv()`)."""

    def __init__(self, pin, ratio, hold_mv=None, adc=None):
        self.pin = pin
        self.ratio = ratio
        self.hold_mv = hold_mv
        self._adc = adc
        self._at = None
        self._level = None
        self._held = False
        self._mvs = [None] * WINDOW     # the last reads, mV: a ring
        self._i = 0

    def _open(self):
        if self._adc is None:
            from machine import ADC, Pin
            self._adc = ADC(Pin(self.pin), atten=ADC.ATTN_11DB)
        return self._adc

    def millivolts(self):
        """The cell's voltage now, in mV: the mean of SAMPLES reads."""
        adc = self._open()
        uv = 0
        for _ in range(SAMPLES):
            uv += adc.read_uv()
        return int(uv * self.ratio) // (SAMPLES * 1000)

    def _read(self):
        now = _ticks_ms()
        if self._at is not None and _ticks_diff(now, self._at) < REFRESH_MS:
            return
        self._at = now
        try:
            mv = self.millivolts()
        except Exception:  # noqa: BLE001 -- a gauge that will not read is no gauge
            self._level, self._held = None, False
            return
        self._held = self.hold_mv is not None and mv >= self.hold_mv
        mvs = self._mvs
        mvs[self._i] = mv
        self._i = (self._i + 1) % WINDOW
        for v in mvs:               # the window's lowest, the reads it holds yet
            if v is not None and v < mv:
                mv = v
        self._level = None if self._held else percent(mv)

    def level(self):
        """The charge in percent, or None where no cell reads (the
        charger's hold included)."""
        self._read()
        return self._level

    def charging(self):
        """False where a cell alone reads; None where the gauge has no hold
        to read, or the charger holds the node (a full cell on USB and no
        cell read the same)."""
        if self.hold_mv is None:
            return None
        self._read()
        return None if self._held else False


class PmicBattery:
    """A power manager's own fuel gauge and charger (the CoreS3's AXP2101):
    `read()` answers (level, charging, vbus, mv) as `moy_cores3.pmic` does, or
    None where the chip does not answer. Read at most every REFRESH_MS, like
    the ADC gauge; `level` and `charging` None with no cell, and where
    nothing was read."""

    def __init__(self, read):
        self._read = read
        self._at = None
        self._last = None

    def _get(self):
        now = _ticks_ms()
        if self._at is None or _ticks_diff(now, self._at) >= REFRESH_MS:
            self._at = now
            try:
                self._last = self._read()
            except Exception:  # noqa: BLE001 -- a gauge that will not read is no gauge
                self._last = None
        return self._last

    def level(self):
        """The charge in percent, or None where no cell reads."""
        r = self._get()
        return None if r is None else r[0]

    def charging(self):
        """Whether the charger is charging the cell, or None (no cell, or
        unread)."""
        r = self._get()
        return None if r is None else r[1]
