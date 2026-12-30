#!/usr/bin/env python3
"""List carts of moybyte-org/carts for beta consoles alone.

    tools/beta_shelf.py CARTS                 say what each board's index gains and loses
    tools/beta_shelf.py CARTS --publish       ...sign the indexes and upload them

CARTS is a checkout of the carts repository. A cart whose cart.json says
`"channel": "beta"` is in its beta.json and not in its index.json
(scripts/make_index.py there), so the shelf every console reads does not list
it. This puts beta.json's entries into the beta release's own index of every
board (`firmware-beta/carts-<board>.json`, which a beta console reads beside
the shelf) and takes out the ones beta.json no longer has. Every other entry
stays byte for byte, and an index that would not is refused, as is one whose
signature does not verify.

The files go beside the index, each named by its digest: the zip
scripts/build.py left in CARTS/build/dist/<id>/, the cover and the licence.
A board with no screen gets no entry, nor does one whose chip the entry's
`chips` leaves out.

--publish needs $MOYBYTE_OTA_SIGNING_KEY and the bucket's logins
(tools/release_store.py). A console reads the site's copy of the index
(cart_index.RELEASE_MIRROR), which the next site deploy makes; a beta publish
keeps the entries (web_pack.index_doc). When the cart goes to everyone, its
`channel` line goes, this runs again, and then the shelf is published.
"""

import argparse
import hashlib
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board_config  # noqa: E402
import ota_sign  # noqa: E402
import release_store  # noqa: E402
import web_pack  # noqa: E402
from runtime.carts import cart_index  # noqa: E402

TAG = "firmware-beta"
# What an entry says of the carts repository's own files and build, which no
# console reads.
REPO_ONLY = ("source", "release", "source_asset", "build")


class ShelfError(Exception):
    pass


def _file(path, ref, name, out):
    """`ref` with the file at `path` as its url: copied into `out` as `name`
    with its digest, held to the ref's size and sha256."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as exc:
        raise ShelfError("%s: %s" % (path, exc.strerror))
    if len(data) != ref["size"] or hashlib.sha256(data).hexdigest() != ref["sha256"]:
        raise ShelfError("%s is not the file beta.json names" % path)
    name = name % ref["sha256"][:web_pack.ID_HEX]
    with open(os.path.join(out, name), "wb") as f:
        f.write(data)
    ref = dict(ref, url=name)
    ref.pop("mirror", None)
    return ref


def shelf(carts, out):
    """beta.json's entries as a release's index lists them, their files
    written into `out`. [] when the checkout has no beta.json."""
    path = os.path.join(carts, "beta.json")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        listed = json.load(f)["carts"]
    entries = []
    for c in listed:
        cid = c["id"]
        why = cart_index.check_cart(c)
        if why is not None or c.get("external") or len(c["assets"]) != 1:
            raise ShelfError("%s: %s" % (cid, why or "one zip and no external file is all this lists"))
        files = c["assets"][0]["files"]
        bare = [fn for fn in files if fn.endswith(".lua") and fn + "c" not in files]
        if c["runtime"] == "lua" and bare:
            raise ShelfError("%s: no signed chunk of %s (scripts/build.py makes them)"
                             % (cid, ", ".join(sorted(bare))))
        e = {k: v for k, v in c.items() if k not in REPO_ONLY}
        asset = c["assets"][0]
        e["assets"] = [_file(os.path.join(carts, "build", "dist", cid, asset["name"]), asset,
                             cid + "-%s.zip", out)]
        for key, name in (("licence", cid + "-%s.txt"), ("cover", cid + "-%s.png")):
            if key in c:
                e[key] = _file(os.path.join(carts, *c[key]["url"].split("/")), c[key], name, out)
        entries.append(e)
    return entries


def for_board(entries, board):
    """The entries `board` (board.toml's `[board]`) can run."""
    if board.get("tier") not in ("desktop", "handheld"):
        return []
    return [e for e in entries if not e.get("chips") or board["chip"] in e["chips"]]


def with_shelf(data, entries):
    """The unsigned index `data` with `entries` as its shelf entries, after
    its official carts. Every other entry keeps its bytes."""
    body = ota_sign.index_unsigned(data).rstrip() + b"\n"
    doc = json.loads(body)
    if web_pack.index_bytes(doc) != body:
        raise ShelfError("not an index tools/web_pack.py wrote")
    gone = web_pack.shelf_entries(body)
    kept = [c for c in doc["carts"] if c not in gone]
    at = sum(1 for c in kept if c.get("runtime") != web_pack.CART_RUNTIME)
    doc["carts"] = kept[:at] + [web_pack._led(e) for e in entries] + kept[at:]
    new = web_pack.index_bytes(doc)
    if len(new) + 1024 > web_pack.INDEX_LIMIT:
        raise ShelfError("%d bytes with them, and a console reads %d"
                         % (len(new), web_pack.INDEX_LIMIT))
    return new


def _said(data):
    return {c["id"]: "%s version %s" % (c["name"], c["version"])
            for c in web_pack.shelf_entries(data)}


def run(carts, store, publish=False, key=None, boards=None, log=print):
    """Each board's index brought to beta.json, and uploaded when `publish`.
    Returns the names uploaded, or that would be."""
    if publish and not key:
        raise ShelfError("$%s is not set, and a console reads no unsigned entry as reviewed"
                         % ota_sign.ENV_KEY)
    boards = boards or {ota: board_config.load(d)["board"]
                        for ota, d in web_pack.boards().items()}
    with tempfile.TemporaryDirectory(prefix="moy-beta-shelf-") as tmp:
        entries = shelf(carts, tmp)
        files, indexes = sorted(os.listdir(tmp)), []
        for ota in sorted(boards):
            name = web_pack.INDEX_NAME % ota
            old = store.read(name)
            if old is None:
                log("%-11s has no index on %s" % (ota, store.tag))
                continue
            if not cart_index.check_signature(old, release_store.url(store.tag, name)):
                raise ShelfError("%s: not signed" % name)
            new = with_shelf(old, for_board(entries, boards[ota]))
            if new == ota_sign.index_unsigned(old).rstrip() + b"\n":
                log("%-11s stays as it is" % ota)
                continue
            was, now = _said(old), _said(new)
            for cid in sorted(set(was) | set(now)):
                log("%-11s %s" % (ota, "+ " + now[cid] if cid not in was else
                                  "- " + was[cid] if cid not in now else
                                  "%s -> %s" % (was[cid], now[cid])))
            with open(os.path.join(tmp, name), "wb") as f:
                f.write(ota_sign.sign_index(new, key) if key else new)
            indexes.append(name)
        names = files + indexes if indexes else []
        if not publish:
            log("nothing uploaded; --publish would upload: %s" % (", ".join(names) or "nothing"))
        elif names:
            store.put([os.path.join(tmp, n) for n in names])
            log("uploaded to %s: %s" % (store.tag, ", ".join(names)))
        return names


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("carts", help="a checkout of the carts repository")
    ap.add_argument("--publish", action="store_true", help="sign and upload")
    ap.add_argument("--r2-local", metavar="DIR", help="wrangler's local bucket in DIR")
    args = ap.parse_args(argv)
    try:
        run(args.carts, release_store.Release(TAG, args.r2_local), args.publish,
            ota_sign.read_key() if args.publish else None)
    except (ShelfError, release_store.StoreError, cart_index.InstallError) as exc:
        print("beta_shelf: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
