# Moybyte ESP32 build library -- the blocks both board build.sh scripts share.
#
# SOURCED, not executed. Both boards build the same way (mainline MicroPython +
# out-of-tree board def + USER_C_MODULES), and until 2026-08-17 each build.sh
# carried its own copy of every step below -- near-verbatim twins that drifted
# exactly as twins do (the OTA stamp read FIRMWARE_VERSION from two different
# paths; the web blob was generated into the shared tree on one board and into
# the staged copy on the other). What stays in each build.sh is the genuinely
# per-board half: the patch ladder and the prose that explains the board. The
# sdkconfig options are not a list here either -- moybyte_sdkconfig_guard reads
# the board's own sdkconfig.board.
#
# Callers set (before sourcing or before the call that needs them):
#   REPO_ROOT SCRIPT_DIR BUILD_DIR MPY_DIR DIST_DIR MODULES_DIR
# Every function says what else it reads.

# The pinned upstream releases, MOYBYTE_MPY_TAG and MOYBYTE_IDF_VER, from the
# one file that names them. MPY_TAG in the environment overrides the tag for
# one build; nothing overrides the ESP-IDF release.
# shellcheck source=upstream_pins.env
source "$(dirname "${BASH_SOURCE[0]}")/upstream_pins.env"
MPY_TAG="${MPY_TAG:-${MOYBYTE_MPY_TAG}}"

# Parallelism for every make below (MOYBYTE_BUILD_JOBS overrides -- CI runners
# report more CPUs than they schedule).
BUILD_JOBS="${MOYBYTE_BUILD_JOBS:-$(nproc)}"

# Where a board build's time goes. A build.sh that sources this lib is timed
# from that moment: each `moybyte_phase NAME` ends the phase before it with a
# `== time:` line, and the build's exit, passing or failing, prints every
# phase, the total and the compiler cache's hits, and appends them to the
# machine's shared timing log (tools/timings.py, tool `build`, lane the
# board's [board] ota id). The port build splits into configure, compile,
# link and image (elf2image, the merged image, the size checks) from its own
# output when that output is not a terminal; on a terminal it stays one
# `port` phase, so ninja keeps its one status line.
MOYBYTE_T0=""
MOYBYTE_PHASE=""
MOYBYTE_PHASE_T=0
MOYBYTE_PHASES=()

moybyte_dur() {                 # moybyte_dur MS -> 3.2s / 14m32s
  local ms="$1"
  if [ "${ms}" -lt 60000 ]; then
    printf '%d.%ds' $(( ms / 1000 )) $(( ms % 1000 / 100 ))
  else
    printf '%dm%02ds' $(( ms / 60000 )) $(( ms % 60000 / 1000 ))
  fi
}

moybyte_phase() {               # moybyte_phase NAME [START_US]
  [ -n "${MOYBYTE_T0}" ] || return 0
  local now="${2:-${EPOCHREALTIME//[.,]/}}" ms
  if [ -n "${MOYBYTE_PHASE}" ]; then
    ms=$(( (now - MOYBYTE_PHASE_T) / 1000 ))
    MOYBYTE_PHASES+=("${MOYBYTE_PHASE}=${ms}")
    echo "== time: ${MOYBYTE_PHASE} $(moybyte_dur "${ms}")"
  fi
  MOYBYTE_PHASE="$1"
  MOYBYTE_PHASE_T="${now}"
}

# "HITS MISSES" from ccache's counters, nothing without ccache.
moybyte_ccache_counts() {
  command -v ccache >/dev/null 2>&1 || return 0
  ccache --print-stats 2>/dev/null | awk '
    $1 == "direct_cache_hit" || $1 == "preprocessed_cache_hit" { h += $2 }
    $1 == "cache_miss" { m += $2 }
    END { if (NR) print h + 0, m + 0 }'
}

# ONE ESP32 BUILD CONFIGURES AT A TIME on this machine. Every build's CMake
# configure runs the component manager over its one git cache
# (~/.cache/Espressif/ComponentManager), and two configuring at once race on
# its index.lock ("Unable to create index.lock: File exists": two P4s
# 2026-09-22, the T-Deck and a P4 2026-10-03). So the configure -- `make
# submodules` and the port build up to its first finished step -- holds an
# flock under ~/.cache/moybyte (MOYBYTE_LOCK_DIR overrides) that every
# checkout's builds share, and the compile and link run beside other builds.
# The wait prints as the `lock` phase. No flock(1), no lock.
moybyte_configure_lock() {
  command -v flock >/dev/null 2>&1 || return 0
  local dir="${MOYBYTE_LOCK_DIR:-${HOME}/.cache/moybyte}"
  mkdir -p "${dir}"
  exec {MOYBYTE_LOCK_FD}>"${dir}/esp-configure.lock"
  flock "${MOYBYTE_LOCK_FD}"
}

# Release it. Safe twice, and from the phase watcher's subshell: an flock
# belongs to the open file, which the subshell shares.
moybyte_configure_unlock() {
  [ -n "${MOYBYTE_LOCK_FD:-}" ] || return 0
  flock -u "${MOYBYTE_LOCK_FD}" 2>/dev/null || true
}

# The port build's stdout, passed through, with the moment each phase starts
# written to $1 as "NAME START_US" lines (this runs in a pipeline's subshell,
# so the marks come back through the file). Off a terminal ninja prints a
# step's line when the step FINISHES, so: configure lasts until the first
# finished step (a CMake re-run, "[0/1]", prints as it starts and is inside
# it); the link starts at the last step finished before the app's
# "Linking CXX executable micropython.elf" line, which is the link's end and
# the image steps' start.
moybyte_phase_watch() {
  local line now last="" compiling="" linked=""
  : > "$1"
  while IFS= read -r line || [ -n "${line}" ]; do
    printf '%s\n' "${line}"
    [ -z "${linked}" ] || continue
    now="${EPOCHREALTIME//[.,]/}"
    case "${line}" in
      *'Linking CXX executable micropython.elf')
        [ -z "${last}" ] || echo "link ${last}" >> "$1"
        echo "image ${now}" >> "$1"
        linked=1 ;;
      '['[1-9]*'/'*']'*)
        if [ -z "${compiling}" ]; then
          echo "compile ${now}" >> "$1"
          compiling=1
          moybyte_configure_unlock
        fi
        last="${now}" ;;
    esac
  done
}

