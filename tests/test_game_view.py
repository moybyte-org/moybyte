"""native/moy_kernel/moy_game_view.c, the glass of a game's own start, over an engine
and a panel made of loops: a frame is scaled from the game's own memory, which is the
game's again before the panel is waited for and never sooner, and a pause shows the
buffer the panel had, which nothing draws into while the card is up."""
import ctypes
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
NATIVE = ROOT / "native"

HARNESS = r"""
#include <string.h>
#include <stdlib.h>
#include "moy_recovery.h"
#define MOY_KERNEL_INT_H                            // FreeRTOS's: one call of it here
void moy_k_geom(moy_rgeom_t *g);
#include "moy_kmem.h"
#undef moy_kalloc
#define moy_kalloc(n, life, caps) calloc(1, n)
#include "moy_game_view.c"

enum { W = 4, H = 3, S = 2, GW = 12, GH = 8 };      // the game, its scale, the glass
static uint16_t s_game[W * H], s_fb[3][GW * GH], s_card[3 * 2];
static struct { moy_card_head_t h; uint8_t rows[64]; } s_head;
static int s_rot, s_showing = -1, s_reading, s_early, s_torn, s_gone;
static moy_view_t s_view;
static int16_t s_pad[MOY_TPAD_GEO];                 // outlines alone: no picture of pause
static const moy_game_place_t s_at[MOY_GAME_PLACES] = { { 2, 1, 32 }, { 3, 2, 24 }, { 1, 0, 40 } };
static int s_glass;
void moy_screen_slot_glass(uint32_t pid, int s16) { (void)pid; s_glass = s16; }

void moy_k_geom(moy_rgeom_t *g) {
    memset(g, 0, sizeof *g);
    g->w = GW, g->h = GH, g->rot = s_rot;
    g->fb_w = s_rot ? GH : GW, g->fb_h = s_rot ? GW : GH;
}
uint16_t *moy_dsi_kfbn(int n) { return s_fb[n]; }
int moy_dsi_kshow(const uint16_t *fb) {
    s_early += !s_gone;                 // the game still waits while the panel is waited for
    s_showing = (int)((fb - s_fb[0]) / (GW * GH));
    return 0;
}
int moy_ppa_k_place(uint16_t *dst, int dw, int dh, int dx, int dy, const uint16_t *src, int sw,
                    int sh, const int *b, int sx, int sy, int angle) {
    (void)sh;
    s_torn += s_showing >= 0 && dst == s_fb[s_showing];
    s_reading += src == s_game;
    s_early += src == s_game && s_gone; // read after it was let go
    int w = b[2] * sx / 16, h = b[3] * sy / 16;
    for (int y = 0; y < h; y++) {
        for (int x = 0; x < w; x++) {
            int px = angle == 90 ? y : angle == 270 ? h - 1 - y : x;
            int py = angle == 90 ? w - 1 - x : angle == 270 ? x : y;
            if (dx + px >= dw || dy + py >= dh) {
                return 1;
            }
            dst[(dy + py) * dw + dx + px] = src[(b[1] + y * 16 / sy) * sw + b[0] + x * 16 / sx];
        }
    }
    return 0;
}
bool moy_sized_place(const int *g, int ox, int oy, int s16, moy_sized_t *p) {
    *p = (moy_sized_t){ (int16_t)ox, (int16_t)oy, (int16_t)(g[0] * s16 / 16),
                        (int16_t)(g[1] * s16 / 16), (int16_t)s16, (int16_t)s16 };
    return true;
}
const uint8_t *moy_screen_slot_sized_frame(uint32_t pid, int g[6]) { (void)pid, (void)g; return NULL; }
const uint8_t *moy_screen_slot_pixels(uint32_t pid, int *w, int *h, int *d) {
    (void)pid, *w = W, *h = H, *d = 2;
    return (const uint8_t *)s_game;
}
int moy_screen_slot_wire(uint32_t pid, uint16_t *dst, int stride, const uint16_t *wire, int swap) {
    (void)pid, (void)stride, (void)wire, (void)swap;
    memcpy(dst, s_game, sizeof s_game);
    return 0;
}
void moy_screen_slot_let_go(uint32_t pid) {         // a game that draws at once
    (void)pid;
    s_gone = 1;
    memset(s_game, 0xa5, sizeof s_game);
}
static int s_lit, s_owes, s_outlined, s_moved;      // a pad of one face at (0, 0), or one ring
int moy_tpad_hand(int arm, uint8_t *kept, size_t n) { (void)kept, (void)n; return arm; }
int moy_tpad_load(const uint8_t *b, size_t n, int w, int h) { (void)b, (void)n, (void)w, (void)h; return 0; }
void moy_tpad_owe(void) {}
int moy_tpad_paint(uint16_t *fb, int s, int r, int n, int16_t *o) {
    (void)r, (void)n;
    if (!s_owes) {
        return 0;
    }
    s_owes = 0;
    fb[0] = fb[1] = fb[s] = fb[s + 1] = s_lit ? 0x0111 : 0x0222;
    o[0] = o[1] = 0, o[2] = o[3] = 2;
    return 1;
}
bool moy_tpad_ring(moy_ring_t *o) {
    memset(o, 0, sizeof *o);
    o->parts = 1 << MOY_RING_A;
    o->ax = (int16_t)(s_moved - 1), o->ay = 4, o->br = 9, o->w = 1;     // its right side alone
    o->light = 0x0333, o->hot = 0x0444, o->dark = 0x0555;
    o->lit = s_lit ? o->parts : 0;
    return s_outlined != 0;
}
void face(int on, int outlined) { s_view.pad_on = on != 0, s_outlined = outlined, s_lit = s_moved = 0, s_owes = on && !outlined; }
void press(int lit, int moved) { s_lit = lit, s_moved = moved, s_owes = !s_outlined; }
void light(void) { moy_view_light(&s_view); }

bool up(int rot) {
    s_rot = rot, s_showing = -1, s_reading = s_early = s_torn = 0;
    s_lit = s_owes = s_outlined = s_moved = 0;
    memset(s_fb, 0, sizeof s_fb);
    s_head.h.w = 3, s_head.h.h = 2;
    bool ok = moy_view_up(&s_view, 1, W, H, 0x0bbb, s_at);
    s_pad[MOY_TPAD_G_OVER] = 1;
    moy_view_pads(&s_view, (const uint8_t *)s_pad, sizeof s_pad, (const uint8_t *)s_pad, sizeof s_pad);
    s_view.card.head = &s_head.h;
    return ok;
}
int pad(int on, int top) {
    moy_view_pad(&s_view, on, top);
    return s_glass;
}
bool off(int which, int x, int y, int s16) {
    moy_game_place_t at[MOY_GAME_PLACES];
    memcpy(at, s_at, sizeof at);
    at[which] = (moy_game_place_t){ (int16_t)x, (int16_t)y, (int16_t)s16 };
    return !moy_view_up(&s_view, 1, W, H, 0, at);
}
bool frame(int direct, int c) {
    for (int i = 0; i < W * H; i++) {
        s_game[i] = (uint16_t)(c + i * 0x0842);
    }
    s_gone = 0;
    return moy_view_frame(&s_view, direct ? MOY_SCREEN_SLOT_DIRECT : 0, NULL);
}
bool card(int c) {
    for (int i = 0; i < 6; i++) {
        s_card[i] = (uint16_t)c;
    }
    return moy_view_card(&s_view, c < 0 ? NULL : s_card);
}
int shown(uint16_t *out) {              // the shown buffer, as the glass is seen
    const uint16_t *fb = s_fb[s_showing];
    for (int y = 0; y < GH; y++) {
        for (int x = 0; x < GW; x++) {
            out[y * GW + x] = s_rot == 90 ? fb[(GW - 1 - x) * GH + y]
                              : s_rot == 270 ? fb[x * GH + GH - 1 - y] : fb[y * GW + x];
        }
    }
    return s_showing;
}
void counts(int *out) { out[0] = s_reading, out[1] = s_early, out[2] = s_torn; }
void raw(int n, uint16_t *out) { memcpy(out, s_fb[n], sizeof s_fb[n]); }
"""

