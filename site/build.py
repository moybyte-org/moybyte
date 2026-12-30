#!/usr/bin/env python3
"""Build the Moybyte website into _site/ -- stdlib only, no dependencies.

Mirrors the moy-spec site generator's rule: the CANONICAL things live where they
live, and this only assembles. The playable player is the real web runner build
(firmware/web_runner/dist), copied in under player/ -- so what a visitor plays is
the same bundle the repo ships, at the commit they are reading. The page's colours
come from the Moy theme's roles (native/moy_ui/themes/moy.json, SITE_ROLES), so the
site cannot drift from the system's own look.

    python3 site/build.py                  # -> _site/
    python3 site/build.py --out /tmp/x     # somewhere else
    python3 site/build.py --no-player      # skip the ~1.6 MB player copy
    python3 site/build.py --no-stills      # skip capturing the hero's stills
    python3 site/build.py --channel dev --out _site/dev --share-firmware _site
                                           # the dev site, its images the stable's

The hero shows a still of the running console until the visitor clicks it, and
the build captures that still from the player it ships (capture_stills: node 22
and Google Chrome). Build the player first, or there is nothing to embed:

    firmware/web_runner/build.sh           # production (frozen, no modules.json)
    firmware/web_runner/build.sh --stage-only   # dev (fast, ships modules.json)

The page also FLASHES a board over USB (site/flash.js, esptool-js over Web
Serial). The images it writes are the releases' (tools/release_store.py),
pulled down beforehand:

    python3 tools/fetch_ci_firmware.py --release firmware-latest \
        --out dist/ci-firmware/stable      # -> stable/<board>/
    python3 tools/fetch_ci_firmware.py --release firmware-beta \
        --out dist/ci-firmware/beta        # the channel switch's other option

A single flat dist/ci-firmware/<board>/ is still read, as `stable`. With no
images present, the flash section simply says there is no current build.

`--share-firmware SITE` publishes the images into SITE/firmware/ (place_image)
instead of this site's own folder: the dev site under the stable one names the
stable site's copy of each release image, so a deploy carries each once.

Everything under _site/ is generated. Edit this file, not the output.
"""

import argparse
import datetime
import glob
import gzip
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# The site's console runs the Terminal's shell in the page (build.sh --site);
# a tree built without it serves the boards' bundle, whose Terminal says it
# has no shell. Under CI (`CI` set) this tree builds its own site bundle
# (site_player) rather than publish the boards'.
SITE_PLAYER = os.path.join(ROOT, "firmware", "web_runner", "dist_site")
BOARD_PLAYER = os.path.join(ROOT, "firmware", "web_runner", "dist")
PLAYER_SRC = SITE_PLAYER
if not os.path.exists(os.path.join(PLAYER_SRC, "index.html")):
    PLAYER_SRC = BOARD_PLAYER


def site_player():
    """Under CI, the site bundle this tree's build.sh makes when no step
    made it: the player is then dist_site, never the boards' dist."""
    global PLAYER_SRC
    if PLAYER_SRC != BOARD_PLAYER or not os.environ.get("CI"):
        return
    script = os.path.join(ROOT, "firmware", "web_runner", "build.sh")
    print("== no site bundle: %s --site" % script, flush=True)
    if subprocess.call([script, "--site"]) == 0 and os.path.exists(
            os.path.join(SITE_PLAYER, "index.html")):
        PLAYER_SRC = SITE_PLAYER
    else:
        print("!! build.sh --site failed -- publishing the boards' bundle")
VENDOR_SRC = os.path.join(HERE, "vendor")
FIRMWARE_SRC = os.path.join(ROOT, "dist", "ci-firmware")
sys.path.insert(0, ROOT)
from tools import release_notes  # noqa: E402

# Which builds the flasher offers, in the order its channel switch shows them. Each is a
# separate release that tools/fetch_ci_firmware.py pulls with --release into its
# own subtree of FIRMWARE_SRC, and every image the page can flash is baked into
# the site. That is also why this list stays short: each variant costs its own
# copy of every board's image.
#
# Older versions are not baked: a visitor hands one back through the file
# picker (site/flash.js), which flashes it with the same offset and parameters
# as a baked one.
VARIANTS = (
    ("stable", "Latest", "firmware-latest",
     "the tested release, and what the stable OTA channel serves"),
    ("beta", "Dev", "firmware-beta",
     "built from dev with each deploy of this site -- newer, and not board-tested"),
)

# The sites a channel publishes BESIDE the stable one (tools/site_local.sh
# builds dev's tree into its dev/ folder). Such a page says what it is in a
# banner, keeps search engines out, offers its own firmware variant first, and
# its player keeps every store under the channel's own OPFS directory
# (moy_store.channelNav): the two sites share an origin, and a dev store format
# must never touch the stable site's carts.
CHANNELS = {
    "dev": {"variant": "beta", "label": "Dev build",
            "note": "the latest dev, rebuilt with each deploy; it may be broken"},
}

# The index the stable player lists official carts from: the stable release
# (VARIANTS), the one its boards' OTA channel serves, read from the copy
# tools/pack_store.py keeps of it on this site, a static file
# (cart_index.RELEASE_MIRROR). A channel's player (dev's) is built from its
# channel's tree and lists that tree's official carts, from the index its
# deploy publishes beside it (moy_ota.DEV_INDEX, tools/site_local.sh), the
# one a dev build reads too. Every board's index lists the same official
# carts, each one asset on every board's release (tools/web_pack.py), and
# differs only in its browser console add-ons, which fit a board's page and
# never this one (cart_index.fitting); the P4's is the one read. The page
# lists the index's carts as official only when its signature verifies under
# the release keys the bundle bakes in (web_boot.site_sources).
RELEASE_MIRROR = "https://os.moybyte.com/console/releases/"
RELEASE_INDEX = "carts-p4.json"


def player_shelves(channel=None):
    """The player's indexes.json: the index the `channel`'s player lists its
    official carts from (`own`); its shelves are the console's defaults."""
    if channel == "dev":
        sys.path.insert(0, os.path.join(ROOT, "device"))   # moy_ota's own imports
        from moy_ota import DEV_INDEX
        return {"own": DEV_INDEX % "p4"}
    tag, = [v[2] for v in VARIANTS if v[0] == "stable"]
    return {"own": RELEASE_MIRROR + tag + "/" + RELEASE_INDEX}


# page_tail.js's channel line, which stamp_player rewrites for a channel's site.
CHANNEL_LINE = 'const MOY_CHANNEL = "";'


# The page's colour variables, each named for the role of the OS's Moy theme it
# takes (native/moy_ui/themes/moy.json: `colors` roles, and the `look` fields a
# mode sets). Night is the dark scheme, Day the light one, so the page follows
# the visitor's scheme the way the console follows its mode, and cannot drift
# from the theme: this reads the theme's own file.
SITE_ROLES = (
    ("bg", ("colors", "panel")),            # the desk's ground
    ("surface", ("colors", "surface")),     # a window's body
    ("raised", ("colors", "surface_alt")),  # a button's fill
    ("line", ("colors", "border")),         # hairlines: frames, dividers
    ("field", ("look", "field", "border")),  # a text field's outline, 3:1
    ("ink", ("colors", "ink")),
    ("body", ("colors", "ink")),
    ("muted", ("colors", "ink_dim")),
    ("link", ("colors", "accent")),
    ("accent", ("colors", "accent")),       # Moy's one accent: focus, current, primary
    ("ok", ("colors", "code_string")),
    ("wip", ("colors", "code_number")),
    ("warn", ("look", "danger_ink")),
    ("pri-ink", ("colors", "value_ink")),   # text on an accent fill
)


# Night's colours under a fixed name, for the one control that sits over the
# console (a dark scrim in either scheme) and so must not follow the page's.
NIGHT_ROLES = (
    ("night-bg", ("colors", "panel")),
    ("night-line", ("colors", "border")),
    ("night-ink", ("colors", "ink")),
    ("night-accent", ("colors", "accent")),
)


def theme_roles(mode, roles=SITE_ROLES):
    """[(variable, colour)] of Moy's `mode` ("dark" is Night, "light" is Day)."""
    with open(os.path.join(ROOT, "native", "moy_ui", "themes", "moy.json")) as f:
        theme = json.load(f)
    out = []
    for var, (top, *path) in roles:
        node = theme[top][mode]
        for key in path:
            node = node[key]
        out.append((var, node))
    return out


def moy_roles(mode, roles=SITE_ROLES):
    """The `:root` variable declarations for Moy's `mode`, as CSS."""
    return " ".join("--%s:%s;" % r for r in theme_roles(mode, roles))


def palette():
    """Moybyte's own 64 colours, as #rrggbb -- the site's palette IS MOY64."""
    from runtime.gfx_binding import moy64
    return ["#%02x%02x%02x" % tuple(c) for c in moy64()]


# The flashable boards. This table is the ONE place the page's flasher and the
# Makefile's cable flash have to agree, so each field is the browser's copy of a
# `make firmware-flash-*` argument -- change one, change the other:
#
#   tdeck    esptool --chip esp32s3 write_flash 0x0 <full-dio image>
#   p4       esptool --chip esp32p4 write_flash 0x2000 moybyte_p4.bin
#   guition_p4  esptool --chip esp32p4 write_flash 0x2000 moybyte_guition_p4.bin
#   elecrow_p4  esptool --chip esp32p4 write_flash 0x2000 moybyte_elecrow_p4.bin
#   guition  esptool --chip esp32s3 write_flash 0x0 moybyte_guition_s3.bin
#   cores3   esptool --chip esp32s3 write_flash 0x0 moybyte_cores3.bin
#   zero     esptool --chip esp32s3 write_flash 0x0 moybyte_zero.bin
#
# Every one writes a MERGED image (bootloader + partition table + app) whose header
# already carries the flash mode/size/frequency the build baked in, which is why
# the flasher passes "keep" for all of them rather than re-deriving them here.
#
# THE PAGE OFFERS THE INSTALL (owner, 2026-11-17): `images[0]` is the merged
# image the cable flash writes, and what the page publishes is its INSTALL
# (tools/store_image.py's install_name), that image followed, at the internal
# store's offset, by a store holding the browser console add-on that fits it
# (an empty one where the board's console is online, board.toml's `[web]
# console`) --
# one download that starts the board fresh and erases its internal store (an SD
# card is not touched). `install` says so on the card. A board updates itself
# over the air; the C3 Zero, which has no OTA slot, also offers its merged
# image as it is (`update`: the app, its carts kept), its only update.
#
# `beta`, on a board that has it, is why that board is not ready yet: plain text
# (the release notes reuse it as Markdown), with `#N` linked to the issue on the
# page. A ready board has no `beta` key.
#
# HOW THE BOARD IS RESET IS NOT DECLARED HERE. `reset` (into the ROM loader) and
# `after` (out of it) are hardware facts, and the board that has them is the one
# that writes them down: each `firmware/<board>/board.toml` `[flash]` block, the
# same declaration the cable flash reads. They are filled in below from there,
# because a premise re-stated in this file is one that can go stale without the
# board noticing -- this table asserted a TinyUSB CDC id for the Zero, and drew
# `no_reset` out of it, for a fortnight after that board moved to
# USB-Serial/JTAG (2026-08-30).
INSTALL_CONSOLE = ("Installs Moybyte fresh. Erases the board&rsquo;s internal "
                   "storage; an SD card is not touched.")
# The card's first choice, Update or Fresh install: each kind's title and the
# one line of what it keeps or erases. A board with no `update` image updates
# itself over Wi-Fi, and its Update says where (`self_update`).
KINDS = {"update": ("Update", "Keeps its carts, saves, Wi-Fi and password."),
         "install": ("Fresh install", "Erases everything on it: carts, saves, Wi-Fi "
                     "and password.")}
SELF_UPDATE = ("This board updates itself over Wi-Fi: on the board, open Settings "
               "and pick Update.")

