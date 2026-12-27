#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   ToolError        what stops a build, said in one line
#   toolchain        a chip's compiler, archiver and strip
#   available        whether a chip's toolchain is here
#   module_name      `main.<chip>.elf`
#   module_flags     the flags a module's own C is compiled with
#   includes         the SDK's include paths
#   libmoyos         the SDK's runtime and its stubs, built once per chip
#   moycart          the adapter a compiled cart links
#   pure_libc        the toolchain's C library members that call no OS
#   libs             what every module links, in order
#   is_cart          whether a manifest is a compiled cart's
#   build_module     C sources into one signed module
#   before_rodata    room in front of constants read from below their start
#   xtensa_xip       the link of a big S3 module that runs in place
#   external_cas     the atomics an S3 module may not hold in PSRAM
#   finish           strip, check and sign a linked module
#   keep_symbols     the unstripped twin a core dump is read with
#   service_entry    the service a manifest names
#   build            a cart folder into a `.moy` with its modules
#   sdk              the flags another build takes
"""Build a native (ELF) cart: its C, compiled once per chip against the OS
table, into a `.moy` a console runs (docs/os_2026-11/tiers.md section 1,
sdk/README.md).

    python3 tools/elf_cart.py tests/fixtures/elf/elf_cat.moy /tmp/cat.moy --chip esp32s3 --chip esp32p4
    python3 tools/elf_cart.py SRC DST --chip host          # the host's, for its tests
    python3 tools/elf_cart.py SRC DST --chip esp32s3 --unsigned
    python3 tools/elf_cart.py module a.c b.c --chip esp32p4 -o out.elf
    python3 tools/elf_cart.py module a.c --chip esp32s3 --cart --cflag=-DX=1 -o main.esp32s3.elf
    python3 tools/elf_cart.py sdk --chip esp32s3            # the flags another build takes
    python3 tools/elf_cart.py finish built.elf --chip esp32s3   # strip and sign one it linked

A cart in this tree carries its SOURCE, `src/*.c`; this compiles it per chip
with that chip's toolchain (the ESP-IDF's, from ~/.espressif) into
`main.<chip>.elf` beside the manifest, writes the chips into the manifest's
`"moybyte": {"native": [...]}`, and copies everything else as it is. A module
is a relocatable ELF that imports nothing: it links the SDK's runtime,
libmoyos.a (sdk/src/: the entry, and a stub per row of the OS table that calls
it by ordinal; sdk/libc/: the SDK's C library, and on RISC-V its libm;
libmoy's raster, native/moy_gfx/libmoy), the
toolchain's PURE C library members and its libm and libgcc, every symbol
hidden. The host's
chip links the host's C library dynamically behind the SDK's own.

An app's own service (`"moybyte": {"entries": {"service": "<stem>.elf"}}`,
docs/app_api_v1.md section 7) is built the same way from `src/<stem>/*.c`
into `<stem>.<chip>.elf`, signed alike. A cart with no `src/*.c` of its own
(a Python or Lua app) gets the service's modules alone, and no `native`
field: that names the chips of the cart's own main.

A compiled cart (`"runtime": "wasm"`, a game) builds here too, from the C it
builds its main.wasm from (sdk/include/moybyte/cart.h, tools/wasm_cart.py):
its module links the SDK's adapter (sdk/src/moycart.c, `moycart`), and its
`native` names the chips beside its `main`.

A board module is compiled with -g and stripped; its unstripped twin is kept
under .build/sdk/symbols/ by the sha256 of the stripped module, the name a
board's core dump gives it (tools/coredump.py).

EVERY MODULE IS SIGNED, as a compiled cart's AOT module is (tools/wasm_module.py,
the OTA signing key), over the text native/moy_elf/moy_elf.h's
MOY_ELF_SIG_SCHEME names; `--unsigned` leaves it off. The host's chip is never
signed.
"""

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SDK = os.path.join(ROOT, "sdk")
SDK_INCLUDE = os.path.join(SDK, "include")
SDK_SRC = os.path.join(SDK, "src")
CART_SRC = os.path.join(SDK_SRC, "moycart.c")
SDK_LIBC = os.path.join(SDK, "libc")
SDK_SYSROOT = os.path.join(SDK, "sysroot", "include")
SDK_LIBM = os.path.join(SDK_LIBC, "m")
# libmoy's raster, the copy the console compiles (native/moy_gfx/libmoy,
# vendored verbatim): its index build, which a game draws its screen with.
LIBMOY = os.path.join(ROOT, "native", "moy_gfx", "libmoy")
LIBMOY_SOURCES = ("moy_canvas.c", "moy_sprite.c", "moy_data.c")
CACHE = os.path.join(ROOT, ".build", "sdk")
# Each board module's unstripped twin, named by the sha256 of the module a
# board loads (stripped, its signature trailer off): a board's core dump
# names its modules by that sha (native/moy_elf/moy_elf_maps.h) and
# tools/coredump.py loads their symbols from here.
SYMBOLS = os.path.join(CACHE, "symbols")
TABLE = os.path.join(ROOT, "native", "os_calls.json")
ELF_H = os.path.join(ROOT, "native", "moy_elf", "moy_elf.h")

