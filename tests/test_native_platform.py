"""The native platform layer's guard (docs/history/refactor_2026-11.md, phase 1).

Our C decides what it is built for, reads the clock, makes a lock, allocates,
starts a task and names an optional symbol through one owner each:

  native/moy_kernel/moy_platform.[ch]  the board probe and what it has, the clock, the mutex
  native/moy_kernel/moy_join.h      every pthread join, once its thread has ended
  native/moy_kernel/moy_kmem.[ch]   every allocation, its placement in its flags
  native/moy_kernel/moy_tasks.[ch]  every task, one table, one spawn and its delete
  the owning module's header        an optional symbol's declaration; the
                                    consumer writes `#pragma weak X`

A raw use anywhere else is a second copy of the decision, and copies drift.
The allowlist names each exception and why it stays; an entry whose file no
longer has the use fails too, so the list only shrinks.
"""

import fnmatch
import os
import re

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "native")

# Trees we carry but do not write: their own makers' decisions.
VENDORED = (
    "moy_audio/libmoy/", "moy_gfx/libmoy/", "moy_wasm/wamr/", "moy_lua/lua/",
    "moy_ssh/dropbear/", "moy_elf/elf_loader/", "moy_sh/dash/", "moy_net/mbedtls/",
    "moy_net/monocypher/", "moy_media/minimp3", "moy_uitree/tjpgd", "p4/moy_dsi/vendor",
)

# Headers of ours inside a carried tree (native/moy_lua/lua/MODIFICATIONS.md
# item 7): they own the symbols they declare as any header of ours does.
OWN_IN_VENDORED = ("moy_lua/lua/lrom.h",)

RULES = {
    "probe": re.compile(r'__has_include\s*\(\s*["<]esp_heap_caps\.h'),
    "clock": re.compile(r"\besp_timer_get_time\s*\(|\bclock_gettime\s*\(\s*CLOCK_MONOTONIC"),
    "mutex": re.compile(r"\b(xSemaphoreCreate\w*|pthread_mutex_init|sem_init)\s*\("),
    "alloc": re.compile(r"\b(heap_caps_(?!get_)\w*alloc\w*|malloc|calloc|realloc|aligned_alloc)"
                        r"\s*\("),
    "task": re.compile(r"\bxTaskCreate\w*\s*\(|\bvTaskDelete(WithCaps)?\s*\("),
    # ESP-IDF's pthread_join wakes on any notification of its caller's task
    # and deletes the thread as it stands (moy_join.h).
    "join": re.compile(r"\bpthread_join\s*\("),
    # The caps of "internal SRAM" spelled out: on a P4 they reach the LP SRAM
    # too (moy_kmem.h's MOY_KMEM_SRAM_CAPS).
    "sram": re.compile(r"MALLOC_CAP_INTERNAL\s*\|\s*MALLOC_CAP_8BIT"
                       r"|MALLOC_CAP_8BIT\s*\|\s*MALLOC_CAP_INTERNAL"),
    # A declaration made weak, the attribute after it or before it, or a macro
    # that spells the attribute (a weak DEFINITION, a default an owner may
    # replace, is the owner's own).
    "weak": re.compile(r"__attribute__\s*\(\(\s*weak\s*\)\)\s*;"
                       r"|^[ \t]*__attribute__\s*\(\(\s*weak\s*\)\)[^;{}#]*;"
                       r"|#define\s+\w+\s+__attribute__\s*\(\(\s*weak\s*\)\)", re.M),
}

OWNERS = {
    "probe": ("moy_kernel/moy_platform.h",),
    "clock": ("moy_kernel/moy_platform.h",),
    "mutex": ("moy_kernel/moy_platform.h", "moy_kernel/moy_platform.c"),
    "alloc": ("moy_kernel/moy_kmem.h", "moy_kernel/moy_kmem.c"),
    "task": ("moy_kernel/moy_tasks.c",),
    "join": ("moy_kernel/moy_join.h",),
    "sram": ("moy_kernel/moy_kmem.h",),
    "weak": (),
}

HARNESS = "a host test harness: never in an image"
FLUSH = ("the panel flush: tests/moy_flush_harness compiles it with no board, "
         "stubbing the clock and the semaphores")
P4 = "the P4 silicon tier (native/p4): its drivers own their DMA and locks"

