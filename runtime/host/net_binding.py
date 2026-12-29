# Map (grep -n a name to jump there):
#   build            the C built for the host (the one library)
#   encode_batch     a sync batch's wire JSON (and decode_batch, sync_batch)
#   sync_apply       one batch's ops applied into a store
#   web_start        the webhost: started, polled, its parked request answered
#   wc_on            the web-console switch
#   web_auth         the sign-in's folder, its token and its paired browsers
#   web_handle       the router without a socket, and its sealed VM answer
#   ota_check        the updater
#   http_open        the streaming client
"""The links' wire half (native/moy_net) on CPython, by ctypes: the module
`moy_net` as the boards and the browser import it, name for name, over the
same C built for the host.

  wifi_password    the password a connect uses: the one given, else the stored
  wifi_remember    whether a connect's credentials are written to the store
  parse_request    a raw HTTP request -> (method, target, length, header end)
  query_param      one parameter of a request target's query string
  http_response    a complete HTTP/1.1 response, Connection: close
  encode_batch     a sync batch's wire JSON
  decode_batch     a sync batch's fields off the wire, or None when malformed
  sync_batch       a POST /sync body -> (root id, ops JSON), or None
  sync_apply       one batch's ops applied into a store (native/moy_store's C)
  web_*            the webhost: start, stop, poll, state, the parked request,
                   the router without a socket (web_handle), the pull and the
                   sign-in's state (web_auth, web_keys, web_key_drop,
                   web_signout)
  ota_*            the updater (moy_ota.h): the manifest's check, the
                   download into the slot or the C6, the copied image's
                   install, the keys and the signature
  http_*           the streaming client Get Carts and the updater fetch through
  clock_*          the wall clock's state and the NTP server it asks

The module is not registered as `moy_net` on the host (faces.py): host
code that tells a board by `import moy_net` stays on its host path, and a test
that drives the board half puts it in `sys.modules` itself. What it adds to
the C is what ctypes cannot do by itself: JSON text for a batch's ops (the
boards' module prints them with the port's own printer) and Python values from
the spans the C returns. The rules each function keeps are moy_net.h's.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import threading

from . import host_native, native_build
from .moy_net_face import *  # noqa: F401,F403
from .moy_net_face import PW_ITER
from .moy_net_face import (
    moy_http_req_t as _Req, moy_sync_batch_t as _Batch,
    moy_sync_env_t as _Env, moy_sync_result_t as _Result, moy_sync_store_t as _Store,
    moy_wc_state_t as _WcState, moy_web_cfg_t as _WebCfg)

_NET = os.path.join(native_build.ROOT, "native", "moy_net")
_SPINE = os.path.join(native_build.ROOT, "native", "moy_spine")
_STORE = os.path.join(native_build.ROOT, "native", "moy_store")
_WEB = os.path.join(native_build.ROOT, "native", "moy_web")
_SHIM = os.path.join(_NET, "moy_net_host.c")
_SOURCES = ("moy_net.h", "moy_rxref.h", "moy_http.c", "moy_net_port.c","moy_sync.c", "moy_sync_apply.c",
            "moy_webhost.c", "moy_live.h", "moy_ws.h", "moy_seal.h", "moy_webauth.h", "moy_webauth.c", "moy_seal_web.c",
            "moy_ota.h", "moy_ota.c", "moy_sha256.h", "moy_sha256.c", "moy_webconsole.c", "moy_gpio.c", "moy_dns.c", "moy_json.h", "moy_json.c", "moy_vol.h",
            "moy_vol.c", "moy_fs.h", "moy_fs.c", "moy_arena.h",
            "moy_journal.h", "moy_journal.c", "moy_removed.h", "moy_removed.c", "moy_gone.h", "moy_gone.c", "moy_shelf.h", "moy_core.h",
            "moy_store_host.c",
            "moy_web_blob.h", "moy_page.h", "moy_page.c")
_LIB = [None]

_P = ctypes.c_char_p
_Z = ctypes.c_size_t
_I = ctypes.c_int
_PP = ctypes.POINTER(ctypes.c_char_p)
_PZ = ctypes.POINTER(ctypes.c_size_t)


_SIGS = (
    ("moy_http_parse", [ctypes.c_void_p, _Z, ctypes.POINTER(_Req)], _I),
    ("moy_http_query", [ctypes.c_void_p, _Z, _P, _Z,
                        ctypes.POINTER(ctypes.c_void_p), _PZ], _I),
    ("moy_http_head", [ctypes.c_void_p, _Z, _I, _P, _Z], _Z),
    ("moy_sync_decode", [ctypes.c_void_p, _Z, ctypes.POINTER(_Env)], _I),
    ("moy_sync_encode", [ctypes.c_void_p, _Z, _P, _Z, _P, _Z, _P, _Z], _Z),
    ("moy_sync_batch", [ctypes.c_void_p, _Z, ctypes.POINTER(_Batch)], _I),
    ("moy_sync_apply", [ctypes.POINTER(_Store), _I, ctypes.c_void_p,
                        ctypes.c_void_p, ctypes.POINTER(_Result)], None),
    ("moy_web_start", [ctypes.POINTER(_WebCfg)], _I),
    ("moy_web_stop", [_P], None),
    ("moy_web_auth", [_P], _I),
    ("moy_web_signout", [], _I),
    ("moy_web_board_id", [ctypes.c_void_p], None),
    ("moy_web_token", [ctypes.c_void_p], None),
    ("moy_web_claim", [ctypes.c_void_p], None),
    ("moy_web_claim_new", [ctypes.c_void_p], None),
    ("moy_web_keys", [ctypes.c_void_p, _Z], _Z),
    ("moy_web_key_drop", [_P], _I),
    ("moy_seal_pw_record", [_P, _Z, _P, _Z, ctypes.c_uint32, ctypes.c_char_p, _Z], _I),
    ("moy_seal_pw_check", [_P, _Z, _P, _Z], _I),
    ("moy_seal_pw_derive", [_P, _Z, _P, _Z, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_char_p],
     _I),
    ("moy_seal_spake_prover", [ctypes.c_void_p, _P, _P, _P], _I),
    ("moy_seal_spake_verifier", [ctypes.c_void_p, _P, _P, _P], _I),
    ("moy_seal_spake_keys", [ctypes.c_void_p, _P, _Z, _P, _Z, _P, _Z, _P, ctypes.c_char_p,
                             ctypes.c_char_p, ctypes.c_char_p], _I),
    ("moy_web_events", [], ctypes.c_uint32),
    ("moy_web_shelf", [ctypes.c_void_p], _Z),
    ("moy_web_opens", [ctypes.c_void_p, _Z], _Z),
    ("moy_web_take", [ctypes.POINTER(ctypes.c_void_p), _PZ,
                      ctypes.POINTER(ctypes.c_void_p), _PZ,
                      ctypes.POINTER(ctypes.c_void_p), _PZ], _I),
    ("moy_web_live_asked", [], _I),
    ("moy_web_answer", [ctypes.c_void_p, _Z], None),
    ("moy_web_handle", [_P, _Z, _P, _Z, ctypes.c_void_p, _Z,
                        ctypes.POINTER(ctypes.c_void_p), _PZ], _I),
    ("moy_web_handle_answer", [ctypes.c_void_p, _Z, ctypes.POINTER(ctypes.c_void_p), _PZ], _I),
    ("moy_web_pack", [_P, _P, _I, ctypes.POINTER(ctypes.c_void_p), _PZ], _I),
    ("moy_web_stamp_text", [], _P),
    ("moy_net_free", [ctypes.c_void_p], None),
    ("moy_net_host_stamp", [_P], None),
    ("moy_net_host_serve_prefs", [_P], None),
    ("moy_page_name", [ctypes.c_void_p, ctypes.c_void_p], None),
    ("moy_net_host_loader", [ctypes.c_char_p, _Z, _I], _I),
    ("moy_page_forget", [], None),
    ("moy_net_host_use_stored", [_Z, _Z], _I),
    ("moy_net_host_remember", [_I, _P, _Z, _P, _Z], _I),
    ("moy_net_host_say_due", [ctypes.c_uint32, ctypes.c_uint32], _I),
    ("moy_net_host_lost_line", [ctypes.c_char_p, _Z, ctypes.c_uint32, _I, _I], _I),
    ("moy_net_host_scan_count", [_I, _I], _I),
    ("moy_net_host_scan_errno", [_I], _I),
    ("moy_ota_keys", [], _I),
    ("moy_ota_key_hex", [_P, _Z, ctypes.c_void_p], _I),
    ("moy_ota_key", [_I], ctypes.c_void_p),
    ("moy_ota_verify", [ctypes.c_void_p, _Z, _P, _Z, ctypes.c_void_p, _I], _I),
    ("moy_ota_verify_digest", [ctypes.c_void_p, _P, _Z, ctypes.c_void_p, _I], _I),
    ("moy_ota_signed_tail", [_P, _Z, ctypes.c_void_p, _I], _I),
    ("moy_ota_admit_module", [_P, _Z, _P, _P, _I, ctypes.c_void_p, _I,
                              ctypes.POINTER(_Z)], _P),
    ("moy_ota_canonical", [_P, _Z, ctypes.c_void_p, _Z], _Z),
    ("moy_ota_canonical_c6", [_P, _Z, ctypes.c_void_p, _Z], _Z),
    ("moy_ota_canonical_installer", [_P, _Z, ctypes.c_void_p, _Z], _Z),
    ("moy_ota_judge", [_P, _Z, _P, _I, ctypes.c_void_p, _I,
                       ctypes.c_void_p, _Z], _I),
    ("moy_ota_layout", [ctypes.c_void_p], _I),
    ("moy_ota_judge_c6", [_P, _Z, _I, ctypes.c_void_p, _I, ctypes.c_void_p, _Z],
     _I),
    ("moy_ota_judge_installer", [_P, _Z, _I, ctypes.c_void_p, _I, ctypes.c_void_p, _Z],
     _I),
    ("moy_ota_check", [_P, _P, _I, ctypes.POINTER(ctypes.c_void_p), _PZ], _I),
    ("moy_ota_trust", [ctypes.c_void_p, _I], None),
    ("moy_ota_layout_of", [_P, _Z, _I, ctypes.c_void_p], _I),
    ("moy_ota_error", [], _P),
    ("moy_ota_dl_begin", [_P, ctypes.c_uint32, _P, _I], _I),
    ("moy_ota_dl_file", [_P, ctypes.c_uint32, _P, _P], _I),
    ("moy_ota_dl_installer", [_P, ctypes.c_uint32, _P, _P], _I),
    ("moy_installer_current", [ctypes.c_uint32, _P], _I),
    ("moy_installer_speaks", [], _I),
    ("moy_installer_speaks_of", [_P], _I),
    ("moy_installer_boot", [ctypes.c_char_p, _Z], _I),
    ("moy_installer_forget", [], None),
    ("moy_ota_dl_step", [ctypes.c_uint32], _I),
    ("moy_ota_dl_finish", [], _I),
    ("moy_ota_cancel", [], None),
    ("moy_ota_slot_begin", [ctypes.c_uint32], _I),
    ("moy_ota_slot_write", [ctypes.c_void_p, _Z], _I),
    ("moy_ota_slot_close", [], _I),
    ("moy_ota_activate", [ctypes.c_void_p, _Z], _I),
    ("moy_ota_c6_commit", [], _I),
    ("moy_httpc_open", [_P, _P, ctypes.POINTER(_I),
                        ctypes.POINTER(ctypes.c_uint32)], _I),
    ("moy_httpc_open_range", [_P, _P, ctypes.c_uint32, ctypes.c_uint32,
                              ctypes.POINTER(_I), ctypes.POINTER(ctypes.c_uint32)], _I),
    ("moy_httpc_read", [_I, ctypes.c_void_p, _Z], _I),
    ("moy_httpc_close", [_I], None),
    ("moy_httpc_head_room", [_I], _Z),
    ("moy_httpc_pool_count", [], ctypes.c_uint32),
    ("moy_httpc_pool_flush", [], None),
    ("moy_httpc_pool_reap", [], None),
    ("moy_net_vm_stop", [], None),
    ("moy_wc_on", [ctypes.c_void_p, ctypes.c_uint32], _I),
    ("moy_dns_reply", [ctypes.c_void_p, _Z, ctypes.c_uint32, ctypes.c_void_p, _Z], _Z),
    ("moy_dns_start", [ctypes.c_uint32, ctypes.c_uint16], _I),
    ("moy_dns_port", [], ctypes.c_uint16),
    ("moy_dns_poll", [], _I),
    ("moy_dns_stop", [], None),
    ("moy_wc_off", [_P], None),
    ("moy_wc_poll", [], _I),
    ("moy_wc_state", [ctypes.c_void_p], None),
    ("moy_wc_url", [ctypes.c_void_p, _Z, _I], _Z),
    ("moy_c6_version", [], _I),
    ("moy_clock_state", [ctypes.POINTER(ctypes.c_int64)], _I),
    ("moy_clock_server", [_P], _I),
    ("moy_clock_cert_time", [ctypes.c_int64, ctypes.c_int64, ctypes.c_int64], ctypes.c_int64),
    ("moy_clock_future_counts", [ctypes.c_int64, ctypes.c_int64, ctypes.c_int64], _I),
    ("moy_clock_build_day", [], ctypes.c_int64),
    ("moy_clock_civil", [_I, _I, _I, _I, _I, _I], ctypes.c_int64),
)


# This module's share of the host's one library (runtime/host/host_native.py).
PART = native_build.Part("net", _SOURCES, (_NET, _SPINE, _STORE, _WEB), shim=_SHIM)


def build(verbose=False):
    return host_native.build(verbose)


def _lib():
    if _LIB[0] is None:
        path = build()
        if path is None:
            raise ImportError("moy_net: no C compiler for the host build")
        _LIB[0] = native_build.load_cdll(path, _SIGS)
    return _LIB[0]


def _bytes(x):
    return x.encode("utf-8") if isinstance(x, str) else bytes(x)


def _text(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


# -- WiFi ---------------------------------------------------------------------

def clock_state():
    """The wall clock's state (moy_net.h's MOY_CLOCK_*): the host's own clock,
    synced."""
    return _lib().moy_clock_state(None)


def clock_server(name):
    """The NTP server the next sync asks (None: the default); ValueError for
    a name past the C's bound."""
    if _lib().moy_clock_server(None if name is None else _bytes(name)) != 0:
        raise ValueError("server name")


