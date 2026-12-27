// A line of the Mega Drive's picture, drawn from its record (gen_lines.c).
#ifndef GEN_LINES_H
#define GEN_LINES_H

#include <stddef.h>
#include <stdint.h>

#include "clownmdemu.h"

// What a line is drawn from beside the video memory: the video chip's
// registers, scroll memory and colours as that line's hblank found them.
typedef struct {
    union {
        uint8_t regs[offsetof(VDP_State, vram)];    // the state's head: its registers
        max_align_t align;
    } head;
    uint16_t vsram[64], full[2];        // each column pair's vertical scroll, and the planes'
    const uint16_t *pal;                // RGB565, by the core's colour index; each palette's first, which
                                        // no plane or sprite shows, is the background's
    void *dst;                          // NULL: a line that is not shown, whose sprites count
    int base;                           // dst is of RGB565 words where it is under 0, else of bytes: the
                                        // colour's index and this
    uint16_t y, room;                   // the line, and the pixels dst has
    uint32_t writes;                    // the writes to video memory before it, a count (gen_beside.c)
    int sprites;                        // the sprite table changed before it
    int end;                            // no line: the lines before it were a picture (gen_picture_end)
} gen_line_t;

// Whether gen_line_draw draws what the chip is set to; the core does the rest
// (its 128 KB mode, its debug register).
int gen_line_can(const VDP *vdp);
// The line's record, taken from the emulator's chip at the line's end.
void gen_line_take(VDP *vdp, gen_line_t *line, unsigned y);
// The rows of `drawer`'s sprites made anew, where the table changed before
// this line, then the line drawn from the record and `drawer`'s memory. The
// lines are drawn in their order: a line's sprites leave a word for the next.
void gen_line_sprites(VDP *drawer, const gen_line_t *line);
void gen_line_draw(VDP *drawer, const gen_line_t *line);
// A line the core draws itself, between those: no line is behind.
void gen_line_core(VDP *vdp, VDP *drawer, cc_u16f scanline, VDP_ScanlineRenderedCallback done, const void *user);

#endif
