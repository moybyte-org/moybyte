"""Whose every file in Retro is, and under what licence.

    python3 experiments/retro_go/licences.py             check, a summary a module
    python3 experiments/retro_go/licences.py --list      every file, a line each
    python3 experiments/retro_go/licences.py --texts     write retro_go.moy/LICENSES.txt

The files are the ones a module is built of: build.py's sources for each
target, what the compiler reads to compile them, the binaries they .incbin,
and the SDK's runtime a native module links. A file's licence is what its own
comments say; a file that says nothing is under its project's (PROJECTS,
which names where the project says it), and a file of no known project fails.

Each module is a program of its own and is judged alone (judge): it fails on
a licence that does not go with the module's (MODULES), on a file for
non-commercial use in a module that has a GPL one, on terms that give nothing
away (REFUSED), on a newlib function whose notice LICENSES.txt lacks, and on a
project or a commit of fetch.sh's that SOURCE.txt does not name. It reads, and decides nothing a person should: a new project
here is a row somebody read the terms for.
"""

import argparse
import glob
import hashlib
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402
from tools import elf_cart  # noqa: E402


def fetched(path):
    """Whether a relative name is in one of fetch.sh's folders (`.src/`)."""
    return path.startswith(".") and not path.startswith("..")


def at(path):
    """Where a file this module names is: a source fetch.sh got, else ours."""
    return os.path.join(build.TREES if fetched(path) else HERE, path)


def named(f):
    """`at`'s other way: a file by the name this module has for it."""
    got = os.path.relpath(f, build.TREES)
    return got if fetched(got) else os.path.relpath(f, HERE)

RG, CORE, PCSX = ".src/components/retro-go/", ".src/retro-core/components/", ".pcsx/components/pcsx/"

