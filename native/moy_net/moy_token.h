// moy_token: the console's half of a person's sign-in (moy_signin.h is their
// phone's): the code made into tokens at the server's /auth/token, the refresh
// token kept in the vault (moy_vault.h, A GRANT) and the access token made
// again from it before it ends, and the sign-in taken back at /auth/revoke.
//
// Every call is the VM's task's. A request is one of moy_fetch's, one at a
// time for the whole console, and moy_token_tick takes it further: no call here
// waits for a server. What a request sends and what it is answered is wiped
// where it lay (moy_fetch_private), and no token is printed, logged or answered
// to a caller.
//
// THE SIGN-IN: moy_token_begin takes the phone's code. The refresh token is
// kept PENDING before anything else is done with it, so a power cut from there
// on leaves a row that is taken back at the next boot and never one the server
// knows and the console forgot; one that can't be kept is taken back at once.
// WHO: over a socket of its own the console asks the server who has signed in
// (auth/current_user). An administrator is taken back at once: a screen in a
// room is to be a user of its own, that can be taken away. That is no wall: any
// user of a Home Assistant may move every device it has.
// Then it is ASK until the person says yes on the glass, no, or nothing for
// MOY_TOKEN_ASK_MS, which is no.
//
// THE ADDRESS is looked at before a code stands on the glass: a person types it,
// and a phone sent to a wrong one, or to one whose certificate the console
// refuses, would find that out only after its password. What they typed without
// a scheme is http, and without a port 8123; what they typed with https is asked
// as https and never as http instead. A Home Assistant says what it takes at
// /.well-known/oauth-authorization-server (RFC 8414), PKCE's S256 since 2026.10;
// one older than that document is known by its /auth/providers.
//
// THE ACCESS TOKEN is made again with a sixth of its time left, while something
// wants it (moy_token_want). A server counts a refused refresh as a failed
// login and may shut the console out for it, so: `invalid_grant` is the end,
// the person has to sign in again (OUT); everything else (no answer, 403, 5xx,
// a body that is no JSON) is asked again later, at 5 s, 15 s, 1 min, then
// every 5 min; every hour where the server answered and refused, and every
// minute where nothing answered (a home and a network that start after the
// console, and nothing counted). A refresh token the server gave in place of
// the last is kept before its access token is used.
//
// TAKING BACK: a PENDING row that no sign-in is asking about is sent to
// /auth/revoke, with the same patience, and its row goes once the server has
// answered. That answer is 200 whatever it did (RFC 7009), so it proves nothing.
// One that waits is asked about again as soon as its server is looked at, and
// where a new sign-in of its app takes its row before that its token is asked
// about from RAM, a few times. A row whose server no longer answers stays, and makes room for a new sign-in
// once it was asked and did not answer: moy_token_left then says which server
// may still know this console.

#ifndef MOY_TOKEN_H
#define MOY_TOKEN_H

#include <stddef.h>
#include <stdint.h>

#ifndef MOY_NO_SIGNIN

#define MOY_TOKEN_ASK_MS 300000u
#define MOY_TOKEN_WHO_MS 20000u
#define MOY_TOKEN_USER 97               // the room of a user's name

// The sign-in's.
enum { MOY_TOKEN_NONE = 0, MOY_TOKEN_CODE, MOY_TOKEN_WHO, MOY_TOKEN_ASK, MOY_TOKEN_DONE, MOY_TOKEN_FAILED };
// Why it failed: the server did not answer, it refused the code, its answer is
// none of Home Assistant's, the console could not keep it, the person said no
// or nothing, the user is an administrator.
enum { MOY_TOKEN_WNONE = 0, MOY_TOKEN_WNETWORK, MOY_TOKEN_WCODE, MOY_TOKEN_WANSWER, MOY_TOKEN_WKEEP, MOY_TOKEN_WNO,
       MOY_TOKEN_WADMIN };

