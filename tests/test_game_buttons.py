"""A game's thirteen buttons (SPEC.md 7.3) from every input there is -- a
keyboard, a pad, the touch pad -- in both starts a game has: beside the console
(runtime/shell/console_input.py, Player.follow_buttons) and in one of its own,
with no console (native/moy_kernel/moy_game_in.c). One table for all of them, so
no button goes missing in one place unseen; then what the console's key and the
touch pad's pause do in a start of its own."""
import ctypes
import re

import pytest

import test_gamepad_input as pads
import test_touch_pad as tpt
from ws_helpers import hold_ticks
from runtime import moy_input as mi
from runtime import moy_play
from runtime import touch_pad as T
from runtime import ui_draw
from runtime.cart_api import CART_BUTTONS

_keys_after = tpt._keys_after
ROOT = tpt.ROOT
SIX = CART_BUTTONS[7:]
ALL = sum(1 << i for i in range(7, 13))         # "buttons": x y l r select start
START, RUN = 1 << 12, 1 << 6
W, H = 1024, 600

# What presses each button: a key's HID usage, a pad's button (or the hat's place),
# the touch pad's control. None: that input has none (`run` is the keys' Enter).
KEY = {"left": 0x50, "right": 0x4F, "up": 0x52, "down": 0x51, "a": 0x1D, "b": 0x1B, "run": 0x28,
       "x": 0x06, "y": 0x19, "l": 0x14, "r": 0x08, "select": 0x2B, "start": 0x28}
PAD = {"left": (0, 7), "right": (0, 3), "up": (0, 1), "down": (0, 5), "a": (1 << 0, 0),
       "b": (1 << 1, 0), "run": None, "x": (1 << 3, 0), "y": (1 << 4, 0), "l": (1 << 6, 0),
       "r": (1 << 7, 0), "select": (1 << 10, 0), "start": (1 << 11, 0)}
SOURCES = ("keyboard", "pad", "touch")
ENTER, ESC, SUPER = 0x28, 0x29, "super"

GAME = """
held = []
def _update(dt=None):
    held[:] = [b for b in %r if btn(b)]
def _draw():
    cls(1)
""" % (CART_BUTTONS,)


class In(ctypes.Structure):
    _fields_ = [("buttons", ctypes.c_int32), ("select", ctypes.c_bool), ("armed", ctypes.c_bool),
                ("since", ctypes.c_uint32), ("owed", ctypes.c_uint32), ("held", ctypes.c_uint32),
                ("pressed", ctypes.c_uint32), ("keys", ctypes.c_uint32), ("pause", ctypes.c_bool)]


class Glass(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int) for n in "xywh"] + [("pad", ctypes.c_bool)]


def _names(bits):
    return {b for i, b in enumerate(CART_BUTTONS) if bits >> i & 1}


class Start:
    """A start's inputs: a BLE keyboard and a pad linked, their reports what
    the radio delivers, and a finger on the glass."""

    def __init__(self, table, tp):
        self.t, self.tp = table, tp
        self.hid = m = mi.HidMachine(table, pads.FakeStack(),
                                     paired=((pads.KEYS, "Keys"), (pads.ADDR, "Pad")), links=4)
        m.started(True)
        pads._mapped(m, 4, pads.KEYS)
        m.read_done(4, 3, pads.KEYBOARD_MAP)
        m.read_done(4, 7, b"\x00\x01")
        pads._pad_up(m, 5, pads.ADDR)
        assert m.pads() == 1

    def keys(self, *usages):
        mods = 8 if SUPER in usages else 0
        u = [k for k in usages if k != SUPER]
        self.hid.notify(4, 5, bytes([mods, 0] + u + [0] * (6 - len(u))))

    def pad(self, *names):
        b = hat = 0
        for n in names:
            b |= PAD[n][0]
            hat |= PAD[n][1]
        self.hid.notify(5, 5, pads.xbox(buttons=b, hat=hat)[1:])

    def place(self, name):
        """Where a finger presses `name` on the touch pad."""
        tp = self.tp
        way = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}.get(name)
        if way:
            return tp.cx + way[0] * tp.ring, tp.cy + way[1] * tp.ring
        return tpt._centre({"a": tp.a, "b": tp.b, "pause": tp.pause}.get(name)
                           or tpt._pills(tp)[name])

    def press(self, source, name):
        """`name` held on `source`; False where it has no such button."""
        if source == "keyboard":
            self.keys(KEY[name])
        elif name == "run":
            return False
        elif source == "pad":
            self.pad(name)
        else:
            if name in CART_BUTTONS[:4]:
                self.finger(self.tp.cx, self.tp.cy)
            self.finger(*self.place(name))
        return True

    def let_go(self):
        self.keys()
        self.pad()
        self.lift()


