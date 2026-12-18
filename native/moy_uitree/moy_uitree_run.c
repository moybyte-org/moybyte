// A page's frame on a run (moy_uitree.h's uit_run_frame): the engine's walk
// over the RUN face's context and sink (native/moy_ui/moy_ui_run.h), so a Lua
// or compiled app's page draws into the run's canvas as a Python app's page
// draws into its layer.

#include "moy_uitree.h"
#include "moy_uitree_int.h"
#include "moy_ui_run.h"

typedef struct {
    uit_t *e;
    int flags;
} run_frame_t;

static int run_hints(void *e, char *buf, size_t cap)
{
    return uit_hints((uit_t *)e, buf, cap);
}

// A tick's keys into the page's text editor's document, ahead of the page: the byte typed, the
// arrows pressed (the input's first four buttons, UIT_DK_LEFT...), the key pressed; the edit an
// event (UIT_EV_DOC) the front takes with the frame's.
static int run_keys(void *e, const int32_t *in, int32_t press)
{
    int typed = in[MOY_UI_IN_KEY] < 0x100 ? in[MOY_UI_IN_KEY] : 0;
    return uit_doc_keys((uit_t *)e, typed, in[MOY_UI_IN_MODS], in[MOY_UI_IN_BTNP] & 15, press, UIT_DK_EVENT) >= 0;
}

void uit_run_forget(uit_t *e)
{
    moy_ui_run_forget(e);
}

static int frame_on_run(void *ud, moy_ui_ctx_t *c, const moy_ui_sink_t *s, moy_ui_box_t surf, int32_t face)
{
    const run_frame_t *a = (const run_frame_t *)ud;
    int flags = (a->flags & ~UIT_F_DESK) | UIT_F_GEN;     // its regions carry gens, as a Python app's do
    if (face & MOYCORE_UI_FACE_DESK)
        flags |= UIT_F_DESK;
    int input = moy_ui_input();
    if (input < 0 || input >= MOY_UI_INPUTS)
        input = UIT_IN_KEYS;
    int fs = s->fs > 1 ? s->fs : 1;
    int32_t keys[2];
    moy_ui_run_role_keys(keys);
    uit_role_keys(a->e, keys[1], keys[0]);      // on the page the last frame drew, as a Python app's keys
    if (a->e->has_panes) {
        // its panes' desk unit is the engine's own unit (1 on a desk, else the font scale), and a
        // pointer that hovers is a desk's that no finger drives (a divider's grab takes no slop)
        uit_t *e = a->e;
        e->du = (int16_t)((flags & UIT_F_DESK) ? 1 : fs);
        if (e->arr)
            e->arr->mouse = (uint8_t)((flags & UIT_F_DESK) && input != UIT_IN_TOUCH);
    }
    moy_ui_run_hinter(run_hints, a->e);         // its band, for the console's system menu
    moy_ui_run_keyer(run_keys, a->e);           // its text editor's keys, at the next tick's begin
    return uit_frame(a->e, c, s, surf.x, surf.y, surf.w, surf.h, flags, fs, input);
}

int uit_run_frame(uit_t *e, void *target, int flags)
{
    run_frame_t a = {e, flags};
    return moy_ui_run_with(target, frame_on_run, &a);
}

void uit_run_keys_taken(void)
{
    moy_ui_run_keys_taken();
}

int uit_run_backed(void)
{
    return moy_ui_run_way_taken();
}
