#!/usr/bin/env bash
# Moybyte WEB RUNNER build (#151): the shared runtime/ console compiled for the
# browser -- MicroPython's `webassembly` port (a custom `moybyte` variant) + the
# staged console modules + a cart bundle + the driver page, assembled into a
# fully STATIC dist/ (no per-visitor server process; host it anywhere).
#
# Follows the board build.sh pattern: toolchain cloned into .build/ (gitignored),
# canonical module sources staged as COPIES from runtime/ every build, output to
# dist/. Unlike the boards this needs no ESP-IDF -- just emsdk (installed at
# EMSDK_VERSION below, by tools/emsdk_tree.sh) and node (for the harness).
#
#   ./build.sh              # stage + FROZEN build + assemble dist/ (the ship
#                           # shape: the console is frozen bytecode inside the
#                           # wasm -- no modules.json fetch, no in-browser
#                           # compile of the 2MB source tree)
#   ./build.sh --site       # the same, for the project site: the Terminal's C
#                           # shell runs in the browser on its own store (its
#                           # own tree and dist_site/). The plain build is the
#                           # one every board bakes: its Terminal is a face of
#                           # the serving board's shell (native/moy_sh/
#                           # moy_sh_link.h), and the shell stays out of it,
#                           # because the bundle rides every board image twice
#   ./build.sh --stage-only # re-stage modules/carts/page only (fast dev loop):
#                           # dist/ gains modules.json and the page loads the
#                           # staged sources into the VFS, which SHADOWS the
#                           # frozen copies (sys.path puts /modules first) --
#                           # so runtime/ edits are testable without a rebuild

# This build is Moybyte's own browser console and nothing else's (the spec repo
# builds its own player from libmoy -- .claude/rules/web.md).
#
# Variant notes (variant/mpconfigvariant.*, copied into the port):
#   - pyscript-shaped: GC_SPLIT_HEAP_AUTO -> collections defer to the JS<->Python
#     call boundary (frame boundary for us), which removes the
#     emscripten_scan_registers dependency -> NO -s ASYNCIFY (it instruments every
#     wasm function; dropping it halves the .wasm and speeds the whole VM).
#   - no periodic mp_js_hook (node REPL Ctrl-C plumbing; costs a call / 10 VM ops).
#   - the boards' object model: REPR_C over wasm32's 32-bit word, single
#     floats, so a page's Python computes a lockstep match as a board's does.
# Port patches applied idempotently below (upstream MicroPython vs emscripten 6.x):
#   - Makefile: two -Wno-* (new clang warnings tripping -Werror) + -Os on the
#     LINK step (emcc defaults the JS glue to -O0 + ASSERTIONS, and the
#     assertions abort on the port's own patterns).
#   - library.js: mp_hal_get_interrupt_char ccall passed 1 arg to a 0-arg C
#     function (node-only path; assertions abort).
#   - mpconfigport.h: its double float width under #ifndef, so the variant's
#     singles stand; proxy_c.c widens a float to the double it stores, and
#     modtime.c's time.time() is whole seconds, an int, as on every board.
#   - py/obj.h: an equal-length slice store moves no tail
#     (tools/patch_slice_store.py, the VM patch every board takes).
#   - py/obj.c: an immediate object past True is a world's actor
#     (tools/patch_actor_value.py, as every console board does).
#   - py/objtype.c: an attribute deleted lets go of what it held
#     (tools/patch_attr_del.py, the VM patch every board takes).
#   - py/map.c: a hash map grows at three quarters full
#     (tools/patch_map_load.py, as every console board does).
#   - py/gc.c: a block grown in place to its area's end keeps a collect inside
#     the area (tools/patch_gc_last_block.py, as every board does).
#   - lib/uzlib/tinflate.c: a deflate code that names nothing ends the stream
#     (tools/patch_uzlib_codes.py, as every board does).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
export REPO_ROOT   # read by the python heredocs below
BUILD_DIR="${SCRIPT_DIR}/.build"
DIST_DIR="${SCRIPT_DIR}/dist"
MPY_DIR="${BUILD_DIR}/micropython"
EMSDK_DIR="${BUILD_DIR}/emsdk"
PORT_DIR="${MPY_DIR}/ports/webassembly"
STAGE_DIR="${BUILD_DIR}/stage"
# shellcheck source=../../tools/upstream_pins.env
source "${REPO_ROOT}/tools/upstream_pins.env"
MPY_TAG="${MPY_TAG:-${MOYBYTE_MPY_TAG}}"
# The emscripten the bundle is compiled with: emcc's output is not byte-reproducible
# across versions, and this bundle rides every board image. It is the version
# moy-spec's preflight builds its player in (EMSDK_IMAGE there); move them together.
EMSDK_VERSION="${EMSDK_VERSION:-6.0.7}"

PY="${REPO_ROOT}/.venv/bin/python"
[ -x "${PY}" ] || PY=python3

STAGE_ONLY=0
SITE=0
case "${1:-}" in
  --stage-only) STAGE_ONLY=1 ;;
  --site) SITE=1 ;;
esac

# One build of a checkout at a time: every mode shares .build/ (the staged
# usermods, their usermods.next, stage/), so a second build's restage pulls
# files out from under the first's compile. A board pass builds the console
# first, so two passes from one worktree start two of these at once (#456).
mkdir -p "${BUILD_DIR}"
if command -v flock >/dev/null 2>&1; then
  exec {WEB_BUILD_LOCK}>"${BUILD_DIR}/.build.lock"
  if ! flock -n "${WEB_BUILD_LOCK}"; then
    echo "== waiting for this checkout's other console build"
    flock "${WEB_BUILD_LOCK}"
  fi
fi

