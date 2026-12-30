#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   part_of          which part of the image a linked input is
#   loaded_sections  the ELF's sections that take flash
#   static_dram      the internal RAM an image's C keeps for good, and its pin
#   sram_use         a P4 image's static code and data, by object, and its limit
#   map_inputs       the linker map's inputs, by size
#   frozen_module    which frozen module a section belongs to
#   breakdown        an image split by part, C module and frozen module
#   partitions       a board's partition table and its app slot
#   make_record      one build's record
#   records          a board's records, oldest first
#   select           which records the ledger shows
#   headroom         a record's room left in its slot
#   board_section    one board's section of the ledger
#   render           the ledger, whole
#   check            the --check comparison with the records
#   diff_lines       what moved between two records
#   diff_main        the diff command
#   record_main      the record command
#   main             the command line
"""docs/perf/image.md, written whole from the board builds' image records.

    python3 tools/image_ledger.py              each board's latest record
    python3 tools/image_ledger.py --check      fail when the file differs from
                                               what its records give
    python3 tools/image_ledger.py diff BOARD [OLD [NEW]]
                                               what moved between two of a
                                               board's records (a commit or a
                                               date each), by part, by C
                                               module and by frozen module
    python3 tools/image_ledger.py dram BOARD_DIR BUILD_DIR
                                               fail a build whose static DRAM
                                               is off its board's pin (THE
                                               STATIC DRAM), or a P4 image over
                                               SRAM_MAX (THE STATIC SRAM)
    python3 tools/image_ledger.py record BOARD_DIR BUILD_DIR APP_BIN
                                               what every board's build runs
                                               before its size guard; it
                                               prints the diff against the
                                               board's last build of another
                                               commit

THE RECORDS. Each board build (tools/esp32_build_lib.sh, before the size
guard, so a refused image is recorded too) reads its link map, its ELF and
mpy-tool's frozen_content.c, and appends one record to
`~/.cache/moybyte-image/<board>.jsonl` (MOYBYTE_IMAGE_DIR moves the directory):
the app image's bytes, the slot it must fit (the board's own partition CSV),
the headroom floor (board.toml `[image] headroom_floor_kib`), the flash map,
and the image's bytes by part. The records are this machine's, so the ledger
is committed when someone chooses to, never by the build; the build prints
the command.

WHAT A PART IS. The bytes an image carries are its loaded sections: the ELF's
allocated PROGBITS sections, the flash-mapped text and rodata and the
initialised RAM the bootloader copies. The link map attributes each input
section to the object that brought it, and each object falls in one part by its
path (`PARTS`, first match wins): the frozen Python console, our C (each
module under `native/`, named), MicroPython, the radios' stacks, mbedTLS, the C
library and the rest of ESP-IDF. The linker merges every object's C string
literals into one section and names the first object as its owner, so they are
a part of their own. What the image file holds beyond its sections (segment
headers, alignment, the checksum and hash) is `image format`.

THE FROZEN CONSOLE BY MODULE. mpy-tool names every symbol it writes after its
module (`fun_data_<module>_<scope>`, `const_obj_<module>_<n>`), so the map
gives each frozen module its bytecode, tables and constant objects. A string
or bytes constant's payload is an anonymous C literal: the compiler merges one
without a NUL into the C string literals and puts one with a NUL (a font, a
picture, a deflated seed cart) in the object's bare `.rodata`, so payloads are
counted from frozen_content.c instead. The qstr pool and the module table are
shared. A module's row is therefore not a part's share: it is what that
module costs the image, wherever the linker placed it.

THE SELECTION. Per board, the latest record (or the latest at or before
`--until`). The file's second line names each board's record by its date, so
`--check` regenerates exactly that file and new records do not turn it red.
`--check` skips, exit 0, where a board it names has no records on this machine
(CI has none).
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import json
import os
import re
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import board_config  # noqa: E402
import hot_code  # noqa: E402

FORMAT = 1
LEDGER = os.path.join(ROOT, "docs", "perf", "image.md")
GENERATED = ("<!-- GENERATED by tools/image_ledger.py from board build records. "
             "Do not edit it: regenerate it. -->")
ARGS_TAG = "<!-- image_ledger:"

RADIO_LIBS = (
    "net80211", "pp", "phy", "coexist", "core", "mesh", "espnow", "smartconfig",
    "wapi", "wpa_supplicant", "lwip", "bt", "btdm_app", "btbb", "ble_app",
    "esp_wifi", "esp_phy", "esp_coex", "esp_hosted", "esp_wifi_remote",
    "esp_netif", "mdns", "dhcpserver",
)
TOOLCHAIN_LIBS = ("c", "c_nano", "m", "m_nano", "gcc", "stdc++", "g", "gcov",
                  "supc++", "nosys")

# (part, test on the object path) in order; the first match names the part.
PARTS = (
    ("frozen Python console", lambda p: _obj(p) == "frozen_content.c.obj"),
    ("our C", lambda p: "/native/" in p or (_lib(p) or "").startswith("moy_")),
    ("MicroPython", lambda p: "esp-idf/main/libmain.a" in p
     or "/micropython/" in p and "esp-idf/" not in p),
    ("radios: Wi-Fi, BT, lwIP", lambda p: _lib(p) in RADIO_LIBS),
    ("mbedTLS", lambda p: (_lib(p) or "").startswith(("mbed", "p256m", "everest"))),
    ("C library, compiler runtime", lambda p: _lib(p) in TOOLCHAIN_LIBS),
    ("ESP-IDF, the rest", lambda p: "esp-idf/" in p or "/esp-idf/" in p),
)
STRINGS = "C string literals (merged)"
FILL = "linker fill"
OVERHEAD = "image format"
OTHER = "other"
PART_ORDER = [p for p, _ in PARTS] + [STRINGS, FILL, OTHER, OVERHEAD]
TOP_NATIVE = 12
TOP_FROZEN = 16
SRAM_TOP = 12
SRAM_DAYS = 7                           # the ledger's growth is over this long
MOVERS = 12


def _obj(path):
    """The object's file name: an archive member's, or the path's last part."""
    m = re.search(r"\(([^()]+)\)$", path)
    return m.group(1) if m else os.path.basename(path)


