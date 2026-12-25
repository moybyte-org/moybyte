"""The Handbook's pages and their pictures (runtime/apps/handbook_app.py
shows them).

The pages are `handbook_data`, which a board build generates and freezes
(tools/handbook_build.py, from docs/api_reference.md and docs/handbook/);
where none is frozen -- the host, the tests -- the host's
runtime/host/handbook_source.py builds them from the checkout in memory.
Each page's body is inflated when it is read, and only then.

A step's picture is its code run through the cart API (`cart_api.make_api`)
on a STAGE_W x STAGE_H layer of the canvas it is drawn on, with the
Handbook's sample sprites and room, no button held and `rnd` seeded, for the
frames the step names: the picture is what the code draws, never a stored
image of it. A step about the console itself shows a frame of it instead
(its "img", one of the book's PICS: tools/handbook_pictures.py renders them
from the console, MOY64 indices), drawn through the canvas's image path; a build without it shows the step's words alone.
"""

import json

try:
    import handbook_data as _data
except ImportError:
    _data = None

STAGE_W = 160
STAGE_H = 120
# The sample sprites' solid tile (the brick), flag 0 set as a cart sets it.
SOLID_TILE = 3


def _host_data():
    """The book built from the checkout, where no `handbook_data` is frozen
    (the host's `handbook_source`, which no board stages)."""
    try:
        import handbook_source
    except ImportError:
        return None
    try:
        return handbook_source.build()
    except OSError:
        return None


