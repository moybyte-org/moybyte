// A Lua program's device objects (moy_app_lua_dev.h has the contract). It
// compiles to nothing in a build without the Lua VM's headers, as
// moy_app_lua.c does.

#if defined(__has_include)
#if __has_include("lua.h")

// A build without a device's driver leaves the device's functions unused.
#pragma GCC diagnostic ignored "-Wunused-function"

#include <stdio.h>
#include <string.h>

#include "lauxlib.h"
#include "lua.h"

#include "moy_app_lua_dev.h"
#include "moy_app_rows.h"
#include "moy_dev.h"
#include "moy_dev_kinds.h"
#include "moy_lora.h"           // MOY_LORA_STACK

#pragma weak moy_dev_here

#define OPEN MOY_T_MOYBYTE_DEV_OPEN
#define CLOSE MOY_T_MOYBYTE_DEV_CLOSE
#define READ MOY_T_MOYBYTE_DEV_READ
#define WRITE MOY_T_MOYBYTE_DEV_WRITE
#define XFER MOY_T_MOYBYTE_DEV_XFER
#define SET MOY_T_MOYBYTE_DEV_SET
#define GET MOY_T_MOYBYTE_DEV_GET

// What two calls answer with nothing opened: weak, as their drivers are.
uint32_t moy_leds_count(void);
int moy_fetch_tls(void);
#pragma weak moy_leds_count
#pragma weak moy_fetch_tls

// One call of an object. `op` and `words` are its row's in native/os_calls.json
// (the `devices` there has the notation), `then` its answer.
typedef struct {
    const char *name;
    char op;
    const char *words, *then;
    lua_CFunction fn;           // the call's own function, NULL: l_call
} call_t;

typedef struct {
    const char *name, *cfg;     // the device and what its handle opens with
    const call_t *calls;
    size_t n;
    const char *constants;      // its numbers by name, NAME=n split on |
} face_t;

// Every function of an object holds its row and the object's state, a table:
// [1] the handle, the rest its functions'.
#define ROW lua_upvalueindex(1)
#define ST lua_upvalueindex(2)

static int32_t put(lua_State *L, int row, int32_t h, const void *d, size_t n) {
    const uint8_t *ans;
    int32_t r = moy_app_lua_dev(L, row, h, d, n, NULL, 0, 0, &ans);
    lua_pop(L, 1);
    return r;
}

static int32_t number(lua_State *L, int32_t h, const char *what, int32_t *v) {
    const uint8_t *a;
    int32_t r = moy_app_lua_dev(L, GET, h, what, strlen(what), NULL, 0, 4, &a);
    if (r >= 0) {
        *v = (int32_t)((uint32_t)a[0] | (uint32_t)a[1] << 8 | (uint32_t)a[2] << 16
                       | (uint32_t)a[3] << 24);
    }
    lua_pop(L, 1);
    return r;
}

static int32_t opened(lua_State *L) {
    lua_rawgeti(L, ST, 1);
    int32_t h = (int32_t)lua_tointeger(L, -1);
    lua_pop(L, 1);
    return h;
}

static int32_t open_as(lua_State *L, const face_t *f, const char *cfg, size_t n) {
    const uint8_t *ans;
    int32_t h = moy_app_lua_dev(L, OPEN, 0, f->name, strlen(f->name), cfg, n, 0, &ans);
    lua_pop(L, 1);
    return h;
}

// The state's face, under [2] as a light userdata.
static const face_t *face(lua_State *L) {
    lua_rawgeti(L, ST, 2);
    const face_t *f = lua_touserdata(L, -1);
    lua_pop(L, 1);
    return f;
}

// The object's handle, opened at its first call.
static int32_t handle(lua_State *L) {
    int32_t h = opened(L);
    if (h > 0) {
        return h;
    }
    const face_t *f = face(L);
    h = open_as(L, f, f->cfg, strlen(f->cfg));
    if (h > 0) {
        lua_pushinteger(L, h);
        lua_rawseti(L, ST, 1);
    }
    return h;
}

static int yes(lua_State *L, int32_t r) {
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    lua_pushboolean(L, 1);
    return 1;
}

static void add_hex(luaL_Buffer *b, const uint8_t *p, size_t n) {
    static const char D[] = "0123456789abcdef";
    for (size_t i = 0; i < n; i++) {
        luaL_addchar(b, D[p[i] >> 4]);
        luaL_addchar(b, D[p[i] & 15u]);
    }
}

// The text argument `i` into a word: 1, or 0 for one a word cannot hold (a
// space or a control character would end it), which goes in as %xx where `esc`.
static int add_text(lua_State *L, luaL_Buffer *b, int i, int esc) {
    size_t n;
    const char *s = luaL_checklstring(L, i, &n);
    for (size_t k = 0; k < n; k++) {
        uint8_t c = (uint8_t)s[k];
        if (c > ' ' && c != 127 && !(esc && c == '%')) {
            luaL_addchar(b, (char)c);
        } else if (esc) {
            luaL_addchar(b, '%');
            add_hex(b, &c, 1);
        } else {
            return 0;
        }
    }
    return 1;
}

// The call's words made of its arguments, pushed as a string, NULL for a text
// no word holds; the argument that is its bytes in *data, its capacity in
// *cap.
static const char *words(lua_State *L, const call_t *c, size_t *n, int *data, int32_t *cap) {
    luaL_Buffer b;
    int arg = 0, good = 1;
    lua_settop(L, 9);
    luaL_buffinit(L, &b);
    for (const char *p = c->words; *p; p++) {
        if (*p != '%') {
            luaL_addchar(&b, *p);
            continue;
        }
        char k = *++p, t[16];
        lua_Integer d = 0;
        int opt = 0;
        for (; p[1] >= '0' && p[1] <= '9'; p++, opt = 1) {
            d = d * 10 + (p[1] - '0');
        }
        const char *dt = p + 2;         // a text's default, in braces
        size_t dn = p[1] == '{' ? strcspn(dt, "}") : 0;
        p += dn ? dn + 2 : 0;
        if (dn && lua_isnoneornil(L, arg + 1)) {
            luaL_addlstring(&b, dt, dn);
            arg++;
            continue;
        }
        size_t len;
        const uint8_t *q;
        switch (arg++, k) {
            case 'D': case 'T':
                *data = arg;
                break;
            case 't': case 'n':         // written after the open (l_http_open)
                luaL_optlstring(L, arg, "", &len);
                snprintf(t, sizeof t, "%u", (unsigned)len);
                luaL_addstring(&b, t);
                break;
            case 'c':
                d = opt ? luaL_optinteger(L, arg, d) : luaL_checkinteger(L, arg);
                luaL_argcheck(L, d > 0 && d <= (64 << 20), arg, "a capacity");
                *cap = (int32_t)d;
                break;
            case 'b':
                luaL_addchar(&b, (opt && lua_isnil(L, arg) ? d != 0 : lua_toboolean(L, arg))
                                 ? '1' : '0');
                break;
            case 'x':
                snprintf(t, sizeof t, "%06x", (unsigned)luaL_checkinteger(L, arg) & 0xffffffu);
                luaL_addstring(&b, t);
                break;
            case 'h':
                q = (const uint8_t *)(opt ? luaL_optlstring(L, arg, "", &len)
                                          : luaL_checklstring(L, arg, &len));
                add_hex(&b, q, len);
                break;
            case 'u':
                if (lua_type(L, arg) == LUA_TNUMBER) {
                    snprintf(t, sizeof t, "%04x", (unsigned)luaL_checkinteger(L, arg));
                    luaL_addstring(&b, t);
                    break;
                }
                // fallthrough
            case 's': case 'e':
                good &= add_text(L, &b, arg, k == 'e');
                break;
            default:
                d = opt ? luaL_optinteger(L, arg, d) : luaL_checkinteger(L, arg);
                snprintf(t, sizeof t, "%d", (int)d);
                luaL_addstring(&b, t);
                break;
        }
    }
    luaL_pushresult(&b);
    const char *w = lua_tolstring(L, -1, n);
    return good ? w : NULL;
}

