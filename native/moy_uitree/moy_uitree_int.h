// The engine's insides, shared by its three files (moy_uitree.h is the API).
#ifndef MOY_UITREE_INT_H
#define MOY_UITREE_INT_H

#include "moy_uitree.h"

// Every block the engine holds comes from these three (moy_uitree.c), which
// count it (uit_mem) and take it from native/moy_kernel's allocator: PSRAM on
// a board, the C library's malloc on the host. ESP-IDF's own malloc serves a
// block under the always-internal threshold (8 KB on an S3) from internal
// SRAM, and an engine's store is many small blocks. A block takes the lifetime
// of the engine uit_use named last (uit_new's `lasting`).
void *uit_malloc(size_t n);
void *uit_realloc(void *p, size_t n);
void uit_mfree(void *p);
#define UIT_MALLOC uit_malloc
#define UIT_REALLOC uit_realloc
#define UIT_FREE uit_mfree
// The states a page's gen can count, every page's of the app together (more: it carries none, and
// a scroll or a changed word draws the page whole).
#define UIT_GEN_SLOTS 512
#define UIT_GEN_BYTES (UIT_GEN_SLOTS / 8)

// A refusal's words: the prose on the host, whose checker prints it; on a
// board (UIT_TERSE) the names involved alone, the code (the error's number,
// the contract's, `uit_error_code`) saying what kind of mistake it is.
#ifdef UIT_TERSE
#define UIT_MSG(prose, terse) terse
#else
#define UIT_MSG(prose, terse) prose
#endif

#define UIT_NONE 0xFFFFu
#define UIT_ERR 256             // bytes of a failure's words
#define UIT_ID_MAX 31           // bytes of a node id the toolkit keeps
#define UIT_FIELDS 16

// A growable byte buffer: the string pool, the scratch, the trace, the events' texts.
typedef struct {
    char *p;
    uint32_t n, cap;
} uit_buf_t;

int uit_buf_put(uit_buf_t *b, const char *s, size_t n);         // offset, NUL after; -1 no memory
int uit_buf_puts(uit_buf_t *b, const char *s);
int uit_buf_printf(uit_buf_t *b, const char *fmt, ...);         // appended, no NUL counted
void uit_buf_text(uit_buf_t *b, const char *s, size_t n);       // ...at most `n` bytes of `s` as they are
void uit_buf_int(uit_buf_t *b, int32_t v);                      // ...a number, what "%ld" says
#define UIT_INT_MAX 12
char *uit_int_text(char t[UIT_INT_MAX], int32_t v);             // its text, somewhere in `t`
void uit_buf_repr(uit_buf_t *b, const char *s, size_t n);       // Python's repr of a text
void uit_buf_free(uit_buf_t *b);

// A model's fields: each one's name (pool) and type, and an enum field's
// values (NUL-separated in the pool; fnvals 0 for any other field).
typedef struct {
    uint8_t ftype[UIT_FIELDS];
    uint16_t fname[UIT_FIELDS];
    uint16_t fvals[UIT_FIELDS];
    uint8_t fnvals[UIT_FIELDS];
} uit_fields_t;

struct uit_doc;                 // moy_uitree_doc.h

// A state slot.
typedef struct {
    uint16_t name;              // pool
    uint8_t type;
    uint8_t nf, key;            // a model: its fields, its key field
    uint8_t absent;             // an optional state (ui.opt) with no value
    int16_t model;              // a row_of: its model's slot
    uint16_t ver;
    uint16_t vals, nvals;       // an enum: its values, NUL-separated in the pool
    uint8_t opt;                // declared optional (ui.opt): a site that takes one asks (in padding)
    uint8_t unseen;             // a text a secret field edits: a trace and a dump star it
    int32_t i;                  // an int's, a bool's; a document's row_of: the doc gen its row was filled at
    union {
        double f;               // a number's
        struct uit_doc *doc;    // a document's row_of: the document it holds (uit_set_doc), the front's
    };
    char *s;                    // a text, an enum's value, a row_of's key
    uint32_t sn, scap;
    // a model: its fields' names and types (made by uit_model, a model's alone)
    uit_fields_t *mf;
    int nrows;
    char *cells;                // every cell's text, NUL-terminated, row by row
    uint32_t *at;               // nrows * nf offsets into cells
    uint32_t cells_n;
    // the list's cursor sync (_sync): the value focus last landed for this cur slot
    char *sync;
    uint8_t sync_set;
    uint8_t in_gen;             // UIT_IN_GEN: the page's gen counts it (all but a cur= nothing else reads);
                                // UIT_READS: something the page draws reads it
    // a derive (uit_derive): its expression, whose value the engine computes into the slot
    // (`uit_derive_settle`), a condition of a bool's and a template of a text's; -1 for a state
    // (the fields are ordered into the 32-bit layout's padding: a slot is as long as before derives)
    int16_t dexpr;
} uit_slot_t;

enum { UIT_IN_GEN = 1, UIT_READS = 2 };

#define UIT_DERIVE(S) ((S)->dexpr >= 0)

