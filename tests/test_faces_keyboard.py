"""The Faces Keyboard3 (native/moy_input/moy_face.c, moy_kb3.c) on the CoreS3:
its frames as the T-Deck's matrix, its driver over a fake of the face (its
firmware's Direct mode: a frame once per change, cleared by its read), and the
console with it: a T-Deck's keyboard with ALT for Mic, no on-screen keyboard.
"""

import os
import shutil
import subprocess
import sys
import types

import pytest

from runtime import moy_input as mi
from runtime import ui_draw
from ws_helpers import build_ws, hold_ticks

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT = os.path.join(ROOT, "native", "moy_input")

ROWS = (("p", "o", "i", "u", "y", "t", "r", "e", "w", "q"),
        ("del", "l", "k", "j", "h", "g", "f", "d", "s", "a"),
        ("space", "$", "m", "n", "b", "v", "c", "x", "z", "0"),
        ("aA", "ALT", "enter", "SYM", "FN"))


def frame(*down, was=()):
    """The frame of the keys `down`, the last one's `was`."""
    out = [10]
    for g, row in enumerate(ROWS):
        bits = sum(1 << b for b, k in enumerate(row) if k not in down)
        old = sum(1 << b for b, k in enumerate(row) if k not in was)
        out += [(0x80 if bits != old else 0) | g << 4 | bits >> 8, bits & 0xFF]
    return bytes(out + [-sum(out) & 0xFF])


class Face:
    """The Keyboard3 at 0x08: `keys` are down, `line` is its IRQ line low."""

    def __init__(self, model=2):
        self.model, self.mode, self.keys, self.sent, self.frame = model, 0, (), (), None
        self.t, self.gone, self.spoil, self.lose = 1000, False, False, False
        self.writes = []

    @property
    def line(self):
        if self.mode == 1 and self.keys != self.sent:
            self.frame, self.sent = frame(*self.keys, was=self.sent), self.keys
        return self.frame is not None

    def ms(self):
        return self.t

    def _here(self):
        if self.gone:
            raise OSError("no answer")

    def readfrom_mem(self, addr, reg, n, addrsize=8):
        self._here()
        assert addr == 0x08
        return bytes([{0xD0: self.model, 0xF0: self.mode}[reg]])

    def writeto(self, addr, data):
        self._here()
        self.writes.append(bytes(data))
        if data[0] == 0xF0:
            self.mode = data[1]

    def readfrom(self, addr, n):
        self._here()
        assert (addr, n) == (0x08, 10)
        got = self.frame if self.line else bytes(10)
        self.frame = None
        if self.lose:
            self.lose = False
            raise OSError("lost")
        if self.spoil:
            self.spoil = False
            got = got[:4] + bytes([got[4] ^ 4]) + got[5:]
        return got


class Rig:
    """The driver on its face and a table, a frame at a time."""

    def __init__(self, table=None, gate=True):
        self.face = Face()
        self.table = table or mi.InputTable()
        self.drv = mi.FaceDriver(self.table, self.face)
        self.drv.gate = gate
        self.drv.probe()

    def down(self, *keys, frames=1):
        """The keys now down, `frames` passes of the input task on."""
        self.face.keys = keys
        for _ in range(frames):
            self.face.t += 16
            self.drv.int_low = self.face.line
            self.drv.pass_()
            self.table.begin_frame()
        return self.table.held_names()

    def typed(self, *presses):
        """What a text surface types over `presses`, each let go again."""
        self.table.text_mode = True
        self.down()
        got = []
        for keys in presses:
            for state in (keys, keys[:-1], ()):
                for _ in range(3):
                    self.down(*state)
                    if self.table.typed:
                        got.append(self.table.key_event)
        return got


# -- the frame ---------------------------------------------------------------


def test_every_key_becomes_the_t_decks_key_in_its_place():
    """Each of the 35 keys alone, decoded as the T-Deck's matrix: the same
    letter, Enter the same Enter, ALT the console key (Mic's bit)."""
    codes = {"del": 8, "space": 32, "enter": 13}
    for row in ROWS:
        for k in row:
            r, d = mi.kb3_frame(frame(k))
            assert r == mi.KB3_KEYS and sum(bin(b).count("1") for b in d) == 1, k
            names, key = mi.decode_raw(d)
            if k == "ALT":
                assert (names, key) == (("start",), 0)
            elif k in ("aA", "SYM", "FN"):
                assert (names, key) == ((), 0)
            else:
                assert key == codes.get(k, ord(k[0])), k
    assert mi.kb3_frame(frame()) == (mi.KB3_KEYS, bytes(5))


def test_a_read_that_is_no_frame_is_told_from_one_with_nothing_new():
    assert mi.kb3_frame(bytes(10))[0] == mi.KB3_NONE
    good = frame("a", "FN")
    for at in range(10):
        for bit in range(8):
            bad = bytearray(good)
            bad[at] ^= 1 << bit
            assert mi.kb3_frame(bad) == (mi.KB3_BAD, b"\xa5" * 5), (at, bit)
    for char in (b"a", b"\r", b"\n"):           # its own mode's answer, a character over and over
        assert mi.kb3_frame(char * 10)[0] == mi.KB3_BAD
    swapped = good[:1] + good[3:5] + good[1:3] + good[5:]       # its sum still holds
    assert mi.kb3_frame(swapped)[0] == mi.KB3_BAD


