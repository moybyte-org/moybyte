"""The Handbook's pages built from their sources (host-only: no board stages
runtime/host/). `build` is the data a board freezes as `handbook_data`
(tools/handbook_build.py writes the module); `handbook_book` builds it in
memory from the checkout where none is frozen. Each page is raw-deflated
JSON on its own, so a page read inflates that page alone.

The pages:

  * the verb reference from `docs/moy_cart_api.md`: a page per verb of its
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
    <!-- id=hero tab=paint -->      its id and the Editor tab its "?" opens
    ### Step title                 a step; the words under it its paragraph
    ```python picture frames=30    its code: `picture` draws it on the
    ...                             160x120 stage after that many frames
    ```                             (a verb's example always, but `text`),
                                    `cart` runs it in tests as a whole cart
    Python: ... / Lua: ...         a note for one language (verbs.md)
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
"""

import json
import os
import re
import zlib

# The checkout this file sits in (runtime/host/).
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
API = os.path.join("docs", "moy_cart_api.md")
BOOK = os.path.join("docs", "handbook")
PICTURES = os.path.join(BOOK, "pictures")
CART = os.path.join("system_carts", "moybyte.handbook.moy")
PARTS = (("start", "start.md"), ("first", "first_game.md"), ("tricks", "tricks.md"), ("cheats", "cheats.md"))
# The part the generated Shortcuts page closes.
SHORTCUTS_PART = "start"

# The window each page is deflated with: a page is a few hundred bytes, and
# the inflater's window is RAM on a board.
WBITS = 10

# The API doc's sections whose verbs a cart calls by name (the rest -- the
# moybyte module, a compiled cart's imports -- are the app guide's).
SECTIONS = ("The shape of a cart", "Drawing", "Sprites, sheets & tilemaps",
            "Scroll layers", "Scenes", "Input", "Multiplayer", "Pins",
            "Audio", "State & utility")
SKIP_SUBS = ("Moybyte-side verbs",)
GROUP = {"The shape of a cart": "Lifecycle", "Sprites, sheets & tilemaps": "Sprites and maps",
         "State & utility": "State and utility", "Files": "Files"}

_CODE = re.compile(r"`([^`]+)`")
# A link in a page's words, [words](#id), and the marks the prose view draws
# its words between (moy_ui_api.h's MOY_UI_LINK_OPEN and MOY_UI_LINK_CLOSE).
_LINK = re.compile(r"\[([^\]]+)\]\(#([\w.-]+)\)")
LINK_OPEN, LINK_CLOSE = "\x01", "\x02"
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*")
# A name the console shows, marked in a page's words: *Name*.
_SHOWN = re.compile(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])")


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
        if v is None:
            grp = GROUP.get(sub.split(" (")[0] if sub else "", None) or GROUP.get(sec, sec)
            v = by[name] = {"name": name, "group": grp, "sigs": [],
                            "words": [], "also": []}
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


def _paras(lines):
    """Lines of prose as paragraphs, a blank line between two."""
    out, cur = [], []
    for ln in lines + [""]:
        if ln.strip():
            cur.append(ln.strip())
        elif cur:
            out.append(" ".join(cur))
            cur = []
    return out


def pages(text, where):
    """The pages of one source: [{id, title, tab, steps: [{h, p, c, pic, f,
    cart, py, lua}]}]."""
    out = []
    page = step = None
    prose = []
    code = None

    def close_step():
        if step is not None:
            notes = []
            args = []
            for p in _paras(prose):
                if p.startswith("Lua: "):
                    step["lua"] = p[5:]
                elif p.startswith("Python: "):
                    step["py"] = p[8:]
                elif p.startswith("Try: "):
                    t = p[5:]
                    tlinks = _LINK.findall(t)
                    if tlinks:
                        step["tl"] = [pid for _w, pid in tlinks]
                        t = _LINK.sub(LINK_OPEN + r"\1" + LINK_CLOSE, t)
                    step["try"] = t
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
            words = "\n\n".join(notes)
            links = _LINK.findall(words)
            if links:
                step["l"] = [pid for _w, pid in links]
                words = _LINK.sub(LINK_OPEN + r"\1" + LINK_CLOSE, words)
            step["p"] = words
        prose[:] = []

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
            page = {"title": ln[3:].strip(), "steps": []}
            out.append(page)
            step = None
            continue
        if page is None:
            continue
        meta = _meta(ln)
        if meta is not None and any(k in meta for k in ("picture", "canvas", "moy", "annotate")):
            if step is None:
                step = {"h": ""}
                page["steps"].append(step)
            if "picture" in meta:
                step["img"] = meta["picture"]
            if "canvas" in meta:
                step["cv"] = meta["canvas"]
            if "moy" in meta:
                step["moy"] = meta["moy"]
            if "annotate" in meta:
                step["ann"] = meta["annotate"]
            continue
        if meta is not None:
            page.update(meta)
            continue
        if ln.startswith("### "):
            close_step()
            step = {"h": ln[4:].strip()}
            page["steps"].append(step)
            continue
        if step is None:
            if not ln.strip():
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
        prose.append(ln)
    close_step()
    for p in out:
        if "id" not in p and where != "verbs":
            raise SystemExit("%s: page %r has no <!-- id=... -->" % (where, p["title"]))
    return out


