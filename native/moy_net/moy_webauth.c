// moy_webauth: the webhost's sign-in, its board end. The protocol is
// moy_seal.h's; the routes and the backoff's rules are moy_webhost.c's
// header. What this file holds:
//
// THE KEYS FILE, `<system>/webkeys`, the shell's /etc/webkeys: the board's id
// on its first line ("moy-webkeys 1 ID") and a paired browser a line, "KID
// KEY CREATED SEEN NAME" (hex, hex, Unix seconds, moy_unix_time; the browser's
// own name for itself). Read at config, written whole (through a .tmp and a
// replace) when a browser pairs, is dropped, or was last seen an hour or more
// before a sign-in. MOY_WA_KEYS are kept: a new browser's takes a free
// place, else that of the least recently seen browser not signed in now, so
// one in use is never signed out by another's pairing. Its keys are
// secrets: the file is the owner's, as system/password is, and no route
// serves it.
//
// THE CHALLENGES: a hello's nonce is its source's (the peer's address), good
// for MOY_WA_NONCE_MS and one credential from that source, right or wrong. A
// source holds MOY_WA_PEER_CHALLENGES: its next hello takes the place of its
// own oldest one, so a source's flood evicts its own. Otherwise a hello takes
// a free slot, else another source's oldest one still waiting for its
// credential (never a PAKE's, never one waiting for its confirm), else is
// answered 503. A credential whose nonce is gone or stale is answered 409
// {"error":"nonce"} and counts nothing: the page asks for another.
//
// THE SESSIONS: MOY_WA_SESSIONS, each the keys of one sign-in, ended by
// MOY_WA_SESSION_MS unused, by a newer sign-in needing its slot (the least
// recently used goes), by its browser's key being dropped, or, every one, by
// the password changing. An upgraded stream (the web terminal, the live
// socket: MOY_WA_TERM, MOY_WA_LIVE) ends with its session; its frames from
// the page count as the session's use. Each is one page's at a time, and the
// newest signed-in page to ask for it has it (owner, 2026-11-25): another
// session's request takes it (moy_wa_take), and the page that held it is
// told so and asks for it again only at its user's word. A request's
// sequence number is taken once: above the highest seen, or within
// MOY_WA_WINDOW below it and not yet taken (a page's parallel requests can
// arrive out of order; none arrives twice).
//
// THE CLOCK is moy_net_ms64, which never wraps, so nothing timed here (a
// nonce, a session, the QR's token, a window) comes back to life after 2^32
// ms; a token found expired is wiped all the same.
//
// THE PAKE runs on a worker (a board's task with a PSRAM stack, made by the
// first and ended JOB_IDLE_MS after the last, so an idle board holds no
// stack for it; a host's thread), so the console's task never waits for the
// curve. Its answer goes out at a later poll (moy_wa_later).
// A PAKE counts as a wrong password from its start, and its confirm clears
// it, so a run left unconfirmed spends a guess.

#include "moy_cold.h"
#include "moy_tasks.h"

#include "moy_platform.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "moy_codec.h"
#include "moy_json.h"
#include "moy_net.h"
#include "moy_vol.h"
#include "moy_webauth.h"

#ifdef MOY_ON_BOARD
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/task.h"
#else
#include <pthread.h>
#endif

#if __has_include("moy_flush.h")
#include "moy_flush.h"
#else
bool moy_flush_drain(void);
#endif
#pragma weak moy_flush_drain
// The web terminal's bridge (native/moy_tty/moy_tty_ws.c): end its session,
// and how long ago its page last sent a frame.
#if __has_include("moy_tty.h")
#include "moy_tty.h"
#else
void moy_web_term_cut(int taken);
uint32_t moy_web_term_idle_ms(void);
#endif
#pragma weak moy_web_term_cut
#pragma weak moy_web_term_idle_ms
// The live socket's (moy_live.c), the same two.
void moy_web_live_cut(int taken);
uint32_t moy_web_live_idle_ms(void);
#pragma weak moy_web_live_cut
#pragma weak moy_web_live_idle_ms

int moy_store_on_vm(void);
#pragma weak moy_store_on_vm

// The panel feeder drained before a store op, on the VM's task alone (the
// drain is the VM's call); any other task's op waits at its bus gate.
static void drain(void) {
    if (moy_flush_drain != NULL && (moy_store_on_vm == NULL || moy_store_on_vm())) {
        moy_flush_drain();
    }
}

#define KEYS_FILE "/webkeys"
#define PW_FILE "/password"
#define CLAIM_FILE "/claim"
#define FILE_MAX 4096
#define SEEN_EVERY_S 3600
#define SALT_MAX 64

typedef struct {
    uint8_t used;
    uint8_t kid[MOY_SEAL_KID], key[MOY_SEAL_KEY];
    int64_t created, seen;
    char name[MOY_WA_NAME];
} wkey_t;

enum { CH_FREE, CH_ISSUED, CH_PAKE, CH_CONFIRM };

typedef struct {
    uint8_t state;
    uint8_t nb[MOY_SEAL_RAND], nc[MOY_SEAL_RAND];
    uint32_t peer;
    uint64_t at;
    uint8_t ke[MOY_SEAL_KEY], ca[MOY_SEAL_MAC];
    char name[MOY_WA_NAME];
} chal_t;

typedef struct {
    uint8_t used, lived;                // lived: its page had the live socket
    uint8_t sid[MOY_SEAL_SID], kid[MOY_SEAL_KID];
    moy_seal_keys_t k;
    uint64_t top, win;
    uint64_t at;
} sess_t;

typedef struct {
    uint32_t peer;                      // the address
    uint64_t seen, until;               // its last try, its window's end (0: none)
    uint16_t fails;                     // wrong credentials since its last right one
    uint8_t used, paired;               // paired: signed in since the count was cleared
} src_t;

enum { JOB_IDLE, JOB_RUN, JOB_DONE };

typedef struct {
    int state;                          // JOB_*, read and written atomically
    int slot;
    moy_seal_hs_t hs;
    uint8_t w0[32], l[MOY_SEAL_POINT], x[MOY_SEAL_POINT];
    uint8_t y[MOY_SEAL_POINT], ke[MOY_SEAL_KEY], ca[MOY_SEAL_MAC], cb[MOY_SEAL_MAC];
    int err;
} job_t;

typedef struct {
    uint8_t on;
    char dir[MOY_WEB_PATH_MAX];
    uint8_t id[MOY_SEAL_RAND];
    wkey_t keys[MOY_WA_KEYS];
    chal_t ch[MOY_WA_CHALLENGES];
    sess_t ss[MOY_WA_SESSIONS];
    uint8_t token[MOY_SEAL_RAND];
    uint64_t token_at;
    uint8_t claim[MOY_SEAL_RAND];
    uint8_t token_on, claim_on, paired, claimed;
    uint8_t unread;                     // the keys file would not read: never save over it
    int8_t fresh;                       // the session signed_in made last, its slot + 1
    struct {
        uint8_t on;
        uint8_t kid[MOY_SEAL_KID], sid[MOY_SEAL_SID];
    } st[MOY_WA_STREAMS];
    src_t src[MOY_WEB_AUTH_SOURCES];
    uint32_t all_fails;
    uint64_t all_last, all_until;
    job_t job;
    uintptr_t worker;
    char text[FILE_MAX];                // the keys file, read or being written
} wa_t;

static int s_cable;                     // moy_wa_cable: this board pairs over the cable

static wa_t *A;
static moy_mutex_t s_mu = MOY_RMUTEX_INIT;

static int64_t now_s(void) {
    return moy_unix_time();
}

// A board's printf and scanf (newlib nano) have no %lld: a time's decimal is
// written here, ending at `buf`'s end, and read back with strtoll.
static const char *dec64(int64_t v, char *buf, size_t cap) {
    char *p = buf + cap;
    uint64_t u = v < 0 ? 0u - (uint64_t)v : (uint64_t)v;
    *--p = '\0';
    do {
        *--p = (char)('0' + u % 10u);
        u /= 10u;
    } while (u);
    if (v < 0) {
        *--p = '-';
    }
    return p;
}