BOARDS = [
    {
        "id": "tdeck",
        "label": "LilyGO T-Deck Plus",
        "chip": "ESP32-S3",                 # what esptool-js must report
        "images": ("moybyte_tdeck.bin",),
        "offset": 0x0,
        "baud": 460800,
        # A write's trailing reset does not start the app on this board, a
        # second one does (its README, "Flashing"): the page resets it on the
        # way out all the same, and the finish line names RST.
        "manual": "Skip the reset &mdash; I have put the board in download mode "
                  "myself (hold the <b>trackball</b> in while powering it on, "
                  "then let go). Try this if connecting fails.",
        "done": "Written. Press <b>RST</b> on the board to start it.",
        "prep": "Plug into the board&rsquo;s USB-C port. It resets into the "
                "loader on its own; when the write finishes, <b>press "
                "RST</b>.",
        "install": INSTALL_CONSOLE,
        "cli": "make firmware-flash-tdeck-mainline PORT=/dev/ttyACM0",
    },
    {
        "id": "p4",
        "label": "Waveshare ESP32-P4 7B",
        "chip": "ESP32-P4",
        "images": ("moybyte_p4.bin",),
        "offset": 0x2000,
        "baud": 3000000,
        "done": "Done &mdash; the board is rebooting into this build.",
        "prep": "Plug into the board&rsquo;s USB-C debug port. It resets into "
                "the loader and back on its own.",
        "install": INSTALL_CONSOLE,
        # The escape hatch for a reset that will not take: hold BOOT (GPIO35 on
        # this board), tap RESET, and the browser skips its own reset entirely.
        "manual": "Skip the reset &mdash; I have put the board in download mode "
                  "myself (hold <b>BOOT</b>, tap <b>RESET</b>, release BOOT). Try "
                  "this if connecting fails.",
        "cli": "make firmware-flash-p4 PORT=/dev/ttyACM0",
    },
    {
        # The Guition JC8012P4A1C: the Waveshare's silicon over the P4's own
        # USB-Serial/JTAG, which esptool's default reset drives in and out.
        "id": "guition_p4",
        "label": "Guition JC8012P4A1C 10.1&Prime;",
        "chip": "ESP32-P4",
        "images": ("moybyte_guition_p4.bin",),
        "offset": 0x2000,
        "baud": 921600,
        "done": "Done &mdash; the board is rebooting into this build.",
        "prep": "Plug into the board&rsquo;s USB-C port. It resets into the "
                "loader and back on its own.",
        "install": INSTALL_CONSOLE,
        "manual": "Skip the reset &mdash; I have put the board in download mode "
                  "myself (hold <b>BOOT</b>, tap <b>RST</b>, release BOOT). Try "
                  "this if connecting fails.",
        "cli": "make firmware-flash-guition-p4 PORT=/dev/ttyACM0",
        "beta": "Fast games make the whole panel blink for a frame, and "
                "WiFi doesn't work on this board yet.",
    },
    {
        # The Elecrow CrowPanel Advance 10.1" (SKU DHE04310D): the Waveshare's
        # tier on a 16 MB flash, flashed through its CH340K UART bridge, which
        # esptool's default reset drives in and out.
        "id": "elecrow_p4",
        "label": "Elecrow CrowPanel Advance 10.1&Prime; P4",
        "chip": "ESP32-P4",
        "images": ("moybyte_elecrow_p4.bin",),
        "offset": 0x2000,
        "baud": 921600,
        "done": "Done &mdash; the board is rebooting into this build.",
        "prep": "Plug into the board&rsquo;s UART USB-C port. It resets into "
                "the loader and back on its own.",
        "install": INSTALL_CONSOLE,
        "manual": "Skip the reset &mdash; I have put the board in download mode "
                  "myself (hold <b>BOOT</b>, tap <b>RESET</b>, release BOOT). "
                  "Try this if connecting fails.",
        "cli": "make firmware-flash-elecrow-p4 PORT=/dev/ttyUSB0",
        "beta": "Consoles can't link over the radio on this board yet, and the "
                "browser console needs a TF card: the internal storage is too "
                "small for it.",
    },
    {
        # The Guition JC3248W535 (#202, ported 2026-08-18): the third board,
        # with its own CI matrix row, so the release publisher (which reads
        # THIS table) has an image to hand the card.
        "id": "guition_s3",
        "label": "Guition JC3248W535 3.5&Prime;",
        "chip": "ESP32-S3",
        "images": ("moybyte_guition_s3.bin",),
        "offset": 0x0,
        "baud": 460800,
        "done": "Done &mdash; the board is rebooting into this build.",
        "prep": "Plug into the board&rsquo;s USB-C port. It resets into the "
                "loader and back on its own.",
        "install": INSTALL_CONSOLE,
        "manual": "Skip the reset &mdash; I have put the board in download "
                  "mode myself (hold <b>BOOT</b>, tap <b>RST</b>, release "
                  "BOOT). Try this if connecting fails.",
        "cli": "make firmware-flash-guition-s3 PORT=/dev/ttyACM1",
    },
    {
        # The M5Stack CoreS3 SE with the Faces Gamepad3: the T-Deck's tier,
        # flashed over the S3's own USB-Serial/JTAG (`[flash] before =
        # "usb_reset"`).
        "id": "cores3",
        "label": "M5Stack CoreS3 SE",
        "chip": "ESP32-S3",
        "images": ("moybyte_cores3.bin",),
        "offset": 0x0,
        "baud": 460800,
        "done": "Done &mdash; the board is rebooting into this build.",
        "prep": "Plug into the board&rsquo;s USB-C port. It resets into the "
                "loader and back on its own.",
        "install": INSTALL_CONSOLE,
        "manual": "Skip the reset &mdash; I have put the board in download mode "
                  "myself (hold the <b>reset</b> button beside the USB port for "
                  "about 3&nbsp;s, until the green LED lights). Try this if "
                  "connecting fails.",
        "cli": "make firmware-flash-cores3 PORT=/dev/ttyACM0",
    },
    {
        # The Zero (Seeed XIAO ESP32-S3, #41): a build target since 2026-08-29.
        # HEADLESS -- no screen, no carts running on it. It is the store the
        # browser console pairs with, so whoever flashes it is holding a board
        # there is nothing to look at afterwards.
        #
        # Derives to (default_reset, hard_reset). It enumerates 303a:1001, the
        # PID esptool-js picks its JTAG reset path off, so the page drives it
        # into the loader and back out exactly as it does the Guition.
        "id": "xiao_zero",
        "label": "Seeed XIAO ESP32-S3 (Zero)",
        "chip": "ESP32-S3",
        "images": ("moybyte_zero.bin",),
        "offset": 0x0,
        "baud": 460800,
        "manual": "Skip the reset &mdash; I have put the board in download mode "
                  "myself (hold <b>BOOT</b> while you plug it in). Try this if "
                  "connecting fails.",
        "done": "Done &mdash; the board is rebooting into this build.",
        "prep": "This board has no screen. Plug it into its USB-C port; it "
                "resets into the loader and back on its own.",
        "install": "Installs Moybyte fresh. Erases the board&rsquo;s internal "
                   "storage, its carts and saves with it.",
        "self_update": "This board updates itself over Wi-Fi: open its page in a "
                       "browser and pick Update in its Settings.",
        "cli": "make firmware-flash-zero PORT=/dev/ttyACM0",
    },
    {
        # The C3 Zero: the Zero on an ESP32-C3 (firmware/esp32c3_zero), with
        # one app slot and no OTA, so a cable flash is its only update: the
        # card offers the install and the app image as it is (`update`).
        "id": "c3_zero",
        "label": "ESP32-C3 Zero",
        "chip": "ESP32-C3",
        "images": ("moybyte_c3_zero.bin",),
        "offset": 0x0,
        "baud": 460800,
        "manual": "Skip the reset &mdash; I have put the board in download mode "
                  "myself (hold <b>BOOT</b> while you plug it in). Try this if "
                  "connecting fails.",
        "done": "Done &mdash; the board is rebooting into this build.",
        "prep": "This board has no screen. Plug it into its USB-C port; it "
                "resets into the loader and back on its own.",
        "install": "Installs Moybyte fresh. Erases the board&rsquo;s internal "
                   "storage, its carts and saves with it.",
        "update": "Updates Moybyte and keeps the board&rsquo;s carts and saves. "
                  "The board fetches the browser console that fits once it is "
                  "online.",
        "cli": "make firmware-flash-c3-zero PORT=/dev/ttyACM0",
    },
]

# The entry sequences esptool-js 0.6.0 performs (its `main(mode)`): on a
# 303a:1001 port `default_reset` and `usb_reset` are both its USB-Serial/JTAG
# sequence, elsewhere `default_reset` is the classic DTR/RTS one.
ESPTOOL_JS_BEFORE = ("default_reset", "usb_reset", "no_reset")

# The exits the PAGE performs, as DTR/RTS line sequences in esptool's custom
# reset grammar (D = DTR, R = RTS, 1 asserted, 0 released, W = wait in ms),
# keyed by whether the port is the chip's own USB-Serial/JTAG. They are
# esptool's `HardReset`: RTS asserted with DTR released is the EN pulse on an
# auto-reset bridge and the chip reset on USB-Serial/JTAG. They are not handed
# to esptool-js because its 0.6.0 `after("hard_reset")` only ever RELEASES RTS
# -- it prints "Hard resetting via RTS pin..." and pulses nothing, which left a
# Waveshare P4 in the flasher stub with a dark screen (2026-11-11). A declared
# exit that is not here (esptool's `watchdog_reset`) is the human's.
USB_SERIAL_JTAG = "303a:1001"
HARD_RESET_LINES = {False: "D0|R1|W100|R0", True: "D0|R1|W200|R0|W200"}


def declared_boards():
    """{`[board] ota` id: that board's parsed board.toml}, for every board that
    declares a `[flash]` block.

    Derived rather than listed so board N+1 is described by its own file the
    day it lands.
    """
    from tools import board_config
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "firmware", "*", "board.toml"))):
        cfg = board_config.load(os.path.dirname(path))
        ota = (cfg.get("board") or {}).get("ota")
        if ota and "flash" in cfg:
            out[ota] = cfg
    return out


# site/os/'s first setup over the cable, which the flasher runs after a flash.
SETUP_JS = ("kept.js", "link.js", "improv.js", "setup.js")


def improv_boards():
    """The `[board] ota` ids whose image answers Improv Wi-Fi over its USB
    serial: the board's mpconfigboard.h defines MOY_IMPROV (the build routes
    the console through it where it does, tests/test_board_routing.py). The
    flasher runs the first setup on those after the flash
    (site/os/setup.js; docs/web_console_online_2026-11.md §2)."""
    from tools import board_config
    out = set()
    for path in sorted(glob.glob(os.path.join(ROOT, "firmware", "*", "board.toml"))):
        d = os.path.dirname(path)
        ota = (board_config.load(d).get("board") or {}).get("ota")
        for h in glob.glob(os.path.join(d, "boards", "*", "mpconfigboard.h")):
            if ota and re.search(r"^#define MOY_IMPROV\s+\(1\)", open(h, encoding="utf-8").read(), re.M):
                out.add(ota)
    return out


def reset_facts(cfg):
    """How the page resets one board, from its board.toml. -> dict.

    `reset`: the entry sequence esptool-js runs. `after`: the declared exit
    when the page performs it, else None. `after_lines`: that exit as a line
    sequence (HARD_RESET_LINES). `rest`: the `[serial]` line state the board
    rests in, which the page leaves on the port before it closes it; None for
    a board that declares none.

    The defaults are esptool's own, which is what the cable flash falls back to
    when a board declares neither. A board whose ENTRY sequence esptool-js
    cannot perform is not reset on the way out either: it is the same line and
    the same peripheral, so a page that cannot drive it in cannot drive it out.
    """
    flash = (cfg or {}).get("flash")
    serial = (cfg or {}).get("serial") or {}
    rest = ({"dtr": bool(serial["dtr"]), "rts": bool(serial["rts"])}
            if "dtr" in serial and "rts" in serial else None)
    facts = {"reset": "no_reset", "after": None, "after_lines": None, "rest": rest}
    if not flash:                        # no declaration to follow: touch nothing
        return facts
    before = str(flash.get("before", "default_reset"))
    after = str(flash.get("after", "hard_reset"))
    if before not in ESPTOOL_JS_BEFORE:
        return facts
    facts["reset"] = before
    if before != "no_reset" and after == "hard_reset":
        usb = str(serial.get("usb", "")).lower() == USB_SERIAL_JTAG
        facts["after"] = after
        facts["after_lines"] = HARD_RESET_LINES[usb]
    return facts


def downloads(board):
    """[(kind, file name)] the page offers for `board`: the install, and with
    `update` the merged image as it is."""
    from tools.store_image import install_name
    name = board["images"][0]
    out = [("install", install_name(name))]
    if board.get("update"):
        out.append(("update", name))
    return out


_DECLARED = declared_boards()
_IMPROV = improv_boards()
for _board in BOARDS:
    _board["improv"] = _board["id"] in _IMPROV
    # A card for a board that declares no cable flash at all gets the reading
    # that touches nothing -- the human does both ends -- rather than a guess.
    _board.update(reset_facts(_DECLARED.get(_board["id"])))
del _board


