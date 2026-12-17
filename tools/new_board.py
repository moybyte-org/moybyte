#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   Refused                  an answer the tree cannot take, in words to act on
#   -- what the tree supports    the panels, input drivers and power parts there are
#   facts                    a shipped board's facts, for choosing the twin
#   twin                     the nearest shipped board to the answers
#   check                    the answers against the tree, before anything is written
#   ask                      the answers, from a file or one question at a time
#   copy_twin                the twin's tracked files under the new names
#   configure                what the answers decide: identity, flash, PSRAM, defines
#   -- board.toml's hardware and profile    [hardware] rows and [profile.*] from the answers
#   readme                   the board's README, from the answers
#   join_tables              the board beside its twin in every table a board joins
#   make                     the whole run under a root, -> what it made and changed
#   main                     the command line
"""Set up a new board: ask about its hardware, copy the nearest shipped board
(its twin) and configure the copy from the answers (docs/board_port_guide.md,
steps 1 to 5 and 18).

    tools/new_board.py                          ask, one question at a time
    tools/new_board.py --answers answers.toml   take the answers from a file
    tools/new_board.py --answers a.toml --build ...then build the image

WHAT IT ASKS, each choice read from the tree rather than listed here: the
board's id, directory and name; the chip (tools/board_caps.py CHIPS), flash
and PSRAM; the panel's controller (the shared drivers: native/moy_lcd's
MOY_LCD_PANEL_* blocks beside its default ST7789, native/moy_axs, native/p4's
MOY_DSI_PANEL_*), size and pins; the touch controller (board_config
TOUCH_KINDS); the input driver on the kernel's bus (moy_input_task.c's
MOY_INPUT_* drivers); the card, the audio codec (board_config CODECS) and the
power chip (a shipped board's own C behind moy_lcd's board hooks). A part the
tree has no driver for stops it with the guide step that adds one.

WHAT IT DOES. It picks the twin (the same chip and tier, then the most
answers in common) and copies the twin's tracked files to firmware/<dir>/
under the new names: the sdkconfig fragment, the patch ladder and every
module decision stay the twin's, with their prose. Only what the answers
decide is edited: the identity, the flash size, the PSRAM fragments, the
panel and input defines, the power hooks, and on a board whose panel is
native/moy_lcd's (the S3 handhelds) the [profile.*] tables and the
[hardware] rows, every pin no answer names going to `unused`. Elsewhere the
twin's [hardware] and [profile] stay, to be edited by hand (guide step 3).
It writes the board's README from the answers, validates board.toml with
tools/board_config.py, adds the board to the tables every board joins
(guide step 18), `git add`s what it made, and prints the next step.

The full sdkconfig codegen stays declined (docs/board_ports_2026-08.md): the
fragment is the twin's, and the only lines changed are the ones an answer
decides, each with its reason.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import board_caps  # noqa: E402
import board_config  # noqa: E402

PSRAM = ("none", "quad", "octal")
GUIDE = "docs/board_port_guide.md"


class Refused(Exception):
    pass


def needs_driver(what, step):
    raise Refused("%s needs a driver: %s step %d" % (what, GUIDE, step))


# -- what the tree supports -----------------------------------------------------


def _read(root, rel):
    return (Path(root) / rel).read_text(encoding="utf-8")


def panels(root):
    """{controller: (native module, define or None)}. native/moy_lcd's
    default part is the ST7789 (its header says so); every other part is a
    MOY_LCD_PANEL_<PART> block of it."""
    out = {"st7789": ("moy_lcd", None)}
    for d in sorted(set(re.findall(r"MOY_LCD_PANEL_([A-Z]+[0-9][A-Z0-9]*)",
                                   _read(root, "native/moy_lcd/modmoy_lcd.c")))):
        out[d.lower()] = ("moy_lcd", "MOY_LCD_PANEL_" + d)
    out["axs15231b"] = ("moy_axs", None)    # the Guition S3's own module (below)
    for f in sorted((Path(root) / "native/p4/moy_dsi").glob("*.[ch]")):
        for d in sorted(set(re.findall(r"MOY_DSI_PANEL_([A-Z]+[0-9][A-Z0-9]*)",
                                       f.read_text(encoding="utf-8")))):
            out[d.lower()] = ("moy_dsi", "MOY_DSI_PANEL_" + d)
    return out


def input_drivers(root):
    """{name: define}: the drivers moy_input_task.c selects that read the
    kernel's bus (its header's table)."""
    text = _read(root, "native/moy_input/moy_input_task.c")
    got = re.findall(r"^//\s+MOY_INPUT_(\w+)\s+.*on the kernel's bus", text, re.M)
    return {d.lower(): "MOY_INPUT_" + d for d in got}


def own_modules(d):
    """The C modules a board carries in its own tree (firmware/<dir>/native/<m>/)."""
    return sorted(p.parent.name for p in Path(d, "native").glob("*/micropython.cmake")
                  if not p.parent.name.startswith("."))


def power_parts(root):
    """{module: board dir}: a shipped board's own C behind moy_lcd's board
    hooks (MOY_LCD_BOARD_HOOKS), which a board with the same parts takes."""
    out = {}
    for d in board_caps.board_dirs(root).values():
        if board_caps._define(d, "MOY_LCD_BOARD_HOOKS") not in (None, "0"):
            out.update((m, d) for m in own_modules(d))
    return out


# -- a shipped board's facts, for choosing the twin -------------------------------


def facts(d):
    cfg = board_config.load(d)
    b = cfg["board"]
    mods = set(board_config.native_modules(d))
    h = "".join(p.read_text(encoding="utf-8") for p in Path(d).glob("boards/*/mpconfigboard.*"))
    if "moy_lcd" in mods:
        m = re.search(r"#define\s+MOY_LCD_PANEL_([A-Z]+[0-9]\w*)", h)
        panel = m.group(1).lower() if m else "st7789"
    elif "moy_axs" in own_modules(d):
        panel = "axs15231b"
    else:
        m = re.search(r"MOY_DSI_PANEL_([A-Z]+[0-9]\w*)=1", h)
        panel = m.group(1).lower() if m else None
    if "sdkconfig.spiram_oct" in h:
        psram = "octal"
    elif "sdkconfig.spiram" in h or b["chip"] == "esp32p4":
        psram = "quad"
    else:
        psram = "none"
    inputs = sorted(n.lower() for n in re.findall(r"#define\s+MOY_INPUT_(PAD3|KBD_TDECK)\b", h))
    touch = cfg.get("profile", {}).get("touch", {}).get("kind")
    hooks = board_caps._define(d, "MOY_LCD_BOARD_HOOKS") not in (None, "0")
    power = own_modules(d) if hooks else []
    return {"ota": b["ota"], "chip": b["chip"], "tier": b["tier"], "panel": panel,
            "psram": psram, "input": inputs[0] if inputs else "none",
            "touch": touch or "none", "power": power[0] if power else "none"}


def twin(root, a):
    """The shipped board nearest the answers: its chip and tier, then the most
    answers in common."""
    tier = tier_of(a)
    best = None
    for ota, d in sorted(board_caps.board_dirs(root).items()):
        f = facts(d)
        if f["chip"] != a["board"]["chip"] or f["tier"] != tier:
            continue
        score = sum((f["panel"] == a.get("panel", {}).get("controller"),
                     f["psram"] == a["board"]["psram"],
                     f["input"] == a.get("input", {}).get("driver", "none"),
                     f["touch"] == a.get("touch", {}).get("kind", "none"),
                     f["power"] == a.get("power", {}).get("part", "none")))
        if best is None or score > best[0]:
            best = (score, ota, d)
    if best is None:
        raise Refused("no shipped board has a %s at the %s tier: a first board of its "
                      "kind is ported by hand (%s)" % (a["board"]["chip"], tier, GUIDE))
    return best[1], best[2]


def tier_of(a):
    if "panel" not in a:
        return "headless"
    return "desktop" if a["board"]["chip"] == "esp32p4" else "handheld"


# -- the answers ------------------------------------------------------------------


def check(root, a):
    """Refuse answers the tree cannot build; a part with no driver names the
    guide step that adds one."""
    b = a["board"]
    for k in ("id", "dir", "name", "chip", "flash_mb", "psram"):
        if k not in b:
            raise Refused("[board] needs %s" % k)
    if not re.fullmatch(r"[a-z][a-z0-9_]*", b["id"]) or not re.fullmatch(r"[a-z][a-z0-9_]*", b["dir"]):
        raise Refused("[board] id and dir are lower case, digits and _")
    if (Path(root) / "firmware" / b["dir"]).exists():
        raise Refused("firmware/%s exists" % b["dir"])
    if b["id"] in board_caps.board_dirs(root):
        raise Refused("a board's id is already %s" % b["id"])
    if b["chip"] not in board_caps.CHIPS:
        raise Refused("chip %r: the tree builds %s (a new chip is a port of its own)"
                      % (b["chip"], ", ".join(board_caps.CHIPS)))
    users = [a.get("touch", {}).get("kind", "none"), a.get("input", {}).get("driver", "none"),
             a.get("power", {}).get("part", "none")]
    if (any(u != "none" for u in users) or a.get("audio", {}).get("codec") in board_config.CODECS) \
            and not {"sda", "scl"} <= set(a.get("bus", {})):
        raise Refused("[bus] needs sda and scl: the touch, the keys, the codec and the power "
                      "chip are on the kernel's I2C bus")
    if b["psram"] not in PSRAM:
        raise Refused("psram is one of %s" % ", ".join(PSRAM))
    if "panel" in a and a["panel"]["controller"] not in panels(root):
        needs_driver("the %s panel" % a["panel"]["controller"], 10)
    if "panel" in a and panels(root)[a["panel"]["controller"]][0] == "moy_lcd":
        for k in ("w", "h", "pclk_hz", "pins"):
            if k not in a["panel"]:
                raise Refused("[panel] needs %s for a panel on native/moy_lcd" % k)
    if a.get("touch", {}).get("kind", "none") not in ("none",) + tuple(board_config.TOUCH_KINDS):
        needs_driver("the %s touch controller" % a["touch"]["kind"], 10)
    if a.get("input", {}).get("driver", "none") not in ("none",) + tuple(input_drivers(root)):
        needs_driver("the %s input module" % a["input"]["driver"], 12)
    if a.get("audio", {}).get("codec", "none") not in ("none", "i2s") + tuple(board_config.CODECS):
        needs_driver("the %s codec" % a["audio"]["codec"], 10)
    if a.get("power", {}).get("part", "none") not in ("none",) + tuple(power_parts(root)):
        needs_driver("the power chip %s" % a["power"]["part"], 8)


def ask(answers_path):
    """The answers, from a file or a person."""
    if answers_path:
        return board_config.loads(Path(answers_path).read_text(encoding="utf-8"))
    root = HERE.parent

    def q(prompt, choices=None, kind=str, default=None):
        while True:
            hint = " [%s]" % "/".join(choices) if choices else ""
            hint += " (%s)" % default if default is not None else ""
            got = input("%s%s: " % (prompt, hint)).strip() or default
            if got is None:
                continue
            if choices and got not in choices and got != "other":
                print("  one of: %s, or other" % ", ".join(choices))
                continue
            try:
                return kind(got)
            except ValueError:
                print("  a whole number")

    def pins(names):
        out = {}
        for n in names:
            got = input("  GPIO of %s (blank: not wired): " % n).strip()
            if got:
                out[n] = int(got)
        return out

    a = {"board": {"id": q("board id (the name every tool takes)"),
                   "dir": q("directory under firmware/"),
                   "name": q("its name as a person says it"),
                   "chip": q("chip", list(board_caps.CHIPS)),
                   "flash_mb": q("flash in MB", kind=int, default="16"),
                   "psram": q("PSRAM", list(PSRAM))}}
    if q("a screen?", ["y", "n"]) == "y":
        a["panel"] = {"controller": q("panel controller", sorted(panels(root))),
                      "w": q("width", kind=int, default="320"),
                      "h": q("height", kind=int, default="240")}
        if panels(root).get(a["panel"]["controller"], ("",))[0] == "moy_lcd":
            a["panel"]["pclk_hz"] = q("write clock in Hz", kind=int, default="40000000")
            a["panel"]["pins"] = pins(("sck", "mosi", "miso", "tft_cs", "tft_dc"))
            bl = input("  GPIO of the backlight (blank: the power chip drives it): ").strip()
            if bl:
                a["panel"]["backlight"] = int(bl)
    a["touch"] = {"kind": q("touch controller", ["none"] + sorted(board_config.TOUCH_KINDS))}
    a["input"] = {"driver": q("keys on the kernel's bus", ["none"] + sorted(input_drivers(root)))}
    if a["input"]["driver"] != "none":
        a["input"]["int"] = q("  GPIO of its interrupt line", kind=int)
    a["card"] = {"kind": q("TF card", ["none", "spi"])}
    if a["card"]["kind"] == "spi":
        a["card"]["sd_cs"] = q("  GPIO of the card's select", kind=int)
    a["audio"] = {"codec": q("audio", ["none", "i2s"] + sorted(board_config.CODECS))}
    if a["audio"]["codec"] != "none":
        a["audio"]["rate"] = q("  sample rate", kind=int, default="22050")
        a["audio"]["pins"] = pins(("bck", "ws", "dout", "mclk"))
    a["power"] = {"part": q("power chip", ["none"] + sorted(power_parts(root)))}
    if any(a[k].get(v, "none") != "none" for k, v in
           (("touch", "kind"), ("input", "driver"), ("power", "part"))) or \
            a["audio"]["codec"] in board_config.CODECS:
        a["bus"] = {"sda": q("I2C SDA GPIO", kind=int), "scl": q("I2C SCL GPIO", kind=int),
                    "hz": q("I2C clock in Hz", kind=int, default="400000")}
    return a


# -- the copy ---------------------------------------------------------------------


def git(root, *args, **kw):
    return subprocess.run(["git", "-C", str(root)] + list(args), check=True,
                          capture_output=True, text=True, **kw).stdout


def copy_twin(root, a, twin_dir, keep):
    """The twin's tracked files under the new names; of its own C modules
    only those in `keep`, which the answers take."""
    b = a["board"]
    src = Path(twin_dir)
    dst = Path(root) / "firmware" / b["dir"]
    old_board = re.search(r'^BOARD="(\w+)"', (src / "build.sh").read_text(), re.M).group(1)
    new_board = "MOYBYTE_" + b["id"].upper()
    image = board_config.load(src)["flash"]["image"]       # dist/<d>/<name>.bin
    old_dist, old_name = image.split("/")[1], Path(image).stem
    rel = src.relative_to(root)
    for f in git(root, "ls-files", str(rel)).split():
        part = Path(f).relative_to(rel)
        if part.parts[0] == "native" and len(part.parts) > 2 and part.parts[1] not in keep:
            continue
        out = dst / Path(*[p.replace(old_board, new_board) for p in part.parts])
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(root) / f, out)
    for csv in dst.glob("boards/*/partitions-*.csv"):
        csv.rename(csv.with_name("partitions-moybyte-%s.csv" % b["id"].replace("_", "-")))
    sub = [(old_board, new_board), ("dist/%s" % old_dist, "dist/%s" % b["id"]),
           (old_name, "moybyte_%s" % b["id"]), ("moybyte_%s_manifest" % facts(src)["ota"],
                                                "moybyte_%s_manifest" % b["id"]),
           ("ota_identity %s " % facts(src)["ota"], "ota_identity %s " % b["id"])]
    _edit(dst / "build.sh", sub)
    csv = next(dst.glob("boards/*/partitions-*.csv")).name
    _edit(next(dst.glob("boards/*/sdkconfig.board")),
          [(r'(CONFIG_PARTITION_TABLE_CUSTOM_FILENAME=)"[^"]*"', r'\1"%s"' % csv)], regex=True)
    return dst


def _edit(path, subs, regex=False):
    text = path.read_text(encoding="utf-8")
    for old, new in subs:
        text = re.sub(old, new, text, flags=re.M) if regex else text.replace(old, new)
    path.write_text(text, encoding="utf-8")


# -- what the answers decide ------------------------------------------------------


def configure(root, a, dst, twin_facts, generate):
    b = a["board"]
    toml = dst / "board.toml"
    text = toml.read_text(encoding="utf-8")         # [board]'s and [flash]'s, the first
    for key, val in (("name", b["dir"]), ("ota", b["id"]),
                     ("image", "dist/%s/moybyte_%s.bin" % (b["id"], b["id"]))):
        text = re.sub(r'^%s(\s*)= "[^"]*"' % key, r'%s\1= "%s"' % (key, val), text, 1, re.M)
    toml.write_text(text, encoding="utf-8")
    if a.get("power", {}).get("part", "none") == "none":
        _edit(toml, [(r'^board_c = .*\n', "")], regex=True)
    if generate:
        _replace_hardware(toml, a)
        _edit(toml, [(r'^screen = "[^"]*"', 'screen = "%s"' % a["panel"]["controller"])],
              regex=True)
    cmake = next(dst.glob("boards/*/mpconfigboard.cmake"))
    header = next(dst.glob("boards/*/mpconfigboard.h"))
    name = 'MICROPY_HW_BOARD_NAME="Moybyte %s"' % b["name"]
    _edit(cmake, [(r'MICROPY_HW_BOARD_NAME="[^"]*"', name)], regex=True)
    _edit(header, [(r'(#define MICROPY_HW_BOARD_NAME\s+)"[^"]*"', r'\1"Moybyte %s"' % b["name"]),
                   (r'(#define MOY_SHARES_BOARD\s+)"[^"]*"', r'\1"%s"' % b["id"])], regex=True)
    _psram(cmake, b["psram"], twin_facts["psram"])
    _flash(next(dst.glob("boards/*/sdkconfig.board")), b["flash_mb"])
    if "panel" in a:
        _panel_define(root, cmake, header, a["panel"])
    _input_define(root, header, a.get("input", {}).get("driver", "none"))
    if a.get("power", {}).get("part", "none") == "none":
        _define(header, "MOY_LCD_BOARD_HOOKS", None)
    for m in set(own_modules(twin_facts["path"])) - set(own_modules(dst)):
        _edit(dst / "native" / "micropython.cmake",
              [(r"^include\(\$\{CMAKE_CURRENT_LIST_DIR\}/%s/micropython\.cmake\)\n" % m, "")],
              regex=True)
    (dst / "README.md").write_text(readme(a, twin_facts), encoding="utf-8")


def _define(header, name, value):
    """Set `#define name (value)` where it stands (a new one goes before the
    header's closing #endif), or remove it where value is None."""
    text = header.read_text(encoding="utf-8")
    pat = re.compile(r"^(#define\s+%s\s+)\(?[^)\n]*\)?[ \t]*$\n?" % name, re.M)
    if value is None:
        text = pat.sub("", text)
    elif pat.search(text):
        text = pat.sub(lambda m: "%s(%s)\n" % (m.group(1), value), text)
    else:
        at = text.rindex("#endif")
        text = text[:at] + "#define %-35s (%s)\n" % (name, value) + text[at:]
    header.write_text(text, encoding="utf-8")


def _psram(cmake, want, had):
    if want == had:
        return
    if want == "none":
        raise Refused("a board without PSRAM takes the C3 Zero's tier (guide step 17); "
                      "an S3 or P4 one has no twin")
    text = cmake.read_text(encoding="utf-8")
    if want == "octal" and "sdkconfig.spiram_oct" not in text:
        text = text.replace("    boards/sdkconfig.spiram_sx\n",
                            "    boards/sdkconfig.spiram_sx\n    boards/sdkconfig.spiram_oct\n")
    if want == "quad":
        text = text.replace("    boards/sdkconfig.spiram_oct\n", "")
    cmake.write_text(text, encoding="utf-8")


def _flash(sdkconfig, mb):
    text = sdkconfig.read_text(encoding="utf-8")
    m = re.search(r"^CONFIG_ESPTOOLPY_FLASHSIZE_(\d+)MB=y$", text, re.M)
    if m and int(m.group(1)) != mb:
        raise Refused("the twin's partition table is for %s MB of flash: a %d MB board "
                      "authors its own table (guide step 5)" % (m.group(1), mb))


def _panel_define(root, cmake, header, p):
    module, define = panels(root)[p["controller"]]
    if module == "moy_lcd":
        for d in [v for m, v in panels(root).values() if m == "moy_lcd" and v and v != define]:
            _define(header, d, None)
        if define and not _has_define(header, define):
            _define(header, define, 1)
        _define(header, "MOY_KERNEL_PANEL_W", p["w"])
        _define(header, "MOY_KERNEL_PANEL_H", p["h"])
    elif module == "moy_dsi":
        _edit(cmake, [(r"MOY_DSI_PANEL_\w+=1", define + "=1")], regex=True)


def _input_define(root, header, driver):
    want = input_drivers(root).get(driver)
    for d in input_drivers(root).values():
        if d != want:
            _define(header, d, None)
    if want and not _has_define(header, want):
        _define(header, want, 1)


def _has_define(header, name):
    return re.search(r"^#define\s+%s\b" % name, header.read_text(encoding="utf-8"), re.M)


# -- board.toml's hardware and profile, from the answers --------------------------


def _blocks(text):
    """board.toml split at its table headers: [(header, text)], the text
    before the first header under None."""
    out, head, cur = [], None, []
    for line in text.splitlines(keepends=True):
        m = re.match(r"^\[\[?([\w.]+)\]\]?\s*$", line)
        if m:
            out.append((head, "".join(cur)))
            head, cur = m.group(1), []
        cur.append(line)
    out.append((head, "".join(cur)))
    return out


def _replace_hardware(toml, a):
    """The [profile.*] tables and the [hardware] rows written from the
    answers in place of the twin's; the twin's `never` rows (the flash, the
    USB) and its pinless radio row stay, and every pin of the chip no row
    holds is `unused`."""
    cfg = board_config.load(toml.parent)
    keep = [r for r in cfg["hardware"]["resource"]
            if r["class"] == "never" or (r["name"] == "radio" and not r.get("pins"))]
    rows = _rows(a) + keep
    held = set()
    for r in rows:
        held |= set(board_config._pins_of(r))
    chip = board_config.CHIP_GPIO[cfg["hardware"]["chip_gpio"]]["gpio"]
    unused = sorted(set(chip) - held)
    new = _profile(a) + "[hardware]\nchip_gpio = %s\nunused = %s\n\n" % (
        _v(cfg["hardware"]["chip_gpio"]), _v(unused)) + "".join(_row(r) for r in rows)
    out, placed = [], False
    for head, body in _blocks(toml.read_text(encoding="utf-8")):
        if head and (head == "hardware" or head.startswith("hardware.") or head.startswith("profile.")):
            if not placed:
                out.append(new)
                placed = True
            continue
        out.append(body)
    toml.write_text("".join(out), encoding="utf-8")


def _rows(a):
    p, out = a["panel"], []
    spi = {k: p["pins"][k] for k in ("sck", "mosi", "miso", "tft_cs", "tft_dc") if k in p["pins"]}
    checks = ["panel"]
    if a.get("card", {}).get("kind") == "spi":
        spi["sd_cs"] = a["card"]["sd_cs"]
        checks.append("card")
    out.append({"name": "spi2", "check": checks, "check_canvas": [p["w"], p["h"]], "class": "os",
                "pins": spi, "why": "the panel%s on native/moy_lcd's SPI2"
                % (" and the TF card, which shares it" if "card" in checks else "")})
    if "bus" in a:
        i2c = {"sda": a["bus"]["sda"], "scl": a["bus"]["scl"]}
        if a.get("input", {}).get("driver", "none") != "none":
            i2c["pad_int" if a["input"]["driver"] == "pad3" else "kbd_int"] = a["input"]["int"]
        touch = a.get("touch", {}).get("kind", "none") != "none"
        on = [n for n, there in (("the touch", touch),
                                 ("the keys", a.get("input", {}).get("driver", "none") != "none"),
                                 ("the codec", a.get("audio", {}).get("codec") in board_config.CODECS),
                                 ("the power chip", a.get("power", {}).get("part", "none") != "none"))
              if there]
        row = {"name": "i2c0", "check": "touch" if touch else "none", "class": "os", "pins": i2c,
               "why": "the kernel's I2C bus: %s" % ", ".join(on)}
        if not touch:
            row["check_why"] = "a bus: the checks of the parts on it read it"
        out.append(row)
    au = a.get("audio", {})
    if au.get("codec", "none") != "none":
        out.append({"name": "speaker", "check": "none", "class": "os", "pins": au["pins"],
                    "check_why": "an I2S output with no read back",
                    "why": "the I2S output the console's mix plays through"})
    bl = {"bl": p["backlight"]} if "backlight" in p else []
    out.append({"name": "backlight", "check": "backlight", "class": "class", "api": "brightness",
                "pins": bl})
    if a.get("power", {}).get("part", "none") != "none":
        out.append({"name": "battery", "check": "battery", "class": "class", "api": "battery",
                    "pins": []})
    return out


def _profile(a):
    out = []
    if "bus" in a:
        out.append("[profile.bus]\nport = 0\nhz = %d\n" % a["bus"].get("hz", 400000))
    out.append("[profile.panel]\npclk_hz = %d\n" % a["panel"]["pclk_hz"])
    au = a.get("audio", {})
    if au.get("codec", "none") != "none":
        lines = ["i2s = 0", "rate = %d" % au.get("rate", 22050)]
        if au["codec"] in board_config.CODECS:
            lines.insert(0, "codec = %s" % _v(au["codec"]))
        out.append("[profile.speaker]\n" + "\n".join(lines) + "\n")
    t = a.get("touch", {}).get("kind", "none")
    if t != "none":
        out.append("[profile.touch]\nkind = %s\nswap = false\nflip_x = false\nflip_y = false\n"
                   % _v(t))
    return "\n".join(out) + "\n"


def _v(x):
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, str):
        return '"%s"' % x.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    if isinstance(x, (list, tuple)):
        return "[%s]" % ", ".join(_v(i) for i in x)
    if isinstance(x, dict):
        return "{%s}" % ", ".join("%s = %s" % (k, _v(v)) for k, v in x.items())
    return str(x)


