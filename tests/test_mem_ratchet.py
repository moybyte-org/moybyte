"""The PSRAM ledger's ratchet (native/moy_kernel/memory_budget.md section 7): two
pinned counts that may only go down, per file, so the failure names where a
new one came from.

  MemoryError handlers in runtime/ and device/, outside the verdict sites:
    each is a place that answers a shortage on its own, which the ledger's one
    eviction path replaces (section 6). A verdict site is a refusal the person
    sees once the caches are gone, and stays.
  PSRAM allocations and frees in native/ outside the allocator's files
    (native/moy_kernel/moy_kmem.c, moy_mem.c and native/moy_pages): any
    heap_caps_ allocation or free, and a pthread stack_alloc_caps, each a
    block the ledger cannot see. The vendored trees we carry have their own
    pins, with their reasons.

And one count that is pinned where it stands: the C library's free() in a
native file that takes blocks from moy_kalloc. moy_kalloc books its blocks in
the ledger and moy_kfree unbooks them; a free() leaves the entry behind, which
the ledger counts as `stale` when the address is made again.

A count that went down fails too, until its pin is lowered to it: that is
what makes it a ratchet."""

import ast
import os
import re
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (file, function): a refusal the person sees, which stays (section 6).
VERDICTS = {
    ("runtime/editors/editor_handle.py", "__init__"): "the Editor's \"too large\" on open",
    ("runtime/shell/history_router.py", "_autosave_code"): "the idle autosave's \"not now\"",
    ("device/moycore_glue.py", "_p8_for"): "the PICO-8 launch's verdict",
}

HANDLERS = {
    "device/desktop_spine.py": 1,
    "device/moy_webhost.py": 1,
    "device/moycore_glue.py": 2,
    "device/zero_host.py": 1,
    "device/zero_setup.py": 1,
    "device/zero_svc.py": 2,
    "runtime/apps/artwork.py": 2,
    "runtime/boot/dev_channel.py": 1,
    "runtime/carts/cart_index.py": 1,
    "runtime/carts/moy_carts.py": 3,
    "runtime/carts/moyimg.py": 4,
    "runtime/carts/web_addon.py": 1,
    "runtime/editors/code_layer.py": 1,
    "runtime/editors/text_modes.py": 1,
    "runtime/run/audio_session.py": 2,
    "runtime/run/player_diag.py": 1,
    "runtime/shell/console.py": 1,
    "runtime/shell/console_saves.py": 1,
    "runtime/shell/cover_cache.py": 2,
    "runtime/shell/screens.py": 1,
    "runtime/system/wallpaper.py": 1,
    "runtime/toolkit/moybuf.py": 2,
    "runtime/wm/wm_overlays.py": 3,
    "runtime/wm/wm_paint.py": 1,
    "runtime/wm/wm_windowed.py": 4,
}

ALLOCATOR = ("moy_kernel/moy_kmem.c", "moy_kernel/moy_mem.c", "moy_pages/")
# Never in an image: host stand-ins, fuzz drivers and a vendor's test app.
NOT_IMAGE = re.compile(r"(_host\.c|/fuzz_[^/]*\.c|/test_apps/)")

DIRECT = {
    "moy_alloc/modmoy_alloc.c": 7,
    "moy_elf/modmoy_elf.c": 23,
    "moy_elf/moy_os.c": 5,
    "moy_elf/moy_os_proc.c": 2,
    "moy_flush/moy_flush.c": 4,
    "moy_kernel/moy_devbus.c": 3,
    "moy_net/moy_lora.c": 4,
    "moy_sd/moy_sd.c": 2,
    "moy_wasm/moy_wasm_thread.c": 1,
    "moycore/moycore_lua.c": 4,
    "p4/moy_c6/modmoy_c6.c": 3,
    "p4/moy_ppa/modmoy_ppa.c": 6,
}

# The trees we carry, each fixed where it is made and vendored again.
VENDORED = {
    "moy_wasm/wamr/": (3, "WAMR's esp-idf platform, until the fork's platform hook "
                          "books its blocks (native/moy_wasm/README.md)"),
    "moy_elf/elf_loader/": (2, "the ELF loader's adapter: a loaded image's text and data"),
}

# A free() the file pairs with its own C-library allocation, never with
# moy_kalloc.
LIBC_FREES = {
    "moycore/moycore_lua.c": (2, "Lua's big-block allocator (libc realloc) and the "
                                 "host's chunk (posix_memalign)"),
}

KALLOC = re.compile(r"\bmoy_k(?:re)?alloc\(")
LIBC_FREE = re.compile(r"(?<![\w.>])free\(")

