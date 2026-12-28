// moy_input's drivers: the T-Deck keyboard and the touch controllers, each
// writing the kernel's input table, never a Python object
// (docs/history/kernel_survival_2026-10.md section 4.2).
//
// A driver's protocol is pure C over moy_i2c_t, so the host runs it against a
// fake bus (runtime/host/moy_input.py's driver bindings, tests/test_tdeck_input.py)
// and a board runs it over the kernel's bus (moy_input_task.c). Pins,
// interrupts and the task itself are the board half, in moy_input_task.c.
//
// TWO SIDES. A driver's PASS runs on a frame's kick or on the input task
// (moy_input_task.c): one bus transaction set, staged into the driver under
// its lock (the keyboard writes its source's latch directly). Its FRAME side
// runs on the VM's task once a frame: the touch takes what the passes staged
// and runs the no-news contract (moy_touch.h).

#ifndef MOY_DRIVERS_H
#define MOY_DRIVERS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_input.h"
#include "moy_touch.h"

#ifdef MOY_ON_BOARD
#include "freertos/FreeRTOS.h"
typedef portMUX_TYPE moy_drv_lock_t;
#define MOY_DRV_LOCK_INIT(l) portMUX_INITIALIZE(l)
#define MOY_DRV_LOCK(l) portENTER_CRITICAL_SAFE(l)
#define MOY_DRV_UNLOCK(l) portEXIT_CRITICAL_SAFE(l)
#else
typedef int moy_drv_lock_t;
#define MOY_DRV_LOCK_INIT(l) ((void)(l))
#define MOY_DRV_LOCK(l) ((void)(l))
#define MOY_DRV_UNLOCK(l) ((void)(l))
#endif

// The bus as a driver sees it: transfers to a 7-bit address, 0 on success.
typedef struct {
    int (*write)(void *ctx, uint8_t addr, const uint8_t *src, size_t n);
    int (*read)(void *ctx, uint8_t addr, uint8_t *dst, size_t n);
    int (*write_read)(void *ctx, uint8_t addr, const uint8_t *src, size_t ns,
                      uint8_t *dst, size_t nd);
    uint32_t (*ms)(void *ctx);          // on the VM's tick clock
    uint32_t (*us)(void *ctx);
    void (*sleep_ms)(void *ctx, uint32_t ms);   // AT LEAST ms: a reset's timing is a floor
    void *ctx;
} moy_i2c_t;

// The scheduler ticks a sleep of `ms` blocks for so that it lasts at least
// that long on a `tick_ms` tick: a delay of n ticks ends at the n-th tick
// interrupt, the first of which can come at once, so it is (n-1, n] ticks.
uint32_t moy_drv_sleep_ticks(uint32_t ms, uint32_t tick_ms);

// -- the T-Deck keyboard: the ESP32-C3 at 0x55 ----------------------------------
//
// ASCII mode: one byte per press edge (shift and sym resolved on the keyboard),
// each a one-shot key, the button it aliases held MOY_KBD_HOLD_MS. Raw mode:
// five bytes of matrix, level state, while a game runs (firmware of 2025-06-12
// or later; an older keyboard answers 0x03 with a stray ASCII byte and stays on
// the ASCII path for the session). The mode flip is queued and applied by the
// pass, which owns the bus: 0x03 into a game, 0x04 and a drain out of it.

#define MOY_KBD_ADDR 0x55
#define MOY_KBD_HOLD_MS 260
#define MOY_KBD_ERR_RUN 10      // consecutive failed reads that mean "gone"
#define MOY_KBD_DRAIN 4

typedef struct {
    moy_input_t *table;
    uint32_t src;
    bool available;
    bool raw_mode;
    bool raw_unsupported;
    bool raw_game;              // raw mode is wanted for games at all
    volatile int8_t want;       // a queued mode: -1 none, 0 ASCII, 1 game
    uint8_t err_run;
    uint32_t held;              // the ASCII latch's buttons
    uint32_t held_until;
    uint32_t raw_held;          // the matrix's last decode
    int32_t raw_key;
    uint8_t raw_bytes[5];
    bool raw_valid;
    uint32_t stat_n, stat_max_us, stat_over5, stat_over20, stat_timeouts;
    bool stat_max_raw;
    bool raw_text;              // the matrix serves a text surface: it types press edges
    int16_t typing;             // the RAW_KEYS entry typed last, while it is down; -1 none
    bool sym_tap;               // Sym is down on a text surface and no other key came with it
    uint8_t raw_fn[5];          // the keys that went down in the FN layer (a Keyboard3's)
    uint32_t raw_arrows;        // the directions its arrows hold
} moy_kbd_t;

