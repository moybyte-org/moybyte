"""Every compiled cart this repository builds imports `moy`'s verbs at the
types the console registers them (native/moycore/libmoy/moy_wasm.c's
NATIVES). WAMR links an import by name AND type: a cart whose C still
declares a verb at an older type -- Doom's `touch(out)` after the verb became
`touch(i, out)` -- builds clean, and is refused on glass at its load
("imports moy.touch, which is not in the import table at that type").

Read from the sources: each `MOY("name")` / `MOY_IMPORT(name)` declaration
of a verb the table has -- every one in the SDK's header, which carts
build against, and in a cart's own sources each its code calls (a
declaration nothing calls emits no import) -- is held to the table's arity and
value types (a WAMR `*`, `~` or `$` is one i32 in the module). A copy of the
SDK's header a cart carries (`moy_cart.h`, the Jet carts') is held whole, as
the SDK's is.

The compiled carts moybyte-org/carts publishes are held to this table by
that repository's own tests/test_imports.py, at the moybyte commit it pins.
"""

import re
import subprocess
from pathlib import Path

import spec_table

ROOT = Path(__file__).resolve().parent.parent
SDK = ROOT / "sdk"
ROOTS = ("experiments", "ports", "sdk", "system_carts", "tests/fixtures")
# `MOY(name) ret fn(params);` and `ret fn(params) MOY(name);`
DECL = re.compile(r'\bMOY(?:_IMPORT)?\(\s*"?(\w+)"?\s*\)\s*([\w\s\*]+?)\s*\b(\w+)\s*\(([^)]*)\)\s*;')
DECL_AFTER = re.compile(r'([\w\*]+[ \t\*]+)\b(\w+)\s*\(([^)]*)\)\s*MOY(?:_IMPORT)?\(\s*"?(\w+)"?\s*\)\s*;')


def _sources():
    out = subprocess.run(["git", "ls-files", "--", *ROOTS], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout.split()
    return [ROOT / p for p in out if p.endswith((".c", ".h", ".cpp", ".hpp"))]


def _home(path):
    """The build a source belongs to: its cart folder, the SDK, or its dir."""
    for p in path.parents:
        if p.name.endswith(".moy") or p.name == "sdk":
            return p
    return path.parent


def _value(c_type):
    t = c_type.strip()
    if "*" in t:
        return "i"
    if re.search(r"\bdouble\b", t):
        return "F"
    if re.search(r"\bfloat\b", t):
        return "f"
    if re.search(r"int64_t|\blong long\b", t):
        return "I"
    return "i"


def _signature(ret, params):
    ps = [p.strip() for p in params.split(",")]
    ps = [] if ps == [""] or ps == ["void"] else ps
    args = "".join(_value(re.sub(r"\w+\s*$", "", p) if re.search(r"[\w\*]\s+\**\w+\s*$", p)
                          else p) for p in ps)
    return "(%s)%s" % (args, "" if re.search(r"\bvoid\s*$", ret) else _value(ret))


def _wasm(sig):
    return re.sub(r"[*~$]", "i", sig)


def declared():
    """[(file, verb, signature)] of every called `moy` verb declaration, and
    every one in the SDK's header and its copies."""
    table = spec_table.wasm_signatures()
    homes = {}
    for f in _sources():
        homes.setdefault(_home(f), []).append(f)
    rows = []
    for files in homes.values():
        text = {f: f.read_text(encoding="utf-8", errors="replace") for f in files}
        whole = "\n".join(text.values())
        for f, src in text.items():
            found = DECL.findall(src) + [(v, r, fn, ps) for r, fn, ps, v in DECL_AFTER.findall(src)]
            for verb, ret, fn, params in found:
                if verb not in table:
                    continue
                calls = len(re.findall(r"\b%s\s*\(" % fn, whole))
                defs = len(re.findall(r"\b%s\s*\([^)]*\)\s*[;{]" % fn, whole))
                if calls > defs or f.is_relative_to(SDK) or f.name == "moy_cart.h":
                    rows.append((f.relative_to(ROOT), verb, _signature(ret, params)))
    return rows


def test_the_scan_finds_the_carts_imports():
    verbs = {v for _, v, _ in declared()}
    assert {"touch", "btn", "cls"} <= verbs, sorted(verbs)


def test_every_called_moy_import_is_declared_at_the_tables_type():
    table = spec_table.wasm_signatures()
    wrong = ["%s: %s %s, the console registers %s" % (f, v, s, table[v])
             for f, v, s in declared() if s != _wasm(table[v])]
    assert not wrong, "\n".join(wrong)