# Per chip: the toolchain's folder and prefix, the code flags, the link
# flags, the sections strip takes off (elf_loader's project_elf(), 2.1.0),
# and whether libmoyos carries the SDK's libm (sdk/libc/m/): the RISC-V
# toolchain's libm addresses its constants absolutely, which no module can
# relocate.
# The S3's ld (esp-14.2.0) double-frees on some module links, depending on
# the output path; --no-keep-memory re-reads symbol tables instead of
# caching them, and those links come out byte-identical.
# The S3's ld (binutils 2.43.1) also counts a dynamic relocation for each FDE
# of an `.eh_frame`, then drops the FDEs of the functions --gc-sections
# removed without their relocations, and aborts in
# elf_xtensa_finish_dynamic_sections when fewer come out than it counted.
# libgcc's 64-bit division helpers carry FDEs, so that abort takes any module
# that links them but keeps no caller of them: one that calls malloc and no
# printf (lc_stdlib's assert reaches the printf family). A module unwinds
# nothing, so the S3 links libgcc without its `.eh_frame` ("bare_libgcc",
# libgcc() below).
# "opt" is the chip's optimisation level, and "lto" whether a module's own
# code is compiled and linked as one program (MODULE_LTO, module_flags()).
# A BIG S3 module runs in place from flash (native/moy_elf/README.md, In
# place on the S3s; tools/elf_xip.py, AN S3 MODULE): one whose code and
# rodata, what the loader would copy into PSRAM to relocate it, pass
# "xip_min", the 64 KB PSRAM page in place costs instead (its literal pool),
# is linked again with XIP_LD and carries .moy.xip; a smaller one, and one
# the pass refuses, is linked as any module and relocated.
# "ram_cas" is the compare-and-set instruction that is not atomic between the
# chip's cores in external RAM, where a module's data is (external_cas).
CHIPS = {
    "esp32s3": {"tools": "xtensa-esp-elf", "prefix": "xtensa-esp32s3-elf-",
                "opt": "-O2", "lto": True,
                "flags": ["-mlongcalls"], "link": ["-Wl,--no-keep-memory", "-Wl,-q"],
                "strip": [".xt.lit", ".xt.prop", ".xtensa.info"], "libm": False,
                "bare_libgcc": True, "xip": "or relocated", "xip_min": 0x10000,
                "ram_cas": "s32c1i"},
    # A P4 module runs in place too (tools/elf_xip.py, native/moy_elf/README.md,
    # In place on the P4s) where the rewrite takes it, and is relocated where
    # it does not ("xip": "or relocated": an object that calls back into the
    # module with s11 its own, the toolchain's qsort). Built for size: at -O2
    # a module reaches more distinct data addresses, each a slot of the
    # in-place GOT, and the SDK's libm fixture no longer fits its slots. Its
    # rodata stays PC-relative ("ro_pcrel"): a P4 reads flash where it runs it.
    "esp32p4": {"tools": "riscv32-esp-elf", "prefix": "riscv32-esp-elf-",
                "opt": "-Os", "lto": True,
                "flags": ["-march=rv32imafc_zicsr_zifencei", "-mabi=ilp32f", "-ffixed-s11"],
                "link": ["-Wl,-q"], "strip": [".riscv.attributes"], "libm": True,
                "bare_libgcc": False, "xip": "or relocated", "ro_pcrel": True},
    # No FPU: a float is libgcc's soft-float, linked into the module. A C3
    # module runs in place from flash (tools/elf_xip.py): s11 is its data's,
    # kept from the compiler, and the link keeps its relocations for the pass
    # that rewrites its references to data. Its modules are commands and
    # services in a small code area, so they are built for size.
    "esp32c3": {"tools": "riscv32-esp-elf", "prefix": "riscv32-esp-elf-",
                "opt": "-Os", "lto": False,
                "flags": ["-march=rv32imc_zicsr_zifencei", "-mabi=ilp32", "-ffixed-s11"],
                "link": ["-Wl,-q"],
                "strip": [".riscv.attributes"], "libm": True, "bare_libgcc": False, "xip": True},
    "host": {"tools": None, "prefix": "", "opt": "-Os", "lto": False, "flags": [], "link": [],
             "strip": [], "libm": False, "bare_libgcc": False},
}

