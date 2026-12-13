"""The battery's gauge (device/battery.py) and the console's `battery_level`
over it: a percent where a board reads a cell, None where it reads none."""

import importlib.util

import pytest
from pathlib import Path

from ws_helpers import build_ws

_SPEC = importlib.util.spec_from_file_location(
    "battery", Path(__file__).resolve().parent.parent / "device" / "battery.py")
battery = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(battery)


class _Adc:
    """An ADC pin at `uv` microvolts; counts its reads."""

    def __init__(self, uv):
        self.uv = uv
        self.reads = 0

    def read_uv(self):
        self.reads += 1
        return self.uv


def test_the_curve_runs_from_empty_to_full_and_no_cell_is_none():
    assert battery.percent(4200) == 100 and battery.percent(4350) == 100
    assert battery.percent(4637) is None                   # the charger's rail, no cell
    assert battery.percent(3300) == 0 and battery.percent(3000) == 0
    assert battery.percent(3725) == 32                     # between two points
    assert battery.percent(battery.NO_CELL_MV - 1) is None
    levels = [battery.percent(mv) for mv in range(3300, 4201, 10)]
    assert levels == sorted(levels)


def test_the_gauge_reads_the_cell_through_its_divider_and_holds_it_a_while():
    adc = _Adc(1_900_000)                                  # 1.9 V at the pin
    gauge = battery.Battery(4, 2, adc=adc)
    assert gauge.millivolts() == 3800
    assert gauge.level() == 55
    reads = adc.reads
    adc.uv = 2_100_000
    assert gauge.level() == 55 and adc.reads == reads      # held: per-frame asks are free


def test_an_empty_sockets_probe_reads_as_no_cell_where_it_peaks():
    """With no cell fitted, the Waveshare P4's node reads the charger
    probing for one: about 0.6 V rising to as much as 3.5 V every two
    seconds or so (2026-12-13). A read at its top is in a low cell's range;
    the gauge answers the lowest of its window, so no level shows, and a
    cell's steady reads still do."""
    adc = _Adc(213_000)                                    # 0.64 V at BAT
    gauge = battery.Battery(20, 3, hold_mv=4150, adc=adc)
    assert gauge.level() is None
    adc.uv = 1_159_000                                     # 3.48 V: the probe's top
    gauge._at = None
    assert battery.percent(3477) == 4                      # a low cell, read alone
    assert gauge.level() is None and gauge.charging() is False
    adc.uv = 1_266_667                                     # 3.8 V: a cell, steady
    for _ in range(battery.WINDOW):
        gauge._at = None
        gauge.level()
    assert gauge.level() == 55


def test_a_gauge_that_will_not_read_is_none():
    class _Dead:
        def read_uv(self):
            raise OSError("no adc")
    assert battery.Battery(4, 2, adc=_Dead()).level() is None
    assert battery.Battery(4, 2, adc=_Adc(0)).level() is None   # nothing connected


def test_the_console_answers_the_gauge_or_none(tmp_path):
    ws = build_ws(tmp_path)
    assert ws.battery_level() is None                      # the host: no gauge
    ws.battery = battery.Battery(4, 2, adc=_Adc(2_100_000))
    assert ws.battery_level() == 100


def test_at_the_chargers_hold_the_gauge_answers_nothing():
    """The Waveshare P4's BAT node behind 200k/100k: at the ETA6098's 4.2 V
    hold a USB-C feeds the board, a full cell or none (owner, 2026-12-05:
    the sockets are mostly empty), so neither a level nor charging reads; a
    cell alone reads below it."""
    adc = _Adc(1_401_000)                                  # 4.203 V at BAT
    gauge = battery.Battery(20, 3, hold_mv=4150, adc=adc)
    assert gauge.level() is None and gauge.charging() is None
    adc.uv = 1_266_667                                     # 3.8 V: a cell alone
    gauge._at = None
    assert gauge.level() == 55 and gauge.charging() is False
    assert battery.Battery(4, 2, adc=_Adc(2_100_000)).charging() is None


def test_the_console_reads_the_hold_as_no_battery(tmp_path):
    ws = build_ws(tmp_path)
    ws.battery = battery.Battery(20, 3, hold_mv=4150, adc=_Adc(1_401_000))
    assert ws.battery_level() is None and not ws.battery_charging()
    ws.battery = battery.Battery(4, 2, adc=_Adc(1_900_000))
    assert ws.battery_level() == 55 and ws.battery_charging() is None


def test_a_power_managers_gauge_reads_no_cell_as_nothing(tmp_path):
    """The CoreS3's AXP2101 through `moy_cores3.pmic`'s (level, charging,
    vbus, mv): an empty socket on USB answers None for the level and the
    charging, so the console reads no battery; a chip that will not answer
    reads the same."""
    reads = [(None, None, True, None)]
    gauge = battery.PmicBattery(lambda: reads[0])
    ws = build_ws(tmp_path)
    ws.battery = gauge
    assert ws.battery_level() is None and ws.battery_charging() is None
    reads[0] = (97, True, True, 4120)
    gauge._at = None
    assert ws.battery_level() == 97 and ws.battery_charging() is True

    def silent():
        raise OSError("no ack")

    ws.battery = battery.PmicBattery(silent)
    assert ws.battery_level() is None and ws.battery_charging() is None


