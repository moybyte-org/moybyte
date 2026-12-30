// moy_house: the console as a device in the house's Home Assistant (moy_house.h).

#include "moy_cold.h"
#include "moy_tasks.h"

#include "moy_platform.h"

#include "moy_house.h"

#ifndef MOY_NO_HOUSE

#include <arpa/inet.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>

#include "moy_codec.h"
#include "moy_evq.h"
#include "moy_lease.h"
#include "moy_net.h"
#include "moy_ota.h"
#include "moy_seal.h"
#include "moy_vault.h"
#include "monocypher.h"

#pragma weak moy_evq_tell
#pragma weak moy_evq_app

#define TAG "house"
#define TAG_N 5u
#define GREET_MS 10000u                 // a caller's time to prove the key
#define YIELD_MS 2000u                  // and with another one waiting at the page's door
#define RETRY_MS 2000u                  // the first wait before a dial, doubled
#define SEEK_EVERY 5u                   // dials at an address that fails before mDNS is asked

#ifdef MOY_ON_BOARD
#define PORT MOY_HOUSE_PORT
#else
uint16_t moy_house_host_port = MOY_HOUSE_PORT;
#define PORT moy_house_host_port
void moy_wifi_mdns_house(const moy_house_is_t *is) {
    (void)is;
}
void moy_wifi_mdns_find(const char *service, char *at, size_t n) {
    (void)service, (void)at, (void)n;
}
int moy_house_host_macs;                // how often it was asked, a test's
int moy_wifi_mac(uint8_t mac[6]) {
    moy_house_host_macs++;
    memset(mac, 2, 6);
    return 0;
}
#endif

// What a connection waits for. A handshake proves nothing by itself, since a
// recorded one is taken again: whoever sent it has the key once a sealed body
// opens (UP).
enum { HELLO = 0, SHAKE, SEALED, UP };

typedef struct {
    // Under the lock.
    uint32_t owner;                     // 0: no app has it
    uint8_t page;                       // MOY_HOUSE_P*
    uint8_t live;                       // the task runs
    uint8_t up, old;                    // connected; its Home Assistant takes no dialling
    uint8_t told;                       // the states changed since they were sent
    uint8_t keep;                       // a pairing done, not in NVS yet
    uint8_t forgot;                     // the key went: whoever is connected goes too
    uint8_t w_at, w_n;
    uint32_t page_at;
    char app[MOY_EVQ_APP];              // whose `key` and `at` are
    char key[MOY_HOUSE_TYPED];          // "": not paired
    char fresh[MOY_HOUSE_TYPED];        // the page's, not proven yet
    char at[MOY_URL_HOST_MAX];          // where the house is
    char met[MOY_HOUSE_NAME];
    moy_house_is_t is;
    moy_house_wish_t w[MOY_HOUSE_WAITING];
    // The task's own.
    int wake;
    void *conn, *door;                  // the connection; the page's listener
    int door_fd;
    uint8_t phase, dialled, pinged, wants, fails;
    uint32_t since, heard, dial_at, retry;
    char peer[MOY_URL_HOST_MAX];
    char typed[MOY_HOUSE_TYPED];        // the key this connection goes by
    uint8_t psk[MOY_HOUSE_KEY];
    moy_house_keys_t k;
    moy_house_is_t now;                 // `is`, as this pass took it
    uint32_t rx_n;
    uint8_t rx[MOY_HOUSE_HEAD + MOY_HOUSE_IN];
    uint8_t tx[MOY_HOUSE_OUT];
} house_t;

static house_t *s_house;                // made with the first app or page, gone with the last

static void lock(void) {
    moy_lease_lock();
}

static void unlock(void) {
    moy_lease_unlock();
}

static void tell(uint32_t owner) {
    if (moy_evq_tell != NULL && owner != 0u) {
        moy_evq_tell(owner, MOY_HOUSE_EVENT);
    }
}

static bool shown(const house_t *s) {
    return s->page == MOY_HOUSE_PSHOWN;
}

// -- the connection: the task's ------------------------------------------------------