moybyte_build_times() {         # the EXIT trap of a timed build: $1 its status
  local rc="$1" total p lane cc0 cc1 hits="" misses="" args=() status=ok
  moybyte_phase end
  total=$(( (${EPOCHREALTIME//[.,]/} - MOYBYTE_T0) / 1000 ))
  lane="$(sed -n 's/^ota *= *"\([^"]*\)".*/\1/p' "${MOYBYTE_BUILD_DIR}/board.toml" 2>/dev/null | head -1 || true)"
  lane="${lane:-$(basename "${MOYBYTE_BUILD_DIR}")}"
  [ "${rc}" = "0" ] || status=fail
  echo "== build times (${lane}, ${status}):"
  for p in "${MOYBYTE_PHASES[@]}"; do
    printf '   %9s  %s\n' "$(moybyte_dur "${p#*=}")" "${p%%=*}"
    args+=("${lane}/${p%%=*}=$(( ${p#*=} / 1000 )).$(( ${p#*=} % 1000 / 100 ))")
  done
  cc0="${MOYBYTE_CCACHE0}"
  cc1="$(moybyte_ccache_counts)"
  if [ -n "${cc0}" ] && [ -n "${cc1}" ]; then
    hits=$(( ${cc1% *} - ${cc0% *} ))
    misses=$(( ${cc1#* } - ${cc0#* } ))
    printf '   ccache: %s hits, %s misses (machine-wide, over this build)\n' "${hits}" "${misses}"
  fi
  printf '   %9s  total\n' "$(moybyte_dur "${total}")"
  "${BUILD_PYTHON:-python3}" "${REPO_ROOT}/tools/timings.py" add --tool build \
    --status "${status}" ${hits:+--ccache "${hits},${misses}"} \
    "${lane}=$(( total / 1000 )).$(( total % 1000 / 100 ))" "${args[@]}" || true
}

# Write stdin to $1 unless $1 already holds exactly it. Every generated file a
# build compiles is judged by its mtime (ninja, makemanifest), so rewriting the
# same text recompiles and relinks an image nothing changed in.
moybyte_write_if_changed() {
  local path="$1" tmp
  tmp="$(mktemp "${path}.XXXXXX")"
  cat > "${tmp}"
  chmod a+r "${tmp}"
  if cmp -s "${tmp}" "${path}"; then
    rm -f "${tmp}"
  else
    mv -f "${tmp}" "${path}"
  fi
}

# Sets BUILD_PYTHON: the venv python when there is one (same interpreter the
# tests run), else the system python3. tools/board_config.py is stdlib-only ON
# PURPOSE (see its docstring): a board must be buildable on nothing but the
# system python3, without `make setup`. MOYBYTE_BUILD_PYTHON overrides.
moybyte_resolve_build_python() {
  BUILD_PYTHON="${MOYBYTE_BUILD_PYTHON:-}"
  if [ -z "${BUILD_PYTHON}" ]; then
    if [ -x "${REPO_ROOT}/.venv/bin/python" ]; then
      BUILD_PYTHON="${REPO_ROOT}/.venv/bin/python"
    else
      BUILD_PYTHON="python3"
    fi
  fi
}

# Mainline MicroPython at MPY_TAG in MPY_DIR: cloned when absent, and a warm
# tree whose commit is not the tag's is reset to stock MPY_TAG (the patchers
# below are idempotent from stock) or the build fails -- tools/mpy_tree.sh says
# how and why. A no-op, and silent, when the tree is already at the tag.
moybyte_clone_micropython() {
  bash "${REPO_ROOT}/tools/mpy_tree.sh" "${MPY_DIR}" "${MPY_TAG}"
}

# The release an ESP-IDF checkout at $1 is, as `vX.Y.Z`, read from its
# tools/cmake/version.cmake (a `--depth 1` clone holds no tag to describe).
# Prints nothing when $1 is not a checkout.
moybyte_idf_version() {
  local f="$1/tools/cmake/version.cmake"
  [ -f "${f}" ] || return 0
  awk -F'[( )]' '/^set\(IDF_VERSION_(MAJOR|MINOR|PATCH) /{v[$2]=$3}
    END{print "v" v["IDF_VERSION_MAJOR"] "." v["IDF_VERSION_MINOR"] "." v["IDF_VERSION_PATCH"]}' "${f}"
}

# MicroPython v1.28's ports/esp32/network_wlan.c pins the size of ESP-IDF's
# wifi_auth_mode_t with a static assertion that predates ESP-IDF v5.5.6, which
# appended WIFI_AUTH_UNKNOWN (WIFI_AUTH_MAX 17 -> 18). The constants table the
# assertion guards ends before it, so on v5.5.6 the assertion takes 18, and 17
# too: a P4 compiles the enum from esp_wifi_remote's own v5.5 copy. Run by
# moybyte_setup_idf for every board. A no-op on a tree already edited, and a
# FAILURE when the line changed shape. Reads MPY_DIR.
moybyte_mpy_wlan_auth_max() {
  local f="${MPY_DIR}/ports/esp32/network_wlan.c"
  [ -f "${f}" ] || return 0
  grep -q "Moybyte: ESP-IDF v5.5.6 appends WIFI_AUTH_UNKNOWN" "${f}" && return 0
  local old='#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)'
  if [ "$(grep -cF -- "${old}" "${f}")" != "2" ] \
     || ! grep -q '^_Static_assert(WIFI_AUTH_MAX == 17, ' "${f}"; then
    echo "!! network_wlan.c's WIFI_AUTH_MAX assertion changed shape" >&2
    exit 1
  fi
  awk -v old="${old}" '
    !done && $0 == old { getline nxt
      if (nxt ~ /^_Static_assert\(WIFI_AUTH_MAX == 17, /) {
        print "// Moybyte: ESP-IDF v5.5.6 appends WIFI_AUTH_UNKNOWN (tools/esp32_build_lib.sh)."
        print "#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 6)"
        print "_Static_assert(WIFI_AUTH_MAX == 17 || WIFI_AUTH_MAX == 18, \"Synchronize WIFI_AUTH_XXX constants with the ESP-IDF. Look at esp-idf/components/esp_wifi/include/esp_wifi_types_generic.h\");"
        print "#elif ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)"
        print nxt; done = 1; next }
      print; print nxt; next }
    { print }' "${f}" > "${f}.moy" && mv "${f}.moy" "${f}"
  grep -q "Moybyte: ESP-IDF v5.5.6 appends WIFI_AUTH_UNKNOWN" "${f}" || {
    echo "!! network_wlan.c's WIFI_AUTH_MAX assertion did not take the edit" >&2
    exit 1
  }
  echo "== patched ports/esp32/network_wlan.c: WIFI_AUTH_MAX of ESP-IDF v5.5.6"
}

# MicroPython v1.28's USB-Serial/JTAG console (ports/esp32/usb_serial_jtag.c)
# enables the start-of-frame interrupt and clears it in an ISR that does
# nothing else with it, once a millisecond. ESP-IDF v5.5.6's console VFS
# writes and reads only while its connection monitor saw that raw bit in the
# last tick, so with the ISR clearing it first every C printf on the console
# was dropped (the kernel's "interrupted -> REPL", a stop's error line, every
# ESP_LOG). The edit leaves the SOF interrupt off; nothing in the port reads
# it. Run by moybyte_setup_idf for every board. A no-op on a tree already
# edited, and a FAILURE when the line changed shape. Reads MPY_DIR.
moybyte_mpy_usj_sof() {
  local f="${MPY_DIR}/ports/esp32/usb_serial_jtag.c"
  [ -f "${f}" ] || return 0
  grep -q "Moybyte: no SOF interrupt" "${f}" && return 0
  local old='        USB_SERIAL_JTAG_INTR_SOF | USB_SERIAL_JTAG_INTR_SERIAL_IN_EMPTY);'
  if [ "$(grep -cxF -- "${old}" "${f}")" != "1" ]; then
    echo "!! usb_serial_jtag.c's interrupt enable changed shape" >&2
    exit 1
  fi
  awk -v old="${old}" '
    $0 == old {
      print "        USB_SERIAL_JTAG_INTR_SERIAL_IN_EMPTY);"
      print "    // Moybyte: no SOF interrupt: ESP-IDF v5.5.6'"'"'s console VFS reads its raw bit"
      print "    // (tools/esp32_build_lib.sh, moybyte_mpy_usj_sof)."
      next }
    { print }' "${f}" > "${f}.moy" && mv "${f}.moy" "${f}"
  grep -q "Moybyte: no SOF interrupt" "${f}" || {
    echo "!! usb_serial_jtag.c's interrupt enable did not take the edit" >&2
    exit 1
  }
  echo "== patched ports/esp32/usb_serial_jtag.c: the SOF interrupt stays off"
}

# MicroPython v1.28's USB-Serial/JTAG write waits up to 200 ms for room in
# the 64-byte FIFO before it calls the terminal gone, spinning on the task that
# printed. A host with the port open asks for the FIFO (an IN token on the
# serial endpoint) every USB frame; one with the cable in and the port closed
# asks nothing, so the first line printed after a monitor let go stalled its
# printer 200 ms: the frame loop's own "power save" line stopped a running
# cart's frame that long when the ladder dimmed (#66). The edit gives up once
# no IN token has come for MOYBYTE_USJ_ASKED_US, and still waits the 200 ms
# for a host that keeps asking. It reads the clock before the token and the
# FIFO after both, and gives up only on a FIFO still full: the printing task
# preempted past the bound (a compiled run's 12 ms call on its core, the Wi-Fi
# driver's tasks) finds the room the host made meanwhile. A give-up latches
# the terminal gone, and every later full FIFO drops the rest of its line, so
# a bound read across a preemption cut the dev channel's long replies
# mid-line (the Guition S3's `state` under a compiled run, 2026-12-19). Run by
# moybyte_setup_idf for every board. A no-op on a tree already edited, a tree
# that took the edit's first form (its marker "a closed port asks nothing")
# takes this one in its place, and a FAILURE when the loop changed shape.
# Reads MPY_DIR.
MOYBYTE_USJ_ASKED_US=3000
moybyte_mpy_usj_tx() {
  local f="${MPY_DIR}/ports/esp32/usb_serial_jtag.c"
  [ -f "${f}" ] || return 0
  grep -q "Moybyte: a port no host asks" "${f}" && return 0
  python3 - "${f}" "${MOYBYTE_USJ_ASKED_US}" <<'PY' || exit 1
import sys
p, us = sys.argv[1], sys.argv[2]
s = open(p).read()
TOKEN = "USB_SERIAL_JTAG_INTR_TOKEN_REC_IN_EP1"
LOOP = "        while (!usb_serial_jtag_ll_txfifo_writable()) {\n"
GIVE = "            if (!terminal_connected || now_tick > (start_tick + pdMS_TO_TICKS(200))) {\n"
FIRST_HEAD = (
    "        // Moybyte: a closed port asks nothing: no IN token for %s us and the\n"
    "        // terminal is gone (tools/esp32_build_lib.sh, moybyte_mpy_usj_tx).\n"
    "        usb_serial_jtag_ll_clr_intsts_mask(%s);\n"
    "        mp_uint_t asked = mp_hal_ticks_us();\n" % (us, TOKEN))
FIRST_WAIT = (
    "            if (usb_serial_jtag_ll_get_intraw_mask() & %s) {\n"
    "                usb_serial_jtag_ll_clr_intsts_mask(%s);\n"
    "                asked = mp_hal_ticks_us();\n"
    "            }\n"
    "            if (!terminal_connected || mp_hal_ticks_us() - asked > %s\n"
    "                || now_tick > (start_tick + pdMS_TO_TICKS(200))) {\n" % (TOKEN, TOKEN, us))
HEAD = (
    "        // Moybyte: a port no host asks: no IN token for %s us and the FIFO\n"
    "        // still full, and the terminal is gone (tools/esp32_build_lib.sh,\n"
    "        // moybyte_mpy_usj_tx).\n"
    "        usb_serial_jtag_ll_clr_intsts_mask(%s);\n"
    "        mp_uint_t asked = mp_hal_ticks_us();\n" % (us, TOKEN))
WAIT = (
    "            mp_uint_t now_us = mp_hal_ticks_us();\n"
    "            if (usb_serial_jtag_ll_get_intraw_mask() & %s) {\n"
    "                usb_serial_jtag_ll_clr_intsts_mask(%s);\n"
    "                asked = now_us;\n"
    "            }\n"
    "            if ((!terminal_connected || now_us - asked > %s\n"
    "                 || now_tick > (start_tick + pdMS_TO_TICKS(200)))\n"
    "                && !usb_serial_jtag_ll_txfifo_writable()) {\n" % (TOKEN, TOKEN, us))
if s.count(FIRST_HEAD) == 1 and s.count(FIRST_WAIT) == 1:
    s = s.replace(FIRST_HEAD, "").replace(FIRST_WAIT, GIVE)
if s.count(LOOP) != 1 or s.count(GIVE) != 1:
    sys.exit("!! usb_serial_jtag.c's transmit wait changed shape")
s = s.replace(LOOP, HEAD + LOOP).replace(GIVE, WAIT)
open(p, "w").write(s)
PY
  grep -q "Moybyte: a port no host asks" "${f}" || {
    echo "!! usb_serial_jtag.c's transmit wait did not take the edit" >&2
    exit 1
  }
  echo "== patched ports/esp32/usb_serial_jtag.c: a port no host asks is not waited on"
}

# Pick the ESP-IDF checkout for this build into IDF_DIR: an explicit IDF_DIR
# wins, then the first of the candidates $1..$n that exists (they are ~600MB
# and one release, so a board reuses its sibling's), then a clone of
# MOYBYTE_IDF_VER into ${BUILD_DIR}/esp-idf. Whichever it picks must BE
# MOYBYTE_IDF_VER, or the build stops and names it: a warm checkout at another
# release would otherwise compile, with the patches below cut against the
# wrong sources, and nothing would say so. The fix is to move that checkout
# aside; the owning board's next build clones the pinned release.
moybyte_resolve_idf() {
  if [ -z "${IDF_DIR:-}" ]; then
    local cand
    for cand in "$@"; do
      if [ -f "${cand}/export.sh" ]; then IDF_DIR="${cand}"; break; fi
    done
  fi
  if [ -z "${IDF_DIR:-}" ]; then
    IDF_DIR="${BUILD_DIR}/esp-idf"
    if [ ! -f "${IDF_DIR}/export.sh" ]; then
      echo "== cloning esp-idf ${MOYBYTE_IDF_VER}"
      git clone --depth 1 -b "${MOYBYTE_IDF_VER}" --recursive --shallow-submodules \
        https://github.com/espressif/esp-idf "${IDF_DIR}" || return 1
    fi
  fi
  local have
  have="$(moybyte_idf_version "${IDF_DIR}")"
  if [ "${have}" != "${MOYBYTE_IDF_VER}" ]; then
    echo "!! ${IDF_DIR} is ESP-IDF ${have:-of no known release}; this build needs ${MOYBYTE_IDF_VER}." >&2
    echo "!! Move it aside: the board that owns it clones ${MOYBYTE_IDF_VER} on its next build." >&2
    return 1
  fi
}

# Resolve (moybyte_resolve_idf, over the candidates $2..$n) and activate
# ESP-IDF for $1 (the idf.py target, e.g. esp32s3).
#
# The toolchains + IDF python env live in ~/.espressif, OUTSIDE the esp-idf
# tree: a runner can have the tree (restored .build cache) but not the tools
# (evicted ~/.espressif cache), and a machine can hold another release's
# compiler for this chip, or this release's for another chip only (the P4's
# build installs the RISC-V one; an S3 build after it needs Xtensa). export.sh
# can NOT be trusted to report either -- it ends in an unconditional
# `return 0` (only its inner activate.py fails) and puts idf.py on PATH while
# the chip's compiler is missing -- so probe the real outcome (idf.py AND the
# chip's compiler on PATH) and self-heal with the official installer.
moybyte_idf_compiler() {
  case "$1" in
    esp32|esp32s2|esp32s3) echo "xtensa-$1-elf-gcc" ;;
    *) echo "riscv32-esp-elf-gcc" ;;
  esac
}

# MicroPython v1.28's py/makeqstrdefs.py writes a source's split (its qstrs,
# its module registrations, its root pointers) only where the source has
# some, so a source that stops having any keeps its old split, and the build
# collects it: a module a define now compiles out (native/moy_net/moy_lora.h's
# THE IMAGE) stays registered in a warm build, and the link fails on its
# missing object. The edit removes the split of each source the preprocessed
# file names that yields none in any of its stretches (a source included into
# another is several); one that yields some is written as before. Run by
# moybyte_setup_idf for every board. A no-op on a tree already edited, and a
# FAILURE when the code changed shape. Reads MPY_DIR.
moybyte_mpy_stale_split() {
  local f="${MPY_DIR}/py/makeqstrdefs.py"
  [ -f "${f}" ] || return 0
  grep -q "Moybyte: a source with nothing left" "${f}" && return 0
  python3 - "${f}" <<'PY' || exit 1
import sys
p = sys.argv[1]
s = open(p).read()
edits = (
    ("""def write_out(fname, output):
    if output:
""", """_MET, _HAD = set(), set()  # Moybyte: a source with nothing left loses its split


def _split_path(fname):
    for m, r in [("/", "__"), ("\\\\", "__"), (":", "@"), ("..", "@@")]:
        fname = fname.replace(m, r)
    return args.output_dir + "/" + fname + "." + args.mode


def write_out(fname, output):
    if fname is not None:
        _MET.add(fname)
        if output:
            _HAD.add(fname)
    if output:
"""),
    ("""    if last_fname:
        write_out(last_fname, output)
    return ""
""", """    if last_fname:
        write_out(last_fname, output)
    for fname in _MET - _HAD:
        if os.path.exists(_split_path(fname)):
            os.remove(_split_path(fname))
    return ""
"""),
)
for old, new in edits:
    if s.count(old) != 1:
        sys.exit("!! makeqstrdefs.py's split changed shape")
    s = s.replace(old, new)
open(p, "w").write(s)
PY
  echo "== patched py/makeqstrdefs.py: a source with nothing left loses its split"
}

moybyte_setup_idf() {
  local chip="$1"; shift
  moybyte_resolve_idf "$@" || exit 1
  echo "== using ESP-IDF ${MOYBYTE_IDF_VER} at ${IDF_DIR}"
  moybyte_mpy_wlan_auth_max
  moybyte_mpy_usj_sof
  moybyte_mpy_stale_split
  moybyte_mpy_usj_tx
  local cc
  cc="$(moybyte_idf_compiler "${chip}")"
  set +u
  # shellcheck disable=SC1091
  source "${IDF_DIR}/export.sh" >/dev/null 2>&1 || true
  if ! command -v idf.py >/dev/null 2>&1 || ! command -v "${cc}" >/dev/null 2>&1; then
    echo "== ESP-IDF tools for ${chip} missing (fresh runner / evicted cache / new release): running install.sh ${chip}"
    "${IDF_DIR}/install.sh" "${chip}"
    # shellcheck disable=SC1091
    source "${IDF_DIR}/export.sh" >/dev/null
    command -v idf.py >/dev/null 2>&1 || { echo "!! idf.py still missing after install.sh" >&2; exit 1; }
    command -v "${cc}" >/dev/null 2>&1 || { echo "!! ${cc} still missing after install.sh" >&2; exit 1; }
  fi
  set -u
  moybyte_toolchain_guard "${cc}"
  moybyte_ccache
  moybyte_phase patches
}

# The namespace the board image's compiler cache keeps its entries in
# (moybyte_ccache); a change in how the image compiles names a new one.
MOYBYTE_IMAGE_CCACHE_NAMESPACE=moybyte-tree-relative

# What a board's build trees were configured with: the ESP-IDF tree, the
# chip's compiler and the machine's own C compiler (mpy-cross's), by path, and
# in the image the base ccache rewrites paths against,
# stamped in ${BUILD_DIR}/.toolchain. A build in the board image and one on
# this machine's toolchain (MOYBYTE_BUILD_NATIVE=1) differ in all three, and a
# CMake cache, or an mpy-cross linked against the other's C library, does not
# survive the move: on a change every configured tree under BUILD_DIR goes
# (each CMakeCache.txt's directory, and mpy-cross's build), the sources stay.
# Reads BUILD_DIR MPY_DIR IDF_DIR.
moybyte_toolchain_guard() {
  local key stamp="${BUILD_DIR}/.toolchain" d
  # The IDF's Python environment too: a configured tree names the one it was
  # configured with, and idf.py refuses another ("run fullclean"), which is
  # what a board image whose Python moved (3.10 to 3.11) gives a tree it did
  # not configure.
  key="$(readlink -f "${IDF_DIR}") $(command -v "$1") $(command -v cc || true)"
  key="${key} python=${IDF_PYTHON_ENV_PATH:-$(command -v python3 || true)}"
  # In the image, also how ccache names a source and the namespace its
  # entries are kept in (moybyte_ccache): objects compiled under another base
  # keep that naming, which ninja cannot see.
  [ -z "${MOYBYTE_IN_IMAGE:-}" ] || key="${key} ccache-base=tree ccache-namespace=${MOYBYTE_IMAGE_CCACHE_NAMESPACE}"
  # And our patches to the ESP-IDF tree: a board image made for other patches
  # holds other sources, older or newer, and ninja goes by their times.
  key="${key} idf-patches=$({ cat "${REPO_ROOT:-}"/patches/*.patch "${REPO_ROOT:-}/tools/esp32_idf_patches.sh" 2>/dev/null || true; } | sha256sum | cut -c1-12)"
  if [ -f "${stamp}" ] && [ "$(cat "${stamp}")" != "${key}" ]; then
    echo "== the toolchain moved (${key}): its configured build trees start again"
    while IFS= read -r d; do
      rm -rf "$(dirname "${d}")"
    done < <(find "${BUILD_DIR}" -name CMakeCache.txt -not -path '*/esp-idf/*' 2>/dev/null)
    rm -rf "${MPY_DIR}/mpy-cross/build"
  fi
  printf '%s\n' "${key}" > "${stamp}"
}

# One compiler cache for every checkout of this repository on this machine: the
# main checkout and each worktree (tools/worktree.py) build through ccache's
# one directory. Paths under the main checkout are hashed relative to the
# build directory (CCACHE_BASEDIR) and the build directory itself is not
# hashed (CCACHE_NOHASHDIR: only the ELF's debug info names it, never the
# .bin), so a worktree's first build reuses what another tree compiled. The
# IDF is named by the path the build was given (a worktree's link), not by
# the directory activate.py resolves it to, so its sources sit at the same
# relative place from every tree's build. Local only: CI sets its own
# IDF_CCACHE_ENABLE and keeps its cache per board. Each setting the caller
# made wins.
#
# In the board image every compile goes through ccache, CI or not, with the
# tree itself as its base: ccache compiles with the paths it rewrites
# relative, so a build that went through it and one that did not would name
# their sources differently, and the image (which carries its ELF's digest)
# with them. Every tree has the same layout, so a worktree's first build
# still reuses what another compiled. The directory is not hashed, so an
# object compiled under another base would come back naming its sources as
# that compile did: the image's entries are a namespace of their own, never
# hit by a compile of another shape. MOYBYTE_CCACHE_DIR names a cache of its
# own (tools/repro_check.py's, empty, so each build compiles everything).
moybyte_ccache() {
  if [ -n "${MOYBYTE_IN_IMAGE:-}" ]; then
    export IDF_CCACHE_ENABLE=1 CCACHE_BASEDIR="${REPO_ROOT}" CCACHE_NOHASHDIR=1 \
      CCACHE_NAMESPACE="${MOYBYTE_IMAGE_CCACHE_NAMESPACE}"
    [ -z "${MOYBYTE_CCACHE_DIR:-}" ] || export CCACHE_DIR="${MOYBYTE_CCACHE_DIR}"
    export IDF_PATH="${IDF_DIR}"
    return 0
  fi
  [ -z "${CI:-}" ] || return 0
  command -v ccache >/dev/null 2>&1 || return 0
  local common
  common="$(git -C "${REPO_ROOT}" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || return 0
  export IDF_CCACHE_ENABLE="${IDF_CCACHE_ENABLE:-1}"
  export CCACHE_BASEDIR="${CCACHE_BASEDIR:-$(dirname "${common}")}"
  export CCACHE_NOHASHDIR="${CCACHE_NOHASHDIR:-1}"
  export IDF_PATH="${IDF_DIR}"
}

# Append an IDF component to the esp32 port's IDF_COMPONENTS list (idempotent).
# USER_C_MODULES is skipped during idf.py's early-expansion phase -- exactly
# when REQUIRES are collected -- so appending IDF_COMPONENTS from a usermod
# cmake can never work; the port's own list is the only place. Reads MPY_DIR.
moybyte_idf_component() {
  local comp="$1"
  local common_cmake="${MPY_DIR}/ports/esp32/esp32_common.cmake"
  if ! grep -q "^    ${comp}\$" "${common_cmake}"; then
    sed -i "/^list(APPEND IDF_COMPONENTS\$/a\\    ${comp}" "${common_cmake}"
    echo "== patched esp32_common.cmake: added ${comp} to IDF_COMPONENTS"
  fi
}

# Un-static esp_native_code_free_all (#66) so a cart-compile miss can reclaim
# the @micropython.native exec arena (otherwise grow-only until soft reset).
# moy_gfx binds it as a weak symbol, so builds work either way; the kernel's
# teardown links against it on every board. A P4's port defines no commit (its
# native code stays in the gc heap), so there the list stays empty. Reads
# MPY_DIR, REPO_ROOT.
moybyte_patch_native_code_free() {
  if ! grep -q "moybyte_native_code_free" "${MPY_DIR}/ports/esp32/mpconfigport.h"; then
    echo "== applying native-code-free patch (#66)"
    patch -d "${MPY_DIR}" -p1 < "${REPO_ROOT}/patches/esp32_native_code_free.patch"
  fi
}

# A Python cart's machine code in PSRAM, run through the ESP32-S3's I-bus alias
# of the page, so the auto-native compile takes no internal SRAM (the radio's).
# tools/patch_native_code_psram.py is the patch and why; all-or-nothing,
# idempotent. An ESP32-S3 with PSRAM takes it; a P4 declines it (its port
# commits nothing: the code stays in the gc heap, PSRAM there) and a board
# without PSRAM declines it.
moybyte_patch_native_code_psram() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_native_code_psram.py" "${MPY_DIR}" || exit 1
}

# A board built with MOY_CODE_SAVE (#320) saves its compiles with the
# save fields on RAM-compiled code alone, its frozen code's records as they
# were. tools/patch_code_save.py is the patch and why; all-or-nothing,
# idempotent, inert where MOY_CODE_SAVE is not defined. After
# moybyte_patch_native_lines, whose text it edits.
moybyte_patch_code_save() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_code_save.py" "${MPY_DIR}" || exit 1
}

# A native function's code in the code area runs where it lies (the board's
# MP_PLAT_EXEC_ROM, moy_code_exec), and the saver starts each one's code
# 4-byte aligned. tools/patch_native_in_place.py is the patch and why;
# all-or-nothing, idempotent. The boards that save their compiles take it.
moybyte_patch_native_in_place() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_native_in_place.py" "${MPY_DIR}" || exit 1
}

# A P4's I-caches let go of each new native function's range before it runs:
# the code runs from the gc block the emitter assembled it in, which other
# code may have run from. tools/patch_native_code_icache.py is the patch and
# why; all-or-nothing, idempotent. A P4 takes it; an S3 (its commit does the
# cache work) and the C3 (its code runs from uncached internal SRAM) decline it.
moybyte_patch_native_code_icache() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_native_code_icache.py" "${MPY_DIR}" || exit 1
}

# REPR_C unboxed floats (#66). REPR_A boxes every float RESULT in 16 bytes of
# heap (~73KB/frame measured in sakura), and the heap-wrap gc collect that
# follows is a 130-175ms visible hitch. A GUARDED SED rather than a context
# diff, so it survives the line moving between MicroPython releases -- and the
# guard matters more than the edit, because a silent no-op here is a board that
# quietly runs boxed floats again with nothing naming the cause. Reads MPY_DIR.
#
# Per-board, and OPT-IN: a board that does not call this declines it in its own
# build.sh, in writing, the way board.toml's denials carry a `why`.
moybyte_patch_repr_c() {
  local h="${MPY_DIR}/ports/esp32/mpconfigport.h"
  if ! grep -q "MICROPY_OBJ_REPR_C" "${h}"; then
    sed -i 's|^#define MICROPY_OBJ_REPR  *(MICROPY_OBJ_REPR_A)|#define MICROPY_OBJ_REPR                    (MICROPY_OBJ_REPR_C) /* Moybyte #66: unboxed 30-bit floats */|' \
      "${h}"
    grep -q "MICROPY_OBJ_REPR_C" "${h}" || {
      echo "!! REPR_C patch did not apply -- mpconfigport.h's MICROPY_OBJ_REPR line changed shape" >&2
      exit 1
    }
    echo "== patched mpconfigport.h: MICROPY_OBJ_REPR_C (#66)"
  fi
}

# The map-lookup cache's slot index, re-aimed for REPR_C (#77). py/map.c
# picks the slot as `index >> 2` -- "shift down by two to remove the tag
# bits", which is REPR_A's qstr layout `(q << 2) | 2`. REPR_C tags a qstr as
# `(q << 4) | 6` (py/obj.h), so after `>> 2` the two low bits are constant for
# EVERY qstr key and the 128-slot cache offers attribute, global and method
# lookups 32 slots; a gc-block pointer key (16-byte blocks) reaches the same
# 32. Shifting by the width of the tag REPR_C actually uses gives all 128 back
# for no RAM at all. Small-int keys fold 8-to-1 in exchange, which is a
# false-negative hint that falls through to the normal probe, on the rarest
# key kind. On its own this measured NULL on three boards; it pays together
# with the larger table each console board's mpconfigboard.h declares.
#
# A consequence of REPR_C and REFUSED without it: a REPR_A board (the Zero
# declines REPR_C) is right at 2 and would be four times WORSE at 4, so this
# checks that moybyte_patch_repr_c has run on the tree first. Same
# guarded-sed shape, and the same reason the guard is the point. Reads
# MPY_DIR.
moybyte_patch_map_cache_for_repr_c() {
  local f="${MPY_DIR}/py/map.c"
  grep -q "MICROPY_OBJ_REPR_C" "${MPY_DIR}/ports/esp32/mpconfigport.h" || {
    echo "!! map-cache shift refused -- this tree is not REPR_C (call moybyte_patch_repr_c first, or decline both)" >&2
    exit 1
  }
  if ! grep -q "Moybyte: REPR_C tags a qstr" "${f}"; then
    sed -i 's|^#define MAP_CACHE_OFFSET(index) ((((uintptr_t)(index)) >> 2) % MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE)$|#define MAP_CACHE_OFFSET(index) ((((uintptr_t)(index)) >> 4) % MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE) /* Moybyte: REPR_C tags a qstr in 4 bits, not 2 */|' \
      "${f}"
    grep -q "Moybyte: REPR_C tags a qstr" "${f}" || {
      echo "!! map-cache shift patch did not apply -- py/map.c's MAP_CACHE_OFFSET line changed shape" >&2
      exit 1
    }
    echo "== patched py/map.c: MAP_CACHE_OFFSET >> 4 for REPR_C"
  fi
}

# Size-class free-run hints for gc_alloc (#66). The stock allocator keeps one
# hint per heap area and a multi-block allocation never advances it, so each
# one re-walks every hole below the live frontier that is too small for it --
# 100-800 us a call on the S3 boards with a cart up. tools/patch_gc_run_hints.py
# is the patch and its own documentation: all-or-nothing, idempotent, and it
# refuses a tree whose lines changed shape. Independent of REPR_C.
moybyte_patch_gc_run_hints() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_run_hints.py" "${MPY_DIR}" || exit 1
}

# The gc meters: gc.pauses() (collections and their pause, for the PERF line)
# and gc.areas() (the split heap's areas and bytes held, for `heapcaps`); and
# the census's three reads, gc.area_map() (each area's range, held, used,
# largest free run), gc.growths() (every area added or freed, with the
# request that grew it) and gc.refs() (the heap blocks holding an address). tools/patch_gc_meters.py and tools/patch_gc_census.py
# are the patches and their own documentation: all-or-nothing, idempotent,
# independent of each other and of the run hints.
moybyte_patch_gc_meters() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_meters.py" "${MPY_DIR}" || exit 1
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_census.py" "${MPY_DIR}" || exit 1
}

# An equal-length slice store (`buf[a:b] = row`) moves the slice and nothing
# else: the stock no-grow path also memmoves the whole tail onto itself, a
# pass over the rest of the buffer per store -- ~2.2 ms a row into a 153 KB
# PSRAM bytearray on the P4. tools/patch_slice_store.py is the patch and the
# measurement: all-or-nothing, idempotent, and every other store unchanged.
# FatFS's long-name buffer a board's choice: the port's MICROPY_FATFS_ENABLE_LFN
# a default, so a re-entrant oofatfs (the store's lock, native/moy_store/
# moy_vol.h) can put it on the calling task's stack. tools/patch_fatfs_lfn.py
# is the patch; all-or-nothing, idempotent.
moybyte_patch_fatfs_lfn() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_fatfs_lfn.py" "${MPY_DIR}" || exit 1
}

# A FAT file's close is final: a VfsFat file whose close the card refused is
# closed all the same, so its finaliser never syncs it again into a directory
# slot another file has taken. tools/patch_fatfs_close.py is the patch;
# all-or-nothing, idempotent.
moybyte_patch_fatfs_close() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_fatfs_close.py" "${MPY_DIR}" || exit 1
}

# A FAT volume's names are text: FatFS answers and takes them as UTF-8, so a
# file named in any script lists under its name and opens by it, on FAT32
# and exFAT alike, and a name the console writes reads the same on a
# computer. tools/patch_fatfs_names.py is the patch; all-or-nothing,
# idempotent. Every board that carries FAT takes it.
moybyte_patch_fatfs_names() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_fatfs_names.py" "${MPY_DIR}" || exit 1
}

