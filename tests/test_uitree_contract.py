"""Both UI tree layers against one table: `native/moy_uitree/contract.json`
(every error code, node kind and prop, `takes=` value, role, retired name, app
field and verb of the UI API, docs/app_api_v1.md §3).

Each layer's facts (the codes its source raises, the kinds and props it
accepts, its `takes=` values and roles) are compared with the table, and every
difference is a line in `tests/uitree_contract/known.json`. The test fails
when a difference appears that the list lacks (a code the table has not, a
kind or prop the table has not, a new gap) and when a listed one is gone, so
the list only shrinks, by hand, with the fix that closes it.

Python: runtime/uitree/ (SCHEMA, TAKES, ROLES, the verbs' signatures).
Lua: runtime/run/uitree.lua (ui._contract(), read through a host Lua) and its back ends.
"""
import inspect
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CONTRACT = os.path.join(HERE, "uitree_contract")
for p in (ROOT, os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)

from board_config import runtime_file  # noqa: E402

with open(os.path.join(ROOT, "native", "moy_uitree", "contract.json"), encoding="utf-8") as _f:
    TABLE = json.load(_f)

PY_FILES = [str(runtime_file(f)) for f in
            ("uitree.py", "uitree_app.py", "uitree_c.py", "uitree_editor.py",
             "uitree_pics.py")] + \
           [os.path.join(ROOT, "tools", "uitree_check.py")]
LUA_FILES = [str(runtime_file("lua_ext.py").parent / f)
             for f in ("uitree.lua", "uitree_game.lua", "uitree_engine.lua", "uitree_check.lua")] + \
            [os.path.join(ROOT, "tools", "uitree_lua_check.py")]
# the engine's own checks, which every front raises (its compiler, the derives, the frame's
# focus and lending, and the declaration and build rules and the prop check every front marshals
# into, moy_uitree_check.c)
ENGINE_FILES = [os.path.join(ROOT, "native", "moy_uitree", f)
                for f in ("moy_uitree.c", "moy_uitree_lang.c", "moy_uitree_walk.c", "moy_uitree_check.c")]
CODE = re.compile(r'"([A-Z][0-9]{2})"')
# what a handler is handed and the roles an app's keys name: the engine's rules (moy_uitree_check.c,
# over the table's words, generated into moy_uitree_schema.h), which every front marshals into
ENGINE_TAKES = set(TABLE["takes"])
ENGINE_ROLES = {r for r, d in TABLE["roles"].items() if d["owner"] == "app"}

# Python stores a kind's head under a prop of SCHEMA; the table's head is positional
PY_HEAD = {"group": "caption", "label": "text", "dialog": "title", "info": "label", "empty": "title",
           "picture": "image", "progress": "value", "status": "text", "col": "text", "menu": "caption",
           "page": "title", "bubble": "text", "toast": "text"}


def _codes(paths):
    out = set()
    for p in paths:
        with open(p, encoding="utf-8") as f:
            out |= set(CODE.findall(f.read()))
    return out


def python_facts():
    import runtime  # noqa: F401  -- the flat module namespace
    import uitree as U
    kinds = {}
    for k, props in U.SCHEMA.items():
        ps = set(props) - {PY_HEAD.get(k)}
        if k == "page":                     # the page's title is a prop in the table, a head in Python
            ps = set(props)
        kinds[k] = ps
    action = set(inspect.signature(U.action).parameters) - {"name", "label", "fn"}
    hook = set(inspect.signature(U.hook).parameters) - {"name", "fn"}
    retired_live = set()
    for v in TABLE["retired"]["verbs"]:
        fn = getattr(U, v, None)
        if callable(fn) and "N04" not in inspect.getsource(fn):
            retired_live.add(v)
    verbs = {n for n in dir(U) if callable(getattr(U, n)) and not n.startswith("_")}
    verbs |= {n for n in TABLE["verbs"] if hasattr(U, n)}         # a verb that is an object (ui.pictures)
    if hasattr(U, "sys"):
        verbs.add("sys")
    return {"codes": _codes(PY_FILES + ENGINE_FILES), "kinds": kinds, "common": {"shown"}, "action": action, "hook": hook,
            "page": kinds["page"], "takes": ENGINE_TAKES, "roles": ENGINE_ROLES, "shell_roles": set(),
            "verbs": verbs, "retired_live": retired_live, "app": set(U.APP_FIELDS)}