def wifi_password(password, stored):
    """The password a connect to a network uses: the stored one when the one
    given is empty."""
    use = _lib().moy_net_host_use_stored(len(password or ""), len(stored or ""))
    return stored if use else password


def wifi_remember(ok, password, stored):
    """Whether a connect's credentials are written to the store."""
    p = _bytes(password or "")
    s = None if stored is None else _bytes(stored)
    return bool(_lib().moy_net_host_remember(1 if ok else 0, p, len(p), s,
                                         0 if s is None else len(s)))


# -- HTTP -----------------------------------------------------------------------

def parse_request(raw):
    """(method, target, content_length, header_end) of a raw request (bytes or
    str); header_end is a byte offset, -1 while the head is incomplete, and a
    malformed head is (None, None, 0, -1)."""
    raw = _bytes(raw)
    buf = ctypes.create_string_buffer(raw, len(raw))
    r = _Req()
    if _lib().moy_http_parse(buf, len(raw), ctypes.byref(r)) != 0:
        return (None, None, 0, -1)
    base = ctypes.addressof(buf)
    method = raw[r.method - base:r.method - base + r.method_n]
    target = raw[r.target - base:r.target - base + r.target_n]
    return (_text(method), _text(target), r.clen, r.head_end)


def query_param(target, name):
    """The value of `name` in a request target's query string, or ""."""
    if not target:
        return ""
    t = _bytes(target)
    n = _bytes(name)
    buf = ctypes.create_string_buffer(t, len(t))
    v = ctypes.c_void_p()
    vn = ctypes.c_size_t()
    _lib().moy_http_query(buf, len(t), n, len(n), ctypes.byref(v),
                          ctypes.byref(vn))
    if not vn.value:
        return ""
    off = v.value - ctypes.addressof(buf)
    return t[off:off + vn.value].decode("utf-8")


