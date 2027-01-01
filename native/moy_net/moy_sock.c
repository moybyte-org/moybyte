// moy_sock: a WebSocket an app holds open (moy_sock.h).

#include "moy_cold.h"
#include "moy_tasks.h"

#include "moy_platform.h"

#include "moy_sock.h"

#ifndef MOY_NO_SOCK

#include <stdio.h>
#include <string.h>

#include "moy_codec.h"
#include "moy_evq.h"
#include "moy_fetch.h"
#include "moy_lease.h"
#include "moy_net.h"
#include "moy_ota.h"
#include "moy_seal.h"
#include "moy_vault.h"
#include "moy_ws.h"

#pragma weak moy_evq_tell

#if defined(__has_include)
#if __has_include("moy_input.h")
#define SOCK_EVENTS 1
#include "moy_input.h"
#endif
#endif

#if defined(MOY_ON_BOARD)
#define SOCK_TASK 1
#endif

#define TAG "socket"
#define TAG_N 6u
#define RX 4096u                        // read at once, a handshake's answer whole
#define BYE 1000                        // our own close's code
#define BYE_MS 50u
#define BYE_WAIT_MS 2500u               // for the server's answer to it, one lost and sent again
#define BYE_LOOK_MS 100u                // and whether the link is still up

// A frame ready for the wire.
typedef struct frame {
    struct frame *next;
    uint32_t n, payload, room;
    uint8_t secret;                     // wiped when it goes
    uint8_t data[];
} frame_t;

typedef struct {
    uint32_t owner;
    uint8_t state, why, closing, pinged;
    uint8_t live;                       // its task runs: it alone frees the slot
    uint8_t let;                        // closed, and the radio's hold settled
    uint8_t bye;                        // closed by its app, its goodbye not answered yet
    uint8_t news;                       // it moved since moy_sock_news asked
    uint8_t signin;                     // OPEN here, and not signed in: OPENING to the app
    uint32_t cap;                       // the app's, from the sign-in on
    int number;
    uint32_t lent;                      // the access token it signs in with (moy_vault.h)
    uint32_t heard;                     // moy_net_ms of the last bytes, or of our ping
    char *ask;                          // a secret's header line, sent with the handshake
    char *first;
    uint32_t first_n, first_at;
    moy_sock_msg_t *in_head, *in_tail;
    uint32_t in_n, in_count;
    frame_t *out_head, *out_tail;
    uint32_t out_n;
    moy_sock_in_t in;
    // the task's own
    void *conn;
    int wake;
    uint32_t rx_at, rx_n;
    uint8_t rx[RX];
    char url[];                         // http:// for ws://, https:// for wss://
} sock_t;

static sock_t *s_sock[MOY_SOCK_SLOTS];  // each kernel memory while it is open
static uint16_t s_gen[MOY_SOCK_SLOTS];
static uint32_t s_src;

static void lock(void) {
    moy_lease_lock();
}

static void unlock(void) {
    moy_lease_unlock();
}

static uint32_t handle_of(int i) {
    return (uint32_t)s_gen[i] << 8 | (uint32_t)(i + 1);
}

// Under the lock: the slot of a handle its owner may still use.
static sock_t *at(uint32_t h) {
    int i = (int)(h & 0xffu) - 1;
    if (i < 0 || i >= MOY_SOCK_SLOTS || s_sock[i] == NULL || s_gen[i] != (uint16_t)(h >> 8)
        || s_sock[i]->closing) {
        return NULL;
    }
    return s_sock[i];
}

static int index_of(const sock_t *s) {
    int i = 0;
    while (s_sock[i] != s) {
        i++;
    }
    return i;
}

static void frame_drop(frame_t *f) {
    if (f->secret) {
        memset(f->data, 0, f->room);
    }
    moy_net_free(f);
}

static void out_drop(sock_t *s) {
    while (s->out_head != NULL) {
        frame_t *f = s->out_head;
        s->out_head = f->next;
        frame_drop(f);
    }
    s->out_tail = NULL;
    s->out_n = 0;
}

static void in_drop(sock_t *s) {
    while (s->in_head != NULL) {
        moy_sock_msg_t *m = s->in_head;
        s->in_head = m->next;
        moy_net_free(m);
    }
    s->in_tail = NULL;
    s->in_n = s->in_count = 0;
}

