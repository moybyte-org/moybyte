// The crash-safe write cut at every block write: oofatfs on a RAM card behind
// the card volume's read cache (moy_cache.h, every hit compared with the card)
// and littlefs2 on a RAM flash, under the sanitizers.
//
// tools/native_check.py --component fs builds it (`sanitize`), and so does
// tests/test_moy_store.py. `fuzz_fs --matrix` is the power-cut matrix: every
// scripted write sequence, on both media, cut at every block write it makes;
// `fuzz_fs SEED RUNS` (MOY_FS_FUZZ_MAIN) runs seeded random sequences with a
// random cut; under libFuzzer the input is the program.
//
// A cut at step k lands the first k block writes (a sector, a prog or an
// erase) and drops every one after it -- the medium as the power left it,
// while the code runs on against a device that no longer listens. The volume
// is then mounted afresh from the RAM image, the store's marker cache dropped
// as a reboot drops it, and every file the sequence touched must read as the
// version before the sequence or the version it was writing, whole.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define FFCONF_H "lib/oofatfs/ffconf.h"
#include "lib/littlefs/lfs2.h"
#include "lib/oofatfs/ff.h"
#include "lib/oofatfs/diskio.h"
#include "moy_cache.h"
#include "moy_cat.h"
#include "moy_files.h"
#include "moy_fs.h"
#include "moy_journal.h"
#include "moy_json.h"
#include "moy_load.h"
#include "moy_pack.h"
#include "moy_plog.h"
#include "moy_pmem.h"
#include "moy_seed.h"
#include "moy_ufiles.h"

#define CHECK(c) do { \
        if (!(c)) { \
            fprintf(stderr, "fuzz_fs: %s:%d: %s (medium %d, case %d, cut %ld)\n", \
                    __FILE__, __LINE__, #c, medium, scase, last_cut); \
            abort(); \
        } \
} while (0)

static int medium, scase;       // 0 a FAT card (FAT12), 1 littlefs, 2 an exFAT card, 3 a FAT32 card
#define CARD (medium != 1)
static long cut_at = -1;        // -1: no cut
static long writes;
static long last_cut = -1;   // the cut the sequence under check was made with             // block writes made since the medium was armed

// -- the imports, counted ----------------------------------------------------------

static long scratch, kept;

void moy_store_tick(void) {
}

void *moy_store_alloc(size_t n) {
    size_t *p = calloc(1, n + 2 * sizeof(size_t));
    if (p == NULL) {
        return NULL;
    }
    p[0] = n;
    p[1] = 0;
    scratch += (long)n;
    return p + 2;
}

void *moy_store_keep(size_t n) {
    size_t *p = moy_store_alloc(n);
    if (p != NULL) {
        p[-1] = 1;
        scratch -= (long)n;
        kept += (long)n;
    }
    return p;
}

void moy_store_free(void *q, size_t n) {
    if (q == NULL) {
        return;
    }
    size_t *p = (size_t *)q - 2;
    if (p[0] != n) {
        fprintf(stderr, "fuzz_fs: freed %zu bytes of %zu\n", n, p[0]);
        abort();
    }
    if (p[1]) {
        kept -= (long)n;
    } else {
        scratch -= (long)n;
    }
    free(p);
}

// -- the media -------------------------------------------------------------------------

#define SECTOR 512u
// exFAT's least volume, and one of FAT32's least number of clusters.
#define SECTORS (medium == 3 ? SECTORS_MOST : medium == 2 ? 4096u : 512u)
#define SECTORS_MOST 70000u
#define LBLOCK 512u
#define LBLOCKS 256u

// The RAM card, the sectors ever written: one never written reads as zeros.
#define POOL 4096u
typedef struct {
    uint16_t at[SECTORS_MOST];          // the sector's place in `px`, 0 none
    uint16_t n;
    uint8_t px[POOL + 1u][SECTOR];
} disk_t;
static disk_t disk;

static void disk_copy(disk_t *to, const disk_t *from) {
    memcpy(to->at, from->at, SECTORS * sizeof to->at[0]);
    memcpy(to->px, from->px, (from->n + 1u) * SECTOR);
    to->n = from->n;
}

static uint8_t *disk_at(uint32_t s) {
    if (disk.at[s] == 0) {
        CHECK(disk.n < POOL);
        disk.at[s] = ++disk.n;
        memset(disk.px[disk.n], 0, SECTOR);
    }
    return disk.px[disk.at[s]];
}

static uint8_t flash[LBLOCKS * LBLOCK];
#define PLOG_SECTORS 4u
#define LOG_CASE(c) ((c) >= 18)  // with the pmem log on the flash medium
static uint8_t plog[PLOG_SECTORS * MOY_PLOG_SECTOR];

static int torn;                        // the cut leaves the first half (1) or the last (2) of the
static uint32_t note;                   // move note's sector, where it falls on it
static uint32_t unread;                 // the card does not read this sector
static int refuses;                     // the card takes no write
static long fail_at = -1;               // the first write the card refuses, and says so
static long fail_for = 1;               // how many it refuses from there
static int said_no;                     // it did, in the run under check
static int notes = 1, cut_notes = 1;    // whether the firmware makes the move note, and the
                                        // one the power goes under

static int lies;                        // what is wrong with the note after the cut (lie())

// Whether the mount after a cut can tell a pair: there was a note, and it says
// where the two are.
#define SETTLES (notes && cut_notes && lies != 2 && !(lies != 0 && medium == 2))

static int lands(void) {
    long k = writes++;
    return cut_at < 0 || k < cut_at;
}

// The RAM card, below the cache as a board's card driver is below moy_card.c.
static int ram_io(void *ctx, uint32_t start, uint8_t *buf, uint32_t n, int write) {
    (void)ctx;
    if ((size_t)start + n > SECTORS) {
        return 1;
    }
    if (!write && unread != 0 && start <= unread && unread < start + n) {
        return 1;
    }
    if (write && fail_at >= 0 && writes + (long)n > fail_at && writes < fail_at + fail_for) {
        writes = writes < fail_at ? fail_at + 1 : writes + 1;
        return 1;
    }
    for (uint32_t i = 0; i < n; i++) {
        const uint8_t *from = buf == NULL ? disk.px[0] : buf + (size_t)i * SECTOR;
        if (!write) {
            memcpy(buf + (size_t)i * SECTOR, disk.px[disk.at[start + i]], SECTOR);
        } else if (lands()) {
            if (disk.at[start + i] != 0 || memcmp(from, disk.px[0], SECTOR) != 0) {
                memcpy(disk_at(start + i), from, SECTOR);
            }
        } else if (torn != 0 && writes - 1 == cut_at && note != 0 && start + i == note) {
            size_t half = SECTOR / 16u;         // inside what the note says
            memcpy(disk_at(start + i) + (torn == 2) * half, from + (torn == 2) * half,
                   torn == 2 ? SECTOR - half : half);
        }
    }
    return 0;
}

static uint8_t cache_slots[MOY_CACHE_SLOTS * MOY_CACHE_SECTOR];
static moy_cache_t cache = { .io = ram_io, .slots = cache_slots, .check = 1 };

DRESULT disk_read(void *drv, BYTE *buff, DWORD sector, UINT count) {
    (void)drv;
    int rc = moy_cache_read(&cache, buff, sector, count);
    CHECK(rc != MOY_CACHE_ESTALE);
    return rc == 0 ? RES_OK : RES_PARERR;
}

DRESULT disk_write(void *drv, const BYTE *buff, DWORD sector, UINT count) {
    if (refuses) {
        return RES_WRPRT;
    }
    (void)drv;
    return moy_cache_write(&cache, buff, sector, count) == 0 ? RES_OK : RES_PARERR;
}

DRESULT disk_ioctl(void *drv, BYTE cmd, void *buff) {
    (void)drv;
    switch (cmd) {
        case CTRL_SYNC:
            return RES_OK;
        case GET_SECTOR_COUNT:
            *(DWORD *)buff = SECTORS;
            return RES_OK;
        case GET_SECTOR_SIZE:
            *(WORD *)buff = SECTOR;
            return RES_OK;
        case GET_BLOCK_SIZE:
            *(DWORD *)buff = 1;
            return RES_OK;
        case IOCTL_INIT:
        case IOCTL_STATUS:
            *(DSTATUS *)buff = 0;
            return RES_OK;
        default:
            return RES_PARERR;
    }
}

DWORD get_fattime(void) {
    return ((DWORD)(2026 - 1980) << 25) | (10u << 21) | (6u << 16);
}

static int l_read(const struct lfs2_config *c, lfs2_block_t b, lfs2_off_t off,
                  void *buf, lfs2_size_t n) {
    (void)c;
    memcpy(buf, flash + (size_t)b * LBLOCK + off, n);
    return 0;
}

static int l_prog(const struct lfs2_config *c, lfs2_block_t b, lfs2_off_t off,
                  const void *buf, lfs2_size_t n) {
    (void)c;
    if (lands()) {
        memcpy(flash + (size_t)b * LBLOCK + off, buf, n);
    }
    return 0;
}

static int l_erase(const struct lfs2_config *c, lfs2_block_t b) {
    (void)c;
    if (lands()) {
        memset(flash + (size_t)b * LBLOCK, 0xff, LBLOCK);
    }
    return 0;
}

// The pmem log's RAM flash: a program ANDs its bytes in, 16 at a time, and
// an erase sets the sector's second half, then its first: each piece is one
// block write a cut can stop before.
static int g_prog(void *ctx, uint32_t off, const void *buf, uint32_t n) {
    (void)ctx;
    const uint8_t *b = buf;
    for (uint32_t i = 0; i < n; i += 16u) {
        if (!lands()) {
            continue;
        }
        for (uint32_t j = i; j < n && j < i + 16u; j++) {
            plog[off + j] &= b[j];
        }
    }
    return 0;
}

static int g_erase(void *ctx, uint32_t off) {
    (void)ctx;
    if (lands()) {
        memset(plog + off + MOY_PLOG_SECTOR / 2u, 0xff, MOY_PLOG_SECTOR / 2u);
    }
    if (lands()) {
        memset(plog + off, 0xff, MOY_PLOG_SECTOR / 2u);
    }
    return 0;
}

static int l_sync(const struct lfs2_config *c) {
    (void)c;
    return 0;
}

static uint8_t l_rbuf[64], l_pbuf[64], l_look[16];
static const struct lfs2_config lcfg = {
    .read = l_read, .prog = l_prog, .erase = l_erase, .sync = l_sync,
    .read_size = 16, .prog_size = 16, .block_size = LBLOCK,
    .block_count = LBLOCKS, .block_cycles = 100, .cache_size = 64,
    .lookahead_size = 16, .read_buffer = l_rbuf, .prog_buffer = l_pbuf,
    .lookahead_buffer = l_look,
};

static FATFS fatfs;
static lfs2_t lfs;
static int mounted;
static int old_card;                    // the firmware makes no move note (moy_vol.h)

int moy_vol_at(const char *path, moy_vol_t *v, const char **rest) {
    if (!mounted) {
        return MOY_ENODEV;
    }
    v->kind = CARD ? MOY_VOL_KIND_FAT : MOY_VOL_KIND_LFS2;
    v->fs = CARD ? (void *)&fatfs : (void *)&lfs;
    *rest = path;
    return 0;
}

