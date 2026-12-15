#!/usr/bin/env python3
"""An image's LAYOUT: what it needs of the flash that an OTA cannot carry.

An OTA writes an app slot and nothing else, so an image built for another
partition table (a slot resized, the store moved) cannot go on over the air:
it installs by cable, and the store starts fresh (owner, 2026-12-04, #354).
Nor can an image whose board declares a code area (board.toml's `[store]
code_floor_kib`, or a `code` row in its table) go onto a store made without
one, which only a new store has (native/moy_store/code_area.md; owner,
2026-12-08). The layout id is the
first 8 bytes of the SHA-256 over the table's entries (the 32-byte rows that
open with the magic 0x50AA, up to the first that does not) and then, for an
area, AREA_ROW, as 16 lowercase hex. native/moy_net/moy_ota.c's
moy_ota_layout_of is the same arithmetic over the table the board runs and
whether its store has an area, and moy_ota_needs compares the two;
tests/test_ota_layout.py holds them equal.

    tools/ota_layout.py stamp TABLE.bin OTA_BUILD.json --board-dir DIR

writes the build's id into its OTA stamp (`layout`), which the publisher and
the LAN mirror carry into the manifest (tools/publish_firmware_release.py,
tools/gen_ota_manifest.py).
"""

import argparse
import hashlib
import json
import sys

ROW = 32
MAGIC = b"\xaa\x50"
AREA_ROW = b"moybyte code area".ljust(ROW, b"\0")     # moy_ota.h's MOY_OTA_AREA_ROW


def layout_of(table, area=False):
    """The id of a partition table's bytes, with a code area or without, or
    None when it has no entry."""
    h = hashlib.sha256()
    at = 0
    while at + ROW <= len(table) and table[at:at + 2] == MAGIC:
        h.update(table[at:at + ROW])
        at += ROW
    if area:
        h.update(AREA_ROW)
    return h.hexdigest()[:16] if at else None


def stamp(table_path, stamp_path, area=False):
    """Add the table's id to the OTA stamp as `layout`; the id."""
    with open(table_path, "rb") as f:
        layout = layout_of(f.read(), area)
    if layout is None:
        raise SystemExit("%s: no partition entries" % table_path)
    with open(stamp_path, encoding="utf-8") as f:
        doc = json.load(f)
    doc["layout"] = layout
    with open(stamp_path, "w", encoding="utf-8") as f:
        json.dump(doc, f)
        f.write("\n")
    return layout


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("stamp", help="write a table's layout id into an OTA stamp")
    st.add_argument("table", help="the build's partition-table.bin")
    st.add_argument("stamp", help="the build's ota_build.json")
    st.add_argument("--board-dir", help="the board's firmware dir: a code area where "
                    "its board.toml declares [store] code_floor_kib or its table a code row")
    args = ap.parse_args(argv)
    area = False
    if args.board_dir:
        import board_config
        area = board_config.code_area(args.board_dir)
    print("OTA layout: %s%s" % (stamp(args.table, args.stamp, area),
                                " (a code area)" if area else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
