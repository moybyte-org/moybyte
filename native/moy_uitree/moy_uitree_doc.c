// A text document (`ui.doc`): moy_uitree_doc.h is its API and says what it is.

#include <stdio.h>
#include <string.h>

#include "moy_uitree_int.h"
#include "moy_uitree_doc.h"

enum { RUN_TYPE = 1, RUN_DEL };

// -- characters and bytes ---------------------------------------------------------------------

static int is_word(int c)
{
    return c == '_' || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9');
}

// The characters in bytes p[0..n).
static int32_t u8_chars(const char *p, size_t n)
{
    int32_t k = 0;
    for (size_t i = 0; i < n; i++)
        k += ((uint8_t)p[i] & 0xC0) != 0x80;
    return k;
}

// The byte offset of character `c` in p[0..n), clamped to n.
static uint32_t u8_off(const char *p, uint32_t n, int32_t c)
{
    uint32_t i = 0;
    if (c <= 0)
        return 0;
    for (; i < n; i++) {
        if (((uint8_t)p[i] & 0xC0) != 0x80 && c-- == 0)
            return i;
    }
    return n;
}

// The byte at character `c` of line `l` (0 past its end): a word's test reads one byte, and
// every word character is ASCII.
static int ch_at(const uit_line_t *l, int32_t c)
{
    uint32_t o = u8_off(l->p, l->n, c);
    return o < l->n ? (uint8_t)l->p[o] : 0;
}

static int32_t len_of(const uit_doc_t *d, int32_t r)
{
    return u8_chars(d->ln[r].p, d->ln[r].n);
}

// -- the lines --------------------------------------------------------------------------------

static int burst_whole(uit_doc_t *d);

// Line `l` is about to change, room for `n` bytes made in it. Every change to a line's bytes
// comes through here, and every change to the lines through lines_open and lines_close: an
// open burst that kept one line (`pre_row`) takes the whole text before another moves.
static int line_fit(uit_doc_t *d, uit_line_t *l, uint32_t n)
{
    if (d->pre && d->pre_row >= 0 && l != &d->ln[d->pre_row] && burst_whole(d))
        return -1;
    if (l < &d->ln[d->at_row])
        d->at_row = d->at_chars = 0;
    if (n <= l->cap)
        return 0;
    uint32_t c = l->cap ? l->cap : 16;
    while (c < n)
        c += c / 2 + 8;
    char *p = UIT_REALLOC(l->p, c);
    if (!p)
        return -1;
    l->p = p, l->cap = c;
    return 0;
}

static int line_put(uit_doc_t *d, uit_line_t *l, const char *s, uint32_t n)
{
    if (line_fit(d, l, n))
        return -1;
    if (n)
        memmove(l->p, s, n);
    l->n = n;
    return 0;
}

// Bytes s[0..n) spliced into line `l` at byte `at`, `cut` bytes there taken out.
static int line_splice(uit_doc_t *d, uit_line_t *l, uint32_t at, uint32_t cut, const char *s, uint32_t n)
{
    uint32_t len = l->n - cut + n;
    if (line_fit(d, l, len))
        return -1;
    memmove(l->p + at + n, l->p + at + cut, l->n - at - cut);
    if (n)
        memcpy(l->p + at, s, n);
    l->n = len;
    return 0;
}

// `k` empty lines made at `at`.
static int lines_open(uit_doc_t *d, int32_t at, int32_t k)
{
    if (burst_whole(d))
        return -1;
    if (at < d->at_row)
        d->at_row = d->at_chars = 0;
    if (d->nl + k > d->cl) {
        int32_t c = d->cl ? d->cl : 16;
        while (c < d->nl + k)
            c += c / 2;
        uit_line_t *p = UIT_REALLOC(d->ln, (size_t)c * sizeof *p);
        if (!p)
            return -1;
        d->ln = p, d->cl = c;
    }
    memmove(d->ln + at + k, d->ln + at, (size_t)(d->nl - at) * sizeof *d->ln);
    memset(d->ln + at, 0, (size_t)k * sizeof *d->ln);
    d->nl += k;
    return 0;
}

// Lines [at, at + k) taken out.
static int lines_close(uit_doc_t *d, int32_t at, int32_t k)
{
    if (burst_whole(d))
        return -1;
    if (at < d->at_row)
        d->at_row = d->at_chars = 0;
    for (int32_t i = at; i < at + k; i++)
        UIT_FREE(d->ln[i].p);
    memmove(d->ln + at, d->ln + at + k, (size_t)(d->nl - at - k) * sizeof *d->ln);
    d->nl -= k;
    return 0;
}

static void changed(uit_doc_t *d)
{
    d->dirty = 1;
    d->edits++;
    d->gen++;
}

// -- the view ---------------------------------------------------------------------------------


void uit_doc_reveal(uit_doc_t *d)
{
    if (d->row < d->top + UIT_DOC_MARGIN)
        d->top = d->row - UIT_DOC_MARGIN;
    else if (d->row > d->top + d->rows - 1 - UIT_DOC_MARGIN)
        d->top = d->row - d->rows + 1 + UIT_DOC_MARGIN;
    int32_t maxtop = d->nl - d->rows;
    if (maxtop < 0)
        maxtop = 0;
    d->top = d->top < 0 ? 0 : d->top > maxtop ? maxtop : d->top;
    if (d->col < d->left + UIT_DOC_MARGIN)
        d->left = d->col - UIT_DOC_MARGIN;
    else if (d->col > d->left + d->cols - 1 - UIT_DOC_MARGIN)
        d->left = d->col - d->cols + 1 + UIT_DOC_MARGIN;
    if (d->left < 0)
        d->left = 0;
    d->gen++;
}

void uit_doc_view(uit_doc_t *d, int32_t cols, int32_t rows)
{
    d->cols = cols > 1 ? cols : 1;
    d->rows = rows > 1 ? rows : 1;
    int32_t maxtop = d->nl - d->rows;
    d->top = maxtop > 0 ? (d->top < 0 ? 0 : d->top > maxtop ? maxtop : d->top) : 0;
    if (d->left < 0)
        d->left = 0;
}

void uit_doc_pan(uit_doc_t *d, int32_t dr, int32_t dc)
{
    int32_t maxtop = d->nl - d->rows, maxlen = 0;
    if (maxtop < 0)
        maxtop = 0;
    d->top += dr;
    d->top = d->top < 0 ? 0 : d->top > maxtop ? maxtop : d->top;
    for (int32_t r = 0; r < d->nl; r++) {
        int32_t k = len_of(d, r);
        if (k > maxlen)
            maxlen = k;
    }
    int32_t maxleft = maxlen - d->cols;
    if (maxleft < 0)
        maxleft = 0;
    d->left += dc;
    d->left = d->left < 0 ? 0 : d->left > maxleft ? maxleft : d->left;
    d->gen++;
}

// -- making and the text whole ----------------------------------------------------------------

uit_doc_t *uit_doc_new(const char *text, size_t n)
{
    uit_doc_t *d = UIT_MALLOC(sizeof *d);
    if (!d)
        return NULL;
    memset(d, 0, sizeof *d);
    d->cols = 80, d->rows = 40, d->sel_r = -1, d->find_ci = 1, d->vtop = -1;
    if (uit_doc_set_text(d, text ? text : "", text ? n : 0) < 0) {
        uit_doc_free(d);
        return NULL;
    }
    return d;
}

static void op_drop(uit_doc_op_t *o)
{
    UIT_FREE(o->cut);
    UIT_FREE(o->put);
    o->cut = o->put = NULL;
}

void uit_doc_op_free(uit_doc_op_t *op)
{
    op_drop(op);
}

void uit_doc_clear_undo(uit_doc_t *d)
{
    for (int32_t i = 0; i < d->nops; i++)
        op_drop(&d->ops[i]);
    d->nops = d->at = 0;
}

