#!/usr/bin/env bash
# A new board's first image (README.md beside this file), in the board image as
# every board's build is:
#   experiments/first_light/build.sh p4x_eye
# Out: dist/<board>/first_light.bin, which first_light.py writes.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
NAME="${1:-}"
case "${NAME}" in
  p4x_eye)   CHIP=esp32p4 BOOT=0x2000 MORE=";${REPO_ROOT}/native/p4/sdkconfig.v3" ;;
  xh_s3e_ai) CHIP=esp32s3 BOOT=0x0 MORE="" ;;
  *) echo "build.sh p4x_eye|xh_s3e_ai" >&2; exit 2 ;;
esac
BUILD_DIR="${SCRIPT_DIR}/.build/${NAME}"
DIST_DIR="${REPO_ROOT}/dist/${NAME}"
MPY_DIR="${BUILD_DIR}/micropython"      # none: the lib's edits to it pass over

# shellcheck source=../../tools/esp32_build_lib.sh
source "${REPO_ROOT}/tools/esp32_build_lib.sh"
mkdir -p "${BUILD_DIR}" "${DIST_DIR}"
moybyte_setup_idf "${CHIP}" "${REPO_ROOT}/firmware/esp32_p4_wifi6_touch_lcd_7b/.build/esp-idf"

APP="${REPO_ROOT}/experiments/${NAME}"
idf.py -C "${APP}" -B "${BUILD_DIR}/out" -D "SDKCONFIG=${BUILD_DIR}/sdkconfig" \
  -D "SDKCONFIG_DEFAULTS=${SCRIPT_DIR}/sdkconfig.defaults;${APP}/sdkconfig.defaults${MORE}" build
(cd "${BUILD_DIR}/out" && esptool.py --chip "${CHIP}" merge_bin --target-offset "${BOOT}" \
  -o "${DIST_DIR}/first_light.bin" @flash_args)
echo "OK -> ${DIST_DIR}/first_light.bin (flash at ${BOOT})"
