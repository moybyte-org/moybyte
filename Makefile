VENV ?= .venv
SYSTEM_PYTHON ?= python3
PYTHON ?= $(VENV)/bin/python
MONITOR_SECONDS ?= 12
LOG ?= /tmp/moybyte_lilygo_serial.log
IDF_PYTHON ?= $(HOME)/.espressif/python_env/idf5.5_py3.10_env/bin/python
MPY_FW_DIR ?= firmware/lilygo_t_deck_plus_mainline
MPY_BUILD_DIR ?= $(MPY_FW_DIR)/.build/micropython/ports/esp32/build-MOYBYTE_TDECK
MPY_APP_BIN ?= dist/tdeck_mainline/moybyte_tdeck_app.bin
MPY_FULL_BIN ?= dist/tdeck_mainline/moybyte_tdeck.bin
# OTA (#53): the bootable app partition is ota_0. With the dual-OTA table it sits at
# 0x20000 (otadata shifted it up from the legacy 0x10000). The app-only cable flash
# below writes here AND clears otadata (MPY_OTADATA_OFFSET) so the bootloader boots the
# slot we just wrote -- not a stale ota_1 left by a prior SD/OTA update. Override for a
# non-OTA single-factory build: make ... MPY_APP_OFFSET=0x10000 MPY_OTADATA_OFFSET=
MPY_APP_OFFSET ?= 0x20000
# OTA boot selector (otadata) region, erased by the cable flash so the bootloader falls
# back to ota_0 (no factory partition). Empty -> skip the erase (non-OTA factory build).
MPY_OTADATA_OFFSET ?= 0x1d000
MPY_OTADATA_SIZE ?= 0x2000

MPY_FLASH_MODE ?= dio

# OTA online update (#53 Phase 3): host a manifest + .bin for Settings -> UPDATE ONLINE.
OTA_PORT ?= 8000
# Two-channel publish (#53): stage artifacts under OTA_ROOT/<channel>/ and serve that
# dir (the systemd host, tools/moybyte-ota.service) so the device pulls stable or beta.
OTA_ROOT ?= $(HOME)/.moybyte-ota

.PHONY: board-modules check-venv device-port firmware-build-guition-s3 firmware-build-guition-p4 firmware-flash-guition-p4 firmware-monitor-guition-p4 firmware-build-elecrow-p4 firmware-flash-elecrow-p4 firmware-monitor-elecrow-p4 firmware-build-zero firmware-build-c3-zero firmware-flash-c3-zero firmware-monitor-c3-zero firmware-build-cores3 firmware-flash-cores3 firmware-monitor-cores3 firmware-build-lilygo-micropython firmware-build-p4 firmware-build-tdeck-mainline firmware-flash-lilygo-micropython firmware-flash-lilygo-micropython-full firmware-flash-lilygo-micropython-full-erase firmware-flash-lilygo-micropython-no-reset firmware-flash-guition-s3 firmware-flash-p4 firmware-flash-tdeck-mainline firmware-flash-zero firmware-monitor-guition-s3 firmware-monitor-lilygo-micropython firmware-monitor-zero firmware-monitor-p4 firmware-monitor-tdeck-mainline firmware-run-lilygo-micropython ota-host ota-keygen lua-keygen bench-key ota-manifest ota-publish-stable ota-publish-unstable ota-serve ota-serve-install hooks preflight preflight-quick preflight-web publish-beta release release-notes setup readme-shots site site-firmware site-tiles sync-issues test vendor-jet vendor-jet-carts vendor-libmoy vendor-dash vendor-dropbear vendor-elf-loader vendor-mbedtls vendor-monocypher vendor-p8-import vendor-wamr vendor-advisories

# A PLAIN venv on purpose. Two flags used to live here and both hid bugs on every
# machine but the maintainer's:
#   --system-site-packages   leaked the host's pygame/wheel in, so missing deps only
#                            showed up on a clean machine.
#   --no-build-isolation     forbade pip from fetching a build backend, so the stock
#                            venv setuptools (59.6 on 3.10, absent on 3.12+) failed
#                            with "invalid command 'bdist_wheel'".
# `sim` is installed too: tools/simulate_desktop.py (the first thing a new dev runs)
# needs pygame. Lua needs no extra: the host builds the boards' own vendored
# Lua 5.4 + libmoy binding on demand (runtime/host/lua_binding.py -- the lupa extra
# was deleted 2026-08-14), so a C compiler is the requirement, same as host audio.
setup: hooks
	$(SYSTEM_PYTHON) -m venv $(VENV)
# A venv seeded by an older distro python can carry setuptools < 64, which has
# no PEP 660 editable hook -- and there is no setup.py to fall back to since the
# .moyproj SDK went. Upgrade first, then install.
	$(PYTHON) -m pip install -q --upgrade pip setuptools
	$(PYTHON) -m pip install -e '.[dev,sim]'
# THE HOST NEEDS A C COMPILER. Not for a nicety -- for the console. The host
# draws on the same libmoy raster both boards run, ctypes-loaded from a .so this
# builds (runtime/host/gfx_binding.py); the pure-Python raster that used to stand
# behind it was deleted with runtime/canvas.py. So say it HERE, where the person
# who can act on it is still watching, instead of letting them find out at the
# first draw via `AttributeError: 'NoneType' object has no attribute 'mg_fill'`.
# Non-fatal on purpose: the venv and the deps are installed and useful either
# way, and firmware work needs the ESP-IDF toolchain rather than this one.
	@$(PYTHON) -m runtime.native_build || { \
	  echo ""; \
	  echo "  ^^ make setup FINISHED, but the host console will not run until"; \
	  echo "     a C compiler is installed. Re-run 'make setup' after that."; \
	  echo ""; }
# Host audio binding (#97 stage 0): compile the kernel's audio and vendored
# libmoy into the cached .so the sim's `moy_audio` loads. Never fails setup -- with no C compiler it
# prints a note and the host runs silent (which, since the check above, is the
# smaller half of what a missing compiler costs).
	$(PYTHON) -m runtime.audio_binding
# CMake builds the boards' WebAssembly engine for the host (runtime/host/
# wasm_binding.py) on the first compiled cart; without it the host has no
# compiled carts, and the suite's tests that play one fail. Said here, as above.
	@command -v cmake >/dev/null 2>&1 || { \
	  echo ""; \
	  echo "  ^^ no cmake: compiled (wasm) carts will not run on the host, and"; \
	  echo "     'make test' fails the tests that play one. Install cmake."; \
	  echo ""; }

# The repository's git hooks (tools/githooks/): a push of dev or master
# carries a commit a green preflight stamped (tools/preflight_stamp.py), an
# agent pushes any other branch to origin through tools/ship.py, and a
# branch checked out in one worktree moves only from that worktree. The path
# is relative, so each worktree runs its own tree's hooks. tools/worktree.py
# new installs them too.
hooks:
	git config core.hooksPath tools/githooks

# Without this, every venv-backed target below dies with a bare
# "/bin/sh: .venv/bin/python: No such file or directory".
check-venv:
	@test -x $(PYTHON) || { echo "no venv at $(VENV)/ -- run: make setup"; exit 1; }

VENV_TARGETS := test preflight preflight-quick preflight-web board-modules \
                readme-shots site-tiles sync-issues release release-notes publish-beta ota-keygen lua-keygen bench-key \
                ota-manifest ota-serve ota-publish-unstable \
                ota-publish-stable ota-host ota-serve-install firmware-flash-p4 \
                firmware-monitor-p4 firmware-flash-guition-s3 firmware-monitor-guition-s3 \
                firmware-flash-guition-p4 firmware-monitor-guition-p4 \
                firmware-flash-elecrow-p4 firmware-monitor-elecrow-p4 \
                firmware-flash-zero firmware-monitor-zero \
                firmware-flash-c3-zero firmware-monitor-c3-zero
