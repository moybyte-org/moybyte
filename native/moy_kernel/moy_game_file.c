// moy_game_file (moy_game_file.h): the checks. Plain C, so a host test runs
// them over damaged files.
#include "moy_game_file.h"

#include <stdbool.h>
#include <string.h>

#include "moy_game_card.h"

_Static_assert(sizeof(moy_game_file_head_t) == 52 + 4 * MOY_GF_PARTS, "the head as the file has it");

// The most bytes each part may be; its least is 0 but where part() says.
static const uint32_t s_most[MOY_GF_PARTS] = {
    256, 128, 256, 200, 256, 513, 4096, 128, MOY_GAME_FILE_MAX,
    4u + 2u * MOY_GAME_FILE_ART * MOY_GAME_FILE_ART, MOY_GAME_FILE_MAX, MOY_GAME_FILE_MAX,
    MOY_GAME_FILE_MAX,
};

uint32_t moy_game_file_crc(const void *buf, size_t n) {
    const uint8_t *p = buf;
    uint32_t c = 0xffffffffu;
    static const uint32_t t[16] = {
        0x00000000, 0x1db71064, 0x3b6e20c8, 0x26d930ac, 0x76dc4190, 0x6b6b51f4, 0x4db26158,
        0x5005713c, 0xedb88320, 0xf00f9344, 0xd6d6a3e8, 0xcb61b38c, 0x9b64c2b0, 0x86d3d2d4,
        0xa00ae278, 0xbdbdf21c,
    };
    while (n-- > 0) {
        c ^= *p++;
        c = (c >> 4) ^ t[c & 15u];
        c = (c >> 4) ^ t[c & 15u];
    }
    return ~c;
}

// One string: its NUL last and nowhere else, no control byte.
static bool str_ok(const uint8_t *p, uint32_t n) {
    if (p[n - 1] != 0) {
        return false;
    }
    for (uint32_t i = 0; i + 1 < n; i++) {
        if (p[i] < 0x20u) {
            return false;
        }
    }
    return true;
}

// A path from the root with no "." or ".." step and no empty one.
static bool path_ok(const uint8_t *p, uint32_t n) {
    if (n < 3 || p[0] != '/' || !str_ok(p, n)) {
        return false;
    }
    const char *s = (const char *)p;
    while (*s == '/') {
        s++;
        size_t k = strcspn(s, "/");
        if (k == 0 || (s[0] == '.' && (k == 1 || (k == 2 && s[1] == '.')))) {
            return false;
        }
        s += k;
    }
    return true;
}

static const char *part_bad(int i, const uint8_t *p, uint32_t n) {
    switch (i) {
        case MOY_GF_PATH:
            return path_ok(p, n) ? NULL : "its module's path";
        case MOY_GF_DIR:
            return path_ok(p, n) ? NULL : "its folder's path";
        case MOY_GF_PMEM:
            return n == 0 || path_ok(p, n) ? NULL : "its save's path";
        case MOY_GF_ID:
            return n > 1 && str_ok(p, n) ? NULL : "its id";
        case MOY_GF_TITLE:
            return n == 0 || str_ok(p, n) ? NULL : "its title";
        case MOY_GF_RESUME:
            return n == 0 || str_ok(p, n) ? NULL : "its resume record";
        case MOY_GF_WRITABLE:
            return n == 0 || p[n - 1] == 0 ? NULL : "its writable entries";
        case MOY_GF_WIRE:
            return n == 128 ? NULL : "its colours";
        case MOY_GF_CARD: {
            moy_card_t c;
            return moy_card_read(&c, p, n) ? NULL : "its pause card";
        }
        case MOY_GF_BESIDE:
        case MOY_GF_TOP:                // moy_tpad_load checks it as it is taken
            return n == 0 || n >= MOY_GAME_FILE_PAD_LEAST ? NULL : "its touch pad";
        case MOY_GF_ART: {
            if (n == 0) {
                return NULL;
            }
            uint32_t w = n >= 4 ? p[0] | (uint32_t)p[1] << 8 : 0;
            uint32_t h = n >= 4 ? p[2] | (uint32_t)p[3] << 8 : 0;
            return w > 0 && h > 0 && w <= MOY_GAME_FILE_ART && h <= MOY_GAME_FILE_ART
                   && n == 4u + 2u * w * h ? NULL : "its cover";
        }
        default:
            return NULL;
    }
}

const char *moy_game_file_read(const void *buf, size_t n, uint32_t crc, moy_game_file_t *f) {
    const moy_game_file_head_t *h = buf;
    memset(f, 0, sizeof *f);
    if (buf == NULL || n < sizeof *h || n > MOY_GAME_FILE_MAX) {
        return "its size";
    }
    if (h->magic != MOY_GAME_FILE_MAGIC || h->ver != MOY_GAME_FILE_VER || h->head != sizeof *h) {
        return "its version";
    }
    if (h->total != n) {
        return "its length";
    }
    if (h->crc != crc || moy_game_file_crc((const uint8_t *)buf + 12, n - 12) != crc) {
        return "its checksum";
    }
    if (h->w < 16 || h->h < 16 || h->w > 1024 || h->h > 1024 || h->depth != 3
        || (h->flags & ~MOY_GAME_FILE_FLAGS) != 0 || h->volume > 7 || h->test >= MOY_GAME_TESTS
        || h->ring < 0 || h->ring > 1 << 16) {
        return "a field of its head";
    }
    for (int i = 0; i < MOY_GAME_PLACES; i++) {         // the glass's size is moy_view_up's to check
        const moy_game_place_t *p = &h->place[i];
        if (p->x < 0 || p->y < 0 || p->s16 < 16 || p->s16 > 1024) {
            return "its place";
        }
    }
    size_t at = sizeof *h;
    for (int i = 0; i < MOY_GF_PARTS; i++) {
        uint32_t k = h->len[i];
        size_t from = (at + 3u) & ~(size_t)3u;
        for (; at < from && at < n; at++) {
            if (((const uint8_t *)buf)[at] != 0) {
                return "a part's length";
            }
        }
        if (k > s_most[i] || k > n - at) {
            return "a part's length";
        }
        const uint8_t *p = (const uint8_t *)buf + at;
        const char *bad = part_bad(i, p, k);
        if (bad != NULL) {
            return bad;
        }
        f->part[i] = k > 0 ? p : NULL;
        f->len[i] = k;
        at += k;
    }
    if (at != n) {
        return "its length";
    }
    f->head = h;
    return NULL;
}

void moy_game_file_again(void *buf, const moy_game_file_t *f) {
    static const char key[] = "restarted\0" "0";    // cfg_blob's words, the last one's end with them
    const uint8_t *p = f->part[MOY_GF_DATA];
    for (uint32_t i = 0; p != NULL && i + sizeof key <= f->len[MOY_GF_DATA]; i++) {
        if (memcmp(p + i, key, sizeof key) == 0) {
            ((uint8_t *)buf)[p - (const uint8_t *)buf + i + sizeof key - 2u] = '1';
            return;
        }
    }
}

size_t moy_game_file_size(const void *buf, size_t n) {
    const uint32_t *w = buf;
    return buf != NULL && n > 8 && w[0] == MOY_GAME_FILE_PACK && w[1] <= MOY_GAME_FILE_MAX
           && w[1] > sizeof(moy_game_file_head_t) ? w[1] : 0;
}
