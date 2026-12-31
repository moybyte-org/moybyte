// moy_game_boot: a start that runs one game with no Python VM, its L2 cache at
// 512 KB (moy_l2.h). app_main asks here before it makes the VM's task: a
// game's start has a task of its own in place of it, and ends in a restart
// into the console.
//
// IN: the console writes the launch file (moy_game_file.h) and restarts
// through moy_game_go, which leaves the record in LP memory (moy_game_back.h).
// OUT: the record says how the game ended, and the console starts as after a
// VM stop (moy_kernel.h's RETURN), on the place the file's resume record
// names.
//
// THE PAUSE CARD (moy_game_card.h) holds the game where the console's would:
// the console's key (moy_game_in.h), Esc, pause on the touch pad, a press
// beside the game, or a finger held on the glass where no pad shows. What it sets, the volume, the
// light and where the stick stands, goes into the record, and the console
// takes it over.

#include "moy_platform.h"

#include "moy_l2.h"

#ifdef MOY_GAME_STARTS
#include <stdio.h>
#include <string.h>
#include "esp_attr.h"
#include "esp_heap_caps.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/idf_additions.h"
#include "py/mpstate.h"
#include "py/mpthread.h"
#include "moy_kernel.h"
#include "moy_kernel_int.h"
#include "moy_log.h"
#include "moy_kmem.h"
#include "moy_tasks.h"
#include "moy_vmq.h"
#include "moy_boot.h"
#include "moy_game_back.h"
#include "moy_game_card.h"
#include "moy_game_file.h"
#include "moy_game_in.h"
#include "moy_game_view.h"
#include "moy_screen_slot.h"
#include "../moy_audio/moy_aud.h"
#include "../moy_audio/moy_audio_snd.h"
#include "../moy_elf/moy_os.h"
#include "../moy_gfx/moy_scr.h"
#include "../moy_input/moy_ble.h"
#include "../moy_input/moy_drivers.h"
#include "../moy_input/moy_hid.h"
#include "../moy_input/moy_input.h"
#include "../moy_input/moy_tpad.h"
#include "../moy_play/moy_play.h"
#include "../moy_ppa/moy_ppa.h"
#include "lib/uzlib/uzlib.h"
#include "../moy_store/moy_fs.h"
#include "../moy_store/moy_save.h"
#include "../moy_usb/moy_usb.h"

#define GAME_PID 2u
#define HOLD_US 1000000             // a finger this long on a glass with no pad pauses
#define KEYED_US 500000             // a key this long after the last finger hides the pad
#define FRAME_MS 17u
#define SAVE_US 1000000             // its pmem, while it plays
#define SAY_US 10000000             // the figures' line
#define BLIND_US 5000000            // with no picture shown it ends

void moy_buf_free(moy_buf_t *b);
void *moy_kvol_lfs(void);
int moy_store_card_up(const char **what);
#pragma weak moy_store_card_up
int moy_elf_game_k(const char *path, uint32_t flags, uint32_t pid, const char *id, int w, int h,
                   const void *data, size_t n, const char *dir, const char *writable, size_t wn,
                   int snd, char *err, size_t errlen);
extern TaskHandle_t mp_main_task_handle;
void moy_dsi_kbacklight(int level);
uint32_t moy_dsi_krefreshes(void);
bool moy_kernel_light_keep(int level);
bool moy_kernel_volume_keep(int level);

// -- the record ----------------------------------------------------------------

#define BACK_MAGIC 0x4b434247u      // "GBCK"
static RTC_NOINIT_ATTR moy_game_back_t s_rec;
static moy_game_back_t s_found;
static bool s_read;

static uint32_t rec_sum(const moy_game_back_t *b) {
    return moy_game_file_crc((const uint8_t *)b + 8, sizeof *b - 8);
}

static void back_clear(void) {
    memset((void *)&s_rec, 0, sizeof s_rec);
}

const moy_game_back_t *moy_game_back(void) {
    if (!s_read) {
        s_read = true;
        esp_reset_reason_t why = esp_reset_reason();
        moy_game_back_t b = s_rec;
        if (why != ESP_RST_POWERON && why != ESP_RST_BROWNOUT && b.magic == BACK_MAGIC
            && b.sum == rec_sum(&b)) {
            b.err[sizeof b.err - 1] = 0;
            s_found = b;
        }
        if (!moy_l2_is_game()) {
            back_clear();
        }
    }
    return &s_found;
}

static void back_write(const moy_game_back_t *b) {
    moy_game_back_t x = *b;
    x.magic = BACK_MAGIC;
    x.sum = rec_sum(&x);
    s_rec = x;
}