void uit_doc_free(uit_doc_t *d)
{
    if (!d)
        return;
    UIT_FREE(d->pre);
    d->pre = NULL;
    lines_close(d, 0, d->nl);
    UIT_FREE(d->ln);
    uit_doc_clear_undo(d);
    UIT_FREE(d->ops);
    for (int32_t i = 0; i < d->nout; i++)
        op_drop(&d->out[i]);
    UIT_FREE(d->out);
    UIT_FREE(d->clip);
    UIT_FREE(d->line_clip);
    UIT_FREE(d->find_q);
    UIT_FREE(d);
}

int uit_doc_set_text(uit_doc_t *d, const char *text, size_t n)
{
    int32_t k = 1;
    for (size_t i = 0; i < n; i++)
        k += text[i] == '\n';
    if (lines_close(d, 0, d->nl) || lines_open(d, 0, k))
        return -1;
    const char *p = text, *end = text + n;
    for (int32_t r = 0; r < k; r++) {
        const char *q = memchr(p, '\n', (size_t)(end - p));
        if (!q)
            q = end;
        if (line_put(d, &d->ln[r], p, (uint32_t)(q - p)))
            return -1;
        p = q + 1;
    }
    d->edits++;
    d->gen++;
    d->row = d->col = d->top = d->left = 0;
    d->dirty = 0;
    d->run = 0;
    d->sel_r = -1;
    d->sticky = 0;
    return 1;
}

size_t uit_doc_text_len(const uit_doc_t *d)
{
    size_t n = d->nl ? (size_t)d->nl - 1 : 0;
    for (int32_t r = 0; r < d->nl; r++)
        n += d->ln[r].n;
    return n;
}

void uit_doc_text_copy(const uit_doc_t *d, char *out)
{
    for (int32_t r = 0; r < d->nl; r++) {
        if (r)
            *out++ = '\n';
        memcpy(out, d->ln[r].p, d->ln[r].n);
        out += d->ln[r].n;
    }
}

// The text whole, made (the caller frees it); NULL no memory.
static char *text_made(const uit_doc_t *d, size_t *n)
{
    *n = uit_doc_text_len(d);
    char *t = UIT_MALLOC(*n + 1);
    if (t)
        uit_doc_text_copy(d, t);
    return t;
}

// Whether the text is p[0..n), compared line by line: nothing made.
static int text_is(const uit_doc_t *d, const char *p, size_t n)
{
    size_t at = 0;
    for (int32_t r = 0; r < d->nl; r++) {
        if (r) {
            if (at >= n || p[at] != '\n')
                return 0;
            at++;
        }
        const uit_line_t *l = &d->ln[r];
        if (n - at < l->n || memcmp(p + at, l->p, l->n))
            return 0;
        at += l->n;
    }
    return at == n;
}

const char *uit_doc_line(const uit_doc_t *d, int32_t i, size_t *n)
{
    if (i < 0 || i >= d->nl) {
        *n = 0;
        return NULL;
    }
    *n = d->ln[i].n;
    return d->ln[i].p ? d->ln[i].p : "";
}

int32_t uit_doc_line_chars(const uit_doc_t *d, int32_t i)
{
    return i >= 0 && i < d->nl ? len_of(d, i) : 0;
}

static uint32_t line_hash(const uit_line_t *l)
{
    uint32_t h = 2166136261u;
    for (uint32_t i = 0; i < l->n; i++)
        h = (h ^ (uint8_t)l->p[i]) * 16777619u;
    return h & 0x3fffffffu;
}

void uit_doc_hashes(const uit_doc_t *d, uint32_t *out)
{
    for (int32_t r = 0; r < d->nl; r++)
        out[r] = line_hash(&d->ln[r]);
}

int32_t uit_doc_hash_diff(const uit_doc_t *d, uint32_t *old, int32_t nold, int32_t *rows, int32_t most)
{
    int32_t n = d->nl;
    if (nold == n) {
        int32_t k = 0, first = -1, last = -1;
        for (int32_t r = 0; r < n; r++) {
            uint32_t h = line_hash(&d->ln[r]);
            if (h != old[r]) {
                old[r] = h;
                if (k < most)
                    rows[k] = r;
                k++;
                if (first < 0)
                    first = r;
                last = r;
            }
        }
        if (k <= most)
            return k;
        rows[0] = first;
        rows[1] = n - 1 - last;
        return -2;
    }
    int32_t m = nold < 0 ? 0 : nold, lo = n < m ? n : m;
    int32_t p = 0, q = 0;
    while (p < lo && line_hash(&d->ln[p]) == old[p])
        p++;
    while (q < lo - p && line_hash(&d->ln[n - 1 - q]) == old[m - 1 - q])
        q++;
    if (q)
        memmove(old + n - q, old + m - q, (size_t)q * sizeof(uint32_t));
    for (int32_t r = p; r < n - q; r++)
        old[r] = line_hash(&d->ln[r]);
    rows[0] = p;
    rows[1] = q;
    return -2;
}

int uit_doc_set_line(uit_doc_t *d, int32_t i, const char *s, size_t n)
{
    if (i < 0 || i >= d->nl || d->read_only || memchr(s, '\n', n))
        return 0;
    if (line_put(d, &d->ln[i], s, (uint32_t)n))
        return -1;
    int32_t k = len_of(d, i);
    if (d->row == i && d->col > k)
        d->col = k;
    changed(d);
    return 1;
}

// -- the caret and the selection --------------------------------------------------------------

static void clamp_col(uit_doc_t *d)
{
    int32_t n = len_of(d, d->row);
    d->col = d->col > n ? n : d->col < 0 ? 0 : d->col;
}

static void anchor(uit_doc_t *d, int select)
{
    if (select < 0)
        select = d->sticky;
    if (select)
        uit_doc_begin_select(d);
    else
        d->sel_r = -1;
}

void uit_doc_begin_select(uit_doc_t *d)
{
    if (d->sel_r < 0)
        d->sel_r = d->row, d->sel_c = d->col;
}

int uit_doc_has_sel(const uit_doc_t *d)
{
    return d->sel_r >= 0 && (d->sel_r != d->row || d->sel_c != d->col);
}

int uit_doc_sel_bounds(const uit_doc_t *d, int32_t b[4])
{
    if (!uit_doc_has_sel(d))
        return 0;
    int before = d->sel_r < d->row || (d->sel_r == d->row && d->sel_c <= d->col);
    b[0] = before ? d->sel_r : d->row, b[1] = before ? d->sel_c : d->col;
    b[2] = before ? d->row : d->sel_r, b[3] = before ? d->col : d->sel_c;
    return 1;
}

// The bytes of the span (r0, c0)..(r1, c1) joined by newlines: their count, and the bytes into
// out where out is not NULL.
static size_t span_copy(const uit_doc_t *d, const int32_t b[4], char *out)
{
    size_t n = 0;
    for (int32_t r = b[0]; r <= b[2]; r++) {
        const uit_line_t *l = &d->ln[r];
        uint32_t a = r == b[0] ? u8_off(l->p, l->n, b[1]) : 0;
        uint32_t z = r == b[2] ? u8_off(l->p, l->n, b[3]) : l->n;
        if (r > b[0]) {
            if (out)
                out[n] = '\n';
            n++;
        }
        if (out && z > a)
            memcpy(out + n, l->p + a, z - a);
        n += z > a ? z - a : 0;
    }
    return n;
}

size_t uit_doc_sel_len(const uit_doc_t *d)
{
    int32_t b[4];
    return uit_doc_sel_bounds(d, b) ? span_copy(d, b, NULL) : 0;
}

