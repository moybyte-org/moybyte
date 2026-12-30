// The UI API's prop check: a node's prop names, retired names, words and
// value classes against the contract's table (moy_uitree_schema.h). Every
// front calls it at the call that names the prop, so the error carries that
// call's line; the codes and the words of each message are this file's alone.
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "moy_uitree_check.h"
#include "moy_uitree_schema.h"

#define PNAME(P) (UIT_SSTR + (P)->name)
#define PWORDS(P) ((P)->words ? UIT_SSTR + (P)->words : NULL)
#define PSHELL(P) ((P)->shell ? UIT_SSTR + (P)->shell : NULL)
#define NKINDS (sizeof UIT_SKINDS / sizeof UIT_SKINDS[0])
#define NRETIRED (sizeof UIT_SRETIRED / sizeof UIT_SRETIRED[0])

static const uit_skind_t *kind_of(const char *kind)
{
    for (size_t i = 0; i < NKINDS; i++)
        if (!strcmp(UIT_SSTR + UIT_SKINDS[i].name, kind))
            return &UIT_SKINDS[i];
    return NULL;
}

static const uit_sprop_t *prop_of(const uit_skind_t *K, const char *prop)
{
    for (int i = 0; i < K->n; i++)
        if (!strcmp(PNAME(&UIT_SPROPS[K->first + i]), prop))
            return &UIT_SPROPS[K->first + i];
    return NULL;
}

static const char *retired(const char *kind, const char *prop)
{
    size_t pn = strlen(prop);
    for (size_t i = 0; i < NRETIRED; i++) {
        const char *r = UIT_SRETIRED[i][0];
        if (strncmp(r, prop, pn))
            continue;
        if (r[pn] == 0 || (r[pn] == '@' && !strcmp(r + pn + 1, kind)))
            return UIT_SRETIRED[i][1];
    }
    return NULL;
}

// difflib's SequenceMatcher(None, a, b).ratio() with no junk (names are short): the
// matching blocks found longest first, the earliest in a then in b on a tie.
static int matched(const char *a, int alo, int ahi, const char *b, int blo, int bhi)
{
    int best = 0, bi = alo, bj = blo;
    for (int i = alo; i < ahi; i++)
        for (int j = blo; j < bhi; j++) {
            int k = 0;
            while (i + k < ahi && j + k < bhi && a[i + k] == b[j + k])
                k++;
            if (k > best)
                best = k, bi = i, bj = j;
        }
    if (!best)
        return 0;
    return best + matched(a, alo, bi, b, blo, bj) + matched(a, bi + best, ahi, b, bj + best, bhi);
}

static int ratio_x1000(const char *a, const char *b)
{
    int la = (int)strlen(a), lb = (int)strlen(b);
    return la + lb ? 2000 * matched(a, 0, la, b, 0, lb) / (la + lb) : 1000;
}

// difflib.get_close_matches(word, names, 2, 0.6): the best two, a tie to the later name
typedef struct {
    char pick[2][40];
    int score[2];
} near_t;

static void near_add(near_t *N, const char *name, size_t len, const char *word)
{
    char c[40];
    if (len >= sizeof c)
        return;
    memcpy(c, name, len);
    c[len] = 0;
    int s = ratio_x1000(c, word);
    if (s < 600)
        return;
    for (int k = 0; k < 2; k++)
        if (s > N->score[k] || (s == N->score[k] && strcmp(c, N->pick[k]) > 0)) {
            if (k == 0) {
                memcpy(N->pick[1], N->pick[0], sizeof N->pick[0]);
                N->score[1] = N->score[0];
            }
            memcpy(N->pick[k], c, len + 1);
            N->score[k] = s;
            break;
        }
}

// the near ones as "'a' or 'b'"; "" where none is near
static void near_say(const near_t *N, char *out, size_t n)
{
    if (N->score[0] < 0)
        snprintf(out, n, "%s", "");
    else if (N->score[1] < 0)
        snprintf(out, n, "'%s'", N->pick[0]);
    else
        snprintf(out, n, "'%s' or '%s'", N->pick[0], N->pick[1]);
}

// the kind's props near `word`
static void near(const uit_skind_t *K, const char *word, char *out, size_t n)
{
    near_t N = {.score = {-1, -1}};
    for (int i = 0; i < K->n; i++) {
        const char *p = PNAME(&UIT_SPROPS[K->first + i]);
        near_add(&N, p, strlen(p), word);
    }
    near_say(&N, out, n);
}

// the words of a comma list near `word`
static void near_words(const char *words, const char *word, char *out, size_t n)
{
    near_t N = {.score = {-1, -1}};
    for (const char *s = words; *s;) {
        const char *e = strchr(s, ',');
        size_t sn = e ? (size_t)(e - s) : strlen(s);
        near_add(&N, s, sn, word);
        if (!e)
            break;
        s = e + 1;
    }
    near_say(&N, out, n);
}

// The props a kind takes, in the table's order: "shown, text, tone, ..."
static size_t takes(const uit_skind_t *K, char *out, size_t n)
{
    size_t at = 0;
    out[0] = 0;
    for (int i = 0; i < K->n && at < n; i++) {
        const uit_sprop_t *P = &UIT_SPROPS[K->first + i];
        at += (size_t)snprintf(out + at, n - at, "%s%s", at ? ", " : "", PNAME(P));
    }
    return at < n ? at : n - 1;
}

static int has_word(const char *words, const char *w)
{
    size_t wn = strlen(w);
    for (const char *s = words; *s;) {
        const char *e = strchr(s, ',');
        size_t sn = e ? (size_t)(e - s) : strlen(s);
        if (sn == wn && !strncmp(s, w, wn))
            return 1;
        if (!e)
            break;
        s = e + 1;
    }
    return 0;
}

// The value classes a type takes: a bit a UIT_VC_*.
#define VC(c) (1u << UIT_VC_##c)
static unsigned classes(int type)
{
    switch (type) {
    case UIT_T_INT:
    case UIT_T_INT_WORD:
    case UIT_T_INT_NAME:
        return VC(TEXT) | VC(INT);      // an int, or a template of one (or a word)
    case UIT_T_COND:
        return VC(TEXT) | VC(BOOL);
    case UIT_T_BOOL:
        return VC(BOOL);
    case UIT_T_LIST:
    case UIT_T_LIST_TPL:
    case UIT_T_LIST_ACTION:
        return VC(LIST);
    case UIT_T_FN:
        return VC(FN);
    case UIT_T_CONDS:
        return VC(DICT);
    case UIT_T_LIST_CONDS:
        return VC(LIST) | VC(DICT);
    case UIT_T_LIT:
        return ~0u;
    default:
        return VC(TEXT);        // a name, an action or a hook, a key, a table, a word, a text
    }
}

static const char *say(char *out, size_t n, const char *code, const char *what, const char *expected,
                       const char *fix)
{
    snprintf(out, n, "%s\x1f%s\x1f%s\x1f", what, expected, fix);
    return code;
}

static const char *const VC_NAMES[] = {"", "a text", "an int", "a bool", "a list", "a table of names (a dict)",
                                        "a function", "a number"};

// the fix for a value of a class prop `prop` (of type `type`) does not take
static void class_fix(const char *prop, int type, char *fix, size_t n)
{
    if (type == UIT_T_BOOL)
        snprintf(fix, n, "%s=true or %s=false", prop, prop);
    else if (type == UIT_T_TPL)
        snprintf(fix, n, "%s='{NAME}' for a state's value, or a text", prop);
    else if (type == UIT_T_INT)
        snprintf(fix, n, "%s=3, or %s='{NAME}' of an int", prop, prop);
    else
        snprintf(fix, n, "%s=, %s", prop, UIT_STYPES[type - 1]);
}

