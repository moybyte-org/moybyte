"""The four boards' raw -> glass touch mapping, pinned on sample points.

Every console board maps a controller's raw point onto its glass through the
same four steps -- swap the axes, scale the controller's space onto the
panel's, flip, clamp both ends -- in one body, the kernel's
(native/moy_input/moy_touch.c). Each board's knobs are its board profile's
(board.toml [profile.touch]), read here from the table the image is built from, and the
point goes through the board's real controller protocol (moy_touchdev.c) on a
fake bus: a report on the wire, one pass, the frame's poll. Corners, the
centre, and a press past each axis, per board.

The Waveshare P4's driver once clamped only the upper bound, so with both
flips on an off-glass raw coordinate left it as a point off the opposite edge;
the shared body clamps both ends, and the P4's section pins that.
"""

from pathlib import Path

import pytest

from runtime import moy_input as mi

ROOT = Path(__file__).resolve().parent.parent
BOARDS = {
    "guition_s3": ("guition_jc3248w535", "MOYBYTE_GUITION_S3", 320, 480),
    "guition_p4": ("guition_jc8012p4a1c", "MOYBYTE_GUITION_P4", 1280, 800),
    "tdeck": ("lilygo_t_deck_plus_mainline", "MOYBYTE_TDECK", 320, 240),
    "p4": ("esp32_p4_wifi6_touch_lcd_7b", "MOYBYTE_P4", 1024, 600),
    "elecrow_p4": ("elecrow_crowpanel_p4_10_1", "MOYBYTE_ELECROW_P4", 1024, 600),
    "cores3": ("m5stack_cores3_se", "MOYBYTE_CORES3", 320, 240),
}


def knobs(board):
    """A board's touch knobs: its board.toml [profile.touch] as the image's C
    reads it (board_config.profile), under the old define names."""
    from tools import board_config
    t = board_config.profile(str(ROOT / "firmware" / BOARDS[board][0]))["touch"]
    out = {k.upper().replace("PALM_", ""): v for k, v in t.items() if k != "edges"}
    if "edges" in t:
        out["EDGES"] = tuple(tuple(zip(at, gain)) for at, gain in t["edges"])
    return out


class _Bus:
    """Every controller's reads, answering one report: a GT911's status and
    contact record (by register), the GSL3680's eight bytes at 0x80, the AXS15231's
    eight after its command."""

    def __init__(self, report, gt911_status=None):
        self.report = report
        self.status = gt911_status

    def readfrom_mem(self, _a, reg, n, addrsize=8):
        if reg == 0x814E:
            return bytes([self.status])
        return self.report[:n]

    def readfrom(self, _a, n):
        return self.report[:n]

    def writeto(self, _a, _data):
        pass


def _report(kind, x, y, yx=False):
    if kind == mi.GT911:
        a, b = (y, x) if yx else (x, y)
        return bytes((0, a & 0xFF, a >> 8, b & 0xFF, b >> 8, 20, 0, 0))
    if kind == mi.GSL3680:
        return bytes((1, 0, 0, 0, y & 0xFF, (y >> 8) & 0x0F, x & 0xFF, (x >> 8) & 0x0F))
    return bytes((0, 1, (x >> 8) & 0x0F, x & 0xFF, (y >> 8) & 0x0F, y & 0xFF, 0, 0)) + b"\xff" * 6


def _point(board, raw_x, raw_y, **over):
    k = knobs(board)
    k.update(over)
    _d, _b, w, h = BOARDS[board]
    w = over.pop("W", w)
    h = over.pop("H", h)
    kind = k["KIND"]
    yx = bool(k.get("YX", 0))
    bus = _Bus(_report(kind, raw_x, raw_y, yx), gt911_status=0x81)
    t = mi.TouchDriver(bus, kind, w, h, addr=k.get("ADDR", 0),
                       swap_xy=bool(k["SWAP"]), flip_x=bool(k["FLIP_X"]),
                       flip_y=bool(k["FLIP_Y"]), raw_w=k.get("RAW_W", 0),
                       raw_h=k.get("RAW_H", 0), raw_x0=k.get("RAW_X0", 0),
                       raw_y0=k.get("RAW_Y0", 0), yx=yx, edge_w=k.get("EDGE_W", 0),
                       edge_h=k.get("EDGE_H", 0), edges=k.get("EDGES"),
                       clear_first=bool(k.get("CLEAR_FIRST", 0)),
                       extrapolate=bool(k.get("EXTRAPOLATE", 0)))
    t.probe()
    t.available = True                  # a GSL3680 is up once its upload signs
    t.pass_()
    x, y, _edge = t.poll(0)
    return x, y


# -- the Guition S3's AXS15231: portrait 320x480, as the panel reads ------------

def test_the_guition_s3s_baked_knobs():
    k = knobs("guition_s3")
    assert (k["SWAP"], k["FLIP_X"], k["FLIP_Y"]) == (0, 0, 0)
    assert k["EXTRAPOLATE"] == 1 and k["HOLD_MS"] == 90


