"""A compiled cart's modules: one cart, a module for each type it opens.

A cart's manifest names them (`"moybyte": {"modules": {"gbc": {"types":
["application/x-gameboy-color-rom"], "native": ["esp32s3"]}}}`), each a
`<stem>.wasm` and its `<stem>.<chip>.elf` beside the cart's main, and lists
their types in its `handles`, so the console routes a file of one to it
(runtime/system/intents.py). Opened with such a file, the cart runs that
module as its main, on the chips the module names, the file reading as its
own `open.<ext>` (moy_store_base.run_writable, native/moy_store/moy_files.h's
A FOLDER GRANT) and the file's name, without its folder, as the run's
`cfg("opened")` (runtime/run/player.py), its wasm module's memory its own
`memory` where it names one, else the cart's. The cart's own main is what
runs from the launcher: a library, say, which opens a file with
`moybyte.open_with`. The module's run then takes the main's place, and left
by its own door (the pause card's Quit, the stop card's Home, its `quit()`)
it ends at the main, run again (`follows`, `Spine.end_run`); a file another
app opened ends where that app's opens end.

A module whose wasm build is too slow for a board's wasm tier names
`"wasm": "browser"`: its wasm module runs in the browser alone, and a board
whose chip its `native` does not name refuses it before anything loads
(app_perms.plays_here, the Player's "Needs a faster console." notice).
"""

import json

# A module's fields (tools/api_level.py's manifest table holds them).
FIELDS = ("types", "native", "memory", "wasm")

# A module's run that took the place of its cart's own main carries this
# mark: left by its own door, it ends at that main (`Spine.end_run`).
FROM_MAIN = "from_main"


def modules(cart):
    """The cart's modules, {stem: {"types": [...], "native": [...]}}, from its
    manifest; {} for none."""
    path = (cart or {}).get("path")
    if not path:
        return {}
    try:
        with open(path + "/manifest.json") as f:
            man = json.load(f)
    except (OSError, ValueError):
        return {}
    ven = man.get("moybyte") or {}
    got = ven.get("modules")
    return got if isinstance(got, dict) else {}


def run_of(cart, mime, path):
    """`cart` as it runs opened with the file at `path` of type `mime`: a
    copy whose main is the module that opens the type, or None where none
    does."""
    from intents import matches
    for stem, m in modules(cart).items():
        if not isinstance(m, dict):
            continue
        for t in m.get("types") or ():
            if matches(t, mime):
                run = dict(cart)
                run["main"] = stem + ".wasm"
                run["native"] = list(m.get("native") or ())
                run["opened"] = path
                if m.get("memory"):
                    run["memory"] = int(m["memory"])
                if m.get("wasm") == "browser":
                    run["wasm"] = "browser"
                return run
    return None


def follows(run, front):
    """`run`, a module's, taking the place of `front`, the run on screen:
    marked FROM_MAIN where `front` is its cart's own main, or a module's
    run that took that main's place (a match's start runs the module
    again)."""
    if front is not None and front.get("path") == run.get("path") \
            and (not front.get("opened") or front.get(FROM_MAIN)):
        run[FROM_MAIN] = True
    return run


def main_of(run, carts):
    """The cart among `carts` whose main a run marked FROM_MAIN ends at,
    None for any other run."""
    if not run or not run.get(FROM_MAIN):
        return None
    path = run.get("path")
    for c in carts:
        if c.get("path") == path and not c.get("opened"):
            return c
    return None
