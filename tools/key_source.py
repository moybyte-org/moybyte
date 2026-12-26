#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Where a signing tool's private key comes from: the one reader of the OTA
key (tools/ota_sign.py, tools/wasm_module.py) and the Lua key
(tools/lua_sign.py). Nothing here prints, copies or logs a key."""

import os

# The folder of the bench keys (tools/bench_keys.py), where one is named.
BENCH_ENV = "MOYBYTE_BENCH_KEYS"


def read(source=None, env=None, bench=None):
    """The private key as PEM bytes: `source`, else $`env`, else, for what the
    bench keys may sign, their file `bench` in the folder $MOYBYTE_BENCH_KEYS
    names; None when none names one, and an exit where both variables do. No file is looked for unasked (tests/test_key_named.py).
    `source` and the variable may each be the PEM itself (bytes or text, how CI
    passes a secret) or a path to it. A path that does not read exits with
    the reason, which names the path and never the key."""
    raw = source or (os.environ.get(env) if env else None)
    folder = os.environ.get(BENCH_ENV) if bench else None
    if folder and not source:
        if raw:
            raise SystemExit("$%s and $%s both name a key: unset one" % (env, BENCH_ENV))
        raw = os.path.join(folder, bench)
    if not raw:
        return None
    if isinstance(raw, bytes):
        return raw
    if "-----BEGIN" in raw:
        return raw.encode()
    try:
        with open(os.path.expanduser(raw), "rb") as f:
            return f.read()
    except OSError as exc:
        raise SystemExit("cannot read the signing key: %s" % exc)