# (glob, rule): why it stays raw.
ALLOWED = {
    ("*/fuzz_*.c", "alloc"): HARNESS,
    ("*/*_host.c", "alloc"): HARNESS,
    ("*/host/*.c", "alloc"): HARNESS,
    ("moy_flush/*", "clock"): FLUSH,
    ("moy_flush/*", "mutex"): FLUSH,
    ("moy_flush/*", "alloc"): FLUSH,
    ("moy_flush/*", "task"): FLUSH,
    ("p4/*", "clock"): P4,
    ("p4/*", "mutex"): P4,
    ("p4/*", "alloc"): P4,
    ("p4/moy_c6/*", "task"): "the C6 driver's transmit task",
    ("moy_sh/moy_sh_cmds.c", "clock"):
        "built under dash's shim, whose macros collide with the FreeRTOS headers "
        "moy_platform.h brings",
    ("moy_alloc/modmoy_alloc.c", "alloc"):
        "the DMA buffer allocator: the caller's caps are the allocation",
    ("moy_alloc/modmoy_alloc.c", "sram"):
        "a buffer's registry node: read once a buffer, any internal heap serves it",
    ("moy_kernel/moy_devbus.c", "alloc"): "a bus transfer's DMA bounce buffer",
    ("moy_pages/moy_pages_esp.c", "alloc"):
        "a block's runs, 64 KB-aligned PSRAM heap blocks",
    ("moy_net/moy_lora.c", "alloc"): "the radio's SPI transfer buffers, DMA-capable",
    ("moy_sd/moy_sd.c", "alloc"): "the card's bounce buffer, in the caps the host's DMA takes",
    ("moy_elf/modmoy_elf.c", "alloc"): "a program's memory: aligned to its sandbox's unit",
    ("moycore/moycore_lua.c", "alloc"):
        "the Lua state's allocator over its own pool (lua_Alloc's realloc contract)",
    ("moy_elf/moy_os.c", "mutex"):
        "a compiled program's pthread and semaphore calls, which it creates and owns",
    ("moy_elf/moy_rows565.c", "mutex"): "a binary semaphore: the DMA interrupt's done signal",
    ("moy_audio/moy_aud_out.c", "mutex"):
        "made at start and deleted at stop: NULL is the stopped output",
    ("moy_net/moy_lora.c", "mutex"): "the radio's lock is taken with a timeout",
    ("moy_net/moy_seal.c", "mutex"): "made in PSRAM: its control block spends no internal SRAM",
    ("moy_sh/moy_sh_board.c", "mutex"): "a runner's hand-off: binary semaphores and a condition",
    ("moy_store/moy_kvfs.c", "mutex"): "a binary semaphore: the esp_timer task's done signal",
    ("moy_usb/moy_usb_host.c", "mutex"): "a binary semaphore: the host task's done signal",
    ("moy_usbdisk/moy_usbdisk.c", "mutex"): "a binary semaphore: the task's done signal",
    ("moy_wasm/modmoy_wasm.c", "mutex"): "binary semaphores: a session's hand-offs",
    ("moy_sh/moy_sh_board.c", "join"): "the host's runner, its #else of MOY_ON_BOARD",
    ("moy_wasm/moy_wasm_tlane.c", "task"): "deletes a pthread's task hung inside a call",
    ("moy_kernel/moy_kernel.c", "task"):
        "mp_task: the esp32 port's own task, pinned as the port starts it",
    ("moy_app/moy_app_wasm.c", "weak"):
        "the toolkit's wasm rows, which tools/gen_os/app.py declares weak (UI_WEAK) "
        "in moy_app_wasm_rows.h",
    ("moy_gfx/modmoy_gfx.c", "weak"): "esp_native_code_free_all is MicroPython's, no header of ours",
    ("moy_kernel/modmoy_guard.c", "weak"):
        "moybyte_gc_pause is the patched collector's (tools/patch_gc_meters.py)",
    ("moy_kernel/moy_loop_board.c", "weak"):
        "moybyte_gc_pause is the patched collector's (tools/patch_gc_meters.py)",
}


def _ours():
    for dp, _dn, fn in os.walk(ROOT):
        for f in sorted(fn):
            if f.endswith((".c", ".h")):
                rel = os.path.relpath(os.path.join(dp, f), ROOT).replace(os.sep, "/")
                if not any(v in rel for v in VENDORED):
                    yield rel


