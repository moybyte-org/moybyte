// Supafaust as the Super Nintendo module's frontend calls it (port/faust/snes.c,
// port/faust/entry.h).
#ifndef FAUST_H
#define FAUST_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// The bytes a cartridge file's block needs: the core fills it up to a power of
// two, as the console's bus sees a cartridge of another size.
static inline uint32_t faust_room(uint32_t size) {
    uint32_t extra = size % 0x8000 == 512 ? 512 : 0, whole = 0x8000;    // a copier's header
    while (whole < size - extra) whole <<= 1;
    return whole + extra;
}
// The cartridge, `size` bytes in a block of faust_room(size) which the core
// keeps: the frames a second, 60 or 50, or 0 where it does not play it.
int faust_load(uint8_t *rom, uint32_t size);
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