class Own(Start):
    """A game's start with no console: its frames as moy_game_boot.c takes them."""

    def __init__(self, tp, table=None, buttons=ALL):
        super().__init__(table or mi.InputTable(), tp)
        self.buttons = buttons
        self.lib = mi._lib()
        self.lib.moy_game_in_up.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int32,
                                            ctypes.c_bool]
        self.lib.moy_game_in_frame.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
                                               ctypes.c_void_p]
        self.lib.moy_game_in_taken.argtypes = [ctypes.c_void_p]
        self.touch = self.t.source("touch")
        self.now = 1000
        self.down = None
        self.edge = False
        self.s = In()
        self.glass = Glass(*tpt._game_rect(tp.ws), True)
        self.lib.moy_game_in_up(ctypes.byref(self.s), self.t._t, buttons, True)

    def finger(self, x, y):
        self.edge = self.down is None
        self.down = (x, y)
        self.frame(1)

    def lift(self):
        self.down = None

    def frame(self, n=1, taken=True, card=False):
        """`n` frames 17 ms apart: whether one paused."""
        paused = False
        for _ in range(n):
            self.now += 17
            self.hid.frame()
            x, y = self.down or (0, 0)
            self.touch.point(x, y, self.down is not None, edge=self.edge)
            self.edge = False
            self.t.begin_frame(self.now)
            self.lib.moy_game_in_frame(ctypes.byref(self.s), self.t._t, self.now,
                                       None if card else ctypes.byref(self.glass))
            paused |= self.s.pause
            self.held, self.pressed = self.s.held, self.s.pressed
            if taken:
                self.lib.moy_game_in_taken(ctypes.byref(self.s))
        return paused

    def reads(self):
        self.frame(2)
        return _names(self.held)


class Beside(Start):
    """A game beside the console."""

    def __init__(self, ws, drv):
        super().__init__(ws.input, ws.tpad)
        self.ws, self.drv = ws, drv
        ws.input_joined("blepad", "pad")
        self.frame()

    def finger(self, x, y):
        if not self.tp.shows():         # a key put it away: a touch brings it back
            self.drv.touch(1, 1)
            self.frame()
            self.lift()
            self.frame()
            assert self.tp.shows()
        self.drv.touch(x, y)
        self.frame()

    def lift(self):
        self.drv.touch_up()

    def frame(self):
        self.hid.frame()
        tpt._frames(self.ws, self.drv, 1)

    def reads(self):
        """What the game's btn() holds, and the kernel's masks for a compiled
        one: the same."""
        for _ in range(3):
            self.frame()
        assert not self.ws.pause.open
        got = set(self.ws.run.player.ns["held"])
        assert _names(moy_play.cart_mask(self.t._masks(None)[0], ALL)) == got
        return got


def _console(tmp_path, monkeypatch):
    monkeypatch.setattr(tpt, "OTHERS", GAME)
    return tpt._listing(tmp_path, SIX, (W, H), 7.0)


@pytest.fixture
def own(tmp_path, monkeypatch):
    """A start of its own, its touch pad the block the console packed for it."""
    from moy_input_face import _f, _lib, tpad_geo, tpad_hand
    ws, _drv = _console(tmp_path, monkeypatch)
    tp = ws.tpad
    monkeypatch.setattr(tpt, "OTHERS", GAME)
    from wm_paint import bezel
    block, _top = tp.packed(bezel(ws), *tpt._game_rect(ws))
    tpt._frames(ws, _drv, 4)
    side = tp.pause[2]
    whole = block[:len(block) - 2 * side * side]
    assert _lib().moy_tpad_load(_f.wbuf(bytearray(whole)), len(whole), W, H) == 0

    def start(**kw):
        assert tpad_hand(1, bytearray(4 * mi.TPAD_KEPT)) == 1
        return Own(tp, **kw)
    yield start
    tpad_hand(0, bytearray(4 * mi.TPAD_KEPT))
    tpad_geo(bytearray(2 * mi.TPAD_GEO))
    moy_play.cart_start(-1)


