// The code area: its extents, its one writer, LittleFS's growth over it, and
// the module that runs a compiled Python cart's code in place (moy_code.h).

#include "moy_cold.h"
#include "py/mpconfig.h"
#if MICROPY_VFS_LFS2

#include <string.h>

#include "moy_cat.h"
#include "moy_code.h"
#include "moy_fs.h"
#include "moy_vol.h"

#include "py/bc.h"
#include "py/emitglue.h"
#include "py/mperrno.h"
#include "py/objarray.h"
#include "py/persistentcode.h"
#include "py/mphal.h"
#include "py/reader.h"

#if defined(CONFIG_IDF_TARGET_ESP32S3) || defined(CONFIG_IDF_TARGET_ESP32P4) \
    || defined(CONFIG_IDF_TARGET_ESP32C3)
#include "esp_cache.h"
#include "esp_mmu_map.h"
#include "soc/ext_mem_defs.h"
#endif
#include "py/runtime.h"

// THE GIVE-BACK (moy_code.h) lowers LittleFS's count through lfs2_fs_grow,
// which takes a smaller one only where littlefs is built with
// LFS2_SHRINKNONRELOCATING, as this module's build gives every source of its
// image (micropython.cmake, micropython.mk). MicroPython's qstr pass
// (NO_QSTR) reads sources without a usermod's definitions.
#if !defined(LFS2_SHRINKNONRELOCATING) && !defined(NO_QSTR)
#error "the give-back needs littlefs's LFS2_SHRINKNONRELOCATING (native/moy_store/micropython.cmake)"
#endif

// THE FLOOR (moy_code.h): the bytes at the partition's end LittleFS never
// grows into, board.toml's [store] code_floor_kib; the unix port's medium
// sets its own (moy_code.floor). Never less than the area's last sector.
static uint32_t s_floor = MOY_CODE_FLOOR_KIB * 1024u;
#define MOY_ENOENT 2
#define MOY_EACCES 13

// The key a Lua chunk's signature verifies under: the release's public half,
// built in (MOY_CODE_LUA_PUB, 32 comma-separated bytes), or the host's test
// key on the unix port (tests/test_code_area.py signs with its secret half).
// An image with neither commits no Lua extent.
#if defined(MOY_CODE_LUA_PUB)
static const uint8_t s_lua_pub[][32] = {
    { MOY_CODE_LUA_PUB },
    #ifdef MOY_CODE_LUA_BENCH_PUB
    { MOY_CODE_LUA_BENCH_PUB },         // a bench image's own (tools/bench_keys.py)
    #endif
};
#define LUA_KEYS s_lua_pub
#elif defined(MOY_CODE_LUA_TEST_KEY)
static const uint8_t s_lua_pub[][32] = { {
    0xc4, 0x93, 0xa4, 0x85, 0xe0, 0x70, 0xca, 0x16, 0x17, 0x59, 0x38, 0x7c, 0x54, 0x02, 0xef, 0xbb,
    0xdf, 0xcd, 0xb8, 0x99, 0x5f, 0xfa, 0xe3, 0x28, 0xf6, 0x5e, 0xea, 0x2b, 0x3e, 0xea, 0x14, 0x39,
} };
#define LUA_KEYS s_lua_pub
#endif
// The links' Ed25519 (native/moy_net/moy_crypto.h), where the image has them.
#if __has_include("moy_crypto.h")
#include "moy_crypto.h"
#else
int32_t moy_crypto_ed25519_verify(const void *pub, size_t pn, const void *p, size_t n, const void *sig, size_t gn);
#endif
#pragma weak moy_crypto_ed25519_verify
// The compiled tier's admission (modmoy_wasm.c), where the image has the tier,
// and the native tier's (native/moy_elf/modmoy_xip.c).
#pragma weak moy_code_admit_aot
#pragma weak moy_code_admit_elf

// A Lua chunk's image (native/moy_lua/lua/lrom.h): its functions whole in
// the extent beside the chunk, where the image has the Lua VM.
#if __has_include("lrom.h")
#include "lrom.h"
#else
typedef int (*lua_RomRead)(void *ud, void *buf, size_t n);
typedef int (*lua_RomWrite)(void *ud, size_t off, const void *p, size_t n);
size_t lua_romsize(lua_RomRead read, void *ud, size_t n, const void *const *after, int nafter);
int lua_rombuild(const void *chunk, size_t n, const void *at, size_t size, const void *const *after, int nafter, lua_RomWrite write, void *ud);
size_t lua_romcheck(const void *img, size_t room);
int lua_romafter(const void *img, const void **after);
int lua_romfits(const void *img, const void *const *after, int n);
#endif
#pragma weak lua_romsize
#pragma weak lua_rombuild
#pragma weak lua_romcheck
#pragma weak lua_romafter
#pragma weak lua_romfits
#ifdef LUAI_MAXROM
_Static_assert(MOY_CODE_AFTER == LUAI_MAXROM - 1, "moy_code.h's MOY_CODE_AFTER is lrom.h's");
#endif
#define IMAGED 1u                           // a Lua extent's `pad`: its image was tried

// An extent's offset as these tables keep it: in sectors, 0 for none (an area
// starts past its LittleFS). Static RAM on every board, the C3's included.
typedef uint16_t sect_t;
static sect_t sect(uint32_t at) {
    return (sect_t)(at / MOY_CODE_SECTOR);
}
static sect_t s_pins[MOY_CODE_PINS];        // the pinned extents, 0 free
// Every extent pinned since the reset: MicroPython's loader interns a name it
// reads from mapped bytes in place, and a long constant becomes a str over
// them, both for the rest of the boot (persistentcode.c, MICROPY_VFS_ROM). So
// an extent that ran keeps its bytes until a reset, live or dropped.
static sect_t s_held[MOY_CODE_HELD];
// THE RUNS' HOLDS. A compiled module and a C module run from their extent
// for their run alone: WAMR's text, and a C module's text and the GOT its
// start filled, point into it until the module unloads, and nothing does
// after. So moy_code_aot and moy_code_elf count a use of the extent, and a
// Lua state one of each extent it points into (moy_code.h, THE STATES'
// USES), where a Python one is held until the reset; moy_code_done and
// moy_code_uses_end let the uses go: an extent with a use left is held, and
// one with none is the cache an install's eviction may take.
static struct {
    sect_t at;
    uint16_t uses;
} s_runs[MOY_CODE_PINS];
static uint32_t s_seq;                      // the highest seq seen, 0 before a walk

// -- the walk -----------------------------------------------------------------

typedef struct {
    moy_kvol_raw_t raw;
    uint32_t lo, hi;                        // the area, bytes
} area_t;

// The lowest offset LittleFS may reach: the floor's start.
static uint32_t cap_of(const area_t *a) {
    uint32_t floor = s_floor < MOY_CODE_SECTOR ? MOY_CODE_SECTOR : s_floor;
    return a->hi > floor ? a->hi - floor : 0u;
}

// The area: the store's partition past its LittleFS.
static bool area_of(area_t *a) {
    if (!moy_kvol_raw(&a->raw)) {
        return false;
    }
    a->lo = a->raw.lfs->block_count * MOY_CODE_SECTOR;
    a->hi = a->raw.blocks * MOY_CODE_SECTOR;
    return a->lo < a->hi && a->hi <= a->raw.mapped && a->raw.blocks <= UINT16_MAX;
}

// Where offset `at` of the area reads through the cache.
static const uint8_t *at_map(const area_t *a, uint32_t at) {
    return a->raw.map + at;
}

bool moy_code_area(uint32_t *lo, uint32_t *hi) {
    area_t a;
    if (!area_of(&a)) {
        return false;
    }
    *lo = a.lo;
    *hi = a.hi;
    return true;
}

bool moy_code_exists(void) {
    area_t a;
    return moy_kvol_up() && area_of(&a);
}

static bool pinned(uint32_t at) {
    for (int i = 0; i < MOY_CODE_PINS; i++) {
        if (s_pins[i] == sect(at)) {
            return true;
        }
    }
    return false;
}

// Whether something runs from `at` now: a restart does not end its use for
// good, as what runs by itself starts again.
static bool runs(uint32_t at) {
    for (int i = 0; i < MOY_CODE_PINS; i++) {
        if (s_runs[i].at == sect(at) && s_runs[i].uses > 0u) {
            return true;
        }
    }
    return pinned(at);
}

static bool held(uint32_t at) {
    for (int i = 0; i < MOY_CODE_HELD; i++) {
        if (s_held[i] == sect(at)) {
            return true;
        }
    }
    return runs(at);
}

// A use of `at` for a run: false when as many extents are in use already.
static bool use(uint32_t at) {
    int free = -1;
    for (int i = 0; i < MOY_CODE_PINS; i++) {
        if (s_runs[i].at == sect(at) && s_runs[i].uses > 0u) {
            s_runs[i].uses++;
            return true;
        }
        if (free < 0 && s_runs[i].uses == 0u) {
            free = i;
        }
    }
    if (free < 0) {
        return false;
    }
    s_runs[free].at = sect(at);
    s_runs[free].uses = 1u;
    return true;
}

// `at` held until the reset: false when the boot's table is full.
static bool hold(uint32_t at) {
    if (at % MOY_CODE_SECTOR != 0u) {
        return false;                       // no extent starts there
    }
    if (held(at)) {
        return true;
    }
    for (int i = 0; i < MOY_CODE_HELD; i++) {
        if (s_held[i] == 0u) {
            s_held[i] = sect(at);
            return true;
        }
    }
    return false;
}

// A run's use of `at` given back.
static void unuse(uint32_t at) {
    for (int i = 0; i < MOY_CODE_PINS; i++) {
        if (s_runs[i].at == sect(at) && s_runs[i].uses > 0u) {
            s_runs[i].uses--;
            return;
        }
    }
}

// `at` kept for the state `u` records: a use recorded there, else held
// until the reset (THE STATES' USES). False when neither can be had.
static bool keep(uint32_t at, moy_code_uses_t *u) {
    if (u != NULL && u->n < MOY_CODE_USES && use(at)) {
        u->at[u->n++] = at;
        return true;
    }
    return hold(at);
}

void moy_code_uses_end(moy_code_uses_t *u) {
    if (u == NULL || u->n == 0u) {
        return;
    }
    moy_store_lock();
    for (int i = 0; i < u->n; i++) {
        unuse(u->at[i]);
    }
    u->n = 0;
    moy_store_unlock();
}

void moy_code_reset(void) {
    memset(s_pins, 0, sizeof(s_pins));
    memset(s_held, 0, sizeof(s_held));
    memset(s_runs, 0, sizeof(s_runs));
    s_seq = 0;
}

static uint32_t word_at(const area_t *a, uint32_t at) {
    uint32_t w;
    memcpy(&w, at_map(a, at), 4);
    return w;
}

// The header at `at`, when one is there whole and its CRC holds.
static const moy_code_head_t *head_at(const area_t *a, uint32_t at) {
    const moy_code_head_t *h = (const moy_code_head_t *)at_map(a, at);
    if (h->magic != MOY_CODE_MAGIC || h->version != MOY_CODE_VERSION
        || h->sectors == 0 || h->key_n > MOY_CODE_KEY_MAX
        || h->sectors > (a->hi - at) / MOY_CODE_SECTOR
        || h->size > h->sectors * MOY_CODE_SECTOR - MOY_CODE_PAYLOAD
        || moy_fs_crc32(0, h, offsetof(moy_code_head_t, crc)) != h->crc) {
        return NULL;
    }
    return h;
}

static bool live(const area_t *a, uint32_t at) {
    return word_at(a, at + MOY_CODE_COMMIT_AT) == MOY_CODE_COMMITTED
           && word_at(a, at + MOY_CODE_DEAD_AT) == 0xffffffffu;
}

// Each extent that holds its sectors -- live, or held whatever its state --
// bottom up. A sector no such extent starts at is free; a dead extent's
// sectors are walked one by one, since a later put may have taken part of it.
static int walk(const area_t *a, int (*fn)(void *ctx, const moy_code_ext_t *x), void *ctx) {
    for (uint32_t at = a->lo; at < a->hi;) {
        const moy_code_head_t *h = head_at(a, at);
        if (h != NULL && h->seq > s_seq) {
            s_seq = h->seq;
        }
        if (h != NULL && (live(a, at) || held(at))) {
            moy_code_ext_t x = { at, h, pinned(at), held(at) };
            int rc = fn(ctx, &x);
            if (rc != 0) {
                return rc;
            }
            at += h->sectors * MOY_CODE_SECTOR;
        } else {
            at += MOY_CODE_SECTOR;
        }
    }
    return 0;
}