W, H, S, GW, GH = 4, 3, 2, 12, 8
OX, OY = (GW - W * S) // 2, (GH - H * S) // 2
CX, CY = (GW - 3) // 2, (GH - 2) // 2


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    d = tmp_path_factory.mktemp("view")
    (d / "sdkconfig.h").write_text("")
    (d / "esp_cache.h").write_text(
        "#define ESP_CACHE_MSYNC_FLAG_DIR_C2M 1\n#define ESP_CACHE_MSYNC_FLAG_UNALIGNED 2\n"
        "static inline int esp_cache_msync(void *p, __SIZE_TYPE__ n, int f) "
        "{ (void)p, (void)n, (void)f; return 0; }\n")
    (d / "h.c").write_text(HARNESS)
    out = d / "view.so"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-DMOY_GAME_STARTS", "-shared", "-fPIC",
                    "-I", str(d), "-I", str(NATIVE / "moy_kernel"), "-I", str(NATIVE / "p4/moy_dsi"), "-I", str(NATIVE / "moy_glass"),
                    "-o", str(out), str(d / "h.c")], check=True)
    so = ctypes.CDLL(str(out))
    for name in ("up", "frame", "card", "off"):
        getattr(so, name).restype = ctypes.c_bool
    return so


def glass(lib):
    px = (ctypes.c_uint16 * (GW * GH))()
    return lib.shown(px), list(px)


