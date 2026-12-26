// The cart's main: a library of the ROMs in the console's Roms folder, which
// the cart's `files:roms` grant reads as its own `Roms/` files
// (native/moy_store/moy_files.h, A FOLDER GRANT). A pick opens the ROM with
// the console, which runs the cart's module for its type
// (runtime/system/cart_modules.py).
//   MULTIPLAYER, the list's first row, turns the list to a match's: its
// first row joins a game nearby (the console's Multiplayer screen over the
// library, `moybyte.lobby()`), and a ROM picked there opens with LOBBY_CELL
// set, so its module opens that screen over the game it booted, hosting a
// lobby for that ROM (moy_sdl.c, runtime/run/link_file.py). B goes back.
//   LICENCES, the list's last row, reads the cart's SOURCE.txt, whose first
// lines say where the source of every module is, and its LICENSES.txt.
//   A game the library opened ends at the library, run again
// (runtime/system/cart_modules.py's `follows`): the list opens on the ROM
// last picked, which the pmem cell PICK_CELL names by its name's hash.
#include <string.h>

#ifdef __wasm__
#include "moybyte/app.h"
#define open_with(item) moybyte_open_with(item, strlen(item), 0)
#define open_lobby moybyte_lobby
#else
#include "moybyte/os.h"                 // a native module's: the OS table's rows
#define open_with(item) moy_open_with(item, 0)
#define open_lobby moy_lobby
#endif
#include "moybyte/cart.h"
#include "moy_rg.h"
#include "reader.h"
#include "snes_chip.h"

#define MAX 256
#define NAME 96
#define ROWS 24
#define PREFIX "Roms/"
#define PICK_CELL 1                     // beside moy_rg.h's LOBBY_CELL

static char names[MAX][NAME];
static int count, sel, top, opening;
static const char *said;                // why the ROM picked last does not play here, or of its save
static const char LOST[] = "Last save not kept: the storage failed.";
static int multi;                       // the list is a match's (MULTIPLAYER)

// The page of licences: the file open, 0 for none, where its page starts and
// where the next one does.
static const char *const TEXTS[] = { "SOURCE.txt", "LICENSES.txt" };
static int reading;
static int32_t page, page_end;

static int32_t reader_get(int32_t off, char *buf, int32_t n) {
    const char *name = TEXTS[reading - 1];
    return moy_read(name, (int32_t)strlen(name), off, buf, n);
}

static const struct { const char *ext, *system; int colour; } SYSTEMS[] = {
    { ".gbc", "GBC", 11 }, { ".gb", "GB", 3 }, { ".nes", "NES", 9 },
    { ".sfc", "SNES", 6 }, { ".smc", "SNES", 6 },
    { ".sms", "SMS", 12 }, { ".gg", "GG", 14 }, { ".pce", "PCE", 8 },
    { ".gba", "GBA", 10 },
    // The Mega Drive's: its last two are also a note's and any raw file's
    // (a PlayStation disc's tracks among them), so a file of either is
    // listed where it has a cartridge's header (is_cartridge).
    { ".gen", "MD", 4 }, { ".smd", "MD", 4 }, { ".md", "MD", 4 }, { ".bin", "MD", 4 },
    { ".cue", "PS1", 13 }, { ".iso", "PS1", 13 }, { ".pbp", "PS1", 13 },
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

// Whether the file at `path` starts as a Mega Drive cartridge does: "SEGA"
// at 0x100, where the console's lock looks for it.
static int is_cartridge(const char *path) {
    char at[5] = { 0 };
    if (moy_read(path, (int32_t)strlen(path), 0x100, at, 5) != 5) return 0;
    return memcmp(at, "SEGA", 4) == 0 || memcmp(at, " SEGA", 5) == 0;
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
        size_t len = strlen(name);
        if ((ends_with(name, len, ".md") || ends_with(name, len, ".bin")) && !is_cartridge(path)) continue;
        strcpy(names[count++], name);
    }
}

// A name as PICK_CELL holds it: FNV-1a folded to 20 bits, never 0 (the
// cell's "none").
static int32_t name_hash(const char *s) {
    uint32_t h = 2166136261u;
    for (; *s; s++) h = (h ^ (uint8_t)*s) * 16777619u;
    h = (h ^ (h >> 20)) & 0xfffffu;
    return h ? (int32_t)h : 1;
}

MOY_EXPORT("_init") void init(void) {
    scan();
    int32_t last = moy_pmem(PICK_CELL, 0, 0);
    for (int i = 0; last && i < count; i++) {
        if (name_hash(names[i]) == last) {
            sel = i + 1;
            top = sel >= ROWS ? sel - ROWS / 2 : 0;
            break;
        }
    }
    if (UNKEPT_IS_THERE()) said = LOST;
}

static void read_text(int which) {
    reading = which;
    page = page_end = 0;
    reader_open();
}

static void read_update(void) {
    if (moy_btnp(MOY_B, 0)) { reading = 0; return; }
    if (moy_btnp(MOY_A, 0)) { read_text(3 - reading); return; }
    int32_t next = page;
    char line[READER_COLS + 1];
    int x, more = reader_at(page_end) != 0;
    if (moy_btnp(MOY_DOWN, 0) && more) next = reader_line(page, line, &x);
    if (moy_btnp(MOY_RIGHT, 0) && more) next = page_end;
    int back = moy_btnp(MOY_LEFT, 0) ? ROWS : moy_btnp(MOY_UP, 0) ? 1 : 0;
    while (back--) next = reader_back(next);
    page = next;
}