$(VENV_TARGETS): check-venv

# Flashing/monitoring needs a board on a serial port, and the T-Deck images need the
# ESP-IDF 5.5 toolchain. Both are legitimately environment-dependent -- say which
# piece is missing instead of failing with a bare `test` or "No such file".
REQUIRE_PORT = @test -n "$(PORT)" || { echo "PORT is not set -- e.g. make $@ PORT=/dev/ttyACM0 (try: make device-port)"; exit 1; }
REQUIRE_IDF = @test -x $(IDF_PYTHON) || { echo "no ESP-IDF python at $(IDF_PYTHON) -- install the ESP-IDF 5.5 toolchain (see $(MPY_FW_DIR)/README.md) or pass IDF_PYTHON=..."; exit 1; }
# esptool/pyserial are the `device` extra: `make setup` does not install them
# because flashing needs hardware. The P4 targets run them from the project venv.
REQUIRE_ESPTOOL = @$(PYTHON) -c "import esptool" >/dev/null 2>&1 || { echo "esptool is not installed -- run: $(PYTHON) -m pip install -e '.[device]'"; exit 1; }
REQUIRE_PYSERIAL = @$(PYTHON) -c "import serial" >/dev/null 2>&1 || { echo "pyserial is not installed -- run: $(PYTHON) -m pip install -e '.[device]'"; exit 1; }

# The suite is ~2000 host tests with no shared mutable state, so it parallelizes
# cleanly: 3m25s -> ~42s on 12 cores, same pass/fail set. `-n auto` scales to the
# machine (CI included). Serial fallback: make test JOBS=0
#
# The two env vars are not belt-and-braces; they fix different things.
#
# `env -u PYTHONPATH` is the ROOT cause. `make setup` builds a hermetic venv (no
# --system-site-packages), but a venv only isolates site-packages -- it cannot
# undo PYTHONPATH, which Python injects into sys.path REGARDLESS, and ahead of
# the venv's own packages. A sourced ROS setup.bash exports /opt/ros/..., so on
# this machine sys.path[1:3] was ROS and `import launch_testing` resolved outside
# the venv. That is a general shadowing hazard (any ROS package outranks the same
# name in .venv), not just a pytest one; the tests are simply where it surfaced.
#
# PYTEST_DISABLE_PLUGIN_AUTOLOAD is then a SPEED lever, not a correctness one:
# pytest otherwise imports every plugin it can find via entry points, in each of
# the N workers. Measured with PYTHONPATH already cleared: 75s autoloading vs 42s
# without. We use no pytest plugin except xdist, which -p loads explicitly.
#
# (pyproject's addopts additionally blocks the two ROS plugins by name. That is
# for a BARE `pytest tests/foo.py`, which gets neither of these env vars.)
JOBS ?= auto
PYTEST_ENV = env -u PYTHONPATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
PYTEST_FLAGS = $(if $(filter-out 0,$(JOBS)),-p xdist -n $(JOBS),)

# The desktop MicroPython is REFRESHED here, not assumed. Six suites drive the
# real native modules through that binary, and one of them -- test_web_blob's
# `test_the_native_module_serves_the_bytes_it_baked` -- reads the LIVE tree: it
# hashes whatever `firmware/web_runner/dist` last produced against what the
# binary baked. So every web-runner build left the previously-built binary
# stale and that check red until somebody remembered `make unix-micropython`
# by hand, which cost four separate red gates in one night on #209.
#
# It is the same philosophy as the target's own "no cache -- a cache MISS that
# skips the check is the bug", one level up: the cheapest honest answer is to
# always run it. 0.4s warm (blob regen + a no-op sub-make), ~15s on a tree that
# has never built one.
#
# BEST EFFORT, and that is deliberate: a machine with no C toolchain must still
# be able to run `make test` exactly as before. The failure belongs to the
# SUITES, which already know the difference -- tests/unix_mp.py warns locally
# and FAILS under CI/MOYBYTE_REQUIRE_UNIX_MP -- and a hard failure here would
# take the whole host suite away from a machine that only ever wanted it.
#
# THE SERIAL TESTS RUN ALONE, after the rest: the same split CI and
# tools/preflight.sh make. A test marked `serial` needs the wall clock to
# itself -- tests/test_redraw_on_change.py asserts exact repaint counts against
# real deadlines, and the top-bar clock repaints on a minute rollover, so a
# long shared run that straddles :00 trips an "exactly one redraw" assert.
test:
	@$(MAKE) --no-print-directory unix-micropython || { \
	  echo ""; \
	  echo "  ^^ could not refresh the desktop MicroPython. Running the suite"; \
	  echo "     anyway -- the checks that need it say so themselves."; \
	  echo ""; }
	$(PYTEST_ENV) $(PYTHON) -m pytest $(PYTEST_FLAGS) -m "not serial"
	$(PYTEST_ENV) $(PYTHON) -m pytest -q -m serial

# What CI actually runs, in CI's order -- the gate before a push. `make test` is
# the part of it that needs nothing but the venv; every step preflight adds
# compares a DERIVED ARTIFACT to the sources it came from, which is exactly what
# a source change invalidates silently. tools/preflight.sh's header is the
# authority on the steps and on why their order is load-bearing.
preflight:  ## run CI's host lane (the pre-push gate)
	tools/preflight.sh

preflight-quick:  ## the few tests a merge breaks most, before a board is flashed
	tools/preflight.sh --quick

preflight-web:  ## ...plus the browser suites in real Chrome
	tools/preflight.sh --web

