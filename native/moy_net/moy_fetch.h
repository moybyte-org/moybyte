// moy_fetch: the `http` device API's driver (docs/os_2026-11/hardware.md
// section 1). An app's GET, or its request of another method, is a slot the VM opens and a worker serves off the
// VM's thread through the kernel's client (moy_ota.h, its MOY_HTTPC_WORKER
// slot), so a slow server never holds a frame. Each finished request posts a
// NET record on the ring source "http" (moy_input.h): `a` the request's
// handle, `id` its state, `b` its HTTP status, or the negative errno.
//
// An `https` request verifies the server's certificate (moy_ota.h); a build
// that cannot verify one refuses it, a redirect's hop too, with
// -MOY_HTTPC_ETLS (moy_fetch_tls).
// The worker is a task on a board, started by the first request and ended
// MOY_FETCH_IDLE_MS after the last, so an idle board holds no stack for it;
// the host serves a queued request when moy_fetch_run is called (the Python
// face calls it), the same code.
//
// A request belongs to its owner (a pid): moy_fetch_sweep(owner) closes every
// one it left, and a request the worker is serving is closed when it ends.
// Opening, closing and sweeping hold the lease table's lock, so the face on
// the VM's task and a compiled program's handle on its own (moy_fetch_dev.c)
// share the slots; a request is read by its one holder.

#ifndef MOY_FETCH_H
#define MOY_FETCH_H

#include <stddef.h>
#include <stdint.h>

#define MOY_FETCH_SLOTS 4
// How long a request's radio rests in the book after it (moy_lease.h's THE
// REST), which the worker outlives: board.toml [net] radio_rest_ms, 0 none.
#ifndef MOY_NET_RADIO_REST_MS
#define MOY_NET_RADIO_REST_MS 0u
#endif
#define MOY_FETCH_IDLE_MS (MOY_NET_RADIO_REST_MS > 10000u ? MOY_NET_RADIO_REST_MS : 10000u)
#define MOY_FETCH_URL_MAX 512
#define MOY_FETCH_CAP_MAX (256u * 1024u)
#define MOY_FETCH_HEAD_MAX 2048u        // a request's header lines
#define MOY_FETCH_BODY_MAX (64u * 1024u)
#define MOY_FETCH_AGENT "moybyte-app"

enum {
    MOY_FETCH_FREE = 0,
    MOY_FETCH_QUEUED,
    MOY_FETCH_RUNNING,
    MOY_FETCH_DONE,                     // a response: its status and body
    MOY_FETCH_FAILED,                   // no response, or not all of its body: the errno
    MOY_FETCH_STREAM,                   // a stream's head is in: its status, its body coming
    MOY_FETCH_FILLING,                  // a request whose headers or body are still being put
};

// -errno codes, Linux's numbers on every tier.
#define MOY_FETCH_EBADF 9
#define MOY_FETCH_ENOMEM 12
#define MOY_FETCH_EACCES 13
#define MOY_FETCH_EINVAL 22
#define MOY_FETCH_ENOSPC 28

// A GET of `url` for `owner`, its body kept up to `cap` bytes: 0 and the
// handle, or -errno (EINVAL for a URL that does not parse or a cap past
// MOY_FETCH_CAP_MAX, MOY_HTTPC_ETLS for https where moy_fetch_tls is 0,
// ENOSPC with every slot taken).
int moy_fetch_open(uint32_t owner, const char *url, uint32_t cap, uint32_t *h);
// A GET whose body streams through a window of `window` bytes (at most
// MOY_FETCH_CAP_MAX) however long it is: STREAM once its head is in, DONE once
// its body has all come, taken as it comes with moy_fetch_take. The worker
// fills the window and waits while it is full; a server that sends nothing for
// MOY_HTTPC_IO_MS with room in it, and has not ended, has it FAILED with
// ETIMEDOUT, and one that ends short of what it promised (moy_httpc_read) with
// EIO; what its window holds may still be taken. As moy_fetch_open's errors.
int moy_fetch_stream(uint32_t owner, const char *url, uint32_t window, uint32_t *h);
// The same stream from byte `start` of the body on (moy_httpc_open_from): a
// server that honours it answers 206 and sends the rest, one that does not
// 200 and the whole body. How a download that broke off goes on. `secret` as
// moy_fetch_request's; a stream that carries one follows no redirect.
int moy_fetch_stream_from(uint32_t owner, const char *url, uint32_t window, uint32_t start,
                          const char *secret, uint32_t *h);
