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

static int unhex(const char *s, uint8_t *out, size_t n) {
    for (size_t i = 0; i < n; i++) {
        int hi = moy_hex_value((unsigned char)s[2 * i]);
        int lo = moy_hex_value((unsigned char)s[2 * i + 1]);
        if (hi < 0 || lo < 0) {
            return -1;
        }
        out[i] = (uint8_t)(hi << 4 | lo);
    }
    return 0;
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
    if (!moy_json_get(o, oe, "sha256", &v, &ve) || ve - v != 66 || unhex(v + 1, want->sha, 32) != 0) {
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
        return MOY_INST_REFUSED;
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
        return MOY_INST_FAILED;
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

int moy_install_settle(int state, int verifies, int given) {
    if (!verifies || state == MOY_SLOT_INVALID) {
        return MOY_SETTLE_WAIT;
    }
    if (state == MOY_SLOT_ABORTED) {
        return given < 1 ? MOY_SETTLE_RETRY : MOY_SETTLE_WAIT;
    }
    return MOY_SETTLE_BOOT;
}
