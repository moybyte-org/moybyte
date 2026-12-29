// moy_super: the one supervisor of background callbacks (moy_super.h has the
// ladder).

#include "moy_platform.h"

#include "moy_super.h"

#include <stdio.h>
#include <string.h>

#include "moy_behind.h"
#include "moy_evq.h"
#include "moy_screen_slot.h"
#include "moy_sync.h"

// The OS log (moy_log.h), where the image has it.
#include "moy_log.h"
#pragma weak moy_log_write
enum { LOG_ERR = 3, LOG_WARNING = 4, LOG_INFO = 6 };

typedef struct {
    uint32_t pid;               // 0: a free row
    uint32_t age;               // when it was last charged, to forget the oldest
    int64_t since;              // its last overrun, or the last rung it healed
    uint8_t overruns;
    uint8_t strikes;
    uint8_t held : 1;           // suspended since `since`, for its `pauses`th pause
    uint8_t tell : 1;           // nobody was told of this series yet
    uint8_t over : 1;           // its pause ended, not logged yet
    uint8_t pauses;             // how many pauses in a row
    uint32_t freed_s;           // when the last one ended
} row_t;

static row_t (*s_row)[MOY_SUPER_ROWS];  // made at the first overrun (moy_sync.h's THE TABLE)
typedef struct {
    uint32_t app;               // its id's hash, 0: free
    uint32_t at_s;
} told_t;

static told_t (*s_told)[MOY_SUPER_TOLD];  // made at the first telling: a board with no screen has none
static uint32_t s_age;
static MOY_SYNC_LOCK_T s_lock = MOY_SYNC_LOCK_INIT;

#ifdef MOY_ON_BOARD
#define now_us moy_now_us
#else
int64_t moy_super_ahead_us;

static int64_t now_us(void) {
    return moy_now_us() + moy_super_ahead_us;
}
#endif

// The `n`th pause in a row, from 1, in seconds.
static uint32_t pause_s(uint32_t n) {
    static const uint16_t s[] = MOY_SUPER_PAUSES;
    const uint32_t last = sizeof s / sizeof *s;
    return s[(n < last ? n : last) - 1u];
}

// What is left of `r`'s pause, 0 where it is over or `r` is not suspended.
static int64_t left_us(const row_t *r, int64_t now) {
    if (!r->held) {
        return 0;
    }
    int64_t left = r->since + (int64_t)pause_s(r->pauses) * 1000000 - now;
    return left > 0 ? left : 0;
}

static void say(int level, uint32_t pid, const char *text) {
    if (moy_log_write != NULL) {
        moy_log_write(level, pid, text, strlen(text));
    }
}

// `pid`'s row, made where `make` (the oldest forgotten): NULL for none, or
// no table. Under the lock.
static row_t *row_of(uint32_t pid, bool make) {
    row_t *oldest = NULL;
    for (uint32_t i = 0; s_row != NULL && i < MOY_SUPER_ROWS; i++) {
        row_t *r = &(*s_row)[i];
        if (r->pid == pid) {
            return r;
        }
        if (oldest == NULL || (oldest->pid != 0 && (r->pid == 0 || r->age < oldest->age))) {
            oldest = r;
        }
    }
    if (!make || oldest == NULL) {
        return NULL;
    }
    memset(oldest, 0, sizeof *oldest);
    oldest->pid = pid;
    return oldest;
}

// The pause `r` stood out, ended, and the rungs it healed by now
// (moy_super.h): one for each MOY_SUPER_HEAL_US since its last overrun, a
// strike before the warning. Under the lock.
static void heal(row_t *r, int64_t now) {
    if (r->held && left_us(r, now) == 0) {
        r->held = 0;
        r->over = 1;
        r->overruns = 0;
        r->strikes = 0;
        r->since += (int64_t)pause_s(r->pauses) * 1000000;
        r->freed_s = (uint32_t)(r->since / 1000000);
    }
    while (!r->held && r->overruns != 0u && now - r->since >= MOY_SUPER_HEAL_US) {
        if (r->strikes != 0u) {
            r->strikes--;
            r->overruns--;
        } else {
            r->overruns = 0;
        }
        r->since += MOY_SUPER_HEAL_US;
    }
}

// Whether `pid` has a screen the console shows (moy_super.h: its wakes are
// frames).
static bool on_screen(uint32_t pid) {
    int w, h, depth;
    return moy_screen_slot_size(pid, &w, &h, &depth) == 0;
}