# A FAT rename the power cuts is finished at the next mount: FAT writes the new
# name before it takes the old one away, and a cut between the two leaves two
# names of one file, where removing one frees the other's bytes.
# tools/patch_fatfs_move.py is the patch; all-or-nothing, idempotent. Every
# board that carries FAT takes it.
moybyte_patch_fatfs_move() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_fatfs_move.py" "${MPY_DIR}" || exit 1
}

# A FAT folder whose cluster chain comes round on itself (a damaged card) ends
# with an error, where FatFS reads it until the folder has its greatest size
# with the card's volume held. tools/patch_fatfs_loop.py is the patch;
# all-or-nothing, idempotent. Every board that carries FAT takes it.
moybyte_patch_fatfs_loop() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_fatfs_loop.py" "${MPY_DIR}" || exit 1
}

# os.listdir of a FAT or littlefs folder that will not read to its end raises,
# where MicroPython ends the listing as if the folder held no more.
# tools/patch_listing_error.py is the patch; all-or-nothing, idempotent. Every
# board takes it.
moybyte_patch_listing_error() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_listing_error.py" "${MPY_DIR}" || exit 1
}

# No @micropython.native, viper or native .mpy, on a board that runs no cart:
# tools/patch_no_native_emit.py is the patch; all-or-nothing, idempotent. The
# Zeros take it.
moybyte_patch_no_native_emit() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_no_native_emit.py" "${MPY_DIR}" || exit 1
}

