// moy_fetch: the `http` device API's driver (moy_fetch.h).

#include "moy_cold.h"
#include "moy_tasks.h"

#include "moy_platform.h"

#include "moy_fetch.h"
#include "moy_lease.h"

#include <stdio.h>
#include <errno.h>
#include <string.h>

#include "moy_net.h"
#include "moy_ota.h"
#include "moy_proof.h"
#include "moy_vault.h"

#if defined(__has_include)
#if __has_include("moy_input.h")
#define FETCH_EVENTS 1
#include "moy_input.h"
#endif
#endif

#if defined(MOY_ON_BOARD) && defined(MOY_API_HTTP)
#define FETCH_TASK 1
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/task.h"
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;
#define LOCK() portENTER_CRITICAL(&s_mux)
#define UNLOCK() portEXIT_CRITICAL(&s_mux)
static TaskHandle_t s_task;
#else
#define LOCK()
#define UNLOCK()
#endif

typedef struct {
    uint32_t owner;
    uint16_t gen;
    uint8_t state;
    uint8_t closing;                // closed while the worker serves it
    uint32_t cap;
    int status;
    int err;
    char *url;                      // MOY_FETCH_URL_MAX, kernel memory
    char *body;                     // a stream's: its window, a ring
    uint32_t n;
    uint8_t stream;
    int hc;                         // a stream's connection while its body comes, else 0
    uint32_t wn, rn;                // a stream's bytes in, bytes taken
    uint32_t moved;                 // moy_net_ms of its last ones, or of its window being full
    uint32_t from;                  // a stream's first byte asked for
    char method[8];                 // a request's (moy_fetch_request), "" for a GET or a stream
    char *send;                     // its headers, their lines ended as sent, then its body
    uint32_t head_n, body_n, put_n; // as asked for; how much of both is in
    uint32_t lines_n;               // the headers' bytes as sent
    uint8_t wipe;                   // moy_fetch_private
    char *secret;                   // its secret's line (moy_vault.h), MOY_VAULT_LINE_MAX + 3
} slot_t;

static slot_t *s_slot;                  // MOY_FETCH_SLOTS, kernel memory at the first open
static uint32_t s_src;
static struct {
    void (*fn)(void *);                 // moy_fetch_job's, NULL once it began
    void *arg;
} s_job;

static uint32_t handle_of(int i) {
    return (uint32_t)s_slot[i].gen << 8 | (uint32_t)(i + 1);
}

static slot_t *slot_at(uint32_t h) {
    int i = (int)(h & 0xffu) - 1;
    if (s_slot == NULL || i < 0 || i >= MOY_FETCH_SLOTS || s_slot[i].state == MOY_FETCH_FREE
        || s_slot[i].gen != (uint16_t)(h >> 8)) {
        return NULL;
    }
    return &s_slot[i];
}

static void slot_free(slot_t *s) {
    if (s->hc > 0) {
        moy_httpc_close(s->hc);
    }
    s->hc = 0;
    s->stream = 0;
    s->wn = s->rn = 0;
    moy_net_free(s->url);
    if (s->wipe && s->body != NULL) {
        memset(s->body, 0, s->n);
    }
    moy_net_free(s->body);
    if (s->send != NULL) {              // the headers may hold a credential
        memset(s->send, 0, 2u * s->head_n + 2u + (s->wipe ? s->body_n : 0u));
        moy_net_free(s->send);
    }
    s->wipe = 0;
    if (s->secret != NULL) {
        memset(s->secret, 0, MOY_VAULT_LINE_MAX + 3u);
        moy_net_free(s->secret);
    }
    s->send = s->secret = NULL;
    s->method[0] = '\0';
    s->url = NULL;
    s->body = NULL;
    s->n = 0;
    s->closing = 0;
    s->gen = (uint16_t)((s->gen + 1u) & 0xffffu);
    s->state = MOY_FETCH_FREE;
}

// The holder told its records wait (moy_evq.h): weak, for an image without it.
#include "moy_evq.h"
#pragma weak moy_evq_tell
#pragma weak moy_evq_app