// Template ops.
enum { OP_LIT = 1, OP_VAL, OP_COUNT, OP_PLURAL, OP_BYTES, OP_FMT, OP_CHOICE, OP_MAP };
// What a value op reads.
// RK_COND: a term that is a bracketed condition of a derive's (its `ref` the condition).
enum { RK_SLOT = 1, RK_FIELD, RK_ROWOF, RK_SYS, RK_FOCUS, RK_INPUT, RK_CURRENT, RK_COND };
// System bools (@desk ...).
enum { SYS_DESK = 1, SYS_HANDHELD, SYS_WIDE, SYS_TALL, SYS_TOUCH };

typedef struct {
    uint8_t op, rk;
    int16_t ref;                // a slot, a sys id, a cond
    int16_t f;                  // a field
    uint16_t c, d;              // pool offsets / lengths / sub-templates
} uit_op_t;

typedef struct {
    uint16_t src;               // pool
    uint16_t code, ncode;
    uint8_t row, lit;           // reads a row's field; nothing but literal text
    uint8_t type;               // what it renders: one piece's type, else UIT_TEXT
} uit_tmpl_t;

typedef struct {
    uint8_t neg, rk, cmp;       // cmp 0 truth, 1 ==, 2 !=
    int16_t ref, f;
    int32_t li;
    double lf;
    uint16_t ls;                // pool: the literal text
} uit_term_t;

typedef struct {
    uint16_t src;
    uint16_t first;
    uint8_t n, any;
} uit_cond_t;

typedef struct {
    uint16_t name, label;       // pool
    int16_t hint;               // a template
    int16_t when;               // a cond or -1
    uint8_t off;
    uint8_t swipe;              // UIT_A_SWIPE_LEFT and _RIGHT, >> UIT_SWIPE_SHIFT
    uint16_t flags;             // the other UIT_A_*
    uint8_t letter;             // its first letter, the band's
    uint16_t letters;           // pool: every letter it answers
    uint16_t chars;             // pool: every character it is handed (chars=)
    uint16_t icon;              // pool: its icon ("" none)
    int16_t row;                // row=: the row_of slot whose current row it acts on, or -1
} uit_act_t;

// A prop as the build gave it, for the dump.
enum { PK_TMPL = 1, PK_COND, PK_LIT, PK_ACT, PK_STATE };
typedef struct {
    uint16_t name, src, repr;   // pool (repr UIT_NONE: none)
    uint8_t kind;
    int16_t idx;
    uint16_t next;
} uit_prop_t;

// Node flags (`lit` of a two-way control).
enum { NL_CYCLE = 1, NL_STEPS = 1, NL_COMMIT = 1, NL_SECRET = 2, NL_SWATCH = 2, NL_BLOCKS = 2, NL_FIELD = 4,
       NL_HIDE = 8, NL_PICS = 16, NL_EDGE = 16,         // NL_EDGE: a cells' edge=True
       NL_SEEK = 16,                                    // a slider's look="seek"
       NL_OPEN = 16, NL_NUMBER = 32, NL_NAME = 64 };    // a field's edit="open", keys="number", keys="name"
// A dialog's lit bits: kind="danger"; look="keys" (no button row on the T-Deck).
enum { DL_DANGER = 1, DL_KEYS = 2 };
// A cards list's lit bits: look="carousel" (one row of tiles, its centre's words under it),
// "shelf", "icons", "column"; flow=True (its grid in the page's flow); pick=True (`uit_picks`).
enum { CD_CAROUSEL = 1, CD_SHELF = 2, CD_ICONS = 4, CD_FLOW = 8, CD_COLUMN = 16, CD_PICK = 32 };
// A picture's lit bits: look="tile" (a carousel's tile of its own, its shadow round it).
enum { PC_TILE = 1 };
// A toast's lit bits: look="flat" (its pill in flat fills, filling the page's room),
// "badge" and "secret" (a banner as an achievement's, at the room's foot).
enum { TS_FLAT = 1, TS_BADGE = 2, TS_SECRET = 4 };
// A label's text options (`nbtn`): wrap= in bits 0-1 (LT_WORD, LT_CHAR), its face's
// role + 1 in bits 2-4, the toolkit's `centre` for align= in bits 5-7, lines= given.
// A split's pad= and gap= (`btn`, `nbtn`): an index of GAP_NAMES; its align= (`lit`) of ALIGNS.
// A text view's options (`lit`); its syntax's index in `btn` (UIT_DOC_PLAIN...).
enum { TV_FOLLOW = 1, TV_WRAP = 2, TV_PROSE = 4, TV_WELL = 8, TV_GUTTER = 16 };
// a scroll node's lit: follow=
enum { SC_FOLLOW = 1 };
// a table's lit: look="peek"
enum { TB_PEEK = 1 };
// A tools row lent to a site (`lit`); a button drawn as its icon alone, a fill, look="hero",
// look="menu" (`btn`).
enum { TL_LEND = 1, BT_ALONE = 1, BT_GROW = 2, BT_HERO = 4, BT_MENU = 8 };
// a rows list's lit: check=True; dir="col", its cells down the stack; pick=True (`uit_picks`)
enum { RS_CHECK = 1, RS_COL = 2, RS_PICK = 4 };
enum { RW_MID = 1, RW_GROW = 2, RW_WRAP = 4 };   // a row's lit: centred on the row it is a cell of; a fill of
                                                // its stack; its cells packed from its start, wrapping