def test_the_bar_lays_out_no_battery_where_the_gauge_reads_no_cell(tmp_path):
    """A board whose gauge reads no cell (the CoreS3 with no battery base, a
    Waveshare at its charger's hold) shows no battery in the bar, and its
    battery comes back with a cell, at the next frame; a console with no
    gauge (the host) draws none either. With no Wi-Fi glyph beside it the
    control center's icon stands in the cluster instead."""
    from ws_helpers import make_drv
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    drv.frame(1 / 30)
    assert ws.layout.batt_btn is None and ws.layout.ctrl_btn is not None   # the host: no gauge
    reads = [(None, None, True, None)]
    ws.battery = battery.PmicBattery(lambda: reads[0])
    drv.frame(1 / 30)
    assert ws.layout.batt_btn is None and not ws.battery_shown()
    reads[0] = (64, True, True, 3900)
    ws.battery._at = None
    drv.frame(1 / 30)
    assert ws.layout.batt_btn is not None and ws.layout.ctrl_btn is None


# The glasses the bar's battery is drawn on: the Waveshare P4's desk at both
# font scales, the Guition P4's desk, the T-Deck's handheld and the larger
# handheld (the Guition S3's 480x320).
_GLASSES = {"p4_desk": dict(sys_size=(1024, 600), windowed=True, panel_diagonal_in=7.0),
            "p4_desk_fs2": dict(sys_size=(1024, 600), windowed=True, panel_diagonal_in=7.0,
                                font_scale=2),
            "guition_p4_desk": dict(sys_size=(1280, 800), windowed=True, panel_diagonal_in=10.1),
            "tdeck": dict(),
            "guition_s3": dict(sys_size=(480, 320))}


def _battery_ink(tmp_path, glass, lvl, chg=None):
    """The bar's battery drawn at `lvl` percent (charging `chg`) on `glass`:
    the box its ink covers on the system canvas."""
    from ws_helpers import Gauge, full_cluster, make_drv
    from runtime import shell_layout
    ws = build_ws(tmp_path, **_GLASSES[glass])
    if ws.wm.desk_open() or _GLASSES[glass].get("windowed"):
        ws.home.open_desk()
    drv = make_drv(ws)
    full_cluster(ws)
    ws.battery = Gauge(lvl, chg)
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    _i, (x, y, w, h) = shell_layout.cell_of(ws.layout.bars, "battery")
    cv = ws.sys_canvas
    px = memoryview(cv._buf).cast("H")
    clock = shell_layout.cell_of(ws.layout.bars, "clock")[1][0]
    x0, x1 = x - 8, min(clock, x + w + 8)
    ground = px[y * cv.w + x0]
    xs, ys = [], []
    for yy in range(y, y + h):
        for xx in range(x0, x1):
            if px[yy * cv.w + xx] != ground:
                xs.append(xx)
                ys.append(yy)
    return (min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)


@pytest.mark.parametrize("glass", list(_GLASSES))
@pytest.mark.parametrize("state", ["low", "charging"])
def test_the_hand_drawn_battery_is_the_battery_icons_size(tmp_path, glass, state):
    """The battery low or charging, which no icon set draws, is drawn by hand
    at the battery icon's size and place on every glass: its ink covers the
    box the icon's does, at the page's scale, not the chrome scale's."""
    icon = _battery_ink(tmp_path / "icon", glass, 80)
    drawn = _battery_ink(tmp_path / state, glass, 5 if state == "low" else 60,
                         state == "charging")
    assert all(abs(a - b) <= 1 for a, b in zip(drawn, icon)), (glass, state, drawn, icon)


@pytest.mark.parametrize("glass", ["p4_desk", "tdeck"])
def test_the_bar_shows_the_battery_going_low_with_no_input(tmp_path, glass):
    """The battery going low, then onto its charger, repaints the bar with
    nothing else moving: the desk's cached bar too, which its clock alone
    used to repaint."""
    from ws_helpers import Gauge, full_cluster, make_drv
    from runtime import shell_layout
    ws = build_ws(tmp_path, **_GLASSES[glass])
    if _GLASSES[glass].get("windowed"):
        ws.home.open_desk()
    drv = make_drv(ws)
    full_cluster(ws)
    for _ in range(4):
        drv.frame(1 / 30)
    _i, (x, y, w, h) = shell_layout.cell_of(ws.layout.bars, "battery")
    cv = ws.sys_canvas

    def cell():
        buf = bytes(cv._buf)
        return b"".join(buf[(r * cv.w + x) * 2:(r * cv.w + x + w) * 2] for r in range(y, y + h))
    seen = [cell()]
    for lvl, chg in ((5, None), (5, True)):
        ws.battery.lvl, ws.battery.chg = lvl, chg
        for _ in range(4):
            drv.frame(1 / 30)
        assert cell() not in seen, (lvl, chg)
        seen.append(cell())
