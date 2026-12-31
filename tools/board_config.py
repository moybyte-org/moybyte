#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   load                a board's board.toml, parsed
#   staged_modules      the shared Python modules a board freezes
#   native_modules      the shared native modules a board compiles in
#   impls               the native twins a board's decision takes
#   stage_native        stage the native modules and write their cmake list
#   sdkconfig_required  the stale-sdkconfig guard's list
#   headroom_floor      the OTA-slot headroom the build's size guard demands
#   hardware            the [hardware] table, checked against its chip's GPIO list
#   stage               stage the Python modules
#   board_values        the constants a board's runtime reads (board_values.py)
#   mirror              the content-keyed tree copy both stagers write through
#   Setting             one sdkconfig.board assignment and its prose
#   TomlError           a board.toml the parser refuses
"""Read a board's `board.toml` and stage its modules (#161 Phase 3).

WHY THIS EXISTS. A board's definition used to live in six places in three
languages (issue #161), and the piece that hurt first was the STAGING LIST:
each board's `build.sh` named, by hand, every shared `runtime/*.py` it wanted
frozen. An allowlist answers the wrong question. It asks "did somebody remember
to add this module?" when the question is "is there a reason this module must
not cross?" -- so a new shared module is invisible to a board until someone
edits a shell script, and the failure is silent, because every consumer in this
tree is capability-gated and a missing module reads as a missing FEATURE.

So the boards now do what `firmware/web_runner/build.sh` already did: stage
everything, DENY what must not cross, and record the reason beside the denial.
`board.toml` holds both -- the list and the prose -- because #161's own sketch
says the rationale has to move with the data ("a board file with the
constraints stripped out is worse than what we have now").

WHY THE PARSER IS IN HERE. `board.toml` is read by a build that may be running
on nothing but the system `python3`: `requires-python` is >=3.10, `tomllib`
arrived in 3.11, and `tomli` is not a declared dependency. A third-party import
in the build path would mean a board that cannot be built without `make setup`.
So this file parses the small TOML subset the board files actually use, in the
stdlib, and `tests/test_board_toml.py` cross-checks it against real `tomllib`/
`tomli` when one is importable -- which it is in the dev venv and in CI, since
pytest itself depends on `tomli` below 3.11. One implementation everywhere,
verified by an independent one.

Usage from a build script:

    python3 tools/board_config.py stage firmware/<board>/

Usage from a test:

    from tools.board_config import staged_modules
    staged_modules(TDECK)      # {"console.py": Path(".../runtime/shell/console.py")}
"""

import fnmatch
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# A minimal TOML reader: tables, arrays of tables, strings, string arrays,
# booleans, integers. Deliberately NOT a full implementation -- see the module
# docstring for why it exists at all, and test_board_toml.py for the check that
# it agrees with the real thing on the files it actually reads.
# ---------------------------------------------------------------------------


class TomlError(ValueError):
    pass


class _Parser:
    def __init__(self, text):
        self.s = text
        self.n = len(text)
        self.i = 0

    # -- lexing helpers ------------------------------------------------------

    def _skip(self, newlines=True):
        while self.i < self.n:
            c = self.s[self.i]
            if c in " \t\r":
                self.i += 1
            elif c == "\n":
                if not newlines:
                    return
                self.i += 1
            elif c == "#":
                while self.i < self.n and self.s[self.i] != "\n":
                    self.i += 1
            else:
                return

    def _expect(self, lit):
        if not self.s.startswith(lit, self.i):
            raise TomlError("expected %r at offset %d" % (lit, self.i))
        self.i += len(lit)

    def _bare_key(self):
        start = self.i
        while self.i < self.n and (self.s[self.i].isalnum()
                                   or self.s[self.i] in "_-"):
            self.i += 1
        if self.i == start:
            raise TomlError("expected a key at offset %d" % self.i)
        return self.s[start:self.i]

    def _key_path(self):
        path = [self._bare_key()]
        while self.i < self.n and self.s[self.i] == ".":
            self.i += 1
            path.append(self._bare_key())
        return path

    # -- values --------------------------------------------------------------

    def _string(self):
        if self.s.startswith('"""', self.i):
            self.i += 3
            if self.s.startswith("\n", self.i):      # TOML trims one leading NL
                self.i += 1
            end = self.s.find('"""', self.i)
            if end < 0:
                raise TomlError("unterminated multi-line string")
            out = self.s[self.i:end]
            self.i = end + 3
            return _unescape(out)
        if self.s.startswith("'''", self.i):
            self.i += 3
            if self.s.startswith("\n", self.i):
                self.i += 1
            end = self.s.find("'''", self.i)
            if end < 0:
                raise TomlError("unterminated multi-line literal string")
            out = self.s[self.i:end]
            self.i = end + 3
            return out
        quote = self.s[self.i]
        self.i += 1
        buf = []
        while self.i < self.n:
            c = self.s[self.i]
            if c == "\\" and quote == '"':
                buf.append(self.s[self.i:self.i + 2])
                self.i += 2
                continue
            if c == quote:
                self.i += 1
                return _unescape("".join(buf)) if quote == '"' else "".join(buf)
            if c == "\n":
                raise TomlError("newline in a single-line string")
            buf.append(c)
            self.i += 1
        raise TomlError("unterminated string")

    def _array(self):
        self._expect("[")
        out = []
        while True:
            self._skip(True)
            if self.i >= self.n:
                raise TomlError("unterminated array")
            if self.s[self.i] == "]":
                self.i += 1
                return out
            out.append(self._value())
            self._skip(True)
            if self.i < self.n and self.s[self.i] == ",":
                self.i += 1

    def _inline(self):
        """An inline table, `{k = v, ...}`, on one line (TOML 1.0)."""
        self._expect("{")
        out = {}
        while True:
            self._skip(False)
            if self.i < self.n and self.s[self.i] == "}" and not out:
                self.i += 1
                return out
            key = self._bare_key()
            self._skip(False)
            self._expect("=")
            if key in out:
                raise TomlError("duplicate key %r at offset %d" % (key, self.i))
            out[key] = self._value()
            self._skip(False)
            if self.i < self.n and self.s[self.i] == "}":
                self.i += 1
                return out
            self._expect(",")

    def _value(self):
        self._skip(False)
        c = self.s[self.i]
        if c in "\"'":
            return self._string()
        if c == "[":
            return self._array()
        if c == "{":
            return self._inline()
        if self.s.startswith("true", self.i):
            self.i += 4
            return True
        if self.s.startswith("false", self.i):
            self.i += 5
            return False
        start = self.i
        while self.i < self.n and self.s[self.i] not in ",]}\n#":
            self.i += 1
        raw = self.s[start:self.i].strip()
        try:
            return int(raw, 0)
        except ValueError:
            pass
        try:
            return float(raw)
        except ValueError:
            raise TomlError("unsupported value %r at offset %d" % (raw, start))

    # -- statements ----------------------------------------------------------

    def parse(self):
        root = {}
        cur = root
        while True:
            self._skip(True)
            if self.i >= self.n:
                return root
            if self.s.startswith("[[", self.i):
                self.i += 2
                path = self._key_path()
                self._expect("]]")
                parent = _descend(root, path[:-1])
                cur = {}
                parent.setdefault(path[-1], []).append(cur)
            elif self.s[self.i] == "[":
                self.i += 1
                path = self._key_path()
                self._expect("]")
                cur = _descend(root, path)
            else:
                key = self._bare_key()
                self._skip(False)
                self._expect("=")
                cur[key] = self._value()


def _descend(root, path):
    node = root
    for part in path:
        nxt = node.setdefault(part, {})
        if isinstance(nxt, list):            # [[a.b]] then [a.b.c]: last table
            nxt = nxt[-1]
        node = nxt
    return node


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}


def _unescape(s):
    if "\\" not in s:
        return s
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt in _ESCAPES:
                out.append(_ESCAPES[nxt])
                i += 2
                continue
            if nxt == "\n":                  # line-continuation in a multiline
                i += 2
                while i < len(s) and s[i] in " \t\r\n":
                    i += 1
                continue
        out.append(c)
        i += 1
    return "".join(out)


def loads(text):
    """Parse the TOML subset the board files use."""
    return _Parser(text).parse()


# ---------------------------------------------------------------------------
# The board file itself.
# ---------------------------------------------------------------------------


# THE VARIANT. One board whose chip is sold in two kinds that no one image
# runs on (an ESP32-P4 before and from v3) declares the second as
# `[variant.<name>]`: `ota`, the id its images, its OTA index and its dist/
# folder go by, and `sdkconfig`, the fragment (from the repo's root) that
# follows the board's own. MOYBYTE_VARIANT=<name> names it to a build and to
# every tool that reads the board; without it the board is the first kind.
# Everything else is the one board's.
VARIANT_KEYS = ("ota", "sdkconfig")


def variant(board_dir, cfg=None):
    """The [variant] table MOYBYTE_VARIANT names for this board, or None
    where it names none or the board has none of that name."""
    name = os.environ.get("MOYBYTE_VARIANT")
    if not name:
        return None
    if cfg is None:
        cfg = loads((Path(board_dir) / "board.toml").read_text(encoding="utf-8"))
    v = cfg.get("variant", {}).get(name)
    if v is not None and sorted(v) != sorted(VARIANT_KEYS):
        raise ValueError("%s/board.toml: [variant.%s] has exactly %s"
                         % (board_dir, name, ", ".join(VARIANT_KEYS)))
    return v


