"""The T-Deck's own input hardware, EXECUTED: the LILYGO keyboard's ASCII
and raw-matrix modes, the one-shot keys the ASCII path queues, the GT911's
INT gate and staging, and the mode switches between them.

The drivers are the kernel's C (native/moy_input/moy_kbd.c and
moy_touchdev.c), driven here through the host's binding (runtime/host/moy_input.py)
over recording I2C fakes; one `pass_()` is one pass of the input task, and the
table is the real one, so every `held()`/`last_key` read after its
`begin_frame` is what a cart would see. The board's WIRING of these drivers
is pinned in tests/test_board_routing.py.
"""

from pathlib import Path

import pytest

from runtime import moy_input as mi

ROOT = Path(__file__).resolve().parent.parent


class _Clock:
    """A fake's clock: the drivers' ms and us read it, sleeps advance it."""

    def __init__(self):
        self.t = 1000

    def ms(self):
        return self.t

    def us(self):
        return self.t * 1000

    def sleep_ms(self, n):
        self.t += n


class _Kbd(_Clock):
    """The C3 at 0x55: a raw-matrix frame or an ASCII byte per read, writes
    recorded. `frames` is consumed one read at a time when it is a list."""

    def __init__(self, frames=None):
        super().__init__()
        self.frames = frames
        self.writes = []
        self.reads = []

    def readfrom(self, _addr, n):
        self.reads.append(n)
        f = self.frames
        if isinstance(f, list):
            r = f.pop(0) if f else bytes(n)
        else:
            r = f if f is not None else bytes(n)
        if isinstance(r, Exception):
            raise r
        return r

    def writeto(self, _addr, data):
        self.writes.append(bytes(data))


def _keyboard(frames=None, raw=False, cart=True):
    """(table, driver, fake): the driver probed in ASCII (its first read), then
    put in raw mode when asked, as a game would; `cart` False is a shell
    surface, where W A S D are moves and no key."""
    fake = _Kbd([b"\x00"])
    table = mi.InputTable()
    table.cart_keys = cart
    drv = mi.KbdDriver(table, fake)
    fake.frames = frames
    fake.reads.clear()
    drv.raw_mode = raw
    return table, drv, fake


def _frame(drv, table):
    """One frame: the input task's pass, then the merge."""
    drv.pass_()
    table.begin_frame()


def test_capped_stall_holds_state_and_never_kills_the_keyboard():
    # #69: with the stretch cap a stall FAILS the read. That must cost ONE STALE
    # FRAME -- the last good matrix state is held (no buttons would fake a
    # release+re-press, and btnp() would double-fire) -- and must NOT disable the
    # keyboard. Only MOY_KBD_ERR_RUN consecutive failures end the session.
    held = bytes([0, 0x04, 0, 0, 0])                 # "right" held in the matrix
    table, drv, fake = _keyboard([held], raw=True)
    _frame(drv, table)
    assert table.held("right")
    fake.frames = [OSError(116)]                     # one capped stall...
    _frame(drv, table)
    assert table.held("right")                       # ...held state survives the gap
    assert drv.available and drv.raw_mode            # nothing was disabled
    assert drv.stat_timeouts >= 1                    # ...and it was counted
    fake.frames = held
    _frame(drv, table)
    assert table.held("right")                       # clean resume, no phantom edge
    assert drv.err_run == 0
    fake.frames = [OSError(116)] * mi.KBD_ERR_RUN
    for _ in range(mi.KBD_ERR_RUN):
        _frame(drv, table)
    assert not drv.available


def test_tdeck_keyboard_latches_event_keys_for_hold_window():
    table, drv, fake = _keyboard([b"d", b"\x00"])
    _frame(drv, table)
    assert table.held("right") and table.last_key == ord("d")
    _frame(drv, table)
    assert table.held("right")                       # inside the hold window
    fake.t += mi.KBD_HOLD_MS
    _frame(drv, table)
    assert not table.held("right")


def test_tdeck_keyboard_reads_raw_matrix_for_real_holds():
    frames = [bytes([0, 0x04, 0, 0, 0]), bytes([0, 0x04, 0, 0, 0]), bytes(5)]
    table, drv, fake = _keyboard(frames, raw=True)
    _frame(drv, table)
    assert table.held("right") and table.last_key == ord("d")
    _frame(drv, table)
    assert table.held("right")
    _frame(drv, table)
    assert not table.held("right") and table.last_key == 0