int moy_wa_scan_times(const char *p, long long *a, long long *b, const char **rest) {
    char *e;
    *a = strtoll(p, &e, 10);
    if (e == p) {
        return 0;
    }
    p = e;
    *b = strtoll(p, &e, 10);
    if (e == p) {
        return 0;
    }
    for (p = e; *p == ' '; p++) {
    }
    *rest = p;
    return 1;
}

static int fresh(uint64_t at, uint32_t ms) {
    return moy_net_ms64() - at < ms;
}

// -- the store ------------------------------------------------------------------------

static void path_of(char *out, size_t cap, const char *leaf) {
    snprintf(out, cap, "%s%s", A->dir, leaf);
}

// The file at `leaf` into A->text, NUL-terminated: its length, or the
// negative errno of what failed. -MOY_ENOENT alone says there is no such
// file: a volume that is away or a read that broke off is another.
static int read_text(const char *leaf) {
    char path[MOY_WEB_PATH_MAX + 16];
    path_of(path, sizeof path, leaf);
    drain();
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f = NULL;
    int g = moy_vol_gate_enter(path);
    int n = -MOY_EIO;
    if (moy_vol_at(path, &v, &rest) == 0) {
        int rc = moy_vol_open(&v, rest, MOY_VOL_READ, &f);
        n = rc > 0 ? -rc : -MOY_EIO;
    }
    if (f != NULL) {
        size_t got = 0, k = 1;
        int rc = 0;
        while (got < FILE_MAX - 1u && k > 0 && rc == 0) {
            rc = moy_vol_read(f, A->text + got, FILE_MAX - 1u - got, &k);
            got += rc == 0 ? k : 0;
        }
        moy_vol_close(f);
        A->text[got] = '\0';
        n = rc == 0 ? (int)got : -MOY_EIO;
    }
    moy_vol_gate_leave(g);
    return n;
}

// A->text's n bytes as the file at `leaf`, through a .tmp and a replace.
static int write_text(const char *leaf, size_t n) {
    char path[MOY_WEB_PATH_MAX + 16], tmp[MOY_WEB_PATH_MAX + 20];
    path_of(path, sizeof path, leaf);
    snprintf(tmp, sizeof tmp, "%s.tmp", path);
    drain();
    moy_vol_t v;
    const char *rest, *trest;
    moy_vol_file_t *f = NULL;
    int g = moy_vol_gate_enter(path);
    int rc = moy_vol_at(path, &v, &rest);
    if (rc == 0) {
        moy_vol_mkdir(&v, A->dir + (rest - path));
        rc = moy_vol_at(tmp, &v, &trest);
    }
    if (rc == 0) {
        rc = moy_vol_open(&v, trest, MOY_VOL_WRITE, &f);
    }
    if (rc == 0) {
        rc = moy_vol_write(f, A->text, n);
        int c = moy_vol_close(f);
        rc = rc ? rc : c;
    }
    if (rc == 0) {
        rc = moy_vol_replace(&v, trest, rest);
    }
    moy_vol_gate_leave(g);
    if (rc != 0) {
        printf("WEBAUTH %s not saved: %d\n", leaf + 1, rc);
    }
    return rc;
}

static void save(void) {
    if (A->unread) {
        return;                         // the file holds what this table does not
    }
    char id[2 * MOY_SEAL_RAND + 1];
    moy_hex_encode(A->id, MOY_SEAL_RAND, id);
    size_t n = (size_t)snprintf(A->text, FILE_MAX, "moy-webkeys 1 %s\n", id);
    for (int i = 0; i < MOY_WA_KEYS && n < FILE_MAX; i++) {
        wkey_t *k = &A->keys[i];
        if (!k->used) {
            continue;
        }
        char kid[2 * MOY_SEAL_KID + 1], key[2 * MOY_SEAL_KEY + 1];
        moy_hex_encode(k->kid, MOY_SEAL_KID, kid);
        moy_hex_encode(k->key, MOY_SEAL_KEY, key);
        char cr[24], se[24];
        n += (size_t)snprintf(A->text + n, FILE_MAX - n, "%s %s %s %s %s\n", kid, key,
                              dec64(k->created, cr, sizeof cr), dec64(k->seen, se, sizeof se),
                              k->name);
    }
    if (n < FILE_MAX) {
        write_text(KEYS_FILE, n);
    }
    moy_seal_wipe(A->text, sizeof A->text);
}

// The table from its file. No file is a fresh board id and nothing paired,
// saved at once; a file that will not read now is no such thing: the table is
// `unread`, never saved, and table_read reads it again at the next use.
static void load(void) {
    memset(A->keys, 0, sizeof A->keys);
    int n = read_text(KEYS_FILE), healed = 0;
    if (n == -MOY_ENOENT) {
        // a card's replace takes the old file away before the new one has its
        // name: a power cut between leaves the whole table in the .tmp
        n = read_text(KEYS_FILE ".tmp");
        healed = n > 0;
    }
    A->unread = n < 0 && n != -MOY_ENOENT;
    if (A->unread) {
        printf("WEBAUTH %s not read: %d\n", KEYS_FILE + 1, -n);
        moy_seal_random(A->id, MOY_SEAL_RAND);
        return;
    }
    const char *p = A->text, *end = A->text + (n > 0 ? n : 0);
    int have_id = 0, k = 0;
    while (p < end) {
        const char *e = memchr(p, '\n', (size_t)(end - p));
        if (e == NULL) {
            e = end;
        }
        size_t ln = (size_t)(e - p);
        if (!have_id) {
            have_id = ln == 14 + 2 * MOY_SEAL_RAND && memcmp(p, "moy-webkeys 1 ", 14) == 0
                      && moy_hex_decode(p + 14, 2 * MOY_SEAL_RAND, A->id, MOY_SEAL_RAND);
            if (!have_id) {
                break;                  // not ours: a fresh id, and nothing paired
            }
        } else if (k < MOY_WA_KEYS && ln > 2 * MOY_SEAL_KID + 2 * MOY_SEAL_KEY + 6) {
            wkey_t *w = &A->keys[k];
            char line[160];
            size_t c = ln < sizeof line - 1 ? ln : sizeof line - 1;
            memcpy(line, p, c);
            line[c] = '\0';
            char kid[24], key[40];
            long long cr = 0, se = 0;
            int at = 0;
            const char *name = "";
            if (sscanf(line, "%20s %36s%n", kid, key, &at) == 2 && at > 0
                && moy_wa_scan_times(line + at, &cr, &se, &name)
                && moy_hex_decode(kid, strlen(kid), w->kid, MOY_SEAL_KID)
                && moy_hex_decode(key, strlen(key), w->key, MOY_SEAL_KEY)) {
                w->used = 1;
                w->created = cr;
                w->seen = se;
                snprintf(w->name, sizeof w->name, "%s", name);
                k++;
            }
            moy_seal_wipe(line, sizeof line);
        }
        p = e + 1;
    }
    moy_seal_wipe(A->text, sizeof A->text);
    if (!have_id) {
        moy_seal_random(A->id, MOY_SEAL_RAND);
        memset(A->keys, 0, sizeof A->keys);
    }
    if (!have_id || healed) {
        save();
    }
}

static int table_read(void) {
    if (A->unread) {
        load();
    }
    return !A->unread;
}

// The password's record from system/password (moy_seal.h, THE PASSWORD): its
// rounds, salt, w0 and L, 1; else 0 (none set, or a record of another form).
static int password(uint32_t *iter, char salt[SALT_MAX], uint8_t w0[32],
                    uint8_t l[MOY_SEAL_POINT]) {
    int n = read_text(PW_FILE);
    int ok = n > 0 && moy_seal_pw_parse(A->text, (size_t)n, iter, salt, SALT_MAX, w0, l);
    moy_seal_wipe(A->text, sizeof A->text);
    return ok;
}

// -- the backoff (moy_webhost.c's header) -------------------------------------------------

static uint32_t left(uint64_t until, uint64_t now) {
    return until > now ? (uint32_t)(until - now) : 0u;
}