typedef struct {
    int (*fn)(void *ctx, const moy_code_ext_t *x);
    void *ctx;
} each_t;

static int each_live(void *ctx, const moy_code_ext_t *x) {
    each_t *e = ctx;
    area_t a;
    if (!area_of(&a) || !live(&a, x->at)) {
        return 0;                           // a held dead one holds sectors, no code
    }
    return e->fn(e->ctx, x);
}

int moy_code_each(int (*fn)(void *ctx, const moy_code_ext_t *x), void *ctx) {
    area_t a;
    if (!area_of(&a)) {
        return 0;
    }
    each_t e = { fn, ctx };
    return walk(&a, each_live, &e);
}

// -- the writer -----------------------------------------------------------------

typedef struct {
    uint32_t want;                          // bytes
    uint32_t top;                           // the run below the next extent starts here
    uint32_t best;                          // the highest run that fits: its end, 0 none
    uint32_t stop;                          // where LittleFS's growth ends: the lowest extent in use, or `cap`
    uint32_t after;                         // ...and after a restart: the lowest that runs now
    uint32_t bottom;                        // the lowest extent's offset
    uint32_t cap;                           // the floor's start (cap_of)
} fit_t;

static int fit_step(void *ctx, const moy_code_ext_t *x) {
    fit_t *f = ctx;
    if (x->at - f->top >= f->want) {
        f->best = x->at;                    // bottom up: the last that fits is the highest
    }
    if (f->bottom == 0) {
        f->bottom = x->at;
    }
    f->top = x->at + x->head->sectors * MOY_CODE_SECTOR;
    if (x->held && x->at < f->stop) {
        f->stop = x->at;
    }
    if (x->held && x->at < f->after && runs(x->at)) {
        f->after = x->at;
    }
    return 0;
}

static void fit(const area_t *a, fit_t *f) {
    f->top = a->lo;
    f->best = 0;
    f->bottom = 0;
    f->cap = cap_of(a);
    f->stop = f->after = f->cap;
    walk(a, fit_step, f);
    if (a->hi - f->top >= f->want) {
        f->best = a->hi;
    }
    if (f->bottom == 0) {
        f->bottom = a->hi;
    }
}

// A payload's source: programs its `n` bytes at `at`, 0 or a negative errno;
// `read` hands its next `n` bytes over (0 when it did), and `rewind` goes
// back to its first (a Lua chunk is read once to measure its image).
typedef int (*fill_fn)(void *ctx, uint32_t at, uint32_t n);
typedef struct {
    fill_fn fill;
    int (*read)(void *ctx, void *buf, size_t n);
    int (*rewind)(void *ctx);
    void *ctx;
} src_t;

// Where a Lua extent's image starts after its payload's `n` bytes.
static uint32_t image_at(uint32_t n) {
    return MOY_CODE_PAYLOAD + ((n + 7u) & ~7u);
}

// The image's bytes programmed at the partition's offset `base`, a page at a
// time: the build writes them in order, and its header last.
typedef struct {
    uint32_t base;
    uint32_t at, n;                         // the page buffered: its image offset, bytes
    int bad;
    uint8_t page[256];
} img_out_t;

static void img_flush(img_out_t *o) {
    if (o->n > 0 && !o->bad && moy_kvol_prog(o->base + o->at, o->page, o->n) != 0) {
        o->bad = 1;
    }
    o->at += o->n;
    o->n = 0;
}

static int img_write(void *ud, size_t off, const void *p, size_t n) {
    img_out_t *o = ud;
    const uint8_t *b = p;
    if (off != o->at + o->n) {
        img_flush(o);
        o->at = (uint32_t)off;
    }
    while (n > 0 && !o->bad) {
        size_t k = sizeof(o->page) - o->n < n ? sizeof(o->page) - o->n : n;
        memcpy(o->page + o->n, b, k);
        o->n += (uint32_t)k;
        b += k;
        n -= k;
        if (o->n == sizeof(o->page)) {
            img_flush(o);
        }
    }
    return o->bad;
}

// The image of the Lua chunk an extent's payload holds (its `n` bytes, the
// signature's after them), built after the images `after[0..nafter)`: its
// size measured from the source, 0 for none.
static size_t lua_image_size(const src_t *src, size_t n, const void *const *after, int nafter) {
    if (lua_romsize == NULL || n <= MOY_CODE_SIG_N) {
        return 0;
    }
    size_t size = lua_romsize(src->read, src->ctx, n - MOY_CODE_SIG_N, after, nafter);
    return src->rewind(src->ctx) == 0 ? size : 0;
}

typedef struct {
    const area_t *a;
    const uint8_t *want;
    uint32_t at;
} image_find_t;

static int image_find_step(void *ctx, const moy_code_ext_t *x) {
    image_find_t *f = ctx;
    if (x->head->kind == MOY_CODE_KIND_LUA && at_map(f->a, x->at) + image_at(x->head->size) == f->want) {
        f->at = x->at;
        return 1;
    }
    return 0;
}

// The extent whose image lies at `p`, or 0.
static uint32_t extent_of_image(const area_t *a, const void *p) {
    image_find_t f = { a, p, 0 };
    walk(a, image_find_step, &f);
    return f.at;
}

static int image_of(const area_t *a, uint32_t at, const uint32_t *after, int nafter,
                    const void **img, uint32_t *uses, int *nuses, int depth);

// The images of the extents `after[0..nafter)` that have one which holds
// (image_of), in order, into `img` and their extents into `ext`: how many.
static int images_after(const area_t *a, const uint32_t *after, int nafter, const void **img,
                        uint32_t *ext, int depth) {
    int n = 0;
    for (int i = 0; i < nafter && n < MOY_CODE_AFTER; i++) {
        uint32_t uses[MOY_CODE_AFTER];
        int nuses;
        if (image_of(a, after[i], NULL, 0, &img[n], uses, &nuses, depth + 1) == MOY_CODE_IMAGE_OK) {
            ext[n++] = after[i];
        }
    }
    return n;
}

// A live Lua extent's image (moy_code_image's answer, holding nothing):
// its own checks (lua_romcheck), then the images it was built after, each
// an image of this area that holds, as it was then. Those are the images of
// the extents `after[0..nafter)` where `after` is given (the order its
// service loads them in), else the ones its header names, found by where
// they lie; their extents go into `uses`.
static int image_of(const area_t *a, uint32_t at, const uint32_t *after, int nafter,
                    const void **img, uint32_t *uses, int *nuses, int depth) {
    const moy_code_head_t *h = at >= a->lo && at < a->hi ? head_at(a, at) : NULL;
    *nuses = 0;
    if (h == NULL || !live(a, at) || h->kind != MOY_CODE_KIND_LUA || lua_romcheck == NULL
        || lua_romafter == NULL || lua_romfits == NULL) {
        return MOY_CODE_IMAGE_NONE;
    }
    uint32_t from = image_at(h->size), room = h->sectors * MOY_CODE_SECTOR;
    const uint8_t *p = at_map(a, at) + from;
    if (!(h->pad & IMAGED)) {
        return MOY_CODE_IMAGE_STALE;        // written before images were made
    }
    if (from + 16u > room) {
        return MOY_CODE_IMAGE_NONE;
    }
    if (lua_romcheck(p, room - from) == 0) {
        // erased: none was made; else another VM's, or for another address
        return *(const uint32_t *)p == 0xffffffffu ? MOY_CODE_IMAGE_NONE : MOY_CODE_IMAGE_STALE;
    }
    const void *want[MOY_CODE_AFTER];
    int n;
    if (depth > MOY_CODE_AFTER) {
        return MOY_CODE_IMAGE_STALE;
    }
    if (after != NULL) {
        n = images_after(a, after, nafter, want, uses, depth);
    } else {
        n = lua_romafter(p, want);
        for (int i = 0; i < n; i++) {
            uint32_t e = extent_of_image(a, want[i]), u[MOY_CODE_AFTER];
            const void *q;
            int k;
            if (e == 0 || image_of(a, e, NULL, 0, &q, u, &k, depth + 1) != MOY_CODE_IMAGE_OK
                || q != want[i]) {
                return MOY_CODE_IMAGE_STALE;    // one it was built after is gone
            }
            uses[i] = e;
        }
    }
    if (!lua_romfits(p, want, n)) {
        return MOY_CODE_IMAGE_STALE;        // built after others, or after them as they were
    }
    *nuses = n;
    *img = p;
    return MOY_CODE_IMAGE_OK;
}

// Whether a written Lua payload's signature holds, read where it lies.
static bool signed_ok(const area_t *a, uint32_t at, size_t n) {
    #ifdef LUA_KEYS
    if (moy_crypto_ed25519_verify == NULL || n <= MOY_CODE_SIG_N) {
        return false;
    }
    const uint8_t *p = at_map(a, at) + MOY_CODE_PAYLOAD;
    for (size_t i = 0; i < sizeof(LUA_KEYS) / sizeof(LUA_KEYS[0]); i++) {
        if (moy_crypto_ed25519_verify(LUA_KEYS[i], sizeof(LUA_KEYS[i]), p, n - MOY_CODE_SIG_N,
                                      p + n - MOY_CODE_SIG_N, MOY_CODE_SIG_N) == 1) {
            return true;
        }
    }
    return false;
    #else
    (void)a, (void)at, (void)n;
    return false;
    #endif
}

// Whether a written AOT payload passes the compiled tier's admission, read
// where it lies.
static bool admitted_aot(const area_t *a, uint32_t at, size_t n) {
    return moy_code_admit_aot != NULL && n > 0
           && moy_code_admit_aot(at_map(a, at) + MOY_CODE_PAYLOAD, n);
}

// Whether a written C module passes the native tier's admission, read where
// it lies.
static bool admitted_elf(const area_t *a, uint32_t at, size_t n) {
    return moy_code_admit_elf != NULL && n > 0
           && moy_code_admit_elf(at_map(a, at) + MOY_CODE_PAYLOAD, n);
}

// The flash address of the area's mapping modulo an MMU page: where a page
// boundary falls among the partition's offsets. A host's medium is RAM: 0.
static uint32_t page_phase(const area_t *a) {
#if defined(CONFIG_IDF_TARGET_ESP32S3) || defined(CONFIG_IDF_TARGET_ESP32P4) \
    || defined(CONFIG_IDF_TARGET_ESP32C3)
    esp_paddr_t pa;
    mmu_target_t t;
    if (esp_mmu_vaddr_to_paddr((void *)a->raw.map, &pa, &t) == ESP_OK) {
        return (uint32_t)pa % MOY_CODE_PAGE;
    }
#else
    (void)a;
#endif
    return 0;
}