CFLAGS = ["-g", "-fPIC", "-ffunction-sections", "-fdata-sections", "-fvisibility=hidden",
          "-U_FORTIFY_SOURCE", "-D_FORTIFY_SOURCE=0", "-fno-stack-protector"]
# A module's own code is one program to the compiler (module_flags()). Under
# -fPIC, GCC's Xtensa backend calls a function directly only where it is
# static and its unit has one text section, and through a literal (l32r,
# callx8) everywhere else; its RISC-V backend reaches every datum declared in
# another unit through the GOT. As one program in one partition, without
# -ffunction-sections, the module's own functions are static, called
# directly and inlined across what were its units (a C game's fixed-point
# helpers, which the wasm AOT compiler inlines across the whole module), and
# its data are reached PC-relatively; the program's own dead code is dropped
# before it is compiled. The SDK's runtime (libmoyos(), moycart()) is not
# part of it: an archive of LTO objects needs the plugin's index, and a build
# outside this tool (sdk(), sdk/cmake/) links archives of its own.
MODULE_LTO = ["-flto", "-flto-partition=one", "-fno-function-sections"]
# The SDK's libm keeps each operation as its source writes it: its range
# reductions and extra-precision steps count on every product rounding.
LIBM_FLAGS = ["-ffp-contract=off"]
LINK = ["-shared", "-nostartfiles", "-e", "_moy_entry", "-Wl,--gc-sections",
        "-Wl,--exclude-libs,ALL"]
# An S3 module laid out to run in place (tools/elf_xip.py, AN S3 MODULE): ld's
# default script for a shared object, with every literal, the PLT's words
# among them, taken out of .text into one run below it, and the text starting
# elf_xip.PAYLOAD bytes short of a 4 KB boundary.
XIP_LD = """SECTIONS
{
  .lit :
  {
    *(.got.plt*)
    KEEP (*(.init.literal))
    *(.literal .literal.* .gnu.linkonce.literal.* .gnu.linkonce.t.*.literal)
    KEEP (*(.fini.literal))
  } =0
  . = ALIGN(. + 0x100, 0x1000) - 0x100;
}
INSERT BEFORE .text;
"""

# The toolchain's C library objects a board's module may take as they are:
# each touches no state of its own (no reentrancy record, locale, errno or
# heap), so it is position-independent wherever it was built.
# pure_libc() takes the members that define these and refuses one that
# needs anything but another such member or libgcc.
PURE = ("memcpy memmove memset memcmp memchr memrchr memccpy mempcpy memmem bzero bcmp "
        "bcopy strlen strnlen strcmp strncmp strcpy strncpy stpcpy stpncpy strcat strncat "
        "strchr strrchr strchrnul strstr strspn strcspn strpbrk strtok_r strsep strlcpy "
        "strlcat index rindex qsort bsearch abs labs llabs div ldiv lldiv imaxabs ffs").split()


class ToolError(Exception):
    pass


def module_name(chip):
    """A cart's module for `chip`, beside its manifest."""
    return "main.%s.elf" % chip


def toolchain(chip):
    """(cc, ar, strip) for `chip`."""
    spec = CHIPS.get(chip)
    if spec is None:
        raise ToolError("no chip %r (have %s)" % (chip, ", ".join(sorted(CHIPS))))
    if spec["tools"] is None:
        cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
        if cc is None:
            raise ToolError("no host C compiler")
        return cc, shutil.which("ar") or "ar", shutil.which("strip") or "strip"
    base = os.path.expanduser("~/.espressif/tools/%s" % spec["tools"])
    bins = sorted(glob.glob(os.path.join(base, "*", spec["tools"], "bin")))
    if not bins:
        raise ToolError("no %s toolchain under %s: the ESP-IDF's `install.sh %s` installs it"
                        % (spec["tools"], base, chip))
    b = bins[-1]
    return tuple(os.path.join(b, spec["prefix"] + t) for t in ("gcc", "ar", "strip"))


def available(chip):
    try:
        toolchain(chip)
        return True
    except ToolError:
        return False


def _run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise ToolError("%s failed:\n%s%s" % (os.path.basename(cmd[0]), p.stdout, p.stderr))
    return p.stdout


def _rows():
    """The OS function table's length: its version, the ordinals ever appended."""
    with open(TABLE) as f:
        return json.load(f)["version"]


def code_flags(chip):
    """The flags every object of a `chip` module is compiled with."""
    return CFLAGS + [CHIPS[chip]["opt"]] + CHIPS[chip]["flags"]


def module_flags(chip):
    """The flags a module's own code is compiled and linked with:
    code_flags() and, where the chip takes it, MODULE_LTO."""
    return code_flags(chip) + (MODULE_LTO if CHIPS[chip]["lto"] else [])


