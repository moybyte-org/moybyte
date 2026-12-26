// Moybyte Guition JC3248W535 port (#202): AXS15231B QSPI panel backend.
//
// This is the board's answer to the T-Deck's moy_lcd and the P4's moy_dsi: the
// third panel class -- a 320x480 portrait panel behind a QUAD-SPI bridge. It
// owns the SPI2 bus, the panel init, N PSRAM framebuffers (fb(i)) and a banded
// flush that DMAs only from internal SRAM, with moy_lcd's kick/pump/drain
// overlap split. Same verbs, same semantics, so `guition_panel.py` is the
// twin of `tdeck_panel.py` down to the pump timer.
//
// SHARE-OR-STAND-ALONE (the Phase C question, decided at bring-up as the
// checklist says, and REVISITED 2026-08-21 -- the answer split in two):
//
//   THE TRANSPORT STANDS ALONE, and that verdict is unchanged. The two panels
//   disagree about the one thing the band machinery touches per band -- what a
//   "continuation" is. The ST7789 is a plain 4-wire panel: bands 2..N go out as
//   command-less tx_color calls (lcd_cmd = -1), each its own CS cycle, and the
//   GRAM write pointer just keeps walking. The AXS15231B is a QSPI bridge:
//   every CS assertion must begin with a 4-byte 1-line opcode header, so a
//   command-less transaction is garbage by construction, and the whole frame
//   has to ship under ONE CS assertion (header + data chunks with
//   CS_KEEP_ACTIVE -- byte-for-byte the stream the proven ESPHome driver on
//   this exact glass produces). That difference reaches every transaction this
//   file queues, which is why the band machinery here drives spi_master RAW
//   instead of going through esp_lcd's panel-io (whose per-call CS cycling is
//   the ST7789 shape).
//
//   THE CONCURRENCY IS ONE BODY: native/moy_flush. What used to "transfer from
//   moy_lcd as a design" -- bounce bands in internal DMA SRAM, the ISR
//   completion counter, kick/pump/drain -- became literal copies the night the
//   T-Deck's flush moved onto THIS board's core-0 feeder (d9aa73e), so the
//   feeder, the two-slot pacing, the handoff protocol and its races, the
//   reset-order invariant and the PUMP meters live in moy_flush.h now and this
//   file supplies three hooks (moy_axs_frame_begin / _queue_band / _frame_end).
//   READ moy_flush.h before touching any of that; what is genuinely this
//   board's stays here -- the QSPI protocol below, the window arming, the
//   ROTATE band synthesis and the one-DMA-chunk-per-band static assert. The
//   GAME FOLD went the same way -- its latch, fence and BOTH gathers are
//   native/moy_flush/moy_fold.h, and what stays here is the game WINDOW this
//   panel's persistent GRAM allows.
//
// THE QSPI PROTOCOL (deduced by ESPHome/LovyanGFX from vendor code, verified
// on this glass by the owner's working ESPHome build):
//   * command:  CS low -> 4 bytes on ONE line: 0x02 0x00 <cmd> 0x00 -> params
//               on one line -> CS high.
//   * pixels:   CS low -> 4 bytes on ONE line: 0x32 0x00 0x2C 0x00 -> pixel
//               data on FOUR lines (SPI_TRANS_MODE_QIO), any number of chunks,
//               CS held low across all of them -> CS high ends the write.
//   Pixel bytes are RGB565 high byte first, so the framebuffer stores wire
//   order (BYTE_SWAP below; the shared palette on this board is PAL565_SW).
//
//   THE WINDOW MUST BE ARMED (hardware-learned 2026-08-18, first light's one
//   real bug): the AXS15231B DISCARDS memory writes until CASET/RASET have
//   been sent at least once -- the first image showed the panel's power-on
//   GRAM noise under a fully "successful" flush, and arming the window over
//   the live dev channel fixed it with no other change. Every proven driver
//   (ESPHome, esp_lcd's AXS component) arms the window before every write;
//   kick() arms it before every frame now. Arm-every-frame is the DESIGN, and
//   it is also half of how a frame that FAILED is recovered from: the window
//   the next frame arms is a full command sequence, which the panel only
//   parses with CS high. THE FAILURE PATHS below are the other half.
//
// THE FAILURE PATHS (#205, proven on glass 2026-09-05). Three things can go
//   wrong on the feeder -- a deadline passes (a band the peripheral never
//   completed, or a feed starved past it), the transport refuses a band,
//   frame_begin fails after the pixel header -- and each leaves a frame
//   half-shipped under one CS assertion. The next frame needs two guarantees:
//   * NO QUEUE SLOT OUTLIVES ITS BAND. The device runs
//     SPI_DEVICE_NO_RETURN_RESULT: spi_master frees a transaction's slot as
//     its ISR starts it and files no result, so there is nothing to retrieve
//     and nothing a count could disagree with. (Before this the driver filed
//     every result and frame_end reclaimed exactly the number the done-ISR
//     had counted; a band that completed after its frame gave up stayed
//     filed for the rest of the boot, the driver's result queue filled to
//     its depth and then dropped completions, and spi_bus_remove_device
//     refuses a device with results on file. Teardown/re-add was DECLINED
//     for the same reason: the driver will not remove a device with an
//     unfinished transaction, so it cannot drop an orphan, only be blocked
//     by one. Numbers: #205.)
//   * CS ENDS HIGH. A frame whose LAST band did not go out still holds CS
//     low, and the next frame's CASET/RASET/header would be swallowed as
//     pixel data -- one more garbage frame before the picture came back.
//     frame_end waits the bands it did queue out (bounded) and, if the chain
//     is still open, sends one 1-line DCS NOP header with no KEEP_ACTIVE: the
//     bridge reads its four bytes as the tail of whatever it was receiving
//     and CS rises. The same close runs when a command's parameters fail
//     after their header went out with CS held.
//   `fault(kind)` arms ONE of these failures for the next flush so the glass
//   proves the recovery instead of assuming it (tests/glass/boards/
//   test_guition_s3.py). The one case this cannot clear is a peripheral that never completes
//   a transaction at all: spi_master's polling path waits for it unbounded,
//   so the drain reports the feeder busy and every VM-side verb raises rather
//   than kicking, or sending a command, over a frame the feeder still holds.
//
// PORTRAIT STRAIGHT, OR LANDSCAPE ROTATED IN THE BAND COPY. The console's
//   size is the kernel's screen this start (moy_kernel_screen_w/h, the
//   board.toml's [panel] orientations and Settings' Screen): 320x480, the
//   default, ships straight through, band by band as the panel scans;
//   480x320 is turned. The glass is portrait-native and the
//   AXS15231B's MADCTL MV (row/column exchange) is DEAD ON THIS GLASS --
//   tested live, twice: 0x60 (MX|MV, Arduino_GFX's landscape value) and 0x20
//   (MV alone) both scramble the write path to a sliver of pixels while
//   0x00 portrait writes stay clean, matching the LVGL-forum field reports
//   and contradicting the Arduino_GFX driver that writes the bit. So the
//   rotation happens where the bytes already move: the PSRAM->SRAM band copy
//   becomes a rotate-gather. The loop order makes it nearly free -- outer
//   loop over LOGICAL rows (sequential PSRAM reads, every cache line fully
//   used: the same read traffic as the straight memcpy), inner writes
//   scattered into the bounce slot, which is INTERNAL SRAM and uncached, so
//   the scatter costs nothing. Measured cost lives in guition_panel's
//   docstring once benched; the design estimate is ~2ms/frame of CPU.
//   `set_rot(0|1)` flips which 90-degree direction ships (a live-glass
//   calibration knob, like set_madctl); the baked default is the one the
//   owner confirmed upright.
//
// INIT -- the vendor block is ESPHome's AXS15231 model (3 commands), plus the
//   standard DCS tail ESPHome generates around it (PIXFMT 0x55, MADCTL 0x00,
//   INVOFF, SLPOUT, DISPON). That exact sequence runs on this exact board
//   under ESPHome, which is the only init provenance available -- there is no
//   public AXS15231B datasheet worth the name. The panel is portrait-native
//   320x480 and the AXS15231B cannot swap axes (ESPHome models it with
//   swap_xy undefined and does rotation in software), so the console runs
//   PORTRAIT and MADCTL stays 0.
//
// FLUSH -- the panel DMA only ever reads INTERNAL SRAM, the #66 rule carried
//   over unmeasured on purpose: ESPHome does DMA a PSRAM buffer on this board,
//   but ESPHome also isn't running a MicroPython VM whose gc heap lives in
//   that PSRAM behind one small dcache. Bands of BAND_ROWS rows are memcpy'd
//   PSRAM -> one of two internal bounce slots and queued; the header ships at
//   kick; CS stays low until the last band clears CS_KEEP_ACTIVE.
//
//   kick(n)   decide this frame's window, then hand the frame to the shared
//             engine's CORE-0 FEEDER, which owns the whole flush: bus acquire,
//             window, pixel header, bands, tail, release.
//   pump()    a kept no-op since the feeder -- the feed no longer needs the
//             VM core at all (tdeck_panel-shaped callers still probe it).
//   drain()   wait the feeder's frame out (GIL released); the fence verb.
//   show(n)   kick + drain, blocking -- the bring-up verb.
//
//   A gap between bands leaves CS low with the clock idle; the bridge latches
//   per byte and does not time out (ESPHome idles mid-frame the same way when
//   its chunk loop is preempted). If the glass ever disagrees,
//   `async_flush=False` on moy_runtime.py's BandedCompositor serializes the
//   flush in one reflash.
//
// BACKLIGHT -- GPIO1, active high, parked LOW at init (#45: power-on GRAM
//   noise is never lit), then an LEDC PWM channel (moy_light_ledc.h) at the
//   kernel's level.

#include <string.h>

#include "py/runtime.h"
#include "py/objarray.h"
#include "py/objtuple.h"
#include "py/mphal.h"

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_heap_caps.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"

