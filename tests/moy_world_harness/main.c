// The 2D world's core (native/moy_world/moy_world.c) with no VM: a run of
// random calls from a seed, handles kept past their actors and every kind of
// field among them, a digest printed every 50 ticks. tests/test_world2d_core.py
// builds it plain and with the sanitizers and compares what they print.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "moy_world.h"

static uint32_t s_rnd;

static int rnd(int n) {
    s_rnd = s_rnd * 1664525u + 1013904223u;
    return (int)((s_rnd >> 8) % (uint32_t)n);
}

static moy_wval_t num(int i) { return (moy_wval_t){ .t = MOY_WV_INT, .i = i }; }
static moy_wval_t yes(void) { return (moy_wval_t){ .t = MOY_WV_BOOL, .i = 1 }; }
static moy_wval_t text(const char *s) { return (moy_wval_t){ .t = MOY_WV_TEXT, .s = s }; }

static void kind(moy_world_t *w, const char *name, const char *body, bool solid, int bw, int bh,
                 const char *leave, int life, const char *group, int layer) {
    int k = moy_world_kind(w, name);
    moy_wval_t v;
    v = text(body), moy_world_kind_set(w, k, "body", &v);
    v = num(bw), moy_world_kind_set(w, k, "w", &v);
    v = num(bh), moy_world_kind_set(w, k, "h", &v);
    v = num(layer), moy_world_kind_set(w, k, "layer", &v);
    v = num(k), moy_world_kind_set(w, k, "tile", &v);
    v = num(1 + k % 3), moy_world_kind_set(w, k, "tw", &v);
    if (solid) {
        v = yes(), moy_world_kind_set(w, k, "solid", &v);
    }
    if (leave != NULL) {
        v = text(leave), moy_world_kind_set(w, k, "leave", &v);
    }
    if (life != 0) {
        v = num(life), moy_world_kind_set(w, k, "life", &v);
    }
    if (group != NULL) {
        v = text(group), moy_world_kind_set(w, k, "groups", &v);
    }
    if (moy_world_kind_done(w, k) != 0) {
        printf("refused: %s\n", moy_world_error(w));
        exit(1);
    }
}

static const char *const NAMES[] = { "hero", "crate", "coin", "bat", "lift", "things", "nobody" };

#define KEPT 64

