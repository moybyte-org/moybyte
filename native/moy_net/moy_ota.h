// moy_ota: the updater and the streaming HTTP(S) client under it
// (docs/history/kernel_survival_2026-10.md section 6.3).
//
// One body on every tier. The pure half -- a URL, a response head, SHA-256,
// the manifest's RSA signature, its canonical text and the policy -- reads
// untrusted bytes and touches no socket; fuzz_net.c runs it under the
// sanitizers. Above it, the client and the updater's state machine call the
// platform (moy_net_port.c): a TCP connection, TLS on a board, and the
// inactive app slot. The companion radio's sink (the P4s' C6) is
// native/p4/moy_c6's, reached through weak symbols, so an image without it
// refuses that sink.
//
// Get Carts and the updater fetch through the same client. All of its state
// and buffers are the kernel's (moy_net_alloc): a VM holds a handle, an index
// and a generation (native/moy_kernel/moy_kernel.h), and the VM's
// stop closes what it left open (moy_net_vm_stop).
//
// TLS verifies the server's certificate against the image's CA bundle
// (esp_crt_bundle), on every request but the updater's, which asks for none
// (MOY_HTTPC_SIGNED): what decides an install is the manifest's signature
// under a key baked into the image (OTA_PUBLIC_KEYS, tools/ota_sign.py) and the
// image's sha256, which that signature covers. A build without the bundle
// refuses every other https request (moy_conn_verifies). What Get Carts
// installs is checked against its index's sha256 besides.

#ifndef MOY_OTA_H
#define MOY_OTA_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_sha256.h"

// -- the pure half -------------------------------------------------------------------

#define MOY_URL_HOST_MAX 128

// An http:// or https:// URL: 0 and its parts (the path is a span of `url`,
// "/" when it has none), or -1. A port is decimal, 1..65535.
int moy_url_parse(const char *url, int *tls, char *host, size_t host_cap,
                  uint16_t *port, const char **path);


#define MOY_OTA_KEY_BYTES 256       // RSA-2048
#define MOY_OTA_EXPONENT 65537u

typedef struct {
    uint8_t n[MOY_OTA_KEY_BYTES];   // the modulus, big-endian
} moy_ota_key_t;

// The keys this image trusts (moy_ota.c, mirrored by device/moy_ota.py's
// OTA_PUBLIC_KEYS) for what installs and for what an index says: the count, and
// each by index. A bench image trusts one more, for compiled modules alone
// (tools/bench_keys.py): moy_ota_admit_module's and moy_ota_signed_tail's NULL
// takes it in, and nothing here names it.
int moy_ota_keys(void);
const moy_ota_key_t *moy_ota_key(int i);

// A modulus from its hex (`n` digits): 0, or -1 for one that is not a usable
// RSA-2048 modulus (not hex, wider than 2048 bits, even, or under 2^2040).
int moy_ota_key_hex(const char *hex, size_t n, moy_ota_key_t *out);

// Whether `sig_hex` is an RSA-2048/SHA-256 PKCS#1 v1.5 signature of the `n`
// bytes at `payload` under one of `keys` (`nkeys` of them; NULL: the baked
// ones). The whole decrypted block is compared, never parsed.
int moy_ota_verify(const void *payload, size_t n, const char *sig_hex,
                   size_t sig_n, const moy_ota_key_t *keys, int nkeys);
// The same over the SHA-256 `digest` of the payload, which its reader hashed
// as it streamed by (a carts index, runtime/carts/cart_index.py's EntryRead).
int moy_ota_verify_digest(const uint8_t digest[32], const char *sig_hex, size_t sig_n,
                          const moy_ota_key_t *keys, int nkeys);

