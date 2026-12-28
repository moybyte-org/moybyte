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
// THE TABLE is read from NVS once, by moy_vault_load, on the kernel's start:
// a request is made on tasks whose stack is PSRAM, where flash cannot be read.
// A write is the VM's task's (moy_vault_set, _forget), whose stack is internal.

#ifndef MOY_VAULT_H
#define MOY_VAULT_H

#include <stddef.h>
#include <stdint.h>

#define MOY_VAULT_MAX 8             // secrets on one console, every app's
#define MOY_VAULT_NAME 33           // a name's room: 1 to 32 of a-z 0-9 _ -, not "-" alone
#define MOY_VAULT_LINE_MAX 512u     // a line's bytes
#define MOY_VAULT_FREE 126u         // the NVS entries (32 bytes each) a write leaves: a page

// -errno, Linux's numbers.
#define MOY_VAULT_EIO 5
#define MOY_VAULT_ENOMEM 12
#define MOY_VAULT_EINVAL 22
#define MOY_VAULT_ENOSPC 28
#define MOY_VAULT_ENOSYS 38

#ifndef MOY_NO_VAULT
// App `app`'s secret `name` for `address` ("http://host:port", the port its
// scheme's where none is named, no path) made or replaced: 0, or -errno
// (EINVAL for a name, an address or a line it refuses, ENOSPC with
// MOY_VAULT_MAX kept or too little of NVS left). An empty line forgets it.
int moy_vault_set(const char *app, const char *name, const char *address, const char *line);
// 1 where the app keeps a secret of that name, else 0.
int moy_vault_has(const char *app, const char *name);
// Every secret of `app` forgotten: how many, or -errno.
int moy_vault_forget(const char *app);
// The line of `app`'s secret `name`, ended by CRLF and a NUL, where `url` goes
// to its address: its bytes, or 0 for none such. `out` holds
// MOY_VAULT_LINE_MAX + 3. For moy_fetch alone.
size_t moy_vault_line(const char *app, const char *name, const char *url, char *out);
// The table read from NVS; idempotent.
void moy_vault_load(void);
// The table emptied, NVS left alone (a test).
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
static inline size_t moy_vault_line(const char *app, const char *name, const char *url, char *out) {
    (void)app, (void)name, (void)url, (void)out;
    return 0;
}
static inline void moy_vault_reset(void) {
}
#endif

#endif // MOY_VAULT_H