# Where a path is from, the longest prefix first to match: the name SOURCE.txt
# gives it, its licence where a file says none, and who says so. "GPL-any" is
# a program that gives the GPL's text and names no version, which is any
# version (the GPL's own section 9).
PROJECTS = {
    ".src/": ("Retro-Go", "GPL-2.0-only", "its README.md: GPLv2"),
    CORE + "gnuboy/": ("gnuboy", "GPL-2.0-only", "its COPYING; Retro-Go's README.md"),
    CORE + "nofrendo/": ("nofrendo", "GPL-2.0-only", "its COPYING; Retro-Go's README.md"),
    CORE + "nofrendo/database.h": ("Nestopia", "GPL-2.0-or-later", "its source files"),
    CORE + "smsplus/": ("SMS Plus", "GPL-2.0-or-later", "its CREDITS: GPLv2+"),
    CORE + "smsplus/sound/sn76489.": (
        "in_vgm", "Unlicense", "Maxim's in_vgm, which it is from, github.com/maxim-zhao/in_vgm; "
        "Charles MacDonald's changes under the same terms: smsplus/CREDITS"),
    CORE + "pce-go/": ("PCE-GO", "GPL-2.0-only", "its COPYING; Retro-Go's README.md"),
    RG + "libs/cJSON/": ("cJSON", "MIT", "its header"),
    RG + "libs/lodepng/": ("LodePNG", "Zlib", "its header"),
    RG + "libs/miniz/": ("miniz", "MIT", "its header"),
    ".mame/": ("MAME", "BSD-3-Clause", "the file's header"),
    ".gpsp/": ("gpSP", "GPL-any", "its COPYING"),
    ".gpsp/bios/": ("Normmatt", "GPL-2.0-or-later", "bios/source/"),
    ".gpsp/libretro/libretro-common/": ("libretro-common", "MIT", "its headers"),
    "build/gba_bios.c": ("Normmatt", "GPL-2.0-or-later", "gba_bios.py builds it from .gpsp/bios/source/"),
    # Nearly every file states version 2 or later; those that state nothing
    # (types.h, config.h, ppu_common.h, ppu_common.inc, ppu_mtrender.h,
    # cart/dsp1-datarom-synth.h) are under the repository's COPYING.
    ".faust/": ("Supafaust", "GPL-2.0-only", "its COPYING: GPL version 2"),
    PCSX: ("pcsx-esp32", "GPL-3.0-or-later", "its README.md"),
    PCSX + "core/": ("PCSX ReARMed", "GPL-any", "its COPYING"),
    PCSX + "core/libpcsxcore/gte_divider.c": ("smf", "BSD-3-Clause", "the file's header"),
    PCSX + "core/deps/libretro-common/": ("libretro-common", "MIT", "its headers"),
    PCSX + "core/deps/libchdr/deps/miniz": ("miniz", "MIT", "its header"),
    ".clownmdemu/": ("clownmdemu", "AGPL-3.0-or-later", "its README.md: AGPLv3 or any later version"),
    ".clownmdemu/libraries/clown68000/": ("clown68000", "AGPL-3.0-or-later", "its header"),
    ".clownmdemu/libraries/clownz80/": ("clownz80", "AGPL-3.0-only", "its README.md and LICENCE.txt: AGPLv3"),
    ".clownmdemu/libraries/clowncommon/": ("clowncommon", "0BSD", "its licence.txt"),
    ".clownmdemu/libraries/clownz80/libraries/clowncommon/": ("clowncommon", "0BSD", "its licence.txt"),
    ".clownmdemu/libraries/clown68000/libraries/clowncommon/": ("clowncommon", "0BSD", "its licence.txt"),
    ".musashi/": ("Musashi", "MIT", "its headers"),
    "build/musashi/": ("Musashi", "MIT", "its m68kmake makes them from m68k_in.c"),
    # Moybyte's own, but for the files with an emulator's lines in them.
    "port/": ("Moybyte", "MIT", "SOURCE.txt"),
    "port/console_font.c": ("MicroPython", "MIT", "its header"),
    "port/gba_cpu.cc": ("gpSP", "GPL-2.0-or-later", "its header"),
    "port/gba_cpu_check.cc": ("gpSP", "GPL-2.0-or-later", "its header"),
    "port/ps1.c": ("pcsx-esp32", "GPL-3.0-or-later", "its header"),
    "port/ps1_regs.S": ("pcsx-esp32", "GPL-3.0-or-later", "its header"),
    "port/gen_core.c": ("clownmdemu", "AGPL-3.0-or-later", "its header"),
    "port/gen_fm.c": ("clownmdemu", "AGPL-3.0-or-later", "its header"),
    "port/gen_lines.c": ("clownmdemu", "AGPL-3.0-or-later", "its header"),
    "port/gen_psg.c": ("clownmdemu", "AGPL-3.0-or-later", "its header"),
    "port/ahead.h": ("Moybyte", "GPL-2.0-or-later", "its header"),
    "port/cores.h": ("Moybyte", "GPL-2.0-or-later", "its header"),
    "port/bell.h": ("Moybyte", "GPL-2.0-or-later", "its header"),
    "port/longer.h": ("Moybyte", "GPL-2.0-or-later", "its header"),
    "port/gen_pages.": ("Moybyte", "AGPL-3.0-or-later", "its header"),
    "port/faust/pages.h": ("Moybyte", "GPL-2.0-or-later", "its header"),
    "port/faust/pages.cpp": ("Moybyte", "GPL-2.0-or-later", "its header"),
    "port/faust/parts.h": ("Moybyte", "GPL-2.0-or-later", "its header"),
    "port/faust/voices.h": ("Supafaust", "GPL-2.0-or-later", "its header"),
    "port/faust/lines.h": ("Supafaust", "GPL-2.0-or-later", "its header"),
    "port/faust/objs.h": ("Supafaust", "GPL-2.0-or-later", "its header"),
    "port/faust/drawer.h": ("Supafaust", "GPL-2.0-or-later", "its header"),
    "port/faust/entry.h": ("Supafaust", "GPL-2.0-or-later", "its header"),
    "port/moy_z80.cpp": ("MAME", "BSD-3-Clause", "its header"),
    "port/mame/z80.h": ("MAME", "BSD-3-Clause", "its header"),
    "port/cpu/z80.h": ("MAME", "BSD-3-Clause", "its header"),
    "build/pcsx/": ("Moybyte", "MIT", "SOURCE.txt: build.py writes them"),
    "../../sdk/": ("Moybyte", "MIT", "LICENSE.md: the SDK"),
    "../../native/moy_gfx/libmoy/": ("moy-spec", "MIT", "LICENSE.md: moy-spec"),
    "../../sdk/libc/m/libm/": ("fdlibm", "SunPro", "its headers"),
    "../../sdk/libc/m/libm_dbl/": ("musl", "MIT", "its README"),
}

