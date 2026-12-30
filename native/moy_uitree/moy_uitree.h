// The UI engine: a page an app's build function describes, held in a node
// store, drawn each frame by walking it through the toolkit's verbs
// (native/moy_ui/moy_ui_api.h) with no script run to draw. The build's calls
// fill the store (every text copied, every handle an index); state lives in
// typed, versioned slots the walk reads; templates and conditions are
// compiled at the call that names them and evaluated here. Handlers are the
// app's: the walk queues what the user did as events its front end drains
// after the frame (`uit_next`).
//
// One function table for every tier: the host binds it by ctypes
// (runtime/host/moy_uitree_binding.py), MicroPython, Lua and a compiled app
// through their faces. Its specification is the reference layer
// (runtime/uitree/uitree_app.py): same verbs, same arguments, same trace.
#ifndef MOY_UITREE_H
#define MOY_UITREE_H

#include <stddef.h>
#include <stdint.h>

#include "moy_ui.h"
#include "moy_ui_api.h"
#include "moy_uitree_check.h"

// Answers below 0.
enum {
    UIT_E_NAME = -1,        // no state, action, field or kind of that name
    UIT_E_LANG = -2,        // a template or condition this engine does not compile
    UIT_E_KIND = -3,        // a kind or prop this engine does not draw
    UIT_E_NOMEM = -4,
    UIT_E_ARG = -5,         // a handle out of range, a value of the wrong type
    UIT_E_CHECK = -6,       // a mistake the contract names, its code `uit_error_code`
    UIT_E_BLOB = -7,        // a compiled page this engine does not read (`uit_load`)
};

// State types.
enum { UIT_BOOL = 1, UIT_INT, UIT_NUM, UIT_TEXT, UIT_ENUM, UIT_ROWOF, UIT_MODEL };
// Or'ed into uit_state's type: an optional state (ui.opt), which a site that takes one asks for.
#define UIT_OPTIONAL 0x80

// Node kinds (level 1).
enum {
    UIT_PAGE = 1, UIT_GROUP, UIT_LABEL, UIT_INFO, UIT_LINK, UIT_BUTTON, UIT_TOGGLE,
    UIT_ROWS, UIT_DIALOG, UIT_SEG, UIT_SLIDER, UIT_FIELD, UIT_EMPTY, UIT_PROGRESS, UIT_TEXT_VIEW,
    UIT_SCROLL, UIT_MENU, UIT_ITEM, UIT_SPLIT, UIT_CANVAS, UIT_TABS, UIT_SWITCH, UIT_CASE, UIT_TABLE,
    UIT_COL, UIT_FOOT, UIT_CARDS, UIT_CARD, UIT_PICTURE, UIT_POPOVER,
    // the placed kinds: a page placed by the engine's layout (uit_set_placed) holds them
    UIT_TOOLS, UIT_ROW, UIT_STATUS, UIT_TEXT_EDITOR, UIT_PANES, UIT_PANE, UIT_SLOT,
    UIT_PANEL, UIT_LENT,
    UIT_RULE, UIT_NOTE,     // level 1: a divider, a note (no stop either)
    UIT_GRID,               // the page's room in cols x rows cells, a button a cell (or `span` of them)
    UIT_BUBBLE,             // level 1: a chat's bubble, a stop
    UIT_MONTH,              // level 2: a month's calendar, no stop; its chevrons fire prev= and next=
    UIT_TOAST,              // level 2: a toast over the page's body, above its foot; no stop
    UIT_CELLS,              // level 2: a palette's colours as square cells, a stop bound to an int
    UIT_STEPPER,            // level 2: a value between two chevrons that fire prev= and next=, a stop
    UIT_HINTS,              // level 2: a model's rows as keycap hints, no stop; a press fires on= with its row
    UIT_ITEMS,              // level 3: a model's rows as a game's item cells, a stop (ITEM GRIDS)
    UIT_KINDS
};

// Events (`uit_next`).
enum {
    UIT_EV_NONE = 0,
    UIT_EV_ACTION = 1,      // a = action, b = model slot or -1, c = row index or -1; text: the source,
                            // then 0x02 and the id of the node that fired it where a node did, then
                            // the node's arg= where it has one: 0x03 and a text, or 0x04 and an int
    UIT_EV_WRITE = 2,       // a = the slot the engine wrote
    UIT_EV_CELL = 3,        // a = the model slot, b = the row, c = the field the engine wrote (`uit_get_cell`)
    UIT_EV_DOC = 4,         // a = the document's slot whose text a run's keys moved (uit_run_frame's)
    UIT_EV_CELLS = 5,       // a = an item grid's move= action, b and c = the cells from and to; text: the source,
                            // 0x02 and the grid (its model's name) moved from, 0x02 and the one moved to
};

// Frame flags (`uit_frame`).
enum {
    UIT_F_DESK = 1, UIT_F_ON_BAR = 2, UIT_F_BAND = 4, UIT_F_BARE = 8, UIT_F_TRACE = 16,
    UIT_F_UP = 32, UIT_F_DOWN = 64,
    UIT_F_GEN = 128,        // the host draws shift frames: the page carries its gen where it may
    UIT_F_BACK = 1 << 16,   // the front takes the host's back through the toolkit: the frame
                            // offers its way back there (moy_ui_api_way), `uit_run_backed` answers it
    UIT_F_BAR = 1 << 17,    // the page is a bar: every icon alone in it draws at one size, the zone's
    UIT_F_PEEK = 1 << 19,   // a peek (moy_ui_api_peek): the page beside the shown one, whose pictures stay held
    UIT_F_PLACE = 1 << 20,  // the page is a place of its app's (ui.go), over no other: what a console's bar goes by
    UIT_F_COLUMN = 1 << 18, // the page reads as rows: a wide one stands in a column (moy_ui_api_page_column)
};
// The frame flags' bits 8..15: the pages on the stack (the band's Back).
#define UIT_F_PAGES_SHIFT 8

// Input kinds (@input).
enum { UIT_IN_KEYS = 0, UIT_IN_TDECK, UIT_IN_PAD, UIT_IN_TOUCH };

// Action flags.
enum { UIT_A_HOOK = 1, UIT_A_ROLE_CONFIRM = 2, UIT_A_ROLE_BACK = 4, UIT_A_ROW = 8, UIT_A_SHIFT_ENTER = 16,
       UIT_A_ROLE_MORE = 32,     // the more role: a front end owes it the `m` key (a pad's Y)
       UIT_A_ARROWS_V = 64, UIT_A_ARROWS_H = 128,   // it answers role:up or down / left or right
       UIT_A_APP_BACK = 256,     // the app's back= (Back on its first page, the band's way back)
       UIT_A_ROLE_MENU = 512,    // the menu role: the menu of the focused row (a right click's, a pad's X)
       // the verbs' roles, whose keys the engine binds per input (uit_role_keys)
       UIT_A_ROLE_RENAME = 1024, UIT_A_ROLE_NEW = 2048, UIT_A_ROLE_DUPLICATE = 4096,
       UIT_A_ROLE_DELETE = 8192, UIT_A_ROLE_SEARCH = 16384,
       // a finger's swipe to a side over the page (moy_ui_api_swipes)
       UIT_A_SWIPE_LEFT = 32768, UIT_A_SWIPE_RIGHT = 65536 };