def test_tdeck_raw_backspace_is_a_plain_key():
    # BACKSPACE (matrix [4][3] -> d4 bit 3) is no button: it reports last_key
    # 0x08 and nothing is held, so a game reads it with key() like any letter
    # and there is no hold gesture to watch. x is a plain letter too; K is B
    # and L is A, and q and e a game's shoulders as well as their letters
    # (tests/test_tdeck_keymap.py pins the scheme).
    def poll_frame(frame, cart=True):
        table, drv, _fake = _keyboard(frame, raw=True, cart=cart)
        _frame(drv, table)
        return table

    st = poll_frame(bytes([0, 0, 0, 0, 0x08]))
    assert not st.any_held() and st.last_key == 0x08
    st = poll_frame(bytes([0x01, 0, 0, 0, 0]))       # q: the l shoulder, and its letter
    assert st.held("l") and st.last_key == ord("q")
    st = poll_frame(bytes([0, 0x01, 0, 0, 0]))       # e: the r shoulder, and its letter
    assert st.held("r") and st.last_key == ord("e")
    st = poll_frame(bytes([0x01, 0, 0, 0, 0]), cart=False)
    assert not st.any_held() and st.last_key == ord("q"), "on the desk q is a letter alone"
    assert poll_frame(bytes([0, 0, 0, 0, 0x01])).held("x")      # o
    assert poll_frame(bytes([0, 0, 0, 0, 0x04])).held("y")      # i
    assert poll_frame(bytes([0, 0, 0, 0, 0x10])).held("select")  # $
    assert poll_frame(bytes([0, 0, 0, 0, 0x40])).held("b")      # k
    assert poll_frame(bytes([0, 0, 0, 0, 0x02])).held("a")      # l
    st = poll_frame(bytes([0, 0x10, 0, 0, 0]))       # x is a plain letter now
    assert not st.any_held() and st.last_key == ord("x")
    assert not poll_frame(bytes([0, 0, 0, 0, 0x08])).held("b")


def test_the_mic_key_is_start_in_the_raw_matrix_and_no_typed_key():
    # Mic is d0 bit 6. It is the console's key: `start` while held, and it
    # never takes the key slot, so a cart sees neither a button nor a key.
    def poll_frame(frame, text=False):
        table, drv, _fake = _keyboard(frame, raw=True)
        table.text_mode = text
        _frame(drv, table)
        return table

    st = poll_frame(bytes([0x40, 0, 0, 0, 0]))
    assert st.held_names() == {"start"} and st.last_key == 0
    # held with a direction: both, and the letter keeps the key slot
    st = poll_frame(bytes([0x40 | 0x02, 0, 0, 0, 0]))      # Mic + W
    assert st.held("start") and st.held("up") and st.last_key == ord("w")
    # held with backspace: backspace is still the key
    st = poll_frame(bytes([0x40, 0, 0, 0, 0x08]))
    assert st.held("start") and st.last_key == 0x08
    # a text surface drops every alias but the console's key
    st = poll_frame(bytes([0x40 | 0x02, 0, 0, 0, 0]), text=True)
    assert st.held("start") and not st.held("up")
    # released: gone
    assert not poll_frame(bytes(5)).held("start")


def test_mic_with_a_letter_is_not_mistaken_for_an_ascii_stray():
    # A stray ASCII byte in a raw read means the firmware ignored 0x03, and
    # the session then stays on ASCII for good. Mic + Q reads 0x41, 'A', which
    # the old test took for a stray capital -- one Mic tap over a held Q would
    # have demoted the keyboard. Only a byte no chord makes counts.
    for d0 in (0x41, 0x44, 0x53, 0x57):
        table, drv, _fake = _keyboard(bytes([d0, 0, 0, 0, 0]), raw=True)
        _frame(drv, table)
        assert drv.raw_mode and not drv.raw_unsupported, hex(d0)
        assert table.held("start"), hex(d0)


def test_shift_mic_is_start_on_the_ascii_path_and_a_bare_mic_is_unseen():
    # The C3 resolves Shift+Mic to 0xE0 (its NULL entry minus 32). That is the
    # one ASCII spelling of the console's key; it is never a typed key, in
    # game mode or at a text surface. A bare Mic is the idle byte 0x00.
    table, drv, _fake = _keyboard([b"\xe0", b"\x00"])
    _frame(drv, table)
    assert table.held_names() == {"start"} and table.last_key == 0
    table, drv, _fake = _keyboard([b"\xe0"])
    table.text_mode = True
    _frame(drv, table)
    assert table.held("start") and table.last_key == 0
    table, drv, _fake = _keyboard([b"\x00"])
    _frame(drv, table)
    assert not table.any_held() and table.last_key == 0
    # the latch releases like any ASCII button
    table, drv, fake = _keyboard([b"\xe0", b"\x00"])
    _frame(drv, table)
    fake.t += mi.KBD_HOLD_MS
    _frame(drv, table)
    assert not table.held("start")