static int32_t put(uint8_t kind, const char *key, size_t key_n, uint32_t sig,
                   size_t n, const src_t *src, const uint32_t *after, int nafter,
                   uint32_t page_at) {
    if (key_n == 0 || key_n > MOY_CODE_KEY_MAX) {
        return -MOY_EINVAL;
    }
    moy_store_lock();
    area_t a;
    int32_t rc = 0;
    if (!area_of(&a)) {
        rc = -MOY_ENODEV;
        goto out;
    }
    // a Lua chunk with its image where a run holds both, else the chunk
    // alone; the image built after those of the extents `after` names
    const void *early[MOY_CODE_AFTER];
    uint32_t early_at[MOY_CODE_AFTER];
    int nearly = kind == MOY_CODE_KIND_LUA ? images_after(&a, after, nafter, early, early_at, 0) : 0;
    size_t image = kind == MOY_CODE_KIND_LUA ? lua_image_size(src, n, early, nearly) : 0;
    uint32_t sectors;
    fit_t f;
    // a payload byte to start an MMU page (moy_code_place's page_at): the run
    // asked for holds the extent at every sector offset modulo a page
    uint32_t phase = page_at == MOY_CODE_NO_PAGE ? 0 : page_phase(&a) + MOY_CODE_PAYLOAD + page_at;
    uint32_t slack = page_at != MOY_CODE_NO_PAGE && phase % MOY_CODE_SECTOR == 0
                     ? MOY_CODE_PAGE - MOY_CODE_SECTOR : 0;
    for (;;) {
        size_t whole = image > 0 ? image_at((uint32_t)n) + image : MOY_CODE_PAYLOAD + n;
        sectors = (uint32_t)((whole + MOY_CODE_SECTOR - 1) / MOY_CODE_SECTOR);
        f = (fit_t){ .want = sectors * MOY_CODE_SECTOR + slack };
        fit(&a, &f);
        if (f.best != 0 || image == 0) {
            break;
        }
        image = 0;
    }
    if (f.best == 0) {
        rc = -MOY_ENOSPC;
        goto out;
    }
    f.want -= slack;
    uint32_t at = f.best - f.want;
    if (slack != 0) {
        at -= (phase + at) % MOY_CODE_PAGE;
    }
    moy_code_head_t h;
    memset(&h, 0xff, sizeof(h));
    h.magic = MOY_CODE_MAGIC;
    h.version = MOY_CODE_VERSION;
    h.kind = kind;
    h.key_n = (uint8_t)key_n;
    h.pad = kind == MOY_CODE_KIND_LUA && lua_romsize != NULL ? IMAGED : 0;
    h.sectors = sectors;
    h.size = (uint32_t)n;
    h.seq = s_seq + 1u;
    h.sig = sig;
    memset(h.key, 0, sizeof(h.key));
    memcpy(h.key, key, key_n);
    h.crc = moy_fs_crc32(0, &h, offsetof(moy_code_head_t, crc));
    // the payload first, then the header, then the commit: a put cut short
    // anywhere leaves free space behind it, never an extent; a Lua chunk
    // or an AOT module whose signature fails is left the same way
    uint32_t committed = MOY_CODE_COMMITTED;
    if (moy_kvol_erase(at, f.want) != 0
        || (n > 0 && (rc = src->fill(src->ctx, at + MOY_CODE_PAYLOAD, (uint32_t)n)) != 0)) {
        rc = rc < 0 ? rc : -MOY_EIO;
        goto out;
    }
    if ((kind == MOY_CODE_KIND_LUA && !signed_ok(&a, at, n))
        || (kind == MOY_CODE_KIND_AOT && !admitted_aot(&a, at, n))
        || (kind == MOY_CODE_KIND_ELF && !admitted_elf(&a, at, n))) {
        rc = -MOY_EACCES;
        goto out;
    }
    if (image > 0) {
        // Built from the chunk the signature was just checked over, where it
        // lies, for where the image lies: what the release signed is the
        // chunk, and the image is this writer's own reading of it, kept by
        // the extent's commit as the chunk is. A build that fails leaves the
        // image's header erased, and the chunk loads as a chunk.
        img_out_t o = { .base = at + image_at((uint32_t)n) };
        const uint8_t *chunk = at_map(&a, at) + MOY_CODE_PAYLOAD;
        if (lua_rombuild(chunk, n - MOY_CODE_SIG_N, at_map(&a, o.base), image, early, nearly,
                         img_write, &o) == 0) {
            img_flush(&o);
        }
    }
    if (moy_kvol_prog(at, &h, sizeof(h)) != 0
        || moy_kvol_prog(at + MOY_CODE_COMMIT_AT, &committed, 4) != 0) {
        rc = -MOY_EIO;
        goto out;
    }
    s_seq = h.seq;
    rc = (int32_t)at;
out:
    moy_store_unlock();
    return rc;
}

typedef struct {
    const uint8_t *data, *at;
} buf_src_t;

static int fill_buf(void *ctx, uint32_t at, uint32_t n) {
    return moy_kvol_prog(at, ((buf_src_t *)ctx)->data, n) == 0 ? 0 : -MOY_EIO;
}

static int read_buf(void *ctx, void *buf, size_t n) {
    buf_src_t *b = ctx;
    memcpy(buf, b->at, n);
    b->at += n;
    return 0;
}

static int rewind_buf(void *ctx) {
    buf_src_t *b = ctx;
    b->at = b->data;
    return 0;
}

int32_t moy_code_put(uint8_t kind, const char *key, size_t key_n, uint32_t sig,
                     const uint8_t *data, size_t n) {
    buf_src_t b = { data, data };
    src_t src = { fill_buf, read_buf, rewind_buf, &b };
    return put(kind, key, key_n, sig, n, &src, NULL, 0, MOY_CODE_NO_PAGE);
}

// A file's bytes programmed a piece at a time: the store's lock is held
// throughout (put's), and a volume call takes it again (it nests).
static int fill_file(void *ctx, uint32_t at, uint32_t n) {
    uint8_t buf[256];
    for (uint32_t done = 0; done < n;) {
        size_t want = n - done < sizeof(buf) ? n - done : sizeof(buf), got = 0;
        int rc = moy_vol_read(ctx, buf, want, &got);
        if (rc != 0 || got != want) {
            return rc != 0 ? -rc : -MOY_EIO;
        }
        if (moy_kvol_prog(at + done, buf, (uint32_t)got) != 0) {
            return -MOY_EIO;
        }
        done += (uint32_t)got;
    }
    return 0;
}

// The file at `path` opened for reading, its size in `n`: 0, or the
// volume's positive errno.
static int open_part(const char *path, moy_vol_file_t **f, uint32_t *n) {
    moy_vol_t v;
    const char *rest;
    int rc = moy_vol_at(path, &v, &rest);
    if (rc == 0 && (rc = moy_vol_open(&v, rest, MOY_VOL_READ, f)) == 0
        && (rc = moy_vol_size(*f, n)) != 0) {
        moy_vol_close(*f);
    }
    return rc;
}

typedef struct {
    const moy_code_part_t *parts;
    size_t n_parts;
    size_t i;                               // the piece `read` is in
    size_t off;                             // its bytes read
    moy_vol_file_t *f;                      // its file, open while it is read
} parts_t;

static void parts_close(parts_t *p) {
    if (p->f != NULL) {
        moy_vol_close(p->f);
        p->f = NULL;
    }
}

// The pieces' next `n` bytes, in order across them (0 when it read them).
static int read_parts(void *ctx, void *buf, size_t n) {
    parts_t *p = ctx;
    uint8_t *b = buf;
    while (n > 0) {
        if (p->i >= p->n_parts) {
            return 1;
        }
        const moy_code_part_t *x = &p->parts[p->i];
        if (p->off == x->n) {
            parts_close(p);
            p->i++;
            p->off = 0;
            continue;
        }
        size_t take = x->n - p->off < n ? x->n - p->off : n;
        if (x->path == NULL) {
            memcpy(b, x->data + p->off, take);
        } else {
            uint32_t size;
            size_t got = 0;
            if (p->f == NULL && (open_part(x->path, &p->f, &size) != 0 || size != x->n)) {
                parts_close(p);
                return 1;
            }
            if (moy_vol_read(p->f, b, take, &got) != 0 || got != take) {
                return 1;
            }
        }
        b += take;
        n -= take;
        p->off += take;
    }
    return 0;
}

static int rewind_parts(void *ctx) {
    parts_t *p = ctx;
    parts_close(p);
    p->i = 0;
    p->off = 0;
    return 0;
}

// Each piece in turn: its bytes as they are, or its file's read a piece at a
// time, which must still be the size it was when the extent was sized.
static int fill_parts(void *ctx, uint32_t at, uint32_t n) {
    parts_t *p = ctx;
    (void)n;
    parts_close(p);
    for (size_t i = 0; i < p->n_parts; i++) {
        const moy_code_part_t *x = &p->parts[i];
        int rc;
        if (x->path == NULL) {
            rc = x->n > 0 && moy_kvol_prog(at, x->data, (uint32_t)x->n) != 0 ? -MOY_EIO : 0;
        } else {
            moy_vol_file_t *f;
            uint32_t size;
            rc = open_part(x->path, &f, &size);
            if (rc != 0) {
                return -rc;
            }
            rc = size != x->n ? -MOY_EIO : fill_file(f, at, size);
            moy_vol_close(f);
        }
        if (rc != 0) {
            return rc;
        }
        at += (uint32_t)x->n;
    }
    return 0;
}

static int32_t put_parts(uint8_t kind, const char *key, size_t key_n, uint32_t sig,
                         moy_code_part_t *parts, size_t n_parts,
                         const uint32_t *after, int nafter, uint32_t page_at) {
    moy_store_lock();
    int32_t rc = 0;
    size_t n = 0;
    for (size_t i = 0; i < n_parts && rc == 0; i++) {
        moy_vol_file_t *f;
        uint32_t size;
        if (parts[i].path != NULL && (rc = -open_part(parts[i].path, &f, &size)) == 0) {
            moy_vol_close(f);
            parts[i].n = size;
        }
        n += parts[i].n;
    }
    if (rc == 0) {
        parts_t p = { parts, n_parts, 0, 0, NULL };
        src_t src = { fill_parts, read_parts, rewind_parts, &p };
        rc = put(kind, key, key_n, sig, n, &src, after, nafter, page_at);
        parts_close(&p);
    }
    moy_store_unlock();
    return rc;
}

int32_t moy_code_put_parts(uint8_t kind, const char *key, size_t key_n, uint32_t sig,
                           moy_code_part_t *parts, size_t n_parts,
                           const uint32_t *after, int nafter) {
    return put_parts(kind, key, key_n, sig, parts, n_parts, after, nafter, MOY_CODE_NO_PAGE);
}

int32_t moy_code_put_file(uint8_t kind, const char *key, size_t key_n, uint32_t sig,
                          const char *path, const uint32_t *after, int nafter) {
    moy_code_part_t part = { NULL, 0, path };
    return moy_code_put_parts(kind, key, key_n, sig, &part, 1, after, nafter);
}

bool moy_code_chunk(uint32_t at, const uint8_t **p, size_t *n, moy_code_uses_t *u) {
    moy_store_lock();
    area_t a;
    const moy_code_head_t *h = NULL;
    if (area_of(&a) && at >= a.lo && at < a.hi) {
        h = head_at(&a, at);
    }
    bool ok = h != NULL && live(&a, at) && h->kind == MOY_CODE_KIND_LUA
              && h->size > MOY_CODE_SIG_N && keep(at, u);
    if (ok) {
        *p = at_map(&a, at) + MOY_CODE_PAYLOAD;
        *n = h->size - MOY_CODE_SIG_N;
    }
    moy_store_unlock();
    return ok;
}

// moy_code_image, its extents kept for `u` only where `take` says: an
// install's lookup of a chunk it may write again keeps none.
static int image_take(uint32_t at, const uint32_t *after, int nafter, const void **img,
                      moy_code_uses_t *u, bool take) {
    moy_store_lock();
    area_t a;
    int rc = MOY_CODE_IMAGE_NONE;
    if (area_of(&a)) {
        uint32_t uses[MOY_CODE_AFTER];
        int nuses = 0;
        const void *p;
        rc = image_of(&a, at, after, nafter, &p, uses, &nuses, 0);
        bool kept = rc == MOY_CODE_IMAGE_OK && (!take || keep(at, u));
        for (int i = 0; i < nuses && kept && take; i++) {
            kept = keep(uses[i], u);        // a state that holds it points into them
        }
        if (kept) {
            *img = p;
        } else if (rc == MOY_CODE_IMAGE_OK) {
            rc = MOY_CODE_IMAGE_NONE;       // the boot's holds are full
        }
    }
    moy_store_unlock();
    return rc;
}

int moy_code_image(uint32_t at, const uint32_t *after, int nafter, const void **img,
                   moy_code_uses_t *u) {
    return image_take(at, after, nafter, img, u, true);
}

typedef struct {
    uint32_t at, seq;
} oldest_t;

static int oldest_step(void *ctx, const moy_code_ext_t *x) {
    oldest_t *o = ctx;
    if (!x->held && (o->at == 0u || x->head->seq < o->seq)) {
        o->at = x->at;
        o->seq = x->head->seq;
    }
    return 0;
}

bool moy_code_evict(void) {
    moy_store_lock();
    oldest_t o = { 0u, 0u };
    moy_code_each(oldest_step, &o);
    bool ok = o.at != 0u && moy_code_drop(o.at) == 0;
    moy_store_unlock();
    return ok;
}

bool moy_code_key_of(const char *path, char *key, size_t *key_n) {
    const char *end = path + strlen(path), *k = path;
    int seen = 0;
    for (const char *q = end; q > path; q--) {
        if (q[-1] == '/' && ++seen == 2) {
            k = q;
            break;
        }
    }
    size_t n = (size_t)(end - k);
    if (n == 0 || n > MOY_CODE_KEY_MAX) {
        return false;
    }
    memcpy(key, k, n);
    *key_n = n;
    return true;
}

typedef struct {
    uint8_t kind;
    const char *key;
    size_t key_n;
    uint32_t sig, size;
    uint32_t at;                            // the current extent, 0 none
    uint32_t stale[8];                      // the key's older ones
    int n_stale;
} find_t;

