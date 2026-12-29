// moy_crash: the record's seal and the boot decision. The header has the
// design; this file stays portable (tests/test_moy_kernel.py builds it on the
// host). Whatever the panic wrapper reaches is MOY_CRASH_IRAM and touches only
// its arguments: no tables, no library calls, so it runs with the flash cache
// off.

#include "moy_platform.h"

#include <string.h>

#include "moy_crash.h"

#ifdef MOY_ON_BOARD
#include "esp_attr.h"
#define MOY_CRASH_IRAM IRAM_ATTR
#else
#define MOY_CRASH_IRAM
#endif

// CRC-32 (IEEE, reflected, the zlib value), bit by bit: no table in flash.
MOY_CRASH_IRAM uint32_t moy_crash_crc32(uint32_t crc, const void *buf, size_t len) {
    const uint8_t *p = (const uint8_t *)buf;
    crc = ~crc;
    while (len--) {
        crc ^= *p++;
        for (int k = 0; k < 8; k++) {
            crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
        }
    }
    return ~crc;
}

#define REC_TAIL(r) ((const uint8_t *)(r) + offsetof(moy_crash_rec_t, crc) + sizeof(uint32_t))
#define REC_TAIL_LEN (sizeof(moy_crash_rec_t) - offsetof(moy_crash_rec_t, crc) - sizeof(uint32_t))

MOY_CRASH_IRAM void moy_crash_seal(moy_crash_rec_t *r) {
    r->magic = MOY_CRASH_MAGIC;
    r->version = MOY_CRASH_VERSION;
    r->size = (uint16_t)sizeof(moy_crash_rec_t);
    r->crc = moy_crash_crc32(0, REC_TAIL(r), REC_TAIL_LEN);
}

int moy_crash_valid(const moy_crash_rec_t *r) {
    return r->magic == MOY_CRASH_MAGIC
           && r->version == MOY_CRASH_VERSION
           && r->size == sizeof(moy_crash_rec_t)
           && r->kind > MOY_CRASH_NONE && r->kind < MOY_CRASH_KINDS
           && r->crc == moy_crash_crc32(0, REC_TAIL(r), REC_TAIL_LEN);
}

// Always terminated, never reads past `cap - 1` bytes of `src`.
MOY_CRASH_IRAM void moy_crash_strcpy(char *dst, size_t cap, const char *src) {
    size_t i = 0;
    if (src != NULL) {
        for (; i + 1 < cap && src[i] != '\0'; i++) {
            dst[i] = src[i];
        }
    }
    for (; i < cap; i++) {
        dst[i] = '\0';
    }
}

const char *moy_crash_kind_name(int kind) {
    static const char *const names[MOY_CRASH_KINDS] = {
        "none", "fault", "abort", "int_wdt", "task_wdt", "debug", "reset", "vm",
    };
    return (kind >= 0 && kind < MOY_CRASH_KINDS) ? names[kind] : "?";
}

const char *moy_crash_why_name(int why) {
    switch (why) {
        case MOY_WHY_VM_START: return "vm_start";
        case MOY_WHY_BOOT_LOOP: return "boot_loop";
        case MOY_WHY_HEAP: return "heap";
        case MOY_WHY_CRASHES: return "crashes";
        default: return "none";
    }
}

const char *moy_crash_role_name(int role) {
    switch (role) {
        case MOY_ROLE_APP: return "app";
        case MOY_ROLE_WALLPAPER: return "wallpaper";
        case MOY_ROLE_GAME: return "game";
        case MOY_ROLE_SERVICE: return "service";
        default: return "none";
    }
}