# Each variant compiles in a tree of its own, so switching between them
# rebuilds nothing: build-moybyte (the boards') and build-moybyte-site.
WASM_BUILD="build-moybyte"
if [ "${SITE}" = "1" ]; then
  WASM_BUILD="build-moybyte-site"
  DIST_DIR="${SCRIPT_DIR}/dist_site"
fi

# ---------------------------------------------------------------------------
# 1. Toolchain (skipped with --stage-only): emsdk + micropython clone + patches.
# ---------------------------------------------------------------------------
if [ "${STAGE_ONLY}" = "0" ]; then
  mkdir -p "${BUILD_DIR}"
  # Absent: cloned and installed (~1 GB, once). Present at another version: moved
  # to EMSDK_VERSION. Unobtainable: the build stops. A tree at the pin is a no-op.
  bash "${REPO_ROOT}/tools/emsdk_tree.sh" "${EMSDK_DIR}" "${EMSDK_VERSION}"
  # Cloned when absent -- from the P4 target's local checkout when it has one,
  # which skips the network -- and, on every run, put at MPY_TAG: a tree at
  # another tag is reset to stock (the patches below re-apply), never compiled.
  bash "${REPO_ROOT}/tools/mpy_tree.sh" "${MPY_DIR}" "${MPY_TAG}" \
    "${REPO_ROOT}/firmware/esp32_p4_wifi6_touch_lcd_7b/.build/micropython"
  # SEPARATE from the clone on purpose. Three reasons, both learned from the first
  # Pages deploy: `--quiet` has to precede the path (after it, git reads it as a
  # second pathspec and dies with "pathspec '--quiet' did not match"), and a
  # checkout can exist WITHOUT its submodule -- which is exactly what that failed
  # run left in the CI cache, since the clone succeeded and only this line broke.
  # Guarding it meant a half-built .build/ could never repair itself. It is a
  # no-op once the submodule is there, so running it every build costs nothing.
  # (Third: a tree just reset to another tag carries that tag's pin, which
  # only this moves the submodule to.)
  (cd "${MPY_DIR}" && git submodule update --init --quiet lib/micropython-lib)

  # Port patches (idempotent -- grep-guarded).
  MK="${PORT_DIR}/Makefile"
  if ! grep -q 'Wno-unused-but-set-global' "${MK}"; then
    sed -i 's/^CFLAGS += -std=c99 -Wall -Werror -Wdouble-promotion -Wfloat-conversion$/& -Wno-unused-but-set-global -Wno-unused-but-set-variable/' "${MK}"
  fi
  if ! grep -q '^JSFLAGS += -Os$' "${MK}"; then
    sed -i 's|^JSFLAGS += -s EXPORTED_FUNCTIONS="\\$|JSFLAGS += -Os\nJSFLAGS += -s EXPORTED_FUNCTIONS="\\|' "${MK}"
  fi
  # A usermod cannot silence -Wunknown-pragmas by itself: py.mk folds
  # CFLAGS_USERMOD into CFLAGS at its include (line ~32) and the port appends
  # its own -Wall AFTER that (line ~48), which re-enables the warning -- and
  # -Werror makes it fatal. moy_gfx's vendored kernels carry in-source
  # `#pragma GCC optimize("O3")` pins that clang parses and ignores, so the
  # suppression has to land here, after the -Wall. (moy_lua's own O2 pragmas
  # survive only because -Wignored-pragma-optimize is on by DEFAULT rather than
  # via -Wall, so its usermod-level -Wno- is not re-enabled.)
  if ! grep -q 'moybyte usermod pragma suppressions' "${MK}"; then
    sed -i 's|^CFLAGS += -Os -DNDEBUG$|# moybyte usermod pragma suppressions (see web_runner/build.sh)\nCFLAGS += -Wno-unknown-pragmas\n&|' "${MK}"
  fi
  # HEAPU8: how the finished FRAMEBUFFER leaves the VM (moycore stage 4). The
  # worker reads the canvas buffer straight out of the wasm heap by address, so
  # a painted frame costs one memcpy and no Python-side serialisation.
  #
  # It has to be PATCHED IN rather than passed as EXPORTED_RUNTIME_METHODS_EXTRA
  # on the make command line: the port sets that variable itself with `+=`, and
  # a command-line assignment overrides the makefile's entirely -- which silently
  # unexported getValue/setValue/UTF8ToString and broke the VM's own JS wrapper
  # at boot ("Module.getValue is not a function").
  if ! grep -q 'HEAPU8' "${MK}"; then
    sed -i 's|^EXPORTED_RUNTIME_METHODS_EXTRA += ,\\$|&\n\tHEAPU8,\\|' "${MK}"
  fi
  "${PY}" - "${PORT_DIR}/library.js" <<'PYEOF'
import sys
p = sys.argv[1]
src = open(p).read()
bad = '"mp_hal_get_interrupt_char",\n                "number",\n                ["number"],\n                ["null"],'
good = '"mp_hal_get_interrupt_char",\n                "number",\n                [],\n                [],'
if bad in src:
    open(p, "w").write(src.replace(bad, good))
PYEOF
  # Two port lines that assume double floats (the variant's are the boards'
  # singles): the JS proxy's float, widened to the double it stores, and
  # time.time(), which counts whole seconds as an int as every board's does --
  # a REPR_C float cannot hold today's Unix seconds to the minute.
  "${PY}" - "${PORT_DIR}" <<'PYEOF'
import sys
port = sys.argv[1]
for name, old, new in (
    ("proxy_c.c", "*(double *)&out[1] = mp_obj_get_float(obj);",
     "*(double *)&out[1] = mp_obj_get_float_to_d(obj);"),
    ("modtime.c", "// Returns the number of seconds, as a float, since the Epoch.\n"
     "static mp_obj_t mp_time_time_get(void) {\n"
     "    return mp_obj_new_float((mp_float_t)mp_hal_time_ms() / 1000);",
     "// Returns the number of whole seconds since the Epoch.\n"
     "static mp_obj_t mp_time_time_get(void) {\n"
     "    return mp_obj_new_int_from_ull(mp_hal_time_ms() / 1000);"),
):
    p = port + "/" + name
    src = open(p).read()
    if new in src:
        continue
    if src.count(old) != 1:
        sys.exit("!! %s changed shape: the single-float patch did not apply" % name)
    open(p, "w").write(src.replace(old, new))
