// moy_play on the host, by ctypes (runtime/play_binding.py): the runtime
// map's rows a host image has, and the census's question of one cart folder.

#include <stdio.h>
#include <string.h>

#include "moy_play.h"
#include "moy_rt.h"

static const moy_rt_ops_t LUA = { "lua", NULL, NULL, false };
static const moy_rt_ops_t WASM = { "wasm", NULL, NULL, false };

// The host's rows: which of the two runtimes this image takes.
void moy_play_host_runtimes(int lua, int wasm) {
    moy_rt_remove("lua");
    moy_rt_remove("wasm");
    if (lua) {
        moy_rt_add(&LUA);
    }
    if (wasm) {
        moy_rt_add(&WASM);
    }
}

// The kernel's crash record on the host: the GAME role's id and process.
static struct {
    char id[24];
    uint32_t pid;
} s_rec;

void moy_kernel_arm(int role, const char *id) {
    (void)role;
    snprintf(s_rec.id, sizeof(s_rec.id), "%s", id != NULL ? id : "");
    if (s_rec.id[0] == '\0') {
        s_rec.pid = 0u;
    }
}

void moy_kernel_arm_pid(uint32_t pid) {
    s_rec.pid = pid;
}

const char *moy_play_host_named(uint32_t *pid) {
    *pid = s_rec.pid;
    return s_rec.id;
}

// The task watchdog on the host: how often it was fed.
static uint32_t s_fed;

void moy_kernel_feed(void) {
    s_fed++;
}

uint32_t moy_play_host_fed(void) {
    return s_fed;
}

typedef struct {
    const char *path;
    char *out;
    size_t n;
    uint32_t flags;
} census_t;

static int one(void *ctx, const moy_cat_entry_t *e) {
    census_t *c = ctx;
    if (c->flags == 0u) {
        moy_play_census_line_at(c->path, e, c->out, c->n);
        return 0;
    }
    uint8_t why = 0;
    char name[64];
    bool free_ = moy_play_vm_free_as(c->path, e, c->flags, &why, name, sizeof(name));
    snprintf(c->out, c->n, "%s %s %s%s%s", (c->flags & MOY_PLAY_ELF) ? "elf" : "wasm",
             free_ ? "free" : "vm", moy_play_why_name(why), name[0] ? " " : "", name);
    return 0;
}

// "<runtime> <free|vm> <why>" for the cart folder at `path`; -1 when it is no
// cart.
int moy_play_census(const char *path, char *out, size_t n) {
    census_t c = { path, out, n, 0u };
    out[0] = 0;
    return moy_cat_entry(path, one, NULL, &c) == 0 && out[0] ? 0 : -1;
}

// The same for a run of the module a launch picked (MOY_PLAY_ELF or
// MOY_PLAY_WASM in `flags`), as moy_play_launch judges it.
int moy_play_census_as(const char *path, uint32_t flags, char *out, size_t n) {
    census_t c = { path, out, n, flags };
    out[0] = 0;
    return moy_cat_entry(path, one, NULL, &c) == 0 && out[0] ? 0 : -1;
}

// The tick model's size, so the ctypes mirror of moy_tick_t refuses a layout
// that drifted from the header's.
#include "moy_tick.h"

size_t moy_play_tick_size(void) {
    return sizeof(moy_tick_t);
}
