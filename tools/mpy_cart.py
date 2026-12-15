#!/usr/bin/env python3
"""A Python cart compiled for the consoles' code area (#320,
native/moy_store/code_area.md section 3), in one of two layouts.

BESIDE (the default; owner, 2026-12-08): the cart keeps its source as its
main (`main.py`) and gains its compiled copy beside it, `main.mpy`, the
pinned MicroPython's bytecode followed by a trailer that names the source it
was compiled from (TRAILER: its length, its crc32 and whether it defines a
top-level `_layout`). A console runs the copy in main's place while the
trailer matches main as it stands, and never reads main's text to do so; an
older console, one whose store moved the source on, and the Editor all read
the source. The cart's modules (`lib/*.py`) stay source.

MODULE (`--module`): the manifest's `main` becomes `main.mpy`
(`moy_carts.is_compiled`), each of the cart's modules, `lib/*.py`, becomes
`lib/*.mpy`, and with `--src` the source is kept under `src/` to read, as a
compiled wasm cart keeps its own. Without it the cart carries no text: a
compiled cart's `src/` is read whole into RAM with the cart (moy_cat.c).

    python3 tools/mpy_cart.py SRC.moy OUT.moy [--module [--src]] [--mpy-cross PATH]

Every other file is copied as it is. The bytecode is compiled with the
source name `<cart>`, so a traceback names the cart's lines as a source
run's does. The compiler is the one `make unix-micropython` builds at the
tag `tools/upstream_pins.env` names, the boards' own: `.mpy` is the same on
every chip, and depends only on that tag.
"""

import argparse
import json
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MPY_CROSS = ROOT / ".build/unix_micropython/micropython/mpy-cross/build/mpy-cross"

# The copy's trailer, after the bytecode (MicroPython's loader reads what the
# module needs and stops): the source's length and crc32 (zlib's, the
# store's moy_fs_crc32), its flags, and the magic last. moy_cat.c reads it.
TRAILER_MAGIC = b"MOYS"
TRAILER_LAYOUT = 1          # the source defines a top-level _layout (system_api.wants_layout)


def trailer(source):
    """The 16 bytes that name `source` (bytes) for its compiled copy."""
    text = source.decode("utf-8")
    flags = TRAILER_LAYOUT if (text.startswith("def _layout(")
                               or "\ndef _layout(" in text) else 0
    return struct.pack("<III", len(source), zlib.crc32(source), flags) + TRAILER_MAGIC


def _mpy(mpy_cross, src, out, name):
    subprocess.run([str(mpy_cross), "-s", name, "-o", str(out), str(src)], check=True)


def compile_cart(src, out, mpy_cross=MPY_CROSS, keep_src=False, module=False):
    """Write the compiled twin of cart folder `src` at `out`. Returns `out`."""
    src, out = Path(src), Path(out)
    man = json.loads((src / "manifest.json").read_text())
    if (man.get("runtime") or "python") != "python":
        raise ValueError("%s: only a Python cart compiles to .mpy" % src)
    main = man.get("main") or "main.py"
    if not main.endswith(".py"):
        raise ValueError("%s: its main %r is not Python source" % (src, main))
    if not Path(mpy_cross).exists():
        raise FileNotFoundError("%s: no mpy-cross (make unix-micropython)" % mpy_cross)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(src, out, ignore=shutil.ignore_patterns("__pycache__"))
    copy = out / (main[:-3] + ".mpy")
    if not module:
        _mpy(mpy_cross, out / main, copy, "<cart>")
        with open(copy, "ab") as f:
            f.write(trailer((out / main).read_bytes()))
        return out
    (out / "src").mkdir(exist_ok=True)
    (out / main).rename(out / "src" / main)
    _mpy(mpy_cross, out / "src" / main, out / "main.mpy", "<cart>")
    for py in sorted((out / "lib").glob("*.py")) if (out / "lib").is_dir() else ():
        (out / "src" / "lib").mkdir(exist_ok=True)
        py = py.rename(out / "src" / "lib" / py.name)
        _mpy(mpy_cross, py, out / "lib" / (py.stem + ".mpy"), "lib/" + py.name)
    if not keep_src:
        shutil.rmtree(out / "src")
    man["main"] = "main.mpy"
    (out / "manifest.json").write_text(json.dumps(man, indent=2) + "\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--module", action="store_true",
                    help="main.mpy as the cart's main, its source gone (or under src/)")
    ap.add_argument("--src", dest="keep_src", action="store_true",
                    help="with --module: keep the source under src/")
    ap.add_argument("--mpy-cross", default=str(MPY_CROSS))
    a = ap.parse_args(argv)
    out = compile_cart(a.src, a.out, a.mpy_cross, a.keep_src, a.module)
    print("%s (main.mpy %d bytes)" % (out, (out / "main.mpy").stat().st_size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
