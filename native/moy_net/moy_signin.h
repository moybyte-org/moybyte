// moy_signin: a person signs the console in to their Home Assistant on their
// phone (OAuth's authorization code, RFC 6749, with PKCE where the server has
// it). The console never sees a password. This half is the phone's way through:
// it holds no token and opens no connection.
//
//   SHOWN    the glass shows moy_signin_url as a QR code. Its page names the
//            server and claims nothing: a phone may load a link by itself
//   CLAIMED  the first phone to go on from that page (/go) has it: a cookie of
//            its own says which, and it is sent on to the server's sign-in page
//   BACK     the server sent that phone back with a code; moy_signin_take gives
//            it to the console once, and it is wiped
//   ENDED    for good, with why: a new sign-in is a new address
//
// THE ADDRESS is http://<here>/s/<path>, `here` the console as the phone
// reaches it, `path` 128 bits of moy_seal_random. Another phone that reads the
// code after the first is refused; so is the way back without the first one's
// cookie, with another `state`, and a second time. Neither ends the sign-in:
// whoever cannot name both changes nothing.
//
// ALONE: while one is on, the console's web server answers its address and
// nothing else (moy_webhost.c, THE SIGN-IN'S PHONE): any other path, another
// Host than `here` and every method but GET are refused, with the same
// headers: no CORS, no store, no referrer, no frame. The address holds a
// secret and the way back a code, so neither is printed or logged anywhere.
//
// A code is no token yet, and nothing here says the person agreed: that is
// asked on the glass, once the console knows whose code it was.

#ifndef MOY_SIGNIN_H
#define MOY_SIGNIN_H

#include <stddef.h>
#include <stdint.h>

#define MOY_SIGNIN_SECRET 33            // 128 bits in hex, and a NUL
#define MOY_SIGNIN_HERE 64
#define MOY_SIGNIN_HOME 144             // scheme://host:port
#define MOY_SIGNIN_URL 128
#define MOY_SIGNIN_CODE 129
#define MOY_SIGNIN_VERIFIER 44
#define MOY_SIGNIN_ANSWER 2048          // the room for an answer
// How long the code on the glass waits for a phone, and the phone's person for
// their password; the server's own code lives ten minutes.
#define MOY_SIGNIN_SHOW_MS 300000u
#define MOY_SIGNIN_BACK_MS 600000u

enum { MOY_SIGNIN_OFF = 0, MOY_SIGNIN_SHOWN, MOY_SIGNIN_CLAIMED, MOY_SIGNIN_BACK, MOY_SIGNIN_ENDED };
enum { MOY_SIGNIN_WNONE = 0, MOY_SIGNIN_WTIME, MOY_SIGNIN_WDENIED, MOY_SIGNIN_WSTOPPED };

typedef struct {
    char home[MOY_SIGNIN_HOME];         // the server the code is for
    char client[MOY_SIGNIN_HERE + 9];   // the client id it was asked under
    char code[MOY_SIGNIN_CODE];
    char verifier[MOY_SIGNIN_VERIFIER]; // "" where the server has no S256
} moy_signin_code_t;

#ifndef MOY_NO_SIGNIN
// A sign-in to `home` ("http://host:port", no path) for a phone that reaches
// the console at `here` ("192.168.1.7" or with ":port", as its Host header
// says it); `s256`, whether the server takes PKCE: without it the caller tells
// the person so. One under way ends first (the glass's "New code").
// 0, or -EINVAL (22).
int moy_signin_start(const char *home, const char *here, int s256);
// Its address, for the QR code: 1, or 0 unless it is SHOWN.
int moy_signin_url(char out[MOY_SIGNIN_URL]);
int moy_signin_state(int *why);
// 1 while the web server is the sign-in's: SHOWN to BACK.
int moy_signin_on(void);
// The code, once: 1, and the caller wipes it; else 0.
int moy_signin_take(moy_signin_code_t *out);
void moy_signin_stop(void);
// The answer to the request whose head is head[0, n), whole, into `out`: its
// length. Never 0.
size_t moy_signin_answer(const char *head, size_t n, char out[MOY_SIGNIN_ANSWER]);
#else
static inline int moy_signin_on(void) {
    return 0;
}
#endif

#endif // MOY_SIGNIN_H