// The matrix's modifiers, as (byte, bit), and the two bits a Keyboard3 alone
// sets (moy_kb3.c).
#define KBD_SYM_BYTE 0
#define KBD_SYM_BIT 0x04
#define KBD_MIC_BYTE 0
#define KBD_MIC_BIT 0x40
#define KBD_LSHIFT_BYTE 1
#define KBD_LSHIFT_BIT 0x40
#define KBD_RSHIFT_BYTE 2
#define KBD_RSHIFT_BIT 0x08
#define KBD_ZERO_BIT 0x80       // d0, its 0 key
#define KBD_FN_BYTE 1
#define KBD_FN_BIT 0x80

// The buttons a typed byte fires (an upper-case letter fires its lower case's).
uint32_t moy_kbd_buttons_for_key(int32_t key);
// The pad buttons past A and B a key presses for a game (moy_kbd.c, A PAD'S
// OTHER BUTTONS): 0 for every other key.
uint32_t moy_kbd_pad_for_key(int32_t key);
// Five matrix bytes -> the held buttons and the key the C3 would type (Sym and
// Shift applied; the last match wins).
void moy_kbd_decode_raw(const uint8_t d[5], uint32_t *held, int32_t *key);
// Probe the keyboard; it comes up in ASCII mode.
void moy_kbd_init(moy_kbd_t *k, const moy_i2c_t *bus, moy_input_t *table, uint32_t src);
// A surface asks for its mode, applied by the next pass: the matrix for every
// surface (a text one types its press edges, and sees Mic), ASCII where raw
// is off or the firmware ignores it. `on` is the surface's game mode, which
// the matrix serves either way.
void moy_kbd_game_mode(moy_kbd_t *k, bool on);
void moy_kbd_pass(moy_kbd_t *k, const moy_i2c_t *bus);
// One pass's matrix into the source: its held set, its typing, its key. NULL
// is no news, the last matrix standing.
void moy_kbd_matrix(moy_kbd_t *k, const uint8_t *d);
// For the host's binding: the struct's size, and the matrix table by entry.
size_t moy_kbd_sizeof(void);
int moy_kbd_raw_key(size_t i, uint8_t *byte, uint8_t *bit, uint8_t *key, uint8_t *sym,
                    uint8_t *fn);

// -- touch controllers -----------------------------------------------------------

enum {
    MOY_TOUCH_GT911 = 1,        // status 0x814E, point 0x8150, 16-bit registers
    MOY_TOUCH_GSL3680 = 2,      // RAM-loaded; 8 bytes at 0x80, every read current
    MOY_TOUCH_AXS = 3,          // the AXS15231B bridge: a command, 8 bytes back
    MOY_TOUCH_FT6X36 = 4,       // FocalTech FT6336U and kin: 0x02 on, every read current
};

enum {
    MOY_RAW_NONE = 0,           // no news: the controller had no fresh sample
    MOY_RAW_UP = 1,             // a fresh sample with no finger
    MOY_RAW_POINT = 2,
};

#define MOY_TOUCH_STAGED 3       // reports a long frame keeps (THE STAGE, below)
#define MOY_TOUCH_SAFETY_MS 250  // a gated GT911 still reads at ~4 Hz
#define MOY_GSL_PAGE 129         // a GSL3680 firmware page: its number, then its 32 words
#define MOY_GSL_TRIES 2          // a GSL3680 bring-up whose signature is wrong runs once more
#define MOY_TOUCH_REPROBE 120    // passes between probes of a controller that was not there