def http_response(status, body, content_type="application/json"):
    """A complete HTTP/1.1 response (bytes), Connection: close."""
    body = _bytes(body)
    ct = content_type.encode("utf-8")
    d = _lib()
    need = d.moy_http_head(None, 0, status, ct, len(body))
    out = ctypes.create_string_buffer(need + 1)
    d.moy_http_head(out, need + 1, status, ct, len(body))
    return out.raw[:need] + body


# -- the sync batch -------------------------------------------------------------

def encode_batch(v, root_id, ops):
    """A batch's wire JSON: version `v`, its root named only when `root_id` is
    not None, and its ops."""
    fields = [json.dumps(v).encode()]
    fields.append(None if root_id is None else json.dumps(root_id).encode())
    fields.append(json.dumps(ops).encode())
    args = []
    for f in fields:
        args += [f, 0 if f is None else len(f)]
    d = _lib()
    need = d.moy_sync_encode(None, 0, *args)
    out = ctypes.create_string_buffer(need + 1)
    d.moy_sync_encode(out, need, *args)
    return out.raw[:need].decode("utf-8")


def decode_batch(body):
    """(v, root, ops) off the wire, or None when the body is not UTF-8,
    not JSON or not an object."""
    raw = _bytes(body)
    buf = ctypes.create_string_buffer(raw, len(raw))
    e = _Env()
    if _lib().moy_sync_decode(buf, len(raw), ctypes.byref(e)) != 0:
        return None
    base = ctypes.addressof(buf)

    def field(a, b):
        if not a:
            return None
        return json.loads(raw[a - base:b - base].decode("utf-8"))
    return (field(e.v, e.v_end), field(e.root, e.root_end),
            field(e.ops, e.ops_end))


