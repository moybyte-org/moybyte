#!/usr/bin/env python3
"""The installer's build inputs, from a board's own files (#385;
native/moy_installer/README.md).

    installer_build.py config BOARD_DIR MPY_PORT_DIR OUT_DIR

writes into OUT_DIR what `native/moy_installer/app` builds with:

- `moy_board.gen.h`, the board's profile as the OS image carries it
  (`board_config.profile_header`), so the card's bus and the panel's pins
  are the ones the OS reads;
- `installer.cmake`: the board's id, its screen, the hardware defines that
  choose the card's bus (`board_config.hw_defines`), the screen's geometry
  (`MOY_KERNEL_PANEL_*` from the board's mpconfigboard.h, the kernel's
  screens' own), a DSI panel's name (`MOY_DSI_*` from its
  mpconfigboard.cmake), the board's own C where its panel needs its rails
  (`MOY_LCD_BOARD_HOOKS` in mpconfigboard.h, `[installer] board_c`), the
  battery's floor (`[installer] battery_floor_mv`, and the battery row's
  divider), and the sdkconfig fragments in order: the OS's own
  list (mpconfigboard.cmake's SDKCONFIG_DEFAULTS, resolved against the port),
  then `sdkconfig.table` (this file's: the board's partition table by path),
  then the installer's last word (`native/moy_installer/app/sdkconfig.installer`).

Nothing is restated: a board gains an installer by naming its screen in
board.toml's `[installer]`, and a board without that table has none.

    installer_build.py place BOARD_DIR MERGED INSTALLER

writes the installer into the merged cable image (the OS in `ota_0`,
tools/patch_makeimg_slot.py) at the table's `factory`, after THE GUARD: a
table with one app slot beside `factory` is a board with an installer, and
the installer fits its partition with `[installer] headroom_floor_kib` to
spare. The partition is written only by a cable, so the floor is the room
the installer keeps for what it may still need to carry.
"""

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import board_config  # noqa: E402

APP = ROOT / "native" / "moy_installer" / "app"
# The screens' drivers (native/moy_installer/app/main/screen_*.c): the Guition
# S3's QSPI panel, a P4's DSI panel, and the SPI handhelds' two panels on
# native/moy_lcd's facts (the T-Deck's ST7789, the CoreS3's ILI9342C).
SCREENS = ("axs15231b", "dsi", "st7789", "ili9342")
# `native`: the chip's own radio. `hosted`: a P4's C6 over ESP-Hosted, built
# from the OS build's own copies of esp_hosted and esp_wifi_remote (the
# versions and patches the OS's image carries), which the installer's
# components directory links to.
NETS = ("native", "hosted")
HOSTED = ("espressif__esp_hosted", "espressif__esp_wifi_remote")


def installer(board_dir):
    """The board's `[installer]` table, or None."""
    return board_config.load(board_dir).get("installer")


def mpy_board_dir(board_dir):
    """The board's MicroPython board directory (its one `boards/*`)."""
    dirs = sorted(p for p in (Path(board_dir) / "boards").iterdir() if p.is_dir())
    if len(dirs) != 1:
        raise SystemExit("%s: expected one boards/ directory, found %d" % (board_dir, len(dirs)))
    return dirs[0]


def header_defines(path, names):
    """{NAME: int} for `#define NAME (value)` lines of `path`."""
    out = {}
    for m in re.finditer(r"^#define\s+(\w+)\s+\(?(-?\d+)\)?\s*$", Path(path).read_text(),
                         re.M):
        if m.group(1) in names:
            out[m.group(1)] = int(m.group(2))
    return out


def cmake_board(path):
    """mpconfigboard.cmake read: (sdkconfig defaults, [(NAME, value)] of its
    MICROPY_DEF_BOARD entries that are MOY_DSI_*)."""
    text = re.sub(r"#[^\n]*", "", Path(path).read_text())
    m = re.search(r"set\(SDKCONFIG_DEFAULTS(.*?)\)", text, re.S)
    defaults = m.group(1).split() if m else []
    defs = re.findall(r"\b(MOY_DSI_\w+)=(\w+)", text)
    return defaults, defs