# ---------------------------------------------------------------------------
# The desktop MicroPython that the COMPILED-VS-COMPILED checks run against.
#
# tests/test_gfx_binding.py::test_matches_the_native_moy_gfx drives the same
# ops through the host's ctypes binding and through the REAL native moy_gfx,
# and diffs the framebuffers. That is the only lane in `make test` where two
# independently COMPILED kernels are compared -- everything else either
# compares the host to itself or compares it to a transcription, and a
# transcription can be right while the C is wrong (.claude/rules/rendering.md
# records the provisional_tline day). The same binary carries `moycore` and `moy_audio`,
# so tests/test_moycore_loop.py, tests/test_semantic_traces.py and
# test_audio_parity's native pass are the other consumers.
#
# It used to be a HAND-BUILT artifact under firmware/.../.build (prose
# instructions in native/moycore/README.md), gitignored and built by nobody --
# so the check passed on the one machine that had it and SILENTLY SKIPPED
# everywhere else, which is the exact failure mode a parity test exists to
# prevent. Hence a real target, and a CI step that runs it.
#
# ~15s from cold (2s clone, 4s submodules, 2s mpy-cross, 5s compile on 12
# cores), a second compile for the object-model build below, and under a
# second warm, which is why there is no cache to go stale --
# a cache MISS that silently skipped the check is the failure being fixed here,
# so the cheapest honest answer is to always build.
#
# The two overrides trim the standard variant's system dependencies down to a
# compiler, because a build that needs more than that on some machine turns
# back into a build that does not happen. MICROPY_PY_SSL=0 drops the only
# submodule it would otherwise want (mbedtls); MICROPY_PY_FFI=0 drops libffi.
# Nothing on either side of a raster/VM parity check speaks TLS or ctypes.
#
# The one ADDITION is the deflate compressor, and it is here to MIRROR the
# boards: unix `standard` and the esp32 port are both EXTRA_FEATURES, where
# upstream builds `deflate` read-only, and every board's mpconfigboard.h turns
# the writer on because Paint saves a compressed `.moyimg`. A binary without it
# would answer "MicroPython cannot write this format" -- about itself, not about
# the boards -- which is the sort of false negative this whole target exists to
# stop.
include tools/upstream_pins.env
UNIX_MP_TAG ?= $(MOYBYTE_MPY_TAG)
UNIX_MP_DIR ?= .build/unix_micropython
UNIX_MP_SRC := $(UNIX_MP_DIR)/micropython
UNIX_MP_USERMODS := $(UNIX_MP_DIR)/usermods
UNIX_MP := $(UNIX_MP_SRC)/ports/unix/build-moybyte/micropython
# The same tree built a second time the way the BOARDS build MicroPython:
# 32-bit words, REPR_C (a float result is not a heap object) and
# single-precision floats, so one GC block is 16 bytes and a float costs what it
# costs on glass. The 64-bit build boxes every float, which buries what a frame
# really allocates; tests/test_frame_alloc.py measures on this one. It needs a
# 32-bit C toolchain (gcc-multilib) and is skipped, out loud, without one.
#
# It also runs its threads under ONE GIL, as every board does (the T-Deck's
# input poller is a thread whose staging, attribute stores and queue are atomic
# only because of it). The unix port's own default is true parallel threads
# with no GIL (ports/unix/mpconfigport.mk), under which the poller and the
# frame loop mutate one keyboard object at the same time: a map rehash read
# mid-write and a collection that frees what the other thread is holding, which
# surfaces as a segfault or a lost attribute. The build
# directory carries the model in its name because MicroPython's objects do not
# track their flags: a tree built without the GIL would be linked into this one.
# tests/unix_mp.py probes the binary for the GIL, so the model cannot drift.
UNIX_MP_R32 := $(UNIX_MP_SRC)/ports/unix/build-moybyte-board/micropython
# What both builds add to the port's flags. -ffp-contract=off compiles every
# multiply-add UNFUSED, the rounding every other host compile of the same C
# uses: the audio parity reference and the host binding pass it explicitly,
# runtime/host/native_build.py's -std=c99 implies it. The unix port's own
# -std=gnu99 implies -ffp-contract=fast, which changes nothing where the
# compiler's default target has no FMA instruction to fuse into (baseline
# x86-64) and changes libmoy's samples by one LSB where it has one: the
# ubuntu-26.04 runner installs from Ubuntu's amd64v3 variant, whose gcc
# defaults to -march=x86-64-v3, and tests/test_audio_parity.py diverged there.
# Pinned, the result no longer depends on the compiler's default target.
# MICROPY_ENABLE_VM_ABORT is the boards' too (each console's mpconfigboard.h):
# the scheduler's callback guard, native/moy_kernel/modmoy_guard.c. It changes
# the VM's state struct, so a build tree whose objects were compiled with
# other flags is rebuilt whole (the `moy_cflags` stamp below). The FatFS
# grant is the boards' too: every call on the card's volume takes the store's
# lock (native/moy_store/moy_vol.h, THE STORE'S LOCK), and it changes FATFS.
UNIX_MP_CFLAGS := -DMOY_QSTR_HASHES=1024 -DMICROPY_PY_DEFLATE_COMPRESS=1 -ffp-contract=off -DMICROPY_ENABLE_VM_ABORT=1 \
	-DMICROPY_FATFS_REENTRANT=1 -DMICROPY_FATFS_SYNC_T=uintptr_t -DMICROPY_FATFS_ENABLE_LFN=2 \
	-DMOY_CODE_LUA_TEST_KEY=1 -DMP_PLAT_EXEC_ROM=moy_code_exec
# Its heap is split, as a console's is: the first area is `-X heapsize`'s, and
# a growth takes up to the environment's MOY_GC_ROOM bytes, none where it is
# unset (moy_mem_host.c, which MOY_GC_TRACE makes name each growth), with
# the S3 consoles' step and solo floor. The
# growth's stock lines call malloc where gc.c declares none, and add to a void
# pointer, as the esp32 port's compiler takes them.
# Its floats are computed in SSE registers, at single precision as a board's
# FPU and the browser's wasm compute them: 32-bit x86 otherwise computes them
# on the x87 at extended precision, which rounds the same single arithmetic
# the same way but prints some values differently (9999999.0 as itself, where
# the wasm prints 9999996.0), and a match's world digest is printed floats.
UNIX_MP_R32_CFLAGS := $(UNIX_MP_CFLAGS) \
	-DMICROPY_OBJ_REPR=MICROPY_OBJ_REPR_C \
	-DMICROPY_FLOAT_IMPL=MICROPY_FLOAT_IMPL_FLOAT \
	-msse2 -mfpmath=sse \
	-DMICROPY_GC_SPLIT_HEAP=1 -DMICROPY_GC_SPLIT_HEAP_AUTO=1 -DMOY_HOST_GC_GROWS=1 \
	-DMOYBYTE_GC_GROW_MAX=524288 -DMOYBYTE_GC_GROW_GAP=65536 -DMOYBYTE_GC_SOLO_MIN=65536 \
	'-DMP_PLAT_ALLOC_HEAP(n)=({ void *moy_host_heap_alloc(__SIZE_TYPE__); moy_host_heap_alloc(n); })' '-DMP_PLAT_FREE_HEAP(p)=__builtin_free(p)' \
	-Wno-pointer-arith
UNIX_MP_NATIVE := native
# Every native module that ships a Makefile fragment. moy_alloc/moy_sd have
# none (ESP-IDF only) and are skipped by the port's own discovery anyway.
# moy_web is here so the BAKED web console is exercised as code on a real
# MicroPython -- its memoryview is handed straight at flash-mapped rodata and
# must stay read-only, which is the kind of thing that otherwise fails first on
# glass. Its blob table is generated (see the recipe below). moy_png is the
# cover reader, here so tests/test_cover_png.py holds the boards' C to the
# host's Python reader and to moy-spec's vectors. moy_index is the store's
# native index, built as the twin UNIX_MP_INDEX names (tools/native_check.py
# has the hook): it registers extensible, so a run with runtime/ on its path
# still imports runtime/carts/moy_index.py, and tests/test_moy_index_twins.py and the
# store trace reach the native one with the path emptied. moy_spine is the
# kernel's spine, native as on every image (its Python oracle is
# tests/spine_twin.py); it holds the handle table moy_index shares, so the two
# are built together. moy_glass, moy_input
# and moy_net are sprint 3's kernel modules, listed before they compile anything
# (docs/history/kernel_survival_2026-10.md section 2). moy_play is sprint 4's Player
# (docs/history/kernel_cartpath_2026-10.md), moy_app sprint 5's app ABI
# (docs/history/kernel_appabi_2026-10.md), moy_ui sprint 6's toolkit
# (docs/history/kernel_toolkit_2026-10.md).
UNIX_MP_MODULES ?= moy_gfx moy_lua moycore moy_audio moy_web moy_png moy_index moy_spine moy_store moy_elf \
    moy_glass moy_input moy_net moy_kernel moy_play moy_app moy_ui moy_uitree moy_world
UNIX_MP_INDEX ?= c
UNIX_MP_JOBS ?= $(shell nproc 2>/dev/null || echo 4)

# The host mpy-cross (tools/mpy_cart.py's MPY_CROSS, which compiles carts
# for the code area and their tests): the tree at its tag, with the patches
# that reach what the compiler writes. `tools/worktree.py new` builds it.
.PHONY: host-mpy-cross
host-mpy-cross:
	@mkdir -p $(UNIX_MP_DIR)
	@bash tools/mpy_tree.sh $(UNIX_MP_SRC) $(UNIX_MP_TAG)
	@$(PYTHON) tools/patch_fatfs_lfn.py $(UNIX_MP_SRC)
