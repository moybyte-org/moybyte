#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Nikola Jovicic
"""Sign an OTA manifest, so a device can tell our firmware from someone else's.

The threat this closes is a network attacker, which is the realistic one for a
console on a home or school WiFi. TLS alone does not close it: the board's
TLS client verifies no certificate, and the manifest's
sha256 is no help against an attacker who supplies the manifest too -- it would
bind a forgery to itself perfectly.

So the manifest carries a signature over the fields that decide what gets
flashed, and the device checks it against a public key baked into the firmware
it was flashed with (see moy_ota.OTA_PUBLIC_KEYS). The image itself is covered
transitively: the signature commits to its sha256, and the download is rejected
unless the bytes hash to it. One signature, 4 MB of image.

RSA-2048/SHA-256, PKCS#1 v1.5. The choice is driven entirely by the VERIFIER:
`pow(sig, 65537, n)` is ~17 modular squarings of a 2048-bit int, single-digit
milliseconds on the device with no native code. Ed25519 is the better primitive
in every other way and is the wrong one here -- pure-Python scalar
multiplication on a 240 MHz MCU runs into seconds.

WHAT IS SIGNED (`canonical`): channel, version, size, sha256. Deliberately NOT
the url or the label:

  * the url is only where to fetch bytes the sha256 already pins, and leaving
    it out means a school can mirror the official manifest to a LAN host,
    rewrite the url, and have it still verify.
  * the label is cosmetic. Rewriting it buys an attacker nothing they cannot
    already do by replaying an older signed manifest, which the version check
    is what bounds.

A hand-built string rather than canonical JSON: the verifier (the kernel's C,
native/moy_net/moy_ota.c) builds the same lines from the fields, and
"re-serialize and compare" would tie both sides to one JSON printer.

    make ota-keygen                      # once: your key + what to paste where
    tools/ota_sign.py sign latest.json   # needs MOYBYTE_OTA_SIGNING_KEY
    tools/ota_sign.py verify latest.json  --public-key <n-hex>
    tools/ota_sign.py sign-index index.json  # a carts repository's index, same key
    tools/ota_sign.py keys-module OUT.py     # the public keys as a module, which
                                             # the browser console bakes in

Signing needs `cryptography` (the `release` extra). Verifying does not: it is
the same arithmetic the device does, in the same shape, so the tests can prove
both halves agree.
"""

import argparse
import ast
import hashlib
import json
import os
import sys

SCHEME = "moybyte-ota-v2"        # v2 added `board` -- see canonical()
# The C6 co-processor image rides the SAME manifest as the P4's app image but
# under its OWN signature: the app `sig` covers only the app fields (and must
# keep doing so -- widening it would make every deployed verifier refuse the
# manifest), so without this an attacker who cannot touch the signed app entry
# could still rewrite the c6 block and hand the radio co-processor their own
# firmware. Mirrored by native/moy_net/moy_ota.c's canonical text. v2
# (`c6_sig2`) covers the ESP-Hosted version too, which decides whether a P4's
# installer keeps its network (device/moy_ota_c6.py); v1 (`c6_sig`) is still
# written for the images that read only it.
C6_SCHEME = "moybyte-c6-v2"
C6_SCHEME_V1 = "moybyte-c6-v1"
# The installer image a one-slot board keeps in its factory partition, which
# the OS writes over the air (native/moy_installer/README.md): its block
# under its own signature (`installer_sig`), for the same reason as the c6's.
INSTALLER_SCHEME = "moybyte-installer-v1"
EXPONENT = 65537
KEY_BITS = 2048
KEY_BYTES = KEY_BITS // 8

# The DER prefix of a PKCS#1 v1.5 DigestInfo for SHA-256 -- the ASN.1 header in
# front of the 32 digest bytes. Fixed for the algorithm, so it is a constant
# here and in the device verifier rather than an ASN.1 parser on either side.
SHA256_DER = bytes((
    0x30, 0x31, 0x30, 0x0d, 0x06, 0x09, 0x60, 0x86, 0x48, 0x01, 0x65,
    0x03, 0x04, 0x02, 0x01, 0x05, 0x00, 0x04, 0x20,
))

