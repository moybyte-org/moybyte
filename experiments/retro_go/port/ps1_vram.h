// A picture as it lies in the core's video memory, for the check builds
// (ps1_check.c, ps1_script.c): its halfwords in order, the same whatever the
// rows' distance in memory (PCSX_VRAM_STRIDE halfwords, or 1024 with none).
#include <stdint.h>

#ifdef PCSX_VRAM_STRIDE
#define PS1_ROW PCSX_VRAM_STRIDE
#else
#define PS1_ROW 1024
#endif

// Halfword i of the picture's row, whose picture begins at byte `offset`: a
// line past a row's 1024 halfwords goes on at the next one's start, and the
// memory wraps at its 512 rows.
static inline uint16_t ps1_vram_at(const void *vram, int offset, int row, int i) {
    int y = offset / (PS1_ROW * 2) + row, x = offset % (PS1_ROW * 2) / 2 + i;
    y += x >> 10;
    return ((const uint16_t *)vram)[(y & 511) * PS1_ROW + (x & 1023)];
}