# The page's CONTENT mirrors README.md's "What's in it" -- same tiles, same
# claims, same order. Keep them in step: a feature that only exists in one of
# them is a bug. Each id names a tile tools/make_feature_tiles.py draws.
FEATURES = [
    ("windows", "Windows and processes",
     "The launcher, the editor and your game are all processes under one window "
     "manager: fullscreen on a handheld, overlapping windows on a desktop board."),
    ("editors", "Editors on the device",
     "Code, blocks, sprites, maps, scenes and music, on the board itself. "
     "Autosave with undo, and a crash opens the code at the failing line."),
    ("apps", "Apps",
     "Paint, Files, Notes, Storybook, Calc and Settings. Drawings and documents "
     "go into a shared store that carts can read."),
    ("languages", "Python and Lua",
     "Write carts in either language. The verbs are the same in both, so a cart "
     "ports line by line."),
    ("multiplayer", "Local multiplayer",
     "Two consoles in the same room find each other over ESP-NOW and play one "
     "game on two screens. No router, no cables."),
    ("pico8", "PICO-8 import",
     "Drop a <code>.p8</code> or <code>.p8.png</code> cart on the browser "
     "console and it becomes a Lua cart &mdash; art, map, sound and code "
     "&mdash; that opens in the editors."),
    ("folders", "Carts are folders",
     "A manifest, a script, sprites, a map and sounds. There is no build step: "
     "a folder in the cart store is a cart on the launcher."),
    ("updates", "Updates",
     "Signed over-the-air updates on a stable and a beta channel. If a new image "
     "doesn&rsquo;t boot, the board goes back to the one before."),
    ("browser", "In the browser",
     "The same console runs in a tab and keeps your carts there. A board can also "
     "serve it over WiFi, so a phone or laptop edits that board&rsquo;s carts."),
    ("compiled", "Compiled carts",
     "C, C++ or Rust compiled to WebAssembly instead of Python or Lua. A board "
     "runs it natively for its own chip; the browser console runs it on the "
     "browser&rsquo;s own engine. Doom and Jet Teapot are compiled carts."),
    ("getcarts", "Get Carts",
     "The console&rsquo;s store installs carts other people publish, over WiFi "
     "on a board or in the browser, showing each cart&rsquo;s licence before it "
     "fetches. The catalogue is moybyte-org/carts."),
    ("yours", "Make it yours",
     "Wallpapers &mdash; a cart can be one, running live &mdash; window themes "
     "and the system&rsquo;s icons are all editable on the console."),
]
FEATURE_SRC = os.path.join(ROOT, "docs", "media", "features")
TILE_W = 256


def tile_frames(name):
    """Frames in a tile's mask sheet, read from the PNG header's width."""
    import struct
    with open(os.path.join(FEATURE_SRC, name + ".png"), "rb") as f:
        head = f.read(24)
    return struct.unpack(">I", head[16:20])[0] // TILE_W


TARGETS = [
    ("LilyGO T-Deck Plus", "ESP32-S3",
     "320&times;240 handheld with keyboard, trackball and touch."),
    ("Waveshare ESP32-P4 7B", "ESP32-P4",
     "7&Prime; 1024&times;600 touch screen, windowed desktop."),
    ("Guition JC8012P4A1C", "ESP32-P4",
     "10.1&Prime; 1280&times;800 touch screen, the same desktop as the "
     "Waveshare."),
    ("Elecrow CrowPanel Advance 10.1&Prime;", "ESP32-P4",
     "10.1&Prime; 1024&times;600 touch screen, the same desktop as the "
     "Waveshare."),
    ("Guition JC3248W535", "ESP32-S3",
     "3.5&Prime; 320&times;480 touch screen, held upright."),
    ("M5Stack CoreS3 SE", "ESP32-S3",
     "2&Prime; 320&times;240 touch screen with a gamepad, the T-Deck's "
     "console."),
    ("Seeed XIAO ESP32-S3", "ESP32-S3",
     "No screen: it stores carts and serves the browser console over WiFi."),
    ("Browser", "WebAssembly",
     "MicroPython and the same C drawing code, compiled to wasm. It is what "
     "runs on this page."),
    ("PC simulator", "Python + C",
     "The same modules the firmware freezes, running on your computer."),
]


def moy_mark(pal, scale=3, size=None, bg=None):
    """The Moy mascot as a PNG data URI, rendered from the system's OWN icon art
    (runtime/shell/chrome.py's _ICON_ART["moy"], 16x16, hex chars = MOY64 indices),
    each art pixel `scale` pixels, centred on a `size`-pixel square (default
    the art's own) filled with `bg` (#rrggbb; default transparent).
    Read out of the source text rather than imported: chrome.py pulls in the whole
    surface stack, and this script must stay importable with nothing installed."""
    import re, struct, zlib
    path, = glob.glob(os.path.join(ROOT, "runtime", "**", "chrome.py"), recursive=True)
    src = open(path, encoding="utf-8").read()
    m = re.search(r'"moy":\s*\((.*?)\)\s*,', src, re.S)
    if not m:
        return ""
    rows = re.findall(r'"([.0-9a-f]{16})"', m.group(1))
    if len(rows) != 16:
        return ""
    w = h = size or 16 * scale
    off = (w - 16 * scale) // 2
    clear = bytes((int(bg[1:3], 16), int(bg[3:5], 16), int(bg[5:7], 16), 255)) if bg else b"\x00" * 4
    px = bytearray()
    for y in range(h):
        px.append(0)                                   # PNG filter: none
        for x in range(w):
            ay, ax = y - off, x - off
            ch = rows[ay // scale][ax // scale] if 0 <= ay < 16 * scale and 0 <= ax < 16 * scale else "."
            if ch == ".":
                px += clear
                continue
            r, g, b = [int(pal[int(ch, 16)][i:i + 2], 16) for i in (1, 3, 5)]
            px += bytes((r, g, b, 255))
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(px), 9))
           + chunk(b"IEND", b""))
    import base64
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def favicon_ico(pal):
    """favicon.ico, beside the page: Moy at 16, 32 and 48 pixels (an art pixel
    1, 2 and 3 of them, transparent round him), each a PNG entry. A file, not
    a data: URI, so that what fetches /favicon.ico finds him too."""
    import base64, struct
    pngs = [base64.b64decode(moy_mark(pal, k).split(",", 1)[1]) for k in (1, 2, 3)]
    at = 6 + 16 * len(pngs)
    entries = b""
    for k, png in zip((1, 2, 3), pngs):
        entries += struct.pack("<BBBBHHII", 16 * k, 16 * k, 0, 0, 1, 32, len(png), at)
        at += len(png)
    return struct.pack("<HHH", 0, 1, len(pngs)) + entries + b"".join(pngs)


def place_image(blob, rel, out, shared=None):
    """Write the image `blob` and its gzip at `rel` under `out` and return the
    url the page names it by, relative to the page. With `shared` (the site
    this one is published under), the image goes there instead: one `shared`
    already holds byte for byte is named where it is, one it lacks is written
    there, and only one it holds with other bytes (a release read at another
    moment) is written under `out`."""
    held = None
    if shared is not None and os.path.exists(os.path.join(shared, rel)):
        with open(os.path.join(shared, rel), "rb") as f:
            held = f.read() == blob
    path = os.path.join(shared if shared is not None and held is not False else out, rel)
    if not held:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(blob)
    if not os.path.exists(path + ".gz"):
        with gzip.open(path + ".gz", "wb", compresslevel=9) as f:
            f.write(blob)
    return os.path.relpath(path, out).replace(os.sep, "/")


def publish_image(board, folder, out, variant, vlabel, shared=None):
    """Copy one board's downloads for one variant into the site (place_image:
    `shared` is the site whose images it names). -> [record].

    A record is what site/flash.js reads to flash it: where the file is (and
    its gzip, which the page fetches and inflates: an install is mostly
    erased flash), how big it should be, what it should hash to, and the
    board's own write parameters. `pick` is the build's key, the variant's
    name for the install and with "_update" for an update.
    """
    found = [(kind, name) for kind, name in downloads(board)
             if os.path.exists(os.path.join(folder, name))]
    if not found:
        return []

    def sidecar(name):
        path = os.path.join(folder, name)
        if not os.path.exists(path):
            return {}
        try:
            return json.load(open(path, encoding="utf-8"))
        except ValueError:
            return {}                        # a corrupt sidecar is not fatal

    source = sidecar("source.json")
    # The OTA manifest, when the fetch came from a release: the build's human
    # version string, which source.json carries too.
    ota = sidecar("manifest.json")
    # Variant in the PATH, so two channels' images can sit side by side under
    # the same board without one overwriting the other.
    records = []
    for kind, name in found:
        blob = open(os.path.join(folder, name), "rb").read()
        url = place_image(blob, os.path.join("firmware", variant, board["id"], name),
                          out, shared)
        records.append({
            "id": board["id"],
            "label": board["label"],
            "chip": board["chip"],
            "variant": variant,
            "variant_label": vlabel,
            "kind": kind,
            "pick": variant if kind == "install" else variant + "_update",
            "note": board[kind],
            "file": name,
            "url": url,
            "gz": url + ".gz",
            "size": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "offset": board["offset"],
            "baud": board["baud"],
            "reset": board["reset"],
            "after": board["after"],
            "after_lines": board["after_lines"],
            "rest": board["rest"],
            "done": board["done"],
            "improv": board["improv"],
            # Provenance: the page states which build it is about to write, so
            # "the latest build" is checkable rather than a claim.
            "commit": source.get("commit", ""),
            "built": source.get("built", ""),
            # What the DEVICE will call this once it is running -- the same
            # string the update screen shows, so the page and the board agree.
            "version": ota.get("label") or source.get("label") or "",
        })
    return records


def firmware(src, out, prefer=None, shared=None):
    """Publish every available build of every board, and describe them
    (`shared`: publish_image's).

    `src` is tools/fetch_ci_firmware.py's output. Two layouts are accepted:

        <src>/<variant>/<board>/...    one subtree per VARIANTS entry
        <src>/<board>/...              the older single-channel layout

    The flat one is read as `stable`, so a checkout that ran the fetch tool the
    old way still builds a working page with one channel.

    A board with nothing anywhere is not an error -- the firmware workflow is
    dispatched by hand, artifacts expire, and the page renders the gap honestly.

    Each card gets "builds" (every variant that had an image) and "fw" (the
    first of them, which is what the page defaults to and what the older
    single-build code paths still read). `prefer` names the variant that goes
    first when a board has it -- a channel's site defaults to its own build.
    """
    cards = []
    for board in BOARDS:
        builds = []
        for variant, vlabel, _tag, _note in VARIANTS:
            folder = os.path.join(src, variant, board["id"])
            if not os.path.isdir(folder):
                continue
            builds += publish_image(board, folder, out, variant, vlabel, shared)
        if not builds:
            # The single-channel layout: no variant subtrees, board folders at the top.
            folder = os.path.join(src, board["id"])
            if os.path.isdir(folder):
                builds += publish_image(board, folder, out, VARIANTS[0][0], VARIANTS[0][1],
                                        shared)
        builds.sort(key=lambda b: (b["variant"] != prefer, b["kind"] != "install"))
        cards.append(dict(board, builds=builds, fw=builds[0] if builds else None))
    return cards


def when(stamp):
    """2026-07-29T19:39:21Z -> 29 Jul 2026 (and anything odd -> as given)."""
    try:
        d = datetime.datetime.strptime(stamp[:10], "%Y-%m-%d")
    except (TypeError, ValueError):
        return stamp or "an unrecorded date"
    return "%d %s %d" % (d.day, d.strftime("%b"), d.year)


def size_mb(n):
    return "%.1f MB" % (n / 1048576.0)


FONT = os.path.join(HERE, "petme128.woff2")


def font_face(url=None):
    """The system's own font as the display face. site/petme128.woff2 (FONT)
    is the petme128 8x8 glyph set (MicroPython, MIT -- THIRD_PARTY.md)
    rendered as a webfont; inlined so the page stays one self-contained file,
    or at `url` for a page that keeps it beside itself."""
    import base64
    if not os.path.exists(FONT):
        return ""
    if url is None:
        url = "data:font/woff2;base64," + base64.b64encode(open(FONT, "rb").read()).decode("ascii")
    return ("@font-face{font-family:'Petme128';font-display:swap;"
            "src:url(%s) format('woff2')}" % url)


# The at-a-glance list beside the hero. Dots are role colours (ok / wip / warn).
STATUS = [
    ("ok", "Eight boards", "ESP32-S3, ESP32-P4 and ESP32-C3"),
    ("ok", "Editors", "on the device itself"),
    ("ok", "OTA updates", "stable and beta"),
    ("ok", "In the browser", "nothing to install"),
]

SPEC = "https://spec.moybyte.com/"


def kind_choice(c, builds):
    """A card's first choice: two large radio cards, Update and Fresh install,
    neither picked (a page cannot tell what a board runs before it connects),
    and under them, where the site carries more than one channel, the channel
    as a small switch, the card's first build's picked. Radios, so a page with
    no script, a phone and a keyboard all choose with them."""
    cid = c["id"]
    rows = []
    for kind in ("update", "install"):
        title, line = KINDS[kind]
        rows.append('<label class="kind k-%s"><input type="radio" name="kind-%s" value="%s">'
                    '<span class="kt">%s</span><span class="kl">%s</span></label>'
                    % (kind, cid, kind, title, line))
    out = ['<fieldset class="kinds"><legend>What to do</legend>%s</fieldset>' % "".join(rows)]
    chans = []
    for b in builds:
        if b["variant"] not in [v for v, _l, _ver in chans]:
            chans.append((b["variant"], b["variant_label"], b["version"]))
    if len(chans) > 1:
        out.append('<fieldset class="chan flashonly"><legend>Channel</legend>%s</fieldset>' % "".join(
            '<label><input type="radio" name="chan-%s" value="%s"%s> %s%s</label>'
            % (cid, v, " checked" if i == 0 else "", label,
               ' <span class="ver">%s</span>' % ver if ver else "")
            for i, (v, label, ver) in enumerate(chans)))
    return "".join(out)