static uint32_t window(uint32_t past) {
    uint32_t ms = MOY_WEB_AUTH_WAIT_MS << (past < 16u ? past : 16u);
    return ms < MOY_WEB_AUTH_WAIT_MAX_MS ? ms : MOY_WEB_AUTH_WAIT_MAX_MS;
}

// The source's record, or a new one in place of the least recently seen, a
// signed-in source's last.
static src_t *source(uint32_t peer, uint64_t now) {
    src_t *best = NULL;
    for (int i = 0; i < MOY_WEB_AUTH_SOURCES; i++) {
        src_t *s = &A->src[i];
        if (s->used && s->peer == peer) {
            s->seen = now;
            return s;
        }
        if (best == NULL || !s->used
            || (best->used && (s->paired < best->paired
                               || (s->paired == best->paired && s->seen < best->seen)))) {
            best = s;
        }
    }
    memset(best, 0, sizeof(*best));
    best->used = 1;
    best->peer = peer;
    best->seen = now;
    return best;
}

// The count from anywhere: past the free ones it leaks one wrong credential
// per MOY_WEB_AUTH_DECAY_MS with none newer, so a wait buys a guess a
// DECAY_MS and more addresses buy none; within them it clears after
// MOY_WEB_AUTH_FORGET_MS with none newer.
static void all_decay(uint64_t now) {
    uint64_t q = now > A->all_last ? now - A->all_last : 0u;
    if (A->all_fails > MOY_WEB_AUTH_FREE_ALL && q >= MOY_WEB_AUTH_DECAY_MS) {
        uint64_t k = q / MOY_WEB_AUTH_DECAY_MS;
        uint32_t over = A->all_fails - MOY_WEB_AUTH_FREE_ALL;
        k = k < over ? k : over;
        A->all_fails -= (uint32_t)k;
        A->all_last += k * MOY_WEB_AUTH_DECAY_MS;
        q -= k * MOY_WEB_AUTH_DECAY_MS;
    }
    if (A->all_fails <= MOY_WEB_AUTH_FREE_ALL) {
        A->all_until = 0;
        if (q >= MOY_WEB_AUTH_FORGET_MS) {
            A->all_fails = 0;
        }
    }
}

// The ms `peer` waits: its own window, and with `all` the one from anywhere
// too, unless it signed in since that count was cleared.
static uint32_t wait_of(uint32_t peer, int all) {
    uint64_t now = moy_net_ms64();
    all_decay(now);
    src_t *s = source(peer, now);
    uint32_t w = left(s->until, now);
    if (all && !s->paired) {
        uint32_t a = left(A->all_until, now);
        w = a > w ? a : w;
    }
    return w;
}

static uint32_t wa_wait(uint32_t peer) {
    if (A == NULL || !A->on) {
        return 0;
    }
    return wait_of(peer, 1);
}

static void wa_note(uint32_t peer, int ok) {
    if (A == NULL || !A->on) {
        return;
    }
    uint64_t now = moy_net_ms64();
    all_decay(now);
    src_t *s = source(peer, now);
    if (ok) {
        s->fails = 0;
        s->until = 0;
        s->paired = 1;
        return;
    }
    if (s->fails < UINT16_MAX) {
        s->fails++;
    }
    if (s->fails > MOY_WEB_AUTH_FREE) {
        s->until = now + window(s->fails - MOY_WEB_AUTH_FREE - 1u);
    }
    A->all_fails++;
    A->all_last = now;
    if (A->all_fails > MOY_WEB_AUTH_FREE_ALL) {
        A->all_until = now + window(A->all_fails - MOY_WEB_AUTH_FREE_ALL - 1u);
    }
}

// -- the claim's file (THE CLAIM) --------------------------------------------------------

static int has_password(void) {
    uint32_t iter;
    char salt[SALT_MAX];
    uint8_t w0[32], l[MOY_SEAL_POINT];
    int has = password(&iter, salt, w0, l);
    moy_seal_wipe(w0, sizeof w0);
    return has;
}

static void claim_drop(void) {
    char path[MOY_WEB_PATH_MAX + 16];
    moy_seal_wipe(A->claim, sizeof A->claim);
    A->claim_on = 0;
    path_of(path, sizeof path, CLAIM_FILE);
    moy_vol_t v;
    const char *rest;
    int g = moy_vol_gate_enter(path);
    if (moy_vol_at(path, &v, &rest) == 0) {
        moy_vol_remove(&v, rest);
    }
    moy_vol_gate_leave(g);
}

static void claim_mint(void) {
    moy_seal_random(A->claim, MOY_SEAL_RAND);
    A->claim_on = 1;
    moy_hex_encode(A->claim, MOY_SEAL_RAND, A->text);
    A->text[2 * MOY_SEAL_RAND] = '\n';
    write_text(CLAIM_FILE, 2 * MOY_SEAL_RAND + 1);
    moy_seal_wipe(A->text, sizeof A->text);
}

// A board with no password takes back the claim it kept; one with a password
// drops it, since a claim minted to replace a password lasts one boot.
static void claim_load(void) {
    int n = read_text(CLAIM_FILE);
    int ok = n >= 2 * MOY_SEAL_RAND
             && moy_hex_decode(A->text, 2 * MOY_SEAL_RAND, A->claim, MOY_SEAL_RAND);
    moy_seal_wipe(A->text, sizeof A->text);
    if (ok && !has_password()) {
        A->claim_on = 1;
    } else if (n >= 0) {
        claim_drop();
    }
}

// -- configuration ----------------------------------------------------------------------

static int wa_config(const char *system_dir) {
    if (A == NULL) {
        A = moy_net_alloc_lasting(sizeof *A);
        if (A == NULL) {
            return MOY_ENOMEM;
        }
    }
    if (system_dir == NULL || system_dir[0] == '\0') {
        A->on = 0;
        return 0;
    }
    if (strlen(system_dir) >= sizeof A->dir) {
        return MOY_EINVAL;              // never a sign-in over a path cut short
    }
    if (A->on && strcmp(A->dir, system_dir) == 0) {
        return 0;
    }
    snprintf(A->dir, sizeof A->dir, "%s", system_dir);
    memset(A->ss, 0, sizeof A->ss);
    memset(A->ch, 0, sizeof A->ch);
    memset(A->src, 0, sizeof A->src);
    A->all_fails = 0;
    A->all_last = A->all_until = 0;
    moy_seal_wipe(A->token, sizeof A->token);
    A->token_on = 0;
    moy_seal_wipe(A->claim, sizeof A->claim);
    A->claim_on = 0;
    A->on = 1;
    load();
    claim_load();
    return 0;
}

static int wa_open(void) {
    #if MOY_ON_BOARD
    return 0;
    #else
    return A == NULL || !A->on;
    #endif
}

static void wa_board_id(char out[2 * MOY_SEAL_RAND + 1]) {
    if (A == NULL || !A->on) {
        out[0] = '\0';
        return;
    }
    table_read();
    moy_hex_encode(A->id, MOY_SEAL_RAND, out);
}

static void wa_token(char out[2 * MOY_SEAL_RAND + 1]) {
    if (A == NULL || !A->on) {
        out[0] = '\0';
        return;
    }
    moy_seal_random(A->token, MOY_SEAL_RAND);
    A->token_at = moy_net_ms64();
    A->token_on = 1;
    moy_hex_encode(A->token, MOY_SEAL_RAND, out);
}

static void wa_claim(char out[2 * MOY_SEAL_RAND + 1]) {
    out[0] = '\0';
    if (A == NULL || !A->on || has_password()) {
        return;
    }
    if (!A->claim_on) {
        claim_mint();
    }
    moy_hex_encode(A->claim, MOY_SEAL_RAND, out);
}

static void wa_claim_new(char out[2 * MOY_SEAL_RAND + 1]) {
    out[0] = '\0';
    if (A == NULL || !A->on) {
        return;
    }
    claim_mint();
    moy_hex_encode(A->claim, MOY_SEAL_RAND, out);
}

static void wa_cable(int on) {
    s_cable = on != 0;
}

static int wa_paired(void) {
    if (A == NULL || !A->paired) {
        return 0;
    }
    A->paired = 0;
    return 1;
}