@pytest.mark.parametrize("raw, glass", [
    ((0, 0), (0, 0)),              # the panel's corners are the console's
    ((319, 0), (319, 0)),
    ((0, 479), (0, 479)),
    ((319, 479), (319, 479)),
    ((160, 240), (160, 240)),      # the centre
])
def test_axs_maps_its_corners_and_centre(raw, glass):
    assert _point("guition_s3", *raw) == glass


@pytest.mark.parametrize("raw, glass", [
    ((0, 0), (479, 0)),            # portrait top-left -> landscape top-right
    ((319, 0), (479, 319)),
    ((0, 479), (0, 0)),
    ((319, 479), (0, 319)),
    ((160, 240), (239, 160)),      # the centre
    ((4095, 4095), (0, 319)),      # a 12-bit maximum on both
])
def test_axs_maps_onto_the_turned_screen(raw, glass):
    """Settings' Screen turned to landscape (moy_touch_map_turn, at the
    touch's bring-up when moy_kernel_turned): what the panel's portrait reads
    at (x, y) lands at (479-y, x) on the 480x320 console -- the swap and
    flip_x the landscape console's profile carried."""
    k = knobs("guition_s3")
    assert mi.map_point(*raw, 480, 320, bool(k["SWAP"]), bool(k["FLIP_X"]),
                        bool(k["FLIP_Y"]), turned=True) == glass


@pytest.mark.parametrize("swap, fx, fy", [(s, x, y) for s in (0, 1) for x in (0, 1)
                                          for y in (0, 1)])
def test_a_turn_is_a_quarter_of_any_map(swap, fx, fy):
    """Whatever a board's knobs, the turned map puts the board's own (x, y)
    at (w'-1-y, x): one rule, never a second set of knobs per orientation."""
    for raw in ((3, 7), (100, 20), (250, 400)):
        x, y = mi.map_point(*raw, 320, 480, swap, fx, fy, raw_w=300, raw_h=500, raw_x0=4,
                            raw_y0=9)
        got = mi.map_point(*raw, 480, 320, swap, fx, fy, raw_w=300, raw_h=500, raw_x0=4,
                           raw_y0=9, turned=True)
        assert got == (479 - y, x), (raw, swap, fx, fy)


FLIPS = ("guition_p4", "elecrow_p4", "p4", "cores3")


