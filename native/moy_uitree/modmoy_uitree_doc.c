// moy_uitree.Doc: a text document (moy_uitree_doc.h) as MicroPython's object, the host's face
// of it (runtime/host/moy_uitree_binding.py's Doc) name for name. Two sets of verbs over one
// body: the buffer's (CodeEditor's: lines and columns from 0, no runs), which the console's
// hosts drive, and the document's (a handler's, through uitree.DocView: runs of typing, their
// undo, lines and columns from 1). What the C cannot see is the host's and crosses here: the
// system clipboard (`clip`, the clipboard role's put_text/text/seq) and a host's journal
// (`journal`: record(op), edited(), undo(), redo(), can_undo(), can_redo()).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "py/obj.h"
#include "py/objstr.h"
#include "py/objlist.h"
#include "py/objtuple.h"
#include "py/runtime.h"

#include "moy_uitree_int.h"
#include "moy_uitree_doc.h"
#include "moy_ui_api.h"
#include "moy_ui_mp_lines.h"

typedef struct {
    mp_obj_base_t base;
    uit_doc_t *d;
    mp_obj_t lines;             // its lines' view, made once
    mp_obj_t lang;              // the syntax's name, as the host gave it
    mp_obj_t clip;              // the system clipboard role, or None
    mp_obj_t clip_lost;         // the role's seq at a copy it refused, or None
    mp_obj_t journal;           // the host's journal, or None: the document's own undo
    mp_obj_t count;             // the last count() answer, handed back while it holds
} doc_obj_t;

typedef struct {
    mp_obj_base_t base;
    mp_obj_t doc;
} lines_obj_t;

extern const mp_obj_type_t moy_uitree_doc_type;
static const mp_obj_type_t lines_type;

static const char *const LANGS[] = {"plain", "python", "lua", "json", "sgr", "markdown"};

static uit_doc_t *D(mp_obj_t self)
{
    doc_obj_t *o = MP_OBJ_TO_PTR(self);
    if (o->d == NULL)
        mp_raise_ValueError(MP_ERROR_TEXT("moy_uitree: doc freed"));
    uit_use(NULL);              // a document's blocks are MOY_LIFE_KEPT's
    return o->d;
}

uit_doc_t *moy_uitree_doc_of(mp_obj_t v)
{
    return mp_obj_is_type(v, &moy_uitree_doc_type) ? D(v) : NULL;
}

static int ok(int r)
{
    if (r < 0)
        mp_raise_type(&mp_type_MemoryError);
    return r;
}

static mp_obj_t str_of(const char *p, size_t n)
{
    return mp_obj_new_str(p ? p : "", n);
}

static int sel_arg(mp_obj_t v)
{
    return v == mp_const_none ? -1 : mp_obj_is_true(v);
}

// -- what the host keeps: the clipboard and the journal ---------------------------------------

static mp_obj_t call0(mp_obj_t o, qstr m)
{
    mp_obj_t dest[2];
    mp_load_method(o, m, dest);
    return mp_call_method_n_kw(0, 0, dest);
}

// The copy into the system lane, or, refused as too long, the lane's seq at the refusal.
static void write_through(doc_obj_t *o)
{
    if (o->clip == mp_const_none)
        return;
    mp_obj_t dest[3];
    mp_load_method(o->clip, MP_QSTR_put_text, dest);
    dest[2] = str_of(o->d->clip, o->d->clip_n);
    o->clip_lost = mp_obj_is_true(mp_call_method_n_kw(1, 0, dest)) ? mp_const_none : call0(o->clip, MP_QSTR_seq);
}

// What a paste inserts: the system clipboard's text where one is attached and holds any (every
// copy here wrote through it, so it is the newest), else the doc's own.
static mp_obj_t paste_text(doc_obj_t *o)
{
    if (o->clip != mp_const_none &&
        (o->clip_lost == mp_const_none || !mp_obj_equal(call0(o->clip, MP_QSTR_seq), o->clip_lost))) {
        mp_obj_t t = call0(o->clip, MP_QSTR_text);
        if (mp_obj_is_true(t))
            return t;
    }
    return str_of(o->d->clip, o->d->clip_n);
}

static mp_obj_t op_tuple(const uit_doc_op_t *op)
{
    mp_obj_t t[4] = {MP_OBJ_NEW_QSTR(MP_QSTR_edit), MP_OBJ_NEW_SMALL_INT(op->pos), str_of(op->cut, op->cut_n),
                     str_of(op->put, op->put_n)};
    return mp_obj_new_tuple(4, t);
}

// What the runs owe the host's journal, handed on: each closed run's op, and the edit; the
// journal's undo and redo then as it answers them, which the engine's row of the document shows.
static void drain(doc_obj_t *o)
{
    uit_doc_op_t op;
    int ev, told = 0, ops = 0;
    while ((ev = uit_doc_take(o->d, &op)) != 0) {
        told |= o->journal != mp_const_none;
        ops |= ev == UIT_DOC_EV_OP;
        if (o->journal == mp_const_none) {
            if (ev == UIT_DOC_EV_OP)
                uit_doc_op_free(&op);
            continue;
        }
        if (ev == UIT_DOC_EV_OP) {
            mp_obj_t t = op_tuple(&op);
            uit_doc_op_free(&op);
            mp_obj_t dest[3];
            mp_load_method(o->journal, MP_QSTR_record, dest);
            dest[2] = t;
            mp_call_method_n_kw(1, 0, dest);
        } else {
            call0(o->journal, MP_QSTR_edited);
        }
    }
    if (told && uit_doc_journal_asks(o->d, ops))
        uit_doc_journal(o->d, mp_obj_is_true(call0(o->journal, MP_QSTR_can_undo)),
                        mp_obj_is_true(call0(o->journal, MP_QSTR_can_redo)));
}

// -- making -----------------------------------------------------------------------------------

