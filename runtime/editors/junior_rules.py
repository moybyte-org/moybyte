"""Editor Junior's Rules (docs/media/editor_2026-12/README.md, "The tabs"):
a cart's block program (blocks.json) seen as rule strips, a page of them
for each thing of the cart and one for the level. Pure logic over the
program tree, which an edit changes in place (its caller records the undo
step first); nothing is copied out and written back, so a page shown and
left alone leaves the program as it was.

A strip is a rule read left to right: its trigger (`when`), then its
actions. On a thing's page each top-level statement of its `on_update`
is a strip: an `if` whose condition is a trigger Junior knows, its body
the actions, or an `always` block, whose body runs every frame after the
page's rules (docs/junior_learning_2026-12.md §5); each `on_start` script
with a body is a strip "level starts". A trigger may stand on as many strips
as the child makes, "always" and "level starts" too, as Scratch lets a
sprite have two forever scripts (owner, 2026-12-01). The level's page is the
program's own scripts, the same way. A rule belongs to a kind of thing
(§2.2): "bump:moy" on the coin's page is every coin's rule, fired once as
a touch begins (the `actor_bumps` block). A statement or an action Junior
has no tile for is a GREY tile; a bare call with no arguments at the top
of an `on_update` (the starter's `body()`: the ground, the walls, the
ceiling) is the thing's BODY, kept in place and not shown. Procs and the
`on_draw` scripts are the cart's engine, never shown.

  pages(prog, tags) -> [(key, tag or None)]   whose rules: each thing's, the level's
  strips(prog, key) -> [Strip]                page `key`'s strips, top to bottom
  triggers(prog, key, tags) / actions(prog, key, hero, when)   the legal tiles there
  add_rule / set_trigger / remove_rule / add_action (before a strip's
  "again", its last) / set_action /
  remove_action / set_number                  the edits
  number_range(prog, block) -> (lo, hi)       a number tile's picker range
  when_number(stmt) / when_range              a trigger's number ("reaches n")
  counters(prog) / counter_of / counted       the level's counters (§2.4)
  add_counter / remove_counter / set_counter  the counters' row's edits
  unreadable(prog) -> block | None            the first thing Junior cannot show
  page_of(prog, block) -> key | None          the page a strip's block is on
"""

import blocks as B

MAX_LEVELS = 8                  # the dashed page goes once there are this many
LEVEL = ""                      # the level's page key (a thing's is its tag)

# A strip's kinds.
RULE, START, GREY, ALWAYS = 0, 1, 2, 3
_ALWAYS = "always"              # the always strip's block

# A tile's kinds: the tint it wears (`junior.TINTS`).
WHEN, MOVE, SOUND, LOOK, WORLD, TIME, NONE = (
    "when", "move", "sound", "look", "world", "time", "grey")

# The keys a trigger names, as the blocks' BUTTONS spell them.
_DIRS = ("left", "right", "up", "down")
_PRESS = ("up", "down", "left", "right", "a", "b")

# The actions: key -> (kind, the block picture, its word, where: False on
# every page, True on things' pages only, HERO on the hero's only).
HERO = "hero"
ACTIONS = {
    "walk": (MOVE, "change_my_x", "walk that way", HERO),
    "jump": (MOVE, "change_my_y", "jump", HERO),
    "fall": (MOVE, "fall", "fall", HERO),
    "move:right": (MOVE, "actor_move", "move right", True),
    "move:left": (MOVE, "actor_move", "move left", True),
    "move:up": (MOVE, "actor_move", "move up", True),
    "move:down": (MOVE, "actor_move", "move down", True),
    "home": (MOVE, "actor_home", "back to start", True),
    "sfx": (SOUND, "sfx", "a sound", False),
    "music": (SOUND, "music", "music on", False),
    "hide": (LOOK, "hide", "hide", True),
    "show": (LOOK, "show", "show", True),
    "gone": (LOOK, "remove_actor", "goes", True),
    "next": (WORLD, "next_level", "next level", False),
    "again": (WORLD, "level_again", "the level again", False),
    "wait": (TIME, "tl_wait", "wait", False),
    "repeat": (TIME, "tl_again", "again", False),
}
# A counter's tiles (§2.4): "plus:VAR" and "minus:VAR" change it by their
# number, the trigger "reach:VAR" fires as it becomes its number. In the
# picker's order a counter's two actions stand where COUNT does.
PLUS, MINUS, REACH = "plus:", "minus:", "reach:"
COUNT = "count"
# The picker's order: the tiles the starter's levels need first (§5).
ACTION_ORDER = ("walk", "jump", "fall", "sfx", "again", "next", "move:right", "move:left",
                "move:up", "move:down", "home", COUNT, "gone", "music", "hide", "show", "wait",
                "repeat")
