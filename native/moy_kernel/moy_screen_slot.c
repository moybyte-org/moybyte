// moy_screen_slot: a program's screen handed to the console (moy_screen_slot.h).

#include "moy_platform.h"

#include "moy_screen_slot.h"

#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_evq.h"
#include "moy_sync.h"
#include "moy_vmq.h"

#if defined(MOY_ON_BOARD) && !__has_include("moy_scr.h")
// An image with no screen (moy_recovery.h, the headless Zeros) has no Player
// to show a program's: no process opens a slot, and none has one.
int moy_screen_slot_open(uint32_t pid, int w, int h, int depth) {
    (void)pid, (void)w, (void)h, (void)depth;
    return -EINVAL;
}
void moy_screen_slot_close(uint32_t pid) {
    (void)pid;
}
int moy_screen_slot_size(uint32_t pid, int *w, int *h, int *depth) {
    (void)pid, (void)w, (void)h, (void)depth;
    return -ENODEV;
}
int moy_screen_slot_frame(uint32_t pid, uint32_t held, uint32_t pressed, uint32_t ms,
                          const int32_t *in, int n_in, uint32_t max_ms) {
    (void)pid, (void)held, (void)pressed, (void)ms, (void)in, (void)n_in, (void)max_ms;
    return -ENODEV;
}
void moy_screen_slot_kick(uint32_t pid) {
    (void)pid;
}
const uint8_t *moy_screen_slot_pixels(uint32_t pid, int *w, int *h, int *depth) {
    (void)pid, (void)w, (void)h, (void)depth;
    return NULL;
}
#else

#define SLOT_ALLOC(n) moy_kalloc((n), MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK)

// A present waits in slices this long, so a closed slot answers it soon.
#define SLICE_MS 20u

enum { FREE, WRITING, READY, TAKEN };

// THE FRAME MESSAGE (moy_screen_slot.h): one seat's buttons, a bit each.
typedef struct {
    uint32_t said;              // held as the last message read said it
    uint32_t now;               // held as the last call said it
    uint32_t owe1, owe2;        // the changes from `said` to `now`: 0 to 3, a bit of the count each
    uint32_t edge;              // a press among them
    uint32_t told;              // held as the message that may wait unread says it
    uint32_t seen;              // the call's presses counted while it was refused
} seat_t;

#define SEATS (1 + (MOY_SCREEN_SLOT_IN - MOY_SCREEN_SLOT_IN_SEED - 1) / 2)

typedef struct {
    uint32_t pid;               // 0: free
    int w, h, depth;
    uint8_t *px;
    volatile uint8_t kind;      // a MIXED slot's frame: 0, DIRECT or PALETTE
    uint8_t shown_once;         // a frame was presented
    volatile uint8_t state;
    volatile uint8_t closed;
    volatile uint8_t waiting;   // a present waits for the frame to be let go
    uint8_t owed;               // the console let its frame go for one not yet taken
    uint8_t lend;               // THE LEND: a present lends its pixels
    const uint8_t *volatile lent;   // the program's pixels a present lent, while it waits
    const uint8_t *kept;        // the console's copy of the frame shown (THE LEND)
    uint8_t hold;               // THE HOLD: what the next present's frame is (its thread's word)
    uint8_t held;               // ...and the frame lent
    uint8_t reading;            // the board may read a held frame: `done` before it goes
    void (*done)(void *ctx);
    void *done_ctx;
    int16_t next[6];            // A SIZED FRAME: what the next present's frame is
    int16_t geo[6];             // ...and the frame lent or kept: fw, fh, x, y, w, h
    uint8_t clear;              // the slot's pixels outside a sized frame's rect are old
    uint8_t glass;              // the glass's scale of the screen, sixteenths (moy_screen_slot_glass)
    volatile uint32_t room;     // moved where the frame is let go or the slot closed
    volatile uint32_t shown;    // moved where a present made it READY, or a hop was queued
    volatile uint32_t hops;     // the program's hops queued (moy_screen_slot_kick)
    uint32_t served;            // `hops` when the console's frame call last served them
    moy_sync_who_t presenter;   // the program's task waiting on `room`
    moy_sync_who_t console;     // the console's task waiting on `shown`
    seat_t seat[SEATS];
    uint8_t told;               // a frame message was posted that may wait unread
    uint32_t told_ms;           // ...its milliseconds and words
    int32_t told_in[MOY_SCREEN_SLOT_IN];
} slot_t;