def load(board_dir):
    """The parsed `board.toml` of `board_dir`, as THE VARIANT has it."""
    path = Path(board_dir) / "board.toml"
    cfg = loads(path.read_text(encoding="utf-8"))
    v = variant(board_dir, cfg)
    if v is not None:
        first, cfg["board"]["ota"] = cfg["board"]["ota"], v["ota"]
        if "flash" in cfg:
            cfg["flash"]["image"] = cfg["flash"]["image"].replace(
                "dist/%s/moybyte_%s." % (first, first), "dist/%s/moybyte_%s." % (v["ota"], v["ota"]))
    return cfg


def headroom_floor(board_dir):
    """`(ota id, floor in bytes)`: the OTA-slot headroom the board's app image
    must keep, `[image] headroom_floor_kib`. The build's size guard fails
    under it; a board with an OTA id and no floor is an error, not a pass.
    A declared 0 is a written decision to keep only the slot-fit guard."""
    cfg = load(board_dir)
    ota = cfg.get("board", {}).get("ota")
    kib = cfg.get("image", {}).get("headroom_floor_kib")
    if not ota:
        raise ValueError("%s/board.toml: [board] has no ota id" % board_dir)
    if not isinstance(kib, int) or isinstance(kib, bool) or kib < 0:
        raise ValueError("%s/board.toml: [image] headroom_floor_kib must be a "
                         "non-negative integer, got %r" % (board_dir, kib))
    return ota, kib * 1024


def static_dram_max(board_dir):
    """`[image] static_dram_max`: the bytes of static DRAM the board's image
    may keep (tools/image_ledger.py, THE STATIC DRAM), or None where the
    board pins none."""
    got = load(board_dir).get("image", {}).get("static_dram_max")
    if got is not None and (not isinstance(got, int) or isinstance(got, bool) or got <= 0):
        raise ValueError("%s/board.toml: [image] static_dram_max must be a positive "
                         "integer, got %r" % (board_dir, got))
    return got


WEB_CONSOLES = ("addon", "online")


def web_console(board_dir):
    """Where the board's browser console comes from, `[web] console`:
    "addon" (the default), the add-on cart in its store that its image names;
    "online", its pack from a mirror by digest
    (docs/web_console_online_2026-11.md), so its install and cable flash put
    no add-on in its store."""
    got = load(board_dir).get("web", {}).get("console", "addon")
    if got not in WEB_CONSOLES:
        raise ValueError('%s/board.toml: [web] console must be one of %s, got %r'
                         % (board_dir, ", ".join(WEB_CONSOLES), got))
    return got


def core_carts(root=ROOT):
    """The core carts' ids, `moy_seed.CORE`, read from its source: the one
    place the set is written, which a tool reads without the store."""
    import ast
    tree = ast.parse(runtime_file("moy_seed.py", root).read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "CORE" for t in node.targets):
            return tuple(ast.literal_eval(node.value))
    raise ValueError("moy_seed.py names no CORE")


def _roster(board_dir):
    roster = load(board_dir).get("roster", {})
    if not isinstance(roster, dict):
        raise ValueError("%s/board.toml: [roster] must be a table" % board_dir)
    return roster


def roster_only(board_dir):
    """The system carts a board's image carries, when `[roster] image` cuts
    the roster: "core" the core set (core_carts), a list of cart ids the core
    set and those; () where the image carries every one ("all")."""
    image = _roster(board_dir).get("image", "all")
    if image == "all":
        return ()
    if image == "core":
        return core_carts()
    if isinstance(image, list) and all(isinstance(s, str) for s in image):
        core = core_carts()
        return core + tuple(c for c in image if c not in core)
    raise ValueError('%s/board.toml: [roster] image must be "all", "core" or a list '
                     'of cart ids' % board_dir)


def roster_install(board_dir):
    """The official carts a board's store gets at flash time beside the
    image's, `[roster] install` (cart ids): the website's install writes
    them into its new store (tools/store_image.py), and a cable flash into a
    store that lacks one whose removal it did not record
    (tools/board_flash.py's install_carts); ()."""
    got = _roster(board_dir).get("install", [])
    if not isinstance(got, list) or not all(isinstance(s, str) for s in got):
        raise ValueError("%s/board.toml: [roster] install must be a list of cart ids"
                         % board_dir)
    return tuple(got)


# -- the hardware (docs/os_2026-11/hardware.md section 1) ---------------------
#
# Each chip's GPIO, and the pads no `lease` row may hold on any board: the
# strapping pins, the flash's and the PSRAM's, and the USB PHYs'. The P4's
# flash, PSRAM, MIPI lanes and USB 2.0 port have pads outside its GPIO matrix.
CHIP_GPIO = {
    "esp32s3": {
        "gpio": tuple(range(0, 22)) + tuple(range(26, 49)),
        "strapping": (0, 3, 45, 46),
        "flash_psram": tuple(range(26, 38)),    # octal flash/PSRAM: 33-37 too
        "usb": (19, 20),
    },
    "esp32c3": {
        "gpio": tuple(range(0, 22)),
        "strapping": (2, 8, 9),
        "flash_psram": tuple(range(11, 18)),    # 11 is VDD_SPI; no PSRAM to fit
        "usb": (18, 19),
    },
    "esp32p4": {
        "gpio": tuple(range(0, 55)),
        "strapping": (34, 35, 36, 37, 38),
        "flash_psram": (),
        "usb": (24, 25, 26, 27),                # the two USB 1.1 PHYs
    },
}
HW_CLASSES = ("os", "class", "lease", "never")
# The device APIs a `class` row may name (hardware.md section 1), and the
# device-tier module that serves each where one exists: a board whose row names
# it stages that module. `http`, `mic`, `lora` and `ble` are served by shared
# runtime modules (runtime/system/devices.py) over C drivers, which read the
# board's `hw_defines`; the `lora` stack compiles only where a row names its
# API (native/moy_net/moy_lora.h, THE IMAGE).
DEVICE_APIS = {
    "battery": "battery.py", "brightness": None, "alarms": None, "mic": None,
    "http": None, "media": None, "gps": None, "lora": None, "ble": None,
    "usb": None, "midi": None, "camera": None, "leds": None,
}


# The lease rows a board may offer, by name (native/moy_kernel/moy_lease.h):
# `gpio`, a pin set; `uart<n>` and `spi<n>`, a unit riding the gpio row
# (`bus = "gpio"`), its pins named in this order, the defaults a take may
# replace with other pins of the gpio row.
LEASE_PINS = {"gpio": None, "uart": ("tx", "rx"), "spi": ("sck", "mosi", "miso")}


def _lease_kind(name):
    for kind in LEASE_PINS:
        rest = name[len(kind):] if name.startswith(kind) else None
        if rest is not None and (rest == "" if kind == "gpio" else
                                 len(rest) == 1 and rest.isdigit()):
            return kind
    return None


def _lease_row(where, r, pins):
    name = r.get("name", "")
    kind = _lease_kind(name)
    if kind is None:
        raise ValueError("%s: the lease row %r is not gpio, uart<n> or spi<n>"
                         % (where, name))
    want = LEASE_PINS[kind]
    if want is not None:
        named = r.get("pins")
        if not isinstance(named, dict) or tuple(named) != want or r.get("bus") is None:
            raise ValueError("%s: the lease row %s rides a bus and names its pins %s"
                             % (where, name, ", ".join(want)))


def lease_spec(board_dir):
    """The board's lease rows as moy_lease_offer's spec ("gpio:0,1/uart1:4,5"),
    or None where it offers none."""
    hw = hardware(board_dir)
    if hw is None:
        return None
    out = []
    for r in hw[2]:
        if r["class"] != "lease":
            continue
        out.append("%s:%s" % (r["name"], ",".join(str(p) for p in r["pins"])))
    return "/".join(out) or None


def lease_defines(board_dir):
    """Each `lease` row that lists its pins as `MOY_LEASE_<ROW>_PINS`, the pins
    comma-separated (`{ MOY_LEASE_GPIO_PINS }` is a C array): the Zero's
    `/gpio` allowlist is its `gpio` row. Empty for a target with no table."""
    hw = hardware(board_dir)
    if hw is None:
        return []
    named = load(board_dir)["hardware"]["resource"]
    out = []
    for r in hw[2]:
        row = [x for x in named if x.get("name") == r["name"]][0]
        if r["class"] == "lease" and isinstance(row.get("pins"), list):
            out.append(("MOY_LEASE_%s_PINS" % r["name"].upper(),
                        ",".join(str(p) for p in row["pins"])))
    return out


def hw_defines(board_dir):
    """The `[hardware]` table as C defines, for the drivers a `class` row's
    device API names: `MOY_API_<API>` 1 for each API a class row names, and
    `MOY_HAS_<ROW>_<PIN>` 1 for each named pin of a class or os row (the LoRa
    row's `MOY_HAS_LORA_RST`, its bus's `MOY_HAS_SPI2_RADIO_CS`): whether a
    driver is compiled in. The pin's GPIO is the profile's (`profile_pins`),
    read at boot. Empty for a target with no table."""
    hw = hardware(board_dir)
    if hw is None:
        return []
    apis = []
    for r in hw[2]:
        if r["class"] == "class":
            for a in r["api"]:
                d = "MOY_API_" + a.upper()
                if (d, 1) not in apis:
                    apis.append((d, 1))
    has = [("MOY_HAS_%s_%s" % (row.upper(), pin.upper()), 1)
           for row, pin, _gpio in profile_pins(board_dir)]
    return apis + has