void moy_game_go(int light, uint32_t n, uint32_t crc) {
    // A restart before an update proved itself is the bootloader's word to go
    // back to the old one.
    if (moy_kernel_unconfirmed()) {
        return;
    }
    moy_game_back_t b;
    memset(&b, 0, sizeof b);
    b.state = MOY_BACK_ASKED;
    b.light = (uint8_t)(light < 1 ? 1 : light > 255 ? 255 : light);
    b.file_n = n;
    b.file_crc = crc;
    b.left_ms = (uint32_t)(moy_now_us() / 1000);
    moy_save_wait(NULL);
    back_write(&b);
    moy_l2_ask_game();
    esp_restart();
}

bool moy_game_returning(void) {
    return !moy_l2_is_game() && moy_game_back()->state != MOY_BACK_NONE;
}

// -- the launch file -----------------------------------------------------------

static moy_buf_t s_buf;
static moy_game_file_t s_file;
static const char *s_bad = "its launch file: not read";

// The stream of the packed file `b`, `size` bytes, the unpacker's own state behind it, or NULL:
// the game's for its whole start, the console's until `shown` has what it shows.
static uint8_t *unpacked(const uint8_t *b, size_t n, size_t size) {
    size_t at = (size + 7u) & ~(size_t)7u;
    const size_t all = at + sizeof(uzlib_uncomp_t);
    uint8_t *raw = !size ? NULL
                   : moy_l2_is_game() ? moy_kalloc(all, MOY_LIFE_BOARD, MOY_KMEM_PSRAM)
                   : moy_kalloc(all, MOY_LIFE_BRIEF, MOY_KMEM_PSRAM);
    if (raw == NULL) {
        return NULL;
    }
    uzlib_uncomp_t *d = (void *)(raw + at);
    memset(d, 0, sizeof *d);
    uzlib_uncompress_init(d, NULL, 0);
    d->source = b + 8;
    d->source_limit = b + n;
    d->dest_start = d->dest = raw;
    d->dest_limit = raw + size;
    if (uzlib_uncompress(d) >= 0 && d->dest == raw + size) {
        return raw;
    }
    moy_kfree(raw);
    return NULL;
}

// The console's start from a game's shows its name and cover once and lands where its resume
// record says: these three parts alone, in the kernel's pool until the first picture stands
// (`moy_game_screen`). The rest, most of it the touch pad's and the card's pictures, is the game's.
static uint8_t *s_shown;

static void shown(void) {
    static const uint8_t part[] = { MOY_GF_ART, MOY_GF_TITLE, MOY_GF_RESUME };
    size_t n = 0u, at = 0u;
    for (uint32_t i = 0; i < sizeof part; i++) {
        n += s_file.len[part[i]];
    }
    moy_game_file_t f;
    memset(&f, 0, sizeof f);
    s_shown = n ? moy_kpool_alloc(n) : NULL;
    for (uint32_t i = 0; s_shown != NULL && i < sizeof part; i++) {
        const uint32_t k = s_file.len[part[i]];
        if (k != 0u && s_file.part[part[i]] != NULL) {
            memcpy(s_shown + at, s_file.part[part[i]], k);
            f.part[part[i]] = s_shown + at;
            f.len[part[i]] = k;
            at += k;
        }
    }
    s_file = f;
}

// The file the record names, read and checked once: NULL, or what is wrong.
static const char *file_read(void) {
    static bool done;
    if (!done) {
        done = true;
        const moy_game_back_t *b = moy_game_back();
        if (b->state == MOY_BACK_NONE) {
            s_bad = "nobody asked for it";
        } else if (moy_kvol_lfs() == NULL
                   || moy_fs_read_file(MOY_GAME_FILE_PATH, MOY_GAME_FILE_MAX, &s_buf) != 0) {
            s_bad = "its launch file is not there";
        } else if (s_buf.n != b->file_n) {
            s_bad = "its launch file: its size";
        } else {
            size_t n = moy_game_file_size(s_buf.p, s_buf.n);
            uint8_t *raw = unpacked((const uint8_t *)s_buf.p, s_buf.n, n);
            moy_buf_free(&s_buf);
            s_bad = raw == NULL ? "its launch file: its stream"
                    : moy_game_file_read(raw, n, b->file_crc, &s_file);
            if (s_bad == NULL && b->again > 0) {
                moy_game_file_again(raw, &s_file);
            }
            if (!moy_l2_is_game()) {
                if (s_bad == NULL) {
                    shown();
                }
                moy_kfree(raw);
            }
        }
    }
    return s_bad;
}

// -- the quiet screen ------------------------------------------------------------

typedef struct {
    const uint16_t *pal;
    const char *title;
    const uint8_t *art;
    int aw, ah, size;
} quiet_t;