static slot_t (*s_slots)[MOY_SCREEN_SLOTS];     // made at the first open (moy_sync.h's THE TABLE)
static MOY_SYNC_LOCK_T s_lock = MOY_SYNC_LOCK_INIT;


static slot_t *slot_of(uint32_t pid) {
    slot_t (*t)[MOY_SCREEN_SLOTS] = MOY_SYNC_AT(s_slots);
    for (uint32_t i = 0; t != NULL && i < MOY_SCREEN_SLOTS; i++) {
        if (pid != 0u && (*t)[i].pid == pid) {
            return &(*t)[i];
        }
    }
    return NULL;
}

// The frame lent or kept is a sized one: its pixels are not the slot's layout.
static bool sized(const slot_t *s) {
    return s->geo[0] != 0 && (s->lent != NULL || s->kept != NULL);
}

// The bytes of the frame the slot holds, in the slot's layout: lent, the
// console's copy, or its own. A sized frame lent or kept is not in that
// layout: the slot's own pixels stand for it (the frame before it) until it
// is copied in.
static const uint8_t *frame_of(const slot_t *s) {
    return sized(s) ? s->px : s->lent != NULL ? s->lent : s->kept != NULL ? s->kept : s->px;
}

bool moy_sized_place(const int *g, int ox, int oy, int s16, moy_sized_t *p) {
    int bw = g[4] * s16 / 16, bh = g[5] * s16 / 16;
    int sx = g[4] * s16 / g[0], sy = g[5] * s16 / g[1];
    int w = g[0] * sx / 16, h = g[1] * sy / 16;
    if (sx < 1 || sy < 1 || w < 1 || h < 1) {
        return false;
    }
    *p = (moy_sized_t){ (int16_t)(ox + g[2] * s16 / 16 + (bw - w) / 2),
                        (int16_t)(oy + g[3] * s16 / 16 + (bh - h) / 2), (int16_t)w, (int16_t)h,
                        (int16_t)sx, (int16_t)sy };
    return true;
}

// A sized frame's words and its rectangle of the slot's pixels: the module's,
// or on a glass that scales such a frame itself the pixels nearest its place
// there, each edge by itself.
static void sized_at(const int16_t *geo, int s16, int g[6]) {
    for (int i = 0; i < 6; i++) {
        g[i] = geo[i];
    }
    moy_sized_t p;
    if (s16 > 0 && moy_sized_place(g, 0, 0, s16, &p)) {
        int x = (p.x * 16 + s16 / 2) / s16, y = (p.y * 16 + s16 / 2) / s16;
        int x1 = ((p.x + p.w) * 16 + s16 / 2) / s16, y1 = ((p.y + p.h) * 16 + s16 / 2) / s16;
        if (x1 > x && y1 > y) {
            g[2] = x, g[3] = y, g[4] = x1 - x, g[5] = y1 - y;
        }
    }
}

// A SIZED FRAME copied in: `from`, geo[0] x geo[1] RGB565 words, by nearest
// into its rectangle (sized_at) of the slot's pixels, the rest of them black
// once.
static void sized_in(slot_t *s, const uint8_t *from, const int16_t *geo) {
    uint16_t *px = (uint16_t *)(void *)s->px;
    int g[6];
    MOY_SYNC_LOCK(&s_lock);
    int s16 = s->glass;
    bool clear = s->clear != 0;
    s->clear = 0;
    MOY_SYNC_UNLOCK(&s_lock);
    sized_at(geo, s16, g);
    if (clear) {
        memset(px, 0, 2u * (size_t)s->w * (size_t)s->h);
    }
    // Dot x is the frame's x * g[0] / g[4], reached by its steps: a division a
    // dot is most of the time a 256x224 frame takes.
    const int step = g[0] / g[4], part = g[0] % g[4];
    int last = -1;
    for (int y = 0; y < g[5]; y++) {
        int at = y * g[1] / g[5];
        const uint8_t *in = from + 2u * (size_t)at * (size_t)g[0];
        uint16_t *d = px + (size_t)(g[3] + y) * (size_t)s->w + (size_t)g[2];
        if (at == last) {
            memcpy(d, d - s->w, 2u * (size_t)g[4]);
            continue;
        }
        last = at;
        int over = 0;
        for (int x = 0; x < g[4]; x++) {
            memcpy(d + x, in, 2u);
            in += 2 * step;
            over += part;
            if (over >= g[4]) {
                over -= g[4];
                in += 2;
            }
        }
    }
}