static int wa_claimed(void) {
    if (A == NULL || !A->claimed) {
        return 0;
    }
    A->claimed = 0;
    return 1;
}

static size_t wa_keys(char *out, size_t cap) {
    size_t n = 0;
    if (cap) {
        out[0] = '\0';
    }
    if (A == NULL || !A->on || !table_read()) {
        return MOY_WA_UNREAD;
    }
    for (int i = 0; i < MOY_WA_KEYS; i++) {
        wkey_t *k = &A->keys[i];
        if (!k->used || n >= cap) {
            continue;
        }
        char kid[2 * MOY_SEAL_KID + 1];
        moy_hex_encode(k->kid, MOY_SEAL_KID, kid);
        char cr[24], se[24];
        int w = snprintf(out + n, cap - n, "%s %s %s %s\n", kid, dec64(k->created, cr, sizeof cr),
                         dec64(k->seen, se, sizeof se), k->name);
        n = w > 0 && (size_t)w < cap - n ? n + (size_t)w : n;
    }
    return n;
}

// An upgraded stream's end (`taken`: another session took it) and its
// page's idle time (UINT32_MAX with none), where the image has the stream.
static void stream_cut_fn(int w, int taken) {
    if (w == MOY_WA_TERM ? moy_web_term_cut != NULL : moy_web_live_cut != NULL) {
        (w == MOY_WA_TERM ? moy_web_term_cut : moy_web_live_cut)(taken);
    }
}

static uint32_t stream_idle(int w) {
    if (w == MOY_WA_TERM ? moy_web_term_idle_ms == NULL : moy_web_live_idle_ms == NULL) {
        return UINT32_MAX;
    }
    return (w == MOY_WA_TERM ? moy_web_term_idle_ms : moy_web_live_idle_ms)();
}

static void stream_cut(int w, int taken) {
    A->st[w].on = 0;
    moy_seal_wipe(A->st[w].sid, sizeof A->st[w].sid);
    stream_cut_fn(w, taken);
}

// An upgraded stream's session, when it is still one: its frames from the
// page counted as its use first.
static sess_t *stream_session(int w) {
    for (int i = 0; i < MOY_WA_SESSIONS; i++) {
        sess_t *s = &A->ss[i];
        if (s->used && memcmp(s->sid, A->st[w].sid, MOY_SEAL_SID) == 0) {
            uint64_t now = moy_net_ms64(), idle = stream_idle(w);
            if (idle < 0x80000000u && idle <= now && now - idle > s->at) {
                s->at = now - idle;
            }
            return s;
        }
    }
    return NULL;
}

// Sessions unused past MOY_WA_SESSION_MS ended, and a stream whose session
// is gone (expired, evicted, ended) cut.
static void sweep_sessions(void) {
    for (int w = 0; w < MOY_WA_STREAMS; w++) {
        if (A->st[w].on) {
            stream_session(w);
        }
    }
    for (int i = 0; i < MOY_WA_SESSIONS; i++) {
        sess_t *s = &A->ss[i];
        if (s->used && !fresh(s->at, MOY_WA_SESSION_MS)) {
            moy_seal_wipe(s, sizeof *s);
        }
    }
    for (int w = 0; w < MOY_WA_STREAMS; w++) {
        if (A->st[w].on && stream_session(w) == NULL) {
            stream_cut(w, 0);
        }
    }
}

static int end_sessions(const uint8_t *kid) {
    int n = 0;
    for (int i = 0; i < MOY_WA_SESSIONS; i++) {
        if (A->ss[i].used && (kid == NULL || memcmp(A->ss[i].kid, kid, MOY_SEAL_KID) == 0)) {
            moy_seal_wipe(&A->ss[i], sizeof A->ss[i]);
            n++;
        }
    }
    for (int w = 0; w < MOY_WA_STREAMS; w++) {
        if (A->st[w].on && (kid == NULL || memcmp(A->st[w].kid, kid, MOY_SEAL_KID) == 0)) {
            stream_cut(w, 0);
        }
    }
    return n;
}

static int wa_signout(void) {
    if (A == NULL || !A->on) {
        return 0;
    }
    if (A->claim_on) {
        claim_drop();
    }
    return end_sessions(NULL);
}

static void wa_poll(void) {
    if (A != NULL && A->on) {
        sweep_sessions();
    }
}

static int wa_drop(const char *kid) {
    if (A == NULL || !A->on || kid == NULL || !table_read()) {
        return 0;
    }
    int all = strcmp(kid, "all") == 0, gone = 0;
    uint8_t want[MOY_SEAL_KID];
    if (!all && !moy_hex_decode(kid, strlen(kid), want, MOY_SEAL_KID)) {
        return 0;
    }
    for (int i = 0; i < MOY_WA_KEYS; i++) {
        wkey_t *k = &A->keys[i];
        if (k->used && (all || memcmp(k->kid, want, MOY_SEAL_KID) == 0)) {
            end_sessions(k->kid);
            moy_seal_wipe(k, sizeof *k);
            gone++;
        }
    }
    if (gone) {
        save();
    }
    return gone;
}

// The session `sid` names, NULL where it is none now.
static sess_t *session_of(const uint8_t *sid) {
    for (int i = 0; i < MOY_WA_SESSIONS; i++) {
        sess_t *s = &A->ss[i];
        if (s->used && fresh(s->at, MOY_WA_SESSION_MS)
            && memcmp(s->sid, sid, MOY_SEAL_SID) == 0) {
            return s;
        }
    }
    return NULL;
}

// st[w].sid stays the last one to take the stream once its socket is down
// (stream_cut alone wipes it), so a page coming back finds who took it since.
static int wa_take(int w, const moy_wa_seal_t *s, const uint8_t *had) {
    if (A == NULL || !A->on || w < 0 || w >= MOY_WA_STREAMS || s == NULL || !s->on) {
        return 0;
    }
    int other = memcmp(A->st[w].sid, s->sid, MOY_SEAL_SID) != 0, taken = 0;
    if (w == MOY_WA_LIVE && other) {
        const sess_t *own = session_of(s->sid);
        if (had == NULL && own != NULL && own->lived) {
            had = s->sid;
        }
        if (had != NULL && memcmp(A->st[w].sid, had, MOY_SEAL_SID) != 0
            && session_of(A->st[w].sid) != NULL) {
            return -1;
        }
    }
    if (A->st[w].on) {
        taken = other;
        stream_cut(w, taken);
    }
    memcpy(A->st[w].kid, s->kid, MOY_SEAL_KID);
    memcpy(A->st[w].sid, s->sid, MOY_SEAL_SID);
    return taken;
}

static int wa_holds(int w, const moy_wa_seal_t *s) {
    return A != NULL && w >= 0 && w < MOY_WA_STREAMS && s != NULL && s->on && A->st[w].on
           && memcmp(A->st[w].sid, s->sid, MOY_SEAL_SID) == 0;
}

static void wa_stream(int w, const moy_wa_seal_t *s) {
    if (A == NULL || w < 0 || w >= MOY_WA_STREAMS) {
        return;
    }
    A->st[w].on = s != NULL && s->on;
    if (A->st[w].on) {
        memcpy(A->st[w].kid, s->kid, MOY_SEAL_KID);
        memcpy(A->st[w].sid, s->sid, MOY_SEAL_SID);
        sess_t *own = w == MOY_WA_LIVE ? session_of(s->sid) : NULL;
        if (own != NULL) {
            own->lived = 1;
        }
    }
}

// -- the sign-in ----------------------------------------------------------------------

// A slot for `peer`'s new challenge (the header's rules), wiped; NULL when
// every slot is another source's PAKE or confirm.
static chal_t *challenge_new(uint32_t peer) {
    chal_t *own = NULL, *idle = NULL, *other = NULL;
    int mine = 0;
    for (int i = 0; i < MOY_WA_CHALLENGES; i++) {
        chal_t *c = &A->ch[i];
        if (c->state != CH_FREE && c->state != CH_PAKE && !fresh(c->at, MOY_WA_NONCE_MS)) {
            moy_seal_wipe(c, sizeof *c);
        }
        if (c->state == CH_FREE) {
            idle = idle != NULL ? idle : c;
        } else if (c->peer == peer) {
            mine++;
            if (c->state != CH_PAKE && (own == NULL || c->at < own->at)) {
                own = c;
            }
        } else if (c->state == CH_ISSUED && (other == NULL || c->at < other->at)) {
            other = c;
        }
    }
    chal_t *best = mine >= MOY_WA_PEER_CHALLENGES && own != NULL ? own
                   : idle != NULL ? idle : other != NULL ? other : own;
    if (best != NULL) {
        moy_seal_wipe(best, sizeof *best);
    }
    return best;
}

