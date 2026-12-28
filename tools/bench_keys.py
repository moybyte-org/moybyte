#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""The bench keys: a pair of signing keys of this machine's own, for images
and carts that never leave its boards.

    make bench-key                               # ~/.moybyte-bench, once
    export MOYBYTE_BENCH_KEYS=~/.moybyte-bench   # a worker's build and pass

The folder holds an OTA key and a Lua key (`ota.pem`, `lua.pem`, 0600) and the
public half of each in hex (`ota.pub`, `lua.pub`), and is used only where
$MOYBYTE_BENCH_KEYS names it. An image built so takes a compiled module and a
Lua chunk signed with them, beside the release keys' (`defines`, which
tools/board_config.py stages), and nothing else: a manifest and an index are
checked under the release keys alone there too (native/moy_net/moy_ota.c's
KEYS_HEX). It carries its Lua carts' chunks signed with them, and says
`"bench": true` in its ota_build.json, by which the release tools refuse it
(tools/release_publish.py, tools/publish_firmware_release.py,
tools/deploy_dev.py). The bench keys sign modules and Lua chunks
(wasm_module.signing_key, lua_sign.signing_key), never a manifest or an index
(ota_sign.read_key)."""

import argparse
import os
import sys

try:
    import key_source
except ImportError:                 # imported as tools.bench_keys
    from tools import key_source

ENV = key_source.BENCH_ENV
NAMED = ("$%s names the bench keys, and nothing they sign leaves this machine's boards: "
         "unset it" % ENV)


def make(folder):
    """The two keys written into `folder`, never over one."""
    try:
        import lua_sign
        import ota_sign
    except ImportError:             # imported as tools.bench_keys
        from tools import lua_sign, ota_sign
    folder = os.path.expanduser(folder)
    if os.path.exists(folder):
        raise SystemExit("bench keys: %s is there already" % folder)
    os.makedirs(folder, 0o700)
    n, _e = ota_sign.keygen(os.path.join(folder, "ota.pem"))
    pubs = {"ota": "%0512x" % n, "lua": lua_sign.keygen(os.path.join(folder, "lua.pem"))}
    for name, pub in pubs.items():
        with open(os.path.join(folder, name + ".pub"), "w") as f:
            f.write(pub + "\n")
    return folder


def public(name, env=os.environ):
    """The public half of the bench key `name` ("ota", "lua") in hex, or None
    where $MOYBYTE_BENCH_KEYS names no folder."""
    folder = env.get(ENV)
    if not folder:
        return None
    path = os.path.join(os.path.expanduser(folder), name + ".pub")
    try:
        with open(path) as f:
            got = f.read().strip()
        size = len(bytes.fromhex(got))
    except (OSError, ValueError) as exc:
        raise SystemExit("cannot read the bench keys: %s" % exc)
    if size != {"ota": 256, "lua": 32}[name]:
        raise SystemExit("cannot read the bench keys: %s holds no such key" % path)
    return got


def defines(env=os.environ):
    """The C defines a bench image takes, [(name, value)]: none where
    $MOYBYTE_BENCH_KEYS names no folder."""
    if not env.get(ENV):
        return []
    lua = bytes.fromhex(public("lua", env))
    return [("MOY_OTA_BENCH_KEY", '\\"%s\\"' % public("ota", env)),
            ("MOY_CODE_LUA_BENCH_PUB", ",".join("0x%02x" % b for b in lua))]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", help="the folder to make, with a new pair in it")
    folder = make(ap.parse_args(argv).folder)
    print("wrote %s; a build and its board checks take it with\n    export %s=%s"
          % (folder, ENV, folder))
    return 0


if __name__ == "__main__":
    sys.exit(main())
