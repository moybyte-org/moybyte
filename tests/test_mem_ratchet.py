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
what makes it a ratchet.

Every moy_kalloc states its block's lifetime (native/moy_kernel/memory_lifetimes_2026-12.md,
THE GUARDS, G2): the argument is written at each call, the BRIEF and RUN
claims are pinned per file, and the C library's own allocations only go
down."""

import ast
import os
import re
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (file, function): a refusal the person sees, which stays (section 6).
VERDICTS = {
    ("runtime/editors/editor_handle.py", "__init__"): "the Editor's \"too large\" on open",
    ("runtime/shell/history_router.py", "_autosave_code"): "the idle autosave's \"not now\"",
    ("device/moycore_glue.py", "_p8_pair"): "the PICO-8 launch's verdict",
    ("runtime/run/cart_api.py", "make_layer"): "the cart's None for a layer declined (SPEC.md 6)",
}

HANDLERS = {
    "device/moy_webhost.py": 1,
    "device/moycore_glue.py": 1,
    "device/zero_host.py": 1,
    "device/zero_setup.py": 1,
    "device/zero_svc.py": 2,
    "runtime/apps/artwork.py": 2,
    "runtime/boot/dev_channel.py": 1,
    "runtime/carts/cart_index.py": 1,
    "runtime/carts/moy_carts.py": 3,
    "runtime/carts/moyimg.py": 3,
    "runtime/carts/web_addon.py": 1,
    "runtime/editors/code_layer.py": 1,
    "runtime/editors/text_modes.py": 1,
    "runtime/run/audio_session.py": 2,
    "runtime/shell/console_saves.py": 1,
    "runtime/shell/cover_cache.py": 2,
    "runtime/wm/wm_windowed.py": 3,
}

ALLOCATOR = ("moy_kernel/moy_kmem.c", "moy_kernel/moy_mem.c", "moy_pages/")
# Never in an image: host stand-ins, fuzz drivers and a vendor's test app.
NOT_IMAGE = re.compile(r"(_host\.c|/fuzz_[^/]*\.c|/test_apps/)")

DIRECT = {
    "moy_alloc/modmoy_alloc.c": 7,
    "moy_elf/modmoy_elf.c": 6,
    "moy_flush/moy_flush.c": 4,
    "moy_kernel/moy_devbus.c": 3,
    "moy_net/moy_lora.c": 4,
    "moy_sd/moy_sd.c": 2,
    "moy_wasm/moy_wasm_thread.c": 1,
    "moycore/moycore_lua.c": 2,
    "p4/moy_c6/modmoy_c6.c": 2,
    "p4/moy_ppa/modmoy_ppa.c": 6,
}

# The trees we carry, each fixed where it is made and vendored again.
VENDORED = {
    "moy_wasm/wamr/": (3, "WAMR's esp-idf platform for an image without the fork's "
                          "allocator hook; ours books them (moy_wasm_mem.c)"),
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


# A block moy_kalloc made, named where it is made (`p = moy_kalloc(`, `*r =
# moy_kalloc(`, `s->q = moy_kalloc(`), and handed to heap_caps' own free,
# realloc or size in the same file: the kernel's pool (moy_kernel.h) is a
# private heap inside PSRAM's, so heap_caps would cut its blocks as the PSRAM
# heap's own.
KALLOC_NAMED = re.compile(r"([A-Za-z_][\w>.\-\[\]]*)\s*=\s*(?:\([^()]*\)\s*)?moy_k(?:re)?alloc\(")
HEAP_CAPS_ON = r"\bheap_caps_(?:free|realloc|get_allocated_size)\(\s*%s\s*[,)]"


def heap_caps_on_kalloc(code):
    """The names `code` makes with moy_kalloc and hands to heap_caps."""
    names = {m.group(1) for m in KALLOC_NAMED.finditer(code)}
    return sorted(n for n in names if re.search(HEAP_CAPS_ON % re.escape(n), code))


def test_a_block_moy_kalloc_made_never_goes_to_heap_caps():
    assert heap_caps_on_kalloc("xip_run_t *r = moy_kalloc(sizeof *r, MOY_LIFE_KEPT, F);\n"
                               "heap_caps_free(r);") == ["r"]
    assert heap_caps_on_kalloc("s->q = (char *)moy_kalloc(8, L, F);\n"
                               "memset(s->q, 0, heap_caps_get_allocated_size(s->q));") == ["s->q"]
    assert heap_caps_on_kalloc("p = moy_kalloc(8, L, F);\nmoy_kfree(p);\n"
                               "q = heap_caps_malloc(8, C);\nheap_caps_free(q);") == []
    got = {}
    for rel, path in _native_files((".c", ".h")):
        if rel.startswith(ALLOCATOR):
            continue
        found = heap_caps_on_kalloc(_code(path))
        if found:
            got[rel] = found
    assert not got, ("blocks moy_kalloc made, handed to heap_caps' free, realloc or "
                     "size (file: names): %s. moy_kfree and moy_krealloc take them; "
                     "a block of the region is not heap_caps'" % got)


# -- THE LIFETIMES (native/moy_kernel/memory_lifetimes_2026-12.md, THE GUARDS: G2) ----------

LIVES = ("MOY_LIFE_BOARD", "MOY_LIFE_KEPT", "MOY_LIFE_RUN", "MOY_LIFE_BRIEF")
# Never ours to edit: vendored trees and the stager's copies.
NOT_OURS = re.compile(r"(^|/)(\.staged|wamr)/")
CALL = re.compile(r"\bmoy_k(re)?alloc\s*\(")
HEADER = re.compile(r"^[A-Za-z_][^;{}#]*\(([^;{}]*)\)\s*\{?\s*$", re.M)

# Each file's claims that a block dies with its call (BRIEF) or its run
# (RUN), pinned: a new claim is a reviewed line, since one wrong is the one
# harmful mis-tag (a block really kept), which the on-glass guard catches.
LIFE_CLAIMS = {
    "moy_elf/modmoy_elf.c": (0, 1),
    "moy_gfx/modmoy_gfx.c": (7, 0),
    "moy_input/moy_input_task.c": (1, 0),
    "moy_installer/app/main/installer_screen.c": (1, 0),
    "moy_kernel/moy_kernel.c": (1, 0),
    "moy_net/moy_live_svc.c": (1, 0),
    "moy_net/moy_svc_web.c": (1, 0),
    "moy_net/moy_wifi.c": (1, 0),
    "moy_play/moy_play_stop.c": (1, 0),
    "moy_sd/moy_sd.c": (1, 0),
    "moy_sh/moy_sh_board.c": (0, 1),     # a shell session's: a run
    "moy_sh/moy_sh_store.c": (0, 1),     # a store command's: a run
    "moy_ssh/moy_ssh.c": (0, 2),         # an ssh session's: a run
    "moy_tty/moy_tty_sys.c": (0, 2),     # a terminal session's: a run
    "moy_ui/moy_ui_depth.c": (1, 0),
    "moy_usb/moy_usb_host.c": (1, 0),
    "moy_wasm/modmoy_wasm.c": (1, 5),
    "moy_wasm/moy_wasm_mem.c": (0, 2),   # the runtime platform's blocks: a run
    "moy_wasm/moy_wasm_tlane.c": (0, 1),
    "moy_wasm_web/modmoy_wasm_web.c": (1, 0),
    "moy_world/moy_world.c": (0, 1),     # a world's two blocks: its cart's run
    "moycore/modmoycore.c": (1, 0),
    "moycore/moycore_files.c": (0, 2),
    "moycore/moycore_lua.c": (0, 1),
    "moycore/moycore_moybyte.c": (1, 0),
    "moycore/moycore_run.c": (0, 3),
    "moycore/moycore_world.c": (0, 2),
}

# The C library's allocator in native files, outside the allocator, the
# vendored trees (Lua, Dropbear, a panel vendor's driver) and what no image
# carries (a host build's main): each is a block the PSRAM ledger never
# sees. The count only goes down.
LIBC = re.compile(r"(?<![\w.>])(malloc|calloc|realloc|strdup)\s*\(")
LIBC_NOT_OURS = re.compile(r"(^|/)(host|lua|dropbear|vendor[^/]*)/")
LIBC_ALLOCS = {
    "moycore/moycore_lua.c": 2,     # LIBC_FREES's: Lua's big-block allocator
}


def _native_files(exts=(".c", ".h")):
    native = os.path.join(ROOT, "native")
    for dp, _dn, fn in os.walk(native):
        for f in fn:
            if f.endswith(exts):
                path = os.path.join(dp, f)
                rel = os.path.relpath(path, native).replace(os.sep, "/")
                if not NOT_OURS.search(rel):
                    yield rel, path


def _args(code, at):
    """The top-level arguments of the call whose `(` is at `at`."""
    depth, start, out = 0, at + 1, []
    for i in range(at, len(code)):
        c = code[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                out.append(code[start:i].strip())
                return out
        elif c == "," and depth == 1:
            out.append(code[start:i].strip())
            start = i + 1
    return out


def lifetimes():
    """[(file, line, lifetime argument, enclosing parameters)] of every
    moy_kalloc and moy_krealloc call in native/, its definitions and
    declarations left out."""
    out = []
    for rel, path in _native_files():
        code = _code(path)
        heads = [(m.start(), m.group(1)) for m in HEADER.finditer(code)]
        for m in CALL.finditer(code):
            line = code[:m.start()].count("\n") + 1
            text = code.splitlines()[line - 1]
            if re.search(r"\bvoid\s*\*\s*moy_k(re)?alloc\s*\(", text) or "#define moy_k" in text:
                continue
            args = _args(code, m.end() - 1)
            life = args[2 if m.group(1) else 1] if len(args) > (2 if m.group(1) else 1) else None
            params = ([p for s, p in heads if s < m.start()] or [""])[-1]
            out.append((rel, line, life, params))
    return out


def test_every_moy_kalloc_states_its_lifetime():
    """Every moy_kalloc and moy_krealloc names its block's lifetime: a
    literal MOY_LIFE_*, or the `life` its own function was given (G1 is the
    compiler; this is the call written out)."""
    bad = ["%s:%d %s" % (rel, line, life) for rel, line, life, params in lifetimes()
           if life not in LIVES and not (life == "life" and "moy_life_t life" in params)]
    assert not bad, "moy_kalloc calls with no lifetime of their own: %s" % bad


def test_brief_and_run_claims_are_pinned_per_file():
    got = Counter()
    for rel, _line, life, _p in lifetimes():
        if life in ("MOY_LIFE_BRIEF", "MOY_LIFE_RUN"):
            got[(rel, life)] += 1
    claims = {rel: (got[(rel, "MOY_LIFE_BRIEF")], got[(rel, "MOY_LIFE_RUN")])
              for rel, _l in got}
    assert claims == LIFE_CLAIMS, (
        "BRIEF and RUN claims (file: (brief, run)) now %s, pinned %s. A BRIEF block "
        "is freed before its function returns on every path, a RUN block when its run "
        "ends; pin a new claim here once it is checked." % (claims, LIFE_CLAIMS))


def test_the_c_library_s_allocations_only_go_down():
    got = Counter()
    for rel, path in _native_files(".c"):
        if rel.startswith(ALLOCATOR) or NOT_IMAGE.search("/" + rel) or LIBC_NOT_OURS.search(rel) \
                or rel.startswith(tuple(VENDORED)) or rel.startswith("moy_wasm/core/"):
            continue
        n = len(LIBC.findall(_code(path)))
        if n:
            got[rel] = n
    _ratchet(got, LIBC_ALLOCS, "the C library's allocations in native/")
