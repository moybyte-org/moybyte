#!/usr/bin/env bash
# The gate before every push: the host suite in CI's OS, and what CI does not
# run (the browser suites and the board images), here.
#
#   tools/preflight.sh          # the host job, in CI's own order
#   tools/preflight.sh --web    # ...plus the browser suites in real Chrome
#   tools/preflight.sh --no-web # ...without them even where the change reaches them
#   tools/preflight.sh --full   # the host job even when only docs changed
#   tools/preflight.sh --firmware     # ...plus every board's image, built here
#   tools/preflight.sh --no-firmware  # ...without them even where the change reaches them
#   tools/preflight.sh --quick  # only the few tests a merge breaks most, before a board is
#                               # flashed (tools/preflight_quick_suites.txt); it stamps nothing
#   tools/preflight.sh --native # the host suite and the board images on this machine's OS
#   tools/preflight.sh --help   # these lines, and nothing run (-h)
#
# The host suite -- the desktop MicroPython it drives, the main suite and the
# serial tests -- runs in CI's OS: an ubuntu 26.04 container with Python 3.11
# (tools/ci_image/run.sh, which says how). This machine's older glibc and
# OpenSSH passed what the runner's failed: C23's const-preserving bsearch and
# strchr (9546bd7bd) and the current ssh-copy-id (2f6278bb7). With no Docker
# the default FAILS rather than falling back; `--native` is the quick run on
# this OS, chosen. Everything else -- the browser builds and suites, the docs
# check, the toolchain fetches, the tour, the board images -- runs here.
#
# The browser suites (tools/preflight_web_suites.txt) run on their own when the
# change touches what they drive (`web_touched`, below); `--web` forces them,
# `--no-web` skips them. Every board's image is built (`tools/board.py pass
# --all --build-only`) when the change touches what an image is built from
# (`firmware_touched`); `--firmware` forces it, `--no-firmware` skips it: an
# image under its board's headroom floor, or a board whose staged modules no
# longer compile, fails here instead of after the push. A warm build is a
# minute or two a board. It runs in a worktree or in a clone with none, never
# in the main checkout worktrees hang off (tools/board_pass.py says why). The
# images build in the board image (tools/ci_image/board.sh, which each build.sh
# enters itself), with no fallback either: `--native` builds them on this
# machine's toolchain (MOYBYTE_BUILD_NATIVE=1). Neither lane runs anywhere else: GitHub Actions
# runs the host suite alone (.github/workflows/ci.yml).
#
# The change base is dev as tools/worktree.py reads it: the furthest of the
# local dev and every remote's (`tools/worktree.py furthest dev`, which fetches
# them first), so a remote nobody pushes any more cannot widen the change to
# everything landed since; PREFLIGHT_BASE names another.
#
# A branch whose changes against that base are ALL documents (`*.md`, anything
# under `docs/`) runs the docs check, the look-shot tests and every test file
# that names a changed file, and nothing else: no source moved, so no derived
# artifact can have gone stale. The main suite runs across cores as `make test`
# does; CI's serial run is still the net for a test that only fails in order.
#
# WHY THIS EXISTS. `make test` is not the CI job. It is the part that needs
# nothing but the venv, and the steps it leaves out are the ones that compare a
# DERIVED ARTIFACT against the sources it was built from. Those are exactly the
# steps that break when you change a source and forget the artifact, and that is
# a class rather than an incident -- on 2026-09-11 alone it cost a stale
# `runner/` in moy-spec (caught only by CI, after a push), a stale
# `unix-micropython` blob here (`make test` green until the web bundle was
# rebuilt under it), and a regenerated `ports/p8` set.
#
# THE ORDER IS LOAD-BEARING, which is the other half of why this is a script and
# not a list in a README:
#
#   * `make unix-micropython` must run AFTER any `firmware/web_runner/build.sh`,
#     because the binary names the web bundle's digest and the cached one is
#     not rebuilt by a bundle rebuild. Out of order, `tests/test_web_blob.py`
#     fails with a digest mismatch that reads like a generator bug. (Its own
#     assertion message says so, which is how that afternoon ended.)
#   * the tests marked `serial` run ALONE: what they measure is real time on a
#     machine with nothing else to do. What a console alone reads of the
#     machine (a game's tick cost, the bar's minute) stands still in every
#     test (tests/conftest.py's `_steady_console`), so those need no mark.
#   * the headless tour gets a FRESH save dir. A warm `~/.moybyte/projects`
#     holds carts from whatever was seeded months ago -- one of them still calls
#     `spr_batch`, retired 2026-08-14 -- so the tour fails on this machine and
#     passes in CI, which starts from an empty checkout. That is the same stale
#     artifact in a third costume.
#
# A STEP THAT FAILS says its failed tests first, one a line, then the end of
# its output, and keeps the names beside the stamps with the commit
# (`failed.jsonl`, tools/preflight_stamp.py) and all it said in a file there,
# which it names.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/.." && pwd)"
cd "${ROOT}"

