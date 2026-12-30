// moy_house.c's life under the sanitizers: the page, the listener, the dials
// and the sessions, over a network and a clock made here. Callers come with
// the page's key, an older one, a wrong one or none, whole or in pieces, and
// say what they like; the console's own calls fall between any two steps of
// the task's, as another task's would. Held after every step:
//
//   the listener stands only while the page is up;
//   a wish, a state "here" or a pairing comes only from who holds the key;
//   whoever has not proven it is gone GREET_MS after it came;
//   closed and waited for, nothing is left: no memory, socket, wake or radio.
//
//   cc -std=gnu99 -g -O1 -fsanitize=address,undefined -fno-sanitize-recover=all \
//      -I native/moy_net -I native/moy_kernel -I native/moy_spine -I native/moy_net/monocypher \
//      native/moy_net/fuzz_house_life.c native/moy_net/moy_house_wire.c \
//      native/moy_net/monocypher/monocypher.c native/moy_spine/moy_sha256.c -o fuzz_house_life
//   ./fuzz_house_life SEED ROUNDS

#define main fuzz_wire_main
#define hello client_hello
#include "fuzz_house.c"
#undef hello
#undef main
#include "moy_house.c"          // its statics are what is walked here

#include <malloc.h>

// -- what a console has ---------------------------------------------------------------------

static uint32_t s_ms = 1000;
static int s_blocks, s_wakes, s_doors, s_conns, s_radio, s_net = 1, s_locked;
static char s_vapp[MOY_EVQ_APP], s_vkey[64], s_vat[MOY_URL_HOST_MAX];
static void between(void);              // the console's own calls, between two of the task's steps

uint32_t moy_net_ms(void) { return s_ms; }
int moy_net_open(void) { return s_net; }
int moy_url_parse(const char *url, int *tls, char *host, size_t cap, uint16_t *port, const char **path) {
    *tls = 0, *port = 80, *path = "/";
    return strncmp(url, "http://", 7) == 0 && snprintf(host, cap, "%.*s", (int)strcspn(url + 7, "/:"), url + 7) > 0
           ? 0 : -1;
}
void moy_lease_lock(void) { s_locked++; }
void moy_lease_unlock(void) { CHECK(s_locked > 0); s_locked--; }

void *moy_net_alloc_run(size_t n) {
    if (rnd(200) == 0) {
        return NULL;
    }
    s_blocks++;
    return calloc(1, n);
}

void moy_net_free(void *p) {
    if (p != NULL) {
        s_blocks--;
        free(p);
    }
}

int moy_lease_wifi_hold(uint32_t owner, const char *tag, size_t n, uint32_t *mask) {
    CHECK(owner < 8 && n == 5 && memcmp(tag, "house", 5) == 0);
    *mask = 0;
    if (rnd(200) == 0) {
        return -1;
    }
    s_radio |= 1 << owner;
    return MOY_LEASE_OK;
}

int moy_lease_wifi_release(uint32_t owner, const char *tag, size_t n, uint32_t *mask) {
    (void)tag, (void)n, *mask = 0;
    s_radio &= ~(1 << owner);
    return MOY_LEASE_OK;
}

void moy_evq_tell(uint32_t to, const char *name) { (void)to, (void)name; }
const char *moy_evq_app(uint32_t pid) { return pid == 2 ? "one" : "two"; }
void moy_seal_random(void *p, size_t n) { noise(p, n); }

int moy_vault_house(const char *app, char *key, size_t kn, char *at, size_t an) {
    bool mine = strcmp(app, s_vapp) == 0;
    snprintf(key, kn, "%s", mine ? s_vkey : "");
    snprintf(at, an, "%s", mine ? s_vat : "");
    return s_vkey[0] == 0 ? 0 : mine ? 1 : -1;
}

int moy_vault_house_set(const char *app, const char *key, const char *at) {
    if (rnd(20) == 0) {
        return -12;
    }
    snprintf(s_vapp, sizeof s_vapp, "%s", app);
    snprintf(s_vkey, sizeof s_vkey, "%s", key);
    snprintf(s_vat, sizeof s_vat, "%s", at);
    return 0;
}

// -- the network: one caller at the door, one connection ---------------------------------------