MOVES = ("right", "left", "up", "down")

# The procs the starter's actions call: action -> (proc name, its parameters'
# count). A sound is the starter's `sound(n)` where the cart has it (it tells
# the doors one played), else the `sfx` block.
_PROC_ACTIONS = {"walk": ("walk", 2), "jump": ("jump", 2), "fall": ("fall", 1),
                 "sfx": ("sound", 1), "next": ("next_level", 0), "again": ("restart", 0)}
_FRESH = {"walk": 2, "jump": 3, "fall": 5}      # a new tile's number
_SCORE = "score"            # the counter an older copy of the starter draws itself
_DEFAULT_RANGE = (1, 10)
COUNTER_RANGE = (0, 10)     # a counter's start, and the number it reaches

# Walk and jump go their rule's way: the call's second argument, which
# Junior writes from the strip's trigger (the Code view reads
# `walk(2, "up")`). "left or right" is whichever of the two is held; "a"
# and "b" jump up where something pulls, else the way Moy faces.
AIMED = ("walk", "jump")
LR = "left or right"
_WALK_WAYS = (LR,) + _DIRS
_FRESH_WAY = {"walk": LR, "jump": "a"}


def action_info(key):
    """(kind, the block picture, its word, where) of action `key`, as
    ACTIONS has it; a counter's word its variable and its sign."""
    if not isinstance(key, str):
        return None
    got = ACTIONS.get(key)
    if got is not None:
        return got
    if key.startswith(PLUS):
        return (WORLD, "change_var", key[len(PLUS):] + " +", False)
    if key.startswith(MINUS):
        return (WORLD, "change_var", key[len(MINUS):] + " -", False)
    return None


def counter_var(key):
    """The variable a counter's tile ("plus:", "minus:" or "reach:") is
    of, else None."""
    for pre in (PLUS, MINUS, REACH):
        if key.startswith(pre):
            return key[len(pre):]
    return None


def way_of(when):
    """The way a rule with trigger `when` sends its walk and jump, else
    None (a trigger with no way: a bump, always, level starts)."""
    if when == "held:lr":
        return LR
    kind, _c, arg = (when or "").partition(":")
    if kind in ("held", "press") and arg in _PRESS:
        return arg
    return None


class Strip:
    """One rule on a page: `kind` RULE (`stmt` an `if`, its body the
    actions), ALWAYS (`stmt` the `always` block), START (`stmt` an
    `on_start` script) or GREY (`stmt` a statement Junior has no strip for); `when` its trigger's key, `acts`
    the list the actions live in (None for a grey strip), `where` the list
    `stmt` stands in."""

    __slots__ = ("kind", "when", "stmt", "acts", "where")

    def __init__(self, kind, when, stmt, acts, where):
        self.kind = kind
        self.when = when
        self.stmt = stmt
        self.acts = acts
        self.where = where


# -- reading -------------------------------------------------------------------

def _p(b):
    got = b.get("p") if isinstance(b, dict) else None
    return got if isinstance(got, dict) else {}


def _num(v):
    return (isinstance(v, int) or isinstance(v, float)) and not isinstance(v, bool)


def _btn(b, dirs, t="btn"):
    return isinstance(b, dict) and b.get("t") == t and _p(b).get("dir") in dirs


def trigger_of(cond):
    """The trigger key a condition is, else None: "held:lr" (left or
    right held), "held:DIR", "press:KEY", "bump:TAG" (a touch begins) or
    "touch:TAG" (an older copy's every-frame touch, read and kept)."""
    if not isinstance(cond, dict):
        return None
    t = cond.get("t")
    p = _p(cond)
    if t == "op_or":
        a, b = p.get("a"), p.get("b")
        if (_btn(a, ("left",)) and _btn(b, ("right",))) or \
                (_btn(a, ("right",)) and _btn(b, ("left",))):
            return "held:lr"
        return None
    if t == "btn" and p.get("dir") in _DIRS:
        return "held:" + p["dir"]
    if t == "btnp" and p.get("dir") in _PRESS:
        return "press:" + p["dir"]
    if t == "ground_bumps":
        return "ground"
    if t == "dice":
        return "dice"
    if t == "counter_reaches" and isinstance(p.get("var"), str) and _num(p.get("n")):
        return REACH + p["var"]
    if t in ("actor_bumps", "actor_touching"):
        tag = p.get("tag")
        if isinstance(tag, str) and tag:
            return ("bump:" if t == "actor_bumps" else "touch:") + tag
    return None