static void drop(house_t *s) {
    if (s->conn == NULL) {
        return;
    }
    moy_conn_close(s->conn);
    s->conn = NULL;
    crypto_wipe(&s->k, sizeof s->k);
    crypto_wipe(s->psk, sizeof s->psk);
    crypto_wipe(s->typed, sizeof s->typed);
    lock();
    uint8_t was = s->up;
    uint32_t owner = s->owner;
    s->up = 0;
    unlock();
    if (was) {
        s->retry = RETRY_MS;
        tell(owner);
    }
    s->dial_at = moy_net_ms() + s->retry;
}

static int send_(house_t *s, const moy_sb_t *o) {
    int rc = !moy_house_fits(o) ? -EMSGSIZE : o->n > 0 ? moy_conn_write(s->conn, o->p, o->n) : 0;
    if (rc < 0) {
        drop(s);
    }
    return rc;
}

// A body in the clear: the hello and the handshake's.
static int plain(house_t *s, size_t n) {
    s->tx[0] = 1;
    s->tx[1] = (uint8_t)(n >> 8);
    s->tx[2] = (uint8_t)n;
    int rc = moy_conn_write(s->conn, s->tx, MOY_HOUSE_HEAD + n);
    if (rc < 0) {
        drop(s);
    }
    return rc;
}

static int hello(house_t *s) {
    return plain(s, moy_house_hello(s->tx + MOY_HOUSE_HEAD, sizeof s->tx - MOY_HOUSE_HEAD, &s->now));
}

// The 32 bytes a typed key stands for: false for one that stands for none.
static bool reads(const char *typed, uint8_t psk[MOY_HOUSE_KEY]) {
    uint8_t raw[MOY_HOUSE_TYPED];
    bool ok = strlen(typed) == MOY_HOUSE_TYPED - 1u
              && moy_b64_decode(typed, MOY_HOUSE_TYPED - 1u, raw) == (long)MOY_HOUSE_KEY;
    if (ok) {
        memcpy(psk, raw, MOY_HOUSE_KEY);
    }
    crypto_wipe(raw, sizeof raw);
    return ok;
}

static void met(house_t *s, void *conn, bool dialled) {
    s->conn = conn;
    s->phase = HELLO;
    s->dialled = dialled;
    s->pinged = s->wants = 0;
    s->rx_n = 0;
    s->since = s->heard = moy_net_ms();
    lock();
    s->now = s->is;
    memcpy(s->typed, dialled ? s->key : s->fresh, sizeof s->typed);
    unlock();
    if (!reads(s->typed, s->psk)) {
        drop(s);
    } else if (dialled) {
        hello(s);
    }
}

// The caller turned away, told why.
static void refuse(house_t *s, const char *why) {
    size_t n = strlen(why);
    s->tx[MOY_HOUSE_HEAD] = 1;
    memcpy(s->tx + MOY_HOUSE_HEAD + 1, why, n);
    plain(s, 1u + n);
    drop(s);
}

// The handshake's body: the session, or the caller turned away.
static void shake(house_t *s, const uint8_t *p, size_t n) {
    uint8_t eph[MOY_HOUSE_KEY], *out = s->tx + MOY_HOUSE_HEAD;
    moy_seal_random(eph, sizeof eph);
    if (n < 1u || p[0] != 0u || moy_house_shake(s->psk, eph, p + 1, n - 1u, out + 1, &s->k) != 0) {
        refuse(s, "Handshake MAC failure");     // the words a client knows a wrong key by
        return;
    }
    out[0] = 0;
    if (plain(s, 1u + MOY_HOUSE_ANSWER) >= 0) {
        s->phase = SEALED;
    }
}

// Whether an address to play is one on the web or in the house's network: no
// file, and nothing of the console's own.
static bool plays(const house_t *s, const char *url) {
    char host[MOY_URL_HOST_MAX];
    const char *path;
    int tls;
    uint16_t port;
    struct in_addr a;
    if (moy_url_parse(url, &tls, host, sizeof host, &port, &path) != 0) {
        return false;
    }
    if (inet_aton(host, &a)) {          // as the resolver reads it, 0x7f.1 too
        uint32_t ip = ntohl(a.s_addr);
        return ip >> 24 != 127u && ip >> 24 != 0u && a.s_addr != moy_conn_here(s->conn);
    }
    size_t n = strlen(s->now.name);
    return strcasecmp(host, "localhost") != 0
           && (strncasecmp(host, s->now.name, n) != 0
               || (host[n] != 0 && strcasecmp(host + n, ".local") != 0));
}

