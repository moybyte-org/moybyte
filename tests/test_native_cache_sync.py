"""Every cache sync our C makes on a P4 runs under ESP-IDF's cache sync lock
(esp_cache_msync's, which esp_cache_sync_ops_enter_critical_section takes).

The P4's cache has ONE sync engine (CACHE_SYNC_MAP/ADDR/SIZE/CTRL) for both
cores, and ESP-IDF drives it from either one, ISRs included. A ROM or LL sync
that skips the lock can meet the other core's halfway and run with its map and
size; an invalidate then drops every dirty line of the L1 D-cache, the stacks'
with them. The ELF loader's whole-cache syncs did, on every module load, and
the P4 panicked in its U-mode sweep (native/moy_elf/patches/moybyte.patch,
fix 6). esp_cache_msync is the door; a raw call is allowed only inside the lock.

What a P4 compiles is what is checked: each source the C preprocessor runs
with the P4's switches (its includes left out), so a call in a branch for
another chip is not one, and comments are gone. ROUTING, so a grep is right.

The tests at the end hold the other half of a module's text on RISC-V: a
fence.i between its relocation and its first instruction on the P4, and on
the C3, whose modules run in place, between the I-cache lines dropped over
the extent and its first instruction."""

import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRS = ("native", "device", "firmware")
SYNC = re.compile(r"\b(Cache_(?:WriteBack|Invalidate|Clean|Sync)\w*"
                  r"|cache_ll_\w*(?:writeback|invalidate|clean)\w*"
                  r"|cache_hal_(?:writeback|invalidate)\w*)\s*\(")
ENTER = "esp_cache_sync_ops_enter_critical_section"
EXIT = "esp_cache_sync_ops_exit_critical_section"
WORD = re.compile(r"\b(%s|%s)\s*\(|%s" % (ENTER, EXIT, SYNC.pattern))
P4 = ("CONFIG_IDF_TARGET_ESP32P4=1", "CONFIG_SPIRAM=1", "CONFIG_ELF_LOADER_LOAD_PSRAM=1",
      "SOC_CACHE_INTERNAL_MEM_VIA_L1CACHE=1", "SOC_CACHE_WRITEBACK_SUPPORTED=1",
      "SOC_CACHE_FREEZE_SUPPORTED=1", "MOY_ON_BOARD=1", "MOY_OS_UMODE=1",
      "ESP_IDF_VERSION_VAL(a,b,c)=(((a)<<16)|((b)<<8)|(c))",
      "ESP_IDF_VERSION=ESP_IDF_VERSION_VAL(5,5,6)")
INCLUDE = re.compile(r"^\s*#\s*include\b.*$", re.M)

CC = shutil.which("cc") or shutil.which("gcc")
pytestmark = pytest.mark.skipif(CC is None, reason="no C preprocessor (cc) on this host")