// A compiled module's ADMISSION, every tier's: an AOT module
// (native/moy_wasm/moy_wasm_key.h) and a native one (native/moy_elf/moy_elf.h)
// alike. The FILE is the module, its signature, the signature's length in 4
// little-endian bytes, then MOY_OTA_MODULE_MAGIC; the signature covers
// "<scheme>\n<chip>\n<module length>\n<sha256 hex>" under `keys` (`nkeys`
// of them; NULL: the baked ones and a bench image's). A signature that is
// present must verify, whatever the consent. A file with no trailer is admitted only when
// `consented`: the cart's install consent grants `full_access`, the prompt's
// "Full access to the console" (runtime/shell/app_perms.py's
// admits_unsigned), since an unsigned module runs at the kernel's trust.
// NULL when the module may load, else the refusal: MOY_OTA_MODULE_UNSIGNED,
// "malformed signature" or "bad signature".
// *module_len is the module's length without any trailer.
// `moy_ota_signed_tail` is the cheap half: whether the last `n` bytes of a
// module file, `tail` (MOY_OTA_TAIL of them), end in a trailer one of `keys`
// made. It reads no module, so it vouches for none: the trailer may be
// another file's, or the module changed under it, and the admission at the
// load is what says. The console picks a cart's tier by it
// (runtime/shell/app_perms.py's `signed_native`).
#define MOY_OTA_MODULE_MAGIC "moybyte-sig1"
#define MOY_OTA_TAIL (MOY_OTA_KEY_BYTES + 4 + sizeof(MOY_OTA_MODULE_MAGIC) - 1)
int moy_ota_signed_tail(const uint8_t *tail, size_t n, const moy_ota_key_t *keys, int nkeys);
#define MOY_OTA_MODULE_UNSIGNED "unsigned module"
const char *moy_ota_admit_module(const uint8_t *file, size_t len, const char *scheme,
                                 const char *chip, int consented, const moy_ota_key_t *keys,
                                 int nkeys, size_t *module_len);

// The bytes a manifest's signature covers ("moybyte-ota-v2\n<board>\n
// <channel>\n<version>\n<size>\n<sha256 lowercased>"), the c6 block's
// (`c6_sig2`: "moybyte-c6-v2\n<board>\n<version>\n<size>\n<sha256>\n<hosted>",
// the ESP-Hosted version included because it decides whether an installer
// keeps its network) and the installer block's (`installer_sig`:
// "moybyte-installer-v1\n<board>\n<speaks>\n<size>\n<sha256>"), from the
// manifest's JSON object, as tools/ota_sign.py's canonical, canonical_c6 and
// canonical_installer write them: the length the whole needs, at most `cap`
// written. A field that is absent, null or false reads as its empty value; a
// number field reads as Python's int() of it. (A manifest also carries the c6
// block's `c6_sig` over the first five lines as "moybyte-c6-v1", for the
// images that read only that.)
size_t moy_ota_canonical(const char *obj, size_t n, char *out, size_t cap);
size_t moy_ota_canonical_c6(const char *obj, size_t n, char *out, size_t cap);
size_t moy_ota_canonical_installer(const char *obj, size_t n, char *out, size_t cap);

enum {
    MOY_OTA_OK = 0,
    MOY_OTA_ABSENT = 1,         // the channel has nothing for this board (404, 410)
    MOY_OTA_CABLE = 2,          // the image installs by cable, the store kept: no OTA slot
    MOY_OTA_FRESH = 3,          // the image installs by cable onto a fresh store: another layout
    MOY_OTA_ERR = -1,           // the reason is moy_ota_error()
};

// THE LAYOUT: what an image needs of the flash that an OTA cannot carry: its
// partition table, and a store with a code area (native/moy_store/code_area.md),
// which only a new store has. Its id is the first 8 bytes of the SHA-256 over
// the table's entries (the 32-byte rows that open with ESP_PARTITION_MAGIC, up
// to the first that does not) and then, for an area, MOY_OTA_AREA_ROW, as 16
// lowercase hex: tools/ota_layout.py's layout_of, which the build stamps into
// ota_build.json (an area where board.toml declares `code_floor_kib` or the
// table a `code` row) and the
// publisher into the manifest (`layout`, unsigned: it can only refuse an
// install).
#define MOY_OTA_LAYOUT_HEX 16
#define MOY_OTA_TABLE_ROW 32
#define MOY_OTA_TABLE_MAX 0xC00
#define MOY_OTA_AREA_ROW "moybyte code area"     // zero-padded to a row
// The id of `n` bytes of a table, with a code area or without, into `out`:
// 0, or -1 for no entry.
int moy_ota_layout_of(const uint8_t *table, size_t n, int area,
                      char out[MOY_OTA_LAYOUT_HEX + 1]);
