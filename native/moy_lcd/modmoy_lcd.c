// moy_lcd: the SPI panel backend of the S3 handhelds that PUSH 320x240 frames
// down SPI2 -- the T-Deck's ST7789 and the CoreS3's ILI9342C -- one body, its
// board facts the board's profile (native/moy_kernel/moy_board.h), read at
// the bring-up, and its mpconfigboard.h:
//
//   spi2 {sck, mosi, miso, tft_cs}        the bus and the panel's select
//   spi2 tft_dc                           the panel's D/C; a board without it
//                                         wires D/C to the MISO pad (the
//                                         CoreS3, see D/C ON MISO below:
//                                         MOY_HAS_SPI2_TFT_DC compiles it)
//   spi2 {sd_cs, radio_cs}                the bus's other selects, parked high
//   power poweron                         a rail raised before the bus
//   backlight bl                          a pulse-stepped light on a GPIO
//                                         (the T-Deck's, see the light below)
//   [profile.panel] pclk_hz               the write clock
//   MOY_LCD_PANEL_ILI9342                 the ILI9342C's vendor block and
//                                         its landscape-native MADCTL, where
//                                         the ST7789's are the default
//   MOY_LCD_BOARD_HOOKS                   the board's own C brings the rails
//                                         up and drives the light:
//                                         moy_lcd_board_up / _light below
//
// The panel's size is the part's (both are 320x240): it sizes the band, whose
// one-DMA-transaction bound is a compile-time assert below.
//
// The T-Deck's notes, which hold for both:
//
// This is the T-Deck's answer to the P4's moy_dsi. The P4 scans a PSRAM
// framebuffer continuously (DPI, no flush); the T-Deck has to PUSH 320x240
// RGB565 down SPI2 every frame, so this module owns:
//
//   * the SPI2 bus (shared with the SD card -- see SD BUS SHARING below),
//   * the esp_lcd panel IO + ST7789 panel handle,
//   * the vendor init sequence IDF's own driver does not send (see INIT below),
//   * N PSRAM framebuffers Python draws into (fb(i)), and
//   * a banded flush that DMAs only from INTERNAL SRAM (see FLUSH below).
//
// INIT -- why IDF's ST7789 driver is not enough.
//   esp_lcd_panel_init() for ST7789 sends exactly SLPOUT / MADCTL / COLMOD, and
//   esp_lcd_new_panel_st7789() has no init_cmds/vendor_config hook to extend it.
//   Porch, gate/VCOM/power control, the two 14-byte gamma curves, INVON and
//   DISPON therefore go out here as our own esp_lcd_panel_io_tx_param() calls
//   after esp_lcd_panel_init(), from moy_lcd_panel.h (the panels' facts,
//   which the installer's screen takes too). The register VALUES are the ones
//   already proven on this exact glass -- transcribed from lvgl_micropython's
//   api_drivers/.../st7789/_st7789_init.py (MIT, (c) 2024-2025 Kevin G.
//   Schlosser); see THIRD_PARTY.md. Its `import lvgl` was only for orientation
//   constants, which are resolved here into one MADCTL byte (see ROTATION).
//
// ROTATION -- the T-Deck panel is portrait-native 240x320 and the console is
//   landscape 320x240. The fork reached that with LVGL rotation 270 over
//   _ORIENTATION_TABLE = (0, 160, 192, 96): index 3 = 0x60 = MV|MX, plus the
//   BGR bit 0x08 -> MADCTL 0x68. Here that is swap_xy(true) + mirror(x=true,
//   y=false) + rgb_ele_order BGR, which produces the same byte. set_madctl()
//   exists so a wrong-way-up panel can be corrected over serial without a
//   rebuild -- this driver has never been on glass, and that is the one thing a
//   compile cannot check.
//
// FLUSH -- the panel DMA only ever reads INTERNAL SRAM. Bands of BAND_ROWS rows
//   are memcpy'd PSRAM -> one of two internal DMA bounce buffers and queued.
//   That is the #66 SRAM-bounce design and it is here from the start for two
//   reasons: heavy PSRAM traffic during a PSRAM-sourced transfer starves the SPI
//   FIFO and clocks out garbage rows (the 2026-07-03 band artifacts), and a
//   PSRAM-direct transfer would additionally need the esp-idf spi_master patch.
//
//   THE ENGINE IS SHARED: native/moy_flush (staged via board.toml) owns the
//   frame state machine, the core-0 feeder, the bounce slots and their pacing,
//   and the meters -- one body with the Guition's moy_axs since 2026-08-21,
//   because when this board's flush moved onto that board's feeder design the
//   concurrency half became a verbatim copy. READ moy_flush.h FIRST: the
//   handoff protocol, the reset-order invariant and the feeder's placement all
//   live there. What stays in this file is the ST7789/esp_lcd TRANSPORT --
//   which is exactly what Phase C said could not share -- as the engine's three
//   hooks (moy_lcd_frame_begin / _queue_band / _frame_end) plus this board's
//   own SD guard.
//
//   THE GAME FOLD IS SHARED TOO: native/moy_flush/moy_fold. A small-canvas cart
//   frame skips the root composite entirely -- the canvas hands over a snapshot
//   of the game rectangle and queue_band SYNTHESIZES each band from it (black
//   outside the viewport, the game rows at integer scale inside) instead of
//   copying root bands the composite would first have had to write. No moy_gfx
//   kernel and no bounce slot are involved on the Python side: the gather is C
//   in moy_fold, running on the FEEDER. Read moy_fold.h for the one-shot latch
//   and the fence -- both are cross-core, and neither is negotiable.
//
//   Only the FIRST band carries a command (RAMWR); bands 2..N are sent with
//   lcd_cmd = -1, i.e. no command phase at all. This is what "a full-screen
//   flush must be a single tx_color" is really about: re-issuing a command
//   mid-stream is what glitches rows at the command->data boundary, and esp_lcd
//   blocks on a drained queue before any command. The window is armed once with
//   CASET/RASET, so the continuation bands just keep streaming into GRAM.
//
//   Completion is tracked by the on_color_trans_done ISR counter, so a bounce
//   slot is never refilled while its DMA is in flight -- the flush does not rely
//   on spi_device_acquire_bus() happening to serialize the bands, which is
//   exactly what the #66 no-acquire patch removes when it is applied.
//
// OVERLAP (#66/#43) -- the flush is SPLIT, and that split is the whole point.
//   320x240x2 = 153,600 B is ~17 ms on this bus. Paid synchronously it caps the
//   loop near 58 fps before a single pixel is drawn, which is exactly what the
//   first mainline console measured (flush=16.8..20.2 vs the fork's 2.1). The
//   fork does not pay it in the frame: it queues the first bands and RETURNS,
//   then feeds the rest while the CPU renders the NEXT frame into the other
//   ping-pong buffer, so a frame costs max(render, transfer) instead of their
//   sum. The same three verbs are here now:
//
//     kick(n)   prepare the frame's bookkeeping and hand it to the shared
//               engine's CORE-0 FEEDER, which owns the whole flush: window
//               arm, band copy+queue, tail wait. Returns in us.
//     pump()    a kept no-op since the feeder (2026-08-21) -- the band feed no
//               longer needs the VM core at all. The verb survives for
//               verb-set parity with moy_axs; nothing in the tree calls it.
//     drain()   wait the feeder's frame out (GIL released); the fence verb.
//               Called at the top of the next flush (where most of it has
//               already happened behind the render) and before any SD op --
//               the card shares this SPI host.
//
//   WHO FEEDS THE BANDS: THE CORE-0 FEEDER, which is moy_flush's (ported from
//   moy_axs 2026-08-21, where it shipped 2026-08-19; shared as one body the
//   day after). Until then the feed ran on the VM core -- a 2 ms machine.Timer
//   through mp_sched plus pokes from the big native draw verbs -- which billed
//   the band memcpys to every frame AND set a floor on band size: a band had
//   to transfer LONGER than the 2 ms timer period or the SPI starved between
//   fires (48 rows = 3.07 ms; 32-row bands measured 53.9 -> 51.8 fps on Brick
//   Siege under the timer, 2026-08-21). The feeder retires both; the VM core
//   neither copies bands nor fields per-band interrupts, and the band-size
//   floor is gone (there is no timer to outlast). A dead feeder cannot degrade
//   quietly: init() FAILS if moy_flush_start() does -- there is no feederless
//   flush path.
//
//   show(n) remains kick+drain in one blocking call, because the bring-up smokes
//   want one number and no ping-pong reasoning.
//
// THREADING -- what esp_lcd does and does not promise (learned porting the
//   feeder, 2026-08-21):
//   * esp_lcd's SPI panel-io is NOT thread-safe per io handle: tx_param and
//     tx_color share one transaction pool and a plain num_trans_inflight
//     counter with no lock, so every io call must come from ONE task at a
//     time. The rule here: while a frame is in flight the FEEDER owns the io
//     handle exclusively; every VM-side caller (set_madctl, deinit, init's
//     soft-reset, the SD sync fence) drains first. kick() itself never
//     touches the io.
//   * tx_param recycles ALL queued color transactions before its polling
//     command (spi_device_get_trans_result x num_trans_inflight, in the
//     driver). Two things rest on that: the engine restarts the band counters
//     AFTER frame_begin (moy_flush.h's RESET-ORDER INVARIANT), so a timed-out
//     frame's stale bands have all completed -- and their completion ISRs run
//     -- before moy_flush.done restarts at 0; and num_trans_inflight cannot
//     creep across frames, because every frame's arm recycles the previous
//     frame's bands. THIS BOARD IS WHY THAT INVARIANT IS WORDED THE WAY IT IS.
//   * the done-ISR may (and must) yield itself: esp_lcd's spi post_cb IGNORES
//     the on_color_trans_done bool return, so vTaskNotifyGiveFromISR +
//     portYIELD_FROM_ISR happen inside the callback or a woken feeder waits
//     out the rest of the FreeRTOS tick (10 ms at this build's HZ=100). That
//     is moy_flush_band_done_from_isr(), static inline for the placement.
//
// SD BUS SHARING -- this module runs spi_bus_initialize() ONCE and never tears
//   it down. The SD card attaches to the ALREADY-INITIALIZED host through
//   native/moy_sd (sdspi_host_init_device, no bus re-init). Nothing may touch
//   SD before init() has run, no SD device may be torn down between ops, and no
//   panel flush may overlap an SD session -- see .claude/rules/boards.md,
//   every line of which was learned by hanging a board.

