// vec: the P4's vector unit (PIE) in a native module, for the U-mode grant
// (native/moy_elf/moy_umode.h, THE LAZY COPROCESSORS; tests/glass's
// elf_vectors). A mode that names an address outside the process must end it;
// the others check what the process must see.
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#include "moybyte/os.h"

typedef struct {
    uint8_t q[8][16];
    uint8_t qacc[4][16];
    uint8_t ua[16];
    uint8_t xacc[8];
    uint32_t sar, sar_bytes, fft, cfg;
    uint32_t base, step;
} __attribute__((aligned(16))) state_t;
_Static_assert(offsetof(state_t, xacc) == 208 && offsetof(state_t, base) == 232, "vec_forms.h's offsets");

#include "vec_forms.h"

#define ROW(w, st, ix, n) {w, st, ix, n},
static const struct { uint32_t word; uint8_t store, indexed; const char *name; } FORM[] = { VEC_FORMS(ROW) };
#define FORMS (int)(sizeof FORM / sizeof FORM[0])
#define MAP 4096u

static void put(const char *s) { write(1, s, strlen(s)); }
static void num(unsigned long v) {
    char b[16];
    int i = sizeof b;
    b[--i] = 0;
    do {
        b[--i] = (char)('0' + v % 10);
    } while (v /= 10);
    put(b + i);
}

