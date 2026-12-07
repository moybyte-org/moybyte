// Moybyte Island: the cold-open film, played from a frame stream. The frames
// are the film viewer's own (docs/design/moy_island_look/index.html), and
// tools/island_film.py renders them into film.idx and film.mfs beside this
// module and documents both files. The frame on screen is the one the cart's
// clock names, so a console that falls behind skips frames, never slows; the
// film loops.
//
// film.mfs is read a CHUNK at a time, as the decoder asks for its bytes: a
// frame is a few hundred bytes of it, and a cut's whole picture a few chunks.
// cfg("at_ms") holds the film at that many milliseconds in, for a test, and
// keeps that frame on the canvas, where a screenshot reads it.

#include <stdint.h>
#include <string.h>

#include "moy_cart.h"

#define W 320
#define H 240
#define PIXELS (W * H)
#define RECORD (PIXELS + 8)     // the longest a frame's record is
#define CHUNK 4096              // a power of two: reads start on its multiples
#define SHOTS 32

#define IDX "film.idx"
#define MFS "film.mfs"
#define LEN(s) ((int32_t)sizeof(s) - 1)

static uint8_t frame[PIXELS];   // the picture, a palette index a pixel
static uint8_t record[RECORD];  // the frame being decoded, inflated
static uint32_t fps, frames;    // frames is 0 with no film to show
static uint32_t shots, first[SHOTS + 1], start[SHOTS];  // each shot's first frame, and its offset in film.mfs
static uint32_t size;           // film.mfs's
static int32_t shown = -1;      // the frame `frame` holds
static int32_t at_ms = -1;
static int bad;                 // the stream did not decode

// -- film.mfs, a chunk at a time ---------------------------------------------

static uint8_t chunk[CHUNK];
static uint32_t chunk_at, chunk_n;  // chunk holds the file's bytes [chunk_at, chunk_at + chunk_n)
static uint32_t pos;                // the next byte's offset
static uint32_t hold;               // bits read from the file and not yet used, low bit first
static int held;

// The next byte; 0 past the end, which the frame's end checks (`size`).
static uint32_t byte(void) {
    uint32_t i = pos - chunk_at;
    if (i >= chunk_n) {
        chunk_at = pos & ~(uint32_t)(CHUNK - 1);
        int32_t n = moy_read(MFS, LEN(MFS), (int32_t)chunk_at, chunk, CHUNK);
        chunk_n = n > 0 ? (uint32_t)n : 0;
        i = pos - chunk_at;
        if (i >= chunk_n) {
            chunk_n = 0;
            pos++;
            return 0;
        }
    }
    pos++;
    return chunk[i];
}

static inline void need(int n) {
    while (held < n) {
        hold |= byte() << held;
        held += 8;
    }
}

static inline uint32_t bits(int n) {
    need(n);
    uint32_t v = hold & ((1u << n) - 1);
    hold >>= n;
    held -= n;
    return v;
}

// -- inflate (RFC 1951) --------------------------------------------------------

#define FAST 9                  // a code this short decodes in one lookup

typedef struct {
    uint16_t fast[1 << FAST];   // length << 9 | symbol for the code a lookup's bits begin with, or 0
    uint16_t count[16];         // codes of each length
    uint16_t symbol[288];       // the symbols in code order
} huff_t;

static huff_t lit, dist, fixed_lit, fixed_dist;
static int fixed_built;

static void build(huff_t *h, const uint8_t *lens, int n) {
    uint16_t offs[16], code = 0;
    memset(h->count, 0, sizeof h->count);
    memset(h->fast, 0, sizeof h->fast);
    for (int i = 0; i < n; i++) {
        h->count[lens[i]]++;
    }
    h->count[0] = 0;
    offs[1] = 0;
    for (int l = 1; l < 15; l++) {
        offs[l + 1] = offs[l] + h->count[l];
    }
    for (int i = 0; i < n; i++) {
        if (lens[i]) {
            h->symbol[offs[lens[i]]++] = (uint16_t)i;
        }
    }
    for (int l = 1, k = 0; l <= FAST; l++) {
        for (int j = 0; j < h->count[l]; j++, k++, code++) {
            uint32_t rev = 0;
            for (int b = 0; b < l; b++) {
                rev |= ((code >> b) & 1u) << (l - 1 - b);
            }
            for (; rev < (1u << FAST); rev += 1u << l) {
                h->fast[rev] = (uint16_t)(l << 9 | h->symbol[k]);
            }
        }
        code <<= 1;
    }
}