static void ask_drop(sock_t *s) {
    if (s->ask != NULL) {
        memset(s->ask, 0, strlen(s->ask));
        moy_net_free(s->ask);
        s->ask = NULL;
    }
}

// Under the lock, with no task: the slot given back, its handle stale.
static void slot_free(int i) {
    sock_t *s = s_sock[i];
    moy_net_free(s->first);
    ask_drop(s);
    out_drop(s);
    in_drop(s);
    moy_sock_in_free(&s->in);
    s_sock[i] = NULL;
    s_gen[i]++;
    moy_net_free(s);
}

// Under the lock: the owner's hold on the radio let go with its last socket
// that has or makes a connection. One an app closed is its app's no more, and
// an app that ends lets every hold go: the console's own keeps the radio on
// until the server has been told (`bye`).
static void settle(uint32_t owner) {
    for (int i = 0; i < MOY_SOCK_SLOTS; i++) {
        const sock_t *s = s_sock[i];
        if (s != NULL && ((s->owner == owner && !s->closing && s->state != MOY_SOCK_CLOSED)
                          || (s->bye && owner == MOY_LEASE_SHELL))) {
            return;
        }
    }
    uint32_t mask;
    moy_lease_wifi_release(owner, TAG, TAG_N, &mask);
}

// Called outside the lock: the event queue has its own.
static void post(sock_t *s, uint8_t state) {
    lock();
    s->news = 1;
    unlock();
    if (moy_evq_tell != NULL) {
        moy_evq_tell(s->owner, TAG);
    }
    #ifdef SOCK_EVENTS
    moy_input_t *t = moy_input_kernel();
    if (t != NULL && s_src != 0) {
        moy_input_post(t, s_src, MOY_EV_NET, (uint16_t)handle_of(index_of(s)), state, 0);
    }
    #else
    (void)state;
    #endif
}

static void open_source(void) {
    #ifdef SOCK_EVENTS
    moy_input_t *t = moy_input_kernel();
    char was[8];
    if (s_src != 0 && (t == NULL || moy_input_source_name(t, s_src, was, sizeof was) != MOY_INPUT_OK
                       || strcmp(was, TAG) != 0)) {
        s_src = 0;                      // the table it was opened on is gone
    }
    if (s_src == 0) {
        uint32_t src;
        if (t != NULL && moy_input_ring_open(t, TAG, MOY_EV_FIFO, 16, &src) == MOY_INPUT_OK) {
            s_src = src;
        }
    }
    #endif
}

// -- the connection: the task's on a board, the calls' own on the host ---------------

static void end(sock_t *s, int why, int number) {
    moy_conn_close(s->conn);
    s->conn = NULL;
    if (s->signin) {                    // a server's words before it may hold the secret
        memset(s->rx, 0, sizeof s->rx);
    }
    lock();
    out_drop(s);
    moy_sock_in_free(&s->in);
    s->why = (uint8_t)why;
    s->number = number;
    s->state = MOY_SOCK_CLOSED;
    unlock();
    if (!s->closing) {
        post(s, MOY_SOCK_CLOSED);
    }
}

static int control(sock_t *s, int op, const void *p, size_t n) {
    uint8_t key[4], f[MOY_SOCK_HEAD + 125u];
    moy_seal_random(key, sizeof key);
    return moy_conn_write(s->conn, f, moy_sock_frame(f, op, key, p, n));
}

static void say_close(sock_t *s, int code) {
    uint8_t c[2] = { (uint8_t)(code >> 8), (uint8_t)code };
    control(s, MOY_WS_CLOSE, c, 2);
}

// How long a server has to answer the upgrade. The host has no task: the program's own frame waits.
#ifdef SOCK_TASK
#define HELLO_MS MOY_HTTPC_IO_MS
#else
#define HELLO_MS 1500u
#endif

// Whether the answer in rx[0, n) upgrades: its status, or 0 for a 101 that
// does not answer `key`.
static int upgraded(sock_t *s, const char *key, size_t kn, const moy_http_resp_t *r) {
    const char *rx = (const char *)s->rx;
    char want[MOY_WS_ACCEPT];
    size_t an = moy_ws_accept(key, kn, want), n = 0;
    if (r->status != 101) {
        return r->status;
    }
    const char *v = moy_http_header(rx, r->head_end, "Sec-WebSocket-Accept", &n);
    while (v != NULL && n > 0 && v[n - 1u] == ' ') {
        n--;
    }
    if (v == NULL || n != an || memcmp(v, want, an) != 0
        || moy_http_header(rx, r->head_end, "Sec-WebSocket-Extensions", &n) != NULL
        || moy_http_header(rx, r->head_end, "Sec-WebSocket-Protocol", &n) != NULL) {
        return 0;                       // none was offered
    }
    return 101;
}

