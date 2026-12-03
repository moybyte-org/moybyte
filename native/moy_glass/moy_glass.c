// The glass's tables: OWNER, BUF and CANVAS rows, the pool, the window region
// and the kernel epoch (moy_buf.h and moy_canvas.h have the contracts).
//
// One state per image, made by moy_glass_init. The CANVAS table is reserved
// whole, so a canvas row never moves and the gates and the binding's views may
// hold its address.

#include <string.h>

#include "moy_buf.h"
#include "moy_canvas.h"

typedef struct {
    const moy_htab_mem_t *mem;
    const moy_glass_px_t *px;
    moy_htab_t *owners;
    moy_htab_t *bufs;
    moy_htab_t *canvases;
    uint32_t pool_bound;
    uint32_t pool_bytes;
    uint32_t pool_rows;
    uint32_t peak;
    uint32_t evictions;
    uint32_t kepoch;            // the kernel's own draws
    uint8_t *rgn;               // the window region's bytes, NULL with none
    uint32_t rgn_size;          // ...how many, from `rgn` on
    uint8_t *rgn_raw;           // the run the allocator gave, and its size
    uint32_t rgn_raw_n;
    uint32_t rgn_ask;           // the size it was asked at
} glass_t;

static glass_t G;
static uint16_t s_block[MOY_CANVAS_BLOCK];   // the theme's block, wire order
static uint16_t s_nowhere[1];                // where a canvas whose row went draws

int moy_glass_ready(void) {
    return G.bufs != NULL;
}

int moy_glass_init(const moy_htab_mem_t *mem, const moy_glass_px_t *px,
                   uint32_t pool_bound) {
    if (G.bufs != NULL) {
        return MOY_GLASS_OK;
    }
    memset(&G, 0, sizeof(G));
    G.mem = mem;
    G.px = px;
    G.pool_bound = pool_bound;
    G.kepoch = 1u;
    G.owners = moy_htab_new(mem, MOY_KIND_OWNER, MOY_GLASS_ROWS,
                            sizeof(moy_owner_row_t));
    G.bufs = moy_htab_new(mem, MOY_KIND_BUF, MOY_GLASS_ROWS,
                          sizeof(moy_buf_row_t));
    G.canvases = moy_htab_new(mem, MOY_KIND_CANVAS, MOY_GLASS_ROWS,
                              sizeof(moy_canvas_row_t));
    if (G.owners == NULL || G.bufs == NULL || G.canvases == NULL
        || moy_htab_reserve(G.canvases) != MOY_HTAB_OK) {
        moy_htab_free(G.owners);
        moy_htab_free(G.bufs);
        moy_htab_free(G.canvases);
        memset(&G, 0, sizeof(G));
        return MOY_GLASS_NOMEM;
    }
    return MOY_GLASS_OK;
}

static void free_px(moy_buf_row_t *r) {
    if (r->origin == MOY_ORIGIN_REGION) {
        r->px = NULL;               // its span is a gap again
    } else if (r->px != NULL) {
        G.px->release(r->px, r->nbytes);
        r->px = NULL;
    }
}

void moy_glass_deinit(void) {
    if (G.bufs == NULL) {
        return;
    }
    for (uint32_t s = 0; s < moy_htab_slots(G.bufs); s++) {
        if (moy_htab_live(G.bufs, s)) {
            free_px((moy_buf_row_t *)moy_htab_row(G.bufs, s));
        }
    }
    if (G.rgn_raw != NULL) {
        G.px->release(G.rgn_raw, G.rgn_raw_n);
    }
    moy_htab_free(G.owners);
    moy_htab_free(G.bufs);
    moy_htab_free(G.canvases);
    memset(&G, 0, sizeof(G));
}

// -- owners ---------------------------------------------------------------------

int moy_owner_new(uint32_t *h, const char *tag, uint8_t cls) {
    void *row;
    int rc = moy_htab_add(G.owners, h, &row);
    if (rc != MOY_HTAB_OK) {
        return rc;
    }
    moy_owner_row_t *o = row;
    size_t n = strlen(tag);
    memcpy(o->tag, tag, n > MOY_OWNER_TAG ? MOY_OWNER_TAG : n);
    o->cls = cls;
    return MOY_GLASS_OK;
}

