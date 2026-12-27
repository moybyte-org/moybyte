// THE ROOM A CORE STARTS IN (moy_rg.h). The console holds what a module says
// it takes (the manifest's `heap`, runtime/system/cart_modules.py) against
// what is free before it loads; this is what stands behind that figure. Every
// block a chip's module takes while its core starts comes through the
// wrappers here (build.py links with --wrap=malloc,--wrap=calloc): the first
// the console cannot give ends the start where it stands, so no core goes on
// with an address of 0, and the screen says what was wanted and what there
// was, in the words of the console's own notice (native/moy_play/moy_chrome.c's
// moy_chrome_fit_text). A block asked for once the game plays answers NULL to
// its caller, as before.
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moybyte/cart.h"
#include "moy_rg.h"

void *__real_calloc(size_t n, size_t size);
void *__real_malloc(size_t n);

static void (*g_end)(void);             // ends the start, while there is one
static pthread_t g_starter;

// A --room build (build.py) reads the cart's room.txt (room_check.py): the
// start's block to refuse, counted from 1, and, where a second number
// follows, the KB this console's heap gives on top of what is taken as the
// first block is asked for, and an opened_kib of nobody's saying, as on an S3.
#ifdef MOY_RG_ROOM
#include <malloc.h>
static int g_refused = -1, g_heap_kib;
static size_t g_heap_from;

static size_t taken(void) {
    struct mallinfo2 m = mallinfo2();
    return m.uordblks + m.hblkhd;
}

static void room_txt(void) {
    if (g_refused < 0) {
        char at[24] = "";
        moy_read("room.txt", 8, 0, at, sizeof at - 1);
        g_refused = 0;
        sscanf(at, "%d %d", &g_refused, &g_heap_kib);
        g_heap_from = taken();
    }
}

static int past_heap(size_t n) {
    room_txt();
    return g_heap_kib > 0 && taken() + n > g_heap_from + (size_t)g_heap_kib * 1024;
}
#else
#define past_heap(n) 0
#endif

int moy_rg_opened_kib(void) {
    static int kib = -2;
#ifdef MOY_RG_ROOM
    room_txt();
    if (g_heap_kib > 0) {
        return -1;
    }
#endif
    if (kib == -2) {
        char s[12];
        int32_t n = moy_cfg("opened_kib", 10, s, sizeof s - 1);
        s[n > 0 && n < (int32_t)sizeof s ? n : 0] = 0;
        kib = s[0] ? atoi(s) : -1;
    }
    return kib;
}

static size_t g_spare;                  // a block the core may do without
static size_t g_want, g_most;           // the block there was no room for, the largest there was

// The largest block the heap gives, below `n`, to 4 KB.
static size_t largest(size_t n) {
    size_t lo = 0, hi = n;
    while (hi - lo > 4096) {
        size_t mid = lo + (hi - lo) / 2;
        void *p = __real_calloc(1, mid);
        if (p != NULL) {
            free(p);
            lo = mid;
        } else {
            hi = mid;
        }
    }
    return lo;
}

void moy_rg_starting(void (*end)(void)) {
    g_starter = pthread_self();
    g_end = end;
}

void moy_rg_room_spare(size_t n) {
    g_spare = n;
}

static const char *g_refusal;           // the file is none the core plays

_Noreturn void moy_rg_refuse(const char *why) {
    void (*end)(void) = g_end;
    fprintf(stderr, "retro: %s\n", why);
    if (end != NULL && pthread_self() == g_starter) {
        g_end = NULL;
        g_refusal = why;
        end();
    }
    abort();
}

void moy_rg_room_short(size_t n) {
    void (*end)(void) = g_end;
    if (end == NULL || pthread_self() != g_starter) {
        return;
    }
    g_end = NULL;
    g_most = largest(n);
    g_want = n;
    fprintf(stderr, "retro: no memory: %u bytes in one block, the largest free %u\n", (unsigned)n,
            (unsigned)g_most);
    end();
}

// The compiler's own jump: a P4's module links no libc setjmp.
static void *g_home[5];

static __attribute__((noinline, noclone)) void home(void) {
    __builtin_longjmp(g_home, 1);
}

// A PART OF THE GAME THAT CANNOT BE READ (moy_rg.h): the way out of the core.
static void *g_out[5];
static int g_lost;

static __attribute__((noinline, noclone)) void out(void) {
    __builtin_longjmp(g_out, 1);
}

int moy_rg_play(void (*frame)(void)) {
    if (g_lost || __builtin_setjmp(g_out) != 0) {
        return 0;
    }
    frame();
    return 1;
}

static _Noreturn void lost(void) {
    static const char why[] = "The game's file can't be read any more, so the game has stopped. If it is on a "
                              "card, check that the card is in, then open the game again.";
    if (g_end != NULL && pthread_self() == g_starter) {
        moy_rg_refuse(why);
    }
    fprintf(stderr, "retro: the game's file can't be read\n");
    g_refusal = why;
    g_lost = 1;
    out();
    abort();
}

