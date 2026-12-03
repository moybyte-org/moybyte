#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   manifest_name      a board's OTA manifest's asset name
#   stage              copy each board's images into the release's folder
#   read_stamp         the version and digest a board's build stamped
#   refuse_dev         a dev build's image is no release's
#   refuse_commit      an image built from another commit, or with changes on top
#   asset_url          where os.moybyte.com serves a release's file
#   stage_ota_all      every board's manifest, add-on cart and carts index
#   run_modules        the native modules each chip's board build made, by cart
#   cable_manifest     a one-slot board's manifest: its channel's latest, no payload
#   stage_addon_only   a one-slot board's add-on cart, index and cable manifest
#   addon_keep         which earlier add-on entries a channel's index keeps
#   stage_ota          one board's signed manifest, add-on and carts index
#   stage_c6           a P4 manifest's C6 block and its image
#   prune_carts        delete the official carts' assets no index names, and the beta's old add-ons
#   existing_source    the manifest already published for a board
#   notes              the release notes
#   main               the publish: stage, upload, prune
"""Publish this build's firmware images to a rolling per-CHANNEL release.

A release is a folder of the R2 bucket `moybyte-releases`, which
os.moybyte.com serves at https://os.moybyte.com/releases/<folder>/<file>
(tools/release_store.py, functions/releases/[[path]].js): where every
image's updater looks, where the site's flasher takes its images from, and
durable, which a build's own output is not.

TWO releases, one per branch/channel, and they never mix (the `release` skill,
.claude/skills/release/SKILL.md):

    master -> `firmware-latest`   stable: the site's flasher + the stable OTA
    dev    -> `firmware-beta`     beta:   the unstable OTA channel, by
                                          each deploy of /dev/ (tools/deploy_dev.py)

The release is ROLLING and per-board: each board's file is replaced when that
board is rebuilt, so the T-Deck and P4 images can be from different commits,
and each image carries its own provenance beside it:

    firmware-latest/
      tdeck-moybyte_tdeck_install.bin  <- the website's install: the image,
                                          then a store holding the browser
                                          console (tools/store_image.py)
      tdeck-source.json          <- commit, run, date, label for THAT image
      p4-moybyte_p4_install.bin
      p4-source.json
      c3_zero-moybyte_c3_zero.bin  <- the C3's update: its app, carts kept
      tdeck-moybyte_tdeck_app.bin  <- the OTA payload (app slot, not 0x0)
      latest-tdeck.json            <- the OTA manifest pointing at it
      moybyte_web-<digest>.moy.zip <- the browser console add-on cart an image
                                      names, kept while an index names it or,
                                      on the beta, for pack_store.DEV_DAYS
      moybyte.<cart>-<hex>.zip     <- each official cart (a seed cart but a
                                      test fixture; a compiled one with the
                                      native module each chip's board build
                                      of this run made), and
      moybyte.<cart>-<hex>.png        its cover: one asset for every board,
                                      kept while an index references it
      carts-tdeck.json             <- the index listing this build's official
      moybyte_web-licence.md          carts and the board's add-ons, newest
                                      first: the beta's of the pack store's
                                      days (addon_keep), as many as
                                      web_pack.INDEX_BUDGET holds
      notes.md                     <- what each board's image is, for people

The `<board>-` prefix is how a flat release folder keeps the per-board layout
that tools/fetch_ci_firmware.py rebuilds on the way back down; board ids
therefore must not contain a dash.

Which images each board publishes is NOT decided here: they are read out of
site/build.py's BOARDS table (`downloads`), the same table the page's flasher
writes from, so there is one list of "the image we flash" and not two.

    tools/publish_firmware_release.py --artifacts artifacts --channel stable
    tools/publish_firmware_release.py ... --r2-local DIR    wrangler's local bucket

`artifacts` holds a folder per board, `moybyte-firmware-<board>/`, as
tools/release_publish.py collects it from the board builds. Writing the
bucket takes the logins tools/release_store.py names. Boards absent from the
artifacts folder are left untouched on the release -- a one-board publish
must not delete another board's image.
"""

