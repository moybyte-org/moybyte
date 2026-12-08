#!/usr/bin/env bash
# build.sh BOARD [card] [bench] [crash] [display]: the installer spike for guition_s3 or
# guition_p4, into build/BOARD[-card][-bench]/. ESP-IDF is the boards' own
# (tools/esp32_build_lib.sh's v5.5.6 checkout).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
board="$1"; shift
card=0; bench=0; crash=0; display=0; name="${board}"
for v in "$@"; do
  case "$v" in
    card) card=1; name="${name}-card" ;;
    bench) bench=1; name="${name}-bench" ;;
    crash) crash=1; name="${name}-crash" ;;
    display) display=1; name="${name}-display" ;;
    *) echo "unknown variant $v" >&2; exit 2 ;;
  esac
done
case "$board" in
  guition_s3) target=esp32s3 ;;
  guition_p4) target=esp32p4 ;;
  *) echo "board: guition_s3 or guition_p4" >&2; exit 2 ;;
esac
repo="$(cd "${here}/../.." && pwd)"
IDF_PATH="${IDF_PATH:-${repo}/firmware/esp32_p4_wifi6_touch_lcd_7b/.build/esp-idf}"
export IDF_PATH
set +u
# shellcheck disable=SC1091
source "${IDF_PATH}/export.sh" >/dev/null
set -u
b="${here}/build/${name}"
# The card source reads exFAT as the OS does (a card over 32 GB ships exFAT):
# ESP-IDF's FatFS with FF_FS_EXFAT on, a patched copy of the component that
# overrides ESP-IDF's own.
ovr="${here}/build/components/fatfs"
if [ ! -f "${ovr}/CMakeLists.txt" ]; then
  mkdir -p "${here}/build/components"
  cp -r "${IDF_PATH}/components/fatfs" "${ovr}"
  sed -i 's/^#define FF_FS_EXFAT\t\t0/#define FF_FS_EXFAT\t\t1/' "${ovr}/src/ffconf.h"
fi
grep -qP '^#define FF_FS_EXFAT\t\t1' "${ovr}/src/ffconf.h" || { echo "exFAT patch did not apply" >&2; exit 1; }
idf.py -C "${here}" -B "${b}" -DEXTRA_COMPONENT_DIRS="${here}/build/components" -DIDF_TARGET="${target}" -DSDKCONFIG="${b}/sdkconfig" \
  -DSDKCONFIG_DEFAULTS="${here}/sdkconfig.defaults;${here}/sdkconfig.${board}" \
  -DINSTALLER_CARD="${card}" -DSPIKE_BENCH="${bench}" -DSPIKE_CRASH="${crash}" -DINSTALLER_DISPLAY="${display}" build