def _lib(path):
    """`foo` of a path inside `libfoo.a` (a managed component's
    `espressif__foo` too), else None."""
    m = re.search(r"/lib([^/()]+)\.a(\(|$)", "/" + path)
    return m.group(1).replace("espressif__", "") if m else None


def native_module(path):
    """Our C module an object belongs to (`moy_ui`, `moy_wasm`), else None."""
    m = re.search(r"/native/(?:\.staged/)?([^/]+)/", path)
    if m:
        return m.group(1)
    lib = _lib(path) or ""
    if lib == "moy_wamr":
        return "moy_wasm"
    if lib.startswith("moy_"):
        return lib[:-5] if lib.endswith("_core") else lib
    return None


def part_of(path):
    for name, test in PARTS:
        if test(path):
            return name
    return OTHER


# -- the ELF and the map --------------------------------------------------------

def elf_sections(elf_path):
    """[(name, type, flags, size)] of an ELF32 little-endian file's sections."""
    with open(elf_path, "rb") as f:
        data = f.read()
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        raise ValueError("%s: not a little-endian ELF32" % elf_path)
    shoff, = struct.unpack_from("<I", data, 0x20)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 0x2E)
    heads = [struct.unpack_from("<IIIIIIIIII", data, shoff + i * shentsize)
             for i in range(shnum)]
    strtab = heads[shstrndx][4]

    def name(off):
        end = data.index(b"\0", strtab + off)
        return data[strtab + off:end].decode()

    return [(name(h[0]), h[1], h[2], h[5]) for h in heads]


def loaded_sections(elf_path):
    """{name: size} of the ELF's allocated PROGBITS sections: what an app image
    carries (ELF32, little-endian: both the S3's Xtensa and the P4's RISC-V)."""
    return {name: size for name, sh_type, flags, size in elf_sections(elf_path)
            if sh_type == 1 and flags & 2 and size}


# THE STATIC DRAM. The internal RAM an image's C keeps for good before its
# heap is made: the initialised and the zeroed data (`.dram0.data` and
# `.dram0.bss`). On a board without PSRAM (the C3) every byte of it is one
# less in the one heap a service's start is admitted against (#320), so the
# board pins it (`[image] static_dram_max` in its board.toml) and the build
# fails above the pin, and also more than DRAM_SLACK below it until the pin
# is lowered to the figure: a ratchet, so what a trim gave back is not
# spent again unseen.
STATIC_DRAM = (".dram0.data", ".dram0.bss")
DRAM_SLACK = 256


def static_dram(elf_path):
    """The image's static DRAM in bytes, None where its ELF has neither
    section."""
    got = [size for name, _t, _f, size in elf_sections(elf_path) if name in STATIC_DRAM]
    return sum(got) if got else None


# THE STATIC SRAM. A P4's code and data that lie in SRAM for good share one
# region, `sram_low`, which its link cannot pass (native/moy_kernel/moy_l2.c).
# An image over SRAM_MAX fails its build, with what grew since the last one
# under it, by object. The limit is every P4's and a little above the largest
# of them: raising it is a line of its commit, with its reason.
SRAM_MAX = 166_400
SRAM_SMALL = 256                        # an object's bytes a record names it from
SMALL = "(objects under %d bytes, and fill)" % SRAM_SMALL
_SRAM_OUT = re.compile(r"^\.(?:iram|dram)0\.")


def _object(path):
    """A linked object as a reader knows it: `moy_c6/modmoy_c6.c`,
    `freertos/tasks.c`."""
    m = re.search(r"lib([^/]+)\.a\((.+?)\.o(?:bj)?\)$", path)
    if m:
        return "%s/%s" % m.groups()
    return re.sub(r"\.o(?:bj)?$", "", "/".join(path.split("/")[-2:]))


