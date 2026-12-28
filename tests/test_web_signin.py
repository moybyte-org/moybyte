"""The webhost's sign-in and its sealed routes (native/moy_net/moy_webauth.c,
moy_seal.h; docs/os_2026-11/system.md section 3), on the host's one library.

Two clients drive the board's C. `seal_client.Browser` is the browser's own C
(moy_seal_web.c, what the worker runs in the wasm). `Ref` below is a second
page written here from moy_seal.h's protocol text alone -- hashlib, hmac, the
`cryptography` package's AES-GCM and a P-256 in plain Python -- so a mistake
both ends share through moy_seal.c (a label, a nonce layout, a transcript)
fails here instead of agreeing with itself.

What it holds: pairing by the QR's token and by the console's password
(SPAKE2+, RFC 9383, held to its test vector; a copy of the password's
record pairs nothing), a key login after either; a token used once and
gone after its ten minutes; a wrong token, key or password counted by the
backoff, per address and from anywhere; a recorded login, a replayed or
tampered request and a tampered, truncated or reordered answer refused; a
dropped key ending its sessions; a new browser's key never taking the place
of one signed in now; an old pin URL refused; the keys kept in
system/webkeys across a restart and a broken file read as none; the open
routes open and a refused request never reaching the store; /run and
/update answered sealed by the VM; /auth's parser fuzzed; a flood of hellos
evicting its own source's nonces, and a nonce another's flood took answered
409 and counted nothing; a known key signing in through the lockout from
anywhere; the count from anywhere leaking slowly instead of clearing; the
password's eight-character floor; nothing timed coming back after 2^32 ms;
a password change signing every browser out; every stamp on the VM's clock;
and the page's own end (signin_test.mjs).
"""

import ctypes
import hmac
import json
import os
import random
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from net_ports import free_port  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "device"))

import moy_webhost as wh  # noqa: E402
import console_webhost as cw  # noqa: E402
import seal_client  # noqa: E402
from seal_client import Refused, split  # noqa: E402
from runtime import net_binding as nb  # noqa: E402
from runtime import ssh_service  # noqa: E402
from p256_ref import (CB, CONTEXT, G, M, N, NP, P, RFC_M, RFC_N, ec_add, ec_dec,  # noqa: E402
                      ec_enc, ec_mul, ec_neg, hkdf, hm, pw_scalars, record, spake2p_keys)

AESGCM = pytest.importorskip("cryptography.hazmat.primitives.ciphers.aead").AESGCM

FREE, FREE_ALL, FIRST_MS, FORGET_MS, DECAY_MS = 10, 30, 1000, 3600 * 1000, 600 * 1000
TOKEN_MS = 600000
PASSWORD = "correct horse"


def _store(tmp_path):
    root = tmp_path / "carts"
    (root / "hop.moy").mkdir(parents=True)
    (root / "hop.moy" / "main.py").write_text("x = 1\n")
    (root / "hop.moy" / "manifest.json").write_text('{"title": "Hop"}')
    return root


def _system(tmp_path, password=None):
    d = tmp_path / "system"
    d.mkdir(exist_ok=True)
    if password:
        (d / "password").write_text(ssh_service.hashed(password, "5a1t"))
    return d


def _host(tmp_path, password=None, **kw):
    """A host off a socket with its sign-in on, configured."""
    kw.setdefault("port", 0)
    h = wh.WebHost(str(_store(tmp_path)), auth=str(_system(tmp_path, password)), **kw)
    h.handle_http("GET", "/sync", b"")
    return h


def _page(h):
    return seal_client.Browser(h.handle_http)


def _paired(h):
    p = _page(h)
    p.pair_token(nb.web_token())
    return p


def status(resp):
    return split(resp)[0]


def doc(resp):
    return json.loads(split(resp)[2])


# -- a second page, from the protocol's text ---------------------------------------

def nonce(kind, index, seq):
    return bytes([kind]) + index.to_bytes(3, "big") + seq.to_bytes(8, "big")


class Ref:
    """A page from moy_seal.h's text: the sign-in, sealed requests, answers
    opened record by record."""

    def __init__(self, send, name="Ref on Host"):
        self.send = send
        self.name = name
        self.seq = 0

    def _auth(self, body):
        resp = self.send("POST", "/auth", json.dumps(body).encode())
        st, _h, b = split(resp)
        if st != 200:
            raise Refused(st, json.loads(b))
        return json.loads(b)

    def hello(self):
        d = self._auth({"op": "hello"})
        self.id, self.nb = bytes.fromhex(d["id"]), bytes.fromhex(d["nb"])
        self.nc = os.urandom(16)
        self.salt = d.get("salt")
        self.iter = d.get("iter")
        return d

    def _ids(self):
        return self.id + self.nb + self.nc

    def _signed(self, d, key, kid):
        sid = bytes.fromhex(d["sid"])
        assert hmac.compare_digest(bytes.fromhex(d["proof"]),
                                   hm(key, b"moy1 board\0", self._ids(), kid, sid))
        okm = hkdf(self.nb + self.nc, key, b"moy1 session\0" + kid, 32)
        self.key, self.kid, self.sid = key, kid, sid
        self.kc, self.kb = okm[:16], okm[16:]
        self.seq = 0

    def pair_token(self, token_hex):
        self.hello()
        t = bytes.fromhex(token_hex)
        mac = hm(t, b"moy1 token\0", self._ids(), self.name.encode())
        d = self._auth({"op": "token", "nb": self.nb.hex(), "nc": self.nc.hex(),
                        "mac": mac.hex(), "name": self.name})
        pad = hm(t, b"moy1 wrap\0", self._ids())[:16]
        key = bytes(a ^ b for a, b in zip(bytes.fromhex(d["key"]), pad))
        self._signed(d, key, bytes.fromhex(d["kid"]))

    def sign_in(self):
        key, kid = self.key, self.kid
        self.hello()
        mac = hm(key, b"moy1 key\0", self._ids(), kid)
        d = self._auth({"op": "key", "nb": self.nb.hex(), "nc": self.nc.hex(),
                        "kid": kid.hex(), "mac": mac.hex()})
        self._signed(d, key, kid)

    def pair_password(self, password, scalars=None):
        """SPAKE2+'s prover (RFC 9383) with w0 and w1 from the password, or
        `scalars` given: (w0, w1) as someone who holds only the record would
        try them."""
        self.hello()
        w0, w1 = scalars or pw_scalars(password, self.salt, self.iter)
        x = random.SystemRandom().randrange(1, N)
        X = ec_enc(ec_add(ec_mul(x, G), ec_mul(w0, M)))
        d = self._auth({"op": "pake", "nb": self.nb.hex(), "nc": self.nc.hex(),
                        "X": X.hex(), "name": self.name})
        Y = bytes.fromhex(d["Y"])
        t = ec_add(ec_dec(Y), ec_neg(ec_mul(w0, NP)))
        shared, cp, cv = spake2p_keys(CONTEXT, b"moy1 browser" + self.nc,
                                      b"moy1 board" + self.id + self.nb, X, Y,
                                      ec_mul(x, t), ec_mul(w1, t), w0)
        if not hmac.compare_digest(bytes.fromhex(d["cB"]), cv):
            self.confirm_p = cp
            raise AssertionError("the board's confirmation does not check")
        d = self._auth({"op": "confirm", "nb": self.nb.hex(), "cA": cp.hex()})
        pad = hm(shared[:16], b"moy1 wrap\0", self._ids())[:16]
        key = bytes(a ^ b for a, b in zip(bytes.fromhex(d["key"]), pad))
        self._signed(d, key, bytes.fromhex(d["kid"]))

    def seal(self, method, path, body=b""):
        self.seq += 1
        target = path + ("&" if "?" in path else "?") + "s=%s&n=%d" % (self.sid.hex(), self.seq)
        aad = b"moy1 req\0" + method.encode() + b"\0" + target.encode()
        sealed = AESGCM(self.kc).encrypt(nonce(1, 0, self.seq), body, aad)
        if body:
            return target, sealed, self.seq
        return target + "&t=" + sealed.hex(), b"", self.seq

    def open(self, seq, st, raw):
        out, i, at = b"", 0, 0
        while True:
            head = raw[at:at + 4]
            v = int.from_bytes(head, "big")
            n = v & 0x7fffffff
            aad = b"moy1 res\0" + st.to_bytes(2, "big") + head
            out += AESGCM(self.kb).decrypt(nonce(2, i, seq), raw[at + 4:at + 4 + n + 16], aad)
            at += 4 + n + 16
            i += 1
            if v & 0x80000000:
                assert at == len(raw), "bytes after the last record"
                return out

    def call(self, method, path, body=b""):
        target, sealed, seq = self.seal(method, path, body)
        st, head, raw = split(self.send(method, target, sealed))
        assert "application/octet-stream" in head, (st, raw)
        return st, self.open(seq, st, raw)