// The running table's id, with the area where the store has one: 0, or -1
// where the board cannot read its table (absence: nothing is compared).
int moy_ota_layout(char out[MOY_OTA_LAYOUT_HEX + 1]);
// What a judged manifest needs of this board: OK (it installs over the air),
// FRESH (its `layout` is not `running`: a cable install, and the store
// starts fresh), or CABLE (the board has no OTA slot: a cable install that
// keeps the store). A manifest with no `layout`, or a NULL `running`,
// compares nothing.
int moy_ota_needs(const char *text, size_t n, const char *running, int has_slot);

// A fetched manifest judged: the board first (a manifest naming another
// board is refused), then the signature (one present must verify; one absent
// is refused when `require_sig`). OK, or ERR with the reason.
int moy_ota_judge(const char *text, size_t n, const char *board,
                  int require_sig, const moy_ota_key_t *keys, int nkeys,
                  char *why, size_t why_cap);

// The c6 block's signature, by the same policy: OK, or ERR with the reason.
int moy_ota_judge_c6(const char *text, size_t n, int require_sig,
                     const moy_ota_key_t *keys, int nkeys, char *why,
                     size_t why_cap);
// The installer block's signature, by the same policy: OK, or ERR.
int moy_ota_judge_installer(const char *text, size_t n, int require_sig,
                            const moy_ota_key_t *keys, int nkeys, char *why,
                            size_t why_cap);

// -- the client ---------------------------------------------------------------------

#define MOY_HTTPC_HOPS 4            // redirects followed
// A handle's head buffer starts at MOY_HTTPC_HEAD_FIRST and doubles, up to
// MOY_HTTPC_HEAD_MAX, only while a request or a head needs more: a redirect's
// hop gives the room back. A board with no PSRAM pays its internal RAM for
// it beside the handshake's 16 KB record buffer.
#define MOY_HTTPC_HEAD_FIRST 2048
#define MOY_HTTPC_HEAD_MAX 16384    // GitHub's redirect head measured 5147 bytes
#define MOY_HTTPC_IO_MS 15000       // a connect, or a read that has no byte this long
// The VM's two clients, one the http device API's worker holds
// (MOY_HTTPC_WORKER, native/moy_net/moy_fetch.h) and the media service's two,
// its list's and an announcement's (MOY_HTTPC_MEDIA, native/moy_media/moy_media.h),
// which the VM's stop leaves.
#define MOY_HTTPC_SLOTS 5
#define MOY_HTTPC_SIGNED 0x01       // the payload is signed: TLS checks no certificate
#define MOY_HTTPC_WORKER 0x02       // the worker's slot: a program's request, which reaches nothing of the console's own (EACCES)
#define MOY_HTTPC_MEDIA 0x04        // the media service's two slots, and the same
#define MOY_HTTPC_ICY 0x08          // ask for ICY metadata (Icy-MetaData: 1)
#define MOY_HTTPC_ETLS 93           // https this build cannot verify: EPROTONOSUPPORT
#define MOY_HTTPC_ECERT 129         // a certificate that does not verify: EKEYREJECTED
#define MOY_HTTPC_EAGAIN 11         // moy_httpc_read_wait: nothing came in time
#define MOY_HTTPC_ETIMEDOUT 116     // lwIP's number: nothing for MOY_HTTPC_IO_MS

// GET `url` with redirects followed: a handle (> 0), or -errno (EINVAL for a
// URL that does not parse, EIO for a head that never ends). `*status` and
// `*clen` are the final response's; its body is the handle's to read.
int moy_httpc_open(const char *url, const char *agent, int *status,
                   uint32_t *clen);