#define UIT_SWIPE_SHIFT 15

typedef struct uit uit_t;

// `lasting`: the store lasts the board's life (a page its host keeps from its
// first open), so its blocks are MOY_LIFE_BOARD's; else MOY_LIFE_KEPT's.
uit_t *uit_new(int lasting);
// The engine whose calls follow: the blocks they make take its lifetime
// (NULL: MOY_LIFE_KEPT, a document's or a compiled run's).
void uit_use(const uit_t *e);
void uit_free(uit_t *e);
// The visit is over: what it made (ids, orders, drafts, the lists' cursor
// syncs, events, the trace, the scratch) is freed, and the declarations, the
// lowered page and each state slot's value are cut to what they hold; the
// focus stays. The page is drawn again with no build once the state that
// moved since is pushed: after a uit_open (a new visit), or as it was (a host
// that drew it again without one).
void uit_close(uit_t *e);
// The last error's text (a refused name, a source and where it stopped).
const char *uit_error(const uit_t *e);
// The contract's code of the last error when it was UIT_E_CHECK ("T02"), else "".
const char *uit_error_code(const uit_t *e);
// The node uit_build_end's refusal names (a front reports it at that node's line), -1 none.
int uit_error_node(const uit_t *e);
// The fix for that code where the engine's own checks raised it (its compiler,
// uit_derive, uit_live, uit_want_focus): one line, the same on every front; "" else.
const char *uit_error_fix(const uit_t *e);

// -- the API's prop check: moy_uitree_check.h ----------------------------------

// -- declarations (once, at open) ------------------------------------------
// A state slot: its index. `values` an enum's values, NUL-separated; `type` a UIT_* type, with
// UIT_OPTIONAL for an optional one.
int uit_state(uit_t *e, const char *name, int type, const char *values, size_t vlen);
// A model's fields (names and types NUL-separated / one byte a field) and its
// key field's index, into slot `slot` (declared UIT_MODEL).
int uit_model(uit_t *e, int slot, const char *names, size_t nlen, const uint8_t *types, int nf,
              int key);
// Model `slot`'s text field `f` holds an enum's values (NUL-separated): its
// templates map and compare it as that enum.
int uit_field_enum(uit_t *e, int slot, int f, const char *values, size_t vlen);
// A row_of slot's model.
int uit_row_of(uit_t *e, int slot, int model_slot);
// A label table (`ui.labels`): its index. `keys` and `words` NUL-separated,
// a word a key, a key the text of the value it names ("_" every other).
int uit_labels(uit_t *e, const char *name, const char *keys, size_t klen, const char *words,
               size_t wlen);
// An action: its index. `when` a condition source or NULL; `off` 0 none, 1
// hide, 2 grey; `letters` the letter keys it answers (lower case, "" none);
// `icon` the icon a menu's item of it draws where it names none ("" none).
int uit_action(uit_t *e, const char *name, const char *label, const char *hint, const char *when,
               int off, int flags, const char *letters, const char *icon);
// Action `a` acts on the current row of row_of slot `slot` (row=): it is off
// while that row_of names no row, and a node outside a list hands it that row.
int uit_action_row(uit_t *e, int a, int slot);
// Action `a` is handed each typed character of `chars` (chars=, takes="char"),
// as it types (`uit_letter`).
int uit_action_chars(uit_t *e, int a, const char *chars);

// A derive (ui.derive): slot `slot`, declared UIT_BOOL for a condition
// (`text` 0) or UIT_TEXT for a template (`text` 1), holds what `src`
// computes over the store's slots; nothing writes it. A derive's condition
// takes brackets and `!`, and both && and || at separate bracket levels. A
// derive may read another declared after it; one that reaches itself through
// the derives it reads is UIT_E_CHECK (G01). Declared after the states and
// labels it reads, before the actions whose when= reads it.
int uit_derive(uit_t *e, int slot, const char *src, int text);
// The derives computed again over the values that moved since they last
// were (the engine settles them before a frame and before it reads one): how
// many changed, each one's slot written (its version moved).
int uit_derive_settle(uit_t *e);
// The slots derive `slot` reads itself (the trace's "from"): their count, at
// most `max` into `out`.
int uit_derive_reads(uit_t *e, int slot, int16_t *out, int max);
// A front's own expression, compiled where it declares, over the slots and no
// row: a template (`cond` 0: an app's title) or an inline condition (`cond`
// 1: a work's due=). Its index, refused as a prop's source is.
int uit_expr(uit_t *e, const char *src, int cond);
// Expression `x` now, its derives settled: a condition's 1 or 0; a template's
// text (its length into *n), good until the next call.
int uit_expr_holds(uit_t *e, int x);
// Action `a`'s when= holds now (1 where it has none).
int uit_action_holds(uit_t *e, int a);
const char *uit_expr_text(uit_t *e, int x, size_t *n);

// -- what runs: the run rules (moy_uitree_check.h's uit_check_run) --------------
// The front enters `what` (UIT_RUN_*: a handler, a build, canvas `node`'s draw; UIT_RUN_NONE
// outside them): it answers what ran before, which the front enters again as it leaves.
int uit_run(uit_t *e, int what, int node);
int uit_running(const uit_t *e);
// A write to slot `slot` now (the app's, before the front stores it): 0, or UIT_E_CHECK (S09 a
// derive, B02 in a build, S06 in a draw or outside a handler), the refusal's fix uit_error_fix's.
int uit_write(uit_t *e, int slot);
// A read of slot `slot` now: 0, or UIT_E_CHECK (B01 in a build, R01 in the draw of a canvas
// whose reads= does not list it).
int uit_read(uit_t *e, int slot);
// Command, question or post `name` (UIT_OP_COMMAND, UIT_OP_ASK, UIT_OP_POST) now: 0, or
// UIT_E_CHECK (B01 a question in a build, B02 a command or a post in one, A10 outside a handler).
int uit_command(uit_t *e, int op, const char *name);

