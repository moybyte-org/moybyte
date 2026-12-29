// The VM-free rule (moy_play.h has it in words).

#include <stdio.h>
#include <string.h>

#include "moy_json.h"
#include "moy_play.h"
#include "moy_rt.h"
#include "moy_vol.h"

static const char *const NATIVE_PERMS[] = { "graphics", "input", "audio", "multiplayer" };

// What a native game may hold besides (rule 3 has why, and what is left out):
// every row each one opens answers in C on the game's own thread, and what is
// left for the VM runs at the frame's tail (moy_evq.h, THE VM'S WAKE).
// tests/test_vm_free_census.py holds the list to native/os_calls.json.
static const char *const ELF_PERMS[] = {
    "files", "prefs", "clipboard", "notifications", "alarms", "network", "http",
    "pins", "mic", "lora", "ble", "usb", "midi", "camera", "media", "media:url", "leds",
    "house",
};

static const char *const WHY[MOY_PLAY_WHY_COUNT] = {
    "free", "broken", "runtime", "absent", "type", "permission", "import", "native",
};

// native/moy_app's table, where the image carries it: a compiled app's imports
// are read through it (moy_app_wasm.h). Weak: the Zero, which runs no apps,
// and the host's moy_play library have none, and there an app keeps the VM
// (rule 2).
#if __has_include("moy_app.h")
#include "moy_app.h"
#else
int moy_app_role_of(const char *perm, size_t n);
#endif
#pragma weak moy_app_role_of
#if __has_include("moy_app_wasm.h")
#include "moy_app_wasm.h"
#else
int moy_app_wasm_imports(const uint8_t *head, size_t n, moy_app_import_fn fn, void *ctx);
int moy_app_wasm_row_named(const char *name, size_t n);
#endif
#pragma weak moy_app_wasm_imports
#pragma weak moy_app_wasm_row_named
#if __has_include("moy_app.h")
#include "moy_app.h"
#else
int moy_app_table_c_row(uint32_t row);
#endif
#pragma weak moy_app_table_c_row

#define APP_EXT "moybyte.app"
// The most of main.wasm read for its imports: the type and import sections
// lead the module, and a head this long that has not reached the end of the
// imports keeps the VM.
#define HEAD_MAX 4096u

const char *moy_play_why_name(uint8_t why) {
    return why < MOY_PLAY_WHY_COUNT ? WHY[why] : "?";
}

static bool is_str(moy_cat_json_t f) {
    return f.v != NULL && *f.v == '"';
}

static bool str_is(moy_cat_json_t f, const char *s) {
    return is_str(f) && moy_json_str_is(f.v, f.e, s, strlen(s));
}

static bool perm_in(const char *v, const char *e, const char *const *set, size_t n) {
    for (size_t i = 0; *v == '"' && i < n; i++) {
        if (moy_json_str_is(v, e, set[i], strlen(set[i]))) {
            return true;
        }
    }
    return false;
}

#define PERM_IN(v, e, set) perm_in(v, e, set, sizeof(set) / sizeof(set[0]))

// A permission a compiled or native game holds with no VM: `full_access`,
// which every native cart asks for (the SDK's check refuses one without it)
// and which decides only whether an unsigned module loads; and a folder grant
// ("files:<folder>"), which the run reads through its files, whose mounts the
// run's open registered in C (native/moy_store/moy_files.h, A FOLDER GRANT).
static bool module_perm(const char *v, const char *e) {
    return *v == '"' && ((e - v > 8 && memcmp(v + 1, "files:", 6) == 0)
                         || moy_json_str_is(v, e, "full_access", 11));
}

// A permission a compiled app may hold VM-free: one whose role's rows it
// imports are C-served (its imports decide, below). "files:<folder>" is files.
static bool role_perm(const char *v, const char *e) {
    char p[24];
    size_t n = moy_json_strlen(v, e);
    if (*v != '"' || n >= sizeof(p) || moy_app_role_of == NULL) {
        return false;
    }
    moy_json_str(v, e, p);
    p[n] = 0;
    const char *colon = strchr(p, ':');
    return moy_app_role_of(p, colon != NULL ? (size_t)(colon - p) : n) >= 0;
}

// A device lease a native game or a compiled app may hold: the kernel's device table
// (native/moy_kernel/moy_dev.h) serves every lease kind on the program's own
// task and takes it without MOY_LEASE_VM. What keeps the VM for a lease is
// one a VM process holds at the launch (moy_play_stop.c's verdict), never the
// permission that names it.
static bool lease_perm(const char *v, const char *e) {
    return *v == '"' && moy_json_strlen(v, e) > 6 && memcmp(v + 1, "lease:", 6) == 0;
}

