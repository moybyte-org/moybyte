// Retro-Go's rg_display.c with its frame submit replaced. The emulator's
// thread only names its finished picture (rg_display_submit); where its batch
// ends the step takes it, its palette copied (moy_rg_take), and draw() scales
// it to fit the canvas (nearest, its aspect kept) and converts it to RGB565
// in one pass (moy_rg_scale). On a chip that pass runs on the cart's own
// thread while the emulator runs the next batch, in the time the update would
// wait for it. A core draws into two surfaces in turn, and once a batch
// (moy_rg_draws), so the picture taken stands until the batch after the next
// begins; its palette alone may move before (SMS Plus writes both surfaces').
// Retro-Go's own submit queued the frame for its display task, which scaled
// it through the SDL2 driver a pixel at a time into a canvas copied whole
// into the window.
#define rg_display_submit rg_display_submit_tasked
#include "rg_display.c"
#undef rg_display_submit

#include "moy_rg.h"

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

static const rg_surface_t *g_done;      // the newest finished picture (step_lock)
static rg_surface_t g_taken;            // the one draw() shows, and its palette
static uint16_t g_pal[256];

void rg_display_submit(const rg_surface_t *update, uint32_t flags) {
    (void)flags;
    if (update == NULL || update->data == NULL) {
        return;
    }
    step_lock();
    g_done = update;
    step_unlock();
    counters.totalFrames++;
}

int moy_rg_take(void) {
    step_lock();
    const rg_surface_t *done = g_done;
    g_done = NULL;
    step_unlock();
    if (done == NULL) {
        return 0;
    }
    g_taken = *done;
    if (done->format & RG_PIXEL_PALETTE) {
        // In the canvas's byte order, so a pixel is one look-up.
        const int swap = (done->format & RG_PIXEL_FORMAT & ~RG_PIXEL_PALETTE) == RG_PIXEL_565_BE;
        for (int i = 0; i < 256; i++) {
            g_pal[i] = swap ? SWAP16(done->palette[i]) : done->palette[i];
        }
    }
    return 1;
}

void moy_rg_scale(uint16_t *out) {
    const rg_surface_t *s = &g_taken;
    if (s->width != fit_src_w || s->height != fit_src_h) {
        fit(s->width, s->height);
    }
    int left = (SW - fit_w) / 2, top = (SH - fit_h) / 2;
    memset(out, 0, (size_t)top * SW * 2);
    memset(out + (top + fit_h) * SW, 0, (size_t)(SH - top - fit_h) * SW * 2);
    const uint8_t *data = (const uint8_t *)s->data + s->offset;
    const int swap = (s->format & RG_PIXEL_FORMAT) == RG_PIXEL_565_BE;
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
        const uint8_t *src = data + sy * s->stride;
        uint16_t *dst = row + left;
        if (s->format & RG_PIXEL_PALETTE) {
            for (int x = 0; x < fit_w; x++) {
                dst[x] = g_pal[src[fit_x[x]]];
            }
        } else {
            const uint16_t *s16 = (const uint16_t *)src;
            for (int x = 0; x < fit_w; x++) {
                uint16_t v = s16[fit_x[x]];
                dst[x] = swap ? SWAP16(v) : v;
            }
        }
    }
}