void moy_kstate_open(moy_kstate_t *st) {
    if (st->magic == MOY_KSTATE_MAGIC
            && st->next <= MOY_BOOT_RECOVERY && st->reason <= MOY_WHY_CRASHES
            && st->test <= MOY_TEST_HANG) {
        // A state an older image left has no count: its bytes past the ids
        // were never written.
        if (st->crash_limit > 32 || st->crashes > 32) {
            st->crashes = 0;
            st->crash_limit = MOY_CRASH_LIMIT;
        }
        // The OPEN ids were the last boot's VM's; the record already took
        // them, and this boot's ledger arms its own.
        st->boot++;
        memset(st->open_app, 0, sizeof(st->open_app));
        memset(st->open_wallpaper, 0, sizeof(st->open_wallpaper));
        memset(st->open_game, 0, sizeof(st->open_game));
        st->open_game_pid = 0;
        memset(st->backdrop, 0, sizeof(st->backdrop));
        st->opened = 0;
        moy_kstate_service(st, 0, 0);
        return;
    }
    memset(st, 0, sizeof(*st));
    st->magic = MOY_KSTATE_MAGIC;
    st->boot = 1;
    st->crash_limit = MOY_CRASH_LIMIT;
}

void moy_kstate_build(moy_kstate_t *st, uint32_t build) {
    if (st->build != build) {
        st->build = build;
        st->unproven = 0;
        st->crashes = 0;
        st->next = MOY_BOOT_NONE;
        st->reason = MOY_WHY_NONE;
    }
}

void moy_kstate_intake(moy_kstate_t *st, moy_crash_rec_t *rec, uint32_t build) {
    if (rec == NULL) {
        st->crashes = 0;
        return;
    }
    if (rec->build != build) {
        rec->alone = 0;
        rec->young = 0;
        return;
    }
    if ((rec->role == MOY_ROLE_NONE || rec->role == MOY_ROLE_SERVICE || rec->alone)
               && rec->kind != MOY_CRASH_RESET
               && st->crashes < 255) {
        st->crashes++;
    }
}

moy_boot_decision_t moy_boot_decide(moy_kstate_t *st) {
    moy_boot_decision_t d = { MOY_BOOT_START, MOY_WHY_NONE, st->test };
    uint8_t next = st->next, reason = st->reason;
    st->next = MOY_BOOT_NONE;
    st->reason = MOY_WHY_NONE;
    st->test = MOY_TEST_NONE;
    if (next == MOY_BOOT_START || next == MOY_BOOT_SAFE || next == MOY_BOOT_REPL) {
        // A choice on the recovery screen: somebody is watching, so the
        // boot-loop count and the crash count start over.
        st->unproven = 0;
        st->crashes = 0;
        d.action = next;
    } else if (next == MOY_BOOT_RECOVERY) {
        d.action = MOY_BOOT_RECOVERY;
        d.reason = reason != MOY_WHY_NONE ? reason : MOY_WHY_VM_START;
    } else if (st->crash_limit != 0 && st->crashes >= st->crash_limit) {
        d.action = MOY_BOOT_RECOVERY;
        d.reason = MOY_WHY_CRASHES;
    } else if (st->unproven >= MOY_BOOT_LOOP_STARTS) {
        d.action = MOY_BOOT_RECOVERY;
        d.reason = MOY_WHY_BOOT_LOOP;
    }
    if (d.action == MOY_BOOT_RECOVERY) {
        d.test = MOY_TEST_NONE;
    } else if (d.action != MOY_BOOT_REPL && st->unproven < 255) {
        // A REPL start has no console to prove, so it is not counted.
        st->unproven++;
    }
    return d;
}

bool moy_boot_plain(const moy_kstate_t *st, uint8_t action) {
    return action == MOY_BOOT_SAFE || st->unproven > 1;
}

void moy_boot_proven(moy_kstate_t *st) {
    st->unproven = 0;
}