static void quiet_paint(moy_scr_t *s, const void *ctx) {
    const quiet_t *q = ctx;
    moy_scr_fill(s, 0, 0, s->w, s->h, q->pal[0]);
    int gap = q->size, top = (s->h - q->ah - (q->ah ? gap : 0) - q->size) / 2;
    int ax = (s->w - q->aw) / 2;
    for (int y = top < s->y0 ? s->y0 : top; y < top + q->ah && y < s->y1; y++) {
        memcpy(s->px + (size_t)(y - s->y0) * (size_t)s->stride + ax,
               q->art + (size_t)(y - top) * (size_t)q->aw * 2u, (size_t)q->aw * 2u);
    }
    size_t n = strlen(q->title);
    int wide = moy_scr_width(MOY_SCR_BOLD, q->size, q->title, n);
    int base = top + q->ah + (q->ah ? gap : 0) + moy_scr_cap(MOY_SCR_BOLD, q->size);
    moy_scr_text(s, MOY_SCR_BOLD, q->size, wide < s->w ? (s->w - wide) / 2 : 0, base, q->title, n,
                 q->pal[1]);
}

bool moy_game_screen(uint16_t *fb) {
    if (file_read() != NULL) {
        return false;
    }
    moy_rgeom_t g;
    moy_k_geom(&g);
    moy_scr_t s;
    memset(&s, 0, sizeof s);
    s.fb = fb;
    s.fb_w = g.fb_w;
    s.w = g.w;
    s.h = g.h;
    s.rot = g.rot;
    s.swap = g.swap;
    if (g.rot != 0) {
        s.band = g.band;
        s.band_rows = g.band_rows;
    }
    s.scratch = g.scratch;
    s.scratch_n = g.scratch_n;
    const uint8_t *a = s_file.part[MOY_GF_ART];
    const uint16_t *pal = moy_k_splash_pal();       // none kept yet: Moy Day's
    quiet_t q = { pal != NULL ? pal : moy_splash_day, moy_game_file_str(&s_file, MOY_GF_TITLE), NULL, 0, 0,
                  g.h / 20 };
    if (a != NULL) {
        q.aw = a[0] | a[1] << 8;
        q.ah = a[2] | a[3] << 8;
        q.art = a + 4;
    }
    (void)moy_scr_draw(&s, quiet_paint, &q);
    if (s_shown != NULL) {
        memset(&s_file, 0, sizeof s_file);
        (void)moy_kpool_free(s_shown);
        s_shown = NULL;
    }
    return true;
}

// -- the game ---------------------------------------------------------------------

typedef struct {
    int sel;
    uint8_t level[MOY_CARD_IDS];
    uint16_t *px;
} card_t;

// What MOY_GAME_TEST_BUTTONS presses, one after the other.
typedef struct {
    int step, frame;
    uint32_t read;
    int x, y;                           // its finger
    uint32_t pad_src;
    moy_hidin_t pad;
} hand_t;

// What the game's task alone writes: a PSRAM block it makes, so a console's
// start keeps no internal SRAM for it.
typedef struct {
    moy_view_t view;
    card_t card;
    moy_game_in_t in;
    hand_t hand;
    int32_t cells[256];                 // its pmem
    uint16_t wire[64];
    moy_log_cursor_t log;
    char text[200], line[320];
} game_t;
static game_t *s_g;

static uint32_t s_at[8];            // ms of the way in: file, light, drivers, module, first picture
enum { AT_FILE, AT_LIGHT, AT_DRIVERS, AT_SOUND, AT_GAME, AT_PICTURE, AT_LEAVE };
static uint32_t s_scans;            // the panel's refreshes from the first picture to the leave

static void at(int i) {
    s_at[i] = (uint32_t)(moy_now_us() / 1000);
}

static void left(const char *what) {
    char x[48];
    snprintf(x, sizeof x, "stack=%u", (unsigned)uxTaskGetStackHighWaterMark(NULL));
    moy_kernel_heaps("GAMEBOOT", what, x);
}

// What a player plays with, started while the game loads: the touch panel's
// start alone is over a second. The task ends once they are up, its stack
// (internal: the radio's start reads NVS) given back.
static moy_touchdev_t *volatile s_touch;
static uint32_t s_touch_src;
static int s_glass_w, s_glass_h;

static void plug_task(void *arg) {
    (void)arg;
    moy_touchdev_t *t = NULL;
    moy_input_board_touch(&t, s_glass_w, s_glass_h);
    s_touch = t;
    moy_usb_console(1);
    (void)moy_ble_start();
    at(AT_DRIVERS);
    char x[24];
    snprintf(x, sizeof x, "stack=%u", (unsigned)uxTaskGetStackHighWaterMark(NULL));
    moy_kernel_heaps("GAMEBOOT", "drivers", x);
    moy_task_delete(MOY_TASK_GAMEPLUG, NULL);
}

// The console's input for a frame, with no VM: the drivers' passes taken into
// the kernel's table (moy_input.h), and its buttons the game's (moy_game_in.h).
typedef struct {
    uint32_t pressed;                   // the presses, the input table's bits
    bool pause;                         // the console's key, or a press that is the console's
    bool tap;                           // a finger down this frame, at (x, y) of the glass
    bool touched, keyed;                // what is played with
    int x, y;
} in_t;

