// A text document (`ui.doc`): the console's code and note buffer, its caret, selection and view,
// its runs of typing and their undo. One body for every front: MicroPython's moy_uitree.Doc
// (the Code tab's, Notes' and a cart's editor handle's buffer, and a UI tree app's ui.doc), the
// host's face of it (runtime/host/moy_uitree_binding.py) and Lua's ui.doc
// (native/moycore/moycore_uitree.h).
//
// Lines and columns count from 0 here and in the buffer's verbs; a handler's verbs (the
// fronts' ui.doc) count from 1. A column is a character's index in its line (UTF-8 inside).
// Every block comes from the engine's allocator (moy_uitree_int.h's UIT_MALLOC).
#ifndef MOY_UITREE_DOC_H
#define MOY_UITREE_DOC_H

#include <stddef.h>
#include <stdint.h>

typedef struct {
    char *p;
    uint32_t n, cap;            // bytes; no NUL
} uit_line_t;

// An edit as the undo journals keep it (op_history.TextEditCodec's ("edit", pos, cut, put)):
// at character `pos` of the text joined by newlines, `cut` replaced by `put`.
typedef struct {
    int32_t pos;
    char *cut, *put;
    uint32_t cut_n, put_n;
} uit_doc_op_t;

// What a closed run hands a host that keeps its own journal (`journal` set): its op, and that
// the text moved under it (an edit the host re-checks or saves).
enum { UIT_DOC_EV_OP = 1, UIT_DOC_EV_EDITED = 2 };

typedef struct uit_doc {
    uit_line_t *ln;
    int32_t nl, cl;
    int32_t row, col;           // the caret
    int32_t top, left;          // the view's first line and the columns cut off at its left
    int32_t cols, rows;         // the view's size in cells
    int32_t sel_r, sel_c;       // the selection's anchor; sel_r -1: none
    uint32_t edits;             // moves with every change to the lines and every new text
    uint32_t gen;               // moves with every change the view draws (the caret's too)
    uint8_t dirty, sticky, read_only, wrap, find_ci, journal;
    uint8_t lang;               // UIT_DOC_PLAIN...: the syntax its rows are coloured by
    int8_t run;                 // the run of edits open (UIT_RUN_TYPE, _DEL), 0 none
    int32_t run_r, run_c;       // ...and where its caret last stood
    char *pre;                  // what the open burst found: line `pre_row`, or the whole text
    uint32_t pre_n;             // (pre_row -1) once a change reached past that line; NULL: no burst
    int32_t pre_row;
    int32_t at_row, at_chars;   // the characters before line at_row, kept for the next burst's op
    char *clip;                 // the doc's own clipboard (a copy the system's refused stays here)
    uint32_t clip_n;
    char *line_clip;            // the text a cut of a whole line took (a paste puts it back above)
    uint32_t line_clip_n;
    char *find_q;               // the query the view marks (the text editor's find=)
    uint32_t find_n;
    uint32_t ck_edits, ck_find; // the last count: what it was counted for and its answer
    int32_t ck_r, ck_c, ck_cur, ck_n;
    uint8_t ck_ci, ck_ok;
    uint32_t find_gen;          // moves with the query
    uit_doc_op_t *ops;          // its own undo (no journal): `at` of `nops` are undone above `at`
    int32_t nops, cops, at;
    uit_doc_op_t *out;          // ops a closed run made for the host's journal, oldest first
    int32_t nout, cout;
    uint8_t edited;             // the text moved since the host's journal was told
    uint8_t j_undo, j_redo;     // its host's journal's can_undo and can_redo as last handed an op
    // The view as a text editor drew it last (moy_uitree.h's uit_te_view): its rect, the top line
    // it showed (vtop -1: none since the engine's visit began), its cell and line pitch, where
    // its text starts across and the rows it showed.
    int32_t vtop;
    int16_t vx, vy, vw, vh, vcell, vlh, vx0, vrows;
} uit_doc_t;

enum { UIT_DOC_PLAIN = 0, UIT_DOC_PYTHON, UIT_DOC_LUA, UIT_DOC_JSON, UIT_DOC_SGR, UIT_DOC_MARKDOWN };
#define UIT_DOC_INDENT 2        // a Tab's and a block indent's spaces
#define UIT_DOC_MARGIN 1        // the caret kept this many cells in from the view's edge
#define UIT_DOC_UNDO 1024       // the ops its own undo keeps, the oldest dropped first

