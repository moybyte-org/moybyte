// moy_net: the links (docs/history/kernel_survival_2026-10.md section 6).
//
// One body for every tier: the boards, the browser, the unix port and
// CPython (by ctypes, runtime/host/net_binding.py). The wire's pure half -- the
// HTTP request parser and response head (moy_http.c), the sync batch's
// envelope and root rule (moy_sync.c), the WiFi credential rules -- touches
// no socket, radio or file, and fuzz_net.c runs it under the sanitizers; it
// reads untrusted bytes, and every span it returns lies inside the buffer it
// was given. Above it: the sync apply over native/moy_store
// (moy_sync_apply.c), the webhost (moy_webhost.c) over the platform and its
// listener (moy_net_port.c), the WiFi driver (moy_wifi.c) and the ESP-NOW
// link (moy_link.c).

#ifndef MOY_NET_H
#define MOY_NET_H

#include "moy_platform.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

// -- HTTP ----------------------------------------------------------------------

enum {
    MOY_HTTP_OK = 0,
    MOY_HTTP_PARTIAL = 1,   // the head's blank line has not arrived
    MOY_HTTP_BAD = 2,       // a head whose request line has no target
};

// The largest Content-Length a request is believed about; beyond it the
// receiver's own cap ends the read first.
#define MOY_HTTP_CLEN_MAX 0x7fffffffu

typedef struct {
    const char *method;     // the request line up to its first space
    size_t method_n;
    const char *target;     // the request TARGET verbatim, query and all
    size_t target_n;
    uint32_t clen;          // the last Content-Length header's value, else 0
    size_t head_end;        // the byte just past the blank line
} moy_http_req_t;

// One request head off the first `n` bytes of `buf`. The head ends at the
// first "\r\n\r\n", or, when there is none, at the first "\n\n". The request
// line splits on single spaces (two spaces make an empty target); a header is
// Content-Length when its name, trimmed of ASCII whitespace, matches without
// regard to ASCII case, and its value counts when it is decimal digits after an
// optional '+' (a sign, any other byte or a value past MOY_HTTP_CLEN_MAX reads
// 0). PARTIAL and BAD leave `r` zeroed.
int moy_http_parse(const char *buf, size_t n, moy_http_req_t *r);

// The value of `name` in the target's query string: 1 and its span, or 0 (and
// an empty span). Pairs split on '&' and at their first '='; a name with no
// '=' has the empty value. No percent-decoding: what rides a query here is a
// session id, a sequence number and a tag in hex, and a decoder is code that
// can be wrong about a credential.
int moy_http_query(const char *target, size_t n, const char *name,
                   size_t name_n, const char **val, size_t *val_n);

typedef struct {
    int status;             // 0 when the status line does not parse
    uint32_t clen;          // Content-Length, 0 when absent or unreadable
    const char *loc;        // Location's value, trimmed; NULL when none
    size_t loc_n;
    size_t head_end;        // the byte past the blank line
    uint8_t keep;           // the connection outlives the response (below)
    uint8_t sized;          // its Content-Length read
    uint8_t coded;          // it names a Transfer-Encoding
} moy_http_resp_t;

// A response head off the first `n` bytes of `buf`: MOY_HTTP_OK with `r`
// filled, or MOY_HTTP_PARTIAL until the "\r\n\r\n" arrives. Header names
// match without regard to ASCII case. `keep` is 1 when the server keeps the
// connection open after this body and the body's end is known: a Connection
// header names keep-alive and none names close, a Content-Length reads, and
// there is no Transfer-Encoding (moy_ota.h's THE POOL).
int moy_http_resp_parse(const char *buf, size_t n, moy_http_resp_t *r);

// -- the listener and the platform (moy_net_port.c) -----------------------------

#define MOY_HTTP_REQ_MAX 65536      // a request past this is cut there
#define MOY_HTTP_BACKLOG 6          // lwip's accept mbox: past it a SYN is reset
#define MOY_HTTP_RECV_MS 400        // a request's head, from its first wait to its blank line
#define MOY_HTTP_BODY_MS 3000       // ...and the whole request, its body with it
#define MOY_HTTP_SEND_MS 2000       // a client that takes no bytes this long is gone

// A non-blocking listener on every interface: its descriptor, or -errno.
int moy_http_listen(uint16_t port);
// One pending connection, blocking with MOY_HTTP_RECV_MS and MOY_HTTP_SEND_MS
// as its waits, or -1.
// `*peer` is its IPv4 address (network order), 0 where there is none.
int moy_http_accept(int lfd, uint32_t *peer);
// The port a connection's peer sends from (host order), 0 where none reads.
uint16_t moy_http_peer_port(int fd);
// Read one request off `fd` into `buf`: its head and as much of its body as
// Content-Length names, up to `cap` bytes. MOY_HTTP_OK and `*got`, or
// MOY_HTTP_BAD when no head arrived. A head not whole MOY_HTTP_RECV_MS after
// the read began is no head, and a body stops where it stands
// MOY_HTTP_BODY_MS after, however the client trickles it.
int moy_http_recv(int fd, char *buf, size_t cap, moy_http_req_t *r,
                  size_t *got);
// Read on into `buf`, which holds `n` bytes, until it holds `cap`, the peer
// stops sending or MOY_HTTP_BODY_MS have passed: the bytes it then holds.
size_t moy_http_recv_more(int fd, char *buf, size_t n, size_t cap);
// All `n` bytes, or -1 when the client stopped taking them.
int moy_http_send(int fd, const void *p, size_t n);
void moy_http_close(int fd);

// The platform under the links: a millisecond clock since boot (moy_net_ms64,
// which never wraps, and its low 32 bits), a sleep, and memory that is the
// kernel's (PSRAM on a board), never the VM's heap: moy_net_alloc_lasting's for
// a table kept for the board's life from its first use (the region on a
// board, moy_kmem.h), moy_net_alloc_run's for what a server may pile up while
// an app reads slowly (a WebSocket's messages, never the region), each zeroed
// and freed with moy_net_free.
uint64_t moy_net_ms64(void);
uint32_t moy_net_ms(void);
void moy_net_sleep_ms(uint32_t ms);
void *moy_net_alloc(size_t n);
void *moy_net_alloc_lasting(size_t n);
void *moy_net_alloc_run(size_t n);
void moy_net_free(void *p);
// The SHA-256 of `n` bytes at `p`, at the platform's speed: the board's SHA
// engine (mbedtls) on a board, moy_ota.h's software digest elsewhere. A
// compiled module's admission hashes megabytes with it (moy_ota_admit_module).
void moy_net_sha256(const void *p, size_t n, uint8_t out[32]);

