"""Multi-touch from the panel up (docs/multitouch_2026-12.md): the kernel's
contact set (native/moy_input/moy_touch.c), each controller's report of
several contacts (moy_touchdev.c), palm rejection, and the input table's
per-source sets and their merge (moy_input.c), all driven through the host's
binding over I2C fakes. One `pass_()` is one input-task pass and one `poll()`
the frame's side, as on a board.
"""

import pytest

from runtime import moy_input as mi

GT911_ADDR = 0x5D


class _Clock:
    def __init__(self):
        self.t = 1000

    def ms(self):
        return self.t

    def us(self):
        return self.t * 1000

    def sleep_ms(self, n):
        self.t += n


def _rec(x, y, track, size=30):
    """One GT911 contact record: track id, x, y, size, a reserved byte."""
    return bytes((track, x & 0xFF, x >> 8, y & 0xFF, y >> 8, size & 0xFF, size >> 8, 0))


class _GT911(_Clock):
    """A GT911 answering one report at a time: `report` is a list of
    (x, y, track, size), `large` its palm flag; the status clear spends it."""

    def __init__(self, touches=5):
        super().__init__()
        self.touches = touches
        self.report = None
        self.large = False

    def show(self, *contacts, large=False):
        self.report = list(contacts)
        self.large = large

    def readfrom_mem(self, _a, reg, n, addrsize=16):
        if reg == 0x804C:
            return bytes([0x30 | self.touches])
        if reg == 0x814E:
            if self.report is None:
                return b"\x00"
            return bytes([0x80 | (0x40 if self.large else 0) | len(self.report)])
        return b"".join(_rec(*c) for c in self.report)[:n]

    def writeto(self, _a, data):
        if data[:2] == b"\x81\x4e":
            self.report = None


def _gt911(touches=5, palm=None):
    fake = _GT911(touches)
    t = mi.TouchDriver(fake, mi.GT911, 1024, 600, addr=GT911_ADDR)
    t.probe()
    if palm:
        t.palm(*palm)
    return t, fake


def _frame(t, fake, *contacts, large=False, dt=16):
    """One report, one pass, one frame: the pointer's sample."""
    fake.t += dt
    fake.show(*contacts, large=large)
    t.pass_()
    return t.poll(fake.t)


def _ids(t):
    return [c[2] for c in t.table_contacts()]


def _primary(t):
    return [c[2] for c in t.table_contacts() if c[3] & mi.C_PRIMARY]


# -- the controllers' reports ------------------------------------------------

def test_the_gt911_reads_how_many_contacts_its_config_tracks():
    t, _ = _gt911(touches=2)
    assert t.max == 2
    t, _ = _gt911(touches=5)
    assert t.max == 5


def test_a_gt911_report_is_every_contact_with_its_size():
    t, fake = _gt911()
    _frame(t, fake, (100, 200, 0, 25), (700, 300, 1, 40))
    got = t.contacts
    assert [(c[0], c[1], c[3]) for c in got] == [(100, 200, 25), (700, 300, 40)]
    assert got[0][2] < got[1][2]                        # ids rise with press order


def test_the_ft6336_reports_both_points_with_area_and_weight():
    class _FT(_Clock):
        def __init__(self, b):
            super().__init__()
            self.b = b

        def readfrom_mem(self, _a, reg, n, addrsize=8):
            assert reg == 0x02
            return bytes(self.b[:n])

        def writeto(self, _a, _d):
            pass

    p1 = bytes([(2 << 6) | 0, 10, (0 << 4) | 0, 20, 7, 3 << 4])
    p2 = bytes([(2 << 6) | 1, 4, (1 << 4) | 0, 30, 9, 5 << 4])
    t = mi.TouchDriver(_FT(bytes([2]) + p1 + p2), mi.FT6X36, 320, 240, raw_w=320, raw_h=240)
    t.probe()
    assert t.max == 2
    t.pass_()
    t.poll(0)
    assert [(c[0], c[1], c[3]) for c in t.contacts] == [(10, 20, 3 << 8 | 7),
                                                         (260, 30, 5 << 8 | 9)]


# The Guition S3's AXS15231, as its reports read on glass (2026-12-19): one
# finger lower left, then a second lower right, on the upright 320x480.
AXS_ONE = bytes.fromhex("0001800c01cc1819ffffffffffff")
AXS_TWO = bytes.fromhex("00028044 01ae5455 8105 11c6 5556".replace(" ", ""))
AXS_TWO_DOWN = bytes.fromhex("0002804401ae5051 010611c85152")