static void wished(house_t *s, moy_house_wish_t w[MOY_HOUSE_WISHES], int n) {
    bool some = false;
    lock();
    if (strcmp(s->typed, s->key) != 0 && strcmp(s->typed, s->fresh) != 0) {
        n = 0;                          // another app has it since: none of its business
    }
    for (int i = 0; i < n; i++) {
        if (w[i].kind == MOY_HOUSE_WPLAY && !plays(s, w[i].text)) {
            continue;
        }
        if (s->w_n == MOY_HOUSE_WAITING) {
            s->w_at = (uint8_t)((s->w_at + 1u) % MOY_HOUSE_WAITING);
            s->w_n--;
        }
        s->w[(s->w_at + s->w_n) % MOY_HOUSE_WAITING] = w[i];
        s->w_n++;
        some = true;
    }
    uint32_t owner = s->owner;
    unlock();
    if (some) {
        tell(owner);
    }
}

// The house wants the states: the app's side of it is up, and on the page the
// pairing is done.
static void arrived(house_t *s, uint32_t seen) {
    lock();
    bool pairs = shown(s) && !s->dialled;
    if (strcmp(s->typed, pairs ? s->fresh : s->key) != 0) {
        unlock();
        drop(s);                        // its key is no longer the one
        return;
    }
    if (pairs) {
        memcpy(s->key, s->typed, sizeof s->key);
        memcpy(s->at, s->peer, sizeof s->at);
        crypto_wipe(s->fresh, sizeof s->fresh);
        s->page = MOY_HOUSE_PPAIRED;
        s->keep = 1;
    } else if (s->dialled) {
        memcpy(s->at, s->peer, sizeof s->at);
    }
    s->old = !(seen & MOY_HOUSE_SDIALS);
    s->up = 1;
    s->told = 0;
    uint32_t owner = s->owner;
    unlock();
    tell(owner);
}

// A sealed body: answered, or a wish.
static void took(house_t *s, uint8_t *body, size_t n) {
    uint8_t *m;
    size_t mn;
    int type = moy_house_unseal(&s->k, body, n, &m, &mn);
    if (type < 0) {
        drop(s);
        return;
    }
    s->phase = UP;
    s->fails = s->pinged = 0;
    s->heard = moy_net_ms();
    char version[MOY_HOUSE_NAME] = "";
    uint32_t seen = s->wants, was = seen;
    moy_sb_t o = moy_sb_fixed(s->tx, sizeof s->tx);
    if (!moy_house_answer(&s->k, &o, &s->now, type, m, mn, &seen, version)) {
        moy_house_wish_t *w = moy_net_alloc_run(MOY_HOUSE_WISHES * sizeof *w);
        int got = w != NULL ? moy_house_wishes(&s->now, type, m, mn, w) : 0;
        if (got > 0) {
            wished(s, w, got);
        }
        moy_net_free(w);
        return;
    }
    if (version[0] != 0) {
        lock();
        memcpy(s->met, version, sizeof s->met);
        unlock();
    }
    s->wants = (uint8_t)seen;
    if (send_(s, &o) < 0) {
        return;
    }
    if (seen & MOY_HOUSE_SBYE) {
        drop(s);
    } else if ((seen & ~was) & MOY_HOUSE_SSTATES) {
        arrived(s, seen);
    }
}

static void framed(house_t *s, uint8_t *body, size_t n) {
    if (s->phase == HELLO) {
        s->phase = SHAKE;
        if (!s->dialled) {
            hello(s);
        }
    } else if (s->phase == SHAKE) {
        shake(s, body, n);
    } else {
        took(s, body, n);
    }
}