// Its words by number, for a face that reads no struct (the host's ctypes): UIT_DOC_W_*.
enum { UIT_DOC_W_ROW = 0, UIT_DOC_W_COL, UIT_DOC_W_TOP, UIT_DOC_W_LEFT, UIT_DOC_W_COLS, UIT_DOC_W_ROWS,
       UIT_DOC_W_SEL_R, UIT_DOC_W_SEL_C, UIT_DOC_W_EDITS, UIT_DOC_W_GEN, UIT_DOC_W_DIRTY, UIT_DOC_W_STICKY,
       UIT_DOC_W_READ_ONLY, UIT_DOC_W_WRAP, UIT_DOC_W_FIND_CI, UIT_DOC_W_LANG, UIT_DOC_W_JOURNAL,
       UIT_DOC_W_LINES, UIT_DOC_W_RUN };
int32_t uit_doc_get(const uit_doc_t *d, int w);
void uit_doc_set(uit_doc_t *d, int w, int32_t v);
// The doc's own clipboard and the find's query: their bytes (n out).
const char *uit_doc_clip(const uit_doc_t *d, size_t *n);
int uit_doc_set_clip(uit_doc_t *d, const char *s, size_t n);
const char *uit_doc_find_q(const uit_doc_t *d, size_t *n);

uit_doc_t *uit_doc_new(const char *text, size_t n);
void uit_doc_free(uit_doc_t *d);

// -- the buffer: the lines, the caret, the selection, the view ------------------------------
// Each answers 1 where it changed or moved what it says, 0 else, -1 out of memory (the
// document as it was).
int uit_doc_set_text(uit_doc_t *d, const char *text, size_t n);
size_t uit_doc_text_len(const uit_doc_t *d);
void uit_doc_text_copy(const uit_doc_t *d, char *out);      // uit_doc_text_len bytes
const char *uit_doc_line(const uit_doc_t *d, int32_t i, size_t *n);
int32_t uit_doc_line_chars(const uit_doc_t *d, int32_t i);
// Each line's hash into out[0..nl): 30 bits of FNV-1a over its bytes, so a reader that keeps
// what it made of each line (the Code tab's completion) finds the lines that moved without
// making every line a string.
void uit_doc_hashes(const uit_doc_t *d, uint32_t *out);
// The lines that moved against `old`, the hashes of `nold` lines a reader kept (room for nl),
// which it brings to the doc's: where the count held and at most `most` moved, their rows into
// rows[] and their count; else -2, with the lines alike at the start in rows[0] and at the end
// in rows[1] (`most` >= 2). No line is made a string and nothing is allocated.
int32_t uit_doc_hash_diff(const uit_doc_t *d, uint32_t *old, int32_t nold, int32_t *rows, int32_t most);
int uit_doc_set_line(uit_doc_t *d, int32_t i, const char *s, size_t n);
void uit_doc_view(uit_doc_t *d, int32_t cols, int32_t rows);
void uit_doc_reveal(uit_doc_t *d);                          // the caret into the view, a cell in
void uit_doc_pan(uit_doc_t *d, int32_t dr, int32_t dc);     // the view moved, the caret kept
void uit_doc_move(uit_doc_t *d, int32_t dr, int32_t dc, int select);    // select -1: sticky's
int uit_doc_key(uit_doc_t *d, int code);
int uit_doc_newline(uit_doc_t *d);
int uit_doc_backspace(uit_doc_t *d);
int uit_doc_delete(uit_doc_t *d);
void uit_doc_place(uit_doc_t *d, int32_t col, int32_t row, int select);
void uit_doc_goto(uit_doc_t *d, int32_t row, int32_t col);
void uit_doc_begin_select(uit_doc_t *d);
void uit_doc_select_word(uit_doc_t *d, int32_t row, int32_t col);
void uit_doc_select_line(uit_doc_t *d, int32_t row);
void uit_doc_select_all(uit_doc_t *d);
int uit_doc_has_sel(const uit_doc_t *d);
int uit_doc_sel_bounds(const uit_doc_t *d, int32_t b[4]);   // 0: nothing selected
size_t uit_doc_sel_len(const uit_doc_t *d);                  // bytes uit_doc_sel_copy writes
void uit_doc_sel_copy(const uit_doc_t *d, char *out);
int32_t uit_doc_sel_chars(const uit_doc_t *d);
int uit_doc_delete_sel(uit_doc_t *d);
int uit_doc_copy(uit_doc_t *d);
int uit_doc_cut(uit_doc_t *d);
int uit_doc_cut_line(uit_doc_t *d);
int uit_doc_duplicate(uit_doc_t *d);
int32_t uit_doc_word_end(const uit_doc_t *d, int dc);       // -1: the line's end
int uit_doc_delete_word(uit_doc_t *d, int dc);
void uit_doc_move_word(uit_doc_t *d, int dc, int select);
int uit_doc_jump(uit_doc_t *d, int code, int whole, int select);
int uit_doc_paste(uit_doc_t *d, const char *text, size_t n);    // `text` what a paste inserts
int uit_doc_insert(uit_doc_t *d, const char *s, size_t n);
int uit_doc_indent(uit_doc_t *d);
int uit_doc_outdent(uit_doc_t *d);
int uit_doc_find(uit_doc_t *d, const char *q, size_t n, int forward, int ci, int here);
// The identifier left of the caret (its start column into *c0; none where it starts with a
// digit), the word the caret is in or the one-line selection, as spans of the caret's line.
const char *uit_doc_word_prefix(const uit_doc_t *d, size_t *n);
const char *uit_doc_caret_word(const uit_doc_t *d, size_t *n, char **made);
int uit_doc_complete(uit_doc_t *d, const char *w, size_t n);
// Each identifier in the buffer that starts with `pre` (not `pre` itself), once, in order of
// first appearance; each def/class (Lua function) line's name and its line. `each` answers
// nonzero to stop.
typedef int (*uit_doc_each_fn)(void *ud, const char *s, size_t n, int32_t line);
void uit_doc_words(const uit_doc_t *d, const char *pre, size_t pn, uit_doc_each_fn each, void *ud);
void uit_doc_defs(const uit_doc_t *d, uit_doc_each_fn each, void *ud);

