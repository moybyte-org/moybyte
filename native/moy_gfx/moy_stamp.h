// moy_stamp: small things in a still picture of 256 colours
// (docs/surface_model_v1.md §14.8). A stamp is written into the picture's own
// pixels over what it covers, which is kept and put back when it goes; whoever
// shows the picture lays the places that changed and nothing else. The lights
// of moy_swarm.h and the sprites a wallpaper cart draws are both laid here.

#ifndef MOY_STAMP_H
#define MOY_STAMP_H

#include <stddef.h>
#include <stdint.h>

#define MOY_STAMP_NONE 255       // a look's word for a colour that is not drawn
#define MOY_STAMP_SPOT 4         // int16 each: x, y, w, h, in the picture's pixels

// A picture of w x h pixels in a buffer of gw x gh, each pixel `scale` x
// `scale` of it; the buffer's first pixel is the picture's (ox, oy) in the
// buffer's pixels, so a picture a little too large loses its edges.
typedef struct {
    uint8_t *px;
    int gw, gh, scale, ox, oy, w, h;
} moy_stamp_pic_t;

// `p` from int16 gw, gh, scale, ox, oy, w, h over the `len` bytes at `px`; 0 where
// that is no picture whose every pixel shows.
int mg_stamp_pic(moy_stamp_pic_t *p, uint8_t *px, size_t len, const int16_t geo[7]);

// What is laid: w x h values of `src`, rows `stride` apart, each `zoom` times
// as large. Either `look` names the picture's colour for each of a sprite's 16
// (`key`: the one that is clear, -1 none), laid only over colours under `near`,
// the picture's depth; or `glow` makes a light of it, level 0 clear and 1 to 4
// [level][the colour under it] -> colour.
typedef struct {
    const uint8_t *src;
    int stride, w, h, zoom, flip, key, near;
    const uint8_t *look, *glow;
} moy_stamp_t;

// `s` with its first pixel at (x, y), what it covers into `under` (w x h x
// zoom x zoom bytes); and taken off again, the last laid first.
void mg_stamp_put(const moy_stamp_pic_t *p, const moy_stamp_t *s, int x, int y, uint8_t *under);
void mg_stamp_back(const moy_stamp_pic_t *p, int x, int y, int w, int h, const uint8_t *under);

// The rect's part in the picture as a spot; 0 where it has none.
int mg_stamp_spot(const moy_stamp_pic_t *p, int16_t *to, int x0, int y0, int x1, int y1);

// -- the sprites a cart draws over its picture, a list each time ----------------

#define MOY_SPRITES_MOST 64      // in one list
#define MOY_SPRITES_UNDER 24576  // pixels they may cover, all told
#define MOY_SPRITES_LOOKS 32     // sixteen colours each

// A sprite, int16 each: where it stands in the sheet (pixels) and its size
// there, where in the picture, turned over (1 left to right, 2 top to bottom),
// its zoom, the clear colour or -1, the depth it stands before, its look.
enum { SPR_SX, SPR_SY, SPR_W, SPR_H, SPR_X, SPR_Y, SPR_FLIP, SPR_ZOOM, SPR_KEY, SPR_NEAR, SPR_LOOK, MOY_SPRITE };

size_t mg_sprites_bytes(void);

// The n sprites of `list` in place of the last ones in `p`. `mem` holds what
// they cover (mg_sprites_bytes() of it, zeroed before the first list); `anew`:
// the sheet's pixels changed. A sprite that stands as it did beside none that
// moved is not touched. The places that changed go into `spots`, `cap` of them
// at the most, and their count is the answer: -1 where there were more, or,
// and nothing drawn, -2 for sprites that cover more than MOY_SPRITES_UNDER and
// -3 for one outside its sheet.
int mg_sprites(void *mem, const moy_stamp_pic_t *p, const uint8_t *sheet, int sw, int sh,
               const int16_t *list, int n, const uint8_t *looks, int anew, int16_t *spots, int cap);

#endif // MOY_STAMP_H