def includes(chip):
    """The SDK's include folders for `chip`: its own, libmoy's (moy.h), and
    on a board the sysroot's headers a board's C library lacks (sockets,
    poll, mmap)."""
    out = ["-I", SDK_INCLUDE, "-I", LIBMOY]
    if chip != "host":
        out += ["-isystem", SDK_SYSROOT]
    return out


def _sdk_sources():
    srcs = [os.path.join(SDK_SRC, n) for n in ("moyos_crt.c", "moyos_stubs.c", "moyos_rt.h")]
    srcs.append(os.path.join(SDK_INCLUDE, "moybyte", "os.h"))
    srcs += sorted(glob.glob(os.path.join(SDK_LIBC, "*.[ch]")))
    srcs += sorted(glob.glob(os.path.join(SDK_SYSROOT, "**", "*.h"), recursive=True))
    srcs += sorted(glob.glob(os.path.join(SDK_LIBM, "**", "*.[ch]"), recursive=True))
    srcs += [os.path.join(LIBMOY, n) for n in LIBMOY_SOURCES + ("moy.h", "moy_pixel.h")]
    return srcs


def cached(out_dir, name, make):
    """`out_dir`/`name`, made once per content by `make(tmp)` into a private
    directory that one rename publishes whole. Builders of one entry
    (parallel test workers) take turns under a lock beside it, so the
    second finds the first's."""
    path = os.path.join(out_dir, name)
    if os.path.exists(path):
        return path
    from runtime.host import native_build    # a quarter second: a miss's cost only
    parent, base = os.path.split(out_dir)
    os.makedirs(parent, exist_ok=True)
    with native_build.build_lock(out_dir + ".lock"):
        if os.path.exists(path):
            return path
        tmp = tempfile.mkdtemp(prefix=base + ".", suffix=".tmp", dir=parent)
        try:
            make(tmp)
            if os.path.isdir(out_dir):      # left without its product
                shutil.rmtree(out_dir)
            os.replace(tmp, out_dir)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return path


def libmoyos(chip):
    """The SDK runtime for `chip` (built once per content into .build/sdk/):
    the entry, one object per row, so a module links only what it calls,
    the SDK's C library (sdk/libc/; on RISC-V, with its libm) and libmoy's
    raster."""
    cc = toolchain(chip)[0]
    srcs = _sdk_sources()
    h = hashlib.sha256()
    for p in srcs:
        h.update(os.path.relpath(p, SDK).encode())
        with open(p, "rb") as f:
            h.update(f.read())
    flags = code_flags(chip)
    h.update(repr((cc, flags)).encode())
    return cached(os.path.join(CACHE, chip, h.hexdigest()[:16]), "libmoyos.a",
                  lambda tmp: _make_libmoyos(chip, tmp))


def _make_libmoyos(chip, tmp):
    cc, ar, _strip = toolchain(chip)
    flags = code_flags(chip)
    base = [cc] + flags + includes(chip) + ["-I", SDK_SRC, "-c"]
    objs = [os.path.join(tmp, "crt.o")]
    _run(base + [os.path.join(SDK_SRC, "moyos_crt.c"), "-o", objs[0]])
    for i in range(_rows()):
        o = os.path.join(tmp, "row%03d.o" % i)
        _run(base + ["-DMOY_OS_ONLY=%d" % i, os.path.join(SDK_SRC, "moyos_stubs.c"), "-o", o])
        objs.append(o)
    for src in sorted(glob.glob(os.path.join(SDK_LIBC, "*.c"))):
        o = os.path.join(tmp, "lc_" + os.path.basename(src)[:-2] + ".o")
        _run(base + ["-fno-builtin", "-I", SDK_LIBC, src, "-o", o])
        objs.append(o)
    for name in LIBMOY_SOURCES:
        o = os.path.join(tmp, "moy_" + name[:-2] + ".o")
        _run(base + [os.path.join(LIBMOY, name), "-o", o])
        objs.append(o)
    if CHIPS[chip]["libm"]:
        for part, inc in (("libm", "libm"), ("libm_dbl", "libm_dbl"), ("", "libm")):
            for src in sorted(glob.glob(os.path.join(SDK_LIBM, part, "*.c"))):
                o = os.path.join(tmp, "m_%s_%s.o" % (part or "lc", os.path.basename(src)[:-2]))
                _run(base + LIBM_FLAGS + ["-I", os.path.join(SDK_LIBM, inc), src, "-o", o])
                objs.append(o)
    _run([ar, "rcs", os.path.join(tmp, "libmoyos.a")] + objs)