typedef struct {
    uint8_t kind;
    uint8_t addr;
    bool available;
    bool yx;                    // a GT911 that lays its point out y then x (the T-Deck's)
    bool clear_first;           // clear the GT911's status before reading the point
    // the GT911's INT gate, counted by the board's ISR
    bool gate;
    volatile uint32_t int_count;
    uint32_t int_last;
    bool int_seen;
    bool touching;
    uint32_t last_read_ms;
    // the GSL3680's firmware, uploaded by moy_gsl_init: MOY_GSL_PAGE-byte pages
    const uint8_t *fw;
    size_t fw_len;
    uint32_t loaded;            // the writes of the last upload, page selects among them
    int8_t init_state;          // 0 idle, 1 upload wanted, 2 running, -1 failed
    uint32_t gsl_werr;          // the last bring-up's failed writes
    uint32_t gsl_sig;           // what 0xB0 answered (0x5A5A5A5A: running)
    bool gsl_sig_read;          // the 0xB0 read itself succeeded
    uint32_t gsl_ms;            // the last bring-up's time, reset to the 0xB0 read
    uint8_t gsl_tries;          // the bring-ups moy_gsl_init ran
    uint16_t reprobe;
    // THE STAGE: the reports the passes leave for the frames, the oldest first,
    // each poll taking one: its contacts in the controller's own space (none:
    // every finger up) and its palm flag. More passes than one run in a long
    // frame. A report where a finger came or went waits its turn, so a press
    // and its release are two frames, the press where it began; one where they
    // only moved takes the place of the last such. Past MOY_TOUCH_STAGED
    // changes in one frame only the release at the end is kept: two whole taps
    // inside one frame are one, the first.
    moy_drv_lock_t lock;
    uint8_t staged;                 // reports waiting
    uint8_t staged_n[MOY_TOUCH_STAGED];
    bool staged_large[MOY_TOUCH_STAGED];
    moy_touch_raw_t staged_raw[MOY_TOUCH_STAGED][MOY_TOUCH_CONTACTS];
    // the frame side
    moy_touch_map_t map;
    moy_touch_held_t held;          // the primary's: the pointer
    moy_touch_set_t set;            // every contact
    uint32_t ptr_id;                // the contact the held point follows, 0 none
    uint32_t set_ms;                // the last fresh report
    int32_t raw_x, raw_y;
    bool has_raw;
    uint8_t fingers;
    // the pass's latency, per transaction set
    uint32_t stat_n, stat_max_us, stat_over5, stat_over20, stat_skipped;
    bool fb_set;                // the first stall of 200 ms or more
    uint8_t fb_phase;           // 0 status, 1 point, 2 clear
    int16_t fb_status;          // -1: the status read itself failed
    uint32_t fb_ms, fb_n;
} moy_touchdev_t;

void moy_touchdev_init(moy_touchdev_t *d, uint8_t kind, uint8_t addr, const moy_touch_map_t *map,
                       bool extrapolate, float damp, int32_t hold_ms);
// Probe the controller (a GT911 also finds which of its two addresses answers;
// a GSL3680 is uploaded by the passes that follow, not here).
void moy_touchdev_probe(moy_touchdev_t *d, const moy_i2c_t *bus);
// The GSL3680's bring-up: reset, upload, start, check, up to MOY_GSL_TRIES
// times. True when it runs.
// `reset(ctx, int_low)` pulses the reset with INT held low and releases INT.
bool moy_gsl_init(moy_touchdev_t *d, const moy_i2c_t *bus,
                  void (*reset)(void *ctx, bool before), void *reset_ctx);
// One pass: the INT gate, one read, the result staged.
void moy_touchdev_pass(moy_touchdev_t *d, const moy_i2c_t *bus);
// The frame: what the passes staged, through the no-news contract.
void moy_touchdev_poll(moy_touchdev_t *d, uint32_t now, moy_touch_pt_t *out);
size_t moy_touchdev_sizeof(void);

// -- the trackball ---------------------------------------------------------------

typedef struct {
    volatile uint32_t counts[4];        // up, down, left, right pulses, from the ISRs
} moy_ball_t;

// The pulses since the last take, into out[4] (up, down, left, right).
void moy_ball_take(moy_ball_t *b, uint32_t out[4]);

// -- the faces: M5Stack's Gamepad3 or Keyboard3 over the Faces Bottom3 ----------
//
// An MCU at MOY_FACE_ADDR on the board's bus, whose register 0xD0 answers its
// model: 0x03 a Gamepad3, 0x02 a Keyboard3 (M5Stack's M5Faces library and the
// Keyboard3's firmware, both MIT). moy_face_probe asks once; each face has its
// own pass and writes its own source, "pad" or "kbd". Its IRQ line goes low
// when a key changes and high again on the read; a board that wires it (the
// i2c0 row's pad_int) gives its level to each pass (`int_low`), and `gate`
// says it does.
//
// THE GAMEPAD3's register 0x00 is its eight buttons, active low (0xFF idle):
// bit 0 up, 1 down, 2 left, 3 right, 4 A, 5 B, 6 Select, 7 Start. The keys
// answer only while the IRQ line is low: with nothing new the face answers
// whatever its transmit buffer last held (the model, a UID byte; measured on
// glass 2026-11-26). So a gated pass reads only while it is low, M5Faces'
// polling mode; an ungated one reads every pass, and a read of 0x00 is
// that stale buffer (V03/V04, M5Faces' Gamepad3::update), never taken. The
// buttons are held on the table's source as the browser's gamepad holds them
// (web_input.GAMEPAD_SOURCE): the d-pad the directions, A `a`, B `b`, Select
// `select`, Start `start`.
//
// THE KEYBOARD3 is asked for its Direct mode (register 0xF0 = 1): a plain
// read takes a frame of MOY_KB3_FRAME bytes where a key changed since the
// last, and zeros where none did. A frame is its length, four groups of two
// bytes (bit 7 changed, bits 4 and 5 the group's number, then the group's ten
// keys, active low: the three rows, and aA, ALT, Enter, SYM and FN) and a byte
// that makes the sum 0. It is the whole keyboard's state, sent once: nothing
// asks for it again (read_frame in moy_kb3.c). Its 35 keys stand where the
// T-Deck's do, so the frame becomes that matrix and moy_kbd.c does the rest.

