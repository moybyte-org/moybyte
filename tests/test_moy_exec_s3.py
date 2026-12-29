"""Code a module makes, on an ESP32-S3 (native/moy_elf/moy_os.c, THE CODE): the
rows moy_code_publish and moy_code_entry as that chip compiles them, over a
process record and a cache of the test's own. What each check watches for:

  * a range is published only inside one mapping of the process, and its own
    bytes alone reach the cache;
  * where code runs is the instruction bus's address, for a mapping's alone;
  * memory that held published code leaves the I-cache before it is freed, by
    munmap and at the process's end, and no other memory costs a drop.

The cache and the code itself are the glass's (tests/glass/test_compiled.py,
elf_publishes_code)."""

import errno
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ELF = ROOT / "native" / "moy_elf"

HARNESS = r"""
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef struct map { struct map *next; size_t len; void *mem; bool code; } map_t;
#define MAP_HDR ((sizeof(map_t) + 15u) & ~(size_t)15u)
typedef struct { map_t *maps; size_t mapped; } moy_os_proc_t;
typedef struct { moy_os_proc_t *p; } thr_t;
static moy_os_proc_t P;
static thr_t T = {&P};
static int g_errno, g_locked, g_fail;
static thr_t *moy_os_enter(void) { return &T; }
static void moy_os_leave(thr_t *t) { (void)t; }
static void moy_os_errno_set(int e) { g_errno = e; }
static void moy_os_lock(void) { g_locked++; }
static void moy_os_unlock(void) { g_locked--; }
static uint32_t base(uintptr_t a);
static void moy_os_free(void *p) { printf("free %x\n", base((uintptr_t)p + MAP_HDR)); }
#define ON "%x+%zx%s\n"
static int moy_exec_sync(uint32_t code, size_t n) {
    if (g_locked) printf("locked ");
    printf("sync " ON, base(code), n, "");
    return g_fail;
}
static uint32_t moy_exec_at(uint32_t code) { return code + 0x06000000u; }
static void moy_exec_drop(uint32_t code, size_t n) { printf("drop " ON, base(code), n, ""); }
#define MOY_OS_EXEC 1
%(code)s
static char g_mem[2][4096 + 64] __attribute__((aligned(16)));
static uint32_t base(uintptr_t a) {     // a mapping's index and the place in it
    for (uint32_t i = 0; i < 2; i++) {
        uint32_t at = (uint32_t)a - (uint32_t)(uintptr_t)(g_mem[i] + MAP_HDR);
        if (at <= 4096u) return i << 16 | at;
    }
    return 0xffffffffu;
}
__attribute__((unused)) static void said(const char *what, int ok) {
    printf("%%s %%d %%d\n", what, ok, ok ? 0 : g_errno);
    g_errno = 0;
}
int main(void) {
    char *at[2];
    for (int i = 0; i < 2; i++) {
        map_t *m = (map_t *)g_mem[i];
        m->len = 4096;
        m->next = P.maps;
        P.maps = m;
        at[i] = g_mem[i] + MAP_HDR;
    }
%(body)s
}
"""


def _run(tmp_path, body):
    cc = shutil.which("cc")
    if cc is None:
        pytest.skip("no C compiler")
    src = (ELF / "moy_os.c").read_text()
    free = src[src.index("void moy_os_map_free(map_t *m) {"):]
    code = src[src.index("// THE CODE (moy_umode.h; native/moy_exec"):]
    text = free[:free.index("\n}\n") + 3] + code[:code.index("// -- a game ---")]
    c = tmp_path / "h.c"
    c.write_text(HARNESS.replace("%%", "%").replace("%(code)s", text).replace("%(body)s", body))
    # 32-bit addresses in a 64-bit program: only their differences are read
    subprocess.run([cc, "-O1", "-no-pie", "-Wall", "-Werror", "-o", str(tmp_path / "h"), str(c)], check=True)
    return subprocess.run([str(tmp_path / "h")], check=True, capture_output=True, text=True).stdout.splitlines()


def test_a_range_inside_one_mapping_is_published_and_nothing_else(tmp_path):
    ok = [("at[0]", "8"), ("at[1] + 4088", "8"), ("at[1]", "4096"), ("at[0] + 4096", "0")]
    bad = [("at[0] - 4", "8"), ("at[0] + 4092", "8"), ("at[0]", "4097"), ("at[0] + 1", "(size_t)-1"),
           ("NULL", "8"), ("(void *)&P", "8"), ("at[0] + 4097", "0")]
    got = _run(tmp_path, "\n".join('said("p", moy_os_moy_code_publish(%s, %s) == 0);' % r for r in ok + bad))
    assert got == ["sync 0+8", "p 1 0", "sync 10ff8+8", "p 1 0", "sync 10000+1000", "p 1 0",
                   "sync 1000+0", "p 1 0"] + ["p 0 %d" % errno.EINVAL] * len(bad)


def test_code_runs_at_the_instruction_bus_s_address_in_a_mapping_alone(tmp_path):
    got = _run(tmp_path, """
    said("e", (uintptr_t)moy_os_moy_code_entry(at[1] + 64) == (uint32_t)(uintptr_t)at[1] + 64 + 0x06000000u);
    said("e", moy_os_moy_code_entry(at[1] + 4096) != NULL);
    said("e", moy_os_moy_code_entry(NULL) != NULL);""")
    assert got == ["e 1 0", "e 0 %d" % errno.EINVAL, "e 0 %d" % errno.EINVAL]


def test_a_sync_that_fails_is_said(tmp_path):
    got = _run(tmp_path, 'g_fail = -1; said("p", moy_os_moy_code_publish(at[0], 8) == 0);')
    assert got == ["sync 0+8", "p 0 %d" % errno.EIO]


def test_memory_that_held_code_leaves_the_cache_before_it_is_freed(tmp_path):
    got = _run(tmp_path, """
    moy_os_moy_code_publish(at[1] + 256, 8);
    moy_os_map_free((map_t *)g_mem[0]);
    moy_os_map_free((map_t *)g_mem[1]);""")
    assert got == ["sync 10100+8", "free 0", "drop 10000+1000", "free 10000"]


def test_every_mapping_is_freed_one_way():
    """munmap's and the process's end's; a U-mode mapping's record goes the same."""
    for name, n in (("moy_os.c", 1), ("moy_os_proc.c", 1)):
        assert len(re.findall(r"^ +moy_os_map_free\(m\);", (ELF / name).read_text(), re.M)) == n, name
    proc = (ELF / "moy_os_proc.c").read_text()
    end = proc[proc.index("    while (maps != NULL) {"):]
    assert "moy_os_free(m)" not in end[:end.index("\n    }\n")]


def test_the_consoles_take_it_and_a_board_with_no_module_or_no_psram_does_not():
    tomllib = pytest.importorskip("tomllib" if sys.version_info >= (3, 11) else "tomli")
    takes = {}
    for toml in ROOT.glob("firmware/*/board.toml"):
        with open(toml, "rb") as f:
            shared = tomllib.load(f).get("native", {}).get("shared", {})
        for how in ("take", "deny"):
            if any(r["module"] == "moy_exec" for r in shared.get(how, ())):
                takes[toml.parent.name] = how
    assert takes == {
        "esp32_p4_wifi6_touch_lcd_7b": "take", "elecrow_crowpanel_p4_10_1": "take", "guition_jc8012p4a1c": "take",
        "lilygo_t_deck_plus_mainline": "take", "guition_jc3248w535": "take", "m5stack_cores3_se": "take",
        "seeed_xiao_esp32s3_zero": "deny", "esp32c3_zero": "deny"}