// The rows: one above the ROMs (MULTIPLAYER, or in a match's list JOIN),
// then the ROMs, then LICENCES but in a match's list; a ROM's row is `sel - 1`.
MOY_EXPORT("_update") void update(float dt) {
    (void)dt;
    if (reading) { read_update(); return; }
    if (moy_btnp(MOY_DOWN, 0) || moy_btnp(MOY_UP, 0) || moy_btnp(MOY_LEFT, 0) || moy_btnp(MOY_RIGHT, 0) ||
        moy_btnp(MOY_A, 0) || moy_btnp(MOY_B, 0)) {
        if (said == LOST) moy_erase(UNKEPT, UNKEPT_N);
        said = NULL;
    }
    if (moy_btnp(MOY_B, 0) && multi) {
        multi = 0;
        sel = top = 0;
        return;
    }
    int rows = count + 1 + !multi;
    if (moy_btnp(MOY_DOWN, 0)) sel = (sel + 1) % rows;
    if (moy_btnp(MOY_UP, 0)) sel = (sel + rows - 1) % rows;
    if (moy_btnp(MOY_RIGHT, 0)) sel = sel + ROWS / 2 < rows ? sel + ROWS / 2 : rows - 1;
    if (moy_btnp(MOY_LEFT, 0)) sel = sel > ROWS / 2 ? sel - ROWS / 2 : 0;
    if (sel < top) top = sel;
    if (sel >= top + ROWS) top = sel - ROWS + 1;
    if (!moy_btnp(MOY_A, 0) || opening) return;
    if (sel == 0) {
        if (!multi) {
            multi = 1;
        } else {
            open_lobby();
        }
        if (count == 0) scan();
        return;
    }
    if (sel == count + 1) { read_text(1); return; }
    char item[NAME + sizeof PREFIX];
    strcpy(item, PREFIX);
    strcat(item, names[sel - 1]);
    if (strcmp(SYSTEMS[system_of(item)].system, "SNES") == 0 && (said = snes_unplayed(item)) != NULL) return;
    if (multi) moy_pmem(LOBBY_CELL, 1, 1);
    moy_pmem(PICK_CELL, name_hash(names[sel - 1]), 1);
    opening = open_with(item) > 0;
    if (!opening && multi) moy_pmem(LOBBY_CELL, 0, 1);
}

static void text(const char *s, int x, int y, int c) { moy_print(s, strlen(s), x, y, c); }

static void read_draw(void) {
    char line[READER_COLS + 1];
    moy_cls(0);
    moy_rect(0, 0, 320, 12, 1);
    text(reading == 1 ? "WHERE THE SOURCE IS" : "THE LICENCES", 4, 2, 7);
    page_end = page;
    for (int r = 0; r < ROWS; r++) {
        int x;
        page_end = reader_line(page_end, line, &x);
        text(line, 4 + 8 * x, 14 + r * 9, 7);
    }
    if (page_end == 0) text("This copy has no such file.", 4, 14, 7);
    moy_rect(0, 230, 320, 10, 1);
    text(reading == 1 ? "A licences   B back" : "A source   B back", 4, 231, 6);
}

MOY_EXPORT("_draw") void draw(void) {
    if (reading) { read_draw(); return; }
    moy_cls(0);
    moy_rect(0, 0, 320, 12, 1);
    text(multi ? "RETRO - MULTIPLAYER" : "RETRO", 4, 2, 7);
    if (multi) text("B back", 268, 2, 6);
    for (int r = top; r <= count + !multi && r < top + ROWS; r++) {
        int y = 16 + (r - top) * 9;
        if (r == sel) moy_rect(0, y - 1, 320, 9, 2);
        if (r == 0) {
            text(multi ? "Join a game nearby" : "Multiplayer", 4, y, r == sel ? 7 : 12);
            if (multi && count) text("or host one:", 4 + 8 * 19, y, 5);
            continue;
        }
        if (r == count + 1) {
            text("Licences and source", 4, y, r == sel ? 7 : 12);
            continue;
        }
        int i = r - 1, s = system_of(names[i]);
        text(SYSTEMS[s].system, 4, y, SYSTEMS[s].colour);
        const char *base = strrchr(names[i], '/');
        int x = 40;
        if (base) {                         // its folder, dim, before its name
            moy_print(names[i], (int32_t)(base + 1 - names[i]), x, y, 5);
            x += 8 * (int)(base + 1 - names[i]);
            base++;
        } else {
            base = names[i];
        }
        text(base, x, y, r == sel ? 7 : 6);
    }
    if (count == 0) {
        text("No ROMs yet.", 4, 40, 7);
        text("Put games (.gb .gbc .nes .sfc .sms .gg", 4, 56, 6);
        text(".pce .gba .md .gen, or a PlayStation", 4, 66, 6);
        text("disc) in the Roms folder, then press A.", 4, 76, 6);
    }
    if (said) {
        moy_rect(0, 224, 320, 16, 8);
        text(said, 4, 228, 7);
    }
}
