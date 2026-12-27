// moy_net for MicroPython: the wire's pure half (moy_net.h) as the module the
// boards and the browser import, name for name with runtime/host/net_binding.py.

#include "moy_cold.h"
#include <stdio.h>
#include <string.h>

#include "py/objarray.h"
#include "py/objlist.h"
#include "py/objstr.h"
#include "py/mperrno.h"
#include "py/objmodule.h"
#include "py/runtime.h"

#include "moy_codec.h"
#include "moy_json.h"
#include "moy_net.h"
#include "moy_webauth.h"
#include "moy_seal.h"
#include "moy_ota.h"
#include "moy_page.h"
#include "moy_files.h"
#include "moy_fs.h"
#include "moy_route.h"

#pragma weak moy_c6_version

// The board's network halves: the HTTP server's parser and its responses, the
// webhost, the web console, DNS, the GPIO route, the updater and its HTTP
// client, the WiFi password rule. A build that only syncs -- the browser's,
// whose wire is the page's fetch -- sets MOY_NET_SERVE=0 and carries the sync
// codec and apply alone: every other name is ABSENT from the module, so a
// caller probes it (`getattr(moy_net, "wc_on", None)`).
#ifndef MOY_NET_SERVE
#define MOY_NET_SERVE 1
#endif

#if MOY_NET_SERVE

// A str of the bytes: as they stand when they are UTF-8, else each byte as
// its Latin-1 character (a client's malformed head still names a route).
static mp_obj_t text_of(const char *s, size_t n) {
    if (moy_utf8_valid(s, n)) {
        return mp_obj_new_str(s, n);
    }
    vstr_t v;
    vstr_init(&v, n * 2);
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c < 0x80) {
            vstr_add_byte(&v, c);
        } else {
            vstr_add_byte(&v, (byte)(0xC0 | (c >> 6)));
            vstr_add_byte(&v, (byte)(0x80 | (c & 0x3F)));
        }
    }
    return mp_obj_new_str_from_vstr(&v);
}

// "a.b.c.d" in network order, 0 for None or anything else.
static uint32_t ip_of(mp_obj_t o) {
    if (o == mp_const_none) {
        return 0;
    }
    const char *s = mp_obj_str_get_str(o);
    uint32_t ip = 0;
    for (int i = 0; i < 4; i++) {
        uint32_t v = 0;
        int d = 0;
        while (*s >= '0' && *s <= '9' && d < 3) {
            v = v * 10u + (uint32_t)(*s++ - '0');
            d++;
        }
        if (d == 0 || v > 255 || (i < 3 && *s++ != '.')) {
            return 0;
        }
        ip |= v << (8 * i);
    }
    return *s == '\0' ? ip : 0;
}

static mp_obj_t ip_text(uint32_t ip) {
    if (ip == 0) {
        return mp_const_none;
    }
    char b[16];
    int n = snprintf(b, sizeof(b), "%u.%u.%u.%u", (unsigned)(ip & 0xff),
                     (unsigned)((ip >> 8) & 0xff), (unsigned)((ip >> 16) & 0xff),
                     (unsigned)(ip >> 24));
    return mp_obj_new_str(b, (size_t)n);
}

static mp_obj_t mod_parse_request(mp_obj_t raw) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(raw, &b, MP_BUFFER_READ);
    moy_http_req_t r;
    int rc = moy_http_parse(b.buf, b.len, &r);
    mp_obj_t t[4];
    if (rc != MOY_HTTP_OK) {
        t[0] = t[1] = mp_const_none;
        t[2] = MP_OBJ_NEW_SMALL_INT(0);
        t[3] = MP_OBJ_NEW_SMALL_INT(-1);
    } else {
        t[0] = text_of(r.method, r.method_n);
        t[1] = text_of(r.target, r.target_n);
        t[2] = mp_obj_new_int_from_uint(r.clen);
        t[3] = mp_obj_new_int_from_uint(r.head_end);
    }
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_parse_request_obj, mod_parse_request);

static mp_obj_t mod_query_param(mp_obj_t target, mp_obj_t name) {
    if (target == mp_const_none) {
        return MP_OBJ_NEW_QSTR(MP_QSTR_);
    }
    size_t tn, nn;
    const char *t = mp_obj_str_get_data(target, &tn);
    const char *n = mp_obj_str_get_data(name, &nn);
    const char *v;
    size_t vn;
    moy_http_query(t, tn, n, nn, &v, &vn);
    return mp_obj_new_str(v, vn);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_query_param_obj, mod_query_param);

static mp_obj_t mod_http_response(size_t n_args, const mp_obj_t *args) {
    mp_int_t status = mp_obj_get_int(args[0]);
    mp_buffer_info_t body;
    mp_get_buffer_raise(args[1], &body, MP_BUFFER_READ);
    const char *ctype = n_args > 2 ? mp_obj_str_get_str(args[2])
                                   : "application/json";
    size_t head = moy_http_head(NULL, 0, (int)status, ctype, body.len);
    vstr_t v;
    vstr_init_len(&v, head + body.len);
    moy_http_head(v.buf, head + 1, (int)status, ctype, body.len);
    memcpy(v.buf + head, body.buf, body.len);
    return mp_obj_new_bytes_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_http_response_obj, 2, 3,
                                           mod_http_response);

#endif // MOY_NET_SERVE

// The JSON text json.dumps writes for `o`, into `v` (the port's own printer,
// the one its json module uses).
static void json_of(vstr_t *v, mp_obj_t o) {
    #if MICROPY_PY_JSON_SEPARATORS
    // The container printers read their separators from the extended print
    // json.dumps passes; a plain mp_print_t would hand them its neighbours.
    mp_print_ext_t ext;
    vstr_init_print(v, 64, &ext.base);
    ext.item_separator = ", ";
    ext.key_separator = ": ";
    mp_obj_print_helper(&ext.base, o, PRINT_JSON);
    #else
    mp_print_t p;
    vstr_init_print(v, 64, &p);
    mp_obj_print_helper(&p, o, PRINT_JSON);
    #endif
}

static mp_obj_t mod_encode_batch(mp_obj_t v, mp_obj_t root, mp_obj_t ops) {
    vstr_t jv, jr, jo;
    json_of(&jv, v);
    int has_root = root != mp_const_none;
    if (has_root) {
        json_of(&jr, root);
    }
    json_of(&jo, ops);
    size_t need = moy_sync_encode(NULL, 0, jv.buf, jv.len,
                                  has_root ? jr.buf : NULL, has_root ? jr.len : 0,
                                  jo.buf, jo.len);
    vstr_t out;
    vstr_init_len(&out, need);
    moy_sync_encode(out.buf, need, jv.buf, jv.len, has_root ? jr.buf : NULL,
                    has_root ? jr.len : 0, jo.buf, jo.len);
    vstr_clear(&jv);
    vstr_clear(&jo);
    if (has_root) {
        vstr_clear(&jr);
    }
    return mp_obj_new_str_from_vstr(&out);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_encode_batch_obj, mod_encode_batch);

// The builtin json, straight from the module table: an import of an
// extensible built-in searches every sys.path entry first, a filesystem
// stat each (15 ms on a T-Deck, 32 ms on a card-booted Guition S3).
static mp_obj_t json_module(void) {
    return mp_module_get_builtin(MP_QSTR_json, true);
}

static mp_obj_t loads(mp_obj_t fn, const char *a, const char *b) {
    if (a == NULL) {
        return mp_const_none;
    }
    return mp_call_function_1(fn, mp_obj_new_str(a, (size_t)(b - a)));
}

static mp_obj_t mod_decode_batch(mp_obj_t body) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(body, &b, MP_BUFFER_READ);
    moy_sync_env_t e;
    if (moy_sync_decode(b.buf, b.len, &e) != MOY_SYNC_OK) {
        return mp_const_none;
    }
    mp_obj_t json = json_module();
    mp_obj_t fn = mp_load_attr(json, MP_QSTR_loads);
    mp_obj_t t[3] = {loads(fn, e.v, e.v_end), loads(fn, e.root, e.root_end),
                     loads(fn, e.ops, e.ops_end)};
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_decode_batch_obj, mod_decode_batch);

#if MOY_NET_SERVE

static size_t str_len_or_0(mp_obj_t o, const char **s) {
    *s = NULL;
    if (o == mp_const_none) {
        return 0;
    }
    size_t n;
    *s = mp_obj_str_get_data(o, &n);
    return n;
}

static mp_obj_t mod_wifi_password(mp_obj_t password, mp_obj_t stored) {
    const char *p, *s;
    size_t pn = str_len_or_0(password, &p);
    size_t sn = str_len_or_0(stored, &s);
    return moy_wifi_use_stored(pn, sn) ? stored : password;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_wifi_password_obj, mod_wifi_password);

static mp_obj_t mod_wifi_remember(mp_obj_t ok, mp_obj_t password,
                                  mp_obj_t stored) {
    const char *p, *s;
    size_t pn = str_len_or_0(password, &p);
    size_t sn = str_len_or_0(stored, &s);
    return mp_obj_new_bool(moy_wifi_remember(mp_obj_is_true(ok), p, pn, s, sn));
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_wifi_remember_obj, mod_wifi_remember);

// An app's prefs file between this board and the page it serves (moy_docs.py's
// PREFS_NAME, in app folder `id`, `n` bytes): the kernel's store of the app's
// prefs (moy_settings.h's THE APPS' PREFS) takes it by THE MERGE. Served to
// the page (moy_webhost.c's pull), it is the base the page's next file is
// merged against; landed from the page (moy_sync_apply.c), it is merged, and
// the console's next frame writes the merge over the file (its prefs flush).
// An app the live socket serves keeps its store, its service's, whose rows
// cross key by key as 'P' (moy_svc_prefs.c).
int moy_live_svc_serves(const char *app, size_t n);
#pragma weak moy_live_svc_serves