// The wall clock (docs/os_2026-11/hardware.md section 1). A board's clock
// counts from power-on until NTP sets it: the WiFi driver asks whenever the
// station holds an address, for whichever holder raised it, and keeps the
// answer's mark in RTC memory, so a soft reset (the VM's, or the chip's own
// software reset, across which its RTC keeps the time) stays synced and a
// power-off reads unsynced until the next answer. The host, the unix port
// and the browser read their machine's clock, synced.
//
// moy_net_time: the wall clock in Unix seconds on every tier, the one clock
// the stamps the kernel takes are on (a paired browser's times, a synced
// file's journal entry), so a board, the host and the browser stamp an
// instant alike and the console's wallclock reads them as it reads every
// time. A board's system clock counts from 2000, MicroPython's epoch on the
// esp32 port (machine.RTC sets it so, and the WiFi driver sets NTP's answer
// MOY_NET_CLOCK_EPOCH back, moy_wifi.c), so its time() takes the epoch back;
// the unix port, the browser and the host count from 1970.
#ifdef MOY_ON_BOARD
#define MOY_NET_CLOCK_EPOCH 946684800       // 1970-01-01 to 2000-01-01
#else
#define MOY_NET_CLOCK_EPOCH 0
#endif
static inline int64_t moy_net_time(void) {
    return (int64_t)time(NULL) + MOY_NET_CLOCK_EPOCH;
}
#define MOY_CLOCK_UNSYNCED 0
#define MOY_CLOCK_SYNCED 1
#define MOY_CLOCK_ASKING 2          // unsynced, a first answer still awaited
#define MOY_CLOCK_SERVER "pool.ntp.org"
#define MOY_CLOCK_SERVER_MAX 63
// The clock's state, and the Unix time of the last answer in `*at` (NULL
// when not wanted; 0 while unsynced).
int moy_clock_state(int64_t *at);
// The server the next sync asks: NULL or "" for MOY_CLOCK_SERVER. 0, or -1
// for a name longer than MOY_CLOCK_SERVER_MAX.
int moy_clock_server(const char *name);
// A board with a battery-kept clock chip (the CoreS3's BM8563): its time,
// Unix seconds, taken at boot as an answer, so the clock reads synced until
// a power-on finds it behind; and every NTP answer handed back to the chip
// through the board's moy_board_rtc_set (weak: a board without a chip has none).
void moy_clock_restore(int64_t unix_s);
void moy_board_rtc_set(int64_t unix_s);
// What a certificate's dates are read against (moy_net_port.c). `floor` is
// the newest of the image's build day and the newest start date of a
// certificate this board has seen verify, which a board keeps across power-off;
// `answer` is the Unix time NTP last answered, 0 for none. Nothing
// authenticates NTP, so an answer is trusted only from the floor to
// MOY_CLOCK_LEAP_MAX past it:
//   trusted     the clock as it reads, and a not-yet-valid date counts;
//   no answer   the clock raised to the floor, and a not-yet-valid date counts
//               once the clock is at or past the floor (a clock set by hand);
//   distrusted  the floor, and a not-yet-valid date never counts.
// The clock never reads before the floor, so a certificate that expired before
// it is refused whatever NTP says.
#define MOY_CLOCK_LEAP_MAX (400LL * 86400)
int64_t moy_clock_cert_time(int64_t now, int64_t floor, int64_t answer);
int moy_clock_future_counts(int64_t now, int64_t floor, int64_t answer);
// The Unix time of 00:00 UTC on the day before the one this file was compiled on
// (its local date), so it is never ahead of the UTC clock at build time.
int64_t moy_clock_build_day(void);
// The Unix time of a UTC date and time, the month 1 to 12.
int64_t moy_clock_civil(int year, int month, int day, int hour, int min, int sec);

// The reason phrase a response's status line carries ("OK" for a status the
// table does not name).
const char *moy_http_reason(int status);

// A WebSocket's upgrade, for the webhost's end and moy_sock's: a header's
// value in the head p[0, n), its name matched without case (NULL for none);
// and the Sec-WebSocket-Accept that answers `key` into out[MOY_WS_ACCEPT],
// its length, 0 for a key too long.
#define MOY_WS_KEY_MAX 64
#define MOY_WS_ACCEPT 32
const char *moy_http_header(const char *p, size_t n, const char *name, size_t *vn);
size_t moy_ws_accept(const char *key, size_t kn, char *out);

// A complete response head, Connection: close, for a body of `body_n` bytes:
// writes at most `cap` bytes (no NUL) and returns the length the whole needs.
size_t moy_http_head(char *out, size_t cap, int status, const char *ctype,
                     size_t body_n);

// -- the sync batch's envelope -----------------------------------------------

// The fields a batch carries, each a span of the body's JSON (NULL when
// the object has no such member; the LAST member by a name wins, as json.loads
// keeps it).
typedef struct {
    const char *v, *v_end;
    const char *root, *root_end;
    const char *ops, *ops_end;
    const char *at, *at_end;
} moy_sync_env_t;

enum {
    MOY_SYNC_OK = 0,
    MOY_SYNC_BAD = 1,       // not UTF-8, not JSON, or not an object
};

int moy_sync_decode(const char *body, size_t n, moy_sync_env_t *e);

// A batch's wire JSON from its fields as JSON texts: `v` and `ops` always,
// `root` only when not NULL (the v1 shape names none). Writes at most `cap`
// bytes (no NUL) and returns the length the whole needs. The batch carries no
// credential: the webhost's sealed session is its sign-in.
size_t moy_sync_encode(char *out, size_t cap, const char *v, size_t v_n,
                       const char *root, size_t root_n, const char *ops,
                       size_t ops_n);

// The store a batch speaks for, off its `v` and `root`: v1 is the carts root
// by definition (a `root` other than "carts" is refused, never read as
// carts); v2 names a root whose wire is 2, "files", "apps" or "system". A system
// batch (the console's own documents, runtime/carts/moy_sync.py's SYSTEM_ROOT) is
// never applied here: the webhost parks it for the VM, whose Settings decide
// which of its keys a browser may change (moy_sync.merge_system), and
// moy_sync_apply refuses every op of one.
// An apps batch is the apps' private folders (`apps/<id>/<key>`,
// runtime/carts/cart_files.py): every file of it crosses as bytes.
enum {
    MOY_SYNC_CARTS = 0,
    MOY_SYNC_FILES = 1,
    MOY_SYNC_SYSTEM = 2,
    MOY_SYNC_APPS = 3,
};

// `at` is how far the page has read the console's list of deleted carts
// (moy_gone.h's THE DELETED), `<id>.<n>`: "" where it says nothing.
#define MOY_SYNC_READ_TO 32
typedef struct {
    int root;                       // MOY_SYNC_CARTS, _FILES, _SYSTEM or _APPS
    const char *ops, *ops_end;      // the ops array
    char at[MOY_SYNC_READ_TO];
} moy_sync_batch_t;

// A POST /sync body read whole: OK, or BAD for anything moy_sync_decode
// refuses, a `v` that is not the integer 1 or 2, a root that pair does not
// serve, or `ops` that is not an array.
int moy_sync_batch(const char *body, size_t n, moy_sync_batch_t *b);

// The files root's folder of songs, and whether `name` (n bytes) is one of
// its songs: a name of the folder, no dot first, ending ".mp3" in any case.
// The media route serves these and a browser's store keeps them
// (moy_sync.local_song).
#define MOY_SYNC_MUSIC "Music"
int moy_sync_song(const char *name, size_t n);

// -- the sync apply (moy_sync_apply.c, over native/moy_store) ------------------

#define MOY_SYNC_PART_MAX (16 * 1024)
#define MOY_SYNC_ERRS 8

// The store a receiver applies into. `kinds` is the files root's allowlist
// (moy_files.FILE_KINDS), each name NUL-terminated and an empty one last; NULL
// when the receiver has no files layer, which refuses every files op.
// `shelf`, when not NULL, is where the apply notes each cart folder whose
// change reached the shelf: the names NUL-terminated, an empty one last, each
// once, added to what it already holds (moy_sync_shelf_note; `shelf[0]` is 0
// for none). One the batch deleted is there with a '/' after its name, and as
// it is besides where the batch made another in its place. "/" says that more
// changed than fits, the deleted ones kept before the others, and "//" that
// not even those do. `apps` is the apps root, NULL when the receiver has none, which refuses every apps
// op. An apps op names `<id>/<key>`, one file of one app's folder, as bytes
// ("b"), never text; its dc names `<id>`, the folder whole; a name holding
// '~' (a write's staging, moy_files.h) is refused. A files op may move an
// item into the store's Trash, back, or remove one of it (runtime/carts/
// moy_sync.py has the four ops): the user-files layer's own moves, by name.
typedef struct {
    const char *carts;
    const char *files;              // NULL: no files layer
    const char *kinds;
    int journal;                    // of record: a published carts file is a commit
    int64_t ts;                     // what that commit records as its time
    char *shelf;                    // NULL: the folders are not noted
    size_t shelf_cap;
    const char *apps;               // NULL: no apps root
    int spend;                      // the batch's bytes are the caller's to overwrite
    // An op whose path the other side holds open (the webhost's THE TWO
    // WRITERS): nonzero refuses it "open on the board". NULL: none is.
    int (*held)(int root, const char *rel, size_t n);
    // The batch's `at`, NULL for none: a carts or an apps op for a cart deleted
    // after it, or an `at` this store's list knows nothing of, is refused
    // MOY_SYNC_GONE and the page reads the store again.
    const char *at;
} moy_sync_store_t;

