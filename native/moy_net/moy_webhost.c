// The webhost (moy_net.h): the console served from the board.
//
//   GET  /, /index.html, the bundle's assets   open: the page must load to sign in;
//        /loader.html, the whole pack          on a board whose console is online, `/`
//                                              is the loader (moy_page.h, THE LOADER)
//   GET  /sync                                 open: "a board lives here", with the
//                                              digests the loader checks:
//                                              {"sync":1,"page":<body sha256>,
//                                              "pack":<whole sha256>,"local":0|1}
//   POST /auth                                 open: the sign-in (moy_seal.h, moy_webauth.c),
//                                              on the live socket where the board has one
//   POST /tls                                  open, where the board takes the secure door:
//                                              it opens (moy_net.h, HTTPS on demand),
//                                              {"tls":1} while it starts, {"tls":2} up
//   GET  /carts.json, /files.json, /apps.json  sealed: the store, streamed; of the
//                                              files, none past FILE_MAX
//   GET  /trash.json                           sealed: what the Trash holds, by name
//   GET  /media                                sealed: the music folder's songs, the
//                                              bytes a browser's Music plays (below)
//   POST /sync                                 sealed: a batch applied
//   POST /sync of the system root              sealed: parked for the VM when it
//                                              answers /console.json, else 400
//   GET, POST /open                            sealed: what the board holds open, and
//                                              (POST) what the page does (THE TWO WRITERS)
//   GET, POST /gpio                            sealed: the board's pins, where it has a table (moy_gpio.c)
//   GET  /term (Upgrade: websocket)            sealed: the board's shell, the socket handed
//                                              to the web terminal's bridge (native/moy_tty)
//                                              with the session's keys; without the upgrade,
//                                              {"term":1}: the session is good and a shell is
//                                              here (the page asks it why a socket failed,
//                                              which a WebSocket never says)
//   GET  /live (Upgrade: websocket)            the live socket, handed to its bridge
//                                              (moy_live.h): sealed with the session's keys
//                                              where it names one, else open, the page
//                                              signing in on it (THE SIGN-IN ON THE LIVE
//                                              SOCKET, below); without the upgrade, open,
//                                              {"live":1,"link":0|1}
//                                              and "kinds" where it relays any, "term":1
//                                              where it carries the web terminal, "hints":1
//                                              where it says what changed, "req":N where it
//                                              takes the routes below on it (THE REQUESTS:
//                                              N the most plaintext a frame up carries) (the
//                                              probe: whether this board relays its radio
//                                              to the page, the device kinds it relays,
//                                              moy_dev_relayed's text, and its shell; such
//                                              a board answers GET /term 404)
//   anything in the configured `defer`         sealed, then parked for the VM (/run, /update,
//                                              /console.json; "*": every path)
//
// A board that builds the live socket answers its page there alone: the
// sign-in on the socket before it is sealed, every sealed route on it after
// (THE REQUESTS, below: the same route, sign-in check and park, its answer
// the same bytes in the socket's frames), and over HTTP POST /auth and every
// sealed route are refused 410 {"error":"live"}. Its HTTP is the bundle, the
// marker, the probe and the upgrade, and the setup form's host (below). A
// host without the socket (the dev server) serves them all over HTTP.
//
// A SEALED ROUTE takes a request of a signed-in session and nothing else
// (moy_seal.h: the session, the sequence number and the tag ride the query;
// the body is AES-GCM under the session's key), and every answer to one is
// sealed records, its status in their AAD. A request with no session, an
// unknown or expired one, a sequence number taken before, or a seal that does
// not open is refused 401 {"error":"session"} or {"error":"auth"} in the
// clear, before anything reads its body; the page signs in again. The public
// bundle and the marker stay plain: they are the same bytes for everybody.
// A host configured with no system folder is open end to end and seals
// nothing (a test, the dev server); a board in that state refuses every
// sealed route instead (moy_webauth.c, moy_wa_open).
//
// THE SIGN-IN (POST /auth, {"op": ...}): "hello" answers the board's id, a
// nonce and whether a password is set (and its salt); "key" signs a paired
// browser in with its device key; "token" pairs a browser with the QR's
// single-use token; "pake" and "confirm" pair one with the console's password
// by SPAKE2+, its curve work on a worker while this poll goes on (the request
// is held, `afd` or the sign-in socket's `asi`, and answered at a later
// poll); "claim" sets the first
// password of a board that has none, with the claim the cable's Improv
// carried (moy_webauth.c, THE CLAIM). docs/os_2026-11/system.md section 3 is
// the threat model.
//
// THE BACKOFF (moy_webauth.c): every credential the sign-in checks -- a
// device key, a token, a password's PAKE -- counts. A source (the peer's IPv4
// address, a connection's or a live socket's; 0 off a socket) has MOY_WEB_AUTH_FREE wrong ones; each past them
// shuts it out for a window that starts at MOY_WEB_AUTH_WAIT_MS and doubles
// up to MOY_WEB_AUTH_WAIT_MAX_MS. Past MOY_WEB_AUTH_FREE_ALL wrong ones from
// anywhere, every source that has not signed in since waits the same way, so
// more addresses buy no more guesses; a hello, a confirm and a key the board
// knows are not held by that window, so a browser already paired keeps
// working from any address, after a reboot too. While a source waits, POST
// /auth answers 429 {"error":"wait","ms":N} at once, its credential never
// looked at, so the window is no oracle; the poll never sleeps. A right
// credential clears its source's count. The count from anywhere past its free
// ones gives one back every MOY_WEB_AUTH_DECAY_MS with no wrong one, and
// within them clears after MOY_WEB_AUTH_FORGET_MS. A PAKE counts as wrong
// from its start until its confirm checks. A credential whose nonce is gone
// (409) counts nothing. A session's sealed requests are not credentials: a
// seal that does not open is refused and counts nothing (its tag is 128
// bits).
//
// THE BUNDLE is the image's own (native/moy_web, pre-gzipped), sent from flash
// with nothing resident in between; there is no copy on storage to shadow it.
// THE PULLS stream the store as one JSON object, {"<top>/<rel>": text} and
// {"<top>/<rel>": {"b": base64}} for a cover and for every file of the apps
// root (the apps' private folders, all bytes), in chunks through one 8 KB
// buffer, a file read in 4 KB pieces, so a pull's cost never scales with the
// biggest file. What the wire skips (moy_store_skip) stays home, and a files
// root is walked through its kinds alone (which keeps .history and .Trash home).
// `GET /files.json?f=<hex>` is the one file at that path, or all in that
// folder, in the same shape, its path's UTF-8 bytes in hex; `GET /trash.json`
// is the Trash by name alone, {"trash": [".Trash/<kind>/<item>", ...]}, newest
// first, a folder item with a last `/`, and null where the image has no Trash.
// A file the page does not get whole is null: one that is not UTF-8 to its
// last byte, one past FILE_MAX, one the card gave up on, a folder that did not
// list. That shows only once some of a value is out, so the null may follow a
// value cut short under the same name, and JSON.parse keeps the last. The page
// then has nothing to write back, and writes nothing over that name
// (moy_sync_watch.py's `theirs`). A root that is there and will not list
// answers 503, never an empty store.
//
// The carts' pull says "%deleted" first: the console's list of deleted carts
// (moy_gone.h), whose number the page's batches carry as "at".
//
// THE MEDIA ROUTE carries what the pull cannot: a song's bytes, for the
// Music a board-served page plays in the browser. `GET /media` answers the
// files root's music folder as {"<name>": size} for its MP3s; `GET
// /media?f=<hex>&at=<offset>&len=<bytes>` answers that song's bytes from
// `offset`, at most MOY_WEB_MEDIA_PIECE of them (fewer at its end, none past
// it), read and sealed 4 KB at a time, so a long song is many short
// requests and never sits whole in either heap. The name rides as its UTF-8
// bytes in hex, since a query here is never percent-decoded; it names one
// file of the music folder itself, no folder and no hidden name.
//
// THE TWO WRITERS (owner, 2026-11-10, #256: the console serves its page in
// the background, its own glass live). What one side holds open is
// read-only to the other: a cart folder or a file, named root-qualified
// ("carts/hop.moy", "files/Notes/a.txt"), and a path holds every path under
// it. The board's are the VM's (moy_web_open: the Editor's cart, a document
// an app has open), each refused while the page holds it; the page's are
// its POST /open {"open": [path, ...]}, the whole set each time, kept
// MOY_WEB_OPEN_MS from the last, a path the board holds refused. Both
// answer {"board": [...], "refused": [...]}. A batch op under a path the
// board holds is refused "open on the board" (moy_sync_store_t's held), so
// no write of the page's lands on what the board is editing.
//
// THE SERVER'S TASK (moy_web_task): on a console the passes below are a
// task's of its own, so a page load, a sign-in or a slow client never
// holds the console's frame; the VM takes and answers what is parked for
// it and reads the events and the shelf, under the webhost's own lock.
//
// THE SIGN-IN'S PHONE (moy_signin.h): while a person signs the console in to
// their Home Assistant, every connection is that sign-in's, ahead of each
// route, the goodbye and the setup form's host: its address, for the Host the
// QR code names, and nothing else, with its own headers (no CORS). It signs
// every browser out as it begins: a terminal or a live socket could press Yes
// for the person. Their keys stay, so they sign in again once it is over.
//
// THE GOODBYE: a stop with a reason answers every request, ahead of the sign-in,
// with {"error":"closing","why":...} for MOY_WEB_CLOSING_MS before the socket
// closes, so the page can tell a console switched off from one unplugged.
//
// A store touch drains the panel feeder first where the image has one: on the
// T-Deck the card shares the panel's SPI host, and an SD transaction against
// a band in flight is the documented Cache/MMU panic.

#include "moy_cold.h"
#include "moy_platform.h"
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <time.h>
#ifdef ESP_PLATFORM
#include "lwip/sockets.h"
#else
#include <sys/select.h>
#endif
#ifdef MOY_ON_BOARD
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "moy_tasks.h"
#elif defined(MOY_THREADS)
#include <pthread.h>
#endif

#include "moy_sb.h"
#include "moy_codec.h"
#include "moy_fs.h"
#include "moy_gone.h"
#include "moy_json.h"
#include "moy_net.h"
#pragma weak moy_gpio_pins
#include "moy_ufiles.h"
#include "moy_vol.h"
#include "moy_signin.h"
#include "moy_webauth.h"
#include "moy_ws.h"

// The bundle is the add-on cart's pack (moy_page.h); the stamp of the one this
// image names is native/moy_web's, where the image links it.
#include "moy_page.h"
#if __has_include("moy_web_blob.h")
#include "moy_web_blob.h"
#else
extern const char moy_web_stamp[];
#endif
#pragma weak moy_web_stamp
#if __has_include("moy_flush.h")
#include "moy_flush.h"
#else
bool moy_flush_drain(void);
#endif
#pragma weak moy_flush_drain
// The web terminal's bridge (native/moy_tty/moy_tty_ws.c), where the image
// takes it: 0 when it took the upgraded socket, else nonzero (busy, memory).
// `seal` is the session's (its keys and the upgrade's sequence number), or
// NULL on the open host.
#if __has_include("moy_tty.h")
#include "moy_tty.h"
#else
int moy_web_term(int fd, int cols, int rows, const struct moy_wa_seal *seal);
#endif

// What a builder here grows in: the store's call scratch.
static const moy_htab_mem_t STORE_MEM = { moy_store_alloc, moy_store_free };
#pragma weak moy_web_term
// The live socket's bridge (moy_live.c), where the image builds it, with
// the same answer.
#include "moy_live.h"
#pragma weak moy_web_live
#pragma weak moy_web_live_link
#pragma weak moy_web_live_kinds
#pragma weak moy_web_live_term
#pragma weak moy_live_store_mine
#pragma weak moy_live_hint
#pragma weak moy_web_live_req
#pragma weak moy_live_req_take
#pragma weak moy_live_req_say
// The secure door (moy_tls_srv.c), where the board takes it.
#pragma weak moy_tls_at
#pragma weak moy_tls_open

#define CHUNK_MIN 8192
#define CHUNK_HEAD 8
#define CHUNK_DATA (CHUNK_HEAD + MOY_SEAL_HEAD)   // a sealed record's head goes in front
#define CHUNK_ALLOC (CHUNK_DATA + CHUNK_MIN + MOY_SEAL_TAG + 2)
#define SEAL_PIECE 4096                 // a sealed answer's record, at most (READ_CHUNK)
#define DOC_MAX 512
#define READ_CHUNK 4096
#define BIN_CHUNK 3072              // READ_CHUNK * 3 / 4: whole base64 quanta
// The largest of a person's files the pull carries. A disc (`game.bin`) is
// hundreds of MB the page would hold whole.
#define FILE_MAX (1024u * 1024u)
// A request's head, and a body that fits beside it, are read into these kept
// bytes; a longer body gets a buffer sized to its request (cut at
// MOY_HTTP_REQ_MAX) that goes back when the request ends, so an idle host
// keeps no request-sized block (a board with no PSRAM has none to spare).
#define HEAD_CAP 4096
#define WALK_DEPTH 16
#define MEDIA_DIR MOY_SYNC_MUSIC
#define MEDIA_NAME_MAX 128
#define IO_TRIES 3
#define IO_BACKOFF_MS 20

static const struct {
    const char *name, *ctype;
} ASSETS[] = {
    {"index.html", "text/html; charset=utf-8"},
    {"worker.js", "text/javascript; charset=utf-8"},
    {"moy_store.mjs", "text/javascript; charset=utf-8"},
    {"micropython.mjs", "text/javascript; charset=utf-8"},
    {"micropython.wasm", "application/wasm"},
    {"manifest.webmanifest", "application/manifest+json"},
    {"icon-180.png", "image/png"},
    {"icon-192.png", "image/png"},
    {"icon-512.png", "image/png"},
};

// A live socket signing in (THE SIGN-IN ON THE LIVE SOCKET, below).
#define SIGNINS 2                       // held at once
#define SIGNIN_IN 1024                  // its frames waiting to be whole
#define SIGNIN_IDLE_MS 5000             // a page silent this long is gone
#define SIGNIN_HAND_MS 2000             // ...and the bridge given this long to take it

enum { SI_AUTH, SI_SEALING, SI_HANDING };

// THE SERVER'S TASK (moy_net.h, moy_web_task; the passes, below).
#define WAITING 6                       // accepted connections waiting for their request
#define TASK_TICK_MS 20                 // a pass at least this often
#define TASK_SOON_MS 2                  // ...and this often while an answer is owed it

typedef struct {
    int fd;                             // -1: none
    uint32_t peer, at;                  // its source, and moy_net_ms of its accept
} waiting_t;

typedef struct {
    int fd;                             // -1: none
    uint8_t state;                      // SI_*
    uint32_t peer;                      // its source, as a connection's
    uint32_t heard, at;                 // moy_net_ms of its last frame, of its state's start
    moy_wa_seal_t seal;                 // the session its sign-in made
    size_t n;                           // bytes in `in`
    uint8_t *in;                        // SIGNIN_IN, made with it
} signin_t;

typedef struct {
    int lfd;                        // the listener, -1 when none
    int cur;                        // the connection being served, -1 when none
    int pfd;                        // the parked connection, -1 when none
    uint8_t plive;                  // ...or the parked request is the live socket's
    uint16_t pid;                   // ...its id
    uint32_t pgen;                  // ...and its socket's session (moy_live.h)
    int afd;                        // the connection a PAKE answers, -1 when none
    int8_t asi;                     // ...or the sign-in socket, -1 when none
    uint16_t aid;                   // ...and its request's id
    signin_t si[SIGNINS];           // live sockets signing in
    uint8_t closing, taken;
    uint8_t lent;                   // it listens for the sign-in's phone alone
    uint16_t port;
    uint32_t closing_at, parked_at, requests, events;
    int err;
    char why[32];
    char carts[MOY_WEB_PATH_MAX];
    char files[MOY_WEB_PATH_MAX];
    uint8_t has_files;
    char apps[MOY_WEB_PATH_MAX];
    uint8_t has_apps;
    char kinds[96];
    char defer[96];
    char shelf[MOY_WEB_SHELF_BYTES];   // the changed cart folders (moy_web_shelf)
    moy_http_req_t preq;            // the parked request, its spans in req
    size_t pbn;                     // its body's length, opened
    moy_wa_seal_t pseal;            // its answer's seal
    moy_wa_seal_t hseal;            // moy_web_handle's parked request's
    char *req;                      // the request in hand: `head`, or `big` for a longer one
    // THE BUFFERS (`bufs`), 20 KB: while the host listens or a call needs them
    // (`unhold`), else NULL.
    char *head;                     // HEAD_CAP + 1 bytes
    char *big;                      // a longer request's own, until it ends; NULL when none
    char *chunk;                    // CHUNK_HEAD + CHUNK_MIN + 2
    char *io;                       // READ_CHUNK + 4 (a UTF-8 carry)
    char *b64;                      // BIN_CHUNK / 3 * 4
    uint32_t peer;                  // the request's source
    waiting_t wait[WAITING];        // accepted, their requests not yet readable
    // THE PASSES: `run` is held by whoever runs one (the task, or the VM's
    // own poll where no task runs) and by the VM's control calls; `mu` by
    // the hand-off to the VM alone, never across a socket or the store.
    moy_turn_t run;                 // a pass, or a control call between two
    moy_mutex_t mu;
    uint8_t want_task;              // the passes are the task's (moy_web_task)
    uint8_t tasked;                 // ...and it runs
    uint8_t ask;                    // a control call waits for `run`: the pass ends its request
    uint8_t park;                   // (mu) a parked request waits for the VM
    uint32_t taken_at;              // (mu) when the VM took it
    char *ans;                      // (mu) the VM's answer to it, for the pass to send
    size_t ans_n;
    #if MOY_WEB_SIDES
    // THE TWO WRITERS (below), under `mu`: the board's open paths and the page's
    char opens[2][MOY_WEB_OPENS][MOY_WEB_OPEN_MAX];
    uint32_t page_at;               // the page's last POST /open
    #endif
    uint32_t asked_at;              // the last request's start | 1, 0 before the bind's first
} web_t;

