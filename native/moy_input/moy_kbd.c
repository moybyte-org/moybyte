// The T-Deck keyboard's driver. moy_drivers.h has the contract.
//
// THE MATRIX, from the vendor keyboard firmware (examples/Keyboard_ESP32C3's
// `keyboard[col][row]`): five columns, streamed as bytes d0..d4, one bit per row.
//
//   d0: q  w  sym  a   ALT  space  Mic
//   d1: e  s  d    p   x    z      LShift
//   d2: r  g  t    RSh v    c      f
//   d3: u  h  y    Ent b    n      j
//   d4: o  l  i    Bsp $    m      k
//        ^0 ^1 ^2  ^3  ^4   ^5     ^6      <- bit
//
// THE SCHEME (owner call, 2026-08-14): the left thumb steers (W A S D), the
// right fires (L is A, K is B). SPACE is the one alias of A, because space =
// jump is a habit a kid already has; ENTER is `run` and nothing else is; ESC
// is `stop` (ASCII path only). Every other key is a plain letter for
// key()/keyp(), BACKSPACE (0x08) among them.
//
// THE MOVE KEYS (owner call, 2026-10-23): W A S D are the directions on every
// surface where letters do not type -- the home, a list, a grid, a menu, a
// popover, a dialog's rows -- beside the trackball, and there they are no
// letter: the key slot stays empty, so no surface gives them a verb. A text
// surface (`moy_input_text_mode`) types them as letters and presses nothing;
// a game (`moy_input_cart_keys`) gets both, its buttons and its key().
//
// A PAD'S OTHER BUTTONS (SPEC.md 7.3) are keys a game reads beside its own
// letters, set by where they sit on this keyboard (2026-12-21): X and Y the
// two above A and B (O over L, I over K), the shoulders the two beside W (Q
// and E), Select the key left of Enter ($), so Select and Start (Enter, the
// game's when it reads start: runtime/run/cart_api.py) sit side by side as
// on a pad. A game alone gets them (`moy_input_cart_keys`): on the desk the
// letters are verbs.
//
// THE CONSOLE KEY (owner call, 2026-10-18) is Mic: `start`, the Super of every
// other device, in every input mode and never a cart's. In the raw matrix it
// is d0 bit 6. In ASCII mode the C3 sends NOTHING for a bare Mic (its table
// entry is NULL, so the press reads as the idle byte 0x00); Shift+Mic is the
// one ASCII spelling it has, the byte 0xE0 (NULL - 32), and Sym+Mic is '0'.
// A text surface suppresses every alias before this table is consulted, and
// `start` is not an alias.
//
// THE FACES KEYBOARD3 (moy_kb3.c) has this keyboard's keys in these places,
// but Mic's is a 0 and ALT its console key, so its frame becomes this matrix,
// with two bits the T-Deck's never sets: that 0 (d0 bit 7) and FN (d1 bit 7),
// its layer of the coding symbols, the arrows and the page keys. A key keeps
// the layer it went down in until it is let go: FN+K is Up, and FN let go
// first leaves no K behind it.

#include <string.h>

#include "moy_drivers.h"

enum {
    B_LEFT = 1u << 0, B_RIGHT = 1u << 1, B_UP = 1u << 2, B_DOWN = 1u << 3,
    B_A = 1u << 4, B_B = 1u << 5, B_RUN = 1u << 6, B_X = 1u << 8, B_Y = 1u << 9,
    B_STOP = 1u << 10, B_SELECT = 1u << 13, B_START = 1u << 14, B_L = 1u << 16,
    B_R = 1u << 17,
};
#define B_PAD (B_X | B_Y | B_L | B_R | B_SELECT)

#define B_MOVES (B_LEFT | B_RIGHT | B_UP | B_DOWN)

#define KBD_SHIFT_MIC 0xE0      // ASCII mode's Shift+Mic

uint32_t moy_kbd_buttons_for_key(int32_t key) {
    if (key >= 'A' && key <= 'Z') {
        key += 32;
    }
    switch (key) {
        case 'w': return B_UP;
        case 's': return B_DOWN;
        case 'a': return B_LEFT;
        case 'd': return B_RIGHT;
        case 'l': return B_A;
        case ' ': return B_A;
        case 'k': return B_B;
        case 0x0D: return B_RUN;
        case 0x1B: return B_STOP;
        case KBD_SHIFT_MIC: return B_START;
        default: return 0;
    }
}