// The challenge `nb` names, issued to `peer` and in state `state`: fresh, it
// is taken (its slot freed for the caller to refill); stale, it is wiped.
// NULL when there is none. Another source's is left as it is.
static chal_t *challenge_take(const uint8_t nb[MOY_SEAL_RAND], uint32_t peer, int state) {
    for (int i = 0; i < MOY_WA_CHALLENGES; i++) {
        chal_t *c = &A->ch[i];
        if (c->state == state && c->peer == peer && memcmp(c->nb, nb, MOY_SEAL_RAND) == 0) {
            if (!fresh(c->at, MOY_WA_NONCE_MS)) {
                moy_seal_wipe(c, sizeof *c);
                return NULL;
            }
            c->state = CH_FREE;
            return c;
        }
    }
    return NULL;
}

static wkey_t *key_of(const uint8_t kid[MOY_SEAL_KID]) {
    for (int i = 0; i < MOY_WA_KEYS; i++) {
        if (A->keys[i].used && memcmp(A->keys[i].kid, kid, MOY_SEAL_KID) == 0) {
            return &A->keys[i];
        }
    }
    return NULL;
}

// Whether a session of `k`'s is live: a browser signed in now.
static int key_in(const wkey_t *k) {
    for (int i = 0; i < MOY_WA_SESSIONS; i++) {
        if (A->ss[i].used && fresh(A->ss[i].at, MOY_WA_SESSION_MS)
            && memcmp(A->ss[i].kid, k->kid, MOY_SEAL_KID) == 0) {
            return 1;
        }
    }
    return 0;
}

// A new browser's key, in a free place, else the least recently seen one's
// of a browser not signed in now, else the least recently seen one's.
static wkey_t *key_new(const char *name) {
    wkey_t *best = NULL;
    int best_in = 0;
    for (int i = 0; i < MOY_WA_KEYS; i++) {
        wkey_t *k = &A->keys[i];
        int in = k->used && key_in(k);
        if (best == NULL || !k->used
            || (best->used && (in < best_in || (in == best_in && k->seen < best->seen)))) {
            best = k;
            best_in = in;
        }
    }
    if (best->used) {
        end_sessions(best->kid);
    }
    moy_seal_wipe(best, sizeof *best);
    best->used = 1;
    do {
        moy_seal_random(best->kid, MOY_SEAL_KID);
    } while (key_of(best->kid) != best);
    moy_seal_random(best->key, MOY_SEAL_KEY);
    best->created = best->seen = now_s();
    snprintf(best->name, sizeof best->name, "%s", name);
    return best;
}

// A slot for a new session: a free one, else the least recently used one's,
// whose streams are then cut.
static sess_t *session_new(void) {
    sweep_sessions();
    sess_t *best = NULL;
    for (int i = 0; i < MOY_WA_SESSIONS; i++) {
        sess_t *s = &A->ss[i];
        if (best == NULL || (best->used && (!s->used || s->at < best->at))) {
            best = s;
        }
    }
    int cut[MOY_WA_STREAMS];
    for (int w = 0; w < MOY_WA_STREAMS; w++) {
        cut[w] = A->st[w].on && best->used
                 && memcmp(best->sid, A->st[w].sid, MOY_SEAL_SID) == 0;
    }
    moy_seal_wipe(best, sizeof *best);
    for (int w = 0; w < MOY_WA_STREAMS; w++) {
        if (cut[w]) {
            stream_cut(w, 0);
        }
    }
    return best;
}

// A session for `k` after challenge `h`: its answer's "sid" and "proof".
static int signed_in(wkey_t *k, const moy_seal_hs_t *h, char *doc, size_t cap,
                     const char *extra) {
    sess_t *s = session_new();
    s->used = 1;
    moy_seal_random(s->sid, MOY_SEAL_SID);
    memcpy(s->kid, k->kid, MOY_SEAL_KID);
    moy_seal_session(h, k->kid, k->key, &s->k);
    s->at = moy_net_ms64();
    A->fresh = (int8_t)(s - A->ss + 1);
    uint8_t proof[MOY_SEAL_MAC];
    moy_seal_proof(h, k->kid, k->key, s->sid, proof);
    char sid[2 * MOY_SEAL_SID + 1], ph[2 * MOY_SEAL_MAC + 1];
    moy_hex_encode(s->sid, MOY_SEAL_SID, sid);
    moy_hex_encode(proof, MOY_SEAL_MAC, ph);
    snprintf(doc, cap, "{\"sid\":\"%s\",\"proof\":\"%s\"%s}", sid, ph, extra ? extra : "");
    int64_t t = now_s();
    if (t - k->seen >= SEEN_EVERY_S) {
        k->seen = t;
        save();
    }
    return 200;
}

// A new browser paired: its key minted, wrapped under `secret`, and signed in.
static int paired(const moy_seal_hs_t *h, const uint8_t *secret, size_t sn, const char *name,
                  char *doc, size_t cap) {
    wkey_t *k = key_new(name);
    save();
    A->paired = 1;
    uint8_t wrapped[MOY_SEAL_KEY];
    memcpy(wrapped, k->key, MOY_SEAL_KEY);
    moy_seal_wrap(h, secret, sn, wrapped);
    char kid[2 * MOY_SEAL_KID + 1], key[2 * MOY_SEAL_KEY + 1], extra[96];
    moy_hex_encode(k->kid, MOY_SEAL_KID, kid);
    moy_hex_encode(wrapped, MOY_SEAL_KEY, key);
    snprintf(extra, sizeof extra, ",\"kid\":\"%s\",\"key\":\"%s\"", kid, key);
    return signed_in(k, h, doc, cap, extra);
}

// A string member: its decoded length (< cap, NUL-terminated), or -1.
static int str_of(const char *o, const char *oe, const char *key, char *out, size_t cap) {
    const char *v, *ve;
    if (!moy_json_get(o, oe, key, &v, &ve) || moy_json_kind(v, ve) != MOY_JSON_STR
        || moy_json_strlen(v, ve) >= cap) {
        return -1;
    }
    size_t n = moy_json_str(v, ve, out);
    out[n] = '\0';
    return (int)n;
}

static int hex_of(const char *o, const char *oe, const char *key, uint8_t *out, size_t want) {
    char buf[2 * MOY_SEAL_POINT + 2];
    int n = str_of(o, oe, key, buf, sizeof buf);
    return n >= 0 && moy_hex_decode(buf, (size_t)n, out, want);
}

// A browser's name as the keys file keeps it: printable ASCII, cut short.
static void name_of(const char *o, const char *oe, char out[MOY_WA_NAME]) {
    char raw[128];
    int n = str_of(o, oe, "name", raw, sizeof raw);
    size_t k = 0;
    for (int i = 0; i < n && k < MOY_WA_NAME - 1; i++) {
        unsigned char c = (unsigned char)raw[i];
        out[k++] = c >= 0x20 && c < 0x7f ? (char)c : '?';
    }
    while (k > 0 && out[k - 1] == ' ') {
        k--;
    }
    out[k] = '\0';
    if (k == 0) {
        snprintf(out, MOY_WA_NAME, "a browser");
    }
}

static int refuse(char *doc, size_t cap, int status, const char *why) {
    snprintf(doc, cap, "{\"error\":\"%s\"}", why);
    return status;
}

#if MOY_ON_BOARD
static void job_task(void *arg);
#else
static void *job_thread(void *arg);
#endif

