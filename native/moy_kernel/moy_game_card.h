// moy_game_card: the pause card of a game's start (moy_game_boot.c). The
// console draws it, once with no row picked and once with all of them
// (runtime/run/game_card.py), and the launch file brings both: a row picked is
// that row of the second over the first, and the kernel fills a level's steps
// itself. The words, faces and colours are so the console's.
#ifndef MOY_GAME_CARD_H
#define MOY_GAME_CARD_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// The rows (game_card.py's); LEVELS holds a step count for each.
enum { MOY_CARD_RESUME, MOY_CARD_RESTART, MOY_CARD_VOLUME, MOY_CARD_LIGHT, MOY_CARD_PAD,
       MOY_CARD_QUIT, MOY_CARD_IDS };
#define MOY_CARD_ROWS 8
#define MOY_CARD_SIDE 1280              // the longest side one has

typedef struct {
    int16_t id, y, h;
    int16_t steps, x, by, bw, bh;       // a level's: how many, the first bar's x, y, w and h
} moy_card_row_t;

typedef struct {
    int16_t w, h, n, step;              // step: from a bar to the next
    uint16_t on, off;                   // a step filled and not
} moy_card_head_t;

typedef struct {
    const moy_card_head_t *head;
    const moy_card_row_t *row;
    const uint16_t *dim, *lit;
} moy_card_t;

// The launch file's part (4-byte aligned) read into *c: whether it holds.
bool moy_card_read(moy_card_t *c, const void *b, size_t n);
// The card with row `sel` picked and each level at `level[id]`, into w * h words.
void moy_card_draw(const moy_card_t *c, uint16_t *px, int sel, const uint8_t *level);
// The row at (x, y) of the card, -1 for none.
int moy_card_at(const moy_card_t *c, int x, int y);

// What a press asks: a row's id, a changed picture alone, or nothing. A level
// moved is its row's id, `level` already so.
enum { MOY_CARD_SAME = -1, MOY_CARD_DRAW = -2 };
// The keys pressed since the last call (moy_input.h's order: left, right, up, down, a, b, run).
int moy_card_key(const moy_card_t *c, uint32_t pressed, int *sel, uint8_t *level);
// A finger put down at (x, y) of the card.
int moy_card_tap(const moy_card_t *c, int x, int y, int *sel, uint8_t *level);

#endif // MOY_GAME_CARD_H