static void connect_(sock_t *s) {
    int tls = 0, rc = 0;
    char host[MOY_URL_HOST_MAX];
    uint16_t port = 0;
    const char *path = "/";
    uint32_t since = 0;
    while ((rc = moy_net_await(&since)) == 0 && !s->closing) {
        #ifdef SOCK_TASK
        moy_net_sleep_ms(100);          // the station the console asked for
        #else
        rc = -MOY_NET_ENET;             // the program itself would stand waiting
        break;
        #endif
    }
    if (rc >= 0 && !s->closing) {
        moy_url_parse(s->url, &tls, host, sizeof host, &port, &path);
        rc = moy_conn_open(host, port, tls ? MOY_CONN_TLS : MOY_CONN_PLAIN, &s->conn);
        if (rc >= 0 && s->conn != NULL && moy_conn_mine(s->conn)) {
            moy_conn_close(s->conn);    // nothing of the console's own, as an http request
            s->conn = NULL;
            rc = -EACCES;
        }
    }
    if (rc < 0 || s->conn == NULL) {
        end(s, rc == -MOY_HTTPC_ECERT ? MOY_SOCK_WCERT : MOY_SOCK_WNETWORK,
            rc == -MOY_HTTPC_ECERT ? 0 : -rc);
        return;
    }
    uint8_t nonce[16];
    char key[MOY_WS_ACCEPT], named[8] = "";
    moy_seal_random(nonce, sizeof nonce);
    size_t kn = moy_b64_encode(nonce, sizeof nonce, key, 0);
    if (port != (tls ? 443 : 80)) {
        snprintf(named, sizeof named, ":%u", (unsigned)port);
    }
    int n = snprintf((char *)s->rx, RX,
                     "GET %s HTTP/1.1\r\nHost: %s%s\r\nUpgrade: websocket\r\n"
                     "Connection: Upgrade\r\nSec-WebSocket-Key: %.*s\r\n"
                     "Sec-WebSocket-Version: 13\r\nUser-Agent: " MOY_SOCK_AGENT "\r\n%s\r\n",
                     path, host, named, (int)kn, key, s->ask != NULL ? s->ask : "");
    rc = n < (int)RX ? moy_conn_write(s->conn, s->rx, (size_t)n) : -EMSGSIZE;
    if (s->ask != NULL) {
        ask_drop(s);
        memset(s->rx, 0, sizeof s->rx);
    }
    moy_http_resp_t r;
    uint32_t t0 = moy_net_ms();
    s->rx_n = 0;
    while (rc >= 0 && !s->closing) {
        if (s->rx_n == RX || moy_net_ms() - t0 >= HELLO_MS) {
            rc = -ETIMEDOUT;
            break;
        }
        rc = moy_conn_read_wait(s->conn, s->rx + s->rx_n, RX - s->rx_n, 500);
        if (rc == -MOY_HTTPC_EAGAIN) {
            rc = 0;
            continue;
        }
        if (rc == 0) {
            rc = -ECONNRESET;
        }
        if (rc < 0) {
            break;
        }
        s->rx_n += (uint32_t)rc;
        if (moy_http_resp_parse((const char *)s->rx, s->rx_n, &r) != MOY_HTTP_OK) {
            continue;
        }
        int status = upgraded(s, key, kn, &r);
        if (status != 101) {
            end(s, status ? MOY_SOCK_WREFUSED : MOY_SOCK_WPROTOCOL, status ? status : 1002);
            return;
        }
        s->rx_at = (uint32_t)r.head_end;
        s->heard = moy_net_ms();
        lock();
        s->state = MOY_SOCK_OPEN;
        unlock();
        if (!s->signin) {
            post(s, MOY_SOCK_OPEN);
        }
        return;
    }
    end(s, MOY_SOCK_WNETWORK, -rc);
}

static int full(const sock_t *s) {
    return s->in_n >= MOY_SOCK_QUEUE || s->in_count >= MOY_SOCK_WAITING;
}