static web_t *W;

struct lout;

typedef struct {
    int fd;                         // -1: into buf, or into `lv`
    struct lout *lv;                // a live socket's request's answer (THE REQUESTS)
    char *buf;
    size_t n, cap;
    int err;
    int chunked;
    size_t cn;                      // bytes waiting in W->chunk
    int status;                     // a sealed answer's (its records' AAD)
    uint32_t ri;                    // its next record's index
    const moy_wa_seal_t *seal;      // NULL: the answer goes in the clear
    moy_wa_seal_t sealed;           // what `seal` points at for a gated route
    size_t bn;                      // the request body's length, once opened
    uint8_t paged;                  // the target came under the page's prefix
    uint8_t lasting;                // ...and that prefix names this image's page
} out_t;

static void lout_raw(out_t *o, const char *p, size_t n);

// -- the host's state -----------------------------------------------------------

static int ensure(void) {
    if (W != NULL) {
        return 1;
    }
    web_t *w = moy_net_alloc(sizeof(web_t));
    if (w == NULL) {
        return 0;
    }
    w->lfd = w->cur = w->pfd = w->afd = -1;
    w->asi = -1;
    for (int i = 0; i < SIGNINS; i++) {
        w->si[i].fd = -1;
    }
    for (int i = 0; i < WAITING; i++) {
        w->wait[i].fd = -1;
    }
    moy_turn_init(&w->run);
    moy_mutex_init(&w->mu, false);
    W = w;
    return 1;
}

static void bufs_free(void) {
    moy_net_free(W->head);
    moy_net_free(W->chunk);
    moy_net_free(W->io);
    moy_net_free(W->b64);
    W->req = W->head = W->chunk = W->io = W->b64 = NULL;
}

// The passes' buffers, for whoever holds `run`: 0 with no memory for them.
static int bufs(void) {
    if (W->head != NULL) {
        return 1;
    }
    W->req = W->head = moy_net_alloc(HEAD_CAP + 1u);
    W->chunk = moy_net_alloc(CHUNK_ALLOC);
    W->io = moy_net_alloc(READ_CHUNK + 4u);
    W->b64 = moy_net_alloc(BIN_CHUNK / 3u * 4u + 4u);
    if (W->head == NULL || W->chunk == NULL || W->io == NULL || W->b64 == NULL) {
        bufs_free();
        return 0;
    }
    return 1;
}

static int fits(const char *dir) {
    return dir == NULL || strlen(dir) < MOY_WEB_PATH_MAX;
}

static void copy_str(char *dst, size_t cap, const char *src) {
    snprintf(dst, cap, "%s", src ? src : "");
}

// A NUL-separated list ending in an empty name, copied whole or not at all.
static void copy_list(char *dst, size_t cap, const char *src) {
    size_t n = 0;
    if (src != NULL) {
        while (src[n] != '\0') {
            n += strlen(src + n) + 1u;
        }
    }
    if (n + 1u > cap) {
        n = 0;
    }
    if (n) {
        memcpy(dst, src, n);
    }
    dst[n] = '\0';
}

static void config(const moy_web_cfg_t *cfg) {
    W->port = cfg->port;
    copy_str(W->carts, sizeof(W->carts), cfg->carts);
    W->has_files = cfg->files != NULL;
    copy_str(W->files, sizeof(W->files), cfg->files);
    W->has_apps = cfg->apps != NULL;
    copy_str(W->apps, sizeof(W->apps), cfg->apps);
    copy_list(W->kinds, sizeof(W->kinds), cfg->kinds);
    copy_list(W->defer, sizeof(W->defer), cfg->defer);
    moy_wa_config(cfg->system);
    if (moy_tls_at != NULL) {
        moy_tls_at(cfg->system);
    }
    moy_page_at(W->carts);
}

static void close_conn(int *fd) {
    if (*fd >= 0) {
        moy_http_close(*fd);
        *fd = -1;
    }
}

// The request in hand has ended (answered, handed on, or its park over): a
// longer one's buffer goes back.
static void req_done(void) {
    moy_net_free(W->big);
    W->big = NULL;
    W->req = W->head;
}

// A request waits for the VM's answer: a connection's or the live socket's.
static int parked(void) {
    return W->pfd >= 0 || W->plive;
}

// The request just parked, shown to the VM (moy_web_take).
static void park_now(void) {
    W->parked_at = moy_net_ms();
    moy_mutex_lock(&W->mu);
    W->park = 1;
    W->taken = 0;
    moy_mutex_unlock(&W->mu);
}

// The park over (answered, late or stopped): `mu`'s side of it cleared, the
// VM's answer if one came handed back to the caller.
static char *park_end(size_t *n) {
    moy_mutex_lock(&W->mu);
    char *a = W->ans;
    *n = W->ans_n;
    W->ans = NULL;
    W->ans_n = 0;
    W->park = 0;
    W->taken = 0;
    moy_mutex_unlock(&W->mu);
    return a;
}

// A control call of the VM's (a start, a bind, a stop, a pack): the pass in
// hand ends its request at the next piece it writes, and the call runs
// between passes, never inside one.
static void hold(void) {
    __atomic_store_n(&W->ask, 1, __ATOMIC_RELEASE);
    moy_turn_take(&W->run);
    __atomic_store_n(&W->ask, 0, __ATOMIC_RELEASE);
}

// `run` let go of, and the buffers with it once the host has stopped and no
// request is in hand.
static void unhold(void) {
    if (W->lfd < 0 && !W->closing && W->cur < 0 && !parked() && W->afd < 0) {
        bufs_free();
    }
    moy_turn_give(&W->run);
}

static void task_spawn(void);

static int start(const moy_web_cfg_t *cfg);

int moy_web_start(const moy_web_cfg_t *cfg) {
    if (!ensure()) {
        return MOY_ENOMEM;
    }
    hold();
    int rc = bufs() ? start(cfg) : MOY_ENOMEM;
    task_spawn();
    unhold();
    return rc;
}

static int start(const moy_web_cfg_t *cfg) {
    // A folder that does not fit is refused, never cut short: a cut root names
    // some other folder, which every long root with that prefix then shares.
    if (!fits(cfg->carts) || !fits(cfg->files) || !fits(cfg->apps)
        || !fits(cfg->system)) {
        return MOY_EINVAL;
    }
    if (W->lfd >= 0 && cfg->port != 0 && W->port != cfg->port) {
        close_conn(&W->lfd);
    }
    uint16_t bound = W->port;
    config(cfg);
    if (W->lfd >= 0 && cfg->port == 0) {
        W->port = bound;            // a configure-only start keeps the socket's port
    }
    W->closing = 0;
    if (cfg->port != 0) {
        W->lent = 0;                // a configure-only start serves nobody
    }
    W->err = 0;
    if (W->lfd < 0 && cfg->port != 0) {
        int fd = moy_http_listen(cfg->port);
        if (fd < 0) {
            W->err = -fd;
            return -fd;
        }
        W->lfd = fd;
        W->requests = 0;
        W->asked_at = 0;
    }
    return 0;
}

static int bind_at(uint16_t port);

int moy_web_bind(uint16_t port) {
    if (!ensure()) {
        return MOY_ENOMEM;
    }
    hold();
    int rc = bufs() ? bind_at(port) : MOY_ENOMEM;
    W->lent = 0;
    task_spawn();
    unhold();
    return rc;
}

static void signin_drop(int i, int code, const char *why);

int moy_web_signin(uint16_t port) {
    if (!ensure()) {
        return MOY_ENOMEM;
    }
    hold();
    int served = W->lfd >= 0 && !W->closing && !W->lent;
    int rc = served ? 0 : bufs() ? bind_at(port) : MOY_ENOMEM;
    W->lent = rc == 0 && !served;
    if (W->lent) {
        W->closing = 0;             // a goodbye under way would stop it
    }
    if (rc == 0) {
        moy_wa_signout();           // with their live sockets and terminals
        for (int i = 0; i < SIGNINS; i++) {
            signin_drop(i, 1001, "stopped");
        }
    }
    task_spawn();
    unhold();
    return rc;
}

static int bind_at(uint16_t port) {
    if (W->lfd >= 0) {
        if (W->port == port) {
            return 0;
        }
        close_conn(&W->lfd);
    }
    int fd = moy_http_listen(port);
    if (fd < 0) {
        W->err = -fd;
        return -fd;
    }
    W->lfd = fd;
    W->port = port;
    W->requests = 0;
    W->asked_at = 0;
    W->closing = 0;
    W->err = 0;
    return 0;
}

static void stop_now(void) {
    moy_gpio_release();
    close_conn(&W->lfd);
    close_conn(&W->pfd);
    close_conn(&W->afd);
    for (int i = 0; i < SIGNINS; i++) {
        signin_drop(i, 1001, "stopped");
    }
    W->plive = 0;                   // the page's socket asks again
    size_t an;
    moy_net_free(park_end(&an));
    for (int i = 0; i < WAITING; i++) {
        close_conn(&W->wait[i].fd);
    }
    if (W->cur < 0) {
        req_done();                 // a stop from inside a route leaves serve() its request
    }
    W->closing = W->lent = 0;
    __atomic_fetch_or(&W->events, MOY_WEB_EV_STOPPED, __ATOMIC_RELAXED);
}

void moy_web_stop(const char *why) {
    if (W == NULL) {
        return;
    }
    hold();
    if (why == NULL) {
        stop_now();
    } else {
        copy_str(W->why, sizeof(W->why), why);
        W->closing = 1;
        W->closing_at = moy_net_ms();
    }
    unhold();
}

int moy_web_auth(const char *system) {
    return moy_wa_config(system);
}

int moy_web_signout(void) {
    return moy_wa_signout();
}

void moy_web_board_id(char out[33]) {
    moy_wa_board_id(out);
}

void moy_web_token(char out[33]) {
    moy_wa_token(out);
}

void moy_web_claim(char out[33]) {
    moy_wa_claim(out);
}

void moy_web_claim_new(char out[33]) {
    moy_wa_claim_new(out);
}

void moy_web_cable(int on) {
    moy_wa_cable(on);
}

size_t moy_web_keys(char *out, size_t cap) {
    return moy_wa_keys(out, cap);
}

int moy_web_key_drop(const char *kid) {
    return moy_wa_drop(kid);
}

void moy_web_state(moy_web_state_t *out) {
    memset(out, 0, sizeof(*out));
    if (W == NULL) {
        return;
    }
    out->serving = W->lfd >= 0 && !W->closing;
    out->listening = W->lfd >= 0;
    out->closing = W->closing;
    out->parked = __atomic_load_n(&W->park, __ATOMIC_ACQUIRE);
    out->port = W->port;
    out->requests = W->requests;
    out->events = W->events;
    out->err = W->err;
}

int moy_web_page(void) {
    if (W == NULL || W->lfd < 0 || W->closing) {
        return 0;
    }
    uint32_t at = __atomic_load_n(&W->asked_at, __ATOMIC_RELAXED);
    // its low bit is the "asked" mark: an even start's stamp is a millisecond
    // ahead, which read in that millisecond would be MOY_WEB_OPEN_MS old
    return at != 0 && (uint32_t)(moy_net_ms() - (at & ~1u)) < MOY_WEB_OPEN_MS;
}

uint32_t moy_web_events(void) {
    if (W == NULL) {
        return 0;
    }
    uint32_t e = __atomic_exchange_n(&W->events, 0u, __ATOMIC_ACQ_REL);
    if (moy_wa_paired()) {
        e |= MOY_WEB_EV_PAIRED;
    }
    if (moy_wa_claimed()) {
        e |= MOY_WEB_EV_PASSWORD;
    }
    return e;
}

size_t moy_web_shelf(char out[MOY_WEB_SHELF_BYTES]) {
    size_t n = 0;
    if (W != NULL) {
        moy_mutex_lock(&W->mu);
        while (W->shelf[n] != '\0') {
            n += strlen(W->shelf + n) + 1u;
        }
        memcpy(out, W->shelf, n);
        W->shelf[0] = '\0';
        moy_mutex_unlock(&W->mu);
    }
    out[n] = '\0';
    return n;
}

const char *moy_web_stamp_text(void) {
    if (moy_web_stamp != NULL && moy_page_state() == MOY_PAGE_READY) {
        return moy_web_stamp;
    }
    return NULL;
}

// THE PAGE'S PREFIX. `/` answers a redirect to /p/<12 hex of the digest this
// image names>/, and every request under it is routed with the prefix taken
// off. The page asks for everything by a relative URL (its assets, /sync,
// /auth, the pulls), so it needs no change, and an asset under the prefix is
// the same bytes for as long as the digest is: a browser keeps it for good.
#define PAGE_PREFIX 16              // "/p/" + 12 hex + "/"

static void page_tag(char out[13]) {
    uint8_t want[32];
    static const char hex[] = "0123456789abcdef";
    if (!moy_page_want(want)) {
        memset(want, 0, sizeof(want));
    }
    for (int i = 0; i < 6; i++) {
        out[2 * i] = hex[want[i] >> 4];
        out[2 * i + 1] = hex[want[i] & 15];
    }
    out[12] = '\0';
}

// Take the page's prefix off `*t`; `o` says it was there and whether it
// names this image's page.
static void unprefix(out_t *o, const char **t, size_t *tn) {
    const char *p = *t;
    if (*tn < PAGE_PREFIX || memcmp(p, "/p/", 3) != 0 || p[PAGE_PREFIX - 1] != '/') {
        return;
    }
    for (int i = 3; i < PAGE_PREFIX - 1; i++) {
        char c = p[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) {
            return;
        }
    }
    char tag[13];
    page_tag(tag);
    o->paged = 1;
    o->lasting = memcmp(p + 3, tag, 12) == 0;
    *t = p + PAGE_PREFIX - 1;
    *tn -= PAGE_PREFIX - 1;
}

// -- the response writer ---------------------------------------------------------

static void raw(out_t *o, const void *p, size_t n) {
    if (o->err || n == 0) {
        return;
    }
    if ((o->fd >= 0 || o->lv != NULL) && W->tasked
        && __atomic_load_n(&W->ask, __ATOMIC_ACQUIRE)) {
        o->err = 1;                 // a control call waits: this answer ends here
        return;
    }
    if (o->lv != NULL) {
        lout_raw(o, p, n);
        return;
    }
    if (o->fd >= 0) {
        if (moy_http_send(o->fd, p, n) != 0) {
            o->err = 1;
        }
        return;
    }
    if (o->n + n > o->cap) {
        size_t cap = (o->cap ? o->cap * 2u : 1024u) + n;
        char *b = moy_net_alloc(cap);
        if (b == NULL) {
            o->err = 1;
            return;
        }
        if (o->buf != NULL) {
            memcpy(b, o->buf, o->n);
            moy_net_free(o->buf);
        }
        o->buf = b;
        o->cap = cap;
    }
    memcpy(o->buf + o->n, p, n);
    o->n += n;
}

static void rawz(out_t *o, const char *s) {
    raw(o, s, strlen(s));
}

// One record of a sealed answer, sealed in place. A seal that fails ends
// the answer there: the page finds no last record and asks again, where a
// record sent unsealed would read as one that does not open.
static void seal_rec(out_t *o, int status, int last, uint8_t head[MOY_SEAL_HEAD], uint8_t *p,
                     size_t n, uint8_t tag[MOY_SEAL_TAG]) {
    if (moy_seal_rec(1, o->seal->kb, o->seal->seq, o->ri++, status, last, head, p, n, tag)
        != MOY_SEAL_OK) {
        printf("WEBSEAL record %u did not seal: the answer ends there\n", (unsigned)(o->ri - 1u));
        o->err = 1;
    }
}