typedef struct {
    uint8_t in[8192];                   // to the console
    size_t n;
    uint8_t out[8192];                  // from it
    size_t o;
    bool here, shut, door;              // open; its peer closed; the listener itself
    // The peer's.
    uint8_t psk[32];
    char typed[MOY_HOUSE_TYPED];
    client_t c;
    moy_house_keys_t k;
    int at;                             // what it sent: 0 nothing, 1 the handshake, 2 it is in
    bool proven;                        // a sealed body of its went out
    uint32_t came;
} peer_t;

static peer_t s_peer[2], *s_now = s_peer, s_door;  // the caller let go and the next one
#define s_p (*s_now)
static bool s_calling;                  // one waits at the door
static char s_typed[3][MOY_HOUSE_TYPED];    // the pages' keys, the newest first

int moy_wake_open(void) {
    if (rnd(100) == 0) {
        return -24;
    }
    s_wakes++;
    return 99;
}
void moy_wake_give(int w) { CHECK(w == 99); }
void moy_wake_close(int w) { CHECK(w == 99); s_wakes--; }

int moy_http_listen(uint16_t port) {
    CHECK(port == moy_house_host_port && !s_door.here);
    return rnd(50) ? 5 : -98;
}

static void arrives(bool dialled) {
    s_now = &s_peer[s_peer[0].here];
    CHECK(!s_p.here);
    memset(&s_p, 0, sizeof s_p);
    s_p.here = true;
    s_p.came = s_ms;
    s_conns++;
    int who = (int)rnd(5);
    const char *t = who < 3 ? s_typed[who == 1 ? 1 : 0] : "";
    if (dialled && who < 4) {
        t = s_vkey[0] ? s_vkey : t;
    }
    snprintf(s_p.typed, sizeof s_p.typed, "%s", t);
    if (strlen(t) == 44) {
        uint8_t raw[36];
        CHECK(moy_b64_decode(t, 44, raw) == 32);
        memcpy(s_p.psk, raw, 32);
    } else if (rnd(2)) {
        noise(s_p.psk, 32);             // else 32 zeros
    }
}

int moy_http_accept(int fd, uint32_t *peer) {
    CHECK(fd == 5 && s_door.here);
    if (!s_calling) {
        return -1;
    }
    s_calling = false;
    *peer = 0x0100000au;
    between();
    return 6;
}

int moy_conn_from(int fd, void **conn) {
    if (rnd(60) == 0) {
        return -12;
    }
    if (fd == 5) {
        s_door.here = s_door.door = true;
        s_doors++;
        *conn = &s_door;
    } else {
        arrives(false);
        *conn = &s_p;
        between();
    }
    return 0;
}

int moy_conn_open(const char *host, uint16_t port, int how, void **conn) {
    CHECK(port == moy_house_host_port + 1 && how == MOY_CONN_PLAIN && strlen(host) < MOY_URL_HOST_MAX);
    CHECK(s_conns == 0 && s_locked == 0);
    s_ms += rnd(8000);
    between();
    if (rnd(3) == 0) {
        return -111;
    }
    arrives(true);
    *conn = &s_p;
    return 0;
}

int moy_conn_write(void *conn, const void *p, size_t n) {
    CHECK(conn == &s_p && s_p.here && s_locked == 0);
    between();
    if (s_p.shut) {
        return -32;
    }
    CHECK(n <= sizeof s_p.out);
    if (n > sizeof s_p.out - s_p.o) {
        s_p.o = 0, s_p.shut = true;     // the peer reads nothing: a write that timed out
        s_ms += 15000;
        return -110;
    }
    memcpy(s_p.out + s_p.o, p, n);
    s_p.o += n;
    return 0;
}

int moy_conn_read_now(void *conn, void *p, size_t n) {
    CHECK(conn == &s_p && s_p.here && n > 0);
    between();
    if (s_p.n == 0) {
        return s_p.shut ? 0 : -MOY_HTTPC_EAGAIN;
    }
    size_t k = rnd(3) ? n : 1 + rnd((uint32_t)n);
    k = k < s_p.n ? k : s_p.n;
    memcpy(p, s_p.in, k);
    memmove(s_p.in, s_p.in + k, s_p.n - k);
    s_p.n -= k;
    return (int)k;
}

void moy_conn_close(void *conn) {
    peer_t *c = conn;
    CHECK(c->here);
    c->here = false;
    c->door ? s_doors-- : s_conns--;
}

uint32_t moy_conn_here(void *conn) {
    CHECK(((peer_t *)conn)->here);
    return 0;
}

void moy_conn_wait(void *conn, int wake, uint32_t ms) {
    CHECK(wake == 99 && s_locked == 0 && (conn == NULL || ((peer_t *)conn)->here));
    s_ms += rnd(3) ? 0 : ms < 9000 ? ms : 9000;
}

