#!/usr/bin/env bash
# The ESP32-P4X-EYE's first light (README.md beside this file), in the board
# image as every board's build is. Out: dist/p4x_eye/first_light.bin, one file
# flashed at 0x2000.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD_DIR="${SCRIPT_DIR}/.build"
DIST_DIR="${REPO_ROOT}/dist/p4x_eye"
MPY_DIR="${BUILD_DIR}/micropython"      # none: the lib's edits to it pass over

# shellcheck source=../../tools/esp32_build_lib.sh
source "${REPO_ROOT}/tools/esp32_build_lib.sh"
mkdir -p "${BUILD_DIR}" "${DIST_DIR}"
moybyte_setup_idf esp32p4 "${REPO_ROOT}/firmware/esp32_p4_wifi6_touch_lcd_7b/.build/esp-idf"

# The repo's one v3 fragment, so this and a v3 console agree on the chip.
idf.py -C "${SCRIPT_DIR}" -B "${BUILD_DIR}/out" -D "SDKCONFIG=${BUILD_DIR}/sdkconfig" \
  -D "SDKCONFIG_DEFAULTS=${SCRIPT_DIR}/sdkconfig.defaults;${REPO_ROOT}/native/p4/sdkconfig.v3" build
(cd "${BUILD_DIR}/out" && esptool.py --chip esp32p4 merge_bin --target-offset 0x2000 \
  -o "${DIST_DIR}/first_light.bin" @flash_args)
echo "OK -> ${DIST_DIR}/first_light.bin (flash at 0x2000)"
