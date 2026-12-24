// moy_play.Match: the kernel's radio link and its lockstep session as a VM
// sees them (moy_match.h). runtime/host/moy_play.py's Match is the same class on
// CPython, method for method and attribute for attribute; there it takes an
// io (the host's tests run two consoles in one process), here the instance is
// the kernel's one over native/moy_net's ring:
//
//   Match(io=None, name="", board="", entropy=0)   OSError where no link
//   start(mac), stop(), announce(cart, state), set_config(cfg|None),
//   offer(cart, now[, seed]) -> bool, poll(now), drain(now, budget), end(),
//   broadcast(b), send_msg(b) -> 0|-1|-2, take_msg() -> bytes|None,
//   port_open(port, from) -> 0|code, port_close(port) -> 0|code,
//   port_send(port, b, now) -> 0|code, port_take(port, cap) -> (mac, bytes)|None|code,
//   port_drops(port), port_sent(port), port_refused(port), port_waiting(port)
//   -> n|-1, ports_open() -> n, port_gather(port, on) -> 0|code,
//   channel_note(now) -> (kind, name, ch)|None,
//   lobby_file(file, size, hash, module), lobby_has(has),
//   action() -> (kind, title, why, file hash)|None, dispatch(mac, msg, now), peers(),
//   candidate(cart, now), begin(index, seed, session, cfg), close(),
//   pending(now), due(now), advance(held[, now]) -> 1|0|-1, resend(),
//   packet(data[, now]) -> bool, tps(now), expand(f16),
//   beam_send(title, what, size, now[, to]), beam_listen(now[, from]), beam_accept(now),
//   beam_refuse(why) -> 0|code, beam_room(), beam_fill(buf, n, now) -> taken,
//   beam_held(), beam_take(buf, now) -> count, beam_end(),
//   beam_info() -> (role, state, why, title, peer, size, done, what, sent,
//   resent, refused, rate, ram)|None
//   attributes: the link's and the session's fields (moy_match.h)
//   seed_of(seed, frame)   the frame's seed (module level)

#include <string.h>

#include "py/obj.h"
#include "py/runtime.h"

#include "moy_match.h"

typedef struct {
    mp_obj_base_t base;
    moy_match_t *m;
} match_obj_t;

static moy_match_t *M(mp_obj_t self) {
    return ((match_obj_t *)MP_OBJ_TO_PTR(self))->m;
}

static uint32_t now_of(mp_obj_t o) {
    return (uint32_t)mp_obj_get_int_truncated(o);
}

static mp_obj_t str_of(const char *s) {
    return mp_obj_new_str(s, strlen(s));
}

static mp_obj_t match_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw,
                               const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 0, 4, false);
    if (n_args > 0 && args[0] != mp_const_none) {
        mp_raise_ValueError(MP_ERROR_TEXT("Match: a board's link is the kernel's"));
    }
    const char *name = n_args > 1 ? mp_obj_str_get_str(args[1]) : "";
    const char *board = n_args > 2 ? mp_obj_str_get_str(args[2]) : "";
    uint32_t ent = n_args > 3 ? (uint32_t)mp_obj_get_int_truncated(args[3]) : 0u;
    moy_match_t *m = moy_match_kernel_make(name, board, ent);
    if (m == NULL) {
        mp_raise_OSError(19);           // ENODEV: no link in this image
    }
    match_obj_t *o = mp_obj_malloc(match_obj_t, type);
    o->m = m;
    return MP_OBJ_FROM_PTR(o);
}

static mp_obj_t mt_start(mp_obj_t self, mp_obj_t mac) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(mac, &b, MP_BUFFER_READ);
    uint8_t m6[6] = {0};
    memcpy(m6, b.buf, b.len < 6 ? b.len : 6);
    moy_match_start(M(self), m6);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_start_obj, mt_start);

static mp_obj_t mt_stop(mp_obj_t self) {
    moy_match_stop(M(self));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_stop_obj, mt_stop);

static mp_obj_t mt_announce(mp_obj_t self, mp_obj_t cart, mp_obj_t state) {
    moy_match_announce(M(self), mp_obj_str_get_str(cart), mp_obj_get_int(state));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mt_announce_obj, mt_announce);

static mp_obj_t mt_set_config(mp_obj_t self, mp_obj_t cfg) {
    moy_match_set_config(M(self), cfg == mp_const_none ? NULL : mp_obj_str_get_str(cfg));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_set_config_obj, mt_set_config);