AT = ((2, 1, 32), (3, 2, 24), (1, 0, 40))       # no pad, one beside, on top


def picture(c, dim=False, card=None, at=AT[0], held=None):
    """The glass with the game's picture `c` on it, and a card; the picture
    taken from the one `held` at another place."""
    out = [0x0BBB] * (GW * GH)
    ox, oy, s = at
    w, h = W * s // 16, H * s // 16
    was = held or at
    ow, oh = W * was[2] // 16, H * was[2] // 16
    for y in range(h):
        for x in range(w):
            sx, sy = x * ow // w * 16 // was[2], y * oh // h * 16 // was[2]
            v = (c + (sy * W + sx) * 0x0842) & 0xFFFF
            out[(oy + y) * GW + ox + x] = (v >> 1) & 0x7BEF if dim else v
    if card is not None:
        for y in range(2):
            for x in range(3):
                out[(CY + y) * GW + CX + x] = card
    return out


def counts(lib):
    n = (ctypes.c_int * 3)()
    lib.counts(n)
    return list(n)


@pytest.mark.parametrize("rot", [0, 90, 270])
def test_a_frame_is_read_where_it_lies_and_is_the_game_s_again_before_the_panel(lib, rot):
    assert lib.up(rot)
    for c in range(5):
        assert lib.frame(1, c)
        assert glass(lib)[1] == picture(c)      # the game drew over its own at once
    assert counts(lib) == [5, 0, 0]
    assert lib.frame(0, 77)                     # an indexed one: from its colours
    assert glass(lib)[1] == picture(77)
    assert counts(lib) == [5, 0, 0]


@pytest.mark.parametrize("rot", [0, 90, 270])
def test_a_pause_shows_the_last_picture_under_its_card_and_then_as_it_was(lib, rot):
    assert lib.up(rot)
    for c in range(3):
        assert lib.frame(1, 100 + c)
    held = glass(lib)[0]
    was, now = (ctypes.c_uint16 * (GW * GH))(), (ctypes.c_uint16 * (GW * GH))()
    lib.raw(held, was)
    for c in range(5):
        assert lib.card(200 + c)
        at, px = glass(lib)
        assert at != held and px == picture(102, dim=True, card=200 + c)
        lib.raw(held, now)
        assert list(now) == list(was)
    assert lib.card(-1)
    assert glass(lib)[1] == picture(102)
    for c in range(4):                          # and every buffer is whole again
        assert lib.frame(1, 300 + c)
        assert glass(lib)[1] == picture(300 + c)
    assert counts(lib)[1:] == [0, 0]


@pytest.mark.parametrize("rot", [0, 90, 270])
def test_the_game_takes_the_place_that_leaves_the_pad_its_room(lib, rot):
    assert lib.up(rot)
    c = 0
    for on, top, at in ((0, 0, AT[0]), (1, 0, AT[1]), (1, 1, AT[2]), (0, 1, AT[0]), (1, 0, AT[1])):
        assert lib.pad(on, top) == at[2], "the slot's copies follow the glass"
        for _ in range(4):                      # every buffer, nothing left of the place before
            c += 1
            assert lib.frame(1, c)
            assert glass(lib)[1] == picture(c, at=at)


