// moy_sock: a WebSocket an app holds open (moybyte.socket; RFC 6455's client).
// A socket is a slot with a task of its own on a board (moy_tasks.h's SOCK), so
// a connection that waits holds up neither a frame nor the http worker; the
// host runs the same pass inside each call here.
//
//   OPENING  connecting, the handshake; then `first`, the message the server
//            is greeted with, goes out ahead of any other
//   OPEN     whole messages both ways, a server's fragments joined, its pings
//            answered. After MOY_SOCK_PING_MS with nothing heard the server is
//            pinged, and MOY_SOCK_LOST_MS later the connection is LOST
//   CLOSED   for good, with why (MOY_SOCK_W*) and a number. What came before
//            can still be read. Nothing here connects again: when, and what to
//            ask for then, is the app's to say.
//
// IN: at most MOY_SOCK_QUEUE bytes of messages wait for the app, and one more.
// Past that the network is not read, so the server waits and nothing is
// dropped. A message past the socket's cap is read past and told, its length
// kept (MOY_SOCK_LONG), and the connection stays.
// OUT: at most MOY_SOCK_QUEUE bytes wait to be sent; a send past them is
// -ENOSPC.
//
// A SECRET (moy_vault.h): the header line kept under it goes with the
// handshake, as an http request's does. With `login` MOY_SOCK_LOGIN beside it the
// socket is to a Home Assistant (its path MOY_SOCK_HOME, and no `first`), which
// takes a sign-in by message, and the console signs in itself: it writes the whole message, the secret's value in it, and the
// socket is OPENING until the server says auth_ok. A server quotes a sign-in
// it does not like, token and all, so nothing it says before auth_ok reaches
// the app: one refused is CLOSED with MOY_SOCK_WSIGNIN, no words beside it.
// The value goes only to the scheme, host and port the app kept it for (ws is
// http there, wss https). No call answers it, nothing prints it, and every
// copy made here is wiped, the ones a server sends back with them.
//
// A socket is its owner's (a pid), whose hold on the radio it keeps
// (moy_lease.h's THE RADIO, "socket"); moy_sock_sweep(owner) closes what it
// left. Each arrival and change posts a NET record on the ring source "socket"
// (`a` the handle, `id` the state) and the message "socket" to a listening
// owner. A close of the app's, or its end's, returns at once: the slot and the
// radio stay until the server has answered the goodbye, a second at most.
// Every call takes the lease table's lock, and so does the task for
// each change it makes: a slot has one lock.
//
// wss:// verifies as the http client does (moy_ota.h), and is refused with
// -MOY_HTTPC_ETLS by a build that cannot. An image without the widget toolkit
// (the Zeros) and the browser console leave this out (MOY_NO_SOCK).

#ifndef MOY_SOCK_H
#define MOY_SOCK_H

#include <stddef.h>
#include <stdint.h>

#define MOY_SOCK_SLOTS 4                // one closed while it connects keeps its slot until that ends
#define MOY_SOCK_URL_MAX 512
#define MOY_SOCK_CAP 65536u             // a message's bytes, unless the app says
#define MOY_SOCK_CAP_MAX (256u * 1024u)
#define MOY_SOCK_QUEUE 65536u
#define MOY_SOCK_WAITING 64             // messages in the queue, however short
#define MOY_SOCK_PING_MS 15000u
#define MOY_SOCK_LOST_MS 10000u
#define MOY_SOCK_AGENT "moybyte-app"
#define MOY_SOCK_HOME "/api/websocket"
#define MOY_SOCK_LOGIN "home-assistant"
#define MOY_SOCK_HOME_CAP 4096u         // a message's bytes before auth_ok

enum { MOY_SOCK_FREE = 0, MOY_SOCK_OPENING, MOY_SOCK_OPEN, MOY_SOCK_CLOSED };