PYEOF
  # The VM patch every board takes: an equal-length slice store moves no tail.
  "${PY}" "${REPO_ROOT}/tools/patch_slice_store.py" "${MPY_DIR}"
  # The qstr pools are sorted by hash and searched by it, as on every board.
  "${PY}" "${REPO_ROOT}/tools/patch_qstr_hash_order.py" "${MPY_DIR}"
  # A hash map grows at three quarters full, as on every console board.
  "${PY}" "${REPO_ROOT}/tools/patch_map_load.py" "${MPY_DIR}"
  # An attribute deleted lets go of what it held, as on every board.
  "${PY}" "${REPO_ROOT}/tools/patch_attr_del.py" "${MPY_DIR}"
  # A world's actor is a value, as on every console board.
  "${PY}" "${REPO_ROOT}/tools/patch_actor_value.py" "${MPY_DIR}"
  # A block grown in place names its own last block, as on every board.
  "${PY}" "${REPO_ROOT}/tools/patch_gc_last_block.py" "${MPY_DIR}"
  # A deflate code that names nothing ends the stream, as on every board.
  "${PY}" "${REPO_ROOT}/tools/patch_uzlib_codes.py" "${MPY_DIR}"
  # frozen_content.c is written again when the C build's qstrs move, as on
  # every board.
  "${PY}" "${REPO_ROOT}/tools/patch_frozen_qstrs.py" "${MPY_DIR}"
  # The port's float width yields to the variant's (variant/mpconfigvariant.h:
  # the boards' REPR_C singles). Guarded, so a port line that changed shape
  # stops the build here, by name.
  CFG="${PORT_DIR}/mpconfigport.h"
  if ! grep -q 'moybyte: the variant decides' "${CFG}"; then
    sed -i 's|^#define MICROPY_FLOAT_IMPL  *(MICROPY_FLOAT_IMPL_DOUBLE)$|#ifndef MICROPY_FLOAT_IMPL // moybyte: the variant decides\n&\n#endif|' "${CFG}"
    grep -q 'moybyte: the variant decides' "${CFG}" || {
      echo "!! float-width patch did not apply -- mpconfigport.h's MICROPY_FLOAT_IMPL line changed shape" >&2
      exit 1
    }
  fi

  # The moybyte variant (canonical copy lives in variant/, re-staged every build).
  mkdir -p "${PORT_DIR}/variants/moybyte"
  # make does not rebuild an object whose FLAGS changed, and the variant's .mk
  # sets per-file optimisation: a changed one starts the build tree afresh, or
  # the bundle would depend on which objects a machine happened to have.
  if ! cmp -s "${SCRIPT_DIR}/variant/mpconfigvariant.mk" \
              "${PORT_DIR}/variants/moybyte/mpconfigvariant.mk"; then
    rm -rf "${PORT_DIR}/build-moybyte" "${PORT_DIR}/build-moybyte-site"
  fi
  # Every copy into a tree make compiles goes through board_config's mirror,
  # which writes a file only when its bytes changed: an unchanged file keeps
  # its mtime, so an unchanged console compiles nothing.
  for _f in "${SCRIPT_DIR}/variant/"*; do
    "${PY}" "${REPO_ROOT}/tools/board_config.py" mirror "${_f}" \
      "${PORT_DIR}/variants/moybyte/$(basename "${_f}")"
  done

  # moy_lua usermod (#67, third architecture): stage the vendored VM + bridge
  # from the T-Deck native tree (single source of truth) and drop the Makefile
  # fragment in as micropython.mk (the boards use the cmake twin).
  # Assembled afresh in usermods.next, then mirrored into usermods/.
  USERMODS_DIR="${BUILD_DIR}/usermods.next"
  rm -rf "${USERMODS_DIR}"
  mkdir -p "${USERMODS_DIR}"
  cp -r "${REPO_ROOT}/native/moy_lua" \
        "${USERMODS_DIR}/moy_lua"
  cp "${SCRIPT_DIR}/moy_lua_micropython.mk" "${USERMODS_DIR}/moy_lua/micropython.mk"

  # moy_audio usermod (#170, #97): libmoy -- moy-spec's own SPEC.md 8 synth --
  # plus its MicroPython binding, so the runner's audio IS the spec's C
  # implementation rather than a twin of it. Same source of truth as the T-Deck,
  # and unlike moy_lua it ships its OWN micropython.mk, so there is no fragment
  # for this script to supply.
  cp -r "${REPO_ROOT}/native/moy_audio" \
        "${USERMODS_DIR}/moy_audio"

  # moy_gfx usermod (moycore stage 4): the RASTER. The browser stopped being the
  # GPU here -- the wasm draws its own pixels with the SAME kernel the boards
  # run (modmoy_gfx.c + vendored libmoy at MOY_PIXEL_RGB565), and the page just
  # blits the finished framebuffer. Its ESP-IDF halves (async memcpy, membench)
  # are __has_include-guarded and simply compile out here, which is why this
  # needs no wasm fork of the module -- the same source builds for three
  # architectures plus the unix test build.
  #
  # Its stock micropython.mk (the unix twin of micropython.cmake) is used
  # as-is -- no runner-specific fragment, unlike moy_lua. The one clang
  # accommodation it needs is a warning suppression that has to outrank the
  # port's -Wall, so it lives in the Makefile patch above, not here.
  cp -r "${REPO_ROOT}/native/moy_gfx" \
        "${USERMODS_DIR}/moy_gfx"

  # moycore usermod (stage 2/3): the cart's WHOLE frame in C. The browser was
  # the last tier still running the trampoline registry -- ~40 Python closures
  # installed as Lua globals, several hundred upcalls a frame -- while both
  # boards and the host had moved to one upcall per frame. That is the drift
  # this project exists to prevent: celeste in a browser and celeste on a P4
  # would have been two different engines implementing the same spec.
  #
  # It ships its own micropython.mk (Makefile fragment) and needs no wasm
  # variant of it: the fragment compiles only the binding (modmoycore.c and the
  # files beside it) + libmoy's Lua binding, and reaches its two SIBLINGS by relative path for the rest -- the
  # raster from moy_gfx's vendored libmoy, the VM from moy_lua's vendored Lua
  # 5.4. Both are staged directly above, so the sibling layout the boards get
  # from ext_mod/ holds here too. The board allocator it prefers is
  # __has_include-guarded on esp_heap_caps.h and compiles down to realloc.
  cp -r "${REPO_ROOT}/native/moycore" \
        "${USERMODS_DIR}/moycore"

  # moy_png usermod: the cover reader (SPEC.md 3.6), the C the boards decode a
  # cart's cover.png with, so the browser's shelf draws the same pixels from the
  # same code. Pure C with its own micropython.mk, like moy_audio.
  cp -r "${REPO_ROOT}/native/moy_png" \
        "${USERMODS_DIR}/moy_png"

  # moy_index usermod: the store's native index. Its fragment compiles it unless
  # MOY_INDEX_IMPL=py (tools/native_check.py's header), and board_config's
  # stage below then leaves runtime/carts/moy_index.py out.
  cp -r "${REPO_ROOT}/native/moy_index" \
        "${USERMODS_DIR}/moy_index"

  # moy_store usermod: the store's volume seam and crash-safe write, native;
  # its volume here is POSIX on the worker's MEMFS, the tree VfsPosix shows.
  cp -r "${REPO_ROOT}/native/moy_store" \
        "${USERMODS_DIR}/moy_store"

  # moy_spine usermod: the kernel's spine, native here as on every image, and
  # the handle table moy_index shares (so it stages beside it).
  cp -r "${REPO_ROOT}/native/moy_spine" \
        "${USERMODS_DIR}/moy_spine"

  # Sprint 3's kernel modules (docs/history/kernel_survival_2026-10.md section 2): the
  # glass, input, the links and the kernel's frame (moy_kernel's portable
  # half: the module `moy_loop`, whose driver tier the worker's frame steps),
  # sprint 4's Player (the module `moy_play`), sprint 5's app ABI
  # (`moy_app`) and sprint 6's toolkit (`moy_ui`).
  # moy_sh: the Terminal's face on every build; its micropython.mk takes the
  # shell itself only for the site's (MOY_WEB_SHELL=1, --site), and a face
  # of the serving board's shell otherwise (moy_sh_link.h).
  # moy_media: the media service, the boards' decoder, pulled by the page's
  # mix; a URL's bytes are the page's fetch, fed by the face.
  # moy_uitree: the UI engine every console page draws through, as on every
  # console board (its fragment opens moycore's Lua face too); a compiled
  # app's pages reach it through moy_app's rows.
  # moy_world: the 2D event world a game opts into, as on every console.
  for m in moy_glass moy_input moy_net moy_kernel moy_play moy_app moy_ui moy_uitree moy_world moy_sh moy_media; do
    cp -r "${REPO_ROOT}/native/${m}" "${USERMODS_DIR}/${m}"
  done

  # moy_wasm_web usermod: the browser's compiled-cart ENGINE -- the session
  # surface the boards' WAMR engine implements, over the page's own
  # WebAssembly engine (the cart is a sibling module the worker instantiates;
  # worker.js holds its adapters). Its fragment defines MOY_WASM_JS, which is
  # what compiles moycore's libmoy/moy_wasm.c and its compiled-cart half for
  # it. moycore includes the session header, which lives with the boards'
  # engine (native/moy_wasm, never staged here: no WAMR rides the browser),
  # so the one header is copied in beside this engine. So is the WASI
  # adapter (moy_wasi.c, its header and its moybyte.os rows), which the
  # fragment compiles for the site's build only, whose console runs the shell
  # and its WASI commands (moy_wasm_web/README.md, "A WASI command here").
  cp -r "${REPO_ROOT}/native/moy_wasm_web" \
        "${USERMODS_DIR}/moy_wasm_web"
  for f in moy_wasm_session.h moy_wasi.c moy_wasi.h moy_wasi_os_rows.h; do
    cp "${REPO_ROOT}/native/moy_wasm/${f}" "${USERMODS_DIR}/moy_wasm_web/${f}"
  done

  "${PY}" "${REPO_ROOT}/tools/board_config.py" mirror "${USERMODS_DIR}" \
    "${BUILD_DIR}/usermods"
  rm -rf "${USERMODS_DIR}"
  USERMODS_DIR="${BUILD_DIR}/usermods"