def test_a_stray_shift_mic_byte_in_a_raw_read_is_start_too():
    # An old keyboard that ignores 0x03 answers a raw read with its ASCII byte:
    # the same table decodes it.
    table, drv, _fake = _keyboard(bytes([0xE0, 0, 0, 0, 0]), raw=True)
    _frame(drv, table)
    assert table.held("start") and table.last_key == 0
    assert not drv.raw_mode and drv.raw_unsupported


def test_ascii_bytes_deliver_one_frame_each():
    # ASCII key bytes are one-shot EVENTS (the C3 reports each press once): the
    # passes queue them and each frame's merge delivers one, with a zero frame
    # between identical bytes so keyp()'s edge detector fires for both presses.
    # The task reads faster than the loop merges; nothing is lost or doubled.
    table, drv, fake = _keyboard([b"a", b"a", b"\x00"])
    drv.pass_()
    drv.pass_()
    drv.pass_()                                      # two rapid 'a' presses queued
    table.begin_frame()
    assert table.last_key == ord("a") and table.held("left")
    table.begin_frame()
    assert table.last_key == 0                       # the forced gap
    table.begin_frame()
    assert table.last_key == ord("a")                # the second press, not dropped
    table.begin_frame()
    assert table.last_key == 0                       # drained


def test_a_text_surface_gets_the_key_and_no_button():
    table, drv, fake = _keyboard([b"d"])
    table.text_mode = True
    _frame(drv, table)
    assert table.last_key == ord("d") and not table.any_held()


def test_tdeck_keyboard_keeps_raw_mode_for_physical_a_bit():
    table, drv, _fake = _keyboard(bytes([0x08, 0, 0, 0, 0]), raw=True)
    _frame(drv, table)
    assert table.held("left") and table.last_key == ord("a")
    assert drv.raw_mode


def test_tdeck_keyboard_falls_back_when_raw_mode_is_ignored():
    table, drv, _fake = _keyboard(bytes([ord("d"), 0, 0, 0, 0]), raw=True)
    _frame(drv, table)
    assert table.held("right") and table.last_key == ord("d")
    assert not drv.raw_mode and drv.raw_unsupported


def test_set_game_mode_is_queued_and_applied_by_the_pass():
    # The input task owns the bus: set_game_mode writes nothing itself; the
    # next pass applies it, only on a real transition. Every surface reads the
    # matrix, a text one too (it types press edges), so ASCII is only for raw
    # turned off or a firmware that ignores 0x03.
    table, drv, fake = _keyboard()
    drv.set_game_mode(True)
    assert fake.writes == [] and not drv.raw_mode
    drv.pass_()
    assert fake.writes == [b"\x03"] and drv.raw_mode
    drv.set_game_mode(True)
    drv.pass_()
    assert fake.writes == [b"\x03"]                  # idempotent
    drv.set_game_mode(False)
    drv.pass_()
    assert fake.writes == [b"\x03"] and drv.raw_mode, "a text surface keeps the matrix"
    drv.RAW_GAME_MODE = False
    drv.set_game_mode(False)
    drv.pass_()
    assert fake.writes == [b"\x03", b"\x04"] and not drv.raw_mode
    drv.RAW_GAME_MODE = True
    drv.raw_unsupported = True                       # firmware ignored 0x03 once
    drv.set_game_mode(True)
    drv.pass_()
    assert fake.writes == [b"\x03", b"\x04"] and not drv.raw_mode