static mp_obj_t mt_set_rate(size_t n, const mp_obj_t *a) {
    moy_match_set_rate(M(a[0]), mp_obj_get_int(a[1]), n > 2 && mp_obj_is_true(a[2]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_set_rate_obj, 2, 3, mt_set_rate);

static mp_obj_t mt_rate(mp_obj_t self, mp_obj_t hz) {
    moy_lockstep_rate(M(self), mp_obj_get_int(hz));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_rate_obj, mt_rate);

static mp_obj_t mt_lobby_host(size_t n, const mp_obj_t *a) {
    (void)n;
    return mp_obj_new_bool(moy_match_lobby_host(
        M(a[0]), mp_obj_str_get_str(a[1]), mp_obj_str_get_str(a[2]),
        (uint32_t)mp_obj_get_int_truncated(a[3]),
        (uint32_t)mp_obj_get_int_truncated(a[4]), now_of(a[5])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_lobby_host_obj, 6, 6, mt_lobby_host);

static mp_obj_t mt_lobby_join(size_t n, const mp_obj_t *a) {
    (void)n;
    mp_buffer_info_t mac;
    mp_get_buffer_raise(a[1], &mac, MP_BUFFER_READ);
    uint8_t m6[6] = {0};
    memcpy(m6, mac.buf, mac.len < 6 ? mac.len : 6);
    return mp_obj_new_bool(moy_match_lobby_join(
        M(a[0]), m6, (uint32_t)mp_obj_get_int_truncated(a[2]),
        mp_obj_str_get_str(a[3]), mp_obj_str_get_str(a[4]),
        (uint32_t)mp_obj_get_int_truncated(a[5]),
        (uint8_t)mp_obj_get_int(a[6]), now_of(a[7])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_lobby_join_obj, 8, 8, mt_lobby_join);

static mp_obj_t mt_lobby_ready(mp_obj_t self, mp_obj_t ready) {
    moy_match_lobby_ready(M(self), mp_obj_is_true(ready));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_lobby_ready_obj, mt_lobby_ready);

static mp_obj_t mt_lobby_file(size_t n, const mp_obj_t *a) {
    (void)n;
    uint8_t h[MOY_MATCH_FILE_HASH] = {0};
    mp_buffer_info_t hb;
    if (mp_get_buffer(a[3], &hb, MP_BUFFER_READ)) {
        memcpy(h, hb.buf, hb.len < sizeof(h) ? hb.len : sizeof(h));
    }
    moy_match_lobby_file(M(a[0]), a[1] == mp_const_none ? NULL : mp_obj_str_get_str(a[1]),
                         (uint32_t)mp_obj_get_int_truncated(a[2]), h,
                         (uint32_t)mp_obj_get_int_truncated(a[4]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_lobby_file_obj, 5, 5, mt_lobby_file);

static mp_obj_t mt_lobby_has(mp_obj_t self, mp_obj_t has) {
    moy_match_lobby_has(M(self), mp_obj_is_true(has));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_lobby_has_obj, mt_lobby_has);

static mp_obj_t mt_lobby_start(size_t n, const mp_obj_t *a) {
    bool has = n > 2 && a[2] != mp_const_none;
    return mp_obj_new_bool(moy_match_lobby_start(
        M(a[0]), now_of(a[1]), has,
        has ? (uint32_t)mp_obj_get_int_truncated(a[2]) : 0u));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_lobby_start_obj, 2, 3, mt_lobby_start);

static mp_obj_t mt_lobby_back(mp_obj_t self) {
    moy_match_lobby_back(M(self));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_lobby_back_obj, mt_lobby_back);

// lobby_leave([module]): `module` true when the guest leaves over its module.
static mp_obj_t mt_lobby_leave(size_t n, const mp_obj_t *a) {
    moy_match_lobby_leave(M(a[0]), n > 1 && mp_obj_is_true(a[1]) ? MOY_LEAVE_MODULE
                                                                 : MOY_LEAVE_PLAIN);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_lobby_leave_obj, 1, 2, mt_lobby_leave);

// goodbye() -> bytes: what stopping would say now (moy_match_goodbye).
static mp_obj_t mt_goodbye(mp_obj_t self) {
    uint8_t buf[MOY_MATCH_GOODBYE_MAX];
    return mp_obj_new_bytes(buf, moy_match_goodbye(M(self), buf, sizeof(buf)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_goodbye_obj, mt_goodbye);

static mp_obj_t mt_lobby_info(mp_obj_t self) {
    const moy_lobby_t *l = &M(self)->lobby;
    if (l->role == MOY_LOBBY_NONE) {
        return mp_const_none;
    }
    mp_obj_t t[21] = {
        MP_OBJ_NEW_SMALL_INT(l->role), mp_obj_new_int_from_uint(l->id),
        mp_obj_new_bytes(l->host_mac, 6), mp_obj_new_bytes(l->guest_mac, 6),
        mp_obj_new_bool(l->has_guest), mp_obj_new_bool(l->guest_ready),
        mp_obj_new_bool(l->joined), mp_obj_new_bool(l->closed),
        mp_obj_new_bool(l->full), str_of(l->host_name), str_of(l->guest_name),
        str_of(l->note), str_of(l->cart_id),
        mp_obj_new_int_from_uint(l->cart_version), MP_OBJ_NEW_SMALL_INT(l->host_ch),
        str_of(l->file), mp_obj_new_int_from_uint(l->file_size),
        mp_obj_new_bytes(l->file_hash, MOY_MATCH_FILE_HASH), mp_obj_new_bool(l->file_has),
        mp_obj_new_bool(l->file_want), mp_obj_new_int_from_uint(l->file_module),
    };
    return mp_obj_new_tuple(21, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_lobby_info_obj, mt_lobby_info);

static mp_obj_t mt_pause(mp_obj_t self, mp_obj_t on) {
    moy_lockstep_pause(M(self), mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_pause_obj, mt_pause);

static mp_obj_t mt_poll(mp_obj_t self, mp_obj_t now) {
    return MP_OBJ_NEW_SMALL_INT(moy_match_poll(M(self), now_of(now)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_poll_obj, mt_poll);

static mp_obj_t mt_drain(mp_obj_t self, mp_obj_t now, mp_obj_t budget) {
    return MP_OBJ_NEW_SMALL_INT(moy_match_drain_input(M(self), now_of(now),
                                                      mp_obj_get_int(budget)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(mt_drain_obj, mt_drain);

// end([why]): drop the match, its BYE saying `why` (MOY_MATCH_BYE_*).
static mp_obj_t mt_end(size_t n, const mp_obj_t *a) {
    moy_match_end_why(M(a[0]), n > 1 ? (uint8_t)mp_obj_get_int(a[1]) : MOY_MATCH_BYE_LEFT);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_end_obj, 1, 2, mt_end);

static mp_obj_t mt_broadcast(mp_obj_t self, mp_obj_t data) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(data, &b, MP_BUFFER_READ);
    return mp_obj_new_bool(moy_match_broadcast(M(self), b.buf, b.len));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_broadcast_obj, mt_broadcast);

static mp_obj_t mt_send_msg(mp_obj_t self, mp_obj_t data) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(data, &b, MP_BUFFER_READ);
    return MP_OBJ_NEW_SMALL_INT(moy_match_send_msg(M(self), b.buf, b.len));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_send_msg_obj, mt_send_msg);

static mp_obj_t mt_take_msg(mp_obj_t self) {
    uint8_t buf[MOY_MATCH_FRAME];
    int n = moy_match_take_msg(M(self), buf, sizeof(buf));
    return n < 0 ? mp_const_none : mp_obj_new_bytes(buf, (size_t)n);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_take_msg_obj, mt_take_msg);

static uint16_t port_arg(mp_obj_t o) {
    mp_int_t p = mp_obj_get_int(o);
    return p > 0 && p <= 0xFFFF ? (uint16_t)p : 0;
}

static mp_obj_t mt_port_open(mp_obj_t self, mp_obj_t port, mp_obj_t from) {
    return MP_OBJ_NEW_SMALL_INT(moy_match_port_open(M(self), port_arg(port),
                                                    mp_obj_get_int(from)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(mt_port_open_obj, mt_port_open);

static mp_obj_t mt_port_close(mp_obj_t self, mp_obj_t port) {
    return MP_OBJ_NEW_SMALL_INT(moy_match_port_close(M(self), port_arg(port)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_port_close_obj, mt_port_close);

static mp_obj_t mt_port_send(size_t n, const mp_obj_t *a) {
    (void)n;
    mp_buffer_info_t b;
    mp_get_buffer_raise(a[2], &b, MP_BUFFER_READ);
    return MP_OBJ_NEW_SMALL_INT(moy_match_port_send(M(a[0]), port_arg(a[1]), b.buf, b.len,
                                                    now_of(a[3])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_port_send_obj, 4, 4, mt_port_send);

static mp_obj_t mt_port_take(mp_obj_t self, mp_obj_t port, mp_obj_t cap) {
    uint8_t mac[6], buf[MOY_MATCH_MSG_MAX];
    mp_int_t c = mp_obj_get_int(cap);
    size_t room = c < 0 ? 0u : (c > MOY_MATCH_MSG_MAX ? MOY_MATCH_MSG_MAX : (size_t)c);
    int n = moy_match_port_take(M(self), port_arg(port), mac, buf, room);
    if (n == -1) {
        return mp_const_none;
    }
    if (n < 0) {
        return MP_OBJ_NEW_SMALL_INT(n);
    }
    mp_obj_t t[2] = {mp_obj_new_bytes(mac, 6), mp_obj_new_bytes(buf, (size_t)n)};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_3(mt_port_take_obj, mt_port_take);

static mp_obj_t mt_port_drops(mp_obj_t self, mp_obj_t port) {
    return mp_obj_new_int(moy_match_port_drops(M(self), port_arg(port)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_port_drops_obj, mt_port_drops);

static mp_obj_t mt_port_sent(mp_obj_t self, mp_obj_t port) {
    return mp_obj_new_int(moy_match_port_sent(M(self), port_arg(port)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_port_sent_obj, mt_port_sent);

static mp_obj_t mt_port_refused(mp_obj_t self, mp_obj_t port) {
    return mp_obj_new_int(moy_match_port_refused(M(self), port_arg(port)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_port_refused_obj, mt_port_refused);

static mp_obj_t mt_port_waiting(mp_obj_t self, mp_obj_t port) {
    return MP_OBJ_NEW_SMALL_INT(moy_match_port_waiting(M(self), port_arg(port)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_port_waiting_obj, mt_port_waiting);

static mp_obj_t mt_ports_open(mp_obj_t self) {
    return MP_OBJ_NEW_SMALL_INT(moy_match_ports_open(M(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_ports_open_obj, mt_ports_open);

static mp_obj_t mt_port_gather(mp_obj_t self, mp_obj_t port, mp_obj_t on) {
    return MP_OBJ_NEW_SMALL_INT(moy_match_port_gather(M(self), port_arg(port),
                                                      mp_obj_is_true(on)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(mt_port_gather_obj, mt_port_gather);

static mp_obj_t mt_channel_note(mp_obj_t self, mp_obj_t now) {
    char name[24];
    int ch = 0;
    int kind = moy_match_channel_note(M(self), now_of(now), name,
                                      sizeof(name), &ch);
    if (kind == 0) {
        return mp_const_none;
    }
    mp_obj_t t[3] = {MP_OBJ_NEW_SMALL_INT(kind), mp_obj_new_str(name, strlen(name)),
                     MP_OBJ_NEW_SMALL_INT(ch)};
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_channel_note_obj, mt_channel_note);

static mp_obj_t mt_action(mp_obj_t self) {
    char cart[MOY_MATCH_CART + 1];
    char why[48];
    uint8_t hash[MOY_MATCH_START_HASH];
    int a = moy_match_action_file(M(self), cart, sizeof(cart), why, sizeof(why), hash);
    if (a == MOY_MATCH_ACT_NONE) {
        return mp_const_none;
    }
    mp_obj_t t[4] = {MP_OBJ_NEW_SMALL_INT(a), str_of(cart), str_of(why),
                     mp_obj_new_bytes(hash, sizeof(hash))};
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_action_obj, mt_action);

static mp_obj_t mt_dispatch(size_t n, const mp_obj_t *a) {
    mp_buffer_info_t mac, msg;
    mp_get_buffer_raise(a[1], &mac, MP_BUFFER_READ);
    mp_get_buffer_raise(a[2], &msg, MP_BUFFER_READ);
    uint8_t m6[6] = {0};
    memcpy(m6, mac.buf, mac.len < 6 ? mac.len : 6);
    bool has_rssi = n > 4 && a[4] != mp_const_none;
    int8_t rssi = has_rssi ? (int8_t)mp_obj_get_int(a[4]) : 0;
    moy_match_dispatch_rssi(M(a[0]), m6, msg.buf, msg.len, now_of(a[3]), has_rssi, rssi);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_dispatch_obj, 4, 5, mt_dispatch);

// A MAC argument as six bytes into `out`: `out`, or NULL for None.
static const uint8_t *mac_or_null(mp_obj_t o, uint8_t out[6]) {
    if (o == mp_const_none) {
        return NULL;
    }
    mp_buffer_info_t b;
    mp_get_buffer_raise(o, &b, MP_BUFFER_READ);
    memset(out, 0, 6);
    memcpy(out, b.buf, b.len < 6 ? b.len : 6);
    return out;
}

static mp_obj_t mt_beam_send(size_t n, const mp_obj_t *a) {
    uint8_t m6[6];
    return MP_OBJ_NEW_SMALL_INT(moy_match_beam_send_to(
        M(a[0]), n > 5 ? mac_or_null(a[5], m6) : NULL, mp_obj_str_get_str(a[1]),
        (uint8_t)mp_obj_get_int(a[2]), (uint32_t)mp_obj_get_int_truncated(a[3]),
        now_of(a[4])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_beam_send_obj, 5, 6, mt_beam_send);

static mp_obj_t mt_beam_room(mp_obj_t self) {
    return mp_obj_new_int_from_uint(moy_match_beam_room(M(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_beam_room_obj, mt_beam_room);

// fill(buf, n, now): the first `n` bytes of `buf` offered; the count taken.
static mp_obj_t mt_beam_fill(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t b;
    mp_get_buffer_raise(a[1], &b, MP_BUFFER_READ);
    mp_int_t k = mp_obj_get_int(a[2]);
    size_t len = k < 0 ? 0u : (size_t)k > b.len ? b.len : (size_t)k;
    return MP_OBJ_NEW_SMALL_INT(moy_match_beam_fill(M(a[0]), b.buf, len, now_of(a[3])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_beam_fill_obj, 4, 4, mt_beam_fill);

static mp_obj_t mt_beam_listen(size_t n, const mp_obj_t *a) {
    uint8_t m6[6];
    return MP_OBJ_NEW_SMALL_INT(moy_match_beam_listen_from(
        M(a[0]), n > 2 ? mac_or_null(a[2], m6) : NULL, now_of(a[1])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_beam_listen_obj, 2, 3, mt_beam_listen);

static mp_obj_t mt_beam_accept(mp_obj_t self, mp_obj_t now) {
    return MP_OBJ_NEW_SMALL_INT(moy_match_beam_accept(M(self), now_of(now)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_beam_accept_obj, mt_beam_accept);

static mp_obj_t mt_beam_refuse(mp_obj_t self, mp_obj_t why) {
    return MP_OBJ_NEW_SMALL_INT(moy_match_beam_refuse(M(self), (uint8_t)mp_obj_get_int(why)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_beam_refuse_obj, mt_beam_refuse);

static mp_obj_t mt_beam_held(mp_obj_t self) {
    return mp_obj_new_int_from_uint(moy_match_beam_held(M(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_beam_held_obj, mt_beam_held);

// take(buf, now): the next bytes held, into `buf` (writable): the count.
static mp_obj_t mt_beam_take(mp_obj_t self, mp_obj_t data, mp_obj_t now) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(data, &b, MP_BUFFER_WRITE);
    return MP_OBJ_NEW_SMALL_INT(moy_match_beam_take(M(self), b.buf, b.len, now_of(now)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(mt_beam_take_obj, mt_beam_take);

static mp_obj_t mt_beam_end(mp_obj_t self) {
    moy_match_beam_end(M(self));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_beam_end_obj, mt_beam_end);

static mp_obj_t mt_beam_info(mp_obj_t self) {
    moy_match_beam_info_t i;
    if (!moy_match_beam_info(M(self), &i)) {
        return mp_const_none;
    }
    mp_obj_t t[13] = {
        MP_OBJ_NEW_SMALL_INT(i.role), MP_OBJ_NEW_SMALL_INT(i.state), MP_OBJ_NEW_SMALL_INT(i.why),
        str_of(i.title), str_of(i.peer), mp_obj_new_int_from_uint(i.size),
        mp_obj_new_int_from_uint(i.done), MP_OBJ_NEW_SMALL_INT(i.what),
        mp_obj_new_int_from_uint(i.sent), mp_obj_new_int_from_uint(i.resent),
        mp_obj_new_int_from_uint(i.refused), mp_obj_new_int_from_uint(i.rate),
        mp_obj_new_int_from_uint(i.ram),
    };
    return mp_obj_new_tuple(13, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_beam_info_obj, mt_beam_info);

static mp_obj_t peer_tuple(const moy_match_peer_t *p) {
    mp_obj_t t[15] = {
        mp_obj_new_bytes(p->mac, 6), str_of(p->name), str_of(p->board), str_of(p->cart),
        MP_OBJ_NEW_SMALL_INT(p->state), mp_obj_new_int_from_uint(p->seen),
        str_of(p->cart_id), mp_obj_new_int_from_uint(p->cart_version),
        mp_obj_new_int_from_uint(p->lobby_id), mp_obj_new_int_from_uint(p->cart_size),
        MP_OBJ_NEW_SMALL_INT(p->have), MP_OBJ_NEW_SMALL_INT(p->want),
        MP_OBJ_NEW_SMALL_INT(p->proto),
        p->has_rssi ? MP_OBJ_NEW_SMALL_INT(p->rssi) : mp_const_none,
        MP_OBJ_NEW_SMALL_INT(p->ch),
    };
    return mp_obj_new_tuple(15, t);
}

static mp_obj_t mt_peers(mp_obj_t self) {
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (int i = 0;; i++) {
        const moy_match_peer_t *p = moy_match_peer_at(M(self), i);
        if (p == NULL) {
            break;
        }
        mp_obj_list_append(out, peer_tuple(p));
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_peers_obj, mt_peers);

static mp_obj_t mt_begin(size_t n, const mp_obj_t *a) {
    (void)n;
    return mp_obj_new_bool(moy_lockstep_begin(
        M(a[0]), mp_obj_get_int(a[1]), (uint32_t)mp_obj_get_int_truncated(a[2]),
        (uint8_t)mp_obj_get_int(a[3]),
        a[4] == mp_const_none ? NULL : mp_obj_str_get_str(a[4])) == 0);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_begin_obj, 5, 5, mt_begin);

static mp_obj_t mt_close(mp_obj_t self) {
    moy_lockstep_close(M(self));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_close_obj, mt_close);

static mp_obj_t mt_pending(mp_obj_t self, mp_obj_t now) {
    return mp_obj_new_bool(moy_lockstep_pending(M(self), now_of(now)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_pending_obj, mt_pending);

static mp_obj_t mt_due(mp_obj_t self, mp_obj_t now) {
    return mp_obj_new_bool(moy_lockstep_due(M(self), now_of(now)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_due_obj, mt_due);

static mp_obj_t mt_advance(size_t n, const mp_obj_t *a) {
    bool timed = n > 2 && a[2] != mp_const_none;
    return MP_OBJ_NEW_SMALL_INT(moy_lockstep_advance(
        M(a[0]), (uint16_t)mp_obj_get_int(a[1]), timed ? now_of(a[2]) : 0u, timed));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_advance_obj, 2, 3, mt_advance);

static mp_obj_t mt_hold(mp_obj_t self) {
    return MP_OBJ_NEW_SMALL_INT(moy_lockstep_hold(M(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_hold_obj, mt_hold);

static mp_obj_t mt_choose(mp_obj_t self, mp_obj_t index) {
    moy_lockstep_choose(M(self), mp_obj_get_int(index));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_choose_obj, mt_choose);

static mp_obj_t mt_gate(mp_obj_t self, mp_obj_t now, mp_obj_t due) {
    return mp_obj_new_bool(moy_lockstep_gate(M(self), now_of(now), mp_obj_is_true(due)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(mt_gate_obj, mt_gate);

static mp_obj_t mt_resend(mp_obj_t self) {
    moy_lockstep_resend(M(self));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_resend_obj, mt_resend);

static mp_obj_t mt_packet(size_t n, const mp_obj_t *a) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(a[1], &b, MP_BUFFER_READ);
    bool timed = n > 2 && a[2] != mp_const_none;
    return mp_obj_new_bool(moy_lockstep_packet(M(a[0]), b.buf, b.len,
                                               timed ? now_of(a[2]) : 0u, timed));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mt_packet_obj, 2, 3, mt_packet);

static mp_obj_t mt_hz_at(mp_obj_t self, mp_obj_t f) {
    return MP_OBJ_NEW_SMALL_INT(moy_lockstep_hz_at(M(self), (int32_t)mp_obj_get_int(f)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_hz_at_obj, mt_hz_at);

static mp_obj_t mt_ms(mp_obj_t self, mp_obj_t f) {
    return mp_obj_new_int(moy_lockstep_ms(M(self), (int32_t)mp_obj_get_int(f)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_ms_obj, mt_ms);

static mp_obj_t mt_world_check(mp_obj_t self, mp_obj_t on) {
    moy_match_world_check(M(self), mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_world_check_obj, mt_world_check);

static mp_obj_t mt_tree(mp_obj_t self, mp_obj_t ticks, mp_obj_t digest) {
    moy_lockstep_tree(M(self), mp_obj_get_int(ticks), (uint32_t)mp_obj_get_int_truncated(digest));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(mt_tree_obj, mt_tree);

static mp_obj_t mt_world_due(mp_obj_t self) {
    return mp_obj_new_bool(moy_lockstep_world_due(M(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mt_world_due_obj, mt_world_due);

// The tier's world digest for the checkpoint about to be stamped: the bytes
// (a str or a buffer) hashed here, so a Python tier never hashes by hand.
static mp_obj_t mt_world(mp_obj_t self, mp_obj_t data) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(data, &b, MP_BUFFER_READ);
    uint32_t d = moy_lockstep_hash(MOY_LOCKSTEP_HASH0, b.buf, b.len);
    moy_lockstep_world(M(self), M(self)->s.frame, d ? d : 1u);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_world_obj, mt_world);

static mp_obj_t mt_told(mp_obj_t self, mp_obj_t ticks, mp_obj_t digest) {
    return mp_obj_new_bool(moy_lockstep_told(M(self), mp_obj_get_int(ticks),
                                             (uint32_t)mp_obj_get_int_truncated(digest)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(mt_told_obj, mt_told);

static mp_obj_t mt_tps(mp_obj_t self, mp_obj_t now) {
    return mp_obj_new_int_from_uint(moy_lockstep_tps(M(self), now_of(now)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_tps_obj, mt_tps);

static mp_obj_t mt_expand(mp_obj_t self, mp_obj_t f16) {
    return mp_obj_new_int(moy_lockstep_expand(M(self), (uint32_t)mp_obj_get_int(f16)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mt_expand_obj, mt_expand);

static void match_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    if (dest[0] != MP_OBJ_NULL) {
        return;                         // read-only on a board
    }
    const moy_match_t *m = M(self_in);
    const moy_lockstep_t *s = &m->s;
    switch (attr) {
        case MP_QSTR_active: dest[0] = mp_obj_new_bool(m->active); return;
        case MP_QSTR_state: dest[0] = MP_OBJ_NEW_SMALL_INT(m->state); return;
        case MP_QSTR_rx: dest[0] = mp_obj_new_int_from_uint(m->rx); return;
        case MP_QSTR_tx: dest[0] = mp_obj_new_int_from_uint(m->tx); return;
        case MP_QSTR_drops: dest[0] = mp_obj_new_int_from_uint(m->drops); return;
        case MP_QSTR_recovers: dest[0] = mp_obj_new_int_from_uint(m->recovers); return;
        case MP_QSTR_ch: dest[0] = MP_OBJ_NEW_SMALL_INT(m->ch); return;
        case MP_QSTR_pinned: dest[0] = mp_obj_new_bool(m->pinned); return;
        case MP_QSTR_session_id: dest[0] = MP_OBJ_NEW_SMALL_INT(m->session_id); return;
        case MP_QSTR_start_len: dest[0] = MP_OBJ_NEW_SMALL_INT(m->start_len); return;
        case MP_QSTR_cart: dest[0] = str_of(m->cart); return;
        case MP_QSTR_error: dest[0] = str_of(m->error); return;
        case MP_QSTR_mac: dest[0] = mp_obj_new_bytes(m->mac, 6); return;
        case MP_QSTR_live: dest[0] = mp_obj_new_bool(s->live); return;
        case MP_QSTR_index: dest[0] = MP_OBJ_NEW_SMALL_INT(s->index); return;
        case MP_QSTR_seed: dest[0] = mp_obj_new_int_from_uint(s->seed); return;
        case MP_QSTR_session: dest[0] = MP_OBJ_NEW_SMALL_INT(s->session); return;
        case MP_QSTR_tick_ms: dest[0] = MP_OBJ_NEW_SMALL_INT(s->tick_ms); return;
        case MP_QSTR_tick_hz: dest[0] = MP_OBJ_NEW_SMALL_INT(s->tick_hz); return;
        case MP_QSTR_delay_max: dest[0] = MP_OBJ_NEW_SMALL_INT(s->delay_max); return;
        case MP_QSTR_peer_margin:
            dest[0] = s->peer_margin == 255 ? mp_const_none : MP_OBJ_NEW_SMALL_INT(s->peer_margin);
            return;
        case MP_QSTR_step_from:
            dest[0] = s->step_hz == 0 ? mp_const_none : mp_obj_new_int(s->step_from);
            return;
        case MP_QSTR_raises: dest[0] = mp_obj_new_int_from_uint(s->raises); return;
        case MP_QSTR_lowers: dest[0] = mp_obj_new_int_from_uint(s->lowers); return;
        case MP_QSTR_frame: dest[0] = mp_obj_new_int(s->frame); return;
        case MP_QSTR_delay: dest[0] = MP_OBJ_NEW_SMALL_INT(s->delay); return;
        case MP_QSTR_redundancy: dest[0] = MP_OBJ_NEW_SMALL_INT(s->redundancy); return;
        case MP_QSTR_stalls: dest[0] = mp_obj_new_int_from_uint(s->stalls); return;
        case MP_QSTR_stall_ticks: dest[0] = mp_obj_new_int_from_uint(s->stall_ticks); return;
        case MP_QSTR_late_ms: dest[0] = mp_obj_new_int_from_uint(s->late_ms); return;
        case MP_QSTR_stall_ms: dest[0] = mp_obj_new_int_from_uint(s->stall_ms); return;
        case MP_QSTR_slew_ms: dest[0] = mp_obj_new_int(s->slew_ms); return;
        case MP_QSTR_packets_in: dest[0] = mp_obj_new_int_from_uint(s->packets_in); return;
        case MP_QSTR_packets_out: dest[0] = mp_obj_new_int_from_uint(s->packets_out); return;
        case MP_QSTR_waiting: dest[0] = mp_obj_new_bool(s->waiting); return;
        case MP_QSTR_dead: dest[0] = mp_obj_new_bool(s->dead); return;
        case MP_QSTR_local_paused: dest[0] = mp_obj_new_bool(s->local_paused); return;
        case MP_QSTR_peer_paused: dest[0] = mp_obj_new_bool(s->peer_paused); return;
        case MP_QSTR_lobby_role: dest[0] = MP_OBJ_NEW_SMALL_INT(m->lobby.role); return;
        case MP_QSTR_lobby_id: dest[0] = mp_obj_new_int_from_uint(m->lobby.id); return;
        case MP_QSTR_last_peer_frame: dest[0] = mp_obj_new_int(s->last_peer_frame); return;
        case MP_QSTR_peer_need: dest[0] = mp_obj_new_int(s->peer_need); return;
        case MP_QSTR_frame_seed: dest[0] = mp_obj_new_int_from_uint(s->frame_seed); return;
        case MP_QSTR_world_check: dest[0] = mp_obj_new_bool(m->world_check); return;
        case MP_QSTR_desync: dest[0] = mp_obj_new_int(s->desync); return;
        case MP_QSTR_desync_kind: dest[0] = MP_OBJ_NEW_SMALL_INT(s->desync_kind); return;
        case MP_QSTR_checks: dest[0] = mp_obj_new_int_from_uint(s->checks); return;
        case MP_QSTR_config:
            dest[0] = s->config[0] ? str_of(s->config) : mp_const_none;
            return;
        case MP_QSTR_m_ema:
            dest[0] = s->has_ema ? mp_obj_new_float((mp_float_t)s->m_ema) : mp_const_none;
            return;
        case MP_QSTR_choice: {
            mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(s->choice[0]), MP_OBJ_NEW_SMALL_INT(s->choice[1])};
            dest[0] = mp_obj_new_tuple(2, t);
            return;
        }
        case MP_QSTR_held:
        case MP_QSTR_pressed: {
            const uint16_t *b = attr == MP_QSTR_held ? s->held : s->pressed;
            mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(b[0]), MP_OBJ_NEW_SMALL_INT(b[1])};
            dest[0] = mp_obj_new_tuple(2, t);
            return;
        }
        default:
            dest[1] = MP_OBJ_SENTINEL;  // the locals dict's methods
            return;
    }
}

static const mp_rom_map_elem_t match_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&mt_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&mt_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_announce), MP_ROM_PTR(&mt_announce_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_config), MP_ROM_PTR(&mt_set_config_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_rate), MP_ROM_PTR(&mt_set_rate_obj) },
    { MP_ROM_QSTR(MP_QSTR_rate), MP_ROM_PTR(&mt_rate_obj) },
    { MP_ROM_QSTR(MP_QSTR_lobby_host), MP_ROM_PTR(&mt_lobby_host_obj) },
    { MP_ROM_QSTR(MP_QSTR_lobby_join), MP_ROM_PTR(&mt_lobby_join_obj) },
    { MP_ROM_QSTR(MP_QSTR_lobby_ready), MP_ROM_PTR(&mt_lobby_ready_obj) },
    { MP_ROM_QSTR(MP_QSTR_lobby_start), MP_ROM_PTR(&mt_lobby_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_lobby_file), MP_ROM_PTR(&mt_lobby_file_obj) },
    { MP_ROM_QSTR(MP_QSTR_lobby_has), MP_ROM_PTR(&mt_lobby_has_obj) },
    { MP_ROM_QSTR(MP_QSTR_lobby_back), MP_ROM_PTR(&mt_lobby_back_obj) },
    { MP_ROM_QSTR(MP_QSTR_lobby_leave), MP_ROM_PTR(&mt_lobby_leave_obj) },
    { MP_ROM_QSTR(MP_QSTR_goodbye), MP_ROM_PTR(&mt_goodbye_obj) },
    { MP_ROM_QSTR(MP_QSTR_lobby_info), MP_ROM_PTR(&mt_lobby_info_obj) },
    { MP_ROM_QSTR(MP_QSTR_pause), MP_ROM_PTR(&mt_pause_obj) },
    { MP_ROM_QSTR(MP_QSTR_poll), MP_ROM_PTR(&mt_poll_obj) },
    { MP_ROM_QSTR(MP_QSTR_drain), MP_ROM_PTR(&mt_drain_obj) },
    { MP_ROM_QSTR(MP_QSTR_end), MP_ROM_PTR(&mt_end_obj) },
    { MP_ROM_QSTR(MP_QSTR_broadcast), MP_ROM_PTR(&mt_broadcast_obj) },
    { MP_ROM_QSTR(MP_QSTR_send_msg), MP_ROM_PTR(&mt_send_msg_obj) },
    { MP_ROM_QSTR(MP_QSTR_take_msg), MP_ROM_PTR(&mt_take_msg_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_open), MP_ROM_PTR(&mt_port_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_close), MP_ROM_PTR(&mt_port_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_send), MP_ROM_PTR(&mt_port_send_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_take), MP_ROM_PTR(&mt_port_take_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_drops), MP_ROM_PTR(&mt_port_drops_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_sent), MP_ROM_PTR(&mt_port_sent_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_refused), MP_ROM_PTR(&mt_port_refused_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_waiting), MP_ROM_PTR(&mt_port_waiting_obj) },
    { MP_ROM_QSTR(MP_QSTR_ports_open), MP_ROM_PTR(&mt_ports_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_channel_note), MP_ROM_PTR(&mt_channel_note_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_gather), MP_ROM_PTR(&mt_port_gather_obj) },
    { MP_ROM_QSTR(MP_QSTR_action), MP_ROM_PTR(&mt_action_obj) },
    { MP_ROM_QSTR(MP_QSTR_dispatch), MP_ROM_PTR(&mt_dispatch_obj) },
    { MP_ROM_QSTR(MP_QSTR_peers), MP_ROM_PTR(&mt_peers_obj) },
    { MP_ROM_QSTR(MP_QSTR_begin), MP_ROM_PTR(&mt_begin_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&mt_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_pending), MP_ROM_PTR(&mt_pending_obj) },
    { MP_ROM_QSTR(MP_QSTR_due), MP_ROM_PTR(&mt_due_obj) },
    { MP_ROM_QSTR(MP_QSTR_advance), MP_ROM_PTR(&mt_advance_obj) },
    { MP_ROM_QSTR(MP_QSTR_hold), MP_ROM_PTR(&mt_hold_obj) },
    { MP_ROM_QSTR(MP_QSTR_choose), MP_ROM_PTR(&mt_choose_obj) },
    { MP_ROM_QSTR(MP_QSTR_resend), MP_ROM_PTR(&mt_resend_obj) },
    { MP_ROM_QSTR(MP_QSTR_packet), MP_ROM_PTR(&mt_packet_obj) },
    { MP_ROM_QSTR(MP_QSTR_tps), MP_ROM_PTR(&mt_tps_obj) },
    { MP_ROM_QSTR(MP_QSTR_tree), MP_ROM_PTR(&mt_tree_obj) },
    { MP_ROM_QSTR(MP_QSTR_world_due), MP_ROM_PTR(&mt_world_due_obj) },
    { MP_ROM_QSTR(MP_QSTR_arm_worlds), MP_ROM_PTR(&mt_world_check_obj) },
    { MP_ROM_QSTR(MP_QSTR_hz_at), MP_ROM_PTR(&mt_hz_at_obj) },
    { MP_ROM_QSTR(MP_QSTR_gate), MP_ROM_PTR(&mt_gate_obj) },
    { MP_ROM_QSTR(MP_QSTR_ms), MP_ROM_PTR(&mt_ms_obj) },
    { MP_ROM_QSTR(MP_QSTR_world), MP_ROM_PTR(&mt_world_obj) },
    { MP_ROM_QSTR(MP_QSTR_told), MP_ROM_PTR(&mt_told_obj) },
    { MP_ROM_QSTR(MP_QSTR_expand), MP_ROM_PTR(&mt_expand_obj) },
    { MP_ROM_QSTR(MP_QSTR_beam_send), MP_ROM_PTR(&mt_beam_send_obj) },
    { MP_ROM_QSTR(MP_QSTR_beam_room), MP_ROM_PTR(&mt_beam_room_obj) },
    { MP_ROM_QSTR(MP_QSTR_beam_fill), MP_ROM_PTR(&mt_beam_fill_obj) },
    { MP_ROM_QSTR(MP_QSTR_beam_listen), MP_ROM_PTR(&mt_beam_listen_obj) },
    { MP_ROM_QSTR(MP_QSTR_beam_accept), MP_ROM_PTR(&mt_beam_accept_obj) },
    { MP_ROM_QSTR(MP_QSTR_beam_refuse), MP_ROM_PTR(&mt_beam_refuse_obj) },
    { MP_ROM_QSTR(MP_QSTR_beam_held), MP_ROM_PTR(&mt_beam_held_obj) },
    { MP_ROM_QSTR(MP_QSTR_beam_take), MP_ROM_PTR(&mt_beam_take_obj) },
    { MP_ROM_QSTR(MP_QSTR_beam_end), MP_ROM_PTR(&mt_beam_end_obj) },
    { MP_ROM_QSTR(MP_QSTR_beam_info), MP_ROM_PTR(&mt_beam_info_obj) },
};
static MP_DEFINE_CONST_DICT(match_locals, match_locals_table);

MP_DEFINE_CONST_OBJ_TYPE(
    moy_play_match_type, MP_QSTR_Match, MP_TYPE_FLAG_NONE,
    make_new, match_make_new,
    attr, match_attr,
    locals_dict, &match_locals);

static mp_obj_t mod_seed_of(mp_obj_t seed, mp_obj_t frame) {
    return mp_obj_new_int_from_uint(moy_lockstep_seed_of(
        (uint32_t)mp_obj_get_int_truncated(seed), (int32_t)mp_obj_get_int(frame)));
}
MP_DEFINE_CONST_FUN_OBJ_2(moy_play_seed_of_obj, mod_seed_of);