# -- the reference against the board ---------------------------------------------

def test_the_spake2_points_are_rfc_9382s():
    """The C's uncompressed M and N are the RFC's compressed ones, on the curve."""
    src = (ROOT / "native" / "moy_net" / "moy_seal.c").read_text()
    for name, rfc in (("SPAKE_M", RFC_M), ("SPAKE_N", RFC_N)):
        body = src.split("static const uint8_t %s[MOY_SEAL_POINT] = {" % name)[1].split("}")[0]
        raw = bytes(int(b, 16) for b in body.replace(",", " ").split())
        pt = ec_dec(bytes.fromhex(rfc))
        assert raw == ec_enc(pt), name
        assert (pt[1] ** 2 - pt[0] ** 3 + 3 * pt[0] - CB) % P == 0


# RFC 9383 appendix C, the P256-SHA256-HKDF-SHA256-HMAC-SHA256 vector.
V9383 = dict(
    context=b"SPAKE2+-P256-SHA256-HKDF-SHA256-HMAC-SHA256 Test Vectors",
    w0="bb8e1bbcf3c48f62c08db243652ae55d3e5586053fca77102994f23ad95491b3",
    w1="7e945f34d78785b8a3ef44d0df5a1a97d6b3b460409a345ca7830387a74b1dba",
    L="04eb7c9db3d9a9eb1f8adab81b5794c1f13ae3e225efbe91ea487425854c7fc00f00bfedcbd09b2400142d"
      "40a14f2064ef31dfaa903b91d1faea7093d835966efd",
    x="d1232c8e8693d02368976c174e2088851b8365d0d79a9eee709c6a05a2fad539",
    X="04ef3bd051bf78a2234ec0df197f7828060fe9856503579bb1733009042c15c0c1de127727f418b5966afa"
      "dfdd95a6e4591d171056b333dab97a79c7193e341727",
    y="717a72348a182085109c8d3917d6c43d59b224dc6a7fc4f0483232fa6516d8b3",
    Y="04c0f65da0d11927bdf5d560c69e1d7d939a05b0e88291887d679fcadea75810fb5cc1ca7494db39e82ff2"
      "f50665255d76173e09986ab46742c798a9a68437b048",
    Z="04bbfce7dd7f277819c8da21544afb7964705569bdf12fb92aa388059408d50091a0c5f1d3127f56813b53"
      "37f9e4e67e2ca633117a4fbd559946ab474356c41839",
    V="0458bf27c6bca011c9ce1930e8984a797a3419797b936629a5a937cf2f11c8b9514b82b993da8a46e664f2"
      "3db7c01edc87faa530db01c2ee405230b18997f16b68",
    confirmP="926cc713504b9b4d76c9162ded04b5493e89109f6d89462cd33adc46fda27527",
    confirmV="9747bcc4f8fe9f63defee53ac9b07876d907d55047e6ff2def2e7529089d3e68",
    shared="0c5f8ccd1413423a54f6c1fb26ff01534a87f893779c6e68666d772bfd91f3e7",
)


def _c_side(prover, v):
    """One side of the vector through moy_seal.c: (share, shared, cp, cv)."""
    import ctypes
    lib = nb._lib()
    s = ctypes.create_string_buffer(512)            # a moy_seal_spake_t
    H = bytes.fromhex
    if prover:
        assert lib.moy_seal_spake_prover(s, H(v["w0"]), H(v["w1"]), H(v["x"])) == 0
    else:
        assert lib.moy_seal_spake_verifier(s, H(v["w0"]), H(v["L"]), H(v["y"])) == 0
    share = s.raw[32 * 3 + 65:32 * 3 + 130]          # moy_seal_spake_t's mine
    shared, cp, cv = (ctypes.create_string_buffer(32) for _ in range(3))
    peer = H(v["Y"] if prover else v["X"])
    assert lib.moy_seal_spake_keys(s, v["context"], len(v["context"]), b"client", 6, b"server", 6,
                                   peer, shared, cp, cv) == 0
    return share.hex(), shared.raw.hex(), cp.raw.hex(), cv.raw.hex()


def test_spake2_plus_answers_rfc_9383_s_vector_on_both_sides():
    v = V9383
    for prover in (True, False):
        share, shared, cp, cv = _c_side(prover, v)
        assert share == (v["X"] if prover else v["Y"])
        assert (shared, cp, cv) == (v["shared"], v["confirmP"], v["confirmV"])
    # and the reference, from the RFC's text
    w0, w1 = int(v["w0"], 16), int(v["w1"], 16)
    X, Y = bytes.fromhex(v["X"]), bytes.fromhex(v["Y"])
    assert ec_enc(ec_mul(w1, G)).hex() == v["L"]
    assert ec_enc(ec_add(ec_mul(int(v["x"], 16), G), ec_mul(w0, M))) == X
    t = ec_add(ec_dec(Y), ec_neg(ec_mul(w0, NP)))
    z, vv = ec_mul(int(v["x"], 16), t), ec_mul(w1, t)
    assert (ec_enc(z).hex(), ec_enc(vv).hex()) == (v["Z"], v["V"])
    got = spake2p_keys(v["context"], b"client", b"server", X, Y, z, vv, w0)
    assert [b.hex() for b in got] == [v["shared"], v["confirmP"], v["confirmV"]]


def test_the_password_s_record_is_the_reference_s_and_checks_its_password_alone():
    rec = nb.pw_hash(PASSWORD, "5a1t")
    assert rec == record(PASSWORD, "5a1t") and rec.startswith("$moy2$32768$5a1t$")
    assert nb.pw_check(PASSWORD, rec) and nb.pw_check(PASSWORD, rec + "\n")
    assert not nb.pw_check(PASSWORD + "!", rec)
    w0, l = rec.split("$")[4:6]
    # strict: every other shape is no password
    for bad in (rec.replace("$moy2$", "$moy1$"), rec.replace("$32768$", "$32767$"),
                rec.replace("$32768$", "$032768$"), rec.replace("$32768$", "$8388608$"),
                rec[:-2], rec + "00", rec.replace(w0, w0[:-1] + "g"),
                rec.replace("$5a1t$", "$$"), rec.replace("$5a1t$", "$" + "s" * 33 + "$"),
                "$moy1$5a1t$" + "ab" * 32):
        assert not nb.pw_check(PASSWORD, bad), bad
    for bad_salt in ("", "a$b", "a b", "s" * 33):
        with pytest.raises(ValueError):
            nb.pw_hash(PASSWORD, bad_salt)
    assert len(l) == 130 and l.startswith("04")


