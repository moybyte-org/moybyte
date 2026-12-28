"""The wall clock (runtime/system/wallclock.py, native/moy_net's clock):
the POSIX TZ conversion, the Time zone setting, the unsynced and synced
states as the bar shows them, and the time a certificate's dates are read
against (docs/os_2026-11/hardware.md section 1)."""

import calendar
import datetime
import time
import zoneinfo

import pytest

from runtime import wallclock as wc
from ws_helpers import build_ws

# Each picker zone's IANA name: the rules its TZ string must agree with.
IANA = {
    "Honolulu": "Pacific/Honolulu", "Anchorage": "America/Anchorage",
    "Los Angeles": "America/Los_Angeles", "Phoenix": "America/Phoenix",
    "Denver": "America/Denver", "Mexico City": "America/Mexico_City",
    "Chicago": "America/Chicago", "New York": "America/New_York",
    "Bogota, Lima": "America/Bogota", "Halifax": "America/Halifax",
    "Santiago": "America/Santiago", "Sao Paulo, Buenos Aires": "America/Sao_Paulo",
    "UTC": "UTC", "London, Dublin": "Europe/London", "Lisbon": "Europe/Lisbon",
    "Lagos": "Africa/Lagos", "Paris, Berlin, Belgrade": "Europe/Belgrade",
    "Johannesburg": "Africa/Johannesburg", "Cairo": "Africa/Cairo",
    "Athens, Helsinki, Kyiv": "Europe/Athens", "Istanbul": "Europe/Istanbul",
    "Moscow": "Europe/Moscow", "Nairobi": "Africa/Nairobi", "Tehran": "Asia/Tehran",
    "Dubai": "Asia/Dubai", "Karachi": "Asia/Karachi", "Delhi, Mumbai": "Asia/Kolkata",
    "Kathmandu": "Asia/Kathmandu", "Dhaka": "Asia/Dhaka",
    "Bangkok, Jakarta": "Asia/Bangkok", "Singapore": "Asia/Singapore",
    "Beijing, Shanghai": "Asia/Shanghai", "Perth": "Australia/Perth",
    "Tokyo": "Asia/Tokyo", "Seoul": "Asia/Seoul", "Adelaide": "Australia/Adelaide",
    "Brisbane": "Australia/Brisbane", "Sydney, Melbourne": "Australia/Sydney",
    "Auckland": "Pacific/Auckland",
}

BELGRADE = "CET-1CEST,M3.5.0,M10.5.0/3"


def _at(*ymdhms):
    return calendar.timegm(ymdhms + (0,) * (6 - len(ymdhms)))


@pytest.fixture(autouse=True)
def _utc_after():
    yield
    wc.set_zone(wc.UTC)
    wc._kernel[:] = [None, False]


# -- the conversion ------------------------------------------------------------------

def test_every_picker_zone_agrees_with_its_iana_rules_hour_by_hour():
    assert sorted(p for p, _tz in wc.ZONES) == sorted(IANA)
    start = _at(2026, 1, 1)
    for place, tz in wc.ZONES:
        assert wc.set_zone(tz), tz
        z = zoneinfo.ZoneInfo(IANA[place])
        for t in range(start, start + 3 * 366 * 86400, 3600 * 7 + 60):
            want = datetime.datetime.fromtimestamp(t, z).utcoffset().total_seconds()
            assert wc.offset(t) == want, (place, datetime.datetime.utcfromtimestamp(t))


def test_a_summer_transition_turns_on_its_second():
    wc.set_zone(BELGRADE)
    # 2026-03-29 01:00 UTC is 02:00 CET, the moment it becomes 03:00 CEST
    t = _at(2026, 3, 29, 1)
    assert wc.offset(t - 1) == 3600 and wc.offset(t) == 7200
    # 2026-10-25 01:00 UTC is 03:00 CEST, back to 02:00 CET
    t = _at(2026, 10, 25, 1)
    assert wc.offset(t - 1) == 7200 and wc.offset(t) == 3600
    assert tuple(wc.localtime(_at(2026, 7, 1, 12, 30))[:6]) == (2026, 7, 1, 14, 30, 0)


def test_the_southern_summer_spans_the_new_year():
    wc.set_zone("AEST-10AEDT,M10.1.0,M4.1.0/3")
    assert wc.offset(_at(2026, 1, 15)) == 11 * 3600
    assert wc.offset(_at(2026, 7, 15)) == 10 * 3600
    assert wc.offset(_at(2026, 12, 31, 23)) == 11 * 3600