def make_trigger(key, prog=None):
    """The condition block trigger `key` is (not "start" or "always"); a
    counter's "reaches" at 10 where it starts at 0, else at 0."""
    kind, _c, arg = key.partition(":")
    if key == "held:lr":
        return {"t": "op_or", "p": {"a": {"t": "btn", "p": {"dir": "left"}},
                                    "b": {"t": "btn", "p": {"dir": "right"}}}}
    if kind == "held":
        return {"t": "btn", "p": {"dir": arg}}
    if kind == "press":
        return {"t": "btnp", "p": {"dir": arg}}
    if kind == "bump":
        return {"t": "actor_bumps", "p": {"tag": arg}}
    if kind == "touch":
        return {"t": "actor_touching", "p": {"tag": arg}}
    if key == "ground":
        return {"t": "ground_bumps", "p": {}}
    if key == "dice":
        return {"t": "dice", "p": {}}
    if key.startswith(REACH):
        var = key[len(REACH):]
        b = counter_of(prog, var) if prog is not None else None
        n = 0 if b is not None and _p(b).get("start") else 10
        return {"t": "counter_reaches", "p": {"var": var, "n": n}}
    raise ValueError("no trigger " + key)


def _proc(prog, name):
    return B.find_proc(prog, name)


def action_of(prog, b):
    """The action key statement `b` is, else None (a grey tile)."""
    if not isinstance(b, dict) or b.get("c"):
        return None
    t = b.get("t")
    p = _p(b)
    if t == B.CALL:
        args = p.get("args") or []
        for key, (name, n) in _PROC_ACTIONS.items():
            if p.get("name") == name:
                pd = _proc(prog, name)
                if pd is None or len(B.proc_params(pd)) != n or len(args) != n:
                    return None
                if n and not _num(args[0]):
                    return None
                if key in AIMED and not isinstance(args[1], str):
                    return None
                return key
        return None
    if t in ("sfx", "music"):
        return t if _num(p.get("n")) else None
    if t == "actor_move":
        return "move:" + p["dir"] if p.get("dir") in MOVES and _num(p.get("n")) else None
    if t == "change_var":
        v, n = p.get("var"), p.get("value")
        if not (isinstance(v, str) and _num(n)):
            return None
        return (MINUS if n < 0 else PLUS) + v
    if t == "remove_actor":
        return "gone"
    if t == "actor_home":
        return "home"
    if t in ("hide", "show"):
        return t
    if t == "tl_wait":
        return "wait" if _num(p.get("n")) else None
    if t == "tl_again":
        return "repeat"
    return None


def make_action(prog, key, when=None):
    """A fresh statement block for action `key`, a walk or a jump aimed
    the way of trigger `when` (the starter's way where it has none)."""
    if key == "sfx" and not _has_proc(prog, "sfx"):
        return {"t": "sfx", "p": {"n": 0}}
    if key in _PROC_ACTIONS:
        name, n = _PROC_ACTIONS[key]
        args = [number_range(prog, {"t": B.CALL, "p": {"name": name, "args": [0]}})[0]] \
            if n else []
        if key in _FRESH:
            args = [_FRESH[key]]
        if key in AIMED:
            args.append(way_of(when) or _FRESH_WAY[key])
        return {"t": B.CALL, "p": {"name": name, "args": args}}
    if key == "music":
        return {"t": key, "p": {"n": 0}}
    if key.startswith("move:"):
        return {"t": "actor_move", "p": {"dir": key[5:], "n": 1}}
    if key.startswith(PLUS):
        return {"t": "change_var", "p": {"var": key[len(PLUS):], "value": 1}}
    if key.startswith(MINUS):
        return {"t": "change_var", "p": {"var": key[len(MINUS):], "value": -1}}
    if key == "gone":
        return {"t": "remove_actor", "p": {}}
    if key == "home":
        return {"t": "actor_home", "p": {}}
    if key == "wait":
        return {"t": "tl_wait", "p": {"n": 2}}
    if key == "repeat":
        return {"t": "tl_again", "p": {}}
    return {"t": key, "p": {}}


