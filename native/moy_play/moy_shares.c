// THE SHARES' ROWS (moy_play.h): the per-board lines, which the PSRAM
// ledger (native/moy_kernel/moy_mem.h) holds its takers to as caps, and the
// kill threshold they derive from what the ledger's rows hold; and THE SRAM
// BUDGET's lines beside them, with the check a start of an owner asks.

#include <stddef.h>
#include <stdio.h>
#include <string.h>

#if defined(__has_include)
#if __has_include("py/mpconfig.h") && !defined(MOY_PLAY_HOST)
#include "py/mpconfig.h"
#endif
#endif

#include "moy_play.h"

#include "moy_mem.h"
#include "moy_platform.h"
#ifdef MOY_ON_BOARD
#include "moy_kmem.h"
#endif

typedef struct {
    const char *board;
    uint32_t kib[MOY_SHARE_ROWS];
} share_line_t;

#define LINE(b, p, m, r, e, l) { b, { p, m, r, e, l } },
static const share_line_t LINES[] = { MOY_SHARES_LINES(LINE) };
#undef LINE
#define NLINES (sizeof(LINES) / sizeof(LINES[0]))

static const share_line_t *find(const char *board) {
    if (board == NULL) {
        return NULL;
    }
    for (size_t i = 0; i < NLINES; i++) {
        if (strcmp(LINES[i].board, board) == 0) {
            return &LINES[i];
        }
    }
    return NULL;
}

static const share_line_t *own(void) {
#ifdef MOY_SHARES_BOARD
    return find(MOY_SHARES_BOARD);
#else
    return NULL;
#endif
}

static const share_line_t *s_line;
static bool s_chosen;

static const share_line_t *line(void) {
    return s_chosen ? s_line : own();
}

static uint32_t bytes_of(const share_line_t *l, uint8_t row) {
    if (l == NULL) {
        return MOY_SHARE_NONE;
    }
    uint32_t k = l->kib[row];
    return k == MOY_SHARE_ABSENT ? MOY_SHARE_ABSENT : k * 1024u;
}

int moy_share_use(const char *board) {
    if (board == NULL) {
        s_chosen = false;
    } else {
        const share_line_t *l = find(board);
        if (l == NULL) {
            return -1;
        }
        s_line = l;
        s_chosen = true;
    }
    return 0;
}

uint32_t moy_share_cap(uint8_t row) {
    return row < MOY_SHARE_ROWS ? bytes_of(line(), row) : MOY_SHARE_ABSENT;
}

uint32_t moy_share_row(const char *board, uint8_t row) {
    if (row >= MOY_SHARE_ROWS) {
        return MOY_SHARE_ABSENT;
    }
    return bytes_of(board == NULL ? line() : find(board), row);
}

uint32_t moy_share_held(uint8_t row) {
    switch (row) {
    case MOY_SHARE_MEDIA:
    case MOY_SHARE_RINGS:
    case MOY_SHARE_ELF:
    case MOY_SHARE_LANES:
        return moy_mem_held(row);
    default:
        return 0;
    }
}

uint32_t moy_share_kill_below(uint32_t procs_held) {
    const share_line_t *l = line();
    if (l == NULL) {
        return MOY_SHARE_NONE;
    }
    uint32_t sum = 0;
    for (uint8_t r = 0; r < MOY_SHARE_ROWS; r++) {
        uint32_t cap = bytes_of(l, r);
        if (cap == MOY_SHARE_ABSENT) {
            continue;
        }
        uint32_t held = r == MOY_SHARE_PROCS ? procs_held : moy_share_held(r);
        sum += held < cap ? cap - held : 0;
    }
    return sum;
}

typedef struct {
    const char *board;
    uint32_t floor;
    uint32_t kib[MOY_SRAM_ROWS];
} sram_line_t;

#define SLINE(b, f, d, r, a, l, s, k, t) { b, f, { d, r, a, l, s, k, t } },
static const sram_line_t SLINES[] = { MOY_SRAM_LINES(SLINE) };
#undef SLINE
#define NSLINES (sizeof(SLINES) / sizeof(SLINES[0]))

// The SRAM line follows the shares' choice: the line `moy_share_use` named,
// else the image's own.
static const sram_line_t *sram_line(const char *board) {
    if (board == NULL) {
        const share_line_t *l = line();
        board = l != NULL ? l->board : NULL;
    }
    if (board == NULL) {
        return NULL;
    }
    for (size_t i = 0; i < NSLINES; i++) {
        if (strcmp(SLINES[i].board, board) == 0) {
            return &SLINES[i];
        }
    }
    return NULL;
}