# What a file's comments say, the first of each group that matches.
SAYS = (
    (("AGPL-3.0-or-later", r"Affero General Public License as published by the Free Software Foundation,? "
                           r"either version 3 of the License,? or \(?at your option|AGPL-3\.0-or-later"),
     ("GPL-3.0-or-later", r"version 3 of the License,? or \(?at your option|GPL-3\.0-or-later"),
     ("GPL-2.0-only", r"version 2 of the GNU General Public License as published"),
     ("GPL-2.0-or-later", r"version 2 of the License,? or \(?at your option|GPL-2\.0-or-later"
                          r"|GNU GPL ?v?,? ?(version )?2 or later|version 2,? or \(at your option\) any later"),
     ("LGPL-2.1-or-later", r"LGPL-2\.1-or-later"),
     ("a GPL", r"General Public License|\bA?GPL")),
    (("BSD-3-Clause", r"BSD-3-Clause|Redistribution and use in source and binary forms"),),
    (("MIT", r"Permission is hereby granted, free of charge|\bMIT licen[cs]ed?\b"),),
    (("Zlib", r"This software is provided 'as-is', without any express"),),
    (("SunPro", r"Developed at Sun"),),
    (("Unlicense", r"unlicense\.org"),),
    (("public domain", r"License: Public Domain|\(Public Domain\)"),),
)
NON_COMMERCIAL = r"(?<!commercial or )non-?commercial|freeware|not be sold|personal use"
REFUSED = (r"ask (the )?author|written permission of the author"
           r"|all rights reserved(?!.{0,400}(granted|permitted))")

FREE = {"GPL-2.0-or-later", "GPL-any", "LGPL-2.1-or-later", "MIT", "BSD-3-Clause",
        "Zlib", "Unlicense", "public domain", "SunPro", "0BSD"}
# Each module's own licence and what goes into it. The Affero GPL's version 3
# takes in what the GPL's version 3 does, and the other way (section 13 of
# each).
GPL2, GPL3 = ("GPL-2.0-only", FREE | {"GPL-2.0-only"}), ("GPL-3.0-or-later", FREE | {"GPL-3.0-or-later"})
AGPL3 = ("AGPL-3.0-only", FREE | {"GPL-3.0-or-later", "AGPL-3.0-or-later", "AGPL-3.0-only"})
MODULES = {"library": ("MIT", {"MIT", "SunPro"}), "gbc": GPL2, "nes": GPL2, "sms": GPL2, "pce": GPL2,
           "gba": GPL3, "gen": AGPL3, "ps1": GPL3, "snes": GPL2}


def reads(source, flags):
    """The files of ours the compiler reads for `source`, itself among them."""
    if source.endswith(".s"):
        return {source}
    cc = "c++" if source.endswith((".cc", ".cpp")) else "cc"
    flags = [f for f in flags if not f.startswith("-march")]
    out = subprocess.run([cc, "-M", *flags, "-I", os.path.join(build.ROOT, "sdk", "include"), source],
                         capture_output=True, text=True, cwd=build.ROOT)
    if out.returncode:
        sys.exit("%s:\n%s" % (source, out.stderr[-1500:]))
    names = out.stdout.replace("\\\n", " ").split(":", 1)[1].split()
    found = {os.path.realpath(os.path.join(build.ROOT, n)) for n in names} | {source}
    for name in re.findall(r'\.incbin\s+"([^"]+)"', open(source, errors="replace").read()):
        found |= {p for p in (os.path.join(f[2:], name) for f in flags if f.startswith("-I"))
                  if os.path.isfile(p)}
    return {f for f in found if f.startswith(build.ROOT)}