static mp_obj_t doc_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args)
{
    enum { A_TEXT, A_COLS, A_ROWS, A_CLIP, A_LANG };
    static const mp_arg_t allowed[] = {
        {MP_QSTR_src, MP_ARG_OBJ, {.u_obj = MP_OBJ_NULL}},
        {MP_QSTR_cols, MP_ARG_OBJ, {.u_obj = mp_const_none}},
        {MP_QSTR_rows, MP_ARG_OBJ, {.u_obj = mp_const_none}},
        {MP_QSTR_clip, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_obj = mp_const_none}},
        {MP_QSTR_lang, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_obj = MP_OBJ_NULL}},
    };
    mp_arg_val_t a[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, args, MP_ARRAY_SIZE(allowed), allowed, a);
    size_t n = 0;
    const char *t = a[A_TEXT].u_obj == MP_OBJ_NULL ? "" : mp_obj_str_get_data(a[A_TEXT].u_obj, &n);
    doc_obj_t *o = mp_obj_malloc_with_finaliser(doc_obj_t, type);
    uit_use(NULL);
    o->d = uit_doc_new(t, n);
    if (o->d == NULL)
        mp_raise_type(&mp_type_MemoryError);
    lines_obj_t *l = mp_obj_malloc(lines_obj_t, &lines_type);
    l->doc = MP_OBJ_FROM_PTR(o);
    o->lines = MP_OBJ_FROM_PTR(l);
    o->clip = a[A_CLIP].u_obj;
    o->clip_lost = o->journal = o->count = mp_const_none;
    o->lang = a[A_LANG].u_obj == MP_OBJ_NULL ? MP_OBJ_NEW_QSTR(MP_QSTR_plain) : a[A_LANG].u_obj;
    const char *ln = mp_obj_str_get_str(o->lang);
    for (int i = 0; i < 6; i++)
        if (!strcmp(ln, LANGS[i]))
            o->d->lang = (uint8_t)i;
    int cols = a[A_COLS].u_obj == mp_const_none ? 38 : mp_obj_get_int(a[A_COLS].u_obj);
    int rows = a[A_ROWS].u_obj == mp_const_none ? 20 : mp_obj_get_int(a[A_ROWS].u_obj);
    o->d->cols = cols > 1 ? cols : 1, o->d->rows = rows > 1 ? rows : 1;
    return MP_OBJ_FROM_PTR(o);
}

static mp_obj_t doc_del(mp_obj_t self)
{
    doc_obj_t *o = MP_OBJ_TO_PTR(self);
    uit_doc_free(o->d);
    o->d = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_del_obj, doc_del);

// -- the buffer's verbs -----------------------------------------------------------------------