const char *uit_check_prop(const char *kind, const char *prop, int vc, const char *word, char *out, size_t n)
{
    char what[96], expected[400], fix[sizeof expected + 64];
    int game = vc & UIT_VC_GAME, app = game | (vc & UIT_VC_APP);
    vc &= ~(UIT_VC_APP | UIT_VC_GAME);
    const uit_skind_t *K = kind_of(kind);
    if (!K) {
        snprintf(what, sizeof what, "no kind '%s'", kind);
        return say(out, n, "N01", what, "", "a kind of the UI API (\xc2\xa7" "7)");
    }
    if (app && (K->flags & UIT_SF_SHELL)) {
        snprintf(what, sizeof what, "ui.%s is the shell's own, not an app's", kind);
        return say(out, n, "N09", what, "", "an app's own kind");
    }
    if (app && !game && (K->flags & UIT_SF_GAME)) {
        snprintf(what, sizeof what, "ui.%s is a game's page's, not an app's", kind);
        return say(out, n, "N09", what, "", "an app's own kind");
    }
    if (!prop[0])
        return NULL;
    const uit_sprop_t *P = prop_of(K, prop);
    if (!P) {
        const char *why = retired(kind, prop);
        snprintf(what, sizeof what, why ? "ui.%s %s= is retired" : "ui.%s has no prop '%s'", kind, prop);
        if (why)
            return say(out, n, "N04", what, "", why);
        if (!strcmp(prop, "when") || !strcmp(prop, "off")) {
            snprintf(what, sizeof what, "ui.%s has %s=, and it is neither an action's site nor a two-way control",
                     kind, prop);
            return say(out, n, "O04", what, "when= and off= on the action", "when= and off= on the action the node fires");
        }
        takes(K, expected, sizeof expected);
        char nm[80];
        near(K, prop, nm, sizeof nm);
        if (nm[0])
            snprintf(fix, sizeof fix, "did you mean %s?", nm);
        else
            snprintf(fix, sizeof fix, "drop it; %s takes %s", kind, expected[0] ? expected : "none");
        return say(out, n, "N01", what, expected[0] ? expected : "(none)", fix);
    }
    if (vc != UIT_VC_ANY && vc < (int)(sizeof VC_NAMES / sizeof VC_NAMES[0]) && !(classes(P->type) & (1u << vc))) {
        snprintf(what, sizeof what, "ui.%s %s= is %s", kind, prop, VC_NAMES[vc]);
        class_fix(prop, P->type, fix, sizeof fix);
        return say(out, n, P->type == UIT_T_INT ? "T03" : "N01", what, UIT_STYPES[P->type - 1], fix);
    }
    if (P->type == UIT_T_INT && vc == UIT_VC_TEXT && word && !strchr(word, '{')) {
        snprintf(what, sizeof what, "ui.%s %s='%s' is a text, not an int", kind, prop, word);
        class_fix(prop, P->type, fix, sizeof fix);
        return say(out, n, "N01", what, "an int, or '{NAME}' of an int", fix);
    }
    if (app && (P->flags & UIT_SF_SHELL)) {
        snprintf(what, sizeof what, "ui.%s %s= is the shell's own, not an app's", kind, prop);
        return say(out, n, "N09", what, "", "drop it");
    }
    if (app && !game && (P->flags & UIT_SF_GAME)) {
        snprintf(what, sizeof what, "ui.%s %s= is a game's page's, not an app's", kind, prop);
        return say(out, n, "N09", what, "", "drop it");
    }
    const char *words = PWORDS(P);
    if (app && P->shell && word && word[0] != '{' && has_word(PSHELL(P), word)) {
        snprintf(what, sizeof what, "ui.%s %s='%s' is the shell's own, not an app's", kind, prop, word);
        return say(out, n, "N09", what, "", "another of its words");
    }
    if (words && word && word[0] != '{' && !has_word(words, word)) {
        snprintf(what, sizeof what, "ui.%s %s='%s'", kind, prop, word);
        size_t i = 0;
        for (const char *s = words; *s && i + 2 < sizeof expected; s++) {
            expected[i++] = *s;
            if (*s == ',')
                expected[i++] = ' ';
        }
        expected[i] = 0;
        char nm[88];
        near_words(words, word, nm, sizeof nm);
        const char *e = strchr(words, ',');
        if (nm[0])
            snprintf(fix, sizeof fix, "did you mean %s?", nm);
        else
            snprintf(fix, sizeof fix, "%s='%.*s'", prop, e ? (int)(e - words) : (int)strlen(words), words);
        return say(out, n, "N01", what, expected, fix);
    }
    return NULL;
}

const char *uit_prop_words(const char *kind, const char *prop)
{
    const uit_skind_t *K = kind_of(kind);
    const uit_sprop_t *P = K ? prop_of(K, prop) : NULL;
    return P ? PWORDS(P) : NULL;
}

const char *uit_prop_type(const char *kind, const char *prop)
{
    const uit_skind_t *K = kind_of(kind);
    const uit_sprop_t *P = K ? prop_of(K, prop) : NULL;
    return P ? UIT_SKEYS[P->type - 1] : NULL;
}

// -- the declaration and build rules (uit_check_decl) ---------------------------------------
//
// A rule's values, parsed out of the front's packing (moy_uitree_check.h): each value a class,
// its text, and for a list or a table of names the index past its items.
typedef struct {
    const char *s;
    uint16_t n;                 // the text's bytes
    uint8_t c;                  // the class letter
    uint8_t cnt;                // a list's items, a table's pairs
    int16_t end;                // the index after this value and its items
} dv_t;

#define DV_MAX 64
#define DV_BUF 1024

typedef struct {
    dv_t v[DV_MAX];
    int n;
    char buf[DV_BUF];
} dargs_t;

static int atoi_(const char *s)
{
    int neg = *s == '-', v = 0;
    for (s += neg; *s >= '0' && *s <= '9'; s++)
        v = v * 10 + (*s - '0');
    return neg ? -v : v;
}

static int parse_one(dargs_t *A, int i)
{
    if (i >= A->n)
        return -1;
    dv_t *x = &A->v[i];
    int at = i + 1;
    if (x->c == 'l' || x->c == 'd')
        for (int k = 0; k < x->cnt * (x->c == 'd' ? 2 : 1); k++)
            if ((at = parse_one(A, at)) < 0)
                return -1;
    x->end = (int16_t)at;
    return at;
}

// the packing into A: 0 where it fits, -1 where it does not (the rule then holds: a front's
// declaration longer than the buffer is checked by nothing here)
static int parse(dargs_t *A, const char *a, size_t n)
{
    if (n >= DV_BUF)
        return -1;
    memcpy(A->buf, a, n);
    A->buf[n] = 0;
    A->n = 0;
    for (char *s = A->buf; *s;) {
        char *e = strchr(s, '\x1e');
        if (!e || A->n == DV_MAX)
            return -1;
        *e = 0;
        dv_t *x = &A->v[A->n++];
        x->c = (uint8_t)s[0];
        x->s = s + 1;
        x->n = (uint16_t)(e - s - 1);
        x->cnt = 0;
        if (x->c == 'l' || x->c == 'd') {
            int k = 0;
            for (const char *d = x->s; *d >= '0' && *d <= '9'; d++)
                k = k * 10 + (*d - '0');
            x->cnt = (uint8_t)(k > 255 ? 255 : k);
        }
        s = e + 1;
    }
    for (int i = 0; i < A->n; i = A->v[i].end)
        if (parse_one(A, i) < 0)
            return -1;
    return 0;
}

// the index of argument `k` (each a whole value, its items in it), -1 where there are fewer
static int arg(const dargs_t *A, int k)
{
    int i = 0;
    while (k-- > 0 && i >= 0)
        i = i < A->n ? A->v[i].end : -1;
    return i < A->n ? i : -1;
}

#define IS(A, i, cl) ((i) >= 0 && (A)->v[i].c == (cl))
#define TXT(A, i) ((i) >= 0 ? (A)->v[i].s : "")
#define GIVEN(A, i) ((i) >= 0 && (A)->v[i].c != 'z')

// the value table `d` holds under `key`, -1 where it holds none
static int dget(const dargs_t *A, int d, const char *key)
{
    if (!IS(A, d, 'd'))
        return -1;
    for (int i = d + 1, k = 0; k < A->v[d].cnt; k++) {
        int val = A->v[i].end;
        if (!strcmp(A->v[i].s, key))
            return A->v[val].c == 'z' ? -1 : val;
        i = A->v[val].end;
    }
    return -1;
}

// a value as a message names it
static const char *desc(const dargs_t *A, int i, char *b, size_t n)
{
    if (i < 0)
        return "nothing";
    const dv_t *x = &A->v[i];
    switch (x->c) {
    case 't': snprintf(b, n, "'%s'", x->s); return b;
    case 'i': case 'n': return x->s;
    case 'b': return x->s[0] == '1' ? "true" : "false";
    case 'z': return "nothing";
    case 'f': return "a function";
    case 'l': return "a list";
    case 'd': return "a table";
    case 'T': snprintf(b, n, "ui.%s", x->s); return b;
    default: snprintf(b, n, "%s", x->s); return b;
    }
}

static int is_name(const char *s)
{
    if (!((*s >= 'a' && *s <= 'z') || (*s >= 'A' && *s <= 'Z') || *s == '_'))
        return 0;
    for (s++; *s; s++)
        if (!((*s >= 'a' && *s <= 'z') || (*s >= 'A' && *s <= 'Z') || (*s >= '0' && *s <= '9') || *s == '_'))
            return 0;
    return 1;
}