// A grant's: no such row, its access token is there, it is being made, the
// server does not give one now, the sign-in ended there.
enum { MOY_TOKEN_GNONE = 0, MOY_TOKEN_READY, MOY_TOKEN_SOON, MOY_TOKEN_LATER, MOY_TOKEN_OUT };

// An address's: no answer yet, a Home Assistant, no answer, a certificate that
// does not verify (one the server made itself), https this image cannot verify,
// an answer that sends elsewhere, one that is no Home Assistant's, a Home
// Assistant nobody has set up yet.
enum { MOY_LOOK_NONE = 0, MOY_LOOK_BUSY, MOY_LOOK_HOME, MOY_LOOK_SILENT, MOY_LOOK_CERT, MOY_LOOK_TLS,
       MOY_LOOK_MOVED, MOY_LOOK_OTHER, MOY_LOOK_NEW };

// The address a person typed looked at: 0, or EINVAL (-22) for none.
int moy_token_look(const char *typed);
// How that stands; once it is HOME, the address as a sign-in takes it into
// `home` (MOY_SIGNIN_HOME bytes) and whether the server has S256.
int moy_token_looked(char *home, int *s256);
int moy_token_looking(void);            // how it stands alone
int moy_token_s256(void);               // 1 where the server looked at takes S256

// The phone's code (moy_signin_take) for `app`'s sign-in `name`: 0, EAGAIN
// (-11) while there is none, or -errno. One before it that was not answered is no.
int moy_token_begin(const char *app, const char *name);
int moy_token_signin(int *why);
// The name of the user the server says it is, from ASK on: 1, or 0 for none yet.
int moy_token_user(char out[MOY_TOKEN_USER]);
// A no while the code is still being exchanged counts at once (FAILED), and
// what the answer brings goes back.
// The person's answer on the glass, while it is ASK: 0, or -errno, with the
// sign-in FAILED and taken back. moy_token_yes answers 1 where a typed token
// of that name stayed in the flash (moy_vault_grant_yes).
int moy_token_yes(void);
void moy_token_no(void);
// While `on`, the app's sign-in `name` has an access token: moy_token_state
// says how far it is. One a WebSocket was refused with goes, and another is
// asked for. (A request's 401 says no such thing: a server answers one to what
// an administrator alone may ask.)
int moy_token_want(const char *app, const char *name, int on);
int moy_token_state(const char *app, const char *name);
// The app's sign-in is taken back from now on (its row is PENDING): 0, or -errno.
int moy_token_out(const char *app, const char *name);
// What nobody said yes to, or signed out of, forgotten with its server unasked
// (the person gave up on it): 0, or -errno (EACCES for one that still stands).
int moy_token_forget(const char *app, const char *name);
// Sign-in `i` below MOY_VAULT_GRANTS for the glass: "<1 waits to be taken back,
// 2 stands>\t<app>\t<name>\t<address>", or "" for none and for the one asked
// about now. Good until the next text.
const char *moy_token_line(int i);
// The address of a server that was given up, or has not answered yet, about a
// token no row holds, once: 1, else 0.
int moy_token_left(char *out, size_t cap);
// A text for the glass, "" for none, good until the next call.
enum { MOY_TOKEN_THOME = 0,             // the address looked at, once it is HOME
       MOY_TOKEN_TURL,                  // the phone's address, for the QR code
       MOY_TOKEN_TUSER,                 // moy_token_user
       MOY_TOKEN_TLEFT };               // moy_token_left, and it is told
const char *moy_token_text(int what);
// The sign-in's phone at the address looked at: moy_signin_start at `here`,
// 0 or -errno.
int moy_token_phone(const char *here);
// What is under way goes a step on: every pass of the console's loop, or a few
// a second. 1 while there is something to do.
int moy_token_tick(void);
// All of it forgotten, the vault's rows as they are (a test).
void moy_token_reset(void);

#endif // MOY_NO_SIGNIN

#endif // MOY_TOKEN_H