# moy_net.h's MOY_SYNC_CARTS / _FILES / _SYSTEM, by value.
_ROOT_NAMES = ("carts", "files", "system", "apps")


def sync_batch(body):
    """(root id, ops JSON text) of a POST /sync body, or None when the
    batch is malformed or speaks for a root this build does not serve."""
    raw = _bytes(body)
    buf = ctypes.create_string_buffer(raw, len(raw))
    b = _Batch()
    if _lib().moy_sync_batch(buf, len(raw), ctypes.byref(b)) != 0:
        return None
    base = ctypes.addressof(buf)
    ops = raw[b.ops - base:b.ops_end - base].decode("utf-8")
    return (_ROOT_NAMES[b.root], ops)


def _names(names):
    if names is None:
        return None
    return b"".join(_bytes(n) + b"\0" for n in names) + b"\0"


def sync_apply(carts, files, kinds, root_id, ops, journal, apps=None):
    """(applied, [(index, reason)], shelf, refused) of the ops JSON text `ops`
    applied into `root_id` of the store whose roots are `carts`, `files` and
    `apps`."""
    raw = _bytes(ops)
    buf = ctypes.create_string_buffer(raw, len(raw))
    if not raw.strip().startswith(b"["):
        raise ValueError("ops")
    import time
    st = _Store(_bytes(carts), None if files is None else _bytes(files),
                _names(kinds), 1 if journal else 0, int(time.time()),
                None, 0, None if apps is None else _bytes(apps))
    r = _Result()
    base = ctypes.addressof(buf)
    lead = len(raw) - len(raw.lstrip())
    end = len(raw.rstrip())
    root = _ROOT_NAMES.index(root_id) if root_id in _ROOT_NAMES else 2
    _lib().moy_sync_apply(ctypes.byref(st), root,
                          base + lead, base + end, ctypes.byref(r))
    errs = [(r.err[i].index, r.err[i].why.decode("utf-8"))
            for i in range(r.nerr)]
    return (r.applied, errs, bool(r.shelf), r.refused)


def web_start(port, carts, files, kinds, system, defer, apps=None):
    """Bind and serve; OSError on a bind failure. `system` None: the open host."""
    cfg = _WebCfg(port, _bytes(carts), None if files is None else _bytes(files),
                  _names(kinds), None if not system else _bytes(system),
                  _names(defer), None if apps is None else _bytes(apps))
    rc = _lib().moy_web_start(ctypes.byref(cfg))
    if rc:
        raise OSError(rc, os.strerror(rc))


def _ip_of(ip):
    try:
        parts = [int(p) for p in ip.split(".")]
    except (AttributeError, ValueError):
        return 0
    if len(parts) != 4 or any(p < 0 or p > 255 for p in parts):
        return 0
    return parts[0] | parts[1] << 8 | parts[2] << 16 | parts[3] << 24


def wc_on(port, carts, files, kinds, system, defer, ip, apps=None):
    """The web-console switch on: never waits; OSError for a refused
    configuration."""
    cfg = _WebCfg(port, _bytes(carts), None if files is None else _bytes(files),
                  _names(kinds), None if not system else _bytes(system),
                  _names(defer), None if apps is None else _bytes(apps))
    rc = _lib().moy_wc_on(ctypes.byref(cfg), _ip_of(ip))
    if rc:
        raise OSError(rc, os.strerror(rc))


def wc_state():
    """(state, dialled, port, ip or None, err)"""
    st = _WcState()
    _lib().moy_wc_state(ctypes.byref(st))
    ip = None
    if st.ip:
        ip = "%d.%d.%d.%d" % (st.ip & 255, (st.ip >> 8) & 255,
                              (st.ip >> 16) & 255, st.ip >> 24)
    return (st.state, bool(st.dialled), st.port, ip, st.err)


def wc_phase(port):
    """The switch's state when it is on `port`, else 0."""
    st = _WcState()
    _lib().moy_wc_state(ctypes.byref(st))
    return st.state if st.port == port else 0


def dns_reply(query, ip):
    """The portal's answer to one query datagram, or None to drop it."""
    q = bytes(query)
    out = ctypes.create_string_buffer(600)
    n = _lib().moy_dns_reply(q, len(q), _ip_of(ip) if ip else 0, out, 600)
    return out.raw[:n] if n else None


def dns_start(ip, port):
    return 0 <= port <= 65535 and _lib().moy_dns_start(_ip_of(ip), port) == 0


def wc_url(paired):
    out = ctypes.create_string_buffer(160)
    n = _lib().moy_wc_url(out, 160, 1 if paired else 0)
    return out.raw[:min(n, 159)].decode("utf-8")