# A native function raises where bytecode raises, and names its line: a cart
# function that reads an unbound local (a global it forgot to declare) raises
# NameError instead of faulting the board on a NULL object, and an error in
# one names its line on the console's error panel as the host does.
# tools/patch_native_lines.py is the patch and its cost; all-or-nothing,
# idempotent.
moybyte_patch_native_lines() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_native_lines.py" "${MPY_DIR}" || exit 1
}

# A socket's waits are seen by the runaway watch, and a name's lookup runs off
# the task watchdog. tools/patch_socket_wait.py is the patch; all-or-nothing,
# idempotent.
moybyte_patch_socket_wait() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_socket_wait.py" "${MPY_DIR}" || exit 1
}

moybyte_patch_slice_store() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_slice_store.py" "${MPY_DIR}" || exit 1
}

# The stack check keeps a reserve under a task's deepest Python frame for the
# C that frame calls: a recursion at its limit raises with room for the
# exception to be printed, a collect and a store read, where the port's margin
# left the VM task about 100 bytes and the board reset on a stack overflow.
# tools/patch_stack_margin.py is the patch and the measurements;
# all-or-nothing, idempotent. Every board takes it.
moybyte_patch_stack_margin() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_stack_margin.py" "${MPY_DIR}" || exit 1
}

# A hash map grows while a quarter of its slots are still free: stock grows
# one only when it is full, and a lookup that misses walks the probe to an
# empty slot, so every method call on a crowded instance (and every builtin
# a crowded module names) reads most of a table first. tools/patch_map_load.py
# is the patch and the measurement: all-or-nothing, idempotent; tables of
# twelve slots and under keep the stock rule. Costs heap on every map above
# that, so a board without a frame loop declines it.
moybyte_patch_map_load() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_map_load.py" "${MPY_DIR}" || exit 1
}

# An attribute deleted lets go of what it held: stock leaves the value in the
# table's slot, where the collector keeps it and all it reaches.
# tools/patch_attr_del.py is the patch: all-or-nothing, idempotent. Every
# board takes it.
moybyte_patch_attr_del() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_attr_del.py" "${MPY_DIR}" || exit 1
}

# An immediate object past True is a world's actor (native/moy_world): a value
# with no memory of its own. tools/patch_actor_value.py is the patch:
# all-or-nothing, idempotent, one branch of the type lookup. A board that
# runs no carts has no world and declines it.
moybyte_patch_actor_value() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_actor_value.py" "${MPY_DIR}" || exit 1
}

# An extensible built-in (`json`, `array`, `time`, ...) is entered in
# sys.modules once an import has found it: stock searches every sys.path entry
# for the name on EVERY import of it, 24 ms a miss on a T-Deck.
# tools/patch_import_cache.py is the patch and the measurement: all-or-nothing,
# idempotent, and the first import of a name still searches the path.
moybyte_patch_import_cache() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_import_cache.py" "${MPY_DIR}" || exit 1
}

# The firmware's qstr pools sorted and searched by hash: every str the
# interpreter makes asks whether its text is interned, and stock bisects some
# 19,000 frozen strings in flash with strncmp to say no.
# tools/patch_qstr_hash_order.py is the patch and the measurement:
# all-or-nothing, idempotent, no RAM.
moybyte_patch_qstr_hash_order() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_qstr_hash_order.py" "${MPY_DIR}" || exit 1
}

# A map lookup finds a name's hash in internal RAM: stock reads it from the
# pools, in flash for the firmware's names, on every lookup the position cache
# does not answer. tools/patch_qstr_hash_near.py is the patch and the
# measurement: all-or-nothing, idempotent. The table is MOY_QSTR_HASHES places
# of three bytes in internal SRAM, which the board's mpconfigboard.h sets.
moybyte_patch_qstr_hash_near() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_qstr_hash_near.py" "${MPY_DIR}" || exit 1
}

# The VM's per-thread state in a `__thread` variable: every MP_STATE_THREAD
# access (each call's globals swap, the stack check, nlr, gc_alloc) otherwise
# asks FreeRTOS for a TLS slot through xTaskGetCurrentTaskHandle, which masks
# interrupts each time -- ~5% of a P4 Editor frame. tools/patch_thread_state_tls.py
# is the patch and the measurement: all-or-nothing, idempotent, the TLS slot
# still written.
moybyte_patch_thread_state_tls() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_thread_state_tls.py" "${MPY_DIR}" || exit 1
}

# A 4 KB stdin ring, in the ESP32-P4's TCM, for a board whose serial is a
# UART, and an RX ISR that wakes the reader. The port's stock ring is 260 bytes
# and the UART has no flow control, so a heap collection landing while a long
# line arrives drops bytes with no error; and the stock UART ISR never wakes
# the MicroPython task, so a reader waiting on the ring sleeps out its tick.
# tools/patch_stdin_ring.py is the patch, its sizing and its placement:
# all-or-nothing per file, idempotent. A USB-Serial/JTAG board backpressures,
# already wakes its reader, and declines it.
moybyte_patch_stdin_ring() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_stdin_ring.py" "${MPY_DIR}" || exit 1
}

# The USB-Serial/JTAG console takes, when it starts, the bytes a host sent
# before it did. The stock init clears the RX interrupt of a packet that
# landed during the bootloader and leaves the packet in the FIFO until the
# first read of stdin, a whole boot later; meanwhile a host that reopens the
# port gets its line-state request delivered as data, 0x03 included -- Ctrl-C
# to the boot. tools/patch_usj_rx_init.py is the patch and the measurement;
# idempotent. A board whose console is a UART declines it.
moybyte_patch_usj_rx_init() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_usj_rx_init.py" "${MPY_DIR}" || exit 1
}

# The USB-Serial/JTAG console hands its bytes to Improv's frame parser before
# the REPL sees them (native/moy_kernel/moy_improv.h): an RPC frame's type
# byte is 0x03, Ctrl-C to the REPL. tools/patch_usj_improv.py is the patch;
# what it adds is under MOY_IMPROV, which the board's mpconfigboard.h
# defines. All-or-nothing, idempotent. The Zeros take it: Improv is their
# first setup over the cable (docs/web_console_online_2026-11.md §7).
moybyte_patch_usj_improv() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_usj_improv.py" "${MPY_DIR}" || exit 1
}

# machine.PWM takes its LEDC channels and timers from the kernel's book
# (native/moy_kernel/moy_ledc.h), which a compiled program's PWM handles and a
# panel's backlight take theirs from too, so none drives another's, and
# channels at one frequency share a timer whoever holds them.
# tools/patch_pwm_ledc_book.py is the patch; all-or-nothing, idempotent. Every
# board that links moy_kernel takes it: the book is the kernel's.
moybyte_patch_pwm_ledc_book() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_pwm_ledc_book.py" "${MPY_DIR}" || exit 1
}

# The cable image puts the OS in ota_0 where the table has one, not in the
# first app partition, which on a board with an installer (native/moy_installer)
# is its factory: tools/patch_makeimg_slot.py is the patch; all-or-nothing,
# idempotent. moybyte_build_installer then writes the installer into factory.
moybyte_patch_makeimg_slot() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_makeimg_slot.py" "${MPY_DIR}" || exit 1
}

# The mDNS responder's four function-static scratch buffers (about 1.8 KB of
# internal .bss in every image that links espressif/mdns) become one PSRAM
# block mdns_init allocates and mdns_free frees, so a console whose responder
# runs only while its SSH server serves holds none of it otherwise.
# tools/patch_mdns_psram.py is the patch and why ESP-IDF's external-.bss
# option was declined; all-or-nothing, idempotent. The patch goes to the
# component manager's copy, which exists only once the build has fetched it,
# so this records the opt-in and moybyte_submodules applies it after the fetch.
moybyte_patch_mdns_psram() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  MOYBYTE_MDNS_PSRAM=1
}

# TinyUSB's MSC endpoint buffer (native/moy_usbdisk) in PSRAM, taken at the
# drive's first start, not internal .bss for the whole power-on.
# tools/patch_tinyusb_msc_psram.py is the patch and why; all-or-nothing,
# idempotent. Applied, like the mDNS one, by moybyte_submodules after the
# component manager's fetch.
moybyte_patch_tinyusb_msc_psram() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  MOYBYTE_TUSB_MSC_PSRAM=1
}

# ESP-Hosted's copy of each received network frame in PSRAM, not internal
# SRAM: lwIP holds it until the socket is read, so a slowly read download
# queued a TCP window of them in internal SRAM. tools/patch_hosted_rx_psram.py
# is the patch and why; all-or-nothing, idempotent. Applied, like the mDNS
# one, by moybyte_submodules after the component manager's fetch.
moybyte_patch_hosted_rx_psram() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  MOYBYTE_HOSTED_RX_PSRAM=1
}

# LittleFS's default program size and lookahead, 32 -> 256 each, so a P4's
# flash store programs 1 KB of a file at a time instead of 128 bytes and walks
# the filesystem for free blocks an eighth as often. tools/patch_lfs_sizes.py is
# the patch and the measurements; all-or-nothing, idempotent. Only a board
# whose cart store is its internal flash takes it.
moybyte_patch_lfs_sizes() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_lfs_sizes.py" "${MPY_DIR}" || exit 1
}

# machine.SDCard moves sectors in multi-block runs through an internal DMA
# bounce, where IDF moves a PSRAM buffer one single-block command per sector.
# tools/patch_sdcard_runs.py is the patch; all-or-nothing, idempotent. Only a
# board whose card is machine.SDCard takes it.
moybyte_patch_sdcard_runs() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_sdcard_runs.py" "${MPY_DIR}" || exit 1
}

# Split-heap growth step. A growth adds an area as large as the whole heap,
# so a small request a collect cannot place doubles it, and an area one
# survivor holds is never given back: on an 8 MB board the step, not the need,
# sets what the heap keeps. tools/patch_gc_grow_step.py caps one growth at the
# board's MOYBYTE_GC_GROW_MAX (a bigger request still gets its own size); a
# board that defines nothing keeps the stock doubling.
moybyte_patch_gc_grow_step() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_grow_step.py" "${MPY_DIR}" || exit 1
}

# A grown area gives its free tail back. Stock MicroPython frees a grown
# area only when a sweep finds it wholly empty, so one survivor keeps all of
# it (#386). tools/patch_gc_shrink_tail.py cuts, at each sweep, an area grown
# while the board's reserve was lent (a compiled cart's run) whose blocks past
# its last used one add up to MOYBYTE_GC_SHRINK_MIN (mpconfigboard.h) or more,
# its block kept in place by the PSRAM ledger (moy_mem_resize), so a board
# takes it over moybyte_patch_gc_ledger; a board that defines nothing keeps
# the stock sweep.
moybyte_patch_gc_shrink_tail() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_shrink_tail.py" "${MPY_DIR}" || exit 1
}

# A big request grows an area of its own. A request a collect cannot place
# grows an area of the step, whose free tail the session's next small
# requests fill before any collect, and one of them that lives keeps the
# whole growth after the big object dies (#389). tools/patch_gc_solo.py gives
# a request of MOYBYTE_GC_SOLO_MIN (mpconfigboard.h) or more an area of its
# own size that no smaller request is placed in, which the sweep then frees
# whole; a board that defines nothing keeps the stock growth.
moybyte_patch_gc_solo() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_solo.py" "${MPY_DIR}" || exit 1
}

# Which empty areas a sweep gives back. The stock sweep frees a grown area
# whose last used block is number 0, live or not, and frees the empty area the
# request that made it collect would use, to grow it again at once (#389).
# tools/patch_gc_empty_area.py frees an area only when no block of it is live
# and, where MOYBYTE_GC_GROW_GAP is defined, keeps the one the request fits.
# Every board takes it: every heap grows.
moybyte_patch_gc_empty_area() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_empty_area.py" "${MPY_DIR}" || exit 1
}

