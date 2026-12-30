// moy_vault: an app's secrets, each ONE header line (`Authorization: Bearer
// ...`) the app gives once and never reads back (moybyte.secret_set). A request
// names it, and moy_fetch puts it on that request's wire where the request goes
// to the address the secret was given for: scheme, host and port, all three.
//
// WHERE: the board's own NVS, the flash partition its settings sit in, with
// the store on a card or without. So a card pulled out, a backup, the web sync
// and the store's files hold none, and neither does a log or a crash record:
// no call here answers a line's text but moy_vault_line, whose one caller is
// moy_fetch_secret: a request's line, or the value a WebSocket's first message
// carries (moy_sock.h), each copy wiped once it is sent. NVS is not encrypted: who
// holds the board and a cable reads it, and so can a Python app, which runs in
// the shell's one VM (docs/os_2026-11/threat_model.md).
// The host and the unix port keep them in RAM, gone with the process. A board
// without the widget toolkit runs no window that could ask its person for one,
// so its image leaves the vault out (MOY_NO_VAULT, micropython.cmake): none is
// kept and a request that names one is refused.
//
// THE TABLES are read from NVS once, by moy_vault_load, on the kernel's start:
// a request is made on tasks whose stack is PSRAM, where flash cannot be read.
// A write is the VM's task's (moy_vault_set, _forget, the grants'), whose stack is internal.

//
// A GRANT is what a person's sign-in on their phone gave the console
// (moy_signin.h): the refresh token, the client id it was asked under, the
// server's address, and the app and the name it is for. It is the console's
// row alone: no call an app has reads it, writes it, or says that it is here,
// and an app's secret can't take its name. It is kept
// PENDING from before the person is asked "Yes?" on the glass, and ACTIVE from
// their yes. A pending one is of no use to the app; it is there to be taken
// back at the server, also after the power went, and one whose app was removed
// is pending again for that. The access token made from it is kept in RAM alone, for
// as long as the server said, and goes where a secret does: a request or a
// socket of that app that names it, to that scheme, host and port.

#ifndef MOY_VAULT_H
#define MOY_VAULT_H

#include <stddef.h>
#include <stdint.h>

#define MOY_VAULT_MAX 8             // secrets on one console, every app's
#define MOY_VAULT_NAME 33           // a name's room: 1 to 32 of a-z 0-9 _ -, not "-" alone
#define MOY_VAULT_LINE_MAX 512u     // a line's bytes
#define MOY_VAULT_GRANTS 2          // sign-ins on one console, every app's
#define MOY_VAULT_ADDRESS 144       // scheme, host and port as a grant answers them: "http://host:port"
#define MOY_VAULT_TOKEN 385         // a refresh token's room, an access token's
#define MOY_VAULT_CLIENT 80
#define MOY_VAULT_CODES 4           // apps whose scripts are known
#define MOY_VAULT_FREE 126u         // the NVS entries (32 bytes each) a write leaves: a page

// -errno, Linux's numbers.
#define MOY_VAULT_EIO 5
#define MOY_VAULT_ENOMEM 12
#define MOY_VAULT_ENOENT 2
#define MOY_VAULT_EACCES 13
#define MOY_VAULT_EEXIST 17
#define MOY_VAULT_EINVAL 22
#define MOY_VAULT_ENOSPC 28
#define MOY_VAULT_ENOSYS 38

#ifndef MOY_NO_VAULT
// App `app`'s secret `name` for `address` ("http://host:port", the port its
// scheme's where none is named, no path) made or replaced: 0, or -errno
// (EINVAL for a name, an address or a line it refuses, ENOSPC with
// MOY_VAULT_MAX kept or too little of NVS left, EACCES for an active grant's
// name). An empty line forgets it.
int moy_vault_set(const char *app, const char *name, const char *address, const char *line);
// 1 where the app keeps a secret of that name, else 0.
int moy_vault_has(const char *app, const char *name);
// Every secret of `app` forgotten, its grants pending: how many, or the first
// -errno, all of them tried. A grant the flash will not keep as pending goes.
int moy_vault_forget(const char *app);
// The line of `app`'s secret `name`, ended by CRLF and a NUL, where `url` goes
// to its address: its bytes, or 0 for none such. A grant's goes to a process
// whose scripts are `known` alone (moy_proof.h). `out` holds
// MOY_VAULT_LINE_MAX + 3; `*lent` (NULL: unasked) is which access token it was,
// for moy_vault_refused, 0 for a typed secret. For moy_fetch alone.
size_t moy_vault_line(const char *app, const char *name, const char *url, int known, char *out,
                      uint32_t *lent);
// The server took back the access token `lent` was. From any task.
void moy_vault_refused(uint32_t lent);
// 1, once, where that was grant `i`'s and no other has come since.
int moy_vault_was_refused(int i);
// The grants, the console's calls alone, on the VM's task: they read the rows
// they change without the lock. A new one, PENDING: 0, or -errno (EEXIST where
// the app has an active one of that name, ENOSPC with MOY_VAULT_GRANTS kept).
// It takes the place of a pending one of that name, which its caller has tried
// to take back at the server once before: a server that is gone for good keeps
// no row here. Another app's in the way is dropped the same, and the person is
// told what the server still holds.
int moy_vault_grant(const char *app, const char *name, const char *address, const char *client,
                    const char *refresh);