int moy_owner_get(uint32_t h, moy_owner_row_t **row) {
    return moy_htab_get(G.owners, h, (void **)row);
}

int moy_owner_reclaim(uint32_t h, uint32_t roles) {
    moy_owner_row_t *o;
    if (h == 0u || moy_owner_get(h, &o) != MOY_HTAB_OK) {
        return MOY_GLASS_STALE;
    }
    for (uint32_t s = 0; s < moy_htab_slots(G.bufs) && o->loans; s++) {
        if (!moy_htab_live(G.bufs, s)) {
            continue;
        }
        moy_buf_row_t *r = moy_htab_row(G.bufs, s);
        if (r->owner == h && (roles == 0u || (roles & (1u << r->role)))) {
            moy_buf_release(moy_htab_handle(G.bufs, s));
        }
    }
    return MOY_GLASS_OK;
}

int moy_owner_end(uint32_t h) {
    int rc = moy_owner_reclaim(h, 0u);
    if (rc != MOY_GLASS_OK) {
        return rc;
    }
    return moy_htab_release(G.owners, h);
}

// -- buffers --------------------------------------------------------------------

static void note_peak(void) {
    uint32_t n = moy_htab_count(G.bufs);
    if (n > G.peak) {
        G.peak = n;
    }
}

static int add_row(uint32_t *h, moy_buf_row_t **out) {
    void *row;
    int rc = moy_htab_add(G.bufs, h, &row);
    if (rc != MOY_HTAB_OK) {
        return rc;
    }
    *out = row;
    note_peak();
    return MOY_GLASS_OK;
}

// A pool row of exactly `nbytes`, or NOSLOT.
static uint32_t pool_find(uint32_t nbytes) {
    for (uint32_t s = 0; s < moy_htab_slots(G.bufs); s++) {
        if (moy_htab_live(G.bufs, s)) {
            moy_buf_row_t *r = moy_htab_row(G.bufs, s);
            if (r->role == MOY_ROLE_POOL && r->nbytes == nbytes) {
                return s;
            }
        }
    }
    return MOY_HTAB_NOSLOT;
}

static void pool_drop(uint32_t slot) {
    moy_buf_row_t *r = moy_htab_row(G.bufs, slot);
    G.pool_bytes -= r->nbytes;
    G.pool_rows--;
    free_px(r);
    moy_htab_release(G.bufs, moy_htab_handle(G.bufs, slot));
}

void moy_glass_evict(void) {
    for (uint32_t s = 0; G.pool_rows && s < moy_htab_slots(G.bufs); s++) {
        if (moy_htab_live(G.bufs, s)
            && ((moy_buf_row_t *)moy_htab_row(G.bufs, s))->role == MOY_ROLE_POOL) {
            pool_drop(s);
        }
    }
}

void moy_glass_set_pool_bound(uint32_t bytes) {
    G.pool_bound = bytes;
    for (uint32_t s = 0; G.pool_bytes > G.pool_bound && s < moy_htab_slots(G.bufs); s++) {
        if (moy_htab_live(G.bufs, s)
            && ((moy_buf_row_t *)moy_htab_row(G.bufs, s))->role == MOY_ROLE_POOL) {
            pool_drop(s);
        }
    }
}

static int owner_class(uint32_t owner, uint8_t *cls) {
    *cls = MOY_CLASS_KERNEL;
    if (owner == 0u) {
        return MOY_GLASS_OK;
    }
    moy_owner_row_t *o;
    if (moy_owner_get(owner, &o) != MOY_HTAB_OK) {
        return MOY_GLASS_STALE;
    }
    *cls = o->cls;
    return MOY_GLASS_OK;
}

static void lend(moy_buf_row_t *r, uint32_t owner, uint8_t cls) {
    r->owner = owner;
    r->cls = cls;
    if (owner != 0u) {
        moy_owner_row_t *o;
        if (moy_owner_get(owner, &o) == MOY_HTAB_OK) {
            o->loans++;
        }
    }
}

