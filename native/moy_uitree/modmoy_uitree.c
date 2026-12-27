// The module `moy_uitree`: the UI engine (moy_uitree.h) as one object a
// front end drives, `Engine()`, its methods those of the host's binding
// (runtime/host/moy_uitree_binding.py's Engine), name for name. A call
// answers what the C answers; a negative answer's text is `error()`.
// `frame(ctx, cv, look, ...)` reaches the toolkit's context and sink through
// the board module's moy_ui_mp_ctx / moy_ui_mp_sink.
#include <string.h>

#include "py/obj.h"
#include "py/objstr.h"
#include "py/runtime.h"

#include "moy_uitree.h"

moy_ui_ctx_t *moy_ui_mp_ctx(mp_obj_t ctx);
void moy_ui_mp_sink(moy_ui_sink_t *s, mp_obj_t cv, mp_obj_t look);

extern const mp_obj_type_t moy_uitree_doc_type;     // modmoy_uitree_doc.c

enum { PIC_NAMES = 96, PIC_R = 12 };

typedef struct {
    mp_obj_base_t base;
    uit_t *e;
    mp_obj_t draw;              // on_draw's function: (node, x, y, w, h)
    mp_obj_t pic;               // on_pic's function: (node, pic, rect or None)
    mp_obj_t raised;            // what it raised inside a frame, raised again after it
    mp_obj_t src;               // pics_on's function: (pic, w, h, lend) -> its source
    mp_obj_t src_got;           // what it answered last, kept while the body copies it
    // what on_pic is handed, made once: the tile's tuple, written in place each call, and
    // the picture names handed last, most recent first (a name again is the same str), so
    // a frame of pictures allocates nothing
    mp_obj_t pic_r;
    mp_obj_t pic_s[PIC_NAMES];
    mp_obj_t ev;                // what next() answers, made once and written in place each call
    mp_obj_t docs;              // the documents the states hold (set_doc): slot -> Doc, kept alive
} eng_obj_t;

static uit_t *eng(mp_obj_t self)
{
    eng_obj_t *o = MP_OBJ_TO_PTR(self);
    if (o->e == NULL)
        mp_raise_ValueError(MP_ERROR_TEXT("moy_uitree: engine freed"));
    uit_use(o->e);
    return o->e;
}

static const char *str_or_null(mp_obj_t v, size_t *n)
{
    if (v == mp_const_none) {
        if (n)
            *n = 0;
        return NULL;
    }
    size_t m;
    const char *s = mp_obj_is_str(v) ? mp_obj_str_get_data(v, &m) : NULL;
    if (s == NULL) {
        mp_buffer_info_t bi;
        mp_get_buffer_raise(v, &bi, MP_BUFFER_READ);
        s = bi.buf;
        m = bi.len;
    }
    if (n)
        *n = m;
    return s;
}

// A NUL-terminated copy for the C calls that take a const char *: a str's
// data is NUL-terminated in MicroPython, a bytes object's too.
#define CSTR(v) str_or_null((v), NULL)

static mp_obj_t eng_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args)
{
    // Engine(lasting=False): a store its host keeps for the board's life (uit_new)
    mp_arg_check_num(n_args, n_kw, 0, 1, false);
    int lasting = n_args > 0 && mp_obj_is_true(args[0]);
    eng_obj_t *o = mp_obj_malloc_with_finaliser(eng_obj_t, type);
    o->e = uit_new(lasting);
    o->draw = o->pic = o->raised = o->pic_r = o->src = o->src_got = o->docs = o->ev = MP_OBJ_NULL;
    for (int i = 0; i < PIC_NAMES; i++)
        o->pic_s[i] = MP_OBJ_NULL;
    if (o->e == NULL)
        mp_raise_type(&mp_type_MemoryError);
    mp_obj_t t[5] = {0};
    o->ev = mp_obj_new_tuple(5, t);     // next()'s answer, made with the engine: a frame's event makes none
    return MP_OBJ_FROM_PTR(o);
}

static mp_obj_t eng_del(mp_obj_t self)
{
    eng_obj_t *o = MP_OBJ_TO_PTR(self);
    uit_free(o->e);
    o->e = NULL;
    o->draw = o->pic = o->raised = o->pic_r = o->src = o->src_got = o->docs = o->ev = MP_OBJ_NULL;
    for (int i = 0; i < PIC_NAMES; i++)
        o->pic_s[i] = MP_OBJ_NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_del_obj, eng_del);

static mp_obj_t eng_error(mp_obj_t self)
{
    const char *s = uit_error(eng(self));
    return mp_obj_new_str(s, strlen(s));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_error_obj, eng_error);

static mp_obj_t eng_error_code(mp_obj_t self)
{
    const char *s = uit_error_code(eng(self));
    return mp_obj_new_str(s, strlen(s));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_error_code_obj, eng_error_code);

static mp_obj_t eng_error_fix(mp_obj_t self)
{
    const char *s = uit_error_fix(eng(self));
    return mp_obj_new_str(s, strlen(s));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_error_fix_obj, eng_error_fix);