def test_the_card_moves_the_pad_and_the_held_picture_with_it(lib):
    """The picture under the card stands where the game goes on."""
    assert lib.up(0) and lib.pad(1, 0) == 24
    for c in range(3):
        assert lib.frame(1, c)
    assert lib.card(5) and glass(lib)[1] == picture(2, dim=True, card=5, at=AT[1])
    lib.pad(1, 1)
    for c in (6, 7, 8):
        assert lib.card(c)
        assert glass(lib)[1] == picture(2, dim=True, card=c, at=AT[2], held=AT[1])
    lib.pad(1, 0)
    assert lib.card(9) and glass(lib)[1] == picture(2, dim=True, card=9, at=AT[1])
    lib.pad(1, 1)
    assert lib.card(-1) and glass(lib)[1] == picture(2, at=AT[2], held=AT[1])
    for c in range(20, 24):
        assert lib.frame(1, c) and glass(lib)[1] == picture(c, at=AT[2])


@pytest.mark.parametrize("rot", [90, 270])
def test_a_turned_glass_moves_it_too(lib, rot):
    assert lib.up(rot)
    for c in range(3):
        assert lib.frame(1, c)
    lib.pad(1, 1)
    assert lib.card(-1)
    px, none = glass(lib)[1], picture(0, at=AT[2])
    assert [v == 0x0BBB for v in px] == [v == 0x0BBB for v in none], "at its new place"


@pytest.mark.parametrize("which", range(3))
@pytest.mark.parametrize("place", [(5, 1, 32), (2, 3, 32), (0, 0, 49), (-1, 0, 16), (0, 0, 8)])
def test_a_place_off_the_glass_starts_nothing(lib, which, place):
    assert lib.off(which, *place)


def test_a_pause_before_the_first_picture_shows_the_card(lib):
    assert lib.up(0)
    for c in (1, 2, 3):
        assert lib.card(c)
        px = glass(lib)[1]
        assert px[CY * GW + CX] == c and px[0] == 0x0BBB
    assert lib.card(-1) and lib.frame(1, 9)
    assert glass(lib)[1] == picture(9)


@pytest.mark.parametrize("rot", [0, 90, 270])
def test_a_press_between_two_pictures_lights_its_button_on_the_one_shown(lib, rot):
    """The face is put into the shown buffer, which stays the one shown, and
    every buffer has it from its next picture."""
    assert lib.up(rot)
    lib.face(1, 0)
    assert lib.frame(1, 1)
    n, was = glass(lib)
    assert was[0] == was[GW + 1] == 0x0222
    lib.press(1, 0)
    lib.light()
    m, now = glass(lib)
    lit = [i for i in range(GW * GH) if now[i] != was[i]]
    assert m == n and lit == [0, 1, GW, GW + 1] and now[0] == 0x0111
    for c in range(2, 6):
        assert lib.frame(1, c)
        assert glass(lib)[1][0] == 0x0111


def test_outlines_light_where_they_stand_and_moved_ones_wait_for_a_picture(lib):
    assert lib.up(0)
    lib.face(1, 1)
    assert lib.frame(1, 1)
    was = glass(lib)[1]
    assert 0x0333 in was and 0x0444 not in was
    lib.press(1, 0)
    lib.light()
    now = glass(lib)[1]
    assert 0x0333 not in now and now.count(0x0444) > was.count(0x0333), "hot, and wider"
    assert all(n == 0x0444 for n, p in zip(now, was) if p == 0x0333)
    lib.press(0, 0)
    lib.light()
    assert glass(lib)[1] == now, "let go: the game's picture comes first"
    assert lib.frame(1, 1)
    assert glass(lib)[1] == was
    lib.press(1, 1)
    lib.light()
    assert glass(lib)[1] == was, "it moved: so does this"


def test_nothing_is_lit_under_the_pause_card_or_before_a_picture(lib):
    assert lib.up(0)
    lib.face(1, 0)
    lib.light()                             # no buffer is shown yet
    assert lib.frame(1, 1) and lib.card(0x0777)
    was = glass(lib)
    lib.press(1, 0)
    lib.light()
    assert glass(lib) == was


def test_a_pad_that_comes_waits_for_the_picture_at_its_new_place(lib):
    """The game stands elsewhere beside a pad: its buttons are not drawn into
    the picture that still has it where it was."""
    assert lib.up(0)
    assert lib.frame(1, 1)
    was = glass(lib)
    lib.pad(1, 0)
    lib.press(1, 0)
    lib.light()
    assert glass(lib) == was
    assert lib.frame(1, 2)
    now = glass(lib)[1]
    assert now[0] == now[GW + 1] == 0x0111
    lib.press(0, 0)
    lib.light()
    assert glass(lib)[1][0] == 0x0222, "and from then on at once"