def profile_pins(board_dir):
    """[(row, pin, gpio)]: every named pin of a class or os row, the
    profile's pin table (native/moy_kernel/moy_board.h). Empty for a target
    with no `[hardware]` table."""
    hw = hardware(board_dir)
    if hw is None:
        return []
    named = load(board_dir)["hardware"]["resource"]
    out = []
    for r in hw[2]:
        row = [x for x in named if x.get("name") == r["name"]][0]
        if r["class"] in ("class", "os") and isinstance(row.get("pins"), dict):
            for k, v in row["pins"].items():
                out.append((r["name"], k, v))
    return out


# board.toml [profile.<device>]: what a driver reads beside its row's pins,
# one table a device (native/moy_kernel/moy_board.h, THE PROFILE). Each key's
# kind: "uint" a whole number >= 0, "int" any whole number, "bool", "edges"
# (touch's four edges, each [bounds, gains] of up to MOY_BOARD_EDGE_BANDS),
# or a dict, a name of the part it maps to its C number. A key in the second
# set may be left out: 0, false or none, which the driver reads as its own.
TOUCH_KINDS = {"gt911": 1, "gsl3680": 2, "axs15231": 3, "ft6x36": 4}  # moy_drivers.h MOY_TOUCH_*
CODECS = {"es8311": 1, "aw88298": 2}                                  # moy_board.h MOY_BOARD_CODEC_*
MIC_ADCS = {"es7210": 1, "es8311": 2}                                 # moy_board.h MOY_BOARD_ADC_*
ES7210_ADDR = 0x40                                                    # moy_mic.h MOY_MIC_ES7210_ADDR
EDGE_BANDS = 4                                                        # moy_board.h MOY_BOARD_EDGE_BANDS
PROFILE = {
    "bus": ({"port": "uint", "hz": "uint"}, {"stretch_us": "uint"}),
    "card": ({"ldo_reg": "uint"}, {}),
    "panel": ({"pclk_hz": "uint"}, {}),
    "mic": ({"adc": MIC_ADCS}, {}),
    "speaker": ({"i2s": "uint", "rate": "uint"},
                {"codec": CODECS, "mclk_whole": "bool", "pa_active_low": "bool"}),
    "touch": ({"kind": TOUCH_KINDS, "swap": "bool", "flip_x": "bool", "flip_y": "bool"},
              {"addr": "uint", "yx": "bool", "clear_first": "bool", "extrapolate": "bool",
               "hold_ms": "uint", "raw_x0": "int", "raw_y0": "int", "raw_w": "uint",
               "raw_h": "uint", "edge_w": "uint", "edge_h": "uint", "edges": "edges",
               "palm_small": "uint", "palm_large": "uint", "palm_near": "uint"}),
}
# What a device absent from the profile reads as, where 0 would name a unit.
PROFILE_ABSENT = {"bus": {"port": -1}, "speaker": {"i2s": -1}}


def _profile_value(where, key, kind, v):
    if isinstance(kind, dict):
        if v not in kind:
            raise ValueError("%s %s %r is not one of %s" % (where, key, v, sorted(kind)))
        return kind[v]
    if kind == "bool":
        if not isinstance(v, bool):
            raise ValueError("%s %s must be true or false" % (where, key))
        return int(v)
    if kind == "edges":
        ok = (isinstance(v, list) and len(v) == 4 and all(
            isinstance(e, list) and len(e) == 2 and all(
                isinstance(b, list) and len(b) <= EDGE_BANDS
                and all(isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 65536
                        for n in b) for b in e) for e in v))
        if not ok:
            raise ValueError("%s %s must be four edges, each [bounds, gains] of at most "
                             "%d whole numbers" % (where, key, EDGE_BANDS))
        return v
    if isinstance(v, bool) or not isinstance(v, int) or (kind == "uint" and v < 0):
        raise ValueError("%s %s must be a whole number%s" % (where, key,
                                                             " >= 0" if kind == "uint" else ""))
    return v


def profile(board_dir):
    """board.toml [profile] checked: {device: {key: C value}}, only the
    devices the board has. Refuses an unknown device or key, a missing
    required key, a value of the wrong kind, and a kernel bus on a chip with
    one I2C controller (the device bus needs it)."""
    cfg = load(board_dir)
    got = cfg.get("profile", {})
    out = {}
    for dev, table in got.items():
        where = "%s/board.toml [profile.%s]" % (board_dir, dev)
        if dev not in PROFILE:
            raise ValueError("%s: no such device (the profile has %s)"
                             % (where, ", ".join(PROFILE)))
        need, may = PROFILE[dev]
        for key in table:
            if key not in need and key not in may:
                raise ValueError("%s has no %r (it takes %s)"
                                 % (where, key, ", ".join(list(need) + list(may))))
        for key in need:
            if key not in table:
                raise ValueError("%s needs %s" % (where, key))
        out[dev] = {k: _profile_value(where, k, dict(need, **may)[k], v)
                    for k, v in table.items()}
    if "bus" in out and cfg.get("hardware", {}).get("chip_gpio") == "esp32c3":
        raise ValueError("%s/board.toml [profile.bus]: the C3 has one I2C controller, "
                         "the device bus's" % board_dir)
    _mic_adc(board_dir, cfg, out)
    return out


def _mic_adc(board_dir, cfg, out):
    """A microphone's ADC named, and one the board can have. A PDM microphone
    (its row has a clk) has none. The ES7210's I2C address is the GSL3680
    touch's too: a board with that touch once sent the ADC's registers to it,
    which answered, and recorded zeros."""
    rows = cfg.get("hardware", {}).get("resource", [])
    pins = next((r.get("pins") or {} for r in rows if r.get("name") == "mic"), None)
    where = "%s/board.toml [profile.mic]" % board_dir
    adc = out.get("mic", {}).get("adc")
    if pins is None or "clk" in pins or "din" not in pins:
        if adc is not None:
            raise ValueError("%s: the board has no `mic` row with an ADC" % where)
        return
    if adc is None:
        raise ValueError("%s needs adc, one of %s" % (where, sorted(MIC_ADCS)))
    if adc == MIC_ADCS["es7210"] and out.get("touch", {}).get("addr") == ES7210_ADDR:
        raise ValueError("%s: the touch controller is at the ES7210's address, 0x%02x"
                         % (where, ES7210_ADDR))
    if adc == MIC_ADCS["es8311"] and out.get("speaker", {}).get("codec") != CODECS["es8311"]:
        raise ValueError("%s: the es8311 is the speaker's codec, which this board's is not" % where)


ORIENTATIONS = ("portrait", "landscape")


def orientations(board_dir):
    """board.toml [panel] orientations, checked: the board's own (its glass,
    the panel's check_canvas) first, then the one the console's screen turns
    to, or None where the board declares one orientation (no Screen row)."""
    cfg = load(board_dir)
    got = cfg.get("panel", {}).get("orientations")
    if got is None:
        return None
    where = "%s/board.toml [panel] orientations" % board_dir
    if not isinstance(got, list) or sorted(got) != sorted(ORIENTATIONS):
        raise ValueError("%s must name both of %s, the board's own first"
                         % (where, ", ".join(ORIENTATIONS)))
    g = glass(board_dir)
    if g is None:
        raise ValueError("%s needs [panel] diagonal_in and the panel's check_canvas" % where)
    if got[0] != ("portrait" if g[2] > g[1] else "landscape"):
        raise ValueError("%s: the first is the board's own, its check_canvas %dx%d"
                         % (where, g[1], g[2]))
    return tuple(got)


def flips(board_dir):
    """board.toml [panel] flips, checked: whether the panel scans the other way
    up by itself (its MADCTL), so that Settings' Screen offers each way up. A
    board that says nothing does not."""
    got = load(board_dir).get("panel", {}).get("flips", False)
    if not isinstance(got, bool):
        raise ValueError("%s/board.toml [panel] flips is true or false" % board_dir)
    return got


def profile_header(board_dir):
    """moy_board.gen.h's text: this image's board profile as C, the pin table
    and MOY_BOARD_IMAGE (native/moy_kernel/moy_board.h)."""
    pins = profile_pins(board_dir)
    prof = profile(board_dir)
    lines = ["// AUTO-GENERATED by tools/board_config.py from %s/board.toml: this"
             % Path(board_dir).resolve().name,
             "// image's board profile (moy_board.h). Never edited by hand.", ""]
    if pins:
        lines.append("static const moy_board_pin_t MOY_BOARD_PINS[] = {")
        lines += ['    {"%s", "%s", %d},' % p for p in pins]
        lines += ["};", ""]
    lines.append("static const moy_board_t MOY_BOARD_IMAGE = {")
    lines.append("    .pins = %s, .npins = %d," % ("MOY_BOARD_PINS" if pins else "NULL",
                                                    len(pins)))
    if orientations(board_dir):
        lines.append("    .turns = true,")
    if flips(board_dir):
        lines.append("    .flips = true,")
    for dev in PROFILE:
        vals = dict(prof[dev]) if dev in prof else dict(PROFILE_ABSENT.get(dev, {}))
        if not vals:
            continue
        parts = []
        for k, v in vals.items():
            if k == "edges":
                v = "{%s}" % ", ".join("{{%s}, {%s}}" % (", ".join(map(str, e[0])) or "0",
                                                         ", ".join(map(str, e[1])) or "0")
                                       for e in v)
            elif k in ("ldo_reg", "addr"):
                v = "0x%X" % v
            parts.append(".%s = %s" % (k, v))
        lines.append("    .%s = {%s}," % (dev, ", ".join(parts)))
    lines += ["};", ""]
    return "\n".join(lines)