// How long until the server has to be heard from.
static uint32_t patience(const sock_t *s) {
    uint32_t gone = moy_net_ms() - s->heard, most = s->pinged ? MOY_SOCK_LOST_MS : MOY_SOCK_PING_MS;
    return gone < most ? most - gone : 0;
}

// A message before the server has signed the console in: the app never sees it.
static void greeted(sock_t *s) {
    moy_sock_msg_t *m = s->in.m;
    int is = m->kind == MOY_SOCK_TEXT ? moy_sock_signin(m->data, m->n) : MOY_SOCK_ODD;
    if (is == MOY_SOCK_ASKS || is == MOY_SOCK_SIGNED || m->kind == MOY_SOCK_LONG) {
        moy_sock_in_free(&s->in);
    }
    if (is == MOY_SOCK_SIGNED) {
        memset(s->rx, 0, s->rx_at);
        s->in.cap = s->cap;
        s->in.wipe = 0;
        lock();
        s->signin = 0;
        unlock();
        post(s, MOY_SOCK_OPEN);
    } else if (is != MOY_SOCK_ASKS) {
        if (is == MOY_SOCK_REFUSED) {
            moy_vault_refused(s->lent);
        }
        say_close(s, is == MOY_SOCK_REFUSED ? BYE : 1002);
        end(s, is == MOY_SOCK_REFUSED ? MOY_SOCK_WSIGNIN : MOY_SOCK_WPROTOCOL, is == MOY_SOCK_REFUSED ? 0 : 1002);
    }
}

// A message, or a control frame, that came whole.
static void came(sock_t *s, int op) {
    if ((op == MOY_WS_TEXT || op == MOY_WS_BINARY) && s->signin) {
        greeted(s);
        return;
    }
    if (op == MOY_WS_TEXT || op == MOY_WS_BINARY) {
        moy_sock_msg_t *m = s->in.m;
        s->in.m = NULL;
        lock();
        if (s->closing) {
            unlock();
            moy_net_free(m);
            return;
        }
        if (s->in_tail != NULL) {
            s->in_tail->next = m;
        } else {
            s->in_head = m;
        }
        s->in_tail = m;
        s->in_n += m->kind == MOY_SOCK_LONG ? 0 : m->n;
        s->in_count++;
        unlock();
        post(s, MOY_SOCK_OPEN);
        return;
    }
    if (op == MOY_WS_PING && control(s, MOY_WS_PONG, s->in.ctl, s->in.cn) < 0) {
        end(s, MOY_SOCK_WLOST, 0);
    } else if (op == MOY_WS_CLOSE) {
        int code = s->in.cn >= 2 ? s->in.ctl[0] << 8 | s->in.ctl[1] : 1005;
        control(s, MOY_WS_CLOSE, s->in.ctl, s->in.cn >= 2 ? 2 : 0);
        end(s, MOY_SOCK_WSERVER, code);
    }
}

// One thing done on an OPEN socket: 1, or 0 where there was none.
static int pass(sock_t *s) {
    lock();
    frame_t *f = s->out_head;
    if (f != NULL) {
        s->out_head = f->next;
        s->out_tail = f->next != NULL ? s->out_tail : NULL;
    }
    unlock();
    if (f != NULL) {
        int rc = moy_conn_write(s->conn, f->data, f->n);
        lock();
        s->out_n -= f->payload;         // room again once it is out
        unlock();
        frame_drop(f);
        if (rc < 0) {
            end(s, MOY_SOCK_WLOST, 0);
        }
        return 1;
    }
    if (full(s)) {
        s->heard = moy_net_ms();        // nobody listens: the server's silence says nothing
        s->pinged = 0;
        return 0;
    }
    if (s->rx_at == s->rx_n) {
        int k = moy_conn_read_now(s->conn, s->rx, RX);
        if (k == -MOY_HTTPC_EAGAIN) {
            if (patience(s) > 0) {
                return 0;
            }
            if (s->pinged || control(s, MOY_WS_PING, NULL, 0) < 0) {
                end(s, MOY_SOCK_WLOST, 0);
                return 1;
            }
            s->pinged = 1;
            s->heard = moy_net_ms();
            return 1;
        }
        if (k <= 0) {
            end(s, MOY_SOCK_WLOST, 0);
            return 1;
        }
        s->rx_at = 0;
        s->rx_n = (uint32_t)k;
        s->heard = moy_net_ms();
        s->pinged = 0;
    }
    size_t used = 0;
    int op = moy_sock_in(&s->in, s->rx + s->rx_at, s->rx_n - s->rx_at, &used);
    s->rx_at += (uint32_t)used;
    if (op > 0) {
        came(s, op);
    } else if (op == -MOY_SOCK_ENOMEM) {
        say_close(s, 1009);
        end(s, MOY_SOCK_WMEMORY, 0);
    } else if (op < 0) {
        say_close(s, -op);
        end(s, MOY_SOCK_WPROTOCOL, -op);
    }
    return 1;
}