// One HTTP chunk of what W->chunk holds: a sealed record of it when the
// answer is sealed, its head and tag around the bytes in place.
static void frame(out_t *o) {
    char *start = W->chunk + CHUNK_DATA;
    size_t n = o->cn;
    if (o->seal != NULL) {
        uint8_t *d = (uint8_t *)start;
        seal_rec(o, o->status, 0, d - MOY_SEAL_HEAD, d, n, d + n);
        start -= MOY_SEAL_HEAD;
        n += MOY_SEAL_HEAD + MOY_SEAL_TAG;
    }
    if (o->lv != NULL) {            // the socket's frames say where a piece ends
        raw(o, start, n);
        o->cn = 0;
        return;
    }
    char head[CHUNK_HEAD + 1];
    int k = snprintf(head, sizeof(head), "%x\r\n", (unsigned)n);
    char *c = start - k;
    memcpy(c, head, (size_t)k);
    start[n] = '\r';
    start[n + 1u] = '\n';
    raw(o, c, (size_t)k + n + 2u);
    o->cn = 0;
}

// A sealed answer's records for `p`, in pieces of SEAL_PIECE, and its last,
// empty one. Through W->io: no answer that seals this way is also a pull.
static void sealed_records(out_t *o, const char *p, size_t n) {
    uint8_t head[MOY_SEAL_HEAD], tag[MOY_SEAL_TAG];
    while (n > 0 && !o->err) {
        size_t k = n < SEAL_PIECE ? n : SEAL_PIECE;
        memcpy(W->io, p, k);
        seal_rec(o, o->status, 0, head, (uint8_t *)W->io, k, tag);
        raw(o, head, sizeof head);
        raw(o, W->io, k);
        raw(o, tag, sizeof tag);
        p += k;
        n -= k;
    }
    seal_rec(o, o->status, 1, head, NULL, 0, tag);
    raw(o, head, sizeof head);
    raw(o, tag, sizeof tag);
}

static size_t sealed_len(size_t n) {
    size_t recs = (n + SEAL_PIECE - 1u) / SEAL_PIECE;
    return n + (recs + 1u) * (MOY_SEAL_HEAD + MOY_SEAL_TAG);
}

// A MATCH GOES FIRST. The server's task has the other core, and on a board
// whose flash and PSRAM share a bus with both, a pull read, coded and sealed
// flat out slows every pixel the game draws. While a match is played over
// the link (moy_link.h) the task rests PACE_REST times what it worked, after
// each PACE_WORK_US of it. Never with the store's lock held: a rest there
// would be the VM's too.
#if defined(MOY_ON_BOARD)
bool moy_link_match(void);
bool moy_loop_glass_still(void);
int moy_store_lock_depth(void);
#pragma weak moy_link_match
#pragma weak moy_loop_glass_still
#pragma weak moy_store_lock_depth
#define PACE_WORK_US 3000
#define PACE_REST 3
// WITH THE GLASS STILL there is no frame to give way to, and the task works
// above the small tasks of its core, still under the panel's feeder.
#define STILL_PRIO 5
static void place_task(void) {
    bool still = moy_loop_glass_still != NULL && moy_loop_glass_still();
    UBaseType_t prio = still ? STILL_PRIO : 1;
    if (uxTaskPriorityGet(NULL) != prio) {
        vTaskPrioritySet(NULL, prio);
    }
}
static void pace(void) {
    static int64_t from;
    if (W->tasked) {
        place_task();
    }
    if (!W->tasked || moy_link_match == NULL || !moy_link_match()) {
        from = 0;
        return;
    }
    int64_t now = moy_now_us(), worked = now - from;
    if (from != 0 && worked < PACE_WORK_US) {
        return;
    }
    if (moy_store_lock_depth != NULL && moy_store_lock_depth() > 0) {
        return;
    }
    if (from != 0) {
        worked = worked < 20000 ? worked : 20000;       // a wait on the network is no work
        moy_net_sleep_ms((uint32_t)(worked * PACE_REST / 1000));
    }
    from = moy_now_us();
}
#else
static void place_task(void) {
}
static void pace(void) {
}
#endif

static void body(out_t *o, const char *p, size_t n) {
    pace();
    if (!o->chunked) {
        raw(o, p, n);
        return;
    }
    while (n > 0 && !o->err) {
        size_t take = CHUNK_MIN - o->cn;
        if (take > n) {
            take = n;
        }
        memcpy(W->chunk + CHUNK_DATA + o->cn, p, take);
        o->cn += take;
        p += take;
        n -= take;
        if (o->cn == CHUNK_MIN) {
            frame(o);
        }
    }
}

static void bodyz(out_t *o, const char *s) {
    body(o, s, strlen(s));
}

static void answer(out_t *o, int status, const char *ctype, const char *p, size_t n) {
    char head[256];
    if (o->seal == NULL) {
        size_t k = moy_http_head(head, sizeof(head), status, ctype, n);
        raw(o, head, k < sizeof(head) ? k : sizeof(head) - 1u);
        raw(o, p, n);
        return;
    }
    o->status = status;
    o->ri = 0;
    size_t k = moy_http_head(head, sizeof(head), status, "application/octet-stream",
                             sealed_len(n));
    raw(o, head, k < sizeof(head) ? k : sizeof(head) - 1u);
    sealed_records(o, p, n);
}

static void simple(out_t *o, int status, const char *ctype, const char *text) {
    answer(o, status, ctype, text, strlen(text));
}

static void json(out_t *o, int status, const char *text) {
    simple(o, status, "application/json", text);
}

static void chunked_head(out_t *o) {
    o->status = 200;
    o->ri = 0;
    rawz(o, "HTTP/1.1 200 OK\r\n");
    rawz(o, o->seal != NULL ? "Content-Type: application/octet-stream\r\n"
                            : "Content-Type: application/json\r\n");
    rawz(o, "Transfer-Encoding: chunked\r\n"
               "Cache-Control: no-store\r\n"
               "Access-Control-Allow-Origin: *\r\n"
               "Connection: close\r\n\r\n");
    o->chunked = 1;
    o->cn = 0;
}

static void chunked_end(out_t *o) {
    if (o->cn) {
        frame(o);
    }
    if (o->seal != NULL) {
        char last[4 + MOY_SEAL_HEAD + MOY_SEAL_TAG + 2];
        uint8_t *r = (uint8_t *)last + 4;
        memcpy(last, "14\r\n", 4);
        seal_rec(o, o->status, 1, r, NULL, 0, r + MOY_SEAL_HEAD);
        memcpy(last + 4 + MOY_SEAL_HEAD + MOY_SEAL_TAG, "\r\n", 2);
        if (o->lv != NULL) {
            raw(o, last + 4, MOY_SEAL_HEAD + MOY_SEAL_TAG);
        } else {
            raw(o, last, sizeof last);
        }
    }
    o->chunked = 0;
    if (o->lv == NULL) {
        rawz(o, "0\r\n\r\n");
    }
}

// -- JSON text, as MicroPython's json.dumps writes it -----------------------------

static void esc(out_t *o, const char *s, size_t n) {
    const char *run = s;
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        const char *rep = NULL;
        char u[8];
        if (c == '"') {
            rep = "\\\"";
        } else if (c == '\\') {
            rep = "\\\\";
        } else if (c >= 32) {
            continue;
        } else if (c == '\n') {
            rep = "\\n";
        } else if (c == '\r') {
            rep = "\\r";
        } else if (c == '\t') {
            rep = "\\t";
        } else {
            snprintf(u, sizeof(u), "\\u%04x", c);
            rep = u;
        }
        body(o, run, (size_t)(s + i - run));
        bodyz(o, rep);
        run = s + i + 1;
    }
    body(o, run, (size_t)(s + n - run));
}

static void jstr(out_t *o, const char *s, size_t n) {
    body(o, "\"", 1);
    esc(o, s, n);
    body(o, "\"", 1);
}

// -- the pull -----------------------------------------------------------------------

typedef struct {
    moy_sb_t b;             // each name NUL-terminated, then its is_dir byte
    size_t count;
    int rc;                 // why it would not list, 0 where it did
} names_t;

static int collect(void *ctx, const char *name, size_t len, int is_dir,
                   uint32_t size) {
    (void)size;
    names_t *l = ctx;
    moy_sb_put(&l->b, name, len);
    moy_sb_byte(&l->b, '\0');
    moy_sb_byte(&l->b, (char)(is_dir != 0));
    if (l->b.failed) {
        return 1;
    }
    l->count++;
    return 0;
}

static int by_name(const void *a, const void *b) {
    return strcmp(*(const char *const *)a, *(const char *const *)b);
}

// The folder's entries, sorted by name: `*index` (moy_store_alloc'd, `count`
// pointers into l->b), or 0 when it cannot be listed after IO_TRIES.
static int list_sorted(const char *path, names_t *l, const char ***index) {
    *index = NULL;
    for (int t = 0; t < IO_TRIES; t++) {
        l->b = moy_sb_grown(&STORE_MEM);
        l->count = 0;
        moy_vol_t v;
        const char *rest;
        int rc = moy_vol_at(path, &v, &rest);
        if (rc == 0) {
            rc = moy_vol_list(&v, rest, collect, l);
        }
        l->rc = rc ? rc : l->b.failed ? MOY_ENOMEM : 0;
        if (l->rc == 0) {
            break;
        }
        moy_sb_free(&l->b);
        l->count = 0;
        if (rc == 2 || t + 1 == IO_TRIES) {    // ENOENT: nothing to retry
            return 0;
        }
        moy_net_sleep_ms(IO_BACKOFF_MS);
    }
    if (l->count == 0) {
        return 1;
    }
    const char **ix = moy_store_alloc(l->count * sizeof(char *));
    if (ix == NULL) {
        moy_sb_free(&l->b);
        l->count = 0;
        l->rc = MOY_ENOMEM;
        return 0;
    }
    size_t k = 0;
    for (size_t i = 0; i < l->b.n; k++) {
        ix[k] = l->b.p + i;
        i += strlen(l->b.p + i) + 2u;
    }
    qsort(ix, l->count, sizeof(char *), by_name);
    *index = ix;
    return 1;
}

static void list_free(names_t *l, const char **ix) {
    if (ix != NULL) {
        moy_store_free((void *)ix, l->count * sizeof(char *));
    }
    moy_sb_free(&l->b);
}

static int is_dir_of(const char *name) {
    return name[strlen(name) + 1u] != 0;
}

static int open_read(const char *path, moy_vol_file_t **f) {
    moy_vol_t v;
    const char *rest;
    int rc = moy_vol_at(path, &v, &rest);
    return rc ? rc : moy_vol_open(&v, rest, MOY_VOL_READ, f);
}

// Up to `cap` bytes of the file into buf, the carry first.
static int read_some(moy_vol_file_t *f, char *buf, size_t cap, size_t *got) {
    *got = 0;
    while (*got < cap) {
        size_t k = 0;
        int rc = moy_vol_read(f, buf + *got, cap - *got, &k);
        if (rc != 0) {
            return rc;
        }
        if (k == 0) {
            break;
        }
        *got += k;
    }
    return 0;
}

// A re-open past the first `pos` bytes, for a card whose handle latched its
// error (a FatFS handle answers every later call with it).
static int reopen_at(const char *path, uint32_t pos, moy_vol_file_t **f) {
    for (int t = 0; t < IO_TRIES; t++) {
        if (t) {
            moy_net_sleep_ms(IO_BACKOFF_MS);
        }
        if (open_read(path, f) != 0) {
            continue;
        }
        uint32_t left = pos;
        int rc = 0;
        while (left > 0 && rc == 0) {
            size_t k = 0;
            // Into the base64 scratch: W->io holds the caller's carry.
            rc = moy_vol_read(*f, W->b64, left < READ_CHUNK ? left : READ_CHUNK, &k);
            if (k == 0) {
                rc = MOY_EIO;
            }
            left -= (uint32_t)k;
        }
        if (rc == 0) {
            return 0;
        }
        moy_vol_close(*f);
    }
    *f = NULL;
    return MOY_EIO;
}

// The file open with its first `cap` bytes read: 0, or the card's error after
// IO_TRIES (a transient EIO on a card is retried by re-opening, the read
// included, never taken for the file's end).
static int open_first(const char *path, size_t cap, moy_vol_file_t **f,
                      size_t *got) {
    int rc = 0;
    for (int t = 0; t < IO_TRIES; t++) {
        if (t) {
            moy_net_sleep_ms(IO_BACKOFF_MS);
        }
        rc = open_read(path, f);
        if (rc != 0) {
            continue;
        }
        rc = read_some(*f, W->io, cap, got);
        if (rc == 0) {
            return 0;
        }
        moy_vol_close(*f);
    }
    *f = NULL;
    return rc;
}

// The next `cap` bytes into W->io + at, re-opening past `pos` on a card error.
static int read_next(const char *path, moy_vol_file_t **f, uint32_t pos,
                     size_t at, size_t cap, size_t *got) {
    if (read_some(*f, W->io + at, cap, got) == 0) {
        return 0;
    }
    moy_vol_close(*f);
    *f = NULL;
    if (reopen_at(path, pos, f) != 0) {
        return MOY_EIO;
    }
    return read_some(*f, W->io + at, cap, got);
}

static void key(out_t *o, const char *rel, int *first) {
    if (!*first) {
        body(o, ",", 1);
    }
    *first = 0;
    jstr(o, rel, strlen(rel));
}

// `rel` is here and the page has no bytes of it: null, after any value cut
// short (THE PULLS: the last value of a name is the one that counts).
static void not_whole(out_t *o, const char *rel, int *first) {
    key(o, rel, first);
    body(o, ":null", 5);
}

// The first `cap` bytes of the file at `path` and its size: 0, or an error,
// a file longer than `max` (0 for any) one of them.
static int open_whole(const char *path, size_t cap, uint32_t max,
                      moy_vol_file_t **f, size_t *got, uint32_t *size) {
    int rc = open_first(path, cap, f, got);
    if (rc != 0) {
        return rc;
    }
    rc = moy_vol_size(*f, size);
    if (rc == 0 && max && *size > max) {
        rc = MOY_EIO;
    }
    if (rc != 0) {
        moy_vol_close(*f);
        *f = NULL;
    }
    return rc;
}

// Text is what is UTF-8 to its last byte, which a file streamed 4 KB at a
// time shows only at its end.
static void text_value(out_t *o, const char *path, const char *rel, uint32_t max,
                       int *first) {
    moy_vol_file_t *f;
    size_t carry = 0, got = 0, whole = 0;
    uint32_t pos = 0, size = 0;
    if (open_whole(path, READ_CHUNK, max, &f, &got, &size) != 0) {
        not_whole(o, rel, first);
        return;
    }
    whole = moy_utf8_whole(W->io, got);
    if (!moy_utf8_valid(W->io, whole) || (got < READ_CHUNK && whole != got)) {
        moy_vol_close(f);
        not_whole(o, rel, first);
        return;
    }
    key(o, rel, first);
    body(o, ":\"", 2);
    for (;;) {
        esc(o, W->io, whole);
        pos += (uint32_t)whole;
        carry = got - whole;
        memmove(W->io, W->io + whole, carry);
        if (got < READ_CHUNK || o->err) {
            break;                  // the end, or a client gone
        }
        size_t k = 0;
        if (read_next(path, &f, pos + (uint32_t)carry, carry,
                      READ_CHUNK - carry, &k) != 0 || k == 0) {
            break;                  // the card gave up, or the end
        }
        got = carry + k;
        whole = moy_utf8_whole(W->io, got);
        if (!moy_utf8_valid(W->io, whole)) {
            break;                  // not text
        }
    }
    if (f != NULL) {
        moy_vol_close(f);
    }
    body(o, "\"", 1);
    if (pos != size) {
        not_whole(o, rel, first);
    }
}

static void binary_value(out_t *o, const char *path, const char *rel,
                         uint32_t max, int *first) {
    moy_vol_file_t *f;
    size_t got = 0;
    uint32_t pos = 0, size = 0;
    if (open_whole(path, BIN_CHUNK, max, &f, &got, &size) != 0) {
        not_whole(o, rel, first);
        return;
    }
    key(o, rel, first);
    body(o, ":{\"b\":\"", 7);
    while (got > 0 && !o->err) {
        body(o, W->b64, moy_b64_encode((const uint8_t *)W->io, got, W->b64, 0));
        pos += (uint32_t)got;
        if (got < BIN_CHUNK
            || read_next(path, &f, pos, 0, BIN_CHUNK, &got) != 0) {
            break;
        }
    }
    if (f != NULL) {
        moy_vol_close(f);
    }
    body(o, "\"}", 2);
    if (pos != size) {
        not_whole(o, rel, first);
    }
}

// moy_pmem.h's (weak: an image without the pmem record links none).
int moy_pmem_settle(const char *path);
#pragma weak moy_pmem_settle