#include "moy_platform.h"

#include <string.h>

#include "py/runtime.h"
#include "py/objarray.h"
#include "py/objtuple.h"
#include "py/mphal.h"

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_heap_caps.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_vendor.h"   // pulls in esp_lcd_panel_st7789.h
#include "esp_rom_sys.h"
#include "esp_attr.h"
#ifndef MOY_HAS_SPI2_TFT_DC
#include "esp_rom_gpio.h"
#include "soc/gpio_sig_map.h"
#include "soc/spi_periph.h"
#endif
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

// The SHARED banded-flush engine (native/moy_flush, staged per board.toml).
// It brings the FreeRTOS headers, the traceISR_EXIT_TO_SCHEDULER guard the
// yield needs, and the state this file's verbs report on.
#include "moy_flush.h"
#include "moy_vol.h"      // the store's bus gate, which this panel's rule is
#include "moy_fold.h"     // the GAME FOLD: the latch, the fence, the gather
#include "moy_light.h"
#include "moy_lcd.h"
#include "moy_lcd_panel.h" // the two panels' facts: the command bytes, the init blocks
#include "moy_kmem.h"     // the frame buffers; moy_platform.h, the clock
#include "moy_board.h"    // the board's pins and write clock, read at the bring-up

// ---- board facts: the spi2 row (header)
#define MOY_LCD_FB_BYTES     (MOY_LCD_W * MOY_LCD_H * 2)
#define MOY_LCD_ROW_BYTES    (MOY_LCD_W * 2)

#define MOY_LCD_SPI_HOST     SPI2_HOST   // == 1, the host moy_sd attaches to
#ifndef MOY_HAS_SPI2_TFT_DC
// D/C ON MISO (the CoreS3): the panel is write-only and its D/C line is the
// bus's MISO pad. The pad is the panel's D/C (a GPIO output) while a frame or
// a command is on the wire and the card's MISO (the SPI input) while a card
// session is open, which the SD guard serializes against frames: the turn is
// moy_lcd_dc_pad below, M5GFX's Panel_M5StackCoreS3::cs_control in the vendor's
// tree.
#define MOY_LCD_DC_IS_MISO   1
#endif

#ifdef MOY_LCD_BOARD_HOOKS
// The board's half of the bring-up, in its own tree: the rails and the panel's
// reset before the bus exists (light off), and the light at a moy_light level,
// answering the hardware step it set (0 off).
esp_err_t moy_lcd_board_up(void);
int moy_lcd_board_light(int level);
#endif

// THE RAIL (`power poweron`): when the bring-up raised it, 0 where the board
// names none. What rides it -- the card on this bus, the T-Deck keyboard's
// C3 -- answers only once it has settled: a card asked straight after the
// panel's bring-up answered card_init with a timeout (#354).
#define MOY_LCD_RAIL_SETTLE_US 400000
static int64_t s_rail_us;

void moy_lcd_rail_settled(void) {
    if (s_rail_us == 0) {
        return;
    }
    int64_t left = s_rail_us + MOY_LCD_RAIL_SETTLE_US - moy_now_us();
    if (left > 0) {
        vTaskDelay(moy_ticks((uint32_t)((left + 999) / 1000)));
    }
}

// THE CARD'S POWER. The T-Deck's card is on the rail, but the lines into it
// hold it up through their pads while they are driven high (its CS above
// all), so the rail held low alone keeps the card's state for seconds; with
// the rail and every line of the bus low, 50 ms takes it. A card that a crash
// left answering its init but never ready (moy_sd.c, THE STUCK CARD) comes
// back only from that power cycle, which a CPU reset never gives: the card's
// bring-up asks for it (moy_lcd_card_power_cycle) and restarts, and the next
// bring-up gives it before it raises the rail. Kept in RTC memory, which a
// CPU reset leaves; the boot that took the cut asks for none, so a card the
// cut does not bring back costs one restart, never a loop.
#define MOY_LCD_CARD_CUT_MS 250
#define MOY_LCD_CARD_CUT_ASKED 0x5dc4c07u
static RTC_NOINIT_ATTR uint32_t s_card_cut;
static bool s_card_cut_done;

bool moy_lcd_card_power_cycle(void) {
    if (moy_board_pin("power", "poweron") < 0 || s_card_cut_done) {
        return false;
    }
    s_card_cut = MOY_LCD_CARD_CUT_ASKED;
    return true;
}

// The light's driver state (moy_lcd_kbacklight).
static int s_bl_step;               // 0 off, 1..16
static int64_t s_bl_off_us;         // when the pin last went low for off
static portMUX_TYPE s_bl_mux = portMUX_INITIALIZER_UNLOCKED;

// The write clock is the profile's ([profile.panel] pclk_hz). The S3's SPI
// master delivers it through the GPIO matrix (no pin here is IOMUX-native
// FSPI; a write-only bus has no read timing for the matrix's delay to break),
// and nothing clamps it: a panel that cannot take it shows black. The
// CoreS3's ILI9342C is such a panel and names 40 MHz (its README).

// Bands of 32 rows = 20480 B; two slots = 40960 B of internal DMA SRAM.
//
// WAS 48 (30720 B, 61440 B for the pair -- the single largest thing this
// board owned). 48 was a TIMER artifact: under the 2 ms machine.Timer pump a
// band had to transfer LONGER than the timer period or the SPI starved
// between fires (24-row bands measured that on the fork; 32-row bands
// measured 53.9 -> 51.8 fps on Brick Siege under the timer, 2026-08-21, with
// only ~50 us of margin at 2.05 ms/band). The CORE-0 FEEDER retired the
// timer -- it is woken by the done-ISR itself, so there is no period to
// outlast -- and the shrink measured FREE on glass the same night (feeder
// build, Brick Siege, WiFi up: 58.0 fps median at 48 rows, 58.6 at 32,
// against 53.9 under the timer), handing 20480 B of internal SRAM back
// (cart-running main-region free: 19,264 timer/48 -> 14,872 feeder/48 ->
// 35,380 feeder/32 -- the feeder task's 4 KB stack is what the middle
// number pays).
#define MOY_LCD_BAND_ROWS    32
#define MOY_LCD_BAND_BYTES   (MOY_LCD_BAND_ROWS * MOY_LCD_ROW_BYTES)
#define MOY_LCD_BOUNCE_SLOTS 2
#define MOY_LCD_MAX_FBS      3

// A BAND MUST BE ONE DMA CHUNK, and the margin is only 6.7%. esp_lcd caps a
// transfer at MIN(max_transfer_sz, SPI_LL_DMA_MAX_BIT_LEN/8), and the S3's
// SPI_LL_DMA_MAX_BIT_LEN is 1<<18 -- so 32768 B. At 52 rows or more each band
// splits in two, and three things break QUIETLY: esp_lcd sets en_trans_done_cb
// only on the LAST chunk (so moy_flush.done still counts bands, which hides
// it), the first chunk carries SPI_TRANS_CS_KEEP_ACTIVE, and
// num_trans_inflight doubles to 10 == trans_queue_depth, at which point tx_color takes its recycle branch
// and BLOCKS on spi_device_get_trans_result(portMAX_DELAY). The pump would stop
// being non-blocking with nothing to show for it but lost fps. The comment
// above invites tuning this number; the assert is what makes that safe.
_Static_assert(MOY_LCD_BAND_BYTES <= 32768,
               "a band must fit one SPI DMA transaction (S3: 32768 B) or the "
               "pump silently becomes blocking -- see the note above");

static esp_lcd_panel_io_handle_t s_io;
static esp_lcd_panel_handle_t s_panel;
// The framebuffers, each on a 64-byte line of the block it lies in: the GDMA
// copies a layer there only where both ends lie alike (moy_gfx_dma.h).
#define MOY_LCD_FB_LINE 64u
static uint8_t *s_fbs[MOY_LCD_MAX_FBS];
static uint8_t *s_fb_blocks[MOY_LCD_MAX_FBS];
static int s_nfbs;
static bool s_bus_up;
static uint8_t s_madctl;
static int s_dc = -1;               // the panel's D/C pad, from the profile at the bring-up
static int s_bl = -1;               // the light's pin (the backlight row), the same

// --- the in-flight flush (see OVERLAP in the header) -------------------------
// The bookkeeping, the two internal-SRAM bounce slots, the CORE-0 FEEDER and
// the handoff protocol are all `moy_flush`'s -- one body with the Guition's
// moy_axs since 2026-08-21. READ moy_flush.h. What this file supplies is the
// three transport hooks at the bottom of this section and the ops struct that
// names them.
//
// SD SESSION GUARD (hardware-learned 2026-08-21, first flash of the feeder).
// The SD card shares SPI2 with the panel, and the pre-feeder world kept the
// two apart by CONSTRUCTION: SD polling transactions and band queue_trans all
// ran on the one VM thread, so the two drivers' host-level calls could never
// EXECUTE concurrently (their DMAs overlapped in time, which spi_master
// arbitrates fine). The feeder broke that: boot's per-cart splash repaint
// kicks a frame whose bands the feeder queues FROM CORE 0 while the VM sits
// inside an sdspi polling transaction on core 1 -- and that concurrency
// panics the board with a Cache/MMU entry fault within seconds of cart
// loading (both cores' dumps: core 0 in the band memcpy, core 1 in sdspi
// poll_busy). So while an SD session is open (sd_guard(True), set by the
// session brackets in moy_runtime), kick() DRAINS before returning -- the
// frame still ships through the feeder, but the VM waits it out, so panel
// and SD host calls are serialized in time exactly as the moy_sd header
// requires ("the caller never flushes the panel mid-transaction"). The cost
// is a synchronous ~17 ms per paint during SD sessions only (boot progress,
// commits) -- play frames never pay it.
//
// A DEPTH, not a flag: sessions nest (a bracketed op that itself brackets),
// and an inner sd_guard(False) that cleared the bracket would leave the OUTER
// session running unserialized against the feeder -- the panic above, with
// nothing to point at it.
//
// BUS: a program's own task (a compiled or Lua service) reaches the card too,
// through the store's gate, which takes the store's lock before this guard
// (native/moy_store/moy_vol.h, THE STORE'S LOCK). Its card transactions run
// on its task, not the VM's, so a drain after the kick cannot keep them off
// the feeder: every kick takes the store's lock, so no frame starts while
// a task holds the card, and the guard's drain at the session's start waits
// out a frame already in flight. The lock is held across the kick alone,
// never across a drain that lets the GIL go.
static volatile int s_sd_guard;
static moy_mutex_t s_bus_mu = MOY_MUTEX_INIT;   // the count's turn against a kick