uint32_t moy_kbd_pad_for_key(int32_t key) {
    if (key >= 'A' && key <= 'Z') {
        key += 32;
    }
    switch (key) {
        case 'o': return B_X;
        case 'i': return B_Y;
        case 'q': return B_L;
        case 'e': return B_R;
        case '$': return B_SELECT;
        default: return 0;
    }
}

// A FN layer entry past ASCII is a key that types no byte (moy_input.h's
// MOY_INPUT_KEY_*, from MOY_INPUT_KEY_LEFT on); an arrow is its direction
// button, as a desk keyboard's is.
#define FN_KEY(key) (uint8_t)(0x80 | ((key) - MOY_INPUT_KEY_LEFT))

// Every key of the matrix the console decodes, as (byte, bit, key, sym, fn):
// the byte the C3 types for it, the one it types with Sym held, and with FN
// (0: the plain key's). The matrix carries the whole keyboard, so a raw-mode surface reads
// the letters, digits and symbols an ASCII-mode one does: the home's verb
// letters (C N Y X F, launcher_layer._VERB_KEY), Search's '/' (Sym+G) and a
// cart's key(). Tested in this order: the last match wins the key slot, so
// BACKSPACE is last and beats any letter held with it. Mic is not here: it is
// a button and no key.
static const uint8_t RAW_KEYS[][5] = {
    {0, 0x02, 'w', '1', '^'}, {1, 0x02, 's', '4', '='}, {0, 0x08, 'a', '*', '|'},
    {1, 0x04, 'd', '5', '\\'}, {4, 0x02, 'l', '"', 0},
    {4, 0x40, 'k', '\'', FN_KEY(MOY_INPUT_KEY_UP)}, {2, 0x01, 'r', '3', '`'},
    {0, 0x01, 'q', '#', '~'}, {1, 0x01, 'e', '2', '&'}, {3, 0x02, 'h', ':', 0},
    {3, 0x40, 'j', ';', 0}, {1, 0x20, 'z', '7', '\t'},
    {1, 0x10, 'x', '8', FN_KEY(MOY_INPUT_KEY_HOME)}, {1, 0x08, 'p', '@', ']'},
    {2, 0x02, 'g', '/', 0}, {2, 0x04, 't', '(', '<'},
    {2, 0x10, 'v', '?', FN_KEY(MOY_INPUT_KEY_PGUP)},
    {2, 0x20, 'c', '9', FN_KEY(MOY_INPUT_KEY_END)}, {2, 0x40, 'f', '6', '%'},
    {3, 0x01, 'u', '_', '{'}, {3, 0x04, 'y', ')', '>'},
    {3, 0x10, 'b', '!', FN_KEY(MOY_INPUT_KEY_PGDN)},
    {3, 0x20, 'n', ',', FN_KEY(MOY_INPUT_KEY_LEFT)}, {4, 0x01, 'o', '+', '['},
    {4, 0x04, 'i', '-', '}'}, {4, 0x10, '$', 0, FN_KEY(MOY_INPUT_KEY_RIGHT)},
    {4, 0x20, 'm', '.', FN_KEY(MOY_INPUT_KEY_DOWN)}, {0, 0x20, ' ', 0, 0}, {3, 0x08, 0x0D, 0, 0},
    {0, KBD_ZERO_BIT, '0', 0x1B, 0}, {4, 0x08, 0x08, 0, 0},
};

#define N_RAW_KEYS (sizeof(RAW_KEYS) / sizeof(RAW_KEYS[0]))

// The code matrix key `i` types in frame `d`: with `fn` its FN layer's, its
// Sym symbol with Sym held, a letter's capital with a Shift held, as the C3's
// ASCII mode types them.
static int32_t key_code(const uint8_t d[5], size_t i, bool fn) {
    const uint8_t *k = RAW_KEYS[i];
    if (fn && k[4]) {
        return k[4] & 0x80 ? MOY_INPUT_KEY_LEFT + (k[4] & 0x7F) : k[4];
    }
    bool sym = (d[KBD_SYM_BYTE] & KBD_SYM_BIT) != 0;
    bool shift = (d[KBD_LSHIFT_BYTE] & KBD_LSHIFT_BIT) || (d[KBD_RSHIFT_BYTE] & KBD_RSHIFT_BIT);
    int32_t c = sym && k[3] ? k[3] : k[2];
    if (shift && c >= 'a' && c <= 'z') {
        c -= 32;                    // the button is the same
    }
    return c;
}