// Each number `t` names pushed, `/4` a quarter: how many answers with the
// `pushed` before them, or the refusal of one.
static int numbers(lua_State *L, int32_t h, const char *t, int pushed) {
    for (; *t; pushed++) {
        char what[12];
        size_t k = strcspn(t, ",/");
        int32_t v = 0, r;
        memcpy(what, t, k);
        what[k] = '\0';
        if ((r = number(L, h, what, &v)) < 0) {
            return moy_app_lua_refuse(L, r);
        }
        if (t[k] == '/') {
            lua_pushnumber(L, (lua_Number)v / 4);
            k += 2u;
        } else {
            lua_pushinteger(L, v);
        }
        t += k + (t[k] == ',');
    }
    return pushed;
}

// A call that is its words on the handle:
//   S  the words set: true
//   F  the same, false where the device answers there is none
//   P  the same, true then too
//   W  the words set, then the bytes written: true
//   R  the words set where there are any, then a read: the bytes, and each
//      number of `then` (`/4` a quarter), nil for none where `then` has any
//   G  the number the words name, as `then` says: i a number, b a yes or no,
//      and with ? the answer where the device is not open: nil, and 0 for i0
//   Q  the numbers of `then` (none: itself) where the number the words name
//      is not 0, else nil, as where the device is not open
//   O  opens it: the number `then` names, or true
//   C  gives it back: true
//   N  a handle of its own, opened with the words
static void wake_off(lua_State *L);

static int l_call(lua_State *L) {
    const call_t *c = lua_touserdata(L, ROW);
    size_t n;
    int data = 0;
    int32_t cap = 0, r, v = 0;
    const char *w = words(L, c, &n, &data, &cap);
    if (w == NULL) {
        return moy_app_lua_refuse(L, MOY_DEV_EBAD);
    }
    if (c->op == 'N') {
        r = open_as(L, face(L), w, n);
        if (r < 0) {
            return moy_app_lua_refuse(L, r);
        }
        lua_pushinteger(L, r);
        return 1;
    }
    if (c->op == 'C') {
        r = opened(L);
        if (r > 0) {
            r = put(L, CLOSE, r, NULL, 0);
        }
        wake_off(L);                // and all the object kept but its face
        lua_pushnil(L);
        while (lua_next(L, ST)) {
            lua_pop(L, 1);
            lua_pushvalue(L, -1);
            if (!lua_isinteger(L, -1) || lua_tointeger(L, -1) != 2) {
                lua_pushnil(L);
                lua_rawset(L, ST);
            } else {
                lua_pop(L, 1);
            }
        }
        return yes(L, r);
    }
    int closed = ((c->op == 'Q' && c->then != NULL) || (c->op == 'G' && c->then[1] == '?')) && opened(L) <= 0;
    int32_t h = closed ? 0 : handle(L);
    if (h < 0) {
        return moy_app_lua_refuse(L, h);
    }
    if (c->op == 'G' || c->op == 'O') {
        const char *what = c->op == 'G' ? w : c->then;
        if (what == NULL) {
            return yes(L, 0);
        }
        if (!closed && (r = number(L, h, what, &v)) < 0) {
            return moy_app_lua_refuse(L, r);
        }
        if (c->op == 'G' && c->then[0] == 'b') {
            lua_pushboolean(L, v != 0);
        } else if (closed && c->then[2] != '0') {
            lua_pushnil(L);
        } else {
            lua_pushinteger(L, v);
        }
        return 1;
    }
    if (c->op == 'Q') {
        if (!closed && (r = number(L, h, w, &v)) < 0) {
            return moy_app_lua_refuse(L, r);
        }
        if (v == 0) {
            lua_pushnil(L);
            return 1;
        }
        if (c->then == NULL) {
            lua_pushinteger(L, v);
            return 1;
        }
        return numbers(L, h, c->then, 0);
    }
    r = n ? put(L, SET, h, w, n) : 0;
    if (c->op == 'W' && r >= 0) {
        size_t dn;
        const char *d = luaL_checklstring(L, data, &dn);
        r = put(L, WRITE, h, d, dn);
    }
    if (c->op == 'F' && r == MOY_DEV_EABSENT) {
        lua_pushboolean(L, 0);
        return 1;
    }
    if (c->op == 'P' && r == MOY_DEV_EABSENT) {
        r = 0;
    }
    if (c->op != 'R' || r < 0) {
        return yes(L, r);
    }
    const uint8_t *ans;
    r = moy_app_lua_dev(L, READ, h, NULL, 0, NULL, 0, cap, &ans);
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    if (r == 0 && c->then != NULL) {
        lua_pushnil(L);
        return 1;
    }
    lua_pushlstring(L, (const char *)ans, (size_t)r);
    return c->then != NULL ? numbers(L, h, c->then, 1) : 1;
}

// -- events ----------------------------------------------------------------------------

// The object's wake (moybyte.on's) given up, if it has one.
static void wake_off(lua_State *L) {
    if (lua_getfield(L, ST, "on") != LUA_TNIL) {
        lua_getglobal(L, "moybyte");
        lua_getfield(L, -1, "cancel");
        lua_pushvalue(L, -3);
        lua_call(L, 1, 0);
        lua_pushnil(L);
        lua_setfield(L, ST, "on");
        lua_pop(L, 1);
    }
    lua_pop(L, 1);
}

// moybyte.on(name, the function on the stack's top) in place of the object's
// wake: the wake, or what moybyte.on refused.
static int wake_on(lua_State *L, const char *name) {
    int fn = lua_gettop(L);
    wake_off(L);
    lua_getglobal(L, "moybyte");
    lua_getfield(L, -1, "on");
    lua_pushstring(L, name);
    lua_pushvalue(L, fn);
    lua_call(L, 2, 2);
    lua_pushvalue(L, -2);
    lua_setfield(L, ST, "on");
    return 2;
}