#define MOY_FACE_ADDR 0x08
#define MOY_FACE_MODEL_REG 0xD0
#define MOY_PAD3_KEY_REG 0x00
#define MOY_PAD3_MODEL 0x03
#define MOY_KB3_MODEL 0x02
#define MOY_KB3_FRAME 10
#define MOY_KB3_SAFETY_MS 250       // its mode is asked and its frame read this often, line or not
#define MOY_KB3_UNASKED 3           // frames in a row with the line high: it is read every pass
#define MOY_KB3_SETTLE_MS 12        // how long a key must be up to be let go

enum {
    MOY_KB3_NONE = 0,               // no key changed
    MOY_KB3_KEYS = 1,
    MOY_KB3_BAD = 2,                // no frame: its length, a group's number or its sum
};

typedef struct {
    moy_kbd_t kbd;                  // the matrix's half (moy_kbd_matrix) and its source
    uint8_t last[5];                // the newest frame as the matrix
    uint8_t out[5];                 // ...and the keys that count as down
    bool going;                     // one is up and has not settled, since
    uint32_t going_ms;
    bool doubt;                     // the last read held no frame
    bool ungated;                   // the line is not to be waited for
    uint8_t unasked;
    uint8_t err_run;                // failed reads in a row
} moy_kb3_t;

typedef struct {
    uint8_t model;                  // the face that answered, 0 none
    uint8_t addr;
    bool gate;                      // the IRQ line is wired
    bool int_low;                   // its level this pass, the board's
    uint32_t last_read_ms;
    uint16_t reprobe;
    moy_input_t *table;
    uint32_t src;                   // the Gamepad3's source
    uint8_t raw;                    // ...the last byte read
    uint8_t chorded;                // ...raw bits a Select chord consumed, still down
    uint32_t reads, errors;
    moy_kb3_t kb;
} moy_face_t;

void moy_face_init(moy_face_t *f, moy_input_t *table, uint32_t pad, uint32_t kbd);
// Which face answers at f->addr; a Keyboard3 is put in its Direct mode.
void moy_face_probe(moy_face_t *f, const moy_i2c_t *bus);
// One pass: the face's, or with none a probe now and then.
void moy_face_pass(moy_face_t *f, const moy_i2c_t *bus);
size_t moy_face_sizeof(void);

void moy_pad3_pass(moy_face_t *f, const moy_i2c_t *bus);
void moy_kb3_start(moy_face_t *f, const moy_i2c_t *bus);
void moy_kb3_pass(moy_face_t *f, const moy_i2c_t *bus);
// A read's bytes: MOY_KB3_NONE, _BAD, or _KEYS with the T-Deck's matrix in `d`,
// which the others leave alone.
int moy_kb3_frame(const uint8_t f[MOY_KB3_FRAME], uint8_t d[5]);

// The byte as the table's held mask (MOY_INPUT_NAMES bits).
uint32_t moy_pad3_buttons(uint8_t raw);
// SELECT IS THE SHIFT of a pad with two face buttons and no shoulders: held,
// A is `x` and B is `y`, and left and right are the shoulders `l` and `r`
// (the router's tab keys) instead of moving, except in a game, which
// keeps its directions (`game`, moy_input_cart_keys); `select` itself stays
// held, so Select+Start is still the Editor's Play. A button Select shifted
// stays consumed until it is let go (`chorded`, the driver's): Select let go
// first leaves B held as nothing, never a fresh `b`. moy_pad3_held is the held
// mask of `raw` under that. The hints show the chords (moy_ui_parts.c's
// MOY_UI_PAD_TABS and MOY_UI_PAD_MORE, this board's mpconfigboard.h).
uint32_t moy_pad3_held(uint8_t raw, bool game, uint8_t *chorded);

// -- the board half (moy_input_task.c) -------------------------------------------

// The board's drivers: a frame's kick runs one pass of them, and the input task
// a few more in a long frame (moy_input_task.c, OWN_MS). Each returns false
// where the board has no such device.
bool moy_input_board_kbd(moy_kbd_t **k);
bool moy_input_board_touch(moy_touchdev_t **d, int32_t w, int32_t h);
bool moy_input_board_ball(moy_ball_t **b, bool *click);
bool moy_input_board_face(moy_face_t **f);
void moy_input_board_kick(void);
// The input task's stack never used so far, in bytes; 0 where there is no task.
uint32_t moy_input_board_stack_free(void);
// The pins the kernel's ISRs hold, which the VM's soft reset must leave alone.
bool moy_input_board_owns_pin(int gpio);

#endif // MOY_DRIVERS_H
