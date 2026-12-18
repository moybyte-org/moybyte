#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Where a signing tool's private key comes from: the one reader of the OTA
key (tools/ota_sign.py, tools/wasm_module.py) and the Lua key
(tools/lua_sign.py). Nothing here prints, copies or logs a key."""

import os


def read(source=None, env=None, default=None):
    """The private key as PEM bytes: `source`, else $`env`, else the file
    `default` where it exists; None when none of them names one. `source`
    and the variable may each be the PEM itself (bytes or text, how CI
    passes a secret) or a path to it. A path that does not read exits with
    the reason, which names the path and never the key."""
    raw = source or (os.environ.get(env) if env else None)
    if not raw:
        if default is None or not os.path.isfile(default):
            return None
        raw = default
    if isinstance(raw, bytes):
        return raw
    if "-----BEGIN" in raw:
        return raw.encode()
    try:
        with open(os.path.expanduser(raw), "rb") as f:
            return f.read()
    except OSError as exc:
        raise SystemExit("cannot read the signing key: %s" % exc)