// The SHARED banded-flush engine (native/moy_flush, staged per board.toml).
// It brings the FreeRTOS headers, the traceISR_EXIT_TO_SCHEDULER guard the
// yield needs, and the state this file's verbs report on.
#include "moy_flush.h"
#include "moy_fold.h"     // the GAME FOLD: the latch, the fence, both gathers
#include "moy_light_ledc.h"
#include "moy_board.h"
#include "moy_axs_panel.h"  // the glass: geometry, opcodes, the init sequence
#include "moy_screen.h"     // moy_kernel_screen_w/h: this start's screen

// LOGICAL geometry (what the console draws; the WIDTH/HEIGHT exports): the
// kernel's screen this start, the glass's own or turned (MOY_AXS_TURNED).
#define MOY_AXS_W            (moy_kernel_screen_w())
#define MOY_AXS_H            (moy_kernel_screen_h())
#define MOY_AXS_TURNED       (moy_kernel_turned())

// ---- board facts (Guition JC3248W535; pins from the owner's working ESPHome
// definition -- treat as verified)
#define MOY_AXS_FB_BYTES     (MOY_AXS_PANEL_W * MOY_AXS_PANEL_H * 2)
#define MOY_AXS_PANEL_ROW_BYTES (MOY_AXS_PANEL_W * 2)

#define MOY_AXS_SPI_HOST     SPI2_HOST
// The pins are the board profile's (native/moy_kernel/moy_board.h): the panel
// row's clk, d0..d3 and cs, read at the bring-up, and the backlight row's bl.
static int axs_bl(void) {
    static int pin = -2;
    if (pin == -2) {
        pin = moy_board_pin("backlight", "bl");
    }
    return pin;
}


// Bands of 32 PHYSICAL rows = 20480 B. 480/32 = 15 bands a frame; a band is
// ~1.0ms of transfer at 40MHz x 4 lines, so two slots buffer ~2ms.
//
// WAS 48 (30720 B), which cost 61440 B of INTERNAL SRAM for the pair -- the
// single largest thing this board owns, on a board that measured 244 BYTES
// free with a cart + BLE + WiFi all up (2026-08-20). 32 rows hands 20480 B
// back. The T-Deck's moy_lcd defends 48 on a starvation measurement taken
// against its 2ms machine.Timer pump; that argument does NOT transfer here,
// because this board feeds bands from a core-0 FreeRTOS task (#202), so there
// is no timer to stay ahead of -- only the feeder, which two 1.0ms slots keep
// fed as well as two 1.5ms ones did. Measured on glass: 42.8 fps before,
// see below for after.
#define MOY_AXS_BAND_ROWS    32
#define MOY_AXS_BAND_BYTES   (MOY_AXS_BAND_ROWS * MOY_AXS_PANEL_ROW_BYTES)
#define MOY_AXS_BOUNCE_SLOTS 2
#define MOY_AXS_BANDS        ((MOY_AXS_PANEL_H + MOY_AXS_BAND_ROWS - 1) / MOY_AXS_BAND_ROWS)
#define MOY_AXS_MAX_FBS      3

// A band must be ONE DMA transaction (S3: 1<<18 bits = 32768 B) -- moy_lcd's
// assert, same reason: an oversized band splits, the split's second chunk
// arrives with no accounting, and the pump silently blocks.
_Static_assert(MOY_AXS_BAND_BYTES <= 32768,
               "a band must fit one SPI DMA transaction (S3: 32768 B)");


static spi_device_handle_t s_dev;
static bool s_bus_up;
static bool s_dev_up;
static uint8_t *s_fbs[MOY_AXS_MAX_FBS];
static int s_nfbs;
static uint8_t s_madctl;
static bool s_bus_held;                // spi_device_acquire_bus is ours right now

// The in-flight flush -- the bookkeeping, the two internal-SRAM bounce slots,
// the CORE-0 FEEDER (#202's recorded strategic lever, shipped here 2026-08-19)
// and the handoff protocol are all `moy_flush`'s, one body with the T-Deck's
// moy_lcd since 2026-08-21. READ moy_flush.h. What this file supplies is the
// three transport hooks further down and the ops struct that names them; the
// board state they need is below.
//
// The feeder is why this board's flush stopped costing the VM core: before it,
// the band feed -- the rotate/fold synthesis plus the queueing -- ran ON the
// VM core, billed to every frame (~6.6ms of pump CPU at the game window's
// size, Star Catcher on this glass), and STARVED whenever the VM sat inside a
// long native call (a moycore tick pumps nothing), which held the measured
// flush wall at ~12.4ms against a ~7.7ms game-window transfer.

// One transaction struct per band, stable for the whole frame: a queued
// descriptor must outlive its completion, and with NO_RETURN_RESULT the ISR is
// its last reader.
static spi_transaction_t s_band_trans[MOY_AXS_BANDS];
// The pixel-write CS chain is asserted: set when the header ships, cleared
// when the LAST band is queued (its completion raises CS) or by the close in
// frame_end. Feeder-owned.
static bool s_cs_open;
// THE FAILURE PATHS' proof hook: one fault, consumed by the next flush.
static volatile int s_fault;
#define MOY_AXS_FAULT_DROP  1   // band 1 is counted but never queued: a band that never completes
#define MOY_AXS_FAULT_QERR  2   // band 1 is refused by the transport
#define MOY_AXS_FAULT_HDR   3   // frame_begin fails after the pixel header, CS held
#define MOY_AXS_FAULT_LATE  4   // the last band is fed after the deadline and completes late
// How long frame_end waits for the bands it queued to complete before it
// releases the bus: a band is ~1ms of wire, so this only runs its course on a
// peripheral that has stopped completing.
#define MOY_AXS_QUIET_TICKS 10
// The pixel-write header, DMA-visible (polling tx still wants a real buffer).
static DMA_ATTR uint8_t s_pix_hdr[4] = { AXS_OP_PIX4, 0x00, CMD_RAMWR, 0x00 };

// THE BOARD'S HALF of the engine (moy_flush.h): the QSPI transport, which is
// the one thing Phase C said the two S3 panels can never share. All three run
// on the FEEDER task and so must never raise -- they return esp_err_t and the
// engine latches it for the next kick/show to report.
static esp_err_t moy_axs_frame_begin(void);
static esp_err_t moy_axs_queue_band(uint8_t *slot, const uint8_t *src, int k,
                                    int y, int rows, bool last);
static void moy_axs_frame_end(bool ok);

static const moy_flush_ops_t MOY_AXS_FLUSH_OPS = {
    .frame_begin   = moy_axs_frame_begin,
    .queue_band    = moy_axs_queue_band,
    .frame_end     = moy_axs_frame_end,
    .task_name     = "moy_axs_feed",
    .band_rows     = MOY_AXS_BAND_ROWS,
    .band_bytes    = MOY_AXS_BAND_BYTES,
    .bounce_slots  = MOY_AXS_BOUNCE_SLOTS,
};

// Which 90-degree rotation ships (see PORTRAIT above), or none: a portrait
// console is MOY_FOLD_STRAIGHT, P[py][px] = L[py][px]. Two mappings from the
// LOGICAL landscape buffer L[ly][lx] (320 rows x 480 cols) to the PHYSICAL
// panel P[py][px] (480 rows x 320 cols):
//   rot 0:  P[py][px] = L[px][PANEL_H-1-py]   (logical top edge -> one side)
//   rot 1:  P[py][px] = L[PANEL_W-1-px][py]   (the other way up)
// Both read the logical buffer SEQUENTIALLY along lx in the inner walk, so
// they cost the same; the default is the direction the owner confirmed
// upright on glass. Decided at the bring-up, from this start's screen.
static int s_rot = MOY_FOLD_STRAIGHT;

// --- the #190-cousin GAME FOLD (armed by DeviceCanvas.blit_game through
// guition_panel; see that module's prose). While armed, the flush SYNTHESIZES
// every band -- the bezels + the game pixels read STRAIGHT from the
// (scratch-snapshotted) game buffer, at any integer scale -- and the root
// framebuffer is neither written by a composite nor read by the pump.
//
// The LATCH, the FENCE and the gather are `moy_fold` (moy_fold.h); what is this
// board's is the game WINDOW below, which only a panel with persistent GRAM can
// have. `_Static_assert` because the rotated gather
// builds one axis map per band on its stack.
_Static_assert(MOY_AXS_BAND_ROWS <= MOY_FOLD_MAX_BAND_ROWS,
               "moy_fold_band_rot's per-band axis map is MOY_FOLD_MAX_BAND_ROWS long");
static uint32_t s_fold_win_frames;     // folded flushes that shipped game-window-only

// THE GAME WINDOW (owner's insight, 2026-08-19: "it doesn't move double the
// pixels -- the banding around the game never changes"). The panel's GRAM
// persists, so the bezels only need shipping when they might have changed:
// the FIRST folded flush after anything else goes full-screen (the bezels
// + game), and every folded flush after it, same geometry and bezel colour,
// arms CASET/RASET to just the game's physical rectangle (8-aligned -- the
// AXS draw-rounding) and ships game bytes alone. A 320x240 game is 153,600 B,
// a ~7.7ms transfer against the full frame's ~15.4 -- the flush ceiling for
// play frames roughly doubles, and the synthesis halves with it. Straight
// through, the game's rect must be the window exactly (moy_axs_game_window).
// Every flush (windowed or not) runs through one window state, full-panel by
// default:
static int s_win_x, s_win_y, s_win_w, s_win_h;   // physical rect this flush
static int s_win_bands;                          // ceil(s_win_h / BAND_ROWS)
// THE WINDOW'S STEP: a window starts and ends on a multiple of it (the AXS
// draw-rounding). Upright a game's rect off the step ships as the whole panel
// (moy_axs_game_window), so the console stands games on it: it reads
// WINDOW_STEP (moy_axs_attr), 1 turned, where the gather fills the slivers.
#define MOY_AXS_WINDOW_STEP 8
// What the glass holds outside the game (moy_fold_window): cleared by any
// flush the fold does not decide, and by a rot flip.
static moy_fold_glass_t s_glass;

