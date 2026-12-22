// Retro-Go's rg_display.c with its frame submit replaced: the emulator's
// frame is scaled to fit the window (nearest, its aspect kept) and converted
// to the window's RGB565 in one pass on the emulator's thread, straight into
// the window surface, which SDL_UpdateWindowSurface hands to the cart
// (moy_sdl.c). Retro-Go's own submit queued the frame for its display task,
// which scaled it through the SDL2 driver a pixel at a time into a canvas
// copied whole into the window: on a CoreS3 about 7 ms a rendered frame of
// the emulator's CPU. Its menus still draw through the driver's canvas.
#define rg_display_submit rg_display_submit_tasked
#include "rg_display.c"
#undef rg_display_submit

#define SW RG_SCREEN_WIDTH
#define SH RG_SCREEN_HEIGHT

static int fit_w, fit_h, fit_src_w, fit_src_h;
static uint16_t fit_x[SW], fit_y[SH];

static void fit(int w, int h) {
    fit_src_w = w;
    fit_src_h = h;
    // The biggest size of the source's aspect that fits the window.
    if (w * SH > h * SW) {
        fit_w = SW;
        fit_h = h * SW / w;
    } else {
        fit_h = SH;
        fit_w = w * SH / h;
    }
    for (int x = 0; x < fit_w; x++) {
        fit_x[x] = (uint16_t)(x * w / fit_w);
    }
    for (int y = 0; y < fit_h; y++) {
        fit_y[y] = (uint16_t)(y * h / fit_h);
    }
}

#define SWAP16(v) ((uint16_t)(((v) << 8) | ((v) >> 8)))

void rg_display_submit(const rg_surface_t *update, uint32_t flags) {
    (void)flags;
    if (update == NULL || update->data == NULL) {
        return;
    }
    if (update->width != fit_src_w || update->height != fit_src_h) {
        fit(update->width, update->height);
    }
    uint16_t *out = surface->pixels;
    int left = (SW - fit_w) / 2, top = (SH - fit_h) / 2;
    memset(out, 0, (size_t)top * SW * 2);
    memset(out + (top + fit_h) * SW, 0, (size_t)(SH - top - fit_h) * SW * 2);
    const uint8_t *data = (const uint8_t *)update->data + update->offset;
    const int format = update->format;
    const uint16_t *pal = update->palette;
    const int swap = (format & RG_PIXEL_FORMAT & ~RG_PIXEL_PALETTE) == RG_PIXEL_565_BE;
    int last = -1;
    for (int y = 0; y < fit_h; y++) {
        uint16_t *row = out + (top + y) * SW;
        memset(row, 0, (size_t)left * 2);
        memset(row + left + fit_w, 0, (size_t)(SW - left - fit_w) * 2);
        int sy = fit_y[y];
        if (sy == last) {
            memcpy(row + left, row - SW + left, (size_t)fit_w * 2);
            continue;
        }
        last = sy;
        const uint8_t *src = data + sy * update->stride;
        uint16_t *dst = row + left;
        if (format & RG_PIXEL_PALETTE) {
            for (int x = 0; x < fit_w; x++) {
                uint16_t v = pal[src[fit_x[x]]];
                dst[x] = swap ? SWAP16(v) : v;
            }
        } else {
            const uint16_t *s16 = (const uint16_t *)src;
            for (int x = 0; x < fit_w; x++) {
                uint16_t v = s16[fit_x[x]];
                dst[x] = swap ? SWAP16(v) : v;
            }
        }
    }
    SDL_UpdateWindowSurface(window);
    counters.totalFrames++;
}
