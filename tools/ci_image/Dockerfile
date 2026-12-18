# The containers our builds and tests run in: one base, two stages.
#
#   host   CI's host job (.github/workflows/ci.yml, `runs-on: ubuntu-latest`):
#          what tools/ci_image/run.sh runs preflight's host suite in.
#   board  every board's image build (tools/ci_image/board.sh, which every
#          firmware/*/build.sh enters through tools/esp32_build_lib.sh): ESP-IDF
#          at the release tools/upstream_pins.env names, patched, with the
#          toolchains of the chips we build and nothing else.
#
# Two stages rather than one image: the board stage's ESP-IDF and toolchains
# are ~4 GB the host suite never reads, and the host stage's multilib gcc,
# clang, Node.js and CMake are what CI's runner has, which a board build does
# not use (ESP-IDF names its own CMake and Ninja). They share the OS, the
# archive's tools, Python 3.11 and the user.
#
# `ubuntu-latest` is whatever GitHub maps it to, which is not what its README
# table says: every job since 2026-11-04 logs "Image: ubuntu-26.04". The host
# stage's software is that runner image's, version for version where the suite
# reaches it (actions/runner-images, images/ubuntu/Ubuntu2604-Readme.md): the
# archive's gcc 15, clang, make, file and OpenSSH client; git from the git-core
# PPA; Node.js 24 and CMake 4.4 from their release archives. Plus what ci.yml
# installs itself: gcc-multilib, and Python 3.11 -- the very build
# actions/setup-python unpacks on that runner (actions/python-versions), into
# the toolcache path its RUNPATH names.
#
# ubuntu:26.04 as published 2026-10-29.
FROM ubuntu:26.04@sha256:6a06111c3b0a8600feadb270aec771dc239bf407b25625f93f44ab00e11f4d3c AS base

ARG HOST_UID=1000
ARG HOST_GID=1000
ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8