static void run(uint32_t seed, int ticks, bool side, bool map, int cap, int events) {
    s_rnd = seed;
    moy_world_cfg_t cfg = { .actors = cap, .events = events, .side = side, .w = 160, .h = 120 };
    moy_world_t *w = moy_world_new(&cfg);
    if (w == NULL) {
        printf("no world\n");
        exit(1);
    }
    kind(w, "hero", "character", false, 8, 14, NULL, 0, "things", 1);
    kind(w, "crate", "character", true, 16, 16, "event", 0, NULL, 0);
    kind(w, "coin", "area", false, 6, 6, "remove", 2, "things", -2);
    kind(w, "bat", "character", false, 40, 3, "event", 0, "things", 7);
    kind(w, "lift", "character", true, 24, 8, NULL, 0, NULL, 0);
    static const struct { const char *who, *event, *filter; } ON[] = {
        { "hero", "touch", "coin" }, { "things", "touch", NULL }, { NULL, "touch", "crate" },
        { "bat", "touch", "things" }, { "crate", "leave", NULL }, { "bat", "leave", NULL },
        { NULL, "press", "a" }, { "hero", "press", "left" }, { "coin", "start", NULL },
        { NULL, "start", NULL }, { "hero", "timer", "t1" }, { NULL, "timer", "t2" },
        { "hero", "land", NULL }, { "things", "bump", "left" }, { "crate", "bump", NULL }, { NULL, "bump", "down" },
        { "hero", "untouch", "coin" }, { "crate", "untouch", NULL }, { "coin", "receive", "m1" },
        { NULL, "receive", "m1" }, { "things", "receive", "m2" },
    };
    int handlers = (int)(sizeof ON / sizeof *ON);
    for (int i = 0; i < handlers; i++) {
        if (moy_world_on(w, ON[i].who, ON[i].event, ON[i].filter) != i) {
            printf("refused: %s\n", moy_world_error(w));
            exit(1);
        }
    }
    int cw = 20, ch = 15;
    uint8_t *cells = calloc(1, (size_t)(cw * ch));
    uint8_t *flags = calloc(1, 512);
    flags[1] = 1;
    for (int i = 0; i < cw * ch; i++) {
        cells[i] = (uint8_t)(i / cw == ch - 1 || rnd(8) == 0 ? 2 : 0);
    }
    moy_actor_t kept[KEPT] = { 0 };
    int16_t *rows = malloc(sizeof(int16_t) * 4u * 7u);
    uint32_t said = 0;
    for (int t = 1; t <= ticks; t++) {
        moy_world_begin(w, (t / 100) % 2 ? 30 : 60);
        for (int n = rnd(8); n > 0; n--) {
            int i = rnd(KEPT);
            moy_actor_t a = kept[i];
            int s = moy_world_slot(w, a);
            moy_wval_t v = num(rnd(600) - 300);
            switch (rnd(18)) {
                case 0: case 1: case 2: case 3:
                    kept[i] = moy_world_spawn(w, NAMES[rnd(5)], (rnd(200) - 20) * 256 + rnd(256),
                                              (rnd(160) - 20) * 256 + rnd(256));
                    break;
                case 4: moy_world_remove(w, a); break;
                case 5: case 6: case 7:
                    if (s >= 0) {
                        moy_world_set(w, s, rnd(MOY_WF_COUNT), &v);
                    }
                    break;
                case 8: moy_world_move(w, a, (rnd(60) - 30) * 256, (rnd(60) - 30) * 256); break;
                case 9: moy_world_turn(w, a, rnd(2000) - 1000); moy_world_forward(w, a, rnd(4000)); break;
                case 10: moy_world_face(w, a, kept[rnd(KEPT)]); break;
                case 11: moy_world_timer(w, a, rnd(4) == 0, (float)rnd(100) / 64.0f,
                                         rnd(2) ? "t1" : "t2", rnd(2) != 0); break;
                case 12: {
                    bool walled;
                    int32_t top;
                    moy_actor_t who;
                    said += moy_world_cast(w, rnd(40000), rnd(40000), rnd(100000) - 50000, rnd(100000) - 50000, &walled);
                    said += (uint32_t)moy_world_solid(w, rnd(50000) - 5000, rnd(40000) - 5000, a, rnd(2) ? "lift" : NULL, &who);
                    said += who + (uint32_t)walled + (uint32_t)moy_world_roof(w, rnd(50000) - 5000, rnd(40000) - 5000, &top);
                    static const char *const WORDS[] = { "", "hi", "a longer thing to say", "\xc3\xa9\xe2\x82\xac\xe2\x82\xac\xe2\x82\xac\xe2\x82\xac\xe2\x82\xac\xe2\x82\xac\xe2\x82\xac" };
                    static const char *const TURNS[] = { "none", "all", "left-right" };
                    moy_wval_t word = { .t = MOY_WV_TEXT, .s = WORDS[rnd(4)] }, rot = { .t = MOY_WV_TEXT, .s = TURNS[rnd(3)] };
                    if (s >= 0) {
                        moy_world_set(w, s, MOY_WF_SAY, &word);
                        moy_world_set(w, s, MOY_WF_ROT, &rot);
                    }
                    break;
                }
                case 13: {
                    moy_actor_t o = 0;
                    moy_world_touching(w, a, NAMES[rnd(7)], &o);
                    moy_world_nearest(w, a, NAMES[rnd(7)], rnd(50000), &o);
                    said += o;
                    break;
                }
                case 14: {
                    moy_walk_t k;
                    if (moy_world_walk_within(w, &k, a, rnd(20000), NAMES[rnd(7)]) == 0) {
                        for (moy_actor_t o; (o = moy_world_walk_next(w, &k)) != 0; ) {
                            said += o;
                            if (rnd(9) == 0) {
                                moy_world_remove(w, o);
                            }
                        }
                    }
                    break;
                }
                case 15: moy_world_send(w, rnd(3) == 0 ? "m1" : rnd(2) ? "m2" : "m3"); break;
                case 16: said += (uint32_t)moy_world_on_floor(w, a); break;
                default: cells[rnd(cw * ch)] = (uint8_t)rnd(3); break;
            }
        }
        if (rnd(400) == 0) {
            moy_world_reset(w);
        }
        moy_world_level(w, map ? cells : NULL, cw, ch, flags);
        moy_world_press(w, rnd(4), (uint32_t)rnd(64));
        moy_world_step(w);
        moy_world_call_t c;
        while (moy_world_next(w, &c)) {
            char line[60];
            moy_world_line(w, &c, line, sizeof line);
            said = said * 31u + (uint32_t)c.handler + c.self + c.other;
            if (rnd(12) == 0) {
                moy_world_remove(w, rnd(2) ? c.self : c.other);
            } else if (rnd(6) == 0) {
                kept[rnd(KEPT)] = moy_world_spawn(w, NAMES[rnd(5)], rnd(40000), rnd(30000));
            }
        }
        moy_world_draw_t at = { 0 };
        int scale, n;
        while ((n = moy_world_draw(w, &at, rows, 7, &scale)) != 0) {
            if (n < 0) {
                static uint8_t sheet[128 * 256], *pix;
                moy_world_look_t k;
                int pw, ph, room = 0;
                moy_world_look(w, &at, &k);
                while (k.say == NULL && (n = moy_world_turned(&k, sheet, pix, room, &pw, &ph)) > 0) {
                    pix = realloc(pix, (size_t)n);      // to the byte: ASan sees one past
                    room = n;
                }
                said = said * 31u + (uint32_t)(k.say != NULL ? (int)strlen(k.say) + k.x : pw * ph + k.deg);
                free(pix);
                pix = NULL;
                continue;
            }
            said = said * 31u + (uint32_t)(rows[4 * n - 3] + n * scale);
        }
        if (t % 50 == 0) {
            printf("%d %08x %08x\n", t, (unsigned)moy_world_digest(w), (unsigned)said);
        }
    }
    moy_world_stats_t st;
    moy_world_stats(w, &st);
    fprintf(stderr, "seed %u: %u ticks, %u calls, %u unheard, %u dropped, %u live, %d slots\n", (unsigned)seed,
            (unsigned)st.ticks, (unsigned)st.delivered, (unsigned)st.unheard, (unsigned)st.dropped,
            (unsigned)st.live, moy_world_top(w));
    moy_world_free(w);
    free(cells);
    free(flags);
    free(rows);
}

int main(int argc, char **argv) {
    for (int i = 1; i < argc; i++) {
        uint32_t s = (uint32_t)strtoul(argv[i], NULL, 10);
        run(s, 3000, s % 2, s % 3, s % 5 == 0 ? 6 : 48, s % 4 == 0 ? 4 : 64);
    }
    return 0;
}