#ifdef SOCK_TASK
#define bye_wait() BYE_WAIT_MS
#else
uint32_t moy_sock_host_bye;             // a test's: the host has no task to wait on
#define bye_wait() moy_sock_host_bye
#endif

// Our own close is out: the server's answer awaited, so that one the radio
// lost is sent again before the radio goes. What else comes is read past.
#ifdef CONFIG_LWIP_TCP_RTO_TIME
_Static_assert(BYE_WAIT_MS >= CONFIG_LWIP_TCP_RTO_TIME + 1000u, "a lost goodbye goes again within the wait");
#endif
static void farewell(sock_t *s) {
    uint32_t t0 = moy_net_ms();
    s->in.cap = 0;
    while (moy_net_open() && moy_net_ms() - t0 < bye_wait()) {
        if (s->rx_at == s->rx_n) {
            #ifdef SOCK_TASK
            int k = moy_conn_read_now(s->conn, s->rx, RX);
            if (k == -MOY_HTTPC_EAGAIN) {
                moy_conn_wait(s->conn, s->wake, BYE_LOOK_MS);
                continue;
            }
            #else
            int k = moy_conn_read_wait(s->conn, s->rx, RX, BYE_LOOK_MS);
            if (k == -MOY_HTTPC_EAGAIN) {
                continue;
            }
            #endif
            if (k <= 0) {
                return;
            }
            s->rx_at = 0;
            s->rx_n = (uint32_t)k;
        }
        size_t used = 0;
        int op = moy_sock_in(&s->in, s->rx + s->rx_at, s->rx_n - s->rx_at, &used);
        s->rx_at += (uint32_t)used;
        if (op < 0 || op == MOY_WS_CLOSE) {
            return;
        }
        if (op == MOY_WS_TEXT || op == MOY_WS_BINARY) {
            moy_sock_in_free(&s->in);
        }
    }
}

// Its connection made, served and ended: a board's task's whole life; on the
// host as far as it goes without waiting.
static void serve(sock_t *s) {
    if (s->state == MOY_SOCK_OPENING) {
        connect_(s);
    }
    while (s->state == MOY_SOCK_OPEN && !s->closing) {
        if (!pass(s)) {
            #ifdef SOCK_TASK
            int f = full(s);            // then a read of the app's gives the wake
            moy_conn_wait(f ? NULL : s->conn, s->wake, f ? 60000u : patience(s));
            #else
            return;
            #endif
        }
    }
    if (s->state == MOY_SOCK_OPEN) {
        say_close(s, BYE);
        if (s->bye) {
            farewell(s);
        }
        end(s, MOY_SOCK_WNONE, 0);
    }
}

#ifdef SOCK_TASK
static void task(void *arg) {
    sock_t *s = arg;
    serve(s);
    if (s->bye) {
        moy_net_sleep_ms(BYE_MS);       // on its way before the radio may go
    }
    lock();
    moy_wake_close(s->wake);
    s->wake = -1;
    s->live = 0;
    int bye = s->bye;
    if (s->closing) {
        slot_free(index_of(s));
    }
    if (bye) {
        settle(MOY_LEASE_SHELL);
    }
    unlock();
    moy_task_delete(MOY_TASK_SOCK, NULL);
}
#endif

static void nudge(sock_t *s) {
    #ifdef SOCK_TASK
    if (s->live) {
        moy_wake_give(s->wake);
    }
    #else
    if (s->first_at == s->first_n && !s->live) {
        s->live = 1;                    // serve()'s own calls come back here no more
        serve(s);
        s->live = 0;
    }
    #endif
}

static int start(sock_t *s) {
    #ifdef SOCK_TASK
    s->wake = moy_wake_open();
    if (s->wake < 0) {
        return -MOY_SOCK_ENOMEM;
    }
    s->live = 1;
    if (!moy_task_spawn(MOY_TASK_SOCK, task, s, NULL)) {
        s->live = 0;
        moy_wake_close(s->wake);
        return -MOY_SOCK_ENOMEM;
    }
    #else
    nudge(s);
    #endif
    return 0;
}