static void run_job(void) {
    job_t *j = &A->job;
    moy_seal_spake_t s;
    int r = moy_seal_spake_verifier(&s, j->w0, j->l, NULL);
    if (r == MOY_SEAL_OK) {
        memcpy(j->y, s.mine, MOY_SEAL_POINT);
        r = moy_seal_spake_end(&s, &j->hs, j->x, j->ke, j->ca, j->cb);
    }
    moy_seal_wipe(&s, sizeof s);
    moy_seal_wipe(j->w0, sizeof j->w0);
    j->err = r;
    __atomic_store_n(&j->state, JOB_DONE, __ATOMIC_RELEASE);
}

#if MOY_ON_BOARD
#define JOB_IDLE_MS 10000u
static portMUX_TYPE s_job_mux = portMUX_INITIALIZER_UNLOCKED;

// The worker's handle, under the lock that orders job_start and its end.
static uintptr_t job_worker(uintptr_t set, bool write) {
    portENTER_CRITICAL(&s_job_mux);
    if (write) {
        A->worker = set;
    }
    uintptr_t h = A->worker;
    portEXIT_CRITICAL(&s_job_mux);
    return h;
}

static void job_task(void *arg) {
    (void)arg;
    for (;;) {
        if (ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(JOB_IDLE_MS)) == 0) {
            // idle: no job runs, so the handle goes under the lock and the
            // next job_start, which marks its job first, makes a worker
            portENTER_CRITICAL(&s_job_mux);
            bool ends = __atomic_load_n(&A->job.state, __ATOMIC_ACQUIRE) != JOB_RUN;
            if (ends) {
                A->worker = 0;
            }
            portEXIT_CRITICAL(&s_job_mux);
            if (ends) {
                moy_task_delete(MOY_TASK_PAKE, NULL);
            }
        }
        if (__atomic_load_n(&A->job.state, __ATOMIC_ACQUIRE) == JOB_RUN) {
            run_job();
        }
    }
}

static int job_start(void) {
    __atomic_store_n(&A->job.state, JOB_RUN, __ATOMIC_RELEASE);
    uintptr_t w = job_worker(0, false);
    if (w == 0) {
        TaskHandle_t h = NULL;
        if (!moy_task_spawn(MOY_TASK_PAKE, job_task, NULL, &h)) {
            __atomic_store_n(&A->job.state, JOB_IDLE, __ATOMIC_RELEASE);
            return -1;
        }
        w = job_worker((uintptr_t)h, true);
    }
    xTaskNotifyGive((TaskHandle_t)w);
    return 0;
}
#else
static void *job_thread(void *arg) {
    (void)arg;
    run_job();
    return NULL;
}

static int job_start(void) {
    pthread_t t;
    __atomic_store_n(&A->job.state, JOB_RUN, __ATOMIC_RELEASE);
    if (pthread_create(&t, NULL, job_thread, NULL) != 0) {
        __atomic_store_n(&A->job.state, JOB_IDLE, __ATOMIC_RELEASE);
        return -1;
    }
    pthread_detach(t);
    return 0;
}
#endif

static int wa_later(char *doc, size_t cap) {
    if (A == NULL || __atomic_load_n(&A->job.state, __ATOMIC_ACQUIRE) != JOB_DONE) {
        return 0;
    }
    job_t *j = &A->job;
    chal_t *c = &A->ch[j->slot];
    int status;
    if (j->err != MOY_SEAL_OK) {
        c->state = CH_FREE;
        status = refuse(doc, cap, j->err == MOY_SEAL_EPOINT ? 403 : 503,
                        j->err == MOY_SEAL_EPOINT ? "password" : "busy");
    } else {
        c->state = CH_CONFIRM;
        c->at = moy_net_ms64();
        memcpy(c->ke, j->ke, MOY_SEAL_KEY);
        memcpy(c->ca, j->ca, MOY_SEAL_MAC);
        char y[2 * MOY_SEAL_POINT + 1], cb[2 * MOY_SEAL_MAC + 1];
        moy_hex_encode(j->y, MOY_SEAL_POINT, y);
        moy_hex_encode(j->cb, MOY_SEAL_MAC, cb);
        snprintf(doc, cap, "{\"Y\":\"%s\",\"cB\":\"%s\"}", y, cb);
        status = 200;
    }
    moy_seal_wipe(j, sizeof *j);
    __atomic_store_n(&j->state, JOB_IDLE, __ATOMIC_RELEASE);
    return status;
}

static int hello(uint32_t peer, char *doc, size_t cap) {
    chal_t *c = challenge_new(peer);
    if (c == NULL) {
        return refuse(doc, cap, 503, "busy");
    }
    c->state = CH_ISSUED;
    c->peer = peer;
    c->at = moy_net_ms64();
    moy_seal_random(c->nb, MOY_SEAL_RAND);
    char id[2 * MOY_SEAL_RAND + 1], nb[2 * MOY_SEAL_RAND + 1], salt[SALT_MAX];
    uint8_t w0[32], l[MOY_SEAL_POINT];
    uint32_t iter = 0;
    int pw = password(&iter, salt, w0, l);
    moy_seal_wipe(w0, sizeof w0);
    moy_hex_encode(A->id, MOY_SEAL_RAND, id);
    moy_hex_encode(c->nb, MOY_SEAL_RAND, nb);
    snprintf(doc, cap,
             "{\"v\":1,\"id\":\"%s\",\"nb\":\"%s\",\"pw\":%s,\"salt\":\"%s\",\"iter\":%u,"
             "\"cable\":%s}",
             id, nb, pw ? "true" : "false", pw ? salt : "", pw ? (unsigned)iter : 0u,
             s_cable ? "true" : "false");
    return 200;
}

// The QR's token while it is good; one found expired is wiped.
static int token_live(void) {
    if (A->token_on && !fresh(A->token_at, MOY_WA_TOKEN_MS)) {
        moy_seal_wipe(A->token, sizeof A->token);
        A->token_on = 0;
    }
    return A->token_on;
}

// THE CLAIM (docs/os_2026-11/system.md section 3): a board's password set by
// the browser the cable sent to it. The claim is 128 random bits that only
// ever leave the board over the cable, in Improv's answers: the board's own
// while it has no password (moy_wa_claim, made at the first ask), or one
// minted on the cable's request (moy_wa_claim_new), which may REPLACE a
// password, physical access being the owner's proof. It is kept in
// <system>/claim, so the link setup gave survives a reboot; it goes when it
// is taken, when the password changes another way (moy_wa_signout), when a
// newer one is minted, and at a boot that finds a password set.
// {"op":"claim","claim":<32 hex>,"record":<the record>}: the claim, taken
// once, and the password's record (moy_seal.h, THE PASSWORD) the browser
// made, which becomes system/password and ends every session (a password
// change, moy_wa_signout). Refused 403 "claimed" when the board has a
// password and no claim, 403 "claim" for any other claim (a wrong
// credential to the backoff), 400 "record" for a record that does not parse,
// which spends nothing.
static int claim(uint32_t peer, const char *o, const char *oe, char *doc, size_t cap) {
    uint32_t ms = wait_of(peer, 1);
    if (ms) {
        snprintf(doc, cap, "{\"error\":\"wait\",\"ms\":%u}", (unsigned)ms);
        return 429;
    }
    if (!A->claim_on && has_password()) {
        return refuse(doc, cap, 403, "claimed");
    }
    uint32_t iter;
    char salt[SALT_MAX];
    uint8_t w0[32], l[MOY_SEAL_POINT];
    char rec[MOY_SEAL_PW_RECORD];
    int rn = str_of(o, oe, "record", rec, sizeof rec);
    int good = rn > 0 && memchr(rec, '\n', (size_t)rn) == NULL
               && moy_seal_pw_parse(rec, (size_t)rn, &iter, salt, SALT_MAX, w0, l);
    moy_seal_wipe(w0, sizeof w0);
    if (!good) {
        return refuse(doc, cap, 400, "record");
    }
    uint8_t c[MOY_SEAL_RAND];
    int ok = A->claim_on && hex_of(o, oe, "claim", c, MOY_SEAL_RAND)
             && moy_seal_eq(c, A->claim, MOY_SEAL_RAND);
    moy_seal_wipe(c, sizeof c);
    moy_wa_note(peer, ok);
    if (!ok) {
        return refuse(doc, cap, 403, "claim");
    }
    memcpy(A->text, rec, (size_t)rn);
    A->text[rn] = '\n';
    int rc = write_text(PW_FILE, (size_t)rn + 1);
    moy_seal_wipe(A->text, sizeof A->text);
    if (rc != 0) {
        return refuse(doc, cap, 500, "store");
    }
    claim_drop();
    end_sessions(NULL);
    A->claimed = 1;
    snprintf(doc, cap, "{\"ok\":true}");
    return 200;
}