def choice_css():
    """The CSS that shows a card's lines for the kind and channel picked, and
    none of a kind until one is (`kind_choice`), and on a board that updates
    itself, nothing a cable flash uses while Update is picked: `:has`, so
    with no script."""
    rules = [".board:not(:has(.kinds input:checked)) [data-kind]{display:none}",
             ".board:has(.kinds input[value=update]:checked) [data-kind=install],"
             ".board:has(.kinds input[value=install]:checked) [data-kind=update]{display:none}"]
    rules.append(".board.selfup:has(.kinds input[value=update]:checked) .flashonly{display:none}")
    for v in VARIANTS:
        rules.append(".board:has(.chan input[value=%s]:checked) [data-chan]:not([data-chan=%s])"
                     "{display:none}" % (v[0], v[0]))
    return "\n".join(rules)


def flash_cards(cards):
    """The board cards for the flash section -- one per BOARDS entry."""
    out = []
    for c in cards:
        fw = c["fw"]
        li = ['<li class="board" data-board="%s"><h3>%s%s</h3><p class="chip">%s</p>'
              % (c["id"], c["label"],
                 ' <span class="beta">beta</span>' if c.get("beta") else "",
                 c["chip"])]
        if c.get("beta"):
            li.append('<p class="betanote"><b>Beta:</b> %s</p>' % c["beta"])
        if not fw:
            li.append('<p class="fwmeta">no published build</p>'
                      '<p>CI has not left a live image for this board &mdash; the '
                      'firmware workflow is dispatched by hand and its artifacts '
                      'expire. Build and flash it from a checkout:</p>'
                      '<pre>%s</pre>' % c["cli"])
            out.append("\n".join(li) + "</li>")
            continue
        builds = c["builds"]
        li.append(kind_choice(c, builds))
        # One meta line, note and download link PER build, each tagged with its
        # kind and channel: the page's CSS shows the ones the choice picked
        # (`choice_css`), with no script, and hides all of them until a kind is.
        tag = lambda b: 'data-kind="%s" data-chan="%s"' % (b["kind"], b["variant"])
        for b in builds:
            bits = ["Built " + when(b["built"])]
            if b["commit"]:
                bits.append("<code>%s</code>" % b["commit"][:7])
            bits.append("%s &rarr; 0x%x" % (size_mb(b["size"]), b["offset"]))
            li.append('<p class="fwmeta" %s>%s</p>' % (tag(b), " &middot; ".join(bits)))
        cable_update = any(b["kind"] == "update" for b in builds)
        if not cable_update:
            # Its Update is the board's own, over Wi-Fi: picked, the card is
            # the choice and the note, and what only a cable flash uses goes
            # (`flashonly`, choice_css).
            li[0] = li[0].replace('class="board"', 'class="board selfup"', 1)
            li.append('<p class="fwnote selfup" data-kind="update">%s</p>'
                      % c.get("self_update", SELF_UPDATE))
        li.append("<p%s>%s</p>" % ("" if cable_update else ' data-kind="install"', c["prep"]))
        for b in builds:
            li.append('<p class="fwnote" %s>%s</p>' % (tag(b), b["note"]))
        dls = "".join(
            '<a class="btn dl" %s href="%s" download>Download the .bin</a>' % (tag(b), b["url"])
            for b in builds)
        li.append('<p class="confirm flashonly" hidden></p><p class="act flashonly">'
                  '<button class="btn pri go" type="button">Flash this board</button>'
                  '<button class="btn quiet nogo" type="button" hidden>Cancel</button>'
                  '%s</p>' % dls)
        # An older VERSION is not baked into the site (CORS -- see VARIANTS), so
        # the way back to one is a file the person has: same offset, same
        # parameters, same flasher.
        li.append('<details class="older flashonly"><summary>Flash a different version'
                  '</summary><p>Have this board\'s <code>%s-*.bin</code> from '
                  'another version? Choose it here.</p>'
                  '<label class="file"><input type="file" accept=".bin"></label>'
                  '</details>' % c["id"])
        if c["manual"]:
            li.append('<label class="erase manual flashonly"><input type="checkbox">'
                      '<span>%s</span></label>' % c["manual"])
        li.append('<div class="flashonly"><p class="state"></p><div class="prog" hidden><i></i></div>'
                  '<pre class="log" hidden></pre></div>')
        out.append("\n".join(li) + "</li>")
    return "\n".join("      " + line for line in "\n".join(out).split("\n"))


def provenance():
    """(release name, commit, commit date) of the tree this script is in, for a
    channel banner. Any of them can be "" (no git, a tarball). The name is the
    newest release whose notes the tree holds: a channel's FIRMWARE_NAME is
    the last one dev took from master, since make release names master's alone."""
    names = release_notes.names()
    name = names[0] if names else ""
    try:
        commit, stamp = subprocess.run(
            ["git", "-C", ROOT, "log", "-1", "--format=%H %cI"], check=True,
            capture_output=True, text=True).stdout.split()
    except (OSError, subprocess.CalledProcessError, ValueError):
        commit, stamp = "", ""
    return name, commit, stamp


def channel_banner(channel, up="../"):
    """The strip a channel's page opens with: which build this is, that it is
    not the release, and the way back to the stable site (`up` from this
    page)."""
    ch = CHANNELS[channel]
    name, commit, stamp = provenance()
    bits = ["<b>%s</b>" % ch["label"]]
    if name:
        bits.append("after %s" % name)
    if commit:
        bits.append("<code>%s</code>" % commit[:7])
    if stamp:
        bits.append(when(stamp))
    return ('<div class="chbar" role="note"><div class="wrap">'
            '<span>%s &mdash; %s.</span>'
            '<a href="%s">Stable site &rarr;</a></div></div>\n'
            % (" &middot; ".join(bits), ch["note"], up))


# The page's colour scheme is ONE attribute, <html data-scheme="dark|light">,
# and everything with a scheme reads it: the page's roles (the CSS), the still
# shown before the start (its <picture>'s night source) and the console's
# ?scheme= (startQuery). It is the visitor's switch where they flipped it,
# remembered in this browser, else the system's scheme, followed live. Without
# script the CSS and the <picture> follow the system's scheme alone. SCHEME_HEAD
# runs before the first paint, so a remembered Day never flashes Night.
SCHEME_KEY = "moybyte-site-scheme"
SCHEME_HEAD_JS = r"""(function () {
  var s = null;
  try { s = localStorage.getItem("%s"); } catch (e) {}
  if (s !== "dark" && s !== "light")
    s = window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches
      ? "light" : "dark";
  document.documentElement.dataset.scheme = s;
})();""" % SCHEME_KEY
SCHEME_HEAD = "<script>\n%s\n</script>" % SCHEME_HEAD_JS

# The switch in the top bar: it names the scheme it switches to. A flip back to
# the system's scheme forgets the choice, so the page follows the system again.
# Each change is announced as a `moyscheme` event (the console reloads on it).
SCHEME_JS = r"""// THE COLOUR SCHEME (see SCHEME_HEAD in site/build.py).
var schemeBtn = document.getElementById("scheme");
var systemLight = window.matchMedia ? matchMedia("(prefers-color-scheme: light)") : null;
function systemScheme() { return systemLight && systemLight.matches ? "light" : "dark"; }
function scheme() { return document.documentElement.dataset.scheme; }
function showScheme() {
  var night = scheme() === "dark";
  var to = night ? "Day" : "Night";
  schemeBtn.innerHTML = (night ? "☀" : "☾") + "<span> " + to + "</span>";
  schemeBtn.setAttribute("aria-label", "Switch to " + to.toLowerCase() + " colours");
  var src = document.getElementById("still-night");
  if (src) src.media = night ? "all" : "not all";
}
function setScheme(s) {
  if (s === scheme()) return;
  document.documentElement.dataset.scheme = s;
  showScheme();
  document.dispatchEvent(new Event("moyscheme"));
}
schemeBtn.addEventListener("click", function () {
  var s = scheme() === "dark" ? "light" : "dark";
  try {
    if (s === systemScheme()) localStorage.removeItem("%s");
    else localStorage.setItem("%s", s);
  } catch (e) {}
  setScheme(s);
});
if (systemLight && systemLight.addEventListener)
  systemLight.addEventListener("change", function () {
    var kept = null;
    try { kept = localStorage.getItem("%s"); } catch (e) {}
    if (kept !== "dark" && kept !== "light") setScheme(systemScheme());
  });
schemeBtn.hidden = false;
showScheme();
""" % (SCHEME_KEY, SCHEME_KEY, SCHEME_KEY)


def scheme_script():
    """The scheme as one script file, for a page whose policy runs no inline
    script: loaded in its <head>, it sets the scheme before the first paint
    and wires the switch once the top bar is there."""
    return '%s\ndocument.addEventListener("DOMContentLoaded", function () {\n%s});\n' % (
        SCHEME_HEAD_JS, SCHEME_JS)


# The script that runs the console in the hero; emitted only when there is a
# player to run.
CONSOLE_JS = r"""// THE CONSOLE. Nothing of it is loaded until the visitor starts it: the stage
// holds a still (captured from the built player at site-build time) and no
// iframe, so the wasm is not fetched. The start is a click on the still (a
// button, so Enter too) or on the hero's own button. It is ONE console, which
// lays itself out from the room its frame gives it (page_core.html, THE
// GLASS): the desk where the frame holds 1024x600, the handheld below that, a
// phone's upright console on a phone. One iframe, so only one wasm VM is ever live.
var stage = document.getElementById("stage");
var still = document.getElementById("still");
var expand = document.getElementById("expand");
var shrink = document.getElementById("shrink");
// A phone's frame is the upright handheld's 2:3, the Guition S3's glass: the
// console draws its game in the top and its touch pad under it. A wider
// page's is the desk's. Idle, the stage is the still's.
var PHONE = window.matchMedia("(max-width: 700px)");
function aspect() {
  return !stage.classList.contains("idle") && PHONE.matches ? "2 / 3" : "1024 / 600";
}
// What the console is asked to start as. On the desk it opens Star Catcher's
// Editor as a window with the game playing in its Game pane, the picture the
// still shows; in console mode (a frame without the desk's room) a visit
// lands on the home, so `only=desk` (web_boot.page_start). The page's colour
// scheme rides along so a first-run console wears Moy Night or Moy Day to
// match this page, and a flip of the page's switch restarts a running console
// in the new one.
function startQuery() {
  return "?edit=moybyte.star_catcher.moy&tab=code&play=1&only=desk"
    + "&scheme=" + document.documentElement.dataset.scheme;
}
// The stage is the console's aspect ratio PLUS the height the player page needs
// besides its canvas (title, the saved-in-this-browser bar): the player reports
// that height as it lays out, so the canvas fills the stage's width and the
// player's document never outgrows the frame (no scrollbar, nothing cut off).
// Until it reports, the guess below holds the place.
var chrome = 90;
function sizeStage() {
  if (stage.classList.contains("big")) {
    stage.style.aspectRatio = "auto";
    stage.style.height = "";
    return;
  }
  var p = aspect().split("/");
  var ratio = parseFloat(p[0]) / parseFloat(p[1]);
  // Idle, the stage is the still alone; the player's chrome joins it at the start.
  var h = Math.ceil((stage.clientWidth - 2) / ratio) +
    (stage.classList.contains("idle") ? 0 : chrome) + 2;
  stage.style.aspectRatio = "auto";
  stage.style.height = h + "px";
}
window.addEventListener("message", function (e) {
  var f = stage.querySelector("iframe");
  if (!f || e.source !== f.contentWindow || !e.data) return;
  // The player's first frame (the boot animation's): the still has done its job.
  if (e.data.moyLive) stage.classList.add("live");
  if (typeof e.data.moyChrome !== "number") return;
  chrome = e.data.moyChrome;
  sizeStage();
});
window.addEventListener("resize", sizeStage);
if (PHONE.addEventListener) PHONE.addEventListener("change", sizeStage);
function show() {
  stage.classList.remove("idle");
  expand.hidden = false;
  // The still is the desk's; a phone's handheld has none to hold the place.
  if (PHONE.matches) stage.classList.add("live");
  sizeStage();
  // Replace the IFRAME only -- the close button is a child of the stage too, and
  // clearing innerHTML (what this used to do) would take it with them.
  var old = stage.querySelector("iframe");
  if (old) old.parentNode.removeChild(old);
  var f = document.createElement("iframe");
  f.setAttribute("title", "The Moybyte console");
  f.setAttribute("allow", "autoplay; screen-wake-lock");
  f.setAttribute("allowfullscreen", "");
  f.src = "player/index.html" + startQuery();
  stage.appendChild(f);
}
document.addEventListener("moyscheme", function () {
  if (stage.classList.contains("idle")) return;
  stage.classList.remove("live");
  show();
});
function start() {
  if (stage.classList.contains("idle")) show();
}
still.addEventListener("click", start);
document.getElementById("go").addEventListener("click", function () {
  start();
  stage.scrollIntoView({ behavior: "smooth", block: "center" });
});
sizeStage();

// EXPAND. The class is what actually resizes the player (a fixed overlay, which
// every browser has); real fullscreen is requested on top where it exists, for
// the browser chrome. No manual resize event is needed: resizing the iframe
// element fires `resize` inside its own document, which is what the player's
// fit() listens to, so the console rescales to whatever it is given.
function fsEl() {
  return document.fullscreenElement || document.webkitFullscreenElement || null;
}
function big(on) {
  stage.classList.toggle("big", on);
  document.body.classList.toggle("noscroll", on);
  sizeStage();
}
expand.addEventListener("click", function () {
  big(true);
  var req = stage.requestFullscreen || stage.webkitRequestFullscreen;
  // iOS Safari has no element fullscreen; the overlay above is already the
  // whole viewport there, so a rejection changes nothing the user can see.
  if (req) { try { Promise.resolve(req.call(stage)).catch(function () {}); } catch (e) {} }
});
function collapse() {
  var exit = document.exitFullscreen || document.webkitExitFullscreen;
  if (fsEl() && exit) { try { exit.call(document); } catch (e) {} }
  big(false);
}
shrink.addEventListener("click", collapse);
// Esc in real fullscreen is handled by the browser, which then fires this --
// so the overlay comes down with it instead of stranding a fixed black box.
document.addEventListener("fullscreenchange", function () { if (!fsEl()) big(false); });
document.addEventListener("webkitfullscreenchange", function () { if (!fsEl()) big(false); });
document.addEventListener("keydown", function (e) {
  if (e.key === "Escape" && stage.classList.contains("big")) collapse();
});

"""