static void post(uint32_t h, uint8_t state, int status) {
    if (moy_evq_tell != NULL) {
        moy_evq_tell(s_slot[(h & 0xffu) - 1u].owner, "http");
    }
    #ifdef FETCH_EVENTS
    moy_input_t *t = moy_input_kernel();
    if (t != NULL && s_src != 0) {
        moy_input_post(t, s_src, MOY_EV_NET, (uint16_t)h, state, (uint32_t)status);
    }
    #else
    (void)h;
    (void)state;
    (void)status;
    #endif
}

static void open_source(void) {
    #ifdef FETCH_EVENTS
    moy_input_t *t = moy_input_kernel();
    char was[8];
    if (s_src != 0 && (t == NULL || moy_input_source_name(t, s_src, was, sizeof(was)) != MOY_INPUT_OK
                       || strcmp(was, "http") != 0)) {
        s_src = 0;                      // the table it was opened on is gone
    }
    if (s_src == 0) {
        uint32_t src;
        if (t != NULL && moy_input_ring_open(t, "http", MOY_EV_FIFO, 16, &src) == MOY_INPUT_OK) {
            s_src = src;
        }
    }
    #endif
}

#ifdef FETCH_TASK
#pragma weak moy_net_dialing

// The station the console asked for, waited for here rather than on the VM:
// a request made while it associates resolves its host once it has an address.
static void await_link(slot_t *s) {
    uint32_t t0 = moy_net_ms();
    while (moy_net_dialing != NULL && moy_net_dialing() && !s->closing
           && moy_net_ms() - t0 < MOY_NET_DIAL_MS) {
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}
#endif

// -- a stream (moy_fetch_stream) --------------------------------------------------
//
// Its head is read as a request's is; then its body comes into the window, a
// ring the worker fills and moy_fetch_take empties, a read at a time: the
// worker waits while the window is full, so a download of any size holds no
// more than its window. One stream at a time keeps the worker (a request
// queued behind it waits).

static void stream_end(int i, int state, int err) {
    slot_t *s = &s_slot[i];
    moy_httpc_close(s->hc);
    LOCK();
    s->hc = 0;
    s->err = err;
    s->state = (uint8_t)state;
    UNLOCK();
    post(handle_of(i), (uint8_t)state, state == MOY_FETCH_DONE ? s->status : -err);
}

static void stream_head(int i) {
    slot_t *s = &s_slot[i];
    int status = 0;
    uint32_t clen = 0;                  // the window takes the body whatever it says
    int hc = moy_httpc_open_with(s->url, MOY_FETCH_AGENT, MOY_HTTPC_WORKER, s->from, s->secret,
                                 &status, &clen);
    if (s->closing) {
        s->hc = hc > 0 ? hc : 0;
        slot_free(s);                   // closed while its head came
        return;
    }
    LOCK();
    if (hc > 0) {
        s->hc = hc;
        s->status = status;
        s->moved = moy_net_ms();
        s->state = MOY_FETCH_STREAM;
        UNLOCK();
        return;
    }
    s->err = -hc;
    s->state = MOY_FETCH_FAILED;
    UNLOCK();
    post(handle_of(i), MOY_FETCH_FAILED, hc);
}

// What came of the stream's body into its window: 1 when bytes came.
static int stream_pump(int i) {
    slot_t *s = &s_slot[i];
    LOCK();
    uint32_t used = s->wn - s->rn;
    UNLOCK();
    uint32_t room = s->cap - used;
    if (room == 0) {
        s->moved = moy_net_ms();        // its reader's turn, not the server's
        return 0;
    }
    uint32_t at = s->wn % s->cap;
    uint32_t k = s->cap - at < room ? s->cap - at : room;
    int r = moy_httpc_read_wait(s->hc, s->body + at, k, 20);
    if (r == -MOY_HTTPC_EAGAIN) {
        if (moy_net_ms() - s->moved >= MOY_HTTPC_IO_MS) {
            stream_end(i, MOY_FETCH_FAILED, ETIMEDOUT);
        }
        return 0;
    }
    s->moved = moy_net_ms();
    if (r <= 0) {
        stream_end(i, r == 0 ? MOY_FETCH_DONE : MOY_FETCH_FAILED, r == 0 ? 0 : -r);
        return 0;
    }
    LOCK();
    s->wn += (uint32_t)r;
    UNLOCK();
    return 1;
}

// One queued request served: the worker's, off the VM's thread on a board.
static void serve(int i) {
    slot_t *s = &s_slot[i];
    LOCK();
    if (s->state != MOY_FETCH_QUEUED) {
        UNLOCK();
        return;
    }
    s->state = MOY_FETCH_RUNNING;
    UNLOCK();
    #ifdef FETCH_TASK
    await_link(s);
    #endif
    if (s->stream) {
        stream_head(i);
        return;
    }
    int status = 0;
    char *body = NULL;
    size_t n = 0;
    int rc;
    if (s->method[0] != '\0') {
        moy_httpc_req_t q = { s->method, s->send, s->lines_n, s->secret, s->send + 2u * s->head_n + 2u,
                              s->body_n, s->wipe };
        rc = moy_httpc_request(s->url, MOY_FETCH_AGENT, MOY_HTTPC_WORKER, &q, s->cap, &status,
                               &body, &n);
    } else {
        rc = moy_httpc_get_ex(s->url, MOY_FETCH_AGENT, MOY_HTTPC_WORKER, s->cap, &status, &body,
                              &n);
    }
    uint32_t h = handle_of(i);
    LOCK();
    if (s->closing) {
        UNLOCK();
        s->body = body;
        s->n = body != NULL ? (uint32_t)n : 0;
        slot_free(s);
        return;
    }
    s->body = body;
    s->n = (uint32_t)n;
    s->status = rc == 0 ? status : 0;
    s->err = rc == 0 ? 0 : -rc;
    s->state = rc == 0 ? MOY_FETCH_DONE : MOY_FETCH_FAILED;
    UNLOCK();
    post(h, s->state, rc == 0 ? status : rc);
}

// Every queued request served, and each stream's body read on until its
// window is full or nothing more has come: 1 while a stream is open.
static int run_once(void) {
    int streams = 0;
    LOCK();
    void (*job)(void *) = s_job.fn;
    void *arg = s_job.arg;
    s_job.fn = NULL;
    UNLOCK();
    if (job != NULL) {
        job(arg);
    }
    for (int i = 0; s_slot != NULL && i < MOY_FETCH_SLOTS; i++) {
        serve(i);
        slot_t *s = &s_slot[i];
        if (s->state == MOY_FETCH_STREAM && s->hc > 0 && !s->closing) {
            for (int k = 0; k < 64 && stream_pump(i); k++) {
            }
        }
        if (s->stream && s->closing && (s->state == MOY_FETCH_STREAM
                                        || s->state == MOY_FETCH_DONE
                                        || s->state == MOY_FETCH_FAILED)) {
            slot_free(s);               // closed while its body came
            continue;
        }
        streams += s->state == MOY_FETCH_STREAM && s->hc > 0;
    }
    return streams;
}

void moy_fetch_run(void) {
    run_once();
}

#ifdef FETCH_TASK
// Whether no slot needs the worker (none queued, served or streaming, no job); when
// none does, the worker gives up its handle under the lock, so a request
// queued after this check finds no worker and starts one.
static int worker_ends(void) {
    LOCK();
    int busy = s_job.fn != NULL;
    for (int i = 0; s_slot != NULL && i < MOY_FETCH_SLOTS; i++) {
        uint8_t st = s_slot[i].state;
        busy |= st == MOY_FETCH_QUEUED || st == MOY_FETCH_RUNNING
                || (st == MOY_FETCH_STREAM && s_slot[i].hc > 0);
    }
    if (!busy) {
        s_task = NULL;
    }
    UNLOCK();
    return !busy;
}

// The worker serves while requests come and ends MOY_FETCH_IDLE_MS after the
// last, giving its stack back: an idle console holds no fetch task.
static void worker(void *arg) {
    (void)arg;
    for (;;) {
        if (ulTaskNotifyTake(pdTRUE, moy_ticks(MOY_FETCH_IDLE_MS)) == 0 && worker_ends()) {
            moy_httpc_pool_flush();     // moy_ota.h's THE POOL ends with the worker
            if (MOY_NET_RADIO_REST_MS > 0u) {
                moy_lease_wifi_rests(false);
            }
            moy_task_delete(MOY_TASK_FETCH, NULL);
        }
        while (run_once()) {
            // An open stream whose window is full reads nothing until its
            // reader takes some: a tick's wait, or a new request's notify.
            ulTaskNotifyTake(pdTRUE, moy_ticks(2));
        }
    }
}
#endif

// The worker woken for a request queued before this call, started first when
// there is none (worker_ends' lock orders the two).
static int start(void) {
    #ifdef FETCH_TASK
    LOCK();
    TaskHandle_t t = s_task;
    UNLOCK();
    if (t == NULL) {
        if (!moy_task_spawn(MOY_TASK_FETCH, worker, NULL, &t)) {
            return -MOY_FETCH_ENOMEM;
        }
        LOCK();
        s_task = t;
        UNLOCK();
        if (MOY_NET_RADIO_REST_MS > 0u) {
            moy_lease_wifi_rests(true);
        }
    }
    xTaskNotifyGive(t);
    #endif
    return 0;
}

int moy_fetch_job(void (*fn)(void *), void *arg) {
    #if defined(MOY_ON_BOARD) && !defined(FETCH_TASK)
    fn(arg);                            // an image with no worker: here
    return 0;
    #endif
    LOCK();
    int waits = s_job.fn != NULL;
    if (!waits) {
        s_job.fn = fn;
        s_job.arg = arg;
    }
    UNLOCK();
    if (waits) {
        return -MOY_FETCH_EAGAIN;
    }
    int rc = start();
    if (rc != 0) {
        // Taken back only while it is still here: a worker another task's
        // request started meanwhile may have it, and then it runs.
        LOCK();
        if (s_job.fn == fn && s_job.arg == arg) {
            s_job.fn = NULL;
        } else {
            rc = 0;
        }
        UNLOCK();
    }
    return rc;
}

int moy_fetch_present(void) {
    #if defined(MOY_ON_BOARD) && !defined(MOY_API_HTTP)
    return 0;
    #else
    return 1;
    #endif
}

int moy_fetch_tls(void) {
    return moy_conn_verifies();
}

// What a request sends: NULL for a GET; a stream's holds a secret alone.
typedef struct {
    const char *method;
    uint32_t head_n, body_n;
    char *secret;                   // the slot's once it is taken
} ask_t;

static int open_slot(uint32_t owner, const char *url, uint32_t cap, int stream, uint32_t from,
                     ask_t *q, uint32_t *h);
static int with_secret(uint32_t owner, const char *url, uint32_t cap, int stream, uint32_t from,
                       ask_t *q, const char *secret, uint32_t *h);

// The client's lock, the lease table's (moy_lease.h, weak: an image without
// the kernel's table has one client task): the face on the VM's task and a
// compiled program's handle on its own (moy_fetch_dev.c) take and give slots
// under it. The worker changes a slot's state under LOCK alone.
#pragma weak moy_lease_lock
#pragma weak moy_lease_unlock

static void client_lock(void) {
    if (moy_lease_lock != NULL) {
        moy_lease_lock();
    }
}

static void client_unlock(void) {
    if (moy_lease_unlock != NULL) {
        moy_lease_unlock();
    }
}

int moy_fetch_open(uint32_t owner, const char *url, uint32_t cap, uint32_t *h) {
    client_lock();
    int r = open_slot(owner, url, cap, 0, 0, NULL, h);
    client_unlock();
    return r;
}

int moy_fetch_stream(uint32_t owner, const char *url, uint32_t window, uint32_t *h) {
    return moy_fetch_stream_from(owner, url, window, 0, "", h);
}

int moy_fetch_stream_from(uint32_t owner, const char *url, uint32_t window, uint32_t start,
                          const char *secret, uint32_t *h) {
    ask_t q = { "", 0, 0, NULL };
    return with_secret(owner, url, window, 1, start, &q, secret, h);
}

// -- a request (moy_fetch_request) ------------------------------------------------

static const char *const METHODS[] = { "GET", "POST", "PUT", "PATCH", "DELETE" };
static const char *const OURS[] = { "host", "connection", "content-length", "transfer-encoding",
                                    "user-agent" };

static int is_ours(const char *p, size_t n) {
    for (size_t i = 0; i < sizeof(OURS) / sizeof(OURS[0]); i++) {
        size_t k = 0;
        while (k < n && OURS[i][k] == (p[k] >= 'A' && p[k] <= 'Z' ? p[k] + 32 : p[k])) {
            k++;
        }
        if (k == n && OURS[i][k] == '\0') {
            return 1;
        }
    }
    return 0;
}

// A header's name is a token (RFC 9110 5.6.2).
static int is_token(char c) {
    return (c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')
           || (c != '\0' && strchr("!#$%&'*+-.^_`|~", c) != NULL);
}

// The headers as the program wrote them, `n` bytes at `p`, checked and copied
// to `out` (room for 2 * n + 2) with each line ended by CRLF: how many bytes,
// or -1 for one that is refused. A NULL `out` only checks.
static int32_t lines(const char *p, uint32_t n, char *out) {
    uint32_t at = 0, k = 0;
    while (at < n) {
        const char *line = p + at;
        const char *e = memchr(line, '\n', n - at);
        size_t len = e != NULL ? (size_t)(e - line) : n - at;
        size_t name = 0;
        while (name < len && is_token(line[name])) {
            name++;
        }
        if (name == 0 || name == len || line[name] != ':' || is_ours(line, name)) {
            return -1;
        }
        for (size_t i = name + 1u; i < len; i++) {
            unsigned char c = (unsigned char)line[i];
            if ((c < ' ' && c != '\t') || c == 127) {
                return -1;
            }
        }
        if (out != NULL) {
            memcpy(out + k, line, len);
            memcpy(out + k + len, "\r\n", 2);
        }
        k += (uint32_t)len + 2u;
        at += (uint32_t)len + 1u;
    }
    return (int32_t)k;
}

int moy_fetch_head_ok(const char *p, uint32_t n) {
    return lines(p, n, NULL) >= 0;
}

int moy_fetch_secret(uint32_t owner, const char *name, const char *url, char **line, uint32_t *lent) {
#ifdef MOY_NO_VAULT
    (void)owner, (void)name, (void)url, (void)line, (void)lent;
    return -MOY_FETCH_EACCES;
#else
    const char *app = moy_evq_app != NULL ? moy_evq_app(owner) : NULL;
    if (app == NULL) {
        return -MOY_FETCH_EACCES;
    }
    char *b = moy_net_alloc(MOY_VAULT_LINE_MAX + 3u);
    if (b == NULL) {
        return -MOY_FETCH_ENOMEM;
    }
    if (moy_vault_line(app, name, url, moy_proof_ok(owner), b, lent) == 0) {
        moy_net_free(b);
        return -MOY_FETCH_EACCES;
    }
    *line = b;
    return 0;
#endif
}

static int with_secret(uint32_t owner, const char *url, uint32_t cap, int stream, uint32_t from,
                       ask_t *q, const char *secret, uint32_t *h) {
    if (secret[0] != '\0' && strcmp(secret, "-") != 0) {
        int rc = moy_fetch_secret(owner, secret, url, &q->secret, NULL);
        if (rc != 0) {
            return rc;
        }
    }
    client_lock();
    int r = open_slot(owner, url, cap, stream, from, q, h);
    client_unlock();
    if (q->secret != NULL) {            // no slot took it
        memset(q->secret, 0, MOY_VAULT_LINE_MAX + 3u);
        moy_net_free(q->secret);
    }
    return r;
}

int moy_fetch_request(uint32_t owner, const char *url, const char *method, uint32_t head_n,
                      uint32_t body_n, uint32_t cap, const char *secret, uint32_t *h) {
    size_t i = 0;
    while (i < sizeof(METHODS) / sizeof(METHODS[0]) && strcmp(METHODS[i], method) != 0) {
        i++;
    }
    if (i == sizeof(METHODS) / sizeof(METHODS[0]) || head_n > MOY_FETCH_HEAD_MAX
        || body_n > MOY_FETCH_BODY_MAX) {
        return -MOY_FETCH_EINVAL;
    }
    ask_t q = { METHODS[i], head_n, body_n, NULL };
    return with_secret(owner, url, cap, 0, 0, &q, secret, h);
}

// The headers stand at `send`'s second half while they come, so their lines
// are made in place: `send` is 2 * head_n + 2 bytes for them, then the body.
static int put_(uint32_t h, const void *data, uint32_t n) {
    slot_t *s = slot_at(h);
    if (s == NULL || s->closing || s->state != MOY_FETCH_FILLING) {
        return -MOY_FETCH_EBADF;
    }
    if (n > s->head_n + s->body_n - s->put_n) {
        return -MOY_FETCH_EINVAL;
    }
    char *raw = s->send + s->head_n + 2u;
    uint32_t was = s->put_n;
    memcpy(raw + was, data, n);
    s->put_n += n;
    if (was < s->head_n && s->put_n >= s->head_n) {
        int32_t k = lines(raw, s->head_n, s->send);
        if (k < 0) {
            return -MOY_FETCH_EINVAL;
        }
        s->lines_n = (uint32_t)k;
    }
    if (s->put_n < s->head_n + s->body_n) {
        return 0;
    }
    LOCK();
    s->state = MOY_FETCH_QUEUED;
    UNLOCK();
    return start();
}

void moy_fetch_private(uint32_t h) {
    client_lock();
    slot_t *s = slot_at(h);
    if (s != NULL && s->state == MOY_FETCH_FILLING) {
        s->wipe = 1;
    }
    client_unlock();
}

int moy_fetch_put(uint32_t h, const void *data, uint32_t n) {
    client_lock();
    int r = put_(h, data, n);
    client_unlock();
    return r;
}

static int open_slot(uint32_t owner, const char *url, uint32_t cap, int stream, uint32_t from,
                     ask_t *q, uint32_t *h) {
    int tls;
    char host[MOY_URL_HOST_MAX];
    uint16_t port;
    const char *path;
    if (!moy_fetch_present()) {
        return -MOY_FETCH_EINVAL;
    }
    size_t ul = 0;
    while ((unsigned char)url[ul] > ' ') {
        ul++;                       // a space would end the request line's path
    }
    if (url[ul] != '\0' || cap == 0 || cap > MOY_FETCH_CAP_MAX || ul >= MOY_FETCH_URL_MAX
        || moy_url_parse(url, &tls, host, sizeof(host), &port, &path) != 0) {
        return -MOY_FETCH_EINVAL;
    }
    if (tls && !moy_conn_verifies()) {
        return -MOY_HTTPC_ETLS;
    }
    if (moy_httpc_init() != 0) {
        return -MOY_FETCH_ENOMEM;
    }
    if (s_slot == NULL) {
        slot_t *t = moy_net_alloc(sizeof(slot_t) * MOY_FETCH_SLOTS);
        if (t == NULL) {
            return -MOY_FETCH_ENOMEM;
        }
        memset(t, 0, sizeof(slot_t) * MOY_FETCH_SLOTS);
        s_slot = t;
    }
    int i = 0;
    while (i < MOY_FETCH_SLOTS && s_slot[i].state != MOY_FETCH_FREE) {
        i++;
    }
    if (i == MOY_FETCH_SLOTS) {
        return -MOY_FETCH_ENOSPC;
    }
    slot_t *s = &s_slot[i];
    s->url = moy_net_alloc(ul + 1);
    if (s->url == NULL) {
        return -MOY_FETCH_ENOMEM;
    }
    memcpy(s->url, url, ul + 1);
    if (stream) {
        s->body = moy_net_alloc(cap);
        if (s->body == NULL) {
            moy_net_free(s->url);
            s->url = NULL;
            return -MOY_FETCH_ENOMEM;
        }
    }
    if (q != NULL && stream) {
        s->secret = q->secret;
        q->secret = NULL;
    } else if (q != NULL) {
        uint32_t k = 2u * q->head_n + 2u + q->body_n;
        s->send = moy_net_alloc(k);
        if (s->send == NULL) {
            moy_net_free(s->url);
            s->url = NULL;
            return -MOY_FETCH_ENOMEM;
        }
        strcpy(s->method, q->method);
        s->head_n = q->head_n;
        s->body_n = q->body_n;
        s->put_n = s->lines_n = 0;
        s->secret = q->secret;
        q->secret = NULL;
    }
    open_source();
    s->owner = owner;
    s->cap = cap;
    s->status = 0;
    s->err = 0;
    if (!stream) {
        s->body = NULL;
    }
    s->n = 0;
    s->closing = 0;
    s->stream = (uint8_t)stream;
    s->hc = 0;
    s->wn = s->rn = 0;
    s->from = from;
    int fill = q != NULL && q->head_n + q->body_n > 0;
    LOCK();
    s->state = fill ? MOY_FETCH_FILLING : MOY_FETCH_QUEUED;
    UNLOCK();
    *h = handle_of(i);
    if (fill) {
        return 0;
    }
    int rc = start();
    if (rc != 0) {
        slot_free(s);
        return rc;
    }
    return 0;
}

int moy_fetch_state(uint32_t h, int *status, uint32_t *n, int *err) {
    slot_t *s = slot_at(h);
    if (s == NULL || s->closing) {
        return -MOY_FETCH_EBADF;
    }
    LOCK();
    int st = s->state;
    *status = s->status;
    *n = s->stream ? s->wn - s->rn : st == MOY_FETCH_DONE ? s->n : 0;
    *err = s->err;
    UNLOCK();
    return st;
}

int moy_fetch_read(uint32_t h, uint32_t off, void *buf, uint32_t n) {
    slot_t *s = slot_at(h);
    if (s == NULL || s->closing || s->state != MOY_FETCH_DONE) {
        return -MOY_FETCH_EBADF;
    }
    if (off >= s->n) {
        return 0;
    }
    uint32_t k = s->n - off < n ? s->n - off : n;
    memcpy(buf, s->body + off, k);
    return (int)k;
}

int moy_fetch_take(uint32_t h, void *buf, uint32_t n) {
    slot_t *s = slot_at(h);
    if (s == NULL || s->closing || !s->stream) {
        return -MOY_FETCH_EBADF;
    }
    LOCK();
    uint32_t have = s->wn - s->rn;
    UNLOCK();
    uint32_t k = have < n ? have : n;
    uint32_t at = s->rn % s->cap;
    uint32_t first = s->cap - at < k ? s->cap - at : k;
    memcpy(buf, s->body + at, first);
    memcpy((char *)buf + first, s->body, k - first);
    LOCK();
    s->rn += k;
    UNLOCK();
    return (int)k;
}

static int close_(uint32_t h) {
    slot_t *s = slot_at(h);
    if (s == NULL || s->closing) {
        return -MOY_FETCH_EBADF;
    }
    LOCK();
    #ifdef FETCH_TASK
    int serving = s->state == MOY_FETCH_RUNNING || (s->state == MOY_FETCH_STREAM && s->hc > 0);
    #else
    int serving = s->state == MOY_FETCH_RUNNING;
    #endif
    if (serving) {
        s->closing = 1;
        UNLOCK();
        return 0;
    }
    UNLOCK();
    slot_free(s);
    return 0;
}

int moy_fetch_close(uint32_t h) {
    client_lock();
    int r = close_(h);
    client_unlock();
    return r;
}

uint32_t moy_fetch_sweep(uint32_t owner) {
    client_lock();
    uint32_t k = 0;
    for (int i = 0; s_slot != NULL && i < MOY_FETCH_SLOTS; i++) {
        if (s_slot[i].state != MOY_FETCH_FREE && !s_slot[i].closing && s_slot[i].owner == owner
            && close_(handle_of(i)) == 0) {
            k++;
        }
    }
    client_unlock();
    return k;
}

uint32_t moy_fetch_count(uint32_t owner) {
    uint32_t k = 0;
    for (int i = 0; s_slot != NULL && i < MOY_FETCH_SLOTS; i++) {
        if (s_slot[i].state != MOY_FETCH_FREE && !s_slot[i].closing
            && (owner == 0 || s_slot[i].owner == owner)) {
            k++;
        }
    }
    return k;
}

uint32_t moy_fetch_source(void) {
    return s_src;
}

int moy_fetch_worker_live(void) {
    #ifdef FETCH_TASK
    LOCK();
    int live = s_task != NULL;
    UNLOCK();
    return live;
    #else
    return 0;
    #endif
}

void moy_fetch_reset(void) {
    for (int i = 0; s_slot != NULL && i < MOY_FETCH_SLOTS; i++) {
        if (s_slot[i].state != MOY_FETCH_FREE) {
            slot_free(&s_slot[i]);
        }
    }
    #ifdef FETCH_EVENTS
    if (s_src != 0) {
        moy_input_ring_close(moy_input_kernel(), s_src);
    }
    #endif
    s_src = 0;
}
