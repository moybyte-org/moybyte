"""`tools/esp32_build_lib.sh`, EXECUTED (#208 rank 6).

Four hundred lines that every board build sources, and until now the only nets
over it were two substring assertions -- `"moybyte_sdkconfig_guard" in
build_script` -- which say a board still CALLS the guard and nothing about what
the guard does. Its blast radius grew on 2026-08-22, when it stopped being
handed a hand-typed list of required settings and started deriving one from each
board's `sdkconfig.board`: a bug in it now silently mis-configures three boards
at once, and the failure mode it exists to catch (a setting that reads as
decided and does nothing) is invisible in a built image.

The library is SOURCED, not executed, and its functions take their inputs as
positional arguments and named environment variables. So the shell itself runs
here, in bash, against temp trees -- nothing is transcribed into Python.

WHAT CANNOT RUN HERE, said out loud rather than left as a gap:

  * `moybyte_setup_idf` / `moybyte_build_and_collect` clone ~500MB and invoke a
    cross toolchain. (`moybyte_clone_micropython` runs in `test_mpy_tree.py`,
    against a local repository standing in for upstream.)
  * the APPLY half of the three `patch` helpers needs the real upstream tree the
    diffs were cut against; their GUARD half (the idempotence that makes a warm
    rebuild a no-op) is what runs below.
  * `moybyte_stage_native` is `board_config.py stage-native` plus the web blob,
    both of which have their own suites (`test_staging_closure.py`,
    `test_gen_web_blob.py`), and running it writes into a board's staging tree.

`moybyte_patch_repr_c` IS reachable, and matters most of the three: REPR_C is
part of the netplay lockstep contract (a board that cannot take it cannot join a
match), and its own comment says the guard matters more than the edit.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "tools" / "esp32_build_lib.sh"

FRAGMENT = """\
# The flash this board actually carries.
CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y
CONFIG_ESPTOOLPY_FLASHMODE_QIO=

# The dual-OTA table (#53). Resolves relative to ports/esp32.
CONFIG_PARTITION_TABLE_CUSTOM=y
CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="partitions-test.csv"

# Rollback, so a bad image self-heals.
CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y
CONFIG_BT_HCI_LOG_DEBUG_EN=n

# The tick the frame pacing assumes.
CONFIG_FREERTOS_HZ=100
"""

CSV = """\
# Name,   Type, SubType, Offset,   Size
nvs,      data, nvs,     0x9000,   0x6000,
otadata,  data, ota,     0xd000,   0x2000,
factory,  app,  factory, 0x20000,  0x100000,
ota_0,    app,  ota_0,   0x20000,  0x400000,
ota_1,    app,  ota_1,   0x420000, 0x400000,
"""


def _env(**over):
    """A clean environment: the real one may carry `CI`, which is one of the
    switches under test."""
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": os.environ.get("HOME", "/tmp"),
           "LANG": "C"}
    env.update({k: str(v) for k, v in over.items()})
    return env


def sh(script, **env):
    return subprocess.run(
        ["bash", "-c", "set -euo pipefail\nsource '%s'\n%s" % (LIB, script)],
        cwd=str(ROOT), env=_env(**env), capture_output=True, text=True)


@pytest.fixture
def board(tmp_path):
    """A board def dir + a MicroPython tree, in the shapes the guard reads."""
    bd = tmp_path / "boards" / "MOYBYTE_TEST"
    bd.mkdir(parents=True)
    (bd / "sdkconfig.board").write_text(FRAGMENT, encoding="utf-8")
    (bd / "mpconfigboard.cmake").write_text("set(IDF_TARGET esp32s3)\n",
                                            encoding="utf-8")
    (bd / "partitions-test.csv").write_text(CSV, encoding="utf-8")
    mpy = tmp_path / "mpy"
    (mpy / "ports" / "esp32").mkdir(parents=True)
    return bd, mpy


def guard(board, mpy, gen, tag="v1.28", **env):
    return sh("moybyte_sdkconfig_guard '%s' '%s'; echo \"CSV=${BOARD_PARTITION_CSV}\""
              % (board, gen),
              REPO_ROOT=str(ROOT), MPY_DIR=str(mpy), MPY_TAG=tag,
              BUILD_PYTHON=sys.executable, **env)


# -- one build of a board in a checkout ------------------------------------------

BUILD_SH = """\
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/.build"
source '%s'
echo in
read -r _
echo out
""" % LIB


@pytest.mark.skipif(shutil.which("flock") is None, reason="no flock(1)")
def test_a_second_build_of_a_board_in_a_checkout_waits_for_the_first(tmp_path):
    """Two builds of one board stage into the same modules/ and .build/: the
    second says it waits, and goes on as the first ends. Another board's
    never waits."""
    def build(board):
        d = tmp_path / board
        d.mkdir(exist_ok=True)
        (d / "build.sh").write_text(BUILD_SH, encoding="utf-8")
        return subprocess.Popen(
            ["bash", str(d / "build.sh")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1,
            env=_env(REPO_ROOT=ROOT, MOYBYTE_BUILD_NATIVE=1, MOYBYTE_TIMINGS=os.devnull))
    made = [build("one")]
    try:
        assert made[0].stdout.readline() == "in\n"
        made.append(build("one"))
        assert "waiting for this checkout's other build" in made[1].stdout.readline()
        made.append(build("two"))
        assert made[2].stdout.readline() == "in\n"
        assert made[0].communicate("\n", timeout=60)[0].startswith("out\n")
        assert made[1].stdout.readline() == "in\n"
    finally:
        for p in made:
            if p.poll() is None:
                p.communicate("\n", timeout=60)


# -- the build interpreter ------------------------------------------------------


def test_the_build_python_prefers_the_venv_but_needs_no_venv(tmp_path):
    """`board_config.py` is stdlib-only ON PURPOSE so a board is buildable with
    nothing but the system python3; that promise is this function."""
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    venv = tmp_path / ".venv" / "bin" / "python"
    venv.write_text("#!/bin/sh\n", encoding="utf-8")
    venv.chmod(0o755)
    r = sh("moybyte_resolve_build_python; echo \"${BUILD_PYTHON}\"",
           REPO_ROOT=str(tmp_path))
    assert r.stdout.strip() == str(venv)

    r = sh("moybyte_resolve_build_python; echo \"${BUILD_PYTHON}\"",
           REPO_ROOT=str(tmp_path / "nope"))
    assert r.stdout.strip() == "python3"

    r = sh("moybyte_resolve_build_python; echo \"${BUILD_PYTHON}\"",
           REPO_ROOT=str(tmp_path), MOYBYTE_BUILD_PYTHON="/usr/bin/python3.11")
    assert r.stdout.strip() == "/usr/bin/python3.11"


# -- the compiled pages ---------------------------------------------------------


@pytest.fixture
def pages_build(tmp_path):
    """A board dir, its modules and a BUILD_PYTHON that answers board_config's
    native-dest with `native` and runs the compiler as `$RC` says."""
    board = tmp_path / "board"
    (board / "native" / "moy_uitree").mkdir(parents=True)
    mods = board / "modules"
    mods.mkdir()
    py = tmp_path / "py"
    py.write_text('#!/bin/bash\ncase "$1" in\n  *board_config.py) echo native ;;\n'
                  '  *uitree_compile.py) echo "args $*"; echo "why" >&2; exit "${RC}" ;;\nesac\n',
                  encoding="utf-8")
    py.chmod(0o755)

    def run(rc, **env):
        return sh("moybyte_stage_uitree_pages; echo done",
                  REPO_ROOT=str(ROOT), SCRIPT_DIR=str(board), MODULES_DIR=str(mods),
                  BUILD_PYTHON=str(py), RC=rc, **env)
    return board, mods, run


def test_the_pages_compile_into_the_staged_modules(pages_build):
    board, mods, run = pages_build
    r = run(0)
    assert r.returncode == 0 and "done" in r.stdout
    assert "--staged %s" % mods in r.stdout and "--require" not in r.stdout
    assert "why" not in r.stderr


def test_a_host_that_cannot_compile_builds_without_pages_unless_required(pages_build):
    board, mods, run = pages_build
    assert run(3).returncode == 0
    for env in ({"CI": "1"}, {"MOYBYTE_REQUIRE_UITREE_PAGES": "1"}):
        r = run(3, **env)
        assert r.returncode != 0 and "--require" in r.stdout and "why" in r.stderr


def test_a_compiler_error_fails_the_build_with_its_message(pages_build):
    board, mods, run = pages_build
    r = run(1)
    assert r.returncode != 0 and "done" not in r.stdout and "why" in r.stderr


def test_a_board_without_moy_uitree_carries_no_pages(pages_build):
    board, mods, run = pages_build
    (board / "native" / "moy_uitree").rmdir()
    (mods / "uitree_pages.py").write_text("PAGES = {}\n", encoding="utf-8")
    r = run(1)
    assert r.returncode == 0 and "args" not in r.stdout
    assert not (mods / "uitree_pages.py").exists()


# -- the UI tree's Lua layer ----------------------------------------------------


def test_a_board_with_moycore_and_moy_uitree_freezes_the_lua_layer(tmp_path):
    """The layer reaches an image as uitree_lua.py, the texts lua_ext reads;
    a board without both natives carries none."""
    board, mods = tmp_path / "board", tmp_path / "modules"
    for m in ("moy_uitree", "moycore"):
        (board / "native" / m).mkdir(parents=True)
    mods.mkdir()
    py = tmp_path / "py"
    py.write_text('#!/bin/bash\ncase "$1" in\n  *board_config.py) echo native ;;\n'
                  '  *) exec "%s" "$@" ;;\nesac\n' % sys.executable, encoding="utf-8")
    py.chmod(0o755)

    def run():
        r = sh("moybyte_stage_uitree_lua", REPO_ROOT=str(ROOT), SCRIPT_DIR=str(board),
               MODULES_DIR=str(mods), BUILD_PYTHON=str(py))
        assert r.returncode == 0, r.stderr
    run()
    ns = {}
    exec((mods / "uitree_lua.py").read_text(encoding="utf-8"), ns)
    assert sorted(ns["SRC"]) == ["uitree.lua", "uitree_engine.lua", "uitree_game.lua"]
    (board / "native" / "moycore").rmdir()
    run()
    assert not (mods / "uitree_lua.py").exists()


# -- the IDF component list -----------------------------------------------------


def _common_cmake(tmp_path, body):
    p = tmp_path / "ports" / "esp32"
    p.mkdir(parents=True)
    (p / "esp32_common.cmake").write_text(body, encoding="utf-8")
    return p / "esp32_common.cmake"


def test_a_component_is_appended_to_the_ports_own_list(tmp_path):
    """USER_C_MODULES is skipped during idf.py's early expansion -- exactly when
    REQUIRES are collected -- so the port's list is the only place this can go."""
    f = _common_cmake(tmp_path, "list(APPEND IDF_COMPONENTS\n    esp_lcd\n)\n")
    sh("moybyte_idf_component esp_wifi_remote", MPY_DIR=str(tmp_path))
    assert f.read_text(encoding="utf-8") == \
        "list(APPEND IDF_COMPONENTS\n    esp_wifi_remote\n    esp_lcd\n)\n"


def test_appending_the_same_component_twice_is_a_no_op(tmp_path):
    f = _common_cmake(tmp_path, "list(APPEND IDF_COMPONENTS\n    esp_lcd\n)\n")
    for _ in range(3):
        sh("moybyte_idf_component esp_lcd", MPY_DIR=str(tmp_path))
    assert f.read_text(encoding="utf-8").count("esp_lcd") == 1


def test_a_component_whose_name_prefixes_another_is_still_added(tmp_path):
    """The guard is a whole-line match; `esp_wifi` must not read as already
    present because `esp_wifi_remote` is."""
    f = _common_cmake(tmp_path,
                      "list(APPEND IDF_COMPONENTS\n    esp_wifi_remote\n)\n")
    sh("moybyte_idf_component esp_wifi", MPY_DIR=str(tmp_path))
    assert "\n    esp_wifi\n" in f.read_text(encoding="utf-8")


# -- REPR_C: the float width the lockstep contract rests on ---------------------


def _mpconfig(tmp_path, line):
    p = tmp_path / "ports" / "esp32"
    p.mkdir(parents=True)
    (p / "mpconfigport.h").write_text("#define X 1\n%s\n" % line, encoding="utf-8")
    return p / "mpconfigport.h"


def test_the_repr_C_patch_rewrites_the_object_representation(tmp_path):
    f = _mpconfig(tmp_path, "#define MICROPY_OBJ_REPR    (MICROPY_OBJ_REPR_A)")
    r = sh("moybyte_patch_repr_c", MPY_DIR=str(tmp_path))
    assert r.returncode == 0
    assert "MICROPY_OBJ_REPR_C" in f.read_text(encoding="utf-8")
    assert "MICROPY_OBJ_REPR_A" not in f.read_text(encoding="utf-8")


def test_the_repr_C_patch_is_idempotent_on_a_warm_tree(tmp_path):
    f = _mpconfig(tmp_path, "#define MICROPY_OBJ_REPR    (MICROPY_OBJ_REPR_C)")
    before = f.read_text(encoding="utf-8")
    r = sh("moybyte_patch_repr_c", MPY_DIR=str(tmp_path))
    assert r.returncode == 0 and f.read_text(encoding="utf-8") == before


# -- the map-lookup cache index, a consequence of REPR_C ------------------------

_MAP_C_STOCK = "#define MAP_CACHE_OFFSET(index) ((((uintptr_t)(index)) >> 2) % MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE)"


def _map_c(tmp_path, line):
    p = tmp_path / "py"
    p.mkdir(parents=True, exist_ok=True)
    (p / "map.c").write_text("// header\n%s\n" % line, encoding="utf-8")
    return p / "map.c"


def test_the_map_cache_patch_shifts_by_the_tag_width_repr_C_uses(tmp_path):
    """REPR_C tags a qstr in four bits; the stock `>> 2` leaves two constant
    bits in the slot index and a qstr key reaches 32 of 128 slots (#77)."""
    _mpconfig(tmp_path, "#define MICROPY_OBJ_REPR    (MICROPY_OBJ_REPR_C)")
    f = _map_c(tmp_path, _MAP_C_STOCK)
    r = sh("moybyte_patch_map_cache_for_repr_c", MPY_DIR=str(tmp_path))
    assert r.returncode == 0, r.stderr
    body = f.read_text(encoding="utf-8")
    assert ">> 4) % MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE" in body
    assert ">> 2)" not in body


def test_the_map_cache_patch_is_idempotent_on_a_warm_tree(tmp_path):
    _mpconfig(tmp_path, "#define MICROPY_OBJ_REPR    (MICROPY_OBJ_REPR_C)")
    f = _map_c(tmp_path, _MAP_C_STOCK)
    sh("moybyte_patch_map_cache_for_repr_c", MPY_DIR=str(tmp_path))
    once = f.read_text(encoding="utf-8")
    r = sh("moybyte_patch_map_cache_for_repr_c", MPY_DIR=str(tmp_path))
    assert r.returncode == 0 and f.read_text(encoding="utf-8") == once


def test_a_map_cache_line_that_changed_shape_FAILS_rather_than_no_ops(tmp_path):
    """A silent no-op here is a REPR_C board back on 32 reachable slots with
    nothing naming the cause -- the whole lever gone, and the frame A/B that
    found it the only thing that could tell."""
    _mpconfig(tmp_path, "#define MICROPY_OBJ_REPR    (MICROPY_OBJ_REPR_C)")
    f = _map_c(tmp_path, "#define MAP_CACHE_OFFSET(index) (((index) >> 2) & 127)")
    r = sh("moybyte_patch_map_cache_for_repr_c", MPY_DIR=str(tmp_path))
    assert r.returncode != 0
    assert "map-cache shift patch did not apply" in r.stderr
    assert ">> 2" in f.read_text(encoding="utf-8")


def test_the_map_cache_patch_REFUSES_a_tree_that_is_not_repr_C(tmp_path):
    """On REPR_A the stock index already reaches every slot and `>> 4` would
    fold four qstrs into one: the patch is a consequence of REPR_C and must
    not be takeable without it, which is what lets the Zero decline both."""
    _mpconfig(tmp_path, "#define MICROPY_OBJ_REPR    (MICROPY_OBJ_REPR_A)")
    f = _map_c(tmp_path, _MAP_C_STOCK)
    r = sh("moybyte_patch_map_cache_for_repr_c", MPY_DIR=str(tmp_path))
    assert r.returncode != 0
    assert "not REPR_C" in r.stderr
    assert f.read_text(encoding="utf-8").count(_MAP_C_STOCK) == 1


# -- the split-heap growth reserve ----------------------------------------------
#
# The port's hook as v1.28 ships it, and a harness that compiles the patched
# function against stub heaps: what a growth may take is arithmetic, so it is
# run, on both pools the patch picks between.

_GCCOLLECT_STOCK = """\
size_t gc_get_max_new_split(void) {
    return heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT);
}
"""

_GC_SPLIT_HARNESS = """\
#include <stddef.h>
#include <stdio.h>
#define MALLOC_CAP_DEFAULT 1u
#define MALLOC_CAP_SPIRAM 2u
static size_t s_largest, s_default, s_spiram;
static size_t heap_caps_get_largest_free_block(unsigned c) { (void)c; return s_largest; }
static size_t heap_caps_get_free_size(unsigned c) {
    return c == MALLOC_CAP_SPIRAM ? s_spiram : s_default;
}
#include "gccollect.c"
int main(int argc, char **argv) {
    (void)argc;
    sscanf(argv[1], "%zu", &s_largest);
    sscanf(argv[2], "%zu", &s_default);
    sscanf(argv[3], "%zu", &s_spiram);
    printf("%zu\\n", gc_get_max_new_split());
    return 0;
}
"""


@pytest.fixture
def split_reserve(tmp_path):
    """The patched hook, compiled per (CONFIG_SPIRAM, reserve): a callable
    (largest, internal free, PSRAM free) -> what one growth may take."""
    if shutil.which("gcc") is None:
        pytest.skip("no host C compiler")
    port = tmp_path / "ports" / "esp32"
    port.mkdir(parents=True)
    (port / "gccollect.c").write_text(_GCCOLLECT_STOCK, encoding="utf-8")
    r = sh("moybyte_patch_gc_split_reserve", MPY_DIR=str(tmp_path))
    assert r.returncode == 0, r.stderr
    (port / "sdkconfig.h").write_text("", encoding="utf-8")
    (port / "harness.c").write_text(_GC_SPLIT_HARNESS, encoding="utf-8")

    def build(spiram, reserve):
        exe = port / ("h_%d_%d" % (spiram, reserve))
        defs = ["-DMOYBYTE_GC_SPLIT_RESERVE=%d" % reserve] if reserve else []
        defs += ["-DCONFIG_SPIRAM=1"] if spiram else []
        subprocess.run(["gcc", "-I", str(port)] + defs + ["-o", str(exe), str(port / "harness.c")],
                       check=True)
        return lambda largest, internal, psram: int(subprocess.run(
            [str(exe), str(largest), str(internal), str(psram)],
            capture_output=True, text=True, check=True).stdout)
    return build


def test_the_split_reserve_keeps_psram_where_the_board_has_it(split_reserve):
    grow = split_reserve(spiram=True, reserve=3 << 20)
    assert grow(4 << 20, 1 << 20, 5 << 20) == 2 << 20      # PSRAM free less the reserve
    assert grow(1 << 20, 1 << 20, 5 << 20) == 1 << 20      # the largest block, when smaller
    assert grow(4 << 20, 9 << 20, 3 << 20) == 0            # at the reserve: no growth


def test_the_split_reserve_keeps_the_internal_heap_on_a_board_without_psram(split_reserve):
    grow = split_reserve(spiram=False, reserve=48 << 10)
    assert grow(60 << 10, 100 << 10, 0) == 52 << 10        # internal free less the reserve
    assert grow(30 << 10, 100 << 10, 0) == 30 << 10
    assert grow(40 << 10, 40 << 10, 0) == 0


def test_no_reserve_defined_is_the_stock_hook(split_reserve):
    assert split_reserve(spiram=False, reserve=0)(60 << 10, 100 << 10, 0) == 60 << 10


def test_the_split_reserve_patch_is_idempotent(tmp_path):
    port = tmp_path / "ports" / "esp32"
    port.mkdir(parents=True)
    f = port / "gccollect.c"
    f.write_text(_GCCOLLECT_STOCK, encoding="utf-8")
    assert sh("moybyte_patch_gc_split_reserve", MPY_DIR=str(tmp_path)).returncode == 0
    once = f.read_text(encoding="utf-8")
    assert sh("moybyte_patch_gc_split_reserve", MPY_DIR=str(tmp_path)).returncode == 0
    assert f.read_text(encoding="utf-8") == once


# -- size-class run hints for gc_alloc -----------------------------------------
#
# The stock lines tools/patch_gc_run_hints.py anchors on, in stock order, so a
# shape change upstream turns red here before it turns into a board build that
# quietly ships the stock allocator.