// No frame while a task holds the card (BUS). A card op counts itself in
// s_sd_guard under the store's lock and s_bus_mu, then drains: a kick that
// finds the count at 0 under s_bus_mu is a frame that drain waits out, and
// one that does not waits for the op at the store's lock. An op on the
// internal flash holds that lock too, for a whole file, and never this bus:
// a frame does not wait for it.
static void kick_off_bus(const uint8_t *src, int rows) {
    moy_mutex_lock(&s_bus_mu);
    if (s_sd_guard == 0) {
        moy_flush_kick(src, rows);
        moy_mutex_unlock(&s_bus_mu);
        return;
    }
    moy_mutex_unlock(&s_bus_mu);
    moy_store_lock();
    moy_flush_kick(src, rows);
    moy_store_unlock();
}

static void moy_lcd_sd_gate(int on);
// THE GAME WINDOW (at moy_lcd_decide_window, below).
static int s_win_x, s_win_y, s_win_w = MOY_LCD_W, s_win_h = MOY_LCD_H;
static bool s_win_game;             // this flush ships the game's rect alone
static uint32_t s_fold_win_frames;  // flushes that did, since boot
static moy_fold_glass_t s_glass;    // what the glass holds outside the game
static moy_mutex_t *s_turn;         // THE BUS'S TURN, below

// THE BOARD'S HALF of the engine (moy_flush.h): the ST7789/esp_lcd transport,
// which is the one thing Phase C said the two S3 panels can never share. All
// three run on the FEEDER task and so must never raise -- they return
// esp_err_t and the engine latches it for the next kick/show to report.
static esp_err_t moy_lcd_frame_begin(void);
static esp_err_t moy_lcd_queue_band(uint8_t *slot, const uint8_t *src, int k,
                                    int y, int rows, bool last);
static void moy_lcd_frame_end(bool ok);

static const moy_flush_ops_t MOY_LCD_FLUSH_OPS = {
    .frame_begin   = moy_lcd_frame_begin,
    .queue_band    = moy_lcd_queue_band,
    .frame_end     = moy_lcd_frame_end,
    .task_name     = "moy_lcd_feed",
    .band_rows     = MOY_LCD_BAND_ROWS,
    .band_bytes    = MOY_LCD_BAND_BYTES,
    .bounce_slots  = MOY_LCD_BOUNCE_SLOTS,
};

static void moy_lcd_check(esp_err_t err, const char *what) {
    if (err != ESP_OK) {
        mp_raise_msg_varg(&mp_type_OSError, MP_ERROR_TEXT("moy_lcd %s: err 0x%x"),
                          what, (unsigned)err);
    }
}

static void moy_lcd_require(void) {
    if (s_panel == NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_lcd not initialized"));
    }
}

// SPI completion ISR: one call per band (esp_lcd sets en_trans_done_cb only on
// the last chunk of a tx_color, and a 20 KB band is one chunk). The counting
// and the feeder wake are the engine's, static inline so this callback keeps
// its own placement; the `return false` is because esp_lcd's spi post_cb
// IGNORES it, which is why the yield happens inside (THREADING above).
static bool moy_lcd_trans_done(esp_lcd_panel_io_handle_t io,
                               esp_lcd_panel_io_event_data_t *edata, void *ctx) {
    (void)io; (void)edata; (void)ctx;
    moy_flush_band_done_from_isr();
    return false;
}

// A pin the profile does not have (-1) is absent: nothing to park.
static void moy_lcd_park_pin(int gpio, int level) {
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

// The cut, where one was asked: the rail and every output line of the bus low.
static void card_cut(int rail) {
    if (s_card_cut != MOY_LCD_CARD_CUT_ASKED) {
        return;
    }
    s_card_cut = 0;
    if (rail < 0) {
        return;
    }
    static const char *const LINES[] = {"sck", "mosi", "tft_dc", "tft_cs", "sd_cs", "radio_cs"};
    moy_lcd_park_pin(rail, 0);
    for (size_t i = 0; i < sizeof(LINES) / sizeof(LINES[0]); i++) {
        moy_lcd_park_pin(moy_board_pin("spi2", LINES[i]), 0);
    }
    vTaskDelay(pdMS_TO_TICKS(MOY_LCD_CARD_CUT_MS));
    s_card_cut_done = true;
    printf("Moybyte SD: the card's power cut for %d ms\n", MOY_LCD_CARD_CUT_MS);
}

static void moy_lcd_free_all(void) {
    for (int i = 0; i < MOY_LCD_MAX_FBS; i++) {
        moy_kfree(s_fb_blocks[i]);
        s_fbs[i] = s_fb_blocks[i] = NULL;
    }
    s_nfbs = 0;
    // The band state points into buffers that no longer exist.
    moy_flush_reset();
    moy_fold_reset();
    moy_flush.frame_clean = true;
}

// ---- the panel brought up: the binding's init() and the kernel's ----------
// No raise and no VM in here: the kernel's recovery floor (native/moy_kernel)
// calls it on a boot no VM has run in. `what` names the step that failed.

#define MOY_LCD_TRY(call, name) do { esp_err_t e_ = (call); if (e_ != ESP_OK) { *what = (name); return e_; } } while (0)

#ifdef MOY_LCD_DC_IS_MISO
static void moy_lcd_dc_pad(bool card);
#endif
void moy_sd_spi_mode(int ms);       // native/moy_sd, on every board with this panel's bus

static esp_err_t moy_lcd_bringup(int nfbs, int pclk_hz, const char **what) {
    // Board rail + every OTHER chip select on this bus parked inactive-high
    // BEFORE the bus exists. TFT_CS is parked too and then handed to esp_lcd,
    // which is what the fork's tdeck_board.init_board_pins does; what the hard
    // constraints forbid is re-creating a Pin on TFT_CS/SD_CS AFTERWARDS, while
    // a driver owns it.
    int sck = moy_board_pin("spi2", "sck");
    int mosi = moy_board_pin("spi2", "mosi");
    int miso = moy_board_pin("spi2", "miso");
    int cs = moy_board_pin("spi2", "tft_cs");
    #ifdef MOY_LCD_DC_IS_MISO
    s_dc = miso;
    #else
    s_dc = moy_board_pin("spi2", "tft_dc");
    #endif
    s_bl = moy_board_pin("backlight", "bl");
    int rail = moy_board_pin("power", "poweron");
    card_cut(rail);
    moy_lcd_park_pin(rail, 1);
    if (rail >= 0 && s_rail_us == 0) {
        s_rail_us = moy_now_us();
    }
    moy_lcd_park_pin(moy_board_pin("spi2", "sd_cs"), 1);
    moy_lcd_park_pin(moy_board_pin("spi2", "radio_cs"), 1);  // the SX1262 off the bus until moy_lora adds its device
    moy_lcd_park_pin(cs, 1);
    // Backlight OFF until the first composed frame has been flushed (#45): the
    // panel's power-on GRAM is noise and the user must never see it lit.
    moy_lcd_park_pin(s_bl, 0);
    #ifdef MOY_LCD_BOARD_HOOKS
    MOY_LCD_TRY(moy_lcd_board_up(), "board rails");
    #endif
    s_bl_step = 0;
    s_bl_off_us = moy_now_us();
    #ifndef MOY_LCD_DC_IS_MISO
    gpio_set_pull_mode(miso, GPIO_PULLUP_ONLY);
    #endif

    // Framebuffers in PSRAM, bounce buffers in internal DMA-capable SRAM.
    // Allocated BEFORE the bus so a memory failure leaves nothing half-built.
    for (int i = 0; i < nfbs; i++) {
        s_fb_blocks[i] = moy_kalloc(MOY_LCD_FB_BYTES + MOY_LCD_FB_LINE, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
        if (s_fb_blocks[i] == NULL) {
            moy_lcd_free_all();
            *what = "no PSRAM framebuffer";
            return ESP_ERR_NO_MEM;
        }
        s_fbs[i] = (uint8_t *)(((uintptr_t)s_fb_blocks[i] + MOY_LCD_FB_LINE - 1u)
                               & ~(uintptr_t)(MOY_LCD_FB_LINE - 1u));
        memset(s_fbs[i], 0, MOY_LCD_FB_BYTES);
    }
    s_nfbs = nfbs;
    // THE SHARED ENGINE: the internal-SRAM bounce slots plus the core-0 feeder
    // and its semaphores, all idempotent across a soft reset. Started HERE,
    // before the bus, for the same reason the buffers were allocated here --
    // a memory failure leaves nothing half-built -- and the task simply waits
    // on its semaphore until the first kick(), which cannot happen until this
    // function has returned. A dead feeder is fatal: there is no feederless
    // flush path to fall back to.
    if (!moy_flush_start(&MOY_LCD_FLUSH_OPS)) {
        moy_lcd_free_all();
        *what = "no internal DMA bounce / feeder";
        return ESP_ERR_NO_MEM;
    }

    spi_bus_config_t bus_cfg = {
        .sclk_io_num = sck,
        .mosi_io_num = mosi,
        .miso_io_num = miso,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        // Sized for a whole frame even though the flush bands: it costs only DMA
        // descriptors, and it leaves room for a future PSRAM-direct transfer.
        .max_transfer_sz = MOY_LCD_FB_BYTES + 64,
        // The done-ISR lands on CORE 0 with the FEEDER (the VM core never
        // fields per-band interrupts); the AUTO default would pin it to the
        // init caller's core, which is the VM's. moy_sd shares this host, so
        // SD completion ISRs move to core 0 with it -- also a win.
        .isr_cpu_id = ESP_INTR_CPU_AFFINITY_0,
    };
    esp_err_t err = spi_bus_initialize(MOY_LCD_SPI_HOST, &bus_cfg, SPI_DMA_CH_AUTO);
    if (err != ESP_OK) {
        moy_lcd_free_all();
        *what = "spi_bus_initialize";
        return err;
    }
    s_bus_up = true;

    esp_lcd_panel_io_spi_config_t io_cfg = {
        .cs_gpio_num = cs,
        .dc_gpio_num = s_dc,
        .spi_mode = 0,
        .pclk_hz = pclk_hz,
        .trans_queue_depth = 10,
        .on_color_trans_done = moy_lcd_trans_done,
        .lcd_cmd_bits = 8,
        .lcd_param_bits = 8,
    };
    MOY_LCD_TRY(esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)MOY_LCD_SPI_HOST,
                                           &io_cfg, &s_io), "panel_io_spi");
    if (s_turn == NULL) {
        moy_mutex_t *turn = moy_kalloc(sizeof *turn, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE);
        if (turn != NULL) {
            moy_mutex_init(turn, true);
            s_turn = turn;
        }
    }

    esp_lcd_panel_dev_config_t panel_cfg = {
        // No panel reset GPIO: the T-Deck wires none and the CoreS3's is its
        // IO expander's (moy_lcd_board_up pulses it); esp_lcd sends a SWRESET
        // over SPI, which is what the fork's driver did too. esp_lcd's ST7789
        // object is the generic MIPI-DCS one (SWRESET, SLPOUT, MADCTL, COLMOD),
        // which the ILI9342C answers the same.
        .reset_gpio_num = -1,
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_BGR,
        .bits_per_pixel = 16,
    };
    MOY_LCD_TRY(esp_lcd_new_panel_st7789(s_io, &panel_cfg, &s_panel), "panel_st7789");

    // The panel's waits are its datasheet's and no more: 120 ms from a
    // software reset to SLPOUT, which a panel left awake by a warm restart
    // needs (esp_lcd waits 20 of it), 5 ms after SLPOUT (esp_lcd waits 100),
    // and none after any other command, DISPON included: the glass stays
    // dark until first light has drawn a whole frame.
    MOY_LCD_TRY(esp_lcd_panel_reset(s_panel), "reset");
    #ifdef MOY_LCD_DC_IS_MISO
    moy_lcd_dc_pad(true);
    #endif
    moy_sd_spi_mode(100);           // the 100 ms, and the card off the panel's traffic
    #ifdef MOY_LCD_DC_IS_MISO
    moy_lcd_dc_pad(false);
    #endif
    MOY_LCD_TRY(esp_lcd_panel_init(s_panel), "init");   // SLPOUT + MADCTL + COLMOD

    #ifndef MOY_LCD_PANEL_ILI9342
    // Landscape on the portrait ST7789: MV|MX (+ the BGR bit the panel config
    // already carries), MOY_LCD_MADCTL.
    MOY_LCD_TRY(esp_lcd_panel_swap_xy(s_panel, true), "swap_xy");
    MOY_LCD_TRY(esp_lcd_panel_mirror(s_panel, true, false), "mirror");
    #endif
    s_madctl = MOY_LCD_MADCTL;

    for (size_t i = 0; i < MP_ARRAY_SIZE(MOY_LCD_INIT); i++) {
        const moy_lcd_cmd_t *c = &MOY_LCD_INIT[i];
        MOY_LCD_TRY(esp_lcd_panel_io_tx_param(s_io, c->cmd,
                                                c->len ? c->data : NULL, c->len), "init cmd");
        if (c->delay_ms) {
            vTaskDelay(moy_ticks(c->delay_ms));
        }
    }

    MOY_LCD_TRY(esp_lcd_panel_invert_color(s_panel, true), "invert");   // INVON
    MOY_LCD_TRY(esp_lcd_panel_disp_on_off(s_panel, true), "disp_on");
    return ESP_OK;
}