// Why it closed, and the number beside it.
enum {
    MOY_SOCK_WNONE = 0,
    MOY_SOCK_WNETWORK,                  // no connection: the errno
    MOY_SOCK_WCERT,                     // wss: the certificate does not verify
    MOY_SOCK_WREFUSED,                  // no WebSocket there: the HTTP status
    MOY_SOCK_WSERVER,                   // the server closed it: its code
    MOY_SOCK_WLOST,                     // the connection broke, or no answer
    MOY_SOCK_WPROTOCOL,                 // the server broke the rules: our code
    MOY_SOCK_WMEMORY,                   // no memory for a message
    MOY_SOCK_WSIGNIN,                   // the server refused the secret
};

// What moy_sock_next answers for the oldest message.
enum { MOY_SOCK_NONE = 0, MOY_SOCK_TEXT, MOY_SOCK_BINARY, MOY_SOCK_LONG };

// -errno, Linux's numbers.
#define MOY_SOCK_EBADF 9
#define MOY_SOCK_ENOMEM 12
#define MOY_SOCK_EACCES 13
#define MOY_SOCK_EINVAL 22
#define MOY_SOCK_ENOSPC 28
#define MOY_SOCK_ENOSYS 38
#define MOY_SOCK_EMSGSIZE 90
#define MOY_SOCK_ENOTCONN 107

// -- the messages in, as bytes come (moy_sock_in.c, pure: fuzz_net.c) ----------------

typedef struct moy_sock_msg {
    struct moy_sock_msg *next;
    uint32_t n;                         // its bytes (a LONG one's: what it had)
    uint8_t kind;
    uint8_t data[];
} moy_sock_msg_t;

typedef struct {
    uint32_t cap;
    uint8_t head[10], hn;               // a frame's header so far
    uint8_t body, fin, op;              // in a frame's payload; that frame's
    uint64_t left;                      // the payload still to come
    uint8_t mop;                        // the message under way: its opcode, 0 none
    uint64_t total;                     // its bytes so far
    uint32_t room;
    uint8_t wipe;                       // its messages may hold a secret: wiped as they go
    moy_sock_msg_t *m;                  // NULL where it has none, or is past cap
    uint8_t ctl[125], cn;               // a control frame's payload
} moy_sock_in_t;

// The next of p[0, n) taken, `*used` of it: 0 when all is taken and no message
// is whole; TEXT, BINARY or CONTROL's opcode (MOY_WS_*) for one that is, a
// message's block in `in->m` for the caller to take (and set NULL), a control
// frame's payload in `in->ctl`; or below 0, the end of the connection: the
// close code to send, negated, or -MOY_SOCK_ENOMEM.
int moy_sock_in(moy_sock_in_t *in, const uint8_t *p, size_t n, size_t *used);
void moy_sock_in_free(moy_sock_in_t *in);
// A frame of n bytes, final and masked with `key`, into `out`, which holds
// MOY_SOCK_HEAD + n: its length.
#define MOY_SOCK_HEAD 14u
size_t moy_sock_frame(uint8_t *out, int op, const uint8_t key[4], const void *p, size_t n);
// Home Assistant's sign-in with the value of header line `line` (after the
// colon, without a leading `Bearer `), into `out` (NULL: counted): the length.
size_t moy_sock_greet(char *out, const char *line);
// What a message of the server's says of the sign-in, by its top "type".
enum { MOY_SOCK_ODD = 0, MOY_SOCK_ASKS, MOY_SOCK_SIGNED, MOY_SOCK_REFUSED };
int moy_sock_signin(const uint8_t *p, size_t n);

// -- a socket -----------------------------------------------------------------------

#ifndef MOY_NO_SOCK
// A socket to `url` (ws:// or wss://) for `owner`, a message at most `cap`
// bytes: 0 and the handle, or -errno (EINVAL for a URL or a size it refuses,
// and for a `login` that is no MOY_SOCK_LOGIN, without a `secret`, with a first
// message or another path than MOY_SOCK_HOME,
// EACCES where the app keeps no `secret` for that address, MOY_HTTPC_ETLS,
// ENOSPC with every slot taken). `secret` and `login` "" or "-": none. It connects once
// `first_n` bytes, its first message's, are put (at once where it is 0).
int moy_sock_open(uint32_t owner, const char *url, uint32_t first_n, uint32_t cap,
                  const char *secret, const char *login, uint32_t *h);