# A FAT file's close is final, as on every board (tools/patch_fatfs_close.py).
	@$(PYTHON) tools/patch_fatfs_close.py $(UNIX_MP_SRC)
# A FAT volume's names are UTF-8, as on every board with a card
# (tools/patch_fatfs_names.py).
	@$(PYTHON) tools/patch_fatfs_names.py $(UNIX_MP_SRC)
# A FAT rename the power cuts is finished at the next mount, as on every board
# with a card (tools/patch_fatfs_move.py).
	@$(PYTHON) tools/patch_fatfs_move.py $(UNIX_MP_SRC)
# A damaged FAT folder ends with an error, as on every board with a card
# (tools/patch_fatfs_loop.py).
	@$(PYTHON) tools/patch_fatfs_loop.py $(UNIX_MP_SRC)
# A folder that will not read to its end raises, as on every board
# (tools/patch_listing_error.py).
	@$(PYTHON) tools/patch_listing_error.py $(UNIX_MP_SRC)
# The console boards' map growth (tools/patch_map_load.py): a lookup's probe
# length is part of what a frame costs, so the model grows its maps as they do.
	@$(PYTHON) tools/patch_map_load.py $(UNIX_MP_SRC)
# An attribute deleted lets go of what it held, as on every board
# (tools/patch_attr_del.py).
	@$(PYTHON) tools/patch_attr_del.py $(UNIX_MP_SRC)
# The qstr pools are sorted by hash and searched by it, as on every board
# (tools/patch_qstr_hash_order.py).
	@$(PYTHON) tools/patch_qstr_hash_order.py $(UNIX_MP_SRC)
# A name's hash is read from a table, as on the P4s
# (tools/patch_qstr_hash_near.py).
	@$(PYTHON) tools/patch_qstr_hash_near.py $(UNIX_MP_SRC)
# An immediate object past True is a world's actor, as on every console board
# (tools/patch_actor_value.py).
	@$(PYTHON) tools/patch_actor_value.py $(UNIX_MP_SRC)
# A native function raises where bytecode raises and names its line, as on
# every board (tools/patch_native_lines.py).
	@$(PYTHON) tools/patch_native_lines.py $(UNIX_MP_SRC)
# The loader runs mapped native code where the port can (MP_PLAT_EXEC_ROM,
# moy_code_exec: never on a host, which copies it), and the saver aligns it
# (tools/patch_native_in_place.py).
	@$(PYTHON) tools/patch_native_in_place.py $(UNIX_MP_SRC)
# gc.pauses() and gc.since(), as on every console: the console collects while
# nobody waits by the second (tools/patch_gc_meters.py).
	@$(PYTHON) tools/patch_gc_meters.py $(UNIX_MP_SRC)
# gc.big() counts the big byte buffers made on the gc heap, for
# tests/test_big_alloc.py (tools/patch_gc_big.py).
	@$(PYTHON) tools/patch_gc_big.py $(UNIX_MP_SRC)
# The consoles' split heap grows as theirs does: a growth capped at the step
# (tools/patch_gc_grow_step.py), a big request in an area of its own
# (tools/patch_gc_solo.py). Only the boards' object model defines them.
	@$(PYTHON) tools/patch_gc_grow_step.py $(UNIX_MP_SRC)
	@$(PYTHON) tools/patch_gc_solo.py $(UNIX_MP_SRC)
# A sweep frees a grown area only when no block of it is live, as every
# board's does (tools/patch_gc_empty_area.py).
	@$(PYTHON) tools/patch_gc_empty_area.py $(UNIX_MP_SRC)
# A block grown in place to its area's end names its own last block, as on
# every board (tools/patch_gc_last_block.py).
	@$(PYTHON) tools/patch_gc_last_block.py $(UNIX_MP_SRC)
# A deflate code that names nothing ends the stream, as on every board
# (tools/patch_uzlib_codes.py).
	@$(PYTHON) tools/patch_uzlib_codes.py $(UNIX_MP_SRC)
# Each area keeps where its runs of free blocks start, as every board's does
# (tools/patch_gc_run_hints.py): part of the header a growth pays for.
	@$(PYTHON) tools/patch_gc_run_hints.py $(UNIX_MP_SRC)
# An allocation steps over used blocks as every board's does
# (tools/patch_gc_skip_used.py).
	@$(PYTHON) tools/patch_gc_skip_used.py $(UNIX_MP_SRC)
	@$(MAKE) --no-print-directory -C $(UNIX_MP_SRC)/mpy-cross -j$(UNIX_MP_JOBS)

.PHONY: unix-micropython
unix-micropython: host-mpy-cross
	@mkdir -p $(UNIX_MP_DIR) $(UNIX_MP_USERMODS)
# moy_web's generated file is build OUTPUT (gitignored): it names the digest of
# the web runner's bundle, so on a tree that has never built one it has to
# exist naming none or this build stops on a missing source file. REQUIRE=0 and quiet
# on purpose: the generator is strict under CI, where this binary is built and
# where no wasm bundle exists -- and "this image has no browser console" is not
# news about a test binary that is not an image.
	@MOYBYTE_REQUIRE_WEB_BUNDLE=0 $(PYTHON) tools/gen_web_blob.py --quiet >/dev/null
# Separate from the clone on purpose (the web runner's build.sh learned the
# same lesson): a checkout can exist WITHOUT its submodules if a previous run
# died between the two, and a guarded init could never repair that. It is also
# what moves them to the pins of a tag the tree was just reset to.
	@cd $(UNIX_MP_SRC) && git submodule update --init --depth 1 --quiet \
	    lib/micropython-lib lib/berkeley-db-1.xx
# Symlinks, not copies: the modules under test must be the working tree's, or
# this proves the parity of a stale snapshot.
	@for m in $(UNIX_MP_MODULES); do \
	    ln -sfn $(abspath $(UNIX_MP_NATIVE))/$$m $(UNIX_MP_USERMODS)/$$m; done
# A build killed mid-compile leaves an empty object newer than its source, which
# make takes as built and the link then finds nothing in.
	@find $(UNIX_MP_SRC)/ports/unix/build-moybyte $(UNIX_MP_SRC)/ports/unix/build-moybyte-board \
	    -name '*.o' -size 0 -delete 2>/dev/null || true
# The frozen bytecode carries a SUPPLEMENTARY qstr enum: every name the frozen
# modules use that the compiled pool does not already have. A usermod that adds
# or drops one of those names moves it across that boundary, and upstream's own
# rule regenerates frozen_content.c from a pool that this same pass is still
# rebuilding -- so the file goes stale, `redeclaration of enumerator MP_QSTR_x`
# (or the reverse once it is gone), and re-running make does NOT converge. It
# cost a confused half hour when moy_web landed with a `names()` verb.
# Regenerating is ~5s and only happens when a usermod source actually changed.
	@for b in build-moybyte build-moybyte-board; do \
	  c=$(UNIX_MP_SRC)/ports/unix/$$b/moy_cflags; want="$(UNIX_MP_CFLAGS)"; \
	  if [ $$b = build-moybyte-board ]; then want="$(UNIX_MP_R32_CFLAGS)"; fi; \
	  if [ -d "$$(dirname $$c)" ] && [ "$$(cat $$c 2>/dev/null)" != "$$want" ]; then \
	    rm -rf $(UNIX_MP_SRC)/ports/unix/$$b; fi; \
	  s=$(UNIX_MP_SRC)/ports/unix/$$b/moy_index_impl; \
	  if [ -d "$$(dirname $$s)" ] && [ "$$(cat $$s 2>/dev/null || echo c)" != "$(UNIX_MP_INDEX)" ]; then \
	    rm -rf $(UNIX_MP_SRC)/ports/unix/$$b/genhdr; fi; \
	  f=$(UNIX_MP_SRC)/ports/unix/$$b/frozen_content.c; \
	  if [ -f "$$f" ] && [ -n "$$(find -L $(UNIX_MP_USERMODS)/ -name '*.[ch]' \
	      -newer "$$f" -print -quit 2>/dev/null)" ]; then rm -f "$$f"; fi; done
	@$(MAKE) --no-print-directory -C $(UNIX_MP_SRC)/ports/unix \
	    VARIANT=standard MICROPY_PY_SSL=0 MICROPY_PY_FFI=0 BUILD=build-moybyte \
	    CFLAGS_EXTRA="$(UNIX_MP_CFLAGS)" \
	    MOY_INDEX_IMPL=$(UNIX_MP_INDEX) \
	    USER_C_MODULES=$(abspath $(UNIX_MP_USERMODS)) -j$(UNIX_MP_JOBS)
	@echo "$(UNIX_MP_INDEX)" > $(UNIX_MP_SRC)/ports/unix/build-moybyte/moy_index_impl
	@echo "$(UNIX_MP_CFLAGS)" > $(UNIX_MP_SRC)/ports/unix/build-moybyte/moy_cflags