// The kernel brings the panel up with the console compositor's framebuffer
// count (BandedCompositor's nfbs=2): at first light, before any VM, the
// console's init then takes the panel as it is, the logo still showing.
#define MOY_LCD_KERNEL_FBS 2

int moy_lcd_kinit(void) {
    const char *what = "";
    return s_panel != NULL ? ESP_OK : moy_lcd_bringup(MOY_LCD_KERNEL_FBS, moy_board()->panel.pclk_hz, &what);
}

uint16_t *moy_lcd_kfb(void) {
    return (uint16_t *)s_fbs[0];
}

// Ship `src`, a whole frame in the panel's wire order, without the GIL: the
// previous frame waited out first, this one too when `wait` (its own error
// then, else the previous frame's). The kernel's frames: first light, the
// floor, the boot animation (moy_boot.h's THE BOOT ANIMATION), which draws
// into buffers of its own while the console draws into s_fbs.
static esp_err_t moy_lcd_kband_land(void);
static int moy_lcd_decide_window(bool folded);

int moy_lcd_kblit(const uint16_t *src, bool wait) {
    if (s_panel == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    esp_err_t landed = moy_lcd_kband_land();
    if (landed != ESP_OK) {
        return landed;
    }
    moy_flush_kdrain();
    esp_err_t e = moy_flush_take_err();
    int rows = moy_lcd_decide_window(moy_fold_consume());
    kick_off_bus((const uint8_t *)src, rows);
    if (!wait) {
        return e;
    }
    bool ok = moy_flush_kdrain();
    e = moy_flush_take_err();
    return e != ESP_OK ? e : (ok ? ESP_OK : ESP_ERR_TIMEOUT);
}

// show(0) without the GIL: kick framebuffer 0 and wait it out.
int moy_lcd_kpresent(void) {
    return moy_lcd_kblit((const uint16_t *)s_fbs[0], true);
}

// The boot animation's hold on the glass (moy_flush.h's THE LEND): lent to
// the calling task, and handed back a frame the console showed meanwhile at a
// time (NULL: none, and the console's again).
void moy_lcd_klend(void) {
    moy_flush_lend();
}

const uint16_t *moy_lcd_kback(void) {
    (void)moy_lcd_kband_land();
    int rows;
    return (const uint16_t *)moy_flush_lend_back(&rows);
}

// Both bounce slots: kband ships the rows it is given as they are.
uint8_t *moy_lcd_kslot(int i, size_t *n) {
    return moy_flush_slot(i, n);
}

// The light on GPIO42 is a pulse-stepped LED driver, not a PWM input (the
// vendor's UnitTest.ino setBrightness): held low over 2.5 ms it is off; raised
// from off it comes up at the top of its 16 steps; each low pulse while on
// steps it down one, wrapping from the bottom to the top. A level (moy_light.h)
// is held as the nearest step at or above it, so any level above off lights.
#define MOY_LCD_BL_STEPS 16
#define MOY_LCD_BL_OFF_US 3000      // low this long and the driver is off
#define MOY_LCD_BL_ON_US 30         // raised from off, settled at the top step

#ifdef MOY_LCD_BOARD_HOOKS
void moy_lcd_kbacklight(int level) {
    s_bl_step = moy_lcd_board_light(level);
}
#else
void moy_lcd_kbacklight(int level) {
    int want = level <= 0 ? 0
             : (level * MOY_LCD_BL_STEPS + MOY_LIGHT_FULL - 1) / MOY_LIGHT_FULL;
    if (want > MOY_LCD_BL_STEPS) {
        want = MOY_LCD_BL_STEPS;
    }
    if (want == s_bl_step || s_bl < 0) {
        return;
    }
    if (want == 0) {
        gpio_set_level(s_bl, 0);
        s_bl_off_us = moy_now_us();
        s_bl_step = 0;
        return;
    }
    if (s_bl_step == 0) {
        int64_t low = moy_now_us() - s_bl_off_us;
        if (low < MOY_LCD_BL_OFF_US) {
            esp_rom_delay_us((uint32_t)(MOY_LCD_BL_OFF_US - low));
        }
        gpio_set_level(s_bl, 1);
        esp_rom_delay_us(MOY_LCD_BL_ON_US);
        s_bl_step = MOY_LCD_BL_STEPS;
    }
    int pulses = (MOY_LCD_BL_STEPS + s_bl_step - want) % MOY_LCD_BL_STEPS;
    portENTER_CRITICAL(&s_bl_mux);
    for (int i = 0; i < pulses; i++) {
        gpio_set_level(s_bl, 0);
        esp_rom_delay_us(1);
        gpio_set_level(s_bl, 1);
        esp_rom_delay_us(1);
    }
    portEXIT_CRITICAL(&s_bl_mux);
    s_bl_step = want;
}
#endif

// The light's hardware setting now: the driver's step, 0 off .. 16.
int moy_lcd_klight(void) {
    return s_bl_step;
}

// init(nfbs=2, pclk_hz=0) -> None; pclk_hz 0 is the profile's write clock
static mp_obj_t moy_lcd_init(size_t n_args, const mp_obj_t *pos, mp_map_t *kw) {
    static const mp_arg_t allowed[] = {
        { MP_QSTR_nfbs,    MP_ARG_INT, { .u_int = 2 } },
        { MP_QSTR_pclk_hz, MP_ARG_INT, { .u_int = 0 } },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all(n_args, pos, kw, MP_ARRAY_SIZE(allowed), allowed, args);
    moy_vol_set_gate(moy_lcd_sd_gate);

    if (s_panel != NULL) {
        // Already up -- a second compositor, or a SOFT RESET, which wipes the
        // Python side but not these statics (nor the FEEDER task and its
        // bounce slots, which survive a soft reset by design). Wait any
        // in-flight FEEDER frame out, then clear the band bookkeeping: a
        // leftover bnc_total would make the next frame re-feed a dead frame's
        // bands into a window that no longer describes them.
        moy_flush_drain();
        moy_flush_reset();
        moy_fold_reset();
        return mp_const_none;
    }
    int nfbs = args[0].u_int;
    if (nfbs < 1 || nfbs > MOY_LCD_MAX_FBS) {
        mp_raise_ValueError(MP_ERROR_TEXT("nfbs 1..3"));
    }

    const char *what = "";
    int pclk_hz = args[1].u_int != 0 ? args[1].u_int : (int)moy_board()->panel.pclk_hz;
    esp_err_t err = moy_lcd_bringup(nfbs, pclk_hz, &what);
    if (err == ESP_ERR_NO_MEM) {
        mp_raise_msg_varg(&mp_type_MemoryError, MP_ERROR_TEXT("moy_lcd: %s"), what);
    }
    moy_lcd_check(err, what);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(moy_lcd_init_obj, 0, moy_lcd_init);

static mp_obj_t moy_lcd_deinit(void) {
    // Never tear a driver down under a live DMA: the bounce buffers are freed
    // below and the SPI host is handed back, both of which an in-flight band
    // would still be reading. moy_flush_stop() waits the feeder out and frees
    // the slots -- before the panel io goes away under it. When it CANNOT, it
    // frees nothing and says so, and this must not proceed either: the feeder
    // is still queueing bands on the io that is about to be deleted.
    if (s_panel) { moy_flush_drain(); }
    if (!moy_flush_stop()) {
        mp_raise_msg(&mp_type_OSError,
                     MP_ERROR_TEXT("moy_lcd: feeder still running"));
    }
    if (s_panel) { esp_lcd_panel_del(s_panel); s_panel = NULL; }
    if (s_io) { esp_lcd_panel_io_del(s_io); s_io = NULL; }
    if (s_bus_up) { spi_bus_free(MOY_LCD_SPI_HOST); s_bus_up = false; }
    moy_fold_glass_lost(&s_glass);
    moy_lcd_free_all();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_deinit_obj, moy_lcd_deinit);

// fb([n]) -> writable memoryview over framebuffer n (default 0).
static mp_obj_t moy_lcd_fb(size_t n_args, const mp_obj_t *a) {
    if (s_nfbs == 0) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_lcd not initialized"));
    }
    mp_int_t n = (n_args > 0) ? mp_obj_get_int(a[0]) : 0;
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    return mp_obj_new_memoryview('B' | MP_OBJ_ARRAY_TYPECODE_FLAG_RW,
                                 MOY_LCD_FB_BYTES, s_fbs[n]);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_lcd_fb_obj, 0, 1, moy_lcd_fb);

static mp_obj_t moy_lcd_nfbs(void) {
    return MP_OBJ_NEW_SMALL_INT(s_nfbs);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_nfbs_obj, moy_lcd_nfbs);

// ---- the board's half of the shared engine (moy_flush.h) -------------------
// All three hooks run on the FEEDER task, so none may raise: errors return and
// the engine latches them into moy_flush.tx_err for the next MP-side kick() or
// show() to report. This is the ST7789/esp_lcd TRANSPORT -- the one part Phase
// C said the two S3 panels can never share.

// frame_begin: arm the ST7789's write window for the whole frame.
//
// esp_lcd's tx_param also RECYCLES every stale in-flight color transaction
// before its polling command, which is the timed-out-flush recovery this
// board's THREADING note describes -- and the reason the engine restarts its
// band counters only AFTER this returns (moy_flush.h's RESET-ORDER INVARIANT).
#ifdef MOY_LCD_DC_IS_MISO
// The shared pad's turn (D/C ON MISO): the panel's D/C, a GPIO output, for a
// frame or a command; the card's MISO, the SPI input, for a card session. Only
// the feeder (a frame) and a drained VM (a command, a session) turn it.
static void moy_lcd_dc_pad(bool card) {
    if (card) {
        gpio_set_direction(s_dc, GPIO_MODE_INPUT);
        esp_rom_gpio_connect_in_signal(s_dc,
                                       spi_periph_signal[MOY_LCD_SPI_HOST].spiq_in, false);
    } else {
        gpio_set_direction(s_dc, GPIO_MODE_OUTPUT);
        esp_rom_gpio_connect_out_signal(s_dc, SIG_GPIO_OUT_IDX, false, false);
    }
}
#define MOY_LCD_DC_PAD(card) moy_lcd_dc_pad(card)
#else
#define MOY_LCD_DC_PAD(card) ((void)0)
#endif

// THE GAME WINDOW (moy_fold.h): the panel keeps its pixels, so a folded
// flush whose bezels the glass already holds arms CASET/RASET to the game's
// rectangle alone and ships its bytes (moy_fold_band_game); the first folded
// flush of a geometry, and every flush the fold does not take, ships the
// whole panel. The window is decided with the feeder idle (every caller
// drains first) and read by the feeder's frame_begin and bands.
// After moy_fold_consume, with the feeder idle: this flush's window, and its
// row count for moy_flush_kick.
static int moy_lcd_decide_window(bool folded) {
    const moy_fold_rot_t geom = { MOY_LCD_W, MOY_LCD_H, MOY_FOLD_STRAIGHT, 0, 0, 0 };
    int r[4];
    const bool part = moy_fold_window(&s_glass, folded, &geom, 1, r);
    s_win_game = part && folded;        // else the rows over THE FOOT, or the whole frame
    if (part) {
        s_fold_win_frames++;
        s_win_x = r[0];
        s_win_y = r[1];
        s_win_w = r[2];
        s_win_h = r[3];
    } else {
        s_win_x = 0;
        s_win_y = 0;
        s_win_w = MOY_LCD_W;
        s_win_h = MOY_LCD_H;
    }
    return s_win_h;
}

static esp_err_t moy_lcd_frame_begin(void) {
    MOY_LCD_DC_PAD(false);
    uint8_t p[4];
    int x1 = s_win_x + s_win_w - 1, y1 = s_win_y + s_win_h - 1;
    p[0] = s_win_x >> 8; p[1] = s_win_x & 0xFF; p[2] = x1 >> 8; p[3] = x1 & 0xFF;
    esp_err_t err = esp_lcd_panel_io_tx_param(s_io, CMD_CASET, p, 4);
    if (err != ESP_OK) {
        return err;
    }
    p[0] = s_win_y >> 8; p[1] = s_win_y & 0xFF; p[2] = y1 >> 8; p[3] = y1 & 0xFF;
    return esp_lcd_panel_io_tx_param(s_io, CMD_RASET, p, 4);
}

// queue_band: one 20 KB PSRAM -> SRAM memcpy into the slot the engine has
// already verified is free, then one esp_lcd_panel_io_tx_color.
//
// Band 0 carries RAMWR; every continuation band sends NO command (lcd_cmd =
// -1), which is what keeps esp_lcd from blocking on a drained queue and what
// keeps the ST7789 streaming into the window armed at the frame's start. The
// continuation bands also skip spi_device_acquire_bus entirely thanks to the
// #66 no-acquire patch, so they queue and return instead of waiting out the
// band before them. (`last` is the Guition's CS chain; this panel cycles CS
// per transaction and has no use for it.)
//
// Cross-core PSRAM reads are coherent: the S3 has ONE dcache shared by both
// cores, so the framebuffer core 1 just drew reads back exactly on core 0
// (moy_axs proved this shape on glass first).
static esp_err_t moy_lcd_queue_band(uint8_t *slot, const uint8_t *src, int k,
                                    int y, int rows, bool last) {
    (void)last;
    size_t nbytes = (size_t)rows * (size_t)s_win_w * 2u;
    if (s_win_game) {
        moy_fold_band_game(slot, s_win_y + y, rows);    // the game's rect alone
    } else if (moy_fold.inflight) {
        // The GAME FOLD: `src` (the root) is not read at all this frame -- the
        // band is synthesized from the snapshot the canvas armed, which the
        // fence guarantees stays unwritten until this feed completes.
        moy_fold_band(slot, MOY_LCD_W, y, rows);
    } else {
        memcpy(slot, src + (size_t)y * MOY_LCD_ROW_BYTES, nbytes);
        moy_fold_over(slot, MOY_LCD_W, y, rows);
    }
    return esp_lcd_panel_io_tx_color(s_io, (k == 0) ? CMD_RAMWR : -1,
                                     slot, nbytes);
}

// frame_end: nothing to release. esp_lcd arbitrates the bus per transaction
// (unlike moy_axs, which HOLDS it for the whole frame because its QSPI bridge
// needs one CS assertion), so the window arm takes nothing back.
static void moy_lcd_frame_end(bool ok) {
    (void)ok;
    if (s_sd_guard) {
        MOY_LCD_DC_PAD(true);
    }
    moy_fold_end();
}

// The boot animation's band in flight: queued, the bus's turn kept for it by
// this task, NULL none. It alone lands it: the turn is its mutex, and the
// panel's device has one task at a time (IDF's bus lock loses the wake of a
// second one, which then waits for ever).
static TaskHandle_t s_kband_by;

// THE BUS'S TURN. While the engine is lent, the animation's bands and the
// card's transfers share the host: a band holds the turn from its window's
// arm to its landing, a card transfer (moy_lcd_card_gate) while it runs, and
// a transfer that waits goes first, so it waits out one band at most. The
// store's lock is no part of it: a store op that holds the lock across many
// transfers (the catalogue's scan) leaves the animation the bus between
// them. A recursive mutex (a card transfer inside a gate the same task
// holds), in PSRAM, made with the bus.
//
// A side that waits TURN_MS for it ends the animation, never the card's work:
// no band is taken from then on (kband's timeout, which ends the play), and
// the card goes once the band in flight has landed. One that never lands is
// the start's watchdog's (moy_kernel_watch_start).
#define TURN_MS 2000
static uint32_t s_turn_card_wants;
static volatile bool s_turn_over;

static void turn_over(const char *who) {
    if (!s_turn_over) {
        s_turn_over = true;
        printf("Moybyte LCD: the boot animation ends: %s waited %d ms for the bus\n", who, TURN_MS);
    }
}

static void turn_card(int on) {
    if (s_turn == NULL) {
        return;
    }
    if (on) {
        __atomic_add_fetch(&s_turn_card_wants, 1u, __ATOMIC_RELEASE);
        if (!moy_mutex_lock_ms(s_turn, TURN_MS)) {
            turn_over("the card");
            moy_mutex_lock(s_turn);
        }
        __atomic_sub_fetch(&s_turn_card_wants, 1u, __ATOMIC_RELEASE);
    } else {
        moy_mutex_unlock(s_turn);
    }
}

// The band's take: after a card transfer that waits, which a give does not
// hand the turn to (the giver could take it again first). False once the
// animation is over.
static bool turn_band(void) {
    int64_t until = moy_now_us() + TURN_MS * 1000;
    while (!s_turn_over && __atomic_load_n(&s_turn_card_wants, __ATOMIC_ACQUIRE) != 0u) {
        if (moy_now_us() >= until) {
            turn_over("a band");
        }
        esp_rom_delay_us(20);
    }
    if (!s_turn_over && moy_mutex_lock_ms(s_turn, TURN_MS)) {
        return true;
    }
    turn_over("a band");
    return false;
}

// Until the band in flight has gone (a command waits out every color
// transfer before it), and the bus's turn let go.
static esp_err_t moy_lcd_kband_land(void) {
    if (s_kband_by != xTaskGetCurrentTaskHandle()) {
        return ESP_OK;
    }
    s_kband_by = NULL;
    esp_err_t e = esp_lcd_panel_io_tx_param(s_io, CMD_NOP, NULL, 0);
    if (s_sd_guard) {
        MOY_LCD_DC_PAD(true);
    }
    moy_mutex_unlock(s_turn);
    return e;
}

int moy_lcd_kland(void) {
    return moy_lcd_kband_land();
}

// The boot animation's band, by the task the engine is lent to, its feeder
// idle: the `w` x `rows` window at (x, y), its rows packed at `px` in
// internal SRAM the DMA reaches, written as a window of its own. It returns
// once the band is queued, its rows read until the next band, kland, kblit
// or kback has waited it out, so the next band is drawn while this one goes.
// The bus's turn is held from the window's arm to the band's end, so no
// card transfer shares the bus with it, and each band arms its own window
// once the one before has landed and the turn been let go, so the card may
// take the bus between two of them.
int moy_lcd_kband(const uint16_t *px, int x, int y, int w, int rows) {
    if (s_panel == NULL || s_turn == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    esp_err_t landed = moy_lcd_kband_land();
    if (landed != ESP_OK) {
        return landed;
    }
    if (!turn_band()) {
        return ESP_ERR_TIMEOUT;
    }
    moy_fold_glass_lost(&s_glass);          // the band lands outside the fold's game
    MOY_LCD_DC_PAD(false);
    uint8_t p[4];
    int x1 = x + w - 1;
    p[0] = x >> 8; p[1] = x & 0xFF; p[2] = x1 >> 8; p[3] = x1 & 0xFF;
    esp_err_t e = esp_lcd_panel_io_tx_param(s_io, CMD_CASET, p, 4);
    if (e == ESP_OK) {
        int y1 = y + rows - 1;
        p[0] = y >> 8; p[1] = y & 0xFF; p[2] = y1 >> 8; p[3] = y1 & 0xFF;
        e = esp_lcd_panel_io_tx_param(s_io, CMD_RASET, p, 4);
    }
    if (e == ESP_OK) {
        e = esp_lcd_panel_io_tx_color(s_io, CMD_RAMWR, px, (size_t)rows * (size_t)w * 2u);
    }
    if (e == ESP_OK) {
        s_kband_by = xTaskGetCurrentTaskHandle();
        return ESP_OK;
    }
    if (s_sd_guard) {
        MOY_LCD_DC_PAD(true);
    }
    moy_mutex_unlock(s_turn);
    return e;
}

// The board's FULL-frame band count -- what pump_stats() reports. The engine
// derives the in-flight count from kick()'s row argument instead, because a
// folded frame may ship the game's window alone (THE GAME WINDOW).
static int moy_lcd_bands(void) {
    return (MOY_LCD_H + MOY_LCD_BAND_ROWS - 1) / MOY_LCD_BAND_ROWS;
}

static int moy_lcd_fb_index(size_t n_args, const mp_obj_t *a) {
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

int moy_lcd_knfbs(void) {
    return s_nfbs;
}

uint8_t *moy_lcd_kfbn(int n) {
    return (n >= 0 && n < s_nfbs) ? s_fbs[n] : NULL;
}

bool moy_lcd_kwait(void) {
    return s_panel == NULL ? true : moy_flush_drain();
}

// Begin shipping framebuffer n and return: the buffer the caller has STOPPED
// drawing into. The FEEDER runs the SPI, so an error surfaces one frame late:
// the finished frame's is returned before this one is handed over.
int moy_lcd_kkick(int n) {
    if (s_panel == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    if (n < 0 || n >= s_nfbs) {
        return ESP_ERR_INVALID_ARG;
    }
    moy_flush_drain();              // defensive: kick without a flush() before it
    esp_err_t e = moy_flush_take_err();
    if (e != ESP_OK) {
        return e;
    }
    // The fold's one-shot latch, consumed with the feeder IDLE (the drain above
    // is what makes that true) so a band can never read a half-set arm.
    int rows = moy_lcd_decide_window(moy_fold_consume());
    kick_off_bus(s_fbs[n], rows);
    if (s_sd_guard) {
        moy_flush_drain();          // SD session live: no overlap (see the guard)
    }
    return ESP_OK;
}

// Ship framebuffer n and wait it out: this frame's own error, or a timeout.
int moy_lcd_kship(int n) {
    if (s_panel == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    if (n < 0 || n >= s_nfbs) {
        return ESP_ERR_INVALID_ARG;
    }
    moy_flush_drain();
    (void)moy_flush_take_err();     // show reports its OWN frame's errors
    int rows = moy_lcd_decide_window(moy_fold_consume());
    kick_off_bus(s_fbs[n], rows);
    bool ok = moy_flush_drain();
    esp_err_t e = moy_flush_take_err();
    return e != ESP_OK ? e : (ok ? ESP_OK : ESP_ERR_TIMEOUT);
}

// kick(n=0): begin shipping framebuffer n; returns immediately. The caller owns
// the ping-pong -- n must be the buffer it has STOPPED drawing into.
static mp_obj_t moy_lcd_kick(size_t n_args, const mp_obj_t *a) {
    moy_lcd_require();
    int n = moy_lcd_fb_index(n_args, a);
    moy_lcd_check(moy_lcd_kkick(n), "tx_color");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_lcd_kick_obj, 0, 1, moy_lcd_kick);

// sd_guard(on): bracket an SD session (see the SD SESSION GUARD note above).
// Nesting-safe: the bracket lifts on the OUTERMOST close. Turning it on also
// drains, so a frame already in the feeder's hands cannot straddle the session
// start.
// The same body is the store's bus gate (moy_vol_set_gate), which a store
// op made in C -- a compiled cart's files -- takes around its card access.
// The store's gate runs under the store's lock, on whichever task makes the
// op, so its drain lets no GIL go: a VM thread that took the GIL meanwhile
// and then waited for the lock would hold the drained task off the GIL.
static portMUX_TYPE s_guard_mux = portMUX_INITIALIZER_UNLOCKED;   // two tasks count it

static void sd_gate(int on, bool gil) {
    if (on) {
        moy_mutex_lock(&s_bus_mu);
        portENTER_CRITICAL(&s_guard_mux);
        s_sd_guard++;
        portEXIT_CRITICAL(&s_guard_mux);
        moy_mutex_unlock(&s_bus_mu);
        if (s_panel != NULL) {
            if (gil) {
                moy_flush_drain();
            } else {
                moy_flush_kdrain();
            }
            #ifdef MOY_LCD_DC_IS_MISO
            turn_card(1);           // not under a band in flight
            MOY_LCD_DC_PAD(true);
            turn_card(0);
            #endif
        }
    } else {
        portENTER_CRITICAL(&s_guard_mux);
        if (s_sd_guard > 0) {
            s_sd_guard--;
        }
        portEXIT_CRITICAL(&s_guard_mux);
    }
}

static void moy_lcd_sd_gate(int on) {
    sd_gate(on, false);
}

// native/moy_sd's every card transfer: the bus's turn, and where the card's
// MISO is the D/C pad, the pad.
void moy_lcd_card_gate(int on) {
    if (on) {
        turn_card(1);
    }
    #ifdef MOY_LCD_DC_IS_MISO
    sd_gate(on, false);
    #endif
    if (!on) {
        turn_card(0);
    }
}

static mp_obj_t moy_lcd_sd_guard(mp_obj_t on_in) {
    sd_gate(mp_obj_is_true(on_in), true);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_lcd_sd_guard_obj, moy_lcd_sd_guard);

// pump(_=None): a kept no-op since the CORE-0 FEEDER (2026-08-21) -- nothing
// on the VM core needs to feed a flush anymore. The verb survives for verb-set
// parity with moy_axs (whose pump kept the same shape for the same reason); it
// wires nothing: tdeck_panel no longer sets pump_if_pending, so DeviceCanvas's
// probe finds nothing and no caller in the tree reaches here.
static mp_obj_t moy_lcd_pump(size_t n_args, const mp_obj_t *a) {
    (void)n_args; (void)a;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_lcd_pump_obj, 0, 1, moy_lcd_pump);

// drain() -> True if the frame went out cleanly. Never raises: it is called at
// the top of every flush and before every SD op, and a torn frame is a better
// outcome there than an exception through the frame loop. pump_stats()[6] counts
// the timeouts; a queue error is raised by the next kick.
static mp_obj_t moy_lcd_drain(void) {
    if (s_panel == NULL) {
        return mp_const_true;
    }
    bool ok = moy_flush_drain();
    return ok ? mp_const_true : mp_const_false;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_drain_obj, moy_lcd_drain);

// pending() -> True while a flush is in flight (fed or not). What an SD op or a
// teardown has to see as False.
static mp_obj_t moy_lcd_pending(void) {
    return moy_flush.frame_busy ? mp_const_true : mp_const_false;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_pending_obj, moy_lcd_pending);

// show(n=0): push framebuffer n and BLOCK until it is fully out. kick + drain in
// one call -- what the bring-up smokes want, and the always-correct fallback.
static mp_obj_t moy_lcd_show(size_t n_args, const mp_obj_t *a) {
    moy_lcd_require();
    int n = moy_lcd_fb_index(n_args, a);
    int e = moy_lcd_kship(n);
    if (e == ESP_ERR_TIMEOUT) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_lcd: flush timed out"));
    }
    moy_lcd_check(e, "tx_color");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_lcd_show_obj, 0, 1, moy_lcd_show);

// ---- the GAME FOLD (native/moy_flush/moy_fold.h) ---------------------------
// The four verbs `banded_panel.FoldingCompositor` reaches, in the shapes
// moy_axs exports: the pair is meant to stay a matched set.

// arm_fold(buf, vw, vh, ox, oy, scale=1) -- register THIS frame's composite as
// the flush's job. `buf` must stay alive and unwritten until the next
// fold_fence()/drain, which is exactly the scratch snapshot
// DeviceCanvas.blit_game hands over. Geometry the synthesis cannot express is
// REFUSED, and tdeck_panel composites it instead.
static mp_obj_t moy_lcd_arm_fold(size_t n_args, const mp_obj_t *a) {
    moy_lcd_require();
    mp_buffer_info_t buf;
    mp_get_buffer_raise(a[0], &buf, MP_BUFFER_READ);
    if (!moy_fold_arm((const uint8_t *)buf.buf, buf.len,
                      mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                      mp_obj_get_int(a[3]), mp_obj_get_int(a[4]),
                      (n_args > 5) ? mp_obj_get_int(a[5]) : 1,
                      MOY_LCD_W, MOY_LCD_H)) {
        mp_raise_ValueError(MP_ERROR_TEXT("fold geometry"));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_lcd_arm_fold_obj, 5, 6, moy_lcd_arm_fold);

// fold_fence() -- block until no in-flight flush still reads the fold source.
// Two volatile reads on the ordinary cadence; see moy_fold.h for why it waits
// on the FEED and not on the transfer.
static mp_obj_t moy_lcd_fold_fence(void) {
    moy_fold_fence();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_fold_fence_obj, moy_lcd_fold_fence);

// arm_fold_snap(live, live_off, scratch, vw, vh, sx, sstride, ox, oy, scale)
// -> True when the snapshot is a DMA in flight (fence with fold_snap_fence()
// before `live` is written again -- DeviceCanvas.sync_back does), False when
// it landed here as a memcpy. The rectangle is vw x vh at column sx of the
// rows starting live_off bytes into `live`, sstride pixels wide; the copy is
// that whole row range into `scratch`, which becomes the fold's source.
// Geometry the synthesis cannot express is REFUSED (ValueError) with nothing
// copied or latched, and blit_game composites itself. moy_fold.h has the why.
static mp_obj_t moy_lcd_arm_fold_snap(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    moy_lcd_require();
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
                                  mp_obj_get_int(a[9]), MOY_LCD_W, MOY_LCD_H,
                                  &async_copy)) {
        mp_raise_ValueError(MP_ERROR_TEXT("fold geometry"));
    }
    return async_copy ? mp_const_true : mp_const_false;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_lcd_arm_fold_snap_obj, 10, 10,
                                           moy_lcd_arm_fold_snap);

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
static mp_obj_t moy_lcd_arm_fold_frame(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    moy_lcd_require();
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
                            mp_obj_get_int(a[12]), MOY_LCD_W, MOY_LCD_H,
                            rects, nrects, (const uint8_t *)canvas.buf,
                            canvas.len, &kept, &async_copy)) {
        mp_raise_ValueError(MP_ERROR_TEXT("fold geometry"));
    }
    return MP_OBJ_NEW_SMALL_INT((mp_int_t)kept);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_lcd_arm_fold_frame_obj, 15, 15,
                                           moy_lcd_arm_fold_frame);

// frame_arms() -> a compiled cart's frames armed since boot: the frame fold's
// liveness meter, climbing with fold_stats()[0] while such a cart plays.
static mp_obj_t moy_lcd_frame_arms(void) {
    return mp_obj_new_int_from_uint(moy_fold.frame_arms);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_frame_arms_obj, moy_lcd_frame_arms);

// fold_snap_fence() -- block until the snapshot in flight has finished reading
// the live canvas: the fence the sys canvas takes before the cart's next
// write. One compare when nothing is in flight, which is every frame once the
// copy has landed -- and it lands before the loop head is over.
static mp_obj_t moy_lcd_fold_snap_fence(void) {
    moy_fold_snap_fence();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_fold_snap_fence_obj, moy_lcd_fold_snap_fence);

// snap_stats() -> (snaps, snaps_sync, timeouts, wait_us, fence_waits,
// fence_wait_us): DMA snapshots, memcpy snapshots (the engine declined:
// alignment, size, a refusal), copies that never landed (the engine is then
// retired for the session), what the last VM-side snap fence waited, and the
// fold fences since boot that found the last flush's feed still reading the
// snapshot, with what they waited in all. The PUMP line prints them as
// snap=a/b snapto= snapwait= fencewait=n/ms; `snaps` climbing 1:1 with fold=
// is the proof.
static mp_obj_t moy_lcd_snap_stats(void) {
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
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_snap_stats_obj, moy_lcd_snap_stats);

// disarm_fold(back_fb) -- an overlay is about to paint the root: perform the
// SKIPPED composite into framebuffer `back_fb` so the overlay lands on a
// current picture, and clear the arm. The frame then flushes as a root copy.
static mp_obj_t moy_lcd_disarm_fold(mp_obj_t back_in) {
    int n = mp_obj_get_int(back_in);
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    if (!moy_fold_disarm()) {
        return mp_const_false;
    }
    moy_fold_composite(s_fbs[n], MOY_LCD_W, MOY_LCD_H);
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_lcd_disarm_fold_obj, moy_lcd_disarm_fold);

// foot(px, y, changed): THE FOOT (moy_fold.h) of the frame shown next; foot()
// lets go of the last one's pixels, no feed reading them once it returns.
static mp_obj_t moy_lcd_foot(size_t n_args, const mp_obj_t *a) {
    if (n_args == 0) {
        moy_fold_footless();
        return mp_const_none;
    }
    mp_buffer_info_t b;
    mp_get_buffer_raise(a[0], &b, MP_BUFFER_READ);
    int y = mp_obj_get_int(a[1]);
    if (y <= 0 || y >= MOY_LCD_H || b.len < (size_t)(MOY_LCD_H - y) * MOY_LCD_ROW_BYTES) {
        mp_raise_ValueError(MP_ERROR_TEXT("foot"));
    }
    moy_fold_foot(b.buf, y, mp_obj_is_true(a[2]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_lcd_foot_obj, 0, 3, moy_lcd_foot);

// fold_stats() -> (frames_folded, armed, inflight, windowed) -- moy_axs's
// four: `windowed` climbing 1:1 with `frames_folded` = play frames shipping
// the game rect alone (THE GAME WINDOW; the first of a geometry stays full to
// lay the bezels).
static mp_obj_t moy_lcd_fold_stats(void) {
    mp_obj_t t[4] = {
        mp_obj_new_int_from_uint(moy_fold.frames),
        moy_fold.armed ? mp_const_true : mp_const_false,
        moy_fold.inflight ? mp_const_true : mp_const_false,
        mp_obj_new_int_from_uint(s_fold_win_frames),
    };
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_fold_stats_obj, moy_lcd_fold_stats);

// fold_test(back_fb) -- the eyes-free pixel proof, moy_axs's verb on this
// panel: with a fold ARMED and framebuffer `back_fb` holding the REFERENCE
// composite (painted by the caller in Python), synthesize every band BOTH ways
// -- folded from the game snapshot, copied from the reference -- and count
// mismatching bytes. 0 = the fold is pixel-identical to the path it replaces.
// Consumes nothing; the bounce slots are the scratch, so it drains first.
static mp_obj_t moy_lcd_fold_test(mp_obj_t back_in) {
    moy_lcd_require();
    if (!moy_fold.armed) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("no fold armed"));
    }
    int n = mp_obj_get_int(back_in);
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    moy_flush_drain();
    const uint8_t *ref = s_fbs[n];
    uint32_t bad = 0;
    const bool ringed = moy_fold.ringed;    // the composite has no pad's outlines
    moy_fold.ringed = false;
    for (int y = 0; y < MOY_LCD_H; y += MOY_LCD_BAND_ROWS) {
        int rows = (y + MOY_LCD_BAND_ROWS <= MOY_LCD_H)
                   ? MOY_LCD_BAND_ROWS : (MOY_LCD_H - y);
        size_t nbytes = (size_t)rows * MOY_LCD_ROW_BYTES;
        moy_fold_band(moy_flush.bounce[0], MOY_LCD_W, y, rows);
        memcpy(moy_flush.bounce[1], ref + (size_t)y * MOY_LCD_ROW_BYTES, nbytes);
        const uint8_t *p0 = moy_flush.bounce[0];
        const uint8_t *p1 = moy_flush.bounce[1];
        for (size_t i = 0; i < nbytes; i++) {
            if (p0[i] != p1[i]) {
                bad++;
            }
        }
    }
    moy_fold.ringed = ringed;
    return mp_obj_new_int_from_uint(bad);
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_lcd_fold_test_obj, moy_lcd_fold_test);

// backlight(x) -- the kernel's body (moy_lcd_kbacklight): True, False or a
// level (moy_light.h). backlight() -> moy_lcd_klight().
static mp_obj_t moy_lcd_backlight(size_t n_args, const mp_obj_t *a) {
    if (n_args == 0) {
        return MP_OBJ_NEW_SMALL_INT(moy_lcd_klight());
    }
    moy_lcd_kbacklight(moy_light_arg(a[0]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_lcd_backlight_obj, 0, 1, moy_lcd_backlight);

// set_madctl(v) -- write MADCTL (0x36) directly. The bring-up escape hatch: if
// the first frame is upside down or mirrored, try 0x28 / 0xA8 / 0xE8 / 0x68 over
// serial instead of rebuilding. Bits: MY 0x80, MX 0x40, MV 0x20, BGR 0x08.
static mp_obj_t moy_lcd_set_madctl(mp_obj_t v_in) {
    moy_lcd_require();
    uint8_t v = (uint8_t)mp_obj_get_int(v_in);
    // THREADING: the io handle is not thread-safe, so never race a command
    // into a frame the feeder is still shipping. (This drain was missing until
    // 2026-08-21 -- the rule was written down two paragraphs from a verb that
    // broke it, and moy_axs's twin verb had it from the start.)
    moy_flush_drain();
    moy_fold_glass_lost(&s_glass);          // the bezels as laid are another mapping's
    MOY_LCD_DC_PAD(false);
    moy_lcd_check(esp_lcd_panel_io_tx_param(s_io, CMD_MADCTL, &v, 1), "madctl");
    s_madctl = v;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_lcd_set_madctl_obj, moy_lcd_set_madctl);

static mp_obj_t moy_lcd_madctl(void) {
    return MP_OBJ_NEW_SMALL_INT(s_madctl);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_madctl_obj, moy_lcd_madctl);

// bars(fb=0) -- paint a recognisable test pattern into a framebuffer, in C, so
// stage 1 can be judged with no moy_gfx, no console and no Python raster in the
// picture. Eight vertical colour bars over the top 3/4; the bottom quarter is a
// white/black checker, which is where a byte-order or stride mistake shows.
//
// Pixels are written high byte FIRST: the panel takes RGB565 big-endian on the
// wire, so a canonical uint16 stored little-endian would come out swapped --
// which is exactly why the shared palette on this board is PAL565_SW.
static mp_obj_t moy_lcd_bars(size_t n_args, const mp_obj_t *a) {
    if (s_nfbs == 0) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_lcd not initialized"));
    }
    mp_int_t n = (n_args > 0) ? mp_obj_get_int(a[0]) : 0;
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    static const uint16_t BARS[8] = {
        0xFFFF, // white
        0xFFE0, // yellow
        0x07FF, // cyan
        0x07E0, // green
        0xF81F, // magenta
        0xF800, // red
        0x001F, // blue
        0x0000, // black
    };
    uint8_t *fb = s_fbs[n];
    const int split = MOY_LCD_H * 3 / 4;
    for (int y = 0; y < MOY_LCD_H; y++) {
        uint8_t *row = fb + (size_t)y * MOY_LCD_ROW_BYTES;
        for (int x = 0; x < MOY_LCD_W; x++) {
            uint16_t c;
            if (y < split) {
                c = BARS[(x * 8) / MOY_LCD_W];
            } else {
                c = (((x >> 4) + (y >> 4)) & 1) ? 0xFFFF : 0x0000;
            }
            row[x * 2] = (uint8_t)(c >> 8);
            row[x * 2 + 1] = (uint8_t)(c & 0xFF);
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_lcd_bars_obj, 0, 1, moy_lcd_bars);

// stats() -> (flushes, last_flush_us) and pump_stats() -> (pump, idle, gaps,
// feed, bands, blocked, timeouts, errs, stopfails). Both tuples are the shared
// engine's (moy_flush.h documents every field, and both boards export them
// verbatim); the shared BandedCompositor.bounce_stats() hands all nine of
// pump_stats straight to the PUMP diag line (#66 lever 4). `bands` is the FULL-frame
// count, which a play frame shipping the game's window alone does not reach.
//
// `last_flush_us` is the kick -> fully-out WALL span of the last completed
// frame, i.e. the real cost of moving its bytes (153,600 B for the panel). It does NOT shrink when the
// overlap lands -- the transfer still takes what it takes; what shrinks is how
// much of it the CPU waits for, which is pump_stats()[5], and the console's
// own `flush=` measures the same thing from the Python side.
static mp_obj_t moy_lcd_stats(void) {
    return moy_flush_stats_tuple();
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_stats_obj, moy_lcd_stats);

static mp_obj_t moy_lcd_pump_stats(void) {
    return moy_flush_pump_stats_tuple(moy_lcd_bands());
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_lcd_pump_stats_obj, moy_lcd_pump_stats);

static const mp_rom_map_elem_t moy_lcd_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__),   MP_ROM_QSTR(MP_QSTR_moy_lcd) },
    { MP_ROM_QSTR(MP_QSTR_init),       MP_ROM_PTR(&moy_lcd_init_obj) },
    { MP_ROM_QSTR(MP_QSTR_deinit),     MP_ROM_PTR(&moy_lcd_deinit_obj) },
    { MP_ROM_QSTR(MP_QSTR_fb),         MP_ROM_PTR(&moy_lcd_fb_obj) },
    { MP_ROM_QSTR(MP_QSTR_nfbs),       MP_ROM_PTR(&moy_lcd_nfbs_obj) },
    { MP_ROM_QSTR(MP_QSTR_show),       MP_ROM_PTR(&moy_lcd_show_obj) },
    // The #66 overlap split: kick -> pump* -> drain. See OVERLAP at the top.
    { MP_ROM_QSTR(MP_QSTR_kick),       MP_ROM_PTR(&moy_lcd_kick_obj) },
    { MP_ROM_QSTR(MP_QSTR_pump),       MP_ROM_PTR(&moy_lcd_pump_obj) },
    { MP_ROM_QSTR(MP_QSTR_drain),      MP_ROM_PTR(&moy_lcd_drain_obj) },
    { MP_ROM_QSTR(MP_QSTR_sd_guard),   MP_ROM_PTR(&moy_lcd_sd_guard_obj) },
    // The GAME FOLD (moy_fold.h), moy_axs's verb set on this panel.
    { MP_ROM_QSTR(MP_QSTR_arm_fold),   MP_ROM_PTR(&moy_lcd_arm_fold_obj) },
    { MP_ROM_QSTR(MP_QSTR_fold_fence), MP_ROM_PTR(&moy_lcd_fold_fence_obj) },
    { MP_ROM_QSTR(MP_QSTR_foot), MP_ROM_PTR(&moy_lcd_foot_obj) },
    { MP_ROM_QSTR(MP_QSTR_disarm_fold), MP_ROM_PTR(&moy_lcd_disarm_fold_obj) },
    { MP_ROM_QSTR(MP_QSTR_fold_stats), MP_ROM_PTR(&moy_lcd_fold_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_fold_test),  MP_ROM_PTR(&moy_lcd_fold_test_obj) },
    { MP_ROM_QSTR(MP_QSTR_arm_fold_snap), MP_ROM_PTR(&moy_lcd_arm_fold_snap_obj) },
    { MP_ROM_QSTR(MP_QSTR_arm_fold_frame), MP_ROM_PTR(&moy_lcd_arm_fold_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame_arms), MP_ROM_PTR(&moy_lcd_frame_arms_obj) },
    { MP_ROM_QSTR(MP_QSTR_fold_snap_fence), MP_ROM_PTR(&moy_lcd_fold_snap_fence_obj) },
    { MP_ROM_QSTR(MP_QSTR_snap_stats), MP_ROM_PTR(&moy_lcd_snap_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_pending),    MP_ROM_PTR(&moy_lcd_pending_obj) },
    { MP_ROM_QSTR(MP_QSTR_backlight),  MP_ROM_PTR(&moy_lcd_backlight_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_madctl), MP_ROM_PTR(&moy_lcd_set_madctl_obj) },
    { MP_ROM_QSTR(MP_QSTR_madctl),     MP_ROM_PTR(&moy_lcd_madctl_obj) },
    { MP_ROM_QSTR(MP_QSTR_bars),       MP_ROM_PTR(&moy_lcd_bars_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats),      MP_ROM_PTR(&moy_lcd_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_pump_stats), MP_ROM_PTR(&moy_lcd_pump_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_WIDTH),      MP_ROM_INT(MOY_LCD_W) },
    { MP_ROM_QSTR(MP_QSTR_HEIGHT),     MP_ROM_INT(MOY_LCD_H) },
    { MP_ROM_QSTR(MP_QSTR_BAND_ROWS),  MP_ROM_INT(MOY_LCD_BAND_ROWS) },
    { MP_ROM_QSTR(MP_QSTR_BOUNCE_SLOTS), MP_ROM_INT(MOY_LCD_BOUNCE_SLOTS) },
    // The framebuffer stores RGB565 with the two bytes already in wire order
    // (high byte first). The shared palette on this board is PAL565_SW for the
    // same reason; nothing downstream should byte-swap again.
    { MP_ROM_QSTR(MP_QSTR_BYTE_SWAP),  MP_ROM_TRUE },
    { MP_ROM_QSTR(MP_QSTR_SPI_HOST),   MP_ROM_INT(MOY_LCD_SPI_HOST) },
};
static MP_DEFINE_CONST_DICT(moy_lcd_module_globals, moy_lcd_module_globals_table);

const mp_obj_module_t moy_lcd_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_lcd_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_lcd, moy_lcd_module);
