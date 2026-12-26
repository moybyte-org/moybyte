// The installer's decisions (moy_install.h).

#include "moy_install.h"

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_codec.h"
#include "moy_json.h"
#include "moy_ota.h"

static void say(char *why, size_t cap, const char *fmt, ...) {
    if (why == NULL || cap == 0) {
        return;
    }
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(why, cap, fmt, ap);
    va_end(ap);
}

int moy_install_judge(const char *text, size_t n, const char *board, const moy_ota_key_t *keys,
                      int nkeys, moy_inst_want_t *want, char *why, size_t cap) {
    if (moy_ota_judge(text, n, board, 1, keys, nkeys, why, cap) != MOY_OTA_OK) {
        return -1;
    }
    const char *v, *ve;
    const char *o = moy_json_ws(text, text + n);
    const char *oe = moy_json_value(o, text + n, 0);
    if (oe == NULL || !moy_json_get(o, oe, "size", &v, &ve) || moy_json_kind(v, ve) != MOY_JSON_INT
        || ve - v > 10) {
        say(why, cap, "the manifest names no size");
        return -1;
    }
    unsigned long size = strtoul(v, NULL, 10);
    if (size == 0 || size > 0xFFFFFFFFul) {
        say(why, cap, "the manifest names no size");
        return -1;
    }
    want->size = (uint32_t)size;
    if (!moy_json_get(o, oe, "sha256", &v, &ve) || ve - v != 66 || !moy_hex_decode(v + 1, 64, want->sha, 32)) {
        say(why, cap, "the manifest names no sha256");
        return -1;
    }
    return 0;
}

static size_t step(uint32_t off, uint32_t len) {
    return len - off < MOY_INST_CHUNK ? len - off : MOY_INST_CHUNK;
}

static void progress(const moy_inst_ops_t *o, int stage, uint32_t done, uint32_t len) {
    if (o->progress != NULL) {
        o->progress(o->ctx, stage, (int)((uint64_t)done * 1000u / len));
    }
}

// The staged bytes hashed: 0 when they are the manifest's.
static int source_is(const moy_inst_ops_t *o, const moy_inst_want_t *w) {
    uint8_t got[32];
    o->hash_start(o->ctx);
    for (uint32_t off = 0; off < w->size; off += MOY_INST_CHUNK) {
        size_t n = step(off, w->size);
        if (o->src_read(o->ctx, off, o->buf, n) != 0) {
            o->hash_end(o->ctx, got);
            return -1;
        }
        o->hash_add(o->ctx, o->buf, n);
        progress(o, MOY_INST_CHECKING, off + (uint32_t)n, w->size);
    }
    o->hash_end(o->ctx, got);
    return memcmp(got, w->sha, 32) == 0 ? 0 : -1;
}

// The slot read back and hashed: 0 when it holds the manifest's image.
static int slot_is(const moy_inst_ops_t *o, const moy_inst_want_t *w) {
    uint8_t got[32];
    o->hash_start(o->ctx);
    for (uint32_t off = 0; off < w->size; off += MOY_INST_CHUNK) {
        size_t n = step(off, w->size);
        if (o->read(o->ctx, off, o->buf, n) != 0) {
            o->hash_end(o->ctx, got);
            return -1;
        }
        o->hash_add(o->ctx, o->buf, n);
        progress(o, MOY_INST_VERIFYING, off + (uint32_t)n, w->size);
    }
    o->hash_end(o->ctx, got);
    return memcmp(got, w->sha, 32) == 0 ? 0 : -1;
}

int moy_install_run(const moy_inst_ops_t *o, const moy_inst_want_t *w, uint32_t image_len,
                    char *why, size_t cap) {
    // 1: refused here, nothing touched.
    if (w->size != image_len) {
        say(why, cap, "the image is %lu bytes, its manifest's %lu",
            (unsigned long)image_len, (unsigned long)w->size);
        return MOY_INST_REFUSED;
    }
    if (w->size > o->slot_size) {
        say(why, cap, "the image is %lu bytes, the slot %lu", (unsigned long)w->size,
            (unsigned long)o->slot_size);
        return MOY_INST_REFUSED;
    }
    if (o->power_low != NULL && o->power_low(o->ctx)) {
        say(why, cap, "the battery is too low to install");
        return MOY_INST_LOW;
    }
    if (!o->stream && source_is(o, w) != 0) {
        say(why, cap, "the staged image is not its manifest's sha256");
        return MOY_INST_REFUSED;
    }
    // 2: from here a cut boots the installer again.
    if (o->boot(o->ctx, MOY_INST_TO_INSTALLER) != 0) {
        say(why, cap, "the next boot cannot be pointed at the installer");
        return MOY_INST_FAILED;
    }
    // 3
    uint32_t span = (w->size + MOY_INST_SECTOR - 1) & ~(MOY_INST_SECTOR - 1);
    if (o->erase(o->ctx, 0, span) != 0) {
        say(why, cap, "the slot did not erase");
        return MOY_INST_FAILED;
    }
    for (uint32_t off = 0; off < w->size; off += MOY_INST_CHUNK) {
        size_t n = step(off, w->size);
        if (o->src_read(o->ctx, off, o->buf, n) != 0) {
            say(why, cap, "the image did not read at %lu", (unsigned long)off);
            return MOY_INST_FAILED;
        }
        if (o->write(o->ctx, off, o->buf, n) != 0) {
            say(why, cap, "the slot did not write at %lu", (unsigned long)off);
            return MOY_INST_FAILED;
        }
        progress(o, MOY_INST_WRITING, off + (uint32_t)n, w->size);
    }
    if (slot_is(o, w) != 0) {
        say(why, cap, "the slot does not read back as the image");
        return MOY_INST_FAILED;
    }
    if (o->verify(o->ctx, w->size) != 0) {
        say(why, cap, "the slot's image does not verify");
        return MOY_INST_BAD;
    }
    // 4: the slot boots only now.
    if (o->fresh != NULL && o->fresh(o->ctx) != 0) {
        say(why, cap, "the boot count did not reset");
        return MOY_INST_FAILED;
    }
    if (o->boot(o->ctx, MOY_INST_TO_SLOT) != 0) {
        say(why, cap, "the next boot cannot be pointed at the slot");
        return MOY_INST_FAILED;
    }
    o->consume(o->ctx);
    return MOY_INST_DONE;
}

