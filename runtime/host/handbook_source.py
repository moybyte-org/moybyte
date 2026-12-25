# Map (grep -n a name to jump there):
#   tab_labels               the Editor's tab names a page may cite
#   expand_cheats            a page's cheat-sheet tokens expanded
#   profile_for_board        the board profile a page's on= conditions read
#   plain                    markdown as the Handbook's plain text
#   verbs                    the verb tables of docs/api_reference.md
#   names                    every verb name the tables hold
#   pages                    a markdown source as the Handbook's pages
#   verb_pages               a page per verb, with its example and notes
#   collect                  every page from the checkout
#   build                    the deflated pages a board freezes
#   pictures                 the pictures the pages show
"""The Handbook's pages built from their sources (host-only: no board stages
runtime/host/). `build` is the data a board freezes as `handbook_data`
(tools/handbook_build.py writes the module); `handbook_book` builds it in
memory from the checkout where none is frozen. Each page is raw-deflated
JSON on its own, so a page read inflates that page alone.

The pages:

  * the verb reference from `docs/api_reference.md`: a page per verb of its
    `| call | does |` tables (and the lifecycle hooks'), its signatures and
    its paragraph as the doc writes them, with the example, the picture
    and the Python and Lua notes `docs/handbook/verbs.md` gives it;
  * Start here (`docs/handbook/start.md`): the console as a new player
    meets it, after it the Shortcuts page, generated from the console's key
    table (`runtime/host/shortcuts.py`);
  * the first-game chapters (`docs/handbook/first_game.md`) and the tricks
    (`docs/handbook/tricks.md`);
  * the sample sprites and room the pictures draw with, the Handbook's
    identity cart's (`system_carts/moybyte.handbook.moy`).

The sources' shape:

    ## Page title                  a page (verbs.md: `## name`, a verb)
    <!-- id=hero tab=paint card=ch1 example_cart=... on=desk -->
                                   its id, the Editor tab its "?" opens, its
                                   title-card picture (`card`), its recipe
                                   example cart (`example_cart`), and optional
                                   board gate (`on=desk|handheld|touch|keys|pad|sd`)
    words before the first ###     the chapter's title-card step (step 0)
    ### Step title                 a step; the words under it its paragraph
    Goal: ...                      what the chapter makes (title-card goal)
    Moy: ...                       Moy's speech bubble
    <!-- moy=tip|cheer|think|surprised|worried|wary|focus -->
                                   Moy's expression for that step's speech bubble
    Try: ...                       a separate "Try it" nudge box
    {key:ACTION}                   this board's control for ACTION from
                                   runtime/host/shortcuts.py (ok, back, menu,
                                   tasks, more, pause, handbook, select_all,
                                   move, step) as a sentence-starting phrase
    {tab:ID}                       an Editor tab by its editor_ui.TABS id,
                                   labelled the way this board labels it
    <!-- on=TAG --> ... <!-- /on -->
                                   words (or a whole step) shown only on boards
                                   matching TAG (desk, handheld, touch, keys,
                                   pad, sd)
    {cheat:palette|buttons|blocks} generated cheat-sheet tables from chrome.NAMES,
                                   blocks_catalog.BUTTONS, and the blocks' categories
    ```python picture frames=30    its code: `picture` draws it on the
    ...                             160x120 stage after that many frames
    ```                             (a verb's example always, but `text`),
                                    `cart` runs it in tests as a whole cart
    Python: ... / Lua: ...         a note for one language (verbs.md)
    Arg: name -- description       verb argument row (verbs.md); a verb
                                    with none lists the arguments its
                                    signature lets a cart leave out
    See: id1, id2                  verb See also chips (verbs.md)
    *Name*                         a name the console shows (an app, a tab,
                                    a row, a key): the page shows it bare,
                                    and `names` lists it for the tests
    <!-- picture=NAME -->          the step's picture: docs/handbook/pictures/
                                    NAME.moyimg, a frame of the console
                                    (tools/handbook_pictures.py)
    [words](#id)                   a link to page `id`: the page shows the
                                    words as a link (between LINK_OPEN and
                                    LINK_CLOSE, the step's "l" naming the
                                    pages in order) and following it opens
                                    that page; a link to no page fails the build
    `code`                         inline code: the page draws it on a well
                                    (between CODE_OPEN and CODE_CLOSE)
    - item                         a list's item (or `* item`), each its own
                                    line under a bullet (BULLET), the lines of
                                    one list a line apart, not a paragraph
"""