def _code(rel):
    with open(os.path.join(ROOT, rel), errors="replace") as fh:
        text = fh.read()
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def _allowed(rel, rule):
    return next((k for k in ALLOWED if k[1] == rule and fnmatch.fnmatch(rel, k[0])), None)


def test_the_platform_has_one_owner_per_decision():
    bad, used = [], set()
    for rel in _ours():
        code = _code(rel)
        for rule, rx in RULES.items():
            n = len(rx.findall(code))
            if not n or rel in OWNERS[rule]:
                continue
            key = _allowed(rel, rule)
            if key is None:
                bad.append("%s: %d raw %s use(s)" % (rel, n, rule))
            else:
                used.add(key)
    assert not bad, "outside the platform layer (tests/test_native_platform.py):\n" + "\n".join(bad)
    stale = sorted(set(ALLOWED) - used)
    assert not stale, "allowlist entries with nothing left to allow: %s" % stale


def _typedef_name(st):
    m = re.match(r"^typedef\s[^(]*\(\s*\*\s*(\w+)\s*\)", st) or re.match(r"^typedef\s.*?\b(\w+)$", st)
    return m.group(1) if m else None


def _header_decls():
    """Every prototype, extern and typedef our headers declare, by name: one
    line each."""
    decls = {}
    for rel in list(_ours()) + list(OWN_IN_VENDORED):
        if not rel.endswith(".h"):
            continue
        code = re.sub(r'extern "C" \{|#if\w* (?:defined\()?__cplusplus\)?\s*\}\s*#endif', "",
                      _code(rel))
        # A directive goes whole, its continuation lines with it.
        code = re.sub(r"^[ \t]*#(?:\\\n|[^\n])*", "", code, flags=re.M)
        depth, cur = 0, []
        for ch in code:
            if ch == "{":
                depth, cur = depth + 1, []
            elif ch == "}":
                depth, cur = depth - 1, []
            elif depth == 0 and ch == ";":
                st = " ".join("".join(cur).split())
                cur = []
                m = (re.match(r"^(?:extern\s+)?[\w\s\*]*?\b(\w+)\s*\(", st)
                     or re.match(r"^extern\s[^(]*?\b(\w+)\s*(\[[^\]]*\])?$", st))
                if st.startswith("typedef"):
                    m = _typedef_name(st)
                    if m:
                        decls.setdefault(m, {})[os.path.basename(rel)] = st + ";"
                elif m and not st.startswith("static"):
                    decls.setdefault(m.group(1), {})[os.path.basename(rel)] = st + ";"
            elif depth == 0:
                cur.append(ch)
    return decls


FOREIGN_WEAK = {
    # FatFs (MicroPython's lib/oofatfs), where an image builds the FAT VFS.
    "f_mount", "f_open", "f_read", "f_write", "f_close", "f_lseek", "f_stat", "f_opendir",
    "f_readdir", "f_closedir", "f_mkdir", "f_unlink", "f_rename", "f_chdir",
    "f_move", "f_settle", "f_untwin",       # tools/patch_fatfs_move.py's, in its ff.h
    # MicroPython's own, put there by our patches: patch_native_lines, patch_socket_wait.
    "mp_native_go", "moy_socket_waits",
}

UNGATED = re.compile(r'(?P<pre>[^\n]*\n)#include "(?P<h>[\w.]+)"\n#pragma weak')


def _module(rel):
    parts = rel.split("/")
    return "/".join(parts[:2]) if parts[0] == "p4" else parts[0]


HEADERS = {os.path.basename(rel): _module(rel) for rel in _ours() if rel.endswith(".h")}

# The header, and where it needs one the build may lack, that one too.
GATED = re.compile(r'#if __has_include\("([\w.]+)"\)(?: && __has_include\("[\w./]+"\))?\n'
                   r'#include "\1"\n#else\n(.*?)\n#endif\n', re.S)