void uit_doc_sel_copy(const uit_doc_t *d, char *out)
{
    int32_t b[4];
    if (uit_doc_sel_bounds(d, b))
        span_copy(d, b, out);
}

int32_t uit_doc_sel_chars(const uit_doc_t *d)
{
    int32_t b[4];
    if (!uit_doc_sel_bounds(d, b))
        return 0;
    int32_t k = 0;
    for (int32_t r = b[0]; r <= b[2]; r++) {
        int32_t a = r == b[0] ? b[1] : 0, z = r == b[2] ? b[3] : len_of(d, r);
        k += (z > a ? z - a : 0) + (r > b[0]);
    }
    return k;
}

void uit_doc_move(uit_doc_t *d, int32_t dr, int32_t dc, int select)
{
    anchor(d, select);
    if (dr) {
        d->row += dr;
        d->row = d->row < 0 ? 0 : d->row > d->nl - 1 ? d->nl - 1 : d->row;
        clamp_col(d);
    }
    for (int32_t i = dc < 0 ? -dc : dc; i > 0; i--) {
        if (dc < 0) {
            if (d->col > 0)
                d->col--;
            else if (d->row > 0)
                d->row--, d->col = len_of(d, d->row);
            else
                break;
        } else {
            if (d->col < len_of(d, d->row))
                d->col++;
            else if (d->row < d->nl - 1)
                d->row++, d->col = 0;
            else
                break;
        }
    }
    uit_doc_reveal(d);
}

void uit_doc_place(uit_doc_t *d, int32_t col, int32_t row, int select)
{
    anchor(d, select);
    d->row = d->top + row;
    d->row = d->row < 0 ? 0 : d->row > d->nl - 1 ? d->nl - 1 : d->row;
    d->col = d->left + col;
    clamp_col(d);
    uit_doc_reveal(d);
}

void uit_doc_goto(uit_doc_t *d, int32_t row, int32_t col)
{
    d->row = row < 0 ? 0 : row > d->nl - 1 ? d->nl - 1 : row;
    d->col = col;
    clamp_col(d);
    d->sel_r = -1;
    uit_doc_reveal(d);
}

void uit_doc_select_word(uit_doc_t *d, int32_t row, int32_t col)
{
    d->row = row < 0 ? 0 : row > d->nl - 1 ? d->nl - 1 : row;
    const uit_line_t *l = &d->ln[d->row];
    int32_t n = len_of(d, d->row), c = col < 0 ? 0 : col > n ? n : col;
    if (c == n && c > 0)
        c--;
    int32_t c0 = c, c1 = c;
    if (c < n && is_word(ch_at(l, c))) {
        while (c0 > 0 && is_word(ch_at(l, c0 - 1)))
            c0--;
        while (c1 < n && is_word(ch_at(l, c1)))
            c1++;
    } else if (c < n) {
        c1 = c + 1;
    }
    d->sel_r = d->row, d->sel_c = c0;
    d->col = c1;
    d->gen++;
}

void uit_doc_select_line(uit_doc_t *d, int32_t row)
{
    int32_t r = row < 0 ? 0 : row > d->nl - 1 ? d->nl - 1 : row;
    d->sel_r = r, d->sel_c = 0;
    if (r + 1 < d->nl)
        d->row = r + 1, d->col = 0;
    else
        d->row = r, d->col = len_of(d, r);
    d->gen++;
}

void uit_doc_select_all(uit_doc_t *d)
{
    d->sel_r = 0, d->sel_c = 0;
    d->row = d->nl - 1;
    d->col = len_of(d, d->row);
    uit_doc_reveal(d);
}

// -- edits ------------------------------------------------------------------------------------

// The span b removed, the caret at its start.
static int span_delete(uit_doc_t *d, const int32_t b[4])
{
    uit_line_t *a = &d->ln[b[0]], *z = &d->ln[b[2]];
    uint32_t ao = u8_off(a->p, a->n, b[1]), zo = u8_off(z->p, z->n, b[3]);
    if (line_splice(d, a, ao, a->n - ao, z->p + zo, z->n - zo))     // z is not a while b[2] > b[0]
        return -1;
    if (b[2] > b[0] && lines_close(d, b[0] + 1, b[2] - b[0]))
        return -1;
    d->row = b[0], d->col = b[1];
    d->sel_r = -1;
    return 0;
}

int uit_doc_delete_sel(uit_doc_t *d)
{
    int32_t b[4];
    if (d->read_only || !uit_doc_sel_bounds(d, b))
        return 0;
    if (b[0] == b[2]) {
        uit_line_t *l = &d->ln[b[0]];
        uint32_t a = u8_off(l->p, l->n, b[1]), z = u8_off(l->p, l->n, b[3]);
        if (line_splice(d, l, a, z - a, NULL, 0))
            return -1;
        d->row = b[0], d->col = b[1], d->sel_r = -1;
    } else if (span_delete(d, b)) {
        return -1;
    }
    changed(d);
    uit_doc_reveal(d);
    return 1;
}

// A selection replaced by what comes, else a zero-width anchor dropped (it would make the next
// edit a one-character selection).
static int clear_for_edit(uit_doc_t *d)
{
    if (uit_doc_has_sel(d))
        return uit_doc_delete_sel(d);
    d->sel_r = -1;
    return 0;
}

int uit_doc_insert(uit_doc_t *d, const char *s, size_t n)
{
    if (d->read_only || !n)
        return 0;
    if (clear_for_edit(d) < 0)
        return -1;
    int32_t k = 0;
    for (size_t i = 0; i < n; i++)
        k += s[i] == '\n';
    uit_line_t *l = &d->ln[d->row];
    uint32_t at = u8_off(l->p, l->n, d->col);
    if (!k) {
        if (line_splice(d, l, at, 0, s, (uint32_t)n))
            return -1;
        d->col += u8_chars(s, n);
    } else {
        if (lines_open(d, d->row + 1, k))
            return -1;
        l = &d->ln[d->row];
        uit_line_t *last = &d->ln[d->row + k];
        const char *tail = l->p + at;
        uint32_t tn = l->n - at;
        const char *q = s + n - 1;
        while (*q != '\n')
            q--;
        size_t qn = n - (size_t)(q + 1 - s);
        if (line_fit(d, last, (uint32_t)(qn + tn)))
            return -1;
        memcpy(last->p, q + 1, qn);
        memcpy(last->p + qn, tail, tn);
        last->n = (uint32_t)(qn + tn);
        if (line_splice(d, l, at, l->n - at, NULL, 0))
            return -1;
        const char *p = s;
        for (int32_t r = 0; r < k; r++) {
            const char *e = memchr(p, '\n', (size_t)(s + n - p));
            if (r == 0) {
                if (line_splice(d, l, at, 0, p, (uint32_t)(e - p)))
                    return -1;
            } else if (line_put(d, &d->ln[d->row + r], p, (uint32_t)(e - p))) {
                return -1;
            }
            p = e + 1;
        }
        d->row += k;
        d->col = u8_chars(q + 1, qn);
    }
    changed(d);
    uit_doc_reveal(d);
    return 1;
}

int uit_doc_newline(uit_doc_t *d)
{
    if (d->read_only)
        return 0;
    if (clear_for_edit(d) < 0)
        return -1;
    uit_line_t *l = &d->ln[d->row];
    uint32_t at = u8_off(l->p, l->n, d->col), ind = 0;
    while (ind < at && l->p[ind] == ' ')
        ind++;                  // the indentation carried
    if (lines_open(d, d->row + 1, 1))
        return -1;
    l = &d->ln[d->row];
    uit_line_t *nx = &d->ln[d->row + 1];
    if (line_fit(d, nx, ind + l->n - at))
        return -1;
    memset(nx->p, ' ', ind);
    memcpy(nx->p + ind, l->p + at, l->n - at);
    nx->n = ind + l->n - at;
    if (line_splice(d, l, at, l->n - at, NULL, 0))
        return -1;
    d->row++;
    d->col = (int32_t)ind;
    changed(d);
    uit_doc_reveal(d);
    return 1;
}

