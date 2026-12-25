"""The board profile (native/moy_kernel/moy_board.h): a board's hardware values
reach its C at boot through one reader, never as a build-time define.

Each board's board.toml carries its profile, the [hardware] rows' pins and the
[profile] tables, checked by tools/board_config.py and generated into the
image's moy_board.gen.h. What this pins: every board's profile is complete for
what its board.toml takes, the generated C compiles, the names the C looks a
pin up by are rows a board has, the part numbers agree with the C's, and no
moved value is a define again.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tools import board_config

ROOT = Path(__file__).resolve().parent.parent
BOARDS = sorted(p.parent for p in (ROOT / "firmware").glob("*/board.toml")
                if (p.parent / "build.sh").exists() and p.parent.name != "web_runner")
NATIVE_C = sorted(p for d in [ROOT / "native", *(ROOT / "firmware").glob("*/native")]
                  for p in d.rglob("*.[ch]") if ".staged" not in p.parts)

# The values the profile carries, which no board defines and no C reads as a
# define (moy_board.h, THE PROFILE). MOY_HW_<ROW>_<PIN> was a pin as a define.
MOVED = re.compile(
    r"\bMOY_HW_\w+|\bMOY_BUS_I2C_(PORT|HZ|STRETCH_US)\b|\bMOY_SD_MMC_LDO_REG\b"
    r"|\bMOY_LCD_PCLK_HZ\b|\bMOY_AUDIO_(RATE|I2S_NUM|MCLK_WHOLE|PA_ACTIVE_LOW|CODEC_\w+)\b"
    r"|\bMOY_INPUT_TOUCH_(KIND|ADDR|SWAP|FLIP_X|FLIP_Y|YX|CLEAR_FIRST|EXTRAPOLATE|HOLD_MS"
    r"|RAW_\w+|EDGE_W|EDGE_H|EDGES|SMALL|LARGE|NEAR)\b")


def _rows(board):
    return {(r, p) for r, p, _g in board_config.profile_pins(board)}


def _takes(board, module):
    return module not in board_config.native_denials(board)


@pytest.mark.parametrize("board", BOARDS, ids=lambda b: b.name)
def test_each_board_profile_is_complete_for_what_it_takes(board):
    """A device the board's C is built for has its profile table, and a table
    names a device the board has: the kernel's bus with an i2c0 row, the SPI
    panel with moy_lcd, the speaker with a speaker row and moy_audio, touch
    with moy_input on the kernel's bus."""
    prof = board_config.profile(board)
    rows = _rows(board)
    has_bus = ("i2c0", "sda") in rows
    assert ("bus" in prof) == has_bus, board.name
    assert ("panel" in prof) == _takes(board, "moy_lcd"), board.name
    speaker = ("speaker", "bck") in rows and _takes(board, "moy_audio")
    assert ("speaker" in prof) == speaker, board.name
    assert ("touch" in prof) == (has_bus and _takes(board, "moy_input")), board.name
    if "card" in prof:
        assert ("sdmmc0", "clk") in rows, board.name


def test_the_profile_refuses_what_it_cannot_carry(tmp_path):
    """An unknown device or key, a missing required key, a value of the wrong
    kind, and a kernel bus on the C3 (its one I2C controller is the device
    bus's) are refused at the build."""
    base = (ROOT / "firmware" / "esp32c3_zero" / "board.toml").read_text()
    bad = {
        "[profile.radio]\nhz = 1\n": "no such device",
        "[profile.bus]\nport = 0\n": "needs hz",
        "[profile.bus]\nport = 0\nhz = 1\nspeed = 2\n": "has no 'speed'",
        "[profile.touch]\nkind = \"xpt2046\"\nswap = false\nflip_x = false\nflip_y = false\n":
            "is not one of",
        "[profile.speaker]\ni2s = 0\nrate = 22050\nmclk_whole = 1\n": "true or false",
        "[profile.bus]\nport = 0\nhz = 400000\n": "one I2C controller",
    }
    for extra, why in bad.items():
        d = tmp_path / str(abs(hash(extra)))
        d.mkdir()
        (d / "board.toml").write_text(base + "\n" + extra)
        with pytest.raises(ValueError, match=why):
            board_config.profile(d)