// Up to `n` body bytes: their count, 0 at the end, -errno on a failure or a
// handle that is not open. A body that stops short of its Content-Length, or
// of its last chunk, is -EIO and never an end (a MOY_HTTPC_MEDIA one's chunks
// are not followed); one with neither ends with its connection.
int moy_httpc_read(int h, void *buf, size_t n);
// The same, waiting at most `ms` for a first byte: -MOY_HTTPC_EAGAIN when
// none came, so a task that reads a stream can be told to stop between waits.
int moy_httpc_read_wait(int h, void *buf, size_t n, uint32_t ms);
// The same, one look: -MOY_HTTPC_EAGAIN for nothing there now.
int moy_httpc_read_now(int h, void *buf, size_t n);
// The final response's header `name` (lower case; the head's in any case)
// into `out`, trimmed and NUL-ended: its length (cut to cap - 1), or -1 when
// the head has none.
int moy_httpc_header(int h, const char *name, char *out, size_t cap);
// Its ETag, a weak one's mark left off (a cache may weaken it): "" for none, or
// one too long to compare whole.
#define MOY_HTTPC_ETAG 72
void moy_httpc_etag(int h, char out[MOY_HTTPC_ETAG]);
// Whether a 206 is the bytes from `from` to the end of a file of `file` bytes
// (`Content-Range: bytes <from>-<last>/<file>`).
int moy_httpc_rest_of(int h, uint32_t from, uint32_t file);
void moy_httpc_close(int h);
// The bytes handle `h`'s head buffer holds (0 for a handle that is not open).
size_t moy_httpc_head_room(int h);
// The same asking for the `n` bytes from `start` (a Range header on every hop):
// a server that honours it answers 206 with those bytes, one that does not 200
// with the whole file.
int moy_httpc_open_range(const char *url, const char *agent, uint32_t start, uint32_t n,
                         int *status, uint32_t *clen);
// The same with MOY_HTTPC_* `flags`; the client table made by moy_httpc_init
// (0, or -ENOMEM), which a thread other than the VM's calls before its first
// open.
int moy_httpc_open_ex(const char *url, const char *agent, uint32_t flags, int *status,
                      uint32_t *clen);
// moy_httpc_open_ex asking for the body from byte `start` on (a Range header
// on every hop when `start` is past 0): a server that honours it answers 206
// with the rest, one that does not 200 with the whole file.
int moy_httpc_open_from(const char *url, const char *agent, uint32_t flags, uint32_t start,
                        int *status, uint32_t *clen);
// moy_httpc_open_from with `more` header lines, each ended by CRLF, on the one
// request (NULL: none): with them a redirect is the answer, as
// moy_httpc_request's is.
int moy_httpc_open_with(const char *url, const char *agent, uint32_t flags, uint32_t start,
                        const char *more, int *status, uint32_t *clen);
int moy_httpc_init(void);
// The body whole, up to `cap` bytes, into a kernel buffer the caller frees
// with moy_net_free: 0, or -errno, moy_httpc_read's EIO for a body cut short;
// `*status` the final response's.
int moy_httpc_get(const char *url, const char *agent, size_t cap, int *status,
                  char **body, size_t *n);
int moy_httpc_get_ex(const char *url, const char *agent, uint32_t flags, size_t cap,
                     int *status, char **body, size_t *n);

// A request of any method, sent once: `head` is header lines, each ended by
// CRLF, which the client puts after its own (Host, User-Agent, Connection,
// and Content-Length for a body or a method other than GET), and `more` more of
// them (NULL: none). The response's body
// whole into `*body` (NUL-ended, the caller frees it with moy_net_free),
// whatever its status: 0, or -errno, ENOSPC for one past `cap` bytes and EIO
// for one that ends short of its length or is transfer-coded, never a part.
//
// A redirect is the response, never followed, so what `head` holds goes to
// the server `url` names and to no other. A GET may ride a kept connection
// (THE POOL) and be made again on a fresh one as any GET is; every other
// method opens a connection of its own, so none is ever sent twice.
typedef struct {
    const char *method;
    const char *head;
    size_t head_n;
    const char *more;               // NUL-ended
    const char *body;
    size_t body_n;
    int wipe;                       // the client's own copies of what comes back are wiped
} moy_httpc_req_t;
#define MOY_HTTPC_ENOSPC 28         // a reply past the caller's cap
int moy_httpc_request(const char *url, const char *agent, uint32_t flags,
                      const moy_httpc_req_t *q, size_t cap, int *status, char **body,
                      size_t *n);

