"""Retro's Game Boy draws a palette written while a line is drawn from the dot
the console has come to (experiments/retro_go/moybyte.patch, gnuboy's
gb_lcd_bgp_change). A cartridge written here turns the background black and
white again in the middle of every line, and gnuboy is built with no console
(tests/retro_gb_harness.c); skipped where fetch.sh has not fetched it."""

import glob
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GNUBOY = os.path.join(ROOT, "experiments", "retro_go", ".src", "retro-core", "components", "gnuboy")
FRAMES = 20


def cartridge(pause):
    """Waits for each line's transfer by the video chip's status, then writes
    the palette all black, and all white `pause` nops later."""
    code = [0xF3, 0x31, 0xFE, 0xFF]                 # di; ld sp,$FFFE
    code += [0xAF, 0xE0, 0x47, 0xE0, 0x42, 0xE0, 0x43]      # xor a: BGP, SCY, SCX
    code += [0x06, 0xFF, 0x0E, 0x47]                # ld b,$FF; ld c,$47 (BGP)
    line = len(code)
    code += [0xF0, 0x41, 0xE6, 0x03, 0x20, 0xFA]    # ldh a,(STAT); and 3; jr nz back: the line's end
    code += [0xF0, 0x41, 0xE6, 0x03, 0xFE, 0x03, 0x20, 0xF8]        # and 3; cp 3; jr nz back: the transfer
    code += [0x00] * 4 + [0x78, 0xE2]               # ld a,b; ld (c),a
    code += [0x00] * pause + [0xAF, 0xE2]           # xor a; ld (c),a
    code += [0xC3, (0x150 + line) & 0xFF, (0x150 + line) >> 8]
    rom = bytearray(0x8000)
    rom[0x100:0x104] = bytes([0x00, 0xC3, 0x50, 0x01])
    rom[0x134:0x138] = b"LINE"
    rom[0x14D] = -sum(b + 1 for b in rom[0x134:0x14D]) & 0xFF
    rom[0x150:0x150 + len(code)] = bytes(code)
    return bytes(rom)


@pytest.fixture(scope="module")
def play(tmp_path_factory):
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler (tried $CC, cc, gcc)")
    if not os.path.isdir(GNUBOY):
        pytest.skip("experiments/retro_go/fetch.sh has not fetched gnuboy")
    folder = tmp_path_factory.mktemp("gb")
    exe = str(folder / "gb")
    subprocess.run([cc, "-O1", "-w", "-I", GNUBOY, os.path.join(ROOT, "tests", "retro_gb_harness.c")]
                   + sorted(glob.glob(os.path.join(GNUBOY, "*.c"))) + ["-o", exe, "-lm"], check=True)

    def run(rom):
        """Every frame's lines, each a list of 160 pixels."""
        path = folder / "line.gb"
        path.write_bytes(rom)
        raw = folder / "line.raw"
        subprocess.run([exe, str(path), str(FRAMES), str(raw)], check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        px = memoryview(raw.read_bytes()).cast("H")
        assert len(px) == FRAMES * 144 * 160
        return [[px[(f * 144 + y) * 160:(f * 144 + y + 1) * 160].tolist() for y in range(144)]
                for f in range(FRAMES)]
    return run


@pytest.mark.parametrize("pause", (4, 10))
def test_a_palette_written_in_a_line_colours_from_there(play, pause):
    frames = play(cartridge(pause))
    white = frames[-1][5][0]
    for picture in frames[-5:]:
        for y in range(2, 143):
            line = picture[y]
            dark = [x for x, p in enumerate(line) if p != white]
            assert dark, "line %d has no black in it" % y
            # A bar: its left edge as far in as the ten cycles a look at the
            # status takes and the twelve to the write put it, and as wide as
            # the pause: 4 dots a cycle.
            assert dark == list(range(dark[0], dark[-1] + 1))
            assert 28 <= dark[0] <= 84
            assert len(dark) == 4 * (pause + 3)