STILL_ALT = ("The Moybyte desktop with Star Catcher open in the editor's window, "
             "its code beside the game playing")


# The stylesheet every page of the site shares (the home page, the dev site and
# My consoles, tools/os_site.py): the colours, the type, the top bar, buttons,
# fields, cards, notices and the footer. A page adds only its own parts.
SITE_CSS = """/* Every colour below is a role of the OS's Moy theme, read from
   native/moy_ui/themes/moy.json: Night (dark) is the default, Day (light) is
   html[data-scheme=light] (SCHEME_HEAD in site/build.py), or the system's
   light scheme where no script set the attribute. See SITE_ROLES. */
:root{%(roles_dark)s
  %(night)s
  --w:70rem;
  --sans:ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace;
}
@media (prefers-color-scheme: light){
  :root:not([data-scheme]){%(roles_light)s}
}
:root[data-scheme="light"]{%(roles_light)s}
%(font)s
*{box-sizing:border-box}
[hidden]{display:none !important}
html{-webkit-text-size-adjust:100%%;scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--body);font:16px/1.62 var(--sans)}
.wrap{width:100%%;max-width:var(--w);margin:0 auto;padding:0 24px}
a{color:var(--link);text-decoration-thickness:1px;text-underline-offset:2px}
h1,h2,h3{color:var(--ink);line-height:1.25}
/* --- pixel-native display type: the system's own font ---------------------- */
.px{font-family:'Petme128',var(--mono);letter-spacing:.02em}
/* --- top bar --------------------------------------------------------------- */
nav{position:sticky;top:0;z-index:9;background:var(--bg);border-bottom:1px solid var(--line)}
nav .wrap{display:flex;align-items:center;gap:18px;height:52px}
nav .brand{font-size:19px;color:var(--ink);text-decoration:none}
nav .brand em{font-style:normal;color:var(--accent)}
nav .sp{flex:1}
nav a.l{color:var(--body);text-decoration:none;font-size:14px}
nav a.l:hover{color:var(--accent)}
/* The page's buttons: the scheme switch, and the console's Full screen. */
nav .scheme,.exp{appearance:none;border:1px solid var(--line);background:var(--surface);
  color:var(--ink);font:14px/1 var(--sans);padding:6px 10px;cursor:pointer;white-space:nowrap}
nav .scheme:hover,.exp:hover{border-color:var(--accent);color:var(--accent)}
nav .scheme:focus-visible,.exp:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
nav .brand,nav a.l{white-space:nowrap}
nav a.l[aria-current]{color:var(--accent)}
/* Narrow: the section anchors are one scroll away anyway, and GitHub is the
   footer's Source, so a phone's bar is the brand, My consoles (a page of its
   own, where a phone's visitor goes) and the scheme switch. On My consoles
   itself its link is the page it is on, so it goes too. Narrower still, the
   brand is smaller, and on the narrowest phones the switch is its icon alone. */
@media (max-width:640px){
  nav .wrap{gap:12px}
  nav .brand{font-size:16px}
  nav a.l:not([href="/console/"]){display:none}
}
@media (max-width:380px){.wrap{padding:0 16px} nav .wrap{gap:10px} nav .brand{font-size:14px}}
@media (max-width:350px){nav .scheme span{display:none}}
.eyebrow{font:12px/1 var(--mono);letter-spacing:.16em;text-transform:uppercase;
  color:var(--muted);margin:0 0 14px}
h1{margin:0;font-size:clamp(24px,3.2vw,36px);line-height:1.35}
h1 em{font-style:normal;color:var(--accent)}
.btns{display:flex;flex-wrap:wrap;gap:10px;margin:22px 0 0}
.btn{display:inline-block;padding:9px 16px;border:1px solid var(--line);
  background:var(--surface);color:var(--ink);text-decoration:none;font-size:15px}
.btn:hover{border-color:var(--accent);color:var(--accent)}
.btn:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.btn.pri{background:var(--accent);border-color:var(--accent);color:var(--pri-ink);font-weight:600}
.btn.pri:hover{filter:brightness(1.08);color:var(--pri-ink)}
/* --- the mascot ------------------------------------------------------------ */
.moy{image-rendering:pixelated;vertical-align:-4px}
nav .moy{width:22px;height:22px;margin-right:9px}
.k{font:12px/1 var(--mono);letter-spacing:.16em;text-transform:uppercase;
  color:var(--muted);margin:0 0 12px}
/* --- sections -------------------------------------------------------------- */
section{padding:52px 0 0}
section > .wrap > h2{margin:0;font-size:clamp(22px,3vw,30px)}
.slead{margin:10px 0 0;max-width:60ch;color:var(--muted)}
.chbar{background:var(--warn);color:var(--pri-ink);font-size:14px}
.chbar .wrap{display:flex;flex-wrap:wrap;gap:4px 18px;justify-content:space-between;padding:8px 24px}
.chbar a{color:inherit;font-weight:600}
.chbar code{background:none;color:inherit;border-color:currentColor}
.warnbox,.notice{color:var(--warn);border:1px solid var(--warn);padding:10px 14px;margin:12px 0 0}
.notice{color:var(--ink);border-color:var(--line);background:var(--surface)}
/* --- card grids ------------------------------------------------------------ */
.cards{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));
  margin:24px 0 0;padding:0;list-style:none}
.cards li{background:var(--surface);border:1px solid var(--line);padding:16px 18px}
.cards h3{margin:0 0 7px;font-size:15px;color:var(--accent)}
.cards p{margin:0;font-size:14px;color:var(--body)}
.cards .chip{display:inline-block;margin:0 0 7px;padding:2px 8px;font:11px/1.5 var(--mono);
  letter-spacing:.08em;text-transform:uppercase;color:var(--muted);
  background:var(--bg);border:1px solid var(--line)}
.act{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 0}
.act .btn{font-size:14px;padding:7px 13px}
button.btn{appearance:none;cursor:pointer;font-family:inherit}
button.btn:disabled{opacity:.45;cursor:default;filter:none}
.state{margin:11px 0 0;font-size:13px;color:var(--ink);min-height:1.3em}
.state.ok{color:var(--ok)} .state.warn,.state.bad{color:var(--warn)} .state.wip{color:var(--wip)}
/* --- fields, and the first setup's forms (site/os/setup.js) ---------------- */
.field{font:15px var(--sans);color:var(--ink);background:var(--surface);
  border:1px solid var(--field);border-radius:0;padding:8px 10px;min-width:0}
.field:focus-visible{outline:2px solid var(--accent);outline-offset:-1px}
div.setup > .btn{margin:12px 12px 0 0;font-size:14px;padding:7px 13px}
form.setup{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 0}
form.setup .note{flex:1 0 100%%;margin:0;font-size:14px;color:var(--muted)}
form.setup .field{flex:1 1 12rem}
form.manage{display:grid;gap:12px}
form.manage fieldset{display:flex;flex-wrap:wrap;gap:8px;margin:0;min-width:0;
  padding:8px 12px 12px;border:1px solid var(--line)}
form.manage legend{padding:0 4px;font-size:14px;font-weight:600;color:var(--ink)}
form.manage .help{flex:1 0 100%%;margin:0;font-size:13px;color:var(--muted)}
form.manage .go{display:flex;flex-wrap:wrap;gap:8px}
form.manage .go .btn{font-size:14px;padding:7px 13px}
ul.did{margin:12px 0 0;padding:0 0 0 1.2em;list-style:disc;font-size:14px;color:var(--ink)}
.cards ul.did li,ul.did li{display:list-item;margin:3px 0;padding:0;border:0;background:none}
details.boardlog{margin:14px 0 0}
details.boardlog summary{cursor:pointer;width:max-content;font:12px/1.6 var(--mono);
  letter-spacing:.16em;text-transform:uppercase;color:var(--muted)}
details.boardlog summary:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
details.boardlog pre{margin:8px 0 0;padding:10px 12px;max-height:18rem;overflow-y:auto;
  font-size:12px;line-height:1.55;white-space:pre-wrap;overflow-wrap:anywhere}
details.boardlog .btn{margin:8px 0 0;padding:5px 12px;font-size:13px}
pre{background:var(--surface);border:1px solid var(--line);padding:16px 18px;
  overflow-x:auto;font:13px/1.7 var(--mono);color:var(--ink);margin:20px 0 0}
pre .c{color:var(--muted)}
code{font:.92em var(--mono);background:var(--surface);border:1px solid var(--line);padding:1px 5px}
/* --- what's new: a release's notes (whats_new) ----------------------------- */
.shots{grid-template-columns:repeat(auto-fill,minmax(min(330px,100%%),1fr))}
.shots li{padding:0;display:flex;flex-direction:column}
.shots .glass{display:flex;justify-content:center;background:var(--night-bg);
  border-bottom:1px solid var(--line)}
.shots img{display:block;width:320px;max-width:100%%;height:auto;image-rendering:pixelated}
.shots h3{margin:14px 18px 6px}
.shots p{margin:0 18px 16px}
.shots .film{position:relative;aspect-ratio:16/9}
.shots .film img{width:100%%;height:100%%;object-fit:cover;image-rendering:auto}
.shots .film iframe{width:100%%;height:100%%;border:0}
.shots .film button{display:block;width:100%%;padding:0;border:0;background:none;cursor:pointer}
.shots .film button[hidden]{display:none}
.shots .film button:focus-visible{outline:3px solid var(--accent);outline-offset:-3px}
.shots .film i{position:absolute;inset:0;margin:auto;width:64px;height:64px;border-radius:50%%;
  background:rgba(0,0,0,.72);border:2px solid #fff}
.shots .film i::after{content:"";position:absolute;left:24px;top:18px;
  border:solid transparent;border-width:12px 0 12px 20px;border-left-color:#fff}
.shots .film button:hover i{background:var(--accent)}
.shots .said{margin-top:auto;color:var(--muted);font-size:13px}
ul.news{margin:22px 0 0;padding:0 0 0 1.2em;max-width:62ch}
ul.news li{margin:0 0 10px}
ul.news b{color:var(--ink)}
@media (min-width:900px){ul.news{columns:2;column-gap:40px;max-width:none}
  ul.news li{break-inside:avoid}}
.more{margin:20px 0 0}
time{white-space:nowrap}
.release{padding:40px 0 0}
.release h2{margin:0;font-size:clamp(20px,2.6vw,26px)}
footer{margin:64px 0 0;border-top:1px solid var(--line);padding:24px 0 44px;
  color:var(--muted);font-size:13px}
footer a{margin-right:4px}
"""


def site_css(font_url=None):
    """SITE_CSS with the theme's roles and the display font, which is inlined
    unless `font_url` names a file beside the page."""
    return SITE_CSS % {"roles_dark": moy_roles("dark"), "roles_light": moy_roles("light"),
                       "night": moy_roles("dark", NIGHT_ROLES), "font": font_face(font_url)}


# The top bar's links: an anchor of the home page, or a page of its own.
NAV = (("#console", "Try it"), ("#flash", "Flash a board"), ("/console/", "My consoles"),
       ("#in", "What's in it"), ("#runs", "Runs on"), ("#build", "Build"))