def sram_use(map_path):
    """What an image's static code and data take of `sram_low`: {"used", "room",
    "objects": {object: bytes}}, None for a chip whose linker script has no
    such region."""
    with open(map_path, errors="replace") as f:
        text = f.read()
    region = re.search(r"^sram_low\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)", text, re.M)
    if region is None:
        return None
    at, size = (int(g, 16) for g in region.groups())
    outs = [(n, int(a, 16) + int(b, 16)) for n, a, b in re.findall(
        r"^(\.\S+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)", text, re.M) if _SRAM_OUT.match(n)]
    used = max(e for _n, e in outs if at <= e <= at + size) - at
    by_out, objects = {}, {}
    for out, sec, addr, n, obj in map_inputs(map_path, {n for n, _e in outs}):
        if at <= addr < at + size:
            by_out.setdefault(out, []).append((addr, n, sec, obj))
    for entries in by_out.values():
        for _sec, obj, n in _spans(entries):
            name = SMALL if obj is None else _object(obj)
            objects[name] = objects.get(name, 0) + n
    named = {k: v for k, v in objects.items() if v >= SRAM_SMALL and k != SMALL}
    rest = used - sum(named.values())
    return {"used": used, "room": size - used, "objects": dict(named, **({SMALL: rest} if rest else {}))}


def sram_verdict(board, use, recs, limit=None):
    """(ok, message) for a P4 build's static SRAM against SRAM_MAX; over it,
    what grew since the latest of the board's records under it."""
    limit = SRAM_MAX if limit is None else limit
    if use["used"] <= limit:
        return True, "Static SRAM: %s bytes of the P4s' limit of %s; %s left of the region" % (
            _b(use["used"]), _b(limit), _b(use["room"]))
    out = ["!! Moybyte BUILD FAILED: %s's static code and data take %s bytes of SRAM, %s over "
           "the P4s' limit of %s (tools/image_ledger.py, SRAM_MAX): move it to flash or PSRAM, "
           "or raise the limit with its reason." % (
               board, _b(use["used"]), _b(use["used"] - limit), _b(limit))]
    was = [r["sram"] for r in recs if r.get("sram") and r["sram"]["used"] <= limit]
    if was:
        out += sram_grown(was[-1], use)
    else:
        out += ["  %-48s %9s" % (n, _b(v)) for n, v in
                sorted(use["objects"].items(), key=lambda kv: -kv[1])[:SRAM_TOP]]
    return False, "\n".join(out)


def sram_grown(was, use):
    """The objects that take more than in `was`, the largest growth first."""
    grown = [(n, x, y) for n, x, y in _moves(was["objects"], use["objects"]) if (y or 0) > (x or 0)]
    return ["  %-48s %+9d  (%s -> %s)" % (n, y - (x or 0), _bn(x), _bn(y))
            for n, x, y in grown[:SRAM_TOP]]


def dram_verdict(board, dram, pin):
    """(ok, message) for a build's static DRAM against its board's pin (THE
    STATIC DRAM); a board with no pin passes."""
    if pin is None or dram is None:
        return True, None
    if dram > pin:
        return False, ("!! Moybyte BUILD FAILED: %s's static DRAM is %d bytes, %d over its "
                       "pin of %d ([image] static_dram_max in its board.toml). Each byte is "
                       "one less in the heap a service's start is admitted against (#320): "
                       "trim it (tools/image_ledger.py, THE STATIC DRAM), or raise the pin "
                       "with its reason." % (board, dram, dram - pin, pin))
    if dram < pin - DRAM_SLACK:
        return False, ("!! Moybyte BUILD FAILED: %s's static DRAM is %d bytes, %d under its "
                       "pin of %d: lower [image] static_dram_max in its board.toml to %d, "
                       "so what was given back stays given (THE STATIC DRAM's ratchet)."
                       % (board, dram, pin - dram, pin, dram))
    return True, "Static DRAM: %d bytes of %s's pin of %d" % (dram, board, pin)


def dram_main(argv):
    ap = argparse.ArgumentParser(prog="image_ledger.py dram")
    ap.add_argument("board_dir")
    ap.add_argument("build_dir", help="the port's build directory (its micropython.elf)")
    a = ap.parse_args(argv)
    ota, _floor = board_config.headroom_floor(a.board_dir)
    ok, msg = dram_verdict(ota, static_dram(os.path.join(a.build_dir, "micropython.elf")),
                           board_config.static_dram_max(a.board_dir))
    if msg:
        print(msg, file=sys.stdout if ok else sys.stderr)
    use = sram_use(os.path.join(a.build_dir, "micropython.map"))
    if use is not None:
        fits, msg = sram_verdict(ota, use, records(ota, history_dir()))
        print(msg, file=sys.stdout if fits else sys.stderr)
        ok = ok and fits
    return 0 if ok else 1