def _pins_of(row):
    pins = row.get("pins", [])
    return list(pins.values()) if isinstance(pins, dict) else list(pins)


def hardware(board_dir):
    """The board's `[hardware]` table, checked: `(chip_gpio, unused, rows)`,
    each row a dict with its `pins` as a list and its `api` as a tuple, or
    None for a target with no table (the browser). Raises ValueError for a
    table that breaks a rule: an unknown chip or class, a pin outside the
    chip or in two places, a pin of the chip in none, an `os` or `never` row
    without its why, a `class` row naming no known device API, a `lease`
    row holding a strapping, flash, PSRAM or USB pad, or a unit `lease` row
    naming a unit an `os` or `class` row drives or the flash's SPI host."""
    hw = load(board_dir).get("hardware")
    if hw is None:
        return None
    where = "%s/board.toml [hardware]" % board_dir
    chip = CHIP_GPIO.get(hw.get("chip_gpio"))
    if chip is None:
        raise ValueError("%s: chip_gpio %r is not one of %s"
                         % (where, hw.get("chip_gpio"), sorted(CHIP_GPIO)))
    seen = {}
    for pin in hw.get("unused", []):
        seen.setdefault(pin, []).append("unused")
    rows = []
    banned = set(chip["strapping"]) | set(chip["flash_psram"]) | set(chip["usb"])
    for r in hw.get("resource", []):
        name, cls = r.get("name"), r.get("class")
        if cls not in HW_CLASSES:
            raise ValueError("%s: %s's class %r is not one of %s"
                             % (where, name, cls, HW_CLASSES))
        if cls in ("os", "never") and not str(r.get("why", "")).strip():
            raise ValueError("%s: the %s row %s says no why" % (where, cls, name))
        api = r.get("api", ())
        api = (api,) if isinstance(api, str) else tuple(api)
        if cls == "class" and (not api or any(a not in DEVICE_APIS for a in api)):
            raise ValueError("%s: the class row %s names %r, not a device API"
                             % (where, name, api))
        pins = _pins_of(r)
        if cls == "lease" and banned & set(pins):
            raise ValueError("%s: the lease row %s holds %s, a strapping, "
                             "flash, PSRAM or USB pad"
                             % (where, name, sorted(banned & set(pins))))
        if cls == "lease":
            _lease_row(where, r, pins)
        if not (cls == "lease" and r.get("bus")):
            for pin in pins:
                seen.setdefault(pin, []).append(name)
        rows.append(dict(r, pins=pins, api=api))
    for r in rows:
        if r["class"] == "lease" and r.get("bus"):
            bus = [b for b in rows if b["name"] == r["bus"] and b["class"] == "lease"
                   and not b.get("bus")]
            if not bus or not set(r["pins"]) <= set(bus[0]["pins"]):
                raise ValueError("%s: the lease row %s rides %r, which must be a "
                                 "lease row holding its pins" % (where, r["name"], r["bus"]))
            # A unit the OS drives is never leased: the T-Deck's SPI2 carries
            # its panel and card, and a leased host would take the bus from them.
            own = [b["class"] for b in rows if b["name"] == r["name"] and b["class"] != "lease"]
            if own:
                raise ValueError("%s: the lease row %s is a unit an %s row drives"
                                 % (where, r["name"], own[0]))
            if _lease_kind(r["name"]) == "spi" and int(r["name"][3:]) < 2:
                raise ValueError("%s: the lease row %s is the flash's SPI host"
                                 % (where, r["name"]))
    for pin, names in sorted(seen.items()):
        if pin not in chip["gpio"]:
            raise ValueError("%s: GPIO%s is not a pad of %s"
                             % (where, pin, hw["chip_gpio"]))
        if len(names) > 1:
            raise ValueError("%s: GPIO%s is in %s" % (where, pin, names))
    missing = sorted(set(chip["gpio"]) - set(seen))
    if missing:
        raise ValueError("%s: GPIO %s in no row and not unused" % (where, missing))
    return hw["chip_gpio"], list(hw.get("unused", [])), rows


def _shared(cfg):
    return cfg.get("modules", {}).get("shared", {})


def denials(board_dir):
    """{filename: entry} -- every shared module this board refuses, with why.

    Empty on an allowlist board (see `shared_strategy`): there, the reason a
    module does not cross is that nothing asked for it, and the prose lives on
    the groups that DO ask.
    """
    return {e["file"]: e for e in _shared(load(board_dir)).get("deny", [])}


def shared_strategy(board_dir):
    """"denylist" (the console boards) or "allowlist" (the headless Zero).

    WHY BOTH EXIST, since one of them is obviously the house style. A denylist
    is right when the source tree's default answer is YES: `runtime/` IS the
    console, so a new shared module belongs on a console board unless somebody
    writes down why not (#161). The Zero is not a console -- no glass, no
    carts, no Workstation -- so the default answer there is NO, and a denylist
    would spell that as forty denials all saying "there is no console" plus a
    silent miss every time a forty-first module appears. Which shape a board
    uses is therefore a claim about the board, declared in its own file, and
    `tests/test_staging_closure.py` is what makes an allowlist safe: it derives
    the frozen set from the declaration and fails on an import that cannot
    resolve, which is exactly the failure mode an allowlist has.
    """
    return _shared(load(board_dir)).get("strategy", "denylist")


def lazy_imports(board_dir):
    """{module name: entry} -- imports declared UNREACHABLE on this board.

    A ladder like `try: import blocks / except ImportError: from runtime import
    blocks` is mandatory by construction: neither branch is a fallback, so the
    closure suite calls the module required. It is required for anything that
    can REACH the call -- and on a board that freezes no console, nothing can.
    Declared here, with the reason, rather than staged: the alternative is 95KB
    of block compiler in both OTA slots for a function with no caller.
    """
    return {e["module"]: e for e in _shared(load(board_dir)).get("lazy", [])}


def renames(board_dir):
    """{source filename: destination filename} for modules staged under
    another name (`font.py` -> `moy_font.py`, which is what the device's
    `moy_gfx.text` kernel imports)."""
    return {e["file"]: e["as"] for e in _shared(load(board_dir)).get("rename", [])}


# A folder by this name, anywhere under the shared source tree, holds modules
# no board stages: the host's own (its ctypes bindings, the simulator glue).
HOST_ONLY_DIR = "host"


def shared_sources(src_dir):
    """{basename: Path} -- every module under the shared source tree
    (`runtime/`), subfolders included, `__init__.py` aside.

    The tree is ONE flat module namespace kept in folders: a board stages each
    file flat into `modules/`, and the host's package path spans every folder
    (runtime/__init__.py), so a basename may exist once. A second is refused
    here, loudly, rather than staged over the first.
    """
    src_dir = Path(src_dir)
    out = {}
    for p in sorted(src_dir.rglob("*.py")):
        rel = p.relative_to(src_dir)
        if p.name == "__init__.py" or any(
                part == "__pycache__" or part.startswith(".")
                for part in rel.parts[:-1]):
            continue
        if p.name in out:
            raise SystemExit("%s holds two modules named %s: %s and %s -- "
                             "they stage flat, one name each"
                             % (src_dir, p.name, out[p.name].relative_to(src_dir),
                                rel))
        out[p.name] = p
    return out


def runtime_file(name, root=ROOT):
    """The Path of runtime module `name` (`"console.py"`), whichever folder of
    runtime/ holds it: the tree is one flat namespace, so a tool or a test
    names a module by its basename and never by its folder."""
    sources = shared_sources(Path(root) / "runtime")
    if name not in sources:
        raise FileNotFoundError("runtime/ holds no module named %s" % name)
    return sources[name]


def runtime_dirs(root=ROOT):
    """Every folder of runtime/ that holds modules a board stages, `host/`
    aside: what a CPython process puts on `sys.path` to import them bare, the
    way a board's flat `modules/` lets it."""
    src = Path(root) / "runtime"
    return sorted({str(p.parent) for p in shared_sources(src).values()
                   if not host_only(src, p)})


def host_only(src_dir, path):
    """True for a module under a `host/` folder of the shared source tree."""
    return HOST_ONLY_DIR in Path(path).relative_to(src_dir).parts[:-1]


