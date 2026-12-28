// The Faces Keyboard3's driver against a model of the face on a bus that
// fails: keys go down and up at random while reads are refused, lost, or
// answered with a wrong byte, and the face starts again in its own mode.
// Whatever happened, once every key is up and the bus is well the source
// holds nothing, and a key pressed after that is held. ASan and UBSan watch
// the memory. `fuzz_kb3 SEED STEPS SEEDS`.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_drivers.h"

#define CHECK(c) do { if (!(c)) { fprintf(stderr, "fuzz_kb3: %s:%d %s\n", \
                                          __FILE__, __LINE__, #c); abort(); } } while (0)

static uint32_t rng;

static uint32_t next(void) {
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng;
}

// The face: its keys as the frame's four groups (1 up), and what it has sent.
static uint16_t keys[4], sent[4];
static uint8_t frame[MOY_KB3_FRAME];
static bool waiting, faults;
static uint8_t mode;
static uint32_t now;

static void scan(void) {
    if (mode != 1) {
        return;
    }
    uint8_t *p = frame, sum = 0;
    bool diff = false;
    *p++ = MOY_KB3_FRAME;
    for (int g = 0; g < 4; g++) {
        bool c = keys[g] != sent[g];
        diff = diff || c;
        sent[g] = keys[g];
        *p++ = (uint8_t)((c ? 0x80 : 0) | g << 4 | keys[g] >> 8);
        *p++ = (uint8_t)keys[g];
    }
    for (int i = 0; i < MOY_KB3_FRAME - 1; i++) {
        sum = (uint8_t)(sum + frame[i]);
    }
    *p = (uint8_t)-sum;
    waiting = waiting || diff;
}

static int face_write(void *ctx, uint8_t addr, const uint8_t *src, size_t n) {
    (void)ctx;
    CHECK(addr == MOY_FACE_ADDR && n == 2);
    if (faults && next() % 8u == 0) {
        return -1;
    }
    if (src[0] == 0xF0) {
        mode = src[1];
    }
    return 0;
}

static int face_read(void *ctx, uint8_t addr, uint8_t *dst, size_t n) {
    (void)ctx;
    CHECK(addr == MOY_FACE_ADDR && n == MOY_KB3_FRAME);
    if (faults && next() % 8u == 0) {
        waiting = waiting && (next() & 1u);     // refused, its frame lost or not
        return -1;
    }
    if (waiting) {
        memcpy(dst, frame, n);
        waiting = false;
        if (faults && next() % 4u == 0) {
            dst[next() % n] ^= (uint8_t)(1u << next() % 8u);
        }
    } else {
        // in its own mode a key down answers its character, over and over
        bool down = (keys[0] & keys[1] & keys[2]) != 0x3FF;
        memset(dst, mode != 1 && down ? 'a' : 0, n);
    }
    return 0;
}

static int face_write_read(void *ctx, uint8_t addr, const uint8_t *src, size_t ns, uint8_t *dst,
                           size_t nd) {
    (void)ctx;
    CHECK(addr == MOY_FACE_ADDR && ns == 1 && nd == 1);
    if (faults && next() % 8u == 0) {
        return -1;
    }
    dst[0] = src[0] == MOY_FACE_MODEL_REG ? MOY_KB3_MODEL : mode;
    return 0;
}

static uint32_t face_ms(void *ctx) {
    (void)ctx;
    return now & (MOY_INPUT_TICKS_PERIOD - 1u);
}

static uint32_t face_us(void *ctx) {
    return face_ms(ctx) * 1000u;
}

static void face_sleep(void *ctx, uint32_t ms) {
    (void)ctx;
    (void)ms;
}

static const moy_i2c_t bus = {face_write, face_read, face_write_read, face_ms, face_us,
                              face_sleep, NULL};

static uint32_t pass(moy_face_t *f, moy_input_t *t) {
    now += 16;
    scan();
    f->int_low = waiting;
    moy_face_pass(f, &bus);
    moy_input_begin_frame(t, now);
    uint32_t h, p;
    moy_input_masks(t, MOY_INPUT_UNION, &h, &p);
    return h;
}

static void all_up(void) {
    keys[0] = keys[1] = keys[2] = 0x3FF;
    keys[3] = 0x1F;
}

static void start_again(void) {
    mode = 0;
    waiting = false;
    memcpy(sent, keys, sizeof(sent));
}

int main(int argc, char **argv) {
    uint32_t seed = argc > 1 ? (uint32_t)strtoul(argv[1], NULL, 10) : 1;
    int steps = argc > 2 ? atoi(argv[2]) : 2000;
    int seeds = argc > 3 ? atoi(argv[3]) : 1;
    for (int s = 0; s < seeds; s++) {
        rng = seed + (uint32_t)s * 7919u + 1u;
        now = 1000;
        mode = 0;
        waiting = faults = false;
        all_up();
        memcpy(sent, keys, sizeof(sent));
        moy_input_t *t = moy_input_new(MOY_INPUT_BUTTONS);
        CHECK(t != NULL);
        uint32_t pad, kbd;
        CHECK(moy_input_source(t, "pad", 0, &pad) == MOY_INPUT_OK);
        CHECK(moy_input_source(t, "kbd", 0, &kbd) == MOY_INPUT_OK);
        moy_face_t f;
        moy_face_init(&f, t, pad, kbd);
        f.gate = (s & 1) == 0;
        moy_face_probe(&f, &bus);
        CHECK(f.model == MOY_KB3_MODEL && mode == 1);
        for (int i = 0; i < steps; i++) {
            faults = true;
            uint32_t r = next();
            int g = (int)(r >> 8) % 4;
            keys[g] ^= (uint16_t)(1u << (r >> 16) % (g == 3 ? 5u : 10u));
            if (r % 97u == 0) {
                start_again();
            }
            moy_input_set_text_mode(t, r % 5u == 0);
            moy_input_set_cart_keys(t, r % 5u == 1);
            pass(&f, t);
            if (i % 50 == 49) {
                // the last change is every key going up, and it may be lost
                all_up();
                if (next() % 4u == 0) {
                    start_again();
                }
                for (uint32_t k = next() % 6u; k > 0; k--) {
                    pass(&f, t);
                }
                faults = false;
                uint32_t h = 1;
                for (int k = 0; k < 200; k++) {
                    h = pass(&f, t);            // longer than a face that was given up on
                }
                CHECK(f.model == MOY_KB3_MODEL && h == 0);
                CHECK(moy_input_last_key(t) == 0);
                keys[2] &= (uint16_t)~1u;       // Space
                moy_input_set_text_mode(t, false);
                pass(&f, t);
                pass(&f, t);
                CHECK(pass(&f, t) == 1u << 4);  // `a`
            }
        }
        moy_input_free(t);
        // bytes that are no frame: only a true one is taken, and `d` stays
        for (int i = 0; i < steps; i++) {
            uint8_t b[MOY_KB3_FRAME], d[5] = {1, 2, 3, 4, 5}, sum = 0;
            for (size_t k = 0; k < sizeof(b); k++) {
                b[k] = (uint8_t)next();
                sum = (uint8_t)(sum + b[k]);
            }
            if (i & 1) {
                b[0] = MOY_KB3_FRAME;
            }
            if (moy_kb3_frame(b, d) != MOY_KB3_KEYS) {
                CHECK(d[0] == 1 && d[4] == 5);
            } else {
                CHECK(b[0] == MOY_KB3_FRAME && (b[1] & 0x70) == 0 && (b[7] & 0x70) == 0x30);
            }
        }
    }
    return 0;
}