enum { CV_GROW = 1, CV_KEYS = 2, CV_NOMARK = 4, CV_READS = 8 };  // a canvas's lit: a fill along a row, its w= a
                                                  // basis; a stop whose keys are its keys='s; such a stop with no
                                                  // ring (mark=False); one that names the states it draws (reads=)
enum { SP_ALIGN = 3, SP_RULE = 16 };
enum { GR_ALIGN = 3, GR_LARGE = 4 };     // a group's nbtn: its align= index; size="large" (its pad= in btn)
enum { TE_RING = 1 };       // a text editor's lit: look="ring"   // a split's lit: its align= index; rule=True
enum { LT_WORD = 1, LT_CHAR = 2, LT_WRAP = 3, LT_FACE_SHIFT = 2, LT_ALIGN_SHIFT = 5, LT_LINES = 256,
       LT_FIT = 512,       // size="fit": its face only where its text fits the page's width
       LT_DISPLAY = 2048,   // face="display": MOY_UI_FONT_DISPLAY
       LT_CAPS = 4096,      // caps=True: in capitals where the theme's `caps`
       LT_CHIP = 8192,      // look="chip": ringed in its ink
       LT_TEXT = 1024 };   // size="text": in a placed row, as wide as its text

typedef struct {
    uint8_t kind, lit;          // a label's tone, a button's kind; a seg's cycle look, a slider's
                                // steps, a field's commit, secret, off="hide", edit= and keys= (NL_*)
    uint16_t parent, kid, last, next;
    uint16_t key;               // pool
    int16_t act;
    int16_t shown, focus;       // conds
    int16_t t_main, t_value, t_icon, t_aux;     // templates (t_main a rows' group=): t_value a seg's row words and a
                                // slider's lo; t_aux a rows' empty=, a toggle's or a field's
                                // hint= and a slider's hi
    int16_t slot;               // a two-way control's state, a rows' model
    int16_t cur;                // a rows' cur= slot; a seg's label table; a toggle's row field (NL_FIELD,
                                // `slot` then its list's model); a hints row's drop= cond; a
                                // field's selected= cond
    int16_t current;            // a rows' current= slot: the row whose key it holds is current
    int16_t changed;            // a rows' or a field's changed= action
    int16_t on;                 // a two-way control's on= action
    uint16_t props;
    uint16_t btn, nbtn;         // a dialog's buttons in e->btns; a field's max= in btn; a label's
                                // lines= in btn and its text options in nbtn (LT_*); a button's
                                // alone= in btn (BT_ALONE) and span= in nbtn; a grid's pad and
                                // gap (GAP_*) in btn and nbtn, its cols and rows in lit's nibbles
    int16_t mark;               // a button's marked= cond: drawn current while it holds; a
                                // field's, a toggle's or a slider's when= cond: greyed (NL_HIDE:
                                // not shown) while it fails; a link's or a card's acts= cond;
                                // a hints row's tail= cond
} uit_node_t;

// The panes (`ui.panes`, `ui.pane`): a split's children are the layout rule's cells along its
// axis, each held at its size or the one fill. Their props in the node's words:
//   both: `lit` PN_*; `current` the size= state (opt int); `changed` a start= state, else
//         start= in `btn` (desk units, PN_START)
//   panes: `nbtn` its gap (desk units); `slot` the focused= state, `cur` the grown= state
//   pane: `slot` its tabs= enum, `cur` its labels= table; its min= triples in e->btns from
//         `mark`, `nbtn` of them (the value's pool offset, PN_MIN_ANY "_" or PN_MIN_ONE a plain
//         pair; then w, h in desk units)
enum { PN_GROW = 1, PN_HEADLESS = 2, PN_COL = 4, PN_START = 8, PN_STILL = 16 };
enum { PN_MIN_ANY = -1, PN_MIN_ONE = -2 };
#define PN_KIDS 8               // a split's children at most
#define PN_DEPTH 4              // panes in panes at most
#define PN_MAX 16               // the panes, dividers and hosted bodies a pass records at most
#define PN_SPLITS 8
typedef struct {
    int16_t node, r[4];
    uint8_t depth, path[PN_DEPTH];
} uit_pa_t;

#define UIT_MCELLS 32           // the model row cells a pass records at most
// The heights cells with an align= were drawn at last, kept past their page: a page come back to, or
// drawn for its picture before it shows, lies where it will from its first frame.
#define UIT_LIES 24
typedef struct {
    struct {
        uint32_t cell;          // its region's name on its page, at its cell's size
        int32_t rows;
    } of[UIT_LIES];
    uint8_t next;               // the one the next new cell takes
} uit_lies_t;