// THE HAND of MOY_GAME_TEST_BUTTONS: a pad's reports (a button's bit, or the
// hat's place) and the keys', as a device's come off its driver, and a finger's place on
// the glass. Esc and Super each open the pause card, then close it.
enum { GLASS, WAY, PAD, HAT, KEY, SUPER };
enum { PRESS_FRAMES = 12, REST_FRAMES = 6 };
static const struct {
    uint8_t by, what;
} PRESSES[] = {
    { GLASS, MOY_TPAD_NONE },                           // the pad comes with a finger
    { WAY, 0 }, { WAY, 1 }, { WAY, 2 }, { WAY, 3 }, { GLASS, MOY_TPAD_A }, { GLASS, MOY_TPAD_B },
    { GLASS, MOY_TPAD_PILL }, { GLASS, MOY_TPAD_PILL + 1 }, { GLASS, MOY_TPAD_PILL + 2 },
    { GLASS, MOY_TPAD_PILL + 3 }, { GLASS, MOY_TPAD_PILL + 4 }, { GLASS, MOY_TPAD_START },
    { HAT, 6 }, { HAT, 2 }, { HAT, 0 }, { HAT, 4 }, { PAD, 0 }, { PAD, 1 }, { PAD, 3 },
    { PAD, 4 }, { PAD, 6 }, { PAD, 7 }, { PAD, 10 }, { PAD, 11 },
    { KEY, 0x50 }, { KEY, 0x4F }, { KEY, 0x52 }, { KEY, 0x51 }, { KEY, 0x1D }, { KEY, 0x1B },
    { KEY, 0x06 }, { KEY, 0x19 }, { KEY, 0x14 }, { KEY, 0x08 }, { KEY, 0x2B }, { KEY, 0x28 },
    { KEY, 0x29 }, { KEY, 0x29 }, { SUPER, 0 }, { SUPER, 0 },
};
#define PRESSED ((int)(sizeof PRESSES / sizeof PRESSES[0]))

// A place on the glass of control `g` alone, with room around it for the stick's way.
static void find(hand_t *a, const moy_view_t *v, int g) {
    int far = g == MOY_TPAD_STICK ? 70 : 6;
    a->x = v->ox + v->bw / 2;
    a->y = v->oy + v->bh / 2;
    for (int y = 0; g != MOY_TPAD_NONE && y < v->gh; y += 4) {
        for (int x = 0; x < v->gw; x += 4) {
            if (moy_tpad_at(x, y) == g && moy_tpad_also(x, y) == MOY_TPAD_NONE
                && moy_tpad_at(x - far, y) == g
                && moy_tpad_at(x + far, y) == g && moy_tpad_at(x, y - far) == g
                && moy_tpad_at(x, y + far) == g) {
                a->x = x;
                a->y = y;
                return;
            }
        }
    }
}

static void hand(in_t *in, const moy_view_t *v, moy_input_t *t, moy_hidin_t *keys) {
    hand_t *a = &s_g->hand;
    if (s_file.head->test != MOY_GAME_TEST_BUTTONS || v->shown < 60 || a->step >= PRESSED) {
        return;
    }
    int by = PRESSES[a->step].by, what = PRESSES[a->step].what, f = a->frame++;
    bool down = f < PRESS_FRAMES;
    if (a->pad_src == 0) {
        moy_hidin_init(&a->pad);
        moy_input_source(t, "testpad", 0, &a->pad_src);
    }
    if (f == 0) {
        a->read = 0;
        find(a, v, by == WAY ? MOY_TPAD_STICK : by == GLASS ? what : MOY_TPAD_NONE);
    } else {
        a->read |= s_g->in.held;        // the last frame's
    }
    if (by <= WAY) {
        int d = by == WAY && f > 0 ? 60 : 0;
        in->x = a->x + (what == 0 ? -d : what == 1 ? d : 0);
        in->y = a->y + (what == 2 ? -d : what == 3 ? d : 0);
        in->touched = down;
        moy_input_point(t, s_touch_src, in->x, in->y, down, f == 0, true);
    } else if (by <= HAT) {
        moy_hidrep_in_t r = { .has = MOY_HIDREP_HAS_PAD, .hat = MOY_HIDREP_HAT_NONE };
        r.pad = by == PAD && down ? 1u << what : 0u;
        r.hat = by == HAT && down ? (uint8_t)what : r.hat;
        moy_hidin_pad(&a->pad, 1, &r, MOY_HIDPAD_ANDROID);
    } else if (keys != NULL) {
        uint8_t k = (uint8_t)what;
        moy_hidin_keys(keys, 0xFFFE, by == SUPER && down ? 8 : 0, &k, by == KEY && down);
    }
    moy_hidin_frame(&a->pad, t, a->pad_src);
    if (f == PRESS_FRAMES + REST_FRAMES) {
        char line[64];
        snprintf(line, sizeof line, "GAMEBOOT press %d %d read=%04x", by, what, (unsigned)a->read);
        moy_kernel_say(line);
        a->frame = 0;
        a->step++;
    }
}