// comma-separated words, as a message lists them
static const char *listed(const char *words, char *b, size_t n)
{
    size_t i = 0;
    for (const char *s = words; *s && i + 2 < n; s++) {
        b[i++] = *s;
        if (*s == ',')
            b[i++] = ' ';
    }
    b[i] = 0;
    return b;
}

static const char *say4(char *out, size_t n, const char *code, const char *what, const char *expected,
                        const char *found, const char *fix)
{
    snprintf(out, n, "%s\x1f%s\x1f%s\x1f%s\x1f", what, expected, found, fix);
    return code;
}

// a message's part, cut to its buffer
static void put(char *b, size_t n, const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(b, n, fmt, ap);
    va_end(ap);
}

#define W_(...) put(M->what, sizeof M->what, __VA_ARGS__)
#define F_(...) put(M->fix, sizeof M->fix, __VA_ARGS__)
#define D_(i) desc(A, i, M->db, sizeof M->db)

typedef struct {
    char what[160], fix[200], exp[240], db[96];
} dmsg_t;

// "enum": VALUES (a list), OPTIONS (a table: init)
static const char *r_enum(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what, *fix = M->fix;
    int l = arg(A, 0), o = arg(A, 1);
    int nv = IS(A, l, 'l') ? A->v[l].cnt : 0;
    for (int i = l + 1, k = 0; k < nv; k++, i = A->v[i].end) {
        if (!IS(A, i, 't') || !A->v[i].n) {
            W_("an enum's value is %s", D_(i));
            return say4(out, n, "E03", what, "non-empty texts", D_(i), "ui.enum(\"ok\", \"waiting\", init=\"ok\")");
        }
        for (int j = l + 1, m = 0; m < k; m++, j = A->v[j].end)
            if (!strcmp(A->v[j].s, A->v[i].s)) {
                W_("the enum names '%s' twice", A->v[i].s);
                return say4(out, n, "E03", what, "distinct values", "", "name each value once");
            }
    }
    if (nv < 2) {
        W_("an enum of %d value%s", nv, nv == 1 ? "" : "s");
        return say4(out, n, "E03", what, "two or more values", "", "a bool, or a second value");
    }
    if (IS(A, o, 'd'))
        for (int i = o + 1, k = 0; k < A->v[o].cnt; k++, i = A->v[A->v[i].end].end)
            if (strcmp(A->v[i].s, "init")) {
                W_("ui.enum takes no option '%s'", A->v[i].s);
                return say4(out, n, "N01", what, "init", "", "drop it");
            }
    int init = dget(A, o, "init");
    if (init < 0) {
        W_("the enum (%s, ...) names no initial value", A->v[l + 1].s);
        F_("init= one of its values: init='%s'", A->v[l + 1].s);
        return say4(out, n, "E01", what, "init= one of its values", "none", fix);
    }
    for (int i = l + 1, k = 0; k < nv; k++, i = A->v[i].end)
        if (IS(A, init, 't') && !strcmp(A->v[i].s, A->v[init].s))
            return NULL;
    W_("the enum's init %s is not one of its values", D_(init));
    F_("init='%s'", A->v[l + 1].s);
    return say4(out, n, "E02", what, "one of its values", D_(init), fix);
}

// "type": WHERE ("ui.state", "ui.record", "ui.model", "ui.opt"), NAME (a text, or the
// position of an entry with none), VALUE (a type a declaration made is class T, its text
// the type's name: enum, record, model, row_of, opt, doc, image)
static const char *r_type(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    int w = arg(A, 0), k = arg(A, 1), v = arg(A, 2);
    const char *in = TXT(A, w);
    if (!IS(A, k, 't')) {
        W_("%s has a positional entry, %s", in, D_(v));
        return say4(out, n, "S13", what, "name = initial value", "", "name every field");
    }
    const char *c = IS(A, v, 'T') ? A->v[v].s : NULL;
    if (v >= 0 && strchr("binte", A->v[v].c))
        return NULL;
    int field = !strcmp(in, "ui.record") || !strcmp(in, "ui.model");
    if (c && field && (!strcmp(c, "record") || !strcmp(c, "model") || !strcmp(c, "row_of") || !strcmp(c, "doc"))) {
        W_("%s field '%s' is a %s", in, A->v[k].s, c);
        return say4(out, n, "S13", what, "a bool, int, number, text, enum, image or opt", "", "flatten it into fields");
    }
    if (c && !strcmp(in, "ui.opt") && (!strcmp(c, "opt") || !strcmp(c, "model") || !strcmp(c, "doc"))) {
        W_("ui.opt of a %s: only a value may be absent", c);
        return say4(out, n, "S13", what, "a value", "", "ui.opt(0), ui.opt(\"\"), ui.opt(ui.record(...)); an empty model is no rows");
    }
    if (c)
        return NULL;
    const char *fix = "a typed initial value: 0, \"\", false, ui.enum(...), ui.record(...); a handler is declared with ui.action or ui.hook";
    if (IS(A, v, 'z') || v < 0)
        fix = "ui.opt(0) for a value that may be absent, or a typed initial value (0, \"\", false)";
    else if (IS(A, v, 'l'))
        fix = "a list is a model: ui.model(key=\"id\", id=\"\", ...)";
    else if (IS(A, v, 'd'))
        fix = "a table of fields is a record: ui.record(field=initial, ...)";
    W_("%s '%s' has no type: %s", in, A->v[k].s, D_(v));
    return say4(out, n, "S13", what, "a bool, int, number, text, ui.enum, ui.record, ui.model, ui.row_of or ui.opt", D_(v), fix);
}

// "model": KEY, FIELDS (a table: each field's type's name, "text", "int", "enum", "opt", ...)
static const char *r_model(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what, *fix = M->fix;
    int k = arg(A, 0), f = arg(A, 1);
    if (dget(A, f, "key") >= 0)
        return say4(out, n, "S07", "a model's field is named 'key'", "key= names the key field", "",
                    "name the field for what it holds: ui.model(key=\"id\", id=\"\", ...)");
    if (!IS(A, k, 't')) {
        W_("ui.model names no key field (key is %s)", D_(k));
        return say4(out, n, "S07", what, "key= one of its fields", D_(k), "ui.model(key=\"id\", id=\"\", ...)");
    }
    int t = dget(A, f, A->v[k].s);
    if (t < 0) {
        W_("the model's key '%s' is not one of its fields", A->v[k].s);
        F_("add the field: %s=\"\" (or 0)", A->v[k].s);
        return say4(out, n, "S07", what, "a field named by key=", "", fix);
    }
    if (strcmp(A->v[t].s, "text") && strcmp(A->v[t].s, "int")) {
        W_("the model's key '%s' is a%s %s", A->v[k].s, A->v[t].s[0] == 'e' || A->v[t].s[0] == 'i' || A->v[t].s[0] == 'o' ? "n" : "", A->v[t].s);
        return say4(out, n, "S07", what, "a text or an int", "", "key= names a text or an int field");
    }
    return NULL;
}

// "row_of": MODEL
static const char *r_row_of(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    int m = arg(A, 0);
    if (IS(A, m, 't') && is_name(A->v[m].s))
        return NULL;
    W_("ui.row_of names %s", D_(m));
    return say4(out, n, "S11", what, "a model's name", D_(m), "ui.row_of(\"nets\"), nets a ui.model");
}

// "doc": LANG
static const char *r_doc(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    int l = arg(A, 0);
    if (!GIVEN(A, l) || (IS(A, l, 't') && has_word("plain,python,lua,json,markdown", A->v[l].s)))
        return NULL;
    W_("ui.doc's lang is %s", D_(l));
    return say4(out, n, "S12", what, "plain, python, lua, json or markdown", D_(l), "lang=\"plain\" (or python, lua, json, markdown)");
}

// "labels": NAME, TABLE (value -> text)
static const char *r_labels(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    int k = arg(A, 0), t = arg(A, 1);
    if (!IS(A, k, 't') || !IS(A, t, 'd')) {
        W_("ui.labels takes a name and a table, given %s", D_(IS(A, k, 't') ? t : k));
        return say4(out, n, "N01", what, "ui.labels(\"TABS\", {code=\"Code\"})", "", "ui.labels(\"TABS\", {code=\"Code\"})");
    }
    if (!A->v[t].cnt) {
        W_("ui.labels('%s') has no labels", A->v[k].s);
        return say4(out, n, "T04", what, "a label for each value", "", "ui.labels(NAME, {value=\"Label\", ...})");
    }
    for (int i = t + 1, m = 0; m < A->v[t].cnt; m++) {
        int v = A->v[i].end;
        if (!IS(A, v, 't') || !(IS(A, i, 't') || IS(A, i, 'b'))) {
            W_("ui.labels('%s') maps %s to %s", A->v[k].s, A->v[i].s, D_(v));
            return say4(out, n, "N01", what, "a value = a text", "", "value=\"Label\"");
        }
        i = A->v[v].end;
    }
    return NULL;
}