// THE POOL. A request asks the server to keep its connection open
// (HTTP/1.0 with `Connection: keep-alive`). When the response agrees and gives
// its length (moy_http_resp_t's `keep`), the body reads to that length and
// ends there, and a connection whose body was read to its end is kept, idle,
// for the next request to the same host and port in the same MOY_CONN_* mode:
// a verified request never rides a connection the updater opened unchecked,
// and a kept one was verified when it was made. A redirect's hop is such a
// request (its body, at most MOY_HTTPC_HOP_BODY, read and dropped first), so
// GitHub's release asset pays each of its two handshakes once per burst, not
// once per file. At most MOY_HTTPC_POOL are kept (a board fact, board.toml
// [net] http_pool; 0 keeps none and asks for none), the oldest closed for a
// newer one, each closed after MOY_HTTPC_IDLE_MS idle, and all closed when
// the radio's last lease goes (moy_wifi_book) and when the fetch worker ends.
// A kept connection the server closed meanwhile is found so before it is used
// (moy_conn_alive) and closed; a request whose kept connection fails before
// its response's first byte is made again, once, on a fresh one.
#ifndef MOY_HTTPC_POOL
#define MOY_HTTPC_POOL 2
#endif
#define MOY_HTTPC_IDLE_MS 5000u
#define MOY_HTTPC_HOP_BODY 4096u
// The idle ones closed (the timer's, moy_net_reap_after); every one closed;
// how many are kept.
void moy_httpc_pool_reap(void);
void moy_httpc_pool_flush(void);
uint32_t moy_httpc_pool_count(void);

// The platform's connection (moy_net_port.c): 0 and a connection, or -errno.
// `tls` is MOY_CONN_PLAIN, MOY_CONN_TLS (the certificate verified: its chain
// to a root of the bundle, the host's name, its dates; -MOY_HTTPC_ECERT when
// it does not) or MOY_CONN_TLS_SIGNED (no certificate checked). A board speaks
// TLS; the host, the unix port and the browser refuse it with EPROTONOSUPPORT.
#define MOY_CONN_PLAIN 0
#define MOY_CONN_TLS 1
#define MOY_CONN_TLS_SIGNED 2
int moy_conn_open(const char *host, uint16_t port, int tls, void **conn);
// From here on this task's connects, handshakes and reads end with ETIMEDOUT
// once `*unwanted` is not 0; NULL: they wait their own time. A name's lookup
// is one call of the system's and is not cut short.
void moy_conn_until(const volatile int *unwanted);
// 1 where MOY_CONN_TLS verifies (the build carries a CA bundle), else 0.
int moy_conn_verifies(void);
// >0 bytes, 0 at the end, -errno (ETIMEDOUT after MOY_HTTPC_IO_MS of nothing).
int moy_conn_read(void *conn, void *p, size_t n);
// The same, waiting at most `ms` for a first byte: -MOY_HTTPC_EAGAIN when none came.
int moy_conn_read_wait(void *conn, void *p, size_t n, uint32_t ms);
// What is there now, one attempt: -MOY_HTTPC_EAGAIN for none, a TLS record
// begun and not whole among it.
int moy_conn_read_now(void *conn, void *p, size_t n);
int moy_conn_write(void *conn, const void *p, size_t n);
// THE WAKE: a socket another task's moy_wake_give ends a
// moy_conn_wait by, which waits at most `ms` for bytes on `conn` (NULL: for
// the wake alone) and takes the wakes given. -errno where there is no socket.
int moy_wake_open(void);
void moy_wake_give(int wake);
void moy_wake_close(int wake);
void moy_conn_wait(void *conn, int wake, uint32_t ms);
// A socket that is open already, as a plain connection: 0 and it is the
// connection's, or -errno and it is closed.
int moy_conn_from(int fd, void **conn);
uint32_t moy_conn_here(void *conn);     // our end's IPv4 address as the network orders it, 0 for none
bool moy_conn_mine(void *conn);         // whether its other end is this console too
void moy_conn_close(void *conn);
// 1 when a kept connection may carry a request: the network's gate is open and
// nothing waits to be read on it (a server's close, or bytes no request asked for).
int moy_conn_alive(void *conn);
// moy_httpc_pool_reap called once, `ms` from now, on a timer's task; a call
// while one is armed moves it. A no-op where the image has no timer task (the
// host, the browser), whose pool is reaped as it is next used.
void moy_net_reap_after(uint32_t ms);
int moy_net_reap_ready(void);      // its timer made, 1 (a board's)

