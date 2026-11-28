#!/usr/bin/env python3
"""Pull the current firmware images down for the site's web flasher.

The website flashes a board from the browser (Web Serial), and the images it
writes are baked into the site, beside the page: every image the flasher
offers is a file of the site's own folder.

They come from the releases (tools/release_store.py: the R2 bucket that
os.moybyte.com serves under /releases/), where tools/publish_firmware_release.py
publishes them: `firmware-latest` (the default), `firmware-beta`, or any other
folder of the bucket. The output is the tree site/build.py reads:

    dist/ci-firmware/<variant>/
      tdeck/moybyte_tdeck_install.bin          <- the install (tools/store_image.py)
      tdeck/source.json                        <- commit, branch, date, label
      tdeck/manifest.json                      <- the OTA manifest (its version)
      p4/moybyte_p4_install.bin
      p4/source.json

Boards are resolved independently: a publish replaces only the boards it
built, so the boards' images are often from different commits, and each card
on the site states its own.

    python3 tools/fetch_ci_firmware.py                  # every board
    python3 tools/fetch_ci_firmware.py --board p4       # just one
    python3 tools/fetch_ci_firmware.py --release firmware-beta --out /tmp/fw
    python3 tools/fetch_ci_firmware.py --r2-local DIR   # wrangler's local bucket

Reading the bucket takes the logins tools/release_store.py names. A board with
no image is NOT an error -- "nothing published for this board yet" is an
ordinary outcome the site renders as such.
"""

import argparse
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import release_store  # noqa: E402

# The CI matrix's row names, which are also the board.toml `[board] ota` ids and
# the `latest-<board>.json` a device asks for -- one string, four places
# (tests/test_site_flash.py pins the agreement). Must match site/build.py's
# BOARDS ids: this tuple decides what gets pulled, that table decides what the
# page can flash, and a board in one and not the other is a card with no image
# or an image no card offers.
BOARDS = ("tdeck", "p4", "guition_p4", "elecrow_p4", "guition_s3", "cores3",
          "xiao_zero", "c3_zero")
RELEASE_TAG = "firmware-latest"


def board_dir(out_dir, board):
    """A clean folder for one board (never a mix of two sources)."""
    dest = os.path.join(out_dir, board)
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    return dest


def fetch_release(store, board, listed, out_dir):
    """Take one board's images out of a release. -> source or None.

    A release folder is flat, so its files are named `<board>-<image>` and
    `<board>-source.json` (tools/publish_firmware_release.py); this puts the
    per-board layout back, with the board's OTA manifest, `latest-<board>.json`,
    as manifest.json. Both name the build's human VERSION ("0.10",
    "beta 2026-08-20 10:25"), which the site's build picker names its options
    with: the manifest's `label`, and source.json's for a board that
    publishes no manifest (the C3).
    """
    prefix = board + "-"
    if not [n for n in listed if n.startswith(prefix) and n.endswith(".bin")]:
        return None
    dest = board_dir(out_dir, board)
    source = {}
    for name in sorted(listed):
        if name.startswith(prefix):
            plain = name[len(prefix):]
        elif name == "latest-%s.json" % board:
            plain = "manifest.json"
        else:
            continue
        path = os.path.join(dest, plain)
        if not store.download(name, path):
            raise release_store.StoreError("%s is listed and cannot be read" % name)
        if plain == "source.json":
            try:
                with open(path, encoding="utf-8") as f:
                    source = json.load(f)
            except ValueError:
                source = {}
    files = sorted(n for n in os.listdir(dest) if n.endswith(".bin"))
    print("%-6s %s (%s, %s) -> %s" %
          (board, store.tag, (source.get("commit") or "?")[:8],
           (source.get("built") or "")[:10], ", ".join(files)))
    return source or {"board": board}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=os.path.join(ROOT, "dist", "ci-firmware"),
                    help="where to put the per-board folders")
    ap.add_argument("--board", action="append", choices=BOARDS,
                    help="only this board (repeatable); default: all")
    ap.add_argument("--release", default=RELEASE_TAG, metavar="TAG",
                    help="which release to read (default: %s). `firmware-beta` "
                         "is the dev channel." % RELEASE_TAG)
    ap.add_argument("--r2-local", metavar="DIR",
                    help="read wrangler's local bucket in DIR")
    args = ap.parse_args()

    boards = args.board or list(BOARDS)
    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    store = release_store.Release(args.release, args.r2_local)
    found = 0
    try:
        listed = store.listing()
        if not listed:
            print("nothing in the `%s` release" % args.release)
        for board in boards:
            if fetch_release(store, board, listed, out) is None:
                print("%-6s nothing published" % board)
            else:
                found += 1
    except release_store.StoreError as exc:
        print("!! %s" % exc, file=sys.stderr)
        return 1
    print("-> %s (%d/%d board%s)" %
          (out, found, len(boards), "" if len(boards) == 1 else "s"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