def moycart(chip):
    """The adapter a compiled cart's module links for `chip` (sdk/src/moycart.c:
    its main, its verbs over libmoy's raster, the console's hand-over), one
    object built once per content into .build/sdk/."""
    cc = toolchain(chip)[0]
    h = hashlib.sha256()
    for p in [CART_SRC, os.path.join(SDK_INCLUDE, "moy_cart.h")] + sorted(
            glob.glob(os.path.join(SDK_INCLUDE, "moybyte", "*.h"))) + [
            os.path.join(LIBMOY, "moy.h")]:
        h.update(os.path.relpath(p, ROOT).encode())
        with open(p, "rb") as f:
            h.update(f.read())
    flags = code_flags(chip)
    h.update(repr((cc, flags)).encode())
    return cached(os.path.join(CACHE, chip, "cart-" + h.hexdigest()[:16]), "moycart.o",
                  lambda tmp: _run([cc] + flags + includes(chip)
                                   + ["-c", CART_SRC, "-o", os.path.join(tmp, "moycart.o")]))


def _tool(chip, name):
    cc = toolchain(chip)[0]
    return cc[:-3] + name if cc.endswith("gcc") else name


def pure_libc(chip):
    """The toolchain's PURE members of its C library for board `chip`, as
    one archive (built once per toolchain into .build/sdk/)."""
    cc = toolchain(chip)[0]
    flags = CHIPS[chip]["flags"]
    libc = _run([cc] + flags + ["-print-file-name=libc.a"]).strip()
    libgcc = _run([cc] + flags + ["-print-libgcc-file-name"]).strip()
    h = hashlib.sha256(repr((libc, os.path.getsize(libc), PURE)).encode()).hexdigest()[:16]
    return cached(os.path.join(CACHE, chip, "pure-" + h), "libcpure.a",
                  lambda tmp: _make_pure_libc(chip, libc, libgcc, tmp))


def _symbols(chip, archive):
    """({member: the symbols it defines}, {member: those it needs}) of `archive`."""
    nm = _tool(chip, "nm")
    defined, undefined = {}, {}
    member = None
    for line in _run([nm, "-A", archive]).splitlines():
        parts = line.rsplit(" ", 2)
        where = parts[0].split(":")
        if len(where) < 2:
            continue
        member = where[-2]
        kind, sym = parts[-2], parts[-1]
        if kind == "U":
            undefined.setdefault(member, set()).add(sym)
        elif kind.upper() in "TDRBWVC" and kind != "w":
            defined.setdefault(member, set()).add(sym)
    return defined, undefined


def _make_pure_libc(chip, libc, libgcc, tmp):
    ar = toolchain(chip)[1]
    defined, undefined = _symbols(chip, libc)
    take = sorted(m for m, syms in defined.items() if syms & set(PURE))
    gcc_defined = set().union(*_symbols(chip, libgcc)[0].values())
    have = set().union(*(defined[m] for m in take))
    for m in take:
        stray = undefined.get(m, set()) - have - gcc_defined
        if stray:
            raise ToolError("%s's %s needs %s, which no module links"
                            % (os.path.basename(libc), m, ", ".join(sorted(stray))))
    subprocess.run([ar, "x", libc] + take, cwd=tmp, check=True)
    _run([ar, "rcs", os.path.join(tmp, "libcpure.a")] + [os.path.join(tmp, m) for m in take])


def libgcc(chip):
    """libgcc as a module for board `chip` links it, a copy built once per
    toolchain into .build/sdk/: where the chip is "bare_libgcc", without
    `.eh_frame`; on RISC-V, without the members sdk/libc/lc_rv32.c stands
    for, whose callers in libgcc itself would take them from it first."""
    spec = CHIPS[chip]
    riscv = spec["prefix"].startswith("riscv32")
    if not spec["bare_libgcc"] and not riscv:
        return "-lgcc"
    cc, ar, _strip = toolchain(chip)
    src = _run([cc] + spec["flags"] + ["-print-libgcc-file-name"]).strip()
    own = []
    if riscv:
        with open(os.path.join(SDK, "libc", "lc_rv32.c"), encoding="utf-8") as f:
            own = sorted(set(re.findall(r"^LC_API \w+ H\((\w+)\)", f.read(), re.M)))
    h = hashlib.sha256(repr((src, os.path.getsize(src), own)).encode()).hexdigest()[:16]

    def make(tmp):
        out = os.path.join(tmp, "libgcc.a")
        if riscv:
            defined = _symbols(chip, src)[0]
            shutil.copy(src, out)
            _run([ar, "d", out] + sorted(m for m, syms in defined.items() if syms & set(own)))
        else:
            _run([_tool(chip, "objcopy"), "--remove-section=.eh_frame",
                  "--remove-section=.rela.eh_frame", src, out])
    return cached(os.path.join(CACHE, chip, "libgcc-" + h), "libgcc.a", make)