int uit_doc_backspace(uit_doc_t *d)
{
    if (d->read_only)
        return 0;
    if (uit_doc_has_sel(d))
        return uit_doc_delete_sel(d);
    d->sel_r = -1;
    if (d->col > 0) {
        uit_line_t *l = &d->ln[d->row];
        uint32_t a = u8_off(l->p, l->n, d->col - 1), z = u8_off(l->p, l->n, d->col);
        if (line_splice(d, l, a, z - a, NULL, 0))
            return -1;
        d->col--;
    } else if (d->row > 0) {
        int32_t b[4] = {d->row - 1, len_of(d, d->row - 1), d->row, 0};
        if (span_delete(d, b))
            return -1;
    } else {
        return 0;
    }
    changed(d);
    uit_doc_reveal(d);
    return 1;
}

int uit_doc_delete(uit_doc_t *d)
{
    if (d->read_only)
        return 0;
    if (uit_doc_has_sel(d))
        return uit_doc_delete_sel(d);
    d->sel_r = -1;
    int32_t n = len_of(d, d->row);
    if (d->col < n) {
        uit_line_t *l = &d->ln[d->row];
        uint32_t a = u8_off(l->p, l->n, d->col), z = u8_off(l->p, l->n, d->col + 1);
        if (line_splice(d, l, a, z - a, NULL, 0))
            return -1;
    } else if (d->row < d->nl - 1) {
        int32_t b[4] = {d->row, n, d->row + 1, 0};
        int32_t r = d->row, c = d->col;
        if (span_delete(d, b))
            return -1;
        d->row = r, d->col = c;
    } else {
        return 0;
    }
    changed(d);
    uit_doc_reveal(d);
    return 1;
}

int uit_doc_key(uit_doc_t *d, int code)
{
    if (d->read_only || !code)
        return 0;
    if (code == 0x0D || code == 0x0A)
        return uit_doc_newline(d) < 0 ? -1 : 1;
    if (code == 0x08)
        return uit_doc_backspace(d) < 0 ? -1 : 1;
    if (code == 0x7F)
        return uit_doc_delete(d) < 0 ? -1 : 1;
    if (code == 0x09) {
        if (uit_doc_has_sel(d))
            return uit_doc_indent(d) < 0 ? -1 : 1;
        return uit_doc_insert(d, "  ", UIT_DOC_INDENT) < 0 ? -1 : 1;
    }
    if (code >= 0x20 && code <= 0x7E) {
        char c = (char)code;
        return uit_doc_insert(d, &c, 1) < 0 ? -1 : 1;
    }
    return 0;
}

// The doc's clipboard holds p[0..n); `line` where a cut of a whole line took it.
static int clip_put(uit_doc_t *d, const char *p, size_t n, int line)
{
    char *c = UIT_MALLOC(n + 1);
    if (!c)
        return -1;
    memcpy(c, p, n);
    UIT_FREE(d->clip);
    d->clip = c, d->clip_n = (uint32_t)n;
    if (line) {
        char *l = UIT_MALLOC(n + 1);
        if (!l)
            return -1;
        memcpy(l, p, n);
        UIT_FREE(d->line_clip);
        d->line_clip = l, d->line_clip_n = (uint32_t)n;
    }
    return 0;
}

int uit_doc_copy(uit_doc_t *d)
{
    int32_t b[4];
    if (!uit_doc_sel_bounds(d, b))
        return 0;
    size_t n = span_copy(d, b, NULL);
    char *t = UIT_MALLOC(n + 1);
    if (!t)
        return -1;
    span_copy(d, b, t);
    UIT_FREE(d->clip);
    d->clip = t, d->clip_n = (uint32_t)n;
    return 1;
}

int uit_doc_cut(uit_doc_t *d)
{
    if (d->read_only || !uit_doc_has_sel(d))
        return 0;
    if (uit_doc_copy(d) < 0)
        return -1;
    return uit_doc_delete_sel(d);
}

int uit_doc_cut_line(uit_doc_t *d)
{
    if (d->read_only)
        return 0;
    int32_t r = d->row;
    uit_line_t *l = &d->ln[r];
    char *t = UIT_MALLOC(l->n + 1);
    if (!t)
        return -1;
    memcpy(t, l->p, l->n);
    t[l->n] = '\n';
    int bad = clip_put(d, t, l->n + 1, 1);
    UIT_FREE(t);
    if (bad)
        return -1;
    if (d->nl > 1) {
        if (lines_close(d, r, 1))
            return -1;
        d->row = r < d->nl - 1 ? r : d->nl - 1;
    } else if (line_put(d, &d->ln[0], NULL, 0)) {
        return -1;
    }
    clamp_col(d);
    d->sel_r = -1;
    changed(d);
    uit_doc_reveal(d);
    return 1;
}

// The lines a block verb spans: the selection's (one ending at a column 0 leaves that line
// out), else the caret's.
static void block_rows(const uit_doc_t *d, int32_t *r0, int32_t *r1)
{
    int32_t b[4];
    if (!uit_doc_sel_bounds(d, b)) {
        *r0 = *r1 = d->row;
        return;
    }
    *r0 = b[0];
    *r1 = b[2] > b[0] && b[3] == 0 ? b[2] - 1 : b[2];
}

int uit_doc_duplicate(uit_doc_t *d)
{
    if (d->read_only)
        return 0;
    int32_t r0, r1;
    block_rows(d, &r0, &r1);
    int32_t k = r1 - r0 + 1;
    if (lines_open(d, r1 + 1, k))
        return -1;
    for (int32_t i = 0; i < k; i++)
        if (line_put(d, &d->ln[r1 + 1 + i], d->ln[r0 + i].p, d->ln[r0 + i].n))
            return -1;
    d->row += k;
    if (d->sel_r >= 0)
        d->sel_r += k;
    changed(d);
    uit_doc_reveal(d);
    return 1;
}

int uit_doc_indent(uit_doc_t *d)
{
    if (d->read_only)
        return 0;
    int32_t r0, r1;
    block_rows(d, &r0, &r1);
    for (int32_t r = r0; r <= r1; r++)
        if (line_splice(d, &d->ln[r], 0, 0, "  ", UIT_DOC_INDENT))
            return -1;
    if (d->sel_r >= r0 && d->sel_r <= r1)
        d->sel_c += UIT_DOC_INDENT;
    if (d->row >= r0 && d->row <= r1)
        d->col += UIT_DOC_INDENT;
    changed(d);
    uit_doc_reveal(d);
    return 1;
}

int uit_doc_outdent(uit_doc_t *d)
{
    if (d->read_only)
        return 0;
    int32_t r0, r1, any = 0;
    block_rows(d, &r0, &r1);
    for (int32_t r = r0; r <= r1; r++) {
        uit_line_t *l = &d->ln[r];
        uint32_t s = 0;
        while (s < UIT_DOC_INDENT && s < l->n && l->p[s] == ' ')
            s++;
        if (!s)
            continue;
        if (line_splice(d, l, 0, s, NULL, 0))
            return -1;
        any = 1;
        if (d->sel_r == r)
            d->sel_c = d->sel_c > (int32_t)s ? d->sel_c - (int32_t)s : 0;
        if (d->row == r)
            d->col = d->col > (int32_t)s ? d->col - (int32_t)s : 0;
    }
    if (any) {
        changed(d);
        uit_doc_reveal(d);
    }
    return any;
}