def test_the_axs15231_reports_both_points():
    """Two fingers on the AXS15231 are two contacts (its report carries a
    count and 6 bytes a contact, the FT6x36's layout): the pad's stick and
    fire held at once."""
    class _AXS(_Clock):
        def __init__(self, b):
            super().__init__()
            self.b = b

        def readfrom(self, _a, n):
            return bytes(self.b[:n])

        def writeto(self, _a, _d):
            pass

    for report, want in ((AXS_ONE, [(12, 460)]), (AXS_TWO_DOWN, [(68, 430), (262, 456)]),
                         (AXS_TWO, [(68, 430), (261, 454)])):
        t = mi.TouchDriver(_AXS(report), mi.AXS, 320, 480)
        t.probe()
        assert t.max == 2
        t.pass_()
        t.poll(0)
        assert [(c[0], c[1]) for c in t.contacts] == want, report.hex()


def test_a_gsl3680_contact_with_no_track_id_is_followed_to_its_nearest_point():
    class _GSL(_Clock):
        def __init__(self):
            super().__init__()
            self.pts = []

        def readfrom_mem(self, _a, reg, n, addrsize=8):
            b = bytes([len(self.pts), 0, 0, 0])
            for x, y in self.pts:
                b += bytes([y & 0xFF, y >> 8, x & 0xFF, x >> 8])
            return b[:n]

        def writeto(self, _a, _d):
            pass

    fake = _GSL()
    t = mi.TouchDriver(fake, mi.GSL3680, 1280, 800)
    t.probe()
    t.available = True
    fake.pts = [(100, 100), (900, 600)]
    t.pass_()
    t.poll(0)
    first = [c[2] for c in t.contacts]
    fake.pts = [(912, 604), (104, 98)]                  # reported in the other order
    t.pass_()
    t.poll(16)
    assert {c[2]: (c[0], c[1]) for c in t.contacts} == {first[0]: (104, 98),
                                                       first[1]: (912, 604)}
    assert all(c[3] is None for c in t.contacts)        # no size from this chip


# -- the pointer is the primary finger ------------------------------------------

def test_a_second_finger_never_moves_the_pointer():
    t, fake = _gt911()
    assert _frame(t, fake, (100, 100, 0)) == (100, 100, True)
    assert _frame(t, fake, (110, 100, 0), (800, 500, 1)) == (110, 100, False)
    assert _frame(t, fake, (120, 100, 0), (820, 500, 1)) == (120, 100, False)
    assert len(_primary(t)) == 1 and _primary(t)[0] == _ids(t)[0]


def test_the_first_fingers_lift_is_a_lift_not_a_jump_to_the_second():
    # A GT911 lists contacts by track id, so the second finger becomes the
    # first record when the first lifts; the pointer lets go instead of
    # jumping there mid-drag.
    t, fake = _gt911()
    _frame(t, fake, (100, 100, 0))
    _frame(t, fake, (100, 100, 0), (800, 500, 1))
    assert _frame(t, fake, (800, 500, 1)) is None
    assert _frame(t, fake, (805, 500, 1)) is None       # a held finger never binds it
    assert _primary(t) == []
    # a new press does, with its edge
    assert _frame(t, fake, (805, 500, 1), (300, 300, 0)) == (300, 300, True)


def test_one_finger_is_the_pointer_it_was():
    t, fake = _gt911()
    assert _frame(t, fake, (10, 20, 0)) == (10, 20, True)
    assert _frame(t, fake, (30, 20, 0)) == (30, 20, False)
    fake.t += 16
    t.pass_()                                           # status not ready: no news
    assert t.poll(fake.t) == (30, 20, False) and not t.fresh
    assert _frame(t, fake) is None and t.fresh          # a fresh report of none


def test_a_held_set_expires_with_the_pointers_bound():
    t, fake = _gt911()
    _frame(t, fake, (10, 20, 0), (500, 300, 1))
    fake.t += mi.TOUCH_HOLD_MS + 1
    assert t.poll(fake.t) is None
    assert t.contacts == []


# -- palm rejection -------------------------------------------------------------

PALM = (10, 100, 60)          # small under 10, large from 100, near 60 px


def _stylus(t, fake, x=200, y=200, *more):
    for _ in range(3):        # MOY_TOUCH_SMALL_RUN small sizes make a stylus
        _frame(t, fake, (x, y, 0, 4), *more)


def test_a_palm_that_lands_beside_a_drawing_stylus_is_ignored():
    t, fake = _gt911(palm=PALM)
    _stylus(t, fake)
    assert _frame(t, fake, (200, 200, 0, 4), (600, 400, 1, 180)) == (200, 200, False)
    assert len(t.contacts) == 2 and len(t.table_contacts()) == 1