// Whether the entry's "extensions" list names `name`.
static bool declares(const moy_cat_entry_t *e, const char *name) {
    moy_json_iter_t it;
    const char *k, *ke, *v, *ve;
    if (e->extensions.v == NULL || *e->extensions.v != '[') {
        return false;
    }
    moy_json_iter(&it, e->extensions.v, e->extensions.e);
    while (moy_json_next(&it, &k, &ke, &v, &ve)) {
        if (*v == '"' && moy_json_str_is(v, ve, name, strlen(name))) {
            return true;
        }
    }
    return false;
}

// The extensions whose data the Python console hands a compiled run before
// its load (device/moycore_glue.py's WasmRun), its event world's settings among
// them, and the prefs, whose grant the Player makes: a cart declaring one keeps the VM, its extension named as the
// import.
static const char *const VM_EXTS[] = { "moybyte.scenes", "moybyte.images", "moybyte.prefs",
                                      "moybyte.world" };

typedef struct {
    char *imp;
    size_t cap;
    bool kept;
} imports_t;

static int import_seen(void *ctx, const uint8_t *mod, size_t mn, const uint8_t *name,
                       size_t nn) {
    imports_t *c = ctx;
    if (mn != sizeof(APP_EXT) - 1u || memcmp(mod, APP_EXT, mn) != 0) {
        return 0;
    }
    int row = moy_app_wasm_row_named((const char *)name, nn);
    if (row >= 0 && moy_app_table_c_row((uint32_t)row) >= 0) {
        return 0;
    }
    if (c->imp != NULL && c->cap) {
        snprintf(c->imp, c->cap, "%s.%.*s", APP_EXT, (int)nn, (const char *)name);
    }
    c->kept = true;
    return 1;
}

// Rule 3 for a compiled app: every import it makes from the app extension is
// a C-served row. Its module's head is read from the cart's folder; one that
// cannot be read, or whose imports do not parse inside HEAD_MAX, keeps it.
static bool imports_free(const char *path, const moy_cat_entry_t *e, char *imp,
                         size_t cap) {
    char p[320];
    if (imp != NULL && cap) {
        imp[0] = 0;
    }
    if (e->main == NULL || snprintf(p, sizeof(p), "%s/%.*s", path, (int)e->main_n, e->main)
                               >= (int)sizeof(p)) {
        return false;
    }
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f = NULL;
    uint8_t *head = moy_store_alloc(HEAD_MAX);
    size_t got = 0;
    if (head == NULL) {
        return false;
    }
    int gated = moy_vol_gate_enter(p);
    int r = moy_vol_at(p, &v, &rest);
    if (r == 0) {
        r = moy_vol_open(&v, rest, MOY_VOL_READ, &f);
    }
    while (r == 0 && got < HEAD_MAX) {
        size_t n = 0;
        r = moy_vol_read(f, head + got, HEAD_MAX - got, &n);
        if (n == 0) {
            break;
        }
        got += n;
    }
    if (f != NULL) {
        moy_vol_close(f);
    }
    moy_vol_gate_leave(gated);
    imports_t c = { imp, cap, false };
    bool ok = r == 0 && moy_app_wasm_imports(head, got, import_seen, &c) == 0 && !c.kept;
    moy_store_free(head, HEAD_MAX);
    return ok;
}

// Whether a manifest field is a list holding anything.
static bool has_chips(moy_cat_json_t f) {
    if (f.v == NULL || *f.v != '[') {
        return false;
    }
    for (const char *c = f.v + 1; c < f.e; c++) {
        if (*c != ' ' && *c != '\t' && *c != '\n' && *c != '\r') {
            return *c != ']';
        }
    }
    return false;
}