def number_of(b):
    """The number an action tile shows, else None."""
    t = b.get("t")
    p = _p(b)
    if t == B.CALL:
        args = p.get("args") or []
        return args[0] if args and _num(args[0]) else None
    if t in ("sfx", "music", "actor_move", "tl_wait"):
        return p.get("n")
    if t == "change_var":
        n = p.get("value")
        return -n if _num(n) and n < 0 else n
    return None


def when_number(stmt):
    """The number strip statement `stmt`'s trigger shows ("reaches n"),
    else None (no other trigger has one)."""
    if isinstance(stmt, dict) and stmt.get("t") == "if":
        cond = _p(stmt).get("cond")
        if isinstance(cond, dict) and cond.get("t") == "counter_reaches":
            return _p(cond).get("n")
    return None


def number_range(prog, b):
    """(lo, hi) a number tile's picker offers: its slot's `pick` (a call's
    from its proc's `picks`), else 1 to 10."""
    for slot in B.block_slots(prog, b):
        r = slot.get("pick")
        if r:
            return (int(r[0]), int(r[1]))
    return _DEFAULT_RANGE


def _script(scripts, hat):
    for s in scripts or ():
        if isinstance(s, dict) and s.get("t") == hat:
            return s
    return None


def _scripts(prog, key, make=False):
    """The script list page `key` projects: the program's for the level,
    else its thing's (made where `make`), or None."""
    if key == LEVEL:
        return prog.setdefault("scripts", []) if make else prog.get("scripts")
    for o in prog.get("objects") or ():
        if o.get("tag") == key:
            return o.setdefault("scripts", []) if make else o.get("scripts")
    if not make:
        return None
    o = {"tag": key, "scripts": []}
    prog.setdefault("objects", []).append(o)
    return o["scripts"]


def _hat(prog, key, hat, make=False):
    scripts = _scripts(prog, key, make)
    s = _script(scripts, hat)
    if s is None and make:
        s = {"t": hat, "p": {}, "c": []}
        scripts.append(s)
    return s


def _is_always(b):
    return isinstance(b, dict) and b.get("t") == _ALWAYS and isinstance(b.get("c"), list)


def is_body(b):
    """A bare call with no arguments: a thing's body, kept and not shown."""
    return (isinstance(b, dict) and b.get("t") == B.CALL and not b.get("c")
            and not (_p(b).get("args") or []))


def _is_rule(b):
    return (isinstance(b, dict) and b.get("t") == "if" and isinstance(b.get("c"), list)
            and trigger_of(_p(b).get("cond")) is not None)


def pages(prog, tags=()):
    """Whose rules there are: (key, tag) for each thing of the program,
    then any tag of `tags` (the scene's) the program has no entry for,
    then the level's (LEVEL, None)."""
    out = []
    seen = {}
    for o in prog.get("objects") or ():
        tag = o.get("tag")
        if isinstance(tag, str) and tag and tag not in seen:
            seen[tag] = True
            out.append((tag, tag))
    for tag in tags:
        if tag not in seen:
            seen[tag] = True
            out.append((tag, tag))
    out.append((LEVEL, None))
    return out


def strips(prog, key):
    """Page `key`'s strips, top to bottom: a "level starts" for each
    `on_start` with a body, then a strip for each statement of its
    `on_update` but its body (its always strips among them, last of its
    rules)."""
    out = []
    scripts = _scripts(prog, key)
    for s in scripts or ():
        if isinstance(s, dict) and s.get("t") == "on_start" and (s.get("c") or _p(s).get("row")):
            out.append(Strip(START, "start", s, s.setdefault("c", []), scripts))
    upd = _hat(prog, key, "on_update")
    if upd is not None:
        body = upd.get("c") or []
        for b in body:
            if is_body(b):
                continue
            if _is_rule(b):
                out.append(Strip(RULE, trigger_of(_p(b)["cond"]), b, b["c"], body))
            elif _is_always(b):
                out.append(Strip(ALWAYS, "always", b, b["c"], body))
            else:
                out.append(Strip(GREY, None, b, None, body))
    return out