// -- the calls ----------------------------------------------------------------------

int moy_sock_present(void) {
    #if defined(MOY_ON_BOARD) && !defined(MOY_API_HTTP)
    return 0;
    #else
    return 1;
    #endif
}

// `n` bytes of text queued as one frame, or the sign-in with the secret `line`.
static int queue(sock_t *s, const char *p, uint32_t n, const char *line) {
    uint32_t k = line != NULL ? (uint32_t)moy_sock_greet(NULL, line) : n;
    uint8_t key[4];
    if (line == NULL && !moy_utf8_valid(p, n)) {
        return -MOY_SOCK_EINVAL;
    }
    if (k > MOY_SOCK_QUEUE) {
        return -MOY_SOCK_EMSGSIZE;
    }
    if (s->out_n + k > MOY_SOCK_QUEUE) {
        return -MOY_SOCK_ENOSPC;
    }
    frame_t *f = moy_net_alloc_run(sizeof *f + MOY_SOCK_HEAD + k);
    if (f == NULL) {
        return -MOY_SOCK_ENOMEM;
    }
    f->next = NULL;
    f->room = MOY_SOCK_HEAD + k;
    f->payload = k;
    f->secret = line != NULL;
    if (line != NULL) {                 // made in place, the frame's head ahead of it
        moy_sock_greet((char *)f->data + MOY_SOCK_HEAD, line);
        p = (const char *)f->data + MOY_SOCK_HEAD;
    }
    moy_seal_random(key, sizeof key);
    f->n = (uint32_t)moy_sock_frame(f->data, MOY_WS_TEXT, key, p, k);
    if (s->out_tail != NULL) {
        s->out_tail->next = f;
    } else {
        s->out_head = f;
    }
    s->out_tail = f;
    s->out_n += k;
    return 0;
}

static int given(const char *word) {
    return word[0] != '\0' && strcmp(word, "-") != 0;
}

// `as` the console's line, NULL for an app's `secret`. `named`: Home
// Assistant's sign-in, by the message; else a secret goes with the handshake.
static int opened(uint32_t owner, const char *url, uint32_t first_n, uint32_t cap,
                  const char *secret, const char *login, const char *as, uint32_t *h) {
    int tls, i = 0, named = as != NULL || given(login);
    char host[MOY_URL_HOST_MAX];
    uint16_t port;
    const char *path;
    size_t un = 0;
    while ((unsigned char)url[un] > ' ') {
        un++;                           // a space would end the request line's path
    }
    if (!moy_sock_present() || url[un] != '\0' || un >= MOY_SOCK_URL_MAX
        || (strncmp(url, "ws://", 5) != 0 && strncmp(url, "wss://", 6) != 0) || cap == 0
        || cap > MOY_SOCK_CAP_MAX || first_n > MOY_SOCK_QUEUE || (named && first_n > 0)
        || (given(login) && (strcmp(login, MOY_SOCK_LOGIN) != 0 || !given(secret)))) {
        return -MOY_SOCK_EINVAL;
    }
    while (i < MOY_SOCK_SLOTS && s_sock[i] != NULL) {
        i++;
    }
    if (i == MOY_SOCK_SLOTS) {
        return -MOY_SOCK_ENOSPC;
    }
    sock_t *s = moy_net_alloc_run(sizeof *s + un + 3u);
    if (s == NULL) {
        return -MOY_SOCK_ENOMEM;
    }
    memset(s, 0, sizeof *s);
    s->wake = -1;
    s->owner = owner;
    s->state = MOY_SOCK_OPENING;
    s->in.cap = named ? MOY_SOCK_HOME_CAP : cap;
    s->cap = cap;
    s->signin = s->in.wipe = (uint8_t)named;
    s->first_n = first_n;
    snprintf(s->url, un + 3u, "http%s", url + 2);
    s_sock[i] = s;
    char *line = NULL;
    int rc = moy_url_parse(s->url, &tls, host, sizeof host, &port, &path) != 0
             || (named && strcmp(path, MOY_SOCK_HOME) != 0) ? -MOY_SOCK_EINVAL
             : tls && !moy_conn_verifies() ? -MOY_HTTPC_ETLS
             : as != NULL ? queue(s, NULL, 0, as)
             : given(secret) ? moy_fetch_secret(owner, secret, s->url, &line, &s->lent) : 0;
    if (line != NULL && !named) {
        s->ask = line;
    } else if (line != NULL) {
        rc = queue(s, NULL, 0, line);
        memset(line, 0, MOY_VAULT_LINE_MAX + 3u);
        moy_net_free(line);
    }
    if (rc == 0 && first_n > 0 && (s->first = moy_net_alloc_run(first_n)) == NULL) {
        rc = -MOY_SOCK_ENOMEM;
    }
    if (rc == 0 && moy_httpc_init() != 0) {
        rc = -MOY_SOCK_ENOMEM;
    }
    uint32_t mask;
    if (rc == 0) {
        int32_t held = moy_lease_wifi_hold(owner, TAG, TAG_N, &mask);
        rc = held == MOY_LEASE_OK ? 0 : held == MOY_LEASE_FULL ? -MOY_SOCK_ENOSPC : -MOY_SOCK_ENOMEM;
    }
    if (rc == 0) {
        open_source();
        *h = handle_of(i);
        rc = first_n == 0 ? start(s) : 0;
    }
    if (rc != 0) {
        slot_free(i);
        settle(owner);
    }
    return rc;
}

