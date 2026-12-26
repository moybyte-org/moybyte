// moy_ppa_lines: whole cache lines of an RGB565 picture.
//
// The PPA's driver and the GDMA take a span of PSRAM only where it starts and
// ends on a cache line. A picture whose row is whole lines (320, 800, 1024,
// 1280 px) gives them at every row; one that is not (the 600 px of a 1024x600
// panel turned upright) at every few rows, so a span of it is widened to
// those and the block inside it named by its offset.
#ifndef MOY_PPA_LINES_H
#define MOY_PPA_LINES_H

#include <stdint.h>

// The fewest rows of a picture `w` px wide that end on a line of `line` bytes
// (a power of two).
static inline int32_t moy_line_rows(int32_t w, int32_t line) {
    int32_t r = 1;
    while (((w * 2 * r) & (line - 1)) != 0) {
        r++;
    }
    return r;
}

// The span of rows [*y0, *y1) of `h` widened to whole multiples of `r`.
static inline void moy_line_span(int32_t r, int32_t h, int32_t *y0, int32_t *y1) {
    *y0 -= *y0 % r;
    *y1 += (r - *y1 % r) % r;
    if (*y1 > h) {
        *y1 = h;
    }
}

// The rows of a block (sy, h) a bounce band of `bytes` turns at a time, the
// picture's rows `w` px: 0 where none fit. A band whose block does not start
// and end on whole lines keeps room for the rows around it.
static inline int32_t moy_line_band(int32_t w, int32_t sy, int32_t h, int32_t bytes, int32_t line) {
    int32_t r = moy_line_rows(w, line);
    int32_t n = bytes / (w * 2);
    n -= n % r;
    if (sy % r != 0 || h % r != 0) {
        n -= r;
    }
    return n > 0 ? n : 0;
}

#endif // MOY_PPA_LINES_H
