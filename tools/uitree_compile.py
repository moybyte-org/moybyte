#!/usr/bin/env python3
"""Compile app modules' pages ahead of time for the C engine
(runtime/uitree/uitree_aot.py; the format is native/moy_uitree/README.md's
"A compiled page").

    tools/uitree_compile.py MODULE... [--out FILE]
    tools/uitree_compile.py --staged MODULES_DIR [--board BOARD_DIR] [--require] [--bare]

Each module is checked as tools/uitree_check.py checks it (every reference
check); each of its page functions is then built on the C engine through the
host's library, lowered, and saved. A page the C engine does not draw yet
(an EngineGap) is skipped and named. The output is a Python module
(`uitree_pages`, frozen into an image beside the modules it compiles) whose
PAGES maps "module.function" to the blob; it is written only when its bytes
change, and the same sources always give the same bytes.

`--staged` is the board build's step (tools/esp32_build_lib.sh,
`moybyte_stage_uitree_pages`): it compiles the console's pages (`SYSTEM`)
that the image stages into MODULES_DIR/uitree_pages.py, then checks the
blobs against the staged copies (`stale`) and leaves each staged page
function no device builds a one-line body (`strip`, `built_on_device`);
the root page of each tree app cart the image is seeded with goes beside
them (`compile_carts`), filed under its main's text, so a console builds
the page of a main anybody edited;
`--board` names the board, and
one with no desk (`has_desk`) carries no page only a desk opens
(`desk_pages`); `--bare` holds each blob unpacked, for the browser's wasm,
which is served gzipped whole. Where the host library cannot be
made (no C compiler), it removes that file, says so in one line and exits
CANNOT_RUN: the image then carries no compiled page and every page builds on
the device. `--require` makes that a failure.
"""

import argparse
import ast
import contextlib
import json
import os
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "runtime", "host"))

try:
    import uitree_check  # noqa: E402  (puts runtime/ on the path)

    import uitree as S  # noqa: E402
    import uitree_aot  # noqa: E402
    import uitree_c  # noqa: E402
    UNABLE = None if uitree_c._New is not None else "the host has no moy_uitree"
except ImportError as e:            # the host library is made by a C compiler
    if __name__ != "__main__":
        raise
    UNABLE = str(e)

# The console's pages the C engine draws: the modules an image's pages are
# compiled from, where the image stages them.
SYSTEM = ("settings_rows", "settings_ui", "saver_ui", "wifi_ui", "setup_ui", "update_ui", "log_ui", "perms_ui", "password_ui",
          "backups_ui",
          "services_ui", "about_ui",
          "web_console_ui", "signin_ui", "pair_home", "secret_page", "tasks_ui", "achievements_ui", "editor_ui", "code_ui", "bar_ui",
          "bar_shape_ui", "wm_strip_ui", "cc_ui", "handbook_app", "getcarts_app", "files_app", "music_app", "music_card",
          "storybook_app", "myart_app", "drawing_pages", "paint_app", "appearance_app", "month_ui",
          "confirm_ui", "pause_ui", "sysmenu_ui", "editor_settings", "editor_music", "editor_sound",
          "editor_blocks", "editor_sprite", "editor_map", "editor_scene", "editor_part",
          "editor_head", "home_ui", "home_bar_ui", "home_strip_ui", "popover_strip_ui", "banner_ui", "overlay_ui",
          "desk_ui")
# ...of which the placed ones: laid out by the engine's layout rule (`uitree_c.CEditorEngine`)
PLACED = ("editor_ui", "code_ui", "bar_ui", "bar_shape_ui", "wm_strip_ui", "editor_music", "editor_sound", "editor_blocks",
          "editor_sprite", "editor_map", "editor_scene", "editor_part", "editor_head",
          "home_bar_ui", "banner_ui", "overlay_ui", "handbook_app")

CANNOT_RUN = 3