static void format(void) {
    cut_at = -1;
    if (CARD) {
        moy_cache_drop_all(&cache);
        cache.every = 0;
        static uint8_t work[SECTOR];
        memset(disk.at, 0, sizeof disk.at);
        disk.n = 0;
        memset(&fatfs, 0, sizeof fatfs);
        fatfs.drv = NULL;
        CHECK(f_mkfs(&fatfs, (medium == 3 ? FM_FAT32 : medium == 2 ? FM_EXFAT : FM_FAT) | FM_SFD, 0, work, sizeof work) == FR_OK);
    } else {
        memset(flash, 0xff, sizeof flash);
        CHECK(lfs2_format(&lfs, &lcfg) == 0);
    }
    memset(plog, 0xff, sizeof plog);
}

static void mount(void) {
    if (CARD) {
        moy_cache_drop_all(&cache);
        cache.every = 0;
        memset(&fatfs, 0, sizeof fatfs);
        CHECK(f_mount(&fatfs) == FR_OK);
        cache.base = (uint32_t)fatfs.database;
        cache.every = fatfs.csize;
        if (!old_card) {
            int rc = moy_vol_fat_moves(&fatfs);
            note = fatfs.movesect;
            CHECK(cut_at >= 0 || (rc == 0 && fatfs.movesect != 0));
        }
    } else {
        memset(&lfs, 0, sizeof lfs);
        CHECK(lfs2_mount(&lfs, &lcfg) == 0);
        CHECK(lfs2_fs_mkconsistent(&lfs) == 0);     // as moy_kvfs.c mounts it
        if (LOG_CASE(scase)) {
            moy_plog_medium_t m = { .map = plog, .size = sizeof plog, .prog = g_prog,
                                    .erase = g_erase };
            moy_plog_attach(&m, &lfs);
        }
    }
    mounted = 1;
}

// The power goes: the instance is dropped as it stands, the store's marker
// cache with it, and nothing it holds reaches the medium again.
static void unmount_cold(void) {
    moy_vol_unwind();
    moy_fs_roots_clear();
    moy_plog_attach(NULL, NULL);
    mounted = 0;
    CHECK(scratch == 0 && kept == 0);
}

// -- the catalogue over whatever the medium holds ---------------------------------------

static long scanned;

static int count_entry(void *ctx, const moy_cat_entry_t *e) {
    (void)ctx;
    CHECK(e->folder_n > 0 && e->main != NULL && e->man != NULL);
    CHECK(moy_json_valid(e->man, e->man_n) == MOY_JSON_OK);
    for (size_t i = 0; i < e->scenes_n; i++) {
        CHECK(e->scenes[i] != NULL);
    }
    scanned++;
    return 0;
}

// `ctx` non-NULL: a lean load, whose scenes are names with their texts left
// in the folder.
static int count_cart(void *ctx, const moy_cart_t *c) {
    CHECK((c->src != NULL || c->mpy != NULL) && c->e.main != NULL);
    for (size_t i = 0; i < c->scenes_n; i++) {
        CHECK(c->scenes[i].name != NULL && (ctx != NULL || c->scenes[i].text != NULL));
    }
    scanned++;
    return 0;
}

// A scan of the root and an entry of each folder in it: whatever a cut left,
// it reads or refuses, leaves the working folder as it found it and holds no
// scratch after.
static void scan_all(const char *root) {
    DWORD cdir = fatfs.cdir;
    moy_cat_scan(root, count_entry, NULL, NULL);
    moy_cat_entry(root, count_entry, NULL, NULL);
    moy_cat_entry("/carts/a.moy", count_entry, NULL, NULL);
    moy_cat_load("/carts/a.moy", 0, count_cart, NULL, NULL);
    moy_cat_load("/carts/moybyte.hop.moy", 1, count_cart, NULL, (void *)1);
    for (int i = 0; i < 6; i++) {
        char p[32];
        snprintf(p, sizeof p, "/carts/c%d.moy", i);
        moy_cat_load(p, 0, count_cart, NULL, NULL);
    }
    if (CARD) {
        CHECK(fatfs.cdir == cdir);
    }
    CHECK(scratch == 0);
}

// moy_json over arbitrary bytes: whatever it accepts it can write again as
// text it accepts, with the same kinds, and nothing it refuses is read.
static void json_bytes(const uint8_t *data, size_t size) {
    moy_buf_t inf;
    if (moy_seed_inflate(data, size, &inf) == 0) {     // any stream: refused or whole
        moy_buf_free(&inf);
    }
    const char *t = (const char *)data, *end = t + size;
    int ok = moy_json_valid(t, size) == MOY_JSON_OK;
    const char *s = moy_json_ws(t, end);
    const char *e = moy_json_value(s, end, 1u);
    CHECK(ok == (e != NULL && moy_json_ws(e, end) == end));
    if (s < end && (*s == '{' || *s == '[')) {
        // a container nobody scanned: written whole or refused, never a fault
        size_t m = moy_json_canon(s, end, NULL, 0);
        CHECK(e == NULL || moy_json_ws(e, end) != end || m != MOY_JSON_DEEP);
    }
    if (e == NULL) {
        return;
    }
    size_t n = moy_json_canon(s, e, NULL, 0);
    CHECK(n != MOY_JSON_DEEP);
    char *out = malloc(n + 1u);
    CHECK(out != NULL);
    CHECK(moy_json_canon(s, e, out, n) == n);
    CHECK(moy_json_valid(out, n) == MOY_JSON_OK);
    CHECK(moy_json_kind(out, out + n) == moy_json_kind(s, e)
          || (moy_json_kind(s, e) == MOY_JSON_INT));
    int64_t v;
    moy_json_int(s, e, &v);
    moy_json_truthy(s, e);
    if (*s == '{' || *s == '[') {
        moy_json_iter_t it;
        const char *k, *ke, *x, *xe;
        moy_json_iter(&it, s, e);
        while (moy_json_next(&it, &k, &ke, &x, &xe)) {
            if (k != NULL) {
                char *d = malloc(moy_json_strlen(k, ke) + 1u);
                CHECK(d != NULL);
                CHECK(moy_json_str(k, ke, d) == moy_json_strlen(k, ke));
                moy_json_str_eq(k, ke, k, ke);
                free(d);
            }
        }
        const char *g, *ge;
        moy_json_get(s, e, "title", &g, &ge);
    }
    free(out);
}

// A random tree for the catalogue: cart folders whose manifests, sheets and
// scenes come from the input, scanned on the medium.
static void run_cat(const uint8_t *data, size_t size) {
    size_t i = 1;
#define NEXT() (i < size ? data[i++] : 0u)
    medium = NEXT() & 1u;
    format();
    mount();
    CHECK(moy_fs_mkdir("/carts") == 0);
    unsigned carts = NEXT() % 6u;
    char path[96];
    static const char *const manifests[] = {
        "{\"title\": \"A\", \"main\": \"main.py\", \"icon\": [3, 2, 2]}",
        "{\"format\": \"moy-1\", \"assets\": {\"scenes\": [\"b\", 3, \"a\"]}}",
        "{ broken", "[1]", "{\"runtime\": \"wasm\", \"writable\": [\"x\"], \"memory\": 2}",
        "{\"canvas\": {\"width\": 160, \"height\": 120}, \"input\": [\"touch\"]}",
        "{\"assets\": {\"scenes\": [[1]]}}", "{\"main\": 7}",
    };
    for (unsigned c = 0; c < carts; c++) {
        snprintf(path, sizeof path, "/carts/c%u.moy", c);
        moy_fs_mkdir(path);
        unsigned roll = NEXT();
        char file[128];
        if (roll & 1u) {
            snprintf(file, sizeof file, "%s/manifest.json", path);
            size_t take = NEXT() % 48u;
            if (roll & 2u && i + take <= size) {
                moy_fs_write(file, data + i, take);     // bytes from the input
                i += take;
            } else {
                const char *m = manifests[NEXT() % (sizeof manifests / sizeof manifests[0])];
                moy_fs_write(file, m, strlen(m));
            }
        }
        if (roll & 4u) {
            snprintf(file, sizeof file, "%s/main.py", path);
            moy_fs_write(file, "x", 1);
        }
        if (roll & 8u) {
            snprintf(file, sizeof file, "%s/sprites.moygfx", path);
            char sheet[600];
            size_t n = 0;
            unsigned lines = NEXT() % 20u;
            for (unsigned l = 0; l < lines && n + 40 < sizeof sheet; l++) {
                unsigned w = NEXT() % 36u;
                for (unsigned k = 0; k < w; k++) {
                    sheet[n++] = "0123456789abcdef \t"[NEXT() % 18u];
                }
                sheet[n++] = (NEXT() & 1u) ? '\n' : '\r';
            }
            moy_fs_write(file, sheet, n);
        }
        if (roll & 16u) {
            snprintf(file, sizeof file, "%s/scenes", path);
            if (roll & 32u) {
                moy_fs_write(file, "f", 1);
            } else {
                moy_fs_mkdir(file);
                snprintf(file, sizeof file, "%s/scenes/a.moyscene", path);
                moy_fs_write(file, "[]", 2);
                snprintf(file, sizeof file, "%s/scenes/b.moyscene", path);
                moy_fs_write(file, "[]", 2);
            }
        }
    }
    // the archive: a cart packed and unpacked again, then the archive with
    // input bytes written over part of it, unpacked
    char top[64];
    if (moy_pack("/carts/c0.moy", "c0.moy", "/carts/p.zip", NEXT() & 1u) >= 0) {
        CHECK(moy_unpack("/carts/p.zip", "/carts/u", top, sizeof top) >= 0);
        moy_buf_t z;
        if (moy_fs_read_file("/carts/p.zip", (size_t)-1, &z) == 0) {
            for (size_t k = 0; k < z.n && i < size; k += 1u + NEXT() % 32u) {
                z.p[k] = (char)NEXT();
            }
            moy_fs_write("/carts/q.zip", z.p, z.n);
            moy_buf_free(&z);
            moy_unpack("/carts/q.zip", "/carts/v", top, sizeof top);
        }
        moy_adopt("/carts/u", "/carts/c1.moy");
    }
#undef NEXT
    scanned = 0;
    scan_all("/carts");
    unmount_cold();
}

// -- the sequences -------------------------------------------------------------------------

#define ROOT "/carts"
#define FILE_A "/carts/a.moy/main.py"
#define FILE_B "/carts/a.moy/sprites.moygfx"
#define DEST "/carts/a.moy/.journal/0001.snap"
#define DEST_HERE "/carts/a.moy/0001.snap"

#define FILE_C "/carts/a.moy/map.moymap"
#define FILE_D "/carts/a.moy/config.json"

#define NCASES 43
#define SAVE_CASE 28                    // a compiled cart's written file (moy_files.h)
#define MOVE_CASE 29                    // a folder moved into another
#define AGAIN(c) ((c) <= 6 || (c) == SAVE_CASE) // writes that may run twice
#define NAMES(c) ((c) == 2 || (c) == SAVE_CASE || (c) == MOVE_CASE) // two names of one file while it lasts
#define UF_CASE(c) ((c) >= 12 && (c) <= 15)
#define PM_CASE(c) ((c) >= 16 && (c) <= 21)
#define JR_CASE(c) (((c) >= 22 && (c) <= 27) || (c) == 34 || (c) == 35)
#define MIX_CASE(c) ((c) >= 40)         // one history of two files, a step moving one of them
#define TWO_CASE(c) ((c) >= 36 && (c) < 40)         // two files saved, and read by who never heals
#define ONE_CASE(c) ((c) >= 30 && (c) <= 33)         // a journal of one file

static char v1[3000], v2[3000];
static size_t n1, n2;