def sig_scheme():
    text = open(ELF_H, encoding="utf-8").read()
    return re.search(r'#define MOY_ELF_SIG_SCHEME "([^"]+)"', text).group(1)


def libs(chip):
    """What a module for `chip` links after its own objects."""
    if chip == "host":
        return [libmoyos(chip), "-lm"]
    # A group, so a helper any of them needs comes from the first that
    # defines it: the SDK's own before the toolchain's.
    return ["-nostdlib", "-Wl,--no-undefined", "-Wl,--start-group"] + [
        libmoyos(chip), pure_libc(chip), "-lm", libgcc(chip), "-Wl,--end-group"]


def is_cart(man):
    """Whether a manifest is a compiled cart's (`"runtime": "wasm"`, a game:
    no command, service or app), whose C builds to the wasm module and, through
    the SDK's adapter (sdk/include/moybyte/cart.h), to a native module."""
    ven = man.get("moybyte") or {}
    return (man.get("runtime") == "wasm" and ven.get("type") not in ("command", "service", "app")
            and ven.get("wasi") is not True)


def build_module(sources, chip, out, cflags=(), signed=True, sign_with=None, cart=False,
                 relocated=False):
    """Compile `sources` (C files) for `chip` into the module file `out`,
    a compiled cart's the adapter
    (`cart`, moycart()), signed unless `signed` is False (the host's never
    is). `relocated` keeps a chip that would run it in place from doing so:
    a module whose own code takes s11 (a JIT's), which an in-place module
    reaches its data through. Returns `out`."""
    cc, _ar, _strip = toolchain(chip)
    cmd = ([cc] + module_flags(chip) + list(cflags) + includes(chip)
           + list(sources) + ([moycart(chip)] if cart else []) + LINK + CHIPS[chip]["link"]
           + libs(chip))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    _run(cmd + ["-o", out])
    if "xip_min" in CHIPS[chip]:
        from tools import elf_xip
        pad = out + ".pad.o"
        try:
            reach = before_rodata(out)
            if reach:
                cmd.insert(1, rodata_pad(chip, pad, reach))
                _run(cmd + ["-o", out])
                if before_rodata(out):
                    raise ToolError("%s: an address formed before its constants falls in its code"
                                    % os.path.basename(out))
            xtensa_xip(cmd, chip, out)
        finally:
            if os.path.exists(pad):
                os.unlink(pad)
        elf_xip.plain(out, _tool(chip, "objcopy"))
    elif CHIPS[chip].get("xip") and relocated and CHIPS[chip]["xip"] is not True:
        from tools import elf_xip
        elf_xip.plain(out, _tool(chip, "objcopy"))
    elif CHIPS[chip].get("xip"):
        from tools import elf_xip
        try:
            elf_xip.make(out, _tool(chip, "objcopy"), ro_pcrel=CHIPS[chip].get("ro_pcrel", False))
        except elf_xip.XipError as e:
            if CHIPS[chip]["xip"] is True:
                raise ToolError("%s: %s" % (os.path.basename(out), e))
            elf_xip.plain(out, _tool(chip, "objcopy"))
    return finish(out, chip, signed=signed, sign_with=sign_with)


def before_rodata(path):
    """How far below `.rodata` the S3 module `path` (linked with -q) names an
    address for a constant, 0 for never. A compiler forms such an address for
    a table it reads from a later entry (&tab[-1] of a loop that counts from
    1), and there it is the end of the code, which a console holds elsewhere
    and reads over another bus. A word the loader fills by its symbol's name
    (a constant other modules see, std::nothrow) holds nothing in the file:
    its address is the symbol's and the addend, as the loader writes it."""
    from tools import elf_xip
    with open(path, "rb") as f:
        e = elf_xip.Elf(f.read())
    ro = e.section(".rodata")
    if ro is None:
        return 0
    named = {o: value + add for o, _typ, (name, value, _shndx), add in elf_xip.dynamic_relas(e) if name}
    reach = 0
    for sec, _name, rel, syms in e.relas():
        if sec[2] & 2 and sec[1] != 8:                  # allocated, and in the file
            for off, typ, sym, _add in rel:
                shndx = syms[sym][2]
                if elf_xip.XT_R.get(typ) == "32" and shndx < len(e.sh) and e.sh[shndx] == ro:
                    reach = max(reach, ro[3] - named.get(off, e.word(off)))
    return reach


def rodata_pad(chip, obj, reach):
    """`obj`, which a link takes first so `.rodata` starts with `reach` bytes
    that no address of a constant falls below."""
    c = ("__attribute__((section(\".rodata\"), used, aligned(16))) "
         "const char moy_rodata_pad[%d] = {0};\n" % ((reach + 15) & ~15))
    subprocess.run([toolchain(chip)[0], "-c", "-x", "c", "-", "-o", obj], input=c.encode(), check=True)
    return obj