static mp_obj_t eng_error_node(mp_obj_t self)
{
    return MP_OBJ_NEW_SMALL_INT(uit_error_node(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_error_node_obj, eng_error_node);

static mp_obj_t eng_state(size_t n, const mp_obj_t *a)
{
    (void)n;
    size_t vn;
    const char *v = str_or_null(a[3], &vn);
    return MP_OBJ_NEW_SMALL_INT(uit_state(eng(a[0]), CSTR(a[1]), mp_obj_get_int(a[2]), v, vn));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_state_obj, 4, 4, eng_state);

static mp_obj_t eng_model(size_t n, const mp_obj_t *a)
{
    (void)n;
    size_t nn, tn;
    const char *names = str_or_null(a[2], &nn);
    const char *types = str_or_null(a[3], &tn);
    return MP_OBJ_NEW_SMALL_INT(uit_model(eng(a[0]), mp_obj_get_int(a[1]), names, nn, (const uint8_t *)types,
                                          (int)tn, mp_obj_get_int(a[4])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_model_obj, 5, 5, eng_model);

static mp_obj_t eng_field_enum(size_t n, const mp_obj_t *a)
{
    (void)n;
    size_t vn;
    const char *v = str_or_null(a[3], &vn);
    return MP_OBJ_NEW_SMALL_INT(uit_field_enum(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), v, vn));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_field_enum_obj, 4, 4, eng_field_enum);

static mp_obj_t eng_row_of(mp_obj_t self, mp_obj_t slot, mp_obj_t model)
{
    return MP_OBJ_NEW_SMALL_INT(uit_row_of(eng(self), mp_obj_get_int(slot), mp_obj_get_int(model)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_row_of_obj, eng_row_of);

static mp_obj_t eng_action_row(mp_obj_t self, mp_obj_t a, mp_obj_t slot)
{
    return MP_OBJ_NEW_SMALL_INT(uit_action_row(eng(self), mp_obj_get_int(a), mp_obj_get_int(slot)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_action_row_obj, eng_action_row);

static mp_obj_t eng_action_chars(mp_obj_t self, mp_obj_t a, mp_obj_t chars)
{
    return MP_OBJ_NEW_SMALL_INT(uit_action_chars(eng(self), mp_obj_get_int(a), CSTR(chars)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_action_chars_obj, eng_action_chars);

static mp_obj_t eng_labels(size_t n, const mp_obj_t *a)
{
    (void)n;
    size_t kn, wn;
    const char *k = str_or_null(a[2], &kn);
    const char *w = str_or_null(a[3], &wn);
    return MP_OBJ_NEW_SMALL_INT(uit_labels(eng(a[0]), CSTR(a[1]), k, kn, w, wn));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_labels_obj, 4, 4, eng_labels);

static mp_obj_t eng_derive(size_t n, const mp_obj_t *a)
{
    (void)n;
    return MP_OBJ_NEW_SMALL_INT(uit_derive(eng(a[0]), mp_obj_get_int(a[1]), CSTR(a[2]), mp_obj_get_int(a[3])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_derive_obj, 4, 4, eng_derive);

static mp_obj_t eng_derive_settle(mp_obj_t self)
{
    return MP_OBJ_NEW_SMALL_INT(uit_derive_settle(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_derive_settle_obj, eng_derive_settle);

// derive_reads(slot) -> the slots the derive reads, a tuple
static mp_obj_t eng_derive_reads(mp_obj_t self, mp_obj_t slot)
{
    int16_t r[32];
    int n = uit_derive_reads(eng(self), mp_obj_get_int(slot), r, 32);
    n = n < 0 ? 0 : n > 32 ? 32 : n;
    mp_obj_t items[32];
    for (int i = 0; i < n; i++)
        items[i] = MP_OBJ_NEW_SMALL_INT(r[i]);
    return mp_obj_new_tuple((size_t)n, items);
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_derive_reads_obj, eng_derive_reads);

static mp_obj_t eng_expr(mp_obj_t self, mp_obj_t src, mp_obj_t cond)
{
    return MP_OBJ_NEW_SMALL_INT(uit_expr(eng(self), CSTR(src), mp_obj_get_int(cond)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_expr_obj, eng_expr);

static mp_obj_t eng_expr_holds(mp_obj_t self, mp_obj_t x)
{
    return MP_OBJ_NEW_SMALL_INT(uit_expr_holds(eng(self), mp_obj_get_int(x)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_expr_holds_obj, eng_expr_holds);

static mp_obj_t eng_action_holds(mp_obj_t self, mp_obj_t a)
{
    return MP_OBJ_NEW_SMALL_INT(uit_action_holds(eng(self), mp_obj_get_int(a)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_action_holds_obj, eng_action_holds);

static mp_obj_t eng_expr_text(mp_obj_t self, mp_obj_t x)
{
    size_t n = 0;
    const char *s = uit_expr_text(eng(self), mp_obj_get_int(x), &n);
    return mp_obj_new_str(s, n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_expr_text_obj, eng_expr_text);

static mp_obj_t eng_action(size_t n, const mp_obj_t *a)
{
    (void)n;
    return MP_OBJ_NEW_SMALL_INT(uit_action(eng(a[0]), CSTR(a[1]), CSTR(a[2]), CSTR(a[3]), CSTR(a[4]),
                                           mp_obj_get_int(a[5]), mp_obj_get_int(a[6]), CSTR(a[7]), CSTR(a[8])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_action_obj, 9, 9, eng_action);

static mp_obj_t eng_run(mp_obj_t self, mp_obj_t what, mp_obj_t node)
{
    return MP_OBJ_NEW_SMALL_INT(uit_run(eng(self), mp_obj_get_int(what), mp_obj_get_int(node)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_run_obj, eng_run);

static mp_obj_t eng_running(mp_obj_t self)
{
    return MP_OBJ_NEW_SMALL_INT(uit_running(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_running_obj, eng_running);

static mp_obj_t eng_write(mp_obj_t self, mp_obj_t slot)
{
    return MP_OBJ_NEW_SMALL_INT(uit_write(eng(self), mp_obj_get_int(slot)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_write_obj, eng_write);

static mp_obj_t eng_read(mp_obj_t self, mp_obj_t slot)
{
    return MP_OBJ_NEW_SMALL_INT(uit_read(eng(self), mp_obj_get_int(slot)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_read_obj, eng_read);

static mp_obj_t eng_command(mp_obj_t self, mp_obj_t op, mp_obj_t name)
{
    return MP_OBJ_NEW_SMALL_INT(uit_command(eng(self), mp_obj_get_int(op), CSTR(name)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_command_obj, eng_command);

static mp_obj_t eng_set_int(mp_obj_t self, mp_obj_t slot, mp_obj_t v)
{
    return MP_OBJ_NEW_SMALL_INT(uit_set_int(eng(self), mp_obj_get_int(slot), mp_obj_get_int(v)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_set_int_obj, eng_set_int);

static mp_obj_t eng_set_num(mp_obj_t self, mp_obj_t slot, mp_obj_t v)
{
#if MICROPY_PY_BUILTINS_FLOAT
    return MP_OBJ_NEW_SMALL_INT(uit_set_num(eng(self), mp_obj_get_int(slot), mp_obj_get_float_to_d(v)));
#else
    return MP_OBJ_NEW_SMALL_INT(uit_set_num(eng(self), mp_obj_get_int(slot), mp_obj_get_int(v)));
#endif
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_set_num_obj, eng_set_num);

static mp_obj_t eng_set_absent(mp_obj_t self, mp_obj_t slot)
{
    return MP_OBJ_NEW_SMALL_INT(uit_set_absent(eng(self), mp_obj_get_int(slot)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_set_absent_obj, eng_set_absent);

static mp_obj_t eng_set_text(mp_obj_t self, mp_obj_t slot, mp_obj_t v)
{
    size_t vn;
    const char *s = str_or_null(v, &vn);
    return MP_OBJ_NEW_SMALL_INT(uit_set_text(eng(self), mp_obj_get_int(slot), s ? s : "", vn));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_set_text_obj, eng_set_text);

static mp_obj_t eng_set_model(size_t n, const mp_obj_t *a)
{
    (void)n;
    size_t rn;
    const char *raw = str_or_null(a[3], &rn);
    return MP_OBJ_NEW_SMALL_INT(uit_set_model(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                                              raw ? raw : "", rn));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_set_model_obj, 4, 4, eng_set_model);

// model_append(slot, n, raw): n rows after the model's own; model_row(slot, row, raw): one row again.
static mp_obj_t eng_model_append(size_t n, const mp_obj_t *a)
{
    (void)n;
    size_t rn;
    const char *raw = str_or_null(a[3], &rn);
    return MP_OBJ_NEW_SMALL_INT(uit_model_append(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                                                 raw ? raw : "", rn));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_model_append_obj, 4, 4, eng_model_append);

static mp_obj_t eng_model_row(size_t n, const mp_obj_t *a)
{
    (void)n;
    size_t rn;
    const char *raw = str_or_null(a[3], &rn);
    return MP_OBJ_NEW_SMALL_INT(uit_model_row(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                                              raw ? raw : "", rn));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_model_row_obj, 4, 4, eng_model_row);

// offer(slots, keys, got, moved): a host's values outside a handler, got[keys[i]] for
// slots[i] (an int or a bool, else a text), each written where it differs from the store's;
// moved[i] 1 where it did. Answers how many moved, or the first error.
static mp_obj_t eng_offer(size_t n_args, const mp_obj_t *a)
{
    (void)n_args;
    uit_t *e = eng(a[0]);
    size_t ns, nk;
    mp_obj_t *sl, *kl;
    mp_obj_get_array(a[1], &ns, &sl);
    mp_obj_get_array(a[2], &nk, &kl);
    if (!mp_obj_is_type(a[3], &mp_type_dict))
        mp_raise_TypeError(MP_ERROR_TEXT("offer: a dict"));
    mp_buffer_info_t mb;
    mp_get_buffer_raise(a[4], &mb, MP_BUFFER_WRITE);
    if (nk < ns || mb.len < ns)
        return MP_OBJ_NEW_SMALL_INT(UIT_E_ARG);
    uint8_t *moved = mb.buf;
    int n = 0;
    for (size_t i = 0; i < ns; i++) {
        mp_obj_t v = mp_obj_dict_get(a[3], kl[i]);
        int slot = mp_obj_get_int(sl[i]), r;
        if (mp_obj_is_str(v)) {
            size_t vn;
            const char *t = mp_obj_str_get_data(v, &vn);
            r = uit_offer_text(e, slot, t, vn);
        } else {
            r = uit_offer_int(e, slot, mp_obj_get_int(v));
        }
        if (r < 0)
            return MP_OBJ_NEW_SMALL_INT(r);
        moved[i] = (uint8_t)r;
        n += r;
    }
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_offer_obj, 5, 5, eng_offer);

static mp_obj_t eng_get_int(mp_obj_t self, mp_obj_t slot)
{
    return mp_obj_new_int(uit_get_int(eng(self), mp_obj_get_int(slot)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_get_int_obj, eng_get_int);

static mp_obj_t eng_get_text(mp_obj_t self, mp_obj_t slot)
{
    size_t n = 0;
    const char *s = uit_get_text(eng(self), mp_obj_get_int(slot), &n);
    return s ? mp_obj_new_str(s, n) : MP_OBJ_NEW_QSTR(MP_QSTR_);
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_get_text_obj, eng_get_text);

static mp_obj_t eng_get_cell(size_t n_args, const mp_obj_t *a)
{
    const char *s = uit_get_cell(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]));
    return s ? mp_obj_new_str(s, strlen(s)) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_get_cell_obj, 4, 4, eng_get_cell);

static mp_obj_t eng_build_begin(mp_obj_t self, mp_obj_t pid)
{
    uit_build_begin(eng(self), CSTR(pid));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_build_begin_obj, eng_build_begin);

static mp_obj_t eng_node(size_t n, const mp_obj_t *a)
{
    (void)n;
    return MP_OBJ_NEW_SMALL_INT(uit_node(eng(a[0]), mp_obj_get_int(a[1]), CSTR(a[2]), mp_obj_get_int(a[3])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_node_obj, 4, 4, eng_node);

static mp_obj_t eng_prop(size_t n, const mp_obj_t *a)
{
    (void)n;
    return MP_OBJ_NEW_SMALL_INT(uit_prop(eng(a[0]), mp_obj_get_int(a[1]), CSTR(a[2]), CSTR(a[3]), CSTR(a[4])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_prop_obj, 5, 5, eng_prop);

static mp_obj_t eng_node_action(mp_obj_t self, mp_obj_t node, mp_obj_t act)
{
    return MP_OBJ_NEW_SMALL_INT(uit_node_action(eng(self), mp_obj_get_int(node), mp_obj_get_int(act)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_node_action_obj, eng_node_action);

static mp_obj_t eng_build_end(mp_obj_t self)
{
    return MP_OBJ_NEW_SMALL_INT(uit_build_end(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_build_end_obj, eng_build_end);

static mp_obj_t eng_open(mp_obj_t self)
{
    uit_open(eng(self));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_open_obj, eng_open);

static mp_obj_t eng_close(mp_obj_t self)
{
    uit_close(eng(self));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_close_obj, eng_close);

// slides(ctx, name): uit_slides, `name` the page shown now, "" the store's own
static mp_obj_t eng_slides(mp_obj_t self, mp_obj_t ctx, mp_obj_t name)
{
    const char *next = CSTR(name);
    return MP_OBJ_NEW_SMALL_INT(uit_slides(eng(self), moy_ui_mp_ctx(ctx), *next ? next : NULL));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_slides_obj, eng_slides);

static mp_obj_t eng_want_focus(mp_obj_t self, mp_obj_t key)
{
    return MP_OBJ_NEW_SMALL_INT(uit_want_focus(eng(self), CSTR(key)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_want_focus_obj, eng_want_focus);

static mp_obj_t eng_focus_missed(mp_obj_t self)
{
    return MP_OBJ_NEW_SMALL_INT(uit_focus_missed(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_focus_missed_obj, eng_focus_missed);

static mp_obj_t eng_set_placed(mp_obj_t self, mp_obj_t on)
{
    uit_set_placed(eng(self), mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_set_placed_obj, eng_set_placed);

// ground(x, y, w, h): the box the page's ground covers (w 0: none)
static mp_obj_t eng_ground(size_t n, const mp_obj_t *a)
{
    (void)n;
    uit_set_ground(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
                   mp_obj_get_int(a[4]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_ground_obj, 5, 5, eng_ground);

// band_extra(text): the items its host adds to the band before Back, NUL-separated
static mp_obj_t eng_band_extra(mp_obj_t self, mp_obj_t t)
{
    size_t n;
    const char *s = mp_obj_str_get_data(t, &n);
    uit_set_band_extra(eng(self), s, n);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_band_extra_obj, eng_band_extra);

// place(x, y, w, h, flags, fs): the layout alone, nothing drawn
static mp_obj_t eng_place(size_t n, const mp_obj_t *a)
{
    (void)n;
    return MP_OBJ_NEW_SMALL_INT(uit_place(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                                          mp_obj_get_int(a[3]), mp_obj_get_int(a[4]), mp_obj_get_int(a[5]),
                                          mp_obj_get_int(a[6])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_place_obj, 7, 7, eng_place);

// rect(key) -> (x, y, w, h) where it was placed last, else None
static mp_obj_t eng_rect(mp_obj_t self, mp_obj_t key)
{
    int32_t r[4];
    if (!uit_rect(eng(self), CSTR(key), r))
        return mp_const_none;
    mp_obj_t t[4] = {MP_OBJ_NEW_SMALL_INT(r[0]), MP_OBJ_NEW_SMALL_INT(r[1]), MP_OBJ_NEW_SMALL_INT(r[2]),
                     MP_OBJ_NEW_SMALL_INT(r[3])};
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_rect_obj, eng_rect);

// hit(key, x, y) -> its (x, y, w, h) where the last frame showed it under (x, y), else None
static mp_obj_t eng_hit(size_t n, const mp_obj_t *a)
{
    (void)n;
    int32_t r[4];
    if (!uit_hit(eng(a[0]), CSTR(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]), r))
        return mp_const_none;
    mp_obj_t t[4] = {MP_OBJ_NEW_SMALL_INT(r[0]), MP_OBJ_NEW_SMALL_INT(r[1]), MP_OBJ_NEW_SMALL_INT(r[2]),
                     MP_OBJ_NEW_SMALL_INT(r[3])};
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_hit_obj, 4, 4, eng_hit);

// cond_of(node, name) -> 1, 0, or -1 where the node has no such condition
static mp_obj_t eng_cond_of(mp_obj_t self, mp_obj_t node, mp_obj_t name)
{
    return MP_OBJ_NEW_SMALL_INT(uit_cond_of(eng(self), mp_obj_get_int(node), CSTR(name)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_cond_of_obj, eng_cond_of);

// anchor(name, x, y, w, h): a part's rect placed this frame, a popover's anchor= may name
static mp_obj_t eng_anchor(size_t n, const mp_obj_t *a)
{
    (void)n;
    uit_anchor(eng(a[0]), CSTR(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]), mp_obj_get_int(a[4]),
               mp_obj_get_int(a[5]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_anchor_obj, 6, 6, eng_anchor);

// set_doc(slot, doc): document state `slot` holds `doc` (a moy_uitree.Doc), None none
struct uit_doc *moy_uitree_doc_of(mp_obj_t v);
static mp_obj_t eng_set_doc(mp_obj_t self, mp_obj_t slot, mp_obj_t doc)
{
    eng_obj_t *o = MP_OBJ_TO_PTR(self);
    struct uit_doc *d = doc == mp_const_none ? NULL : moy_uitree_doc_of(doc);
    if (doc != mp_const_none && d == NULL)
        mp_raise_TypeError(MP_ERROR_TEXT("moy_uitree: set_doc takes a Doc"));
    int r = uit_set_doc(eng(self), mp_obj_get_int(slot), d);
    if (r == 0) {
        if (o->docs == MP_OBJ_NULL)
            o->docs = mp_obj_new_dict(1);
        if (doc == mp_const_none)
            mp_obj_dict_delete(o->docs, slot);
        else
            mp_obj_dict_store(o->docs, slot, doc);
    }
    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_set_doc_obj, eng_set_doc);

// doc_keys(typed, mods, arrows, ev, flags) -> uit_doc_keys' answer
static mp_obj_t eng_doc_keys(size_t n, const mp_obj_t *a)
{
    (void)n;
    return MP_OBJ_NEW_SMALL_INT(uit_doc_keys(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                                             mp_obj_get_int(a[3]), mp_obj_get_int(a[4]), mp_obj_get_int(a[5])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_doc_keys_obj, 6, 6, eng_doc_keys);

// te_keys(flags) -> the key of the text editor the keys reach, None none
static mp_obj_t eng_te_keys(mp_obj_t self, mp_obj_t flags)
{
    char buf[96];
    if (uit_te_keys(eng(self), mp_obj_get_int(flags), buf, sizeof buf) < 0)
        return mp_const_none;
    size_t n = strlen(buf);
    qstr q = qstr_find_strn(buf, n);      // a key the app's code spells: its qstr, nothing made
    return q != MP_QSTRnull ? MP_OBJ_NEW_QSTR(q) : mp_obj_new_str(buf, n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_te_keys_obj, eng_te_keys);

// te_view(key, out) -> whether text editor `key` drew: its UIT_TE_* words into array('i') out
static mp_obj_t eng_te_view(mp_obj_t self, mp_obj_t key, mp_obj_t out)
{
    mp_buffer_info_t b;
    mp_get_buffer_raise(out, &b, MP_BUFFER_WRITE);
    if (b.len < UIT_TE_N * sizeof(int32_t))
        mp_raise_ValueError(MP_ERROR_TEXT("moy_uitree: te_view's words"));
    return mp_obj_new_bool(uit_te_view(eng(self), CSTR(key), (int32_t *)b.buf));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_te_view_obj, eng_te_view);

static mp_obj_t eng_te_drawn(mp_obj_t self, mp_obj_t key)
{
    return mp_obj_new_bool(uit_te_drawn(eng(self), CSTR(key)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_te_drawn_obj, eng_te_drawn);

static mp_obj_t eng_take_focused(mp_obj_t self)
{
    return MP_OBJ_NEW_SMALL_INT(uit_take_focused(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_take_focused_obj, eng_take_focused);

#define LENT_MAX 32
#define LENT_TEXT 4096

// lent(site) -> [(kind, node, value index, flags, action, key, value, label, icon)], None where
// none is lent, a negative answer a refusal
static mp_obj_t eng_lent(mp_obj_t self, mp_obj_t site)
{
    int32_t *cells = m_new(int32_t, UIT_LC_INTS * LENT_MAX);
    char *text = m_new(char, LENT_TEXT);
    int n = uit_lent(eng(self), CSTR(site), cells, LENT_MAX, text, LENT_TEXT);
    mp_obj_t out = n == -1 ? mp_const_none : n < 0 ? MP_OBJ_NEW_SMALL_INT(n) : mp_obj_new_list(0, NULL);
    const char *t = text;
    for (int i = 0; i < n; i++) {
        mp_obj_t c[9];
        for (int j = 0; j < UIT_LC_INTS; j++)
            c[j] = MP_OBJ_NEW_SMALL_INT(cells[UIT_LC_INTS * i + j]);
        for (int j = 0; j < 4; j++) {
            size_t len = strlen(t);
            c[5 + j] = mp_obj_new_str(t, len);
            t += len + 1;
        }
        mp_obj_list_append(out, mp_obj_new_tuple(9, c));
    }
    m_del(int32_t, cells, UIT_LC_INTS * LENT_MAX);
    m_del(char, text, LENT_TEXT);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_lent_obj, eng_lent);

// live(units) -> the units shown (`uit_live`): `units` the int16 nodes bound to them; a
// refusal is (answer, node)
static mp_obj_t eng_live(mp_obj_t self, mp_obj_t units)
{
    mp_buffer_info_t b;
    mp_get_buffer_raise(units, &b, MP_BUFFER_READ);
    int node = -1, r = uit_live(eng(self), (const int16_t *)b.buf, (int)(b.len / 2), &node);
    if (r >= 0)
        return mp_obj_new_int(r);
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(r), MP_OBJ_NEW_SMALL_INT(node)};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_live_obj, eng_live);

// lent_place(cells, x0, w, h, fs, pad) -> (density, [(x, w, labelled)], hairlines, need);
// cells (kind, flags, width named) each
static mp_obj_t eng_lent_place(size_t na, const mp_obj_t *a)
{
    (void)na;
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(a[1], &n, &items);
    int32_t *io = m_new(int32_t, UIT_LP_INTS * n + 1), *hair = m_new(int32_t, n + 1), need = 0;
    for (size_t i = 0; i < n; i++) {
        mp_obj_t *f;
        mp_obj_get_array_fixed_n(items[i], 3, &f);
        for (int j = 0; j < 3; j++)
            io[UIT_LP_INTS * i + j] = mp_obj_get_int(f[j]);
    }
    int nh = 0;
    int d = uit_lent_place(io, (int)n, mp_obj_get_int(a[2]), mp_obj_get_int(a[3]), mp_obj_get_int(a[4]),
                           mp_obj_get_int(a[5]), mp_obj_get_int(a[6]), hair, &nh, &need);
    mp_obj_t places = mp_obj_new_list(0, NULL), hairs = mp_obj_new_list(0, NULL);
    for (size_t i = 0; i < n; i++) {
        mp_obj_t t[3];
        for (int j = 0; j < 3; j++)
            t[j] = MP_OBJ_NEW_SMALL_INT(io[UIT_LP_INTS * i + 3 + j]);
        mp_obj_list_append(places, mp_obj_new_tuple(3, t));
    }
    for (int i = 0; i < nh; i++)
        mp_obj_list_append(hairs, MP_OBJ_NEW_SMALL_INT(hair[i]));
    m_del(int32_t, io, UIT_LP_INTS * n + 1);
    m_del(int32_t, hair, n + 1);
    mp_obj_t r[4] = {MP_OBJ_NEW_SMALL_INT(d), places, hairs, MP_OBJ_NEW_SMALL_INT(need)};
    return mp_obj_new_tuple(4, r);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_lent_place_obj, 7, 7, eng_lent_place);

// What the walk keeps of the C stack over the line where MicroPython refuses a call (its
// stack limit): a node's own drawing under the walk's last check, and the engine's entry
// (`placed_walk`) before its first, run within it and MicroPython's own margin under it.
#define UIT_STACK_RESERVE 2048

// frame(ctx, cv, look, x, y, w, h, flags, fs, input) -> events | owe << 30
static mp_obj_t eng_frame(size_t n, const mp_obj_t *a)
{
    (void)n;
    uit_t *e = eng(a[0]);
    moy_ui_ctx_t *c = moy_ui_mp_ctx(a[1]);
    moy_ui_sink_t s;
    moy_ui_mp_sink(&s, a[2], a[3]);
    #if MICROPY_STACK_CHECK
    // The walk stops UIT_STACK_RESERVE over where a Python call would be refused: a page
    // nested past the stack it has is a RecursionError, at the frame's end or here, never a
    // C stack run past its end.
    const char *floor = MP_STATE_THREAD(stack_top) - MP_STATE_THREAD(stack_limit) + UIT_STACK_RESERVE;
    char here;
    if (&here < floor) {
        mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("maximum recursion depth exceeded"));
    }
    uit_stack_floor(e, floor);
    #endif
    int r = uit_frame(e, c, &s, mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
                      mp_obj_get_int(a[7]), mp_obj_get_int(a[8]), mp_obj_get_int(a[9]), mp_obj_get_int(a[10]));
    eng_obj_t *o = MP_OBJ_TO_PTR(a[0]);
    if (o->raised != MP_OBJ_NULL) {
        mp_obj_t x = o->raised;
        o->raised = MP_OBJ_NULL;
        nlr_raise(x);
    }
    if (uit_deep(e)) {
        mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("maximum recursion depth exceeded"));
    }
    return mp_obj_new_int(r);
}

// panes_set(du, pane_cur, mouse, clock)
static mp_obj_t eng_panes_set(size_t n, const mp_obj_t *a)
{
    (void)n;
    uit_panes_set(eng(a[0]), mp_obj_get_int(a[1]), a[2] == mp_const_none ? "" : CSTR(a[2]), mp_obj_is_true(a[3]),
                  (uint32_t)mp_obj_get_int_truncated(a[4]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_panes_set_obj, 5, 5, eng_panes_set);

// set_unit(unit)
static mp_obj_t eng_set_unit(mp_obj_t self, mp_obj_t u)
{
    uit_set_unit(eng(self), u == mp_const_none ? 0 : mp_obj_get_int(u));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_set_unit_obj, eng_set_unit);

// set_scale(scale): the scale a spacing at 1x is multiplied by
static mp_obj_t eng_set_scale(mp_obj_t self, mp_obj_t sc)
{
    uit_set_scale(eng(self), mp_obj_get_int(sc));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_set_scale_obj, eng_set_scale);

// set_app(app): 0 the shell's, 1 an app's, 2 a game's
static mp_obj_t eng_set_app(mp_obj_t self, mp_obj_t a)
{
    uit_set_app(eng(self), mp_obj_get_int(a));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_set_app_obj, eng_set_app);

#define PANES_MAX 2048

// panes() -> [ints]: the last pass's panes (uit_panes)
static mp_obj_t eng_panes(mp_obj_t self)
{
    int32_t *out = m_new(int32_t, PANES_MAX);
    int n = uit_panes(eng(self), out, PANES_MAX);
    mp_obj_t l = mp_obj_new_list((size_t)n, NULL);
    for (int i = 0; i < n; i++)
        mp_obj_list_store(l, MP_OBJ_NEW_SMALL_INT(i), MP_OBJ_NEW_SMALL_INT(out[i]));
    m_del(int32_t, out, PANES_MAX);
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_panes_obj, eng_panes);

// splits(ctx, cv, look, flags) -> [UIT_SP_* words]: the dividers drawn into the open pass
static mp_obj_t eng_splits(size_t n, const mp_obj_t *a)
{
    (void)n;
    moy_ui_sink_t s;
    moy_ui_mp_sink(&s, a[2], a[3]);
    int32_t out[UIT_SP_N];
    uit_splits(eng(a[0]), moy_ui_mp_ctx(a[1]), &s, mp_obj_get_int(a[4]), out);
    mp_obj_t l = mp_obj_new_list(UIT_SP_N, NULL);
    for (int i = 0; i < UIT_SP_N; i++)
        mp_obj_list_store(l, MP_OBJ_NEW_SMALL_INT(i), MP_OBJ_NEW_SMALL_INT(out[i]));
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_splits_obj, 5, 5, eng_splits);

// split_held() -> [UIT_SP_* words]: what the last frame's own dividers answered
static mp_obj_t eng_split_held(mp_obj_t self)
{
    int32_t out[UIT_SP_N];
    uit_split_held(eng(self), out);
    mp_obj_t l = mp_obj_new_list(UIT_SP_N, NULL);
    for (int i = 0; i < UIT_SP_N; i++)
        mp_obj_list_store(l, MP_OBJ_NEW_SMALL_INT(i), MP_OBJ_NEW_SMALL_INT(out[i]));
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_split_held_obj, eng_split_held);

// pane_ask(node, what, arg) (uit_pane_ask)
static mp_obj_t eng_pane_ask(size_t n, const mp_obj_t *a)
{
    (void)n;
    return MP_OBJ_NEW_SMALL_INT(uit_pane_ask(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                                             mp_obj_get_int(a[3])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_pane_ask_obj, 4, 4, eng_pane_ask);

static mp_obj_t eng_absent(mp_obj_t self, mp_obj_t slot)
{
    return mp_obj_new_bool(uit_absent(eng(self), mp_obj_get_int(slot)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_absent_obj, eng_absent);

// A canvas's draw, called inside the frame: what it raises is kept and raised once the frame
// is out of the engine's C.
static void draw_tramp(void *ud, int node, int model, int row, int x, int y, int w, int h)
{
    eng_obj_t *o = ud;
    if (o->draw == MP_OBJ_NULL || o->raised != MP_OBJ_NULL)
        return;
    mp_obj_t args[7] = {MP_OBJ_NEW_SMALL_INT(node), MP_OBJ_NEW_SMALL_INT(model), MP_OBJ_NEW_SMALL_INT(row),
                        MP_OBJ_NEW_SMALL_INT(x), MP_OBJ_NEW_SMALL_INT(y), MP_OBJ_NEW_SMALL_INT(w),
                        MP_OBJ_NEW_SMALL_INT(h)};
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_call_function_n_kw(o->draw, 7, 0, args);
        nlr_pop();
    } else {
        o->raised = MP_OBJ_FROM_PTR(nlr.ret_val);
    }
    uit_use(o->e);              // the callback may have driven another engine
}

static mp_obj_t eng_on_draw(mp_obj_t self, mp_obj_t fn)
{
    eng_obj_t *o = MP_OBJ_TO_PTR(self);
    o->draw = fn == mp_const_none ? MP_OBJ_NULL : fn;
    uit_on_draw(eng(self), o->draw == MP_OBJ_NULL ? NULL : draw_tramp, o);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_on_draw_obj, eng_on_draw);

// A picture's name as a str: the engine's recent ones kept, as many as a grid of cards
// draws a frame (the desk's icons), so a frame allocates none.
static mp_obj_t pic_name(eng_obj_t *o, const char *p, size_t n)
{
    int at = PIC_NAMES - 1;
    mp_obj_t s = MP_OBJ_NULL;
    for (int i = 0; i < PIC_NAMES && o->pic_s[i] != MP_OBJ_NULL; i++) {
        size_t m;
        const char *d = mp_obj_str_get_data(o->pic_s[i], &m);
        if (m == n && !memcmp(d, p, n)) {
            at = i;
            s = o->pic_s[i];
            break;
        }
    }
    if (s == MP_OBJ_NULL)
        s = mp_obj_new_str(p, n);   // a name not held: the one handed longest ago goes
    memmove(&o->pic_s[1], &o->pic_s[0], (size_t)at * sizeof(mp_obj_t));
    o->pic_s[0] = s;
    return s;
}

// A card's or a picture's image (uit_on_pic): fn(node, pic, None) 0 or the gen of the one it
// holds, fn(node, pic, (x, y, w, h, cx, cy, cw, ch, flags, radius, dw, dh)) its tile (uit_pic_fn's
// r: one tuple an engine, written anew each call, which the function reads and never keeps); what
// it raises is kept as a canvas's draw's is.
static int pic_tramp(void *ud, int node, const char *pic, size_t n, const int32_t *r)
{
    eng_obj_t *o = ud;
    if (o->pic == MP_OBJ_NULL || o->raised != MP_OBJ_NULL)
        return 0;
    mp_obj_t args[3] = {MP_OBJ_NEW_SMALL_INT(node), pic_name(o, pic, n), mp_const_none};
    if (r) {
        if (o->pic_r == MP_OBJ_NULL) {
            mp_obj_t t[PIC_R] = {0};
            o->pic_r = mp_obj_new_tuple(PIC_R, t);
        }
        mp_obj_tuple_t *t = MP_OBJ_TO_PTR(o->pic_r);
        for (int i = 0; i < PIC_R; i++)
            t->items[i] = MP_OBJ_NEW_SMALL_INT(r[i]);
        args[2] = o->pic_r;
    }
    int held = 0;
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_obj_t got = mp_call_function_n_kw(o->pic, 3, 0, args);
        held = got == mp_const_none ? 0 : mp_obj_get_int(got);
        nlr_pop();
    } else {
        o->raised = MP_OBJ_FROM_PTR(nlr.ret_val);
    }
    uit_use(o->e);
    return held;
}

static mp_obj_t eng_on_pic(mp_obj_t self, mp_obj_t fn)
{
    eng_obj_t *o = MP_OBJ_TO_PTR(self);
    o->pic = fn == mp_const_none ? MP_OBJ_NULL : fn;
    uit_on_pic(eng(self), o->pic == MP_OBJ_NULL ? NULL : pic_tramp, o);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_on_pic_obj, eng_on_pic);

// The picture body's source (uit_pic_src_fn): fn(pic, w, h, lend) answers (form, data, w, h, clear),
// data a buffer or, for UIT_PIC_NONE, why; None none. What it raises is raised by the call that asked.
static void src_tramp(void *ud, const char *pic, size_t n, int w, int h, int lend, uit_pic_src_t *out)
{
    eng_obj_t *o = ud;
    if (o->src == MP_OBJ_NULL || o->raised != MP_OBJ_NULL)
        return;
    mp_obj_t args[4] = {pic_name(o, pic, n), MP_OBJ_NEW_SMALL_INT(w), MP_OBJ_NEW_SMALL_INT(h),
                        MP_OBJ_NEW_SMALL_INT(lend)};
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_obj_t got = mp_call_function_n_kw(o->src, 4, 0, args);
        o->src_got = got;
        if (got != mp_const_none) {
            mp_obj_t *it;
            mp_obj_get_array_fixed_n(got, 5, &it);
            out->form = (uint8_t)mp_obj_get_int(it[0]);
            out->w = mp_obj_get_int(it[2]);
            out->h = mp_obj_get_int(it[3]);
            out->clear = mp_obj_is_true(it[4]);
            if (out->form == UIT_PIC_NONE || it[1] == mp_const_none) {
                size_t wn = 0;
                const char *why = it[1] == mp_const_none ? "none" : mp_obj_str_get_data(it[1], &wn);
                if (it[1] == mp_const_none)
                    wn = 4;
                if (wn > sizeof out->why - 1)
                    wn = sizeof out->why - 1;
                memcpy(out->why, why, wn);
                out->why[wn] = 0;
            } else {
                mp_buffer_info_t bi;
                mp_get_buffer_raise(it[1], &bi, MP_BUFFER_READ);
                out->p = bi.buf;
                out->n = bi.len;
            }
        }
        nlr_pop();
    } else {
        o->raised = MP_OBJ_FROM_PTR(nlr.ret_val);
        out->form = UIT_PIC_NONE;
    }
    uit_use(o->e);
}

static void raise_kept(eng_obj_t *o)
{
    o->src_got = MP_OBJ_NULL;
    if (o->raised != MP_OBJ_NULL) {
        mp_obj_t x = o->raised;
        o->raised = MP_OBJ_NULL;
        nlr_raise(x);
    }
}

// pics_on(fn, budget)
static mp_obj_t eng_pics_on(mp_obj_t self, mp_obj_t fn, mp_obj_t budget)
{
    eng_obj_t *o = MP_OBJ_TO_PTR(self);
    o->src = fn;
    if (uit_pics_on(eng(self), src_tramp, o, (uint32_t)mp_obj_get_int(budget)) < 0)
        mp_raise_type(&mp_type_MemoryError);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_pics_on_obj, eng_pics_on);

// pics_card(node, pic, r): what the body does for a card's picture, r as on_pic was handed it
static mp_obj_t eng_pics_card(size_t n_args, const mp_obj_t *a)
{
    (void)n_args;
    size_t n;
    const char *p = mp_obj_str_get_data(a[2], &n);
    int32_t r[PIC_R];
    if (a[3] != mp_const_none) {
        mp_obj_t *it;
        mp_obj_get_array_fixed_n(a[3], PIC_R, &it);
        for (int i = 0; i < PIC_R; i++)
            r[i] = mp_obj_get_int(it[i]);
    }
    return MP_OBJ_NEW_SMALL_INT(uit_pics_card(eng(a[0]), mp_obj_get_int(a[1]), p, n, a[3] == mp_const_none ? NULL : r));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_pics_card_obj, 4, 4, eng_pics_card);

static mp_obj_t eng_pics_budget(mp_obj_t self, mp_obj_t budget)
{
    uit_pics_budget(eng(self), (uint32_t)mp_obj_get_int(budget));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_pics_budget_obj, eng_pics_budget);

static mp_obj_t eng_pics_lender(mp_obj_t self, mp_obj_t gen)
{
    uit_pics_lender(eng(self), (uint32_t)mp_obj_get_int_truncated(gen));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_pics_lender_obj, eng_pics_lender);

static mp_obj_t eng_pics_owed(mp_obj_t self)
{
    return mp_obj_new_bool(uit_pics_owed(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_pics_owed_obj, eng_pics_owed);

static mp_obj_t eng_pics_step(mp_obj_t self)
{
    int r = uit_pics_step(eng(self));
    raise_kept(MP_OBJ_TO_PTR(self));
    return mp_obj_new_bool(r);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_pics_step_obj, eng_pics_step);

static mp_obj_t eng_pics_changed(mp_obj_t self, mp_obj_t pic)
{
    size_t n;
    const char *p = mp_obj_str_get_data(pic, &n);
    return mp_obj_new_bool(uit_pics_changed(eng(self), p, n));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_pics_changed_obj, eng_pics_changed);

// pics_ask(pic, w, h) / pics_held(pic, w, h) -> (w, h, bytes, first pixel) or None
static mp_obj_t eng_pics_ask(size_t n_args, const mp_obj_t *a)
{
    (void)n_args;
    size_t n;
    const char *p = mp_obj_str_get_data(a[1], &n);
    int r = uit_pics_ask(eng(a[0]), p, n, mp_obj_get_int(a[2]), mp_obj_get_int(a[3]));
    raise_kept(MP_OBJ_TO_PTR(a[0]));
    return mp_obj_new_bool(r);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_pics_ask_obj, 4, 4, eng_pics_ask);

static mp_obj_t eng_pics_held(size_t n_args, const mp_obj_t *a)
{
    (void)n_args;
    size_t n;
    const char *p = mp_obj_str_get_data(a[1], &n);
    int32_t out[4];
    if (!uit_pics_held(eng(a[0]), p, n, mp_obj_get_int(a[2]), mp_obj_get_int(a[3]), out))
        return mp_const_none;
    mp_obj_t t[4] = {MP_OBJ_NEW_SMALL_INT(out[0]), MP_OBJ_NEW_SMALL_INT(out[1]), mp_obj_new_int(out[2]),
                     MP_OBJ_NEW_SMALL_INT(out[3])};
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_pics_held_obj, 4, 4, eng_pics_held);

static mp_obj_t eng_pics_stats(mp_obj_t self)
{
    int32_t out[UIT_PICS_N];
    uit_pics_stats(eng(self), out);
    mp_obj_t t[UIT_PICS_N];
    for (int i = 0; i < UIT_PICS_N; i++)
        t[i] = mp_obj_new_int(out[i]);
    return mp_obj_new_tuple(UIT_PICS_N, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_pics_stats_obj, eng_pics_stats);

// pics_sizes() -> [(w, h), ...]
static mp_obj_t eng_pics_sizes(mp_obj_t self)
{
    int32_t out[32];
    int n = uit_pics_sizes(eng(self), out, 16);
    mp_obj_t l = mp_obj_new_list(0, NULL);
    for (int i = 0; i < n; i++) {
        mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(out[2 * i]), MP_OBJ_NEW_SMALL_INT(out[2 * i + 1])};
        mp_obj_list_append(l, mp_obj_new_tuple(2, t));
    }
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_pics_sizes_obj, eng_pics_sizes);

// The int32 words of array `a` (typecode i or l), at least `n` of them.
static int32_t *words_of(mp_obj_t a, size_t n)
{
    mp_buffer_info_t bi;
    mp_get_buffer_raise(a, &bi, MP_BUFFER_RW);
    if ((bi.typecode != 'i' && bi.typecode != 'l') || bi.len < n * sizeof(int32_t))
        mp_raise_TypeError(MP_ERROR_TEXT("moy_uitree: takes array('i') of enough words"));
    return bi.buf;
}

// draw_clip(out) (uit_draw_clip): inside a canvas's draw, what shows of its rect into out, an
// array('i') of 4, where it is a table's part; whether it is.
static mp_obj_t eng_draw_clip(mp_obj_t self, mp_obj_t out)
{
    return mp_obj_new_bool(uit_draw_clip(eng(self), words_of(out, 4)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_draw_clip_obj, eng_draw_clip);

// carousel(out) (uit_carousel): the page's carousel as the last frame drew it into out, an
// array('i') of 20; whether one drew.
static mp_obj_t eng_carousel(mp_obj_t self, mp_obj_t out)
{
    return mp_obj_new_bool(uit_carousel(eng(self), words_of(out, UIT_CAROUSEL_WORDS)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_carousel_obj, eng_carousel);

// carousel_tile(row, out) (uit_carousel_tile): its tile into out, an array('i') of 4; whether it shows.
static mp_obj_t eng_carousel_tile(mp_obj_t self, mp_obj_t row, mp_obj_t out)
{
    return mp_obj_new_bool(uit_carousel_tile(eng(self), mp_obj_get_int(row), words_of(out, 4)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_carousel_tile_obj, eng_carousel_tile);

// carousel_at(x, y) (uit_carousel_at): the row whose tile holds the point, -1 none.
static mp_obj_t eng_carousel_at(mp_obj_t self, mp_obj_t x, mp_obj_t y)
{
    return MP_OBJ_NEW_SMALL_INT(uit_carousel_at(eng(self), mp_obj_get_int(x), mp_obj_get_int(y)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_carousel_at_obj, eng_carousel_at);

// carousel_geom(band, fs, desk, out) (uit_carousel_geom): band an array('i') of 4, out of 10;
// whether the page has a carousel.
static mp_obj_t eng_carousel_geom(size_t n, const mp_obj_t *a)
{
    (void)n;
    return mp_obj_new_bool(uit_carousel_geom(eng(a[0]), words_of(a[1], 4), mp_obj_get_int(a[2]),
                                             mp_obj_is_true(a[3]), words_of(a[4], 10)));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_carousel_geom_obj, 5, 5, eng_carousel_geom);

// cells(out) (uit_cells): the page's shelf or icons as the last frame drew them into out, an
// array('i') of 25; whether they drew.
static mp_obj_t eng_cells(mp_obj_t self, mp_obj_t out)
{
    return mp_obj_new_bool(uit_cells(eng(self), words_of(out, UIT_CELLS_WORDS)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_cells_obj, eng_cells);

// cells_tile(i, out) (uit_cells_tile): card i's box into out, an array('i') of 4; whether it shows.
static mp_obj_t eng_cells_tile(mp_obj_t self, mp_obj_t i, mp_obj_t out)
{
    return mp_obj_new_bool(uit_cells_tile(eng(self), mp_obj_get_int(i), words_of(out, 4)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_cells_tile_obj, eng_cells_tile);

// cells_at(x, y) (uit_cells_at): the card whose box or title holds the point, -1 none.
static mp_obj_t eng_cells_at(mp_obj_t self, mp_obj_t x, mp_obj_t y)
{
    return MP_OBJ_NEW_SMALL_INT(uit_cells_at(eng(self), mp_obj_get_int(x), mp_obj_get_int(y)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_cells_at_obj, eng_cells_at);

// cells_geom(band, fs, desk, out) (uit_cells_geom): band an array('i') of 4, out of 16; whether
// the page has a shelf or icons.
static mp_obj_t eng_cells_geom(size_t n, const mp_obj_t *a)
{
    (void)n;
    return mp_obj_new_bool(uit_cells_geom(eng(a[0]), words_of(a[1], 4), mp_obj_get_int(a[2]),
                                          mp_obj_is_true(a[3]), words_of(a[4], 16)));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_cells_geom_obj, 5, 5, eng_cells_geom);

// carousel_desk(band, fs, keys, sets, out) (uit_carousel_desk): band an array('i') of 4, sets a
// tuple of the details pane's button sets, each a tuple of (label, kind) pairs, out of
// UIT_DESK_WORDS; the desk home's geometry. ValueError for a set it cannot take.
static mp_obj_t eng_carousel_desk(size_t n, const mp_obj_t *a)
{
    (void)n;
    enum { MOST = MOY_UI_DESK_SETS * MOY_UI_DESK_SET_MAX };
    const char *labels[MOST], *kinds[MOST];
    int32_t counts[MOY_UI_DESK_SETS];
    size_t ns, nb, np, at = 0;
    mp_obj_t *set, *btn, *pair;
    mp_obj_tuple_get(a[4], &ns, &set);
    if (ns > MOY_UI_DESK_SETS)
        mp_raise_ValueError(MP_ERROR_TEXT("carousel_desk: too many button sets"));
    for (size_t k = 0; k < ns; k++) {
        mp_obj_tuple_get(set[k], &nb, &btn);
        if (nb > MOY_UI_DESK_SET_MAX)
            mp_raise_ValueError(MP_ERROR_TEXT("carousel_desk: too many buttons in a set"));
        counts[k] = (int32_t)nb;
        for (size_t i = 0; i < nb; i++, at++) {
            mp_obj_tuple_get(btn[i], &np, &pair);
            if (np != 2)
                mp_raise_ValueError(MP_ERROR_TEXT("carousel_desk: a button is (label, kind)"));
            labels[at] = mp_obj_str_get_str(pair[0]);
            kinds[at] = mp_obj_str_get_str(pair[1]);
        }
    }
    if (uit_carousel_desk(words_of(a[1], 4), mp_obj_get_int(a[2]), mp_obj_is_true(a[3]), (int)ns, counts,
                          labels, kinds, words_of(a[5], UIT_DESK_WORDS)) < 0)
        mp_raise_ValueError(MP_ERROR_TEXT("carousel_desk: a button's kind is not a button kind"));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_carousel_desk_obj, 6, 6, eng_carousel_desk);
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_frame_obj, 11, 11, eng_frame);

// still(ctx, x, y, w, h, flags, fs, input) -> whether the frame drawn last is what a frame now draws
static mp_obj_t eng_still(size_t n, const mp_obj_t *a)
{
    (void)n;
    return mp_obj_new_bool(uit_still(eng(a[0]), moy_ui_mp_ctx(a[1]), mp_obj_get_int(a[2]), mp_obj_get_int(a[3]),
                                     mp_obj_get_int(a[4]), mp_obj_get_int(a[5]), mp_obj_get_int(a[6]),
                                     mp_obj_get_int(a[7]), mp_obj_get_int(a[8])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_still_obj, 9, 9, eng_still);

// An event's, a trace line's or an id's text: on the VM task's stack for the
// call, so the module keeps no static RAM.
#define EVBUF 512

// next() -> (kind, a, b, c, text), or None
static mp_obj_t eng_next(mp_obj_t self)
{
    char evbuf[EVBUF];
    int32_t ev[3];
    int k = uit_next(eng(self), ev, evbuf, sizeof evbuf);
    if (k == UIT_EV_NONE)
        return mp_const_none;
    // the engine's one tuple, its words written in place: a frame's events allocate
    // nothing but a text that is no interned string
    eng_obj_t *o = MP_OBJ_TO_PTR(self);
    mp_obj_tuple_t *t = MP_OBJ_TO_PTR(o->ev);
    t->items[0] = MP_OBJ_NEW_SMALL_INT(k);
    t->items[1] = MP_OBJ_NEW_SMALL_INT(ev[0]);
    t->items[2] = MP_OBJ_NEW_SMALL_INT(ev[1]);
    t->items[3] = MP_OBJ_NEW_SMALL_INT(ev[2]);
    t->items[4] = mp_obj_new_str(evbuf, strlen(evbuf));
    return o->ev;
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_next_obj, eng_next);

static mp_obj_t eng_trace_next(mp_obj_t self)
{
    char evbuf[EVBUF];
    int n = uit_trace_next(eng(self), evbuf, sizeof evbuf);
    return n < 0 ? mp_const_none : mp_obj_new_str(evbuf, (size_t)n);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_trace_next_obj, eng_trace_next);

static mp_obj_t eng_can(mp_obj_t self, mp_obj_t act, mp_obj_t row)
{
    return MP_OBJ_NEW_SMALL_INT(uit_can(eng(self), mp_obj_get_int(act), mp_obj_get_int(row)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_can_obj, eng_can);

static mp_obj_t eng_letter(mp_obj_t self, mp_obj_t ch)
{
    return MP_OBJ_NEW_SMALL_INT(uit_letter(eng(self), mp_obj_get_int(ch)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_letter_obj, eng_letter);

static mp_obj_t eng_role_keys(mp_obj_t self, mp_obj_t pad, mp_obj_t key)
{
    return MP_OBJ_NEW_SMALL_INT(uit_role_keys(eng(self), mp_obj_get_int(pad), mp_obj_get_int(key)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_role_keys_obj, eng_role_keys);

// items_keys(dx, dy, confirm, box) (uit_items_keys): box an array('i') of 4; whether a grid took them
static mp_obj_t eng_items_keys(size_t n, const mp_obj_t *a)
{
    (void)n;
    return MP_OBJ_NEW_SMALL_INT(uit_items_keys(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                                               mp_obj_get_int(a[3]), words_of(a[4], 4)));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_items_keys_obj, 5, 5, eng_items_keys);

// items_point(x, y, press, down) (uit_items_point): whether a grid took the pointer
static mp_obj_t eng_items_point(size_t n, const mp_obj_t *a)
{
    (void)n;
    return mp_obj_new_bool(uit_items_point(eng(a[0]), mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                                           mp_obj_is_true(a[3]), mp_obj_is_true(a[4])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_items_point_obj, 5, 5, eng_items_point);

static mp_obj_t eng_items_back(mp_obj_t self)
{
    return mp_obj_new_bool(uit_items_back(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_items_back_obj, eng_items_back);

// page_game(out) (uit_page_game): out an array('i') of 6
static mp_obj_t eng_page_game(mp_obj_t self, mp_obj_t out)
{
    return mp_obj_new_bool(uit_page_game(eng(self), words_of(out, 6)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_page_game_obj, eng_page_game);

// digest(h) (uit_digest)
static mp_obj_t eng_digest(mp_obj_t self, mp_obj_t h)
{
    return mp_obj_new_int_from_uint(uit_digest(eng(self), (uint32_t)mp_obj_get_int_truncated(h)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_digest_obj, eng_digest);

static mp_obj_t eng_back_dialog(mp_obj_t self)
{
    char evbuf[EVBUF];
    int a = uit_back_dialog(eng(self), evbuf, sizeof evbuf);
    if (a < 0)
        return MP_OBJ_NEW_SMALL_INT(a);
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(a), mp_obj_new_str(evbuf, strlen(evbuf))};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_back_dialog_obj, eng_back_dialog);

static mp_obj_t eng_back_popover(mp_obj_t self)
{
    char evbuf[EVBUF];
    int a = uit_back_popover(eng(self), evbuf, sizeof evbuf);
    if (a < 0)
        return MP_OBJ_NEW_SMALL_INT(a);
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(a), mp_obj_new_str(evbuf, strlen(evbuf))};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_back_popover_obj, eng_back_popover);

static mp_obj_t eng_back_closer(mp_obj_t self)
{
    char evbuf[EVBUF];
    int a = uit_back_closer(eng(self), evbuf, sizeof evbuf);
    if (a < 0)
        return MP_OBJ_NEW_SMALL_INT(a);
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(a), mp_obj_new_str(evbuf, strlen(evbuf))};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_back_closer_obj, eng_back_closer);

static mp_obj_t eng_dialog(mp_obj_t self)
{
    return MP_OBJ_NEW_SMALL_INT(uit_dialog(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_dialog_obj, eng_dialog);

static mp_obj_t eng_unfocused(mp_obj_t self)
{
    return MP_OBJ_NEW_SMALL_INT(uit_unfocused(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_unfocused_obj, eng_unfocused);
static mp_obj_t eng_editing(mp_obj_t self)
{
    return MP_OBJ_NEW_SMALL_INT(uit_editing(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_editing_obj, eng_editing);

static mp_obj_t eng_focused(mp_obj_t self)
{
    char evbuf[EVBUF];
    int n = uit_focused(eng(self), evbuf, sizeof evbuf);
    return n ? mp_obj_new_str(evbuf, (size_t)n) : MP_OBJ_NEW_QSTR(MP_QSTR_);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_focused_obj, eng_focused);

static mp_obj_t eng_stop(mp_obj_t self, mp_obj_t i)
{
    char evbuf[EVBUF];
    int k = uit_stop(eng(self), mp_obj_get_int(i), evbuf, sizeof evbuf);
    if (k < 0)
        return mp_const_none;
    mp_obj_t t[2] = {MP_OBJ_NEW_SMALL_INT(k), mp_obj_new_str(evbuf, strlen(evbuf))};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_stop_obj, eng_stop);

static mp_obj_t eng_draft(mp_obj_t self, mp_obj_t key)
{
    size_t n = 0;
    const char *s = uit_draft(eng(self), CSTR(key), &n);
    return s ? mp_obj_new_str(s, n) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_draft_obj, eng_draft);

static mp_obj_t eng_leave(mp_obj_t self)
{
    return MP_OBJ_NEW_SMALL_INT(uit_leave(eng(self)));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_leave_obj, eng_leave);

static mp_obj_t eng_popover(mp_obj_t self)
{
    char key[64];               // a node id: the toolkit keeps 31 bytes
    if (!uit_popover(eng(self), key, sizeof key))
        return mp_const_none;
    return mp_obj_new_str(key, strlen(key));
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_popover_obj, eng_popover);

static mp_obj_t eng_row_stop(mp_obj_t self, mp_obj_t cur, mp_obj_t key)
{
    char id[64];                // a node id: the toolkit keeps 31 bytes
    if (!uit_row_stop(eng(self), CSTR(cur), CSTR(key), id, sizeof id))
        return mp_const_none;
    return mp_obj_new_str(id, strlen(id));
}
static MP_DEFINE_CONST_FUN_OBJ_3(eng_row_stop_obj, eng_row_stop);

static mp_obj_t eng_page_rects(mp_obj_t self)
{
    int32_t r[8];
    int foot = uit_page_rects(eng(self), r);
    mp_obj_t o[8];
    for (int i = 0; i < 8; i++)
        o[i] = MP_OBJ_NEW_SMALL_INT(r[i]);
    mp_obj_t t[2] = {mp_obj_new_tuple(4, o), foot ? mp_obj_new_tuple(4, o + 4) : mp_const_none};
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_page_rects_obj, eng_page_rects);

// band(): the hints band the last frame drew, (x, y, w, h), or None (uit_band)
static mp_obj_t eng_band(mp_obj_t self)
{
    int32_t r[4];
    if (!uit_band(eng(self), r))
        return mp_const_none;
    mp_obj_t o[4];
    for (int i = 0; i < 4; i++)
        o[i] = MP_OBJ_NEW_SMALL_INT(r[i]);
    return mp_obj_new_tuple(4, o);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_band_obj, eng_band);

// stop_over(i): whether stop i lies in a dialog or a popover (uit_stop_over)
static mp_obj_t eng_stop_over(mp_obj_t self, mp_obj_t i)
{
    return mp_obj_new_bool(uit_stop_over(eng(self), mp_obj_get_int(i)) == 1);
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_stop_over_obj, eng_stop_over);

static mp_obj_t eng_gens(mp_obj_t self)
{
    int32_t g[16];
    int n = uit_gens(eng(self), g, 16);
    mp_obj_t o[16];
    for (int i = 0; i < n && i < 16; i++)
        o[i] = mp_obj_new_int(g[i]);
    return mp_obj_new_tuple(n < 16 ? n : 16, o);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_gens_obj, eng_gens);

static mp_obj_t eng_hints(mp_obj_t self)
{
    uit_t *e = eng(self);
    int n = uit_hints(e, NULL, 0);
    vstr_t v;
    vstr_init_len(&v, (size_t)n);
    uit_hints(e, v.buf, (size_t)n);
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_hints_obj, eng_hints);

static mp_obj_t eng_dump(mp_obj_t self)
{
    uit_t *e = eng(self);
    int n = uit_dump(e, NULL, 0);
    vstr_t v;
    vstr_init_len(&v, (size_t)n);
    uit_dump(e, v.buf, (size_t)n + 1);
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_dump_obj, eng_dump);

// fits_on(on): the fit report armed (uit_fits_on); fits(): the last frame's records (uit_fits)
static mp_obj_t eng_fits_on(mp_obj_t self, mp_obj_t on)
{
    uit_fits_on(eng(self), mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(eng_fits_on_obj, eng_fits_on);

static mp_obj_t eng_fits(mp_obj_t self)
{
    uit_t *e = eng(self);
    int n = uit_fits(e, NULL, 0);
    vstr_t v;
    vstr_init_len(&v, (size_t)n);
    uit_fits(e, v.buf, (size_t)n);
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_fits_obj, eng_fits);

static mp_obj_t eng_stats(mp_obj_t self)
{
    int32_t out[8];
    uit_stats(eng(self), out);
    mp_obj_t t[8];
    for (int i = 0; i < 8; i++)
        t[i] = mp_obj_new_int(out[i]);
    return mp_obj_new_tuple(8, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(eng_stats_obj, eng_stats);

// load(blob, page_id, variant) -> 0 or UIT_E_BLOB: a new store filled from a compiled page
static mp_obj_t eng_load(size_t n, const mp_obj_t *a)
{
    (void)n;
    mp_buffer_info_t bi;
    mp_get_buffer_raise(a[1], &bi, MP_BUFFER_READ);
    return MP_OBJ_NEW_SMALL_INT(uit_load(eng(a[0]), bi.buf, bi.len, CSTR(a[2]), CSTR(a[3])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(eng_load_obj, 4, 4, eng_load);

static const mp_rom_map_elem_t eng_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_load), MP_ROM_PTR(&eng_load_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&eng_del_obj) },
    { MP_ROM_QSTR(MP_QSTR_error), MP_ROM_PTR(&eng_error_obj) },
    { MP_ROM_QSTR(MP_QSTR_error_code), MP_ROM_PTR(&eng_error_code_obj) },
    { MP_ROM_QSTR(MP_QSTR_error_fix), MP_ROM_PTR(&eng_error_fix_obj) },
    { MP_ROM_QSTR(MP_QSTR_error_node), MP_ROM_PTR(&eng_error_node_obj) },
    { MP_ROM_QSTR(MP_QSTR_state), MP_ROM_PTR(&eng_state_obj) },
    { MP_ROM_QSTR(MP_QSTR_model), MP_ROM_PTR(&eng_model_obj) },
    { MP_ROM_QSTR(MP_QSTR_field_enum), MP_ROM_PTR(&eng_field_enum_obj) },
    { MP_ROM_QSTR(MP_QSTR_row_of), MP_ROM_PTR(&eng_row_of_obj) },
    { MP_ROM_QSTR(MP_QSTR_action_row), MP_ROM_PTR(&eng_action_row_obj) },
    { MP_ROM_QSTR(MP_QSTR_action_chars), MP_ROM_PTR(&eng_action_chars_obj) },
    { MP_ROM_QSTR(MP_QSTR_action), MP_ROM_PTR(&eng_action_obj) },
    { MP_ROM_QSTR(MP_QSTR_labels), MP_ROM_PTR(&eng_labels_obj) },
    { MP_ROM_QSTR(MP_QSTR_derive), MP_ROM_PTR(&eng_derive_obj) },
    { MP_ROM_QSTR(MP_QSTR_derive_settle), MP_ROM_PTR(&eng_derive_settle_obj) },
    { MP_ROM_QSTR(MP_QSTR_derive_reads), MP_ROM_PTR(&eng_derive_reads_obj) },
    { MP_ROM_QSTR(MP_QSTR_expr), MP_ROM_PTR(&eng_expr_obj) },
    { MP_ROM_QSTR(MP_QSTR_expr_holds), MP_ROM_PTR(&eng_expr_holds_obj) },
    { MP_ROM_QSTR(MP_QSTR_action_holds), MP_ROM_PTR(&eng_action_holds_obj) },
    { MP_ROM_QSTR(MP_QSTR_expr_text), MP_ROM_PTR(&eng_expr_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_focused), MP_ROM_PTR(&eng_focused_obj) },
    { MP_ROM_QSTR(MP_QSTR_draft), MP_ROM_PTR(&eng_draft_obj) },
    { MP_ROM_QSTR(MP_QSTR_hints), MP_ROM_PTR(&eng_hints_obj) },
    { MP_ROM_QSTR(MP_QSTR_gens), MP_ROM_PTR(&eng_gens_obj) },
    { MP_ROM_QSTR(MP_QSTR_page_rects), MP_ROM_PTR(&eng_page_rects_obj) },
    { MP_ROM_QSTR(MP_QSTR_band), MP_ROM_PTR(&eng_band_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop_over), MP_ROM_PTR(&eng_stop_over_obj) },
    { MP_ROM_QSTR(MP_QSTR_row_stop), MP_ROM_PTR(&eng_row_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_popover), MP_ROM_PTR(&eng_popover_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&eng_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_leave), MP_ROM_PTR(&eng_leave_obj) },
    { MP_ROM_QSTR(MP_QSTR_letter), MP_ROM_PTR(&eng_letter_obj) },
    { MP_ROM_QSTR(MP_QSTR_role_keys), MP_ROM_PTR(&eng_role_keys_obj) },
    { MP_ROM_QSTR(MP_QSTR_back_dialog), MP_ROM_PTR(&eng_back_dialog_obj) },
    { MP_ROM_QSTR(MP_QSTR_back_popover), MP_ROM_PTR(&eng_back_popover_obj) },
    { MP_ROM_QSTR(MP_QSTR_run), MP_ROM_PTR(&eng_run_obj) },
    { MP_ROM_QSTR(MP_QSTR_running), MP_ROM_PTR(&eng_running_obj) },
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&eng_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&eng_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_command), MP_ROM_PTR(&eng_command_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_int), MP_ROM_PTR(&eng_set_int_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_num), MP_ROM_PTR(&eng_set_num_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_text), MP_ROM_PTR(&eng_set_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_offer), MP_ROM_PTR(&eng_offer_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_model), MP_ROM_PTR(&eng_set_model_obj) },
    { MP_ROM_QSTR(MP_QSTR_model_append), MP_ROM_PTR(&eng_model_append_obj) },
    { MP_ROM_QSTR(MP_QSTR_model_row), MP_ROM_PTR(&eng_model_row_obj) },
    { MP_ROM_QSTR(MP_QSTR_get_int), MP_ROM_PTR(&eng_get_int_obj) },
    { MP_ROM_QSTR(MP_QSTR_get_text), MP_ROM_PTR(&eng_get_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_get_cell), MP_ROM_PTR(&eng_get_cell_obj) },
    { MP_ROM_QSTR(MP_QSTR_build_begin), MP_ROM_PTR(&eng_build_begin_obj) },
    { MP_ROM_QSTR(MP_QSTR_node), MP_ROM_PTR(&eng_node_obj) },
    { MP_ROM_QSTR(MP_QSTR_prop), MP_ROM_PTR(&eng_prop_obj) },
    { MP_ROM_QSTR(MP_QSTR_node_action), MP_ROM_PTR(&eng_node_action_obj) },
    { MP_ROM_QSTR(MP_QSTR_on_draw), MP_ROM_PTR(&eng_on_draw_obj) },
    { MP_ROM_QSTR(MP_QSTR_on_pic), MP_ROM_PTR(&eng_on_pic_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_on), MP_ROM_PTR(&eng_pics_on_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_card), MP_ROM_PTR(&eng_pics_card_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_budget), MP_ROM_PTR(&eng_pics_budget_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_lender), MP_ROM_PTR(&eng_pics_lender_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_owed), MP_ROM_PTR(&eng_pics_owed_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_step), MP_ROM_PTR(&eng_pics_step_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_changed), MP_ROM_PTR(&eng_pics_changed_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_ask), MP_ROM_PTR(&eng_pics_ask_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_held), MP_ROM_PTR(&eng_pics_held_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_stats), MP_ROM_PTR(&eng_pics_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_pics_sizes), MP_ROM_PTR(&eng_pics_sizes_obj) },
    { MP_ROM_QSTR(MP_QSTR_carousel), MP_ROM_PTR(&eng_carousel_obj) },
    { MP_ROM_QSTR(MP_QSTR_draw_clip), MP_ROM_PTR(&eng_draw_clip_obj) },
    { MP_ROM_QSTR(MP_QSTR_carousel_tile), MP_ROM_PTR(&eng_carousel_tile_obj) },
    { MP_ROM_QSTR(MP_QSTR_carousel_at), MP_ROM_PTR(&eng_carousel_at_obj) },
    { MP_ROM_QSTR(MP_QSTR_carousel_geom), MP_ROM_PTR(&eng_carousel_geom_obj) },
    { MP_ROM_QSTR(MP_QSTR_cells), MP_ROM_PTR(&eng_cells_obj) },
    { MP_ROM_QSTR(MP_QSTR_cells_tile), MP_ROM_PTR(&eng_cells_tile_obj) },
    { MP_ROM_QSTR(MP_QSTR_cells_at), MP_ROM_PTR(&eng_cells_at_obj) },
    { MP_ROM_QSTR(MP_QSTR_cells_geom), MP_ROM_PTR(&eng_cells_geom_obj) },
    { MP_ROM_QSTR(MP_QSTR_carousel_desk), MP_ROM_PTR(&eng_carousel_desk_obj) },
    { MP_ROM_QSTR(MP_QSTR_build_end), MP_ROM_PTR(&eng_build_end_obj) },
    { MP_ROM_QSTR(MP_QSTR_open), MP_ROM_PTR(&eng_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&eng_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_free), MP_ROM_PTR(&eng_del_obj) },
    { MP_ROM_QSTR(MP_QSTR_slides), MP_ROM_PTR(&eng_slides_obj) },
    { MP_ROM_QSTR(MP_QSTR_want_focus), MP_ROM_PTR(&eng_want_focus_obj) },
    { MP_ROM_QSTR(MP_QSTR_focus_missed), MP_ROM_PTR(&eng_focus_missed_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_placed), MP_ROM_PTR(&eng_set_placed_obj) },
    { MP_ROM_QSTR(MP_QSTR_ground), MP_ROM_PTR(&eng_ground_obj) },
    { MP_ROM_QSTR(MP_QSTR_band_extra), MP_ROM_PTR(&eng_band_extra_obj) },
    { MP_ROM_QSTR(MP_QSTR_place), MP_ROM_PTR(&eng_place_obj) },
    { MP_ROM_QSTR(MP_QSTR_panes_set), MP_ROM_PTR(&eng_panes_set_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_unit), MP_ROM_PTR(&eng_set_unit_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_scale), MP_ROM_PTR(&eng_set_scale_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_app), MP_ROM_PTR(&eng_set_app_obj) },
    { MP_ROM_QSTR(MP_QSTR_items_keys), MP_ROM_PTR(&eng_items_keys_obj) },
    { MP_ROM_QSTR(MP_QSTR_items_point), MP_ROM_PTR(&eng_items_point_obj) },
    { MP_ROM_QSTR(MP_QSTR_items_back), MP_ROM_PTR(&eng_items_back_obj) },
    { MP_ROM_QSTR(MP_QSTR_page_game), MP_ROM_PTR(&eng_page_game_obj) },
    { MP_ROM_QSTR(MP_QSTR_digest), MP_ROM_PTR(&eng_digest_obj) },
    { MP_ROM_QSTR(MP_QSTR_panes), MP_ROM_PTR(&eng_panes_obj) },
    { MP_ROM_QSTR(MP_QSTR_splits), MP_ROM_PTR(&eng_splits_obj) },
    { MP_ROM_QSTR(MP_QSTR_split_held), MP_ROM_PTR(&eng_split_held_obj) },
    { MP_ROM_QSTR(MP_QSTR_absent), MP_ROM_PTR(&eng_absent_obj) },
    { MP_ROM_QSTR(MP_QSTR_pane_ask), MP_ROM_PTR(&eng_pane_ask_obj) },
    { MP_ROM_QSTR(MP_QSTR_rect), MP_ROM_PTR(&eng_rect_obj) },
    { MP_ROM_QSTR(MP_QSTR_hit), MP_ROM_PTR(&eng_hit_obj) },
    { MP_ROM_QSTR(MP_QSTR_lent), MP_ROM_PTR(&eng_lent_obj) },
    { MP_ROM_QSTR(MP_QSTR_live), MP_ROM_PTR(&eng_live_obj) },
    { MP_ROM_QSTR(MP_QSTR_cond_of), MP_ROM_PTR(&eng_cond_of_obj) },
    { MP_ROM_QSTR(MP_QSTR_anchor), MP_ROM_PTR(&eng_anchor_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_doc), MP_ROM_PTR(&eng_set_doc_obj) },
    { MP_ROM_QSTR(MP_QSTR_doc_keys), MP_ROM_PTR(&eng_doc_keys_obj) },
    { MP_ROM_QSTR(MP_QSTR_te_keys), MP_ROM_PTR(&eng_te_keys_obj) },
    { MP_ROM_QSTR(MP_QSTR_te_view), MP_ROM_PTR(&eng_te_view_obj) },
    { MP_ROM_QSTR(MP_QSTR_te_drawn), MP_ROM_PTR(&eng_te_drawn_obj) },
    { MP_ROM_QSTR(MP_QSTR_take_focused), MP_ROM_PTR(&eng_take_focused_obj) },
    { MP_ROM_QSTR(MP_QSTR_back_closer), MP_ROM_PTR(&eng_back_closer_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_absent), MP_ROM_PTR(&eng_set_absent_obj) },
    { MP_ROM_QSTR(MP_QSTR_lent_place), MP_ROM_PTR(&eng_lent_place_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame), MP_ROM_PTR(&eng_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_still), MP_ROM_PTR(&eng_still_obj) },
    { MP_ROM_QSTR(MP_QSTR_next), MP_ROM_PTR(&eng_next_obj) },
    { MP_ROM_QSTR(MP_QSTR_trace_next), MP_ROM_PTR(&eng_trace_next_obj) },
    { MP_ROM_QSTR(MP_QSTR_can), MP_ROM_PTR(&eng_can_obj) },
    { MP_ROM_QSTR(MP_QSTR_dialog), MP_ROM_PTR(&eng_dialog_obj) },
    { MP_ROM_QSTR(MP_QSTR_unfocused), MP_ROM_PTR(&eng_unfocused_obj) },
    { MP_ROM_QSTR(MP_QSTR_editing), MP_ROM_PTR(&eng_editing_obj) },
    { MP_ROM_QSTR(MP_QSTR_dump), MP_ROM_PTR(&eng_dump_obj) },
    { MP_ROM_QSTR(MP_QSTR_fits_on), MP_ROM_PTR(&eng_fits_on_obj) },
    { MP_ROM_QSTR(MP_QSTR_fits), MP_ROM_PTR(&eng_fits_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&eng_stats_obj) },
};
static MP_DEFINE_CONST_DICT(eng_locals, eng_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    eng_type, MP_QSTR_Engine, MP_TYPE_FLAG_NONE,
    make_new, eng_make_new,
    locals_dict, &eng_locals
    );

// mem() -> (bytes live, the most live since peak_reset(), blocks live, the most the
// PSRAM ledger's UI kind held since the boot, bytes in internal SRAM): every
// engine's together (uit_mem).
static mp_obj_t uit_mod_mem(void)
{
    uint32_t m[5];
    uit_mem(m);
    mp_obj_t t[5];
    for (int i = 0; i < 5; i++)
        t[i] = mp_obj_new_int_from_uint(m[i]);
    return mp_obj_new_tuple(5, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(uit_mod_mem_obj, uit_mod_mem);

static mp_obj_t uit_mod_peak_reset(void)
{
    uit_mem_peak_reset();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(uit_mod_peak_reset_obj, uit_mod_peak_reset);

// layout() -> this engine's layout hash (a compiled page names the one it was made by)
static mp_obj_t uit_mod_layout(void)
{
    return mp_obj_new_int_from_uint(uit_layout_hash());
}
static MP_DEFINE_CONST_FUN_OBJ_0(uit_mod_layout_obj, uit_mod_layout);

// check_prop(kind, prop, vc, word) -> None, or (code, what, expected, fix): uit_check_prop
static mp_obj_t uit_mod_check_prop(size_t n, const mp_obj_t *a)
{
    char out[1024];
    const char *code = uit_check_prop(CSTR(a[0]), CSTR(a[1]), mp_obj_get_int(a[2]), CSTR(a[3]), out, sizeof out);
    if (!code)
        return mp_const_none;
    mp_obj_t t[4];
    t[0] = mp_obj_new_str(code, strlen(code));
    const char *s = out;
    for (int i = 1; i < 4; i++) {
        const char *e = strchr(s, 0x1f);
        size_t k = e ? (size_t)(e - s) : strlen(s);
        t[i] = mp_obj_new_str(s, k);
        s = e ? e + 1 : s + k;
    }
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(uit_mod_check_prop_obj, 4, 4, uit_mod_check_prop);

// check_decl(rule, args) -> None, or (code, what, expected, found, fix): uit_check_decl over
// the front's packed values (bytes or str)
static mp_obj_t uit_mod_check_decl(mp_obj_t rule, mp_obj_t args)
{
    char out[1024];
    mp_buffer_info_t bi;
    mp_get_buffer_raise(args, &bi, MP_BUFFER_READ);
    const char *code = uit_check_decl(CSTR(rule), bi.buf, bi.len, out, sizeof out);
    if (!code)
        return mp_const_none;
    mp_obj_t t[5];
    t[0] = mp_obj_new_str(code, strlen(code));
    const char *s = out;
    for (int i = 1; i < 5; i++) {
        const char *e = strchr(s, 0x1f);
        size_t k = e ? (size_t)(e - s) : strlen(s);
        t[i] = mp_obj_new_str(s, k);
        s = e ? e + 1 : s + k;
    }
    return mp_obj_new_tuple(5, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(uit_mod_check_decl_obj, uit_mod_check_decl);

// check_run(running, op, flags, name) -> None, or (code, what, expected, found, fix):
// uit_check_run, the run rules a front with no store asks
static mp_obj_t uit_mod_check_run(size_t n_args, const mp_obj_t *args)
{
    (void)n_args;
    char out[1024];
    const char *code = uit_check_run(mp_obj_get_int(args[0]), mp_obj_get_int(args[1]), mp_obj_get_int(args[2]),
                                     CSTR(args[3]), out, sizeof out);
    if (!code)
        return mp_const_none;
    mp_obj_t t[5];
    t[0] = mp_obj_new_str(code, strlen(code));
    const char *s = out;
    for (int i = 1; i < 5; i++) {
        const char *e = strchr(s, 0x1f);
        size_t k = e ? (size_t)(e - s) : strlen(s);
        t[i] = mp_obj_new_str(s, k);
        s = e ? e + 1 : s + k;
    }
    return mp_obj_new_tuple(5, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(uit_mod_check_run_obj, 4, 4, uit_mod_check_run);

// prop_words(kind, prop) -> its words, comma-separated, or None
static mp_obj_t uit_mod_prop_words(mp_obj_t kind, mp_obj_t prop)
{
    const char *w = uit_prop_words(CSTR(kind), CSTR(prop));
    return w ? mp_obj_new_str(w, strlen(w)) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(uit_mod_prop_words_obj, uit_mod_prop_words);

static const mp_rom_map_elem_t uit_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_uitree) },
    { MP_ROM_QSTR(MP_QSTR_Engine), MP_ROM_PTR(&eng_type) },
    { MP_ROM_QSTR(MP_QSTR_Doc), MP_ROM_PTR(&moy_uitree_doc_type) },
    { MP_ROM_QSTR(MP_QSTR_mem), MP_ROM_PTR(&uit_mod_mem_obj) },
    { MP_ROM_QSTR(MP_QSTR_peak_reset), MP_ROM_PTR(&uit_mod_peak_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_layout), MP_ROM_PTR(&uit_mod_layout_obj) },
    { MP_ROM_QSTR(MP_QSTR_check_prop), MP_ROM_PTR(&uit_mod_check_prop_obj) },
    { MP_ROM_QSTR(MP_QSTR_prop_words), MP_ROM_PTR(&uit_mod_prop_words_obj) },
    { MP_ROM_QSTR(MP_QSTR_check_decl), MP_ROM_PTR(&uit_mod_check_decl_obj) },
    { MP_ROM_QSTR(MP_QSTR_check_run), MP_ROM_PTR(&uit_mod_check_run_obj) },
    { MP_ROM_QSTR(MP_QSTR_FORMAT), MP_ROM_INT(UIT_FORMAT) },
};
static MP_DEFINE_CONST_DICT(uit_globals, uit_globals_table);

const mp_obj_module_t moy_uitree_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&uit_globals,
};
MP_REGISTER_MODULE(MP_QSTR_moy_uitree, moy_uitree_module);