PY="${ROOT}/.venv/bin/python"
WEB=0
NOWEB=0
FULL=0
FIRMWARE=0
NOFIRMWARE=0
NATIVE=0
QUICK=0
usage() { sed -n '2,/--help/s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"; }
for arg in "$@"; do
  case "${arg}" in
    -h|--help) usage; exit 0 ;;
    --web) WEB=1 ;;
    --no-web) NOWEB=1 ;;
    --full) FULL=1 ;;
    --firmware) FIRMWARE=1 ;;
    --no-firmware) NOFIRMWARE=1 ;;
    --native) NATIVE=1 ;;
    --quick) QUICK=1 ;;
    *) { echo "preflight: no flag ${arg}; nothing was run"; echo; usage; } >&2; exit 2 ;;
  esac
done
# A green run stamps the commit it checked (tools/preflight_stamp.py), which
# the pre-push hook asks of a push of dev or master: only when the tree
# has no tracked change when the run starts and none, at the same commit, when
# it ends, so the stamp names exactly what was checked.
STAMP_HEAD="$(git rev-parse HEAD 2>/dev/null)"
[ -z "$(git status --porcelain --untracked-files=no 2>/dev/null)" ] || STAMP_HEAD=""
stamp_green() {                 # stamp_green LANE
  if [ -z "${STAMP_HEAD}" ] || [ "$(git rev-parse HEAD)" != "${STAMP_HEAD}" ] \
     || [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    printf 'preflight: NOT stamped -- the tree had tracked changes or moved, so no commit is the one checked\n'
    return 0
  fi
  "${PY}" tools/preflight_stamp.py write "${STAMP_HEAD}" lane="$1" \
    web="${WEB}" firmware="${FIRMWARE}" native="${NATIVE}" || true
}
TOUR_DIR="$(mktemp -d)"
trap 'rm -rf "${TOUR_DIR}"' EXIT

fails=0
failed=()
# Each step's wall time, printed as it ends, tabled at the end and appended to
# the machine's shared timing log (tools/timings.py).
now_ms() { local t="${EPOCHREALTIME//[.,]/}"; echo $(( t / 1000 )); }
dur() {                         # dur MS -> 3.2s / 14m32s
  local ms="$1"
  if [ "${ms}" -lt 60000 ]; then
    printf '%d.%ds' $(( ms / 1000 )) $(( ms % 1000 / 100 ))
  else
    printf '%dm%02ds' $(( ms / 60000 )) $(( ms % 60000 / 1000 ))
  fi
}
T0="$(now_ms)"
lanes=()
lane_ms=()
step() {                        # step "name" cmd...
  local name="$1"; shift
  local t ms
  printf '== %s\n' "${name}"
  t="$(now_ms)"
  : > /tmp/preflight.$$              # a red test's reason while the step runs (tests/red_now.py)
  tail -n +1 -f /tmp/preflight.$$ 2>/dev/null | sed -un 's/^RED | /   ! /p' &
  local reader=$! rc=0
  "$@" > /tmp/preflight.$$ 2>&1 || rc=$?
  kill "${reader}" 2>/dev/null || true       # (and tail ends with its pipe)
  wait "${reader}" 2>/dev/null || true
  if [ "${rc}" = 0 ]; then
    ms=$(( $(now_ms) - t ))
    printf '   ok  %s\n' "$(dur "${ms}")"
  else
    ms=$(( $(now_ms) - t ))
    printf '   FAIL  %s\n' "$(dur "${ms}")"
    "${PY}" tools/preflight_stamp.py failed "${name}" /tmp/preflight.$$ \
      || sed 's/^/   | /' /tmp/preflight.$$ | tail -25
    fails=$((fails + 1))
    failed+=("${name}")
  fi
  rm -f /tmp/preflight.$$
  lanes+=("${name}")
  lane_ms+=("${ms}")
}
TOOL=preflight
lane_times() {                # lane_times STATUS: the table, then the shared log
  local total i args=()
  total=$(( $(now_ms) - T0 ))
  printf '\n'
  for i in "${!lanes[@]}"; do
    printf '  %9s  %s\n' "$(dur "${lane_ms[$i]}")" "${lanes[$i]}"
    args+=("${TOOL}/${lanes[$i]}=$(( lane_ms[i] / 1000 )).$(( lane_ms[i] % 1000 / 100 ))")
  done
  printf '  %9s  total\n' "$(dur "${total}")"
  "${PY}" tools/timings.py add --tool "${TOOL}" --status "$1" \
    "${TOOL}=$(( total / 1000 )).$(( total % 1000 / 100 ))" "${args[@]}" || true
  TOTAL_DUR="$(dur "${total}")"
}

# The host suite's prefix: CI's OS, or this one under --native. The container
# mounts its own venv at the same path, so "${PY}" names the right one in both.
IN=()
if [ "${NATIVE}" = "0" ]; then
  tools/ci_image/run.sh --check || exit 2
  IN=(tools/ci_image/run.sh)
fi
PYTEST=("${IN[@]}" env -u PYTHONPATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "${PY}" -m pytest)

say_failed() {
  printf '\npreflight: %d step(s) failed in %s:\n' "${fails}" "${TOTAL_DUR}"
  printf '   %s\n' "${failed[@]}"
}

quick_suites() {                # quick_suites first|then
  sed -n "s/^$1 //p" tools/preflight_quick_suites.txt
}
quick_stop() {                  # the run ends here where a step failed
  [ "${fails}" -eq 0 ] && return 0
  lane_times fail
  say_failed
  exit 1
}
if [ "${QUICK}" = "1" ]; then
  TOOL=preflight-quick
  step "docs agree with the tree" "${PY}" tools/check_docs.py
  [ "${NATIVE}" = "1" ] || step "the CI image and its venv" "${IN[@]}" true
  mapfile -t suites < <(quick_suites first)
  step "the tests that read the tree" "${PYTEST[@]}" -p xdist -n auto -q -m "not serial" "${suites[@]}"
  quick_stop
  step "desktop MicroPython with the native usermods" "${IN[@]}" make unix-micropython
  mapfile -t suites < <(quick_suites then)
  step "layers, layouts, tools" "${PYTEST[@]}" -p xdist -n auto -q -m "not serial" "${suites[@]}"
  quick_stop
  lane_times ok
  printf '\npreflight: the quick set is green in %s. Nothing is stamped: a push needs the whole preflight.\n' "${TOTAL_DUR}"
  exit 0
fi

BASE="${PREFLIGHT_BASE:-$("${PY}" tools/worktree.py furthest dev)}" || exit 2
changed() {                     # every path changed against BASE
  { git diff --name-only "${BASE}"...HEAD 2>/dev/null
    git diff --name-only HEAD
    git ls-files --others --exclude-standard; } | sort -u
}
docs_only() {
  local files f
  files="$(changed)"
  [ -n "${files}" ] || return 1
  while IFS= read -r f; do
    case "${f}" in
      *.md|docs/*) ;;
      *) return 1 ;;
    esac
  done <<< "${files}"
}

# Whether the change touches what the browser suites drive.
web_touched() {
  local f
  while IFS= read -r f; do
    case "${f}" in
      firmware/web_runner/*|runtime/*|device/*|system_carts/*|native/*|ports/jet/*) return 0 ;;
      tests/test_web_*|tests/web_e2e.py|tests/cart_store_fixtures.py) return 0 ;;
      tests/fixtures/*|tests/test_moy_tty.py|tests/test_live_link.py|tests/test_espnow_link.py|tests/tier_frame.py|tests/crypto_vectors.py) return 0 ;;
      tools/jet_cart.py|tools/zopfli_gz.py|tools/gen_web_blob.py|tools/wasm_cart.py|tools/gen_chime.py) return 0 ;;
      tools/p8_import.py|tools/p8_lua_port.py|tools/p8_writer.py) return 0 ;;
      tools/os_site.py|tools/pack_store.py|site/os/*|site/build.py|site/film.js) return 0 ;;
      tools/preflight_web_suites.txt) return 0 ;;
    esac
  done <<< "$(changed)"
  return 1
}

# The browser suites: tools/preflight_web_suites.txt's files, which name every
# suite gated on MOYBYTE_WEB_E2E (tests/test_preflight_web_filter.py).
web_suites() {
  grep -v '^#' tools/preflight_web_suites.txt | grep -o 'tests/[A-Za-z0-9_]*\.py'
}

# Those suites with teeth: a missing prerequisite fails rather than skips
# (MOYBYTE_REQUIRE_WEB_E2E), and a run that skipped anything proves nothing,
# so it fails. Like the host suite, the tests marked `serial` (a chime heard on
# the beat needs an audio thread the other Chromes do not starve) run alone
# after the rest.
browser_suites() {
  local xml="${TOUR_DIR}/web-e2e.xml" xml1="${TOUR_DIR}/web-e2e-serial.xml" suites rc
  mapfile -t suites < <(web_suites)
  [ "${#suites[@]}" -gt 0 ] || { echo "no suites in tools/preflight_web_suites.txt"; return 1; }
  env MOYBYTE_WEB_E2E=1 MOYBYTE_REQUIRE_WEB_E2E=1 "${PY}" -m pytest -p xdist -n 4 -rs -q \
    -m "not serial" --junitxml="${xml}" "${suites[@]}" || return 1
  rc=0
  env MOYBYTE_WEB_E2E=1 MOYBYTE_REQUIRE_WEB_E2E=1 "${PY}" -m pytest -rs -q \
    -m serial --junitxml="${xml1}" "${suites[@]}" || rc=$?
  [ "${rc}" = 0 ] || [ "${rc}" = 5 ] || return 1     # 5: no serial test among them
  "${PY}" - "${xml}" "${xml1}" <<'PY'
import os
import sys
import xml.etree.ElementTree as ET
suites = [s for x in sys.argv[1:] if os.path.exists(x)
          for s in ET.parse(x).getroot().iter("testsuite")]
tests = sum(int(s.get("tests", 0)) for s in suites)
skipped = sum(int(s.get("skipped", 0)) for s in suites)
if skipped or not tests:
    sys.exit("the browser suites did not run: %d collected, %d skipped" % (tests, skipped))
PY
}

# Whether the change touches what a board's image is built from.
firmware_touched() {
  local f
  while IFS= read -r f; do
    case "${f}" in
      firmware/*|runtime/*|system_carts/*|device/*|native/*|patches/*) return 0 ;;
      tools/esp32_build_lib.sh|tools/board_config.py|tools/gen_web_blob.py) return 0 ;;
      tools/zopfli_gz.py|tools/gen_device_carts.py|tools/p8_import.py) return 0 ;;
      tools/p8_lua_port.py|tools/p8_writer.py) return 0 ;;
    esac
  done <<< "$(changed)"
  return 1
}

if [ "${FULL}" = "0" ] && [ "${WEB}" = "0" ] && [ "${FIRMWARE}" = "0" ] && docs_only; then
  printf 'preflight: only documents changed -- the docs lane (--full runs everything)\n'
  named=()
  while IFS= read -r f; do
    base="$(basename "${f}")"
    while IFS= read -r t; do named+=("${t}"); done \
      < <(grep -lF -- "${base}" tests/test_*.py 2>/dev/null)
  done <<< "$(changed)"
  mapfile -t named < <(printf '%s\n' tests/test_look_shots.py tests/test_editor_look.py "${named[@]}" | sort -u)
  step "docs agree with the tree"  "${PY}" tools/check_docs.py
  [ "${NATIVE}" = "1" ] || step "the CI image and its venv" "${IN[@]}" true
  step "desktop MicroPython with the native usermods" "${IN[@]}" make unix-micropython
  step "tests that name a changed document" \
    "${PYTEST[@]}" -p xdist -n auto -q "${named[@]}"
  if [ "${fails}" -ne 0 ]; then
    lane_times fail
    say_failed
    exit 1
  fi
  lane_times ok
  stamp_green docs
  printf '\npreflight: green in %s (docs lane). A push should be too.\n' "${TOTAL_DUR}"
  exit 0
fi

if [ "${WEB}" = "0" ] && [ "${NOWEB}" = "0" ] && web_touched; then
  printf 'preflight: the change reaches the browser suites -- the web lane is on (--no-web skips it)\n'
  WEB=1
fi

# The browser console first, whatever changed: the suite's
# test_web_system_persist drives the built dist/ when one is there (CI's host
# job has none and skips it), and a dist/ from before a rebase fails it for
# code this branch never touched. Then the binary, which bakes that bundle.
# Not cached-and-skipped: a stale binary is the failure this is here to catch,
# and a warm build is under a minute. The browser console and the board images
# build with a host library that has no inflater's part
# (runtime/host/host_native.py), as on a tree with no desktop MicroPython.
NO_INFLATER=(env MOYHOST_NO_INFLATER=1)
step "browser console builds"                       "${NO_INFLATER[@]}" firmware/web_runner/build.sh
# Its add-on lives in every board's store, and a board's install
# (tools/store_image.py) is written only after its image builds: the check
# reads each store from the board's partition table, so a bundle that outgrows
# one fails here, image or not.
step "the browser console add-on fits every board's store" "${PY}" tools/store_image.py --check
[ "${NATIVE}" = "1" ] || step "the CI image and its venv" "${IN[@]}" true
step "desktop MicroPython with the native usermods" "${IN[@]}" make unix-micropython
step "docs agree with the tree"                     "${PY}" tools/check_docs.py
# CI's cached step: the toolchain the showcase cart's goldens build with,
# fetched by its pinned sha256 when absent (a no-op when it is here).
step "wasi-sdk for the compiled showcase cart and the WASI commands" "${PY}" tools/jet_cart.py --toolchain
# CI's cached step too: the pinned wamrc the AOT checks compile with, fetched
# and hash-checked when absent.
step "the pinned wamrc for the AOT checks"          "${PY}" tools/wasm_module.py compilers
step "suite (serial excluded)" \
  "${PYTEST[@]}" -p xdist -n auto -q -m "not serial"
step "serial suite, alone"     "${PYTEST[@]}" -q -m serial
step "headless tour (fresh save dir)" \
  "${PY}" tools/simulate_desktop.py --demo --strict \
    --gif "${TOUR_DIR}/demo.gif" --save-dir "${TOUR_DIR}/projects"

if [ "${WEB}" = "1" ]; then
  # On by `web_touched` above or --web. The suites drive the `dist/` built at
  # the top and the site's `dist_site/`, built here.
  step "the site's browser console builds"       "${NO_INFLATER[@]}" firmware/web_runner/build.sh --site
  step "browser suites in real Chrome, none skipped" browser_suites
fi

if [ "${FIRMWARE}" = "0" ] && [ "${NOFIRMWARE}" = "0" ] && firmware_touched; then
  printf 'preflight: the change reaches the board images -- the firmware lane is on (--no-firmware skips it)\n'
  FIRMWARE=1
fi
# The image builds hold the machine's build lock, the one a single board's
# build takes outside a preflight (`flock ~/.cache/moybyte-build.lock`), so
# such a build runs beside this preflight's host steps and never beside its
# image builds.
BUILD_LOCK=("${NO_INFLATER[@]}")
if command -v flock >/dev/null 2>&1; then
  mkdir -p "${HOME}/.cache"
  BUILD_LOCK+=(flock "${HOME}/.cache/moybyte-build.lock")
fi
if [ "${FIRMWARE}" = "1" ]; then
  if [ "${NATIVE}" = "1" ]; then
    export MOYBYTE_BUILD_NATIVE=1
  else
    tools/ci_image/board.sh --check || exit 2
  fi
  step "every board's image builds, above its headroom floor" \
    "${BUILD_LOCK[@]}" "${PY}" tools/board.py pass --all --build-only
fi

if [ "${fails}" -ne 0 ]; then
  lane_times fail
  say_failed
  exit 1
fi
lane_times ok
stamp_green full
printf '\npreflight: green in %s. A push should be too.\n' "${TOTAL_DUR}"
printf 'ON-GLASS IS NOT IN HERE: the board suites need a board CONNECTED to\n'
printf 'this machine. Whoever is at this checkout --\n'
printf 'person or agent -- runs them when one is plugged in, no permission\n'
printf 'needed. `tools/board.py ports` says which board is on which port.\n'
