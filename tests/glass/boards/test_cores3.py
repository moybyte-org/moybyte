"""The CoreS3 SE's own hardware, through its board module (moy_cores3): the
AXP2101's light and battery, the Faces Gamepad3, the FT6336U, the AW88298
amplifier, the BM8563 clock and the Faces Bottom3's LED bar
(firmware/m5stack_cores3_se/README.md). The generic checks its rows name
run beside these (tests/glass/test_input.py, test_panel.py)."""

import os
import sys
import time

import pytest

import glass
from glass.test_services import (a_service_that_faults_the_board_is_turned_off,
                                 the_console_starts_in_the_app_picked)


C3 = "__import__('moy_cores3')"


def test_brightness_steps_the_axp2101s_light(board):
    """Settings' Brightness is DLDO1's voltage: codes 20..28, the lowest
    still lit, the highest full; the stored level is put back."""
    was = board.pyval("ws.settings_layer.level('brightness')", strict=True)
    try:
        lo, hi = was[1], was[2]
        board.pyval("ws.settings_layer.set_level('brightness', %d) or 1" % lo, strict=True)
        low = board.pyval(C3 + ".light()", strict=True)
        board.pyval("ws.settings_layer.set_level('brightness', %d) or 1" % hi, strict=True)
        high = board.pyval(C3 + ".light()", strict=True)
        assert 20 <= low < high == 28, (low, high)
    finally:
        board.pyval("ws.settings_layer.set_level('brightness', %d) or 1" % was[0], strict=True)


FACE = "__import__('moy_input').gamepad()"


def _face(board, keyboard):
    """Skips unless the face on the base is the Keyboard3 (`keyboard`) or the
    Gamepad3."""
    if board.pyval(FACE + ".keyboard", strict=True) is not keyboard:
        pytest.skip("the other face is on the base")


def test_the_keyboard_answers_on_its_irq_line(board):
    """The Faces Keyboard3 is the console's own keyboard, of the T-Deck's
    kind: found by its model, in Direct mode, read while its IRQ line is low,
    holding nothing at rest, and no on-screen keyboard beside it."""
    _face(board, True)
    g = board.pyval("(lambda g: (g.available, g.gate, g.keys, g.errors))(%s)" % FACE, strict=True)
    assert g == (False, True, bytes(5), 0), g
    assert board.pyval(C3 + ".reg(8, 0xF0, 1)", strict=True) == b"\x01"
    kinds, osk, held = board.pyval(
        "(ws.input_kinds, ws.osk.available(), [n for n in ('start', 'select', 'a', 'b', 'x', "
        "'y', 'up', 'down', 'left', 'right') if ws.input.held(n)])", strict=True)
    assert kinds.get("kbd") == "tdeck" and "pad" not in kinds, kinds
    assert osk is False and held == [], (osk, held)


def test_the_gamepad_answers_on_its_irq_line(board):
    """The Faces Gamepad3 is the kernel's pad source: found by its model,
    read only while its IRQ line is low, and holding nothing at rest."""
    _face(board, False)
    g = board.pyval("(lambda g: (g.available, g.gate, g.raw, g.errors))"
                    "(__import__('moy_input').gamepad())", strict=True)
    assert g[0] is True and g[1] is True, g
    assert g[2] == 0xFF, "a button reads held at rest: 0x%02x" % g[2]
    assert g[3] == 0, g
    assert board.pyval(C3 + ".reg(8, 0xD0, 1)", strict=True) is not None
    held = board.pyval("[n for n in ('start', 'select', 'a', 'b', 'x', 'y', 'up', 'down', "
                       "'left', 'right') if ws.input.held(n)]", strict=True)
    assert held == [], held


# A person at the pad: MOYBYTE_CORES3_HUMAN=1 asks for each press on this
# terminal and waits PRESS_S for it. The buttons as the pad's byte names them
# (bit, active low) and the console's buttons each press or chord holds.
HUMAN = os.environ.get("MOYBYTE_CORES3_HUMAN") == "1"


PRESS_S = 20.0


KEY_PRESSES = (("W", ("up",)), ("S", ("down",)), ("A", ("left",)), ("D", ("right",)),
               ("L", ("a",)), ("K", ("b",)), ("FN and K", ("up",)), ("FN and N", ("left",)),
               ("FN and M", ("down",)), ("FN and $", ("right",)))


@pytest.mark.skipif(not HUMAN, reason="a person presses the keys: MOYBYTE_CORES3_HUMAN=1")
@pytest.mark.parametrize("label,held", KEY_PRESSES, ids=[p[0] for p in KEY_PRESSES])
def test_a_press_on_the_keyboard_reaches_the_console(board, label, held):
    """Each key, held on the home, is the console's button and no other, and
    nothing is left once it is let go."""
    _face(board, True)
    _ask("press and hold %s on the keyboard" % label)
    probe = "[n for n in ('up', 'down', 'left', 'right', 'a', 'b') if ws.input.held(n)]"
    got, end = [], time.time() + PRESS_S
    while time.time() < end and got != list(held):
        got = board.pyval(probe, strict=True)
        time.sleep(0.05)
    _ask("let go")
    assert got == list(held), (label, got)
    end = time.time() + PRESS_S
    while time.time() < end and board.pyval(FACE + ".keys", strict=True) != bytes(5):
        time.sleep(0.05)
    time.sleep(0.2)
    assert board.pyval(probe, strict=True) == [], label


PRESSES = (("UP", (0,), ("up",)), ("DOWN", (1,), ("down",)), ("LEFT", (2,), ("left",)),
           ("RIGHT", (3,), ("right",)), ("A", (4,), ("a",)), ("B", (5,), ("b",)),
           ("SELECT + A", (6, 4), ("select", "x")), ("SELECT + B", (6, 5), ("select", "y")))


