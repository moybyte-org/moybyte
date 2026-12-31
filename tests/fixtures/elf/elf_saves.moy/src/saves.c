// saves: a native game that never stops saving. Every WORK frames it adds one
// to its count, puts it in cell 7 of its pmem and writes saves/big; a thread
// of its own writes saves/side the same way, as Retro writes a memory card.
// Each file is SIZE bytes made of its count: a write cut short, or two writes
// mixed, is told from a whole one by reading it. The game says `saves found`
// with what it found as it started (the cell, then each file's count and
// whether it is whole), and `big kept N` or `side kept N` once write N
// answered it is written, which cells 8 (big) and 9 (side) say too. Such a
// line is one write of its own: the libc's streams have no lock, and the two
// threads' printfs would mix.
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include "moybyte/game.h"

#define SIZE 49152                      // twelve 4 KB blocks of the medium
#define WORK 12

typedef struct {
    const char *name;
    uint32_t count, whole, words[SIZE / 4];
    volatile uint32_t kept;
} file_t;

static file_t s_big = { .name = "big" }, s_side = { .name = "side" };

static uint32_t word(uint32_t n, uint32_t i) {
    return (n * 2654435761u) ^ (i * 40503u);
}

static size_t path_of(const file_t *f, char *path) {
    strcpy(path, "saves/");
    strcat(path, f->name);
    return strlen(path);
}

static void find(file_t *f) {
    char path[16];
    size_t n = path_of(f, path);
    if (moy_game_read(path, n, 0, f->words, SIZE) != SIZE) {
        return;
    }
    uint32_t i = 1;
    while (i < SIZE / 4 && f->words[i] == word(f->words[0], i)) {
        i++;
    }
    f->count = f->words[0];
    f->whole = i == SIZE / 4;
}

static void keep(file_t *f) {
    char path[16];
    size_t n = path_of(f, path);
    f->words[0] = ++f->count;
    for (uint32_t i = 1; i < SIZE / 4; i++) {
        f->words[i] = word(f->count, i);
    }
    if (moy_game_write(path, n, f->words, SIZE) == 0) {
        f->kept = f->count;
        char line[32];
        int k = snprintf(line, sizeof(line), "%s kept %u\n", f->name, (unsigned)f->count);
        (void)!write(1, line, (size_t)k);
    }
}

static void *side(void *arg) {
    (void)arg;
    for (;;) {
        keep(&s_side);
        usleep(150000);
    }
    return NULL;
}

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;
    moy_canvas c;
    uint8_t *px = moy_game_screen(&c);
    int32_t cells[256];
    pthread_t t;
    if (px == NULL || moy_game_cells(cells) != 0) {
        return 2;
    }
    find(&s_big);
    find(&s_side);
    printf("saves found %d %u %u %u %u\n", (int)cells[7], (unsigned)s_big.count,
           (unsigned)s_big.whole, (unsigned)s_side.count, (unsigned)s_side.whole);
    if (pthread_create(&t, NULL, side, NULL) != 0) {
        return 3;
    }
    moy_frame_t f;
    for (int frame = 1; moy_game_frame(&f, NULL); frame++) {
        if (frame % WORK == 0) {
            cells[7] = (int32_t)s_big.count + 1;
            cells[8] = (int32_t)s_big.kept;
            cells[9] = (int32_t)s_side.kept;
            moy_game_pmem(cells, 256);
            keep(&s_big);
        }
        moy_cls(&c, 1);
        moy_rect(&c, frame % (c.w - 8), 16, 8, 8, 8);
        moy_present(px, (size_t)c.w * (size_t)c.h);
    }
    return 0;
}