def test_a_copy_of_the_record_pairs_no_browser(tmp_path):
    """The record holds w0 and L = w1*G, never w1: whoever read the card can
    run the PAKE with w0 but not finish it, and the board refuses its
    confirmation; the password still pairs."""
    h = _host(tmp_path, password=PASSWORD)
    rec = (tmp_path / "system" / "password").read_text()
    w0 = int(rec.split("$")[4], 16)
    thief = Ref(h.handle_http, name="Thief")
    with pytest.raises(AssertionError, match="confirmation"):
        thief.pair_password(None, scalars=(w0, random.randrange(1, N)))
    with pytest.raises(Refused) as e:
        thief._auth({"op": "confirm", "nb": thief.nb.hex(), "cA": thief.confirm_p.hex()})
    assert e.value.status == 403
    ref = Ref(h.handle_http)
    ref.pair_password(PASSWORD)
    assert ref.call("GET", "/carts.json")[0] == 200


def test_an_older_record_reads_as_no_password(tmp_path, monkeypatch):
    h = _host(tmp_path)
    (tmp_path / "system" / "password").write_text("$moy1$5a1t$" + "ab" * 32 + "\n")
    d = Ref(h.handle_http).hello()
    assert d["pw"] is False and d["salt"] == "" and d["iter"] == 0
    monkeypatch.setattr(ssh_service, "_path", lambda ws, name: str(tmp_path / "system" / name))
    assert not ssh_service.is_set(None)


def test_the_browser_s_c_holds_the_hello_s_rounds_to_the_floor(tmp_path):
    """A forged hello asking for cheap rounds gets no PAKE from the page."""
    h = _host(tmp_path, password=PASSWORD)

    def send(method, path, body):
        resp = h.handle_http(method, path, body)
        if b'"op":"hello"' in body:
            return resp.replace(b'"iter":32768', b'"iter":1024 ')
        return resp
    page = seal_client.Browser(send)
    with pytest.raises(AssertionError, match="refused to build"):
        page.pair_password(PASSWORD)
    _page(h).pair_password(PASSWORD)


def test_a_reference_page_pairs_by_token_and_its_calls_seal_both_ways(tmp_path):
    h = _host(tmp_path)
    ref = Ref(h.handle_http)
    ref.pair_token(nb.web_token())
    st, plain = ref.call("GET", "/carts.json")
    assert st == 200 and json.loads(plain)["hop.moy/main.py"] == "x = 1\n"
    batch = json.dumps({"v": 1, "ops": [{"p": "hop.moy/main.py", "t": "x = 2\n"}]}).encode()
    st, plain = ref.call("POST", "/sync", batch)
    assert st == 200 and json.loads(plain) == {"ok": 1, "err": []}
    assert (tmp_path / "carts" / "hop.moy" / "main.py").read_text() == "x = 2\n"
    ref.sign_in()
    assert ref.call("GET", "/files.json")[0] in (200, 404)


def test_a_reference_page_pairs_by_password_and_the_browser_s_c_signs_in_with_its_key(
        tmp_path):
    h = _host(tmp_path, password=PASSWORD)
    ref = Ref(h.handle_http)
    ref.pair_password(PASSWORD)
    assert ref.call("GET", "/carts.json")[0] == 200
    page = _page(h)
    page.hello()
    page.keys[page.board] = (ref.kid.hex(), ref.key.hex())
    page.sign_in()
    assert page.json("GET", "/carts.json")[0] == 200


def test_the_browser_s_c_and_the_reference_agree_on_a_password_pairing(tmp_path):
    h = _host(tmp_path, password=PASSWORD)
    page = _page(h)
    page.pair_password(PASSWORD)
    kid, key = page.keys[page.board]
    ref = Ref(h.handle_http)
    ref.key, ref.kid = bytes.fromhex(key), bytes.fromhex(kid)
    ref.sign_in()
    assert ref.call("GET", "/carts.json")[0] == 200


def test_an_answer_of_many_records_opens_and_any_change_to_it_does_not(tmp_path):
    h = _host(tmp_path)
    (tmp_path / "carts" / "hop.moy" / "big.txt").write_text("y" * 20000)
    ref = Ref(h.handle_http)
    ref.pair_token(nb.web_token())
    target, _b, seq = ref.seal("GET", "/carts.json")
    st, _head, raw = split(h.handle_http("GET", target, b""))
    assert json.loads(ref.open(seq, st, raw))["hop.moy/big.txt"] == "y" * 20000
    n0 = int.from_bytes(raw[:4], "big")
    first, rest = raw[:4 + n0 + 16], raw[4 + n0 + 16:]
    assert rest[:4] != b"\x80\0\0\0", "one record: the test proves nothing"
    flipped = bytearray(raw)
    flipped[10] ^= 1
    for bad in (bytes(flipped), raw[:-20], rest + first, first + raw[-20:]):
        with pytest.raises(Exception):
            ref.open(seq, st, bad)
    with pytest.raises(Exception):
        ref.open(seq, 201, raw)                          # the status is sealed too


# -- the browser's C against the board ------------------------------------------

def test_the_browser_s_c_refuses_what_the_reference_refuses(tmp_path):
    h = _host(tmp_path)
    (tmp_path / "carts" / "hop.moy" / "big.txt").write_text("y" * 20000)
    page = _paired(h)
    target, _b, seq = page.seal("GET", "/carts.json")
    st, _head, raw = split(h.handle_http("GET", target, b""))
    n0 = int.from_bytes(raw[:4], "big")
    first, rest = raw[:4 + n0 + 16], raw[4 + n0 + 16:]
    flipped = bytearray(raw)
    flipped[10] ^= 1
    for bad in (bytes(flipped), raw[:-20], rest + first, first + raw[-20:]):
        assert page.open(seq, st, bad) is None
    assert page.open(seq, 201, raw) is None
    assert json.loads(page.open(seq, st, raw))["hop.moy/big.txt"] == "y" * 20000


def test_a_token_pairs_once_and_not_after_its_ten_minutes(tmp_path):
    h = _host(tmp_path)
    token = nb.web_token()
    _page(h).pair_token(token)
    with pytest.raises(Refused) as e:
        _page(h).pair_token(token)
    assert (e.value.status, e.value.doc) == (403, {"error": "token"})
    late = nb.web_token()
    nb._skew_clock(TOKEN_MS + 1)
    with pytest.raises(Refused) as e:
        _page(h).pair_token(late)
    assert e.value.status == 403
    fresh = nb.web_token()
    assert fresh != late and len(fresh) == 32
    old = nb.web_token()
    with pytest.raises(Refused):
        _page(h).pair_token(fresh)                       # a new token drops the last
    _page(h).pair_token(old)


def test_a_stored_key_signs_in_and_a_wrong_one_is_refused(tmp_path):
    h = _host(tmp_path)
    page = _paired(h)
    again = _page(h)
    again.keys = dict(page.keys)
    again.sign_in()
    assert again.json("GET", "/carts.json")[0] == 200
    kid, key = page.keys[page.board]
    wrong = _page(h)
    wrong.keys = {page.board: (kid, ("0" if key[0] != "0" else "1") + key[1:])}
    with pytest.raises(Refused) as e:
        wrong.sign_in()
    assert (e.value.status, e.value.doc) == (403, {"error": "key"})
    wrong.keys = {page.board: ("00" * 8, key)}
    with pytest.raises(Refused) as e:
        wrong.sign_in()
    assert (e.value.status, e.value.doc) == (403, {"error": "kid"})