def _row(r):
    order = ("name", "check", "check_why", "check_canvas", "class", "api", "bus", "pins", "why")
    keys = [k for k in order if k in r] + [k for k in r if k not in order]
    body = []
    for k in keys:
        v = r[k]
        if k == "api" and isinstance(v, tuple):
            v = list(v) if len(v) != 1 else v[0]
        body.append("%s = %s" % (k, _v(v)))
    return "[[hardware.resource]]\n" + "\n".join(body) + "\n\n"


def readme(a, f):
    b = a["board"]
    lines = ["# %s (`%s`)" % (b["name"], b["id"]), "",
             "Set up by `tools/new_board.py` from `%s` (`firmware/%s/`): its" % (f["ota"], f["dir"]),
             "sdkconfig fragment, patch ladder and module decisions, with this board's",
             "answers in `board.toml`. This file is the board's hardware authority: write",
             "each part, its pins and where each fact came from, how to reach download",
             "mode, and what is not yet confirmed (%s, step 19)." % GUIDE, "",
             "| answer | value |", "|---|---|",
             "| chip | %s, %d MB flash, %s PSRAM |" % (b["chip"], b["flash_mb"], b["psram"])]
    if "panel" in a:
        p = a["panel"]
        lines.append("| panel | %s, %dx%d |" % (p["controller"], p["w"], p["h"]))
    for k, v in (("touch", "kind"), ("input", "driver"), ("card", "kind"), ("audio", "codec"),
                 ("power", "part")):
        lines.append("| %s | %s |" % (k, a.get(k, {}).get(v, "none")))
    return "\n".join(lines) + "\n"