// runtime/carts/moy_sync.py's is_binary: a cart's cover by name, a theme
// package's fonts and sheets and a cart's recorded sounds, data and saves and
// image pack by suffix.
static int is_binary(const char *name) {
    static const char *const suffixes[] = {".fnt", ".moygfx", ".pcm", ".bin", ".moypak"};
    size_t n = strlen(name);
    if (strcmp(name, "cover.png") == 0) {
        return 1;
    }
    for (size_t i = 0; i < sizeof(suffixes) / sizeof(suffixes[0]); i++) {
        size_t k = strlen(suffixes[i]);
        if (n > k && strcmp(name + n - k, suffixes[i]) == 0) {
            return 1;
        }
    }
    return 0;
}

// An app's prefs file served to the page: the base the page's next one is
// merged against (moy_net.h declares it; weak: a build with no console's
// prefs links none).
#pragma weak moy_prefs_served

// The walk's one path and rel, grown and cut in place.
typedef struct {
    char path[MOY_WEB_PATH_MAX + 512];
    char rel[512];
    int bytes;                      // every file as bytes (the apps root)
    uint32_t max;                   // the largest file sent, 0 for any
} walk_t;

static void walk(out_t *o, walk_t *w, size_t pn, size_t rn, int depth,
                 int *first) {
    if (o->err) {
        return;
    }
    names_t l;
    const char **ix;
    if (depth > WALK_DEPTH || !list_sorted(w->path, &l, &ix)) {
        not_whole(o, w->rel, first);        // the folder's name, for all it holds
        return;
    }
    for (size_t i = 0; i < l.count && !o->err; i++) {
        const char *name = ix[i];
        size_t len = strlen(name);
        if (moy_store_skip(name, len, 0) || (w->bytes && memchr(name, '~', len))) {
            continue;                   // an app's write in flight stays home
        }
        if (pn + 1u + len >= sizeof(w->path) || rn + 1u + len >= sizeof(w->rel)) {
            continue;
        }
        w->path[pn] = '/';
        memcpy(w->path + pn + 1u, name, len + 1u);
        w->rel[rn] = '/';
        memcpy(w->rel + rn + 1u, name, len + 1u);
        if (is_dir_of(name)) {
            walk(o, w, pn + 1u + len, rn + 1u + len, depth + 1, first);
        } else if (w->bytes || is_binary(name)) {
            if (strcmp(name, "pmem.bin") == 0 && moy_pmem_settle != NULL) {
                moy_pmem_settle(w->path);   // the file holds the newest save
            }
            binary_value(o, w->path, w->rel, w->max, first);
            if (w->bytes && depth == 0 && moy_prefs_served != NULL
                && strcmp(name, "%prefs") == 0) {
                moy_prefs_served(w->rel, rn, w->path);
            }
        } else {
            text_value(o, w->path, w->rel, w->max, first);
        }
        w->path[pn] = '\0';
        w->rel[rn] = '\0';
    }
    list_free(&l, ix);
}

// "*" in the list is every path: a host the VM answers whole (the Zero's
// setup form).
static int in_list(const char *list, const char *s, size_t n) {
    for (const char *k = list; *k; k += strlen(k) + 1u) {
        if ((k[0] == '*' && k[1] == '\0') || (strlen(k) == n && memcmp(k, s, n) == 0)) {
            return 1;
        }
    }
    return 0;
}

// Whether the defer list is "*": the setup form's host (route, below).
static int defers_all(void) {
    for (const char *k = W->defer; *k; k += strlen(k) + 1u) {
        if (k[0] == '*' && k[1] == '\0') {
            return 1;
        }
    }
    return 0;
}

static int deleted(out_t *o);

// A store root's listing for `pack`: 1, an absent root's empty with `*ix` NULL,
// or 0 with l->rc where it is there and will not list, which no page may take
// for an empty store.
static int root_lists(const char *root, names_t *l, const char ***ix) {
    return list_sorted(root, l, ix) || moy_vol_absent(l->rc);
}

// The root `root` as the pull's document, `l` and `ix` its listing: an absent
// one's, empty, with `ix` NULL (root_lists).
static void pack(out_t *o, const char *root, const char *kinds, int bytes, names_t *l,
                 const char **ix) {
    body(o, "{", 1);
    int first = root != W->carts || !deleted(o);
    walk_t *w = moy_store_alloc(sizeof(walk_t));
    if (w != NULL) {
        w->bytes = bytes;
        w->max = kinds != NULL ? FILE_MAX : 0;
    } else {
        o->err = 1;                     // cut off, not an empty store
    }
    size_t rn = strlen(root);
    if (w != NULL && rn < sizeof(w->path)) {
        for (size_t i = 0; i < l->count && !o->err; i++) {
            const char *top = ix[i];
            size_t len = strlen(top);
            if (!is_dir_of(top) || (kinds != NULL && !in_list(kinds, top, len))
                || rn + 1u + len >= sizeof(w->path) || len >= sizeof(w->rel)) {
                continue;
            }
            memcpy(w->path, root, rn);
            w->path[rn] = '/';
            memcpy(w->path + rn + 1u, top, len + 1u);
            memcpy(w->rel, top, len + 1u);
            walk(o, w, rn + 1u + len, len, 0, &first);
        }
    }
    list_free(l, ix);
    if (w != NULL) {
        moy_store_free(w, sizeof(walk_t));
    }
    body(o, "}", 1);
}

// -- THE TWO WRITERS (the header) -----------------------------------------------------

#if MOY_WEB_SIDES
enum { OPEN_BOARD, OPEN_PAGE };

static const char *root_name(int root) {
    return root == MOY_SYNC_CARTS ? "carts" : root == MOY_SYNC_FILES ? "files"
           : root == MOY_SYNC_APPS ? "apps" : NULL;
}

// Whether one of [a, a+an) and [b, b+bn) is the other or a folder holding it.
static int overlaps(const char *a, size_t an, const char *b, size_t bn) {
    size_t n = an < bn ? an : bn;
    if (memcmp(a, b, n) != 0) {
        return 0;
    }
    return an == bn || (an < bn ? b[an] == '/' : a[bn] == '/');
}

// The side's paths, the page's only while its last word is fresh. Under `mu`.
static int side_live(int side) {
    return side == OPEN_BOARD
           || (uint32_t)(moy_net_ms() - W->page_at) < MOY_WEB_OPEN_MS;
}

static int side_holds(int side, const char *p, size_t n) {
    for (int i = 0; side_live(side) && i < MOY_WEB_OPENS; i++) {
        const char *h = W->opens[side][i];
        if (h[0] && overlaps(h, strlen(h), p, n)) {
            return 1;
        }
    }
    return 0;
}

int moy_web_open(const char *path, int on) {
    size_t n = path != NULL ? strlen(path) : 0;
    if (!ensure() || n == 0 || n >= MOY_WEB_OPEN_MAX) {
        return 0;
    }
    moy_mutex_lock(&W->mu);
    char (*t)[MOY_WEB_OPEN_MAX] = W->opens[OPEN_BOARD];
    int at = -1, free_at = -1;
    for (int i = 0; i < MOY_WEB_OPENS; i++) {
        if (strcmp(t[i], path) == 0) {
            at = i;
        } else if (!t[i][0] && free_at < 0) {
            free_at = i;
        }
    }
    int ok = 1;
    if (!on) {
        if (at >= 0) {
            t[at][0] = '\0';
        }
    } else if (at < 0) {
        ok = free_at >= 0 && !side_holds(OPEN_PAGE, path, n);
        if (ok) {
            memcpy(t[free_at], path, n + 1u);
        }
    }
    moy_mutex_unlock(&W->mu);
    return ok;
}

size_t moy_web_opens(char *out, size_t cap) {
    size_t k = 0;
    if (cap == 0) {
        return 0;
    }
    if (W != NULL) {
        moy_mutex_lock(&W->mu);
        for (int i = 0; side_live(OPEN_PAGE) && i < MOY_WEB_OPENS; i++) {
            size_t n = strlen(W->opens[OPEN_PAGE][i]);
            if (n && k + n + 2u <= cap) {
                memcpy(out + k, W->opens[OPEN_PAGE][i], n + 1u);
                k += n + 1u;
            }
        }
        moy_mutex_unlock(&W->mu);
    }
    out[k] = '\0';
    return k;
}

// moy_sync_store_t's held: an op of the page's under a path the board holds.
static int board_held(int root, const char *rel, size_t n) {
    const char *r = root_name(root);
    char p[MOY_WEB_OPEN_MAX + 8];
    size_t rn = r != NULL ? strlen(r) : 0;
    if (r == NULL || rn + 1u + n >= sizeof p) {
        return 0;
    }
    memcpy(p, r, rn);
    p[rn] = '/';
    memcpy(p + rn + 1u, rel, n);
    moy_mutex_lock(&W->mu);
    int held = side_holds(OPEN_BOARD, p, rn + 1u + n);
    moy_mutex_unlock(&W->mu);
    return held;
}

// The side's paths as a JSON array's members. Under `mu`.
static void open_list(out_t *o, char (*t)[MOY_WEB_OPEN_MAX], int live) {
    int first = 1;
    for (int i = 0; live && i < MOY_WEB_OPENS; i++) {
        if (t[i][0]) {
            body(o, first ? "" : ",", first ? 0 : 1);
            jstr(o, t[i], strlen(t[i]));
            first = 0;
        }
    }
}

// GET and POST /open (the header's THE TWO WRITERS).
static void open_route(out_t *o, int post, const char *b, size_t bn) {
    char refused[MOY_WEB_OPENS][MOY_WEB_OPEN_MAX];
    int nref = 0;
    if (post) {
        const char *end = b + bn, *a = moy_json_ws(b, end);
        const char *e = moy_json_value(a, end, 0), *v, *ve;
        if (e == NULL || moy_json_kind(a, e) != MOY_JSON_OBJ
            || !moy_json_get(a, e, "open", &v, &ve) || moy_json_kind(v, ve) != MOY_JSON_ARR) {
            json(o, 400, "{\"error\":\"open\"}");
            return;
        }
        char got[MOY_WEB_OPENS][MOY_WEB_OPEN_MAX];
        int n = 0;
        moy_json_iter_t it;
        moy_json_iter(&it, v, ve);
        const char *k, *ke, *s, *se;
        while (n < MOY_WEB_OPENS && moy_json_next(&it, &k, &ke, &s, &se)) {
            if (moy_json_kind(s, se) == MOY_JSON_STR
                && moy_json_strlen(s, se) < MOY_WEB_OPEN_MAX) {
                got[n][moy_json_strcut(s, se, got[n], MOY_WEB_OPEN_MAX - 1u)] = '\0';
                n += got[n][0] != '\0';
            }
        }
        moy_mutex_lock(&W->mu);
        memset(W->opens[OPEN_PAGE], 0, sizeof W->opens[OPEN_PAGE]);
        for (int i = 0, j = 0; i < n; i++) {
            if (side_holds(OPEN_BOARD, got[i], strlen(got[i]))) {
                memcpy(refused[nref++], got[i], MOY_WEB_OPEN_MAX);
            } else {
                memcpy(W->opens[OPEN_PAGE][j++], got[i], MOY_WEB_OPEN_MAX);
            }
        }
        W->page_at = moy_net_ms();
        moy_mutex_unlock(&W->mu);
    }
    o->status = 200;
    chunked_head(o);
    body(o, "{\"board\":[", 10);
    moy_mutex_lock(&W->mu);
    char board[MOY_WEB_OPENS][MOY_WEB_OPEN_MAX];
    memcpy(board, W->opens[OPEN_BOARD], sizeof board);
    moy_mutex_unlock(&W->mu);
    open_list(o, board, 1);
    body(o, "],\"refused\":[", 13);
    for (int i = 0; i < nref; i++) {
        body(o, i ? "," : "", i ? 1 : 0);
        jstr(o, refused[i], strlen(refused[i]));
    }
    body(o, "]}", 2);
    chunked_end(o);
}
#else
int moy_web_open(const char *path, int on) {
    (void)path, (void)on;
    return 0;
}

size_t moy_web_opens(char *out, size_t cap) {
    if (cap != 0) {
        out[0] = '\0';
    }
    return 0;
}
#endif

// -- the routes ------------------------------------------------------------------------

// The panel feeder drained, from a pass on the VM's task (moy_flush_drain is
// the VM's call). The server's task's store ops wait at the bus gate each
// takes instead (moy_vol.h, THE STORE'S LOCK).
int moy_store_on_vm(void);
#pragma weak moy_store_on_vm

static void store_gate(void) {
    if (moy_flush_drain != NULL && (moy_store_on_vm == NULL || moy_store_on_vm())) {
        moy_flush_drain();
    }
}

// A batch's changed cart folders, `got` (moy_sync_store_t's list), added to
// what the VM has not read yet (moy_web_shelf).
static void shelf_add(const char *got) {
    moy_mutex_lock(&W->mu);
    for (const char *k = got; *k; k += strlen(k) + 1u) {
        moy_sync_shelf_note(W->shelf, sizeof(W->shelf), k, strlen(k));
    }
    moy_mutex_unlock(&W->mu);
}

void moy_web_shelf_gone(const char *folder) {
    char list[128];
    int n = snprintf(list, sizeof list - 1u, "%s/", folder);
    if (W == NULL || W->lfd < 0) {
        return;
    }
    if (n <= 1 || (size_t)n >= sizeof list - 1u) {
        n = snprintf(list, sizeof list - 1u, "/");      // no name of that length: read them all
    }
    list[n + 1] = '\0';
    shelf_add(list);
    __atomic_fetch_or(&W->events, MOY_WEB_EV_SHELF, __ATOMIC_RELEASE);
}

static int path_is(const char *p, size_t n, const char *want) {
    return strlen(want) == n && memcmp(p, want, n) == 0;
}

static void asset(out_t *o, const char *name, const char *ctype) {
    char gz[48];
    snprintf(gz, sizeof(gz), "%s.gz", name);
    uint32_t off = 0, len = 0;
    int zipped = 0;
    const char *why = moy_page_why();
    if (why == NULL) {
        if (moy_page_find(gz, &off, &len) == 0) {
            zipped = 1;
        } else if (moy_page_find(name, &off, &len) != 0) {
            simple(o, 404, "text/plain; charset=utf-8", "not found");
            return;
        }
    }
    if (why != NULL) {
        simple(o, moy_page_state() == MOY_PAGE_STALE ? 503 : 404,
               "text/plain; charset=utf-8", why);
        return;
    }
    moy_vol_file_t *f = NULL;
    int gate = moy_vol_gate_enter(moy_page_path());
    int rc = gate < 0 ? -1 : open_read(moy_page_path(), &f);
    if (rc == 0 && moy_vol_seek(f, off) != 0) {
        moy_vol_close(f);
        rc = -1;
    }
    moy_vol_gate_leave(gate);
    if (rc != 0) {
        simple(o, 503, "text/plain; charset=utf-8", "the browser console could not be read");
        return;
    }
    char head[320];
    int k = snprintf(head, sizeof(head),
                     "HTTP/1.1 200 OK\r\n"
                     "Content-Type: %s\r\n"
                     "Content-Length: %u\r\n"
                     "%s"
                     "Cache-Control: %s\r\n"
                     "Access-Control-Allow-Origin: *\r\n"
                     "Connection: close\r\n\r\n",
                     ctype, (unsigned)len,
                     zipped ? "Content-Encoding: gzip\r\n" : "",
                     o->lasting ? "public, max-age=31536000, immutable" : "no-cache");
    raw(o, head, (size_t)k);
    // A piece at a time, each read under the store's gate: a 1.4 MB wasm never
    // sits in either heap, and the panel's flush waits only for one piece.
    while (len > 0 && !o->err) {
        size_t want = len < READ_CHUNK ? len : READ_CHUNK, got = 0;
        gate = moy_vol_gate_enter(moy_page_path());
        rc = gate < 0 ? -1 : read_some(f, W->io, want, &got);
        moy_vol_gate_leave(gate);
        if (rc != 0 || got != want) {
            o->err = 1;
            break;
        }
        raw(o, W->io, got);
        len -= (uint32_t)got;
    }
    gate = moy_vol_gate_enter(moy_page_path());
    moy_vol_close(f);
    moy_vol_gate_leave(gate);
}

// The loader (moy_page.h, THE LOADER), gzipped as the image carries it. It
// changes with the image, so a browser asks again each time.
static void loader(out_t *o) {
    size_t n = 0;
    const uint8_t *gz = moy_page_loader(&n);
    if (gz == NULL) {
        simple(o, 404, "text/plain; charset=utf-8", "this firmware carries no loader");
        return;
    }
    char head[200];
    int k = snprintf(head, sizeof(head),
                     "HTTP/1.1 200 OK\r\n"
                     "Content-Type: text/html; charset=utf-8\r\n"
                     "Content-Length: %u\r\n"
                     "Content-Encoding: gzip\r\n"
                     "Cache-Control: no-cache\r\n"
                     "Connection: close\r\n\r\n",
                     (unsigned)n);
    raw(o, head, (size_t)k);
    raw(o, gz, n);
}

