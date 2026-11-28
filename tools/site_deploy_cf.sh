#!/usr/bin/env bash
# The site tools/site_local.sh assembled, deployed to Cloudflare Pages:
#
#   tools/site_deploy_cf.sh [--dir DIR] [--project NAME] [--branch B]
#
#   --dir      the assembled site (default: _site in this checkout)
#   --project  the Pages project (default: moybyte-os)
#   --branch   the deployment's branch: the project's production branch
#              (master) publishes the site, any other a preview (default: master)
#
# `wrangler pages deploy` from this checkout: it bundles functions/
# (releases/ serves the R2 bucket) and applies wrangler.toml's binding of
# that bucket, which an upload of the files alone does not. Signed in by
# `wrangler login`, or by CLOUDFLARE_API_TOKEN (Pages: Edit) and
# CLOUDFLARE_ACCOUNT_ID in the environment; neither is ever printed.
#
# The project must exist; this makes nothing but a deployment. Make it once,
# with the cf CLI:
#
#   cf pages projects create --name moybyte-os --production-branch master
#
# Wrangler 4.160's `pages deploy` and `pages project create`, run by an
# agent for a project that does not exist yet and a folder with no
# functions/, deploy a Worker instead ("delegating to Cloudflare Workers")
# unless given --force. Neither applies here: the project exists and this
# runs where functions/ is, so the deploy is a Pages one.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIR="${ROOT}/_site"
PROJECT=moybyte-os
BRANCH=master
while [ $# -gt 0 ]; do
  case "$1" in
    --dir) DIR="$(realpath -m "$2")"; shift 2 ;;
    --project) PROJECT="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    -h|--help) sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "!! unknown argument: $1" >&2; exit 2 ;;
  esac
done
WRANGLER=(npx -y wrangler@4.160.1)
export WRANGLER_SEND_METRICS=false

die() { echo "!! $*" >&2; exit 1; }

[ -f "${DIR}/index.html" ] || die "no site at ${DIR}: tools/site_local.sh assembles it"
[ -f "${DIR}/_headers" ] || die "${DIR} has no _headers: the site needs its CORS headers (site/_headers)"
[ -f "${ROOT}/functions/releases/[[path]].js" ] || die "no functions/releases/ in ${ROOT}"
grep -q '^binding = "RELEASES"' "${ROOT}/wrangler.toml" || die "wrangler.toml binds no RELEASES bucket"
OVER=$(find "${DIR}" -type f -size +25M -printf '%P ')
[ -z "${OVER}" ] || die "over Pages' 25 MiB a file: ${OVER}"
FILES=$(find "${DIR}" -type f | wc -l)
[ "${FILES}" -le 20000 ] || die "${FILES} files, over Pages' 20,000"

cd "${ROOT}"
if [ -z "${CLOUDFLARE_API_TOKEN:-}" ]; then
  "${WRANGLER[@]}" whoami 2>/dev/null | grep -q "You are logged in" \
    || die "wrangler is not signed in: wrangler login, or set CLOUDFLARE_API_TOKEN"
fi
"${WRANGLER[@]}" pages project list --json 2>/dev/null \
  | node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{
      const n=process.argv[1];const l=JSON.parse(s);
      process.exit(l.some(p=>(p["Project Name"]||p.name)===n)?0:1)})' "${PROJECT}" \
  || die "no Pages project ${PROJECT}: make it once with
   cf pages projects create --name ${PROJECT} --production-branch master"

COMMIT=$(git rev-parse HEAD)
MESSAGE=$(git log -1 --format=%s | cut -c1-300)
DIRTY=false
[ -z "$(git status --porcelain --untracked-files=no)" ] || DIRTY=true
exec "${WRANGLER[@]}" pages deploy "${DIR}" --project-name "${PROJECT}" \
  --branch "${BRANCH}" --commit-hash "${COMMIT}" --commit-message "${MESSAGE}" \
  --commit-dirty="${DIRTY}"