// This panel's half of the fold: the rotation and the window rect. The gather
// itself is moy_fold_band_rot -- one body with the T-Deck's straight-through
// form, which is what makes both testable off a board.
static void moy_axs_fold_band(uint8_t *slot, int k, int rows) {
    if (s_rot == MOY_FOLD_STRAIGHT) {
        // The whole panel, or the game's rect alone (moy_axs_game_window).
        int y = s_win_y + k * MOY_AXS_BAND_ROWS;
        if (s_win_w == MOY_AXS_PANEL_W) {
            moy_fold_band(slot, MOY_AXS_PANEL_W, y, rows);
        } else {
            moy_fold_band_game(slot, y, rows);
        }
        return;
    }
    const moy_fold_rot_t geom = {
        MOY_AXS_PANEL_W, MOY_AXS_PANEL_H, s_rot, s_win_x, s_win_y, s_win_w,
    };
    moy_fold_band_rot(slot, &geom, s_win_y + k * MOY_AXS_BAND_ROWS, rows);
}

// Fill a bounce slot with physical band `k` of the window from the logical
// framebuffer: the window's span of each row, straight through, or turned
// from a landscape one. Turned, the loop order is the whole trick: outer over px
// (= a LOGICAL ROW of the source), inner over the band's physical rows
// (= consecutive lx, sequential PSRAM reads -- every 32B cache line fully
// used, same total read traffic as a straight memcpy); the writes scatter
// with a 640B stride, into internal SRAM, where a scatter is free. `-O3` on
// this loop and on moy_fold_band_rot was A/B'd on glass (2026-09-05, #205)
// and made both SLOWER -- the moy_gfx pragma's verdict does not transfer.
static void moy_axs_rotate_band(uint8_t *slot, const uint8_t *fb, int k,
                                int rows) {
    const uint16_t *src = (const uint16_t *)fb;
    uint16_t *dst = (uint16_t *)slot;
    int py0 = s_win_y + k * MOY_AXS_BAND_ROWS;
    const size_t lw = (size_t)MOY_AXS_W;
    if (s_rot == MOY_FOLD_STRAIGHT) {
        // A logical row is a physical one: the window's span of each.
        for (int r = 0; r < rows; r++) {
            memcpy(dst + (size_t)r * s_win_w,
                   src + (size_t)(py0 + r) * lw + s_win_x,
                   (size_t)s_win_w * 2u);
        }
    } else if (s_rot == 0) {
        // lx = PANEL_H-1-py, descending as py ascends: read backwards.
        for (int px = s_win_x; px < s_win_x + s_win_w; px++) {
            const uint16_t *srow = src + (size_t)px * lw
                                   + (MOY_AXS_PANEL_H - 1 - py0);
            uint16_t *d = dst + (px - s_win_x);
            for (int r = 0; r < rows; r++) {
                *d = srow[-r];
                d += s_win_w;
            }
        }
    } else {
        // ly = PANEL_W-1-px, lx = py: read forwards.
        for (int px = s_win_x; px < s_win_x + s_win_w; px++) {
            const uint16_t *srow = src
                + (size_t)(MOY_AXS_PANEL_W - 1 - px) * lw + py0;
            uint16_t *d = dst + (px - s_win_x);
            for (int r = 0; r < rows; r++) {
                *d = srow[r];
                d += s_win_w;
            }
        }
    }
}

static void moy_axs_check(esp_err_t err, const char *what) {
    if (err != ESP_OK) {
        mp_raise_msg_varg(&mp_type_OSError, MP_ERROR_TEXT("moy_axs %s: err 0x%x"),
                          what, (unsigned)err);
    }
}

static void moy_axs_require(void) {
    if (!s_dev_up) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_axs not initialized"));
    }
}

// After a drain. Its false has two meanings -- the frame finished unclean, or
// the feeder never handed it back -- and only the first may be followed by a
// kick, a command on the bus or a write to the fold/bezel state, because the
// feeder reads all three from inside a frame it still holds.
static void moy_axs_require_idle(void) {
    if (moy_flush.frame_busy) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_axs: feeder busy"));
    }
}

// The boot animation's band in flight (moy_axs_kband): its data queued, the
// bus held until the ISR has sent it.
static spi_transaction_t s_kband_t;
static volatile bool s_kband_busy;
static bool s_kband_held;

// SPI post-transfer callback, ISR context: count BAND completions only. The
// command/param/header polling transmits also come through here, so bands mark
// themselves via trans->user.
static IRAM_ATTR void moy_axs_post_cb(spi_transaction_t *t) {
    if (t == &s_kband_t) {
        s_kband_busy = false;
    } else if (t->user != NULL) {
        // The counting and the feeder wake are the engine's, static inline so
        // this callback keeps its IRAM placement.
        moy_flush_band_done_from_isr();
    }
}

// A pin the profile does not have (-1) is absent: nothing to park.
static void moy_axs_park_pin(int gpio, int level) {
    if (gpio < 0) {
        return;
    }
    gpio_config_t cfg = {
        .pin_bit_mask = 1ULL << gpio,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&cfg);
    gpio_set_level(gpio, level);
}

static void moy_axs_free_all(void) {
    for (int i = 0; i < MOY_AXS_MAX_FBS; i++) {
        if (s_fbs[i]) { heap_caps_free(s_fbs[i]); s_fbs[i] = NULL; }
    }
    s_nfbs = 0;
    s_cs_open = false;
    s_fault = 0;
    moy_flush_reset();
    moy_fold_reset();          // the fold's src was one of the buffers just freed
    moy_flush.frame_clean = true;
}

// End whatever write CS is holding open (THE FAILURE PATHS): one 1-line DCS
// NOP header with no KEEP_ACTIVE. Mid-write the bridge takes the four bytes as
// the tail of what it was receiving -- a few garbage pixels in a frame that
// already failed, overwritten by the next -- and with CS already high it is a
// NOP command. The polling path first waits out every band this device still
// has on the wire, which is what makes it safe to send after queued bands.
// Bus acquired.
static esp_err_t moy_axs_cs_close_acquired(void) {
    uint8_t nop[4] = { AXS_OP_CMD1, 0x00, 0x00, 0x00 };
    spi_transaction_t t = { 0 };
    t.length = 32;
    t.tx_buffer = nop;
    s_cs_open = false;
    return spi_device_polling_transmit(s_dev, &t);
}

// One panel command over the 1-line opcode path, bus ALREADY ACQUIRED by the
// caller. `data` is COPIED to the stack first: the init table lives in flash
// rodata and the SPI DMA cannot read flash-mapped memory -- the stack
// (internal SRAM) is DMA-reachable.
static esp_err_t moy_axs_cmd_acquired(uint8_t cmd, const uint8_t *data, size_t len) {
    uint8_t hdr[4] = { AXS_OP_CMD1, 0x00, cmd, 0x00 };
    uint8_t pbuf[16];
    if (len > sizeof(pbuf)) {
        return ESP_ERR_INVALID_ARG;
    }
    if (len) {
        memcpy(pbuf, data, len);
    }
    spi_transaction_t t = { 0 };
    t.length = 32;
    t.tx_buffer = hdr;
    if (len) {
        t.flags = SPI_TRANS_CS_KEEP_ACTIVE;
    }
    esp_err_t err = spi_device_polling_transmit(s_dev, &t);
    if (err == ESP_OK && len) {
        spi_transaction_t d = { 0 };
        d.length = len * 8;
        d.tx_buffer = pbuf;
        err = spi_device_polling_transmit(s_dev, &d);
        if (err != ESP_OK) {
            moy_axs_cs_close_acquired();    // the header left CS held for these
        }
    }
    return err;
}

// The same, acquiring the bus itself (init-time / REPL escape hatches).
static void moy_axs_cmd(uint8_t cmd, const uint8_t *data, size_t len) {
    moy_axs_check(spi_device_acquire_bus(s_dev, portMAX_DELAY), "acquire");
    esp_err_t err = moy_axs_cmd_acquired(cmd, data, len);
    spi_device_release_bus(s_dev);
    moy_axs_check(err, "cmd");
}

// Arm the write window to a physical rect. Bus must be acquired. See THE
// WINDOW MUST BE ARMED above -- without this the panel discards every pixel
// write; and see THE GAME WINDOW for why the rect is not always full-screen.
static esp_err_t moy_axs_arm_window_acquired(int x, int y, int w, int h) {
    uint8_t p[4];
    int x1 = x + w - 1, y1 = y + h - 1;
    p[0] = x >> 8; p[1] = x & 0xFF;
    p[2] = x1 >> 8; p[3] = x1 & 0xFF;
    esp_err_t err = moy_axs_cmd_acquired(0x2A, p, 4);   // CASET
    if (err != ESP_OK) {
        return err;
    }
    p[0] = y >> 8; p[1] = y & 0xFF;
    p[2] = y1 >> 8; p[3] = y1 & 0xFF;
    return moy_axs_cmd_acquired(0x2B, p, 4);            // RASET
}

// The fold geometry's physical rect, 8-aligned outward (the AXS
// draw-rounding; the synthesis paints any alignment sliver black), or the
// whole panel. Writes s_win_*.
static void moy_axs_set_window(const int *r) {
    s_win_x = r[0]; s_win_w = r[2];
    s_win_y = r[1]; s_win_h = r[3];
    s_win_bands = (s_win_h + MOY_AXS_BAND_ROWS - 1) / MOY_AXS_BAND_ROWS;
}

static void moy_axs_set_full_window(void) {
    s_win_x = 0; s_win_y = 0;
    s_win_w = MOY_AXS_PANEL_W; s_win_h = MOY_AXS_PANEL_H;
    s_win_bands = MOY_AXS_BANDS;
}


// ---- the panel brought up: the binding's init() and the kernel's ----------
// No raise and no VM in here: the kernel's recovery floor (native/moy_kernel)
// calls it on a boot no VM has run in. `what` names the step that failed.
static void moy_axs_decide_window(void);