@pytest.mark.parametrize("tz, east, summer", [
    ("UTC0", 0, None),
    ("<+0545>-5:45", 5 * 3600 + 45 * 60, None),
    ("<-03>3", -3 * 3600, None),
    ("EST5EDT", -5 * 3600, "EDT"),                 # US rules when none are given
    ("XXX3YYY,J60/2,300", -3 * 3600, "YYY"),
    (":CET-1CEST,M3.5.0,M10.5.0/3", 3600, "CEST"),
])
def test_the_posix_forms_parse(tz, east, summer):
    z = wc.parse(tz)
    assert z is not None and z[1] == east and z[2] == summer


def test_julian_and_zero_based_days_are_their_own_days():
    wc.set_zone("AAA0BBB,J60/0,300/0")      # J60 is March 1 every year; 300 from 0
    assert wc.offset(_at(2028, 2, 29, 12)) == 0          # leap day: not J60
    assert wc.offset(_at(2028, 3, 1, 0)) == 3600
    # day 300 of a leap year is Oct 27, its 00:00 summer time 23:00 UTC before
    assert wc.offset(_at(2028, 10, 26, 22, 59)) == 3600
    assert wc.offset(_at(2028, 10, 26, 23)) == 0


@pytest.mark.parametrize("tz", ["", "C1", "CET", "CET-1CEST,M13.1.0,M10.5.0",
                                "CET-1CEST,M3.5.0", "CET-1CEST,M3.5.0,M10.5.0junk",
                                "<+01-1", None, 7])
def test_a_string_that_is_not_a_zone_is_refused_and_utc_kept(tz):
    assert wc.parse(tz) is None
    wc.set_zone(BELGRADE)
    assert wc.set_zone(tz) is False
    assert wc.zone() == wc.UTC and wc.offset(_at(2026, 7, 1)) == 0


def test_the_picker_names_its_zones_and_their_standard_offsets():
    assert wc.place(BELGRADE) == "Paris, Berlin, Belgrade"
    assert wc.place("ABC-3") == "ABC"          # a string set some other way
    assert [wc.utc_label(e) for e in (0, 3600, -12600, 20700)] == \
        ["UTC", "UTC+1", "UTC-3:30", "UTC+5:45"]


# -- the clock's state ---------------------------------------------------------------

def _kernel(state):
    wc._kernel[:] = [lambda: state, True]


def test_unsynced_has_no_time_of_day_and_a_given_time_still_converts():
    _kernel(0)
    assert not wc.synced()
    assert wc.localtime() is None
    wc.set_zone(BELGRADE)
    assert wc.localtime(_at(2026, 1, 1))[3] == 1
    _kernel(2)                                 # asking: still unsynced
    assert wc.localtime() is None
    _kernel(1)
    assert wc.synced() and wc.localtime() is not None


def test_without_a_kernel_clock_a_machine_clock_past_2020_is_synced(monkeypatch):
    wc._kernel[:] = [None, True]
    monkeypatch.setattr(wc, "_now", lambda: _at(2019, 12, 31))
    assert not wc.synced()
    monkeypatch.setattr(wc, "_now", lambda: _at(2026, 11, 6))
    assert wc.synced()


def test_the_host_kernel_clock_is_the_machines_and_synced():
    from runtime.host import net_binding
    assert net_binding.clock_state() == wc.SYNCED
    net_binding.clock_server("time.example.org")
    net_binding.clock_server(None)
    with pytest.raises(ValueError):
        net_binding.clock_server("x" * 64)