fi

# ---------------------------------------------------------------------------
# 2. Stage the shared console modules (canonical sources: runtime/), the same
#    copy-don't-import pattern both boards use. Denylist = host-only files.
#    wm_windowed.py IS staged, unlike on the S3: its only import is `time` (the
#    P4 freezes it too), so the browser can present BOTH tiers -- the handheld
#    320x240 and the windowed desktop (#73/#105).
# ---------------------------------------------------------------------------
echo "== staging runtime/ modules"
rm -rf "${STAGE_DIR}"
mkdir -p "${STAGE_DIR}/modules"
# WHAT crosses and WHY is declared in board.toml (#161 -- the last hand-rolled
# staging list to convert; the boards went in Phase 3). The stager applies the
# denylist over runtime/, the font.py -> moy_font.py rename, and the device/
# allowlist (moycore_glue / device_canvas / device_util), into
# .build/stage/modules per the file's `dest`. tests/test_staging_closure.py
# derives the web frozen set from that declaration, same as the boards'.
"${PY}" "${REPO_ROOT}/tools/board_config.py" stage "${SCRIPT_DIR}"
# The runner's own AUTHORED modules -- the analogue of a board's tracked
# modules/ files, copied BY NAME because the stage dir is rebuilt from scratch.
#
# COPIED BY NAME IS THE HAZARD, and it bit: `update_link.py` was written, tested
# and imported and never added to this list, so `web_boot.update_enable` raised
# ImportError on every build for as long as the feature existed. It catches and
# prints, into a WORKER console nobody reads, and the page went on reporting an
# updater because that message was sent off the back of the board's PROBE
# answering rather than off the console actually binding one. A headless Zero
# therefore had no update row at all. tests/test_staging_closure.py now derives
# this list rather than trusting it.
for _mod in web_boot web_canvas gpio_link update_link carts_link media_link page_link wifi_link offline_link backup_link trash_link web_p8 web_vfs; do
  cp "${SCRIPT_DIR}/${_mod}.py" "${STAGE_DIR}/modules/${_mod}.py"