# -- the tables every board joins (guide step 18) ---------------------------------


def join_tables(root, a, f, twin_dir):
    """Add the board beside its twin in each table, as the twin is. ->
    the files changed."""
    b, root = a["board"], Path(root)
    tid, tdir, nid, ndir = f["ota"], Path(twin_dir).name, b["id"], b["dir"]
    changed = []

    def edit(rel, fn):
        p = root / rel
        old = p.read_text(encoding="utf-8")
        new = fn(old)
        if new != old:
            p.write_text(new, encoding="utf-8")
            changed.append(rel)

    def after_line(text, needle, make):
        """A copy of the first line holding `needle`, made by `make`, after it."""
        lines = text.splitlines(keepends=True)
        for i, line in enumerate(lines):
            if needle in line:
                return "".join(lines[:i + 1] + [make(line)] + lines[i + 1:])
        return text

    edit("tests/test_board_routing.py",
         lambda t: after_line(t, '    "%s": ' % tdir, lambda l: l.replace(tdir, ndir)))
    if f["tier"] != "headless":
        def peak(t):
            m = re.search(r'steps\.peak == \{[^}]*"%s": (\d+)' % b["chip"], t)
            return t if not m else t[:m.start(1)] + str(int(m.group(1)) + 1) + t[m.end(1):]
        edit("tests/test_board_pass.py", peak)
    edit("tools/make_licences.py",
         lambda t: re.sub(r'(\((?:"\w+", )*)"%s"((?:, "\w+")*\))' % tid,
                          r'\1"%s", "%s"\2' % (tid, nid), t))
    edit("tools/publish_firmware_release.py",
         lambda t: re.sub(r'"%s": "moybyte_\w+_app\.bin"' % tid,
                          lambda m: '%s, "%s": "moybyte_%s_app.bin"' % (m.group(0), nid, nid), t))
    why = "a new port (tools/new_board.py): its card waits for a maintainer's pass"
    edit("tests/test_site_flash.py",
         lambda t: re.sub(r"no_site_card = \{", 'no_site_card = {"%s": "%s", ' % (nid, why), t, 1)
         .replace(', }', '}'))
    edit("tests/test_installer_layout.py",
         lambda t: t.replace('"%s"' % tdir, '"%s", "%s"' % (tdir, ndir), 1)
         if '"%s"' % tdir in t.split("def test_the_one_slot_boards_are_the_converted_ones")[-1] else t)
    edit("tests/test_store_image.py",
         lambda t: after_line(t, '    "%s": ("%s"' % (tid, tdir),
                              lambda l: l.replace('"%s"' % tid, '"%s"' % nid).replace(tdir, ndir)))
    edit("device/moy_ota.py",
         lambda t: re.sub(r'("%s": "[^"]*")' % tid, r'\1, "%s": "%s"' % (nid, b["name"]), t, 1))
    edit("native/moy_play/moy_play.h", lambda t: _macro_lines(t, tid, nid))
    edit("tests/test_shares.py",
         lambda t: re.sub(r'(CONSOLES = \([^)]*"%s")' % tid, r'\1, "%s"' % nid, t))
    edit("tests/test_mem_ledger.py",
         lambda t: re.sub(r'(CONSOLES = \([^)]*"%s")' % tid, r'\1, "%s"' % nid, t))
    edit("tools/board_pass.py",
         lambda t: re.sub(r'((?:PAIR_CONSOLES = |SUITE_TARGET_S = \{b: [^(]*)\([^)]*"%s")' % tid,
                          r'\1, "%s"' % nid, t))
    edit("Makefile", lambda t: _makefile(t, tdir, ndir, nid))
    return changed