static void input(in_t *in, moy_view_t *v, bool card) {
    moy_touchdev_t *touch = s_touch;
    static int64_t down;
    moy_input_t *t = moy_input_kernel();
    uint32_t now = (uint32_t)(moy_now_us() / 1000);
    memset(in, 0, sizeof *in);
    moy_input_board_kick();
    if (moy_ble_up()) {
        moy_hid_frame(moy_ble_hid());
    }
    if (touch != NULL) {
        moy_touch_pt_t pt;
        moy_input_contact_t c[MOY_INPUT_CONTACTS];
        moy_touchdev_poll(touch, now, &pt);
        moy_input_point(t, s_touch_src, pt.x, pt.y, pt.down, pt.edge, touch->held.fresh);
        moy_input_contacts(t, s_touch_src, c, moy_touch_contacts(&touch->set, c));
        in->tap = pt.edge;
        in->touched = pt.down;
        in->x = pt.x;
        in->y = pt.y;
        if (!pt.down) {
            down = 0;
        } else if (down == 0) {
            down = moy_now_us();
        }
        in->pause = !v->pad_on && down > 0 && moy_now_us() - down >= HOLD_US;
        down = in->pause ? -1 : down;   // once a hold
    }
    moy_hidin_t *usb = moy_usb_hidin();
    hand(in, v, t, usb);
    if (usb != NULL) {
        moy_hidin_frame(usb, t, moy_usb_hidin_source());
        moy_usb_hidin_taken();
        uint32_t s;
        moy_hidin_t *pad;
        for (int k = 0; (pad = moy_usb_pad(k, &s)) != NULL; k++) {
            moy_hidin_frame(pad, t, s);
        }
    }
    moy_input_begin_frame(t, now);
    const moy_game_glass_t glass = { v->ox, v->oy, v->bw, v->bh, v->pad_on };
    moy_game_in_t *g = &s_g->in;
    moy_game_in_frame(g, t, now, card ? NULL : &glass);
    in->keyed = g->keys != 0;
    in->pressed = g->keys;
    in->pause |= g->pause;
}

static void save(void) {
    const char *path = moy_game_file_str(&s_file, MOY_GF_PMEM);
    if (path[0] && (moy_os_game_pmem(GAME_PID, s_g->cells) == 1)) {
        (void)moy_save_pmem(path, s_g->cells);
    }
}

// The system log's new lines on the serial port: there is no console to ask.
static void echo(void) {
    game_t *g = s_g;
    moy_log_rec_t r;
    for (int i = 0; i < 4 && moy_log_read(&g->log, &r, g->text, sizeof g->text - 1); i++) {
        size_t n = r.len < sizeof g->text - 1 ? r.len : sizeof g->text - 1;
        while (n > 0 && (uint8_t)g->text[n - 1] < 0x20u) {
            n--;
        }
        size_t k = moy_log_format(&r, g->text, n, g->line, sizeof g->line - 1);
        g->line[k < sizeof g->line ? k : sizeof g->line - 1] = 0;
        moy_kernel_say(g->line);
    }
}

// -- the pause card ---------------------------------------------------------------------

// A level's light, as runtime/shell/idle_ladder.py's Brightness steps it, and back.
static int light_of(int level) {
    return 255 * (level + 1) / 8;
}

static int level_of(int light) {
    int v = (light * 8 + 254) / 255 - 1;
    return v < 0 ? 0 : v > 7 ? 7 : v;
}

static bool card_up(card_t *c, const moy_view_t *v, const moy_game_file_head_t *h,
                    const moy_game_back_t *b) {
    const moy_card_head_t *k = v->card.head;
    c->px = moy_kalloc((size_t)k->w * (size_t)k->h * 2u, MOY_LIFE_BOARD, MOY_KMEM_PSRAM);
    c->level[MOY_CARD_VOLUME] = b->volume ? b->volume - 1u : h->volume;
    c->level[MOY_CARD_LIGHT] = b->bright ? b->bright - 1u : (uint8_t)level_of(b->light);
    c->level[MOY_CARD_PAD] = b->pad ? b->pad - 1u : (h->flags & MOY_GAME_FILE_TOP) != 0;
    return c->px != NULL && k->w <= v->gw && k->h <= v->gh;
}