done

# The PICO-8 importer (#194) -- the ONE thing this build stages out of `tools/`,
# which board_config's stager knows nothing about (it maps runtime/ and device/).
# All three files cross UNCHANGED and that is the whole point:
#
#   p8_import.py    moy-spec's ASSET converter, VENDORED and hash-pinned
#                   (tests/test_p8_import_vendor.py). Editing it here -- or
#                   forking a browser variant of it, in Python or in
#                   JavaScript -- is the failure vendoring exists to prevent: it
#                   happened once, and every cart this repo imported came out
#                   two octaves flat for ten days behind a green `make test`. So
#                   the browser runs the SAME bytes the desktop does, in this VM.
#   p8_lua_port.py  moy-spec's LUA PORTER, vendored beside it: the cart's own
#                   code under a generated PICO-8 shim, plus the `.moy` folder
#                   itself. This is what makes a dropped cart RUN rather than
#                   arrive as a porting exercise (owner call, 2026-08-29). It is
#                   upstream because SPEC.md is what the shim is written
#                   against, verb for verb.
#   p8_writer.py    ours: the input guards a frozen opt=3 build needs, the
#                   `os.path.basename` shim, and the compatibility report --
#                   shared with tools/import_p8.py (the CLI) for the same
#                   reason, one level down.
#
# Copied rather than symlinked because the freeze takes a DIRECTORY and a
# dangling link in it is a build that fails at the last step.
cp "${REPO_ROOT}/tools/p8_import.py" "${STAGE_DIR}/modules/p8_import.py"
cp "${REPO_ROOT}/tools/p8_lua_port.py" "${STAGE_DIR}/modules/p8_lua_port.py"
cp "${REPO_ROOT}/tools/p8_writer.py" "${STAGE_DIR}/modules/p8_writer.py"

# `zlib.decompress` over the built-in `deflate`: MicroPython dropped the zlib
# module in v1.21 and the converter inflates a .p8.png's IDAT with it. Staged
# from shims/ under the plain name -- see that file's header for why it may not
# simply sit beside the other authored modules.
cp "${SCRIPT_DIR}/shims/zlib.py" "${STAGE_DIR}/modules/zlib.py"


# fonts_data.py: the font set the console's themes draw in (tools/make_font.py,
# native/moy_ui/fonts/), the module every console board freezes too. The
# board.toml's `font_tier` picks the faces (the handheld's: the browser lays out
# on the handheld's metrics in both arrangements). It freezes into the wasm the
# way a board's freezes into its image, so the font bytes ride the baked,
# compressed micropython.wasm and no page fetch carries them.
"${PY}" "${REPO_ROOT}/tools/make_font.py" module "${SCRIPT_DIR}" "${STAGE_DIR}/modules/fonts_data.py"

# handbook_data.py: the Handbook's pages (tools/handbook_build.py), generated
# from docs/api_reference.md and docs/handbook/ as every console board's are.
"${PY}" "${REPO_ROOT}/tools/handbook_build.py" module "${STAGE_DIR}/modules/handbook_data.py" --board web

# uitree_pages.py: the console's pages compiled ahead of time for the C engine
# (tools/uitree_compile.py --staged, the step every console board's build
# takes, moybyte_stage_uitree_pages). The browser shows the desk as well as the
# handheld, so it keeps the pages only a desk opens. It keeps each blob bare
# (--bare): the wasm is served gzipped whole, which compresses the blobs
# together smaller than each packed alone, and its size is the add-on's. A
# host that cannot make the compiler's library leaves the file out (every
# page then builds in the browser), except under CI, where that is a failure.
UITREE_ARGS=(--staged "${STAGE_DIR}/modules" --bare)
if [ -n "${CI:-}" ] || [ "${MOYBYTE_REQUIRE_UITREE_PAGES:-0}" = "1" ]; then
  UITREE_ARGS+=(--require)
fi
UITREE_RC=0
"${PY}" "${REPO_ROOT}/tools/uitree_compile.py" "${UITREE_ARGS[@]}" || UITREE_RC=$?
if [ "${UITREE_RC}" -ne 0 ] && { [ "${UITREE_RC}" -ne 3 ] || [ "${#UITREE_ARGS[@]}" -gt 3 ]; }; then
  exit 1
fi