def test_a_password_pairs_and_a_wrong_one_fails_at_the_browser(tmp_path):
    h = _host(tmp_path, password=PASSWORD)
    assert _page(h).hello()["pw"] is True
    with pytest.raises(AssertionError):
        _page(h).pair_password("correct horsf")
    page = _page(h)
    page.pair_password(PASSWORD)
    assert page.json("GET", "/carts.json")[0] == 200
    names = [k[3] for k in nb.web_keys()]
    assert names == ["Test on Host"]


def test_with_no_password_a_browser_pairs_only_by_the_qr(tmp_path):
    h = _host(tmp_path)
    hello = _page(h).hello()
    assert hello["pw"] is False
    with pytest.raises(Refused) as e:
        _page(h).pair_password(PASSWORD)
    assert (e.value.status, e.value.doc) == (403, {"error": "nopw"})


def _claim(h, claim, record=None):
    """POST /auth's claim: (status, doc)."""
    body = {"op": "claim", "claim": claim,
            "record": record or ssh_service.hashed(PASSWORD, "c1a1m")}
    st, _h, b = split(h.handle_http("POST", "/auth", json.dumps(body).encode()))
    return st, json.loads(b)


def test_the_claim_sets_the_first_password_once_and_its_browser_pairs(tmp_path):
    """Improv's claim (moy_webauth.c, THE CLAIM): the browser the cable sent
    makes the record, the board takes it once, and that browser pairs by the
    password in the same step; the record is the reference's form."""
    h = _host(tmp_path)
    claim = nb.web_claim()
    assert len(claim) == 32 and nb.web_claim() == claim, "one claim a boot"
    page = _page(h)
    page.claim(claim, PASSWORD)
    assert page.json("GET", "/carts.json")[0] == 200
    rec = (tmp_path / "system" / "password").read_text()
    assert rec.startswith("$moy2$") and rec.endswith("\n") and rec.count("\n") == 1
    assert _page(h).hello()["pw"] is True
    assert nb.web_claim() == "", "a board with a password has no claim"
    _page(h).pair_password(PASSWORD)


def test_the_claim_is_refused_twice_without_its_token_and_once_a_password_exists(tmp_path):
    h = _host(tmp_path)
    claim = nb.web_claim()
    assert _claim(h, "00" * 16) == (403, {"error": "claim"})
    assert _claim(h, "") == (403, {"error": "claim"})
    assert _claim(h, claim, record="$moy2$1$x$00$00") == (400, {"error": "record"})
    assert _claim(h, claim, record="no record") == (400, {"error": "record"})
    assert _claim(h, claim) == (200, {"ok": True})
    assert _claim(h, claim) == (403, {"error": "claimed"})          # twice
    h2 = _host(tmp_path / "other", password=PASSWORD)
    assert nb.web_claim() == ""
    assert _claim(h2, claim) == (403, {"error": "claimed"})
    assert (tmp_path / "other" / "system" / "password").read_text() == \
        ssh_service.hashed(PASSWORD, "5a1t")


def test_a_claim_that_sets_the_password_tells_the_vm_once(tmp_path):
    """The claim writes the record behind the VM, so the poll after it says
    so once (`on_password`, which starts the SSH server): a refused claim
    and a pairing say nothing."""
    said = []
    h = _host(tmp_path, on_password=lambda: said.append(1))
    claim = nb.web_claim()
    assert _claim(h, "00" * 16)[0] == 403
    h.poll()
    assert said == []
    page = _page(h)
    page.claim(claim, PASSWORD)
    h.poll()
    h.poll()
    assert said == [1]
    _page(h).pair_password(PASSWORD)
    h.poll()
    assert said == [1]


def test_a_console_s_webhost_starts_the_ssh_server_on_a_claim(tmp_path, monkeypatch):
    """Every console's webhost (make_webhost) answers the claim's word with
    the SSH server's start, as `passwd` starts it (the Zero's is zero_shell's)."""
    import types
    started = []
    stub = types.SimpleNamespace(start=started.append, system_dir=lambda ws: str(tmp_path),
                                 is_set=lambda ws: False, is_password=lambda ws, pw: False)
    monkeypatch.setitem(sys.modules, "ssh_service", stub)
    ws = types.SimpleNamespace()
    h = cw.make_webhost(ws, str(_store(tmp_path)), port=0)
    h.on_password()
    assert started == [ws]


def test_a_wrong_claim_counts_as_a_wrong_credential(tmp_path):
    h = _host(tmp_path)
    nb.web_claim()
    for _ in range(FREE + 1):
        assert _claim(h, "11" * 16)[0] == 403
    st, d = _claim(h, nb.web_claim())
    assert st == 429 and d["error"] == "wait"


def test_the_claim_outlives_a_restart_until_it_is_taken(tmp_path):
    """The link setup gave survives a reboot: the claim sits in
    system/claim until it is used, and a board with a password drops it."""
    h = _host(tmp_path)
    claim = nb.web_claim()
    assert (tmp_path / "system" / "claim").read_text() == claim + "\n"
    nb.web_auth(None)
    nb.web_auth(str(tmp_path / "system"))
    assert nb.web_claim() == claim, "a reboot keeps the claim"
    assert _claim(h, claim) == (200, {"ok": True})
    assert not (tmp_path / "system" / "claim").exists()
    nb.web_auth(None)
    nb.web_auth(str(tmp_path / "system"))
    assert nb.web_claim() == ""


def test_the_cable_s_fresh_claim_replaces_a_password_and_signs_everyone_out(tmp_path):
    """A claim minted on the cable's request takes a board that has a
    password: the new record replaces it, every session ends (the old
    browsers sign in again by their keys), and the browser that sent it
    pairs by the new password."""
    h = _host(tmp_path, password=PASSWORD)
    old = _page(h)
    old.pair_password(PASSWORD)
    assert old.json("GET", "/carts.json")[0] == 200
    assert nb.web_claim() == "", "a password: no claim unless the cable asks"
    stale = nb.web_claim(True)
    claim = nb.web_claim(True)
    assert len(claim) == 32 and claim != stale
    assert _claim(h, stale) == (403, {"error": "claim"}), "a newer claim drops the last"
    page = _page(h)
    page.claim(claim, "a new one 42")
    assert page.json("GET", "/carts.json")[0] == 200
    assert nb.web_signout() == 1, "the old browser's session ended with the claim"
    old.sign_in()
    assert old.json("GET", "/carts.json")[0] == 200, "its key is kept"
    with pytest.raises(AssertionError):
        _page(h).pair_password(PASSWORD)
    _page(h).pair_password("a new one 42")
    assert _claim(h, claim) == (403, {"error": "claimed"}), "taken once"


def test_a_cable_claim_lasts_one_boot_and_a_password_change_drops_it(tmp_path):
    h = _host(tmp_path, password=PASSWORD)
    claim = nb.web_claim(True)
    nb.web_auth(None)
    nb.web_auth(str(tmp_path / "system"))
    assert _claim(h, claim) == (403, {"error": "claimed"})
    assert not (tmp_path / "system" / "claim").exists()
    claim = nb.web_claim(True)
    nb.web_signout()                     # passwd: the password changed another way
    assert _claim(h, claim) == (403, {"error": "claimed"})