def web_auth(system):
    """The sign-in over the system folder (serving or not): the board's id,
    "" with no folder."""
    rc = _lib().moy_web_auth(None if not system else _bytes(system))
    if rc != 0:
        raise OSError(rc, os.strerror(rc))
    out = ctypes.create_string_buffer(33)
    _lib().moy_web_board_id(out)
    return out.value.decode()


def web_claim(fresh=False):
    """The board's claim (32 hex digits), made at the first ask while the
    board has no password; "" once it has one, or with the sign-in off.
    `fresh`: a new one, which may replace a password (the cable's)."""
    out = ctypes.create_string_buffer(33)
    (_lib().moy_web_claim_new if fresh else _lib().moy_web_claim)(out)
    return out.value.decode()


def web_token():
    """A fresh QR token (32 hex digits; "" with the sign-in off). The host's
    alone: a board's comes inside wc_url(True)."""
    out = ctypes.create_string_buffer(33)
    _lib().moy_web_token(out)
    return out.value.decode()


def web_keys():
    """[(kid, created, seen, name)]: the paired browsers; None while unread."""
    out = ctypes.create_string_buffer(2048)
    n = _lib().moy_web_keys(out, 2048)
    if n == ctypes.c_size_t(-1).value:
        return None
    rows = []
    for line in out.raw[:n].decode("utf-8", "replace").splitlines():
        parts = line.split(" ", 3)
        if len(parts) >= 3:
            rows.append((parts[0], int(parts[1]), int(parts[2]),
                         parts[3] if len(parts) > 3 else ""))
    return rows


def pw_hash(password, salt):
    """The console password's record, `$moy2$ITER$SALT$W0$L`
    (moy_seal_pw_record, moy_seal.h's THE PASSWORD)."""
    p, s = _bytes(password), _bytes(salt)
    out = ctypes.create_string_buffer(256)
    n = _lib().moy_seal_pw_record(p, len(p), s, len(s), PW_ITER, out, len(out))
    if n < 0:
        raise ValueError("salt")
    return _text(out.raw[:n])


def pw_check(password, record):
    """Whether `password` is the one `record` was made from (moy_seal_pw_check)."""
    p, r = _bytes(password), _bytes(record)
    return bool(_lib().moy_seal_pw_check(p, len(p), r, len(r)))


_SHELF_BYTES = 256


def web_shelf():
    """The cart folders the batches since the last call changed on the shelf
    (moy_net.h's `shelf` list, a tuple); cleared."""
    buf = ctypes.create_string_buffer(_SHELF_BYTES)
    n = _lib().moy_web_shelf(buf)
    return tuple(x.decode("utf-8") for x in buf.raw[:n].split(b"\0") if x)


def web_forget():
    """What the kernel's webhost has for a host that reads no more: its
    pending events, and the cart folders beside MOY_WEB_EV_SHELF. An event
    taken without its names leaves them for the next host's."""
    web_events()
    web_shelf()


def web_opens():
    """The paths the page holds open (moy_net.h, THE TWO WRITERS)."""
    cap = 8 * 128 + 1
    buf = ctypes.create_string_buffer(cap)
    n = _lib().moy_web_opens(buf, cap)
    return tuple(x.decode("utf-8") for x in buf.raw[:n].split(b"\0") if x)


def web_take():
    """(method, target, body bytes) of the parked request, or None."""
    p = [ctypes.c_void_p() for _ in range(3)]
    n = [ctypes.c_size_t() for _ in range(3)]
    if not _lib().moy_web_take(ctypes.byref(p[0]), ctypes.byref(n[0]),
                               ctypes.byref(p[1]), ctypes.byref(n[1]),
                               ctypes.byref(p[2]), ctypes.byref(n[2])):
        return None
    got = [ctypes.string_at(p[i].value, n[i].value) if n[i].value else b""
           for i in range(3)]
    return (_text(got[0]), _text(got[1]), got[2])


def web_live_asked():
    """Whether the request taken is the live socket's page's."""
    return bool(_lib().moy_web_live_asked())


def _taken(out, n):
    d = _lib()
    try:
        return ctypes.string_at(out.value, n.value) if n.value else b""
    finally:
        d.moy_net_free(out)


# The webhost's C keeps ONE state, its request, chunk and read scratch among
# it, because a board serves one connection at a time. A threaded host server
# (serve.py's board twin) calls in from several threads at once, and ctypes
# drops the GIL for the call: two pulls packed together read files into the
# same scratch, and each answers with the other's bytes or crashes the process.
# The calls that work in that scratch take this lock.
_WEB = threading.Lock()


def web_handle(method, target, body):
    """(response, None) when the C answered the request, else (None, its
    body opened): a request the VM answers, whose response goes through
    web_handle_answer."""
    m, t = _bytes(method), _bytes(target)
    raw = _bytes(body or b"")
    b = ctypes.create_string_buffer(raw, len(raw) + 1)    # opened in place
    out = ctypes.c_void_p()
    n = ctypes.c_size_t()
    with _WEB:
        done = _lib().moy_web_handle(m, len(m), t, len(t), b, len(raw),
                                     ctypes.byref(out), ctypes.byref(n))
    if done:
        return _taken(out, n), None
    plain = b.raw[:n.value]
    _taken(out, ctypes.c_size_t(0))
    return None, plain


def web_handle_answer(resp):
    """The VM's response to web_handle's parked request, sealed as the
    request was."""
    raw = _bytes(resp)
    out = ctypes.c_void_p()
    n = ctypes.c_size_t()
    with _WEB:
        rc = _lib().moy_web_handle_answer(raw, len(raw), ctypes.byref(out),
                                          ctypes.byref(n))
    got = _taken(out, n)
    if rc:
        raise OSError(rc, os.strerror(rc))
    return got