int moy_install_settle(int state, int verifies, int fault, int *given) {
    if (!verifies || state == MOY_SLOT_INVALID) {
        return MOY_SETTLE_WAIT;
    }
    if (state == MOY_SLOT_ABORTED) {
        int cost = fault ? MOY_INST_FAULT : 1;
        if (*given + cost > MOY_INST_RETRIES * MOY_INST_FAULT) {
            return MOY_SETTLE_WAIT;
        }
        *given += cost;
        return MOY_SETTLE_RETRY;
    }
    *given = 0;
    return MOY_SETTLE_BOOT;
}

int moy_install_restore(int settled, uint32_t old_tag, uint32_t restored) {
    return settled == MOY_SETTLE_WAIT && old_tag != 0u && old_tag != restored;
}

static void move(const moy_inst_card_t *o, const char *from, const char *to) {
    if (!o->has(o->ctx, from)) {
        return;
    }
    if (o->has(o->ctx, to)) {
        o->drop(o->ctx, to);
    }
    if (o->rename(o->ctx, from, to) != 0) {
        o->drop(o->ctx, from);
    }
}

void moy_install_consume(const moy_inst_card_t *o) {
    if (!o->has(o->ctx, "new.json")) {
        return;                         // moved already: its last name goes last
    }
    if (o->has(o->ctx, "cur.json")) {
        move(o, "cur.bin", "old.bin");
        move(o, "cur.json", "old.json");
    }
    move(o, "new.bin", "cur.bin");
    move(o, "new.json", "cur.json");
}

void moy_install_restored(const moy_inst_card_t *o) {
    static const char *const cur[] = {"cur.json", "cur.bin"}, *const old[] = {"old.json", "old.bin"};
    for (int i = 0; i < 2; i++) {
        if (o->has(o->ctx, cur[i]) && o->drop(o->ctx, cur[i]) != 0) {
            return;
        }
    }
    for (int i = 0; i < 2; i++) {
        if (o->rename(o->ctx, old[i], cur[i]) != 0) {
            return;
        }
    }
}

static int str_of(const char *v, const char *ve, char *out, size_t cap) {
    if (moy_json_kind(v, ve) != MOY_JSON_STR || moy_json_strlen(v, ve) >= cap
        || moy_json_strlen(v, ve) == 0) {
        return -1;
    }
    out[moy_json_str(v, ve, out)] = '\0';
    return 0;
}

int moy_install_channel_url(const char *text, size_t n, const char *channel, char *out,
                            size_t cap) {
    const char *te = text + n, *v, *ve;
    const char *o = moy_json_ws(text, te);
    const char *oe = moy_json_value(o, te, 0);
    if (oe == NULL || moy_json_kind(o, oe) != MOY_JSON_OBJ || !moy_json_get(o, oe, "channels", &v, &ve)
        || moy_json_kind(v, ve) != MOY_JSON_OBJ) {
        return -1;
    }
    const char *c = v, *ce = ve, *u, *ue;
    if ((moy_json_get(c, ce, channel, &u, &ue) && str_of(u, ue, out, cap) == 0)
        || (moy_json_get(c, ce, "stable", &u, &ue) && str_of(u, ue, out, cap) == 0)) {
        return 0;
    }
    moy_json_iter_t it;
    moy_json_iter(&it, c, ce);
    const char *k, *ke;
    if (moy_json_next(&it, &k, &ke, &u, &ue) && str_of(u, ue, out, cap) == 0) {
        return 0;                   // the first
    }
    return -1;
}

int moy_install_offer(const char *text, size_t n, const moy_inst_want_t *want,
                      const uint8_t *table, size_t tn, const uint8_t *slot_sha, char *why,
                      size_t cap) {
    const char *te = text + n, *v, *ve;
    const char *o = moy_json_ws(text, te);
    const char *oe = moy_json_value(o, te, 0);
    char layout[MOY_OTA_LAYOUT_HEX + 1];
    if (oe != NULL && moy_json_get(o, oe, "layout", &v, &ve) && str_of(v, ve, layout,
                                                                         sizeof(layout)) == 0) {
        char bare[MOY_OTA_LAYOUT_HEX + 1], area[MOY_OTA_LAYOUT_HEX + 1];
        if (moy_ota_layout_of(table, tn, 0, bare) != 0 || moy_ota_layout_of(table, tn, 1, area) != 0
            || (strcmp(layout, bare) != 0 && strcmp(layout, area) != 0)) {
            say(why, cap, "the image is for another partition table");
            return MOY_OFFER_TABLE;
        }
    }
    if (slot_sha != NULL && memcmp(slot_sha, want->sha, 32) == 0) {
        say(why, cap, "the image offered is the one that does not start");
        return MOY_OFFER_SAME;
    }
    return MOY_OFFER_TAKE;
}
