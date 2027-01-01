// The app ABI's kernel half (moy_app.h has the contract).

#include <stdbool.h>
#include <string.h>

#include "moy_app.h"
#include "moy_codec.h"
#include "moy_crypto.h"
#include "moy_net.h"
#include "moy_route.h"

// The kernel's timers, messages and log (native/moy_kernel/moy_evq.h,
// TIMERS and THE RULE; moy_log.h): weak, for a build of the layer alone,
// where a timer, message or log row answers STALE.
#include "moy_evq.h"
#include "moy_evq_codes.h"
#pragma weak moy_evq_timer
#pragma weak moy_evq_timer_cancel
#pragma weak moy_evq_send_text
#pragma weak moy_evq_read
#pragma weak moy_evq_listen
#pragma weak moy_evq_at

// The bar's status items (native/moy_kernel/moy_status.h; its codes are this
// layer's, FULL, BAD and ABSENT): weak, for a build of the layer alone, where
// a status row answers STALE.
#include "moy_status.h"
#pragma weak moy_status_add
#pragma weak moy_status_show
#pragma weak moy_status_remove

// The queue in front of the notifications and the achievements process
// (native/moy_kernel/moy_notes.h; its codes are moy_evq's, this layer's
// STALE, FULL and DENIED): weak, for a build of the layer alone, where a
// notify, award or progress row answers STALE.
#include "moy_notes.h"
#pragma weak moy_notes_post
#pragma weak moy_notes_award
#pragma weak moy_notes_progress

// The items handed to processes (native/moy_kernel/moy_items.h): weak, for a
// build of the layer alone, where an item row is the door's.
#include "moy_items.h"
#pragma weak moy_items_get
#include "moy_log.h"
#pragma weak moy_log_write

// A compiled program's device handles (native/moy_kernel/moy_dev.h): weak,
// for a build of the layer alone, where every one is the door's Python half's.
#include "moy_dev.h"
#pragma weak moy_dev_open
#pragma weak moy_dev_close
#pragma weak moy_dev_read
#pragma weak moy_dev_write
#pragma weak moy_dev_xfer
#pragma weak moy_dev_set
#pragma weak moy_dev_get
#pragma weak moy_dev_perm_bit
#define DEV_PASS (-1000)            // moy_dev.h's MOY_DEV_PASS

// What a service has with no VM: the clock's state (native/moy_net/moy_net.h),
// whether a VM runs (native/moy_kernel/moy_vmq.h), and the store's files (an
// app's keys and its prefs file, native/moy_store): weak, for a build of the
// layer alone, where the console's Python answers.
#pragma weak moy_clock_state
#include "moy_fs.h"
#include "moy_vmq.h"
#pragma weak moy_vmq_vm_up
#if __has_include("moy_files.h")
#include "moy_files.h"
#else
size_t moy_files_key(const uint8_t *path, size_t n, char *out, size_t cap);
#endif
#pragma weak moy_files_key
#pragma weak moy_buf_free
#pragma weak moy_fs_read_file
#pragma weak moy_fs_exists
#pragma weak moy_fs_mkdir
#if __has_include("moy_save.h")
#include "moy_save.h"
#else
int moy_save_file_rest(const char *path, const char *data, size_t n, uint32_t rest);
#endif
#pragma weak moy_save_file_rest
#if __has_include("moy_vol.h")
#include "moy_vol.h"
#else
int moy_vol_gate_enter(const char *path);
void moy_vol_gate_leave(int entered);
#endif
#pragma weak moy_vol_gate_enter
#pragma weak moy_vol_gate_leave

// What a row answers for an event queue's code (moy_evq_codes.h).
static int32_t evq_answer(int rc) {
    switch (rc) {
        case MOY_EVQ_OK:
            return 0;
#define X(code, eno, app) case MOY_EVQ_##code: return -MOY_APP_##app;
        MOY_EVQ_CODES(X)
#undef X
        default:
            return -MOY_APP_STALE;
    }
}
#define LOG_INFO 6
#define LOG_LEVELS 8
#define LOG_TEXT_MAX 2048u

struct moy_app {
    const moy_htab_mem_t *mem;
    moy_htab_t *grants;
    moy_prefs_t *prefs;
    uint32_t damage;            // MOY_DAMAGE_* bits
    uint8_t clip_kind;
    uint32_t clip_seq;
    uint32_t clip_len;
    char *clip;                 // MOY_APP_CLIP_MAX bytes, made at the first put
                                // (a board with no PSRAM holds none it never uses)
    const moy_input_ptr_t *ptr; // the pointer the surface rows read, or NULL
    uint32_t theme_gen;         // bumped by every write of the look
    int32_t tokens[MOY_APP_TOKENS];
    int32_t near[MOY_APP_TOKENS];   // each role's nearest MOY64 index: a RUN grant's
    uint8_t name_len, variant_len;
    char name[MOY_APP_NAME_MAX + 1];
    char variant[MOY_APP_NAME_MAX + 1];
    const moy_uf_ops_t *uf;     // the user-files layer the store rows reach, or NULL
    uint8_t readable, writable;
    uint32_t prefs_owed;        // prefs written off the VM's task, not yet saved
    moy_app_no_vm_t left;       // what the console left for a time with no VM
    uint32_t sessions;          // files sessions open
    uint32_t copy_gen;
    char root[MOY_APP_ROOT_MAX + 1];
    uint32_t counts[MOY_ROW_N];
    uint32_t seq;               // the seqlock: odd while the look or the clipboard is written
    uint32_t sn;                // this state's serial (moy_app_run_t)
    moy_app_run_t stopped;      // the run a VM stop carries, or none
    moy_appabi_t *next;         // the states made and not freed
};

// The kernel's writer lock (native/moy_kernel/moy_lock.h): weak, for a build
// of the layer alone, whose one task needs none.
#include "moy_lock.h"
#pragma weak moy_lock_take
#pragma weak moy_lock_give

// The seqlock's writer half, around every write of the look and the
// clipboard: one writer at a time under the kernel's writer lock, the shell's
// on the VM's task and a compiled program's clipboard write on its own.
static void seq_open(moy_appabi_t *a) {
    if (moy_lock_take != NULL) {
        moy_lock_take();
    }
    __atomic_store_n(&a->seq, a->seq + 1u, __ATOMIC_RELAXED);
    __atomic_thread_fence(__ATOMIC_RELEASE);
}

static void seq_close(moy_appabi_t *a) {
    __atomic_store_n(&a->seq, a->seq + 1u, __ATOMIC_RELEASE);
    if (moy_lock_give != NULL) {
        moy_lock_give();
    }
}

// A store row's state is its task's: the gate it holds (-1 for none) and the
// errno value of its last IO answer, which the caller reads after the row.
static _Thread_local int t_gated = -1;
static _Thread_local int t_why;

// The VM's task (native/moy_store's binding says, where the image has it;
// else the task that bound the door, the host's console): a prefs write
// made there is saved at once, through the rows' saver, which is Python's.
#if __has_include("moy_vol.h")
#include "moy_vol.h"
#else
int moy_store_on_vm(void);
uintptr_t moy_store_me(void);
#endif
#pragma weak moy_store_on_vm
#pragma weak moy_store_me
static uintptr_t s_door_who;
static int on_vm(void);

uint32_t moy_app_seq_begin(const moy_appabi_t *a) {
    return __atomic_load_n(&a->seq, __ATOMIC_ACQUIRE);
}

int moy_app_seq_end(const moy_appabi_t *a, uint32_t s) {
    __atomic_thread_fence(__ATOMIC_ACQUIRE);
    return __atomic_load_n(&a->seq, __ATOMIC_RELAXED) == s;
}

static const char *const ROLE_NAMES[MOY_ROLE_N] = MOY_ROLE_NAMES;

static const char *const ROW_NAMES[MOY_ROW_N] = MOY_ROW_NAMES;

// The token vocabulary: the base keys, the semantic roles, the bar's and the
// chrome's (docs/theme_and_shell_2026-11.md §3.1), in role-id order.
static const char *const TOKEN_NAMES[MOY_APP_TOKENS] = {
    "panel", "edge", "title", "title_ink", "accent", "hilite", "dim",
    "desktop", "desktop_pattern", "surface", "surface_alt", "ink", "ink_dim",
    "border", "selection", "selection_ink", "focus", "play", "author", "danger",
    "surface_light", "bar", "bar_edge", "bar_light", "chrome_ink",
    "chrome_ink_dim", "title_active", "title_inactive", "shade_hi", "shade_lo",
    "shade_dark", "ink_accent", "band_light", "value", "value_ink",
    "sunk", "lcd", "lcd_ink",
};
#define TOKEN_SURFACE_LIGHT 20
#define TOKEN_BAR_LIGHT 23
#define TOKEN_BAND_LIGHT 32

// The shared folders a grant is made for, each by its name and its own kind;
// then the kinds in each (moy_store_base.FILE_KIND_DIRS). `downloads` is in
// none, so a grant made for a folder never reaches it
// (tests/test_files_app.py, test_no_folder_grant_reaches_downloads).
static const char *const FOLDER_NAMES[MOY_APP_KINDS] = {
    "documents", "pictures", "music", "recordings", "roms",
};
static const char *const KIND_NAMES[MOY_APP_KINDS] = {
    "docs", "drawings", "music", "recordings", "roms",
};
static const struct { const char *kind; int8_t folder; } KIND_FOLDERS[] = {
    { "docs", 0 }, { "stories", 0 }, { "drawings", 1 }, { "sprites", 1 },
    { "music", 2 }, { "recordings", 3 }, { "roms", 4 },
};

// The allowlist: a role absent here is never granted.
static const struct { const char *perm; int role; } PERMS[] = MOY_APP_PERMS;
#define NPERMS (sizeof(PERMS) / sizeof(PERMS[0]))

// -- the state ---------------------------------------------------------------------

// The states made and not freed, which a run's copy is checked against before
// its pointer is read, and the serial the next one is made with.
static moy_appabi_t *s_states;
static uint32_t s_serial;

moy_appabi_t *moy_app_new(const moy_htab_mem_t *mem, moy_prefs_t *prefs) {
    moy_appabi_t *a = mem->alloc(sizeof(moy_appabi_t));
    if (a == NULL) {
        return NULL;
    }
    memset(a, 0, sizeof(*a));
    a->mem = mem;
    a->prefs = prefs;
    for (uint32_t i = 0; i < MOY_APP_TOKENS; i++) {
        a->tokens[i] = a->near[i] = MOY_TOKEN_ABSENT;
    }
    a->grants = moy_htab_new(mem, MOY_KIND_GRANT, MOY_GRANT_SLOTS, sizeof(moy_grant_t));
    if (a->grants == NULL) {
        moy_app_free(a);
        return NULL;
    }
    a->sn = ++s_serial != 0u ? s_serial : ++s_serial;
    a->next = s_states;
    s_states = a;
    return a;
}

void moy_app_free(moy_appabi_t *a) {
    if (a == NULL) {
        return;
    }
    for (moy_appabi_t **p = &s_states; *p != NULL; p = &(*p)->next) {
        if (*p == a) {
            *p = a->next;
            break;
        }
    }
    moy_htab_free(a->grants);
    if (a->clip != NULL) {
        a->mem->release(a->clip, MOY_APP_CLIP_MAX);
    }
    a->mem->release(a, sizeof(moy_appabi_t));
}

static moy_appabi_t *s_kernel;

moy_appabi_t *moy_app_kernel(const moy_htab_mem_t *mem) {
    if (s_kernel != NULL || mem == NULL) {
        return s_kernel;
    }
    const moy_spine_kernel_t *k = moy_spine_kernel(mem);
    if (k == NULL) {
        return NULL;
    }
    s_kernel = moy_app_new(mem, k->prefs);
    return s_kernel;
}

void moy_app_vm_stop(void) {
    if (s_kernel != NULL) {
        s_kernel->ptr = NULL;
    }
}

uint32_t moy_app_kernel_grants(void) {
    return s_kernel != NULL ? moy_app_grants(s_kernel) : 0u;
}

void moy_app_run_make(moy_appabi_t *a, uint32_t g, uint32_t roles, moy_app_run_t *r) {
    r->a = g != 0u ? a : NULL;
    r->sn = r->a != NULL ? a->sn : 0u;
    r->g = r->a != NULL ? g : 0u;
    r->roles = r->a != NULL ? roles : 0u;
}

int moy_app_run_live(const moy_app_run_t *r) {
    if (r == NULL || r->a == NULL || r->g == 0u) {
        return 0;
    }
    for (const moy_appabi_t *s = s_states; s != NULL; s = s->next) {
        if (s == r->a) {
            return s->sn == r->sn;
        }
    }
    return 0;
}

void moy_app_stop_hold(moy_appabi_t *a, const moy_app_run_t *r) {
    if (r != NULL && r->a == a) {
        a->stopped = *r;
    } else {
        memset(&a->stopped, 0, sizeof(a->stopped));
    }
}

const moy_app_run_t *moy_app_stopped(void) {
    return s_kernel != NULL && moy_app_run_live(&s_kernel->stopped) ? &s_kernel->stopped
                                                                   : NULL;
}

static bool kept(uint32_t owner, const uint32_t *keep, size_t n) {
    for (size_t i = 0; i < n; i++) {
        if (keep[i] != 0u && keep[i] == owner) {
            return true;
        }
    }
    return false;
}

// Every RUN grant ended but those `keep`'s pids own: the runs and services
// that held them were the stopped VM's.
static void runs_end(moy_appabi_t *a, const uint32_t *keep, size_t n) {
    for (uint32_t s = 0; s < moy_htab_slots(a->grants); s++) {
        uint32_t h = moy_htab_at(a->grants, s);
        const moy_grant_t *g;
        if (h != 0u && moy_app_grant_get(a, h, &g) == MOY_APP_OK
            && g->cls == MOY_GRANT_RUN && !kept(g->owner, keep, n)) {
            moy_htab_release(a->grants, h);
        }
    }
    memset(&a->stopped, 0, sizeof(a->stopped));
}

void moy_app_stop_end(moy_appabi_t *a, const uint32_t *keep, size_t n) {
    runs_end(a, keep, n);
}

void moy_app_fresh(moy_appabi_t *a) {
    runs_end(a, NULL, 0);
    a->damage = 0u;
    seq_open(a);
    a->clip_kind = MOY_CLIP_EMPTY;
    a->clip_len = 0u;
    seq_close(a);
    a->sessions = 0u;
}

