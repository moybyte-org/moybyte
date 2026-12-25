// A game's battery memory as one written file of the cart's (moy_rg.h, THE
// SAVE; README.md, Saves), the same for every core: the cart's own file
// verbs (cart.h's write, read and list over its "writable" `saves/`), so a
// write is whole or not at all and the file is the console's to back up.
//
// THE NAME is `saves/<name>.<id>.sav`: <id> eight hex digits of the ROM's
// content (its size and SAMPLES blocks spread over it, so a disc costs what
// a cartridge does), <name> the ROM file's name as the console hands the run
// (cfg's `opened`), cut to a-z, 0-9 and `_`. A save is found by its <id>
// alone, so it follows a ROM that moved or was renamed, and two ROMs of one
// name keep one each.
//
// THE WRITE. The memory is looked at every CHECK emulated frames, where the
// emulator stands between two. A change is written once the memory has
// stood SETTLE looks unchanged, or CEILING looks after it was first seen
// where it never rests; a write that failed is tried again every RETRY looks
// and said on the screen. Nothing is written while the memory is what the
// file holds, nor over a file that did not read whole. A native module writes
// what is unwritten once more as it ends (atexit: the console's stop lets
// main return, and its own quit runs atexit's functions too); a wasm module
// hears of no end but its own quit, before which moy_rg_save_end writes, and
// none of a page that closes, so it looks six times as often: a change is
// written a quarter of a second after it came to rest at most, sooner than a
// person who saw the game save opens the menu. A last write that fails is a
// notification of the console's (the manifest's `notifications`), which
// stands over whatever is on the screen once the game is gone.
//
// THE WRITER. A native module's write is a thread's of its own, of a copy the
// look took: the emulator goes on, and the console's frame too, whose task
// the bytes do not pass through (native/moy_elf/moy_os.c, THE WRITE OFF THE
// FRAME). One write is on its way at a time; a look that finds one leaves
// its change for the next. While the emulator stands (a paused game, one
// behind the desk) its thread looks in the emulator's place, so a game saved
// and then paused is on the medium when the power goes. A wasm module, one
// thread, writes where it looks.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moybyte/cart.h"
#include "moy_rg.h"

#ifndef __wasm__
#include "moybyte/os.h"
#define tell(line, more) moy_notify(line, more)
#include <pthread.h>
#include <unistd.h>
static pthread_mutex_t g_mutex = PTHREAD_MUTEX_INITIALIZER;
#define LOCK() pthread_mutex_lock(&g_mutex)
#define UNLOCK() pthread_mutex_unlock(&g_mutex)
static pthread_t g_writer;
#else
#include "moybyte/app.h"
#define tell(line, more) moybyte_notify(line, strlen(line), more, strlen(more))
#define LOCK() (void)0
#define UNLOCK() (void)0
#endif

#define SAVES "saves/"
#define PATH_MAX_ 64                    // cart.h's write: a path's most bytes
#define NAME_MAX_ 40
#define SAMPLES 16
#define BLOCK 4096

#ifdef __wasm__
#define CHECK 5
#else
#define CHECK 30
#endif
#define SETTLE 2
#define CEILING (300 / CHECK)
#define RETRY (600 / CHECK)
#define SAY_EVERY 6                     // failed writes between two notices
#define NOTICE 300                      // the draws a notice stands for
#define POLL_US 50000                   // the writer's wait between two looks for a job
#define STANDS 10                       // the polls without a frame that are an emulator standing

static struct {
    char path[PATH_MAX_ + 1];
    moy_rg_save_t s;
    uint32_t size;
    uint8_t *whole;                     // the memory and its tail as one, a write's own copy
    uint32_t seen, kept;                // the memory as last looked at, and as the file holds it
    int writer;                         // whether the writer's thread is up
    volatile uint32_t ran;              // the frames emulated
    uint32_t job, job_seen;             // the bytes of `whole` on their way to the file, and their look
    int frames, quiet, waited, retry, failed;
    int notice;
    int32_t why;
    const char *what;                   // what a notice says the save is not
} g;

#define FNV 2166136261u

static uint32_t fnv(uint32_t h, const void *p, size_t n) {
    const uint8_t *b = p;
    size_t i = 0;
    for (; i + 4 <= n; i += 4) {
        uint32_t w;
        memcpy(&w, b + i, 4);
        h = (h ^ w) * 16777619u;
    }
    for (; i < n; i++) {
        h = (h ^ b[i]) * 16777619u;
    }
    return h;
}