def tags_of(prog, scene=()):
    """The things' tags: the program's objects', then the scene's actors'."""
    out = []
    for o in prog.get("objects") or ():
        t = o.get("tag")
        if isinstance(t, str) and t and t not in out:
            out.append(t)
    for a in scene or ():
        t = a.get("tag") if isinstance(a, dict) else None
        if isinstance(t, str) and t and t not in out:
            out.append(t)
    return out


def triggers(prog, key, tags=()):
    """The triggers legal on page `key`: the keys, a bump by each other
    thing on a thing's page, "always" and "level starts"."""
    out = ["held:lr", "held:left", "held:right", "held:up", "held:down", "press:a",
           "press:b", "press:up", "press:down"]
    if key != LEVEL:
        out.extend("bump:" + t for t in tags if t != key)
        out.append("ground")
    out.append("dice")
    out.extend(REACH + v for v in counted(prog))
    out.append("always")
    out.append("start")
    return out


def _has_proc(prog, act):
    name, n = _PROC_ACTIONS[act]
    pd = _proc(prog, name)
    return pd is not None and len(B.proc_params(pd)) == n


def actions(prog, key, hero=None, when=None):
    """The actions legal on page `key`: those whose proc or variable the
    cart has, a thing's own only on a thing's page, the hero's (walk, jump,
    fall) only on the hero's page where the cart names its hero (`hero`).
    Under trigger `when` a walk needs a direction key and a jump any key."""
    out = []
    names = B.collect_vars(prog)
    for k in ACTION_ORDER:
        if k == COUNT:
            for v in counted(prog, names):
                out.append(PLUS + v)
                out.append(MINUS + v)
            continue
        kind, _pic, _w, own = ACTIONS[k]
        if own and key == LEVEL:
            continue
        if own == HERO and hero is not None and key != hero:
            continue
        if own is True and hero is not None and key == hero:
            continue
        if k in _PROC_ACTIONS and k != "sfx" and not _has_proc(prog, k):
            continue
        if when is not None and k in AIMED:
            way = way_of(when)
            if way is None or (k == "walk" and way not in _WALK_WAYS):
                continue
        out.append(k)
    return out


# -- editing (the caller records the undo step first) ---------------------------

def _aim(prog, strip):
    """Strip `strip`'s walks and jumps sent its trigger's way (kept where
    the trigger has none)."""
    way = way_of(strip.when)
    if way is None or strip.acts is None:
        return
    for b in strip.acts:
        if action_of(prog, b) in AIMED:
            b["p"]["args"][1] = way


def _last_shown(body):
    """Where a new rule goes in `body`: after the last statement a strip
    shows but before the always strip and a body that end the script."""
    at = 0
    for i, b in enumerate(body):
        if not is_body(b) and not _is_always(b):
            at = i + 1
    return at


def add_rule(prog, key, when, acts=None):
    """A new rule on page `key` with trigger `when` and actions `acts`
    (the blocks, taken as they are); its strip's index on the page."""
    acts = list(acts or ())
    if when == "start":
        # the first empty `on_start` takes it, else a new one after the others
        scripts = _scripts(prog, key, make=True)
        rule = None
        at = len(scripts)
        for k, s in enumerate(scripts):
            if isinstance(s, dict) and s.get("t") == "on_start":
                at = k + 1
                if not s.get("c") and rule is None:
                    rule = s
        if rule is None:
            rule = {"t": "on_start", "p": {}, "c": []}
            scripts.insert(at, rule)
        rule.setdefault("c", []).extend(acts)
        if not acts:
            rule.setdefault("p", {})["row"] = True      # shown while it has no action yet
    elif when == "always":
        upd = _hat(prog, key, "on_update", make=True)
        body = upd.setdefault("c", [])
        rule = {"t": _ALWAYS, "p": {}, "c": acts}
        at = len(body)
        while at > 0 and is_body(body[at - 1]):
            at -= 1
        body.insert(at, rule)
    else:
        upd = _hat(prog, key, "on_update", make=True)
        body = upd.setdefault("c", [])
        rule = {"t": "if", "p": {"cond": make_trigger(when, prog)}, "c": acts}
        body.insert(_last_shown(body), rule)
    for i, s in enumerate(strips(prog, key)):
        if s.stmt is rule:
            _aim(prog, s)
            return i
    return 0


