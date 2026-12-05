// moy_hidrep: the report-map parser and the report decoder (moy_hidrep.h).

#include "moy_hidrep.h"

#include <string.h>

#define PAGE_DESKTOP 0x01
#define PAGE_KEYS 0x07
#define PAGE_BUTTONS 0x09
#define PAGE_CONSUMER 0x0C

#define USAGES 16                   // local usages an item keeps
#define IDS 16                      // report IDs whose bit offsets are tracked
#define STACK 4                     // Push depth

typedef struct {
    uint16_t page;
    int32_t lmin, lmax;
    uint32_t size, count;
    uint8_t id;
} globals_t;

typedef struct {
    uint32_t usage[USAGES];         // page << 16 | usage
    uint8_t n;
    uint32_t min, max;
    bool has_min, has_max;
} locals_t;

static uint32_t uval(const uint8_t *d, int n) {
    uint32_t v = 0;
    for (int i = 0; i < n; i++) {
        v |= (uint32_t)d[i] << (8 * i);
    }
    return v;
}

static int32_t sval(const uint8_t *d, int n) {
    uint32_t v = uval(d, n);
    if (n == 1) {
        return (int8_t)v;
    }
    if (n == 2) {
        return (int16_t)v;
    }
    return (int32_t)v;
}

// A local usage: a four-byte one carries its page, a shorter one takes the
// current global page when the main item comes.
static uint32_t full(uint32_t u, int n, uint16_t page) {
    return n == 4 ? u : ((uint32_t)page << 16) | (u & 0xffffu);
}

// The usage of value `i` of the main item: its own, else the range's, else
// the last one given.
static uint32_t usage_at(const locals_t *l, uint32_t i) {
    if (l->n > 0) {
        return l->usage[i < l->n ? i : (uint32_t)l->n - 1];
    }
    if (l->has_min) {
        uint32_t u = l->min + i;
        return l->has_max && u > l->max ? l->max : u;
    }
    return 0;
}

static void add(moy_hidrep_map_t *m, uint8_t id, uint8_t role, uint32_t size, uint32_t count,
                uint32_t bit, uint16_t usage, const globals_t *g) {
    if (m->n >= MOY_HIDREP_FIELDS || size == 0 || size > 32 || count == 0 || count > 255
        || bit > 0xffff) {
        return;
    }
    moy_hidrep_field_t *f = &m->f[m->n++];
    f->id = id;
    f->role = role;
    f->size = (uint8_t)size;
    f->count = (uint8_t)count;
    f->bit = (uint16_t)bit;
    f->usage = usage;
    f->lmin = g->lmin;
    f->lmax = g->lmax;
    f->sign = g->lmin < 0;
    m->has |= role == MOY_HIDREP_KEYBITS || role == MOY_HIDREP_KEYARRAY ? MOY_HIDREP_HAS_KEYS
            : role == MOY_HIDREP_CONSUMER || role == MOY_HIDREP_CONSUMER_BIT
              ? MOY_HIDREP_HAS_CONSUMER
            : role >= MOY_HIDREP_PAD_BUTTONS ? MOY_HIDREP_HAS_PAD : MOY_HIDREP_HAS_MOUSE;
}

// The count of values from `i` whose usages run on by one from usage_at(l, i).
static uint32_t run_of(const globals_t *g, const locals_t *l, uint32_t i) {
    uint32_t u = usage_at(l, i), run = 1;
    while (i + run < g->count && usage_at(l, i + run) == u + run) {
        run++;
    }
    return run;
}

// An Input item inside a pad's application collection (the header's A PAD).
static void pad_input(moy_hidrep_map_t *m, const globals_t *g, const locals_t *l,
                      bool variable, bool relative, uint32_t bit) {
    if (!variable) {
        return;
    }
    uint32_t i = 0;
    while (i < g->count) {
        uint32_t u = usage_at(l, i);
        uint16_t page = (uint16_t)(u >> 16), us = (uint16_t)(u & 0xffff);
        uint32_t at = bit + i * g->size;
        if (page == PAGE_BUTTONS && g->size == 1) {
            uint32_t run = run_of(g, l, i);
            add(m, g->id, MOY_HIDREP_PAD_BUTTONS, 1, run, at, us, g);
            i += run;
            continue;
        }
        if (page == PAGE_DESKTOP && !relative
            && (us == 0x30 || us == 0x31 || us == 0x32 || us == 0x35)) {
            add(m, g->id, MOY_HIDREP_PAD_AXIS, g->size, 1, at, us, g);
        } else if (page == PAGE_DESKTOP && us == 0x39) {
            add(m, g->id, MOY_HIDREP_PAD_HAT, g->size, 1, at, us, g);
        } else if (page == PAGE_CONSUMER && us == 0x224 && g->size == 1) {
            add(m, g->id, MOY_HIDREP_PAD_BUTTONS, 1, 1, at, 11, g);   // AC Back: button 11
        }
        i++;
    }
}