static int find_step(void *ctx, const moy_code_ext_t *x) {
    find_t *f = ctx;
    if (x->head->kind != f->kind || x->head->key_n != f->key_n
        || memcmp(x->head->key, f->key, f->key_n) != 0) {
        return 0;
    }
    if (x->head->sig == f->sig && x->head->size == f->size) {
        f->at = x->at;
    } else if (f->n_stale < (int)(sizeof f->stale / sizeof f->stale[0])) {
        f->stale[f->n_stale++] = x->at;
    }
    return 0;
}

int32_t moy_code_place(uint8_t kind, const char *key, size_t key_n, uint32_t sig, uint32_t size,
                       moy_code_part_t *part, uint32_t page_at) {
    find_t f = { .kind = kind, .key = key, .key_n = key_n, .sig = sig, .size = size };
    moy_store_lock();
    moy_code_each(find_step, &f);
    moy_store_unlock();
    if (f.at != 0 || part == NULL) {
        return (int32_t)f.at;
    }
    int32_t at;
    for (;;) {
        at = put_parts(kind, key, key_n, sig, part, 1, NULL, 0, page_at);
        if (at != -MOY_ENOSPC || !moy_code_evict()) {
            break;
        }
    }
    if (at <= 0) {
        return at;
    }
    for (int i = 0; i < f.n_stale; i++) {
        moy_code_drop(f.stale[i]);
    }
    return at;
}

int moy_code_drop(uint32_t at) {
    moy_store_lock();
    area_t a;
    int rc = -MOY_ENOENT;
    if (area_of(&a) && at >= a.lo && at < a.hi && head_at(&a, at) != NULL) {
        uint32_t dead = 0;
        rc = word_at(&a, at + MOY_CODE_DEAD_AT) == 0u ? 0
             : moy_kvol_prog(at + MOY_CODE_DEAD_AT, &dead, 4) == 0 ? 0 : -MOY_EIO;
    }
    moy_store_unlock();
    return rc;
}

// -- a Lua cart's signed chunks (moy_code.h, code_area.md section 5) -------------

// The signed chunk at `path`'s name for its bytes: its signature's last four
// bytes, little-endian, less the top bit; false when it does not read.
static bool lua_tag(const char *path, uint32_t *sig) {
    moy_vol_file_t *f;
    uint32_t n;
    uint8_t b[4];
    size_t got = 0;
    if (open_part(path, &f, &n) != 0) {
        return false;
    }
    bool ok = n >= 4u && moy_vol_seek(f, n - 4u) == 0 && moy_vol_read(f, b, 4, &got) == 0
              && got == 4u;
    moy_vol_close(f);
    *sig = ((uint32_t)b[0] | (uint32_t)b[1] << 8 | (uint32_t)b[2] << 16 | (uint32_t)b[3] << 24)
           & 0x7FFFFFFFu;
    return ok;
}

typedef struct {
    const char *key;
    size_t key_n;
    uint32_t sig;
    const uint32_t *after;
    int nafter;
    uint32_t at;                            // the live extent that holds, 0 none
    uint32_t old;                           // the oldest one free to drop, 0 none
    uint32_t old_seq;
    uint32_t drop[8];                       // the key's other extents
    int n_drop;
} lua_find_t;

static bool in_after(const lua_find_t *f, uint32_t at) {
    for (int i = 0; i < f->nafter; i++) {
        if (f->after[i] == at) {
            return true;
        }
    }
    return false;
}

static int lua_find_step(void *ctx, const moy_code_ext_t *x) {
    lua_find_t *f = ctx;
    const void *img;
    if (x->head->kind == MOY_CODE_KIND_LUA && x->head->key_n == f->key_n
        && memcmp(x->head->key, f->key, f->key_n) == 0 && x->head->sig == f->sig
        && f->at == 0u
        && image_take(x->at, f->after, f->nafter, &img, NULL, false) != MOY_CODE_IMAGE_STALE) {
        f->at = x->at;
    }
    return 0;
}

static int lua_old_step(void *ctx, const moy_code_ext_t *x) {
    lua_find_t *f = ctx;
    if (!x->held && !in_after(f, x->at) && (f->old == 0u || x->head->seq < f->old_seq)) {
        f->old = x->at;
        f->old_seq = x->head->seq;
    }
    return 0;
}

static int lua_stale_step(void *ctx, const moy_code_ext_t *x) {
    lua_find_t *f = ctx;
    if (x->at != f->at && x->head->key_n == f->key_n
        && memcmp(x->head->key, f->key, f->key_n) == 0
        && f->n_drop < (int)(sizeof f->drop / sizeof f->drop[0])) {
        f->drop[f->n_drop++] = x->at;
    }
    return 0;
}

uint32_t moy_code_lua(const char *key, size_t key_n, const char *path, const uint32_t *after,
                      int nafter) {
    static const uint32_t none[1] = { 0 };
    lua_find_t f = { .key = key, .key_n = key_n, .after = after != NULL ? after : none,
                     .nafter = after != NULL ? nafter : 0 };
    moy_store_lock();
    bool up = moy_code_exists();
    moy_store_unlock();
    if (!up || !lua_tag(path, &f.sig)) {
        return 0;
    }
    moy_store_lock();
    moy_code_each(lua_find_step, &f);
    moy_store_unlock();
    if (f.at != 0u) {
        return f.at;
    }
    int32_t at;
    for (;;) {
        at = moy_code_put_file(MOY_CODE_KIND_LUA, key, key_n, f.sig, path, f.after, f.nafter);
        if (at != -MOY_ENOSPC) {
            break;
        }
        f.old = 0u;
        moy_store_lock();
        moy_code_each(lua_old_step, &f);
        moy_store_unlock();
        if (f.old == 0u || moy_code_drop(f.old) != 0) {
            break;
        }
    }
    if (at <= 0) {
        return 0;
    }
    f.at = (uint32_t)at;
    moy_store_lock();
    moy_code_each(lua_stale_step, &f);
    moy_store_unlock();
    for (int i = 0; i < f.n_drop; i++) {
        moy_code_drop(f.drop[i]);
    }
    return f.at;
}

typedef struct {
    const char *folder;
    const char *id;
    size_t id_n;
    uint32_t after[MOY_CODE_AFTER];
    int nafter;
    uint32_t done[16];                      // the scripts' extents put in place
    int n_done;
} lua_install_t;

static int lua_install_step(void *ctx, const char *name, size_t n, int main) {
    (void)main;
    lua_install_t *in = ctx;
    char key[MOY_CODE_KEY_MAX + 1u], path[192];
    int kn = snprintf(key, sizeof key, "%.*s/%s", (int)in->id_n, in->id, name);
    int pn = snprintf(path, sizeof path, "%s/%sc", in->folder, name);
    if (kn <= 0 || (size_t)kn > MOY_CODE_KEY_MAX || pn <= 0 || (size_t)pn >= sizeof path) {
        return 0;
    }
    uint32_t at = moy_code_lua(key, (size_t)kn, path, in->after, in->nafter);
    if (at == 0u) {
        return 0;
    }
    if (in->nafter < MOY_CODE_AFTER) {
        in->after[in->nafter++] = at;
    }
    for (int i = 0; i < in->n_done; i++) {
        if (in->done[i] == at) {
            return 0;
        }
    }
    if (in->n_done < (int)(sizeof in->done / sizeof in->done[0])) {
        in->done[in->n_done++] = at;
    }
    return 0;
}

static int lua_install_entry(void *ctx, const moy_cat_entry_t *e) {
    lua_install_t *in = ctx;
    in->id = e->id;
    in->id_n = e->id_n;
    for (int which = MOY_CAT_LUA_WINDOW; which <= MOY_CAT_LUA_SERVICE; which++) {
        in->nafter = 0;
        moy_cat_lua_order(e, which, lua_install_step, in);
    }
    return 0;
}

int moy_code_lua_install(const char *folder) {
    moy_store_lock();
    bool up = moy_code_exists();
    moy_store_unlock();
    if (!up) {
        return 0;
    }
    lua_install_t in = { .folder = folder };
    if (moy_cat_entry(folder, lua_install_entry, NULL, &in) != 0) {
        return 0;
    }
    return in.n_done;
}

int moy_code_pin(uint32_t at, bool on) {
    int rc = on ? -MOY_ENOMEM : 0;
    moy_store_lock();
    if (on && !hold(at)) {
        goto out;                           // the bytes could not be kept: no pin
    }
    for (int i = 0; i < MOY_CODE_PINS; i++) {
        if (s_pins[i] == (on ? 0u : sect(at))) {
            s_pins[i] = on ? sect(at) : 0u;
            rc = 0;
            break;
        }
    }
out:
    moy_store_unlock();
    return rc;
}

bool moy_code_mapped(const void *p, size_t n) {
    area_t a;
    if (!area_of(&a)) {
        return false;
    }
    const uint8_t *b = p;
    return b >= at_map(&a, a.lo) && b + n <= at_map(&a, a.hi);
}

// -- machine code in place --------------------------------------------------------

// What the loader ran in place since the boot, and what it copied: xip().
static uint32_t s_xip_n, s_xip_bytes, s_xip_copied;
static uintptr_t s_xip_lo, s_xip_hi;       // the execution addresses answered
static bool s_xip_off;                      // xip(False): every function copied

// Whether `p..p+n` lies inside the payload of a committed Python extent the
// boot holds.
static bool held_python(const uint8_t *p, size_t n) {
    area_t a;
    if (!area_of(&a) || !moy_code_mapped(p, n)) {
        return false;
    }
    uint32_t off = (uint32_t)(p - a.raw.map);
    for (int i = 0; i < MOY_CODE_HELD; i++) {
        uint32_t at = (uint32_t)s_held[i] * MOY_CODE_SECTOR;
        if (at == 0u || at < a.lo || at >= a.hi || off < at + MOY_CODE_PAYLOAD) {
            continue;
        }
        const moy_code_head_t *h = head_at(&a, at);
        if (h != NULL && h->kind == MOY_CODE_KIND_PYTHON
            && word_at(&a, at + MOY_CODE_COMMIT_AT) == MOY_CODE_COMMITTED
            && off + n <= at + MOY_CODE_PAYLOAD + h->size) {
            return true;
        }
    }
    return false;
}

// Whether both ends of `x..x+n` resolve to the same flash pages as `d..d+n`.
#if defined(CONFIG_IDF_TARGET_ESP32S3) || defined(CONFIG_IDF_TARGET_ESP32P4) \
    || defined(CONFIG_IDF_TARGET_ESP32C3)
static bool same_flash(uintptr_t d, uintptr_t x, size_t n) {
    size_t ends[2] = {0, n - 1};
    for (int k = 0; k < 2; k++) {
        esp_paddr_t pd, px;
        mmu_target_t td, tx;
        if (esp_mmu_vaddr_to_paddr((void *)(d + ends[k]), &pd, &td) != ESP_OK
            || esp_mmu_vaddr_to_paddr((void *)(x + ends[k]), &px, &tx) != ESP_OK
            || pd != px || td != tx || td != MMU_TARGET_FLASH0) {
            return false;
        }
    }
    return true;
}
#endif

// Where the mapped flash `d..d+n` executes, or 0: on an ESP32-S3 or C3 the
// I-bus alias (one MMU table serves both buses), its instruction-cache lines
// dropped; on a P4 the address itself, its lines dropped too when `drop` says
// (Python's loader drops its own at the assign); a host executes nothing.
static uintptr_t exec_at(uintptr_t d, size_t n, bool drop) {
    uintptr_t x = 0;
    #if defined(CONFIG_IDF_TARGET_ESP32S3) || defined(CONFIG_IDF_TARGET_ESP32C3)
    (void)drop;
    if (d >= SOC_DRAM0_CACHE_ADDRESS_LOW && d + n <= SOC_DRAM0_CACHE_ADDRESS_HIGH) {
        x = d - SOC_DRAM0_CACHE_ADDRESS_LOW + SOC_IRAM0_CACHE_ADDRESS_LOW;
        #if defined(CONFIG_IDF_TARGET_ESP32S3)
        const uintptr_t line = CONFIG_ESP32S3_INSTRUCTION_CACHE_LINE_SIZE;
        #else
        const uintptr_t line = 32u;
        #endif
        uintptr_t lo = x & ~(line - 1), hi = (x + n + line - 1) & ~(line - 1);
        if (!same_flash(d, x, n)
            || esp_cache_msync((void *)lo, hi - lo,
                               ESP_CACHE_MSYNC_FLAG_DIR_M2C | ESP_CACHE_MSYNC_FLAG_TYPE_INST) != ESP_OK) {
            x = 0;
        }
        #if defined(CONFIG_IDF_TARGET_ESP32C3)
        // a RISC-V core may hold instructions it fetched before the lines went
        __asm__ volatile ("fence.i" ::: "memory");
        #endif
    }
    #elif defined(CONFIG_IDF_TARGET_ESP32P4)
    if (same_flash(d, d, n)) {
        x = d;
        const uintptr_t line = 128u;
        uintptr_t lo = x & ~(line - 1), hi = (x + n + line - 1) & ~(line - 1);
        if (drop && esp_cache_msync((void *)lo, hi - lo,
                                    ESP_CACHE_MSYNC_FLAG_DIR_M2C | ESP_CACHE_MSYNC_FLAG_TYPE_INST) != ESP_OK) {
            x = 0;
        }
        if (drop) {
            __asm__ volatile ("fence.i" ::: "memory");
        }
    }
    #else
    (void)d, (void)n, (void)drop;
    #endif
    return x;
}