def staged_modules(board_dir, root=ROOT):
    """{destination filename: source Path} -- what a FRESH build stages.

    Shared modules come from the denylist over every module under `runtime/`
    (`shared_sources`, subfolders included, staged flat) -- or, on a board
    that declares `strategy = "allowlist"`, from its own `[[modules.shared.
    group]]` list (see `shared_strategy` for when each is right). Either way
    a module under a `host/` folder never stages. Device modules always come
    from the per-group allowlist over `device/`. Two sources for one
    destination name is an error, never a silent overwrite.
    """
    board_dir, root = Path(board_dir), Path(root)
    cfg = load(board_dir)
    shared = _shared(cfg)
    out = {}

    ren = {e["file"]: e["as"] for e in shared.get("rename", [])}
    src_dir = root / shared.get("source", "runtime")
    sources = shared_sources(src_dir) if src_dir.is_dir() else {}

    def put(name, src):
        if name in out:
            raise SystemExit("%s/board.toml stages two files as %s: %s and %s"
                             % (board_dir, name, out[name], src))
        out[name] = src

    if shared.get("strategy") == "allowlist":
        for group in shared.get("group", []):
            for name in group["files"]:
                src = sources.get(name, src_dir / name)
                if name in sources and host_only(src_dir, src):
                    raise SystemExit("%s/board.toml stages %s, which lives in "
                                     "a host/ folder: host-only, never staged"
                                     % (board_dir, src.relative_to(root)))
                put(ren.get(name, name), src)
    else:
        deny = {e["file"] for e in shared.get("deny", [])}
        for name, p in sorted(sources.items()):
            if name in deny or host_only(src_dir, p):
                continue
            put(ren.get(name, name), p)

    device = cfg.get("modules", {}).get("device", {})
    if device:
        dev_dir = root / device["source"]
        for group in device.get("group", []):
            for name in group["files"]:
                if name in sources:
                    raise SystemExit(
                        "%s and %s share the name %s: a board stages both flat"
                        % (sources[name].relative_to(root),
                           (dev_dir / name).relative_to(root), name))
                put(name, dev_dir / name)
    # The store index is native (native/moy_index) unless a build sets
    # MOY_INDEX_IMPL=py (runtime/carts/moy_index.py): no Python one is frozen, so
    # `import moy_index` reaches the extensible builtin the module registers.
    if os.environ.get("MOY_INDEX_IMPL", "c") == "c":
        out.pop("moy_index.py", None)
    return out


def staged_packages(board_dir, root=ROOT):
    """{package name: source dir} -- directory-shaped modules staged whole."""
    cfg = load(board_dir)
    device = cfg.get("modules", {}).get("device", {})
    if not device:
        return {}
    dev_dir = Path(root) / device["source"]
    return {name: dev_dir / name for name in device.get("packages", [])}


def native_sources(board_dir):
    """[(name, table)] -- every `[native.<name>]` table that names a `source`
    directory, in file order. `shared` is the one every board has; a board
    may declare more, and the second one to exist is the P4 SILICON tier:
    `[native.p4]` over `native/p4/`, the modules two ESP32-P4 boards take
    (the PPA composite, the BLE-HID queue, the C6 shim, the DSI panel) and
    no S3 board could compile. It is a second SOURCE rather than four more
    denials on each S3 board because `native/p4/` carries no
    micropython.cmake of its own, so the shared scan never sees it -- a
    board says it has P4 silicon by naming the tier, and a board that does
    not name it has no reason to write four reasons."""
    cfg = load(board_dir).get("native", {})
    return [(k, v) for k, v in cfg.items()
            if isinstance(v, dict) and "source" in v]


def native_denials(board_dir):
    """{module name: entry} -- every shared NATIVE module this board refuses,
    across every native source it declares."""
    out = {}
    for _name, nat in native_sources(board_dir):
        for e in nat.get("deny", []):
            out[e["module"]] = e
    return out


def native_takes(board_dir):
    """{module name: entry} -- every shared NATIVE module this board TAKES by a
    written decision (`[[native.<source>.take]]`, a module and a `why`).

    The default for a shared module is still "yes", so most modules need no
    entry at all. A take is for the ones where crossing is itself the decision
    -- the WebAssembly engine, whose tier ships on every console board or on
    none (native/moy_wasm/README.md) -- so every board file says yes or no
    to it with a reason, and tests/test_board_toml.py holds each one to that."""
    out = {}
    for _name, nat in native_sources(board_dir):
        for e in nat.get("take", []):
            out[e["module"]] = e
    return out


# The parts a shared native module can be taken as: a take's `part` names one,
# and staging sets <MODULE>_PART before the module's micropython.cmake, which
# compiles that part alone. One source tree, never a second copy of a module.
NATIVE_PARTS = {
    # The Lua tier's services without the cart runtime, PICO-8 machine,
    # raster or glass (native/moycore/micropython.cmake, THE SERVICES PART):
    # a board that runs apps' services and no cart (owner, 2026-12-07, #320).
    "moycore": ("services",),
    # A C module run in place from the code area, without the relocating
    # loader or the process model (native/moy_elf/micropython.cmake, THE XIP
    # PART): a board whose slot has no room for them (#320).
    "moy_elf": ("xip",),
}


def native_parts(board_dir):
    """{module name: part} -- the shared native modules this board takes as a
    part (`part` on its take), each checked against NATIVE_PARTS."""
    out = {}
    for module, e in native_takes(board_dir).items():
        part = e.get("part")
        if part is None:
            continue
        if part not in NATIVE_PARTS.get(module, ()):
            raise ValueError("board.toml takes native %s as part %r, which it does not have"
                             % (module, part))
        out[module] = part
    return out


def _native_of(nat, root):
    """(module name, source dir) for one native source table."""
    deny = {e["module"] for e in nat.get("deny", [])}
    both = deny & {e["module"] for e in nat.get("take", [])}
    if both:
        raise ValueError("board.toml both takes and denies native %s"
                         % ", ".join(sorted(both)))
    src = Path(root) / nat.get("source", "native")
    return [(p.name, p) for p in sorted(src.iterdir())
            if p.is_dir() and (p / "micropython.cmake").exists()
            and p.name not in deny]


def native_modules(board_dir, root=ROOT):
    """The shared native (C) modules this board compiles in, in staged order.

    The [native.shared] denylist over `native/` -- the C-module twin of the
    Python staging above, and #161's same argument one tier down: every
    directory that carries a micropython.cmake crosses unless the board file
    denies it with a reason -- followed by every further source the board
    declares (`native_sources`). Boards with no [native] section return []
    (the web runner's emscripten staging is structurally different and stays
    in its build.sh).
    """
    out = []
    for _name, nat in native_sources(board_dir):
        out.extend(name for name, _p in _native_of(nat, root))
    return sorted(out)


def impls(board_dir):
    """{MOY_<NAME>_IMPL: value} -- the native twins this board's decision takes,
    from board.toml's `[native.impl]` (a name and `py` or `c`, with a `why`).

    The build exports each unless the environment already sets it, so a build
    can still ask for the other twin; tools/esp32_build_lib.sh does the
    exporting and the readers of the hook (the module fragments, `stage`) see
    one variable, whoever set it."""
    cfg = load(Path(board_dir).resolve()).get("native", {}).get("impl", {})
    out = {}
    for name, value in cfg.items():
        if name == "why":
            continue
        if value not in ("py", "c"):
            raise ValueError("board.toml [native.impl] %s is py or c, not %r"
                             % (name, value))
        out["MOY_%s_IMPL" % name.upper()] = value
    return out


# ---------------------------------------------------------------------------
# Content-keyed copies. Every staged file is an input a build compiles by
# mtime (ninja, MicroPython's makemanifest, make), so a copy that rewrites
# identical bytes recompiles and relinks an image nothing changed in. A file
# is written only when its bytes differ, and then as a fresh write: its mtime
# is now, newer than whatever was compiled from the old text, wherever the
# source's own mtime stands.
# ---------------------------------------------------------------------------


def write_if_changed(path, data):
    """Write `data` (bytes) to `path` unless it already holds them; True when
    it wrote."""
    path = Path(path)
    try:
        if path.stat().st_size == len(data) and path.read_bytes() == data:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".staging")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return True


def put(src, dest):
    """Copy `src` to `dest` unless `dest` already holds its bytes, mode
    included; True when it wrote."""
    wrote = write_if_changed(dest, Path(src).read_bytes())
    if (os.stat(src).st_mode & 0o777) != (os.stat(dest).st_mode & 0o777):
        shutil.copymode(src, dest)
    return wrote


HEADERS = ("*.h", "*.hpp", "*.inc")


def mirror(src, dest, ignore=(), keep=()):
    """Make `dest` hold exactly `src`'s tree, less names matching `ignore`,
    each file through `put`. Whatever else `dest` holds goes, except names
    matching `keep` (files a build generates INTO the staged copy). Returns
    the headers it wrote where `dest` had none (`redate_probes`)."""
    src, dest = Path(src), Path(dest)
    born = []

    def skip(name, patterns):
        return any(fnmatch.fnmatch(name, p) for p in patterns)

    want = set()
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = sorted(d for d in dirnames if not skip(d, ignore))
        rel = Path(dirpath).relative_to(src)
        want.add(rel)
        for f in filenames:
            if not skip(f, ignore):
                want.add(rel / f)
                to = dest / rel / f
                fresh = skip(f, HEADERS) and not to.exists()
                put(Path(dirpath) / f, to)
                if fresh:
                    born.append(to)
    if not dest.exists():
        dest.mkdir(parents=True)
    for dirpath, dirnames, filenames in os.walk(dest, topdown=False):
        rel = Path(dirpath).relative_to(dest)
        for f in filenames:
            if rel / f not in want and not skip(f, keep):
                (Path(dirpath) / f).unlink()
        for d in dirnames:
            p = Path(dirpath) / d
            if rel / d not in want and not any(p.iterdir()):
                p.rmdir()
    return born