# The last block of an area a block was grown in. MicroPython's gc_realloc
# names the one after it, and a collect over an area grown to its end read
# past the finaliser table and took the memory behind the area for an object.
# tools/patch_gc_last_block.py names the last block, as gc_alloc does. Every
# board takes it.
moybyte_patch_gc_last_block() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_last_block.py" "${MPY_DIR}" || exit 1
}

# A deflate code that names nothing. uzlib's inflater took a broken distance
# code's -3 for an index and read ahead of its table. tools/patch_uzlib_codes.py
# ends the stream there. Every board takes it.
moybyte_patch_uzlib_codes() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_uzlib_codes.py" "${MPY_DIR}" || exit 1
}

# The mark's bounds check. A split heap finds the area of every word the mark
# scans by walking the area list, and a word that points into none (a NULL, a
# buffer's bytes) walks all of them, so each area a grown heap adds lengthens
# every collection (#363). tools/patch_gc_ptr_bounds.py rejects a word outside
# the lowest-to-highest area range before the walk. Every board takes it: it
# costs one compare per block-aligned word, in a collection only.
moybyte_patch_gc_ptr_bounds() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_ptr_bounds.py" "${MPY_DIR}" || exit 1
}

# gc_alloc's walk over used blocks. A free low in the heap pulls its hints back
# there, and the walk from them over everything allocated since the last
# collection lengthens with every frame a cart runs. tools/patch_gc_skip_used.py
# remembers the stretch and steps over it. Every board takes it: the block found
# is the same.
moybyte_patch_gc_skip_used() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_skip_used.py" "${MPY_DIR}" || exit 1
}

# The mark stack in PSRAM. MicroPython keeps the gc mark stack in the MP
# state, internal SRAM at 8 bytes an entry, and a push past it costs a rescan
# of the whole heap (#363). tools/patch_gc_stack_psram.py makes it one PSRAM
# block on a build with PSRAM, 4096 entries deep; a board without PSRAM
# declines it and keeps the stock arrays at its own depth.
moybyte_patch_gc_stack_psram() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_stack_psram.py" "${MPY_DIR}" || exit 1
}

# The gc heap's areas are the PSRAM ledger's (native/moy_kernel/memory_budget.md
# section 4.2): each one a block of its HEAP row, taken as PSRAM pages where
# the board has a window, a growth leaving the C side the board's reserve
# (MOYBYTE_GC_SPLIT_KEEP at the desk, MOYBYTE_GC_SPLIT_LENT while a run is lent
# it; neither defined: none) and refused whole rather than made too small.
# tools/patch_gc_ledger.py is the patch; all-or-nothing, idempotent. Every
# board with PSRAM takes it in place of moybyte_patch_gc_split_reserve, before
# moybyte_patch_gc_grow_step and moybyte_patch_gc_shrink_tail.
moybyte_patch_gc_ledger() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_gc_ledger.py" "${MPY_DIR}" || exit 1
}

# Split-heap growth reserve, on a board without PSRAM (the PSRAM boards take
# moybyte_patch_gc_ledger). MicroPython's esp32 port grows the Python heap
# on demand by DOUBLING it, from the same ESP heap the Lua VM, the panel DMA
# and the layer pool allocate from, and gives an area back only when a sweep
# finds it wholly empty. On an 8MB
# S3 board one fragmented Python allocation took every remaining byte of
# PSRAM and every big cart then failed at load with Lua's "not enough
# memory" until a hard reset (2026-09-02, #66). The patch caps what a growth
# may take so MOYBYTE_GC_SPLIT_RESERVE bytes of the C side's heap always stay
# outside the Python heap: PSRAM on a board that has it, and on a build without
# PSRAM (the C3 Zero) the one internal heap, which WiFi, lwIP and the native
# tier allocate from and which stock growth takes to the last byte. A board
# that defines nothing reserves nothing. A GUARDED SED on the one-line port
# hook, like repr_c. Reads MPY_DIR.
moybyte_patch_gc_split_reserve() {
  local f="${MPY_DIR}/ports/esp32/gccollect.c"
  if ! grep -q "MOYBYTE_GC_SPLIT_RESERVE" "${f}"; then
    sed -i 's|^    return heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT);|    size_t avail = heap_caps_get_largest_free_block(MALLOC_CAP_DEFAULT);\n#if CONFIG_SPIRAM\n    size_t pool = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);   /* Moybyte: MOYBYTE_GC_SPLIT_RESERVE stays C-side */\n#else\n    size_t pool = heap_caps_get_free_size(MALLOC_CAP_DEFAULT);  /* no PSRAM: the internal heap is the C side'"'"'s */\n#endif\n    if (pool <= MOYBYTE_GC_SPLIT_RESERVE) return 0;\n    return avail < pool - MOYBYTE_GC_SPLIT_RESERVE ? avail : pool - MOYBYTE_GC_SPLIT_RESERVE;|' "${f}"
    sed -i 's|^size_t gc_get_max_new_split(void) {|#include "sdkconfig.h"\n#ifndef MOYBYTE_GC_SPLIT_RESERVE\n#define MOYBYTE_GC_SPLIT_RESERVE 0\n#endif\nsize_t gc_get_max_new_split(void) {|' "${f}"
    grep -q "pool - MOYBYTE_GC_SPLIT_RESERVE" "${f}" || {
      echo "!! gc split reserve patch did not apply -- gccollect.c's gc_get_max_new_split changed shape" >&2
      exit 1
    }
    echo "== patched gccollect.c: split-heap growth keeps MOYBYTE_GC_SPLIT_RESERVE of the C side's heap (#66)"
  fi
}

# lwIP's TCP control blocks as MEMP_NUM_TCP_PCB fixed slots, served through
# the port's memp wrap (ports/esp32/lwip_patch.c), instead of heap blocks
# made at each connection's SYN wherever the heap then stands.
# tools/patch_lwip_pcb_pool.py is the patch, why, and where the slots live
# (one PSRAM block made at the start on a board that has any, internal .bss
# elsewhere); all-or-nothing, idempotent. Every board takes it.
moybyte_patch_lwip_pcb_pool() {
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_lwip_pcb_pool.py" "${MPY_DIR}" || exit 1
}

# Every patcher of the ESP-IDF tree, and moybyte_idf_patches.
# shellcheck source=esp32_idf_patches.sh
source "$(dirname "${BASH_SOURCE[0]}")/esp32_idf_patches.sh"

# The native twins this board takes (board.toml [native.impl]), exported as the
# MOY_*_IMPL hooks the module fragments and `board_config.py stage` read -- the
# build's environment wins, so `MOY_INDEX_IMPL=py` still builds the other twin.
# Called first by moybyte_stage_native, ahead of everything that reads a hook.
# Reads BUILD_PYTHON SCRIPT_DIR.
moybyte_board_impls() {
  local line name
  while IFS= read -r line; do
    name="${line%%=*}"
    if [ -z "${!name:-}" ]; then
      export "${line}"
    fi
  done < <("${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" impls "${SCRIPT_DIR}")
}

# moybyte_bench_switch FILE VAR VALUE: a module's bench switch, which its
# micropython.cmake reads from FILE when CMake configures. FILE is written
# only when the value moved, so a build without the switch configures again.
moybyte_bench_switch() {
  [ -d "$(dirname "$1")" ] || return 0
  local line="set($2 \"$3\")"
  [ "$(cat "$1" 2>/dev/null)" = "${line}" ] || printf '%s\n' "${line}" > "$1"
}

