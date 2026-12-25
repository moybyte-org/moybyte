// main.py, call for call, in C. What a kind declares of its own there (hp, name,
// worth) is an array here by world_slot, and own_digest adds it to the world's
// digest as native/moy_world/moy_world.c's moy_world_mix does.

#include "moybyte/cart.h"

#define S(s) s, (uint32_t)(sizeof(s) - 1)
#define SLOTS 64            // the manifest's "actors"

enum { HERO_COIN, THINGS_TOUCH, CRATE_LEAVE, COIN_START, COIN_HOP, HERO_A, COIN_UNTOUCH, HERO_LAND,
       THINGS_BUMP, HERO_UNTOUCH, COIN_DOWN, STAGE_UP, STAGE_DROP };

static uint32_t seed = 5;
static int32_t t;
static world_actor_t heroes[3], list[SLOTS];
static float hp[SLOTS], worth[SLOTS];
static const char *name[SLOTS];

static int32_t die(int32_t n) {
    seed = (seed * 1103u + 12345u) & 0xFFFFFFu;
    return (int32_t)(seed >> 6) % n;
}

static world_actor_t hero(int32_t p, float hit) {
    world_actor_t a = world_spawn(S("hero"), (float)(20 + 40 * p), 10);
    world_set(a, WORLD_PLAYER, (float)p);
    hp[world_slot(a)] = hit;
    name[world_slot(a)] = "a";
    return a;
}

static world_actor_t coin(float x, float y) {
    world_actor_t a = world_spawn(S("coin"), x, y);
    worth[world_slot(a)] = 0.25f;
    return a;
}

static void add(world_actor_t a, int32_t field, float n) {
    world_set(a, field, world_get(a, field) + n);
}

void init(void) {
    world_kind(S("hero"), S("{\"tile\": 1, \"tw\": 2, \"w\": 8, \"h\": 14, \"groups\": [\"things\"]}"));
    world_kind(S("crate"), S("{\"tile\": 1, \"scale\": 2, \"w\": 16, \"h\": 16, \"solid\": true, \"leave\": \"event\","
                             " \"layer\": -1}"));
    world_kind(S("coin"), S("{\"tile\": 2, \"ox\": -1, \"body\": \"area\", \"life\": 1.5, \"groups\": [\"things\"],"
                            " \"leave\": \"remove\"}"));
    world_on(HERO_COIN, S("hero"), S("touch"), S("coin"));
    world_on(THINGS_TOUCH, S("things"), S("touch"), S(""));
    world_on(CRATE_LEAVE, S("crate"), S("leave"), S(""));
    world_on(COIN_START, S("coin"), S("start"), S(""));
    world_on(COIN_HOP, S("coin"), S("timer"), S("hop"));
    world_on(HERO_A, S("hero"), S("press"), S("a"));
    world_on(COIN_UNTOUCH, S("coin"), S("untouch"), S("hero"));
    world_on(HERO_LAND, S("hero"), S("land"), S(""));
    world_on(THINGS_BUMP, S("things"), S("bump"), S(""));
    world_on(HERO_UNTOUCH, S("hero"), S("untouch"), S("crate"));
    world_on(COIN_DOWN, S("coin"), S("receive"), S("down"));
    world_on(STAGE_UP, S(""), S("receive"), S("up"));
    world_on(STAGE_DROP, S(""), S("timer"), S("drop"));

    for (int32_t i = 0; i < 128 * 8; i++) moy_sset(i % 128, i / 128, i % 13);
    moy_fset(1, 0, 1);
    for (int32_t i = 0; i < 20 * 15; i++)
        if (i >= 20 * 14 || die(9) == 0) moy_mset(i % 20, i / 20, 1);
    for (int32_t p = 0; p < 3; p++) heroes[p] = hero(p, 3);
    world_every(WORLD_STAGE, 0.5f, S("drop"));
    world_load_scene(S("room"), list, sizeof list);     // a hero of its own flags, a crate, a bush, a coin
    hp[world_slot(list[0])] = 9;
    name[world_slot(list[0])] = "row";
    worth[world_slot(list[3])] = 0.25f;
    for (int32_t p = 0; p < 3; p++) heroes[p] = hero(p, 3);
    world_set(heroes[2], WORLD_GRAVITY, 412.5f);
    world_every(WORLD_STAGE, 0.5f, S("drop"));
}

// Python's loop asks as it goes, so `c`, which its body moves, is asked about
// where it is by then: the next hero after slot `last`.
static world_actor_t near_after(world_actor_t c, int32_t last) {
    world_actor_t in[8];
    int32_t n = world_within(c, S("hero"), 12, in, sizeof in);
    for (int32_t i = 0; i < n && i < 8; i++)
        if (world_slot(in[i]) > last) return in[i];
    return 0;
}

