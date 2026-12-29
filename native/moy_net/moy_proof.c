// moy_proof.h

#include "moy_cold.h"
#include <string.h>

#include "moy_evq.h"
#include "moy_net.h"
#include "moy_proof.h"
#include "moy_seal.h"
#include "moy_vault.h"

#ifndef MOY_NO_VAULT
#include "moy_sha256.h"

#pragma weak moy_evq_app
#pragma weak moy_evq_has

typedef struct {
    uint32_t pid;
    uint8_t n, lost;
    char sums[MOY_PROOF_TEXT];
} seen_t;

struct moy_proof_read {
    uint32_t pid;
    moy_sha256_t c;
};

static seen_t *s_seen[MOY_PROOF_PIDS];
static uint8_t s_dev;

#include "moy_lease.h"
#pragma weak moy_lease_lock
#pragma weak moy_lease_unlock

static void lock(void) {
    if (moy_lease_lock != NULL) {
        moy_lease_lock();
    }
}

static void unlock(void) {
    if (moy_lease_unlock != NULL) {
        moy_lease_unlock();
    }
}

static seen_t *seen(uint32_t pid) {
    for (int i = 0; i < MOY_PROOF_PIDS; i++) {
        if (s_seen[i] != NULL && s_seen[i]->pid == pid) {
            return s_seen[i];
        }
    }
    return NULL;
}

int moy_proof_watch(uint32_t pid) {
    seen_t *s = moy_net_alloc(sizeof *s), *was = NULL;
    if (s == NULL) {
        return -MOY_VAULT_ENOMEM;
    }
    memset(s, 0, sizeof *s);
    s->pid = pid;
    int at = -1;
    for (int i = 0; i < MOY_PROOF_PIDS; i++) {
        if (s_seen[i] != NULL && s_seen[i]->pid == pid) {
            at = i;
            break;
        }
        if (at < 0 && (s_seen[i] == NULL || moy_evq_has == NULL || !moy_evq_has(s_seen[i]->pid))) {
            at = i;                         // free, or a process's that is gone
        }
    }
    if (at < 0) {
        moy_net_free(s);
        return -MOY_VAULT_ENOMEM;
    }
    lock();
    was = s_seen[at];
    s_seen[at] = s;
    unlock();
    moy_net_free(was);
    return 0;
}

void moy_proof_lost(uint32_t pid) {
    lock();
    seen_t *s = seen(pid);
    if (s != NULL) {
        s->lost = 1;
    }
    unlock();
}

moy_proof_read_t *moy_proof_open(uint32_t pid) {
    if (pid == 0u || seen(pid) == NULL) {
        return NULL;
    }
    moy_proof_read_t *r = moy_net_alloc(sizeof *r);
    if (r == NULL) {
        moy_proof_lost(pid);
        return NULL;
    }
    r->pid = pid;
    moy_sha256_init(&r->c);
    return r;
}

void moy_proof_add(moy_proof_read_t *r, const void *p, size_t n) {
    if (r != NULL) {
        moy_sha256_update(&r->c, p, n);
    }
}

void moy_proof_close(moy_proof_read_t *r) {
    static const char B64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    uint8_t sha[32];
    char text[MOY_PROOF_SUM];
    if (r == NULL) {
        return;
    }
    moy_sha256_final(&r->c, sha);
    for (int i = 0, k = 0; k < MOY_PROOF_SUM; i += 3, k += 4) {
        uint32_t v = (uint32_t)sha[i] << 16 | (uint32_t)sha[i + 1] << 8 | sha[i + 2];
        for (int j = 0; j < 4; j++) {
            text[k + j] = B64[v >> (18 - 6 * j) & 63u];
        }
    }
    lock();
    seen_t *s = seen(r->pid);
    if (s != NULL) {
        int have = 0;                       // a service started again reads the same ones
        for (int i = 0; i < s->n && !have; i++) {
            have = memcmp(s->sums + i * MOY_PROOF_SUM, text, sizeof text) == 0;
        }
        if (!have && s->n == MOY_PROOF_SCRIPTS) {
            s->lost = 1;
        } else if (!have) {
            memcpy(s->sums + s->n * MOY_PROOF_SUM, text, sizeof text);
            s->n++;
        }
    }
    unlock();
    moy_net_free(r);
}

size_t moy_proof_sums(uint32_t pid, char out[MOY_PROOF_TEXT]) {
    size_t n = 0;
    lock();
    seen_t *s = seen(pid);
    if (s != NULL && !s->lost) {
        n = (size_t)s->n * MOY_PROOF_SUM;
        memcpy(out, s->sums, n);
    }
    unlock();
    out[n] = '\0';
    return n;
}

const char *moy_proof_text(uint32_t pid) {
    static char *text;                      // made at the first call, kept
    if (text == NULL && (text = moy_net_alloc_lasting(MOY_PROOF_TEXT)) == NULL) {
        return "";                          // as for a program nothing was read of
    }
    moy_proof_sums(pid, text);
    return text;
}

int moy_proof_of(uint32_t pid) {
    char sums[MOY_PROOF_TEXT];
    const char *app = moy_evq_app != NULL ? moy_evq_app(pid) : NULL;
    if (app == NULL || moy_proof_sums(pid, sums) == 0) {
        return MOY_PROOF_NONE;
    }
    int kind = moy_vault_code_of(app, sums);
    return kind == MOY_VAULT_CHECKED ? MOY_PROOF_CHECKED : kind == MOY_VAULT_SAID_YES ? MOY_PROOF_YES : MOY_PROOF_OTHER;
}

void moy_proof_dev(int on) {
    s_dev = on != 0;
}

int moy_proof_ok(uint32_t pid) {
    int st = moy_proof_of(pid);
    return st == MOY_PROOF_CHECKED || (st == MOY_PROOF_YES && s_dev);
}
#endif