_HEX = r"0x([0-9a-fA-F]+)"
_OUT = re.compile(r"^(\.\S+)(?:\s+%s\s+%s)?" % (_HEX, _HEX))
_IN = re.compile(r"^ (\.\S+|\*fill\*|COMMON)(?:\s+%s\s+%s(?:\s+(\S.*))?)?\s*$"
                 % (_HEX, _HEX))
_CONT = re.compile(r"^\s+%s\s+%s(?:\s+(\S.*))?\s*$" % (_HEX, _HEX))


def map_inputs(map_path, keep):
    """Yield (output section, input section, address, bytes, object path) for
    every input section of the output sections in `keep`, from a GNU ld link
    map. A `*fill*` has no object (None)."""
    current = None
    pending = None
    started = False
    with open(map_path, errors="replace") as f:
        for line in f:
            if not started:
                started = line.startswith("Linker script and memory map")
                continue
            line = line.rstrip("\n")
            if pending is not None:
                m = _CONT.match(line)
                name, pending = pending, None
                if m:
                    if current in keep:
                        yield (current, name, int(m.group(1), 16),
                               int(m.group(2), 16), m.group(3))
                    continue
            if line.startswith("."):
                m = _OUT.match(line)
                current = m.group(1) if m else None
                continue
            if current not in keep:
                continue
            m = _IN.match(line)
            if not m:
                continue
            sec, addr, size, obj = m.groups()
            if size is None:
                pending = sec
                continue
            yield current, sec, int(addr, 16), int(size, 16), obj


def _spans(entries):
    """Each input's bytes in its output section, from the addresses: the
    linker lists every merged string section at its pre-merge size, several at
    one address, so a size is clipped at the next address and one address is
    counted once."""
    entries = sorted(entries, key=lambda e: e[0])
    for i, (addr, size, sec, obj) in enumerate(entries):
        if not size:
            continue
        nxt = next((e[0] for e in entries[i + 1:] if e[0] > addr), None)
        if i and entries[i - 1][0] == addr and entries[i - 1][1]:
            continue
        yield sec, obj, size if nxt is None else min(size, nxt - addr)


# -- the frozen console by module ------------------------------------------------

FROZEN_SHARED = "(the qstr pool, the module table)"
_FROZEN_MOD = re.compile(r"// frozen module (\S+)")
_FROZEN_STR = re.compile(r"static const mp_obj_str_t const_obj_(\w+) = "
                         r"\{\{&mp_type_(?:str|bytes)\}, \d+, (\d+),")
_FROZEN_KIND = re.compile(r"^\.s?(?:rodata|data|text)\.(?:fun_data|proto_fun|const_obj"
                          r"|const_table_data|const_qstr_table_data|children"
                          r"|frozen_module)_(\w+)$")


def frozen_source(c_path):
    """([module], {module: bytes}) of mpy-tool's frozen_content.c: the frozen
    modules, longest name first, and each one's string and bytes constants'
    payloads (their length and the NUL). The compiler places a payload with no
    NUL among the C string literals and one with a NUL in the object's bare
    `.rodata`, where the map cannot name its owner, so they are counted here."""
    mods, payload, cur = [], {}, None
    with open(c_path, errors="replace") as f:
        for line in f:
            if line.startswith("// frozen module "):
                cur = _FROZEN_MOD.match(line).group(1)
                mods.append(cur)
            elif cur and line.startswith("static const mp_obj_str_t const_obj_"):
                m = _FROZEN_STR.match(line)
                if m:
                    payload[cur] = payload.get(cur, 0) + int(m.group(2)) + 1
    return sorted(mods, key=len, reverse=True), payload


def frozen_module(section, mods):
    """The frozen module a frozen_content.c input section belongs to, by its
    symbol (`fun_data_<module>_<scope>`, `const_obj_<module>_<n>`), else None."""
    m = _FROZEN_KIND.match(section)
    if not m:
        return None
    sym = m.group(1)
    return next((mod for mod in mods if sym == mod or sym.startswith(mod + "_")), None)