// -- state, written by the front end (a handler's commit) ------------------
int uit_set_int(uit_t *e, int slot, int32_t v);
int uit_set_num(uit_t *e, int slot, double v);
int uit_set_text(uit_t *e, int slot, const char *s, size_t n);
// A host's write outside a handler (`CEngine.offer`): the value written and the
// store moved only where it differs from the slot's; 1 it moved, 0 it held it, or an error.
int uit_offer_int(uit_t *e, int slot, int32_t v);
int uit_offer_text(uit_t *e, int slot, const char *s, size_t n);
// An optional state (ui.opt) absent: it draws as nothing and is false in a
// condition until a value is set again.
int uit_set_absent(uit_t *e, int slot);
// A model's rows: `n` rows of nf cells, each cell's text NUL-terminated in
// order (an int field's text its decimal digits).
int uit_set_model(uit_t *e, int slot, int n, const char *cells, size_t len);
// `n` rows after a model's own, their cells as uit_set_model's: the rows before them kept as
// they are (a host's list that grew, CEngine._push).
int uit_model_append(uit_t *e, int slot, int n, const char *cells, size_t len);
// Row `row` of a model written again, its nf cells as uit_set_model's: the others kept.
int uit_model_row(uit_t *e, int slot, int row, const char *cells, size_t len);
int32_t uit_get_int(const uit_t *e, int slot);
// A text slot's bytes (n out), NULL for another type.
const char *uit_get_text(const uit_t *e, int slot, size_t *n);
// A model's cell's text (row `row`, field `f`), NULL out of range.
const char *uit_get_cell(const uit_t *e, int slot, int row, int f);

// -- the build (each page) -------------------------------------------------
// A fresh tree; `page_id` the toolkit id of the page (its build and level).
void uit_build_begin(uit_t *e, const char *page_id);
// The store is an app's (1), a game's (2) or the shell's (0, a new store's): a game's alone takes what the
// contract marks a game's own (`"owner": "game"`), and an app's and a game's refuse, at the node and
// the prop that names it, every kind, prop and word the contract marks the shell's own (N09).
// Every Lua and compiled store is an app's; a Python store is where its page is a cart's.
void uit_set_app(uit_t *e, int app);
// A node of `kind` keyed `key` under `parent` (-1 for the page): its index.
int uit_node(uit_t *e, int kind, const char *key, int parent);
// A prop, in the order the build gave them. The engine decides from the kind
// and the name whether `src` is a template, a condition, a state's or an
// action's name or a literal; `repr` is how a literal prints in the dump.
int uit_prop(uit_t *e, int node, const char *name, const char *src, const char *repr);
// The node's action (a link, a button; a dialog's buttons one call each).
int uit_node_action(uit_t *e, int node, int action);
int uit_build_end(uit_t *e);
// The app opens (again): no focus, list cursor, row order or event carried
// over; a page the store keeps from the last visit draws as a fresh build.
void uit_open(uit_t *e);
// Focus goes to node `key` (or ROWKEY/KEY) in the next frame (a push's
// return, ui.focus); NULL clears it. UIT_E_CHECK (N08), nothing kept, where
// two nodes the last frame drew are keyed `key`. A key no node has as it is
// asked (a menu's row by its words, a node the next build places) is the
// next frame's to judge: uit_focus_missed answers UIT_E_CHECK (N08) once,
// after that frame, where nothing it drew or built had the key.
int uit_want_focus(uit_t *e, const char *key);
int uit_focus_missed(uit_t *e);
int uit_has_key(uit_t *e, const char *key);         // a node of the page is keyed `key`

// -- the placed layout ----------------------------------------------------------
// The page is placed (1) or flows (0, the default). A placed page's children
// are stacked down its room by the engine's one layout rule, the rule of the
// Editor's pages and the window manager's surfaces alike: a container gives
// each shown child a rect, fixed rows their height and the fills sharing
// the rest, a text editor whole lines.
void uit_set_placed(uit_t *e, int on);
// The box the page's ground covers past its content (w 0: none): the
// toolkit's page opens there and the page lays out in the content.
void uit_set_ground(uit_t *e, int x, int y, int w, int h);
// The items its host adds to the page's band before its way back (a desk
// pane's "F6 Next pane"), NUL-separated, the last NUL in `n`; cut at 48 bytes.
void uit_set_band_extra(uit_t *e, const char *s, size_t n);
// The layout alone, nothing drawn, over `x, y, w, h` (a host's placement
// before its frame): each placed region's rect, as uit_rect reads them.
int uit_place(uit_t *e, int x, int y, int w, int h, int flags, int fs);
// Where node `key` was placed by the last frame or placement: 1 and its rect
// into out, else 0 (not placed: hidden, lent, inside a flow).
int uit_rect(const uit_t *e, const char *key, int32_t out[4]);
// Where a press at (x, y) meets node `key`: 1 and its whole rect into out where the last frame
// showed it there (a node its view scrolled or cut away takes none), else 0.
int uit_hit(const uit_t *e, const char *key, int32_t x, int32_t y, int32_t out[4]);

// Back on a placed page's shown row or group that says what Back does there
// (`close=`, the innermost): its action, its key into buf; -1 where its
// action is off, -2 where none shows.
int uit_back_closer(uit_t *e, char *buf, size_t cap);
// Enter on a placed page's popover row (`uitree_editor.Engine._keys`): the
// focused link's action queued on its row, as A takes it. 1 where a popover's
// link holds focus (its action off too), else 0.
int uit_take_focused(uit_t *e);
// A part's rect the front end placed this frame (a text editor's caret or
// word, "code.caret"), that a popover's anchor= may name; the frame's own
// draws record them (four a frame, the rest let go).
void uit_anchor(uit_t *e, const char *name, int x, int y, int w, int h);
// Node `node`'s condition prop `name` now (a text editor's gutter=, which its
// front end draws by): 1 or 0, -1 where it has none.
int uit_cond_of(uit_t *e, int node, const char *name);

// -- the text editor (`ui.text_editor` over a `ui.doc`) -----------------------------
// A document's state (its row_of over its "#doc" model) holds document `d` (moy_uitree_doc.h),
// the front's, which keeps it alive while it is held; NULL lets it go. The engine writes the
// fields its templates read (DOC_FIELDS) into the row where the document moved, draws a text
// editor's rows from it and takes its keys into it. UIT_E_ARG for a slot that holds none.
struct uit_doc;
int uit_set_doc(uit_t *e, int slot, struct uit_doc *d);
// A frame's keys into the document of the page's text editor (its first; none where Esc
// rested it, UIT_DK_REST, a popover or a dialog shows, a field or a link holds focus or the
// document is read only): `typed` the byte typed (Shift+Tab outdents), `mods` the modifiers
// held (UIT_MOD_*), `arrows` the arrows pressed (UIT_DK_LEFT...) and `ev`
// a key pressed this frame (its code, its modifiers << 16; 0 none): Ctrl+Left and Ctrl+Right
// a word along, Ctrl+Backspace and Ctrl+Delete a word deleted, and Home, End, PgUp and PgDn.
// The arrows and those four are the host's where UIT_DK_HOST_ARROWS (the console's nav). A
// popover with no field of its own, over the text, is left by a typed byte (its back= queued),
// which types as though it was never open. Answers -1 where it took none of them, else
// UIT_DK_TOOK, with UIT_DK_EV where it took `ev` and UIT_DK_EDITED where the text moved, the
// document's slot shifted up by UIT_DK_SLOT_SHIFT.
enum { UIT_DK_LEFT = 1, UIT_DK_RIGHT = 2, UIT_DK_UP = 4, UIT_DK_DOWN = 8 };
enum { UIT_DK_HOST_ARROWS = 1, UIT_DK_REST = 2,
       UIT_DK_EVENT = 4 };      // the edit queued as an event too (UIT_EV_DOC): a run's keys
