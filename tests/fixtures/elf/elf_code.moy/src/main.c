// code: a module that makes code and runs it (native/moy_elf/README.md, Code a
// module makes), on a P4 and on an ESP32-S3.
//
//   rounds N   a function rewritten in place, published and called, N times
//   fill V     a mapping full of functions that answer V, published whole, each
//              called; the process ends with the mapping still its own
//   wait V     fill, then its functions called until a Ctrl-C
//   ranges     1 for each range the calls are to refuse or take that they do
//   die        published code, called, then a store to address 0
#include <errno.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#include "moybyte/os.h"

#define CODE_LEN 65536u
#define EACH 64u                // a function every so many bytes: a cache line's

// A function that answers v, 0 to 2047, in two words.
#if defined(__xtensa__)
#define CODE_0(v) 0x22004136u                       // entry a1, 32; movi a2, v; retw.n
#define CODE_1(v) (0xf01d00a0u | (uint32_t)(v) >> 8 | ((uint32_t)(v) & 255u) << 8)
#else
#define CODE_0(v) (((uint32_t)(v) << 20) | 0x513u)  // addi a0, zero, v
#define CODE_1(v) 0x00008067u                       // ret
#endif

typedef int code_fn(void);

static void put(const char *s) {
    write(1, s, strlen(s));
}

static char *code_map(void) {
    void *m = mmap(NULL, CODE_LEN, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    return m == MAP_FAILED ? NULL : m;
}

static void code_put(char *at, int v) {
    volatile uint32_t *w = (volatile uint32_t *)(void *)at;
    w[0] = CODE_0(v);
    w[1] = CODE_1(v);
}

static int code_call(const char *at) {
    code_fn *f = (code_fn *)moy_code_entry(at);
    return f != NULL ? f() : -1;
}

static int rounds(char *m, unsigned long n) {
    for (unsigned long i = 0; i < n; i++) {
        char *at = m + i % (CODE_LEN / EACH) * EACH;
        for (int turn = 0; turn < 2; turn++) {
            const int v = (int)((i + (unsigned long)turn) % 2000u);
            code_put(at, v);
            if (moy_code_publish(at, 8) != 0) {
                put("publish refused\n");
                return 1;
            }
            if (code_call(at) != v) {
                put("stale code\n");
                return 1;
            }
        }
    }
    put("ok\n");
    return 0;
}

static int fill(char *m, int v) {
    for (unsigned at = 0; at < CODE_LEN; at += EACH) {
        code_put(m + at, v);
    }
    if (moy_code_publish(m, CODE_LEN) != 0) {
        put("publish refused\n");
        return 1;
    }
    for (unsigned at = 0; at < CODE_LEN; at += EACH) {
        if (code_call(m + at) != v) {
            put("stale code\n");
            return 1;
        }
    }
    put("ok\n");
    return 0;
}

static int refused(int r) {
    const int e = errno;
    errno = 0;
    return r != 0 && e == EINVAL;
}

static int ranges(char *m) {
    static uint32_t own[2];
    const int got[] = {
        moy_code_publish(m, CODE_LEN) == 0 && moy_code_publish(m + CODE_LEN - 8, 8) == 0,
        moy_code_entry(m) != NULL && moy_code_entry(m + CODE_LEN - 1) != NULL,
        refused(moy_code_publish(m + CODE_LEN - 4, 8)),
        refused(moy_code_publish(m - 4, 8)),
        refused(moy_code_publish(m, (size_t)-1)),
        refused(moy_code_publish(own, 8)),
        refused(moy_code_publish(NULL, 8)),
        refused(moy_code_entry(m + CODE_LEN) == NULL),
        refused(moy_code_entry(own) == NULL),
        munmap(m, CODE_LEN) == 0 && refused(moy_code_publish(m, 8)),
        refused(moy_code_entry(m) == NULL),
    };
    for (unsigned i = 0; i < sizeof got / sizeof *got; i++) {
        put(got[i] ? "1" : "0");
    }
    put("\n");
    return 0;
}

int main(int argc, char **argv) {
    const char *mode = argc > 1 ? argv[1] : "";
    const unsigned long n = argc > 2 ? strtoul(argv[2], NULL, 0) : 0;
    char *m = code_map();
    if (m == NULL) {
        put("no mapping\n");
        return 1;
    }
    if (strcmp(mode, "rounds") == 0) {
        return rounds(m, n);
    }
    if (strcmp(mode, "fill") == 0) {
        return fill(m, (int)(n % 2000u));
    }
    if (strcmp(mode, "wait") == 0) {
        for (unsigned at = fill(m, (int)(n % 2000u)) ? CODE_LEN : 0; at < CODE_LEN; at = (at + EACH) % CODE_LEN) {
            code_call(m + at);
            usleep(1000);
        }
        return 1;
    }
    if (strcmp(mode, "ranges") == 0) {
        return ranges(m);
    }
    if (strcmp(mode, "die") == 0) {
        fill(m, 7);
        *(volatile int *)0 = 1;
    }
    put("usage: code rounds N, fill V, wait V, ranges, die\n");
    return 2;
}