static bool in_fn(const uint8_t fn[5], size_t i) {
    return (fn[RAW_KEYS[i][0]] & RAW_KEYS[i][1]) != 0;
}

static uint32_t arrow_of(int32_t c) {
    switch (c) {
        case MOY_INPUT_KEY_LEFT: return B_LEFT;
        case MOY_INPUT_KEY_RIGHT: return B_RIGHT;
        case MOY_INPUT_KEY_UP: return B_UP;
        case MOY_INPUT_KEY_DOWN: return B_DOWN;
        default: return 0;
    }
}

// Frame `d` decoded, `fn` its keys down in the FN layer: the letters' buttons
// into `held`, the directions of the arrows, which press in text too, and the
// key typed.
static void decode(const uint8_t d[5], const uint8_t fn[5], uint32_t *held, uint32_t *arrows,
                   int32_t *key) {
    uint32_t h = 0, dirs = 0;
    int32_t k = 0;
    for (size_t i = 0; i < N_RAW_KEYS; i++) {
        if (d[RAW_KEYS[i][0]] & RAW_KEYS[i][1]) {
            int32_t c = key_code(d, i, in_fn(fn, i));
            uint32_t arrow = arrow_of(c);
            if (arrow) {
                dirs |= arrow;
                continue;
            }
            k = c;
            h |= moy_kbd_buttons_for_key(c) | moy_kbd_pad_for_key(c);
        }
    }
    if (d[KBD_MIC_BYTE] & KBD_MIC_BIT) {
        h |= B_START;
    }
    *held = h;
    *arrows = dirs;
    *key = k;
}

void moy_kbd_decode_raw(const uint8_t d[5], uint32_t *held, int32_t *key) {
    static const uint8_t NONE[5] = {0};
    uint32_t arrows;
    decode(d, (d[KBD_FN_BYTE] & KBD_FN_BIT) ? d : NONE, held, &arrows, key);
    *held |= arrows;
}

void moy_kbd_init(moy_kbd_t *k, const moy_i2c_t *bus, moy_input_t *table, uint32_t src) {
    memset(k, 0, sizeof(*k));
    k->table = table;
    k->src = src;
    k->raw_game = true;
    k->want = -1;
    k->typing = -1;
    uint8_t b;
    k->available = bus->read(bus->ctx, MOY_KBD_ADDR, &b, 1) == 0;
}

void moy_kbd_game_mode(moy_kbd_t *k, bool on) {
    k->want = on ? 1 : 0;
}

// One read, timed (a 5-byte read at 400 kHz is ~135 us; milliseconds are the
// C3 clock-stretching). A failed read is one stale frame, not a dead keyboard;
// only MOY_KBD_ERR_RUN of them in a row end the session.
static bool timed_read(moy_kbd_t *k, const moy_i2c_t *bus, uint8_t *dst, size_t n) {
    uint32_t t0 = bus->us(bus->ctx);
    if (bus->read(bus->ctx, MOY_KBD_ADDR, dst, n) != 0) {
        k->stat_timeouts++;
        if (++k->err_run >= MOY_KBD_ERR_RUN) {
            k->available = false;
        }
        return false;
    }
    k->err_run = 0;
    uint32_t el = bus->us(bus->ctx) - t0;
    k->stat_n++;
    if (el > k->stat_max_us) {
        k->stat_max_us = el;
        k->stat_max_raw = k->raw_mode;
    }
    if (el >= 5000) {
        k->stat_over5++;
        if (el >= 20000) {
            k->stat_over20++;
        }
    }
    return true;
}

static int32_t read_key(moy_kbd_t *k, const moy_i2c_t *bus) {
    uint8_t b;
    if (!k->available || !timed_read(k, bus, &b, 1)) {
        return 0;
    }
    return b;
}

static void set_mode(moy_kbd_t *k, const moy_i2c_t *bus, bool want) {
    if (want == k->raw_mode) {
        return;
    }
    if (want) {
        static const uint8_t RAW = 0x03;
        k->raw_mode = bus->write(bus->ctx, MOY_KBD_ADDR, &RAW, 1) == 0;
        k->raw_valid = false;
        return;
    }
    static const uint8_t KEY = 0x04;
    bus->write(bus->ctx, MOY_KBD_ADDR, &KEY, 1);
    k->raw_mode = false;
    k->held = 0;
    k->typing = -1;
    moy_input_set_typing(k->table, k->src, 0);
    // The switch drains its own byte: what the C3 holds now was typed while
    // the matrix streamed, before the text surface that asked for ASCII
    // existed, and delivered it is a letter the kid did not type.
    for (int i = 0; i < MOY_KBD_DRAIN; i++) {
        if (read_key(k, bus) == 0) {
            break;
        }
    }
    k->held_until = 0;
}