static void fill(char *p, size_t n, unsigned seed, int utf8) {
    for (size_t i = 0; i < n; i++) {
        seed = seed * 1103515245u + 12345u;
        p[i] = (char)('a' + (seed >> 16) % 26u);
        if (utf8 && i + 1 < n && (seed >> 8) % 11u == 0) {
            p[i++] = (char)0xc3;            // a two-byte code point
            p[i] = (char)0xa9;
        }
    }
}

static int same(const moy_buf_t *b, const char *p, size_t n) {
    return b->n == n && memcmp(b->p, p, n) == 0;
}

// -- the seed --------------------------------------------------------------------------------
//
// A cart of the roster: its JSON (src the version's text), as one stored
// deflate block, which is what moy_seed_inflate reads first.

#define SEED_DIR ROOT "/moybyte.hop.moy"

static char cart_json[8000];
static uint8_t blob[8100];

static size_t seed_blob(const char *src, size_t n, int version) {
    size_t k = (size_t)snprintf(cart_json, sizeof cart_json,
        "{\"title\": \"Hop\", \"type\": \"game\", \"version\": %d, "
        "\"cfg\": {\"speed\": 3}, \"sprites\": \"0123\\n4567\", "
        "\"scenes\": {\"b\": \"[]\", \"a\": \"[1]\"}, \"src\": \"", version);
    memcpy(cart_json + k, src, n);
    k += n;
    memcpy(cart_json + k, "\"}", 2);
    k += 2;
    blob[0] = 1;                            // BFINAL, stored
    blob[1] = (uint8_t)k;
    blob[2] = (uint8_t)(k >> 8);
    blob[3] = (uint8_t)~k;
    blob[4] = (uint8_t)(~k >> 8);
    memcpy(blob + 5, cart_json, k);
    return k + 5u;
}

// One boot's seed of the cart: inflated, then written if the folder lacks it.
static int seed_once(const char *src, size_t n, int version) {
    size_t bn = seed_blob(src, n, version);
    moy_buf_t text;
    if (moy_seed_inflate(blob, bn, &text) != 0) {
        return -1;
    }
    CHECK(text.n == bn - 5u && memcmp(text.p, cart_json, text.n) == 0);
    int rc = moy_seed_write(ROOT, "moybyte.hop.moy", text.p, text.n);
    moy_buf_free(&text);
    return rc;
}

// -- the user-files layer -----------------------------------------------------------------
//
// A store under /sd/carts, so its files root is /sd/files and its marker /sd's
// (moy_ufiles.h): the item docs/a holds v1, with a sidecar of two records.

#define UF_ROOT "/sd/carts"
#define UF_ITEM "/sd/files/Documents/a.md"
#define UF_TRASHED "/sd/files/.Trash/docs/a.md"

static void uf_before(void) {
    char name[MOY_UF_NAME_MAX + 1];
    int err;
    CHECK(moy_uf_save(UF_ROOT, "docs", "a", v1, n1, name) == 0);
    CHECK(moy_uf_history_commit(UF_ROOT, "docs", "a", "[1]", 3, "{\"k\": 1}", 8, &err) == 0);
}

static void uf_sequence(void) {
    char name[MOY_UF_NAME_MAX + 1];
    int err;
    switch (scase) {
        case 12:
            moy_uf_save(UF_ROOT, "docs", "a", v2, n2, name);
            break;
        case 13:
            moy_uf_history_commit(UF_ROOT, "docs", "a", "[[2]]", 5, NULL, 0, &err);
            break;
        case 14:
            moy_uf_rename(UF_ROOT, "docs", "a", "b", name);
            break;
        default:
            moy_uf_delete(UF_ROOT, "docs", "a", name);
            break;
    }
}

// The item reads whole at one of its names, v1 (or v2, case 12), its sidecar
// parses to the records before the cut or those and the one appended, and the
// layer goes on: a save lands.
static void uf_verify(void) {
    moy_fs_root("/sd");
    moy_buf_t b;
    int binary, found = 0;
    for (int i = 0; i < 3; i++) {
        static const char *const where[] = { "a", "b", NULL };
        int rc = where[i] != NULL ? moy_uf_load(UF_ROOT, "docs", where[i], &b, &binary)
                                  : moy_fs_read(UF_TRASHED, NULL, &b);
        if (rc == 0) {
            CHECK(same(&b, v1, n1) || (scase == 12 && same(&b, v2, n2)));
            moy_buf_free(&b);
            found++;
        } else {
            CHECK(rc == MOY_UF_NONE || where[i] == NULL);
        }
    }
    CHECK(found >= 1);
    CHECK(moy_uf_history(UF_ROOT, "docs", "a", &b) == 0);
    CHECK(moy_json_valid(b.p, b.n) == MOY_JSON_OK);
    moy_buf_free(&b);
    if (scase == 13) {
        CHECK(moy_uf_history_ops(UF_ROOT, "docs", "a", &b) == 0);
        CHECK(strcmp(b.p, "[1]") == 0 || strcmp(b.p, "[1, [2]]") == 0);
        moy_buf_free(&b);
    }
    char name[MOY_UF_NAME_MAX + 1];
    CHECK(moy_uf_save(UF_ROOT, "docs", "c", v2, n2, name) == 0);
    CHECK(moy_uf_load(UF_ROOT, "docs", "c", &b, &binary) == 0 && same(&b, v2, n2));
    moy_buf_free(&b);
}

// -- a cart's pmem record (moy_pmem.h) ----------------------------------------------

#define PM_FILE "/carts/a.moy/pmem.bin"

#define PM_OTHER "/carts/b.moy/pmem.bin"

static long pm_marks[8];        // `writes` after each record the sequence wrote
static int pm_n;

// Record k's cells (0: all zero, what a file with no valid record reads as).
static void pm_cells(int32_t *c, int k) {
    for (int j = 0; j < MOY_PMEM_CELLS; j++) {
        c[j] = k ? (int32_t)((uint32_t)k * 2654435761u ^ (uint32_t)j * 40503u) : 0;
    }
    c[0] = k;
}

static void pm_put(const char *path, int k) {
    int32_t c[MOY_PMEM_CELLS];
    pm_cells(c, k);
    CHECK(moy_pmem_write(path, c) == 0);
}

static void pm_write(int k) {
    int32_t c[MOY_PMEM_CELLS];
    pm_cells(c, k);
    moy_pmem_write(PM_FILE, c);
    pm_marks[pm_n++] = writes;
}

// The record the read starts from, and the last the sequence writes.
static int pm_first(void) {
    switch (scase) {
        case 16: case 18: return 1;
        case 19: return 3;
        case 20: return 2;
        case 21: return 10;
        default: return 0;
    }
}

static int pm_last(void) {
    switch (scase) {
        case 16: case 18: return 4;
        case 17: return 2;
        case 21: return 14;
        default: return 0;
    }
}

// The cases:
//   16 records 2, 3 and 4 written over record 1    17 records 1 and 2 where there was none
// and with the pmem log on the flash medium (on the card, the file's):
//   18 records 2, 3 and 4 logged over the file's 1
//   19 records 2 and 3 logged over the file's 1, then written back and the
//      log erased (moy_pmem_settle, moy_pmem_tidy to the end)
//   20 record 2 logged over the file's 1, then the cart's folder forgotten
//   21 the log full of records 2..10 and another cart's newest, then 11..14:
//      a sector erased on the save path
static void pm_sequence(void) {
    pm_n = 0;
    if (scase == 19) {
        moy_pmem_settle(NULL);
        while (moy_pmem_tidy()) {
        }
        return;
    }
    if (scase == 20) {
        moy_pmem_forget("/carts/a.moy");
        return;
    }
    for (int k = pm_first() + 1; k <= pm_last(); k++) {
        pm_write(k);
    }
    if (medium == 1 && LOG_CASE(scase) && cut_at < 0) {
        moy_plog_stats_t st;            // uncut, the saves were the log's
        moy_plog_stats(&st, 0);
        CHECK(st.appends == (uint32_t)pm_n && st.refused == 0);
        CHECK(st.erases_now == (scase == 21 ? 1u : 0u));
    }
}

// The read is the newest record whose every block write landed or the one
// after it, never a mix (20: the logged one or the file's): then two more
// records land and read back, and the log written back and erased reads them
// still.
static void pm_verify(void) {
    int32_t got[MOY_PMEM_CELLS], want[MOY_PMEM_CELLS];
    int first = pm_first(), landed = 0;
    while (landed < pm_n && (last_cut < 0 || pm_marks[landed] <= last_cut)) {
        landed++;
    }
    int valid = moy_pmem_read(PM_FILE, got);
    CHECK(valid == (got[0] != 0));
    int k = got[0];
    if (scase == 20) {
        CHECK(k == 2 || k == 1);
    } else {
        CHECK(k == first + landed || (landed < pm_n && k == first + landed + 1));
    }
    pm_cells(want, k);
    CHECK(memcmp(got, want, sizeof got) == 0);
    if (scase == 21) {
        pm_cells(want, 50);
        CHECK(moy_pmem_read(PM_OTHER, got) == 1 && memcmp(got, want, sizeof got) == 0);
    }
    for (int again = 7; again <= 8; again++) {
        pm_cells(want, again);
        CHECK(moy_pmem_write(PM_FILE, want) == 0);
        CHECK(moy_pmem_read(PM_FILE, got) == 1 && memcmp(got, want, sizeof got) == 0);
    }
    if (LOG_CASE(scase)) {
        CHECK(moy_pmem_settle(NULL) == 0);
        while (moy_pmem_tidy()) {
        }
        CHECK(moy_pmem_read(PM_FILE, got) == 1 && memcmp(got, want, sizeof got) == 0);
        moy_plog_stats_t st;
        moy_plog_stats(&st, 0);
        CHECK(st.alive == 0);
        if (scase == 20 && last_cut < 0) {      // its cart deleted while it plays on
            CHECK(moy_pmem_write(PM_FILE, want) == 0);
            moy_cat_rmtree("/carts/a.moy");
            CHECK(moy_pmem_write(PM_FILE, want) == MOY_ENOENT);
            moy_plog_stats(&st, 0);
            CHECK(st.alive == 0);
            CHECK(moy_fs_mkdir("/carts/a.moy") == 0 && moy_pmem_read(PM_FILE, got) == 0);
        }
    }
}

static void pm_before(void) {
    if (scase == 16 || scase >= 18) {
        pm_put(PM_FILE, 1);
    }
    if (!LOG_CASE(scase)) {
        return;
    }
    CHECK(moy_pmem_settle(NULL) == 0);      // record 1 is the file's
    while (moy_pmem_tidy()) {
    }
    // the log's state: written with the log on (mount attached it)
    if (scase == 19) {
        pm_put(PM_FILE, 2);
        pm_put(PM_FILE, 3);
    } else if (scase == 20) {
        pm_put(PM_FILE, 2);
    } else if (scase == 21) {
        CHECK(moy_fs_mkdir("/carts/b.moy") == 0);
        pm_put(PM_OTHER, 50);
        for (int k = 2; k <= 10; k++) {
            pm_put(PM_FILE, k);
        }
    }
}

// The state before the sequence: the folders, and v1 published at A and B.
// -- the journal's steps: cases 22 to 27, 34 and 35 -------------------------------------------
//
// A cart whose main.py and map.moymap hold v1 and whose scene is not there (a
// level Junior adds), or whose main.py and recording hold v1: a save writes v2
// to all of them. Whatever a cut leaves, the cart opened again
// (moy_journal_recover) has every file of one version, and a walk moves them
// together.

#define JCART "/carts/a.moy"
#define JREC (scase == 24 || scase == 25)
#define THIN_N 64