enum { UIT_DK_TOOK = 1, UIT_DK_EV = 2, UIT_DK_EDITED = 4 };
#define UIT_DK_SLOT_SHIFT 4
int uit_doc_keys(uit_t *e, int typed, int mods, int arrows, int ev, int flags);
// The text editor the keys reach (uit_doc_keys' rule): its node, or -1, its key into buf.
int uit_te_keys(uit_t *e, int flags, char *buf, size_t cap);
// Text editor `key`'s view as a frame drew it last: its rect, the first line shown, its cell's
// width and its line pitch, where its text starts across, the rows shown and the columns cut
// off at its left (UIT_TE_* words). 0 where it never drew.
enum { UIT_TE_X = 0, UIT_TE_Y, UIT_TE_W, UIT_TE_H, UIT_TE_TOP, UIT_TE_CELL, UIT_TE_LH, UIT_TE_X0, UIT_TE_ROWS,
       UIT_TE_LEFT, UIT_TE_N };
int uit_te_view(uit_t *e, const char *key, int32_t out[UIT_TE_N]);
// Whether text editor `key` drew in the frame drawn last.
int uit_te_drawn(const uit_t *e, const char *key);

// -- a row lent to a site ---------------------------------------------------------
// The shown `tools lend=SITE` row's cells before layout, its host's to draw
// (the shell's bar): UIT_LC_INTS ints a cell into `cells` (its kind, node, a
// tab's value index, its UIT_LC_* flags, the action a take runs or -1) and
// four texts a cell into `text`, each NUL-ended (its node's key, a tab's
// value, its label, its icon; "" none). Answers the cells (`max` at most),
// -1 where no row is lent to the site, UIT_E_ARG where `text` is too small.
enum { UIT_LC_TAB = 0, UIT_LC_BUTTON, UIT_LC_TEXT };
enum { UIT_LC_ALONE = 1, UIT_LC_CUR = 2, UIT_LC_ON = 4, UIT_LC_MARKED = 8, UIT_LC_PRIMARY = 16 };
#define UIT_LC_INTS 5
int uit_lent(uit_t *e, const char *site, int32_t *cells, int max, char *text, size_t cap);
// One walk of what shows, a frame's: bit i of the answer set where node
// `units[i]` shows (a unit's case: its actions are live), at most 31 of them;
// UIT_E_CHECK (L03) where two shown rows lend to one site, `*node` the second.
#define UIT_LIVE_LENDERS 8
int uit_live(uit_t *e, const int16_t *units, int n, int *node);
// The lent row's layout in a zone `x0` wide `w` at cell height `h` and scale
// `fs`, the host's widths handed in: UIT_LP_INTS ints a cell, in (its kind,
// UIT_LC_* flags, its width named: a tab's or a button's with its label, 0
// where it has none) and out (x, w, labelled: w -1 past the zone's room).
// The densities, tried in turn: every label; icons with the current tab
// named and the buttons' words where every tab named in its place holds
// them; the same with the buttons as icons; icons alone. `pad` widens the
// current tab's icon each side. Answers the density placed at (2, 1, 0);
// the hairlines' x into `hair` (`*nhair` of them, n at most) and into
// `*need` the narrowest zone that holds every cell as an icon at `h`.
#define UIT_LP_INTS 6
int uit_lent_place(int32_t *cells, int n, int32_t x0, int32_t w, int32_t h, int fs, int32_t pad,
                   int32_t *hair, int *nhair, int32_t *need);

// -- the panes (`ui.panes`, `ui.pane`) ----------------------------------------------
// What a place, a frame or uit_splits lays the panes out by: the desk unit
// `du` (pixels), the pane the keys reach (its key, "" none), whether the
// pointer hovers and the host's clock in ms (a divider's double tap). A
// run's frame (uit_run_frame) sets the unit and the pointer itself: the
// engine's own unit (1 on a desk, else the font scale), and a desk's pointer
// where no finger drives it.
void uit_panes_set(uit_t *e, int du, const char *pane_cur, int mouse, uint32_t clock);
// A placed page's unit, which a row's literal gap=, pad= and a canvas's w= are in (0: the
// engine's own, 1 on a desk and the font scale on a handheld).
void uit_set_unit(uit_t *e, int unit);
// The scale a spacing prop (an int at 1x) is multiplied by: the chrome scale in force.
void uit_set_scale(uit_t *e, int scale);
// The last pass's panes as ints into `out` (`max` at most): UIT_PN_HEAD
// words (the outermost panes' node or -1, the pane the placement stood
// alone or -1, the least size's w and h, then the counts of the three lists
// and of the splits), then the last placement's panes arranged (node, x, y,
// w, h, depth, path[4]), its dividers (x, y, w, h, depth, path[4], index,
// axis) and the panes this pass drew (as the panes),
// then each split of this pass (node, n, axis, gap, x, y, w, h, depth,
// path[4], then node, size, minimum, held a child: -1 it grows). Answers
// the words written.
#define UIT_PN_HEAD 8
int uit_panes(const uit_t *e, int32_t *out, int max);
// The last pass's splits' dividers drawn into a pass the host has open
// (its own context and sink): a press holds one, a drag's let-go writes
// the held sizes beside it (traced under UIT_F_TRACE, queued as writes), a
// double tap puts them back. Into `out`: the split and divider held (-1
// none), where its drag takes it, the side it stopped at, whether it moved,
// the pane it holds at its minimum and that minimum (-1 none), the held
// sizes written and whether the page owes a frame. Answers the events queued.
enum { UIT_SP_SPLIT, UIT_SP_DIV, UIT_SP_AT, UIT_SP_STOP, UIT_SP_LIVE, UIT_SP_FLASH, UIT_SP_MIN, UIT_SP_WRITES,
       UIT_SP_OWE, UIT_SP_N };