def _macro_lines(text, tid, nid):
    """Each `X("<twin>", ...)` line of a C table, copied for the new board
    after it; a copy of a table's last line ends that table instead."""
    out = []
    for line in text.splitlines(keepends=True):
        if not line.startswith('    X("%s",' % tid):
            out.append(line)
            continue
        new = line.replace('X("%s",' % tid, 'X("%s",' % nid, 1)
        if line.rstrip().endswith("\\"):
            out += [line, new]
        else:
            out += [line.rstrip("\n") + " \\\n", new]
    return "".join(out)


def _makefile(text, tdir, ndir, nid):
    m = re.search(r"^firmware-build-([\w-]+):\n\tfirmware/%s/build\.sh\n" % re.escape(tdir),
                  text, re.M)
    if not m:
        return text
    tname, nname = m.group(1), nid.replace("_", "-")
    block = re.search(r"^firmware-build-%s:\n.*?firmware-monitor-%s:\n(?:\t[^\n]*\n)+"
                      % (tname, tname), text, re.M | re.S)
    new = block.group(0).replace(tdir, ndir).replace("-%s:" % tname, "-%s:" % nname)
    text = text[:block.end()] + "\n" + new + text[block.end():]
    phony = " ".join("firmware-%s-%s" % (v, nname) for v in ("build", "flash", "monitor"))
    return re.sub(r"^(\.PHONY: board-modules .*)$", r"\1 " + phony, text, 1, flags=re.M)