import argparse
import datetime
import html
import importlib.util
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ota_sign  # noqa: E402
import pack_store  # noqa: E402
import release_store  # noqa: E402
import web_pack  # noqa: E402
from gen_ota_manifest import build_manifest, read_firmware_version  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = "firmware-latest"
BASE = release_store.BASE        # where a manifest names its files: main's --base

# channel -> the release it rolls, and the branch that produces it. The channel
# ids are the device's (moy_ota.FIRMWARE_CHANNEL, Settings -> CHANNEL): kept as
# stable/unstable rather than renamed to master/dev because they are baked into
# shipped images and persisted settings on boards already in the world.
CHANNELS = {
    "stable": {
        "tag": TAG,
        "branch": "master",
        "blurb": "the tested branch — this is what the site's flasher writes",
    },
    "unstable": {
        "tag": "firmware-beta",
        "branch": "dev",
        "blurb": "**untested** builds off `dev`, published with each "
                 "deploy of the dev site — "
                 "opt in from Settings → CHANNEL, and note the bootloader "
                 "rolls a bad image back on its own",
    },
}

# The OTA payload is NOT the image the site flashes. The flasher writes a whole
# chip at 0x0 (0x2000 on the P4); an OTA writes the APP into the inactive slot,
# so the manifest points at the app image, which each board names differently.
#
# PER BOARD, and strictly so: an app image is Xtensa on the T-Deck and RISC-V on
# the P4, so a board given the other one writes a well-formed image that cannot
# boot. Hence a manifest per (channel, board) rather than one per channel --
# moy_ota.default_manifest_url builds the same name from the board stamped into
# the running image.
# The KEY is the board's `[board] ota` id -- the string stamped into the image
# by build.sh, named by the CI matrix row, and asked for by the device as
# `latest-<board>.json`. It is not the board's short name and not its directory.
OTA_IMAGES = {
    "tdeck": "moybyte_tdeck_app.bin",
    "p4": "moybyte_p4_app.bin",
    "guition_s3": "moybyte_guition_s3_app.bin",
    # The Zero (#41), OTA-wired 2026-08-29 and given its flasher card the same
    # day, so it publishes both halves like every other board.
    "xiao_zero": "moybyte_zero_app.bin",
    # The Guition P4 (2026-09-06): OTA-shaped from its first flash like the
    # Waveshare.
    "guition_p4": "moybyte_guition_p4_app.bin",
    "elecrow_p4": "moybyte_elecrow_p4_app.bin",
    "cores3": "moybyte_cores3_app.bin",
}
# Boards whose partition table has ONE app slot, so no OTA payload can install
# on them: their build is no miss in OTA_IMAGES, and the release publishes
# their browser console add-on and its index, which a cable flash installs
# from (tools/board_flash.py), and a CABLE manifest: the signed version,
# channel and label of the channel's latest image with no payload
# (cable_manifest), which the board's update check compares its own with and
# whose install page it names. The C3 Zero (its board.toml).
NO_OTA = {"c3_zero": "moybyte_c3_zero_app.bin"}
OTA_STAMP = "ota_build.json"     # build.sh's baked identity, carried in the artifact


def manifest_name(board):
    return "latest-%s.json" % board

NOTES_HEAD = """\
The current **{channel}** firmware for each board, built from `{branch}` and
published by `tools/publish_firmware_release.py` — {blurb}.

"""

NOTES_TAIL = """
Each board's image is replaced independently, when that board is rebuilt, so the
two can come from different commits — `<board>-source.json` beside each image
records which.

Flash it from the site, which installs a board fresh (its internal store
erased, an SD card not touched), or over a cable, which keeps the store:

{cable}
"""

NOTES_OTA = """
### Over the air

`latest-<board>.json` is this channel's OTA manifest for that board, beside the
app image it describes and the browser console add-on cart that image names
(`moybyte_web-<digest>.moy.zip`, listed by `carts-<board>.json` with the
earlier ones, so an earlier image still finds its own) — the device's Settings → UPDATE ONLINE reads them
directly, so no host of your own is needed. One per board on purpose: an OTA
payload is an app-partition image, so the T-Deck's is Xtensa and the P4's is
RISC-V, and the board is inside the signature.

"""