int32_t uit_doc_word_end(const uit_doc_t *d, int dc)
{
    const uit_line_t *l = &d->ln[d->row];
    int32_t c = d->col, n = len_of(d, d->row);
    if (dc < 0) {
        if (c == 0)
            return -1;
        while (c > 0 && ch_at(l, c - 1) == ' ')
            c--;
        int w = c > 0 && is_word(ch_at(l, c - 1));
        while (c > 0 && ch_at(l, c - 1) != ' ' && is_word(ch_at(l, c - 1)) == w)
            c--;
        return c;
    }
    if (c >= n)
        return -1;
    while (c < n && ch_at(l, c) == ' ')
        c++;
    int w = c < n && is_word(ch_at(l, c));
    while (c < n && ch_at(l, c) != ' ' && is_word(ch_at(l, c)) == w)
        c++;
    return c;
}

int uit_doc_delete_word(uit_doc_t *d, int dc)
{
    if (d->read_only)
        return 0;
    if (uit_doc_has_sel(d))
        return uit_doc_delete_sel(d);
    d->sel_r = -1;
    int32_t c = uit_doc_word_end(d, dc);
    if (c < 0) {
        if (dc < 0 && d->row > 0)
            return uit_doc_backspace(d);
        if (dc > 0 && d->row < d->nl - 1)
            return uit_doc_delete(d);
        return 0;
    }
    int32_t a = dc < 0 ? c : d->col, z = dc < 0 ? d->col : c;
    uit_line_t *l = &d->ln[d->row];
    uint32_t ao = u8_off(l->p, l->n, a), zo = u8_off(l->p, l->n, z);
    if (line_splice(d, l, ao, zo - ao, NULL, 0))
        return -1;
    d->col = a;
    changed(d);
    uit_doc_reveal(d);
    return 1;
}

void uit_doc_move_word(uit_doc_t *d, int dc, int select)
{
    anchor(d, select);
    int32_t c = uit_doc_word_end(d, dc);
    if (c < 0) {
        if (dc < 0 && d->row > 0)
            d->row--, d->col = len_of(d, d->row);
        else if (dc > 0 && d->row < d->nl - 1)
            d->row++, d->col = 0;
    } else {
        d->col = c;
    }
    uit_doc_reveal(d);
}

int uit_doc_jump(uit_doc_t *d, int code, int whole, int select)
{
    if (code < 0x114 || code > 0x117)
        return 0;
    if (code <= 0x115) {
        uit_doc_move(d, (code == 0x115 ? 1 : -1) * (d->rows - 1 > 1 ? d->rows - 1 : 1), 0, select);
        return 1;
    }
    anchor(d, select);
    if (whole)
        d->row = code == 0x116 ? 0 : d->nl - 1;
    d->col = code == 0x116 ? 0 : len_of(d, d->row);
    uit_doc_reveal(d);
    return 1;
}

int uit_doc_paste(uit_doc_t *d, const char *text, size_t n)
{
    if (d->read_only)
        return 0;
    if (!n)
        return 0;                           // an empty clipboard pastes nothing: a selection stays
    if (d->line_clip && n == d->line_clip_n && !memcmp(text, d->line_clip, n) && !uit_doc_has_sel(d)) {
        // a line a cut of a whole line took goes back whole, above the caret's line
        int32_t col = d->col, k = 0;
        for (size_t i = 0; i < n; i++)
            k += text[i] == '\n';
        if (lines_open(d, d->row, k))
            return -1;
        const char *p = text;
        for (int32_t r = 0; r < k; r++) {
            const char *e = memchr(p, '\n', (size_t)(text + n - p));
            if (line_put(d, &d->ln[d->row + r], p, (uint32_t)(e - p)))
                return -1;
            p = e + 1;
        }
        d->row += k;
        d->col = col;
        clamp_col(d);
        d->sel_r = -1;
        changed(d);
        uit_doc_reveal(d);
        return 1;
    }
    if (uit_doc_delete_sel(d) < 0)
        return -1;
    return uit_doc_insert(d, text, n) < 0 ? -1 : 1;
}

// -- find, words, definitions -----------------------------------------------------------------

static int lower(int c)
{
    return c >= 'A' && c <= 'Z' ? c + 32 : c;
}

static int at_match(const char *h, const char *q, size_t n, int ci)
{
    for (size_t i = 0; i < n; i++)
        if (ci ? lower((uint8_t)h[i]) != lower((uint8_t)q[i]) : h[i] != q[i])
            return 0;
    return 1;
}

// The byte offset of character (r, c) in the joined text.
static size_t off_of(const uit_doc_t *d, int32_t r, int32_t c)
{
    size_t o = 0;
    for (int32_t i = 0; i < r; i++)
        o += d->ln[i].n + 1;
    return o + u8_off(d->ln[r].p, d->ln[r].n, c);
}

int uit_doc_find(uit_doc_t *d, const char *q, size_t n, int forward, int ci, int here)
{
    if (!n)
        return 0;
    if (d->row > d->nl - 1)
        d->row = d->nl - 1;
    clamp_col(d);
    // a match lies within one line (the query is one line): every line's matches, by offset
    int32_t hit_r = -1, hit_b = 0, first_r = -1, first_b = 0, last_r = -1, last_b = 0;
    size_t pos = off_of(d, d->row, d->col), base = 0;
    for (int32_t r = 0; r < d->nl; r++) {
        const uit_line_t *l = &d->ln[r];
        for (uint32_t b = 0; b + n <= l->n; b++) {
            if (!at_match(l->p + b, q, n, ci))
                continue;
            size_t o = base + b;
            if (first_r < 0)
                first_r = r, first_b = (int32_t)b;
            last_r = r, last_b = (int32_t)b;
            if (forward && hit_r < 0 && (here ? o >= pos : o >= pos + 1))
                hit_r = r, hit_b = (int32_t)b;
            if (!forward && o < pos)
                hit_r = r, hit_b = (int32_t)b;
        }
        base += l->n + 1;
    }
    if (hit_r < 0)
        hit_r = forward ? first_r : last_r, hit_b = forward ? first_b : last_b;
    if (hit_r < 0)
        return 0;
    d->row = hit_r;
    d->col = u8_chars(d->ln[hit_r].p, (size_t)hit_b);
    d->sel_r = hit_r;
    d->sel_c = d->col + u8_chars(q, n);         // the match selected, the anchor past its end
    uit_doc_reveal(d);
    return 1;
}

const char *uit_doc_word_prefix(const uit_doc_t *d, size_t *n)
{
    const uit_line_t *l = &d->ln[d->row];
    uint32_t z = u8_off(l->p, l->n, d->col), a = z;
    while (a > 0 && is_word((uint8_t)l->p[a - 1]))
        a--;
    *n = z - a;
    if (*n && l->p[a] >= '0' && l->p[a] <= '9')
        *n = 0;                 // a number, not a name
    return l->p ? l->p + a : "";
}

const char *uit_doc_caret_word(const uit_doc_t *d, size_t *n, char **made)
{
    *made = NULL;
    if (uit_doc_has_sel(d)) {
        int32_t b[4];
        uit_doc_sel_bounds(d, b);
        if (b[0] != b[2]) {
            *n = 0;
            return "";
        }
        const uit_line_t *l = &d->ln[b[0]];
        uint32_t a = u8_off(l->p, l->n, b[1]), z = u8_off(l->p, l->n, b[3]);
        while (a < z && (l->p[a] == ' ' || l->p[a] == '\t'))
            a++;
        while (z > a && (l->p[z - 1] == ' ' || l->p[z - 1] == '\t'))
            z--;
        *n = z - a;
        return l->p + a;
    }
    const uit_line_t *l = &d->ln[d->row];
    uint32_t c = u8_off(l->p, l->n, d->col), a = c, z = c;
    while (a > 0 && is_word((uint8_t)l->p[a - 1]))
        a--;
    while (z < l->n && is_word((uint8_t)l->p[z]))
        z++;
    *n = z - a;
    return l->p ? l->p + a : "";
}

