# The x86-64 level the base stage's Python is built for (tools/ci_image/
# Dockerfile, PYTHON_ISA), sourced by run.sh and board.sh: v2 on a CPU with
# every flag x86-64-v2 adds (CMPXCHG16B, LAHF, POPCNT, SSE3, SSSE3, SSE4.1,
# SSE4.2), else v1, whose image is tagged `-v1`. MOYBYTE_IMAGE_ISA names one
# instead (an image built here for an older machine).

ci_python_isa() {
  if [ -n "${MOYBYTE_IMAGE_ISA:-}" ]; then
    echo "${MOYBYTE_IMAGE_ISA}"
    return
  fi
  local flags x
  flags=" $(grep -m1 '^flags' /proc/cpuinfo 2>/dev/null | cut -d: -f2) "
  for x in cx16 lahf_lm popcnt pni ssse3 sse4_1 sse4_2; do
    case "${flags}" in *" ${x} "*) ;; *) echo v1; return ;; esac
  done
  echo v2
}

ci_isa_suffix() {                # the tag's suffix for $1: none for v2
  [ "$1" = v2 ] || printf -- '-%s' "$1"
}

ci_same_isa() {                  # the image tags on stdin built for $1's Python
  if [ "$1" = v2 ]; then grep -E -- '-[0-9]+-[0-9]+$' || true
  else grep -- "-$1\$" || true
  fi
}