// -- the peer ------------------------------------------------------------------------------------

static void puts_(const void *p, size_t n) {
    if (n <= sizeof s_p.in - s_p.n) {
        memcpy(s_p.in + s_p.n, p, n);
        s_p.n += n;
    }
}

static void framed_(const uint8_t *p, size_t n) {
    uint8_t h[3] = { 1, (uint8_t)(n >> 8), (uint8_t)n };
    puts_(h, 3);
    puts_(p, n);
}

static void sealed(int type, const buf_t *b) {
    uint8_t p[2100];
    crypto_aead_ctx a;
    if (b->n + 23 > sizeof s_p.in - s_p.n) {
        return;
    }
    p[0] = 0, p[1] = (uint8_t)type, p[2] = (uint8_t)(b->n >> 8), p[3] = (uint8_t)b->n;
    memcpy(p + 4, b->p, b->n);
    aead(&a, s_p.k.wk, s_p.k.wn++);
    crypto_aead_write(&a, p, p + 4 + b->n, NULL, 0, p, 4 + b->n);
    framed_(p, 20 + b->n);
    s_p.proven = true;
}

static void says(void) {
    static const int TYPES[] = { 1, 5, 6, 7, 8, 9, 11, 20, 20, 32, 42, 65, 65, 99 };
    static const uint32_t ONE = 1, TWO = 2;
    buf_t b = { .n = 0 };
    if (!s_p.here || s_p.shut) {
        return;
    }
    if (rnd(20) == 0) {
        s_p.shut = true;
        return;
    }
    if (rnd(40) == 0) {                 // anything
        uint8_t junk[300];
        size_t n = rnd(sizeof junk);
        noise(junk, n);
        rnd(2) ? puts_(junk, n) : framed_(junk, n);
        return;
    }
    if (rnd(60) == 0) {                 // a length nobody reads
        uint8_t h[3] = { 1, (uint8_t)(8 + rnd(24)), 0 };
        puts_(h, 3);
        return;
    }
    if (s_p.at == 0) {
        uint8_t m[49] = { 0 };
        framed_(m, 0);
        client_hello(&s_p.c, s_p.psk, m + 1);
        framed_(m, 49);
        s_p.at = 1;
    } else if (s_p.at == 1) {
        for (size_t at = 0; at + 3 <= s_p.o;) {
            size_t n = (size_t)s_p.out[at + 1] << 8 | s_p.out[at + 2];
            if (n == 49 && s_p.out[at + 3] == 0 && at + 52 <= s_p.o
                && shaken(&s_p.c, s_p.out + at + 4, &s_p.k) == 0) {
                s_p.at = 2;
            }
            at += 3 + n;
        }
        if (s_p.at == 2) {
            s_p.o = 0;
        }
    } else {
        int type = TYPES[rnd(sizeof TYPES / sizeof TYPES[0])];
        if (type == 1) {
            str(&b, 1, "Home Assistant 2026.12.4", 24);
            num(&b, 4, rnd(2));
        } else if (type == 65) {
            fix(&b, 1, &ONE);
            num(&b, 2, 1);
            num(&b, 3, rnd(6));
        } else if (type == 32) {
            fix(&b, 1, &TWO);
            num(&b, 2, 1);
            num(&b, 3, rnd(2));
        }
        sealed(type, &b);
        s_p.o = rnd(4) ? 0 : s_p.o;
    }
}

// -- the console's own ------------------------------------------------------------------------------

static bool s_inside;
static uint32_t s_wished;

static void call(void) {
    char line[MOY_HOUSE_LINE];
    uint32_t who = 2 + rnd(2);
    const char *t;
    int n;
    switch (rnd(14)) {
        case 0: moy_house_open(who, rnd(8)); break;
        case 1: if (rnd(4) == 0) { moy_house_close(who); } break;
        case 2:
            t = moy_house_pair();
            if (t[0]) {
                CHECK(strlen(t) == 44);
                memcpy(s_typed[2], s_typed[1], 45), memcpy(s_typed[1], s_typed[0], 45);
                memcpy(s_typed[0], t, 45);
            }
            break;
        case 3: case 4: moy_house_pairing(); break;
        case 5: if (rnd(3) == 0) { moy_house_pair_stop(); } break;
        case 6: if (rnd(6) == 0) { moy_house_forget(); } break;
        case 7: moy_house_met(); break;
        case 8: moy_house_say(who, 1 + (int)rnd(3), (int)rnd(101), -1, (int)rnd(2), -1); break;
        case 9: moy_house_as("moybyte-a1b2c3", "Kitchen", "p4", "1"); break;
        case 10: s_net = rnd(8) != 0; break;
        case 11: s_calling = true; break;
        default:
            n = moy_house_read(who, line, sizeof line);
            if (n > 0) {
                CHECK(memcmp(line, "want=", 5) == 0 && (int)strlen(line) == n);
                s_wished++;
            }
    }
}