def redate_probes(root):
    """Date NOW every file under `root` that asks `__has_include`, so make and
    ninja compile each again. A header that appears in a staged tree can turn
    such a probe from no to yes, and a probe that answered no left no
    dependency behind: the object it compiled to (a unit that compiles to
    nothing without its header, native/moy_app/moy_app_lua.c) is otherwise
    newer than everything make knows it read, and is kept (#456). A header
    that goes needs nothing: the dependency files name every header a unit
    read, and a missing one rebuilds it."""
    for p in Path(root).rglob("*"):
        if p.suffix in (".c", ".h", ".cpp", ".hpp", ".inc") and p.is_file():
            if b"__has_include" in p.read_bytes():
                os.utime(p)


def native_dest(board_dir):
    """Where `stage_native` puts the shared native modules, relative to the
    board dir -- board.toml `[native] dest`, or the default.

    A verb rather than a constant two readers restate: `tools/esp32_build_lib.sh`
    has to find the staged tree to generate the web blob into it, and had the
    default spelled out on its own side, where a board moving its dest would
    have gone unnoticed until the image shipped with no console."""
    cfg = load(Path(board_dir).resolve())
    return cfg.get("native", {}).get("dest", "native/.staged")


# What a native source dir may hold that was GENERATED for another build (the
# desktop binary's `moy_web_blob.gen.c`, written there by `make
# unix-micropython`). Never staged from the source: it is another build's text.
# The board's build generates its own into the staged copy, written only when
# its text moved, and the staging keeps it there between builds.
GENERATED = "*.gen.*"


# board.toml [input]: the input table's parameters a board overrides, each a
# compile definition every native module sees (moy_input.h has the defaults).
INPUT_PARAMS = {
    "repeat_delay_ms": "MOY_INPUT_REPEAT_DELAY_MS",
    "repeat_rate_ms": "MOY_INPUT_REPEAT_RATE_MS",
    "ball_coast": "MOY_INPUT_BALL_COAST",
    "ball_coast_rate": "MOY_INPUT_BALL_COAST_RATE",
    "isr_ring_max": "MOY_EV_ISR_DEPTH_MAX",
    "isr_iram": "MOY_INPUT_ISR_IRAM",
}


def input_defines(board_dir):
    """board.toml [input] as (DEFINE, value) pairs, in INPUT_PARAMS order;
    an unknown key or a value that is not a whole number >= 0 is refused."""
    return _param_defines(board_dir, "input", INPUT_PARAMS)


# board.toml [net]: the network's parameters a board overrides, each a compile
# definition every native module sees (native/moy_net/moy_ota.h and
# moy_fetch.h have the defaults).
NET_PARAMS = {
    "http_pool": "MOY_HTTPC_POOL",
    "radio_rest_ms": "MOY_NET_RADIO_REST_MS",
}


def net_defines(board_dir):
    """board.toml [net] as (DEFINE, value) pairs, as input_defines."""
    return _param_defines(board_dir, "net", NET_PARAMS)


# board.toml [services]: what the board gives the apps' services that run on
# it (native/moycore/moycore_svc.h, THE BUDGET) and the internal RAM it keeps
# free of them (THE FLOOR). A board without the table sets no budget: its
# services are held to MOYCORE_SVC_HEAP_MAX each alone.
SERVICES_PARAMS = {
    "ram_kib": "MOYCORE_SVC_BUDGET_KIB",
    "floor_kib": "MOYCORE_SVC_FLOOR_KIB",
}


def services_defines(board_dir):
    """board.toml [services] as (DEFINE, value) pairs, as input_defines."""
    return _param_defines(board_dir, "services", SERVICES_PARAMS)


# board.toml [lua]: the Lua heap's internal-SRAM floor once the desk is up
# (native/moycore/moycore_lua.c): the internal SRAM a run's VM leaves free,
# which the spine sets as moycore's DESK_SRAM_FLOOR once every boot-time
# internal claim has taken its own. Every board that builds the desk states
# it (tests/test_board_toml.py); a board without it keeps the boot floor.
LUA_PARAMS = {
    "desk_floor_kib": "MOYCORE_DESK_FLOOR_KIB",
}


def lua_defines(board_dir):
    """board.toml [lua] as (DEFINE, value) pairs, as input_defines."""
    return _param_defines(board_dir, "lua", LUA_PARAMS)


# board.toml [store]: the internal store's partition, as the kernel formats a
# new one (native/moy_store/moy_code.h, THE BOUNDARY). `code_floor_kib`
# declares the code area: a new store's LittleFS takes its first step of
# blocks alone, the area the rest, and LittleFS grows over the area as it
# needs, never into its last `code_floor_kib` (THE FLOOR). A board without
# one formats LittleFS to the partition's end and has no code area.
STORE_PARAMS = {
    "code_floor_kib": "MOY_CODE_FLOOR_KIB",
}


def store_defines(board_dir):
    """board.toml [store] as (DEFINE, value) pairs, as input_defines."""
    return _param_defines(board_dir, "store", STORE_PARAMS)


def code_floor_kib(board_dir):
    """The code area's room LittleFS never grows into, KiB (0: none)."""
    return dict(store_defines(board_dir)).get("MOY_CODE_FLOOR_KIB", 0)


# The public half of the key a Lua extent's signature verifies under
# (native/moy_store/moy_code.c, MOY_CODE_LUA_PUB): the release key's
# (tools/lua_sign.py's PUBLIC_KEY), which every image the build stages is
# built with. A bench image trusts the bench keys beside it and the OTA keys
# (tools/bench_keys.py).
def _signing_tools():
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import bench_keys
    import lua_sign
    return lua_sign, bench_keys


def lua_pub_define():
    """MOY_CODE_LUA_PUB's value: the release key's 32 bytes, comma-separated."""
    return ",".join("0x%02x" % b for b in bytes.fromhex(_signing_tools()[0].PUBLIC_KEY))


def code_area(board_dir):
    """Whether a new store on this board has a code area: a floor in its
    store's tail (`code_floor_kib`)."""
    return code_floor_kib(board_dir) > 0


def _param_defines(board_dir, table, params):
    got = load(board_dir).get(table, {})
    out = []
    for key in got:
        if key not in params:
            raise ValueError("%s/board.toml [%s] has no %r (it takes %s)"
                             % (board_dir, table, key, ", ".join(params)))
    for key, define in params.items():
        if key in got:
            v = got[key]
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise ValueError("%s/board.toml [%s] %s must be a whole number >= 0"
                                 % (board_dir, table, key))
            out.append((define, v))
    return out


# board.toml [canvas]: what the board's glass canvas is given beside its
# construction (device/device_canvas.py's DeviceCanvas), each measured on the
# board. A board without one gives none: the canvas's own None.
CANVAS_PARAMS = ("layer_shift_cost", "slide_ms", "page_slide")

# The generated module a board's runtime reads its board.toml constants from,
# staged with its modules (`stage`): its OTA id, its glass and its gauge.
BOARD_VALUES = "board_values.py"


def glass(board_dir):
    """(diagonal_in, w, h): the glass `board_dir`'s board.toml declares, its
    [panel] diagonal_in across its `panel` resource's check_canvas pixels;
    None where it declares no diagonal."""
    cfg = load(board_dir)
    diag = cfg.get("panel", {}).get("diagonal_in")
    if diag is None:
        return None
    wh = [r.get("check_canvas") for r in cfg.get("hardware", {}).get("resource", [])
          if r.get("name") == "panel" and r.get("check_canvas")]
    if not wh:
        raise ValueError("%s/board.toml declares [panel] diagonal_in without its "
                         "panel's check_canvas" % board_dir)
    return (float(diag), int(wh[0][0]), int(wh[0][1]))