def config(board_dir, port_dir, out_dir, channel="stable"):
    board_dir, port_dir, out_dir = (Path(board_dir).resolve(), Path(port_dir).resolve(),
                                    Path(out_dir).resolve())
    inst = installer(board_dir)
    if inst is None:
        raise SystemExit("%s: board.toml has no [installer]" % board_dir)
    screen = inst.get("screen")
    net = inst.get("net")
    if net is not None and net not in NETS:
        raise SystemExit("%s: [installer] net %r is none of %s" % (board_dir, net, NETS))
    if screen is not None and screen not in SCREENS:
        raise SystemExit("%s: [installer] screen %r is none of %s" % (board_dir, screen, SCREENS))
    board = board_config.load(board_dir)["board"]["ota"]
    mpb = mpy_board_dir(board_dir)
    defaults, dsi = cmake_board(mpb / "mpconfigboard.cmake")
    frags = []
    for d in defaults:
        d = d.replace("${MICROPY_BOARD_DIR}", str(mpb))
        p = Path(d) if Path(d).is_absolute() else port_dir / d
        if not p.exists():
            raise SystemExit("%s: no sdkconfig fragment %s" % (board_dir, p))
        frags.append(str(p))
    kind = board_config.variant(board_dir)
    if kind is not None:                        # board_config.py, THE VARIANT
        frags.append(str(ROOT / kind["sdkconfig"]))
    board_sdk = (mpb / "sdkconfig.board").read_text()
    m = re.search(r'^CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="([^"]+)"', board_sdk, re.M)
    if m is None:
        raise SystemExit("%s: sdkconfig.board names no partition table" % board_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    table = out_dir / "sdkconfig.table"
    table.write_text("CONFIG_PARTITION_TABLE_CUSTOM=y\n"
                     'CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="%s"\n' % (mpb / m.group(1)))
    frags += [str(table), str(APP / "sdkconfig.installer")]
    # The channel whose release the installer fetches where the slot waits
    # (moy_install.h, THE CHANNEL'S IMAGE): the build's, as its OS image
    # stamps it (MOYBYTE_OTA_CHANNEL).
    defines = [("MOY_INSTALLER_BOARD", '"%s"' % board),
               ("MOY_INSTALLER_CHANNEL", '"%s"' % channel)]
    defines += [(k, str(v)) for k, v in board_config.hw_defines(board_dir)]
    if screen is not None:
        geom = header_defines(mpb / "mpconfigboard.h",
                              ("MOY_KERNEL_PANEL_W", "MOY_KERNEL_PANEL_H",
                               "MOY_KERNEL_PANEL_ROT", "MOY_KERNEL_PANEL_SWAP"))
        if len(geom) != 4:
            raise SystemExit("%s: the installer's screen needs MOY_KERNEL_PANEL_W/H/ROT/SWAP"
                             % board_dir)
        defines += sorted((k, str(v)) for k, v in geom.items())
        defines += dsi
        if screen == "ili9342":
            defines.append(("MOY_LCD_PANEL_ILI9342", "1"))
    hooks = header_defines(mpb / "mpconfigboard.h", ("MOY_LCD_BOARD_HOOKS",))
    board_c = [str((board_dir / s).resolve()) for s in inst.get("board_c", [])]
    if hooks and not board_c:
        raise SystemExit("%s: MOY_LCD_BOARD_HOOKS needs [installer] board_c, the C that "
                         "brings the board's rails up" % board_dir)
    if hooks:
        defines.append(("MOY_LCD_BOARD_HOOKS", "1"))
    floor = inst.get("battery_floor_mv")
    if floor is not None:
        defines.append(("MOY_INSTALLER_BATTERY_FLOOR_MV", str(int(floor))))
        bat = [r for r in board_config.load(board_dir).get("hardware", {}).get("resource", [])
               if r.get("name") == "battery"]
        if not bat:
            raise SystemExit("%s: [installer] battery_floor_mv on a board with no battery row"
                             % board_dir)
        if "ratio" in bat[0]:
            defines.append(("MOY_INSTALLER_BATTERY_RATIO", str(int(bat[0]["ratio"]))))
    hosted = link_hosted(port_dir, out_dir.parent / "components", net == "hosted")
    gen = out_dir / "moy_board.gen.h"
    text = board_config.profile_header(board_dir)
    if not gen.exists() or gen.read_text() != text:
        gen.write_text(text)
    lines = ["# AUTO-GENERATED by tools/installer_build.py from %s: never edited by hand."
             % board_dir.name,
             'set(IDF_TARGET "%s")' % board_config.load(board_dir)["board"]["chip"],
             'set(MOY_INSTALLER_SCREEN "%s")' % (screen or ""),
             'set(MOY_INSTALLER_NET "%s")' % (net or ""),
             # What it reads, which the OS asks before it offers an install
             # (moy_ota.h, THE INSTALLER: moy_installer_speaks).
             'set(PROJECT_VER "%s")' % speaks(net, hosted),
             'set(MOY_INSTALLER_PANEL_DIR "%s")' % (board_dir / "native"),
             'set(MOY_INSTALLER_BOARD_SRCS "%s")' % ";".join(board_c),
             'set(MOY_INSTALLER_LFS2_DIR "%s")' % (port_dir.parent.parent / "lib" / "littlefs"),
             'set(MOY_INSTALLER_SDKCONFIG_DEFAULTS "%s")' % ";".join(frags),
             "set(MOY_INSTALLER_DEFINES"]
    lines += ['    "%s=%s"' % (k, v.replace('"', '\\"')) for k, v in defines]
    lines += [")"]
    cm = out_dir / "installer.cmake"
    text = "\n".join(lines) + "\n"
    if not cm.exists() or cm.read_text() != text:
        cm.write_text(text)
    print(";".join(frags))


def speaks(net, hosted=None):
    """The installer's version string: its vocabulary, what it reads, and
    over ESP-Hosted the host's version, whose C6 protocol it speaks
    (moy_ota.h, THE INSTALLER: moy_installer_hosted)."""
    return ("moyinst1 card" + (" net" if net else "")
            + (" hosted=%s" % hosted if hosted else ""))


def image_version(data):
    """The version string an ESP app image carries (its app description at
    0x20: magic 0xABCD5432, the version at 0x30, the project at 0x50), or
    None for bytes that are not the installer's image."""
    if (len(data) < 0x70 or data[0] != 0xE9
            or int.from_bytes(data[0x20:0x24], "little") != 0xABCD5432
            or data[0x50:0x70].split(b"\0", 1)[0] != b"moy_installer"):
        return None
    return data[0x30:0x50].split(b"\0", 1)[0].decode("ascii")


def block(path, url):
    """A manifest's `installer` block for the image at `path`
    (moy_ota.h's THE INSTALLER'S UPDATE), served at `url`."""
    data = Path(path).read_bytes()
    speaks = image_version(data)
    if speaks is None:
        raise SystemExit("%s is not an installer image" % path)
    return {"speaks": speaks, "size": len(data), "url": url,
            "filename": Path(url).name, "sha256": hashlib.sha256(data).hexdigest()}


def hosted_version(port_dir):
    """The ESP-Hosted version the OS build's component carries."""
    yml = Path(port_dir) / "managed_components" / HOSTED[0] / "idf_component.yml"
    m = re.search(r"^version:\s*['\"]?([\w.]+)", yml.read_text(), re.M)
    if m is None:
        raise SystemExit("%s names no version" % yml)
    return m.group(1)


def link_hosted(port_dir, comp_dir, want):
    """The OS build's esp_hosted and esp_wifi_remote linked into the
    installer's components (`want`), or taken out of them: the hosted
    version, or None."""
    comp_dir.mkdir(parents=True, exist_ok=True)
    for name in HOSTED:
        link = comp_dir / name
        if link.is_symlink():
            link.unlink()
        if want:
            src = Path(port_dir) / "managed_components" / name
            if not src.is_dir():
                raise SystemExit("no %s: the OS build fetches it first" % src)
            link.symlink_to(src)
    return hosted_version(port_dir) if want else None


def place(board_dir, merged, inst):
    import store_image
    board_dir = Path(board_dir)
    cfg = board_config.load(board_dir)
    offset = int(str(cfg["flash"]["offset"]), 0)
    image = bytearray(Path(merged).read_bytes())
    parts = {p[0]: p for p in store_image.partitions(bytes(image), offset)}
    if "factory" not in parts or "ota_0" not in parts or "ota_1" in parts:
        raise SystemExit("%s: the table is no one-slot layout (factory and ota_0 alone)"
                         % board_dir)
    floor = int(cfg.get("installer", {}).get("headroom_floor_kib", 0)) * 1024
    _l, _k, _s, at, size = parts["factory"]
    blob = Path(inst).read_bytes()
    headroom = size - len(blob)
    print("Installer: %d bytes of a %d-byte factory partition -- %d bytes headroom (%d KB), "
          "floor %d KB" % (len(blob), size, headroom, headroom // 1024, floor // 1024))
    if headroom < floor:
        raise SystemExit("!! Moybyte BUILD FAILED: %s's installer leaves %d bytes of its factory "
                         "partition, under its floor of %d ([installer] headroom_floor_kib)"
                         % (board_dir.name, headroom, floor))
    start = at - offset
    if len(image) < start + len(blob) or any(b != 0xFF for b in image[start:start + size]):
        raise SystemExit("%s: the merged image holds something at factory (0x%x)"
                         % (merged, at))
    image[start:start + len(blob)] = blob
    Path(merged).write_bytes(bytes(image))
    print("OK -> %s carries the installer at 0x%x" % (merged, at))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("config", help="write the installer's inputs from a board's files")
    c.add_argument("board_dir")
    c.add_argument("mpy_port_dir")
    c.add_argument("out_dir")
    c.add_argument("--channel", default="stable", help="the build's OTA channel")
    p = sub.add_parser("place", help="write the installer into the cable image's factory")
    p.add_argument("board_dir")
    p.add_argument("merged")
    p.add_argument("installer")
    a = ap.parse_args(argv)
    if a.cmd == "config":
        config(a.board_dir, a.mpy_port_dir, a.out_dir, a.channel)
    else:
        place(a.board_dir, a.merged, a.installer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