uint32_t moy_sram_floor(const char *board) {
    const sram_line_t *l = sram_line(board);
    return l == NULL ? MOY_SHARE_NONE : l->floor * 1024u;
}

uint32_t moy_sram_row(const char *board, uint8_t row) {
    const sram_line_t *l = sram_line(board);
    if (l == NULL) {
        return MOY_SHARE_NONE;
    }
    if (row >= MOY_SRAM_ROWS || l->kib[row] == MOY_SHARE_ABSENT) {
        return MOY_SHARE_ABSENT;
    }
    return l->kib[row] * 1024u;
}

int moy_sram_fit(uint8_t row, uint32_t free_) {
    uint32_t need = moy_sram_row(NULL, row);
    if (need >= MOY_SHARE_NONE || free_ >= MOY_SHARE_NONE) {
        return MOY_PLAY_OK;
    }
    uint32_t floor = moy_sram_floor(NULL);
    return free_ >= floor && free_ - floor >= need ? MOY_PLAY_OK : MOY_PLAY_FIT;
}

uint32_t moy_sram_spent(uint8_t row, uint32_t free_) {
    uint32_t held = moy_sram_row(NULL, row);
    return held >= MOY_SHARE_NONE || free_ >= MOY_SHARE_NONE - held ? free_ : free_ + held;
}

void moy_sram_words(const char *what, const char *game, const char *help, bool waits,
                    char *summary, size_t sn, char *body, size_t bn) {
    int beside = game != NULL && *game;
    // The banner over the game shows this line alone, cut at its width.
    snprintf(summary, sn, beside && waits ? "%s starts after this game"
                                          : "Can't start %s: not enough memory", what);
    if (beside) {
        snprintf(body, bn, "There's no room for it beside %s. Quit that, %s.", game,
                 waits ? "and it starts by itself" : "then try again");
    } else {
        snprintf(body, bn, "%s", help);
    }
}

#pragma weak moy_notes_system
int32_t moy_notes_system(const char *summary, size_t sn, const char *body, size_t bn);

void moy_sram_tell(const char *what, const char *help, bool waits, bool *told) {
    if (!*told && moy_notes_system != NULL) {
        char s[48], b[200];         // moy_notes.h's MOY_NOTES_SUMMARY and _BODY
        *told = true;
        moy_sram_words(what, moy_play_title(), help, waits, s, sizeof s, b, sizeof b);
        moy_notes_system(s, strlen(s), b, strlen(b));
    }
}

bool moy_sram_start(uint8_t row, uint32_t free_, const char *what, const char *help, bool waits,
                    bool *told) {
    if (moy_sram_fit(row, free_) != MOY_PLAY_OK) {
        moy_sram_tell(what, help, waits, told);
        return false;
    }
    *told = false;
    return true;
}

// The heap's reading and the hold are the allocator's (moy_kmem.h): the
// ledger allocates nothing.
uint32_t moy_sram_hold(uint32_t n) {
#ifdef MOY_ON_BOARD
    return moy_kmem_sram_hold(n);
#else
    (void)n;
    return 0;
#endif
}

uint32_t moy_sram_free(void) {
#ifdef MOY_ON_BOARD
    return moy_kmem_sram_free();
#else
    return MOY_SHARE_NONE;
#endif
}

uint8_t moy_play_stop_fit(uint64_t total, uint64_t block, uint64_t free_, uint64_t largest,
                          uint64_t held, uint64_t media, bool force) {
    if (!force && total <= free_ && block <= largest) {
        return MOY_PLAY_KEEP_FITS;
    }
    if (total <= free_ + held && block <= largest + held) {
        return MOY_PLAY_STOPS;
    }
    uint64_t more = held + media;
    if (media > 0 && total <= free_ + more && block <= largest + more) {
        return MOY_PLAY_KEEP_MEDIA;
    }
    return MOY_PLAY_KEEP_BIG;
}

uint8_t moy_play_stop_hold(uint64_t total, uint64_t block, uint64_t beside, uint64_t free_,
                           uint64_t largest, uint64_t held, uint64_t media, bool force) {
    uint8_t why = moy_play_stop_fit(total, block, free_, largest, held, media,
                                    force || total + beside > free_);
    if (why == MOY_PLAY_KEEP_FITS
        && moy_mem_need(moy_mem_kind_row(MOY_MEM_PROCS), (size_t)(total + beside),
                        (size_t)block) != MOY_MEM_OK) {
        why = moy_play_stop_fit(total, block, free_, largest, held, media, true);
    }
    return why;
}