def board_values(board_dir):
    """{NAME: value}: the constants board.toml gives a board's runtime, every
    name on every board, None where the board names none (a lever a board
    lacks is absence, never 0):

      BOARD              [board] ota, the id on every serial line and link
      PANEL_DIAGONAL_IN  [panel] diagonal_in, the glass in inches (#203)
      LAYER_SHIFT_COST   [canvas] layer_shift_cost (DeviceCanvas's)
      SLIDE_MS           [canvas] slide_ms (DeviceCanvas's)
      PAGE_SLIDE         [canvas] page_slide (DeviceCanvas's)
      BATTERY_ADC        the `battery` resource's pins.adc, ratio and
      BATTERY_RATIO      hold_mv (device/battery.py), where the row names a
      BATTERY_HOLD_MV    pin and the board reads it (api "battery"; a
                         power manager's row names none)
      DESK_GLASS         [panel] desk_glass, on a tier without glass of its
                         own (the browser's): the board whose glass a desk
                         there declares, as that board's `glass`
      TOUCH_GLASS        [panel] touch_glass, there too: the board whose
                         glass a touch page below the desk's room (a phone)
                         declares
    """
    cfg = load(board_dir)
    where = "%s/board.toml" % board_dir
    canvas = cfg.get("canvas", {})
    for key, v in canvas.items():
        if key not in CANVAS_PARAMS:
            raise ValueError("%s [canvas] has no %r (it takes %s)"
                             % (where, key, ", ".join(CANVAS_PARAMS)))
        if key == "page_slide":
            if v is not True:
                raise ValueError("%s [canvas] page_slide must be true, or left out" % where)
        elif isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ValueError("%s [canvas] %s must be a whole number > 0" % (where, key))
    panel = cfg.get("panel", {})
    diag = panel.get("diagonal_in")
    named = {}
    for key in ("desk_glass", "touch_glass"):
        named[key] = panel.get(key)
        if named[key] is not None:
            named[key] = glass(Path(board_dir).parent / named[key])
            if named[key] is None:
                raise ValueError("%s [panel] %s names a board without glass" % (where, key))
    if diag is not None and (isinstance(diag, bool) or not isinstance(diag, (int, float))
                             or diag <= 0):
        raise ValueError("%s [panel] diagonal_in must be inches > 0" % where)
    bat = [r for r in cfg.get("hardware", {}).get("resource", [])
           if r.get("name") == "battery" and isinstance(r.get("pins"), dict)
           and r.get("api") in ("battery", ["battery"])]
    bat = bat[0] if bat else {}
    return {
        "BOARD": cfg["board"].get("ota"),
        "PANEL_DIAGONAL_IN": None if diag is None else float(diag),
        "LAYER_SHIFT_COST": canvas.get("layer_shift_cost"),
        "SLIDE_MS": canvas.get("slide_ms"),
        "PAGE_SLIDE": canvas.get("page_slide"),
        "BATTERY_ADC": bat.get("pins", {}).get("adc"),
        "BATTERY_RATIO": bat.get("ratio"),
        "BATTERY_HOLD_MV": bat.get("hold_mv"),
        "DESK_GLASS": named["desk_glass"],
        "TOUCH_GLASS": named["touch_glass"],
    }


def board_values_as_module(board_dir):
    """An in-memory `board_values` module, so a host test can exec a board's
    moy_runtime without staging it."""
    import types
    mod = types.ModuleType("board_values")
    mod.__dict__.update(board_values(board_dir))
    return mod


def board_values_module(board_dir):
    """board_values.py's text: `board_values` as module constants."""
    lines = ['"""This board\'s board.toml constants (tools/board_config.py\'s',
             'board_values). Generated by the staging; never edited by hand."""', ""]
    for name, v in board_values(board_dir).items():
        lines.append("%s = %r" % (name, v))
    return "\n".join(lines) + "\n"


def stage_native(board_dir, root=ROOT, quiet=False):
    """Stage the shared native modules into <board>/<native.dest> and write the
    cmake include list the board's tracked native/micropython.cmake pulls in.

    The dest tree is mirrored from the sources each call (`mirror`): a module
    that stops being staged, or a file a module drops, cannot linger in a warm
    checkout, and an unchanged file keeps its mtime, so an unchanged build
    compiles nothing. Nothing in .staged/ is ever authored; the generated
    files a board build writes into it stay.
    """
    board_dir, root = Path(board_dir).resolve(), Path(root)
    mods = []
    for _name, nat in native_sources(board_dir):
        mods.extend(_native_of(nat, root))
    mods.sort()
    if not mods:
        return []
    dest = board_dir / native_dest(board_dir)
    dest.mkdir(parents=True, exist_ok=True)
    staged = {m for m, _src in mods} | {"micropython.cmake"}
    for p in dest.iterdir():
        if p.name not in staged:
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p)
            else:
                p.unlink()
    lines = ["# AUTO-GENERATED by tools/board_config.py from board.toml -- the"
             " shared native modules staged this build.",
             # Usermod sources are compiled TWICE and only one copy links: the
             # __idf_main one carries the IDF's -DNDEBUG, the micropython.elf
             # one -- the copy actually on the link line -- does not. So every
             # mp_obj_is_type() guard in a usermod stayed live as a real
             # __assert_func call path, in an image where py/vm.c and py/gc.c
             # are already built with NDEBUG. The .mk twins need no equivalent:
             # the unix and wasm ports put -DNDEBUG in their own CFLAGS.
             "target_compile_definitions(usermod INTERFACE NDEBUG)",
             # A path under the tree compiles as a relative one, in the code
             # (__FILE__) and in the ELF's debug lines alike, so the ELF, whose
             # digest the image's app description carries, is the same from
             # every checkout of one commit (tools/repro_check.py). The tree
             # is four up from firmware/<board>/native/.staged.
             'get_filename_component(MOY_TREE "${CMAKE_CURRENT_LIST_DIR}/../../../.." ABSOLUTE)',
             'idf_build_set_property(COMPILE_OPTIONS "-ffile-prefix-map=${MOY_TREE}=." APPEND)',
             'target_compile_options(usermod INTERFACE "-ffile-prefix-map=${MOY_TREE}=.")',
             # The debug lines carry no columns: the frozen content's C names
             # each module by its absolute path in a comment, and GCC stops
             # tracking columns at a source size that moves with the tree's
             # path, so two checkouts' ELFs differed in which columns they kept.
             'idf_build_set_property(COMPILE_OPTIONS "-gno-column-info" APPEND)']
    for define, v in (input_defines(board_dir) + net_defines(board_dir)
                      + services_defines(board_dir) + store_defines(board_dir)
                      + lua_defines(board_dir)):
        lines.append("target_compile_definitions(usermod INTERFACE %s=%d)" % (define, v))
    for define, v in hw_defines(board_dir):
        lines.append("target_compile_definitions(usermod INTERFACE %s=%d)" % (define, v))
        # The qstr scan preprocesses every source with the port's defines,
        # not the usermod's, so a source a hardware define gates (the `lora`
        # module, native/moy_net/moy_lora.h's THE IMAGE) is scanned as it
        # compiles only with the define given to the scan too.
        lines.append("list(APPEND MICROPY_CPP_DEF_EXTRA %s=%d)" % (define, v))
    for define, v in lease_defines(board_dir):
        lines.append('target_compile_definitions(usermod INTERFACE "%s=%s")' % (define, v))
    if any(m == "moy_lua" for m, _src in mods):
        # A unit that probes for the VM's headers fails where they are
        # missing (native/moy_app/moy_app_lua.c).
        lines.append("target_compile_definitions(usermod INTERFACE MOY_HAS_LUA=1)")
    if "installer" in load(board_dir):
        # An OS image can be tried where an installer writes the one before it
        # back (native/moy_kernel/moy_trial.h); the qstr scan's too, as above.
        lines.append("target_compile_definitions(usermod INTERFACE MOY_TRIAL=1)")
        lines.append("list(APPEND MICROPY_CPP_DEF_EXTRA MOY_TRIAL=1)")
    for define, v in [("MOY_CODE_LUA_PUB", lua_pub_define())] + _signing_tools()[1].defines():
        lines.append('target_compile_definitions(usermod INTERFACE "%s=%s")' % (define, v))
    spec = lease_spec(board_dir)
    if spec is not None:
        lines.append('target_compile_definitions(usermod INTERFACE "MOY_LEASE_ROWS=\\"%s\\"")'
                     % spec)
    for module, part in sorted(native_parts(board_dir).items()):
        lines.append('set(%s_PART "%s")' % (module.upper(), part))
    born = []
    for m, src in mods:
        born += mirror(src, dest / m, ignore=("__pycache__", "*.pyc", GENERATED),
                       keep=(GENERATED,))
        if m == "moy_kernel":
            write_if_changed(dest / m / "moy_board.gen.h",
                             profile_header(board_dir).encode("utf-8"))
        lines.append("include(${CMAKE_CURRENT_LIST_DIR}/%s/micropython.cmake)"
                     % m)
    if born:
        redate_probes(dest)
    mods = [m for m, _src in mods]
    write_if_changed(dest / "micropython.cmake",
                     ("\n".join(lines) + "\n").encode("utf-8"))
    if not quiet:
        denied = sorted(native_denials(board_dir))
        print("staged %d shared native modules into %s%s"
              % (len(mods), dest,
                 (" (denied by board.toml: %s)" % ", ".join(denied))
                 if denied else ""))
    return mods


# ---------------------------------------------------------------------------
# The board's sdkconfig fragment, read as DATA.
#
# `boards/<BOARD>/sdkconfig.board` is the ONE store of every ESP-IDF setting
# this repo decided for a board, prose included; the build's stale-sdkconfig
# guard derives its option list from here rather than restating a subset. It
# matters that there is no second copy: IDF only generates a build's sdkconfig
# when the file is ABSENT, so a setting the guard does not know about silently
# does nothing on a warm build dir.
# ---------------------------------------------------------------------------


_SETTING = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.*)$")