class Book:
    """The index of every page, its bodies read on demand."""

    def __init__(self, data=None):
        if data is None:
            data = _data
        if data is not None and not isinstance(data, dict):
            data = {"INDEX": data.INDEX, "BOOK": data.BOOK, "WBITS": data.WBITS,
                    "SHEET": data.SHEET, "MAP": data.MAP, "PICS": getattr(data, "PICS", {})}
        if data is None:
            data = _host_data()
        self.ok = data is not None
        self._blob = data["BOOK"] if data else b""
        self._wbits = data["WBITS"] if data else 10
        self.sheet_hex = data["SHEET"] if data else ""
        self.map_text = data["MAP"] if data else ""
        self._pics = data.get("PICS", {}) if data else {}
        self._keys = data.get("KEYS") if data else None
        self._tabs = data.get("TABS") if data else None
        self.ids = []
        self._texts = None              # each page's words, lower case, once a search asks
        self._rows = {}
        self._on = {}
        self._names = {}
        for ln in (data["INDEX"].split("\n") if data and data["INDEX"] else ()):
            f = ln.split("\t")
            pid = f[0]
            self.ids.append(pid)
            self._rows[pid] = (f[1], f[2], f[3], f[4], int(f[6]), int(f[7]))
            if len(f) > 8 and f[8]:
                self._on[pid] = f[8]
            if f[1] == "verbs":
                for name in [f[3]] + f[5].split():
                    if name:
                        self._names[name] = pid

    def visible(self, pid, tags=None):
        """Whether page `pid` is shown on a board whose capability set is `tags`."""
        if tags is None:
            return True
        expr = self._on.get(pid, "")
        if not expr:
            return True
        for part in expr.split(","):
            if part.strip() in tags:
                return True
        return False

    def _resolve_text(self, text, links, tags, host, desk):
        """Strip non-matching conditional blocks (`\x03TAG\x04...\x05`) and
        expand `{key:...}` / `{tab:...}` on unprofiled host builds."""
        if not text:
            return text, links
        if "\x03" in text and tags is not None:
            out = []
            kept_links = [] if links else None
            link_i = 0
            pos = 0
            n = len(text)
            while pos < n:
                at = text.find("\x03", pos)
                if at < 0:
                    seg = text[pos:]
                    out.append(seg)
                    if kept_links is not None:
                        c = seg.count("\x01")
                        kept_links.extend(links[link_i:link_i + c])
                        link_i += c
                    break
                if at > pos:
                    seg = text[pos:at]
                    out.append(seg)
                    if kept_links is not None:
                        c = seg.count("\x01")
                        kept_links.extend(links[link_i:link_i + c])
                        link_i += c
                sep = text.find("\x04", at + 1)
                end = text.find("\x05", sep + 1) if sep >= 0 else -1
                if sep < 0 or end < 0:
                    out.append(text[at:])
                    break
                expr = text[at + 1:sep]
                inner = text[sep + 1:end]
                c = inner.count("\x01")
                ok = False
                for part in expr.split(","):
                    if part.strip() in tags:
                        ok = True
                        break
                if ok:
                    out.append(inner)
                    if kept_links is not None:
                        kept_links.extend(links[link_i:link_i + c])
                link_i += c
                pos = end + 1
            text = "\n\n".join(p.strip() for p in "".join(out).split("\n\n") if p.strip())
            if kept_links is not None:
                links = kept_links
        if "{key:" in text and self._keys:
            km = self._keys.get(host) or self._keys.get("keys", {})
            for act, phrase in km.items():
                tok = "{key:" + act + "}"
                if tok in text:
                    text = text.replace(tok, phrase)
        if "{tab:" in text and self._tabs:
            tm = self._tabs["desk" if desk else "handheld"]
            for tid, lbl in tm.items():
                tok = "{tab:" + tid + "}"
                if tok in text:
                    text = text.replace(tok, lbl)
        return text, links

    def resolve_steps(self, steps, tags=None, host="keys", desk=False):
        """Filter conditional steps and resolve tokens for the active host.
        A fast no-op on board images pre-built with `--board`."""
        if tags is None:
            return steps
        out = []
        for st in steps:
            cond = st.get("on", "")
            if cond:
                ok = False
                for part in cond.split(","):
                    if part.strip() in tags:
                        ok = True
                        break
                if not ok:
                    continue
            if self._keys is None and "\x03" not in st.get("p", ""):
                out.append(st)
                continue
            nst = dict(st)
            for tk, lk in (("p", "l"), ("goal", "gl"), ("moy_p", "ml"), ("try", "tl"), ("py", None), ("lua", None)):
                if nst.get(tk):
                    t, ls = self._resolve_text(nst[tk], nst.get(lk, ()), tags, host, desk)
                    nst[tk] = t
                    if lk is not None:
                        if ls:
                            nst[lk] = ls
                        elif lk in nst:
                            del nst[lk]
            if any(nst.get(k) for k in ("p", "c", "img", "cv", "goal", "moy_p", "try", "args")):
                out.append(nst)
        return out

    def kind(self, pid):
        return self._rows[pid][0]

    def group(self, pid):
        return self._rows[pid][1]

    def title(self, pid):
        return self._rows[pid][2]

    def has(self, pid):
        return pid in self._rows

    def pages(self, kind, tags=None):
        """The ids of one part's pages, in the book's order."""
        return [p for p in self.ids if self._rows[p][0] == kind and self.visible(p, tags)]

    def shelf(self, name, tags=None):
        """The ids of one redesigned shelf (`learn`, `do`, `lookup`), in book order."""
        if name == "learn":
            return [p for p in self.ids if self._rows[p][0] in ("start", "first") and self.visible(p, tags)]
        if name == "do":
            return [p for p in self.ids if self._rows[p][0] == "tricks" and self.visible(p, tags)]
        if name == "lookup":
            return [p for p in self.ids if self._rows[p][0] in ("cheats", "verbs") and self.visible(p, tags)]
        return self.pages(name, tags)

    def shelf_of(self, pid):
        """The shelf badge (`Learn`, `Do`, `Look up`) for page `pid`."""
        k = self._rows[pid][0]
        if k in ("start", "first"):
            return "Learn"
        if k == "tricks":
            return "Do"
        return "Look up"

    def for_tab(self, tab):
        """The page an Editor tab's "?" opens, or None."""
        for p in self.ids:
            if self._rows[p][3] == tab:
                return p
        return None

    def verb(self, word):
        """The verb page `word` names (a verb, or a name its row also
        answers to), or None."""
        return self._names.get(word)

    def verb_names(self):
        """Every name a verb page answers to (`prefs.get` among them)."""
        return self._names.keys()

    def find(self, query, most, tags=None):
        """The pages whose title, headings, words or code hold `query`, case
        and hyphen blind (`_fold`): the titles' first, then the rest, each in the book's order;
        at most `most`. Each page's text is read once, at the first search
        (`_text`)."""
        q = _fold(query.strip())
        if not q:
            return []
        texts = self._text()
        first = [p for p in self.ids if self.visible(p, tags) and q in _fold(self._rows[p][2])]
        rest = [p for p in self.ids if p not in first and self.visible(p, tags) and q in texts[p]]
        return (first + rest)[:most]

    def find_rich(self, query, most, tags=None):
        """Search results as `(pid, shelf_badge, snippet)` tuples: each hit
        names its shelf (`Learn`, `Do`, `Look up`) and a ~44-char snippet
        around the first match."""
        q = _fold(query.strip())
        if not q:
            return []
        raw_q = query.strip().lower()
        hits = self.find(query, most, tags=tags)
        out = []
        for pid in hits:
            out.append((pid, self.shelf_of(pid), self._snippet(pid, raw_q, q)))
        return out

    def _snippet(self, pid, raw_q, fold_q):
        b = self.body(pid)
        for st in b["s"]:
            for k in ("p", "h", "c", "try"):
                txt = st.get(k, "")
                if not txt:
                    continue
                clean = _clean(txt)
                low = clean.lower()
                idx = low.find(raw_q)
                if idx < 0:
                    idx = _fold(clean).find(fold_q)
                if idx >= 0:
                    start = max(0, idx - 14)
                    end = min(len(clean), start + 44)
                    snip = clean[start:end].strip()
                    if start > 0:
                        snip = "..." + snip
                    if end < len(clean):
                        snip = snip + "..."
                    return snip
        # Fall back to first prose line if match was in title only.
        for st in b["s"]:
            txt = st.get("p", "")
            if txt:
                clean = _clean(txt)
                return clean[:44] + ("..." if len(clean) > 44 else "")
        return ""

    def _text(self):
        if self._texts is None:
            t = {}
            for pid in self.ids:
                b = self.body(pid)
                parts = [b["t"]]
                for st in b["s"]:
                    for k in ("h", "p", "c", "py", "lua", "goal", "moy_p", "try"):
                        if st.get(k):
                            parts.append(st[k] if k == "c" else _clean(st[k]))
                t[pid] = _fold("\n".join(parts))
            self._texts = t
        return self._texts

    def body(self, pid):
        """A page's body: {"t": title, "s": [step, ...]}, each step
        {"h", "p", "c", "pic", "f", "py", "lua"} as the sources give it."""
        _k, _g, _t, _tab, off, n = self._rows[pid]
        return json.load(_inflate(self._blob[off:off + n], self._wbits))


    def picture_size(self, name):
        """Picture `name`'s (w, h), or None where the book has none of that
        name."""
        got = self._pics.get(name)
        return (got[0], got[1]) if got is not None else None

    def picture(self, name):
        """Picture `name` as an Image of MOY64 indices, inflated now into
        a `moy_mem.buf` (19 KB, for which an open's gc heap has no run); None
        where the book has none of that name."""
        got = self._pics.get(name)
        if got is None:
            return None
        import moy_mem
        from moy_image import Image
        w, h, blob = got
        pix = moy_mem.buf(w * h)
        src, mv, at = _inflate(blob, self._wbits), memoryview(pix), 0
        while at < len(pix):
            n = src.readinto(mv[at:])
            if not n:
                break
            at += n
        return Image(w, h, pix)