def test_the_raw_to_ascii_revert_drains_the_byte_it_produces():
    """The mode switch swallows what the C3 was holding.

    Reverting to ASCII happens because a TEXT surface just took the keyboard,
    and the byte the C3 hands over at that moment was typed while the matrix
    was streaming. Delivered, it is a letter the kid never typed appearing in
    the code buffer. The drain stops at the first quiet read."""
    table, drv, fake = _keyboard(raw=True)
    drv.RAW_GAME_MODE = False                        # the one way back to ASCII
    drv.held = 1                                     # a matrix-era latch
    drv.held_until = fake.t + 10_000
    fake.frames = [b"m", b"\x00", b"\x00"]
    drv.set_game_mode(False)
    _frame(drv, table)
    assert fake.writes == [b"\x04"], "the 0x04 revert must be the first thing sent"
    assert fake.reads == [1, 1, 1], fake.reads       # m, the quiet read, the pass's own
    assert table.last_key == 0, "the drained 'm' reached the text surface"
    assert not table.any_held() and drv.held_until == 0


def test_the_ascii_revert_drain_is_bounded():
    table, drv, fake = _keyboard(b"x", raw=True)
    drv.RAW_GAME_MODE = False
    drv.set_game_mode(False)
    drv.pass_()
    assert len(fake.reads) == 4 + 1                  # MOY_KBD_DRAIN, then the pass's read


def _matrix(*keys, sym=False, shift=False):
    """Five matrix bytes with these plain keys down (moy_kbd.c's RAW_KEYS)."""
    d = bytearray(5)
    for at, bit, code, _sym, _fn in mi.raw_keys():
        if chr(code) in keys:
            d[at] |= bit
    if sym:
        d[0] |= 0x04
    if shift:
        d[1] |= 0x40
    return bytes(d)


def test_a_text_surface_types_the_matrixs_press_edges_once():
    """A text surface reads the matrix too: each key's press edge is one
    typed byte (Sym's symbol, Shift's capital), a held key types once, and
    no letter is a button there. Mic is still `start`, which the C3's ASCII
    mode cannot send for a bare press -- the reason text surfaces read the
    matrix (a field's Cancel on the T-Deck, owner call 2026-10-18)."""
    frames = [bytes(5), _matrix("h"), _matrix("h"), bytes(5), _matrix("h"),
              _matrix("g", sym=True), _matrix("d", shift=True), bytes([0x40, 0, 0, 0, 0])]
    table, drv, _fake = _keyboard(frames, raw=True)
    table.text_mode = True
    got = []
    for _ in range(len(frames)):
        _frame(drv, table)
        got.append((table.last_key, sorted(table.held_names())))
    assert [k for k, _h in got] == [0, ord("h"), 0, 0, ord("h"), ord("/"), ord("D"), 0]
    assert all(h == [] for _k, h in got[:-1]), "no letter is a button at a text surface"
    assert got[-1][1] == ["start"]


def test_the_key_a_game_held_is_no_typed_key_at_a_text_surface():
    """The level key of game mode does not leak into typing when a text
    surface takes the keyboard, and typing does not leak back."""
    table, drv, fake = _keyboard([_matrix("c")], raw=True)
    _frame(drv, table)
    assert table.last_key == ord("c")                 # a game's held key
    table.text_mode = True
    fake.frames = [_matrix("c")]                      # still held: no new edge
    _frame(drv, table)
    assert table.last_key == 0
    fake.frames = [bytes(5), _matrix("c")]
    _frame(drv, table)
    _frame(drv, table)
    assert table.last_key == ord("c"), "the next press of the same key types"


def test_the_keyboard_boots_in_ascii_and_the_bus_caps_a_stretch():
    """#69: the board's bus caps a clock-stretch at 5 ms (a stall is one stale
    frame, not a felt 60 ms freeze), and the keyboard comes up in ASCII: init
    sends no raw-mode command; raw is a per-cart switch."""
    fake = _Kbd([b"\x00"])
    drv = mi.KbdDriver(mi.InputTable(), fake)
    assert drv.available and not drv.raw_mode and fake.writes == []
    from tools import board_config
    prof = board_config.profile(str(ROOT / "firmware" / "lilygo_t_deck_plus_mainline"))
    assert prof["bus"]["stretch_us"] == 5000


# -- the GT911 on the input task ---------------------------------------------------

def _rec(a, b, track=0, size=20):
    """One GT911 contact record: its track id, the two 16-bit coordinates in
    the part's order (the T-Deck's y then x), its size, a reserved byte."""
    return bytes((track, a & 0xFF, a >> 8, b & 0xFF, b >> 8, size & 0xFF, size >> 8, 0))