def site_nav(pal, home="", here=None):
    """The top bar every page opens with. `home` is the way to the home page
    from this one ("" on it), `here` the NAV link that is this page."""
    links = "\n".join(
        '  <a class="l" href="./" aria-current="page">%s</a>' % label if href == here else
        '  <a class="l" href="%s">%s</a>' % (home + href if href[0] == "#" else href, label)
        for href, label in NAV)
    return ('<nav><div class="wrap">\n'
            '  <a class="brand px" href="%s#top"><img class="moy" src="%s" alt="">moy<em>byte</em></a>\n'
            '  <span class="sp"></span>\n%s\n'
            '  <a class="l" href="%s">Spec &#8599;</a>\n'
            '  <button class="scheme" id="scheme" type="button" hidden></button>\n'
            '</div></nav>' % (home, moy_mark(pal), links, SPEC))


SITE_FOOTER = """  <footer>
    <a href="https://spec.moybyte.com/spec.html">The cartridge spec (moy core 0.4)</a> &middot;
    <a href="https://spec.moybyte.com/guide.html">Making a cart</a> &middot;
    <a href="https://spec.moybyte.com/compiled.html">Compiled carts</a> &middot;
    <a href="https://os.moybyte.com/carts/">Get Carts</a>
    <br><br>
    Source-available (FSL-1.1-MIT): free to run, modify, teach with, and to make
    and sell carts. Selling hardware built on Moybyte needs a commercial licence;
    each release becomes MIT two years after it is published. The page for kids
    and parents is <a href="https://moybyte.com">moybyte.com</a>.
  </footer>"""


# WHAT'S NEW: a release's notes (docs/releases/<NAME>.md, read by
# tools/release_notes.py, which says their shape) as a section of the home
# page, and every release's on a page of their own (whats-new/). The stable
# site is master's tree, whose FIRMWARE_NAME is the release it ships, so a
# release without notes stops its build (release_notes.due). A channel's tree
# states no release of its own (make release names master's alone), so its
# section shows the newest notes the tree holds: those of the release it leads
# to.
WHATS_NEW = "whats-new"
TOP_SHOTS = 9          # the most bullets of a release with a picture or a video, a card each
# What the notes page may load: itself, and the player a press on a video asks
# for. The page says it, and not site/_headers, because /dev/ is another tree's
# page under the stable tree's headers.
NOTES_POLICY = ("default-src 'none'; img-src 'self' data:; font-src data:; "
                "style-src 'unsafe-inline'; script-src 'self'; "
                "frame-src https://www.youtube-nocookie.com; base-uri 'none'; form-action 'none'")


def whats_new_release(channel=None, notes_dir=release_notes.NOTES_DIR, root=ROOT):
    """The notes the home page's section shows, None for none; a NotesError
    where the stable site's release is due notes and has none."""
    if channel:
        names = release_notes.names(notes_dir)
        return release_notes.read(names[0], notes_dir) if names else None
    name = release_notes.firmware_name(root)
    return release_notes.read(name, notes_dir) if release_notes.due(name) else None


def notes_date(date):
    """2026-12-18 -> <time>18 December 2026</time>."""
    d = datetime.datetime.strptime(date, "%Y-%m-%d")
    return '<time datetime="%s">%d %s %d</time>' % (date, d.day, d.strftime("%B"), d.year)


def film(i, media):
    """A video's still with its play button (site/film.js), and the line under
    its text."""
    alt, link = html.escape(i["alt"]), "https://youtu.be/%s" % (i["video"] or "VIDEO")
    return ('<div class="glass film"><button type="button" data-video="%s" data-title="%s" '
            'aria-label="Play the video: %s"><img src="%s%s" width="640" height="360" '
            'loading="lazy" alt="%s"><i></i></button></div>'
            % (i["video"] or "VIDEO", alt, alt, media, i["image"], alt),
            '<p class="said">%sPlays from YouTube. <a href="%s" rel="noopener">Open it there</a></p>'
            % (html.escape(i["said"].rstrip(".")) + ". " if i["said"] else "", link))


def notes_body(n, media):
    """A release's notes as HTML: the bullets with a picture or a video as
    cards side by side, the rest a list. `media` is the way to whats-new/ from
    the page."""
    shots = [i for i in n["items"] if i["image"]]
    out = []
    if shots:
        out.append('  <ul class="cards shots">')
        for i in shots:
            m = re.match(r"\*\*(.+?)\*\*\s*(.*)$", i["text"])
            title, rest = (m.group(1).rstrip(".,:"), m.group(2)) if m else ("", i["text"])
            glass, said = film(i, media) if i["video"] is not None else (
                '<div class="glass"><img src="%s%s" width="320" height="240" alt="%s"></div>'
                % (media, i["image"], html.escape(i["alt"])), "")
            out.append('    <li>%s<h3>%s</h3><p>%s</p>%s</li>'
                       % (glass, release_notes.inline(title), release_notes.inline(rest), said))
        out.append('  </ul>')
    rest = [i for i in n["items"] if i not in shots]
    if rest:
        out.append('  <ul class="news">')
        out += ['    <li>%s</li>' % release_notes.inline(i["text"]) for i in rest]
        out.append('  </ul>')
    return "\n".join(out)


def whats_new_section(n):
    """The home page's What's new: the release's name, date and lead, and the
    way to its notes on whats-new/ (owner, 2026-12-18: a link and a line, not
    the notes themselves); nothing without notes."""
    if n is None:
        return ""
    return ('<section id="new"><div class="wrap">\n'
            '  <h2>What&rsquo;s new in %s</h2>\n'
            '  <p class="slead">%s &middot; %s</p>\n'
            '  <p class="more"><a class="btn" href="%s/#v%s">See what&rsquo;s new &rarr;</a></p>\n'
            '</div></section>\n'
            % (n["name"], notes_date(n["date"]), release_notes.inline(n["lead"]),
               WHATS_NEW, n["name"]))


def notes_page(pal, channel=None, notes_dir=release_notes.NOTES_DIR, draft=None):
    """whats-new/index.html: every release's notes, newest first, after the
    `draft`'s."""
    releases = "\n".join(
        '<section class="release" id="v%s"><div class="wrap">\n'
        '  <h2>Moybyte %s</h2>\n  <p class="slead">%s &middot; %s</p>\n%s\n</div></section>'
        % (n["name"], n["name"], notes_date(n["date"]), release_notes.inline(n["lead"]),
           notes_body(n, ""))
        for n in ([draft] if draft else []) + [
            release_notes.read(name, notes_dir) for name in release_notes.names(notes_dir)])
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="%(policy)s">
<link rel="icon" href="../favicon.ico" sizes="16x16 32x32 48x48">
<title>%(title_pre)sWhat&rsquo;s new &mdash; moybyte</title>
%(robots)s
<meta name="description" content="What each release of Moybyte brings, newest first.">
<script src="scheme.js"></script>
<script src="film.js" defer></script>
<style>
%(site_css)s</style>
</head>
<body>
%(chbar)s%(nav)s
<div class="wrap" id="top">
  <h1 class="px" style="margin:44px 0 0">What&rsquo;s <em>new</em></h1>
  <p class="slead">Every release of Moybyte, newest first. A board updates
    itself over Wi-Fi, or <a href="../#flash">flash the latest from the home page</a>.</p>