// The frames in rx, each whole one taken; the rest moved to its start.
static void frames(house_t *s) {
    uint32_t at = 0;
    while (s->conn != NULL && s->rx_n - at >= MOY_HOUSE_HEAD) {
        uint8_t *f = s->rx + at;
        uint32_t n = (uint32_t)f[1] << 8 | f[2];
        if (f[0] == 0u && s->phase == HELLO) {
            refuse(s, "encrypted only");    // asked in the clear, where nobody typed a key yet
            return;
        }
        if (f[0] != 1u || n > MOY_HOUSE_IN) {
            drop(s);                    // not the protocol, or nothing the console asked for
            return;
        }
        if (s->rx_n - at - MOY_HOUSE_HEAD < n) {
            break;
        }
        framed(s, f + MOY_HOUSE_HEAD, n);
        at += MOY_HOUSE_HEAD + n;
    }
    memmove(s->rx, s->rx + at, s->rx_n - at);
    s->rx_n -= at;
}

// The connection's bytes, if there are any: false where it waits for some.
static bool hears(house_t *s) {
    int k = moy_conn_read_now(s->conn, s->rx + s->rx_n, sizeof s->rx - s->rx_n);
    if (k == -MOY_HTTPC_EAGAIN) {
        return false;
    }
    if (k <= 0) {
        drop(s);
        return true;
    }
    s->rx_n += (uint32_t)k;
    frames(s);
    return true;
}

// The next caller at the page's door, taken: false where there is none.
static bool called(house_t *s) {
    uint32_t peer = 0;
    int fd = moy_http_accept(s->door_fd, &peer);
    if (fd < 0) {
        return false;
    }
    void *conn;
    if (moy_conn_from(fd, &conn) == 0) {
        drop(s);
        const uint8_t *a = (const uint8_t *)&peer;
        snprintf(s->peer, sizeof s->peer, "%u.%u.%u.%u", a[0], a[1], a[2], a[3]);
        met(s, conn, false);
    }
    return true;
}

// What an open connection is to be told, and how long it may stay silent.
static uint32_t keeps(house_t *s) {
    uint32_t t = moy_net_ms();
    if (s->phase != UP) {
        uint32_t gone = t - s->since;
        if (gone >= GREET_MS) {
            drop(s);
            return 0;
        }
        if (s->door == NULL) {
            return GREET_MS - gone;
        }
        return gone < YIELD_MS ? YIELD_MS - gone : called(s) ? 0u : 250u;
    }
    lock();
    bool told = s->told && s->up;
    s->told = 0;
    s->now = s->is;
    unlock();
    moy_sb_t o = moy_sb_fixed(s->tx, sizeof s->tx);
    if (told) {
        moy_house_states(&s->k, &o, &s->now);
    }
    uint32_t silent = t - s->heard, most = MOY_HOUSE_PING_MS + (s->pinged ? MOY_HOUSE_LOST_MS : 0u);
    if (silent >= most) {
        if (s->pinged) {
            drop(s);
            return 0;
        }
        s->pinged = 1;
        moy_house_ping(&s->k, &o);
        most += MOY_HOUSE_LOST_MS;
    }
    return send_(s, &o) < 0 ? 0 : most - silent;
}

// The page's listener: opened, asked, and closed with the page.
static uint32_t listens(house_t *s) {
    if (s->door == NULL) {
        if (!moy_net_open()) {
            return 500;                 // the station is on its way
        }
        int fd = moy_http_listen(PORT);
        if (fd < 0 || moy_conn_from(fd, &s->door) != 0) {
            lock();
            s->page = MOY_HOUSE_PFAILED;
            unlock();
            return 0;
        }
        s->door_fd = fd;
        lock();
        s->now = s->is;
        unlock();
        moy_wifi_mdns_house(&s->now);
    }
    return called(s) ? 0u : MOY_HOUSE_PAGE_MS;
}

static void shuts(house_t *s) {
    if (s->door != NULL) {
        moy_wifi_mdns_house(NULL);
        moy_conn_close(s->door);
        s->door = NULL;
    }
}