static const char *const JR_FILES[] = { "main.py", "map.moymap", "scenes.moyscene" };
static const char *const JR_SOUND[] = { "main.py", "clip_00.pcm" };

static void jr_path(char *p, const char *f) {
    snprintf(p, 64, JCART "/%s", f);
}

static int jr_save(const char *v, size_t n, int64_t ts) {
    if (scase == 27 || scase == 35) {   // the store's saver's: one call for all, or file by file
        moy_jfile_t f[3];
        moy_jstep_t s = { .ts = ts, .at = -1, .set = JR_FILES, .nset = 3 };
        uint32_t opened;
        for (size_t i = 0; i < 3u; i++) {
            f[i] = (moy_jfile_t){ .file = JR_FILES[i], .data = v, .n = n, .step = 1 };
        }
        if (scase == 27) {
            return moy_journal_save(JCART, f, 3, MOY_JSAVE_BASE | MOY_JSAVE_MARK | MOY_JSAVE_DONE,
                                    &s, &opened);
        }
        int rc = 0;
        for (size_t i = 0; i < 3u && rc == 0; i++) {
            rc = moy_journal_save(JCART, &f[i], 1, MOY_JSAVE_BASE | MOY_JSAVE_MARK, &s, &opened);
        }
        return rc != 0 ? rc : moy_journal_save(JCART, NULL, 0, MOY_JSAVE_DONE, &s, &opened);
    }
    const char *const *fs = JREC ? JR_SOUND : JR_FILES;
    size_t nf = JREC ? 2u : 3u;
    moy_jstep_t st = { .ts = ts, .at = -1, .set = fs, .nset = nf };
    uint32_t was;
    char p[64];
    moy_jfile_t what[3];
    for (size_t i = 0; i < nf; i++) {
        what[i] = (moy_jfile_t){ .file = fs[i], .data = v, .n = n };
    }
    int rc = scase == 22 ? 0
             : moy_journal_base(JCART, fs, nf, JREC ? 1u : 0u, NULL, 0, 1, what, ts, &was);
    for (size_t i = nf; i-- > 0 && rc == 0;) {
        jr_path(p, fs[i]);
        if (scase == 22
            && (rc = moy_journal_base(JCART, fs + i, 1, 0, NULL, 0, 1, what + i, ts, &was)) != 0) {
            break;                      // a save that names its files as it goes
        }
        if (JREC && i == 1u) {
            rc = moy_journal_sound(JCART, fs[i], v, n, &st);
        } else if ((rc = moy_fs_publish(p, v, n)) == 0) {
            rc = moy_journal_append(JCART, fs[i], v, n, -1, &st);
        }
    }
    return rc != 0 ? rc : moy_journal_done(JCART);
}

static void jr_walk(int redo);

static void jr_before(void) {
    char p[64];
    moy_jstep_t st = { .ts = 1, .at = -1 };
    if (scase == 26) {
        for (int i = 0; i < THIN_N; i++) {
            int n = snprintf(p, sizeof p, "state %d", i);
            CHECK(moy_fs_publish(FILE_A, p, (size_t)n) == 0);
            st.step = 0;
            CHECK(moy_journal_append(JCART, "main.py", p, (size_t)n, -1, &st) == 0);
        }
        return;
    }
    CHECK(moy_fs_publish(FILE_A, v1, n1) == 0);
    jr_path(p, JREC ? JR_SOUND[1] : JR_FILES[1]);
    CHECK((JREC ? moy_fs_write_bytes(p, v1, n1) : moy_fs_publish(p, v1, n1)) == 0);
    if (scase == 23 || scase == 25 || scase >= 34) {
        CHECK(jr_save(v2, n2, 2) == 0);
    }
    if (scase >= 34) {                  // undone: v2 lies ahead
        jr_walk(0);
    }
}

static size_t seen;

static void look_at(void *ctx, const char *file, const char *text, size_t n) {
    *(size_t *)ctx += strlen(file) + (n ? (uint8_t)text[n - 1u] : 0u);
}

static void jr_walk(int redo) {
    moy_buf_t f;
    int rc = moy_journal_walk(JCART, redo, NULL, 0, -1, &f);
    if (rc == 1) {
        moy_buf_free(&f);
        moy_journal_done(JCART);
    }
}

static void jr_sequence(void) {
    if (scase == 23 || scase == 25) {
        jr_walk(0);
    } else if (scase == 26) {
        moy_jstep_t st = { .ts = 9, .at = -1 };
        if (moy_fs_publish(FILE_A, v2, n2) == 0) {
            moy_journal_append(JCART, "main.py", v2, n2, -1, &st);
        }
    } else {
        jr_save(v2, n2, 2);
    }
}

// Every file of version 1 (the new one not there), or every one of version 2:
// a bit each, both where the two hold the same bytes.
static int jr_version(void) {
    const char *const *fs = JREC ? JR_SOUND : JR_FILES;
    int is = 3;
    char p[64];
    for (size_t i = 0; i < (JREC ? 2u : 3u); i++) {
        moy_buf_t b;
        jr_path(p, fs[i]);
        int rc = JREC && i == 1u ? moy_fs_read_file(p, (size_t)-1, &b) : moy_fs_read(p, NULL, &b);
        if (rc != 0) {
            is &= i == 2u ? 1 : 0;
            continue;
        }
        is &= (i != 2u && same(&b, v1, n1) ? 1 : 0) | (same(&b, v2, n2) ? 2 : 0);
        moy_buf_free(&b);
    }
    return is;
}

static int jr_snaps(void *ctx, uint32_t seq, const char *line, size_t n) {
    moy_buf_t b;
    (void)line;
    (void)n;
    CHECK(moy_journal_snap(JCART, seq, &b) == 0);
    moy_buf_free(&b);
    ++*(int *)ctx;
    return 0;
}

static void jr_verify(void) {
    moy_buf_t f;
    int n = 0;
    if (scase == 26) {                  // every line kept has its snapshot
        CHECK(moy_journal_list(JCART, NULL, jr_snaps, &n) == 0);
        CHECK(n >= THIN_N / 2 && n <= THIN_N + 1);
        CHECK(moy_journal_compact(JCART) >= 0);
        n = 0;
        CHECK(moy_journal_list(JCART, NULL, jr_snaps, &n) == 0);
        CHECK(n <= THIN_N);
        return;
    }
    int rc = moy_journal_recover(JCART, &f);
    CHECK(rc == 0 || rc == 1);
    if (rc == 1) {
        moy_buf_free(&f);
        CHECK(moy_journal_done(JCART) == 0);
        // an unfinished save is taken back to where the files stood
        CHECK(scase == 23 || scase == 25 || (jr_version() & 1));
    }
    CHECK(moy_journal_recover(JCART, &f) == 0);
    CHECK(jr_version() != 0);
    for (int pass = 0; pass < 2; pass++) {
        int can = moy_journal_can(JCART, 2, NULL, 0, -1);
        jr_walk(can & 1 ? 0 : 1);
        CHECK(can == 0 || (jr_version() & (can & 1 ? 1 : 2)));
    }
    CHECK(jr_save(v2, n2, 5) == 0);     // the next save lands, and is taken back
    CHECK(jr_version() & 2);
}

// -- a history of one file, its saves with no mark: cases 30 to 33 ----------------------
//
// main.py's states 0 to 3 are in the journal, and then two saves (30, and 31
// from state 2, undone to), an undo from state 3 (32) or a redo from state 1
// (33). Whatever a cut leaves, the undo asked for after it (moy_journal_follow)
// goes through every state behind the one the file holds, in turn, and the
// redo through those ahead: the cut costs the state being written alone.

static const char *const ONE[] = { "main.py" };

static size_t one_text(char *t, int k) {
    size_t n = k & 1 ? n2 : n1;
    t[0] = (char)('0' + k);
    memcpy(t + 1, k & 1 ? v2 : v1, n);
    return n + 1u;
}

static void one_save(int k, int first) {
    static char t[sizeof v1 + 1u];
    size_t n = one_text(t, k);
    moy_jfile_t f = { .file = ONE[0], .data = t, .n = n, .step = 1 };
    moy_jstep_t st = { .ts = k + 1, .at = -1 };
    uint32_t opened;
    int rc = moy_journal_save(JCART, &f, 1, first ? MOY_JSAVE_BASE : 0, &st, &opened);
    CHECK(rc == 0 || cut_at >= 0);
}

static int one_at(void) {
    moy_buf_t b;
    CHECK(moy_fs_read(FILE_A, NULL, &b) == 0);
    int k = b.n ? b.p[0] - '0' : -1;
    size_t n = k & 1 ? n2 : n1;
    CHECK(k >= 0 && b.n == n + 1u && memcmp(b.p + 1, k & 1 ? v2 : v1, n) == 0);
    moy_buf_free(&b);
    return k;
}

static int one_walk(int redo) {
    moy_buf_t f;
    int rc = moy_journal_walk(JCART, redo, ONE, 1, -1, &f);
    CHECK(rc == 0 || rc == 1 || cut_at >= 0);
    if (rc == 1) {
        moy_buf_free(&f);
    }
    return rc == 1;
}

static void one_before(void) {
    static char t[sizeof v1 + 1u];
    CHECK(moy_fs_publish(FILE_A, t, one_text(t, 0)) == 0);
    for (int k = 1; k < 4; k++) {
        one_save(k, k == 1);
    }
    for (int k = scase == 31 ? 1 : scase == 33 ? 2 : 0; k > 0; k--) {
        CHECK(one_walk(0));
    }
}

static void one_sequence(void) {
    if (scase >= 32) {
        one_walk(scase == 33);
    } else {
        one_save(4, 1);
        one_save(5, 0);
    }
}

static void one_verify(void) {
    moy_buf_t f;
    if (n1 == n2) {                             // another file saved before this one is read
        CHECK(moy_fs_publish(JCART "/config.json", "{}", 2) == 0);
    }
    CHECK(moy_journal_recover(JCART, &f) == 0);
    CHECK(moy_journal_follow(JCART, ONE, 1, 9) == 0);
    uint32_t gen = moy_journal_gen();
    CHECK(moy_journal_follow(JCART, NULL, 0, 9) == 0 && moy_journal_gen() == gen);
    int k = one_at(), top = k, n = 0;
    if (scase == 32 && k == 2 && !(moy_journal_can(JCART, 1, ONE, 1, -1))) {
        CHECK(one_walk(0) && one_at() == 3);    // the undo cut is one more state
        top = 3;
    } else {
        while (one_walk(1)) {                   // to the newest state...
            CHECK(one_at() == ++top);
        }
    }
    CHECK(top >= (scase == 31 && k > 3 ? 4 : 3) && k >= (scase == 31 ? 2 : scase == 33 ? 1 : 2));
    top = one_at();
    while (one_walk(0)) {                       // ...and back through each to the first
        int was = scase == 31 && top == 4 ? 2 : top - 1;
        CHECK(one_at() == was);
        top = was;
        n++;
    }
    CHECK(top == 0 && n >= 2);
    one_save(7, 1);                             // the next save lands, and is taken back
    CHECK(one_at() == 7 && one_walk(0) && one_at() == 0);
}

// -- a cart's written file: case 28 ---------------------------------------------------

#define SAVE "saves/card.sav"

static void save_write(const char *v, size_t n) {
    moy_files_t *f = moy_files_open(JCART);
    CHECK(f != NULL);
    int32_t got = moy_files_write(f, (const uint8_t *)SAVE, strlen(SAVE), (const uint8_t *)v,
                                  (uint32_t)n);
    // With no note an exFAT card may refuse to put a file over another.
    CHECK(cut_at >= 0 || fail_at >= 0 || got == 0 || (medium == 2 && !(notes && cut_notes)));
    moy_files_close(f);
}

