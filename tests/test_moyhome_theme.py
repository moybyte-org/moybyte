"""Moy Home in the console's theme (tests/fixtures/apps/moyhome.moy): its margins and the scene
behind its clock are the theme's, and every key is a finger high at each size of glass."""

import json
import time
from pathlib import Path

import pytest

from test_moyhome_pages import ARRANGE, GEAR, H_, Hand, _title

DONE = 1180, H_ - 40

@pytest.fixture
def hand(tmp_path):
    a = Hand(tmp_path, theme="window:light")
    a.lua("NOON = moybyte.clock(1) // 86400 * 86400 + 43200; NOW = NOON; "
          "local c = moybyte.clock; moybyte.clock = function(z) if z then return NOW end return c() end")
    a.frames(10)
    yield a
    a.ws.spine.exit()
    a.home.close()


def until(hand, true, most=5.0):
    """The page's beat is the clock's, not the frame's."""
    t = time.time()
    while not true():
        if time.time() - t > most:
            return False
        hand.frames()
        time.sleep(0.005)
    return True


def _reads(hand, scene=True):
    """Whether Home's clock reads on what it stands on, a scene or the page's bare ground."""
    import look_shots
    hand.ws.pointer.visible = False
    hand.ws.mark_dirty()
    hand.frames(3)
    im = look_shots._image(hand.ws).convert("RGB")
    words = im.crop((40, 200, 440, 330)).convert("L").getdata()
    ground = set(im.crop((1180, 365, 1280, 425)).getdata())
    return max(words) - min(words) > 120 and (len(ground) > 3) is scene


@pytest.mark.parametrize("name", ["moy", "blocks", "contrast", "window", "printed"])
def test_home_stands_in_the_console_s_theme_and_its_words_read(hand, name):
    for variant in ("light", "dark"):
        hand.ws.look.set_theme(name, variant=variant)
        edge = "20" if name != "printed" else "10"
        assert until(hand, lambda: hand.value("EDGE") == edge and _reads(hand, name != "printed")), variant
        assert hand.where()[:2] == ("home", 0)
    assert hand.ws.look.theme_name == name


def test_a_theme_that_comes_while_a_page_is_open_reaches_the_page_under_it(hand):
    hand.tap(*GEAR)
    hand.ws.look.set_theme("printed", variant="light")
    assert until(hand, lambda: hand.value("EDGE") == "10")
    assert _title() == "Moy Home" and hand.where()[:2] == ("home", 1)
    hand.tap(*ARRANGE)
    assert _title() == "Arrange"
    hand.tap(*DONE)
    assert hand.where()[:2] == ("home", 0) and until(hand, lambda: _reads(hand, False))


def test_a_theme_of_one_s_own_has_a_scene_in_its_colours(tmp_path):
    a = Hand(tmp_path, theme="night:dark")
    try:
        assert set(json.loads(a.value("theme.home()"))) == {"colors"}
        assert until(a, lambda: _reads(a))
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
    """Moy Home at text size 1 in the theme Window, whose keys are white or red on the page's sand."""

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
                run.append(min(p) >= 243 or p[0] > 160 and p[1] < 120 and p[2] < 90)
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
    # Close, a white key in its outline: the two lines across the white card between its own edges
    lines = [y for y in range(small.top, small.h)
             if sum(100 < im.getpixel((x, y))[2] < 225 for x in range(small.w // 2 + 110, small.w // 2 + 150)) > 35]
    assert lines[2] - lines[1] >= FINGER, lines


def test_the_setup_is_a_finger_high_at_text_size_1(small):
    small.tap(small.w - 32, small.top + 34)
    small.frames(30)
    small.at(.5, 213)
    assert _title() == "Moy Home"
    print(small.keys(.1), small.keys(1 - 34 / small.w))
    connect, *others = small.keys(.1)[-3:]              # and the phone, and another token
    _all_a_finger([connect, *others], 3)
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
    """The window made large as the app opens."""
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
        # Home's own keys stand over the foot, and the page's ground is the theme's sand
        assert max(abs(p - q) for p, q in zip(im.getpixel((4, h - 4)), SAND)) <= 5
        ask = [y for y in range(h * 3 // 4, h) if im.getpixel((100, y))[0] > 160 > 120 > im.getpixel((100, y))[1]]
        assert len(ask) >= 35
        a.tap(w - 32, 90)                               # the gear
        a.tap(w // 2, 126)                              # Arrange Home; put back in a window, it is let go
        assert _title() == "Arrange"
        turned()
        assert a.where()[:2] == ("home", 0)
    finally:
        a.ws.spine.exit()
        a.home.close()