// The paired house called, when it is time to: how long until then.
static uint32_t dials(house_t *s) {
    char at[MOY_URL_HOST_MAX];
    void *conn;
    int32_t left = (int32_t)(s->dial_at - moy_net_ms());
    if (left > 0) {
        return (uint32_t)left;
    }
    lock();
    memcpy(at, s->at, sizeof at);
    unlock();
    if (s->fails >= SEEK_EVERY && s->fails % SEEK_EVERY == 0u) {
        // Another address may have the house now: only it has the key, so one
        // that is another's gets our name and nothing more.
        moy_wifi_mdns_find("_home-assistant", at, sizeof at);
    }
    if (moy_net_open() && moy_conn_open(at, PORT + 1u, MOY_CONN_PLAIN, &conn) == 0) {
        memcpy(s->peer, at, sizeof at);
        met(s, conn, true);
    }
    s->fails++;
    s->retry = s->retry < RETRY_MS ? RETRY_MS : s->retry * 2u < MOY_HOUSE_RETRY_MS ? s->retry * 2u : MOY_HOUSE_RETRY_MS;
    s->dial_at = moy_net_ms() + s->retry;
    return 0;
}

static bool wanted(const house_t *s) {
    return shown(s) || (s->owner != 0u && s->key[0] != 0);
}

// One pass, waiting at most `ms` in it: false where there is nothing to keep.
static bool pass(house_t *s, uint32_t ms) {
    lock();
    uint32_t left = MOY_HOUSE_PAGE_MS;
    if (shown(s)) {
        uint32_t gone = moy_net_ms() - s->page_at;
        left = gone < MOY_HOUSE_PAGE_MS ? MOY_HOUSE_PAGE_MS - gone : 0u;
        if (left == 0u) {
            s->page = MOY_HOUSE_PTIME;
            crypto_wipe(s->fresh, sizeof s->fresh);
            s->forgot = 1;              // and who came by its key, proven or not
        }
    }
    bool on = wanted(s), page = shown(s), forgot = s->forgot;
    s->forgot = 0;
    unlock();
    if (!on || forgot || (page && s->conn != NULL && s->phase == UP && s->dialled)) {
        if (s->conn != NULL && s->phase == UP) {
            moy_sb_t o = moy_sb_fixed(s->tx, sizeof s->tx);
            moy_house_bye(&s->k, &o);
            send_(s, &o);
        }
        drop(s);
    }
    if (!page) {
        shuts(s);
    }
    if (!on) {
        return false;
    }
    uint32_t wait = s->conn != NULL ? keeps(s) : page ? listens(s) : dials(s);
    if (s->conn != NULL && hears(s)) {
        return true;
    }
    wait = wait < ms ? wait : ms;
    wait = page && left < wait ? left : wait;
    if (wait > 0) {
        moy_conn_wait(s->conn != NULL ? s->conn : s->door, s->wake, wait);
    }
    return true;
}

// -- its life ----------------------------------------------------------------------------

// Under the lock, with no task: the block given back where nobody needs it.
static void settle(house_t *s) {
    uint32_t mask;
    if (s->live || s->owner != 0u || shown(s) || s->keep) {
        return;
    }
    s_house = NULL;
    moy_lease_wifi_release(MOY_LEASE_SHELL, TAG, TAG_N, &mask);
    crypto_wipe(s, sizeof *s);
    moy_net_free(s);
}

// The passes over: true where the task ends with them, `s` maybe gone. The
// check and the end are one, so an app that opens it now makes a task anew.
static bool ends(house_t *s) {
    lock();
    bool over = !wanted(s);
    if (over) {
        moy_wake_close(s->wake);
        s->wake = -1;
        s->live = 0;
        settle(s);
    }
    unlock();
    return over;
}

#ifdef MOY_ON_BOARD
static void task(void *arg) {
    do {
        while (pass(arg, 60000u)) {
        }
    } while (!ends(arg));
    moy_task_delete(MOY_TASK_HOUSE, NULL);
}
#else
int moy_house_host_pass(uint32_t ms) {
    house_t *s = s_house;
    return s != NULL && s->live && (pass(s, ms) || !ends(s));
}
#endif

// Under the lock: the task told, or made where there is work and none.
static int nudge(house_t *s) {
    if (s->live) {
        moy_wake_give(s->wake);
        return 0;
    }
    if (!wanted(s)) {
        return 0;
    }
    s->wake = moy_wake_open();
    if (s->wake < 0) {
        return -ENOMEM;
    }
    s->live = 1;
    #ifdef MOY_ON_BOARD
    if (!moy_task_spawn(MOY_TASK_HOUSE, task, s, NULL)) {
        s->live = 0;
        moy_wake_close(s->wake);
        s->wake = -1;
        return -ENOMEM;
    }
    #endif
    return 0;
}