void moy_crash_name(moy_crash_rec_t *r, const moy_kstate_t *st, int vm, uint32_t pid,
                    const char *name) {
    if (r->role == MOY_ROLE_APP) {
        return;
    }
    if (pid != 0 && pid != r->pid && name != NULL && name[0] != '\0') {
        r->role = MOY_ROLE_SERVICE;
        r->pid = pid;
        r->young = pid == st->svc_pid && r->uptime_ms - st->svc_ms < MOY_CRASH_YOUNG_MS;
        moy_crash_strcpy(r->id, MOY_CRASH_ID_LEN, name);
    } else if (vm && r->role == MOY_ROLE_NONE && r->alone && st->backdrop[0] != '\0') {
        r->role = MOY_ROLE_WALLPAPER;
        moy_crash_strcpy(r->id, MOY_CRASH_ID_LEN, st->backdrop);
    }
}

static void what_add(char *what, const char *s) {
    size_t n = strlen(what);
    moy_crash_strcpy(what + n, MOY_CRASH_WHAT_LEN - n, s);
}

bool moy_crash_noted(moy_crash_rec_t *r, const moy_note_t note[MOY_CRASH_CORES], uint32_t boot) {
    int c = -1, other = -1;
    for (int i = 0; i < MOY_CRASH_CORES; i++) {
        if (boot == 0 || (note[i].boot ^ MOY_NOTE_MAGIC) != boot) {
            continue;
        }
        if (c < 0) {
            c = i;
        } else {
            // The clock's difference, signed: it wraps after 50 days.
            bool older = (int32_t)(note[i].at - note[c].at) < 0;
            other = older ? c : i;
            c = older ? i : c;
        }
    }
    if (c < 0) {
        return false;
    }
    r->core = (uint8_t)c & 0xF;
    r->pc = note[c].pc;
    r->uptime_ms = (uint32_t)((uint64_t)note[c].at * 1024u / 1000u);
    moy_crash_strcpy(r->task, MOY_CRASH_TASK_LEN, note[c].task);
    if (other >= 0) {
        char name[MOY_CRASH_TASK_LEN];
        r->bt[0] = note[other].pc;
        moy_crash_strcpy(name, sizeof(name), note[other].task);
        what_add(r->what, other == 0 ? ", core 0 " : ", core 1 ");
        what_add(r->what, name);
    }
    return true;
}

void moy_kstate_arm(moy_kstate_t *st, int role, const char *id) {
    if (role == MOY_ROLE_APP) {
        moy_crash_strcpy(st->open_app, MOY_CRASH_ID_LEN, id);
    } else if (role == MOY_ROLE_WALLPAPER) {
        moy_crash_strcpy(st->open_wallpaper, MOY_CRASH_ID_LEN, id);
    } else if (role == MOY_ROLE_GAME) {
        moy_crash_strcpy(st->open_game, MOY_CRASH_ID_LEN, id);
        if (id == NULL || id[0] == '\0') {
            st->open_game_pid = 0;
        }
    }
}

void moy_kstate_arm_pid(moy_kstate_t *st, uint32_t pid) {
    st->open_game_pid = pid;
}

void moy_kstate_service(moy_kstate_t *st, uint32_t pid, uint32_t ms) {
    st->svc_pid = pid;
    st->svc_ms = ms;
}

MOY_CRASH_IRAM uint32_t moy_kstate_open_pid(const moy_kstate_t *st, int role) {
    return role == MOY_ROLE_GAME ? st->open_game_pid : 0u;
}

MOY_CRASH_IRAM int moy_kstate_open_id(const moy_kstate_t *st, const char **id) {
    if (st->open_app[0] != '\0') {
        *id = st->open_app;
        return MOY_ROLE_APP;
    }
    if (st->open_game[0] != '\0') {
        *id = st->open_game;
        return MOY_ROLE_GAME;
    }
    if (st->open_wallpaper[0] != '\0') {
        *id = st->open_wallpaper;
        return MOY_ROLE_WALLPAPER;
    }
    // The empty id is the state's own: the panic wrapper copies it with the
    // flash cache possibly off, where a literal in flash is a second fault.
    *id = st->open_app;
    return MOY_ROLE_NONE;
}