def web_pack(root, kinds, binary=False):
    """The store under `root` as the pull's JSON text, every file as bytes
    where `binary`."""
    out = ctypes.c_void_p()
    n = ctypes.c_size_t()
    with _WEB:
        rc = _lib().moy_web_pack(_bytes(root), _names(kinds), 1 if binary else 0,
                                 ctypes.byref(out), ctypes.byref(n))
    raw = _taken(out, n)
    if rc:
        raise OSError(rc, os.strerror(rc))
    return raw.decode("utf-8")


# -- the updater and its client (moy_ota.h) -------------------------------------

_KEY_BYTES = 256


def ota_keys():
    """The moduli this image trusts, big-endian bytes each."""
    d = _lib()
    return tuple(ctypes.string_at(d.moy_ota_key(i), _KEY_BYTES)
                 for i in range(d.moy_ota_keys()))


def _keys_arg(keys):
    """`keys` as (modulus_hex, exponent) pairs -> the C's key array and its
    count, an entry that is not a usable key skipped; (None, -1) for the baked
    ones."""
    if keys is None:
        return None, -1
    arr = (ctypes.c_uint8 * (_KEY_BYTES * max(1, len(keys))))()
    n = 0
    for k in keys:
        h = k[0] if isinstance(k, tuple) and k else None
        if not isinstance(h, str):
            continue
        hb = h.encode()
        if _lib().moy_ota_key_hex(hb, len(hb), ctypes.addressof(arr) + n * _KEY_BYTES) == 0:
            n += 1
    return arr, n


def _with_keys(keys, fn):
    arr, n = _keys_arg(keys)
    if n == 0:
        return None
    return fn(arr if n > 0 else None, max(n, 0))


def ota_verify(payload, sig, keys=None):
    """Whether `sig` (hex) signs `payload` under a baked key (or `keys`)."""
    if not sig or not isinstance(sig, str):
        return False
    p, s = _bytes(payload), _bytes(sig)
    got = _with_keys(keys, lambda arr, n: _lib().moy_ota_verify(
        p, len(p), s, len(s), arr, n))
    return bool(got)


def ota_verify_digest(digest, sig, keys=None):
    """Whether `sig` (hex) signs the payload whose SHA-256 is `digest`."""
    if not sig or not isinstance(sig, str) or len(digest) != 32:
        return False
    d, s = _bytes(digest), _bytes(sig)
    got = _with_keys(keys, lambda arr, n: _lib().moy_ota_verify_digest(
        d, s, len(s), arr, n))
    return bool(got)


def ota_signed_tail(tail, keys=None):
    """Whether a module file whose last bytes are `tail` ends in a trailer a
    baked key (or `keys`) made: moy_ota_signed_tail."""
    t = _bytes(tail)
    return bool(_with_keys(keys, lambda arr, n: _lib().moy_ota_signed_tail(t, len(t), arr, n)))


def ota_admit_module(data, scheme, chip, consented, keys=None):
    """moy_ota_admit_module, every tier's admission of a compiled module
    file: (None, the module's length without its trailer) when it may load,
    else (the refusal, that length). `keys` as (modulus_hex, exponent) pairs,
    None for the baked ones."""
    arr, n = _keys_arg(keys)
    b = _bytes(data)
    got = ctypes.c_size_t(0)
    why = _lib().moy_ota_admit_module(b, len(b), _bytes(scheme), _bytes(chip),
                                      1 if consented else 0, arr, max(n, 0), ctypes.byref(got))
    return (None if why is None else why.decode()), got.value


def _canon(fn, manifest_text):
    t = _bytes(manifest_text)
    need = fn(t, len(t), None, 0)
    if need == ctypes.c_size_t(-1).value:
        return None
    out = ctypes.create_string_buffer(need + 1)
    fn(t, len(t), out, need)
    return out.raw[:need]


def ota_canonical(manifest_text):
    return _canon(_lib().moy_ota_canonical, manifest_text)


def ota_canonical_c6(manifest_text):
    return _canon(_lib().moy_ota_canonical_c6, manifest_text)


def ota_canonical_installer(manifest_text):
    return _canon(_lib().moy_ota_canonical_installer, manifest_text)


def ota_judge(text, board, require_sig, keys=None):
    """None when the manifest passes, else the reason it is refused."""
    t = _bytes(text)
    why = ctypes.create_string_buffer(48)
    rc = _with_keys(keys, lambda arr, n: _lib().moy_ota_judge(
        t, len(t), None if board is None else _bytes(board),
        1 if require_sig else 0, arr, n, why, 48))
    if rc is None:
        return "no usable key"
    return None if rc == 0 else why.value.decode("utf-8")


def ota_layout():
    """The table's id (`moy_table_host`), None with none written."""
    out = ctypes.create_string_buffer(65)
    return out.value.decode() if _lib().moy_ota_layout(out) == 0 else None


def ota_judge_c6(text, require_sig, keys=None):
    t = _bytes(text)
    why = ctypes.create_string_buffer(48)
    rc = _with_keys(keys, lambda arr, n: _lib().moy_ota_judge_c6(
        t, len(t), 1 if require_sig else 0, arr, n, why, 48))
    if rc is None:
        return "no usable key"
    return None if rc == 0 else why.value.decode("utf-8")


def ota_judge_installer(text, require_sig, keys=None):
    t = _bytes(text)
    why = ctypes.create_string_buffer(48)
    rc = _with_keys(keys, lambda arr, n: _lib().moy_ota_judge_installer(
        t, len(t), 1 if require_sig else 0, arr, n, why, 48))
    if rc is None:
        return "no usable key"
    return None if rc == 0 else why.value.decode("utf-8")


def _ota_err():
    return _lib().moy_ota_error().decode("utf-8")