def xtensa_xip(cmd, chip, out):
    """The S3 module `out`, linked by `cmd` as any module, linked again to run
    in place (XIP_LD, tools/elf_xip.py) where its code and rodata pass the
    chip's "xip_min": True when it was, False when it stays the module the
    loader relocates (smaller, or one the pass or the link refuses)."""
    from tools import elf_xip
    with open(out, "rb") as f:
        e = elf_xip.Elf(f.read())
    copied = sum(e.section(n)[5] for n in (".text", ".rodata", ".got.loc")
                 if e.section(n) is not None)
    if copied <= CHIPS[chip]["xip_min"]:
        return False
    fd, script = tempfile.mkstemp(suffix=".ld", dir=os.path.dirname(os.path.abspath(out)))
    with os.fdopen(fd, "w") as f:
        f.write(XIP_LD)
    laid = out + ".xip"
    try:
        _run(cmd + ["-Wl,-T," + script, "-o", laid])
        elf_xip.make(laid, _tool(chip, "objcopy"))
    except (ToolError, elf_xip.XipError):
        if os.path.exists(laid):
            os.unlink(laid)
        return False
    finally:
        os.unlink(script)
    os.replace(laid, out)
    return True


ATOMICS_SAID = "moybyte_atomics_not_shared"      # sdk/include/moybyte/atomics.h


def external_cas(module, chip):
    """The functions of `module`, not yet stripped, with the chip's "ram_cas"
    in them, which a C atomic's exchange, add or compare-and-swap is made of.
    On an ESP32-S3 it is atomic between the two cores in internal RAM alone:
    ESP-IDF's esp_cpu_compare_and_set takes a lock of its own for an address
    in external RAM, and a module's data and heap are there, so a lock made
    of it is lost now and then. A module's symbols and its code's map
    (.xt.prop) are what tell its instructions from its literals. None for a
    module that says it is no matter to it (sdk/include/moybyte/atomics.h)."""
    cas = CHIPS[chip].get("ram_cas")
    if cas is None or ATOMICS_SAID in _run([_tool(chip, "nm"), module]).split():
        return []
    code = subprocess.run([_tool(chip, "objdump"), "-d", "--no-show-raw-insn", module],
                          capture_output=True, text=True, check=True).stdout
    out, name = [], "?"
    for line in code.splitlines():
        m = re.match(r"[0-9a-f]+ <(.+)>:$", line)
        if m:
            name = m.group(1)
        elif cas in line.split() and name not in out:
            out.append(name)
    return out


def finish(out, chip, signed=True, sign_with=None):
    """A linked module made one a console loads: stripped and, unless
    `signed` is False, signed (the host's is neither). One with an
    external_cas is refused. Returns `out`."""
    strip = toolchain(chip)[2]
    if chip != "host":
        cas = external_cas(out, chip)
        if cas:
            raise ToolError(
                "%s: an atomic exchange, add or compare-and-swap in %s. A module's data is in "
                "external RAM, where an ESP32-S3's is not atomic between its two cores: use a pthread "
                "mutex, or a word that one thread alone writes, with atomic loads and stores "
                "(sdk/include/moybyte/atomics.h, which also has the word for a module this is no "
                "matter to)"
                % (os.path.basename(out), ", ".join(cas)))
        with open(out, "rb") as f:
            linked = f.read()
        args = [strip, "--strip-unneeded", "--remove-section=.comment"]
        args += ["--remove-section=%s" % s for s in CHIPS[chip]["strip"]]
        _run(args + [out])
        keep_symbols(linked, out)
    return sign(out, chip, sign_with) if signed and chip != "host" else out


def sign(out, chip, sign_with=None):
    """The unsigned module `out` signed in place, with `sign_with` or the
    key the environment names (wasm_module.signing_key). Returns `out`."""
    from tools import ota_sign, wasm_module
    key = sign_with if sign_with is not None else wasm_module.signing_key()
    if key is None:
        raise ToolError(ota_sign.NO_KEY + ", or build --unsigned, a module a board "
                        "runs only for a cart granted \"full_access\"")
    with open(out, "rb") as f:
        data = f.read()
    with open(out, "wb") as f:
        f.write(wasm_module.sign(data, chip, key, scheme=sig_scheme()))
    return out