// A text surface's typing from the matrix: each key down in `d` and up in
// `was` is one typed byte, queued as the C3's ASCII mode queues it (once a
// press). The key typed last is the source's typing level while it stays
// down, which the table repeats (moy_input_set_typing); a carts' key()
// never reads it. An arrow types nothing: it is a button.
static void type_edges(moy_kbd_t *k, const uint8_t was[5], const uint8_t d[5]) {
    for (size_t i = 0; i < N_RAW_KEYS; i++) {
        uint8_t at = RAW_KEYS[i][0];
        uint8_t bit = RAW_KEYS[i][1];
        if ((d[at] & bit) && !(was[at] & bit)) {
            int32_t c = key_code(d, i, in_fn(k->raw_fn, i));
            if (!arrow_of(c)) {
                moy_input_key(k->table, k->src, c);
                k->typing = (int16_t)i;
            }
        }
    }
}

static void typing_level(moy_kbd_t *k, const uint8_t d[5], bool text) {
    int16_t i = k->typing;
    if (!text || i < 0 || !(d[RAW_KEYS[i][0]] & RAW_KEYS[i][1])) {
        k->typing = i = -1;
    }
    moy_input_set_typing(k->table, k->src,
                         i < 0 ? 0 : key_code(d, (size_t)i, in_fn(k->raw_fn, (size_t)i)));
}

// THE SYM TAP (owner, 2026-12-18): on a text surface Sym pressed and let go
// with no other key down in between is Ctrl+Space, the event that asks for
// completion where there is one (the Code tab's list); it types nothing, so
// a surface with none sees no key. Sym held with a key types the key's
// symbol, as before.
static void sym_tap(moy_kbd_t *k, const uint8_t was[5], const uint8_t d[5]) {
    bool now = (d[KBD_SYM_BYTE] & KBD_SYM_BIT) != 0;
    bool before = (was[KBD_SYM_BYTE] & KBD_SYM_BIT) != 0;
    if (now && !before) {
        k->sym_tap = true;
    }
    if ((d[0] & ~KBD_SYM_BIT) | d[1] | d[2] | d[3] | d[4]) {
        k->sym_tap = false;
    }
    if (!now && before && k->sym_tap) {
        k->sym_tap = false;
        moy_input_key(k->table, k->src, MOY_INPUT_EVENT(' ', MOY_INPUT_MOD_CTRL));
    }
}

// What a surface takes of `mask`: a text surface none of the aliases, and the
// console key always; a pad's other buttons a game alone (A PAD'S OTHER
// BUTTONS above).
static uint32_t text_mask(const moy_kbd_t *k, uint32_t mask) {
    if (moy_input_text_mode(k->table)) {
        return mask & B_START;
    }
    return moy_input_cart_keys(k->table) ? mask : mask & ~B_PAD;
}

// The byte `key` puts in the key slot: none for a move key where it only
// moves (THE MOVE KEYS above).
static int32_t slot_key(const moy_kbd_t *k, int32_t key) {
    if (moy_input_text_mode(k->table) || moy_input_cart_keys(k->table)) {
        return key;
    }
    return (moy_kbd_buttons_for_key(key) & B_MOVES) ? 0 : key;
}

// A text surface takes typed bytes, a game the held key: neither inherits the
// other's key.
static bool text_turn(moy_kbd_t *k) {
    bool text = moy_input_text_mode(k->table);
    if (text != k->raw_text) {
        k->raw_text = text;
        k->typing = -1;
        moy_input_set_key(k->table, k->src, 0);
    }
    return text;
}