# What a blob is built from beyond its page's module: the engine on both sides.
ENGINE_SOURCES = (
    "runtime/uitree/uitree.py", "runtime/uitree/uitree_app.py", "runtime/uitree/uitree_c.py",
    "runtime/uitree/uitree_aot.py", "native/moy_uitree/moy_uitree.h", "native/moy_uitree/moy_uitree_int.h",
    "native/moy_uitree/moy_uitree.c", "native/moy_uitree/moy_uitree_lang.c",
    "native/moy_uitree/moy_uitree_walk.c", "native/moy_uitree/moy_uitree_aot.c")


def fnv(h, data):
    for b in data:
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return h


def source_hash(module_path):
    """FNV-1a over the page's module and the engine's sources, in that order."""
    h = 2166136261
    for p in (module_path,) + tuple(os.path.join(ROOT, f) for f in ENGINE_SOURCES):
        with open(p, "rb") as f:
            h = fnv(h, f.read())
    return h


class Compiled:
    def __init__(self):
        self.pages = {}         # "module.function" -> blob
        self.skipped = []       # (page, why)


def compile_module(target, out):
    """Check `target` (refused whole on any error) and add each page's blob to `out`."""
    res = uitree_check.check(target)
    if res.errors:
        raise SystemExit(res.text())
    mod = sys.modules[res.name[:-3]] if res.name.endswith(".py") else sys.modules[target]
    with open(mod.__file__, encoding="utf-8") as f:
        pages = uitree_check.page_functions(ast.parse(f.read(), mod.__file__))
    for name in pages:
        fn = getattr(mod, name)
        _compile(mod, fn, uitree_aot.key(fn), mod.__name__.rpartition(".")[2] in PLACED, out)


def _compile(mod, fn, page, placed, out):
    """Page function `fn` of `mod` built, lowered and its blob added to
    `out` as `page`, or named there as skipped."""
    src = source_hash(mod.__file__)
    eng = (uitree_c.CEditorEngine if placed else uitree_c.CEngine)(S.decl_of(mod), fn, None, None, None)
    try:
        eng._made()
        eng._build()
        eng.lower(eng.root)
        blob = eng._x.save(uitree_aot.VARIANT, src, uitree_aot.front(eng))
    except (uitree_c.EngineGap, uitree_aot.Refused) as e:
        out.skipped.append((page, str(e)))
        return
    finally:
        eng.forget()
    if not isinstance(blob, bytes):
        raise SystemExit("%s: the store would not save (%s)" % (page, blob))
    out.pages[page] = blob


def tree_cart(folder):
    """Whether cart `folder` is a Python app on the UI tree API whose root
    page can be compiled: its main alone makes it (`player_tree.CartTree`).
    A cart with modules of its own (`lib/`) is none: they change under a main
    that stays as it is."""
    with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as f:
        man = json.load(f)
    return ((man.get("runtime") or "python") == "python" and (man.get("moybyte") or {}).get("type") == "app"
            and "moybyte.uitree" in (man.get("extensions") or ()) and not os.path.isdir(os.path.join(folder, "lib"))
            and (man.get("main") or "main.py").endswith(".py"))


def compile_cart(folder, out):
    """Check the app cart in `folder` (`tree_cart`; refused whole on any
    error) and add its root page's blob to `out`, filed under the text of
    its main (`uitree_aot.cart_key`). The names a console hands a cart are
    not there: a build that asks one of them is no page of its main alone,
    and is refused."""
    res = uitree_check.check(folder)
    if res.errors:
        raise SystemExit(res.text())
    mod = sys.modules["cart:" + res.name[:-3]]
    with open(mod.__file__, "rb") as f:
        text = f.read()
    docs = any(isinstance(t, S.Doc) for t in S.decl_of(mod).state._t.values())
    _compile(mod, mod.build, uitree_aot.cart_key(len(text), zlib.crc32(text)), docs, out)


def compile_carts(target):
    """The root page of every tree app cart a `target` ("device", "web") is
    seeded with (`gen_device_carts.roster`), compiled: a Compiled."""
    import gen_device_carts
    c = Compiled()
    with _building():
        for name in gen_device_carts.roster(target):
            folder = os.path.join(ROOT, "system_carts", name + ".moy")
            if tree_cart(folder):
                compile_cart(folder, c)
    return c


