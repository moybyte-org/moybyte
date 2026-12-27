// SPDX-License-Identifier: AGPL-3.0-or-later
// gen_pages.h's pool, its hand and its reader.
#include "gen_pages.h"

#include <stdlib.h>
#include <string.h>

#include "moy_rg.h"

int gen_paged;

#ifdef __wasm__                         // the browser has room for any whole
const cc_u16l *gen_page(uint32_t page) {
    (void)page;
    return NULL;
}
void gen_page_code(uint32_t page) {
    (void)page;
}
int gen_pages_open(const gen_pages_file_t *file, uint32_t bytes, uint32_t slots, uint32_t least) {
    (void)file, (void)bytes, (void)slots, (void)least;
    return 0;
}
gen_pages_said_t gen_pages_said(void) {
    return (gen_pages_said_t){0};
}
#else
#include <pthread.h>
#include <time.h>

#include "bell.h"

#define PIECE 65536u                    // the pool's blocks, which need not lie together
#define PAGES_MOST ((8u << 20) >> GEN_PAGE_BITS)
#define NONE 0xFFFFu
#define LOADS 4                         // read ahead at most at a time

enum { HELD, ASKED, FAILED };           // a slot with a page: its words are there, or are the reader's to bring

static const gen_pages_file_t *g_file;
static uint32_t g_bytes, g_pages, g_slots;
static uint8_t *g_piece[PAGES_MOST * GEN_PAGE / PIECE];
static uint16_t g_slot_of[PAGES_MOST], g_page_in[PAGES_MOST];
static uint8_t g_state[PAGES_MOST], g_seen[PAGES_MOST], g_fresh[PAGES_MOST];    // by slot
static uint32_t g_hand, g_code = NONE, g_asker = NONE, g_last = NONE;
static const cc_u16l *g_last_words;
static gen_pages_said_t g_said;
static uint32_t g_ask[LOADS], g_asked, g_loaded;        // slots: the emulator's count, and the reader's
static bell_t g_work, g_came;
static int g_reader;

static cc_u16l *words_of(uint32_t slot) {
    return (cc_u16l *)(g_piece[slot / (PIECE / GEN_PAGE)] + slot % (PIECE / GEN_PAGE) * GEN_PAGE);
}

static uint32_t now_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint32_t)((uint64_t)t.tv_sec * 1000000u + (uint64_t)t.tv_nsec / 1000u);
}

static uint32_t loaded(void) {
    return __atomic_load_n(&g_loaded, __ATOMIC_SEQ_CST);
}

static uint8_t state(uint32_t slot) {
    return __atomic_load_n(&g_state[slot], __ATOMIC_ACQUIRE);
}

// The bytes the cartridge has of a page; the rest of its slot is 0.
static uint32_t has(uint32_t page) {
    uint32_t left = g_bytes - page * GEN_PAGE;
    if (left < GEN_PAGE) {
        memset((uint8_t *)words_of(g_slot_of[page]) + left, 0, GEN_PAGE - left);
        return left;
    }
    return GEN_PAGE;
}

static void *reader(void *arg) {
    (void)arg;
    for (;;) {
        while (g_loaded != __atomic_load_n(&g_asked, __ATOMIC_SEQ_CST)) {
            uint32_t slot = g_ask[g_loaded % LOADS], page = g_page_in[slot];
            int ok = g_file->read(page * GEN_PAGE, words_of(slot), has(page));
            __atomic_store_n(&g_state[slot], ok ? HELD : FAILED, __ATOMIC_RELEASE);
            __atomic_store_n(&g_loaded, g_loaded + 1, __ATOMIC_SEQ_CST);
            bell_ring(&g_came);
        }
        bell_say(&g_work);
        if (g_loaded == __atomic_load_n(&g_asked, __ATOMIC_SEQ_CST)) {
            bell_sleep(&g_work);
        }
    }
    return NULL;
}

// A slot whose page is let go.
static uint32_t slot_free(void) {
    for (;;) {
        uint32_t s = g_hand;
        g_hand = s + 1 < g_slots ? s + 1 : 0;
        uint32_t page = g_page_in[s];
        if (page == NONE) {
            return s;
        }
        if (page == g_code || page == g_asker || state(s) == ASKED) {
            continue;
        }
        if (page == g_last) {
            g_last = NONE;
        }
        if (!g_seen[s]) {
            g_slot_of[page] = NONE;
            return s;
        }
        g_seen[s] = 0;
        gen_bus_unmap(page);
    }
}

