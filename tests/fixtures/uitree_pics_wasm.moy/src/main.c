// A compiled app's pictures (tests/test_uitree_wasm.py), the Lua front's
// PICS of tests/test_uitree_lua.py: its own indexed drawing put as the visit
// opens, a store drawing and a card with none, shown by its cards' image= and
// a picture head; the key `x` drops its own drawing.
#include "moybyte/uitree.h"

#define EXPORT(name) __attribute__((export_name(#name)))

static int32_t s_art, s_cover;

static void open_(int32_t row) {}

static void opened(int32_t row) {
    static uint8_t dots[4 * 2];
    memset(dots, 8, sizeof dots);           // MOY64's red
    ut_picture_pixels("dots", 4, 2, dots);
    static const char rows[] = "a\0own:dots\0c\0store:drawings/cat\0d\0";
    uitree_set_model(s_art, 3, rows, sizeof rows);
    ut_set_text(s_cover, "own:dots");
}

static void drop(int32_t row) { ut_picture_drop("dots"); }

static void page(void) {
    ut_page("p", "Pics") {
        ut_node(UT_PICTURE, "cover");
        ut_prop_("image", "cover");
        ut_p_side("40");
        ut_cards("art", NULL, 60, 48) {
            ut_card("open", "{.id}", NULL);
            ut_p_image(".pic");
        }
    }
}

EXPORT(_init) void _init(void) {
    s_art = ut_model("art", "id\0pic", 0, UT_TEXT, UT_TEXT);
    s_cover = ut_text("cover", "");
    ut_hook("opened", opened);
    ut_action("open", "Open", open_);
    ut_action_chars(ut_action("drop", "Drop", drop), "x");
    ut_open(page);
}

// A responsive app: it draws in the shell's look on its window's surface.
EXPORT(_layout) void _layout(int32_t w, int32_t h, int32_t fs) {}
EXPORT(_update) void _update(float dt) {}
EXPORT(_draw) void _draw(void) { ut_frame(); }