// An Input item: its values classified into the map's fields.
static void input(moy_hidrep_map_t *m, const globals_t *g, const locals_t *l, uint32_t flags,
                  uint32_t bit, bool pad) {
    bool constant = flags & 1, variable = flags & 2, relative = flags & 4;
    if (constant) {
        return;
    }
    if (pad) {
        pad_input(m, g, l, variable, relative, bit);
        return;
    }
    if (!variable) {
        uint32_t u = usage_at(l, 0);
        uint16_t page = (uint16_t)(u >> 16);
        uint16_t base = l->has_min ? (uint16_t)(l->min & 0xffff) : (uint16_t)(u & 0xffff);
        if (page == PAGE_KEYS) {
            add(m, g->id, MOY_HIDREP_KEYARRAY, g->size, g->count, bit, base, g);
        } else if (page == PAGE_CONSUMER) {
            add(m, g->id, MOY_HIDREP_CONSUMER, g->size, g->count, bit, base, g);
        }
        return;
    }
    // Variable values: runs of one page's bits collapse into one field.
    uint32_t i = 0;
    while (i < g->count) {
        uint32_t u = usage_at(l, i);
        uint16_t page = (uint16_t)(u >> 16), us = (uint16_t)(u & 0xffff);
        uint32_t at = bit + i * g->size;
        if ((page == PAGE_KEYS || page == PAGE_BUTTONS) && g->size == 1) {
            uint32_t run = run_of(g, l, i);
            add(m, g->id, page == PAGE_KEYS ? MOY_HIDREP_KEYBITS : MOY_HIDREP_BUTTONS, 1, run, at,
                us, g);
            i += run;
            continue;
        }
        if (page == PAGE_DESKTOP && relative && (us == 0x30 || us == 0x31 || us == 0x38)) {
            add(m, g->id, us == 0x30 ? MOY_HIDREP_X : us == 0x31 ? MOY_HIDREP_Y : MOY_HIDREP_WHEEL,
                g->size, 1, at, us, g);
        } else if (page == PAGE_CONSUMER && us == 0x238 && relative) {
            add(m, g->id, MOY_HIDREP_PAN, g->size, 1, at, us, g);
        } else if (page == PAGE_CONSUMER && g->size == 1 && us != 0) {
            add(m, g->id, MOY_HIDREP_CONSUMER_BIT, 1, 1, at, us, g);
        }
        i++;
    }
}

int moy_hidrep_parse(const uint8_t *d, size_t n, moy_hidrep_map_t *map) {
    memset(map, 0, sizeof(*map));
    globals_t g, stack[STACK];
    memset(&g, 0, sizeof(g));
    int depth = 0;
    int nest = 0;                       // collections open
    bool pad = false;                   // the application collection open is a pad's
    locals_t l;
    memset(&l, 0, sizeof(l));
    uint8_t ids[IDS];
    uint32_t bits[IDS];
    int nids = 1;
    ids[0] = 0;
    bits[0] = 0;
    size_t i = 0;
    while (i < n) {
        uint8_t prefix = d[i];
        if (prefix == 0xFE) {
            return -1;                  // a long item: none of the console's
        }
        int sz = prefix & 3;
        sz = sz == 3 ? 4 : sz;
        if (i + 1 + (size_t)sz > n) {
            return -1;
        }
        const uint8_t *v = d + i + 1;
        uint32_t u = uval(v, sz);
        int type = (prefix >> 2) & 3, tag = prefix >> 4;
        i += 1 + (size_t)sz;
        if (type == 0) {                // main
            if (tag == 0x8) {           // Input
                int k = 0;
                while (k < nids && ids[k] != g.id) {
                    k++;
                }
                if (k == nids) {
                    if (nids == IDS) {
                        return -1;
                    }
                    ids[nids] = g.id;
                    bits[nids++] = 0;
                }
                input(map, &g, &l, u, bits[k], pad);
                bits[k] += g.size * g.count;
            } else if (tag == 0xA) {    // Collection
                if (nest++ == 0) {
                    uint32_t app = usage_at(&l, 0);
                    pad = app == (PAGE_DESKTOP << 16 | 0x04) || app == (PAGE_DESKTOP << 16 | 0x05)
                          || app == (PAGE_DESKTOP << 16 | 0x08);
                }
            } else if (tag == 0xC && nest > 0) {    // End Collection
                pad = --nest > 0 && pad;
            }
            memset(&l, 0, sizeof(l));   // every main item ends the locals
        } else if (type == 1) {         // global
            switch (tag) {
                case 0x0: g.page = (uint16_t)u; break;
                case 0x1: g.lmin = sval(v, sz); break;
                case 0x2:
                    // a maximum read signed only where the minimum is
                    g.lmax = g.lmin < 0 ? sval(v, sz) : (int32_t)u;
                    break;
                case 0x7: g.size = u; break;
                case 0x8:
                    g.id = (uint8_t)u;
                    map->ids = true;
                    break;
                case 0x9: g.count = u; break;
                case 0xA:
                    if (depth == STACK) {
                        return -1;
                    }
                    stack[depth++] = g;
                    break;
                case 0xB:
                    if (depth == 0) {
                        return -1;
                    }
                    g = stack[--depth];
                    break;
                default: break;
            }
        } else if (type == 2) {         // local
            switch (tag) {
                case 0x0:
                    if (l.n < USAGES) {
                        l.usage[l.n++] = full(u, sz, g.page);
                    }
                    break;
                case 0x1: l.min = full(u, sz, g.page); l.has_min = true; break;
                case 0x2: l.max = full(u, sz, g.page); l.has_max = true; break;
                default: break;
            }
        }
    }
    return map->n;
}