#define CUTS(e) ((size_t)(e)->crects + UIT_MCELLS)
typedef struct {
    int16_t node, model, row, r[4];
} uit_mc_t;                     // a row from a model: one row's cell                     // a pane arranged, a body placed, a pane drawn
typedef struct {
    int16_t r[4];
    uint8_t depth, path[PN_DEPTH], i, axis;
} uit_pd_t;                     // a divider arranged
typedef struct {
    int16_t node, r[4], gap;
    uint8_t nk, axis, depth, path[PN_DEPTH];
    int16_t kids[PN_KIDS];
    int32_t sizes[PN_KIDS], mins[PN_KIDS], held[PN_KIDS];      // held -1: it grows
} uit_ps_t;                     // a split as its pass laid it out
// What the panes of a page answer a host (made at the first pass over a page that has them).
typedef struct {
    uit_pa_t panes[PN_MAX];     // the last placement's arrangement, even under a pane alone
    uit_pd_t divs[PN_MAX];
    uit_pa_t order[PN_MAX];     // the panes this pass drew
    uit_ps_t splits[PN_SPLITS]; // this pass's splits
    uint8_t npanes, ndivs, norder, nsplits;
    uint8_t depth, ghost, arranging;
    uint8_t path[PN_DEPTH];
    int16_t root, alone;        // the outermost panes this pass; the pane the placement stood alone
    int16_t alone_r[4];         // ...and the rect it stood alone over (the outermost panes')
    int16_t least[2];           // the outermost panes' least size, gutters in
    uint32_t tap_key, tap_at;   // the last tap on a divider (its split's id hashed, its index) and when
    int32_t writes;             // held sizes written or put back since the host last asked
    int32_t held[UIT_SP_N];     // the divider this pass's splits hold (UIT_SP_*)
    uint32_t clock;             // the host's clock, ms (a double tap)
    uint8_t mouse, owe;         // the pointer hovers; a let-go wrote held sizes this pass
} uit_arr_t;

// The item grids' keep (moy_uitree_items.c): by its model's name, the cell a
// grid's keys are on and where the last frame drew it (`node` -1: it did not);
// and the item lifted (the grid's index, -1 none, and its cell), by a finger
// at (px, py) while `drag`. An items node's `slot` is its model, `cur` and
// `mark` the model's tile and count fields, `btn` and `nbtn` its cols and rows.
#define UIT_GRIDS 6
typedef struct {
    uint32_t key;
    int16_t cur, node, x, y;
} uit_grid_t;
typedef struct {
    uit_grid_t g[UIT_GRIDS];
    uint8_t n, drag;
    int8_t lift;
    int16_t cell, px, py;
} uit_items_t;

// A label table: its name, keys and words NUL-separated in the pool.
typedef struct {
    uint16_t name, keys, words, n;
} uit_labels_t;

// A field's text as it is typed: its node's key; a commit field's draft
// while `has`.
typedef struct {
    char *key;
    char *buf;
    uint16_t cap, n;
    uint8_t has;
} uit_draft_t;

// A part's rect a front end placed this frame, by its name.
#define UIT_ANCS 4
typedef struct {
    char name[UIT_ID_MAX + 1];
    int16_t r[4];
} uit_anc_t;

// A focus id this frame drew, and what it names.
typedef struct {
    char id[UIT_ID_MAX + 1];
    int16_t node, row, act;
    uint8_t kind;
    uint8_t dup;                // another node drew under this id too (ui.focus on it: N08)
    uint16_t gen;               // the build it was drawn under
} uit_id_t;

typedef struct {
    uint8_t kind;
    int16_t a, b, c;
    uint32_t text;              // into evtext
} uit_ev_t;

typedef struct {
    int16_t node, prop;
    char *rowkey, *val;
} uit_drew_t;

typedef struct {
    char *key;                  // a list's key
    char *keys;                 // its rows' keys, NUL-separated
    uint32_t n;                 // bytes of keys
    int has;
    uint16_t ver;               // its model's (`slot`) version as the keys were taken
    int16_t slot;
} uit_order_t;

// A rows list laid out in view only (`draw_vrows`): each row's height as it last drew (-1 never),
// the unit a row never drawn counts as, kept by the list's key while its row count, the page's
// width and the font scale hold.
typedef struct {
    uint32_t key;               // the list's key, hashed
    int32_t n;                  // its rows when the heights were made
    int16_t w, unit;
    uint8_t fs;
    int32_t focus;              // the focused row it drew last frame, -1 none
    int16_t *h;
    int cap;
} uit_vrows_t;

// Where a split or a grid that lays the page out put the cell of node `k` this frame.
typedef struct {
    int16_t k, r[4];
} uit_laid_t;
#define UIT_LAID 64

// The widths (`w`) the widest link rows under nodes `k` need, on `row` of `model` (`wide_w`).
#define UIT_WIDES 8
typedef struct {
    int n;
    struct {
        int16_t k, model, value;
        int32_t row, w;
    } at[UIT_WIDES];
} uit_wide_t;

// A page set aside (uit_aside): its tree and all it was compiled into, a copy of the declarations
// before it, and what its build and its drawing left.
typedef struct {
    uit_buf_t pool;             // (p NULL: none there)
    uit_tmpl_t *tmpls;
    uit_op_t *ops;
    uit_cond_t *conds;
    uit_term_t *terms;
    uit_node_t *nodes;
    uit_prop_t *props;
    int16_t *btns;
    int ntmpls, ctmpls, nops, cops, nconds, cconds, nterms, cterms, nnodes, cnodes, nprops, cprops, nbtns, cbtns;
    uint8_t *in_gen;            // each state's
    uint16_t page_id;
    uint8_t gen_safe, gen_vals, placed, has_panes;
    uint32_t stood;
} uit_aside_t;