// -- the document: runs of typing, their undo, the find's count (a handler's verbs) -----------
// A run is a burst of typing up to a word's end or an Enter, of deleting, or one verb whole;
// a caret moved between two edits ends it, as an undo does. A closed run is one undo step:
// the document's own, or its host's where `journal` is set (uit_doc_take).
int uit_doc_type(uit_doc_t *d, int code);           // one typed byte, Shift+Tab's 0x109 an outdent
int uit_doc_word_delete(uit_doc_t *d, int dc);
int uit_doc_step(uit_doc_t *d, int verb, const char *s, size_t n);     // UIT_DOC_V_*, one run
enum { UIT_DOC_V_INSERT = 1, UIT_DOC_V_COMPLETE, UIT_DOC_V_INDENT, UIT_DOC_V_OUTDENT, UIT_DOC_V_CUT,
       UIT_DOC_V_PASTE, UIT_DOC_V_DUPLICATE, UIT_DOC_V_REPLACE };
int uit_doc_close(uit_doc_t *d);                     // the open run closed: one undo step
int uit_doc_burst_open(uit_doc_t *d);                // a burst opened on the text as it stands
int uit_doc_pending(const uit_doc_t *d);             // an open burst holds a change
int uit_doc_undo(uit_doc_t *d);
int uit_doc_redo(uit_doc_t *d);
int uit_doc_can_undo(const uit_doc_t *d);
int uit_doc_can_redo(const uit_doc_t *d);
void uit_doc_clear_undo(uit_doc_t *d);
// The next event a host's journal owes (UIT_DOC_EV_*, 0 none); an op's into `op`, the
// caller's to free (uit_doc_op_free).
int uit_doc_take(uit_doc_t *d, uit_doc_op_t *op);
void uit_doc_op_free(uit_doc_op_t *op);
int uit_doc_apply(uit_doc_t *d, const uit_doc_op_t *op, int invert);
// The query the view marks, and its matches: the current one (from 1, the last at or before the
// caret) and their count.
int uit_doc_set_find(uit_doc_t *d, const char *q, size_t n);
// A handler's verbs that count from 1: the caret to (line, col), clamped, the selection let go
// unless `keep`; the selection from (r0, c0) to the caret at (r1, c1); the next match of `q` from
// the caret (`here`: one at it taken), `cs` 1 matching case, 0 ignoring it, -1 the last find's,
// the query the one the view marks (the open run closed first where no journal keeps it).
void uit_doc_place_at(uit_doc_t *d, int32_t line, int32_t col, int keep);
void uit_doc_select_span(uit_doc_t *d, int32_t r0, int32_t c0, int32_t r1, int32_t c1);
int uit_doc_seek(uit_doc_t *d, const char *q, size_t n, int forward, int here, int cs);
void uit_doc_count(uit_doc_t *d, int32_t *cur, int32_t *n);
// A template's field of the document (DOC_FIELDS: line, col, lines, sel, match, matches,
// can_undo, can_redo, edits, word) as its text into `out` (cap bytes); its length, -1 no such
// field, -2 one the host's journal answers (can_undo, can_redo where `journal` is set).
int uit_doc_field(uit_doc_t *d, const char *name, char *out, size_t cap);
// A host's journal's undo and redo as it answers them after it was handed an op (`journal`),
// which the engine's row of the document shows; gen moves where they did.
// Whether a drain asks its journal's undo and redo again: where it handed an op (`ops`), or
// where they were not (undo, no redo); an edit alone takes no undo away and brings no redo.
int uit_doc_journal_asks(const uit_doc_t *d, int ops);
void uit_doc_journal(uit_doc_t *d, int can_undo, int can_redo);
// A write as a trace shows it: the caret, the selection, the lines ("L3:5 sel4 12l").
int uit_doc_summary(const uit_doc_t *d, char *out, size_t cap);

#endif
