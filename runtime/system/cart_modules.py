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

A module two consoles play a match on states its number, `"match": "<8 hex
digits>"`: the same for its build of every chip and the wasm one, another
wherever what it computes may be another. A lobby for a file says its host's
(link_file.py), and a guest whose module has another does not play it: the
two would drift apart unseen. A cart that states none is matched by its file
alone.

A module whose wasm build is too slow for a board's wasm tier names
`"wasm": "browser"`: its wasm module runs in the browser alone, and a board
whose chip its `native` does not name refuses it before anything loads
(app_perms.plays_here, the Player's "Needs a faster console." notice).

Where the console's store has no room for the whole cart, Get Carts installs
it without the wasm of the modules it lists a native build of
(cart_index.plan's `console_only`): the console plays its native ones, and
a page given a copy of the cart says the game plays on the console only
(player.py, `_module_left`).

A module that takes a large part of a console's memory once it runs states
it, `"heap": [KB, KB]`: beside its file, what its native build takes in all
(its zeroed data and the blocks it asks for) and the largest block of it, the
loaded module among them. A third number is for one that holds the file it was
opened with: the most of it, counted at the file's own size and as one block; a
fourth, for one that plays with less of it in memory, the least. Its run is then asked
the most the console can make room for, which it reads as
`cfg("opened_kib")`. A fifth is what more a module plays better with (the
PlayStation's translated code): the Player holds that much for its start too
where the console can give it, and the run reads what it got, all of it or 0,
as `cfg("room_kib")`. The Player holds the start to
it before anything loads, as it holds a module's file and screen
(runtime/run/elf_run.py's `footprint`), and refuses one there is no room for
with the notice that names both amounts; the largest block counts only where
the console cannot make it of pages. A chip whose build takes another amount
has its own, `"heaps": {"esp32s3": [KB, KB]}`, read there in place of `heap`
(API level 23; a console below it reads `heap`).

A module that plays faster with the console away says `"start": "own"`: a
P4 restarts into the one game, without Python and with the chip's whole
cache, and back to where the player was (runtime/run/game_boot.py). Every
other console plays it as any module (API level 26; one below it reads
nothing).

A module whose system has other buttons than the cart's `buttons` lists its
own, `"buttons": ["select", "start"]`, and `"faces": "CBYA"` says what the
touch pad's A, B, X and Y print: a letter each, or a circle, cross, triangle
or square (runtime/shell/touch_pad.py's _SHAPES), and its own letter for what
it cannot print. A console below API level 32 reads the cart's `buttons`.
"""

import json

# A module's fields (tools/api_level.py's manifest table holds them).
FIELDS = ("types", "native", "memory", "wasm", "match", "heap", "heaps", "start", "buttons", "faces")

# The buttons a cart lists, from the seventh of cart_api.CART_BUTTONS on.
BUTTONS = ("run", "x", "y", "l", "r", "select", "start")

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
                if m.get("start") == "own":
                    run["start"] = "own"
                if isinstance(m.get("buttons"), list):
                    run["buttons"] = _buttons(m["buttons"])
                if isinstance(m.get("faces"), str) and len(m["faces"]) == 4:
                    run["faces"] = m["faces"]
                if m.get("match"):
                    run["match"] = _number(m["match"])
                heap = _chips(m.get("heaps")) or m.get("heap")
                if heap:
                    run["heap"] = _heap(heap)
                return run
    return None


def _buttons(names):
    """A module's `buttons` as a run's mask, a bit at each one's place in
    SPEC.md 7.3's order."""
    return sum(1 << (6 + i) for i, n in enumerate(BUTTONS) if n in names)


def _number(text):
    """A manifest's `match` as its number; 0 for what is none."""
    try:
        return int(str(text), 16) & 0xFFFFFFFF
    except ValueError:
        return 0


def _chips(heaps):
    """What a manifest's `heaps` says for the chip this console's native
    modules are built for, None for nothing."""
    try:
        import moy_elf
        return heaps.get(moy_elf.CHIP)
    except (ImportError, AttributeError):
        return None


def _heap(got):
    """A manifest's `heap` in bytes, (total, largest block, the most of the
    opened file, the least, what more it plays better with); None for what is
    none."""
    try:
        got = [int(n) * 1024 for n in got]
        total, block, most, least, more = got[:5] + [0, 0, None, 0][len(got) - 1:]
        return total, block, most, most if least is None else least, more
    except (TypeError, ValueError):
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