// The HID specification's boot descriptors (appendix B.1 and B.2): the
// keyboard's key array over every usage a byte holds, the mouse's with the
// wheel byte boot mice send after its three.
static const uint8_t BOOT_KEYBOARD[] = {
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7, 0x15, 0x00,
    0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02, 0x95, 0x01, 0x75, 0x08, 0x81, 0x01,
    0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x26, 0xFF, 0x00, 0x05, 0x07, 0x19, 0x00, 0x2A,
    0xFF, 0x00, 0x81, 0x00, 0xC0,
};

static const uint8_t BOOT_MOUSE[] = {
    0x05, 0x01, 0x09, 0x02, 0xA1, 0x01, 0x09, 0x01, 0xA1, 0x00, 0x05, 0x09, 0x19, 0x01,
    0x29, 0x03, 0x15, 0x00, 0x25, 0x01, 0x95, 0x03, 0x75, 0x01, 0x81, 0x02, 0x95, 0x01,
    0x75, 0x05, 0x81, 0x01, 0x05, 0x01, 0x09, 0x30, 0x09, 0x31, 0x09, 0x38, 0x15, 0x81,
    0x25, 0x7F, 0x75, 0x08, 0x95, 0x03, 0x81, 0x06, 0xC0, 0xC0,
};

void moy_hidrep_boot(moy_hidrep_map_t *map, uint8_t kind) {
    if (kind == MOY_HIDREP_HAS_KEYS) {
        moy_hidrep_parse(BOOT_KEYBOARD, sizeof(BOOT_KEYBOARD), map);
    } else {
        moy_hidrep_parse(BOOT_MOUSE, sizeof(BOOT_MOUSE), map);
    }
}

// -- decoding -------------------------------------------------------------------------

static uint32_t bits_at(const uint8_t *r, size_t n, uint32_t bit, uint8_t size) {
    uint32_t v = 0;
    for (uint8_t k = 0; k < size; k++) {
        uint32_t b = bit + k;
        if ((b >> 3) < n && (r[b >> 3] >> (b & 7)) & 1) {
            v |= 1u << k;
        }
    }
    return v;
}

static int32_t value(const moy_hidrep_field_t *f, const uint8_t *r, size_t n, uint32_t i) {
    uint32_t v = bits_at(r, n, f->bit + i * f->size, f->size);
    if (f->sign && f->size < 32 && (v >> (f->size - 1)) & 1) {
        v |= ~0u << f->size;
    }
    return (int32_t)v;
}

// A pad's axis value over its logical range, -127 .. 127; 0 outside it.
static int8_t axis_of(const moy_hidrep_field_t *f, int32_t v) {
    if (f->lmax <= f->lmin || v < f->lmin || v > f->lmax) {
        return 0;
    }
    uint32_t range = (uint32_t)(f->lmax - f->lmin), off = (uint32_t)(v - f->lmin);
    while (range > 0xffffu) {
        range >>= 1;
        off >>= 1;
    }
    return (int8_t)((int32_t)(off * 254u / range) - 127);
}

// A hat's value as a direction 0 (up) .. 7, clockwise; a four-way hat's are
// the even ones. Outside its logical range it is centred.
static uint8_t hat_of(const moy_hidrep_field_t *f, int32_t v) {
    int32_t n = f->lmax - f->lmin + 1;
    if (v < f->lmin || v > f->lmax || (n != 8 && n != 4)) {
        return MOY_HIDREP_HAT_NONE;
    }
    return (uint8_t)((v - f->lmin) * (8 / n));
}

static int16_t clamp16(int32_t v) {
    return (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v);
}