bool moy_code_aot(uint32_t at, const uint8_t **p, size_t *n) {
    moy_store_lock();
    area_t a;
    const moy_code_head_t *h = NULL;
    if (area_of(&a) && at >= a.lo && at < a.hi && (at % MOY_CODE_SECTOR) == 0) {
        h = head_at(&a, at);
    }
    const uint8_t *d = h != NULL ? at_map(&a, at) + MOY_CODE_PAYLOAD : NULL;
    bool ok = h != NULL && live(&a, at) && h->kind == MOY_CODE_KIND_AOT && h->size > 0
              && exec_at((uintptr_t)d, h->size, true) != 0 && use(at);
    if (ok) {
        *p = d;
        *n = h->size;
    }
    moy_store_unlock();
    return ok;
}

void moy_code_done(const uint8_t *p) {
    moy_store_lock();
    area_t a;
    if (area_of(&a)) {
        for (int i = 0; i < MOY_CODE_PINS; i++) {
            if (s_runs[i].uses > 0u && at_map(&a, s_runs[i].at * MOY_CODE_SECTOR) + MOY_CODE_PAYLOAD == p) {
                unuse(s_runs[i].at * MOY_CODE_SECTOR);
                break;
            }
        }
    }
    moy_store_unlock();
}

bool moy_code_elf(uint32_t at, const uint8_t **p, size_t *n, uintptr_t *exec) {
    moy_store_lock();
    area_t a;
    const moy_code_head_t *h = NULL;
    if (area_of(&a) && at >= a.lo && at < a.hi && (at % MOY_CODE_SECTOR) == 0) {
        h = head_at(&a, at);
    }
    const uint8_t *d = h != NULL ? at_map(&a, at) + MOY_CODE_PAYLOAD : NULL;
    bool ok = h != NULL && live(&a, at) && h->kind == MOY_CODE_KIND_ELF && h->size > 0;
    uintptr_t x = 0;
    #if defined(CONFIG_IDF_TARGET_ESP32S3) || defined(CONFIG_IDF_TARGET_ESP32P4) \
    || defined(CONFIG_IDF_TARGET_ESP32C3)
    ok = ok && (x = exec_at((uintptr_t)d, h->size, true)) != 0;
    #endif
    ok = ok && use(at);
    if (ok) {
        *p = d;
        *n = h->size;
        *exec = x;
    }
    moy_store_unlock();
    return ok;
}

const void *moy_code_exec(const void *code, size_t n) {
    uintptr_t d = (uintptr_t)code, x = 0;
    moy_store_lock();
    bool ok = !s_xip_off && n > 0 && (d & 3u) == 0 && held_python(code, n);
    moy_store_unlock();
    if (ok) {
        x = exec_at(d, n, false);
    }
    if (x == 0) {
        s_xip_copied++;
        return NULL;
    }
    s_xip_n++;
    s_xip_bytes += (uint32_t)n;
    s_xip_lo = s_xip_lo == 0 || x < s_xip_lo ? x : s_xip_lo;
    s_xip_hi = x + n > s_xip_hi ? x + n : s_xip_hi;
    return (const void *)x;
}

// -- LittleFS's side ------------------------------------------------------------

// The volume's blocks were its growth to end at `end`.
static uint32_t size_to(lfs2_t *l, uint32_t end) {
    uint32_t may = end / MOY_CODE_SECTOR;
    return may > l->block_count ? may : l->block_count;
}

uint32_t moy_code_size_blocks(lfs2_t *l) {
    area_t a;
    if (!area_of(&a) || a.raw.lfs != l) {
        return l->block_count;
    }
    fit_t f = { .want = 0xffffffffu };
    fit(&a, &f);
    // what LittleFS has or may still take: up to the floor, or to the lowest
    // extent in use, where its growth stops (moy_code_room); one not in use
    // is a cache it drops
    return size_to(l, f.stop);
}

uint32_t moy_code_free_blocks(lfs2_t *l, uint32_t used) {
    uint32_t size = moy_code_size_blocks(l);
    return used < size ? size - used : 0;
}

static void drop_window(lfs2_t *l) {
    l->lookahead.size = 0;
    l->lookahead.next = 0;
    l->lookahead.ckpoint = l->block_count;
}

// `drop`: the extents in the way go.
static bool grow(lfs2_t *l, bool drop) {
    area_t a;
    if (!area_of(&a) || a.raw.lfs != l) {
        return false;
    }
    uint32_t cap = cap_of(&a);
    if (a.lo >= cap) {
        return false;                       // at the floor: the store is full
    }
    fit_t f = { .want = 0xffffffffu };
    for (;;) {
        fit(&a, &f);
        if (f.bottom > a.lo) {
            break;
        }
        // an extent sits on the boundary: LittleFS takes it unless it ran
        if (!drop || held(a.lo) || moy_code_drop(a.lo) != 0) {
            return false;
        }
    }
    // the floor stays, the area's last sector at least: the mark that the
    // store was made with one
    uint32_t to = a.lo + MOY_CODE_STEP * MOY_CODE_SECTOR;
    if (to > f.bottom) {
        to = f.bottom;
    }
    if (to > cap) {
        to = cap;
    }
    if (to <= a.lo) {
        return false;
    }
    // The allocator forgets its window (littlefs's lfs2_alloc_drop), before
    // the grow's own commit and after it: a call that ran out left it spent,
    // and a window is reckoned against the old count. Between calls nothing is
    // in flight but an open file's blocks, which the scan finds (mlist).
    drop_window(l);
    int rc = lfs2_fs_grow(l, to / MOY_CODE_SECTOR);
    drop_window(l);
    return rc == 0;
}

bool moy_code_room(lfs2_t *l) {
    return grow(l, true);
}

bool moy_code_room_idle(lfs2_t *l) {
    return grow(l, false);
}

lfs2_ssize_t moy_lfs_write(lfs2_t *l, lfs2_file_t *f, const void *buf, lfs2_size_t n) {
    // where the write starts: an append's at the file's end, wherever the
    // position stood (lfs2_file_write moves it there before it writes)
    lfs2_soff_t at = lfs2_file_tell(l, f);
    if (at >= 0 && (f->flags & LFS2_O_APPEND)) {
        lfs2_soff_t end = lfs2_file_size(l, f);
        at = end > at ? end : at;
    }
    lfs2_ssize_t r = lfs2_file_write(l, f, buf, n);
    while (r == LFS2_ERR_NOSPC && at >= 0 && moy_code_room(l)) {
        lfs2_size_t done = (lfs2_size_t)(lfs2_file_tell(l, f) - at);
        r = lfs2_file_write(l, f, (const uint8_t *)buf + done, n - done);
        if (r >= 0) {
            r += (lfs2_ssize_t)done;
        }
    }
    return r;
}

int moy_lfs_sync(lfs2_t *l, lfs2_file_t *f) {
    int r = lfs2_file_sync(l, f);
    while (r == LFS2_ERR_NOSPC && moy_code_room(l)) {
        f->flags &= ~(uint32_t)LFS2_F_ERRED;
        r = lfs2_file_sync(l, f);
    }
    return r;
}

int moy_lfs_close(lfs2_t *l, lfs2_file_t *f) {
    int r = (f->flags & LFS2_O_WRONLY) ? moy_lfs_sync(l, f) : 0;
    int c = lfs2_file_close(l, f);
    return r < 0 ? r : c;
}

// -- THE GIVE-BACK (moy_code.h) ---------------------------------------------------

#define GIVE_PATH 256u                      // a path longer stays where it lies
#define GIVE_DEPTH 8u                       // and so does a folder deeper

static moy_code_given_t s_given;
// Whether the root carries the stamp for the count the store has, and the
// bytes this boot's removals freed since: a step of them clears it.
static bool s_settled;
static uint32_t s_freed;

typedef struct {
    lfs2_t *l;
    uint32_t ceil;                          // the count to reach: a block at or past it moves
    uint32_t want;                          // the measure: the most blocks one file to move takes
    uint32_t files, blocks;                 // rewritten
    uint32_t gcs;                           // the compactions of every pair
    uint32_t n;                             // the count at the start
    uint8_t *seen;                          // give_measure's bits, after the file's cache
    bool move;                              // false: measure only
    char path[GIVE_PATH];
    struct lfs2_info info;
    lfs2_dir_t dirs[GIVE_DEPTH];
    lfs2_file_t f;
    struct lfs2_file_config fcfg;
} give_t;

typedef struct {
    uint8_t *seen;                          // a bit a block, the count's at the start
    uint32_t n, used, top;
} give_use_t;

static int give_used(void *ctx, lfs2_block_t b) {
    give_use_t *u = ctx;
    if (b < u->n && !(u->seen[b / 8u] & (1u << (b % 8u)))) {
        u->seen[b / 8u] |= (uint8_t)(1u << (b % 8u));
        u->used++;
    }
    if (b + 1u > u->top) {
        u->top = b + 1u;
    }
    return 0;
}

// The blocks LittleFS uses, each once (lfs2_fs_traverse reaches a folder's
// pair from its parent too), and one past the highest of them.
static int give_measure(give_t *g, uint32_t *used, uint32_t *top) {
    give_use_t u = { g->seen, g->n, 0, 0 };
    memset(g->seen, 0, (g->n + 7u) / 8u);
    int rc = lfs2_fs_traverse(g->l, give_used, &u);
    *used = u.used;
    *top = u.top;
    return rc;
}

// One past the highest block of a file's CTZ list, and its blocks: the list
// as littlefs's lfs2_ctz_traverse walks it (its SPEC.md, "CTZ skip-lists"),
// read through the medium's own callback.
static int ctz_top(lfs2_t *l, lfs2_block_t head, lfs2_size_t size, uint32_t *top, uint32_t *n) {
    *top = 0;
    *n = 0;
    if (size == 0) {
        return 0;
    }
    uint32_t b = l->cfg->block_size - 8u;
    uint32_t i = (size - 1u) / b;
    if (i != 0) {
        i = (size - 1u - 4u * ((uint32_t)__builtin_popcount(i - 1u) + 2u)) / b;
    }
    *n = i + 1u;
    for (;;) {
        if (head >= l->block_count) {
            return LFS2_ERR_CORRUPT;
        }
        if (head + 1u > *top) {
            *top = head + 1u;
        }
        if (i == 0) {
            return 0;
        }
        uint32_t heads[2];
        uint32_t count = 2u - (i & 1u);
        int rc = l->cfg->read(l->cfg, head, 0, heads, count * 4u);
        if (rc != 0) {
            return rc;
        }
        if (count == 2u && heads[0] + 1u > *top) {
            *top = heads[0] + 1u;
        }
        head = heads[count - 1u];
        i -= count;
    }
}