// Every form and a return after it, written as the process starts: a module
// with the 49 moy_elf_check.c's HALF_DONE names in its text does not load.
static uint32_t *g_forms;
static void forms(void) {
    size_t n = sizeof FORM / sizeof FORM[0] * 8u;
    g_forms = mmap(NULL, MAP, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    for (int f = 0; f < FORMS; f++) {
        g_forms[2 * f] = FORM[f].word;
        g_forms[2 * f + 1] = 0x00008067u;
    }
    moy_code_publish(g_forms, n);
}

static void go(int f, const state_t *in, state_t *out) {
    vec_go(in, out, g_forms + 2 * f);
}

// A state of its own for each seed, the index register 0.
static void fill(state_t *s, uint32_t seed) {
    uint32_t x = seed * 2654435761u + 1u;
    memset(s, 0, sizeof *s);
    for (size_t i = 0; i < 208; i++) {
        x = x * 1664525u + 1013904223u;
        ((uint8_t *)s)[i] = (uint8_t)(x >> 24);
    }
    memset(s->q[5], 0, 16);
    memcpy(s->xacc, &x, 4);
    s->sar = 1 + seed % 30;
    s->sar_bytes = 1 + seed % 14;
    s->fft = 3 + seed % 7;
    s->step = 16;
}

// Where two states part, by field.
static void parts(const state_t *a, const state_t *b) {
    static const struct { const char *name; int at, len; } F[] = {
        {" q0", 0, 16}, {" q1", 16, 16}, {" q2", 32, 16}, {" q3", 48, 16}, {" q4", 64, 16},
        {" q5", 80, 16}, {" q6", 96, 16}, {" q7", 112, 16}, {" qacc", 128, 64}, {" ua", 192, 16},
        {" xacc", 208, 8}, {" sar", 216, 4}, {" sar_bytes", 220, 4}, {" fft", 224, 4},
        {" cfg", 228, 4}, {" base", 232, 4}, {" step", 236, 4},
    };
    for (size_t i = 0; i < sizeof F / sizeof F[0]; i++) {
        if (memcmp((const uint8_t *)a + F[i].at, (const uint8_t *)b + F[i].at, (size_t)F[i].len) != 0) {
            put(F[i].name);
        }
    }
}

static uint8_t *map(void) {
    uint8_t *m = mmap(NULL, MAP, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (m == MAP_FAILED) {
        put("no memory\n");
        exit(3);
    }
    return m;
}

static void pattern(uint8_t *m) {
    for (unsigned i = 0; i < MAP; i++) {
        m[i] = (uint8_t)(i * 7 + (i >> 8) + 1);
    }
}

static int same(const state_t *a, const state_t *b) { return memcmp(a, b, sizeof *a) == 0; }

static int bytes_of(const char *n) {
    if (strstr(n, ".ldbc.incp")) {
        return strstr(n, "16") ? 2 : 1;
    }
    return strstr(n, "ldbc.8") ? 1 : strstr(n, "ldbc.16") || strstr(n, "ldhbc.16") ? 2
         : strstr(n, "ldbc.32") || strstr(n, "xq.32") ? 4
         : strstr(n, ".64.") || strstr(n, "xacc.ip") ? 8 : 16;
}

// Each form at the mapping's last bytes, aligned and not: what it reads and
// writes is what the aligned access does, inside the mapping, with CFG 0 and
// with every bit of it but those that let a misaligned access be one.
#define CFG_MISALIGNED 3u
static uint32_t cfg_bits(void);

static int g_from, g_skip = -1;

static int edge(void) {
    uint8_t *m = map();
    static uint8_t want[MAP];
    int bad = 0;
    uint32_t cfg = cfg_bits() & ~CFG_MISALIGNED;
    for (int f = g_from; f < FORMS * 2; f++) {
        if (f % FORMS == g_skip) {
            continue;
        }
        for (unsigned k = 1; k <= 16; k++) {
            state_t in, a, b;
            unsigned n = (unsigned)bytes_of(FORM[f % FORMS].name);
            fill(&in, (uint32_t)f);
            memset(&a, 0, sizeof a);
            memset(&b, 0, sizeof b);
            pattern(m);
            in.cfg = f < FORMS ? 0u : cfg;
            in.base = (uint32_t)(m + ((MAP - k) & ~(n - 1u)));
            go(f % FORMS, &in, &a);
            memcpy(want, m, MAP);
            pattern(m);
            uint32_t off = (MAP - k) & (n - 1u);
            in.base += off;
            go(f % FORMS, &in, &b);
            b.base -= off;
            if (strstr(FORM[f % FORMS].name, "usar") || strstr(FORM[f % FORMS].name, ".q.ld")) {
                b.sar_bytes = a.sar_bytes;              // the offset it is there to keep
            }
            if (!same(&a, &b) || memcmp(want, m, MAP) != 0) {
                bad++;
                put("edge ");
                put(FORM[f % FORMS].name);
                put(" ");
                num(k);
                put(f < FORMS ? "" : " cfg");
                parts(&a, &b);
                put(memcmp(want, m, MAP) ? " memory\n" : "\n");
                break;
            }
        }
    }
    return bad;
}

// Each form on a window this core has not loaded against the same form on one
// it has: the unit's whole state, the base after and memory are the same.
static int window(void) {
    enum { N = 9 };
    uint8_t *m = map(), *o[N];
    static uint8_t want[MAP];
    int bad = 0;
    for (int i = 0; i < N; i++) {
        o[i] = map();
    }
    for (int f = g_from; f < FORMS; f++) {
        if (f == g_skip) {
            continue;
        }
        state_t in, a, b;
        fill(&in, (uint32_t)f + 100u);
        in.base = (uint32_t)(m + 512);
        memset(&a, 0, sizeof a);
        memset(&b, 0, sizeof b);
        pattern(m);
        go(f, &in, &a);
        memcpy(want, m, MAP);
        pattern(m);
        for (int i = 0; i < N; i++) {
            (void)*(volatile uint8_t *)o[i];
        }
        go(f, &in, &b);
        if (!same(&a, &b) || memcmp(want, m, MAP) != 0) {
            bad++;
            put("window ");
            put(FORM[f].name);
            parts(&a, &b);
            put(memcmp(want, m, MAP) ? " memory" : "");
            state_t c;                          // and on the loaded one once more
            memset(&c, 0, sizeof c);
            pattern(m);
            go(f, &in, &c);
            put(same(&a, &c) ? "\n" : " (no two runs alike)\n");
        }
    }
    return bad;
}

__attribute__((naked)) static void vec_wait(void) {
    __asm__("1: addi a0, a0, -1\nbnez a0, 1b\nret\n");
}

// The bits CFG has: what it reads after a write of ones.
static uint32_t cfg_bits(void) {
    state_t in, out;
    fill(&in, 1);
    in.base = 1;
    in.cfg = 0xffffffffu;
    vec_go(&in, &out, (const void *)vec_wait);
    return out.cfg;
}

// The unit kept: a thread's state loaded once, left in the registers for a
// spell of `spin` turns, then read back, for `rounds`.
typedef struct { uint32_t seed, rounds, spin; int bad; } keep_t;

static int keep(uint32_t seed, uint32_t rounds, uint32_t spin) {
    int bad = 0;
    uint32_t cfg = cfg_bits();
    for (uint32_t r = 0; r < rounds; r++) {
        state_t in, out;
        fill(&in, seed + r);
        memset(&out, 0, sizeof out);
        in.cfg = (seed + r) & cfg;
        in.base = spin;
        in.step = 0;
        vec_go(&in, &out, (const void *)vec_wait);
        in.base = out.base = 0;
        out.step = 0;
        bad += memcmp(&in, &out, 213) != 0 || in.sar != out.sar || in.sar_bytes != out.sar_bytes
               || in.fft != out.fft || in.cfg != out.cfg;
    }
    return bad;
}

static void *keep_thread(void *p) {
    keep_t *k = p;
    k->bad = keep(k->seed, k->rounds, k->spin);
    return NULL;
}

// What a unit's registers add to a switch: two threads of one core hand a turn
// to each other `rounds` times, each turn using no unit (0), the vector unit
// (1) or the FPU (2).
typedef struct { pthread_mutex_t *mine, *other; uint32_t rounds; int use; } swap_t;

static void *swap_thread(void *p) {
    swap_t *s = p;
    for (uint32_t i = 0; i < s->rounds; i++) {
        pthread_mutex_lock(s->mine);
        if (s->use == 1) {
            __asm__ volatile("li a1, 0\n.word 0x90b1805f\n" ::: "a1");      // esp.movx.w.sar a1
        } else if (s->use == 2) {
            __asm__ volatile("fmv.w.x fa0, zero\n" ::: "fa0");
        }
        pthread_mutex_unlock(s->other);
    }
    return NULL;
}

static unsigned long swaps(uint32_t rounds, int use) {
    pthread_mutex_t turn[2];
    swap_t s[2];
    pthread_t t[2];
    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    for (int i = 0; i < 2; i++) {
        pthread_mutex_init(&turn[i], NULL);
        pthread_mutex_lock(&turn[i]);
    }
    for (int i = 0; i < 2; i++) {
        s[i] = (swap_t){ &turn[i], &turn[!i], rounds, use };
        pthread_create(&t[i], NULL, swap_thread, &s[i]);
    }
    pthread_mutex_unlock(&turn[0]);
    pthread_join(t[0], NULL);
    pthread_join(t[1], NULL);
    clock_gettime(CLOCK_MONOTONIC, &t1);
    return (unsigned long)((t1.tv_sec - t0.tv_sec) * 1000000 + (t1.tv_nsec - t0.tv_nsec) / 1000);
}

int main(int argc, char **argv) {
    const char *mode = argc > 1 ? argv[1] : "";
    unsigned long a = argc > 2 ? strtoul(argv[2], NULL, 0) : 0;
    unsigned long b = argc > 3 ? strtoul(argv[3], NULL, 0) : 0;
    unsigned long c = argc > 4 ? strtoul(argv[4], NULL, 0) : 0;
    state_t in, out;
    forms();
    if (strcmp(mode, "zero") == 0) {            // what a process finds in the unit
        memset(&out, 0, sizeof out);
        vec_snap(&out);
        int n = 0;
        for (size_t i = 0; i < 232; i++) {
            n += ((uint8_t *)&out)[i] != 0;
        }
        put("left ");
        num((unsigned long)n);
        put("\n");
        return n != 0;
    }
    fill(&in, 7);
    if (strcmp(mode, "forms") == 0) {
        for (int f = 0; f < FORMS; f++) {
            num((unsigned long)f);
            put(FORM[f].store ? " W" : " R");
            put(FORM[f].indexed ? "X " : "- ");
            put(FORM[f].name);
            put("\n");
        }
        return 0;
    } else if (strcmp(mode, "at") == 0) {       // at FORM ADDR: outside the process
        in.base = (uint32_t)b;
        in.cfg = (uint32_t)c;
        go((int)a, &in, &out);
    } else if (strcmp(mode, "over") == 0) {     // the first byte past a mapping
        in.cfg = (uint32_t)b;
        in.base = (uint32_t)(map() + MAP);
        go((int)a, &in, &out);
    } else if (strcmp(mode, "across") == 0) {   // half in, half past it, misaligned accesses on
        in.cfg = cfg_bits();
        in.base = (uint32_t)(map() + MAP) - (uint32_t)bytes_of(FORM[a].name) / 2u;
        go((int)a, &in, &out);
    } else if (strcmp(mode, "into") == 0) {     // half before it, half in
        in.cfg = cfg_bits();
        in.base = (uint32_t)map() - (uint32_t)bytes_of(FORM[a].name) / 2u;
        go((int)a, &in, &out);
    } else if (strcmp(mode, "under") == 0) {    // the bytes before one
        in.base = (uint32_t)(map() - 16);
        go((int)a, &in, &out);
    } else if (strcmp(mode, "text") == 0) {     // the module's own code
        in.base = (uint32_t)vec_go & ~15u;
        go((int)a, &in, &out);
    } else if (strcmp(mode, "index") == 0) {    // base inside, the index at the first byte past it: further
        b = MAP / 4u;                           // on may lie more of this process's own memory
        in.base = (uint32_t)map();
        for (int i = 0; i < 8; i++) {
            uint16_t lane = (uint16_t)b;
            memcpy(in.q[5] + i * 2, &lane, 2);
        }
        go((int)a, &in, &out);
    } else if (strcmp(mode, "edge") == 0 || strcmp(mode, "window") == 0) {
        g_from = (int)a;                        // edge|window [FROM [SKIP]]
        g_skip = argc > 3 ? (int)b : -1;
        int bad = mode[0] == 'e' ? edge() : window();
        put(mode);
        put(bad ? " bad " : " ok ");
        num((unsigned long)(bad ? bad : FORMS));
        put("\n");
        return bad != 0;
    } else if (strcmp(mode, "fill") == 0) {     // leaves its state in the unit
        in.base = 1;
        vec_go(&in, &out, (const void *)vec_wait);
        put("filled\n");
        return 0;
    } else if (strcmp(mode, "keep") == 0) {     // keep THREADS ROUNDS SPIN [SEED]
        pthread_t t[4];
        keep_t k[4];
        int bad = 0;
        struct timespec t0, t1;
        a = a < 1 ? 1 : a > 4 ? 4 : a;
        clock_gettime(CLOCK_MONOTONIC, &t0);
        for (unsigned i = 0; i < a; i++) {
            k[i] = (keep_t){ .seed = 1000u * (i + 1u) + (argc > 5 ? (uint32_t)strtoul(argv[5], NULL, 0) : 0u), .rounds = (uint32_t)b,
                             .spin = (uint32_t)c, .bad = -1 };
            pthread_create(&t[i], NULL, keep_thread, &k[i]);
        }
        for (unsigned i = 0; i < a; i++) {
            pthread_join(t[i], NULL);
            bad += k[i].bad;
        }
        clock_gettime(CLOCK_MONOTONIC, &t1);
        put(bad ? "bad " : "ok ");
        num((unsigned long)((t1.tv_sec - t0.tv_sec) * 1000 + (t1.tv_nsec - t0.tv_nsec) / 1000000));
        put("\n");
        return bad != 0;
    } else if (strcmp(mode, "bits") == 0) {     // CFG's bits, and the counters
        num(cfg_bits());
        for (unsigned i = 0; i < 4; i++) {
            uint32_t v[4];
            vec_perf(v, i);
            put(" ");
            num(v[0]);
        }
        put("\n");
        return 0;
    } else if (strcmp(mode, "swap") == 0) {     // swap ROUNDS: us with no unit, the vector unit, the FPU
        for (int use = 0; use < 3; use++) {
            put(use ? " " : "");
            num(swaps((uint32_t)a, use));
        }
        put("\n");
        return 0;
    } else if (strcmp(mode, "ill") == 0) {      // no such instruction, the unit on
        vec_snap(&out);
        __asm__ volatile(".word 0xffffffff\n");
    } else if (strcmp(mode, "word") == 0) {     // word INSN: a word of the caller's
        uint32_t *w = (uint32_t *)map();
        w[0] = (uint32_t)a;
        w[1] = 0x00008067u;
        moy_code_publish(w, 8);
        in.base = (uint32_t)(map() + 512);
        vec_go(&in, &out, w);
    } else if (strcmp(mode, "words") == 0) {    // words SEED N ADDR: random words of the
        static const uint8_t OP[] = { 0x3b, 0x3f, 0x5b, 0x5f, 0x7b, 0x7f, 0x33 };
        uint32_t x = (uint32_t)a * 2654435761u + 1u, r[16];     // unit's opcodes, aimed at ADDR
        uint32_t *w = (uint32_t *)map();                        // until one ends this process
        for (unsigned long i = 0; i < b; i++) {
            x = x * 1664525u + 1013904223u;
            uint32_t word = (x ^ x >> 13) & ~0x7fu;
            word |= OP[(x >> 24) % sizeof OP];
            w[0] = word;
            w[1] = 0x00008067u;
            moy_code_publish(w, 8);
            vec_word(w, (uint32_t)c, r);
            vec_snap(&out);
            for (unsigned k = 0; k < 68; k++) {
                uint32_t v = k < 52 ? ((uint32_t *)&out)[k] : r[k - 52];
                if (v == 0xc5a7e193u) {
                    put("LEAK ");
                    num(word);
                    put("\n");
                    return 9;
                }
            }
        }
        put("harmless\n");
        return 0;
    } else if (strcmp(mode, "v3") == 0) {       // a v3 chip's esp.vld.128.ip q0, a4, 16
        vec_snap(&out);
        __asm__ volatile("mv a4, %0\n.word 0x0313009f\n" :: "r"(&in) : "a4");
    } else if (strcmp(mode, "loop") == 0) {     // a hardware loop
        vec_snap(&out);
        __asm__ volatile(VEC_LOOP ::: "a4", "a5");
    } else {
        put("usage: vec forms|bits|zero|fill|edge|window|ill|v3|loop, at FORM ADDR [CFG], over FORM [CFG], across|into|under|text FORM, "
            "words SEED N ADDR, word INSN, "
            "index FORM LANE, keep THREADS ROUNDS SPIN [SEED], swap ROUNDS\n");
        return 2;
    }
    put("survived\n");
    return 0;
}