int uit_splits(uit_t *e, moy_ui_ctx_t *c, const moy_ui_sink_t *s, int flags, int32_t out[UIT_SP_N]);
// What the last frame's own dividers answered (a page whose frame draws
// them inline): `uit_splits`'s words but for the writes and the owe.
void uit_split_held(const uit_t *e, int32_t out[UIT_SP_N]);
// What a host asks of panes or pane `node` now, as the layout reads it:
// whether it is shown (a pane with no tab on offer, a split with no child
// shown, is not), its least size along axis `arg` (0 across, 1 down; pixels,
// gutters in), its held size (pixels, -1 it grows), whether its tab value
// `arg` (an index of its tabs= enum) is on offer, the desk unit the panes are
// laid out by (pixels: uit_panes_set's, a run's frame its own). UIT_E_ARG for
// another node.
enum { UIT_PQ_SHOWN, UIT_PQ_MIN, UIT_PQ_HELD, UIT_PQ_OFFERS, UIT_PQ_UNIT };
int uit_pane_ask(uit_t *e, int node, int what, int arg);
// Whether optional state `slot` is absent.
int uit_absent(const uit_t *e, int slot);

// -- the frame ----------------------------------------------------------------
// One frame of the page into `content` of a frame the host began: answers
// the events queued (UIT_F_* flags; `input` an UIT_IN_*). Bit 16 set in the
// answer: the hints band names another node's verbs, so the frame owes a
// redraw of the whole page (none for a page drawn with no band while the keys
// are another surface's, MOY_UI_ELSEWHERE: no stop of it holds focus and
// nothing shows its hints).
int uit_frame(uit_t *e, moy_ui_ctx_t *c, const moy_ui_sink_t *s, int x, int y, int w, int h,
              int flags, int fs, int input);
// The lowest address the frame's walk takes the C stack to (NULL, the default: unchecked):
// a node that would draw under it is not drawn, and uit_deep then answers 1 until the next
// frame. The walk recurses a level a container, so a page nested past the stack it has stops
// there, for the host to raise, instead of running the stack past its end.
void uit_stack_floor(uit_t *e, const char *floor);
int uit_deep(const uit_t *e);
// ITEM GRIDS (`ui.items`, a game's page; moy_uitree_items.c): model `bind`'s
// rows as cells of 24 pixels at the frame's scale, `cols` to a row and `rows`
// of them, a cell a row of the model in order: its `tile` on the sheet the
// skin names (moy_ui_skin_set), -1 for an empty cell, and its `count`. A grid
// is one stop. The arrows walk its cells and go on to the next stop past its
// top, its foot and its sides; confirm lifts the item in the cell they are on
// and confirm again drops it in another, of this grid or another on the page;
// a finger presses, drags and lets go. A drop queues UIT_EV_CELLS for the
// move= action of the grid it fell on (or the one it left); the model is the
// front's to write. The front takes a frame's input to these before it draws
// the frame, as it does a canvas's keys=.
#define UIT_ITEM_CELLS 64       // cells a grid holds at most
// The arrows' step (`dx`, `dy`, one cell) or confirm to the grid the keys are
// on: 1 where it took them, `box` (x0, y0, x1, y1) then the pixels a step alone
// changed (empty where more did). 0: the page's.
int uit_items_keys(uit_t *e, int dx, int dy, int confirm, int32_t box[4]);
// The pointer at (x, y), `press` its first frame down and `down` while it is
// held: 1 where a grid took it (a press on an item, then its drag to its end).
int uit_items_point(uit_t *e, int x, int y, int press, int down);
// Back with an item lifted: it goes back, 1. 0: nothing was lifted.
int uit_items_back(uit_t *e);

// A game's page's own props (`world=`, `back=`, `rect=`) into out: whether the
// game runs under it, whether Back leaves it, and the rect a running page
// paints in (x, y, w, h). 0 with no page built.
int uit_page_game(uit_t *e, int32_t out[6]);

// What a match compares of the page (docs/netplay_v1.md): every state's value,
// the focused stop and the item grids' cells and lift, mixed into `h`. The
// front's own (its page stack, its timers) it mixes in first.
uint32_t uit_digest(const uit_t *e, uint32_t h);

// One frame of the page on a run (a Lua or compiled app's, moy_uitree_run.c):
// uit_frame over the RUN face's context and sink into `target` (the run's
// canvas), in the run's content rect, at its font scale and input, the desk
// bit the run's face word's (`flags`' own UIT_F_DESK is ignored), the run's
// role keys owed before it (moy_ui_run_role_keys into uit_role_keys). Answers
// as uit_frame, or below 0 where no run is open.
int uit_run_frame(uit_t *e, void *target, int flags);
// Inside a canvas's draw on a run: `target`'s own clip, which the app's verbs draw under, set to
// what the canvas's view shows of it (`uit_draw_clip`; 1 where one cuts it), and after it reset.
int uit_run_clip(const uit_t *e, void *target);
void uit_run_unclip(void *target);
// -- a game's page on a run --------------------------------------------------
//
// A game's page is painted into a layer of its own, the game's canvas copied
// into it first where the page pauses the game (`uit_run_keep`'s copy, held
// while it does) or its rect of the skin's ground where the game runs on
// (uit_page_game), and the layer copied over the canvas a frame
// (`uit_run_over`): so a tick that draws nothing lays the page out, and
// nothing the game's frame does moves it.

// The page's look: its skin's blocks, key, inks (text, dim, focus; -1 the
// theme's) and ground.
void uit_run_skin(uit_t *e, const int16_t cells[8], int key, const int16_t ink[3], int ground);
// The game's canvas `target` kept as the frame under a pausing page. 0, or UIT_E_NOMEM.
int uit_run_keep(uit_t *e, const void *target);
// One pass of the page into its layer, `sheet` (w by h, a cart's) what its
// skin and its item grids draw from: the presses `btnp` taken by the grid the
// keys are on or by the page, and by whose they are (`from`): this console's
// own with the run's keys and pointer; a match's player's alone, as keys and
// at the same sizes on every console; or nobody's, a look alone. A page
// over a running game takes nothing. Answers as uit_frame, or'ed with
// UIT_RUN_LEFT where the page's B was pressed and the page allows it, and
// UIT_RUN_OWES where the next pass shows what this one's input did.
#define UIT_RUN_LEFT 0x100000
#define UIT_RUN_OWES 0x200000
enum { UIT_RUN_OWN = 0, UIT_RUN_MATCH = 1, UIT_RUN_NOBODY = 2 };
int uit_run_page(uit_t *e, const void *target, const uint8_t *sheet, int w, int h, int32_t btnp, int from);
// The page's layer over the game's canvas.
void uit_run_over(const uit_t *e, void *target);