// GET /sync: the mode marker, and what the loader checks a pack against.
static void sync_marker(out_t *o) {
    static const char hex[] = "0123456789abcdef";
    uint8_t d[2][32];
    if (!moy_page_want(d[0]) || !moy_page_pack(d[1])) {
        json(o, 200, "{\"sync\":1,\"page\":null,\"pack\":null,\"local\":0}");
        return;
    }
    char x[2][65];
    for (int j = 0; j < 2; j++) {
        for (int i = 0; i < 32; i++) {
            x[j][2 * i] = hex[d[j][i] >> 4];
            x[j][2 * i + 1] = hex[d[j][i] & 15];
        }
        x[j][64] = '\0';
    }
    char doc[192];
    snprintf(doc, sizeof(doc), "{\"sync\":1,\"page\":\"%s\",\"pack\":\"%s\",\"local\":%d%s}",
             x[0], x[1], moy_page_state() == MOY_PAGE_READY,
             moy_tls_open != NULL ? ",\"tls\":1" : "");
    json(o, 200, doc);
}

// The root's answer where the page is ABSENT on a board that offers the way
// back (moy_page.h): why, and the link that asks for the console again; the
// link followed is counted and answered with what happens next.
static void way_back(out_t *o, const char *why, const char *t, size_t tn) {
    size_t an = sizeof(MOY_PAGE_ASK) - 1u;
    int asked = tn == an && memcmp(t, MOY_PAGE_ASK, an) == 0;
    if (asked) {
        moy_page_ask();
    }
    char doc[512];
    snprintf(doc, sizeof(doc),
             "<!doctype html><meta charset=utf-8>"
             "<meta name=viewport content=\"width=device-width\"><title>Moybyte</title>"
             "<p>%s</p>%s", asked
             ? "The browser console is being installed on this board. Reload this "
               "page in a minute." : why,
             asked ? "" : "<p><a href=\"" MOY_PAGE_ASK "\">Install the browser console "
                          "again</a></p>");
    simple(o, 404, "text/html; charset=utf-8", doc);
}

// `/` and `/index.html` with no prefix: the page's own address, or why there
// is none.
static void page_root(out_t *o, const char *t, size_t tn) {
    moy_page_forget();
    const char *why = moy_page_why();
    if (why != NULL && moy_page_state() == MOY_PAGE_ABSENT && moy_page_offers()) {
        way_back(o, why, t, tn);
        return;
    }
    if (why != NULL) {
        simple(o, moy_page_state() == MOY_PAGE_STALE ? 503 : 404,
               "text/plain; charset=utf-8", why);
        return;
    }
    const char *q = memchr(t, '?', tn);
    size_t qn = q ? tn - (size_t)(q - t) : 0;
    char tag[13];
    page_tag(tag);
    char head[384];
    int k = snprintf(head, sizeof(head),
                     "HTTP/1.1 302 Found\r\n"
                     "Location: /p/%s/%.*s\r\n"
                     "Content-Length: 0\r\n"
                     "Cache-Control: no-store\r\n"
                     "Connection: close\r\n\r\n",
                     tag, (int)(qn < 256 ? qn : 0), q ? q : "");
    raw(o, head, (size_t)k);
    o->status = 302;
}

// THE SYSTEM ROOT IS THE VM'S. Which of a browser's Settings a board takes,
// and what changing one sets off, are the console's own (runtime/carts/moy_sync.py,
// merge_system), so a signed-in system batch is parked for the VM -- the one that
// serves its pull, /console.json -- and refused where no VM answers it.
static const char SYSTEM_PULL[] = "/console.json";

// 1 when answered, 0 when the batch is parked for the VM.
static int sync_post(out_t *o, const char *b, size_t n) {
    moy_sync_batch_t batch;
    if (moy_sync_batch(b, n, &batch) != MOY_SYNC_OK) {
        json(o, 400, "{\"error\":\"bad batch\"}");
        return 1;
    }
    if (batch.root == MOY_SYNC_SYSTEM
        && in_list(W->defer, SYSTEM_PULL, sizeof(SYSTEM_PULL) - 1u)) {
        return 0;
    }
    if ((batch.root == MOY_SYNC_FILES && !W->has_files)
        || (batch.root == MOY_SYNC_APPS && !W->has_apps)
        || batch.root == MOY_SYNC_SYSTEM) {
        json(o, 400, "{\"error\":\"no such store\"}");
        return 1;
    }
    char shelf[MOY_WEB_SHELF_BYTES] = "";
    moy_sync_store_t s = {
        .carts = W->carts,
        .files = W->has_files ? W->files : NULL,
        .kinds = W->kinds[0] ? W->kinds : NULL,
        .journal = 1,
        .ts = moy_unix_time(),
        .shelf = shelf,
        .shelf_cap = sizeof(shelf),
        .apps = W->has_apps ? W->apps : NULL,
        .spend = 1,                 // the request's own buffer, opened in place
        .at = batch.at[0] ? batch.at : NULL,
        #if MOY_WEB_SIDES
        .held = board_held,
        #endif
    };
    moy_sync_result_t r;
    // the live socket's own page's changes are no news to it (moy_live.c, THE HINTS)
    int mine = moy_live_store_mine != NULL && moy_wa_holds(MOY_WA_LIVE, o->seal);
    store_gate();
    if (mine) {
        moy_live_store_mine(1);
    }
    moy_sync_apply(&s, batch.root, batch.ops, batch.ops_end, &r);
    if (mine) {
        moy_live_store_mine(0);
    }
    if (r.shelf && batch.root == MOY_SYNC_CARTS) {
        shelf_add(shelf);
        __atomic_fetch_or(&W->events, MOY_WEB_EV_SHELF, __ATOMIC_RELEASE);
    }
    if (r.refused) {
        printf("SYNC %u applied, %u refused: %s\n", (unsigned)r.applied,
               (unsigned)r.refused, r.err[0].why);
    }
    char doc[80 + MOY_SYNC_ERRS * 56];
    int k = snprintf(doc, sizeof(doc), "{\"ok\": %u, \"err\": [",
                     (unsigned)r.applied);
    for (uint32_t i = 0; i < r.nerr && (size_t)k < sizeof(doc); i++) {
        k += snprintf(doc + k, sizeof(doc) - (size_t)k, "%s[%u, \"%s\"]",
                      i ? ", " : "", (unsigned)r.err[i].index, r.err[i].why);
    }
    if ((size_t)k < sizeof(doc)) {
        k += snprintf(doc + k, sizeof(doc) - (size_t)k, r.at ? "], \"at\": %u}" : "]}", (unsigned)r.at);
    }
    json(o, 200, doc);
    return 1;
}

// The carts' pull starts with the list of the deleted, read before the first
// of the carts (made where this store has none that reads).
static int deleted(out_t *o) {
    moy_gone_t g;
    uint8_t id[8];
    int rc = moy_gone_read(W->carts, &g);
    if (rc != 0) {
        moy_seal_random(id, sizeof id);
        rc = moy_gone_new(W->carts, id) == 0 ? moy_gone_read(W->carts, &g) : rc;
    }
    if (rc == 0) {
        body(o, "\"%deleted\": ", 12);
        body(o, g.b.p, g.b.n);
        moy_buf_free(&g.b);
    }
    return rc == 0;
}

static void pull(out_t *o, const char *root, const char *kinds, int bytes) {
    names_t l;
    const char **ix;
    store_gate();
    if (!root_lists(root, &l, &ix)) {
        json(o, 503, "{\"error\": \"the store would not list\"}");
        return;
    }
    chunked_head(o);
    pack(o, root, kinds, bytes, &l, ix);
    chunked_end(o);
}

// -- the media route (the header's THE MEDIA ROUTE) --------------------------------------

static int list_songs(void *ctx, const char *name, size_t len, int is_dir, uint32_t size) {
    out_t *o = ((void **)ctx)[0];
    int *first = ((void **)ctx)[1];
    if (is_dir || !moy_sync_song(name, len) || moy_store_skip(name, len, 0) || o->err) {
        return 0;
    }
    char num[16];
    snprintf(num, sizeof num, ":%u", (unsigned)size);
    if (!*first) {
        body(o, ",", 1);
    }
    *first = 0;
    jstr(o, name, len);
    bodyz(o, num);
    return 0;
}

static uint32_t query_u32(const char *t, size_t tn, const char *name, int *ok) {
    const char *v;
    size_t vn;
    moy_http_query(t, tn, name, strlen(name), &v, &vn);
    uint64_t x = 0;
    *ok = vn > 0 && vn <= 10;
    for (size_t i = 0; *ok && i < vn; i++) {
        *ok = v[i] >= '0' && v[i] <= '9';
        x = x * 10u + (uint64_t)(v[i] - '0');
    }
    *ok = *ok && x <= 0xffffffffu;
    return (uint32_t)x;
}

// The query's `f`, the UTF-8 bytes of a name in hex, into `name` (`cap`
// bytes, NUL-ended): its length, 0 for none.
static size_t query_name(const char *t, size_t tn, char *name, size_t cap) {
    const char *v;
    size_t vn;
    moy_http_query(t, tn, "f", 1, &v, &vn);
    size_t n = vn / 2u;
    if (vn == 0 || vn % 2u || n >= cap) {
        return 0;
    }
    for (size_t i = 0; i < n; i++) {
        int hi = v[2 * i], lo = v[2 * i + 1], d[2] = {hi, lo};
        for (int k = 0; k < 2; k++) {
            int c = d[k];
            d[k] = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10
                 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;
            if (d[k] < 0) {
                return 0;
            }
        }
        name[i] = (char)(d[0] << 4 | d[1]);
        if (name[i] == '\0') {
            return 0;
        }
    }
    name[n] = '\0';
    return moy_utf8_valid(name, n) ? n : 0;
}

// `f` as a song's name in the music folder: its path into `path`, 1; else 0.
static int song_path(const char *t, size_t tn, char *path, size_t cap) {
    char name[MEDIA_NAME_MAX + 1];
    size_t n = query_name(t, tn, name, sizeof name);
    if (n == 0 || strpbrk(name, "/\\") != NULL || !moy_sync_song(name, n)
        || moy_store_skip(name, n, 0)) {
        return 0;
    }
    int k = snprintf(path, cap, "%s/" MEDIA_DIR "/%s", W->files, name);
    return k > 0 && (size_t)k < cap;
}

// [at, at+n) of the open file, answered: sealed records of READ_CHUNK, or the
// bytes in the clear on the open host. A read that fails mid-way cuts the
// answer short, which the page reads as a failed request.
static void song_bytes(out_t *o, moy_vol_file_t *f, uint32_t n) {
    char head[256];
    size_t k = moy_http_head(head, sizeof(head), 200, "application/octet-stream",
                             o->seal != NULL ? sealed_len(n) : n);
    raw(o, head, k < sizeof(head) ? k : sizeof(head) - 1u);
    o->status = 200;
    o->ri = 0;
    uint8_t rh[MOY_SEAL_HEAD], tag[MOY_SEAL_TAG];
    while (n > 0 && !o->err) {
        size_t want = n < READ_CHUNK ? n : READ_CHUNK, got = 0;
        if (read_some(f, W->io, want, &got) != 0 || got != want) {
            o->err = 1;
            return;
        }
        if (o->seal != NULL) {
            seal_rec(o, 200, 0, rh, (uint8_t *)W->io, want, tag);
            raw(o, rh, sizeof rh);
            raw(o, W->io, want);
            raw(o, tag, sizeof tag);
        } else {
            raw(o, W->io, want);
        }
        n -= (uint32_t)want;
    }
    if (o->seal != NULL) {
        seal_rec(o, 200, 1, rh, NULL, 0, tag);
        raw(o, rh, sizeof rh);
        raw(o, tag, sizeof tag);
    }
}

// GET /files.json?f=<hex>: the pull of what lies at that one path (THE PULLS).
static void pull_one(out_t *o, const char *t, size_t tn) {
    walk_t *w = moy_store_alloc(sizeof(walk_t));
    size_t n = w != NULL ? query_name(t, tn, w->rel, sizeof w->rel) : 0;
    size_t top = n ? strcspn(w->rel, "/") : 0;
    int k = n ? snprintf(w->path, sizeof w->path, "%s/%s", W->files, w->rel) : 0;
    if (w == NULL || moy_sync_path(w->rel, n, 0) < 2 || !in_list(W->kinds, w->rel, top)
        || k <= 0 || (size_t)k >= sizeof w->path) {
        json(o, w == NULL ? 503 : 400, "{\"error\":\"bad path\"}");
    } else {
        store_gate();
        chunked_head(o);
        body(o, "{", 1);
        moy_vol_stat_t st;
        int first = 1;
        w->max = FILE_MAX;
        if (moy_fs_stat(w->path, &st) == 0) {
            if (st.is_dir) {
                walk(o, w, (size_t)k, n, 0, &first);
            } else if (is_binary(strrchr(w->rel, '/') + 1)) {
                binary_value(o, w->path, w->rel, w->max, &first);
            } else {
                text_value(o, w->path, w->rel, w->max, &first);
            }
        }
        body(o, "}", 1);
        chunked_end(o);
    }
    if (w != NULL) {
        moy_store_free(w, sizeof(walk_t));
    }
}

// The user-files layer's Trash (weak: an image that denies moy_app
// links no such layer).
#pragma weak moy_uf_trash_list
#pragma weak moy_uf_trash_rel

// GET /trash.json (THE PULLS).
static void trash_list(out_t *o) {
    moy_buf_t b = { 0 };
    uint32_t n = 0;
    store_gate();
    if (moy_uf_trash_list == NULL) {
        json(o, 200, "{\"trash\":null}");
        return;
    }
    if (moy_uf_trash_list(W->carts, &b, &n) != 0) {
        json(o, 503, "{\"error\":\"trash\"}");
        return;
    }
    chunked_head(o);
    body(o, "{\"trash\":[", 10);
    const char *p = b.p;
    int first = 1;
    for (uint32_t i = 0; i < n && !o->err; i++) {
        char rel[MOY_UF_NAME_MAX + 48];
        const char *kind = p, *name = p + strlen(p) + 1u;
        p = name + strlen(name) + 1u;
        if (moy_uf_trash_rel(kind, name, rel, sizeof rel) == 0) {
            key(o, rel, &first);
        }
    }
    moy_buf_free(&b);
    body(o, "]}", 2);
    chunked_end(o);
}

static void media(out_t *o, const char *t, size_t tn) {
    store_gate();
    const char *v;
    size_t vn;
    moy_http_query(t, tn, "f", 1, &v, &vn);
    if (vn == 0) {
        char dir[MOY_WEB_PATH_MAX + sizeof(MEDIA_DIR) + 1];
        snprintf(dir, sizeof dir, "%s/" MEDIA_DIR, W->files);
        int first = 1;
        void *ctx[2] = {o, &first};
        chunked_head(o);
        body(o, "{", 1);
        moy_vol_t vol;
        const char *rest;
        if (moy_vol_at(dir, &vol, &rest) == 0) {
            moy_vol_list(&vol, rest, list_songs, ctx);
        }
        body(o, "}", 1);
        chunked_end(o);
        return;
    }
    char path[MOY_WEB_PATH_MAX + sizeof(MEDIA_DIR) + MEDIA_NAME_MAX + 4];
    int ok_at, ok_n;
    uint32_t at = query_u32(t, tn, "at", &ok_at), n = query_u32(t, tn, "len", &ok_n);
    if (!song_path(t, tn, path, sizeof path) || !ok_at || !ok_n || n == 0
        || n > MOY_WEB_MEDIA_PIECE) {
        json(o, 400, "{\"error\":\"bad song\"}");
        return;
    }
    moy_vol_file_t *f = NULL;
    uint32_t size = 0;
    if (open_read(path, &f) != 0 || moy_vol_size(f, &size) != 0) {
        if (f != NULL) {
            moy_vol_close(f);
        }
        json(o, 404, "{\"error\":\"no such song\"}");
        return;
    }
    uint32_t take = at >= size ? 0u : size - at < n ? size - at : n;
    if (take > 0 && moy_vol_seek(f, at) != 0) {
        moy_vol_close(f);
        json(o, 500, "{\"error\":\"read\"}");
        return;
    }
    song_bytes(o, f, take);
    moy_vol_close(f);
}