# The sources each build compiled, by sha256 (tests/unix_mp.py's write_stamp):
# a source rewritten with the same bytes after the link is not a stale build.
	@$(PYTHON) tests/unix_mp.py --stamp $(UNIX_MP_SRC)/ports/unix/build-moybyte
	@echo "desktop MicroPython with the native usermods: $(UNIX_MP)"
	@if echo 'int main(void){return 0;}' | cc -m32 -x c - -o /dev/null 2>/dev/null; then \
	  $(MAKE) --no-print-directory -C $(UNIX_MP_SRC)/ports/unix \
	    VARIANT=standard MICROPY_PY_SSL=0 MICROPY_PY_FFI=0 MICROPY_PY_BTREE=0 \
	    MICROPY_FORCE_32BIT=1 MICROPY_PY_THREAD_GIL=1 BUILD=build-moybyte-board \
	    CFLAGS_EXTRA="$(UNIX_MP_R32_CFLAGS)" \
	    MOY_INDEX_IMPL=$(UNIX_MP_INDEX) \
	    USER_C_MODULES=$(abspath $(UNIX_MP_USERMODS)) -j$(UNIX_MP_JOBS) && \
	  echo "$(UNIX_MP_INDEX)" > $(UNIX_MP_SRC)/ports/unix/build-moybyte-board/moy_index_impl && \
	  echo "$(UNIX_MP_R32_CFLAGS)" > $(UNIX_MP_SRC)/ports/unix/build-moybyte-board/moy_cflags && \
	  $(PYTHON) tests/unix_mp.py --stamp $(UNIX_MP_SRC)/ports/unix/build-moybyte-board && \
	  echo "...and in the boards' object model (32-bit, REPR_C, one GIL): $(UNIX_MP_R32)"; \
	else \
	  echo "no 32-bit C toolchain (gcc-multilib): the boards' object-model build is skipped"; \
	fi

# Build the project site into _site/ (the GitHub Pages source). Embeds the web
# runner's dist/ as the playable player, so build that first for a live page:
#   firmware/web_runner/build.sh && make site
# It also embeds whatever `make site-firmware` last pulled down, which is what
# the page's board flasher writes; without it the flash section says so. The
# hero's stills of the console are captured on every build (node 22 + Chrome).
site:
	$(PYTHON) site/build.py

# Pull every board's current firmware into dist/ci-firmware for the site's
# flasher: the rolling `firmware-latest` release (tools/release_store.py's
# bucket, read under the `cf` and wrangler logins it names).
site-firmware:
	$(SYSTEM_PYTHON) tools/fetch_ci_firmware.py

# Redraw the README's stills (docs/media/readme) from the real console (headless).
readme-shots:
	$(PYTHON) tools/readme_shots.py

# Redraw the "What's in it" tiles (docs/media/features, committed for the same
# reason as the hero).
site-tiles:
	$(PYTHON) tools/make_feature_tiles.py

# Mirror GitHub issues into docs/issues/ (open/ + closed/ + INDEX.md) so issue
# numbers referenced in commits/docs/chat resolve locally. Needs the `gh` CLI,
# authed.
sync-issues:
	$(PYTHON) tools/sync_issues.py

# Re-vendor libmoy -- moy-spec's C console -- from a checkout beside this one
# (or SPEC=/path, or $MOYBYTE_MOY_SPEC). Copies the pinned file set, re-stamps
# native/libmoy_vendor.json, and tests/test_libmoy_vendor.py holds it to that:
# a vendored file edited HERE is a red test rather than a change that survives
# until the next re-vendor silently reverts it.
#   make vendor-libmoy
#   make vendor-libmoy SPEC=/path/to/moy-spec
vendor-libmoy:
	$(PYTHON) tools/vendor_libmoy.py $(if $(SPEC),--spec $(SPEC))

# Re-vendor dash, the shell native/moy_sh derives from: upstream at the pin,
# native/moy_sh/patches applied, dash's generators run (native/moy_sh/UPSTREAM.md).
#   make vendor-dash
#   make vendor-dash DASH=/path/to/clone COMMIT=<sha>
vendor-dash:
	$(PYTHON) tools/vendor_dash.py $(if $(DASH),--dash $(DASH)) $(if $(COMMIT),--commit $(COMMIT))

# Re-vendor Espressif's elf_loader, the native tier's loader: the pinned
# release from the component registry (fetched to .build/, its SHA-256
# checked), native/moy_elf/patches applied (native/moy_elf/UPSTREAM.md).
#   make vendor-elf-loader
vendor-elf-loader:
	$(PYTHON) tools/vendor_elf_loader.py

# Re-vendor Dropbear, the SSH server native/moy_ssh runs: the pinned release
# (fetched to .build/, its SHA-256 checked), native/moy_ssh/patches applied
# (native/moy_ssh/UPSTREAM.md).
#   make vendor-dropbear
vendor-dropbear:
	$(PYTHON) tools/vendor_dropbear.py

# Re-vendor mbedTLS's crypto subset -- the sign-in's and the apps' AES, GCM,
# SHA-256, P-256 and Curve25519 for the host's library and the wasm (a board
# links ESP-IDF's own) --
# from the boards' ESP-IDF tree, or SRC=/path, into native/moy_net/mbedtls with
# the stamp native/moy_net/mbedtls_vendor.json; tests/test_mbedtls_vendor.py
# holds the copy to it.
#   make vendor-mbedtls
#   make vendor-mbedtls SRC=/path/to/mbedtls
vendor-mbedtls:
	$(PYTHON) tools/vendor_mbedtls.py $(if $(SRC),--src $(SRC))

# Re-vendor Monocypher -- the apps' Ed25519 on every tier -- the pinned release
# (fetched to .build/, its SHA-512 checked against monocypher.org's), into
# native/moy_net/monocypher with the stamp native/moy_net/monocypher_vendor.json;
# tests/test_monocypher_vendor.py holds the copy to it.
#   make vendor-monocypher
vendor-monocypher:
	$(PYTHON) tools/vendor_monocypher.py

# Re-vendor the AOT-only WAMR runtime -- the WebAssembly cart engine --
# from Moybyte's fork (experiments/wasm_aot/wamr, or WAMR=/path) at its HEAD or
# COMMIT=<sha>, into native/moy_wasm/wamr with the stamp
# native/moy_wasm/wamr_vendor.json; tests/test_wamr_vendor.py holds the copy to
# it, and to the WAMR_PIN in experiments/wasm_aot/build.sh.
#   make vendor-wamr
#   make vendor-wamr WAMR=/path/to/clone COMMIT=<sha>
vendor-wamr:
	$(PYTHON) tools/vendor_wamr.py $(if $(WAMR),--wamr $(WAMR)) $(if $(COMMIT),--commit $(COMMIT))