int moy_sock_open(uint32_t owner, const char *url, uint32_t first_n, uint32_t cap,
                  const char *secret, const char *login, uint32_t *h) {
    lock();
    int rc = opened(owner, url, first_n, cap, secret, login, NULL, h);
    unlock();
    return rc;
}

int moy_sock_open_as(uint32_t owner, const char *url, uint32_t cap, const char *line, uint32_t *h) {
    lock();
    int rc = opened(owner, url, 0, cap, "", "", line, h);
    unlock();
    return rc;
}

// More of the first message; whole, it is queued and the connection starts.
static int first(sock_t *s, const void *p, uint32_t n) {
    if (n > s->first_n - s->first_at) {
        return -MOY_SOCK_EINVAL;
    }
    memcpy(s->first + s->first_at, p, n);
    s->first_at += n;
    if (s->first_at < s->first_n) {
        return 0;
    }
    int rc = queue(s, s->first, s->first_n, NULL);
    moy_net_free(s->first);
    s->first = NULL;
    return rc != 0 ? rc : start(s);
}

int moy_sock_send(uint32_t h, const void *p, uint32_t n) {
    lock();
    sock_t *s = at(h);
    int rc = -MOY_SOCK_EBADF;
    if (s != NULL && s->first_at < s->first_n) {
        rc = first(s, p, n);
        if (rc != 0) {
            uint32_t owner = s->owner;
            slot_free(index_of(s));
            settle(owner);
        }
    } else if (s != NULL) {
        rc = s->state == MOY_SOCK_CLOSED ? -MOY_SOCK_ENOTCONN : queue(s, p, n, NULL);
        if (rc == 0) {
            nudge(s);
        }
    }
    unlock();
    return rc;
}

int moy_sock_again(uint32_t h) {
    lock();
    const sock_t *s = at(h);
    int n = s != NULL ? s->news : -MOY_SOCK_EBADF;
    uint32_t owner = s != NULL ? s->owner : 0;
    unlock();
    if (n > 0 && moy_evq_tell != NULL) {
        moy_evq_tell(owner, TAG);
    }
    return n;
}

int moy_sock_news(uint32_t h) {
    lock();
    sock_t *s = at(h);
    int n = s != NULL ? s->news : -MOY_SOCK_EBADF;
    if (s != NULL) {
        s->news = 0;
    }
    unlock();
    return n;
}

int moy_sock_state(uint32_t h, int *why, int *number) {
    lock();
    sock_t *s = at(h);
    int st = -MOY_SOCK_EBADF;
    if (s != NULL) {
        #ifndef SOCK_TASK
        nudge(s);
        #endif
        st = s->state == MOY_SOCK_OPEN && s->signin ? MOY_SOCK_OPENING : s->state;
        *why = s->why;
        *number = s->number;
        if (st == MOY_SOCK_CLOSED && !s->let) {
            s->let = 1;
            settle(s->owner);           // on the app's task: the radio's end reaches flash
        }
    }
    unlock();
    return st;
}