_GC_C_STOCK = """\
// gc.c
    area->gc_last_free_atb_index = 0;
    area->gc_last_used_block = 0;

void gc_collect_end(void) {
    for (mp_state_mem_area_t *area = &MP_STATE_MEM(area); area != NULL; area = NEXT_AREA(area)) {
        area->gc_last_free_atb_index = 0;
    }
}

void *gc_alloc(size_t n_bytes, unsigned int alloc_flags) {
            for (i = area->gc_last_free_atb_index; i < area->gc_alloc_table_byte_len; i++) {
            }
            #if MICROPY_GC_SPLIT_HEAP
            if (n_blocks == 1) {
                area->gc_last_free_atb_index = (i + 1) / BLOCKS_PER_ATB; // or (size_t)-1
            }
            #endif
found:
    if (n_free == 1) {
        #if MICROPY_GC_SPLIT_HEAP
        MP_STATE_MEM(gc_last_free_area) = area;
        #endif
        area->gc_last_free_atb_index = (i + 1) / BLOCKS_PER_ATB;
    }
}

void gc_free(void *ptr) {
    // free head and all of its tail blocks
    do {
        ATB_ANY_TO_FREE(area, block);
        block += 1;
    } while (ATB_GET_KIND(area, block) == AT_TAIL);
}

void *gc_realloc(void *ptr_in, size_t n_bytes, bool allow_move) {
        for (size_t bl = block + new_blocks, count = n_blocks - new_blocks; count > 0; bl++, count--) {
            ATB_ANY_TO_FREE(area, bl);
        }
}
"""

_MPSTATE_H_STOCK = """\
// mpstate.h
typedef struct _mp_state_mem_area_t {
    size_t gc_last_free_atb_index;
    size_t gc_last_used_block; // The block ID of the highest block allocated in the area
} mp_state_mem_area_t;
"""


def _gc_tree(tmp_path, gc_c=_GC_C_STOCK, mpstate_h=_MPSTATE_H_STOCK):
    p = tmp_path / "py"
    p.mkdir(parents=True, exist_ok=True)
    (p / "gc.c").write_text(gc_c, encoding="utf-8")
    (p / "mpstate.h").write_text(mpstate_h, encoding="utf-8")
    return p / "gc.c", p / "mpstate.h"


def _run_hints(tmp_path):
    return sh("moybyte_patch_gc_run_hints", MPY_DIR=str(tmp_path),
              REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def _both(gc_c, mpstate_h):
    return gc_c.read_text(encoding="utf-8"), mpstate_h.read_text(encoding="utf-8")


def test_the_run_hints_patch_lands_every_hunk_in_both_files(tmp_path):
    """The field, its two resets, the scan start, the two raises, the two
    lowers, and the byte-index fix on the area-full marker: each is a hunk,
    and a tree missing any one of them is a different allocator."""
    gc_c, mpstate_h = _gc_tree(tmp_path)
    r = _run_hints(tmp_path)
    assert r.returncode == 0, r.stderr
    c, h = _both(gc_c, mpstate_h)
    assert "#define MOYBYTE_GC_RUN_CLASSES (31)" in h
    assert "size_t gc_last_free_run_index[MOYBYTE_GC_RUN_CLASSES];" in h
    assert "for (i = MOYBYTE_GC_SCAN_START(area, n_blocks);" in c
    assert c.count("memset(area->gc_last_free_run_index, 0,") == 2
    assert c.count("moybyte_gc_run_hints_raise(area, ") == 2
    assert c.count("moybyte_gc_run_hints_lower(area, ") == 2
    assert "static void moybyte_gc_run_hints_raise(" in c
    assert "static void moybyte_gc_run_hints_lower(" in c
    assert "area->gc_last_free_atb_index = i; // Moybyte" in c
    assert "// or (size_t)-1" not in c


def test_the_run_hints_patch_is_idempotent_on_a_warm_tree(tmp_path):
    gc_c, mpstate_h = _gc_tree(tmp_path)
    assert _run_hints(tmp_path).returncode == 0
    once = _both(gc_c, mpstate_h)
    r = _run_hints(tmp_path)
    assert r.returncode == 0 and _both(gc_c, mpstate_h) == once


def test_a_run_hints_line_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    """One hunk missing would be a tree with the helpers but not the scan
    that reads them: nothing is written to either file, the exit names the
    hunk, and the board build stops there."""
    gc_c, mpstate_h = _gc_tree(tmp_path, gc_c=_GC_C_STOCK.replace(
        "for (i = area->gc_last_free_atb_index; i < area->gc_alloc_table_byte_len; i++) {",
        "for (i = area->gc_last_free_atb_index; i < len; i++) {"))
    before = _both(gc_c, mpstate_h)
    r = _run_hints(tmp_path)
    assert r.returncode != 0
    assert "did not apply" in r.stderr and "scan start" in r.stderr
    assert _both(gc_c, mpstate_h) == before


def test_a_half_applied_run_hints_tree_is_REFUSED(tmp_path):
    """A header carrying the field beside a stock gc.c is a build that
    compiles and never reads it; it is refused rather than patched over."""
    gc_c, mpstate_h = _gc_tree(tmp_path)
    assert _run_hints(tmp_path).returncode == 0
    _gc_tree(tmp_path, mpstate_h=mpstate_h.read_text(encoding="utf-8"))
    r = _run_hints(tmp_path)
    assert r.returncode != 0 and "half-applied" in r.stderr


# -- the gc meters: gc.pauses() and gc.areas() --------------------------------
#
# The stock lines tools/patch_gc_meters.py and tools/patch_gc_census.py
# anchor on, in stock order: moybyte_patch_gc_meters applies both.

_GC_C_METERS_STOCK = """\
#include "py/gc.h"
#include "py/runtime.h"

#if MICROPY_GC_SPLIT_HEAP
void gc_add(void *start, void *end) {
}

static bool gc_try_add_heap(size_t failed_alloc) {
    gc_add(new_heap, (void *)new_heap + to_alloc);

    return true;
}
#endif

void gc_collect_start(void) {
    gc_collect_start_common();
}

static void *gc_alloc_tail(size_t n_bytes) {
        if (collected) {
            #if MICROPY_GC_SPLIT_HEAP_AUTO
            if (!added && gc_try_add_heap(n_bytes)) {
                added = true;
                continue;
            }
            #endif
            return NULL;
        }
}

void gc_collect_end(void) {
    MP_STATE_THREAD(gc_lock_depth) &= ~GC_COLLECT_FLAG;
    GC_EXIT();
    #if MICROPY_PY_WEAKREF
    gc_weakref_sweep();
    #endif
}

static void gc_sweep_free_blocks(void) {
        if (last_used_block == 0 && prev_area != NULL) {
            DEBUG_printf("gc_sweep_free_blocks free empty area %p\\n", area);
            NEXT_AREA(prev_area) = NEXT_AREA(area);
            MP_PLAT_FREE_HEAP(area);
        }
}

void *gc_alloc(size_t n_bytes) {
    MP_STATE_MEM(gc_alloc_amount) += n_blocks;
}

void gc_free(void *ptr) {
    if (block / BLOCKS_PER_ATB < area->gc_last_free_atb_index) {
        area->gc_last_free_atb_index = block / BLOCKS_PER_ATB;
    }

    // free head and all of its tail blocks
    GC_EXIT();

    #if EXTENSIVE_HEAP_PROFILING
    gc_dump_alloc_table(&mp_plat_print);
    #endif
}

size_t gc_nbytes(const void *ptr) {
}
"""

_MODGC_C_STOCK = """\
#if MICROPY_GC_ALLOC_THRESHOLD
static mp_obj_t gc_threshold(size_t n_args, const mp_obj_t *args) {
}
#endif

static const mp_rom_map_elem_t mp_module_gc_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_mem_free), MP_ROM_PTR(&gc_mem_free_obj) },
    { MP_ROM_QSTR(MP_QSTR_mem_alloc), MP_ROM_PTR(&gc_mem_alloc_obj) },
};
"""


def _meters_tree(tmp_path, gc_c=_GC_C_METERS_STOCK, modgc_c=_MODGC_C_STOCK):
    p = tmp_path / "py"
    p.mkdir(parents=True, exist_ok=True)
    (p / "gc.c").write_text(gc_c, encoding="utf-8")
    (p / "modgc.c").write_text(modgc_c, encoding="utf-8")
    return p / "gc.c", p / "modgc.c"


def _meters(tmp_path):
    return sh("moybyte_patch_gc_meters", MPY_DIR=str(tmp_path),
              REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def test_the_gc_meters_patch_times_every_collect_and_registers_both_reads(
        tmp_path):
    """The clock at the top of gc_collect_start and the bottom of
    gc_collect_end, both behind MICROPY_PY_GC (mpy-cross compiles gc.c with no
    clock to link), and both functions in the gc module's table."""
    gc_c, modgc_c = _meters_tree(tmp_path)
    r = _meters(tmp_path)
    assert r.returncode == 0, r.stderr
    c, m = _both(gc_c, modgc_c)
    assert '#if MICROPY_PY_GC // Moybyte: gc meters\n#include "py/mphal.h"' in c
    assert ("void gc_collect_start(void) {\n    MOYBYTE_GC_PAUSE_START();"
            in c)
    assert "    MOYBYTE_GC_PAUSE_END(); // Moybyte: gc meters\n}\n" in c
    assert c.index("#define MOYBYTE_GC_PAUSE_END()") < c.index(
        "void gc_collect_start(void)")
    assert "extern uint32_t moybyte_gc_pause[3];" in m
    assert "MP_ROM_QSTR(MP_QSTR_pauses), MP_ROM_PTR(&gc_pauses_obj)" in m
    assert "MP_ROM_QSTR(MP_QSTR_areas), MP_ROM_PTR(&gc_areas_obj)" in m
    assert m.index("gc_areas_obj, gc_areas)") < m.index("mp_module_gc_globals_table[]")
    # the growth stall: the heap's ask timed where gc_alloc makes it
    assert "if (!added && MOYBYTE_GC_GROW(gc_try_add_heap(n_bytes))) {" in c
    assert c.index("#define MOYBYTE_GC_GROW(e)") < c.index("void *gc_alloc_tail(")
    assert "MP_ROM_QSTR(MP_QSTR_grows), MP_ROM_PTR(&gc_grows_obj)" in m
    # what a collection could find: the blocks given out, less those freed
    free = c[c.index("void gc_free("):]
    assert "gc_alloc_amount) += n_blocks;\n    MOYBYTE_GC_OUT(n_blocks);" in c
    assert free.index("MOYBYTE_GC_OUT(block);") < free.index("// free head") \
        < free.index("MOYBYTE_GC_OUT(-(int32_t)block);")
    assert "MP_ROM_QSTR(MP_QSTR_since), MP_ROM_PTR(&gc_since_obj)" in m


def test_the_gc_meters_patch_is_idempotent_and_independent_of_the_run_hints(
        tmp_path):
    """Neither patch touches the other's lines, so a tree takes both in either
    order and comes out the same."""
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        _meters_tree(d, gc_c=_GC_C_METERS_STOCK + _GC_C_STOCK)
        (d / "py" / "mpstate.h").write_text(_MPSTATE_H_STOCK, encoding="utf-8")
    assert _meters(a).returncode == 0 and _run_hints(a).returncode == 0
    assert _run_hints(b).returncode == 0 and _meters(b).returncode == 0
    texts = [(d / "py" / f).read_text(encoding="utf-8")
             for d in (a, b) for f in ("gc.c", "modgc.c", "mpstate.h")]
    assert texts[:3] == texts[3:]
    assert _meters(a).returncode == 0
    assert [(a / "py" / f).read_text(encoding="utf-8")
            for f in ("gc.c", "modgc.c", "mpstate.h")] == texts[:3]


def test_the_gc_census_patch_records_every_area_and_registers_both_reads(
        tmp_path):
    """An area added notes the request that grew the heap, an area a sweep
    frees notes itself, and area_map/growths sit in the gc module's table
    between entries the meters patch does not anchor on."""
    gc_c, modgc_c = _meters_tree(tmp_path)
    r = _meters(tmp_path)
    assert r.returncode == 0, r.stderr
    c, m = _both(gc_c, modgc_c)
    assert ("    gc_add(new_heap, (void *)new_heap + to_alloc);\n"
            "    MOYBYTE_GC_NOTE(failed_alloc, to_alloc);") in c
    assert ("    MOYBYTE_GC_NOTE(0, area->gc_pool_end - (byte *)area);"
            in c)
    assert c.index("size_t moybyte_gc_area_map(") < c.index("void gc_add(")
    assert c.index("#define MOYBYTE_GC_NOTE(") < c.index("gc_try_add_heap(")
    assert ("MP_QSTR_mem_free), MP_ROM_PTR(&gc_mem_free_obj) },\n"
            "    { MP_ROM_QSTR(MP_QSTR_area_map), MP_ROM_PTR(&gc_area_map_obj) }"
            in m)
    assert "MP_ROM_QSTR(MP_QSTR_growths), MP_ROM_PTR(&gc_growths_obj)" in m
    assert "MP_ROM_QSTR(MP_QSTR_refs), MP_ROM_PTR(&gc_refs_obj)" in m
    assert c.index("size_t moybyte_gc_refs(") < c.index("void gc_add(")
    assert m.index("gc_growths_obj, gc_growths)") < m.index("gc_threshold(")


def test_the_gc_census_and_meters_patches_land_the_same_in_either_order(
        tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        _meters_tree(d)
    run = [sys.executable, str(ROOT / "tools" / "patch_gc_census.py")]
    meters = [sys.executable, str(ROOT / "tools" / "patch_gc_meters.py")]
    for d, order in ((a, (run, meters)), (b, (meters, run))):
        for cmd in order:
            assert subprocess.run(cmd + [str(d)]).returncode == 0
    assert _both(*_meters_tree_paths(a)) == _both(*_meters_tree_paths(b))


def _meters_tree_paths(d):
    return d / "py" / "gc.c", d / "py" / "modgc.c"


def test_a_gc_census_line_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    gc_c, modgc_c = _meters_tree(tmp_path, gc_c=_GC_C_METERS_STOCK.replace(
        "            NEXT_AREA(prev_area) = NEXT_AREA(area);\n",
        "            prev_area->next = area->next;\n"))
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "patch_gc_census.py"),
                        str(tmp_path)], capture_output=True, text=True)
    assert r.returncode != 0
    assert "did not apply" in r.stderr and "area freed" in r.stderr
    assert "gc census" not in gc_c.read_text(encoding="utf-8")
    assert "gc census" not in modgc_c.read_text(encoding="utf-8")


def test_a_gc_meters_line_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    gc_c, modgc_c = _meters_tree(tmp_path, gc_c=_GC_C_METERS_STOCK.replace(
        "    gc_weakref_sweep();\n", "    gc_weakref_sweep_all();\n"))
    before = _both(gc_c, modgc_c)
    r = _meters(tmp_path)
    assert r.returncode != 0
    assert "did not apply" in r.stderr and "collect end" in r.stderr
    assert _both(gc_c, modgc_c) == before


def test_a_half_applied_gc_meters_tree_is_REFUSED(tmp_path):
    gc_c, modgc_c = _meters_tree(tmp_path)
    assert _meters(tmp_path).returncode == 0
    _meters_tree(tmp_path, gc_c=gc_c.read_text(encoding="utf-8"))
    r = _meters(tmp_path)
    assert r.returncode != 0 and "half-applied" in r.stderr


# -- the stdin ring for a UART console -----------------------------------------

_MPHALPORT_STOCK = """\
TaskHandle_t mp_main_task_handle;

static uint8_t stdin_ringbuf_array[260];
ringbuf_t stdin_ringbuf = {stdin_ringbuf_array, sizeof(stdin_ringbuf_array), 0, 0};
"""


_UART_STOCK = """\
// RXFIFO Full interrupt threshold. Set the same as the ESP-IDF UART driver
#define RXFIFO_FULL_THR (SOC_UART_FIFO_LEN - 8)

void uart_stdout_init(void) {
    uart_hal_ena_intr_mask(&repl_hal, UART_INTR_RXFIFO_FULL | UART_INTR_RXFIFO_TOUT);
}

static void IRAM_ATTR uart_irq_handler(void *arg) {
    uint8_t rbuf[SOC_UART_FIFO_LEN];
    int len;
    len = uart_hal_get_rxfifo_len(&repl_hal);
    uart_hal_read_rxfifo(&repl_hal, rbuf, &len);

    for (int i = 0; i < len; i++) {
        if (rbuf[i] == mp_interrupt_char) {
            mp_sched_keyboard_interrupt();
        } else {
            // this is an inline function so will be in IRAM
            ringbuf_put(&stdin_ringbuf, rbuf[i]);
        }
    }
}

#endif // MICROPY_HW_ENABLE_UART_REPL
"""


def _mphalport(tmp_path, text=_MPHALPORT_STOCK, uart=_UART_STOCK):
    p = tmp_path / "ports" / "esp32"
    p.mkdir(parents=True, exist_ok=True)
    f = p / "mphalport.c"
    f.write_text(text, encoding="utf-8")
    (p / "uart.c").write_text(uart, encoding="utf-8")
    return f