def test_an_optional_symbol_is_declared_by_its_owner():
    """`#pragma weak X` names a symbol its owner's header declares. Where the
    owner is another module than the kernel (one an image denies, or a host,
    unix, browser or cart build leaves out), the consumer includes the header
    when it is there and otherwise keeps the owner's declaration, word for
    word: this test is what keeps that copy generated from the header."""
    decls = _header_decls()
    bad = []
    for rel in _ours():
        code = _code(rel)
        for sym in re.findall(r"#pragma weak (\w+)", code):
            if sym not in decls and sym not in FOREIGN_WEAK:
                bad.append("%s: #pragma weak %s, which no header of ours declares" % (rel, sym))
        for m in UNGATED.finditer(code):
            header = m.group("h")
            owner = HEADERS.get(header)
            if (not m.group("pre").startswith("#if __has_include") and owner is not None
                    and owner not in ("moy_kernel", _module(rel))):
                bad.append("%s: #pragma weak after %s, a module another build may not have, "
                           "ungated" % (rel, header))
        for m in GATED.finditer(code):
            header = m.group(1)
            for line in m.group(2).split("\n"):
                st = " ".join(line.split())
                if st.startswith("typedef"):
                    name = _typedef_name(st.rstrip(";"))
                else:
                    name = re.match(r"^(?:extern\s+)?[\w\s\*]*?\b(\w+)\s*[(\[;]", st)
                    name = name.group(1) if name else None
                own = decls.get(name, {}).get(header) if name else None
                if own != st:
                    bad.append("%s: %r is not %s's declaration (%r)" % (rel, st, header, own))
    assert not bad, "\n".join(bad)


INCLUDES = {os.path.basename(rel): rel for rel in _ours()}


def _brings_platform(rel, seen):
    """Whether `rel` includes moy_platform.h, itself or through a header of ours."""
    for h in re.findall(r'^[ \t]*#include "([\w.]+)"', _code(rel), re.M):
        if h == "moy_platform.h":
            return True
        inc = INCLUDES.get(h)
        if inc is not None and inc not in seen:
            seen.add(inc)
            if _brings_platform(inc, seen):
                return True
    return False


def test_a_file_that_asks_for_psram_has_the_answer():
    """MOY_HAS_PSRAM is moy_platform.h's, and it is defined only where it holds:
    a file that tests it without that header reads it unset and gives a PSRAM
    board the no-PSRAM sizes and placements without a word. Each file that
    tests it includes moy_platform.h, itself or through a header of ours,
    before its first test."""
    bad = []
    for rel in _ours():
        if rel == "moy_kernel/moy_platform.h":
            continue
        code = _code(rel)
        m = re.search(r"^[ \t]*#[ \t]*(?:if|ifdef|ifndef|elif)\b[^\n]*\bMOY_HAS_PSRAM\b", code, re.M)
        if m is None:
            continue
        head = code[:m.start()]
        includes = re.findall(r'^[ \t]*#include "([\w.]+)"', head, re.M)
        if "moy_platform.h" in includes:
            continue
        if not any(INCLUDES.get(h) and (h == "moy_platform.h"
                                        or _brings_platform(INCLUDES[h], {INCLUDES[h]}))
                   for h in includes):
            bad.append(rel)
    assert not bad, "tests MOY_HAS_PSRAM without moy_platform.h: %s" % bad


def test_the_sram_caps_name_the_l2_sram_alone_on_a_p4():
    """MOY_KMEM_SRAM_CAPS adds MALLOC_CAP_DMA on a P4 because IDF's P4 heap
    table makes both L2 SRAM types DMA-capable (MALLOC_L2MEM_BASE_CAPS) and
    the SPM not (the LP SRAM's row, below the patch's context, has no DMA
    either). The low SRAM's row is ours, in the patch the build applies."""
    patch = os.path.join(os.path.dirname(ROOT), "patches", "p4_heap_low_sram_priority.patch")
    rows = {}
    with open(patch) as fh:
        for line in fh:
            m = re.match(r'^([+ ])\s*\[SOC_MEMORY_TYPE_(\w+)\]\s*=\s*\{\s*"\w+",\s*\{(.*)\}\}', line)
            if m:
                rows.setdefault(m.group(2), m.group(3))
    assert "MALLOC_L2MEM_BASE_CAPS" in rows["RETENT_MEM"]
    assert "MALLOC_L2MEM_BASE_CAPS" in rows["L2MEM"]
    assert "MALLOC_CAP_DMA" not in rows["SPM"] and "MALLOC_L2MEM_BASE_CAPS" not in rows["SPM"]
    with open(os.path.join(ROOT, "moy_kernel", "moy_kmem.h")) as fh:
        kmem = fh.read()
    assert "MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT | MALLOC_CAP_DMA" in kmem