def _all(start):
    """Every button from every source, one at a time: (source, button) -> what
    the game read, where that is not the button alone."""
    wrong = {}
    for source in SOURCES:
        for name in CART_BUTTONS:
            if not start.press(source, name):
                continue
            got = start.reads()
            # Enter is both the keys' `run` and their Start
            want = {"run", "start"} if KEY[name] == ENTER and source == "keyboard" else {name}
            if got != want:
                wrong[source, name] = got
            start.let_go()
            got = start.reads()
            if got:
                wrong[source, name, "let go"] = got
    return wrong


def test_every_button_reaches_a_game_beside_the_console(tmp_path, monkeypatch):
    ws, drv = _console(tmp_path, monkeypatch)
    assert _all(Beside(ws, drv)) == {}


def test_every_button_reaches_a_game_in_a_start_of_its_own(own):
    assert _all(own()) == {}


def test_a_compiled_carts_names_are_those_numbers():
    """What a module asks btn() for (sdk/include/moy_cart.h) is the button's
    place in the mask."""
    with open(ROOT + "/sdk/include/moy_cart.h") as f:
        names = re.search(r"enum \{ (MOY_LEFT,[^}]*) \}", f.read()).group(1)
    assert tuple(n.strip()[4:].lower() for n in names.split(",")) == CART_BUTTONS


# -- beside the console, while the kernel's front plays (native/moy_play/moy_play.c) --------
#
# The front draws a full-screen game with no console frame between: what is the
# console's it has to give back.

class Front(Start):
    """A Lua game that lists l, r, select and start, in the kernel's front on a
    console played by touch, with a keyboard and a pad linked."""

    def __init__(self, tmp_path, used=True, desk=False):
        self.ws, self.inp, _gc, _buf, self.mp = tpt._shoulders(tmp_path, "native", desk=desk)
        assert self.ws.windowed_chrome is desk
        super().__init__(self.inp, self.ws.tpad)
        self.loop = tpt._Loop(self.ws, self.inp, self.mp)
        self.ws.input_joined("blepad", "pad")
        glass = self.inp.source("touch")    # the finger that opened the game, told the console
        for down in (True, False) if used else ():
            glass.point(1, 1, down, edge=down)
            self.inp.begin_frame()
        assert self.inp.news() == ("touch" if used else None)
        self.frame(4)
        assert self.mp.front_live()

    def frame(self, n=1):
        for _ in range(n):
            self.hid.frame()
            self.loop.run(1)

    def tap(self, send, *what):
        """A key or a pad's buttons down for three frames, then up."""
        send(*what)
        self.frame(3)
        send()
        self.frame(4)


@pytest.fixture
def front(tmp_path):
    f = Front(tmp_path)
    yield f
    f.loop.done()


def test_in_the_front_a_game_opened_from_the_desk_pauses_by_esc_too(tmp_path):
    f = Front(tmp_path, desk=True)
    try:
        for up in (True, False, True):
            f.tap(f.keys, ESC)
            assert f.ws.pause.open is up
    finally:
        f.loop.done()


@pytest.mark.parametrize("desk", [False, True])
def test_in_the_front_a_text_game_reads_esc_and_pauses_by_it_held(tmp_path, monkeypatch, desk):
    f = Front(tmp_path, desk=desk)
    now = [5000]
    hold_ticks(monkeypatch, now)
    begin = f.inp.begin_frame

    def on_the_loops_clock():           # a held key repeats
        now[0] = f.loop.now
        begin(now[0])

    monkeypatch.setattr(f.inp, "begin_frame", on_the_loops_clock)
    try:
        f.ws.run.textmode = True            # the cart's textmode()
        f.ws.input_policy.sync()
        assert f.inp.text_mode and f.mp.front_live()
        f.tap(f.keys, ESC)
        f.frame(30)
        assert not f.ws.pause.open, "a tap is the game's"
        assert f.mp.front_live()
        f.keys(ESC)
        f.frame(30)
        f.keys()
        f.frame(3)
        assert f.ws.pause.open
    finally:
        f.loop.done()


