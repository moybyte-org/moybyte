# Map (grep -n a name to jump there):
#   -- The vocabulary and its queries  blocks_catalog's CATALOG, categories, block_def, re-exported
#   make_block             build a block dict
#   empty_program          a new program with the three lifecycle hats
#   BlockError             a program names an unknown block type or slot
#   walk_tree              visit every block under the roots
#   collect_vars           the declared variables
#   collect_procs          the declared custom blocks
#   -- per-object scripts  a scene object's own scripts, run per live actor
#   sanitize_var_name      a kid's typed name made a safe Python identifier
#   parse_number_literal   a kid's typed number made a stored literal
#   compile_blocks         a block program -> cart source
#   source_roundtrips      does the source still match the program (graduation)
#   Digest                 the code's digest, a piece at a time (made_digest)
#   loads                  blocks.json text -> program
#   dumps                  program -> blocks.json text
# Moybyte block-programming model + blocks -> Python compiler (issue #29, Part 1).
#
# This is the data model and the compiler for the structured-outline block editor
# (a Scratch *look*, device-friendly mechanics: no dragging). A block program is
# the cart's SOURCE: it is stored as blocks.json beside main.py, and `compile_blocks`
# turns it into a normal `.moy` main.py (the icon -> block -> code ladder). The
# block editor runs ON THE DEVICE, so everything here is MicroPython-safe (no
# f-strings, no eval/exec/getattr/compile/open, json + plain string building only)
# and is frozen onto the device alongside console/editors/moy_carts.
#
# ============================================================================
# THE SCHEMA  (compact, json-serializable -- this is what blocks.json holds)
# ============================================================================
#
# A *block* is a small dict:
#
#     {"t": <type-id str>, "p": {<slot>: <value>, ...}, "c": [<child block>, ...]}
#
#   "t"  block type id, a key in CATALOG (e.g. "if", "spr", "set_var", "op_add").
#   "p"  param slots: slot-name -> value. A value is one of:
#          - a number or string LITERAL (for number / text / variable / dropdown
#            slots; a "variable" slot holds the variable NAME as a string, a
#            "dropdown" slot holds the chosen option string),
#          - a nested EXPRESSION block (a dict with the same shape) for an
#            "expr" slot -- operators, comparisons, var references, input readers.
#        "p" may be omitted/empty when a block takes no params.
#   "c"  child statement blocks (the nested body), for blocks whose catalog entry
#        has shape == "c-block" (events, control). Omitted/empty for plain
#        statements and for expression blocks.
#
# A *program* is:
#
#     {"vars": [<name str>, ...],
#      "lists": [<name str>, ...],
#      "scripts": [<event block>, ...]}
#
#   "vars"     declared variables (each becomes a module-level global initialized
#              to 0; `set_var`/`change_var` write them, `var` reads them).
#   "lists"    declared lists (#48; each becomes a module-level global initialized
#              to []; list_add/list_clear/list_remove_at write them, list_get/
#              list_len read them, and for_each iterates one). OPTIONAL -- an older
#              blocks.json with no "lists" key loads as having none (back-compat).
#   "scripts"  the top level: a flat list of EVENT blocks (on_start / on_update /
#              on_draw). Each event's "c" is its body. The compiler emits one cart
#              lifecycle function per event kind (_init/_update/_draw), so at most
#              one script of each kind is meaningful (extra ones of the same kind
#              are concatenated into the same function body, in order).
#
# Everything round-trips through json.dumps/json.loads unchanged.
#
# ============================================================================
# THE GENERATED CART  (what compile_blocks emits -- matches the real carts)
# ============================================================================
#
# Code a reader learning to code reads in the Code tab, in lines of
# `_COLUMNS` at most where it can: a header comment, then `<var> = 0` module-level inits, then
# the lifecycle functions that exist in the program, each object's scripts as
# functions of their own, the custom blocks, and last the helpers the code
# calls (`_HELPERS`):
#
#     # Made with Moybyte blocks. Change the
#     # ...
#     score = 0
#     x = 0
#
#     def _init():
#         global score, x
#         score = 0
#         ...
#
#     def _update(dt):
#         global x
#         if btn("left"):
#             x -= 2
#         for star in world.each("star"):
#             update_star(star)
#
#     def _draw():
#         cls(col("black"))
#         spr(0, x, 100)
#
#     # Each star's scripts
#     def update_star(star):
#         star.y += 1
#
# An expression is parenthesized only where Python's precedence needs it
# (`_render_expr`), a long and/or condition breaks before its operators
# (`_chain_lines`), and every name the compiler makes is a plain word (a loop's
# its tag's, a repeat's i, j, k) that no name of the program's takes. The code
# evaluates exactly as the fully-parenthesized form did. The body calls ONLY
# the injected cart API verbs (cls/spr/print/rect/.../btn/btnp/touch/sfx/beep/
# col/rnd) -- the same names host_app.make_api injects -- so the output runs
# unchanged on host and device. Globals are hoisted with `global` wherever a
# function assigns one (MicroPython needs this), and never otherwise.


try:
    import json
except ImportError:  # pragma: no cover
    json = None

# The cart API's names, once (see runtime/run/cart_verbs.py), and the names it
# keeps for verbs to come -- _RESERVED_NAMES below is derived from them. A
# program with things in it is a cart of the event world (`in_world`).
from cart_verbs import (CART_VERBS as _CART_VERBS, RESERVED_VERBS as _RESERVED_VERBS,
                        WORLD_VERBS as _WORLD_VERBS)


# The vocabulary and its queries (blocks_catalog), this module's names too.
from blocks_catalog import (SLOT_NUMBER, SLOT_TEXT, SLOT_VARIABLE, SLOT_LIST,
                            SLOT_DROPDOWN, SLOT_EXPR, CAT_EVENTS, CAT_CONTROL,
                            CAT_DRAW, CAT_INPUT, CAT_VARIABLES, CAT_LISTS,
                            CAT_ACTORS, CAT_LOOKS, CAT_OPERATORS, CAT_SOUND,
                            CAT_PROCS, CATEGORY_ORDER, SHAPE_HAT, SHAPE_STATEMENT,
                            SHAPE_CBLOCK, SHAPE_EXPR, SHAPE_DEF, CATALOG, PROC_DEF,
                            CALL, ELSE_MARKER, COLORS, BUTTONS, ROTSTYLES,
                            OPTION_SETS, categories, blocks_in_category, block_def,
                            slot_options, is_expr, is_cblock, is_def, proc_name,
                            proc_params, call_args, find_proc, block_slots,
                            block_label)



# ============================================================================
# Block construction helpers (Part 2's tree edits build on these)
# ============================================================================

def make_block(type_id, params=None, children=None):
    """Build a block dict. Unfilled slots get their catalog default (or a neutral
    zero/empty), so a freshly-inserted block always compiles."""
    # Custom blocks (#48) carry non-slot payloads (name / params / args) that the
    # generic slot-fill path would drop, so build them explicitly.
    if type_id == PROC_DEF:
        params = params or {}
        return {"t": PROC_DEF,
                "p": {"name": str(params.get("name", "")),
                      "params": list(params.get("params", []) or [])},
                "c": list(children) if children is not None else []}
    if type_id == CALL:
        params = params or {}
        return {"t": CALL,
                "p": {"name": str(params.get("name", "")),
                      "args": list(params.get("args", []) or [])}}
    d = CATALOG.get(type_id)
    p = {}
    if d is not None:
        for slot in d["slots"]:
            name = slot["name"]
            if params is not None and name in params:
                p[name] = params[name]
            else:
                p[name] = _default_for(slot)
    elif params:
        p = dict(params)
    blk = {"t": type_id, "p": p}
    if children is not None:
        blk["c"] = list(children)
    elif d is not None and d["shape"] == SHAPE_CBLOCK:
        blk["c"] = []
    return blk


def _default_for(slot):
    if "default" in slot:
        return slot["default"]
    t = slot["type"]
    if t == SLOT_NUMBER:
        return 0
    if t == SLOT_TEXT:
        return ""
    if t == SLOT_VARIABLE:
        return ""
    if t == SLOT_LIST:
        return ""
    if t == SLOT_DROPDOWN:
        opts = slot_options(slot)
        return opts[0] if opts else ""
    if t == SLOT_EXPR:
        return 0          # an empty expr slot defaults to the literal 0
    return 0


def empty_program():
    """A new, valid (empty) program with the three lifecycle scripts present."""
    return {
        "vars": [],
        "scripts": [
            make_block("on_start"),
            make_block("on_update"),
            make_block("on_draw"),
        ],
    }


def mended(program):
    """`program`, an editor's own copy, with each of its parts the list and each
    thing the dict the editor reads: a file changed by hand may hold others."""
    for key in ("vars", "scripts", "objects", "procs"):
        if key in program and not isinstance(program[key], list):
            program[key] = []
    if program.get("objects"):
        program["objects"] = [o for o in program["objects"] if isinstance(o, dict)]
        for o in program["objects"]:
            if not isinstance(o.get("scripts"), list):
                o["scripts"] = []
    return program


LEVEL_HERO = "hero"             # the kind of thing a new Junior game's child plays
MAP_CELLS = 128                 # a map's most cells a side (SPEC.md 3.3)


