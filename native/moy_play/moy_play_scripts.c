// moy_play_scripts: a Lua cart's window run's scripts as its state loads them
// (moy_play.h, THE SCRIPTS).

#include <stdio.h>
#include <string.h>

#include "moy_cat.h"
#include "moy_manifest.h"       // libmoy's MOY_SOURCES_MAX
#include "moy_play.h"

_Static_assert(MOY_PLAY_SCRIPTS >= MOY_SOURCES_MAX, "a cart libmoy runs has too many scripts here");

// The code area's Lua chunks (native/moy_store/moy_code.h), where the image
// has an area: an image without one runs every script from its folder.
uint32_t moy_code_lua(const char *key, size_t key_n, const char *path, const uint32_t *after,
                      int nafter);
#pragma weak moy_code_lua

#define AFTER_MAX 3     // images one is built after: moy_code.h's MOY_CODE_AFTER

typedef struct {
    moy_play_scripts_t *s;
    const char *id;
    size_t id_n;
    uint32_t after[AFTER_MAX];
    int nafter;
    int listed;             // the scripts the cart lists, past what `s` holds too
} scripts_ctx_t;

static int script_step(void *ctx, const char *name, size_t n, int main) {
    scripts_ctx_t *c = ctx;
    moy_play_scripts_t *s = c->s;
    if (c->listed++ >= MOY_PLAY_SCRIPTS) {
        return 0;
    }
    uint32_t at = 0;
    if (moy_code_lua != NULL) {
        char key[128], path[sizeof s->folder + MOY_CAT_SCRIPT_MAX + 2];
        int kn = snprintf(key, sizeof key, "%.*s/%s", (int)c->id_n, c->id, name);
        int pn = snprintf(path, sizeof path, "%s/%sc", s->folder, name);
        if (kn > 0 && (size_t)kn < sizeof key && pn > 0 && (size_t)pn < sizeof path) {
            at = moy_code_lua(key, (size_t)kn, path, c->after, c->nafter);
        }
    }
    if (at != 0u && c->nafter < AFTER_MAX) {
        c->after[c->nafter++] = at;
    }
    memcpy(s->name[s->n], name, n + 1u);
    s->at[s->n] = at;
    if (main) {
        s->main = s->n;
    }
    s->n++;
    return 0;
}

static int scripts_entry(void *ctx, const moy_cat_entry_t *e) {
    scripts_ctx_t *c = ctx;
    c->id = e->id;
    c->id_n = e->id_n;
    return moy_cat_lua_order(e, MOY_CAT_LUA_WINDOW, script_step, c) < 0 ? -1 : 0;
}

int moy_play_scripts(const char *folder, moy_play_scripts_t *s, char *err, size_t en) {
    snprintf(err, en, "the cart has no script to run");
    memset(s, 0, sizeof *s);
    s->main = 0xFFu;
    size_t n = strlen(folder);
    if (n == 0 || n >= sizeof s->folder) {
        return -1;
    }
    memcpy(s->folder, folder, n + 1u);
    scripts_ctx_t c = { .s = s };
    if (moy_cat_entry(folder, scripts_entry, NULL, &c) != 0 || s->n == 0) {
        return -1;
    }
    if (c.listed > MOY_PLAY_SCRIPTS) {
        snprintf(err, en, "the cart has %d scripts, and %d fit", c.listed, MOY_PLAY_SCRIPTS);
        return -1;
    }
    return s->n;
}