def stale(pages, paths=None):
    """The pages whose blob was made from other sources than the ones here
    (its header's source hash): `paths` maps a module to the file read in
    its place."""
    out = []
    for page, blob in sorted(pages.items()):
        mod = page.rpartition(".")[0]
        path = (paths or {}).get(mod)
        if path is None:
            path = sys.modules[mod].__file__ if mod in sys.modules else __import__(mod).__file__
        if int.from_bytes(blob[12:16], "little") != source_hash(path):
            out.append(page)
    return out


def module_text(c, packed=True):
    lines = ['"""Pages compiled ahead of time by tools/uitree_compile.py: generated, never edited."""',
             "", "PAGES = {"]
    for k in sorted(c.pages):
        lines.append("    %r: %r," % (k, uitree_aot.entry(c.pages[k], packed)))
    lines.append("}")
    return "\n".join(lines) + "\n"


@contextlib.contextmanager
def _building():
    """A page is built in here, never loaded."""
    was = uitree_aot.BLOBS
    uitree_aot.BLOBS = {}
    try:
        yield
    finally:
        uitree_aot.BLOBS = was


def compile_modules(targets):
    c = Compiled()
    with _building():
        for t in targets:
            compile_module(t, c)
    return c


def write(path, text):
    """Write `text` to `path` only when its bytes change (a frozen module's
    build is keyed on its file's time)."""
    old = None
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            old = f.read()
    if old != text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)


def has_desk(board_dir):
    """Whether the board in `board_dir` has a desk: the metric class the
    shell gives its glass (`layout_base.class_of` of board.toml's [panel]
    diagonal_in, which the board's runtime hands the console)."""
    import board_config
    import layout_base
    d = board_config.load(board_dir).get("panel", {}).get("diagonal_in")
    return layout_base.class_of(d) == layout_base.DESK


def desk_pages():
    """The pages only a desk opens: those each module of `SYSTEM` names in
    its `DESK_PAGES`."""
    return set(uitree_aot.key(f) for m in SYSTEM for f in getattr(__import__(m), "DESK_PAGES", ()))


def _pushed(trees):
    """What a `ui.push(page)` reaches in `trees` ({module: its AST}): the
    pages pushed ("module.function", a bare name its own module's) and the
    modules that push one."""
    pages, pushers = set(), set()
    for mod, tree in trees.items():
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "push" and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in ("ui", "S", "uitree") and node.args):
                pushers.add(mod)
                a = node.args[0]
                if isinstance(a, ast.Name):
                    pages.add("%s.%s" % (mod, a.id))
                elif isinstance(a, ast.Attribute) and isinstance(a.value, ast.Name):
                    pages.add("%s.%s" % (a.value.id, a.attr))
    return pages, pushers


def built_on_device(pages, trees):
    """Of the pages compiled (`pages`), the ones a device still builds
    from their function: a page pushed over another (the engine loads a
    blob for the first page alone, uitree_c.CEngine._load) and every page
    of a module that pushes one (the first page is built again when the
    pushed one pops)."""
    pushed, pushers = _pushed(trees)
    return set(k for k in pages if k in pushed or k.rpartition(".")[0] in pushers)


STUB = "raise RuntimeError('compiled page')"


def strip(modules_dir, pages, trees):
    """Each staged module's page functions whose blob the image holds and
    which no device builds (`built_on_device`) left with a body of one
    line (`STUB`): the image carries the blob, and the host the function
    it was compiled from. Returns the pages stubbed."""
    keep = built_on_device(pages, trees)
    mods = set(k.rpartition(".")[0] for k in pages)
    out = []
    for mod, tree in sorted(trees.items()):
        if mod not in mods:
            continue
        path = os.path.join(modules_dir, mod + ".py")
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
        cut = []
        for node in tree.body:
            k = "%s.%s" % (mod, getattr(node, "name", ""))
            if isinstance(node, ast.FunctionDef) and k in pages and k not in keep:
                cut.append(node)
                out.append(k)
        for node in reversed(cut):
            first = node.body[0]
            pad = lines[first.lineno - 1][:first.col_offset]
            lines[first.lineno - 1:node.end_lineno] = [pad + STUB]
        if cut:
            write(path, "\n".join(lines))
    return sorted(out)