def label(board):
    """A board's name as MARKDOWN. site/build.py's labels are HTML source --
    `3.5&Prime;`, `&mdash;` -- because their home is a web page, and release
    notes are rendered as Markdown, where an entity is just the literal text.
    Every release before 2026-08-30 named the Guition `3.5&Prime;`."""
    return html.unescape(board["label"])


def row_name(board):
    return label(board) + (" (beta)" if board.get("beta") else "")


def cable_block(boards):
    """The `make firmware-flash-*` lines, DERIVED from the same BOARDS table the
    row list above comes from.

    Hand-written until 2026-08-30, and it had drifted the way a hand-written
    copy of a growing list always does: it named the T-Deck and the P4 while
    four boards were being published, so every release told a Guition or a Zero
    owner there was no cable command for their board. The `cli` field is
    already the browser flasher's counterpart -- there was never a second list
    to keep, only a second COPY.
    """
    width = max(len(b["cli"]) for b in boards)
    lines = ["%-*s  # %s" % (width, b["cli"], label(b)) for b in boards]
    return "```\n" + "\n".join(lines) + "\n```"


def _site():
    path = os.path.join(ROOT, "site", "build.py")
    spec = importlib.util.spec_from_file_location("_moy_site_build", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def boards_table():
    """site/build.py's BOARDS -- the one list of what we flash per board."""
    return _site().BOARDS


def site_downloads(board):
    """site/build.py's downloads of `board`: [(kind, file name)], the
    install (tools/store_image.py, which CI's build writes) first."""
    return _site().downloads(board)


def _git(*args):
    p = subprocess.run(("git",) + args, cwd=ROOT, capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else ""


def stage(boards, artifacts, workdir):
    """Copy each built board's image + a provenance sidecar into workdir."""
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    staged = []
    for board in boards:
        assert "-" not in board["id"], "board ids carry the asset prefix"
        folder = os.path.join(artifacts, "moybyte-firmware-%s" % board["id"])
        names = [n for _kind, n in site_downloads(board)
                 if os.path.exists(os.path.join(folder, n))]
        if not names:
            print("%-6s not in this run's artifacts -- leaving the release's "
                  "copy alone" % board["id"])
            continue
        name = names[0]
        for n in names:
            shutil.copyfile(os.path.join(folder, n),
                            os.path.join(workdir, "%s-%s" % (board["id"], n)))
        source = {
            "board": board["id"],
            "image": name,
            "commit": os.environ.get("GITHUB_SHA") or _git("rev-parse", "HEAD"),
            "branch": (os.environ.get("GITHUB_REF_NAME")
                       or _git("rev-parse", "--abbrev-ref", "HEAD")),
            "built": now.isoformat().replace("+00:00", "Z"),
        }
        # The build's human name ("0.21", "beta 2026-11-28 10:25"), which a
        # board with no OTA manifest (the C3) has nowhere else to carry.
        label = read_stamp(artifacts, board["id"]).get("label")
        if label:
            source["label"] = label
        with open(os.path.join(workdir, "%s-source.json" % board["id"]),
                  "w", encoding="utf-8") as f:
            json.dump(source, f, indent=2, sort_keys=True)
            f.write("\n")
        staged.append((board, name, source))
        print("%-6s staged %s" % (board["id"], name))
    return staged


def read_stamp(artifacts, board_id):
    """build.sh's `ota_build.json` for this run's image: {channel, version, label}.

    The image's identity is a BUILD-time fact (a beta's version is the build's
    epoch), so it travels with the artifact. Re-deriving it here would let the
    manifest advertise a version the image does not carry -- and a manifest
    whose version is higher than the image it installs offers that same install
    forever."""
    path = os.path.join(artifacts, "moybyte-firmware-%s" % board_id, OTA_STAMP)
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def refuse_dev(stamp, board):
    """A PageError when `stamp` (read_stamp's) is a dev build's: built with
    no channel chosen, its own index is the dev channel's
    (moy_ota.FIRMWARE_DEV), so a release that published it would list
    neither its official carts nor its add-on to it."""
    if stamp.get("dev") is True:
        raise web_pack.PageError("%s: its image is a dev build (no MOYBYTE_OTA_CHANNEL "
                                 "at build); a release publishes only the images it "
                                 "built for its channel" % board)


def refuse_commit(stamp, board, commit):
    """A PageError unless `stamp` (read_stamp's) says its image was built
    from `commit` (a full sha) with no tracked file changed on top: build.sh
    records the commit's first hex digits and a `+` when the tree differed."""
    got = str(stamp.get("commit") or "")
    if got.endswith("+"):
        raise web_pack.PageError("%s: its image was built with tracked changes on top of %s"
                                 % (board, got[:-1]))
    if len(got) < 8 or not commit.startswith(got):
        raise web_pack.PageError("%s: its image was built from %s, not %s"
                                 % (board, got or "an unrecorded commit", commit[:8]))


def check_commit(artifacts, commit):
    """Every board folder of `artifacts` refused by refuse_commit, as
    [(board, why)]; a folder with no stamp is one."""
    prefix = "moybyte-firmware-"
    out = []
    for entry in sorted(os.listdir(artifacts)) if os.path.isdir(artifacts) else ():
        if not entry.startswith(prefix):
            continue
        board = entry[len(prefix):]
        try:
            refuse_commit(read_stamp(artifacts, board), board, commit)
        except web_pack.PageError as exc:
            out.append((board, str(exc)))
    return out


def asset_url(tag, name):
    """Where os.moybyte.com (or the host at BASE) serves the file `name` of
    the release `tag`."""
    return release_store.url(tag, name, BASE)


def stage_ota_all(tag, channel, artifacts, workdir, refused=None,
                  earlier=None, keep=None):
    """Stage every built board's OTA app image + its manifest.

    Returns {board: manifest}. A board absent from this run keeps whatever is
    already published for it, exactly like its flashable image, and so does a
    board whose page cannot be published (web_pack.PageError), which is named
    in `refused` and fails the run once the others are uploaded. `earlier`
    answers a board's published add-on index (its bytes, or None), whose
    add-on entries the new one keeps where `keep` (addon_keep's answer)
    does, within web_pack.INDEX_BUDGET."""
    # A board that BUILT (its artifact folder is here) but is missing from
    # OTA_IMAGES would silently never get a manifest -- the miss that kept the
    # Guition's first beta off the channel on 2026-08-20 (the build emitted the
    # app image and the stamp; this dict was two boards long). Say so loudly.
    prefix = "moybyte-firmware-"
    if os.path.isdir(artifacts):
        for entry in sorted(os.listdir(artifacts)):
            if (entry.startswith(prefix) and entry[len(prefix):] not in OTA_IMAGES
                    and entry[len(prefix):] not in NO_OTA):
                print("::warning::%s built images but has no OTA_IMAGES entry "
                      "-- no OTA manifest will be published for it"
                      % entry[len(prefix):])
    modules = run_modules(artifacts)
    out = {}
    for board in sorted(NO_OTA):
        try:
            stage_addon_only(artifacts, workdir, board,
                             earlier(board) if earlier else None, modules, keep,
                             channel=channel)
        except web_pack.PageError as exc:
            print("::error::%s -- its add-on stays as published" % exc)
            if refused is not None:
                refused.append(board)
    for board in sorted(OTA_IMAGES):
        try:
            got = stage_ota(tag, channel, artifacts, workdir, board,
                            earlier(board) if earlier else None, modules, keep)
        except web_pack.PageError as exc:
            print("::error::%s -- its manifest stays as published" % exc)
            if refused is not None:
                refused.append(board)
            continue
        if got:
            out[board] = got
    return out


def addon_keep(channel, assets, now=None):
    """Which add-on entries of a board's published index its next one keeps
    (a predicate for web_pack.index_doc), None for every one. The stable
    channel keeps every one, as the pack store keeps its packs. The beta keeps
    those whose cart the release (`assets`: {name: publication time}, None
    where it could not be read, which keeps every one) published in the last
    pack_store.DEV_DAYS days: a beta console older than that updates its
    firmware (docs/web_console_online_2026-11.md §12), and the store no longer
    serves its pack."""
    if channel != "unstable":
        return None
    if assets is None:
        return None
    since = (now if now is not None else time.time()) - pack_store.DEV_DAYS * 86400

    def keep(entry):
        when = assets.get(entry["assets"][0].get("url")) if entry.get("assets") else None
        return when is not None and when >= since
    return keep


def run_modules(artifacts):
    """The official compiled carts' native modules this run's board builds
    left (web_pack.collected_modules), named on stdout: a chip none of them
    built a module for publishes its carts with none, and its consoles run
    the wasm one."""
    prefix = "moybyte-firmware-"
    folders = []
    if os.path.isdir(artifacts):
        folders = [os.path.join(artifacts, e) for e in sorted(os.listdir(artifacts))
                   if e.startswith(prefix)]
    got = web_pack.collected_modules(folders)
    for cid in sorted(got):
        print("native %s: %s" % (cid, ", ".join(sorted(got[cid]))))
    if not got:
        print("native: no board of this run built an official cart's module")
    return got


def cable_manifest(board, version, channel, label=None, addon=None):
    """A NO_OTA board's manifest: what its channel's latest image is, for
    the board to compare its own with, signed as an OTA manifest is (board,
    channel, version) and naming no payload (no url, size 0): the image
    goes on by cable, from the site's install page (moy_ota's `cable`)."""
    m = {"board": board, "version": int(version), "channel": channel,
         "label": label or ("v%d" % int(version)), "size": 0, "sha256": "",
         "cable": True}
    if addon:
        m["cart"] = addon["cart"]
    return m


def stage_addon_only(artifacts, workdir, board, earlier=None, modules=None, keep=None,
                     channel="stable"):
    """Stage a NO_OTA board's add-on cart, its index and its cable manifest
    (cable_manifest), or nothing when this run did not build the board.
    Raises web_pack.PageError like stage_ota. `modules` is run_modules'
    answer, `keep` addon_keep's."""
    src = os.path.join(artifacts, "moybyte-firmware-%s" % board, NO_OTA[board])
    if not os.path.exists(src):
        print("%-6s no %s in this run -- add-on unchanged" % (board, NO_OTA[board]))
        return None
    page = web_pack.page_beside(src, board)
    stamp = read_stamp(artifacts, board)
    refuse_dev(stamp, board)
    version = stamp.get("version")
    if version is None:
        version = read_firmware_version()
    addon = web_pack.publish_addon(page, workdir, board, version,
                                   ota_sign.read_key(), earlier or b"", modules=modules,
                                   keep=keep)
    print("%-6s staged %s, %d official carts and %s (no OTA)"
          % (board, addon["cart"], addon["official"], addon["index"]))
    m = cable_manifest(board, version, stamp.get("channel") or channel,
                       stamp.get("label"), addon)
    key_pem = ota_sign.read_key()
    if key_pem:
        m["sig"] = ota_sign.sign(m, key_pem)
    else:
        print("WARNING: no $%s -- publishing an UNSIGNED cable manifest, which "
              "the board refuses" % ota_sign.ENV_KEY)
    with open(os.path.join(workdir, manifest_name(board)), "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2, sort_keys=True)
        f.write("\n")
    print("%-6s staged %s (channel=%s version=%s, by cable)"
          % (board, manifest_name(board), m["channel"], m["version"]))
    return addon


def stage_ota(tag, channel, artifacts, workdir, board="tdeck",
              earlier=None, modules=None, keep=None):
    """Stage one board's OTA app image + `latest-<board>.json`, or None, and
    beside them the add-on cart of the page the image names and the board's
    add-on index over `earlier` (the published one's bytes, its add-ons those
    `keep` keeps: addon_keep), its official
    compiled carts with the native modules `modules` (run_modules; None
    builds them here). Raises web_pack.PageError when the run carries no page
    its image names."""
    image = OTA_IMAGES[board]
    folder = os.path.join(artifacts, "moybyte-firmware-%s" % board)
    src = os.path.join(folder, image)
    if not os.path.exists(src):
        print("%-6s no %s in this run -- OTA manifest unchanged" % (board, image))
        return None
    page = web_pack.page_beside(src, board)

    name = "%s-%s" % (board, image)
    shutil.copyfile(src, os.path.join(workdir, name))

    stamp = read_stamp(artifacts, board)
    refuse_dev(stamp, board)
    baked = stamp.get("channel")
    if baked and baked != channel:
        # The image says one thing and the publisher another: trust the image
        # (it is what the device will run) and say so loudly.
        print("WARNING: image was built for channel %r but publishing to %r -- "
              "using the image's" % (baked, channel))
        channel = baked
    version = stamp.get("version")
    if version is None:
        version = read_firmware_version()
        print("no %s in the artifact -- falling back to FIRMWARE_VERSION=%d"
              % (OTA_STAMP, version))
    manifest = build_manifest(os.path.join(workdir, name),
                              asset_url(tag, name),
                              version, channel, stamp.get("label"), board)
    # The browser console add-on, beside the payload, named by the digest
    # the image carries: where a console installs it from.
    addon = web_pack.publish_addon(page, workdir, board, manifest["version"],
                                   ota_sign.read_key(), earlier or b"", modules=modules,
                                   keep=keep)
    manifest["cart"] = addon["cart"]
    print("%-6s staged %s, %d official carts and %s"
          % (board, addon["cart"], addon["official"], addon["index"]))
    stage_c6(manifest, folder, tag, workdir)

    # Sign it, or say plainly that we did not. A device checking a BAKED channel
    # url refuses an unsigned manifest (moy_ota._require_signature), so an
    # unsigned publish is not a security hole -- it is an update nobody can
    # install, which is worth a loud line in the log rather than a silent one.
    key_pem = ota_sign.read_key()
    if key_pem:
        manifest["sig"] = ota_sign.sign(manifest, key_pem)
        if manifest.get("c6"):
            # Its OWN signature: the app `sig` deliberately covers only the app
            # fields (widening it would break every deployed verifier), and an
            # unsigned c6 block inside a signed manifest would hand a network
            # attacker the radio co-processor. See ota_sign.C6_SCHEME.
            manifest["c6_sig"] = ota_sign.sign_c6(manifest, key_pem)
        print("%-6s signed the manifest%s" % (
            board, " (+ c6 block)" if manifest.get("c6") else ""))
    else:
        print("WARNING: no $%s -- publishing an UNSIGNED manifest, which a "
              "device on a baked channel url will refuse" % ota_sign.ENV_KEY)

    out = manifest_name(board)
    with open(os.path.join(workdir, out), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")
    print("%-6s staged %s + %s (channel=%s version=%s)"
          % (board, name, out, channel, manifest["version"]))
    return manifest


C6_IMAGE = "c6_network_adapter.bin"
C6_STAMP = "c6_build.json"


def stage_c6(manifest, folder, tag, workdir):
    """Stage the P4's C6 co-processor image beside its app image, and describe
    it in the manifest's `c6` block (#7/#58: the radio is a second processor
    with its own firmware, updated FROM the console over SDIO --
    the kernel's updater, moy_ota.C6Updater on the P4s, is the consumer). A run whose artifacts carry no
    C6 image publishes a manifest without the block, and devices simply see
    nothing to offer; `version` comes from the artifact's stamp, which the
    slave build read out of the proto header the image itself was compiled
    from, so the number a device is offered is the number the flashed slave
    answers over MOYC6_V_VERSION."""
    src = os.path.join(folder, C6_IMAGE)
    stamp_path = os.path.join(folder, C6_STAMP)
    if not os.path.exists(src) or not os.path.exists(stamp_path):
        print("%-6s no %s in this run -- manifest carries no c6 block"
              % (manifest.get("board", "?"), C6_IMAGE))
        return
    try:
        stamp = json.load(open(stamp_path, encoding="utf-8"))
        version = int(stamp["version"])
    except (ValueError, KeyError, TypeError) as exc:
        print("WARNING: unreadable %s (%s) -- manifest carries no c6 block"
              % (C6_STAMP, exc))
        return
    shutil.copyfile(src, os.path.join(workdir, C6_IMAGE))
    data = open(src, "rb").read()
    manifest["c6"] = {
        "version": version,
        "hosted": stamp.get("hosted") or "",
        "url": asset_url(tag, C6_IMAGE),
        "filename": C6_IMAGE,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    print("%-6s staged %s (shim v%d, %d B)"
          % (manifest.get("board", "?"), C6_IMAGE, version, len(data)))


def release_assets(store):
    """{name: publication time (a timestamp)} of the release's files, or
    None when it cannot be read."""
    try:
        return {n: when for n, (_size, when) in store.listing().items()}
    except (release_store.StoreError, ValueError, KeyError, TypeError):
        return None


def prune_carts(store, workdir, names, before, dry_run=False, channel="stable",
                now=None):
    """Delete the official carts' zips and covers no index needs, after the
    upload: kept is everything an index on the release references now (the
    ones staged in `workdir`, and a board's this run did not build) or
    referenced before this publish (`before`, each index's bytes by name, a
    console a step behind its channel). On the beta (`channel` "unstable")
    it deletes too the add-on carts no index references now that the release
    published longer ago than pack_store.DEV_DAYS (addon_keep's cut), whose
    packs the store no longer serves; the stable release keeps every one.
    `names` is the release's files before the upload, release_assets'
    {name: publication time} (a list of names dates nothing, so no add-on
    goes). With `dry_run`, says what it would delete. -> those names."""
    dates = names if isinstance(names, dict) else {}
    had = set(names)
    names = had | set(os.listdir(workdir))
    indexes = [b for b in before.values() if b is not None]
    current = []
    for name in sorted(names):
        if not re.match(r"^carts-[^-]+\.json$", name):
            continue
        if name in had and name in before and before[name] is None:
            print("::warning::%s could not be read before this publish "
                  "-- no cart pruned" % name)
            return []
        staged = os.path.join(workdir, name)
        if os.path.exists(staged):
            with open(staged, "rb") as f:
                current.append(f.read())
        else:
            data = before[name] if name in before else store.read(name)
            if data is None:
                print("::warning::%s could not be read -- no cart pruned" % name)
                return []
            current.append(data)
    try:
        stale = web_pack.official_assets(names, indexes + current)
        if channel == "unstable":
            since = (now if now is not None else time.time()) - pack_store.DEV_DAYS * 86400
            stale += [n for n in web_pack.addon_assets(names, current)
                      if dates.get(n) is not None and dates[n] < since]
    except ValueError:
        print("::warning::an index on %s is not one -- no cart pruned" % store.tag)
        return []
    for name in stale:
        print("%s %s" % ("would delete" if dry_run else "deleting", name))
    if not dry_run:
        store.delete(stale)
    return stale


def existing_source(store, board_id, workdir):
    """The provenance of a board: this run's, staged in `workdir`, else the
    one on the release."""
    name = "%s-source.json" % board_id
    path = os.path.join(workdir, name)
    try:
        if os.path.exists(path):
            with open(path, "rb") as f:
                return json.loads(f.read())
        data = store.read(name)
        return json.loads(data) if data is not None else None
    except ValueError:
        return None


def notes(store, channel, boards, workdir, site, manifests=None):
    """The release's notes.md, which states each board's REAL provenance,
    including the board this run did not rebuild (read off the release)."""
    spec = CHANNELS[channel]
    rows = ["| board | image | flash at | built | commit |",
            "|---|---|---|---|---|"]
    for board in boards:
        src = existing_source(store, board["id"], workdir)
        if not src:
            rows.append("| %s | — | — | not published yet | — |" % row_name(board))
            continue
        commit = src.get("commit", "")
        rows.append("| %s | `%s-%s` | `0x%x` | %s | %s |"
                    % (row_name(board), board["id"], src.get("image", "?"),
                       board["offset"], src.get("built", "?")[:10],
                       ("`%s`" % commit[:7]) if commit else "—"))
    head = NOTES_HEAD.format(channel="beta" if channel == "unstable" else channel,
                             branch=spec["branch"], blurb=spec["blurb"], site=site)
    betas = "".join("\n**%s is beta:** %s\n" % (label(b), b["beta"])
                    for b in boards if b.get("beta"))
    body = (head + "\n".join(rows) + "\n" + betas
            + NOTES_TAIL.format(cable=cable_block(boards)))
    if manifests:
        body += NOTES_OTA
        for board in sorted(manifests):
            m = manifests[board]
            body += ("- **%s** — `%s` described by `%s`, running **%s** "
                     "(version `%s`)%s\n"
                     % (board, "%s-%s" % (board, OTA_IMAGES[board]),
                        manifest_name(board), m.get("label", "?"),
                        m.get("version", "?"),
                        ", its browser console `%s`" % m["cart"] if m.get("cart") else ""))
    return body


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--artifacts", default="artifacts",
                    help="actions/download-artifact's output folder")
    ap.add_argument("--channel", default="stable", choices=sorted(CHANNELS),
                    help="which channel/release to roll (default: stable)")
    ap.add_argument("--tag", help="override the channel's release tag")
    ap.add_argument("--site", default="https://os.moybyte.com/")
    ap.add_argument("--dry-run", action="store_true",
                    help="stage and print, upload nothing")
    ap.add_argument("--r2-local", metavar="DIR",
                    help="publish into wrangler's local bucket in DIR "
                         "(default: $%s, else the real bucket)" % release_store.ENV_LOCAL)
    ap.add_argument("--base", default=release_store.BASE, metavar="URL",
                    help="where the manifests name their files: the host that "
                         "serves the bucket's folders (default: %(default)s)")
    ap.add_argument("--commit", metavar="SHA",
                    help="refuse the publish, before staging anything, unless every "
                         "board's image was built from this commit with no tracked "
                         "change on top (its ota_build.json)")
    args = ap.parse_args()
    global BASE
    BASE = args.base
    if args.commit:
        bad = check_commit(os.path.abspath(args.artifacts), args.commit)
        for _board, why in bad:
            print("::error::%s" % why)
        if bad:
            print("!! nothing published: the images are not all %s's" % args.commit[:8],
                  file=sys.stderr)
            return 1

    channel = args.channel
    tag = args.tag or CHANNELS[channel]["tag"]
    store = release_store.Release(tag, args.r2_local)
    boards = boards_table()
    workdir = tempfile.mkdtemp(prefix="moy-release-")
    try:
        staged = stage(boards, os.path.abspath(args.artifacts), workdir)
        refused = []
        before = {}

        def earlier(board):
            name = web_pack.INDEX_NAME % board
            before[name] = store.read(name)
            return before[name]
        names = release_assets(store)
        manifests = stage_ota_all(tag, channel, os.path.abspath(args.artifacts),
                                  workdir, refused=refused, earlier=earlier,
                                  keep=addon_keep(channel, names))
        if not staged and not manifests:
            print("nothing built in this run -- the release is unchanged")
            return 1 if refused else 0
        if not staged:
            # A board can have an OTA manifest and NO cable-flash image on the
            # release: `stage()` walks site/build.py's BOARDS (the website's
            # flasher cards) and `stage_ota_all` walks OTA_IMAGES, which are two
            # lists and not one. They happen to name the same boards today
            # -- they did NOT for the few hours between the Zero becoming a
            # build target and its card landing, which is when this branch was
            # written. Bailing on an empty `staged` would throw away a perfectly
            # good manifest whenever the only board built is one the site does
            # not flash, so it stays whether or not the lists agree this week.
            print("no flashable images in this run -- publishing OTA manifests "
                  "only (%s)" % ", ".join(sorted(manifests)))
        # The notes describe each board's image as the release will hold it:
        # this run's where it built one, else the one already there.
        with open(os.path.join(workdir, "notes.md"), "w", encoding="utf-8") as f:
            f.write(notes(store, channel, boards, workdir, args.site, manifests))
        if args.dry_run:
            print("would upload to %s: %s"
                  % (tag, ", ".join(sorted(os.listdir(workdir)))))
            if names is not None:
                prune_carts(store, workdir, names, before, dry_run=True, channel=channel)
            return 1 if refused else 0

        # Everything staged, and only what was staged: a board this run did not
        # build keeps the image already on the release, and a page goes only
        # once no index names it (prune_carts), so an image rolled back to or
        # installed by hand still finds the one it names. The indexes and the
        # manifests go last, so none names a file the release does not hold yet.
        files = [os.path.join(workdir, n) for n in release_store.upload_order(os.listdir(workdir))]
        store.put(files)
        print("uploaded to %s: %s" % (tag, ", ".join(os.path.basename(f) for f in files)))
        prune_carts(store, workdir, names or [], before, channel=channel)
        if refused:
            print("refused (no page to publish): %s" % ", ".join(refused))
            return 1
        return 0
    except release_store.StoreError as exc:
        print("!! %s -- the release is as it was, or holds this run's files and "
              "not yet its pruning: publish again" % exc, file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
