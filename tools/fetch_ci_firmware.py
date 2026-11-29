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

Listing the bucket takes the `cf` login tools/release_store.py names; the files
are read from os.moybyte.com over HTTPS, eight at once. A board with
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


def fetch_release(store, boards, listed, out_dir):
    """Take the boards' images out of a release. -> {board: source} for each
    board the release holds an image of.

    A release folder is flat, so its files are named `<board>-<image>` and
    `<board>-source.json` (tools/publish_firmware_release.py); this puts the
    per-board layout back, with the board's OTA manifest, `latest-<board>.json`,
    as manifest.json. Both name the build's human VERSION ("0.10",
    "beta 2026-08-20 10:25"), which the site's build picker names its options
    with: the manifest's `label`, and source.json's for a board that
    publishes no manifest (the C3).

    The small files come first, all boards' at once, so the images after
    them are held to the sha256 a manifest names (release_store.fetch_all);
    every file is held to its listed size.
    """
    plans = {}
    for board in boards:
        prefix = board + "-"
        if not [n for n in listed if n.startswith(prefix) and n.endswith(".bin")]:
            continue
        dest = board_dir(out_dir, board)
        files = {}
        for name in sorted(listed):
            if name.startswith(prefix):
                files[name] = os.path.join(dest, name[len(prefix):])
            elif name == "latest-%s.json" % board:
                files[name] = os.path.join(dest, "manifest.json")
        plans[board] = (dest, files)

    paths = {n: p for _d, files in plans.values() for n, p in files.items()}

    def wants(names, sha=None):
        return [(n, paths[n], None, listed[n][0], (sha or {}).get(n)) for n in names]
    missing = release_store.fetch_all(store, wants([n for n in paths if n.endswith(".json")]))
    sha = {}
    for board, (dest, files) in plans.items():
        try:
            with open(os.path.join(dest, "manifest.json"), encoding="utf-8") as f:
                m = json.load(f)
            sha[m["filename"]] = m["sha256"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
    missing += release_store.fetch_all(
        store, wants([n for n in paths if not n.endswith(".json")], sha))
    if missing:
        raise release_store.StoreError("listed and cannot be read: %s" % ", ".join(missing))
    got = {}
    for board, (dest, _files) in plans.items():
        source = {}
        try:
            with open(os.path.join(dest, "source.json"), encoding="utf-8") as f:
                source = json.load(f)
        except (OSError, ValueError):
            source = {}
        files = sorted(n for n in os.listdir(dest) if n.endswith(".bin"))
        print("%-6s %s (%s, %s) -> %s" %
              (board, store.tag, (source.get("commit") or "?")[:8],
               (source.get("built") or "")[:10], ", ".join(files)))
        got[board] = source or {"board": board}
    return got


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
        got = fetch_release(store, boards, listed, out)
        for board in boards:
            if board not in got:
                print("%-6s nothing published" % board)
        found = len(got)
    except release_store.StoreError as exc:
        print("!! %s" % exc, file=sys.stderr)
        return 1
    print("-> %s (%d/%d board%s)" %
          (out, found, len(boards), "" if len(boards) == 1 else "s"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