// -- the calls -----------------------------------------------------------------------------

static moy_house_is_t s_as;             // the console's names (moy_house_as)

static void named(moy_house_is_t *is) {
    memcpy(is->name, s_as.name, sizeof is->name);
    memcpy(is->title, s_as.title, sizeof is->title);
    memcpy(is->board, s_as.board, sizeof is->board);
    memcpy(is->version, s_as.version, sizeof is->version);
}

void moy_house_as(const char *name, const char *title, const char *board, const char *version) {
    lock();
    snprintf(s_as.name, sizeof s_as.name, "%s", name);
    snprintf(s_as.title, sizeof s_as.title, "%s", title);
    snprintf(s_as.board, sizeof s_as.board, "%s", board);
    snprintf(s_as.version, sizeof s_as.version, "%s", version);
    if (s_house != NULL) {
        named(&s_house->is);
    }
    unlock();
}

int moy_house_open(uint32_t owner, uint32_t things) {
    char key[MOY_HOUSE_TYPED] = "", at[MOY_URL_HOST_MAX] = "", app[MOY_EVQ_APP] = "";
    if (moy_evq_app != NULL && moy_evq_app(owner) != NULL) {
        snprintf(app, sizeof app, "%s", moy_evq_app(owner));
    }
    if (owner == 0u || app[0] == 0 || things == 0u
        || (things & ~(uint32_t)(MOY_HOUSE_SPEAKER | MOY_HOUSE_SCREEN | MOY_HOUSE_MESSAGE)) != 0u) {
        return -EINVAL;
    }
    moy_vault_house(app, key, sizeof key, at, sizeof at);
    lock();
    house_t *s = s_house;
    int rc = 0;
    uint32_t mask;
    if (s != NULL && s->owner != owner && (s->owner != 0u || s->keep)) {
        rc = -EBUSY;
    } else if (s == NULL) {
        s = moy_net_alloc_run(sizeof *s);
        if (s == NULL) {
            rc = -ENOMEM;
        } else {
            memset(s, 0, sizeof *s);
            s->wake = -1;
            s_house = s;
        }
    }
    if (rc == 0 && moy_lease_wifi_hold(owner, TAG, TAG_N, &mask) != MOY_LEASE_OK) {
        rc = -ENOMEM;
        settle(s);
    }
    if (rc == 0) {
        if (s->owner != owner && (strcmp(s->app, app) != 0 || strcmp(s->key, key) != 0)) {
            memcpy(s->app, app, sizeof s->app);
            memcpy(s->key, key, sizeof s->key);
            memcpy(s->at, at, sizeof s->at);
            s->met[0] = 0;
            s->up = s->old = 0;
            s->forgot = 1;              // who came by another app's key goes
        }
        s->owner = owner;
        named(&s->is);
        uint8_t m[6] = { 0 };
        moy_wifi_mac(m);                // loads the radio's driver, which is held by now
        snprintf(s->is.mac, sizeof s->is.mac, "%02x%02x%02x%02x%02x%02x", m[0], m[1], m[2], m[3],
                 m[4], m[5]);
        s->is.things = (uint8_t)things;
        s->is.play = MOY_HOUSE_IDLE;
        s->is.rate = 22050;
        s->is.channels = 1;
        s->is.lit = 1;
        s->is.volume = s->is.light = 100;
        s->w_n = 0;
        s->forgot |= s->up;             // what is offered may be new: listed again
        rc = nudge(s);
        if (rc != 0) {
            s->owner = 0;
            moy_lease_wifi_release(owner, TAG, TAG_N, &mask);
            settle(s);
        }
    }
    unlock();
    crypto_wipe(key, sizeof key);
    return rc;
}

// Under the lock: the house of its owner, or NULL.
static house_t *of(uint32_t owner) {
    return s_house != NULL && owner != 0u && s_house->owner == owner ? s_house : NULL;
}