int moy_buf_new(uint32_t *h, size_t nbytes, uint8_t role, uint32_t owner) {
    uint8_t cls;
    if (nbytes == 0u || nbytes > 0x7fffffffu || role == 0u
        || role >= MOY_ROLE_POOL) {
        return MOY_GLASS_BAD;
    }
    if (owner_class(owner, &cls) != MOY_GLASS_OK) {
        return MOY_GLASS_STALE;
    }
    uint8_t *px = NULL;
    uint8_t origin = MOY_ORIGIN_ALLOC;
    uint32_t s = pool_find((uint32_t)nbytes);
    if (s != MOY_HTAB_NOSLOT) {
        // The pooled row goes and a fresh one takes its bytes, so a handle to
        // the buffer's last loan never validates against this one.
        moy_buf_row_t *p = moy_htab_row(G.bufs, s);
        px = p->px;
        p->px = NULL;
        G.pool_bytes -= p->nbytes;
        G.pool_rows--;
        moy_htab_release(G.bufs, moy_htab_handle(G.bufs, s));
        memset(px, 0, nbytes);
        origin = MOY_ORIGIN_POOL;
    } else {
        if (moy_htab_full(G.bufs)) {
            return MOY_GLASS_FULL;
        }
        px = G.px->alloc(nbytes);
        if (px == NULL && G.pool_rows) {
            G.evictions++;
            moy_glass_evict();
            px = G.px->alloc(nbytes);
        }
        if (px == NULL) {
            return MOY_GLASS_NOMEM;
        }
    }
    moy_buf_row_t *r;
    int rc = add_row(h, &r);
    if (rc != MOY_GLASS_OK) {
        G.px->release(px, nbytes);
        return rc;
    }
    r->px = px;
    r->nbytes = (uint32_t)nbytes;
    r->role = role;
    r->origin = origin;
    lend(r, owner, cls);
    return MOY_GLASS_OK;
}

int moy_buf_heap(uint32_t *h, size_t nbytes, uint8_t role, uint32_t owner) {
    uint8_t cls;
    if (nbytes > 0x7fffffffu || role == 0u || role >= MOY_ROLE_POOL) {
        return MOY_GLASS_BAD;
    }
    if (owner_class(owner, &cls) != MOY_GLASS_OK) {
        return MOY_GLASS_STALE;
    }
    moy_buf_row_t *r;
    int rc = add_row(h, &r);
    if (rc != MOY_GLASS_OK) {
        return rc;
    }
    r->nbytes = (uint32_t)nbytes;
    r->role = role;
    r->origin = MOY_ORIGIN_HEAP;
    lend(r, owner, cls);
    return MOY_GLASS_OK;
}

int moy_buf_get(uint32_t h, moy_buf_row_t **row) {
    if (G.bufs == NULL) {
        return MOY_GLASS_STALE;
    }
    return moy_htab_get(G.bufs, h, (void **)row);
}

int moy_buf_set_holder(uint32_t h, uint32_t holder) {
    moy_buf_row_t *r;
    if (moy_buf_get(h, &r) != MOY_HTAB_OK) {
        return MOY_GLASS_STALE;
    }
    r->holder = holder;
    return MOY_GLASS_OK;
}

// Every canvas pointed at BUF row `h` draws nowhere from now on: the row's
// pixels go back to the allocator or the pool, and the pool lends them to the
// next buffer of their size. One pixel of capacity clips every draw away, as
// a released layer's canvas does (device_canvas._NO_PIXELS).
static void unpoint(uint32_t h) {
    if (G.canvases == NULL) {
        return;
    }
    for (uint32_t s = 0; s < moy_htab_slots(G.canvases); s++) {
        if (!moy_htab_live(G.canvases, s)) {
            continue;
        }
        moy_canvas_row_t *c = moy_htab_row(G.canvases, s);
        if (c->buf == h) {
            c->px = s_nowhere;
            c->cap = 1u;
            c->buf = 0u;
        }
    }
}

