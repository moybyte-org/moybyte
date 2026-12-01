#!/usr/bin/env bash
# os.moybyte.com assembled on this machine into one folder that any static
# host serves (tools/site_deploy_cf.sh sends it to Cloudflare Pages):
#
#   tools/site_local.sh [--dev DIR] [--out DIR] [--pull] [--carts DIR] [--r2-local STATE]
#
#   /          this checkout's tree, the stable site (run it from master's)
#   /dev/      the dev tree's, DIR (default: _dev in this checkout, made with
#              `git worktree add` at dev when absent; --pull moves it to dev
#              first); its flasher names the images under /firmware/, which
#              holds each release image once
#   /dev/official/  the dev channel's index: the dev tree's official carts
#              and every board's carts-<board>.json of them, signed with
#              $MOYBYTE_OTA_SIGNING_KEY (tools/web_pack.py dev-index), which
#              a dev build (moy_ota.DEV_INDEX) and the dev player read as
#              their own
#   /console/  My consoles and the packs, by this tree's tools/os_site.py
#              when it has one, else the dev tree's
#   /carts/    moybyte-org/carts' shelf, Get Carts' default index
#              (cart_index.DEFAULT_INDEXES) and the files beside it: the
#              folder --carts names (default: ../carts/_site beside this
#              checkout), as that repository's scripts/pages.py and
#              sign_index.py assemble it, copied as it is
#   /releases/ not a folder: functions/releases/ serves the R2 bucket there
#              (wrangler.toml, tools/release_store.py)
#   /_headers  site/_headers: the response headers the site depends on
#   /404.html  site/404.html: Cloudflare Pages answers a missing path with it
#              and a 404, as GitHub Pages does (without one, Pages serves
#              index.html with a 200 for every missing path)
#
# dev and master are each the furthest of the local branch and every
# remote's (`tools/worktree.py furthest`, which fetches them first): no
# remote is trusted to be current.
#
# The firmware images and the packs come from the rolling releases
# (firmware-latest, firmware-beta) in the R2 bucket, each folder listed by
# the cf CLI under its login and its files read from
# os.moybyte.com/releases/ over HTTPS, eight at once
# (tools/release_store.py), or from wrangler's local bucket in STATE
# (--r2-local). Each step that the workflow lets fail
# (continue-on-error) fails the same way here: a wasm build that breaks
# leaves its page with a notice in place of its player, a dev site or a
# console folder that does not assemble is dropped, and the run ends non-zero
# with what is missing. The stable site's assembly failing stops it.
#
# Last, it checks the folder against Cloudflare Pages' limits (20,000 files,
# 25 MiB a file) and prints its size and its largest files.
set -uo pipefail

STABLE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEV="${STABLE}/_dev"
OUT="${STABLE}/_site"
CARTS="${STABLE}/../carts/_site"
PULL=0
R2=()
while [ $# -gt 0 ]; do
  case "$1" in
    --dev) DEV="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --pull) PULL=1; shift ;;
    --carts) CARTS="$2"; shift 2 ;;
    --r2-local) R2=(--r2-local "$(realpath -m "$2")"); shift 2 ;;
    -h|--help) sed -n '2,47p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "!! unknown argument: $1" >&2; exit 2 ;;
  esac
done
DEV="$(realpath -m "${DEV}")"
OUT="$(realpath -m "${OUT}")"

die() { echo "!! $*" >&2; exit 1; }
note() { echo "== $*"; }
MISSING=()