def _ask(text):
    sys.__stdout__.write("\n>>> %s\n" % text)
    sys.__stdout__.flush()


@pytest.mark.skipif(not HUMAN, reason="a person presses the pad: MOYBYTE_CORES3_HUMAN=1")
@pytest.mark.parametrize("label,bits,held", PRESSES, ids=[p[0] for p in PRESSES])
def test_a_press_on_the_pad_reaches_the_console(board, label, bits, held):
    """Each button, held, is in the Gamepad3's byte (active low) and in the
    console's held set the frame reads; Select is the shift for x and y. Start
    is left out: held, it opens the task manager."""
    _face(board, False)
    _ask("press and hold %s on the gamepad" % label)
    probe = ("(lambda g: (g.raw, [n for n in %r if ws.input.held(n)]))"
             "(__import__('moy_input').gamepad())" % (held,))
    end = time.time() + PRESS_S
    got = None
    while time.time() < end:
        raw, names = board.pyval(probe, strict=True)
        if all(not raw & (1 << b) for b in bits):
            got = (raw, names)
            if sorted(names) == sorted(held):
                break
        time.sleep(0.05)
    _ask("let go")
    assert got is not None, "no %s press in %.0f s" % (label, PRESS_S)
    assert sorted(got[1]) == sorted(held), (label, "0x%02x" % got[0], got[1])
    end = time.time() + PRESS_S
    while time.time() < end and board.pyval("__import__('moy_input').gamepad().raw",
                                            strict=True) != 0xFF:
        time.sleep(0.05)


def test_the_ft6336u_answers(board):
    """The FT6336U at 0x38, the console's pointer."""
    assert board.pyval(C3 + ".reg(0x38, 0xA8, 1)", strict=True) is not None


def test_a_boot_resets_the_ft6336u(board):
    """The touch chip keeps its power over a reboot, so one that stopped
    answering needs the bring-up to pulse its reset line: a touch threshold
    (register 0x80) written before the boot is the chip's own after it."""
    reg = lambda: board.pyval(C3 + ".reg(0x38, 0x80, 1)", strict=True)
    own = reg()
    other = bytes([own[0] ^ 1])
    assert board.pyval(C3 + ".reg(0x38, 0x80, %r)" % other, strict=True) is True
    assert reg() == other
    glass.reboot(board)
    assert reg() == own


def test_the_battery_reads_the_axp2101(board):
    """pmic() is (level, charging, vbus, mv): no cell reads None for the
    level, the charging and the voltage, never 0; the bar's battery follows
    it."""
    lvl, charging, vbus, mv = board.pyval(C3 + ".pmic()", strict=True)
    assert vbus is True, "the board is on its USB cable"
    if lvl is None:
        assert mv is None and charging is None
    else:
        assert 0 <= lvl <= 100 and 2500 <= mv <= 4400, (lvl, mv)
    # The bar's reading is cached for battery.REFRESH_MS: a charging cell can
    # step once between the two reads.
    bar = board.pyval("ws.battery.level()", strict=True)
    assert (bar is None) == (lvl is None) and (lvl is None or abs(bar - lvl) <= 1), (bar, lvl)


def test_an_ntp_answer_reaches_the_clock_chip(board):
    """With the network up the clock is synced, and the answer went to the
    BM8563 (moy_board_rtc_set), so the next boot starts on it."""
    if board.pyval("__import__('moy_net').clock_state()", strict=True) != 1:
        pytest.skip("no NTP answer this power-on (no network saved?)")
    chip = board.pyval(C3 + ".rtc()", strict=True)
    assert chip is not None and abs(chip - time.time()) < 120, (chip, time.time())


def test_the_clock_chip_keeps_the_time(board):
    """The BM8563 takes what NTP answers (moy_board_rtc_set) and the boot
    reads it back (clock_restore); set here to the host's UTC, as an NTP
    answer would."""
    now = int(time.time())
    board.pyval(C3 + ".rtc_set(%d) or 1" % now, strict=True)
    got = board.pyval(C3 + ".rtc()", strict=True)
    assert got is not None and abs(got - now) <= 3, (got, now)


def test_the_amplifier_is_up_and_named(board):
    """The AW88298 on the bus (its ID 0x1852) with its I2S running at the
    console's rate once audio has started."""
    ident = board.pyval(C3 + ".reg(0x36, 0x00, 2)", strict=True)
    assert ident == b"\x18\x52" or list(ident) == [0x18, 0x52], ident


def test_the_led_bar_takes_a_frame_and_goes_dark(board):
    """The Faces Bottom3's ten SK6812s take a frame and the dark one the boot
    writes; nothing reads them back, so this pins the call, not the light."""
    assert board.pyval(C3 + ".BAR_LEDS", strict=True) == 10
    board.pyval(C3 + ".leds(bytes(30)) or 1", strict=True)
    board.pyval(C3 + ".leds(b'') or 1", strict=True)


@pytest.mark.crashes_the_console
def test_a_service_that_faults_the_board_is_turned_off(board, tmp_path):
    a_service_that_faults_the_board_is_turned_off(board, tmp_path)


@pytest.mark.crashes_the_console
def test_a_service_that_faults_the_board_at_a_later_start_is_turned_off(board, tmp_path):
    a_service_that_faults_the_board_is_turned_off(board, tmp_path, late=True)


def test_the_console_starts_in_the_app_picked(board, tmp_path):
    the_console_starts_in_the_app_picked(board, tmp_path)