int moy_house_close(uint32_t owner) {
    lock();
    house_t *s = of(owner);
    if (s != NULL) {
        uint32_t mask;
        if (s->live && s->up) {         // the radio stays for the goodbye
            moy_lease_wifi_hold(MOY_LEASE_SHELL, TAG, TAG_N, &mask);
        }
        moy_lease_wifi_release(owner, TAG, TAG_N, &mask);
        s->owner = 0;
        if (shown(s)) {                 // nothing is left to pair
            s->page = MOY_HOUSE_PNONE;
        }
        nudge(s);
        settle(s);
    }
    unlock();
    return s != NULL ? 0 : -EINVAL;
}

int moy_house_state(uint32_t owner) {
    lock();
    const house_t *s = of(owner);
    int st = s == NULL ? -EINVAL : s->up ? MOY_HOUSE_HERE : s->key[0] == 0 ? MOY_HOUSE_UNPAIRED
             : s->old ? MOY_HOUSE_OLD : MOY_HOUSE_AWAY;
    unlock();
    return st;
}

// `text` as a word's value: every byte but a letter, a digit and -._~/:?=
// written %xx (moy_dev.h's words).
static size_t spelt(char *out, size_t cap, size_t n, const char *text) {
    static const char HEX[] = "0123456789abcdef";
    for (; *text != 0; text++) {
        uint8_t c = (uint8_t)*text;
        bool plain_ = (c >= '0' && c <= '9') || ((c | 32) >= 'a' && (c | 32) <= 'z')
                      || strchr("-._~/:?=", c) != NULL;
        if (n + 4u > cap) {
            return cap;
        }
        if (plain_) {
            out[n++] = (char)c;
        } else {
            out[n++] = '%';
            out[n++] = HEX[c >> 4];
            out[n++] = HEX[c & 15];
        }
    }
    out[n] = 0;
    return n;
}

static int words(const moy_house_wish_t *w, char *out, size_t cap) {
    size_t n = 0;
    switch (w->kind) {
        case MOY_HOUSE_WPLAY:
            n = (size_t)snprintf(out, cap, "want=play announce=%d url=", w->a);
            n = spelt(out, cap, n, w->text);
            break;
        case MOY_HOUSE_WSAY:
            n = spelt(out, cap, (size_t)snprintf(out, cap, "want=message title="), w->title);
            if (n + 8u < cap) {
                n += (size_t)snprintf(out + n, cap - n, " text=");
                n = spelt(out, cap, n, w->text);
            }
            break;
        case MOY_HOUSE_WVOLUME: n = (size_t)snprintf(out, cap, "want=volume to=%d", w->a); break;
        case MOY_HOUSE_WMUTE: n = (size_t)snprintf(out, cap, "want=mute on=%d", w->a); break;
        case MOY_HOUSE_WLIGHT:
            n = (size_t)snprintf(out, cap, "want=screen");
            if (w->a >= 0) {
                n += (size_t)snprintf(out + n, cap - n, " on=%d", w->a);
            }
            if (w->b >= 0) {
                n += (size_t)snprintf(out + n, cap - n, " level=%d", w->b);
            }
            break;
        default:
            n = (size_t)snprintf(out, cap, "want=%s", w->kind == MOY_HOUSE_WPAUSE ? "pause"
                                 : w->kind == MOY_HOUSE_WRESUME ? "resume" : "stop");
            break;
    }
    return n < cap ? (int)n : -EMSGSIZE;
}

int moy_house_read(uint32_t owner, void *buf, size_t cap) {
    int n = 0;
    if (cap < MOY_HOUSE_LINE) {
        return -EINVAL;
    }
    lock();
    house_t *s = of(owner);
    if (s == NULL) {
        n = -EINVAL;
    } else if (s->w_n > 0) {
        n = words(&s->w[s->w_at], buf, cap);
        s->w_at = (uint8_t)((s->w_at + 1u) % MOY_HOUSE_WAITING);
        s->w_n--;
    }
    unlock();
    return n;
}

static bool within(int v, int most) {
    return v >= -1 && v <= most;
}