def test_the_hello_says_whether_the_board_pairs_by_cable(tmp_path):
    h = _host(tmp_path)
    assert _page(h).hello()["cable"] is False
    nb.web_cable(1)
    try:
        assert _page(h).hello()["cable"] is True
    finally:
        nb.web_cable(0)


def test_a_recorded_sign_in_does_not_sign_in_again(tmp_path):
    """Every login answers a hello's fresh nonce, used once: a replay finds it
    gone (409, which counts nothing)."""
    h = _host(tmp_path, password=PASSWORD)
    page = _paired(h)
    page.sign_in()
    body, _resp = page.last
    assert doc(h.handle_http("POST", "/auth", body)) == {"error": "nonce"}
    other = _page(h)
    other.pair_password(PASSWORD)
    confirm, _resp = other.last
    assert status(h.handle_http("POST", "/auth", confirm)) == 409
    token = nb.web_token()
    pairing = _page(h)
    pairing.pair_token(token)
    assert status(h.handle_http("POST", "/auth", pairing.last[0])) == 409


def test_a_replayed_request_is_refused_and_one_out_of_order_is_taken_once(tmp_path):
    h = _host(tmp_path)
    page = _paired(h)
    first = page.seal("GET", "/carts.json")
    second = page.seal("GET", "/carts.json")
    assert status(h.handle_http("GET", second[0], b"")) == 200
    assert status(h.handle_http("GET", first[0], b"")) == 200, "inside the window"
    for t in (first[0], second[0]):
        r = h.handle_http("GET", t, b"")
        assert (status(r), doc(r)) == (401, {"error": "auth"})
    old = page.seal("GET", "/carts.json")
    for _ in range(70):
        page.json("GET", "/carts.json")
    assert status(h.handle_http("GET", old[0], b"")) == 401, "older than the window"


def test_a_tampered_request_is_refused_before_its_body_is_read(tmp_path):
    h = _host(tmp_path)
    page = _paired(h)
    root = tmp_path / "carts" / "hop.moy" / "main.py"
    batch = json.dumps({"v": 1, "ops": [{"p": "hop.moy/main.py", "t": "x = 9\n"}]}).encode()
    target, sealed, _seq = page.seal("POST", "/sync", batch)
    flipped = bytearray(sealed)
    flipped[3] ^= 1
    assert status(h.handle_http("POST", target, bytes(flipped))) == 401
    target, sealed, _seq = page.seal("POST", "/sync", batch)
    assert status(h.handle_http("POST", target.replace("/sync", "/sync?x=1&"), sealed)) == 401
    assert status(h.handle_http("PUT", target, sealed)) in (401, 405)
    assert root.read_text() == "x = 1\n"
    get, _b, _s = page.seal("GET", "/carts.json")
    assert status(h.handle_http("GET", get.replace("/carts.json", "/files.json"), b"")) == 401
    cut = get[:-2] + ("00" if get[-2:] != "00" else "11")
    assert status(h.handle_http("GET", cut, b"")) == 401
    assert status(h.handle_http("POST", target, batch)) == 401, "a plain body under a session"


def test_a_request_with_no_session_and_an_old_pin_url_are_refused(tmp_path):
    h = _host(tmp_path)
    before = nb._drains()
    for path in ("/carts.json", "/files.json", "/apps.json", "/carts.json?pin=4321",
                 "/gpio", "/term"):
        r = h.handle_http("GET", path, b"")
        assert (status(r), doc(r)) == (401, {"error": "session"}), path
    r = h.handle_http("POST", "/sync", json.dumps(
        {"v": 1, "pin": "4321", "ops": [{"p": "hop.moy/main.py", "t": "x\n"}]}).encode())
    assert status(r) == 401
    assert nb._drains() == before, "a refused request touched the store"
    assert (tmp_path / "carts" / "hop.moy" / "main.py").read_text() == "x = 1\n"


def test_the_bundle_and_the_marker_stay_open(tmp_path):
    try:
        h = _host(tmp_path)
        nb._bake({"index.html.gz": b"\x1f\x8bpage"}, carts=tmp_path / "carts")
        r = h.handle_http("GET", "/", b"")      # the page's own address, then the page
        if status(r) == 302:
            loc = [l for l in split(r)[1].split("\r\n") if l.lower().startswith("location:")]
            r = h.handle_http("GET", loc[0].split(":", 1)[1].strip(), b"")
        assert status(r) == 200
        r = h.handle_http("GET", "/sync", b"")
        assert status(r) == 200 and doc(r)["sync"] == 1 and doc(r)["local"] == 1
    finally:
        nb._bake({})


def test_an_open_host_seals_nothing(tmp_path):
    h = wh.WebHost(str(_store(tmp_path)), port=0)
    r = h.handle_http("GET", "/carts.json", b"")
    assert status(r) == 200 and "application/json" in split(r)[1]
    assert doc(h.handle_http("POST", "/auth", b'{"op":"hello"}')) == {"v": 1, "open": True}


def test_a_dropped_key_ends_its_sessions_and_signs_in_no_more(tmp_path):
    h = _host(tmp_path)
    keep = _paired(h)
    page = _paired(h)                    # the browser's C holds one session: this one
    kid = page.keys[page.board][0]
    assert {k[0] for k in nb.web_keys()} == {kid, keep.keys[keep.board][0]}
    assert nb.web_key_drop(kid) == 1
    with pytest.raises(Refused) as e:
        page.call("GET", "/carts.json")
    assert e.value.status == 401
    with pytest.raises(Refused) as e:
        page.sign_in()
    assert (e.value.status, e.value.doc) == (403, {"error": "kid"})
    keep.sign_in()
    assert keep.json("GET", "/carts.json")[0] == 200
    assert nb.web_key_drop("all") == 1 and nb.web_keys() == []


def test_a_new_browser_s_key_never_takes_the_place_of_one_signed_in_now(tmp_path):
    """Sixteen keys kept: a seventeenth browser's pairing takes the place of a
    browser not signed in now, so a page in use is never signed out by
    another's pairing (two browsers on one console, owner 2026-11-25)."""
    import time
    h = _host(tmp_path)
    first = _paired(h)
    time.sleep(1.1)                      # its key the least recently seen (Unix seconds)
    for _ in range(15):
        _paired(h)
    assert len(nb.web_keys()) == 16
    first.sign_in()                      # the first browser in use again
    _paired(h)
    assert len(nb.web_keys()) == 16
    first.sign_in()
    assert first.json("GET", "/carts.json")[0] == 200


def test_the_keys_outlive_a_restart_and_a_broken_file_reads_as_none(tmp_path):
    h = _host(tmp_path)
    page = _paired(h)
    text = (tmp_path / "system" / "webkeys").read_text()
    assert text.startswith("moy-webkeys 1 %s\n" % page.board)
    assert page.keys[page.board][1] not in text.splitlines()[0]
    nb.web_auth(None)
    assert nb.web_auth(str(tmp_path / "system")) == page.board
    page.sign_in()
    (tmp_path / "system" / "webkeys").write_text("moy-webkeys 9 zz\njunk\n")
    nb.web_auth(None)
    other = nb.web_auth(str(tmp_path / "system"))
    assert len(other) == 32 and other != page.board
    assert nb.web_keys() == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_a_keys_file_that_will_not_read_is_never_saved_over(tmp_path):
    """A read that fails is no missing file (a card's error, no memory for
    the open): the browsers and the board's id stay in it, whatever is asked
    meanwhile. A page is told to come back, never that its key is unknown,
    which it would forget; and the next use that reads finds them all."""
    h = _host(tmp_path)
    page = _paired(h)
    kid = page.keys[page.board][0]
    f = tmp_path / "system" / "webkeys"
    text = f.read_bytes()
    nb.web_auth(None)
    assert nb.web_keys() is None, "before the sign-in has its folder nobody can say"
    f.chmod(0)
    try:
        nb.web_auth(str(tmp_path / "system"))
        assert nb.web_keys() is None and h.browsers() == []
        assert nb.web_key_drop(kid) == 0 and nb.web_key_drop("all") == 0
        with pytest.raises(Refused) as no:
            page.sign_in()
        assert no.value.status == 503
        with pytest.raises(Refused):
            _page(h).pair_token(nb.web_token())
    finally:
        f.chmod(0o600)
    assert f.read_bytes() == text
    assert [k[0] for k in nb.web_keys()] == [kid]
    page.sign_in()