</div>
%(releases)s
<div class="wrap">
%(footer)s
</div>
</body>
</html>
""" % {"site_css": site_css(), "nav": site_nav(pal, home="../"), "footer": SITE_FOOTER,
       "releases": releases, "policy": NOTES_POLICY,
       "title_pre": "[dev] " if channel else "",
       "robots": '<meta name="robots" content="noindex,nofollow">' if channel else "",
       "chbar": channel_banner(channel, "../../") if channel else ""}


def write_whats_new(out, pal, channel=None, notes_dir=release_notes.NOTES_DIR, draft=None):
    """whats-new/: the page of every release's notes, its scripts and the
    pictures the notes name, copied from docs/releases/media/ (nothing there
    reaches a board)."""
    dest = os.path.join(out, WHATS_NEW)
    os.makedirs(dest, exist_ok=True)
    with open(os.path.join(dest, "scheme.js"), "w", encoding="utf-8") as f:
        f.write(scheme_script())
    shutil.copyfile(os.path.join(HERE, "film.js"), os.path.join(dest, "film.js"))
    for n in ([draft] if draft else []) + [release_notes.read(name, notes_dir)
                                           for name in release_notes.names(notes_dir)]:
        for i in n["items"]:
            if i["image"]:
                to = os.path.join(dest, i["image"])
                os.makedirs(os.path.dirname(to), exist_ok=True)
                shutil.copyfile(os.path.join(notes_dir, i["image"]), to)
    with open(os.path.join(dest, "index.html"), "w", encoding="utf-8") as f:
        f.write(notes_page(pal, channel, notes_dir, draft))


def page(pal, has_player, cards, channel=None, stills=False, notes=None):
    still_html = (
        '<picture><source id="still-night" media="(prefers-color-scheme: dark)" '
        'srcset="media/console-night.png"><img src="media/console-day.png" '
        'width="1024" height="600" alt="%s"></picture>' % STILL_ALT)
    missing = "" if has_player else (
        '    <p class="warnbox">The player bundle is not built yet &mdash; run '
        '<code>firmware/web_runner/build.sh</code>, then <code>make site</code>.</p>\n')
    stage = (
        '    <div class="stage idle" id="stage" style="aspect-ratio:1024 / 600">\n'
        '      <button class="still" id="still" type="button" '
        'aria-label="Start the console">%s<span class="go"><i></i>'
        'Start the console</span></button>\n'
        '      <button class="shrink" id="shrink" type="button">Close &#10005;</button>\n'
        '    </div>' % (still_html if stills else '')) if has_player else ""
    status = "\n".join(
        '      <li><i class="%s"></i><b>%s</b> %s</li>' % (k, name, note)
        for k, name, note in STATUS)
    features = "\n".join(
        '      <li><details name="feat"><summary>'
        '<span class="art" aria-hidden="true" '
        'style="--n:%d;--src:url(media/features/%s.png)"></span>'
        '<h3>%s <i aria-hidden="true">+</i></h3></summary><p><span>%s</span></p></details></li>'
        % (tile_frames(tid), tid, title, desc) for tid, title, desc in FEATURES)
    targets = "\n".join(
        '      <li><h3>%s</h3><p class="chip">%s</p><p>%s</p></li>' % (t, chip, b)
        for t, chip, b in TARGETS)
    boards = flash_cards(cards)
    device_options = "\n".join(
        '      <option value="%s">%s%s</option>'
        % (c["id"], c["label"], " (beta)" if c.get("beta") else "") for c in cards)
    # One manifest entry per BOARD, carrying every build its card offers.
    # The default build's fields stay at the top level so a reader that
    # predates the build list still finds what it expects.
    published = [dict(c["fw"], builds=c["builds"]) for c in cards if c["fw"]]
    # The hint and the vendored esptool-js only ship when there is something
    # to write.
    flash_hint = "" if not published else (
        '  <div class="hint lines">\n'
        '    <span>The install starts a board fresh: it erases the carts and saves '
        'kept on the board itself. An SD card is not touched.</span>\n'
        '    <span>The first boot after it takes about half a minute.</span>\n'
        '  </div>\n')
    flash_js = ""
    if published:
        flash_js = (
            '<script type="application/json" id="fw-manifest">%s</script>\n'
            '<script src="kept.js"></script>\n<script src="link.js"></script>\n'
            '<script src="improv.js"></script>\n<script src="setup.js"></script>\n'
            '<script type="module" src="flash.js"></script>'
            % json.dumps({"boards": published}))
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="favicon.ico" sizes="16x16 32x32 48x48">
<title>%(title_pre)smoybyte &mdash; a small operating system for ESP32 boards</title>
%(robots)s
<meta name="description" content="A small operating system for ESP32 boards. Its software is cartridges you can open, change and run on the board itself. Try it in the browser.">
%(scheme_head)s
<style>
%(site_css)s/* --- hero ------------------------------------------------------------------ */
.hero{display:grid;grid-template-columns:1.3fr .7fr;gap:44px;
  align-items:start;padding:52px 0 8px}
@media (max-width:900px){.hero{grid-template-columns:1fr;gap:28px;padding-top:34px}}
.lead{font-size:19px;color:var(--ink);margin:18px 0 0;max-width:36em}
.sub{margin:14px 0 0;max-width:38em}
/* --- the console in the hero ----------------------------------------------- */
.console{margin:40px 0 0}
.console .slead{margin:0 0 4px;max-width:none}
/* Before the click the stage holds a still of the real console (site/build.py
   captures it from the built player) and nothing else: no iframe, no wasm. The
   still is PIXEL ART, so it is shown crisp where it is near its native 1024
   and smoothed where a phone scales it well below. */
.still{position:absolute;left:0;top:0;width:100%%;aspect-ratio:1024 / 600;display:block;
  appearance:none;border:0;padding:0;margin:0;background:none;cursor:pointer;font:inherit}
.still:focus-visible{outline:2px solid var(--accent);outline-offset:-3px}
.still img{display:block;width:100%%;height:100%%;image-rendering:pixelated}
@media (max-width:1100px){.still img{image-rendering:auto}}
.stage.live .still,.stage:not(.idle) .go{display:none}
.still .go{position:absolute;left:50%%;top:50%%;transform:translate(-50%%,-50%%);
  display:flex;align-items:center;gap:10px;padding:12px 20px;font-size:16px;
  color:var(--night-ink);background:color-mix(in srgb,var(--night-bg) 82%%,transparent);
  border:1px solid var(--night-accent);pointer-events:none;white-space:nowrap}
.still .go i{width:0;height:0;border-top:8px solid transparent;border-bottom:8px solid transparent;
  border-left:13px solid var(--night-accent)}
.still:hover .go{background:var(--night-accent);color:var(--night-bg)}
.still:hover .go i{border-left-color:var(--night-bg)}
/* From the click to the player's first frame (the boot animation's, the
   page's first paint) the still holds the place; nothing is drawn over it. */
.stage:not(.idle) .still{cursor:progress}
/* --- status: a column beside the hero copy --------------------------------- */
.status{display:flex;flex-direction:column;gap:8px;list-style:none;padding:0;margin:0}
@media (max-width:900px){.status{flex-direction:row;flex-wrap:wrap}}
.status li{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--muted);
  background:var(--surface);border:1px solid var(--line);padding:6px 11px}
.status b{color:var(--ink);font-weight:600}
.status i{flex:0 0 7px;width:7px;height:7px;display:inline-block}
.status .ok{background:var(--ok)} .status .wip{background:var(--wip)}
.status .warn{background:var(--warn)}
/* --- the player ------------------------------------------------------------ */
.stage{margin:12px 0 0;background:#000;border:1px solid var(--line);overflow:hidden;
  position:relative}
.stage iframe{display:block;width:100%%;height:100%%;border:0}
/* --- expand: the console filling the screen -------------------------------- */
/* Two mechanisms on purpose. The Fullscreen API is the good one, but Safari on
   iPhone does not implement it for anything but <video> -- and a phone is
   exactly where the inline player is too small to use. So the class below is
   the real sizing (a fixed overlay works everywhere), and fullscreen is asked
   for on top of it where it exists, which additionally hides the browser
   chrome. Either can end first, so the JS syncs both ways. */
.exp{margin-left:auto;align-self:center}
/* A phone's Full screen is a thumb's height. */
@media (max-width:700px){.exp{min-height:44px}}
.exp[hidden]{display:none}
/* Filling the screen, the console sits under a strip of its own that holds
   Close: the console's OS bar is at its very top, battery and clock in its
   right corner, so a Close over the console covered them. */
.stage.big{position:fixed;inset:0;z-index:60;margin:0;border:0;
  aspect-ratio:auto !important;background:#000;
  padding:calc(32px + env(safe-area-inset-top,0px)) 0 0}
body.noscroll{overflow:hidden}
.shrink{position:absolute;top:calc(4px + env(safe-area-inset-top,0px));
  right:calc(8px + env(safe-area-inset-right,0px));z-index:2;appearance:none;
  cursor:pointer;font:12px/1 var(--sans);padding:5px 10px;color:var(--night-ink);
  background:var(--night-bg);border:1px solid var(--night-line)}
.shrink:hover{border-color:var(--night-accent);color:var(--night-accent)}
.shrink:focus-visible{outline:2px solid var(--night-accent);outline-offset:2px}
.stage:not(.big) .shrink{display:none}
.hint{display:flex;gap:16px;flex-wrap:wrap;justify-content:space-between;
  color:var(--muted);font-size:13px;margin:10px 0 0}
.hint.lines{flex-direction:column;gap:2px}
/* --- feature tiles: one-colour mask sheets, stepped through by CSS ---------- */
/* Each sheet is drawn at its display size, so nothing is resampled, and its
   colour is the accent, so it follows the theme. A tapped tile shows its text
   over the art; the text lets taps through, so tapping again closes it. */
.feats{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));
  margin:24px 0 0;padding:0;list-style:none}
.feats li{background:var(--surface);border:1px solid var(--line)}
.feats details{position:relative;height:100%%}
.feats summary{list-style:none;cursor:pointer;display:block;padding:16px 16px 12px}
.feats summary::-webkit-details-marker{display:none}
.feats summary:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.feats .art{display:block;width:256px;height:192px;margin:0 auto;
  background:var(--accent);transition:opacity .15s;
  -webkit-mask-image:var(--src);mask-image:var(--src);
  -webkit-mask-repeat:no-repeat;mask-repeat:no-repeat;
  -webkit-mask-size:calc(256px * var(--n)) 192px;mask-size:calc(256px * var(--n)) 192px;
  -webkit-mask-position:0 0;mask-position:0 0;
  animation:tile calc(var(--n) * 100ms) steps(var(--n)) infinite}
@keyframes tile{to{-webkit-mask-position:calc(-256px * var(--n)) 0;
  mask-position:calc(-256px * var(--n)) 0}}
@media (prefers-reduced-motion:reduce){.feats .art{animation:none}}
.feats h3{margin:12px 0 0;font-size:15px;display:flex;justify-content:space-between;
  align-items:center}
.feats h3 i{font:600 16px/1 var(--mono);font-style:normal;color:var(--muted);
  transition:transform .15s}
.feats details[open] h3 i{transform:rotate(45deg)}
.feats details > p{position:absolute;left:20px;right:20px;top:16px;height:192px;margin:0;
  display:flex;align-items:center;font-size:15px;color:var(--ink);pointer-events:none}
.feats details[open] .art{opacity:.05}
/* --- the flasher ----------------------------------------------------------- */
/* One card per board: what CI built, how to get the board into the loader, and
   the button that writes it. Everything below the button is progress reporting,
   hidden until a flash starts. The device dropdown shows one card at a time;
   without script every card shows. */
.devpick{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:22px 0 0;
  font-size:14px;color:var(--muted)}
.devpick select{font:15px var(--sans);color:var(--ink);background:var(--surface);
  border:1px solid var(--field);padding:8px 10px;min-width:min(20rem,100%%)}
.cards.boards{grid-template-columns:minmax(0,40rem)}
.boards li{display:flex;flex-direction:column}
/* The column stretches its children, and a full-width chip reads as a field. */
.boards .chip{align-self:flex-start}
.boards h3 .beta{margin-left:6px;padding:1px 6px;vertical-align:2px;
  font:600 11px/1.5 var(--mono);letter-spacing:.08em;text-transform:uppercase;
  color:var(--wip);border:1px solid var(--wip)}
.betanote{margin:0 0 10px;font-size:13px;color:var(--wip)}
.betanote a{color:inherit}
.boards pre{margin:12px 0 0;font-size:12px}
.fwmeta{margin:0 0 9px;font:11px/1.7 var(--mono);color:var(--muted)}
.fwmeta a{color:var(--muted)}
/* The card's first choice, Update or Fresh install (kind_choice): two radio
   cards side by side, one under the other on a phone; Fresh install wears
   the warning colour. The channel is a small switch under them. */
.kinds{display:grid;grid-template-columns:repeat(auto-fit,minmax(13rem,1fr));gap:10px;
  margin:4px 0 10px;padding:0;border:0;min-width:0}
.kinds legend,.chan legend{padding:0;margin:0 0 6px;font-size:12px;color:var(--muted)}
.kind{position:relative;display:flex;flex-direction:column;gap:4px;cursor:pointer;
  padding:12px 14px 12px 40px;border:1px solid var(--field);background:var(--bg)}
.kind input{position:absolute;left:14px;top:15px;margin:0;accent-color:var(--accent)}
.kind .kt{font-size:16px;font-weight:700;color:var(--ink)}
.kind .kl{font-size:13px;color:var(--body)}
.kind:hover{border-color:var(--accent)}
.kind:has(input:checked){border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent)}
.kind:has(input:focus-visible){outline:2px solid var(--accent);outline-offset:2px}
.k-install .kt{color:var(--warn)}
.k-install input{accent-color:var(--warn)}
.k-install:hover,.k-install:has(input:checked){border-color:var(--warn)}
.k-install:has(input:checked){box-shadow:inset 0 0 0 1px var(--warn)}
.chan{display:flex;flex-wrap:wrap;gap:4px 14px;align-items:center;margin:0 0 10px;
  padding:0;border:0;font-size:12px;color:var(--muted)}
.chan legend{float:left;margin:0 4px 0 0}
.chan label{display:inline-flex;gap:5px;align-items:center;cursor:pointer;color:var(--ink)}
.chan input{margin:0;accent-color:var(--accent)}
.chan .ver{font:11px var(--mono);color:var(--muted)}
.board .go.erase-go{background:var(--warn);border-color:var(--warn)}
.confirm{margin:10px 0 0;padding:8px 12px;font-size:14px;color:var(--warn);
  border:1px solid var(--warn)}
%(choice_css)s
/* Flashing a version the site does not carry -- folded away, because it is the
   uncommon path and it asks the visitor to go and fetch a file first. */
.older{margin:12px 0 0;font-size:12px;color:var(--muted)}
.older summary{cursor:pointer}
.older p{margin:8px 0 0}
.older input{margin:8px 0 0;font-size:11px;color:var(--muted);max-width:100%%}
.erase{display:flex;gap:8px;align-items:flex-start;margin:12px 0 0;
  font-size:12px;color:var(--muted);cursor:pointer}
.erase input{margin:3px 0 0;flex:0 0 auto}
.prog{height:6px;margin:9px 0 0;background:var(--bg);border:1px solid var(--line)}
.prog i{display:block;height:100%%;width:0;background:var(--accent);
  transition:width .12s linear}
.log{max-height:9.5em;overflow:auto;margin:9px 0 0;padding:8px 10px;
  white-space:pre-wrap;font:11px/1.55 var(--mono);color:var(--muted);
  background:var(--bg);border:1px solid var(--line)}
</style>
</head>
<body>
%(chbar)s%(nav)s

<div class="wrap" id="top">
  <div class="hero">
    <div>
      <p class="eyebrow">Source-available firmware &middot; FSL-1.1-MIT</p>
      <h1 class="px">A small <em>operating system</em> for ESP32 boards.</h1>
      <p class="lead">Its software is cartridges &mdash; games, wallpapers and
        tools &mdash; and you can open, change and run any of them on the board
        itself, with no computer attached.</p>
      <p class="sub">It runs on eight off-the-shelf ESP32 boards, on a PC, and in
        the browser below.</p>
      <div class="btns">
        <button class="btn pri" id="go" type="button">Try it in the browser &#9656;</button>
        <a class="btn" href="https://spec.moybyte.com/spec.html">The cart spec</a>
      </div>
    </div>
    <aside>
      <p class="k">Where it stands</p>
      <ul class="status">
%(status)s
      </ul>
    </aside>
  </div>

  <div class="console" id="console">
    <p class="slead">The same system the boards run, compiled to WebAssembly.
      Click it to start.</p>
%(stage)s
    <div class="hint">
      <span>Click the screen, then use the arrow keys, Z and X. Pick <b>Make</b> for
        the editors.</span>
      <span>Carts you make are kept in this browser.</span>
      <button class="exp" id="expand" type="button" hidden>&#10530; Full screen</button>
    </div>
%(missing)s  </div>
</div>

<section id="flash"><div class="wrap">
  <h2>Put it on a board</h2>
  <p class="slead">Pick your device, plug it in over USB, and flash the latest
    release from this page. Needs Chrome, Edge or Opera on a desktop; Firefox and
    Safari have no Web Serial.</p>
  <p class="warnbox" id="fw-nowebserial" hidden>This browser has no Web Serial, so
    the flash buttons are off. Download the image instead and write it with
    <code>esptool</code>, at the offset on its card.</p>
  <label class="devpick"><span>Your device</span>
    <select id="device">
      <option value="">Pick one&hellip;</option>
%(device_options)s
    </select></label>
  <ul class="cards boards">
%(boards)s
  </ul>
%(flash_hint)s</div></section>

%(whats_new)s
<section id="in"><div class="wrap">
  <h2>What's in it</h2>
  <p class="slead">Tap a tile to read about it.</p>
  <ul class="feats">
%(features)s
  </ul>
</div></section>

<section id="runs"><div class="wrap">
  <h2>What it runs on</h2>
  <p class="slead">One codebase: each firmware build freezes the same modules the
    simulator and the browser run.</p>
  <ul class="cards">
%(targets)s
  </ul>
</div></section>

<section id="build"><div class="wrap">
  <h2>Build it</h2>
  <pre><span class="c"># the system on your PC</span>
make setup &amp;&amp; make test
.venv/bin/python tools/simulate_desktop.py

<span class="c"># firmware (downloads MicroPython and ESP-IDF on the first build)</span>
make firmware-build-tdeck-mainline
make firmware-flash-tdeck-mainline PORT=/dev/ttyACM0

<span class="c"># this page's player, from source</span>
firmware/web_runner/build.sh &amp;&amp; make site</pre>
%(footer)s
</div></section>
<script>
%(scheme_js)s
%(console_js)s
// The flash section's device dropdown: one board card at a time. The browser
// keeps the choice across a reload, so apply whatever it restored; an address
// that names a board (`?board=c3_zero`, a board's update screen sends its
// owner here) picks it, and the flasher picks its `build`.
var device = document.getElementById("device");
var boardCards = [].slice.call(document.querySelectorAll(".boards .board"));
var flashHint = document.querySelector("#flash .hint");
function pickDevice() {
  boardCards.forEach(function (c) { c.hidden = c.dataset.board !== device.value; });
  if (flashHint) flashHint.hidden = !device.value;
}
device.addEventListener("change", pickDevice);
var askedBoard = new URLSearchParams(location.search).get("board");
if (askedBoard && device.querySelector('option[value="' + askedBoard.replace(/[^a-z0-9_]/g, "") + '"]'))
  device.value = askedBoard;
pickDevice();
</script>
%(flash_js)s
</body>
</html>
""" % {
        "site_css": site_css(), "nav": site_nav(pal), "footer": SITE_FOOTER,
        "missing": missing, "status": status, "features": features,
        "targets": targets, "boards": boards, "device_options": device_options, "flash_js": flash_js,
        "flash_hint": flash_hint, "stage": stage, "choice_css": choice_css(),
        "console_js": CONSOLE_JS if has_player else "",
        "scheme_head": SCHEME_HEAD, "scheme_js": SCHEME_JS,
        "title_pre": "[dev] " if channel else "",
        "robots": '<meta name="robots" content="noindex,nofollow">' if channel else "",
        "chbar": channel_banner(channel) if channel else "",
        "whats_new": whats_new_section(notes),
    }