int moy_super_charge(uint32_t pid, uint32_t cost_us, bool aborted) {
    if (pid <= 1u || (!aborted && (cost_us <= MOY_SUPER_SLICE_US || on_screen(pid)
                                   || moy_behind_stands()))) {
        return MOY_SUPER_FINE;
    }
    if (MOY_SYNC_TABLE(s_row) == NULL) {
        return MOY_SUPER_FINE;          // no memory for the rows: nothing kept to strike
    }
    int rung;
    uint32_t strikes, pause = 0;
    MOY_SYNC_LOCK(&s_lock);
    row_t *r = row_of(pid, true);
    int64_t now = now_us();
    heal(r, now);
    if (!r->held) {
        r->since = now;                 // a pause lasts from where it began
    }
    r->age = ++s_age;
    if (r->overruns < 255u) {
        r->overruns++;
    }
    if (!aborted && r->overruns == 1u) {
        rung = MOY_SUPER_WARNED;
    } else {
        if (r->strikes < 255u) {
            r->strikes++;
        }
        rung = MOY_SUPER_STRUCK;
        if (r->strikes >= MOY_SUPER_STRIKES && !r->held) {
            if (r->pauses == 0u || (uint32_t)(now / 1000000) - r->freed_s >= MOY_SUPER_CALM_S) {
                r->pauses = 0;
                r->tell = 1;
            }
            r->held = 1;
            r->over = 0;
            if (r->pauses < 255u) {
                r->pauses++;
            }
            pause = pause_s(r->pauses);
            rung = MOY_SUPER_SUSPENDED;
        }
    }
    strikes = r->strikes;
    MOY_SYNC_UNLOCK(&s_lock);
    moy_evq_want(pid, MOY_EVQ_WANT_POLL);    // the row's rungs, read at the poll
    char line[96];
    if (rung == MOY_SUPER_WARNED) {
        snprintf(line, sizeof line, "callback ran %u ms, over its %u ms slice",
                 (unsigned)(cost_us / 1000u), (unsigned)(MOY_SUPER_SLICE_US / 1000u));
        say(LOG_WARNING, pid, line);
        return rung;
    }
    if (aborted) {
        snprintf(line, sizeof line, "strike %u of %u: aborted after %u ms", (unsigned)strikes,
                 (unsigned)MOY_SUPER_STRIKES, (unsigned)(MOY_SUPER_ABORT_US / 1000u));
    } else {
        snprintf(line, sizeof line, "strike %u of %u: callback ran %u ms", (unsigned)strikes,
                 (unsigned)MOY_SUPER_STRIKES, (unsigned)(cost_us / 1000u));
    }
    say(LOG_ERR, pid, line);
    if (rung == MOY_SUPER_SUSPENDED) {
        snprintf(line, sizeof line, "suspended for %u min", (unsigned)(pause / 60u));
        say(LOG_ERR, pid, line);
    }
    return rung;
}

bool moy_super_held(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    row_t *r = row_of(pid, false);
    bool held = r != NULL && left_us(r, now_us()) != 0;
    MOY_SYNC_UNLOCK(&s_lock);
    return held;
}

uint32_t moy_super_pause(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    row_t *r = row_of(pid, false);
    int64_t left = r != NULL ? left_us(r, now_us()) : 0;
    MOY_SYNC_UNLOCK(&s_lock);
    return (uint32_t)((left + 999) / 1000);
}

bool moy_super_tell_app(const char *app, uint32_t again_s) {
    if (MOY_SYNC_TABLE(s_told) == NULL) {
        return true;                    // no memory for the table: told each time
    }
    uint32_t id = 2166136261u;
    for (; *app != 0; app++) {
        id = (id ^ (uint8_t)*app) * 16777619u;
    }
    id = id != 0u ? id : 1u;
    uint32_t s = (uint32_t)(now_us() / 1000000);
    MOY_SYNC_LOCK(&s_lock);
    told_t *t = &(*s_told)[0];
    for (uint32_t i = 0; i < MOY_SUPER_TOLD; i++) {
        told_t *o = &(*s_told)[i];
        if (o->app == id) {
            t = o;
            break;
        }
        if (t->app != 0u && (o->app == 0u || o->at_s < t->at_s)) {
            t = o;
        }
    }
    bool tell = t->app != id || s - t->at_s >= again_s;
    if (tell) {
        t->app = id;
        t->at_s = s;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return tell;
}

bool moy_super_tell(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    row_t *r = row_of(pid, false);
    bool tell = r != NULL && r->tell;
    MOY_SYNC_UNLOCK(&s_lock);
    const char *app = tell ? moy_evq_app(pid) : NULL;
    tell = tell && (app == NULL || moy_super_tell_app(app, MOY_SUPER_CALM_S));
    MOY_SYNC_LOCK(&s_lock);
    r = row_of(pid, false);
    if (tell && r != NULL) {
        r->tell = 0;                    // within the hour it stays, for a later pause
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return tell;
}

bool moy_super_resume(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    row_t *r = row_of(pid, false);
    bool was = r != NULL && left_us(r, now_us()) != 0;
    if (r != NULL) {
        memset(r, 0, sizeof *r);
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return was;
}

void moy_super_info(uint32_t pid, uint32_t *overruns, uint32_t *strikes) {
    MOY_SYNC_LOCK(&s_lock);
    row_t *r = row_of(pid, false);
    bool over = false;
    if (r != NULL) {
        heal(r, now_us());
        over = r->over;
        r->over = 0;
    }
    *overruns = r != NULL ? r->overruns : 0u;
    *strikes = r != NULL ? r->strikes : 0u;
    MOY_SYNC_UNLOCK(&s_lock);
    if (over) {
        say(LOG_INFO, pid, "its pause is over, served again");
    }
}

void moy_super_forget(uint32_t pid) {
    MOY_SYNC_LOCK(&s_lock);
    row_t *r = row_of(pid, false);
    if (r != NULL) {
        memset(r, 0, sizeof *r);
    }
    MOY_SYNC_UNLOCK(&s_lock);
}

void moy_super_reset(void) {
    MOY_SYNC_LOCK(&s_lock);
    if (s_row != NULL) {
        memset(s_row, 0, sizeof *s_row);
    }
    if (s_told != NULL) {
        memset(s_told, 0, sizeof *s_told);
    }
    s_age = 0;
    MOY_SYNC_UNLOCK(&s_lock);
}