int moy_buf_release(uint32_t h) {
    moy_buf_row_t *r;
    if (moy_buf_get(h, &r) != MOY_HTAB_OK || r->role == MOY_ROLE_POOL) {
        return MOY_GLASS_STALE;
    }
    unpoint(h);
    if (r->owner != 0u) {
        moy_owner_row_t *o;
        if (moy_owner_get(r->owner, &o) == MOY_HTAB_OK && o->loans) {
            o->loans--;
        }
    }
    // A lent layer waits in the pool for the next of its size, while the pool
    // has room; a window, a bake, a scratch and a HEAP row are let go.
    int keep = r->px != NULL && r->owner != 0u && r->role == MOY_ROLE_LAYER
               && r->origin != MOY_ORIGIN_REGION
               && G.pool_bytes + r->nbytes <= G.pool_bound;
    if (!keep) {
        free_px(r);
        return moy_htab_release(G.bufs, h);
    }
    uint8_t *px = r->px;
    uint32_t n = r->nbytes;
    r->px = NULL;
    moy_htab_release(G.bufs, h);
    uint32_t ph;
    moy_buf_row_t *p;
    if (add_row(&ph, &p) != MOY_GLASS_OK) {     // the slot just freed: never
        G.px->release(px, n);
        return MOY_GLASS_OK;
    }
    p->px = px;
    p->nbytes = n;
    p->role = MOY_ROLE_POOL;
    p->origin = MOY_ORIGIN_POOL;
    p->cls = MOY_CLASS_KERNEL;
    G.pool_bytes += n;
    G.pool_rows++;
    return MOY_GLASS_OK;
}

// -- the window region ----------------------------------------------------------

typedef struct {
    uint32_t off;
    uint32_t len;
} span_t;

static uint32_t rgn_round(uint32_t n) {
    return (n + MOY_REGION_ALIGN - 1u) & ~(MOY_REGION_ALIGN - 1u);
}

// The region's live rows as spans in address order, into `out`; their count.
static uint32_t rgn_spans(span_t out[MOY_REGION_ROWS]) {
    uint32_t n = 0u;
    for (uint32_t s = 0; G.rgn != NULL && s < moy_htab_slots(G.bufs); s++) {
        if (!moy_htab_live(G.bufs, s)) {
            continue;
        }
        moy_buf_row_t *r = moy_htab_row(G.bufs, s);
        if (r->origin != MOY_ORIGIN_REGION || r->px == NULL || n == MOY_REGION_ROWS) {
            continue;
        }
        span_t v = { (uint32_t)(r->px - G.rgn), rgn_round(r->nbytes) };
        uint32_t i = n++;
        while (i > 0u && out[i - 1u].off > v.off) {
            out[i] = out[i - 1u];
            i--;
        }
        out[i] = v;
    }
    return n;
}

// The gaps between `n` spans: the free total, the largest gap, and in `*at`
// the start of the smallest gap of at least `need` bytes (UINT32_MAX: none).
static uint32_t rgn_gaps(const span_t *sp, uint32_t n, uint32_t need,
                         uint32_t *largest, uint32_t *at) {
    uint32_t free_ = 0u, big = 0u, best = UINT32_MAX, pos = 0u;
    *at = UINT32_MAX;
    for (uint32_t i = 0; i <= n; i++) {
        uint32_t end = i < n ? sp[i].off : G.rgn_size;
        uint32_t gap = end - pos;
        free_ += gap;
        if (gap > big) {
            big = gap;
        }
        if (need != 0u && gap >= need && gap < best) {
            best = gap;
            *at = pos;
        }
        if (i < n) {
            pos = sp[i].off + sp[i].len;
        }
    }
    *largest = big;
    return free_;
}