#define MOY_SYNC_GONE "deleted since"

// `name` (n bytes, a deleted one's '/' among them) added to a `shelf` list.
void moy_sync_shelf_note(char *list, size_t cap, const char *name, size_t n);

typedef struct {
    uint32_t applied;
    uint32_t refused;
    int shelf;                      // a cart was born or died, or a shelf file changed
    uint32_t at;                    // the page's number from here on, where only its
                                    // own deletions moved it; 0: as it was
    uint32_t nerr;                  // the refusals held below, the first MOY_SYNC_ERRS
    struct {
        uint32_t index;
        char why[40];
    } err[MOY_SYNC_ERRS];
} moy_sync_result_t;

// The segments of a store path `p` (n bytes) the receiver takes, or 0 for a
// path it refuses. The rule is an allowlist of shape: at most 256 characters,
// forward slashes only, no empty or dot segment, no backslash, NUL, CR or LF
// in one, and no segment moy_store_skip(.., history) keeps home -- 0 the
// wire's rule, 1 a store of record's, which keeps the journal.
int moy_sync_path(const char *p, size_t n, int history);

// Apply the ops array at [ops, ops_end) into `root` of `s`, one op at a time:
// a bad op is refused with its reason and never aborts the batch. A system
// root has no store here: each of its ops is refused "no such store".
// With `spend` an op's text is decoded where it lies in the batch (a decoded
// string and a decoded base64 are never longer than their source), so a part
// costs its request's buffer and no second block; without, in a block of the
// store's, and the batch is left as it came.
// A batch whose writes its store's volume has no room for (moy_vol_room, less
// MOY_SYNC_ROOM_KEEP) is refused whole before any of it is written, each
// writing op with "OSError: [Errno 28]"; its removals still apply.
#define MOY_SYNC_ROOM_KEEP (16u * 1024u)
void moy_sync_apply(const moy_sync_store_t *s, int root, const char *ops,
                    const char *ops_end, moy_sync_result_t *res);

// An app's prefs file between the board and the page it serves
// (runtime/carts/moy_docs.py's PREFS_NAME, in app folder `id`, `n` bytes),
// taken by the console's store of that app's prefs (moy_settings.h's THE
// APPS' PREFS, THE MERGE). modmoy_net.c's, and moy_net_host.c's
// moy_prefs_service_owns: a build with no console's prefs links none, so
// each consumer takes them weak.
// - moy_prefs_served: the file served to the page (the webhost's pull), the
//   base the page's next one is merged against.
// - moy_prefs_landed: the file landed from the page with `text` (`len`
//   bytes; "" when it was deleted, every row the page held taken away),
//   merged into the store.
// - moy_prefs_service_owns: whether the app keeps its prefs in its service,
//   whose rows cross key by key as 'P' (moy_svc_prefs.c): the service's
//   store is of record, and the page's file of them never lands.
void moy_prefs_served(const char *id, size_t n, const char *path);
void moy_prefs_landed(const char *id, size_t n, const char *text, size_t len);
int moy_prefs_service_owns(const char *id, size_t n);

// -- the webhost (moy_webhost.c) ---------------------------------------------------
//
// The console's own HTTP server: the baked bundle (native/moy_web) and the
// capability marker open, the sign-in (POST /auth, moy_webauth.c) open, and
// behind a sealed session the store's two pulls, the sync apply, the web
// terminal and whatever routes the VM answers (`defer`). A system batch is
// the VM's too: it is parked, its seal opened, when `defer` names its pull
// (/console.json), and refused 400 "no such store" when it does not. It is the
// kernel's: its listener, state and buffers are outside the VM's heap, so a
// soft reset leaves it serving and the next VM finds it so. The poll calls no
// Python; a deferred request is parked until the VM takes it (moy_web_take)
// and answers it (moy_web_answer), and one nobody answers in MOY_WEB_DEFER_MS
// is a 503.

#define MOY_WEB_CLOSING_MS 5000     // the goodbye window: outlasts the page's 3 s heartbeat
#define MOY_WEB_DEFER_MS 3000
#define MOY_WEB_POLL_MAX 4          // new connections one poll accepts
// The longest folder (a root or the system folder) a start takes, its NUL
// with it: a board's are a few bytes under /sd; the host library takes a
// developer machine's (runtime/host/host_native.py).
#ifndef MOY_WEB_PATH_MAX
#define MOY_WEB_PATH_MAX 96
#endif
#define MOY_WEB_MEDIA_PIECE 32768u  // GET /media's most bytes of a song per request

// The sign-in's backoff (moy_webhost.c's header): wrong credentials a source
// has free, wrong ones from anywhere before every source not signed in waits,
// the first window, its cap (each wrong one past the free ones doubles it),
// the sources remembered, the quiet that gives back one wrong one from
// anywhere past the free ones, and the quiet that clears a count within them.
#define MOY_WEB_AUTH_FREE 10
#define MOY_WEB_AUTH_FREE_ALL 30
#define MOY_WEB_AUTH_WAIT_MS 1000u
#define MOY_WEB_AUTH_WAIT_MAX_MS 300000u
#define MOY_WEB_AUTH_SOURCES 8
#define MOY_WEB_AUTH_DECAY_MS 600000u
#define MOY_WEB_AUTH_FORGET_MS 3600000u

enum {
    MOY_WEB_EV_SHELF = 1,           // a batch changed the shelf: rescan
    MOY_WEB_EV_STOPPED = 2,         // the listener closed (the goodbye ran out)
    MOY_WEB_EV_PAIRED = 4,          // a browser paired: the QR's token is spent
    MOY_WEB_EV_PASSWORD = 8,        // a claim set the password: the SSH server starts
};

typedef struct {
    uint16_t port;
    const char *carts;              // the carts root
    const char *files;              // the files root, NULL when there is none
    const char *kinds;              // the files root's kinds (moy_sync_store_t's)
    const char *system;             // the system folder (webkeys, password); NULL: open,
                                    // which only a host may be (a board refuses then)
    const char *defer;              // the paths the VM answers, NUL-separated, "" last
    const char *apps;               // the apps root, NULL when there is none
} moy_web_cfg_t;

typedef struct {
    uint8_t serving;                // the listener is up and not saying goodbye
    uint8_t closing;                // in the goodbye window
    uint8_t parked;                 // a deferred request waits for the VM
    uint8_t listening;              // the socket is bound (serving or saying goodbye)
    uint16_t port;
    uint32_t requests;              // served since start
    uint32_t events;                // pending MOY_WEB_EV_* (read by moy_web_events)
    int err;                        // the last start's errno, 0 when it bound
} moy_web_state_t;

