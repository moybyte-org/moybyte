// A compiled app holding the menu and more roles (tests/test_pad_journeys.py):
// a pad's X runs the menu of the row focus is on, its Y the page's more.
#include "moybyte/uitree.h"

#define EXPORT(name) __attribute__((export_name(#name)))

enum { F_ID, F_NAME };
static int32_t s_items, s_cur, s_said;

static void opened(int32_t row) {
    static const char rows[] = "a\0Apples\0b\0Bread";
    uitree_set_model(s_items, 2, rows, sizeof rows);
}

static void open_(int32_t row) {}

static void menu(int32_t row) {
    char msg[32] = "menu ";
    ut_get_text(s_cur, msg + 5, sizeof msg - 5);
    ut_set_text(s_said, msg);
}

static void more(int32_t row) { ut_set_text(s_said, "more"); }

static void page(void) {
    ut_page("shelf", "Pad Roles") {
        ut_label("{said}");
        ut_rows("items", "cur") ut_link("open", "{.name}");
    }
}

EXPORT(_init) void _init(void) {
    s_items = ut_model("items", "id\0name", F_ID, UT_TEXT, UT_TEXT);
    s_cur = ut_row_of("cur", s_items);
    s_said = ut_text("said", "");
    ut_hook("opened", opened);
    ut_action("open", "Open", open_);
    ut_action_menu("menu", "Menu", s_cur, menu);
    ut_action_more("more", "More", more);
    ut_open(page);
}

// A responsive app: it draws in the shell's look on its window's surface.
EXPORT(_layout) void _layout(int32_t w, int32_t h, int32_t fs) {}
EXPORT(_update) void _update(float dt) {}
EXPORT(_draw) void _draw(void) { ut_frame(); }