class _GT911(_Clock):
    """A GT911 at 0x5D: `frames` is (status, contact records); the status
    clear consumes a frame."""

    def __init__(self, frames):
        super().__init__()
        self.frames = list(frames)
        self.reads = 0

    def readfrom_mem(self, _a, reg, n, addrsize=16):
        self.reads += 1
        st, pt = self.frames[0] if self.frames else (0, b"")
        return bytes([st]) if reg == 0x814E else pt[:n]

    def writeto(self, _a, data):
        if data[:2] == b"\x81\x4e" and self.frames:
            self.frames.pop(0)


def _touch(frames, gate=False):
    fake = _GT911(frames)
    t = mi.TouchDriver(fake, mi.GT911, 320, 240, addr=0x5D, yx=True, flip_y=True,
                       raw_w=320, raw_h=240)
    t.probe()
    fake.reads -= 1                                     # the probe's config read
    t.gate = gate
    return t, fake


def test_touch_int_gate_semantics():
    # #74: reads are skipped ONLY once the pin has proven itself with a first
    # edge AND nothing is pending -- INT activity, a touch in progress and the
    # safety heartbeat all still read; no gate = every pass reads.
    t, fake = _touch([(0x00, b"")])
    t.pass_()
    assert fake.reads == 2                            # probe + this pass: no gate
    t.gate = True
    t.pass_()
    assert fake.reads == 3 and t.stat_skipped == 0    # gate not engaged yet
    t.int_count += 1                                  # a first edge
    t.pass_()
    assert fake.reads == 4 and t.int_seen
    t.pass_()
    assert fake.reads == 4 and t.stat_skipped == 1    # quiet: skipped
    t.int_count += 1
    t.pass_()
    assert fake.reads == 5
    t.touching = True
    t.pass_()
    assert fake.reads == 6                            # full rate while touching
    t.touching = False
    fake.t += 250
    t.pass_()
    assert fake.reads == 7                            # the safety heartbeat


def test_touch_reads_track_the_gate_and_stage_one_sample_a_frame():
    # A point sets `touching`, a ready no-point sample clears it, a not-ready
    # read says nothing. A whole tap between two frames lands as the press,
    # then the release the frame after.
    t, fake = _touch([(0x81, _rec(50, 100)),           # y(lo,hi) then x(lo,hi)
                      (0x80, b""),                       # ready, no point: up
                      (0x00, b"")])                      # not ready
    t.pass_()
    assert t.touching
    t.pass_()
    assert not t.touching
    assert t.poll() == (100, 239 - 50, True)             # frame 1: the press
    assert t.poll() is None and t.fresh                  # frame 2: the release
    t.touching = True
    t.pass_()                                            # not ready
    assert t.touching
    assert t.poll() is None


UP = (0x80, b"")


def _at(*pts):                                           # a report of the fingers at pts
    recs = [_rec(239 - y, x) for x, y in pts]
    return (0x80 | len(pts), b"".join(r.ljust(8, b"\0") for r in recs))


def _long_frame(*reports):
    """The polls after a frame in which the passes read `reports`."""
    t, _ = _touch(list(reports))
    for _r in reports:
        t.pass_()
    return t, [t.poll() for _r in range(5)]


@pytest.mark.parametrize("reports,want", [
    # a tap that slid a little: the press where it began, where it ended, up
    ((_at((50, 60)), _at((52, 60)), _at((55, 61)), UP),
     [(50, 60, True), (55, 61, False), None, None, None]),
    # a drag that starts in it: the press where it began, then the newest place
    ((_at((50, 60)), _at((70, 60)), _at((90, 60))),
     [(50, 60, True), (90, 60, False)]),
    # two whole taps are one, the first; the second, still held, is a press
    ((_at((50, 60)), UP, _at((200, 100)), UP), [(50, 60, True), None, None, None, None]),
    ((_at((50, 60)), UP, _at((200, 100))), [(50, 60, True), None, (200, 100, True)]),
    ((_at((50, 60)), UP, _at((52, 60))), [(50, 60, True), None, (52, 60, True)]),
])
def test_a_long_frame_keeps_what_the_finger_did_in_it(reports, want):
    _t, got = _long_frame(*reports)
    assert got[:len(want)] == want


def test_a_finger_lifted_and_tapped_elsewhere_in_one_long_frame_does_both():
    t, _ = _touch([_at((50, 60)), UP, _at((200, 100)), UP])
    t.pass_()
    assert t.poll() == (50, 60, True)
    for _ in range(3):
        t.pass_()
    assert [t.poll() for _ in range(3)] == [None, (200, 100, True), None]