def test_a_palm_that_lands_alone_between_strokes_is_ignored():
    t, fake = _gt911(palm=PALM)
    _stylus(t, fake)
    _frame(t, fake)                                     # the stylus lifts
    assert _frame(t, fake, (600, 400, 1, 180), dt=500) is None
    assert t.table_contacts() == []


def test_a_rejected_palm_stays_rejected_as_it_peels_off():
    t, fake = _gt911(palm=PALM)
    _stylus(t, fake)
    _frame(t, fake, (200, 200, 0, 4), (600, 400, 1, 180))
    _frame(t, fake, (200, 200, 0, 4), (600, 400, 1, 30))   # finger-sized now
    assert len(t.table_contacts()) == 1


def test_a_contact_split_off_a_rejected_palm_is_rejected_with_it():
    t, fake = _gt911(palm=PALM)
    _stylus(t, fake)
    _frame(t, fake, (200, 200, 0, 4), (600, 400, 1, 180))
    _frame(t, fake, (200, 200, 0, 4), (600, 400, 1, 180), (640, 420, 2, 30))
    assert len(t.table_contacts()) == 1


def test_the_gt911s_palm_flag_ignores_every_contact_but_the_stylus():
    t, fake = _gt911(palm=PALM)
    _stylus(t, fake)
    _frame(t, fake, (200, 200, 0, 4), (600, 400, 1, 40), large=True)
    assert [c[0] for c in t.table_contacts()] == [200]


def test_a_palm_alone_is_never_the_pointer():
    t, fake = _gt911(palm=PALM)
    assert _frame(t, fake, (600, 400, 1, 180)) is None
    assert t.table_contacts() == []


def test_a_finger_that_flattens_into_a_palm_is_cancelled_with_no_tap():
    t, fake = _gt911(palm=PALM)
    assert _frame(t, fake, (600, 400, 1, 60)) == (600, 400, True)
    assert _frame(t, fake, (602, 400, 1, 180)) is None
    assert t.cancel, "the lift taps nothing"
    assert _frame(t, fake) is None and not t.cancel, "the hand's lift is a plain one"


def test_a_palm_that_had_the_pointer_lets_it_go_to_the_stylus():
    t, fake = _gt911(palm=PALM)
    assert _frame(t, fake, (600, 400, 1, 60)) == (600, 400, True)
    _frame(t, fake, (600, 400, 1, 60), (200, 200, 0, 4))
    _frame(t, fake, (600, 400, 1, 60), (200, 200, 0, 4))
    # the third small size makes it a stylus, and the palm the GT911 flags
    # goes: the pointer binds the stylus with a press of its own
    assert _frame(t, fake, (600, 400, 1, 60), (200, 200, 0, 4), large=True) == (200, 200, True)
    assert [c[0] for c in t.table_contacts()] == [200]


def test_a_finger_beside_the_stylus_stays():
    t, fake = _gt911(palm=PALM)
    _stylus(t, fake)
    _frame(t, fake, (200, 200, 0, 4), (700, 100, 1, 30))
    assert len(t.table_contacts()) == 2


def test_a_board_with_no_bounds_rejects_nothing():
    t, fake = _gt911()
    _stylus(t, fake)
    _frame(t, fake, (200, 200, 0, 4), (600, 400, 1, 180), large=True)
    assert len(t.table_contacts()) == 2


# -- the input table -------------------------------------------------------------

@pytest.fixture
def table():
    return mi.InputTable()


def test_the_frames_contacts_are_every_sources_earliest_press_first(table):
    a = table.source("touch")
    b = table.source("page")
    ids = [mi.contact_id() for _ in range(3)]
    b.contacts([(30, 30, ids[1], 0)])
    a.contacts([(10, 10, ids[0], mi.C_PRIMARY), (20, 20, ids[2], 0)])
    table.begin_frame()
    p = mi.Pointer(1024, 600)
    buf = [[0, 0, 0, 0] for _ in range(mi.CONTACTS)]
    assert table.contacts(p, buf) == 3
    assert [r[2] for r in buf[:3]] == ids
    assert buf[0][3] == mi.C_PRIMARY


def test_a_press_is_an_edge_at_one_merge_even_between_frames(table):
    s = table.source("touch")
    cid = mi.contact_id()
    s.contacts([(10, 10, cid, mi.C_EDGE)])
    s.contacts([(12, 10, cid, 0)])                       # written again before the merge
    p = mi.Pointer(1024, 600)
    buf = [[0, 0, 0, 0] for _ in range(mi.CONTACTS)]
    table.begin_frame()
    table.contacts(p, buf)
    assert buf[0][:2] == [12, 10] and buf[0][3] & mi.C_EDGE
    s.contacts([(14, 10, cid, 0)])
    table.begin_frame()
    table.contacts(p, buf)
    assert not buf[0][3] & mi.C_EDGE