def test_a_power_cut_between_the_two_renames_of_a_card_keeps_the_browsers(tmp_path):
    """On FAT a replace removes the old file before the new one takes its name:
    the .tmp alone is the whole table."""
    page = _paired(_host(tmp_path))
    f = tmp_path / "system" / "webkeys"
    nb.web_auth(None)
    f.rename(tmp_path / "system" / "webkeys.tmp")
    assert nb.web_auth(str(tmp_path / "system")) == page.board
    assert [k[0] for k in nb.web_keys()] == [page.keys[page.board][0]]
    assert f.read_text().startswith("moy-webkeys 1 %s\n" % page.board)


# Past any build's MOY_WEB_PATH_MAX: a board's 96 bytes, the host library's 4096.
_PAST_THE_LIMIT = "/" + "d/" * 2100


def test_a_system_folder_past_the_path_limit_is_refused_never_cut(tmp_path):
    """A folder the sign-in's path cannot hold would read a truncated path: no
    password, keys saved nowhere. The sign-in and the webhost refuse it."""
    deep = _PAST_THE_LIMIT + "system"
    with pytest.raises(OSError) as e:
        nb.web_auth(deep)
    assert e.value.errno == 22
    with pytest.raises(OSError) as e:
        nb.web_start(0, str(tmp_path / "carts"), None, [], deep, [])
    assert e.value.errno == 22
    nb.web_auth(None)


# -- the backoff -------------------------------------------------------------------

def _wait_ms(e):
    assert e.status == 429 and e.doc["error"] == "wait", (e.status, e.doc)
    return e.doc["ms"]


def _wrong_token(h):
    with pytest.raises(Refused) as e:
        _page(h).pair_token("00" * 16)
    return e.value


def test_wrong_credentials_past_the_free_ones_wait_a_doubling_window(tmp_path):
    h = _host(tmp_path, password=PASSWORD)
    page = _paired(h)
    for _ in range(FREE):
        assert _wrong_token(h).status == 403
    assert _wrong_token(h).status == 403, "the first one past is still answered"
    with pytest.raises(Refused) as e:
        page.sign_in()
    assert 0 < _wait_ms(e.value) <= FIRST_MS, "a right key is not even looked at"
    nb._skew_clock(FIRST_MS)
    with pytest.raises(AssertionError):
        _page(h).pair_password("wrong")                  # a PAKE counts until it confirms
    assert FIRST_MS < _wait_ms(_wrong_token(h)) <= 2 * FIRST_MS
    nb._skew_clock(2 * FIRST_MS)
    page.sign_in()                                       # and a right one clears the count
    for _ in range(FREE):
        assert _wrong_token(h).status == 403


def test_a_clock_past_two_to_the_31_holds_no_source_that_never_failed(tmp_path):
    """The links' clock is a uint32 of ms, past 2^31 after 24.8 days up: a
    source with no window then reads as none, not as one ending 24 days on."""
    h = _host(tmp_path)
    ms = nb._lib().moy_net_ms
    ms.restype = ctypes.c_uint32
    nb._skew_clock((0x80000000 + 1000 - ms()) & 0xFFFFFFFF)
    assert ms() >= 0x80000000
    _paired(h).sign_in()
    for _ in range(FREE + 1):
        assert _wrong_token(h).status == 403
    assert 0 < _wait_ms(_wrong_token(h)) <= FIRST_MS


def _from(host, src, body, method="POST", target="/auth"):
    """POST /auth `body` (or another request) from the address `src` over the
    serving socket."""
    c = socket.socket()
    c.settimeout(5)
    c.bind((src, 0))
    c.connect(("127.0.0.1", host.port))
    c.sendall(b"%s %s HTTP/1.1\r\nContent-Length: %d\r\n\r\n%s"
              % (method.encode(), target.encode(), len(body), body))
    got = b""
    for _ in range(400):
        host.poll()
        try:
            c.settimeout(0.005)
            k = c.recv(65536)
        except socket.timeout:
            continue
        if not k:
            break
        got += k
    c.close()
    return got


@pytest.fixture
def serving(tmp_path):
    hosts = []

    def make():
        h = wh.WebHost(str(_store(tmp_path)), port=free_port(), auth=str(_system(tmp_path)))
        h.start(ip="127.0.0.1")
        hosts.append(h)
        return h
    yield make
    for h in hosts:
        h.stop()


def _guess(h, src):
    page = seal_client.Browser(lambda m, t, b: _from(h, src, b))
    try:
        page.pair_token("00" * 16)
    except Refused as e:
        return e
    raise AssertionError("a wrong token paired")


def test_each_address_has_its_own_count(serving):
    h = serving()
    for _ in range(FREE + 1):
        assert _guess(h, "127.0.0.2").status == 403
    _wait_ms(_guess(h, "127.0.0.2"))
    assert _guess(h, "127.0.0.3").status == 403


def test_more_addresses_buy_no_more_guesses_and_a_paired_page_keeps_working(serving):
    h = serving()
    page = seal_client.Browser(lambda m, t, b: _from(h, "127.0.0.9", b))
    page.pair_token(nb.web_token())
    srcs = ["127.0.0.%d" % i for i in range(2, 6)]
    wrong = 0
    while wrong <= FREE_ALL:
        for src in srcs:
            if wrong <= FREE_ALL:
                assert _guess(h, src).status == 403
                wrong += 1
    _wait_ms(_guess(h, "127.0.0.7"))
    page.sign_in()
    nb._skew_clock(FORGET_MS)
    assert _guess(h, "127.0.0.7").status == 403, "an hour with no wrong one clears it"


def test_a_password_s_pake_answers_from_its_worker_over_a_socket(serving, tmp_path):
    h = serving()
    (tmp_path / "system" / "password").write_text(ssh_service.hashed(PASSWORD, "5a1t"))
    page = seal_client.Browser(lambda m, t, b: _from(h, "127.0.0.4", b))
    page.pair_password(PASSWORD)
    assert len(nb.web_keys()) == 1


# -- the routes the VM answers ----------------------------------------------------

class _StubUpdate:
    def status(self):
        return {"running": {"board": "test", "version": 1}, "state": "none"}

    def request(self, action, channel=None):
        return True, "queued"

    def step(self):
        return False


def test_run_and_update_are_sealed_routes_the_vm_answers(tmp_path):
    launched = []
    h = _host(tmp_path, on_run=lambda n: (launched.append(n), "Hop")[1])
    h.update = _StubUpdate()
    r = h.handle_http("POST", "/run", b'{"cart": "hop"}')
    assert status(r) == 401 and not launched, "a request with no session reached the launcher"
    page = _paired(h)
    assert page.json("POST", "/run", {"cart": "hop"}) == (200, {"run": "Hop"})
    assert launched == ["hop"]
    st, d = page.json("GET", "/update")
    assert st == 200 and d["state"] == "none"
    st, d = page.json("POST", "/update", {"action": "check"})
    assert st == 200 and d["ok"] is True


