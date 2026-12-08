// moy_board: the board's profile, an image's only (micropython.cmake).
// moy_board.h has the contract.

#include "moy_board.h"

#include <string.h>

#include "moy_board.gen.h"      // MOY_BOARD_IMAGE: this image's board, from its board.toml

static const moy_board_t *s_board;

const moy_board_t *moy_board(void) {
    if (s_board == NULL) {
        s_board = &MOY_BOARD_IMAGE;
    }
    return s_board;
}

int moy_board_pin(const char *row, const char *pin) {
    const moy_board_t *b = moy_board();
    for (uint16_t i = 0; i < b->npins; i++) {
        if (strcmp(b->pins[i].row, row) == 0 && strcmp(b->pins[i].pin, pin) == 0) {
            return b->pins[i].gpio;
        }
    }
    return -1;
}