// The console's task: the board reads the program's memory no more.
static void read_out(slot_t *s) {
    if (s->reading) {
        s->reading = 0;
        if (s->done != NULL) {
            s->done(s->done_ctx);
        }
    }
}

// The pixel bytes of the slot's frame (a palette frame's indices; its colours
// stay in the slot).
static size_t pixel_bytes(const slot_t *s) {
    size_t one = (size_t)s->w * (size_t)s->h;
    return s->depth == 1 ? one : s->depth != MOY_SCREEN_SLOT_MIXED || s->kind == MOY_SCREEN_SLOT_DIRECT
                                   ? 2u * one : one;
}

// The console's task: the frame lent or kept written into the slot's own
// pixels, and a program lending it let go. The program lending a frame waits
// on it, a kept frame TAKEN is the slot's own, and a kept one let go is the
// slot's only while it is FREE, which the copy claims: so the pixels stand
// while they are copied outside the lock.
static void settle(slot_t *s) {
    read_out(s);
    MOY_SYNC_LOCK(&s_lock);
    const uint8_t *from = s->lent != NULL ? s->lent : s->kept;
    bool claim = from != NULL && s->lent == NULL && s->state == FREE;
    bool go = s->lent != NULL || claim || (from != NULL && s->state == TAKEN);
    if (claim) {
        s->state = WRITING;
    }
    size_t n = pixel_bytes(s);
    bool big = s->geo[0] != 0;
    MOY_SYNC_UNLOCK(&s_lock);
    if (!go) {
        return;
    }
    if (s->px != NULL) {
        if (big) {
            sized_in(s, from, s->geo);
        } else {
            memcpy(s->px, from, n);
        }
    }
    MOY_SYNC_LOCK(&s_lock);
    s->lent = NULL;
    s->kept = NULL;
    if (claim) {
        s->state = FREE;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    moy_sync_wake(&s->room, s->presenter);
}

int moy_screen_slot_open(uint32_t pid, int w, int h, int depth) {
    if (pid == 0u || w <= 0 || h <= 0 || depth < 1 || depth > MOY_SCREEN_SLOT_MIXED) {
        return -EINVAL;
    }
    if (MOY_SYNC_TABLE(s_slots) == NULL) {
        return -ENOMEM;
    }
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        for (uint32_t i = 0; i < MOY_SCREEN_SLOTS && s == NULL; i++) {
            if ((*s_slots)[i].pid == 0u) {
                s = &(*s_slots)[i];
            }
        }
        if (s == NULL) {
            return -ENOSPC;
        }
    }
    uint8_t *px = SLOT_ALLOC((size_t)w * (size_t)h * (size_t)(depth == 1 ? 1 : 2));
    if (px == NULL) {
        return -ENOMEM;
    }
    moy_kfree(s->px);
    memset(s, 0, sizeof(*s));
    s->w = w;
    s->h = h;
    s->depth = depth;
    s->px = px;
    __atomic_store_n(&s->pid, pid, __ATOMIC_RELEASE);
    return 0;
}

void moy_screen_slot_close(uint32_t pid) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return;
    }
    read_out(s);
    MOY_SYNC_LOCK(&s_lock);
    s->closed = 1;
    bool writing = s->state == WRITING;
    MOY_SYNC_UNLOCK(&s_lock);
    moy_sync_wake(&s->room, s->presenter);
    // A present copying now finishes before the pixels go.
    while (writing) {
        moy_sync_wait(&s->shown, s->shown, 1u);
        MOY_SYNC_LOCK(&s_lock);
        writing = s->state == WRITING;
        MOY_SYNC_UNLOCK(&s_lock);
    }
    moy_kfree(s->px);
    s->px = NULL;
    __atomic_store_n(&s->pid, 0u, __ATOMIC_RELEASE);
}

int moy_screen_slot_size(uint32_t pid, int *w, int *h, int *depth) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return -ENODEV;
    }
    *w = s->w;
    *h = s->h;
    *depth = s->depth;
    return 0;
}