def test_a_second_fingers_short_tap_in_a_long_frame_is_its_own_contact():
    # the stick's thumb stays down
    t, _ = _touch([_at((40, 200)), _at((40, 200), (280, 200)), _at((42, 200))])
    t.pass_()
    t.poll()
    t.pass_()
    t.pass_()
    t.poll()
    assert [(x, y) for x, y, _i, _f in t.table_contacts()] == [(40, 200), (280, 200)]
    assert t.poll() == (42, 200, False)
    assert [(x, y) for x, y, _i, _f in t.table_contacts()] == [(42, 200)]


def test_passes_oftener_than_polls_keep_no_backlog():
    t, _ = _touch([_at((50 + i, 60)) for i in range(40)])
    t.pass_()
    assert t.poll() == (50, 60, True)
    for i in range(12):
        for _ in range(3):
            t.pass_()
        assert t.poll() == (53 + 3 * i, 60, False)
    assert t._s.staged == 0


class _TimedGT911(_GT911):
    """A GT911 whose transactions cost `costs` microseconds each, in order:
    the status read, the point read, the clear."""

    def __init__(self, frames, costs=(0, 0, 0)):
        super().__init__(frames)
        self.costs = list(costs)
        self.now_us = 0

    def us(self):
        return self.now_us

    def _spend(self):
        if self.costs:
            self.now_us += self.costs.pop(0)

    def readfrom_mem(self, a, reg, n, addrsize=16):
        self._spend()
        return super().readfrom_mem(a, reg, n, addrsize)

    def writeto(self, a, data):
        self._spend()
        super().writeto(a, data)


def _timed(costs, frames=((0x81, _rec(1, 2)),)):
    fake = _TimedGT911(frames, (0, 0) + tuple(costs))    # the probe's two reads are free
    t = mi.TouchDriver(fake, mi.GT911, 320, 240, addr=0x5D, yx=True)
    t.probe()
    return t, fake


def test_the_phase_blamed_is_the_transaction_that_ate_the_time():
    for costs, phase in (((300000, 10, 10), 0), ((10, 300000, 10), 1),
                         ((10, 10, 300000), 2)):
        t, _ = _timed(costs)
        t.pass_()
        assert t.fb_set and t.fb_phase == phase and t.fb_status == 0x81, (costs, phase)


def test_the_first_catastrophic_stall_is_captured_once():
    t, fake = _timed((250000, 0, 0, 400000, 0, 0),
                     ((0x81, bytes(8)), (0x81, bytes(8))))
    t.pass_()
    first = (t.fb_phase, t.fb_n)
    t.pass_()
    assert (t.fb_phase, t.fb_n) == first and t.stat_n == 2


def test_the_stall_buckets_are_nested_at_5ms_and_20ms():
    for us, o5, o20 in ((4999, 0, 0), (5000, 1, 0), (19999, 1, 0), (20000, 1, 1)):
        t, _ = _timed((us, 0, 0))
        t.pass_()
        assert (t.stat_over5, t.stat_over20) == (o5, o20), us
        assert t.stat_max_us == us and not t.fb_set


def test_a_strapped_gt911_is_found_on_the_second_address():
    class Strapped(_GT911):
        def readfrom_mem(self, a, reg, n, addrsize=16):
            if a != 0x14:
                raise OSError(19)
            return super().readfrom_mem(a, reg, n, addrsize)

    t = mi.TouchDriver(Strapped([(0, b"")]), mi.GT911, 320, 240)
    t.probe()
    assert t.available and t.addr == 0x14


def test_an_unavailable_touch_spends_no_bus_time():
    class Absent(_GT911):
        def readfrom_mem(self, *_a, **_k):
            self.reads += 1
            raise OSError(19)

    fake = Absent([])
    t = mi.TouchDriver(fake, mi.GT911, 320, 240)
    t.probe()
    n = fake.reads
    t.pass_()
    assert not t.available and fake.reads == n and t.poll() is None


def test_a_shift_held_on_the_matrix_is_the_frames_modifier():
    """The T-Deck's Shift is a modifier in raw mode (the trackball with it
    selects: `InputRouter.nav`), Left Shift and Right Shift alike."""
    table, drv, fake = _keyboard(raw=True, cart=False)
    for frame in (bytes([0, 0x40, 0, 0, 0]), bytes([0, 0, 0x08, 0, 0])):
        fake.frames = frame
        _frame(drv, table)
        assert table.mods & mi.SHIFT
    fake.frames = bytes(5)
    _frame(drv, table)
    assert not table.mods & mi.SHIFT
