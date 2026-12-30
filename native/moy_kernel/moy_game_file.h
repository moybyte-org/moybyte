// moy_game_file: what the console hands a game's boot (moy_game_boot.c), one
// file it writes before the restart (runtime/run/game_boot.py). It is input
// as any other file is: moy_game_file_read checks its size, version, checksum
// and every field, and a bad one starts nothing.
//
// THE FILE, little-endian: the head below, then its parts in order, each as
// long as `len` says. A string part ends in its NUL, or is empty. On disk it is
// one raw deflate stream behind MOY_GAME_FILE_PACK (moy_game_file_size). Each part
// starts at a multiple of four, zeroes before it.
#ifndef MOY_GAME_FILE_H
#define MOY_GAME_FILE_H

#include <stddef.h>
#include <stdint.h>

#define MOY_GAME_FILE_MAGIC 0x31424d47u     // "GMB1"
#define MOY_GAME_FILE_VER 2u
#define MOY_GAME_FILE_MAX (4u * 1024u * 1024u)
#define MOY_GAME_FILE_PACK 0x5a424d47u      // "GMBZ", the file's bytes, then the stream
enum {                                      // flags
    MOY_GAME_FILE_UNSIGNED = 1,             // the cart's consent admits an unsigned module
    MOY_GAME_FILE_PAD = 2,                  // the touch pad shows as it starts
    MOY_GAME_FILE_TOP = 4,                  // ...its stick on top of the game
    MOY_GAME_FILE_FLAGS = 7,
};
// What a check asks of a game's start 2 s after its first picture: the console
// has to be back after each. CARD and RESTART press the pause card's keys: up a
// step of volume and of light, the stick's place, then Quit; or Restart, and the
// game's second start leaves. BUTTONS presses every button on the glass, a pad and
// the keys, then opens the card and closes it, saying what the game read of each.
enum { MOY_GAME_TEST_NONE, MOY_GAME_TEST_FAULT, MOY_GAME_TEST_HANG, MOY_GAME_TEST_LEAVE,
       MOY_GAME_TEST_CARD, MOY_GAME_TEST_RESTART, MOY_GAME_TEST_BUTTONS, MOY_GAME_TESTS };
#define MOY_GAME_FILE_PAD_LEAST 256         // under the shortest pad's geometry, pen and pause
#define MOY_GAME_FILE_ART 320               // the cover's longest side
#define MOY_GAME_FILE_PATH "/.gameboot"

enum {
    MOY_GF_PATH,            // the module's file
    MOY_GF_ID,              // the cart's id
    MOY_GF_TITLE,           // what the quiet screen says
    MOY_GF_DIR,             // the cart's folder
    MOY_GF_PMEM,            // where its pmem saves ("": nowhere)
    MOY_GF_RESUME,          // the resume record (moy_kernel.h)
    MOY_GF_WRITABLE,        // its "writable" entries and grants, NUL-joined
    MOY_GF_WIRE,            // the console's 64 colours, RGB565
    MOY_GF_DATA,            // what moy_game_data reads
    MOY_GF_ART,             // its cover: w, h (16 bits each), w * h RGB565
    MOY_GF_CARD,            // the pause card (moy_game_card.h)
    MOY_GF_BESIDE,          // the touch pad beside the game: moy_tpad_pack's block, pause's picture
    MOY_GF_TOP,             // ...with its stick on top of it
    MOY_GF_PARTS,
};

// Where the game stands on the glass as it is seen, picked by the console
// (FullscreenStackWM.game_place): its corner, and its scale in sixteenths.
typedef struct {
    int16_t x, y, s16;
} moy_game_place_t;
enum { MOY_GAME_ALONE, MOY_GAME_BESIDE, MOY_GAME_TOP, MOY_GAME_PLACES };    // no pad, each of the two

typedef struct {
    uint32_t magic, total, crc;             // crc32 of everything after it
    uint16_t ver, head;                     // this struct's bytes
    uint16_t w, h;                          // its screen
    uint8_t depth, flags, volume, test;     // test: MOY_GAME_TEST_*, the dev channel's
    int32_t ring;                           // its "audio_ring"
    int32_t buttons;                        // its "buttons" (moy_play_cart_mask)
    uint16_t bezel;                         // the colour around the game
    moy_game_place_t place[MOY_GAME_PLACES];
    uint32_t len[MOY_GF_PARTS];
} moy_game_file_head_t;

typedef struct {
    const moy_game_file_head_t *head;
    const uint8_t *part[MOY_GF_PARTS];      // NULL: empty
    uint32_t len[MOY_GF_PARTS];
} moy_game_file_t;

// `buf` (4-byte aligned, `n` bytes) read into *f, which points into it: NULL,
// or what is wrong with it. `crc` is the checksum the ask carried beside it.
const char *moy_game_file_read(const void *buf, size_t n, uint32_t crc, moy_game_file_t *f);
// A start the pause card's Restart asked for: its game reads cfg("restarted")
// as 1, whose place in `f`'s data the console leaves at 0 (elf_run.py). `buf`
// is the one `f` was read from.
void moy_game_file_again(void *buf, const moy_game_file_t *f);
// The bytes the packed file at `buf` unpacks to, 0 for none it is.
size_t moy_game_file_size(const void *buf, size_t n);
uint32_t moy_game_file_crc(const void *buf, size_t n);

static inline const char *moy_game_file_str(const moy_game_file_t *f, int i) {
    return f->part[i] != NULL ? (const char *)f->part[i] : "";
}

#endif // MOY_GAME_FILE_H