@pytest.mark.parametrize("usage", [ESC, SUPER])
def test_in_the_front_esc_and_super_open_the_pause_card_and_close_it(front, usage):
    front.tap(front.keys, usage)
    assert front.ws.pause.open
    front.tap(front.keys, usage)
    assert not front.ws.pause.open


@pytest.mark.parametrize("first", ["select", "start"])
def test_in_the_front_a_pads_start_with_select_opens_the_pause_card(front, first):
    front.tap(front.pad, "a")           # the pad is the input in use, whose Start is the game's
    front.tap(front.pad, "start")
    assert not front.ws.pause.open
    front.pad(first)
    front.frame(2)
    front.tap(front.pad, "select", "start")
    assert front.ws.pause.open


def test_in_the_front_the_t_decks_mic_opens_the_pause_card(tmp_path):
    f = Front(tmp_path)
    try:
        f.ws.input_joined("kbd", "tdeck")
        kbd = f.inp.source("kbd")
        for held in (True, False):
            kbd.set_button("start", held)
            f.frame(3)
        assert f.ws.pause.open
    finally:
        f.loop.done()


@pytest.mark.parametrize("mods, usage", [(4, 0x05), (1, 0x04), (0, 0x44)])
def test_in_the_front_a_key_of_the_consoles_that_opens_nothing_gives_the_frame_back(front, mods,
                                                                                    usage):
    """Alt or Ctrl with a letter, and F11: the console's frames while it is down,
    and the front's again after."""
    front.tap(front.keys, KEY["a"])
    front.frame(6)
    before = front.loop.consoles
    assert front.mp.front_live()
    front.hid.notify(4, 5, bytes([mods, 0, usage, 0, 0, 0, 0, 0]))
    front.frame(3)
    assert front.loop.consoles > before
    front.keys()
    front.frame(6)
    assert front.mp.front_live() and not front.ws.pause.open


def test_in_the_front_the_first_input_used_since_the_boot_is_the_one_in_use(tmp_path):
    """A game the console opened by itself, and a key the first thing touched."""
    f = Front(tmp_path, used=False)
    try:
        assert ui_draw.input_kind() != "keys"
        f.tap(f.keys, KEY["a"])
        assert ui_draw.input_kind() == "keys"
        f.frame(6)
        assert f.mp.front_live()
    finally:
        f.loop.done()


@pytest.mark.parametrize("usage, ends", [(ESC, True), (SUPER, True), (ENTER, False), (0x44, False)])
def test_with_the_vm_stopped_esc_and_super_end_the_run_and_nothing_else_does(front, usage, ends):
    """A compiled game too big to play beside the console (an S3's,
    native/moy_play/moy_play_stop.c) ends where the front gives its frame back:
    not for F11, nor for the first key after a touch."""
    front.mp.set_down(front.ws.run.player._run_handle)
    for send in ((usage,), ()):
        front.keys(*send)
        for _ in range(3):
            front.hid.frame()
            front.inp.begin_frame()
            if front.mp.front_live():
                front.loop.now += 33
                front.mp.front_frame(front.loop.now, 33333)
    assert front.mp.front_live() is not ends


def test_in_the_front_start_follows_the_input_in_use(front):
    """Enter is the game's Start from the first key after a touch, and a pad's own
    from its first press; a second press of one input is the front's alone."""
    order = front.ws.run
    assert order.buttons[-1] == "start"
    front.keys(ENTER)
    front.frame(1)
    assert order.buttons[-1] == "run"
    assert "start" in _names(front.mp.cart_mask(front.t._masks(None)[0], ALL))
    front.keys()
    front.frame(6)
    before = front.loop.consoles
    assert front.mp.front_live()
    for _ in range(3):
        front.tap(front.keys, KEY["a"])
    assert front.loop.consoles == before, "no console frame for a key of the same input"
    front.tap(front.pad, "a")
    assert order.buttons[-1] == "start"


# -- the console's key and the touch pad in a start of its own ------------------------------

@pytest.mark.parametrize("source", ["pad", "touch"])
def test_a_tap_on_start_is_the_games_and_pauses_nothing(own, source):
    s = own()
    s.press(source, "start")
    assert not s.frame(8) and _names(s.held) == {"start"}
    s.let_go()
    assert not s.frame(4) and s.held == 0