import json
import os
import re
import zlib

# The checkout this file sits in (runtime/host/).
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
API = os.path.join("docs", "api_reference.md")
BOOK = os.path.join("docs", "handbook")
PICTURES = os.path.join(BOOK, "pictures")
CART = os.path.join("system_carts", "moybyte.handbook.moy")
PARTS = (("start", "start.md"), ("first", "first_game.md"), ("tricks", "tricks.md"), ("cheats", "cheats.md"))
# The part the generated Shortcuts page closes.
SHORTCUTS_PART = "start"

# The window each page is deflated with: a page is a few hundred bytes, and
# the inflater's window is RAM on a board.
WBITS = 10

# The reference's sections whose verbs a cart calls by name (the rest -- the
# moybyte module, a compiled cart's imports -- are the app guide's).
SECTIONS = ("The shape of a cart", "Drawing", "Sprites, sheets & tilemaps",
            "Scroll layers", "Scenes", "Input", "Multiplayer", "Pins",
            "Audio", "State & utility")
SKIP_SUBS = ("Moybyte-side verbs",)
# The event world's verbs, a page each for those docs/handbook/verbs.md names;
# The Event World (docs/handbook/cheats.md) has them all.
WORLD_SUB = "The event world (`moybyte.world`)"
GROUP = {"The shape of a cart": "Lifecycle", "Sprites, sheets & tilemaps": "Sprites and maps",
         "State & utility": "State and utility", "Files": "Files",
         "The event world": "Actors"}

_CODE = re.compile(r"`([^`]+)`")
# A link in a page's words, [words](#id), and the marks the prose view draws
# its words between (moy_ui_api.h's MOY_UI_LINK_OPEN and MOY_UI_LINK_CLOSE).
_LINK = re.compile(r"\[([^\]]+)\]\(#([\w.-]+)\)")
LINK_OPEN, LINK_CLOSE = "\x01", "\x02"
# Inline code and a list item's lead as the prose view draws them
# (moy_ui_api.h's MOY_UI_CODE_OPEN and MOY_UI_CODE_CLOSE; a paragraph that
# opens with BULLET is an item).
CODE_OPEN, CODE_CLOSE = "\x06", "\x07"
BULLET = "\u2022 "
_ITEM = re.compile(r"[-*] (?=\S)")
COND_OPEN, COND_SEP, COND_CLOSE = "\x03", "\x04", "\x05"
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*")
# A name the console shows, marked in a page's words: *Name*.
_SHOWN = re.compile(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])")
_KEY_TOK = re.compile(r"\{key:(\w+)\}")
_TAB_TOK = re.compile(r"\{tab:(\w+)\}")
_CHEAT_TOK = re.compile(r"\{cheat:(\w+)\}")

# Valid board-condition tags for `<!-- on=... -->` and page-level `on=`.
ON_TAGS = ("desk", "handheld", "touch", "keys", "pad", "sd")
# Valid Moy expression names for `<!-- moy=... -->` (rendered from pixel_rig.py).
MOY_POSES = ("tip", "cheer", "think", "surprised", "worried", "wary", "focus")