#define V0(name, body)                                                                          \
    static mp_obj_t doc_##name(mp_obj_t self) { body }                                          \
    static MP_DEFINE_CONST_FUN_OBJ_1(doc_##name##_obj, doc_##name);

static mp_obj_t doc_text(mp_obj_t self)
{
    uit_doc_t *d = D(self);
    vstr_t v;
    size_t n = uit_doc_text_len(d);
    vstr_init_len(&v, n);
    uit_doc_text_copy(d, v.buf);
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_text_obj, doc_text);

static mp_obj_t doc_set_text(mp_obj_t self, mp_obj_t text)
{
    size_t n;
    const char *t = mp_obj_str_get_data(text, &n);
    ok(uit_doc_set_text(D(self), t, n));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_set_text_obj, doc_set_text);

static mp_obj_t doc_set_line(mp_obj_t self, mp_obj_t i, mp_obj_t text)
{
    size_t n;
    const char *t = mp_obj_str_get_data(text, &n);
    return mp_obj_new_bool(ok(uit_doc_set_line(D(self), mp_obj_get_int(i), t, n)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(doc_set_line_obj, doc_set_line);

static mp_obj_t doc_set_view_size(mp_obj_t self, mp_obj_t cols, mp_obj_t rows)
{
    uit_doc_view(D(self), mp_obj_get_int(cols), mp_obj_get_int(rows));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(doc_set_view_size_obj, doc_set_view_size);

static mp_obj_t doc_scroll(mp_obj_t self, mp_obj_t dr, mp_obj_t dc)
{
    uit_doc_pan(D(self), mp_obj_get_int(dr), mp_obj_get_int(dc));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(doc_scroll_obj, doc_scroll);

V0(reveal, uit_doc_reveal(D(self)); return mp_const_none;)
V0(newline, ok(uit_doc_newline(D(self))); return mp_const_none;)
V0(backspace, ok(uit_doc_backspace(D(self))); return mp_const_none;)
V0(delete, ok(uit_doc_delete(D(self))); return mp_const_none;)
V0(begin_select, uit_doc_begin_select(D(self)); return mp_const_none;)
V0(clear_select, D(self)->sel_r = -1; D(self)->gen++; return mp_const_none;)
V0(select_all, uit_doc_select_all(D(self)); return mp_const_none;)
V0(has_selection, return mp_obj_new_bool(uit_doc_has_sel(D(self)));)
V0(delete_selection, return mp_obj_new_bool(ok(uit_doc_delete_sel(D(self))));)
V0(cut_line, doc_obj_t *o = MP_OBJ_TO_PTR(self); int r = ok(uit_doc_cut_line(D(self)));
   if (r) write_through(o); return mp_obj_new_bool(r);)
V0(duplicate_lines, return mp_obj_new_bool(ok(uit_doc_duplicate(D(self))));)
V0(indent_selection, return mp_obj_new_bool(ok(uit_doc_indent(D(self))));)
V0(outdent_selection, return mp_obj_new_bool(ok(uit_doc_outdent(D(self))));)
V0(copy, doc_obj_t *o = MP_OBJ_TO_PTR(self); int r = ok(uit_doc_copy(D(self)));
   if (r) write_through(o); return mp_obj_new_bool(r);)
V0(cut, doc_obj_t *o = MP_OBJ_TO_PTR(self); uit_doc_t *d = D(self);
   if (d->read_only || !uit_doc_has_sel(d)) return mp_const_false;
   ok(uit_doc_copy(d)); write_through(o); return mp_obj_new_bool(ok(uit_doc_delete_sel(d)));)
V0(paste_text, return paste_text(MP_OBJ_TO_PTR(self));)
V0(paste, doc_obj_t *o = MP_OBJ_TO_PTR(self); size_t n; const char *t = mp_obj_str_get_data(paste_text(o), &n);
   return mp_obj_new_bool(ok(uit_doc_paste(D(self), t, n)));)

static mp_obj_t doc_selected_text(mp_obj_t self)
{
    uit_doc_t *d = D(self);
    vstr_t v;
    vstr_init_len(&v, uit_doc_sel_len(d));
    uit_doc_sel_copy(d, v.buf);
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_selected_text_obj, doc_selected_text);

static mp_obj_t doc_selection_bounds(mp_obj_t self)
{
    int32_t b[4];
    if (!uit_doc_sel_bounds(D(self), b))
        return mp_const_none;
    mp_obj_t t[4];
    for (int i = 0; i < 4; i++)
        t[i] = MP_OBJ_NEW_SMALL_INT(b[i]);
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_selection_bounds_obj, doc_selection_bounds);

static mp_obj_t doc_key(mp_obj_t self, mp_obj_t code)
{
    return mp_obj_new_bool(ok(uit_doc_key(D(self), mp_obj_get_int(code))));
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_key_obj, doc_key);

static mp_obj_t doc_insert(mp_obj_t self, mp_obj_t s)
{
    size_t n;
    const char *t = mp_obj_str_get_data(s, &n);
    ok(uit_doc_insert(D(self), t, n));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_insert_obj, doc_insert);

static mp_obj_t doc_move(size_t n_args, const mp_obj_t *a)
{
    uit_doc_move(D(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), n_args > 3 ? sel_arg(a[3]) : -1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_move_obj, 3, 4, doc_move);

static mp_obj_t doc_place(size_t n_args, const mp_obj_t *a)
{
    uit_doc_place(D(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), n_args > 3 && mp_obj_is_true(a[3]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_place_obj, 3, 4, doc_place);

static mp_obj_t doc_goto_row(size_t n_args, const mp_obj_t *a)
{
    uit_doc_goto(D(a[0]), mp_obj_get_int(a[1]), n_args > 2 ? mp_obj_get_int(a[2]) : 0);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_goto_row_obj, 2, 3, doc_goto_row);

static mp_obj_t doc_select_word(mp_obj_t self, mp_obj_t r, mp_obj_t c)
{
    uit_doc_select_word(D(self), mp_obj_get_int(r), mp_obj_get_int(c));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(doc_select_word_obj, doc_select_word);

static mp_obj_t doc_select_line(mp_obj_t self, mp_obj_t r)
{
    uit_doc_select_line(D(self), mp_obj_get_int(r));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_select_line_obj, doc_select_line);

static mp_obj_t doc_caret_word(mp_obj_t self)
{
    size_t n;
    char *made;
    const char *w = uit_doc_caret_word(D(self), &n, &made);
    return str_of(w, n);
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_caret_word_obj, doc_caret_word);

static mp_obj_t doc_word_end(mp_obj_t self, mp_obj_t dc)
{
    int32_t c = uit_doc_word_end(D(self), mp_obj_get_int(dc));
    return c < 0 ? mp_const_none : MP_OBJ_NEW_SMALL_INT(c);
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_word_end_obj, doc_word_end);

static mp_obj_t doc_delete_word(mp_obj_t self, mp_obj_t dc)
{
    return mp_obj_new_bool(ok(uit_doc_delete_word(D(self), mp_obj_get_int(dc))));
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_delete_word_obj, doc_delete_word);

static mp_obj_t doc_move_word(size_t n_args, const mp_obj_t *a)
{
    uit_doc_move_word(D(a[0]), mp_obj_get_int(a[1]), n_args > 2 ? sel_arg(a[2]) : -1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_move_word_obj, 2, 3, doc_move_word);

static mp_obj_t doc_jump(size_t n_args, const mp_obj_t *a)
{
    return mp_obj_new_bool(uit_doc_jump(D(a[0]), mp_obj_get_int(a[1]), n_args > 2 && mp_obj_is_true(a[2]),
                                        n_args > 3 ? sel_arg(a[3]) : -1));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_jump_obj, 2, 4, doc_jump);

static mp_obj_t doc_insert_text(mp_obj_t self, mp_obj_t s)
{
    if (!mp_obj_is_true(s))
        return mp_const_none;
    size_t n;
    const char *t = mp_obj_str_get_data(s, &n);
    ok(uit_doc_insert(D(self), t, n));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_insert_text_obj, doc_insert_text);

static mp_obj_t doc_find(size_t n_args, const mp_obj_t *a)
{
    size_t n;
    const char *q = mp_obj_str_get_data(a[1], &n);
    return mp_obj_new_bool(uit_doc_find(D(a[0]), q, n, n_args > 2 ? mp_obj_is_true(a[2]) : 1,
                                        n_args > 3 ? mp_obj_is_true(a[3]) : 1, n_args > 4 && mp_obj_is_true(a[4])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_find_obj, 2, 5, doc_find);

static mp_obj_t doc_word_prefix(mp_obj_t self)
{
    size_t n;
    const char *w = uit_doc_word_prefix(D(self), &n);
    return str_of(w, n);
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_word_prefix_obj, doc_word_prefix);

static int each_str(void *ud, const char *s, size_t n, int32_t line)
{
    (void)line;
    mp_obj_list_append((mp_obj_t)ud, str_of(s, n));
    return 0;
}

static mp_obj_t doc_buffer_words(mp_obj_t self, mp_obj_t prefix)
{
    size_t n;
    const char *p = mp_obj_str_get_data(prefix, &n);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    uit_doc_words(D(self), p, n, each_str, out);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_buffer_words_obj, doc_buffer_words);

// Autocomplete's candidates for the word left of the caret: `names` that start with it, then
// the buffer's own words that do, once each, the word itself left out, `limit` at most.
static mp_obj_t doc_completions(size_t n_args, const mp_obj_t *a)
{
    size_t pn;
    const char *p = uit_doc_word_prefix(D(a[0]), &pn);
    int limit = n_args > 2 ? mp_obj_get_int(a[2]) : 12;
    mp_obj_t out = mp_obj_new_list(0, NULL);
    if (!pn)
        return out;
    mp_obj_t pre = str_of(p, pn);
    p = mp_obj_str_get_data(pre, &pn);
    mp_obj_t it = mp_getiter(a[1], NULL), nm;
    while ((nm = mp_iternext(it)) != MP_OBJ_STOP_ITERATION) {
        size_t k;
        const char *s = mp_obj_str_get_data(nm, &k);
        if (k > pn && !memcmp(s, p, pn) && !mp_obj_is_true(mp_binary_op(MP_BINARY_OP_CONTAINS, out, nm)))
            mp_obj_list_append(out, nm);
    }
    mp_obj_t words = doc_buffer_words(a[0], pre);
    size_t wn;
    mp_obj_t *w;
    mp_obj_list_get(words, &wn, &w);
    for (size_t i = 0; i < wn; i++)
        if (!mp_obj_is_true(mp_binary_op(MP_BINARY_OP_CONTAINS, out, w[i])))
            mp_obj_list_append(out, w[i]);
    size_t on;
    mp_obj_t *ov;
    mp_obj_list_get(out, &on, &ov);
    if (limit > 0 && on > (size_t)limit)
        return mp_obj_new_list((size_t)limit, ov);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_completions_obj, 2, 3, doc_completions);

static mp_obj_t doc_complete(mp_obj_t self, mp_obj_t w)
{
    size_t n;
    const char *s = mp_obj_str_get_data(w, &n);
    return mp_obj_new_bool(ok(uit_doc_complete(D(self), s, n)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_complete_obj, doc_complete);

static int each_def(void *ud, const char *s, size_t n, int32_t line)
{
    mp_obj_t t[2] = {str_of(s, n), MP_OBJ_NEW_SMALL_INT(line)};
    mp_obj_list_append((mp_obj_t)ud, mp_obj_new_tuple(2, t));
    return 0;
}

static mp_obj_t doc_def_symbols(mp_obj_t self)
{
    mp_obj_t out = mp_obj_new_list(0, NULL);
    uit_doc_defs(D(self), each_def, out);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_def_symbols_obj, doc_def_symbols);

// -- bursts: a host's own grain (an editor handle's keys, the Code tab's commit) --------------

V0(burst_open, return mp_obj_new_bool(ok(uit_doc_burst_open(D(self))));)  // True: opened here
V0(pending, return mp_obj_new_bool(uit_doc_pending(D(self)));)

// The open burst closed into its op, handed to the caller, never recorded: None where it held
// no change.
static mp_obj_t doc_take_burst(mp_obj_t self)
{
    uit_doc_t *d = D(self);
    drain(MP_OBJ_TO_PTR(self));
    uint8_t j = d->journal;
    d->journal = 1;             // the op comes out of the queue, here
    int r = uit_doc_close(d);
    d->journal = j;
    ok(r);
    if (!r)
        return mp_const_none;
    uit_doc_op_t op = d->out[--d->nout];
    mp_obj_t t = op_tuple(&op);
    uit_doc_op_free(&op);
    return t;
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_take_burst_obj, doc_take_burst);

// -- the document's verbs (a handler's, the node's keys): runs and their undo, from 1 ---------

static mp_obj_t doc_type(mp_obj_t self, mp_obj_t code)
{
    int r = ok(uit_doc_type(D(self), mp_obj_get_int(code)));
    drain(MP_OBJ_TO_PTR(self));
    return mp_obj_new_bool(r);
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_type_obj, doc_type);

static mp_obj_t doc_word_delete(mp_obj_t self, mp_obj_t dc)
{
    int r = ok(uit_doc_word_delete(D(self), mp_obj_get_int(dc)));
    drain(MP_OBJ_TO_PTR(self));
    return mp_obj_new_bool(r);
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_word_delete_obj, doc_word_delete);

// step(verb[, text]): insert, complete, indent, outdent, cut, paste, duplicate or set_text, one
// undo step of its own.
static mp_obj_t doc_step(size_t n_args, const mp_obj_t *a)
{
    static const qstr VERBS[] = {MP_QSTR_insert, MP_QSTR_complete, MP_QSTR_indent, MP_QSTR_outdent,
                                 MP_QSTR_cut, MP_QSTR_paste, MP_QSTR_duplicate, MP_QSTR_set_text};
    doc_obj_t *o = MP_OBJ_TO_PTR(a[0]);
    qstr v = mp_obj_str_get_qstr(a[1]);
    int verb = 0;
    for (int i = 0; i < 8; i++)
        if (VERBS[i] == v)
            verb = i + 1;
    if (!verb)
        mp_raise_ValueError(MP_ERROR_TEXT("moy_uitree: no such step"));
    mp_obj_t text = verb == UIT_DOC_V_PASTE ? paste_text(o) : n_args > 2 ? a[2] : mp_const_none;
    size_t n = 0;
    const char *t = text == mp_const_none ? NULL : mp_obj_str_get_data(text, &n);
    uit_doc_t *d = D(a[0]);
    int cut = verb == UIT_DOC_V_CUT;
    int r = ok(uit_doc_step(d, verb, t, n));
    if (cut && r)
        write_through(o);
    drain(o);
    return mp_obj_new_bool(r);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_step_obj, 2, 3, doc_step);

V0(close_burst, doc_obj_t *o = MP_OBJ_TO_PTR(self); ok(uit_doc_close(D(self))); drain(o); return mp_const_none;)
V0(drain, drain(MP_OBJ_TO_PTR(self)); return mp_const_none;)

static mp_obj_t doc_undo(mp_obj_t self)
{
    doc_obj_t *o = MP_OBJ_TO_PTR(self);
    uit_doc_t *d = D(self);
    d->run = 0;
    if (o->journal != mp_const_none) {
        ok(uit_doc_close(d));
        drain(o);
        mp_obj_t r = call0(o->journal, MP_QSTR_undo);
        d->gen++;
        return mp_obj_new_bool(mp_obj_is_true(r));
    }
    return mp_obj_new_bool(ok(uit_doc_undo(d)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_undo_obj, doc_undo);

static mp_obj_t doc_redo(mp_obj_t self)
{
    doc_obj_t *o = MP_OBJ_TO_PTR(self);
    uit_doc_t *d = D(self);
    d->run = 0;
    if (o->journal != mp_const_none) {
        mp_obj_t r = call0(o->journal, MP_QSTR_redo);
        d->gen++;
        return mp_obj_new_bool(mp_obj_is_true(r));
    }
    return mp_obj_new_bool(ok(uit_doc_redo(d)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_redo_obj, doc_redo);

static mp_obj_t doc_can(doc_obj_t *o, qstr q, int own)
{
    if (o->journal != mp_const_none)
        return mp_obj_new_bool(mp_obj_is_true(call0(o->journal, q)) || (q == MP_QSTR_can_undo && uit_doc_pending(o->d)));
    return mp_obj_new_bool(own);
}

static mp_obj_t doc_place_at(size_t n_args, const mp_obj_t *a)
{
    uit_doc_place_at(D(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), n_args > 3 && mp_obj_is_true(a[3]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_place_at_obj, 3, 4, doc_place_at);

// What a long press or a right click on the text takes: the word at (line, col) selected, or
// the selection where (line, col) is inside it, which stays.
static mp_obj_t doc_take_word(mp_obj_t self, mp_obj_t line, mp_obj_t col)
{
    uit_doc_t *d = D(self);
    int32_t b[4], r = mp_obj_get_int(line) - 1, c = mp_obj_get_int(col) - 1;
    if (uit_doc_sel_bounds(d, b) && (b[0] < r || (b[0] == r && b[1] <= c)) && (r < b[2] || (r == b[2] && c < b[3])))
        return mp_const_none;
    uit_doc_select_word(d, r, c);
    uit_doc_reveal(d);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(doc_take_word_obj, doc_take_word);

static mp_obj_t doc_select(size_t n_args, const mp_obj_t *a)
{
    (void)n_args;
    uit_doc_select_span(D(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
                        mp_obj_get_int(a[4]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_select_obj, 5, 5, doc_select);

// seek(query, forward=True, here=False, case=None): the next match from the caret (`here`: one
// at it taken); `case` True matches case, False ignores it, None keeps the last find's. The query
// is the one the view marks.
static mp_obj_t doc_seek(size_t n_args, const mp_obj_t *a)
{
    doc_obj_t *o = MP_OBJ_TO_PTR(a[0]);
    size_t n;
    const char *q = mp_obj_str_get_data(a[1], &n);
    int cs = n_args > 4 && a[4] != mp_const_none ? mp_obj_is_true(a[4]) : -1;
    int r = ok(uit_doc_seek(D(a[0]), q, n, n_args > 2 ? mp_obj_is_true(a[2]) : 1, n_args > 3 && mp_obj_is_true(a[3]), cs));
    drain(o);
    return mp_obj_new_bool(r);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_seek_obj, 2, 5, doc_seek);

static mp_obj_t doc_count(mp_obj_t self)
{
    doc_obj_t *o = MP_OBJ_TO_PTR(self);
    int32_t cur, n;
    uit_doc_count(o->d, &cur, &n);
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(cur), MP_OBJ_NEW_SMALL_INT(n)};
    if (o->count != mp_const_none) {    // nothing moved: the same answer, nothing made
        mp_obj_t *was = ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(o->count))->items;
        if (was[0] == t[0] && was[1] == t[1])
            return o->count;
    }
    return o->count = mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_count_obj, doc_count);

// A template's field (uitree.DOC_FIELDS) as a handler reads it.
static mp_obj_t doc_field(mp_obj_t self, mp_obj_t name)
{
    doc_obj_t *o = MP_OBJ_TO_PTR(self);
    uit_doc_t *d = D(self);
    const char *f = mp_obj_str_get_str(name);
    char buf[96];
    int n = uit_doc_field(d, f, buf, sizeof buf);
    if (n == -2)
        return doc_can(o, f[4] == 'u' ? MP_QSTR_can_undo : MP_QSTR_can_redo, 0);
    if (n < 0)
        mp_raise_msg(&mp_type_AttributeError, MP_ERROR_TEXT("no such field"));
    if (!strcmp(f, "word"))
        return str_of(buf, (size_t)n);
    if (!strcmp(f, "can_undo") || !strcmp(f, "can_redo"))
        return mp_obj_new_bool(buf[0] == '1');
    return mp_obj_new_int(strtol(buf, NULL, 10));
}
static MP_DEFINE_CONST_FUN_OBJ_2(doc_field_obj, doc_field);

// A write as the trace shows it: the caret, the selection, the lines.
static mp_obj_t doc_summary(mp_obj_t self)
{
    char buf[64];
    int n = uit_doc_summary(D(self), buf, sizeof buf);
    return str_of(buf, (size_t)n);
}
static MP_DEFINE_CONST_FUN_OBJ_1(doc_summary_obj, doc_summary);

// adopt(journal, lang=None, wrap=None): its bursts' ops, undo and edits the host's, its rows
// coloured as `lang` and wrapped where `wrap`. Again with the same: nothing moves.
static mp_obj_t doc_adopt(size_t n_args, const mp_obj_t *a)
{
    doc_obj_t *o = MP_OBJ_TO_PTR(a[0]);
    uit_doc_t *d = D(a[0]);
    int moved = 0;
    if (o->journal != a[1]) {
        ok(uit_doc_close(d));
        drain(o);
        o->journal = a[1];
        d->journal = a[1] != mp_const_none;
        uit_doc_clear_undo(d);
        moved = 1;
    }
    if (n_args > 2 && a[2] != mp_const_none && !mp_obj_equal(o->lang, a[2])) {
        o->lang = a[2];
        const char *ln = mp_obj_str_get_str(a[2]);
        d->lang = UIT_DOC_SGR;
        for (int i = 0; i < 6; i++)
            if (!strcmp(ln, LANGS[i]))
                d->lang = (uint8_t)i;
        moved = 1;
    }
    if (n_args > 3 && a[3] != mp_const_none && d->wrap != mp_obj_is_true(a[3])) {
        d->wrap = mp_obj_is_true(a[3]);
        moved = 1;
    }
    if (moved)
        d->gen++;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(doc_adopt_obj, 2, 4, doc_adopt);

// -- attributes -------------------------------------------------------------------------------

static void doc_attr(mp_obj_t self, qstr attr, mp_obj_t *dest)
{
    doc_obj_t *o = MP_OBJ_TO_PTR(self);
    uit_doc_t *d = D(self);
    int32_t *word = attr == MP_QSTR_row ? &d->row : attr == MP_QSTR_col ? &d->col : attr == MP_QSTR_top ? &d->top
                  : attr == MP_QSTR_left ? &d->left : NULL;
    uint8_t *flag = attr == MP_QSTR_select_sticky ? &d->sticky : attr == MP_QSTR_read_only ? &d->read_only
                  : attr == MP_QSTR_wrap ? &d->wrap : attr == MP_QSTR_find_ci ? &d->find_ci : NULL;
    if (dest[0] == MP_OBJ_NULL) {
        if (word)
            dest[0] = MP_OBJ_NEW_SMALL_INT(*word);
        else if (flag)
            dest[0] = mp_obj_new_bool(*flag);
        else if (attr == MP_QSTR_lines)
            dest[0] = o->lines;
        else if (attr == MP_QSTR_edits)
            dest[0] = mp_obj_new_int_from_uint(d->edits);
        else if (attr == MP_QSTR_gen)
            dest[0] = mp_obj_new_int_from_uint(d->gen);
        else if (attr == MP_QSTR_dirty)
            dest[0] = mp_obj_new_bool(d->dirty);
        else if (attr == MP_QSTR_COLS)
            dest[0] = MP_OBJ_NEW_SMALL_INT(d->cols);
        else if (attr == MP_QSTR_ROWS)
            dest[0] = MP_OBJ_NEW_SMALL_INT(d->rows);
        else if (attr == MP_QSTR_sel) {
            if (d->sel_r < 0) {
                dest[0] = mp_const_none;
            } else {
                mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(d->sel_r), MP_OBJ_NEW_SMALL_INT(d->sel_c)};
                dest[0] = mp_obj_new_tuple(2, t);
            }
        } else if (attr == MP_QSTR_clip)
            dest[0] = o->clip;
        else if (attr == MP_QSTR_clipboard)
            dest[0] = str_of(d->clip, d->clip_n);
        else if (attr == MP_QSTR_journal)
            dest[0] = o->journal;
        else if (attr == MP_QSTR_lang)
            dest[0] = o->lang;
        else if (attr == MP_QSTR_find_q)
            dest[0] = str_of(d->find_q, d->find_n);
        else if (attr == MP_QSTR_can_undo)
            dest[0] = doc_can(o, attr, uit_doc_can_undo(d));
        else if (attr == MP_QSTR_can_redo)
            dest[0] = doc_can(o, attr, uit_doc_can_redo(d));
        else
            dest[1] = MP_OBJ_SENTINEL;      // a method: the type's table
        return;
    }
    if (dest[1] == MP_OBJ_NULL)
        return;                 // no deleting
    mp_obj_t v = dest[1];
    if (word)
        *word = mp_obj_get_int(v), d->gen++;
    else if (flag)
        *flag = mp_obj_is_true(v), d->gen++;
    else if (attr == MP_QSTR_gen)
        d->gen = (uint32_t)mp_obj_get_int(v);
    else if (attr == MP_QSTR_dirty) {
        d->dirty = mp_obj_is_true(v);
        if (d->dirty)
            d->edits++;
    } else if (attr == MP_QSTR_sel) {
        if (v == mp_const_none) {
            d->sel_r = -1;
        } else {
            mp_obj_t *t;
            mp_obj_get_array_fixed_n(v, 2, &t);
            d->sel_r = mp_obj_get_int(t[0]), d->sel_c = mp_obj_get_int(t[1]);
        }
        d->gen++;
    } else if (attr == MP_QSTR_clip)
        o->clip = v, o->clip_lost = mp_const_none;
    else if (attr == MP_QSTR_clipboard) {
        size_t n;
        const char *t = mp_obj_str_get_data(v, &n);
        char *c = UIT_MALLOC(n + 1);
        if (!c)
            mp_raise_type(&mp_type_MemoryError);
        memcpy(c, t, n);
        UIT_FREE(d->clip);
        d->clip = c, d->clip_n = (uint32_t)n;
    } else if (attr == MP_QSTR_find_q) {
        size_t n;
        const char *t = mp_obj_str_get_data(v, &n);
        ok(uit_doc_set_find(d, t, n));
    } else
        return;
    dest[0] = MP_OBJ_NULL;      // stored
}

static const mp_rom_map_elem_t doc_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&doc_del_obj) },
    { MP_ROM_QSTR(MP_QSTR_COLS), MP_ROM_INT(38) },
    { MP_ROM_QSTR(MP_QSTR_ROWS), MP_ROM_INT(20) },
    { MP_ROM_QSTR(MP_QSTR_INDENT), MP_ROM_QSTR(MP_QSTR___) },
    { MP_ROM_QSTR(MP_QSTR_MARGIN), MP_ROM_INT(UIT_DOC_MARGIN) },
    { MP_ROM_QSTR(MP_QSTR_text), MP_ROM_PTR(&doc_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_text), MP_ROM_PTR(&doc_set_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_line), MP_ROM_PTR(&doc_set_line_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_view_size), MP_ROM_PTR(&doc_set_view_size_obj) },
    { MP_ROM_QSTR(MP_QSTR_scroll), MP_ROM_PTR(&doc_scroll_obj) },
    { MP_ROM_QSTR(MP_QSTR_reveal), MP_ROM_PTR(&doc_reveal_obj) },
    { MP_ROM_QSTR(MP_QSTR__scroll), MP_ROM_PTR(&doc_reveal_obj) },
    { MP_ROM_QSTR(MP_QSTR_move), MP_ROM_PTR(&doc_move_obj) },
    { MP_ROM_QSTR(MP_QSTR_insert), MP_ROM_PTR(&doc_insert_obj) },
    { MP_ROM_QSTR(MP_QSTR_newline), MP_ROM_PTR(&doc_newline_obj) },
    { MP_ROM_QSTR(MP_QSTR_backspace), MP_ROM_PTR(&doc_backspace_obj) },
    { MP_ROM_QSTR(MP_QSTR_delete), MP_ROM_PTR(&doc_delete_obj) },
    { MP_ROM_QSTR(MP_QSTR_key), MP_ROM_PTR(&doc_key_obj) },
    { MP_ROM_QSTR(MP_QSTR_place), MP_ROM_PTR(&doc_place_obj) },
    { MP_ROM_QSTR(MP_QSTR_begin_select), MP_ROM_PTR(&doc_begin_select_obj) },
    { MP_ROM_QSTR(MP_QSTR_clear_select), MP_ROM_PTR(&doc_clear_select_obj) },
    { MP_ROM_QSTR(MP_QSTR_select_word), MP_ROM_PTR(&doc_select_word_obj) },
    { MP_ROM_QSTR(MP_QSTR_caret_word), MP_ROM_PTR(&doc_caret_word_obj) },
    { MP_ROM_QSTR(MP_QSTR_select_line), MP_ROM_PTR(&doc_select_line_obj) },
    { MP_ROM_QSTR(MP_QSTR_has_selection), MP_ROM_PTR(&doc_has_selection_obj) },
    { MP_ROM_QSTR(MP_QSTR_selection_bounds), MP_ROM_PTR(&doc_selection_bounds_obj) },
    { MP_ROM_QSTR(MP_QSTR_selected_text), MP_ROM_PTR(&doc_selected_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_delete_selection), MP_ROM_PTR(&doc_delete_selection_obj) },
    { MP_ROM_QSTR(MP_QSTR_copy), MP_ROM_PTR(&doc_copy_obj) },
    { MP_ROM_QSTR(MP_QSTR_cut), MP_ROM_PTR(&doc_cut_obj) },
    { MP_ROM_QSTR(MP_QSTR_cut_line), MP_ROM_PTR(&doc_cut_line_obj) },
    { MP_ROM_QSTR(MP_QSTR_duplicate_lines), MP_ROM_PTR(&doc_duplicate_lines_obj) },
    { MP_ROM_QSTR(MP_QSTR_word_end), MP_ROM_PTR(&doc_word_end_obj) },
    { MP_ROM_QSTR(MP_QSTR_delete_word), MP_ROM_PTR(&doc_delete_word_obj) },
    { MP_ROM_QSTR(MP_QSTR_move_word), MP_ROM_PTR(&doc_move_word_obj) },
    { MP_ROM_QSTR(MP_QSTR_jump), MP_ROM_PTR(&doc_jump_obj) },
    { MP_ROM_QSTR(MP_QSTR_select_all), MP_ROM_PTR(&doc_select_all_obj) },
    { MP_ROM_QSTR(MP_QSTR_paste_text), MP_ROM_PTR(&doc_paste_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_paste), MP_ROM_PTR(&doc_paste_obj) },
    { MP_ROM_QSTR(MP_QSTR_insert_text), MP_ROM_PTR(&doc_insert_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_indent_selection), MP_ROM_PTR(&doc_indent_selection_obj) },
    { MP_ROM_QSTR(MP_QSTR_outdent_selection), MP_ROM_PTR(&doc_outdent_selection_obj) },
    { MP_ROM_QSTR(MP_QSTR_find), MP_ROM_PTR(&doc_find_obj) },
    { MP_ROM_QSTR(MP_QSTR_word_prefix), MP_ROM_PTR(&doc_word_prefix_obj) },
    { MP_ROM_QSTR(MP_QSTR_buffer_words), MP_ROM_PTR(&doc_buffer_words_obj) },
    { MP_ROM_QSTR(MP_QSTR_completions), MP_ROM_PTR(&doc_completions_obj) },
    { MP_ROM_QSTR(MP_QSTR_complete), MP_ROM_PTR(&doc_complete_obj) },
    { MP_ROM_QSTR(MP_QSTR_def_symbols), MP_ROM_PTR(&doc_def_symbols_obj) },
    { MP_ROM_QSTR(MP_QSTR_goto_row), MP_ROM_PTR(&doc_goto_row_obj) },
    { MP_ROM_QSTR(MP_QSTR_burst_open), MP_ROM_PTR(&doc_burst_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_pending), MP_ROM_PTR(&doc_pending_obj) },
    { MP_ROM_QSTR(MP_QSTR_take_burst), MP_ROM_PTR(&doc_take_burst_obj) },
    { MP_ROM_QSTR(MP_QSTR_type), MP_ROM_PTR(&doc_type_obj) },
    { MP_ROM_QSTR(MP_QSTR_word_delete), MP_ROM_PTR(&doc_word_delete_obj) },
    { MP_ROM_QSTR(MP_QSTR_step), MP_ROM_PTR(&doc_step_obj) },
    { MP_ROM_QSTR(MP_QSTR_close_burst), MP_ROM_PTR(&doc_close_burst_obj) },
    { MP_ROM_QSTR(MP_QSTR_drain), MP_ROM_PTR(&doc_drain_obj) },
    { MP_ROM_QSTR(MP_QSTR_undo), MP_ROM_PTR(&doc_undo_obj) },
    { MP_ROM_QSTR(MP_QSTR_redo), MP_ROM_PTR(&doc_redo_obj) },
    { MP_ROM_QSTR(MP_QSTR_place_at), MP_ROM_PTR(&doc_place_at_obj) },
    { MP_ROM_QSTR(MP_QSTR_take_word), MP_ROM_PTR(&doc_take_word_obj) },
    { MP_ROM_QSTR(MP_QSTR_select), MP_ROM_PTR(&doc_select_obj) },
    { MP_ROM_QSTR(MP_QSTR_seek), MP_ROM_PTR(&doc_seek_obj) },
    { MP_ROM_QSTR(MP_QSTR_count), MP_ROM_PTR(&doc_count_obj) },
    { MP_ROM_QSTR(MP_QSTR_field), MP_ROM_PTR(&doc_field_obj) },
    { MP_ROM_QSTR(MP_QSTR_summary), MP_ROM_PTR(&doc_summary_obj) },
    { MP_ROM_QSTR(MP_QSTR_adopt), MP_ROM_PTR(&doc_adopt_obj) },
};
static MP_DEFINE_CONST_DICT(doc_locals, doc_locals_table);

MP_DEFINE_CONST_OBJ_TYPE(moy_uitree_doc_type, MP_QSTR_Doc, MP_TYPE_FLAG_NONE, make_new, doc_make_new,
                         attr, doc_attr, locals_dict, &doc_locals);

// -- its lines: a sequence over the buffer, and moy_ui's text view reads them in place ---------

static const uint8_t *lines_get(void *src, int32_t i, size_t *n)
{
    return (const uint8_t *)uit_doc_line((const uit_doc_t *)src, i, n);
}

static void lines_of(mp_obj_t self, moy_ui_lines_t *L)
{
    uit_doc_t *d = D(((lines_obj_t *)MP_OBJ_TO_PTR(self))->doc);
    L->src = d, L->n = d->nl, L->get = lines_get;
}

static const moy_ui_lines_p_t lines_p = {MP_QSTR_moy_ui_lines, lines_of};

static mp_obj_t lines_subscr(mp_obj_t self, mp_obj_t index, mp_obj_t value)
{
    uit_doc_t *d = D(((lines_obj_t *)MP_OBJ_TO_PTR(self))->doc);
    if (value == MP_OBJ_SENTINEL && mp_obj_is_type(index, &mp_type_slice)) {   // a list of those lines
        mp_bound_slice_t b;
        if (!mp_seq_get_fast_slice_indexes((size_t)d->nl, index, &b))
            mp_raise_ValueError(MP_ERROR_TEXT("moy_uitree: a slice of lines takes no step"));
        size_t m = b.stop > b.start ? b.stop - b.start : 0;
        mp_obj_t out = mp_obj_new_list(m, NULL);
        mp_obj_t *items = ((mp_obj_list_t *)MP_OBJ_TO_PTR(out))->items;
        for (size_t k = 0; k < m; k++) {
            size_t n;
            const char *p = uit_doc_line(d, (int32_t)(b.start + k), &n);
            items[k] = str_of(p, n);
        }
        return out;
    }
    size_t i = mp_get_index(&lines_type, (size_t)d->nl, index, false);
    if (value == MP_OBJ_SENTINEL) {
        size_t n;
        const char *p = uit_doc_line(d, (int32_t)i, &n);
        return str_of(p, n);
    }
    if (value == MP_OBJ_NULL)
        mp_raise_TypeError(MP_ERROR_TEXT("moy_uitree: a line is not deleted"));
    size_t n;
    const char *t = mp_obj_str_get_data(value, &n);
    ok(uit_doc_set_line(d, (int32_t)i, t, n));
    return mp_const_none;
}

// == a list or tuple of the same lines
static mp_obj_t lines_binary(mp_binary_op_t op, mp_obj_t self, mp_obj_t other)
{
    if (op != MP_BINARY_OP_EQUAL)
        return MP_OBJ_NULL;
    if (other == self)
        return mp_const_true;
    uit_doc_t *d = D(((lines_obj_t *)MP_OBJ_TO_PTR(self))->doc);
    if (mp_obj_is_type(other, &lines_type)) {       // another document's lines
        uit_doc_t *d2 = D(((lines_obj_t *)MP_OBJ_TO_PTR(other))->doc);
        if (d2->nl != d->nl)
            return mp_const_false;
        for (int32_t i = 0; i < d->nl; i++) {
            size_t n, k;
            const char *p = uit_doc_line(d, i, &n), *q = uit_doc_line(d2, i, &k);
            if (k != n || memcmp(p, q, n))
                return mp_const_false;
        }
        return mp_const_true;
    }
    if (!mp_obj_is_type(other, &mp_type_list) && !mp_obj_is_type(other, &mp_type_tuple))
        return mp_const_false;
    size_t m;
    mp_obj_t *items;
    mp_obj_get_array(other, &m, &items);
    if (m != (size_t)d->nl)
        return mp_const_false;
    for (size_t i = 0; i < m; i++) {
        size_t n, k;
        const char *p = uit_doc_line(d, (int32_t)i, &n);
        if (!mp_obj_is_str(items[i]))
            return mp_const_false;
        const char *q = mp_obj_str_get_data(items[i], &k);
        if (k != n || memcmp(p, q, n))
            return mp_const_false;
    }
    return mp_const_true;
}

static mp_obj_t lines_unary(mp_unary_op_t op, mp_obj_t self)
{
    uit_doc_t *d = D(((lines_obj_t *)MP_OBJ_TO_PTR(self))->doc);
    if (op == MP_UNARY_OP_LEN)
        return MP_OBJ_NEW_SMALL_INT(d->nl);
    if (op == MP_UNARY_OP_BOOL)
        return mp_const_true;
    return MP_OBJ_NULL;
}

static mp_obj_t lines_iter(mp_obj_t self, mp_obj_iter_buf_t *buf)
{
    uit_doc_t *d = D(((lines_obj_t *)MP_OBJ_TO_PTR(self))->doc);
    mp_obj_t t = mp_obj_new_tuple((size_t)d->nl, NULL);
    mp_obj_tuple_t *tt = MP_OBJ_TO_PTR(t);
    for (int32_t i = 0; i < d->nl; i++) {
        size_t n;
        const char *p = uit_doc_line(d, i, &n);
        tt->items[i] = str_of(p, n);
    }
    return mp_getiter(t, buf);
}

// lines.hashes(): a tuple of each line's hash (uit_doc_hashes), no line made a string
static mp_obj_t lines_hashes(mp_obj_t self)
{
    uit_doc_t *d = D(((lines_obj_t *)MP_OBJ_TO_PTR(self))->doc);
    size_t n = (size_t)d->nl;
    uint32_t *h = m_new(uint32_t, n ? n : 1);
    uit_doc_hashes(d, h);
    mp_obj_t t = mp_obj_new_tuple(n, NULL);
    mp_obj_tuple_t *tt = MP_OBJ_TO_PTR(t);
    for (size_t i = 0; i < n; i++)
        tt->items[i] = MP_OBJ_NEW_SMALL_INT(h[i]);
    m_del(uint32_t, h, n ? n : 1);
    return t;
}
static MP_DEFINE_CONST_FUN_OBJ_1(lines_hashes_obj, lines_hashes);

// lines.diff(old, nold, rows): uit_doc_hash_diff over the array('I') `old`
// (room for every line) and the array('i') `rows`
static mp_obj_t lines_diff(size_t n_args, const mp_obj_t *args)
{
    uit_doc_t *d = D(((lines_obj_t *)MP_OBJ_TO_PTR(args[0]))->doc);
    mp_buffer_info_t ob, rb;
    mp_get_buffer_raise(args[1], &ob, MP_BUFFER_RW);
    mp_get_buffer_raise(args[3], &rb, MP_BUFFER_RW);
    if (ob.len < (size_t)d->nl * sizeof(uint32_t) || rb.len < 2 * sizeof(int32_t))
        mp_raise_ValueError(MP_ERROR_TEXT("no room"));
    return MP_OBJ_NEW_SMALL_INT(uit_doc_hash_diff(d, ob.buf, mp_obj_get_int(args[2]), rb.buf,
                                                  (int32_t)(rb.len / sizeof(int32_t))));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(lines_diff_obj, 4, 4, lines_diff);

static const mp_rom_map_elem_t lines_locals[] = {
    { MP_ROM_QSTR(MP_QSTR_hashes), MP_ROM_PTR(&lines_hashes_obj) },
    { MP_ROM_QSTR(MP_QSTR_diff), MP_ROM_PTR(&lines_diff_obj) },
};
static MP_DEFINE_CONST_DICT(lines_locals_dict, lines_locals);

static MP_DEFINE_CONST_OBJ_TYPE(lines_type, MP_QSTR_Lines, MP_TYPE_FLAG_ITER_IS_GETITER, subscr, lines_subscr,
                                unary_op, lines_unary, binary_op, lines_binary, iter, lines_iter, protocol, &lines_p,
                                locals_dict, &lines_locals_dict);