# -- the parser -------------------------------------------------------------------

def test_auth_bodies_that_are_not_a_sign_in_are_refused(tmp_path):
    h = _host(tmp_path, password=PASSWORD)
    rnd = random.Random(7)
    hello = doc(h.handle_http("POST", "/auth", b'{"op":"hello"}'))
    shapes = [b"", b"{", b"[]", b"null", b'{"op":1}', b'{"op":"key"}',
              b'{"op":"key","nb":"zz","nc":"00","kid":"00","mac":"00"}',
              ('{"op":"token","nb":"%s","nc":"%s","mac":"%s","name":"%s"}'
               % (hello["nb"], "11" * 16, "22" * 32, "n" * 400)).encode(),
              ('{"op":"pake","nb":"%s","nc":"%s","X":"04%s","name":"x"}'
               % (hello["nb"], "11" * 16, "00" * 64)).encode(),
              ('{"op":"pake","nb":"%s","nc":"%s","X":"%s","name":"x"}'
               % (hello["nb"], "11" * 16, "04" + "ff" * 64)).encode(),
              b'{"op":"confirm","nb":"00","cA":"00"}']
    for _ in range(300):
        n = rnd.randrange(0, 200)
        shapes.append(bytes(rnd.randrange(256) for _ in range(n)))
        base = bytearray(b'{"op":"token","nb":"%s","nc":"%s","mac":"%s","name":"x"}'
                         % (hello["nb"].encode(), b"11" * 16, b"22" * 32))
        for _ in range(rnd.randrange(1, 4)):
            base[rnd.randrange(len(base))] = rnd.randrange(256)
        shapes.append(bytes(base))
    for body in shapes:
        nb._skew_clock(FORGET_MS)                         # past any wait it earned
        r = h.handle_http("POST", "/auth", body)
        assert status(r) in (400, 403, 409, 413, 429), (body[:80], r[:120])
    assert nb.web_keys() == []


# -- where a person sees and forgets them -------------------------------------------