// -- the grants ----------------------------------------------------------------------

static moy_grant_t *grant_row(const moy_appabi_t *a, uint32_t h) {
    void *row = NULL;
    if (moy_htab_get(a->grants, h, &row) != MOY_HTAB_OK) {
        return NULL;
    }
    return row;
}

int moy_app_grant_get(const moy_appabi_t *a, uint32_t h, const moy_grant_t **g) {
    moy_grant_t *row = grant_row(a, h);
    if (row == NULL) {
        return MOY_APP_STALE;
    }
    *g = row;
    return MOY_APP_OK;
}

uint32_t moy_app_grants(const moy_appabi_t *a) {
    return moy_htab_count(a->grants);
}

int moy_app_grant(moy_appabi_t *a, const char *id, size_t n, uint8_t cls,
                  uint32_t roles, int kind, const char *ns, size_t ns_n,
                  uint32_t owner, uint32_t *h) {
    if (n == 0u || n > MOY_APP_ID_MAX || ns_n > MOY_APP_ID_MAX
        || kind < -1 || kind >= (int)MOY_APP_KINDS || cls > MOY_GRANT_RUN
        || roles >= (1u << MOY_ROLE_N)) {
        return MOY_APP_BAD;
    }
    moy_grant_t *row = NULL;
    for (uint32_t s = 0; s < moy_htab_slots(a->grants) && row == NULL; s++) {
        uint32_t at = moy_htab_at(a->grants, s);
        moy_grant_t *r = at != 0u ? grant_row(a, at) : NULL;
        if (r != NULL && r->cls == cls && r->owner == owner && r->id_len == n
            && memcmp(r->id, id, n) == 0) {
            row = r;
            *h = at;
        }
    }
    if (row == NULL) {
        void *fresh;
        int rc = moy_htab_add(a->grants, h, &fresh);
        if (rc != MOY_HTAB_OK) {
            return rc == MOY_HTAB_FULL ? MOY_APP_FULL : MOY_APP_NOMEM;
        }
        row = fresh;
        memcpy(row->id, id, n);
        row->id[n] = '\0';
        row->id_len = (uint8_t)n;
        row->cls = cls;
    }
    row->roles = roles;
    row->kind = (int8_t)kind;
    row->owner = owner;
    row->devs = 0u;
    row->folder[0] = '\0';
    memcpy(row->ns, ns, ns_n);
    row->ns[ns_n] = '\0';
    row->ns_len = (uint8_t)ns_n;
    return MOY_APP_OK;
}

int moy_app_regrant(moy_appabi_t *a, const char *id, size_t n, uint32_t roles, uint32_t svc,
                    int kind) {
    if (n == 0u || n > MOY_APP_ID_MAX || kind < -1 || kind >= (int)MOY_APP_KINDS
        || roles >= (1u << MOY_ROLE_N) || svc >= (1u << MOY_ROLE_N)) {
        return -MOY_APP_BAD;
    }
    int got = 0;
    for (uint32_t s = 0; s < moy_htab_slots(a->grants); s++) {
        uint32_t at = moy_htab_at(a->grants, s);
        moy_grant_t *r = at != 0u ? grant_row(a, at) : NULL;
        if (r == NULL || r->cls != MOY_GRANT_RUN || r->id_len != n
            || memcmp(r->id, id, n) != 0) {
            continue;
        }
        r->roles = (r->roles & (1u << MOY_ROLE_SURFACE)) != 0u ? roles | MOY_APP_RUN_BASE : svc;
        r->kind = (int8_t)kind;
        got++;
    }
    return got;
}

int moy_app_end(moy_appabi_t *a, uint32_t h) {
    return moy_htab_release(a->grants, h) == MOY_HTAB_OK ? MOY_APP_OK : MOY_APP_STALE;
}

// The grant `h`, when it is live and holds `role`; else NULL and `*rc` says why.
static const moy_grant_t *holding(const moy_appabi_t *a, uint32_t h, int role, int *rc) {
    const moy_grant_t *g = grant_row(a, h);
    if (g == NULL) {
        *rc = MOY_APP_STALE;
        return NULL;
    }
    if (((g->roles | MOY_ROLE_FLOOR) & (1u << role)) == 0u) {
        *rc = MOY_APP_DENIED;
        return NULL;
    }
    *rc = MOY_APP_OK;
    return g;
}

// -- the policy ------------------------------------------------------------------------

const char *moy_app_perm_of(int role) {
    for (size_t i = 0; i < NPERMS; i++) {
        if (PERMS[i].role == role) {
            return PERMS[i].perm;
        }
    }
    return "";
}

int moy_app_role_of(const char *perm, size_t n) {
    for (size_t i = 0; i < NPERMS; i++) {
        if (strlen(PERMS[i].perm) == n && memcmp(PERMS[i].perm, perm, n) == 0) {
            return PERMS[i].role;
        }
    }
    return -1;
}

const char *moy_app_kind_name(int kind) {
    return kind >= 0 && kind < (int)MOY_APP_KINDS ? KIND_NAMES[kind] : NULL;
}

static int name_at(const char *const *names, const char *name, size_t n) {
    for (int k = 0; k < (int)MOY_APP_KINDS; k++) {
        if (strlen(names[k]) == n && memcmp(names[k], name, n) == 0) {
            return k;
        }
    }
    return -1;
}

int moy_app_kind_of(const char *name, size_t n) {
    return name_at(KIND_NAMES, name, n);
}

const char *moy_app_folder_name(int folder) {
    return folder >= 0 && folder < (int)MOY_APP_KINDS ? FOLDER_NAMES[folder] : NULL;
}

int moy_app_folder_of(const char *name, size_t n) {
    return name_at(FOLDER_NAMES, name, n);
}

int moy_app_kind_folder(const char *kind, size_t n) {
    for (size_t i = 0; i < sizeof KIND_FOLDERS / sizeof KIND_FOLDERS[0]; i++) {
        if (strlen(KIND_FOLDERS[i].kind) == n && memcmp(KIND_FOLDERS[i].kind, kind, n) == 0) {
            return KIND_FOLDERS[i].folder;
        }
    }
    return -1;
}

void moy_app_policy_init(moy_app_policy_t *p) {
    memset(p, 0, sizeof(*p));
}

void moy_app_policy_add(moy_app_policy_t *p, const char *perm, size_t n) {
    const char *colon = memchr(perm, ':', n);
    size_t head = colon != NULL ? (size_t)(colon - perm) : n;
    int role = moy_app_role_of(perm, head);
    if (role < 0) {
        return;
    }
    if (role == MOY_ROLE_FILES) {
        // A scoped grant names its folder; an unknown folder narrows to
        // nothing, never widens to the default.
        int kind = colon == NULL ? MOY_APP_DEFAULT_KIND
                                 : moy_app_folder_of(colon + 1, n - head - 1u);
        if (kind < 0) {
            return;
        }
        for (uint8_t i = 0; i < p->nkinds; i++) {
            if (p->kinds[i] == kind) {
                return;
            }
        }
        p->kinds[p->nkinds++] = (int8_t)kind;
        return;
    }
    p->roles |= 1u << role;
}

uint32_t moy_app_policy_roles(const moy_app_policy_t *p, int *kind) {
    if (p->nkinds == 1u) {
        *kind = p->kinds[0];
        return p->roles | (1u << MOY_ROLE_FILES);
    }
    *kind = -1;
    return p->roles;
}

static size_t put(char *out, size_t cap, size_t at, const char *s) {
    while (*s != '\0') {
        if (at + 1u < cap) {
            out[at] = *s;
        }
        at++;
        s++;
    }
    return at;
}

size_t moy_app_policy_error(const moy_app_policy_t *p, char *out, size_t cap) {
    out[0] = '\0';
    if (p->nkinds < 2u) {
        return 0u;
    }
    char num[4] = { (char)('0' + p->nkinds), '\0' };
    size_t at = put(out, cap, 0u, "manifest asks for ");
    at = put(out, cap, at, num);
    at = put(out, cap, at, " file folders (");
    for (uint8_t i = 0; i < p->nkinds; i++) {
        at = put(out, cap, at, i ? ", " : "");
        at = put(out, cap, at, FOLDER_NAMES[p->kinds[i]]);
    }
    at = put(out, cap, at, ") - pick one");
    out[at < cap ? at : cap - 1u] = '\0';
    return at < cap ? at : cap - 1u;
}

size_t moy_app_id_for(const char *id, size_t id_n, const char *title,
                      size_t title_n, char *out, size_t cap) {
    size_t at = 0;
    if (id != NULL && id_n > 0u) {
        for (size_t i = 0; i < id_n; i++) {
            if (at + 1u < cap) {
                out[at++] = id[i];
            }
        }
    } else {
        if (title == NULL || title_n == 0u) {
            title = "app";
            title_n = 3u;
        }
        for (size_t i = 0; i < title_n && at + 1u < cap; i++) {
            char c = title[i];
            if (c >= 'A' && c <= 'Z') {
                out[at++] = (char)(c - 'A' + 'a');
            } else if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
                out[at++] = c;
            } else if (c == ' ' || c == '-' || c == '_') {
                out[at++] = '_';
            }
        }
        if (at == 0u) {
            at = put(out, cap, 0u, "cart");
            at = at < cap ? at : cap - 1u;
        }
    }
    out[at] = '\0';
    return at;
}

// -- damage ---------------------------------------------------------------------------

int moy_app_damage_all(moy_appabi_t *a, uint32_t g) {
    int rc;
    a->counts[MOY_ROW_DAMAGE_ALL]++;
    if (holding(a, g, MOY_ROLE_DAMAGE, &rc) != NULL) {
        a->damage |= MOY_DAMAGE_ALL;
    }
    return rc;
}

int moy_app_damage_again(moy_appabi_t *a, uint32_t g) {
    int rc;
    a->counts[MOY_ROW_DAMAGE_AGAIN]++;
    if (holding(a, g, MOY_ROLE_DAMAGE, &rc) != NULL) {
        a->damage |= MOY_DAMAGE_AGAIN;
    }
    return rc;
}

uint32_t moy_app_damage_take(moy_appabi_t *a) {
    uint32_t d = a->damage;
    a->damage = 0u;
    return d;
}

void moy_app_damage_drop(moy_appabi_t *a) {
    a->damage &= ~(uint32_t)MOY_DAMAGE_ALL;
}

// -- surface ----------------------------------------------------------------------------

uint32_t moy_app_surface_write(moy_appabi_t *a, const moy_app_surface_t *s) {
    uint32_t mask = 0u;
    for (uint32_t slot = 0; slot < moy_htab_slots(a->grants); slot++) {
        uint32_t at = moy_htab_at(a->grants, slot);
        moy_grant_t *r = at != 0u ? grant_row(a, at) : NULL;
        if (r != NULL && r->cls != MOY_GRANT_RUN && (r->roles & (1u << MOY_ROLE_SURFACE)) != 0u) {
            r->surf = *s;
            mask |= 1u << (at & 0xffu);
        }
    }
    return mask;
}

int moy_app_surface_set(moy_appabi_t *a, uint32_t g, const moy_app_surface_t *s) {
    moy_grant_t *r = grant_row(a, g);
    if (r == NULL) {
        return MOY_APP_STALE;
    }
    r->surf = *s;
    return MOY_APP_OK;
}

void moy_app_pointer_bind(moy_appabi_t *a, const moy_input_ptr_t *p) {
    a->ptr = p;
}

// The surface row of grant `g`, counted as `row`, or NULL and `*rc` says why.
static const moy_app_surface_t *surf_of(moy_appabi_t *a, uint32_t g, int row, int *rc) {
    a->counts[row]++;
    const moy_grant_t *r = holding(a, g, MOY_ROLE_SURFACE, rc);
    return r != NULL ? &r->surf : NULL;
}

int moy_app_surface_canvas(moy_appabi_t *a, uint32_t g, uint32_t *canvas) {
    int rc;
    const moy_app_surface_t *s = surf_of(a, g, MOY_ROW_SURFACE_CANVAS, &rc);
    if (s != NULL) {
        *canvas = s->canvas;
    }
    return rc;
}

int moy_app_surface_size(moy_appabi_t *a, uint32_t g, int32_t *w, int32_t *h) {
    int rc;
    const moy_app_surface_t *s = surf_of(a, g, MOY_ROW_SURFACE_SIZE, &rc);
    if (s != NULL) {
        *w = s->w;
        *h = s->h;
    }
    return rc;
}

int32_t moy_app_surface_font_scale(moy_appabi_t *a, uint32_t g) {
    int rc;
    const moy_app_surface_t *s = surf_of(a, g, MOY_ROW_SURFACE_FONT_SCALE, &rc);
    return s != NULL ? (int32_t)s->font_scale : -rc;
}

int32_t moy_app_surface_chrome_scale(moy_appabi_t *a, uint32_t g) {
    int rc;
    const moy_app_surface_t *s = surf_of(a, g, MOY_ROW_SURFACE_CHROME_SCALE, &rc);
    return s != NULL ? (int32_t)s->chrome_scale : -rc;
}

int32_t moy_app_surface_windowed(moy_appabi_t *a, uint32_t g) {
    int rc;
    const moy_app_surface_t *s = surf_of(a, g, MOY_ROW_SURFACE_WINDOWED, &rc);
    return s != NULL ? (int32_t)s->windowed : -rc;
}

int32_t moy_app_surface_bar_h(moy_appabi_t *a, uint32_t g) {
    int rc;
    const moy_app_surface_t *s = surf_of(a, g, MOY_ROW_SURFACE_BAR_H, &rc);
    return s != NULL ? s->cy : -rc;
}

int moy_app_surface_content_rect(moy_appabi_t *a, uint32_t g, int32_t out[4]) {
    int rc;
    const moy_app_surface_t *s = surf_of(a, g, MOY_ROW_SURFACE_CONTENT_RECT, &rc);
    if (s != NULL) {
        out[0] = s->cx;
        out[1] = s->cy;
        out[2] = s->cw;
        out[3] = s->ch;
    }
    return rc;
}