int moy_sock_next(uint32_t h, uint32_t *n) {
    lock();
    sock_t *s = at(h);
    int kind = -MOY_SOCK_EBADF;
    *n = 0;
    if (s != NULL) {
        #ifndef SOCK_TASK
        nudge(s);
        #endif
        kind = s->in_head != NULL ? s->in_head->kind : MOY_SOCK_NONE;
        *n = s->in_head != NULL ? s->in_head->n : 0;
    }
    unlock();
    return kind;
}

int moy_sock_read(uint32_t h, void *buf, uint32_t room) {
    lock();
    sock_t *s = at(h);
    moy_sock_msg_t *m = s != NULL ? s->in_head : NULL;
    uint32_t n = m != NULL && m->kind != MOY_SOCK_LONG ? m->n : 0;
    int rc = s == NULL ? -MOY_SOCK_EBADF : n > room ? -MOY_SOCK_ENOSPC : (int)n;
    if (rc >= 0 && m != NULL) {
        int was = full(s);
        s->in_head = m->next;
        s->in_tail = m->next != NULL ? s->in_tail : NULL;
        s->in_n -= n;
        s->in_count--;
        memcpy(buf, m->data, n);
        moy_net_free(m);
        if (was && !full(s)) {
            nudge(s);
        }
    }
    unlock();
    return rc;
}

static void close_at(int i) {
    sock_t *s = s_sock[i];
    uint32_t owner = s->owner;
    #ifndef SOCK_TASK
    s->bye = s->state == MOY_SOCK_OPEN;
    s->closing = 1;
    serve(s);
    s->live = 0;
    #endif
    if (s->live) {
        uint32_t mask;
        s->bye = s->state == MOY_SOCK_OPEN
                 && moy_lease_wifi_hold(MOY_LEASE_SHELL, TAG, TAG_N, &mask) == MOY_LEASE_OK;
        s->closing = 1;
        in_drop(s);
        moy_wake_give(s->wake);
    } else {
        slot_free(i);
    }
    settle(owner);
}

int moy_sock_close(uint32_t h) {
    lock();
    sock_t *s = at(h);
    if (s != NULL) {
        close_at(index_of(s));
    }
    unlock();
    return s != NULL ? 0 : -MOY_SOCK_EBADF;
}

uint32_t moy_sock_sweep(uint32_t owner) {
    uint32_t k = 0;
    lock();
    for (int i = 0; i < MOY_SOCK_SLOTS; i++) {
        if (s_sock[i] != NULL && !s_sock[i]->closing && s_sock[i]->owner == owner) {
            close_at(i);
            k++;
        }
    }
    unlock();
    return k;
}

uint32_t moy_sock_count(uint32_t owner) {
    uint32_t k = 0;
    lock();
    for (int i = 0; i < MOY_SOCK_SLOTS; i++) {
        k += s_sock[i] != NULL && !s_sock[i]->closing && (owner == 0 || s_sock[i]->owner == owner);
    }
    unlock();
    return k;
}

uint32_t moy_sock_source(void) {
    return s_src;
}

void moy_sock_run(void) {
    #ifndef SOCK_TASK
    for (int i = 0; i < MOY_SOCK_SLOTS; i++) {
        if (s_sock[i] != NULL && !s_sock[i]->closing) {
            nudge(s_sock[i]);
        }
    }
    #endif
}

int moy_sock_live(void) {
    int live = 0;
    #ifdef SOCK_TASK
    lock();
    for (int i = 0; i < MOY_SOCK_SLOTS; i++) {
        live |= s_sock[i] != NULL && s_sock[i]->live;
    }
    unlock();
    #endif
    return live;
}

void moy_sock_reset(void) {
    lock();
    for (int i = 0; i < MOY_SOCK_SLOTS; i++) {
        if (s_sock[i] != NULL && !s_sock[i]->closing) {
            close_at(i);
        }
    }
    unlock();
    #ifdef SOCK_EVENTS
    if (s_src != 0) {
        moy_input_ring_close(moy_input_kernel(), s_src);
    }
    #endif
    s_src = 0;
}

const char *moy_sock_why(int why) {
    static const char *const WHY[] = {
        "", "network", "certificate", "refused", "server", "lost", "protocol", "memory", "signin",
    };
    return why > 0 && why < (int)(sizeof WHY / sizeof WHY[0]) ? WHY[why] : "";
}

#endif // MOY_NO_SOCK
