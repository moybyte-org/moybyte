#!/usr/bin/env python3
"""Signed Lua chunks: what lets a Lua cart's code run from the code area in
place (native/moy_store/code_area.md section 5, #320).

A cart's script `x.lua` gets `x.luac` beside it: the script compiled by this
tree's VM and dumped stripped and aligned (tools/lua_dump.c, LUA_DUMP_FIXED;
the format follows the VM, not upstream luac), with its Ed25519 signature
after it. A board commits the chunk into its code area only when that
signature verifies under the key its image was built with (MOY_CODE_LUA_PUB),
since a crafted chunk escapes Lua's sandbox; a script without one compiles
into RAM as every script did.

THE KEY is made once, the way the OTA key is (tools/ota_sign.py):

    make lua-keygen OUT=PATH                 # writes the key there (0600)

Its public half is PUBLIC_KEY below, which every board image is built with
(tools/board_config.py's lua_pub_define; a bench image trusts the bench key
beside it, tools/bench_keys.py). Its secret half never enters the repo:
it is used only where $MOYBYTE_LUA_SIGNING_KEY (the PEM or a path to it) or
an argument names it. The release signs the official carts' chunks with it,
and a build that names it its seed carts' (tools/web_pack.py's seed_files,
tools/gen_device_carts.py's); with no key named, nothing is signed and every
Lua script runs from RAM.

    tools/lua_sign.py keygen --out PATH
    tools/lua_sign.py sign CART_DIR...       # writes each x.luac beside x.lua
    tools/lua_sign.py pub                    # the key's public half, hex
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

try:
    import key_source
except ImportError:                 # imported as tools.lua_sign
    from tools import key_source

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUA = os.path.join(ROOT, "native", "moy_lua", "lua")
DUMP_C = os.path.join(ROOT, "tools", "lua_dump.c")
CACHE = os.path.join(ROOT, ".build", "lua_dump")

ENV_KEY = "MOYBYTE_LUA_SIGNING_KEY"     # PEM, or a path to one
NO_KEY = "no Lua signing key: name one in $%s (a PEM or its path)" % ENV_KEY
# The release key's public half: what every board image verifies a chunk under.
PUBLIC_KEY = "2ab9e6c36ec24cb41fd8ea87e41c9f6ad107d6de9861c393570228886cba5d3b"
CHUNK = "c"                             # x.lua's signed chunk: x.luac
SIG_BYTES = 64


def signing_key(source=None):
    """The Lua signing key as PEM bytes, from `source` or
    $MOYBYTE_LUA_SIGNING_KEY, or the bench one where $MOYBYTE_BENCH_KEYS names
    a folder (tools/bench_keys.py); None when none names one."""
    return key_source.read(source, ENV_KEY, bench="lua.pem")


def _private(key_pem):
    from cryptography.hazmat.primitives import serialization
    return serialization.load_pem_private_key(key_pem, password=None)


def public_hex(key_pem):
    """The 32 bytes of the key's public half, as 64 hex digits."""
    from cryptography.hazmat.primitives import serialization
    pub = _private(key_pem).public_key()
    return pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def keygen(path):
    """A new Ed25519 key written at `path` (0600, never over one); its public
    half's hex."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    return public_hex(pem)


def sign(chunk, key):
    """`chunk` with its signature after it. `key` is the PEM, or a callable
    taking the chunk and returning the signature (a test's throwaway key)."""
    sig = key(chunk) if callable(key) else _private(key).sign(chunk)
    assert len(sig) == SIG_BYTES
    return chunk + sig


def holds(chunk, sig, publics):
    """Whether `sig` is a signature of `chunk` under one of the keys whose
    public halves `publics` names in hex."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    for pub in publics:
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub)).verify(sig, chunk)
            return True
        except InvalidSignature:
            pass
    return False


def _sources():
    return sorted(os.path.join(LUA, n) for n in os.listdir(LUA) if n.endswith(".c")) + [
        os.path.join(ROOT, "native", "moy_lua", "moy_strtof.c"), DUMP_C]


def dumper():
    """The dumper's binary, built with the host's C compiler and cached by its
    sources: the same VM sources build the same chunks."""
    h = hashlib.sha256()
    for p in _sources() + sorted(os.path.join(LUA, n) for n in os.listdir(LUA)
                                 if n.endswith(".h")):
        with open(p, "rb") as f:
            h.update(f.read())
    out = os.path.join(CACHE, "lua_dump-" + h.hexdigest()[:16])
    if not os.path.exists(out):
        cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
        if cc is None:
            raise SystemExit("lua_sign: no C compiler to build the Lua dumper")
        os.makedirs(CACHE, exist_ok=True)
        tmp = "%s.tmp%d" % (out, os.getpid())
        proc = subprocess.run([cc, "-std=c11", "-O2", "-w", "-I", LUA] + _sources()
                              + ["-lm", "-o", tmp], capture_output=True, text=True)
        if proc.returncode != 0:
            raise SystemExit("lua_sign: the Lua dumper does not build:\n" + proc.stderr)
        os.replace(tmp, out)
    return out


def dump(src_path):
    """The chunk of the Lua script at `src_path`, as the boards load it."""
    exe = dumper()
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "chunk")
        proc = subprocess.run([exe, src_path, out], capture_output=True, text=True)
        if proc.returncode != 0:
            raise ValueError("%s: %s" % (src_path, proc.stderr.strip() or "does not compile"))
        with open(out, "rb") as f:
            return f.read()


def scripts(folder):
    """The cart-relative names of the Lua scripts under `folder`."""
    out = []
    for base, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for n in sorted(names):
            if n.endswith(".lua"):
                out.append(os.path.relpath(os.path.join(base, n), folder).replace(os.sep, "/"))
    return out


def signed_chunks(folder, key):
    """{"x.luac": bytes} for every script `x.lua` under the cart folder
    `folder`, each its chunk signed with `key` (sign)."""
    out = {}
    for name in scripts(folder):
        out[name + CHUNK] = sign(dump(os.path.join(folder, name)), key)
    return out


def sign_cart(folder, key):
    """Each script's signed chunk written beside it in `folder`; their names."""
    got = signed_chunks(folder, key)
    for name, data in got.items():
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)
    return sorted(got)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("keygen", help="generate the Lua signing key (run this once)")
    g.add_argument("--out", required=True, help="where the key is written")
    s = sub.add_parser("sign", help="write each script's signed chunk beside it")
    s.add_argument("carts", nargs="+")
    s.add_argument("--key", help="PEM or a path to one (default: $%s)" % ENV_KEY)
    p = sub.add_parser("pub", help="the signing key's public half, hex")
    p.add_argument("--key")
    args = ap.parse_args(argv)
    if args.cmd == "keygen":
        if os.path.exists(args.out):
            raise SystemExit("refusing to overwrite an existing key: %s\n(a lost key means "
                             "the boards in the field run every new cart from RAM until an "
                             "image with a new public half reaches them)" % args.out)
        pub = keygen(args.out)
        print("wrote %s (mode 0600)\n" % args.out)
        print("1. Back it up beside the OTA key.\n")
        print("2. Bake its public half into every image: set PUBLIC_KEY in\n"
              "   tools/lua_sign.py to\n\n     %s\n" % pub)
        return 0
    key = signing_key(args.key)
    if key is None:
        raise SystemExit(NO_KEY + " or with --key")
    if args.cmd == "pub":
        print(public_hex(key))
        return 0
    for cart in args.carts:
        for name in sign_cart(cart, key):
            print(os.path.join(cart, name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