# uitree_lua.py: the UI tree API's Lua layer (tools/uitree_lua_freeze.py, the
# step every console board's build takes, moybyte_stage_uitree_lua), which a
# Lua app that declares `moybyte.uitree` runs ahead of its own scripts. The
# browser's keeps it as text (--text): the gzip the wasm is served in
# compresses it smaller than a board's small deflate window does.
"${PY}" "${REPO_ROOT}/tools/uitree_lua_freeze.py" "${STAGE_DIR}/modules" --text

# release_keys.py: the release's public signing keys (device/moy_ota.py's
# OTA_PUBLIC_KEYS, the ones every board trusts), baked in so the site's player
# checks the signature of the release index it lists official carts from
# (web_boot sets them as cart_index.INDEX_KEYS).
"${PY}" "${REPO_ROOT}/tools/ota_sign.py" keys-module "${STAGE_DIR}/modules/release_keys.py"

# ---------------------------------------------------------------------------
# 3. The cart bundle: the runner's shelf roster packed as one JSON
#    {"<cart>.moy/<relpath>": text}, and {"b": base64} for a cart's cover.png
#    (moy_sync.BINARY_FILES, the one binary file that crosses); thumbs/ (a
#    regenerable binary cache) is skipped.
# ---------------------------------------------------------------------------
echo "== packing carts"
# The roster is DATA now (the UI refactor's Phase 5, 2026-08-19): every cart
# ships everywhere unless its own manifest.json says otherwise, so this build
# asks tools/gen_device_carts.py which folders declare a "web" target instead
# of carrying a hand-written list that nothing compared against system_carts/.
# (The WALLPAPER carts ride along even though they never appear on the
# run-grid: they are the Appearance app's CARTS catalog, owner report
# 2026-07-31. Excluded here are the test fixtures, each by `"fixture": true` in
# its OWN manifest, the official carts no store is seeded with, each by
# `"seed": false`, and any cart whose `"targets"` line leaves out "web".)
ROSTER="${MOYBYTE_WEB_CARTS:-$("${PY}" "${REPO_ROOT}/tools/gen_device_carts.py" --roster web)}"
"${PY}" - "${REPO_ROOT}/system_carts" "${STAGE_DIR}/carts.json" ${ROSTER} <<'PYEOF'
import base64, json, os, sys
root, out = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.environ["REPO_ROOT"])
from runtime.moy_sync_watch import is_binary
bundle = {}
n = 0
for cart in sys.argv[3:]:
    # A bare name resolves under system_carts/; anything with a separator is a
    # path.
    src = cart if os.sep in cart else os.path.join(root, cart)
    name = os.path.basename(src.rstrip("/"))
    if not os.path.isdir(src):
        print("  !! missing cart:", cart)
        continue
    n += 1
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in ("thumbs", "__pycache__")]
        for fn in sorted(filenames):
            p = os.path.join(dirpath, fn)
            rel = name + "/" + os.path.relpath(p, src).replace(os.sep, "/")
            if is_binary(rel):
                with open(p, "rb") as f:
                    bundle[rel] = {"b": base64.b64encode(f.read()).decode("ascii")}
                continue
            try:
                bundle[rel] = open(p, encoding="utf-8").read()
            except UnicodeDecodeError:
                print("  !! skipping binary file:", rel)
json.dump(bundle, open(out, "w"))
print("  %d files, %d carts" % (len(bundle), n))
PYEOF

# modules.json: one fetch for the whole staged module tree (bring-up loads the
# console from VFS; the frozen-manifest ship build is a later phase).
"${PY}" - "${STAGE_DIR}/modules" "${STAGE_DIR}/modules.json" <<'PYEOF'
import json, os, sys
d, out = sys.argv[1], sys.argv[2]
mods = {fn: open(os.path.join(d, fn), encoding="utf-8").read()
        for fn in sorted(os.listdir(d)) if fn.endswith(".py")}
json.dump(mods, open(out, "w"))
print("  %d modules, %.1f KB" % (len(mods), sum(len(v) for v in mods.values()) / 1024))
PYEOF

# ---------------------------------------------------------------------------
# 4. The driver page: page_core.html (present + input + audio + the start),
#    boot_anim.js (the start's boot animation), chime.js (its chime, the
#    image's bytes written in by tools/gen_chime.py --page) + page_tail.js
#    (the worker transport + the module-script loader) -- plain files in this
#    directory.
# ---------------------------------------------------------------------------
echo "== generating index.html"
# @MOY_BUILD@ becomes worker.js's CONTENT HASH, which the page appends to the
# worker url. Browsers cache worker scripts hard enough that a hard reload of
# the document keeps an old one, and the tier/boot logic lives in that file --
# measured the slow way, with a board serving a correct console to a browser
# running the previous worker. Content-addressed so the url changes when, and
# only when, the worker does.
# Both worker files feed the hash: worker.js IMPORTS moy_store.mjs, so a change
# confined to the store would otherwise leave the worker url identical and let a
# browser pair a new worker with a cached store module.
MOY_BUILD="$(cat "${SCRIPT_DIR}/worker.js" "${SCRIPT_DIR}/moy_store.mjs" \
  | sha1sum | cut -c1-12)"
"${PY}" "${REPO_ROOT}/tools/gen_chime.py" --page "${SCRIPT_DIR}/chime.js" > "${STAGE_DIR}/chime.js"
cat "${SCRIPT_DIR}/page_core.html" "${SCRIPT_DIR}/boot_anim.js" "${STAGE_DIR}/chime.js" \
    "${SCRIPT_DIR}/page_tail.js" \
  | sed "s/@MOY_BUILD@/${MOY_BUILD}/" > "${STAGE_DIR}/index.html"