// Whole, of either version, in the file the cart's next start reads.
static void save_verify(void) {
    static uint8_t got[4096];
    moy_files_t *f = moy_files_open(JCART);
    CHECK(f != NULL);
    int32_t n = moy_files_read_written(f, (const uint8_t *)SAVE, strlen(SAVE), 0, got, sizeof got);
    CHECK((n == (int32_t)n1 && memcmp(got, v1, n1) == 0)
          || (n == (int32_t)n2 && memcmp(got, v2, n2) == 0));
    moy_files_close(f);
}

// -- the FAT volume's soundness ---------------------------------------------------------

#define HEADS 256
static DWORD heads[HEADS];
static int nheads;

static void head(DWORD c) {
    for (int i = 0; i < nheads; i++) {
        CHECK(heads[i] != c);           // two names of one chain
    }
    CHECK(nheads < HEADS);
    heads[nheads++] = c;
}

// Every file under `dir` reads to its size, and no chain has two names.
static void sound_dir(const char *dir) {
    FF_DIR d;
    FILINFO i;
    CHECK(f_opendir(&fatfs, &d, dir) == FR_OK);
    while (f_readdir(&d, &i) == FR_OK && i.fname[0] != 0) {
        char p[256];
        CHECK(snprintf(p, sizeof p, "%s/%s", dir, i.fname) < (int)sizeof p);
        if (i.fattrib & AM_DIR) {
            FF_DIR sub;
            CHECK(f_opendir(&fatfs, &sub, p) == FR_OK);
            head(sub.obj.sclust);
            f_closedir(&sub);
            sound_dir(p);
            continue;
        }
        static uint8_t got[SECTOR];
        FIL f;
        UINT n = 0;
        FSIZE_t all = 0;
        CHECK(f_open(&fatfs, &f, p, FA_READ) == FR_OK);
        if (f.obj.sclust != 0) {
            head(f.obj.sclust);
        }
        do {
            CHECK(f_read(&f, got, sizeof got, &n) == FR_OK);
            all += n;
        } while (n != 0);
        CHECK(all == i.fsize);
        f_close(&f);
    }
    f_closedir(&d);
}

static void sound(void) {
    if (CARD && SETTLES) {
        nheads = 0;
        sound_dir("");
    }
}

// The empty files before a folder's others: where two names of one file sit in
// two sectors of the folder moves with them.
static unsigned pad;

static void padded(const char *dir) {
    for (unsigned i = 0; i < pad; i++) {
        char p[64];
        snprintf(p, sizeof p, "%s/p%u", dir, i);
        CHECK(moy_fs_write(p, "", 0) == 0);
    }
}

// -- a folder moved into another: case 29 ------------------------------------------------

static void move_before(void) {
    CHECK(moy_fs_mkdir("/from") == 0 && moy_fs_mkdir("/to") == 0);
    CHECK(moy_fs_write("/from/mark", "/from", 5) == 0 && moy_fs_write("/to/mark", "/to", 3) == 0);
    padded("/from");
    padded("/to");
    CHECK(moy_fs_mkdir("/from/d") == 0 && moy_fs_write("/from/d/f", v1, n1) == 0);
}

// In the one or the other, its file whole; in one alone, and that one what its
// `..` names, where the card has its note.
static void move_verify(void) {
    static const char *const in[] = { "/from", "/to" };
    int at = 0;
    for (int i = 0; i < 2; i++) {
        char p[32];
        moy_buf_t b;
        snprintf(p, sizeof p, "%s/d/f", in[i]);
        if (moy_fs_read_file(p, (size_t)-1, &b) != 0) {
            continue;
        }
        at++;
        CHECK(same(&b, v1, n1));
        moy_buf_free(&b);
        if (CARD && medium != 2 && SETTLES) {
            snprintf(p, sizeof p, "%s/d/../mark", in[i]);
            CHECK(moy_fs_read_file(p, (size_t)-1, &b) == 0);
            CHECK(strcmp(b.p, in[i]) == 0);
            moy_buf_free(&b);
        }
    }
    CHECK(at == 1 || (at == 2 && !SETTLES));
}

// -- one history of two files: cases 40 to 42 -------------------------------------------
//
// Each step moves main.py or the map, and the undo is of both (Junior's).
// Two steps of main.py, two of the map and one of main.py, the last two undone
// to; then an edit of main.py (40), or the saver writing that undo and then the
// edit (41); or a history at its budget, where a save joins older steps (42).
// Whatever a cut leaves, an undo and a redo pass only states there were, the
// undo down to the first (the oldest kept) and the redo back to the one the
// cart opened on.

static const char *const MIX[] = { "main.py", "map.moymap" };
#define MIX_MOST 80
#define MIX_EDIT 77
static struct { int a, m; } mix_was[MIX_MOST];
static int mix_n;

static size_t mix_text(char *t, int k) {
    size_t n = k & 1 ? n2 : n1;
    n = scase == 42 && n > 300u ? 300u : n;     // 64 of them on a flash of 128 KiB
    snprintf(t, 4, "%03d", k);
    memcpy(t + 3, k & 1 ? v2 : v1, n);
    return n + 3u;
}

static int mix_at(const char *file) {
    static char t[sizeof v1 + 4u];
    char p[64];
    moy_buf_t b;
    jr_path(p, file);
    CHECK(moy_fs_read_file(p, (size_t)-1, &b) == 0);
    CHECK(b.n >= 3u);
    int k = (b.p[0] - '0') * 100 + (b.p[1] - '0') * 10 + b.p[2] - '0';
    CHECK(k >= 0 && k <= MIX_MOST && b.n == mix_text(t, k) && memcmp(b.p, t, b.n) == 0);
    moy_buf_free(&b);
    return k;
}

static void mix_note(int a, int m) {
    CHECK(mix_n < MIX_MOST);
    mix_was[mix_n].a = a;
    mix_was[mix_n++].m = m;
}

static void mix_save(int f, int k) {
    static char t[sizeof v1 + 4u];
    size_t n = mix_text(t, k);
    moy_jfile_t w = { .file = MIX[f], .data = t, .n = n, .step = 1 };
    moy_jstep_t st = { .ts = k + 1, .at = -1, .set = MIX, .nset = 2 };
    uint32_t opened;
    int rc = moy_journal_save(JCART, &w, 1, MOY_JSAVE_BASE, &st, &opened);
    CHECK(rc == 0 || cut_at >= 0);
}

static int mix_walk(int how) {
    moy_buf_t f;
    int rc = moy_journal_walk(JCART, how, MIX, 2, -1, &f);
    CHECK(rc == 0 || rc == 1 || cut_at >= 0);
    if (rc == 1) {
        moy_buf_free(&f);
        moy_journal_done(JCART);
    }
    return rc == 1;
}

static int64_t mix_to;          // the step one undo more would go to

static void mix_before(void) {
    static char t[sizeof v1 + 4u];
    char p[64];
    int at[2] = { 0, 0 };
    mix_n = 0;
    for (int i = 0; i < 2; i++) {
        jr_path(p, MIX[i]);
        CHECK(moy_fs_publish(p, t, mix_text(t, 0)) == 0);
    }
    mix_note(0, 0);
    for (int k = 1; k <= (scase == 42 ? MOY_JOURNAL_MAX_ENTRIES - 2 : 5); k++) {
        int f = scase == 42 ? k >> 1 & 1 : k == 3 || k == 4;
        mix_save(f, k);
        at[f] = k;
        mix_note(at[0], at[1]);
    }
    if (scase != 42) {
        for (int i = 0; i < 2; i++) {
            CHECK(mix_walk(MOY_JOURNAL_UNDO));
        }
        moy_buf_t b;
        size_t n = 0;
        CHECK(moy_journal_look(JCART, 0, MIX, 2, -1, look_at, &n, &b) == 1);
        const char *at_ = strstr(b.p, "\"at\": ");
        CHECK(at_ != NULL);
        mix_to = atoi(at_ + 6);
        moy_buf_free(&b);
    }
    unmount_cold();
    mount();
}

static void mix_sequence(void) {
    if (scase == 41) {                  // one undo more, by the saver, and the edit behind it
        moy_jstep_t st = { .ts = 50, .at = mix_to, .set = MIX, .nset = 2 };
        uint32_t opened;
        int rc = moy_journal_save(JCART, NULL, 0, MOY_JSAVE_GO, &st, &opened);
        CHECK(rc == 0 || cut_at >= 0);
    }
    mix_save(0, MIX_EDIT);
}

static int mix_known(int a, int m) {
    for (int i = 0; i < mix_n; i++) {
        if (mix_was[i].a == a && mix_was[i].m == m) {
            return 1;
        }
    }
    return 0;
}

static void mix_verify(void) {
    moy_buf_t f;
    int was = mix_n, edit = MIX_EDIT;
    mix_note(edit, scase == 42 ? mix_was[was - 1].m : scase == 41 ? 0 : 3);
    int rc = moy_journal_recover(JCART, &f);
    CHECK(rc == 0 || rc == 1);
    if (rc == 1) {
        moy_buf_free(&f);
        CHECK(moy_journal_done(JCART) == 0);
    }
    CHECK(moy_journal_follow(JCART, NULL, 0, 70) == 0);
    int a = mix_at(MIX[0]), m = mix_at(MIX[1]), n = 0;
    CHECK(mix_known(a, m));
    while (mix_walk(MOY_JOURNAL_UNDO)) {
        CHECK(mix_known(mix_at(MIX[0]), mix_at(MIX[1])) && ++n < MIX_MOST);
    }
    CHECK(scase == 42 || (mix_at(MIX[0]) == 0 && mix_at(MIX[1]) == 0));
    for (; n > 0; n--) {
        CHECK(mix_walk(MOY_JOURNAL_REDO));
        CHECK(mix_known(mix_at(MIX[0]), mix_at(MIX[1])));
    }
    CHECK(mix_at(MIX[0]) == a && mix_at(MIX[1]) == m);      // where it opened
    mix_n = was;
}

// -- two saves of two files: cases 36 to 39 -------------------------------------------
//
// One marker, two files: whatever a cut, a second cut in the start after it or
// a refused write leaves, the next start makes both whole before anything else
// under the root is read or saved, for a reader that reads the file alone (the
// cart loader's), and it writes nothing where both are whole.

// v2 in pieces of 512 bytes, another file saved between two of the live file's.
typedef struct {
    moy_fs_src_t s;
    size_t at;
    int pass;
} between_t;

static size_t between_next(moy_fs_src_t *src, const char **p) {
    between_t *b = (between_t *)src;
    size_t left = n2 - b->at;
    left = left < 512u ? left : 512u;
    if (b->pass == 3 && b->at == 512u) {
        moy_fs_publish(FILE_C, v2, n2);
    }
    *p = v2 + b->at;
    b->at += left;
    return left;
}

static void between_rewind(moy_fs_src_t *src) {
    between_t *b = (between_t *)src;
    b->at = 0;
    b->pass++;
}

static void two_before(void) {
    if (scase != 39) {
        CHECK(moy_fs_publish(FILE_C, v1, n1) == 0);
    }
    CHECK(moy_fs_publish(FILE_D, "{}", 2) == 0);
}