def ota_check(url, board, require_sig):
    """(0, manifest text) | (1, None) when the channel has nothing | (-1, why),
    or (2, text) / (3, text) for an image that installs by cable (the board
    has no OTA slot / the image needs another partition table)"""
    out = ctypes.c_void_p()
    n = ctypes.c_size_t()
    rc = _lib().moy_ota_check(_bytes(url), _bytes(board), 1 if require_sig else 0,
                              ctypes.byref(out), ctypes.byref(n))
    if rc in (0, 2, 3):
        return (rc, _taken(out, n).decode("utf-8"))
    return (rc, _ota_err() if rc < 0 else None)


def _layout_of(table, area=False):
    """moy_ota_layout_of: a partition table's layout id, with a code area or
    without, or None."""
    t = _bytes(table)
    out = ctypes.create_string_buffer(17)
    if _lib().moy_ota_layout_of(t, len(t), 1 if area else 0, out) != 0:
        return None
    return out.value.decode("ascii")


def ota_dl_begin(url, size, sha256, sink):
    if _lib().moy_ota_dl_begin(_bytes(url), int(size), _bytes(sha256 or ""),
                               int(sink)) != 0:
        raise ValueError(_ota_err())


def ota_dl_file(url, size, sha256, path):
    if _lib().moy_ota_dl_file(_bytes(url), int(size), _bytes(sha256 or ""),
                              _bytes(path)) != 0:
        raise ValueError(_ota_err())


def ota_dl_installer(url, size, sha256, speaks):
    if _lib().moy_ota_dl_installer(_bytes(url), int(size), _bytes(sha256 or ""),
                                   _bytes(speaks)) != 0:
        raise ValueError(_ota_err())


def ota_installer_current(size, sha256):
    return bool(_lib().moy_installer_current(int(size), _bytes(sha256 or "")))


def ota_installer():
    return _lib().moy_installer_speaks()


def ota_installer_boot(manifest):
    data = None if manifest is None else _bytes(manifest)
    rc = _lib().moy_installer_boot(data, len(data) if data else 0)
    if rc != 0:
        raise OSError(-rc, "installer")


def ota_installer_forget():
    _lib().moy_installer_forget()


def _installer(speaks):
    """The host's installer: what it reads (MOY_INSTALLER_*), 0 for none; and
    the request it holds, None for none."""
    d = _lib()
    ctypes.c_int.in_dll(d, "moy_installer_host").value = speaks
    n = ctypes.c_int.in_dll(d, "moy_installer_host_n").value
    if n < 0:
        return None
    return ctypes.string_at(ctypes.addressof(
        (ctypes.c_char * 8192).in_dll(d, "moy_installer_host_want")), n).decode("utf-8")


def _inst_holds(on):
    """Whether the host has the memory to hold an installer's image whole
    before its partition is touched (moy_net_port.c's moy_inst_hold)."""
    ctypes.c_int.in_dll(_lib(), "moy_inst_host_holds").value = 1 if on else 0


def _inst_part(cap=None):
    """The host's installer partition: its bytes as the OS last wrote them
    (b"" when it never did); `cap` sets its size (0: the board has none) and
    empties it."""
    d = _lib()
    if cap is not None:
        ctypes.c_uint32.in_dll(d, "moy_inst_host_cap").value = cap
        ctypes.c_uint32.in_dll(d, "moy_inst_host_n").value = 0
    n = ctypes.c_uint32.in_dll(d, "moy_inst_host_n").value
    p = ctypes.c_void_p.in_dll(d, "moy_inst_host_data").value
    return ctypes.string_at(p, n) if p and n else b""


def ota_slot_begin(size):
    if _lib().moy_ota_slot_begin(int(size)) != 0:
        raise ValueError(_ota_err())


def ota_activate():
    out = ctypes.create_string_buffer(24)
    if _lib().moy_ota_activate(out, 24) != 0:
        return None
    return out.value.decode("utf-8")


def ota_c6_version():
    v = _lib().moy_c6_version()
    return None if v < 0 else v


def http_open(url, agent, start=None, n=None):
    """(handle, status, content_length) of a GET with redirects followed, of
    the `n` bytes from `start` when given; OSError(errno) when it cannot be
    made."""
    status = ctypes.c_int()
    clen = ctypes.c_uint32()
    if start is None:
        h = _lib().moy_httpc_open(_bytes(url), _bytes(agent), ctypes.byref(status),
                                  ctypes.byref(clen))
    else:
        h = _lib().moy_httpc_open_range(_bytes(url), _bytes(agent), int(start), int(n),
                                        ctypes.byref(status), ctypes.byref(clen))
    if h < 0:
        raise OSError(-h, os.strerror(-h))
    return (h, status.value, clen.value)


def http_readinto(h, buf):
    n = len(buf)
    tmp = (ctypes.c_char * max(1, n))()
    k = _lib().moy_httpc_read(int(h), tmp, n)
    if k < 0:
        raise OSError(-k, os.strerror(-k))
    buf[:k] = tmp.raw[:k]
    return k


def net_vm_stop():
    """The kernel's VM teardown for the links (moy_net_vm_stop)."""
    _lib().moy_net_vm_stop()


# -- the host's stand-ins for what an image links (tests only) -------------------

def _http_head_room(h):
    """The bytes handle `h`'s head buffer holds (moy_httpc_head_room)."""
    return _lib().moy_httpc_head_room(int(h))


def _trust(keys=None):
    """The keys ota_check trusts: `keys` ((modulus_hex, e) pairs), or the
    baked ones for None."""
    arr, n = _keys_arg(keys)
    _lib().moy_ota_trust(arr if n > 0 else None, max(n, 0))