def keep_symbols(linked, module):
    """Keep `linked`, the bytes of a module before its strip, under SYMBOLS
    by the sha256 of `module`, the stripped file. Returns that path."""
    with open(module, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    os.makedirs(SYMBOLS, exist_ok=True)
    path = os.path.join(SYMBOLS, sha + ".elf")
    with open(path, "wb") as f:
        f.write(linked)
    return path


def service_entry(man):
    """The stem of the `.elf` service entry the manifest declares, or None."""
    got = (man.get("moybyte") or {}).get("entries")
    f = got.get("service") if isinstance(got, dict) else None
    ok = isinstance(f, str) and f.endswith(".elf") and "/" not in f and "." not in f[:-4]
    return f[:-4] if ok else None


def build(src, dst, chips, signed=True, sign_with=None):
    """Copy cart folder `src` to `dst` and build its module for each of
    `chips` from src/*.c, and its service entry's from src/<stem>/*.c.
    Returns {chip: module path, "service." + chip: module path}."""
    with open(os.path.join(src, "manifest.json")) as f:
        man = json.load(f)
    stem = service_entry(man)
    cart = is_cart(man)
    sources = sorted(glob.glob(os.path.join(src, "src", "*.c")))
    svc = sorted(glob.glob(os.path.join(src, "src", stem, "*.c"))) if stem else []
    if stem and not svc:
        raise ToolError("%s has no src/%s/*.c for its service" % (src, stem))
    if not sources and not svc:
        raise ToolError("%s has no src/*.c" % src)
    if os.path.abspath(src) != os.path.abspath(dst):
        if os.path.exists(dst):
            shutil.rmtree(dst)
        shutil.copytree(src, dst)
    out = {}
    for chip in chips:
        if sources:
            out[chip] = build_module(sources, chip, os.path.join(dst, module_name(chip)),
                                     signed=signed, sign_with=sign_with, cart=cart)
        if svc:
            out["service." + chip] = build_module(
                svc, chip, os.path.join(dst, "%s.%s.elf" % (stem, chip)),
                signed=signed, sign_with=sign_with)
    if not sources:
        return out
    man_path = os.path.join(dst, "manifest.json")
    with open(man_path) as f:
        man = json.load(f)
    ven = man.setdefault("moybyte", {})
    have = [c for c in CHIPS if os.path.exists(os.path.join(dst, module_name(c)))]
    ven["native"] = have
    with open(man_path, "w") as f:
        json.dump(man, f, indent=2)
        f.write("\n")
    return out


def sdk(chip):
    """What another build needs to make a module for `chip` (sdk/cmake/):
    its compiler, its flags, its link flags and libraries, its strip."""
    cc, _ar, strip = toolchain(chip)
    return {"CC": cc, "STRIP": strip,
            "CFLAGS": " ".join(code_flags(chip) + includes(chip)),
            "LDFLAGS": " ".join(LINK + CHIPS[chip]["link"]), "LIBS": " ".join(libs(chip))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src", help="a cart folder with src/*.c, or `module`, `sdk` or `finish`")
    ap.add_argument("rest", nargs="*", help="the built cart's folder, the module's C files, "
                                            "or the linked module to finish")
    ap.add_argument("--chip", action="append", default=[], help="a chip to build for")
    ap.add_argument("-o", "--out", help="the module file (module mode)")
    ap.add_argument("--unsigned", action="store_true", help="leave the signature off")
    ap.add_argument("--cart", action="store_true",
                    help="a compiled cart's module: link the SDK's adapter (module mode)")
    ap.add_argument("--cflag", action="append", default=[],
                    help="a flag of the module's own, as --cflag=-DX=1 (module mode)")
    ap.add_argument("--relocated", action="store_true",
                    help="never run in place: a module whose code takes s11 (module mode)")
    args = ap.parse_args(argv)
    try:
        if args.src == "sdk":
            if len(args.chip) != 1:
                raise ToolError("sdk mode takes one --chip")
            for k, v in sdk(args.chip[0]).items():
                print("%s=%s" % (k, v))
            return 0
        if args.src == "finish":
            if len(args.chip) != 1 or len(args.rest) != 1:
                raise ToolError("finish mode takes one --chip and the module")
            print(finish(args.rest[0], args.chip[0], signed=not args.unsigned))
            return 0
        if args.src == "module":
            if len(args.chip) != 1 or not args.out:
                raise ToolError("module mode takes one --chip and -o")
            print(build_module(args.rest, args.chip[0], args.out, cflags=args.cflag,
                               signed=not args.unsigned, cart=args.cart,
                               relocated=args.relocated))
            return 0
        if len(args.rest) != 1 or not args.chip:
            raise ToolError("give SRC DST and at least one --chip")
        for chip, path in build(args.src, args.rest[0], args.chip,
                                signed=not args.unsigned).items():
            print("%s %s %d" % (chip, path, os.path.getsize(path)))
    except ToolError as exc:
        print("elf_cart: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