def _stdin_ring(tmp_path):
    return sh("moybyte_patch_stdin_ring", MPY_DIR=str(tmp_path),
              REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def test_the_stdin_ring_patch_sizes_the_array_the_ring_is_built_over(tmp_path):
    """The ring takes its size from `sizeof` the array, so the array is the
    whole edit -- the only place the number lives -- and its section is TCM,
    where it leaves the L2MEM heap's layout alone."""
    f = _mphalport(tmp_path)
    r = _stdin_ring(tmp_path)
    assert r.returncode == 0, r.stderr
    c = f.read_text(encoding="utf-8")
    assert "static uint8_t SPM_DRAM_ATTR stdin_ringbuf_array[4096];" in c
    assert "#include \"esp_attr.h\"" in c
    assert "[260]" not in c
    assert "{stdin_ringbuf_array, sizeof(stdin_ringbuf_array), 0, 0}" in c


def test_the_uart_rx_isr_wakes_the_reader(tmp_path):
    """The USB-Serial/JTAG ISR notifies the MicroPython task when bytes land
    and the UART's did not, so a reader waiting on an empty ring slept out
    every tick. The notify goes after the ring is fed, once per interrupt."""
    _mphalport(tmp_path)
    assert _stdin_ring(tmp_path).returncode == 0
    c = (tmp_path / "ports" / "esp32" / "uart.c").read_text(encoding="utf-8")
    put = c.index("ringbuf_put(&stdin_ringbuf, rbuf[i]);")
    wake = c.index("vTaskNotifyGiveFromISR(mp_main_task_handle, &woken);")
    assert put < wake < c.index("#endif // MICROPY_HW_ENABLE_UART_REPL")
    assert "portYIELD_FROM_ISR();" in c


def test_the_uart_isr_drains_early_and_resets_an_overflowed_fifo(tmp_path):
    """A payload at megabits leaves the stock threshold 40 us of slack; a
    quarter-full threshold leaves ~0.5 ms, and an overflow that happens anyway
    resets the FIFO before it is read, so a lost byte is a short window."""
    _mphalport(tmp_path)
    assert _stdin_ring(tmp_path).returncode == 0
    c = (tmp_path / "ports" / "esp32" / "uart.c").read_text(encoding="utf-8")
    assert "#define RXFIFO_FULL_THR (SOC_UART_FIFO_LEN / 4)" in c
    assert "UART_INTR_RXFIFO_TOUT | UART_INTR_RXFIFO_OVF);" in c
    reset = c.index("uart_ll_rxfifo_rst(repl_hal.dev);")
    assert reset < c.index("len = uart_hal_get_rxfifo_len(&repl_hal);")


def test_the_stdin_ring_patch_is_idempotent_on_a_warm_tree(tmp_path):
    f = _mphalport(tmp_path)
    assert _stdin_ring(tmp_path).returncode == 0
    once = f.read_text(encoding="utf-8")
    uart = (tmp_path / "ports" / "esp32" / "uart.c").read_text(encoding="utf-8")
    r = _stdin_ring(tmp_path)
    assert r.returncode == 0 and r.stdout.strip() == ""
    assert f.read_text(encoding="utf-8") == once
    assert (tmp_path / "ports" / "esp32" / "uart.c").read_text(
        encoding="utf-8") == uart


def test_a_tree_with_the_ring_but_not_the_wake_gets_the_wake(tmp_path):
    """Each file carries its own marker: a build tree that took the ring
    before the wake existed takes the wake and leaves the ring alone."""
    f = _mphalport(tmp_path)
    assert _stdin_ring(tmp_path).returncode == 0
    ring = f.read_text(encoding="utf-8")
    (tmp_path / "ports" / "esp32" / "uart.c").write_text(_UART_STOCK,
                                                         encoding="utf-8")
    assert _stdin_ring(tmp_path).returncode == 0
    assert f.read_text(encoding="utf-8") == ring
    assert "vTaskNotifyGiveFromISR" in (
        tmp_path / "ports" / "esp32" / "uart.c").read_text(encoding="utf-8")


def test_a_stdin_ring_line_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    """A silent no-op is a board back on 260 bytes, which drops a long line
    whenever a collection lands in it and names nothing."""
    f = _mphalport(tmp_path, _MPHALPORT_STOCK.replace("[260]", "[512]"))
    before = f.read_text(encoding="utf-8")
    r = _stdin_ring(tmp_path)
    assert r.returncode != 0
    assert "did not apply" in r.stderr and "ring array" in r.stderr
    assert f.read_text(encoding="utf-8") == before


# -- machine.SDCard in multi-block runs ----------------------------------------

_SDCARD_STOCK = """\
#include "sdmmc_cmd.h"
#define _SECTOR_SIZE(self) (self->card.csd.sector_size)

static mp_obj_t machine_sdcard_readblocks(mp_obj_t self_in, mp_obj_t block_num, mp_obj_t buf) {
    mp_get_buffer_raise(buf, &bufinfo, MP_BUFFER_WRITE);
    err = sdmmc_read_sectors(&(self->card), bufinfo.buf, mp_obj_get_int(block_num), bufinfo.len / _SECTOR_SIZE(self));
    return mp_obj_new_bool(err == ESP_OK);
}

static mp_obj_t machine_sdcard_writeblocks(mp_obj_t self_in, mp_obj_t block_num, mp_obj_t buf) {
    mp_get_buffer_raise(buf, &bufinfo, MP_BUFFER_READ);
    err = sdmmc_write_sectors(&(self->card), bufinfo.buf, mp_obj_get_int(block_num), bufinfo.len / _SECTOR_SIZE(self));
    return mp_obj_new_bool(err == ESP_OK);
}
"""


def _sdcard(tmp_path, text=_SDCARD_STOCK):
    p = tmp_path / "ports" / "esp32"
    p.mkdir(parents=True, exist_ok=True)
    f = p / "machine_sdcard.c"
    f.write_text(text, encoding="utf-8")
    return f, sh("moybyte_patch_sdcard_runs", MPY_DIR=str(tmp_path),
                 REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def test_the_sdcard_patch_routes_both_block_verbs_through_the_runs(tmp_path):
    """IDF moves a PSRAM buffer one single-block command per sector; both
    verbs go through the run helper instead, and the helper is defined before
    the first of them."""
    f, r = _sdcard(tmp_path)
    assert r.returncode == 0, r.stderr
    c = f.read_text(encoding="utf-8")
    assert "sdmmc_read_sectors(&(self->card), bufinfo.buf" not in c
    assert "sdmmc_write_sectors(&(self->card), bufinfo.buf" not in c
    helper = c.index("static esp_err_t moybyte_sd_xfer(")
    assert helper < c.index("moybyte_sd_xfer(&(self->card), bufinfo.buf, "
                            "mp_obj_get_int(block_num), bufinfo.len / "
                            "_SECTOR_SIZE(self), false);")
    assert helper < c.index("_SECTOR_SIZE(self), true);")


def test_the_sdcard_patch_is_idempotent_and_refuses_a_changed_line(tmp_path):
    f, r = _sdcard(tmp_path)
    once = f.read_text(encoding="utf-8")
    r = sh("moybyte_patch_sdcard_runs", MPY_DIR=str(tmp_path),
           REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
    assert r.returncode == 0 and f.read_text(encoding="utf-8") == once
    g, r = _sdcard(tmp_path / "b", _SDCARD_STOCK.replace("bufinfo.len /", "n /"))
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert g.read_text(encoding="utf-8") == _SDCARD_STOCK.replace(
        "bufinfo.len /", "n /")


# -- LittleFS's sizes on a flash store ------------------------------------------

_LFS_STOCK = """\
static const mp_arg_t lfs_make_allowed_args[] = {
    { MP_QSTR_, MP_ARG_REQUIRED | MP_ARG_OBJ, {.u_obj = MP_OBJ_NULL} },
    { MP_QSTR_readsize, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 32} },
    { MP_QSTR_progsize, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 32} },
    { MP_QSTR_lookahead, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 32} },
};
"""


def _lfs(tmp_path, text=_LFS_STOCK):
    p = tmp_path / "extmod"
    p.mkdir(parents=True, exist_ok=True)
    f = p / "vfs_lfs.c"
    f.write_text(text, encoding="utf-8")
    return f, sh("moybyte_patch_lfs_sizes", MPY_DIR=str(tmp_path),
                 REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def test_the_lfs_patch_moves_two_defaults_and_not_the_read_size(tmp_path):
    """The defaults are the whole change: `_boot.py` mounts the store with no
    sizes named. The read size stays stock."""
    f, r = _lfs(tmp_path)
    assert r.returncode == 0, r.stderr
    c = f.read_text(encoding="utf-8")
    assert "{ MP_QSTR_progsize, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 256} }," in c
    assert "{ MP_QSTR_lookahead, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 256} }," in c
    assert "{ MP_QSTR_readsize, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 32} }," in c


def test_the_lfs_patch_is_idempotent_and_refuses_a_changed_line(tmp_path):
    f, _r = _lfs(tmp_path)
    once = f.read_text(encoding="utf-8")
    r = sh("moybyte_patch_lfs_sizes", MPY_DIR=str(tmp_path),
           REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
    assert r.returncode == 0 and f.read_text(encoding="utf-8") == once
    changed = _LFS_STOCK.replace("lookahead, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 32}",
                                 "lookahead, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 64}")
    g, r = _lfs(tmp_path / "b", changed)
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert g.read_text(encoding="utf-8") == changed


# -- an equal-length slice store ------------------------------------------------

def _slice_store_stock():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import patch_slice_store
    finally:
        sys.path.pop(0)
    return patch_slice_store


def _obj_h(tmp_path, macro):
    p = tmp_path / "py"
    p.mkdir(parents=True, exist_ok=True)
    f = p / "obj.h"
    f.write_text("// Note: dest and slice regions may overlap\n" + macro + "\n", encoding="utf-8")
    return f, sh("moybyte_patch_slice_store", MPY_DIR=str(tmp_path),
                 REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def test_the_slice_store_patch_is_idempotent_and_refuses_a_changed_macro(tmp_path):
    pss = _slice_store_stock()
    f, r = _obj_h(tmp_path, pss.STOCK)
    assert r.returncode == 0, r.stderr
    once = f.read_text(encoding="utf-8")
    assert pss.MARKER in once and pss.STOCK not in once
    r = sh("moybyte_patch_slice_store", MPY_DIR=str(tmp_path),
           REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
    assert r.returncode == 0 and f.read_text(encoding="utf-8") == once
    changed = pss.STOCK.replace("(dest_len - end)", "((dest_len) - (end))")
    g, r = _obj_h(tmp_path / "b", changed)
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert pss.MARKER not in g.read_text(encoding="utf-8")


_SLICE_HARNESS = r"""
#include <stdio.h>
#include <string.h>
%s
%s
int main(void) {
    int bad = 0;
    for (size_t isz = 1; isz <= 4; isz *= 2) {
        for (size_t len = 0; len <= 9; len++) {
            for (long beg = 0; beg <= (long)len; beg++) {
                for (long end = beg; end <= (long)len; end++) {
                    for (size_t sl = 0; sl <= (size_t)(end - beg); sl++) {
                        for (int alias = 0; alias < 2; alias++) {
                            unsigned char a[64], b[64], src[64];
                            for (int i = 0; i < 64; i++) { a[i] = b[i] = (unsigned char)(i * 7 + 1); src[i] = (unsigned char)(200 - i); }
                            unsigned char *sa = alias ? a + (beg * isz) : src;
                            unsigned char *sb = alias ? b + (beg * isz) : src;
                            STOCK_no_grow(a, len, beg, end, sa, sl, isz);
                            mp_seq_replace_slice_no_grow(b, len, beg, end, sb, sl, isz);
                            if (memcmp(a, b, sizeof a)) { bad++; }
                        }
                    }
                }
            }
        }
    }
    printf("%%d\n", bad);
    return bad != 0;
}
"""


def test_the_patched_slice_store_writes_what_the_stock_one_does(tmp_path):
    """Every no-grow store of every length, slice and item size, the slice from
    another buffer and from inside the destination: the patched macro leaves the
    buffer byte for byte as the stock one does. The bounds are signed, as a
    list's are (mp_bound_slice_t), and -Wextra holds the macro to the
    sign-compare warning mpy-cross builds under."""
    import shutil
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc is None:
        pytest.skip("no C compiler")
    pss = _slice_store_stock()
    src = tmp_path / "h.c"
    stock = pss.STOCK.replace("mp_seq_replace_slice_no_grow", "STOCK_no_grow")
    src.write_text(_SLICE_HARNESS % (stock, pss.PATCHED), encoding="utf-8")
    exe = tmp_path / "h"
    c = subprocess.run([cc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-o", str(exe), str(src)],
                       capture_output=True, text=True)
    assert c.returncode == 0, c.stderr
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "0", r.stdout


# -- a hash map grows at three quarters full ------------------------------------

def _map_load_c(tmp_path, hunks):
    p = tmp_path / "py"
    p.mkdir(parents=True, exist_ok=True)
    f = p / "map.c"
    f.write_text("#include \"py/runtime.h\"\n\n" + "\n// ...\n\n".join(hunks),
                 encoding="utf-8")
    return f, sh("moybyte_patch_map_load", MPY_DIR=str(tmp_path),
                 REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def test_the_map_load_patch_is_idempotent_and_refuses_a_changed_hunk(tmp_path):
    """Both hunks land, the rehash and the insert; a warm tree is left as it
    is, and a stock tree where either hunk changed shape stops the build with
    nothing written."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import patch_map_load as pml
    finally:
        sys.path.pop(0)
    stock = [s for s, _p in pml.HUNKS]
    f, r = _map_load_c(tmp_path, stock)
    assert r.returncode == 0, r.stderr
    once = f.read_text(encoding="utf-8")
    assert pml.MARKER in once
    assert once.count("MOY_MAP_CROWDED(") == 3
    r = sh("moybyte_patch_map_load", MPY_DIR=str(tmp_path),
           REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
    assert r.returncode == 0 and f.read_text(encoding="utf-8") == once
    for i in range(len(stock)):
        changed = list(stock)
        changed[i] = changed[i].replace("    ", "  ", 1)
        g, r = _map_load_c(tmp_path / ("b%d" % i), changed)
        assert r.returncode != 0 and "did not apply" in r.stderr
        assert pml.MARKER not in g.read_text(encoding="utf-8")


# -- a lookup finds a name's hash in RAM ------------------------------------------

def _hash_near_tree(tmp_path, hunks):
    texts = {}
    for name, stock in hunks:
        texts.setdefault(name, []).append(stock)
    for name, parts in texts.items():
        f = tmp_path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("// ...\n".join(parts), encoding="utf-8")
    return sh("moybyte_patch_qstr_hash_near", MPY_DIR=str(tmp_path),
              REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def test_the_hash_near_patch_is_idempotent_and_refuses_a_changed_hunk(tmp_path):
    """Its three hunks land in qstr.h, qstr.c and map.c; a warm tree is left as
    it is, and a stock tree where a hunk changed shape stops the build with
    nothing written."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import patch_qstr_hash_near as phn
    finally:
        sys.path.pop(0)
    stock = [(n, s) for n, s, _p in phn.HUNKS]
    r = _hash_near_tree(tmp_path / "a", stock)
    assert r.returncode == 0, r.stderr
    once = {n: (tmp_path / "a" / n).read_text(encoding="utf-8") for n, _s in stock}
    assert phn.MARKER in once["py/qstr.h"] and "moy_qstr_hash(" in once["py/map.c"]
    r = sh("moybyte_patch_qstr_hash_near", MPY_DIR=str(tmp_path / "a"),
           REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
    assert r.returncode == 0
    assert once == {n: (tmp_path / "a" / n).read_text(encoding="utf-8") for n in once}
    for i in range(len(stock)):
        changed = list(stock)
        changed[i] = (changed[i][0], changed[i][1].replace("qstr_", "qstr__", 1))
        d = tmp_path / ("b%d" % i)
        r = _hash_near_tree(d, changed)
        assert r.returncode != 0 and "did not apply" in r.stderr
        assert "moy_qstr" not in "".join(p.read_text(encoding="utf-8") for p in d.rglob("*.?"))


_HASH_NEAR_HARNESS = r"""
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
typedef size_t qstr;
typedef size_t mp_uint_t;
#define MICROPY_QSTR_BYTES_IN_HASH (2)
#define MOY_QSTR_HASHES (64)
#define MP_STATIC_ASSERT(c) _Static_assert(c, #c)
static unsigned era, reads;
%s
%s
}
mp_uint_t qstr_hash(qstr q) { reads++; return (q * 40503u + era * 77u) & 0xffff; }
int main(void) {
    for (era = 0; era < 3; era++) {
        qstr_init();
        for (int round = 0; round < 3; round++)
            for (qstr q = 0; q < 70000; q += round == 2 ? 1 : 63)
                for (int twice = 0; twice < 2; twice++)
                    if (moy_qstr_hash(q) != ((q * 40503u + era * 77u) & 0xffff) && q) {
                        printf("%%zu\n", q);
                        return 1;
                    }
    }
    reads = 0;
    moy_qstr_hash(5), moy_qstr_hash(6), moy_qstr_hash(5), moy_qstr_hash(6);
    printf("%%u\n", reads);
    return 0;
}
"""


def test_a_name_s_hash_read_near_is_the_pool_s(tmp_path):
    """Every number a name can have, those past the table's 16 bits and those
    that share a place included, reads the hash its pool holds, also after a
    restart gave the numbers to other names; a name asked again reads no
    pool."""
    import shutil
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc is None:
        pytest.skip("no C compiler")
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import patch_qstr_hash_near as phn
    finally:
        sys.path.pop(0)
    src = tmp_path / "h.c"
    src.write_text(_HASH_NEAR_HARNESS % (phn.HUNKS[0][2], phn.HUNKS[1][2]), encoding="utf-8")
    exe = tmp_path / "h"
    c = subprocess.run([cc, "-std=c11", "-Wall", "-Werror", "-o", str(exe), str(src)],
                       capture_output=True, text=True)
    assert c.returncode == 0, c.stderr
    r = subprocess.run([str(exe)], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "2", r.stdout


# -- a world's actor is an immediate object ---------------------------------------

def test_the_actor_value_patch_is_idempotent_and_refuses_a_changed_hunk(tmp_path):
    """Its three hunks land in mp_obj_get_type; a warm tree is left as it is,
    and a stock tree where a hunk changed shape stops the build with nothing
    written."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import patch_actor_value as pav
    finally:
        sys.path.pop(0)

    def patched(where, hunks):
        f = where / "py" / "obj.c"
        if hunks is not None:
            f.parent.mkdir(parents=True)
            f.write_text("\n// ...\n\n".join(hunks), encoding="utf-8")
        return f, sh("moybyte_patch_actor_value", MPY_DIR=str(where), REPO_ROOT=str(ROOT),
                     BUILD_PYTHON=sys.executable)

    stock = [s for s, _p in pav.HUNKS]
    f, r = patched(tmp_path / "a", stock)
    assert r.returncode == 0, r.stderr
    once = f.read_text(encoding="utf-8")
    assert pav.MARKER in once and once.count("return &moy_type_actor;") == 2
    f, r = patched(tmp_path / "a", None)
    assert r.returncode == 0 and f.read_text(encoding="utf-8") == once
    for i in range(len(stock)):
        changed = list(stock)
        changed[i] = changed[i].replace("o_in", "o", 1)
        f, r = patched(tmp_path / ("b%d" % i), changed)
        assert r.returncode != 0 and "did not apply" in r.stderr
        assert pav.MARKER not in f.read_text(encoding="utf-8")


def test_every_board_that_takes_the_world_patches_its_actors_in():
    """moy_world's actors are values only under the patch: a board.toml that
    takes the module and a build.sh that does not patch would crash at the
    first actor's type."""
    for toml in sorted((ROOT / "firmware").glob("*/board.toml")):
        takes = '[[native.shared.take]]\nmodule = "moy_world"' in toml.read_text(encoding="utf-8")
        calls = re.search(r"^\s*moybyte_patch_actor_value\b", (toml.parent / "build.sh").read_text(encoding="utf-8"),
                          re.M) is not None
        assert takes == calls, toml.parent.name


# -- a found extensible built-in enters sys.modules ------------------------------

def _import_cache():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import patch_import_cache
    finally:
        sys.path.pop(0)
    return patch_import_cache


def _builtinimport(tmp_path, body):
    p = tmp_path / "py"
    p.mkdir(parents=True, exist_ok=True)
    f = p / "builtinimport.c"
    f.write_text("        #if MICROPY_HAVE_REGISTERED_EXTENSIBLE_MODULES\n" + body
                 + "        #endif\n", encoding="utf-8")
    return f, sh("moybyte_patch_import_cache", MPY_DIR=str(tmp_path),
                 REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def test_the_import_cache_patch_is_idempotent_and_refuses_a_changed_fallback(tmp_path):
    """The fallback gains the one store into the loaded-modules dict and keeps
    its return; a warm tree is left as it is, and a stock fallback that changed
    shape stops the build with nothing written."""
    pic = _import_cache()
    f, r = _builtinimport(tmp_path, pic.STOCK)
    assert r.returncode == 0, r.stderr
    once = f.read_text(encoding="utf-8")
    assert pic.MARKER in once and pic.STOCK not in once
    assert "MP_MAP_LOOKUP_ADD_IF_NOT_FOUND)->value = module_obj;" in once
    assert once.count("return module_obj;") == 1
    r = sh("moybyte_patch_import_cache", MPY_DIR=str(tmp_path),
           REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
    assert r.returncode == 0 and f.read_text(encoding="utf-8") == once
    changed = pic.STOCK.replace("level_mod_name, true", "full_mod_name, true")
    g, r = _builtinimport(tmp_path / "b", changed)
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert pic.MARKER not in g.read_text(encoding="utf-8")


# -- a cart's machine code in PSRAM, run through the I-bus ---------------------------

def _native_psram():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import patch_native_code_psram
    finally:
        sys.path.pop(0)
    return patch_native_code_psram


def _main_c(tmp_path, text):
    p = tmp_path / "ports" / "esp32"
    p.mkdir(parents=True, exist_ok=True)
    f = p / "main.c"
    f.write_text(text, encoding="utf-8")
    return f, sh("moybyte_patch_native_code_psram", MPY_DIR=str(tmp_path),
                 REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def test_the_native_code_psram_patch_matches_both_pinned_releases_and_is_idempotent(tmp_path):
    """The stock commit is v1.28.0's and v1.29.0's verbatim (the mp_task
    fixtures); patched, it allocates from PSRAM only, writes through the D-bus
    and returns the I-bus address after both cache operations, and a warm tree
    is left as it is."""
    np = _native_psram()
    for tag in ("v1.28.0", "v1.29.0"):
        stock = (ROOT / "tests" / "fixtures" / "mp_task" / ("main_%s.c" % tag)).read_text(
            encoding="utf-8")
        f, r = _main_c(tmp_path / tag, stock)
        assert r.returncode == 0, r.stderr
        once = f.read_text(encoding="utf-8")
        assert np.MARKER in once and np.STOCK not in once
        assert "MALLOC_CAP_EXEC" not in once
        body = once[once.index("void *esp_native_code_commit"):]
        assert (body.index("memcpy(node->data") < body.index("DIR_C2M")
                < body.index("DIR_M2C") < body.index("return p;"))
        r = sh("moybyte_patch_native_code_psram", MPY_DIR=str(tmp_path / tag),
               REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
        assert r.returncode == 0 and f.read_text(encoding="utf-8") == once


def test_a_native_commit_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    np = _native_psram()
    changed = np.STOCK.replace("MALLOC_CAP_EXEC", "MALLOC_CAP_EXEC | MALLOC_CAP_32BIT")
    f, r = _main_c(tmp_path, changed)
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert f.read_text(encoding="utf-8") == changed


# -- a P4's I-caches let go of new native code ------------------------------------

def _native_icache():
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import patch_native_code_icache
    finally:
        sys.path.pop(0)
    return patch_native_code_icache


_ICACHE_FILES = (("py/emitglue.c", "emitglue_%s.c"),
                 ("ports/esp32/mphalport.h", "mphalport_%s.h"),
                 ("ports/esp32/mphalport.c", "mphalport_%s.c"))


def _icache_tree(root, tag):
    for rel, fix in _ICACHE_FILES:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text((ROOT / "tests" / "fixtures" / "micropython" / (fix % tag)).read_text(
            encoding="utf-8"), encoding="utf-8")
    return lambda: sh("moybyte_patch_native_code_icache", MPY_DIR=str(root),
                      REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


def test_the_native_code_icache_patch_matches_both_pinned_releases_and_is_idempotent(tmp_path):
    """The three stock sites are v1.28.0's and v1.29.0's verbatim
    (tests/fixtures/micropython/); patched, the RISC-V branch invalidates the
    I-cache after it cleans the D-cache, the P4 alone defines the hook, which
    invalidates the I-caches only, under the cache sync lock, then fence.i;
    and a warm tree is left as it is."""
    ic = _native_icache()
    for tag in ("v1.28.0", "v1.29.0"):
        run = _icache_tree(tmp_path / tag, tag)
        r = run()
        assert r.returncode == 0, r.stderr
        texts = {rel: (tmp_path / tag / rel).read_text(encoding="utf-8")
                 for rel, _ in _ICACHE_FILES}
        assert all(ic.MARKER in t for t in texts.values())
        glue = texts["py/emitglue.c"]
        riscv = glue[glue.index("#elif defined(__riscv)"):]
        assert (riscv.index("MP_HAL_CLEAN_DCACHE(fun_data")
                < riscv.index("MP_HAL_INVALIDATE_ICACHE(fun_data") < riscv.index("#endif\n\n"))
        h = texts["ports/esp32/mphalport.h"]
        p4 = h[h.index("#if CONFIG_IDF_TARGET_ESP32P4"):]
        assert p4.index("#define MP_HAL_INVALIDATE_ICACHE") < p4.index("#endif")
        c = texts["ports/esp32/mphalport.c"]
        body = c[c.index("void mp_hal_invalidate_icache"):]
        assert (body.index("esp_cache_sync_ops_enter_critical_section")
                < body.index("cache_ll_l1_invalidate_icache_addr(CACHE_LL_ID_ALL")
                < body.index("esp_cache_sync_ops_exit_critical_section")
                < body.index("fence.i"))
        assert "esp_cache_msync" not in body  # its M2C drops the data lines too
        r = run()
        assert r.returncode == 0 and all(
            (tmp_path / tag / rel).read_text(encoding="utf-8") == texts[rel]
            for rel, _ in _ICACHE_FILES)


def test_a_native_icache_site_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    ic = _native_icache()
    run = _icache_tree(tmp_path, "v1.28.0")
    glue = tmp_path / "py" / "emitglue.c"
    changed = glue.read_text(encoding="utf-8").replace(
        "    // Flush the D-cache.\n    MP_HAL_CLEAN_DCACHE(fun_data, fun_len);\n    #endif\n",
        "    MP_HAL_CLEAN_DCACHE(fun_data, fun_len);\n    #endif\n")
    glue.write_text(changed, encoding="utf-8")
    before = {rel: (tmp_path / rel).read_text(encoding="utf-8") for rel, _ in _ICACHE_FILES}
    r = run()
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert all((tmp_path / rel).read_text(encoding="utf-8") == before[rel]
               for rel, _ in _ICACHE_FILES)
    assert ic.MARKER not in "".join(before.values())


# -- the VM's thread state in a __thread variable ---------------------------------

def test_the_thread_state_patch_is_idempotent_and_refuses_a_changed_pair(tmp_path):
    """MP_STATE_THREAD reads the __thread variable in place and set_state writes
    it and still the TLS slot; a warm tree is left as it is, and a stock pair
    that changed shape stops the build with nothing written."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import patch_thread_state_tls as pts
    finally:
        sys.path.pop(0)

    def port(root, body):
        d = root / "ports" / "esp32"
        d.mkdir(parents=True, exist_ok=True)
        f = d / "mpthreadport.c"
        f.write_text("#include \"py/mpthread.h\"\n\n" + body + "\nint x;\n",
                     encoding="utf-8")
        (root / "py").mkdir(exist_ok=True)
        for name, stock, _patched in pts.HUNKS[1:]:
            (root / name).write_text(stock, encoding="utf-8")
        return f, sh("moybyte_patch_thread_state_tls", MPY_DIR=str(root),
                     REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)

    f, r = port(tmp_path, pts.STOCK)
    assert r.returncode == 0, r.stderr
    once = f.read_text(encoding="utf-8")
    assert pts.MARKER in once and pts.STOCK not in once
    assert "    return moy_thread_state;\n" in once
    assert "vTaskSetThreadLocalStoragePointer(NULL, 1, state);" in once
    assert "#define MOY_THREAD_STATE (moy_thread_state)" in \
        (tmp_path / "ports" / "esp32" / "mpthreadport.h").read_text(encoding="utf-8")
    assert "#define MP_STATE_THREAD(x) (MOY_THREAD_STATE->x)" in \
        (tmp_path / "py" / "mpstate.h").read_text(encoding="utf-8")
    r = sh("moybyte_patch_thread_state_tls", MPY_DIR=str(tmp_path),
           REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
    assert r.returncode == 0 and f.read_text(encoding="utf-8") == once
    g, r = port(tmp_path / "b", pts.STOCK.replace("(NULL, 1)", "(NULL, 2)"))
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert pts.MARKER not in g.read_text(encoding="utf-8")


def test_a_repr_line_that_changed_shape_FAILS_rather_than_no_ops(tmp_path):
    """The guard is the point: a silent no-op is a board quietly running boxed
    floats again, which costs a 130-175ms GC hitch -- and, since the ESP-NOW
    work, makes that board unable to hold a match at all, because the two sims
    would diverge on float width alone."""
    f = _mpconfig(tmp_path, "#define MICROPY_OBJ_REPR (MICROPY_OBJ_REPR_B)")
    r = sh("moybyte_patch_repr_c", MPY_DIR=str(tmp_path))
    assert r.returncode != 0
    assert "REPR_C patch did not apply" in r.stderr
    assert "MICROPY_OBJ_REPR_B" in f.read_text(encoding="utf-8")


def test_the_PSRAM_retune_patch_is_inert_where_the_file_does_not_exist(tmp_path):
    """S3-only: it patches the S3 port of the MSPI timing tuner, so on the P4
    there is nothing to patch and that must be silence, not a failure."""
    (tmp_path / "components").mkdir()
    r = sh("moybyte_patch_psram_retune",
           IDF_DIR=str(tmp_path), REPO_ROOT=str(ROOT))
    assert r.returncode == 0 and r.stdout.strip() == ""


def test_the_native_code_free_patch_skips_an_already_patched_tree(tmp_path):
    f = _mpconfig(tmp_path, "#define moybyte_native_code_free 1")
    r = sh("moybyte_patch_native_code_free",
           MPY_DIR=str(tmp_path), REPO_ROOT=str(ROOT))
    assert r.returncode == 0 and r.stdout.strip() == ""
    assert "moybyte_native_code_free" in f.read_text(encoding="utf-8")


# -- the ESP-IDF checkout -------------------------------------------------------


def _idf(path, version):
    """An ESP-IDF checkout in the two shapes the resolver reads."""
    major, minor, patch = version.lstrip("v").split(".")
    (path / "tools" / "cmake").mkdir(parents=True)
    (path / "export.sh").write_text("return 0\n", encoding="utf-8")
    (path / "tools" / "cmake" / "version.cmake").write_text(
        "set(IDF_VERSION_MAJOR %s)\nset(IDF_VERSION_MINOR %s)\n"
        "set(IDF_VERSION_PATCH %s)\n\n"
        'set(ENV{IDF_VERSION} "${IDF_VERSION_MAJOR}.${IDF_VERSION_MINOR}")\n'
        % (major, minor, patch), encoding="utf-8")
    return path


def _pinned():
    r = sh('echo "$MOYBYTE_IDF_VER"')
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_the_idf_version_is_read_from_the_checkout_not_its_tags(tmp_path):
    idf = _idf(tmp_path / "esp-idf", "v5.5.6")
    r = sh("moybyte_idf_version '%s'" % idf)
    assert r.returncode == 0 and r.stdout.strip() == "v5.5.6"


def test_a_sibling_checkout_at_the_pinned_release_is_reused(tmp_path):
    sib = _idf(tmp_path / "sibling" / "esp-idf", _pinned())
    r = sh("moybyte_resolve_idf '%s' && echo \"IDF=$IDF_DIR\"" % sib,
           BUILD_DIR=str(tmp_path / "own"))
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().endswith("IDF=%s" % sib)
    assert not (tmp_path / "own").exists()


def test_a_checkout_at_another_release_STOPS_the_build(tmp_path):
    """A warm tree at the old release would compile, with the IDF patches cut
    against other sources, and the image would say nothing about it."""
    sib = _idf(tmp_path / "sibling" / "esp-idf", "v5.5.1")
    r = sh("moybyte_resolve_idf '%s'" % sib, BUILD_DIR=str(tmp_path / "own"))
    assert r.returncode != 0
    assert "is ESP-IDF v5.5.1" in r.stderr and _pinned() in r.stderr
    assert not (tmp_path / "own").exists()


def test_an_explicit_IDF_DIR_is_held_to_the_pin_too(tmp_path):
    old = _idf(tmp_path / "mine", "v5.4.2")
    r = sh("moybyte_resolve_idf", IDF_DIR=str(old), BUILD_DIR=str(tmp_path))
    assert r.returncode != 0 and "is ESP-IDF v5.4.2" in r.stderr


@pytest.mark.parametrize("chip,cc", [("esp32s3", "xtensa-esp32s3-elf-gcc"),
                                     ("esp32p4", "riscv32-esp-elf-gcc"),
                                     ("esp32c6", "riscv32-esp-elf-gcc")])
def test_the_tools_probe_asks_for_the_chips_own_compiler(chip, cc):
    """idf.py on PATH says nothing about the chip: the P4's build installs
    the RISC-V compiler only, and an S3 build after it must still install
    Xtensa rather than configure against a compiler that is not there."""
    r = sh("moybyte_idf_compiler %s" % chip)
    assert r.returncode == 0 and r.stdout.strip() == cc


_WLAN = """\
    #if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)
    { MP_ROM_QSTR(MP_QSTR_SEC_WPA_ENT), MP_ROM_INT(WIFI_AUTH_WPA_ENTERPRISE) },
    #endif
};
static MP_DEFINE_CONST_DICT(wlan_if_locals_dict, wlan_if_locals_dict_table);

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)
_Static_assert(WIFI_AUTH_MAX == 17, "Synchronize");
#elif ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 4, 0)
_Static_assert(WIFI_AUTH_MAX == 16, "Synchronize");
#endif
"""


def _wlan(tmp_path, text=_WLAN):
    f = tmp_path / "ports" / "esp32" / "network_wlan.c"
    f.parent.mkdir(parents=True)
    f.write_text(text, encoding="utf-8")
    return f


def test_the_wlan_auth_max_edit_takes_v5_5_6s_appended_mode(tmp_path):
    f = _wlan(tmp_path)
    for _ in range(2):
        r = sh("moybyte_mpy_wlan_auth_max", MPY_DIR=str(tmp_path))
        assert r.returncode == 0, r.stderr
    c = f.read_text(encoding="utf-8")
    assert c.count("VERSION_VAL(5, 5, 6)") == 1
    assert "WIFI_AUTH_MAX == 17 || WIFI_AUTH_MAX == 18" in c
    assert "#elif ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)\n" \
           "_Static_assert(WIFI_AUTH_MAX == 17, " in c
    assert c.startswith("    #if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)\n")


def test_a_wlan_auth_max_line_that_changed_shape_FAILS(tmp_path):
    f = _wlan(tmp_path, _WLAN.replace("== 17", "== 19"))
    r = sh("moybyte_mpy_wlan_auth_max", MPY_DIR=str(tmp_path))
    assert r.returncode != 0 and "changed shape" in r.stderr
    assert "Moybyte" not in f.read_text(encoding="utf-8")


_USJ = """\
void usb_serial_jtag_init(void) {
    usb_serial_jtag_ll_clr_intsts_mask(USB_SERIAL_JTAG_INTR_SERIAL_OUT_RECV_PKT |
        USB_SERIAL_JTAG_INTR_SOF);
    usb_serial_jtag_ll_ena_intr_mask(USB_SERIAL_JTAG_INTR_SERIAL_OUT_RECV_PKT |
        USB_SERIAL_JTAG_INTR_SOF | USB_SERIAL_JTAG_INTR_SERIAL_IN_EMPTY);
    ESP_ERROR_CHECK(esp_intr_alloc(ETS_USB_SERIAL_JTAG_INTR_SOURCE, ESP_INTR_FLAG_LEVEL1,
        usb_serial_jtag_isr_handler, NULL, NULL));
}
"""


def _usj_sof(tmp_path, text=_USJ):
    f = tmp_path / "ports" / "esp32" / "usb_serial_jtag.c"
    f.parent.mkdir(parents=True)
    f.write_text(text, encoding="utf-8")
    return f


def test_the_usj_console_leaves_the_sof_bit_to_esp_idfs_monitor(tmp_path):
    """ESP-IDF v5.5.6's console VFS drops every write while its connection
    monitor has not seen the raw SOF bit in a tick; an ISR enabled for SOF
    clears it each millisecond, so the edit keeps SOF out of the enable mask
    (the stale-bit clear before it stays)."""
    f = _usj_sof(tmp_path)
    for _ in range(2):
        r = sh("moybyte_mpy_usj_sof", MPY_DIR=str(tmp_path))
        assert r.returncode == 0, r.stderr
    c = f.read_text(encoding="utf-8")
    enable = c.split("usb_serial_jtag_ll_ena_intr_mask(", 1)[1].split(";", 1)[0]
    assert "SOF" not in enable and "SERIAL_IN_EMPTY" in enable
    assert c.count("Moybyte: no SOF interrupt") == 1


def test_a_usj_enable_that_changed_shape_FAILS(tmp_path):
    f = _usj_sof(tmp_path, _USJ.replace("INTR_SOF | USB", "INTR_SOF |  USB"))
    r = sh("moybyte_mpy_usj_sof", MPY_DIR=str(tmp_path))
    assert r.returncode != 0 and "changed shape" in r.stderr
    assert "Moybyte" not in f.read_text(encoding="utf-8")


_USJ_TX = """\
void usb_serial_jtag_tx_strn(const char *str, size_t len) {
    while (len) {
        size_t l = len;
        if (l > USB_SERIAL_JTAG_PACKET_SZ_BYTES) {
            l = USB_SERIAL_JTAG_PACKET_SZ_BYTES;
        }
        TickType_t start_tick = xTaskGetTickCount();
        while (!usb_serial_jtag_ll_txfifo_writable()) {
            TickType_t now_tick = xTaskGetTickCount();
            if (!terminal_connected || now_tick > (start_tick + pdMS_TO_TICKS(200))) {
                terminal_connected = false;
                return;
            }
        }
        terminal_connected = true;
        l = usb_serial_jtag_ll_write_txfifo((const uint8_t *)str, l);
        str += l;
        len -= l;
        usb_serial_jtag_ll_ena_intr_mask(USB_SERIAL_JTAG_INTR_SERIAL_IN_EMPTY);
    }
    usb_serial_jtag_ll_txfifo_flush();
}
"""


def test_the_usj_write_gives_up_on_a_port_no_host_asks(tmp_path):
    """MicroPython's write spun 200 ms on a full FIFO whose port was closed,
    which stopped a cart's frame when the loop printed (#66): the edit gives
    up once no IN token has asked for the FIFO in MOYBYTE_USJ_ASKED_US, and
    keeps the 200 ms bound for a host that keeps asking."""
    f = _usj_sof(tmp_path, _USJ_TX)
    for _ in range(2):
        r = sh("moybyte_mpy_usj_tx", MPY_DIR=str(tmp_path))
        assert r.returncode == 0, r.stderr
    c = f.read_text(encoding="utf-8")
    assert c.count("Moybyte: a port no host asks") == 1
    wait = c.split("while (!usb_serial_jtag_ll_txfifo_writable()) {", 1)[1].split("return;", 1)[0]
    assert "USB_SERIAL_JTAG_INTR_TOKEN_REC_IN_EP1" in wait
    assert "now_us - asked > 3000" in wait
    assert "pdMS_TO_TICKS(200)" in wait
    before = c.split("while (!usb_serial_jtag_ll_txfifo_writable()) {", 1)[0]
    assert "mp_uint_t asked = mp_hal_ticks_us();" in before


# The edit's first form, as a tree kept from an earlier build carries it.
_USJ_TX_FIRST = _USJ_TX.replace(
    "        while (!usb_serial_jtag_ll_txfifo_writable()) {\n",
    "        // Moybyte: a closed port asks nothing: no IN token for 3000 us and the\n"
    "        // terminal is gone (tools/esp32_build_lib.sh, moybyte_mpy_usj_tx).\n"
    "        usb_serial_jtag_ll_clr_intsts_mask(USB_SERIAL_JTAG_INTR_TOKEN_REC_IN_EP1);\n"
    "        mp_uint_t asked = mp_hal_ticks_us();\n"
    "        while (!usb_serial_jtag_ll_txfifo_writable()) {\n").replace(
    "            if (!terminal_connected || now_tick > (start_tick + pdMS_TO_TICKS(200))) {\n",
    "            if (usb_serial_jtag_ll_get_intraw_mask() & USB_SERIAL_JTAG_INTR_TOKEN_REC_IN_EP1) {\n"
    "                usb_serial_jtag_ll_clr_intsts_mask(USB_SERIAL_JTAG_INTR_TOKEN_REC_IN_EP1);\n"
    "                asked = mp_hal_ticks_us();\n"
    "            }\n"
    "            if (!terminal_connected || mp_hal_ticks_us() - asked > 3000\n"
    "                || now_tick > (start_tick + pdMS_TO_TICKS(200))) {\n")


def test_a_tree_with_the_usj_edits_first_form_takes_this_one(tmp_path):
    assert _USJ_TX_FIRST != _USJ_TX
    clean = _usj_sof(tmp_path / "clean", _USJ_TX)
    first = _usj_sof(tmp_path / "first", _USJ_TX_FIRST)
    for d in ("clean", "first"):
        r = sh("moybyte_mpy_usj_tx", MPY_DIR=str(tmp_path / d))
        assert r.returncode == 0, r.stderr
    assert first.read_text(encoding="utf-8") == clean.read_text(encoding="utf-8")
    assert "a closed port asks nothing" not in first.read_text(encoding="utf-8")


# The edited write against a FIFO, a host and a clock the test drives: once it
# finds the FIFO full, the printer is preempted for 5 ms where it reads the
# clock, while the host (asking every frame, or not at all) empties it.
_USJ_HARNESS = r"""
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
typedef uint32_t TickType_t;
typedef uint32_t mp_uint_t;
#define USB_SERIAL_JTAG_PACKET_SZ_BYTES 64
#define USB_SERIAL_JTAG_INTR_TOKEN_REC_IN_EP1 1u
#define pdMS_TO_TICKS(ms) (ms)
static uint32_t us, fifo, sent, token, preempt, host_asks;
static bool terminal_connected = true;
static void advance(uint32_t d) {
    if (host_asks && (us + d) / 1000 > us / 1000) {   /* a USB frame went by */
        token = 1; sent += fifo; fifo = 0;
    }
    us += d;
}
static uint32_t armed;
static bool usb_serial_jtag_ll_txfifo_writable(void) {
    bool w = fifo < 64;
    armed = !w;
    return w;
}
static uint32_t usb_serial_jtag_ll_write_txfifo(const uint8_t *b, uint32_t n) {
    (void)b; uint32_t k = 64 - fifo; k = n < k ? n : k; fifo += k; return k;
}
static uint32_t usb_serial_jtag_ll_get_intraw_mask(void) { return token; }
static void usb_serial_jtag_ll_clr_intsts_mask(uint32_t m) { (void)m; token = 0; }
static void usb_serial_jtag_ll_ena_intr_mask(uint32_t m) { (void)m; }
static void usb_serial_jtag_ll_txfifo_flush(void) { }
static TickType_t xTaskGetTickCount(void) { advance(1); return us / 1000; }
static mp_uint_t mp_hal_ticks_us(void) {
    if (armed && preempt) { advance(preempt); preempt = 0; }   /* preempted at the clock */
    return us;
}
#define SERIAL_IN_EMPTY 0
#define USB_SERIAL_JTAG_INTR_SERIAL_IN_EMPTY 0
%s
int main(int argc, char **argv) {
    (void)argc;
    static char line[3000];
    host_asks = (uint32_t)(argv[1][0] - '0');
    for (int i = 0; i < 3; i++) {
        preempt = 5000;                          /* past the 3 ms bound */
        usb_serial_jtag_tx_strn(line + i * 1000, 1000);
    }
    printf("%%u %%d\n", (unsigned)(sent + fifo), (int)terminal_connected);
    return 0;
}
"""


def test_a_printer_preempted_past_the_bound_still_writes_its_line(tmp_path):
    """The printing task preempted past MOYBYTE_USJ_ASKED_US (a compiled run's
    call on its core) while the host asked and emptied the FIFO writes its
    whole line: the bound read across the preemption called the terminal
    gone, and every later full FIFO dropped the rest of its line (the Guition
    S3's `state` cut mid-line under a compiled run, 2026-12-19). A host that
    asks nothing still gives the write up."""
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler")
    _usj_sof(tmp_path, _USJ_TX)
    r = sh("moybyte_mpy_usj_tx", MPY_DIR=str(tmp_path))
    assert r.returncode == 0, r.stderr
    fn = (tmp_path / "ports" / "esp32" / "usb_serial_jtag.c").read_text(encoding="utf-8")
    fn = fn.replace("void usb_serial_jtag_tx_strn", "static void usb_serial_jtag_tx_strn")
    src = tmp_path / "usj.c"
    src.write_text(_USJ_HARNESS % fn, encoding="utf-8")
    exe = tmp_path / "usj"
    subprocess.run([cc, "-std=c99", "-o", str(exe), str(src)], check=True)
    asked = subprocess.run([str(exe), "1"], capture_output=True, text=True, check=True)
    assert asked.stdout.split() == ["3000", "1"], asked.stdout
    closed = subprocess.run([str(exe), "0"], capture_output=True, text=True, check=True)
    wrote, connected = closed.stdout.split()
    assert int(wrote) < 3000 and connected == "0", closed.stdout


def test_a_usj_write_wait_that_changed_shape_FAILS(tmp_path):
    f = _usj_sof(tmp_path, _USJ_TX.replace("pdMS_TO_TICKS(200)", "pdMS_TO_TICKS(100)"))
    r = sh("moybyte_mpy_usj_tx", MPY_DIR=str(tmp_path))
    assert r.returncode != 0 and "changed shape" in r.stderr
    assert "Moybyte" not in f.read_text(encoding="utf-8")


# -- the OTA identity stamp -----------------------------------------------------


def _ota_py(tmp_path, version=7, name='"0.9"'):
    p = tmp_path / "moy_ota.py"
    body = "FIRMWARE_VERSION = %d\n" % version
    if name is not None:
        body += "FIRMWARE_NAME = %s\n" % name
    p.write_text(body, encoding="utf-8")
    return p


def _stamp(tmp_path, ota, board="tdeck", **env):
    mods = tmp_path / "modules"
    dist = tmp_path / "dist"
    mods.mkdir(exist_ok=True)
    old = dist / "moybyte_x_app.bin"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_bytes(b"the last build's")
    r = sh("moybyte_ota_identity %s '%s'" % (board, ota),
           MODULES_DIR=str(mods), DIST_DIR=str(dist), **env)
    assert r.returncode == 0, r.stderr
    ns = {}
    exec(compile((mods / "_ota_build.py").read_text(encoding="utf-8"),
                 "_ota_build.py", "exec"), ns)
    assert not old.exists(), "the JSON names an image of another build"
    return r, ns, json.loads((dist / "ota_build.json").read_text(encoding="utf-8"))


def test_a_stable_build_is_stamped_with_the_release_name_not_the_counter(tmp_path):
    """`FIRMWARE_VERSION` is an opaque ordering int nobody reads; the update
    screen and the manifest show `FIRMWARE_NAME`."""
    _r, ns, js = _stamp(tmp_path, _ota_py(tmp_path, 7, '"0.9"'))
    assert (ns["CHANNEL"], ns["VERSION"], ns["LABEL"], ns["BOARD"]) == \
        ("stable", 7, "0.9", "tdeck")
    assert js == {"channel": "stable", "version": 7, "label": "0.9", "board": "tdeck",
                  "commit": "unknown", "dev": True, "bench": False}


def test_a_build_that_chooses_no_channel_is_a_dev_build(tmp_path):
    """A worktree's or a board pass's image (no MOYBYTE_OTA_CHANNEL) is no
    release's, so it reads the dev channel's index (moy_ota.FIRMWARE_DEV); a
    release's build always chooses its channel (tools/release_publish.py),
    and its stamp says so to the publisher, which refuses a dev one."""
    _r, ns, js = _stamp(tmp_path, _ota_py(tmp_path))
    assert ns["DEV"] is True and js["dev"] is True
    for channel in ("stable", "unstable"):
        _r, ns, js = _stamp(tmp_path, _ota_py(tmp_path), MOYBYTE_OTA_CHANNEL=channel)
        assert ns["DEV"] is False and js["dev"] is False, channel


@pytest.mark.xfail(strict=True, reason=(
    "BUG, found by this test and left unfixed (#208): the documented "
    "`${ota_name:-v${OTA_VERSION}}` fallback is UNREACHABLE. Every board's "
    "build.sh runs `set -euo pipefail`, so the grep that finds no "
    "FIRMWARE_NAME exits 1, pipefail carries it out of the pipeline, and the "
    "command-substitution assignment aborts the whole build -- silently, with "
    "an empty stderr. The `:-1` fallback on OTA_VERSION two lines up has the "
    "same shape."))
def test_a_release_with_no_name_falls_back_to_the_counter(tmp_path):
    _r, ns, _js = _stamp(tmp_path, _ota_py(tmp_path, 12, None))
    assert ns["LABEL"] == "v12"


def test_a_beta_stamps_the_build_epoch_so_every_publish_is_newer(tmp_path):
    """A beta has no release name, so its version IS the clock -- which is what
    makes an already-beta board see the next publish as an upgrade."""
    _r, ns, js = _stamp(tmp_path, _ota_py(tmp_path, 7),
                        MOYBYTE_OTA_CHANNEL="unstable")
    assert ns["CHANNEL"] == "unstable"
    assert ns["VERSION"] > 1_700_000_000            # an epoch, not the counter
    assert ns["LABEL"].startswith("beta ")
    assert js["version"] == ns["VERSION"]


def test_an_explicit_version_wins_over_both_channels(tmp_path):
    for channel in ("stable", "unstable"):
        _r, ns, _js = _stamp(tmp_path, _ota_py(tmp_path, 7),
                             MOYBYTE_OTA_CHANNEL=channel,
                             MOYBYTE_OTA_VERSION="4242")
        assert ns["VERSION"] == 4242


def test_the_board_is_inside_the_stamp_on_both_sides(tmp_path):
    """An OTA payload is an app-partition image for one architecture, so the
    board is part of the signed identity -- and CI reads the JSON back out of
    the artifact rather than re-deriving it. The two must agree."""
    _r, ns, js = _stamp(tmp_path, _ota_py(tmp_path), board="p4")
    assert ns["BOARD"] == js["board"] == "p4"


def test_the_stamp_creates_the_dist_directory_it_writes_into(tmp_path):
    """The P4's lives outside `firmware/`, and CI collected only the T-Deck's
    for a while -- every P4 beta then shipped under a manifest claiming the
    committed counter, so an already-beta P4 was never offered a newer one."""
    ota = _ota_py(tmp_path)
    dist = tmp_path / "nested" / "dist"
    r = sh("moybyte_ota_identity p4 '%s'" % ota,
           MODULES_DIR=str(tmp_path), DIST_DIR=str(dist))
    assert r.returncode == 0
    assert (dist / "ota_build.json").exists()


def test_the_stamp_names_the_commit_the_image_was_built_from(tmp_path):
    """`tools/board.py pass` prints it as the image's commit; `+` is a tree
    with tracked changes on top of it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    env = dict(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, PATH=os.environ["PATH"])
    run = lambda *a: subprocess.run(["git"] + list(a), cwd=str(repo), env=env,
                                    check=True, capture_output=True, text=True)
    (repo / "f").write_text("a\n")
    run("init", "-q")
    run("add", "f")
    run("commit", "-q", "-m", "c")
    sha = run("rev-parse", "--short=8", "HEAD").stdout.strip()
    ota = _ota_py(tmp_path)
    assert _stamp(tmp_path, ota, REPO_ROOT=str(repo))[2]["commit"] == sha
    (repo / "f").write_text("b\n")
    assert _stamp(tmp_path, ota, REPO_ROOT=str(repo))[2]["commit"] == sha + "+"
    assert _stamp(tmp_path, ota)[2]["commit"] == "unknown"


def _ccache_env(tmp_path, **env):
    """What moybyte_ccache exports, with a stand-in `ccache` on PATH."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "ccache").write_text("#!/bin/sh\n")
    (bin_dir / "ccache").chmod(0o755)
    path = "%s:%s" % (bin_dir, os.environ.get("PATH", "/usr/bin:/bin"))
    r = sh("moybyte_ccache; env | grep -E '^(IDF_CCACHE_ENABLE|CCACHE_[A-Z]+|IDF_PATH)=' || true",
           REPO_ROOT=str(ROOT), IDF_DIR="/x/esp-idf", PATH=path, **env)
    assert r.returncode == 0, r.stderr
    return dict(ln.split("=", 1) for ln in r.stdout.split())


def test_a_local_build_shares_one_compiler_cache_rooted_at_the_main_checkout(tmp_path):
    common = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute",
         "--git-common-dir"], capture_output=True, text=True, check=True).stdout
    got = _ccache_env(tmp_path)
    assert got == {"IDF_CCACHE_ENABLE": "1",
                   "CCACHE_BASEDIR": os.path.dirname(common.strip()),
                   "CCACHE_NOHASHDIR": "1", "IDF_PATH": "/x/esp-idf"}
    assert _ccache_env(tmp_path, IDF_CCACHE_ENABLE="0")["IDF_CCACHE_ENABLE"] == "0"


def test_ci_keeps_its_own_cache_settings(tmp_path):
    assert _ccache_env(tmp_path, CI="true") == {}


def test_the_board_image_compiles_everything_through_a_tree_relative_cache(tmp_path):
    """In the image, CI or not, the base is the tree and the entries are a
    namespace no compile of another shape hits."""
    for ci in ({}, {"CI": "true"}):
        got = _ccache_env(tmp_path, MOYBYTE_IN_IMAGE="1", **ci)
        assert got == {"IDF_CCACHE_ENABLE": "1", "CCACHE_BASEDIR": str(ROOT),
                       "CCACHE_NOHASHDIR": "1", "CCACHE_NAMESPACE": "moybyte-tree-relative",
                       "IDF_PATH": "/x/esp-idf"}
    got = _ccache_env(tmp_path, MOYBYTE_IN_IMAGE="1", MOYBYTE_CCACHE_DIR="/c")
    assert got["CCACHE_DIR"] == "/c"


# -- the frozen manifest --------------------------------------------------------


def _manifest(tmp_path, port_manifest=""):
    mods = tmp_path / "modules"
    mods.mkdir(exist_ok=True)
    out = tmp_path / "manifest.py"
    r = sh("moybyte_frozen_manifest '%s' %s" % (out, port_manifest), MODULES_DIR=str(mods))
    assert r.returncode == 0, r.stderr
    return mods, out.read_text(encoding="utf-8")


def test_the_manifest_freezes_the_board_tree_at_opt_3(tmp_path):
    mods, text = _manifest(tmp_path)
    assert 'include("%s")' % (ROOT / "tools" / "esp32_manifest.py") in text
    assert 'freeze("%s", (\n' % mods in text and text.count("), opt=3)") == 1


def test_the_manifest_names_its_modules_in_byte_order(tmp_path):
    """A bare freeze(dir) walks in the filesystem's order, which differs
    between machines and moves every frozen module in the image."""
    mods = tmp_path / "modules"
    (mods / "moybyte").mkdir(parents=True)
    for name in ("zeta.py", "Alpha.py", "moybyte/beta.py", "gamma.mpy", "notes.txt"):
        (mods / name).write_text("", encoding="utf-8")
    _, text = _manifest(tmp_path)
    listed = [line.strip().strip('",') for line in text.splitlines() if line.startswith('    "')]
    assert listed == ["Alpha.py", "gamma.mpy", "moybyte/beta.py", "zeta.py"]


def test_the_console_manifest_leaves_out_what_no_board_imports():
    """The console's MicroPython set keeps an app's standard imports and
    drops the port's networking extras and the ESP-NOW wrappers."""
    text = (ROOT / "tools" / "esp32_manifest.py").read_text(encoding="utf-8")
    for kept in ('require("requests")', 'require("ssl")', "extmod/asyncio", '"machine.py"'):
        assert kept in text
    for gone in ("bundle-networking", "umqtt", "upysh", "mip", "webrepl", "espnow", "ntptime"):
        assert 'require("%s' % gone not in text and '"%s.py"' % gone not in text


def test_a_board_names_its_own_micropython_manifest(tmp_path):
    """The Zero freezes MicroPython's modules through its own manifest, in
    place of the port's default set."""
    mods, text = _manifest(tmp_path, "/b/manifest.py")
    assert 'include("/b/manifest.py")' in text
    assert "boards/manifest.py" not in text
    assert 'freeze("%s", (\n' % mods in text


def test_the_zero_freezes_its_own_micropython_manifest():
    build = (ROOT / "firmware/seeed_xiao_esp32s3_zero/build.sh").read_text(encoding="utf-8")
    assert 'moybyte_frozen_manifest "${MANIFEST}" "${BOARD_DIR}/manifest.py"' in build
    assert (ROOT / "firmware/seeed_xiao_esp32s3_zero/boards/MOYBYTE_ZERO/manifest.py").is_file()


def test_the_fingerprint_moves_when_any_frozen_source_changes(tmp_path):
    """ninja rests custom commands on identical manifest TEXT, so without this
    a changed .py silently ships as a stale .mpy."""
    mods = tmp_path / "modules"
    mods.mkdir()
    (mods / "console.py").write_text("A = 1\n", encoding="utf-8")
    _m, first = _manifest(tmp_path)
    (mods / "console.py").write_text("A = 2\n", encoding="utf-8")
    _m, second = _manifest(tmp_path)
    assert first != second

    (mods / "console.py").unlink()                  # a DELETED module too
    _m, third = _manifest(tmp_path)
    assert third not in (first, second)


def test_stale_bytecode_is_swept_out_of_the_staged_tree(tmp_path):
    """`modules/` is gitignored and never cleaned, and the freeze takes the
    whole DIRECTORY."""
    mods = tmp_path / "modules"
    (mods / "__pycache__").mkdir(parents=True)
    (mods / "__pycache__" / "old.pyc").write_bytes(b"stale")
    (mods / "moybyte" / "__pycache__").mkdir(parents=True)
    _manifest(tmp_path)
    assert not (mods / "__pycache__").exists()
    assert not (mods / "moybyte" / "__pycache__").exists()


# -- the sdkconfig guard: the partition table, named once -----------------------


def test_the_partition_table_is_read_out_of_the_setting_that_names_it(board):
    bd, mpy = board
    r = guard(bd, mpy, mpy / "build" / "sdkconfig")
    assert r.returncode == 0, r.stderr
    assert "CSV=%s" % (bd / "partitions-test.csv") in r.stdout
    staged = mpy / "ports" / "esp32" / "partitions-test.csv"
    assert staged.read_text(encoding="utf-8") == CSV


def test_a_fragment_naming_a_table_that_is_not_there_fails_the_build(board):
    bd, mpy = board
    (bd / "partitions-test.csv").unlink()
    r = guard(bd, mpy, mpy / "build" / "sdkconfig")
    assert r.returncode != 0
    assert "which is not in" in r.stderr


@pytest.mark.parametrize("missing", ["sdkconfig.board", "mpconfigboard.cmake"])
def test_a_board_def_missing_either_input_fails_by_name(board, missing):
    bd, mpy = board
    (bd / missing).unlink()
    r = guard(bd, mpy, mpy / "build" / "sdkconfig")
    assert r.returncode != 0
    assert missing in r.stderr


# -- the sdkconfig guard: is this tree stale? -----------------------------------


def _configured(board, tag="v1.28"):
    """The state a WARM rebuild starts in: the guard has run once against these
    inputs (so the stamp is down) and IDF has since generated an sdkconfig that
    carries every required line."""
    bd, mpy = board
    gen = mpy / "build" / "sdkconfig"
    r = guard(bd, mpy, gen, tag=tag)
    assert r.returncode == 0, r.stderr
    gen.write_text("\n".join([
        "CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y",
        "CONFIG_PARTITION_TABLE_CUSTOM=y",
        'CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="partitions-test.csv"',
        "CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y",
        "CONFIG_FREERTOS_HZ=100",
        "# CONFIG_ESPTOOLPY_FLASHMODE_QIO is not set",
        "# CONFIG_BT_HCI_LOG_DEBUG_EN is not set",
    ]) + "\n", encoding="utf-8")
    return gen


def test_an_unchanged_tree_keeps_its_generated_config(board):
    bd, mpy = board
    gen = _configured(board)
    r = guard(bd, mpy, gen)
    assert r.returncode == 0
    assert gen.exists()
    assert "regenerating" not in r.stdout


def test_a_changed_setting_drops_the_generated_config(board):
    bd, mpy = board
    gen = _configured(board)
    (bd / "sdkconfig.board").write_text(
        FRAGMENT.replace("16MB=y", "8MB=y"), encoding="utf-8")
    r = guard(bd, mpy, gen)
    assert not gen.exists()
    assert "inputs changed" in r.stdout


def test_a_DELETED_setting_drops_it_too(board):
    """The reason this is a stamp and not a grep list. `082fb9e` hit exactly
    this, twice in one commit: a line removed from the fragment left a warm
    tree still carrying it, and nothing said so."""
    bd, mpy = board
    gen = _configured(board)
    lines = [l for l in FRAGMENT.splitlines(True)
             if "ROLLBACK" not in l]
    (bd / "sdkconfig.board").write_text("".join(lines), encoding="utf-8")
    r = guard(bd, mpy, gen)
    assert not gen.exists()
    assert "inputs changed" in r.stdout


def test_a_changed_board_cmake_drops_it(board):
    """`mpconfigboard.cmake` decides which UPSTREAM fragments the board pulls
    in -- CONFIG_SPIRAM_MODE_OCT is MicroPython's value, not ours -- so a change
    there changes settings this fragment never mentions."""
    bd, mpy = board
    gen = _configured(board)
    (bd / "mpconfigboard.cmake").write_text(
        "set(IDF_TARGET esp32s3)\nset(SDKCONFIG_DEFAULTS x)\n", encoding="utf-8")
    guard(bd, mpy, gen)
    assert not gen.exists()


def test_a_micropython_tag_bump_drops_it(board):
    bd, mpy = board
    gen = _configured(board, tag="v1.28")
    guard(bd, mpy, gen, tag="v1.29")
    assert not gen.exists()


def test_the_stamp_is_written_even_on_a_cold_tree(board):
    """No generated config yet: nothing to check, but the next run must be able
    to tell whether these were the inputs."""
    bd, mpy = board
    gen = mpy / "build" / "sdkconfig"
    guard(bd, mpy, gen)
    stamp = gen.parent / ".moybyte-sdkconfig-stamp"
    assert stamp.exists() and len(stamp.read_text(encoding="utf-8").strip()) == 32


# -- the sdkconfig guard: did Kconfig honour it? --------------------------------


def _inert(board, drop, **env):
    bd, mpy = board
    gen = _configured(board)
    gen.write_text("\n".join(l for l in gen.read_text(encoding="utf-8").splitlines()
                             if drop not in l) + "\n", encoding="utf-8")
    return guard(bd, mpy, gen, **env)


def test_a_setting_kconfig_refused_is_reported_with_the_boards_own_prose(board):
    """The fragment's comment block IS the explanation, so the report does not
    restate it -- it reads it out of the file that decided the setting."""
    r = _inert(board, "ROLLBACK")
    assert "asks for CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y" in r.stderr
    assert "so a bad image self-heals" in r.stderr
    assert "no such option" in r.stderr


def test_an_inert_setting_only_WARNS_locally(board):
    """A local build must still finish: the developer is often mid-edit, and
    failing here would make an unrelated build unbuildable."""
    r = _inert(board, "ROLLBACK")
    assert r.returncode == 0


@pytest.mark.parametrize("env", [{"CI": "true"},
                                 {"MOYBYTE_REQUIRE_SDKCONFIG": "1"}])
def test_an_inert_setting_FAILS_where_the_image_gets_published(board, env):
    r = _inert(board, "ROLLBACK", **env)
    assert r.returncode != 0
    assert "Kconfig refused" in r.stderr


def test_a_build_that_honoured_every_setting_says_nothing(board):
    bd, mpy = board
    gen = _configured(board)
    r = guard(bd, mpy, gen, CI="true")
    assert r.returncode == 0
    assert "asks for" not in r.stderr


def test_a_DISABLE_is_never_demanded_of_the_generated_config(board):
    """`CONFIG_X=` and `CONFIG_X=n` render as "is not set" -- or, for a hidden
    choice member, are absent entirely -- so grepping for the literal line
    false-alarms. `CONFIG_BT_HCI_LOG_DEBUG_EN=n` failed every CI p4 build on
    2026-08-25 while local builds only warned; both spellings are in the
    fragment above and neither may be asked for."""
    bd, mpy = board
    gen = _configured(board)
    gen.write_text("\n".join(l for l in gen.read_text(encoding="utf-8").splitlines()
                             if "is not set" not in l) + "\n", encoding="utf-8")
    r = guard(bd, mpy, gen, CI="true")
    assert r.returncode == 0, r.stderr


def test_a_longer_option_name_does_not_satisfy_a_shorter_one(board):
    """A whole-line match: `CONFIG_PARTITION_TABLE_CUSTOM=y` must not be read as
    present because `CONFIG_PARTITION_TABLE_CUSTOM_FILENAME=...` is."""
    bd, mpy = board
    gen = _configured(board)
    gen.write_text(gen.read_text(encoding="utf-8")
                   .replace("CONFIG_PARTITION_TABLE_CUSTOM=y\n", ""),
                   encoding="utf-8")
    r = guard(bd, mpy, gen, CI="true")
    assert r.returncode != 0
    assert "asks for CONFIG_PARTITION_TABLE_CUSTOM=y" in r.stderr


def test_a_value_that_merely_starts_the_same_does_not_satisfy_the_demand(board):
    """Where the whole-line match earns its keep: a build running the tick at
    1000Hz would otherwise read as carrying a demand for 100."""
    bd, mpy = board
    gen = _configured(board)
    gen.write_text(gen.read_text(encoding="utf-8")
                   .replace("CONFIG_FREERTOS_HZ=100", "CONFIG_FREERTOS_HZ=1000"),
                   encoding="utf-8")
    r = guard(bd, mpy, gen, CI="true")
    assert r.returncode != 0
    assert "asks for CONFIG_FREERTOS_HZ=100" in r.stderr


def test_the_value_is_matched_literally_not_as_a_pattern(board):
    """Filenames carry dots. A regex match would accept
    `partitions-testXcsv` for `partitions-test.csv`."""
    bd, mpy = board
    gen = _configured(board)
    gen.write_text(gen.read_text(encoding="utf-8")
                   .replace("partitions-test.csv", "partitions-testXcsv"),
                   encoding="utf-8")
    r = guard(bd, mpy, gen, CI="true")
    assert r.returncode != 0


# -- the #168 size guard --------------------------------------------------------


def _size_guard(tmp_path, nbytes, floor=512 * 1024, **env):
    csv = tmp_path / "partitions.csv"
    csv.write_text(CSV, encoding="utf-8")
    app = tmp_path / "app.bin"
    app.write_bytes(b"\0" * nbytes)
    return sh("moybyte_app_size_guard '%s' '%s' %d testboard"
              % (csv, app, floor), **env)


def test_the_slot_size_is_read_out_of_the_boards_own_table(tmp_path):
    """Read, not restated, so the check cannot drift from the layout it checks
    -- and it is ota_0's row, not the factory row above it."""
    r = _size_guard(tmp_path, 1024)
    assert "of a 4194304-byte ota_0 slot" in r.stdout
    assert r.returncode == 0


def test_an_image_that_does_not_fit_FAILS_the_build(tmp_path):
    """The alternatives to stopping here are esptool refusing it later, or a
    published payload no board can take."""
    r = _size_guard(tmp_path, 4 * 1024 * 1024 + 4096)
    assert r.returncode != 0
    assert "OVERFLOW: 4096 bytes" in r.stderr
    assert "BUILD FAILED" in r.stderr


def test_an_image_under_its_floor_FAILS_naming_board_headroom_and_floor(tmp_path):
    r = _size_guard(tmp_path, 4 * 1024 * 1024 - 511 * 1024)
    assert r.returncode != 0
    assert "BUILD FAILED: testboard's image is under its headroom floor" in r.stderr
    assert "headroom: 523264 bytes (511 KB)" in r.stderr
    assert "floor:    524288 bytes (512 KB" in r.stderr
    assert "short by: 1024 bytes" in r.stderr
    assert "MOYBYTE_ALLOW_UNDER_FLOOR=1" in r.stderr


def test_the_floor_itself_passes(tmp_path):
    r = _size_guard(tmp_path, 4 * 1024 * 1024 - 512 * 1024)
    assert r.returncode == 0 and r.stderr.strip() == ""


def test_an_experiment_can_build_under_its_floor(tmp_path):
    r = _size_guard(tmp_path, 4 * 1024 * 1024 - 1024,
                    MOYBYTE_ALLOW_UNDER_FLOOR="1")
    assert r.returncode == 0
    assert "under its headroom floor" in r.stderr and "continuing" in r.stderr


def test_the_override_does_not_reach_an_overflow(tmp_path):
    r = _size_guard(tmp_path, 4 * 1024 * 1024 + 1,
                    MOYBYTE_ALLOW_UNDER_FLOOR="1")
    assert r.returncode != 0 and "OVERFLOW" in r.stderr


def test_a_comfortable_image_prints_its_headroom_and_floor(tmp_path):
    r = _size_guard(tmp_path, 3 * 1024 * 1024)
    assert r.returncode == 0 and r.stderr.strip() == ""
    assert ("1048576 bytes headroom (1024 KB), floor 512 KB (testboard)"
            in r.stdout)


def test_the_slot_is_overridable_for_a_what_if(tmp_path):
    """A what-if against a table change, without editing the table."""
    r = _size_guard(tmp_path, 3 * 1024 * 1024,
                    MOYBYTE_APP_SLOT_BYTES=str(2 * 1024 * 1024))
    assert r.returncode != 0


# -- the greps and the executable lane must point at the same file --------------


def test_every_board_build_sources_this_library(board):
    """`test_board_toml.py` and `test_ble_keyboard.py` assert
    `"moybyte_sdkconfig_guard" in build_script` and cannot say what the guard
    does; the tests above run it. Both are aimed at the same file only for as
    long as every board still sources it."""
    for sub in ("lilygo_t_deck_plus_mainline", "esp32_p4_wifi6_touch_lcd_7b",
                "guition_jc3248w535", "guition_jc8012p4a1c"):
        src = (ROOT / "firmware" / sub / "build.sh").read_text(encoding="utf-8")
        assert "tools/esp32_build_lib.sh" in src
        assert "moybyte_sdkconfig_guard" in src


# -- the staged native tree: one owner of where it is ---------------------------


def test_the_lib_asks_where_the_native_tree_was_staged(tmp_path):
    """`moybyte_stage_native` generates the web blob INTO the staged tree, so it
    has to find it -- and it had `native/.staged` typed on its own side while
    board.toml's `[native] dest` decides. A board moving its dest would have
    left the blob ungenerated: no error, an image with no console."""
    lib = LIB.read_text(encoding="utf-8")
    body = lib.split("moybyte_stage_native() {", 1)[1].split("\n}", 1)[0]
    assert "native/.staged" not in body, \
        "the lib restates the staging dest instead of asking board_config"
    assert "native-dest" in body

    sys.path.insert(0, str(ROOT / "tools"))
    import board_config
    board = tmp_path / "board"
    (board / "boards" / "X").mkdir(parents=True)
    (board / "board.toml").write_text('[native]\ndest = "native/elsewhere"\n',
                                      encoding="utf-8")
    assert board_config.native_dest(board) == "native/elsewhere"
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "board_config.py"),
                        "native-dest", str(board)],
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip() == "native/elsewhere", r.stderr


def test_a_board_that_says_nothing_gets_the_default_dest(tmp_path):
    sys.path.insert(0, str(ROOT / "tools"))
    import board_config
    board = tmp_path / "board"
    board.mkdir()
    (board / "board.toml").write_text("[board]\nota = \"x\"\n", encoding="utf-8")
    assert board_config.native_dest(board) == "native/.staged"


# -- the USB-Serial/JTAG console's start (tools/patch_usj_rx_init.py) -----------

_USJ_STOCK = """\
static void usb_serial_jtag_handle_rx(void) {
    size_t len = usb_serial_jtag_ll_read_rxfifo(rx_buf, req_len);
}

void usb_serial_jtag_init(void) {
    usb_serial_jtag_ll_clr_intsts_mask(USB_SERIAL_JTAG_INTR_SERIAL_OUT_RECV_PKT |
        USB_SERIAL_JTAG_INTR_SOF);
    usb_serial_jtag_ll_ena_intr_mask(USB_SERIAL_JTAG_INTR_SERIAL_OUT_RECV_PKT |
        USB_SERIAL_JTAG_INTR_SOF | USB_SERIAL_JTAG_INTR_SERIAL_IN_EMPTY);
    ESP_ERROR_CHECK(esp_intr_alloc(ETS_USB_SERIAL_JTAG_INTR_SOURCE, ESP_INTR_FLAG_LEVEL1,
        usb_serial_jtag_isr_handler, NULL, NULL));
}

void usb_serial_jtag_poll_rx(void) {
}
"""


def _usj(tmp_path, text=_USJ_STOCK):
    p = tmp_path / "ports" / "esp32"
    p.mkdir(parents=True, exist_ok=True)
    f = p / "usb_serial_jtag.c"
    f.write_text(text, encoding="utf-8")
    r = sh("moybyte_patch_usj_rx_init", MPY_DIR=str(tmp_path),
           REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
    return f, r


def test_the_usj_console_reads_its_fifo_once_its_interrupt_is_up(tmp_path):
    """The stock init clears the interrupt of a packet that landed during the
    bootloader; the read after the ISR is installed is what takes it, so it
    goes inside init, after esp_intr_alloc."""
    f, r = _usj(tmp_path)
    assert r.returncode == 0, r.stderr
    c = f.read_text(encoding="utf-8")
    init = c.index("void usb_serial_jtag_init(void) {")
    alloc = c.index("usb_serial_jtag_isr_handler, NULL, NULL));", init)
    read = c.index("    usb_serial_jtag_handle_rx();\n", alloc)
    assert read < c.index("void usb_serial_jtag_poll_rx(void)")
    again = sh("moybyte_patch_usj_rx_init", MPY_DIR=str(tmp_path),
               REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
    assert again.returncode == 0 and again.stdout.strip() == ""
    assert f.read_text(encoding="utf-8") == c


def test_a_usj_init_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    """A silent no-op is a board whose boot a host's early line still breaks."""
    text = _USJ_STOCK.replace("ESP_INTR_FLAG_LEVEL1", "ESP_INTR_FLAG_LEVEL2")
    f, r = _usj(tmp_path, text)
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert f.read_text(encoding="utf-8") == text


# -- the native configuration guard ---------------------------------------------


def _config_board(tmp_path):
    """A board dir whose board.toml is the Guition P4's, a build dir with a
    genhdr beside it, and the shell that runs the guard over both."""
    bd = tmp_path / "board"
    bd.mkdir()
    src = ROOT / "firmware" / "guition_jc8012p4a1c" / "board.toml"
    (bd / "board.toml").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    out = tmp_path / "build-X"
    (out / "genhdr").mkdir(parents=True)
    return bd, out


def _config_guard(bd, out, **env):
    env.setdefault("BOARD_DIR", str(bd))
    r = sh("moybyte_native_config_guard '%s'" % out, REPO_ROOT=str(ROOT),
           SCRIPT_DIR=str(bd), BUILD_PYTHON=sys.executable, **env)
    assert r.returncode == 0, r.stderr
    return (out / "genhdr").is_dir()


def test_a_flipped_take_or_denial_starts_genhdr_afresh(tmp_path):
    """A build that drops a source links a module table naming code it no
    longer has: `undefined reference to moy_kernel_module` after a board.toml
    flip, until genhdr was deleted by hand."""
    bd, out = _config_board(tmp_path)
    assert _config_guard(bd, out) is False          # no record: nothing to trust
    (out / "genhdr").mkdir()
    assert _config_guard(bd, out) is True           # the same configuration

    toml = (bd / "board.toml").read_text(encoding="utf-8")
    take = '[[native.shared.take]]\nmodule = "moy_kernel"'
    assert take in toml
    (bd / "board.toml").write_text(
        toml.replace(take, '[[native.shared.deny]]\nmodule = "moy_kernel"'),
        encoding="utf-8")
    assert _config_guard(bd, out) is False          # take -> deny
    (out / "genhdr").mkdir()
    assert _config_guard(bd, out) is True
    (bd / "board.toml").write_text(toml, encoding="utf-8")
    assert _config_guard(bd, out) is False          # deny -> take


def test_a_flipped_denial_drops_the_frozen_content_too(tmp_path):
    """frozen_content.c cites the qstrs the C provided, a module's own name
    among them, so a denial left it naming `MP_QSTR_moy_ssh` after genhdr had
    forgotten it, and the build stopped there."""
    bd, out = _config_board(tmp_path)
    _config_guard(bd, out)
    frozen = out / "frozen_content.c"
    frozen.write_text("// cites MP_QSTR_moy_kernel\n", encoding="utf-8")
    _config_guard(bd, out)
    assert frozen.exists()                            # the same configuration keeps it
    toml = (bd / "board.toml").read_text(encoding="utf-8")
    take = '[[native.shared.take]]\nmodule = "moy_kernel"'
    (bd / "board.toml").write_text(
        toml.replace(take, '[[native.shared.deny]]\nmodule = "moy_kernel"'),
        encoding="utf-8")
    _config_guard(bd, out)
    assert not frozen.exists()


def test_a_changed_impl_hook_starts_genhdr_afresh(tmp_path):
    bd, out = _config_board(tmp_path)
    _config_guard(bd, out)
    (out / "genhdr").mkdir()
    assert _config_guard(bd, out) is True
    assert _config_guard(bd, out, MOY_INDEX_IMPL="c") is False
    (out / "genhdr").mkdir()
    assert _config_guard(bd, out, MOY_INDEX_IMPL="c") is True
    assert _config_guard(bd, out, MOY_INDEX_IMPL="py") is False
    (out / "genhdr").mkdir()
    assert _config_guard(bd, out, MOY_INDEX_IMPL="py", CI="1") is True  # not a hook


def test_the_frame_meters_switch_starts_genhdr_afresh_both_ways(tmp_path):
    bd, out = _config_board(tmp_path)
    _config_guard(bd, out)
    for on in ("1", ""):
        (out / "genhdr").mkdir()
        assert _config_guard(bd, out, MOYBYTE_STEAL_METER=on) is False
        (out / "genhdr").mkdir()
        assert _config_guard(bd, out, MOYBYTE_STEAL_METER=on) is True
        (out / "genhdr").rmdir()


def test_a_changed_board_header_starts_genhdr_afresh(tmp_path):
    """mpconfigboard.h turning a port module off (MICROPY_PY_BLUETOOTH 0) left
    `undefined reference to mp_module_bluetooth` until genhdr was deleted."""
    bd, out = _config_board(tmp_path)
    hdr = bd / "mpconfigboard.h"
    hdr.write_text("#define MICROPY_PY_BLUETOOTH (1)\n", encoding="utf-8")
    _config_guard(bd, out)
    (out / "genhdr").mkdir(exist_ok=True)
    assert _config_guard(bd, out) is True
    hdr.write_text("#define MICROPY_PY_BLUETOOTH (0)\n", encoding="utf-8")
    assert _config_guard(bd, out) is False


# -- an unchanged build compiles nothing; a changed input is rebuilt -----------


def test_an_unchanged_generated_file_keeps_its_mtime_and_a_changed_one_moves(
        tmp_path):
    out = tmp_path / "gen.h"
    for text in ("A\n", "A\n"):
        r = sh("printf '%s' | moybyte_write_if_changed '%s'" % (text, out))
        assert r.returncode == 0, r.stderr
        os.utime(out, (1, 1))
    assert out.stat().st_mtime == 1 and out.read_text() == "A\n"
    sh("printf 'B\\n' | moybyte_write_if_changed '%s'" % out)
    assert out.read_text() == "B\n" and out.stat().st_mtime > 1
    assert out.stat().st_mode & 0o044 == 0o044       # readable, not mktemp's 0600
    assert [p.name for p in tmp_path.iterdir()] == ["gen.h"]


def _frozen(tmp_path, manifest_text, mpy_cross=b"mpy-cross v1", board_h="#define A (1)\n"):
    """A port build dir with frozen output in it, then the guard over it.
    Returns (frozen_mpy survived, frozen_content.c survived)."""
    mpy = tmp_path / "mpy"
    (mpy / "mpy-cross" / "build").mkdir(parents=True, exist_ok=True)
    (mpy / "mpy-cross" / "build" / "mpy-cross").write_bytes(mpy_cross)
    manifest = tmp_path / "manifest.py"
    manifest.write_text(manifest_text)
    bout = tmp_path / "build-X"
    (bout / "frozen_mpy").mkdir(parents=True, exist_ok=True)
    (bout / "frozen_mpy" / "a.mpy").write_bytes(b"M")
    (bout / "frozen_content.c").write_text("frozen")
    board = tmp_path / "board"
    board.mkdir(exist_ok=True)
    (board / "mpconfigboard.h").write_text(board_h)
    r = sh("moybyte_frozen_guard '%s'" % bout, MPY_DIR=str(mpy),
           MANIFEST=str(manifest), BOARD_DIR=str(board))
    assert r.returncode == 0, r.stderr
    return ((bout / "frozen_mpy" / "a.mpy").exists(),
            (bout / "frozen_content.c").exists())


HEAD = 'freeze("/m", opt=3)\n'


def test_the_frozen_output_survives_an_unchanged_build(tmp_path):
    text = HEAD + "# frozen-source fingerprint: aaa\n"
    assert _frozen(tmp_path, text) == (False, False)    # no record: afresh
    assert _frozen(tmp_path, text) == (True, True)


def test_a_deleted_module_regenerates_the_frozen_content(tmp_path):
    """makemanifest only rebuilds what is NEWER, and a deleted module leaves
    nothing newer: the fingerprint moving is what drops frozen_content.c."""
    _frozen(tmp_path, HEAD + "# frozen-source fingerprint: aaa\n")
    assert _frozen(tmp_path, HEAD + "# frozen-source fingerprint: bbb\n") \
        == (True, False)


def test_makemanifest_writes_the_frozen_content_again_when_the_c_qstrs_move(tmp_path):
    """A C qstr a frozen module already used (`moy_mem.room`) left an
    incremental build's frozen_content.c declaring it beside the C build's:
    tools/patch_frozen_qstrs.py makes the generated qstr header an input of
    makemanifest's newer-than check, in every board's build and the browser
    console's."""
    sys.path.insert(0, str(ROOT / "tools"))
    import patch_frozen_qstrs
    pinned = ROOT / ".build" / "unix_micropython" / "micropython" / "tools" / "makemanifest.py"
    if not pinned.exists():
        pytest.skip("no pinned MicroPython checkout (make unix-micropython)")
    text = patch_frozen_qstrs.patch_text(pinned.read_text(encoding="utf-8"))
    compile(text, str(pinned), "exec")
    at = text.index(patch_frozen_qstrs.MARKER)
    assert "qstrdefs.generated.h" in text[at:at + 300]
    assert text.index("ts_newest = max(ts_newest, get_timestamp(") \
        < text.index("if ts_newest < get_timestamp(args.output, 0):")
    mpy = tmp_path / "mpy" / "tools"
    mpy.mkdir(parents=True)
    (mpy / "makemanifest.py").write_text(pinned.read_text(encoding="utf-8"))
    assert patch_frozen_qstrs.apply(str(tmp_path / "mpy")) == "patched"
    assert patch_frozen_qstrs.apply(str(tmp_path / "mpy")) == "already"
    for build in ("tools/esp32_build_lib.sh", "firmware/web_runner/build.sh"):
        assert "tools/patch_frozen_qstrs.py" in (ROOT / build).read_text(encoding="utf-8"), build


def test_a_board_config_change_regenerates_the_frozen_content(tmp_path):
    """frozen_content.c names the qstrs the C build provides: a module the
    board turns off (MICROPY_PY_FRAMEBUF) takes `fill` with it."""
    text = HEAD + "# frozen-source fingerprint: aaa\n"
    _frozen(tmp_path, text)
    assert _frozen(tmp_path, text, board_h="#define A (0)\n") == (True, False)


def test_a_new_freeze_option_or_compiler_recompiles_every_module(tmp_path):
    _frozen(tmp_path, HEAD + "# frozen-source fingerprint: aaa\n")
    assert _frozen(tmp_path, 'freeze("/m", opt=1)\n'
                   "# frozen-source fingerprint: aaa\n") == (False, False)
    _frozen(tmp_path, HEAD + "# frozen-source fingerprint: aaa\n")
    assert _frozen(tmp_path, HEAD + "# frozen-source fingerprint: aaa\n",
                   mpy_cross=b"mpy-cross v2") == (False, False)


def test_the_manifest_is_rewritten_only_when_its_text_moves(tmp_path):
    mods = tmp_path / "modules"
    mods.mkdir()
    (mods / "console.py").write_text("A = 1\n", encoding="utf-8")
    out = tmp_path / "manifest.py"
    _manifest(tmp_path)
    os.utime(out, (1, 1))
    _manifest(tmp_path)
    assert out.stat().st_mtime == 1
    (mods / "console.py").write_text("A = 2\n", encoding="utf-8")
    _manifest(tmp_path)
    assert out.stat().st_mtime > 1


def _git_tree(path):
    path.mkdir()
    git = ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(git + ["init", "-q"], check=True)
    (path / "f").write_text("f")
    subprocess.run(git + ["add", "f"], check=True)
    subprocess.run(git + ["commit", "-qm", "x"], check=True)


def test_make_submodules_runs_only_when_its_inputs_moved(tmp_path):
    mpy = tmp_path / "mpy"
    _git_tree(mpy)
    bd = tmp_path / "boards" / "B"
    bd.mkdir(parents=True)
    (bd / "mpconfigboard.cmake").write_text("set(X 1)\n")
    fake = tmp_path / "bin"
    fake.mkdir()
    calls = tmp_path / "calls"
    (fake / "make").write_text("#!/bin/sh\necho \"$@\" >> '%s'\n" % calls)
    (fake / "make").chmod(0o755)
    path = "%s:%s" % (fake, os.environ.get("PATH", "/usr/bin:/bin"))

    def run():
        r = sh("moybyte_submodules '%s'" % (tmp_path / "build-B"),
               MPY_DIR=str(mpy), BOARD_DIR=str(bd), PATH=path)
        assert r.returncode == 0, r.stderr
        return len(calls.read_text().splitlines()) if calls.exists() else 0

    assert run() == 1
    assert run() == 1                       # nothing moved: skipped
    (bd / "mpconfigboard.cmake").write_text("set(X 2)\n")
    assert run() == 2                       # the board def moved


LOCK = """
moybyte_configure_lock
held() { flock -n "${MOYBYTE_LOCK_DIR}/esp-configure.lock" true && echo free || echo held; }
echo "before: $(held)"
printf '%s\\n' '-- Configuring done' 'NOTICE: Processing 3 dependencies' \\
  | moybyte_phase_watch "${MOYBYTE_LOCK_DIR}/marks" >/dev/null
echo "configuring: $(held)"
printf '%s\\n' '[1/9] Building C object a.c.obj' \\
  | moybyte_phase_watch "${MOYBYTE_LOCK_DIR}/marks" >/dev/null
echo "compiling: $(held)"
"""


@pytest.mark.skipif(not shutil.which("flock"), reason="no flock(1)")
def test_the_configure_lock_is_held_until_the_first_compiled_step(tmp_path):
    """Two builds race on the component manager's cache only while they
    configure: the lock covers that and lets go when compiling starts, so a
    second build's compile runs beside the first's."""
    r = sh(LOCK, MOYBYTE_LOCK_DIR=str(tmp_path))
    assert r.returncode == 0, r.stderr
    assert r.stdout.split("\n")[:3] == ["before: held", "configuring: held",
                                        "compiling: free"]


# The stock lines tools/patch_gc_grow_step.py anchors on: gc_try_add_heap's
# rounding of the new area's size, between the doubling and the allocation.
_GC_C_GROW_STOCK = (
    "    // Round up size to the nearest multiple of BYTES_PER_BLOCK.\n"
    "    total_heap = (total_heap + BYTES_PER_BLOCK - 1) & (~(BYTES_PER_BLOCK - 1));\n"
    "\n"
    "    DEBUG_printf(\"total_heap \" UINT_FMT \" bytes\\n\", total_heap);\n"
    "\n"
    "    size_t to_alloc = MIN(avail, MAX(total_heap, needed));\n"
)


def _grow(tmp_path, text=_GC_C_GROW_STOCK):
    (tmp_path / "py").mkdir(exist_ok=True)
    gc_c = tmp_path / "py" / "gc.c"
    gc_c.write_text(text, encoding="utf-8")
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "patch_gc_grow_step.py"),
                        str(tmp_path)], capture_output=True, text=True)
    return gc_c, r


def test_the_gc_grow_step_patch_caps_the_area_before_it_is_allocated(tmp_path):
    gc_c, r = _grow(tmp_path)
    assert r.returncode == 0, r.stderr
    src = gc_c.read_text(encoding="utf-8")
    cap = src.index("total_heap = (size_t)(MOYBYTE_GC_GROW_MAX);")
    assert src.index("#ifdef MOYBYTE_GC_GROW_MAX") < cap < src.index("size_t to_alloc")
    # `needed` still wins over the cap: the allocation line is stock.
    assert "MIN(avail, MAX(total_heap, needed))" in src
    _gc, again = _grow(tmp_path, src)
    assert again.returncode == 0 and _gc.read_text(encoding="utf-8") == src


def test_a_gc_grow_step_line_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    text = _GC_C_GROW_STOCK.replace("& (~(BYTES_PER_BLOCK - 1))", "& ~(BYTES_PER_BLOCK - 1)")
    gc_c, r = _grow(tmp_path, text)
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert gc_c.read_text(encoding="utf-8") == text



def test_the_gc_solo_patch_lands_beside_the_growth_step_in_either_order(tmp_path):
    """Both patch gc_try_add_heap and neither hunk touches the other's lines:
    either order gives the same files, and a big request's area is sized
    after the step's cap, so `needed` alone decides it."""
    P = _tool("patch_gc_solo")
    setup, skip = (old for f, n, old, _new in P.HUNKS if n in ("setup", "skip"))
    texts = {"py/gc.c": setup + _GC_C_GROW_STOCK + skip,
             "py/mpstate.h": next(old for f, _n, old, _ in P.HUNKS if f == "py/mpstate.h")}
    tools = ROOT / "tools"
    out = []
    for d, order in ((tmp_path / "a", ("patch_gc_solo", "patch_gc_grow_step")),
                     (tmp_path / "b", ("patch_gc_grow_step", "patch_gc_solo"))):
        for rel, text in texts.items():
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_text(text, encoding="utf-8")
        for name in order:
            r = subprocess.run([sys.executable, str(tools / (name + ".py")), str(d)],
                               capture_output=True, text=True)
            assert r.returncode == 0, r.stderr
        out.append({rel: (d / rel).read_text(encoding="utf-8") for rel in texts})
    assert out[0] == out[1]
    src = out[0]["py/gc.c"]
    assert (src.index("total_heap = (size_t)(MOYBYTE_GC_GROW_MAX);")
            < src.index("total_heap = 0;") < src.index("MIN(avail, MAX(total_heap, needed))"))


def test_a_gc_solo_line_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    texts = _gc_stock_of("patch_gc_solo")
    texts["py/gc.c"] = texts["py/gc.c"].replace("n_free = 0;", "n_free = 0u;")
    for rel, text in texts.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "patch_gc_solo.py"), str(tmp_path)],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "did not apply" in r.stderr
    for rel, text in texts.items():
        assert (tmp_path / rel).read_text(encoding="utf-8") == text

# The stock lines tools/patch_gc_ledger.py anchors on: gc_try_add_heap's
# query, its allocation and its refusal, the port's query and the port's
# initial heap size.
_GC_LEDGER_STOCK = {
    "py/gc.c": (
        "static bool gc_try_add_heap(size_t failed_alloc) {\n"
        "    size_t needed = failed_alloc + MAX(2048, failed_alloc * 13 / 512);\n"
        "\n"
        "    size_t avail = gc_get_max_new_split();\n"
        "\n"
        "    DEBUG_printf(\"gc_try_add_heap failed_alloc \" UINT_FMT \", \"\n"
        "        \"needed \" UINT_FMT \", avail \" UINT_FMT \" bytes \\n\",\n"
        "        failed_alloc,\n"
        "        needed,\n"
        "        avail);\n"
        "\n"
        "    if (avail < needed) {\n"
        "        // Can't fit this allocation, or system heap has nearly run out anyway\n"
        "        return false;\n"
        "    }\n"
        "    size_t to_alloc = MIN(avail, MAX(total_heap, needed));\n"
        "\n"
        "    mp_state_mem_area_t *new_heap = MP_PLAT_ALLOC_HEAP(to_alloc);\n"
        "\n"
        "    if (new_heap == NULL) {\n"
        "        // This should only fail:\n"
        "        // - In a threaded environment if another thread has\n"
        "        //   allocated while this function ran.\n"
        "        // - If there is a bug in gc_get_max_new_split().\n"
        "        return false;\n"
        "    }\n"
        "\n"
        "    gc_add(new_heap, (void *)new_heap + to_alloc);\n"
        "}\n"),
    "ports/esp32/gccollect.c": (
        "#if MICROPY_GC_SPLIT_HEAP_AUTO\n"
        "\n"
        "// The largest new region that is available to become Python heap is the largest\n"
        "// free block in the ESP-IDF system heap.\n"
        "size_t gc_get_max_new_split(void) {\n"
        "    return heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT);\n"
        "}\n"),
    "ports/esp32/mpconfigport.h": (
        "#ifndef MICROPY_GC_INITIAL_HEAP_SIZE\n"
        "#define MICROPY_GC_INITIAL_HEAP_SIZE        (64 * 1024)\n"
        "#endif\n"
        "#endif\n"),
}


def _ledger(tmp_path, texts=_GC_LEDGER_STOCK):
    for rel, text in texts.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    return subprocess.run([sys.executable, str(ROOT / "tools" / "patch_gc_ledger.py"),
                           str(tmp_path)], capture_output=True, text=True)


def test_the_gc_ledger_patch_hands_the_growth_and_the_areas_to_the_ledger(tmp_path):
    r = _ledger(tmp_path)
    assert r.returncode == 0, r.stderr
    gc_c = (tmp_path / "py" / "gc.c").read_text(encoding="utf-8")
    assert "gc_get_max_new_split()" not in gc_c and "avail" not in gc_c, \
        "the growth asks the ledger, not the query"
    grow = gc_c.index("moy_mem_heap_grow(needed, MAX(total_heap, needed),")
    assert grow < gc_c.index("if (new_heap == NULL) {") < gc_c.index("gc_add(new_heap")
    assert "MP_PLAT_ALLOC_HEAP" not in gc_c
    port = (tmp_path / "ports/esp32/gccollect.c").read_text(encoding="utf-8")
    assert "    return moy_mem_heap_room();\n" in port
    # The shrink patch's anchor survives this one.
    assert "// The largest new region that is available to become Python heap is the largest\n" in port
    cfg = (tmp_path / "ports/esp32/mpconfigport.h").read_text(encoding="utf-8")
    assert "#define MP_PLAT_ALLOC_HEAP(size) moy_mem_heap_area(size)" in cfg
    assert "#define MP_PLAT_FREE_HEAP(ptr) ((void)moy_mem_give(ptr))" in cfg
    again = _ledger(tmp_path, {rel: (tmp_path / rel).read_text(encoding="utf-8")
                               for rel in _GC_LEDGER_STOCK})
    assert again.returncode == 0 and (tmp_path / "py" / "gc.c").read_text(
        encoding="utf-8") == gc_c


def test_a_gc_ledger_line_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    texts = dict(_GC_LEDGER_STOCK)
    texts["py/gc.c"] = texts["py/gc.c"].replace("MIN(avail, MAX(total_heap, needed))",
                                                "MIN(MAX(total_heap, needed), avail)")
    r = _ledger(tmp_path, texts)
    assert r.returncode != 0 and "did not apply" in r.stderr
    for rel, text in texts.items():
        assert (tmp_path / rel).read_text(encoding="utf-8") == text


# The stock lines tools/patch_gc_shrink_tail.py anchors on: the area add, the
# sweep's head, its freeing of an empty grown area, and the esp32 port's
# split-heap block.
_GC_SHRINK_STOCK = {
    "py/gc.c": (
        "static bool gc_try_add_heap(size_t failed_alloc) {\n"
        "    gc_add(new_heap, (void *)new_heap + to_alloc);\n"
        "}\n"
        "// Free unmarked heads and their tails\n"
        "static void gc_sweep_free_blocks(void) {\n"
        "        if (last_used_block == 0 && prev_area != NULL) {\n"
        "            NEXT_AREA(prev_area) = NEXT_AREA(area);\n"
        "            MP_PLAT_FREE_HEAP(area);\n"
        "            area = prev_area;\n"
        "        }\n"
        "        prev_area = area;\n"
        "}\n"),
    "ports/esp32/gccollect.c": (
        "#if MICROPY_GC_SPLIT_HEAP_AUTO\n"
        "\n"
        "// The largest new region that is available to become Python heap is the largest\n"
        "// free block in the ESP-IDF system heap.\n"),
}


def _shrink(tmp_path, texts=_GC_SHRINK_STOCK):
    for rel, text in texts.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    return subprocess.run([sys.executable, str(ROOT / "tools" / "patch_gc_shrink_tail.py"),
                           str(tmp_path)], capture_output=True, text=True)


def test_the_gc_tail_shrink_cuts_a_grown_area_that_the_sweep_keeps(tmp_path):
    r = _shrink(tmp_path)
    assert r.returncode == 0, r.stderr
    gc_c = (tmp_path / "py" / "gc.c").read_text(encoding="utf-8")
    # The cut is a grown area's that the sweep keeps: the empty-area free
    # stays first, the first area (prev_area NULL) is never cut.
    free_at = gc_c.index("MP_PLAT_FREE_HEAP(area);")
    cut_at = gc_c.index("else if (prev_area != NULL) {")
    assert free_at < cut_at < gc_c.index("moybyte_gc_shrink_tail(area);")
    assert gc_c.index("static void moybyte_gc_shrink_tail") < gc_c.index(
        "static void gc_sweep_free_blocks")
    # Without the board's define every hunk compiles to the stock sweep: the
    # helper, the lent table and its three calls.
    assert gc_c.count("defined(MOYBYTE_GC_SHRINK_MIN)") == 4
    assert "#ifdef MOYBYTE_GC_SHRINK_MIN\n        else if" in gc_c
    # The cut is the PSRAM ledger's, in place (tools/patch_gc_ledger.py).
    port = (tmp_path / "ports/esp32/gccollect.c").read_text(encoding="utf-8")
    assert "return moy_mem_resize(area, bytes) == area;" in port
    again = _shrink(tmp_path, {rel: (tmp_path / rel).read_text(encoding="utf-8")
                               for rel in _GC_SHRINK_STOCK})
    assert again.returncode == 0 and (tmp_path / "py" / "gc.c").read_text(
        encoding="utf-8") == gc_c


def test_the_gc_tail_shrink_cuts_only_an_area_grown_while_the_reserve_is_lent(tmp_path):
    """THE LENT AREAS: an area is noted as it is added, lent or not, and
    forgotten as the sweep frees it; the cut returns at once for one not
    noted; the port answers whether the reserve is lent now. A tree that
    carries the first layer alone gains the second."""
    assert _shrink(tmp_path).returncode == 0
    gc_c = (tmp_path / "py" / "gc.c").read_text(encoding="utf-8")
    table = gc_c.index("static bool moybyte_gc_lent_had")
    assert table < gc_c.index("static bool gc_try_add_heap")
    add = gc_c.index("gc_add(new_heap")
    assert add < gc_c.index("moybyte_gc_lent_note(new_heap, moybyte_gc_lent());")
    gate = gc_c.index("static void moybyte_gc_shrink_tail")
    assert gc_c.index("if (!moybyte_gc_lent_had(area)) {", gate) < gc_c.index(
        "size_t atb", gate)
    assert gc_c.index("moybyte_gc_lent_note(area, false);") < gc_c.index(
        "MP_PLAT_FREE_HEAP(area);")
    port = (tmp_path / "ports/esp32/gccollect.c").read_text(encoding="utf-8")
    assert "return moy_mem_heap_lent();" in port
    # the first layer alone (a tree patched before the second): the second lands
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import patch_gc_shrink_tail as P
    finally:
        sys.path.pop(0)
    first = {}
    for rel, text in _GC_SHRINK_STOCK.items():
        for f, _, old, new in P.patch_key.keyed(P.MARKER, P.HUNKS)[1]:
            if f == rel:
                text = text.replace(old, new)
        first[rel] = text
    assert P.LENT_MARKER not in first["py/gc.c"]
    assert _shrink(tmp_path / "old", first).returncode == 0
    assert (tmp_path / "old" / "py" / "gc.c").read_text(encoding="utf-8") == gc_c


def test_a_gc_tail_shrink_line_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    texts = dict(_GC_SHRINK_STOCK)
    texts["ports/esp32/gccollect.c"] = texts["ports/esp32/gccollect.c"].replace(
        "largest\n", "biggest\n", 1)
    r = _shrink(tmp_path, texts)
    assert r.returncode != 0 and "did not apply" in r.stderr
    for rel, text in texts.items():
        assert (tmp_path / rel).read_text(encoding="utf-8") == text


# The stock lines tools/patch_gc_ptr_bounds.py anchors on, in stock order: the
# end of gc_get_ptr_area, the collect's common start, and the two calls the
# mark makes to find a word's area (gc_collect_root, gc_mark_subtree).
_GC_C_BOUNDS_STOCK = (
    "#if MICROPY_GC_SPLIT_HEAP\n"
    "static inline mp_state_mem_area_t *gc_get_ptr_area(const void *ptr) {\n"
    "    for (mp_state_mem_area_t *area = &MP_STATE_MEM(area); area != NULL; area = NEXT_AREA(area)) {\n"
    "        if (ptr >= (void *)area->gc_pool_start   // must be above start of pool\n"
    "            && ptr < (void *)area->gc_pool_end) {   // must be below end of pool\n"
    "            return area;\n"
    "        }\n"
    "    }\n"
    "    return NULL;\n"
    "}\n"
    "#endif\n"
    "\n"
    "static void gc_collect_start_common(void) {\n"
    "    GC_ENTER();\n"
    "    MP_STATE_THREAD(gc_lock_depth) |= GC_COLLECT_FLAG;\n"
    "    MP_STATE_MEM(gc_stack_overflow) = 0;\n"
    "}\n"
    "\n"
    "void gc_collect_root(void **ptrs, size_t len) {\n"
    "        #if MICROPY_GC_SPLIT_HEAP\n"
    "        mp_state_mem_area_t *area = gc_get_ptr_area(ptr);\n"
    "        if (!area) {\n"
    "            continue;\n"
    "        }\n"
    "}\n"
    "\n"
    "static void gc_mark_subtree(mp_state_mem_area_t *area, size_t block)\n"
    "            #if MICROPY_GC_SPLIT_HEAP\n"
    "            mp_state_mem_area_t *ptr_area = gc_get_ptr_area(ptr);\n"
    "            if (!ptr_area) {\n"
    "}\n"
    "\n"
    "static void gc_deal_with_stack_overflow(void) {\n"
    "    while (MP_STATE_MEM(gc_stack_overflow)) {\n"
    "        MP_STATE_MEM(gc_stack_overflow) = 0;\n"
    "    }\n"
    "}\n"
    "\n"
    "void gc_free(void *ptr) {\n"
    "    area = gc_get_ptr_area(ptr);\n"
    "}\n"
)


def _bounds(tmp_path, text=_GC_C_BOUNDS_STOCK):
    (tmp_path / "py").mkdir(exist_ok=True)
    gc_c = tmp_path / "py" / "gc.c"
    gc_c.write_text(text, encoding="utf-8")
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "patch_gc_ptr_bounds.py"),
                        str(tmp_path)], capture_output=True, text=True)
    return gc_c, r


def test_the_gc_mark_bounds_patch_bounds_the_mark_and_nothing_else(tmp_path):
    gc_c, r = _bounds(tmp_path)
    assert r.returncode == 0, r.stderr
    src = gc_c.read_text(encoding="utf-8")
    # The bounds are taken where every collection starts, inside the split
    # heap's #if, and defined before that start reads them.
    take = src.index("    gc_mark_bounds(); // Moybyte: mark bounds\n")
    assert src.index("static void gc_mark_bounds(void) {") < take
    assert src.index("MP_STATE_THREAD(gc_lock_depth) |= GC_COLLECT_FLAG;") < take
    assert src.rindex("#if MICROPY_GC_SPLIT_HEAP", 0, take) > src.index("static void gc_collect_start_common")
    # The mark's two lookups go through the bound; the other callers keep the walk.
    assert src.count("gc_get_mark_area(ptr); // Moybyte: mark bounds") == 2
    assert "    area = gc_get_ptr_area(ptr);\n" in src
    # One unsigned compare rejects a word on either side.
    assert "(uintptr_t)ptr - moybyte_gc_mark_lo >= moybyte_gc_mark_span" in src
    _gc, again = _bounds(tmp_path, src)
    assert again.returncode == 0 and _gc.read_text(encoding="utf-8") == src


def test_a_gc_mark_bounds_line_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    text = _GC_C_BOUNDS_STOCK.replace(
        "mp_state_mem_area_t *ptr_area = gc_get_ptr_area(ptr);",
        "mp_state_mem_area_t *ptr_area = gc_get_ptr_area((void *)ptr);")
    gc_c, r = _bounds(tmp_path, text)
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert gc_c.read_text(encoding="utf-8") == text


def test_the_gc_mark_bounds_patch_lands_beside_the_growth_step(tmp_path):
    """Both patch gc.c and neither hunk touches the other's lines: either
    order gives the same file."""
    a, b = tmp_path / "a", tmp_path / "b"
    tools = ROOT / "tools"
    for d in (a, b):
        (d / "py").mkdir(parents=True)
        (d / "py" / "gc.c").write_text(_GC_C_BOUNDS_STOCK + _GC_C_GROW_STOCK, encoding="utf-8")
    bounds = [sys.executable, str(tools / "patch_gc_ptr_bounds.py")]
    grow = [sys.executable, str(tools / "patch_gc_grow_step.py")]
    for d, order in ((a, (bounds, grow)), (b, (grow, bounds))):
        for cmd in order:
            assert subprocess.run(cmd + [str(d)]).returncode == 0
    assert (a / "py" / "gc.c").read_text() == (b / "py" / "gc.c").read_text()


def test_the_skip_used_patch_applies_once_and_refuses_another_version(tmp_path):
    """Every hunk lands on a tree of its stock lines; a second run writes
    nothing; a tree of an older text is refused with the reset named."""
    sys.path.insert(0, str(ROOT / "tools"))
    import patch_gc_skip_used as patch
    (tmp_path / "py").mkdir()
    for rel in ("py/gc.c", "py/mpstate.h"):
        (tmp_path / rel).write_text("".join(h[2] for h in patch.HUNKS if h[0] == rel), encoding="utf-8")
    cmd = [sys.executable, str(ROOT / "tools" / "patch_gc_skip_used.py"), str(tmp_path)]
    assert subprocess.run(cmd).returncode == 0
    gc_c = tmp_path / "py" / "gc.c"
    src = gc_c.read_text(encoding="utf-8")
    assert src.count("moybyte_gc_used_cut(area, ") == 2          # both places a block is freed by name
    assert subprocess.run(cmd).returncode == 0 and gc_c.read_text(encoding="utf-8") == src
    gc_c.write_text(re.sub(r"\[[0-9a-f]{12}\]", "[000000000000]", src), encoding="utf-8")
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode != 0 and "reset the tree" in r.stderr


# The stock lines tools/patch_gc_stack_psram.py anchors on, one hunk a file:
# the MP state's two stack arrays, gc_init's first area, the port config's
# last include and the end of the port's gc_collect.
_STK_STOCK = {
    "py/mpstate.h": (
        "typedef struct _mp_state_mem_t {\n"
        "    mp_state_mem_area_t area;\n"
        "\n"
        "    int gc_stack_overflow;\n"
        "    MICROPY_GC_STACK_ENTRY_TYPE gc_block_stack[MICROPY_ALLOC_GC_STACK_SIZE];\n"
        "    #if MICROPY_GC_SPLIT_HEAP\n"
        "    // Array that tracks the area for each block on gc_block_stack.\n"
        "    mp_state_mem_area_t *gc_area_stack[MICROPY_ALLOC_GC_STACK_SIZE];\n"
        "    #endif\n"
        "} mp_state_mem_t;\n"),
    "py/gc.c": (
        "void gc_init(void *start, void *end) {\n"
        "    gc_setup_area(&MP_STATE_MEM(area), start, end);\n"
        "}\n"),
    "ports/esp32/mpconfigport.h": (
        "#include \"mpconfigboard.h\"\n"
        "\n"
        "#include <stdint.h>\n"
        "#include \"freertos/FreeRTOS.h\"\n"),
    "ports/esp32/gccollect.c": (
        "#if 1\n"
        "#else\n"
        "#error unknown CONFIG_IDF_TARGET_ARCH\n"
        "#endif\n"),
}

# Compiles the four patched files against stub heaps: two gc_inits (a soft
# reset between them), then the state's size, the depth, and where the stacks
# point. Stores to both stacks' last entries keep the layout honest.
_STK_HARNESS = """\
#include <stdarg.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
static unsigned s_caps, s_allocs;
static size_t s_size;
static void *s_block;
void *heap_caps_malloc_prefer(size_t size, size_t num, ...) {
    va_list ap;
    va_start(ap, num);
    s_caps = va_arg(ap, unsigned);
    va_end(ap);
    s_size = size;
    s_allocs++;
    return s_block = malloc(size);
}
void esp_restart(void) { exit(3); }
#include "mpconfigport.h"
#ifndef MICROPY_ALLOC_GC_STACK_SIZE
#define MICROPY_ALLOC_GC_STACK_SIZE (64)
#endif
#define MICROPY_GC_STACK_ENTRY_TYPE size_t
#define MICROPY_GC_SPLIT_HEAP (1)
typedef struct { int unused; } mp_state_mem_area_t;
#include "mpstate.h"
static mp_state_mem_t mem;
#define MP_STATE_MEM(x) (mem.x)
static void gc_setup_area(mp_state_mem_area_t *a, void *s, void *e) { (void)a; (void)s; (void)e; }
#include "gc.c"
#include "gccollect.c"
int main(void) {
    gc_init(NULL, NULL);
    void *first = (void *)mem.gc_block_stack;
    gc_init(NULL, NULL);
    int n = MICROPY_ALLOC_GC_STACK_SIZE;
    mem.gc_block_stack[n - 1] = 1;
    mem.gc_area_stack[n - 1] = &mem.area;
    int in_block = s_block != NULL && (void *)mem.gc_block_stack == s_block
        && (char *)mem.gc_area_stack == (char *)s_block + n * sizeof(size_t)
        && (char *)&mem.gc_area_stack[n] == (char *)s_block + s_size;
    printf("%zu %d %u %u %zu %d %d\\n", sizeof(mem), n, s_allocs, s_caps, s_size,
           in_block, first == (void *)mem.gc_block_stack);
    return 0;
}
"""


def _stk_tree(tmp_path, texts=None):
    for rel, text in (texts or _STK_STOCK).items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def _stk_patch(tmp_path):
    return sh("moybyte_patch_gc_stack_psram", MPY_DIR=str(tmp_path),
              REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)


@pytest.fixture
def gc_stack(tmp_path):
    """The patched tree, compiled per (CONFIG_SPIRAM, the board's depth): a
    tuple (state bytes, depth, allocations, caps asked, bytes asked, stacks in
    the block, same block after the soft reset)."""
    if shutil.which("gcc") is None:
        pytest.skip("no host C compiler")
    _stk_tree(tmp_path)
    r = _stk_patch(tmp_path)
    assert r.returncode == 0, r.stderr
    port = tmp_path / "ports" / "esp32"
    (port / "freertos").mkdir()
    (port / "freertos" / "FreeRTOS.h").write_text("#include <stddef.h>\n", encoding="utf-8")
    (port / "esp_heap_caps.h").write_text(
        "#define MALLOC_CAP_SPIRAM (1u << 10)\n#define MALLOC_CAP_8BIT (1u << 2)\n"
        "#define MALLOC_CAP_DEFAULT (1u << 12)\n", encoding="utf-8")
    (port / "esp_system.h").write_text("", encoding="utf-8")
    (port / "harness.c").write_text(_STK_HARNESS, encoding="utf-8")

    def build(spiram, depth=None):
        (port / "mpconfigboard.h").write_text(
            "#define MICROPY_ALLOC_GC_STACK_SIZE (%d)\n" % depth if depth else "", encoding="utf-8")
        exe = port / ("h_%d_%d" % (spiram, depth or 0))
        defs = ["-DCONFIG_SPIRAM=1"] if spiram else []
        subprocess.run(["gcc", "-Wall", "-Werror", "-I", str(port), "-I", str(tmp_path / "py")]
                       + defs + ["-o", str(exe), str(port / "harness.c")], check=True)
        out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout
        return tuple(int(x) for x in out.split())
    return build


def test_a_psram_build_keeps_the_mark_stack_in_one_psram_block(gc_stack):
    import ctypes
    word = ctypes.sizeof(ctypes.c_size_t)
    state, depth, allocs, caps, size, in_block, same = gc_stack(spiram=True)
    assert depth == 4096
    assert caps == (1 << 10) | (1 << 2)              # MALLOC_CAP_SPIRAM | 8BIT first
    assert size == depth * 2 * word and in_block
    assert allocs == 1 and same                      # made once, kept across a soft reset
    assert state < 64 * word                         # the state holds two pointers, not the stack


def test_a_build_without_psram_keeps_the_stock_arrays_at_the_boards_depth(gc_stack):
    import ctypes
    word = ctypes.sizeof(ctypes.c_size_t)
    state, depth, allocs, caps, size, in_block, same = gc_stack(spiram=False, depth=256)
    assert depth == 256 and allocs == 0 and not in_block
    assert state >= 256 * 2 * word                   # both arrays in the MP state


def test_the_gc_stack_psram_patch_is_idempotent(tmp_path):
    _stk_tree(tmp_path)
    assert _stk_patch(tmp_path).returncode == 0
    once = {rel: (tmp_path / rel).read_text(encoding="utf-8") for rel in _STK_STOCK}
    assert all("Moybyte: mark stack in PSRAM" in t for t in once.values())
    assert _stk_patch(tmp_path).returncode == 0
    assert {rel: (tmp_path / rel).read_text(encoding="utf-8") for rel in _STK_STOCK} == once


def test_a_gc_stack_psram_line_that_changed_shape_FAILS_and_writes_nothing(tmp_path):
    texts = dict(_STK_STOCK)
    texts["py/gc.c"] = texts["py/gc.c"].replace("&MP_STATE_MEM(area)", "&MP_STATE_MEM(area) ")
    _stk_tree(tmp_path, texts)
    r = _stk_patch(tmp_path)
    assert r.returncode != 0 and "did not apply" in r.stderr
    assert {rel: (tmp_path / rel).read_text(encoding="utf-8") for rel in texts} == texts


def test_every_board_that_takes_the_ui_engine_stages_its_pages_and_lua_layer():
    """A board's build.sh calls the two stagers and its board.toml keeps what
    they write: a board that takes `moy_uitree` and does neither builds an
    image whose Lua tree apps hang the console (the Elecrow P4's first merge
    with the engine, 2026-11-22), and nothing else in the build says so."""
    sys.path.insert(0, str(ROOT / "tools"))
    import board
    import board_config

    taking = []
    for name, d in sorted(board.boards(ROOT).items()):
        takes = {t for t in board_config.native_takes(d)}
        if "moy_uitree" in takes:
            taking.append(name)
            script = (Path(d) / "build.sh").read_text(encoding="utf-8")
            keep = board.board_file(d).get("modules", {}).get("keep", [])
            for stager in ("moybyte_stage_uitree_pages", "moybyte_stage_uitree_lua"):
                assert stager in script, "%s's build.sh never calls %s" % (name, stager)
            for kept in ("uitree_pages.py", "uitree_lua.py"):
                assert kept in keep, "%s's board.toml does not keep %s" % (name, kept)
    assert len(taking) >= 5, taking


# -- the P4 restart patch -------------------------------------------------------

RESTART_C = "components/esp_system/port/soc/esp32p4/system_internal.c"


def _stock_restart_file(idf):
    """system_internal.c as far as the patches read it: each hunk's stock lines
    (its context and what it takes out) at about the line it names."""
    lines = []
    for name in ("p4_restart_idles_the_sdmmc_dma", "p4_restart_after_the_cache_sync"):
        text = (ROOT / "patches" / (name + ".patch")).read_text(encoding="utf-8")
        for hunk in text.split("\n@@ ")[1:]:
            head, *body = hunk.split("\n")
            start = int(head.split()[0].lstrip("-").split(",")[0])
            if start > len(lines):              # the second one's include is by the first's
                lines += ["// filler"] * (start - 1 - len(lines))
                lines += [b[1:] for b in body if b[:1] in (" ", "-")]
    f = idf / RESTART_C
    f.parent.mkdir(parents=True)
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f


def test_the_p4_restart_patch_idles_the_sdmmc_before_any_reset_and_is_idempotent(tmp_path):
    """ESP-IDF's P4 restart resets the SDMMC host mid-transfer; a write burst
    cut there deadlocks the AXI interconnect through every CPU reset after
    (moybyte_patch_p4_restart_system says why). The idle must come before the
    first module reset, and a warm tree is left as it is."""
    f = _stock_restart_file(tmp_path)
    r = sh("moybyte_patch_p4_restart_system", IDF_DIR=str(tmp_path), REPO_ROOT=str(ROOT))
    assert r.returncode == 0, r.stderr
    src = f.read_text(encoding="utf-8")
    assert '#include "hal/sdmmc_ll.h"' in src
    idle = src.index("sdmmc_ll_stop_dma(&SDMMC)")
    assert idle < src.index("// Set Peripheral clk rst")
    assert src.index("HP_SYSTEM_CPU_ICM_H2X_BRIDGE_BUSY") < src.index("// Set Peripheral clk rst")
    r = sh("moybyte_patch_p4_restart_system", IDF_DIR=str(tmp_path), REPO_ROOT=str(ROOT))
    assert r.returncode == 0 and r.stdout.strip() == ""
    assert f.read_text(encoding="utf-8") == src


def test_a_p4_restart_resets_the_other_core_outside_a_cache_sync(tmp_path):
    """A core reset inside a cache sync leaves the cache's registers answering
    the restarting core with a bus error, a panic in the middle of the
    restart: the core stands still first, then the sync is let finish."""
    f = _stock_restart_file(tmp_path)
    r = sh("moybyte_patch_p4_restart_system", IDF_DIR=str(tmp_path), REPO_ROOT=str(ROOT))
    assert r.returncode == 0, r.stdout + r.stderr
    src = f.read_text(encoding="utf-8")
    still, done = src.index("esp_cpu_stall(other_core_id)"), src.index("REG_GET_BIT(CACHE_SYNC_CTRL_REG, CACHE_SYNC_DONE)")
    assert still < done < src.index("esp_cpu_reset(other_core_id)") < src.rindex("esp_cpu_stall(other_core_id)")
    assert '#include "soc/cache_reg.h"' in src
    r = sh("moybyte_patch_p4_restart_system", IDF_DIR=str(tmp_path), REPO_ROOT=str(ROOT))
    assert r.returncode == 0 and r.stdout.strip() == "" and f.read_text(encoding="utf-8") == src


def test_the_p4_boot_check_resets_the_chip_once_for_an_axi_deadlock():
    """The floor under the restart patch (native/moy_sd, THE AXI DEADLOCK): a
    boot that finds the interconnect's deadlock bit resets the chip through
    the LP watchdog's RTC stage, and a boot that reset began does not again."""
    src = (ROOT / "native" / "moy_sd" / "moy_sd.c").read_text(encoding="utf-8")
    body = src[src.index("static void sd_axi_deadlock_check"):]
    body = body[:body.index("\n}\n")]
    assert "MOY_ICM_INT_RAW" in body and "MOY_ICM_DLOCK_BIT" in body
    assert body.index("RESET_REASON_SYS_RWDT") < body.index("LP_WDT_CONFIG0_REG")
    assert "MOY_RWDT_STG_RESET_RTC << LP_WDT_WDT_STG0_S" in body
    assert "__attribute__((constructor))" in src[src.index("THE AXI DEADLOCK"):src.index(
        "static void sd_axi_deadlock_check")]


# A patcher keyed on its marker alone skips a tree patched by its older text,
# and the image compiles the old patch silently: the keyed patchers' marker
# carries a digest of their hunks (tools/patch_key.py).
def _gc_stock_of(name):
    """The stock lines a keyed patcher anchors on, from its hunks."""
    P = _tool(name)
    texts = {}
    for f, _n, old, _new in P.HUNKS:
        texts[f] = texts.get(f, "") + "/* stock */\n" + old
    return texts


def _gc_big_stock():
    """The stock lines tools/patch_gc_big.py anchors on, from its hunks."""
    return _gc_stock_of("patch_gc_big")


_KEYED = (
    ("patch_gc_ledger", lambda: _GC_LEDGER_STOCK, ("MARKER",)),
    ("patch_gc_big", _gc_big_stock, ("MARKER",)),
    ("patch_gc_shrink_tail", lambda: _GC_SHRINK_STOCK, ("MARKER", "LENT_MARKER")),
    ("patch_gc_solo", lambda: _gc_stock_of("patch_gc_solo"), ("MARKER",)),
    ("patch_gc_empty_area", lambda: _gc_stock_of("patch_gc_empty_area"), ("MARKER",)),
    ("patch_gc_last_block", lambda: _gc_stock_of("patch_gc_last_block"), ("MARKER",)),
    ("patch_uzlib_codes", lambda: _gc_stock_of("patch_uzlib_codes"), ("MARKER",)),
    ("patch_stack_margin", lambda: _gc_stock_of("patch_stack_margin"), ("MARKER",)),
    ("patch_fatfs_names", lambda: _fatfs_names_stock(), ("MARKER",)),
    ("patch_fatfs_move", lambda: _gc_stock_of("patch_fatfs_move"), ("MARKER",)),
    ("patch_fatfs_loop", lambda: _gc_stock_of("patch_fatfs_loop"), ("MARKER",)),
    ("patch_listing_error", lambda: _gc_stock_of("patch_listing_error"), ("MARKER",)),
    ("patch_no_native_emit", lambda: _gc_stock_of("patch_no_native_emit"), ("MARKER",)),
    ("patch_socket_wait", lambda: _gc_stock_of("patch_socket_wait"), ("MARKER",)),
)


def _fatfs_names_stock():
    """tools/patch_fatfs_names.py's stock lines, and the listing it reads."""
    return dict(_gc_stock_of("patch_fatfs_names"), **{"extmod/vfs_fat.c": "/* stock */\n"})


def test_the_fat_names_patch_turns_on_the_utf8_api_and_nothing_else(tmp_path):
    """The patch moves FatFS's API encoding and leaves the listing stock; a
    tree whose listing carries an older version of it is refused, with the
    reset named, and nothing written."""
    P = _tool("patch_fatfs_names")
    for rel, text in _fatfs_names_stock().items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    assert P.apply(str(tmp_path)) == "patched"
    conf = (tmp_path / "lib/oofatfs/ffconf.h").read_text(encoding="utf-8")
    assert "#define FF_LFN_UNICODE  2\n" in conf and "FF_LFN_UNICODE  0" not in conf
    assert (tmp_path / "extmod/vfs_fat.c").read_text(encoding="utf-8") == "/* stock */\n"
    (tmp_path / "extmod/vfs_fat.c").write_text(
        "// a listing skips a name (tools/patch_fatfs_names.py).\n", encoding="utf-8")
    (tmp_path / "lib/oofatfs/ffconf.h").write_text(
        _fatfs_names_stock()["lib/oofatfs/ffconf.h"], encoding="utf-8")
    with pytest.raises(SystemExit) as err:
        P.apply(str(tmp_path))
    assert "another version of this patch" in str(err.value)
    assert "checkout -- ." in str(err.value)
    assert "FF_LFN_UNICODE  0" in (tmp_path / "lib/oofatfs/ffconf.h").read_text(encoding="utf-8")


def _tool(name):
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import importlib
        return importlib.import_module(name)
    finally:
        sys.path.pop(0)


@pytest.mark.parametrize("name, stock, markers", _KEYED, ids=[k[0] for k in _KEYED])
def test_a_patch_body_that_changes_under_the_same_marker_is_refused_on_a_patched_tree(
        tmp_path, name, stock, markers):
    """Each hunk's body changed with its marker kept: the tree its old text
    patched is refused with the reset named, never taken for this version."""
    P = _tool(name)
    for rel, text in stock().items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    assert P.apply(str(tmp_path)) == "patched"
    assert P.apply(str(tmp_path)) == "already"
    patched = {rel: (tmp_path / rel).read_text(encoding="utf-8") for rel in stock()}
    for attr in ("HUNKS", "LENT_HUNKS"):
        hunks = getattr(P, attr, None)
        if hunks is None:
            continue
        for i, (f, n, old, new) in enumerate(hunks):
            changed = list(hunks)
            changed[i] = (f, n, old, new + "/* changed */\n")
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr(P, attr, changed)
                with pytest.raises(SystemExit) as err:
                    P.apply(str(tmp_path))
            assert "another version of this patch" in str(err.value)
            assert "checkout -- ." in str(err.value)
            for rel, text in patched.items():
                assert (tmp_path / rel).read_text(encoding="utf-8") == text


def test_the_gc_ledger_patch_names_the_split_reserve_a_tree_carries(tmp_path):
    texts = dict(_GC_LEDGER_STOCK)
    texts["ports/esp32/gccollect.c"] = texts["ports/esp32/gccollect.c"].replace(
        "    return heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT);\n",
        "    if (pool <= MOYBYTE_GC_SPLIT_RESERVE) return 0;\n")
    r = _ledger(tmp_path, texts)
    assert r.returncode != 0 and "moybyte_patch_gc_split_reserve" in r.stderr
    assert "checkout -- ." in r.stderr


def _guarded(tmp_path, python, root=None):
    """The toolchain guard run over a build dir holding one configured tree,
    with the IDF's Python environment `python`: whether the tree survived."""
    build = tmp_path / "build"
    tree = build / "micropython" / "ports" / "esp32" / "build-MOYBYTE_TEST"
    if not tree.exists():
        tree.mkdir(parents=True)
        (tree / "CMakeCache.txt").write_text("PYTHON:FILEPATH=%s\n" % python)
    idf = tmp_path / "idf"
    idf.mkdir(exist_ok=True)
    r = sh("BUILD_DIR='%s'; IDF_DIR='%s'; MPY_DIR='%s'%s\nmoybyte_toolchain_guard bash"
           % (build, idf, build / "micropython", "; REPO_ROOT='%s'" % root if root else ""),
           IDF_PYTHON_ENV_PATH=python)
    assert r.returncode == 0, r.stderr
    return (tree / "CMakeCache.txt").exists()


def test_a_moved_idf_python_starts_the_configured_trees_again(tmp_path):
    """A board image whose IDF Python moved (3.10 to 3.11) is a toolchain
    move: idf.py refuses a tree configured under the other one."""
    assert _guarded(tmp_path, "/opt/py_env/idf5.5_py3.10_env")
    assert _guarded(tmp_path, "/opt/py_env/idf5.5_py3.10_env")
    assert not _guarded(tmp_path, "/opt/py_env/idf5.5_py3.11_env")
    stamp = (tmp_path / "build" / ".toolchain").read_text()
    assert "python=/opt/py_env/idf5.5_py3.11_env" in stamp


def test_other_idf_patches_start_the_configured_trees_again(tmp_path):
    """A board image made for other patches holds other ESP-IDF sources: a tree
    that went back to an older image kept the newer image's object, a patch
    this checkout no longer had, for ninja goes by the files' times."""
    root = tmp_path / "root"
    (root / "patches").mkdir(parents=True)
    (root / "tools").mkdir()
    (root / "tools" / "esp32_idf_patches.sh").write_text("")
    (root / "patches" / "a.patch").write_text("one")
    env = "/opt/py_env/idf5.5_py3.11_env"
    assert _guarded(tmp_path, env, root)
    assert _guarded(tmp_path, env, root)
    (root / "patches" / "a.patch").write_text("two")
    assert not _guarded(tmp_path, env, root)


def test_a_source_that_registers_nothing_now_loses_its_stale_split(tmp_path):
    """A source whose registration a define compiles out (moy_lora.h's THE
    IMAGE) kept its old split, and a warm build linked a module whose object
    was gone: moybyte_mpy_stale_split removes the split of a source that
    yields nothing in any of its stretches, and keeps one that yields some in
    one stretch of several (a source another includes)."""
    pinned = ROOT / ".build" / "unix_micropython" / "micropython" / "py" / "makeqstrdefs.py"
    if not pinned.exists():
        pytest.skip("no pinned MicroPython checkout (make unix-micropython)")
    py = tmp_path / "mpy" / "py"
    py.mkdir(parents=True)
    (py / "makeqstrdefs.py").write_text(pinned.read_text(encoding="utf-8"))
    for _ in range(2):          # the second run is a warm tree's no-op
        r = sh("moybyte_mpy_stale_split", MPY_DIR=str(tmp_path / "mpy"))
        assert r.returncode == 0, r.stderr
    split = tmp_path / "module"
    split.mkdir()
    stale = split / "gone.c.module"
    stale.write_text("MP_REGISTER_MODULE(MP_QSTR_gone, gone_module);\n")
    pre = tmp_path / "qstr.i.last"
    pre.write_text('# 1 "kept.c"\n'
                   "MP_REGISTER_MODULE(MP_QSTR_kept, kept_module);\n"
                   '# 1 "inner.c"\n'
                   "int x;\n"
                   '# 9 "kept.c"\n'
                   "int y;\n"
                   '# 1 "gone.c"\n'
                   "int z;\n")
    r = subprocess.run([sys.executable, str(py / "makeqstrdefs.py"), "split", "module",
                        str(pre), str(split), "_"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert not stale.exists()
    assert "MP_QSTR_kept" in (split / "kept.c.module").read_text()


def test_the_stack_reserve_patch_moves_the_ports_margin_and_nothing_else(tmp_path):
    """The reserve is the port's one margin, which every Python-running task's
    limit subtracts (py/cstack.h): the VM task's, a thread's, a Bluetooth
    handler's. The patched tree names the tool's RESERVE there, once."""
    P = _tool("patch_stack_margin")
    f = tmp_path / "ports" / "esp32" / "mpconfigport.h"
    f.parent.mkdir(parents=True)
    f.write_text("#define MICROPY_ENABLE_GC                   (1)\n"
                 "#define MICROPY_STACK_CHECK_MARGIN          (1024)\n"
                 "#define MICROPY_ENABLE_EMERGENCY_EXCEPTION_BUF (1)\n", encoding="utf-8")
    r = sh("moybyte_patch_stack_margin", MPY_DIR=str(tmp_path),
           REPO_ROOT=str(ROOT), BUILD_PYTHON=sys.executable)
    assert r.returncode == 0, r.stderr
    c = f.read_text(encoding="utf-8")
    assert c.count("MICROPY_STACK_CHECK_MARGIN") == 1
    assert "#define MICROPY_STACK_CHECK_MARGIN          (%d)\n" % P.RESERVE in c
    assert P.RESERVE >= 4096 and "(1024)" not in c
    assert "#define MICROPY_ENABLE_GC                   (1)\n" in c
    assert P.apply(str(tmp_path)) == "already"


def test_the_vm_task_counts_its_stack_check_from_its_real_stack():
    """moy_vm_task hands the check the stack it has under its own frame, never
    the task's nominal size: counted from the nominal size the frames above
    it came out of the reserve."""
    src = (ROOT / "native" / "moy_kernel" / "moy_kernel.c").read_text(encoding="utf-8")
    assert "mp_cstack_init_with_top((void *)sp, MICROPY_TASK_STACK_SIZE)" not in src
    assert ("mp_cstack_init_with_top((void *)sp, "
            "(size_t)((uintptr_t)sp - (uintptr_t)pxTaskGetStackStart(NULL)))") in src