# The hero's two stills: the console's home as the real browser build draws it
# for a first-time visitor, one per colour scheme the page follows (Moy Night
# under a dark scheme, Moy Day under a light one). They are CAPTURED on every
# site build, from the player bundle this build ships (so the picture cannot
# lag the console, nor the console's theme), by the same headless-Chrome driver
# the browser tests use (firmware/web_runner/browsershot.mjs: node 22 and
# Google Chrome). The console is started the way the hero starts the desk (Star
# Catcher open in the Editor's window on its Code tab, the game playing in its
# Game pane). The still is a frame the page copies aside in the same task that
# finds the canvas showing the console, not the boot animation that start
# plays over it, and the game's pane clean; the shot writes that copy, so no
# frame the console draws between the check and the shot can reach it. Each
# capture then checks the copy is clean and the console says it is in that
# state and that variant, so a still of the wrong thing fails the build rather
# than shipping.
STILLS = (("night", "dark"), ("day", "light"))
STILL_QUERY = "?desktop=1&edit=moybyte.star_catcher.moy&tab=code&play=1"
# `__stillClean(o, r)`: whether the game's frame (rect `r` of canvas `o`) is a
# clean one: Star Catcher whites out its whole screen for 0.18 s on a catch,
# and a still of that is a blank pane. Clean is under a quarter of the frame
# near white; the game's own backdrop is black in either scheme.
# `__stillTake(r)`: when the canvas shows the console, copy its frame and keep
# the copy as `__still` if the game's rect `r` in it is clean. One synchronous
# call, so the frame checked is the frame kept.
STILL_TAKE = r"""window.__stillClean = function (o, r) {
  var d = o.getContext("2d").getImageData(r[0], r[1], r[2], r[3]).data, white = 0;
  for (var i = 0; i < d.length; i += 4)
    if (d[i] > 200 && d[i + 1] > 200 && d[i + 2] > 200) white++;
  return white * 4 < r[2] * r[3];
};
window.__stillTake = function (r) {
  if (window.__moyShown.last !== "console") return false;
  var c = document.getElementById("cv"), o = document.createElement("canvas");
  o.width = c.width; o.height = c.height;
  o.getContext("2d").drawImage(c, 0, 0);
  if (!window.__stillClean(o, r)) return false;
  window.__still = o; window.__stillRect = r;
  return true;
}; 'ok'"""
# Polled until a frame is taken: the console's state names the docked game's
# rect (its window `desktop`), and the take checks the frame there.
STILL_WAIT = ("window.__moyShown.last === 'console' && window.__moyState().then(s =>"
              " window.__stillTake(s.wins.desktop))")
# The shot writes the frame taken, not the live canvas.
STILL_SHOT = {"shot": "still", "canvas": "window.__still"}
# Asked after the shot: whether the frame shot is clean, then what the console
# reports (`__moyState`): the Editor's tab, the theme and its variant, whether
# the Editor's window leaves the desk in sight, whether its game plays, and
# whether the canvas still shows the console.
STILL_STATE = ("(c => window.__moyState().then(s => 'STILL ' + JSON.stringify("
               "[s.edit.tab, s.theme.name, s.theme.variant,"
               " s.wins.menu[2] < 1024, 'desktop' in s.wins, c,"
               " window.__moyShown.last === 'console'])))"
               "(window.__stillClean(window.__still, window.__stillRect))")


def capture_stills(player, media):
    """Write media/console-night.png and media/console-day.png from the built
    player bundle at `player`. Exits the build, naming the cause, when they
    cannot be made: a stale or absent still is worse than a failed build."""
    runner = os.path.join(ROOT, "firmware", "web_runner")
    os.makedirs(media, exist_ok=True)
    if shutil.which("node") is None or shutil.which(
            os.environ.get("MOY_CHROME", "google-chrome")) is None:
        sys.exit("!! the hero's stills need node 22 and Google Chrome "
                 "(MOY_CHROME names another browser); install them, or build "
                 "the page without the stills: site/build.py --no-stills")
    for name, scheme in STILLS:
        with tempfile.TemporaryDirectory() as tmp:
            scenario = os.path.join(tmp, "still.json")
            with open(scenario, "w") as f:
                json.dump({"query": STILL_QUERY, "scheme": scheme,
                           "boot_ms": 60000, "steps": [
                    {"wait": 2500},
                    {"js": STILL_TAKE},
                    {"waitFor": STILL_WAIT, "timeout": 20000},
                    STILL_SHOT,
                    {"js": STILL_STATE}]}, f)
            r = subprocess.run(
                ["node", "browsershot.mjs", scenario, tmp], cwd=runner,
                env=dict(os.environ, MOY_DIST=player), capture_output=True,
                text=True, timeout=300)
            m = re.search(r'STILL (\[.*?\])', r.stdout.replace('\\"', '"'))
            want = ["code", "moy", scheme, True, True, True, True]
            if r.returncode != 0 or not m or json.loads(m.group(1)) != want:
                sys.exit("!! capturing the %s still failed (wanted %s, the console "
                         "said %s):\n%s\n%s" % (name, want, m and m.group(1),
                                                r.stdout[-2500:], r.stderr[-500:]))
            shutil.copyfile(os.path.join(tmp, "still.png"),
                            os.path.join(media, "console-%s.png" % name))


def stamp_player(player, channel):
    """Make a copied player bundle a channel's: its page tells the worker the
    channel (so every store opens under the channel's OPFS directory) and keeps
    search engines out. -> False, with the bundle removed, when the page has no
    channel line to stamp: a channel's player that shared the stable site's
    storage is worse than the page's "no player" notice."""
    index = os.path.join(player, "index.html")
    with open(index, encoding="utf-8") as f:
        html = f.read()
    if html.count(CHANNEL_LINE) != 1 or html.count("<head>") < 1:
        print("!! %s has no single %r -- the %s site publishes without its "
              "player rather than share the stable site's storage"
              % (index, CHANNEL_LINE, channel))
        shutil.rmtree(player)
        return False
    html = html.replace(CHANNEL_LINE, 'const MOY_CHANNEL = "%s";' % channel)
    html = html.replace("<head>", '<head><meta name="robots" content="noindex,nofollow">', 1)
    with open(index, "w", encoding="utf-8") as f:
        f.write(html)
    # The bundle's precompressed twin must say the same thing (a host that
    # serves .gz beside the file would otherwise serve the stable page).
    if os.path.exists(index + ".gz"):
        with gzip.open(index + ".gz", "wb", compresslevel=9) as f:
            f.write(html.encode("utf-8"))
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "_site"))
    ap.add_argument("--no-player", action="store_true",
                    help="skip copying the player bundle (page only)")
    ap.add_argument("--channel", choices=sorted(CHANNELS),
                    help="publish a channel's site (its banner, its firmware "
                         "first, its own browser storage) instead of stable")
    ap.add_argument("--no-stills", action="store_true",
                    help="build the hero without its two stills of the console "
                         "(they are captured with node and Chrome)")
    ap.add_argument("--firmware", default=FIRMWARE_SRC,
                    help="the releases' firmware folder for the flasher "
                         "(tools/fetch_ci_firmware.py's output)")
    ap.add_argument("--share-firmware", metavar="SITE",
                    help="publish the images into SITE/firmware/, the site this "
                         "one is published under, and name them there "
                         "(place_image)")
    ap.add_argument("--whats-new", metavar="DIR",
                    help="write DIR/whats-new/ alone, the draft of the next "
                         "release's notes on top, to read before a release")
    args = ap.parse_args()

    if args.whats_new:
        write_whats_new(args.whats_new, palette(), draft=release_notes.read_draft(
            datetime.date.today().isoformat()))
        with open(os.path.join(args.whats_new, "favicon.ico"), "wb") as f:
            f.write(favicon_ico(palette()))
        return

    # What's new first: a stable release without its notes stops the build
    # before it costs anything.
    try:
        notes = whats_new_release(args.channel)
    except release_notes.NotesError as e:
        sys.exit("!! %s" % e)

    out = os.path.abspath(args.out)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)

    has_player = False
    if not args.no_player:
        site_player()
        if os.path.isdir(PLAYER_SRC) and os.path.exists(
                os.path.join(PLAYER_SRC, "index.html")):
            shutil.copytree(PLAYER_SRC, os.path.join(out, "player"))
            has_player = (not args.channel
                          or stamp_player(os.path.join(out, "player"), args.channel))
            if has_player:
                with open(os.path.join(out, "player", "indexes.json"), "w") as f:
                    json.dump(player_shelves(args.channel), f)
        else:
            print("!! no player bundle at %s -- build it first" % PLAYER_SRC)

    # The hero's stills of the running console, captured from the player this
    # build ships (capture_stills).
    stills = has_player and not args.no_stills
    if stills:
        capture_stills(os.path.join(out, "player"), os.path.join(out, "media"))

    # The flasher: the CI images the page can write, the vendored esptool-js
    # that writes them, and a manifest that says what each one is. All three
    # only ship when there is at least one image to flash.
    cards = firmware(os.path.abspath(args.firmware), out,
                     prefer=CHANNELS[args.channel]["variant"] if args.channel else None,
                     shared=os.path.abspath(args.share_firmware) if args.share_firmware else None)
    # One manifest entry per BOARD, carrying every build its card offers.
    # The default build's fields stay at the top level so a reader that
    # predates the build list still finds what it expects.
    published = [dict(c["fw"], builds=c["builds"]) for c in cards if c["fw"]]
    if published:
        os.makedirs(os.path.join(out, "firmware"), exist_ok=True)
        with open(os.path.join(out, "firmware", "manifest.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"boards": published}, f, indent=2, sort_keys=True)
            f.write("\n")
        for js in ("flash.js", "flash_reset.js", "flash_image.js"):
            shutil.copyfile(os.path.join(HERE, js), os.path.join(out, js))
        # The first setup after a flash is My consoles' own (site/os/): the
        # list, the link and the Improv client, one body for both pages.
        for js in SETUP_JS:
            shutil.copyfile(os.path.join(HERE, "os", js), os.path.join(out, js))
        shutil.copytree(VENDOR_SRC, os.path.join(out, "vendor"))
    else:
        print("!! no firmware images under %s -- the page will say so "
              "(build them with tools/fetch_ci_firmware.py)" % args.firmware)

    shutil.copytree(FEATURE_SRC, os.path.join(out, "media", "features"),
                    ignore=shutil.ignore_patterns("*.gif"))

    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page(palette(), has_player, cards, args.channel, stills, notes))
    if notes is not None:
        write_whats_new(out, palette(), args.channel)
    with open(os.path.join(out, "favicon.ico"), "wb") as f:
        f.write(favicon_ico(palette()))

    total = sum(os.path.getsize(os.path.join(d, n))
                for d, _, ns in os.walk(out) for n in ns)
    mode = "unknown"
    if has_player:
        mode = ("dev (ships modules.json)"
                if os.path.exists(os.path.join(out, "player", "modules.json"))
                else "production (frozen)")
    print("-> %s  (%.1f MB, player: %s, flashable: %s)"
          % (out, total / 1048576.0, mode,
             ", ".join(c["id"] for c in cards if c["fw"]) or "none"))


if __name__ == "__main__":
    main()