// The keys a check presses on the card (moy_game_file.h), one a call: 0 for none due.
static uint32_t card_test(void) {
    enum { RIGHT = 2, DOWN = 8, A = 16 };
    static const uint8_t card[] = { DOWN, DOWN, RIGHT, DOWN, RIGHT, DOWN, A, DOWN, A };
    static const uint8_t again[] = { DOWN, A };
    static uint32_t calls;
    int test = s_file.head->test;
    uint32_t n = test == MOY_GAME_TEST_CARD ? sizeof card
                 : test == MOY_GAME_TEST_RESTART ? sizeof again : 0u;
    uint32_t i = calls / 10u;
    return i < n && calls++ % 10u == 9u ? (test == MOY_GAME_TEST_CARD ? card : again)[i] : 0u;
}

// The game held under its card until a row is chosen: MOY_CARD_RESUME, RESTART
// or QUIT. A level moved is set at once and written in the record.
static int card_hold(card_t *c, moy_view_t *v, moy_game_back_t *b) {
    int got = MOY_CARD_DRAW, x0, y0;
    uint32_t snd = moy_aud_focused();
    moy_aud_focus(0);
    save();
    c->sel = 0;
    moy_view_card_at(v, &x0, &y0);
    left("pause");
    while (got != MOY_CARD_RESUME && got != MOY_CARD_RESTART && got != MOY_CARD_QUIT) {
        if (got != MOY_CARD_SAME) {
            moy_card_draw(&v->card, c->px, c->sel, c->level);
            (void)moy_view_card(v, c->px);
        }
        moy_kernel_feed();
        vTaskDelay(pdMS_TO_TICKS(FRAME_MS));
        echo();
        in_t in;
        input(&in, v, true);
        in.pressed |= card_test();
        got = in.tap ? moy_card_tap(&v->card, in.x - x0, in.y - y0, &c->sel, c->level)
              : in.pause ? MOY_CARD_RESUME : moy_card_key(&v->card, in.pressed, &c->sel, c->level);
        if (got == MOY_CARD_VOLUME) {
            b->volume = c->level[got] + 1u;
            moy_aud_volume(c->level[got]);
            (void)moy_kernel_volume_keep(c->level[got]);
        } else if (got == MOY_CARD_LIGHT) {
            b->bright = c->level[got] + 1u;
            b->light = (uint8_t)light_of(c->level[got]);
            moy_dsi_kbacklight(b->light);
            (void)moy_kernel_light_keep(b->light);
        } else if (got == MOY_CARD_PAD) {
            b->pad = c->level[got] + 1u;
            moy_view_pad(v, v->pad_on, c->level[got] != 0);
        } else {
            continue;
        }
        back_write(b);
    }
    if (got == MOY_CARD_RESUME) {
        (void)moy_view_card(v, NULL);
        moy_aud_focus(snd);
    }
    return got;
}

// What a check asked for (moy_game_file.h), once it is due: MOY_CARD_QUIT to leave,
// MOY_CARD_RESUME for the pause card, MOY_CARD_SAME for nothing.
static int tested(int64_t now, int64_t first, const moy_game_back_t *b) {
    int test = s_file.head->test;
    if (test == MOY_GAME_TEST_BUTTONS) {
        return s_g->hand.step < PRESSED ? MOY_CARD_SAME : MOY_CARD_QUIT;
    }
    if (test == MOY_GAME_TEST_NONE || first == 0 || now - first < 2000000) {
        return MOY_CARD_SAME;
    }
    if (test == MOY_GAME_TEST_FAULT) {
        moy_kernel_test_crash(false, 0);
    }
    while (test == MOY_GAME_TEST_HANG) {
        vTaskDelay(1);
    }
    return test == MOY_GAME_TEST_CARD || (test == MOY_GAME_TEST_RESTART && b->again == 0)
           ? MOY_CARD_RESUME : MOY_CARD_QUIT;
}