// "derive": NAME, OPTIONS (cond= or text=)
static const char *r_derive(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    int k = arg(A, 0), o = arg(A, 1);
    const char *form = "ui.derive(\"ok\", cond=\"a && b\"), or text=\"{n} left\"";
    if (!IS(A, k, 't') || !is_name(A->v[k].s)) {
        W_("a derive's name is %s", D_(k));
        return say4(out, n, "N01", what, "a word", D_(k), form);
    }
    if (!IS(A, o, 'd')) {
        W_("the derive '%s' is given %s", A->v[k].s, D_(o));
        return say4(out, n, "N01", what, "cond= or text=", D_(o), form);
    }
    for (int i = o + 1, m = 0; m < A->v[o].cnt; m++, i = A->v[A->v[i].end].end)
        if (strcmp(A->v[i].s, "cond") && strcmp(A->v[i].s, "text")) {
            W_("the derive '%s' takes no '%s'", A->v[k].s, A->v[i].s);
            return say4(out, n, "N01", what, "cond or text", "", form);
        }
    int c = dget(A, o, "cond"), t = dget(A, o, "text");
    if ((c < 0) == (t < 0)) {
        W_("the derive '%s' takes one of cond and text, given %s", A->v[k].s, c < 0 ? "neither" : "both");
        return say4(out, n, "N01", what, "one of them", "", form);
    }
    int s = c >= 0 ? c : t;
    if (!IS(A, s, 't')) {
        W_("the derive '%s''s source is %s", A->v[k].s, D_(s));
        return say4(out, n, "N01", what, "a text", D_(s), form);
    }
    return NULL;
}

static int takes_params(const char *t)
{
    int i = 0;
    for (const char *s = UIT_STAKES; *s; i++) {
        const char *e = strchr(s, ',');
        size_t k = e ? (size_t)(e - s) : strlen(s);
        if (strlen(t) == k && !strncmp(s, t, k))
            return UIT_STAKES_PARAMS[i] - '0';
        if (!e)
            break;
        s = e + 1;
    }
    return -1;
}

// an option table `o` against the words `opts`: N04 for a retired one of `kind`, N01 for one
// it lacks (`opts` NULL: the props of the contract's kind `kind`, a page's); `h03` the words
// it is refused with H03 (a hook's an action's)
static const char *options(const dargs_t *A, int o, const char *kind, const char *opts, const char *h03,
                           const char *name, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what, *fix = M->fix;
    const uit_skind_t *K = opts ? NULL : kind_of(kind);
    for (int i = o + 1, m = 0; IS(A, o, 'd') && m < A->v[o].cnt; m++, i = A->v[A->v[i].end].end) {
        const char *k = A->v[i].s;
        if (K ? prop_of(K, k) != NULL : has_word(opts, k))
            continue;
        if (h03 && has_word(h03, k)) {
            W_("the hook '%s' has %s=", name, k);
            return say4(out, n, "H03", what, "takes or unit alone", "", "an action, if a person sees it");
        }
        const char *why = retired(kind, k);
        if (why) {
            W_("ui.%s's %s= is retired", kind, k);
            return say4(out, n, "N04", what, why, "", why);
        }
        W_("ui.%s takes no option '%s'", kind, k);
        char nm[88];
        if (K) {
            takes(K, M->exp, sizeof M->exp);
            near(K, k, nm, sizeof nm);
        } else {
            listed(opts, M->exp, sizeof M->exp);
            near_words(opts, k, nm, sizeof nm);
        }
        if (nm[0])
            F_("did you mean %s?", nm);
        else
            F_("one of %s", M->exp);
        return say4(out, n, "N01", what, M->exp, "", fix);
    }
    return NULL;
}

// takes= `takes` of a `kind` ("action", "hook"): N04 for the retired "change", A09 for one
// the kind does not take (a hook is handed no typed character)
static const char *takes_bad(const dargs_t *A, int takes, const char *kind, const char *name, char *out,
                             size_t n, dmsg_t *M)
{
    const char *t = IS(A, takes, 't') ? A->v[takes].s : "";
    if (takes < 0 || (takes_params(t) >= 0 && (strcmp(kind, "hook") || strcmp(t, "char"))))
        return NULL;
    if (!strcmp(t, "change")) {
        W_("ui.%s('%s') takes=\"change\" is retired", kind, name);
        return say4(out, n, "N04", M->what, "takes=\"none\": a two-way control's handler reads the state it changed", "",
                    "drop takes=, and read the state in the handler");
    }
    W_("the %s '%s' takes %s", kind, name, D_(takes));
    return say4(out, n, "A09", M->what, strcmp(kind, "hook") ? "none, row, arg, char, pointer or cells" : "none, row, arg or pointer",
                D_(takes), "takes=\"none\" (the default) or the one thing every site hands it");
}

// a handler's parameter count `ar` (-1 a vararg or defaults, absent: not known) against takes `t`
static const char *arity(const dargs_t *A, int ar, const char *name, const char *t, char *out, size_t n,
                         dmsg_t *M, const char *code)
{
    char *what = M->what, *fix = M->fix;
    int want = takes_params(t);
    if (!IS(A, ar, 'i') || want < 0)
        return NULL;
    int got = atoi_(A->v[ar].s);
    if (got == want)
        return NULL;
    W_("'%s' takes=\"%s\": its handler is handed %s, and it takes %s", name, t,
       want ? "one thing" : "nothing", got < 0 ? "any number of parameters" : A->v[ar].s);
    F_("give the handler exactly %d parameter%s, no defaults, or declare what it takes", want, want == 1 ? "" : "s");
    snprintf(M->exp, sizeof M->exp, "%d parameter%s", want, want == 1 ? "" : "s");
    return say4(out, n, code, what, M->exp, got < 0 ? "a vararg" : A->v[ar].s, fix);
}

static const char *unit_of(const dargs_t *A, int o, const char *what_, const char *name, char *out, size_t n,
                           dmsg_t *M)
{
    char *what = M->what;
    int u = dget(A, o, "unit");
    if (u < 0 || (IS(A, u, 't') && is_name(A->v[u].s)))
        return NULL;
    W_("%s '%s''s unit is %s", what_, name, D_(u));
    return say4(out, n, "A09", what, "a unit's name, a word", D_(u), "unit=\"code\", the unit a switch case declares");
}