static uint32_t rom_id(const char *rom) {
    static uint8_t block[BLOCK];
    int32_t n = (int32_t)strlen(rom);
    int32_t size = moy_read(rom, n, 0, NULL, 0);
    uint32_t h = fnv(FNV, &size, sizeof size);
    int whole = size <= SAMPLES * BLOCK;
    for (int i = 0; i < SAMPLES; i++) {
        int32_t at = whole ? i * BLOCK
                           : (int32_t)((int64_t)(size - BLOCK) * i / (SAMPLES - 1));
        if (at >= size) {
            break;
        }
        int32_t got = moy_read(rom, n, at, block, BLOCK);
        h = fnv(h, block, got > 0 ? (size_t)got : 0);
    }
    return h;
}

// The ROM file's name without its folder and its type, in a key's own bytes.
static void rom_name(const char *rom, char *out) {
    char name[160];
    int32_t n = moy_cfg("opened", 6, name, sizeof name - 1);
    if (n <= 0 || n >= (int32_t)sizeof name) {
        snprintf(name, sizeof name, "%s", rom);
        n = (int32_t)strlen(name);
    }
    name[n] = 0;
    const char *base = strrchr(name, '/');
    base = base != NULL ? base + 1 : name;
    const char *dot = strrchr(base, '.');
    size_t len = dot != NULL && dot != base ? (size_t)(dot - base) : strlen(base);
    size_t o = 0;
    for (size_t i = 0; i < len && o < NAME_MAX_; i++) {
        char c = base[i];
        c = c >= 'A' && c <= 'Z' ? (char)(c + 32) : c;
        if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) {
            out[o++] = c;
        } else if (o > 0 && out[o - 1] != '_') {
            out[o++] = '_';
        }
    }
    while (o > 0 && out[o - 1] == '_') {
        o--;
    }
    if (o == 0) {
        o = (size_t)snprintf(out, NAME_MAX_, "rom");
    }
    out[o] = 0;
}

// The save a ROM of this content already has: under its file's name now,
// or whatever its file was named then; else a new one's name.
static void find(const char *rom) {
    char end[16], name[NAME_MAX_ + 1], path[PATH_MAX_ + 1];
    int en = snprintf(end, sizeof end, ".%08x.sav", (unsigned)rom_id(rom));
    rom_name(rom, name);
    snprintf(g.path, sizeof g.path, SAVES "%s%s", name, end);
    if (moy_read(g.path, (int32_t)strlen(g.path), 0, NULL, 0) > 0) {
        return;
    }
    for (int32_t i = 0;; i++) {
        int32_t n = moy_list(SAVES, (int32_t)strlen(SAVES), i, path, PATH_MAX_);
        if (n < 0) {
            return;
        }
        if (n <= PATH_MAX_ && n > en && memcmp(path + n - en, end, (size_t)en) == 0) {
            memcpy(g.path, path, (size_t)n);
            g.path[n] = 0;
            return;
        }
    }
}

static uint32_t look_at(void) {
    return fnv(FNV, g.s.mem, g.s.cap);
}

// A write's answer: the file holds the memory as `seen` saw it, or a failure
// to say and try again.
static void wrote(int32_t r, uint32_t seen) {
    if (r == 0) {
        g.kept = seen;
        g.failed = g.notice = 0;
        return;
    }
    fprintf(stderr, "save: %s not written (%d)\n", g.path, (int)r);
    g.why = r;
    g.what = "kept";
    g.retry = RETRY;
    if (g.failed++ % SAY_EVERY == 0) {
        g.notice = NOTICE;
    }
}

enum { FRAME, STANDING, ENDING };       // who looks: the emulator, the writer in its place, the end

// The memory as it stands to the file: the writer's where there is one and
// the module is not ending, else here.
static void put(int from) {
    uint32_t n = g.size;
    if (n == 0 || g.job != 0) {
        return;                         // the core does not know its save's size yet, or a write is on its way
    }
    const void *data = g.s.mem;
    if (g.whole != NULL) {
        if (g.s.tail_n > 0 && g.s.fill != NULL) {
            g.s.fill();
        }
        memcpy(g.whole, g.s.mem, n);
        if (from == STANDING && memcmp(g.whole, g.s.mem, n) != 0) {
            return;                     // the emulator went on under the copy
        }
        if (g.s.tail_n > 0) {
            memcpy(g.whole + n, g.s.tail, g.s.tail_n);
        }
        data = g.whole;
        n += g.s.tail_n;
    }
#ifndef __wasm__
    if (g.writer && from != ENDING) {
        g.job = n;
        g.job_seen = g.seen;
        return;
    }
#endif
    wrote(moy_write(g.path, (int32_t)strlen(g.path), data, (int32_t)n), g.seen);
}

// One look at the memory; ENDING writes what is unwritten without waiting.
static void look(int from) {
    LOCK();
    if (g.s.mem != NULL) {
        uint32_t h = look_at();
        g.quiet = h == g.seen ? g.quiet + 1 : 0;
        g.seen = h;
        if (g.seen == g.kept) {
            if (g.quiet > 0) {
                g.waited = 0;           // at rest there: a counter passes through it
            }
        } else if (from == ENDING) {
            put(from);
        } else if (g.retry > 0) {
            g.retry--;
        } else if (g.quiet >= SETTLE || ++g.waited >= CEILING) {
            g.waited = 0;
            put(from);
        }
    }
    UNLOCK();
}