CALLS = re.compile(r"\b(heap_caps_(?:malloc|calloc|realloc|aligned_alloc|aligned_calloc"
                   r"|malloc_prefer|calloc_prefer|realloc_prefer|free|aligned_free)"
                   r"|stack_alloc_caps)\b")


def _names(t):
    return [e.id if isinstance(e, ast.Name) else getattr(e, "attr", None)
            for e in (t.elts if isinstance(t, ast.Tuple) else [t])]


def handlers():
    """Counter of (file, innermost function) -> MemoryError handlers."""
    out = Counter()
    for top in ("runtime", "device"):
        for dp, _dn, fn in os.walk(os.path.join(ROOT, top)):
            for f in fn:
                if not f.endswith(".py"):
                    continue
                path = os.path.join(dp, f)
                rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
                with open(path, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read())

                def walk(node, func):
                    for ch in ast.iter_child_nodes(node):
                        if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            walk(ch, ch.name)
                            continue
                        if (isinstance(ch, ast.ExceptHandler) and ch.type is not None
                                and "MemoryError" in _names(ch.type)):
                            out[(rel, func)] += 1
                        walk(ch, func)
                walk(tree, "<module>")
    return out


def _code(path):
    with open(path, errors="replace") as fh:
        text = fh.read()
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def direct():
    """Counter of native file -> direct PSRAM allocations and frees."""
    out = Counter()
    native = os.path.join(ROOT, "native")
    for dp, _dn, fn in os.walk(native):
        for f in fn:
            if not f.endswith((".c", ".h")):
                continue
            path = os.path.join(dp, f)
            rel = os.path.relpath(path, native).replace(os.sep, "/")
            if rel.startswith(ALLOCATOR) or NOT_IMAGE.search("/" + rel):
                continue
            n = len(CALLS.findall(_code(path)))
            if n:
                out[rel] = n
    return out


def _ratchet(got, pinned, what):
    up = {k: (n, pinned.get(k, 0)) for k, n in got.items() if n > pinned.get(k, 0)}
    down = {k: (got.get(k, 0), n) for k, n in pinned.items() if got.get(k, 0) < n}
    assert not up, ("%s grew (file: now, pinned): %s. Take the block through the PSRAM "
                    "ledger (native/moy_kernel/moy_mem.h) instead; the count only goes "
                    "down." % (what, up))
    assert not down, ("%s went down (file: now, pinned): %s. Lower its pin in "
                      "tests/test_mem_ratchet.py to what it is now." % (what, down))


def test_memory_error_handlers_only_go_down():
    got = handlers()
    for site in VERDICTS:
        assert got.pop(site, 0) > 0, "a verdict site with no handler left: %s" % (site,)
    per_file = Counter()
    for (rel, _func), n in got.items():
        per_file[rel] += n
    _ratchet(per_file, HANDLERS, "MemoryError handlers outside the verdict sites")


def test_direct_psram_allocations_only_go_down():
    got = direct()
    for prefix, (pin, _why) in VENDORED.items():
        n = sum(v for k, v in list(got.items()) if k.startswith(prefix))
        for k in [k for k in got if k.startswith(prefix)]:
            del got[k]
        _ratchet({prefix: n}, {prefix: pin}, "the vendored %s's PSRAM calls" % prefix)
    _ratchet(got, DIRECT, "direct PSRAM allocations and frees outside the allocator")


def test_a_file_that_takes_from_moy_kalloc_frees_through_moy_kfree():
    native = os.path.join(ROOT, "native")
    got = Counter()
    for dp, _dn, fn in os.walk(native):
        for f in fn:
            if not f.endswith(".c"):
                continue
            path = os.path.join(dp, f)
            rel = os.path.relpath(path, native).replace(os.sep, "/")
            if rel.startswith(ALLOCATOR) or NOT_IMAGE.search("/" + rel) \
                    or rel.startswith(tuple(VENDORED)) or rel.startswith("moy_wasm/core/"):
                continue
            code = _code(path)
            if KALLOC.search(code):
                n = len(LIBC_FREE.findall(code))
                if n:
                    got[rel] = n
    pinned = {k: n for k, (n, _why) in LIBC_FREES.items()}
    assert got == pinned, (
        "free() in a file that takes from moy_kalloc (file: count): %s, pinned %s. A "
        "block moy_kalloc made goes back through moy_kfree, which unbooks it from "
        "the PSRAM ledger; free() leaves its entry stale." % (dict(got), pinned))
