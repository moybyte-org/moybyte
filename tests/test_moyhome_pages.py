"""Moy Home's ways round (tests/fixtures/apps/moyhome.moy/main.lua): the three
places by a swipe and by the bar, home again by itself, asking and a recipe,
and a timer that ends wherever the person is."""

import json
import socket
import time
import zlib
from pathlib import Path

import pytest

from runtime.toolkit import ui_draw
from test_moyhome_source import App
from ws_helpers import no_unlock_banner

W_, H_ = 1280, 800
# Every y is the page's own (Hand.y): from its top, under the console's bar or with none, or under 0 from its foot.
COVER = (820, 450), (820, 560), (840, 505)
FOOT = -56                          # a page's own keys
BAR = 50                            # the three places' bar
APPS, HOUSE, GEAR = (120, BAR), (1105, BAR), (1232, BAR)
ASK, PAINT, ART = (260, -67), (700, -67), (1080, -67)
ARRANGE, NIGHT, SETUP = (300, 102), (300, 174), (300, 248)      # behind the gear


class Hand(App):
    def __init__(self, tmp_path, **kw):
        super().__init__(tmp_path, **kw)
        no_unlock_banner(self.ws)
        self.frames(150)                # the badge its opening found
        self.lua("local c = moybyte.clock; SHIFT = 0; moybyte.clock = function(z) local n = c(z) "
                 "return n and n + SHIFT end")

    def where(self):
        place, over, said = self.value("where_now()").split()
        return place, int(over), said

    def y(self, y):
        """The glass's row of the page's `y`, one under 0 from its foot."""
        ws = self.ws
        _, top, _, h = ws.wm.windows["desktop"].content_rect() if ws.windowed_chrome else ws.app_content_rect()
        return top + (h + y if y < 0 else y)

    def tap(self, x, y):
        self.drv.touch(x, self.y(y))
        self.frames(2)
        self.drv.touch_up()
        self.frames(6)

    def swipe(self, x0, x1, y=300):
        for i in range(6):
            (self.drv.touch_drag if i else self.drv.touch)(x0 + (x1 - x0) * i // 5, y)
            self.frames()
        self.drv.touch_up()
        self.frames(6)

    def swipe_to(self, place, x0, x1):
        """A swipe that must land on `place`: made again where a loaded PC held a frame so long
        that the finger was taken for gone (moy_input's POINTER_LINGER_MS)."""
        for _ in range(4):
            self.swipe(x0, x1)
            if self.where()[0] == place:
                return
        raise AssertionError(self.where())

    def tap_open(self, x, y):
        """A tap that must open a page over the place: made again where it came while the place
        was still sliding in, which a loaded PC draws out."""
        for _ in range(4):
            self.tap(x, y)
            t = time.time()
            while time.time() - t < 1:
                if self.where()[1] == 1:
                    return
                self.frames()
        raise AssertionError(self.where())

    def until(self, want, most=8.0):
        t = time.time()
        while time.time() - t < most:
            self.frames()
            time.sleep(0.005)
            if want(self.where()):
                return
        raise AssertionError(self.where())


@pytest.fixture
def hand(tmp_path):
    a = Hand(tmp_path)
    yield a
    a.ws.spine.exit()
    a.home.close()


@pytest.fixture(params=["whole", "bar"])
def either(request, hand):
    """With the console's bar hidden over the places, as it is, and with "Hide the top bar" off."""
    if request.param == "bar":
        hand.ws.toggles.set_front_bar(False)
        for _ in range(20):                     # its page is built for the room that is left
            hand.frames()
            time.sleep(0.01)
    assert hand.ws.run.whole is (request.param == "whole") and (hand.y(0) == 0) is hand.ws.run.whole
    return hand


def test_the_three_places_lie_in_a_row(either):
    hand = either
    assert hand.where()[0] == "home"
    hand.swipe_to("house", 1000, 300)
    hand.swipe(1000, 300)                       # nothing to the right of it
    assert hand.where()[0] == "house"
    hand.swipe(300, 1000)
    hand.swipe(300, 1000)
    assert hand.where()[0] == "apps"
    hand.tap(*HOUSE)                            # where Apps has Home
    assert hand.where()[:2] == ("home", 0)
    hand.tap(*GEAR)
    hand.tap(*NIGHT)                            # the night is over the place, and no swipe leaves it
    assert hand.where()[:2] == ("home", 1)
    hand.swipe(1000, 300)
    assert hand.where()[:2] == ("home", 1)


def _recipe(hand, step):
    hand.tap_open(*ASK)
    assert hand.where() == ("home", 1, "ask")
    hand.frames(12)                             # (the keyboard stands, the page's keys over the examples)
    hand.tap(200, 314)                          # the first example, "A recipe for pancakes"
    assert "pancakes" in hand.value("home_now().shown.asked")       # (a loaded PC may have its answer already)
    hand.until(lambda w: w[2] == "ask")
    hand.frames(10)
    for _ in range(step - 1):
        hand.tap(W_ * 88 // 100, FOOT)


def test_home_comes_back_by_itself_and_never_out_of_a_recipe(hand):
    hand.lua("IDLE = 300")
    hand.swipe(1000, 300)
    hand.until(lambda w: w[0] == "home")
    hand.lua("IDLE = 60000")                    # a slow PC opens the recipe in more than the 300 ms
    _recipe(hand, 1)
    hand.lua("IDLE = 300")
    for _ in range(80):
        hand.frames()
        time.sleep(0.01)
    assert hand.where()[:2] == ("home", 1)


def _wait(hand, n=80):
    for _ in range(n):
        hand.frames()
        time.sleep(0.01)


def test_a_key_or_a_pad_holds_home_back_and_the_time_is_the_person_s(hand):
    assert hand.value("IDLE") == "180000"
    hand.lua("AT = 9; moybyte.idle = function() return AT end; IDLE = 3000")
    hand.swipe_to("house", 1000, 300)
    for _ in range(3):
        _wait(hand, 60)
        hand.lua("AT = AT - 1")                 # touched since the last look
    assert hand.where()[0] == "house"
    hand.until(lambda w: w[0] == "home")
    hand.lua("IDLE = 60000")
    hand.tap(*GEAR)
    for shown, ms in (("10 minutes", "600000"), ("Never", "nil"), ("1 minute", "60000"), ("3 minutes", "180000")):
        hand.tap(300, 320)
        assert (hand.value("home_now().shown.back_in"), hand.value("IDLE")) == (shown, ms)


def test_a_timer_that_ends_says_so_until_it_is_answered(hand):
    _recipe(hand, 4)
    hand.tap(W_ * 37 // 100, FOOT)               # its minute
    hand.tap(W_ * 12 // 100, FOOT)              # closed: the timer goes on over the places
    hand.lua("IDLE = 300")
    hand.swipe_to("house", 1000, 300)
    assert hand.where()[1] == 0
    hand.lua("SHIFT = 61")
    hand.until(lambda w: w[1] == 1)
    place = hand.where()[0]
    for _ in range(80):                         # past the way home
        hand.frames()
        time.sleep(0.01)
    assert hand.where()[:2] == (place, 1)


def test_an_answer_that_never_comes_is_said(hand):
    hand.tap(*ASK)
    hand.home.up = False
    hand.frames(12)
    hand.tap(200, 314)
    hand.until(lambda w: w[2] == "told", 20)
    assert hand.where()[1] == 1


def test_the_consoles_back_goes_by_home_and_then_out(hand):
    def back():
        assert hand.ws.run.player.face.back()
        for _ in range(8):
            hand.drv.frame(1 / 30)
            time.sleep(0.002)
    hand.tap(*GEAR)
    assert hand.where()[:2] == ("home", 1)
    back()
    assert hand.where()[:2] == ("home", 0)
    hand.swipe_to("house", 1000, 300)
    back()
    assert hand.where()[:2] == ("home", 0)
    back()
    assert hand.ws.run.player.lua is None or hand.ws.wm.app is None


def test_nobody_answers_until_somebody_was_chosen(tmp_path):
    """Assist opens a garage door for whoever asks, so an app nobody chose a
    talker in shows no Ask and sends no sentence."""
    a = Hand(tmp_path)
    try:
        a.lua("prefs.set('talker', false)")
        app = next(c for c in a.ws.carts.all if c["title"] == "Moy Home")
        a.ws.spine.exit_to_caller()
        a.frames(4)
        a.ws.home.launch_named(app["title"])
        a.frames(150)
        a.tap(*ASK)                    # where Ask stands once there is a talker: Paint, till then
        assert a.ws.wm.top_kind() == "artwork"
        a.ws.procs.switch(a.ws.procs.list[0])
        a.frames(4)
        assert a.where()[1] == 0
        a.lua("A = HomeAssistant({ address = 'x', secret = 'home' }); A:say('open the garage', function(t, w) WHY = w end)")
        assert a.value("WHY") == "nobody"
        assert not a.home.answered_by
    finally:
        a.ws.spine.exit()
        a.home.close()


def test_a_sentence_goes_to_the_one_chosen(hand):
    _recipe(hand, 1)
    assert hand.home.answered_by == ["conversation.kitchen_helper"]


def _title():
    return ui_draw.page_title(ui_draw.RUN_UI)


def _until(a, true, most=15.0):
    t = time.time()
    while not true() and time.time() - t < most:
        a.frames()
        time.sleep(0.005)
    assert true()


def _connect(a):
    """The address and the token typed, and Connect."""
    def typed(text):
        for c in text:
            a.drv.type_char(ord(c))
            a.frames(2)
        a.drv.type_char(13)
        a.frames(4)
    a.tap(W_ // 2, 379)
    typed(a.home.url[len("http://"):])
    a.tap(W_ // 2, 620)                 # I have an access token
    a.tap(W_ // 2, 342)
    typed(a.home.token)
    a.tap(W_ // 2, 549)                 # Connect


def _set_up(a):
    """What was found at that address taken as it is."""
    _connect(a)
    _until(a, lambda: _title() == "Your home")
    _make_home(a)


def _make_home(a):
    a.frames(10)
    for _ in range(8):                  # its key, at the page's end
        for y in (700, 600, 400, 150):
            (a.drv.touch if y == 700 else a.drv.touch_drag)(W_ // 2, y)
            a.frames()
        a.drv.touch_up()
        a.frames(30)
    a.tap(W_ // 2, -40)
    a.until(lambda w: w[0] == "home")


def test_the_setup_asks_nobody_by_itself_and_opens_again(tmp_path):
    a = Hand(tmp_path, setup=True)
    try:
        _set_up(a)
        assert a.value("(function() local v = prefs.get('talker'); return v end)()") == "false"
        assert a.where()[:2] == ("home", 0)
        a.tap(*GEAR)
        a.tap(*SETUP)
        assert _title() == "Moy Home"
    finally:
        a.ws.spine.exit()
        a.home.close()


def test_a_console_with_no_wifi_says_so_and_goes_on_once_it_has_one(tmp_path):
    from runtime.host import net_binding as nb
    a = Hand(tmp_path, setup=True)
    try:
        nb._station(True)
        _connect(a)
        _until(a, lambda: "has no Wi-Fi" in a.value("setup_now()"))
        assert _title() == "Moy Home"
        nb._link("192.168.1.9")
        a.ws.spine.exit_to_caller()     # by way of the console's Settings
        a.frames(3)
        a.ws.home.launch_named("Moy Home")
        a.frames(12)
        a.tap(W_ // 2, 269)             # Connect, with the address and the token it kept
        _until(a, lambda: _title() == "Your home")
    finally:
        nb._station(False)
        nb._link(None)
        a.ws.spine.exit()
        a.home.close()


def test_the_house_says_when_the_console_has_no_wifi(tmp_path):
    from runtime.host import net_binding as nb
    a = Hand(tmp_path)
    try:
        nb._station(True)
        for c in a.home.lines:              # a line dies with its network
            c.s.shutdown(socket.SHUT_RDWR)
        _until(a, lambda: a.value("setup_now()").startswith("wifi"))
        nb._link("192.168.1.9")
        _until(a, lambda: a.value("setup_now()").startswith("ok"))
    finally:
        nb._station(False)
        nb._link(None)
        a.ws.spine.exit()
        a.home.close()


def test_the_token_is_in_no_log_no_file_and_no_backup(tmp_path, capfd):
    from runtime import moy_backup
    from runtime.host import moy_log
    a, seq = Hand(tmp_path, setup=True), moy_log.next()
    a.home.token = token = "tok3nThatNobodyReads"
    try:
        _set_up(a)
        a.tap(*GEAR)
        a.tap(*SETUP)                       # and its page again
        a.ws.spine.exit_to_caller()
        a.frames(4)
        assert len([1 for x in a.home.asked if x[1] == "/api/states"]) > 0      # it was taken
        said = "\n".join(str(r[4]) for r in moy_log.read(seq, 100000)) + "".join(capfd.readouterr())
        assert "found" in said and token not in said and token[3:12] not in said
        root = str(tmp_path / "carts")
        path, n = moy_backup.archive(root, str(tmp_path / "backup"))
        files = [f for f in tmp_path.rglob("*") if f.is_file()]
        assert n and len(files) > 4
        for f in files:
            raw = f.read_bytes()
            assert token.encode() not in raw, f
            for at in range(min(len(raw), 64)):         # what is packed, unpacked
                try:
                    assert token.encode() not in zlib.decompressobj(-15).decompress(raw[at:]), f
                except zlib.error:
                    pass
    finally:
        a.ws.spine.exit()
        a.home.close()


@pytest.mark.parametrize("talker", ["conversation.home_assistant", "conversation.kitchen_helper"])
def test_every_example_is_answered_by_the_one_chosen(hand, talker):
    """What somebody taps first does not fail: each talker is offered what it
    can answer, in the language the example is in."""
    hand.lua("X = HomeAssistant({ address = %r, secret = 'home', talker = %r }); GOT = {}" % (hand.home.url, talker))
    count = int(hand.value("#(X:examples())"))
    assert count >= 2
    for i in range(1, count + 1):
        hand.lua("local try, lang = X:examples(); X:say(try[%d], function(text, kind) GOT[%d] = kind end, lang)" % (i, i))
        for _ in range(200):
            hand.lua("X:tick(200)")
            hand.frames()
            time.sleep(0.002)
            if hand.value("GOT[%d]" % i) != "nil":
                break
        assert hand.value("GOT[%d]" % i) == "query_answer", i
    assert set(hand.home.answered_by) == {talker}


def test_a_pin_a_trial_kept_is_gone_and_asked_by_nothing(hand):
    hand.lua("prefs.set('pin', '1234')")
    hand.ws.spine.exit_to_caller()
    hand.frames(4)
    hand.ws.home.launch_named("Moy Home")
    hand.frames(12)
    assert hand.value("prefs.get('pin')") == "nil"
    hand.tap(*GEAR)
    hand.tap(*SETUP)                            # Setup opens at once
    assert ui_draw.page_title(ui_draw.RUN_UI) == "Moy Home"


@pytest.mark.parametrize("at,app", [(PAINT, "artwork"), (ART, "myart")])
def test_a_shortcut_opens_its_app(either, at, app):
    hand = either
    opened = []
    open_app = hand.ws.spine.open_app
    hand.ws.spine.open_app = lambda a, *more: (opened.append(a), open_app(a, *more))[1]
    hand.tap(*at)
    assert hand.ws.app(app) is not None and opened == [hand.ws.app(app)]


def test_apps_shows_what_is_installed_and_opens_it(hand):
    import look_shots
    hand.tap(*APPS)
    _until(hand, lambda: hand.value("(function() local n = 0; for _ in pairs(APPS) do n = n + 1 end; return n end)()") > "2")
    yellow = (255, 238, 32)                     # Paint's own: apps first, its cover on its card
    _until(hand, lambda: look_shots._image(hand.ws).convert("RGB").getpixel((60, hand.y(204))) == yellow)
    opened = []
    open_app = hand.ws.spine.open_app
    hand.ws.spine.open_app = lambda a, *more: (opened.append(a), open_app(a, *more))[1]
    hand.tap(130, 244)
    assert opened == [hand.ws.app("artwork")]


def test_without_leave_to_see_what_is_installed_apps_says_so(hand):
    hand.lua("moybyte.installed = function() return nil, 'DENIED' end")
    hand.ws.spine.exit_to_caller()
    hand.frames(4)
    hand.ws.consent.record("moyhome", ["http", "prefs", "launch", "appearance"])
    hand.ws.home.launch_named("Moy Home")
    hand.frames(12)
    hand.tap(*APPS)
    hand.frames(6)
    assert hand.where()[0] == "apps" and hand.ws.cart_error is None


def test_a_room_says_why_it_has_no_figure_and_how_humid_it_is(hand):
    def notes():
        return [hand.value("note_of({ temp = 'sensor.%s_temperature', damp = 'sensor.%s_humidity' })" % (r, r))
                for r in ("bedroom", "kitchen", "living_room")]
    _until(hand, lambda: notes() == ["Offline", "52%", "48%"])


def test_house_is_one_page_that_scrolls_and_what_plays_stays(either):
    import look_shots
    hand = either

    def shown(box):
        x0, y0, x1, y1 = box
        return look_shots._image(hand.ws).crop((x0, hand.y(y0), x1, hand.y(y1))).tobytes()
    hand.tap(*HOUSE)
    until, last = time.monotonic() + 20, None
    while time.monotonic() < until:             # until what plays, its cover and the lists are in
        for _ in range(120):
            hand.frames(1)
            time.sleep(0.005)
        now = shown((0, 84, W_, FOOT))
        if now == last:
            break
        last = now
    assert hand.where()[:2] == ("house", 0)
    plays, lists = (30, 94, W_ // 2 - 20, FOOT - 60), (W_ // 2 + 10, 94, W_ - 20, FOOT - 60)
    before = shown(plays), shown(lists)
    hand.drv.touch(900, 600)
    hand.frames(2)
    for y in range(560, 160, -40):
        hand.drv.touch_drag(900, y)
        hand.frames(1)
    hand.drv.touch_up()
    hand.frames(30)
    assert hand.where()[:2] == ("house", 0)
    after = shown(plays), shown(lists)
    assert after[0] == before[0] and after[1] != before[1]


def test_a_page_over_a_place_is_built_once_for_its_bar_and_the_place_not_again(hand):
    hand.lua("BUILT = ''; local push = ui.push; ui.push = function(p, ...) BUILT = BUILT .. p .. ' ' return push(p, ...) end")
    hand.tap(*GEAR)
    for _ in range(30):
        hand.frames()
        time.sleep(0.01)
    assert hand.y(0) > 0 and hand.value("BUILT") == "more more "
    assert hand.ws.run.player.face.back()
    for _ in range(30):
        hand.frames()
        time.sleep(0.01)
    assert hand.y(0) == 0 and hand.where()[:2] == ("home", 0) and hand.value("BUILT") == "more more "


# -- arranging ---------------------------------------------------------------------

def _arranged(hand):
    hand.tap(*GEAR)
    hand.tap(*ARRANGE)
    hand.frames(20)
    assert hand.where()[:2] == ("home", 1)


def _tree(hand):
    """Home's tree as the app keeps it: [direction, shares, node, ...]."""
    v = hand.value("JSON.text(prefs.get('tree_side'))")
    return None if v in ("null", "nil") else json.loads(v)


def _ids(n):
    return [n] if isinstance(n, str) else [i for k in n[2:] for i in _ids(k)]


def _drag(hand, x0, y0, x1, y1):
    hand.drv.touch(x0, y0)
    hand.frames(2)
    for i in range(1, 9):
        hand.drv.touch_drag(x0 + (x1 - x0) * i // 8, y0 + (y1 - y0) * i // 8)
        hand.frames()
    hand.drv.touch_up()
    hand.settle()


KEYS = ["undo", "beside", "below", "swap", "remove", "done"]


def _key(hand, name):
    hand.tap(125 + 206 * KEYS.index(name), -60)
    hand.settle()


@pytest.fixture
def arranging(hand):
    def settle():                               # what a divider left is read on the beat
        for _ in range(12):
            hand.frames()
            time.sleep(0.03)
    hand.settle = settle
    _arranged(hand)
    return hand


def test_a_divider_gives_one_part_room_and_stops_at_the_other_s_least(arranging):
    hand = arranging
    assert _tree(hand) is None
    row = 180                                   # between the clock and the weather
    _drag(hand, W_ // 2, row, 480, row)
    clock, sky = _tree(hand)[2][1]
    assert clock < sky
    _drag(hand, round(24 + clock * 2 + 12), row, 60, row)
    least = _tree(hand)[2][1][0]
    assert least >= 150 and least < clock       # PARTS.clock's own
    _key(hand, "undo")
    assert _tree(hand)[2][1] == [clock, sky]
    _key(hand, "undo")
    assert _tree(hand)[2][1] == [1, 1]
    _key(hand, "undo")                          # nothing left to undo
    assert _tree(hand)[2][1] == [1, 1]


def test_a_part_comes_beside_another_changes_places_and_goes(arranging):
    hand = arranging
    hand.tap(1080, 124)                         # the weather, no key of it pressed
    _key(hand, "remove")
    assert "weather" not in _ids(_tree(hand))
    hand.tap(300, 124)                          # the clock
    _key(hand, "beside")
    hand.tap(W_ // 2, 244)                      # one of the list
    hand.settle()
    after = _tree(hand)
    assert after[2][0] == "row" and after[2][2] == "clock" and len(_ids(after)) == 7
    hand.tap(1080, 124)
    _key(hand, "remove")
    assert _ids(_tree(hand))[0] == "clock" and len(_ids(_tree(hand))) == 6
    _key(hand, "done")
    hand.frames(20)
    assert hand.where()[:2] == ("home", 0)


def test_what_was_arranged_is_there_the_next_time(arranging):
    hand = arranging
    hand.tap(1080, 124)
    _key(hand, "remove")
    kept = _tree(hand)
    assert hand.ws.run.player.face.back()       # the console's Back is Done
    hand.frames(20)
    assert hand.where()[:2] == ("home", 0)
    hand.ws.spine.exit_to_caller()
    hand.frames(4)
    hand.ws.home.launch_named("Moy Home")
    hand.frames(12)
    assert _tree(hand) == kept and "weather" not in _ids(kept)


def test_a_press_on_a_still_part_is_no_press_of_its_keys(arranging):
    hand = arranging
    opened = []
    hand.ws.spine.open_app = lambda a, *more: opened.append(a)
    hand.tap(700, -135)                     # Paint's own key, standing still
    assert not opened and hand.where()[:2] == ("home", 1)


def test_a_cover_is_shown_as_a_png_or_a_jpeg_and_any_other_is_the_drawn_place(hand):
    import look_shots
    from fake_home import cover
    hand.ws.pointer.visible = False
    speaker = hand.home.states["media_player.living_room"]["attributes"]

    def asked():
        return sum("media_player_proxy" in a[1] for a in hand.home.asked)

    def shown(picture):
        hand.home.picture, was = picture, asked()
        speaker["media_title"] = "Song %d" % was
        until = time.monotonic() + 20
        while asked() == was and time.monotonic() < until:
            hand.frames(1)
            time.sleep(0.005)
        for _ in range(60):
            hand.frames(1)
            time.sleep(0.005)
        hand.ws.mark_dirty()
        hand.frames(2)
        im = look_shots._image(hand.ws).convert("RGB")
        return [im.getpixel((x, hand.y(y))) for x, y in COVER]
    png, jpeg = shown(cover()), shown(cover("jpeg"))
    assert all(max(abs(a - b) for a, b in zip(p, q)) < 14 for p, q in zip(png[:2], jpeg[:2])), (png, jpeg)
    assert shown(cover("progressive")) == shown(b"no picture") != jpeg


def test_upright_every_divider_moves(tmp_path):
    """The upright page's two rows of keys, its seven parts and its two splits: the last split's
    dividers keep what a press took like the first's."""
    hand = Hand(tmp_path, size="800x1280")
    hand.tap(752, 50)
    hand.tap(300, 102)
    hand.frames(20)
    assert ui_draw.page_title("run") == "Arrange"

    def settle():
        for _ in range(12):
            hand.frames()
            time.sleep(0.03)
    hand.settle = settle

    def tree():
        return json.loads(hand.value("JSON.text(prefs.get('tree_up'))"))
    _drag(hand, 318, 1126, 380, 1126)               # between asking and Paint
    assert tree()[6][1][0] > 150
    _drag(hand, 400, 600, 400, 640)                 # and the rooms' upper edge
    assert tree()[6][1][0] > 150 and tree()[1][2] != 23


# -- left alone ---------------------------------------------------------------

def _left(hand, secs):
    """Nobody has touched the console for `secs`."""
    hand.lua("moybyte.idle = function() return %d end" % secs)


def _in_a_game(hand):
    home = hand.ws.run.player
    hand.ws.notices.open_beside(next(c for c in hand.ws.carts.all if c["title"] == "Star Catcher"))
    hand.drv.frame(1 / 30)
    assert hand.ws.cart["title"] == "Star Catcher"
    return home


def _exec(home, src):
    assert home.lua.exec(src, "ask") is None


def test_home_comes_back_over_a_game_which_waits(hand):
    hand.tap(*HOUSE)
    _left(hand, 599)
    home = _in_a_game(hand)
    game = hand.ws.run.player
    t = time.time()
    while time.time() - t < 6:
        hand.drv.frame(1 / 30)
        time.sleep(0.01)
    assert hand.ws.run.player is game, "not before its time"
    _exec(home, "moybyte.idle = function() return 600 end")
    _until(hand, lambda: hand.ws.run.player is home)
    assert game in [p.player for p in hand.ws.procs.list] and game.pace.paused
    hand.ws.notices._bring(game.pid)
    hand.drv.frame(1 / 30)
    assert hand.ws.run.player is game and game.cart_error is None


@pytest.mark.parametrize("phase", range(5))         # (Home asks whether to come back at every fifth beat)
@pytest.mark.parametrize("why, over", [("IDLE = nil", "IDLE = 180000"), ("s.timing = true", "s.timing = false")])
def test_home_stays_away_where_it_is_told_to_or_a_timer_runs(hand, why, over, phase):
    """On a clock the test moves: a beat is a second behind a game, a quarter of one in front."""
    home = hand.ws.run.player
    _exec(home, "NOW = time(); time = function() return NOW end; local s, c = home_now().shown, moybyte.clock; "
                "moybyte.clock = function(z) if TODO then TODO(s); TODO = nil end "    # a state is written in a handler
                "return z and c(z) or -900 end")                                       # (a timer's end is 0)

    def beats(n, ms):
        for _ in range(n):
            _exec(home, "NOW = NOW + %d" % ms)
            hand.drv.frame(1 / 30)
            hand.drv.frame(1 / 30)

    def told(what, ms):
        _exec(home, "TODO = function(s) %s end" % what)
        beats(1, ms)
        _exec(home, "assert(not TODO)")             # it is so before anything else is asked

    beats(1, 250)
    told(why, 250)
    beats(phase, 250)
    _left(hand, 900)
    _in_a_game(hand)
    game = hand.ws.run.player
    beats(12, 1000)
    assert hand.ws.run.player is game
    told(over, 1000)
    beats(5, 1000)
    assert hand.ws.run.player is home


def test_home_comes_back_over_paint_on_a_small_console(tmp_path):
    """Opened from Home, Paint leaves it waiting as a game does, also once Paint is left."""
    import try_moyhome
    from runtime import host_app
    a = Hand.__new__(Hand)
    a.ws, a.home = try_moyhome.console("320x240", font_scale=1, save_dir=str(tmp_path))
    a.drv, ws = host_app.ConsoleDriver(no_unlock_banner(a.ws)), a.ws
    try:
        for leave in (False, True):
            a.frames(20)
            home = ws.run.player
            a.lua('open_app("artwork")')
            a.frames(10)
            assert ws.wm.top_kind() == "artwork"
            if leave:
                ws.spine.exit()
                a.frames(5)
                assert ws.home.shown()
            _exec(home, "moybyte.idle = function() return 601 end")
            _until(a, lambda: ws.run.player is home and ws.wm.top_is("desktop"))
            _exec(home, "moybyte.idle = function() return 0 end")
    finally:
        a.home.close()


def test_house_on_a_small_console_has_a_finger_s_room_for_all_of_it(tmp_path):
    """What Home has no room for there stands under House's lists, as rows, and a room's light has a
    row of its own height."""
    import try_moyhome
    from runtime import host_app
    a = Hand.__new__(Hand)
    a.ws, a.home = try_moyhome.console("320x240", font_scale=1, save_dir=str(tmp_path), guards=False)
    a.drv, ws = host_app.ConsoleDriver(no_unlock_banner(a.ws)), a.ws
    try:
        a.frames(60)
        a.tap(230, 19)
        a.frames(20)
        assert _title() == "House"
        a.tap(60, -32)
        a.frames(20)
        assert _title() == "Bedroom", "under what plays, which keeps its place"
        a.ws.run.player.face.back()
        a.frames(20)
        assert _title() == "House"
        for _ in range(24):
            for y in range(225, 165, -10):
                (a.drv.touch if y == 225 else a.drv.touch_drag)(30, y)
                a.frames()
            a.drv.touch_up()
            a.frames(4)
        a.tap(160, -53)
        a.frames(10)
        assert ws.wm.top_kind() == "artwork"
    finally:
        ws.spine.exit()
        a.home.close()


def test_home_comes_back_over_paint_whose_window_stays(tmp_path):
    """On a panel's desk Paint has a window of its own, and Home is not told that it is under it."""
    import try_moyhome
    from runtime import host_app
    a = Hand.__new__(Hand)
    a.ws, a.home = try_moyhome.console("800x1280", font_scale=1, save_dir=str(tmp_path), desk=True)
    a.drv, ws = host_app.ConsoleDriver(no_unlock_banner(a.ws)), a.ws
    try:
        a.frames(20)
        ws.spine.open_app(ws.app("artwork"), None)
        a.frames(10)
        assert ws.wm.input_holder() == "artwork"
        _left(a, 601)
        _until(a, lambda: ws.wm.input_holder() == "desktop")
        assert "artwork" in ws.wm.windows
    finally:
        ws.spine.exit()
        a.home.close()


@pytest.mark.parametrize("frames", [1, 10])         # the shortest touch there is, and a finger's tap
@pytest.mark.parametrize("at", [PAINT, (640, 4)])   # on a key of the place under it, and at the glass's edge
def test_the_first_touch_on_the_night_clock_only_wakes(either, at, frames):
    hand = either
    hand.tap(*GEAR)
    hand.tap(*NIGHT)
    assert hand.where()[1] == 1
    for _ in range(25):                         # the finger that opened it is up
        hand.frames()
        time.sleep(0.03)
    on = {k: v["state"] for k, v in hand.home.states.items()}
    hand.drv.touch(at[0], hand.y(at[1]))
    for _ in range(frames):
        hand.frames()
        time.sleep(0.01)
    hand.drv.touch_up()
    _until(hand, lambda: hand.where()[1] == 0)
    hand.frames(20)
    assert hand.where()[:2] == ("home", 0) and hand.ws.cart["title"] == "Moy Home"
    assert on == {k: v["state"] for k, v in hand.home.states.items()}


def test_what_another_version_kept_never_stops_home(hand):
    """Rows of a kind this one knows nothing of, or broken: the page shows the rest."""
    from runtime import app_perms
    ws = hand.ws
    rows = ws.app_prefs.rows(app_perms.app_id(ws.cart))
    ws.spine.exit_to_caller()
    hand.frames(4)
    rows.set("things", rows.get("things") + [
        {"id": "vacuum.robot", "name": "Robot", "kind": "dust"}, {"id": "nothing", "name": "x", "kind": "temp"},
        {"kind": "lamp"}, {"id": "conversation.other", "name": "Other", "kind": "talker"}])
    ws.home.launch_named("Moy Home")
    _until(hand, lambda: hand.value("home_now and home_now().shown.link") == "ok")
    hand.frames(40)


def _things(a):
    from runtime import app_perms
    return a.ws.app_prefs.rows(app_perms.app_id(a.ws.cart))


def _rooms_now(a):
    return json.loads(a.lua("local t = {}; for i, r in ipairs(home_now().rooms) do t[i] = r.name end; "
                            "__R = JSON.text(t)", "__R"))


def _home_ok(a):
    _until(a, lambda: a.value("home_now().shown.link") == "ok")


def test_a_home_with_nothing_new_says_nothing(hand):
    _home_ok(hand)
    n = len([1 for x in hand.home.asked if x[1] == "/api/states"])
    hand.tap(*GEAR)
    _until(hand, lambda: len([1 for x in hand.home.asked if x[1] == "/api/states"]) > n)
    hand.frames(40)
    assert hand.value("home_now().shown.news") == ""
    hand.tap(*SETUP)
    assert _title() == "Moy Home"


def test_what_came_into_the_home_is_offered_and_moves_nothing(hand):
    """A sensor, a lamp and a weather whose ids sort before the old ones, and a group, which isn't offered."""
    _home_ok(hand)
    house, was, sky = hand.home, _rooms_now(hand), hand.value("home_now().sky")
    kept = ["col", [2, 1], "temps", "clock"]
    _things(hand).set("tree_side", kept)
    del house.areas["light.hall_light"]         # (the setup this one starts from kept no rooms)
    house._sensor("aaa_temperature", "Attic temperature", "temperature", 17.0, "\u00b0C")
    house._lamp("aaa_lamp", "Cellar lamp")
    house._lamp("aaa_group", "Every lamp", entity_id=["light.aaa_lamp"])
    house.put("weather.aaa", "sunny", temperature=9.0, temperature_unit="\u00b0C", friendly_name="Another")
    house.put("lock.aaa", "locked", friendly_name="Back door")
    hand.tap(*GEAR)
    _until(hand, lambda: hand.value("home_now().shown.news") == "4 new things")
    assert _rooms_now(hand) == was and "aaa" not in str(_things(hand).get("things")), \
        "nothing shows before it is chosen"
    hand.tap(*SETUP)
    _until(hand, lambda: _title() == "Your home")
    rows = json.loads(hand.lua("local t, m = {}, home_now().shown.found; for i = 1, m:count() do "
                               "local r = m:at(i); t[i] = { r.name, r.what } end; __R = JSON.text(t)", "__R"))
    assert sorted(rows[:4]) == [["Another", "New: Weather"], ["Attic temperature", "New: Temperature"],
                                ["Back door", "New: Lock"], ["Cellar lamp", "New: Light, Cellar"]]
    assert not [r for r in rows[4:] if r[1].startswith("New: ")]
    _make_home(hand)
    _home_ok(hand)
    assert _rooms_now(hand) == was + ["Attic", "Cellar"]
    assert hand.value("home_now().sky") == sky, "the weather that was chosen stays"
    assert [t["off"] for t in _things(hand).get("things") if t["id"] == "lock.aaa"] == [True], "nobody picked the lock"
    assert _things(hand).get("tree_side") == kept
    hand.tap(*GEAR)
    hand.frames(60)
    assert hand.value("home_now().shown.news") == ""


def _held(a, x0, x1):
    """The glass with a finger held half way, slowly gone from x0 to x1."""
    for i in range(13):
        (a.drv.touch_drag if i else a.drv.touch)(x0 + (x1 - x0) * i // 12, 300)
        a.frames(2)
    for _ in range(20):
        a.drv.touch_drag(x1, 300)
        a.frames()
    return bytes(a.drv.rgb888()), a.ws.run.player.face.pan[1]


def _same(a, held, off, page):
    """How much of the part of `page` that a held drag showed is as it stands itself."""
    x, y, w, h = a.ws.wm.page_rect()
    wide = a.ws.sys_canvas.w
    n = same = 0
    for yy in range(y, y + h, 3):
        for k in range(0, abs(off), 3):
            at = x + w - off + k if off > 0 else x + k
            i, j = 3 * (yy * wide + at), 3 * (yy * wide + (x + k if off > 0 else x + w + off + k))
            n += 1
            same += held[i:i + 3] == page[j:j + 3]
    return same / n


def test_the_place_beside_is_under_a_slow_finger_the_first_time_too(tmp_path):
    """On a console that slides pages (the 10.1" Guition), upright."""
    import try_moyhome
    from runtime import host_app
    a = Hand.__new__(Hand)
    a.ws, a.home = try_moyhome.console("800x1280", font_scale=1, save_dir=str(tmp_path), desk=True)
    a.drv = host_app.ConsoleDriver(no_unlock_banner(a.ws))
    try:
        a.ws.glass_canvas.PAGE_SLIDE = True
        a.frames(60)
        assert a.ws.wm.full_key()
        for _ in range(30):                     # its page is built for the glass
            a.frames()
            time.sleep(0.01)
        _until(a, lambda: len(a.ws.screens.slide.kept) == 3)        # each place's picture, none of them seen but one
        for x0, x1, place in ((700, 100, "house"), (100, 700, "home"), (100, 700, "apps"), (700, 100, "home")):
            held, off = _held(a, x0, x1)
            assert abs(off) > 400, "the page goes along"
            a.drv.touch_up()
            a.frames(60)
            assert a.where()[0] == place
            assert _same(a, held, off, bytes(a.drv.rgb888())) > 0.97, place
    finally:
        a.ws.spine.exit()
        a.home.close()


def _console(tmp_path, size, desk):
    import try_moyhome
    from runtime import host_app
    a = Hand.__new__(Hand)
    a.ws, a.home = try_moyhome.console(size, font_scale=1, save_dir=str(tmp_path), desk=desk)
    a.drv = host_app.ConsoleDriver(no_unlock_banner(a.ws))
    a.frames(60)
    if desk:
        assert a.ws.wm.full_key()
        a.frames(30)
    return a


ROOM = "(function() local _, _, w, h = content_rect() return w .. 'x' .. h end)()"


@pytest.mark.parametrize("size,desk", [("800x1280", True), ("1280x800", True), ("480x320", False), ("320x240", False)])
def test_home_is_whole_again_after_each_app_opened_over_it(tmp_path, size, desk):
    """Its room is the glass's again, not the one the app that closed had: in a small one Home keeps
    the clock alone (guition_p4, 2026-12-30). A theme that changes meanwhile, too."""
    a = _console(tmp_path, size, desk)
    ws = a.ws
    try:
        pid, room, stops = ws.run.player.pid, a.value(ROOM), None
        for k in range(6):
            a.lua('open_app("moybyte.calc.moy")')
            a.frames(4 + k)
            assert ws.cart["title"] == "Calc"
            if k % 3 == 1:
                ws.look.set_theme(("window", "moy")[k // 3], persist=False, variant="dark")
                a.frames(3)
            if desk:
                ws.wm.strip_run(ws.wm.windows["desktop"], "close", True)
            else:
                ws.spine.exit_to_caller()
            _until(a, lambda: ws.cart["title"] == "Moy Home" and ws.wm.top_is("desktop"))
            a.frames(12)
            assert ws.run.player.pid == pid and a.value(ROOM) == room, k
            glass = bytes(a.drv.rgb888())
            under = glass[len(glass) * 2 // 5:]
            seen = len({under[i:i + 3] for i in range(0, len(under) - 3, 3 * 97)})
            stops = stops or seen
            assert seen > stops // 2, (k, seen, stops)
    finally:
        a.home.close()
        ws.spine.exit()


@pytest.mark.parametrize("size,desk", [("800x1280", True), ("480x320", False)])
def test_home_is_whole_after_an_app_behind_it_is_closed(tmp_path, size, desk):
    """Smoke brings Home over Calc, and Calc is ended in the task manager."""
    a = _console(tmp_path, size, desk)
    ws = a.ws
    try:
        home, room = ws.run.player, a.value(ROOM)
        a.lua('open_app("moybyte.calc.moy")')
        a.frames(6)
        assert ws.run.player is not home
        ws.procs.switch(next(p for p in ws.procs.list if p.player is home))
        a.frames(6)
        assert ws.run.player is home and ws.procs.list
        ws.procs.close(ws.procs.list[0])
        assert a.value(ROOM) == room
        a.frames(20)
        assert a.value(ROOM) == room
    finally:
        a.home.close()
        ws.spine.exit()