def _slot():
    """(bytes written to the host's slot, the label it booted or "")."""
    d = _lib()
    n = ctypes.c_uint32.in_dll(d, "moy_slot_host_n").value
    p = ctypes.c_void_p.in_dll(d, "moy_slot_host_data").value
    booted = (ctypes.c_char * 16).in_dll(d, "moy_slot_host_booted").value
    return (ctypes.string_at(p, n) if p and n else b""), booted.decode("utf-8")


def _slot_reset(cap=4 << 20, room=0xFFFFFFFF):
    d = _lib()
    ctypes.c_uint32.in_dll(d, "moy_slot_host_cap").value = cap
    ctypes.c_uint32.in_dll(d, "moy_slot_host_room").value = room
    ctypes.memset(ctypes.addressof((ctypes.c_char * 16).in_dll(
        d, "moy_slot_host_booted")), 0, 16)


def _table(data=b"", area=False):
    """The host's running partition table: `data`, b"" for none; and whether
    its store has a code area."""
    d = _lib()
    buf = (ctypes.c_uint8 * 0xC00).in_dll(d, "moy_table_host")
    ctypes.memmove(buf, data, min(len(data), 0xC00))
    ctypes.c_uint32.in_dll(d, "moy_table_host_n").value = min(len(data), 0xC00)
    ctypes.c_uint32.in_dll(d, "moy_store_host_area").value = 1 if area else 0


def _link(ip=None):
    """The host's stand-in for the kernel's link: its address, or None (down)."""
    ctypes.c_uint32.in_dll(_lib(), "moy_net_host_link_ip").value = _ip_of(ip) if ip else 0


def _station(on):
    """The host's network modelled as a station (moy_net.h's THE NETWORK'S
    GATE): open only while `_link` gives it an address. Off, it is the
    machine's, always open."""
    ctypes.c_int.in_dll(_lib(), "moy_net_host_station").value = 1 if on else 0


def _pins(pins=()):
    """The host's pin table: the allowlist the /gpio route serves, every pin
    untouched again."""
    d = _lib()
    arr = (ctypes.c_uint8 * 16).in_dll(d, "moy_net_host_pins")
    for i, p in enumerate(pins):
        arr[i] = p
    ctypes.c_int.in_dll(d, "moy_net_host_npins").value = len(pins)
    for name in ("moy_net_host_level", "moy_net_host_mode"):
        ctypes.memset(ctypes.addressof((ctypes.c_int * 64).in_dll(d, name)), 0, 64 * 4)


def _pin_state(pin):
    """(mode, level) of a host pin: 0 untouched, 1 input, 2 output."""
    d = _lib()
    return ((ctypes.c_int * 64).in_dll(d, "moy_net_host_mode")[pin],
            (ctypes.c_int * 64).in_dll(d, "moy_net_host_level")[pin])


def _c6(enabled=True, fail_at=None, version=-1):
    """The host's C6 stand-in: on or off, a write that fails at its Nth call,
    the version it reports. Returns its record: bytes written, ended, activated."""
    d = _lib()
    ctypes.c_int.in_dll(d, "moy_net_host_c6_on").value = 1 if enabled else 0
    ctypes.c_int.in_dll(d, "moy_net_host_c6_fail_at").value = (
        -1 if fail_at is None else fail_at)
    ctypes.c_int.in_dll(d, "moy_net_host_c6_ver").value = version


def _c6_record():
    d = _lib()
    n = ctypes.c_uint32.in_dll(d, "moy_net_host_c6_n").value
    p = ctypes.c_void_p.in_dll(d, "moy_net_host_c6_data").value
    return ((ctypes.string_at(p, n) if p and n else b""),
            ctypes.c_int.in_dll(d, "moy_net_host_c6_ended").value,
            ctypes.c_int.in_dll(d, "moy_net_host_c6_active").value,
            ctypes.c_int.in_dll(d, "moy_net_host_c6_writes").value)

def _serve_prefs(folder):
    """Name app folder `folder` (None: none) as the one whose service keeps
    its prefs, as a Zero's live socket serving its app does
    (moy_sync_apply.c's moy_prefs_service_owns)."""
    _lib().moy_net_host_serve_prefs(None if folder is None else folder.encode())


def _bake(blobs, stamp="0 0 none", carts=None):
    """Name the page {served name: bytes} the way an image names one, and
    install it as the add-on cart's pack under `carts` when given (the host
    names none for {}). Returns the pack's path, or None."""
    import sys
    tools = os.path.join(native_build.ROOT, "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import gen_web_blob

    d = _lib()
    d.moy_net_host_stamp(_bytes(stamp))
    if not blobs:
        d.moy_page_name(None, None)
        return None
    data, want = gen_web_blob.pack_bytes(sorted(blobs.items()))
    whole = hashlib.sha256(data).digest()
    d.moy_page_name(ctypes.create_string_buffer(want, 32),
                    ctypes.create_string_buffer(whole, 32))
    if carts is None:
        return None
    folder = os.path.join(str(carts), "web_console_%s.moy" % want.hex()[:12])
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "moybyte_web.pack")
    with open(path, "wb") as f:
        f.write(data)
    d.moy_page_forget()
    return path


def _serve_loader(gz, online):
    """Carry the loader `gz` (its gzipped bytes) the way an image does, its
    console online or not (moy_page.h, THE LOADER). One larger than the
    host's room for it raises."""
    if _lib().moy_net_host_loader(gz, len(gz), 1 if online else 0) != 0:
        raise ValueError("loader of %d B is larger than the host holds" % len(gz))


def _drains():
    """How many times the webhost has drained the panel feeder."""
    return ctypes.c_long.in_dll(_lib(), "moy_net_host_drains").value


def _skew_clock(ms):
    """Move the links' clock on by `ms` (a window running out in a test)."""
    v = ctypes.c_uint64.in_dll(_lib(), "moy_net_ms_skew")
    v.value = (v.value + ms) & 0xFFFFFFFFFFFFFFFF