// A present of `n` bytes at `px` (a MIXED slot's palette frame's colours at
// `lut` when they lie apart, else after its indices).
static int present(uint32_t pid, const uint8_t *px, size_t n, const uint16_t *lut) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return -ENODEV;
    }
    size_t one = (size_t)s->w * (size_t)s->h;
    bool mixed = s->depth == MOY_SCREEN_SLOT_MIXED;
    // A MIXED frame by its size; a 512-pixel screen has no palette frames.
    uint8_t kind = lut != NULL ? (n == one ? MOY_SCREEN_SLOT_PALETTE : 0u)
                   : n == 2u * one ? MOY_SCREEN_SLOT_DIRECT
                   : n == one + MOY_SCREEN_SLOT_PAL_BYTES ? MOY_SCREEN_SLOT_PALETTE : 0u;
    int16_t g[6];
    memcpy(g, s->next, sizeof g);           // the program's thread wrote it
    if (g[0] != 0) {
        if (px == NULL || lut != NULL || n != 2u * (size_t)g[0] * (size_t)g[1]) {
            return -EINVAL;
        }
        kind = MOY_SCREEN_SLOT_DIRECT;
    } else if (px == NULL || (lut != NULL ? !mixed || kind == 0u
                              : mixed ? n != one && kind == 0u : n != one * (size_t)s->depth)) {
        return -EINVAL;
    }
    s->presenter = moy_sync_me();
    bool lend = false;
    for (;;) {
        uint32_t seen = __atomic_load_n(&s->room, __ATOMIC_ACQUIRE);
        MOY_SYNC_LOCK(&s_lock);
        bool closed = s->closed != 0;
        bool free_ = !closed && s->state == FREE;
        if (free_) {
            s->state = WRITING;
            lend = s->lend != 0;
        }
        bool told = !free_ && !closed && !s->waiting;
        s->waiting = !free_ && !closed;
        MOY_SYNC_UNLOCK(&s_lock);
        if (closed) {
            return -EINTR;
        }
        if (free_) {
            break;
        }
        if (told) {
            moy_sync_wake(&s->shown, s->console);   // a frame call waiting lets it go
        }
        moy_sync_wait(&s->room, seen, SLICE_MS);
    }
    const uint8_t *colours = lut != NULL ? (const uint8_t *)lut : px + one;
    if (kind == MOY_SCREEN_SLOT_PALETTE) {
        memcpy(s->px + one, colours, MOY_SCREEN_SLOT_PAL_BYTES);
    }
    size_t pixels = kind == MOY_SCREEN_SLOT_PALETTE ? one : n;
    if (!lend && g[0] != 0) {
        sized_in(s, px, g);
    } else if (!lend) {
        memcpy(s->px, px, pixels);
    }
    MOY_SYNC_LOCK(&s_lock);
    memcpy(s->geo, g, sizeof g);
    s->lent = lend ? px : NULL;
    s->held = lend && s->hold;
    s->kept = NULL;
    s->kind = mixed ? kind : 0u;
    s->shown_once = 1;
    s->state = READY;
    MOY_SYNC_UNLOCK(&s_lock);
    moy_sync_wake(&s->shown, s->console);
    // A lent frame: the console reads it until it lets it go or copies it in.
    while (lend) {
        uint32_t seen = __atomic_load_n(&s->room, __ATOMIC_ACQUIRE);
        MOY_SYNC_LOCK(&s_lock);
        lend = s->lent == px && s->closed == 0;
        MOY_SYNC_UNLOCK(&s_lock);
        if (lend) {
            moy_sync_wait(&s->room, seen, SLICE_MS);
        }
    }
    return 0;
}

int moy_screen_slot_present(uint32_t pid, const void *px, size_t n) {
    return present(pid, px, n, NULL);
}

int moy_screen_slot_present_lut(uint32_t pid, const void *px, size_t n, const uint16_t *lut) {
    return lut != NULL ? present(pid, px, n, lut) : -EINVAL;
}

int moy_screen_slot_sized(uint32_t pid, int fw, int fh, int x, int y, int w, int h) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return -ENODEV;
    }
    int16_t g[6] = {0};
    if (fw != 0 || fh != 0) {
        if (s->depth == 1 || fw < 1 || fh < 1 || fw > MOY_SCREEN_SLOT_SIZED_MAX
                || fh > MOY_SCREEN_SLOT_SIZED_MAX || x < 0 || y < 0 || w < 1 || h < 1
                || x + w > s->w || y + h > s->h) {
            return -EINVAL;
        }
        g[0] = (int16_t)fw, g[1] = (int16_t)fh, g[2] = (int16_t)x, g[3] = (int16_t)y;
        g[4] = (int16_t)w, g[5] = (int16_t)h;
    }
    MOY_SYNC_LOCK(&s_lock);
    if (memcmp(s->next, g, sizeof g) != 0) {
        memcpy(s->next, g, sizeof g);
        s->clear = 1;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    return 0;
}