// The file at g->path: measured, or rewritten below the ceiling when a block
// of it lies at or past it. A write at its offset 0 starts a new CTZ list,
// and the close copies the rest of the old one after it and commits the new
// one in one metadata commit (littlefs's lfs2_file_flush), so the file is
// either all old or all new; its attributes are not touched.
static int give_file(give_t *g) {
    int rc = lfs2_file_opencfg(g->l, &g->f, g->path, g->move ? LFS2_O_RDWR : LFS2_O_RDONLY,
                               &g->fcfg);
    if (rc != 0) {
        return rc;
    }
    uint32_t top = 0, n = 0;
    if (!(g->f.flags & LFS2_F_INLINE)) {
        rc = ctz_top(g->l, g->f.ctz.head, g->f.ctz.size, &top, &n);
    }
    bool high = rc == 0 && top > g->ceil;
    if (high && !g->move) {
        g->want = n > g->want ? n : g->want;
    } else if (high) {
        uint8_t c;
        lfs2_ssize_t r = lfs2_file_read(g->l, &g->f, &c, 1);
        if (r == 1) {
            r = lfs2_file_seek(g->l, &g->f, 0, LFS2_SEEK_SET);
        }
        if (r == 0) {
            r = lfs2_file_write(g->l, &g->f, &c, 1);
        }
        rc = r < 0 ? (int)r : r == 1 ? 0 : LFS2_ERR_IO;
        moy_store_tick();
    }
    int c = lfs2_file_close(g->l, &g->f);
    rc = rc != 0 ? rc : c;
    if (rc == 0 && high && g->move) {
        g->files++;
        g->blocks += n;
    }
    return rc;
}

// Every regular file in the store, depth first, through give_file. A path
// longer than GIVE_PATH or deeper than GIVE_DEPTH is passed over: its blocks
// stay, and the count stops above them.
static int give_files(give_t *g) {
    uint32_t len[GIVE_DEPTH];
    int depth = 0;
    strcpy(g->path, "/");
    len[0] = 1;
    int rc = lfs2_dir_open(g->l, &g->dirs[0], "/");
    if (rc != 0) {
        return rc;
    }
    while (depth >= 0) {
        rc = lfs2_dir_read(g->l, &g->dirs[depth], &g->info);
        if (rc <= 0) {
            if (rc < 0) {
                break;
            }
            lfs2_dir_close(g->l, &g->dirs[depth--]);
            continue;
        }
        rc = 0;
        const char *nm = g->info.name;
        size_t n = strlen(nm);
        uint32_t at = len[depth];
        if ((nm[0] == '.' && (n == 1 || (n == 2 && nm[1] == '.'))) || at + n + 2u > GIVE_PATH) {
            continue;
        }
        memcpy(g->path + at, nm, n + 1u);
        if (g->info.type == LFS2_TYPE_DIR) {
            if ((uint32_t)depth + 1u >= GIVE_DEPTH) {
                continue;
            }
            rc = lfs2_dir_open(g->l, &g->dirs[depth + 1], g->path);
            if (rc != 0) {
                break;
            }
            depth++;
            g->path[at + n] = '/';
            g->path[at + n + 1u] = '\0';
            len[depth] = at + (uint32_t)n + 1u;
        } else if ((rc = give_file(g)) != 0) {
            break;
        }
    }
    while (depth >= 0) {
        lfs2_dir_close(g->l, &g->dirs[depth--]);
    }
    return rc;
}

static int give_stamp(lfs2_t *l, uint32_t count) {
    int rc = lfs2_setattr(l, "/", MOY_CODE_GIVE_ATTR, &count, sizeof(count));
    s_settled = rc == 0;
    s_freed = 0;
    return rc;
}

// The allocator from the bottom of the store, its checkpoint whole.
static void give_window(lfs2_t *l) {
    l->lookahead.start = 0;
    drop_window(l);
}

// Moves what lies at or past g->ceil below it, the medium refusing every
// erase there meanwhile: the files, then the metadata pairs, through
// littlefs's garbage pass with every pair over its compaction threshold (a
// compaction writes one block of its pair, so a pair takes two). A pass runs
// on one allocator checkpoint, which the refused blocks spend, so its NOSPC
// starts the next from the bottom while the passes still move something. A
// file's NOSPC stops the moving: what it reached is kept, and the count stops
// above what did not move.
static int give_move(give_t *g, uint32_t *top) {
    lfs2_t *l = g->l;
    struct lfs2_config *cfg = (struct lfs2_config *)l->cfg;
    lfs2_size_t thresh = cfg->compact_thresh;
    uint32_t used, was = 0xffffffffu;
    int rc = 0;
    moy_kvol_ceiling(g->ceil);
    for (int round = 0; round < 3 && rc == 0; round++) {
        give_window(l);
        g->move = true;
        rc = give_files(g);
        cfg->compact_thresh = 1;
        for (int k = 0; k < 6 && rc == 0; k++) {
            if ((rc = give_measure(g, &used, top)) != 0 || *top <= g->ceil
                || (k >= 2 && *top >= was)) {
                break;                      // done, or two passes moved nothing more
            }
            was = k >= 1 ? *top : was;
            give_window(l);
            rc = lfs2_fs_gc(l);
            g->gcs++;
            rc = rc == LFS2_ERR_NOSPC ? 0 : rc;
        }
        cfg->compact_thresh = thresh;
        if (rc != 0 || (rc = give_measure(g, &used, top)) != 0 || *top <= g->ceil) {
            break;
        }
    }
    moy_kvol_ceiling(0);
    drop_window(l);
    return rc == LFS2_ERR_NOSPC ? give_measure(g, &used, top) : rc;
}

// A header the walk would take for an extent, in blocks littlefs gave back:
// it was a file's bytes, so it is dropped.
static void give_sweep(uint32_t from, uint32_t to) {
    area_t a;
    if (!area_of(&a)) {
        return;
    }
    for (uint32_t at = from * MOY_CODE_SECTOR; at < to * MOY_CODE_SECTOR; at += MOY_CODE_SECTOR) {
        if (head_at(&a, at) != NULL && live(&a, at)) {
            moy_code_drop(at);
        }
    }
}

// The give-back past the warm check: measures, moves and lowers the count
// (moy_code.h, THE GIVE-BACK). 0, or the littlefs error it stopped at.
static int give_run(lfs2_t *l, give_t *g, moy_code_given_t *r) {
    uint32_t top;
    int rc = give_measure(g, &r->used, &top);
    if (rc != 0) {
        return rc;
    }
    // the count to reach: what the store uses, and room past it for a step
    // and for the largest file to move, which is written whole before its
    // old blocks go
    g->ceil = r->used + MOY_CODE_STEP;
    if (top > g->ceil) {
        if ((rc = give_files(g)) != 0) {
            return rc;
        }
        g->ceil = r->used + (g->want > MOY_CODE_STEP ? g->want : MOY_CODE_STEP);
    }
    r->state = 1;
    if (g->ceil + MOY_CODE_STEP > l->block_count) {
        return give_stamp(l, l->block_count);   // not a step to gain
    }
    if (top > g->ceil) {
        rc = give_move(g, &top);
        r->files = g->files;
        r->blocks = g->blocks;
        r->gcs = g->gcs;
        if (rc != 0) {
            return rc;
        }
    }
    uint32_t count = g->ceil > top ? g->ceil : top;
    if (count + MOY_CODE_STEP > l->block_count) {
        return give_stamp(l, l->block_count);   // what stayed holds the count
    }
    uint32_t was = l->block_count;
    // lfs2_fs_grow takes the smaller count (LFS2_SHRINKNONRELOCATING, the
    // guard at the top of this file), traversing for a block past it itself;
    // this traversal is the give-back's own, and the count it measures.
    drop_window(l);
    rc = give_measure(g, &r->used, &top);
    if (rc == 0 && top <= count) {
        rc = lfs2_fs_grow(l, count);
    }
    drop_window(l);
    if (rc != 0 || l->block_count != count) {
        return rc;
    }
    give_sweep(count, was);
    r->state = 2;
    return give_stamp(l, count);
}

void moy_code_give(lfs2_t *l) {
    moy_code_given_t r = { 0, l->block_count, l->block_count, 0, 0, 0, 0, 0 };
    mp_uint_t t0 = mp_hal_ticks_ms();
    area_t a;
    uint32_t stamp = 0;
    s_settled = false;
    s_freed = 0;
    // a step to gain past a step of room kept, over the first step
    if (!area_of(&a) || a.raw.lfs != l || l->block_count <= 2u * MOY_CODE_STEP) {
        // no area, or nothing to give
    } else if (lfs2_getattr(l, "/", MOY_CODE_GIVE_ATTR, &stamp, sizeof(stamp))
               == (lfs2_ssize_t)sizeof(stamp) && stamp == l->block_count) {
        s_settled = true;
    } else if (l->mlist != NULL) {
        r.state = -MP_EBUSY;
    } else {
        size_t n = sizeof(give_t) + l->cfg->cache_size + (l->block_count + 7u) / 8u;
        give_t *g = moy_store_alloc(n);
        if (g == NULL) {
            r.state = -MP_ENOMEM;
        } else {
            g->l = l;
            g->n = l->block_count;
            g->fcfg.buffer = g + 1;
            g->seen = (uint8_t *)(g + 1) + l->cfg->cache_size;
            int rc = give_run(l, g, &r);
            if (rc != 0) {
                r.state = rc;
            }
            moy_store_free(g, n);
        }
    }
    r.after = l->block_count;
    r.ms = (uint32_t)(mp_hal_ticks_ms() - t0);
    s_given = r;
}

const moy_code_given_t *moy_code_given(void) {
    return &s_given;
}

int moy_lfs_remove(lfs2_t *l, const char *path) {
    struct lfs2_info info;
    uint32_t size = s_settled && lfs2_stat(l, path, &info) == 0 ? info.size : 0u;
    int rc = lfs2_remove(l, path);
    if (rc == 0 && s_settled && (s_freed += size) >= MOY_CODE_STEP * MOY_CODE_SECTOR) {
        area_t a;
        if (area_of(&a) && a.raw.lfs == l && lfs2_removeattr(l, "/", MOY_CODE_GIVE_ATTR) == 0) {
            s_settled = false;
        }
    }
    return rc;
}

// -- the module -------------------------------------------------------------------

static void raise_errno(int rc) {
    mp_raise_OSError(-rc);
}