// What follows a handler that was called last. A handler is called with a continuation, lua_callk, wherever
// a wake calls one: a service's may then wait on a console call (moycore_svc.c's l_console).
static int told(lua_State *L, int status, lua_KContext k) {
    (void)L, (void)status, (void)k;
    return 0;
}

// The message "lora" (its sender, event, n, rssi, snr * 4): fn(event, n, rssi,
// snr).
static int lora_heard(lua_State *L) {
    lua_settop(L, 5);
    lua_getfield(L, ST, "fn");
    lua_replace(L, 1);
    lua_pushnumber(L, luaL_optnumber(L, 5, 0) / 4);
    lua_replace(L, 5);
    lua_callk(L, 4, 0, 0, told);
    return 0;
}

static int l_leds_count(lua_State *L) {
    lua_pushinteger(L, moy_leds_count != NULL ? (lua_Integer)moy_leds_count() : 0);
    return 1;
}

// show({rgb, ...}): a frame, a colour a light from the first.
static int l_leds_show(lua_State *L) {
    luaL_checktype(L, 1, LUA_TTABLE);
    int32_t h = handle(L);
    if (h < 0) {
        return moy_app_lua_refuse(L, h);
    }
    luaL_Buffer b;
    luaL_buffinit(L, &b);
    lua_Integer n = (lua_Integer)lua_rawlen(L, 1);
    for (lua_Integer i = 1; i <= n; i++) {
        lua_rawgeti(L, 1, i);
        lua_Integer c = luaL_checkinteger(L, -1);
        lua_pop(L, 1);
        luaL_addchar(&b, (char)(c >> 16));
        luaL_addchar(&b, (char)(c >> 8));
        luaL_addchar(&b, (char)c);
    }
    luaL_pushresult(&b);
    size_t len;
    const char *d = lua_tolstring(L, -1, &len);
    return yes(L, put(L, WRITE, h, d, len));
}

// -- records: ble's and usb's events ---------------------------------------------------

#define HEAD 12                 // a record's head: event, n (u16), a, b (i32)
#define CAP 1280                // a read's room: the largest record and more
#define KEPT 16                 // the notifications kept for notified()

static uint32_t le(const uint8_t *p, int n) {
    uint32_t v = 0;
    while (n-- > 0) {
        v = v << 8 | p[n];
    }
    return v;
}

// The state's table under `key`, made where it has none: pushed.
static void kept(lua_State *L, const char *key) {
    if (lua_getfield(L, ST, key) != LUA_TTABLE) {
        lua_pop(L, 1);
        lua_newtable(L);
        lua_pushvalue(L, -1);
        lua_setfield(L, ST, key);
    }
}

static void item_int(lua_State *L, int i, lua_Integer v) {
    lua_pushinteger(L, v);
    lua_rawseti(L, -2, i);
}

static void item_text(lua_State *L, int i, const void *p, size_t n) {
    lua_pushlstring(L, p, n);
    lua_rawseti(L, -2, i);
}

// ble's: a device by its place in the driver's list, the value read last, the
// notifications not taken yet.
static void ble_keep(lua_State *L, uint32_t ev, int32_t a, int32_t b, const uint8_t *p, size_t n) {
    if (ev == 1 && n >= 6) {
        char t[18];
        snprintf(t, sizeof t, "%02x:%02x:%02x:%02x:%02x:%02x", p[0], p[1], p[2], p[3], p[4],
                 p[5]);
        kept(L, "devs");
        lua_createtable(L, 3, 0);
        item_text(L, 1, t, 17);
        item_int(L, 2, b);
        item_text(L, 3, p + 6, n - 6);
        lua_rawseti(L, -2, a + 1);
        lua_pop(L, 1);
    } else if (ev == 6 && b == 0) {
        lua_pushlstring(L, (const char *)p, n);
        lua_setfield(L, ST, "value");
    } else if (ev == 8) {
        kept(L, "notes");
        lua_Integer k = (lua_Integer)lua_rawlen(L, -1);
        if (k < KEPT) {
            lua_createtable(L, 2, 0);
            item_text(L, 1, p, n);
            item_int(L, 2, a);
            lua_rawseti(L, -2, k + 1);
        }
        lua_pop(L, 1);
    }
}

// usb's: what is plugged in, each device's last report, and the newest bytes
// it sent that read() has not taken, by address.
typedef struct {
    uint32_t at, n;
    uint8_t b[4096];
} usb_rx_t;

static void usb_keep(lua_State *L, uint32_t ev, int32_t a, int32_t b, const uint8_t *p, size_t n) {
    static const char *const BY[] = { "devs", "reports", "data" };
    (void)b;
    for (int i = 0; i < 3; i++) {
        kept(L, BY[i]);
    }
    int data = lua_gettop(L);
    if (ev == 1 && n >= 6) {
        lua_createtable(L, 6, 0);
        item_int(L, 1, a);
        item_int(L, 2, p[0]);
        item_int(L, 3, p[1]);
        item_int(L, 4, (lua_Integer)le(p + 2, 2));
        item_int(L, 5, (lua_Integer)le(p + 4, 2));
        item_text(L, 6, p + 6, n - 6);
        lua_rawseti(L, data - 2, a);
    } else if (ev == 2) {
        for (int i = 0; i < 3; i++) {
            lua_pushnil(L);
            lua_rawseti(L, data - i, a);
        }
    } else if (ev == 3) {
        lua_pushlstring(L, (const char *)p, n);
        lua_rawseti(L, data - 1, a);
    } else if (ev == 4) {
        lua_rawgeti(L, data, a);
        usb_rx_t *d = lua_touserdata(L, -1);
        if (d == NULL) {
            d = lua_newuserdatauv(L, sizeof *d, 0);
            d->at = d->n = 0;
            lua_rawseti(L, data, a);
        }
        for (size_t i = 0; i < n; i++) {
            d->b[(d->at + d->n) % sizeof d->b] = p[i];
            if (d->n < sizeof d->b) {
                d->n++;
            } else {
                d->at++;                    // the oldest goes
            }
        }
    }
    lua_settop(L, data - 3);
}

typedef void keep_fn(lua_State *L, uint32_t ev, int32_t a, int32_t b, const uint8_t *p, size_t n);

// The function on(fn) keeps, called with the `n` numbers of `v`; `k` goes on at `at` where it waited.
static void tell(lua_State *L, const int32_t *v, int n, lua_KContext at, lua_KFunction k) {
    if (lua_getfield(L, ST, "fn") != LUA_TFUNCTION) {
        lua_pop(L, 1);
        return;
    }
    for (int i = 0; i < n; i++) {
        lua_pushinteger(L, v[i]);
    }
    lua_callk(L, n, 0, at, k);
}