// The game from its start to its end, into *b.
static void play(moy_game_back_t *b) {
    const moy_game_file_head_t *h = s_file.head;
    const char *what = "";
    if (moy_store_card_up != NULL) {
        (void)moy_store_card_up(&what);
    }
    if (!moy_ppa_k_init()) {
        snprintf(b->err, sizeof b->err, "no picture engine");
        return;
    }
    moy_view_t *v = &s_g->view;
    card_t *card = &s_g->card;
    if (!moy_view_up(v, GAME_PID, h->w, h->h, h->bezel, h->place)
        || !moy_card_read(&v->card, s_file.part[MOY_GF_CARD], s_file.len[MOY_GF_CARD])
        || !card_up(card, v, h, b)) {
        snprintf(b->err, sizeof b->err, "no room for its picture");
        return;
    }
    moy_view_pads(v, s_file.part[MOY_GF_BESIDE], s_file.len[MOY_GF_BESIDE],
                  s_file.part[MOY_GF_TOP], s_file.len[MOY_GF_TOP]);
    moy_view_pad(v, h->flags & MOY_GAME_FILE_PAD, card->level[MOY_CARD_PAD] != 0);
    s_glass_w = v->gw, s_glass_h = v->gh;
    moy_input_source(moy_input_kernel(), "touch", 0, &s_touch_src);
    moy_game_in_up(&s_g->in, moy_input_kernel(), h->buttons, v->pad_on);
    if (!moy_task_spawn(MOY_TASK_GAMEPLUG, plug_task, NULL, NULL)) {
        snprintf(b->err, sizeof b->err, "no room for its drivers");
        return;
    }
    moy_aud_volume(card->level[MOY_CARD_VOLUME]);
    int out = moy_aud_out_start(), snd = moy_audio_snd_open((uint32_t)h->ring);
    at(AT_SOUND);
    left(out == MOY_AUD_OUT_RUNNING ? "sound" : "no-sound");
    memcpy(s_g->wire, s_file.part[MOY_GF_WIRE], sizeof s_g->wire);
    if (moy_elf_game_k(moy_game_file_str(&s_file, MOY_GF_PATH),
                       h->flags & MOY_GAME_FILE_UNSIGNED ? MOY_OS_UNSIGNED : 0u, GAME_PID,
                       moy_game_file_str(&s_file, MOY_GF_ID), h->w, h->h,
                       s_file.part[MOY_GF_DATA], s_file.len[MOY_GF_DATA],
                       moy_game_file_str(&s_file, MOY_GF_DIR),
                       (const char *)s_file.part[MOY_GF_WRITABLE], s_file.len[MOY_GF_WRITABLE],
                       snd, b->err, sizeof b->err) != 0) {
        return;
    }
    at(AT_GAME);
    left("game");
    moy_screen_slot_glass(GAME_PID, v->s16);
    moy_screen_slot_lend(GAME_PID, 1);
    int32_t words[MOY_OS_FRAME_WORDS] = { 0 };
    words[MOY_OS_FRAME_IN_PLAYERS] = 1;
    uint32_t ms = 0, frames = 0, last_shown = 0, missed = 0, last_read = 0;
    const int64_t begun = moy_now_us();
    int64_t t = begun, saved = t, said = t, first = 0, touched = 0;
    bool leave = false, ended = false;      // ended: by itself, and not by the player
    int rc = 0, chose = MOY_CARD_QUIT;
    while (!leave) {
        moy_kernel_feed();
        in_t in;
        input(&in, v, false);
        int test = tested(moy_now_us(), first, b);
        leave = test == MOY_CARD_QUIT;
        in.pause |= test == MOY_CARD_RESUME;
        // The pad comes with a finger and goes with a key (TouchPad.used); its own
        // presses are keys too, until a while after the finger.
        bool top = card->level[MOY_CARD_PAD] != 0;
        touched = in.touched ? moy_now_us() : touched;
        if (in.touched ? !v->pad_on && moy_view_has_pad(v, top)
            : in.keyed && v->pad_on && moy_now_us() - touched > KEYED_US) {
            moy_view_pad(v, in.touched, top);
        }
        if (in.pause) {
            chose = card_hold(card, v, b);
            if (chose != MOY_CARD_RESUME) {
                break;
            }
            t = moy_now_us();           // as if no time passed
            continue;
        }
        int64_t now = moy_now_us();
        ms += (uint32_t)((now - t) / 1000);
        t += (now - t) / 1000 * 1000;
        moy_view_light(v);              // the wait for the game's picture is up to FRAME_MS
        rc = moy_os_game_frame(GAME_PID, s_g->in.held, s_g->in.pressed, ms, FRAME_MS * 1000u, words,
                               MOY_OS_FRAME_WORDS);
        if (rc < 0 || rc == MOY_OS_ENDED) {
            ended = true;
            break;
        }
        if (rc & MOY_SCREEN_SLOT_SENT) {
            moy_game_in_taken(&s_g->in);
            ms = 0;
        }
        if (rc & MOY_SCREEN_SLOT_SHOWN) {
            if (!moy_view_frame(v, rc, s_g->wire)) {
                missed++;
                if (v->shown == 0 && moy_now_us() - begun > BLIND_US) {
                    snprintf(b->err, sizeof b->err, "its picture could not be shown: %s", v->why);
                    break;
                }
            } else if (v->shown == 1) {
                first = moy_now_us();
                at(AT_PICTURE);
                s_scans = moy_dsi_krefreshes();
                left("picture");
            }
        }
        int32_t q[MOY_OS_SOUND_ROW * 8];
        (void)moy_os_game_sound(GAME_PID, q, 8);        // the verbs of a cart: not yet
        frames++;
        echo();
        now = moy_now_us();
        if (now - saved >= SAVE_US) {
            saved = now;
            save();
        }
        if (now - said >= SAY_US) {
            char *x = s_g->text;
            uint32_t c[5] = { 0 };
            int open = 0;
            (void)moy_aud_snd_counts(snd, c, &open);
            uint32_t n = v->shown - last_shown;
            snprintf(x, sizeof s_g->text, "shown=%u in %u ms read=%u us missed=%u %s loops=%u snd=%u,%u,%u,%u,%u pads=%u",
                     (unsigned)n, (unsigned)((now - said) / 1000),
                     (unsigned)(n ? (v->read_us - last_read) / n : 0u),
                     (unsigned)missed, missed ? v->why : "", (unsigned)frames, (unsigned)c[0], (unsigned)c[1],
                     (unsigned)c[2], (unsigned)c[3], (unsigned)c[4], (unsigned)moy_usb_pads());
            moy_kernel_heaps("GAMEBOOT", "plays", x);
            last_shown = v->shown;
            last_read = v->read_us;
            said = now;
        }
    }
    at(AT_LEAVE);
    s_scans = moy_dsi_krefreshes() - s_scans;
    save();
    moy_screen_slot_lend(GAME_PID, 0);
    int code = moy_os_game_stop(GAME_PID);
    moy_save_wait(NULL);
    b->code = code;
    b->end = MOY_PLAY_END_QUIT;
    if (ended && code != 0) {
        snprintf(b->err, sizeof b->err, "it stopped with %d", code);
    } else if (chose == MOY_CARD_RESTART) {
        b->state = MOY_BACK_ASKED;      // the same file again
        b->again++;
    }
}

