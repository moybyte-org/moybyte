#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Moy Home into a checkout of moybyte-org/carts, which lists and publishes it.

    python3 tools/ship_moyhome.py ../carts            # copy, and stamp what was copied
    python3 tools/ship_moyhome.py ../carts --check    # what differs; exit 1 if anything does

The app is written here, in tests/fixtures/apps/moyhome.moy, beside its tests.
carts/moyhome there is that folder with three files of its own (KEPT). A version
its beta.json or index.json lists is out: other files need another version.
The stamp, tests/fixtures/apps/moyhome_shipped.json, is what
tests/test_moyhome_shipped.py holds the app to. Nothing is committed, built,
signed or published."""

import argparse
import hashlib
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "tests", "fixtures", "apps", "moyhome.moy")
STAMP = os.path.join(ROOT, "tests", "fixtures", "apps", "moyhome_shipped.json")
KEPT = ("cart.json", "LICENSE.txt", "README.md")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def sums(folder):
    out = {}
    for name in sorted(os.listdir(folder)):
        if name not in KEPT:
            with open(os.path.join(folder, name), "rb") as f:
                out[name] = hashlib.sha256(f.read()).hexdigest()
    return out


def stamp_of(app):
    return {"version": load(os.path.join(app, "manifest.json"))["version"], "files": sums(app)}


def differs(a, b):
    """The names whose sums differ between two folders'."""
    return sorted(n for n in set(a) | set(b) if a.get(n) != b.get(n))


def listed(carts):
    """{version: {file: sha256}} of the app's versions the checkout lists."""
    out = {}
    for name in ("index.json", "beta.json"):
        path = os.path.join(carts, name)
        index = load(path) if os.path.isfile(path) else {}
        for c in index.get("carts", []) + index.get("newer", []):
            if c["id"] == "moyhome":
                out[c["version"]] = {n: r["sha256"] for a in c["assets"] for n, r in a.get("files", {}).items()
                                     if n not in KEPT and not n.endswith(".luac")}
    return out


def ship(carts, app=APP, stamp=STAMP):
    """The app copied into `carts`, and stamped. SystemExit where its version is out with other files."""
    now, there = stamp_of(app), os.path.join(carts, "carts", "moyhome")
    out = listed(carts)
    if out and max(out) > now["version"]:
        raise SystemExit("version %d is listed, and this is %d" % (max(out), now["version"]))
    if now["version"] in out and differs(out[now["version"]], now["files"]):
        raise SystemExit("version %d is listed with other files (%s): give the manifest another version"
                         % (now["version"], ", ".join(differs(out[now["version"]], now["files"]))))
    for name in set(os.listdir(there)) - set(KEPT) - set(now["files"]):
        os.remove(os.path.join(there, name))
    for name in now["files"]:
        shutil.copyfile(os.path.join(app, name), os.path.join(there, name))
    path = os.path.join(there, "cart.json")
    cart = dict(load(path), version=now["version"], release="moyhome-v%d" % now["version"])
    for at, what in ((path, cart), (stamp, now)):
        with open(at, "w", encoding="utf-8") as f:
            f.write(json.dumps(what, indent=2) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("carts", help="a checkout of moybyte-org/carts")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if not a.check:
        ship(a.carts)
    there = os.path.join(a.carts, "carts", "moyhome")
    off = differs(sums(there), sums(APP))
    if load(os.path.join(there, "cart.json"))["version"] != stamp_of(APP)["version"]:
        off.append("cart.json")
    print("differ: " + ", ".join(off) if off else "Moy Home %d: the same there and here" % stamp_of(APP)["version"])
    return 1 if off else 0


if __name__ == "__main__":
    sys.exit(main())