// Whether the route at path [p, p+pn) is a sealed one (the header's table).
static int gated(int post, int get, const char *p, size_t pn) {
    if ((post || get) && in_list(W->defer, p, pn)) {
        return 1;
    }
    return (post && path_is(p, pn, "/sync"))
           || (get && (path_is(p, pn, "/carts.json") || path_is(p, pn, "/term")
                       || path_is(p, pn, "/live")
                       || ((path_is(p, pn, "/files.json") || path_is(p, pn, "/media")
                            || path_is(p, pn, "/trash.json"))
                           && W->has_files)
                       || (path_is(p, pn, "/apps.json") && W->has_apps)))
           || ((post || get) && (path_is(p, pn, "/gpio")
                                 || (MOY_WEB_SIDES && path_is(p, pn, "/open"))));
}

// A sealed route's request opened (`o->bn` its body's length, `o->seal` its
// answer's seal): 1, else its 401 answered and 0.
static int signed_in(out_t *o, const char *m, size_t mn, const char *t, size_t tn, char *b,
                     size_t bn) {
    o->bn = bn;
    int g = moy_wa_check(m, mn, t, tn, b, &o->bn, &o->sealed);
    if (g != MOY_WA_OK) {
        json(o, 401, g == MOY_WA_NONE ? "{\"error\":\"session\"}" : "{\"error\":\"auth\"}");
        return 0;
    }
    o->seal = o->sealed.on ? &o->sealed : NULL;
    return 1;
}

enum { ROUTE_PARKED = 0, ROUTE_DONE = 1, ROUTE_LATER = 2 };

// ROUTE_DONE when answered, ROUTE_PARKED when the VM answers it, ROUTE_LATER
// when the sign-in's worker does.
static int route(out_t *o, const char *m, size_t mn, const char *t, size_t tn,
                 const char *b, size_t bn) {
    if (W->closing) {
        char doc[80];
        snprintf(doc, sizeof(doc), "{\"error\":\"closing\",\"why\":\"%s\"}",
                 W->why);
        json(o, 503, doc);
        return ROUTE_DONE;
    }
    // THE SETUP FORM'S HOST (device/zero_setup.py) defers every path ("*"),
    // and no other host does: it is configured with no sign-in folder, on the
    // setup network that is open by design (docs/os_2026-11/threat_model.md),
    // and the form itself asks a board that has a password for it. Every
    // request parks for the VM in the clear, and no built-in route -- the
    // store's, /auth, /gpio -- is served.
    if (defers_all()) {
        o->bn = bn;
        return ROUTE_PARKED;
    }
    const char *q = memchr(t, '?', tn);
    size_t pn = q ? (size_t)(q - t) : tn;
    int post = path_is(m, mn, "POST"), get = path_is(m, mn, "GET");
    // A board with the live socket signs its page in and answers its sealed
    // routes there alone (THE SIGN-IN ON THE LIVE SOCKET): over HTTP they are
    // gone.
    if (moy_web_live != NULL && o->lv == NULL
        && ((post && path_is(t, pn, "/auth")) || gated(post, get, t, pn))) {
        json(o, 410, "{\"error\":\"live\"}");
        return ROUTE_DONE;
    }
    if (post && path_is(t, pn, "/auth")) {
        char doc[DOC_MAX];
        int st = moy_wa_auth(W->peer, b, bn, doc, sizeof doc);
        if (st == 0) {
            return ROUTE_LATER;
        }
        json(o, st, doc);
        return ROUTE_DONE;
    }
    // THE SECURE DOOR (moy_net.h, HTTPS on demand) opens for anyone: the page
    // asks before it has a session on the https origin, and what it costs is
    // RAM the door gives back when idle, as an http connection costs.
    if (post && path_is(t, pn, "/tls") && moy_tls_open != NULL) {
        int st = moy_tls_open(W->port);
        char doc[64];
        if (st < 0) {
            snprintf(doc, sizeof doc, "{\"error\":\"tls\",\"errno\":%d}", -st);
            json(o, 503, doc);
        } else {
            snprintf(doc, sizeof doc, "{\"tls\":%d,\"port\":%d}", st, MOY_TLS_PORT);
            json(o, 200, doc);
        }
        return ROUTE_DONE;
    }
    if (gated(post, get, t, pn)) {
        if (!signed_in(o, m, mn, t, tn, (char *)b, bn)) {
            return ROUTE_DONE;
        }
        bn = o->bn;
        if (in_list(W->defer, t, pn)) {
            return ROUTE_PARKED;
        }
    }
    if (post && path_is(t, pn, "/sync")) {
        return sync_post(o, b, bn) ? ROUTE_DONE : ROUTE_PARKED;
    }
    #if MOY_WEB_SIDES
    if (path_is(t, pn, "/open") && (post || get)) {
        open_route(o, post, b, bn);
        return ROUTE_DONE;
    }
    #endif
    const uint8_t *gpins;
    if (path_is(t, pn, "/gpio") && (post || get) && moy_gpio_pins != NULL
        && moy_gpio_pins(&gpins) > 0) {
        char doc[512];
        int status = moy_gpio_request(post, t, tn, b, bn, doc, sizeof(doc));
        json(o, status, doc);
        return ROUTE_DONE;
    }
    if (!get) {
        json(o, 405, "{\"error\":\"GET, or POST /auth /sync /run /update\"}");
        return ROUTE_DONE;
    }
    if (path_is(t, pn, "/sync")) {
        sync_marker(o);
        return ROUTE_DONE;
    }
    if (path_is(t, pn, "/") || path_is(t, pn, "/index.html")) {
        if (o->paged) {
            asset(o, "index.html", ASSETS[0].ctype);
        } else if (moy_page_online()) {
            loader(o);
        } else {
            page_root(o, t, tn);
        }
        return ROUTE_DONE;
    }
    if (!o->paged && path_is(t, pn, MOY_PAGE_LOADER)) {
        loader(o);
        return ROUTE_DONE;
    }
    if (path_is(t, pn, "/" MOY_PAGE_FILE)) {
        asset(o, MOY_PAGE_FILE, "application/octet-stream");
        return ROUTE_DONE;
    }
    for (size_t i = 0; i < sizeof(ASSETS) / sizeof(ASSETS[0]); i++) {
        if (pn > 1 && path_is(t + 1, pn - 1, ASSETS[i].name)) {
            asset(o, ASSETS[i].name, ASSETS[i].ctype);
            return ROUTE_DONE;
        }
    }
    if (path_is(t, pn, "/media") && W->has_files) {
        media(o, t, tn);
        return ROUTE_DONE;
    }
    if (path_is(t, pn, "/trash.json") && W->has_files) {
        trash_list(o);
        return ROUTE_DONE;
    }
    const char *fv;
    size_t fn;
    if (path_is(t, pn, "/files.json") && W->has_files && moy_http_query(t, tn, "f", 1, &fv, &fn)) {
        pull_one(o, t, tn);
        return ROUTE_DONE;
    }
    int carts = path_is(t, pn, "/carts.json");
    if (carts || (path_is(t, pn, "/files.json") && W->has_files)) {
        pull(o, carts ? W->carts : W->files, carts ? NULL : W->kinds, 0);
        return ROUTE_DONE;
    }
    if (path_is(t, pn, "/apps.json") && W->has_apps) {
        pull(o, W->apps, NULL, 1);
        return ROUTE_DONE;
    }
    simple(o, 404, "text/plain; charset=utf-8", "not found");
    return ROUTE_DONE;
}

// -- the web terminal's WebSocket (native/moy_tty/moy_tty_ws.c) ------------------------

static int query_int(const char *t, size_t tn, const char *name, int dflt) {
    const char *v;
    size_t vn;
    moy_http_query(t, tn, name, strlen(name), &v, &vn);
    int x = 0;
    for (size_t i = 0; i < vn && v[i] >= '0' && v[i] <= '9' && x < 1000; i++) {
        x = x * 10 + (v[i] - '0');
    }
    return vn && x > 0 && x < 1000 ? x : dflt;
}

// The upgrade's answer to its key and subprotocol `proto`, which it echoes
// when the page asks for it: 0 when sent.
static int upgrade(out_t *o, const moy_http_req_t *r, const char *key, size_t kn,
                   const char *proto) {
    char acc[MOY_WS_ACCEPT];
    size_t an = moy_ws_accept(key, kn, acc);
    size_t pn = 0, want = strlen(proto);
    const char *asked = moy_http_header(W->req, r->head_end, "Sec-WebSocket-Protocol", &pn);
    const char *at = asked != NULL && pn >= want ? strstr(asked, proto) : NULL;
    int echo = at != NULL && (size_t)(at - asked) + want <= pn;
    char head[200];
    int hn = snprintf(head, sizeof(head),
                      "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                      "Connection: Upgrade\r\nSec-WebSocket-Accept: %.*s\r\n%s%s%s\r\n",
                      (int)an, acc, echo ? "Sec-WebSocket-Protocol: " : "",
                      echo ? proto : "", echo ? "\r\n" : "");
    return moy_http_send(o->fd, head, (size_t)hn) < 0 ? -1 : 0;
}

static int signin_take(int fd, uint32_t peer);
static int signin_hand(int fd, uint32_t peer, const moy_wa_seal_t *seal);

// GET /term and GET /live. 1 when the socket was handed on (to its bridge,
// or to its sign-in: the caller neither answers nor closes it), 0 when the
// request was answered here. The live socket's probe is open, and its
// upgrade naming no session is a page that signs in on it (THE SIGN-IN ON
// THE LIVE SOCKET); one naming a session is sealed as /term's.
static int stream(out_t *o, const moy_http_req_t *r, int which) {
    // a board whose live socket carries the terminal serves no /term
    int live_term = moy_web_live_term != NULL && moy_web_live_term();
    int have = which == MOY_WA_TERM ? moy_web_term != NULL && !live_term : moy_web_live != NULL;
    if (!have) {
        simple(o, 404, "text/plain; charset=utf-8", "not found");
        return 0;
    }
    size_t kn, sn;
    const char *key = moy_http_header(W->req, r->head_end, "Sec-WebSocket-Key", &kn), *sv;
    int live = which == MOY_WA_LIVE;
    int signin = live && key != NULL && !moy_wa_open()
                 && !moy_http_query(r->target, r->target_n, "s", 1, &sv, &sn);
    if (!(live && key == NULL) && !signin
        && !signed_in(o, r->method, r->method_n, r->target, r->target_n, NULL, 0)) {
        return 0;
    }
    if (key == NULL) {
        if (which == MOY_WA_TERM) {
            json(o, 200, "{\"term\":1}");
        } else {
            uint8_t m[6];
            char k[112] = "";
            if (moy_web_live_kinds != NULL && moy_web_live_kinds(k + 10, sizeof k - 12) > 0) {
                memcpy(k, ",\"kinds\":\"", 10);
                strcat(k, "\"");
            }
            char d[232], q[24] = "";
            const char *t = live_term ? ",\"term\":1" : "";
            const char *h = moy_live_hint != NULL ? ",\"hints\":1" : "";
            if (moy_web_live_req != NULL) {
                snprintf(q, sizeof q, ",\"req\":%u", (unsigned)moy_web_live_req());
            }
            if (moy_web_live_link == NULL || !moy_web_live_link(m)) {
                snprintf(d, sizeof d, "{\"live\":1,\"link\":0%s%s%s%s}", k, t, h, q);
            } else {
                snprintf(d, sizeof d,
                         "{\"live\":1,\"link\":1,\"mac\":\"%02x%02x%02x%02x%02x%02x\"%s%s%s%s}",
                         m[0], m[1], m[2], m[3], m[4], m[5], k, t, h, q);
            }
            json(o, 200, d);
        }
        return 0;
    }
    if (kn == 0 || kn > 64) {
        json(o, 400, "{\"error\":\"key\"}");
        return 0;
    }
    int refused = !signin && moy_wa_take(which, o->seal, NULL) < 0;
    if (upgrade(o, r, key, kn, which == MOY_WA_TERM ? "moy.sh" : "moy.live") != 0) {
        return 0;
    }
    if (refused) {
        moy_ws_close(o->fd, 4001, "taken");
        return 0;
    }
    int took;
    if (signin) {
        took = signin_take(o->fd, W->peer) == 0;
    } else if (which == MOY_WA_TERM) {
        int cols = query_int(r->target, r->target_n, "cols", 80);
        int rows = query_int(r->target, r->target_n, "rows", 24);
        took = moy_web_term(o->fd, cols, rows, o->seal) == 0;
    } else {
        took = moy_web_live(o->fd, o->seal, NULL, 0) == 0;
        if (!took && o->seal != NULL && signin_hand(o->fd, W->peer, o->seal) == 0) {
            return 1;               // the bridge takes it once its last socket ends
        }
    }
    if (took) {
        if (!signin) {
            moy_wa_stream(which, o->seal);
        }
        return 1;
    }
    // the bridge serves another page, or has no room for one: a close it can read
    static const char busy[] = "\x88\x06\x03\xf5" "busy";
    moy_http_send(o->fd, busy, sizeof(busy) - 1);
    return 0;
}

// -- THE REQUESTS on the live socket (moy_live.c has the wire) ---------------------
//
// A request the page asked on its live socket is served here, in the poll,
// as one off a connection is: the same route, its sign-in check and its
// park for the VM. Its answer goes through the same writer into `lout`,
// which sends it on the socket as it is written, in frames of at most
// LIVE_PIECE bytes after their kind and id: 'A' the head (its status and
// Content-Type) with the body's first bytes, 'D's the body's next, 'Z' its
// last and the end, or one 'W' for an answer whose whole fits (a chunked
// answer's framing left out). Each segment the socket sends holds a whole
// MSS of the heap until the page acks it (lwIP's LWIP_NETIF_TX_SINGLE_PBUF),
// so a frame is a full segment where the answer has the bytes, and a small
// answer is one frame, never three.

#define LIVE_MSS 1440                   // the boards' CONFIG_LWIP_TCP_MSS
#define LIVE_PIECE (LIVE_MSS - MOY_WS_HEAD - 4 - MOY_SEAL_TAG)
#define LIVE_CTYPE 64
#define LIVE_HEAD (3 + LIVE_CTYPE)      // an 'A's or a 'W's status, type length and type
#define LIVE_AT (MOY_WS_HEAD + 4 + LIVE_HEAD)   // where the body's bytes are staged

typedef struct lout {
    uint32_t gen;
    uint16_t id;
    uint8_t head;                       // the HTTP head is read: status and ctype hold it
    uint8_t said;                       // the 'A' went
    uint16_t status;
    uint8_t cn;
    char ctype[LIVE_CTYPE];
    size_t n;                           // bytes at buf + LIVE_AT
    uint8_t *buf;                       // LIVE_AT + LIVE_PIECE + MOY_SEAL_TAG, NULL: no memory
} lout_t;

// The staged bytes as one frame of kind `k` ('A' and 'W' with the head
// before them).
static int lout_say(lout_t *lv, char k) {
    uint8_t *p = lv->buf + LIVE_AT;
    size_t n = lv->n;
    if (k == 'A' || k == 'W') {
        p -= 3 + lv->cn;
        p[0] = (uint8_t)lv->status;
        p[1] = (uint8_t)(lv->status >> 8);
        p[2] = lv->cn;
        memcpy(p + 3, lv->ctype, lv->cn);
        n += 3 + lv->cn;
        lv->said = 1;
    }
    p -= 4;
    p[0] = 'r';
    p[1] = (uint8_t)k;
    p[2] = (uint8_t)lv->id;
    p[3] = (uint8_t)(lv->id >> 8);
    lv->n = 0;
    return moy_live_req_say(lv->gen, p, 4 + n);
}

// The body bytes the next frame holds: a whole piece, less the head's
// bytes where it is the 'A'.
static size_t lout_room(const lout_t *lv) {
    return LIVE_PIECE - (lv->said ? 0 : 3u + lv->cn);
}

static void lout_open(lout_t *lv) {
    lv->buf = moy_net_alloc(LIVE_AT + LIVE_PIECE + MOY_SEAL_TAG);
}

// The staged head, once whole: its status and type kept, and the bytes
// after it are body.
static int lout_ended_head(out_t *o) {
    lout_t *lv = o->lv;
    char *h = (char *)lv->buf + LIVE_AT;
    size_t e = 0;
    for (size_t i = 3; i < lv->n && !e; i++) {
        if (memcmp(h + i - 3, "\r\n\r\n", 4) == 0) {
            e = i + 1;
        }
    }
    if (!e) {
        return 0;
    }
    lv->status = (uint16_t)(e > 12 && memcmp(h, "HTTP/1.", 7) == 0 ? atoi(h + 9) : 500);
    size_t cn = 0;
    const char *ct = moy_http_header(h, e, "Content-Type", &cn);
    lv->cn = (uint8_t)(ct == NULL ? 0 : cn < LIVE_CTYPE ? cn : LIVE_CTYPE);
    memcpy(lv->ctype, ct != NULL ? ct : "", lv->cn);
    lv->head = 1;
    memmove(h, h + e, lv->n - e);
    lv->n -= e;
    return 1;
}