def files(module):
    """Every file the module is made of, on every target, relative to here."""
    jobs = []
    for chip in ("esp32p4", "wasm"):
        if module == "library":
            jobs.append((os.path.join(build.PORT, "library.c"), []))
        elif module in ("gba", "gen", "ps1"):
            srcs, flags = {"gba": (build.gba_sources, build.gba_flags),
                           "gen": (build.gen_sources, build.gen_flags),
                           "ps1": (build.ps1_sources, build.ps1_flags)}[module]
            jobs += [(s, flags(chip)) for s in srcs(chip)]
        elif module == "snes":
            jobs += [(s, build.snes_flags(chip)) for s in build.snes_sources(chip)]
        else:
            jobs += [(s, build.flags(module)) for s in build.sources(module, chip == "wasm")]
    with ThreadPoolExecutor() as pool:
        found = set().union(*pool.map(lambda j: reads(*j), jobs))
    for folder in ("sdk/src", "sdk/libc", "native/moy_gfx/libmoy"):     # what a native module links of the SDK
        for at, _, names in os.walk(os.path.join(build.ROOT, folder)):
            found |= {os.path.join(at, n) for n in names if n.endswith((".c", ".h", ".S"))}
    return sorted(map(named, found))


def comments(path):
    """A file's comments as one run of words."""
    with open(path, "rb") as f:
        text = f.read()
    if b"\0" in text:
        return ""
    found = re.findall(r"/\*.*?\*/|//[^\n]*|^\s*[@;][^\n]*", text.decode("utf-8", "replace"), re.S | re.M)
    return re.sub(r"[\s*/#;@]+", " ", " ".join(found))


def licence(path):
    """(project, licences, who says so) of a file, and what is wrong with it."""
    best = max((p for p in PROJECTS if path.startswith(p)), key=len, default=None)
    if best is None:
        return ("?", ["?"], ""), "no project here is known to have it"
    project, own, where = PROJECTS[best]
    words = comments(at(path))
    bad = re.search(REFUSED, words, re.I)
    wrong = "it says \"%s\"" % words[max(0, bad.start() - 60):bad.end() + 60].strip() if bad else None
    if project == "Moybyte":                        # its comments speak of others' files
        return (project, [own], where), None
    said = [next((n for n, pat in group if re.search(pat, words, re.I)), None) for group in SAYS]
    said = [n for n in said if n]
    if re.search(NON_COMMERCIAL, words, re.I):
        said.append("non-commercial")
    return (project, said or [own], "its comments" if said else where), wrong


def judge(own, takes, said):
    """What is wrong with a module under `own`, which takes the licences
    `takes`, made of the files `said` (path: its licences): {path: why}."""
    gpl = sorted(p for p, names in said.items() if any("GPL" in n for n in names))
    wrong = {}
    for path, names in said.items():
        strange = [n for n in names if n not in takes]
        if "non-commercial" in names and gpl:
            wrong[path] = "for non-commercial use, in one module with %s, under the GPL" % gpl[0]
        elif strange:
            wrong[path] = "%s does not go into a %s module" % (", ".join(strange), own)
    return wrong


# The newlib functions newlib.txt speaks for: elf_cart.py lets a board's module
# take any of its PURE, and each has a notice of its own.
NEWLIB = set(("memchr memcmp memcpy memmove memset strcat strchr strcmp strcpy strlen strncmp "
              "strncpy strnlen strrchr strstr strtok_r").split())


def unspoken():
    """{module: the newlib functions in it that newlib.txt does not speak
    for}, of the boards' modules built here (elf_cart.py keeps each one's
    symbols)."""
    wrong = {}
    for path in sorted(glob.glob(os.path.join(build.CART, "*.esp32*.elf"))):
        with open(path, "rb") as f:
            linked = os.path.join(elf_cart.SYMBOLS, hashlib.sha256(f.read()).hexdigest() + ".elf")
        if not os.path.isfile(linked):
            wrong[os.path.basename(path)] = "its symbols are not kept: build it again"
            continue
        out = subprocess.run(["nm", "--defined-only", linked], capture_output=True, text=True).stdout
        more = {ln.split()[-1] for ln in out.splitlines()} & set(elf_cart.PURE) - NEWLIB
        if more:
            wrong[os.path.basename(path)] = "newlib.txt does not speak for %s" % ", ".join(sorted(more))
    return wrong


