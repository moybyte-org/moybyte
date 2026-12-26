#!/usr/bin/env bash
# Run a command in the board image: the `board` stage of
# tools/ci_image/Dockerfile (ubuntu 26.04, Python 3.11, ESP-IDF at the release
# and commit tools/upstream_pins.env names, patched, and its toolchains).
#
#   tools/ci_image/board.sh bash firmware/<board>/build.sh   # what build.sh does itself
#   tools/ci_image/board.sh --check     # is Docker here and reachable?
#   tools/ci_image/board.sh --image     # build the image if needed, print its tag
#
# The image is built here, once per change to what it is made of, and fetches
# ESP-IDF and its toolchains (~1.5 GB) as it builds. A machine with a slow
# link takes it from one that has it instead, under the same tag, which names
# the inputs, the UID and GID it is built for and, on an x86-64-v1 CPU, its
# Python's build (tools/ci_image/isa.sh): the same on both machines, so the
# image for an older CPU is built here with MOYBYTE_IMAGE_ISA=v1 (drop it for
# a machine like this one):
#   docker save "$(MOYBYTE_IMAGE_ISA=v1 tools/ci_image/board.sh --image)" \
#     | zstd -T0 -3 | ssh HOST 'zstd -d | docker load'
#
# Every firmware/*/build.sh enters it on its own (moybyte_enter_image in
# tools/esp32_build_lib.sh): the build runs this script with itself, and the
# copy inside the image does the work. MOYBYTE_BUILD_NATIVE=1 builds on this
# machine's toolchain instead (~/.espressif, its own Python and CMake).
#
# The tree is mounted at its own path, as tools/ci_image/run.sh mounts it, so
# a worktree's links into the main checkout and the absolute paths a build
# records resolve the same inside as out; the main checkout of a worktree is
# mounted read-only and its git directory read-write. What a build writes into
# the tree (the board's .build/ and dist/) is the same as natively, written as
# the calling UID and GID, which the image is built for.
#
# What a build compiles for the machine it runs on (the host library its
# staging imports, the Lua dumper the seed carts are signed through) goes to
# the tree's .build/, keyed by its inputs: in the image that is one named
# volume (`moybyte-board-build`) mounted over it for every tree, so a native
# run never loads what the image's compiler built against its newer C library.
#
# The compiler cache, ESP-IDF's component manager cache and the build's font
# cache live in ONE named volume at ~/.cache (`moybyte-board-cache`), for every
# checkout on the machine, so a worktree's first build reuses what another
# compiled, as ccache does natively. ~/.cache/moybyte is the host's: the timing
# log (tools/timings.py), the browser console packs a build stores and the
# configure lock, which a native build takes too; ~/.cache/moybyte-image, the
# image ledger's records (tools/image_ledger.py), is too. The Lua signing key the seed
# carts are signed with is passed in where $MOYBYTE_LUA_SIGNING_KEY names one,
# read-only, and so are the bench keys where $MOYBYTE_BENCH_KEYS names their
# folder; nothing else of $HOME is.
#
# The environment a build reads crosses by name: MOYBYTE_*, MPY_TAG, CI and
# SOURCE_DATE_EPOCH. Everything else is the image's.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/../.." && pwd -P)"

if ! command -v docker >/dev/null 2>&1; then
  echo "board image: no docker on this machine -- a board's image builds in the" >&2
  echo "             board image (tools/ci_image/board.sh). Install Docker, or" >&2
  echo "             build on this machine's toolchain: MOYBYTE_BUILD_NATIVE=1." >&2
  exit 2
fi
if ! docker info >/dev/null 2>&1; then
  echo "board image: docker is installed but this user cannot reach its daemon." >&2
  echo "             Start it, or add the user to the docker group:" >&2
  echo "               sudo usermod -aG docker \"\$USER\"   # then log in again" >&2
  echo "             or build on this machine's toolchain: MOYBYTE_BUILD_NATIVE=1." >&2
  exit 2
fi
[ "${1:-}" = "--check" ] && exit 0

# shellcheck source=../upstream_pins.env
source "${ROOT}/tools/upstream_pins.env"
uid="$(id -u)"
gid="$(id -g)"