@pytest.mark.parametrize("board", FLIPS)
@pytest.mark.parametrize("turned", [False, True])
def test_the_other_way_up_puts_a_finger_at_the_opposite_point(board, turned):
    """Settings' Screen the other way up (moy_touch_map_flip): wherever a
    finger lands on the board's screen, turned or not, it lands half a turn
    from there: every corner in its opposite, and so an edge's swipe at the
    opposite edge. The edges' stretch stays the controller's."""
    k = knobs(board)
    w, h = BOARDS[board][2:]
    if turned:
        w, h = h, w
    across = bool(k["SWAP"]) != turned            # the raw x runs along the screen's height
    rw, rh = k.get("RAW_W") or (h if across else w), k.get("RAW_H") or (w if across else h)
    x0, y0 = k.get("RAW_X0", 0), k.get("RAW_Y0", 0)
    args = (w, h, bool(k["SWAP"]), bool(k["FLIP_X"]), bool(k["FLIP_Y"]))
    kw = dict(raw_w=k.get("RAW_W", 0), raw_h=k.get("RAW_H", 0), raw_x0=x0, raw_y0=y0,
              edge_w=k.get("EDGE_W", 0), edge_h=k.get("EDGE_H", 0), edges=k.get("EDGES"), turned=turned)
    seen = set()
    for raw in ((x, y) for x in (x0, x0 + rw // 3, x0 + rw - 1) for y in (y0, y0 + rh // 3, y0 + rh - 1)):
        x, y = mi.map_point(*raw, *args, **kw)
        assert mi.map_point(*raw, *args, flipped=True, **kw) == (w - 1 - x, h - 1 - y), raw
        seen.add((x, y))
    assert len(seen) == 9


@pytest.mark.parametrize("raw, glass", [
    ((350, 240), (319, 240)),      # past the 320 axis -> clamped on x
    ((160, 500), (160, 479)),      # past the 480 axis -> clamped on y
    ((4095, 4095), (319, 479)),    # a 12-bit maximum on both
])
def test_axs_clamps_an_off_glass_press_at_both_ends(raw, glass):
    assert _point("guition_s3", *raw) == glass


# -- the Guition P4's GSL3680: a firmware space scaled onto 1280x800 --------------

# The held targets of 2026-12-05 (raw as the chip read each press, the
# target it was aimed at) and the bezel's reach along each edge.
@pytest.mark.parametrize("raw, aimed", [
    ((56, 35), (40, 40)),
    ((828, 38), (639, 40)),
    ((828, 453), (639, 399)),
    ((1610, 452), (1239, 399)),
    ((55, 871), (40, 759)),
    ((820, 876), (639, 759)),
    ((1595, 877), (1239, 759)),
])
def test_gsl_lands_a_held_target_where_it_was_aimed(raw, aimed):
    x, y = _point("guition_p4", *raw)
    assert abs(x - aimed[0]) <= 12 and abs(y - aimed[1]) <= 12, (raw, aimed, (x, y))


@pytest.mark.parametrize("raw, edge", [
    ((800, 17), (None, 0)),                # the top, against the bezel
    ((1642, 400), (1279, None)),           # the right
    ((800, 883), (None, 799)),             # the bottom
    ((20, 400), (0, None)),                # the left
    ((20, 17), (0, 0)),                    # and the corners
    ((1642, 883), (1279, 799)),
])
def test_gsl_reaches_every_edge_of_the_glass(raw, edge):
    x, y = _point("guition_p4", *raw)
    assert edge[0] is None or abs(x - edge[0]) <= 2, (raw, (x, y))
    assert edge[1] is None or abs(y - edge[1]) <= 2, (raw, (x, y))


@pytest.mark.parametrize("raw, glass", [
    ((25, 19), (5, 3)),                    # top-left
    ((1639, 20), (1276, 6)),               # top-right
    ((1641, 878), (1278, 775)),            # bottom-right
    ((23, 879), (3, 780)),                 # bottom-left
])
def test_gsl_lands_a_corner_hold_in_its_corner(raw, glass):
    """Each corner held as deep as the finger goes (2026-12-05, the median of
    the hold's raw reads): it lands in the corner, the bottom two ~20 px up,
    since a finger in a bottom corner reads as a press 40 px in does."""
    assert _point("guition_p4", *raw) == glass


@pytest.mark.parametrize("raw, glass", [
    ((0, 0), (0, 0)),                      # past the bezel's reach -> clamped
    ((1700, 900), (1279, 799)),
])
def test_gsl_clamps_past_the_fitted_span_at_both_ends(raw, glass):
    assert _point("guition_p4", *raw) == glass


def test_gsl_scales_BEFORE_it_flips():
    """The one order that is observable: with a span that does not divide the
    glass, flipping and then scaling rounds differently from scaling and then
    flipping. The driver scales first."""
    assert _point("guition_p4", 2, 0, W=5, H=5, RAW_W=7, RAW_H=7, RAW_X0=0, RAW_Y0=0,
                  EDGE_W=0, EDGE_H=0, FLIP_X=1) == (3, 0)


def test_gsl_swap_and_flips_apply_after_the_scale():
    base = dict(RAW_W=1664, RAW_H=896, RAW_X0=0, RAW_Y0=0, EDGE_W=0, EDGE_H=0)
    assert _point("guition_p4", 1248, 17, FLIP_X=1, FLIP_Y=1, **base) \
        == (1279 - 960, 799 - 15)
    assert _point("guition_p4", 100, 700, SWAP=1, **base) \
        == (700 * 1280 // 1664, 100 * 800 // 896)


# -- the T-Deck's GT911: a 320x240 controller space, y inverted -------------------

def test_the_tdecks_baked_knobs():
    k = knobs("tdeck")
    assert (k["SWAP"], k["FLIP_X"], k["FLIP_Y"], k["RAW_W"], k["RAW_H"], k["YX"]) \
        == (0, 0, 1, 320, 240, 1)


@pytest.mark.parametrize("raw, glass", [
    ((0, 0), (0, 239)),
    ((319, 0), (319, 239)),
    ((0, 239), (0, 0)),
    ((319, 239), (319, 0)),
    ((160, 120), (160, 119)),
])
def test_tdeck_maps_its_corners_and_centre(raw, glass):
    assert _point("tdeck", *raw) == glass


@pytest.mark.parametrize("raw, glass", [
    ((330, 120), (319, 119)),       # past the x span
    ((160, 250), (160, 0)),         # past the y span -> flipped negative -> 0
    ((65535, 65535), (319, 0)),     # a 16-bit maximum on both
])
def test_tdeck_clamps_an_off_glass_press_at_both_ends(raw, glass):
    assert _point("tdeck", *raw) == glass


# -- the Waveshare P4's GT911: native 1024x600, mounted 180 degrees ---------------

def test_the_p4s_baked_knobs():
    k = knobs("p4")
    assert (k["SWAP"], k["FLIP_X"], k["FLIP_Y"], k["ADDR"], k["CLEAR_FIRST"]) \
        == (0, 1, 1, 0x5D, 1)


@pytest.mark.parametrize("raw, glass", [
    ((0, 0), (1023, 599)),          # the 180-degree mount: TL reads as BR
    ((1023, 0), (0, 599)),
    ((0, 599), (1023, 0)),
    ((1023, 599), (0, 0)),
    ((512, 300), (511, 299)),
])
def test_p4_maps_its_corners_and_centre(raw, glass):
    assert _point("p4", *raw) == glass


@pytest.mark.parametrize("raw, glass", [
    ((1030, 300), (0, 299)),
    ((512, 610), (511, 0)),
])
def test_p4_clamps_an_off_glass_press_at_both_ends(raw, glass):
    assert _point("p4", *raw) == glass


def test_every_board_names_a_controller_the_kernel_drives():
    for board in BOARDS:
        assert knobs(board)["KIND"] in (mi.GT911, mi.GSL3680, mi.AXS, mi.FT6X36), board