void moy_rg_fetch(const char *name, uint32_t at, void *to, uint32_t n) {
    for (int tries = 0; tries < 2; tries++) {
        int32_t got = moy_read(name, (int32_t)strlen(name), (int32_t)at, to, (int32_t)n);
        if (got == (int32_t)n) {
            return;
        }
    }
    lost();
}

int moy_rg_start(void (*start)(void)) {
    if (__builtin_setjmp(g_home) != 0) {
        return 0;
    }
    moy_rg_starting(home);
    start();
    moy_rg_starting(NULL);
    return 1;
}

// A --room build writes the start's blocks in the run's log too.
#ifdef MOY_RG_ROOM
static int refuse(size_t n) {
    static int count;
    if (g_end == NULL || pthread_self() != g_starter) {
        return 0;
    }
    room_txt();
    fprintf(stderr, "retro: block %d of %u bytes\n", ++count, (unsigned)n);
    return count == g_refused;
}
#else
#define refuse(n) 0
#endif

// ONE WINDOW (moy_rg.h). A block of WINDOW_LEAST or more is the next piece of
// the mapping while it has room, and is never given back.
#ifdef MOY_RG_WINDOW
#include <sys/mman.h>
#define WINDOW_LEAST 16384u
static char *g_window, *g_window_at, *g_window_end;

void __real_free(void *p);

static void *mapped(size_t n) {
    void *p = mmap(NULL, n, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    return p == MAP_FAILED ? NULL : p;
}

void moy_rg_window(size_t n, size_t beside) {
    char *w = mapped(n);
    void *b = w != NULL ? mapped(beside) : NULL;
    if (b != NULL) {
        munmap(b, beside);
        g_window = g_window_at = w;
        g_window_end = w + n;
    } else if (w != NULL) {
        munmap(w, n);
    }
}

static void *taken_block(size_t n, size_t size) {
    size_t room = (n * size + 127u) & ~(size_t)127u;
    if (n * size < WINDOW_LEAST || room > (size_t)(g_window_end - g_window_at)) {
        return __real_calloc(n, size);
    }
    void *p = g_window_at;
    g_window_at += room;
    return p;
}

void __wrap_free(void *p) {
    if (g_window == NULL || (char *)p < g_window || (char *)p >= g_window_end) {
        __real_free(p);
    }
}
#else
#define taken_block __real_calloc
#endif

static void *block(size_t n, size_t size) {
    void *p = refuse(n * size) || past_heap(n * size) ? NULL : taken_block(n, size);
    if (p == NULL && n != 0 && size != 0 && n * size != g_spare) {
        moy_rg_room_short(n * size);
    }
    return p;
}

void *__wrap_calloc(size_t n, size_t size) {
    return block(n, size);
}

// The cores take a console's RAM from malloc and not all clear it, so a game
// that reads RAM before it writes it would play on what this console's heap
// held, and a match on two different heaps (a wasm module's memory starts
// zeroed).
void *__wrap_malloc(size_t n) {
    return block(1, n);
}

// The SDK's realloc of nothing is a malloc, and so one of the above.
void *moy_rg_room_try(size_t n) {
    return past_heap(n) ? NULL : __real_malloc(n);
}

// `n` bytes as the console's notice writes them: one decimal of a megabyte,
// a need rounded up and what there is down; whole KB below one.
static void amount(char *out, size_t size, size_t n, int up) {
    if (n < 1000000u) {
        snprintf(out, size, "%u KB", (unsigned)((n + (up ? 999u : 0u)) / 1000u));
        return;
    }
    unsigned t = (unsigned)((n + (up ? 99999u : 0u)) / 100000u);
    snprintf(out, size, "%u.%u MB", t / 10u, t % 10u);
}

// `text` on a black screen, in lines of 39 letters at the most.
static void words(const char *text, int color) {
    moy_cls(0);
    int y = 4;
    for (const char *at = text; *at; y += 10) {
        int n = (int)strlen(at);
        if (n > 39) {
            for (n = 39; at[n] != ' '; n--) {
            }
        }
        moy_print(at, n, 4, y, color);
        at += n;
        at += *at == ' ';
    }
}

int moy_rg_room_draw(void) {
    if (g_refusal != NULL) {
        words(g_refusal, 8);
        return 1;
    }
    if (g_want == 0) {
        return 0;
    }
    char need[16], most[16], text[200];
    amount(need, sizeof need, g_want, 1);
    amount(most, sizeof most, g_most, 0);
    snprintf(text, sizeof text,
             "This game needs %s of memory in one piece. The biggest piece this console has "
             "free is %s. Restarting the console might free enough.", need, most);
    words(text, 7);
    return 1;
}