def p4_text(source):
    """`source` as a P4 build preprocesses it, without its includes."""
    r = subprocess.run([CC, "-E", "-P", "-undef", "-nostdinc", "-x", "c", "-"]
                       + ["-D" + d for d in P4],
                       input=INCLUDE.sub("", source), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def unlocked(text):
    """The sync calls in `text` made outside the lock."""
    held, bad = False, []
    for m in WORD.finditer(text):
        if m.group(1) == ENTER:
            held = True
        elif m.group(1) == EXIT:
            held = False
        elif not held:
            bad.append(m.group(2))
    return bad


def _sources():
    for top in DIRS:
        for d, subdirs, files in os.walk(os.path.join(ROOT, top)):
            subdirs[:] = [s for s in subdirs if not s.startswith(".")]
            for name in files:
                if name.endswith((".c", ".h", ".cpp")):
                    path = os.path.join(d, name)
                    with open(path, encoding="utf-8", errors="replace") as f:
                        text = f.read()
                    if SYNC.search(text):
                        yield os.path.relpath(path, ROOT), text


def test_every_cache_sync_a_p4_compiles_runs_under_the_sync_lock():
    seen = {}
    for rel, text in _sources():
        compiled = p4_text(text)
        seen[rel] = len(SYNC.findall(compiled))
        assert not unlocked(compiled), "%s syncs the cache outside ESP-IDF's lock: %s" \
            % (rel, unlocked(compiled))
    # the loader's flush is in the scan, and a P4 compiles its sync
    assert seen.get("native/moy_elf/elf_loader/src/esp_elf_adapter.c"), seen


def test_the_check_sees_an_unlocked_sync_and_a_branch_no_p4_compiles():
    flush = """
    #include "esp32p4/rom/cache.h"
    #if CONFIG_IDF_TARGET_ESP32S31
        Cache_WriteBack_All(CACHE_MAP_L1_DCACHE);
    #elif CONFIG_IDF_TARGET_ESP32P4
        Cache_WriteBack_All(CACHE_MAP_L1_DCACHE | CACHE_MAP_L2_CACHE);
        spi_flash_disable_interrupts_caches_and_other_cpu();
        Cache_Invalidate_All(CACHE_MAP_L1_ICACHE_MASK);  /* Cache_Clean_All( */
        spi_flash_enable_interrupts_caches_and_other_cpu();
    #endif
    """
    assert unlocked(p4_text(flush)) == ["Cache_WriteBack_All", "Cache_Invalidate_All"]
    locked = """
    #if SOC_CACHE_INTERNAL_MEM_VIA_L1CACHE
        esp_cache_sync_ops_enter_critical_section();
        cache_ll_l1_invalidate_icache_addr(CACHE_LL_ID_ALL, begin, end - begin);
        esp_cache_sync_ops_exit_critical_section();
    #endif
        cache_hal_writeback_addr(a, n);
    """
    assert unlocked(p4_text(locked)) == ["cache_hal_writeback_addr"]


# Where the P4's copy engine times out, the CPU copies its rows (moy_ppa's two
# fallbacks). The span is whole cache lines around the picture, so the first and
# last line can hold another block's bytes, written and not yet in memory.
PPA = os.path.join(ROOT, "native", "p4", "moy_ppa", "modmoy_ppa.c")
FRESH = """
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#define ESP_OK 0
#define ESP_CACHE_MSYNC_FLAG_INVALIDATE 1
#define ESP_CACHE_MSYNC_FLAG_UNALIGNED 2
#define ESP_CACHE_MSYNC_FLAG_DIR_C2M 4
#define ESP_CACHE_MSYNC_FLAG_DIR_M2C 8
#define LINE 64
static uint8_t mem[4 * LINE], cache[4 * LINE];  // what the engines see, what this core sees
static bool dirty[4];
static int esp_cache_msync(void *p, size_t n, int flags) {
    size_t at = (size_t)((uint8_t *)p - cache);
    if (at %% LINE || n %% LINE) {
        return -1;
    }
    for (size_t l = at / LINE; l < (at + n) / LINE; l++) {
        if (dirty[l] && (flags & ESP_CACHE_MSYNC_FLAG_DIR_C2M)) {
            memcpy(mem + l * LINE, cache + l * LINE, LINE);
            dirty[l] = false;
        }
        if (flags & (ESP_CACHE_MSYNC_FLAG_DIR_M2C | ESP_CACHE_MSYNC_FLAG_INVALIDATE)) {
            memcpy(cache + l * LINE, mem + l * LINE, LINE);
            dirty[l] = false;
        }
    }
    return 0;
}
%s
int main(void) {
    memset(mem + 8, 0x55, 2 * LINE);            // the picture an engine wrote, from byte 8
    cache[4] = 0x77;                            // the block before it, in its first line
    dirty[0] = true;
    memcpy(cache + 8, mem + 8, LINE - 8);       // that line read after the engine wrote it
    if (!rb_src_fresh(cache, 3 * LINE)) {
        return 1;
    }
    return cache[4] != 0x77 ? 2 : cache[8] != 0x55 || cache[LINE] != 0x55 ? 3 : 0;
}
"""


def _function(text, name):
    at = text.index(name if "(" in name else name + "(")
    at = text.rindex("\nstatic ", 0, at) + 1
    return text[at:text.index("\n}\n", at) + 3]


def test_a_cpu_copy_for_the_ppa_keeps_its_neighbours_bytes(tmp_path):
    with open(PPA, encoding="utf-8") as f:
        text = f.read()
    src, exe = tmp_path / "fresh.c", tmp_path / "fresh"
    src.write_text(FRESH % _function(text, "rb_src_fresh"))
    subprocess.run([CC, "-Wall", "-Werror", "-o", str(exe), str(src)], check=True)
    assert subprocess.run([str(exe)]).returncode == 0
    for head in ("rb_copy_scale(const rb_job_t *job) {", "rb_worker(void *arg) {"):
        body = _function(text, head[:-1])
        assert "rb_src_fresh(" in body and "DIR_M2C" not in body, head


# A RISC-V core may run instructions it fetched before a store to them, so a
# module's text needs a fence.i between its relocation and its first
# instruction: the P4's is the loader's flush (esp_elf_arch_flush, which
# esp_elf_relocate calls under LOAD_PSRAM). A C3's module runs in place from
# the code area (native/moy_elf/moy_xip.h): the answer of its execution
# address drops the I-cache lines over it and then fences. moy_code.c is read
# with the definitions its build gives it (native/moy_store/micropython.cmake).
C3 = ("CONFIG_IDF_TARGET_ESP32C3=1", "MOY_ON_BOARD=1", "MICROPY_VFS_LFS2=1",
      "MOY_STORE_MICROPYTHON=1", "LFS2_SHRINKNONRELOCATING=1")
LOADER = os.path.join(ROOT, "native", "moy_elf")


def chip_text(path, defs):
    with open(os.path.join(LOADER, path), encoding="utf-8") as f:
        source = f.read()
    r = subprocess.run([CC, "-E", "-P", "-undef", "-nostdinc", "-x", "c", "-"]
                       + ["-D" + d for d in defs],
                       input=INCLUDE.sub("", source), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_a_p4_module_load_ends_in_a_fence_i():
    relocate = chip_text("elf_loader/src/esp_elf.c", P4)
    assert "esp_elf_arch_flush(elf)" in relocate
    flush = chip_text("elf_loader/src/esp_elf_adapter.c", P4)
    body = flush[flush.index("esp_elf_arch_flush(esp_elf_t *elf)"):]
    assert '"fence.i"' in body[:body.index("return 0;")]


def test_a_c3_module_in_place_is_fenced_after_its_lines_are_dropped():
    code = chip_text(os.path.join("..", "moy_store", "moy_code.c"), C3)
    body = code[code.index("static uintptr_t exec_at("):]
    body = body[:body.index("return x;")]
    drop = body.index("esp_cache_msync(")
    assert "ESP_CACHE_MSYNC_FLAG_TYPE_INST" in body[drop:]
    assert body.find('"fence.i"', drop) != -1, "no fence.i after the C3's lines are dropped"


def test_a_p4_module_in_place_from_its_file_is_fenced_after_its_lines_are_dropped():
    """A P4 module that runs in place from its file's copy in PSRAM
    (native/moy_elf/README.md, In place on the P4s): the CPU wrote its text,
    so it is written back, the instruction caches' lines over it dropped,
    and the core's fetches fenced, in that order."""
    code = chip_text("modmoy_elf.c", P4 + ("MOY_OS_UMODE=1",))
    body = code[code.index("static int text_sync("):]
    body = body[:body.index("return 0;")]
    back = body.index("ESP_CACHE_MSYNC_FLAG_DIR_C2M")
    drop = body.index("ESP_CACHE_MSYNC_FLAG_TYPE_INST")
    assert back < drop < body.index('"fence.i"')