# Re-vendor moy-spec's PICO-8 asset converter (tools/p8_import.py), the same way
# and for the same reason: SPEC.md 8.1 is what says what a converted note MEANS,
# so the converter belongs upstream and travels HERE. It was a hand-copy once;
# upstream corrected PICO-8's pitch offset, the copy never heard, and every cart
# imported here played two octaves flat for ten days with a green suite.
# tests/test_p8_import_vendor.py is what makes that loud now.
#   make vendor-p8-import
#   make vendor-p8-import SPEC=/path/to/moy-spec
vendor-p8-import:
	$(PYTHON) tools/vendor_p8_import.py $(if $(SPEC),--spec $(SPEC))

# Re-vendor Jet -- the rasteriser the compiled showcase carts compile -- and ESP
# 88's film code, reading clones of both (.build/jet/, or JET=/EXAMPLES=) at the
# JetExamples pin, whose Jet submodule is Jet's pin. The carts' derived data
# (teapot.obj, assets.bin, their LICENSES.txt) is the carts repository's;
# `tools/vendor_jet.py --carts <carts>/carts` writes it there. Stamps ports/jet/jet_vendor.json;
# tests/test_jet_vendor.py holds the copy to it.
#   make vendor-jet
#   make vendor-jet EXAMPLES_COMMIT=<sha>
vendor-jet:
	$(PYTHON) tools/vendor_jet.py $(if $(JET),--jet $(JET)) $(if $(EXAMPLES),--examples $(EXAMPLES)) $(if $(EXAMPLES_COMMIT),--examples-commit $(EXAMPLES_COMMIT))

# Re-vendor the Jet carts themselves -- Jet Teapot and ESP 88, whose home is
# moybyte-org/carts -- into ports/jet/<cart>.moy, from a clone's git objects
# (../carts, $MOYBYTE_CARTS or CARTS_REPO=) at its HEAD or COMMIT=. Stamps
# ports/jet/jet_carts_vendor.json; tests/test_jet_vendor.py holds the copy to it.
#   make vendor-jet-carts
#   make vendor-jet-carts CARTS_REPO=/path/to/carts COMMIT=<sha>
vendor-jet-carts:
	$(PYTHON) tools/vendor_jet_carts.py $(if $(CARTS_REPO),--carts $(CARTS_REPO)) $(if $(COMMIT),--commit $(COMMIT))

# Each vendor pin above against OSV.dev, NVD and its upstream's GitHub security
# advisories; fails on one tools/vendor_advisories_ack.json does not acknowledge.
# Needs the network; run by hand, since the answer moves with the databases.
#   make vendor-advisories
vendor-advisories:
	$(PYTHON) tools/vendor_advisories.py

# The T-Deck build (mainline MicroPython -- the only T-Deck build since the
# fork's deletion, 2026-08-17). The `lilygo-micropython` names below are the
# fork-era spelling, kept as aliases because the site, CI echoes and muscle
# memory all use them.
firmware-build-tdeck-mainline:
	bash firmware/lilygo_t_deck_plus_mainline/build.sh

firmware-build-lilygo-micropython: firmware-build-tdeck-mainline	## alias (fork-era name)

# OTA (#53 Phase 3): emit dist/latest.json from the built image (auto size + sha256 +
# version read from moy_ota.FIRMWARE_VERSION). Point it at your host with OTA_BASE_URL;
# with none it uses http://<LAN-IP>:$(OTA_PORT) for a local test against `make ota-serve`.
#   make ota-manifest                         # local test
#   make ota-manifest OTA_BASE_URL=https://you.example.com/moybyte
ota-manifest:
	$(PYTHON) tools/gen_ota_manifest.py $(if $(OTA_BASE_URL),--base-url $(OTA_BASE_URL)) --port $(OTA_PORT)

# Serve the built T-Deck dist (the .bin + latest.json) over plain HTTP for the
# device to pull from. (The build writes to a repo-root dist/ -- the board-local
# dist/ this once served died with the fork.)
ota-serve:
	cd dist/tdeck_mainline && $(PYTHON) -m http.server $(OTA_PORT)

# The two OTA channels are the two BRANCHES, each published as a release that
# os.moybyte.com serves (tools/release_store.py): `make release` publishes master's to
# `firmware-latest`, `make publish-beta` dev's to `firmware-beta` (each /dev/ deploy,
# tools/deploy_dev.py); moy_ota's
# DEFAULT_CHANNEL_RELEASES point at them, so a device needs no ota.json and no host of
# its owner's. The ota-* targets below are the LAN path: publishing from an uncommitted
# tree, or serving a channel on a LAN with no internet. An /sd/update/ota.json still
# overrides the baked defaults, which is how a device is pointed at OTA_ROOT instead.
#
# Publish the CURRENT working tree (uncommitted OK) as a BETA build the device can pull
# over WiFi: build with the unstable channel stamp, then copy the image + a matching
# manifest into OTA_ROOT/unstable/. No commit, no PC needed by the tester -- on the
# device: Settings -> CHANNEL = BETA -> UPDATE ONLINE. The beta version is the build
# epoch, so every publish reads as newer than the last.
ota-publish-unstable:
	MOYBYTE_OTA_CHANNEL=unstable $(MAKE) firmware-build-lilygo-micropython
	$(PYTHON) tools/gen_ota_manifest.py --root $(OTA_ROOT) $(if $(OTA_BASE_URL),--base-url $(OTA_BASE_URL)) --port $(OTA_PORT)

# Publish a STABLE build (normally from master) into OTA_ROOT/stable/.
ota-publish-stable:
	MOYBYTE_OTA_CHANNEL=stable $(MAKE) firmware-build-lilygo-micropython
	$(PYTHON) tools/gen_ota_manifest.py --root $(OTA_ROOT) $(if $(OTA_BASE_URL),--base-url $(OTA_BASE_URL)) --port $(OTA_PORT)

# Serve OTA_ROOT (both channels) over HTTP for the device. Foreground; for a persistent
# host use the systemd --user service below.
ota-host:
	mkdir -p $(OTA_ROOT)
	$(PYTHON) -m http.server $(OTA_PORT) --directory $(OTA_ROOT)

# Install + start the OTA host as a systemd --user service so it stays up while the PC
# is on (linger keeps it across logout). Run this yourself once; re-run after changing
# OTA_ROOT/OTA_PORT. (loginctl enable-linger may prompt for sudo.)
ota-serve-install:
	mkdir -p $(OTA_ROOT) $(HOME)/.config/systemd/user
	sed -e 's#@PYTHON@#$(abspath $(PYTHON))#g' -e 's#@ROOT@#$(OTA_ROOT)#g' -e 's#@PORT@#$(OTA_PORT)#g' \
	    tools/moybyte-ota.service > $(HOME)/.config/systemd/user/moybyte-ota.service
	systemctl --user daemon-reload
	systemctl --user enable --now moybyte-ota.service
	loginctl enable-linger $(USER) || true
	@echo "OTA host: serving $(OTA_ROOT) on :$(OTA_PORT) (systemd --user moybyte-ota)"

# Generate the OTA signing key, ONCE, into the file OUT names. Prints the `gh secret set` line that gives it
# to CI and the OTA_PUBLIC_KEYS constant to bake into the firmware. The private key
# never belongs in the repo; back it up, because a lost key means every deployed
# board needs a USB reflash before it will trust a replacement.
ota-keygen:
	$(PYTHON) -m pip install -q -e '.[release]'
	$(PYTHON) tools/ota_sign.py keygen $(if $(OUT),--out $(OUT))