RUN apt-get update -y \
 && apt-get install -y --no-install-recommends software-properties-common gpg-agent \
 && add-apt-repository -y ppa:git-core/ppa \
 && apt-get update -y \
 && apt-get install -y --no-install-recommends \
      build-essential make pkg-config patch \
      git file ca-certificates curl xz-utils zstd \
 && rm -rf /var/lib/apt/lists/*

# That build needs an x86-64-v2 CPU ("CPU ISA level is lower than required"
# on anything older). PYTHON_ISA=v1, which run.sh and board.sh pass on such a
# machine (tools/ci_image/isa.sh) and name in the image's tag, takes the same
# release from python-build-standalone's baseline x86-64 build instead,
# unpacked at the same path.
ARG PYTHON_ISA=v2
ARG PYTHON=3.11.18
ARG PYTHON_URL=https://github.com/actions/python-versions/releases/download/3.11.18-40260280589/python-3.11.18-linux-26.04-x64.tar.gz
ARG PYTHON_SHA256=0a446ea4a20256d83f10c38f05707e6028a8ecd462abcf2e89ee48fc0c3e32e7
ARG PYTHON_V1_URL=https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.11.18%2B20261201-x86_64-unknown-linux-gnu-install_only.tar.gz
ARG PYTHON_V1_SHA256=5d3be3d499b5b68b95f06e310a1d79fddaad5012b0b657f292e649bda355b749
RUN mkdir /tmp/py && cd /tmp/py \
 && if [ "${PYTHON_ISA}" = v1 ]; then \
      curl -fsSLo py.tgz "${PYTHON_V1_URL}" \
      && echo "${PYTHON_V1_SHA256}  py.tgz" | sha256sum -c - \
      && tar -xzf py.tgz && mkdir -p /opt/hostedtoolcache/Python/${PYTHON} \
      && mv python /opt/hostedtoolcache/Python/${PYTHON}/x64; \
    else \
      curl -fsSLo py.tgz "${PYTHON_URL}" \
      && echo "${PYTHON_SHA256}  py.tgz" | sha256sum -c - \
      && tar -xzf py.tgz && rm py.tgz \
      && AGENT_TOOLSDIRECTORY=/opt/hostedtoolcache bash ./setup.sh >/dev/null; \
    fi \
 && ln -s /opt/hostedtoolcache/Python/${PYTHON}/x64/bin/python3.11 /usr/local/bin/python3.11 \
 && cd /tmp && rm -rf /tmp/py

# The host's UID and GID, so what a build or the suite writes into the mounted
# tree stays the owner's; and a passwd entry for it, which OpenSSH's client
# requires.
RUN (userdel -r ubuntu 2>/dev/null || true) \
 && groupadd -o -g "${HOST_GID}" ci \
 && useradd -o -m -u "${HOST_UID}" -g "${HOST_GID}" -s /bin/bash ci \
 && mkdir -p /home/ci/.cache \
 && chown -R "${HOST_UID}:${HOST_GID}" /home/ci
ENV HOME=/home/ci


FROM base AS host

ENV SDL_VIDEODRIVER=dummy \
    SDL_AUDIODRIVER=dummy
RUN apt-get update -y \
 && apt-get install -y --no-install-recommends gcc-multilib clang openssh-client \
 && rm -rf /var/lib/apt/lists/*

ARG NODE=v24.22.2
ARG NODE_SHA256=48cc0e21e048790e54c0cf5749c2725005313d652651c40b7a21feb9697aaf75
ARG CMAKE=4.4.5
ARG CMAKE_SHA256=ed85135c5a5135b45e50423cb406dea04ca3338da0b8ef3c9ede963559680be0
RUN cd /tmp \
 && curl -fsSLo node.tar.xz https://nodejs.org/dist/${NODE}/node-${NODE}-linux-x64.tar.xz \
 && echo "${NODE_SHA256}  node.tar.xz" | sha256sum -c - \
 && tar -xJf node.tar.xz -C /usr/local --strip-components=1 --exclude='*.md' --exclude=LICENSE \
 && curl -fsSLo cmake.tar.gz https://github.com/Kitware/CMake/releases/download/v${CMAKE}/cmake-${CMAKE}-linux-x86_64.tar.gz \
 && echo "${CMAKE_SHA256}  cmake.tar.gz" | sha256sum -c - \
 && tar -xzf cmake.tar.gz -C /usr/local --strip-components=1 \
 && rm -f node.tar.xz cmake.tar.gz

RUN mkdir -p /ci/pip && chown "${HOST_UID}:${HOST_GID}" /ci/pip
ENV PIP_CACHE_DIR=/ci/pip \
    PIP_DISABLE_PIP_VERSION_CHECK=1
USER ci


FROM base AS board

# ccache: the one compiler cache every checkout shares (moybyte_ccache), kept
# in the cache volume board.sh mounts at ~/.cache.
RUN apt-get update -y \
 && apt-get install -y --no-install-recommends ccache \
 && rm -rf /var/lib/apt/lists/* \
 && ln -s python3.11 /usr/local/bin/python3 \
 && mkdir -p /opt/esp-idf /opt/espressif \
 && chown "${HOST_UID}:${HOST_GID}" /opt/esp-idf /opt/espressif
USER ci

# ESP-IDF at the release and commit tools/upstream_pins.env names (board.sh
# passes both), with its submodules, as moybyte_resolve_idf clones it. The
# tools are the ones a build runs, at the versions this release's tools.json
# pins: the Xtensa compiler (ESP32-S3), the RISC-V one (ESP32-P4, -C3 and the
# P4's C6 slave), CMake, Ninja and the chips' ROM ELFs; then ESP-IDF's Python
# environment. Every configure writes the project's gdbinit, whose ROM symbols
# it reads from the ELFs' directory (ESP_ROM_ELF_DIR, which export.sh sets for
# the installed tool), and prints an error without them. No debugger, OpenOCD
# or ULP compiler: a build reads none of them, and export.sh refuses an
# environment without every tool tools.json marks `always`, so this tree's
# tools.json asks for those on request.
ARG IDF_VER
ARG IDF_COMMIT
ENV IDF_PATH=/opt/esp-idf \
    IDF_TOOLS_PATH=/opt/espressif
RUN test -n "${IDF_VER}" && test -n "${IDF_COMMIT}" \
 && git clone --quiet --depth 1 -b "${IDF_VER}" --recursive --shallow-submodules \
      https://github.com/espressif/esp-idf /opt/esp-idf
ARG IDF_TOOLS="xtensa-esp-elf riscv32-esp-elf cmake ninja esp-rom-elfs"
RUN test "$(git -C /opt/esp-idf rev-parse HEAD)" = "${IDF_COMMIT}" \
 && python3.11 -c 'import json, sys; p = "/opt/esp-idf/tools/tools.json"; d = json.load(open(p)); \
      [t.update(install="on_request") for t in d["tools"] \
       if t.get("install") == "always" and t["name"] not in sys.argv[1:]]; \
      json.dump(d, open(p, "w"), indent=4)' ${IDF_TOOLS} \
 && python3.11 /opt/esp-idf/tools/idf_tools.py --non-interactive install ${IDF_TOOLS} >/dev/null \
 && python3.11 /opt/esp-idf/tools/idf_tools.py --non-interactive install-python-env >/dev/null \
 && rm -rf /opt/espressif/dist /home/ci/.cache/pip

# The build's own Python is 3.11, with the two packages it imports beyond the
# standard library, at pyproject.toml's pins where it has one: `cryptography`,
# which signs the seed carts' Lua chunks (tools/lua_sign.py), and `zopfli`,
# which compresses the browser console's pages (tools/zopfli_gz.py). rsync
# stages the P4's C6 slave (its c6_slave/build.sh).
ARG CRYPTOGRAPHY=50.0.0
ARG ZOPFLI=0.4.3
USER root
RUN python3.11 -m pip install --no-cache-dir --disable-pip-version-check --only-binary=:all: \
      "cryptography==${CRYPTOGRAPHY}" "zopfli==${ZOPFLI}" >/dev/null \
 && apt-get update -y \
 && apt-get install -y --no-install-recommends rsync \
 && rm -rf /var/lib/apt/lists/*
USER ci

# Our ESP-IDF patches, every one any board's build.sh takes: the tree is one
# for every board, as a machine's shared checkout is. tools/esp32_idf_patches.sh
# applies them (moybyte_idf_patches), and a board's own call then finds each one
# in place.
COPY --from=moybyte --chown=${HOST_UID}:${HOST_GID} / /tmp/moybyte/
RUN bash -c 'set -euo pipefail; REPO_ROOT=/tmp/moybyte IDF_DIR=/opt/esp-idf; \
      source /tmp/moybyte/tools/esp32_idf_patches.sh; moybyte_idf_patches' \
 && rm -rf /tmp/moybyte

# The build's Python by its path: export.sh puts ESP-IDF's own environment,
# which has a python3.11 of its own and neither package, first on PATH.
ENV MOYBYTE_IN_IMAGE=1 \
    IDF_DIR=/opt/esp-idf \
    MOYBYTE_BUILD_PYTHON=/usr/local/bin/python3.11 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