// Whether the host took the way back the run's frame drawn last offered
// (UIT_F_BACK: a page under the top one, a dialog, a popover, a pane grown,
// the back role): 1 once, then 0. The front steps back before its next frame.
int uit_run_backed(void);
// Where the run's frame lies (moy_ui_run_place): 1 on a desk, its room's size.
int uit_run_place(int32_t size[2]);
// The front's canvas took this tick's keys (its keys= while it holds focus):
// the run's next frame sees none of them (moy_ui_run_keys_taken).
void uit_run_keys_taken(void);
// What the page shows moved since its last frame drew: the run owes a frame.
void uit_run_moved(void);
// The page built in the store and the one in place `k` of UIT_ASIDES exchanged, so that a page beside
// the shown one is built once: 1 where the store has a page now, which draws as a fresh build's, 0 where
// that place had none (the store takes a build), UIT_E_NOMEM with nothing moved where there is no
// room. The declarations, the states and the focus are every page's.
#define UIT_ASIDES 2
int uit_aside(uit_t *e, int k);
// Whether the frame drawn last is what a frame now would draw, so a host may leave its pixels and
// skip uit_frame (moy_ui_api_host_rest): the same build, no state's version, no draft and no
// picture moved, none still to come, the same focus, no event, trace line or wanted focus waiting, the same flags,
// content rect, font scale and input, and nothing the toolkit's context took shows on its page
// (moy_ui_api_calm). Called after the host began the frame (its begin has taken the input). 0
// before a first frame, after an open, a build or a close, and after the frame that showed a
// change: a page lays out by what its frame before measured.
int uit_still(uit_t *e, const moy_ui_ctx_t *c, int x, int y, int w, int h, int flags, int fs, int input);
// THE PAGES' SLIDE (moy_ui_api.h's). A page's `beside` prop is "NAME\nLEFT\nRIGHT": its own name and
// its neighbours', either empty. Whether the page the store holds is on its way to the one beside
// it, `next` the page the front shows now (NULL: the store's own): UIT_SLIDES_ON where it moves, by
// a finger or because `next` is its neighbour, which asks for the slide by the clock, so `next` is
// not touched yet; UIT_SLIDES_IN where it has landed and `next` has a frame's step to be made in,
// its build or its lowering, the frame drawing neither. 0: the front's frame is its page's. The run's
// answers UIT_SLIDES_LEFT or UIT_SLIDES_RIGHT where the frame its draw begins is a peek
// (moy_ui_run_peek) of the page at that side of the shown one.
enum { UIT_SLIDES_ON = 1, UIT_SLIDES_IN, UIT_SLIDES_LEFT, UIT_SLIDES_RIGHT };
int uit_slides(uit_t *e, moy_ui_ctx_t *c, const char *next);
int uit_run_slides(uit_t *e, const char *next);     // the run's
// UIT_SLIDES_IN, and `next` stood ready (uit_aside): the run's frame draws it (moy_ui_api_pan_done).
void uit_run_landed(void);
// Whether the page has a frame to draw though no input comes: what it shows moved since its last
// frame, or that frame owes the next.
int uit_due(uit_t *e);
// A canvas's draw: the walk calls it inside the frame, in the page's order,
// with the canvas's node, the model and row it stands in (a canvas in a
// rows' body: the row it draws; -1 and -1 elsewhere) and the rect it draws
// in; the front end binds what each node draws (a Python function, a Lua
// one, C).
typedef void (*uit_draw_fn)(void *ud, int node, int model, int row, int x, int y, int w, int h);
void uit_on_draw(uit_t *e, uit_draw_fn fn, void *ud);
// Inside a canvas's draw: what shows of its rect (x, y, w, h into out) where the walk draws it
// as a table's part, the view cutting the rows at its edges; 0 and out untouched elsewhere.
int uit_draw_clip(const uit_t *e, int32_t out[4]);
// A card's or a picture's image (`image=`, its template's text `pic`, n bytes; never empty): the
// front end finds, decodes and draws it. With `r` NULL it answers 0 where it does not hold the
// picture, else a positive number that moves with the picture's pixels (the card then draws no icon
// tile, and carries that as its gen); else r is the card's tile, r[0..3], its clip, r[4..7] (the
// scroll's floor), r[8] bit 1 where the card is focused (its tile lifted), and on a carousel's
// tile (bit 2) bit 4 where it is the centre's and bit 8 where the band is at rest; r[9] its
// corners' radius (0 on a grid's card, which cuts its own), r[10..11] the size the front end
// decodes it at (0: the tile's): the front end draws the picture there where it holds it, else
// owes it. uit_pics_moved: a picture it holds came or went, and every gen moves (a frame draws it).
typedef int (*uit_pic_fn)(void *ud, int node, const char *pic, size_t n, const int32_t *r);
void uit_on_pic(uit_t *e, uit_pic_fn fn, void *ud);
void uit_pics_moved(uit_t *e);