// "action": NAME, LABEL, HANDLER, ARITY, OPTIONS, ROW'S TYPE (the type's name of the state
// row= names, nothing where it names none), CHECKING (a bool: the checker's run, where a
// console letter is refused rather than dropped)
static const char *r_action(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what, *fix = M->fix;
    int k = arg(A, 0), l = arg(A, 1), h = arg(A, 2), ar = arg(A, 3), o = arg(A, 4), rt = arg(A, 5),
        chk = arg(A, 6);
    if (!IS(A, k, 't') || !is_name(A->v[k].s)) {
        W_("an action's name is %s", D_(k));
        return say4(out, n, "A09", what, "a word: letters, digits and _", D_(k), "ui.action(\"add\", \"Add one\", add)");
    }
    const char *name = A->v[k].s;
    if (!IS(A, l, 't')) {
        W_("the action '%s''s label is %s", name, D_(l));
        return say4(out, n, "A09", what, "a text", D_(l),
                    IS(A, l, 'f') ? "ui.action(NAME, LABEL, HANDLER): the label comes before the handler" : "a label a person reads");
    }
    if (!A->v[l].n) {
        W_("the action '%s' has no label", name);
        F_("a handler nobody sees is a hook: ui.hook(\"%s\", handler)", name);
        return say4(out, n, "A08", what, "the words every node naming it shows", "", fix);
    }
    const char *bad = options(A, o, "action", UIT_SACTION_PROPS, NULL, name, out, n, M);
    if (bad)
        return bad;
    int push = dget(A, o, "push"), takes = dget(A, o, "takes"), row = dget(A, o, "row"),
        when = dget(A, o, "when"), off = dget(A, o, "off"), chars = dget(A, o, "chars"),
        keys = dget(A, o, "keys"), icon = dget(A, o, "icon"), hint = dget(A, o, "hint");
    if (push >= 0) {
        if (GIVEN(A, h)) {
            W_("the action '%s' pushes a page and has a handler", name);
            F_("ui.action(\"%s\", \"%s\", nothing, push=PAGE)", name, A->v[l].s);
            return say4(out, n, "P03", what, "no handler", "a handler", fix);
        }
        if (takes >= 0) {
            W_("the action '%s' pushes a page and declares takes=", name);
            return say4(out, n, "P02", what, "no takes", D_(takes), "drop takes=; the page's arg is its row");
        }
        if (!IS(A, push, 't') && !IS(A, push, 'f')) {
            W_("the action '%s''s push is %s", name, D_(push));
            return say4(out, n, "A09", what, "a page", D_(push), "push= the page");
        }
    } else if (!IS(A, h, 'f')) {
        W_("the action '%s''s handler is %s", name, D_(h));
        return say4(out, n, "A09", what, "a function", D_(h),
                    GIVEN(A, h) ? "pass the function itself, not its result" : "ui.action(NAME, LABEL, handler)");
    }
    const char *t = IS(A, takes, 't') ? A->v[takes].s : "none";
    if ((bad = takes_bad(A, takes, "action", name, out, n, M)))
        return bad;
    if (row >= 0) {
        if (!IS(A, row, 't') || !IS(A, rt, 't') || strcmp(A->v[rt].s, "row_of")) {
            W_("the action '%s''s row %s names no row_of", name, D_(row));
            return say4(out, n, "A09", what, "a ui.row_of state", IS(A, rt, 't') ? A->v[rt].s : "undeclared",
                        "row= a state declared ui.row_of(MODEL)");
        }
        if (takes >= 0 && strcmp(t, "row")) {
            W_("the action '%s' acts on the row '%s' and takes \"%s\"", name, A->v[row].s, t);
            return say4(out, n, "A02", what, "takes=\"row\"", "", "takes=\"row\"");
        }
        t = "row";
    }
    if (chars >= 0 && strcmp(t, "char")) {
        W_("the action '%s' has chars= and takes \"%s\"", name, t);
        return say4(out, n, "A02", what, "takes=\"char\"", "", "takes=\"char\": it is handed each typed character");
    }
    if (off >= 0 && !(IS(A, off, 't') && has_word(UIT_SOFFS, A->v[off].s))) {
        W_("the action '%s''s off is %s", name, D_(off));
        return say4(out, n, "A09", what, "\"hide\" or \"grey\"", D_(off), "off=\"hide\"");
    }
    if ((when >= 0 || row >= 0) && off < 0) {
        W_("the action '%s' can be off (%s) and does not say how it looks then", name, when >= 0 ? "when=" : "row=");
        return say4(out, n, "O01", what, "off=\"hide\" (its nodes go) or off=\"grey\" (they stay, dimmed, not a stop)", "",
                    "off=\"hide\"");
    }
    if (off >= 0 && when < 0 && row < 0) {
        W_("the action '%s' has off= and is never off", name);
        return say4(out, n, "O02", what, "off with when= or row=", "", "drop off=, or give the condition: when=\"COND\"");
    }
    if (icon >= 0 && !(IS(A, icon, 't') && !strchr(A->v[icon].s, '{'))) {
        W_("the action '%s''s icon is %s", name, D_(icon));
        return say4(out, n, "I02", what, "an icon's name", D_(icon),
                    "icon=\"play\"; a node's icon=\"{...}\" where it must change");
    }
    if (hint >= 0 && !IS(A, hint, 't')) {
        W_("the action '%s''s hint is %s", name, D_(hint));
        return say4(out, n, "A09", what, "a text", D_(hint), "hint=\"...\"");
    }
    if ((bad = unit_of(A, o, "the action", name, out, n, M)))
        return bad;
    if (keys >= 0 && !IS(A, keys, 'l')) {
        W_("the action '%s''s keys are %s", name, D_(keys));
        return say4(out, n, IS(A, keys, 't') ? "K03" : "A09", what, "a list of keys", D_(keys), "keys=[\"ctrl+f\", \"role:search\"]");
    }
    for (int i = keys + 1, m = 0; keys >= 0 && m < A->v[keys].cnt; m++, i = A->v[i].end) {
        const char *v = A->v[i].s;
        if (!IS(A, i, 't')) {
            W_("the action '%s''s key is %s", name, D_(i));
            return say4(out, n, "A09", what, "a text", D_(i), "keys=[\"ctrl+f\", \"role:search\"]");
        }
        if (!strncmp(v, "role:", 5) && has_word(UIT_SSHELL_ROLES, v + 5)) {
            W_("the action '%s' takes the shell's role '%s'", name, v + 5);
            return say4(out, n, "K01", what, "a role of the app's", "", "a role such as role:more");
        }
        int letter = v[0] && !v[1] && ((v[0] >= 'a' && v[0] <= 'z') || (v[0] >= 'A' && v[0] <= 'Z') || v[0] == ',' || v[0] == '.');
        if (letter && strchr("qemnwasdlkQEMNWASDLK", v[0])) {
            if (!(IS(A, chk, 'b') && A->v[chk].s[0] == '1'))
                continue;
            W_("the action '%s' takes the console's key '%s'", name, v);
            return say4(out, n, "K04", what, "a letter the console keeps for none (not Q E M N W A S D L K)", "",
                        "a role (role:menu, role:new, ...) or another letter");
        }
        int chord = !strncmp(v, "ctrl+", 5) && v[5] && !v[6] && ((v[5] >= 'a' && v[5] <= 'z') || (v[5] >= 'A' && v[5] <= 'Z'));
        if (!(letter || chord || !strcmp(v, "shift+enter") || (!strncmp(v, "role:", 5) && has_word(UIT_SROLES, v + 5)))) {
            W_("the action '%s''s key '%s'", name, v);
            listed(UIT_SROLES, M->exp, sizeof M->exp);
            F_("keys=[\"f\", \"ctrl+f\", \"role:search\"], a role one of %s", M->exp);
            return say4(out, n, "K03", what, "a letter, \",\" or \".\", ctrl+LETTER, shift+enter or role:NAME", "", fix);
        }
    }
    return arity(A, ar, name, t, out, n, M, "A03");
}

// "hook": NAME, HANDLER, ARITY, OPTIONS
static const char *r_hook(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    int k = arg(A, 0), h = arg(A, 1), ar = arg(A, 2), o = arg(A, 3);
    if (!IS(A, k, 't') || !is_name(A->v[k].s)) {
        W_("a hook's name is %s", D_(k));
        return say4(out, n, "A09", what, "a word: letters, digits and _", D_(k), "ui.hook(\"saved\", saved)");
    }
    const char *name = A->v[k].s;
    if (!IS(A, h, 'f')) {
        W_("the hook '%s''s handler is %s", name, D_(h));
        return say4(out, n, "A09", what, "a function", D_(h),
                    IS(A, h, 't') ? "ui.hook(NAME, HANDLER): a hook has no label" : "pass the function itself");
    }
    const char *bad = options(A, o, "hook", UIT_SHOOK_PROPS, "label,icon,keys,when,off,hint,row,chars,push", name, out, n, M);
    if (bad)
        return bad;
    int takes = dget(A, o, "takes");
    const char *t = IS(A, takes, 't') ? A->v[takes].s : "none";
    if ((bad = takes_bad(A, takes, "hook", name, out, n, M)))
        return bad;
    if ((bad = unit_of(A, o, "the hook", name, out, n, M)))
        return bad;
    return arity(A, ar, name, t, out, n, M, "A03");
}

// "work": NAME, STEP, ARITY, OPTIONS (due, budget, unit)
static const char *r_work(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    int k = arg(A, 0), h = arg(A, 1), ar = arg(A, 2), o = arg(A, 3);
    if (!IS(A, k, 't') || !is_name(A->v[k].s)) {
        W_("a work's name is %s", D_(k));
        return say4(out, n, "A09", what, "a word", D_(k), "ui.work(\"index\", step, \"busy\")");
    }
    const char *name = A->v[k].s;
    if (!IS(A, h, 'f')) {
        W_("the work '%s''s step is %s", name, D_(h));
        return say4(out, n, "A09", what, "a function", D_(h), "pass the function itself");
    }
    const char *bad = options(A, o, "work", "due,budget,unit", NULL, name, out, n, M);
    if (bad)
        return bad;
    if (IS(A, ar, 'i') && strcmp(A->v[ar].s, "0")) {
        W_("the work '%s''s step takes %s parameters", name, A->v[ar].s);
        return say4(out, n, "A02", what, "none: a step reads state", "", "a step of no parameters");
    }
    int b = dget(A, o, "budget");
    if (b >= 0 && !(IS(A, b, 'i') && atoi_(A->v[b].s) >= 1 && atoi_(A->v[b].s) <= 16)) {
        W_("the work '%s''s budget is %s", name, D_(b));
        return say4(out, n, "W02", what, "an int of milliseconds, 1 to 16", D_(b), "budget=4 (milliseconds, 1 to 16)");
    }
    int d = dget(A, o, "due");
    if (!IS(A, d, 't') && !IS(A, d, 'b')) {
        W_("the work '%s''s due is %s", name, D_(d));
        return say4(out, n, "C01", what, "a condition text", D_(d), "a condition text, such as \"busy && !done\"");
    }
    return unit_of(A, o, "the work", name, out, n, M);
}