static void two_sequence(void) {
    if (scase == 38) {
        between_t b = { { between_next, between_rewind }, 0, 0 };
        moy_fs_publish_from(FILE_A, &b.s);
    } else if (scase == 39) {
        moy_fs_publish(FILE_C, v2, n2);
        moy_fs_publish(FILE_A, v2, n2);
    } else {
        moy_fs_publish(FILE_A, v2, n2);
        moy_fs_publish(FILE_C, v2, n2);
    }
}

// 1 whole, 0 torn, -1 not there.
static int plain(const char *path) {
    moy_buf_t b;
    int rc = moy_fs_read_file(path, (size_t)-1, &b);
    if (rc != 0) {
        CHECK(rc == MOY_ENOENT);
        return -1;
    }
    int is = same(&b, v1, n1) || same(&b, v2, n2);
    moy_buf_free(&b);
    return is;
}

// What a start does before it reads a cart.
static void two_start(void) {
    moy_fs_root(ROOT);
    if (scase == 37) {                  // another file read, and one saved
        moy_buf_t b;
        if (moy_fs_read(FILE_D, NULL, &b) == 0) {
            moy_buf_free(&b);
        }
        moy_fs_publish(FILE_D, "{}", 2);
    }
}

static void two_verify(void) {
    moy_buf_t b;
    CHECK(moy_fs_read_file(FILE_D, (size_t)-1, &b) == 0);
    int is = b.n == 2u && plain(FILE_A) == 1 && plain(FILE_C) == 1;
    moy_buf_free(&b);
    long was = writes;
    moy_fs_root(ROOT);
    CHECK(!is || writes == was);
    two_start();
    CHECK(plain(FILE_A) == 1);
    CHECK(plain(FILE_C) == 1 || (scase == 39 && plain(FILE_C) == -1));
    CHECK(moy_fs_publish(FILE_D, "{}", 2) == 0);
    CHECK(moy_fs_publish(FILE_C, v2, n2) == 0);
    CHECK(plain(FILE_A) == 1 && plain(FILE_C) == 1);
}

static void before(int with_v1) {
    format();
    mount();
    moy_fs_root(ROOT);
    CHECK(moy_fs_mkdir(ROOT) == 0);
    CHECK(moy_fs_mkdir("/carts/a.moy") == 0);
    if (AGAIN(scase)) {
        CHECK(moy_fs_mkdir("/apps") == 0 && moy_fs_mkdir("/apps/a") == 0);
        padded(ROOT);
        padded("/carts/a.moy");
        padded("/apps/a");
    }
    CHECK(moy_fs_mkdir("/carts/a.moy/.journal") == 0);
    if (with_v1) {
        CHECK(moy_fs_publish(FILE_A, v1, n1) == 0);
        CHECK(moy_fs_write_bytes(FILE_B, v1, n1) == 0);
    }
    if (scase == 9 || scase == 10) {        // a cart with v1 committed (and v2)
        moy_jstep_t st = { .ts = 1, .at = -1 };
        CHECK(moy_fs_publish(FILE_A, v1, n1) == 0);
        CHECK(moy_journal_append("/carts/a.moy", "main.py", v1, n1, -1, &st) == 0);
        if (scase == 10) {
            CHECK(moy_fs_publish(FILE_A, v2, n2) == 0);
            st.step = 0;
            CHECK(moy_journal_append("/carts/a.moy", "main.py", v2, n2, 1, &st) == 0);
        }
    }
    if (scase == 11) {                      // a staged copy of the cart, v2
        CHECK(moy_fs_mkdir("/carts/stage") == 0);
        CHECK(moy_fs_write("/carts/stage/main.py", v2, n2) == 0);
        CHECK(moy_fs_write(FILE_A, v1, n1) == 0);
    }
    if (scase == 8) {                       // a seeded cart a kid has played
        CHECK(seed_once(v1, n1, 1) == 1);
        CHECK(moy_fs_write(SEED_DIR "/pmem.bin", "[7]", 3) == 0);
        CHECK(moy_fs_write(SEED_DIR "/config.json", "{\"kid\": 1}", 10) == 0);
    }
    if (UF_CASE(scase)) {
        uf_before();
    }
    if (PM_CASE(scase)) {
        pm_before();
    }
    if (JR_CASE(scase)) {
        jr_before();
    }
    if (ONE_CASE(scase)) {
        one_before();
    }
    if (TWO_CASE(scase)) {
        two_before();
    }
    if (MIX_CASE(scase)) {
        mix_before();
    }
    if (scase == SAVE_CASE) {
        save_write(v1, n1);
    }
    if (scase == MOVE_CASE) {
        move_before();
    }
    unmount_cold();
}

// One sequence, run on the mounted medium. The cases:
//   0  publish v2 over v1 under a root           3  publish v2 where nothing was
//   1  publish v2 over v1 with no root           4  publish v2, then claim it
//   2  write_bytes v2 over v1                    5  publish v2 twice in a row
//   6  publish v2, then claim it into its own folder
//   7  seed the cart (v2) where there is none
//   8  seed v2 over the seeded v1, a kid's saves and config in it
//   9  a commit, published and journaled       10  undo over a journal
//   11 adopt a staged cart
//   12 a user file saved over (moy_ufiles.h)   13 a segment appended to its sidecar
//   14 the user file renamed                   15 the user file to the trash
//   16 pmem records written over one           17 pmem records where there was none
//   22 a save of three files, journaled as one step (jr_sequence)
//   23 undo over it   24 a save with a recording   25 undo over that   26 a thinning
//   28 a compiled cart's save over its last  29 a folder moved into another
//   30 two saves of one file, journaled   31 the two after an undo   32 an undo   33 a redo
//   34 the save of three files after an undo   35 that by the store's saver, file by file
//   36 two files saved   37 a third read and saved after the cut   38 the second in the
//   middle of the first's write   39 the first a new file
//   40 a history of two files, an edit after two undos   41 the saver's undo, then the
//   edit   42 the save that joins older steps
static void sequence(void) {
    if (scase != 1) {
        moy_fs_root(ROOT);
    }
    if (PM_CASE(scase)) {
        pm_sequence();
        return;
    }
    if (JR_CASE(scase)) {
        jr_sequence();
        return;
    }
    if (ONE_CASE(scase)) {
        one_sequence();
        return;
    }
    if (TWO_CASE(scase)) {
        two_sequence();
        return;
    }
    if (MIX_CASE(scase)) {
        mix_sequence();
        return;
    }
    if (scase == SAVE_CASE) {
        save_write(v2, n2);
        return;
    }
    if (scase == MOVE_CASE) {
        moy_fs_rename("/from/d", "/to/d");
        return;
    }
    if (UF_CASE(scase)) {
        moy_fs_root("/sd");
        uf_sequence();
        return;
    }
    switch (scase) {
        case 7: case 8:
            seed_once(v2, n2, 2);
            break;
        case 9: {                           // a commit: published, then journaled
            moy_jstep_t st = { .ts = 3, .at = -1 };
            if (moy_fs_publish(FILE_A, v2, n2) == 0) {
                moy_journal_append("/carts/a.moy", "main.py", v2, n2, 0, &st);
            }
            break;
        }
        case 11:
            moy_adopt("/carts/stage", "/carts/a.moy");
            break;
        case 10: {
            moy_buf_t f;
            if (moy_journal_walk("/carts/a.moy", MOY_JOURNAL_UNDO, NULL, 0, -1, &f) == 1) {
                moy_buf_free(&f);
            }
            break;
        }
        case 0: case 1: case 3:
            moy_fs_publish(FILE_A, v2, n2);
            break;
        case 2:
            moy_fs_write_bytes(FILE_B, v2, n2);
            break;
        case 4: case 6: {
            uint32_t chars, crc;
            if (moy_fs_publish(FILE_A, v2, n2) == 0) {
                moy_fs_stamp(v2, n2, &chars, &crc);
                moy_fs_claim(FILE_A, scase == 4 ? DEST : DEST_HERE, chars, crc);
            }
            break;
        }
        default:
            moy_fs_publish(FILE_A, v2, n2);
            moy_fs_publish(FILE_A, v2, n2);
            break;
    }
}

// The empty files are all there still.
static void pads_verify(const char *dir) {
    for (unsigned i = 0; i < pad; i++) {
        char p[64];
        moy_buf_t b;
        snprintf(p, sizeof p, "%s/p%u", dir, i);
        CHECK(moy_fs_read_file(p, (size_t)-1, &b) == 0);
        moy_buf_free(&b);
    }
}

// After the power came back: every file reads as before or as written.
static void verify(int had_v1) {
    mount();
    sound();
    if (scase != 1 && !TWO_CASE(scase)) {
        moy_fs_root(ROOT);
    }
    moy_buf_t b;
    if (scase == SAVE_CASE) {
        save_verify();
    } else if (TWO_CASE(scase)) {
        two_verify();
    } else if (MIX_CASE(scase)) {
        mix_verify();
    } else if (PM_CASE(scase)) {
        pm_verify();
    } else if (JR_CASE(scase)) {
        jr_verify();
    } else if (ONE_CASE(scase)) {
        one_verify();
    } else if (UF_CASE(scase)) {
        uf_verify();
    } else if (scase == 11) {
        // The cart is the old one or the new one whole, or the old one aside
        // where cart_index.recover puts it back.
        if (moy_fs_read_file(FILE_A, (size_t)-1, &b) == 0) {
            CHECK(same(&b, v1, n1) || same(&b, v2, n2));
            moy_buf_free(&b);
        } else {
            CHECK(moy_fs_read_file("/carts/stage.old/main.py", (size_t)-1, &b) == 0);
            CHECK(same(&b, v1, n1));
            moy_buf_free(&b);
        }
    } else if (scase == 9 || scase == 10) {
        // The journal reads whatever the cut left, a walk restores whole
        // snapshots or refuses, and the next commit lands.
        moy_buf_t f;
        int pass;
        CHECK(moy_fs_read(FILE_A, NULL, &b) == 0);
        CHECK(same(&b, v1, n1) || same(&b, v2, n2));
        moy_buf_free(&b);
        for (pass = 0; pass < 2; pass++) {
            for (int r = 0; r < 2; r++) {
                if (moy_journal_look("/carts/a.moy", r, NULL, 0, -1, look_at, &seen, &f) == 1) {
                    moy_buf_free(&f);
                }
            }
            int rc = moy_journal_walk("/carts/a.moy", MOY_JOURNAL_UNDO, NULL, 0, -1, &f);
            CHECK(rc == 0 || rc == 1);
            if (rc == 1) {
                moy_buf_free(&f);
            }
            CHECK(moy_fs_read(FILE_A, NULL, &b) == 0);
            CHECK(same(&b, v1, n1) || same(&b, v2, n2));
            moy_buf_free(&b);
            rc = moy_journal_walk("/carts/a.moy", MOY_JOURNAL_REDO, NULL, 0, -1, &f);
            CHECK(rc == 0 || rc == 1);
            if (rc == 1) {
                moy_buf_free(&f);
            }
            CHECK(moy_fs_read(FILE_A, NULL, &b) == 0);
            CHECK(same(&b, v1, n1) || same(&b, v2, n2));
            moy_buf_free(&b);
        }
        moy_jstep_t st = { .ts = 4, .at = -1 };
        CHECK(moy_fs_publish(FILE_A, v1, n1) == 0);
        CHECK(moy_journal_append("/carts/a.moy", "main.py", v1, n1, -1, &st) == 0);
        CHECK(moy_journal_compact("/carts/a.moy") >= 0);
        moy_buf_t snap;
        if (st.seq != 0 && moy_journal_snap("/carts/a.moy", st.seq, &snap) == 0) {
            CHECK(same(&snap, v1, n1));
            moy_buf_free(&snap);
        }
    } else if (scase == 7 || scase == 8) {
        // The next boot seeds again: whatever the cut left, the cart is whole.
        int rc = seed_once(v2, n2, 2);
        CHECK(rc == 0 || rc == 1);
        CHECK(moy_fs_read_file(SEED_DIR "/main.py", (size_t)-1, &b) == 0);
        CHECK(same(&b, v2, n2));
        moy_buf_free(&b);
        CHECK(moy_fs_read_file(SEED_DIR "/manifest.json", (size_t)-1, &b) == 0);
        CHECK(strstr(b.p, "\"version\": 2") != NULL);
        moy_buf_free(&b);
        CHECK(moy_fs_read_file(SEED_DIR "/config.json", (size_t)-1, &b) == 0);
        CHECK(strcmp(b.p, "{\"speed\": 3}") == 0
              || (scase == 8 && strcmp(b.p, "{\"kid\": 1}") == 0));
        moy_buf_free(&b);
        CHECK(moy_fs_read_file(SEED_DIR "/scenes/a.moyscene", (size_t)-1, &b) == 0);
        CHECK(strcmp(b.p, "[1]") == 0);
        moy_buf_free(&b);
    } else if (scase == 2) {
        CHECK(moy_fs_read_file(FILE_B, (size_t)-1, &b) == 0);
        CHECK(same(&b, v1, n1) || same(&b, v2, n2));
        moy_buf_free(&b);
    } else if (scase == MOVE_CASE) {
        move_verify();
    } else {
        for (int pass = 0; pass < 2; pass++) {      // the second read: healed
            int rc = moy_fs_read(FILE_A, NULL, &b);
            if (rc == 0) {
                CHECK(same(&b, v2, n2) || (had_v1 && same(&b, v1, n1)));
                moy_buf_free(&b);
            } else {
                CHECK(!had_v1);
            }
        }
        if ((scase == 4 || scase == 6)
            && moy_fs_read_stamped(scase == 4 ? DEST : DEST_HERE, &b) == 0) {
            CHECK(same(&b, v2, n2));
            moy_buf_free(&b);
        }
    }
    if (CARD && scase == MOVE_CASE) {
        pads_verify("/from");
        pads_verify("/to");
    } else if (CARD && AGAIN(scase)) {
        pads_verify("/carts/a.moy");
        pads_verify("/apps/a");
    }
    scan_all(ROOT);
    unmount_cold();
}

