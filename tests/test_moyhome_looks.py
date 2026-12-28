"""Moy Home's looks (tests/fixtures/apps/moyhome.moy, printed.json and window.json): the page that
shows both as small pictures of this home, what it keeps, the night by the
hour, and a console that lets no app wear one."""

import time
from pathlib import Path

import pytest

from runtime import app_perms
from runtime.toolkit import ui_draw
from test_moyhome_pages import ARRANGE, GEAR, H_, LOOK, Hand, _title

PRINTED, WINDOW = (330, 400), (950, 400)
DAY, NIGHT, HOUR, DONE = (222, H_ - 60), (305, H_ - 60), (408, H_ - 60), (1126, H_ - 60)


@pytest.fixture
def hand(tmp_path):
    a = Hand(tmp_path, theme="window:light")
    a.lua("NOON = moybyte.clock(1) // 86400 * 86400 + 43200; NOW = NOON; "
          "local c = moybyte.clock; moybyte.clock = function(z) if z then return NOW end return c() end")
    a.frames(10)
    yield a
    a.ws.spine.exit()
    a.home.close()


def worn(hand):
    return hand.ws.look.theme_name, hand.ws.look.theme_variant


def until(hand, true, most=5.0):
    """The page's beat is the clock's, not the frame's."""
    t = time.time()
    while not true():
        if time.time() - t > most:
            return False
        hand.frames()
        time.sleep(0.005)
    return True


def test_a_look_is_picked_from_its_picture_and_kept(hand):
    assert worn(hand) == ("window", "light")
    hand.tap(*GEAR)
    hand.tap(*LOOK)
    hand.tap(*PRINTED)
    assert worn(hand) == ("printed", "light") and hand.value("(prefs.get('look'))") == "printed"
    hand.tap(*NIGHT)
    assert worn(hand) == ("printed", "dark") and hand.value("(prefs.get('light'))") == "night"
    hand.tap(*WINDOW)
    hand.tap(*DONE)
    assert worn(hand) == ("window", "dark") and hand.where()[:2] == ("home", 0)
    assert hand.ws.system.get("theme") not in ("window", "printed")
    hand.ws.spine.exit_to_caller()
    hand.frames(3)
    assert worn(hand)[0] == "moy"
    hand.ws.home.launch_named("Moy Home")
    hand.frames(12)
    assert worn(hand) == ("window", "dark")


def test_by_the_hour_night_comes_by_itself(hand):
    hand.tap(*GEAR)
    hand.tap(*LOOK)
    hand.tap(*HOUR)
    hand.tap(*DONE)
    assert worn(hand) == ("window", "light")
    for hour, variant in ((19.9, "light"), (20.1, "dark"), (30.9, "dark"), (31.1, "light")):
        hand.lua("NOW = NOON + %d" % ((hour - 12) * 3600))
        if variant == "light":
            hand.lua("TICKS = 0; local b = moybyte.clock; moybyte.clock = function(z) if z then TICKS = TICKS + 1 end return b(z) end")
            assert until(hand, lambda: int(hand.value("TICKS")) > 6)
        assert until(hand, lambda: worn(hand) == ("window", variant)), hour


def test_the_small_pictures_show_the_home_as_it_is_now(hand):
    import look_shots
    hand.tap(*GEAR)
    hand.tap(*LOOK)
    hand.frames(30)
    hand.ws.pointer.visible = False

    def shot():
        hand.ws.mark_dirty()
        hand.frames(2)
        return look_shots._image(hand.ws).crop((0, 120, 1280, 620)).tobytes()
    seen = [shot()]

    def still():
        hand.frames(8)
        seen.append(shot())
        return seen[-1] == seen[-2]
    assert until(hand, still, 20.0)
    a = seen[-1]
    hand.lua("NOW = NOW + 60")
    assert until(hand, lambda: shot() != a)