static int frac(const dargs_t *A, int i, int fr)
{
    if (IS(A, i, 'i'))
        return atoi_(A->v[i].s) > 0;
    if (!fr || !IS(A, i, 't'))
        return 0;
    const char *s = A->v[i].s, *sl = strchr(s, '/');
    if (!sl || sl == s || !sl[1])
        return 0;
    for (const char *c = s; *c; c++)
        if (c != sl && (*c < '0' || *c > '9'))
            return 0;
    int a = atoi_(s), b = atoi_(sl + 1);
    return a > 0 && a <= b;
}

// "app": TITLE, FIELDS (a table), FIRST (where the first ui.app stands, nothing where it is the
// first), APP (a bool: an app's, refused the shell's own fields)
static const char *r_app(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what, *fix = M->fix;
    int t = arg(A, 0), o = arg(A, 1), first = arg(A, 2), app = arg(A, 3);
    if (GIVEN(A, first)) {
        W_("a second ui.app (the first at %s)", A->v[first].s);
        return say4(out, n, "D01", what, "one app declaration", "", "one ui.app(...) an app");
    }
    if (!IS(A, t, 't')) {
        W_("ui.app's title is %s", D_(t));
        return say4(out, n, "N01", what, "a text", D_(t), "ui.app(\"Counter\", icon=\"calc\")");
    }
    for (int i = o + 1, m = 0; IS(A, o, 'd') && m < A->v[o].cnt; m++, i = A->v[A->v[i].end].end) {
        const char *k = A->v[i].s;
        int v = A->v[i].end;
        if (has_word(UIT_SSHELL_APP_FIELDS, k)) {
            if (!(IS(A, app, 'b') && A->v[app].s[0] == '1'))
                continue;
            W_("ui.app %s= is the shell's own, not an app's", k);
            return say4(out, n, "N09", what, "an app's own field", "", "drop it");
        }
        if (!has_word(UIT_SAPP_FIELDS, k)) {
            W_("ui.app takes no field '%s'", k);
            return say4(out, n, "D01", what, listed(UIT_SAPP_FIELDS, M->exp, sizeof M->exp), "",
                        !strcmp(k, "x") || !strcmp(k, "y") || !strcmp(k, "place") || !strcmp(k, "z") || !strcmp(k, "focus")
                        || !strcmp(k, "show") ? "drop it: where a window stands is the console's"
                        : !strcmp(k, "tools") ? "a tools node in the tree" : "drop it");
        }
        int sz = !strcmp(k, "size");
        if (sz || !strcmp(k, "min")) {
            int ok = IS(A, v, 'l') && A->v[v].cnt == 2 && frac(A, v + 1, sz) && frac(A, A->v[v + 1].end, sz);
            if (!ok) {
                W_("ui.app's %s is %s", k, D_(v));
                F_("%s", sz ? "size=(\"7/8\", \"7/8\")" : "min=(480, 320)");
                return say4(out, n, "D02", what, sz ? "(w, h), each in desk units or a fraction of the glass (\"7/8\")"
                            : "(w, h) in desk units", D_(v), fix);
            }
        }
        if (!strcmp(k, "glass") && !(IS(A, v, 't') && has_word("never,may,first", A->v[v].s))) {
            W_("ui.app's glass is %s", D_(v));
            return say4(out, n, "D01", what, "never, may or first", D_(v), "glass=\"may\"");
        }
        if (!strcmp(k, "back") && !(IS(A, v, 't') && is_name(A->v[v].s))) {
            W_("ui.app's back is %s", D_(v));
            return say4(out, n, "D01", what, "\"pages\", or the name of an action", D_(v), "back=\"pages\"");
        }
        if (!strcmp(k, "icon") && !IS(A, v, 't')) {
            W_("ui.app's icon is %s", D_(v));
            return say4(out, n, "D01", what, "an icon's name", D_(v), "icon=\"calc\"");
        }
    }
    return NULL;
}

// "page": NAME, BUILD, OPTIONS (a page a front registers by name: a Lua app's)
static const char *r_page(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    int k = arg(A, 0), b = arg(A, 1), o = arg(A, 2);
    if (!IS(A, k, 't') || !is_name(A->v[k].s)) {
        W_("a page's name is %s", D_(k));
        return say4(out, n, "N01", what, "a word", D_(k), "ui.page(\"home\", home, { title = \"Home\" })");
    }
    if (!IS(A, b, 'f')) {
        W_("the page '%s''s build is %s", A->v[k].s, D_(b));
        return say4(out, n, "N01", what, "a function", D_(b), "pass the function, not its result");
    }
    const char *bad = options(A, o, "page", NULL, NULL, A->v[k].s, out, n, M);
    if (bad)
        return bad;
    for (int i = 0; i < 2; i++) {
        int v = dget(A, o, i ? "status" : "title");
        if (v >= 0 && !IS(A, v, 't')) {
            W_("the page '%s''s %s is %s", A->v[k].s, i ? "status" : "title", D_(v));
            return say4(out, n, "N01", what, "a template", D_(v), "a text: title = \"{n} left\"");
        }
    }
    return NULL;
}

// "keys": KEY, NAME, UNIT, OTHER, OTHER'S UNIT: two actions on one key
static const char *r_keys(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    int k = arg(A, 0), a = arg(A, 1), u = arg(A, 2), b = arg(A, 3), ou = arg(A, 4);
    int same = GIVEN(A, u) && GIVEN(A, ou) && !strcmp(A->v[u].s, A->v[ou].s);
    if (GIVEN(A, u) && GIVEN(A, ou) && !same)
        return NULL;            // two units' actions: the engine refuses them where both show (U08)
    W_("the key '%s' is on '%s' and on '%s'", TXT(A, k), TXT(A, b), TXT(A, a));
    return say4(out, n, "K02", what, "one key, one action", "", same || (!GIVEN(A, u) && !GIVEN(A, ou))
                ? "give the key to one of them" : "an app's key is live beside every unit: give the key to one of them");
}

// "twice": NAME, WHAT (state, action, hook, work, derive, page, labels), FIRST (what the name
// already is), WHERE (the first's place)
static const char *r_twice(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what, *fix = M->fix;
    int k = arg(A, 0), w = arg(A, 1), f = arg(A, 2), at = arg(A, 3);
    W_("'%s' is declared twice: the %s and the %s first at %s", TXT(A, k), TXT(A, w), TXT(A, f), TXT(A, at));
    F_("one name, one thing: rename one");
    return say4(out, n, "U02", what, "one name in one key space", "", fix);
}

// a switch's or rows' case `c`'s body `b`: a function, or on a switch a unit's case, a pair of
// its function and its unit's name (Python's (body, "NAME"), Lua's { body, unit = "NAME" })
static const char *case_body(const dargs_t *A, int sw, const char *c, int b, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    char d[64];
    if (IS(A, b, 'f'))
        return NULL;
    int fn = -1, unit = -1;
    if (sw && IS(A, b, 'l') && A->v[b].cnt == 2) {
        fn = b + 1;
        unit = A->v[fn].end;
    } else if (sw && IS(A, b, 'd')) {
        for (int i = b + 1, m = 0; m < A->v[b].cnt; m++, i = A->v[A->v[i].end].end) {
            const char *p = A->v[i].s;
            if (!strcmp(p, "1"))
                fn = A->v[i].end;
            else if (!strcmp(p, "unit"))
                unit = A->v[i].end;
            else {
                W_("the case '%s' has '%s'", c, p);
                return say4(out, n, "N01", what, "{ body, unit = \"NAME\" }", p, "the body and its unit alone");
            }
        }
    } else {
        const char *f = desc(A, b, d, sizeof d);
        W_("the case '%s' is %s", c, f);
        return say4(out, n, "N01", what, sw ? "a function, or { body, unit = \"NAME\" }" : "a function",
                    f, sw ? "a function that builds the case" : "a function that builds the row");
    }
    if (unit < 0 || !IS(A, unit, 't') || !is_name(A->v[unit].s)) {
        const char *f = desc(A, unit, d, sizeof d);
        W_("the case '%s''s unit is %s", c, f);
        return say4(out, n, "N01", what, "a word", f, "unit = \"NAME\", a word");
    }
    if (!IS(A, fn, 'f')) {
        const char *f = desc(A, fn, d, sizeof d);
        W_("the case '%s''s body is %s", c, f);
        return say4(out, n, "N01", what, "a function", f, "a function that builds the case");
    }
    return NULL;
}