// The record at `p`: its three numbers into `v`, itself kept: its length.
static int32_t keep_one(lua_State *L, keep_fn *keep, const uint8_t *p, int32_t v[3]) {
    size_t n = le(p + 2, 2);
    v[0] = (int32_t)le(p, 2);
    v[1] = (int32_t)le(p + 4, 4);
    v[2] = (int32_t)le(p + 8, 4);
    keep(L, (uint32_t)v[0], v[1], v[2], p + HEAD, n);
    return HEAD + (int32_t)n;
}

// Every record waiting on the object's handle kept: 0, or the read's refusal.
static int32_t drain(lua_State *L, keep_fn *keep) {
    for (;;) {
        int32_t h = opened(L), r;
        const uint8_t *p;
        if (h <= 0 || (r = moy_app_lua_dev(L, READ, h, NULL, 0, NULL, 0, CAP, &p)) == 0) {
            return 0;
        }
        for (int32_t at = 0; at < r;) {
            int32_t v[3];
            at += keep_one(L, keep, p + at, v);
        }
        lua_pop(L, 1);
        if (r < 0) {
            return r;
        }
    }
}

static keep_fn *keeper(lua_State *L) {
    return face(L)->name[0] == 'b' ? ble_keep : usb_keep;
}

// What waits kept, ahead of a call that answers from it: with on(fn) the wake
// brings it, in its order.
static int32_t catch_up(lua_State *L) {
    int32_t h = handle(L);
    int on = lua_getfield(L, ST, "fn") != LUA_TNIL;
    lua_pop(L, 1);
    return h < 0 ? h : on ? 0 : drain(L, keeper(L));
}

// Each record kept and told from byte `at` on of the read on the stack: what it read, where, how many bytes.
static int rec_told(lua_State *L, int status, lua_KContext at) {
    (void)status;
    keep_fn *keep = keeper(L);
    for (;; at = 0) {
        const uint8_t *p = lua_touserdata(L, 2);
        for (int32_t v[3], r = (int32_t)lua_tointeger(L, 3); at < r;) {
            at += keep_one(L, keep, p + at, v);
            tell(L, v, 3, at, rec_told);
        }
        lua_settop(L, 0);
        int32_t h = opened(L), r;
        if (h <= 0 || (r = moy_app_lua_dev(L, READ, h, NULL, 0, NULL, 0, CAP, &p)) <= 0) {
            return 0;
        }
        lua_pushlightuserdata(L, (void *)p);
        lua_pushinteger(L, r);
    }
}

static int l_rec_wake(lua_State *L) {
    lua_settop(L, 0);
    return rec_told(L, LUA_OK, 0);
}

// ble.devices(), usb.devices(): what the records named, in the list's order.
static int l_rec_devices(lua_State *L) {
    int32_t r = catch_up(L);
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    lua_newtable(L);
    kept(L, "devs");
    for (lua_Integer i = 1, k = 0; i < 256; i++) {
        if (lua_rawgeti(L, -1, i) == LUA_TTABLE) {
            lua_rawseti(L, -3, ++k);
        } else {
            lua_pop(L, 1);
        }
    }
    lua_pop(L, 1);
    return 1;
}

static int l_ble_scan(lua_State *L) {
    lua_pushnil(L);
    lua_setfield(L, ST, "devs");
    return l_call(L);
}

static int l_ble_value(lua_State *L) {
    int32_t r = catch_up(L);
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    if (lua_getfield(L, ST, "value") == LUA_TNIL) {
        lua_pushliteral(L, "");
    }
    return 1;
}

// The oldest notification: its bytes and its handle, nil for none.
static int l_ble_notified(lua_State *L) {
    int32_t r = catch_up(L);
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    kept(L, "notes");
    int t = lua_gettop(L);
    lua_Integer n = (lua_Integer)lua_rawlen(L, t);
    if (lua_rawgeti(L, t, 1) == LUA_TNIL) {
        return 1;
    }
    for (lua_Integer i = 1; i <= n; i++) {
        lua_rawgeti(L, t, i + 1);
        lua_rawseti(L, t, i);
    }
    lua_rawgeti(L, -1, 1);
    lua_rawgeti(L, -2, 2);
    return 2;
}

// usb.report(addr) the device's latest report; usb.read(addr[, cap]) the
// oldest of the bytes it sent.
static int l_usb_report(lua_State *L) {
    lua_Integer a = luaL_checkinteger(L, 1);
    int32_t r = catch_up(L);
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    kept(L, "reports");
    if (lua_rawgeti(L, -1, a) == LUA_TNIL) {
        lua_pushliteral(L, "");
    }
    return 1;
}

static int l_usb_read(lua_State *L) {
    lua_Integer a = luaL_checkinteger(L, 1);
    lua_Integer cap = luaL_optinteger(L, 2, 4096);
    luaL_argcheck(L, cap > 0, 2, "a capacity");
    int32_t r = catch_up(L);
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    kept(L, "data");
    lua_rawgeti(L, -1, a);
    usb_rx_t *d = lua_touserdata(L, -1);
    size_t n = d == NULL ? 0u : cap < (lua_Integer)d->n ? (size_t)cap : d->n;
    luaL_Buffer b;
    char *o = luaL_buffinitsize(L, &b, n);
    for (size_t i = 0; i < n; i++) {
        o[i] = (char)d->b[(d->at + i) % sizeof d->b];
    }
    if (n > 0) {
        d->at += (uint32_t)n;
        d->n -= (uint32_t)n;
    }
    luaL_pushresultsize(&b, n);
    return 1;
}

// -- midi ------------------------------------------------------------------------------

// uart, usb, ble: a port, its transport kept (1, 2, 3, the row's `then`).
static int l_midi_open(lua_State *L) {
    int k = l_call(L);
    if (k == 1) {
        kept(L, "ports");
        lua_pushvalue(L, -2);
        lua_pushinteger(L, ((const call_t *)lua_touserdata(L, ROW))->then[0] - '0');
        lua_rawset(L, -3);
        lua_pop(L, 1);
    }
    return k;
}

// The messages from byte `i` on of the read on the stack's top (its port, what it read, where, how many
// bytes), then those of the ports under it.
static int midi_told(lua_State *L, int status, lua_KContext i) {
    (void)status;
    for (;; i = 0) {
        int32_t v[4] = { (int32_t)lua_tointeger(L, -4) }, n = (int32_t)lua_tointeger(L, -1);
        const uint8_t *p = lua_touserdata(L, -2);
        while (i + 3 <= n) {
            v[1] = p[i];
            v[2] = p[i + 1];
            v[3] = p[i + 2];
            i += 3;
            tell(L, v, 4, i, midi_told);
        }
        lua_pop(L, 4);
        if (lua_gettop(L) < 2) {
            return 0;
        }
        n = moy_app_lua_dev(L, READ, (int32_t)lua_tointeger(L, -1), NULL, 0, NULL, 0, 240, &p);
        lua_pushlightuserdata(L, (void *)p);
        lua_pushinteger(L, n);
    }
}

