// The cart's main: a library of the ROMs in the console's Roms folder, which
// the cart's `files:roms` grant reads as its own `Roms/` files
// (native/moy_store/moy_files.h, A FOLDER GRANT). A pick opens the ROM with
// the console, which runs the cart's module for its type
// (runtime/system/cart_modules.py).
#include <string.h>

#include "moybyte/app.h"
#include "moybyte/cart.h"

#define MAX 256
#define NAME 96
#define ROWS 24
#define PREFIX "Roms/"

static char names[MAX][NAME];
static int count, sel, top, opening;

static const struct { const char *ext, *system; int colour; } SYSTEMS[] = {
    { ".gbc", "GBC", 11 }, { ".gb", "GB", 3 }, { ".nes", "NES", 9 }, { ".gba", "GBA", 12 },
    { ".cue", "PS1", 13 }, { ".chd", "PS1", 13 }, { ".iso", "PS1", 13 }, { ".pbp", "PS1", 13 },
};

static int ends_with(const char *s, size_t n, const char *ext) {
    size_t e = strlen(ext);
    if (n <= e) return 0;
    for (size_t i = 0; i < e; i++) {
        char c = s[n - e + i];
        if ((c >= 'A' && c <= 'Z' ? c + 32 : c) != ext[i]) return 0;
    }
    return 1;
}

static int system_of(const char *name) {
    size_t n = strlen(name);
    for (int i = 0; i < (int)(sizeof SYSTEMS / sizeof SYSTEMS[0]); i++) {
        if (ends_with(name, n, SYSTEMS[i].ext)) return i;
    }
    return -1;
}

static void scan(void) {
    char path[NAME + sizeof PREFIX];
    count = 0;
    for (int i = 0; count < MAX; i++) {
        int32_t n = moy_list(PREFIX, sizeof PREFIX - 1, i, path, sizeof path - 1);
        if (n < 0) break;
        if (n >= (int32_t)sizeof path) continue;
        path[n] = 0;
        const char *name = path + sizeof PREFIX - 1;
        // Anywhere under Roms: a collection kept a folder per system lists
        // as it is, grouped, the listing being in order.
        if (strlen(name) >= NAME || system_of(name) < 0) continue;
        strcpy(names[count++], name);
    }
}

MOY_EXPORT("_init") void init(void) { scan(); }

MOY_EXPORT("_update") void update(float dt) {
    (void)dt;
    if (count == 0) {
        if (moy_btnp(MOY_A, 0)) scan();
        return;
    }
    if (moy_btnp(MOY_DOWN, 0)) sel = (sel + 1) % count;
    if (moy_btnp(MOY_UP, 0)) sel = (sel + count - 1) % count;
    if (moy_btnp(MOY_RIGHT, 0)) sel = sel + ROWS / 2 < count ? sel + ROWS / 2 : count - 1;
    if (moy_btnp(MOY_LEFT, 0)) sel = sel > ROWS / 2 ? sel - ROWS / 2 : 0;
    if (sel < top) top = sel;
    if (sel >= top + ROWS) top = sel - ROWS + 1;
    if (moy_btnp(MOY_A, 0) && !opening) {
        char item[NAME + sizeof PREFIX];
        strcpy(item, PREFIX);
        strcat(item, names[sel]);
        opening = moybyte_open_with(item, strlen(item), 0) > 0;
    }
}

static void text(const char *s, int x, int y, int c) { moy_print(s, strlen(s), x, y, c); }

MOY_EXPORT("_draw") void draw(void) {
    moy_cls(0);
    moy_rect(0, 0, 320, 12, 1);
    text("RETRO", 4, 2, 7);
    if (count == 0) {
        text("No ROMs yet.", 4, 24, 7);
        text("Put games (.gb .gbc .nes .gba, or", 4, 40, 6);
        text("a PlayStation disc) in the Roms", 4, 50, 6);
        text("folder, then press A.", 4, 60, 6);
        return;
    }
    for (int i = top; i < count && i < top + ROWS; i++) {
        int y = 16 + (i - top) * 9, s = system_of(names[i]);
        if (i == sel) moy_rect(0, y - 1, 320, 9, 2);
        text(SYSTEMS[s].system, 4, y, SYSTEMS[s].colour);
        const char *base = strrchr(names[i], '/');
        int x = 36;
        if (base) {                         // its folder, dim, before its name
            moy_print(names[i], (int32_t)(base + 1 - names[i]), x, y, 5);
            x += 8 * (int)(base + 1 - names[i]);
            base++;
        } else {
            base = names[i];
        }
        text(base, x, y, i == sel ? 7 : 6);
    }
}