// THE PICTURE BODY (moy_uitree_pics.c): an app's pictures on every front, Python's, Lua's and a
// compiled app's alike, the app running no code for them. uit_pics_on makes it the engine's uit_pic_fn. A picture
// is its image value's text, "kind:key": `store:KIND/NAME` (a drawing in the console's store),
// `own:KEY` (one the app put) or `cart:PATH` (a cart's cover, the shell's cover cache's). A card
// asks for it at its tile's size as it draws: the body draws the picture it holds there, else owes
// it; uit_pics_step finds and decodes the first owed (one a frame, before the frame paints, a large
// drawing over as many steps as its work asks) and keeps its pixels under `budget` bytes, the least
// recently drawn out of view let go first (a picture in view is never let go: one the view
// overfills is refused, veiled, until the view moves). A picture that does not decode fails until
// its source moves (uit_pics_changed), traced once. A drawing stands whole in its tile at its own aspect; a cover PNG and a picture the app
// draws fill it. Pixels follow the canvas: RGB565 in its wire order (moy_gfx_base.h), a drawing's
// MOY64 indices resolved through the console palette. An image without the decoders
// (native/moy_png, native/moy_store's moy_img) draws no picture of that kind.
//
// The front finds the picture's source, under the app's permissions (uit_pic_src_fn): with lend 0,
// the idle step asks for picture `pic` at w x h and the front answers BYTES (a cover PNG or a
// .moyimg), IDX (w*h MOY64 indices), RGB (the app's drawing of exactly the size asked, w*h
// RGB565 words in the canvas's order, `clear` where its corner's colour is left out), LENT (pixels
// the front's lender keeps, side x side RGB565: a cart's cover, which the body neither copies nor
// counts), WAIT (in flight: owed again) or NONE (with `why`). The body copies what it keeps before
// the next call. With lend 1 the body draws or asks after a LENT picture: its pixels now, else
// NONE (the lender let them go, and it is owed again).
enum { UIT_PIC_NONE = 0, UIT_PIC_BYTES = 1, UIT_PIC_IDX = 2, UIT_PIC_RGB = 3, UIT_PIC_LENT = 4, UIT_PIC_WAIT = 5 };
typedef struct {
    const void *p;
    size_t n;                   // BYTES: its bytes
    int32_t w, h;               // IDX, RGB, LENT: its size
    uint8_t form;               // UIT_PIC_*
    uint8_t clear;
    char why[62];               // NONE: why there is none
} uit_pic_src_t;
typedef void (*uit_pic_src_fn)(void *ud, const char *pic, size_t n, int w, int h, int lend, uit_pic_src_t *out);
// The body as the engine's pictures, `budget` bytes of pixels: 0 (its blocks are made at the first
// picture a card asks for).
int uit_pics_on(uit_t *e, uit_pic_src_fn src, void *ud, uint32_t budget);
// What the body does for a card's picture, as uit_pic_fn: for a front's own uit_pic_fn that hands
// the body on (a recorder of the tiles).
int uit_pics_card(uit_t *e, int node, const char *pic, size_t n, const int32_t *r);
void uit_pics_budget(uit_t *e, uint32_t budget);
// The lender's gen (the cover cache's): a lent picture it had none of is asked again once it moves.
void uit_pics_lender(uit_t *e, uint32_t gen);
// Whether a picture the last frame showed is owed (the page is not quiet until it shows them).
int uit_pics_owed(const uit_t *e);
// The idle step: the first owed picture found and decoded, or failed. 1 where one landed, else 0.
// Where the page shows nothing else new, its next frame draws the picture's place alone.
int uit_pics_step(uit_t *e);
// `ms` more of the pictures' time, which the moves of a drawing (moy_backdrop.h) are placed by: whether
// one shows, whose next frame draws where they went.
int uit_pics_alive(uit_t *e, uint32_t ms);
// Picture `pic`'s source moved (a put, a drop, a store file written): its failure goes, its gen
// moves, and the pixels it holds show until the step has the new ones. Whether it held any.
int uit_pics_changed(uit_t *e, const char *pic, size_t n);
// What a frame does for picture `pic` at w x h outside one: 1 where the body holds it, else 0 and
// it is owed (a test's, a recorder's).
int uit_pics_ask(uit_t *e, const char *pic, size_t n, int w, int h);
// Whether the body holds `pic` at w x h: out[0..3] its pixels' size, the bytes it counts and its
// first pixel (0 where it is lent).
int uit_pics_held(const uit_t *e, const char *pic, size_t n, int w, int h, int32_t out[4]);
// The sizes the cards ask their pictures at (each node's unfocused tile as it last drew), distinct,
// as w, h pairs into out (cap pairs at most): how many.
int uit_pics_sizes(const uit_t *e, int32_t *out, int cap);
// The counts: out[UIT_PICS_*].
enum { UIT_PICS_DECODED, UIT_PICS_FAILED, UIT_PICS_REFUSED, UIT_PICS_EVICTED, UIT_PICS_USED,
       UIT_PICS_BUDGET, UIT_PICS_HELD, UIT_PICS_N };
void uit_pics_stats(const uit_t *e, int32_t out[UIT_PICS_N]);
// The page's carousel (ui.cards look="carousel") as the last frame drew it: out[0..3] its band,
// [4..13] its geometry (moy_ui_api_carousel_geom's), [14] its scroll, [15] its motion
// (MOY_UI_SCROLL_DRAG, _FLING, _GLIDE), [16] the row nearest the centre, [17] the row it rests
// on, [18] its rows, [19] 1 where it held the focus; 0 where none drew since the page was built.
// uit_carousel_tile: row `row`'s tile there (x, y, w, h), 0 where it lies outside the band;
// uit_carousel_at: the row whose tile holds (x, y), -1 none. uit_carousel_geom: the geometry
// the page's carousel lays out in band `b` at font scale `fs` (on the desk's metrics where
// `desk`), outside a frame; 0 where the page has none.
enum { UIT_CAROUSEL_WORDS = 20 };
int uit_carousel(const uit_t *e, int32_t out[UIT_CAROUSEL_WORDS]);
int uit_carousel_tile(const uit_t *e, int row, int32_t out[4]);
int uit_carousel_at(const uit_t *e, int x, int y);
int uit_carousel_geom(uit_t *e, const int32_t b[4], int fs, int desk, int32_t out[10]);
// The desk home's geometry (moy_ui_api_carousel_desk's words, MOY_UI_DESK_*): the carousel
// look on the desk class laid out in content rect `b` down to its hint strip at font scale
// `fs`, with `keys` (a hint strip: no touch), the details pane keeping room for the rows the
// widest of its button sets wraps to: `nsets` sets, set k `counts[k]` buttons, each its label
// and its kind (normal, primary, tonal or danger), in order in `labels` and `kinds`. -1 for
// more sets or buttons than MOY_UI_DESK_SETS and MOY_UI_DESK_SET_MAX or another kind (`out`
// untouched), else 0. The shelf it draws in its band is the page's cards (uit_cells).
enum { UIT_DESK_WORDS = 26 };
int uit_carousel_desk(const int32_t b[4], int fs, int keys, int nsets, const int32_t *counts,
                      const char *const *labels, const char *const *kinds, int32_t out[UIT_DESK_WORDS]);
// The page's shelf, icons or column (ui.cards look="shelf", "icons" or "column", and the
// carousel look's desk shelf, geometry word MOY_UI_CELLS_LOOK MOY_UI_LOOK_DESK) as the last
// frame drew them:
// out[0..3] their band, [4..19] their geometry (moy_ui_api_cells_geom's, MOY_UI_CELLS_*), [20]
// their scroll, [21] their motion (MOY_UI_SCROLL_DRAG, _FLING), [22] the card the keys are on,
// [23] their cards, [24] 1 where they held the focus; 0 where none drew since the page was
// built. uit_cells_tile: card `i`'s box there (x, y, w, h), 0 where it lies outside the band;
// uit_cells_at: the card whose box or title holds (x, y), -1 none. uit_cells_geom: the
// geometry the page's shelf, icons or column lay out in band `b` at font scale `fs` (on the
// desk's metrics where `desk`), outside a frame; 0 where the page has none.
enum { UIT_CELLS_WORDS = 25 };
int uit_cells(const uit_t *e, int32_t out[UIT_CELLS_WORDS]);
int uit_cells_tile(const uit_t *e, int i, int32_t out[4]);
int uit_cells_at(const uit_t *e, int x, int y);
int uit_cells_geom(uit_t *e, const int32_t b[4], int fs, int desk, int32_t out[16]);
// The next event: its kind; its words into ev[0..2], its text (the source)
// into buf.
int uit_next(uit_t *e, int32_t ev[3], char *buf, size_t cap);
// The next trace line, "KIND\x01NAME\x01TEXT", into buf: its length, -1 none.
int uit_trace_next(uit_t *e, char *buf, size_t cap);