static moy_prefs_t *prefs_for(const char *id, size_t n, uint8_t *ns, int *nn) {
    const moy_spine_kernel_t *k = moy_spine_kernel(NULL);
    *nn = k != NULL ? moy_files_path_of(id, n, ns, MOY_PREFS_NS_MAX) : -1;
    if (*nn <= 0 || (moy_live_svc_serves != NULL
                     && moy_live_svc_serves((const char *)ns, (size_t)*nn))) {
        return NULL;
    }
    return k->prefs;
}

void moy_prefs_served(const char *id, size_t n, const char *path) {
    uint8_t ns[MOY_PREFS_NS_MAX];
    int nn;
    moy_prefs_t *p = prefs_for(id, n, ns, &nn);
    moy_buf_t b = { 0 };
    if (p != NULL && moy_fs_read_file(path, 256u * 1024u, &b) == 0) {
        moy_prefs_agree(p, (const char *)ns, (size_t)nn, (const char *)b.p, b.n);
    }
    moy_buf_free(&b);
}

int moy_prefs_service_owns(const char *id, size_t n) {
    uint8_t ns[MOY_PREFS_NS_MAX];
    int nn = moy_files_path_of(id, n, ns, sizeof(ns));
    return nn > 0 && moy_live_svc_serves != NULL
           && moy_live_svc_serves((const char *)ns, (size_t)nn);
}

void moy_prefs_landed(const char *id, size_t n, const char *text, size_t len) {
    uint8_t ns[MOY_PREFS_NS_MAX];
    int nn;
    moy_prefs_t *p = prefs_for(id, n, ns, &nn);
    if (p != NULL) {
        moy_prefs_merge(p, (const char *)ns, (size_t)nn, text, len);
    }
}

#endif // MOY_NET_SERVE


#if defined(MOY_NET_LINK) && MOY_NET_LINK

#ifdef ESP_PLATFORM
#include "esp_wifi.h"
#else
// The ESP-IDF's wifi_phy_rate_t values the page's link forwards to its
// board's radio (moy_link_web.c).
#define WIFI_PHY_RATE_12M 0x0A
#define WIFI_PHY_RATE_24M 0x09
#define WIFI_PHY_RATE_54M 0x0C
#endif
#include "moy_link.h"

// moy_net.Link: the radio link's face for a VM, the subset of the port's
// espnow.ESPNow that runtime/run/players.py's link brings up (the protocol over
// it is native/moy_play/moy_match.c's). The radio and its ring are the kernel's
// (moy_link.c); this object holds only what irecv hands back, reused.
typedef struct {
    mp_obj_base_t base;
    uint32_t rxbuf;
    mp_obj_t pair;              // [mac, msg], reused by irecv
    mp_obj_t msg;               // the bytearray irecv fills
    mp_obj_t macs[8];           // the MACs heard, as bytes, reused
    uint8_t data[MOY_LINK_MAX];
} link_obj_t;

static mp_obj_t link_mac(link_obj_t *self, const uint8_t mac[6]) {
    size_t i;
    for (i = 0; i < MP_ARRAY_SIZE(self->macs) && self->macs[i] != MP_OBJ_NULL; i++) {
        mp_buffer_info_t b;
        mp_get_buffer_raise(self->macs[i], &b, MP_BUFFER_READ);
        if (memcmp(b.buf, mac, 6) == 0) {
            return self->macs[i];
        }
    }
    mp_obj_t o = mp_obj_new_bytes(mac, 6);
    if (i == MP_ARRAY_SIZE(self->macs)) {
        memmove(self->macs, self->macs + 1, sizeof(self->macs) - sizeof(mp_obj_t));
        i--;
    }
    self->macs[i] = o;
    return o;
}

static void check(int err) {
    if (err != 0) {
        mp_raise_OSError(err);
    }
}

extern const mp_obj_type_t moy_net_link_type;