void update(float dt) {
    (void)dt;
    t++;
    if (die(3) == 0 && world_count(S("coin")) + world_count(S("crate")) < 40) {
        int32_t crate = die(6) == 0;
        float x = (float)die(150);
        x += (float)die(4) / 4;
        float y = (float)die(100);
        world_actor_t a = crate ? world_spawn(S("crate"), x, y) : coin(x, y);
        world_set(a, WORLD_VX, (float)(die(120) - 60));
    }
    for (int32_t i = 0; i < 3; i++) {
        world_actor_t h = heroes[i];
        int32_t live = world_get(h, WORLD_LIVE) != 0;
        if (live && die(8) == 0) {
            world_set(h, WORLD_VX, (float)(die(160) - 80));
            add(h, WORLD_TURN, 7);
            world_forward(h, 1.5f);
        }
        world_actor_t near = live ? world_nearest(h, S("coin"), 40) : 0;
        if (near) world_face(h, near);
    }
    int32_t n = world_each(S("coin"), list, sizeof list);
    for (int32_t i = 0; i < n; i++) {
        world_actor_t c = list[i];
        int32_t s = world_slot(c);
        worth[s] += 0.25f;
        for (world_actor_t h = near_after(c, -1); h != 0; h = near_after(c, world_slot(h)))
            world_move(c, 1, -0.5f);
        if (worth[s] > 12) world_remove(c);
    }
    if (t % 50 == 0) world_remove(heroes[die(3)]);
    for (int32_t i = 0; i < 3; i++)
        if (world_get(heroes[i], WORLD_LIVE) == 0) heroes[i] = hero(i, 4);
    if (t % 170 == 0) {
        world_pause(1);
        world_step();
    }
    if (t % 170 == 6) world_pause(0);
    int32_t mx = die(20), my = die(14);
    moy_mset(mx, my, die(2) - 1);
    world_actor_t hit = world_cast(0, (float)die(120), 160, 0);
    if (hit != 0 && hit != WORLD_WALL) world_turn(hit, 30);
}

static void say_at(world_actor_t a, int32_t n) {
    char text[16], digits[12];
    int32_t k = 0, len = 0;
    uint32_t u = n < 0 ? 0u - (uint32_t)n : (uint32_t)n;
    do digits[k++] = (char)('0' + u % 10); while (u /= 10);
    text[len++] = 'a', text[len++] = 't', text[len++] = ' ';
    if (n < 0) text[len++] = '-';
    while (k > 0) text[len++] = digits[--k];
    world_set_text(a, WORLD_SAY, text, (uint32_t)len);
}

static int32_t down(float f) {
    int32_t i = (int32_t)f;
    return (float)i > f ? i - 1 : i;
}

static float mod(float a, int32_t n) {
    return a - (float)(down(a / (float)n) * n);
}

void world_event(int32_t id, world_actor_t self, int32_t with) {
    int32_t s = self == WORLD_STAGE ? 0 : world_slot(self);
    float x, y;
    switch (id) {
    case HERO_COIN:
        hp[s] += 1;
        add(self, WORLD_VX, worth[world_slot(with)]);
        world_remove(with);
        break;
    case THINGS_TOUCH:
        world_set(self, WORLD_VY, world_get(self, WORLD_VY) / 2);
        world_touching(self, S("crate"));
        break;
    case CRATE_LEAVE:
        world_set(self, WORLD_X, 40);
        world_set(self, WORLD_Y, 8.5f);
        break;
    case COIN_START:
        world_after(self, 0.25f, S("hop"));
        break;
    case COIN_HOP:
        world_set(self, WORLD_VY, -60);
        world_set(self, WORLD_HIDDEN, 1);
        break;
    case HERO_A:
        if (world_on_floor(self) || hp[s] > 5) {
            world_set(self, WORLD_VY, -200);
            name[s] = "jumper";
        }
        break;
    case COIN_UNTOUCH:
        world_remove(self);
        world_set(with, WORLD_SIZE, world_get(self, WORLD_SIZE) + 50);
        say_at(with, down(world_get(self, WORLD_X)));
        break;
    case HERO_LAND:
        hp[s] += 1;
        if (mod(hp[s], 2) == 1) world_set_text(self, WORLD_ROT, S("all"));
        else world_set_text(self, WORLD_ROT, S("left-right"));
        world_turn(self, 22.5f);
        x = world_get(self, WORLD_X);
        y = world_get(self, WORLD_Y) + 14;
        if (world_solid(x, y, self, S("")) == WORLD_WALL) hp[s] += mod(world_top(x, y), 5);
        world_send(S("down"));
        break;
    case THINGS_BUMP:
        world_set(self, WORLD_VX, with == WORLD_RIGHT ? -30 : 30);
        if (with == WORLD_UP) world_send(S("up"));
        break;
    case HERO_UNTOUCH:
        world_set(with, WORLD_VY, -20);
        break;
    case COIN_DOWN:
        add(self, WORLD_VX, 8);
        break;
    case STAGE_DROP:
        x = (float)die(150);
        coin(x, (float)die(60));
        break;
    default:
        break;
    }
}

static uint32_t mix(uint32_t h, uint32_t v) {
    h = (h ^ v) * 0x01000193u;
    h ^= h >> 15;
    return h * 0x846ca68bu ^ h >> 13;
}

static uint32_t mix_text(uint32_t h, const char *s) {
    while (*s) h = mix(h, (uint8_t)*s++);
    return mix(h, 0x100u);
}

static uint32_t mix_num(uint32_t h, float f) {
    union { float f; uint32_t u; } bits = { f };
    return (float)(int32_t)f == f ? mix(mix(h, 2), (uint32_t)(int32_t)f) : mix(mix(h, 3), bits.u);
}

static uint32_t own_digest(void) {
    uint32_t h = (uint32_t)world_digest();
    int32_t n = world_each(S("things"), list, sizeof list);
    for (int32_t i = 0; i < n; i++) {
        int32_t s = world_slot(list[i]);
        uint32_t at = mix(0x811c9dc5u, (uint32_t)s);
        char tag[8];
        world_get_text(list[i], WORLD_TAG, tag, sizeof tag);
        if (tag[0] == 'h') h += mix_num(mix_text(at, "hp"), hp[s]) + mix_text(mix(mix_text(at, "name"), 4), name[s]);
        else h += mix_num(mix_text(at, "worth"), worth[s]);
    }
    return h;
}

void draw(void) {
    moy_cls(0);
    world_draw();
    moy_pmem(0, (int32_t)own_digest(), 1);      // what the test compares
}