static void key(moy_hidrep_in_t *o, uint32_t u) {
    if (u >= 0xE0 && u <= 0xE7) {
        o->mods |= (uint8_t)(1u << (u - 0xE0));
        return;
    }
    if (u <= 3 || u > 0xFF || o->nkeys == MOY_HIDREP_KEYS) {
        return;                         // none, or an error sentinel
    }
    for (uint8_t j = 0; j < o->nkeys; j++) {
        if (o->keys[j] == u) {
            return;
        }
    }
    o->keys[o->nkeys++] = (uint8_t)u;
}

bool moy_hidrep_decode(const moy_hidrep_map_t *map, const uint8_t *r, size_t n,
                       moy_hidrep_in_t *o) {
    memset(o, 0, sizeof(*o));
    o->hat = MOY_HIDREP_HAT_NONE;
    uint8_t id = 0;
    if (map->ids) {
        if (n == 0) {
            return false;
        }
        id = r[0];
        r++;
        n--;
    }
    bool rollover = false;
    for (uint8_t k = 0; k < map->n; k++) {
        const moy_hidrep_field_t *f = &map->f[k];
        if (f->id != id || f->bit + (uint32_t)f->size > n * 8u) {
            continue;                   // another report's, or past this one's end
        }
        switch (f->role) {
            case MOY_HIDREP_KEYBITS:
                o->has |= MOY_HIDREP_HAS_KEYS;
                for (uint32_t i = 0; i < f->count; i++) {
                    if (bits_at(r, n, f->bit + i, 1)) {
                        key(o, f->usage + i);
                    }
                }
                break;
            case MOY_HIDREP_KEYARRAY:
                o->has |= MOY_HIDREP_HAS_KEYS;
                for (uint32_t i = 0; i < f->count; i++) {
                    int32_t v = value(f, r, n, i);
                    if (v < f->lmin || v > f->lmax) {
                        continue;
                    }
                    uint32_t u = f->usage + (uint32_t)(v - f->lmin);
                    if (u == 1) {
                        rollover = true;
                    }
                    key(o, u);
                }
                break;
            case MOY_HIDREP_BUTTONS:
                o->has |= MOY_HIDREP_HAS_MOUSE;
                for (uint32_t i = 0; i < f->count; i++) {
                    uint32_t b = f->usage + i;
                    if (b >= 1 && b <= 8 && bits_at(r, n, f->bit + i, 1)) {
                        o->buttons |= (uint8_t)(1u << (b - 1));
                    }
                }
                break;
            case MOY_HIDREP_X:
                o->has |= MOY_HIDREP_HAS_MOUSE;
                o->dx = clamp16(value(f, r, n, 0));
                break;
            case MOY_HIDREP_Y:
                o->has |= MOY_HIDREP_HAS_MOUSE;
                o->dy = clamp16(value(f, r, n, 0));
                break;
            case MOY_HIDREP_WHEEL:
                o->has |= MOY_HIDREP_HAS_MOUSE;
                o->wheel = clamp16(value(f, r, n, 0));
                break;
            case MOY_HIDREP_PAN:
                o->has |= MOY_HIDREP_HAS_MOUSE;
                o->pan = clamp16(value(f, r, n, 0));
                break;
            case MOY_HIDREP_CONSUMER:
                o->has |= MOY_HIDREP_HAS_CONSUMER;
                for (uint32_t i = 0; i < f->count && o->usage == 0; i++) {
                    int32_t v = value(f, r, n, i);
                    if (v >= f->lmin && v <= f->lmax) {
                        o->usage = (uint16_t)(f->usage + (uint32_t)(v - f->lmin));
                    }
                }
                break;
            case MOY_HIDREP_PAD_BUTTONS:
                o->has |= MOY_HIDREP_HAS_PAD;
                for (uint32_t i = 0; i < f->count; i++) {
                    uint32_t b = f->usage + i;
                    if (b >= 1 && b <= 32 && bits_at(r, n, f->bit + i, 1)) {
                        o->pad |= 1u << (b - 1);
                    }
                }
                break;
            case MOY_HIDREP_PAD_AXIS:
                o->has |= MOY_HIDREP_HAS_PAD;
                o->axis[f->usage == 0x30 ? 0 : f->usage == 0x31 ? 1 : f->usage == 0x32 ? 2 : 3]
                    = axis_of(f, value(f, r, n, 0));
                break;
            case MOY_HIDREP_PAD_HAT:
                o->has |= MOY_HIDREP_HAS_PAD;
                o->hat = hat_of(f, value(f, r, n, 0));
                break;
            case MOY_HIDREP_CONSUMER_BIT:
                o->has |= MOY_HIDREP_HAS_CONSUMER;
                if (o->usage == 0 && bits_at(r, n, f->bit, 1)) {
                    o->usage = f->usage;
                }
                break;
            default: break;
        }
    }
    if (rollover) {
        o->has &= (uint8_t)~MOY_HIDREP_HAS_KEYS;     // the keys held stay
        o->nkeys = 0;
        o->mods = 0;
    }
    return o->has != 0;
}