int moy_app_surface_pointer(moy_appabi_t *a, uint32_t g, int32_t out[5]) {
    int rc;
    const moy_app_surface_t *s = surf_of(a, g, MOY_ROW_SURFACE_POINTER, &rc);
    if (s == NULL) {
        return rc;
    }
#ifdef MOY_APP_POINTER
    const moy_input_ptr_t *p = a->ptr;
    if (p == NULL) {
        return MOY_APP_ABSENT;
    }
    out[0] = p->x - s->ox;
    out[1] = p->y - s->oy;
    out[2] = p->down ? 1 : 0;
    out[3] = p->click ? 1 : 0;
    out[4] = p->visible ? 1 : 0;
    return MOY_APP_OK;
#else
    (void)s;
    (void)out;
    return MOY_APP_ABSENT;
#endif
}

// -- theme -------------------------------------------------------------------------------

const char *moy_app_token_name(int role) {
    return role >= 0 && role < (int)MOY_APP_TOKENS ? TOKEN_NAMES[role] : NULL;
}

int moy_app_token_flag(int role) {
    return role == TOKEN_SURFACE_LIGHT || role == TOKEN_BAR_LIGHT
           || role == TOKEN_BAND_LIGHT;
}

int moy_app_token_of(const char *name, size_t n) {
    for (int i = 0; i < (int)MOY_APP_TOKENS; i++) {
        if (strlen(TOKEN_NAMES[i]) == n && memcmp(TOKEN_NAMES[i], name, n) == 0) {
            return i;
        }
    }
    return -1;
}

static void put_name(char *dst, uint8_t *len, const char *src, size_t n) {
    memcpy(dst, src, n);
    dst[n] = '\0';
    *len = (uint8_t)n;
}

int moy_app_theme_write(moy_appabi_t *a, const char *name, size_t n,
                        const char *variant, size_t vn,
                        const int32_t tokens[MOY_APP_TOKENS],
                        const int32_t near[MOY_APP_TOKENS]) {
    if (n > MOY_APP_NAME_MAX || vn > MOY_APP_NAME_MAX) {
        return MOY_APP_BAD;
    }
    seq_open(a);
    put_name(a->name, &a->name_len, name, n);
    put_name(a->variant, &a->variant_len, variant, vn);
    memcpy(a->tokens, tokens, sizeof(a->tokens));
    memcpy(a->near, near != NULL ? near : tokens, sizeof(a->near));
    a->theme_gen++;
    seq_close(a);
    return MOY_APP_OK;
}

size_t moy_app_name_read(const moy_appabi_t *a, char *out, size_t cap) {
    size_t n = a->name_len < cap ? a->name_len : cap;
    memcpy(out, a->name, n);
    return n;
}

uint32_t moy_app_theme_read(const moy_appabi_t *a, int32_t tokens[MOY_APP_TOKENS]) {
    memcpy(tokens, a->tokens, sizeof(a->tokens));
    return a->theme_gen;
}

uint32_t moy_app_theme_read_near(const moy_appabi_t *a, int32_t tokens[MOY_APP_TOKENS]) {
    memcpy(tokens, a->near, sizeof(a->near));
    return a->theme_gen;
}

int moy_app_theme_near(const moy_appabi_t *a, uint32_t g) {
    const moy_grant_t *r = grant_row(a, g);
    return r != NULL && r->cls == MOY_GRANT_RUN;
}

int moy_app_theme_colors(moy_appabi_t *a, uint32_t g, uint32_t *gen) {
    int rc;
    a->counts[MOY_ROW_THEME_COLORS]++;
    if (holding(a, g, MOY_ROLE_THEME, &rc) != NULL) {
        *gen = a->theme_gen;
    }
    return rc;
}

int moy_app_theme_token(moy_appabi_t *a, uint32_t g, int role, int32_t *v) {
    int rc;
    a->counts[MOY_ROW_THEME_TOKEN]++;
    if (holding(a, g, MOY_ROLE_THEME, &rc) == NULL) {
        return rc;
    }
    if (role < 0 || role >= (int)MOY_APP_TOKENS) {
        return MOY_APP_BAD;
    }
    const int32_t *row = moy_app_theme_near(a, g) ? a->near : a->tokens;
    if (row[role] == MOY_TOKEN_ABSENT) {
        return MOY_APP_ABSENT;
    }
    *v = row[role];
    return MOY_APP_OK;
}

int32_t moy_app_theme_gen(moy_appabi_t *a, uint32_t g) {
    int rc;
    a->counts[MOY_ROW_THEME_GEN]++;
    if (holding(a, g, MOY_ROLE_THEME, &rc) == NULL) {
        return -rc;
    }
    return (int32_t)(a->theme_gen & 0x7fffffffu);
}

int32_t moy_app_theme_light(moy_appabi_t *a, uint32_t g) {
    int rc;
    a->counts[MOY_ROW_THEME_LIGHT]++;
    if (holding(a, g, MOY_ROLE_THEME, &rc) == NULL) {
        return -rc;
    }
    int32_t v = a->tokens[TOKEN_SURFACE_LIGHT];
    return v != MOY_TOKEN_ABSENT && v != 0 ? 1 : 0;
}

// A name row: the text and its length, counted unless it is a size query
// that succeeds.
static int name_row(moy_appabi_t *a, uint32_t g, int row, const char *text,
                    size_t n, char *out, size_t cap, size_t *len) {
    int rc;
    if (holding(a, g, MOY_ROLE_THEME, &rc) == NULL) {
        a->counts[row]++;
        return rc;
    }
    a->counts[row] += out != NULL;
    if (out != NULL) {
        memcpy(out, text, n < cap ? n : cap);
    }
    *len = n;
    return MOY_APP_OK;
}

int moy_app_theme_name(moy_appabi_t *a, uint32_t g, char *out, size_t cap, size_t *len) {
    return name_row(a, g, MOY_ROW_THEME_NAME, a->name, a->name_len, out, cap, len);
}

int moy_app_theme_variant(moy_appabi_t *a, uint32_t g, char *out, size_t cap, size_t *len) {
    return name_row(a, g, MOY_ROW_THEME_VARIANT, a->variant, a->variant_len, out, cap, len);
}

// -- prefs ------------------------------------------------------------------------------

// Whether `key` (n bytes) is a key the grant's namespace may hold: not empty,
// and `<ns>_<key>`, the name a row crosses the live socket under
// (native/moy_net/moy_svc_prefs.c), at most MOY_APP_KEY_MAX bytes.
static int pref_key_ok(const moy_grant_t *g, size_t n) {
    return n > 0u && (size_t)g->ns_len + 1u + n <= MOY_APP_KEY_MAX;
}

// The grant's namespace's store (moy_settings.h, THE APPS' PREFS), made
// where `make` asks; NULL with none.
static moy_settings_t *pref_rows(moy_appabi_t *a, const moy_grant_t *g, int make) {
    return a->prefs == NULL ? NULL : moy_prefs_rows(a->prefs, g->ns, g->ns_len, make);
}

static int prefs_read(moy_appabi_t *a, uint32_t g, const char *key, size_t n,
                      char *out, size_t cap, size_t *len) {
    int rc;
    const moy_grant_t *row = holding(a, g, MOY_ROLE_PREFS, &rc);
    if (row == NULL) {
        return rc;
    }
    if (!pref_key_ok(row, n)) {
        return MOY_APP_BAD;
    }
    const char *j;
    size_t jn;
    moy_settings_lock();
    moy_settings_t *rows = pref_rows(a, row, 0);
    if (rows == NULL || !moy_settings_get(rows, key, n, &j, &jn)) {
        moy_settings_unlock();
        return MOY_APP_ABSENT;
    }
    if (out != NULL) {
        memcpy(out, j, jn < cap ? jn : cap);
    }
    moy_settings_unlock();
    *len = jn;
    return MOY_APP_OK;
}

// Whether a VM runs to ask: always in a build of the layer alone.
static bool vm_up(void) {
    return moy_vmq_vm_up == NULL || moy_vmq_vm_up();
}

// "<the carts root's folder>/<dir>/<app>/<name>" in `out`, the app's id as a
// written file's name (moy_files.h's key): the length of its folder, or 0
// where it does not fit or no store is bound.
#define BESIDE_MAX 256u

static size_t beside(const moy_appabi_t *a, const char *dir, const char *app, size_t app_n,
                     const char *name, size_t name_n, char out[BESIDE_MAX]) {
    const char *cut = strrchr(a->root, '/');
    size_t at = cut != NULL ? (size_t)(cut - a->root) + 1u : 0u, dn = strlen(dir);
    if (a->uf == NULL || moy_files_key == NULL || at + dn + 1u >= BESIDE_MAX) {
        return 0;
    }
    memcpy(out, a->root, at);
    memcpy(out + at, dir, dn);
    at += dn;
    out[at++] = '/';
    size_t k = moy_files_key((const uint8_t *)app, app_n, out + at, BESIDE_MAX - at);
    if (k == 0u || at + k + 1u + name_n >= BESIDE_MAX) {
        return 0;
    }
    at += k;
    out[at] = '/';
    memcpy(out + at + 1u, name, name_n);
    out[at + 1u + name_n] = '\0';
    return at;
}

// A namespace's file handed to the saver (moy_save.h) as runtime/carts/
// moy_docs.py's save_prefs_file writes it, where no VM runs to: a power cut
// before the next start then loses no more than the last PREFS_REST_MS. The
// first change is written at once and a burst's rest together, as a write
// costs the game in front some frames.
#define PREFS_DIR "apps"
#define PREFS_NAME "%prefs"
#define PREFS_REST_MS 10000u

static void prefs_file(moy_appabi_t *a, const moy_grant_t *g, moy_settings_t *rows) {
    char path[BESIDE_MAX];
    size_t n = moy_settings_file(rows, NULL, 0), dir;
    if (vm_up() || !a->left.prefs || n == 0u || moy_save_file_rest == NULL || moy_vol_gate_enter == NULL
        || (dir = beside(a, PREFS_DIR, g->ns, g->ns_len, PREFS_NAME, sizeof PREFS_NAME - 1u,
                         path)) == 0u) {
        return;
    }
    char *text = a->mem->alloc(n);
    if (text == NULL) {
        return;
    }
    moy_settings_file(rows, text, n);
    path[dir] = '\0';
    int gate = moy_vol_gate_enter(path);
    if (gate >= 0) {
        if (!moy_fs_exists(path)) {
            char *up = strrchr(path, '/');
            *up = '\0';
            moy_fs_mkdir(path);
            *up = '/';
            moy_fs_mkdir(path);
        }
        moy_vol_gate_leave(gate);
        path[dir] = '/';
        moy_save_file_rest(path, text, n, PREFS_REST_MS);
    }
    a->mem->release(text, n);
}

// A prefs write persisted: the store saved now on the VM's task; from any
// other task left in the store and owed, saved by the VM's next frame
// (moy_app_files_end_all) or, with no VM, written by the saver and again by
// the next start's load, which flushes the stores first. The caller holds
// the settings lock.
static void prefs_save(moy_appabi_t *a, const moy_grant_t *g, moy_settings_t *rows) {
    if (on_vm()) {
        moy_settings_flush(rows);
    } else {
        __atomic_add_fetch(&a->prefs_owed, 1u, __ATOMIC_RELAXED);
        prefs_file(a, g, rows);
    }
}

void moy_app_no_vm(moy_appabi_t *a, const moy_app_no_vm_t *left) {
    a->left = *left;
}

// A size query that finds the row is not a call: the read after it is.
int moy_app_prefs_get(moy_appabi_t *a, uint32_t g, const char *key, size_t n,
                      char *out, size_t cap, size_t *len) {
    int rc = prefs_read(a, g, key, n, out, cap, len);
    a->counts[MOY_ROW_PREFS_GET] += out != NULL || rc != MOY_APP_OK;
    return rc;
}

int moy_app_prefs_set(moy_appabi_t *a, uint32_t g, const char *key, size_t n,
                      const char *json, size_t json_n) {
    int rc;
    a->counts[MOY_ROW_PREFS_SET]++;
    const moy_grant_t *row = holding(a, g, MOY_ROLE_PREFS, &rc);
    if (row == NULL) {
        return rc;
    }
    if (!pref_key_ok(row, n)) {
        return MOY_APP_BAD;
    }
    if (a->prefs == NULL) {
        return moy_settings_validate(json, json_n) == MOY_SETTINGS_OK ? MOY_APP_ABSENT
                                                                       : MOY_APP_BAD;
    }
    moy_settings_lock();
    moy_settings_t *rows = pref_rows(a, row, 1);
    const char *had;
    size_t had_n;
    if (rows != NULL && moy_settings_get(rows, key, n, &had, &had_n) && had_n == json_n
        && memcmp(had, json, json_n) == 0) {
        prefs_save(a, row, rows);            // the text it holds: no change, written only if owed
        moy_settings_unlock();
        return MOY_APP_OK;
    }
    // the set validates the value: one scan of it, not two
    rc = rows == NULL ? MOY_SETTINGS_NOMEM : moy_settings_set(rows, key, n, json, json_n);
    if (rc == MOY_SETTINGS_OK) {
        prefs_save(a, row, rows);
    }
    moy_settings_unlock();
    if (rc != MOY_SETTINGS_OK) {
        return rc == MOY_SETTINGS_NOMEM ? MOY_APP_NOMEM : MOY_APP_BAD;
    }
    return MOY_APP_OK;
}

int moy_app_prefs_clear(moy_appabi_t *a, uint32_t g, const char *key, size_t n) {
    int rc;
    a->counts[MOY_ROW_PREFS_CLEAR]++;
    const moy_grant_t *row = holding(a, g, MOY_ROLE_PREFS, &rc);
    if (row == NULL) {
        return rc;
    }
    if (!pref_key_ok(row, n)) {
        return MOY_APP_BAD;
    }
    moy_settings_lock();
    moy_settings_t *rows = pref_rows(a, row, 0);
    int had = rows != NULL && moy_settings_delete(rows, key, n);
    if (had) {
        prefs_save(a, row, rows);
    }
    moy_settings_unlock();
    return had ? MOY_APP_OK : MOY_APP_ABSENT;
}

// -- artwork ----------------------------------------------------------------------------

// Four hex digits of `s` (`n` bytes left before the closing quote), or -1.
static long hex4(const char *s, size_t n) {
    if (n < 4u) {
        return -1;
    }
    long v = 0;
    for (int k = 0; k < 4; k++) {
        char h = s[k];
        int d = h >= '0' && h <= '9' ? h - '0' : h >= 'a' && h <= 'f' ? h - 'a' + 10
                : h >= 'A' && h <= 'F' ? h - 'A' + 10 : -1;
        if (d < 0) {
            return -1;
        }
        v = (v << 4) | d;
    }
    return v;
}