static void between(void) {
    if (!s_inside && s_locked == 0 && rnd(6) == 0) {
        s_inside = true;
        call();
        s_inside = false;
    }
}

static void held(void) {
    const house_t *s = s_house;
    CHECK(s_locked == 0);
    if (s == NULL) {
        CHECK(s_wakes == 0 && s_doors == 0 && s_conns == 0 && s_blocks == 0);
        return;
    }
    if (s->conn != NULL && s->phase == UP) {
        CHECK(s_p.at > 0);              // who it is answered under the key it was asked for
    }
    if (s->key[0] != 0 && !s->keep) {
        CHECK(strcmp(s->key, s_vkey) == 0);     // what counts here is what the flash holds
    }
    if (s->up) {
        CHECK(s->conn != NULL && s_p.proven);
    }
    #ifndef KNOWN_SWAP
    if (s->page == MOY_HOUSE_PPAIRED && s->key[0] != 0 && s->conn != NULL && s_p.proven && !s->dialled) {
        CHECK(strcmp(s->key, s_p.typed) == 0);  // the key kept is the one that was proven
    }
    #endif
    #ifndef KNOWN_GREET
    if (s->conn != NULL && !s_p.proven && s_p.n == 0) {
        CHECK(s_ms - s_p.came < GREET_MS + 40000u);
    }
    #endif
}

// Strangers one after another at the page's door: it closes all the same.
static void besieged(void) {
    uint32_t from = s_ms;
    s_inside = true;
    s_vkey[0] = s_vat[0] = 0;
    s_net = 1;
    while (moy_house_open(2, 7) != 0 || moy_house_pair()[0] == 0) {
    }
    while (moy_house_pairing() == MOY_HOUSE_PSHOWN) {
        CHECK(s_ms - from < 2 * MOY_HOUSE_PAGE_MS);
        s_calling = true;
        s_ms += 700;
        moy_house_host_pass(100);
    }
    moy_house_pair_stop();
    moy_house_close(2);
    while (moy_house_host_pass(1)) {
    }
    s_inside = false;
    CHECK(s_house == NULL && s_conns == 0 && s_doors == 0);
}

int main(int argc, char **argv) {
    s_rnd = argc > 1 ? (uint32_t)atoi(argv[1]) : 1;
    int rounds = argc > 2 ? atoi(argv[2]) : 2000;
    uint32_t paired = 0, ups = 0;
    besieged();
    for (int r = 0; r < rounds; r++) {
        s_vkey[0] = s_vat[0] = 0;
        s_net = 1;
        memset(s_typed, 0, sizeof s_typed);
        moy_house_open(2, 7);
        for (int i = 0; i < 400; i++) {
            if (rnd(3) == 0) {
                call();
            }
            if (rnd(2)) {
                says();
            }
            s_ms += rnd(4) ? rnd(50) : rnd(3000);
            if (s_house != NULL && s_house->live) {
                bool page = shown(s_house);
                moy_house_host_pass(1000);
                if (s_house != NULL && !page && !shown(s_house)) {
                    CHECK(s_doors == 0);
                }
            }
            held();
            ups += s_house != NULL && s_house->up;
            paired += s_house != NULL && s_house->page == MOY_HOUSE_PPAIRED;
        }
        s_inside = true;                // the end: closed, and waited for
        moy_house_pair_stop();
        moy_house_close(2);
        moy_house_close(3);
        for (int i = 0; i < 20 && moy_house_host_pass(1); i++) {
        }
        moy_house_pair_stop();
        s_inside = false;
        CHECK(s_house == NULL && s_blocks == 0 && s_wakes == 0 && s_doors == 0 && s_conns == 0);
        CHECK(s_radio == 0);
    }
    CHECK(paired > 0 && ups > 0 && s_wished > 0);
    printf("%u steps paired, %u connected, %u wishes\n", paired, ups, s_wished);
    return 0;
}