static int words(char *text, size_t n) {
    return snprintf(text, n, "Save not %s: storage %s", g.what, g.why == -2 ? "is full" : "failed");
}

// The game goes: what it saved last and the file does not hold is said.
static void last_word(void) {
    char text[48];
    if (g.job != 0) {
        tell("Save may not be kept: storage is slow", "The game has closed before it was written.");
    } else if (g.s.mem != NULL && g.failed > 0 && g.seen != g.kept) {
        words(text, sizeof text);
        tell(text, "The game has closed, and what it saved last is lost.");
    }
}

#ifndef __wasm__
static void *writer(void *arg) {
    (void)arg;
    uint32_t ran = g.ran;
    for (int still = 0;;) {
        usleep(POLL_US);
        still = g.ran == ran ? still + 1 : 0;
        ran = g.ran;
        if (still >= STANDS) {
            still = 0;
            look(STANDING);
        }
        LOCK();
        uint32_t n = g.job, seen = g.job_seen;
        UNLOCK();
        if (n != 0) {
            int32_t r = moy_write(g.path, (int32_t)strlen(g.path), g.whole, (int32_t)n);
            LOCK();
            wrote(r, seen);
            g.job = 0;
            UNLOCK();
        }
    }
    return NULL;
}

// The module's end: a write on its way is waited for, a second and a half at
// most of the two the console's stop gives, then what is unwritten goes.
static void ending(void) {
    for (int i = 0; i < 1500; i++) {
        LOCK();
        uint32_t job = g.job;
        UNLOCK();
        if (job == 0) {
            break;
        }
        usleep(1000);
    }
    look(ENDING);
    last_word();
}
#endif

// A quit of the module's own (moy_rg_match.c's row): a native module's atexit
// writes, a wasm module's one thread here.
void moy_rg_save_end(void) {
#ifdef __wasm__
    look(ENDING);
    last_word();
#endif
}

int32_t moy_rg_save_open(const char *rom, const moy_rg_save_t *s) {
    if (moy_rg_match() || s->mem == NULL || s->cap == 0) {
        return 0;
    }
    // A copy for the writer's thread (MOY_RG_SAVE_INLINE: a build with none),
    // or to put a tail after the memory.
#if !defined(__wasm__) && !defined(MOY_RG_SAVE_INLINE)
    int threaded = 1;
#else
    int threaded = 0;
#endif
    uint8_t *whole = threaded || s->tail_n > 0 ? malloc(s->cap + s->tail_n) : NULL;
    if (s->tail_n > 0 && whole == NULL) {
        return 0;
    }
    LOCK();
    find(rom);
    int32_t pn = (int32_t)strlen(g.path);
    int32_t kept = moy_read(g.path, pn, 0, NULL, 0);
    int32_t got = moy_read(g.path, pn, 0, s->mem, (int32_t)s->cap);
    got = got > 0 ? got : 0;
    if (got < kept && (uint32_t)got < s->cap) {
        // The storage failed under the read: the game starts with none, and
        // nothing of it goes over the file.
        memset(s->mem, 0, (size_t)got);
        UNLOCK();
        free(whole);
        g.why = -3;
        g.what = "read";
        g.notice = NOTICE;
        return 0;
    }
    if ((uint32_t)got == s->cap && s->tail_n > 0) {
        int32_t more = moy_read(g.path, pn, got, s->tail, (int32_t)s->tail_n);
        got += more > 0 ? more : 0;
    }
    g.s = *s;
    g.whole = whole;
    g.size = s->cap;
    g.seen = g.kept = look_at();
    UNLOCK();
#ifndef __wasm__
    static int asked;
    if (!asked) {
        asked = 1;
        atexit(ending);
        if (threaded && whole != NULL) {
            g.writer = pthread_create(&g_writer, NULL, writer, NULL) == 0;
        }
    }
#endif
    return got;
}

void moy_rg_save_size(uint32_t n) {
    if (n <= g.s.cap) {
        g.size = n;
    }
}

void moy_rg_save_frame(void) {
    g.ran++;
    if (g.s.mem != NULL && ++g.frames >= CHECK) {
        g.frames = 0;
        look(FRAME);
    }
}

int moy_rg_save_said(void) {
    return g.notice > 0;
}

void moy_rg_save_draw(void) {
    if (g.notice <= 0) {
        return;
    }
    g.notice--;
    char text[48];
    int n = words(text, sizeof text);
    moy_rect(0, 226, 320, 14, 0);
    moy_print(text, n, 4, 230, 8);
}