// Each port's messages, 3 bytes each: fn(port, status, data1, data2), which
// may open and close ports.
static int l_midi_wake(lua_State *L) {
    lua_settop(L, 0);
    kept(L, "ports");
    for (lua_pushnil(L); lua_next(L, 1);) {
        lua_pop(L, 1);
        lua_pushvalue(L, -1);       // the ports from 2 on, the last the key
    }
    lua_settop(L, lua_gettop(L) + 4);       // no read yet
    return midi_told(L, LUA_OK, 0);
}

// The list of {port, transport, unit}.
static int l_midi_ports(lua_State *L) {
    lua_newtable(L);
    int out = lua_gettop(L);
    kept(L, "ports");
    lua_Integer k = 0;
    for (lua_pushnil(L); lua_next(L, -2);) {
        int32_t v = 0;
        lua_Integer way = lua_tointeger(L, -1);
        number(L, (int32_t)lua_tointeger(L, -2), "unit", &v);
        lua_createtable(L, 3, 0);
        item_int(L, 1, lua_tointeger(L, -3));
        item_int(L, 2, way);
        item_int(L, 3, v);
        lua_rawseti(L, out, ++k);
        lua_pop(L, 1);
    }
    lua_settop(L, out);
    return 1;
}

static int32_t midi_port(lua_State *L) {
    int32_t h = (int32_t)luaL_checkinteger(L, 1);
    kept(L, "ports");
    int has = lua_rawgeti(L, -1, h) != LUA_TNIL;
    lua_pop(L, 2);
    return has ? h : MOY_DEV_EABSENT;
}

static int l_midi_state(lua_State *L) {
    static const char *const STEP[] = { "connecting", "finding", "ready", "failed", "gone" };
    int32_t v = 0, h = midi_port(L), r = h < 0 ? h : number(L, h, "step", &v);
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    lua_pushstring(L, v >= 0 && v < 5 ? STEP[v] : "gone");
    return 1;
}

static int l_midi_send(lua_State *L) {
    size_t n;
    const char *d = luaL_checklstring(L, 2, &n);
    int32_t h = midi_port(L);
    return yes(L, h < 0 ? h : put(L, WRITE, h, d, n));
}

// close([port]): the port, or every one.
static int l_midi_close(lua_State *L) {
    int one = !lua_isnoneornil(L, 1);
    int32_t h = one ? midi_port(L) : 0;
    if (h < 0) {
        return moy_app_lua_refuse(L, h);
    }
    kept(L, "ports");
    int t = lua_gettop(L);
    for (lua_pushnil(L); lua_next(L, t);) {
        lua_pop(L, 1);
        int32_t k = (int32_t)lua_tointeger(L, -1);
        if (!one || k == h) {
            put(L, CLOSE, k, NULL, 0);
            lua_pushvalue(L, -1);
            lua_pushnil(L);
            lua_rawset(L, t);
        }
    }
    return yes(L, 0);
}

// on(fn): the device's message wakes `heard`, whose state has fn. A function
// a kind of device, so an image without the device has none of its code.
static int listen(lua_State *L, lua_CFunction heard, int32_t h) {
    luaL_checktype(L, 1, LUA_TFUNCTION);
    lua_settop(L, 1);
    if (h < 0) {
        return moy_app_lua_refuse(L, h);
    }
    lua_pushvalue(L, 1);
    lua_setfield(L, ST, "fn");
    lua_pushnil(L);
    lua_pushvalue(L, ST);
    lua_pushcclosure(L, heard, 2);
    return wake_on(L, face(L)->name);
}

static int l_lora_on(lua_State *L) {
    return listen(L, lora_heard, handle(L));
}

static int l_rec_on(lua_State *L) {
    return listen(L, l_rec_wake, handle(L));
}

static int l_midi_on(lua_State *L) {
    return listen(L, l_midi_wake, 0);
}

// -- media -----------------------------------------------------------------------------

static const char *const PLAY[] = { "idle", "opening", "playing", "ended", "failed" };

static void field(lua_State *L, const char *k, lua_Integer v) {
    lua_pushinteger(L, v);
    lua_setfield(L, -2, k);
}

// What plays, a table; nil for nothing.
static int l_media_now(lua_State *L) {
    static const char *const NUMBERS[] = { "entry", "entries", "rate", "channels", "kbps",
                                           "volume", "err", "at", "len" };
    static const char *const TEXTS[] = { "title", "artist", "station", "src" };
    int32_t h = handle(L), v = 0;
    if (h < 0) {
        return moy_app_lua_refuse(L, h);
    }
    const uint8_t *p;
    int32_t n = moy_app_lua_dev(L, READ, h, NULL, 0, NULL, 0, 2048, &p);
    if (n < 0) {
        return moy_app_lua_refuse(L, n);
    }
    if (n == 0) {
        lua_pushnil(L);
        return 1;
    }
    lua_newtable(L);
    for (int i = 0; i < 4 && n > 0; i++) {
        const uint8_t *e = memchr(p, '\n', (size_t)n);
        size_t k = e != NULL ? (size_t)(e - p) : (size_t)n;
        lua_pushlstring(L, (const char *)p, k);
        lua_setfield(L, -2, TEXTS[i]);
        n -= (int32_t)k + 1;
        p += k + 1;
    }
    for (size_t i = 0; i < sizeof NUMBERS / sizeof NUMBERS[0]; i++) {
        number(L, h, NUMBERS[i], &v);
        field(L, NUMBERS[i], v);
    }
    number(L, h, "paused", &v);
    lua_pushboolean(L, v != 0);
    lua_setfield(L, -2, "paused");
    number(L, h, "state", &v);
    lua_pushstring(L, PLAY[v >= 0 && v < 5 ? v : 0]);
    lua_setfield(L, -2, "state");
    return 1;
}

// How the last run ended, {state, err}; nil before any.
static int l_media_last(lua_State *L) {
    int32_t h = handle(L), v = 0;
    if (h < 0) {
        return moy_app_lua_refuse(L, h);
    }
    if (number(L, h, "last", &v) < 0) {
        lua_pushnil(L);
        return 1;
    }
    lua_newtable(L);
    lua_pushstring(L, PLAY[v >= 0 && v < 5 ? v : 0]);
    lua_setfield(L, -2, "state");
    number(L, h, "last_err", &v);
    field(L, "err", v);
    return 1;
}

// volume([v]): the level, set first where given; nil while nothing runs.
static int l_media_volume(lua_State *L) {
    int32_t h = handle(L), v = 0;
    if (h < 0) {
        return moy_app_lua_refuse(L, h);
    }
    if (!lua_isnoneornil(L, 1)) {
        char t[32];
        int n = snprintf(t, sizeof t, "volume=%d", (int)luaL_checkinteger(L, 1));
        int32_t r = put(L, SET, h, t, (size_t)n);
        if (r < 0 && r != MOY_DEV_EABSENT) {
            return moy_app_lua_refuse(L, r);
        }
    }
    number(L, h, "state", &v);
    if (v == 0) {
        lua_pushnil(L);
        return 1;
    }
    number(L, h, "volume", &v);
    lua_pushinteger(L, v);
    return 1;
}