static int symbol(const huff_t *h) {
    need(15);
    uint32_t e = h->fast[hold & ((1u << FAST) - 1)];
    if (e) {
        hold >>= e >> 9;
        held -= e >> 9;
        return e & 511;
    }
    int code = 0, first_code = 0, index = 0;    // a longer code, a bit at a time
    for (int l = 1; l <= 15; l++) {
        code |= (hold >> (l - 1)) & 1;
        int count = h->count[l];
        if (code - count < first_code) {
            hold >>= l;
            held -= l;
            return h->symbol[index + (code - first_code)];
        }
        index += count;
        first_code = (first_code + count) << 1;
        code <<= 1;
    }
    bad = 1;
    return 256;
}

static const uint16_t LEN_BASE[29] = { 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
    35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258 };
static const uint8_t LEN_BITS[29] = { 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2,
    3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0 };
static const uint16_t DIST_BASE[30] = { 1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193,
    257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577 };
static const uint8_t DIST_BITS[30] = { 0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6,
    7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13 };
static const uint8_t ORDER[19] = { 16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15 };

// A dynamic block's two codes, read into lit and dist.
static void codes(void) {
    uint8_t lens[320];
    int nlit = (int)bits(5) + 257, ndist = (int)bits(5) + 1, ncode = (int)bits(4) + 4, i = 0;
    memset(lens, 0, 19);
    for (int k = 0; k < ncode; k++) {
        lens[ORDER[k]] = (uint8_t)bits(3);
    }
    build(&lit, lens, 19);
    while (i < nlit + ndist && !bad) {
        int s = symbol(&lit), n = 1;
        uint8_t v = (uint8_t)s;
        if (s == 16) {
            v = i ? lens[i - 1] : 0;
            n = 3 + (int)bits(2);
        } else if (s == 17) {
            v = 0;
            n = 3 + (int)bits(3);
        } else if (s == 18) {
            v = 0;
            n = 11 + (int)bits(7);
        } else if (s > 18) {
            bad = 1;
        }
        if (i + n > nlit + ndist) {
            bad = 1;
            return;
        }
        while (n--) {
            lens[i++] = v;
        }
    }
    build(&dist, lens + nlit, ndist);
    build(&lit, lens, nlit);
}

// The deflate stream at pos, inflated into record; its length.
static uint32_t inflate(void) {
    uint32_t n = 0, last;
    hold = 0;
    held = 0;
    do {
        const huff_t *hl = &lit, *hd = &dist;
        last = bits(1);
        uint32_t type = bits(2);
        if (type == 0) {
            bits(held & 7);
            uint32_t len = bits(16);
            if ((len ^ bits(16)) != 0xffff || n + len > RECORD) {
                bad = 1;
                break;
            }
            while (len--) {
                record[n++] = (uint8_t)bits(8);
            }
            continue;
        }
        if (type == 1) {
            if (!fixed_built) {
                uint8_t lens[288 + 30];
                memset(lens, 8, 144);
                memset(lens + 144, 9, 112);
                memset(lens + 256, 7, 24);
                memset(lens + 280, 8, 8);
                memset(lens + 288, 5, 30);
                build(&fixed_lit, lens, 288);
                build(&fixed_dist, lens + 288, 30);
                fixed_built = 1;
            }
            hl = &fixed_lit;
            hd = &fixed_dist;
        } else if (type == 2) {
            codes();
        } else {
            bad = 1;
        }
        while (!bad) {
            int s = symbol(hl);
            if (s < 256) {
                if (n >= RECORD) {
                    bad = 1;
                    break;
                }
                record[n++] = (uint8_t)s;
                continue;
            }
            if (s == 256) {
                break;
            }
            s -= 257;
            if (s >= 29) {
                bad = 1;
                break;
            }
            uint32_t len = LEN_BASE[s] + bits(LEN_BITS[s]);
            int d = symbol(hd);
            if (d >= 30) {
                bad = 1;
                break;
            }
            uint32_t back = DIST_BASE[d] + bits(DIST_BITS[d]);
            if (back > n || n + len > RECORD) {
                bad = 1;
                break;
            }
            if (back >= len) {
                memcpy(record + n, record + n - back, len);
                n += len;
            } else if (back == 1) {
                memset(record + n, record[n - 1], len);
                n += len;
            } else {
                for (const uint8_t *from = record + n - back; len--;) {
                    record[n++] = *from++;
                }
            }
        }
    } while (!last && !bad);
    pos -= (uint32_t)held >> 3;     // whole bytes read ahead are the next frame's
    if (pos > size) {
        bad = 1;
    }
    return n;
}