def test_the_merge_keeps_the_earliest_five(table):
    a = table.source("touch")
    b = table.source("page")
    ids = [mi.contact_id() for _ in range(7)]
    a.contacts([(i, 0, ids[i], 0) for i in (1, 3, 5, 6)])
    b.contacts([(i, 0, ids[i], 0) for i in (0, 2, 4)])
    table.begin_frame()
    buf = [[0, 0, 0, 0] for _ in range(mi.CONTACTS)]
    assert table.contacts(mi.Pointer(1024, 600), buf) == 5
    assert [r[2] for r in buf] == ids[:5]


def test_contacts_land_in_the_pointers_surface(table):
    s = table.source("touch")
    s.contacts([(1000, 590, mi.contact_id(), 0), (-5, 2000, mi.contact_id(), 0)])
    table.begin_frame()
    p = mi.Pointer(512, 300)
    p.div = 2
    buf = [[0, 0, 0, 0] for _ in range(mi.CONTACTS)]
    assert table.contacts(p, buf) == 2
    assert [r[:2] for r in buf[:2]] == [[500, 295], [0, 299]]


def test_a_source_that_lets_go_leaves_the_set(table):
    s = table.source("touch")
    s.contacts([(10, 10, mi.contact_id(), 0)])
    table.begin_frame()
    s.contacts([])
    table.begin_frame()
    assert table.contacts(mi.Pointer(100, 100), [[0, 0, 0, 0]]) == 0


def test_a_cancelled_lift_reaches_the_pointer_for_one_frame(table):
    src = table.source("touch")
    p = mi.Pointer(1024, 600)
    src.point(100, 100, True, edge=True)
    table.begin_frame(16)
    table.apply_pointer(p)
    src.point(100, 100, False)
    src.point_cancel()
    table.begin_frame(32)
    table.apply_pointer(p)
    assert not p.down and p.cancel, "the lift is a cancel"
    table.begin_frame(48)
    table.apply_pointer(p)
    assert not p.cancel, "for one frame"
    src.point(100, 100, True, edge=True)
    src.point_cancel()
    table.begin_frame(64)
    table.apply_pointer(p)
    assert p.down and not p.cancel, "a pointer down is never cancelled"


# -- the Waveshare's bounds over the owner's glass ---------------------------------
# tests/fixtures/touch_traces/p4_2026-12-05.jsonl (`tools/board.py p4 touches
# --trace`, 2026-12-05): three taps, two double taps, a pinch, two taps and a
# hold in the bottom band, three flat palms, two rests of the side of a hand.

def _board_palm():
    import os
    from tools import board_config
    t = board_config.profile(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(
        __file__))), "firmware", "esp32_p4_wifi6_touch_lcd_7b"))["touch"]
    return tuple(t.get("palm_" + k, 0) for k in ("small", "large", "near"))


def _replay_p4():
    """The trace's sets as the GT911's reports, a frame each 16 ms: each
    press's (ms, end), and every contact the table showed (ms, size)."""
    import json
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "touch_traces",
                        "p4_2026-12-05.jsonl")
    with open(path) as f:
        rows = [json.loads(line) for line in f]
    t, fake = _gt911(palm=_board_palm())
    t0 = fake.t
    presses, shown, down = [], [], False
    for k, row in enumerate(rows):
        until = rows[k + 1]["ms"] if k + 1 < len(rows) else row["ms"] + 600
        recs = [(c[0], c[1], c[2] % 10, c[3]) for c in row["c"]]
        dt = max(1, row["ms"] + t0 - fake.t)
        while True:
            got = _frame(t, fake, *recs, dt=dt)
            dt = 16
            ms = fake.t - t0
            if got is not None and got[2]:
                presses.append([ms, None])
            if got is None and down:
                presses[-1][1] = "cancel" if t.cancel else "lift"
            down = got is not None
            sizes = {c[2]: c[3] for c in t.contacts}
            shown += [(ms, sizes.get(c[2])) for c in t.table_contacts()]
            if ms + 16 >= until:
                break
    return presses, shown


def test_the_owners_fingers_on_the_waveshare_stay_taps():
    presses, _ = _replay_p4()
    fingers = [e for ms, e in presses if ms < 23000]
    assert fingers and all(e == "lift" for e in fingers), presses


def test_no_palm_sized_contact_of_the_owners_palms_reaches_a_reader():
    _, shown = _replay_p4()
    assert not [s for _ms, s in shown if s is not None and s >= _board_palm()[1]]