static disk_t image_before, image_cut;
static uint8_t flash_before[sizeof flash], plog_before[sizeof plog];

static void save_image(void) {
    if (CARD) {
        disk_copy(&image_before, &disk);
    } else {
        memcpy(flash_before, flash, sizeof flash);
    }
    memcpy(plog_before, plog, sizeof plog);
}

static void load_image(void) {
    if (CARD) {
        disk_copy(&disk, &image_before);
    } else {
        memcpy(flash, flash_before, sizeof flash);
    }
    memcpy(plog, plog_before, sizeof plog);
}

// The power goes a second time, at each write of the start that puts the first
// cut right.
static void cut_twice(int had_v1) {
    disk_copy(&image_cut, &disk);
    writes = 0;
    verify(had_v1);
    long total = writes;
    for (long j = 0; j < total; j++) {
        disk_copy(&disk, &image_cut);
        writes = 0;
        cut_at = j;
        mount();
        if (scase == SAVE_CASE) {
            moy_files_close(moy_files_open(JCART));
        }
        if (TWO_CASE(scase)) {
            two_start();
        }
        cut_at = -1;
        unmount_cold();
        verify(had_v1);
    }
}

// The card refuses one write, each of the sequence's in turn, and goes on: the
// console tidies up after it, writes again in the same visit where `more`, and
// starts again.
static long every_refusal(int had_v1, long total) {
    said_no = 1;
    for (int more = 0; more < 2; more++) {
        for (long k = 0; k < total; k++) {
            load_image();
            mount();
            writes = 0;
            fail_at = last_cut = k;
            sequence();
            if (more) {
                sequence();
            }
            fail_at = -1;
            CHECK(!CARD || fatfs.movesect != 0 || !notes);     // one refused, and the next is noted
            unmount_cold();
            verify(had_v1);
        }
    }
    said_no = 0;
    return 2 * total;
}

// What the note says is not what the folder holds: 1, the old entry's block
// begins at the folder's first entry, other files' among them; 2, the old
// entry is the new one.
static uint32_t note_sum(const uint8_t *b, size_t n) {
    uint32_t h = 0x811c9dc5u;
    for (size_t i = 0; i < n; i++) {
        h = (h ^ b[i]) * 16777619u;
    }
    return h;
}

static void lie(void) {
    uint8_t *b = disk_at(note);
    if (memcmp(b + 8, b + 32, 24) == 0) {
        return;                         // no rename noted yet
    }
    uint32_t top;
    memcpy(&top, b + 8 + 16, 4);
    if (medium == 2 && top % SECTOR == SECTOR - 32u) {
        return;                         // the one entry that needs its note whole
    }
    if (lies == 1) {
        memset(b + 32 + 16, 0, 4);
    } else {
        memcpy(b + 32, b + 8, 24);
        b[32 + 8] ^= 1u;                // the same place, said another way
    }
    uint32_t sum = note_sum(b, 56);
    memcpy(b + 56, &sum, 4);
    sum = note_sum(b, 64);
    memcpy(b + 64, &sum, 4);
}

// Every cut of one sequence: the number of cuts made.
static long every_cut(void) {
    int had_v1 = scase != 3 && scase != 7;
    old_card = !notes;
    before(had_v1);
    save_image();
    mount();                    // uncut, to count its writes
    writes = 0;
    cut_at = -1;
    sequence();
    long total = writes;
    last_cut = -1;
    unmount_cold();
    verify(had_v1);
    for (long k = 0; k <= total; k++) {
        load_image();
        old_card = !cut_notes;
        mount();
        writes = 0;
        cut_at = last_cut = k;
        sequence();
        cut_at = -1;
        unmount_cold();
        old_card = !notes;
        if (lies != 0) {
            lie();
        }
        if (CARD && (NAMES(scase) || TWO_CASE(scase))) {
            cut_twice(had_v1);
        } else {
            verify(had_v1);
        }
        if (AGAIN(scase)) {         // the next run writes again, uncut
            mount();
            sequence();
            unmount_cold();
            verify(had_v1);
        }
    }
    return total + 1 + (CARD && (NAMES(scase) || TWO_CASE(scase)) ? every_refusal(had_v1, total) : 0);
}

// A card with a pair of names and no room, then one that takes no write: each
// mounts and reads, and the first gets its note once it has room.
static void refused(void) {
    medium = 0;
    scase = SAVE_CASE;
    n1 = 700;
    n2 = 1900;
    fill(v1, n1, 7u, 1);
    fill(v2, n2, 99u, 1);
    old_card = 1;
    before(1);
    mount();
    static uint8_t some[SECTOR];
    FIL f;
    UINT n = 1;
    CHECK(f_open(&fatfs, &f, "/fill", FA_WRITE | FA_CREATE_ALWAYS) == FR_OK);
    while (n != 0) {
        CHECK(f_write(&f, some, sizeof some, &n) == FR_OK);
    }
    CHECK(f_close(&f) == FR_OK);
    unmount_cold();
    old_card = 0;
    for (int pass = 0; pass < 3; pass++) {      // full, read only, and with room again
        refuses = pass == 1;
        memset(&fatfs, 0, sizeof fatfs);
        moy_cache_drop_all(&cache);
        cache.every = 0;
        CHECK(f_mount(&fatfs) == FR_OK);
        moy_vol_fat_moves(&fatfs);
        CHECK((fatfs.movesect != 0) == (pass == 2));
        mounted = 1;
        save_verify();
        sound();
        if (pass == 1) {
            refuses = 0;
            CHECK(f_unlink(&fatfs, "/fill") == FR_OK);
        }
        unmount_cold();
    }
}

// The first mount of a card with no note, cut at each of its writes, twice
// over; the note's file taken away while the card is mounted; and its sector
// not read once. Each time the renames have their note again.
static long first_notes(void) {
    long cuts = 0;
    scase = 2;
    n1 = 700;
    n2 = 1900;
    fill(v1, n1, 7u, 1);
    fill(v2, n2, 99u, 1);
    for (medium = 0; medium < 4; medium += medium == 0 ? 2 : 1) {
        old_card = 1;
        before(1);
        old_card = 0;
        save_image();
        writes = 0;
        mount();
        long total = writes;
        CHECK(total > 0);
        unmount_cold();
        for (long k = 0; k <= total; k++, cuts++) {
            load_image();
            writes = 0;
            cut_at = last_cut = k;
            mount();
            cut_at = -1;
            unmount_cold();
            cut_twice(1);
        }
        last_cut = -1;

        load_image();
        mount();
        CHECK(f_unlink(&fatfs, "/moybyte/.move") == FR_OK);
        for (int i = 0; i < 9; i++) {           // another file has its sector
            char p[16];
            snprintf(p, sizeof p, "/q%d", i);
            CHECK(moy_fs_write(p, v1, n1) == 0);
        }
        memcpy(disk_at(note), v1, 16);
        moy_cache_drop_all(&cache);
        sequence();
        CHECK(fatfs.movesect != 0 && !fatfs.movelost);
        unmount_cold();
        verify(1);

        load_image();
        mount();
        unread = note;
        moy_cache_drop_all(&cache);
        sequence();
        unread = 0;
        CHECK(fatfs.movesect == note && !fatfs.movelost);
        unmount_cold();
        verify(1);
    }
    return cuts;
}

// -- a program's own files, by FatFs alone -----------------------------------------------

#define MOVE_OVER_FILE(src, dst) f_move(&fatfs, src, dst, 1)   // MicroPython's os.rename

static FRESULT put_file(const char *path, const char *v, size_t n) {
    FIL f;
    UINT got = 0;
    FRESULT r = f_open(&fatfs, &f, path, FA_WRITE | FA_CREATE_ALWAYS);
    if (r == FR_OK) {
        r = f_write(&f, v, (UINT)n, &got);
        FRESULT shut = f_close(&f);
        r = r != FR_OK ? r : got != n ? FR_DENIED : shut;
    }
    return r;
}

static int is_file(const char *path, const char *v, size_t n) {
    static uint8_t got[4096];
    FIL f;
    UINT k = 0;
    if (f_open(&fatfs, &f, path, FA_READ) != FR_OK) {
        return 0;
    }
    CHECK(f_read(&f, got, sizeof got, &k) == FR_OK && k == f.obj.objsize);
    f_close(&f);
    return k == n && memcmp(got, v, n) == 0;
}

static void own_folder(void) {
    format();
    mount();
    CHECK(f_mkdir(&fatfs, "/a") == FR_OK);
    for (unsigned i = 0; i < pad; i++) {
        char p[16];
        snprintf(p, sizeof p, "/a/p%u", i);
        CHECK(put_file(p, "", 0) == FR_OK);
    }
    CHECK(put_file("/a/x", v1, n1) == FR_OK && put_file("/a/keep", v1, n1) == FR_OK);
}

