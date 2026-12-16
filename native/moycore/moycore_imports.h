// What a compiled cart's module imports from "moy" that this console's import
// table cannot link, read from the module's head: the Player refuses such a
// cart before it loads (runtime/run/player_fit.py). An absent name is a cart
// built for a newer console's table (moy-spec SPEC.md 16.3); a name the table
// holds at another type is a cart built against an older type of that verb
// (`touch(out)` before level 2's `touch(i, out)`), which needs its update.
//
// Every tier answers through this one comparison: moycore.wasm_missing on a
// board, in the browser and on the boards' model (moycore_wasm.c), and the
// host's moycore over its library (runtime/host/moyhost_wasm.c's
// hw_wasm_missing). Include it after the table's NativeSymbol is declared
// (libmoy/moy_wasm.h).
//
// `head` is the module through its import section at least
// (moy_play_head). Each name the module imports as a function from "moy"
// that the table lacks, or holds at another WAMR signature (the table's `*`,
// `~` and `$` being one i32, a row with no signature taking any), is written
// to `out` once, in the order the module declares it, as its kind ('A'
// absent, 'R' at another type), the name and a NUL. An import from another
// module or of another kind is the cart's own error, which the engine's load
// check names. Bytes that do not parse answer what was read before them, and
// a name that would pass `cap` is left out. Returns how many were written.

#ifndef MOYCORE_IMPORTS_H
#define MOYCORE_IMPORTS_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>

// The unsigned LEB128 at head[*i], *i moved past it: 0, or -1 past the end.
static inline int moycore_imp_uleb(const uint8_t *h, size_t n, size_t *i, uint32_t *v) {
    uint32_t x = 0;
    for (unsigned shift = 0; shift < 35; shift += 7) {
        if (*i >= n) {
            return -1;
        }
        uint8_t c = h[(*i)++];
        x |= (uint32_t)(c & 0x7F) << shift;
        if (!(c & 0x80)) {
            *v = x;
            return 0;
        }
    }
    return -1;
}

// Past a table's or a memory's limits at head[*i].
static inline int moycore_imp_limits(const uint8_t *h, size_t n, size_t *i) {
    uint32_t v;
    if (*i >= n) {
        return -1;
    }
    uint8_t flags = h[(*i)++];
    if (moycore_imp_uleb(h, n, i, &v) != 0) {
        return -1;
    }
    return (flags & 1) ? moycore_imp_uleb(h, n, i, &v) : 0;
}

// A value type's letter in a WAMR signature.
static inline char moycore_imp_letter(uint8_t t) {
    return t == 0x7F ? 'i' : t == 0x7E ? 'I' : t == 0x7D ? 'f' : t == 0x7C ? 'F' : '?';
}

// Whether `n` value types at head[at] spell `sig` from *k on, *k moved past them.
static inline int moycore_imp_same(const uint8_t *h, size_t at, uint32_t n, const char *sig,
                            size_t *k) {
    for (uint32_t j = 0; j < n; j++) {
        char c = sig[*k];
        if (c == '*' || c == '~' || c == '$') {
            c = 'i';
        }
        if (c == '\0' || c != moycore_imp_letter(h[at + j])) {
            return 0;
        }
        (*k)++;
    }
    return 1;
}

// Whether type `index` of the type section at head[tsec] (its `count` types)
// has the WAMR signature `sig`; a type past the section's matches.
static inline int moycore_imp_typed(const uint8_t *h, size_t n, size_t tsec, uint32_t count,
                             uint32_t index, const char *sig) {
    if (tsec == 0 || index >= count) {
        return 1;
    }
    size_t i = tsec;
    for (uint32_t t = 0; t <= index; t++) {
        uint32_t np, nr;
        i++;                                    // past the 0x60 form
        if (moycore_imp_uleb(h, n, &i, &np) != 0 || np > n - i) {
            return 1;
        }
        size_t params = i;
        i += np;
        if (moycore_imp_uleb(h, n, &i, &nr) != 0 || nr > n - i) {
            return 1;
        }
        size_t results = i;
        i += nr;
        if (t == index) {
            size_t k = 0;
            if (sig[k++] != '(' || !moycore_imp_same(h, params, np, sig, &k)
                || sig[k++] != ')' || !moycore_imp_same(h, results, nr, sig, &k)) {
                return 0;
            }
            return sig[k] == '\0';
        }
    }
    return 1;
}

