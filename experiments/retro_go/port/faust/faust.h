// Supafaust as the Super Nintendo module's frontend calls it (port/faust/snes.c,
// port/faust/entry.h).
#ifndef FAUST_H
#define FAUST_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// The bytes a cartridge file's block needs: whole banks of 32 KB.
static inline uint32_t faust_room(uint32_t size) {
    return size % 0x8000 == 512 ? size : (size + 0x7FFF) & ~0x7FFFu;    // a copier's 512 bytes
}
// The cartridge, `size` bytes in a block of faust_room(size) which the core
// keeps: the frames a second, 60 or 50, or 0 where it does not play it.
int faust_load(uint8_t *rom, uint32_t size);
// The same of a FAUST_PAGED build (pages.h): `size` bytes read as they are
// needed into `slots` pages of 8 KB, two at least, which lie in blocks of
// 64 KB. `read` fetches n bytes from one on, on the thread that runs the game,
// and does not return where it cannot.
typedef struct {
    uint8_t *const *blocks;
    unsigned slots;
    void (*read)(uint32_t at, uint8_t *to, uint32_t n);
} faust_pages_t;
int faust_load_pages(const faust_pages_t *pages, uint32_t size);
// How often a page was fetched since.
uint32_t faust_fetched(void);
// A port's pad: 12 bits, B Y Select Start Up Down Left Right A X L R.
void faust_pad(int port, unsigned buttons);
// One frame, from the start of a vertical blank to the next. `pic`: 256x240
// for its picture, NULL for a frame that is not shown; its 224 lines are from
// row 8. The stereo sound it made, 32 kHz: the samples of `sound`, room for 1024.
int faust_frame(uint16_t *pic, int16_t *sound);
// Pictures: how many were asked for, and how many are drawn. With a drawer
// (faust_drawer) a picture comes some time after its frame, in order.
uint32_t faust_asked(void);
uint32_t faust_drawn(void);
// Sleeps until more than `seen` are drawn; one more is asked for or about to be.
void faust_await(uint32_t seen);
// A thread of the drawing's own; 0 where there is none,
// and each frame draws its own picture.
int faust_drawer(void);
// The cartridge's battery memory, NULL for none.
uint8_t *faust_save(uint32_t *size);
// The console's work RAM, or the sound CPU's.
const uint8_t *faust_ram(int sound, uint32_t *size);
// All the machine has, as one number.
uint64_t faust_state(void);

#ifdef __cplusplus
}
#endif
#endif