def remove_rule(prog, key, i):
    """Strip `i` of page `key` gone (a "level starts" one: its body)."""
    s = strips(prog, key)[i]
    if s.kind == START:
        del s.stmt["c"][:]
        _p(s.stmt).pop("row", None)
        return
    for j, b in enumerate(s.where):
        if b is s.stmt:
            del s.where[j]
            return


def set_trigger(prog, key, i, when):
    """Strip `i`'s trigger now `when`, its actions kept; its new index."""
    s = strips(prog, key)[i]
    if s.kind == RULE and when not in ("start", "always"):
        s.stmt["p"]["cond"] = make_trigger(when, prog)
        _aim(prog, strips(prog, key)[i])
        return i
    acts = list(s.acts or ())
    remove_rule(prog, key, i)
    return add_rule(prog, key, when, acts)


def add_action(prog, key, i, act):
    """Action `act` at the end of strip `i`, but before its "again",
    which stays the strip's last tile."""
    s = strips(prog, key)[i]
    b = make_action(prog, act, s.when)
    acts = s.acts
    if acts and action_of(prog, acts[-1]) == "repeat":
        if act == "repeat":
            return
        acts.insert(len(acts) - 1, b)
    else:
        acts.append(b)


def set_action(prog, key, i, j, act):
    s = strips(prog, key)[i]
    s.acts[j] = make_action(prog, act, s.when)


def remove_action(prog, key, i, j):
    del strips(prog, key)[i].acts[j]


def set_number(prog, key, i, j, v):
    """Action `j` of strip `i` shows number `v` (a counter's minus keeps
    its sign); at `j` -1 its trigger ("reaches n")."""
    s = strips(prog, key)[i]
    if j < 0:
        if when_number(s.stmt) is not None:
            s.stmt["p"]["cond"]["p"]["n"] = v
        return
    b = s.acts[j]
    t = b.get("t")
    p = b.setdefault("p", {})
    if t == B.CALL:
        p["args"][0] = v
    elif t in ("sfx", "music", "actor_move", "tl_wait"):
        p["n"] = v
    elif t == "change_var":
        n = p.get("value")
        p["value"] = -v if _num(n) and n < 0 else v



# The edits that change what one strip shows, and no other's.
OF_ONE_STRIP = (add_rule, remove_rule, set_trigger, add_action, set_action, remove_action, set_number)

# -- counters (docs/junior_learning_2026-12.md §2.4) -------------------------------
# A counter is a variable the game keeps and shows as a picture: a `counter`
# block of the program's drawing code (its on_draw), which Junior writes
# from the level page's counters row, one a row in the game's top-left
# corner (COUNTER_AT), in the row's order. The block names the variable,
# the sheet tile, how it shows ("number": the picture and the number;
# "each": the picture once for each, ten at most) and the number it starts
# the game at. No block of Junior's resets a counter: only rules change it.

COUNTER_AT = (2, 2, 10)         # the first counter's x, y, and the next's step down
NUMBER, EACH = "number", "each"


def _drawing(prog, make=False):
    """The program's drawing code (its on_draw's body), made where `make`."""
    s = _hat(prog, LEVEL, "on_draw", make)
    return s.setdefault("c", []) if s is not None else None


def _is_counter(b):
    return isinstance(b, dict) and b.get("t") == "counter" and isinstance(_p(b).get("var"), str)


def counters(prog):
    """The counter blocks, in the row's order (the drawing's)."""
    return [b for b in _drawing(prog) or () if _is_counter(b)]


def counter_of(prog, var):
    """Variable `var`'s counter block, else None."""
    for b in counters(prog):
        if b["p"]["var"] == var:
            return b
    return None


def counted(prog, names=None):
    """The variables a rule's counter tiles are offered for: the counters',
    then an older copy's "score", which the starter drew itself."""
    out = [b["p"]["var"] for b in counters(prog)]
    if _SCORE not in out and _SCORE in (names if names is not None else B.collect_vars(prog)):
        out.append(_SCORE)
    return out


def _lay(prog):
    """Each counter at its place in the row's order."""
    x, y, dy = COUNTER_AT
    for k, b in enumerate(counters(prog)):
        b["p"]["x"] = x
        b["p"]["y"] = y + k * dy


