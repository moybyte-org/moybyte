// THE MARK's table (moy_kmem.h): the blocks made after the mark whose
// lifetime is RUN, BRIEF or BOARD, alive, by address. An open-addressed set
// in one block, made at the mark and never freed: linear probing, a removal
// shifting its run back, so a lookup ends at the first empty slot. A block it
// has no room for is counted (`lost`), never kept. Portable: moy_kmem.c keeps
// it for a board, moy_mem_host.c for the host's tests (test_mem_ledger.py).

#ifndef MOY_KMEM_LATE_H
#define MOY_KMEM_LATE_H

#include <stdint.h>
#include <string.h>

#include "moy_kmem.h"

#ifdef MOY_ON_BOARD
#include "freertos/FreeRTOS.h"
typedef portMUX_TYPE late_lock_t;
#define LATE_LOCK_INIT(l) portMUX_INITIALIZE(l)
#define LATE_ENTER(l) portENTER_CRITICAL(l)
#define LATE_EXIT(l) portEXIT_CRITICAL(l)
#else
typedef int late_lock_t;
#define LATE_LOCK_INIT(l) ((void)(l))
#define LATE_ENTER(l) ((void)(l))
#define LATE_EXIT(l) ((void)(l))
#endif

typedef struct {
    uintptr_t addr;             // 0: an empty slot
    uint32_t ra, bytes, life;
} late_entry_t;

typedef struct {
    late_lock_t lock;
    uint32_t cap, n, lost;
    late_entry_t e[];
} late_table_t;

// The table's bytes for `cap` slots.
static inline size_t late_bytes(uint32_t cap) {
    return sizeof(late_table_t) + (size_t)cap * sizeof(late_entry_t);
}

static inline void late_init(late_table_t *t, uint32_t cap) {
    memset(t, 0, late_bytes(cap));
    LATE_LOCK_INIT(&t->lock);
    t->cap = cap;
}

static inline uint32_t late_home(const late_table_t *t, uintptr_t a) {
    return (uint32_t)(((uint32_t)(a >> 3) * 2654435761u) % t->cap);
}

// Whether a block of `life` is one the table keeps.
static inline bool late_kept(moy_life_t life) {
    return life == MOY_LIFE_RUN || life == MOY_LIFE_BRIEF || life == MOY_LIFE_BOARD;
}

// The table at most three quarters full, so a probe stays short.
static inline void late_add(late_table_t *t, const void *p, uint32_t ra, size_t bytes,
                            moy_life_t life) {
    uintptr_t a = (uintptr_t)p;
    if (a == 0u) {
        return;
    }
    LATE_ENTER(&t->lock);
    if ((t->n + 1u) * 4u > t->cap * 3u) {
        t->lost++;
    } else {
        uint32_t i = late_home(t, a);
        while (t->e[i].addr != 0u && t->e[i].addr != a) {
            i = (i + 1u) % t->cap;
        }
        if (t->e[i].addr == 0u) {
            t->n++;
        }
        t->e[i] = (late_entry_t){ a, ra, (uint32_t)bytes, (uint32_t)life };
    }
    LATE_EXIT(&t->lock);
}

static inline void late_del(late_table_t *t, const void *p) {
    uintptr_t a = (uintptr_t)p;
    LATE_ENTER(&t->lock);
    if (t->n != 0u && a != 0u) {
        uint32_t i = late_home(t, a);
        while (t->e[i].addr != 0u && t->e[i].addr != a) {
            i = (i + 1u) % t->cap;
        }
        if (t->e[i].addr == a) {
            // the run after the hole moves back over it where its home allows
            uint32_t j = i;
            for (;;) {
                j = (j + 1u) % t->cap;
                if (t->e[j].addr == 0u) {
                    break;
                }
                uint32_t k = late_home(t, t->e[j].addr);
                bool stays = i <= j ? (i < k && k <= j) : (i < k || k <= j);
                if (!stays) {
                    t->e[i] = t->e[j];
                    i = j;
                }
            }
            t->e[i].addr = 0u;
            t->n--;
        }
    }
    LATE_EXIT(&t->lock);
}

// Up to `max` alive rows into `out`; the count alive.
static inline int late_list(late_table_t *t, moy_kmem_late_row_t *out, int max,
                            uint32_t *lost) {
    int k = 0;
    LATE_ENTER(&t->lock);
    for (uint32_t i = 0; i < t->cap && k < max; i++) {
        if (t->e[i].addr != 0u) {
            out[k++] = (moy_kmem_late_row_t){ t->e[i].ra, t->e[i].bytes, t->e[i].life };
        }
    }
    int n = (int)t->n;
    *lost = t->lost;
    LATE_EXIT(&t->lock);
    return n;
}

#ifndef MOY_ON_BOARD
// THE LATE SITES (moy_kmem.h, THE LATE CHECK): the functions that make a
// MOY_LIFE_BOARD block after the mark, "file:function", each with why it
// may. A board puts such a block in the region, where it splits nothing; a
// site not listed here is a lasting block made mid-session by mistake (a
// KEPT or RUN block mis-tagged, or a table that should be made at the start).
static const char *const MOY_KMEM_LATE_SITES[] = {
    // the loop's tables, made when first wanted, never freed
    "moy_loop_board.c:b_alloc",
    // a task's table made at its first use, never freed
    "moy_sync.h:moy_sync_table",
    // the saver's table of waiting saves, made at the first save, never freed
    "modmoy_store.c:moy_store_raw_alloc",
    // the net's decoded keys and the web sign-in's state, from first use
    "moy_net_port.c:moy_net_alloc_lasting",
    // the editor's word table and the main text view's scratch, from first use
    "moy_ui_text.c:mem",
    // the theme's three package scratches (a chain's walk, an install's parse,
    // its undo), each made at its first use
    "moy_theme.c:scratch",
    // the fonts of a look or a pointer put on in the session, in the region
    "moy_text.c:font_changed",
    // an app's own font, made at its first opening and kept, in the region
    "moy_text.c:font_opened",
    // the installed theme's one slot, made at the first install
    "moy_theme.c:moy_theme_install",
    // a ui instance's kept-paint rings, made at its first context that keeps
    "moy_ui_api_kept.c:kept_mem",
    // what a ui instance lends a context whose frames outgrow its own bytes: its stops'
    // tables and its parts' states, each made at the first frame that needs one
    "moy_ui_api.c:stops_spill",
    "moy_ui_api.c:kept_more",
    // the main ui instance's text-edit table (each field's undo and dropped
    // typing), made at the first focus on a text field, once, in the region
    "moy_ui_api_table.c:edit_of",
    // the ui context of the runs that draw with it, made at the first such
    // run and kept for the next, in the region
    "moy_ui_run.c:run_ctx",
    // the spine's tables and settings rows: a row's table grows when an
    // install adds a record, at any time
    "modmoy_spine.c:spine_alloc",
    // a lasting uitree engine's store (a page its host keeps from its first
    // open): its nodes are made and freed as the page changes, in the region
    "moy_uitree.c:mem_alloc",
    "moy_uitree.c:mem_realloc",
    NULL,
};

static inline bool late_site_listed(const char *file, const char *func) {
    size_t fl = strlen(file);
    for (const char *const *p = MOY_KMEM_LATE_SITES; *p != NULL; p++) {
        const char *s = *p;
        if (strncmp(s, file, fl) == 0 && s[fl] == ':' && strcmp(s + fl + 1, func) == 0) {
            return true;
        }
    }
    return false;
}
#endif

#endif // MOY_KMEM_LATE_H
