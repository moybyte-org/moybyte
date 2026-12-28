#!/usr/bin/env python3
"""Generate the OTA update manifest (latest.json) for the device's WiFi updater (#53).

The device's Settings -> UPDATE ONLINE flow fetches a small JSON manifest and, if its
"version" is newer than the running moy_ota.FIRMWARE_VERSION, streams the referenced
.bin to SD and verifies it against the manifest's size + sha256. This tool computes
those fields from the built image so the manifest can never drift from the binary.

Per release:
    1. bump FIRMWARE_VERSION in moy_ota.py, rebuild the firmware
    2. run this tool (it reads FIRMWARE_VERSION back out, so the manifest version
       always matches the image you actually built)
    3. upload the .bin + latest.json to your host, and the page beside them

The image names a page too, the browser console add-on its build packed beside
it. This tool puts the add-on beside the payload as a console installs it
(tools/web_pack.py: the cart `moybyte_web-<digest>.moy.zip`, its licence and
the index `carts-<board>.json`, which keeps the earlier entries it held, as
many as web_pack.INDEX_BUDGET holds) and names the cart in the manifest's
`cart`. Earlier carts stay where they are, so an earlier image still finds its
own. An image whose page is not beside it is
refused.

Usage:
    python tools/gen_ota_manifest.py [BIN] [--base-url URL | --url URL]
                                     [--version N] [--out PATH]

With no args it defaults to the built T-Deck app image and an http://<your-LAN-IP>:8000
base URL, so `make ota-manifest` + `make ota-serve` is a working local test loop.
"""

import argparse
import hashlib
import json
import re
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ota_sign  # noqa: E402
import web_pack  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
# The T-Deck build writes to a repo-root dist/ now (the board directory no
# longer owns the shared trees), and moy_ota.py is part of the shared device
# tier. Both moved when the fork was deleted.
FW_DIR = REPO_ROOT / "firmware" / "lilygo_t_deck_plus_mainline"
DIST_DIR = REPO_ROOT / "dist" / "tdeck_mainline"
DEFAULT_BIN = DIST_DIR / "moybyte_tdeck.bin"
MOY_OTA = REPO_ROOT / "device" / "moy_ota.py"
OTA_BUILD_JSON = DIST_DIR / "ota_build.json"    # stamped by build.sh
DEFAULT_PORT = 8000


def read_ota_build(path=OTA_BUILD_JSON):
    """The {channel, version, label, board} build.sh stamped for a build, or {}.

    So the manifest matches the image's baked OTA identity (#53 two-channel).
    Callers should hand it the stamp BESIDE THE IMAGE they are describing
    (`<bin>.parent/ota_build.json`): every board writes one into its own
    `dist/<board>/`, and reading a fixed path would describe one board's image
    with another board's identity. That is not hypothetical at the scale of one
    field -- CI shipped a P4 beta stamped "stable v2" once by looking up the
    wrong board's stamp, and every P4 on beta was offered the same install
    forever."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def read_firmware_version(moy_ota_path=MOY_OTA):
    """Parse `FIRMWARE_VERSION = N` out of moy_ota.py so the manifest version matches
    the firmware being shipped. Raises if the constant can't be found."""
    text = Path(moy_ota_path).read_text(encoding="utf-8")
    m = re.search(r"^FIRMWARE_VERSION\s*=\s*(\d+)", text, re.MULTILINE)
    if not m:
        raise ValueError("FIRMWARE_VERSION not found in %s" % moy_ota_path)
    return int(m.group(1))