// A song's seconds, title and artist.
static int l_media_probe(lua_State *L) {
    size_t n;
    const char *s = luaL_checklstring(L, 1, &n);
    int32_t h = handle(L);
    if (h < 0) {
        return moy_app_lua_refuse(L, h);
    }
    const uint8_t *p;
    int32_t r = moy_app_lua_dev(L, XFER, h, s, n, NULL, 0, 1024, &p);
    if (r < 4) {
        return moy_app_lua_refuse(L, r < 0 ? r : MOY_DEV_EIO);
    }
    const uint8_t *e = memchr(p + 4, '\n', (size_t)r - 4u);
    size_t k = e != NULL ? (size_t)(e - (p + 4)) : (size_t)r - 4u;
    lua_pushinteger(L, (lua_Integer)le(p, 4));
    lua_pushlstring(L, (const char *)p + 4, k);
    lua_pushlstring(L, (const char *)p + 5 + k, e != NULL ? (size_t)r - 5u - k : 0u);
    return 3;
}

// -- the house ---------------------------------------------------------------------------

static int l_house_state(lua_State *L) {
    static const char *const STATE[] = { "closed", "unpaired", "away", "here", "old" };
    int32_t h = handle(L), v = 0, r = h < 0 ? h : number(L, h, "state", &v);
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    lua_pushstring(L, STATE[v >= 0 && v < 5 ? v : 0]);
    return 1;
}

// The next wish, its words a table; nil for none.
static int l_house_read(lua_State *L) {
    int32_t h = handle(L);
    const uint8_t *p;
    int32_t n = h < 0 ? h : moy_app_lua_dev(L, READ, h, NULL, 0, NULL, 0, 2048, &p);
    if (n < 0) {
        return moy_app_lua_refuse(L, n);
    }
    if (n == 0) {
        lua_pushnil(L);
        return 1;
    }
    words_t it = { (const char *)p, (const char *)p + n };
    word_t w;
    lua_newtable(L);
    while (moy_dev_word(&it, &w) > 0) {
        int64_t v = 0;
        lua_pushlstring(L, w.k, w.kn);
        if (moy_dev_is(w.k, w.kn, "on") || moy_dev_is(w.k, w.kn, "announce")) {
            lua_pushboolean(L, moy_dev_in_range(&w, 0, 1, &v) && v);
        } else if (moy_dev_is(w.k, w.kn, "to") || moy_dev_is(w.k, w.kn, "level")) {
            moy_dev_in_range(&w, 0, 100, &v);
            lua_pushinteger(L, (lua_Integer)v);
        } else {
            luaL_Buffer b;
            int k = moy_dev_text(&w, luaL_buffinitsize(L, &b, w.vn + 1u), w.vn + 1u);
            luaL_pushresultsize(&b, k > 0 ? (size_t)k : 0u);
        }
        lua_rawset(L, -3);
    }
    return 1;
}

// The message "house", the console's alone: fn().
static int house_heard(lua_State *L) {
    const char *from = lua_tostring(L, 1);
    if (from != NULL && strcmp(from, "system") == 0) {
        lua_getfield(L, ST, "fn");
        lua_callk(L, 0, 0, 0, told);
    }
    return 0;
}

static int l_house_on(lua_State *L) {
    int32_t h = handle(L), v;
    int n = listen(L, house_heard, h);
    if (h >= 0) {
        number(L, h, "again", &v);
    }
    return n;
}

static int paired(lua_State *L, int status, lua_KContext k) {
    (void)status, (void)k;
    return lua_gettop(L);
}

// The console's own page for the pairing: its answer, a console call's (a
// service's coroutine yields for it).
static int l_house_pair(lua_State *L) {
    lua_settop(L, 0);
    if (lua_getfield(L, LUA_REGISTRYINDEX, "moybyte.house.pair") != LUA_TFUNCTION) {
        return moy_app_lua_refuse(L, MOY_DEV_EABSENT);
    }
    lua_callk(L, 0, LUA_MULTRET, 0, paired);
    return paired(L, LUA_OK, 0);
}

// -- http: a request -------------------------------------------------------------------

#define REQ "moybyte.http"

typedef struct {
    int32_t h;                  // 0: closed
    int32_t at;                 // read()'s next byte of a kept body
    int stream;
} req_t;

static req_t *req(lua_State *L) {
    return luaL_checkudata(L, 1, REQ);
}

// The wake given up once no request waits for one.
static void http_rest(lua_State *L) {
    kept(L, "waits");
    lua_pushnil(L);
    if (lua_next(L, -2)) {
        lua_pop(L, 2);
    } else {
        wake_off(L);
    }
    lua_pop(L, 1);
}

// The list's (2) requests from `i` on told.
static int http_told(lua_State *L, int status, lua_KContext i) {
    (void)status;
    while (i < (lua_KContext)lua_rawlen(L, 2)) {
        lua_rawgeti(L, 2, i);
        lua_rawgeti(L, 2, i + 1);
        i += 2;
        if (((const req_t *)lua_touserdata(L, -1))->h != 0) {
            lua_callk(L, 1, 0, i, http_told);
        } else {
            lua_pop(L, 2);
        }
    }
    http_rest(L);
    return 0;
}

// The message "http": on_done(req) for each request that waits for one and
// has its answer or its failure, found first: one may ask for another.
static int l_http_wake(lua_State *L) {
    lua_settop(L, 0);
    kept(L, "waits");
    lua_newtable(L);
    int t = lua_gettop(L) - 1;
    lua_Integer n = 0;
    for (lua_pushnil(L); lua_next(L, t);) {
        const req_t *q = lua_touserdata(L, -2);
        int32_t v = 0;
        if (q->h != 0 && number(L, q->h, "status", &v) >= 0 && v == 0) {
            lua_pop(L, 1);
            continue;
        }
        lua_rawseti(L, t + 1, ++n);
        lua_pushvalue(L, -1);
        lua_rawseti(L, t + 1, ++n);
        lua_pushvalue(L, -1);
        lua_pushnil(L);
        lua_rawset(L, t);
    }
    return http_told(L, LUA_OK, 1);
}

// Argument `i` of a request, its headers or its body, written to it.
static int32_t send_arg(lua_State *L, int32_t h, int i) {
    size_t n;
    const char *s = luaL_optlstring(L, i, "", &n);
    return n > 0 ? put(L, WRITE, h, s, n) : 0;
}

