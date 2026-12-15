// A C module run in place: its table read and its block filled (moy_xip.h).

#include "moy_xip.h"

#include <stdio.h>
#include <string.h>

#include "moy_elf.h"
#include "moy_os_table.h"
#include "moy_ota.h"

#define PT_LOAD 1u
#define PF_W 2u

static uint32_t rd32(const uint8_t *p) {
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static uint16_t rd16(const uint8_t *p) {
    return (uint16_t)(p[0] | p[1] << 8);
}

static int fail(char *err, size_t errlen, const char *why) {
    snprintf(err, errlen, "%s", why);
    return -1;
}

// Whether `v` (a target's link-time address, its segment `seg`) lies in that
// segment: a pointer one past a segment's end counts as in it. A pool's
// module maps no byte of its code segment below its text but the pool.
static int in_seg(const moy_xip_t *x, uint32_t v, uint32_t seg) {
    switch (seg) {
    case MOY_XIP_TEXT: return v >= x->text_lo && v <= x->text_hi;
    case MOY_XIP_RO: return v <= x->rx_size && (x->lit_n == 0 || v >= x->text_hi);
    case MOY_XIP_RW: return v >= x->rw_vaddr && v - x->rw_vaddr <= x->rw_memsz;
    }
    return 0;
}

int moy_xip_parse(const uint8_t *f, size_t n, moy_xip_t *x, char *err, size_t errlen) {
    memset(x, 0, sizeof *x);
    if (n < 52 || memcmp(f, "\177ELF", 4) != 0 || f[4] != 1 || f[5] != 1) {
        return fail(err, errlen, "not a 32-bit little-endian ELF");
    }
    uint32_t phoff = rd32(f + 28), shoff = rd32(f + 32);
    uint16_t phsz = rd16(f + 42), phn = rd16(f + 44), shsz = rd16(f + 46), shn = rd16(f + 48),
             shstr = rd16(f + 50);
    if (phsz != 32 || shsz != 40 || phoff > n || phn > (n - phoff) / 32 || shoff > n
        || shn > (n - shoff) / 40 || shstr >= shn) {
        return fail(err, errlen, "its headers lie outside it");
    }
    int loads = 0;
    for (uint16_t i = 0; i < phn; i++) {
        const uint8_t *p = f + phoff + 32u * i;
        if (rd32(p) != PT_LOAD) {
            continue;
        }
        uint32_t off = rd32(p + 4), va = rd32(p + 8), fsz = rd32(p + 16), msz = rd32(p + 20),
                 fl = rd32(p + 24);
        if (off > n || fsz > n - off || fsz > msz) {
            return fail(err, errlen, "a segment lies outside it");
        }
        if (loads == 0 && !(fl & PF_W) && off == 0 && va == 0 && fsz == msz) {
            x->rx_size = fsz;
        } else if (loads == 1 && (fl & PF_W) && va >= x->rx_size) {
            x->rw_vaddr = va;
            x->rw_off = off;
            x->rw_filesz = fsz;
            x->rw_memsz = msz;
        } else {
            return fail(err, errlen, "not run in place: its segments are not code at its "
                        "address in the file, then data");
        }
        loads++;
    }
    if (loads != 2) {
        return fail(err, errlen, "not one code segment and one data segment");
    }
    const uint8_t *names = f + rd32(f + shoff + 40u * shstr + 16);
    const uint8_t *sec = NULL;
    uint32_t sec_n = 0;
    for (uint16_t i = 0; i < shn; i++) {
        const uint8_t *s = f + shoff + 40u * i;
        uint32_t name = rd32(s), off = rd32(s + 16), size = rd32(s + 20);
        if (names + name + sizeof ".moy.xip" <= f + n
            && memcmp(names + name, ".moy.xip", sizeof ".moy.xip") == 0) {
            if (off > n || size > n - off) {
                return fail(err, errlen, "its in-place table lies outside it");
            }
            sec = f + off;
            sec_n = size;
        }
    }
    if (sec == NULL) {
        fail(err, errlen, "not built to run in place (no .moy.xip)");
        return MOY_XIP_NONE;
    }
    uint32_t version = sec_n >= 32 && memcmp(sec, MOY_XIP_MAGIC, 4) == 0 ? rd32(sec + 4) : 0;
    uint32_t head = version == MOY_XIP_VERSION_LIT ? 40u : 32u;
    if ((version != MOY_XIP_VERSION && version != MOY_XIP_VERSION_LIT) || sec_n < head) {
        return fail(err, errlen, "an in-place table of another version");
    }
    x->text_lo = rd32(sec + 8);
    x->text_hi = rd32(sec + 12);
    x->align = rd32(sec + 16);
    x->nfix = rd32(sec + 24);
    x->ninit = rd32(sec + 28);
    uint64_t want = head + 12ull * x->nfix + (x->ninit ? 4u : 0u);
    if (version == MOY_XIP_VERSION_LIT) {
        x->nlit = rd32(sec + 20);
        x->lit_lo = rd32(sec + 32);
        x->lit_n = rd32(sec + 36);
        want += 12ull * x->nlit;
        if (x->lit_n == 0 || (x->lit_lo & 3) != 0 || (x->lit_n & 3) != 0
            || x->lit_n > x->text_lo || x->lit_lo > x->text_lo - x->lit_n
            || x->text_lo - x->lit_lo > MOY_XIP_LIT_PAGE) {
            return fail(err, errlen, "its literal pool is not in the page below its text");
        }
    } else {
        x->nslots = rd32(sec + 20);
        want += 8ull * x->nslots;
    }
    if (want != sec_n || x->nslots > 512 || x->text_lo > x->text_hi || x->text_hi > x->rx_size
        || (x->align & (x->align - 1)) != 0 || x->align < 4 || x->align > 16
        || (x->text_lo & 1) != 0) {
        return fail(err, errlen, "a malformed in-place table");
    }
    x->slots = sec + head;
    x->lit = x->slots;
    x->fix = x->slots + 8u * x->nslots + 12u * x->nlit;
    for (uint32_t i = 0; i < x->nlit; i++) {
        const uint8_t *e = x->lit + 12u * i;
        uint32_t off = rd32(e), v = rd32(e + 4), seg = rd32(e + 8);
        if ((off & 3) != 0 || off > x->lit_n - 4 || !in_seg(x, v, seg)) {
            return fail(err, errlen, "a literal outside its pool, or naming no part of it");
        }
    }
    for (uint32_t i = 0; i < x->nslots; i++) {
        uint32_t seg = rd32(x->slots + 8u * i + 4);
        if (seg > MOY_XIP_RW) {
            return fail(err, errlen, "a GOT slot in no segment");
        }
    }
    for (uint32_t i = 0; i < x->nfix; i++) {
        const uint8_t *e = x->fix + 12u * i;
        uint32_t off = rd32(e), v = rd32(e + 4), seg = rd32(e + 8);
        if ((off & 3) != 0 || off > x->rw_filesz || x->rw_filesz - off < 4 || !in_seg(x, v, seg)) {
            return fail(err, errlen, "a data pointer outside the module");
        }
    }
    if (x->ninit) {
        x->init_off = rd32(x->fix + 12u * x->nfix);
        if ((x->init_off & 3) != 0 || x->init_off > x->rw_filesz
            || (x->rw_filesz - x->init_off) / 4 < x->ninit) {
            return fail(err, errlen, "its constructors lie outside its data");
        }
        // every constructor is a pointer the start moves into the code
        for (uint32_t k = 0; k < x->ninit; k++) {
            uint32_t at = x->init_off + 4 * k;
            int moved = 0;
            for (uint32_t i = 0; i < x->nfix && !moved; i++) {
                const uint8_t *e = x->fix + 12u * i;
                moved = rd32(e) == at && rd32(e + 8) == MOY_XIP_TEXT;
            }
            if (!moved) {
                return fail(err, errlen, "a constructor outside its code");
            }
        }
    }
    x->entry = rd32(f + 24);
    if (x->entry < x->text_lo || x->entry >= x->text_hi) {
        return fail(err, errlen, "its entry lies outside its code");
    }
    x->file = f;
    x->n = n;
    return 0;
}

size_t moy_xip_block(const moy_xip_t *x, size_t *got) {
    size_t g = ((size_t)4 * x->nslots + x->align - 1) & ~((size_t)x->align - 1);
    *got = g;
    return g + x->rw_memsz;
}

// Where `v` of segment `seg` lies now.
static uint32_t moved(const moy_xip_t *x, uint32_t v, uint32_t seg, uintptr_t exec,
                      uintptr_t data, uintptr_t s11) {
    switch (seg) {
    case MOY_XIP_TEXT: return (uint32_t)(exec + v);
    case MOY_XIP_RO: return (uint32_t)(data + v);
    default: return (uint32_t)(s11 + v - x->rw_vaddr);
    }
}

uintptr_t moy_xip_fill(const moy_xip_t *x, uint8_t *block, uintptr_t exec, uintptr_t data) {
    size_t got;
    moy_xip_block(x, &got);
    uint8_t *rw = block + got;
    uintptr_t s11 = (uintptr_t)rw;
    memset(block, 0, got - 4u * x->nslots);
    for (uint32_t k = 0; k < x->nslots; k++) {
        const uint8_t *e = x->slots + 8u * k;
        uint32_t v = moved(x, rd32(e), rd32(e + 4), exec, data, s11);
        memcpy(rw - 4u * (k + 1), &v, 4);
    }
    memcpy(rw, x->file + x->rw_off, x->rw_filesz);
    memset(rw + x->rw_filesz, 0, x->rw_memsz - x->rw_filesz);
    for (uint32_t i = 0; i < x->nfix; i++) {
        const uint8_t *e = x->fix + 12u * i;
        uint32_t v = moved(x, rd32(e + 4), rd32(e + 8), exec, data, s11);
        memcpy(rw + rd32(e), &v, 4);
    }
    return s11;
}

void moy_xip_pool(const moy_xip_t *x, uint8_t *pool, uintptr_t exec, uintptr_t data,
                  uintptr_t rw) {
    memcpy(pool, x->file + x->lit_lo, x->lit_n);
    for (uint32_t i = 0; i < x->nlit; i++) {
        const uint8_t *e = x->lit + 12u * i;
        uint32_t v = moved(x, rd32(e + 4), rd32(e + 8), exec, data, rw);
        memcpy(pool + rd32(e), &v, 4);
    }
}

const uint32_t *moy_xip_inits(const moy_xip_t *x, uintptr_t s11, uint32_t *n) {
    *n = x->ninit;
    return (const uint32_t *)(s11 + x->init_off);
}

const char *moy_xip_admit(const uint8_t *p, size_t n, const char *chip, uint16_t machine,
                          moy_xip_t *x, char *err, size_t errlen) {
    size_t len = n;
    const char *bad = moy_ota_admit_module(p, n, MOY_ELF_SIG_SCHEME, chip, 0, NULL, 0, &len);
    if (bad != NULL) {
        return bad;
    }
    moy_elf_info_t info;
    if (moy_elf_check(p, len, machine, MOY_OS_ROWS, 0, &info, err, errlen) != 0
        || moy_xip_parse(p, len, x, err, errlen) != 0) {
        return err;
    }
    return NULL;
}