int uit_doc_complete(uit_doc_t *d, const char *w, size_t n)
{
    if (d->read_only)
        return 0;
    size_t pn;
    uit_doc_word_prefix(d, &pn);
    uit_line_t *l = &d->ln[d->row];
    uint32_t z = u8_off(l->p, l->n, d->col);
    if (line_splice(d, l, z - (uint32_t)pn, (uint32_t)pn, w, (uint32_t)n))
        return -1;
    d->col = u8_chars(l->p, z - pn + n);
    d->sel_r = -1;
    changed(d);
    uit_doc_reveal(d);
    return 1;
}

void uit_doc_words(const uit_doc_t *d, const char *pre, size_t pn, uit_doc_each_fn each, void *ud)
{
    uit_buf_t seen = {0};       // the words handed on, NUL after each: a match is a few
    for (int32_t r = 0; r < d->nl; r++) {
        const uit_line_t *l = &d->ln[r];
        for (uint32_t i = 0; i < l->n;) {
            int c = (uint8_t)l->p[i];
            if (!(c == '_' || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'))) {
                i++;
                continue;
            }
            uint32_t j = i + 1;
            while (j < l->n && is_word((uint8_t)l->p[j]))
                j++;
            size_t wn = j - i;
            const char *w = l->p + i;
            i = j;
            if (wn < pn || memcmp(w, pre, pn) || (pn && wn == pn))
                continue;
            int dup = 0;
            for (uint32_t k = 0; k < seen.n && !dup; k += (uint32_t)strlen(seen.p + k) + 1)
                dup = strlen(seen.p + k) == wn && !memcmp(seen.p + k, w, wn);
            if (dup)
                continue;
            if (uit_buf_put(&seen, w, wn) < 0 || each(ud, w, wn, r))
                break;
        }
    }
    uit_buf_free(&seen);
}

void uit_doc_defs(const uit_doc_t *d, uit_doc_each_fn each, void *ud)
{
    static const char *const KW[] = {"def ", "class ", "local function ", "function "};
    for (int32_t r = 0; r < d->nl; r++) {
        const uit_line_t *l = &d->ln[r];
        uint32_t i = 0;
        while (i < l->n && (l->p[i] == ' ' || l->p[i] == '\t'))
            i++;
        for (int k = 0; k < 4; k++) {
            size_t kn = strlen(KW[k]);
            if (l->n - i < kn || memcmp(l->p + i, KW[k], kn))
                continue;
            uint32_t a = i + (uint32_t)kn;
            while (a < l->n && (l->p[a] == ' ' || l->p[a] == '\t'))
                a++;
            uint32_t z = a;
            while (z < l->n && (is_word((uint8_t)l->p[z]) || l->p[z] == '.'))
                z++;
            if (z > a && each(ud, l->p + a, z - a, r))
                return;
            break;
        }
    }
}

// -- runs, bursts and undo --------------------------------------------------------------------

// A burst keeps the caret's line as it found it, which is all a run of typing changes: the
// whole text only once a change reaches past that line (burst_whole, which line_fit, lines_open
// and lines_close call before they move anything else).
int uit_doc_burst_open(uit_doc_t *d)
{
    if (d->pre)
        return 0;
    const uit_line_t *l = &d->ln[d->row];
    char *t = UIT_MALLOC(l->n + 1);
    if (!t)
        return -1;
    if (l->n)
        memcpy(t, l->p, l->n);
    d->pre = t, d->pre_n = l->n, d->pre_row = d->row;
    return 1;
}

// The characters before line `row`: counted on from the line last asked about (`at_row`), which
// line_fit, lines_open and lines_close put back at the top when a line above it changes.
static int32_t chars_before(uit_doc_t *d, int32_t row)
{
    int32_t r = d->at_row, n = d->at_chars;
    for (; r < row; r++)
        n += len_of(d, r) + 1;
    for (; r > row; r--)
        n -= len_of(d, r - 1) + 1;
    d->at_row = row, d->at_chars = n;
    return n;
}

// The open burst's one line made the whole text as the burst found it: the text as it stands,
// that line as it was kept. 0 where no burst keeps a line.
static int burst_whole(uit_doc_t *d)
{
    if (!d->pre || d->pre_row < 0)
        return 0;
    size_t n = uit_doc_text_len(d) - d->ln[d->pre_row].n + d->pre_n;
    char *t = UIT_MALLOC(n + 1), *o = t;
    if (!t)
        return -1;
    for (int32_t r = 0; r < d->nl; r++) {
        const char *p = r == d->pre_row ? d->pre : d->ln[r].p;
        uint32_t k = r == d->pre_row ? d->pre_n : d->ln[r].n;
        if (r)
            *o++ = '\n';
        if (k)
            memcpy(o, p, k);
        o += k;
    }
    UIT_FREE(d->pre);
    d->pre = t, d->pre_n = (uint32_t)n, d->pre_row = -1;
    return 0;
}

int uit_doc_pending(const uit_doc_t *d)
{
    if (!d->pre)
        return 0;
    if (d->pre_row < 0)
        return !text_is(d, d->pre, d->pre_n);
    const uit_line_t *l = &d->ln[d->pre_row];
    return l->n != d->pre_n || (l->n && memcmp(l->p, d->pre, l->n));
}

// The smallest op turning before into after: a common prefix and suffix, their boundaries on
// a character's first byte; 0 where they are one text.
static int diff(const char *b, size_t bn, const char *a, size_t an, uit_doc_op_t *op)
{
    size_t n = bn < an ? bn : an, i = 0, j = 0;
    while (i < n && b[i] == a[i])
        i++;
    while (i && i < n && ((uint8_t)b[i] & 0xC0) == 0x80)
        i--;
    while (j < n - i && b[bn - 1 - j] == a[an - 1 - j])
        j++;
    while (j && ((uint8_t)b[bn - j] & 0xC0) == 0x80)
        j--;
    if (bn - j == i && an - j == i)
        return 0;
    op->pos = u8_chars(b, i);
    op->cut_n = (uint32_t)(bn - j - i), op->put_n = (uint32_t)(an - j - i);
    op->cut = UIT_MALLOC(op->cut_n + 1), op->put = UIT_MALLOC(op->put_n + 1);
    if (!op->cut || !op->put) {
        op_drop(op);
        return -1;
    }
    memcpy(op->cut, b + i, op->cut_n), op->cut[op->cut_n] = 0;
    memcpy(op->put, a + i, op->put_n), op->put[op->put_n] = 0;
    return 1;
}

static int push_op(uit_doc_op_t **ops, int32_t *n, int32_t *cap, const uit_doc_op_t *op)
{
    if (*n == *cap) {
        int32_t c = *cap ? *cap * 2 : 8;
        uit_doc_op_t *p = UIT_REALLOC(*ops, (size_t)c * sizeof *p);
        if (!p)
            return -1;
        *ops = p, *cap = c;
    }
    (*ops)[(*n)++] = *op;
    return 0;
}

int uit_doc_close(uit_doc_t *d)
{
    d->run = 0;
    char *pre = d->pre;
    if (!pre)
        return 0;
    d->pre = NULL;
    uit_doc_op_t op = {0};
    int got;
    if (d->pre_row >= 0) {
        // the kept line against itself: the op a diff of the whole texts makes, its place
        // counted from the text's start
        const uit_line_t *l = &d->ln[d->pre_row];
        got = diff(pre, d->pre_n, l->n ? l->p : "", l->n, &op);
        if (got > 0)
            op.pos += chars_before(d, d->pre_row);
    } else {
        size_t n;
        char *now = text_made(d, &n);
        got = now ? diff(pre, d->pre_n, now, n, &op) : -1;
        UIT_FREE(now);
    }
    UIT_FREE(pre);
    if (got <= 0)
        return got;
    if (d->journal)
        return push_op(&d->out, &d->nout, &d->cout, &op) ? (op_drop(&op), -1) : 1;
    for (int32_t i = d->at; i < d->nops; i++)
        op_drop(&d->ops[i]);    // a new step drops the steps undone above it
    d->nops = d->at;
    if (d->nops == UIT_DOC_UNDO) {
        op_drop(&d->ops[0]);
        memmove(d->ops, d->ops + 1, (size_t)(d->nops - 1) * sizeof *d->ops);
        d->nops--;
    }
    if (push_op(&d->ops, &d->nops, &d->cops, &op)) {
        op_drop(&op);
        return -1;
    }
    d->at = d->nops;
    return 1;
}

// A run of `kind` (RUN_TYPE, RUN_DEL; 0 a verb that is a step of its own) begins: a run of
// another kind, or one whose caret moved since its last edit, is closed first.
static int run_open(uit_doc_t *d, int kind)
{
    if (d->run && (!kind || d->run != kind || d->run_r != d->row || d->run_c != d->col))
        if (uit_doc_close(d) < 0)
            return -1;
    return uit_doc_burst_open(d) < 0 ? -1 : 0;
}

static void ran(uit_doc_t *d, int kind)
{
    d->run = (int8_t)kind;
    d->run_r = d->row, d->run_c = d->col;
}

static int edited(uit_doc_t *d, int got)
{
    if (got > 0 && d->journal)
        d->edited = 1;
    d->gen++;
    return got;
}

int uit_doc_type(uit_doc_t *d, int code)
{
    if (code == 0x109) {        // Shift+Tab: the block outdented, a step of its own
        return uit_doc_step(d, UIT_DOC_V_OUTDENT, NULL, 0);
    }
    int kind = code == 0x08 || code == 0x7F ? RUN_DEL : RUN_TYPE;
    if (run_open(d, uit_doc_has_sel(d) ? 0 : kind))
        return -1;
    int got = edited(d, uit_doc_key(d, code));
    if (got < 0)
        return -1;
    if (code == 0x09 || code == 0x0D || code == 0x0A || !got) {
        if (uit_doc_close(d) < 0)
            return -1;
    } else if (kind == RUN_TYPE && (code == ' ' || code == '.' || code == ',' || code == ';' || code == ':')) {
        // a word and the break after it: one step
        int c = d->col >= 2 ? ch_at(&d->ln[d->row], d->col - 2) : -1;
        if (c >= 0 && c != ' ' && c != '.' && c != ',' && c != ';' && c != ':') {
            if (uit_doc_close(d) < 0)
                return -1;
        } else {
            ran(d, kind);
        }
    } else {
        ran(d, kind);
    }
    return got;
}

int uit_doc_word_delete(uit_doc_t *d, int dc)
{
    if (run_open(d, uit_doc_has_sel(d) ? 0 : RUN_DEL))
        return -1;
    int got = edited(d, uit_doc_delete_word(d, dc));
    if (got > 0)
        ran(d, RUN_DEL);
    else if (uit_doc_close(d) < 0)
        return -1;
    return got;
}

int uit_doc_step(uit_doc_t *d, int verb, const char *s, size_t n)
{
    if (uit_doc_close(d) < 0 || (verb != UIT_DOC_V_REPLACE && run_open(d, 0)))
        return -1;
    int got;
    switch (verb) {
    case UIT_DOC_V_INSERT: got = uit_doc_insert(d, s, n); got = got < 0 ? -1 : 1; break;
    case UIT_DOC_V_COMPLETE: got = uit_doc_complete(d, s, n); break;
    case UIT_DOC_V_INDENT: got = uit_doc_indent(d); break;
    case UIT_DOC_V_OUTDENT: got = uit_doc_outdent(d); break;
    case UIT_DOC_V_CUT: got = uit_doc_has_sel(d) ? uit_doc_cut(d) : uit_doc_cut_line(d); break;
    case UIT_DOC_V_PASTE: got = uit_doc_paste(d, s, n); break;
    case UIT_DOC_V_DUPLICATE: got = uit_doc_duplicate(d); break;
    case UIT_DOC_V_REPLACE:     // a new text: the undo starts again from it, no burst spans it
        got = uit_doc_set_text(d, s, n);
        uit_doc_clear_undo(d);
        UIT_FREE(d->pre);
        d->pre = NULL;
        break;
    default: return 0;
    }
    if (got < 0)
        return -1;
    edited(d, verb == UIT_DOC_V_REPLACE ? 1 : got);
    return uit_doc_close(d) < 0 ? -1 : got;
}

int uit_doc_apply(uit_doc_t *d, const uit_doc_op_t *op, int invert)
{
    // the op's span replaced, the view where it was, the caret after what went in
    const char *cut = invert ? op->put : op->cut, *put = invert ? op->cut : op->put;
    uint32_t cn = invert ? op->put_n : op->cut_n, pn = invert ? op->cut_n : op->put_n;
    int32_t top = d->top, left = d->left, ro = d->read_only, pos = op->pos, r = 0;
    (void)cut;
    while (r < d->nl - 1 && pos > len_of(d, r))
        pos -= len_of(d, r) + 1, r++;
    d->read_only = 0;
    d->row = r, d->col = pos;
    clamp_col(d);
    d->sel_r = -1;
    int got = 0;
    if (cn) {
        d->sel_r = d->row, d->sel_c = d->col;
        uit_doc_move(d, 0, u8_chars(cut, cn), 1);
        got = uit_doc_delete_sel(d);
    }
    if (got >= 0 && pn)
        got = uit_doc_insert(d, put, pn);
    d->read_only = (uint8_t)ro;
    d->top = top, d->left = left;
    d->sel_r = -1;
    uit_doc_reveal(d);
    return got < 0 ? -1 : 1;
}

int uit_doc_undo(uit_doc_t *d)
{
    if (uit_doc_close(d) < 0)
        return -1;
    if (d->at == 0)
        return 0;
    int got = uit_doc_apply(d, &d->ops[--d->at], 1);
    d->run = 0;
    return got;
}

int uit_doc_redo(uit_doc_t *d)
{
    d->run = 0;
    if (d->at >= d->nops)
        return 0;
    return uit_doc_apply(d, &d->ops[d->at++], 0);
}

int uit_doc_can_undo(const uit_doc_t *d)
{
    return d->at > 0 || uit_doc_pending(d);
}

int uit_doc_can_redo(const uit_doc_t *d)
{
    return d->at < d->nops;
}

int uit_doc_take(uit_doc_t *d, uit_doc_op_t *op)
{
    if (d->nout) {
        *op = d->out[0];
        memmove(d->out, d->out + 1, (size_t)--d->nout * sizeof *d->out);
        return UIT_DOC_EV_OP;
    }
    if (d->edited) {
        d->edited = 0;
        return UIT_DOC_EV_EDITED;
    }
    return 0;
}

// -- the find's count, the template's fields --------------------------------------------------

int uit_doc_set_find(uit_doc_t *d, const char *q, size_t n)
{
    if (n == d->find_n && (!n || !memcmp(q, d->find_q, n)))
        return 0;
    char *c = UIT_MALLOC(n + 1);
    if (!c)
        return -1;
    memcpy(c, q, n);
    UIT_FREE(d->find_q);
    d->find_q = c, d->find_n = (uint32_t)n;
    d->find_gen++;
    d->gen++;
    return 1;
}

void uit_doc_count(uit_doc_t *d, int32_t *cur, int32_t *n)
{
    if (!(d->ck_ok && d->ck_edits == d->edits && d->ck_find == d->find_gen && d->ck_ci == d->find_ci &&
          d->ck_r == d->row && d->ck_c == d->col)) {
        int32_t k = 0, at = 0;
        size_t qn = d->find_n;
        if (qn) {
            for (int32_t r = 0; r < d->nl; r++) {
                const uit_line_t *l = &d->ln[r];
                for (uint32_t b = 0; b + qn <= l->n; b++) {
                    if (!at_match(l->p + b, d->find_q, qn, d->find_ci))
                        continue;
                    k++;
                    int32_t c = u8_chars(l->p, b);
                    if (r < d->row || (r == d->row && c <= d->col))
                        at = k;
                }
            }
        }
        d->ck_cur = at ? at : k ? 1 : 0, d->ck_n = k;
        d->ck_ok = 1, d->ck_edits = d->edits, d->ck_find = d->find_gen, d->ck_ci = d->find_ci;
        d->ck_r = d->row, d->ck_c = d->col;
    }
    *cur = d->ck_cur;
    *n = d->ck_n;
}

int uit_doc_field(uit_doc_t *d, const char *name, char *out, size_t cap)
{
    int32_t v, cur, n;
    if (!strcmp(name, "word")) {
        size_t wn;
        const char *w = uit_doc_word_prefix(d, &wn);
        if (wn >= cap)
            wn = cap - 1;
        memcpy(out, w, wn);
        out[wn] = 0;
        return (int)wn;
    }
    if (!strcmp(name, "line"))
        v = d->row + 1;
    else if (!strcmp(name, "col"))
        v = d->col + 1;
    else if (!strcmp(name, "lines"))
        v = d->nl;
    else if (!strcmp(name, "sel"))
        v = uit_doc_sel_chars(d);
    else if (!strcmp(name, "edits"))
        v = (int32_t)d->edits;
    else if (!strcmp(name, "match") || !strcmp(name, "matches")) {
        uit_doc_count(d, &cur, &n);
        v = name[5] ? n : cur;
    } else if (!strcmp(name, "can_undo") || !strcmp(name, "can_redo")) {
        if (d->journal)
            return -2;          // the host's journal answers
        v = name[4] == 'u' ? uit_doc_can_undo(d) : uit_doc_can_redo(d);
    } else
        return -1;
    return snprintf(out, cap, "%ld", (long)v);
}

void uit_doc_place_at(uit_doc_t *d, int32_t line, int32_t col, int keep)
{
    if (!keep)
        d->sel_r = -1;
    d->row = line - 1;
    d->row = d->row < 0 ? 0 : d->row > d->nl - 1 ? d->nl - 1 : d->row;
    int32_t c = col - 1, n = uit_doc_line_chars(d, d->row);
    d->col = c < 0 ? 0 : c > n ? n : c;
    uit_doc_reveal(d);
}

void uit_doc_select_span(uit_doc_t *d, int32_t r0, int32_t c0, int32_t r1, int32_t c1)
{
    uit_doc_goto(d, r1 - 1, c1 - 1);
    d->sel_r = r0 - 1, d->sel_c = c0 - 1;
    d->gen++;
}

int uit_doc_seek(uit_doc_t *d, const char *q, size_t n, int forward, int here, int cs)
{
    if (cs >= 0)
        d->find_ci = !cs;
    if (!d->journal && uit_doc_close(d) < 0)
        return -1;
    if (uit_doc_set_find(d, q, n) < 0)
        return -1;
    int r = uit_doc_find(d, q, n, forward, d->find_ci, here);
    d->gen++;
    return r;
}

int uit_doc_journal_asks(const uit_doc_t *d, int ops)
{
    return ops || !d->j_undo || d->j_redo;
}

void uit_doc_journal(uit_doc_t *d, int can_undo, int can_redo)
{
    if (d->j_undo != (can_undo != 0) || d->j_redo != (can_redo != 0)) {
        d->j_undo = can_undo != 0, d->j_redo = can_redo != 0;
        d->gen++;
    }
}

int uit_doc_summary(const uit_doc_t *d, char *out, size_t cap)
{
    if (uit_doc_has_sel(d))
        return snprintf(out, cap, "L%ld:%ld sel%ld %ldl", (long)d->row + 1, (long)d->col + 1,
                        (long)uit_doc_sel_chars(d), (long)d->nl);
    return snprintf(out, cap, "L%ld:%ld %ldl", (long)d->row + 1, (long)d->col + 1, (long)d->nl);
}

// -- its words by number ----------------------------------------------------------------------

int32_t uit_doc_get(const uit_doc_t *d, int w)
{
    switch (w) {
    case UIT_DOC_W_ROW: return d->row;
    case UIT_DOC_W_COL: return d->col;
    case UIT_DOC_W_TOP: return d->top;
    case UIT_DOC_W_LEFT: return d->left;
    case UIT_DOC_W_COLS: return d->cols;
    case UIT_DOC_W_ROWS: return d->rows;
    case UIT_DOC_W_SEL_R: return d->sel_r;
    case UIT_DOC_W_SEL_C: return d->sel_c;
    case UIT_DOC_W_EDITS: return (int32_t)d->edits;
    case UIT_DOC_W_GEN: return (int32_t)d->gen;
    case UIT_DOC_W_DIRTY: return d->dirty;
    case UIT_DOC_W_STICKY: return d->sticky;
    case UIT_DOC_W_READ_ONLY: return d->read_only;
    case UIT_DOC_W_WRAP: return d->wrap;
    case UIT_DOC_W_FIND_CI: return d->find_ci;
    case UIT_DOC_W_LANG: return d->lang;
    case UIT_DOC_W_JOURNAL: return d->journal;
    case UIT_DOC_W_LINES: return d->nl;
    case UIT_DOC_W_RUN: return d->run;
    }
    return 0;
}

void uit_doc_set(uit_doc_t *d, int w, int32_t v)
{
    switch (w) {
    case UIT_DOC_W_ROW: d->row = v; break;
    case UIT_DOC_W_COL: d->col = v; break;
    case UIT_DOC_W_TOP: d->top = v; break;
    case UIT_DOC_W_LEFT: d->left = v; break;
    case UIT_DOC_W_COLS: d->cols = v > 1 ? v : 1; break;
    case UIT_DOC_W_ROWS: d->rows = v > 1 ? v : 1; break;
    case UIT_DOC_W_SEL_R: d->sel_r = v; break;
    case UIT_DOC_W_SEL_C: d->sel_c = v; break;
    case UIT_DOC_W_GEN: d->gen = (uint32_t)v; return;
    case UIT_DOC_W_DIRTY:
        d->dirty = v != 0;
        if (v)
            d->edits++;
        break;
    case UIT_DOC_W_STICKY: d->sticky = v != 0; break;
    case UIT_DOC_W_READ_ONLY: d->read_only = v != 0; break;
    case UIT_DOC_W_WRAP: d->wrap = v != 0; break;
    case UIT_DOC_W_FIND_CI: d->find_ci = v != 0; break;
    case UIT_DOC_W_LANG: d->lang = (uint8_t)v; break;
    case UIT_DOC_W_JOURNAL: d->journal = v != 0; break;
    case UIT_DOC_W_RUN: d->run = (int8_t)v; break;
    default: return;
    }
    d->gen++;
}

const char *uit_doc_clip(const uit_doc_t *d, size_t *n)
{
    *n = d->clip_n;
    return d->clip ? d->clip : "";
}

int uit_doc_set_clip(uit_doc_t *d, const char *s, size_t n)
{
    char *c = UIT_MALLOC(n + 1);
    if (!c)
        return -1;
    memcpy(c, s, n);
    UIT_FREE(d->clip);
    d->clip = c, d->clip_n = (uint32_t)n;
    return 0;
}

const char *uit_doc_find_q(const uit_doc_t *d, size_t *n)
{
    *n = d->find_n;
    return d->find_q ? d->find_q : "";
}