static void lout_raw(out_t *o, const char *p, size_t n) {
    lout_t *lv = o->lv;
    if (lv->buf == NULL) {
        o->err = 1;
        return;
    }
    while (n > 0 && !o->err) {
        size_t room = lv->head ? lout_room(lv) : LIVE_PIECE;
        if (lv->n == room) {
            if (!lv->head || lout_say(lv, lv->said ? 'D' : 'A') < 0) {
                o->err = 1;             // no head is this long, or the socket failed
            }
            continue;
        }
        size_t take = room - lv->n;
        take = take < n ? take : n;
        memcpy(lv->buf + LIVE_AT + lv->n, p, take);
        lv->n += take;
        p += take;
        n -= take;
        if (!lv->head) {
            lout_ended_head(o);
        }
    }
}

// The answer's end: what is staged as its last frame ('Z', or the whole
// answer's 'W'). An answer with no head (no memory for its pieces, or a
// head that never ended) is a 503.
static void lout_end(out_t *o) {
    lout_t *lv = o->lv;
    if (lv->buf == NULL) {
        uint8_t w[MOY_WS_HEAD + 4 + 3 + MOY_SEAL_TAG];
        uint8_t *p = w + MOY_WS_HEAD;
        p[0] = 'r';
        p[1] = 'W';
        p[2] = (uint8_t)lv->id;
        p[3] = (uint8_t)(lv->id >> 8);
        p[4] = 503 & 0xff;
        p[5] = 503 >> 8;
        p[6] = 0;
        moy_live_req_say(lv->gen, p, 7);
        return;
    }
    if (!lv->head) {
        lv->status = 503;
        lv->cn = 0;
        lv->n = 0;
    } else if (o->err && !lv->said) {
        lv->status = 503;
        lv->n = 0;
    }
    lout_say(lv, lv->said ? 'Z' : 'W');
    moy_net_free(lv->buf);
    lv->buf = NULL;
}

// The live socket's next request, served: 1 when there was one.
static int serve_live(void) {
    moy_live_req_t *q = moy_live_req_take != NULL ? moy_live_req_take() : NULL;
    if (q == NULL) {
        return 0;
    }
    W->requests++;
    __atomic_store_n(&W->asked_at, moy_net_ms() | 1u, __ATOMIC_RELAXED);
    req_done();
    W->req = W->big = (char *)q;    // its bytes are the request's until it ends
    lout_t lv = {.gen = q->gen, .id = q->id};
    out_t o = {.fd = -1, .lv = &lv};
    lout_open(&lv);
    moy_http_req_t r = {0};
    char *sp = memchr(q->data, ' ', q->len);
    char *lf = sp != NULL ? memchr(sp, '\n', (size_t)(q->data + q->len - sp)) : NULL;
    if (lf == NULL) {
        json(&o, 400, "{\"error\":\"request\"}");
        lout_end(&o);
        req_done();
        return 1;
    }
    r.method = q->data;
    r.method_n = (size_t)(sp - q->data);
    r.target = sp + 1;
    r.target_n = (size_t)(lf - sp - 1);
    r.head_end = (size_t)(lf + 1 - W->req);
    r.clen = (uint32_t)(q->data + q->len - (lf + 1));
    unprefix(&o, &r.target, &r.target_n);
    const char *qm = memchr(r.target, '?', r.target_n);
    size_t pn = qm ? (size_t)(qm - r.target) : r.target_n;
    // a sealed socket signed in already, and the sockets are a connection's
    if (path_is(r.target, pn, "/auth") || path_is(r.target, pn, "/live")
        || path_is(r.target, pn, "/term")) {
        simple(&o, 404, "text/plain; charset=utf-8", "not found");
        lout_end(&o);
        req_done();
        return 1;
    }
    int done = route(&o, r.method, r.method_n, r.target, r.target_n, lf + 1, r.clen);
    if (done != ROUTE_PARKED) {
        lout_end(&o);
        req_done();
        return 1;
    }
    moy_net_free(lv.buf);           // its answer is the VM's, at moy_web_answer
    W->plive = 1;
    W->pid = q->id;
    W->pgen = q->gen;
    W->preq = r;
    W->pbn = o.bn;
    W->pseal = o.sealed;
    park_now();
    return 1;
}

// -- THE SIGN-IN ON THE LIVE SOCKET (moy_live.c's header has the wire) --------------
//
// A page with no session opens its live socket naming none, and signs in on
// it: until then the socket is the webhost's, served here in the poll on the
// console's task as the sign-in always is, and carries the sign-in alone. Its
// 'r' requests to POST /auth go to moy_wa_auth with the socket's source, so
// the backoff counts a client as over a connection, and a PAKE is answered
// at a later poll; any other request is answered 401 {"error":"session"},
// its echoes are answered, and every other channel is dropped. The answer to
// a credential that made a session is the last plaintext down; the page's
// 'c' 'S' is its last one up, and the socket goes to the bridge sealed under
// that session, another session's page's socket taken (moy_wa_take); one
// followed by a session id is a page signing in by itself after the session
// it had, which takes the socket from no page that took it since.
// SIGNINS are held at once: a new one takes a free place, else its own
// source's, else that of the other source's heard from least recently that
// has made no session. One silent for SIGNIN_IDLE_MS, or one the bridge has
// not taken SIGNIN_HAND_MS after its 'c' 'S', is closed.

static void signin_free(int i) {
    signin_t *s = &W->si[i];
    moy_net_free(s->in);
    moy_seal_wipe(s, sizeof *s);
    s->fd = -1;
    if (W->asi == i) {
        W->asi = -1;                // the PAKE's answer goes nowhere
    }
}

static void signin_drop(int i, int code, const char *why) {
    if (W->si[i].fd < 0) {
        return;
    }
    moy_ws_close(W->si[i].fd, code, why);
    moy_http_close(W->si[i].fd);
    signin_free(i);
}

// A sealed upgrade the bridge cannot take yet (its last socket is still
// ending: a page that reconnects at once, or one that took another page's
// session) waits in a free place as a signed-in socket does, SIGNIN_HAND_MS
// at most, rather than being told busy and signing in again.
static int signin_hand(int fd, uint32_t peer, const moy_wa_seal_t *seal) {
    for (int i = 0; i < SIGNINS; i++) {
        signin_t *s = &W->si[i];
        if (s->fd < 0) {
            s->fd = fd;
            s->peer = peer;
            s->seal = *seal;
            s->n = 0;
            s->in = NULL;
            s->state = SI_HANDING;
            s->heard = s->at = moy_net_ms();
            return 0;
        }
    }
    return -1;
}

static int signin_take(int fd, uint32_t peer) {
    int pick = -1;
    for (int i = 0; i < SIGNINS && pick < 0; i++) {
        if (W->si[i].fd < 0) {
            pick = i;
        }
    }
    for (int i = 0; i < SIGNINS && pick < 0; i++) {
        if (W->si[i].peer == peer && W->si[i].state != SI_HANDING) {
            pick = i;
        }
    }
    int other = -1;
    for (int i = 0; i < SIGNINS && pick < 0; i++) {
        signin_t *c = &W->si[i];
        if (c->state == SI_AUTH
            && (other < 0 || (int32_t)(c->heard - W->si[other].heard) < 0)) {
            other = i;
        }
    }
    pick = pick < 0 ? other : pick;
    if (pick < 0) {
        return -1;
    }
    signin_drop(pick, 1013, "busy");
    signin_t *s = &W->si[pick];
    if ((s->in = moy_net_alloc(SIGNIN_IN)) == NULL) {
        return -1;
    }
    s->fd = fd;
    s->peer = peer;
    s->state = SI_AUTH;
    s->heard = s->at = moy_net_ms();
    return 0;
}

// One plaintext down, unsealed: `p` with MOY_WS_HEAD bytes free before it.
static int signin_say(signin_t *s, char *p, size_t n) {
    return moy_ws_out(s->fd, MOY_WS_BINARY, p, n, p - MOY_WS_HEAD);
}

// Request `id`'s answer, whole in one 'W' (moy_live.c's THE REQUESTS): its
// status, its type (JSON) and the document.
static void signin_answer(signin_t *s, uint16_t id, int status, const char *doc) {
    static const char ct[] = "application/json";
    char b[MOY_WS_HEAD + 7 + sizeof ct + DOC_MAX];
    char *p = b + MOY_WS_HEAD;
    size_t dn = strlen(doc);
    p[0] = 'r';
    p[1] = 'W';
    p[2] = (char)id;
    p[3] = (char)(id >> 8);
    p[4] = (char)status;
    p[5] = (char)(status >> 8);
    p[6] = (char)(sizeof ct - 1);
    memcpy(p + 7, ct, sizeof ct - 1);
    memcpy(p + 7 + sizeof ct - 1, doc, dn);
    signin_say(s, p, 7 + sizeof ct - 1 + dn);
}

// A request, p[0, n) past its channel's byte: one whole piece, POST /auth.
static void signin_request(int i, const uint8_t *p, size_t n) {
    static const char AUTH[] = "POST /auth\n";
    const size_t an = sizeof AUTH - 1;
    signin_t *s = &W->si[i];
    if (n < 7 || p[0] != 'Q') {
        return;
    }
    uint16_t id = (uint16_t)(p[1] | p[2] << 8);
    uint32_t len = (uint32_t)p[3] | (uint32_t)p[4] << 8 | (uint32_t)p[5] << 16
                   | (uint32_t)p[6] << 24;
    const char *q = (const char *)p + 7;
    n -= 7;
    char doc[DOC_MAX];
    if (len != n) {
        signin_answer(s, id, 400, "{\"error\":\"request\"}");
        return;
    }
    if (n < an || memcmp(q, AUTH, an) != 0) {
        signin_answer(s, id, 401, "{\"error\":\"session\"}");
        return;
    }
    if (W->closing) {
        snprintf(doc, sizeof doc, "{\"error\":\"closing\",\"why\":\"%s\"}", W->why);
        signin_answer(s, id, 503, doc);
        return;
    }
    int st = moy_wa_auth(s->peer, q + an, n - an, doc, sizeof doc);
    if (st == 0) {
        close_conn(&W->afd);
        W->asi = (int8_t)i;
        W->aid = id;
        return;
    }
    moy_wa_seal_t made;
    int sealing = st == 200 && moy_wa_fresh(&made);
    signin_answer(s, id, st, doc);
    if (sealing) {
        s->seal = made;
        s->state = SI_SEALING;
        s->at = moy_net_ms();
    }
    moy_seal_wipe(&made, sizeof made);
}

// One plaintext from the page.
static void signin_message(int i, uint8_t *p, size_t n) {
    signin_t *s = &W->si[i];
    if (n < 2) {
        return;
    }
    if (p[0] == 'c' && p[1] == 'S') {
        if (s->state != SI_SEALING) {
            signin_drop(i, 1008, "seal");
            return;
        }
        s->state = SI_HANDING;
        s->at = moy_net_ms();
        if (moy_wa_take(MOY_WA_LIVE, &s->seal, n == 2 + MOY_SEAL_SID ? p + 2 : NULL) < 0) {
            signin_drop(i, 4001, "taken");
        }
        return;
    }
    if (s->state != SI_AUTH) {
        return;                     // nothing goes down after the session's answer
    }
    if (p[0] == 'c' && p[1] == 'e' && n <= 64) {
        char b[MOY_WS_HEAD + 64];
        memcpy(b + MOY_WS_HEAD, p, n);
        b[MOY_WS_HEAD + 1] = 'E';
        signin_say(s, b + MOY_WS_HEAD, n);
    } else if (p[0] == 'r') {
        signin_request(i, p + 1, n - 1);
    }
}