# Cheat-sheet Blocks category -> Python verbs/description, in the cheat sheet's
# order (every catalogue category: `tests/test_handbook_guards.py`).
_BLOCKS_PY = {
    "events": "[_init](#v._init), [_update](#v._update), [_draw](#v._draw)",
    "control": "`if`, loops, timers",
    "draw": "[cls](#v.cls), [rect](#v.rect), [circ](#v.circ), [print](#v.print), [map](#v.map)",
    "input": "[btn](#v.btn), [btnp](#v.btnp)",
    "variables": "names at the top of your file (with `global` inside functions)",
    "lists": "Python lists (`[]`, `append`, `for`)",
    "actors": "[spr](#v.spr), [sspr](#v.sspr)",
    "looks": "[pal](#v.pal), [palt](#v.palt), [camera](#v.camera)",
    "operators": "`+`, `-`, `*`, `//`, [rnd](#v.rnd)",
    "sound": "[sfx](#v.sfx), [music](#v.music), [beep](#v.beep)",
    "myblocks": "`def` functions you write yourself",
}


def tab_labels():
    """Editor tab labels per mode (`handheld` and `desk`), read directly from
    runtime/editors/editor_ui.py and runtime/editors/editor_panes.py."""
    from runtime import editor_panes, editor_ui
    hh = dict(editor_ui.ui.LABELS["TABS"]) if hasattr(editor_ui, "ui") and hasattr(editor_ui.ui, "LABELS") else None
    if not hh:
        hh = {"cards": "Config", "blocks": "Blocks", "code": "Code", "paint": "Sprites",
              "map": "Map", "scene": "Scene", "music": "Music"}
    ws_labels = {k: lbl for k, lbl, _i in editor_panes.WORKSPACES}
    tab_to_ws = {tab: ws_labels[wsk] for wsk, tab in editor_panes.HOME_TAB.items() if wsk in ws_labels}
    desk = {}
    for tid in editor_ui.TABS:
        desk[tid] = tab_to_ws.get(tid) or editor_panes.CONTENTS[tid][0]
    return {"handheld": hh, "desk": desk}


def _cheat_text(kind):
    """Generated cheat-sheet text from the console's canonical tables."""
    if kind == "palette":
        from runtime import chrome
        by_idx = {}
        for name, idx in chrome.NAMES.items():
            if idx < 16 and idx not in by_idx:
                by_idx[idx] = name.replace("_", " ")
        return ", ".join("%d %s" % (i, by_idx[i]) for i in sorted(by_idx)) + "."
    if kind == "buttons":
        from runtime import blocks_catalog
        btns = ["'%s'" % b for b in blocks_catalog.BUTTONS]
        return ", ".join(btns[:-1]) + ", and " + btns[-1]
    if kind == "blocks":
        from runtime import block_editor_ui
        lines = []
        for cid in _BLOCKS_PY:
            label = block_editor_ui.cat_word(cid)
            desc = _BLOCKS_PY.get(cid, "")
            lines.append("- *%s* -> %s" % (label, desc) if desc else "- *%s*" % label)
        return "\n".join(lines)
    raise SystemExit("unknown {cheat:%s} token" % kind)


def expand_cheats(text):
    return _CHEAT_TOK.sub(lambda m: _cheat_text(m.group(1)), text)


