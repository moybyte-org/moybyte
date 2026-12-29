// moy_sock's pure half (moy_sock.h): a server's bytes into messages, and a
// client's frames. It reads untrusted bytes and touches no socket.

#include "moy_cold.h"
#include <string.h>

#include "moy_codec.h"
#include "moy_net.h"
#include "moy_sock.h"
#include "moy_ws.h"

#define BROKE (-1002)
#define NOT_TEXT (-1007)

void moy_sock_in_free(moy_sock_in_t *in) {
    if (in->wipe && in->m != NULL) {
        memset(in->m->data, 0, in->room);
    }
    moy_net_free(in->m);
    in->m = NULL;
}

// Room for the message's `need` bytes, what came kept: grown to double where
// the server sends it in pieces.
static int grow(moy_sock_in_t *in, uint32_t need) {
    if (in->m != NULL && need <= in->room) {
        return 0;
    }
    uint32_t room = in->m == NULL || in->room > in->cap / 2u ? need : in->room * 2u;
    room = room > need ? room : need;
    moy_sock_msg_t *m = moy_net_alloc_run(sizeof *m + room);
    if (m == NULL) {
        return -MOY_SOCK_ENOMEM;
    }
    if (in->m != NULL) {
        memcpy(m->data, in->m->data, (size_t)in->total);
        moy_sock_in_free(in);
    }
    in->m = m;
    in->room = room;
    return 0;
}

// The frame's header, whole: 0, or how the connection ends.
static int frame(moy_sock_in_t *in) {
    const uint8_t *h = in->head;
    uint32_t len = h[1] & 0x7Fu;
    in->fin = h[0] >> 7;
    in->op = h[0] & 0x0Fu;
    in->left = len;
    if ((h[0] & 0x70u) || (h[1] & 0x80u)) {
        return BROKE;                   // an extension none agreed on; a masked server
    }
    if (len > 125u) {
        in->left = 0;
        for (int i = 2; i < in->hn; i++) {
            in->left = in->left << 8 | h[i];
        }
        if (in->left < (len == 126u ? 126u : 65536u) || in->left >> 63) {
            return BROKE;               // not the shortest form
        }
    }
    if (in->op >= 8u) {
        in->cn = 0;
        return in->op > MOY_WS_PONG || !in->fin || len > 125u ? BROKE : 0;
    }
    if (in->op > MOY_WS_BINARY || (in->op == 0) != (in->mop != 0)) {
        return BROKE;                   // an unknown one; a piece of none, or none inside a message
    }
    if (in->op != 0) {
        in->mop = in->op;
        in->total = 0;
    }
    if (in->total + in->left > in->cap) {
        moy_sock_in_free(in);           // read past, its bytes counted
        return 0;
    }
    return grow(in, (uint32_t)(in->total + in->left));
}

int moy_sock_in(moy_sock_in_t *in, const uint8_t *p, size_t n, size_t *used) {
    size_t at = 0;
    for (;;) {
        if (!in->body) {
            size_t want = in->hn < 2 ? 2u : (in->head[1] & 0x7Fu) == 126u ? 4u
                          : (in->head[1] & 0x7Fu) == 127u ? 10u : 2u;
            if (in->hn < want) {
                if (at == n) {
                    *used = at;
                    return 0;
                }
                in->head[in->hn++] = p[at++];
                continue;
            }
            int rc = frame(in);
            if (rc < 0) {
                *used = at;
                return rc;
            }
            in->body = 1;
        }
        size_t k = n - at < in->left ? n - at : (size_t)in->left;
        if (in->op >= 8u) {
            memcpy(in->ctl + in->cn, p + at, k);
            in->cn = (uint8_t)(in->cn + k);
        } else {
            if (in->m != NULL) {
                memcpy(in->m->data + in->total, p + at, k);
            }
            in->total += k;
        }
        at += k;
        in->left -= k;
        if (in->left > 0) {
            *used = at;
            return 0;
        }
        in->body = in->hn = 0;
        if (in->op < 8u && !in->fin) {
            continue;
        }
        *used = at;
        if (in->op >= 8u) {
            return in->op == MOY_WS_CLOSE && in->cn == 1 ? BROKE : in->op;
        }
        int op = in->mop;
        in->mop = 0;
        if (in->m == NULL) {
            in->m = moy_net_alloc_run(sizeof *in->m);
            if (in->m == NULL) {
                return -MOY_SOCK_ENOMEM;
            }
            in->room = 0;
            in->m->kind = MOY_SOCK_LONG;
            in->m->n = in->total > UINT32_MAX ? UINT32_MAX : (uint32_t)in->total;
            return op;
        }
        in->m->n = (uint32_t)in->total;
        in->m->kind = op == MOY_WS_TEXT ? MOY_SOCK_TEXT : MOY_SOCK_BINARY;
        if (op == MOY_WS_TEXT && !moy_utf8_valid(in->m->data, in->m->n)) {
            return NOT_TEXT;
        }
        return op;
    }
}