// Bind and serve: 0, the errno the bind failed with, or MOY_EINVAL for a
// root or system folder past MOY_WEB_PATH_MAX, which is never cut short (the
// configuration stays as it was). A host already serving takes the new
// configuration and keeps its socket.
int moy_web_start(const moy_web_cfg_t *cfg);
// Stop. With `why`, answer every request with {"error":"closing","why":...}
// for MOY_WEB_CLOSING_MS first; without, close now.
void moy_web_stop(const char *why);
// One poll. Where the caller's polls are the server's passes: accept and
// serve up to MOY_WEB_POLL_MAX connections, 1 when it did any work. Where
// they are the task's (moy_web_task): nothing but 1 while a parked request
// waits for the VM to take it.
int moy_web_poll(void);
// THE SERVER'S TASK. `on`: every pass is a task's of its own from now
// (moy_webhost.c, THE SERVER'S TASK), made while the host listens and ended
// when it stops, so the caller's frame never carries a request; the VM
// still takes and answers the parked requests (moy_web_take, moy_web_answer,
// which copies the answer and returns). `off`: the caller's polls are the
// passes again. 1 when the passes are the task's (0 on a build without
// tasks).
int moy_web_task(int on);
void moy_web_state(moy_web_state_t *out);
uint32_t moy_web_events(void);      // the pending events, cleared
// The cart folders the batches since the last call changed on the shelf, as
// moy_sync_store_t's `shelf` list, moved into `out`: its length.
#define MOY_WEB_SHELF_BYTES 256u
size_t moy_web_shelf(char out[MOY_WEB_SHELF_BYTES]);

// The sign-in's state, kept in `system` (moy_webauth.h): the sign-in set up
// over that folder (it need not serve), the board's id and a fresh QR token
// (32 hex digits, "" while the sign-in is off), the board's claim (the
// same, "" too once a password is set: moy_webauth.c, THE CLAIM) or a fresh
// one that may replace a password (the cable's), whether the board pairs
// over the cable (the hello's "cable"), the paired browsers ("KID
// CREATED SEEN NAME" a line) and dropping one ("all": every one). A password
// changed or removed signs every browser out: its sessions end and a web
// terminal is cut, its key kept (moy_web_signout: how many sessions went).
int moy_web_auth(const char *system);
void moy_web_board_id(char out[33]);
void moy_web_token(char out[33]);
void moy_web_claim(char out[33]);
void moy_web_claim_new(char out[33]);
void moy_web_cable(int on);
size_t moy_web_keys(char *out, size_t cap);     // (size_t)-1: the keys file is unread
int moy_web_key_drop(const char *kid);
int moy_web_signout(void);

// THE TWO WRITERS (moy_webhost.c): what each side holds open, as root-
// qualified store paths ("carts/<folder>", "files/<kind>/<name>", a cart
// folder whole or one file), is read-only to the other. The board's are the
// VM's (moy_web_open: 1 when held, 0 when the page holds it or one it
// contains or one containing it, or the table is full); the page's are its
// POST /open's, kept MOY_WEB_OPEN_MS from its last. moy_web_opens copies the
// page's into `out`, each NUL-terminated and an empty one last: its length.
// An image with no screen (a Zero) has no console beside its page: no side
// to hold a path, so no /open (404, which the page asks once) and no table.
#if defined(MOY_ON_BOARD) && !__has_include("moy_scr.h")
#define MOY_WEB_SIDES 0
#else
#define MOY_WEB_SIDES 1
#endif
#define MOY_WEB_OPENS 8
#define MOY_WEB_OPEN_MAX 128
#define MOY_WEB_OPEN_MS 15000u
int moy_web_open(const char *path, int on);
// 1 while a page is with the console: the host serves and a request came
// within MOY_WEB_OPEN_MS (an open page asks every few seconds: its sync's
// heartbeat, GET /sync every 3 s, worker.js HEARTBEAT_MS).
int moy_web_page(void);
size_t moy_web_opens(char *out, size_t cap);

// The parked request: 1 and its spans (good until moy_web_answer), or 0.
int moy_web_take(const char **method, size_t *method_n, const char **target,
                 size_t *target_n, const char **body, size_t *body_n);
// 1 while the parked request taken is the live socket's page's (moy_live.c,
// THE REQUESTS), 0 for one off a connection or with none.
int moy_web_live_asked(void);
// Answer the parked request with a complete response and close it.
void moy_web_answer(const void *resp, size_t n);
// Close the connection a poll was serving when the VM's store raised under it.
void moy_web_abort(void);

// THE DOOR'S BROWSERS (moy_tls_srv.c): a connection the secure door joins to
// the webhost comes from 127.0.0.1, so before it connects the door names the
// browser behind it by its own end's port, and the webhost takes that
// browser's address as the connection's source (the sign-in's backoff counts
// per browser, not once for every browser behind the door). An address of 0
// forgets the port. Only a connection from 127.0.0.1 is looked up, and each
// name is taken once.
#define MOY_WEB_VIA_MAX 4
void moy_web_via(uint16_t port, uint32_t ip);

// Bind the configured host on `port` (a configure-only moy_web_start first):
// 0, or the errno the bind failed with. A listener already on `port` stays.
int moy_web_bind(uint16_t port);

// The router without a socket (the host's tests and seam): a request's whole
// response appended to `out` (moy_net_alloc'd, grown as needed; `*out_n` its
// length), or 0 when the request is one the VM answers: then `body` is opened
// in place, `*out_n` its plain length, and the VM's response goes through
// moy_web_handle_answer, which seals it as the request was (a plain copy on
// the open host) into `out` the same way: 0, or MOY_ENOMEM.
int moy_web_handle(const char *method, size_t method_n, const char *target,
                   size_t target_n, char *body, size_t body_n,
                   char **out, size_t *out_n);
int moy_web_handle_answer(const char *resp, size_t n, char **out, size_t *out_n);

// A store root as the pull's JSON object, into `out` as moy_web_handle's.
// `kinds` restricts the top-level folders walked (NULL: every one); `bytes`
// carries every file as {"b": base64} (the apps root), else a file the wire
// carries as bytes by its name alone.
int moy_web_pack(const char *root, const char *kinds, int bytes, char **out,
                 size_t *out_n);

// The image's bundle: "<count> <bytes> <digest>", or NULL with none baked.
const char *moy_web_stamp_text(void);

// -- HTTPS on demand (moy_tls_srv.c) --------------------------------------------
//
// An iPhone runs a page that came from a plain-http address with no JIT, so
// the console offers its page over TLS too, on demand: `POST /tls` (open, as
// the page asks before it signs in on the new origin) opens the door on
// MOY_TLS_PORT, making the board's self-signed certificate the first time
// (kept in the system folder as MOY_TLS_CERT and MOY_TLS_KEY), and the door
// closes itself MOY_TLS_IDLE_MS after its last connection ends. Behind it is
// the webhost itself, over loopback: every route, seal and socket as over
// http. An image takes it where its board defines MOY_NET_HTTPS; elsewhere
// the route answers 404 and GET /sync names no "tls".
#define MOY_TLS_PORT 443
#define MOY_TLS_CONNS 2             // connections at once (the live socket, a request); past them the backlog waits
#define MOY_TLS_IDLE_MS 120000u      // a page at the pairing prompt holds no connection
#define MOY_TLS_CERT "/tls.der"
#define MOY_TLS_KEY "/tls.key"
#define MOY_TLS_STARTING 1
#define MOY_TLS_UP 2

// The system folder the certificate is kept in.
void moy_tls_at(const char *system);
// Open the door in front of the webhost on `back`: MOY_TLS_UP, MOY_TLS_STARTING
// (ask again), or -errno.
int moy_tls_open(uint16_t back);
// Whether the heap is too short for a Terminal behind the door: a session
// (its shell's stack, its buffers, about 25 KB on the C3) on top of the
// door's sessions and the page's burst through it took the C3's internal
// heap from about 50 KB to under 3 KB (2026-11-26), so the page's Terminal
// opens over https only above these, and says why it does not
// (moy_tty_live.c; the page's http address has the Terminal as ever). Never
// on a board with PSRAM, which holds the sessions and the shell's stack.
#define MOY_TLS_TERM_FREE (56u * 1024u)
#define MOY_TLS_TERM_BLOCK (16u * 1024u)
int moy_tls_low(void);