// -- the updater ----------------------------------------------------------------------

#define MOY_OTA_MANIFEST_MAX 8192
#define MOY_OTA_ERR_MAX 48
#define MOY_OTA_C6_CHUNK 1500       // the hosted slave OTA's example size; 4096 fails EIO

enum {
    MOY_OTA_SINK_SLOT = 1,          // the inactive app slot
    MOY_OTA_SINK_C6 = 2,            // the companion radio's slave OTA
    MOY_OTA_SINK_FILE = 3,          // a file on a mounted volume (moy_ota_dl_file)
    MOY_OTA_SINK_INSTALLER = 4,     // the installer's factory partition (moy_ota_dl_installer)
};

enum {
    MOY_OTA_IDLE = 0,
    MOY_OTA_FETCHING = 1,           // a download streams
    MOY_OTA_VERIFIED = 2,           // the bytes are in the sink, size and sha256 checked
    MOY_OTA_WRITING = 3,            // the caller feeds the slot (a copied image)
    MOY_OTA_FAILED = 4,
};

typedef struct {
    uint8_t phase;
    uint8_t sink;
    uint32_t dl_done, dl_total;     // bytes the download has taken, and its size
    uint32_t done, total;           // bytes in the sink, and the image's size
    char err[MOY_OTA_ERR_MAX];      // the last failure, "" when none
    uint8_t slow;                   // the download waits for its connection, or opens it again
} moy_ota_state_t;

void moy_ota_state(moy_ota_state_t *out);
int moy_ota_busy(void);                 // an update under way: neither idle nor failed
const char *moy_ota_error(void);
// The client table (moy_httpc_init) and the updater's state, each kept once
// made, made now: the station's first start calls it, so neither is made at
// a session's first fetch or update check, where that session's work left
// the heap.
void moy_ota_reserve(void);

// The baked manifest url of `channel` for `board`, the release a console
// updates from when nothing names another (device/moy_ota.py's
// default_manifest_url): "unstable" is firmware-beta, any other
// firmware-latest. The kernel's recovery floor and the installer read it.
#define MOY_OTA_RELEASES "https://os.moybyte.com/releases/"
void moy_ota_release_url(char *out, size_t cap, const char *channel, const char *board);

// Fetch and judge a manifest (moy_ota_judge) under the trusted keys, then
// what it needs of this board (moy_ota_needs): OK, CABLE or FRESH and its text
// (a kernel buffer, freed with moy_net_free), ABSENT, or ERR. CABLE and FRESH
// are no failure: the caller still decides whether the image is an offer,
// and says that it installs by cable instead of installing it.
int moy_ota_check(const char *url, const char *board, int require_sig,
                  char **text, size_t *n);
// The keys moy_ota_check trusts: `n` of `keys` (copied), or the baked ones
// when `keys` is NULL (the default). The host's tests sign with their own.
void moy_ota_trust(const moy_ota_key_t *keys, int n);

// GOING ON. A download whose connection fails, ends early or brings nothing
// for MOY_HTTPC_IO_MS is opened again from its next byte (a Range), into the
// same sink and the same running sha256, so the digest and the image's own
// check stay the last word on every byte. The server's answer decides: 206
// from that byte of a file of the same length goes on; 200 is the whole file,
// read past what is already here; another length, another ETag or any other
// refusal ends the download. It goes on only where the size is known and
// something can tell the parts are one file's: a sha256, or an ETag on both.
//   A try follows the loss at once, the next after 1, 2, 4 and so on up to
// MOY_OTA_WAIT_MS, and a new byte starts that over. MOY_OTA_QUIET_MS without one
// ends the download, and so do MOY_OTA_WHOLE answers of 200 without one. The
// try's connect is the fetch worker's (moy_fetch_job), and a step never waits
// for the network longer than MOY_OTA_STEP_MS, so the caller's loop turns
// meanwhile and a cancel is taken at once.
//   While the station itself is down (THE NETWORK'S GATE) no try is made: the
// driver joins again, and the first try follows the address at once. The
// radio is the caller's to hold for the download's whole life (moy_lease.h,
// THE RADIO): the update screen's "update", the recovery floor's "sh"; a
// Zero's station is its own.
#define MOY_OTA_WAIT_MS 16000u
#define MOY_OTA_QUIET_MS 120000u
#define MOY_OTA_SLOW_MS 4000u       // nothing for this long, and the state says `slow`
#define MOY_OTA_STEP_MS 100u
#define MOY_OTA_WHOLE 4