static uint32_t take(uint32_t page, uint8_t how) {
    uint32_t s = slot_free();
    g_page_in[s] = (uint16_t)page;
    g_slot_of[page] = (uint16_t)s;
    g_state[s] = how;
    return s;
}

// `page` for the reader, where it is one and is neither held nor asked for.
static void ahead(uint32_t page) {
    if (!g_reader || page >= g_pages || g_slot_of[page] != NONE || g_asked - loaded() == LOADS) {
        return;
    }
    uint32_t s = take(page, ASKED);
    g_seen[s] = g_fresh[s] = 1;         // kept for one turn of the hand
    g_ask[g_asked % LOADS] = s;
    __atomic_store_n(&g_asked, g_asked + 1, __ATOMIC_SEQ_CST);
    bell_ring(&g_work);
    g_said.ahead++;
}

static __attribute__((noinline)) const cc_u16l *find(uint32_t page) {
    uint32_t s = g_slot_of[page], from = 0;
    int next = 0;
    if (s == NONE || state(s) != HELD) {
        from = now_us();
        if (s == NONE) {
            s = take(page, HELD);
            g_file->must(page * GEN_PAGE, words_of(s), has(page));
        } else {
            while (state(s) == ASKED) {
                bell_say(&g_came);
                if (state(s) == ASKED) {
                    bell_sleep(&g_came);
                }
            }
            if (state(s) == FAILED) {
                g_file->must(page * GEN_PAGE, words_of(s), has(page));
                g_state[s] = HELD;
            }
        }
        uint32_t took = now_us() - from;
        g_said.missed++;
        g_said.waited += took;
        g_said.longest = took > g_said.longest ? took : g_said.longest;
        next = 1;
    }
    next |= g_fresh[s];
    g_fresh[s] = 0;
    if (next) {
        g_asker = page;                 // the hand passes it by
        for (uint32_t i = 1; i < LOADS; i++) {
            ahead(page + i);
        }
        g_asker = NONE;
    }
    g_seen[s] = 1;                      // from here on a block may have its pointer
    g_last = page;
    g_last_words = words_of(s);
    return g_last_words;
}

const cc_u16l *gen_page(uint32_t page) {
    return page == g_last ? g_last_words : find(page);
}

void gen_page_code(uint32_t page) {
    g_code = page;
}

int gen_pages_open(const gen_pages_file_t *file, uint32_t bytes, uint32_t slots, uint32_t least) {
    g_file = file;
    g_bytes = bytes;
    g_pages = (bytes + GEN_PAGE - 1) / GEN_PAGE;
    slots = slots < g_pages ? slots : g_pages;
    for (g_slots = 0; g_slots < slots; g_slots += PIECE / GEN_PAGE) {
        if (g_slots >= least) {
            moy_rg_room_spare(PIECE);
        }
        g_piece[g_slots * GEN_PAGE / PIECE] = malloc(PIECE);
        if (g_piece[g_slots * GEN_PAGE / PIECE] == NULL) {
            break;
        }
    }
    moy_rg_room_spare(0);
    if (g_slots < least || g_slots < 2 * LOADS + 2) {
        return 0;
    }
    memset(g_slot_of, 0xFF, sizeof g_slot_of);
    memset(g_page_in, 0xFF, sizeof g_page_in);
    gen_paged = 1;
    // The first of them, as many as there is room for.
    for (uint32_t page = 0; page < g_slots && page < g_pages; page++) {
        uint32_t s = take(page, HELD);
        g_file->must(page * GEN_PAGE, words_of(s), has(page));
    }
    bell_init(&g_work);
    bell_init(&g_came);
    pthread_t t;
    if (pthread_create(&t, NULL, reader, NULL) == 0) {
        pthread_detach(t);
        g_reader = 1;
    }
    return 1;
}

gen_pages_said_t gen_pages_said(void) {
    gen_pages_said_t said = g_said;
    memset(&g_said, 0, sizeof g_said);
    return said;
}
#endif