def add_counter(prog, pic, show=NUMBER):
    """A new counter of sheet tile `pic`, starting at 0, after the others
    (at the drawing's end where there are none); its variable, new."""
    names = B.collect_vars(prog)
    taken = names + B.collect_lists(prog) + [B.proc_name(d) for d in B.collect_procs(prog)]
    var = B.unique_var_name(taken, "counter")
    prog.setdefault("vars", []).append(var)
    body = _drawing(prog, make=True)
    at = len(body)
    for k, b in enumerate(body):
        if _is_counter(b):
            at = k + 1
    body.insert(at, {"t": "counter", "p": {"var": var, "pic": pic, "show": show, "x": 0, "y": 0,
                                           "start": 0}})
    _lay(prog)
    return var


def remove_counter(prog, var):
    """Variable `var`'s counter gone from the drawing; the variable and the
    rules' tiles that change it stay, drawn as a plain score's."""
    body = _drawing(prog) or []
    for k, b in enumerate(body):
        if _is_counter(b) and b["p"]["var"] == var:
            del body[k]
            break
    _lay(prog)


def set_counter(prog, var, start=None, show=None):
    """Variable `var`'s counter starts at `start` and shows as `show`
    (each where given)."""
    b = counter_of(prog, var)
    if b is None:
        return
    if start is not None:
        b["p"]["start"] = start
    if show is not None:
        b["p"]["show"] = show


# -- the blocks behind the tiles (`blocks.level_program`) ---------------------------

_BODY = "body"                  # the proc that moves the hero each frame
# What a new game had before its tiles had these: the proc that opened its
# level, the variables it kept, and how its drawing drew one.
_OPEN = "open_level"
_OPEN_VARS = ("level", "started", "level_x", "level_y")
_OPEN_DRAW = ("draw_image", "camera", "draw_map", "draw_scene")


def lacks_blocks(prog):
    """Whether `prog` is a Junior game without the blocks behind the tiles:
    one with nothing in it, or one whose level its `open_level` opens."""
    procs = [B.proc_name(d) for d in B.collect_procs(prog)]
    if _OPEN in procs:
        return _BODY not in procs and not _taken_by_body(prog)
    return not (procs or any(s.get("c") for s in prog["scripts"])
                or any(prog.get(k) for k in ("vars", "lists", "objects")))


def _taken_by_body(prog):
    """Whether a variable of the game's own has a name those blocks use."""
    import level_body
    return any(v in level_body.VARS and v not in _OPEN_VARS for v in B.collect_vars(prog))


def give_blocks(prog, w, h, hero):
    """`prog` with a new game's blocks for its `w` x `h` canvas and its
    `hero`; its things, its rules, its sky and its counters kept."""
    new = B.level_program(w, h, hero)
    if _OPEN not in [B.proc_name(d) for d in B.collect_procs(prog)]:
        return new
    out = dict(prog)
    out["vars"] = new["vars"] + [v for v in prog.get("vars") or () if v not in new["vars"]]
    out["procs"] = new["procs"] + [d for d in prog["procs"] if B.proc_name(d) != _OPEN]
    for hat in ("on_update", "on_draw"):
        body = _hat(out, LEVEL, hat, make=True)["c"]
        fresh = _script(new["scripts"], hat)["c"]
        if hat == "on_draw":
            sky = [b for b in body if b.get("t") == "cls"]
            fresh = [sky[0] if sky and b["t"] == "cls" else b for b in fresh]
            mine = [b for b in body if b.get("t") not in _OPEN_DRAW + ("see_through", "cls")
                    and not (b.get("t") == "set_var" and _p(b).get("var") in _OPEN_VARS)]
            body[:] = fresh + mine
        else:
            body[:] = [b for b in body if _p(b).get("name") != _OPEN] + fresh
    return out


# -- reading it all --------------------------------------------------------------

def unreadable(prog):
    """The first statement or action Junior has no tile for, on any page,
    else None: while it is None, Junior reads every line of the cart."""
    for key, _tag in pages(prog):
        for s in strips(prog, key):
            if s.kind == GREY:
                return s.stmt
            for a in s.acts:
                if action_of(prog, a) is None:
                    return a
    return None


def page_of(prog, block):
    """The page whose strips hold `block` (a strip's statement or one of
    its actions), else None."""
    for key, _tag in pages(prog):
        for s in strips(prog, key):
            if s.stmt is block or any(a is block for a in s.acts or ()):
                return key
    return None