int moy_region_set(uint32_t nbytes) {
    nbytes = rgn_round(nbytes);
    if (G.bufs == NULL) {
        return MOY_GLASS_STALE;
    }
    if (nbytes == G.rgn_ask) {
        return MOY_GLASS_OK;
    }
    span_t sp[MOY_REGION_ROWS];
    if (rgn_spans(sp) != 0u) {
        return MOY_GLASS_BAD;
    }
    if (G.rgn_raw != NULL) {
        G.px->release(G.rgn_raw, G.rgn_raw_n);
    }
    G.rgn = G.rgn_raw = NULL;
    G.rgn_size = G.rgn_raw_n = G.rgn_ask = 0u;
    if (nbytes == 0u) {
        return MOY_GLASS_OK;
    }
    // The allocator's own run for it (moy_glass_px_t.run), its base aligned
    // inside; a plain allocation where it names none.
    size_t n = G.px->run != NULL ? G.px->run(nbytes) : nbytes;
    void *(*get)(size_t) = G.px->block != NULL ? G.px->block : G.px->alloc;
    uint8_t *raw = get(n);
    if (raw == NULL && G.pool_rows) {
        G.evictions++;
        moy_glass_evict();
        raw = get(n);
    }
    if (raw == NULL) {
        return MOY_GLASS_NOMEM;
    }
    uintptr_t at = ((uintptr_t)raw + MOY_REGION_ALIGN - 1u) & ~(uintptr_t)(MOY_REGION_ALIGN - 1u);
    G.rgn_raw = raw;
    G.rgn_raw_n = (uint32_t)n;
    G.rgn = (uint8_t *)at;
    G.rgn_size = ((uint32_t)n - (uint32_t)(at - (uintptr_t)raw)) & ~(MOY_REGION_ALIGN - 1u);
    G.rgn_ask = nbytes;
    if (G.px->block != NULL) {
        memset(G.rgn, 0, G.rgn_size);
    }
    return MOY_GLASS_OK;
}

int moy_buf_carve(uint32_t *h, size_t nbytes, uint32_t owner) {
    uint8_t cls;
    if (nbytes == 0u || nbytes > 0x7fffffffu) {
        return MOY_GLASS_BAD;
    }
    if (owner_class(owner, &cls) != MOY_GLASS_OK) {
        return MOY_GLASS_STALE;
    }
    span_t sp[MOY_REGION_ROWS];
    uint32_t n = rgn_spans(sp);
    if (n == MOY_REGION_ROWS) {
        return MOY_GLASS_FULL;
    }
    uint32_t largest, at;
    rgn_gaps(sp, n, rgn_round((uint32_t)nbytes), &largest, &at);
    if (G.rgn == NULL || at == UINT32_MAX) {
        return MOY_GLASS_NOMEM;
    }
    moy_buf_row_t *r;
    int rc = add_row(h, &r);
    if (rc != MOY_GLASS_OK) {
        return rc;
    }
    r->px = G.rgn + at;
    memset(r->px, 0, nbytes);
    r->nbytes = (uint32_t)nbytes;
    r->role = MOY_ROLE_LAYER;
    r->origin = MOY_ORIGIN_REGION;
    lend(r, owner, cls);
    return MOY_GLASS_OK;
}

void moy_region_stats(uint32_t out[4]) {
    span_t sp[MOY_REGION_ROWS];
    uint32_t n = G.bufs != NULL ? rgn_spans(sp) : 0u;
    uint32_t largest, at;
    out[0] = G.rgn_size;
    out[1] = G.rgn != NULL ? rgn_gaps(sp, n, 0u, &largest, &at) : 0u;
    out[2] = G.rgn != NULL ? largest : 0u;
    out[3] = n;
}

uint32_t moy_buf_slots(void) {
    return G.bufs ? moy_htab_slots(G.bufs) : 0u;
}

uint32_t moy_buf_at(uint32_t slot) {
    return G.bufs ? moy_htab_at(G.bufs, slot) : 0u;
}

void moy_glass_stats(moy_glass_stats_t *out) {
    memset(out, 0, sizeof(*out));
    if (G.bufs == NULL) {
        return;
    }
    out->rows = moy_htab_count(G.bufs);
    out->peak = G.peak;
    out->pool_rows = G.pool_rows;
    out->pool_bytes = G.pool_bytes;
    out->pool_bound = G.pool_bound;
    out->owners = moy_htab_count(G.owners);
    out->evictions = G.evictions;
    for (uint32_t s = 0; s < moy_htab_slots(G.bufs); s++) {
        if (!moy_htab_live(G.bufs, s)) {
            continue;
        }
        moy_buf_row_t *r = moy_htab_row(G.bufs, s);
        if (r->role == MOY_ROLE_POOL) {
            continue;
        }
        if (r->origin == MOY_ORIGIN_HEAP) {
            out->heap_rows++;
            out->heap_bytes += r->nbytes;
        }
        if (r->cls == MOY_CLASS_KERNEL) {
            out->kernel_bytes += r->nbytes;
        } else {
            out->cart_bytes += r->nbytes;
        }
    }
    if (G.px->free_total != NULL) {
        out->px_free = (uint32_t)G.px->free_total();
    }
    if (G.px->largest != NULL) {
        out->px_largest = (uint32_t)G.px->largest();
    }
}

