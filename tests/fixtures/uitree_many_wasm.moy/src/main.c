// A compiled app whose page shows more tables than a page keeps state for
// (tests/test_uitree_overfull.py): its frame is refused, N10.
#include "moybyte/uitree.h"

#define EXPORT(name) __attribute__((export_name(#name)))

#define MANY 80

static char s_name[MANY][4];
static int32_t s_rows[MANY];

static void opened(int32_t row) {
    for (int i = 0; i < MANY; i++) {
        uitree_set_model(s_rows[i], 1, "a", 2);
    }
}

static void page(void) {
    ut_page("many", "Many") {
        for (int i = 0; i < MANY; i++) {
            ut_table(s_name[i], NULL, NULL, "{.id}|Id|1*") {
            }
        }
    }
}

EXPORT(_init) void _init(void) {
    for (int i = 0; i < MANY; i++) {
        s_name[i][0] = 'r';
        s_name[i][1] = (char)('0' + i / 10);
        s_name[i][2] = (char)('0' + i % 10);
        s_rows[i] = ut_model(s_name[i], "id", 0, UT_TEXT);
    }
    ut_hook("opened", opened);
    ut_open(page);
}

// A responsive app: it draws in the shell's look on its window's surface.
EXPORT(_layout) void _layout(int32_t w, int32_t h, int32_t fs) {}
EXPORT(_update) void _update(float dt) {}
EXPORT(_draw) void _draw(void) { ut_frame(); }