int moy_screen_slot_hold(uint32_t pid, int on) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return -ENODEV;
    }
    s->hold = on ? 1u : 0u;                 // its next present reads it, on this thread
    return 0;
}

const uint8_t *moy_screen_slot_sized_frame(uint32_t pid, int g[6]) {
    slot_t *s = slot_of(pid);
    if (s == NULL || !sized(s)) {
        return NULL;
    }
    for (int i = 0; i < 6; i++) {
        g[i] = s->geo[i];
    }
    return s->lent != NULL ? s->lent : s->kept;
}

void moy_screen_slot_glass(uint32_t pid, int s16) {
    slot_t *s = slot_of(pid);
    uint8_t v = s16 > 0 && s16 < 256 ? (uint8_t)s16 : 0u;
    if (s == NULL) {
        return;
    }
    MOY_SYNC_LOCK(&s_lock);
    if (s->glass != v) {
        s->glass = v;
        s->clear = 1;
    }
    MOY_SYNC_UNLOCK(&s_lock);
}

void moy_screen_slot_lend(uint32_t pid, int on) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return;
    }
    if (!on) {
        settle(s);
    }
    MOY_SYNC_LOCK(&s_lock);
    s->lend = on ? 1u : 0u;
    MOY_SYNC_UNLOCK(&s_lock);
}

void moy_screen_slot_shown(uint32_t pid, const uint8_t *kept) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return;
    }
    if (s->lent == NULL) {
        return;
    }
    if (kept == NULL) {
        settle(s);
        return;
    }
    if (kept == s->lent) {
        s->reading = 1;                     // what it read before, the show of this one waited for
    } else {
        read_out(s);
    }
    MOY_SYNC_LOCK(&s_lock);
    s->kept = kept;
    s->lent = NULL;
    MOY_SYNC_UNLOCK(&s_lock);
    moy_sync_wake(&s->room, s->presenter);
}

bool moy_screen_slot_held(uint32_t pid) {
    const slot_t *s = slot_of(pid);
    return s != NULL && s->lent != NULL && s->held && s->done != NULL;
}

void moy_screen_slot_reads(uint32_t pid, void (*done)(void *ctx), void *ctx) {
    slot_t *s = slot_of(pid);
    if (s != NULL) {
        read_out(s);
        s->done = done;
        s->done_ctx = ctx;
    }
}

void moy_screen_slot_let_go(uint32_t pid) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return;
    }
    read_out(s);
    MOY_SYNC_LOCK(&s_lock);
    s->lent = NULL;
    s->kept = NULL;
    MOY_SYNC_UNLOCK(&s_lock);
    moy_sync_wake(&s->room, s->presenter);
}

// The wait half of a frame call: up to `max_ms` for a present, the
// program's hops served meanwhile; `out` the mask so far.
static int slot_await(slot_t *s, int out, uint32_t max_ms) {
    int64_t end = moy_now_us() + (int64_t)max_ms * 1000;
    for (;;) {
        uint32_t seen = __atomic_load_n(&s->shown, __ATOMIC_ACQUIRE);
        MOY_SYNC_LOCK(&s_lock);
        bool ready = s->state == READY;
        if (ready) {
            s->state = TAKEN;
        }
        // The frame taken is let go once a newer one waits to be written,
        // and from then the call waits for that one past `max_ms`: the
        // present writing it runs no program code.
        bool let_go = !ready && s->state == TAKEN && s->waiting;
        if (let_go) {
            s->state = FREE;
            s->waiting = 0;
            s->owed = 1;
        }
        if (ready) {
            s->owed = 0;
        }
        bool owed = s->owed && s->closed == 0;
        uint32_t hops = s->hops;
        MOY_SYNC_UNLOCK(&s_lock);
        if (let_go) {
            moy_sync_wake(&s->room, s->presenter);
        }
        if (ready) {
            return out | MOY_SCREEN_SLOT_SHOWN | s->kind;
        }
        if (hops != s->served) {
            s->served = hops;
            moy_vmq_serve();            // the program's call waits on this task
        }
        int64_t left = end - moy_now_us();
        #if !defined(MOY_ON_BOARD) && !defined(MOY_THREADS)
        left = 0;                       // nothing to wait on: the caller is stepped
        #endif
        if (left <= 0 && !owed) {
            return out;
        }
        uint32_t ms = left > 0 ? (uint32_t)((left + 999) / 1000) : SLICE_MS;
        moy_sync_wait(&s->shown, seen, ms < SLICE_MS ? ms : SLICE_MS);
    }
}