@pytest.mark.parametrize("source", ["keyboard", "pad", "touch"])
def test_a_tap_between_two_of_the_games_frames_is_held_in_the_next(own, source):
    """A game takes a frame's buttons when it has done with the last: one that
    asks only what is held sees a tap that was over before."""
    s = own()
    s.press(source, "start")
    s.frame(1, taken=False)
    s.let_go()
    s.frame(4, taken=False)
    assert "start" in _names(s.held) and "start" in _names(s.pressed)
    s.frame(1)
    s.frame(1)
    assert s.held == s.pressed == 0


@pytest.mark.parametrize("source", ["pad", "touch"])
def test_start_held_alone_pauses_once_and_a_chord_with_it_does_not(own, source):
    s = own()
    s.press(source, "start")
    assert not s.frame(500 // 17 - 2)
    assert s.frame(6)
    assert not s.frame(60), "one hold is one pause"
    s.let_go()
    s.frame(4)
    s.press(source, "start")
    s.frame(3)
    s.keys(KEY["a"])                    # another button under it spends the hold
    assert not s.frame(60)


@pytest.mark.parametrize("first", ["select", "start"])
def test_start_with_select_pauses_either_first(own, first):
    s = own()
    s.pad(first)
    assert not s.frame(4)
    s.pad("select", "start")
    assert s.frame(2)


def test_start_with_select_pauses_on_the_pills(own):
    s = own()
    s.press("touch", "select")
    assert not s.frame(4)
    x, y = s.place("start")
    s.t.source("finger2").contacts([(x, y, mi.contact_id(), mi.C_EDGE)])
    assert s.frame(3)


def test_the_pads_pause_and_a_press_beside_the_game_pause(own):
    s = own()
    s.finger(*s.place("pause"))
    assert s.s.pause and s.held == 0
    s.lift()
    s.frame(3)
    x, y = s.place("start")
    g = s.glass
    s.finger(g.x + g.w // 2, g.y + g.h // 2)
    assert not s.s.pause, "the game's own picture"


@pytest.mark.parametrize("usage", [SUPER, ESC])
def test_on_the_keys_super_and_esc_pause_and_enter_is_start(own, usage):
    s = own()
    s.keys(ENTER)
    assert not s.frame(60) and _names(s.held) == {"run", "start"}
    s.keys()
    s.frame(2)
    s.keys(usage)
    paused = s.frame(2)
    s.keys()
    assert paused | s.frame(2)


@pytest.mark.parametrize("source", ["pad", "keyboard"])
def test_a_game_that_lists_no_start_never_reads_it_and_start_pauses(own, source):
    s = own(buttons=ALL & ~START)
    if source == "pad":
        s.pad("start")
    else:
        s.keys(SUPER)
        s.frame(1)
        s.keys()
    assert s.frame(1) and "start" not in _names(s.held)


def test_enter_is_run_alone_for_a_game_that_reads_run(own):
    s = own(buttons=ALL | RUN)
    s.keys(ENTER)
    s.frame(2)
    assert _names(s.held) == {"run"}
    s.keys()
    s.pad("start")
    s.frame(2)
    assert _names(s.held) == {"start"}


def test_a_press_on_the_card_is_none_of_the_games(own):
    s = own()
    s.pad("a")
    s.frame(1, card=True)
    assert s.s.keys == 1 << 4 and s.held == s.pressed == 0
    s.pad("start")
    assert s.frame(1, card=True), "the console's key on the card"
    s.pad()
    assert not s.frame(2, card=True)
    s.keys(ESC)
    assert s.frame(1, card=True), "Esc closes it, as beside the console"
    assert not s.frame(4), "held on, it pauses no second time"


def test_the_pressed_start_pill_is_drawn_lit(own):
    """moy_tpad_paint, as moy_game_view.c calls it for the next picture: the
    pill's lit face while a finger is on it, its dim one after."""
    s = own()
    lib = s.lib
    fb = (ctypes.c_uint16 * (W * H))()
    out = (ctypes.c_int16 * 12)()
    x, y, w, h = tpt._pills(s.tp)["start"]

    def pill():
        while lib.moy_tpad_paint(fb, W, H, 1, out) > 0:
            pass
        return [fb[j * W + i] for j in range(y, y + h) for i in range(x, x + w)]
    lib.moy_tpad_owe()
    dim = pill()
    s.press("touch", "start")
    lit = pill()
    assert lit != dim
    s.let_go()
    s.frame(1)
    assert pill() == dim