// -- the web-console switch (moy_webconsole.c) --------------------------------------
//
// The mode the Settings row and the dev channel's `web` turn on and off. A start
// never waits: it configures the webhost and returns JOINING, and each poll
// brings the switch on -- SERVING once the link has an address and the bind
// took, FAILED once MOY_WC_JOIN_MS passed without one or the bind refused. The
// link is the kernel's WiFi driver where the image has one (moy_net_link);
// elsewhere the caller names the address (`ip`, network order).

#define MOY_WC_JOIN_MS MOY_NET_DIAL_MS

enum {
    MOY_WC_OFF = 0,
    MOY_WC_JOINING = 1,
    MOY_WC_SERVING = 2,
    MOY_WC_CLOSING = 3,             // the goodbye window
    MOY_WC_FAILED = 4,
};

typedef struct {
    uint8_t state;
    uint8_t dialled;                // the kernel dialled its kept network for this join
    uint16_t port;
    uint32_t ip;                    // the address served on, network order; 0 when none
    int err;                        // FAILED: the bind's errno, or ETIMEDOUT for no link
} moy_wc_state_t;

int moy_wc_on(const moy_web_cfg_t *cfg, uint32_t ip);
void moy_wc_off(const char *why);
int moy_wc_poll(void);              // 1 when the state moved
void moy_wc_state(moy_wc_state_t *out);
// "http://a.b.c.d[:port]/" (with "#t=TOKEN&b=ID" when `paired`: the QR's
// link, a token minted for it, both base64url, ID the board id's first 8
// bytes): its length, 0 with no address.
size_t moy_wc_url(char *out, size_t cap, int paired);

// The kernel's link where the image has one: whether it holds an address.
int moy_net_link(uint32_t *ip);
// Whether the kernel's station is asked for a network and has no address yet:
// a request on the http worker's task waits for it up to MOY_NET_DIAL_MS before
// it resolves its host, so the console asks for the link and never waits on
// it (the media service's task waits on the gate itself, moy_net_await). The
// budget is the console's for every wait on a join (device_wifi.JOIN_MS,
// moy_ota.DIAL_MS): an association through a P4's C6 can fail four or five
// attempts before moy_wifi.c's backoff lands it, past 20 s (#58).
int moy_net_dialing(void);
#define MOY_NET_DIAL_MS 30000u

// THE NETWORK'S GATE: whether a request may reach the network now. On a board
// its station's link holds an address (moy_wifi.c), so nothing reaches lwIP
// before the link is up. The host's twin (moy_net_host.c) models a station only when a
// test asks for one; an image with neither (the unix port, the browser) has
// no gate. moy_conn_open refuses MOY_NET_ENET behind it, so every client on
// it (moy_httpc, the fetch worker, the media service, the updater) is gated.
// moy_net_open asks it in every image, 1 where there is none; moy_net_online
// is the station's own, and only moy_net_port.c names it, weakly.
int moy_net_online(void);
int moy_net_open(void);

// The floor a certificate's dates are held to (moy_net_port.c's THE FLOOR),
// read from NVS: once a start, on the VM's task (moy_nvs.h). A handshake on
// an image without it, or before it, has the image's build day.
void moy_net_clock_load(void);
#define MOY_NET_ENET 101            // no network: ENETUNREACH

// The gate waited for by a worker's task that polls it, the station's dial
// given MOY_NET_DIAL_MS from `*since` (moy_net_ms, set by the first call):
// 1 online, 0 to poll again, -MOY_NET_ENET when no link came.
int moy_net_await(uint32_t *since);

// -- the shell's network commands (native/moy_sh: ifconfig, ping, nslookup, ssh) ---
//
// What the shell's C commands read and ask of the network on a board. The
// shell takes each weakly (moy_sh_cmds.c), so a build without them (the
// browser's shell, the simulator) has no network and its commands say so,
// and the suite's harness stands in for them (native/moy_sh/host/net_fake.c).
// None waits: a command polls, and each wait between its looks parks its run,
// so the frame goes on (native/moy_sh/moy_sh_board.h, THE RUNNER).

// The station as ifconfig shows it (moy_wifi.c): the network it is on or was
// asked for, its address, mask, gateway and first DNS server (network order,
// 0 none) and its MAC, read from the kernel's state and the interface's, never
// across to a companion radio. MOY_WIFI_DOWN, _IDLE (up, no network asked),
// _JOINING (asked, no address yet) or _JOINED; moy_wifi_link's fifth,
// _REFUSED, is a network asked whose last try was refused or lost (the
// driver tries again).
enum { MOY_WIFI_DOWN, MOY_WIFI_IDLE, MOY_WIFI_JOINING, MOY_WIFI_JOINED, MOY_WIFI_REFUSED };
int moy_wifi_info(char ssid[33], uint32_t addr[4], uint8_t mac[6]);
// The station's link as the bar's Wi-Fi glyph shows it (moy_wifi.c): one of
// the five above, from the kernel's state alone -- no interface read, no
// allocation, any task.
int moy_wifi_link(void);

// The radio held for a shell command's run (moy_wifi.c), or let go: tag "sh"
// on the shell's row (moy_lease.h's THE RADIO, MOY_LEASE_SHELL), which also
// dials the network the driver kept (THE BOOK below); 0 or MOY_LEASE_*. A
// station that is the board's own (MOY_NET_WIFI_OWN, the Zero's) is up
// whoever holds it, so there it takes no row: the lease table is made at its
// first take, and one made in the middle of a session splits the C3's heap
// for good. The tag's holds are counted, the shell's Python commands' with
// these (moy_lease.h's THE RADIO): a session's `ssh` holds the radio for its
// whole length (moy_sh_ssh.c), and a `ping` or a `wifi scan` ending meanwhile
// keeps it up. Called on the console's task
// (the session's hop): the book may start the driver, which reads NVS, and a
// runner's stack may be PSRAM.
int moy_wifi_shell_hold(int on);

// The resolver, polled (moy_net_port.c: lwIP's, on its own task, IPv4):
// moy_net_resolve asks for `name`'s address and answers the query's number,
// or minus an errno (MOY_NET_ENET behind the gate); moy_net_resolved answers
// 0 while it is out, 1 with *ip (network order), -ENOENT for no answer (no
// such name, or none came) and -EBUSY when a later query took the resolver,
// which holds one at a time. A query given up on is never answered into the
// asker's memory: its answer lands in the resolver's own slot.
int moy_net_resolve(const char *name);
int moy_net_resolved(int q, uint32_t *ip);

// The ICMP echo (moy_net_port.c): a raw socket, a 64-byte echo request sent
// to `ip` as `id` and `seq`, and the replies to `id` from `ip` read as they
// come, never waiting: the reply's bytes with *seq and *ttl, else 0 (none
// waits, or the socket failed, which ping counts as a loss). Open answers the
// socket, or minus an errno.
int moy_net_echo_open(void);
int moy_net_echo_send(int fd, uint32_t ip, uint16_t id, uint16_t seq);
int moy_net_echo_recv(int fd, uint32_t ip, uint16_t id, uint16_t *seq, uint8_t *ttl);
void moy_net_echo_close(int fd);

// -- the Zero's pins (moy_gpio.c) and the setup portal (moy_dns.c) ------------------

// /gpio: a response document into `out` and its HTTP status. The webhost
// routes it where the board has a pin table. A pin is driven under a lease
// (moy_gpio.c's header): one another process holds is refused busy.
int moy_gpio_request(int post, const char *target, size_t tn, const char *body,
                     size_t bn, char *out, size_t cap);