def breakdown(map_path, elf_path, image_bytes, frozen_c=None):
    """{"parts": {part: bytes}, "native": {module: bytes}, "loaded": bytes},
    and with mpy-tool's `frozen_c`, "frozen": {module: bytes}: each frozen
    module's bytecode, tables and constants (`frozen_source`), and the rows
    the modules share under FROZEN_SHARED."""
    keep = loaded_sections(elf_path)
    by_out = {}
    for out, sec, addr, size, obj in map_inputs(map_path, keep):
        by_out.setdefault(out, []).append((addr, size, sec, obj))
    parts = dict.fromkeys(PART_ORDER, 0)
    native = {}
    mods, frozen = ([], {}) if frozen_c is None else frozen_source(frozen_c)
    for entries in by_out.values():
        for sec, obj, size in _spans(entries):
            if sec == "*fill*" or obj is None:
                parts[FILL] += size
            elif ".str1." in sec:
                parts[STRINGS] += size
            else:
                part = part_of(obj)
                parts[part] += size
                if part == "our C":
                    mod = native_module(obj) or "?"
                    native[mod] = native.get(mod, 0) + size
                elif frozen_c is not None and part == PARTS[0][0] and \
                        sec not in (".rodata", ".srodata"):
                    mod = frozen_module(sec, mods) or FROZEN_SHARED
                    frozen[mod] = frozen.get(mod, 0) + size
    loaded = sum(keep.values())
    # What no map line attributes (a section the linker makes) is fill too.
    parts[FILL] += loaded - sum(parts.values())
    parts[OVERHEAD] = image_bytes - loaded
    out = {"parts": {k: v for k, v in parts.items() if v},
           "native": dict(sorted(native.items(), key=lambda kv: -kv[1])),
           "loaded": loaded}
    if frozen_c is not None:
        out["frozen"] = dict(sorted(frozen.items(), key=lambda kv: (-kv[1], kv[0])))
    return out


# -- the board's flash -------------------------------------------------------------

def flash_bytes(board_dir):
    for s in board_config.sdkconfig_settings(board_dir):
        m = re.fullmatch(r"CONFIG_ESPTOOLPY_FLASHSIZE_(\d+)MB", s.option)
        if m and s.value == "y":
            return int(m.group(1)) << 20
    return None


def partition_csv(board_dir):
    found = []
    for dirpath, _dirs, files in os.walk(os.path.join(board_dir, "boards")):
        found += [os.path.join(dirpath, f) for f in files
                  if f.startswith("partitions-") and f.endswith(".csv")]
    if len(found) != 1:
        raise ValueError("%s: want one boards/*/partitions-*.csv, found %d"
                         % (board_dir, len(found)))
    return found[0]


def partitions(board_dir):
    """[(name, type, subtype, offset, size)] in table order, the unlisted tail
    (the store mainline MicroPython builds over the rest of the chip) last as
    `vfs (tail)`."""
    rows = []
    with open(partition_csv(board_dir)) as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            cells = [c.strip() for c in line.split(",")]
            rows.append((cells[0], cells[1], cells[2], int(cells[3], 0),
                         int(cells[4], 0)))
    total = flash_bytes(board_dir)
    end = max(off + size for _n, _t, _s, off, size in rows)
    if total and end < total and not any(r[0] == "vfs" for r in rows):
        rows.append(("vfs (tail)", "data", "littlefs", end, total - end))
    return rows


def slot_bytes(rows):
    for slot in ("ota_0", "factory"):
        for name, _t, _s, _off, size in rows:
            if name == slot:
                return size
    raise ValueError("no ota_0 or factory slot in the partition table")


# -- records -------------------------------------------------------------------------

def history_dir():
    return os.environ.get("MOYBYTE_IMAGE_DIR") or os.path.join(
        os.path.expanduser("~"), ".cache", "moybyte-image")


def git_head(root=ROOT):
    try:
        head = subprocess.run(["git", "-C", root, "rev-parse", "--short=8", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "?"
    dirty = subprocess.run(["git", "-C", root, "diff", "--quiet", "HEAD", "--"],
                           capture_output=True).returncode != 0
    return head + ("+" if dirty else "")


def make_record(board_dir, build_dir, app_bin, date=None, commit=None):
    ota, floor = board_config.headroom_floor(board_dir)
    rows = partitions(board_dir)
    image = os.path.getsize(app_bin)
    frozen_c = os.path.join(build_dir, "frozen_content.c")
    got = breakdown(os.path.join(build_dir, "micropython.map"),
                    os.path.join(build_dir, "micropython.elf"), image,
                    frozen_c if os.path.exists(frozen_c) else None)
    return {
        "format": FORMAT,
        "board": ota,
        "date": date or datetime.datetime.now().isoformat(timespec="seconds"),
        "commit": commit or git_head(),
        "flash": flash_bytes(board_dir),
        "slot": slot_bytes(rows),
        "image": image,
        "floor": floor,
        "partitions": [list(r) for r in rows],
        "addon": _addon(app_bin),
        "dram": static_dram(os.path.join(build_dir, "micropython.elf")),
        "sram": sram_use(os.path.join(build_dir, "micropython.map")),
        "hot": hot_code.record(build_dir),      # an S3's pages in PSRAM, and what the last of each region holds
        **got,
    }


def _addon(app_bin):
    """The browser console add-on's pack the build wrote beside the image
    (tools/gen_web_blob.py --pack): installed in the store, never in a slot."""
    try:
        return os.path.getsize(os.path.join(os.path.dirname(app_bin), "moybyte_web.pack"))
    except OSError:
        return None


def append(rec, directory=None):
    directory = directory or history_dir()
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, "%s.jsonl" % rec["board"]), "a") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def records(board, directory):
    path = os.path.join(directory, "%s.jsonl" % board)
    out = []
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    rec = json.loads(line)
                    if rec.get("format") == FORMAT:
                        out.append(rec)
    except OSError:
        pass
    return out