// The console's own, to a Home Assistant's MOY_SOCK_HOME as whoever the header
// line `line` is (moy_token.c; the caller wipes its own): as a named secret's.
int moy_sock_open_as(uint32_t owner, const char *url, uint32_t cap, const char *line, uint32_t *h);
// While its first message is short: the next bytes of it (EINVAL past its
// length, which closes it). Then
// one text message sent: 0, or -errno (EINVAL for no UTF-8, EMSGSIZE past
// MOY_SOCK_QUEUE, ENOSPC while it has no room, ENOTCONN once it is closed).
int moy_sock_send(uint32_t h, const void *data, uint32_t n);
// OPENING, OPEN or CLOSED, why and its number; -EBADF for a stale handle.
int moy_sock_state(uint32_t h, int *why, int *number);
// 1 where something arrived or the state moved since the last such question,
// which tells one socket's news from another's at the message "socket"; -EBADF.
int moy_sock_news(uint32_t h);
// The message again where there is such news, for a program that listens only now; -EBADF.
int moy_sock_again(uint32_t h);
// The oldest message's kind and length, NONE for none.
int moy_sock_next(uint32_t h, uint32_t *n);
// It taken into `buf`: its bytes (a LONG one's 0, and it is gone), 0 for none,
// or -ENOSPC where `n` is less, which leaves it.
int moy_sock_read(uint32_t h, void *buf, uint32_t n);
int moy_sock_close(uint32_t h);
uint32_t moy_sock_sweep(uint32_t owner);
uint32_t moy_sock_count(uint32_t owner);        // 0: everyone's
uint32_t moy_sock_source(void);
// Every socket served as far as it goes without waiting (the host's frame, so
// a program hears a message it does not poll for; a board's tasks do it).
void moy_sock_run(void);
int moy_sock_present(void);
// 1 while a task here may hold a connection (moy_fetch_worker_live's reason).
int moy_sock_live(void);
void moy_sock_reset(void);                      // a test's
// "network" for MOY_SOCK_WNETWORK and so on, "" for none.
const char *moy_sock_why(int why);
#else
static inline int moy_sock_open(uint32_t owner, const char *url, uint32_t first_n, uint32_t cap,
                                const char *secret, const char *login, uint32_t *h) {
    (void)owner, (void)url, (void)first_n, (void)cap, (void)secret, (void)login, (void)h;
    return -MOY_SOCK_ENOSYS;
}
static inline int moy_sock_send(uint32_t h, const void *data, uint32_t n) {
    (void)h, (void)data, (void)n;
    return -MOY_SOCK_EBADF;
}
static inline int moy_sock_state(uint32_t h, int *why, int *number) {
    (void)h, (void)why, (void)number;
    return -MOY_SOCK_EBADF;
}
static inline int moy_sock_news(uint32_t h) {
    (void)h;
    return -MOY_SOCK_EBADF;
}
static inline int moy_sock_again(uint32_t h) {
    (void)h;
    return -MOY_SOCK_EBADF;
}
static inline int moy_sock_next(uint32_t h, uint32_t *n) {
    (void)h, (void)n;
    return -MOY_SOCK_EBADF;
}
static inline int moy_sock_read(uint32_t h, void *buf, uint32_t n) {
    (void)h, (void)buf, (void)n;
    return -MOY_SOCK_EBADF;
}
static inline int moy_sock_close(uint32_t h) {
    (void)h;
    return -MOY_SOCK_EBADF;
}
static inline uint32_t moy_sock_sweep(uint32_t owner) {
    (void)owner;
    return 0;
}
static inline uint32_t moy_sock_count(uint32_t owner) {
    (void)owner;
    return 0;
}
static inline uint32_t moy_sock_source(void) {
    return 0;
}
static inline void moy_sock_run(void) {
}
static inline int moy_sock_present(void) {
    return 0;
}
static inline int moy_sock_live(void) {
    return 0;
}
static inline void moy_sock_reset(void) {
}
static inline const char *moy_sock_why(int why) {
    (void)why;
    return "";
}
#endif

#endif // MOY_SOCK_H
