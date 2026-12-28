// moy_uitree_jpeg.c alone, under the sanitizers (tests/test_uitree_jpeg.py).
//
//   jpeg_harness W H FILE            "rc allocations why" and, at rc 0, the W x H words
//   jpeg_harness W H FILE SEED MANY  MANY files made from it, cut, flipped, spliced: "ok refused"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_uitree_jpeg.c"

int moy_gfx_swapped;
static int held, made;

void *uit_malloc(size_t n)
{
    held++, made++;
    void *p = malloc(n);
    if (p)
        memset(p, 0xa5, n);         // what is read unwritten shows
    return p;
}

void uit_mfree(void *p)
{
    held -= p != NULL;
    free(p);
}

static uint32_t rnd(uint32_t *s)
{
    *s ^= *s << 13, *s ^= *s >> 17, *s ^= *s << 5;
    return *s;
}

int main(int c, char **v)
{
    int w = atoi(v[1]), h = atoi(v[2]);
    FILE *f = fopen(v[3], "rb");
    static uint8_t file[1 << 20];
    size_t n = fread(file, 1, sizeof file, f);
    fclose(f);
    char why[96] = "";
    uint16_t *px = NULL;
    if (c < 5) {
        uint8_t *raw = malloc(n ? n : 1);
        memcpy(raw, file, n);
        int rc = uit_jpeg(raw, n, w, h, &px, why, sizeof why);
        printf("%d %d %s\n", rc, made, why);
        if (!rc)
            fwrite(px, 2, (size_t)w * (size_t)h, stdout);
        uit_mfree(px);
        free(raw);
        return held != 0;
    }
    uint32_t s = (uint32_t)atoi(v[4]) * 2654435761u | 1;
    int ok = 0, no = 0;
    for (int i = 0; i < atoi(v[5]); i++) {
        size_t m = n;
        int how = (int)(rnd(&s) % 4);
        if (how == 0 || how == 3)
            m = rnd(&s) % (n + 1);
        uint8_t *raw = malloc(m ? m : 1);       // its own size, so that a byte past it is seen
        memcpy(raw, file, m);
        int many = how == 0 ? 0 : how == 1 ? 1 : 1 + (int)(rnd(&s) % 24);
        // most of them in the head, where the tables and the sizes are
        for (int k = 0; k < many && m; k++) {
            size_t at = rnd(&s) % (rnd(&s) % 3 ? (m < 700 ? m : 700) : m);
            raw[at] = rnd(&s) % 3 ? (uint8_t)rnd(&s) : (uint8_t)(raw[at] ^ 1 << rnd(&s) % 8);
        }
        if (how == 2 && m > 40) {               // a piece of it over another
            size_t k = rnd(&s) % 40, a = rnd(&s) % (m - k), b = rnd(&s) % (m - k);
            memmove(raw + a, raw + b, k);
        }
        px = NULL;
        int rc = uit_jpeg(raw, m, w, h, &px, why, sizeof why);
        if (rc < 0 || rc > 1 || (rc == 0) != (px != NULL) || (rc && !why[0]))
            return 2;
        if (!rc) {
            uint32_t sum = 0;
            for (int k = 0; k < w * h; k++)
                sum += px[k];
            ok += 1 + (int)(sum & 0);
        } else {
            no++;
        }
        uit_mfree(px);
        free(raw);
        if (held)
            return 3;
    }
    printf("%d %d\n", ok, no);
    return 0;
}