def test_settings_lists_the_paired_browsers_and_forgets_one(tmp_path, monkeypatch):
    """Settings -> Paired browsers: each browser by its name and the day it
    was last seen, choosing one forgets it (its sessions end), and the SSH
    host key's fingerprint under them."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "ws" / "carts"))
    h = _host(tmp_path)
    ws.webhost = h
    monkeypatch.setattr(h, "_read_auth", lambda: None)
    page = _paired(h)
    other = _page(h)
    other.name = "Firefox on Linux"
    other.pair_token(nb.web_token())
    monkeypatch.setattr(ssh_service, "fingerprint", lambda ws: "SHA256:" + "A" * 43)
    drv = host_app.ConsoleDriver(ws)
    ws.open_settings()
    sl = ws.settings_layer
    assert sl._paired_words == "2"
    sl.open_page("paired")
    from ui_said import said as saying
    with saying() as got:
        drv.frame(1 / 30.0)
    said = [e[1] for e in got if e[0] == "label"]
    links = [(e[1], e[2]) for e in got if e[0] == "link"]
    assert ("Test on Host", "Seen " + _day_of(nb.web_keys()[0][2])) in links
    assert any(t == "Firefox on Linux" for t, _v in links)
    assert "".join(t for t in said if t.startswith("SHA256:") or t.isalnum()) \
        .startswith("SHA256:"), said
    kid = page.keys[page.board][0]
    import settings_ui
    hosted = sl.pages.pages["paired"]
    hosted.run_action(hosted.actions["forget"], (settings_ui.s.browsers.get(kid),), "test")
    assert [k[0] for k in nb.web_keys()] == [other.keys[other.board][0]]
    sl.back()
    assert sl._paired_words == "1"
    with pytest.raises(Refused):
        page.sign_in()


def _day_of(t):
    from runtime import wallclock
    y, m, d = wallclock.localtime(t)[:3]
    return "%d-%02d-%02d" % (y, m, d)


def test_passwd_lists_and_forgets_paired_browsers_and_shows_the_fingerprint(
        tmp_path, monkeypatch):
    from runtime import sh_roles
    h = _host(tmp_path)
    page = _paired(h)

    class WS:
        webhost = h

    class Door:
        def __init__(self):
            self.ws, self.text, self.errs = WS(), "", []

        def out(self, t):
            self.text += t

        def err(self, name, t):
            self.errs.append((name, t))

    monkeypatch.setattr(ssh_service, "fingerprint", lambda ws: "SHA256:abc")
    monkeypatch.setattr(ssh_service, "is_set", lambda ws: False)
    d = Door()
    assert sh_roles.r_passwd(d, ["-S"]) == 0
    assert "host key SHA256:abc\n" in d.text and "1 browser(s) paired" in d.text
    d = Door()
    assert sh_roles.r_passwd(d, ["-l"]) == 0
    kid = page.keys[page.board][0]
    assert d.text.startswith(kid + "  paired ") and d.text.rstrip().endswith("Test on Host")
    d = Door()
    assert sh_roles.r_passwd(d, ["-r", "00" * 8]) == 1 and d.errs
    assert sh_roles.r_passwd(d, ["-r", kid]) == 0
    assert nb.web_keys() == []


# -- a flood of hellos, the lockout and a paired page, the clock ------------------

def _at(h, src):
    """A transport from address `src`, movable: `send.src = ...`."""
    def send(m, t, b):
        return _from(h, send.src, b, m, t)
    send.src = src
    return send


def _key_after_hello(page, between):
    """A key login whose hello and key are split by `between()`."""
    page.hello()
    between()
    kid, key = page.keys[page.board]
    page._finish(page._request(seal_client.lib().moy_sw_key(kid.encode(), key.encode())))


def test_a_sources_own_hellos_evict_only_its_own_nonces(serving):
    h = serving()
    page = seal_client.Browser(_at(h, "127.0.0.9"))
    page.pair_token(nb.web_token())
    flood = lambda: [_from(h, "127.0.0.2", b'{"op":"hello"}') for _ in range(20)]  # noqa: E731
    _key_after_hello(page, flood)
    assert page.json("GET", "/carts.json")[0] == 200


def test_a_nonce_another_flood_took_answers_409_and_spends_nothing(serving):
    h = serving()
    page = seal_client.Browser(_at(h, "127.0.0.9"))
    page.pair_token(nb.web_token())
    srcs = ["127.0.0.%d" % i for i in range(2, 10)]

    def flood():
        for _ in range(4):
            for s in srcs:
                _from(h, s, b'{"op":"hello"}')
    for _ in range(FREE + 1):
        with pytest.raises(Refused) as e:
            _key_after_hello(page, flood)
        assert (e.value.status, e.value.doc) == (409, {"error": "nonce"})
    page.sign_in()                                       # nothing was counted
    assert page.json("GET", "/carts.json")[0] == 200
    kid = page.keys[page.board][0]
    assert [k[0] for k in nb.web_keys()] == [kid]


def test_a_token_survives_a_nonce_a_flood_took(serving):
    h = serving()
    token = nb.web_token()
    page = seal_client.Browser(_at(h, "127.0.0.9"))
    page.hello()
    for _ in range(4):
        for s in ["127.0.0.%d" % i for i in range(2, 10)]:
            _from(h, s, b'{"op":"hello"}')
    with pytest.raises(Refused) as e:
        page._finish(page._request(seal_client.lib().moy_sw_token(token.encode(),
                                                                  page.name.encode())))
    assert e.value.status == 409
    page.pair_token(token)
    assert len(nb.web_keys()) == 1


def _past_free_all(h, srcs=("127.0.0.2", "127.0.0.3", "127.0.0.4", "127.0.0.5")):
    wrong = 0
    while wrong <= FREE_ALL:
        for src in srcs:
            if wrong <= FREE_ALL:
                assert _guess(h, src).status == 403
                wrong += 1


def test_a_paired_key_signs_in_through_the_lockout_from_a_new_address(serving, tmp_path):
    """The lockout from anywhere holds every source that has not signed in,
    and a source's signed-in mark is RAM's and its address's: a reboot or a
    new DHCP lease loses it. A key the board knows is no password guess."""
    h = serving()
    send = _at(h, "127.0.0.9")
    page = seal_client.Browser(send)
    page.pair_token(nb.web_token())
    _past_free_all(h)
    _wait_ms(_guess(h, "127.0.0.7"))
    send.src = "127.0.0.10"                              # a new lease
    page.sign_in()
    nb.web_auth(None)                                    # a reboot
    nb.web_auth(str(tmp_path / "system"))
    _past_free_all(h)
    page.sign_in()
    stranger = seal_client.Browser(_at(h, "127.0.0.11"))
    stranger.keys = {page.board: ("00" * 8, page.keys[page.board][1])}
    with pytest.raises(Refused) as e:
        stranger.sign_in()
    _wait_ms(e.value)


def test_waiting_an_hour_gives_back_a_few_guesses_not_the_budget(serving):
    """Past the free ones the count from anywhere leaks one wrong guess a
    DECAY_MS: rotating addresses and an hour's wait no longer buy the thirty
    free ones again, only a shorter window. Quiet long enough to leak the
    excess and then FORGET_MS clears it."""
    h = serving()
    srcs = ["127.0.0.%d" % i for i in range(2, 9)]
    _past_free_all(h)
    for k in range(9):
        nb._skew_clock(min(FIRST_MS << k, 300000))
        assert _guess(h, srcs[k % len(srcs)]).status == 403
    nb._skew_clock(FORGET_MS)

    def answered(first):
        n = 0
        for i in range(FREE_ALL + 1):
            if _guess(h, "127.0.%d.%d" % (first, i + 1)).status == 429:
                break
            n += 1
        return n
    assert answered(1) == 1
    nb._skew_clock(10 * DECAY_MS + FORGET_MS)
    assert answered(2) == FREE_ALL + 1


def test_a_console_password_is_eight_characters_or_more(tmp_path, monkeypatch):
    from runtime import sh_roles
    monkeypatch.setattr(ssh_service._docs, "system_store_path",
                        lambda root=None: str(tmp_path / "system" / "settings"))
    (tmp_path / "system").mkdir()

    class Door:
        def __init__(self):
            self.ws, self.errs = _WS(), []

        def out(self, t):
            pass

        def err(self, name, t):
            self.errs.append(t)
    d = Door()
    d.io = _Asks(["1234567", "1234567"])
    for _ in range(2):
        assert sh_roles.r_passwd(d, []) == ssh_service.NOT_RUN     # each question ends the run
    assert sh_roles.r_passwd(d, []) == 1 and "8 characters" in d.errs[0]
    assert not (tmp_path / "system" / "password").exists()
    assert not ssh_service.set_password(d.ws, "short")
    d.io = _Asks(["12345678", "12345678"], asked=2)
    assert sh_roles.r_passwd(d, []) == 0
    assert (tmp_path / "system" / "password").exists()


class _Asks:
    """A terminal session's questions (moy_sh.h's moy_sh_ask): a question
    ends the run and the person types `typed`'s next line to it; each run
    gets the answers typed so far back in order. `asked`: answered already."""

    def __init__(self, typed, asked=0):
        self.typed, self.given, self.at = typed, asked, 0

    def answer(self, about):
        if self.at < self.given:
            self.at += 1
            return self.typed[self.at - 1]
        return None

    def ask(self, prompt, secret=False, about=None):
        assert secret, prompt
        self.given += 1
        self.at = 0


class _WS:
    carts_root = None

    def wifi_hold(self, tag):
        pass

    def wifi_release(self, tag):
        pass


def test_nothing_timed_comes_back_after_two_to_the_32_ms(tmp_path):
    """The sign-in's clock never wraps: a token and a session past their time
    stay past it when a 32-bit millisecond count would read them fresh."""
    h = _host(tmp_path)
    page = _paired(h)
    token = nb.web_token()
    nb._skew_clock(TOKEN_MS + 1)
    with pytest.raises(Refused) as e:
        Ref(h.handle_http).pair_token(token)
    assert e.value.status == 403
    nb._skew_clock(2 ** 32 - TOKEN_MS - 1)
    with pytest.raises(Refused) as e:
        Ref(h.handle_http).pair_token(token)
    assert (e.value.status, e.value.doc) == (403, {"error": "token"})
    with pytest.raises(Refused) as e:
        page.call("GET", "/carts.json")
    assert e.value.status == 401


def test_a_password_change_or_removal_signs_every_browser_out(tmp_path, monkeypatch):
    monkeypatch.setattr(ssh_service._docs, "system_store_path",
                        lambda root=None: str(tmp_path / "system" / "settings"))
    h = _host(tmp_path, password=PASSWORD)
    page = _paired(h)
    assert page.json("GET", "/carts.json")[0] == 200
    assert ssh_service.set_password(_WS(), "another password")
    with pytest.raises(Refused) as e:
        page.call("GET", "/carts.json")
    assert e.value.status == 401
    page.sign_in()                                       # its key is kept
    assert page.json("GET", "/carts.json")[0] == 200
    assert ssh_service.set_password(_WS(), None)
    with pytest.raises(Refused) as e:
        page.call("GET", "/carts.json")
    assert e.value.status == 401
    page.sign_in()


def test_every_stamp_is_unix_seconds(tmp_path):
    """A paired browser's times and a synced file's journal entry are Unix
    seconds on every tier, the console's wallclock's own (moy_net.h,
    moy_net_time: a board's system clock counts from 2000 and takes its
    epoch back there, once); nothing else in moy_net reads the clock or
    shifts it."""
    import time
    h = _host(tmp_path)
    _paired(h)
    (_kid, created, seen, _name), = nb.web_keys()
    assert abs(created - time.time()) < 5 and seen == created
    from runtime import moy_journal, wallclock
    assert moy_journal._EPOCH == wallclock._EPOCH
    hdr = (ROOT / "native" / "moy_net" / "moy_net.h").read_text()
    assert "#ifdef MOY_ON_BOARD\n#define MOY_NET_CLOCK_EPOCH 946684800" in hdr
    assert "return (int64_t)time(NULL) + MOY_NET_CLOCK_EPOCH;" in hdr
    for name in ("moy_webauth.c", "moy_webhost.c", "modmoy_net.c"):
        src = (ROOT / "native" / "moy_net" / name).read_text()
        for word in ("time(NULL)", "mp_hal_time_ns", "VM_EPOCH", "epoch"):
            assert word not in src, (name, word)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_pages_sign_in_passes_its_own_suite():
    """worker.js's end (firmware/web_runner/signin_test.mjs): a lost nonce asked
    for again, a key forgotten only when the board does not know it, a token
    kept until judged, and no page with a key or a session ever in the clear."""
    p = subprocess.run(["node", "signin_test.mjs"], cwd=ROOT / "firmware" / "web_runner",
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr
