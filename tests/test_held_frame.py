"""THE HOLD (native/moy_kernel/moy_screen_slot.h; the OS row
moy_present_hold): a game that draws in more than one picture says that the
one it presented stays as it is until its next present returns, and a console
with the lever shows it from the game's memory, uncopied. What each check
watches for:

  * the slot: a held frame's program goes on at once, the frame read where it
    lies; the board's reading is waited out before a present that follows it
    answers with a frame that is not held, before the lend's end copies the
    frame in, and before the slot closes; a console with no lever is as before;
  * the Player's front over tests/fixtures/elf/elf_held.moy: every picture is
    shown from the game's own, none copied; Super, a notice over it, a frame
    that is not held, the game's quit and its crash each end the board's
    reading first, and the picture the console keeps is a copy.

moy_fold.c's half, the bands and the bounded wait, is the flush harness's
(tests/test_flush_fold.py)."""

import ctypes
import os
import threading

import pytest

from runtime import moy_evq
from test_compiled_cart import ROOT, _opt, _ws
from ws_helpers import open_cart, quiesce

mp = pytest.importorskip("runtime.moy_play")
face_ctypes = pytest.importorskip("runtime.face_ctypes")

W, H = 320, 240
PID = 7351
HELD = os.path.join(ROOT, "tests", "fixtures", "elf", "elf_held.moy")
_DONE = ctypes.CFUNCTYPE(None, ctypes.c_void_p)
_U, _I, _P = ctypes.c_uint32, ctypes.c_int, ctypes.c_void_p
_SIGS = (
    ("moy_screen_slot_open", [_U, _I, _I, _I], _I),
    ("moy_screen_slot_close", [_U], None),
    ("moy_screen_slot_present", [_U, _P, ctypes.c_size_t], _I),
    ("moy_screen_slot_lend", [_U, _I], None),
    ("moy_screen_slot_shown", [_U, _P], None),
    ("moy_screen_slot_let_go", [_U], None),
    ("moy_screen_slot_hold", [_U, _I], _I),
    ("moy_screen_slot_held", [_U], ctypes.c_bool),
    ("moy_screen_slot_reads", [_U, _DONE, _P], None),
)


class _Slot:
    """A 4x2 slot in front of a console with the lever, its reading's ends
    counted in `done`, each with the program's pixels as they were then."""

    def __init__(self, lib, lever=True):
        self.lib, self.done, self.px = lib, [], None
        self.cb = _DONE(lambda ctx: self.done.append(bytes(self.px))) if lever else _DONE()
        assert lib.moy_screen_slot_open(PID, 4, 2, 1) == 0
        lib.moy_screen_slot_reads(PID, self.cb, None)
        lib.moy_screen_slot_lend(PID, 1)

    def present(self, buf):
        rc = []
        t = threading.Thread(target=lambda: rc.append(
            self.lib.moy_screen_slot_present(PID, buf, 8)))
        t.start()
        return t, rc

    def show(self, buf):
        """The program presents `buf`, held, and the console shows it from there."""
        t, rc = self.present(buf)
        assert moy_evq.screen_frame(PID, 0, 0, 0, 2000) & 2
        assert self.lib.moy_screen_slot_held(PID)
        self.px = buf
        self.lib.moy_screen_slot_shown(PID, buf)
        t.join(5)
        assert rc == [0], "the show did not let the program go"


@pytest.fixture
def slot():
    try:
        lib = face_ctypes.lib(_SIGS)
    except ImportError as exc:
        pytest.skip(str(exc))
    made = []

    def make(**kw):
        made.append(_Slot(lib, **kw))
        return made[-1]
    yield make
    lib.moy_screen_slot_close(PID)


def _pic(v):
    return ctypes.create_string_buffer(bytes([v]) * 8, 8)


def _pixels():
    return bytes(moy_evq.screen_pixels(PID))


def test_a_held_frame_is_read_where_it_lies_and_its_program_goes_on(slot):
    s = slot()
    assert s.lib.moy_screen_slot_hold(PID, 1) == 0
    a, b = _pic(1), _pic(2)
    s.show(a)
    a[0] = b"\x63"
    assert _pixels()[0] == 0x63, "a copy was made of it"
    a[0] = b"\x01"
    s.show(b)
    assert _pixels() == bytes([2]) * 8
    assert s.done == [], "a held show after a held one is the board's own to wait for"