def verb_pages(api_text, ex_text):
    """The verb reference: a page per verb of the API doc, the examples'
    file adding each its example, picture and notes. A verb the examples
    name that the doc has not is an error: the doc is the source."""
    vs = verbs(api_text)
    known = dict((v["name"], v) for v in vs)
    ex = dict((p["title"], p) for p in pages(ex_text, "verbs"))
    for name in ex:
        if name not in known:
            raise SystemExit("%s names %r, which %s has no row for"
                             % (os.path.join(BOOK, "verbs.md"), name, API))
    # Group map for default "See also" chips when verbs.md does not list explicit ones.
    by_group = {}
    for v in vs:
        by_group.setdefault(v["group"], []).append("v." + v["name"])
    out = []
    for v in vs:
        step = {"h": "\n".join(v["sigs"]), "p": " ".join(v["words"])}
        e = ex.get(v["name"])
        also = list(v["also"])
        if e is not None:
            also.extend(a for a in e.get("also", "").split(",") if a and a not in also)
            for s in e["steps"]:
                for k in ("c", "pic", "f", "py", "lua", "try", "tl", "args", "see", "moy", "ann"):
                    if k in s:
                        step[k] = s[k]
                if s.get("p"):
                    step["p"] += "\n\n" + s["p"]
        pid = "v." + v["name"]
        if not step.get("see"):
            peers = [p for p in by_group.get(v["group"], ()) if p != pid]
            if peers:
                step["see"] = peers[:4]
        out.append({"id": pid, "title": v["name"], "group": v["group"],
                    "also": also, "steps": [step]})
    return out


def collect(root=ROOT):
    """Every page, in the book's order: (kind, page)."""
    global ROOT
    ROOT = root
    out = []
    import shortcuts
    for kind, fname in PARTS:
        for p in pages(_read(BOOK, fname), fname):
            out.append((kind, p))
        if kind == SHORTCUTS_PART:
            out.append((kind, shortcuts.page()))
    for p in verb_pages(_read(API), _read(BOOK, "verbs.md")):
        out.append(("verbs", p))
    return out


def _deflate(body):
    comp = zlib.compressobj(9, zlib.DEFLATED, -WBITS)
    return comp.compress(body) + comp.flush()


def build(root=ROOT):
    """The book as the frozen module holds it: {INDEX, BOOK, WBITS, SHEET,
    MAP, PICS}. INDEX is a line a page, tab-separated: id, kind, group, title, the
    Editor tab, the other names it answers to (space-separated), the
    offset and the length of its body in BOOK."""
    lines = []
    blob = bytearray()
    seen = set()
    pages_ = collect(root)
    ids = set(p["id"] for _k, p in pages_)
    pics = pictures(root)
    for _k, p in pages_:
        for st in p["steps"]:
            for to in list(st.get("l", ())) + list(st.get("tl", ())) + list(st.get("see", ())):
                if to not in ids:
                    raise SystemExit("page %r links to %r, which no page is" % (p["id"], to))
            if st.get("img") and st["img"] not in pics:
                raise SystemExit("page %r shows picture %r, which %s has not" % (p["id"], st["img"], PICTURES))
            if p.get("card") and p["card"] not in pics:
                raise SystemExit("page %r shows card %r, which %s has not" % (p["id"], p["card"], PICTURES))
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
        body = _deflate(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        lines.append("\t".join((pid, kind, p.get("group", "").replace("_", " "), p["title"], p.get("tab", ""),
                                " ".join(p.get("also", ())), str(len(blob)), str(len(body)))))
        blob += body
    return {"INDEX": "\n".join(lines), "BOOK": bytes(blob), "WBITS": WBITS,
            "SHEET": _read(CART, "sprites.moygfx"), "MAP": _read(CART, "map.moymap"), "PICS": pics}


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