// The board's pins (moy_net_port.c where mpconfigboard.h names
// MOY_NET_GPIO_ROUTE: its board.toml `gpio` lease row, MOY_LEASE_GPIO_PINS):
// the allowlist and its count; a write (0, or an error);
// a read (0 or 1, or -1).
int moy_gpio_pins(const uint8_t **pins);
int moy_gpio_drive(int pin, int level);
int moy_gpio_sense(int pin);
// The pin's next touch configures it afresh (its lease is new: one dropped
// since left it safe).
void moy_gpio_reset(int pin);
// Every pin lease the page holds dropped (the webhost's stop).
void moy_gpio_release(void);
// One pin op of the page's, under the same allowlist and leases (each of
// /gpio's ops; the live socket's pins relay, moy_live_dev.c): `pin` driven to
// `level` where `out`, else read: 0 or the level read, else a MOY_GPIO_E*.
#define MOY_GPIO_EPIN (-1)              // not on the board's allowlist
#define MOY_GPIO_EBUSY (-2)             // another process holds it
#define MOY_GPIO_EIO (-3)               // not driven, or not read
int moy_gpio_op(int pin, int out, int level);

#define MOY_DNS_PORT 53
#define MOY_DNS_QUERY_MAX 512          // RFC 1035's UDP size; a real query is ~40 bytes
#define MOY_DNS_PER_POLL 8             // answered per poll before the form's turn

// The reply to one query datagram, answering every A question with `ip`
// (network order): its length in `out`, or 0 to drop it.
size_t moy_dns_reply(const uint8_t *q, size_t n, uint32_t ip, uint8_t *out,
                     size_t cap);
int moy_dns_start(uint32_t ip, uint16_t port);   // 0, or the bind's errno
uint16_t moy_dns_port(void);           // the bound port (0: an ephemeral one), 0 when off
int moy_dns_poll(void);                // the queries answered
void moy_dns_stop(void);

// UDP on the platform (moy_net_port.c): a non-blocking socket bound on every
// interface, or -errno; a datagram and its sender (MOY_UDP_ADDR bytes) or 0
// when none waits; a reply to a sender, 0 or -1.
#define MOY_UDP_ADDR 16
int moy_udp_listen(uint16_t port);
uint16_t moy_udp_port(int fd);
int moy_udp_recv(int fd, void *buf, size_t cap, uint8_t from[MOY_UDP_ADDR]);
int moy_udp_send(int fd, const void *buf, size_t n, const uint8_t to[MOY_UDP_ADDR]);

// -- the WiFi credential rules --------------------------------------------------

// Whether a connect uses the stored password: when the one given is empty and
// a stored one is not. The panel's known-network reconnect passes "" (it has
// no credential access), and associating with "" AND remembering it destroyed
// the saved password (the on-glass P4).
static inline int moy_wifi_use_stored(size_t password_n, size_t stored_n) {
    return password_n == 0 && stored_n != 0;
}

// Whether a connect's credentials are written to the store: when the radio
// ASSOCIATED, or when a non-blank password differs from the stored one
// (`stored` NULL when there is none). Never a blank one the radio did not
// verify: "" is both an open network and one the store could not tell us
// about, so remembering it unconditionally let one unreadable load rewrite
// wifi.json as a single empty-password entry. A non-blank password is kept
// even on failure: the connect's short poll giving up is the late association
// the updater's polled dial (moy_ota.poll_online) watches for.
static inline int moy_wifi_remember(int ok, const char *password,
                                    size_t password_n, const char *stored,
                                    size_t stored_n) {
    if (ok) {
        return 1;
    }
    if (password_n == 0) {
        return 0;
    }
    return stored == NULL || stored_n != password_n
           || memcmp(password, stored, password_n) != 0;
}

// -- the station's transmit power ----------------------------------------------

// The power a join asks the radio for, in esp_wifi_set_max_tx_power's quarter
// dBm. Full power is the first try; a board whose antenna is mismatched (the
// ESP32-C3 SuperMini's) garbles its own frames there and the access point
// never answers its authentication, so a join refused that way is retried a
// step lower, down to the floor and round again to full. The power that got
// an address is remembered per network (moy_wifi_txp_learn) and a later join
// starts there; a join that fails at a remembered lower power walks back up
// to full first, so a remembered power is never a trap.
//   The step below full is 11 dBm (2026-12-03): at 15 dBm the bench
// SuperMini got an address, but most of the ESP-NOW frames it relayed for its
// page never reached a console on its channel, which then never kept to the
// page's channel, and no match formed; at 11 dBm they all arrived.
#define MOY_WIFI_TXP_FULL 80u       // 20 dBm
#define MOY_WIFI_TXP_MID 44u        // 11 dBm
#define MOY_WIFI_TXP_FLOOR 34u      // 8.5 dBm

// THE BOARD'S CAP: the most a board's antenna is asked for, whatever step the
// walk is at, where its board names less than full (MOY_WIFI_TXP_CAP in its
// mpconfigboard.cmake). The ESP32-C3 SuperMini's falls off a cliff just above
// 11 dBm: from 12 its page's root (17 KB) slowed, by 13 several times over,
// and from 17 the board lost its network (2026-12-11, #320 has the numbers);
// so it asks 8.5 dBm, which serves the root as 11 does, a step clear of the
// edge.
#ifndef MOY_WIFI_TXP_CAP
#define MOY_WIFI_TXP_CAP MOY_WIFI_TXP_FULL
#endif

// A refusal a garbled handshake gives: the access point never answered the
// authentication (2) or the 4-way handshake ran out (15, 204, 205). A wrong
// password gives 15 and 204 too; the walk costs it a round of attempts and
// remembers nothing, since only an address is learned.
static inline int moy_wifi_txp_garbled(int reason) {
    return reason == 2 || reason == 15 || reason == 204 || reason == 205;
}

// A refusal a weak link gives: a garbled one, or a lost beacon (200) or a
// network the scan did not find (201).
static inline int moy_wifi_txp_weak(int reason) {
    return moy_wifi_txp_garbled(reason) || reason == 200 || reason == 201;
}

// The power a join starts at: the one remembered for the network, else full.
// A remembered power between the middle step and full is no step of this walk
// (one learned when the middle step was higher) and starts at the middle step.
static inline unsigned moy_wifi_txp_start(unsigned kept) {
    if (kept == 0u) {
        return MOY_WIFI_TXP_FULL;
    }
    return kept > MOY_WIFI_TXP_MID && kept < MOY_WIFI_TXP_FULL ? MOY_WIFI_TXP_MID : kept;
}

// The power the next attempt asks for, after one at `cur` was refused with
// `reason`. `first`: the attempt was the first at a power that was known to
// work (the remembered one, or the one that held the address just lost).
// `search`: this network has needed less than full power, or this join met a
// garbled refusal. Full power steps down only on a garbled refusal, or on any
// weak one while searching (a mismatched antenna at full power also loses
// the network's probe answers, 201): a board that never needed less stays at
// full, since a network out of reach at full is out of reach lower too. Below
// full, a weak refusal at a known power goes back to full, and any other
// steps down, the floor wrapping to full.
static inline unsigned moy_wifi_txp_next(int reason, unsigned cur, int first,
                                         int search) {
    if (cur >= MOY_WIFI_TXP_FULL) {
        int step = moy_wifi_txp_garbled(reason) || (search && moy_wifi_txp_weak(reason));
        return step ? MOY_WIFI_TXP_MID : MOY_WIFI_TXP_FULL;
    }
    if (!moy_wifi_txp_weak(reason)) {
        return cur;
    }
    if (first || cur <= MOY_WIFI_TXP_FLOOR) {
        return MOY_WIFI_TXP_FULL;
    }
    return cur > MOY_WIFI_TXP_MID ? MOY_WIFI_TXP_MID : MOY_WIFI_TXP_FLOOR;
}

// The powers remembered per network, most recent first, kept as one NVS blob
// (moy_wifi.c). A network that works at full power has no slot.
#define MOY_WIFI_TXP_SLOTS 4

typedef struct {
    char ssid[33];
    uint8_t txp;
} moy_wifi_txp_slot_t;