def test_a_microphone_names_the_adc_its_board_has(tmp_path):
    """A mic row with an ADC names it, never the ES7210 on a board whose touch
    controller has that address (it answered, and the microphone read zeros),
    nor the speaker codec's where the speaker has another."""
    toml = {b.name: (b / "board.toml").read_text() for b in BOARDS}
    p4, cores3 = toml["guition_jc8012p4a1c"], toml["m5stack_cores3_se"]
    bad = [
        (p4.replace('adc = "es8311"', 'adc = "es7210"'), "the ES7210's address"),
        (p4.replace('[profile.mic]\nadc = "es8311"\n', ""), "needs adc"),
        (cores3.replace('adc = "es7210"', 'adc = "es8311"'), "the speaker's codec"),
        (toml["esp32c3_zero"] + '\n[profile.mic]\nadc = "es7210"\n', "no `mic` row"),
    ]
    for i, (text, why) in enumerate(bad):
        d = tmp_path / str(i)
        d.mkdir()
        (d / "board.toml").write_text(text)
        with pytest.raises(ValueError, match=why):
            board_config.profile(d)


@pytest.mark.skipif(shutil.which("cc") is None, reason="no host C compiler")
def test_every_board_profile_compiles(tmp_path):
    """The generated moy_board.gen.h is C the reader compiles, for every
    board: absent devices read as absent (a unit -1)."""
    for board in BOARDS:
        d = tmp_path / board.name
        d.mkdir()
        (d / "moy_board.gen.h").write_text(board_config.profile_header(board))
        r = subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-fsyntax-only",
                            "-I", str(d), "-I", str(ROOT / "native" / "moy_kernel"),
                            str(ROOT / "native" / "moy_kernel" / "moy_board.c")],
                           capture_output=True, text=True)
        assert r.returncode == 0, (board.name, r.stderr)
    zero = board_config.profile_header(ROOT / "firmware" / "esp32c3_zero")
    assert ".bus = {.port = -1}" in zero and ".speaker = {.i2s = -1}" in zero


def test_every_pin_the_c_looks_up_is_a_row_a_board_has():
    """moy_board_pin(row, pin) with a misspelt name answers -1, a device
    silently absent: every literal pair the C asks for is a board's."""
    known = set()
    for board in BOARDS:
        known |= _rows(board)
    asked = set()
    for path in NATIVE_C:
        for row, pin in re.findall(r'moy_board_pin\("(\w+)",\s*"(\w+)"\)', path.read_text()):
            asked.add((row, pin))
    assert asked, "no lookups found"
    assert not asked - known, sorted(asked - known)


def test_the_part_numbers_are_the_cs():
    """board.toml names a part; the generator writes the C's number for it."""
    drivers = (ROOT / "native" / "moy_input" / "moy_drivers.h").read_text()
    c_kinds = {m.group(1): int(m.group(2))
               for m in re.finditer(r"MOY_TOUCH_(\w+) = (\d+),", drivers)}
    names = {"gt911": "GT911", "gsl3680": "GSL3680", "axs15231": "AXS", "ft6x36": "FT6X36"}
    assert {names[k]: v for k, v in board_config.TOUCH_KINDS.items()} == c_kinds
    board_h = (ROOT / "native" / "moy_kernel" / "moy_board.h").read_text()
    c_codecs = {m.group(1).lower(): int(m.group(2))
                for m in re.finditer(r"MOY_BOARD_CODEC_(\w+) = (\d+),", board_h)}
    assert board_config.CODECS == c_codecs
    c_adcs = {m.group(1).lower(): int(m.group(2))
              for m in re.finditer(r"MOY_BOARD_ADC_(\w+) = (\d+),", board_h)}
    assert board_config.MIC_ADCS == c_adcs
    mic_h = (ROOT / "native" / "moy_audio" / "moy_mic.h").read_text()
    assert "#define MOY_MIC_ES7210_ADDR 0x%02x" % board_config.ES7210_ADDR in mic_h
    bands = re.search(r"#define MOY_BOARD_EDGE_BANDS (\d+)", board_h).group(1)
    assert board_config.EDGE_BANDS == int(bands)


def test_no_moved_value_is_a_define_again():
    """A value the profile carries is not defined in a board's mpconfigboard.h
    nor read as a define by any C: a second copy is the one that drifts, and
    a define is what one image per chip cannot have."""
    found = []
    headers = sorted((ROOT / "firmware").glob("*/boards/*/mpconfigboard.h"))
    for path in headers + NATIVE_C:
        for i, line in enumerate(path.read_text().splitlines(), 1):
            m = MOVED.search(line)
            if m:
                found.append("%s:%d %s" % (path.relative_to(ROOT), i, m.group(0)))
    assert not found, found