// Open the image's stream and the sink. 0, or -1 with the reason. A size of 0
// takes the response's Content-Length; a sha256 of "" checks none.
int moy_ota_dl_begin(const char *url, uint32_t size, const char *sha_hex,
                     int sink);
// Up to `max` bytes stream -> sink: 1 while more remains (the sink may have
// taken none yet: GOING ON), 0 at the end, -1 on a failure (the sink is
// dropped: nothing can activate it).
int moy_ota_dl_step(uint32_t max);
// The tail written and the size and sha256 checked: 0 (VERIFIED), or -1.
int moy_ota_dl_finish(void);
// Drop a download or a write in progress; the sink is left unbootable.
void moy_ota_cancel(void);

// The slot fed by the caller (a copied image): begin, the bytes in order,
// then close, which verifies the image as the slot sink's finish does.
int moy_ota_slot_begin(uint32_t size);
int moy_ota_slot_write(const void *p, size_t n);
int moy_ota_slot_close(void);

// Make a VERIFIED slot the next boot's: 0 and its label ("ota_1"), or -1.
int moy_ota_activate(char *label, size_t cap);
// moy_ota_dl_begin into the file at `path` (MOY_OTA_SINK_FILE, a volume the
// store has mounted): written as it streams, removed if the download fails or
// is cancelled, kept once it is VERIFIED.
int moy_ota_dl_file(const char *url, uint32_t size, const char *sha_hex, const char *path);
// moy_ota_dl_begin into the installer's partition (MOY_OTA_SINK_INSTALLER,
// THE INSTALLER'S UPDATE below), the image to say `speaks` as its version.
int moy_ota_dl_installer(const char *url, uint32_t size, const char *sha_hex,
                         const char *speaks);
// Hand a VERIFIED C6 image to the radio and restart it: 0, or -1.
int moy_ota_c6_commit(void);

// The platform's slot (moy_net_port.c). open: the inactive slot for an image
// of `size` bytes (0: unknown), its capacity in `*cap`; write: the next bytes;
// close: the image checked whole; boot: it made the next boot's; abort: it
// dropped. Each 0, or -errno (EFBIG for an image past the slot).
int moy_slot_open(uint32_t size, uint32_t *cap);
int moy_slot_write(const void *p, size_t n);
int moy_slot_close(void);
int moy_slot_boot(char *label, size_t cap);
void moy_slot_abort(void);
// Whether the board has an inactive slot to write; and `n` bytes of the
// running partition table from its `at`th: 0, or -errno (-ENOENT where the
// board cannot read it).
int moy_slot_exists(void);
int moy_table_read(uint32_t at, void *p, size_t n);