static inline unsigned moy_wifi_txp_recall(const moy_wifi_txp_slot_t *t,
                                           const char *ssid) {
    for (int i = 0; i < MOY_WIFI_TXP_SLOTS; i++) {
        if (t[i].txp != 0u && strncmp(t[i].ssid, ssid, sizeof(t[i].ssid)) == 0) {
            return t[i].txp;
        }
    }
    return 0u;
}

// Remember that `ssid` got an address at `txp`: its slot moves to the front,
// or leaves the table at full power. 1 when the table changed.
static inline int moy_wifi_txp_learn(moy_wifi_txp_slot_t *t, const char *ssid,
                                     unsigned txp) {
    size_t n = strlen(ssid);
    if (n == 0u || n >= sizeof(t[0].ssid)) {
        return 0;
    }
    int at = MOY_WIFI_TXP_SLOTS - 1;
    for (int i = 0; i < MOY_WIFI_TXP_SLOTS; i++) {
        if (t[i].txp != 0u && strcmp(t[i].ssid, ssid) == 0) {
            at = i;
            break;
        }
    }
    int had = t[at].txp != 0u && strcmp(t[at].ssid, ssid) == 0;
    if (txp >= MOY_WIFI_TXP_FULL) {
        if (!had) {
            return 0;
        }
        for (int i = at; i + 1 < MOY_WIFI_TXP_SLOTS; i++) {
            t[i] = t[i + 1];
        }
        memset(&t[MOY_WIFI_TXP_SLOTS - 1], 0, sizeof(t[0]));
        return 1;
    }
    if (had && at == 0 && t[0].txp == txp) {
        return 0;
    }
    for (int i = at; i > 0; i--) {
        t[i] = t[i - 1];
    }
    memset(&t[0], 0, sizeof(t[0]));
    memcpy(t[0].ssid, ssid, n);
    t[0].txp = (uint8_t)txp;
    return 1;
}

// -- the WiFi driver (a board that defines MOY_NET_WIFI) -------------------------

#if defined(MOY_ON_BOARD) && __has_include("py/mpconfig.h")
#include "py/mpconfig.h"            // the board's MOY_NET_WIFI (mpconfigboard.h)
#endif

typedef struct {
    uint8_t driver;         // initialised: on an S3 until the station's stop
    uint8_t on;             // started: the radio is up
    uint8_t connected;      // associated and holding an address
    uint8_t reason;         // the last disconnect's reason, 0 after an address
    uint32_t ip;            // network order, 0 when none
    char ssid[33];          // the network last asked for
} moy_wifi_state_t;

typedef struct {
    char ssid[33];
    int8_t rssi;
    uint8_t auth;           // 0 open
} moy_wifi_ap_t;

#define MOY_WIFI_SCAN_MAX 24

// THE JOIN. An address counts only when the station is on the network that was
// asked for, with the password it was asked with: a companion radio (a P4's
// C6) joins the last network it was given by itself at its start, and answers
// a connect asked meanwhile as if it were that one's. So an ask that differs
// from the last one starts `fresh`, and an association made before it says
// nothing; one that repeats it may be answered by the join under way.
// moy_wifi.c keeps one of these under its latch and feeds it the driver's
// events.
typedef struct {
    volatile uint8_t want;  // a connect is asked for: retry on loss
    char asked[33];
    char on[33];            // the network associated with, "" none that counts
} moy_wifi_join_t;

static inline void moy_wifi_join_ask(moy_wifi_join_t *j, const char *ssid, int fresh) {
    size_t n = strlen(ssid);
    n = n < sizeof j->asked ? n : sizeof j->asked - 1u;
    memcpy(j->asked, ssid, n);
    j->asked[n] = '\0';
    if (fresh) {
        j->on[0] = '\0';
    }
    j->want = 1;
}

// Whether the network the station is on is the one asked for.
static inline int moy_wifi_join_right(const moy_wifi_join_t *j) {
    return j->want && j->asked[0] != '\0' && strcmp(j->asked, j->on) == 0;
}

// The station associated with a network: 0 when it is to be left.
static inline int moy_wifi_join_on(moy_wifi_join_t *j, const uint8_t *ssid, size_t n) {
    n = n < sizeof j->on ? n : sizeof j->on - 1u;
    memcpy(j->on, ssid, n);
    j->on[n] = '\0';
    return moy_wifi_join_right(j);
}

static inline void moy_wifi_join_lost(moy_wifi_join_t *j) {
    j->on[0] = '\0';
}

// The pause before the next attempt, `since` ms after the ask (or the loss of
// an address), `n` pauses made past the eager time: 0.5 s while a person
// waits for the join, then doubling to 8 s. A Guition P4's C6 misses a network
// at -62 dBm in about a third of its scans, up to four in a row, and each
// doubling cost a try of the 30 s a request waits (moy_ota.py's DIAL_MS).
#define MOY_WIFI_EAGER_MS 30000u
#define MOY_WIFI_PAUSE_MS 500u

static inline uint32_t moy_wifi_pause(uint32_t since, unsigned n) {
    if (since < MOY_WIFI_EAGER_MS) {
        return MOY_WIFI_PAUSE_MS;
    }
    return MOY_WIFI_PAUSE_MS << (n < 4u ? n : 4u);
}

// WHICH ACCESS POINT. A home with a repeater has several under one name, and
// the driver left alone joins the first it finds, which may be the weak one.
// So an attempt sweeps every channel and takes the strongest; that is ~2 s
// more, so an attempt goes straight to the last one instead
// (moy_wifi_near_t, `ap`) where the choice is still good or not free:
//   - an ask for the network joined under MOY_WIFI_SWEPT_MS after a sweep (a
//     console's radio goes down between two requests)
//   - the one attempt after a sweep whose pick was found and refused, which
//     is not looked for again over every channel; the next one sweeps
//   - every attempt while the ESP-NOW link is up: a match stands on the
//     station's channel, and another access point's would end it
// A loss sweeps: the last one may be what went.
#define MOY_WIFI_SWEPT_MS 600000u
#define MOY_WIFI_NO_AP 201              // WIFI_REASON_NO_AP_FOUND
#define MOY_WIFI_LEFT 8                 // WIFI_REASON_ASSOC_LEAVE: the station's own disconnect

typedef struct {
    uint8_t ap[6];          // the last one joined, or found and refused
    uint8_t ch;             // its channel, 0 where the refusal does not say
    uint8_t known : 1;      // `ap` is one
    uint8_t quick : 1;      // the next attempt may go straight to it
    uint8_t swept : 1;      // the attempt under way sweeps
    uint32_t at;            // the last joining sweep's moy_net_ms()
} moy_wifi_near_t;

// An ask at `now`; `same` when it is for the network last asked for.
static inline void moy_wifi_near_ask(moy_wifi_near_t *n, int same, uint32_t now) {
    n->known = n->known && same;
    n->quick = n->known && n->ch != 0 && now - n->at < MOY_WIFI_SWEPT_MS;
}

// The attempt reached no address: `ap` is not gone straight to again.
static inline void moy_wifi_near_stalled(moy_wifi_near_t *n) {
    n->quick = 0;
}

// Whether the next attempt sweeps, else goes to `ap`; `match`: the link is up.
static inline int moy_wifi_near_sweeps(moy_wifi_near_t *n, int match) {
    n->swept = !(n->known && (n->quick || match));
    return n->swept;
}

static inline void moy_wifi_near_joined(moy_wifi_near_t *n, const uint8_t *ap, uint8_t ch,
                                        uint32_t now) {
    memcpy(n->ap, ap, sizeof n->ap);
    n->ch = ch;
    n->known = 1;
    if (n->swept) {
        n->at = now;
    }
}