// -- the frame message ------------------------------------------------------------

enum { IN_X, IN_Y, IN_PTR, IN_KEY, IN_REP = 13, IN_KEYREP = 14 };   // moy_os.h's MOY_OS_FRAME_IN_*
#define PTR_CLICK 4                     // the pointer word's press edge
#define ARGS (40 + 12 * MOY_SCREEN_SLOT_IN)

// A call's buttons into seat `b`: a change, and a press the held ones do not
// show as two.
static void seat_see(seat_t *b, uint32_t held, uint32_t pressed) {
    uint32_t flip = held ^ b->now, fresh = pressed & ~b->seen;
    b->owe2 |= flip & b->owe1;
    b->owe1 ^= flip;
    b->owe2 |= fresh & ~(flip & held);
    b->edge |= fresh;
    b->seen = pressed;
    b->now = held;
}

static uint32_t seat_held(const seat_t *b) {
    return b->said ^ (b->owe1 | b->owe2);
}

static uint32_t seat_pressed(const seat_t *b) {
    return seat_held(b) & ~b->said & b->edge;
}

// A call's buttons into every seat, the others' among its words `in`.
static void seats_see(slot_t *s, uint32_t held, uint32_t pressed, const int32_t *in, int n) {
    seat_see(&s->seat[0], held, pressed);
    for (int p = 1; p < SEATS; p++) {
        int at = MOY_SCREEN_SLOT_IN_SEED - 1 + 2 * p;
        seat_see(&s->seat[p], at + 1 < n ? (uint32_t)in[at] : 0u,
                 at + 1 < n ? (uint32_t)in[at + 1] : 0u);
    }
}

// The message was read: what it said of the seat is said.
static void seat_read(seat_t *b) {
    uint32_t one = b->owe1, paid = b->told ^ b->said;
    b->said = b->told;
    b->owe1 ^= paid;
    b->owe2 &= ~paid | one;
    b->edge &= b->owe1 | b->owe2;
}

static int frame_text(char *args, uint32_t held, uint32_t pressed, uint32_t ms, const int32_t *in,
                      int n) {
    int k = snprintf(args, ARGS, "[%u,%u,%u", (unsigned)held, (unsigned)pressed, (unsigned)ms);
    for (int i = 0; i < n; i++) {
        k += snprintf(args + k, ARGS - (size_t)k, ",%ld", (long)in[i]);
    }
    args[k++] = ']';
    return k;
}

// The seats' buttons into the message's words `w`, as its first two numbers.
static int seats_text(const slot_t *s, char *args, uint32_t ms, int32_t *w, int n) {
    for (int p = 1; p < SEATS; p++) {
        int at = MOY_SCREEN_SLOT_IN_SEED - 1 + 2 * p;
        if (at + 1 < n) {
            w[at] = (int32_t)seat_held(&s->seat[p]);
            w[at + 1] = (int32_t)seat_pressed(&s->seat[p]);
        }
    }
    return frame_text(args, seat_held(&s->seat[0]), seat_pressed(&s->seat[0]), ms, w, n);
}

// The words of the message that waits into the call's `w`: what of them is
// told once. False where both have one.
static bool words_join(const int32_t *was, int32_t *w, int n) {
    if (n <= IN_KEYREP) {
        return true;
    }
    if ((was[IN_PTR] & w[IN_PTR] & PTR_CLICK) || (was[IN_KEY] && w[IN_KEY])
            || (was[IN_REP] && w[IN_REP]) || (was[IN_KEYREP] && w[IN_KEYREP])) {
        return false;
    }
    if (was[IN_PTR] & PTR_CLICK) {
        memcpy(w, was, (IN_PTR + 1) * sizeof w[0]);
    }
    w[IN_KEY] |= was[IN_KEY];
    w[IN_REP] |= was[IN_REP];
    w[IN_KEYREP] |= was[IN_KEYREP];
    return true;
}