# Stage the shared native modules per board.toml [native.shared] and generate
# the web-console blob INTO THE STAGED COPY (never into the shared native/
# tree two builds read). Reads SCRIPT_DIR, REPO_ROOT, BUILD_PYTHON. A missing
# web bundle only WARNS locally and FAILS under CI/MOYBYTE_REQUIRE_WEB_BUNDLE,
# because a PUBLISHED image with no console is the whole bug the baking fixes.
moybyte_stage_native() {
  moybyte_phase stage-native
  moybyte_board_impls
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" stage-native "${SCRIPT_DIR}"
  # WHERE it staged them is the board's to say ([native] dest). Asked rather
  # than restated: a board moving its dest would otherwise leave the digest
  # ungenerated, and an image that names no console is a silent pass. The
  # pack, the add-on cart's payload, goes beside the image (tools/web_pack.py).
  local dest
  dest="$("${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" native-dest "${SCRIPT_DIR}")"
  local staged="${SCRIPT_DIR}/${dest}"
  # The USB host's bench switch (native/moy_usb/micropython.cmake) and the
  # frame meter's (native/moy_prof/micropython.cmake).
  moybyte_bench_switch "${staged}/moy_usb/moy_usb_debug.gen.cmake" \
    MOY_USB_DEBUG "${MOYBYTE_USB_DEBUG:-}"
  moybyte_bench_switch "${staged}/moy_prof/moy_steal.gen.cmake" \
    MOY_STEAL_METER "${MOYBYTE_STEAL_METER:-}"
  # The tag the board's saved compiled copies carry (moy_code.build): the
  # patched MicroPython sources their machine code depends on, never the
  # image's layout (tools/code_abi.py).
  if [ -d "${staged}/moy_store" ]; then
    "${BUILD_PYTHON}" "${REPO_ROOT}/tools/code_abi.py" "${MPY_DIR}" "${SCRIPT_DIR}" \
      "${staged}/moy_store/moy_code_abi.gen.h"
  fi
  if [ -d "${staged}/moy_web" ]; then
    local args=(--out "${staged}/moy_web/moy_web_blob.gen.c")
    if [ -n "${CI:-}" ] || [ "${MOYBYTE_REQUIRE_WEB_BUNDLE:-0}" = "1" ]; then
      args+=(--require)
    fi
    # A board whose console is online ([web] console) serves the loader at
    # its root; the loader's mirrors are the build's (gen_web_blob.py, THE
    # MIRRORS: a CI build names os.moybyte.com, a local one this machine's
    # serve.py first).
    if [ "$("${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" web-console "${SCRIPT_DIR}")" = "online" ]; then
      args+=(--online)
    fi
    mkdir -p "${DIST_DIR}"
    args+=(--pack "${DIST_DIR}/moybyte_web.pack")
    moybyte_phase web-blob
    "${BUILD_PYTHON}" "${REPO_ROOT}/tools/gen_web_blob.py" "${args[@]}"
  fi
  moybyte_phase stage
}

# The console's pages compiled ahead of time for the C engine
# (tools/uitree_compile.py --staged, runtime/uitree/uitree_aot.py) into
# MODULES_DIR/uitree_pages.py, which freezes beside the pages it holds. Called
# after `board_config.py stage` has staged and pruned the modules. A board
# that does not take moy_uitree carries none, and one with no desk no desk
# page (uitree_compile.has_desk: the shell's metric class of its glass). Where the compiler cannot run
# (no C compiler for the host library) the image carries none, the build says
# so in one line, and every page builds on the device; CI and
# MOYBYTE_REQUIRE_UITREE_PAGES=1 fail the build there instead.
# Reads BUILD_PYTHON REPO_ROOT SCRIPT_DIR MODULES_DIR.
moybyte_stage_uitree_pages() {
  local out="${MODULES_DIR}/uitree_pages.py" dest args=(--staged "${MODULES_DIR}" --board "${SCRIPT_DIR}") err rc=0
  dest="$("${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" native-dest "${SCRIPT_DIR}")"
  if [ ! -d "${SCRIPT_DIR}/${dest}/moy_uitree" ]; then
    rm -f "${out}"
    return 0
  fi
  if [ -n "${CI:-}" ] || [ "${MOYBYTE_REQUIRE_UITREE_PAGES:-0}" = "1" ]; then
    args+=(--require)
  fi
  err="$(mktemp)"
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/uitree_compile.py" "${args[@]}" 2>"${err}" || rc=$?
  if [ "${rc}" -ne 0 ] && { [ "${rc}" -ne 3 ] || [ "${#args[@]}" -gt 4 ]; }; then
    cat "${err}" >&2
    rm -f "${err}"
    exit 1
  fi
  rm -f "${err}"
}

# The UI tree API's Lua layer (runtime/run/uitree.lua and its C back end's
# half, uitree_engine.lua) frozen deflated into MODULES_DIR/uitree_lua.py
# (tools/uitree_lua_freeze.py), which lua_ext.uitree_source reads on a board.
# A board that takes moycore and moy_uitree carries it, the two whose Lua face
# (native/moycore/moycore_uitree.h) the layer lowers its pages into; any
# other carries none. Called after `board_config.py stage`.
# Reads BUILD_PYTHON REPO_ROOT SCRIPT_DIR MODULES_DIR.
moybyte_stage_uitree_lua() {
  local dest
  dest="$("${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" native-dest "${SCRIPT_DIR}")"
  if [ -d "${SCRIPT_DIR}/${dest}/moy_uitree" ] && [ -d "${SCRIPT_DIR}/${dest}/moycore" ]; then
    "${BUILD_PYTHON}" "${REPO_ROOT}/tools/uitree_lua_freeze.py" "${MODULES_DIR}"
  else
    rm -f "${MODULES_DIR}/uitree_lua.py"
  fi
}

# The Handbook's pages (runtime/apps/handbook_app.py), generated from
# docs/api_reference.md and docs/handbook/ into MODULES_DIR/handbook_data.py
# (tools/handbook_build.py), each page deflated on its own. An image that
# stages the Handbook's reader (handbook_book.py) carries them; any other
# carries none. Called after `board_config.py stage`.
# Reads BUILD_PYTHON REPO_ROOT SCRIPT_DIR MODULES_DIR.
moybyte_stage_handbook() {
  if [ -f "${MODULES_DIR}/handbook_book.py" ]; then
    "${BUILD_PYTHON}" "${REPO_ROOT}/tools/handbook_build.py" module "${MODULES_DIR}/handbook_data.py" --board "${SCRIPT_DIR}"
  else
    rm -f "${MODULES_DIR}/handbook_data.py"
  fi
}

# The build's epoch, exported as SOURCE_DATE_EPOCH for every tool that stamps
# a time (gcc's __DATE__ and __TIME__ among them): the caller's
# SOURCE_DATE_EPOCH, else the commit's time when the tree has no tracked change
# from it, so two builds of one commit stamp the same; else now, because a
# changed tree is not its commit and a beta built from it must still be newer
# than the last. A beta's version is this epoch (moybyte_ota_identity), so it
# grows with each commit dev moves to. Reads REPO_ROOT.
moybyte_build_epoch() {
  if [ -z "${SOURCE_DATE_EPOCH:-}" ]; then
    if [ -n "${REPO_ROOT:-}" ] && git -C "${REPO_ROOT}" diff --quiet HEAD -- 2>/dev/null; then
      SOURCE_DATE_EPOCH="$(git -C "${REPO_ROOT}" log -1 --format=%ct HEAD)"
    else
      SOURCE_DATE_EPOCH="$(date +%s)"
    fi
  fi
  export SOURCE_DATE_EPOCH
}

# THE VARIANT (tools/board_config.py): a board's build.sh calls this once its
# directories are set, and MOYBYTE_VARIANT=<name> then builds that kind of the
# board: BOARD_ID its id, DIST_DIR its own, BUILD_DIR one of its own with its
# own MicroPython tree, and its fragment last through MOYBYTE_SDKCONFIG_EXTRA.
# Without the variable only BOARD_ID is set, the board's first id ($1).
moybyte_board_variant() {
  BOARD_ID="$1"
  [ -n "${MOYBYTE_VARIANT:-}" ] || return 0
  local frag
  read -r BOARD_ID frag < <("${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" variant "${SCRIPT_DIR}") || true
  [ -n "${frag:-}" ] && [ -f "${REPO_ROOT}/${frag}" ] || {
    echo "!! this board has no variant ${MOYBYTE_VARIANT} (board.toml's [variant])" >&2; exit 1; }
  [ -z "${MOYBYTE_SDKCONFIG_EXTRA:-}" ] || {
    echo "!! MOYBYTE_SDKCONFIG_EXTRA and MOYBYTE_VARIANT both name the last fragment" >&2; exit 1; }
  export MOYBYTE_SDKCONFIG_EXTRA="${REPO_ROOT}/${frag}"
  BUILD_DIR="${BUILD_DIR}/${MOYBYTE_VARIANT}"
  DIST_DIR="${REPO_ROOT}/dist/${BOARD_ID}"
  echo "== ${BOARD_ID}: ${MOYBYTE_VARIANT} of this board"
}

# The OTA build identity (#53): $1 is the board id inside the signed manifest
# ("tdeck"/"p4"), $2 the path to the moy_ota.py this image freezes (the SHARED
# device/moy_ota.py -- both boards freeze a staged copy of the same file, so
# both read the same source of FIRMWARE_VERSION/FIRMWARE_NAME). Writes
# ${MODULES_DIR}/_ota_build.py and ${DIST_DIR}/ota_build.json (which also
# names the commit), and echoes the identity. The CHANNEL is a BUILD choice
# (MOYBYTE_OTA_CHANNEL, default stable), so it stays clean across merges; a
# beta's VERSION is the build epoch, auto-newer on every publish. A build
# that chooses no channel is a DEV build (moy_ota.FIRMWARE_DEV): no release
# publishes it (tools/release_publish.py always chooses one, and the
# publisher refuses a dev stamp), and its own index is the dev channel's.
moybyte_ota_identity() {
  local board_id="$1" ota_py="$2"
  if [ -n "${MOYBYTE_VARIANT:-}" ] && [ -z "${BOARD_ID:-}" ]; then
    echo "!! MOYBYTE_VARIANT=${MOYBYTE_VARIANT}: this board has no variants" >&2; exit 1
  fi
  moybyte_build_epoch
  OTA_CHANNEL="${MOYBYTE_OTA_CHANNEL:-stable}"
  if [ -n "${MOYBYTE_OTA_CHANNEL:-}" ]; then OTA_DEV=False; else OTA_DEV=True; fi
  if [ -n "${MOYBYTE_OTA_VERSION:-}" ]; then
    OTA_VERSION="${MOYBYTE_OTA_VERSION}"
  elif [ "${OTA_CHANNEL}" = "unstable" ]; then
    OTA_VERSION="${SOURCE_DATE_EPOCH}"        # the build epoch: a beta's version
  else
    OTA_VERSION="$(grep -oE 'FIRMWARE_VERSION = [0-9]+' "${ota_py}" | head -1 | grep -oE '[0-9]+')"
    OTA_VERSION="${OTA_VERSION:-1}"
  fi
  if [ "${OTA_CHANNEL}" = "unstable" ]; then
    OTA_LABEL="beta $(date -u -d "@${OTA_VERSION}" '+%Y-%m-%d %H:%M')"
  else
    # The human release name (FIRMWARE_NAME, set by `make release NAME=`), NOT
    # the ordering counter -- "0.6" is what the update screen and the manifest
    # show.
    local ota_name
    ota_name="$(grep -oE '^FIRMWARE_NAME = "[^"]*"' "${ota_py}" | head -1 | cut -d'"' -f2)"
    OTA_LABEL="${ota_name:-v${OTA_VERSION}}"
  fi
  # An image that trusts the bench keys (tools/bench_keys.py) says so, and the
  # release tools refuse it by that mark.
  local bench_py="" bench_json=false
  if [ -n "${MOYBYTE_BENCH_KEYS:-}" ]; then bench_py=$'\nBENCH = True'; bench_json=true; fi
  moybyte_write_if_changed "${MODULES_DIR}/_ota_build.py" <<EOF
# AUTO-GENERATED by build.sh -- moy_ota imports this for the build's OTA identity.
# Gitignored; do not edit or commit.
CHANNEL = "${OTA_CHANNEL}"
VERSION = ${OTA_VERSION}
LABEL = "${OTA_LABEL}"
BOARD = "${board_id}"
DEV = ${OTA_DEV}${bench_py}
EOF
  # The commit the image is built from (REPO_ROOT's), `+` when tracked files
  # differ from it. The JSON only: the image does not change with the commit.
  local commit="unknown"
  if [ -n "${REPO_ROOT:-}" ] && commit="$(git -C "${REPO_ROOT}" rev-parse --short=8 HEAD 2>/dev/null)"; then
    git -C "${REPO_ROOT}" diff --quiet HEAD -- 2>/dev/null || commit="${commit}+"
  else
    commit="unknown"
  fi
  local dev_json=false
  if [ "${OTA_DEV}" = True ]; then dev_json=true; fi
  mkdir -p "${DIST_DIR}"
  # The images there are the last build's: gone before the JSON names this one.
  rm -f "${DIST_DIR}"/moybyte_*.bin
  cat > "${DIST_DIR}/ota_build.json" <<EOF
{"channel": "${OTA_CHANNEL}", "version": ${OTA_VERSION}, "label": "${OTA_LABEL}", "board": "${board_id}", "commit": "${commit}", "dev": ${dev_json}, "bench": ${bench_json}}
EOF
  echo "OTA build identity: board=${board_id} channel=${OTA_CHANNEL} version=${OTA_VERSION} label='${OTA_LABEL}' dev=${OTA_DEV} bench=${bench_json}"
}

# The .py and .mpy files under $1 as a manifest's file list, one quoted path
# a line, in byte order.
moybyte_frozen_files() {
  (cd "$1" && find . -type f \( -name '*.py' -o -name '*.mpy' \)) \
    | LC_ALL=C sort | sed 's|^\./\(.*\)$|    "\1",|'
}

# Write the frozen manifest ($1) for MODULES_DIR: MicroPython's own frozen
# modules ($2, a manifest; tools/esp32_manifest.py, the console's set, when
# absent) + this board's modules. The md5 fingerprint makes the manifest CONTENT change whenever any
# frozen source changes -- ninja rests custom commands on identical manifest
# text, so without it a changed .py silently ships as stale .mpy. The modules
# are named in byte order: a bare freeze(dir) walks the directory in the
# filesystem's order, which differs between machines and moves every frozen
# module in the image.
moybyte_frozen_manifest() {
  local manifest="$1" port_manifest="${2:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/esp32_manifest.py}"
  rm -rf "${MODULES_DIR}/__pycache__" "${MODULES_DIR}/moybyte/__pycache__"
  {
    cat <<EOF
include("${port_manifest}")
freeze("${MODULES_DIR}", (
$(moybyte_frozen_files "${MODULES_DIR}")
), opt=3)
EOF
    echo "# frozen-source fingerprint: $(find "${MODULES_DIR}" -type f -name '*.py' -exec md5sum {} + 2>/dev/null | sort | md5sum | cut -d' ' -f1)"
  } | moybyte_write_if_changed "${manifest}"
}

# MicroPython's makemanifest rebuilds a module's .mpy when the .py is newer and
# frozen_content.c when any input is, so on its own it misses three changes:
# a module DELETED from the tree (nothing is newer), a new freeze option, and
# a new mpy-cross, nor a board config that changes the C build's qstrs
# (frozen_content.c names the ones the C provides, so a module turned off
# leaves it citing a qstr that no longer exists). $1 is the port's build dir;
# the manifest ($MANIFEST, whose fingerprint names every frozen file and its
# bytes), the board's mpconfigboard.* (BOARD_DIR) and the mpy-cross binary are
# the keys. A changed set or board config drops frozen_content.c; a changed
# option or compiler drops every .mpy too. Recorded before the build, like
# genhdr's.
moybyte_frozen_guard() {
  local bout="$1" set tool
  set="$( { cat "${MANIFEST}"; cat "${BOARD_DIR:-/nonexistent}"/mpconfigboard.* 2>/dev/null; } \
          | md5sum | cut -d' ' -f1)"
  tool="$( { grep -v '^# frozen-source fingerprint' "${MANIFEST}"
             md5sum < "${MPY_DIR}/mpy-cross/build/mpy-cross"; } | md5sum | cut -d' ' -f1)"
  mkdir -p "${bout}"
  if [ "$(cat "${bout}/.moybyte-frozen-tool" 2>/dev/null)" != "${tool}" ]; then
    rm -rf "${bout}/frozen_mpy" "${bout}/frozen_content.c"
  elif [ "$(cat "${bout}/.moybyte-frozen-set" 2>/dev/null)" != "${set}" ]; then
    rm -f "${bout}/frozen_content.c"
  fi
  printf '%s\n' "${tool}" > "${bout}/.moybyte-frozen-tool"
  printf '%s\n' "${set}" > "${bout}/.moybyte-frozen-set"
}

# Apply the board's sdkconfig fragment: stage the partition table it names,
# and make sure the settings it decided are the settings this build carries.
# $1 is the board def dir (boards/<BOARD>), $2 the GENERATED sdkconfig.
# Reads BUILD_PYTHON REPO_ROOT MPY_DIR MPY_TAG; exports BOARD_PARTITION_CSV.
#
# `boards/<BOARD>/sdkconfig.board` is the ONE store of a board's decided IDF
# settings, prose included; nothing here restates it -- both the required
# option list and the partition-table filename are read out of it.
#
# Two different questions, answered separately because their right answers
# differ:
#
#   1. "Was this build tree configured from the current inputs?" -- a STAMP
#      over the fragment, mpconfigboard.cmake and MPY_TAG. IDF only generates a
#      build's sdkconfig when the file is ABSENT, so on a mismatch drop the
#      generated one. A stamp and not a grep list: it also catches a setting
#      REMOVED from the fragment, a change to which upstream fragments the
#      board pulls in, and a MicroPython tag bump underneath both.
#
#   2. "Did IDF honour what the fragment asked for?" -- a grep of the generated
#      config, meaningful ONLY once the stamp matches. A setting still missing
#      then is INERT because Kconfig refused it (e.g. an out-of-range value:
#      CONFIG_BT_CTRL_BLE_ADV_REPORT_FLOW_CTRL_NUM is `range 50 1000`, so a 20
#      silently stays 100). Deleting the sdkconfig would not fix that, it would
#      just rebuild the world forever, so this reports instead.
moybyte_sdkconfig_guard() {
  local board_dir="$1" gen="$2"
  local fragment="${board_dir}/sdkconfig.board"
  local cmake="${board_dir}/mpconfigboard.cmake"
  local bc="${REPO_ROOT}/tools/board_config.py"
  local f
  for f in "${fragment}" "${cmake}"; do
    [ -f "${f}" ] || { echo "!! missing ${f}" >&2; exit 1; }
  done

  # The partition table, named ONCE -- by the setting that has to name it.
  local csv_name
  csv_name="$("${BUILD_PYTHON}" "${bc}" sdkconfig-get "${board_dir}" \
              CONFIG_PARTITION_TABLE_CUSTOM_FILENAME)"
  BOARD_PARTITION_CSV="${board_dir}/${csv_name}"
  [ -f "${BOARD_PARTITION_CSV}" ] || {
    echo "!! sdkconfig.board names ${csv_name}, which is not in ${board_dir}" >&2
    exit 1; }
  # CONFIG_PARTITION_TABLE_CUSTOM_FILENAME resolves relative to ports/esp32.
  moybyte_write_if_changed "${MPY_DIR}/ports/esp32/${csv_name}" < "${BOARD_PARTITION_CSV}"

  local build_dir stamp want
  build_dir="$(dirname "${gen}")"
  stamp="${build_dir}/.moybyte-sdkconfig-stamp"
  # A debug image's extra fragment (MOYBYTE_SDKCONFIG_EXTRA, read by every
  # mpconfigboard.cmake) is stamped too, so a build with or without it
  # regenerates the config the other left.
  local extra="${MOYBYTE_SDKCONFIG_EXTRA:-}"
  [ -z "${extra}" ] || [ -f "${extra}" ] || { echo "!! MOYBYTE_SDKCONFIG_EXTRA: no ${extra}" >&2; exit 1; }
  want="$( { cat "${fragment}" "${cmake}"; echo "MPY_TAG=${MPY_TAG}"
             [ -z "${extra}" ] || { echo "EXTRA=${extra}"; cat "${extra}"; }; } \
           | md5sum | cut -d' ' -f1)"

  if [ -f "${gen}" ]; then
    if [ ! -f "${stamp}" ] || [ "$(cat "${stamp}")" != "${want}" ]; then
      echo "== sdkconfig inputs changed since this build tree was configured -- regenerating"
      rm -f "${gen}"
    else
      moybyte_sdkconfig_report_inert "${board_dir}" "${gen}"
    fi
  fi
  mkdir -p "${build_dir}"
  printf '%s\n' "${want}" > "${stamp}"
}

# Report every decided setting the generated sdkconfig does not carry, with the
# fragment's prose for it. Only ever called when the stamp says this tree WAS
# configured from this fragment, so a miss is Kconfig's refusal, not staleness.
# WARNS locally and FAILS under CI / MOYBYTE_REQUIRE_SDKCONFIG=1.
moybyte_sdkconfig_report_inert() {
  local board_dir="$1" gen="$2"
  local bc="${REPO_ROOT}/tools/board_config.py"
  local want opt inert=0
  while IFS= read -r want; do
    [ -n "${want}" ] || continue
    grep -qxF "${want}" "${gen}" && continue
    opt="${want%%=*}"
    inert=1
    echo "" >&2
    echo "!! sdkconfig: $(basename "${board_dir}") asks for ${want}, and the build does not have it" >&2
    echo "!!   generated: $(grep -E "^(${opt}=|# ${opt} is not set)" "${gen}" \
                            || echo "(no such option -- renamed, or its dependency is off)")" >&2
    "${BUILD_PYTHON}" "${bc}" sdkconfig-why "${board_dir}" "${opt}" 2>/dev/null \
      | sed 's/^/!!   /' >&2 || true
  done < <("${BUILD_PYTHON}" "${bc}" sdkconfig-required "${board_dir}")
  if [ "${inert}" = "1" ]; then
    echo "" >&2
    echo "!! Kconfig refused the setting(s) above (a range, a missing dependency," >&2
    echo "!! or a renamed option). Fix the value in sdkconfig.board or delete the" >&2
    echo "!! line -- a setting that does nothing is worse than no setting, because" >&2
    echo "!! the comment beside it says the board is tuned when it is not." >&2
    if [ -n "${CI:-}" ] || [ "${MOYBYTE_REQUIRE_SDKCONFIG:-0}" = "1" ]; then
      exit 1
    fi
  fi
}

# The #168 size guard: the app image ($2) must fit the app slot read from
# the board's OWN partition table ($1) -- ota_0, or the factory slot of a
# table with no OTA slots (the C3 Zero) -- read, not restated, so the check
# cannot drift from the layout it is checking -- and leave the board ($4) at
# least its headroom floor ($3 bytes, `[image] headroom_floor_kib` in its
# board.toml). Both FAIL the build. An image that does not fit cannot be
# cable-flashed and cannot be installed over OTA, so the alternatives to
# stopping here are esptool refusing it later or a published payload no board
# can take; an image under its floor is the growth the floor exists to stop
# before the next partition-table change. MOYBYTE_APP_SLOT_BYTES overrides the
# slot for a what-if; MOYBYTE_ALLOW_UNDER_FLOOR=1 builds an under-floor image
# anyway (an experiment, never a release).
moybyte_app_size_guard() {
  local csv="$1" app_bin="$2" floor_bytes="$3" board="$4"
  local slot slot_hex slot_bytes size_bytes headroom
  for slot in ota_0 factory; do
    slot_hex="$(awk -F',' -v s="${slot}" '$1 ~ "^[[:space:]]*" s "[[:space:]]*$" { gsub(/[[:space:]]/, "", $5); print $5; exit }' "${csv}")"
    [ -z "${slot_hex}" ] || break
  done
  slot_bytes="${MOYBYTE_APP_SLOT_BYTES:-$(( ${slot_hex:-0x400000} ))}"
  size_bytes="$(wc -c < "${app_bin}" | tr -d '[:space:]')"
  headroom=$(( slot_bytes - size_bytes ))
  printf 'App image: %s bytes of a %s-byte %s slot -- %s bytes headroom (%s KB), floor %s KB (%s)\n' \
    "${size_bytes}" "${slot_bytes}" "${slot}" "${headroom}" "$(( headroom / 1024 ))" \
    "$(( floor_bytes / 1024 ))" "${board}"
  if [ "${headroom}" -lt 0 ]; then
    echo "" >&2
    echo "!! Moybyte BUILD FAILED (#168): the app image does not fit its app slot" >&2
    echo "!!   board:    ${board}" >&2
    echo "!!   slot:     ${slot_bytes} bytes (${slot}, $(basename "${csv}"))" >&2
    echo "!!   image:    ${size_bytes} bytes" >&2
    echo "!!   OVERFLOW: $(( -headroom )) bytes ($(( (-headroom) / 1024 )) KB)" >&2
    echo "!! Trim it (docs/perf/image.md says what it is made of)" >&2
    echo "!! or change the partition table, which costs every deployed device a" >&2
    echo "!! full-erase USB flash." >&2
    exit 1
  elif [ "${headroom}" -lt "${floor_bytes}" ]; then
    echo "" >&2
    echo "!! Moybyte BUILD FAILED: ${board}'s image is under its headroom floor" >&2
    echo "!!   headroom: ${headroom} bytes ($(( headroom / 1024 )) KB)" >&2
    echo "!!   floor:    ${floor_bytes} bytes ($(( floor_bytes / 1024 )) KB, [image] headroom_floor_kib in its board.toml)" >&2
    echo "!!   short by: $(( floor_bytes - headroom )) bytes" >&2
    echo "!! Trim the image, or change the floor with its reason" >&2
    echo "!! (board.toml's [image] says why). MOYBYTE_ALLOW_UNDER_FLOOR=1" >&2
    echo "!! builds it anyway, for an experiment." >&2
    if [ "${MOYBYTE_ALLOW_UNDER_FLOOR:-0}" != "1" ]; then
      exit 1
    fi
    echo "!! MOYBYTE_ALLOW_UNDER_FLOOR=1: continuing" >&2
  fi
}

# The build + collect step -- identical on both boards down to the artifact
# names. Builds mpy-cross, then the port (both -j BUILD_JOBS), then copies the
# two images out and runs the #168 size guard:
#   ${DIST_DIR}/<stem>.bin      bootloader + table + app merged (cable flash;
#                               the offset differs per board -- $3 is the note)
#   ${DIST_DIR}/<stem>_app.bin  the APP partition image, what an OTA writes
#                               into the inactive slot. Handing the merged
#                               image to esp32.Partition would write a
#                               bootloader into an app slot.
# Reads: MPY_DIR BOARD BOARD_DIR SCRIPT_DIR MANIFEST DIST_DIR BUILD_JOBS
# BUILD_PYTHON REPO_ROOT.
# Leaves the cwd in ports/esp32 (both scripts end here).
# The kernel's entry (native/moy_kernel), on a board that takes it: its VM
# service is mp_task copied, so the pinned tag's mp_task must be the one the
# copy was reviewed against (tools/mp_task_calls.py, before anything compiles),
# and its recovery floor names this build's OTA label, board and channel (its
# `update` word fetches that release). The kernel reads the core dump a panic
# wrote (esp_core_dump.h), so the port's component list takes espcoredump.
# Reads SCRIPT_DIR MPY_DIR MODULES_DIR.
moybyte_kernel_entry() {
  local dest staged label
  dest="$("${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" native-dest "${SCRIPT_DIR}")"
  staged="${SCRIPT_DIR}/${dest}/moy_kernel"
  [ -d "${staged}" ] || return 0
  moybyte_idf_component espcoredump
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/mp_task_calls.py" check \
    "${MPY_DIR}" "${REPO_ROOT}/native/moy_kernel/mp_task_calls.txt" || exit 1
  local board channel
  label="$(sed -n 's/^LABEL = "\(.*\)"$/\1/p' "${MODULES_DIR}/_ota_build.py" 2>/dev/null)"
  board="$(sed -n 's/^BOARD = "\(.*\)"$/\1/p' "${MODULES_DIR}/_ota_build.py" 2>/dev/null)"
  channel="$(sed -n 's/^CHANNEL = "\(.*\)"$/\1/p' "${MODULES_DIR}/_ota_build.py" 2>/dev/null)"
  printf '#define MOY_FW_LABEL "%s"\n#define MOY_FW_BOARD "%s"\n#define MOY_FW_CHANNEL "%s"\n' \
    "${label:-unlabelled}" "${board:-unknown}" "${channel:-stable}" \
    | moybyte_write_if_changed "${staged}/moy_fw_label.gen.h"
}

# The build's native configuration, as one line: the native modules this board
# stages (board.toml's takes and denials), every MOY_*_IMPL hook in the
# environment (tools/native_check.py names them), and the frame meter's switch.
# Reads BUILD_PYTHON SCRIPT_DIR.
moybyte_native_config() {
  {
    "${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" list-native "${SCRIPT_DIR}"
    env | { grep -E '^(MOY_[A-Z]+_IMPL=|MOYBYTE_STEAL_METER=.)' || true; } | sort
    # The board's own switches (MICROPY_PY_BLUETOOTH, MOY_NET_*) decide which
    # modules a source registers, as surely as a take or a deny does.
    if [ -n "${BOARD_DIR:-}" ] && [ -f "${BOARD_DIR}/mpconfigboard.h" ]; then
      cksum < "${BOARD_DIR}/mpconfigboard.h" | cut -d' ' -f1
    fi
  } | tr '\n' ' '
}

# MicroPython keeps a source's generated qstr and module entries (genhdr) until
# that source is preprocessed again, so a build that drops a source -- a hook
# back to py, a module the board file now denies -- links a module table that
# names code it no longer has (`undefined reference to moy_kernel_module`).
# $1 is the build dir: when the native configuration is not the one it was last
# built with, its genhdr starts afresh, and so does frozen_content.c, which
# cites the qstrs the C provided (a newly denied module's own name among them:
# `'MP_QSTR_<module>' undeclared`). The record is written here, before the
# build, so a build that fails half-way still leaves genhdr and the record
# naming the same configuration. A build dir with no record has none to trust.
# Reads BUILD_PYTHON SCRIPT_DIR.
moybyte_native_config_guard() {
  local bout="$1" want
  want="$(moybyte_native_config)"
  if [ "$(cat "${bout}/moy_native_config" 2>/dev/null)" != "${want}" ]; then
    echo "== native configuration changed: starting ${bout}/genhdr afresh"
    rm -rf "${bout}/genhdr" "${bout}/frozen_content.c"
  fi
  mkdir -p "${bout}"
  printf '%s\n' "${want}" > "${bout}/moy_native_config"
}

# `make submodules` configures the whole IDF project in a scratch build dir to
# learn which submodules the board needs (~4 s), every build. What it answers
# is fixed by the MicroPython tree's commit, the board def and the submodules'
# state, so it runs when one of those moved since it last ran here. $1 is the
# port's build dir. Reads MPY_DIR BOARD_DIR.
moybyte_submodules_key() {
  { git -C "${MPY_DIR}" rev-parse HEAD
    git -C "${MPY_DIR}" submodule status
    echo "${BOARD_DIR}"
    find "${BOARD_DIR}" -type f -exec md5sum {} + | sort
  } 2>&1 | md5sum | cut -d' ' -f1
}

moybyte_submodules() {
  local bout="$1"
  local mdns="managed_components/espressif__mdns/mdns.c"
  local msc="managed_components/espressif__tinyusb/src/class/msc/msc_device.c"
  local hosted="managed_components/espressif__esp_hosted/host/drivers/transport/sdio/sdio_drv.c"
  if [ "$(cat "${bout}/.moybyte-submodules" 2>/dev/null)" != "$(moybyte_submodules_key)" ] \
     || { [ -n "${MOYBYTE_MDNS_PSRAM:-}" ] && [ ! -f "${mdns}" ]; } \
     || { [ -n "${MOYBYTE_TUSB_MSC_PSRAM:-}" ] && [ ! -f "${msc}" ]; } \
     || { [ -n "${MOYBYTE_HOSTED_RX_PSRAM:-}" ] && [ ! -f "${hosted}" ]; }; then
    make submodules BOARD_DIR="${BOARD_DIR}"
    mkdir -p "${bout}"
    moybyte_submodules_key > "${bout}/.moybyte-submodules"
  fi
  # The submodules step's configure is the component manager's fetch, so the
  # managed components are there to patch before the build compiles them.
  if [ -n "${MOYBYTE_MDNS_PSRAM:-}" ]; then
    "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_mdns_psram.py" "${MPY_DIR}" || exit 1
  fi
  if [ -n "${MOYBYTE_TUSB_MSC_PSRAM:-}" ]; then
    "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_tinyusb_msc_psram.py" "${MPY_DIR}" || exit 1
  fi
  if [ -n "${MOYBYTE_HOSTED_RX_PSRAM:-}" ]; then
    "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_hosted_rx_psram.py" "${MPY_DIR}" || exit 1
  fi
}

# A P4 image's CPU clock switch, the code that runs with the external memory
# cache suspended, must be its own function in internal RAM
# (moybyte_patch_p4_clk_switch says why): an image where the compiler put it
# back into flash-resident esp_clk_init is refused, since it may not boot.
moybyte_p4_clk_switch_guard() {
  local bout="$1"
  grep -q '^CONFIG_IDF_TARGET_ESP32P4=y' "${bout}/sdkconfig" 2>/dev/null || return 0
  local syms
  syms="$(riscv32-esp-elf-nm "${bout}/micropython.elf")" || return 1
  if ! grep -qE '^4ff[0-9a-f]{5} t esp_clk_cpu_freq_set_config_isolated$' <<< "${syms}"; then
    echo "!! esp_clk_cpu_freq_set_config_isolated is not an IRAM function of its" >&2
    echo "!! own in ${bout}/micropython.elf: the CPU clock switch would run from" >&2
    echo "!! flash with the cache suspended (moybyte_patch_p4_clk_switch)" >&2
    return 1
  fi
}

moybyte_build_and_collect() {
  local csv="$1" stem="$2" flash_note="$3"
  moybyte_phase mpy-cross
  moybyte_kernel_entry
  make -C "${MPY_DIR}/mpy-cross" -j"${BUILD_JOBS}"
  cd "${MPY_DIR}/ports/esp32"
  local bout="build-${BOARD}"
  moybyte_native_config_guard "${bout}"
  moybyte_frozen_guard "${bout}"
  # ...and makemanifest writes frozen_content.c again when the C build's
  # qstrs move, which the guard cannot see before the build: its qstr pool
  # would otherwise declare one the C build now provides too.
  [ -n "${BUILD_PYTHON:-}" ] || moybyte_resolve_build_python
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/patch_frozen_qstrs.py" "${MPY_DIR}" || exit 1
  local port_make=(make -j"${BUILD_JOBS}" BOARD_DIR="${BOARD_DIR}"
    USER_C_MODULES="${SCRIPT_DIR}/native/micropython.cmake"
    FROZEN_MANIFEST="${MANIFEST}")
  moybyte_phase lock
  moybyte_configure_lock
  if [ -n "${MOYBYTE_T0}" ] && [ ! -t 1 ]; then
    local marks n at
    marks="$(mktemp)"
    moybyte_phase configure
    moybyte_submodules "${bout}"
    "${port_make[@]}" | moybyte_phase_watch "${marks}"
    while read -r n at; do moybyte_phase "${n}" "${at}"; done < "${marks}"
    rm -f "${marks}"
  else
    moybyte_phase port
    moybyte_submodules "${bout}"
    "${port_make[@]}"
  fi
  moybyte_configure_unlock
  moybyte_phase collect
  cp "${bout}/firmware.bin" "${DIST_DIR}/${stem}.bin"
  cp "${bout}/micropython.bin" "${DIST_DIR}/${stem}_app.bin"
  # The table this image needs and whether its store has a code area, into
  # its OTA stamp: a board on another is told the image installs by cable
  # (tools/ota_layout.py).
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/ota_layout.py" stamp \
    "${bout}/partition_table/partition-table.bin" "${DIST_DIR}/ota_build.json" \
    --board-dir "${SCRIPT_DIR}"
  local floor board_id
  floor="$("${BUILD_PYTHON}" "${REPO_ROOT}/tools/board_config.py" \
           headroom-floor "${SCRIPT_DIR}")"
  board_id="${floor#* }"
  floor="${floor%% *}"
  # The image's bytes by part, from the link map, for docs/perf/image.md
  # (tools/image_ledger.py); before the guard, so an image the guard refuses
  # still says what it is made of.
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/image_ledger.py" record "${SCRIPT_DIR}" \
    "${bout}" "${DIST_DIR}/${stem}_app.bin" \
    || echo "!! image ledger: no record for this build" >&2
  moybyte_app_size_guard "${csv}" "${DIST_DIR}/${stem}_app.bin" \
    "${floor}" "${board_id}"
  # The static DRAM against the board's pin, where it pins one
  # (tools/image_ledger.py, THE STATIC DRAM).
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/image_ledger.py" dram "${SCRIPT_DIR}" "${bout}" \
    || exit 1
  # A core dump must carry the loaded modules' table (tools/coredump.py).
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/coredump.py" check-elf "${bout}/micropython.elf" \
    || exit 1
  moybyte_p4_clk_switch_guard "${bout}" || exit 1
  # No new 64-bit helper call (__divdi3 and kin) in the hot C (tools/hot64.py).
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/hot64.py" check "${bout}" || exit 1
  # The frame's hot code packed at the head of an S3's flash (tools/hot_code.py).
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/hot_code.py" check "${bout}" || exit 1
  echo "OK ->${DIST_DIR}/${stem}.bin (${flash_note})"
  echo "OK -> ${DIST_DIR}/${stem}_app.bin (OTA payload, app partition)"
}

# The installer (native/moy_installer/README.md): the factory partition's app,
# built after the OS image with the same ESP-IDF from the board's own files
# (tools/installer_build.py config writes them into the build dir, read by the
# project through MOY_INSTALLER_GEN), out to ${DIST_DIR}/<stem>_installer.bin
# and into the cable image's factory partition (tools/installer_build.py place,
# whose guard fails a build whose installer does not fit with its floor).
# ESP-IDF's FatFS has no option for exFAT, which the OS reads cards with, so
# the build takes a copy of the component with FF_FS_EXFAT on. A change to the
# board's sdkconfig fragments starts the installer's config again (Kconfig
# reads defaults only for keys a config does not hold yet).
# Reads BUILD_PYTHON REPO_ROOT SCRIPT_DIR MPY_DIR BUILD_DIR DIST_DIR IDF_PATH.
moybyte_build_installer() {
  local stem="$1"
  local top="${BUILD_DIR}/installer"
  local gen="${top}/gen" out="${top}/build" comp="${top}/components"
  local frags
  frags="$("${BUILD_PYTHON}" "${REPO_ROOT}/tools/installer_build.py" config \
           "${SCRIPT_DIR}" "${MPY_DIR}/ports/esp32" "${gen}" \
           --channel "${MOYBYTE_OTA_CHANNEL:-stable}")" || exit 1
  if ! grep -qP '^#define FF_FS_EXFAT\t\t1' "${comp}/fatfs/src/ffconf.h" 2>/dev/null; then
    rm -rf "${comp}/fatfs"
    mkdir -p "${comp}"
    cp -r "${IDF_PATH}/components/fatfs" "${comp}/fatfs"
    sed -i 's/^#define FF_FS_EXFAT\t\t0/#define FF_FS_EXFAT\t\t1/' "${comp}/fatfs/src/ffconf.h"
    grep -qP '^#define FF_FS_EXFAT\t\t1' "${comp}/fatfs/src/ffconf.h" || {
      echo "!! the installer's exFAT switch did not apply (ESP-IDF's ffconf.h moved)" >&2
      exit 1
    }
  fi
  local key
  key="$(cat ${frags//;/ } | sha256sum | cut -c1-16)"
  if [ "$(cat "${top}/sdkconfig.key" 2>/dev/null)" != "${key}" ]; then
    rm -f "${top}/sdkconfig"
    echo "${key}" > "${top}/sdkconfig.key"
  fi
  moybyte_phase installer
  # No component manager: the installer's components are ESP-IDF's and the
  # ones in ${comp}, a P4's ESP-Hosted linked from the OS build's own.
  MOY_INSTALLER_GEN="${gen}" IDF_COMPONENT_MANAGER=0 idf.py -C "${REPO_ROOT}/native/moy_installer/app" -B "${out}" \
    -DSDKCONFIG="${top}/sdkconfig" -DEXTRA_COMPONENT_DIRS="${comp}" build || exit 1
  cp "${out}/moy_installer.bin" "${DIST_DIR}/${stem}_installer.bin"
  # Into the cable image's factory, under the guard: it fits with its floor.
  "${BUILD_PYTHON}" "${REPO_ROOT}/tools/installer_build.py" place "${SCRIPT_DIR}" \
    "${DIST_DIR}/${stem}.bin" "${DIST_DIR}/${stem}_installer.bin" || exit 1
  echo "OK -> ${DIST_DIR}/${stem}_installer.bin (the installer, factory partition)"
}

# ESP-Hosted 2.7.0 -> 2.12.12 (the espnow-on-p4 track,
# docs/history/espnow_p4_2026-08.md). MicroPython pins the hosted component at
# exactly 2.7.0; 2.12.12 carries the custom-RPC seam
# (esp_hosted_send_custom_data / register_custom_callback) the P4's ESP-NOW shim
# rides, plus the streamed slave-OTA API that updates the C6 over SDIO.
# esp_wifi_remote 0.15.2 constrains only >=0.0.6, so the bump is manifest-legal.
# PROVEN ON GLASS 2026-08-24 against the FACTORY C6 slave before any shim
# existed: builds clean, boots clean (with the MEMPOOL_PREFER_SPIRAM fragment
# line -- without it the 2.12 transport mempool fails its internal-SRAM
# allocation at boot and the board crash-loops), wifi at RX parity, BLE up and
# scanning. The stale per-target lockfile is dropped so the component manager
# re-resolves; it pins the new tree on first build.
#
# ESP32-P4 only: it is the C6-over-SDIO arrangement that needs hosted at all.
# Takes the IDF target whose lockfile to drop. Reads MPY_DIR.
moybyte_patch_esp_hosted_bump() {
  local target="${1:-esp32p4}"
  local manifest="${MPY_DIR}/ports/esp32/main/idf_component.yml"
  if grep -q 'version: "2.7.0"' "${manifest}"; then
    echo "== bumping esp_hosted 2.7.0 -> 2.12.12 (espnow-on-p4 track)"
    sed -i 's/^    version: "2.7.0"$/    version: "2.12.12"/' "${manifest}"
    grep -q 'version: "2.12.12"' "${manifest}" || {
      echo "!! esp_hosted bump did not apply -- idf_component.yml changed shape" >&2
      exit 1
    }
    rm -f "${MPY_DIR}/ports/esp32/lockfiles/dependencies.lock.${target}"
    rm -rf "${MPY_DIR}/ports/esp32/managed_components/espressif__esp_hosted"
  fi
}

# A board's build runs in the board image (tools/ci_image/board.sh, the
# `board` stage of tools/ci_image/Dockerfile): $1, the build.sh that sourced
# this lib, runs again inside it with the rest as its arguments, and this
# process becomes that run. Inside the image (MOYBYTE_IN_IMAGE) and under
# MOYBYTE_BUILD_NATIVE=1 it returns, and the build runs here. With no Docker
# the build fails and names the opt-out; it never falls back on its own.
moybyte_enter_image() {
  [ -z "${MOYBYTE_IN_IMAGE:-}" ] || return 0
  [ "${MOYBYTE_BUILD_NATIVE:-0}" != "1" ] || return 0
  local script
  script="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
  shift
  exec bash "$(dirname "${BASH_SOURCE[0]}")/ci_image/board.sh" bash "${script}" "$@"
}

# ONE BUILD OF A BOARD IN A CHECKOUT AT A TIME: two would stage into the same
# modules/ and .build/, and one's restage pull files out from under the
# other's compile (firmware/web_runner/build.sh holds its own .build/ so). The
# lock is an flock the build's exit gives back; other boards, and the same
# board in another checkout, have their own. $1 is the build.sh: where no
# BUILD_DIR is set, the .build/ beside it. No flock(1), no lock.
moybyte_board_lock() {
  command -v flock >/dev/null 2>&1 || return 0
  local dir="${BUILD_DIR:-$(cd "$(dirname "$1")" && pwd)/.build}"
  mkdir -p "${dir}"
  exec {MOYBYTE_BOARD_FD}>"${dir}/.build.lock"
  flock -n "${MOYBYTE_BOARD_FD}" && return 0
  echo "== waiting for this checkout's other build of this board"
  flock "${MOYBYTE_BOARD_FD}"
}

# A board's build.sh enters the board image here, takes its board, and is
# timed from here (see moybyte_phase above); a script or test that sources
# this lib for one function does none of it.
if [ "$(basename "${BASH_SOURCE[1]:-}")" = "build.sh" ]; then
  moybyte_enter_image "${BASH_SOURCE[1]}" "$@"
  moybyte_board_lock "${BASH_SOURCE[1]}"
  moybyte_build_epoch
  MOYBYTE_T0="${EPOCHREALTIME//[.,]/}"
  MOYBYTE_BUILD_DIR="${SCRIPT_DIR:-$(cd "$(dirname "${BASH_SOURCE[1]}")" && pwd)}"
  MOYBYTE_CCACHE0="$(moybyte_ccache_counts)"
  moybyte_phase toolchain
  trap 'moybyte_build_times $?' EXIT
fi
