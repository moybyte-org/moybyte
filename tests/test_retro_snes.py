"""Which Super Nintendo cartridges Retro plays, by the ROM's header
(experiments/retro_go/port/snes_chip.h): the library asks before it opens one."""

import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = os.path.join(ROOT, "experiments", "retro_go", "port")

MAIN = r"""
#include <stdio.h>
#include <string.h>
#include "snes_chip.h"
int32_t moy_cart_read(const char *name, int32_t len, int32_t off, void *buf, int32_t cap) {
    (void)len;
    FILE *f = fopen(name, "rb");
    fseek(f, 0, SEEK_END);
    int32_t size = (int32_t)ftell(f), n = 0;
    if (cap) { fseek(f, off, SEEK_SET); n = off < size ? (int32_t)fread(buf, 1, (size_t)cap, f) : 0; }
    fclose(f);
    return cap ? n : size;
}
int main(int argc, char **argv) {
    for (int i = 1; i < argc; i++) { const char *why = snes_unplayed(argv[i]); puts(why ? why : "plays"); }
    return 0;
}
"""


def _rom(path, chips, at=0x7FB0, mode=0x20, rom=9, ram=0, maker=1, sub=0, copier=False):
    b = bytearray(0x10000)
    b[at + 0x0F] = sub
    b[at + 0x25:at + 0x29] = bytes((mode, chips, rom, ram))
    b[at + 0x2A] = maker
    b[at + 0x2C:at + 0x30] = bytes((0x34, 0x12, 0xCB, 0xED))
    path.write_bytes(bytes(512 * copier) + bytes(b))
    return str(path)


@pytest.mark.skipif(not shutil.which("cc"), reason="no C compiler")
def test_the_library_knows_a_chip_it_cannot_play_from_the_header(tmp_path):
    (tmp_path / "t.c").write_text(MAIN)
    exe = str(tmp_path / "t")
    subprocess.run(["cc", "-Wall", "-Werror", "-I", PORT, "-I", os.path.join(ROOT, "sdk", "include"),
                    "-o", exe, str(tmp_path / "t.c")], check=True)
    slow = {"fx": "Super FX", "sa1": "SA-1", "copied": "SA-1", "high": "SA-1"}
    roms = {
        "plain": _rom(tmp_path / "plain", 0x02),
        "dsp1": _rom(tmp_path / "dsp1", 0x03),
        "cx4": _rom(tmp_path / "cx4", 0xF3, sub=0x10),
        "sdd1": _rom(tmp_path / "sdd1", 0x43),
        "fx": _rom(tmp_path / "fx", 0x15),
        "sa1": _rom(tmp_path / "sa1", 0x35),
        "copied": _rom(tmp_path / "copied", 0x35, copier=True),
        "high": _rom(tmp_path / "high", 0x35, at=0xFFB0, mode=0x21),
        "dsp4": _rom(tmp_path / "dsp4", 0x03, rom=0x0A, maker=0x33),
        "clock": _rom(tmp_path / "clock", 0x55),
    }
    out = subprocess.run([exe, *roms.values()], check=True, capture_output=True, text=True).stdout.splitlines()
    said = dict(zip(roms, out))
    assert [k for k, v in said.items() if v == "plays"] == ["plain", "dsp1", "cx4", "sdd1"]
    for name, chip in slow.items():
        assert chip in said[name] and "faster console" in said[name]
    assert "does not play" in said["dsp4"] and "does not play" in said["clock"]
    assert all(len(v) <= 39 for v in out)