// A JSON string's text decoded into `out` (UTF-8, up to cap): its length, or -1
// for text that is not one string.
static long json_str(const char *j, size_t jn, char *out, size_t cap) {
    if (jn < 2u || j[0] != '"' || j[jn - 1u] != '"') {
        return -1;
    }
    size_t n = 0;
    for (size_t i = 1; i + 1u < jn; i++) {
        uint32_t ch = (unsigned char)j[i];
        if (ch == '"') {
            return -1;
        }
        if (ch == '\\') {
            if (++i + 1u >= jn) {
                return -1;
            }
            char e = j[i];
            const char *simple = "\"\\/bfnrt", *to = "\"\\/\b\f\n\r\t";
            const char *at = strchr(simple, e);
            if (e != 'u' && (at == NULL || e == '\0')) {
                return -1;
            }
            if (e != 'u') {
                ch = (unsigned char)to[at - simple];
            } else {
                long hi = hex4(j + i + 1u, jn - i - 2u);
                if (hi < 0) {
                    return -1;
                }
                i += 4u;
                ch = (uint32_t)hi;
                if (ch >= 0xd800u && ch < 0xdc00u && i + 6u < jn
                    && j[i + 1u] == '\\' && j[i + 2u] == 'u') {
                    long lo = hex4(j + i + 3u, jn - i - 4u);
                    if (lo >= 0xdc00 && lo < 0xe000) {
                        ch = 0x10000u + ((ch - 0xd800u) << 10) + ((uint32_t)lo - 0xdc00u);
                        i += 6u;
                    }
                }
                unsigned char u[4];
                size_t un;
                if (ch < 0x80u) {
                    u[0] = (unsigned char)ch;
                    un = 1;
                } else if (ch < 0x800u) {
                    u[0] = (unsigned char)(0xc0u | (ch >> 6));
                    u[1] = (unsigned char)(0x80u | (ch & 0x3fu));
                    un = 2;
                } else if (ch < 0x10000u) {
                    u[0] = (unsigned char)(0xe0u | (ch >> 12));
                    u[1] = (unsigned char)(0x80u | ((ch >> 6) & 0x3fu));
                    u[2] = (unsigned char)(0x80u | (ch & 0x3fu));
                    un = 3;
                } else {
                    u[0] = (unsigned char)(0xf0u | (ch >> 18));
                    u[1] = (unsigned char)(0x80u | ((ch >> 12) & 0x3fu));
                    u[2] = (unsigned char)(0x80u | ((ch >> 6) & 0x3fu));
                    u[3] = (unsigned char)(0x80u | (ch & 0x3fu));
                    un = 4;
                }
                for (size_t k = 0; k < un; k++, n++) {
                    if (out != NULL && n < cap) {
                        out[n] = (char)u[k];
                    }
                }
                continue;
            }
        }
        if (out != NULL && n < cap) {
            out[n] = (char)ch;
        }
        n++;
    }
    return (long)n;
}

// One of Paint's rows, decoded: its length, or -1 when it is absent or not a string.
static moy_settings_t *art_rows(const moy_appabi_t *a, int make) {
    return a->prefs == NULL ? NULL
                            : moy_prefs_rows(a->prefs, MOY_APP_ARTWORK_NS,
                                             sizeof(MOY_APP_ARTWORK_NS) - 1u, make);
}

static long art_row(const moy_appabi_t *a, const char *key, char *out, size_t cap) {
    const char *j;
    size_t jn;
    moy_settings_lock();
    moy_settings_t *rows = art_rows(a, 0);
    long r = rows != NULL && moy_settings_get(rows, key, strlen(key), &j, &jn)
                 ? json_str(j, jn, out, cap) : -1;
    moy_settings_unlock();
    return r;
}

#define ART_KIND "doc_kind"
#define ART_DOC "doc"
static const char DRAWINGS[] = "drawings";

int moy_app_artwork_current(moy_appabi_t *a, uint32_t g, char *kind, size_t kcap,
                            size_t *klen, char *name, size_t ncap, size_t *nlen) {
    int rc;
    if (holding(a, g, MOY_ROLE_ARTWORK, &rc) == NULL) {
        a->counts[MOY_ROW_ARTWORK_CURRENT]++;
        return rc;
    }
    long n = art_row(a, ART_DOC, name, ncap);
    if (n < 0) {
        a->counts[MOY_ROW_ARTWORK_CURRENT]++;
        return MOY_APP_ABSENT;
    }
    a->counts[MOY_ROW_ARTWORK_CURRENT] += kind != NULL || name != NULL;
    *nlen = (size_t)n;
    long k = art_row(a, ART_KIND, kind, kcap);
    if (k < 0) {
        k = (long)(sizeof(DRAWINGS) - 1u);
        if (kind != NULL) {
            memcpy(kind, DRAWINGS, (size_t)k < kcap ? (size_t)k : kcap);
        }
    }
    *klen = (size_t)k;
    return MOY_APP_OK;
}

int moy_app_artwork_follow(moy_appabi_t *a, uint32_t g, const char *kind, size_t kn,
                           const char *old, size_t on, const char *nw, size_t nn) {
    int rc;
    a->counts[MOY_ROW_ARTWORK_FOLLOW]++;
    if (holding(a, g, MOY_ROLE_ARTWORK, &rc) == NULL) {
        return rc;
    }
    if (nn == 0u || nn > MOY_APP_DOC_MAX || kn > MOY_APP_DOC_MAX || on > MOY_APP_DOC_MAX) {
        return MOY_APP_BAD;
    }
    char row[2u * MOY_APP_DOC_MAX + 2u];
    size_t rn = 0;
    row[rn++] = '"';
    for (size_t i = 0; i < nn; i++) {
        unsigned char ch = (unsigned char)nw[i];
        if (ch < 0x20u) {
            return MOY_APP_BAD;
        }
        if (ch == '"' || ch == '\\') {
            row[rn++] = '\\';
        }
        row[rn++] = (char)ch;
    }
    row[rn++] = '"';
    char cur[MOY_APP_DOC_MAX];
    long n = art_row(a, ART_DOC, cur, sizeof(cur));
    if (n < 0 || (size_t)n != on || memcmp(cur, old, on) != 0) {
        return MOY_APP_ABSENT;
    }
    long k = art_row(a, ART_KIND, cur, sizeof(cur));
    const char *have = cur;
    if (k < 0) {
        have = DRAWINGS;
        k = (long)(sizeof(DRAWINGS) - 1u);
    }
    if ((size_t)k != kn || memcmp(have, kind, kn) != 0) {
        return MOY_APP_ABSENT;
    }
    moy_settings_lock();
    moy_settings_t *rows = art_rows(a, 1);
    rc = rows == NULL ? MOY_SETTINGS_NOMEM
                      : moy_settings_set(rows, ART_DOC, sizeof(ART_DOC) - 1u, row, rn);
    if (rc == MOY_SETTINGS_OK) {
        moy_settings_flush(rows);
    }
    moy_settings_unlock();
    if (rc != MOY_SETTINGS_OK) {
        return rc == MOY_SETTINGS_NOMEM ? MOY_APP_NOMEM : MOY_APP_BAD;
    }
    return MOY_APP_OK;
}

// -- the user-files store -----------------------------------------------------------------

int moy_app_store_bind(moy_appabi_t *a, const moy_uf_ops_t *ops, const char *root,
                       size_t n, int readable, int writable) {
    if (n > MOY_APP_ROOT_MAX || (n > 0u && memchr(root, 0, n) != NULL)) {
        return MOY_APP_BAD;
    }
    memcpy(a->root, root, n);
    a->root[n] = 0;
    a->uf = n > 0u ? ops : NULL;
    a->readable = a->uf != NULL && readable;
    a->writable = a->readable && writable;
    return MOY_APP_OK;
}

void moy_app_store_unwind(moy_appabi_t *a) {
    if (t_gated >= 0 && a->uf != NULL) {
        a->uf->gate_leave(t_gated);
    }
    t_gated = -1;
}

int moy_app_why(const moy_appabi_t *a) {
    (void)a;
    return t_why;
}

void moy_app_buf_free(moy_appabi_t *a, moy_buf_t *b) {
    if (b->p != NULL && a->uf != NULL) {
        a->uf->buf_free(b);
    }
    b->p = NULL;
    b->n = 0;
}

uint32_t moy_app_files_end_all(moy_appabi_t *a) {
    uint32_t n = a->sessions;
    a->sessions = 0u;
    if (__atomic_exchange_n(&a->prefs_owed, 0u, __ATOMIC_RELAXED) != 0u && a->prefs != NULL) {
        moy_prefs_flush(a->prefs);
    }
    return n;
}

uint32_t moy_app_copy_gen(const moy_appabi_t *a) {
    return a->copy_gen;
}

// A layer code as the ABI's.
static int uf_rc(moy_appabi_t *a, int rc) {
    if (rc == 0) {
        return MOY_APP_OK;
    }
    if (rc == MOY_UF_NONE) {
        return MOY_APP_ABSENT;
    }
    if (rc == MOY_UF_BAD) {
        return MOY_APP_BAD;
    }
    if (rc == MOY_ENOMEM) {
        return MOY_APP_NOMEM;
    }
    t_why = rc;
    return MOY_APP_IO;
}

enum { NEED_LAYER = 0, NEED_READ = 1, NEED_WRITE = 2 };

// The grant of a files row, counted: NULL and `*rc` when it cannot run. A
// kind outside the folder the grant was made for is DENIED; `need` is what the
// store must do.
static const moy_grant_t *files_row(moy_appabi_t *a, uint32_t g, int row,
                                    const char *kind, int need, int *rc) {
    a->counts[row]++;
    const moy_grant_t *gr = holding(a, g, MOY_ROLE_FILES, rc);
    if (gr == NULL) {
        return NULL;
    }
    if (kind != NULL && gr->kind >= 0
        && moy_app_kind_folder(kind, strlen(kind)) != gr->kind) {
        *rc = MOY_APP_DENIED;
        return NULL;
    }
    if (a->uf == NULL) {
        *rc = need == NEED_LAYER ? MOY_APP_ABSENT : MOY_APP_NOSTORE;
        return NULL;
    }
    if ((need == NEED_READ && !a->readable) || (need == NEED_WRITE && !a->writable)) {
        *rc = MOY_APP_NOSTORE;
        return NULL;
    }
    return gr;
}

// The gate around one store op, with the store's lock (native/moy_store/
// moy_vol.h): 0, or NEEDS_VM where the calling task cannot reach the store
// (a task other than the VM's, a store the volume table does not hold), the
// row then run on the VM's task.
static int gate_on(moy_appabi_t *a) {
    t_gated = a->uf->gate_enter(a->root);
    return t_gated < 0 ? MOY_APP_NEEDS_VM : 0;
}

static int gate_off(moy_appabi_t *a, int rc) {
    int r = uf_rc(a, rc);
    a->uf->gate_leave(t_gated);
    t_gated = -1;
    return r;
}

#define GATE_ON(a) do { int g_ = gate_on(a); if (g_) { return g_; } } while (0)

int32_t moy_app_files_readable(moy_appabi_t *a, uint32_t g) {
    int rc;
    a->counts[MOY_ROW_FILES_READABLE]++;
    if (holding(a, g, MOY_ROLE_FILES, &rc) == NULL) {
        return -rc;
    }
    return a->readable;
}

int32_t moy_app_files_ready(moy_appabi_t *a, uint32_t g) {
    int rc;
    a->counts[MOY_ROW_FILES_READY]++;
    if (holding(a, g, MOY_ROLE_FILES, &rc) == NULL) {
        return -rc;
    }
    return a->writable;
}

int moy_app_files_begin(moy_appabi_t *a, uint32_t g) {
    int rc;
    if (files_row(a, g, MOY_ROW_FILES_BEGIN, NULL, NEED_WRITE, &rc) == NULL) {
        return rc;
    }
    a->sessions++;
    return MOY_APP_OK;
}

int moy_app_files_end(moy_appabi_t *a, uint32_t g) {
    int rc;
    a->counts[MOY_ROW_FILES_END]++;
    if (holding(a, g, MOY_ROLE_FILES, &rc) == NULL) {
        return rc;
    }
    if (a->sessions > 0u) {
        a->sessions--;
    }
    return MOY_APP_OK;
}