void moy_glass_end_owners(void) {
    for (uint32_t s = 0; G.owners && s < moy_htab_slots(G.owners); s++) {
        uint32_t h = moy_htab_at(G.owners, s);
        if (h != 0u) {
            moy_owner_end(h);
        }
    }
}

// -- canvases -------------------------------------------------------------------

int moy_canvas_new(uint32_t *h, uint16_t w, uint16_t h_px, uint32_t caps,
                   uint32_t owner) {
    void *row;
    int rc = moy_htab_add(G.canvases, h, &row);
    if (rc != MOY_HTAB_OK) {
        return rc;
    }
    moy_canvas_row_t *c = row;
    c->w = w;
    c->h = h_px;
    c->caps = caps;
    c->owner = owner;
    c->st[MOY_ST_W] = w;
    c->st[MOY_ST_H] = h_px;
    c->st[MOY_ST_CX1] = w;
    c->st[MOY_ST_CY1] = h_px;
    c->st[MOY_ST_FONT_SCALE] = 1;
    memcpy(&c->pal[MOY_CANVAS_PAL - MOY_CANVAS_BLOCK], s_block, sizeof(s_block));
    return MOY_GLASS_OK;
}

uint8_t moy_canvas_cmask = MOY_CANVAS_PAL - 1;

void moy_canvas_cart(int on) {
    moy_canvas_cmask = on ? MOY_CANVAS_BLOCK - 1 : MOY_CANVAS_PAL - 1;
}

uint16_t *moy_canvas_block_words(void) {
    return s_block;
}

void moy_canvas_block(const uint16_t block[MOY_CANVAS_BLOCK]) {
    if (block == NULL) {
        memset(s_block, 0, sizeof(s_block));
    } else {
        memcpy(s_block, block, sizeof(s_block));
    }
    if (G.canvases == NULL) {
        return;
    }
    for (uint32_t i = 0; i < G.canvases->used; i++) {
        if (moy_htab_live(G.canvases, i)) {
            moy_canvas_row_t *c = moy_htab_row(G.canvases, i);
            memcpy(&c->pal[MOY_CANVAS_PAL - MOY_CANVAS_BLOCK], s_block, sizeof(s_block));
        }
    }
}

int moy_canvas_get(uint32_t h, moy_canvas_row_t **row) {
    if (G.canvases == NULL) {
        return MOY_GLASS_STALE;
    }
    return moy_htab_get(G.canvases, h, (void **)row);
}

int moy_canvas_point(uint32_t h, uint16_t *px, uint32_t cap, uint32_t buf) {
    moy_canvas_row_t *c;
    if (moy_canvas_get(h, &c) != MOY_HTAB_OK) {
        return MOY_GLASS_STALE;
    }
    c->px = px;
    c->cap = cap;
    c->buf = buf;
    return MOY_GLASS_OK;
}

int moy_canvas_release(uint32_t h) {
    if (G.canvases == NULL) {
        return MOY_GLASS_STALE;
    }
    return moy_htab_release(G.canvases, h);
}

const moy_htab_t *moy_canvas_table(void) {
    return G.canvases;
}

uint32_t moy_canvas_word(uint32_t h) {
    uint32_t s = moy_htab_slot_of(G.canvases, h);
    return s == MOY_HTAB_NOSLOT ? 0u : G.canvases->meta[s];
}

uint32_t moy_canvas_count(void) {
    return G.canvases ? moy_htab_count(G.canvases) : 0u;
}

// -- the kernel epoch -----------------------------------------------------------

uint32_t moy_glass_kernel_epoch(void) {
    return G.kepoch;
}

void moy_glass_kernel_bump(void) {
    G.kepoch = G.kepoch >= 0x7fffffffu ? 2u : G.kepoch + 1u;
}