// A disconnect from the network asked for: `was` joined (a loss), else the
// attempt's end, with its reason and the access point it names. The station's
// own leave, which a connect's disconnect sends after the connect, says
// nothing of either.
static inline void moy_wifi_near_lost(moy_wifi_near_t *n, int was, int why, const uint8_t *ap) {
    static const uint8_t none[6];
    if (why == MOY_WIFI_LEFT) {
        return;
    }
    int refused = !was && n->swept && why != MOY_WIFI_NO_AP && memcmp(ap, none, 6) != 0;
    n->quick = refused != 0;
    if (refused) {
        if (memcmp(n->ap, ap, 6) != 0) {
            memcpy(n->ap, ap, 6);
            n->ch = 0;
        }
        n->known = 1;
    }
}

// WHAT THE LOG SAYS OF THE STATION: a loss, that it is still away after 5 min
// and then at twice the time, hourly past an hour (a night without the access
// point costs the log's ring a dozen lines), and its return. Never a network's
// name: the log is what a person copies into a report. `said` is when the
// last line was, ms after the loss.
#define MOY_WIFI_SAY_MS 300000u
#define MOY_WIFI_SAY_MOST_MS 3600000u

static inline int moy_wifi_say_due(uint32_t since, uint32_t said) {
    uint32_t next = said < MOY_WIFI_SAY_MS ? MOY_WIFI_SAY_MS - said
                    : said < MOY_WIFI_SAY_MOST_MS ? said : MOY_WIFI_SAY_MOST_MS;
    return since - said >= next;
}

// The line of a loss (`since` 0) or of an absence, into `out`: the driver's
// reason (wifi_err_reason_t) and the signal last read while it was joined,
// left out where none was (0).
static inline int moy_wifi_lost_line(char *out, size_t cap, uint32_t since, int why, int rssi) {
    int n = since == 0
        ? snprintf(out, cap, "Wi-Fi lost, reason %d", why)
        : snprintf(out, cap, "Wi-Fi away for %u min, reason %d", (unsigned)(since / 60000u), why);
    if (rssi != 0 && n > 0 && (size_t)n < cap) {
        n += snprintf(out + n, cap - (size_t)n, ", last signal %d dBm", rssi);
    }
    return n;
}

// THE BOOK. The station's power follows the lease table's radio rows
// (moy_lease.h's THE RADIO), the one record of who holds it: the table calls
// moy_wifi_book with its mask after every change, under its lock, from
// whichever task made it (the VM's Spine.wifi_hold, a compiled
// program's http handle, the media service). The mask's first holder powers
// a station that is down on (moy_wifi_on), and the book is the station's one
// start: the VM's view of it (modmoy_net's wifi_on) starts only a station
// that is down, since on a P4 a second start crosses the join asked right
// after it. The last out powers it off unless something keeps it up with no
// row: the board's own station (MOY_NET_WIFI_OWN, the Zero's, which serves
// and offers its setup access point), the ESP-NOW link riding it, or the
// webhost serving on it until the next VM takes its "web" row back. A
// station something else raised with no row goes down at the book's next
// change that leaves it empty, a release of a tag nobody held included. A holder of the tags a C worker waits on the link for ("http",
// "media", and "sh", the shell's commands, which work with no VM) also asks for the kept network (moy_wifi_connect_kept) when
// nothing is asked yet; the console's tags dial from Python's store
// (device_wifi.autoconnect_wifi), and "link" never dials (a network would
// move ESP-NOW's channel). The kernel's kstop mark ("kstop", moy_kernel.c)
// is a record that powers nothing.
// moy_wifi_off is otherwise called only where nothing holds the book: a VM's
// start resting a station nobody holds, and the Zero, whose station is its
// own. A connect is asked once and kept (the driver re-associates on a loss)
// until a disconnect or the radio goes down; its result is the state, polled.
void moy_wifi_book(uint32_t mask);
// A start THE SRAM BUDGET refused (moy_play.h) waits while the book has a
// holder: the kernel's frame (moy_wifi_frame) asks again each second and,
// once there is room, starts the station and dials the kept network. A driver
// whose end waited for the fetch worker is ended there too.
// moy_wifi_waits says one is waiting, so a join's own time does not run out
// meanwhile (moy_wc_poll).
int moy_wifi_waits(void);
void moy_wifi_frame(void);
// The station's lasting blocks, made at the boot with the radio off (moy_wifi.c).
int moy_wifi_reserve(void);
int moy_wifi_on(void);
void moy_wifi_off(void);
int moy_wifi_connect(const char *ssid, const char *password);
void moy_wifi_disconnect(void);
void moy_wifi_state(moy_wifi_state_t *out);
// The network that last gave an address, kept by the driver across boots (no
// VM or store needed): connect to it (ESP_ERR_NOT_FOUND when none is kept), or
// forget it when it is `ssid`. A console that finds none kept hands over the
// one its store joined last (device_wifi.keep_saved), at the boot.
int moy_wifi_connect_kept(void);
int moy_wifi_kept(void);
void moy_wifi_keep(const char *ssid, const char *password);
void moy_wifi_forget_kept(const char *ssid);
// The provisioning access point beside the station (open; its address in
// `*ip`; an empty `ssid` ends it and keeps the station), its MAC, and the mDNS name the board answers to (an empty name
// ends the responder and gives back its task): 0 or an ESP error.
int moy_wifi_ap(const char *ssid, uint32_t *ip);
int moy_wifi_ap_mac(uint8_t mac[6]);
int moy_wifi_mdns(const char *host);
// The scan, polled: the first call asks for one and answers MOY_WIFI_SCANNING
// until the driver's SCAN_DONE (or MOY_WIFI_SCAN_MS) ends it, then the count
// found into `out`. None found is an answer only of a scan that ran to its
// end: MOY_WIFI_SCAN_OFF is a radio that is down, MOY_WIFI_SCAN_BUSY one that
// refused the scan for all of MOY_WIFI_SCAN_MS or ended each one unfinished
// (its own joins held it), MOY_WIFI_SCAN_LOST records that could not be read.
// moy_wifi_scan waits for that answer on the caller's task.
#define MOY_WIFI_SCANNING (-2)
#define MOY_WIFI_SCAN_OFF (-1)
#define MOY_WIFI_SCAN_BUSY (-3)
#define MOY_WIFI_SCAN_LOST (-4)
// What a scan that ended with `n` records answers: `cut` is SCAN_DONE's
// status saying it was ended unfinished.
static inline int moy_wifi_scan_count(int n, int cut) {
    return n == 0 && cut ? MOY_WIFI_SCAN_BUSY : n;
}
// The errno a scan's answer raises (ENETDOWN, EBUSY, EIO), 0 for a count.
static inline int moy_wifi_scan_errno(int n) {
    return n >= 0 ? 0 : n == MOY_WIFI_SCAN_OFF ? 100 : n == MOY_WIFI_SCAN_BUSY ? 16 : 5;
}
#define MOY_WIFI_SCAN_MS 15000u
int moy_wifi_scan_poll(moy_wifi_ap_t *out, int max);
int moy_wifi_scan(moy_wifi_ap_t *out, int max);
int moy_wifi_mac(uint8_t mac[6]);
// The station's power-save mode (wifi_ps_type_t), -1 before the driver. It is
// none from the station's start (moy_wifi_on) and modem sleep while the idle
// ladder rests it: moy_wifi_rest, which the kernel's loop alone calls, as its
// panel goes dark and wakes (native/moy_kernel/moy_loop.c), and keeps it awake
// for a computer signed in over SSH. No feature sets it.
int moy_wifi_ps(void);
void moy_wifi_rest(bool rest);
// Whether a join this boot asked the radio for less than full power (the
// station's transmit power, above): an antenna that garbles its own frames at
// full power, whose ESP-NOW the link then sends at the radio's 1 Mbps
// (moy_link_rate).
bool moy_wifi_txp_lowered(void);

#endif // MOY_NET_H
