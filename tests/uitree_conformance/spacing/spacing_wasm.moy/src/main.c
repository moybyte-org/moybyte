// Conformance fixture `spacing` (level 2), the compiled half: a group's gap=,
// literal on an uncaptioned group and bound to a state on a captioned one,
// and a card under the page's rows (sdk/include/moybyte/uitree.h). Its Python
// half is ../app.py, its Lua half ../spacing.moy.
#include "moybyte/uitree.h"

#define EXPORT(name) __attribute__((export_name(#name)))

static int32_t s_gap;

static void wider(int32_t row) { uitree_set_int(s_gap, uitree_get_int(s_gap) + 6); }

EXPORT(_init) void _init(void) {
    s_gap = ut_int("gap", 2);
    ut_action("wider", "Wider", wider);
    ut_page("spacing", "Spacing") {
        ut_group("") {
            ut_p_gap(8);
            ut_label("Heading");
            ut_p_face("title");
            ut_label("The words under it.");
            ut_p_tone("dim");
        }
        ut_group("Bound") {
            ut_prop_("gap", "{gap}");
            ut_link("wider", NULL);
            ut_info("Gap", "{gap}");
        }
        ut_label("A card under a row:");
        ut_group("") {
            ut_p_look("card");
            ut_info("Card", "on it");
        }
    }
    uitree_open();
}

// A responsive app: it draws in the shell's look on its window's surface.
EXPORT(_layout) void _layout(int32_t w, int32_t h, int32_t fs) {}
EXPORT(_update) void _update(float dt) {}
EXPORT(_draw) void _draw(void) { ut_frame(); }