MOY_OTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "device", "moy_ota.py")
ENV_KEY = "MOYBYTE_OTA_SIGNING_KEY"      # PEM, or a path to one
DEFAULT_KEY = os.path.expanduser("~/.moybyte-ota-signing-key.pem")   # where keygen writes


def canonical(manifest):
    """The exact bytes the signature covers. Mirrored by moy_ota.c's canonical --
    change one and you MUST change the other, which is what
    test_ota_signing.py::test_the_two_canonical_forms_agree is for.

    `board` is in here because an OTA payload is an app-partition image: without
    it, a genuinely-signed T-Deck manifest replayed at the P4's url installs an
    Xtensa image on a RISC-V chip. Rollback would recover the board, so this is
    a denial of service rather than a takeover -- which is still worth one field
    to close."""
    return ("%s\n%s\n%s\n%d\n%d\n%s" % (
        SCHEME,
        manifest.get("board") or "",
        manifest.get("channel") or "",
        int(manifest.get("version") or 0),
        int(manifest.get("size") or 0),
        (manifest.get("sha256") or "").lower(),
    )).encode()


def pkcs1_v15_block(digest, k=KEY_BYTES):
    """EMSA-PKCS1-v1_5: 00 01 FF..FF 00 <DigestInfo>. Built whole and compared
    whole on the way back -- parsing the padding is where the classic
    signature-forgery bugs live, and there is nothing here worth parsing."""
    tail = SHA256_DER + digest
    pad = k - len(tail) - 3
    if pad < 8:
        raise ValueError("key too small for a SHA-256 PKCS#1 block")
    return b"\x00\x01" + b"\xff" * pad + b"\x00" + tail


def verify(manifest, signature_hex, n, e=EXPONENT):
    """True when `signature_hex` is a valid signature over `manifest` for the
    public key (n, e). Pure arithmetic -- no crypto library, byte-identical in
    intent to the device's moy_ota_verify."""
    return _verify_bytes(canonical(manifest), signature_hex, n, e)


def _verify_bytes(payload, signature_hex, n, e=EXPONENT):
    try:
        s = int(signature_hex, 16)
    except (TypeError, ValueError):
        return False
    if not 0 < s < n:
        return False
    m = pow(s, e, n)
    k = (n.bit_length() + 7) // 8
    try:
        got = m.to_bytes(k, "big")
    except OverflowError:
        return False
    want = pkcs1_v15_block(hashlib.sha256(payload).digest(), k)
    # Not constant-time, and it does not need to be: this compares a public
    # value against a public value, with no secret to leak through timing.
    return got == want


# -- signing (host only; needs `cryptography`) -------------------------------

def _load_backend():
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
    except ImportError:
        raise SystemExit(
            "signing needs the `cryptography` package:\n"
            "    .venv/bin/python -m pip install -e '.[release]'\n"
            "(verifying does not -- that is plain arithmetic)")
    return hashes, serialization, padding, rsa


def read_key(source=None):
    """The private key as PEM bytes, from `source` or $MOYBYTE_OTA_SIGNING_KEY.
    Either may be the PEM itself (how CI passes a secret) or a path to it."""
    raw = source or os.environ.get(ENV_KEY)
    if not raw:
        return None
    if "-----BEGIN" in raw:
        return raw.encode()
    try:
        with open(os.path.expanduser(raw), "rb") as f:
            return f.read()
    except OSError as exc:
        raise SystemExit("cannot read the signing key: %s" % exc)


def sign(manifest, key_pem):
    """Sign `manifest` and return the signature as lowercase hex."""
    return _sign_bytes(canonical(manifest), key_pem)


def _sign_bytes(payload, key_pem):
    hashes, serialization, padding, _rsa = _load_backend()
    key = serialization.load_pem_private_key(key_pem, password=None)
    sig = key.sign(payload, padding.PKCS1v15(), hashes.SHA256())
    return sig.hex()


# A carts repository's index (runtime/carts/cart_index.py's "AN INDEX MAY BE
# SIGNED"): the signature covers INDEX_SCHEME and the document's bytes as they
# were, and rides in the document as its last member, in place of the closing
# brace -- so nothing re-serializes the index on either side.
INDEX_SCHEME = b"moybyte-index-v1\n"
INDEX_TAIL = b', "sig": "'


