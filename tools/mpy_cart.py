#!/usr/bin/env python3
"""A Python cart compiled for the consoles' code area (#81,
native/moy_store/code_area.md): its main as `main.mpy`, the pinned MicroPython's
bytecode, and with `--src` the source under `src/` to read, as a compiled
wasm cart keeps its own. Without it the cart carries no text: a compiled
cart's `src/` is read whole into RAM with the cart (moy_cat.c), which is the
RAM the code area exists to save.

    python3 tools/mpy_cart.py SRC.moy OUT.moy [--src] [--mpy-cross PATH]

The manifest's `main` becomes `main.mpy` (`moy_carts.is_compiled`), and each
of the cart's modules, `lib/*.py`, becomes `lib/*.mpy`; every other file is
copied as it is. The bytecode is compiled with the source name
`<cart>`, so a traceback names the cart's lines as a source run's does. The
compiler is the one `make unix-micropython` builds at the tag
`tools/upstream_pins.env` names, the boards' own: `.mpy` is the same on every
chip, and depends only on that tag.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MPY_CROSS = ROOT / ".build/unix_micropython/micropython/mpy-cross/build/mpy-cross"


def compile_cart(src, out, mpy_cross=MPY_CROSS, keep_src=False):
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
    (out / "src").mkdir(exist_ok=True)
    (out / main).rename(out / "src" / main)
    subprocess.run([str(mpy_cross), "-s", "<cart>", "-o", str(out / "main.mpy"),
                    str(out / "src" / main)], check=True)
    for py in sorted((out / "lib").glob("*.py")) if (out / "lib").is_dir() else ():
        (out / "src" / "lib").mkdir(exist_ok=True)
        py = py.rename(out / "src" / "lib" / py.name)
        subprocess.run([str(mpy_cross), "-s", "lib/" + py.name, "-o",
                        str(out / "lib" / (py.stem + ".mpy")), str(py)], check=True)
    if not keep_src:
        shutil.rmtree(out / "src")
    man["main"] = "main.mpy"
    (out / "manifest.json").write_text(json.dumps(man, indent=2) + "\n")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--src", dest="keep_src", action="store_true", help="keep the source under src/")
    ap.add_argument("--mpy-cross", default=str(MPY_CROSS))
    a = ap.parse_args(argv)
    out = compile_cart(a.src, a.out, a.mpy_cross, a.keep_src)
    print("%s (main.mpy %d bytes)" % (out, (out / "main.mpy").stat().st_size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