# ---------------------------------------------------------------------------
# 5. The FROZEN build (skipped with --stage-only): freeze the staged console
#    into the wasm as bytecode -- the T-Deck manifest pattern (opt=3), pointed
#    at the stage dir via a generated manifest. This is why staging runs first.
# ---------------------------------------------------------------------------
if [ "${STAGE_ONLY}" = "0" ]; then
  # The stage dir is rebuilt from scratch above; the freeze reads its mirror,
  # where an unchanged module keeps its mtime and its .mpy.
  FROZEN_DIR="${BUILD_DIR}/frozen"
  "${PY}" "${REPO_ROOT}/tools/board_config.py" mirror "${STAGE_DIR}/modules" \
    "${FROZEN_DIR}" --ignore __pycache__ --ignore '*.pyc'
  # The modules are named in byte order: a bare freeze(dir) walks in the
  # filesystem's order, which differs between machines.
  cat > "${BUILD_DIR}/frozen_manifest.py" <<EOF
# GENERATED by web_runner/build.sh -- freezes the staged console (see stage/).
freeze("${FROZEN_DIR}", (
$( (cd "${FROZEN_DIR}" && find . -type f \( -name '*.py' -o -name '*.mpy' \)) \
    | LC_ALL=C sort | sed 's|^\./\(.*\)$|    "\1",|')
), opt=3)
EOF
  echo "== building MicroPython webassembly (moybyte variant + moy_lua/moy_audio/moy_gfx/moycore/moy_png/moy_uitree/moy_wasm_web, frozen console)"
  # shellcheck disable=SC1091
  source "${EMSDK_DIR}/emsdk_env.sh" >/dev/null 2>&1
  make -C "${MPY_DIR}/mpy-cross" -j"$(nproc)" >/dev/null
  # MicroPython keeps a source's generated qstr and module entries until that
  # source is preprocessed again, so a build that drops a usermod source
  # (MOY_INDEX_IMPL back to py) would link a module table naming code it no
  # longer has. A changed hook starts the generated headers afresh.
  INDEX_STAMP="${PORT_DIR}/${WASM_BUILD}/moy_index_impl"
  INDEX_HOOK="${MOY_INDEX_IMPL:-c}"
  if [ "$(cat "${INDEX_STAMP}" 2>/dev/null || echo py)" != "${INDEX_HOOK}" ]; then
    rm -rf "${PORT_DIR}/${WASM_BUILD}/genhdr"
  fi
  # makemanifest rebuilds what is NEWER, so it misses a module deleted from
  # the console, a new freeze option and a new mpy-cross: the manifest, the
  # frozen set (names and bytes) and the compiler are the keys, the same
  # guard as the boards' (moybyte_frozen_guard in the ESP32 build library).
  FROZEN_OUT="${PORT_DIR}/${WASM_BUILD}"
  FROZEN_TOOL="$( { cat "${BUILD_DIR}/frozen_manifest.py"
                    md5sum < "${MPY_DIR}/mpy-cross/build/mpy-cross"; } | md5sum | cut -d' ' -f1)"
  FROZEN_SET="$(cd "${FROZEN_DIR}" && find . -type f -name '*.py' -exec md5sum {} + | sort | md5sum | cut -d' ' -f1)"
  mkdir -p "${FROZEN_OUT}"
  if [ "$(cat "${FROZEN_OUT}/.moybyte-frozen-tool" 2>/dev/null)" != "${FROZEN_TOOL}" ]; then
    rm -rf "${FROZEN_OUT}/frozen_mpy" "${FROZEN_OUT}/frozen_content.c"
  elif [ "$(cat "${FROZEN_OUT}/.moybyte-frozen-set" 2>/dev/null)" != "${FROZEN_SET}" ]; then
    rm -f "${FROZEN_OUT}/frozen_content.c"
  fi
  echo "${FROZEN_TOOL}" > "${FROZEN_OUT}/.moybyte-frozen-tool"
  echo "${FROZEN_SET}" > "${FROZEN_OUT}/.moybyte-frozen-set"
  # A module set that shrank leaves make's link output newer than every
  # object it still names, so the link would keep what the set dropped: a
  # changed set (the usermods' make fragments, which name every source)
  # starts the tree afresh.
  MODSET="$(cat "${USERMODS_DIR}"/*/micropython.mk | md5sum | cut -d' ' -f1)"
  if [ "$(cat "${FROZEN_OUT}/.moybyte-modset" 2>/dev/null)" != "${MODSET}" ]; then
    rm -rf "${FROZEN_OUT}"
    mkdir -p "${FROZEN_OUT}"
    echo "${FROZEN_TOOL}" > "${FROZEN_OUT}/.moybyte-frozen-tool"
    echo "${FROZEN_SET}" > "${FROZEN_OUT}/.moybyte-frozen-set"
  fi
  echo "${MODSET}" > "${FROZEN_OUT}/.moybyte-modset"
  # (the freezer says what it refuses on stdout, so a failure shows its end)
  make -C "${PORT_DIR}" VARIANT=moybyte BUILD="${WASM_BUILD}" MOY_WEB_SHELL="${SITE}" \
    USER_C_MODULES="${USERMODS_DIR}" \
    FROZEN_MANIFEST="${BUILD_DIR}/frozen_manifest.py" -j"$(nproc)" > "${BUILD_DIR}/make.log" \
    || { tail -n 40 "${BUILD_DIR}/make.log" >&2; exit 1; }
  echo "${INDEX_HOOK}" > "${INDEX_STAMP}"
fi

# ---------------------------------------------------------------------------
# 6. Assemble dist/ (static -- host anywhere; python -m http.server works).
#    modules.json ships ONLY from --stage-only (the dev VFS override); a full
#    frozen build removes it so the page runs the frozen console.
# ---------------------------------------------------------------------------
mkdir -p "${DIST_DIR}"
cp "${STAGE_DIR}/carts.json" "${STAGE_DIR}/index.html" "${DIST_DIR}/"
# worker.js is a SEPARATE file, not inlined: a module Worker needs its own URL.
# It owns the VM + the frame loop; the page only replays (#176 smoothness).
# ...and its import of moy_store.mjs (the browser-local store + the .moy zip,
# #193) carries the same cache buster, because a static import specifier is a
# url a browser caches as hard as the worker's own.
sed "s|\"./moy_store.mjs\"|\"./moy_store.mjs?v=${MOY_BUILD}\"|" \
  "${SCRIPT_DIR}/worker.js" > "${DIST_DIR}/worker.js"