// What a frame that draws less than its page needs of the one drawn last (`uit_moved_box`).
typedef struct uit_less {
    uint16_t *vers;             // each state's version as it began
    int16_t cvers, nlaid;
    uit_laid_t laid[UIT_LAID];  // the cells it laid out, and their sum
    uint32_t laid_sum;
    uint32_t gen;               // the build and the edits it drew
    uint32_t band_sum;          // the hints it had to name, and the stop pressed, whose own they are
    uint32_t band_press;
    int16_t part[4];            // the box it drew: x0, y0, x1, y1
    uint8_t next;               // the next frame draws: PART_WHOLE all, PART_AGAIN `part` once more
} uit_less_t;

struct uit {
    uit_aside_t *aside;         // the pages set aside: UIT_ASIDES, made at the first
    char *err;                  // the last failure's words: UIT_ERR bytes, made at the first
    char code[4];               // the contract's code of a UIT_E_CHECK error
    int16_t ccur;               // while a prop compiles: its list's current= slot, or -1
    uint8_t lasting;            // uit_new's: the store's blocks are MOY_LIFE_BOARD's
    uint8_t decl_done;
    struct uit_page *page;      // a game's page on a run (moy_uitree_run.c), made at its first
    uit_items_t *items;         // the item grids, made at the first frame that draws one
    uit_buf_t pool;
    uit_slot_t *slots;
    int nslots, cslots;
    uit_act_t *acts;
    int nacts, cacts;
    uit_tmpl_t *tmpls;
    int ntmpls, ctmpls;
    uit_op_t *ops;
    int nops, cops;
    uit_cond_t *conds;
    int nconds, cconds;
    uit_term_t *terms;
    int nterms, cterms;
    uit_node_t *nodes;
    int nnodes, cnodes;
    uit_prop_t *props;
    int nprops, cprops;
    int16_t *btns;
    int nbtns, cbtns;
    uit_labels_t *labels;
    int nlabels, clabels;
    // where the declarations end (`decl_done`): a build is truncated back to these
    uint32_t m_pool;
    uint16_t *intern;           // while declaring and building: the pool's texts by hash (uit_pool_put)
    int ninterned;
    int m_tmpls, m_ops, m_conds, m_terms;
    // the build
    uint16_t page_id;
    uint16_t gen;               // builds so far
    int fresh;
    char *want;                 // a node to focus next frame
    // a frame
    int flags, fs, input;
    int taps;                   // how the frame's activation came (moy_ui_api_taps)
    int seek_row;               // a seek bar's row (moy_ui_api_seek_row)
    int tap;                    // the board's tap floor stands (moy_ui.h's MOY_UI_TAP)
    int16_t cx, cy, cw, ch;
    int16_t pw;                 // the page's width, as its page call placed it
    int16_t nderives;           // the derives (`uit_derive`), in what was padding
    uit_buf_t scratch;
    uit_id_t *ids, *prev;
    int nids, nprev, cids, cprev;
    uit_id_t focused;
    int16_t err_node;           // the node uit_build_end's refusal names, -1 none (`uit_error_node`)
    int has_focused;
    uint8_t editing;            // the focused stop is a field whose edit is open (moy_ui_api_typing)
    char focus_key[UIT_ID_MAX + 1];
    char lost[UIT_ID_MAX + 1];      // the focus key a frame drew no stop for and owed the next for
    uint8_t passing;            // the last frame's stop lost focus to one it drew none of (`lost`)
    uint8_t dmoved;             // a value a derive may read moved since the derives were settled
    uint8_t settling;           // ...in padding, as nderives
    uit_buf_t band_last;        // the hints a placed page's band named the last frame
    // events and trace
    uit_ev_t *evs;
    int nevs, cevs, evat;
    uit_buf_t evtext;
    uit_buf_t trace;
    // the fit report (`uit_fits`): armed, the node a text draws for, the last frame's records
    uint8_t fits_on;
    uint8_t deep;               // a node was not drawn under `stack_floor` this frame
    int16_t fit_k, fit_model, fit_row;
    uit_buf_t fits;
    uint32_t trace_at;
    uit_drew_t *drew;
    int ndrew, cdrew;
    uit_order_t *orders;
    int norders, corders;
    uit_draft_t *drafts;
    int ndrafts, cdrafts;
    uint32_t edits;             // drafts' edits: the page's gen moves with them
    uint8_t gen_safe;           // the page may carry a gen: not too many states
    uint8_t canvas_now, canvas_last;    // a canvas drew in this frame, in the last (`gen_ok`)
    uint8_t gen_vals;           // the engine values its text names, which its gens count (GV_*)
    // a node that would draw under it (NULL: unchecked, the host's) is not drawn, and `deep`
    // is set, which the binding raises (`uit_stack_floor`)
    const char *stack_floor;
    int crects;                 // how many `rects` holds
    uint32_t gv;                // what they are this frame, hashed (the focus at the frame's begin, the input)
    // a text view's lines: where each line of text slot `tvl_slot` starts, as its version `tvl_ver` held
    uint32_t *tvl;
    int tvl_n, tvl_cap;
    int16_t tvl_slot;
    uint16_t tvl_ver;
    const char *tvl_s;
    uit_draw_fn draw_fn;        // a canvas's draw, the front end's
    void *draw_ud;
    int32_t draw_clip[4];       // a table part's clip while its canvas draws (`uit_draw_clip`)
    uint8_t draw_clip_on;
    uint8_t menu_keys;          // the last menu drawn showed its items' letters (`draw_menu`)
    uint8_t on_plate;           // what draws now lies on a plate no region's ground is (`gen_ok`)
    int16_t rule_lo, rule_hi;   // how far a rule across the split drawn now runs past it (`draw_split`)
    uit_pic_fn pic_fn;          // a card's or a picture's image, the front end's
    void *pic_ud;
    struct uit_pics *pics;      // the picture body's pictures (moy_uitree_pics.c), made at the first asked
    uit_pic_src_fn pics_src;    // ...the front's source of them, where it took the body (uit_pics_on)
    void *pics_ud;
    uint32_t pics_budget, pics_lender;
    const moy_ui_sink_t *sink;  // the frame's sink, while a frame draws
    // The page's carousel as the last frame drew it (uit_carousel's words), its node + 1 (0: none
    // drawn since the page was built).
    int32_t *car;               // UIT_CAROUSEL_WORDS, made at the first carousel drawn
    int16_t car_node;
    int16_t te_node;            // the text editor the frame drawn last drew (its last), else not one
    int32_t *cel;               // the page's shelf or icons as the last frame drew them: UIT_CELLS_WORDS,
                                // made at the first drawn
    int16_t cel_node;
    int16_t te_now;             // ...and the frame drawing now, -1 none yet (both in padding)
    int32_t rect[4];            // the page's room for its placed rows (`self.rect`)
    int32_t band_h;             // a flowing page's hints band, docked at its foot: its pictures end over it
    int16_t band[4];            // the hints band the toolkit drew last frame (`uit_band`), h 0 none
    uint8_t tv_stop, tv_stop_now;   // a text view that runs on drew last frame / this frame (the band's PgUp PgDn)
    int16_t page_tabs, page_tabs_now;   // the tabs node the band names (hint=) drawn last frame / this frame, else -1
    uint16_t page_tabs_gen;
    uint8_t in_pop;             // drawing a popover's body: a split there lays out as its cells (`_pop_split`)
    uint8_t in_scroll;          // depth inside ui.scroll: prose text_views flow inline, canvases/editors
                                // clip to c->page (in the padding before pop_hints)
    const uint8_t *pop_hints;   // a bare page's band, drawn in its shown popover's body (`draw_popover`)...
    size_t pop_hints_n;         // ...its bytes, 0 none
    uint8_t dlg_btn : 4;        // the dialog's button in focus as last drawn, 1 the first; 0 none
    uint8_t in_foot : 4;        // drawing a stacked foot: its fields bare, on the hints' lead (`draw_foot`)
    uint8_t in_flow;            // drawing a child of a flow row into its cell (`draw_flow_row`)
    int16_t foot;               // the page's shown foot this frame, or -1
    int32_t page_gen;           // the gen the last frame's page carried, or -1 (none)
    int32_t foot_r[4];          // its rect
    uit_buf_t cells;            // a table's columns and cells, made again where its key moved
    uint32_t cells_key;         // what they were made from: the build, the model's and the cols' states' versions
    int16_t cells_node;         // the table they are, + 1 (0 none)
    uint8_t app;                // an app's store (a game's 2): the shell's own names are refused (`uit_set_app`)
    uint8_t has_panes;          // `arr` answers a page's panes (in the padding after cells_node)
    uit_vrows_t *vr;            // the rows lists laid out in view only
    int nvr, cvr;
    // the placed layout: each node's rect as the last pass placed it (w -1: not placed)
    uint8_t placed, placing;
    int16_t ground[4];
    char band_extra[48];        // the items its host adds to the band before Back, NUL-separated
    uint8_t nband_extra;
    uint8_t nmcells;            // the rows in `mcells` (this and the bytes below fill what was padding)
    uint8_t err_fix;            // the last refusal's fix follows its words in `err` (a run rule's)
    uint8_t running;            // what the front runs now (UIT_RUN_*, `uit_run`): the run rules' ask
    uint8_t want_chk;           // an app's ui.focus no node had as it asked: the next frame judges it
    uint8_t want_miss;          // ...and found nothing shown to focus (N08, `uit_focus_missed`)
    uint8_t want_tried;         // a frame looked for `want` and drew no such stop: it owes none for it, and one
                                // that is drawn for another reason looks again
    uint8_t in_cell;            // drawing a split's column: a button takes its natural width
    int16_t (*rects)[4];
    int16_t (*cuts)[4];         // what the view shows of each canvas's rect, then of each of `mcells`, w -1
                                // the whole: CUTS of them, made as one is drawn in a view
    uit_lies_t *lies;           // how high the cells with an align= were drawn, whichever page shows (`lies_of`)
    uit_mc_t *mcells;           // a pass's model row cells (`put_cell`): UIT_MCELLS, made at the first
    uit_arr_t *arr;             // the panes' answers (a page with panes or a hosted body)
    int16_t du;                 // the desk unit the host hands (`uit_panes_set`), a run's frame its own
    int16_t unit;               // a placed row's unit the host hands (0: 1 on a desk, else fs)
    int16_t sc;                 // the scale a 1x spacing is multiplied by (`uit_set_scale`; 0: 2 on a desk, else fs)
    int16_t pane_cur;           // the pane the keys reach, -1 none
    int16_t late[8];            // the popovers and dialogs a stack draws last, over it
    int16_t run_node;           // the canvas whose draw runs, -1 none
    int16_t nlate, nanc;
    // a part's rect a front end placed this frame, that a popover hangs from ("code.caret")
    uit_anc_t *anc;             // UIT_ANCS (`nanc` of them), made at the first
    // the frame drawn last, for uit_still: the versions it read and its focus
    uint32_t still_ver;
    uint32_t stood;             // the page as a frame that owed no other laid it out, and what it showed (`stood_sum`); 0 none
    uit_id_t still_focus;
    int32_t clip_was[4];                // the canvas's clip while a frame draws a part of its page alone (uit_frame)
    int16_t spot[4];            // the pictures alone moved since (moy_uitree_pics.c): x0, y0, x1, y1
    uint8_t spotted : 1;
    uint8_t sure : 1;           // the first frame of a page set aside until then drew it as it stood
    uint8_t as_was : 1;         // this frame moves the last one's page, which shows what it did (`uit_frame`)
    uint8_t still_ok, still_had, still_marks;   // (still_marks: whether focus drew its mark, moy_ui_marks_shown)
    uit_wide_t *wide;           // the widths measured from the last frame on that was not `as_was`; made at a page's first that was
    struct uit_less *less;      // what a frame that draws less than its page needs: a kept canvas's (moy_ui_api_host_kept)
};