# Generate the Lua signing key, ONCE, into the file OUT names (tools/lua_sign.py): the key a Lua cart's
# signed chunks run from the code area under. It prints the public half to set
# as tools/lua_sign.py's PUBLIC_KEY, which every image is built with. The private
# key never belongs in the repo; keep it beside the OTA key.
lua-keygen:
	$(PYTHON) -m pip install -q -e '.[release]'
	$(PYTHON) tools/lua_sign.py keygen $(if $(OUT),--out $(OUT))

# Make this machine's bench keys, ONCE (tools/bench_keys.py): a worker's image trusts them
# beside the release keys and its modules and Lua chunks are signed with them, where
# MOYBYTE_BENCH_KEYS names their folder. No image built so is ever published.
bench-key:
	$(PYTHON) -m pip install -q -e '.[release]'
	$(PYTHON) tools/bench_keys.py $(or $(OUT),$(HOME)/.moybyte-bench)

# Cut a release: merge origin's dev into origin's master, bump moy_ota.FIRMWARE_VERSION, tag,
# build every board's image and publish them to `firmware-latest` (tools/release.py explains the
# whole sequence). Run it in a tools/worktree.py worktree. Work lands on `dev`, published as the
# beta with each /dev/ deploy; `master` is what users get, so the merge is the release and the
# bump rides it. Pushing waits for PUSH=1.
#   make release NAME=0.7
#   make release NAME=0.7 NOTES="what changed for a device owner"   # default: docs/releases/0.7.md's lead
#   make release NAME=0.7 PUSH=1        # ...and push master + the tag (origin, then gitlab)
#   make release NAME=0.7 NO_PUBLISH=1  # cut and tag only
release:
	$(PYTHON) tools/release.py $(if $(NAME),--name "$(NAME)") $(if $(NOTES),--notes "$(NOTES)") $(if $(PUSH),--push) $(if $(NO_PUBLISH),--no-publish)

# The next release's notes, made of the draft docs/releases/next.md (tools/release_notes.py):
#   make release-notes NAME=0.7      # then read them, and commit both files on dev
release-notes:
	$(PYTHON) tools/release.py --take-notes --name "$(NAME)"

# The beta: every board's image built from this tree (a worktree at dev) and published
# to `firmware-beta`, the first step of tools/deploy_dev.py. COMMIT=SHA refuses unless
# the tree is SHA with no tracked change and every board's image says it was built from
# it; DRY_RUN=1 stages and says, publishing nothing; SKIP_BUILD=1 publishes the images
# already in the boards' dist/. R2_LOCAL=DIR publishes into wrangler's local
# bucket instead (tools/release_store.py).
publish-beta:
	$(PYTHON) tools/release_publish.py --channel unstable $(if $(R2_LOCAL),--r2-local $(R2_LOCAL)) $(if $(COMMIT),--commit $(COMMIT)) $(if $(DRY_RUN),--dry-run) $(if $(SKIP_BUILD),--skip-build)

# The answer the PORT hint points at: every serial port, which board each one
# is and which process holds it, from facts that need no port opened
# (tools/board.py). `tools/board.py ports --probe` asks the ones it cannot tell.
device-port:  ## which serial port is which board
	@$(PYTHON) tools/board.py ports

# The other "what is actually true of this board" question: which modules cross
# into its image. board.toml decides and tools/board_config.py answers, so ask
# it rather than reading the denials by eye.
#   make board-modules BOARD=firmware/lilygo_t_deck_plus_mainline
board-modules:  ## which modules a board stages (BOARD=firmware/<dir>)
	@test -n "$(BOARD)" || { echo "BOARD is not set -- e.g. make $@ BOARD=firmware/lilygo_t_deck_plus_mainline"; exit 1; }
	@$(PYTHON) tools/board_config.py list $(BOARD)
	@echo "-- native --"
	@$(PYTHON) tools/board_config.py list-native $(BOARD)

firmware-flash-lilygo-micropython:
	$(REQUIRE_PORT)
	$(REQUIRE_IDF)
	@[ -z "$(MPY_OTADATA_OFFSET)" ] || $(IDF_PYTHON) tools/esptool_no_modem.py --chip esp32s3 -p $(PORT) -b 460800 --before default_reset --after no_reset erase_region $(MPY_OTADATA_OFFSET) $(MPY_OTADATA_SIZE)
	$(IDF_PYTHON) tools/esptool_no_modem.py --chip esp32s3 -p $(PORT) -b 460800 --before default_reset --after hard_reset write_flash --flash_mode dio --flash_size 16MB --flash_freq 80m 0x0 $(MPY_BUILD_DIR)/bootloader/bootloader.bin 0x8000 $(MPY_BUILD_DIR)/partition_table/partition-table.bin $(MPY_APP_OFFSET) $(MPY_APP_BIN)

firmware-flash-lilygo-micropython-no-reset:
	$(REQUIRE_PORT)
	$(REQUIRE_IDF)
	$(IDF_PYTHON) tools/esptool_no_modem.py --chip esp32s3 -p $(PORT) -b 460800 --before no_reset --after no_reset write_flash --flash_mode dio --flash_size 16MB --flash_freq 80m 0x0 $(MPY_BUILD_DIR)/bootloader/bootloader.bin 0x8000 $(MPY_BUILD_DIR)/partition_table/partition-table.bin $(MPY_APP_OFFSET) $(MPY_APP_BIN)

# The canonical cable flash: facts (chip/offset/baud/otadata/reset strategy)
# come from the board's board.toml [flash] section via tools/board_flash.py
# (#202 Phase A) -- the Makefile no longer restates any of them. FLASH_ARGS
# reaches every board's flash: `--main`, `--image-of COMMIT`, `--new-table`.
firmware-flash-tdeck-mainline:
	$(REQUIRE_PORT)
	$(REQUIRE_ESPTOOL)
	$(PYTHON) tools/board_flash.py flash firmware/lilygo_t_deck_plus_mainline --port $(PORT) $(FLASH_ARGS)

firmware-flash-lilygo-micropython-full: firmware-flash-tdeck-mainline	## alias (fork-era name)

firmware-flash-lilygo-micropython-full-erase:
	$(REQUIRE_PORT)
	$(REQUIRE_IDF)
	$(IDF_PYTHON) tools/esptool_no_modem.py --chip esp32s3 -p $(PORT) -b 460800 --before no_reset --after hard_reset write_flash --flash_mode $(MPY_FLASH_MODE) --flash_size 16MB --flash_freq 80m --erase-all 0x0 $(MPY_FULL_BIN)

firmware-run-lilygo-micropython:
	$(REQUIRE_PORT)
	$(REQUIRE_IDF)
	$(IDF_PYTHON) tools/esptool_no_modem.py --chip esp32s3 -p $(PORT) --before no_reset --after hard_reset --no-stub run

firmware-monitor-tdeck-mainline:
	$(REQUIRE_PORT)
	$(REQUIRE_PYSERIAL)
	$(PYTHON) tools/board_flash.py monitor firmware/lilygo_t_deck_plus_mainline --port $(PORT)

firmware-monitor-lilygo-micropython: firmware-monitor-tdeck-mainline	## alias (fork-era name)

# ESP32-P4 (Waveshare 7B, #58): mainline-MicroPython build via the board dir's
# build.sh -> dist/p4/moybyte_p4.bin, flashed at 0x2000 (the P4's app offset).
# Serial = CH343 (no native-takeover starvation, REPL stays alive), so plain
# esptool auto-reset works; esptool comes from the project venv. The image
# path and every other flash fact live in the board's board.toml [flash].

