// A JPEG from outside the console, a music cover, decoded straight into the size it is shown at.
#ifndef MOY_UITREE_JPEG_H
#define MOY_UITREE_JPEG_H

#include <stddef.h>
#include <stdint.h>

#define UIT_JPEG_SIDE 1600      // the longest side it reads, and the least
#define UIT_JPEG_LEAST 8

// Whether the n bytes begin as a JPEG does.
int uit_jpeg_is(const uint8_t *raw, size_t n);

// The picture's middle, filling w x h, into *px: w * h words of RGB565 in the wire order, the
// caller's to free (UIT_FREE). 0; 1 a file it does not read, and why (a progressive one, a size out
// of measure, a damaged or a cut one); 2 no memory. *px is set at 0 alone.
int uit_jpeg(const uint8_t *raw, size_t n, int w, int h, uint16_t **px, char *why, size_t wn);

#endif