int moy_house_say(uint32_t owner, int play, int volume, int muted, int lit, int light) {
    if (!within(play, MOY_HOUSE_PAUSED) || play == 0 || !within(volume, 100) || !within(muted, 1)
        || !within(lit, 1) || !within(light, 100)) {
        return -EINVAL;
    }
    lock();
    house_t *s = of(owner);
    if (s != NULL) {
        moy_house_is_t was = s->is;
        s->is.play = play < 0 ? was.play : (uint8_t)play;
        s->is.volume = volume < 0 ? was.volume : (uint8_t)volume;
        s->is.muted = muted < 0 ? was.muted : (uint8_t)muted;
        s->is.lit = lit < 0 ? was.lit : (uint8_t)lit;
        s->is.light = light < 0 ? was.light : (uint8_t)light;
        if (memcmp(&was, &s->is, sizeof was) != 0) {
            s->told = 1;
            nudge(s);
        }
    }
    unlock();
    return s != NULL ? 0 : -EINVAL;
}

// -- the page's ------------------------------------------------------------------------------

static char s_text[MOY_HOUSE_TYPED];    // moy_house_pair's answer, moy_house_met's

const char *moy_house_pair(void) {
    uint8_t raw[MOY_HOUSE_KEY];
    moy_seal_random(raw, sizeof raw);
    s_text[0] = 0;
    lock();
    house_t *s = s_house;
    if (s != NULL && s->owner != 0u) {
        s_text[moy_b64_encode(raw, sizeof raw, s_text, 0)] = 0;
        memcpy(s->fresh, s_text, sizeof s->fresh);
        s->page = MOY_HOUSE_PSHOWN;
        s->page_at = moy_net_ms();
        s->forgot = 1;                  // who came by the last key goes with it
        if (nudge(s) != 0) {
            s->page = MOY_HOUSE_PFAILED;
            s_text[0] = 0;
        }
    }
    unlock();
    crypto_wipe(raw, sizeof raw);
    return s_text;
}

// A pairing done goes to NVS from the page's task, whose stack may write it.
int moy_house_pairing(void) {
    char key[MOY_HOUSE_TYPED] = "", at[MOY_URL_HOST_MAX] = "", app[MOY_EVQ_APP] = "";
    lock();
    house_t *s = s_house;
    int page = s != NULL ? s->page : MOY_HOUSE_PNONE;
    bool keep = s != NULL && s->keep;
    if (keep) {
        memcpy(app, s->app, sizeof app);
        memcpy(key, s->key, sizeof key);
        memcpy(at, s->at, sizeof at);
        s->keep = 0;
    }
    unlock();
    if (keep && moy_vault_house_set(app, key, at) != 0) {
        page = MOY_HOUSE_PFAILED;       // not kept: no pairing, and whoever is in goes
        lock();
        if (s_house == s && strcmp(s->key, key) == 0) {
            crypto_wipe(s->key, sizeof s->key);
            s->at[0] = 0;
            s->page = MOY_HOUSE_PFAILED;
            s->forgot = 1;
            nudge(s);
        }
        unlock();
    }
    crypto_wipe(key, sizeof key);
    return page;
}

void moy_house_pair_stop(void) {
    moy_house_pairing();
    lock();
    house_t *s = s_house;
    crypto_wipe(s_text, sizeof s_text);
    if (s != NULL) {
        s->page = MOY_HOUSE_PNONE;
        crypto_wipe(s->fresh, sizeof s->fresh);
        nudge(s);
        settle(s);
    }
    unlock();
}

int moy_house_takes(void) {
    char key[MOY_HOUSE_TYPED], at[MOY_URL_HOST_MAX], app[MOY_EVQ_APP] = "";
    lock();
    if (s_house != NULL && s_house->owner != 0u) {
        memcpy(app, s_house->app, sizeof app);
    }
    unlock();
    int whose = moy_vault_house(app, key, sizeof key, at, sizeof at);
    crypto_wipe(key, sizeof key);
    return app[0] != 0 && whose < 0;
}

const char *moy_house_met(void) {
    lock();
    snprintf(s_text, sizeof s_text, "%s", s_house != NULL ? s_house->met : "");
    unlock();
    return s_text;
}

int moy_house_forget(void) {
    int rc = moy_vault_house_set("", "", "");
    lock();
    house_t *s = s_house;
    if (s != NULL) {
        crypto_wipe(s->key, sizeof s->key);
        s->at[0] = s->met[0] = 0;
        s->old = s->keep = 0;
        s->forgot = 1;
        if (s->live) {
            moy_wake_give(s->wake);
        }
    }
    unlock();
    return rc;
}
#endif