def index_unsigned(data):
    """An index document's bytes with any signature this tool appended taken
    off, its trailing whitespace too."""
    data = data.rstrip()
    at = data.rfind(INDEX_TAIL)
    if at >= 0 and data.endswith(b'"}'):
        return data[:at] + b"}"
    return data


def sign_index(data, key_pem):
    """The signed document for index bytes `data`."""
    body = index_unsigned(data)
    if not body.endswith(b"}"):
        raise SystemExit("not a JSON object")
    sig = _sign_bytes(INDEX_SCHEME + body, key_pem)
    return body[:-1] + INDEX_TAIL + sig.encode() + b'"}\n'


def canonical_c6_v1(manifest):
    """The bytes c6_sig covers: the c6 block plus the board (an image for one
    co-processor must not replay onto another board's manifest)."""
    c6 = manifest.get("c6") or {}
    return ("%s\n%s\n%d\n%d\n%s" % (
        C6_SCHEME_V1,
        manifest.get("board") or "",
        int(c6.get("version") or 0),
        int(c6.get("size") or 0),
        (c6.get("sha256") or "").lower(),
    )).encode()


def canonical_c6(manifest):
    """The bytes c6_sig2 covers: canonical_c6_v1's fields under C6_SCHEME and
    then the block's `hosted`. Mirrored by native/moy_net/moy_ota.c -- change
    one, change both (tests/test_ota_signing.py pins the agreement)."""
    c6 = manifest.get("c6") or {}
    return ("%s\n%s\n%d\n%d\n%s\n%s" % (
        C6_SCHEME,
        manifest.get("board") or "",
        int(c6.get("version") or 0),
        int(c6.get("size") or 0),
        (c6.get("sha256") or "").lower(),
        c6.get("hosted") or "",
    )).encode()


def canonical_installer(manifest):
    """The bytes installer_sig covers: the installer block (its version
    string, size and sha256) plus the board. Mirrored by
    native/moy_net/moy_ota.c."""
    inst = manifest.get("installer") or {}
    return ("%s\n%s\n%s\n%d\n%s" % (
        INSTALLER_SCHEME,
        manifest.get("board") or "",
        inst.get("speaks") or "",
        int(inst.get("size") or 0),
        (inst.get("sha256") or "").lower(),
    )).encode()


def sign_c6(manifest, key_pem):
    """Sign the manifest's c6 block; hex, like sign()."""
    return _sign_bytes(canonical_c6(manifest), key_pem)


def sign_all(manifest, key_pem):
    """`manifest` with every signature it takes, in place: `sig`, and for a
    c6 block `c6_sig2` (and v1's `c6_sig`), for an installer block
    `installer_sig`."""
    for k in ("sig", "c6_sig", "c6_sig2", "installer_sig"):
        manifest.pop(k, None)
    manifest["sig"] = sign(manifest, key_pem)
    if manifest.get("c6"):
        manifest["c6_sig"] = _sign_bytes(canonical_c6_v1(manifest), key_pem)
        manifest["c6_sig2"] = sign_c6(manifest, key_pem)
    if manifest.get("installer"):
        manifest["installer_sig"] = _sign_bytes(canonical_installer(manifest), key_pem)
    return manifest


def verify_c6(manifest, signature_hex, n, e=EXPONENT):
    """True when `signature_hex` validly signs the manifest's c6 block."""
    return _verify_bytes(canonical_c6(manifest), signature_hex, n, e)


def public_numbers(key_pem):
    """(n, e) of the key's public half, for baking into the firmware."""
    _h, serialization, _p, _r = _load_backend()
    pub = serialization.load_pem_private_key(key_pem, password=None).public_key()
    nums = pub.public_numbers()
    return nums.n, nums.e


def keygen(path):
    """Generate a signing key at `path` (0600) and return (n, e)."""
    _h, serialization, _p, rsa = _load_backend()
    key = rsa.generate_private_key(public_exponent=EXPONENT, key_size=KEY_BITS)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    nums = key.public_key().public_numbers()
    return nums.n, nums.e


def key_constant(n, e=EXPONENT):
    """The line to paste into moy_ota.OTA_PUBLIC_KEYS (its hex is also
    moy_ota.c's KEYS_HEX entry)."""
    h = "%x" % n
    body = "\n".join("     '%s'" % h[i:i + 64] for i in range(0, len(h), 64))
    return "OTA_PUBLIC_KEYS = (\n    (\n%s,\n     %d),\n)" % (body, e)


