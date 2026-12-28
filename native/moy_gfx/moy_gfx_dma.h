// moy_gfx_dma: the S3's copies and fills of a canvas by its GDMA engine.
//
// One TX/RX pair for both, made with its descriptors at the boot, among what
// lasts (moy_gfx_dma_reserve), and kept: made in a game they split the free
// internal SRAM for good. An S3 has five
// pairs and the panel, the card, the speaker and the microphone want theirs,
// so a second pair for the fills would be the one a recording cannot get.
//
// THE FILL. A CPU fill of PSRAM reads each cache line in before it writes it
// (write-allocate), so it moves twice its bytes and holds the VM's core. The
// engine writes alone: its source is one row of internal RAM whose descriptor
// links to itself, and it runs while the cart's update does. The Player begins
// it where a declared colour is restored and lands it before the cart's draw
// (runtime/run/player.py); a draw from inside the update lands it at the
// door every draw takes (moy_canvas.h, THE FILL'S DOOR): a verb's buffer
// (modmoy_gfx.c's moy_gfx_buf_w and _r) or the canvas's row (moy_canvas_check).
//
// The engine writes only 64-byte blocks that are wholly the buffer's; the ends
// are the CPU's. The cache's lines of what it writes are dropped before it
// starts, and nothing reads or writes them until it is landed, so no line of
// theirs is written back over it and no other core shares one.
//
// What it cannot take (a small buffer, no pair free, an engine that once did
// not finish) it refuses, and the caller does it by CPU.
#ifndef MOY_GFX_DMA_H
#define MOY_GFX_DMA_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// The boot's: the pair, and room for a canvas of `npix` pixels, the glass's.
void moy_gfx_dma_reserve(size_t npix);
// `npix` pixels of `dst` on their way to `color`; false: not taken.
bool moy_gfx_dma_fill(uint16_t *dst, size_t npix, uint16_t color);
// `npix` pixels of `src` on their way to `dst`, both on one 64-byte phase.
bool moy_gfx_dma_copy(uint16_t *dst, const uint16_t *src, size_t npix);
// Nothing in flight when it returns. False: what was in flight did not finish
// and was stopped; its bytes are the caller's to write again (a fill's are
// written here).
bool moy_gfx_dma_land(void);

#endif // MOY_GFX_DMA_H