size_t moy_sock_frame(uint8_t *out, int op, const uint8_t key[4], const void *p, size_t n) {
    size_t at = 2;
    out[0] = (uint8_t)(0x80 | op);
    if (n < 126u) {
        out[1] = (uint8_t)(0x80u | n);
    } else {
        int wide = n > 0xFFFFu ? 8 : 2;
        out[1] = (uint8_t)(0x80u | (wide == 8 ? 127u : 126u));
        for (int i = wide - 1; i >= 0; i--) {
            out[at++] = i < 4 ? (uint8_t)(n >> (8 * i)) : 0;
        }
    }
    memcpy(out + at, key, 4);
    at += 4u;
    for (size_t i = 0; i < n; i++) {
        out[at + i] = ((const uint8_t *)p)[i] ^ key[i & 3u];
    }
    return at + n;
}

// A header line's value: after its colon, without a leading `Bearer `.
static const char *value(const char *line, size_t *n) {
    const char *v = strchr(line, ':');
    v = v != NULL ? v + 1 : line;
    while (*v == ' ' || *v == '\t') {
        v++;
    }
    v += strncmp(v, "Bearer ", 7) == 0 ? 7 : 0;
    size_t k = strcspn(v, "\r\n");
    while (k > 0 && (v[k - 1u] == ' ' || v[k - 1u] == '\t')) {
        k--;
    }
    *n = k;
    return v;
}

size_t moy_sock_greet(char *out, const char *line) {
    static const char head[] = "{\"type\":\"auth\",\"access_token\":\"";
    size_t vn, k = 0;
    const char *v = value(line, &vn);
#define PUT(c) do { if (out != NULL) { out[k] = (c); } k++; } while (0)
    for (size_t i = 0; i + 1u < sizeof head; i++) {
        PUT(head[i]);
    }
    for (size_t j = 0; j < vn; j++) {
        if (v[j] == '"' || v[j] == '\\' || v[j] == '\t') {
            PUT('\\');
        }
        PUT(v[j] == '\t' ? 't' : v[j]);
    }
    PUT('"');
    PUT('}');
#undef PUT
    return k;
}

static int is(const uint8_t *p, size_t n, const char *w) {
    return n == strlen(w) && memcmp(p, w, n) == 0;
}

int moy_sock_signin(const uint8_t *p, size_t n) {
    int depth = 0, key = 0, typed = 0;  // a key comes next; its value is "type"'s
    for (size_t i = 0; i < n; i++) {
        uint8_t c = p[i];
        if (c == '"') {
            size_t a = ++i;
            while (i < n && p[i] != '"') {
                i += p[i] == '\\' ? 2u : 1u;
            }
            if (i >= n) {
                return MOY_SOCK_ODD;
            }
            if (depth == 1 && key) {
                typed = is(p + a, i - a, "type");
                key = 0;
            } else if (depth == 1 && typed) {
                return is(p + a, i - a, "auth_ok") ? MOY_SOCK_SIGNED
                       : is(p + a, i - a, "auth_invalid") ? MOY_SOCK_REFUSED
                       : is(p + a, i - a, "auth_required") ? MOY_SOCK_ASKS : MOY_SOCK_ODD;
            }
        } else if (c == '{' || c == '[') {
            if (depth == 0 && c == '[') {
                return MOY_SOCK_ODD;
            }
            key = depth++ == 0;
        } else if (c == '}' || c == ']') {
            depth--;
        } else if (c == ',' && depth == 1) {
            key = 1;
            typed = 0;
        }
    }
    return MOY_SOCK_ODD;
}