static int nonce_gone(char *doc, size_t cap) {
    return refuse(doc, cap, 409, "nonce");
}

static int wa_fresh(moy_wa_seal_t *out) {
    memset(out, 0, sizeof *out);
    if (A == NULL || A->fresh <= 0) {
        return 0;
    }
    sess_t *s = &A->ss[A->fresh - 1];
    A->fresh = 0;
    if (!s->used) {
        return 0;
    }
    out->on = 1;
    memcpy(out->sid, s->sid, MOY_SEAL_SID);
    memcpy(out->kc, s->k.kc, MOY_SEAL_KEY);
    memcpy(out->kb, s->k.kb, MOY_SEAL_KEY);
    memcpy(out->kid, s->kid, MOY_SEAL_KID);
    return 1;
}

static int wa_auth(uint32_t peer, const char *body, size_t n, char *doc, size_t cap) {
    if (A != NULL) {
        A->fresh = 0;
    }
    if (A == NULL || !A->on) {
        #if MOY_ON_BOARD
        return refuse(doc, cap, 503, "auth");
        #else
        snprintf(doc, cap, "{\"v\":1,\"open\":true}");
        return 200;
        #endif
    }
    if (!table_read()) {
        return refuse(doc, cap, 503, "busy");   // not "kid": a page forgets its key at that
    }
    const char *end = body + n;
    const char *o = moy_json_ws(body, end);
    const char *oe = o < end ? moy_json_value(o, end, 0) : NULL;
    char op[16];
    if (moy_json_valid(body, n) != MOY_JSON_OK || oe == NULL
        || moy_json_kind(o, oe) != MOY_JSON_OBJ || str_of(o, oe, "op", op, sizeof op) < 0) {
        return refuse(doc, cap, 400, "bad auth");
    }
    int is_hello = strcmp(op, "hello") == 0, is_key = strcmp(op, "key") == 0;
    int is_confirm = strcmp(op, "confirm") == 0;
    if (strcmp(op, "claim") == 0) {
        return claim(peer, o, oe, doc, cap);
    }
    if (!is_hello && !is_key && !is_confirm && strcmp(op, "token") != 0
        && strcmp(op, "pake") != 0) {
        return refuse(doc, cap, 400, "bad auth");
    }
    moy_seal_hs_t h;
    uint8_t kid[MOY_SEAL_KID];
    wkey_t *k = NULL;
    memcpy(h.id, A->id, MOY_SEAL_RAND);
    if (!is_hello && !hex_of(o, oe, "nb", h.nb, MOY_SEAL_RAND)) {
        return refuse(doc, cap, 400, "bad auth");
    }
    if (is_key) {
        if (!hex_of(o, oe, "kid", kid, MOY_SEAL_KID)) {
            return refuse(doc, cap, 400, "bad auth");
        }
        k = key_of(kid);
    }
    // A hello and a confirm carry no guess, and a paired browser's key is no
    // password: the window from anywhere holds none of them.
    uint32_t ms = wait_of(peer, !is_hello && !is_confirm && k == NULL);
    if (ms) {
        snprintf(doc, cap, "{\"error\":\"wait\",\"ms\":%u}", (unsigned)ms);
        return 429;
    }
    if (is_hello) {
        return hello(peer, doc, cap);
    }
    if (is_confirm) {
        uint8_t ca[MOY_SEAL_MAC];
        chal_t *c = challenge_take(h.nb, peer, CH_CONFIRM);
        if (c == NULL) {
            return nonce_gone(doc, cap);
        }
        if (!hex_of(o, oe, "cA", ca, MOY_SEAL_MAC) || !moy_seal_eq(ca, c->ca, MOY_SEAL_MAC)) {
            moy_seal_wipe(c, sizeof *c);
            return refuse(doc, cap, 403, "password");
        }
        memcpy(h.nc, c->nc, MOY_SEAL_RAND);
        moy_wa_note(peer, 1);
        int st = paired(&h, c->ke, MOY_SEAL_KEY, c->name, doc, cap);
        moy_seal_wipe(c, sizeof *c);
        return st;
    }
    if (!hex_of(o, oe, "nc", h.nc, MOY_SEAL_RAND)) {
        return refuse(doc, cap, 400, "bad auth");
    }
    chal_t *c = challenge_take(h.nb, peer, CH_ISSUED);
    if (c == NULL) {
        return nonce_gone(doc, cap);
    }
    if (strcmp(op, "pake") != 0) {
        moy_seal_wipe(c, sizeof *c);            // nothing of it is read again
    }
    if (is_key) {
        uint8_t mac[MOY_SEAL_MAC], want[MOY_SEAL_MAC];
        if (k == NULL) {
            moy_wa_note(peer, 0);
            return refuse(doc, cap, 403, "kid");    // this board does not know the key
        }
        int ok = hex_of(o, oe, "mac", mac, MOY_SEAL_MAC);
        if (ok) {
            moy_seal_key_mac(&h, kid, k->key, want);
            ok = moy_seal_eq(mac, want, MOY_SEAL_MAC);
        }
        moy_wa_note(peer, ok);
        return ok ? signed_in(k, &h, doc, cap, NULL) : refuse(doc, cap, 403, "key");
    }
    char name[MOY_WA_NAME];
    name_of(o, oe, name);
    if (strcmp(op, "token") == 0) {
        uint8_t mac[MOY_SEAL_MAC], want[MOY_SEAL_MAC];
        int ok = token_live() && hex_of(o, oe, "mac", mac, MOY_SEAL_MAC);
        if (ok) {
            char raw[128];
            int rn = str_of(o, oe, "name", raw, sizeof raw);
            moy_seal_token_mac(&h, A->token, raw, rn > 0 ? (size_t)rn : 0, want);
            ok = moy_seal_eq(mac, want, MOY_SEAL_MAC);
        }
        moy_wa_note(peer, ok);
        if (!ok) {
            return refuse(doc, cap, 403, "token");
        }
        uint8_t t[MOY_SEAL_RAND];
        memcpy(t, A->token, MOY_SEAL_RAND);
        moy_seal_wipe(A->token, MOY_SEAL_RAND);
        A->token_on = 0;
        int st = paired(&h, t, MOY_SEAL_RAND, name, doc, cap);
        moy_seal_wipe(t, sizeof t);
        return st;
    }
    job_t *j = &A->job;
    uint8_t x[MOY_SEAL_POINT];
    if (!hex_of(o, oe, "X", x, MOY_SEAL_POINT)) {
        return refuse(doc, cap, 403, "password");
    }
    if (__atomic_load_n(&j->state, __ATOMIC_ACQUIRE) != JOB_IDLE) {
        return refuse(doc, cap, 503, "busy");
    }
    char salt[SALT_MAX];
    uint32_t iter;
    if (!password(&iter, salt, j->w0, j->l)) {
        return refuse(doc, cap, 403, "nopw");
    }
    moy_wa_note(peer, 0);
    c->state = CH_PAKE;
    c->peer = peer;
    c->at = moy_net_ms64();
    memcpy(c->nc, h.nc, MOY_SEAL_RAND);
    memcpy(c->name, name, sizeof c->name);
    j->slot = (int)(c - A->ch);
    j->hs = h;
    memcpy(j->x, x, MOY_SEAL_POINT);
    if (job_start() != 0) {
        c->state = CH_FREE;
        moy_seal_wipe(j, sizeof *j);
        return refuse(doc, cap, 503, "busy");
    }
    return 0;
}

// -- a sealed request -------------------------------------------------------------------