// -- asked between frames --------------------------------------------------
// Whether action `a` is on now, for row `row` of its model (-1 none).
int uit_can(uit_t *e, int a, int row);
// The action a typed key `ch` fires (its chars hold it as typed, else its
// letters hold it lower-cased, and it is on; none while a dialog is shown),
// -1 none.
int uit_letter(uit_t *e, int ch);
// The role keys: a pad's X (`pad` bit UIT_PAD_X) the menu role's action, its Y
// (UIT_PAD_Y) the more role's, and the keyboard's `key` -- a typed byte, or a
// key that types none as moy_input's key event (code | mods << 16) -- the role
// the console binds it to (docs/history/input_review_2026-12.md §5.2): M, Shift+F10 and
// the Menu key the menu role's, else the more role's; F2 rename, Ctrl+N and N
// new, Ctrl+D duplicate, Del delete, Ctrl+F and / search. Each is owed as an
// action event (uit_next) where no dialog shows and no field's edit is open: on
// the focused row where the action hangs from a rows list's node, else on the
// page, and only while it is on. The band names them by the same flags
// (UIT_A_ROLE_*). How many it owed.
enum { UIT_PAD_X = 1, UIT_PAD_Y = 2 };
enum { UIT_KEY_F1 = 0x101, UIT_KEY_LEFT = 0x110, UIT_KEY_RIGHT = 0x111, UIT_KEY_MENU = 0x118,
       UIT_KEY_SHIFT = 2 << 16 };
// The modifiers' bits (moy_input.h's MOY_INPUT_MOD_*).
enum { UIT_MOD_CTRL = 1, UIT_MOD_SHIFT = 2, UIT_MOD_ALT = 4 };
int uit_role_keys(uit_t *e, int pad, int key);
// The shown dialog's node, -1 none.
int uit_dialog(uit_t *e);
// Back on a shown dialog: its first button's action (-1: no dialog shown),
// its key into buf.
int uit_back_dialog(uit_t *e, char *buf, size_t cap);
// Back on a shown popover: its close= action, -1 where it names none (Back
// still closes nothing else), -2 where no popover shows; its key into buf.
int uit_back_popover(uit_t *e, char *buf, size_t cap);
// The page's shown= action, which its front runs when the page becomes the
// top page by a push or by Back; -1 where it names none.
int uit_page_shown(const uit_t *e);
// Whether no node holds focus.
int uit_unfocused(const uit_t *e);
// Whether the stop the last frame left focused is a field whose edit is open (its keys type).
int uit_editing(const uit_t *e);
// The id focus is on after the last frame ("" none): its length.
int uit_focused(const uit_t *e, char *buf, size_t cap);
// The last frame's stop `i` (from 0): its kind (UIT_SEG with the cycle look
// answers UIT_KINDS), its id into buf; -1 past the last.
int uit_stop(const uit_t *e, int i, char *buf, size_t cap);
// The key of the popover shown at the page's root into buf: 1, else 0 (none shown).
int uit_popover(uit_t *e, char *buf, size_t cap);
// The id the first stop of row `rowkey` of the list whose cur= is state `cur` draws under
// (a table's own key: one stop) into buf: 1, else 0 (no such list or row).
int uit_row_stop(uit_t *e, const char *cur, const char *rowkey, char *buf, size_t cap);
// The last frame's page rect into out[0..3] and its shown foot's into out[4..7]:
// whether a foot was shown.
int uit_page_rects(const uit_t *e, int32_t out[8]);
// The hints band the last frame drew, on the glass: 1 and its rect into out, else 0.
int uit_band(const uit_t *e, int32_t out[4]);
// Whether stop `i` (`uit_stop`) lies in a dialog or a popover (a menu's
// items among them), over the page: 1, else 0 (-1 no such stop).
int uit_stop_over(const uit_t *e, int i);
// The gens a gen-carrying page's regions draw under: the last frame's page's, then each cards
// list's, scroll region's and split group's now, in node order, into out (at most cap): their count, 0 where the page carries none.
int uit_gens(uit_t *e, int32_t *out, int cap);
// The band's items as the last frame's state names them, NUL-separated
// (the last NUL included): their length; written only where it fits cap.
int uit_hints(uit_t *e, char *buf, size_t cap);
// A commit field's draft (typed, not yet written), NULL none.
const char *uit_draft(const uit_t *e, const char *key, size_t *n);
// Every way out of the page: each drawn commit field's draft written, its
// writes and its changed= queued as events: the events queued.
int uit_leave(uit_t *e);
// The tree as text (the reference's snapshot): its length; at most cap-1
// bytes are written.
int uit_dump(uit_t *e, char *buf, size_t cap);
// The fit report: with `on` each frame after records every text its walk draws through the
// toolkit (moy_ui_fit_tap), as the toolkit measured and fitted it; off (the default) a frame
// records nothing and costs nothing.
void uit_fits_on(uit_t *e, int on);
// The last frame's records, each the id of the node the text drew for ("" the page's own: its
// title, its band), that node's kind (0 the page's), how the toolkit fitted it
// (MOY_UI_FIT_*), where it drew (x, y), its measured width, the rows its ink may reach down
// from y, the clip it drew under (x0, y0, x1, y1, ends excluded), its room (-1: fitted to
// none) and its text, in decimal and 0x1F-separated, each record ended by 0x1E. Answers the bytes; `buf`
// takes them where `cap` holds them all.
int uit_fits(uit_t *e, char *buf, size_t cap);
// Bytes the store holds: nodes, templates, ops, the pool, state.
int uit_stats(const uit_t *e, int32_t out[8]);

// A page compiled ahead of time (moy_uitree_aot.c; the format is
// native/moy_uitree/README.md's "A compiled page"). UIT_FORMAT moves with any
// change to what a blob holds; the layout hash is this engine's own, over
// every record's fields and widths and the numbers they hold, and a blob of
// another format or layout is refused, never read.
#define UIT_FORMAT 2
#define UIT_BLOB_HEAD 32
uint32_t uit_layout_hash(void);
// The store after a build's lowering (its declarations and its one page) as
// a blob: its length (at most `cap` bytes are written, none where it does not
// fit). `variant` and `source` are the compiler's (the layout variant, a hash
// of what it was built from); `front` is the front end's own bytes, kept
// whole at the blob's end (the header's front offset and length).
int uit_save(uit_t *e, char *buf, size_t cap, const char *variant, uint32_t source, const char *front,
             size_t nfront);
// A new store filled from a blob of page `page_id`, variant `variant`, as
// uit_build_end leaves a build: 0, or UIT_E_BLOB naming why it is refused
// (format, layout, damage, another page, placed where the store is not or
// the other way, a store not new). The blob is
// copied; the caller may let it go.
int uit_load(uit_t *e, const char *blob, size_t n, const char *page_id, const char *variant);
// Every engine's blocks together: [0] bytes live, [1] the most live since the
// last uit_mem_peak_reset, [2] blocks live, a block's count what was asked; and with each
// block's head, [3] the most the PSRAM ledger's UI kind held since the boot, [4] bytes in
// internal SRAM now, which that kind leaves out.
void uit_mem(uint32_t out[5]);
void uit_mem_peak_reset(void);

#endif