cp "${SCRIPT_DIR}/moy_store.mjs" "${DIST_DIR}/"
# The home-screen app's manifest and icons (tools/web_app.py), which the
# page's head names: an iPhone's full screen is the page saved to its Home
# Screen.
"${PY}" "${REPO_ROOT}/tools/web_app.py" "${DIST_DIR}"
# The two worker modules ship WITHOUT THEIR COMMENTS. They ride every board
# image, and the prose in them is most of their bytes (worker.js gzips to
# under half without it): the source is where it is read. emsdk's own terser
# re-prints them with comments=false and no indentation, and nothing else -- no
# compression, no renaming, still one statement a line -- so the code that runs
# is the code in the tree, and a stack trace still names its function and line.
# tests/test_web_worker_protocol.py holds dist/ to that.
JS_NODE="$(ls -d "${EMSDK_DIR}"/node/*/bin 2>/dev/null | head -1)/node"
[ -x "${JS_NODE}" ] || JS_NODE="$(command -v node || true)"
TERSER="${EMSDK_DIR}/upstream/emscripten/node_modules/terser/bin/terser"
if [ -z "${JS_NODE}" ] || [ ! -f "${TERSER}" ]; then
  echo "build.sh: no terser under ${EMSDK_DIR} (or no node) to strip the worker's comments" >&2
  exit 1
fi
for f in worker.js moy_store.mjs; do
  "${JS_NODE}" "${TERSER}" "${DIST_DIR}/${f}" --module \
    --format comments=false,beautify=true,indent_level=0 -o "${DIST_DIR}/${f}.tmp"
  mv "${DIST_DIR}/${f}.tmp" "${DIST_DIR}/${f}"
done
# The page ships without its comments for the same reason (they were half its
# gzipped bytes): its one script through the same terser, and the comments of
# its markup and stylesheet dropped. site/build.py's CHANNEL_LINE survives
# the re-print, which tests/test_site_channel.py holds.
"${PY}" - "${DIST_DIR}/index.html" "${JS_NODE}" "${TERSER}" <<'EOF'
import re, subprocess, sys
page, node, terser = sys.argv[1:4]
html = open(page, encoding="utf-8").read()
if html.count("<script>") != 1 or html.count("</script>") != 1:
    sys.exit("build.sh: index.html must carry exactly one <script> to strip")
a, b = html.index("<script>") + len("<script>"), html.index("</script>")
head = re.sub(r"/\*.*?\*/", "", re.sub(r"<!--.*?-->\n?", "", html[:a], flags=re.S), flags=re.S)
js = subprocess.run([node, terser, "--format", "comments=false,beautify=true,indent_level=0"],
                    input=html[a:b], capture_output=True, text=True, check=True).stdout
with open(page, "w", encoding="utf-8") as f:
    f.write(head + "\n" + js + html[b:])
EOF
if [ "${STAGE_ONLY}" = "1" ]; then
  cp "${STAGE_DIR}/modules.json" "${DIST_DIR}/"
else
  # The VM's loader ships without comments too: the port appends its api.js,
  # objpyproxy.js and proxy_js.js to emcc's glue as they are in the tree,
  # licence headers and prose included (MicroPython's licence is the console's
  # About screen's, runtime/system/licences.py). The same re-print, unindented like
  # the glue it follows; nothing is compressed or renamed.
  "${JS_NODE}" "${TERSER}" "${PORT_DIR}/${WASM_BUILD}/micropython.mjs" --module \
    --format comments=false -o "${DIST_DIR}/micropython.mjs"
  cp "${PORT_DIR}/${WASM_BUILD}/micropython.wasm" "${DIST_DIR}/"
  # The start's bar counts the wasm's bytes against its size, which a host
  # that compresses it does not send (page_core.html's THE START).
  sed -i "s/@MOY_WASM_BYTES@/$(stat -c %s "${DIST_DIR}/micropython.wasm")/" "${DIST_DIR}/index.html"
  rm -f "${DIST_DIR}/modules.json"
fi
# A PRE-GZIPPED copy beside each asset, for the BOARDS. They serve `<name>.gz`
# with `Content-Encoding: gzip` and never compress anything themselves, so the
# wire cost halves (1,155,953 B -> ~572,747 B) and the browser does the
# inflating. Both copies ship: a plain static host (moybyte.com, serve.py) sets
# no Content-Encoding, and a browser handed gzip bytes without that header sees
# garbage -- so raw has to stay the default and .gz has to be opt-in by a server
# that knows to advertise it.
# tools/zopfli_gz.py compresses with zopfli: standard gzip, a few percent
# smaller than `gzip -9` (every byte is image headroom), no mtime or name in the
# header, so an unchanged asset produces a byte-identical .gz and the push tool's
# per-file compare stays meaningful. It fails when the `zopfli` package is
# missing (pyproject.toml's dev extra), and does NOT fall back to gzip.
GZ_FILES=()
for f in index.html worker.js moy_store.mjs micropython.mjs micropython.wasm \
         manifest.webmanifest icon-180.png icon-192.png icon-512.png; do
  if [ -f "${DIST_DIR}/${f}" ]; then GZ_FILES+=("${DIST_DIR}/${f}"); fi
done
"${PY}" "${REPO_ROOT}/tools/zopfli_gz.py" --cache "${BUILD_DIR}/gz" "${GZ_FILES[@]}"
echo "== dist/ ready:"
ls -la "${DIST_DIR}"