// What the page sent since the last poll: 1 when it sent anything.
static int signin_read(int i) {
    signin_t *s = &W->si[i];
    ssize_t k = recv(s->fd, s->in + s->n, SIGNIN_IN - s->n, MSG_DONTWAIT);
    if (k == 0 || (k < 0 && errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) {
        moy_http_close(s->fd);      // the page went
        signin_free(i);
        return 1;
    }
    if (k < 0) {
        return 0;
    }
    s->n += (size_t)k;
    s->heard = moy_net_ms();
    size_t at = 0;
    moy_ws_frame_t f;
    while (s->state != SI_HANDING) {
        int r = moy_ws_next(s->in, s->n, &at, SIGNIN_IN, &f);
        if (r < 0) {
            signin_drop(i, 1009, "big");
            return 1;
        }
        if (r == 0) {
            break;
        }
        if (f.op == MOY_WS_CLOSE) {
            signin_drop(i, 1000, "");
            return 1;
        }
        if (f.op == MOY_WS_BINARY) {
            signin_message(i, f.p, f.n);
            if (s->fd < 0) {
                return 1;
            }
        }
    }
    memmove(s->in, s->in + at, s->n - at);  // after a 'c' 'S': the first sealed frames
    s->n -= at;
    return 1;
}

static int signin_poll(void) {
    int did = 0;
    for (int i = 0; i < SIGNINS; i++) {
        signin_t *s = &W->si[i];
        if (s->fd < 0) {
            continue;
        }
        uint32_t now = moy_net_ms();
        if (s->state == SI_HANDING) {
            if (moy_web_live(s->fd, &s->seal, s->in, s->n) == 0) {
                moy_wa_stream(MOY_WA_LIVE, &s->seal);
                signin_free(i);
                did = 1;
            } else if (now - s->at > SIGNIN_HAND_MS) {
                signin_drop(i, 1013, "busy");
            }
            continue;
        }
        did |= signin_read(i);
        now = moy_net_ms();
        if (s->fd >= 0 && (now - s->heard > SIGNIN_IDLE_MS
                           || (s->state == SI_SEALING && now - s->at > SIGNIN_IDLE_MS))) {
            signin_drop(i, 1001, "idle");
        }
    }
    return did;
}

// -- the poll -------------------------------------------------------------------------

// Read the request on `fd` into W->req (HEAD_CAP's comment): 1 when it is in
// hand, 0 when no head arrived, -1 when a longer body found no memory, which
// is answered 503 once its bytes are read off (a close with bytes unread is a
// reset, and the page would see no answer at all). A longer request's buffer
// still held here is one whose serve() an exception unwound (WEB_GUARD in
// modmoy_net.c): no request is parked while serve() runs, so it goes back.
static int read_req(int fd, moy_http_req_t *r, size_t *got) {
    req_done();
    if (moy_http_recv(fd, W->head, HEAD_CAP, r, got) != MOY_HTTP_OK) {
        return 0;
    }
    size_t max = MOY_HTTP_REQ_MAX;
    size_t want = r->clen < max - r->head_end ? r->head_end + r->clen : max;
    if (*got >= want || *got < HEAD_CAP) {
        return 1;                   // whole, or the peer stopped sending
    }
    char *big = moy_net_alloc(want + 1u);
    if (big == NULL) {
        for (size_t left = want - *got; left > 0;) {
            size_t k = moy_http_recv_more(fd, W->io, 0, left < READ_CHUNK ? left : READ_CHUNK);
            if (k == 0) {
                break;
            }
            left -= k;
        }
        out_t o = {.fd = fd};
        json(&o, 503, "{\"error\":\"busy\"}");
        return -1;
    }
    memcpy(big, W->head, *got);
    *got = moy_http_recv_more(fd, big, *got, want);
    W->req = W->big = big;
    moy_http_parse(big, *got, r);   // its spans, into the buffer that now holds them
    return 1;
}

static void serve(int fd) {
    W->requests++;
    __atomic_store_n(&W->asked_at, moy_net_ms() | 1u, __ATOMIC_RELAXED);
    size_t got = 0;
    moy_http_req_t r;
    if (read_req(fd, &r, &got) != 1) {
        moy_http_close(fd);
        return;
    }
    out_t o = {.fd = fd};
    #ifndef MOY_NO_SIGNIN
    if (W->lent || moy_signin_on()) {
        size_t n = moy_signin_answer(W->req, r.head_end, W->chunk);
        raw(&o, W->chunk, n);
        memset(W->chunk, 0, n);
        memset(W->req, 0, got);
        req_done();
        moy_http_close(fd);
        return;
    }
    #endif
    size_t bn = got > r.head_end ? got - r.head_end : 0;
    if (bn > r.clen) {
        bn = r.clen;
    }
    unprefix(&o, &r.target, &r.target_n);
    const char *q = memchr(r.target, '?', r.target_n);
    size_t pn = q ? (size_t)(q - r.target) : r.target_n;
    int live = path_is(r.target, pn, "/live");
    if (!W->closing && path_is(r.method, r.method_n, "GET")
            && (live || path_is(r.target, pn, "/term"))) {
        W->cur = fd;
        int kept = stream(&o, &r, live ? MOY_WA_LIVE : MOY_WA_TERM);
        W->cur = -1;
        req_done();
        if (!kept) {
            moy_http_close(fd);
        }
        return;
    }
    W->cur = fd;
    int done = route(&o, r.method, r.method_n, r.target, r.target_n, W->req + r.head_end, bn);
    W->cur = -1;
    if (done == ROUTE_DONE) {
        req_done();
        moy_http_close(fd);
        return;
    }
    if (done == ROUTE_LATER) {
        req_done();
        close_conn(&W->afd);
        W->afd = fd;
        W->asi = -1;
        return;
    }
    W->pfd = fd;                    // parked: its spans and body stay in W->req until it ends
    W->preq = r;
    W->pbn = o.bn;
    W->pseal = o.sealed;
    park_now();
}

// -- the door's browsers (moy_net.h) ----------------------------------------------
//
// The door's task names a port and the webhost's takes it: a slot's address
// is written before its port, and read after it.

static struct {
    uint32_t port, ip;
} VIA[MOY_WEB_VIA_MAX];

void moy_web_via(uint16_t port, uint32_t ip) {
    int free_at = -1;
    for (int i = 0; i < MOY_WEB_VIA_MAX; i++) {
        uint32_t p = __atomic_load_n(&VIA[i].port, __ATOMIC_ACQUIRE);
        if (p == port) {
            if (ip == 0) {
                __atomic_store_n(&VIA[i].port, 0u, __ATOMIC_RELEASE);
                return;
            }
            __atomic_store_n(&VIA[i].ip, ip, __ATOMIC_RELEASE);
            return;
        }
        free_at = p == 0 && free_at < 0 ? i : free_at;
    }
    if (ip != 0 && port != 0 && free_at >= 0) {
        __atomic_store_n(&VIA[free_at].ip, ip, __ATOMIC_RELEASE);
        __atomic_store_n(&VIA[free_at].port, (uint32_t)port, __ATOMIC_RELEASE);
    }
}

// The browser behind a connection from 127.0.0.1, where the door named one.
static void via_take(int fd) {
    if (((const uint8_t *)&W->peer)[0] != 127) {
        return;
    }
    uint32_t port = moy_http_peer_port(fd);
    for (int i = 0; port != 0 && i < MOY_WEB_VIA_MAX; i++) {
        if (__atomic_load_n(&VIA[i].port, __ATOMIC_ACQUIRE) == port) {
            W->peer = __atomic_load_n(&VIA[i].ip, __ATOMIC_ACQUIRE);
            __atomic_store_n(&VIA[i].port, 0u, __ATOMIC_RELEASE);
            return;
        }
    }
}

// The PAKE's answer, once its worker is done, to the connection held for it.
static void later(void) {
    char doc[DOC_MAX];
    int st = moy_wa_later(doc, sizeof doc);
    if (st != 0 && W->afd >= 0) {
        out_t o = {.fd = W->afd};
        json(&o, st, doc);
        close_conn(&W->afd);
    } else if (st != 0 && W->asi >= 0) {
        signin_answer(&W->si[W->asi], W->aid, st, doc);
        W->asi = -1;
    }
}

static void answer_vm(out_t *o, const char *resp, size_t n);

// The parked live request's answer: the VM's `resp`, or NULL for a 503.
static void unpark_live(const char *resp, size_t n) {
    lout_t lv = {.gen = W->pgen, .id = W->pid};
    out_t o = {.fd = -1, .lv = &lv, .seal = W->pseal.on ? &W->pseal : NULL};
    lout_open(&lv);
    if (resp != NULL) {
        answer_vm(&o, resp, n);
    } else {
        json(&o, 503, "{\"error\":\"busy\"}");
    }
    lout_end(&o);
    W->plive = 0;
}

// The parked request's end: the VM's answer sent once it came, or a 503
// once nobody answered in MOY_WEB_DEFER_MS (from the park, or from the
// VM's take, so a request the VM took is never pulled from under it). 1
// when it ended.
static int deliver(void) {
    if (!parked()) {
        return 0;
    }
    uint32_t now = moy_net_ms();
    moy_mutex_lock(&W->mu);
    uint32_t since = W->taken ? W->taken_at : W->parked_at;
    int due = W->ans != NULL || (uint32_t)(now - since) >= MOY_WEB_DEFER_MS;
    moy_mutex_unlock(&W->mu);
    if (!due) {
        return 0;
    }
    size_t n;
    char *a = park_end(&n);
    if (W->plive) {
        unpark_live(a, n);
    } else {
        out_t o = {.fd = W->pfd, .seal = W->pseal.on ? &W->pseal : NULL};
        if (a != NULL) {
            answer_vm(&o, a, n);
        } else {
            json(&o, 503, "{\"error\":\"busy\"}");
        }
        close_conn(&W->pfd);
    }
    moy_net_free(a);
    req_done();
    moy_seal_wipe(&W->pseal, sizeof W->pseal);
    return 1;
}

// THE WAITING CONNECTIONS. An accepted connection waits in a place of its
// own until its request's first bytes are there to read, so a client that
// connects and sends nothing (a browser's spare connection) holds no pass:
// one silent for MOY_HTTP_RECV_MS is closed. The listener's connections are
// taken while a place is free; past them the stack's backlog holds the rest.
static int take_waiting(void) {
    int did = 0;
    for (int i = 0; i < WAITING; i++) {
        if (W->wait[i].fd >= 0) {
            continue;
        }
        uint32_t peer = 0;
        int fd = moy_http_accept(W->lfd, &peer);
        if (fd < 0) {
            break;
        }
        W->wait[i] = (waiting_t){.fd = fd, .peer = peer, .at = moy_net_ms()};
        did = 1;
    }
    return did;
}

// Up to `max` waiting connections whose bytes came, served oldest first;
// the silent ones past their wait closed.
static int serve_waiting(int max) {
    int did = take_waiting();
    fd_set rd;
    FD_ZERO(&rd);
    int top = -1;
    for (int i = 0; i < WAITING; i++) {
        if (W->wait[i].fd >= 0) {
            FD_SET(W->wait[i].fd, &rd);
            top = W->wait[i].fd > top ? W->wait[i].fd : top;
        }
    }
    struct timeval tv = {0, 0};
    if (top < 0 || select(top + 1, &rd, NULL, NULL, &tv) < 0) {
        return did;
    }
    for (int served = 0; served < max && !parked();) {
        int pick = -1;
        for (int i = 0; i < WAITING; i++) {
            waiting_t *w = &W->wait[i];
            if (w->fd >= 0 && FD_ISSET(w->fd, &rd)
                && (pick < 0 || (int32_t)(w->at - W->wait[pick].at) < 0)) {
                pick = i;
            }
        }
        if (pick < 0) {
            break;
        }
        waiting_t w = W->wait[pick];
        W->wait[pick].fd = -1;
        W->peer = w.peer;
        via_take(w.fd);
        serve(w.fd);
        did = 1;
        served++;
    }
    uint32_t now = moy_net_ms();
    for (int i = 0; i < WAITING; i++) {
        if (W->wait[i].fd >= 0 && (uint32_t)(now - W->wait[i].at) >= MOY_HTTP_RECV_MS) {
            close_conn(&W->wait[i].fd);
            did = 1;
        }
    }
    return did | take_waiting();
}

// One pass of the server: the sign-in's worker's answer, the goodbye, the
// sockets signing in, the parked request's end, the live socket's next
// request and the connections whose requests came. Under `run`.
static int pass(int max) {
    later();
    moy_wa_poll();
    if (W->lent && !moy_signin_on()) {
        stop_now();
        return 0;
    }
    if (W->closing
        && (uint32_t)(moy_net_ms() - W->closing_at) >= MOY_WEB_CLOSING_MS) {
        stop_now();
        return 0;
    }
    if (W->lfd < 0) {
        return 0;
    }
    int did = signin_poll();
    did |= deliver();
    if (parked()) {
        return did;                 // the request buffer is the parked one's
    }
    did |= serve_live();
    if (!parked()) {
        did |= serve_waiting(max);
    }
    return did;
}

// -- THE SERVER'S TASK (moy_net.h, moy_web_task) -------------------------------------
//
// Where the passes are the task's, it runs one, lets `run` go, and waits on
// the listener, the waiting connections and the sockets signing in, at most
// TASK_TICK_MS (TASK_SOON_MS while an answer is owed it: the VM's, the
// sign-in's worker's, a socket the live bridge is to take), so the console's
// frame never carries a request, and the VM's calls meet it only at `mu`. It
// is made while the host listens and ends when it stops listening.

// The wait after a pass: what to wake on into `rd`, the highest descriptor
// (-1: none), and how long.
static int task_wait_set(fd_set *rd, uint32_t *ms) {
    FD_ZERO(rd);
    int top = -1, soon = parked() || W->afd >= 0 || W->asi >= 0;
    int place = 0;
    for (int i = 0; i < WAITING; i++) {
        int fd = W->wait[i].fd;
        place |= fd < 0;
        if (fd >= 0) {
            FD_SET(fd, rd);
            top = fd > top ? fd : top;
        }
    }
    if (W->lfd >= 0 && place && !parked()) {
        FD_SET(W->lfd, rd);
        top = W->lfd > top ? W->lfd : top;
    }
    for (int i = 0; i < SIGNINS; i++) {
        signin_t *si = &W->si[i];
        if (si->fd >= 0 && si->state == SI_HANDING) {
            soon = 1;
        } else if (si->fd >= 0) {
            FD_SET(si->fd, rd);
            top = si->fd > top ? si->fd : top;
        }
    }
    *ms = soon ? TASK_SOON_MS : TASK_TICK_MS;
    return top;
}

static void task_body(void) {
    for (;;) {
        while (__atomic_load_n(&W->ask, __ATOMIC_ACQUIRE)) {
            moy_net_sleep_ms(1);    // a control call goes first
        }
        moy_turn_take(&W->run);
        if (!W->want_task || (W->lfd < 0 && !W->closing)) {
            W->tasked = 0;
            unhold();
            return;
        }
        place_task();
        pass(WAITING);
        fd_set rd;
        uint32_t ms;
        int top = task_wait_set(&rd, &ms);
        moy_turn_give(&W->run);
        // A descriptor a control call closes meanwhile ends the wait early
        // (or answers EBADF): the next pass looks again under `run`.
        struct timeval tv = {0, (long)ms * 1000L};
        if (top < 0 || select(top + 1, &rd, NULL, NULL, &tv) < 0) {
            moy_net_sleep_ms(ms);
        }
    }
}

#if defined(MOY_ON_BOARD)
static void task_main(void *arg) {
    (void)arg;
    task_body();
    moy_task_delete(MOY_TASK_WEB, NULL);
}
#elif defined(MOY_THREADS)
static void *task_main(void *arg) {
    (void)arg;
    task_body();
    return NULL;
}
#endif

// The task made where the passes are to be its and the host listens.
// Under `run`.
static void task_spawn(void) {
    if (!W->want_task || W->tasked || W->lfd < 0) {
        return;
    }
    W->tasked = 1;
    #if defined(MOY_ON_BOARD)
    if (!moy_task_spawn(MOY_TASK_WEB, task_main, NULL, NULL)) {
        W->tasked = 0;
    }
    #elif defined(MOY_THREADS)
    pthread_t t;
    if (pthread_create(&t, NULL, task_main, NULL) == 0) {
        pthread_detach(t);
    } else {
        W->tasked = 0;
    }
    #else
    W->tasked = 0;
    #endif
    if (!W->tasked) {
        W->want_task = 0;           // no task: the caller's polls stay the passes
    }
}

int moy_web_task(int on) {
    if (!ensure()) {
        return 0;
    }
    #if !defined(MOY_ON_BOARD) && !defined(MOY_THREADS)
    on = 0;
    #endif
    hold();
    W->want_task = on != 0;
    task_spawn();
    int got = W->want_task;
    unhold();
    return got;
}

int moy_web_poll(void) {
    if (W == NULL) {
        return 0;
    }
    if (__atomic_load_n(&W->want_task, __ATOMIC_ACQUIRE)) {
        moy_mutex_lock(&W->mu);
        int waits = W->park && !W->taken;
        moy_mutex_unlock(&W->mu);
        return waits;               // the task's passes: the VM's part is the take
    }
    moy_turn_take(&W->run);
    int did = pass(MOY_WEB_POLL_MAX);
    unhold();
    return did;
}

void moy_web_abort(void) {
    if (W != NULL) {
        close_conn(&W->cur);
    }
}

int moy_web_take(const char **method, size_t *method_n, const char **target,
                 size_t *target_n, const char **body, size_t *body_n) {
    if (W == NULL) {
        return 0;
    }
    moy_mutex_lock(&W->mu);
    int got = W->park && !W->taken && W->ans == NULL;
    if (got) {
        moy_http_req_t *r = &W->preq;
        *method = r->method;
        *method_n = r->method_n;
        *target = r->target;
        *target_n = r->target_n;
        *body = W->req + r->head_end;
        *body_n = W->pbn;
        W->taken = 1;
        W->taken_at = moy_net_ms();
    }
    moy_mutex_unlock(&W->mu);
    return got;
}

int moy_web_live_asked(void) {
    if (W == NULL) {
        return 0;
    }
    moy_mutex_lock(&W->mu);
    int live = W->park && W->plive;
    moy_mutex_unlock(&W->mu);
    return live;
}

// The VM's response, as it wrote it: sealed when the request was, its status
// kept and its body the records' plaintext.
static void answer_vm(out_t *o, const char *resp, size_t n) {
    if (o->seal == NULL) {
        raw(o, resp, n);
        return;
    }
    int status = 500;
    if (n > 12 && memcmp(resp, "HTTP/1.", 7) == 0) {
        status = atoi(resp + 9);
    }
    const char *end = resp + n, *b = resp;
    for (; b + 3 < end && memcmp(b, "\r\n\r\n", 4) != 0; b++) {
    }
    b = b + 3 < end ? b + 4 : end;
    answer(o, status, NULL, b, (size_t)(end - b));
}

// The VM's answer is copied for the pass that sends it: the VM never waits
// on the page's socket. Without the task the caller's own pass sends it now.
void moy_web_answer(const void *resp, size_t n) {
    if (W == NULL) {
        return;
    }
    char *a = moy_net_alloc(n ? n : 1u);
    moy_mutex_lock(&W->mu);
    if (a != NULL && W->park && W->taken && W->ans == NULL) {
        memcpy(a, resp, n);
        W->ans = a;
        W->ans_n = n;
        a = NULL;
    }
    moy_mutex_unlock(&W->mu);
    moy_net_free(a);                // nothing waits for it, or no memory: the park's 503
    if (!__atomic_load_n(&W->want_task, __ATOMIC_ACQUIRE)) {
        moy_turn_take(&W->run);
        deliver();
        unhold();
    }
}

int moy_web_handle(const char *method, size_t method_n, const char *target,
                   size_t target_n, char *b, size_t body_n, char **out,
                   size_t *out_n) {
    *out = NULL;
    *out_n = 0;
    if (W == NULL) {
        return 0;
    }
    out_t o = {.fd = -1};
    hold();
    if (!bufs()) {
        unhold();
        return 0;
    }
    W->peer = 0;
    moy_seal_wipe(&W->hseal, sizeof W->hseal);
    unprefix(&o, &target, &target_n);
    int done = route(&o, method, method_n, target, target_n, b, body_n);
    if (done == ROUTE_PARKED) {
        moy_net_free(o.buf);
        W->hseal = o.sealed;
        *out_n = o.bn;
        unhold();
        return 0;
    }
    if (done == ROUTE_LATER) {
        char doc[DOC_MAX];
        int st;
        while ((st = moy_wa_later(doc, sizeof doc)) == 0) {
            moy_net_sleep_ms(1);
        }
        json(&o, st, doc);
        done = ROUTE_DONE;
    }
    unhold();
    *out = o.buf;
    *out_n = o.n;
    return done == ROUTE_DONE;
}

int moy_web_handle_answer(const char *resp, size_t n, char **out, size_t *out_n) {
    *out = NULL;
    *out_n = 0;
    if (W == NULL) {
        return MOY_ENOMEM;
    }
    out_t o = {.fd = -1, .seal = W->hseal.on ? &W->hseal : NULL};
    moy_turn_take(&W->run);
    o.err = !bufs();
    if (!o.err) {
        answer_vm(&o, resp, n);
    }
    moy_seal_wipe(&W->hseal, sizeof W->hseal);
    unhold();
    *out = o.buf;
    *out_n = o.n;
    return o.err ? MOY_ENOMEM : 0;
}

int moy_web_pack(const char *root, const char *kinds, int bytes, char **out,
                 size_t *out_n) {
    *out = NULL;
    *out_n = 0;
    if (!ensure()) {
        return MOY_ENOMEM;
    }
    out_t o = {.fd = -1};
    hold();
    o.err = !bufs();
    names_t l;
    const char **ix;
    int rc = 0;
    if (!o.err) {
        if (root_lists(root, &l, &ix)) {
            pack(&o, root, kinds, bytes, &l, ix);
        } else {
            rc = l.rc;
        }
    }
    unhold();
    *out = o.buf;
    *out_n = o.n;
    return o.err ? MOY_ENOMEM : rc;
}