@pytest.mark.parametrize("size", ["1024x600", "1280x800", "800x1280"])
def test_no_line_of_a_small_picture_is_lost(tmp_path, size):
    """The rules of the printed page, and the dashes round a room that is offline: a pixel wide at least."""
    import look_shots
    w, h = map(int, size.split("x"))
    a = Hand(tmp_path, theme="window:light", size=size)
    try:
        assert until(a, lambda: a.value("setup_now()").startswith("ok"))
        a.tap(w - 48, 106)
        a.tap(300, 230)
        assert _title() == "Look"
        a.frames(20)
        a.ws.pointer.visible = False

        def lines():
            """The rows and the columns that a line begins on: the printed page's rules, the dashes' sides."""
            a.ws.mark_dirty()
            a.frames(2)
            px = look_shots._image(a.ws).convert("L").load()
            dark = [y for y in range(150, h - 120) if all(px[x, y] < 90 for x in range(60, w // 2 - 60))]
            rows = [y for y in dark if y - 1 not in dark]
            return rows, [x for x in range(w // 2, w // 2 + 60)
                          if rows and 6 < sum(px[x, y] < 130 for y in range(rows[-1], h - 150))]
        # one rule under the bar and one under the clock; what is offline comes with the house's answers
        assert until(a, lambda: len(lines()[0]) >= 2 and lines()[1]), lines()
    finally:
        a.ws.spine.exit()
        a.home.close()


def test_a_console_that_lets_it_wear_none_offers_none(tmp_path):
    a = Hand(tmp_path)
    try:
        app = app_perms.app_id(a.ws.run.project.cart)
        a.ws.spine.exit_to_caller()
        a.frames(3)
        a.ws.consent.record(app, ["http", "prefs", "launch"])
        a.ws.home.launch_named("Moy Home")
        a.frames(12)
        assert worn(a) == ("moy", "light")
        a.tap(*GEAR)
        a.tap(*LOOK)                    # Night stands there
        assert ui_draw.page_title(ui_draw.RUN_UI) != "Look" and a.where()[:2] == ("home", 1)
        assert ARRANGE[1] < LOOK[1]
    finally:
        a.ws.spine.exit()
        a.home.close()


def test_its_cover_is_its_icon_as_the_console_covers_its_own_apps():
    """The desk and a window wear the slot its id names, the launcher the cover made of it, on
    peach: its title's own block is sky blue, and a house on that is Home Assistant's logo's."""
    import json
    import gen_covers
    import try_moyhome
    from runtime.toolkit import iconsets
    cart = Path(try_moyhome.CART)
    manifest = json.loads((cart / "manifest.json").read_text())
    assert manifest["id"] in iconsets.SLOT and gen_covers.app_slot(manifest) == manifest["id"]
    assert (cart / "cover.png").read_bytes() == gen_covers.app_cover(manifest, (15, 1))


class Small(Hand):
    """Moy Home at text size 1 in the window look, whose keys are white or red on the page's sand."""

    def __init__(self, tmp_path, size):
        super().__init__(tmp_path, size=size, theme="window:light", font_scale=1)
        assert self.value("FS") == "1"
        self.w, self.h = map(int, size.split("x"))
        self.top = self.h - int(self.value("select(4, content_rect())"))
        self.low = self.h < self.w
        self.frames(4)

    def at(self, x, y):
        """A tap at a part of the width, and at the page's `y`, one under 0 from its foot."""
        self.tap(int(self.w * x), self.h + y if y < 0 else self.top + y)
        self.frames(20)

    def glass(self):
        import look_shots
        self.ws.pointer.visible = False
        self.ws.mark_dirty()
        self.frames(3)
        return look_shots._image(self.ws).convert("RGB")

    def keys(self, x):
        """(top, height) of each key down the page at a part of the width: what stands off the sand
        and is mostly a key's white or red."""
        im, out, run = self.glass(), [], []
        for y in range(self.top, self.h + 1):
            p = im.getpixel((int(self.w * x), y)) if y < self.h else SAND
            if max(abs(a - b) for a, b in zip(p, SAND)) > 5:
                run.append(min(p) >= 243 or p[0] > 180 and p[1] < 120 and p[2] < 90)
                continue
            if sum(run) > max(8, len(run) // 3):
                out.append((y - len(run) - self.top, len(run)))
            run = []
        return out


SAND = 238, 233, 220
FINGER = 52         # pixels: 9 mm on a 10 inch glass 1280 wide, 11 on one 1024 wide
SIZES = "600x1064", "1024x640", "800x1320", "1280x840"


@pytest.fixture(params=SIZES)
def small(request, tmp_path):
    a = Small(tmp_path, request.param)
    yield a
    a.ws.spine.exit()
    a.home.close()


def _all_a_finger(keys, n):
    assert len(keys) == n and min(h for _, h in keys) >= FINGER, keys


def test_home_s_keys_are_a_finger_high_at_text_size_1(small):
    """A desk's spacing is twice as many pixels there, which every page counts."""
    _all_a_finger(small.keys(.12)[-1:], 1)


def test_asking_and_a_recipe_are_a_finger_high_at_text_size_1(small):
    small.at(.12, -60)
    assert small.where()[2] == "ask"
    n = 1 if small.w >= 640 else 3              # what to try, in a row or one under the other
    if small.low and small.h < 700:             # the keyboard waits for a tap, and leaves the page's keys above it
        small.at(.4, 40)
        keys = small.keys(.1)
        _all_a_finger(keys[:3] + small.keys(.9)[1:2], 4)
        try_ = keys[2]
    else:
        keys = small.keys(.1)
        _all_a_finger(keys[:2 + n] + small.keys(.9)[1 + n:2 + n], 3 + n)
        try_ = keys[1]
    small.at(.12, try_[0] + 20)
    small.until(lambda w: w[2] == "ask")
    small.frames(10)
    assert _title() == "Pancakes for four"
    for step in range(1, 5):                    # each step stands whole: a drag moves nothing
        was = small.glass()
        for y in (300, 260, 200, 140):
            (small.drv.touch if y == 300 else small.drv.touch_drag)(small.w // 2, small.top + y)
            small.frames()
        small.drv.touch_up()
        small.frames(20)
        now = small.glass()
        body = (0, small.top, small.w, small.h - 110)
        assert was.crop(body).tobytes() == now.crop(body).tobytes(), step
        _all_a_finger(small.keys(.08)[-1:] + small.keys(.78)[-1:], 2)
        if step < 4:
            small.at(.88, -50)


def test_arranging_is_a_finger_high_at_text_size_1(small):
    small.tap(small.w - 32, small.top + 34)
    small.frames(30)
    small.at(.5, 73)
    assert _title() == "Arrange"
    _all_a_finger(small.keys(.08)[-2:], 2)      # Ask helper, and the page's own under it
    if not small.low:
        _all_a_finger(small.keys(.08)[:1] + small.keys(.9)[:1], 2)
    small.at(.12 if not small.low else .27, -45)            # Beside: what could stand there
    im = small.glass()
    red = [y for y in range(small.top, small.h)
           if any(p[0] > 180 and p[1] < 120 and p[2] < 90
                  for p in (im.getpixel((x, y)) for x in range(int(small.w * .55), int(small.w * .8), 8)))]
    assert len(red) >= FINGER


def test_the_setup_is_a_finger_high_at_text_size_1(small):
    small.tap(small.w - 32, small.top + 34)
    small.frames(30)
    small.at(.5, 284)
    assert _title() == "Moy Home"
    connect = small.keys(.1)[-1]
    _all_a_finger([connect], 1)
    boxes = small.keys(1 - 34 / small.w)[:2]            # the address's box and the token's, a row each
    assert boxes[1][0] - boxes[0][0] >= FINGER
    small.at(.1, connect[0] + 20)
    assert until(small, lambda: _title() == "Your home", 20.0), (
        _title(), small.value("setup_now()"))
    small.frames(10)
    for _ in range(12 if small.low else 4):              # to its end
        for y in (400, 300, 200, 60):
            (small.drv.touch if y == 400 else small.drv.touch_drag)(small.w // 2, small.top + y)
            small.frames()
        small.drv.touch_up()
        small.frames(20)
    _all_a_finger(small.keys(.1)[-1:], 1)


def test_a_window_made_large_as_the_app_opens_has_the_large_page(tmp_path):
    """The look it wears as it opens has the desk make its window again, at the size it had."""
    import try_moyhome
    from runtime import host_app
    ws, home = try_moyhome.console("800x1280", theme="window:light", font_scale=1, save_dir=str(tmp_path), desk=True)
    drv = host_app.ConsoleDriver(ws)
    try:
        drv.frame(1 / 30)
        ws.wm.toggle_max(ws.wm.windows["desktop"])
        for _ in range(8):
            drv.frame(1 / 30)
        room = ws.app_content_rect()
        assert room[2:] == (800, 1240)
        lua = ws.run.player.lua
        assert lua.exec("local _, _, w, h = content_rect(); ROOM = w .. 'x' .. h", "ask") is None
        assert lua.get_global("ROOM") == "800x1240"
    finally:
        ws.spine.exit()
        home.close()


def test_the_pages_are_built_again_for_a_larger_window(tmp_path):
    """On the desk the app opens in a window, and its pages are built again once it has the glass."""
    a = Hand(tmp_path, size="800x1280", theme="window:light", font_scale=1, desk=True)
    try:
        assert int(a.value("select(3, content_rect())")) < 400 and a.value("FS") == "1"
        def turned():
            assert a.ws.wm.full_key()
            for _ in range(60):                         # past the beat that builds them
                a.frames()
                time.sleep(0.01)
        turned()
        assert int(a.value("select(3, content_rect())")) >= 800
        im = Small.glass(a)
        w, h = im.size
        # Home's own keys stand over the foot, and the page's ground is the look's sand
        assert max(abs(p - q) for p, q in zip(im.getpixel((4, h - 4)), SAND)) <= 5
        ask = [y for y in range(h * 3 // 4, h) if im.getpixel((100, y))[0] > 180 > 120 > im.getpixel((100, y))[1]]
        assert len(ask) >= 35
        a.tap(w - 32, 90)                               # the gear
        a.tap(w // 2, 126)                              # Arrange Home; put back in a window, it is let go
        assert _title() == "Arrange"
        turned()
        assert a.where()[:2] == ("home", 0)
    finally:
        a.ws.spine.exit()
        a.home.close()