// get(url[, cap[, on_done]]), stream(url[, window[, start]]),
// request(url[, method[, headers[, body[, cap[, secret[, on_done]]]]]]): a request.
static int l_http_open(lua_State *L) {
    const call_t *c = lua_touserdata(L, ROW);
    size_t n;
    int data;
    int32_t cap;
    const char *w = words(L, c, &n, &data, &cap);
    if (w == NULL) {
        return moy_app_lua_refuse(L, MOY_DEV_EBAD);
    }
    int on_done = c->then[0] == 'g' ? 3 : c->then[0] == 'r' ? 7 : 0;
    int done = on_done && lua_type(L, on_done) == LUA_TFUNCTION;
    if (done && lua_getfield(L, ST, "on") == LUA_TNIL) {    // listening before one can end
        lua_pushnil(L);
        lua_pushvalue(L, ST);
        lua_pushcclosure(L, l_http_wake, 2);
        if (wake_on(L, "http") == 2 && lua_isnil(L, -2)) {
            return 2;
        }
    }
    req_t *q = lua_newuserdatauv(L, sizeof *q, 0);
    *q = (req_t){ 0, 0, c->then[0] == 's' };
    luaL_setmetatable(L, REQ);
    int32_t r = open_as(L, face(L), w, n);
    if (r > 0) {
        q->h = r;
        if (c->then[0] == 'r' && ((r = send_arg(L, q->h, 3)) < 0 || (r = send_arg(L, q->h, 4)) < 0)) {
            put(L, CLOSE, q->h, NULL, 0);
            q->h = 0;
        }
    }
    if (r < 0) {
        http_rest(L);
        return moy_app_lua_refuse(L, r);
    }
    if (done) {
        kept(L, "waits");
        lua_pushvalue(L, -2);
        lua_pushvalue(L, on_done);
        lua_rawset(L, -3);
        lua_pop(L, 1);
    }
    return 1;
}

static int l_http_tls(lua_State *L) {
    lua_pushboolean(L, moy_fetch_tls != NULL && moy_fetch_tls());
    return 1;
}

// (status, length) with an answer, a stream's length nil; nil while it runs.
static int req_state(lua_State *L) {
    req_t *q = req(L);
    int32_t v = 0, r = q->h ? number(L, q->h, "status", &v) : MOY_DEV_EABSENT;
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    if (v == 0) {
        lua_pushnil(L);
        return 1;
    }
    lua_pushinteger(L, v);
    if (q->stream) {
        lua_pushnil(L);
        return 2;
    }
    number(L, q->h, "length", &v);
    lua_pushinteger(L, v);
    return 2;
}

static int req_read(lua_State *L) {
    req_t *q = req(L);
    lua_Integer cap = luaL_optinteger(L, 2, 4096);
    luaL_argcheck(L, cap > 0 && cap <= (64 << 20), 2, "a capacity");
    const uint8_t *ans;
    if (!q->h) {
        return moy_app_lua_refuse(L, MOY_DEV_EABSENT);
    }
    int32_t r = moy_app_lua_dev(L, READ, q->h, NULL, 0, NULL, 0, (int32_t)cap, &ans);
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    q->at += r;
    lua_pushlstring(L, (const char *)ans, (size_t)r);
    return 1;
}

// A kept body whole, wherever read() stands; nil while it runs, and a
// stream's.
static int req_body(lua_State *L) {
    req_t *q = req(L);
    lua_settop(L, 1);
    int k = req_state(L);
    if (lua_isnil(L, 2) || q->stream) {
        return q->stream ? (lua_pushnil(L), 1) : k;
    }
    int32_t n = 0, at = q->at, r;
    const uint8_t *ans;
    char t[16];
    number(L, q->h, "length", &n);
    put(L, SET, q->h, "at=0", 4);
    r = n > 0 ? moy_app_lua_dev(L, READ, q->h, NULL, 0, NULL, 0, n, &ans) : 0;
    put(L, SET, q->h, t, (size_t)snprintf(t, sizeof t, "at=%d", (int)at));
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    lua_pushlstring(L, r > 0 ? (const char *)ans : "", (size_t)r);
    return 1;
}

// A stream's bytes that wait for read().
static int req_available(lua_State *L) {
    req_t *q = req(L);
    int32_t v = 0, r = q->h ? number(L, q->h, "available", &v) : MOY_DEV_EABSENT;
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    lua_pushinteger(L, v);
    return 1;
}

static int req_ended(lua_State *L) {
    req_t *q = req(L);
    int32_t v = 0, r = q->h ? number(L, q->h, "ended", &v) : MOY_DEV_EABSENT;
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    lua_pushboolean(L, v != 0);
    return 1;
}

static int req_close(lua_State *L) {
    req_t *q = req(L);
    if (q->h) {
        put(L, CLOSE, q->h, NULL, 0);
        q->h = 0;
    }
    return 0;
}

static void meta(lua_State *L, const char *name, const luaL_Reg *fns) {
    luaL_newmetatable(L, name);
    luaL_setfuncs(L, fns, 0);
    lua_pushvalue(L, -1);
    lua_setfield(L, -2, "__index");
    lua_pushboolean(L, 0);
    lua_setfield(L, -2, "__metatable");
    lua_pop(L, 1);
}

static void req_meta(lua_State *L) {
    static const luaL_Reg fns[] = {
        { "state", req_state }, { "body", req_body }, { "read", req_read },
        { "available", req_available }, { "ended", req_ended }, { "close", req_close }, { "__gc", req_close },
        { "__close", req_close }, { NULL, NULL },
    };
    meta(L, REQ, fns);
}

// -- socket: a WebSocket held open (native/moy_net/moy_sock.h) -------------------------

#define SOCK "moybyte.socket"

const char *moy_sock_why(int why);
#pragma weak moy_sock_why

// Its handle, 0 once it is closed.
static int32_t *sock(lua_State *L) {
    return luaL_checkudata(L, 1, SOCK);
}

static int32_t sock_number(lua_State *L, const char *what, int32_t *v) {
    int32_t h = *sock(L);
    return h ? number(L, h, what, v) : MOY_DEV_EABSENT;
}

// open(url[, first[, cap[, secret[, login]]]])
static int l_socket_open(lua_State *L) {
    size_t n;
    int data;
    int32_t cap;
    const char *w = words(L, lua_touserdata(L, ROW), &n, &data, &cap);
    if (w == NULL) {
        return moy_app_lua_refuse(L, MOY_DEV_EBAD);
    }
    int32_t *s = lua_newuserdatauv(L, sizeof *s, 1);        // (its wake, on()'s)
    *s = 0;
    luaL_setmetatable(L, SOCK);
    int32_t h = open_as(L, face(L), w, n);
    int32_t r = h > 0 ? send_arg(L, h, 2) : h;
    if (r < 0) {
        if (h > 0) {
            put(L, CLOSE, h, NULL, 0);
        }
        return moy_app_lua_refuse(L, r);
    }
    *s = h;
    return 1;
}

static int sock_state(lua_State *L) {
    static const char *const STATE[] = { "opening", "open", "closed" };
    int32_t v = 3, why = 0, k = 0;
    if (*sock(L) != 0) {
        int32_t r = sock_number(L, "state", &v);
        if (r < 0) {
            return moy_app_lua_refuse(L, r);
        }
    }
    lua_pushstring(L, STATE[v - 1]);
    if (v != 3) {
        return 1;
    }
    sock_number(L, "why", &why);
    sock_number(L, "number", &k);
    lua_pushstring(L, moy_sock_why != NULL ? moy_sock_why(why) : "");
    lua_pushinteger(L, k);
    return 3;
}

