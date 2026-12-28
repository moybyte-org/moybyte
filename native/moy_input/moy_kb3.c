// moy_kb3: the Faces Keyboard3's frames, which become the T-Deck keyboard's
// matrix (moy_kbd.c); moy_drivers.h has the contract. The registers, the frame
// and the key places are its firmware's (M5Stack, MIT).

#include <string.h>

#include "moy_drivers.h"

#define REG_MODE 0xF0
#define REG_LED 0xF1
#define DIRECT 1
#define FRAME_BITS 10

// The frame's keys, group by group and bit by bit, as the T-Deck's matrix has
// them: (byte << 3 | bit). ALT is Mic, the console key; the 0 in Mic's place
// and FN are the matrix's two bits past the T-Deck's.
#define AT(byte, bit) ((byte) << 3 | (bit))
static const uint8_t MATRIX[3 * FRAME_BITS + 5] = {
    // P O I U Y T R E W Q
    AT(1, 3), AT(4, 0), AT(4, 2), AT(3, 0), AT(3, 2),
    AT(2, 2), AT(2, 0), AT(1, 0), AT(0, 1), AT(0, 0),
    // Del L K J H G F D S A
    AT(4, 3), AT(4, 1), AT(4, 6), AT(3, 6), AT(3, 1),
    AT(2, 1), AT(2, 6), AT(1, 2), AT(1, 1), AT(0, 3),
    // Space $ M N B V C X Z 0
    AT(0, 5), AT(4, 4), AT(4, 5), AT(3, 5), AT(3, 4),
    AT(2, 4), AT(2, 5), AT(1, 4), AT(1, 5), AT(0, 7),
    // aA ALT Enter SYM FN
    AT(1, 6), AT(0, 6), AT(3, 3), AT(0, 2), AT(1, 7),
};

int moy_kb3_frame(const uint8_t f[MOY_KB3_FRAME], uint8_t d[5]) {
    uint8_t sum = 0, any = 0;
    for (int i = 0; i < MOY_KB3_FRAME; i++) {
        sum = (uint8_t)(sum + f[i]);
        any |= f[i];
    }
    if (any == 0) {
        return MOY_KB3_NONE;
    }
    if (f[0] != MOY_KB3_FRAME || sum != 0) {
        return MOY_KB3_BAD;
    }
    uint8_t out[5] = {0};
    for (int g = 0; g < 4; g++) {
        uint8_t hi = f[1 + 2 * g], lo = f[2 + 2 * g];
        // bit 7 says the group changed; the group's number stands in bits 4 and 5
        if ((hi & 0x7C) != g << 4 || (g == 3 && ((hi & 0x03) || (lo & 0xE0)))) {
            return MOY_KB3_BAD;
        }
        uint16_t down = (uint16_t)~((hi & 0x03) << 8 | lo);
        for (int b = 0; b < (g == 3 ? 5 : FRAME_BITS); b++) {
            if (down & (1u << b)) {
                uint8_t at = MATRIX[g * FRAME_BITS + b];
                out[at >> 3] |= (uint8_t)(1u << (at & 7));
            }
        }
    }
    memcpy(d, out, sizeof(out));
    return MOY_KB3_KEYS;
}

static void ask_direct(moy_face_t *f, const moy_i2c_t *bus) {
    static const uint8_t MODE[2] = {REG_MODE, DIRECT};
    bus->write(bus->ctx, f->addr, MODE, sizeof(MODE));
}

void moy_kb3_start(moy_face_t *f, const moy_i2c_t *bus) {
    moy_kb3_t *k = &f->kb;
    moy_input_t *table = k->kbd.table;
    uint32_t src = k->kbd.src;
    memset(k, 0, sizeof(*k));
    k->kbd.table = table;
    k->kbd.src = src;
    k->kbd.want = -1;
    k->kbd.typing = -1;
    k->kbd.raw_mode = true;
    k->kbd.raw_valid = true;            // no key down: the first frame's is a press
    ask_direct(f, bus);
    static const uint8_t DARK[2] = {REG_LED, 0};    // a layer lit before Direct mode
    bus->write(bus->ctx, f->addr, DARK, sizeof(DARK));
}

static void let_go(moy_kb3_t *k) {
    memset(k->last, 0, sizeof(k->last));
    memset(k->out, 0, sizeof(k->out));
    k->going = false;
}

// One read into k->last. A frame is sent once: after a read that failed or a
// frame that is none, one more pass is read, and every key is let go unless
// that one holds a frame; a key still down is back with the next change.
static void read_frame(moy_face_t *f, const moy_i2c_t *bus) {
    moy_kb3_t *k = &f->kb;
    bool asked = !f->gate || f->int_low || k->doubt;
    uint8_t b[MOY_KB3_FRAME];
    f->reads++;
    bool got = bus->read(bus->ctx, f->addr, b, sizeof(b)) == 0;
    int r = got ? moy_kb3_frame(b, k->last) : MOY_KB3_BAD;
    if (r == MOY_KB3_KEYS) {
        k->doubt = false;
        k->unasked = asked ? 0 : (uint8_t)(k->unasked + 1);
        k->ungated = k->ungated || k->unasked >= MOY_KB3_UNASKED;
    } else {
        if (k->doubt) {
            let_go(k);
        }
        k->doubt = r == MOY_KB3_BAD;
    }
    if (r == MOY_KB3_BAD) {
        f->errors++;
        ask_direct(f, bus);             // a face that started again is in its own mode
    }
    k->err_run = got ? 0 : (uint8_t)(k->err_run + 1);
    if (k->err_run >= MOY_KBD_ERR_RUN) {
        let_go(k);
        f->model = 0;
    }
}

void moy_kb3_pass(moy_face_t *f, const moy_i2c_t *bus) {
    moy_kb3_t *k = &f->kb;
    uint32_t now = bus->ms(bus->ctx);
    bool check = moy_input_ticks_diff(now, f->last_read_ms) >= MOY_KB3_SAFETY_MS;
    if (check) {
        f->last_read_ms = now;
        uint8_t reg = REG_MODE, mode;
        if (bus->write_read(bus->ctx, f->addr, &reg, 1, &mode, 1) == 0 && mode != DIRECT) {
            let_go(k);                  // it started again: a key let go since sent nothing
            ask_direct(f, bus);
        }
    }
    if (check || !f->gate || f->int_low || k->doubt || k->ungated) {
        read_frame(f, bus);
    }
    // Direct mode's frames are the bare contacts: a key counts as up once it
    // has been up for MOY_KB3_SETTLE_MS, so a press that bounces is one press.
    uint8_t up = 0;
    for (int i = 0; i < 5; i++) {
        k->out[i] |= k->last[i];
        up |= (uint8_t)(k->out[i] & ~k->last[i]);
    }
    if (up == 0) {
        k->going = false;
    } else if (!k->going) {
        k->going = true;
        k->going_ms = now;
    } else if (moy_input_ticks_diff(now, k->going_ms) >= MOY_KB3_SETTLE_MS) {
        memcpy(k->out, k->last, sizeof(k->out));
        k->going = false;
    }
    moy_kbd_matrix(&k->kbd, k->out);
}