// "cases": SITE ("ui.switch", "ui.rows"), NAME, VALUES (a list: what it can be), CASES (a
// list: the cases given, "_" every other), BODIES (a list, CASES' order: each case's body)
static const char *r_cases(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what, *fix = M->fix;
    int s = arg(A, 0), k = arg(A, 1), vl = arg(A, 2), cl = arg(A, 3), bl = arg(A, 4);
    int any = 0;
    for (int c = cl + 1, m = 0; IS(A, cl, 'l') && m < A->v[cl].cnt; m++, c = A->v[c].end) {
        if (!strcmp(A->v[c].s, "_")) {
            any = 1;
            continue;
        }
        int ok = 0;
        for (int v = vl + 1, j = 0; IS(A, vl, 'l') && j < A->v[vl].cnt; j++, v = A->v[v].end)
            ok |= !strcmp(A->v[v].s, A->v[c].s);
        if (!ok) {
            W_("%s('%s') has a case '%s' it cannot be", TXT(A, s), TXT(A, k), A->v[c].s);
            return say4(out, n, "T02", what, "one of its values, or _", "", "drop the case, or name a value");
        }
    }
    for (int c = cl + 1, b = bl + 1, m = 0; IS(A, cl, 'l') && IS(A, bl, 'l') && m < A->v[cl].cnt && m < A->v[bl].cnt;
         m++, c = A->v[c].end, b = A->v[b].end) {
        const char *bad = case_body(A, !strcmp(TXT(A, s), "ui.switch"), A->v[c].s, b, out, n, M);
        if (bad)
            return bad;
    }
    if (any)
        return NULL;
    size_t at = 0;
    M->exp[0] = 0;
    for (int v = vl + 1, j = 0; IS(A, vl, 'l') && j < A->v[vl].cnt; j++, v = A->v[v].end) {
        int ok = 0;
        for (int c = cl + 1, m = 0; m < A->v[cl].cnt; m++, c = A->v[c].end)
            ok |= !strcmp(A->v[v].s, A->v[c].s);
        if (!ok && at + 2 < sizeof M->exp)
            at += (size_t)snprintf(M->exp + at, sizeof M->exp - at, "%s%s", at ? ", " : "", A->v[v].s);
    }
    if (!at)
        return NULL;
    W_("%s('%s') has no case for %s", TXT(A, s), TXT(A, k), M->exp);
    F_("a case for each value, or \"_\" for the rest");
    return say4(out, n, "T04", what, "a case for every value, or _", "", fix);
}

// "cover": SITE, NAME, TABLE (a label table's name), WORDS (a list: the table's values, nothing
// where no table has the name), VALUES (a list: what the state can be)
static const char *r_cover(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what, *fix = M->fix;
    int s = arg(A, 0), k = arg(A, 1), t = arg(A, 2), wl = arg(A, 3), vl = arg(A, 4);
    if (!IS(A, wl, 'l')) {
        W_("%s('%s') has no label table %s", TXT(A, s), TXT(A, k), D_(t));
        F_("labels= the name of a ui.labels table");
        return say4(out, n, "T02", what, "a label table's name", "", fix);
    }
    size_t at = 0;
    M->exp[0] = 0;
    for (int v = vl + 1, j = 0; IS(A, vl, 'l') && j < A->v[vl].cnt; j++, v = A->v[v].end) {
        int ok = 0;
        for (int c = wl + 1, m = 0; m < A->v[wl].cnt; m++, c = A->v[c].end)
            ok |= !strcmp(A->v[v].s, A->v[c].s);
        if (!ok && at + 2 < sizeof M->exp)
            at += (size_t)snprintf(M->exp + at, sizeof M->exp - at, "%s%s", at ? ", " : "", A->v[v].s);
    }
    if (!at)
        return NULL;
    W_("%s('%s'): the labels '%s' have no word for %s", TXT(A, s), TXT(A, k), TXT(A, t), M->exp);
    F_("add them to ui.labels('%s', ...)", TXT(A, t));
    return say4(out, n, "T04", what, "a label for every value", "", fix);
}

// "off": SITE (a two-way control's kind), NAME, WHEN, OFF: a control's when= and off= together
static const char *r_off(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    char *what = M->what;
    int s = arg(A, 0), k = arg(A, 1), w = arg(A, 2), o = arg(A, 3);
    if (GIVEN(A, w) && !GIVEN(A, o)) {
        W_("ui.%s('%s') can be off (when=) and does not say how it looks then", TXT(A, s), TXT(A, k));
        return say4(out, n, "O01", what, "off=\"hide\" (it goes) or off=\"grey\" (it stays, dimmed, not a stop)", "",
                    "off=\"grey\"");
    }
    if (GIVEN(A, o) && !GIVEN(A, w)) {
        W_("ui.%s('%s') has off= and is never off", TXT(A, s), TXT(A, k));
        return say4(out, n, "O02", what, "off with when=", "", "drop off=, or give the condition: when=\"COND\"");
    }
    return NULL;
}

// the nearest of list `l`'s texts to `word`, as uit_check_prop's near (difflib's ratio, 0.6),
// "" where none is near
static const char *near_in(const dargs_t *A, int l, const char *word, char *b, size_t n)
{
    int best = 599;
    b[0] = 0;
    for (int i = l + 1, m = 0; IS(A, l, 'l') && m < A->v[l].cnt; m++, i = A->v[i].end) {
        int r = ratio_x1000(A->v[i].s, word);
        if (r > best)
            best = r, snprintf(b, n, "'%s'", A->v[i].s);
    }
    return b;
}

// "site": WHAT (the site, as a message names it), NAME (what it names), ACTION (a table: the
// named action's hook (a bool), takes and row (its row_of's model), nothing where no action or
// hook has the name), HANDS (what the site hands: none, row, arg, char, pointer), LIST (the
// model of the rows the site is in, nothing outside), PERSON (a bool: a person sees the site),
// LABEL OF (the action whose label NAME is, nothing where none), NAMES (a list: every action's
// and hook's), CODE (A02, or W01 for a two-way control's on= and changed=)
static const char *r_site(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    int w = arg(A, 0), k = arg(A, 1), a = arg(A, 2), h = arg(A, 3), l = arg(A, 4), p = arg(A, 5),
        lab = arg(A, 6), names = arg(A, 7), code = arg(A, 8);
    const char *what = TXT(A, w), *name = TXT(A, k);
    if (!IS(A, k, 't')) {
        W_("%s is given %s", what, D_(k));
        return say4(out, n, "A01", M->what, "an action's name", D_(k),
                    IS(A, k, 'f') ? "ui.action(\"NAME\", \"Label\", fn) once, then its name here"
                    : "a handler called instead of named? name its action: \"add\", not add()");
    }
    if (!IS(A, a, 'd')) {
        if (GIVEN(A, lab)) {
            W_("%s: '%s' is the label of the action '%s'", what, name, A->v[lab].s);
            F_("name the action: '%s'", A->v[lab].s);
            return say4(out, n, "A01", M->what, "an action's name", "its label", M->fix);
        }
        W_("%s names '%s', which is no action", what, name);
        near_in(A, names, name, M->exp, sizeof M->exp);
        if (M->exp[0])
            F_("did you mean %s?", M->exp);
        else
            F_("declare it: ui.action(\"%s\", \"Label\", handler)", name);
        return say4(out, n, "A01", M->what, "a declared action", "", M->fix);
    }
    int hook = dget(A, a, "hook"), takes = dget(A, a, "takes"), row = dget(A, a, "row");
    if (IS(A, p, 'b') && A->v[p].s[0] == '1' && IS(A, hook, 'b') && A->v[hook].s[0] == '1') {
        W_("%s names the hook '%s', where a person sees an action", what, name);
        F_("ui.action(\"%s\", \"Label\", handler)", name);
        return say4(out, n, "H01", M->what, "an action: a person sees its label", "a hook", M->fix);
    }
    if (GIVEN(A, row) && GIVEN(A, l) && strcmp(A->v[row].s, A->v[l].s)) {
        W_("'%s' acts on a row of '%s'; %s is in a list of '%s'", name, A->v[row].s, what, A->v[l].s);
        F_("a second action with row= a ui.row_of(\"%s\")", A->v[l].s);
        snprintf(M->exp, sizeof M->exp, "rows of '%s'", A->v[row].s);
        snprintf(M->db, sizeof M->db, "rows of '%s'", A->v[l].s);
        return say4(out, n, "A07", M->what, M->exp, M->db, M->fix);
    }
    const char *t = IS(A, takes, 't') ? A->v[takes].s : "none", *hands = TXT(A, h);
    if (!strcmp(hands, t) || (GIVEN(A, row) && !strcmp(hands, "none")))
        return NULL;
    int w01 = IS(A, code, 't') && !strcmp(A->v[code].s, "W01");
    W_("%s hands %s to '%s', which takes \"%s\"", what, !strcmp(hands, "none") ? "nothing" : hands, name, t);
    snprintf(M->exp, sizeof M->exp, "takes=\"%s\"", hands);
    if (w01)
        F_("takes=\"%s\", %s", hands, !strcmp(hands, "none") ? "reading the state" : "handed the row");
    else
        F_("declare it takes=\"%s\", or a second %s for this site", hands,
           IS(A, hook, 'b') && A->v[hook].s[0] == '1' ? "hook" : "action");
    return say4(out, n, w01 ? "W01" : "A02", M->what, M->exp, t, M->fix);
}