// THE INSTALLER (native/moy_installer, #385). A board with one app slot keeps
// the installer in its factory partition, and an update goes through it:
// the OS stages the image and its manifest on the card (MOY_OTA_SINK_FILE,
// MOY_INSTALLER_CARD_BIN and _JSON), or, with no card, hands the installer
// the manifest it fetched and judged (`manifest`), which the installer
// fetches and writes itself where it speaks the network. speaks: what the
// installed installer reads (MOY_INSTALLER_*), 0 where the board has none,
// and over ESP-Hosted (a P4's C6) the major version of the host it carries,
// MOY_INSTALLER_HOSTED(speaks): a C6 image of another major leaves that
// installer without a network (device/moy_ota_c6.py refuses one).
// boot: the installer checked whole and made the next boot's, the request
// written first (NULL: none, and any older one forgotten); 0, or -errno.
// forget: the request dropped, which the OS does once it runs, so a request
// one boot did not finish is never taken up by a later one.
#define MOY_INSTALLER_CARD 1
#define MOY_INSTALLER_NET 2
#define MOY_INSTALLER_HOSTED(speaks) (((speaks) >> 8) & 0xff)
#define MOY_INSTALLER_NVS "moy_inst"
#define MOY_INSTALLER_WANT "want"
#define MOY_INSTALLER_GIVEN "given"         // the installer's: what the image's more boots cost
#define MOY_INSTALLER_RESTORED "restored"   // the installer's: the previous image it wrote back last
// The installer's note beside its count of the boots an image that never
// confirmed itself was given (u8): 1, the card has the image it would write
// back; 0, it has none. The recovery floor reads it (moy_recovery.h, GOING
// BACK); an installer from before the note leaves none.
#define MOY_INSTALLER_BACK "back"
#define MOY_INSTALLER_CARD_BIN "update/new.bin"
#define MOY_INSTALLER_CARD_JSON "update/new.json"
#define MOY_INSTALLER_OLD_JSON "update/old.json"
#define MOY_INSTALLER_SPEAKS_MAX 32  // esp_app_desc_t's version
int moy_installer_speaks(void);
// What an installer whose version string is `version` reads: the same bits.
int moy_installer_speaks_of(const char *version);
// Whether an image's bytes are an installer's whose version string is
// `speaks`: 0, -EINVAL for no installer, -EBADMSG for another version.
int moy_installer_says(const uint8_t *image, size_t n, const char *speaks);
int moy_installer_boot(const char *manifest, size_t n);
void moy_installer_forget(void);

// THE INSTALLER'S UPDATE (#385 decision 3): the OS writes the factory
// partition while it runs from ota_0. A manifest's `installer` block
// ({"speaks", "size", "sha256", "url"}, under `installer_sig`) names the
// board's installer; the updater writes it before the update it rides with
// where the partition does not hold it (moy_installer_current), and before a
// C6 image whose ESP-Hosted major only the new installer speaks
// (device/moy_ota_c6.py). The write has nothing beneath it -- the bootloader
// falls back to this partition alone. So the image is held whole in PSRAM
// (moy_inst_hold) and its digest, its header and its version string checked
// before the partition is touched: a download that breaks, is refused or is
// cancelled leaves the installer that was there. Only where the memory does
// not hold it is it written as it streams. The write's order keeps a cut or a
// bad image from ever looking like an installer: the first sector (the
// image's header and its version string) is erased at open and written last,
// after the size and SHA-256 checked; then the partition is
// esp_image_verify'd and its version string compared with `speaks`, and
// either failing erases the first sector again.
//   A partition with no first sector speaks nothing (moy_installer_speaks 0),
// so the OS never restarts into it. The next check mends it: a manifest whose
// `installer` block judges and fits the partition is offered over the air, and
// its installer is written before anything else; one with none is a cable
// install.
//   room: the partition's size, 0 where the board has none (a second slot).
// open: 0 and the partition's size, -ENODEV where the board has none (a
// second slot); write: the next bytes; close: the order's end, 0 or -errno;
// abort: a write dropped (its first sector stays erased).
uint32_t moy_inst_room(void);
void *moy_inst_hold(size_t n);       // PSRAM for an image, or NULL
int moy_inst_open(uint32_t size, uint32_t *cap);
int moy_inst_write(const void *p, size_t n);
int moy_inst_close(const char *speaks);
void moy_inst_abort(void);
// 1 when the partition's first `size` bytes hash to `sha_hex`, else 0.
int moy_installer_current(uint32_t size, const char *sha_hex);
// Whether the board's store has a code area (moy_code.h's moy_code_exists): 1
// or 0, and 0 where the image has no store.
int moy_store_area(void);

// The companion radio's sink and its version, where the image has one
// (native/p4/moy_c6): 0, or an ESP error.
int moy_c6_ota_begin(void);
int moy_c6_ota_write(const void *p, size_t n);
int moy_c6_ota_end(void);
int moy_c6_ota_activate(void);
int moy_c6_version(void);     // -1 when it says nothing

// The VM stopped: close the client's connections and drop an update that was
// streaming (the kernel's teardown calls it).
void moy_net_vm_stop(void);

#endif // MOY_OTA_H
