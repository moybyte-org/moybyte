"""A context's own bytes keep the state of MOY_UI_API_KEEP ids; a frame that asks for more
takes one of its instance's blocks (native/moy_ui/moy_ui_api.h) and gives it back once its
frames fit again. Every page that asks has one, up to MOY_UI_API_KEPTS; past them the
context that began least recently gives its own up, the states in it along, and takes another
at its next frame. A frame that got none says so (moy_ui_api_overfull): N10 on a page."""

import os
import shutil
import subprocess
from array import array

import pytest

from runtime import ui_draw
from runtime.host_canvas import make_system_canvas

CV = make_system_canvas(320, 240)
C = ui_draw._C
MANY, BLOCKS = 40, 16                   # past MOY_UI_API_KEEP, within MOY_UI_API_KEPT; MOY_UI_API_KEPTS


def _frame(ctx, n):
    """A frame of `n` scroll regions of twenty rows, each in a box of its own: those lost."""
    ui_draw.ui_frame(ctx, CV, None, None, array("i", [0] * ui_draw.UI_IN_LEN))
    look = ui_draw.UI_TARGET[2]
    for i in range(n):
        C.api_at(ctx, 40 * (i % 8), 40 * (i // 8), 40, 40)
        C.api_scroll(ctx, CV, look, "r%d" % i, None)
        for _ in range(20):
            C.api_label(ctx, CV, look, "x", None)
        C.api_scroll(ctx, CV, look, "", None)
    return C.api_lost(ctx) >> 16


def _scrolled(ctx, n):
    return [C.api_scroll_y(ctx, "r%d" % i) for i in range(n)]


def test_a_state_past_the_contexts_own_is_kept():
    ctx = ui_draw.ui_context()
    assert _frame(ctx, MANY) == 0 and _frame(ctx, MANY) == 0
    for i in range(MANY):
        C.api_scroll_to(ctx, "r%d" % i, 1 + i)
    for _ in range(3):
        assert _frame(ctx, MANY) == 0
        assert _scrolled(ctx, MANY) == [1 + i for i in range(MANY)]
    for _ in range(3):
        assert _frame(ctx, 5) == 0      # its own hold them: the block goes back, theirs stay
    assert _scrolled(ctx, 5) == [1, 2, 3, 4, 5]


def test_every_context_that_asks_has_a_block_and_one_past_them_takes_the_oldest():
    ctxs = [ui_draw.ui_context() for _ in range(BLOCKS + 1)]
    for ctx in ctxs:
        _frame(ctx, MANY)
        C.api_scroll_to(ctx, "r3", 7)
        C.api_scroll_to(ctx, "r30", 9)
        assert _frame(ctx, MANY) == 0
    assert _scrolled(ctxs[-1], 31)[30] == 9 and _scrolled(ctxs[1], 31)[30] == 9
    first = _scrolled(ctxs[0], 31)      # the one that began least recently gave its block up
    assert first[3] == 7 and first[30] == 0
    for _ in range(2):
        assert _frame(ctxs[0], MANY) == 0
    assert _scrolled(ctxs[0], 31)[3] == 7


def test_past_a_blocks_room_a_widget_is_counted_lost():
    ctx = ui_draw.ui_context()
    assert _frame(ctx, 64) == 0
    assert _frame(ctx, 70) == 6


HARNESS = r"""
#include <stdio.h>
#include <stdlib.h>
static int refuse;
#include "moy_kmem.h"
#define malloc(n) (refuse ? NULL : (malloc)(n))
#undef moy_kalloc
#define moy_kalloc(n, life, flags) malloc(n)
#include "moy_ui_api.c"

void moy_ui_text_views_drop(moy_ui_inst_t *I, const void *owner) { }
void mua_kept_drop(const moy_ui_ctx_t *c) { }
int moy_ui_api_peek(const moy_ui_ctx_t *c) { return 0; }
void mua_edits_drop(moy_ui_inst_t *I, const moy_ui_ctx_t *c, uint32_t id) { }

static _Alignas(8) unsigned char ram[MOY_UI_API_KEPTS + 1][sizeof(moy_ui_ctx_t)];

static int frame(moy_ui_inst_t *I, int k, int n) {      // the frame's answer
    moy_ui_ctx_t *c = moy_ui_api_ctx_in(I, ram[k], sizeof ram[k]);
    c->keep_lost = 0;
    c->keep_last = 0;
    kept_turn(c);
    for (int i = 0; i < n; i++) {
        mua_keep(c, 1000u + (uint32_t)i, MOY_UI_KEEP_PAGE);
    }
    return moy_ui_api_overfull(c);
}

int main(void) {
    static moy_ui_inst_t I;
    moy_ui_inst_init(&I);
    refuse = 1;
    printf("own %d", frame(&I, 0, MOY_UI_API_KEEP));
    printf(" refused %d", frame(&I, 0, MOY_UI_API_KEEP + 1));
    refuse = 0;
    printf(" given %d", frame(&I, 0, MOY_UI_API_KEEP + 1));
    printf(" full %d", frame(&I, 0, 64));
    printf(" over %d", frame(&I, 0, 70));
    printf(" fits %d\n", frame(&I, 0, MOY_UI_API_KEEP));
    for (int round = 0; round < 3; round++) {           // all of them at once: none loses
        for (int k = 0; k < MOY_UI_API_KEPTS; k++) {
            if (frame(&I, k, 40)) {
                printf("lost %d\n", k);
            }
        }
    }
    int taken = 0, first = 0;
    for (int round = 0; round < 4; round++) {           // one more than there are blocks
        for (int k = 0; k <= MOY_UI_API_KEPTS; k++) {
            int r = frame(&I, k, 40);
            taken += round == 3 && r == MOY_UI_KEPT_TAKEN;
            first += round < 2 && r != 0;
        }
    }
    printf("first %d taken %d of %d\n", first, taken, MOY_UI_API_KEPTS + 1);
    frame(&I, 0, 5), frame(&I, 1, 5);
    int left = 0;
    for (int round = 0; round < 3; round++) {
        for (int k = 2; k <= MOY_UI_API_KEPTS; k++) {
            left += frame(&I, k, 40) != 0 && round == 2;
        }
    }
    printf("left %d\n", left);
    moy_ui_inst_free(&I);
    return 0;
}
"""


@pytest.mark.skipif(not shutil.which("gcc"), reason="no C compiler")
def test_a_page_with_no_block_says_why(tmp_path):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dirs = sorted({os.path.join(root, "native", d) for d in os.listdir(os.path.join(root, "native"))
                   if os.path.isdir(os.path.join(root, "native", d))} | {os.path.join(root, "native", "moy_gfx", "libmoy")})
    (tmp_path / "h.c").write_text(HARNESS)
    subprocess.run(["gcc", "-O1", "-w", "-o", str(tmp_path / "h"), str(tmp_path / "h.c")] + ["-I" + d for d in dirs]
                   + ["-Wl,--unresolved-symbols=ignore-all", "-no-pie", "-lm"], check=True)
    out = subprocess.run([str(tmp_path / "h")], check=True, capture_output=True, text=True).stdout
    assert out.splitlines() == ["own 0 refused -1 given 0 full 0 over 70 fits 0", "first 0 taken 17 of 17", "left 0"], out