// This task stands for the VM's where C asks for one: the store's calls push
// an nlr record on the VM's thread state and let its lock go around a wait,
// and a module's file calls are hops this task serves (moy_vmq.h, WITH NO VM).
static void vm_stands(void) {
    mp_main_task_handle = xTaskGetCurrentTaskHandle();      // the serial port's bytes wake it
    mp_thread_init(pxTaskGetStackStart(NULL), MOY_GAME_STACK);
    #if MICROPY_PY_THREAD_GIL
    mp_thread_mutex_init(&MP_STATE_VM(gil_mutex));
    #endif
    MP_THREAD_GIL_ENTER();
    moy_vmq_vm(false);
}

static void game_task(void *arg) {
    (void)arg;
    vm_stands();
    moy_game_back_t b = *moy_game_back();
    bool asked = b.state == MOY_BACK_ASKED;
    b.state = MOY_BACK_RUNS;
    b.end = MOY_PLAY_END_CRASH;
    b.err[0] = 0;
    if (asked) {
        back_write(&b);        // from here a crash is found as one
    }
    left("start");
    moy_kernel_game_up();
    const char *bad = asked ? file_read() : "nobody asked for it";
    at(AT_FILE);
    moy_kernel_game_light();
    at(AT_LIGHT);
    left("light");
    if (bad == NULL) {
        // a crash from here is the game's, and none of the console's in a row
        moy_kernel_arm(MOY_ROLE_GAME, moy_game_file_str(&s_file, MOY_GF_ID));
        moy_kernel_arm_pid(GAME_PID);
        moy_kernel_opened();
        play(&b);
    } else {
        snprintf(b.err, sizeof b.err, "%s", bad);
    }
    if (b.err[0]) {
        b.end = MOY_PLAY_END_CRASH;
    }
    left("end");
    echo();
    snprintf(s_g->line, sizeof s_g->line, "GAMEBOOT ends code=%d err=%s ms file=%u light=%u drivers=%u "
             "sound=%u game=%u picture=%u leave=%u now=%u refreshes=%u", (int)b.code, b.err,
             (unsigned)s_at[AT_FILE], (unsigned)s_at[AT_LIGHT], (unsigned)s_at[AT_DRIVERS],
             (unsigned)s_at[AT_SOUND], (unsigned)s_at[AT_GAME], (unsigned)s_at[AT_PICTURE],
             (unsigned)s_at[AT_LEAVE], (unsigned)(moy_now_us() / 1000), (unsigned)s_scans);
    moy_kernel_say(s_g->line);
    b.left_ms = (uint32_t)(moy_now_us() / 1000);
    if (b.state == MOY_BACK_ASKED && b.err[0] == 0) {
        moy_l2_ask_game();
    } else {
        b.state = MOY_BACK_DONE;
    }
    if (asked) {
        back_write(&b);
    } else {
        back_clear();
    }
    vTaskDelay(pdMS_TO_TICKS(20));          // the line out
    esp_restart();
}

bool moy_game_boot(void) {
    s_g = moy_kalloc(sizeof *s_g, MOY_LIFE_BOARD, MOY_KMEM_PSRAM);
    if (s_g == NULL) {
        return false;
    }
    memset(s_g, 0, sizeof *s_g);
    return moy_task_spawn(MOY_TASK_GAME, game_task, NULL, NULL);
}

const char *moy_game_resume(void) {
    return moy_game_returning() && file_read() == NULL
           ? moy_game_file_str(&s_file, MOY_GF_RESUME) : "";
}
#endif