def public_keys(path=MOY_OTA):
    """moy_ota.OTA_PUBLIC_KEYS, read out of its source: ((modulus_hex,
    exponent), ...)."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "OTA_PUBLIC_KEYS" for t in node.targets):
            return tuple(tuple(k) for k in ast.literal_eval(node.value))
    raise SystemExit("%s names no OTA_PUBLIC_KEYS" % path)


def keys_module(keys):
    """The text of `release_keys.py`, the module the browser console freezes
    (firmware/web_runner/build.sh): `KEYS`, the keys a page checks its
    release's index with (cart_index.INDEX_KEYS, which web_boot sets)."""
    return ("# GENERATED by tools/ota_sign.py keys-module from device/moy_ota.py's\n"
            "# OTA_PUBLIC_KEYS: the keys a release's index is signed under.\n"
            "KEYS = %r\n" % (tuple(keys),))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("keygen", help="generate a signing key (run this once)")
    g.add_argument("--out", default=DEFAULT_KEY)

    s = sub.add_parser("sign", help="add a `sig` (and its blocks' signatures) to a "
                                    "manifest, in place")
    s.add_argument("manifest")
    s.add_argument("--key", help="PEM or a path to one (default: $%s)" % ENV_KEY)

    v = sub.add_parser("verify", help="check a manifest's signature")
    v.add_argument("manifest")
    v.add_argument("--public-key", required=True, help="modulus n, in hex")

    si = sub.add_parser("sign-index", help="sign a carts repository's index, in place")
    si.add_argument("index")
    si.add_argument("--key", help="PEM or a path to one (default: $%s)" % ENV_KEY)

    km = sub.add_parser("keys-module", help="the public keys as the browser console's module")
    km.add_argument("out")

    args = ap.parse_args(argv)

    if args.cmd == "keys-module":
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(keys_module(public_keys()))
        return 0

    if args.cmd == "sign-index":
        key_pem = read_key(args.key)
        if not key_pem:
            raise SystemExit("no signing key: set $%s or pass --key" % ENV_KEY)
        with open(args.index, "rb") as f:
            data = f.read()
        with open(args.index, "wb") as f:
            f.write(sign_index(data, key_pem))
        print("signed %s" % args.index)
        return 0

    if args.cmd == "keygen":
        if os.path.exists(args.out):
            raise SystemExit("refusing to overwrite an existing key: %s\n"
                             "(a lost signing key means every board needs a "
                             "USB reflash to trust a new one)" % args.out)
        n, e = keygen(args.out)
        print("wrote %s (mode 0600)\n" % args.out)
        print("1. Back it up somewhere you will still have in a year. If it is\n"
              "   lost, updates can no longer be signed and every deployed board\n"
              "   needs a cable to trust a replacement.\n")
        print("2. Give it to CI:\n")
        print("     gh secret set %s < %s\n" % (ENV_KEY, args.out))
        print("3. Bake the public half into the firmware -- replace\n"
              "   OTA_PUBLIC_KEYS in device/moy_ota.py with:\n")
        print(key_constant(n, e))
        print("\n   and KEYS_HEX in native/moy_net/moy_ota.c with the same hex\n"
              "   (tests/test_ota_signing.py holds the two equal).")
        print("\n   Boards already in the field trust the key in the image they\n"
              "   are RUNNING, so this takes effect for them one update later.")
        return 0

    with open(args.manifest, encoding="utf-8") as f:
        manifest = json.load(f)

    if args.cmd == "sign":
        key_pem = read_key(args.key)
        if not key_pem:
            raise SystemExit("no signing key: set $%s or pass --key" % ENV_KEY)
        sign_all(manifest, key_pem)
        with open(args.manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, sort_keys=True)
            f.write("\n")
        print("signed %s (%s v%s)" % (args.manifest, manifest.get("channel"),
                                      manifest.get("version")))
        return 0

    sig = manifest.pop("sig", None)
    if not sig:
        print("NOT SIGNED: %s" % args.manifest)
        return 1
    ok = verify(manifest, sig, int(args.public_key, 16))
    print("%s: %s" % (args.manifest, "valid" if ok else "INVALID"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