# The image is named for everything it is made of: the Dockerfile, the pins and
# what its ESP-IDF patch layer reads (tools/esp32_idf_patches.sh and patches/). A change to any of them builds it again,
# from Docker's cache down to the first layer that changed.
inputs=("${HERE}/Dockerfile" "${ROOT}/tools/upstream_pins.env" "${ROOT}/tools/esp32_idf_patches.sh")
mapfile -t patches < <(cd "${ROOT}" && ls patches/*.patch)
image_key="$(cd "${ROOT}" && cat "${inputs[@]}" "${patches[@]}" | sha256sum | cut -c1-12)"
# shellcheck source=isa.sh
source "${HERE}/isa.sh"
isa="$(ci_python_isa)"
IMAGE="moybyte-board:${image_key}-${uid}-${gid}$(ci_isa_suffix "${isa}")"
VOL_CACHE="moybyte-board-cache"
VOL_BUILD="moybyte-board-build"

if ! docker image inspect "${IMAGE}" >/dev/null 2>&1; then
  if ! docker buildx version >/dev/null 2>&1; then
    echo "board image: ${IMAGE} is not here, and building it needs BuildKit (docker" >&2
    echo "             buildx), which this Docker lacks. Install the buildx plugin (as a" >&2
    echo "             user: ~/.docker/cli-plugins/docker-buildx), or take the image" >&2
    echo "             from a machine that has it (this script's header says how)." >&2
    exit 2
  fi
  echo "board image: building ${IMAGE} (once per change to what it is made of)" >&2
  echo "             ESP-IDF and its toolchains are a large download: many minutes," >&2
  echo "             with nothing printed until the image is built." >&2
  ctx="$(mktemp -d)"
  trap 'rm -rf "${ctx}"' EXIT
  mkdir -p "${ctx}/tools" "${ctx}/patches"
  cp "${ROOT}/tools/esp32_idf_patches.sh" "${ctx}/tools/"
  (cd "${ROOT}" && cp "${patches[@]}" "${ctx}/patches/")
  docker build -q --target board -t "${IMAGE}" \
    --build-arg HOST_UID="${uid}" --build-arg HOST_GID="${gid}" \
    --build-arg IDF_VER="${MOYBYTE_IDF_VER}" --build-arg IDF_COMMIT="${MOYBYTE_IDF_COMMIT}" \
    --build-arg PYTHON_ISA="${isa}" \
    --build-context moybyte="${ctx}" "${HERE}" >/dev/null
  rm -rf "${ctx}"
  trap - EXIT
  docker image ls --format '{{.Repository}}:{{.Tag}}' moybyte-board \
    | grep -v "^${IMAGE}\$" | ci_same_isa "${isa}" | xargs -r docker image rm >/dev/null 2>&1 || true
fi
if [ "${1:-}" = "--image" ]; then echo "${IMAGE}"; exit 0; fi
[ "$#" -gt 0 ] || { sed -n '2,9p' "${BASH_SOURCE[0]}"; exit 2; }

# A new volume is created root-owned; hand it to the user once.
for v in "${VOL_CACHE}" "${VOL_BUILD}"; do
  if ! docker volume inspect "${v}" >/dev/null 2>&1; then
    docker volume create "${v}" >/dev/null
    docker run --rm --user 0 -v "${v}:/vol" "${IMAGE}" chown "${uid}:${gid}" /vol
  fi
done

mounts=(-v "${ROOT}:${ROOT}")
common="$(git -C "${ROOT}" rev-parse --path-format=absolute --git-common-dir)"
case "${common}" in
  "${ROOT}"/*) ;;
  *) main="$(dirname "${common}")"
     mounts=(-v "${main}:${main}:ro" -v "${common}:${common}" "${mounts[@]}") ;;
esac
mkdir -p "${ROOT}/.build"
CI_HOME=/home/ci                       # the image's HOME (tools/ci_image/Dockerfile)
mounts+=(-v "${VOL_CACHE}:${CI_HOME}/.cache" -v "${VOL_BUILD}:${ROOT}/.build")

# The machine's own moybyte cache: the timing log and the browser console
# packs a build stores (tools/gen_web_blob.py) are the host's, and so are the
# image records docs/perf/image.md is written from (tools/image_ledger.py).
mkdir -p "${HOME}/.cache/moybyte" "${HOME}/.cache/moybyte-image"
mounts+=(-v "${HOME}/.cache/moybyte:${CI_HOME}/.cache/moybyte"
         -v "${HOME}/.cache/moybyte-image:${CI_HOME}/.cache/moybyte-image")
envs=()
if [ -n "${MOYBYTE_TIMINGS:-}" ]; then
  timings="$(readlink -f "$(dirname "${MOYBYTE_TIMINGS}")")"
  mounts+=(-v "${timings}:${timings}")
  envs+=(-e "MOYBYTE_TIMINGS=${timings}/$(basename "${MOYBYTE_TIMINGS}")")
fi
for name in $(compgen -e); do
  case "${name}" in
    MOYBYTE_TIMINGS|MOYBYTE_BUILD_NATIVE|MOYBYTE_IN_IMAGE|MOYBYTE_BUILD_PYTHON|MOYBYTE_OTA_SIGNING_KEY) ;;
    MOYBYTE_LUA_SIGNING_KEY)
      # A path is mounted where it is; a PEM crosses by name, never on a
      # command line.
      if [ -f "${MOYBYTE_LUA_SIGNING_KEY}" ]; then
        key="$(readlink -f "${MOYBYTE_LUA_SIGNING_KEY}")"
        mounts+=(-v "${key}:${key}:ro")
        envs+=(-e "MOYBYTE_LUA_SIGNING_KEY=${key}")
      else
        envs+=(-e MOYBYTE_LUA_SIGNING_KEY)
      fi ;;
    MOYBYTE_BENCH_KEYS)
      bench="$(readlink -e "${MOYBYTE_BENCH_KEYS/#\~/${HOME}}")" || {
        echo "board image: \$MOYBYTE_BENCH_KEYS names no folder" >&2; exit 1; }
      mounts+=(-v "${bench}:${bench}:ro")
      envs+=(-e "MOYBYTE_BENCH_KEYS=${bench}") ;;
    MOYBYTE_*|MPY_TAG|CI|SOURCE_DATE_EPOCH) envs+=(-e "${name}") ;;
  esac
done

tty=()
[ -t 0 ] && [ -t 1 ] && tty=(-it)
wd="${PWD}"
case "${wd}" in "${ROOT}"|"${ROOT}"/*) ;; *) wd="${ROOT}" ;; esac

# The host's network: a build names this machine's LAN address in the image
# (tools/gen_web_blob.py's loader mirrors), as a native build does.
exec docker run --rm --init "${tty[@]}" --network host --user "${uid}:${gid}" -w "${wd}" \
  "${mounts[@]}" "${envs[@]}" "${IMAGE}" "$@"