static mp_obj_t link_make_new(const mp_obj_type_t *type, size_t n_args,
                              size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 0, 0, false);
    link_obj_t *self = mp_obj_malloc(link_obj_t, type);
    self->rxbuf = 526;
    self->msg = mp_obj_new_bytearray(0, NULL);
    mp_obj_t pair[2] = {mp_const_none, mp_const_none};
    self->pair = mp_obj_new_list(2, pair);
    for (size_t i = 0; i < MP_ARRAY_SIZE(self->macs); i++) {
        self->macs[i] = MP_OBJ_NULL;
    }
    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t link_config(size_t n_args, const mp_obj_t *args,
                            mp_map_t *kw) {
    link_obj_t *self = MP_OBJ_TO_PTR(args[0]);
    mp_map_elem_t *e = mp_map_lookup(kw, MP_OBJ_NEW_QSTR(MP_QSTR_rxbuf),
                                     MP_MAP_LOOKUP);
    if (e != NULL) {
        self->rxbuf = (uint32_t)mp_obj_get_int(e->value);
    }
    e = mp_map_lookup(kw, MP_OBJ_NEW_QSTR(MP_QSTR_rate), MP_MAP_LOOKUP);
    if (e != NULL) {
        check(moy_link_rate((int)mp_obj_get_int(e->value)));
    }
    e = mp_map_lookup(kw, MP_OBJ_NEW_QSTR(MP_QSTR_realtime), MP_MAP_LOOKUP);
    if (e != NULL) {
        moy_link_realtime(mp_obj_is_true(e->value));
    }
    e = mp_map_lookup(kw, MP_OBJ_NEW_QSTR(MP_QSTR_txpower), MP_MAP_LOOKUP);
    if (e != NULL) {
        return mp_obj_new_int(moy_link_txpower((int)mp_obj_get_int(e->value)));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(link_config_obj, 1, link_config);

static mp_obj_t link_active(size_t n_args, const mp_obj_t *args) {
    link_obj_t *self = MP_OBJ_TO_PTR(args[0]);
    if (n_args > 1) {
        if (mp_obj_is_true(args[1])) {
            check(moy_link_start(self->rxbuf));
        } else {
            moy_link_stop();
        }
    }
    moy_link_stats_t s;
    moy_link_stats(&s);
    return mp_obj_new_bool(s.up);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(link_active_obj, 1, 2, link_active);

static const uint8_t *mac_of(mp_obj_t o) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(o, &b, MP_BUFFER_READ);
    if (b.len != 6) {
        mp_raise_ValueError(MP_ERROR_TEXT("mac"));
    }
    return b.buf;
}

static mp_obj_t link_add_peer(mp_obj_t self_in, mp_obj_t mac) {
    check(moy_link_add_peer(mac_of(mac)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(link_add_peer_obj, link_add_peer);

static mp_obj_t link_send(size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(args[2], &b, MP_BUFFER_READ);
    check(moy_link_send(mac_of(args[1]), b.buf, b.len));
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(link_send_obj, 3, 4, link_send);

// [mac, msg] with the oldest frame, or [None, None]; the list and the message
// are reused by the next call, as the port's irecv reuses them.
static mp_obj_t link_irecv(size_t n_args, const mp_obj_t *args) {
    link_obj_t *self = MP_OBJ_TO_PTR(args[0]);
    mp_obj_list_t *pair = MP_OBJ_TO_PTR(self->pair);
    uint8_t mac[6];
    int n = moy_link_recv(mac, self->data, sizeof(self->data));
    if (n < 0) {
        pair->items[0] = pair->items[1] = mp_const_none;
        return self->pair;
    }
    mp_obj_array_t *msg = MP_OBJ_TO_PTR(self->msg);
    if (msg->len + msg->free < (size_t)n) {
        msg->items = m_renew(byte, msg->items, msg->len + msg->free, MOY_LINK_MAX);
        msg->free = MOY_LINK_MAX - msg->len;
    }
    memcpy(msg->items, self->data, (size_t)n);
    msg->free = msg->len + msg->free - (size_t)n;
    msg->len = (size_t)n;
    pair->items[0] = link_mac(self, mac);
    pair->items[1] = self->msg;
    return self->pair;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(link_irecv_obj, 1, 2, link_irecv);

// (rx, drops, peak, ring bytes, held bytes, up): the ring's counters.
static mp_obj_t link_stats(mp_obj_t self_in) {
    moy_link_stats_t s;
    moy_link_stats(&s);
    mp_obj_t t[6] = {mp_obj_new_int_from_uint(s.rx), mp_obj_new_int_from_uint(s.drops),
                     mp_obj_new_int_from_uint(s.peak), mp_obj_new_int_from_uint(s.cap),
                     mp_obj_new_int_from_uint(s.used), mp_obj_new_bool(s.up)};
    return mp_obj_new_tuple(6, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(link_stats_obj, link_stats);

// The service's lanes (moy_link_lanes): (rt puts, sent, replaced, replies,
// resent, failed, reliable sent, full, failed).
static mp_obj_t link_lanes(mp_obj_t self_in) {
    moy_link_lanes_t l;
    moy_link_lanes(&l);
    uint32_t v[9] = {l.rt_puts, l.rt_sent, l.rt_replaced, l.rt_replies, l.rt_resent,
                     l.rt_failed, l.rel_sent, l.rel_full, l.rel_failed};
    mp_obj_t t[9];
    for (size_t i = 0; i < 9; i++) {
        t[i] = mp_obj_new_int_from_uint(v[i]);
    }
    return mp_obj_new_tuple(9, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(link_lanes_obj, link_lanes);

// The radio's channel (moy_link_channel): optional `set` > 0 moves an
// unassociated station there. Returns the channel (negated while associated;
// 0 when unknown).
static mp_obj_t link_channel(size_t n_args, const mp_obj_t *args) {
    int set = n_args > 1 ? (int)mp_obj_get_int(args[1]) : 0;
    return mp_obj_new_int(moy_link_channel(set));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(link_channel_obj, 1, 2, link_channel);

static const mp_rom_map_elem_t link_locals_table[] = {
    {MP_ROM_QSTR(MP_QSTR_config), MP_ROM_PTR(&link_config_obj)},
    {MP_ROM_QSTR(MP_QSTR_active), MP_ROM_PTR(&link_active_obj)},
    {MP_ROM_QSTR(MP_QSTR_add_peer), MP_ROM_PTR(&link_add_peer_obj)},
    {MP_ROM_QSTR(MP_QSTR_send), MP_ROM_PTR(&link_send_obj)},
    {MP_ROM_QSTR(MP_QSTR_irecv), MP_ROM_PTR(&link_irecv_obj)},
    {MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&link_stats_obj)},
    {MP_ROM_QSTR(MP_QSTR_lanes), MP_ROM_PTR(&link_lanes_obj)},
    {MP_ROM_QSTR(MP_QSTR_channel), MP_ROM_PTR(&link_channel_obj)},
};
static MP_DEFINE_CONST_DICT(link_locals, link_locals_table);

MP_DEFINE_CONST_OBJ_TYPE(moy_net_link_type, MP_QSTR_Link, MP_TYPE_FLAG_NONE,
                         make_new, link_make_new, locals_dict, &link_locals);

#if defined(MOY_NET_LIVE) && MOY_NET_LIVE
#include "moy_live.h"
// live_stats() -> (sessions, busy, up, down, air_out, air_in, refused,
// echoes, live, radio, devs, dev_calls, dev_writes, dev_pushes, hints, reqs,
// msgs_up, msgs_down, the sockets that ended each way: page, idle, send,
// cut, err, and the goodbyes said for a page gone): the
// live socket's figures (moy_live.h), which a
// Zero's `mem` and its bench read. The name is also what links the bridge
// into the image: the webhost reaches it weakly.
static mp_obj_t mod_live_stats(void) {
    moy_live_stats_t l;
    moy_live_stats(&l);
    uint32_t v[24] = {l.sessions, l.busy, l.up, l.down, l.air_out, l.air_in, l.refused,
                      l.echoes, l.live, l.radio, l.devs, l.dev_calls, l.dev_writes,
                      l.dev_pushes, l.hints, l.reqs, l.msgs_up, l.msgs_down,
                      l.ends[MOY_LIVE_END_PAGE], l.ends[MOY_LIVE_END_IDLE],
                      l.ends[MOY_LIVE_END_SEND], l.ends[MOY_LIVE_END_CUT],
                      l.ends[MOY_LIVE_END_ERR], l.wills};
    mp_obj_t t[24];
    for (int i = 0; i < 24; i++) {
        t[i] = mp_obj_new_int_from_uint(v[i]);
    }
    return mp_obj_new_tuple(24, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_live_stats_obj, mod_live_stats);

// live_hint(topics): the page told at the socket's next pass that what those
// topics' routes read changed (moy_live.c, THE HINTS): 'w' /wifi, 'u'
// /update, 'o' /official, 's' the store.
static mp_obj_t mod_live_hint(mp_obj_t topics) {
    moy_live_hint(mp_obj_str_get_str(topics));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_live_hint_obj, mod_live_hint);

// live_mine(on): the store's changes made between on (1) and off (0) are the
// live socket's page's own, no news to it (moy_live_store_mine).
static mp_obj_t mod_live_mine(mp_obj_t on) {
    moy_live_store_mine(mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_live_mine_obj, mod_live_mine);

// live_serve(app, on): app `app`'s service runs on this board, its page's
// windows served over the live socket's channel 'm' (on), or no longer
// (moy_live_svc_serve). Where the image runs services (native/moycore's
// moycore_svc.h): the board half links with it.
#if defined(__has_include) && __has_include("moycore_svc.h")
#define LIVE_SERVE 1
static mp_obj_t mod_live_serve(mp_obj_t app, mp_obj_t on) {
    const moy_spine_kernel_t *k = moy_spine_kernel(NULL);
    moy_svc_prefs_rows(k != NULL ? k->prefs : NULL);
    if (mp_obj_is_true(on)) {
        moy_svc_prefs_make();
    }
    moy_live_svc_serve(mp_obj_str_get_str(app), mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_live_serve_obj, mod_live_serve);

// live_prefs() -> bool: the served apps' prefs table made where it is not
// yet (moy_svc_prefs_make), False where it could not be. The services host
// makes it before a service's state, so the table, which lives for good,
// lies below what the service's stop gives back (moy_svc_prefs.c, THE TABLE).
static mp_obj_t mod_live_prefs(void) {
    return mp_obj_new_bool(moy_svc_prefs_make());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_live_prefs_obj, mod_live_prefs);

// live_report(text=None) -> str: the board's word on its RAM, said to the
// page in 'H' when it changes (moy_live_svc_report; device/zero_svc.py's THE
// REPORT), and the report as it stands.
static mp_obj_t mod_live_report(size_t n_args, const mp_obj_t *args) {
    if (n_args > 0) {
        size_t n;
        const char *s = mp_obj_str_get_data(args[0], &n);
        moy_live_svc_report(s, n);
    }
    return mp_obj_new_str(moy_live_svc_said(), strlen(moy_live_svc_said()));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_live_report_obj, 0, 1, mod_live_report);
#endif
#endif

#if defined(MOY_NET_LIVE_PAGE) && MOY_NET_LIVE_PAGE
// The page's link over the live socket (moy_link_web.c), as the worker moves
// it between frames (firmware/web_runner/web_boot.py's live_*):
//   live_take() -> bytes          the plaintexts queued, each behind its length
//   live_give(plaintext)          one the board sent on the link channel
//   live_open(on)                 the socket opened or closed
//   live_will(records)            the page's goodbye (moy_link_web_will)
//   live_info() -> (open, held, board_up, state, err, ch, mac, sent, refused,
//                   rx, drops, opens)
static mp_obj_t mod_live_take(void) {
    static uint8_t buf[8192];
    size_t n = moy_link_web_take(buf, sizeof buf);
    return n ? mp_obj_new_bytes(buf, n) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_live_take_obj, mod_live_take);

static mp_obj_t mod_live_give(mp_obj_t data) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(data, &b, MP_BUFFER_READ);
    moy_link_web_give(b.buf, b.len);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_live_give_obj, mod_live_give);

static mp_obj_t mod_live_open(mp_obj_t on) {
    moy_link_web_open(mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_live_open_obj, mod_live_open);

static mp_obj_t mod_live_will(mp_obj_t recs) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(recs, &b, MP_BUFFER_READ);
    moy_link_web_will(b.buf, b.len);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_live_will_obj, mod_live_will);

static mp_obj_t mod_live_info(void) {
    moy_link_web_info_t i;
    moy_link_web_info(&i);
    mp_obj_t t[12] = {mp_obj_new_bool(i.open), mp_obj_new_bool(i.held),
                      mp_obj_new_bool(i.board_up), mp_obj_new_bool(i.state),
                      MP_OBJ_NEW_SMALL_INT(i.err), MP_OBJ_NEW_SMALL_INT(i.ch),
                      mp_obj_new_bytes(i.mac, 6), mp_obj_new_int_from_uint(i.sent),
                      mp_obj_new_int_from_uint(i.refused), mp_obj_new_int_from_uint(i.rx),
                      mp_obj_new_int_from_uint(i.drops), mp_obj_new_int_from_uint(i.opens)};
    return mp_obj_new_tuple(12, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_live_info_obj, mod_live_info);

// The device channel's page half (moy_dev_web.c):
//   live_kinds(spec)              the kinds the /live probe named
//   live_devs() -> (kinds, rows, opens, up, down, records, events, dropped, timed,
//                   rtt_min, rtt_max, rtt_sum, rtt_last): rtt in microseconds
static mp_obj_t mod_live_kinds(mp_obj_t spec) {
    size_t n;
    const char *s = mp_obj_str_get_data(spec, &n);
    moy_dev_web_kinds(s, n);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_live_kinds_obj, mod_live_kinds);

static mp_obj_t mod_live_devs(void) {
    moy_dev_web_info_t i;
    moy_dev_web_info(&i);
    uint32_t v[13] = {i.kinds, i.rows, i.opens, i.up, i.down, i.records, i.events, i.dropped,
                      i.timed, i.rtt_min, i.rtt_max, i.rtt_sum, i.rtt_last};
    mp_obj_t t[13];
    for (int k = 0; k < 13; k++) {
        t[k] = mp_obj_new_int_from_uint(v[k]);
    }
    return mp_obj_new_tuple(13, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_live_devs_obj, mod_live_devs);

// live_served() -> str: the apps whose services run on the page's board, ','
// between, as its 'H' said; "" while the socket is shut (moy_svc_web.c).
static mp_obj_t mod_live_served(void) {
    char apps[256];
    size_t n = moy_svc_web_served(apps, sizeof apps);
    return mp_obj_new_str(apps, n);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_live_served_obj, mod_live_served);

#include "moy_live.h"            // MOY_LIVE_REPORT
// live_report() -> str: the board's report of its RAM, as its 'H' said; ""
// where it said none or the socket is shut (moy_svc_web.c).
static mp_obj_t mod_live_report_page(void) {
    char text[MOY_LIVE_REPORT];
    size_t n = moy_svc_web_report(text, sizeof text);
    return mp_obj_new_str(text, n);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_live_report_page_obj, mod_live_report_page);

// live_msgs() -> (apps, up, down, dropped, rows sent, rows taken): the
// stand-ins open, the apps' messages sent up and taken down, those dropped,
// and their prefs rows each way (moy_svc_web.c, moy_svc_prefs.c).
static mp_obj_t mod_live_msgs(void) {
    uint32_t v[6];
    moy_svc_web_stats(&v[0], &v[1], &v[2], &v[3]);
    moy_svc_prefs_stats(&v[4], &v[5]);
    mp_obj_t t[6];
    for (int i = 0; i < 6; i++) {
        t[i] = mp_obj_new_int_from_uint(v[i]);
    }
    return mp_obj_new_tuple(6, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_live_msgs_obj, mod_live_msgs);

// live_budget(prefs) -> (kib, free_kib) | None: the board's budget for its
// apps' services, as its 'H' said, None where it names none (moy_svc_web.c).
// `prefs` is the console's apps' prefs (moy_spine's Prefs), whose stores are
// the page's end of the served apps' prefs (moy_svc_prefs.c).
moy_prefs_t *moy_spine_prefs_of(mp_obj_t o);

static mp_obj_t mod_live_budget(mp_obj_t prefs) {
    moy_svc_prefs_rows(moy_spine_prefs_of(prefs));
    uint32_t kib, free_kib;
    if (!moy_svc_web_budget(&kib, &free_kib)) {
        return mp_const_none;
    }
    mp_obj_t t[2] = {mp_obj_new_int_from_uint(kib), mp_obj_new_int_from_uint(free_kib)};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_live_budget_obj, mod_live_budget);
#endif

#endif


#if defined(MOY_NET_WIFI) && MOY_NET_WIFI

// The WiFi driver's face (moy_wifi.c): device/device_wifi.py's service and
// the link call these. wifi_on starts only a station that is down
// (moy_net.h's THE BOOK: the book's start is the one).

static void wcheck(int err) {
    if (err != 0) {
        mp_raise_OSError(err);
    }
}

static mp_obj_t mod_wifi_on(void) {
    moy_wifi_state_t st;
    moy_wifi_state(&st);
    if (!st.on) {
        wcheck(moy_wifi_on());
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_wifi_on_obj, mod_wifi_on);

static mp_obj_t mod_wifi_connect(mp_obj_t ssid, mp_obj_t password) {
    wcheck(moy_wifi_connect(mp_obj_str_get_str(ssid),
                            password == mp_const_none ? "" : mp_obj_str_get_str(password)));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_wifi_connect_obj, mod_wifi_connect);

// wifi_ap(ssid) -> the access point's address; OSError on a refusal.
static mp_obj_t mod_wifi_ap(mp_obj_t ssid) {
    uint32_t ip = 0;
    int e = moy_wifi_ap(mp_obj_str_get_str(ssid), &ip);
    if (e != 0) {
        mp_raise_OSError(MP_EIO);
    }
    return ip_text(ip);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_wifi_ap_obj, mod_wifi_ap);

static mp_obj_t mod_wifi_ap_mac(void) {
    uint8_t mac[6];
    if (moy_wifi_ap_mac(mac) != 0) {
        mp_raise_OSError(MP_EIO);
    }
    return mp_obj_new_bytes(mac, 6);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_wifi_ap_mac_obj, mod_wifi_ap_mac);

static mp_obj_t mod_wifi_mdns(mp_obj_t host) {
    return mp_obj_new_bool(moy_wifi_mdns(mp_obj_str_get_str(host)) == 0);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_wifi_mdns_obj, mod_wifi_mdns);

// (driver, on, connected, ssid or None, ip or None, last disconnect reason)
static mp_obj_t mod_wifi_status(void) {
    moy_wifi_state_t st;
    moy_wifi_state(&st);
    mp_obj_t ip = mp_const_none;
    if (st.connected && st.ip) {
        char b[16];
        int n = snprintf(b, sizeof(b), "%u.%u.%u.%u", (unsigned)(st.ip & 0xff),
                         (unsigned)((st.ip >> 8) & 0xff), (unsigned)((st.ip >> 16) & 0xff),
                         (unsigned)(st.ip >> 24));
        ip = mp_obj_new_str(b, (size_t)n);
    }
    mp_obj_t t[6] = {mp_obj_new_bool(st.driver), mp_obj_new_bool(st.on),
                     mp_obj_new_bool(st.connected),
                     st.ssid[0] ? mp_obj_new_str(st.ssid, strlen(st.ssid)) : mp_const_none,
                     ip, MP_OBJ_NEW_SMALL_INT(st.reason)};
    return mp_obj_new_tuple(6, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_wifi_status_obj, mod_wifi_status);

// wifi_scan(wait=True): [(ssid bytes, rssi, auth)], [] for a scan that ended
// and heard nobody; OSError for one that did not run to its end
// (moy_wifi_scan_errno: ENETDOWN with the radio down, EBUSY while its joins
// hold it). wifi_scan(False) never waits: None while the scan it started (or
// the one running) has not ended, then its list.
static mp_obj_t mod_wifi_scan(size_t n_args, const mp_obj_t *args) {
    bool wait = n_args == 0 || mp_obj_is_true(args[0]);
    moy_wifi_ap_t *aps = m_new(moy_wifi_ap_t, MOY_WIFI_SCAN_MAX);
    int n = wait ? moy_wifi_scan(aps, MOY_WIFI_SCAN_MAX)
                 : moy_wifi_scan_poll(aps, MOY_WIFI_SCAN_MAX);
    if (n == MOY_WIFI_SCANNING) {
        m_del(moy_wifi_ap_t, aps, MOY_WIFI_SCAN_MAX);
        return mp_const_none;
    }
    if (n < 0) {
        m_del(moy_wifi_ap_t, aps, MOY_WIFI_SCAN_MAX);
        wcheck(moy_wifi_scan_errno(n));
    }
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (int i = 0; i < n; i++) {
        mp_obj_t t[3] = {mp_obj_new_bytes((const byte *)aps[i].ssid, strlen(aps[i].ssid)),
                         MP_OBJ_NEW_SMALL_INT(aps[i].rssi), MP_OBJ_NEW_SMALL_INT(aps[i].auth)};
        mp_obj_list_append(out, mp_obj_new_tuple(3, t));
    }
    m_del(moy_wifi_ap_t, aps, MOY_WIFI_SCAN_MAX);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_wifi_scan_obj, 0, 1, mod_wifi_scan);

static mp_obj_t mod_wifi_mac(void) {
    uint8_t mac[6];
    wcheck(moy_wifi_mac(mac));
    return mp_obj_new_bytes(mac, 6);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_wifi_mac_obj, mod_wifi_mac);

static mp_obj_t mod_wifi_ps(void) {
    int v = moy_wifi_ps();
    return v < 0 ? mp_const_none : MP_OBJ_NEW_SMALL_INT(v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_wifi_ps_obj, mod_wifi_ps);

#endif

// -- the wall clock (moy_net.h) ---------------------------------------------------

// clock_state() -> MOY_CLOCK_UNSYNCED, _SYNCED or _ASKING; allocates nothing.
// The browser's build (no platform half) reads the page's clock: synced.
static mp_obj_t mod_clock_state(void) {
    #if MOY_NET_SERVE
    return MP_OBJ_NEW_SMALL_INT(moy_clock_state(NULL));
    #else
    return MP_OBJ_NEW_SMALL_INT(MOY_CLOCK_SYNCED);
    #endif
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_clock_state_obj, mod_clock_state);

// clock_server(name or None): the server the next sync asks; ValueError past
// MOY_CLOCK_SERVER_MAX bytes.
static mp_obj_t mod_clock_server(mp_obj_t name) {
    const char *n = name == mp_const_none ? NULL : mp_obj_str_get_str(name);
    #if MOY_NET_SERVE
    int bad = moy_clock_server(n) != 0;
    #else
    int bad = n != NULL && strlen(n) > MOY_CLOCK_SERVER_MAX;
    #endif
    if (bad) {
        mp_raise_ValueError(MP_ERROR_TEXT("server name"));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_clock_server_obj, mod_clock_server);

// -- the sync apply and the webhost -------------------------------------------------

#include "py/mphal.h"

void moy_store_unwind(void);

// A store call raised under one of these (a block device's read, through the
// VM's mount table): the connection it was serving is closed and the store's
// open files and scratch freed before the exception goes on.
#define WEB_GUARD_BEGIN { nlr_buf_t nlr_; if (nlr_push(&nlr_) == 0) {
#if MOY_NET_SERVE
#define WEB_ABORT() moy_web_abort()
#else
#define WEB_ABORT() ((void)0)
#endif
#define WEB_GUARD_END nlr_pop(); } else { WEB_ABORT(); moy_store_unwind(); \
    nlr_jump(nlr_.ret_val); } }

// The rows face.json generates; web_poll runs under WEB_GUARD.
#include "modmoy_net_face.h"

// A tuple of str (or None) as a NUL-separated list ending in "": in `buf`.
static const char *names_of(mp_obj_t o, char *buf, size_t cap) {
    if (o == mp_const_none) {
        return NULL;
    }
    size_t n, k = 0;
    mp_obj_t *items;
    mp_obj_get_array(o, &n, &items);
    for (size_t i = 0; i < n; i++) {
        size_t len;
        const char *s = mp_obj_str_get_data(items[i], &len);
        if (len == 0 || k + len + 2u > cap) {
            mp_raise_ValueError(MP_ERROR_TEXT("names"));
        }
        memcpy(buf + k, s, len);
        buf[k + len] = '\0';
        k += len + 1u;
    }
    buf[k] = '\0';
    return buf;
}

static const char *str_or_null(mp_obj_t o) {
    return o == mp_const_none ? NULL : mp_obj_str_get_str(o);
}

// sync_batch(body) -> (root id, ops JSON text), or None.
static mp_obj_t mod_sync_batch(mp_obj_t body) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(body, &b, MP_BUFFER_READ);
    moy_sync_batch_t bt;
    if (moy_sync_batch(b.buf, b.len, &bt) != MOY_SYNC_OK) {
        return mp_const_none;
    }
    mp_obj_t t[2] = {
        MP_OBJ_NEW_QSTR(bt.root == MOY_SYNC_FILES ? MP_QSTR_files
                        : bt.root == MOY_SYNC_SYSTEM ? MP_QSTR_system
                        : bt.root == MOY_SYNC_APPS ? MP_QSTR_apps : MP_QSTR_carts),
        mp_obj_new_str(bt.ops, (size_t)(bt.ops_end - bt.ops)),
    };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_sync_batch_obj, mod_sync_batch);

// sync_apply(carts, files, kinds, root id, ops JSON, journal[, apps])
//   -> (applied, [(index, reason)], shelf, refused)
static mp_obj_t mod_sync_apply(size_t n_args, const mp_obj_t *args) {
    char kinds[96];
    moy_sync_store_t s = {
        .carts = mp_obj_str_get_str(args[0]),
        .files = str_or_null(args[1]),
        .kinds = names_of(args[2], kinds, sizeof(kinds)),
        .journal = mp_obj_is_true(args[5]),
        .ts = moy_net_time(),
        .apps = n_args > 6 ? str_or_null(args[6]) : NULL,
    };
    const char *rid = mp_obj_str_get_str(args[3]);
    int root = strcmp(rid, "files") == 0 ? MOY_SYNC_FILES
               : strcmp(rid, "carts") == 0 ? MOY_SYNC_CARTS
               : strcmp(rid, "apps") == 0 ? MOY_SYNC_APPS : MOY_SYNC_SYSTEM;
    size_t on;
    const char *ops = mp_obj_str_get_data(args[4], &on);
    if (moy_json_valid(ops, on) != MOY_JSON_OK) {
        mp_raise_ValueError(MP_ERROR_TEXT("ops"));
    }
    const char *a = moy_json_ws(ops, ops + on);
    moy_sync_result_t r;
    WEB_GUARD_BEGIN
    moy_sync_apply(&s, root, a, moy_json_value(a, ops + on, 0), &r);
    WEB_GUARD_END
    mp_obj_t errs = mp_obj_new_list(0, NULL);
    for (uint32_t i = 0; i < r.nerr; i++) {
        mp_obj_t e[2] = {mp_obj_new_int_from_uint(r.err[i].index),
                         mp_obj_new_str(r.err[i].why, strlen(r.err[i].why))};
        mp_obj_list_append(errs, mp_obj_new_tuple(2, e));
    }
    mp_obj_t t[4] = {mp_obj_new_int_from_uint(r.applied), errs,
                     mp_obj_new_bool(r.shelf), mp_obj_new_int_from_uint(r.refused)};
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_sync_apply_obj, 6, 7, mod_sync_apply);

#if MOY_NET_SERVE

// web_start(port, carts, files, kinds, system, defer[, apps]): raises OSError
// on a bind.
static mp_obj_t mod_web_start(size_t n_args, const mp_obj_t *args) {
    char kinds[96], defer[96];
    moy_web_cfg_t cfg = {
        .port = (uint16_t)mp_obj_get_int(args[0]),
        .carts = mp_obj_str_get_str(args[1]),
        .files = str_or_null(args[2]),
        .kinds = names_of(args[3], kinds, sizeof(kinds)),
        .system = str_or_null(args[4]),
        .defer = names_of(args[5], defer, sizeof(defer)),
        .apps = n_args > 6 ? str_or_null(args[6]) : NULL,
    };
    int rc = moy_web_start(&cfg);
    if (rc != 0) {
        mp_raise_OSError(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_web_start_obj, 6, 7, mod_web_start);

// -- the web-console switch -----------------------------------------------------

// wc_on(port, carts, files, kinds, system, defer, ip[, apps]): never waits;
// OSError when the configuration itself is refused.
static mp_obj_t mod_wc_on(size_t n_args, const mp_obj_t *args) {
    char kinds[96], defer[96];
    moy_web_cfg_t cfg = {
        .port = (uint16_t)mp_obj_get_int(args[0]),
        .carts = mp_obj_str_get_str(args[1]),
        .files = str_or_null(args[2]),
        .kinds = names_of(args[3], kinds, sizeof(kinds)),
        .system = str_or_null(args[4]),
        .defer = names_of(args[5], defer, sizeof(defer)),
        .apps = n_args > 7 ? str_or_null(args[7]) : NULL,
    };
    int rc = moy_wc_on(&cfg, ip_of(args[6]));
    if (rc != 0) {
        mp_raise_OSError(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_wc_on_obj, 7, 8, mod_wc_on);

// (state, dialled, port, ip or None, err)
static mp_obj_t mod_wc_state(void) {
    moy_wc_state_t st;
    moy_wc_state(&st);
    mp_obj_t t[5] = {MP_OBJ_NEW_SMALL_INT(st.state), mp_obj_new_bool(st.dialled),
                     MP_OBJ_NEW_SMALL_INT(st.port), ip_text(st.ip),
                     MP_OBJ_NEW_SMALL_INT(st.err)};
    return mp_obj_new_tuple(5, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_wc_state_obj, mod_wc_state);

// wc_phase(port) -> the switch's state when it is on `port`, else 0 (OFF):
// the frame's question, answered without an allocation.
// dns_start(ip, port) -> whether the portal's responder bound; dns_poll() ->
// answered; dns_port() -> the bound port; dns_reply(query, ip) -> the answer.
static mp_obj_t mod_dns_start(mp_obj_t ip, mp_obj_t port) {
    mp_int_t p = mp_obj_get_int(port);
    return mp_obj_new_bool(p >= 0 && p <= 65535 && moy_dns_start(ip_of(ip), (uint16_t)p) == 0);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_dns_start_obj, mod_dns_start);

static mp_obj_t mod_dns_reply(mp_obj_t query, mp_obj_t ip) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(query, &b, MP_BUFFER_READ);
    uint8_t out[MOY_DNS_QUERY_MAX + 16];
    size_t n = moy_dns_reply(b.buf, b.len, ip_of(ip), out, sizeof(out));
    return n ? mp_obj_new_bytes(out, n) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_dns_reply_obj, mod_dns_reply);

static mp_obj_t mod_wc_phase(mp_obj_t port) {
    moy_wc_state_t st;
    moy_wc_state(&st);
    return MP_OBJ_NEW_SMALL_INT(st.port == (uint16_t)mp_obj_get_int(port) ? st.state : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_wc_phase_obj, mod_wc_phase);

static mp_obj_t mod_wc_url(mp_obj_t paired) {
    char b[160];
    size_t n = moy_wc_url(b, sizeof(b), mp_obj_is_true(paired));
    return mp_obj_new_str(b, n < sizeof(b) ? n : sizeof(b) - 1);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_wc_url_obj, mod_wc_url);

// web_auth(system) -> the board's id ("" with no folder): the sign-in set up
// over the system folder, serving or not.
static mp_obj_t mod_web_auth(mp_obj_t system) {
    if (moy_web_auth(str_or_null(system)) != 0) {
        mp_raise_OSError(MP_ENOMEM);
    }
    char id[33];
    moy_web_board_id(id);
    return mp_obj_new_str(id, strlen(id));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_web_auth_obj, mod_web_auth);

// web_claim(fresh=False) -> the board's claim (32 hex digits), "" once a
// password is set; fresh: a new one, which may replace a password.
static mp_obj_t mod_web_claim(size_t n_args, const mp_obj_t *args) {
    char c[33];
    if (n_args > 0 && mp_obj_is_true(args[0])) {
        moy_web_claim_new(c);
    } else {
        moy_web_claim(c);
    }
    return mp_obj_new_str(c, strlen(c));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_web_claim_obj, 0, 1, mod_web_claim);

// web_keys() -> [(kid, created, seen, name)], the paired browsers; None before
// the sign-in has its folder, or while the file would not read.
static mp_obj_t mod_web_keys(void) {
    char *b = m_new(char, 2048);
    size_t n = moy_web_keys(b, 2048);
    if (n == MOY_WA_UNREAD) {
        m_del(char, b, 2048);
        return mp_const_none;
    }
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (size_t at = 0; at < n;) {
        char *e = memchr(b + at, '\n', n - at);
        if (e == NULL) {
            break;
        }
        *e = '\0';
        char kid[24];
        long long cr = 0, se = 0;
        int k = 0;
        const char *name = "";
        if (sscanf(b + at, "%20s%n", kid, &k) == 1 && k > 0
            && moy_wa_scan_times(b + at + k, &cr, &se, &name)) {
            mp_obj_t t[4] = {mp_obj_new_str(kid, strlen(kid)), mp_obj_new_int_from_ll(cr),
                             mp_obj_new_int_from_ll(se), mp_obj_new_str(name, strlen(name))};
            mp_obj_list_append(out, mp_obj_new_tuple(4, t));
        }
        at = (size_t)(e - b) + 1;
    }
    m_del(char, b, 2048);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_web_keys_obj, mod_web_keys);

// web_shelf() -> the cart folders the batches since the last call changed on
// the shelf (a tuple of names), or None for every folder; cleared.
static mp_obj_t mod_web_shelf(void) {
    char names[MOY_WEB_SHELF_BYTES];
    size_t n = moy_web_shelf(names, sizeof(names));
    if (n == MOY_WEB_SHELF_ALL) {
        return mp_const_none;
    }
    mp_obj_t t = mp_obj_new_list(0, NULL);
    for (size_t i = 0; i < n; i += strlen(names + i) + 1u) {
        mp_obj_list_append(t, mp_obj_new_str(names + i, strlen(names + i)));
    }
    size_t len;
    mp_obj_t *items;
    mp_obj_list_get(t, &len, &items);
    return mp_obj_new_tuple(len, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_web_shelf_obj, mod_web_shelf);

// web_opens() -> the paths the page holds open (moy_net.h, THE TWO WRITERS),
// a tuple of str.
static mp_obj_t mod_web_opens(void) {
    char names[MOY_WEB_OPENS * MOY_WEB_OPEN_MAX + 1];
    size_t n = moy_web_opens(names, sizeof(names));
    mp_obj_t items[MOY_WEB_OPENS];
    size_t k = 0;
    for (size_t i = 0; i < n && k < MOY_WEB_OPENS; i += strlen(names + i) + 1u) {
        items[k++] = mp_obj_new_str(names + i, strlen(names + i));
    }
    return mp_obj_new_tuple(k, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_web_opens_obj, mod_web_opens);

// web_take() -> (method, target, body bytes) for the parked request, or None.
static mp_obj_t mod_web_take(void) {
    const char *m, *t, *b;
    size_t mn, tn, bn;
    if (!moy_web_take(&m, &mn, &t, &tn, &b, &bn)) {
        return mp_const_none;
    }
    mp_obj_t o[3] = {text_of(m, mn), text_of(t, tn), mp_obj_new_bytes((const byte *)b, bn)};
    return mp_obj_new_tuple(3, o);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_web_take_obj, mod_web_take);

// web_live_asked() -> whether the request taken is the live socket's page's.
static mp_obj_t mod_web_live_asked(void) {
    return mp_obj_new_bool(moy_web_live_asked());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_web_live_asked_obj, mod_web_live_asked);

// web_pack(root, kinds[, bytes]) -> the store under `root` as the pull's JSON
// text, every file as bytes where `bytes` is true.
static mp_obj_t mod_web_pack(size_t n_args, const mp_obj_t *args) {
    char kinds[96];
    mp_obj_t root = args[0];
    const char *k = names_of(args[1], kinds, sizeof(kinds));
    int bytes = n_args > 2 && mp_obj_is_true(args[2]);
    char *out = NULL;
    size_t n = 0;
    int rc = 0;
    WEB_GUARD_BEGIN
    rc = moy_web_pack(mp_obj_str_get_str(root), k, bytes, &out, &n);
    WEB_GUARD_END
    if (rc != 0) {
        moy_net_free(out);
        mp_raise_OSError(rc);
    }
    mp_obj_t s = mp_obj_new_str(out ? out : "", n);
    moy_net_free(out);
    return s;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_web_pack_obj, 2, 3, mod_web_pack);

// -- the updater and its client (moy_ota.h) -----------------------------------------

static mp_obj_t ota_text(const char *s) {
    return mp_obj_new_str(s, strlen(s));
}

// A failed call's reason as the exception the façade shows the kid.
static void ota_raise(void) {
    nlr_raise(mp_obj_new_exception_arg1(&mp_type_ValueError, ota_text(moy_ota_error())));
}

static mp_obj_t mod_ota_keys(void) {
    int n = moy_ota_keys();
    mp_obj_t items[4];
    for (int i = 0; i < n && i < 4; i++) {
        items[i] = mp_obj_new_bytes(moy_ota_key(i)->n, MOY_OTA_KEY_BYTES);
    }
    return mp_obj_new_tuple(n < 4 ? n : 4, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_ota_keys_obj, mod_ota_keys);

// Keys as the Python verifier takes them, ((modulus_hex, exponent), ...), into
// `out` (up to `max`): the count, or -1 for None (the baked keys). An entry
// that is not one is skipped.
static int keys_of(mp_obj_t o, moy_ota_key_t *out, int max) {
    if (o == mp_const_none) {
        return -1;
    }
    size_t n, k = 0;
    mp_obj_t *items;
    mp_obj_get_array(o, &n, &items);
    for (size_t i = 0; i < n && (int)k < max; i++) {
        size_t m;
        mp_obj_t *pair;
        if (!mp_obj_is_type(items[i], &mp_type_tuple)) {
            continue;
        }
        mp_obj_get_array(items[i], &m, &pair);
        if (m < 1 || !mp_obj_is_str(pair[0])) {
            continue;
        }
        size_t hn;
        const char *h = mp_obj_str_get_data(pair[0], &hn);
        if (moy_ota_key_hex(h, hn, &out[k]) == 0) {
            k++;
        }
    }
    return (int)k;
}

#define KEYS_MAX 4

// ota_verify(payload, sig_hex, keys=None) -> whether a key signed it.
static mp_obj_t mod_ota_verify(size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(args[0], &b, MP_BUFFER_READ);
    if (args[1] == mp_const_none || !mp_obj_is_str(args[1])) {
        return mp_const_false;
    }
    moy_ota_key_t *keys = m_new(moy_ota_key_t, KEYS_MAX);
    int nk = keys_of(n_args > 2 ? args[2] : mp_const_none, keys, KEYS_MAX);
    size_t sn;
    const char *s = mp_obj_str_get_data(args[1], &sn);
    int ok = nk == 0 ? 0 : moy_ota_verify(b.buf, b.len, s, sn, nk < 0 ? NULL : keys, nk);
    m_del(moy_ota_key_t, keys, KEYS_MAX);
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_ota_verify_obj, 2, 3, mod_ota_verify);

// ota_verify_digest(digest, sig_hex, keys=None) -> whether a key signed the
// payload whose SHA-256 is `digest`.
static mp_obj_t mod_ota_verify_digest(size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t d;
    mp_get_buffer_raise(args[0], &d, MP_BUFFER_READ);
    if (d.len != 32 || args[1] == mp_const_none || !mp_obj_is_str(args[1])) {
        return mp_const_false;
    }
    moy_ota_key_t *keys = m_new(moy_ota_key_t, KEYS_MAX);
    int nk = keys_of(n_args > 2 ? args[2] : mp_const_none, keys, KEYS_MAX);
    size_t sn;
    const char *s = mp_obj_str_get_data(args[1], &sn);
    int ok = nk == 0 ? 0 : moy_ota_verify_digest(d.buf, s, sn, nk < 0 ? NULL : keys, nk);
    m_del(moy_ota_key_t, keys, KEYS_MAX);
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_ota_verify_digest_obj, 2, 3, mod_ota_verify_digest);

// ota_signed_tail(tail, keys=None) -> whether a module file whose last bytes
// are `tail` ends in a trailer a key made (moy_ota.h, a module's ADMISSION).
static mp_obj_t mod_ota_signed_tail(size_t n_args, const mp_obj_t *args) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(args[0], &b, MP_BUFFER_READ);
    moy_ota_key_t *keys = m_new(moy_ota_key_t, KEYS_MAX);
    int nk = keys_of(n_args > 1 ? args[1] : mp_const_none, keys, KEYS_MAX);
    int ok = nk == 0 ? 0 : moy_ota_signed_tail(b.buf, b.len, nk < 0 ? NULL : keys, nk);
    m_del(moy_ota_key_t, keys, KEYS_MAX);
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_ota_signed_tail_obj, 1, 2, mod_ota_signed_tail);

// ota_judge(text, board, require_sig, keys=None) -> None, or why it is refused.
static mp_obj_t mod_ota_judge(size_t n_args, const mp_obj_t *args) {
    size_t n;
    const char *t = mp_obj_str_get_data(args[0], &n);
    moy_ota_key_t *keys = m_new(moy_ota_key_t, KEYS_MAX);
    int nk = keys_of(n_args > 3 ? args[3] : mp_const_none, keys, KEYS_MAX);
    char why[MOY_OTA_ERR_MAX] = "no usable key";
    int rc = nk == 0 ? MOY_OTA_ERR
             : moy_ota_judge(t, n, args[1] == mp_const_none ? NULL : mp_obj_str_get_str(args[1]),
                             mp_obj_is_true(args[2]), nk < 0 ? NULL : keys, nk, why, sizeof(why));
    m_del(moy_ota_key_t, keys, KEYS_MAX);
    return rc == MOY_OTA_OK ? mp_const_none : ota_text(why);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_ota_judge_obj, 3, 4, mod_ota_judge);

// ota_layout() -> the running partition table's id, as a manifest's `layout`
// names one; None where the board cannot read its table.
static mp_obj_t mod_ota_layout(void) {
    char out[MOY_OTA_LAYOUT_HEX + 1];
    return moy_ota_layout(out) == 0 ? ota_text(out) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_ota_layout_obj, mod_ota_layout);

// ota_judge_c6(text, require_sig, keys=None) -> None, or why it is refused.
static mp_obj_t mod_ota_judge_c6(size_t n_args, const mp_obj_t *args) {
    size_t n;
    const char *t = mp_obj_str_get_data(args[0], &n);
    moy_ota_key_t *keys = m_new(moy_ota_key_t, KEYS_MAX);
    int nk = keys_of(n_args > 2 ? args[2] : mp_const_none, keys, KEYS_MAX);
    char why[MOY_OTA_ERR_MAX] = "no usable key";
    int rc = nk == 0 ? MOY_OTA_ERR
             : moy_ota_judge_c6(t, n, mp_obj_is_true(args[1]), nk < 0 ? NULL : keys, nk,
                                why, sizeof(why));
    m_del(moy_ota_key_t, keys, KEYS_MAX);
    return rc == MOY_OTA_OK ? mp_const_none : ota_text(why);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_ota_judge_c6_obj, 2, 3, mod_ota_judge_c6);

// ota_judge_installer(text, require_sig, keys=None) -> None, or why it is refused.
static mp_obj_t mod_ota_judge_installer(size_t n_args, const mp_obj_t *args) {
    size_t n;
    const char *t = mp_obj_str_get_data(args[0], &n);
    moy_ota_key_t *keys = m_new(moy_ota_key_t, KEYS_MAX);
    int nk = keys_of(n_args > 2 ? args[2] : mp_const_none, keys, KEYS_MAX);
    char why[MOY_OTA_ERR_MAX] = "no usable key";
    int rc = nk == 0 ? MOY_OTA_ERR
             : moy_ota_judge_installer(t, n, mp_obj_is_true(args[1]), nk < 0 ? NULL : keys,
                                       nk, why, sizeof(why));
    m_del(moy_ota_key_t, keys, KEYS_MAX);
    return rc == MOY_OTA_OK ? mp_const_none : ota_text(why);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_ota_judge_installer_obj, 2, 3,
                                           mod_ota_judge_installer);

// ota_canonical(text) / ota_canonical_c6(text) -> the bytes a signature
// covers, or None when the manifest does not make one.
static mp_obj_t canon_of(mp_obj_t text, size_t (*fn)(const char *, size_t, char *, size_t)) {
    size_t n;
    const char *t = mp_obj_str_get_data(text, &n);
    size_t need = fn(t, n, NULL, 0);
    if (need == (size_t)-1) {
        return mp_const_none;
    }
    vstr_t v;
    vstr_init_len(&v, need);
    fn(t, n, v.buf, need);
    return mp_obj_new_bytes_from_vstr(&v);
}

static mp_obj_t mod_ota_canonical(mp_obj_t text) {
    return canon_of(text, moy_ota_canonical);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_ota_canonical_obj, mod_ota_canonical);

static mp_obj_t mod_ota_canonical_c6(mp_obj_t text) {
    return canon_of(text, moy_ota_canonical_c6);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_ota_canonical_c6_obj, mod_ota_canonical_c6);

static mp_obj_t mod_ota_canonical_installer(mp_obj_t text) {
    return canon_of(text, moy_ota_canonical_installer);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_ota_canonical_installer_obj, mod_ota_canonical_installer);

// ota_check(url, board, require_sig) -> (0, text) | (1, None) | (-1, reason),
// or (2, text) / (3, text) for an image that installs by cable (moy_ota.h's
// MOY_OTA_CABLE / MOY_OTA_FRESH)
static mp_obj_t mod_ota_check(mp_obj_t url, mp_obj_t board, mp_obj_t req) {
    char *text = NULL;
    size_t n = 0;
    int rc = moy_ota_check(mp_obj_str_get_str(url), mp_obj_str_get_str(board),
                           mp_obj_is_true(req), &text, &n);
    mp_obj_t o[2] = {MP_OBJ_NEW_SMALL_INT(rc), mp_const_none};
    if (rc == MOY_OTA_OK || rc == MOY_OTA_CABLE || rc == MOY_OTA_FRESH) {
        o[1] = mp_obj_new_str(text, n);
        moy_net_free(text);
    } else if (rc == MOY_OTA_ERR) {
        o[1] = ota_text(moy_ota_error());
    }
    return mp_obj_new_tuple(2, o);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mod_ota_check_obj, mod_ota_check);



// ota_dl_begin(url, size, sha256, sink): raises ValueError(reason).
static mp_obj_t mod_ota_dl_begin(size_t n_args, const mp_obj_t *args) {
    if (moy_ota_dl_begin(mp_obj_str_get_str(args[0]), (uint32_t)mp_obj_get_int(args[1]),
                         mp_obj_str_get_str(args[2]), mp_obj_get_int(args[3])) != 0) {
        ota_raise();
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_ota_dl_begin_obj, 4, 4, mod_ota_dl_begin);

// ota_dl_file(url, size, sha256, path): ota_dl_begin into the file at `path`;
// raises ValueError(reason).
static mp_obj_t mod_ota_dl_file(size_t n_args, const mp_obj_t *args) {
    if (moy_ota_dl_file(mp_obj_str_get_str(args[0]), (uint32_t)mp_obj_get_int(args[1]),
                        mp_obj_str_get_str(args[2]), mp_obj_str_get_str(args[3])) != 0) {
        ota_raise();
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_ota_dl_file_obj, 4, 4, mod_ota_dl_file);

// ota_dl_installer(url, size, sha256, speaks): ota_dl_begin into the
// installer's partition; raises ValueError(reason).
static mp_obj_t mod_ota_dl_installer(size_t n_args, const mp_obj_t *args) {
    if (moy_ota_dl_installer(mp_obj_str_get_str(args[0]), (uint32_t)mp_obj_get_int(args[1]),
                             mp_obj_str_get_str(args[2]), mp_obj_str_get_str(args[3])) != 0) {
        ota_raise();
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_ota_dl_installer_obj, 4, 4, mod_ota_dl_installer);

// ota_installer_current(size, sha256) -> whether the installer's partition
// holds that image.
static mp_obj_t mod_ota_installer_current(mp_obj_t size, mp_obj_t sha) {
    return mp_obj_new_bool(moy_installer_current((uint32_t)mp_obj_get_int(size),
                                                 mp_obj_str_get_str(sha)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_ota_installer_current_obj, mod_ota_installer_current);

// ota_installer() -> what the board's installer reads (moy_ota.h's
// MOY_INSTALLER_CARD | _NET), 0 where it has none.
static mp_obj_t mod_ota_installer(void) {
    return MP_OBJ_NEW_SMALL_INT(moy_installer_speaks());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_ota_installer_obj, mod_ota_installer);

// ota_installer_boot(manifest): the installer made the next boot's, handed
// `manifest` (str) to fetch, or none (None); OSError(errno).
static mp_obj_t mod_ota_installer_boot(mp_obj_t manifest) {
    size_t n = 0;
    const char *m = manifest == mp_const_none ? NULL : mp_obj_str_get_data(manifest, &n);
    int rc = moy_installer_boot(m, n);
    if (rc != 0) {
        mp_raise_OSError(-rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_ota_installer_boot_obj, mod_ota_installer_boot);

static mp_obj_t mod_ota_installer_forget(void) {
    moy_installer_forget();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_ota_installer_forget_obj, mod_ota_installer_forget);

static mp_obj_t mod_ota_slot_begin(mp_obj_t size) {
    if (moy_ota_slot_begin((uint32_t)mp_obj_get_int(size)) != 0) {
        ota_raise();
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_ota_slot_begin_obj, mod_ota_slot_begin);

// ota_activate() -> the slot's label, or None (the reason in ota_state).
static mp_obj_t mod_ota_activate(void) {
    char label[24];
    if (moy_ota_activate(label, sizeof(label)) != 0) {
        return mp_const_none;
    }
    return ota_text(label);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_ota_activate_obj, mod_ota_activate);

static mp_obj_t mod_ota_c6_version(void) {
    int v = moy_c6_version != NULL ? moy_c6_version() : -1;
    return v < 0 ? mp_const_none : MP_OBJ_NEW_SMALL_INT(v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_ota_c6_version_obj, mod_ota_c6_version);

// http_open(url, agent, start=None, n=None) -> (handle, status, content_length);
// OSError(errno). With `start` and `n`, the `n` bytes from `start` asked for
// (moy_httpc_open_range): 206 when the server honours it.
static mp_obj_t mod_http_open(size_t n_args, const mp_obj_t *args) {
    int status = 0;
    uint32_t clen = 0;
    const char *url = mp_obj_str_get_str(args[0]), *agent = mp_obj_str_get_str(args[1]);
    int h = n_args > 3 && args[2] != mp_const_none
            ? moy_httpc_open_range(url, agent, (uint32_t)mp_obj_get_int_truncated(args[2]),
                                   (uint32_t)mp_obj_get_int_truncated(args[3]), &status, &clen)
            : moy_httpc_open(url, agent, &status, &clen);
    if (h < 0) {
        mp_raise_OSError(-h);
    }
    mp_obj_t o[3] = {MP_OBJ_NEW_SMALL_INT(h), MP_OBJ_NEW_SMALL_INT(status),
                     mp_obj_new_int_from_uint(clen)};
    return mp_obj_new_tuple(3, o);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_http_open_obj, 2, 4, mod_http_open);

static mp_obj_t mod_http_readinto(mp_obj_t h, mp_obj_t buf) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(buf, &b, MP_BUFFER_WRITE);
    int k = moy_httpc_read(mp_obj_get_int(h), b.buf, b.len);
    if (k < 0) {
        mp_raise_OSError(-k);
    }
    return MP_OBJ_NEW_SMALL_INT(k);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_http_readinto_obj, mod_http_readinto);

#endif // MOY_NET_SERVE

// pw_hash(password, salt) -> the console password's record, "$moy2$ITER$SALT$
// W0$L" (moy_seal.h's THE PASSWORD; runtime/system/ssh_service.py), on every
// port: the shell's passwd, the Zero's setup and provision.sh make it here.
static mp_obj_t mod_pw_hash(mp_obj_t pw, mp_obj_t salt) {
    size_t pn, sn;
    const char *p = mp_obj_str_get_data(pw, &pn);
    const char *s = mp_obj_str_get_data(salt, &sn);
    char out[MOY_SEAL_PW_RECORD];
    int n = moy_seal_pw_record(p, pn, s, sn, MOY_SEAL_PW_ITER, out, sizeof out);
    if (n < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("salt"));
    }
    return mp_obj_new_str(out, (size_t)n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_pw_hash_obj, mod_pw_hash);

static const mp_rom_map_elem_t moy_net_globals_table[] = {
    {MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_net)},
    MOY_FACE_MOY_NET_ROWS
    {MP_ROM_QSTR(MP_QSTR_encode_batch), MP_ROM_PTR(&mod_encode_batch_obj)},
    {MP_ROM_QSTR(MP_QSTR_decode_batch), MP_ROM_PTR(&mod_decode_batch_obj)},
    {MP_ROM_QSTR(MP_QSTR_sync_batch), MP_ROM_PTR(&mod_sync_batch_obj)},
    {MP_ROM_QSTR(MP_QSTR_sync_apply), MP_ROM_PTR(&mod_sync_apply_obj)},
    {MP_ROM_QSTR(MP_QSTR_pw_hash), MP_ROM_PTR(&mod_pw_hash_obj)},
    #if MOY_NET_SERVE
    {MP_ROM_QSTR(MP_QSTR_parse_request), MP_ROM_PTR(&mod_parse_request_obj)},
    {MP_ROM_QSTR(MP_QSTR_query_param), MP_ROM_PTR(&mod_query_param_obj)},
    {MP_ROM_QSTR(MP_QSTR_http_response), MP_ROM_PTR(&mod_http_response_obj)},
    {MP_ROM_QSTR(MP_QSTR_wifi_password), MP_ROM_PTR(&mod_wifi_password_obj)},
    {MP_ROM_QSTR(MP_QSTR_wifi_remember), MP_ROM_PTR(&mod_wifi_remember_obj)},
    {MP_ROM_QSTR(MP_QSTR_web_start), MP_ROM_PTR(&mod_web_start_obj)},
    {MP_ROM_QSTR(MP_QSTR_web_auth), MP_ROM_PTR(&mod_web_auth_obj)},
    {MP_ROM_QSTR(MP_QSTR_web_claim), MP_ROM_PTR(&mod_web_claim_obj)},
    {MP_ROM_QSTR(MP_QSTR_web_keys), MP_ROM_PTR(&mod_web_keys_obj)},
    {MP_ROM_QSTR(MP_QSTR_web_shelf), MP_ROM_PTR(&mod_web_shelf_obj)},
    {MP_ROM_QSTR(MP_QSTR_web_opens), MP_ROM_PTR(&mod_web_opens_obj)},
    {MP_ROM_QSTR(MP_QSTR_web_take), MP_ROM_PTR(&mod_web_take_obj)},
    {MP_ROM_QSTR(MP_QSTR_web_live_asked), MP_ROM_PTR(&mod_web_live_asked_obj)},
    {MP_ROM_QSTR(MP_QSTR_web_pack), MP_ROM_PTR(&mod_web_pack_obj)},
    {MP_ROM_QSTR(MP_QSTR_wc_on), MP_ROM_PTR(&mod_wc_on_obj)},
    {MP_ROM_QSTR(MP_QSTR_wc_state), MP_ROM_PTR(&mod_wc_state_obj)},
    {MP_ROM_QSTR(MP_QSTR_wc_phase), MP_ROM_PTR(&mod_wc_phase_obj)},
    {MP_ROM_QSTR(MP_QSTR_dns_start), MP_ROM_PTR(&mod_dns_start_obj)},
    {MP_ROM_QSTR(MP_QSTR_dns_reply), MP_ROM_PTR(&mod_dns_reply_obj)},
    {MP_ROM_QSTR(MP_QSTR_wc_url), MP_ROM_PTR(&mod_wc_url_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_keys), MP_ROM_PTR(&mod_ota_keys_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_verify), MP_ROM_PTR(&mod_ota_verify_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_verify_digest), MP_ROM_PTR(&mod_ota_verify_digest_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_signed_tail), MP_ROM_PTR(&mod_ota_signed_tail_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_judge), MP_ROM_PTR(&mod_ota_judge_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_layout), MP_ROM_PTR(&mod_ota_layout_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_canonical), MP_ROM_PTR(&mod_ota_canonical_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_canonical_c6), MP_ROM_PTR(&mod_ota_canonical_c6_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_canonical_installer), MP_ROM_PTR(&mod_ota_canonical_installer_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_check), MP_ROM_PTR(&mod_ota_check_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_judge_c6), MP_ROM_PTR(&mod_ota_judge_c6_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_judge_installer), MP_ROM_PTR(&mod_ota_judge_installer_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_dl_begin), MP_ROM_PTR(&mod_ota_dl_begin_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_slot_begin), MP_ROM_PTR(&mod_ota_slot_begin_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_activate), MP_ROM_PTR(&mod_ota_activate_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_dl_file), MP_ROM_PTR(&mod_ota_dl_file_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_dl_installer), MP_ROM_PTR(&mod_ota_dl_installer_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_installer_current), MP_ROM_PTR(&mod_ota_installer_current_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_installer), MP_ROM_PTR(&mod_ota_installer_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_installer_boot), MP_ROM_PTR(&mod_ota_installer_boot_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_installer_forget), MP_ROM_PTR(&mod_ota_installer_forget_obj)},
    {MP_ROM_QSTR(MP_QSTR_ota_c6_version), MP_ROM_PTR(&mod_ota_c6_version_obj)},
    {MP_ROM_QSTR(MP_QSTR_http_open), MP_ROM_PTR(&mod_http_open_obj)},
    {MP_ROM_QSTR(MP_QSTR_http_readinto), MP_ROM_PTR(&mod_http_readinto_obj)},
    #endif
    {MP_ROM_QSTR(MP_QSTR_clock_state), MP_ROM_PTR(&mod_clock_state_obj)},
    {MP_ROM_QSTR(MP_QSTR_clock_server), MP_ROM_PTR(&mod_clock_server_obj)},
    #if defined(MOY_NET_WIFI) && MOY_NET_WIFI
    {MP_ROM_QSTR(MP_QSTR_wifi_on), MP_ROM_PTR(&mod_wifi_on_obj)},
    {MP_ROM_QSTR(MP_QSTR_wifi_connect), MP_ROM_PTR(&mod_wifi_connect_obj)},
    {MP_ROM_QSTR(MP_QSTR_wifi_ap), MP_ROM_PTR(&mod_wifi_ap_obj)},
    {MP_ROM_QSTR(MP_QSTR_wifi_ap_mac), MP_ROM_PTR(&mod_wifi_ap_mac_obj)},
    {MP_ROM_QSTR(MP_QSTR_wifi_mdns), MP_ROM_PTR(&mod_wifi_mdns_obj)},
    {MP_ROM_QSTR(MP_QSTR_wifi_status), MP_ROM_PTR(&mod_wifi_status_obj)},
    {MP_ROM_QSTR(MP_QSTR_wifi_scan), MP_ROM_PTR(&mod_wifi_scan_obj)},
    {MP_ROM_QSTR(MP_QSTR_wifi_mac), MP_ROM_PTR(&mod_wifi_mac_obj)},
    {MP_ROM_QSTR(MP_QSTR_wifi_ps), MP_ROM_PTR(&mod_wifi_ps_obj)},
    #endif
    #if defined(MOY_NET_LINK) && MOY_NET_LINK
    {MP_ROM_QSTR(MP_QSTR_Link), MP_ROM_PTR(&moy_net_link_type)},
    {MP_ROM_QSTR(MP_QSTR_RATE_54M), MP_ROM_INT(WIFI_PHY_RATE_54M)},
    {MP_ROM_QSTR(MP_QSTR_RATE_24M), MP_ROM_INT(WIFI_PHY_RATE_24M)},
    {MP_ROM_QSTR(MP_QSTR_RATE_12M), MP_ROM_INT(WIFI_PHY_RATE_12M)},
    #if defined(MOY_NET_LIVE) && MOY_NET_LIVE
    {MP_ROM_QSTR(MP_QSTR_live_stats), MP_ROM_PTR(&mod_live_stats_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_hint), MP_ROM_PTR(&mod_live_hint_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_mine), MP_ROM_PTR(&mod_live_mine_obj)},
    #ifdef LIVE_SERVE
    {MP_ROM_QSTR(MP_QSTR_live_serve), MP_ROM_PTR(&mod_live_serve_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_prefs), MP_ROM_PTR(&mod_live_prefs_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_report), MP_ROM_PTR(&mod_live_report_obj)},
    #endif
    #endif
    #if defined(MOY_NET_LIVE_PAGE) && MOY_NET_LIVE_PAGE
    {MP_ROM_QSTR(MP_QSTR_live_take), MP_ROM_PTR(&mod_live_take_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_give), MP_ROM_PTR(&mod_live_give_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_open), MP_ROM_PTR(&mod_live_open_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_will), MP_ROM_PTR(&mod_live_will_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_info), MP_ROM_PTR(&mod_live_info_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_kinds), MP_ROM_PTR(&mod_live_kinds_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_devs), MP_ROM_PTR(&mod_live_devs_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_served), MP_ROM_PTR(&mod_live_served_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_report), MP_ROM_PTR(&mod_live_report_page_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_msgs), MP_ROM_PTR(&mod_live_msgs_obj)},
    {MP_ROM_QSTR(MP_QSTR_live_budget), MP_ROM_PTR(&mod_live_budget_obj)},
    #endif
    #endif
};
static MP_DEFINE_CONST_DICT(moy_net_globals, moy_net_globals_table);

const mp_obj_module_t moy_net_module = {
    .base = {&mp_type_module},
    .globals = (mp_obj_dict_t *)&moy_net_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_net, moy_net_module);
