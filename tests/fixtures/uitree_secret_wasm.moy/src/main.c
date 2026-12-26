// A compiled app whose page holds a secret field (tests/test_uitree_wasm.py):
// what is typed into it is drawn and traced as `*`s, a handler's own write too, as a Python or Lua
// app's (ut_p_secret, the contract's `secret` prop).
#include "moybyte/uitree.h"

#define EXPORT(name) __attribute__((export_name(#name)))

static int32_t s_pw;

static void save(int32_t row) { ut_set_text(s_pw, ""); }

static void page(void) {
    ut_page("login", "Login") {
        ut_field("pw", "Password");
        ut_p_secret(1);
        ut_button("save", NULL);
    }
}

EXPORT(_init) void _init(void) {
    s_pw = ut_text("pw", "");
    ut_action("save", "Save", save);
    ut_open(page);
}

// A responsive app: it draws in the shell's look on its window's surface.
EXPORT(_layout) void _layout(int32_t w, int32_t h, int32_t fs) {}
EXPORT(_update) void _update(float dt) {}
EXPORT(_draw) void _draw(void) { ut_frame(); }