void moy_kbd_matrix(moy_kbd_t *k, const uint8_t *d) {
    bool text = text_turn(k);
    if (d != NULL && (!k->raw_valid || memcmp(d, k->raw_bytes, 5) != 0)) {
        bool fn = (d[KBD_FN_BYTE] & KBD_FN_BIT) != 0;
        for (int i = 0; i < 5; i++) {
            uint8_t was = k->raw_valid ? k->raw_bytes[i] : 0;
            k->raw_fn[i] = (uint8_t)((k->raw_fn[i] & d[i]) | (fn ? d[i] & ~was : 0));
        }
        if (text && k->raw_valid) {
            type_edges(k, k->raw_bytes, d);
            sym_tap(k, k->raw_bytes, d);
        } else {
            k->sym_tap = false;
        }
        decode(d, k->raw_fn, &k->raw_held, &k->raw_arrows, &k->raw_key);
        memcpy(k->raw_bytes, d, 5);
        k->raw_valid = true;
    }
    if (!text) {
        moy_input_set_key(k->table, k->src, slot_key(k, k->raw_key));
    }
    typing_level(k, k->raw_bytes, text && k->raw_valid);
    // a Shift held is the frame's modifier: with the trackball it selects (`nav`)
    bool shift = k->raw_valid && ((k->raw_bytes[KBD_LSHIFT_BYTE] & KBD_LSHIFT_BIT)
                                  || (k->raw_bytes[KBD_RSHIFT_BYTE] & KBD_RSHIFT_BIT));
    moy_input_set_mods(k->table, k->src, shift ? MOY_INPUT_MOD_SHIFT : 0);
    moy_input_set_mask(k->table, k->src, text_mask(k, k->raw_held) | k->raw_arrows);
}

void moy_kbd_pass(moy_kbd_t *k, const moy_i2c_t *bus) {
    if (!k->available) {
        return;
    }
    if (k->want >= 0) {
        k->want = -1;
        // Every surface reads the matrix, a text one included: it types each
        // key's press edge, and it sees Mic, which ASCII cannot. ASCII is for
        // a keyboard firmware that ignores 0x03, or RAW_GAME_MODE off.
        set_mode(k, bus, k->raw_game && !k->raw_unsupported);
    }
    uint32_t now = bus->ms(bus->ctx);
    if (k->raw_mode) {
        text_turn(k);
        uint8_t d[5];
        bool got = timed_read(k, bus, d, 5);
        // Only a byte no sane chord makes: d0 >= 0x61 is Space and Mic with a
        // letter key, three keys at once, where Mic with one key is an
        // uppercase letter's code (Mic+Q is 'A').
        uint32_t stray = got && (d[1] | d[2] | d[3] | d[4]) == 0 && d[0] >= 0x61
                         && !(k->raw_valid && memcmp(d, k->raw_bytes, 5) == 0)
                         ? moy_kbd_buttons_for_key(d[0]) : 0;
        if (stray) {
            // A printable byte while we asked for the matrix: the firmware
            // ignored 0x03. The session stays on ASCII.
            k->raw_mode = false;
            k->raw_unsupported = true;
            k->typing = -1;
            moy_input_set_typing(k->table, k->src, 0);
            k->held = stray;
            k->held_until = now + MOY_KBD_HOLD_MS;
            if (!(stray & B_START) && slot_key(k, d[0])) {
                moy_input_key(k->table, k->src, d[0]);
            }
            moy_input_set_mask(k->table, k->src, text_mask(k, stray));
            return;
        }
        // A failed read holds the last matrix for this frame: an empty one
        // would release and re-press a held button, which btnp() reads as a
        // second press.
        moy_kbd_matrix(k, got ? d : NULL);
        return;
    }
    int32_t key = read_key(k, bus);
    if (key != 0) {
        k->held = moy_kbd_buttons_for_key(key) | moy_kbd_pad_for_key(key);
        k->held_until = now + MOY_KBD_HOLD_MS;
        if (!(k->held & B_START) && slot_key(k, key)) {
            moy_input_key(k->table, k->src, key);   // the console key is no typed key
        }
    } else if (moy_input_ticks_diff(k->held_until, now) <= 0) {
        k->held = 0;
    }
    moy_input_set_mask(k->table, k->src, text_mask(k, k->held));
}

size_t moy_kbd_sizeof(void) {
    return sizeof(moy_kbd_t);
}

// The matrix table, entry by entry, for the host's tests: 0 past the end.
int moy_kbd_raw_key(size_t i, uint8_t *byte, uint8_t *bit, uint8_t *key, uint8_t *sym,
                    uint8_t *fn) {
    if (i >= sizeof(RAW_KEYS) / sizeof(RAW_KEYS[0])) {
        return 0;
    }
    *byte = RAW_KEYS[i][0];
    *bit = RAW_KEYS[i][1];
    *key = RAW_KEYS[i][2];
    *sym = RAW_KEYS[i][3];
    *fn = RAW_KEYS[i][4];
    return 1;
}