static uint8_t verdict(const char *path, const moy_cat_entry_t *e, uint32_t flags, char *imp,
                       size_t cap) {
    if (cap) {
        imp[0] = 0;
    }
    if (e->broken != NULL) {
        return MOY_PLAY_WHY_BROKEN;
    }
    // 1: the runtime, with the store's default; a cart that names native
    // chips runs the module the launch says the console picked, and keeps
    // the VM where no launch said (the census).
    bool elf = (flags & MOY_PLAY_ELF) != 0u;
    if (has_chips(e->native) && !elf && !(flags & MOY_PLAY_WASM)) {
        return MOY_PLAY_WHY_RUNTIME;
    }
    const moy_rt_ops_t *rt = NULL;
    if (elf) {
        // the native module's run: rules 2 and 3 below, as a game's
    } else if (e->runtime.v == NULL) {
        if (!e->spec) {
            return MOY_PLAY_WHY_RUNTIME;            // "python"
        }
        rt = moy_rt_get("lua");
        if (rt == NULL) {
            return MOY_PLAY_WHY_NORT;
        }
    } else if (str_is(e->runtime, "lua") || str_is(e->runtime, "wasm")) {
        rt = moy_rt_get(str_is(e->runtime, "lua") ? "lua" : "wasm");
        if (rt == NULL) {
            return MOY_PLAY_WHY_NORT;
        }
    } else {
        return MOY_PLAY_WHY_RUNTIME;
    }
    if (rt != NULL && rt->vm) {
        return MOY_PLAY_WHY_RUNTIME;
    }
    // 2: a game, with the store's default; or a compiled app, or a compiled
    // game declaring the app extension, where the image reads its imports.
    bool wasm = !elf && str_is(e->runtime, "wasm");
    bool app = path != NULL && wasm && (str_is(e->type, "app") || declares(e, APP_EXT))
               && moy_app_wasm_imports != NULL && moy_app_wasm_row_named != NULL
               && moy_app_table_c_row != NULL;
    if (!app && (e->type.v == NULL ? !e->spec : !str_is(e->type, "game"))) {
        return MOY_PLAY_WHY_TYPE;
    }
    // 3: the native set, or none at all; for a native or compiled game also
    // `full_access` and a folder grant; for a native game also ELF_PERMS and a
    // device lease; for a compiled app also the permissions of roles and
    // device leases, whose rows it imports decide.
    if (e->permissions.v != NULL) {
        if (*e->permissions.v != '[') {
            return MOY_PLAY_WHY_PERM;
        }
        moy_json_iter_t it;
        const char *k, *ke, *v, *ve;
        moy_json_iter(&it, e->permissions.v, e->permissions.e);
        while (moy_json_next(&it, &k, &ke, &v, &ve)) {
            if (!PERM_IN(v, ve, NATIVE_PERMS) && !((elf || wasm) && module_perm(v, ve))
                && !(elf && (PERM_IN(v, ve, ELF_PERMS) || lease_perm(v, ve)))
                && !(app && (role_perm(v, ve) || lease_perm(v, ve)))) {
                if (*v == '"' && moy_json_strlen(v, ve) < cap) {
                    imp[moy_json_str(v, ve, imp)] = 0;
                }
                return MOY_PLAY_WHY_PERM;
            }
        }
        if (it.bad) {
            return MOY_PLAY_WHY_PERM;
        }
    }
    for (size_t i = 0; wasm && i < sizeof(VM_EXTS) / sizeof(VM_EXTS[0]); i++) {
        if (declares(e, VM_EXTS[i])) {
            if (imp != NULL && cap) {
                snprintf(imp, cap, "%s", VM_EXTS[i]);
            }
            return MOY_PLAY_WHY_IMPORT;
        }
    }
    if (app && !imports_free(path, e, imp, cap)) {
        return MOY_PLAY_WHY_IMPORT;
    }
    return elf ? MOY_PLAY_WHY_NATIVE : MOY_PLAY_FREE;
}

bool moy_play_is_game(const moy_cat_entry_t *e) {
    return e->broken == NULL && (e->type.v == NULL ? e->spec != 0 : str_is(e->type, "game"));
}

bool moy_play_vm_free(const moy_cat_entry_t *e, uint8_t *why) {
    return moy_play_vm_free_at(NULL, e, why, NULL, 0);
}

bool moy_play_vm_free_as(const char *path, const moy_cat_entry_t *e, uint32_t flags,
                         uint8_t *why, char *name, size_t cap) {
    uint8_t w = verdict(path, e, flags, name, cap);
    if (why != NULL) {
        *why = w;
    }
    return w == MOY_PLAY_FREE;
}

bool moy_play_vm_free_at(const char *path, const moy_cat_entry_t *e, uint8_t *why,
                         char *imp, size_t cap) {
    uint8_t w = verdict(path, e, 0u, imp, cap);
    if (why != NULL) {
        *why = w;
    }
    return w == MOY_PLAY_FREE;
}

int moy_play_census_line(const moy_cat_entry_t *e, char *out, size_t n) {
    return moy_play_census_line_at(NULL, e, out, n);
}

int moy_play_census_line_at(const char *path, const moy_cat_entry_t *e, char *out,
                            size_t n) {
    char rt[32] = "";
    if (e->runtime.v == NULL) {
        snprintf(rt, sizeof(rt), "%s", e->spec ? "lua" : "python");
    } else if (*e->runtime.v == '"' && moy_json_strlen(e->runtime.v, e->runtime.e) < sizeof(rt)) {
        rt[moy_json_str(e->runtime.v, e->runtime.e, rt)] = 0;
    } else {
        snprintf(rt, sizeof(rt), "?");
    }
    uint8_t why = 0;
    char name[64];
    bool free_ = moy_play_vm_free_at(path, e, &why, name, sizeof(name));
    return snprintf(out, n, "%s %s %s%s%s", rt, free_ ? "free" : "vm", moy_play_why_name(why),
                    name[0] ? " " : "", name);
}