def notices():
    """LICENSES.txt: the texts the modules' licences ask a copy to carry."""
    def text(*path):
        with open(at(os.path.join(*path))) as f:
            return f.read().strip("\n")

    def comment(path, start):
        """The first comment of a file that has `start`, its marks taken off."""
        body = next(c for c in re.findall(r"/\*.*?\*/", text(path), re.S) if start in c)
        lines = [re.sub(r"^\s*(/\*+|\*+/|\*)?\s?", "", ln).rstrip(" */") for ln in body.splitlines()]
        return "\n".join(lines).strip("\n")

    bsd = re.search(r"```\n(Copyright 2003-2013 smf.*?)```", text(".pcsx", "THIRD_PARTY_NOTICES.md"), re.S)
    bsd = bsd.group(1).strip()
    face = re.search(r"((?:// ?.*\n)+)#include", text("port", "console_font.c")).group(1)
    face = re.sub(r"(?m)^// ?", "", face.split("//\n", 1)[1]).split("\n", 1)[1].strip("\n")
    common = ".gpsp/libretro/libretro-common/file/file_path.c"
    parts = (
        ("The GNU General Public License, version 2", text(".src", "COPYING")),
        ("The GNU General Public License, version 3", text(".pcsx", "COPYING")),
        ("The GNU Affero General Public License, version 3", text(".clownmdemu", "LICENCE.txt")),
        ("Musashi (MIT)", comment(".musashi/m68k.h", "Permission is hereby")),
        ("clowncommon (0BSD)", text(".clownmdemu", "libraries", "clowncommon", "licence.txt")),
        ("MAME's Z80, by Juergen Buchmueller (BSD-3-Clause)",
         bsd.replace("Copyright 2003-2013 smf", "Copyright Juergen Buchmueller")),
        ("The PlayStation's GTE divider, by smf (BSD-3-Clause)", bsd),
        ("cJSON (MIT)", comment(RG + "libs/cJSON/cJSON.c", "Permission is hereby")),
        ("miniz (MIT)", comment(RG + "libs/miniz/miniz.c", "Permission is hereby")),
        ("LodePNG (Zlib)", comment(RG + "libs/lodepng/lodepng.c", "as-is")),
        ("libretro-common (MIT)", comment(common, "Permission is hereby")),
        ("The console's text face, MicroPython's (MIT)", face),
        ("Moybyte's own part, and its SDK (MIT)", text("..", "..", "LICENSES", "MIT.md")),
        ("The SDK's mathematics: fdlibm", comment("../../sdk/libc/m/libm/ef_sqrt.c", "Sun")),
        ("newlib, in a board's module", text("newlib.txt")),
        ("musl (MIT): the SDK's mathematics",
         text("..", "..", "sdk", "libc", "m", "libm_dbl", "README").split("-" * 70)[1].strip("\n")),
        ("wasi-libc, in a browser's module", text("wasi-libc.txt")),
    )
    rule = "=" * 72
    return "The licences of what Retro's modules are made of. SOURCE.txt says which is\n" \
           "whose, and where the source is.\n" + "".join(
               "\n%s\n%s\n%s\n\n%s\n" % (rule, title, rule, body) for title, body in parts)


def write_texts():
    with open(os.path.join(build.CART, "LICENSES.txt"), "w") as f:
        f.write(notices())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="every file of every module")
    ap.add_argument("--texts", action="store_true", help="write retro_go.moy/LICENSES.txt")
    args = ap.parse_args()
    if args.texts:
        write_texts()
        return
    with open(os.path.join(build.CART, "SOURCE.txt")) as f:
        source = f.read()
    with open(os.path.join(HERE, "fetch.sh")) as f:
        pins = re.findall(r"^\w*PIN=([0-9a-f]{40})$", f.read(), re.M)
    problems = {pin: "SOURCE.txt does not name it" for pin in pins
                if pin not in source}
    for module, (own, takes) in MODULES.items():
        table, all_said = {}, {}
        for path in files(module):
            (project, said, where), wrong = licence(path)
            table.setdefault((project, " and ".join(said), where), []).append(path)
            all_said[path] = said
            if wrong:
                problems["%s, in %s" % (path, module)] = wrong
            if project not in source:
                problems[project] = "SOURCE.txt does not name it"
        for path, why in judge(own, takes, all_said).items():
            problems["%s, in %s" % (path, module)] = why
        print("%s, %s: %d files" % (module, own, sum(len(v) for v in table.values())))
        for (project, said, where), paths in sorted(table.items()):
            print("  %-16s %-34s %3d  %s" % (project, said, len(paths), where))
            for p in paths if args.list else ():
                print("      " + p)
    problems.update(unspoken())
    for what, why in sorted(problems.items()):
        print("PROBLEM %s: %s" % (what, why))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