enum { PART_WHOLE, PART_NONE, PART_AGAIN };

// The engine values a page's gens count: @focus, @input or @touch.
enum { GV_FOCUS = 1, GV_INPUT = 2 };

// A list: rows and a table keep a model, a cur= and a removal order.
#define UIT_IS_LIST(kind) ((kind) == UIT_ROWS || (kind) == UIT_TABLE || (kind) == UIT_CARDS)
// The two-way controls that take when= and off=: greyed (or hidden) while the condition fails.
#define UIT_IS_TWO_WAY_OFF(kind) ((kind) == UIT_FIELD || (kind) == UIT_TOGGLE || (kind) == UIT_SLIDER)
// The pages that lie beside another, each as it was drawn last (beside_note): the states it reads, and
// the sum of their versions and its pictures'. Held with the pictures, made at the first such page
// (uit_besides: NULL where there is none yet, or no memory).
#define UIT_BESIDES 4
typedef struct {
    uint32_t page, sum;
    uint8_t reads[UIT_GEN_BYTES];
} uit_beside_t;
typedef struct {
    uint32_t shown;                             // the page the last frame but a peek showed
    uit_beside_t at[UIT_BESIDES];
} uit_besides_t;
uit_besides_t *uit_besides(uit_t *e, int make);
void uit_pics_note(uit_t *e, int k);            // the pictures the frame drew are page k's
uint32_t uit_pics_sum(const uit_t *e, int k);   // their versions
// A region's gen (a cards list's, a scroll region's, a split group's) (`_cell_gens`): the builds and edits, and the versions of what its
// rows read; -1 past UIT_GEN_SLOTS.
int32_t uit_cell_gen(uit_t *e, int k);
int uit_plated(const uit_t *e, int g);
// The cells that hold every node reading a state moved since the frame drawn last began, joined
// into `r` (x0, y0, x1, y1): 1, 0 where none moved, -1 where one is read outside every cell.
int uit_moved_box(uit_t *e, int32_t r[4]);
// What template `t` reads, as a key: the versions of the states it reads summed; `*engine` set
// where it reads an engine value (@focus, @input, a system bool, current=), which no key holds.
uint32_t uit_tmpl_key(const uit_t *e, int t, int *engine);
// The case of switch node `k` its state's value names, else its "_", else -1.
int uit_case_of(uit_t *e, int k);
// The node whose kids row `row` of list `k` draws: `k`, or with by= the case the row's value names (-1 none).
int uit_row_body(uit_t *e, int k, int row);
// The template of node `k`'s prop `name` (one the draw finds by name), else -1.
int uit_tmpl_prop(const uit_t *e, int k, const char *name);