// "options": KIND (action, hook, work, page), NAME, OPTIONS: the options alone (a front whose
// call takes them as named arguments checks them before the call)
static const char *r_options(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    int k = arg(A, 0), nm = arg(A, 1), o = arg(A, 2);
    const char *kind = TXT(A, k), *opts = !strcmp(kind, "action") ? UIT_SACTION_PROPS
                                          : !strcmp(kind, "hook") ? UIT_SHOOK_PROPS
                                          : !strcmp(kind, "work") ? "due,budget,unit" : NULL;
    return options(A, o, kind, opts, strcmp(kind, "hook") ? NULL : "label,icon,keys,when,off,hint,row,chars,push",
                   TXT(A, nm), out, n, M);
}

// "push": NAME (the action), PUSH, PAGES (a list: the pages' names, nothing where a front's
// pages are its functions): a push names a page
static const char *r_push(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    int k = arg(A, 0), p = arg(A, 1), l = arg(A, 2);
    if (IS(A, p, 'f'))
        return NULL;
    for (int i = l + 1, m = 0; IS(A, l, 'l') && IS(A, p, 't') && m < A->v[l].cnt; m++, i = A->v[i].end)
        if (!strcmp(A->v[i].s, A->v[p].s))
            return NULL;
    W_("the action '%s' pushes %s, which is no page", TXT(A, k), D_(p));
    return say4(out, n, "P01", M->what, IS(A, l, 'l') ? "a page's name" : "a page function", D_(p),
                IS(A, l, 'l') ? "ui.page(NAME, build) for it" : "push the page function: push=about, where about opens `with ui.page(\"About\"):`");
}

// "state": NAME, NAMES (a list: the states declared): S01 where NAME is none of them
static const char *r_state(const dargs_t *A, char *out, size_t n, dmsg_t *M)
{
    int k = arg(A, 0), l = arg(A, 1);
    near_t N = {.score = {-1, -1}};
    size_t at = 0;
    M->exp[0] = 0;
    for (int i = l + 1, m = 0; IS(A, l, 'l') && m < A->v[l].cnt; m++, i = A->v[i].end) {
        if (!strcmp(A->v[i].s, TXT(A, k)))
            return NULL;
        near_add(&N, A->v[i].s, strlen(A->v[i].s), TXT(A, k));
        if (at + 2 < sizeof M->exp)
            at += (size_t)snprintf(M->exp + at, sizeof M->exp - at, "%s%s", at ? ", " : "", A->v[i].s);
    }
    char nm[88];
    near_say(&N, nm, sizeof nm);
    W_("no state named '%s'", TXT(A, k));
    if (nm[0])
        F_("did you mean %s?", nm);
    else
        F_("declare it in the app's state with its initial value");
    return say4(out, n, "S01", M->what, at ? M->exp : "a declared state", TXT(A, k), M->fix);
}

typedef const char *(*drule_fn)(const dargs_t *, char *, size_t, dmsg_t *);
static const struct {
    const char *name;
    drule_fn fn;
} RULES[] = {
    {"enum", r_enum}, {"type", r_type}, {"model", r_model}, {"row_of", r_row_of}, {"doc", r_doc},
    {"labels", r_labels}, {"derive", r_derive}, {"action", r_action}, {"hook", r_hook}, {"work", r_work},
    {"app", r_app}, {"page", r_page}, {"keys", r_keys}, {"twice", r_twice}, {"cases", r_cases},
    {"cover", r_cover}, {"off", r_off}, {"push", r_push}, {"options", r_options}, {"site", r_site},
    {"state", r_state},
};

const char *uit_check_decl(const char *rule, const char *args, size_t n, char *out, size_t cap)
{
    dargs_t A;
    dmsg_t M;
    if (parse(&A, args, n) < 0)
        return NULL;
    for (size_t i = 0; i < sizeof RULES / sizeof RULES[0]; i++)
        if (!strcmp(RULES[i].name, rule))
            return RULES[i].fn(&A, out, cap, &M);
    snprintf(out, cap, "no rule '%s'\x1f\x1f\x1f\x1f", rule);
    return "X01";
}

const char *uit_check_run(int running, int op, int flags, const char *name, char *out, size_t n)
{
    char what[120];
    if (op == UIT_OP_WRITE) {
        if (flags & UIT_RF_DERIVE) {
            snprintf(what, sizeof what, "s.%s is a derive: the engine computes it, nobody writes it", name);
            return say4(out, n, "S09", what, "a write to a name it reads", "a write", "write the names it reads");
        }
        if (running == UIT_RUN_BUILD) {
            snprintf(what, sizeof what, "s.%s written inside a build", name);
            return say4(out, n, "B02", what, "a build names state; handlers write it", "a write",
                        "name an action the node fires: on=\"add\"");
        }
        if (running == UIT_RUN_DRAW) {
            snprintf(what, sizeof what, "s.%s written inside a draw", name);
            return say4(out, n, "S06", what, "writes happen in handlers", "a write in a draw",
                        "write it in the handler of the event; a draw reads");
        }
        if (running == UIT_RUN_NONE) {
            snprintf(what, sizeof what, "s.%s written outside a handler", name);
            return say4(out, n, "S06", what, "writes happen in handlers; a service posts", "a write outside one",
                        "post(\"HOOK\", value) from a service or a callback, and the hook writes it; "
                        "a first value is written in the opened hook");
        }
        return NULL;
    }
    if (op == UIT_OP_READ) {
        if (running == UIT_RUN_BUILD) {
            snprintf(what, sizeof what, "s.%s read inside a build", name);
            return say4(out, n, "B01", what, "a build names state; it does not read it", "a read",
                        "\"{NAME}\" in a text, \"NAME\" in a condition or for a two-way control; a switch "
                        "or rows by kind where the structure depends on it; the page's reads= where the build does");
        }
        if (running == UIT_RUN_DRAW && (flags & UIT_RF_UNLISTED)) {
            snprintf(what, sizeof what, "a canvas draw reads s.%s, which its reads= does not list", name);
            return say4(out, n, "R01", what, "reads= naming it", "a read",
                        "add it to the canvas's reads=");
        }
        return NULL;
    }
    if (op == UIT_OP_PICTURE) {
        if (running == UIT_RUN_HANDLER)
            return NULL;
        snprintf(what, sizeof what, "%s outside a handler", name);
        return say4(out, n, "S06", what, "a handler",
                    running == UIT_RUN_BUILD ? "a build" : running == UIT_RUN_DRAW ? "a draw" : "no handler",
                    "call it in a handler, or in the opened hook; a service posts and its hook puts");
    }
    // a command (push, pop, focus, after, cancel, damage), a question to the engine, a post
    if (running == UIT_RUN_BUILD) {
        snprintf(what, sizeof what, "ui.%s inside a build", name);
        if (op == UIT_OP_ASK)
            return say4(out, n, "B01", what, "a build asks the engine nothing", "a question",
                        "a template, a condition, a switch or rows by kind");
        return say4(out, n, "B02", what, "a build names; handlers act", "a command",
                    "name an action the node fires (on=\"NAME\"), and act in its handler");
    }
    if (op == UIT_OP_POST || op == UIT_OP_ASK)
        return NULL;            // a service posts; a question is answered wherever an app runs
    if (running == UIT_RUN_NONE || (running == UIT_RUN_DRAW && op == UIT_OP_COMMAND)) {
        snprintf(what, sizeof what, "ui.%s outside a handler", name);
        return say4(out, n, "A10", what, "a handler",
                    running == UIT_RUN_DRAW ? "a draw" : "no handler",
                    "call it from a handler or the opened hook; a service posts");
    }
    return NULL;
}