def test_the_bar_reads_dashes_until_synced_then_local_time(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    bar = ws.bar_layer
    _kernel(0)
    bar.clock_at = -1
    assert bar.clock_text() == "--:--"
    assert bar.today() == (0, 0, 0)
    assert ws.notices.today_ymd() == 0
    _kernel(1)
    monkeypatch.setattr(wc, "_now", lambda: _at(2026, 11, 6, 23, 30))
    ws.toggles.set_time_zone(BELGRADE)
    assert bar.clock_text() == "00:30"            # the zone's next day
    assert bar.today() == (2026, 11, 7)
    ws.toggles.set_time_zone("UTC0")
    assert bar.clock_text() == "23:30"


# -- the setting ------------------------------------------------------------------------

def test_the_zone_is_stored_and_read_back_at_boot(tmp_path):
    ws = build_ws(tmp_path)
    assert ws.system.get("tz") is None and wc.zone() == wc.UTC
    ws.toggles.set_time_zone(BELGRADE)
    assert ws.system.get("tz") == BELGRADE
    wc.set_zone(wc.UTC)
    ws.spine.load_system()
    assert wc.zone() == BELGRADE
    ws.toggles.set_time_zone("not a zone")
    assert ws.system.get("tz") == wc.UTC and wc.zone() == wc.UTC


def test_the_settings_row_opens_the_picker_and_a_pick_sets_the_zone(tmp_path):
    from runtime import host_app
    ws = build_ws(tmp_path)
    ws.open_settings()
    sl = ws.settings_layer
    i = sl.row_index("tz")
    assert sl._settings_rows()[i] == ("tz", "TIME ZONE", "tz")
    import settings_rows
    assert settings_rows.s.tz_place == "UTC"           # the row says it
    sl.settings_adjust(1, i)
    assert sl.has_page() and sl.page == "tz"
    sl._draw_page()
    pick = [k for k, (p, _tz) in enumerate(wc.ZONES) if p == "Tokyo"][0]
    # focus on Tokyo's row (a long list lays out the rows in view and the
    # focused one, native/moy_uitree's draw_vrows) and A on its link
    want = wc.ZONES[pick][1] + "/use"
    page = sl.pages.pages["tz"]
    page.want_focus = want              # a handler's ui.focus(KEY): lands where the row draws
    for _ in range(2):
        sl._draw_page()
    assert page.focus_key == want
    drv = host_app.ConsoleDriver(ws)
    drv.press("a")
    for _ in range(3):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert not sl.has_page()
    assert wc.zone() == "JST-9" and ws.system.get("tz") == "JST-9"
    assert wc.place(wc.zone()) == "Tokyo"
    sl.open_page("tz")
    sl.back()
    assert not sl.has_page()


def test_the_zone_stays_on_its_console_and_the_server_on_its_board():
    from runtime import moy_sync
    assert moy_sync.key_class("tz") == moy_sync.LOCAL
    assert moy_sync.key_class("ntp_server") == moy_sync.BOARD


def test_an_app_asks_whether_the_clock_is_synced():
    from runtime import moybyte
    _kernel(0)
    assert moybyte.clock_synced() is False
    _kernel(1)
    assert moybyte.clock_synced() is True


def test_an_app_reads_the_clock_in_unix_seconds_and_local_time_once_synced(monkeypatch):
    """moybyte.clock() is one epoch on every tier (a board's time.time()
    counts from 2000); its local half is the zone's, absent until synced."""
    from runtime import moybyte
    monkeypatch.setattr(wc, "_now", lambda: _at(2026, 7, 1, 12))
    wc.set_zone(BELGRADE)
    _kernel(0)
    assert moybyte.clock() == _at(2026, 7, 1, 12)
    assert moybyte.clock(True) is None
    _kernel(1)
    assert moybyte.clock(True) == _at(2026, 7, 1, 14), "Belgrade's summer, UTC+2"


# -- the time a certificate's dates are read against ----------------------------------

LEAP = 400 * 86400                                 # moy_net.h's MOY_CLOCK_LEAP_MAX
DAY = 86400


def test_tls_reads_the_floor_before_ntp_and_a_clock_set_past_it_as_set():
    from runtime.host import net_binding
    lib = net_binding._lib()
    floor = lib.moy_clock_build_day()
    assert floor % DAY == 0 and floor <= time.time() < floor + 2 * DAY + LEAP
    uptime = 120                                   # a board's clock before NTP
    assert lib.moy_clock_cert_time(uptime, floor, 0) == floor
    assert lib.moy_clock_future_counts(uptime, floor, 0) == 0
    later = floor + 30 * DAY                       # a clock set past the floor
    assert lib.moy_clock_cert_time(later, floor, 0) == later
    assert lib.moy_clock_future_counts(later, floor, 0) == 1
    assert floor % DAY == 0 and floor <= time.time() < floor + 3 * DAY + LEAP

def test_an_ntp_answer_is_trusted_only_from_the_floor_to_the_leap_past_it():
    from runtime.host import net_binding
    lib = net_binding._lib()
    floor = lib.moy_clock_build_day()
    # trusted: the clock as it reads, a not-yet-valid date held against a
    # certificate
    for at in (floor, floor + 90 * DAY, floor + LEAP):
        now = at + 3600
        assert lib.moy_clock_cert_time(now, floor, at) == now
        assert lib.moy_clock_future_counts(now, floor, at) == 1
    # an answer before the floor (a clock moved back, to pass a certificate
    # that expired) or past the leap: the floor, and no date in the future
    # counts
    for at in (floor - DAY, floor - 5 * 365 * DAY, floor + LEAP + 1, floor + 30 * 365 * DAY):
        assert lib.moy_clock_cert_time(at + 60, floor, at) == floor
        assert lib.moy_clock_future_counts(at + 60, floor, at) == 0


def test_a_certificate_s_start_date_reads_as_unix_time():
    from runtime.host import net_binding
    lib = net_binding._lib()
    import calendar
    for t in ((1970, 1, 1, 0, 0, 0), (2000, 2, 29, 12, 30, 5), (2026, 11, 9, 23, 59, 59),
              (2038, 1, 19, 3, 14, 8), (2100, 3, 1, 0, 0, 0)):
        assert lib.moy_clock_civil(*t) == calendar.timegm(t + (0, 0, 0)), t


# -- a browser's page: the browser's zone ------------------------------------------------

@pytest.mark.parametrize("minutes,tz,label", [
    (0, "UTC0", "UTC"), (60, "<UTC+1>-1", "UTC+1"), (120, "<UTC+2>-2", "UTC+2"),
    (-210, "<UTC-3:30>3:30", "UTC-3:30"), (345, "<UTC+5:45>-5:45", "UTC+5:45"),
    (-480, "<UTC-8>8", "UTC-8")])
def test_a_fixed_zone_is_its_minutes_east_all_year(minutes, tz, label):
    assert wc.fixed(minutes) == tz
    z = wc.parse(tz)
    assert z is not None and z[1] == minutes * 60 and z[2] is None
    assert wc.place(tz) == label


def test_the_page_s_console_keeps_the_browser_s_time(tmp_path, monkeypatch):
    """A browser's page says how far east of UTC its browser stands (the
    `page` event's `tz`, minutes), and the bar's clock reads that zone: the
    phone's 8:38 was the console's 07:37 before. Said again when summer
    time turns, it moves. A zone chosen in Settings is the console's own
    and stays."""
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                    "firmware", "web_runner"))
    import page_link
    ws = build_ws(tmp_path)
    ws.page = page_link.PageLink()
    bar = ws.bar_layer
    _kernel(1)
    monkeypatch.setattr(wc, "_now", lambda: _at(2026, 12, 22, 7, 37))
    bar.clock_at = -1
    assert bar.clock_text() == "07:37"
    ws.page.heard(ws, {"tz": 60})
    assert bar.clock_text() == "08:37" and ws.system.get("tz") is None, "followed, not kept"
    ws.page.heard(ws, {"tz": 120})                  # summer time's turn
    assert bar.clock_text() == "09:37"
    ws.page.heard(ws, {"tz": -210})
    assert bar.clock_text() == "04:07"
    ws.toggles.set_time_zone(BELGRADE)              # chosen in Settings
    ws.page.heard(ws, {"tz": -480})
    assert wc.zone() == BELGRADE and bar.clock_text() == "08:37"


@pytest.mark.parametrize("place,tz", wc.ZONES)
def test_the_zone_left_for_a_time_with_no_vm_agrees_with_offset(place, tz):
    """`summers()`, what C reads a service's local time by with no VM
    (moy_app.h), against `offset` an hour at a time around each change and a
    day at a time elsewhere."""
    wc.set_zone(tz)
    std, dst, until, ends = wc.summers()
    now = wc.now()
    assert until > now + 10 * 365 * 86400 and len(ends) <= 2 * wc.SUMMERS
    around = [t + h * 3600 for t in ends for h in range(-2, 3) if now <= t + h * 3600 < until]
    for t in list(range(now, until, 86400)) + around:
        summer = any(ends[i] <= t < ends[i + 1] for i in range(0, len(ends), 2))
        assert (dst if summer else std) == wc.offset(t), (place, t)