// Each kind's name, as the trace and the dump spell it.
extern const char *const uit_kind_names[UIT_KINDS];

int uit_grow(void **p, int *cap, int need, size_t size);
#define UIT_GROW(e, arr, n, cap) uit_grow((void **)&(e)->arr, &(e)->cap, (e)->n + 1, sizeof(*(e)->arr))
int uit_fail(uit_t *e, int code, const char *fmt, ...);
// A mistake the contract names: UIT_E_CHECK, its code kept for uit_error_code.
int uit_check_fail(uit_t *e, const char *code, const char *fmt, ...);
const char *uit_str(const uit_t *e, uint16_t off);
// `n` bytes of `s` in the pool, NUL after: the offset of the same bytes where the declarations or
// the build put them already, else of a new copy; -1 no memory or no 16-bit offset left.
int uit_pool_put(uit_t *e, const char *s, size_t n);

// moy_uitree_lang.c
int uit_tmpl_compile(uit_t *e, const char *src, int model);   // a template's index
int uit_cond_compile(uit_t *e, const char *src, int model);   // a condition's index
// Rendered at the scratch's end: its offset; the text's length into *n.
uint32_t uit_tmpl_render(uit_t *e, int t, int model, int row, uint32_t *n);
int uit_cond_eval(uit_t *e, int c, int model, int row);
// A derive's condition: an inline condition's terms, `!`, and brackets, each
// bracket level joined by one of && and || (the brackets are conditions of
// their own, read by an RK_COND term).
int uit_cond_full(uit_t *e, const char *src, int model);
int uit_slot_find(const uit_t *e, const char *name, size_t n);
const char *uit_cell(const uit_t *e, int model, int row, int f);
int uit_cell_put(uit_t *e, int slot, int row, int f, const char *v);   // a row's cell written, its text grown or shrunk
int uit_field_find(const uit_t *e, int model, const char *name, size_t n);
int uit_row_find(const uit_t *e, int model, const char *key, size_t n);
const char *uit_type_name(int type);