int moy_app_files_list(moy_appabi_t *a, uint32_t g, const char *kind,
                       moy_buf_t *out, uint32_t *count) {
    int rc;
    out->p = NULL;
    out->n = 0;
    *count = 0;
    if (files_row(a, g, MOY_ROW_FILES_LIST, kind, NEED_READ, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->list(a->root, kind, out, count));
}

int moy_app_files_count(moy_appabi_t *a, uint32_t g, const char *kind, uint32_t *n) {
    int rc;
    *n = 0;
    if (files_row(a, g, MOY_ROW_FILES_COUNT, kind, NEED_READ, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->count(a->root, kind, n));
}

int moy_app_files_load(moy_appabi_t *a, uint32_t g, const char *kind,
                       const char *name, moy_buf_t *out, int *binary) {
    int rc;
    out->p = NULL;
    out->n = 0;
    *binary = 0;
    if (files_row(a, g, MOY_ROW_FILES_LOAD, kind, NEED_READ, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->load(a->root, kind, name, out, binary));
}

int moy_app_files_save(moy_appabi_t *a, uint32_t g, const char *kind,
                       const char *name, const char *data, size_t n, char *name_out) {
    int rc;
    name_out[0] = 0;
    if (files_row(a, g, MOY_ROW_FILES_SAVE, kind, NEED_WRITE, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->save(a->root, kind, name, data, n, name_out));
}

typedef int (*named_fn)(const char *, const char *, const char *, char *);

static int named(moy_appabi_t *a, uint32_t g, int row, named_fn fn, const char *kind,
                 const char *name, char *name_out) {
    int rc;
    name_out[0] = 0;
    if (files_row(a, g, row, kind, NEED_WRITE, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, fn(a->root, kind, name, name_out));
}

int moy_app_files_delete(moy_appabi_t *a, uint32_t g, const char *kind,
                         const char *name, char *name_out) {
    return named(a, g, MOY_ROW_FILES_DELETE, a->uf != NULL ? a->uf->del : NULL, kind,
                 name, name_out);
}

int moy_app_files_delete_final(moy_appabi_t *a, uint32_t g, const char *kind,
                               const char *name, char *name_out) {
    return named(a, g, MOY_ROW_FILES_DELETE, a->uf != NULL ? a->uf->del_final : NULL, kind,
                 name, name_out);
}

int moy_app_files_duplicate(moy_appabi_t *a, uint32_t g, const char *kind,
                            const char *name, char *name_out) {
    return named(a, g, MOY_ROW_FILES_DUPLICATE, a->uf != NULL ? a->uf->duplicate : NULL,
                 kind, name, name_out);
}

int moy_app_files_restore(moy_appabi_t *a, uint32_t g, const char *kind,
                          const char *name, char *name_out) {
    return named(a, g, MOY_ROW_FILES_RESTORE, a->uf != NULL ? a->uf->restore : NULL,
                 kind, name, name_out);
}

int moy_app_files_rename(moy_appabi_t *a, uint32_t g, const char *kind,
                         const char *name, const char *title, char *name_out) {
    int rc;
    name_out[0] = 0;
    if (files_row(a, g, MOY_ROW_FILES_RENAME, kind, NEED_WRITE, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->rename(a->root, kind, name, title, name_out));
}

int moy_app_files_move(moy_appabi_t *a, uint32_t g, const char *kind,
                       const char *name, const char *to, char *name_out) {
    int rc;
    name_out[0] = 0;
    const moy_grant_t *gr = files_row(a, g, MOY_ROW_FILES_MOVE, kind, NEED_WRITE, &rc);
    if (gr == NULL) {
        return rc;
    }
    if (gr->kind >= 0 && moy_app_kind_folder(to, strlen(to)) != gr->kind) {
        return MOY_APP_DENIED;      // a folder's grant moves within its folder alone
    }
    GATE_ON(a);
    return gate_off(a, a->uf->move(a->root, kind, name, to, name_out));
}

int moy_app_files_new_name(moy_appabi_t *a, uint32_t g, const char *kind,
                           const char *title, char *name_out) {
    int rc;
    name_out[0] = 0;
    if (files_row(a, g, MOY_ROW_FILES_NEW_NAME, kind, NEED_READ, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    rc = title != NULL && *title ? a->uf->free_name(a->root, kind, title, name_out)
         : a->uf->new_name(a->root, kind, NULL, name_out);
    return gate_off(a, rc);
}

int moy_app_files_trash_list(moy_appabi_t *a, uint32_t g, moy_buf_t *out,
                             uint32_t *count) {
    int rc;
    out->p = NULL;
    out->n = 0;
    *count = 0;
    if (files_row(a, g, MOY_ROW_FILES_TRASH_LIST, NULL, NEED_READ, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->trash_list(a->root, out, count));
}

int moy_app_files_empty_trash(moy_appabi_t *a, uint32_t g) {
    int rc;
    if (files_row(a, g, MOY_ROW_FILES_EMPTY_TRASH, NULL, NEED_WRITE, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->prune_trash(a->root, 0u));
}

int moy_app_files_history(moy_appabi_t *a, uint32_t g, const char *kind,
                          const char *name, moy_buf_t *out) {
    int rc;
    out->p = NULL;
    out->n = 0;
    if (files_row(a, g, MOY_ROW_FILES_HISTORY, kind, NEED_READ, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->history(a->root, kind, name, out));
}

int moy_app_files_history_ops(moy_appabi_t *a, uint32_t g, const char *kind,
                              const char *name, moy_buf_t *out) {
    int rc;
    out->p = NULL;
    out->n = 0;
    if (files_row(a, g, MOY_ROW_FILES_HISTORY_OPS, kind, NEED_READ, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->history_ops(a->root, kind, name, out));
}

int moy_app_files_history_commit(moy_appabi_t *a, uint32_t g, const char *kind,
                                 const char *name, const char *ops, size_t ops_n,
                                 const char *kf, size_t kf_n, int *prune_err) {
    int rc;
    *prune_err = 0;
    if (files_row(a, g, MOY_ROW_FILES_HISTORY_COMMIT, kind, NEED_WRITE, &rc) == NULL) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->history_commit(a->root, kind, name, ops, ops_n, kf, kf_n,
                                             prune_err));
}

int moy_app_files_encode_image(moy_appabi_t *a, uint32_t g, uint32_t w, uint32_t h,
                               const uint8_t *pix, size_t n, moy_buf_t *out) {
    int rc;
    out->p = NULL;
    out->n = 0;
    if (files_row(a, g, MOY_ROW_FILES_ENCODE_IMAGE, NULL, NEED_LAYER, &rc) == NULL) {
        return rc;
    }
    return uf_rc(a, a->uf->encode_image(w, h, pix, n, out));
}

int moy_app_files_decode_image(moy_appabi_t *a, uint32_t g, const char *text,
                               size_t n, moy_buf_t *pix, uint32_t *w, uint32_t *h) {
    int rc;
    pix->p = NULL;
    pix->n = 0;
    *w = *h = 0;
    if (files_row(a, g, MOY_ROW_FILES_DECODE_IMAGE, NULL, NEED_LAYER, &rc) == NULL) {
        return rc;
    }
    return uf_rc(a, a->uf->decode_image(text, n, pix, w, h));
}

int moy_app_files_decode_cover(moy_appabi_t *a, uint32_t g, const uint8_t *data,
                               size_t n, moy_buf_t *pix) {
    int rc;
    pix->p = NULL;
    pix->n = 0;
    if (files_row(a, g, MOY_ROW_FILES_DECODE_COVER, NULL, NEED_LAYER, &rc) == NULL) {
        return rc;
    }
    return uf_rc(a, a->uf->decode_cover(data, n, pix));
}

int moy_app_files_encode_cover(moy_appabi_t *a, uint32_t g, const uint8_t *pix,
                               size_t n, moy_buf_t *out) {
    int rc;
    out->p = NULL;
    out->n = 0;
    if (files_row(a, g, MOY_ROW_FILES_ENCODE_COVER, NULL, NEED_LAYER, &rc) == NULL) {
        return rc;
    }
    return uf_rc(a, a->uf->encode_cover(pix, n, out));
}

int moy_app_files_sig(moy_appabi_t *a, uint32_t g, const char *text, size_t n,
                      uint32_t *sig) {
    int rc;
    *sig = 0;
    if (files_row(a, g, MOY_ROW_FILES_SIG, NULL, NEED_LAYER, &rc) == NULL) {
        return rc;
    }
    *sig = a->uf->sig(text, n);
    return MOY_APP_OK;
}

int moy_app_files_stamp(moy_appabi_t *a, uint32_t g, const char *blob, size_t n,
                        const char *kind, const char *name, uint32_t sig,
                        moy_buf_t *out) {
    int rc;
    out->p = NULL;
    out->n = 0;
    if (files_row(a, g, MOY_ROW_FILES_STAMP, NULL, NEED_LAYER, &rc) == NULL) {
        return rc;
    }
    return uf_rc(a, a->uf->stamp(blob, n, kind, name, sig, out));
}

int moy_app_files_encode_text(moy_appabi_t *a, uint32_t g) {
    int rc;
    return files_row(a, g, MOY_ROW_FILES_ENCODE_TEXT, NULL, NEED_LAYER, &rc) != NULL
           ? MOY_APP_OK : rc;
}

int moy_app_files_decode_text(moy_appabi_t *a, uint32_t g) {
    int rc;
    return files_row(a, g, MOY_ROW_FILES_DECODE_TEXT, NULL, NEED_LAYER, &rc) != NULL
           ? MOY_APP_OK : rc;
}

int moy_app_files_provenance(moy_appabi_t *a, uint32_t g, const char *blob, size_t n,
                             moy_buf_t *src, int64_t *sig) {
    int rc;
    src->p = NULL;
    src->n = 0;
    *sig = 0;
    if (files_row(a, g, MOY_ROW_FILES_PROVENANCE, NULL, NEED_LAYER, &rc) == NULL) {
        return rc;
    }
    return uf_rc(a, a->uf->provenance(blob, n, src, sig));
}

// -- wallpaper ------------------------------------------------------------------------------

static int wallpaper_row(moy_appabi_t *a, uint32_t g, int row, int write) {
    int rc;
    a->counts[row]++;
    if (holding(a, g, MOY_ROLE_WALLPAPER, &rc) == NULL) {
        return rc;
    }
    return a->uf == NULL || !(write ? a->writable : a->readable) ? MOY_APP_NOSTORE
           : MOY_APP_OK;
}

int moy_app_wallpaper_load_copy(moy_appabi_t *a, uint32_t g, moy_buf_t *out) {
    out->p = NULL;
    out->n = 0;
    int rc = wallpaper_row(a, g, MOY_ROW_WALLPAPER_LOAD_COPY, 0);
    if (rc != MOY_APP_OK) {
        return rc;
    }
    GATE_ON(a);
    return gate_off(a, a->uf->copy_load(a->root, out));
}

int moy_app_wallpaper_save_copy(moy_appabi_t *a, uint32_t g, const char *data,
                                size_t n) {
    int rc = wallpaper_row(a, g, MOY_ROW_WALLPAPER_SAVE_COPY, 1);
    if (rc != MOY_APP_OK) {
        return rc;
    }
    GATE_ON(a);
    rc = gate_off(a, a->uf->copy_save(a->root, data, n));
    if (rc == MOY_APP_OK) {
        a->copy_gen++;
    }
    return rc;
}

// -- the rows served in Python ------------------------------------------------------------

int moy_app_holds(const moy_appabi_t *a, uint32_t g, int role) {
    int rc;
    holding(a, g, role, &rc);
    return rc;
}

// -- the clipboard ----------------------------------------------------------------------

int moy_app_clip_put_text(moy_appabi_t *a, uint32_t g, const char *text, size_t n) {
    int rc;
    a->counts[MOY_ROW_CLIPBOARD_PUT_TEXT]++;
    if (holding(a, g, MOY_ROLE_CLIPBOARD, &rc) == NULL) {
        return rc;
    }
    if (n > MOY_APP_CLIP_MAX) {
        return MOY_APP_BAD;
    }
    if (a->clip == NULL && (a->clip = a->mem->alloc(MOY_APP_CLIP_MAX)) == NULL) {
        return MOY_APP_NOMEM;
    }
    seq_open(a);
    memcpy(a->clip, text, n);
    a->clip_len = (uint32_t)n;
    a->clip_kind = MOY_CLIP_TEXT;
    a->clip_seq++;
    seq_close(a);
    return MOY_APP_OK;
}

int moy_app_clip_text(moy_appabi_t *a, uint32_t g, char *out, size_t cap, size_t *len) {
    int rc;
    if (holding(a, g, MOY_ROLE_CLIPBOARD, &rc) == NULL) {
        a->counts[MOY_ROW_CLIPBOARD_TEXT]++;
        return rc;
    }
    a->counts[MOY_ROW_CLIPBOARD_TEXT] += out != NULL;
    size_t n = a->clip_kind == MOY_CLIP_TEXT ? a->clip_len : 0u;
    if (out != NULL && n != 0u) {
        memcpy(out, a->clip, n < cap ? n : cap);
    }
    *len = n;
    return MOY_APP_OK;
}

int32_t moy_app_clip_kind(moy_appabi_t *a, uint32_t g) {
    int rc;
    a->counts[MOY_ROW_CLIPBOARD_KIND]++;
    if (holding(a, g, MOY_ROLE_CLIPBOARD, &rc) == NULL) {
        return -rc;
    }
    return a->clip_kind;
}

int32_t moy_app_clip_seq(moy_appabi_t *a, uint32_t g) {
    int rc;
    a->counts[MOY_ROW_CLIPBOARD_SEQ]++;
    if (holding(a, g, MOY_ROLE_CLIPBOARD, &rc) == NULL) {
        return -rc;
    }
    return (int32_t)(a->clip_seq & 0x7fffffffu);
}

// -- the ROLE door -------------------------------------------------------------------

// The role table, row for row: each row's "role.verb", its role and its C row
// (MOY_APP_SHELL for a row the Python console serves), generated from
// native/os_calls.json.
static const struct { const char *name; int8_t role; int16_t c_row; } TABLE[MOY_APP_TABLE_N] =
    MOY_APP_TABLE_ROWS;
_Static_assert(MOY_ROW_N <= INT16_MAX, "a C row's index is a TABLE entry's int16_t");

int moy_app_table_role(uint32_t row) {
    return row < MOY_APP_TABLE_N ? TABLE[row].role : -1;
}

int moy_app_table_c_row(uint32_t row) {
    return row < MOY_APP_TABLE_N ? TABLE[row].c_row : -1;
}

const char *moy_app_table_name(uint32_t row) {
    return row < MOY_APP_TABLE_N ? TABLE[row].name : NULL;
}

static moy_app_door_fn s_door;

void moy_app_door_bind(moy_app_door_fn fn) {
    s_door = fn;
    if (fn != NULL && moy_store_me != NULL) {
        s_door_who = moy_store_me();
    }
}

// Where no door was ever bound (a harness with no console) every caller is
// the console's; once one was, its binder's task is, bound or not (a VM stop
// lets the door go and the console's task stays the VM's).
static int on_vm(void) {
    if (moy_store_on_vm != NULL) {
        return moy_store_on_vm();
    }
    return moy_store_me == NULL || s_door_who == 0u || s_door_who == moy_store_me();
}

// The packed arguments, read in order; the table row they were packed for,
// and whether the call runs where it was made (how "here") rather than on
// the VM's task.
typedef struct {
    const uint8_t *p;
    size_t n, at;
    int bad;
    uint32_t trow;
    bool here;
} args_t;

static const uint8_t *arg_field(args_t *f, size_t *len) {
    if (f->n - f->at < 4u) {
        f->bad = 1;
        *len = 0;
        return NULL;
    }
    const uint8_t *q = f->p + f->at;
    size_t m = (size_t)q[0] | (size_t)q[1] << 8 | (size_t)q[2] << 16 | (size_t)q[3] << 24;
    if (m > f->n - f->at - 4u) {
        f->bad = 1;
        *len = 0;
        return NULL;
    }
    f->at += 4u + m;
    *len = m;
    return q + 4;
}

static int32_t arg_int(args_t *f) {
    size_t m;
    const uint8_t *q = arg_field(f, &m);
    if (q == NULL || m != 4u) {
        f->bad = 1;
        return 0;
    }
    return (int32_t)((uint32_t)q[0] | (uint32_t)q[1] << 8 | (uint32_t)q[2] << 16
                     | (uint32_t)q[3] << 24);
}

// A row's fields as its MOY_APP_DOOR_ROWS string names them, checked before
// its body runs: a span, or a number.
typedef struct {
    const uint8_t *p;
    size_t n;
    int32_t i;
} fld_t;

// The fields `sig` names, read off the packed arguments: false where the
// arguments are not exactly those.
static bool fields(args_t *f, const char *sig, fld_t *v) {
    for (int k = 0; sig[k] != 0; k++) {
        if (sig[k] == 'i') {
            v[k].i = arg_int(f);
        } else {
            v[k].p = arg_field(f, &v[k].n);
        }
    }
    return !f->bad && f->at == f->n;
}

// A span NUL-terminated into `out` (MOY_UF_NAME_MAX + 1 bytes): false for one
// too long or holding a NUL.
static bool text(const fld_t *x, char out[MOY_UF_NAME_MAX + 1u]) {
    if (x->n > MOY_UF_NAME_MAX || memchr(x->p, 0, x->n) != NULL) {
        return false;
    }
    memcpy(out, x->p, x->n);
    out[x->n] = 0;
    return true;
}

// A row's body: its grant `g`, its row, the packed arguments `f` and their
// fields `v`, and the answer's buffer.
#define DOOR(name) \
    static int32_t door_##name(moy_appabi_t *a, uint32_t g, int row, args_t *f, \
                               const fld_t *v, uint8_t *ans, size_t cap)

static int32_t ans_put(uint8_t *ans, size_t cap, const void *data, size_t len) {
    if (len > cap || len > 0x7fffffffu) {
        return -MOY_APP_FULL;
    }
    if (len) {
        memcpy(ans, data, len);
    }
    return (int32_t)len;
}

static int32_t ans_rc(int rc) {
    return rc == MOY_APP_OK ? 0 : -rc;
}

// A blob the layer allocated: copied out on OK, freed either way.
static int32_t ans_buf(moy_appabi_t *a, int rc, moy_buf_t *b, uint8_t *ans, size_t cap) {
    int32_t v = rc == MOY_APP_OK ? ans_put(ans, cap, b->p, b->n) : -rc;
    moy_app_buf_free(a, b);
    return v;
}

static int32_t ans_name(int rc, const char *name, uint8_t *ans, size_t cap) {
    return rc == MOY_APP_OK ? ans_put(ans, cap, name, strlen(name)) : -rc;
}

// A crypto row's answer (moy_crypto.h): its length, or its code as the ABI's.
static int32_t ans_crypto(int32_t r) {
    switch (r) {
        case MOY_CRYPTO_EFULL: return -MOY_APP_FULL;
        case MOY_CRYPTO_EFORGED: return -MOY_APP_FORGED;
        case MOY_CRYPTO_EABSENT: return -MOY_APP_ABSENT;
        case MOY_CRYPTO_ENOMEM: return -MOY_APP_NOMEM;
        default: return r < 0 ? -MOY_APP_BAD : r;
    }
}

static void le32(uint8_t *q, uint32_t v) {
    q[0] = (uint8_t)v;
    q[1] = (uint8_t)(v >> 8);
    q[2] = (uint8_t)(v >> 16);
    q[3] = (uint8_t)(v >> 24);
}

// A compiled process's timers (moybyte.every, after, cancel): the kernel's,
// of the process the grant names (its owner, the pid a compiled run's grant
// is made for), so they go off and are set with no VM. A timer answers its
// id, FULL past MOY_EVQ_TIMERS; a cancel 1 where one of its own went, else 0.
DOOR(moybyte_every) {
    int32_t t = v[0].i;
    const moy_grant_t *gr = grant_row(a, g);
    if (gr == NULL || gr->owner == 0u || moy_evq_timer == NULL) {
        return -MOY_APP_STALE;
    }
    a->counts[row]++;
    if (row == MOY_ROW_MOYBYTE_CANCEL) {
        return moy_evq_timer_cancel(gr->owner, (uint32_t)t) ? 1 : 0;
    }
    uint32_t ms = t > 0 ? (uint32_t)t : 0u;
    if (row == MOY_ROW_MOYBYTE_EVERY && ms == 0u) {
        ms = 1u;
    }
    uint32_t id = 0;
    int rc = moy_evq_timer(gr->owner, ms, row == MOY_ROW_MOYBYTE_EVERY ? ms : 0u, &id);
    return rc == MOY_EVQ_OK ? (int32_t)id : evq_answer(rc);
}
#define door_moybyte_after door_moybyte_every
#define door_moybyte_cancel door_moybyte_every

// A compiled process's messages (moybyte.send, recv) and its log lines
// (moybyte.log): the kernel's, as the process the grant names, run on the
// caller's own task (how "here": the queues and the log lock their own
// state), so they need no VM. A send answers how many took it (FULL:
// BACKPRESSURE, moy_evq.h; STALE where the process has no queue); a recv the
// next event's record (moy_evq_read's), 0 with none queued, FULL where `cap`
// does not hold it (the event stays); a log 0.
static uint32_t owner_of(moy_appabi_t *a, uint32_t h, int row) {
    const moy_grant_t *g = grant_row(a, h);
    if (g == NULL) {
        return 0u;
    }
    a->counts[row]++;
    return g->owner;
}

DOOR(moybyte_send) {
    uint32_t pid = owner_of(a, g, row);
    if (pid == 0u || moy_evq_send_text == NULL) {
        return -MOY_APP_STALE;
    }
    uint32_t took = 0;
    int rc = moy_evq_send_text(pid, (const char *)v[0].p, v[0].n, (const char *)v[1].p, v[1].n,
                               (const char *)v[2].p, v[2].n, &took);
    return rc == MOY_EVQ_OK ? (int32_t)took : evq_answer(rc);
}

DOOR(moybyte_recv) {
    uint32_t pid = owner_of(a, g, row);
    if (pid == 0u || moy_evq_read == NULL) {
        return -MOY_APP_STALE;
    }
    size_t len = 0;
    int rc = moy_evq_read(pid, ans, cap, &len);
    return rc == MOY_EVQ_OK ? (int32_t)len : rc == MOY_EVQ_RANGE ? -MOY_APP_FULL : 0;
}

// A compiled process's listens and alarms (moybyte.on, at): the kernel's
// too. An `on` answers 0, FULL where the process listens on MOY_EVQ_LISTEN
// names already; an `at` (a wall time, Unix seconds) the alarm's id, which
// `cancel` takes, DENIED without `alarms` (its queue's MOY_EVQ_ALARMS),
// FULL past MOY_EVQ_TIMERS. An alarm wakes the screen (moy_evq_woke).
DOOR(moybyte_on) {
    uint32_t pid = owner_of(a, g, row);
    if (pid == 0u || moy_evq_listen == NULL) {
        return -MOY_APP_STALE;
    }
    char name[MOY_EVQ_NAME];
    if (v[0].n == 0u || v[0].n >= sizeof name || memchr(v[0].p, 0, v[0].n) != NULL) {
        return -MOY_APP_BAD;
    }
    memcpy(name, v[0].p, v[0].n);
    name[v[0].n] = 0;
    return evq_answer(moy_evq_listen(pid, name, v[1].i != 0));
}

DOOR(moybyte_at) {
    uint32_t pid = owner_of(a, g, row);
    if (pid == 0u || moy_evq_at == NULL) {
        return -MOY_APP_STALE;
    }
    uint32_t id = 0;
    int rc = moy_evq_at(pid, v[0].i, &id);
    return rc == MOY_EVQ_OK ? (int32_t)id : evq_answer(rc);
}

// A compiled process's status item (moybyte.status_show, status_state,
// status_remove): a slot of the kernel's table (moy_status.h) as the
// process the grant names, on its own task, which the console reads to
// draw. A show answers the item's handle (FULL where the bar holds
// MOY_STATUS_CAP, BAD for an empty or long icon or a state out of range),
// a state 0, a remove 0, each ABSENT for a handle that is no compiled item
// of the process's. Its panel is described through the VM (status_panel).
static uint32_t status_pid(moy_appabi_t *a, uint32_t g, int row) {
    uint32_t pid = owner_of(a, g, row);
    return moy_status_add != NULL ? pid : 0u;
}

DOOR(moybyte_status_show) {
    uint32_t pid = status_pid(a, g, row);
    int32_t state = v[1].i;
    if (pid == 0u) {
        return -MOY_APP_STALE;
    }
    if (state < 0 || state > 2) {
        return -MOY_APP_BAD;
    }
    int got = moy_status_add(pid, (const char *)v[0].p, v[0].n, v[2].i, true);
    if (got > 0) {
        moy_status_show(pid, got, state);
    }
    return got;
}

DOOR(moybyte_status_state) {
    uint32_t pid = status_pid(a, g, row);
    return pid == 0u ? -MOY_APP_STALE : moy_status_show(pid, v[0].i, v[1].i);
}

DOOR(moybyte_status_remove) {
    uint32_t pid = status_pid(a, g, row);
    return pid == 0u ? -MOY_APP_STALE : moy_status_remove(pid, v[0].i);
}

// A compiled process's notification and badges (moybyte.notify, award,
// progress): the kernel's queue in front of the console's list and the
// achievements process (moy_notes.h), as the process the grant names, on its
// own task. A notify answers its id (DENIED without `notifications`), an
// award or a progress what its badge's last send answered.
static uint32_t note_pid(moy_appabi_t *a, uint32_t g, int row) {
    uint32_t pid = owner_of(a, g, row);
    return moy_notes_post != NULL ? pid : 0u;
}

DOOR(moybyte_notify) {
    uint32_t pid = note_pid(a, g, row);
    return pid == 0u ? -MOY_APP_STALE
           : moy_notes_post(pid, (const char *)v[0].p, v[0].n, (const char *)v[1].p, v[1].n);
}

DOOR(moybyte_award) {
    uint32_t pid = note_pid(a, g, row);
    return pid == 0u ? -MOY_APP_STALE : moy_notes_award(pid, (const char *)v[0].p, v[0].n);
}

DOOR(moybyte_progress) {
    uint32_t pid = note_pid(a, g, row);
    return pid == 0u ? -MOY_APP_STALE
           : moy_notes_progress(pid, (const char *)v[0].p, v[0].n, v[1].i);
}

// A compiled process's item_read and item_write: an item handed to it as a
// user file (moy_items.h, the table the console fills at the handout) read
// or written whole through the user-files layer under the store's lock, as
// the process the grant names, on its own task. A write of an item handed
// "r" answers 0 (nothing written), a read past `cap` FULL. An item the table
// does not hold, or a store this task cannot reach, is the door's (the
// console's ConsoleCalls), on the VM's task.
DOOR(moybyte_item_read) {
    int32_t item = v[0].i;
    // an item_read's second field is the answer's capacity, the door's to read
    const uint8_t *d = row == MOY_ROW_MOYBYTE_ITEM_WRITE ? v[1].p : NULL;
    size_t dn = row == MOY_ROW_MOYBYTE_ITEM_WRITE ? v[1].n : 0u;
    uint32_t pid = owner_of(a, g, row);
    if (pid == 0u) {
        return -MOY_APP_STALE;
    }
    char kind[MOY_UF_NAME_MAX + 1u], name[MOY_UF_NAME_MAX + 1u];
    bool rw;
    if (moy_items_get != NULL && a->uf != NULL
        && moy_items_get(pid, item, kind, sizeof kind, name, sizeof name, &rw)) {
        if (row == MOY_ROW_MOYBYTE_ITEM_WRITE && !rw) {
            return 0;
        }
        if (gate_on(a) == 0) {
            if (row == MOY_ROW_MOYBYTE_ITEM_READ) {
                moy_buf_t b = {NULL, 0};
                int bin;
                int rc = gate_off(a, a->uf->load(a->root, kind, name, &b, &bin));
                return ans_buf(a, rc, &b, ans, cap);
            }
            char out[MOY_UF_NAME_MAX + 1u];
            int rc = gate_off(a, a->uf->save(a->root, kind, name, (const char *)d, dn, out));
            return rc == MOY_APP_OK ? 1 : rc == MOY_APP_IO ? 0 : -rc;
        }
        t_gated = -1;
    }
    if (f->here || s_door == NULL) {
        return -MOY_APP_NEEDS_VM;
    }
    return s_door(g, f->trow, f->p, f->n, ans, cap);
}
#define door_moybyte_item_write door_moybyte_item_read

DOOR(moybyte_log) {
    int32_t level = v[0].i;
    uint32_t pid = owner_of(a, g, row);
    if (pid == 0u || moy_log_write == NULL) {
        return -MOY_APP_STALE;
    }
    moy_log_write(level < 0 || level >= LOG_LEVELS ? LOG_INFO : level, pid, (const char *)v[1].p,
                  v[1].n < LOG_TEXT_MAX ? v[1].n : LOG_TEXT_MAX);
    return 0;
}

// A compiled process's device handles (moybyte.dev_*): the kernel's table
// (moy_dev.h) for the kinds it owns, as the process the grant names under
// the grant's device permissions, on the caller's own task; any other kind
// or handle is the door's Python half's (runtime/system/dev_handles.py),
// NEEDS_VM where the call runs where it was made, so the tier hops it, and
// handed to the door on the VM's task.
static const moy_grant_t *dev_grant(moy_appabi_t *a, uint32_t g, int row) {
    const moy_grant_t *gr = grant_row(a, g);
    if (gr != NULL) {
        a->counts[row]++;
    }
    return gr;
}

// Whether the kernel's table may serve grant `gr`'s process: else every
// handle is the door's.
static bool dev_kernel(const moy_grant_t *gr) {
    return gr->owner != 0u && moy_dev_open != NULL;
}

// The kernel's answer `r`, or the door's Python half's where it passed.
static int32_t dev_tail(uint32_t g, args_t *f, int32_t r, uint8_t *ans, size_t cap) {
    if (r != DEV_PASS) {
        return r;
    }
    if (f->here || s_door == NULL) {
        return -MOY_APP_NEEDS_VM;
    }
    return s_door(g, f->trow, f->p, f->n, ans, cap);
}

DOOR(moybyte_dev_open) {
    const moy_grant_t *gr = dev_grant(a, g, row);
    return gr == NULL ? -MOY_APP_STALE
           : dev_tail(g, f, dev_kernel(gr) ? moy_dev_open(gr->owner, gr->devs,
                                                          (const char *)v[0].p, v[0].n,
                                                          (const char *)v[1].p, v[1].n)
                      : DEV_PASS, ans, cap);
}

DOOR(moybyte_dev_close) {
    const moy_grant_t *gr = dev_grant(a, g, row);
    return gr == NULL ? -MOY_APP_STALE
           : dev_tail(g, f, dev_kernel(gr) ? moy_dev_close(gr->owner, v[0].i) : DEV_PASS,
                      ans, cap);
}

// A read's second field is the answer's capacity: `cap`.
DOOR(moybyte_dev_read) {
    const moy_grant_t *gr = dev_grant(a, g, row);
    return gr == NULL ? -MOY_APP_STALE
           : dev_tail(g, f, dev_kernel(gr) ? moy_dev_read(gr->owner, v[0].i, ans, cap) : DEV_PASS,
                      ans, cap);
}

DOOR(moybyte_dev_write) {
    const moy_grant_t *gr = dev_grant(a, g, row);
    return gr == NULL ? -MOY_APP_STALE
           : dev_tail(g, f, dev_kernel(gr) ? moy_dev_write(gr->owner, v[0].i, v[1].p, v[1].n)
                      : DEV_PASS, ans, cap);
}

DOOR(moybyte_dev_xfer) {
    const moy_grant_t *gr = dev_grant(a, g, row);
    return gr == NULL ? -MOY_APP_STALE
           : dev_tail(g, f, dev_kernel(gr) ? moy_dev_xfer(gr->owner, v[0].i, v[1].p, v[1].n, ans,
                                                          cap)
                      : DEV_PASS, ans, cap);
}

DOOR(moybyte_dev_set) {
    const moy_grant_t *gr = dev_grant(a, g, row);
    return gr == NULL ? -MOY_APP_STALE
           : dev_tail(g, f, dev_kernel(gr) ? moy_dev_set(gr->owner, v[0].i, (const char *)v[1].p,
                                                         v[1].n)
                      : DEV_PASS, ans, cap);
}

// A handle's number as the 4 bytes of an int32, so one below 0 is no code.
static int32_t dev_number(const moy_grant_t *gr, const fld_t *v, uint8_t *ans, size_t cap) {
    int32_t n;
    if (cap < sizeof n) {
        return -MOY_APP_FULL;
    }
    int32_t r = moy_dev_get(gr->owner, v[0].i, (const char *)v[1].p, v[1].n, &n);
    memcpy(ans, &n, sizeof n);
    return r < 0 ? r : (int32_t)sizeof n;
}

DOOR(moybyte_dev_get) {
    const moy_grant_t *gr = dev_grant(a, g, row);
    return gr == NULL ? -MOY_APP_STALE
           : dev_tail(g, f, dev_kernel(gr) ? dev_number(gr, v, ans, cap) : DEV_PASS, ans, cap);
}

// A compiled process's moybyte.service_running and service_stop: its app's
// service where a kernel tier runs it live -- a Lua, ELF or WASI service
// started under the app's id, the id its grant is made under (moycore_svc_of,
// moy_os_service_of, moy_wasi_service_of; each weak, for an image without
// that tier) -- on the caller's own task: running answers its pid; stop hangs
// it up (its tier's TERM, moycore_svc_term, moy_os_service_term,
// moy_wasi_service_term), names it to the console's scheduler (moy_evq.h,
// THE STOPS ASKED), which ends it as its own stop does once a VM runs, and
// answers 1. Anything else is the door's Python half's
// (Scheduler.own: a service of Python's, none live or one stopping, an app
// that declares none, the service asking of itself), NEEDS_VM where the call
// runs where it was made, so the tier hops it, and handed to the door on the
// VM's task.
#if __has_include("moycore_svc.h")
#include "moycore_svc.h"
#else
uint32_t moycore_svc_of(const char *id, size_t n);
#endif
#pragma weak moycore_svc_of
#if __has_include("moy_os.h")
#include "moy_os.h"
#else
uint32_t moy_os_service_of(const char *id, size_t n);
#endif
#pragma weak moy_os_service_of
#if __has_include("moy_wasi.h") && __has_include("wasm_export.h")
#include "moy_wasi.h"
#else
uint32_t moy_wasi_service_of(const char *id, size_t n);
#endif
#pragma weak moy_wasi_service_of
#if __has_include("moycore_svc.h")
#include "moycore_svc.h"
#else
uint32_t moycore_svc_term(const char *id, size_t n);
#endif
#pragma weak moycore_svc_term
#if __has_include("moy_os.h")
#include "moy_os.h"
#else
uint32_t moy_os_service_term(const char *id, size_t n);
#endif
#pragma weak moy_os_service_term
#if __has_include("moy_wasi.h") && __has_include("wasm_export.h")
#include "moy_wasi.h"
#else
uint32_t moy_wasi_service_term(const char *id, size_t n);
#endif
#pragma weak moy_wasi_service_term
#pragma weak moy_evq_term
// A service the rungs suspended (moy_super.h) is not running: it serves none
// of its wakes, so `service_running` answers 0 for it, as the shell's does.
#if __has_include("moy_super.h")
#include "moy_super.h"
#else
bool moy_super_held(uint32_t pid);
#endif
#pragma weak moy_super_held

DOOR(moybyte_service_running) {
    const moy_grant_t *gr = grant_row(a, g);
    if (gr == NULL) {
        return -MOY_APP_STALE;
    }
    a->counts[row]++;
    uint32_t (*const of[])(const char *, size_t) = {
        moycore_svc_of, moy_os_service_of, moy_wasi_service_of,
    };
    uint32_t (*const term[])(const char *, size_t) = {
        moycore_svc_term, moy_os_service_term, moy_wasi_service_term,
    };
    uint32_t pid = 0u;
    size_t tier = 0;
    for (; tier < sizeof of / sizeof of[0]; tier++) {
        if (of[tier] != NULL && (pid = of[tier](gr->id, gr->id_len)) != 0u) {
            break;
        }
    }
    if (pid != 0u && pid != gr->owner && pid <= (uint32_t)INT32_MAX) {
        if (row == MOY_ROW_MOYBYTE_SERVICE_RUNNING) {
            return moy_super_held != NULL && moy_super_held(pid) ? 0 : (int32_t)pid;
        }
        uint32_t gone = term[tier] != NULL && moy_evq_term != NULL
                        ? term[tier](gr->id, gr->id_len) : 0u;
        if (gone != 0u) {
            moy_evq_term(gone);
            return 1;
        }
    }
    if (f->here || s_door == NULL) {
        return -MOY_APP_NEEDS_VM;
    }
    return s_door(g, f->trow, f->p, f->n, ans, cap);
}
#define door_moybyte_service_stop door_moybyte_service_running

// moybyte.clock: the wall clock in Unix seconds (moy_unix_time, the one epoch
// every tier stamps with), on the caller's own task. Its local time is the
// door's Python half's, which holds the zone (runtime/system/wallclock.py):
// NEEDS_VM where the call runs where it was made, so the tier hops it, and
// handed to the door on the VM's task, which answers ABSENT while NTP has
// not answered. With no VM the zone the console left answers (moy_app_no_vm).
DOOR(moybyte_clock) {
    if (grant_row(a, g) == NULL) {
        return -MOY_APP_STALE;
    }
    a->counts[row]++;
    int64_t t = moy_unix_time();
    if (!v[0].i) {
        return (int32_t)t;
    }
    const moy_app_no_vm_t *z = &a->left;
    if (!vm_up() && moy_clock_state != NULL && t < z->until) {
        if (moy_clock_state(NULL) != MOY_CLOCK_SYNCED) {
            return -MOY_APP_ABSENT;
        }
        int32_t east = z->std;
        for (uint32_t i = 0; i < z->summers; i++) {
            if (t >= z->summer[i][0] && t < z->summer[i][1]) {
                east = z->dst;
            }
        }
        return (int32_t)(t + east);
    }
    if (f->here || s_door == NULL) {
        return -MOY_APP_NEEDS_VM;
    }
    return s_door(g, f->trow, f->p, f->n, ans, cap);
}

// moybyte.name: the door's Python half's (ssh_service.name), and with no VM
// what the console left.
DOOR(moybyte_name) {
    if (grant_row(a, g) == NULL) {
        return -MOY_APP_STALE;
    }
    a->counts[row]++;
    if (!vm_up() && a->left.name[0] != 0) {
        return ans_put(ans, cap, a->left.name, strlen(a->left.name));
    }
    if (f->here || s_door == NULL) {
        return -MOY_APP_NEEDS_VM;
    }
    return s_door(g, f->trow, f->p, f->n, ans, cap);
}

// moybyte.key_public and key_shared: the app's key pair as runtime/system/
// app_keys.py keeps it (the secret's 32 bytes in "system/keys/<app>/<name>"),
// read and worked out on the caller's own task; ABSENT for no pair or a peer
// of small order. Where the caller's task cannot reach the store it is the
// door's Python half's, as moybyte.clock's local time is.
#define KEY_N 32u
#define KEY_NAME_MAX 32u

static bool key_name_ok(const fld_t *x) {
    for (size_t i = 0; i < x->n; i++) {
        uint8_t c = x->p[i];
        if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-')) {
            return false;
        }
    }
    return x->n > 0u && x->n <= KEY_NAME_MAX;
}

DOOR(moybyte_key_public) {
    const moy_grant_t *gr = grant_row(a, g);
    if (gr == NULL) {
        return -MOY_APP_STALE;
    }
    a->counts[row]++;
    uint8_t peer[KEY_N], out[KEY_N];
    size_t pn = 0;
    if (!key_name_ok(&v[0])) {
        return -MOY_APP_BAD;
    }
    if (row == MOY_ROW_MOYBYTE_KEY_SHARED) {
        pn = KEY_N;
        for (size_t i = 0; i < pn; i++) {
            int hi = v[1].n == 2u * KEY_N ? moy_hex_value(v[1].p[2u * i]) : -1;
            int lo = hi < 0 ? -1 : moy_hex_value(v[1].p[2u * i + 1u]);
            if (lo < 0) {
                return -MOY_APP_BAD;
            }
            peer[i] = (uint8_t)(hi << 4 | lo);
        }
    }
    char path[BESIDE_MAX];
    int gate = -1;
    if (gr->owner != 0u && moy_vol_gate_enter != NULL
        && beside(a, "system/keys", gr->id, gr->id_len, (const char *)v[0].p, v[0].n, path)) {
        gate = moy_vol_gate_enter(path);
    }
    if (gate < 0) {
        if (f->here || s_door == NULL) {
            return -MOY_APP_NEEDS_VM;
        }
        return s_door(g, f->trow, f->p, f->n, ans, cap);
    }
    moy_buf_t b = {NULL, 0};
    int rc = moy_fs_read_file(path, KEY_N + 1u, &b);
    moy_vol_gate_leave(gate);
    int32_t r = MOY_CRYPTO_EPOINT;
    if (rc == 0 && b.n == KEY_N) {
        r = moy_crypto_x25519(b.p, KEY_N, peer, pn, out, sizeof out);
    }
    if (rc == 0) {
        memset(b.p, 0, b.n);
    }
    moy_buf_free(&b);
    if (r != (int32_t)KEY_N) {
        return r == MOY_CRYPTO_EPOINT ? -MOY_APP_ABSENT : ans_crypto(r);
    }
    char hex[2u * KEY_N];
    for (size_t i = 0; i < KEY_N; i++) {
        hex[2u * i] = "0123456789abcdef"[out[i] >> 4];
        hex[2u * i + 1u] = "0123456789abcdef"[out[i] & 15u];
    }
    return ans_put(ans, cap, hex, sizeof hex);
}
#define door_moybyte_key_shared door_moybyte_key_public

int moy_app_grant_devs(moy_appabi_t *a, uint32_t h, uint32_t mask) {
    moy_grant_t *g = grant_row(a, h);
    if (g == NULL) {
        return MOY_APP_STALE;
    }
    g->devs = mask;
    return MOY_APP_OK;
}

int moy_app_grant_folder(moy_appabi_t *a, uint32_t h, const char *path, size_t n) {
    moy_grant_t *g = grant_row(a, h);
    if (g == NULL) {
        return MOY_APP_STALE;
    }
    if (n > MOY_APP_FOLDER_MAX || (n > 0u && (path[0] != '/' || memchr(path, 0, n) != NULL))) {
        return MOY_APP_BAD;
    }
    memcpy(g->folder, path, n);
    g->folder[n] = '\0';
    return MOY_APP_OK;
}

const char *moy_app_root(const moy_appabi_t *a) {
    return a->root;
}

static void put_str(char *out, size_t cap, const char *s) {
    size_t n = strlen(s);
    if (cap == 0u) {
        return;
    }
    if (n >= cap) {
        n = 0;                              // one that does not fit is none
    }
    memcpy(out, s, n);
    out[n] = '\0';
}

bool moy_app_dev_places(uint32_t pid, char *folder, size_t fcap, char *root, size_t rcap,
                        int *kind) {
    for (moy_appabi_t *a = s_states; pid != 0u && a != NULL; a = a->next) {
        for (uint32_t s = 0; s < moy_htab_slots(a->grants); s++) {
            uint32_t at = moy_htab_at(a->grants, s);
            const moy_grant_t *g = at != 0u ? grant_row(a, at) : NULL;
            if (g != NULL && g->cls == MOY_GRANT_RUN && g->owner == pid) {
                put_str(folder, fcap, g->folder);
                put_str(root, rcap, a->root);
                *kind = g->kind;
                return true;
            }
        }
    }
    return false;
}

uint32_t moy_app_dev_bit(const char *perm, size_t n) {
    return moy_dev_perm_bit != NULL ? moy_dev_perm_bit(perm, n) : 0u;
}

// -- the C rows a compiled app reaches through the door ---------------------------------

DOOR(damage_all) {
    return ans_rc(moy_app_damage_all(a, g));
}

DOOR(damage_again) {
    return ans_rc(moy_app_damage_again(a, g));
}

// `n` numbers into the answer, each little-endian.
static int32_t ans_ints(const int32_t *x, int n, uint8_t *ans, size_t cap) {
    uint8_t q[20];
    for (int i = 0; i < n; i++) {
        le32(q + 4 * i, (uint32_t)x[i]);
    }
    return ans_put(ans, cap, q, 4u * (size_t)n);
}

DOOR(surface_size) {
    int32_t wh[2] = {0, 0};
    int rc = moy_app_surface_size(a, g, &wh[0], &wh[1]);
    return rc != MOY_APP_OK ? -rc : ans_ints(wh, 2, ans, cap);
}

DOOR(surface_font_scale) {
    return moy_app_surface_font_scale(a, g);
}

DOOR(surface_chrome_scale) {
    return moy_app_surface_chrome_scale(a, g);
}

DOOR(surface_windowed) {
    return moy_app_surface_windowed(a, g);
}

DOOR(surface_bar_h) {
    return moy_app_surface_bar_h(a, g);
}

DOOR(surface_content_rect) {
    int32_t r[4] = {0, 0, 0, 0};
    int rc = moy_app_surface_content_rect(a, g, r);
    return rc != MOY_APP_OK ? -rc : ans_ints(r, 4, ans, cap);
}

DOOR(surface_pointer) {
    int32_t p[5] = {0, 0, 0, 0, 0};
    int rc = moy_app_surface_pointer(a, g, p);
    return rc != MOY_APP_OK ? -rc : ans_ints(p, 5, ans, cap);
}

DOOR(theme_token) {
    int32_t t = 0;
    int rc = moy_app_theme_token(a, g, v[0].i, &t);
    if (rc != MOY_APP_OK) {
        return -rc;
    }
    return t == MOY_TOKEN_ABSENT ? -MOY_APP_ABSENT : t;
}

DOOR(theme_gen) {
    return moy_app_theme_gen(a, g);
}

DOOR(theme_light) {
    return moy_app_theme_light(a, g);
}

DOOR(theme_name) {
    char out[MOY_UF_NAME_MAX + 1u];
    size_t len = 0;
    int rc = (row == MOY_ROW_THEME_NAME ? moy_app_theme_name
              : moy_app_theme_variant)(a, g, out, sizeof out, &len);
    return rc == MOY_APP_OK ? ans_put(ans, cap, out, len) : -rc;
}
#define door_theme_variant door_theme_name

DOOR(files_readable) {
    return moy_app_files_readable(a, g);
}

DOOR(files_ready) {
    return moy_app_files_ready(a, g);
}

DOOR(files_begin) {
    return ans_rc(moy_app_files_begin(a, g));
}

DOOR(files_end) {
    return ans_rc(moy_app_files_end(a, g));
}

DOOR(files_list) {
    char k[MOY_UF_NAME_MAX + 1u];
    moy_buf_t b = {NULL, 0};
    uint32_t cnt;
    if (!text(&v[0], k)) {
        return -MOY_APP_BAD;
    }
    return ans_buf(a, moy_app_files_list(a, g, k, &b, &cnt), &b, ans, cap);
}

DOOR(files_count) {
    char k[MOY_UF_NAME_MAX + 1u];
    uint32_t cnt;
    if (!text(&v[0], k)) {
        return -MOY_APP_BAD;
    }
    int rc = moy_app_files_count(a, g, k, &cnt);
    return rc == MOY_APP_OK ? (int32_t)(cnt & 0x7fffffffu) : -rc;
}

DOOR(files_load) {
    char k[MOY_UF_NAME_MAX + 1u], nm[MOY_UF_NAME_MAX + 1u];
    moy_buf_t b = {NULL, 0};
    int bin;
    if (!text(&v[0], k) || !text(&v[1], nm)) {
        return -MOY_APP_BAD;
    }
    int rc = row == MOY_ROW_FILES_LOAD ? moy_app_files_load(a, g, k, nm, &b, &bin)
             : row == MOY_ROW_FILES_HISTORY ? moy_app_files_history(a, g, k, nm, &b)
             : moy_app_files_history_ops(a, g, k, nm, &b);
    return ans_buf(a, rc, &b, ans, cap);
}
#define door_files_history door_files_load
#define door_files_history_ops door_files_load

DOOR(files_save) {
    char k[MOY_UF_NAME_MAX + 1u], nm[MOY_UF_NAME_MAX + 1u], out[MOY_UF_NAME_MAX + 1u];
    if (!text(&v[0], k) || !text(&v[1], nm)) {
        return -MOY_APP_BAD;
    }
    int rc = moy_app_files_save(a, g, k, nm, (const char *)v[2].p, v[2].n, out);
    return ans_name(rc, out, ans, cap);
}

DOOR(files_delete) {
    char k[MOY_UF_NAME_MAX + 1u], nm[MOY_UF_NAME_MAX + 1u], out[MOY_UF_NAME_MAX + 1u];
    if (!text(&v[0], k) || !text(&v[1], nm)) {
        return -MOY_APP_BAD;
    }
    int rc = (row == MOY_ROW_FILES_DELETE ? moy_app_files_delete
              : row == MOY_ROW_FILES_DUPLICATE ? moy_app_files_duplicate
              : moy_app_files_restore)(a, g, k, nm, out);
    return ans_name(rc, out, ans, cap);
}
#define door_files_duplicate door_files_delete
#define door_files_restore door_files_delete

DOOR(files_rename) {
    char k[MOY_UF_NAME_MAX + 1u], nm[MOY_UF_NAME_MAX + 1u], t[MOY_UF_NAME_MAX + 1u];
    char out[MOY_UF_NAME_MAX + 1u];
    if (!text(&v[0], k) || !text(&v[1], nm) || !text(&v[2], t)) {
        return -MOY_APP_BAD;
    }
    return ans_name(moy_app_files_rename(a, g, k, nm, t, out), out, ans, cap);
}

DOOR(files_move) {
    char k[MOY_UF_NAME_MAX + 1u], nm[MOY_UF_NAME_MAX + 1u], to[MOY_UF_NAME_MAX + 1u];
    char out[MOY_UF_NAME_MAX + 1u];
    if (!text(&v[0], k) || !text(&v[1], nm) || !text(&v[2], to)) {
        return -MOY_APP_BAD;
    }
    return ans_name(moy_app_files_move(a, g, k, nm, to, out), out, ans, cap);
}

// An empty title is none.
DOOR(files_new_name) {
    char k[MOY_UF_NAME_MAX + 1u], t[MOY_UF_NAME_MAX + 1u], out[MOY_UF_NAME_MAX + 1u];
    if (!text(&v[0], k) || !text(&v[1], t)) {
        return -MOY_APP_BAD;
    }
    return ans_name(moy_app_files_new_name(a, g, k, v[1].n ? t : NULL, out), out, ans, cap);
}

DOOR(files_trash_list) {
    moy_buf_t b = {NULL, 0};
    uint32_t cnt;
    return ans_buf(a, moy_app_files_trash_list(a, g, &b, &cnt), &b, ans, cap);
}

DOOR(files_empty_trash) {
    return ans_rc(moy_app_files_empty_trash(a, g));
}

// An empty list of operations or keyframe is none.
DOOR(files_history_commit) {
    char k[MOY_UF_NAME_MAX + 1u], nm[MOY_UF_NAME_MAX + 1u];
    int prune = 0;
    if (!text(&v[0], k) || !text(&v[1], nm)) {
        return -MOY_APP_BAD;
    }
    return ans_rc(moy_app_files_history_commit(
        a, g, k, nm, v[2].n ? (const char *)v[2].p : NULL, v[2].n,
        v[3].n ? (const char *)v[3].p : NULL, v[3].n, &prune));
}

DOOR(prefs_get) {
    size_t len = 0;
    int rc = moy_app_prefs_get(a, g, (const char *)v[0].p, v[0].n, (char *)ans, cap, &len);
    return rc != MOY_APP_OK ? -rc : len > cap ? -MOY_APP_FULL : (int32_t)len;
}

DOOR(prefs_set) {
    return ans_rc(moy_app_prefs_set(a, g, (const char *)v[0].p, v[0].n, (const char *)v[1].p,
                                    v[1].n));
}

DOOR(prefs_clear) {
    return ans_rc(moy_app_prefs_clear(a, g, (const char *)v[0].p, v[0].n));
}

DOOR(wallpaper_load_copy) {
    moy_buf_t b = {NULL, 0};
    return ans_buf(a, moy_app_wallpaper_load_copy(a, g, &b), &b, ans, cap);
}

DOOR(wallpaper_save_copy) {
    return ans_rc(moy_app_wallpaper_save_copy(a, g, (const char *)v[0].p, v[0].n));
}

// The kind's and the name's lengths, each before its bytes.
DOOR(artwork_current) {
    char k[MOY_UF_NAME_MAX + 1u], nm[MOY_UF_NAME_MAX + 1u];
    size_t kl = 0, nl = 0;
    int rc = moy_app_artwork_current(a, g, k, sizeof k, &kl, nm, sizeof nm, &nl);
    if (rc != MOY_APP_OK) {
        return -rc;
    }
    if (8u + kl + nl > cap) {
        return -MOY_APP_FULL;
    }
    le32(ans, (uint32_t)kl);
    memcpy(ans + 4, k, kl);
    le32(ans + 4 + kl, (uint32_t)nl);
    memcpy(ans + 8 + kl, nm, nl);
    return (int32_t)(8u + kl + nl);
}

DOOR(artwork_follow) {
    return ans_rc(moy_app_artwork_follow(a, g, (const char *)v[0].p, v[0].n,
                                         (const char *)v[1].p, v[1].n, (const char *)v[2].p,
                                         v[2].n));
}

DOOR(clipboard_put_text) {
    return ans_rc(moy_app_clip_put_text(a, g, (const char *)v[0].p, v[0].n));
}

DOOR(clipboard_text) {
    size_t len = 0;
    int rc = moy_app_clip_text(a, g, (char *)ans, cap, &len);
    return rc != MOY_APP_OK ? -rc : len > cap ? -MOY_APP_FULL : (int32_t)len;
}

DOOR(clipboard_kind) {
    return moy_app_clip_kind(a, g);
}

DOOR(clipboard_seq) {
    return moy_app_clip_seq(a, g);
}

DOOR(moybyte_random) {
    return ans_crypto(moy_crypto_random(v[0].i, ans, cap));
}

DOOR(moybyte_sha256) {
    return ans_crypto(moy_crypto_sha256(v[0].p, v[0].n, ans, cap));
}

DOOR(moybyte_hmac_sha256) {
    return ans_crypto(moy_crypto_hmac_sha256(v[0].p, v[0].n, v[1].p, v[1].n, ans, cap));
}

DOOR(moybyte_aes_gcm_seal) {
    return ans_crypto(moy_crypto_aes_gcm_seal(v[0].p, v[0].n, v[1].p, v[1].n, ans, cap));
}

DOOR(moybyte_aes_gcm_open) {
    return ans_crypto(moy_crypto_aes_gcm_open(v[0].p, v[0].n, v[1].p, v[1].n, ans, cap));
}

DOOR(moybyte_aes_ctr) {
    return ans_crypto(moy_crypto_aes_ctr(v[0].p, v[0].n, v[1].p, v[1].n, ans, cap));
}

DOOR(moybyte_x25519) {
    return ans_crypto(moy_crypto_x25519(v[0].p, v[0].n, v[1].p, v[1].n, ans, cap));
}

DOOR(moybyte_aes_ccm_seal) {
    return ans_crypto(moy_crypto_aes_ccm_seal(v[0].p, v[0].n, v[1].p, v[1].n, v[2].i, ans, cap));
}

DOOR(moybyte_aes_ccm_open) {
    return ans_crypto(moy_crypto_aes_ccm_open(v[0].p, v[0].n, v[1].p, v[1].n, v[2].i, ans, cap));
}

DOOR(moybyte_ed25519_public) {
    return ans_crypto(moy_crypto_ed25519_public(v[0].p, v[0].n, ans, cap));
}

DOOR(moybyte_ed25519_sign) {
    return ans_crypto(moy_crypto_ed25519_sign(v[0].p, v[0].n, v[1].p, v[1].n, ans, cap));
}

DOOR(moybyte_ed25519_verify) {
    return ans_crypto(moy_crypto_ed25519_verify(v[0].p, v[0].n, v[1].p, v[1].n, v[2].p, v[2].n));
}

// Row `row`'s fields checked against MOY_APP_DOOR_ROWS and its body run. A C
// row the door does not serve (an object the Python binding hands out, a
// codec over pixels, the toolkit's) is BAD.
static int32_t door_c(moy_appabi_t *a, uint32_t g, int row, args_t *f, uint8_t *ans,
                      size_t cap) {
    fld_t v[MOY_APP_DOOR_FIELDS] = {{NULL, 0u, 0}};
    switch (row) {
#define X(r, body, sig) \
    case r: return fields(f, sig, v) ? door_##body(a, g, r, f, v, ans, cap) : -MOY_APP_BAD;
        MOY_APP_DOOR_ROWS(X)
#undef X
        default:
            return -MOY_APP_BAD;
    }
}

static int32_t role(moy_appabi_t *a, uint32_t g, uint32_t row, const uint8_t *arg,
                    size_t n, uint8_t *ans, size_t cap, bool here) {
    if (row >= MOY_APP_TABLE_N || (n && arg == NULL) || (cap && ans == NULL)) {
        return -MOY_APP_BAD;
    }
    int c_row = TABLE[row].c_row;
    if (c_row != MOY_APP_SHELL) {
        args_t f = {arg, n, 0u, 0, row, here};
        int32_t v = door_c(a, g, c_row, &f, ans, cap);
        return f.bad ? -MOY_APP_BAD : v;
    }
    int rc = moy_app_holds(a, g, TABLE[row].role);
    if (rc != MOY_APP_OK) {
        return -rc;
    }
    if (here) {
        return -MOY_APP_NEEDS_VM;
    }
    return s_door == NULL ? -MOY_APP_NEEDS_VM : s_door(g, row, arg, n, ans, cap);
}

int32_t moy_app_role(moy_appabi_t *a, uint32_t g, uint32_t row, const uint8_t *arg,
                     size_t n, uint8_t *ans, size_t cap) {
    return role(a, g, row, arg, n, ans, cap, false);
}

int32_t moy_app_role_here(moy_appabi_t *a, uint32_t g, uint32_t row, const uint8_t *arg,
                          size_t n, uint8_t *ans, size_t cap) {
    return role(a, g, row, arg, n, ans, cap, true);
}

// -- the counters -----------------------------------------------------------------------

uint32_t moy_app_count(const moy_appabi_t *a, int row) {
    return row >= 0 && row < MOY_ROW_N ? a->counts[row] : 0u;
}

const char *moy_app_row_name(int row) {
    return row >= 0 && row < MOY_ROW_N ? ROW_NAMES[row] : NULL;
}

const char *moy_app_role_name(int role) {
    return role >= 0 && role < MOY_ROLE_N ? ROLE_NAMES[role] : NULL;
}