if [ ${#R2[@]} -eq 0 ]; then
  command -v cf >/dev/null || die "the cf CLI is not installed (it lists the release bucket)"
fi
command -v node >/dev/null || die "node (22) is not on PATH: the hero's stills need it"
command -v google-chrome >/dev/null || die "google-chrome is not on PATH: the hero's stills need it"

# The dev tree: one this script made (or was pointed at), never this checkout.
furthest() { python3 "${STABLE}/tools/worktree.py" furthest "$1"; }
if [ ! -e "${DEV}/.git" ]; then
  REF="$(furthest dev)" || die "cannot read dev"
  note "dev tree: git worktree add ${DEV} at ${REF}"
  git -C "${STABLE}" worktree add -q --detach "${DEV}" "${REF}" || die "cannot make ${DEV}"
elif [ "${PULL}" = 1 ]; then
  [ -z "$(git -C "${DEV}" status --porcelain --untracked-files=no)" ] \
    || die "${DEV} has local changes: --pull would drop them"
  REF="$(furthest dev)" && git -C "${DEV}" checkout -q --detach "${REF}" \
    || die "cannot move ${DEV} to dev"
fi
MASTER="$(furthest master 2>/dev/null)"
[ -n "${MASTER}" ] && [ "$(git -C "${STABLE}" rev-parse HEAD)" = "$(git -C "${STABLE}" rev-parse "${MASTER}")" ] \
  || echo "!! ${STABLE} is not at master (${MASTER:-none}): the stable site is its tree as it stands"
note "stable: $(git -C "${STABLE}" log -1 --format='%h %cs %s' | cut -c1-90)"
note "dev:    $(git -C "${DEV}" log -1 --format='%h %cs %s' | cut -c1-90)"

# Both trees run on this checkout's venv (its zopfli; build.sh takes
# <tree>/.venv/bin/python), linked into the dev tree as tools/worktree.py links it.
PY="${STABLE}/.venv/bin/python"
[ -x "${PY}" ] || PY=python3
"${PY}" -c 'import zopfli' 2>/dev/null || die "${PY} has no zopfli (make setup, or pip install zopfli==0.4.3)"
if [ ! -e "${DEV}/.venv" ] && [ -d "${STABLE}/.venv" ]; then
  ln -s "$(readlink -f "${STABLE}/.venv")" "${DEV}/.venv"
fi

START=$(date +%s)
step() { note "$1 ($(( $(date +%s) - START ))s)"; }

step "the browser console (stable)"
mkdir -p "${STABLE}/firmware/web_runner/.build"
"${STABLE}/firmware/web_runner/build.sh" --site >"${STABLE}/firmware/web_runner/.build/site.log" 2>&1 \
  || { MISSING+=("the stable player (firmware/web_runner/.build/site.log)"); echo "!! the stable wasm build failed"; }

step "the browser console (dev)"
mkdir -p "${DEV}/firmware/web_runner/.build"
[ -e "${DEV}/firmware/web_runner/.build/emsdk" ] || [ -L "${DEV}/firmware/web_runner/.build/emsdk" ] \
  || ln -s "$(readlink -f "${STABLE}/firmware/web_runner/.build/emsdk")" "${DEV}/firmware/web_runner/.build/emsdk"
"${DEV}/firmware/web_runner/build.sh" --site >"${DEV}/firmware/web_runner/.build/site.log" 2>&1 \
  || { MISSING+=("the dev player (${DEV}/firmware/web_runner/.build/site.log)"); echo "!! the dev wasm build failed"; }

step "the firmware images"
for tree in "${STABLE}" "${DEV}"; do
  rm -rf "${tree}/dist/ci-firmware"
  (cd "${tree}" && "${PY}" tools/fetch_ci_firmware.py --release firmware-latest \
     --out dist/ci-firmware/stable "${R2[@]}") || MISSING+=("firmware-latest's images for ${tree}")
  (cd "${tree}" && "${PY}" tools/fetch_ci_firmware.py --release firmware-beta \
     --out dist/ci-firmware/beta "${R2[@]}") || echo "!! no beta images for ${tree}: its picker offers stable only"
done

# The stills are captured with dev's browsershot.mjs, as the workflow does;
# this checkout's own copy is put back after.
step "the stable site"
SHOT="${STABLE}/firmware/web_runner/browsershot.mjs"
SHOT_KEEP="$(mktemp)"
cp "${SHOT}" "${SHOT_KEEP}"
trap 'cp "${SHOT_KEEP}" "${SHOT}"; rm -f "${SHOT_KEEP}"' EXIT
cp "${DEV}/firmware/web_runner/browsershot.mjs" "${SHOT}"
(cd "${STABLE}" && "${PY}" site/build.py --out "${OUT}" --firmware dist/ci-firmware) \
  || die "the stable site did not assemble"
cp "${SHOT_KEEP}" "${SHOT}"

step "the dev site"
share=(); grep -q -- --share-firmware "${DEV}/site/build.py" && share=(--share-firmware "${OUT}")
(cd "${STABLE}" && "${PY}" "${DEV}/site/build.py" --channel dev --out "${OUT}/dev" \
   --firmware "${DEV}/dist/ci-firmware" "${share[@]}") \
  || { rm -rf "${OUT:?}/dev"; MISSING+=("/dev/ (the dev tree's site/build.py failed)"); }

step "the dev channel's index"
if [ -d "${OUT}/dev" ]; then
  rm -rf "${OUT:?}/dev/official"
  if grep -q dev-index "${DEV}/tools/web_pack.py"; then
    (cd "${DEV}" && "${PY}" tools/web_pack.py dev-index "${OUT}/dev/official") \
      || { rm -rf "${OUT:?}/dev/official"; MISSING+=("/dev/official/ (the dev channel's index; it is signed with MOYBYTE_OTA_SIGNING_KEY)"); }
  else
    echo "!! the dev tree's tools/web_pack.py has no dev-index: no /dev/official/"
  fi
fi

step "My consoles and the packs"
tree="${STABLE}"; [ -f "${tree}/tools/os_site.py" ] || tree="${DEV}"
(
  set -e
  cd "${STABLE}"
  rm -rf dist/packs
  # One download a file: a dropped connection is retried, and a retry
  # fetches the folder again.
  packs() { for _ in 1 2 3; do "${PY}" "${tree}/tools/pack_store.py" fetch "$1" "$2" "${R2[@]}" && return 0; done; return 1; }
  packs firmware-latest dist/packs/stable
  dev=()
  if packs firmware-beta dist/packs/beta; then
    dev=(--dev dist/packs/beta)
  else
    echo "!! no beta packs: the store holds the stable release's alone"
  fi
  "${PY}" "${tree}/tools/os_site.py" build "${OUT}" --stable dist/packs/stable "${dev[@]}"
) || { rm -rf "${OUT:?}/console"; MISSING+=("/console/ (My consoles and the packs)"); }

step "Get Carts' shelf"
rm -rf "${OUT:?}/carts"
if [ -f "${CARTS}/index.json" ]; then
  cp -r "${CARTS}" "${OUT}/carts"
else
  MISSING+=("/carts/ (no index.json in ${CARTS}: --carts names moybyte-org/carts' assembled site)")
fi

cp "${STABLE}/site/_headers" "${STABLE}/site/404.html" "${OUT}/"

step "assembled"
FILES=$(find "${OUT}" -type f | wc -l)
note "${OUT}: $(du -sh "${OUT}" | cut -f1), ${FILES} files; the largest:"
find "${OUT}" -type f -printf '%s\t%P\n' | sort -rn | head -8 \
  | awk -F'\t' '{printf "   %8.2f MiB  %s\n", $1/1048576, $2}'
OVER=$(find "${OUT}" -type f -size +25M -printf '%P\n')
[ -z "${OVER}" ] || MISSING+=("a deployable folder: over Cloudflare Pages' 25 MiB a file: ${OVER}")
[ "${FILES}" -le 20000 ] || MISSING+=("a deployable folder: ${FILES} files, over Cloudflare Pages' 20,000")

if [ ${#MISSING[@]} -gt 0 ]; then
  printf '!! missing: %s\n' "${MISSING[@]}"
  exit 1
fi
note "done in $(( $(date +%s) - START ))s"