def detect_lan_ip():
    """Best-effort outbound LAN IP (no packets are actually sent). Falls back to
    127.0.0.1 so the tool still produces a manifest offline."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def build_manifest(bin_path, url, version, channel="stable", label=None,
                   board="tdeck", addon=None, layout=None):
    """The manifest dict the device consumes: board/version/channel/label/url/size/
    sha256 (+ filename for humans). size + sha256 are computed from the actual bytes on
    disk. `channel` lets the device offer a cross-channel switch (stable<->beta);
    `label` is a human string shown on the update screen (a beta's version is an epoch
    int); `board` is what stops one board installing another's app image -- it is inside
    the signature, and the device refuses a manifest naming a board it is not.
    `addon` is web_pack.publish_addon's names of the browser console add-on
    the image names, beside `url`: unsigned, because a console holds a page
    to the digest its own image carries, and as `addon`, because v0.26 and
    the betas up to 2026-12-25 fetch what a `cart` names and restart in its
    first https read (fixed in 5cfffaa7b). `layout` is the partition table the
    image needs (tools/ota_layout.py, the build's stamp): a board running
    another one is told the image installs by cable. Unsigned too: it can
    only refuse an install, and a manifest without it compares nothing."""
    data = Path(bin_path).read_bytes()
    manifest = {
        "board": board,
        "version": int(version),
        "channel": channel,
        "label": label or ("v%d" % int(version)),
        "url": url,
        "filename": Path(bin_path).name,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    if addon:
        manifest["addon"] = addon["cart"]
    if layout:
        manifest["layout"] = layout
    return manifest


def _resolve_url(args, bin_path):
    if args.url:
        return args.url
    base = args.base_url or ("http://%s:%d" % (detect_lan_ip(), args.port))
    return base.rstrip("/") + "/" + Path(bin_path).name


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate / publish the Moybyte OTA manifest.")
    ap.add_argument("bin", nargs="?", default=str(DEFAULT_BIN),
                    help="path to the app .bin (default: the built T-Deck image)")
    ap.add_argument("--base-url", help="host base URL; the .bin filename is appended "
                    "(default: http://<LAN-IP>:%d)" % DEFAULT_PORT)
    ap.add_argument("--url", help="full URL of the hosted .bin (overrides --base-url)")
    ap.add_argument("--version", type=int, help="manifest version "
                    "(default: ota_build.json, else FIRMWARE_VERSION from moy_ota.py)")
    ap.add_argument("--channel", help="release channel stable|unstable "
                    "(default: ota_build.json, else stable)")
    ap.add_argument("--label", help="human label shown on the update screen "
                    "(default: ota_build.json, else v<version>)")
    ap.add_argument("--board", help="board id inside the manifest "
                    "(default: ota_build.json beside the .bin, else tdeck). "
                    "A device REFUSES a manifest naming a board it is not, by "
                    "name and before the signature, so the LAN dev loop needs "
                    "this right for anything that is not a T-Deck")
    ap.add_argument("--out", help="output manifest path (default: latest.json beside the .bin)")
    ap.add_argument("--root", help="PUBLISH mode: copy the image + manifest into "
                    "ROOT/<channel>/ (firmware.bin + latest.json) ready to serve")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT,
                    help="port for the default base URL (default: %d)" % DEFAULT_PORT)
    args = ap.parse_args(argv)

    bin_path = Path(args.bin)
    if not bin_path.exists():
        ap.error("image not found: %s\n  build it first: "
                 "make firmware-build-lilygo-micropython" % bin_path)

    # Identity: CLI > the build stamp BESIDE THIS IMAGE > moy_ota's defaults.
    bld = read_ota_build(bin_path.parent / "ota_build.json")
    channel = args.channel or bld.get("channel") or "stable"
    version = (args.version if args.version is not None
               else bld.get("version", None))
    if version is None:
        version = read_firmware_version()
    label = args.label or bld.get("label") or ("v%d" % int(version))
    board = args.board or bld.get("board") or "tdeck"
    try:
        page = web_pack.page_beside(bin_path, board)
    except web_pack.PageError as exc:
        ap.error(str(exc))

    if args.root:
        # Publish: ROOT/<channel>/{firmware.bin, latest.json}; url points at the bin.
        import shutil

        cdir = Path(args.root) / channel
        cdir.mkdir(parents=True, exist_ok=True)
        dest_bin = cdir / "firmware.bin"
        shutil.copyfile(bin_path, dest_bin)
        base = (args.base_url or ("http://%s:%d" % (detect_lan_ip(), args.port))).rstrip("/")
        url = "%s/%s/firmware.bin" % (base, channel)
        out = cdir / "latest.json"
    else:
        dest_bin = bin_path
        url = _resolve_url(args, bin_path)
        out = Path(args.out) if args.out else bin_path.with_name("latest.json")

    addon = web_pack.publish_addon(page, str(dest_bin.parent), board, version,
                                   ota_sign.read_key())
    manifest = build_manifest(dest_bin, url, version, channel, label, board,
                              addon, bld.get("layout"))
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print("Wrote %s  (board=%s channel=%s label=%s)"
          % (out, board, channel, label))
    print(json.dumps(manifest, indent=2))
    print()
    print("Its browser console add-on, served beside the payload where a "
          "console installs it from: %s, listed by %s/%s"
          % (addon["cart"], dest_bin.parent, addon["index"]))
    if args.root:
        base = url.rsplit("/", 2)[0]
        print()
        print("Served from %s (serve ROOT over HTTP; see `make ota-serve`)." % args.root)
        print("On the device SD card, set /sd/update/ota.json to (both channels):")
        print('    { "channels": {')
        print('        "stable":   "%s/stable/latest.json",' % base)
        print('        "unstable": "%s/unstable/latest.json"' % base)
        print("    } }")
    else:
        base_for_manifest = url.rsplit("/", 1)[0]
        print()
        print("Serve the folder containing the .bin + latest.json, e.g.:")
        print("    cd %s && python3 -m http.server %d" % (bin_path.parent, args.port))
        print("On the device SD card, set /sd/update/ota.json to:")
        print('    { "channels": { "%s": "%s/%s" } }' % (channel, base_for_manifest, out.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
