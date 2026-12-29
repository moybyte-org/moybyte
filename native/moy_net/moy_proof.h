// Which program a process runs, by its bytes: what an app's use of a sign-in
// hangs on (moy_vault.h's grants).
//
// The shell has a process watched before it loads (moy_proof_watch), and the
// loaders add each of its cart's scripts as they read it: the very bytes the
// Lua state gets, out of the folder or the code area, a window's
// (native/moycore/moycore_lua.c) and a service's (moycore_svc.c). Whenever the
// process names a sign-in, its scripts are looked up among the ones kept for
// its app in the console's flash (moy_vault_code_put): those of the version a
// signed index listed, put there by its install, or, for an app nobody has
// checked, those a person said yes to. One script that is not among them, and
// the app has no sign-in while it runs on. A module that replaces another, or
// one more than there was, is such a script. An unchecked app's count only
// while Developer access is on.
//
// The manifest, the config, the saves and an app's pictures are not looked at:
// a manifest that was changed can leave a script out or load them in another
// order, never add one. A Python app shares the console's own VM and a
// compiled one's modules are not watched, so neither is ever signed in; what a
// Python cart with full access can do besides is
// docs/os_2026-11/threat_model.md's.

#ifndef MOY_PROOF_H
#define MOY_PROOF_H

#include <stddef.h>
#include <stdint.h>

#define MOY_PROOF_SUM 16            // a script's sum as text: base64 of its SHA-256's first 12 bytes
#define MOY_PROOF_SCRIPTS 24        // a process's scripts: moy_play.h's MOY_PLAY_SCRIPTS
#define MOY_PROOF_TEXT (MOY_PROOF_SUM * MOY_PROOF_SCRIPTS + 1)
#define MOY_PROOF_PIDS 6

// Process `pid` watched from here, nothing read yet: 0, or -errno (ENOMEM).
int moy_proof_watch(uint32_t pid);
// What `pid` runs is no script of a folder: nothing it runs is known.
void moy_proof_lost(uint32_t pid);

// A script of `pid`'s being read: NULL for a process nobody watches.
typedef struct moy_proof_read moy_proof_read_t;
moy_proof_read_t *moy_proof_open(uint32_t pid);
void moy_proof_add(moy_proof_read_t *r, const void *p, size_t n);
void moy_proof_close(moy_proof_read_t *r);

// The sums of what `pid` has loaded, one after the other: their bytes, 0 for none known.
size_t moy_proof_sums(uint32_t pid, char out[MOY_PROOF_TEXT]);
const char *moy_proof_text(uint32_t pid);       // the same, good until the next call (the VM's task)

enum {
    MOY_PROOF_NONE = 0,             // not watched, or not known
    MOY_PROOF_OTHER,                // not the app the console holds, or it holds none
    MOY_PROOF_YES,                  // the one a person said yes to, that nobody has checked
    MOY_PROOF_CHECKED,              // the one a signed index listed
};
int moy_proof_of(uint32_t pid);
// Developer access, as Settings has it.
void moy_proof_dev(int on);
// Whether `pid` may use its app's sign-ins now.
#ifndef MOY_NO_VAULT
int moy_proof_ok(uint32_t pid);
#else
static inline int moy_proof_ok(uint32_t pid) {      // an image with no vault holds none
    (void)pid;
    return 0;
}
#endif

#endif // MOY_PROOF_H