firmware-build-p4:
	firmware/esp32_p4_wifi6_touch_lcd_7b/build.sh

# The cable flash writes the app into ota_0 (0x10000, inside the 0x2000 merged
# image) but the BOOTLOADER picks its slot from otadata -- so on a board that has
# taken an OTA and is running ota_1, flashing would appear to do nothing: the new
# image lands in the slot otadata is not pointing at. Clearing otadata makes the
# bootloader fall back to ota_0, which is what was just written. The T-Deck has
# always done this (#53); the P4 needed it the moment it could OTA at all.
# The flash facts (chip/offset/baud/otadata region) live in the board's
# board.toml [flash] section, read by tools/board_flash.py (#202 Phase A) --
# including the otadata-first erase whose rationale the paragraph above
# records. The 0xd000-vs-0x1d000 per-board difference lives THERE now.
firmware-flash-p4:
	$(REQUIRE_PORT)
	$(REQUIRE_ESPTOOL)
	$(PYTHON) tools/board_flash.py flash firmware/esp32_p4_wifi6_touch_lcd_7b --port $(PORT) $(FLASH_ARGS)

# The web console the board serves RIDES THE FIRMWARE IMAGE (moy_web /
# tools/gen_web_blob.py): baking it was ruled out while the bundle was ~1.13MB
# against ~1.04MB of headroom, and pre-gzipping it made it fit both slots. It
# is the only source, so a flashed board serves a console current with its own
# firmware and a reflash is how that console changes.
firmware-monitor-p4:
	$(REQUIRE_PORT)
	$(REQUIRE_PYSERIAL)
	$(PYTHON) tools/board_flash.py monitor firmware/esp32_p4_wifi6_touch_lcd_7b --port $(PORT)

# Guition JC3248W535 (#202): the third board, provisioned through the port
# kit -- build via the board dir's build.sh -> dist/guition_s3/, and the
# flash/monitor facts live in its board.toml [flash]/[monitor].

firmware-build-guition-s3:
	firmware/guition_jc3248w535/build.sh

firmware-flash-guition-s3:
	$(REQUIRE_PORT)
	$(REQUIRE_ESPTOOL)
	$(PYTHON) tools/board_flash.py flash firmware/guition_jc3248w535 --port $(PORT) $(FLASH_ARGS)

firmware-monitor-guition-s3:
	$(REQUIRE_PORT)
	$(REQUIRE_PYSERIAL)
	$(PYTHON) tools/board_flash.py monitor firmware/guition_jc3248w535 --port $(PORT)

# M5Stack CoreS3 SE with the Faces Bottom3 and Gamepad3: the T-Deck's tier with
# a gamepad -- build via the board dir's build.sh -> dist/cores3/, the
# flash/monitor facts in its board.toml [flash]/[monitor].

firmware-build-cores3:
	firmware/m5stack_cores3_se/build.sh

firmware-flash-cores3:
	$(REQUIRE_PORT)
	$(REQUIRE_ESPTOOL)
	$(PYTHON) tools/board_flash.py flash firmware/m5stack_cores3_se --port $(PORT) $(FLASH_ARGS)

firmware-monitor-cores3:
	$(REQUIRE_PORT)
	$(REQUIRE_PYSERIAL)
	$(PYTHON) tools/board_flash.py monitor firmware/m5stack_cores3_se --port $(PORT)

# Guition JC8012P4A1C (the 10.1" ESP32-P4 + C6): the fifth board, a VARIANT of
# the Waveshare P4's port -- build via the board dir's build.sh ->
# dist/guition_p4/, flashed at 0x2000 over the P4's own USB-Serial/JTAG; the
# flash/monitor facts live in its board.toml [flash]/[monitor].

firmware-build-guition-p4:
	firmware/guition_jc8012p4a1c/build.sh

firmware-flash-guition-p4:
	$(REQUIRE_PORT)
	$(REQUIRE_ESPTOOL)
	$(PYTHON) tools/board_flash.py flash firmware/guition_jc8012p4a1c --port $(PORT) $(FLASH_ARGS)

firmware-monitor-guition-p4:
	$(REQUIRE_PORT)
	$(REQUIRE_PYSERIAL)
	$(PYTHON) tools/board_flash.py monitor firmware/guition_jc8012p4a1c --port $(PORT)

# Elecrow CrowPanel Advance 10.1" (ESP32-P4 + C6, 1024x600): a VARIANT of the
# Waveshare P4's port on a 16MB flash -- build via the board dir's build.sh ->
# dist/elecrow_p4/, flashed at 0x2000 over the board's CH340K UART bridge; the
# flash/monitor facts live in its board.toml [flash]/[monitor].

firmware-build-elecrow-p4:
	firmware/elecrow_crowpanel_p4_10_1/build.sh

firmware-flash-elecrow-p4:
	$(REQUIRE_PORT)
	$(REQUIRE_ESPTOOL)
	$(PYTHON) tools/board_flash.py flash firmware/elecrow_crowpanel_p4_10_1 --port $(PORT) $(FLASH_ARGS)

firmware-monitor-elecrow-p4:
	$(REQUIRE_PORT)
	$(REQUIRE_PYSERIAL)
	$(PYTHON) tools/board_flash.py monitor firmware/elecrow_crowpanel_p4_10_1 --port $(PORT)

# Zero -- Seeed XIAO ESP32-S3 (#41), a build target since 2026-08-29. Headless,
# so there is nothing to look at after a flash: `make firmware-monitor-zero` is
# how you read the boot line, the paired url and every `ZERO ota:` transition.
#
# A TABLE-CHANGING FLASH IS A STORE WIPE. This board's table puts vfs at
# 0x720000 (since 2026-11-07); a board flashed under an older table has its
# filesystem elsewhere, so the new image comes up on a freshly formatted store.
# Re-run provision.sh afterwards -- see the board README.

firmware-build-zero:
	firmware/seeed_xiao_esp32s3_zero/build.sh

firmware-flash-zero:
	$(REQUIRE_PORT)
	$(REQUIRE_ESPTOOL)
	$(PYTHON) tools/board_flash.py flash firmware/seeed_xiao_esp32s3_zero --port $(PORT) $(FLASH_ARGS)

firmware-monitor-zero:
	$(REQUIRE_PORT)
	$(REQUIRE_PYSERIAL)
	$(PYTHON) tools/board_flash.py monitor firmware/seeed_xiao_esp32s3_zero --port $(PORT)

# The C3 Zero -- the Zero on an ESP32-C3 (firmware/esp32c3_zero/). One app
# slot, so a new image goes on by cable only, through these targets.

firmware-build-c3-zero:
	firmware/esp32c3_zero/build.sh

firmware-flash-c3-zero:
	$(REQUIRE_PORT)
	$(REQUIRE_ESPTOOL)
	$(PYTHON) tools/board_flash.py flash firmware/esp32c3_zero --port $(PORT) $(FLASH_ARGS)

firmware-monitor-c3-zero:
	$(REQUIRE_PORT)
	$(REQUIRE_PYSERIAL)
	$(PYTHON) tools/board_flash.py monitor firmware/esp32c3_zero --port $(PORT)

# T-Deck recovery note: the flash target reaches the ROM loader on its own
# (board.toml `before = "usb_reset"`), so this is only for a board so wedged
# that esptool cannot connect at all. There is NO BOOT BUTTON on a T-Deck --
# the trackball CLICK is GPIO0, so hold it in while powering the board on.
# (The build/flash/monitor targets live above, under their canonical
# firmware-*-tdeck-mainline names; the image + otadata offsets are the MPY_*
# variables at the top of this file.)

