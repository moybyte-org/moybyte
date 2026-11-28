#!/usr/bin/env bash
# The site tools/site_local.sh assembled, deployed to Cloudflare Pages:
#
#   tools/site_deploy_cf.sh [--dir DIR] [--project NAME] [--branch B] [--wrangler]
#
#   --dir      the assembled site (default: _site in this checkout)
#   --project  the Pages project (default: moybyte-os)
#   --branch   the deployment's branch: the project's production branch
#              (master) publishes the site, any other a preview (default: master)
#
# The site's Functions (functions/: releases/ serves the R2 bucket bound in
# wrangler.toml) deploy only with wrangler, which bundles them and applies
# that binding, so a tree that has them deploys with wrangler. Two ways in:
#
#   cf            the Cloudflare CLI's login (`cf auth login`). `cf` asks for
#                 the project's short-lived upload token, wrangler's
#                 `pages project upload` sends the files under it (hashed,
#                 only those Pages does not hold yet; retried with a fresh
#                 token, since a token can expire mid-upload), and `cf` makes
#                 the deployment from the manifest it wrote, with _headers.
#   --wrangler    `wrangler pages deploy` from this checkout (its functions/
#                 and wrangler.toml), signed in by `wrangler login` or by
#                 CLOUDFLARE_API_TOKEN (a token with Pages: Edit) and
#                 CLOUDFLARE_ACCOUNT_ID from the environment. Taken also when
#                 the tree has functions/, or `cf` is absent or signed out.
#
# Neither the token nor the account id is ever printed. The project must
# exist (the script says how to make it); this makes nothing but a deployment.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIR="${ROOT}/_site"
PROJECT=moybyte-os
BRANCH=master
MODE=cf
while [ $# -gt 0 ]; do
  case "$1" in
    --dir) DIR="$2"; shift 2 ;;
    --project) PROJECT="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    --wrangler) MODE=wrangler; shift ;;
    -h|--help) sed -n '2,28p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "!! unknown argument: $1" >&2; exit 2 ;;
  esac
done
WRANGLER=(npx -y wrangler@4.160.1)
export WRANGLER_SEND_METRICS=false

die() { echo "!! $*" >&2; exit 1; }

[ -f "${DIR}/index.html" ] || die "no site at ${DIR}: tools/site_local.sh assembles it"
[ -f "${DIR}/_headers" ] || die "${DIR} has no _headers: the site needs its CORS headers (site/_headers)"
OVER=$(find "${DIR}" -type f -size +25M -printf '%P ')
[ -z "${OVER}" ] || die "over Pages' 25 MiB a file: ${OVER}"

COMMIT=$(git -C "${ROOT}" rev-parse HEAD)
MESSAGE=$(git -C "${ROOT}" log -1 --format=%s | cut -c1-300)

if [ "${MODE}" = cf ] && [ -d "${ROOT}/functions" ]; then
  echo "== functions/ here: deploying with wrangler, which carries them"
  MODE=wrangler
fi
if [ "${MODE}" = cf ]; then
  if ! command -v cf >/dev/null || ! cf auth whoami 2>/dev/null | grep -q '"authenticated": *true'; then
    echo "!! cf is not installed or not signed in: deploying with wrangler and CLOUDFLARE_API_TOKEN"
    MODE=wrangler
  fi
fi

if [ "${MODE}" = wrangler ]; then
  if [ -z "${CLOUDFLARE_API_TOKEN:-}" ]; then
    "${WRANGLER[@]}" whoami 2>/dev/null | grep -q "You are logged in" \
      || die "wrangler is not signed in: wrangler login, or set CLOUDFLARE_API_TOKEN"
  fi
  cd "${ROOT}"
  exec "${WRANGLER[@]}" pages deploy "${DIR}" --project-name "${PROJECT}" \
    --branch "${BRANCH}" --commit-hash "${COMMIT}" --commit-message "${MESSAGE}"
fi

cf -q pages projects get "${PROJECT}" >/dev/null 2>&1 \
  || die "no Pages project ${PROJECT}: make it once with
   cf pages projects create --name ${PROJECT} --production-branch master"

WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT
MANIFEST="${WORK}/manifest.json"
jwt() {
  cf -q pages projects get-upload-token "${PROJECT}" \
    | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{const j=JSON.parse(s);
        const t=(j.result||j).jwt;if(!t)process.exit(1);process.stdout.write(t)})'
}
for attempt in 1 2 3 4 5; do
  token="$(jwt)" || die "cf gave no upload token for ${PROJECT}"
  if CF_PAGES_UPLOAD_JWT="${token}" "${WRANGLER[@]}" pages project upload "${DIR}" \
       --output-manifest-path "${MANIFEST}"; then
    break
  fi
  [ "${attempt}" -lt 5 ] || die "the upload failed five times"
  echo "!! the upload stopped (attempt ${attempt}); again with a fresh token"
done
unset token

cf pages projects deployments create "${PROJECT}" --manifest "@${MANIFEST}" \
  --file "${DIR}/_headers" --branch "${BRANCH}" \
  --commit-hash "${COMMIT}" --commit-message "${MESSAGE}" --commit-dirty false \
  | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{const j=JSON.parse(s);
      const d=j.result||j;console.log("deployed %s: %s (%s)",d.id,d.url,d.environment)})'