def test_the_reading_ends_before_a_frame_that_is_not_held_lets_go(slot):
    s = slot()
    s.lib.moy_screen_slot_hold(PID, 1)
    a, b = _pic(1), _pic(2)
    s.show(a)
    s.lib.moy_screen_slot_hold(PID, 0)
    t, rc = s.present(b)
    try:
        assert moy_evq.screen_frame(PID, 0, 0, 0, 2000) & 2
        assert not s.lib.moy_screen_slot_held(PID)
        assert s.done == [] and t.is_alive()
        s.lib.moy_screen_slot_shown(PID, _pic(2))
    finally:
        t.join(5)
    assert rc == [0] and s.done == [bytes([1]) * 8]
    s.lib.moy_screen_slot_lend(PID, 0)
    assert len(s.done) == 1, "the reading ended twice"


def test_the_reading_ends_before_a_frame_let_go_with_nothing_kept(slot):
    s = slot()
    s.lib.moy_screen_slot_hold(PID, 1)
    s.show(_pic(1))
    t, rc = s.present(_pic(2))
    try:
        assert moy_evq.screen_frame(PID, 0, 0, 0, 2000) & 2
        assert s.done == [] and t.is_alive()
        s.lib.moy_screen_slot_let_go(PID)
    finally:
        t.join(5)
    assert rc == [0] and s.done == [bytes([1]) * 8]


def test_the_lends_end_waits_and_copies_it_in(slot):
    s = slot()
    s.lib.moy_screen_slot_hold(PID, 1)
    a = _pic(5)
    s.show(a)
    s.lib.moy_screen_slot_lend(PID, 0)
    assert s.done == [bytes([5]) * 8]
    a[0] = b"\x00"
    assert _pixels() == bytes([5]) * 8, "the console kept no copy"


def test_the_slots_close_waits_first(slot):
    s = slot()
    s.lib.moy_screen_slot_hold(PID, 1)
    s.show(_pic(6))
    s.lib.moy_screen_slot_close(PID)
    assert s.done == [bytes([6]) * 8]
    assert s.lib.moy_screen_slot_hold(PID, 1) < 0


def test_a_console_without_the_lever_takes_it_as_any_other(slot):
    s = slot(lever=False)
    s.lib.moy_screen_slot_hold(PID, 1)
    t, rc = s.present(_pic(7))
    try:
        assert moy_evq.screen_frame(PID, 0, 0, 0, 2000) & 2
        assert not s.lib.moy_screen_slot_held(PID)
        t.join(0.05)
        assert t.is_alive()
        s.lib.moy_screen_slot_shown(PID, None)
    finally:
        t.join(5)
    assert rc == [0] and _pixels() == bytes([7]) * 8


# -- the Player's front --------------------------------------------------------------

class _Front:
    def __init__(self, tmp_path):
        from runtime.moy_input import InputTable
        self.ws = _ws(tmp_path, src=HELD, folder="elf_held.moy")
        _opt(self.ws, "elf.held", "Held Frame")
        mp.chrome_notice("", "", "check", 0)
        mp.chrome_toast_arm("", "", "", False, 0)
        mp.chrome_note("", "", "", 0)
        self.buf = (ctypes.c_uint16 * (W * H))()
        self.presents, self.frames, self.held = [], [], []
        self.ws.front_bind = lambda: mp.front_ops(self.buf, W, H, self.presents, self.frames,
                                                  held=self.held)
        self.ws.input = InputTable()
        quiesce(self.ws)
        open_cart(self.ws, "Held Frame")
        p = self.ws.run.player
        assert p.cart_error is None, p.cart_error
        assert type(p.lua).__name__ == "ElfGame" and p.front is True
        self.now = mp.kernel_ms()
        self.step(until=lambda: len(self.shows()) >= 5)

    def shows(self):
        return [h for h in self.held if h is not None]

    def step(self, press=None, until=None, most=60):
        """Front frames, `press` held down, until `until()` or the front gives
        the frame back; the last one's answer."""
        inp = mp._BOUND[0]
        src = inp.source("kbd")
        if press is not None:
            src.set_button(press, True)
        rc = None
        for _ in range(most):
            inp.begin_frame()
            self.now += 33
            rc = mp.front_frame(self.now, 33333)
            if rc < 0 or (until is not None and until()):
                break
        if press is not None:
            src.set_button(press, False)
        return rc

    def one_colour(self):
        """The canvas's one colour, or None where it has more than one."""
        got = set(self.buf)
        return got.pop() if len(got) == 1 else None