static esp_err_t moy_axs_bringup(int nfbs, int pclk_hz, const char **what) {
    s_rot = MOY_AXS_TURNED ? 0 : MOY_FOLD_STRAIGHT;
    // Backlight LOW before anything else (#45): power-on GRAM is noise.
    moy_axs_park_pin(axs_bl(), 0);

    for (int i = 0; i < nfbs; i++) {
        s_fbs[i] = heap_caps_malloc(MOY_AXS_FB_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (s_fbs[i] == NULL) {
            moy_axs_free_all();
            *what = "no PSRAM framebuffer";
            return ESP_ERR_NO_MEM;
        }
        memset(s_fbs[i], 0, MOY_AXS_FB_BYTES);
    }
    s_nfbs = nfbs;
    // THE SHARED ENGINE: the internal-SRAM bounce slots plus the core-0 feeder
    // and its semaphores, all idempotent across a soft reset. Started HERE,
    // before the bus, so a memory failure leaves nothing half-built; the task
    // simply waits on its semaphore until the first kick(), which cannot
    // happen until this function has returned. A dead feeder is fatal: there
    // is no feederless flush path to fall back to.
    if (!moy_flush_start(&MOY_AXS_FLUSH_OPS)) {
        moy_axs_free_all();
        *what = "no internal DMA bounce / feeder";
        return ESP_ERR_NO_MEM;
    }

    spi_bus_config_t bus_cfg = {
        .sclk_io_num = moy_board_pin("panel", "clk"),
        .data0_io_num = moy_board_pin("panel", "d0"),
        .data1_io_num = moy_board_pin("panel", "d1"),
        .data2_io_num = moy_board_pin("panel", "d2"),
        .data3_io_num = moy_board_pin("panel", "d3"),
        .max_transfer_sz = MOY_AXS_BAND_BYTES + 64,
        .flags = SPICOMMON_BUSFLAG_MASTER | SPICOMMON_BUSFLAG_QUAD,
        // The done-ISR lands on CORE 0 with the feeder (the VM core never
        // fields per-band interrupts); the AUTO default would pin it to the
        // init caller's core, which is the VM's.
        .isr_cpu_id = ESP_INTR_CPU_AFFINITY_0,
    };
    esp_err_t err = spi_bus_initialize(MOY_AXS_SPI_HOST, &bus_cfg, SPI_DMA_CH_AUTO);
    if (err != ESP_OK) {
        moy_axs_free_all();
        *what = "spi_bus_initialize";
        return err;
    }
    s_bus_up = true;

    spi_device_interface_config_t dev_cfg = {
        .clock_speed_hz = pclk_hz,
        .mode = 0,
        .spics_io_num = moy_board_pin("panel", "cs"),
        // Bands the ISR has not STARTED yet: with NO_RETURN_RESULT a slot
        // frees the moment the ISR picks the band up, and the engine never
        // hands over more than its bounce slots' worth -- so a full queue can
        // only mean the ISR has stopped, which the deadline then names.
        .queue_size = MOY_AXS_BOUNCE_SLOTS + 2,
        // NO_RETURN_RESULT: THE FAILURE PATHS above. The driver requires a
        // post_cb in its place, which this module always had.
        .flags = SPI_DEVICE_HALFDUPLEX | SPI_DEVICE_NO_RETURN_RESULT,
        .post_cb = moy_axs_post_cb,
    };
    err = spi_bus_add_device(MOY_AXS_SPI_HOST, &dev_cfg, &s_dev);
    if (err != ESP_OK) {
        spi_bus_free(MOY_AXS_SPI_HOST);
        s_bus_up = false;
        moy_axs_free_all();
        *what = "spi_bus_add_device";
        return err;
    }
    s_dev_up = true;

    // No reset GPIO on this board; the panel takes SLPOUT ~120ms after power.
    vTaskDelay(pdMS_TO_TICKS(10));
    for (size_t i = 0; i < MP_ARRAY_SIZE(MOY_AXS_INIT); i++) {
        const moy_axs_cmd_t *c = &MOY_AXS_INIT[i];
        err = spi_device_acquire_bus(s_dev, portMAX_DELAY);
        if (err == ESP_OK) {
            err = moy_axs_cmd_acquired(c->cmd, c->len ? c->data : NULL, c->len);
            spi_device_release_bus(s_dev);
        }
        if (err != ESP_OK) {
            *what = "cmd";
            return err;
        }
        if (c->delay_ms) {
            vTaskDelay(pdMS_TO_TICKS(c->delay_ms));
        }
    }
    s_madctl = 0x00;
    moy_axs_set_full_window();
    return ESP_OK;
}

// The kernel brings the panel up with the console compositor's framebuffer
// count (BandedCompositor's nfbs=2): at first light, before any VM, the
// console's init then takes the panel as it is, the logo still showing.
#define MOY_AXS_KERNEL_FBS 2

int moy_axs_kinit(void) {
    const char *what = "";
    return s_dev_up ? ESP_OK : moy_axs_bringup(MOY_AXS_KERNEL_FBS, MOY_AXS_PCLK_HZ, &what);
}

uint16_t *moy_axs_kfb(void) {
    return (uint16_t *)s_fbs[0];
}

// show(0) without the GIL: kick framebuffer 0 full-screen and wait it out.
int moy_axs_kpresent(void) {
    if (!s_dev_up) {
        return ESP_ERR_INVALID_STATE;
    }
    if (!moy_flush_kdrain() && moy_flush.frame_busy) {
        return ESP_ERR_TIMEOUT;
    }
    (void)moy_flush_take_err();
    moy_axs_decide_window();
    moy_flush_kick(s_fbs[0], s_win_h);
    bool ok = moy_flush_kdrain();
    esp_err_t e = moy_flush_take_err();
    return e != ESP_OK ? e : (ok ? ESP_OK : ESP_ERR_TIMEOUT);
}

// Until the band in flight has been sent, and the bus given back. A band
// the ISR never finishes (a second) leaves its bus held: the panel is gone.
static esp_err_t moy_axs_kband_land(void) {
    if (!s_kband_held) {
        return ESP_OK;
    }
    int64_t until = esp_timer_get_time() + 1000000;
    while (s_kband_busy && esp_timer_get_time() < until) {
        esp_rom_delay_us(10);
    }
    if (s_kband_busy) {
        return ESP_ERR_TIMEOUT;
    }
    s_kband_held = false;
    spi_device_release_bus(s_dev);
    return ESP_OK;
}

// Ship `src`, a whole logical frame in wire order, full-screen without the
// GIL: the previous frame waited out first, this one too when `wait` (its own
// error then, else the previous frame's). The kernel's frames: first light,
// the floor, the boot animation (moy_boot.h's THE BOOT ANIMATION).
int moy_axs_kblit(const uint16_t *src, bool wait) {
    if (!s_dev_up) {
        return ESP_ERR_INVALID_STATE;
    }
    esp_err_t landed = moy_axs_kband_land();
    if (landed != ESP_OK) {
        return landed;
    }
    moy_flush_kdrain();
    esp_err_t e = moy_flush_take_err();
    moy_fold_consume();
    moy_fold_glass_lost(&s_glass);
    moy_axs_set_full_window();
    moy_flush_kick((const uint8_t *)src, s_win_h);
    if (!wait) {
        return e;
    }
    bool ok = moy_flush_kdrain();
    e = moy_flush_take_err();
    return e != ESP_OK ? e : (ok ? ESP_OK : ESP_ERR_TIMEOUT);
}

// The boot animation's hold on the glass (moy_flush.h's THE LEND): lent to
// the calling task, and handed back a frame the console showed meanwhile at a
// time (NULL: none, and the console's again).
void moy_axs_klend(void) {
    moy_flush_lend();
}

const uint16_t *moy_axs_kback(void) {
    if (moy_axs_kband_land() != ESP_OK) {
        return NULL;
    }
    int rows;
    return (const uint16_t *)moy_flush_lend_back(&rows);
}

// The second bounce slot only: kband turns the window into the first, a
// copy, so the player's one band is free again when kband returns.
uint8_t *moy_axs_kslot(int i, size_t *n) {
    return i == 0 ? moy_flush_slot(1, n) : NULL;
}

// The boot animation's band, by the task the engine is lent to, its feeder
// idle: the LOGICAL `w` x `rows` window at (x, y), its rows packed at `px`,
// turned onto the portrait glass into a bounce slot (moy_fold_turn) and
// written as a window of its own under one CS assertion, its data by DMA:
// it returns once the band is queued, `px` free, and the next band is
// drawn while this one goes out (the next band, kblit and kback wait it
// out before the slot is written again). Its corners fall on the 8-pixel grid THE GAME
// WINDOW rounds to. The card has a bus of its own here, so no store lock.
int moy_axs_kband(const uint16_t *px, int x, int y, int w, int rows) {
    if (!s_dev_up) {
        return ESP_ERR_INVALID_STATE;
    }
    if (((x | y | w | rows) & 7) != 0 || w <= 0 || rows <= 0
        || x + w > MOY_AXS_W || y + rows > MOY_AXS_H
        || (size_t)w * (size_t)rows * 2u > (size_t)MOY_AXS_BAND_BYTES) {
        return ESP_ERR_INVALID_ARG;
    }
    if (!moy_flush_kdrain()) {
        return ESP_ERR_TIMEOUT;
    }
    const moy_fold_rot_t geom = { MOY_AXS_PANEL_W, MOY_AXS_PANEL_H, s_rot, 0, 0, 0 };
    // The first slot, once the band before has left it: the second is the
    // player's (moy_axs_kslot).
    uint16_t *slot = (uint16_t *)moy_flush.bounce[0];
    esp_err_t err = moy_axs_kband_land();
    if (err != ESP_OK) {
        return err;
    }
    int r[4];
    moy_fold_turn(slot, px, x, y, w, rows, &geom, r);
    err = spi_device_acquire_bus(s_dev, portMAX_DELAY);
    if (err != ESP_OK) {
        return err;
    }
    moy_fold_glass_lost(&s_glass);
    err = moy_axs_arm_window_acquired(r[0], r[1], r[2], r[3]);
    if (err == ESP_OK) {
        spi_transaction_t hdr = { 0 };
        hdr.length = 32;
        hdr.tx_buffer = s_pix_hdr;
        hdr.flags = SPI_TRANS_CS_KEEP_ACTIVE;
        err = spi_device_polling_transmit(s_dev, &hdr);
        if (err == ESP_OK) {
            memset(&s_kband_t, 0, sizeof(s_kband_t));
            s_kband_t.length = (size_t)w * (size_t)rows * 2u * 8u;
            s_kband_t.tx_buffer = slot;
            s_kband_t.flags = SPI_TRANS_MODE_QIO;
            s_kband_busy = true;
            err = spi_device_queue_trans(s_dev, &s_kband_t, portMAX_DELAY);
            if (err == ESP_OK) {
                s_kband_held = true;
                return ESP_OK;
            }
            s_kband_busy = false;
            moy_axs_cs_close_acquired();    // the header left CS held
        }
    }
    spi_device_release_bus(s_dev);
    return err;
}

int moy_axs_kland(void) {
    return moy_axs_kband_land();
}

// The light at `level` (moy_light.h: 0 off, 255 full; see BACKLIGHT above).
void moy_axs_kbacklight(int level) {
    moy_light_ledc_set(axs_bl(), false, level);
}

// The light's hardware setting now: the channel's duty (moy_light_ledc_duty).
int moy_axs_klight(void) {
    return moy_light_ledc_duty();
}

// init(nfbs=2, pclk_hz=40000000) -> None
static mp_obj_t moy_axs_init(size_t n_args, const mp_obj_t *pos, mp_map_t *kw) {
    static const mp_arg_t allowed[] = {
        { MP_QSTR_nfbs,    MP_ARG_INT, { .u_int = 2 } },
        { MP_QSTR_pclk_hz, MP_ARG_INT, { .u_int = MOY_AXS_PCLK_HZ } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all(n_args, pos, kw, MP_ARRAY_SIZE(allowed), allowed, args);

    if (s_dev_up) {
        // Soft reset: the Python side is gone but these statics are not, and
        // the DMA is long finished. Clear the band bookkeeping (moy_lcd's
        // lesson: a leftover bnc_total makes the next drain feed a dead
        // frame) and let a stuck bus hold go.
        moy_flush_drain();          // wait any in-flight FEEDER frame out
        moy_axs_require_idle();     // ...and never reset under one still held
        if (s_bus_held) {
            spi_device_release_bus(s_dev);
            s_bus_held = false;
        }
        moy_flush_reset();
        moy_fold_reset();
        s_cs_open = false;
        s_fault = 0;
        moy_fold_glass_lost(&s_glass);
        moy_axs_set_full_window();
        return mp_const_none;
    }
    int nfbs = args[0].u_int;
    if (nfbs < 1 || nfbs > MOY_AXS_MAX_FBS) {
        mp_raise_ValueError(MP_ERROR_TEXT("nfbs 1..3"));
    }

    const char *what = "";
    esp_err_t err = moy_axs_bringup(nfbs, args[1].u_int, &what);
    if (err == ESP_ERR_NO_MEM) {
        mp_raise_msg_varg(&mp_type_MemoryError, MP_ERROR_TEXT("moy_axs: %s"), what);
    }
    moy_axs_check(err, what);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(moy_axs_init_obj, 0, moy_axs_init);

static mp_obj_t moy_axs_deinit(void) {
    // moy_flush_stop() waits the feeder out and frees the bounce slots --
    // before the SPI device goes away under them. When it CANNOT, it frees
    // nothing and says so, and this must not proceed either: the feeder is
    // still queueing bands on the device that is about to be removed.
    if (s_dev_up) { moy_flush_drain(); }
    if (!moy_flush_stop()) {
        mp_raise_msg(&mp_type_OSError,
                     MP_ERROR_TEXT("moy_axs: feeder still running"));
    }
    if (s_dev_up) { spi_bus_remove_device(s_dev); s_dev = NULL; s_dev_up = false; }
    if (s_bus_up) { spi_bus_free(MOY_AXS_SPI_HOST); s_bus_up = false; }
    moy_axs_free_all();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_deinit_obj, moy_axs_deinit);

static mp_obj_t moy_axs_fb(size_t n_args, const mp_obj_t *a) {
    if (s_nfbs == 0) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_axs not initialized"));
    }
    mp_int_t n = (n_args > 0) ? mp_obj_get_int(a[0]) : 0;
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    return mp_obj_new_memoryview('B' | MP_OBJ_ARRAY_TYPECODE_FLAG_RW,
                                 MOY_AXS_FB_BYTES, s_fbs[n]);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_axs_fb_obj, 0, 1, moy_axs_fb);

static mp_obj_t moy_axs_nfbs(void) {
    return MP_OBJ_NEW_SMALL_INT(s_nfbs);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_nfbs_obj, moy_axs_nfbs);

// ---- the board's half of the shared engine (moy_flush.h) -------------------
// All three hooks run on the FEEDER task, so none may raise: errors return and
// the engine latches them into moy_flush.tx_err for the next MP-side kick() or
// show() to report. This is the QSPI TRANSPORT -- the one part Phase C said
// the two S3 panels can never share.

static inline bool moy_axs_fault_take(int kind) {
    if (s_fault != kind) {
        return false;
    }
    s_fault = 0;
    return true;
}

// frame_begin: acquire the bus (CS_KEEP_ACTIVE demands the holder), arm the
// window EVERY frame (the discard rule -- THE WINDOW MUST BE ARMED above),
// then ship the 1-line pixel-write header with CS held for the bands that
// follow. The window rect is whatever the MP-side decision left in s_win_*
// (THE GAME WINDOW).
static esp_err_t moy_axs_frame_begin(void) {
    esp_err_t err = spi_device_acquire_bus(s_dev, portMAX_DELAY);
    if (err != ESP_OK) {
        return err;
    }
    s_bus_held = true;
    err = moy_axs_arm_window_acquired(s_win_x, s_win_y, s_win_w, s_win_h);
    if (err == ESP_OK) {
        spi_transaction_t hdr = { 0 };
        hdr.length = 32;
        hdr.tx_buffer = s_pix_hdr;
        hdr.flags = SPI_TRANS_CS_KEEP_ACTIVE;
        err = spi_device_polling_transmit(s_dev, &hdr);
    }
    if (err == ESP_OK) {
        s_cs_open = true;
        if (moy_axs_fault_take(MOY_AXS_FAULT_HDR)) {
            err = ESP_FAIL;
        }
    }
    if (err != ESP_OK) {
        // Whatever is on the glass is no longer a picture this fold laid.
        moy_fold_glass_lost(&s_glass);
    }
    return err;
}

// queue_band: synthesize physical band k into the slot the engine has already
// verified is free -- the rotate-gather from the logical landscape buffer, or
// the fold's bezels+game synthesis -- and queue it on 4 lines with CS held
// until the LAST band ends the write.
//
// Cheap and non-blocking: we hold the bus for the whole frame, so there is no
// acquire wait anywhere in here. A queue-full return can only mean the ISR
// stopped taking bands (queue_size in init); the engine latches and counts it.
static esp_err_t moy_axs_queue_band(uint8_t *slot, const uint8_t *src, int k,
                                    int y, int rows, bool last) {
    (void)y;
    if (last && moy_axs_fault_take(MOY_AXS_FAULT_LATE)) {
        vTaskDelay(pdMS_TO_TICKS(MOY_FLUSH_TIMEOUT_US / 1000 + 20));
    }
    if (moy_fold.inflight) {
        moy_axs_fold_band(slot, k, rows);
    } else {
        moy_axs_rotate_band(slot, src, k, rows);
    }
    if (k == 1) {
        if (moy_axs_fault_take(MOY_AXS_FAULT_QERR)) {
            return ESP_FAIL;
        }
        if (moy_axs_fault_take(MOY_AXS_FAULT_DROP)) {
            return ESP_OK;
        }
    }
    spi_transaction_t *t = &s_band_trans[k];
    memset(t, 0, sizeof(*t));
    t->length = (size_t)rows * (size_t)s_win_w * 2 * 8;
    t->tx_buffer = slot;
    t->user = (void *)1;            // post_cb counts only bands
    t->flags = SPI_TRANS_MODE_QIO;  // data on 4 lines
    if (!last) {
        t->flags |= SPI_TRANS_CS_KEEP_ACTIVE;
    }
    esp_err_t err = spi_device_queue_trans(s_dev, t, 0);
    if (err == ESP_OK && last) {
        s_cs_open = false;          // its completion is what raises CS
    }
    return err;
}

// frame_end: wait out every band the transport was handed (each still reads a
// bounce slot and holds CS until it completes -- bounded, because a band the
// peripheral never completes is the one fault this path cannot clear), close
// the CS chain if this frame's last band never did, and hand the bus back.
// Runs on every handoff, including a failed frame_begin.
static void moy_axs_frame_end(bool ok) {
    (void)ok;
    if (s_bus_held) {
        for (int i = 0; i < MOY_AXS_QUIET_TICKS
                        && moy_flush.done < moy_flush.target; i++) {
            ulTaskNotifyTake(pdTRUE, 1);
        }
        if (s_cs_open) {
            moy_axs_cs_close_acquired();
        }
        spi_device_release_bus(s_dev);
        s_bus_held = false;
    }
    moy_fold_end();
}

// MP-side: decide THIS frame's window before handing it to the engine.
//
// Consume the one-shot fold arm FIRST -- the window decision needs it (THE
// GAME WINDOW above; the decision is moy_fold_window's, moy_fold.h). Runs
// with the feeder IDLE (every caller drains first), which is what keeps the
// fold/bezel history race-free.
// Whether `r`, the physical rect a steady folded flush would ship (the
// game's, aligned outward to the step, or past it for a held stick), can be.
// False where the straight-through gather cannot ship it
// (moy_fold_band_game fills the game's rect alone, so the rect must be
// exactly that), and the flush ships the whole panel.
static bool moy_axs_game_window(const int r[4]) {
    if (s_rot != MOY_FOLD_STRAIGHT || r[2] == MOY_AXS_PANEL_W) {
        return true;
    }
    return r[0] == moy_fold.ox && r[1] == moy_fold.oy
        && r[2] == moy_fold.vw * moy_fold.scale && r[3] == moy_fold.vh * moy_fold.scale;
}

static void moy_axs_decide_window(void) {
    const moy_fold_rot_t geom = { MOY_AXS_PANEL_W, MOY_AXS_PANEL_H, s_rot, 0, 0, 0 };
    int r[4];
    if (moy_fold_window(&s_glass, moy_fold_consume(), &geom, MOY_AXS_WINDOW_STEP, r)
        && moy_axs_game_window(r)) {
        moy_axs_set_window(r);
        s_fold_win_frames++;
    } else {
        moy_axs_set_full_window();
    }
}

static int moy_axs_fb_index(size_t n_args, const mp_obj_t *a) {
    mp_int_t n = (n_args > 0) ? mp_obj_get_int(a[0]) : 0;
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    return (int)n;
}

// ---- the transport the kernel's banded present drives (native/moy_glass) ---
// MOY_KERNEL_PANEL(kwait/kkick/kship/knfbs): the verbs below with no raise, an
// error returned instead, called from the VM's task (the drain releases the
// GIL). kick/show/drain are the MP face of the same three.

int moy_axs_knfbs(void) {
    return s_nfbs;
}

uint8_t *moy_axs_kfbn(int n) {
    return (n >= 0 && n < s_nfbs) ? s_fbs[n] : NULL;
}

bool moy_axs_kwait(void) {
    return !s_dev_up ? true : moy_flush_drain();
}

// Begin shipping framebuffer n and return. The FEEDER runs the SPI, so an
// error surfaces one frame late: the finished frame's is returned before this
// one is handed over; a feeder still holding the last frame refuses the kick.
int moy_axs_kkick(int n) {
    if (!s_dev_up) {
        return ESP_ERR_INVALID_STATE;
    }
    if (n < 0 || n >= s_nfbs) {
        return ESP_ERR_INVALID_ARG;
    }
    moy_flush_drain();
    if (moy_flush.frame_busy) {
        return ESP_ERR_INVALID_STATE;
    }
    esp_err_t e = moy_flush_take_err();
    if (e != ESP_OK) {
        return e;
    }
    moy_axs_decide_window();
    // s_win_h is what the engine slices into bands -- the same ceil() that
    // produced s_win_bands, which fold_test still walks.
    moy_flush_kick(s_fbs[n], s_win_h);
    return ESP_OK;
}

// Ship framebuffer n and wait it out: this frame's own error, or a timeout.
int moy_axs_kship(int n) {
    if (!s_dev_up) {
        return ESP_ERR_INVALID_STATE;
    }
    if (n < 0 || n >= s_nfbs) {
        return ESP_ERR_INVALID_ARG;
    }
    moy_flush_drain();
    if (moy_flush.frame_busy) {
        return ESP_ERR_INVALID_STATE;
    }
    (void)moy_flush_take_err();     // show reports its OWN frame's errors
    moy_axs_decide_window();
    moy_flush_kick(s_fbs[n], s_win_h);
    bool ok = moy_flush_drain();
    esp_err_t e = moy_flush_take_err();
    return e != ESP_OK ? e : (ok ? ESP_OK : ESP_ERR_TIMEOUT);
}

static mp_obj_t moy_axs_kick(size_t n_args, const mp_obj_t *a) {
    moy_axs_require();
    int n = moy_axs_fb_index(n_args, a);
    int e = moy_axs_kkick(n);
    if (e == ESP_ERR_INVALID_STATE) {
        moy_axs_require_idle();
    }
    moy_axs_check(e, "flush");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_axs_kick_obj, 0, 1, moy_axs_kick);

static mp_obj_t moy_axs_pump(size_t n_args, const mp_obj_t *a) {
    // The CORE-0 FEEDER owns the feed; nothing on the VM core needs to feed a
    // flush anymore. The verb survives only for VERB-SET PARITY with moy_lcd
    // (guition_panel's docstring says the same), so a reader comparing the two
    // modules is not left wondering which half is missing -- it is NOT wiring
    // anything up: guition_panel deliberately never sets `pump_if_pending`, so
    // DeviceCanvas's probe finds nothing and no caller in the tree reaches
    // here. Droppable the day that parity stops being worth a stub.
    (void)n_args; (void)a;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_axs_pump_obj, 0, 1, moy_axs_pump);

static mp_obj_t moy_axs_drain(void) {
    if (!s_dev_up) {
        return mp_const_true;
    }
    bool ok = moy_flush_drain();
    return ok ? mp_const_true : mp_const_false;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_drain_obj, moy_axs_drain);

static mp_obj_t moy_axs_pending(void) {
    return moy_flush.frame_busy ? mp_const_true : mp_const_false;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_pending_obj, moy_axs_pending);

static mp_obj_t moy_axs_show(size_t n_args, const mp_obj_t *a) {
    moy_axs_require();
    int n = moy_axs_fb_index(n_args, a);
    int e = moy_axs_kship(n);
    if (e == ESP_ERR_INVALID_STATE) {
        moy_axs_require_idle();
    }
    if (e == ESP_ERR_TIMEOUT) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_axs: flush timed out"));
    }
    moy_axs_check(e, "flush");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_axs_show_obj, 0, 1, moy_axs_show);

// backlight(x) -- the kernel's body (moy_axs_kbacklight): True, False or a
// level (moy_light.h). backlight() -> moy_axs_klight().
static mp_obj_t moy_axs_backlight(size_t n_args, const mp_obj_t *a) {
    if (n_args == 0) {
        return MP_OBJ_NEW_SMALL_INT(moy_axs_klight());
    }
    moy_axs_kbacklight(moy_light_arg(a[0]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_axs_backlight_obj, 0, 1, moy_axs_backlight);

// set_madctl(v) -- the bring-up escape hatch. NOTE the AXS15231B is not
// expected to honor MV (ESPHome models it as unable to swap axes); this exists
// to probe MX/MY on real glass without a rebuild.
static mp_obj_t moy_axs_set_madctl(mp_obj_t v_in) {
    moy_axs_require();
    uint8_t v = (uint8_t)mp_obj_get_int(v_in);
    moy_flush_drain();         // never race a command into a live write
    moy_axs_require_idle();
    moy_axs_cmd(CMD_MADCTL, &v, 1);
    s_madctl = v;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_axs_set_madctl_obj, moy_axs_set_madctl);

static mp_obj_t moy_axs_madctl(void) {
    return MP_OBJ_NEW_SMALL_INT(s_madctl);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_madctl_obj, moy_axs_madctl);

// arm_fold(buf, vw, vh, ox, oy, scale=1) -- register THIS frame's game
// composite as the flush's job. The buffer must stay alive and unwritten until
// the next fold_fence()/drain -- which is exactly the scratch snapshot
// DeviceCanvas.blit_game hands over. Geometry the synthesis cannot express is
// REFUSED here (moy_fold_arm), and guition_panel composites it instead.
static mp_obj_t moy_axs_arm_fold(size_t n_args, const mp_obj_t *a) {
    moy_axs_require();
    mp_buffer_info_t buf;
    mp_get_buffer_raise(a[0], &buf, MP_BUFFER_READ);
    if (!moy_fold_arm((const uint8_t *)buf.buf, buf.len,
                      mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                      mp_obj_get_int(a[3]), mp_obj_get_int(a[4]),
                      (n_args > 5) ? mp_obj_get_int(a[5]) : 1,
                      MOY_AXS_W, MOY_AXS_H)) {
        mp_raise_ValueError(MP_ERROR_TEXT("fold geometry"));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_axs_arm_fold_obj, 5, 6, moy_axs_arm_fold);

// fold_fence() -- block until no in-flight flush still reads the fold source
// (called by blit_game before it overwrites the scratch). A two-compare no-op
// on the ordinary cadence, a drain only when frames outrun the flush.
static mp_obj_t moy_axs_fold_fence(void) {
    moy_fold_fence();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_fold_fence_obj, moy_axs_fold_fence);

// arm_fold_snap(live, live_off, scratch, vw, vh, sx, sstride, ox, oy, scale)
// -> True when the snapshot is a DMA in flight (fence with fold_snap_fence()
// before `live` is written again -- DeviceCanvas.sync_back does), False when
// it landed here as a memcpy. The rectangle is vw x vh at column sx of the
// rows starting live_off bytes into `live`, sstride pixels wide; the copy is
// that whole row range into `scratch`, which becomes the fold's source.
// Geometry the synthesis cannot express is REFUSED (ValueError) with nothing
// copied or latched, and blit_game composites itself. moy_fold.h has the why.
static mp_obj_t moy_axs_arm_fold_snap(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    moy_axs_require();
    mp_buffer_info_t live, scratch;
    mp_get_buffer_raise(a[0], &live, MP_BUFFER_READ);
    mp_int_t live_off = mp_obj_get_int(a[1]);
    mp_get_buffer_raise(a[2], &scratch, MP_BUFFER_WRITE);
    bool async_copy = false;
    if (live_off < 0
            || !moy_fold_arm_snap((const uint8_t *)live.buf, live.len,
                                  (size_t)live_off, (uint8_t *)scratch.buf,
                                  scratch.len,
                                  mp_obj_get_int(a[3]), mp_obj_get_int(a[4]),
                                  mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
                                  mp_obj_get_int(a[7]), mp_obj_get_int(a[8]),
                                  mp_obj_get_int(a[9]), MOY_AXS_W, MOY_AXS_H,
                                  &async_copy)) {
        mp_raise_ValueError(MP_ERROR_TEXT("fold geometry"));
    }
    return async_copy ? mp_const_true : mp_const_false;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_axs_arm_fold_snap_obj, 10, 10,
                                           moy_axs_arm_fold_snap);

// arm_fold_frame(frame, fmt, lut, scratch, gw, gh, sx, sy, vw, vh, ox, oy,
//                scale, rects, canvas) -> where the frame's copy starts in
// `scratch`. A compiled cart's frame, straight from its own memory: `fmt` 1
// is blit565's little-endian RGB565, 2 is blit's index bytes with `lut` their
// 256 colours in wire order (None for 1). The whole gw x gh frame is
// snapshotted into `scratch` and the vw x vh rectangle at (sx, sy) of it is
// armed, so the flush resolves the frame band by band and no canvas ever
// holds it. `rects` (an int16 array of x, y, w, h quads, or None) are opaque
// rects the console drew on `canvas`, the game canvas, over the frame: their
// pixels are copied now and shown in place of the frame's. Anything the
// synthesis cannot take is REFUSED (ValueError) with nothing copied or
// latched. The caller has fenced (fold_fence), and fences the snapshot
// (fold_snap_fence) before the cart's next hook; moy_fold.h has the why.
static mp_obj_t moy_axs_arm_fold_frame(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    moy_axs_require();
    mp_buffer_info_t frame, scratch;
    mp_get_buffer_raise(a[0], &frame, MP_BUFFER_READ);
    const uint16_t *lut = NULL;
    if (a[2] != mp_const_none) {
        mp_buffer_info_t lb;
        mp_get_buffer_raise(a[2], &lb, MP_BUFFER_READ);
        if (lb.len < MOY_FOLD_LUT_BYTES) {
            mp_raise_ValueError(MP_ERROR_TEXT("fold palette"));
        }
        lut = (const uint16_t *)lb.buf;
    }
    mp_get_buffer_raise(a[3], &scratch, MP_BUFFER_WRITE);
    const int16_t *rects = NULL;
    int nrects = 0;
    mp_buffer_info_t canvas = { 0 };
    if (a[13] != mp_const_none) {
        mp_buffer_info_t rb;
        mp_get_buffer_raise(a[13], &rb, MP_BUFFER_READ);
        rects = (const int16_t *)rb.buf;
        nrects = (int)(rb.len / (4 * sizeof(int16_t)));
        mp_get_buffer_raise(a[14], &canvas, MP_BUFFER_READ);
    }
    size_t kept = 0;
    bool async_copy = false;
    if (!moy_fold_arm_frame((const uint8_t *)frame.buf, frame.len,
                            mp_obj_get_int(a[1]), lut,
                            (uint8_t *)scratch.buf, scratch.len,
                            mp_obj_get_int(a[4]), mp_obj_get_int(a[5]),
                            mp_obj_get_int(a[6]), mp_obj_get_int(a[7]),
                            mp_obj_get_int(a[8]), mp_obj_get_int(a[9]),
                            mp_obj_get_int(a[10]), mp_obj_get_int(a[11]),
                            mp_obj_get_int(a[12]), MOY_AXS_W, MOY_AXS_H,
                            rects, nrects, (const uint8_t *)canvas.buf,
                            canvas.len, &kept, &async_copy)) {
        mp_raise_ValueError(MP_ERROR_TEXT("fold geometry"));
    }
    return MP_OBJ_NEW_SMALL_INT((mp_int_t)kept);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_axs_arm_fold_frame_obj, 15, 15,
                                           moy_axs_arm_fold_frame);

// frame_arms() -> a compiled cart's frames armed since boot: the frame fold's
// liveness meter, climbing with fold_stats()[0] while such a cart plays.
static mp_obj_t moy_axs_frame_arms(void) {
    return mp_obj_new_int_from_uint(moy_fold.frame_arms);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_frame_arms_obj, moy_axs_frame_arms);

// fold_snap_fence() -- block until the snapshot in flight has finished reading
// the live canvas: the fence the sys canvas takes before the cart's next
// write. One compare when nothing is in flight, which is every frame once the
// copy has landed -- and it lands before the loop head is over.
static mp_obj_t moy_axs_fold_snap_fence(void) {
    moy_fold_snap_fence();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_fold_snap_fence_obj, moy_axs_fold_snap_fence);

// snap_stats() -> (snaps, snaps_sync, timeouts, wait_us, fence_waits,
// fence_wait_us): DMA snapshots, memcpy snapshots (the engine declined:
// alignment, size, a refusal), copies that never landed (the engine is then
// retired for the session), what the last VM-side snap fence waited, and the
// fold fences since boot that found the last flush's feed still reading the
// snapshot, with what they waited in all. The PUMP line prints them as
// snap=a/b snapto= snapwait= fencewait=n/ms; `snaps` climbing 1:1 with fold=
// is the proof.
static mp_obj_t moy_axs_snap_stats(void) {
    mp_obj_t t[6] = {
        mp_obj_new_int_from_uint(moy_fold.snaps),
        mp_obj_new_int_from_uint(moy_fold.snaps_sync),
        mp_obj_new_int_from_uint(moy_fold.snap_timeouts),
        mp_obj_new_int_from_uint(moy_fold.snap_wait_us),
        mp_obj_new_int_from_uint(moy_fold.fence_waits),
        mp_obj_new_int_from_uint(moy_fold.fence_wait_us),
    };
    return mp_obj_new_tuple(6, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_snap_stats_obj, moy_axs_snap_stats);

// disarm_fold(back_fb) -- an overlay is about to paint the root: perform the
// SKIPPED composite (the bezels + the game rect at scale) into framebuffer
// `back_fb` so the overlay lands on a current picture, and clear the arm. The
// frame then flushes through the ordinary rotate path.
static mp_obj_t moy_axs_disarm_fold(mp_obj_t back_in) {
    int n = mp_obj_get_int(back_in);
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    if (!moy_fold_disarm()) {
        return mp_const_false;
    }
    moy_fold_composite(s_fbs[n], MOY_AXS_W, MOY_AXS_H);
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_axs_disarm_fold_obj, moy_axs_disarm_fold);

// fold_stats() -> (frames_folded, armed, inflight, windowed) -- the proof:
// `windowed` climbing 1:1 with `frames_folded` = play frames shipping the
// game rect alone (the first of a run stays full to lay the bezels), as
// moy_lcd's does.
static mp_obj_t moy_axs_fold_stats(void) {
    mp_obj_t t[4] = {
        mp_obj_new_int_from_uint(moy_fold.frames),
        moy_fold.armed ? mp_const_true : mp_const_false,
        moy_fold.inflight ? mp_const_true : mp_const_false,
        mp_obj_new_int_from_uint(s_fold_win_frames),
    };
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_fold_stats_obj, moy_axs_fold_stats);

// fold_test() -- the eyes-free pixel proof: with a fold ARMED and the current
// back fb holding the REFERENCE composite (the ordinary bezels+game blit,
// performed by the caller in Python), synthesize every band BOTH ways --
// fold_band from the game buffer, rotate_band from the reference fb -- and
// count mismatching bytes. 0 = the fold is pixel-identical to the path it
// replaces, proven on-device with no glass needed. Consumes nothing.
static mp_obj_t moy_axs_fold_test(mp_obj_t back_in) {
    moy_axs_require();
    if (!moy_fold.armed) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("no fold armed"));
    }
    int n = mp_obj_get_int(back_in);
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    moy_flush_drain();         // the bounce slots are our scratch here
    moy_axs_require_idle();
    const uint8_t *keep_src = moy_flush.bnc_src;
    moy_flush.bnc_src = s_fbs[n];
    uint32_t bad = 0;
    const bool ringed = moy_fold.ringed;    // the composite has no pad's outlines
    moy_fold.ringed = false;
    // Pass 1: FULL window -- fold synthesis vs the rotate of the reference
    // composite the caller painted into fb n. Pass 2: the GAME window --
    // both paths again, over the sub-rect a steady play frame ships.
    for (int pass = 0; pass < 2; pass++) {
        if (pass == 0) {
            moy_axs_set_full_window();
        } else {
            const moy_fold_rot_t geom = { MOY_AXS_PANEL_W, MOY_AXS_PANEL_H, s_rot, 0, 0, 0 };
            int r[4];
            moy_fold_window_rect(&geom, MOY_AXS_WINDOW_STEP, r);
            if (!moy_axs_game_window(r)) {
                break;
            }
            moy_axs_set_window(r);
        }
        for (int k = 0; k < s_win_bands; k++) {
            int y = k * MOY_AXS_BAND_ROWS;
            int rows = (y + MOY_AXS_BAND_ROWS <= s_win_h)
                       ? MOY_AXS_BAND_ROWS : (s_win_h - y);
            moy_axs_fold_band(moy_flush.bounce[0], k, rows);
            moy_axs_rotate_band(moy_flush.bounce[1], moy_flush.bnc_src, k, rows);
            const uint8_t *p0 = moy_flush.bounce[0];
            const uint8_t *p1 = moy_flush.bounce[1];
            for (size_t i = 0; i < (size_t)rows * (size_t)s_win_w * 2; i++) {
                if (p0[i] != p1[i]) {
                    bad++;
                }
            }
        }
    }
    moy_fold.ringed = ringed;
    moy_axs_set_full_window();
    moy_flush.bnc_src = keep_src;
    return mp_obj_new_int_from_uint(bad);
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_axs_fold_test_obj, moy_axs_fold_test);

// set_rot(0|1) -- which 90-degree direction the band rotation ships (the
// live-glass calibration knob; the default is the owner-confirmed one).
static mp_obj_t moy_axs_set_rot(mp_obj_t v_in) {
    mp_int_t v = mp_obj_get_int(v_in);
    if ((v != 0 && v != 1) || !MOY_AXS_TURNED) {
        mp_raise_ValueError(MP_ERROR_TEXT("rot 0|1, on a turned console"));
    }
    moy_flush_drain();         // never flip mid-frame
    moy_axs_require_idle();
    s_rot = (int)v;
    moy_fold_glass_lost(&s_glass);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_axs_set_rot_obj, moy_axs_set_rot);

static mp_obj_t moy_axs_rot(void) {
    return MP_OBJ_NEW_SMALL_INT(s_rot);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_rot_obj, moy_axs_rot);

// cmd(c, data=b"") -- raw command escape hatch for bring-up probing (e.g.
// INVON 0x21 if the colors come up inverted). Drains first.
static mp_obj_t moy_axs_cmd_py(size_t n_args, const mp_obj_t *a) {
    moy_axs_require();
    moy_flush_drain();
    moy_axs_require_idle();
    uint8_t c = (uint8_t)mp_obj_get_int(a[0]);
    mp_buffer_info_t buf = { 0 };
    if (n_args > 1) {
        mp_get_buffer_raise(a[1], &buf, MP_BUFFER_READ);
    }
    moy_axs_cmd(c, buf.len ? (const uint8_t *)buf.buf : NULL, buf.len);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_axs_cmd_obj, 1, 2, moy_axs_cmd_py);

// bars(fb=0) -- stage-1 test pattern in C: 8 vertical bars over the top 3/4,
// white/black checker below (where byte-order and stride mistakes show).
// Written high byte first, the wire order (BYTE_SWAP).
static mp_obj_t moy_axs_bars(size_t n_args, const mp_obj_t *a) {
    if (s_nfbs == 0) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_axs not initialized"));
    }
    mp_int_t n = (n_args > 0) ? mp_obj_get_int(a[0]) : 0;
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    static const uint16_t BARS[8] = {
        0xFFFF, 0xFFE0, 0x07FF, 0x07E0, 0xF81F, 0xF800, 0x001F, 0x0000,
    };
    uint8_t *fb = s_fbs[n];
    const int split = MOY_AXS_H * 3 / 4;
    for (int y = 0; y < MOY_AXS_H; y++) {
        uint8_t *row = fb + (size_t)y * MOY_AXS_W * 2;
        for (int x = 0; x < MOY_AXS_W; x++) {
            uint16_t c;
            if (y < split) {
                c = BARS[(x * 8) / MOY_AXS_W];
            } else {
                c = (((x >> 4) + (y >> 4)) & 1) ? 0xFFFF : 0x0000;
            }
            row[x * 2] = (uint8_t)(c >> 8);
            row[x * 2 + 1] = (uint8_t)(c & 0xFF);
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_axs_bars_obj, 0, 1, moy_axs_bars);

// stats() -> (flushes, last_flush_us) and pump_stats() -> (pump, idle, gaps,
// feed, bands, blocked, timeouts, errs, stopfails). Both tuples are the shared
// engine's (moy_flush.h documents every field, and both boards export them
// verbatim); the shared BandedCompositor.bounce_stats() hands all nine up
// -- on THIS board to the dev channel's `state` snapshot, not to a PUMP diag
// line, because board.toml denies device_diag. `bands` is the FULL-frame count
// on purpose -- a play frame ships fewer (THE GAME WINDOW), and fold_stats() is
// where that shows, reached from Python as GuitionCompositor.fold_count.
static mp_obj_t moy_axs_stats(void) {
    return moy_flush_stats_tuple();
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_stats_obj, moy_axs_stats);

static mp_obj_t moy_axs_pump_stats(void) {
    return moy_flush_pump_stats_tuple(MOY_AXS_BANDS);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_axs_pump_stats_obj, moy_axs_pump_stats);

// fault(kind) -- arm ONE of THE FAILURE PATHS for the next flush (the FAULT_*
// constants; 0 disarms). What lets the on-glass suite prove a failed frame is
// recovered from, on a path no natural run has ever taken.
static mp_obj_t moy_axs_fault(mp_obj_t kind_in) {
    mp_int_t kind = mp_obj_get_int(kind_in);
    if (kind < 0 || kind > MOY_AXS_FAULT_LATE) {
        mp_raise_ValueError(MP_ERROR_TEXT("fault kind"));
    }
    s_fault = (int)kind;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_axs_fault_obj, moy_axs_fault);

// WIDTH and HEIGHT, the console's size this start (MOY_AXS_W/H), and
// WINDOW_STEP: a constant they cannot be on a board whose screen turns. A delegation, not a
// module __getattr__: a probe for an attribute the module lacks
// (mp_load_method_maybe) must find nothing, not raise.
void moy_axs_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest);
void moy_axs_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    (void)self_in;
    if (dest[0] != MP_OBJ_NULL) {
        return;
    }
    if (attr == MP_QSTR_WIDTH) {
        dest[0] = MP_OBJ_NEW_SMALL_INT(MOY_AXS_W);
    } else if (attr == MP_QSTR_HEIGHT) {
        dest[0] = MP_OBJ_NEW_SMALL_INT(MOY_AXS_H);
    } else if (attr == MP_QSTR_WINDOW_STEP) {
        dest[0] = MP_OBJ_NEW_SMALL_INT(MOY_AXS_TURNED ? 1 : MOY_AXS_WINDOW_STEP);
    }
}

static const mp_rom_map_elem_t moy_axs_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__),   MP_ROM_QSTR(MP_QSTR_moy_axs) },
    { MP_ROM_QSTR(MP_QSTR_init),       MP_ROM_PTR(&moy_axs_init_obj) },
    { MP_ROM_QSTR(MP_QSTR_deinit),     MP_ROM_PTR(&moy_axs_deinit_obj) },
    { MP_ROM_QSTR(MP_QSTR_fb),         MP_ROM_PTR(&moy_axs_fb_obj) },
    { MP_ROM_QSTR(MP_QSTR_nfbs),       MP_ROM_PTR(&moy_axs_nfbs_obj) },
    { MP_ROM_QSTR(MP_QSTR_show),       MP_ROM_PTR(&moy_axs_show_obj) },
    { MP_ROM_QSTR(MP_QSTR_kick),       MP_ROM_PTR(&moy_axs_kick_obj) },
    { MP_ROM_QSTR(MP_QSTR_pump),       MP_ROM_PTR(&moy_axs_pump_obj) },
    { MP_ROM_QSTR(MP_QSTR_drain),      MP_ROM_PTR(&moy_axs_drain_obj) },
    { MP_ROM_QSTR(MP_QSTR_pending),    MP_ROM_PTR(&moy_axs_pending_obj) },
    { MP_ROM_QSTR(MP_QSTR_backlight),  MP_ROM_PTR(&moy_axs_backlight_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_madctl), MP_ROM_PTR(&moy_axs_set_madctl_obj) },
    { MP_ROM_QSTR(MP_QSTR_madctl),     MP_ROM_PTR(&moy_axs_madctl_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_rot),    MP_ROM_PTR(&moy_axs_set_rot_obj) },
    { MP_ROM_QSTR(MP_QSTR_rot),        MP_ROM_PTR(&moy_axs_rot_obj) },
    { MP_ROM_QSTR(MP_QSTR_arm_fold),   MP_ROM_PTR(&moy_axs_arm_fold_obj) },
    { MP_ROM_QSTR(MP_QSTR_fold_fence), MP_ROM_PTR(&moy_axs_fold_fence_obj) },
    { MP_ROM_QSTR(MP_QSTR_disarm_fold), MP_ROM_PTR(&moy_axs_disarm_fold_obj) },
    { MP_ROM_QSTR(MP_QSTR_fold_stats), MP_ROM_PTR(&moy_axs_fold_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_fold_test),  MP_ROM_PTR(&moy_axs_fold_test_obj) },
    { MP_ROM_QSTR(MP_QSTR_arm_fold_snap), MP_ROM_PTR(&moy_axs_arm_fold_snap_obj) },
    { MP_ROM_QSTR(MP_QSTR_arm_fold_frame), MP_ROM_PTR(&moy_axs_arm_fold_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame_arms), MP_ROM_PTR(&moy_axs_frame_arms_obj) },
    { MP_ROM_QSTR(MP_QSTR_fold_snap_fence), MP_ROM_PTR(&moy_axs_fold_snap_fence_obj) },
    { MP_ROM_QSTR(MP_QSTR_snap_stats), MP_ROM_PTR(&moy_axs_snap_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_cmd),        MP_ROM_PTR(&moy_axs_cmd_obj) },
    { MP_ROM_QSTR(MP_QSTR_bars),       MP_ROM_PTR(&moy_axs_bars_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats),      MP_ROM_PTR(&moy_axs_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_pump_stats), MP_ROM_PTR(&moy_axs_pump_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_fault),      MP_ROM_PTR(&moy_axs_fault_obj) },
    { MP_ROM_QSTR(MP_QSTR_FAULT_DROP), MP_ROM_INT(MOY_AXS_FAULT_DROP) },
    { MP_ROM_QSTR(MP_QSTR_FAULT_QERR), MP_ROM_INT(MOY_AXS_FAULT_QERR) },
    { MP_ROM_QSTR(MP_QSTR_FAULT_HDR),  MP_ROM_INT(MOY_AXS_FAULT_HDR) },
    { MP_ROM_QSTR(MP_QSTR_FAULT_LATE), MP_ROM_INT(MOY_AXS_FAULT_LATE) },
    { MP_ROM_QSTR(MP_QSTR_BAND_ROWS),  MP_ROM_INT(MOY_AXS_BAND_ROWS) },
    { MP_ROM_QSTR(MP_QSTR_BOUNCE_SLOTS), MP_ROM_INT(MOY_AXS_BOUNCE_SLOTS) },
    // The framebuffer stores RGB565 high byte first (wire order): the shared
    // palette on this board is PAL565_SW, same as the T-Deck.
    { MP_ROM_QSTR(MP_QSTR_BYTE_SWAP),  MP_ROM_TRUE },
};
static MP_DEFINE_CONST_DICT(moy_axs_module_globals, moy_axs_module_globals_table);

const mp_obj_module_t moy_axs_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_axs_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_axs, moy_axs_module);
MP_REGISTER_MODULE_DELEGATION(moy_axs_module, moy_axs_attr);