def stage(modules_dir, require=False, desk=True, packed=True):
    """Compile SYSTEM's modules staged in `modules_dir` into its
    uitree_pages.py; the build's step. With no `desk`, the pages only a
    desk opens (`desk_pages`) are left out; with no `packed`, each blob is
    held bare (`uitree_aot.entry`)."""
    out = os.path.join(modules_dir, "uitree_pages.py")
    if UNABLE:
        if os.path.exists(out):
            os.remove(out)
        print("uitree pages: %s the compiler cannot run here (%s): this image carries no compiled "
              "page, and every page builds on the device" % ("!!" if require else "--", UNABLE))
        return CANNOT_RUN
    staged = dict((m, os.path.join(modules_dir, m + ".py")) for m in SYSTEM)
    staged = dict((m, p) for m, p in staged.items() if os.path.exists(p))
    c = compile_modules(sorted(staged))
    if not desk:
        for k in desk_pages():
            c.pages.pop(k, None)
    late = stale(c.pages, staged)
    if late:
        raise SystemExit("uitree pages: staged modules differ from the sources compiled: %s"
                         % ", ".join(late))
    carts = compile_carts("device" if packed else "web")
    both = Compiled()
    both.pages = dict(c.pages, **carts.pages)
    write(out, module_text(both, packed))
    trees = {}
    for name in sorted(os.listdir(modules_dir)):
        if name.endswith(".py") and name != "uitree_pages.py":
            with open(os.path.join(modules_dir, name), encoding="utf-8") as f:
                trees[name[:-3]] = ast.parse(f.read(), name)
    cut = strip(modules_dir, c.pages, trees)
    print("uitree pages: %d compiled from %d staged modules%s, %d of the carts', %d B of blobs, into %s; "
          "%d page functions left to the host%s" % (
              len(c.pages), len(staged), "" if desk else " (no desk: no desk page)", len(carts.pages),
              sum(len(b) for b in both.pages.values()), out, len(cut),
              "".join("; skipped %s (%s)" % s for s in c.skipped + carts.skipped)))
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("modules", nargs="*")
    ap.add_argument("--out", help="the uitree_pages module to write (default: print a summary only)")
    ap.add_argument("--staged", metavar="MODULES_DIR",
                    help="compile SYSTEM's modules staged here into its uitree_pages.py")
    ap.add_argument("--board", metavar="BOARD_DIR",
                    help="with --staged: the board the image is for; one with no desk "
                         "(has_desk) carries no desk page")
    ap.add_argument("--require", action="store_true",
                    help="with --staged: a host that cannot compile fails")
    ap.add_argument("--bare", action="store_true",
                    help="with --staged: hold each blob bare, not packed, for an image "
                         "served compressed whole (the browser's wasm)")
    a = ap.parse_args(argv)
    if a.staged:
        if a.modules or a.out:
            ap.error("--staged takes no MODULE and no --out")
        return stage(a.staged, a.require, has_desk(a.board) if a.board else True, not a.bare)
    if not a.modules:
        ap.error("name a MODULE, or --staged")
    if UNABLE:
        raise SystemExit("uitree_compile: cannot run here (%s)" % UNABLE)
    c = compile_modules(a.modules)
    for page, why in c.skipped:
        print("skipped %s: %s" % (page, why))
    total = sum(len(b) for b in c.pages.values())
    print("%d pages, %d bytes" % (len(c.pages), total))
    for k in sorted(c.pages):
        print("  %-40s %6d" % (k, len(c.pages[k])))
    if a.out:
        write(a.out, module_text(c))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