// area() -> (lo, hi), byte offsets (moy_code_area), or None: no area on this store.
static mp_obj_t mod_area(void) {
    uint32_t lo, hi;
    moy_store_lock();
    bool ok = moy_code_area(&lo, &hi);
    moy_store_unlock();
    if (!ok) {
        return mp_const_none;
    }
    mp_obj_t t[2] = { mp_obj_new_int_from_uint(lo), mp_obj_new_int_from_uint(hi) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_area_obj, mod_area);

// floor() -> the bytes at the partition's end LittleFS never grows into
// (THE FLOOR); floor(kib) sets it, on the unix port's medium alone.
static mp_obj_t mod_floor(size_t n_args, const mp_obj_t *args) {
    if (n_args > 0) {
        #if !(defined(__has_include) && __has_include("esp_partition.h"))
        s_floor = (uint32_t)mp_obj_get_int(args[0]) * 1024u;
        #else
        mp_raise_OSError(MOY_EACCES);
        #endif
    }
    uint32_t floor = s_floor < MOY_CODE_SECTOR ? MOY_CODE_SECTOR : s_floor;
    return mp_obj_new_int_from_uint(floor);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_floor_obj, 0, 1, mod_floor);

static mp_obj_t given_obj(void) {
    const moy_code_given_t *r = moy_code_given();
    mp_obj_t t[8] = { mp_obj_new_int(r->state), mp_obj_new_int_from_uint(r->before),
                      mp_obj_new_int_from_uint(r->after), mp_obj_new_int_from_uint(r->used),
                      mp_obj_new_int_from_uint(r->files), mp_obj_new_int_from_uint(r->blocks),
                      mp_obj_new_int_from_uint(r->gcs), mp_obj_new_int_from_uint(r->ms) };
    return mp_obj_new_tuple(8, t);
}

// given() -> (state, blocks before, blocks after, used, files, their blocks,
// metadata compactions, ms): what the mount's give-back did (moy_code.h, THE GIVE-BACK).
static mp_obj_t mod_given(void) {
    return given_obj();
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_given_obj, mod_given);

// give() -> given()'s tuple: the give-back run now, as the mount runs it;
// with a file open it answers state -EBUSY.
static mp_obj_t mod_give(void) {
    moy_kvol_raw_t raw;
    moy_store_lock();
    if (moy_kvol_raw(&raw)) {
        moy_code_give(raw.lfs);
    }
    moy_store_unlock();
    return given_obj();
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_give_obj, mod_give);

// size() -> (blocks, blocks after a restart), or None with no area: the
// store's size as statvfs reports it, and what it would report were the
// extents that only ran since the reset let go, as a restart lets them.
static mp_obj_t mod_size(void) {
    area_t a;
    mp_obj_t t[2];
    moy_store_lock();
    bool ok = area_of(&a);
    if (ok) {
        fit_t f = { .want = 0xffffffffu };
        fit(&a, &f);
        t[0] = MP_OBJ_NEW_SMALL_INT(size_to(a.raw.lfs, f.stop));
        t[1] = MP_OBJ_NEW_SMALL_INT(size_to(a.raw.lfs, f.after));
    }
    moy_store_unlock();
    return ok ? mp_obj_new_tuple(2, t) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_size_obj, mod_size);

static int list_one(void *ctx, const moy_code_ext_t *x) {
    mp_obj_t t[7] = {
        mp_obj_new_int_from_uint(x->at),
        mp_obj_new_int_from_uint(x->head->sectors * MOY_CODE_SECTOR),
        MP_OBJ_NEW_SMALL_INT(x->head->kind),
        mp_obj_new_str(x->head->key, x->head->key_n),
        mp_obj_new_int_from_uint(x->head->sig),
        mp_obj_new_int_from_uint(x->head->seq),
        mp_obj_new_bool(x->held),
    };
    mp_obj_list_append(MP_OBJ_FROM_PTR(ctx), mp_obj_new_tuple(7, t));
    return 0;
}

// entries() -> [(at, bytes, kind, key, sig, seq, held)], each live extent
// bottom up.
static mp_obj_t mod_entries(void) {
    mp_obj_t out = mp_obj_new_list(0, NULL);
    moy_store_lock();
    moy_code_each(list_one, MP_OBJ_TO_PTR(out));
    moy_store_unlock();
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_entries_obj, mod_entries);

typedef struct {
    uint32_t walked, used, held, held_n, n;
    uint32_t top, largest;                  // the walk's end so far; the longest free run
    uint32_t kinds[MOY_CODE_KIND_ELF + 1];  // live bytes by kind, 0 unknown
} stats_t;

static int stats_one(void *ctx, const moy_code_ext_t *x) {
    stats_t *s = ctx;
    area_t a;
    uint32_t bytes = x->head->sectors * MOY_CODE_SECTOR;
    s->walked += bytes;
    if (x->at - s->top > s->largest) {
        s->largest = x->at - s->top;
    }
    s->top = x->at + bytes;
    if (x->held) {
        s->held += bytes;
        s->held_n++;
    }
    if (area_of(&a) && live(&a, x->at)) {
        s->used += bytes;
        s->n++;
        s->kinds[x->head->kind <= MOY_CODE_KIND_ELF ? x->head->kind : 0] += bytes;
    }
    return 0;
}

static void stat_put(mp_obj_t d, qstr k, uint32_t v) {
    mp_obj_dict_store(d, MP_OBJ_NEW_QSTR(k), mp_obj_new_int_from_uint(v));
}

// stats() -> {"area", "used", "free", "largest", "held", "held_n", "n",
// "python", "lua", "aot", "elf"}, bytes but the counts, or None: no area on
// this store. `largest` is the longest free run, the most one put can place
// (fit); `used`
// is the live extents' sectors and `n` their count; `held` the sectors of the
// extents run since the reset (moy_code_pin), live or dropped, and `held_n`
// theirs; `free` the area's sectors no live or held extent holds; each kind
// its live extents' sectors. The board pass's memory probe (the dev
// channel's CODE line).
static mp_obj_t mod_stats(void) {
    area_t a;
    stats_t s = { 0 };
    moy_store_lock();
    bool ok = area_of(&a);
    if (ok) {
        s.top = a.lo;
        walk(&a, stats_one, &s);
        if (a.hi - s.top > s.largest) {
            s.largest = a.hi - s.top;
        }
    }
    lfs2_ssize_t store = ok ? lfs2_fs_size(a.raw.lfs) : 0;
    moy_store_unlock();
    if (!ok) {
        return mp_const_none;
    }
    mp_obj_t d = mp_obj_new_dict(12);
    stat_put(d, MP_QSTR_area, a.hi - a.lo);
    stat_put(d, MP_QSTR_store, store > 0 ? (uint32_t)store * MOY_CODE_SECTOR : 0);
    stat_put(d, MP_QSTR_used, s.used);
    stat_put(d, MP_QSTR_free, a.hi - a.lo - s.walked);
    stat_put(d, MP_QSTR_largest, s.largest);
    stat_put(d, MP_QSTR_held, s.held);
    stat_put(d, MP_QSTR_held_n, s.held_n);
    stat_put(d, MP_QSTR_n, s.n);
    stat_put(d, MP_QSTR_python, s.kinds[MOY_CODE_KIND_PYTHON]);
    stat_put(d, MP_QSTR_lua, s.kinds[MOY_CODE_KIND_LUA]);
    stat_put(d, MP_QSTR_aot, s.kinds[MOY_CODE_KIND_AOT]);
    stat_put(d, MP_QSTR_elf, s.kinds[MOY_CODE_KIND_ELF]);
    return d;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_stats_obj, mod_stats);

// put(kind, key, sig, data[, page_at]) -> the new extent's offset, its
// payload's byte page_at at the start of an MMU page where given
// (moy_code_place). OSError(ENOSPC) when no free run fits it.
static mp_obj_t mod_put(size_t n_args, const mp_obj_t *args) {
    size_t key_n;
    const char *key = mp_obj_str_get_data(args[1], &key_n);
    mp_buffer_info_t bi;
    mp_get_buffer_raise(args[3], &bi, MP_BUFFER_READ);
    buf_src_t b = { bi.buf, bi.buf };
    src_t src = { fill_buf, read_buf, rewind_buf, &b };
    int32_t rc = put((uint8_t)mp_obj_get_int(args[0]), key, key_n,
                     (uint32_t)mp_obj_get_int_truncated(args[2]), bi.len, &src, NULL, 0,
                     n_args > 4 ? (uint32_t)mp_obj_get_int(args[4]) : MOY_CODE_NO_PAGE);
    if (rc < 0) {
        raise_errno(rc);
    }
    return mp_obj_new_int_from_uint((uint32_t)rc);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_put_obj, 4, 5, mod_put);

// A sequence of extents' offsets into `out` (MOY_CODE_AFTER at most): how many.
static int offsets(mp_obj_t seq, uint32_t *out) {
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(seq, &n, &items);
    if (n > MOY_CODE_AFTER) {
        mp_raise_ValueError(MP_ERROR_TEXT("moy_code: too many images to build after"));
    }
    for (size_t i = 0; i < n; i++) {
        out[i] = (uint32_t)mp_obj_get_int(items[i]);
    }
    return (int)n;
}

// put_file(kind, key, sig, path, after=()) -> the new extent's offset: the
// payload read from the file at `path` by the C writer, no copy of it in the
// heap. `path` may instead be a list of pieces, each a path (its file's
// bytes) or a bytes-like (programmed as it is), laid end to end: how
// code_area writes a ROMFS image whose records lie between its files' bytes.
// A Lua chunk's image is built after the images of the extents `after`
// names (its service's scripts loaded before it, in order).
// OSError(EACCES) for a Lua chunk whose signature does not verify.
static mp_obj_t mod_put_file(size_t n_args, const mp_obj_t *args) {
    size_t key_n;
    const char *key = mp_obj_str_get_data(args[1], &key_n);
    uint32_t after[MOY_CODE_AFTER];
    int nafter = n_args > 4 ? offsets(args[4], after) : 0;
    size_t n = 1;
    mp_obj_t *items = (mp_obj_t *)&args[3];
    if (!mp_obj_is_str(args[3])) {
        mp_obj_get_array(args[3], &n, &items);
    }
    moy_code_part_t one, *parts = n == 1 ? &one : m_new(moy_code_part_t, n);
    for (size_t i = 0; i < n; i++) {
        if (mp_obj_is_str(items[i])) {
            parts[i] = (moy_code_part_t){ NULL, 0, mp_obj_str_get_str(items[i]) };
        } else {
            mp_buffer_info_t bi;
            mp_get_buffer_raise(items[i], &bi, MP_BUFFER_READ);
            parts[i] = (moy_code_part_t){ bi.buf, bi.len, NULL };
        }
    }
    int32_t rc = moy_code_put_parts((uint8_t)mp_obj_get_int(args[0]), key, key_n,
                                    (uint32_t)mp_obj_get_int_truncated(args[2]), parts, n,
                                    after, nafter);
    if (parts != &one) {
        m_del(moy_code_part_t, parts, n);
    }
    if (rc < 0) {
        raise_errno(rc);
    }
    return mp_obj_new_int_from_uint((uint32_t)rc);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_put_file_obj, 4, 5, mod_put_file);

// chunk(at) -> a live Lua extent's chunk as a memoryview of where it lies
// (its signature off), or None.
static mp_obj_t mod_chunk(mp_obj_t at) {
    const uint8_t *p;
    size_t n;
    moy_store_lock();
    bool ok = moy_code_chunk((uint32_t)mp_obj_get_int(at), &p, &n, NULL);
    moy_store_unlock();
    return ok ? mp_obj_new_memoryview('B', n, (void *)p) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_chunk_obj, mod_chunk);

// image(at, after=None) -> 1: the Lua extent holds its chunk's image, 0:
// none (it can have none, or it is no Lua extent), -1: one that no longer
// holds (made by another VM, for another address, before images were made,
// or after images that are gone or changed; given `after`, after any other
// images than those of the extents it names), which a new put of the same
// chunk makes again. A question: it keeps no extent.
static mp_obj_t mod_image(size_t n_args, const mp_obj_t *args) {
    const void *img;
    uint32_t after[MOY_CODE_AFTER];
    bool given = n_args > 1 && args[1] != mp_const_none;
    int nafter = given ? offsets(args[1], after) : 0;
    int rc = image_take((uint32_t)mp_obj_get_int(args[0]), given ? after : NULL, nafter, &img,
                        NULL, false);
    return MP_OBJ_NEW_SMALL_INT(rc == MOY_CODE_IMAGE_OK ? 1 : rc == MOY_CODE_IMAGE_NONE ? 0 : -1);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_image_obj, 1, 2, mod_image);

static mp_obj_t mod_drop(mp_obj_t at) {
    int rc = moy_code_drop((uint32_t)mp_obj_get_int(at));
    if (rc < 0) {
        raise_errno(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_drop_obj, mod_drop);

// lua(key, path, after=()) -> the offset of the live Lua extent holding the
// signed chunk at `path` under `key`, put there first where it is not
// (moy_code_lua), or None: its script is read as its text.
static mp_obj_t mod_lua(size_t n_args, const mp_obj_t *args) {
    size_t key_n;
    const char *key = mp_obj_str_get_data(args[0], &key_n);
    uint32_t after[MOY_CODE_AFTER];
    int nafter = n_args > 2 ? offsets(args[2], after) : 0;
    uint32_t at = moy_code_lua(key, key_n, mp_obj_str_get_str(args[1]), after, nafter);
    return at != 0u ? mp_obj_new_int_from_uint(at) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_lua_obj, 2, 3, mod_lua);

// lua_install(folder) -> the scripts of the Lua cart in `folder` that run in
// place, each order its states load them written (moy_code_lua_install).
static mp_obj_t mod_lua_install(mp_obj_t folder) {
    return MP_OBJ_NEW_SMALL_INT(moy_code_lua_install(mp_obj_str_get_str(folder)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_lua_install_obj, mod_lua_install);

// evict() -> True when the oldest extent the boot does not hold was dropped.
static mp_obj_t mod_evict(void) {
    return mp_obj_new_bool(moy_code_evict());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_evict_obj, mod_evict);

static mp_obj_t mod_pin(mp_obj_t at, mp_obj_t on) {
    int rc = moy_code_pin((uint32_t)mp_obj_get_int(at), mp_obj_is_true(on));
    if (rc < 0) {
        raise_errno(rc);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_pin_obj, mod_pin);

// use(at, on): a run's use of extent `at` taken (False when the table is
// full) or given back, as moy_code_aot or moy_code_elf takes a run's and
// moy_code_done gives it back.
static mp_obj_t mod_use(mp_obj_t at_in, mp_obj_t on) {
    uint32_t at = (uint32_t)mp_obj_get_int(at_in);
    moy_store_lock();
    bool ok = mp_obj_is_true(on) ? use(at) : (unuse(at), true);
    moy_store_unlock();
    return mp_obj_new_bool(ok);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_use_obj, mod_use);

// view(at) -> the live extent's payload as a read-only memoryview of the
// mapped flash.
static mp_obj_t mod_view(mp_obj_t at_in) {
    uint32_t at = (uint32_t)mp_obj_get_int(at_in);
    moy_store_lock();
    area_t a;
    const moy_code_head_t *h = NULL;
    if (area_of(&a) && at >= a.lo && at < a.hi && (at % MOY_CODE_SECTOR) == 0) {
        h = head_at(&a, at);
        if (h != NULL && !live(&a, at)) {
            h = NULL;
        }
    }
    moy_store_unlock();
    if (h == NULL) {
        raise_errno(-MOY_ENOENT);
    }
    return mp_obj_new_memoryview('B', h->size, (void *)(at_map(&a, at) + MOY_CODE_PAYLOAD));
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_view_obj, mod_view);

// run(mpy, globals): a compiled module's code run with `globals` as its
// namespace, as exec runs a code object. Bytes inside the area's mapping are
// referenced where they lie -- the bytecode, its strings, the names it
// interns -- as frozen code's are; any other buffer is copied in, as an
// import from a file copies. `mpy` a str is the module's file, read a
// buffer at a time as an import reads it (its path interned, as an import's
// is), so the file is never whole on the heap.
static mp_obj_t mod_run(mp_obj_t mpy, mp_obj_t globals) {
    if (!mp_obj_is_type(globals, &mp_type_dict)) {
        mp_raise_TypeError(MP_ERROR_TEXT("globals must be a dict"));
    }
    mp_reader_t reader;
    bool rom = false;
    if (mp_obj_is_str(mpy)) {
#if MICROPY_HAS_FILE_READER
        mp_reader_new_file(&reader, qstr_from_str(mp_obj_str_get_str(mpy)));
#else
        mp_raise_OSError(MP_ENOENT);
#endif
    } else {
        mp_buffer_info_t bi;
        mp_get_buffer_raise(mpy, &bi, MP_BUFFER_READ);
        moy_store_lock();
        rom = moy_code_mapped(bi.buf, bi.len);
        moy_store_unlock();
        mp_reader_new_mem(&reader, bi.buf, bi.len, rom ? MP_READER_IS_ROM : 0);
    }
    mp_module_context_t *ctx = m_new_obj(mp_module_context_t);
    ctx->module.base.type = &mp_type_module;
    ctx->module.globals = MP_OBJ_TO_PTR(globals);
    mp_compiled_module_t cm;
    cm.context = ctx;
    mp_raw_code_load(&reader, &cm);
    mp_obj_t fun = mp_make_function_from_proto_fun(cm.rc, ctx, NULL);
    nlr_jump_callback_node_globals_locals_t saved;
    saved.globals = mp_globals_get();
    saved.locals = mp_locals_get();
    mp_globals_set(MP_OBJ_TO_PTR(globals));
    mp_locals_set(MP_OBJ_TO_PTR(globals));
    nlr_push_jump_callback(&saved.callback, mp_globals_locals_set_from_nlr_jump_callback);
    mp_call_function_0(fun);
    nlr_pop_jump_callback(true);
    return mp_obj_new_bool(rom);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_run_obj, mod_run);

// xip([on]) -> (functions, bytes, copied, lo, hi): the native functions whose
// code the loader ran in place since the boot (moy_code_exec), their code's
// bytes, the functions offered and copied instead, and the lowest and highest
// execution address answered (0 when none). `on` False copies every function
// loaded after it, as a port without the hook does: an A/B's other half.
static mp_obj_t mod_xip(size_t n_args, const mp_obj_t *args) {
    if (n_args > 0) {
        s_xip_off = !mp_obj_is_true(args[0]);
    }
    mp_obj_t t[5] = {
        mp_obj_new_int_from_uint(s_xip_n), mp_obj_new_int_from_uint(s_xip_bytes),
        mp_obj_new_int_from_uint(s_xip_copied), mp_obj_new_int_from_uint(s_xip_lo),
        mp_obj_new_int_from_uint(s_xip_hi),
    };
    return mp_obj_new_tuple(5, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_xip_obj, 0, 1, mod_xip);

#if MICROPY_PERSISTENT_CODE_SAVE && MICROPY_ENABLE_COMPILER
#include "py/compile.h"
#include "py/lexer.h"
#include "py/nativeglue.h"
#include "py/parse.h"
#include "py/stream.h"
#if defined(__has_include)
#if __has_include("sdkconfig.h")
#include "sdkconfig.h"
#if CONFIG_IDF_TARGET_ESP32S3
#include "soc/ext_mem_defs.h"
#ifndef SOC_IRAM0_CACHE_ADDRESS_LOW
#error "an ESP32-S3's native code is read through its D-bus alias: no address map"
#endif
#endif
#endif
#endif

// Each native function of `rc`'s tree pointed at the address a data load
// reads its code at. An ESP32-S3 commits a function into PSRAM and runs it
// through the I-bus alias, which a byte load faults on; the same bytes lie
// at the D-bus alias (tools/patch_native_code_psram.py). The tree is only
// saved after this, never run.
static void readable(mp_raw_code_t *rc) {
    #if defined(SOC_IRAM0_CACHE_ADDRESS_LOW) && defined(SOC_DRAM0_CACHE_ADDRESS_LOW)
    uintptr_t a = (uintptr_t)rc->fun_data;
    if (rc->kind != MP_CODE_BYTECODE
        && a >= SOC_IRAM0_CACHE_ADDRESS_LOW && a < SOC_IRAM0_CACHE_ADDRESS_HIGH) {
        rc->fun_data = (const void *)(a - SOC_IRAM0_CACHE_ADDRESS_LOW + SOC_DRAM0_CACHE_ADDRESS_LOW);
    }
    #endif
    for (size_t i = 0; i < rc->n_children; i++) {
        readable(rc->children[i]);
    }
}

// The saver's output into a writable stream a piece at a time: the module's
// bytes never lie whole in the heap.
typedef struct {
    mp_obj_t f;
    int err;
    size_t n;
    uint8_t buf[256];
} sink_t;

static void sink_flush(sink_t *s) {
    if (s->n > 0 && s->err == 0) {
        mp_stream_rw(s->f, s->buf, s->n, &s->err, MP_STREAM_RW_WRITE);
    }
    s->n = 0;
}

static void sink_strn(void *env, const char *str, size_t len) {
    sink_t *s = env;
    while (len > 0) {
        size_t k = sizeof(s->buf) - s->n < len ? sizeof(s->buf) - s->n : len;
        memcpy(s->buf + s->n, str, k);
        s->n += k;
        str += k;
        len -= k;
        if (s->n == sizeof(s->buf)) {
            sink_flush(s);
        }
    }
}

// compile(src, f): the module `src` compiled by this board, as the Player's
// compile does (the name "<cart>", native where it says so), and saved into
// `f`, a stream open for writing: the bytes of a compiled copy
// (code_area.save_copy), this chip's machine code in it, written as the saver
// makes them, so the heap never holds the module's bytes whole. The compile's
// own functions are never run.
static mp_obj_t mod_compile(mp_obj_t src, mp_obj_t f) {
    mp_buffer_info_t bi;
    mp_get_buffer_raise(src, &bi, MP_BUFFER_READ);
    mp_get_stream_raise(f, MP_STREAM_OP_WRITE);
    mp_lexer_t *lex = mp_lexer_new_from_str_len(MP_QSTR__lt_cart_gt_, bi.buf, bi.len, 0);
    mp_parse_tree_t pt = mp_parse(lex, MP_PARSE_FILE_INPUT);
    mp_compiled_module_t cm;
    cm.context = m_new_obj(mp_module_context_t);
    cm.context->module.base.type = &mp_type_module;
    cm.context->module.globals = mp_globals_get();
    cm.arch_flags = 0;                  // this chip's own: its loader takes them
    mp_compile_to_raw_code(&pt, MP_QSTR__lt_cart_gt_, false, &cm);
    readable((mp_raw_code_t *)cm.rc);
    sink_t sink = { .f = f };
    mp_print_t print = { &sink, sink_strn };
    mp_raw_code_save(&cm, &print);
    sink_flush(&sink);
    if (sink.err != 0) {
        mp_raise_OSError(sink.err);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_compile_obj, mod_compile);

// build(): this firmware's tag for the copies it saves
// (code_area.save_copy, code_area.current). A saved copy's machine code calls
// mp_fun_table by index and reads the VM's structures by their offsets, so
// its tag is the board's build's crc32 over the patched MicroPython sources
// that fix them (tools/code_abi.py, MOY_CODE_ABI), which an image's layout
// never moves. A build that generated none tags its copies with a crc32 over
// the table's own words, which every move of the image's code changes.
#if __has_include("moy_code_abi.gen.h")
#include "moy_code_abi.gen.h"
#endif
static mp_obj_t mod_build(void) {
#ifdef MOY_CODE_ABI
    return mp_obj_new_int_from_uint(MOY_CODE_ABI);
#else
    return mp_obj_new_int_from_uint(moy_fs_crc32(0, &mp_fun_table, sizeof(mp_fun_table)));
#endif
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_build_obj, mod_build);
#endif

static const mp_rom_map_elem_t moy_code_globals_table[] = {
    {MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_code)},
    {MP_ROM_QSTR(MP_QSTR_area), MP_ROM_PTR(&mod_area_obj)},
    {MP_ROM_QSTR(MP_QSTR_floor), MP_ROM_PTR(&mod_floor_obj)},
    {MP_ROM_QSTR(MP_QSTR_give), MP_ROM_PTR(&mod_give_obj)},
    {MP_ROM_QSTR(MP_QSTR_given), MP_ROM_PTR(&mod_given_obj)},
    {MP_ROM_QSTR(MP_QSTR_entries), MP_ROM_PTR(&mod_entries_obj)},
    {MP_ROM_QSTR(MP_QSTR_size), MP_ROM_PTR(&mod_size_obj)},
    {MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&mod_stats_obj)},
    {MP_ROM_QSTR(MP_QSTR_put), MP_ROM_PTR(&mod_put_obj)},
    {MP_ROM_QSTR(MP_QSTR_image), MP_ROM_PTR(&mod_image_obj)},
    {MP_ROM_QSTR(MP_QSTR_drop), MP_ROM_PTR(&mod_drop_obj)},
    {MP_ROM_QSTR(MP_QSTR_pin), MP_ROM_PTR(&mod_pin_obj)},
    {MP_ROM_QSTR(MP_QSTR_use), MP_ROM_PTR(&mod_use_obj)},
    {MP_ROM_QSTR(MP_QSTR_view), MP_ROM_PTR(&mod_view_obj)},
    {MP_ROM_QSTR(MP_QSTR_run), MP_ROM_PTR(&mod_run_obj)},
    {MP_ROM_QSTR(MP_QSTR_xip), MP_ROM_PTR(&mod_xip_obj)},
    #if MICROPY_PERSISTENT_CODE_SAVE && MICROPY_ENABLE_COMPILER
    {MP_ROM_QSTR(MP_QSTR_compile), MP_ROM_PTR(&mod_compile_obj)},
    {MP_ROM_QSTR(MP_QSTR_build), MP_ROM_PTR(&mod_build_obj)},
    #endif
    {MP_ROM_QSTR(MP_QSTR_PYTHON), MP_ROM_INT(MOY_CODE_KIND_PYTHON)},
    {MP_ROM_QSTR(MP_QSTR_LUA), MP_ROM_INT(MOY_CODE_KIND_LUA)},
    {MP_ROM_QSTR(MP_QSTR_AOT), MP_ROM_INT(MOY_CODE_KIND_AOT)},
    {MP_ROM_QSTR(MP_QSTR_ELF), MP_ROM_INT(MOY_CODE_KIND_ELF)},
    {MP_ROM_QSTR(MP_QSTR_evict), MP_ROM_PTR(&mod_evict_obj)},
    {MP_ROM_QSTR(MP_QSTR_lua), MP_ROM_PTR(&mod_lua_obj)},
    {MP_ROM_QSTR(MP_QSTR_lua_install), MP_ROM_PTR(&mod_lua_install_obj)},
    {MP_ROM_QSTR(MP_QSTR_put_file), MP_ROM_PTR(&mod_put_file_obj)},
    {MP_ROM_QSTR(MP_QSTR_chunk), MP_ROM_PTR(&mod_chunk_obj)},
};
static MP_DEFINE_CONST_DICT(moy_code_globals, moy_code_globals_table);

const mp_obj_module_t moy_code_module = {
    .base = {&mp_type_module},
    .globals = (mp_obj_dict_t *)&moy_code_globals,
};
MP_REGISTER_MODULE(MP_QSTR_moy_code, moy_code_module);

#endif