# -- the driver ----------------------------------------------------------------


def test_the_probe_tells_the_faces_apart():
    for model, pad, kb in ((3, True, False), (2, False, True), (1, False, False)):
        face = Face(model)
        drv = mi.FaceDriver(mi.InputTable(), face)
        drv.probe()
        assert (drv.model == 3, drv.model == 2) == (pad, kb)
        assert (b"\xf0\x01" in face.writes) is kb, "only a keyboard is asked for Direct mode"


def test_a_game_holds_several_keys_and_lets_them_go():
    rig = Rig()
    rig.table.cart_keys = True
    assert rig.down("w", "d", "l") == {"up", "right", "a"}
    assert rig.down("w", "l", frames=3) == {"up", "a"}
    assert rig.down("k", "o", "i", "q", "e", frames=3) == {"b", "x", "y", "l", "r"}
    assert rig.down("$", "enter", frames=3) == {"select", "run"}
    assert rig.down("space", frames=3) == {"a"}
    assert rig.down(frames=3) == set()


@pytest.mark.parametrize("letter,name", [("k", "up"), ("n", "left"), ("m", "down"), ("$", "right")])
@pytest.mark.parametrize("game", [True, False])
def test_an_arrow_is_its_direction_alone(letter, name, game):
    """FN+K is Up and no B, also when FN goes up before the letter; the letter
    pressed first keeps its own meaning when FN joins it."""
    rig = Rig()
    rig.table.cart_keys = game
    assert rig.down("FN") == set()
    assert rig.down("FN", letter, frames=3) == {name} and rig.table.last_key == 0
    assert rig.down(letter, frames=3) == {name} and rig.table.last_key == 0
    assert rig.down(frames=3) == set()
    plain = {"k": {"b"}, "$": {"select"}}.get(letter, set()) if game else (
        {"b"} if letter == "k" else set())
    assert rig.down(letter, frames=3) == plain
    assert rig.down("FN", letter, frames=3) == plain
    assert rig.down(letter, frames=3) == plain


def test_an_arrow_moves_in_a_text_too_and_types_nothing():
    rig = Rig()
    assert rig.typed(("FN", "k"), ("FN", "$")) == []
    assert rig.down("FN", "n") == {"left"}
    assert rig.down("n", frames=3) == {"left"}
    assert rig.down("w", "k", frames=3) == set(), "in text a letter is no button"


def test_the_layers_type_what_the_keys_say():
    key = mi.KEY_HOME, mi.KEY_END, mi.KEY_PGUP, mi.KEY_PGDN
    rig = Rig()
    assert [c & 0xFFFF for c in rig.typed(("a",), ("aA", "a"), ("SYM", "a"), ("FN", "a"))] == [
        ord(c) for c in "aA*|"]
    assert rig.typed(("0",), ("SYM", "0"), ("FN", "z")) == [ord("0"), 0x1B, 9]
    assert rig.typed(*[("FN", c) for c in "qwertyuiopsdf"]) == [ord(c) for c in "~^&`<>{}[]=\\%"]
    rig.table.text_mode = True
    got = []
    for c in "xcvb":
        rig.down("FN", c)
        got.append(rig.table.key_event)
        rig.down(frames=3)
    assert tuple(got) == key


def test_the_first_key_after_the_boot_types():
    rig = Rig()
    rig.table.text_mode = True
    rig.down("m")
    assert rig.table.typed == ord("m")


def test_a_bounce_is_one_press():
    """Direct mode sends the bare contacts: a key open for less than the
    settling time was never let go."""
    rig = Rig()
    rig.table.text_mode = True
    got = []
    for keys, ms in ((("h",), 6), ((), 6), (("h",), 6), (("h",), 16), ((), 16), ((), 16), (("h",), 16)):
        rig.face.keys = keys
        rig.face.t += ms
        rig.drv.int_low = rig.face.line
        rig.drv.pass_()
        rig.table.begin_frame()
        got.append(rig.table.typed)
    assert [k for k in got if k] == [ord("h")] * 2


@pytest.mark.parametrize("fault", ["spoil", "lose"])
@pytest.mark.parametrize("gate", [True, False])
def test_a_frame_lost_leaves_no_key_down(fault, gate):
    """The face sends a frame once: the one that says "up", spoiled or lost,
    lets every key go a pass later, and the next change brings all back."""
    rig = Rig(gate=gate)
    rig.table.cart_keys = True
    assert rig.down("w", "l") == {"up", "a"}
    setattr(rig.face, fault, True)
    assert rig.down("l") == {"up", "a"}, "a pass of doubt"
    assert rig.down("l", frames=2) == set()
    assert rig.down("l", "d", frames=2) == {"a", "right"}