class Setting:
    """One decided ESP-IDF option: the assignment, and the prose beside it.

    `why` is the comment block above the setting in the fragment, shared by
    every option in its block; the build prints it when the option does not
    take.
    """

    __slots__ = ("option", "value", "why", "line")

    def __init__(self, option, value, why, line):
        self.option, self.value, self.why, self.line = option, value, why, line

    @property
    def assignment(self):
        """The literal line ESP-IDF writes into a generated sdkconfig when the
        setting takes -- what the guard greps for."""
        return "%s=%s" % (self.option, self.value)

    @property
    def disables(self):
        """`CONFIG_X=` or `CONFIG_X=n` -- a bool/choice member turned OFF.

        Both are legitimate fragment spellings (ESP-IDF's own defaults files
        use `=n`; a bare `n` cannot be anything else, a string value would be
        quoted). NOT checkable in a generated sdkconfig: an unset bool renders
        as `# CONFIG_X is not set`, but a choice member whose choice is hidden
        is omitted ENTIRELY, so a grep for either form false-alarms. Disables
        ride the fragment stamp instead. The `=n` spelling joined 2026-08-25:
        the P4's `CONFIG_BT_HCI_LOG_DEBUG_EN=n` (98419ff) was treated as a
        required literal, which the guard then reported inert on every build
        -- a warning locally, a red X on CI's cold second pass, and nothing
        wrong on the board."""
        return self.value in ("", "n")

    def __repr__(self):
        return "Setting(%s=%s @%d)" % (self.option, self.value, self.line)


def sdkconfig_path(board_dir):
    """The fragment of `board_dir`, which may be the firmware dir or the board
    def dir inside it (build.sh has both; callers should not have to care)."""
    board_dir = Path(board_dir)
    direct = board_dir / "sdkconfig.board"
    if direct.exists():
        return direct
    found = sorted(board_dir.glob("boards/*/sdkconfig.board"))
    if len(found) != 1:
        raise ValueError(
            "%s: expected exactly one boards/*/sdkconfig.board, found %d"
            % (board_dir, len(found)))
    return found[0]


def sdkconfig_settings(board_dir):
    """The board's decided settings, in file order, LAST ASSIGNMENT WINS.

    Last-wins is not a nicety: both S3 fragments set FLASHFREQ_80M=y up top as
    the board fact and turn it off again in the 120MHz MSPI block, so a guard
    reading the first would demand a line the build must not have.
    """
    path = sdkconfig_path(board_dir)
    lines = path.read_text(encoding="utf-8").splitlines()
    out = {}
    for i, raw in enumerate(lines):
        m = _SETTING.match(raw.strip())
        if not m:
            continue
        value = m.group(2).strip()
        if value[:1] not in ('"', "'") and "#" in value:
            value = value.split("#", 1)[0].strip()
        out[m.group(1)] = Setting(m.group(1), value, _why_above(lines, i), i + 1)
    return list(out.values())


def _why_above(lines, i):
    """The comment block above the setting at `lines[i]`, walking up over the
    other settings in its group (one block explains the whole block)."""
    j = i - 1
    while j >= 0 and _SETTING.match(lines[j].strip()):
        j -= 1
    end = j
    while j >= 0 and lines[j].lstrip().startswith("#"):
        j -= 1
    if j == end:
        return ""
    block = []
    for k in range(j + 1, end + 1):
        text = lines[k].lstrip()[1:]            # drop the '#'
        block.append((text[1:] if text[:1] == " " else text).rstrip())
    return "\n".join(block).strip()


def sdkconfig_required(board_dir):
    """The `CONFIG_X=value` lines a generated sdkconfig must carry -- the list
    build.sh used to spell out by hand."""
    return [s for s in sdkconfig_settings(board_dir) if not s.disables]


def sdkconfig_get(board_dir, option):
    """One setting's value, unquoted. The build reads the partition-table CSV
    name this way -- CONFIG_PARTITION_TABLE_CUSTOM_FILENAME has to name it
    anyway, so nothing else should."""
    for s in sdkconfig_settings(board_dir):
        if s.option == option:
            return s.value.strip('"')
    raise KeyError("%s sets no %s" % (sdkconfig_path(board_dir), option))


# ---------------------------------------------------------------------------
# Staging (what build.sh calls).
# ---------------------------------------------------------------------------


def _tracked(dest):
    """Files git tracks under `dest` -- the board-AUTHORED modules, which the
    prune must never touch.

    Asked from INSIDE `dest` rather than repo-relative, so the answer is right
    for any checkout layout and the prune can be exercised against a throwaway
    tree in a test. No git, or no repo, returns None -- and a prune that cannot
    tell authored from staged does not run at all, because the failure mode of
    guessing is deleting somebody's source file.
    """
    try:
        out = subprocess.run(["git", "ls-files"], cwd=str(dest),
                             capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return {Path(line).name for line in out.split() if line}


def stage(board_dir, root=ROOT, quiet=False):
    """Stage this board's modules into its `modules/` tree, and prune strays."""
    board_dir, root = Path(board_dir).resolve(), Path(root)
    cfg = load(board_dir)
    mods = cfg.get("modules", {})
    dest = board_dir / mods.get("dest", "modules")
    dest.mkdir(parents=True, exist_ok=True)

    wanted = staged_modules(board_dir, root)
    missing = sorted(n for n, p in wanted.items() if not p.exists())
    if missing:
        raise SystemExit("board.toml stages files that do not exist: %s"
                         % ", ".join(missing))
    for name, src in sorted(wanted.items()):
        put(src, dest / name)

    for name, src in sorted(staged_packages(board_dir, root).items()):
        mirror(src, dest / name, ignore=("__pycache__", "*.pyc"))
    write_if_changed(dest / BOARD_VALUES, board_values_module(board_dir).encode("utf-8"))

    removed = []
    if mods.get("prune"):
        keep = set(mods.get("keep", [])) | set(wanted) | {BOARD_VALUES}
        tracked = _tracked(dest)
        if tracked is None:
            print("board_config: git unavailable -- skipping the stale prune")
        else:
            for p in sorted(dest.glob("*.py")):
                if p.name in keep or p.name in tracked:
                    continue
                p.unlink()
                removed.append(p.name)
    shutil.rmtree(dest / "__pycache__", ignore_errors=True)

    if not quiet:
        n_deny = len(_shared(cfg).get("deny", []))
        print("staged %d modules into %s (%d shared modules denied by "
              "board.toml)" % (len(wanted), dest.relative_to(root)
                               if str(dest).startswith(str(root)) else dest,
                               n_deny))
        if removed:
            print("  pruned %d stale staged file(s) no build produces any "
                  "more: %s" % (len(removed), ", ".join(removed)))
    return wanted, removed


def main(argv):
    if len(argv) >= 3 and argv[1] == "stage":
        stage(argv[2])
        return 0
    if len(argv) >= 3 and argv[1] == "stage-native":
        stage_native(argv[2])
        return 0
    if len(argv) >= 4 and argv[1] == "mirror":
        # mirror SRC DEST [--ignore PATTERN]...: a build script's content-keyed
        # copy of a tree.
        ignore = [argv[i + 1] for i in range(4, len(argv) - 1)
                  if argv[i] == "--ignore"]
        if Path(argv[2]).is_dir():
            if mirror(argv[2], argv[3], ignore=ignore):
                redate_probes(argv[3])
        else:
            put(argv[2], argv[3])
        return 0
    if len(argv) >= 3 and argv[1] == "impls":
        for name, value in sorted(impls(argv[2]).items()):
            print("%s=%s" % (name, value))
        return 0
    if len(argv) >= 3 and argv[1] == "native-dest":
        print(native_dest(argv[2]))
        return 0
    if len(argv) >= 3 and argv[1] == "web-console":
        print(web_console(argv[2]))
        return 0
    if len(argv) >= 3 and argv[1] == "list":
        for name in sorted(staged_modules(argv[2])):
            print(name)
        return 0
    if len(argv) >= 3 and argv[1] == "list-native":
        for name in native_modules(argv[2]):
            print(name)
        return 0
    if len(argv) >= 3 and argv[1] == "sdkconfig-required":
        # The stale-sdkconfig guard's list, derived from the board's fragment.
        for s in sdkconfig_required(argv[2]):
            print(s.assignment)
        return 0
    if len(argv) >= 3 and argv[1] == "roster-only":
        print(",".join(roster_only(argv[2])))
        return 0
    if len(argv) >= 3 and argv[1] == "roster-install":
        print(",".join(roster_install(argv[2])))
        return 0
    if len(argv) >= 3 and argv[1] == "headroom-floor":
        ota, floor = headroom_floor(argv[2])
        print("%d %s" % (floor, ota))
        return 0
    if len(argv) >= 3 and argv[1] == "variant":         # its id and fragment, or nothing
        kind = variant(argv[2])
        if kind is not None:
            print(kind["ota"], kind["sdkconfig"])
        return 0
    if len(argv) >= 4 and argv[1] == "sdkconfig-get":
        print(sdkconfig_get(argv[2], argv[3]))
        return 0
    if len(argv) >= 4 and argv[1] == "sdkconfig-why":
        for s in sdkconfig_settings(argv[2]):
            if s.option == argv[3]:
                print("%s:%d" % (sdkconfig_path(argv[2]), s.line))
                if s.why:
                    print(s.why)
                return 0
        return 1
    print(__doc__.strip().splitlines()[0], file=sys.stderr)
    print("usage: board_config.py stage|stage-native|list|list-native "
          "<board_dir>", file=sys.stderr)
    print("       board_config.py native-dest|impls|headroom-floor|web-console <board_dir>",
          file=sys.stderr)
    print("       board_config.py mirror SRC DEST [--ignore PATTERN]...",
          file=sys.stderr)
    print("       board_config.py sdkconfig-required|sdkconfig-get|"
          "sdkconfig-why <board_dir> [OPTION]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