def _clean(text):
    """A step's words as one line of plain text: the prose view's marks
    (links, inline code) and its line breaks gone."""
    for m in "\x01\x02\x06\x07":
        text = text.replace(m, "")
    return text.replace("\n", " ").strip()


def _fold(text):
    """Text as a search compares it: lower case, its hyphens gone ("Wi-Fi"
    is found by "wifi")."""
    return text.lower().replace("-", "")


def _inflate(blob, wbits):
    import io as _io
    try:
        import deflate
    except ImportError:                  # CPython: zlib's raw mode, the same bytes
        import zlib
        return _io.BytesIO(zlib.decompress(blob, -wbits))
    return deflate.DeflateIO(_io.BytesIO(blob), deflate.RAW, wbits)


def word_at(line, col):
    """The name under column `col` of `line` (a verb a page answers to, such
    as `spr` or `prefs.get`), or ""."""
    n = len(line)
    col = min(max(0, col), n)

    def part(ch):
        return ch.isalpha() or ch.isdigit() or ch in "_."

    a = col
    while a > 0 and part(line[a - 1]):
        a -= 1
    b = col
    while b < n and part(line[b]):
        b += 1
    return line[a:b].strip(".")


class _NoInput:
    """No button held, no key and no pointer: the input a picture runs
    with. Its clock (`time()` reads a match clock where an input has one)
    counts the picture's frames, so a picture is the same every time."""
    h = 0
    cart_quit = False
    frame = 0

    def __init__(self):
        self.match_clock = self

    def ms(self, frame):
        return frame * 1000 // 30

    def held(self, name):
        return False

    def pressed(self, name):
        return False

    def released(self, name):
        return False

    def pointer_state(self, *a):
        return None


