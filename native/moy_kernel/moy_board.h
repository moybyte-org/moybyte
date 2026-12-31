// moy_board: the board's hardware, read at boot (#278, "pins at boot").
//
// THE PROFILE. A board's hardware is its profile: board.toml's [hardware]
// rows (every named pin of an `os` or `class` row) and its [profile] tables
// (what a driver needs beside its pins: a bus's clock, a touch controller's
// address and mapping, a codec). The image carries its own board's profile,
// generated from board.toml by tools/board_config.py into the staged
// moy_board.gen.h, and moy_board() is the ONE reader: a profile from the
// store plugs in there, and nothing else reads a board's hardware values.
//
// ABSENCE. A device the profile has no row or table for is absent, never 0:
// a pin is GPIO_NUM_NC (-1), a unit -1, a part MOY_BOARD_NONE (0, which no
// part is). A driver reads its values when it comes up and keeps what it
// needs; nothing reads the profile per frame or per band.
//
// WHAT STAYS IN THE BUILD. Whether a driver is compiled in at all: a row's
// pin existing (MOY_HAS_<ROW>_<PIN>, board_config.hw_defines), the panel
// part and the board's own hooks (MOY_LCD_PANEL_*, MOY_LCD_BOARD_HOOKS), the
// input drivers (MOY_INPUT_KBD_TDECK, MOY_INPUT_PAD3, the GSL3680's firmware),
// the mix's output layout (MOY_AUDIO_STEREO, _DAC_MONO) and the task table
// (MOY_INPUT_TASK, MOY_AUDIO_CORE). Those go with one image per chip (#278 §1).
// tests/test_board_profile.py keeps every board's profile complete for what
// its board.toml takes, and every moved value out of its mpconfigboard.h.

#ifndef MOY_BOARD_H
#define MOY_BOARD_H

#include <stdbool.h>
#include <stdint.h>

#define MOY_BOARD_NONE 0

// The speaker's codec, set up over the kernel's bus.
enum {
    MOY_BOARD_CODEC_ES8311 = 1,
    MOY_BOARD_CODEC_AW88298 = 2,
};

// The microphone's ADC, set up over the kernel's bus.
enum {
    MOY_BOARD_ADC_ES7210 = 1,
    MOY_BOARD_ADC_ES8311 = 2,       // the speaker codec's own
};

#define MOY_BOARD_EDGE_BANDS 4      // moy_touch.h's MOY_TOUCH_EDGE_BANDS

// One named pin of a row: board.toml's `pins = {name = gpio}`.
typedef struct {
    const char *row;
    const char *pin;
    int8_t gpio;
} moy_board_pin_t;

typedef struct {
    const moy_board_pin_t *pins;    // every row's named pins
    uint16_t npins;
    // [panel] orientations: the console's screen also turns a quarter from
    // the board's own (moy_kernel_turned, moy_boot.h); false: one orientation.
    bool turns;
    // [panel] flips: its panel scans the other way up too (moy_kernel_flipped).
    bool flips;
    // [profile.bus]: the kernel's I2C bus (moy_bus.h), its pins the i2c0 row's.
    struct {
        int8_t port;                // -1: no kernel bus
        uint32_t hz;
        uint32_t stretch_us;        // 0: the driver's own timeout
    } bus;
    // [profile.card]: what a card needs beside its row's pins (moy_sd.h).
    struct {
        uint32_t ldo_reg;           // 0: no LDO to raise (the P4s' LDO4 register)
    } card;
    // [profile.panel]: moy_lcd's SPI panel, its pins the spi2 row's.
    struct {
        uint32_t pclk_hz;           // 0: no SPI panel
    } panel;
    // [profile.mic]: moy_mic's ADC, its pins the mic row's.
    struct {
        uint8_t adc;                // MOY_BOARD_ADC_*, MOY_BOARD_NONE: none, or a PDM microphone
    } mic;
    // [profile.speaker]: moy_aud_out's I2S output, its pins the speaker row's.
    struct {
        uint8_t codec;              // MOY_BOARD_CODEC_*, MOY_BOARD_NONE for a bare amplifier
        int8_t i2s;                 // the I2S unit, -1: no speaker
        uint32_t rate;              // Hz at the output
        bool mclk_whole;            // a whole MCLK divider (the AW88298's PLL locks on no other)
        bool pa_active_low;         // the amplifier's enable (the speaker row's `pa`) is low-on
    } speaker;
    // [profile.touch]: the touch controller on the kernel's bus (moy_touch.h
    // has what each field means), its pins the i2c0 row's touch_int and
    // touch_rst.
    struct {
        uint8_t kind;               // moy_drivers.h's MOY_TOUCH_*, MOY_BOARD_NONE: no touch
        uint8_t addr;               // 0: the driver's own
        bool swap, flip_x, flip_y;
        bool yx;                    // the controller reports y before x
        bool clear_first;
        bool extrapolate;
        uint16_t hold_ms;           // 0: the driver's own (MOY_TOUCH_HOLD_MS)
        int16_t raw_x0, raw_y0;
        int16_t raw_w, raw_h;       // 0: the glass's
        int16_t edge_w, edge_h;     // 0: no edge bands
        struct {
            uint16_t at[MOY_BOARD_EDGE_BANDS];
            uint16_t gain[MOY_BOARD_EDGE_BANDS];
        } edges[4];
        uint16_t palm_small, palm_large, palm_near;  // palm_large 0: no palm rejection
    } touch;
} moy_board_t;

// The board's profile. The first call loads it; every later one returns it.
const moy_board_t *moy_board(void);

// A row's named pin, or GPIO_NUM_NC (-1) where the profile has no such pin.
int moy_board_pin(const char *row, const char *pin);

#endif // MOY_BOARD_H