// A request of `method` (GET, POST, PUT, PATCH or DELETE) for `owner`: 0 and
// the handle, or as moy_fetch_open's errors, EINVAL too for another method,
// more than MOY_FETCH_HEAD_MAX of headers or MOY_FETCH_BODY_MAX of body. It is
// sent once its `head_n` bytes of header lines and then its `body_n` of body
// are put (at once where both are 0). The reply is kept whole, whatever its
// status, or the request FAILED: ENOSPC for one past `cap`, never a part of it.
//
// The headers are lines `Name: value`, a newline between two. The client's own
// (Host, Connection, Content-Length, Transfer-Encoding, User-Agent) are
// refused, and so is a control character anywhere, so no value starts a line.
// A redirect is the reply, its 3xx: a header never goes to another address.
//
// `secret` names one of the owner's app (moy_vault.h; "" or "-": none), whose
// line is sent beside the headers: -EACCES where the app keeps none of that
// name for the address `url` goes to.
int moy_fetch_request(uint32_t owner, const char *url, const char *method, uint32_t head_n,
                      uint32_t body_n, uint32_t cap, const char *secret, uint32_t *h);
// The line of `owner`'s app's secret `name` for `url` (http or https) into a
// block of MOY_VAULT_LINE_MAX + 3 bytes, the caller's to wipe and free: 0, or
// -errno (EACCES for none kept for that address). `lent` moy_vault_line's.
// moy_sock.h's caller too.
int moy_fetch_secret(uint32_t owner, const char *name, const char *url, char **line, uint32_t *lent);
// 1 for `n` bytes of header lines a request takes, else 0.
int moy_fetch_head_ok(const char *p, uint32_t n);
// What request `h`, still FILLING, sends and is answered is wiped where it lay
// before its memory is given back.
void moy_fetch_private(uint32_t h);
// The next `n` bytes of what a FILLING request sends: 0, or -errno (EINVAL for
// more than it asked for, and for headers it refuses, told with their last
// byte; EBADF for a handle that is not filling).
int moy_fetch_put(uint32_t h, const void *data, uint32_t n);
// Up to `n` of a stream's bytes, the window's oldest, taken: their count (0:
// none in now, or, once DONE, none left), or -EBADF.
int moy_fetch_take(uint32_t h, void *buf, uint32_t n);
// 1 where an https request verifies, 0 where it is refused.
int moy_fetch_tls(void);
// The request's state, its HTTP status (0 until DONE; a stream's from STREAM)
// and body length (a stream's: the bytes in its window now), or the errno of
// a FAILED one: the state, or -EBADF for a stale handle.
int moy_fetch_state(uint32_t h, int *status, uint32_t *n, int *err);
// Up to `n` body bytes from offset `off`: their count, or -EBADF.
int moy_fetch_read(uint32_t h, uint32_t off, void *buf, uint32_t n);
// The request ended: its body freed, its handle stale. One the worker is
// serving is ended when the worker returns.
int moy_fetch_close(uint32_t h);
// Every request `owner` holds closed: how many.
uint32_t moy_fetch_sweep(uint32_t owner);
// How many requests are open, `owner`'s (0: everyone's).
uint32_t moy_fetch_count(uint32_t owner);
// The "http" ring source's handle once a request opened it, else 0.
uint32_t moy_fetch_source(void);
// Serve every queued request now (the host's worker; a board's task does it).
void moy_fetch_run(void);
// `fn(arg)` called once on the worker, between two requests, for a kernel
// caller whose connect must not hold the VM (moy_ota.c's GOING ON): 0, or
// -MOY_FETCH_EAGAIN while the one before it has not begun, -ENOMEM with no
// worker to be had.
#define MOY_FETCH_EAGAIN 11
int moy_fetch_job(void (*fn)(void *), void *arg);
// Whether this image has the worker (a board with the API, or the host).
int moy_fetch_present(void);
// Every slot freed and the source forgotten (a test).
void moy_fetch_reset(void);
// 1 while the worker's task lives: it may hold a connection, a request's in
// flight (one closed while it is served is served to its end) or one kept
// in THE POOL until the worker ends (moy_ota.h), whose receive buffers are
// the radio driver's; 0 where there is no task (the host).
int moy_fetch_worker_live(void);

#endif // MOY_FETCH_H