def profile_for_board(board):
    """Build profile for a board id, board dir path, or `"web"`.
    Returns {desk, handheld, touch, keys, pad, sd, host, moy_size}."""
    if board == "web":
        return {"desk": True, "handheld": False, "touch": True, "keys": True,
                "pad": False, "sd": False, "host": "browser", "moy_size": "close"}
    import sys
    tools_dir = os.path.join(ROOT, "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import board_caps
    from pathlib import Path
    p = Path(board)
    if not p.is_dir():
        found = None
        for bdir in sorted((Path(ROOT) / "firmware").iterdir()):
            toml = bdir / "board.toml"
            if toml.is_file():
                txt = toml.read_text(encoding="utf-8")
                if re.search(r'ota\s*=\s*"%s"' % re.escape(board), txt):
                    found = bdir
                    break
        if found is None:
            raise SystemExit("handbook_source: unknown board %r" % (board,))
        p = found
    caps = board_caps.caps(p)
    desk = "desktop" in caps
    handheld = not desk
    touch = "touch" in caps or "check:touch" in caps
    sd = "sd" in caps
    tdeck = "trackball" in caps
    pad = handheld and not tdeck and not touch
    keys = desk or tdeck
    host = "tdeck" if tdeck else ("pad" if pad else ("keys" if desk else "touch"))
    return {"desk": desk, "handheld": handheld, "touch": touch, "keys": keys,
            "pad": pad, "sd": sd, "host": host, "moy_size": "close"}


def _profile_tags(profile):
    tags = set()
    for k in ON_TAGS:
        if profile.get(k):
            tags.add(k)
    if profile.get("host"):
        tags.add("host:" + profile["host"])
    return tags


def _on_matches(expr, tags):
    if not expr:
        return True
    parts = [p.strip() for p in expr.split(",") if p.strip()]
    return any(p in tags for p in parts)


def _resolve_tokens(text, host, desk, tabs_map, shortcuts_mod):
    if "{key:" in text:
        text = _KEY_TOK.sub(lambda m: shortcuts_mod.action_phrase(m.group(1), host), text)
    if "{tab:" in text:
        lbls = tabs_map["desk" if desk else "handheld"]
        text = _TAB_TOK.sub(lambda m: lbls[m.group(1)], text)
    return text


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def plain(md):
    """A table cell's Markdown as the words a page shows."""
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    md = md.replace("**", "").replace("`", "").replace("\\|", "|")
    md = re.sub(r"(?<![A-Za-z0-9])\*([^*]+)\*", r"\1", md)
    md = re.sub(r"\s*(—\s*)?(moy core's, )?[Ss]ee below\.?", "", md)
    return md.replace("<br>", " ").strip()


def _section(title):
    t = re.sub(r"\s*\(.*$", "", title).strip()
    for s in SECTIONS:
        if t == s or t.startswith(s):
            return s
    return None


def verbs(text):
    """The verbs of the API doc's tables, in its order: [{name, group,
    sigs, words, also}], a name's rows (`scene()`, `scene(name)`) one verb."""
    out = []
    by = {}
    sec = sub = None
    cols = None
    for ln in text.split("\n"):
        if ln.startswith("## "):
            sec, sub, cols = _section(ln[3:]), None, None
            continue
        if ln.startswith("### "):
            sub, cols = ln[4:].strip(), None
            continue
        if not ln.startswith("|") or sec is None or sub in SKIP_SUBS:
            cols = None if not ln.startswith("|") else cols
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", ln.strip())[1:-1]]
        if cols is None:
            cols = cells if cells and cells[0] in ("call", "hook") else False
            continue
        if not cols or set(cells[0]) <= set("-: "):
            continue
        codes = _CODE.findall(cells[0])
        if not codes:
            continue
        names = []
        for c in codes:
            m = _NAME.match(c.strip())
            if m and m.group(0) not in names:
                names.append(m.group(0))
        if not names:
            continue
        words = plain(" ".join(cells[1:])) if cols[0] == "hook" else plain(cells[1])
        if cols[0] == "hook" and len(cells) > 2:
            words = plain(cells[1]).capitalize() + ". " + plain(cells[2]).capitalize() + "."
        name = names[0]
        v = by.get(name)
        if v is not None and sub == WORLD_SUB:
            continue                # load_scene: its page is Scenes'
        if v is None:
            grp = GROUP.get(sub.split(" (")[0] if sub else "", None) or GROUP.get(sec, sec)
            v = by[name] = {"name": name, "group": grp, "sigs": [],
                            "words": [], "also": [], "world": sub == WORLD_SUB}
            out.append(v)
        v["sigs"].extend(c for c in codes if _NAME.match(c.strip()))
        v["words"].append(words)
        for n in names[1:]:
            if n not in v["also"] and n != name:
                v["also"].append(n)
    # A dotted name (`prefs.get`) answers to its head too, where no verb
    # has that name.
    for v in out:
        head = v["name"].split(".")[0]
        if head != v["name"] and head not in by and head not in v["also"]:
            v["also"].append(head)
            by[head] = v
    return out


def names(text):
    """The names a source's words mark as the console's (`*Name*`), in
    their order, each once."""
    out = []
    code = False
    for ln in text.split("\n"):
        if ln.startswith("```"):
            code = not code
            continue
        if code:
            continue
        for n in _SHOWN.findall(ln):
            if n not in out:
                out.append(n)
    return out


def _meta(ln):
    m = re.match(r"<!--(.*)-->", ln.strip())
    if not m:
        return None
    out = {}
    for part in m.group(1).split():
        k, _, v = part.partition("=")
        out[k] = v
    return out


def _flags(info):
    out = {}
    for w in info.split()[1:]:
        k, _, v = w.partition("=")
        out[k] = int(v) if v else True
    return out


_MARKS = ("Try: ", "Goal: ", "Moy: ", "Python: ", "Lua: ", "Arg: ", "See: ")


def _item(t):
    """A list item's line `t` (`- words` or `* words`, after any board
    condition's mark) with its lead turned to BULLET, else None."""
    pre = ""
    if t.startswith(COND_OPEN) and COND_SEP in t:
        pre, t = t[:t.index(COND_SEP) + 1], t[t.index(COND_SEP) + 1:]
    m = _ITEM.match(t)
    return pre + BULLET + t[m.end():] if m else None


def _paras(lines):
    """Lines of prose as paragraphs, a blank line between two; a line that
    opens with a mark (`Try: `, `Lua: `, ...) or a list's lead (`- `)
    starts a paragraph of its own, an item's opening with BULLET; inline
    `code` between CODE_OPEN and CODE_CLOSE."""
    out, cur = [], []
    for ln in lines + [""]:
        t = ln.strip()
        item = _item(t)
        if cur and (t.startswith(_MARKS) or item is not None):
            out.append(" ".join(cur))
            cur = []
        if t:
            cur.append(item if item is not None else t)
        elif cur:
            out.append(" ".join(cur))
            cur = []
    return [_CODE.sub(CODE_OPEN + r"\1" + CODE_CLOSE, p) for p in out]


def _words(paras):
    """Paragraphs as a prose view's words: a blank line between two, the
    items of one list a line apart."""
    out = ""
    for i, p in enumerate(paras):
        if i:
            out += "\n" if _is_item(p) and _is_item(paras[i - 1]) else "\n\n"
        out += p
    return out


def _is_item(p):
    return p.startswith(BULLET) or (p.startswith(COND_OPEN) and BULLET in p[:p.find(COND_SEP) + 2])


def _extract_links(text):
    links = _LINK.findall(text)
    if links:
        return _LINK.sub(LINK_OPEN + r"\1" + LINK_CLOSE, text), [pid for _w, pid in links]
    return text, []


def _validate_tokens(text, where, tabs_ids, key_actions):
    for act in _KEY_TOK.findall(text):
        if act not in key_actions:
            raise SystemExit("%s: unknown {key:%s}" % (where, act))
    for tid in _TAB_TOK.findall(text):
        if tid not in tabs_ids:
            raise SystemExit("%s: unknown {tab:%s}" % (where, tid))


def pages(text, where, profile=None):
    """The pages of one source: [{id, title, tab, on, card, example_cart,
    steps: [{h, p, c, pic, f, cart, py, lua, goal, gl, moy, moy_p, ml, try,
    tl, args, see, on}]}]. When `profile` is given, `on=` pages/blocks are
    filtered and `{key:...}` / `{tab:...}` tokens are resolved for that board."""
    import shortcuts as _sc
    tabs_map = tab_labels()
    tabs_ids = set(tabs_map["handheld"].keys())
    key_actions = set(_sc.ACTIONS)
    tags = _profile_tags(profile) if profile is not None else None

    text = expand_cheats(text)
    out = []
    page = step = None
    prose = []
    code = None
    cond_stack = []             # active <!-- on=TAG --> tags
    step_conds = []             # tags seen on every content line of current step

    def close_step():
        nonlocal step_conds
        if step is not None:
            notes = []
            args = []
            for p in _paras(prose):
                if p.startswith("Lua: "):
                    step["lua"] = p[5:]
                elif p.startswith("Python: "):
                    step["py"] = p[8:]
                elif p.startswith("Goal: "):
                    g, gl = _extract_links(p[6:])
                    step["goal"] = g
                    if gl:
                        step["gl"] = gl
                elif p.startswith("Moy: "):
                    m, ml = _extract_links(p[5:])
                    step["moy_p"] = m
                    if ml:
                        step["ml"] = ml
                elif p.startswith("Try: "):
                    t, tl = _extract_links(p[5:])
                    step["try"] = t
                    if tl:
                        step["tl"] = tl
                elif p.startswith("Arg: "):
                    body = p[5:]
                    if " -- " in body:
                        nm, desc = body.split(" -- ", 1)
                    elif ": " in body:
                        nm, desc = body.split(": ", 1)
                    else:
                        nm, desc = body, ""
                    args.append([nm.strip(), desc.strip()])
                elif p.startswith("See: "):
                    step["see"] = [w.strip() for w in p[5:].split(",") if w.strip()]
                else:
                    notes.append(p)
            if args:
                step["args"] = args
            words, links = _extract_links(_words(notes))
            if links:
                step["l"] = links
            step["p"] = words
            if profile is not None:
                for k in ("p", "goal", "moy_p", "try", "py", "lua"):
                    if step.get(k):
                        step[k] = _resolve_tokens(step[k], profile["host"], profile["desk"], tabs_map, _sc)
            else:
                if step_conds and len(set(step_conds)) == 1 and step_conds[0]:
                    # Whole step gated by one <!-- on=TAG --> block.
                    step["on"] = step_conds[0]
                    prefix = COND_OPEN + step_conds[0] + COND_SEP
                    if step["p"].startswith(prefix) and step["p"].endswith(COND_CLOSE):
                        step["p"] = step["p"][len(prefix):-1]
            # Drop steps that became completely empty after board filtering.
            if profile is not None and not any(step.get(k) for k in ("p", "c", "img", "cv", "goal", "moy_p", "try", "args")):
                if page is not None and page["steps"] and page["steps"][-1] is step:
                    page["steps"].pop()
        prose[:] = []
        step_conds = []

    for ln in text.split("\n"):
        if code is not None:
            if ln.startswith("```"):
                step["c"] = "\n".join(code) + "\n"
                code = None
            else:
                code.append(ln)
            continue
        if ln.startswith("## "):
            close_step()
            cond_stack.clear()
            page = {"title": ln[3:].strip(), "steps": []}
            out.append(page)
            step = None
            continue
        if page is None:
            continue
        stripped = ln.strip()
        if stripped == "<!-- /on -->":
            if cond_stack:
                cond_stack.pop()
            continue
        meta = _meta(ln)
        if meta is not None and "on" in meta and len(meta) == 1 and "id" not in meta:
            cond_stack.append(meta["on"])
            continue
        # If filtering for a profile and inside a non-matching <!-- on=... --> block, skip.
        if tags is not None and any(not _on_matches(c, tags) for c in cond_stack):
            continue
        if meta is not None and any(k in meta for k in ("picture", "canvas", "moy", "annotate")):
            if step is None:
                step = {"h": ""}
                page["steps"].append(step)
            if cond_stack:
                step_conds.append(cond_stack[-1])
            else:
                step_conds.append("")
            if "picture" in meta:
                step["img"] = meta["picture"]
            if "canvas" in meta:
                step["cv"] = meta["canvas"]
            if "moy" in meta:
                if meta["moy"] not in MOY_POSES:
                    raise ValueError("%s: unknown moy pose %r (expected one of %s)"
                                     % (where, meta["moy"], ", ".join(MOY_POSES)))
                step["moy"] = meta["moy"]
            if "annotate" in meta:
                step["ann"] = meta["annotate"]
            continue
        if meta is not None:
            page.update(meta)
            continue
        if ln.startswith("### "):
            close_step()
            cond_stack.clear()
            step = {"h": ln[4:].strip()}
            page["steps"].append(step)
            continue
        if step is None:
            if not stripped:
                continue
            step = {"h": ""}
            page["steps"].append(step)
        if where != "verbs":
            ln = _SHOWN.sub(r"\1", ln)
        if ln.startswith("```"):
            fl = _flags(ln[3:])
            step["pic"] = 1 if fl.get("picture") or (where == "verbs" and not fl.get("text")) else 0
            step["f"] = int(fl.get("frames", 1))
            if fl.get("cart"):
                step["cart"] = 1
            code = []
            continue
        _validate_tokens(ln, where, tabs_ids, key_actions)
        if stripped:
            if cond_stack:
                step_conds.append(cond_stack[-1])
                if tags is None:
                    ln = COND_OPEN + cond_stack[-1] + COND_SEP + ln.strip() + COND_CLOSE
            else:
                step_conds.append("")
        prose.append(ln)
    close_step()
    for p in out:
        if "id" not in p and where != "verbs":
            raise SystemExit("%s: page %r has no <!-- id=... -->" % (where, p["title"]))
    if tags is not None:
        out = [p for p in out if _on_matches(p.get("on", ""), tags)]
    return out


def _optional_args(sigs):
    """[name, words] for each argument a signature gives a default, so a
    cart may leave it out: the verb page's words for one verbs.md has no
    `Arg:` line for."""
    out = []
    seen = set()
    for sig in sigs:
        inner = sig[sig.find("(") + 1:sig.rfind(")")]
        for part in inner.split(","):
            if "=" not in part:
                continue
            nm, dv = (x.strip() for x in part.split("=", 1))
            if nm in seen:
                continue
            seen.add(nm)
            out.append([nm, "can be left out" if dv == "None" else "%s when left out" % dv])
    return out


def verb_pages(api_text, ex_text, profile=None):
    """The verb reference: a page per verb of the API doc, the examples'
    file adding each its example, picture and notes. A verb the examples
    name that the doc has not is an error: the doc is the source."""
    vs = verbs(api_text)
    known = dict((v["name"], v) for v in vs)
    ex = dict((p["title"], p) for p in pages(ex_text, "verbs", profile=profile))
    for name in ex:
        if name not in known:
            raise SystemExit("%s names %r, which %s has no row for"
                             % (os.path.join(BOOK, "verbs.md"), name, API))
    # Group map for default "See also" chips when verbs.md does not list explicit ones.
    by_group = {}
    for v in vs:
        if v["world"] and v["name"] not in ex:
            continue
        by_group.setdefault(v["group"], []).append("v." + v["name"])
    out = []
    for v in vs:
        step = {"h": "\n".join(v["sigs"]), "p": " ".join(v["words"])}
        e = ex.get(v["name"])
        if e is None and v["world"]:
            continue
        also = list(v["also"])
        if e is not None:
            also.extend(a for a in e.get("also", "").split(",") if a and a not in also)
            for s in e["steps"]:
                for k in ("c", "pic", "f", "py", "lua", "try", "tl", "args", "see", "moy", "moy_p", "ml", "goal", "gl", "ann"):
                    if k in s:
                        step[k] = s[k]
                if s.get("p"):
                    step["p"] += "\n\n" + s["p"]
                if s.get("l"):
                    step["l"] = list(step.get("l", ())) + list(s["l"])
        pid = "v." + v["name"]
        said = set(a[0] for a in step.get("args", ()))
        opt = [a for a in _optional_args(v["sigs"]) if a[0] not in said]
        if opt:
            step["args"] = list(step.get("args", ())) + opt
        if not step.get("see"):
            peers = [p for p in by_group.get(v["group"], ()) if p != pid]
            if peers:
                step["see"] = peers[:4]
        out.append({"id": pid, "title": v["name"], "group": v["group"],
                    "also": also, "steps": [step]})
    return out


def collect(root=ROOT, profile=None):
    """Every page, in the book's order: (kind, page)."""
    global ROOT
    ROOT = root
    out = []
    import shortcuts
    for kind, fname in PARTS:
        for p in pages(_read(BOOK, fname), fname, profile=profile):
            out.append((kind, p))
        if kind == SHORTCUTS_PART:
            out.append((kind, shortcuts.page(host=profile["host"] if profile else None)))
    for p in verb_pages(_read(API), _read(BOOK, "verbs.md"), profile=profile):
        out.append(("verbs", p))
    return out


def _deflate(body):
    comp = zlib.compressobj(9, zlib.DEFLATED, -WBITS)
    return comp.compress(body) + comp.flush()


def build(root=ROOT, profile=None):
    """The book as the frozen module holds it: {INDEX, BOOK, WBITS, SHEET,
    MAP, PICS} (plus KEYS and TABS on unprofiled host builds for runtime
    resolution). INDEX is a line a page, tab-separated: id, kind, group,
    title, the Editor tab, the other names it answers to (space-separated),
    the offset and the length of its body in BOOK, and optional `on` tag."""
    import shortcuts
    lines = []
    blob = bytearray()
    seen = set()
    pages_ = collect(root, profile=profile)
    ids = set(p["id"] for _k, p in pages_)
    pics = pictures(root)
    needed_pics = set()
    for _k, p in pages_:
        for st in p["steps"]:
            for to in (list(st.get("l", ())) + list(st.get("tl", ()))
                       + list(st.get("ml", ())) + list(st.get("gl", ()))
                       + list(st.get("see", ()))):
                if to not in ids:
                    raise SystemExit("page %r links to %r, which no page is" % (p["id"], to))
            if st.get("img"):
                if st["img"] not in pics:
                    raise SystemExit("page %r shows picture %r, which %s has not" % (p["id"], st["img"], PICTURES))
                needed_pics.add(st["img"])
            if p.get("card"):
                if p["card"] not in pics:
                    raise SystemExit("page %r shows card %r, which %s has not" % (p["id"], p["card"], PICTURES))
                needed_pics.add(p["card"])
    if profile is not None:
        moy_prefix = "moy_" + profile["moy_size"] + "_"
        if "ch5" in pics:
            needed_pics.add("ch5")
        for name in pics:
            if name.startswith(moy_prefix):
                needed_pics.add(name)
        pics = {k: v for k, v in pics.items() if k in needed_pics}
    for kind, p in pages_:
        pid = p["id"]
        if pid in seen:
            raise SystemExit("two pages are %r" % pid)
        seen.add(pid)
        payload = {"t": p["title"], "s": p["steps"]}
        if p.get("card"):
            payload["card"] = p["card"]
        if p.get("example_cart"):
            payload["cart"] = p["example_cart"]
        if p.get("on") and profile is None:
            payload["on"] = p["on"]
        body = _deflate(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        lines.append("\t".join((pid, kind, p.get("group", "").replace("_", " "), p["title"], p.get("tab", ""),
                                " ".join(p.get("also", ())), str(len(blob)), str(len(body)),
                                "" if profile is not None else p.get("on", ""))))
        blob += body
    out = {"INDEX": "\n".join(lines), "BOOK": bytes(blob), "WBITS": WBITS,
           "SHEET": _read(CART, "sprites.moygfx"), "MAP": _read(CART, "map.moymap"), "PICS": pics}
    if profile is None:
        out["KEYS"] = shortcuts.action_table()
        out["TABS"] = tab_labels()
    return out


def pictures(repo=ROOT):
    """The pictures a step may show, {name: (w, h, its MOY64 indices
    raw-deflated at WBITS)}: each docs/handbook/pictures/NAME.moyimg of the
    checkout `repo`."""
    from runtime import moyimg
    out = {}
    d = os.path.join(repo, PICTURES)
    for fn in sorted(os.listdir(d)) if os.path.isdir(d) else ():
        if fn.endswith(".moyimg"):
            img = moyimg.decode_moyimg(_read(PICTURES, fn))
            w, h, pix = img
            out[fn[:-len(".moyimg")]] = (w, h, _deflate(bytes(pix)))
    return out