// The card refuses the writes of a rename over a file, `fail_for` of them from
// each: the program is told or the file is there, takes its own away as told,
// writes another and tries again.
static long rename_refused(void) {
    static const long runs[] = { 1, 2, 3, 7, 1000000 };
    static char v3[300];
    long cuts = 0;
    fill(v3, sizeof v3, 5u, 1);
    for (size_t m = 0; m < sizeof runs / sizeof runs[0]; m++) {
        own_folder();
        CHECK(put_file("/a/x.new", v2, n2) == FR_OK);
        unmount_cold();
        save_image();
        for (long k = 0, more = 1; more; k++, cuts++) {
            load_image();
            mount();
            writes = 0;
            last_cut = k;
            fail_at = k;
            fail_for = runs[m];
            FRESULT r = MOVE_OVER_FILE("/a/x.new", "/a/x");
            more = writes > k;
            fail_at = -1;
            if (k & 1) {
                CHECK(is_file("/a/x", v2, n2) || (r != FR_OK && is_file("/a/x", v1, n1)));
            }
            CHECK(r != FR_OK || is_file("/a/x", v2, n2));
            if (r != FR_OK) {
                f_unlink(&fatfs, "/a/x.new");
            }
            CHECK(is_file("/a/x", v2, n2) || (r != FR_OK && is_file("/a/x", v1, n1)));
            CHECK(put_file("/a/x.new", v3, sizeof v3) == FR_OK);
            CHECK(MOVE_OVER_FILE("/a/x.new", "/a/x") == FR_OK);
            unmount_cold();
            mount();
            CHECK(is_file("/a/x", v3, sizeof v3) && is_file("/a/keep", v1, n1));
            sound();
            unmount_cold();
        }
        fail_for = 1;
    }
    last_cut = -1;
    return cuts;
}

// Two names an older version left, and a program that writes the one anew,
// longer or shorter, and puts it over the other.
static long leftover_pair(void) {
    long pairs = 0;
    old_card = 1;
    own_folder();
    CHECK(f_rename(&fatfs, "/a/x", "/a/x.new") == FR_OK);
    unmount_cold();
    save_image();
    for (long k = 0, more = 1; more; k++) {
        old_card = 1;
        load_image();
        mount();
        writes = 0;
        cut_at = last_cut = k;
        CHECK(f_rename(&fatfs, "/a/x.new", "/a/x") == FR_OK);
        more = writes > k;
        cut_at = -1;
        unmount_cold();
        old_card = 0;
        mount();
        if (is_file("/a/x", v1, n1) && is_file("/a/x.new", v1, n1)) {
            pairs++;
            CHECK(put_file("/a/x.new", v2, n2) == FR_OK);
            CHECK(MOVE_OVER_FILE("/a/x.new", "/a/x") == FR_OK);
            CHECK(is_file("/a/x", v2, n2) && is_file("/a/keep", v1, n1));
            sound();
        }
        unmount_cold();
    }
    last_cut = -1;
    return pairs;
}

// A file open for writing while another task puts one over it, or removes it
// and makes another in its place: what the late writes hold goes nowhere, and
// the writer is told.
static void open_meanwhile(void) {
    for (int how = 0; how < 8; how++) {
        own_folder();
        CHECK(put_file("/a/x.new", v2, n2) == FR_OK);
        FIL f;
        UINT n;
        CHECK(f_open(&fatfs, &f, how & 4 ? "/a/new" : "/a/x", FA_WRITE | FA_CREATE_ALWAYS) == FR_OK);
        const char *at = how & 4 ? "/a/new" : "/a/x";
        CHECK(f_write(&f, v1, 600, &n) == FR_OK);
        if (how & 1) {
            CHECK(f_sync(&f) == FR_OK);
        }
        if (how & 2) {
            CHECK(f_unlink(&fatfs, at) == FR_OK);
            CHECK(put_file(at, v2, n2) == FR_OK);
        } else {
            CHECK(MOVE_OVER_FILE("/a/x.new", at) == FR_OK);
        }
        CHECK(put_file("/a/late", v2, n2) == FR_OK);
        FRESULT r = f_write(&f, v1, 600, &n);
        FRESULT shut = f_close(&f);
        CHECK(is_file(at, v2, n2) && is_file("/a/late", v2, n2) && is_file("/a/keep", v1, n1));
        CHECK(r != FR_OK || shut != FR_OK);
        unmount_cold();
        mount();
        CHECK(is_file(at, v2, n2) && is_file("/a/late", v2, n2) && is_file("/a/keep", v1, n1));
        sound();
        unmount_cold();
    }
}

// The note's file is another's, by name or by the clusters it names.
static void note_not_ours(void) {
    old_card = 1;
    own_folder();
    CHECK(f_mkdir(&fatfs, "/moybyte") == FR_OK && put_file("/moybyte/.move", v2, n2) == FR_OK);
    unmount_cold();
    old_card = 0;
    mount();
    CHECK(fatfs.movesect != 0);
    CHECK(is_file("/moybyte/.move.old", v2, n2));
    sound();
    unmount_cold();
}

static long programs(void) {
    long cuts = 0, pairs = 0;
    scase = 0;
    n1 = 1900;
    n2 = 700;
    fill(v1, n1, 7u, 1);
    fill(v2, n2, 99u, 1);
    for (int i = 0; i < 6; i++) {
        medium = i % 3 == 0 ? 0 : i % 3 + 1;
        if (i == 3) {                   // the new one the longer
            n1 = 700;
            n2 = 1900;
        }
        for (pad = 0; pad < 16u; pad++) {
            pairs += leftover_pair();
            cuts += rename_refused();
        }
        pad = 0;
        open_meanwhile();
        note_not_ours();
    }
    CHECK(pairs > 0);
    return cuts;
}

#define ROUNDS 15

// One round of the matrix, or with -1 all of them.
static long matrix(int only) {
    static const size_t sizes[][2] = { {700, 1900}, {1900, 700}, {1200, 1200},
                                       {0, 300} };
    long cuts = 0;
    // Rounds 3 and 4 are a FAT card whose cut write had no move note: under a
    // firmware that makes none before and after, a pair stays and is read and
    // written over as the store does it; and with the card in a console that
    // does before and after, its note is of an older rename. Rounds 5 and 6 cut
    // the note's own sector in two. Round 7 is a FAT32 card, and in rounds 8
    // to 13 the note says what the folder does not hold (lie()), on each FAT.
    // Round 14 is an exFAT card with no note.
    if (only <= 0) {
        refused();
        cuts += first_notes();
        cuts += programs();
    }
    for (int round = 0; round < ROUNDS; round++) {
        if (only >= 0 && round != only) {
            continue;
        }
        notes = round != 3 && round != 14;
        cut_notes = notes && round != 4;
        torn = round == 5 || round == 6 ? round - 4 : 0;
        lies = round < 8 || round == 14 ? 0 : (round & 1) + 1;
        medium = round < 3 ? round : round == 7 || round > 11 ? 3 : round > 9 ? 2 : 0;
        medium = round == 14 ? 2 : medium;
        for (scase = 0; scase < NCASES; scase++) {
            if (round >= 2 && !NAMES(scase)) {
                continue;
            }
            for (size_t s = 0; s < (round >= 2 ? 1u : sizeof sizes / sizeof sizes[0]); s++) {
                if (scase >= 30 && (s & 1u)) {
                    continue;           // long ones: two pairs of sizes are enough
                }
                n1 = sizes[s][0];
                n2 = sizes[s][1];
                fill(v1, n1, 7u + (unsigned)s, 1);
                fill(v2, n2, 99u + (unsigned)s, 1);
                pad = CARD && AGAIN(scase) && !NAMES(scase) ? 5u * (unsigned)s : 0u;
                do {
                    cuts += every_cut();
                } while (CARD && s == 0 && NAMES(scase) && (pad += round == 0 || round == 2 ? 1u : 3u) < 16u);
                pad = 0;
            }
        }
    }
    notes = cut_notes = 1;
    torn = lies = 0;
    medium = scase = 0;
    return cuts;
}

// A seeded program: the medium, the case, the sizes, the bytes, the cut.
static void run(const uint8_t *data, size_t size) {
    if (size && (data[0] & 0xc0u) == 0xc0u) {
        json_bytes(data + 1, size - 1u);
        return;
    }
    if (size && (data[0] & 0xc0u) == 0x80u) {
        run_cat(data, size);
        return;
    }
    size_t i = 0;
#define NEXT() (i < size ? data[i++] : 0u)
    medium = NEXT() & 1u;
    scase = NEXT() % NCASES;
    n1 = ((size_t)NEXT() << 4) % sizeof v1;
    n2 = ((size_t)NEXT() << 4) % sizeof v2;
    unsigned s1 = NEXT(), s2 = NEXT(), same_head = NEXT() & 1u;
    fill(v1, n1, s1, 1);
    fill(v2, n2, s2, 1);
    if (same_head && n2 >= n1) {
        memcpy(v2, v1, n1);         // v1 a prefix of v2: the case recovery reads
    }
    long cut = (long)NEXT() << 8;
    cut |= (long)NEXT();
#undef NEXT
    int had_v1 = scase != 3 && scase != 7;
    before(had_v1);
    mount();
    writes = 0;
    cut_at = last_cut = cut % 64;
    sequence();
    cut_at = -1;
    unmount_cold();
    verify(had_v1);
}

#if defined(MOY_FS_FUZZ_MAIN)
int main(int argc, char **argv) {
    if (argc > 1 && strcmp(argv[1], "--matrix") == 0) {
        long cuts = matrix(argc > 2 ? atoi(argv[2]) : -1);
        printf("fuzz_fs: matrix of %ld cuts, ok; card cache %lu hits checked, "
               "%lu zero runs\n", cuts, (unsigned long)cache.hits, (unsigned long)cache.runs);
        return 0;
    }
    uint32_t seed = argc > 1 ? (uint32_t)strtoul(argv[1], NULL, 0) : 1u;
    unsigned long runs = argc > 2 ? strtoul(argv[2], NULL, 0) : 300ul;
    uint32_t rng = seed ? seed : 1u;
    uint8_t buf[160];
    static const char *const texts[] = {
        "{\"a\": [1, 2.5e3, -0, \"\\u00e9\\ud83d\\ude00\"], \"a\": {}}",
        "[true, false, null, NaN, -Infinity, 1e400, \"\\/\\b\"]",
        "{\"t\": \"x\", \"\": 0.1}", "  \"\\u0000\" ",
        "[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[[1]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]]",
        "{\"a\":[{\"a\":[{\"a\":[{\"a\":[{\"a\":[{\"a\":[{\"a\":[{\"a\":[{\"a\":"
        "[{\"a\":[{\"a\":[{\"a\":[{\"a\":[{\"a\":[{\"a\":[{\"a\":[2.5]}]}]}]}]}]}]}]}]}]}]}]}]}]}]}]}",
    };
    for (unsigned long r = 0; r < runs; r++) {
        for (size_t k = 0; k < sizeof buf; k++) {
            rng ^= rng << 13;
            rng ^= rng >> 17;
            rng ^= rng << 5;
            buf[k] = (uint8_t)rng;
        }
        size_t n = 16;
        if (r % 4u == 1u) {
            buf[0] |= 0xc0u;            // moy_json over a mutated text
            const char *t = texts[r % (sizeof texts / sizeof texts[0])];
            n = strlen(t) + 1u;
            memcpy(buf + 1, t, n - 1u);
            buf[1 + (rng % (n - 1u))] = (uint8_t)(rng >> 8);
        } else if (r % 4u == 2u) {
            buf[0] = (uint8_t)((buf[0] & 0x3fu) | 0x80u);   // a catalogue
            n = sizeof buf;
        } else {
            buf[0] &= 0x3fu;
        }
        run(buf, n);
    }
    printf("fuzz_fs: %lu programs, seed %u, ok\n", runs, seed);
    return 0;
}
#else
int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size) {
    run(data, size);
    return 0;
}
#endif
