#!/usr/bin/env python3
"""The installer's build inputs, from a board's own files (#111;
native/moy_installer/README.md).

    installer_build.py config BOARD_DIR MPY_PORT_DIR OUT_DIR

writes into OUT_DIR what `native/moy_installer/app` builds with:

- `moy_board.gen.h`, the board's profile as the OS image carries it
  (`board_config.profile_header`), so the card's bus and the panel's pins
  are the ones the OS reads;
- `installer.cmake`: the board's id, its screen, the hardware defines that
  choose the card's bus (`board_config.hw_defines`), the screen's geometry
  (`MOY_KERNEL_PANEL_*` from the board's mpconfigboard.h, the kernel's
  screens' own) and a DSI panel's name (`MOY_DSI_*` from its
  mpconfigboard.cmake), and the sdkconfig fragments in order: the OS's own
  list (mpconfigboard.cmake's SDKCONFIG_DEFAULTS, resolved against the port),
  then `sdkconfig.table` (this file's: the board's partition table by path),
  then the installer's last word (`native/moy_installer/app/sdkconfig.installer`).

Nothing is restated: a board gains an installer by naming its screen in
board.toml's `[installer]`, and a board without that table has none.

"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import board_config  # noqa: E402

APP = ROOT / "native" / "moy_installer" / "app"
SCREENS = ("axs15231b", "dsi")
NETS = ("native",)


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


def config(board_dir, port_dir, out_dir):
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
    board_sdk = (mpb / "sdkconfig.board").read_text()
    m = re.search(r'^CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="([^"]+)"', board_sdk, re.M)
    if m is None:
        raise SystemExit("%s: sdkconfig.board names no partition table" % board_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    table = out_dir / "sdkconfig.table"
    table.write_text("CONFIG_PARTITION_TABLE_CUSTOM=y\n"
                     'CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="%s"\n' % (mpb / m.group(1)))
    frags += [str(table), str(APP / "sdkconfig.installer")]
    defines = [("MOY_INSTALLER_BOARD", '"%s"' % board)]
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
    gen = out_dir / "moy_board.gen.h"
    text = board_config.profile_header(board_dir)
    if not gen.exists() or gen.read_text() != text:
        gen.write_text(text)
    lines = ["# AUTO-GENERATED by tools/installer_build.py from %s: never edited by hand."
             % board_dir.name,
             'set(IDF_TARGET "%s")' % board_config.load(board_dir)["board"]["chip"],
             'set(MOY_INSTALLER_SCREEN "%s")' % (screen or ""),
             'set(MOY_INSTALLER_NET "%s")' % (net or ""),
             'set(MOY_INSTALLER_PANEL_DIR "%s")' % (board_dir / "native"),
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


def main(argv):
    if len(argv) == 5 and argv[1] == "config":
        config(argv[2], argv[3], argv[4])
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