// The frame message of a call: whether the queue has it.
static bool frame_say(slot_t *s, uint32_t held, uint32_t pressed, uint32_t ms, const int32_t *in,
                      int n_in) {
    char args[ARGS];
    int n = n_in < MOY_SCREEN_SLOT_IN ? n_in : MOY_SCREEN_SLOT_IN;
    int32_t w[MOY_SCREEN_SLOT_IN] = {0};
    if (n > MOY_SCREEN_SLOT_IN_SEED && in[MOY_SCREEN_SLOT_IN_SEED] != 0) {
        memset(s->seat, 0, sizeof s->seat);     // a match's tick, as it is
        s->seat[0].said = s->seat[0].now = held;
        for (int p = 1; p < SEATS && MOY_SCREEN_SLOT_IN_SEED - 1 + 2 * p < n; p++) {
            s->seat[p].said = s->seat[p].now = (uint32_t)in[MOY_SCREEN_SLOT_IN_SEED - 1 + 2 * p];
        }
        s->told = 0;
        int k = frame_text(args, held, pressed, ms, in, n);
        return moy_evq_post(s->pid, 0, "frame", args, (size_t)k) == MOY_EVQ_OK;
    }
    if (n > 0) {
        memcpy(w, in, (size_t)n * sizeof w[0]);
    }
    seat_t was[SEATS];
    memcpy(was, s->seat, sizeof was);
    seats_see(s, held, pressed, in, n);
    bool ok = false;
    if (s->told) {
        int32_t both[MOY_SCREEN_SLOT_IN];
        memcpy(both, w, sizeof both);
        if (!words_join(s->told_in, both, n)) {
            if (moy_evq_queued(s->pid) != 0u) {
                return false;
            }
        } else {
            int k = seats_text(s, args, s->told_ms + ms, both, n);
            int rc = moy_evq_renew(s->pid, "frame", args, (size_t)k);
            ok = rc == MOY_EVQ_OK;
            if (ok) {
                s->told_ms += ms;
                memcpy(s->told_in, both, sizeof both);
            } else if (rc != MOY_EVQ_EMPTY) {
                return false;
            }
        }
        if (!ok) {      // it was read: the call's changes count from what it said, not past the three owed before
            memcpy(s->seat, was, sizeof was);
            for (int p = 0; p < SEATS; p++) {
                seat_read(&s->seat[p]);
            }
            seats_see(s, held, pressed, in, n);
            s->told = 0;
        }
    }
    if (!ok && moy_evq_queued(s->pid) == 0u) {
        int k = seats_text(s, args, ms, w, n);
        ok = moy_evq_post_room(s->pid, 0, "frame", args, (size_t)k, ARGS) == MOY_EVQ_OK;
        if (ok) {
            s->told = 1;
            s->told_ms = ms;
            memcpy(s->told_in, w, sizeof w);
        }
    }
    for (int p = 0; ok && p < SEATS; p++) {
        s->seat[p].told = seat_held(&s->seat[p]);
        s->seat[p].seen = 0;                    // the caller's presses are taken
    }
    return ok;
}

int moy_screen_slot_frame(uint32_t pid, uint32_t held, uint32_t pressed, uint32_t ms,
                          const int32_t *in, int n_in, uint32_t max_ms) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return -ENODEV;
    }
    s->console = moy_sync_me();
    #if !defined(MOY_ON_BOARD) && !defined(MOY_THREADS)
    // Stepped: the program presents after this call returns, so the frame
    // is let go here.
    MOY_SYNC_LOCK(&s_lock);
    bool let_go = s->state == TAKEN;
    if (let_go) {
        s->state = FREE;
    }
    MOY_SYNC_UNLOCK(&s_lock);
    if (let_go) {
        moy_sync_wake(&s->room, s->presenter);
    }
    #endif
    // A lent frame taken that the console said nothing of is the slot's own
    // from here, its program let go (THE LEND).
    if (s->state == TAKEN && s->lent != NULL) {
        settle(s);
    }
    int out = 0;
    if (n_in >= 0 && frame_say(s, held, pressed, ms, in, n_in)) {
        out |= MOY_SCREEN_SLOT_SENT;
    }
    return slot_await(s, out, max_ms);
}