class _Stage:
    """What the event world reads of a Player (world2d.WorldRun), for a
    step's picture: the layer it draws on, the sheet, the room and its
    flags."""
    pid = 0
    play_scenes = None

    def __init__(self, canvas, sheet, tilemap, flags):
        self.run = self.project = self
        self.canvas = canvas
        self.sheet = sheet
        self.play_map = tilemap
        self.play_flags = flags


def run(cv, code, frames=1, book=None):
    """`code` run on a fresh STAGE_W x STAGE_H layer of `cv` (a step's
    picture) inside the cart-text boundary (its `print` petme128's, as a
    cart's is), with an event world where it says what its things are
    (`world.kind`), as a new game has one: its top level, then `_init`,
    then `frames` rounds of `_update(1/30)` and `_draw`. Answers the layer;
    raises what the code raises."""
    import cart_api
    from editors_sheet import SpriteSheet, TileMap
    from widgets import Scenes
    from ui_draw import cart_text
    if book is None:
        book = Book()
    lay = cv.new_layer(STAGE_W, STAGE_H)
    sheet = SpriteSheet.from_hex(book.sheet_hex)
    tmap = _map(TileMap, book.map_text)
    flags = bytearray(512)
    flags[SOLID_TILE] = 1
    inp = _NoInput()
    api = cart_api.make_api(lay, inp, {}, sheet=sheet, tilemap=tmap,
                            flags=flags, owner="handbook", scenes=Scenes())
    ns = dict(api)
    api["srand"](7)
    world = None
    if "world.kind(" in code:
        from world2d import WorldRun
        world = WorldRun(_Stage(lay, sheet, tmap, flags), {"world": {"actors": 64, "events": 64}})
        world.namespace(ns)
    was = cart_text(True)               # a cart's print: petme128, whatever the shell's theme draws in
    try:
        exec(compile(code, "<handbook>", "exec"), ns)
        init = ns.get("_init")
        if init is not None:
            init()
        upd = ns.get("_update")
        draw = ns.get("_draw")
        if world is not None:
            draw, upd = world.start(ns), world.tick
        for _ in range(max(1, int(frames))):
            if upd is not None:
                upd(1 / 30)
            if draw is not None:
                draw()
            inp.frame += 1
        if hasattr(lay, "flush_batch"):
            lay.flush_batch()
    finally:
        cart_text(was)
        if world is not None:
            world.close()
    return lay


def _map(TileMap, text):
    lines = text.split("\n")
    w, h = (int(v) for v in lines[0].split())
    cells = bytearray(w * h)
    for y in range(h):
        row = lines[1 + y] if 1 + y < len(lines) else ""
        for x in range(min(w, len(row) // 2)):
            cells[y * w + x] = int(row[2 * x:2 * x + 2], 16)
    return TileMap(w, h, cells)