def lua_facts():
    import uitree_lua_check as checker
    r = subprocess.run([checker.hostlua(), os.path.join(CONTRACT, "lua_tables.lua"), checker.LAYER],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    f = {"kinds": {}, "common": set(TABLE["common_props"]), "action": set(), "hook": set(), "page": set(),
         "app": set(), "takes": set(), "roles": set(), "shell_roles": set(), "verbs": set()}
    own = {}
    for line in r.stdout.splitlines():
        tag, *rest = line.split()
        if tag == "OWN":
            own[rest[0]] = rest[1] == "true"
        elif tag == "VERB":
            f["verbs"].add(rest[0])
    # a declaration's options, an app's fields, a page's, what a handler is handed and the roles
    # are the engine's rules' (moy_uitree_check.c over the table's words), which the layer marshals into
    f["action"], f["hook"] = set(TABLE["action_props"]), set(TABLE["hook_props"])
    f["app"] = {p for p, d in TABLE["app_fields"].items() if d.get("owner") != "shell"}
    f["page"] = set(TABLE["kinds"]["page"]["props"])
    f["takes"], f["roles"] = ENGINE_TAKES, ENGINE_ROLES
    with open(checker.LAYER, encoding="utf-8") as fh:
        src = fh.read()
    stubs = set(re.findall(r"^T\.(\w+) = (?:retired|not_here)\(", src, re.M))
    f["verbs"] -= stubs
    # the layer checks its props against the table (the C check), so what it builds is the table's
    # kinds and props, a verb's each, but where its OWN says it does not build one, and none of
    # the shell's own (every Lua page is an app's: the check refuses them, N09)
    for k, d in TABLE["kinds"].items():
        if (k in f["verbs"] or "made_by" in d) and not _shell(d):
            f["kinds"][k] = {p for p, pd in d["props"].items() if own.get("%s.%s" % (k, p), True) and not _shell(pd)}
    f["kinds"]["page"] = f["page"]
    f["codes"] = _codes(LUA_FILES + ENGINE_FILES)
    f["retired_live"] = {v for v in TABLE["retired"]["verbs"] if v in f["verbs"]}
    return f


def _shell(d):
    return d.get("owner") == "shell"


def differences(f, lang):
    """Every way the layer's facts differ from the table, one line each: the Lua layer's against
    an app's names alone, every Lua page being an app's."""
    out = []

    def ours(d):
        return lang == "python" or not _shell(d)
    codes = TABLE["codes"]
    mine = {c for c, d in codes.items() if d["fix"][lang] != "—"}
    for c in sorted(f["codes"] - set(codes)):
        out.append("code reserved, raised: %s" % c if c in TABLE["reserved_codes"] else "code not in the table: %s" % c)
    for c in sorted(mine - f["codes"]):
        out.append("code never raised: %s" % c)
    kinds = {k: d for k, d in TABLE["kinds"].items() if ours(d)}
    common = set(TABLE["common_props"])
    for k in sorted(set(f["kinds"]) - set(kinds)):
        why = " (retired: %s)" % TABLE["retired"]["kinds"][k] if k in TABLE["retired"]["kinds"] else ""
        out.append("kind not in the table: %s%s" % (k, why))
    for k in sorted(set(kinds) - set(f["kinds"])):
        out.append("kind missing: L%s %s" % (kinds[k]["level"], k))
    child = set(TABLE["child_props"])
    for p in sorted(f["common"] - common):
        out.append("prop on every kind, not in the table: %s" % p)
    for k in sorted(set(kinds) & set(f["kinds"])):
        want = {p for p, pd in kinds[k]["props"].items() if ours(pd)}
        have = f["kinds"][k] | f["common"]
        for p in sorted(have - want - f["common"] - child):
            out.append("prop not in the table: %s.%s" % (k, p))
        for p in sorted((want | (common if k != "page" else set())) - have):
            lvl = kinds[k]["props"][p]["level"] if p in kinds[k]["props"] else 1
            out.append("prop missing: L%s %s.%s" % (lvl, k, p))
    for name, table in (("action", "action_props"), ("hook", "hook_props")):
        want = set(TABLE[table])
        for p in sorted(f[name] - want):
            out.append("%s prop not in the table: %s" % (name, p))
        for p in sorted(want - f[name]):
            out.append("%s prop missing: %s" % (name, p))
    if f["app"] is not None:
        for p in sorted(f["app"] ^ {p for p, d in TABLE["app_fields"].items() if ours(d)}):
            out.append("app field %s: %s" % ("not in the table" if p in f["app"] else "missing", p))
    takes = TABLE["takes"]
    for t in sorted(f["takes"] - set(takes)):
        out.append("takes not in the table: %s" % t)
    for t in sorted(set(takes) - f["takes"]):
        out.append("takes missing: L%s %s" % (takes[t]["level"], t))
    roles = TABLE["roles"]
    app_roles = {r for r, d in roles.items() if d["owner"] == "app"}
    for r in sorted(f["roles"] - app_roles):
        out.append("role not in the table: %s" % r)
    for r in sorted(app_roles - f["roles"]):
        out.append("role missing: L%s %s" % (roles[r]["level"], r))
    verbs = dict({v: d["level"] for v, d in TABLE["verbs"].items()},
                 **{k: d["level"] for k, d in kinds.items() if "made_by" not in d})
    for v in sorted(set(verbs) - f["verbs"]):
        out.append("verb missing: L%s %s" % (verbs[v], v))
    for v in sorted(f["retired_live"]):
        out.append("retired verb still runs: %s (%s)" % (v, TABLE["retired"]["verbs"][v]))
    return out


def _known(lang):
    with open(os.path.join(CONTRACT, "known.json"), encoding="utf-8") as f:
        return json.load(f)[lang]


def _held(lang, facts):
    got = differences(facts, lang)
    known = _known(lang)
    new = sorted(set(got) - set(known))
    gone = sorted(set(known) - set(got))
    assert not new and not gone, (
        "the %s layer moved against the contract table.\nNew (fix the layer, or list it in "
        "tests/uitree_contract/known.json with why it holds):\n  %s\nGone (drop the line from known.json):\n  %s"
        % (lang, "\n  ".join(new) or "(none)", "\n  ".join(gone) or "(none)"))


def test_the_table_is_whole():
    codes = TABLE["codes"]
    assert len(codes) == 70
    for c, d in codes.items():
        assert re.fullmatch(r"[A-Z][0-9]{2}", c)
        assert d["meaning"] and d["stage"] and d["fix"]["python"] and d["fix"]["lua"], c
    assert not set(codes) & set(TABLE["reserved_codes"])
    for k, d in TABLE["kinds"].items():
        assert d["level"] in (1, 2, 3), k
        for p, pd in d["props"].items():
            assert pd["type"] and pd["level"] in (1, 2, 3), (k, p)
            assert p not in TABLE["retired"]["props"], (k, p)
    for k in TABLE["retired"]["kinds"]:
        assert k not in TABLE["kinds"]
    # every entry is built: a name only designed waits outside the table (it is add-only)
    assert '"designed"' not in json.dumps(TABLE)


def retired_dead_ends(table):
    """Each retired name whose replacement names what the table has not: a
    `prop=` no kind it names has (an action's where it names an action; its
    own kind's, else any, where it names none), a `takes="X"` that is no
    `takes=` value, a kind "on a KIND" or "a KIND node" names that is none."""
    kinds = table["kinds"]
    node = set(table["common_props"]) | set(table["child_props"])
    action = set(table["action_props"]) | set(table["hook_props"])
    every = node | action | {p for d in kinds.values() for p in d["props"]}
    out = []
    for sec, names in table["retired"].items():
        for name, why in names.items():
            own = name.partition("@")[2]
            named = [w for w in re.findall(r"\w+", why) if w in kinds]
            scope = {p for k in named for p in kinds[k]["props"]} | node if named else set()
            if "action" in why or own == "action":
                scope |= action
            if not scope:
                scope = set(kinds[own]["props"]) | node if own in kinds else every
            for p in re.findall(r"(\w+)=", why):
                if p not in scope:
                    out.append("%s %s: %s= is no prop there" % (sec, name, p))
            for t in re.findall(r'takes="(\w+)"', why):
                if t not in table["takes"]:
                    out.append("%s %s: takes=%r is no takes= value" % (sec, name, t))
            for k in re.findall(r"\bon an? (\w+)|\ban? (\w+) node\b", why):
                k = "".join(k)
                if k not in kinds:
                    out.append("%s %s: %s is no kind" % (sec, name, k))
    return out


def test_a_retired_name_points_at_a_name_the_table_has():
    assert retired_dead_ends(TABLE) == []
    dead = json.loads(json.dumps(TABLE))
    dead["retired"]["props"].update({"lit": "marked= (on a tool)", "below@scroll": "new="})
    assert retired_dead_ends(dead) == ["props lit: tool is no kind", "props below@scroll: new= is no prop there"]


def test_the_python_layer_holds_to_the_table():
    _held("python", python_facts())


def test_the_lua_layer_holds_to_the_table():
    _held("lua", lua_facts())


def test_the_python_layer_answers_the_queries():
    import runtime  # noqa: F401
    import uitree as U
    for q in TABLE["queries"]:
        if q != "about":
            assert callable(getattr(U, q, None)), q


def test_the_lists_name_no_line_twice():
    for lang in ("python", "lua"):
        known = _known(lang)
        assert len(known) == len(set(known)), lang


if __name__ == "__main__":       # the lists as they stand, to compare by hand
    for lang, fn in (("python", python_facts), ("lua", lua_facts)):
        print("== " + lang)
        print("\n".join(differences(fn(), lang)))