int moy_screen_slot_await(uint32_t pid, uint32_t max_ms) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return -ENODEV;
    }
    s->console = moy_sync_me();
    return slot_await(s, 0, max_ms);
}

void moy_screen_slot_kick(uint32_t pid) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return;
    }
    MOY_SYNC_LOCK(&s_lock);
    s->hops++;
    MOY_SYNC_UNLOCK(&s_lock);
    moy_sync_wake(&s->shown, s->console);
}

const uint8_t *moy_screen_slot_pixels(uint32_t pid, int *w, int *h, int *depth) {
    slot_t *s = slot_of(pid);
    if (s == NULL) {
        return NULL;
    }
    *w = s->w;
    *h = s->h;
    *depth = s->depth == 1 ? 1 : 2;
    return frame_of(s);
}

static inline uint16_t wire_of(uint16_t le, int swapped) {
    return swapped ? (uint16_t)((le >> 8) | ((le & 0xFFu) << 8)) : le;
}

static void lut_of(const slot_t *s, uint16_t *out, const uint16_t *wire64, int swapped) {
    if (s->kind == MOY_SCREEN_SLOT_PALETTE) {
        const uint8_t *c = s->px + (size_t)s->w * (size_t)s->h;
        for (int i = 0; i < 256; i++) {
            out[i] = wire_of((uint16_t)(c[2 * i] | c[2 * i + 1] << 8), swapped);
        }
    } else {
        for (int i = 0; i < 256; i++) {
            out[i] = wire64 != NULL ? wire64[i & 63] : 0u;
        }
    }
}

int moy_screen_slot_lut(uint32_t pid, uint16_t *out, const uint16_t *wire64, int swapped) {
    slot_t *s = slot_of(pid);
    if (s == NULL || s->px == NULL) {
        return -ENODEV;
    }
    lut_of(s, out, wire64, swapped);
    return s->kind;
}

int moy_screen_slot_wire(uint32_t pid, uint16_t *dst, int stride, const uint16_t *wire64,
                         int swapped) {
    slot_t *s = slot_of(pid);
    if (s == NULL || s->px == NULL || !s->shown_once) {
        return -ENODEV;
    }
    int w = s->w, h = s->h;
    if (sized(s)) {
        // The sized frame lent or kept, by nearest into its rectangle, as
        // the slot's copy of it would read (sized_in).
        const uint8_t *from = s->lent != NULL ? s->lent : s->kept;
        int g[6];
        sized_at(s->geo, s->glass, g);
        bool le = s->depth == MOY_SCREEN_SLOT_MIXED;
        for (int y = 0; y < h; y++) {
            uint16_t *d = dst + (size_t)y * (size_t)stride;
            memset(d, 0, 2u * (size_t)w);
            if (y < g[3] || y >= g[3] + g[5]) {
                continue;
            }
            const uint8_t *row = from + 2u * (size_t)((y - g[3]) * g[1] / g[5]) * (size_t)g[0];
            for (int x = 0; x < g[4]; x++) {
                const uint8_t *r = row + 2u * (size_t)(x * g[0] / g[4]);
                uint16_t v = (uint16_t)(r[0] | r[1] << 8);
                d[g[2] + x] = le ? wire_of(v, swapped) : v;
            }
        }
        return 0;
    }
    const uint8_t *px = frame_of(s);
    if (s->depth != MOY_SCREEN_SLOT_MIXED && s->depth != 1) {
        for (int y = 0; y < h; y++) {
            memcpy(dst + (size_t)y * (size_t)stride, px + 2u * (size_t)y * (size_t)w,
                   2u * (size_t)w);
        }
        return 0;
    }
    uint16_t lut[256];
    if (s->kind != MOY_SCREEN_SLOT_DIRECT) {
        lut_of(s, lut, wire64, swapped);
    }
    for (int y = 0; y < h; y++) {
        uint16_t *d = dst + (size_t)y * (size_t)stride;
        if (s->kind == MOY_SCREEN_SLOT_DIRECT) {
            const uint8_t *r = px + 2u * (size_t)y * (size_t)w;
            for (int x = 0; x < w; x++) {
                d[x] = wire_of((uint16_t)(r[2 * x] | r[2 * x + 1] << 8), swapped);
            }
        } else {
            const uint8_t *r = px + (size_t)y * (size_t)w;
            for (int x = 0; x < w; x++) {
                d[x] = lut[r[x]];
            }
        }
    }
    return 0;
}
#endif