// -- a frame -------------------------------------------------------------------

// One LEB128 number of record[*i..n).
static uint32_t number(uint32_t *i, uint32_t n) {
    uint32_t v = 0;
    for (int shift = 0; *i < n && shift < 32; shift += 7) {
        uint8_t b = record[(*i)++];
        v |= (uint32_t)(b & 127) << shift;
        if (!(b & 128)) {
            return v;
        }
    }
    bad = 1;
    return 0;
}

// The frame at pos, drawn over `frame`: runs of changed pixels, each after a
// count of pixels left as they are.
static void decode(void) {
    uint32_t n = inflate(), i = 0, at = 0;
    while (i < n && !bad) {
        uint32_t skip = number(&i, n), run = number(&i, n);
        if (skip > PIXELS - at || run > PIXELS - at - skip || run > n - i) {
            bad = 1;
            return;
        }
        at += skip;
        memcpy(frame + at, record + i, run);
        at += run;
        i += run;
    }
}

// Bring `frame` to film frame f: on from the frame it holds within a shot,
// from the shot's first frame (drawn over nothing) otherwise.
static void show(uint32_t f) {
    uint32_t s = 0;
    while (s + 1 < shots && first[s + 1] <= f) {
        s++;
    }
    if (shown < (int32_t)first[s] || shown > (int32_t)f) {
        shown = (int32_t)first[s] - 1;
        pos = start[s];
    }
    while (shown < (int32_t)f && !bad) {
        shown++;
        if ((uint32_t)shown == first[s]) {
            memset(frame, 0, sizeof frame);
        }
        decode();
    }
}

// -- the index -------------------------------------------------------------------

static uint32_t u16(const uint8_t *p) {
    return p[0] | (uint32_t)p[1] << 8;
}

static uint32_t u32(const uint8_t *p) {
    return u16(p) | u16(p + 2) << 16;
}

// The u32 at `offset` of film.idx; 0 where the file ends first.
static uint32_t idx(uint32_t offset) {
    uint8_t b[4];
    return moy_read(IDX, LEN(IDX), (int32_t)offset, b, 4) == 4 ? u32(b) : 0;
}

static int load(void) {
    uint8_t head[16];
    if (moy_read(IDX, LEN(IDX), 0, head, 16) != 16 || memcmp(head, "MFI1", 4) ||
        u16(head + 4) != W || u16(head + 6) != H) {
        return 0;
    }
    fps = u16(head + 8);
    shots = u16(head + 10);
    uint32_t n = u32(head + 12), offsets = 16 + 4 * shots;
    if (!fps || !n || !shots || shots > SHOTS) {
        return 0;
    }
    for (uint32_t s = 0; s < shots; s++) {
        first[s] = idx(16 + 4 * s);
        if (first[s] >= n || (s ? first[s] <= first[s - 1] : first[s] != 0)) {
            return 0;
        }
        start[s] = idx(offsets + 4 * first[s]);
    }
    first[shots] = n;
    size = idx(offsets + 4 * n);
    return size != 0 ? (int)n : 0;
}

MOY_EXPORT("_init") void init(void) {
    char text[12];
    int32_t n = moy_cfg("at_ms", 5, text, sizeof text);
    if (n > 0 && n <= (int32_t)sizeof text && text[0] >= '0' && text[0] <= '9') {
        at_ms = 0;
        for (int32_t i = 0; i < n && text[i] >= '0' && text[i] <= '9'; i++) {
            at_ms = at_ms * 10 + (text[i] - '0');
        }
    }
    frames = (uint32_t)load();
}

MOY_EXPORT("_update") void update(float dt) {
    (void)dt;
}

MOY_EXPORT("_draw") void draw(void) {
    if (frames && !bad) {
        uint32_t t = (uint32_t)(at_ms >= 0 ? at_ms : moy_time());
        show((uint32_t)((uint64_t)t * fps / 1000 % frames));
    }
    if (!frames || bad) {
        moy_cls(0);
        moy_print("NO FILM", 7, (W - 7 * 8) / 2, H / 2 - 4, 7);
        return;
    }
    moy_blit(frame, 0);
    if (at_ms >= 0) {
        moy_pix(0, 0, -1);      // reading the screen writes the frame into it
    }
}