def test_a_face_that_starts_again_or_is_taken_off_holds_nothing():
    rig = Rig()
    rig.table.cart_keys = True
    assert rig.down("w") == {"up"}
    rig.face.mode, rig.face.sent = 0, ("w",)    # its watchdog: its own mode, no frame on the release
    assert rig.down(frames=17) == set() and rig.face.mode == 1
    assert rig.down("s", frames=2) == {"down"}
    rig.face.gone = True
    assert rig.down("s", frames=40) == set() and rig.drv.model == 0
    rig.face.gone, rig.face.mode, rig.face.sent, rig.face.frame = False, 0, (), None
    assert rig.down(frames=130) == set() and rig.drv.model == 2, "put back, it is found again"
    assert rig.down("s", frames=2) == {"down"}


def test_a_line_that_says_nothing_is_not_waited_for():
    """Where the IRQ line stays high the frames still come, and after a few
    of them the face is read every pass."""
    rig = Rig()
    for i in range(80):
        rig.face.keys = ("a",) if i // 20 % 2 else ()
        rig.face.t += 16
        rig.drv.int_low = False
        rig.drv.pass_()
    assert rig.drv.kb.ungated
    reads = rig.drv.reads
    rig.drv.pass_()
    assert rig.drv.reads == reads + 1


def test_the_fuzzed_face_never_leaves_a_key_stuck(tmp_path):
    cc = shutil.which(os.environ.get("CC", "cc"))
    if cc is None:
        pytest.skip("no C compiler")
    exe = str(tmp_path / "fuzz_kb3")
    src = [os.path.join(INPUT, n) for n in (
        "fuzz_kb3.c", "moy_face.c", "moy_kb3.c", "moy_pad3.c", "moy_kbd.c", "moy_input.c",
        "moy_hid.c", "moy_hidrep.c")]
    build = subprocess.run(
        [cc, "-std=c99", "-g", "-O1", "-Wall", "-Werror", "-fsanitize=address,undefined",
         "-fno-sanitize-recover=all", "-I", INPUT, "-I", os.path.join(ROOT, "native", "moy_spine"),
         "-I", os.path.join(ROOT, "native", "moy_kernel")] + src + ["-o", exe],
        capture_output=True, text=True)
    assert build.returncode == 0, build.stderr
    out = subprocess.run([exe, "1", "4000", "12"], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]


# -- the console -----------------------------------------------------------------

_NOW = [100000]
CORES3 = (("pad", "pad"), ("touch", "touch"), ("ble", "keys"))


@pytest.fixture
def console(tmp_path, monkeypatch):
    """The CoreS3's console with the face on it: (ws, step, face), step(keys
    down, frames) its frames, on the board's whole table (the host's has the
    host's buttons alone)."""
    monkeypatch.syspath_prepend(os.path.join(ROOT, "device"))
    sys.modules.pop("wire_input", None)
    import wire_input
    hold_ticks(monkeypatch, _NOW)
    ws = build_ws(tmp_path)
    ws.use_inputs(CORES3)
    rig = Rig()
    ws.input = rig.table
    face = types.SimpleNamespace(keyboard=False)
    watch = wire_input.PadWatch(ws, face=face)

    def step(*keys, frames=1):
        for _ in range(frames):
            _NOW[0] += 33
            rig.table.text_mode = ws.input_policy.typing()
            rig.down(*keys)
            watch()
            ws.router.handle_input()
            ws.frame(1 / 30)
    yield ws, step, face
    ui_draw.input_kind("keys")
    ui_draw.hint_text(False)
    ui_draw.hint_typing(False)
    sys.modules.pop("wire_input", None)


def test_the_keyboard_joins_in_the_gamepads_place(console):
    ws, step, face = console
    step(frames=2)
    assert ui_draw.input_kind() == "pad" and ws.osk.available()
    face.keyboard = True
    step()
    assert ws.input_kinds == {"touch": "touch", "ble": "keys", "kbd": "tdeck"}
    assert ui_draw.input_kind() == "tdeck" and not ws.osk.available() and ws.text.can_type()
    face.keyboard = False
    step()
    assert ws.input_kinds == {"touch": "touch", "ble": "keys", "pad": "pad"}
    assert ui_draw.input_kind() == "pad" and ws.osk.available()


def test_alt_alone_is_the_console_key_and_with_a_letter_opens_nothing(console):
    ws, step, face = console
    face.keyboard = True
    step(frames=2)
    step("ALT", frames=3)
    step(frames=3)
    assert ws.sysmenu.open
    step("ALT", frames=3)
    step(frames=3)
    assert not ws.sysmenu.open
    for keys in (("ALT", "f"), ("ALT", "w"), ("ALT", "l")):
        step("ALT", frames=2)
        step(*keys, frames=3)
        step("ALT", frames=2)
        step(frames=3)
        assert not ws.sysmenu.open, keys
        step(*keys, frames=3)                   # both down in the one frame
        step(frames=3)
        assert not ws.sysmenu.open, keys
