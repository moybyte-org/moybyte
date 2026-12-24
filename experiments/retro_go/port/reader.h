// A text file of the cart's read on the screen, a page at a time: the lines
// of it that stand at a byte offset, its paragraphs filled to the width. The
// file is asked for a window at a time (`reader_get`), so its length costs
// nothing. The library's page of licences (library.c) is its one user;
// tests/test_retro_reader.py builds it alone.
#ifndef MOY_RG_READER_H
#define MOY_RG_READER_H

#include <stdint.h>
#include <string.h>

#define READER_COLS 39
#define READER_WINDOW 2048

// `n` bytes of the open file at `off` into `buf`; how many there were.
static int32_t reader_get(int32_t off, char *buf, int32_t n);

static struct { char buf[READER_WINDOW]; int32_t from, n; } reader_win = { .from = -1 };

static int reader_at(int32_t off) {     // the byte at `off`, 0 outside the file
    if (off < 0) return 0;
    if (reader_win.from < 0 || off < reader_win.from || off >= reader_win.from + READER_WINDOW) {
        reader_win.from = off > READER_WINDOW / 2 ? off - READER_WINDOW / 2 : 0;
        reader_win.n = reader_get(reader_win.from, reader_win.buf, READER_WINDOW);
        if (reader_win.n < 0) reader_win.n = 0;
    }
    int32_t i = off - reader_win.from;
    return i < reader_win.n ? (unsigned char)reader_win.buf[i] : 0;
}

static void reader_open(void) { reader_win.from = -1; }

static int32_t reader_row(int32_t off) {        // the start of the file's own line `off` is on
    while (off > 0 && reader_at(off - 1) != '\n') off--;
    return off;
}

static int reader_indent(int32_t row) {
    int n = 0;
    while (reader_at(row + n) == ' ') n++;
    return n;
}

static int reader_blank(int32_t row) {
    int c = reader_at(row + reader_indent(row));
    return c == '\n' || c == 0;
}

// Whether the file's line at `row` goes on in the one at `next`: text under
// text, no further to the left, but for a rule and an address, which stand on
// lines of their own.
static int reader_joins(int32_t row, int32_t next) {
    if (reader_blank(row) || reader_blank(next)) return 0;
    int a = reader_indent(row), b = reader_indent(next);
    char at[4];
    for (int i = 0; i < 4; i++) at[i] = (char)reader_at(next + b + i);
    if (reader_at(row + a) == '=' || at[0] == '=' || memcmp(at, "http", 4) == 0) return 0;
    return b >= a;
}

// The first of the file's lines the one at `row` goes on from.
static int32_t reader_para(int32_t row) {
    while (row > 0) {
        int32_t before = reader_row(row - 1);
        if (!reader_joins(before, row)) break;
        row = before;
    }
    return row;
}

// The line of text at `off` into `out`, its indent in columns in `*x`, and
// where the next one starts; `off` itself at the file's end.
static int32_t reader_line(int32_t off, char out[READER_COLS + 1], int *x) {
    int32_t row = reader_row(off), p = off, last = -1;
    int n = 0, cut = 0;
    *x = reader_indent(reader_para(row)) / 2;
    if (*x > 3) *x = 3;
    int room = READER_COLS - *x;
    out[0] = 0;
    if (reader_at(p) == 0) return off;
    while (reader_at(p) == ' ') p++;
    int rule = reader_at(p) == '=';                     // as wide as the page, and no wider
    for (;;) {
        int c = reader_at(p);
        if (c == '\n') {
            int32_t next = p + 1;
            if (!reader_joins(row, next)) { p = next; break; }
            row = next;
            p = next + reader_indent(next) - 1;         // the break and the indent: one space
            c = ' ';
        } else if (c == 0) {
            break;
        }
        if ((c & 0xC0) == 0x80) { p++; continue; }       // the rest of a character past ASCII
        if (c == ' ') {
            last = p + 1;
            cut = n;
        }
        if (n == room && rule) { p++; continue; }
        if (n == room) {                                // the width is full: back to the last word
            if (last > 0) { n = cut; p = last; }
            break;
        }
        if (c != ' ' || (n && out[n - 1] != ' ')) out[n++] = c < 0x80 ? (char)c : '?';
        p++;
    }
    while (n && out[n - 1] == ' ') n--;
    out[n] = 0;
    return p;
}

// Where the line before the one at `off` starts.
static int32_t reader_back(int32_t off) {
    if (off <= 0) return 0;
    char line[READER_COLS + 1];
    int x;
    int32_t row = reader_para(reader_row(off - 1));
    for (;;) {
        int32_t next = reader_line(row, line, &x);
        if (next >= off || next == row) return row;
        row = next;
    }
}

#endif