// moy_uitree.c
void uit_trace(uit_t *e, const char *kind, const char *name, const char *fmt, ...);
// The picture body's (moy_uitree_pics.c): its blocks let go; a frame begins (nothing seen or owed).
void uit_pics_free(uit_t *e);
void uit_pics_frame(uit_t *e);
int uit_pics_late(const uit_t *e);              // whether a drawing that shows has moved on since it was drawn
// The drawings that show, each at the pictures' time. Where the canvas holds the page as it was drawn
// last (`as_was`), what nothing lies over is copied there, into `u` its box (x0, y0, x1, y1): 1 where
// any was. The rest is the page's to draw (`spot`).
int uit_pics_drift(uit_t *e, int as_was, int32_t u[4]);
// `r` (x, y, w, h) of the page copied out of the drawing that lies bare there: 1, or 0, the page to draw it.
int uit_pics_lay(uit_t *e, const int32_t r[4]);
// The page drew `r`: which of a living drawing's places there lie bare.
void uit_pics_learn(uit_t *e, const int32_t r[4]);
// The frame drew: a picture it drew no place of shows at none (`whole`: it drew the page whole, or
// moved some of it), or where the frame before had it. `in`: the region whose pixels it moved,
// NULL none: a picture it drew a piece of there shows in all of it.
void uit_pics_framed(uit_t *e, int whole, const moy_ui_box_t *in);
int uit_event(uit_t *e, int kind, int a, int b, int c, const char *text, size_t n);
void uit_repr_of(uit_buf_t *b, const char *s, size_t n, int unseen);
void uit_slot_repr(uit_t *e, uit_buf_t *b, int slot);
int uit_set_text_q(uit_t *e, int slot, const char *s, size_t n);   // no version moved
// Each document a state holds whose gen moved since its row was written: the row written again
// (the fields templates read). Every read of the store's values a frame or a front makes runs it.
void uit_docs_sync(uit_t *e);
// The engine is going: the run's hooks that name it let go (moy_ui_run_forget).
void uit_run_forget(uit_t *e);      // ...and its page's layers given back
// Whether slot `s` is a document's state: a row_of over its "#doc" model.
int uit_doc_slot(const uit_t *e, int s);
void uit_after_removal(uit_t *e, int node);
// Rows from `from` on appended to node `node`'s model (its version moved once): the order its removal
// rule compares with grown by their keys alone, nothing gone (cur stays); else the whole rule.
void uit_after_append(uit_t *e, int node, int from);
const char *uit_label_word(const uit_t *e, int table, const char *key, size_t n);

// moy_uitree_walk.c
// The item grids (moy_uitree_items.c): a frame begins; grid node `k` drew at
// (x, y), its keep; cell `i` of node `k`: its tile (-1 empty) and count.
void uit_items_frame(uit_t *e);
const uit_grid_t *uit_items_at(uit_t *e, int k, int x, int y);
int uit_items_cell(uit_t *e, int k, int i, int *count);
int uit_act_can(uit_t *e, int a, int model, int row);
int uit_shown(uit_t *e, int node, int model, int row);
void uit_cur_moved(uit_t *e, int node, const char *v, size_t n, const char *why, int user);
int uit_model_of(uit_t *e, int node);
// The rows node `node` is in (itself included), or -1.
int uit_list_of(const uit_t *e, int node);
// Whether row `row` of `model` is the current one of rows node `list` (its current=).
int uit_row_current(const uit_t *e, int list, int model, int row);
int uit_row_slot_current(const uit_t *e, int slot, int model, int row);

#endif