@pytest.fixture
def front(tmp_path):
    try:
        mp._play()
    except RuntimeError as exc:
        pytest.skip(str(exc))
    f = _Front(tmp_path)
    yield f
    if mp.front_live():
        mp.front_end(mp.END_MENU)
    mp.front_ops(None, 0, 0)
    f.ws.spine.exit()


def test_every_picture_is_shown_from_the_games_own(front):
    assert len({at for at, _ in front.shows()}) == 3, "not the game's three pictures"
    assert all(pal for _, pal in front.shows())
    assert None not in front.held and not [f for f in front.frames if f is not None]
    assert front.one_colour() == 0, "a picture was written into the canvas"


def test_super_gives_back_a_copy_with_the_reading_done(front):
    assert front.step("start") == -1 and not mp.front_live()
    assert front.held[-1] is None and front.held.count(None) == 1
    assert front.one_colour(), "the canvas lacks the picture shown"
    # the pictures under the menu are the slot's: the game's next ones are copied
    n = len(front.held)
    front.ws.frame(1 / 30)
    assert len(front.held) == n


def test_a_notice_over_it_is_drawn_over_a_copy(front):
    from runtime.notifications import NOTES
    n = len(front.held)
    mp.chrome_notice("Saved", "", "check", front.now - mp.kernel_ms() + 400)
    try:
        front.step(until=lambda: None in front.held[n:])
        assert None in front.held[n:] and True in front.presents
        assert front.one_colour() is None, "no notice on it"
        k = len(front.held)
        front.step(until=lambda: len(front.held) > k + 2, most=90)
        assert len(front.held) > k + 2 and front.held[-1] is not None, "held frames did not go on"
    finally:
        mp.chrome_notice("", "", "check", 0)
        NOTES.reset()


def test_a_frame_that_is_not_held_ends_the_reading(front):
    front.step("right", until=lambda: None in front.held)
    n = len(front.held)
    assert front.held[-1] is None
    front.step("right", most=4)
    assert len(front.held) == n, "a frame its game may draw over was shown from its memory"


@pytest.mark.parametrize("button,said", [("b", None), ("a", "SIGSEGV")])
def test_the_games_end_waits_for_the_reading(front, button, said):
    """Its quit, and its crash: the console ends the process, whose memory goes
    with it, only once the board has read the picture."""
    from runtime import elf_binding
    p = front.ws.run.player
    pid = p.lua.pid
    assert front.step(button) == -1
    assert front.held[-1] is None and front.held.count(None) == 1
    for _ in range(3):
        front.ws.frame(1 / 30)
    assert elf_binding.info(pid) is None
    assert (said in p.cart_error) if said else p.cart_error is None
    assert front.held.count(None) == 1


def test_only_a_game_that_holds_needs_a_console_with_the_row(tmp_path):
    """The SDK's runtime names the row for a module that calls
    moy_cart_blit_hold alone: a console without it refuses a module that does."""
    from sdk.moybyte_sdk import cli, os_table
    from tools import elf_cart
    chips = [c for c in ("esp32s3", "esp32p4") if elf_cart.available(c)]
    if not chips:
        pytest.skip("no ESP toolchain under ~/.espressif")
    row, = [o for o, (name, _p) in os_table.ELF.items() if name == "moy_present_hold"]
    for name, needs in (("elf_held", True), ("elf_frame_edge", False)):
        src = os.path.join(ROOT, "tests", "fixtures", "elf", name + ".moy")
        out = tmp_path / name
        elf_cart.build(src, str(out), chips, signed=False)
        for chip in chips:
            module = (out / ("main.%s.elf" % chip)).read_bytes()
            assert (row in cli.elf_rows(module)) == needs, (name, chip)