# -- the run ----------------------------------------------------------------------


def validate(dst):
    """board.toml as every tool reads it: the hardware rule, the profile, the
    capability set."""
    board_config.hardware(dst)
    board_config.profile(dst)
    return board_caps.caps(dst)


def make(root, a, use_git=True):
    """Set the board up under `root`. -> (twin id, board dir, the tables
    changed, whether [hardware] was written, the twin's own modules kept)."""
    check(root, a)
    tid, tdir = twin(root, a)
    f = dict(facts(tdir), dir=Path(tdir).name, path=tdir)
    keep = {a.get("power", {}).get("part")} & {f["power"]} - {"none"}
    if "panel" in a:
        keep |= {panels(root)[a["panel"]["controller"]][0]} & set(own_modules(tdir))
    generate = "panel" in a and panels(root)[a["panel"]["controller"]][0] == "moy_lcd"
    dst = copy_twin(root, a, tdir, keep)
    configure(root, a, dst, f, generate)
    changed = join_tables(root, a, f, tdir)
    if "tools/make_licences.py" in changed:
        subprocess.run([sys.executable, str(Path(root) / "tools/make_licences.py"), "build"],
                       check=True, capture_output=True)
        changed.append("runtime/system/licences.py")
    validate(dst)
    if use_git:
        git(root, "add", str(dst.relative_to(root)), *changed)
    return tid, dst, changed, generate, sorted(keep)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--answers", help="a TOML file of answers (docs/board_port_guide.md, step 1)")
    ap.add_argument("--build", action="store_true", help="build the image after")
    ap.add_argument("--no-git", action="store_true", help="add nothing to git")
    ap.add_argument("--root", default=str(HERE.parent), help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    try:
        a = ask(args.answers)
        tid, dst, changed, generate, kept = make(args.root, a, use_git=not args.no_git)
    except (Refused, ValueError) as exc:
        print("new_board: %s" % exc, file=sys.stderr)
        return 2
    b = a["board"]
    print("new_board: %s from %s, in %s" % (b["id"], tid, os.path.relpath(dst, args.root)))
    print("  the tables it joined: %s" % ", ".join(changed))
    for m in kept:
        print("  native/%s is a copy of %s's own module: before the merge it moves to the "
              "shared native/ with both boards taking it (step 8)" % (m, tid))
    if not generate:
        print("  [hardware] and [profile.*] are %s's: edit them for this board (step 3)" % tid)
    stale = sorted(str(p.relative_to(dst)) for p in dst.glob("modules/*.py")
                   if re.search(r"\b%s\b" % re.escape(tid), p.read_text(encoding="utf-8")))
    print("  the board's modules are %s's: write its run_desktop and smokes (step 7)%s"
          % (tid, "; these name it: " + ", ".join(stale) if stale else ""))
    build = args.build or (not args.answers and input("build it now? [y/N] ").strip() == "y")
    if build:
        return subprocess.call([str(Path(args.root) / "tools/board.py"), "pass", b["id"],
                                "--build-only"])
    print("next: tools/board.py pass %s --build-only (step 9), then flash and bring it up "
          "(step 10)" % b["id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