// Whether `out`'s first `used` bytes hold `name` (`len` bytes) under any kind.
static inline int moycore_imp_seen(const char *out, size_t used, const uint8_t *name, uint32_t len) {
    for (size_t at = 0; at < used;) {
        size_t l = strlen(out + at + 1);
        if (l == len && memcmp(out + at + 1, name, len) == 0) {
            return 1;
        }
        at += l + 2;
    }
    return 0;
}

static inline int moycore_wasm_missing(const uint8_t *h, size_t n, const NativeSymbol *rows,
                                uint32_t nrows, char *out, size_t cap) {
    int found = 0;
    size_t used = 0;
    if (n < 8 || memcmp(h, "\0asm", 4) != 0) {
        return 0;
    }
    size_t tsec = 0;
    uint32_t types = 0;
    size_t i = 8;
    while (i < n) {
        uint8_t sid = h[i++];
        uint32_t size;
        if (moycore_imp_uleb(h, n, &i, &size) != 0) {
            return found;
        }
        if (sid == 1) {
            size_t j = i;
            if (moycore_imp_uleb(h, n, &j, &types) != 0) {
                return found;
            }
            tsec = j;
        }
        if (sid != 2) {
            if (sid > 2 || size > n - i) {
                return found;
            }
            i += size;
            continue;
        }
        uint32_t count;
        if (moycore_imp_uleb(h, n, &i, &count) != 0) {
            return found;
        }
        for (uint32_t m = 0; m < count; m++) {
            uint32_t ml, nl, index = 0;
            if (moycore_imp_uleb(h, n, &i, &ml) != 0 || ml > n - i) {
                return found;
            }
            const uint8_t *mod = h + i;
            i += ml;
            if (moycore_imp_uleb(h, n, &i, &nl) != 0 || nl > n - i) {
                return found;
            }
            const uint8_t *name = h + i;
            i += nl;
            if (i >= n) {
                return found;
            }
            uint8_t kind = h[i++];
            int bad = 0;
            if (kind == 0) {
                bad = moycore_imp_uleb(h, n, &i, &index);
            } else if (kind == 1) {
                i++;
                bad = moycore_imp_limits(h, n, &i);
            } else if (kind == 2) {
                bad = moycore_imp_limits(h, n, &i);
            } else if (kind == 3) {
                i += 2;
            } else {
                return found;
            }
            if (bad != 0) {
                return found;
            }
            if (kind != 0 || ml != 3 || memcmp(mod, "moy", 3) != 0
                || moycore_imp_seen(out, used, name, nl)) {
                continue;
            }
            const NativeSymbol *row = NULL;
            for (uint32_t r = 0; r < nrows && row == NULL; r++) {
                if (strlen(rows[r].symbol) == nl && memcmp(rows[r].symbol, name, nl) == 0) {
                    row = &rows[r];
                }
            }
            char k;
            if (row == NULL) {
                k = 'A';
            } else if (row->signature != NULL
                       && !moycore_imp_typed(h, n, tsec, types, index, row->signature)) {
                k = 'R';
            } else {
                continue;
            }
            if (used + nl + 2 > cap) {
                continue;
            }
            out[used] = k;
            memcpy(out + used + 1, name, nl);
            out[used + 1 + nl] = '\0';
            used += nl + 2;
            found++;
        }
        return found;
    }
    return found;
}

#endif // MOYCORE_IMPORTS_H