def level_program(w, h, hero=LEVEL_HERO):
    """An empty Editor Junior game's program, for a `w` x `h` canvas: no
    thing, no rule, and what stands behind Junior's tiles as it does in Moy's
    Jump, whose blocks these are (`level_body.py`): `hero` walks, jumps and
    falls as its rules say, a level starts again or goes on to the next, one
    wider than a screen follows the hero. The level Junior plays is the
    setting `level`; its cells of the map are where Junior's Map keeps them
    (`junior_map.JuniorMap.origin`)."""
    import json
    import level_body
    row = MAP_CELLS // (w // 8)             # one-screen levels to a row of the map
    homes = max(1, row // 3)                # and levels up to three screens wide
    last = -(-8 // row)                     # the row of screens the wide ones begin on
    size = {"$hero": hero, "$w": w, "$h": h, "$mid": (w - 8) // 2, "$row": row,
            "$row_h": h // row, "$homes": homes, "$home_w": 3 * w, "$home_h": h // homes,
            "$homes_y": last * h}

    def fill(b):
        for k, v in (enumerate(b) if isinstance(b, list) else b.items()):
            if isinstance(v, (list, dict)):
                fill(v)
            elif isinstance(v, str) and v[:1] == "$":
                b[k] = size[v]
        return b

    def b(t, *body, **p):
        return make_block(t, p, body)
    return {
        "vars": list(level_body.VARS),
        # each proc of these a bare call: hidden on Junior's pages, as the
        # drawing is, so that no rule stands there yet
        "scripts": [
            b("on_start"),
            b("on_update", b(CALL, name="body")),
            b("on_draw", b("see_through", color="black"), b("cls", color="blue"),
              b(CALL, name="draw_level"), b(CALL, name="draw_won")),
        ],
        "procs": fill(json.loads(level_body.PROCS)),
    }


# ============================================================================
# THE COMPILER:  compile_blocks(program) -> str   (a cart main.py)
# ============================================================================

_INDENT = "    "

# The first line every block-compiled main.py carries. The block editor uses it
# to tell a block-authored cart (safe to overwrite on SAVE) from a hand-written
# code cart (whose main.py must NEVER be clobbered by an empty block program).
BLOCK_MARKER = "# Made with Moybyte blocks."


def is_block_authored_source(src):
    """True if `src` looks like it was emitted by compile_blocks (i.e. it carries
    the BLOCK_MARKER on its first line). Used to gate the block editor so opening
    BLOCKS on a hand-written-code cart can't silently replace its main.py."""
    if not src:
        return False
    return str(src).lstrip().startswith(BLOCK_MARKER)


class BlockError(Exception):
    """Raised when a program references an unknown block type (a corrupt
    blocks.json). The caller keeps the previous good main.py."""
    pass


def _is_number(v):
    # bool is an int subclass; treat it as a literal too (renders True/False).
    return isinstance(v, (int, float))


def _render_text_literal(s):
    """A safe double-quoted Python string literal (MicroPython-safe -- no
    f-strings). Escapes backslash, quote, newline, tab, CR."""
    out = '"'
    for ch in str(s):
        if ch == "\\":
            out += "\\\\"
        elif ch == '"':
            out += '\\"'
        elif ch == "\n":
            out += "\\n"
        elif ch == "\t":
            out += "\\t"
        elif ch == "\r":
            out += "\\r"
        else:
            out += ch
    return out + '"'


def _render_number(v):
    # ints print bare; floats keep their repr.
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, int):
        return str(v)
    return repr(float(v))




class _Ctx:
    """Compile context threaded through the emitters (#48). It carries the declared
    names (so a variable / list slot is validated against them, never code), the
    `assigned` map for `global` hoisting, and `loop_depth` so a `break out of loop`
    block only emits `break` when it really is inside a loop (a stray one becomes a
    safe `pass`, so the generated Python always parses)."""

    def __init__(self, known_vars, known_lists, assigned,
                 params=None, pinfo=None, current_proc=None, timed=None,
                 taken=(), whole=False, solids=False, tl=None):
        self.vars = known_vars
        self.lists = known_lists
        self.assigned = assigned        # name -> True (a function reassigns it -> global)
        self.loop_depth = 0
        # #109: the "current actor" a for_each_actor block binds -- the code name of
        # the innermost actor loop's name (e.g. "star"), or None outside any such loop.
        # touching?/move/remove render against it; with None they are nothing.
        self.actor_var = None
        self.frail = False              # its loop lets frames pass: it may be gone
        self.whole = whole              # every actor of the program's stands on whole pixels
        self.solids = solids            # its kinds are solid as their pictures are
        self.tl = tl if tl is not None else [0]     # Junior's timelines' next key, program-wide
        # -- custom blocks (#48) ------------------------------------------------
        # `params` are the local parameter names of the proc currently compiling
        # (locals: valid as variable slots INSIDE the body, but never `global`-hoisted).
        # `pinfo` (a _ProcInfo) carries the known proc names, each proc's param list,
        # and the call-graph reachability used by the recursion guard. `current_proc`
        # is the name of the proc being compiled (None for a lifecycle script).
        self.params = set(params or [])
        self.pinfo = pinfo
        self.current_proc = current_proc
        # the custom blocks that wait (generators a caller runs `yield from`)
        self.timed = timed if timed is not None else ()
        # the names a loop may not take: the program's (`_taken`), and the
        # names the loops around this point and the function's parameters
        # hold (`bound`), so a loop's name never shadows one its body reads
        self.taken = taken
        self.bound = list(self.params)


def _render_value(value, slot, ctx, need=0):
    """Render a param VALUE for a slot into a code fragment, bare where its
    precedence is at least `need` (`_render_expr`), else in parentheses.

    - expr slot: value is either a nested expression block (dict) or a literal.
    - number slot: a numeric literal.
    - text slot: a quoted string literal.
    - variable slot: a bare variable NAME (validated against ctx.vars).
    - list slot: a bare list NAME (validated against ctx.lists).
    - dropdown slot: a quoted option string (color/button name).
    """
    kind = slot["type"]
    if kind == SLOT_EXPR:
        return _render_expr(value, ctx, need)
    if kind == SLOT_NUMBER:
        if isinstance(value, dict):              # tolerate an expr in a number slot
            return _render_expr(value, ctx, need)
        if not _is_number(value):
            # tolerate a numeric string ("10"); else fall back to 0
            try:
                value = float(value) if "." in str(value) else int(value)
            except (TypeError, ValueError):
                return "0"
        return _wrap(_render_number(value), _number_prec(value), need)
    if kind == SLOT_TEXT:
        return _render_text_literal(value)
    if kind == SLOT_VARIABLE:
        name = str(value)
        # A proc's parameters are valid variable references INSIDE its body (#48) --
        # they're the function's locals -- so accept them alongside the declared globals.
        if name not in ctx.vars and name not in ctx.params:
            raise BlockError("unknown variable: " + name)
        return name
    if kind == SLOT_LIST:
        name = str(value)
        if name not in ctx.lists:
            raise BlockError("unknown list: " + name)
        return name
    if kind == SLOT_DROPDOWN:
        return _render_text_literal(slot.get("code", {}).get(value, value))
    return _render_number(0)


# Python's precedence, as a template's "prec" counts it (blocks_catalog): a
# name, a number, a string or a call is an atom; a negative number is a
# unary minus.
_ATOM = 10
_UNARY = 8


def _number_prec(v):
    return _UNARY if v < 0 else _ATOM


def _wrap(code, prec, need):
    return "(" + code + ")" if prec < need else code


def _render_expr(value, ctx, need=0):
    """Render an EXPRESSION (an expr-slot value) to a code fragment, in
    parentheses only where its precedence is below `need`: what the code
    around it binds tighter than it (an operator's slot, `blocks_catalog`'s
    "prec"), so `a + b * c` reads as written and `(a + b) * c` keeps its
    pair, and every fragment evaluates as the old fully-parenthesized one did.

    A literal number stays a number; a literal string is quoted; a dict is an
    expression block (operator / var / input reader) rendered from its template."""
    if value is None:
        return "0"
    if _is_number(value):
        return _wrap(_render_number(value), _number_prec(value), need)
    if isinstance(value, str):
        # a bare string literal in an expr slot (rare -- mostly print text)
        return _render_text_literal(value)
    if not isinstance(value, dict):
        return "0"
    tid = value.get("t")
    d = CATALOG.get(tid)
    if d is None or d["shape"] != SHAPE_EXPR:
        raise BlockError("not an expression block: " + str(tid))
    prec = d.get("prec") or (_ATOM,)
    params = value.get("p", {}) or {}
    if tid == "op_join":
        # a text needs no str() to join: "level" + str(n)
        parts = []
        for slot in d["slots"]:
            v = params.get(slot["name"], _default_for(slot))
            if isinstance(v, str):
                parts.append(_render_text_literal(v))
            else:
                code = _render_expr(v, ctx)
                parts.append(("str(bool(%s))" if _is_thing(v) else "str(%s)") % code)
        return _wrap(" + ".join(parts), prec[0], need)
    template = _template(d, "expr", ctx)
    if tid == "actor_touching" and ctx.solids:
        template = template.replace("touching(", "_over(")
    return _wrap(_fill_slots(template, d, params, prec, ctx, tid), prec[0], need)


def _template(d, key, ctx):
    """A block's code template: its "bound" one where it acts on the current
    actor and a loop binds one (`moy.x`, never a helper asking if there is
    one), else its `key`'s."""
    if ctx.actor_var and "bound" in d:
        return d["bound"]
    return d[key]


_CHAINS = ("op_and", "op_or")


# The blocks whose code answers the thing it found, or None, where the block
# says yes or no: a condition reads either alike, and anything else (a
# variable, a text) takes it through `bool`.
_FINDS = ("actor_touching", "solid_at")
_TRUTHS = _CHAINS + ("op_not",)


def _is_thing(v):
    if not isinstance(v, dict):
        return False
    if v.get("t") in _CHAINS:
        p = v.get("p", {}) or {}
        return _is_thing(p.get("a")) or _is_thing(p.get("b"))
    return v.get("t") in _FINDS


def _fill_slots(template, d, params, prec, ctx, tid=None):
    """`template` with each of block `d`'s slots filled from `params`, each
    at the precedence its place needs (`prec`), and an `and` in an `and` (an
    `or` in an `or`) bare: `a and b and c` evaluates as either pairing does.
    A whole number in `int()` loses the call; `x += n` of a negative n is
    `x -= -n`."""
    filled = {}
    for i, slot in enumerate(d["slots"]):
        name = slot["name"]
        v = params.get(name, _default_for(slot))
        need = prec[i + 1] if i + 1 < len(prec) else 0
        if tid in _CHAINS and isinstance(v, dict) and v.get("t") == tid:
            need = 0
        hole = "{" + name + "}"
        if isinstance(v, int) and not isinstance(v, bool):
            if "int(" + hole + ")" in template:
                template = template.replace("int(" + hole + ")", hole)
        if (_is_number(v) and not isinstance(v, bool) and v < 0
                and " += " + hole in template):
            template = template.replace(" += " + hole, " -= " + hole)
            v = -v
        filled[name] = _render_value(v, slot, ctx, need)
        if tid not in _TRUTHS and _is_thing(v):
            filled[name] = "bool(" + filled[name] + ")"
    # #109: an actor block names the current actor (the innermost actor loop's
    # name) through {__actor__}; None (outside any) makes its helper a no-op.
    filled["__actor__"] = ctx.actor_var if ctx.actor_var else "None"
    if "{__key__}" in template:         # a key of its own in the program (`_reach`)
        filled["__key__"] = str(ctx.tl[0])
        ctx.tl[0] += 1
    return _fill(template, filled)


def _fill(template, parts):
    """Substitute {name} holes in a template with parts[name]. Plain string
    replace (no str.format) so it's MicroPython-safe and never trips on the
    rendered code's own braces."""
    out = template
    for name in parts:
        out = out.replace("{" + name + "}", parts[name])
    return out


# How many iterations a "bounded" kid loop (repeat until) runs before it gives
# up -- big enough to feel endless within a frame, small enough never to hang
# the single-threaded console loop.
_LOOP_CAP = 100000

# The blocks that let frames pass: a script holding one (or a call of a custom
# block that does) is a THREAD, a generator the lifecycle function steps once
# a frame (`compile_blocks`). `wait` yields frames until its seconds pass,
# `wait until` until its condition holds, and `forever` runs its body once a
# frame; a frame cannot block, so these are the only way a script spans frames.
_TIMED = ("wait", "wait_until", "forever")

# Statements that REASSIGN a name (vs. mutate it in place), so the function that
# contains them must hoist that name with `global`. set/change write a variable;
# list_clear rebinds a list (name = []). The in-place list ops (.append, _lset,
# _lremove) mutate the existing object, so they need NO global.
_REASSIGN_VAR = ("set_var", "change_var")


def _is_whole(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _names_actor(node):
    """Whether statement or value `node` names the current actor itself, not
    another loop's."""
    if isinstance(node, list):
        return any(_names_actor(n) for n in node)
    if not isinstance(node, dict):
        return False
    d = CATALOG.get(node.get("t")) or {}
    kids = node.get("c", []) or []
    if "bound" in d or _timeline(kids):
        return True
    if d.get("emit") == "for_each_actor":
        return False
    return _names_actor(list((node.get("p", {}) or {}).values())) or _names_actor(kids)


def _message(msg):
    """A message's name in the world, which holds 23 bytes: a longer one's
    first letters and a number of its own."""
    msg = str(msg)
    raw = msg.encode()
    if len(raw) <= 23:
        return msg
    h = 0
    for b in raw:
        h = (h * 31 + b) % 1000003
    while len(msg.encode()) > 15:
        msg = msg[:-1]
    return msg + " " + str(h)


def _emit_statement(block, ctx, indent, lines):
    """One statement's lines, a step of `compile_steps`. In a loop over actors that lets
    frames pass (`ctx.frail`) the loop's actor may be gone at any of them, so
    one that names it asks first."""
    if ctx.frail and _names_actor(block):
        lines.append(_INDENT * indent + "if " + ctx.actor_var + ".live:")
        indent += 1
    d = CATALOG.get(block.get("t"))
    if d is not None and d["shape"] == SHAPE_CBLOCK:
        yield from _emit_cblock(d, block, ctx, indent, lines)
    else:
        _emit_one(block, ctx, indent, lines)
    yield


def _emit_one(block, ctx, indent, lines):
    """Append the line(s) for one statement (a c-block is `_emit_cblock`'s) at `indent` to `lines`.
    Records any name a statement reassigns into ctx.assigned (for global hoisting)."""
    tid = block.get("t")
    d = CATALOG.get(tid)
    if d is None:
        raise BlockError("unknown block: " + str(tid))
    shape = d["shape"]
    pad = _INDENT * indent
    params = block.get("p", {}) or {}

    # A custom-block CALL (#48) compiles through its own emitter (dynamic positional
    # args + the recursion guard), never the generic single-line template.
    if tid == CALL:
        _emit_call(block, ctx, pad, lines)
        return

    if tid == "wait":
        secs = _render_value(params.get("secs", 1), {"name": "secs", "type": SLOT_NUMBER},
                             ctx, 7)
        try:
            ms = str(int(float(secs) * 1000))
        except ValueError:                  # an expression
            ms = secs + " * 1000"
        wvar = _local_name(ctx, "until")
        lines.append(pad + wvar + " = time() + " + ms)
        lines.append(pad + "while time() < " + wvar + ":")
        lines.append(pad + _INDENT + "yield 1")
        return

    if tid == "wait_until":
        cond = "not " + _render_expr(params.get("cond", 0), ctx, 5)
        if ctx.frail and _names_actor(params.get("cond")):
            cond = ctx.actor_var + ".live and " + cond
        lines.append(pad + "while " + cond + ":")
        lines.append(pad + _INDENT + "yield 1")
        return

    if tid == "set_var" and _is_chain(params.get("value")) and not _is_thing(params["value"]):
        # a long and/or value breaks as a condition does (`_cond_lines`)
        name = _render_value(params.get("var", ""), {"name": "var", "type": SLOT_VARIABLE},
                             ctx)
        ctx.assigned[name] = True
        col = len(pad) + len(name) + 3
        value = _cond_lines(params.get("value"), ctx, col, col + 1)
        value[0] = pad + name + " = " + value[0]
        lines += value
        return

    if shape == SHAPE_STATEMENT:
        # reassigning statements: record the target for `global` hoisting.
        if tid in _REASSIGN_VAR:
            ctx.assigned[str(params.get("var", ""))] = True
        elif tid == "list_clear":
            ctx.assigned[str(params.get("list", ""))] = True
        # `break out of loop` outside any loop would be a SyntaxError -- degrade it to
        # a harmless `pass` so a misplaced block never makes the cart fail to compile.
        if tid == "break_loop" and ctx.loop_depth <= 0:
            lines.append(pad + "pass")
            return
        if tid == "move_actor_by" and ctx.actor_var and ctx.whole:
            by = [params.get(k, 0) for k in ("dx", "dy")]
            if _is_whole(by[0]) and _is_whole(by[1]):
                # whole pixels from a whole place: the plain sum
                n = len(lines)
                for axis, v in zip("xy", by):
                    if v:
                        lines.append("%s%s.%s %s= %d" % (pad, ctx.actor_var, axis, "-" if v < 0 else "+", abs(v)))
                if len(lines) == n:
                    lines.append(pad + "pass")
                return
        if tid == "broadcast":
            params = {"msg": _message(params.get("msg", ""))}
        template = _template(d, "emit", ctx)
        lines.append(pad + _fill_slots(template, d, params, (_ATOM,), ctx))
        return

    # an expression block used where a statement is expected -- malformed program.
    raise BlockError("expression block used as a statement: " + str(tid))


def _emit_body(children, ctx, indent, lines):
    """Emit a list of child statements at `indent`. Empty bodies get `pass` so the
    generated Python always parses."""
    real = [c for c in children if c.get("t") != ELSE_MARKER]
    if not real:
        lines.append(_INDENT * indent + "pass")
        return
    for child in real:
        yield from _emit_statement(child, ctx, indent, lines)


def _emit_loop_body(children, ctx, indent, lines, name=None):
    """Emit a loop body, tracking loop nesting so a `break out of loop` inside it
    emits a real `break` (and one outside any loop degrades to `pass`), and
    the loop's `name` bound while it runs."""
    ctx.loop_depth += 1
    if name is not None:
        ctx.bound.append(name)
    yield from _emit_body(children, ctx, indent, lines)
    if name is not None:
        ctx.bound.pop()
    ctx.loop_depth -= 1


# Names a generated local never takes beyond the program's own: the
# lifecycle's argument and the builtins the generated code calls.
_LOCAL_AVOID = {"dt", "next", "math", "self", "float", "list", "set", "dict"}


def _taken_names(known_vars, known_lists, procs):
    """The names the program's code holds: its variables, lists and custom
    blocks, and the cart verbs, builtins and helpers it calls."""
    out = set(known_vars) | set(known_lists) | set(procs) | _RESERVED_NAMES
    return out | _KEYWORDS | _LOCAL_AVOID


def _free_name(base, taken, bound=()):
    """`base`, else `base` numbered from 2, the first that neither `taken`
    nor `bound` holds."""
    name = base
    i = 2
    while name in taken or name in bound:
        name = base + str(i)
        i += 1
    return name


def _local_name(ctx, base, fallback=None):
    """A local's name: `base` made a name (a tag "star" names its loop's
    `star`), else `fallback`, numbered past the names the program and the
    loops around it hold."""
    name = sanitize_var_name(base)
    if not name or name[0] == "_":
        name = fallback or base
    return _free_name(name, ctx.taken, ctx.bound)


def _loop_name(ctx):
    """A repeat's counter: i, then j and k as repeats nest."""
    for name in ("i", "j", "k"):
        if name not in ctx.taken and name not in ctx.bound:
            return name
    return _free_name("i", ctx.taken, ctx.bound)


_TL = ("tl_wait", "tl_again")


def _timeline(children):
    """Whether a strip's body is a timeline: it holds Junior's wait or again."""
    for c in children:
        if isinstance(c, dict) and c.get("t") in _TL:
            return True
    return False


def _emit_timeline(cond, children, ctx, indent, lines):
    """Editor Junior's timeline strip (docs/junior_learning_2026-12.md §5):
    its body cut at each wait into parts, the part due this frame run
    (`_tl`), a wait the next part after its half-seconds (`_tl_next`), the
    last part the end, or with "again" the start (`_tl_end`). Its place is
    kept on the current actor, or for a strip with none in `_TLS`, under a
    key of its own in the program (`ctx.tl`)."""
    pad = _INDENT * indent
    key = str(ctx.tl[0])
    ctx.tl[0] += 1
    a = ctx.actor_var if ctx.actor_var else "None"
    parts, waits, again = [[]], [], False
    for c in children:
        t = c.get("t") if isinstance(c, dict) else None
        if t == ELSE_MARKER:
            continue
        if t == "tl_again":
            again = True
            break
        if t == "tl_wait":
            waits.append(_render_value((c.get("p") or {}).get("n", 2),
                                       {"name": "n", "type": SLOT_NUMBER}, ctx))
            parts.append([])
            continue
        parts[-1].append(c)
    sv = _local_name(ctx, "step")
    lines.append(pad + sv + " = _tl(" + a + ", " + key + ", " + cond + ")")
    ctx.bound.append(sv)            # a timeline in a part keeps its own
    for i, part in enumerate(parts):
        lines.append(pad + "if " + sv + " == " + str(i) + ":")
        yield from _emit_body(part, ctx, indent + 1, lines)
        if i < len(waits):
            lines.append(pad + _INDENT + "_tl_next(" + a + ", " + key + ", " + waits[i] + ")")
        else:
            lines.append(pad + _INDENT + "_tl_end(" + a + ", " + key + ", "
                         + ("1" if again else "0") + ")")
    ctx.bound.pop()


def _emit_cblock(d, block, ctx, indent, lines):
    pad = _INDENT * indent
    children = block.get("c", []) or []
    params = block.get("p", {}) or {}
    emit = d["emit"]

    if emit == "if":
        if _timeline(children):
            cond = _render_expr(params.get("cond", 0), ctx)
            yield from _emit_timeline(cond, children, ctx, indent, lines)
            return
        yield from _emit_if(block, ctx, indent, lines, "if")
        return

    if emit == "if_else":
        yield from _emit_if(block, ctx, indent, lines, "if")
        return

    if emit == "repeat":
        n = params.get("times", 10)
        times = _render_value(n, {"name": "times", "type": SLOT_NUMBER}, ctx)
        # int() guards a float count; the loop's name is one no name around
        # it holds (`_loop_name`), so nested repeats never collide.
        if not (isinstance(n, int) and not isinstance(n, bool)):
            times = "int(" + times + ")"
        lvar = _loop_name(ctx)
        lines.append(pad + "for " + lvar + " in range(" + times + "):")
        yield from _emit_loop_body(children, ctx, indent + 1, lines, lvar)
        return

    if emit == "forever":
        # its script is a thread, so the loop yields the frame after each pass
        lines.append(pad + "while True:")
        yield from _emit_loop_body(children, ctx, indent + 1, lines)
        lines.append(pad + _INDENT + "yield 1")
        return

    if emit == "inline":
        if _timeline(children):
            yield from _emit_timeline("True", children, ctx, indent, lines)
            return
        yield from _emit_body(children, ctx, indent, lines)
        return

    if emit == "repeat_until":
        # "repeat until cond" -- it must stay bounded (a kid can write a
        # condition that never becomes true, and a true `while` would hang the frame).
        # So: a bounded loop that breaks as soon as the condition holds, checked at the
        # TOP each pass (do-nothing-if-already-true, like Scratch's repeat-until).
        inner = len(pad) + len(_INDENT)
        cond = _cond_lines(params.get("cond", 0), ctx, inner + 3, inner + 8)
        cond[0] = pad + _INDENT + "if " + cond[0]
        cond[-1] += ":"
        lvar = _loop_name(ctx)
        lines.append(pad + "for " + lvar + " in range(%d):" % _LOOP_CAP)
        if ctx.frail and _names_actor(params.get("cond")):
            lines.append(pad + _INDENT + "if not " + ctx.actor_var + ".live:")
            lines.append(pad + _INDENT + _INDENT + "break")
        lines += cond
        lines.append(pad + _INDENT + _INDENT + "break")
        yield from _emit_loop_body(children, ctx, indent + 1, lines, lvar)
        return

    if emit == "for_each":
        # iterate a declared list, binding each item to a declared variable. The loop
        # var is assigned -> the function hoists it `global` (like set_var).
        vname = _render_value(params.get("var", ""),
                              {"name": "var", "type": SLOT_VARIABLE}, ctx)
        lname = _render_value(params.get("list", ""),
                              {"name": "list", "type": SLOT_LIST}, ctx)
        ctx.assigned[vname] = True
        lines.append(pad + "for " + vname + " in " + lname + ":")
        yield from _emit_loop_body(children, ctx, indent + 1, lines)
        return

    if emit == "for_each_actor":
        # #109: iterate the placed actors of a tag over the live scene world. The loop
        # var is the "current actor" its body's touching?/move/remove act on -- threaded
        # through ctx.actor_var (restored on the way out so sibling/outer scopes are
        # unaffected). world.each holds its place over a removal, so a body that
        # removes the current item never skips the next. The var is namespaced by indent so nested
        # actor loops don't collide and can't clash with a kid's variable.
        raw = params.get("tag", "")
        tag = _render_value(raw, {"name": "tag", "type": SLOT_TEXT}, ctx)
        avar = _local_name(ctx, raw, "thing")
        lines.append(pad + "for " + avar + " in world.each(" + tag + "):")
        prev = ctx.actor_var, ctx.frail
        ctx.actor_var = avar
        ctx.frail = yield from _timed_in(children, ctx.timed)
        yield from _emit_loop_body(children, ctx, indent + 1, lines, avar)
        ctx.actor_var, ctx.frail = prev
        return

    raise BlockError("unknown c-block emitter: " + str(emit))


def _emit_if(block, ctx, indent, lines, word):
    """An if (`word` "if"), or an if-else, whose else holding one if (not
    a timeline) or one if-else is its `elif`, as far as they go."""
    pad = _INDENT * indent
    params = block.get("p", {}) or {}
    cond = _cond_lines(params.get("cond", 0), ctx, len(pad) + len(word) + 1,
                       len(pad) + 2 * len(_INDENT))
    cond[0] = pad + word + " " + cond[0]
    cond[-1] += ":"
    lines += cond
    if_body, else_body, seen_else = [], [], False
    for c in block.get("c", []) or []:
        if c.get("t") == ELSE_MARKER:
            seen_else = True
            continue
        (else_body if seen_else else if_body).append(c)
    yield from _emit_body(if_body, ctx, indent + 1, lines)
    d = CATALOG.get(block.get("t")) or {}
    if d.get("emit") != "if_else":
        return
    if len(else_body) == 1:
        e = else_body[0]
        emit = (CATALOG.get(e.get("t")) or {}).get("emit")
        if emit == "if_else" or (emit == "if" and not _timeline(e.get("c", []) or [])):
            yield from _emit_if(e, ctx, indent, lines, "elif")
            return
    lines.append(pad + "else:")
    yield from _emit_body(else_body, ctx, indent + 1, lines)


def _cond_lines(value, ctx, col, cont):
    """A condition that starts at column `col` as its lines: one where it
    fits `_COLUMNS`, else an and/or chain broken before each operator,
    in parentheses, each later operand at column `cont` (`_chain_lines`)."""
    code = _render_expr(value, ctx)
    if col + len(code) < _COLUMNS or not _is_chain(value):
        return [code]
    return _chain_lines(value, ctx, col, cont)


def _is_chain(value):
    """An and/or chain, or `not` of one: what `_chain_lines` breaks."""
    if not isinstance(value, dict):
        return False
    if value.get("t") == "op_not":
        value = (value.get("p", {}) or {}).get("a")
    return isinstance(value, dict) and value.get("t") in _CHAINS


def _operands(value, tid, out):
    """The operands of an and (or) chain `value`, flat: the same operator's
    pairings evaluate alike (`_fill_slots`)."""
    p = value.get("p", {}) or {}
    for name in ("a", "b"):
        v = p.get(name, 0)
        if isinstance(v, dict) and v.get("t") == tid:
            _operands(v, tid, out)
        else:
            out.append(v)
    return out


def _chain_lines(value, ctx, col, cont):
    """An and/or chain as lines: "(" and its first operand at column `col`,
    then each other operand on a line of its own at column `cont`, its
    operator first, and ")" after the last. An operand that is a chain too
    long for its line breaks the same way, inside its own parentheses, its
    later operands under its first."""
    tid = value["t"]
    if tid == "op_not":
        sub = _chain_lines(value["p"]["a"], ctx, col + 4, col + 5)
        sub[0] = "not " + sub[0]
        return sub
    word = "and " if tid == "op_and" else "or "
    out = []
    for i, v in enumerate(_operands(value, tid, [])):
        head = "(" if i == 0 else word
        at = (col if i == 0 else cont) + len(head)
        code = _render_expr(v, ctx, 3)
        if at + len(code) < _COLUMNS or not _is_chain(v):
            sub = [code]
        else:
            sub = _chain_lines(v, ctx, at, at + 1)
        sub[0] = head + sub[0] if i == 0 else " " * cont + head + sub[0]
        out += sub
    out[-1] += ")"
    return out


def _emit_call(block, ctx, pad, lines):
    """Emit a custom-block CALL (#48): `name(arg0, arg1, ...)`.

    Degrades to `pass` (matching the stray-break philosophy) when the call can't be
    emitted safely:
      * the target proc doesn't exist (a call to a deleted definition), or
      * emitting it would create a call CYCLE -- a direct self-call or mutual
        recursion. A synchronous frame loop can't recurse unbounded, so the
        cycle-closing call becomes a no-op instead of a hang (the documented guard).
    Args render positionally to the proc's CURRENT parameter count: extra stored args
    are ignored and missing ones default to 0, so a call stays valid even after its
    proc gains or loses a parameter."""
    pinfo = ctx.pinfo
    name = proc_name(block)
    if pinfo is None or name not in pinfo.names:
        lines.append(pad + "pass")               # unknown / deleted proc -> no-op
        return
    if _call_would_recurse(ctx, name):
        lines.append(pad + "pass")               # direct or mutual recursion -> no-op
        return
    nparams = len(pinfo.params.get(name, []))
    args = call_args(block)
    parts = []
    for i in range(nparams):
        val = args[i] if i < len(args) else 0
        code = _render_expr(val, ctx)
        parts.append("bool(" + code + ")" if _is_thing(val) else code)
    call = name + "(" + ", ".join(parts) + ")"
    # a custom block that waits is a generator: its caller (a thread) runs it
    lines.append(pad + ("yield from " + call if name in ctx.timed else call))


def _call_would_recurse(ctx, target):
    """True if a call to `target` from the proc currently compiling would close a
    call cycle (direct self-call, or mutual recursion where `target` can reach back
    to the caller). Lifecycle scripts (current_proc is None) never recurse."""
    cur = ctx.current_proc
    if cur is None or ctx.pinfo is None:
        return False
    if target == cur:
        return True
    return cur in ctx.pinfo.reach.get(target, ())


# The helpers a generated cart calls, each emitted once and only where the
# code calls it (`_HELPERS`), after the program, under one heading: the
# program reads first. They are the blocks' library, so each name starts
# with `_` (a kid's names never do: `_local_name`), and each line fits
# `_COLUMNS`. (name, its text, the helpers it calls.)
_HELPER_IMAGE = (
    "def _image(name, x, y):\n"
    "    # a picture from the cart's images\n"
    "    im = image(name)\n"
    "    if im is not None:\n"
    "        spr(im, x, y)\n"
)
_HELPER_TOUCHED = (
    "def _touched():\n"
    "    t = touch()\n"
    "    return bool(t) and t[2]\n"
)
# tap position readers: the x / y of the pointer this frame, or -100 (well off the
# 320x240 screen) when there's no pointer -- so a hit-test against a target never
# matches when nothing is touched.
_HELPER_TOUCH_X = (
    "def _touch_x():\n"
    "    t = touch()\n"
    "    return t[0] if t else -100\n"
)
_HELPER_TOUCH_Y = (
    "def _touch_y():\n"
    "    t = touch()\n"
    "    return t[1] if t else -100\n"
)
# What a kind's actors keep between frames, by the helper that keeps it: the
# fields the program's kinds declare (`_kinds`), each a name a kid's never has.
# `mem` is a dict of its own for each actor, made as it is first needed: its
# timelines' places and its threads.
_HELPER_MEM = (
    "def _mem(a):\n"
    "    # what the scripts keep on a\n"
    "    d = a.mem\n"
    "    if d is None:\n"
    "        d = a.mem = {}\n"
    "    return d\n"
)
_KEEPS = {
    "_mem": (("mem", "None"),),
    "_bump": (("bumps", "None"),),
    "_gbump": (("ground", "False"),),
    "_home": (("home", "None"), ("way", "None")),
    "_move": (("way", "None"),),
}
# "bumps TAG?": true on the frame the actor STARTS touching one of TAG, so a
# rule on it fires once a touch. Each actor keeps its last answer for each tag
# (a dict made once an actor, a key once a tag: no frame allocates).
# A touch is two 8px boxes overlapping, or meeting edge to edge where either
# thing is solid: the hero never overlaps a solid thing, it lands on it or
# walks into it (docs/junior_learning_2026-12.md §2.2).
_HELPER_BUMP = (
    "def _bump(a, tag):\n"
    "    # true as a starts touching a tag\n"
    "    t = touching(a, tag) is not None\n"
    "    d = a.bumps\n"
    "    if d is None:\n"
    "        d = a.bumps = {}\n"
    "    was = d.get(tag, False)\n"
    "    d[tag] = t\n"
    "    return t and not was\n"
)
# "touching TAG?" in a program with solid things: boxes that overlap, where
# the world's own `touching` counts a solid thing's edge too.
_HELPER_OVER = (
    "def _over(a, tag):\n"
    "    # a's box overlaps a thing's of tag\n"
    "    for o in world.each(tag):\n"
    "        if (o != a and a.x < o.x + 8 and o.x < a.x + 8\n"
    "                and a.y < o.y + 8 and o.y < a.y + 8):\n"
    "            return True\n"
    "    return False\n"
)
# "move WAY speed N" (§5): the thing goes its own way (its tile's until it
# first turns), N half-pixels a frame, and turns round instead of going into
# Ground, a solid thing of another kind or past its level's edges (the
# screen-sized region of the world it stands in): things of one kind move
# together. The world moves it, so a solid one carries what stands on it and
# pushes what it walks into, and turns round where that can go no further.
_HELPER_MOVE = (
    "_WAYS = {'right': (1, 0), 'left': (-1, 0),\n"
    "         'up': (0, -1), 'down': (0, 1)}\n"
    "_BACK = {'right': 'left', 'left': 'right',\n"
    "         'up': 'down', 'down': 'up'}\n"
    "\n"
    "def _move(a, way, n):\n"
    "    # a goes its way, n half-pixels a\n"
    "    # frame, and turns at what stops it\n"
    "    if not a.live or way not in _WAYS:\n"
    "        return\n"
    "    w = a.way or way\n"
    "    dx, dy = _WAYS[w]\n"
    "    x = a.x\n"
    "    y = a.y\n"
    "    nx = x + dx * n / 2\n"
    "    ny = y + dy * n / 2\n"
    "    lx = (x + 4) // W * W\n"
    "    ly = (y + 4) // H * H\n"
    "    # the corners it leads with\n"
    "    ex = nx + 4 + dx * 3.9\n"
    "    ey = ny + 4 + dy * 3.9\n"
    "    t = a.tag\n"
    "    if not (nx < lx or nx > lx + W - 8\n"
    "            or ny < ly or ny > ly + H - 8\n"
    "            or world.solid(ex - dy * 3, ey - dx * 3, t)\n"
    "            or world.solid(ex + dy * 3, ey + dx * 3, t)):\n"
    "        move_actor(a, nx - x, ny - y)\n"
    "    if a.x == x and a.y == y:\n"
    "        w = _BACK[w]\n"
    "    a.way = w\n"
)
# Editor Junior's timelines (_emit_timeline): a strip's place, [running,
# part, when its wait ends in time()'s milliseconds], in its actor's `_mem`
# or in _TLS.
_HELPER_TL = (
    "_TLS = {}\n"
    "\n"
    "def _tl(a, k, c):\n"
    "    # the part of timeline k due now\n"
    "    d = _TLS\n"
    "    if a is not None:\n"
    "        d = _mem(a)\n"
    "    t = d.get(k)\n"
    "    if t is None or not t[0]:\n"
    "        if not c:\n"
    "            return -1\n"
    "        t = d[k] = [1, 0, 0]\n"
    "    if t[2] and time() < t[2]:\n"
    "        return -1\n"
    "    t[2] = 0\n"
    "    return t[1]\n"
    "\n"
    "def _tl_next(a, k, n):\n"
    "    # the next part, n half-seconds on\n"
    "    d = _TLS\n"
    "    if a is not None:\n"
    "        d = _mem(a)\n"
    "    t = d[k]\n"
    "    t[1] = t[1] + 1\n"
    "    t[2] = time() + n * 500\n"
    "\n"
    "def _tl_end(a, k, again):\n"
    "    d = _TLS\n"
    "    if a is not None:\n"
    "        d = _mem(a)\n"
    "    t = d[k]\n"
    "    t[0] = again\n"
    "    t[1] = 0\n"
    "    t[2] = 0\n"
)

# Editor Junior's counter (docs/junior_learning_2026-12.md §2.4): sheet tile
# s and the number beside it, shadowed, or the tile once for each (ten at
# most, 9 px apart).
_HELPER_COUNTER = (
    "def _counter(v, s, x, y, how):\n"
    "    # tile s and number v, or tile s\n"
    "    # once for each (ten at most)\n"
    "    if how == 'each':\n"
    "        n = int(max(0, min(v, 10)))\n"
    "        for i in range(n):\n"
    "            spr(s, x + i * 9, y)\n"
    "        return\n"
    "    spr(s, x, y)\n"
    "    shadow = col('dark_blue')\n"
    "    white = col('white')\n"
    "    print(v, x + 11, y + 2, shadow)\n"
    "    print(v, x + 10, y + 1, white)\n"
)
# "counter reaches n": true on the frame the counter becomes n, once for the
# rule: its last answer is kept under the rule's own key, so the things of a
# kind running one rule see the edge once between them.
_HELPER_REACH = (
    "_RCH = {}\n"
    "\n"
    "def _reach(k, v, n):\n"
    "    # true as v becomes n (rule k's)\n"
    "    w = _RCH.get(k)\n"
    "    _RCH[k] = v\n"
    "    if v != n or w is None:\n"
    "        return False\n"
    "    return w != n\n"
)
# Editor Junior's "bumps the ground": the edge of a Ground cell at any side
# of the actor's 8-pixel box, kept on the actor. The eight points are one
# tuple of the module's, so a call makes none.
_HELPER_GBUMP = (
    "_EDGE = ((-1, 1), (-1, 6), (8, 1), (8, 6),\n"
    "         (1, -1), (6, -1), (1, 8), (6, 8))\n"
    "\n"
    "def _gbump(a):\n"
    "    # true as a starts touching Ground\n"
    "    x = a.x\n"
    "    y = a.y\n"
    "    t = False\n"
    "    for p in _EDGE:\n"
    "        cx = int(x + p[0]) // 8\n"
    "        cy = int(y + p[1]) // 8\n"
    "        if fget(mget(cx, cy), 0):\n"
    "            t = True\n"
    "            break\n"
    "    was = a.ground\n"
    "    a.ground = t\n"
    "    return t and not was\n"
)

# Editor Junior's "back to start": the scene's place of each live actor of a
# kind, noted the first time one of them goes back (the nth of a kind the
# scene's nth), then the actor put there, its move's way forgotten.
_HELPER_HOME = (
    "def _home(a):\n"
    "    # a back where the level put it\n"
    "    if a.home is None:\n"
    "        rows = []\n"
    "        for r in scene():\n"
    "            if r.tag == a.tag:\n"
    "                rows.append(r)\n"
    "        k = 0\n"
    "        for b in world.each(a.tag):\n"
    "            if k < len(rows) and b.home is None:\n"
    "                b.home = (rows[k].x, rows[k].y)\n"
    "            k += 1\n"
    "    if a.home is not None:\n"
    "        a.x = a.home[0]\n"
    "        a.y = a.home[1]\n"
    "    a.way = None\n"
)
# List helpers (#48). 1-based indexing (kid-friendly, Scratch-style) and bounds-safe
# so a bad index never crashes the cart: get returns 0, remove/set ignore it.
_HELPER_LGET = (
    "def _lget(_lst, _i):\n"
    "    _i = int(_i) - 1\n"
    "    if 0 <= _i < len(_lst):\n"
    "        return _lst[_i]\n"
    "    return 0\n"
)
_HELPER_LREMOVE = (
    "def _lremove(_lst, _i):\n"
    "    _i = int(_i) - 1\n"
    "    if 0 <= _i < len(_lst):\n"
    "        del _lst[_i]\n"
)
_HELPER_LSET = (
    "def _lset(_lst, _i, _v):\n"
    "    _i = int(_i) - 1\n"
    "    if 0 <= _i < len(_lst):\n"
    "        _lst[_i] = _v\n"
)
# "letter N of text" -- 1-based, returns "" when out of range (kid-safe).
_HELPER_LETTER = (
    "def _letter(_s, _n):\n"
    "    _s = str(_s)\n"
    "    _n = int(_n) - 1\n"
    "    if 0 <= _n < len(_s):\n"
    "        return _s[_n]\n"
    "    return \"\"\n"
)
# "move by" and "go to" put an actor at whole pixels.
_HELPER_BY = (
    "def _by(a, dx, dy):\n"
    "    a.x = int(a.x + dx)\n"
    "    a.y = int(a.y + dy)\n"
)
_HELPER_GOTO = (
    "def _goto(a, x, y):\n"
    "    a.x = int(x)\n"
    "    a.y = int(y)\n"
)
# "go to scene": a name no scene has changes nothing.
_HELPER_SCENE = (
    "def _scene(name):\n"
    "    # the level of that name, if any\n"
    "    try:\n"
    "        load_scene(name)\n"
    "    except ValueError:\n"
    "        pass\n"
)
# "pull me down N" and "jump N pixels high": 5 is the pull a platform game is
# played at. A thing rises on six tenths of its pull, so a jump hangs a little
# and lands firmly, and falls at 180 pixels a second at most. A jump is that
# high at a pull of 5, higher at a lower one.
_HELPER_PULL = (
    "def _pull(a, n):\n"
    "    # the pull on a, 5 the usual one\n"
    "    up = a.vy < 0\n"
    "    a.gravity = n * (108 if up else 180)\n"
    "    if a.vy > 180:\n"
    "        a.vy = 180\n"
)
_HELPER_JUMP = (
    "def _jump(a, n):\n"
    "    # up n pixels where the pull is 5\n"
    "    a.vy = -((1080 * max(n, 0)) ** 0.5)\n"
)
# "touching edge?" -- the current actor's 8px box past any edge of the cart's
# canvas (`W` x `H`, its manifest's size; Scratch sensing).
_HELPER_ATEDGE = (
    "def _atedge(a):\n"
    "    return a.x < 0 or a.x > W - 8 or a.y < 0 or a.y > H - 8\n"
)
# "when I'm tapped" (on_tap): true on the frame the pointer taps INSIDE the box
# draw_scene paints the actor in (8px times its whole size multiple).
_HELPER_TAPHIT = (
    "def _taphit(a):\n"
    "    # true as a tap lands on a\n"
    "    t = touch()\n"
    "    if not t or not t[2]:\n"
    "        return False\n"
    "    s = 8 * max(1, a.size // 100)\n"
    "    x = t[0]\n"
    "    y = t[1]\n"
    "    return a.x <= x < a.x + s and a.y <= y < a.y + s\n"
)

# Direction / steps (Scratch's default motion): the actor's `turn` (90 = right,
# 0 = up). _movesteps uses `math`, imported into the header when it is emitted.
_HELPER_MOVESTEPS = (
    "def _movesteps(a, n):\n"
    "    # a goes n steps the way it points\n"
    "    r = math.radians(a.turn)\n"
    "    a.x = a.x + int(round(n * math.sin(r)))\n"
    "    a.y = a.y - int(round(n * math.cos(r)))\n"
)
_HELPER_BOUNCE = (
    "def _bounce(a):\n"
    "    # a turns back from the screen's edge\n"
    "    d = a.turn\n"
    "    if a.x <= 0 or a.x >= W - 8:\n"
    "        d = (360 - d) % 360\n"
    "        a.x = 1 if a.x <= 0 else W - 9\n"
    "    if a.y <= 0 or a.y >= H - 8:\n"
    "        d = (180 - d) % 360\n"
    "        a.y = 1 if a.y <= 0 else H - 9\n"
    "    a.turn = d\n"
)
# Every helper in the order a cart lists them: (the names whose call in the
# code wants it, its text, the helpers it calls).
_HELPERS = (
    (("_image",), _HELPER_IMAGE, ()),
    (("_touched",), _HELPER_TOUCHED, ()),
    (("_touch_x",), _HELPER_TOUCH_X, ()),
    (("_touch_y",), _HELPER_TOUCH_Y, ()),
    (("_move",), _HELPER_MOVE, ()),
    (("_bump",), _HELPER_BUMP, ()),
    (("_over",), _HELPER_OVER, ()),
    (("_gbump",), _HELPER_GBUMP, ()),
    (("_home",), _HELPER_HOME, ()),
    (("_by",), _HELPER_BY, ()),
    (("_goto",), _HELPER_GOTO, ()),
    (("_scene",), _HELPER_SCENE, ()),
    (("_tl", "_tl_next", "_tl_end"), _HELPER_TL, ("_mem",)),
    (("_mem",), _HELPER_MEM, ()),
    (("_counter",), _HELPER_COUNTER, ()),
    (("_reach",), _HELPER_REACH, ()),
    (("_lget",), _HELPER_LGET, ()),
    (("_lremove",), _HELPER_LREMOVE, ()),
    (("_lset",), _HELPER_LSET, ()),
    (("_letter",), _HELPER_LETTER, ()),
    (("_pull",), _HELPER_PULL, ()),
    (("_jump",), _HELPER_JUMP, ()),
    (("_atedge",), _HELPER_ATEDGE, ()),
    (("_taphit",), _HELPER_TAPHIT, ()),
    (("_movesteps",), _HELPER_MOVESTEPS, ()),
    (("_bounce",), _HELPER_BOUNCE, ()),
)


def _calls(code, name):
    """Whether one of the texts `code` calls `name` (not a longer name ending
    in it)."""
    call = name + "("
    for text in code:
        i = text.find(call)
        while i >= 0:
            c = text[i - 1] if i else " "
            if not (c.isalpha() or c.isdigit() or c in "_."):
                return True
            i = text.find(call, i + 1)
    return False


def _helpers_for(code):
    """`yield from` it: the helpers' texts the texts `code` call, each once, in `_HELPERS`' order, with
    the helpers they call: what a cart's code needs and nothing more. A
    scan of the made text for each name's call, so no tree walk."""
    want = set()
    for names, _text, _deps in _HELPERS:
        for nm in names:
            if _calls(code, nm):
                want.add(names[0])
        yield
    more = True
    while more:
        more = False
        for names, _text, deps in _HELPERS:
            if names[0] in want:
                for dp in deps:
                    if dp not in want:
                        want.add(dp)
                        more = True
    return [text for names, text, _deps in _HELPERS if names[0] in want]


def _hat_guard_expr(hat, actor_var):
    """The `if <guard>:` expression for a CONDITIONAL event hat (Scratch's non-
    lifecycle events), or None for a plain lifecycle hat: a tap, which is no event
    of the world's. The Stage has no picture to tap."""
    if hat.get("t") == "on_tap":
        return "_taphit(" + actor_var + ")" if actor_var else "False"
    return None


def _event_line(hat, who):
    """The line above the function of a hat that is an event of the world's
    (`who`: a tag, or None for the Stage), or None for any other hat."""
    p = hat.get("p", {}) or {}
    if hat.get("t") == "on_key":
        event, what = "press", str(p.get("key", "a"))
    elif hat.get("t") == "on_receive":
        event, what = "receive", _message(p.get("msg", ""))
    else:
        return None
    return "@on(%s, \"%s\", %s)" % ("stage" if who is None else _render_text_literal(who), event,
                                  _render_text_literal(what))


def _uses_any(trees, needles):
    for n in needles:
        if _uses(trees, n):
            return True
    return False


WALK_STEP = 24                  # blocks a step of a walk


def whole(steps):
    """The value of a generator's steps, taken in one go."""
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def walked(roots, visit):
    """Call `visit(node)` on every block dict under `roots`, pre-order, a few a
    step: `yield from` it.

    THE tree walk -- every schema container lives here and nowhere else, so a new
    one reaches the compiler's scans and the editor's renamers together. Goes into
    list-valued params (a call's positional args, #48), expression params ("p") and
    child bodies ("c"). p-before-c is arbitrary: visitors act on the node they are
    given, so the order is not observable (differentially checked, see
    tests/test_block_walk.py)."""
    todo = [r for r in roots]
    todo.reverse()
    n = 0
    while todo:
        node = todo.pop()
        if isinstance(node, dict):
            visit(node)
            kids = [v for v in (node.get("p", {}) or {}).values() if isinstance(v, (dict, list))]
            kids += node.get("c", []) or []
            n += 1
            if n % WALK_STEP == 0:
                yield
        elif isinstance(node, list):
            kids = [v for v in node]
        else:
            continue
        kids.reverse()
        todo += kids


def walk_tree(roots, visit):
    """`walked` in one go."""
    whole(walked(roots, visit))


def all_roots(program, procs=None, objects=None):
    """Every tree-walk root: global scripts + proc defs + every object's hats (#85/#93).

    `procs`/`objects` default to the raw program lists -- the live editor must never
    raise or drop mid-edit. The compiler passes its VALIDATED collections instead
    (collect_procs raises on a bad name, collect_objects drops untagged entries)."""
    roots = list(program.get("scripts", []) or [])
    roots += list(program.get("procs", []) or []) if procs is None else list(procs)
    for o in ((program.get("objects", []) or []) if objects is None else objects):
        roots += list(o.get("scripts", []) or [])
    return roots


def _uses(trees, needle):
    """True if any block tree in `trees` contains a block whose type id == needle."""
    found = [False]

    def visit(node):
        if node.get("t") == needle:
            found[0] = True

    walk_tree(trees, visit)
    return found[0]


def _types_in(trees):
    """`yield from` it: the block type ids `trees` hold, every one, in one walk: what the
    compiler asks of a program feature by feature (`_uses` walks the trees
    for one)."""
    out = set()

    def visit(node):
        out.add(node.get("t"))

    yield from walked(trees, visit)
    return out


def _any_in(used, needles):
    for n in needles:
        if n in used:
            return True
    return False


def _counter_starts(trees):
    """`yield from` it: var -> the start of its first counter block in `trees` (a number)."""
    out = {}

    def visit(node):
        if node.get("t") == "counter":
            p = node.get("p") or {}
            v, n = p.get("var"), p.get("start", 0)
            if isinstance(v, str) and v not in out and _is_number(n):
                out[v] = n

    yield from walked(trees, visit)
    return out


def collect_vars(program):
    """The declared variable names, de-duplicated and order-preserving. Names are
    validated to be safe Python identifiers (the editor enforces this; we guard so
    a hand-edited blocks.json can't inject code through a variable slot)."""
    out = []
    seen = {}
    for raw in program.get("vars", []) or []:
        name = str(raw)
        if not _is_identifier(name):
            raise BlockError("bad variable name: " + name)
        if name not in seen:
            seen[name] = True
            out.append(name)
    return out


def collect_lists(program, known_vars=None):
    """The declared list names (#48), de-duplicated and order-preserving, each a safe
    Python identifier. A list and a variable can't share a name (both are globals).
    `known_vars`: `collect_vars`' of it, where the caller has them."""
    var_set = set(collect_vars(program) if known_vars is None else known_vars)
    out = []
    seen = {}
    for raw in program.get("lists", []) or []:
        name = str(raw)
        if not _is_identifier(name):
            raise BlockError("bad list name: " + name)
        if name in var_set:
            raise BlockError("list name clashes with a variable: " + name)
        if name not in seen:
            seen[name] = True
            out.append(name)
    return out


_KEYWORDS = {
    "False", "None", "True", "and", "as", "assert", "break", "class", "continue",
    "def", "del", "elif", "else", "except", "finally", "for", "from", "global",
    "if", "import", "in", "is", "lambda", "nonlocal", "not", "or", "pass", "raise",
    "return", "try", "while", "with", "yield",
}

# Names a custom block (#48) may NOT take: a proc compiles to `def <name>(...)`, so
# a name that collides with a cart-API verb (the make_api namespace), a builtin the
# generated code calls, a compiler helper, or a lifecycle function would SHADOW it
# and break the cart. The editor gates proc names through this too, so a BlockError
# here only ever fires on a hand-corrupted blocks.json.
_RESERVED_NAMES = set(_CART_VERBS) | set(_RESERVED_VERBS) | set(_WORLD_VERBS) | {
    # (The cart API verbs are DERIVED, from runtime/run/cart_verbs.CART_VERBS --
    # they used to be retyped here under a comment reading "keep in sync if
    # that grows", and by 2026-08-15 the copy was missing sspr/tline/tri/trib/
    # view/players. That is not cosmetic: a proc compiles to
    # `def <name>(...)`, so a kid who named a custom block `tri` shadowed the
    # verb and silently broke every triangle their cart drew.)
    # builtins the generated code relies on
    "int", "range", "len", "str", "min", "max", "abs", "round", "bool",
    # lifecycle functions + the compiler's own helpers (all `_`-prefixed)
    "_init", "_update", "_draw", "_g",
    "_WAYS", "_BACK", "_TLS", "_RCH", "_EDGE",
} | set(nm for names, _t, _d in _HELPERS for nm in names)


def is_reserved_name(name):
    """True if `name` is a reserved verb/builtin/helper a custom block can't reuse."""
    return name in _RESERVED_NAMES


class _ProcInfo:
    """Compiled facts about a program's custom blocks (#48), built once per compile:
    the set of proc names, each proc's parameter list, and the call-graph
    reachability the recursion guard consults (reach[a] = every proc transitively
    callable starting from a)."""

    def __init__(self, names, params, reach):
        self.names = names          # set of proc names
        self.params = params        # name -> [param, ...]
        self.reach = reach          # name -> set of transitively-reachable proc names


def collect_procs(program, known_vars=None, known_lists=None):
    """The declared custom blocks (#48) as a list of proc_def blocks, validated.

    Each proc becomes a top-level `def name(params):`, so names/params are held to
    the same identifier + collision discipline as variables/lists (a hand-edited
    blocks.json can't inject code or shadow the cart API through them):
      * name is a safe identifier, not a reserved verb/builtin/helper, unique among
        procs, and doesn't clash with a declared variable or list (all module-level),
      * each parameter is a safe identifier, unique within that proc, and not reserved.
    Returns [] for a pre-#48 program with no "procs" key (back-compat).
    `known_vars`, `known_lists`: as `collect_lists` takes them."""
    var_set = set(collect_vars(program) if known_vars is None else known_vars)
    list_set = set(collect_lists(program, known_vars) if known_lists is None else known_lists)
    out = []
    seen = {}
    for pd in program.get("procs", []) or []:
        if not isinstance(pd, dict) or pd.get("t") != PROC_DEF:
            raise BlockError("not a custom-block definition")
        name = proc_name(pd)
        if not _is_identifier(name):
            raise BlockError("bad custom-block name: " + name)
        if is_reserved_name(name):
            raise BlockError("custom-block name is reserved: " + name)
        if name in seen:
            raise BlockError("duplicate custom-block name: " + name)
        if name in var_set or name in list_set:
            raise BlockError("custom-block name clashes with a variable/list: " + name)
        pseen = {}
        for raw in proc_params(pd):
            pn = str(raw)
            if not _is_identifier(pn):
                raise BlockError("bad parameter name: " + pn)
            if is_reserved_name(pn):
                raise BlockError("parameter name is reserved: " + pn)
            if pn in pseen:
                raise BlockError("duplicate parameter name: " + pn)
            pseen[pn] = True
        seen[name] = True
        out.append(pd)
    return out


def _proc_info(procs):
    """`yield from` it: the _ProcInfo (names / params / call-graph reachability) for `procs`."""
    names = set(proc_name(pd) for pd in procs)
    params = {}
    edges = {}
    for pd in procs:
        nm = proc_name(pd)
        params[nm] = proc_params(pd)
        edges[nm] = yield from _calls_in(pd.get("c", []) or [], names)
    reach = {}
    for nm in names:
        reach[nm] = _reachable_from(nm, edges)
    return _ProcInfo(names, params, reach)


# -- per-object scripts (#85/#93): a SCENE object's own scripts, run per live actor --
# Mirrors the #48 procs pattern: an OPTIONAL program["objects"] list, read via
# `.get(...) or []` so a pre-per-object program has no key -> [] -> the compiler emits
# nothing extra -> byte-identical output (and existing carts never spuriously graduate).
# Each entry is {"tag": <scene tag str>, "scripts": [on_start/on_update/on_draw hats]};
# compile_blocks makes each non-empty hat body a function of its own, `update_star(star)`,
# its lifecycle function calling it in `for star in world.each("star"):`.

def collect_objects(program):
    """The validated per-object script list from program["objects"] (#85/#93). Each
    entry is {"tag": str, "scripts": [hat,...]}. Skips entries with a blank tag, no
    scripts or no block in them (but one that names its picture) and de-dups tags (first wins), so a tag compiles to exactly one actor
    loop per lifecycle. Never raises -- a malformed entry is dropped (the runtime-
    facing "a stray block never breaks the cart" discipline)."""
    raw = program.get("objects", []) or []
    out = []
    seen = {}
    for o in raw:
        if not isinstance(o, dict):
            continue
        tag = str(o.get("tag", "")).strip()
        if not tag or tag in seen:
            continue
        scripts = o.get("scripts", []) or []
        if not isinstance(scripts, list) or "tile" not in o and not object_has_content(o):
            continue
        seen[tag] = True
        out.append({"tag": tag, "scripts": scripts})
    return out


def object_has_content(obj):
    """True iff an object entry carries at least one non-empty hat body -- the test
    used to prune 'selected but never programmed' objects before save/compile."""
    for h in (obj.get("scripts", []) or []):
        if h.get("c"):
            return True
    return False


def object_kept(obj):
    """Whether a save keeps an object entry: one with a block, with the picture of
    a kind of Junior's that stands on no level (`tile`), or with a rule of Junior's
    that has no action yet (a hat's `row`). The last two compile to nothing."""
    if "tile" in obj or object_has_content(obj):
        return True
    for h in obj.get("scripts") or ():
        if (h.get("p") or {}).get("row"):
            return True
    return False


def prune_empty_objects(program):
    """`program`, or a shallow copy of it with all-empty object entries dropped (a
    scene object the kid selected but never gave a block, `object_kept`). Keeps
    blocks.json clean. Leaves the input
    untouched (the live editor keeps the entry so the kid can still add to it)."""
    objs = program.get("objects")
    if not objs:
        return program
    kept = [o for o in objs if object_kept(o)]
    if len(kept) == len(objs):
        return program
    out = dict(program)
    if kept:
        out["objects"] = kept
    else:
        out.pop("objects", None)
    return out


def _calls_in(body, names):
    """`yield from` it: the set of proc names this body (a statement/expr tree) directly calls."""
    out = set()

    def visit(node):
        if node.get("t") == CALL:
            tgt = proc_name(node)
            if tgt in names:
                out.add(tgt)

    yield from walked(body, visit)
    return out


def _reachable_from(start, edges):
    """Every proc name transitively reachable by following call edges from `start`
    (NOT including `start` unless a cycle leads back to it)."""
    reach = set()
    stack = list(edges.get(start, ()))
    while stack:
        nm = stack.pop()
        if nm in reach:
            continue
        reach.add(nm)
        for nxt in edges.get(nm, ()):
            if nxt not in reach:
                stack.append(nxt)
    return reach


def _is_identifier(name):
    if not name:
        return False
    if name in _KEYWORDS:
        return False
    first = name[0]
    if not (first.isalpha() or first == "_"):
        return False
    for ch in name[1:]:
        if not (ch.isalpha() or ch.isdigit() or ch == "_"):
            return False
    return True


def sanitize_var_name(raw):
    """Coerce a kid's free-typed text into a SAFE Python identifier for a variable
    name (MicroPython-safe, no regex): keep letters/digits/underscore, turn spaces
    and other characters into underscores, prefix an underscore if it starts with a
    digit, and avoid clashing with a keyword. Returns "" if nothing usable remains
    (the caller then falls back to a generated default)."""
    out = ""
    for ch in str(raw).strip():
        if ch.isalpha() or ch.isdigit() or ch == "_":
            out += ch
        elif ch == " " or ch == "-":
            out += "_"
        # anything else (quotes, parens, punctuation) is dropped
    if not out:
        return ""
    if out[0].isdigit():
        out = "_" + out
    if out in _KEYWORDS:
        out = out + "_"
    return out


def unique_var_name(existing, base="var"):
    """A variable name not already in `existing`: `base`, else base2, base3, ...
    Used to seed a freshly-created variable with a sensible default the kid can
    then rename."""
    existing = set(existing or [])
    base = sanitize_var_name(base) or "var"
    if base not in existing:
        return base
    i = 2
    while (base + str(i)) in existing:
        i += 1
    return base + str(i)


def parse_number_literal(raw, default=0):
    """Coerce a kid's free-typed text into a STORED numeric literal (int or float)
    for a number / expr-literal slot. The block editor types into a text buffer; on
    commit it runs that buffer through here so a slot ALWAYS holds a real number, not
    a string -- which the compiler then emits bare (`5`), never as code. Accepts a
    leading '-' and at most one '.', drops every other character (so a slot can never
    inject code), and falls back to `default` when nothing numeric remains.

    MicroPython-safe (no regex). '-3' -> -3, '4.5' -> 4.5, '1.2.3' -> 1.23 (the
    second '.' is dropped, its digits kept), 'x9' -> 9, '' / '-' / '.' -> default."""
    s = str(raw).strip()
    neg = False
    if s[:1] == "-":
        neg = True
        s = s[1:]
    digits = ""
    seen_dot = False
    for ch in s:
        if ch.isdigit():
            digits += ch
        elif ch == "." and not seen_dot:
            seen_dot = True
            digits += "."
        # everything else (letters, a second dot, punctuation) is dropped
    # nothing usable (empty, or just a "."): keep the caller's default
    if not digits or digits == ".":
        return default
    if "." in digits:
        try:
            val = float(digits)
        except (TypeError, ValueError):
            return default
    else:
        try:
            val = int(digits)
        except (TypeError, ValueError):
            return default
    return -val if neg else val


def is_literal_value(value):
    """True if an expr-slot value is a typed LITERAL (number/string/None) rather
    than a nested reporter block (a dict). The editor uses this to decide whether a
    slot is currently editable-as-text or holds a block."""
    return not isinstance(value, dict)


def _timed_in(body, timed):
    """`yield from` it: True if statement list `body` lets frames pass: it holds a
    block of _TIMED or calls a custom block of `timed`."""
    found = [False]

    def visit(node):
        t = node.get("t")
        if t in _TIMED or (t == CALL and proc_name(node) in timed):
            found[0] = True

    yield from walked(body, visit)
    return found[0]


def _is_timed(body, timed):
    return whole(_timed_in(body, timed))


def _timed_procs(procs):
    """`yield from` it: the custom blocks that let frames pass, a call of one included."""
    timed = set()
    more = True
    while more:
        more = False
        for pd in procs:
            nm = proc_name(pd)
            if nm not in timed and (yield from _timed_in(pd.get("c", []) or [], timed)):
                timed.add(nm)
                more = True
    return timed


def _generator(body_lines):
    """`body_lines` made a generator's even where nothing in them yields (a
    timed call the recursion guard made `pass`)."""
    if not any("yield" in ln for ln in body_lines):
        body_lines.append(_INDENT + "if False:")
        body_lines.append(_INDENT * 2 + "yield 1")


def _thread_start(g, k, actor, guard, pad, out):
    """The lines that start thread `k` where none runs (and `guard` holds)
    and step it a frame: `g` its generator's name, `actor` its actor's or
    None for the program's own."""
    out.append(pad + "if " + g + " is None" + (" and " + guard if guard else "") + ":")
    _thread_run(g, k, actor, pad + _INDENT, out)
    _thread_step(g, k, actor, pad, out)


def _thread_run(g, k, actor, pad, out):
    run = "_t%d(%s)" % (k, actor or "")
    out.append(pad + g + " = " + ("_mem(%s)['t%d'] = %s" % (actor, k, run) if actor else run))


def _thread_step(g, k, actor, pad, out):
    """The lines that step thread `k` a frame, forgotten once it ends."""
    out.append(pad + "if " + g + " is not None and next(" + g + ", None) is None:")
    out.append(pad + _INDENT + ("_mem(%s)['t%d'] = None" % (actor, k) if actor else g + " = None"))


# The first lines of every compiled main.py (the first is BLOCK_MARKER's).
_HEADER = (BLOCK_MARKER + " Change the",
           "# blocks to change this code, or change",
           "# the code to graduate from blocks.")

# An object's script function is named for its hat and its tag:
# `update_star`, `tap_star`.
_HAT_WORDS = {"on_start": "start", "on_update": "update", "on_draw": "draw",
              "on_tap": "tap", "on_key": "press", "on_receive": "hear"}

# The widest line the made code aims for (owner, 2026-12-19).
_COLUMNS = 60


def _text_of(head, *more):
    """`yield from` it: line `head` and the lines in `more`, each folded
    (`_fold`), as one text. The program is kept as such texts, one a
    function: a list of its lines, or a second text of the whole of it, asks
    the gc heap for a piece an edit does not find on a long session's heap."""
    out = _fold(head)
    for lines in more:
        for line in lines:
            out += _fold(line)
            yield
    return "\n".join(out)


def _global_lines(names, pad):
    """`global` statements for `names`, as many to a line as fit
    `_COLUMNS`."""
    out = []
    line = ""
    for nm in names:
        if line and len(pad) + 9 + len(line) + len(nm) > _COLUMNS:
            out.append(pad + "global " + line)
            line = ""
        line = line + ", " + nm if line else nm
    if line:
        out.append(pad + "global " + line)
    return out


def _fold(line, opened=()):
    """`line` as lines that fit `_COLUMNS` where it can: broken after the
    comma of a call's or a bracket's arguments, the outermost bracket's
    first, the first line within `_COLUMNS` and, where one can, the rest
    within it too and more than its last few characters (`print(..., 4,`
    then `col("white"))`), the rest under the bracket's first argument. A line breaks only inside a bracket, so
    the code means what it did. `opened` holds the column after each
    bracket a continuation line is already inside."""
    if len(line) <= _COLUMNS or line.lstrip().startswith("#"):
        return [line]
    opened = list(opened)       # the column after each bracket open here
    best = None                 # (depth, comma's index, the brackets open)
    quote = None
    i = len(line) - len(line.lstrip(" "))
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch == '"' or ch == "'":
            quote = ch
        elif ch in "([{":
            opened.append(i + 1)
        elif ch in ")]}":
            if opened:
                opened.pop()
        elif ch == "," and i < _COLUMNS and line[i + 1:i + 2] == " " and opened:
            more = len(line) - i - 2
            # the outermost bracket's, then the rest fitting its line, and
            # more than a last few characters of it, then the rightmost
            key = (len(opened), opened[-1] + more > _COLUMNS, more < 8, -i)
            if best is None or key < best[0]:
                best = (key, i, list(opened))
        i += 1
    if best is None:
        return [line]
    _key, at, inside = best
    rest = " " * inside[-1] + line[at + 2:]
    return [line[:at + 1]] + _fold(rest, inside)


def _actor_name(tag, taken, bound=()):
    """The name of an actor of `tag` in a loop or an object's function:
    the tag's own (`star`), numbered past the names the program and the
    scope hold, else `thing`."""
    name = sanitize_var_name(tag)
    if not name or name[0] == "_":
        name = "thing"
    return _free_name(name, taken, bound)


def _hoisted(ctx, known_vars, known_lists, skip=()):
    """The declared variables and lists a function reassigns, in their
    declared order: its `global` names."""
    glob = [v for v in known_vars if v in ctx.assigned and v not in skip]
    glob += [lst for lst in known_lists if lst in ctx.assigned and lst not in skip]
    return glob


# The blocks a program is in the event world for: those that act on things, or
# are its events.
_THINGS = tuple(k for k, d in CATALOG.items() if "bound" in d) + (
    "for_each_actor", "add_actor", "load_scene", "draw_scene", "solid_at",
    "broadcast", "on_key", "on_receive", "on_tap")
# The blocks that ask whether a thing is solid, which is as its picture says.
_SOLIDS = ("solid_at", "actor_bumps", "actor_move", "standing")
# Those the world, or a part of a pixel a frame, moves a thing with.
_SPEEDS = ("set_speed_x", "set_speed_y", "pull_down", "jump_high", "actor_move")
_PLACES = ("set_my_x", "set_my_y", "change_my_x", "change_my_y")
_TURNS = ("point_dir", "turn_deg", "bounce_edge")

# What every kind says in a program that sets a gravity, and in no other: only
# what a block pulls falls.
NO_PULL = "gravity=0"
# The first line of the `_init` of every program in the world, and of no other.
_FIRST_LEVEL = "load_scene()"


def _in_world(used, objects):
    return _any_in(used, _THINGS) or any(object_has_content(o) for o in objects)


def in_world(src):
    """Whether main.py source `src`, which the blocks made, is a cart of the
    event world's (the extension `moybyte.world`)."""
    return "\n" + _INDENT + _FIRST_LEVEL + "\n" in src


def side_view(src):
    """Whether it is one whose things have a gravity, so the world is seen from
    the side."""
    return NO_PULL in src


# What the code of each kind of input block says: the readers', the line over a
# "when {button} pressed" (`_event_line`), and every touch helper's.
_READS_BUTTONS = ("btn(", "btnp(", ", \"press\", ")
_READS_TOUCH = "touch()"


def inputs_of(src):
    """The input groups main.py source `src` reads, of those a block can (the
    manifest's `input`, docs/moy_cart_api.md)."""
    got = []
    for s in _READS_BUTTONS:
        if s in src:
            got.append("buttons")
            break
    if _READS_TOUCH in src:
        got.append("touch")
    return got


def _things_in(objects, trees):
    """`yield from` it: (tags, whole) of the program's things: the tags it names, each once (its
    objects', then its blocks'), and whether no block puts a thing between two
    pixels, so "move by" need not round."""
    out = [o["tag"] for o in objects]
    part = [False]

    def visit(node):
        t = node.get("t")
        p = node.get("p", {}) or {}
        if t in _SPEEDS or t in _PLACES and not all(_is_whole(v) for v in p.values()):
            part[0] = True
        for slot in (CATALOG.get(t) or {}).get("slots", ()):
            if slot["name"] == "tag":
                tag = str(p.get("tag", slot["default"]))
                if tag not in out:
                    out.append(tag)

    yield from walked(trees, visit)
    return out, not part[0]


def _kinds(tags, used, code):
    """`yield from` it: the lines that say what the program's things are: a kind a tag, with
    what the program's helpers keep on one (`_KEEPS`)."""
    if not tags:
        return []
    props = []
    if _any_in(used, _SOLIDS):
        props.append('solid="tile"')
    if _any_in(used, _TURNS):
        props.append('rot="all"')
    if _any_in(used, ("pull_down",)):
        props.append(NO_PULL)
    for name in sorted(_KEEPS):
        if _calls(code, name):
            for field, first in _KEEPS[name]:
                if field + "=" + first not in props:
                    props.append(field + "=" + first)
        yield
    out = ["", "# The kinds of thing it has"]
    if len(tags) == 1 or not props:
        for tag in tags:
            out += _fold("world.kind(" + ", ".join([_render_text_literal(tag)] + props) + ")")
        return out
    out += _fold("for _k in (" + ", ".join(_render_text_literal(tag) for tag in tags) + "):")
    out += _fold(_INDENT + "world.kind(" + ", ".join(["_k"] + props) + ")")
    return out


def _clear_of_world(program):
    """`program`, or where it names a variable, a list, a custom block or a
    parameter as the world names its own (`stage`), a copy with those renamed."""
    names = {}

    def clash(raw):
        n = str(raw)
        if n in _WORLD_VERBS and n not in names:
            names[n] = n + "_"

    for n in list(program.get("vars", []) or []) + list(program.get("lists", []) or []):
        clash(n)
    for pd in program.get("procs", []) or []:
        if isinstance(pd, dict):
            clash(proc_name(pd))
            for n in proc_params(pd):
                clash(n)
    if not names:
        return program
    program = loads(dumps(program))
    have = json.dumps(program)
    for n in names:
        while '"' + names[n] + '"' in have:
            names[n] += "_"
    for key in ("vars", "lists"):
        program[key] = [names.get(str(n), n) for n in program.get(key, []) or []]

    def visit(node):
        p = node.get("p", {}) or {}
        if node.get("t") in (PROC_DEF, CALL):
            p["name"] = names.get(p.get("name"), p.get("name"))
            if p.get("params"):
                p["params"] = [names.get(str(n), n) for n in p["params"]]
        for slot in (CATALOG.get(node.get("t")) or {}).get("slots", ()):
            v = p.get(slot["name"])
            if slot["type"] in (SLOT_VARIABLE, SLOT_LIST) and v in names:
                p[slot["name"]] = names[v]

    walk_tree(all_roots(program), visit)
    return program


def compile_blocks(program):
    """Compile a block program (the schema above) into a cart's main.py source.

    Returns a string of valid, MicroPython-safe Python, in reading order:
    the header, the module-level variables, the lifecycle functions
    (_init/_update/_draw), one function per object script, the custom
    blocks, the threads, and last the helpers the code calls
    (`_helpers_for`), with `global` hoisting for any variable a function
    assigns. Raises BlockError on a corrupt program (unknown block/variable)
    so the caller leaves the previous good main.py untouched."""
    return "\n".join(whole(compile_steps(program)))


FRESH = 1                       # a step's word: the next one wants a heap just collected


def compile_steps(program):
    """`compile_blocks` a statement at a time, so a frame can take a few: a
    generator whose return value is the source's texts, a line or a function
    each, a line break between two (`pieces`). The source as one text would ask
    the heap for a run a long session leaves it none of. `program` stays as it
    is until it ends."""
    if not isinstance(program, dict):
        raise BlockError("program is not a dict")
    program = _clear_of_world(program)
    yield
    known_vars = collect_vars(program)
    yield
    known_lists = collect_lists(program, known_vars)
    tl = [0]
    yield
    procs = collect_procs(program, known_vars, known_lists)     # #48: custom blocks (validated)
    yield
    pinfo = yield from _proc_info(procs)
    yield
    timed = yield from _timed_procs(procs)
    yield
    objects = collect_objects(program)             # #85/#93: per-object scripts (validated)
    yield
    scripts = program.get("scripts", []) or []
    # Helper detection + `global` hoisting must see proc and per-object bodies too
    # (a helper may be used only there), so scan every root together.
    use_trees = all_roots(program, procs, objects)
    used = yield from _types_in(use_trees)
    yield
    taken = _taken_names(known_vars, known_lists, pinfo.names)
    yield
    in_world = _in_world(used, objects)
    solids = _any_in(used, _SOLIDS)
    yield
    tags, whole = yield from _things_in(objects, use_trees)
    yield

    def ctx_of(**kw):
        return _Ctx(known_vars, known_lists, {}, pinfo=pinfo, timed=timed, taken=taken,
                    whole=whole, solids=solids, tl=tl, **kw)

    # group scripts by lifecycle function, preserving order (so two on_draw hats
    # concatenate into one _draw body in the order they appear).
    order = ["_init", "_update", "_draw"]
    bodies = {"_init": [], "_update": [], "_draw": []}
    events = []                 # (tag or None, hat): the world calls these
    for s in scripts:
        d = CATALOG.get(s.get("t"))
        if d is None or d["shape"] != SHAPE_HAT:
            raise BlockError("top-level script is not an event: " + str(s.get("t")))
        if _event_line(s, None) is None:
            bodies[d["lifecycle"]].append(s)
        elif s.get("c"):
            events.append((None, s))

    # #85/#93: the per-object scripts of each lifecycle -- each runs for every
    # live actor of its tag, `for star in world.each("star"):`. Precompute per fn so
    # we know whether a function must be emitted even when there are no GLOBAL
    # hats (an object-only _update still needs a _update).
    obj_loops = {"_init": [], "_update": [], "_draw": []}
    for _o in objects:
        for _h in _o["scripts"]:
            _d = CATALOG.get(_h.get("t"))
            if (_d is not None and _d["shape"] == SHAPE_HAT
                    and (_h.get("c") or [])):        # skip empty hats -> no loop
                if _event_line(_h, _o["tag"]) is None:
                    obj_loops[_d["lifecycle"]].append((_o["tag"], _h))
                else:
                    events.append((_o["tag"], _h))
    # Actors are NOT auto-drawn (draw_scene paints them); when the program has any
    # per-object script, auto-emit a draw_scene() in _draw so the objects show up --
    # unless the kid already placed a `draw scene` block (never double-draw).
    any_obj = any(obj_loops[fn] for fn in order) or any(tag for tag, _h in events)
    auto_draw_scene = any_obj and "draw_scene" not in used

    # The threads (_TIMED): each script that lets frames pass is a generator
    # `_t<k>`, its actor's for an object's. A thread of the program's
    # own runs in the global `_g<k>`, an actor's in its `_mem`; one started by
    # a start script or an event steps in `_update` from the next frame on, one of
    # an update or a draw script in its own function, which starts it again (its
    # guard holding) once it has ended.
    threads = {}
    for fn in order:
        for hat in bodies[fn]:
            if _is_timed(hat.get("c") or [], timed):
                threads[id(hat)] = (len(threads), None, hat)
        for tag, hat in obj_loops[fn]:
            if _is_timed(hat.get("c") or [], timed):
                threads[id(hat)] = (len(threads), tag, hat)
    for tag, hat in events:
        if _is_timed(hat["c"], timed):
            threads[id(hat)] = (len(threads), tag, hat)

    # An object's script that is no thread is a function of its own,
    # `update_star(star)`, which its lifecycle function calls for each of the
    # tag's actors -- but where an object's script holds `stop` or `break out
    # of loop`, which leave the lifecycle function or its actor loop and would
    # leave only the script's function, every script stays in its loop.
    obj_used = yield from _types_in([h for o in objects for h in o["scripts"]])
    split = "stop" not in obj_used and "break_loop" not in obj_used
    fnames = {}
    for fn in order:
        for tag, hat in obj_loops[fn]:
            if split and id(hat) not in threads:
                base = sanitize_var_name(tag).lstrip("_") or "thing"
                name = _free_name(_HAT_WORDS.get(hat.get("t"), "run") + "_" + base, taken)
                taken.add(name)
                fnames[id(hat)] = name

    # custom-block definitions (#48): one top-level `def name(params):` per proc.
    # Each body compiles with its params as LOCALS -- valid as variable references,
    # never `global`-hoisted -- while a declared var/list the body REASSIGNS is still
    # hoisted `global`, exactly like a lifecycle function.
    proc_out = []
    for pd in procs:
        name = proc_name(pd)
        params = proc_params(pd)
        body_lines = []
        ctx = ctx_of(params=params, current_proc=name)
        yield from _emit_body(pd.get("c", []) or [], ctx, 1, body_lines)
        if name in timed:
            _generator(body_lines)
        proc_out.append("")
        proc_out.append((yield from _text_of(
            "def " + name + "(" + ", ".join(params) + "):",
            _global_lines(_hoisted(ctx, known_vars, known_lists, set(params)), _INDENT), body_lines)))

    # the threads' generators, their globals declared with the variables
    thread_out = []
    thread_vars = []
    later = []                  # the start scripts' and the events', stepped in _update
    for k, tag, hat in sorted(threads.values(), key=lambda t: t[0]):
        av = _actor_name(tag, taken) if tag is not None else None
        if tag is None:
            thread_vars.append("_g%d = None" % k)
        ctx = ctx_of()
        ctx.actor_var = av
        if av:
            ctx.bound.append(av)
        body_lines = []
        yield from _emit_body(hat.get("c") or [], ctx, 1, body_lines)
        _generator(body_lines)
        thread_out.append("")
        thread_out.append((yield from _text_of(
            "def _t%d(%s):" % (k, av or ""),
            _global_lines(_hoisted(ctx, known_vars, known_lists), _INDENT), body_lines)))
        if CATALOG[hat["t"]]["lifecycle"] == "_init" or _event_line(hat, tag):
            later.append((k, tag))

    life_out = []
    for fn in order:
        hats = bodies[fn]
        oloops = obj_loops[fn]
        want_draw = (fn == "_draw" and auto_draw_scene)
        steps = later if fn == "_update" else []
        stands = in_world and fn == "_init"
        if not hats and not oloops and not want_draw and not steps and not stands:
            continue
        # emit the body to a scratch list first so we can compute `global` hoisting.
        body_lines = []
        ctx = ctx_of()
        if stands:              # the things of the cart's first level
            body_lines.append(_INDENT + _FIRST_LEVEL)
        own = []                # the program's threads this function assigns
        for k, tag in steps:
            if tag is None:
                own.append("_g%d" % k)
                _thread_step("_g%d" % k, k, None, _INDENT, body_lines)
            else:
                av = _actor_name(tag, taken)
                body_lines.append(_INDENT + "for " + av + " in world.each("
                                  + _render_text_literal(tag) + "):")
                body_lines.append(_INDENT * 2 + "_g = _mem(%s).get('t%d')" % (av, k))
                _thread_step("_g", k, av, _INDENT * 2, body_lines)
        for hat in hats:
            # Skip an EMPTY global hat: _emit_body would pad it with a `pass` that,
            # once object loops / draw_scene follow, becomes dead code.
            kids = hat.get("c") or []
            if not kids:
                continue
            g = _hat_guard_expr(hat, ctx.actor_var)  # conditional event -> wrap it
            if id(hat) in threads:
                k = threads[id(hat)][0]
                own.append("_g%d" % k)
                _thread_start("_g%d" % k, k, None, g, _INDENT, body_lines)
            elif g:
                body_lines.append(_INDENT + "if " + g + ":")
                yield from _emit_body(kids, ctx, 2, body_lines)
            else:
                yield from _emit_body(kids, ctx, 1, body_lines)
        # draw the placed actors (after the global _draw body, so it paints over the
        # background; under any per-object _draw extras below).
        if want_draw:
            body_lines.append(_INDENT + "draw_scene()")
        # per-object scripts: `for star in world.each("star"):` and the script's
        # function, or its thread, or its body (`split`), the loop's name the
        # current actor the actor verbs (move/touching/remove) act on.
        for tag, hat in oloops:
            av = _actor_name(tag, taken, ctx.bound)
            body_lines.append(_INDENT + "for " + av + " in world.each("
                              + _render_text_literal(tag) + "):")
            if id(hat) in fnames:
                body_lines.append(_INDENT * 2 + fnames[id(hat)] + "(" + av + ")")
                continue
            prev = ctx.actor_var
            ctx.actor_var = av
            kids = hat.get("c", []) or []
            g = _hat_guard_expr(hat, av)
            if id(hat) in threads:
                k = threads[id(hat)][0]
                body_lines.append(_INDENT * 2 + ("_g = None" if fn == "_init"
                                                 else "_g = _mem(%s).get('t%d')" % (av, k)))
                _thread_start("_g", k, av, g, _INDENT * 2, body_lines)
            elif g:
                body_lines.append(_INDENT * 2 + "if " + g + ":")
                ctx.bound.append(av)
                yield from _emit_loop_body(kids, ctx, 3, body_lines)
                ctx.bound.pop()
            else:
                yield from _emit_loop_body(kids, ctx, 2, body_lines, av)
            ctx.actor_var = prev

        # hoist globals: any declared var/list this function REASSIGNS must be `global`
        # (set/change a variable, clear a list, bind a for-each loop var). In-place list
        # mutation -- .append/_lset/_lremove -- touches the existing object, so it needs
        # none. Order: vars first then lists, matching the module-level inits.
        life_out.append("")
        # if the whole function ended up empty (no hat had a body), `pass` it.
        life_out.append((yield from _text_of(
            "def " + fn + "(dt):" if fn == "_update" else "def " + fn + "():",
            _global_lines(_hoisted(ctx, known_vars, known_lists) + own, _INDENT),
            body_lines or [_INDENT + "pass"])))

    # each object's script functions, the object's together
    obj_out = []
    for o in objects:
        named = [h for h in o["scripts"] if id(h) in fnames]
        if named:
            obj_out.append("")
            obj_out.append("# Each " + _actor_name(o["tag"], taken) + "'s scripts")
        for h in named:
            av = _actor_name(o["tag"], taken)
            ctx = ctx_of()
            ctx.actor_var = av
            ctx.bound.append(av)
            kids = h.get("c") or []
            g = _hat_guard_expr(h, av)
            body_lines = []
            if g:
                body_lines.append(_INDENT + "if " + g + ":")
                yield from _emit_body(kids, ctx, 2, body_lines)
            else:
                yield from _emit_body(kids, ctx, 1, body_lines)
            obj_out.append((yield from _text_of(
                "def " + fnames[id(h)] + "(" + av + "):",
                _global_lines(_hoisted(ctx, known_vars, known_lists), _INDENT), body_lines)))
            obj_out.append("")
        if named:
            obj_out.pop()

    # the hats the world calls, each a function under its `@on`
    event_out = []
    for tag, hat in events:
        av = _actor_name(tag, taken) if tag is not None else None
        ctx = ctx_of()
        ctx.actor_var = av
        if av:
            ctx.bound.append(av)
        own = []
        body_lines = []
        if id(hat) in threads:
            k = threads[id(hat)][0]
            g = "_g" if av else "_g%d" % k
            if av:
                body_lines.append(_INDENT + "_g = _mem(%s).get('t%d')" % (av, k))
            else:
                own.append(g)
            body_lines.append(_INDENT + "if " + g + " is None:")
            _thread_run(g, k, av, _INDENT * 2, body_lines)
            _thread_step(g, k, av, _INDENT * 2, body_lines)
        else:
            yield from _emit_body(hat["c"], ctx, 1, body_lines)
        base = sanitize_var_name(tag).lstrip("_") or "thing" if tag is not None else "stage"
        name = _free_name(_HAT_WORDS[hat["t"]] + "_" + base, taken)
        taken.add(name)
        event_out.append("")
        event_out.append((yield from _text_of(_event_line(hat, tag))))
        event_out.append((yield from _text_of(
            "def " + name + "(" + (av or "_stage")
            + (", _player" if hat["t"] == "on_key" else "") + "):",
            _global_lines(_hoisted(ctx, known_vars, known_lists) + own, _INDENT), body_lines)))

    if proc_out:
        proc_out[0] = "# My Blocks"
        proc_out.insert(0, "")

    yield
    code = life_out + event_out + obj_out + proc_out + thread_out
    helpers = yield from _helpers_for(code)
    kinds = (yield from _kinds(tags, used, helpers + code)) if in_world else []
    yield
    starts = (yield from _counter_starts(use_trees)) if known_vars else {}
    yield
    out = list(_HEADER)
    # `move N steps` needs trig; import it once at the top (portable-subset allowed).
    if _HELPER_MOVESTEPS in helpers:
        out.append("")
        out.append("import math")
    # module-level declarations: variables start at 0 (a counter's at its
    # start), lists start empty, a thread of the program's own at None.
    if known_vars or known_lists or thread_vars:
        out.append("")
        for v in known_vars:
            out.append(v + " = " + _render_number(starts.get(v, 0)))
        for lst in known_lists:
            out.append(lst + " = []")
        out += thread_vars
    out += kinds
    out += code
    if helpers:
        out.append("")
        out.append("# The helpers the blocks use")
        for text in helpers:
            out.append("")
            out.append(text.rstrip("\n"))
    out.append("")
    return out


def pieces(texts):
    """Of `compile_steps`' texts the top-level pieces, each whole Python, one by one:
    what stands between two empty ones, and by itself where that is a single text."""
    at, n = 0, len(texts)
    while at < n:
        end = at
        while end < n and texts[end]:
            end += 1
        if end > at:
            yield texts[at] if end == at + 1 else "\n".join(texts[at:end])
        at = end + 1


# ============================================================================
# GRADUATION (spec Section 8, the MakeCode model): does a code commit still
# round-trip to the blocks, or has the kid written past the vocabulary?
# ============================================================================
#
# Blocks and code are two views of ONE program: the blocks GENERATE the code. A
# block-authored cart round-trips as long as its committed main.py still MATCHES
# the source its blocks.json regenerates. The moment a hand-edit diverges past
# what the blocks express, the kid has GRADUATED (a one-way door, spec Section 8):
# blocks go read-only and `manifest.graduated` is set.
#
# There is NO code -> blocks parser here, so "still within the vocabulary" is
# decided the only honest way we can: recompile the FROZEN blocks.json and compare
# its output to the committed source, up to a NORMALIZATION that erases exactly the
# differences a round trip (or a kid's cosmetic edit) is ALLOWED to introduce
# without changing the program. That normalization IS the heuristic, and it is
# tuned SHIP-CONSERVATIVE (plan Section 3 Stage 8): it eats cosmetics aggressively
# so a stray newline/comment can NEVER graduate a kid, and touches nothing
# structural so a genuine edit still does. A missed graduation is harmless (the
# next real divergence catches it); a false one locks a kid out of blocks, so the
# heuristic must EARN a graduation, never assume one.


def _strip_inline_comment(line):
    """Return `line` with any trailing `# ...` comment removed, respecting string
    literals (a `#` inside a quoted string is NOT a comment). MicroPython-safe: a
    plain left-to-right character scan, no `re`/`tokenize`. Handles ' and " strings
    with backslash escapes. The block compiler never emits triple-quoted strings, so
    a per-line scan is sufficient; a line with an unterminated quote just yields "no
    comment here", which is safe -- it can only KEEP more text, never cut the kid's
    code mid-string."""
    quote = None
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 2                   # skip the escaped char
                continue
            if ch == quote:
                quote = None
        elif ch == "#":
            return line[:i]
        elif ch == "'" or ch == '"':
            quote = ch
        i += 1
    return line


def normalize_for_roundtrip(src):
    """Normalize `src` for the graduation round-trip compare (spec Section 8).

    The compare asks: "does this source still match what the blocks regenerate?" So
    we erase ONLY the differences a block round trip -- or a kid's COSMETIC edit --
    is allowed to introduce without changing the program, and keep everything
    semantic. The exact, documented rules (the fuzzy heart of Stage 8):

      * each line's TRAILING whitespace is stripped
      * a trailing `#...` comment is stripped, string-literal-aware (so the
        BLOCK_MARKER line -- itself a comment -- and any comment a kid adds do NOT
        count: graduation is CONTENT-based, not marker-based, exactly as the plan
        requires)
      * a line that is now EMPTY (blank, or comment-only) is DROPPED entirely --
        spacing/comment lines never graduate
      * LEADING whitespace (indentation) is PRESERVED verbatim -- indentation is
        semantic in Python, so a re-indent IS a real change and MUST still graduate

    Bias (ship-conservative): aggressive on cosmetics, untouched on structure. What
    survives normalization is the program's actual statements, indent included; two
    sources normalize equal iff they are the same program modulo whitespace and
    comments."""
    return "\n".join(_kept_lines(src))


def _kept_lines(src):
    for raw in str(src).split("\n"):
        line = (_strip_inline_comment(raw) if "#" in raw else raw).rstrip()
        if line != "":                   # blank / comment-only line: cosmetic -> drop
            yield line


def made_digest(src):
    """A short digest of `src` as the graduation compare sees it
    (normalize_for_roundtrip). save_blocks keeps the one of the code it
    made as blocks.json's "made", so the Editor that opens the cart tells
    code an older compiler made from code changed outside the Editor."""
    d = Digest()
    d.add(src)
    return d.text()


class Digest:
    """`made_digest` of code that comes in `pieces`."""

    def __init__(self):
        import hashlib
        self._h = hashlib.sha256()
        self._more = False

    def add(self, src):
        h = self._h
        for line in _kept_lines(src):
            if self._more:
                h.update(b"\n")
            self._more = True
            h.update(line.encode())

    def text(self):
        from binascii import hexlify
        return hexlify(self._h.digest()[:8]).decode()


def source_roundtrips(program, src):
    """True if `src` still matches the source `program` (a blocks.json tree)
    regenerates, both normalized (normalize_for_roundtrip). This is the graduation
    oracle (spec Section 8): a block-authored cart whose code commit does NOT
    round-trip has diverged past the block vocabulary and should GRADUATE.

    Conservative on failure: a program that won't compile (a corrupt/partial tree
    raising BlockError) is treated as STILL round-tripping (returns True), so a
    transient compile problem can never graduate -- and thus lock out -- a kid by
    accident. When in doubt, do NOT graduate (plan Section 3 Stage 8)."""
    try:
        regen = compile_blocks(program)
    except Exception:  # noqa: BLE001 -- BlockError / bad tree: never graduate on it
        return True
    return normalize_for_roundtrip(regen) == normalize_for_roundtrip(src)


# ============================================================================
# Schema (de)serialization (the file IO lives in moy_carts.load/save_blocks)
# ============================================================================

def loads(text):
    """Parse blocks.json text into a program dict (raises on bad json)."""
    return json.loads(text)


def dumps(program):
    """Serialize a program dict to blocks.json text."""
    return json.dumps(program)
