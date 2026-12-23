"""The NES module's table of games, from Nestopia's.

    python3 experiments/retro_go/nes_database.py NstDatabase.xml > database.h

nofrendo looks a ROM up by the CRC of its contents and takes the console, the
mapper and the mirroring from the row it finds, in place of the ROM's header,
which many copies have wrong (nes/rom.c). Retro-Go's own table is Mesen's, a
GPL-3.0 program's, and Retro-Go is GPL-2.0 alone; Nestopia UE's database is
GPL-2.0-or-later, as the program it comes with is. fetch.sh makes nofrendo's
database.h of it.

A row says only what Nestopia's says: a board whose mirroring is soldered has
it, and any other keeps the header's (MIRROR_HEADER, moybyte.patch). A game
whose mapper nofrendo lacks has no row, so its header stands too.
"""

import os
import re
import sys
import xml.etree.ElementTree as ElementTree

HERE = os.path.dirname(os.path.abspath(__file__))
NOFRENDO = os.path.join(HERE, ".src", "retro-core", "components", "nofrendo")
SYSTEMS = {"NES-NTSC": "SYS_NES_NTSC", "NES-PAL": "SYS_NES_PAL", "NES-PAL-A": "SYS_NES_PAL",
           "NES-PAL-B": "SYS_NES_PAL", "Famicom": "SYS_FAMICOM"}

HEAD = """// Made by nes_database.py from Nestopia UE's NstDatabase.xml, GPL-2.0-or-later
// (https://github.com/0ldsk00l/nestopia), in the place of Retro-Go's table.
typedef struct __attribute__((packed))
{
    uint32_t crc;           // of the PRG and CHR ROM, 0 in the last row
    uint8_t system;
    uint8_t mapper;
    uint8_t mirror;         // PPU_MIRROR_*, or the ROM's header's
    uint16_t prg_rom;       // in banks of 8 KB, as the rest
    uint8_t prg_ram;
    int16_t chr_rom;
    int8_t chr_ram;
} db_game_t;

#define MIRROR_HEADER 0xFF

const db_game_t games_database[] =
{
"""


def banks(board, *tags):
    kb = sum(int(e.get("size").rstrip("k")) for t in tags for e in board.findall(t))
    return (kb + 7) // 8


def main():
    with open(os.path.join(NOFRENDO, "mappers", "mappers.h")) as f:
        mappers = {int(n) for n in re.findall(r"mapintf_t map(\d+)_intf", f.read())}
    rows = {}
    for cart in ElementTree.parse(sys.argv[1]).iter("cartridge"):
        board = cart.find("board")
        mapper = int(board.get("mapper") or -1) if board is not None else -1
        if mapper not in mappers or cart.get("system") not in SYSTEMS:
            continue
        pad = board.find("pad")
        mirror = "MIRROR_HEADER"
        if pad is not None and pad.get("h") != pad.get("v"):
            mirror = "PPU_MIRROR_VERT" if pad.get("h") == "1" else "PPU_MIRROR_HORI"
        rows.setdefault(int(cart.get("crc"), 16), "    {0x%s, %s, %d, %s, %d, %d, %d, %d},\n" % (
            cart.get("crc"), SYSTEMS[cart.get("system")], mapper, mirror, banks(board, "prg"),
            banks(board, "wram"), banks(board, "chr"), banks(board, "vram")))
    sys.stdout.write(HEAD + "".join(rows[crc] for crc in sorted(rows)) + "    {0},\n};\n")


if __name__ == "__main__":
    main()