// The person said yes: ACTIVE, and the app's secret of that name forgotten: 0,
// 1 where the flash kept that secret (never sent while the grant is there, and
// tried again before the grant goes and at the next boot), or -errno.
int moy_vault_grant_yes(const char *app, const char *name);
// The refresh token the server gave in place of the last, kept before it is used.
int moy_vault_grant_turn(const char *app, const char *name, const char *refresh);
// PENDING again, to be taken back at the server, and what it shadowed gone as
// for moy_vault_grant_drop: 0, or -errno, ACTIVE as it was.
int moy_vault_grant_back(const char *app, const char *name);
// Gone: 0, or -errno, ACTIVE as it was where a secret it shadowed would come back.
int moy_vault_grant_drop(const char *app, const char *name);
enum { MOY_VAULT_NONE = 0, MOY_VAULT_PENDING, MOY_VAULT_ACTIVE };
typedef struct {
    char app[65], name[MOY_VAULT_NAME], address[MOY_VAULT_ADDRESS], client[MOY_VAULT_CLIENT],
        refresh[MOY_VAULT_TOKEN];
} moy_vault_grant_t;
// Grant `i` below MOY_VAULT_GRANTS: its state, and what it is into `out`,
// which the caller wipes.
int moy_vault_grant_at(int i, moy_vault_grant_t *out);
// An ACTIVE one's access token, good for `ms` from now (at most a day): 0, or
// -errno. "" takes it away.
int moy_vault_access(const char *app, const char *name, const char *token, uint32_t ms);
// THE SCRIPTS an app may use a grant with (moy_proof.h): `sums` theirs, one
// after the other. CHECKED ones come from a signed index at the app's install,
// before its files land, and stand beside those of the last MOY_VAULT_VERSIONS
// - 1 versions until moy_vault_code_settle: an update cut anywhere, tried again
// or followed by another leaves the version on the shelf known, and the copy
// that runs while it lands. SAID_YES ones are those of an app nobody checked,
// from a person's yes, alone. 0, or -errno (ENOSPC with every row an app's that
// has a grant, or too little of NVS left).
#define MOY_VAULT_VERSIONS 3
enum { MOY_VAULT_SAID_YES = 1, MOY_VAULT_CHECKED };
int moy_vault_code_put(const char *app, int kind, const char *sums);
// 1 where every one of `sums` is in the last ones put, else 0.
int moy_vault_code_newest(const char *app, const char *sums);
// The last ones put stand alone from here: 0, or -errno. For a start that found
// them on the shelf.
int moy_vault_code_settle(const char *app);
// The kind of `app`'s row, 0 for none.
int moy_vault_code_kind(const char *app);
// The app's row gone: 0 (none too), or -errno.
int moy_vault_code_drop(const char *app);
// That where every one of `sums` is in one version of it, else 0.
int moy_vault_code_of(const char *app, const char *sums);
// THE HOUSE (moy_house.h): the key app `app` paired the console by and where
// the house is, both "" where it has not. 1 for its own, 0 where nobody
// paired, -1 for another app's. The console's, as a grant is: no call an app
// has answers the key. An empty key forgets the pairing, whoever's it is.
int moy_vault_house(const char *app, char *key, size_t kn, char *at, size_t an);
int moy_vault_house_set(const char *app, const char *key, const char *at);
// The tables read from NVS; idempotent.
void moy_vault_load(void);
// The tables emptied, NVS left alone (a test).
void moy_vault_reset(void);
#else
static inline int moy_vault_set(const char *app, const char *name, const char *address, const char *line) {
    (void)app, (void)name, (void)address, (void)line;
    return -MOY_VAULT_ENOSYS;
}
static inline int moy_vault_has(const char *app, const char *name) {
    (void)app, (void)name;
    return 0;
}
static inline int moy_vault_forget(const char *app) {
    (void)app;
    return 0;
}
static inline void moy_vault_refused(uint32_t lent) {
    (void)lent;
}
static inline size_t moy_vault_line(const char *app, const char *name, const char *url, int known, char *out,
                                    uint32_t *lent) {
    (void)lent;
    (void)app, (void)name, (void)url, (void)known, (void)out;
    return 0;
}
static inline int moy_vault_house(const char *app, char *key, size_t kn, char *at, size_t an) {
    (void)app, (void)kn, (void)an;
    key[0] = at[0] = '\0';
    return 0;
}
static inline int moy_vault_house_set(const char *app, const char *key, const char *at) {
    (void)app, (void)key, (void)at;
    return -MOY_VAULT_ENOSYS;
}
static inline void moy_vault_reset(void) {
}
#endif

#endif // MOY_VAULT_H