// The oldest message, "binary" beside one that is no text; nil for none, and
// nil, "long", its length for one past the cap.
static int sock_read(lua_State *L) {
    int32_t n = 0, is_long = 0, binary = 0, r = sock_number(L, "next", &n);
    const uint8_t *ans = NULL;
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    if (n < 0) {
        lua_pushnil(L);
        return 1;
    }
    sock_number(L, "long", &is_long);
    sock_number(L, "binary", &binary);
    r = moy_app_lua_dev(L, READ, *sock(L), NULL, 0, NULL, 0, is_long || n == 0 ? 1 : n, &ans);
    if (r < 0) {
        return moy_app_lua_refuse(L, r);
    }
    if (is_long) {
        lua_pushnil(L);
        lua_pushliteral(L, "long");
        lua_pushinteger(L, n);
        return 3;
    }
    lua_pushlstring(L, r > 0 ? (const char *)ans : "", (size_t)r);
    if (binary) {
        lua_pushliteral(L, "binary");
    }
    return 1 + (binary != 0);
}

static int sock_send(lua_State *L) {
    size_t n;
    const char *s = luaL_checklstring(L, 2, &n);
    int32_t h = *sock(L);
    return yes(L, h ? put(L, WRITE, h, s, n) : MOY_DEV_EABSENT);
}

// Its wake given up, if on() gave it one.
static void sock_off(lua_State *L) {
    if (lua_getiuservalue(L, 1, 1) == LUA_TNUMBER) {
        lua_getglobal(L, "moybyte");
        lua_getfield(L, -1, "cancel");
        lua_pushvalue(L, -3);
        lua_call(L, 1, 0);
        lua_pushnil(L);
        lua_setiuservalue(L, 1, 1);
        lua_pop(L, 1);
    }
    lua_pop(L, 1);
}

// The message "socket", which says of no socket: the function (2) is called for its own (1).
static int sock_heard(lua_State *L) {
    int32_t *s = lua_touserdata(L, lua_upvalueindex(1)), news = 0;
    if (*s && number(L, *s, "news", &news) >= 0 && news) {
        lua_pushvalue(L, lua_upvalueindex(2));
        lua_callk(L, 0, 0, 0, told);
    }
    return 0;
}

// on(fn): fn() whenever something arrived or the state moved, until it is closed.
static int sock_on(lua_State *L) {
    luaL_checktype(L, 2, LUA_TFUNCTION);
    lua_settop(L, 2);
    if (*sock(L) == 0) {
        return moy_app_lua_refuse(L, MOY_DEV_EABSENT);
    }
    sock_off(L);
    lua_getglobal(L, "moybyte");
    lua_getfield(L, -1, "on");
    lua_pushliteral(L, "socket");
    lua_pushvalue(L, 1);
    lua_pushvalue(L, 2);
    lua_pushcclosure(L, sock_heard, 2);
    lua_call(L, 2, 1);
    lua_setiuservalue(L, 1, 1);
    int32_t v;
    number(L, *sock(L), "again", &v);
    lua_pushboolean(L, 1);
    return 1;
}

static int sock_gc(lua_State *L) {
    int32_t *s = sock(L);
    if (*s) {
        put(L, CLOSE, *s, NULL, 0);
        *s = 0;
    }
    return 0;
}

static int sock_close(lua_State *L) {
    sock_gc(L);
    sock_off(L);
    return 0;
}

// -- the objects -----------------------------------------------------------------------

#include "moy_app_lua_dev_rows.h"

static const face_t FACES[] = {
#define FACE(dev, cfg, names) { #dev, cfg, dev##_CALLS, sizeof dev##_CALLS / sizeof(call_t), names },
    MOY_APP_LUA_DEVICES(FACE)
#undef FACE
};

static void face_open(lua_State *L, const face_t *f) {
    lua_createtable(L, 0, (int)f->n);
    lua_createtable(L, 2, 0);
    lua_pushlightuserdata(L, (void *)f);
    lua_rawseti(L, -2, 2);
    for (size_t i = 0; i < f->n; i++) {
        const call_t *c = &f->calls[i];
        lua_pushlightuserdata(L, (void *)c);
        lua_pushvalue(L, -2);
        lua_pushcclosure(L, c->fn != NULL ? c->fn : l_call, 2);
        lua_setfield(L, -3, c->name);
    }
    lua_pop(L, 1);
    for (const char *e = f->constants; e != NULL && *e;) {
        size_t n = strcspn(e, "=");
        lua_pushlstring(L, e, n);
        lua_pushinteger(L, e[n + 1] - '0');     // one digit each
        lua_rawset(L, -3);
        e += n + 2 + (e[n + 2] == '|');
    }
    if (strcmp(f->name, "http") == 0) {
        req_meta(L);
    }
    if (strcmp(f->name, "socket") == 0) {
        static const luaL_Reg fns[] = {
            { "state", sock_state }, { "read", sock_read }, { "send", sock_send },
            { "on", sock_on }, { "close", sock_close }, { "__gc", sock_gc }, { "__close", sock_close },
            { NULL, NULL },
        };
        meta(L, SOCK, fns);
    }
}

// `moybyte`'s __index: the device object made at its first read, and kept.
static int l_face(lua_State *L) {
    luaL_checktype(L, 1, LUA_TTABLE);
    const char *name = lua_type(L, 2) == LUA_TSTRING ? lua_tostring(L, 2) : "";
    for (size_t i = 0; i < sizeof FACES / sizeof FACES[0]; i++) {
        if (strcmp(name, FACES[i].name) == 0) {
            if (!((uint32_t)lua_tointeger(L, lua_upvalueindex(1)) & moy_dev_here(name))) {
                break;
            }
            face_open(L, &FACES[i]);
            lua_pushvalue(L, 2);
            lua_pushvalue(L, -2);
            lua_rawset(L, 1);
            return 1;
        }
    }
    lua_pushnil(L);
    return 1;
}

void moy_app_lua_dev_open(lua_State *L, uint32_t devs) {
    if (moy_dev_here == NULL) {
        return;
    }
    size_t i = 0;
    while (i < sizeof FACES / sizeof FACES[0] && !(devs & moy_dev_here(FACES[i].name))) {
        i++;
    }
    if (i == sizeof FACES / sizeof FACES[0]) {
        return;                     // no device of its own: the table as it was
    }
    if (lua_getglobal(L, "moybyte") == LUA_TTABLE) {
        lua_createtable(L, 0, 2);
        lua_pushinteger(L, (lua_Integer)devs);
        lua_pushcclosure(L, l_face, 1);
        lua_setfield(L, -2, "__index");
        lua_pushboolean(L, 0);      // out of a program's reach, as every metatable of C's
        lua_setfield(L, -2, "__metatable");
        lua_setmetatable(L, -2);
    }
    lua_pop(L, 1);
}

#endif
#endif