static int seq_of(const char *v, size_t n, uint64_t *out) {
    uint64_t x = 0;
    if (n == 0 || n > 15) {
        return 0;
    }
    for (size_t i = 0; i < n; i++) {
        if (v[i] < '0' || v[i] > '9') {
            return 0;
        }
        x = x * 10u + (uint64_t)(v[i] - '0');
    }
    *out = x;
    return x != 0;
}

static int wa_check(const char *method, size_t mn, const char *target, size_t tn, char *body,
                 size_t *bn, moy_wa_seal_t *out) {
    memset(out, 0, sizeof *out);
    if (A == NULL || !A->on) {
        return moy_wa_open() ? MOY_WA_OK : MOY_WA_NONE;
    }
    const char *v;
    size_t vn;
    uint8_t sid[MOY_SEAL_SID];
    moy_http_query(target, tn, "s", 1, &v, &vn);
    if (!moy_hex_decode(v, vn, sid, MOY_SEAL_SID)) {
        return MOY_WA_NONE;
    }
    sweep_sessions();
    sess_t *s = NULL;
    for (int i = 0; i < MOY_WA_SESSIONS && s == NULL; i++) {
        sess_t *c = &A->ss[i];
        if (c->used && memcmp(c->sid, sid, MOY_SEAL_SID) == 0) {
            s = c;
        }
    }
    if (s == NULL) {
        return MOY_WA_NONE;
    }
    uint64_t seq;
    moy_http_query(target, tn, "n", 1, &v, &vn);
    if (!seq_of(v, vn, &seq)) {
        return MOY_WA_BAD;
    }
    if (seq <= s->top && (s->top - seq >= MOY_WA_WINDOW || (s->win >> (s->top - seq) & 1u))) {
        return MOY_WA_BAD;              // taken, or too far behind to tell
    }
    uint8_t tag[MOY_SEAL_TAG];
    size_t an = tn, pn = *bn;
    if (tn > 3 + 2 * MOY_SEAL_TAG && memcmp(target + tn - 3 - 2 * MOY_SEAL_TAG, "&t=", 3) == 0) {
        an = tn - 3 - 2 * MOY_SEAL_TAG;
        if (pn != 0 || !moy_hex_decode(target + an + 3, 2 * MOY_SEAL_TAG, tag, MOY_SEAL_TAG)) {
            return MOY_WA_BAD;
        }
    } else {
        if (pn < MOY_SEAL_TAG) {
            return MOY_WA_BAD;
        }
        pn -= MOY_SEAL_TAG;
        memcpy(tag, body + pn, MOY_SEAL_TAG);
    }
    if (moy_seal_req(0, s->k.kc, seq, method, mn, target, an, (uint8_t *)body, pn, tag)
        != MOY_SEAL_OK) {
        return MOY_WA_BAD;
    }
    if (seq > s->top) {
        uint64_t d = seq - s->top;
        s->win = d >= 64 ? 0 : s->win << d;
        s->top = seq;
        s->win |= 1u;
    } else {
        s->win |= (uint64_t)1 << (s->top - seq);
    }
    s->at = moy_net_ms64();
    *bn = pn;
    out->on = 1;
    out->seq = seq;
    memcpy(out->sid, s->sid, MOY_SEAL_SID);
    memcpy(out->kc, s->k.kc, MOY_SEAL_KEY);
    memcpy(out->kb, s->k.kb, MOY_SEAL_KEY);
    memcpy(out->kid, s->kid, MOY_SEAL_KID);
    return MOY_WA_OK;
}

// -- THE LOCK: every call below runs whole under s_mu, whichever task asks (the
// webhost's server, the VM, a bridge taking its stream), so the sign-in's
// state is never worked by two at once. It is never held across a socket:
// the store's lock is the only one taken under it.

int moy_wa_config(const char *system_dir) {
    moy_mutex_lock(&s_mu);
    int r = wa_config(system_dir);
    moy_mutex_unlock(&s_mu);
    return r;
}

int moy_wa_open(void) {
    moy_mutex_lock(&s_mu);
    int r = wa_open();
    moy_mutex_unlock(&s_mu);
    return r;
}

uint32_t moy_wa_wait(uint32_t peer) {
    moy_mutex_lock(&s_mu);
    uint32_t r = wa_wait(peer);
    moy_mutex_unlock(&s_mu);
    return r;
}

void moy_wa_note(uint32_t peer, int ok) {
    moy_mutex_lock(&s_mu);
    wa_note(peer, ok);
    moy_mutex_unlock(&s_mu);
}

int moy_wa_auth(uint32_t peer, const char *body, size_t n, char *doc, size_t cap) {
    moy_mutex_lock(&s_mu);
    int r = wa_auth(peer, body, n, doc, cap);
    moy_mutex_unlock(&s_mu);
    return r;
}

int moy_wa_later(char *doc, size_t cap) {
    moy_mutex_lock(&s_mu);
    int r = wa_later(doc, cap);
    moy_mutex_unlock(&s_mu);
    return r;
}

int moy_wa_fresh(moy_wa_seal_t *out) {
    moy_mutex_lock(&s_mu);
    int r = wa_fresh(out);
    moy_mutex_unlock(&s_mu);
    return r;
}

int moy_wa_check(const char *method, size_t mn, const char *target, size_t tn, char *body,
                 size_t *bn, moy_wa_seal_t *out) {
    moy_mutex_lock(&s_mu);
    int r = wa_check(method, mn, target, tn, body, bn, out);
    moy_mutex_unlock(&s_mu);
    return r;
}

void moy_wa_token(char out[2 * MOY_SEAL_RAND + 1]) {
    moy_mutex_lock(&s_mu);
    wa_token(out);
    moy_mutex_unlock(&s_mu);
}

void moy_wa_board_id(char out[2 * MOY_SEAL_RAND + 1]) {
    moy_mutex_lock(&s_mu);
    wa_board_id(out);
    moy_mutex_unlock(&s_mu);
}

void moy_wa_claim(char out[2 * MOY_SEAL_RAND + 1]) {
    moy_mutex_lock(&s_mu);
    wa_claim(out);
    moy_mutex_unlock(&s_mu);
}

void moy_wa_claim_new(char out[2 * MOY_SEAL_RAND + 1]) {
    moy_mutex_lock(&s_mu);
    wa_claim_new(out);
    moy_mutex_unlock(&s_mu);
}

void moy_wa_cable(int on) {
    moy_mutex_lock(&s_mu);
    wa_cable(on);
    moy_mutex_unlock(&s_mu);
}

size_t moy_wa_keys(char *out, size_t cap) {
    moy_mutex_lock(&s_mu);
    size_t r = wa_keys(out, cap);
    moy_mutex_unlock(&s_mu);
    return r;
}

int moy_wa_drop(const char *kid) {
    moy_mutex_lock(&s_mu);
    int r = wa_drop(kid);
    moy_mutex_unlock(&s_mu);
    return r;
}

int moy_wa_signout(void) {
    moy_mutex_lock(&s_mu);
    int r = wa_signout();
    moy_mutex_unlock(&s_mu);
    return r;
}

void moy_wa_poll(void) {
    moy_mutex_lock(&s_mu);
    wa_poll();
    moy_mutex_unlock(&s_mu);
}

int moy_wa_paired(void) {
    moy_mutex_lock(&s_mu);
    int r = wa_paired();
    moy_mutex_unlock(&s_mu);
    return r;
}

int moy_wa_claimed(void) {
    moy_mutex_lock(&s_mu);
    int r = wa_claimed();
    moy_mutex_unlock(&s_mu);
    return r;
}

void moy_wa_stream(int w, const moy_wa_seal_t *s) {
    moy_mutex_lock(&s_mu);
    wa_stream(w, s);
    moy_mutex_unlock(&s_mu);
}

int moy_wa_take(int w, const moy_wa_seal_t *s, const uint8_t *had) {
    moy_mutex_lock(&s_mu);
    int r = wa_take(w, s, had);
    moy_mutex_unlock(&s_mu);
    return r;
}

int moy_wa_holds(int w, const moy_wa_seal_t *s) {
    moy_mutex_lock(&s_mu);
    int r = wa_holds(w, s);
    moy_mutex_unlock(&s_mu);
    return r;
}