def boards_in(directory):
    try:
        names = sorted(n[:-6] for n in os.listdir(directory) if n.endswith(".jsonl"))
    except OSError:
        return []
    return [b for b in names if records(b, directory)]


def select(directory, boards=None, until=None, dates=None):
    """[(board, record)], each board's latest at or before `until`, or the one
    of the date `dates[board]` names."""
    picked = []
    for b in boards or boards_in(directory):
        recs = records(b, directory)
        if dates and b in dates:
            recs = [r for r in recs if r["date"] == dates[b]]
        elif until:
            recs = [r for r in recs if r["date"] <= until]
        if recs:
            picked.append((b, recs[-1]))
    return picked


# -- the ledger -------------------------------------------------------------------------

def _b(n):
    return "{:,}".format(n)


def _bn(n):
    """_b, or "-" for a part a record does not have: absent, never 0."""
    return "-" if n is None else _b(n)


def _kib(n):
    return "{:,} KiB".format(n // 1024) if n % 1024 == 0 else "{:,.1f} KiB".format(n / 1024)


def _pct(n, d):
    return "%.1f%%" % (100.0 * n / d) if d else "-"


def _row(cells):
    return "| " + " | ".join(str(c) for c in cells) + " |"


def _table(head, rows, right=()):
    align = ["---:" if i in right else "---" for i in range(len(head))]
    return "\n".join([_row(head), _row(align)] + [_row(r) for r in rows])


def headroom(rec):
    return rec["slot"] - rec["image"]


def _store(rec):
    for name, _t, _s, _off, size in rec["partitions"]:
        if name.startswith("vfs"):
            return size
    return None


def summary(picked):
    rows = []
    for b, r in picked:
        p = r["parts"]
        store = _store(r)
        addon = r.get("addon")
        rows.append([
            "`%s`" % b,
            "%d MiB" % (r["flash"] >> 20) if r["flash"] else "-",
            _b(r["slot"]), _b(r["image"]),
            "%s (%s)" % (_b(headroom(r)), _pct(headroom(r), r["slot"])),
            _kib(r["floor"]) if r["floor"] else "0",
            _b(addon) if addon else "-",
            _bn(p.get("frozen Python console")),
            _kib(store) if store else "none",
        ])
    return _table(["board", "flash", "slot (B)", "image (B)", "headroom (B)",
                   "floor", "browser console add-on, in the store (B)",
                   "frozen Python (B)", "internal store"], rows,
                  right=range(2, 9))


def sram_before(directory, picked):
    """{board: the record its static SRAM's growth is over}: the latest
    SRAM_DAYS before the one shown, else the first that has the figure."""
    out = {}
    for b, r in picked:
        if not r.get("sram"):
            continue
        week = (datetime.datetime.fromisoformat(r["date"])
                - datetime.timedelta(days=SRAM_DAYS)).isoformat(timespec="seconds")
        recs = [x for x in records(b, directory) if x.get("sram") and x["date"] < r["date"]]
        if recs:
            out[b] = ([x for x in recs if x["date"] <= week] or recs[:1])[-1]
    return out


def sram_section(r, before):
    use = r["sram"]
    out = ["", "Static code and data in SRAM: %s B of the P4s' limit of %s B (`SRAM_MAX`), %s B left of "
           "the region (`native/moy_kernel/moy_l2.c`)." % (
               _b(use["used"]), _b(SRAM_MAX), _b(use["room"])), ""]
    top = sorted(((n, v) for n, v in use["objects"].items() if n != SMALL),
                 key=lambda kv: (-kv[1], kv[0]))[:SRAM_TOP]
    out.append(_table(["object", "bytes"], [["`%s`" % n, _b(v)] for n, v in top], right=(1,)))
    if before is not None:
        grown = [(n, x or 0, y) for n, x, y in _moves(before["sram"]["objects"], use["objects"])
                 if (y or 0) > (x or 0)][:SRAM_TOP]
        out += ["", "Since `%s` of %s it takes %+d B; what grew:" % (
            before["commit"], before["date"][:10], use["used"] - before["sram"]["used"]), ""]
        out.append(_table(["object", "more", "bytes"], [
            ["`%s`" % n if n != SMALL else n, "%+d" % (y - x), _b(y)] for n, x, y in grown],
            right=(1, 2)) if grown else "Nothing.")
    return out


def board_section(b, r, before=None):
    out = ["## %s" % b, "",
           "Built from `%s` on %s. Slot %s B, image %s B, headroom %s B (%s), "
           "floor %s." % (r["commit"], r["date"].replace("T", " ")[:16],
                          _b(r["slot"]), _b(r["image"]), _b(headroom(r)),
                          _pct(headroom(r), r["slot"]),
                          _kib(r["floor"]) if r["floor"] else "0"),
           ""]
    parts = sorted(r["parts"].items(),
                   key=lambda kv: (kv[0] == OVERHEAD, -kv[1]))
    out.append(_table(["part", "bytes", "of the image"],
                      [[n, _b(v), _pct(v, r["image"])] for n, v in parts],
                      right=(1, 2)))
    native = sorted(r.get("native", {}).items(), key=lambda kv: (-kv[1], kv[0]))
    if native:
        top = native[:TOP_NATIVE]
        rest = sum(v for _n, v in native[TOP_NATIVE:])
        rows = [["`%s`" % n, _b(v)] for n, v in top]
        if rest:
            rows.append(["%d more" % (len(native) - TOP_NATIVE), _b(rest)])
        out += ["", "Our C by module (`native/`):", "",
                _table(["module", "bytes"], rows, right=(1,))]
    frozen = sorted(r.get("frozen", {}).items(), key=lambda kv: (-kv[1], kv[0]))
    if frozen:
        top = frozen[:TOP_FROZEN]
        rest = sum(v for _n, v in frozen[TOP_FROZEN:])
        rows = [["`%s`" % n if n != FROZEN_SHARED else n, _b(v)] for n, v in top]
        if rest:
            rows.append(["%d more" % (len(frozen) - TOP_FROZEN), _b(rest)])
        out += ["", "The frozen Python console by module (its bytecode, tables and "
                "constants, the strings among them):", "",
                _table(["module", "bytes"], rows, right=(1,))]
    if r.get("sram"):
        out += sram_section(r, before)
    flash = [[n, "%s/%s" % (t, s), "0x%X" % off, "0x%X" % size, _b(size)]
             for n, t, s, off, size in r["partitions"]]
    out += ["", "The flash (the board's partition CSV):", "",
            _table(["partition", "type", "offset", "size", "bytes"], flash,
                   right=(4,))]
    return "\n".join(out)


def args_line(picked):
    return "%s --boards %s -->" % (ARGS_TAG, ",".join(
        "%s@%s" % (b, r["date"]) for b, r in picked))


def render(picked, before=None):
    out = [GENERATED, args_line(picked), "",
           "# Image ledger", "",
           "GENERATED by `tools/image_ledger.py` from the records every board "
           "build appends (its docstring says how a part is counted). Do not "
           "edit it: regenerate it with `python3 tools/image_ledger.py` after "
           "the builds and commit the result.",
           "",
           "The slot is the board's `ota_0` (its `factory` slot where it has one "
           "slot); the image must fit it and keep the "
           "board's headroom floor (`[image] headroom_floor_kib` in its "
           "board.toml), or the build fails (`moybyte_app_size_guard`, "
           "`tools/esp32_build_lib.sh`). Bytes are the app image's: every part "
           "below is in it once per slot.",
           "", summary(picked), ""]
    for b, r in picked:
        out += [board_section(b, r, (before or {}).get(b)), ""]
    return "\n".join(out)


def file_dates(path):
    try:
        with open(path) as f:
            head = [next(f, "") for _ in range(3)]
    except OSError:
        return None
    for line in head:
        if line.startswith(ARGS_TAG):
            words = line[len(ARGS_TAG):].replace("-->", "").split()
            if words[:1] == ["--boards"] and len(words) > 1:
                return dict(w.split("@", 1) for w in words[1].split(","))
            return {}
    return None


def check(path, directory):
    dates = file_dates(path)
    if dates is None:
        print("image_ledger: %s names no selection; regenerate it" % path)
        return 1
    have = boards_in(directory)
    missing = [b for b in dates if b not in have]
    if missing:
        print("image_ledger: no records for %s on this machine; check skipped"
              % ", ".join(missing))
        return 0
    picked = select(directory, list(dates), dates=dates)
    if len(picked) != len(dates):
        gone = sorted(set(dates) - {b for b, _ in picked})
        print("image_ledger: the records %s names for %s are gone; check skipped"
              % (path, ", ".join(gone)))
        return 0
    want = render(picked, sram_before(directory, picked))
    with open(path) as f:
        now = f.read()
    if now == want:
        print("image_ledger: %s is what its records generate" % path)
        return 0
    diff = list(difflib.unified_diff(now.splitlines(), want.splitlines(),
                                     "committed", "generated", lineterm="", n=0))
    print("image_ledger: %s differs from what its records generate "
          "(hand-edited, or the records changed):" % path)
    print("\n".join(diff[:40]))
    return 1


def _moves(a, b):
    """[(name, before, after)] of the keys whose bytes changed, largest change
    first; a key one side lacks is None on that side."""
    keys = set(a) | set(b)
    return sorted(((k, a.get(k), b.get(k)) for k in keys if a.get(k) != b.get(k)),
                  key=lambda m: (-abs((m[2] or 0) - (m[1] or 0)), m[0]))


def diff_lines(a, b, movers=MOVERS):
    """What moved between two records of one board: the image, each part, and
    the largest movers among our C modules and the frozen modules."""
    out = ["%s: %s B (%s) -> %s B (%s): %+d B, headroom %s B" % (
        b["board"], _b(a["image"]), a["commit"], _b(b["image"]), b["commit"],
        b["image"] - a["image"], _b(headroom(b)))]
    for title, key in (("part", "parts"), ("our C", "native"),
                       ("frozen", "frozen")):
        if key == "frozen" and not (a.get(key) and b.get(key)):
            continue
        moved = _moves(a.get(key, {}), b.get(key, {}))
        for name, x, y in moved[:movers]:
            out.append("  %-7s %-36s %+9d  (%s -> %s)" % (
                title, name, (y or 0) - (x or 0), _bn(x), _bn(y)))
        if len(moved) > movers:
            out.append("  %-7s %d more, %+d B" % (title, len(moved) - movers, sum(
                (y or 0) - (x or 0) for _n, x, y in moved[movers:])))
    return out


def previous(recs, rec):
    """The latest record before `rec` built from another commit, else None."""
    head = rec["commit"].rstrip("+")
    for r in reversed(recs):
        if r["date"] < rec["date"] and r["commit"].rstrip("+") != head:
            return r
    return None


def _pick(recs, ref):
    """The latest record whose commit starts with `ref` or whose date does."""
    hits = [r for r in recs if r["commit"].startswith(ref) or r["date"].startswith(ref)]
    if not hits:
        raise SystemExit("image_ledger: no record of %s matches %r" % (
            recs[0]["board"] if recs else "that board", ref))
    return hits[-1]


def diff_main(argv):
    ap = argparse.ArgumentParser(prog="image_ledger.py diff", description=(
        "what moved between two records of a board: by default its latest and "
        "the latest before it from another commit"))
    ap.add_argument("board")
    ap.add_argument("old", nargs="?", help="a commit (prefix) or an ISO date (prefix)")
    ap.add_argument("new", nargs="?", help="likewise; default the latest record")
    ap.add_argument("--all", action="store_true", help="every mover, not the top %d" % MOVERS)
    ap.add_argument("--dir", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    recs = records(a.board, a.dir or history_dir())
    if not recs:
        print("image_ledger: no image records for %s" % a.board)
        return 2
    new = _pick(recs, a.new) if a.new else recs[-1]
    old = _pick(recs, a.old) if a.old else previous(recs, new)
    if old is None:
        print("image_ledger: %s has no earlier record from another commit" % a.board)
        return 2
    print("\n".join(diff_lines(old, new, 10 ** 6 if a.all else MOVERS)))
    return 0


def record_main(argv):
    ap = argparse.ArgumentParser(prog="image_ledger.py record")
    ap.add_argument("board_dir")
    ap.add_argument("build_dir", help="the port's build directory (its "
                    "micropython.map and micropython.elf)")
    ap.add_argument("app_bin")
    ap.add_argument("--dir", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    rec = make_record(a.board_dir, a.build_dir, a.app_bin)
    before = previous(records(rec["board"], a.dir or history_dir()), rec)
    append(rec, a.dir)
    p = rec["parts"]
    print("Image ledger: %s %s B -- frozen Python %s, our C %s; the browser "
          "console add-on %s; `python3 tools/image_ledger.py` writes docs/perf/image.md"
          % (rec["board"], _b(rec["image"]),
             _bn(p.get("frozen Python console")), _bn(p.get("our C")),
             _b(rec["addon"]) if rec["addon"] else "none"))
    if before is not None:
        print("Since the last build of another commit (`python3 tools/image_ledger.py "
              "diff %s` again):" % rec["board"])
        print("\n".join(diff_lines(before, rec, 6)))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["record"]:
        return record_main(argv[1:])
    if argv[:1] == ["diff"]:
        return diff_main(argv[1:])
    if argv[:1] == ["dram"]:
        return dram_main(argv[1:])
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--boards", help="comma-separated board ids (default: every "
                    "board with records)")
    ap.add_argument("--until", metavar="DATE",
                    help="take records at or before this ISO date")
    ap.add_argument("--check", action="store_true",
                    help="fail when the file differs from what its records give")
    ap.add_argument("--out", default=LEDGER, help=argparse.SUPPRESS)
    ap.add_argument("--dir", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    directory = a.dir or history_dir()
    if a.check:
        return check(a.out, directory)
    boards = [b for b in (a.boards or "").split(",") if b] or None
    picked = select(directory, boards, a.until)
    if not picked:
        print("image_ledger: no image records in %s" % directory)
        return 2
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w") as f:
        f.write(render(picked, sram_before(directory, picked)))
    print("image_ledger: wrote %s (%s)" % (
        a.out, ", ".join("%s %s" % (b, r["commit"]) for b, r in picked)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
