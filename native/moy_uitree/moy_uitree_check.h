// The UI API's prop check (moy_uitree_check.c), apart from the engine so a
// front with no engine (the host checker's bare Lua) takes it alone.
#ifndef MOY_UITREE_CHECK_H
#define MOY_UITREE_CHECK_H

#include <stddef.h>

// One table, the contract's (moy_uitree_schema.h, generated from
// native/moy_uitree/contract.json), every front checks a node's props
// against: no engine is needed, so a front checks at the call that names the
// prop and raises at that call's line. A value's class as its front sees it:
enum { UIT_VC_ANY = 0, UIT_VC_TEXT, UIT_VC_INT, UIT_VC_BOOL, UIT_VC_LIST, UIT_VC_DICT, UIT_VC_FN, UIT_VC_NUM };
// or'ed into a class: the call is an app's, so a name the contract marks the
// shell's own (`"owner": "shell"`, a prop's `shell_words`) is refused (N09)
#define UIT_VC_APP 0x10
// ...or a game's page's, which alone takes what the contract marks `"owner": "game"`
#define UIT_VC_GAME 0x20
// NULL where kind `kind` takes prop `prop` with a value of class `vc`
// (UIT_VC_ANY: not checked) whose text is `word` (NULL: not a text); `prop`
// "" checks the kind alone. Else the contract's code ("N01" no such kind or prop,
// a word not the prop's, a value of a class its type does not take, a text
// that is no template given to an int; "N04" a retired prop; "N09" the
// shell's own name in an app; "T03" an int prop given another class), with
// `out` holding WHAT, EXPECTED and FIX, each ended by a 0x1F (an empty one
// where the message has none).
const char *uit_check_prop(const char *kind, const char *prop, int vc, const char *word, char *out, size_t n);
// The words of word prop `prop` of kind `kind`, comma-separated, or NULL.
const char *uit_prop_words(const char *kind, const char *prop);
// The contract's name of prop `prop`'s type on kind `kind` ("tpl", "cond",
// "int", "word", "list:tpl", ...), or NULL where the kind has no such prop.
const char *uit_prop_type(const char *kind, const char *prop);

// The declaration and build rules, every front's: a front marshals what an app declared or
// built and renders the refusal, and keeps no rule of its own. NULL where rule `rule` holds
// for `args`, else the contract's code, `out` holding WHAT, EXPECTED, FOUND and FIX, each ended
// by a 0x1F (an empty one where the message has none).
//
// `args` are values packed one after another, each a class byte, its text and a 0x1E:
//   b  a bool, "1" or "0"           i  an int, its digits       n  a number
//   t  a text                       z  nothing (None, nil)      f  a function, its name or ""
//   T  a type a declaration made (ui.enum, ui.model...), its text the type's name: enum,
//      record, model, row_of, opt, doc, image
//   l  a list, its text its count, its items the values after it
//   d  a table of names, its text its count of pairs, then each name (t) and its value
//   x  anything else, its text how the front prints it
// A packing past 1 KB or 64 values is checked by nothing here.
//
// The rules and their arguments (moy_uitree_check.c says what each refuses):
//   enum    VALUES, OPTIONS                       E01 E02 E03 N01
//   type    WHERE, NAME, VALUE                    S13 (a declaration's value with no type)
//   model   KEY, FIELDS (name -> type's name)     S07
//   row_of  MODEL                                 S11
//   doc     LANG                                  S12
//   labels  NAME, TABLE                           N01 T04
//   derive  NAME, OPTIONS                         N01
//   action  NAME, LABEL, HANDLER, ARITY, OPTIONS, ROW'S TYPE, CHECKING
//                                                 A02 A03 A08 A09 I02 K01 K03 K04 N01 N04 O01 O02 P02 P03
//   hook    NAME, HANDLER, ARITY, OPTIONS         A03 A09 H03 N01
//   work    NAME, STEP, ARITY, OPTIONS            A02 A09 C01 N01 W02
//   app     TITLE, FIELDS, FIRST, APP             D01 D02 N01 N09
//   page    NAME, BUILD, OPTIONS                  N01
//   keys    KEY, NAME, UNIT, OTHER, OTHER'S UNIT  K02
//   twice   NAME, WHAT, FIRST, WHERE              U02
//   cases   SITE, NAME, VALUES, CASES, BODIES     N01 T02 T04 (BODIES: each case's body, CASES' order)
//   cover   SITE, NAME, TABLE, WORDS, VALUES      T02 T04
//   off     SITE, NAME, WHEN, OFF                 O01 O02
//   push    NAME, PUSH, PAGES                     P01
//   options KIND, NAME, OPTIONS                   H03 N01 N04 (a declaration's options alone)
//   site    WHAT, NAME, ACTION, HANDS, LIST, PERSON, LABEL OF, NAMES, CODE
//                                                 A01 A02 A07 H01 W01 (a site naming an action)
//   state   NAME, NAMES                           S01 (a name no state has, with the near one)
// ARITY is a handler's parameter count (-1: a vararg or defaults), nothing where the front
// cannot tell; CHECKING a bool, the checker's run (a console letter is K04 there, dropped by a
// run). A rule a front names wrong is X01.
const char *uit_check_decl(const char *rule, const char *args, size_t n, char *out, size_t cap);

// The run rules, every front's and a compiled app's: what may happen while what runs runs. A
// store keeps what runs (moy_uitree.h's uit_run: the front tells it as it enters a handler, a
// build or a canvas's draw) and asks this at each write, read and command (uit_write, uit_read,
// uit_command); a front with no store yet (a module's top level) asks it with UIT_RUN_NONE.
enum { UIT_RUN_NONE = 0, UIT_RUN_HANDLER, UIT_RUN_BUILD, UIT_RUN_DRAW };
// a write of state, a read of it, a command (push, pop, focus, after, cancel, damage), a
// question to the engine (an ask: a measure, the focus), a post, a put or a drop of the app's own
// pictures (its name "pictures.put('KEY')")
enum { UIT_OP_WRITE = 0, UIT_OP_READ, UIT_OP_COMMAND, UIT_OP_ASK, UIT_OP_POST, UIT_OP_PICTURE };
// a write to a derive; a read a canvas's reads= does not list
#define UIT_RF_DERIVE 1
#define UIT_RF_UNLISTED 2
// NULL where op `op` on `name` (a state's, or a command's) may happen while `running` runs, else
// the contract's code (B01, B02, S06, S09, R01, A10), `out` as uit_check_decl's. A question is
// refused in a build alone, a post too; a command in a draw and outside a handler as well; a
// picture's put or drop anywhere but in a handler (S06).
const char *uit_check_run(int running, int op, int flags, const char *name, char *out, size_t n);

#endif
