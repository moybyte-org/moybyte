// The console as a device in the house, by handle (native/moy_kernel/moy_dev.h's
// house row): moy_house's calls for a compiled program and a Lua one.

#include "moy_cold.h"

#include "moy_dev.h"
#include "moy_dev_kinds.h"
#include "moy_evq.h"
#include "moy_house.h"

// What plays, by its name; "-" as it was.
static bool playing(const word_t *w, int64_t *v) {
    static const char *const NAMES[] = { "-", "idle", "playing", "paused" };
    for (int i = 0; i <= MOY_HOUSE_PAUSED; i++) {
        if (moy_dev_is(w->v, w->vn, NAMES[i])) {
            *v = i > 0 ? i : -1;
            return true;
        }
    }
    return false;
}

static int32_t house_set(uint32_t slot, uint32_t pid, const char *cfg, size_t n) {
    static const struct {
        const char *k;
        int16_t most;
    } WORDS[] = { { "speaker", 1 }, { "screen", 1 }, { "message", 1 }, { "play", 0 }, { "volume", 100 }, { "muted", 1 }, { "on", 1 }, { "level", 100 } };
    enum { KINDS_ = sizeof WORDS / sizeof WORDS[0], THINGS = 3 };
    int64_t v[KINDS_] = { 0, 0, 0, -1, -1, -1, -1, -1 };
    bool offers = false, says = false;
    words_t it = { cfg, cfg + n };
    word_t w;
    int got;
    (void)slot;
    while ((got = moy_dev_word(&it, &w)) > 0) {
        int i = 0;
        while (i < KINDS_ && !moy_dev_is(w.k, w.kn, WORDS[i].k)) {
            i++;
        }
        if (i == KINDS_ || !(i == THINGS ? playing(&w, &v[i])
                             : moy_dev_in_range(&w, i < THINGS ? 0 : -1, WORDS[i].most, &v[i]))) {
            return MOY_DEV_EBAD;
        }
        offers |= i < THINGS;
        says |= i >= THINGS;
    }
    if (got < 0 || (offers && says)) {
        return MOY_DEV_EBAD;
    }
    int rc = 0;
    if (offers) {
        rc = moy_house_open(pid, (uint32_t)(v[0] * MOY_HOUSE_SPEAKER | v[1] * MOY_HOUSE_SCREEN
                                            | v[2] * MOY_HOUSE_MESSAGE));
    } else if (says) {
        rc = moy_house_say(pid, (int)v[3], (int)v[4], (int)v[5], (int)v[6], (int)v[7]);
    }
    return moy_dev_errno(rc);
}

static int32_t house_open(uint32_t slot, uint32_t pid, uint32_t perms, const char *cfg, size_t cn) {
    (void)perms;
    return house_set(slot, pid, cfg, cn);
}

static void house_close(uint32_t slot, uint32_t pid) {
    (void)slot;
    moy_house_close(pid);
}

// A wish as its words (moy_house.h), 0 for none.
static int32_t house_read(uint32_t slot, uint32_t pid, uint8_t *out, size_t cap) {
    (void)slot;
    return moy_dev_errno(moy_house_read(pid, out, cap));
}

static int32_t house_get(uint32_t slot, uint32_t pid, const char *what, size_t n, int32_t *v) {
    (void)slot;
    int st = moy_house_state(pid);
    if (moy_dev_is(what, n, "again")) {     // (a language's on(): what waits from before it)
        if (st >= 0) {
            moy_evq_tell(pid, MOY_HOUSE_EVENT);
        }
        return moy_dev_value(v, st >= 0);
    }
    return moy_dev_is(what, n, "state") ? moy_dev_value(v, st < 0 ? MOY_HOUSE_OFF : st)
                                        : MOY_DEV_EBAD;
}

const moy_dev_ops_t moy_dev_house = {
    .open = house_open, .close = house_close, .read = house_read, .set = house_set,
    .get = house_get,
};
