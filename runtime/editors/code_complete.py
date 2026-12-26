# Map (grep -n a name to jump there):
#   -- the static words           each language's keywords, builtins and library members
#   tokens                        one line's identifiers and marks, strings and comments skipped
#   scan_python                   a line's definitions and uses: the language's only part
#   scan_lua                      the same for Lua
#   walk                          fuzzy matching: prefix, word starts, then any order-kept chars
#   Engine                        a session's candidates, their ranking, the call under the caret
"""The Code tab's completion (#263): one engine for Python and Lua carts.

What a candidate is, and where it comes from:

- the cart's own names, scoped: the parameters and locals of the functions
  the caret is in, then the file's globals (functions, classes, variables,
  imports), then any other word of the file;
- the cart API's verbs, their signatures and their first line of words read
  from the verb table (`docs/api_reference.md`, through the Handbook's pages,
  `handbook_book`), so Python and Lua show the same text for a verb;
- the language's keywords and builtins;
- after a dot (Lua's colon too), the members of what is before it: a
  library (`math`, `string`, a dotted verb's head such as `prefs`), the
  fields and methods the file gives that name, then every field the file
  reads.

The language-specific part is a line's scanner (`scan_python`,
`scan_lua`) and its scopes (indents, or Lua's blocks); matching, ranking,
signatures and the argument under the caret are one engine's.

A session starts as a word does (its row and first column): its names are
gathered once, so a keystroke only filters and ranks them
(`Engine.complete`). A line's scan is kept by its key (a document's line
hash), and the lines that moved since the last gather are the C's to find
(`lines.diff`, against the keys kept: no line made a string, no copy of
the file); a Python file's names are kept by its runs (a line of code at
the margin to the next), and the top level they merge to, so a gather
reads again only the lines and the runs an edit touched. Of the console
it imports the highlighter's keywords (`code_words`) and the Handbook's
pages (`handbook_book`), these only when a verb's words are asked."""

import re

from ticks import _ticks_ms, _ticks_diff
from code_words import _HL_KEYWORDS, _HL_LUA_KEYWORDS

# -- the static words ---------------------------------------------------------

KEYWORDS = {"python": _HL_KEYWORDS, "lua": _HL_LUA_KEYWORDS}     # the highlighter's (code_words)

# Each language's builtins a cart reaches: name -> signature (a name without
# a bracket is a value).
BUILTINS = {
    "python": {
        "abs": "abs(x)", "all": "all(items)", "any": "any(items)", "bool": "bool(x)",
        "chr": "chr(code)", "dict": "dict(...)", "divmod": "divmod(a, b)",
        "enumerate": "enumerate(items, start=0)", "filter": "filter(fn, items)",
        "float": "float(x)", "getattr": "getattr(obj, name, default)",
        "hasattr": "hasattr(obj, name)", "hex": "hex(n)", "int": "int(x)",
        "isinstance": "isinstance(obj, cls)", "iter": "iter(items)", "len": "len(items)",
        "list": "list(items)", "map": "map(fn, items)", "max": "max(a, b, ...)",
        "min": "min(a, b, ...)", "next": "next(it, default)", "ord": "ord(ch)",
        "pow": "pow(x, y)", "range": "range(start, stop, step)", "repr": "repr(x)",
        "reversed": "reversed(items)", "round": "round(x, digits=0)", "set": "set(items)",
        "setattr": "setattr(obj, name, value)", "sorted": "sorted(items, key=None, reverse=False)",
        "str": "str(x)", "sum": "sum(items)", "super": "super()", "tuple": "tuple(items)",
        "type": "type(x)", "zip": "zip(a, b, ...)", "self": "self",
    },
    "lua": {
        "assert": "assert(v, message)", "error": "error(message, level)",
        "getmetatable": "getmetatable(t)", "ipairs": "ipairs(t)", "next": "next(t, key)",
        "pairs": "pairs(t)", "pcall": "pcall(fn, ...)", "rawequal": "rawequal(a, b)",
        "rawget": "rawget(t, key)", "rawlen": "rawlen(t)", "rawset": "rawset(t, key, value)",
        "select": "select(n, ...)", "setmetatable": "setmetatable(t, mt)",
        "tonumber": "tonumber(s, base)", "tostring": "tostring(v)", "type": "type(v)",
        "math": "math", "string": "string", "table": "table", "coroutine": "coroutine",
        "self": "self",
    },
}

# A library's members, by language: name -> signature.
LIBRARIES = {
    "python": {
        "math": {
            "pi": "pi", "e": "e", "sqrt": "sqrt(x)", "sin": "sin(a)", "cos": "cos(a)",
            "tan": "tan(a)", "asin": "asin(x)", "acos": "acos(x)", "atan": "atan(x)",
            "atan2": "atan2(y, x)", "floor": "floor(x)", "ceil": "ceil(x)", "fabs": "fabs(x)",
            "fmod": "fmod(x, y)", "exp": "exp(x)", "log": "log(x)", "pow": "pow(x, y)",
            "trunc": "trunc(x)", "degrees": "degrees(r)", "radians": "radians(d)",
            "isnan": "isnan(x)", "isinf": "isinf(x)", "copysign": "copysign(x, y)",
            "modf": "modf(x)", "hypot": "hypot(x, y)",
        },
    },
    "lua": {
        "math": {
            "pi": "pi", "huge": "huge", "maxinteger": "maxinteger", "mininteger": "mininteger",
            "abs": "abs(x)", "ceil": "ceil(x)", "floor": "floor(x)", "sqrt": "sqrt(x)",
            "sin": "sin(a)", "cos": "cos(a)", "tan": "tan(a)", "asin": "asin(x)",
            "acos": "acos(x)", "atan": "atan(y, x)", "exp": "exp(x)", "log": "log(x, base)",
            "fmod": "fmod(x, y)", "modf": "modf(x)", "max": "max(x, ...)", "min": "min(x, ...)",
            "random": "random(m, n)", "randomseed": "randomseed(x)",
            "tointeger": "tointeger(x)", "type": "type(x)", "ult": "ult(m, n)",
        },
        "string": {
            "byte": "byte(s, i, j)", "char": "char(...)", "find": "find(s, pattern, init, plain)",
            "format": "format(fmt, ...)", "gmatch": "gmatch(s, pattern)",
            "gsub": "gsub(s, pattern, repl, n)", "len": "len(s)", "lower": "lower(s)",
            "match": "match(s, pattern, init)", "rep": "rep(s, n, sep)",
            "reverse": "reverse(s)", "sub": "sub(s, i, j)", "upper": "upper(s)",
        },
        "table": {
            "concat": "concat(t, sep, i, j)", "insert": "insert(t, pos, value)",
            "move": "move(a1, f, e, t, a2)", "pack": "pack(...)", "remove": "remove(t, pos)",
            "sort": "sort(t, comp)", "unpack": "unpack(t, i, j)",
        },
        "coroutine": {
            "create": "create(fn)", "resume": "resume(co, ...)", "yield": "yield(...)",
            "status": "status(co)", "wrap": "wrap(fn)", "isyieldable": "isyieldable()",
            "running": "running()", "close": "close(co)",
        },
    },
}

# What a kind is called in the list, and its weight in the ranking (scope
# first: the caret's own function's names, then the file's, the API's, the
# language's, then any word).
LOCAL, PARAM, DEF, CLASS, VAR, FIELD, METHOD, VERB, BUILTIN, MODULE, KEYWORD, WORD = range(12)
LABEL = ("local", "param", "def", "class", "var", "field", "def", "verb", "builtin",
         "module", "keyword", "word")
WEIGHT = (9, 9, 7, 7, 7, 8, 8, 6, 4, 7, 4, 1)
CALLABLE = (DEF, METHOD, CLASS)


def _ident0(c):
    return c == "_" or "a" <= c <= "z" or "A" <= c <= "Z"


def _ident(c):
    return c == "_" or "a" <= c <= "z" or "A" <= c <= "Z" or "0" <= c <= "9"


# -- a line's tokens ----------------------------------------------------------

def tokens(text, lang, upto=-1):
    """One line's identifiers and marks as [(text, col)], strings and the
    comment left out; `upto` stops at that column. A mark is one character
    of `()[]{},.:=` (`==` and the comparisons are not `=`)."""
    out = []
    n = len(text) if upto < 0 else min(upto, len(text))
    i = 0
    lua = lang == "lua"
    while i < n:
        c = text[i]
        if _ident0(c):
            j = i + 1
            while j < n and _ident(text[j]):
                j += 1
            out.append((text[i:j], i))
            i = j
        elif c == "'" or c == '"':
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            out.append(("'", i))
            i = j + 1
        elif c == "#" and not lua:
            break
        elif c == "-" and lua and text[i:i + 2] == "--":
            break
        elif c == "[" and lua and text[i:i + 2] in ("[[", "[="):
            j = text.find("]]", i + 2)
            out.append(("'", i))
            i = n if j < 0 else j + 2
        elif "0" <= c <= "9":
            j = i + 1
            while j < n and (_ident(text[j]) or text[j] == "."):
                j += 1
            out.append(("0", i))
            i = j
        elif c in "()[]{},.:":
            out.append((c, i))
            i += 1
        elif c == "=":
            if text[i + 1:i + 2] == "=":
                i += 2
            else:
                out.append(("=", i))
                i += 1
        elif c in "<>!~":
            i += 2 if text[i + 1:i + 2] == "=" else 1
        else:
            i += 1
    return out


def in_text(text, col, lang):
    """Whether column `col` of `text` is inside a string or the comment."""
    lua = lang == "lua"
    head = text[:col]
    if "'" not in head and '"' not in head and ("-" not in head if lua else "#" not in head):
        return False
    i = 0
    while i < col:
        c = text[i]
        if c == "'" or c == '"':
            j = i + 1
            while j < len(text) and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            if j >= col:
                return True
            i = j + 1
        elif (c == "#" and not lua) or (lua and c == "-" and text[i:i + 2] == "--"):
            return True
        else:
            i += 1
    return False


# -- a line's scan: the language's part ------------------------------------------
#
# A scan is (indent, defs, words, members, blocks, blank): defs [(name, kind,
# receiver, sig)], kind one of the engine's (LOCAL a Lua `local` and a `for`'s
# names, PARAM, DEF, CLASS, VAR, FIELD, METHOD, MODULE); words the line's
# runs of name characters as the C regex split them (numbers and empty runs
# among them, dropped once a session); members [(name, receiver)] after a
# dot, the receiver "" where it is no name; blocks a string of Lua's block
# marks in order (F a function opens, B another block opens, E one closes);
# blank whether the line holds no code.
# A line is read with str methods and one regex split, never a step a
# character: a board's MicroPython pays a millisecond for a line read so.

def _indent(text):
    return len(text) - len(text.lstrip())


# A line's strings and comment, and the runs between its names.
_STRIP = {
    "python": re.compile(r"\"(\\.|[^\"\\])*\"|'(\\.|[^'\\])*'|#.*"),
    "lua": re.compile(r"\"(\\.|[^\"\\])*\"|'(\\.|[^'\\])*'|--.*|\[\[.*\]\]"),
}
_SPLIT = re.compile(r"[^A-Za-z0-9_]+")
_DOTTED = {"python": re.compile(r"[^A-Za-z0-9_.]+"), "lua": re.compile(r"[^A-Za-z0-9_.:]+")}
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _code(text, lang):
    """`text` with its strings and its comment taken out."""
    if '"' in text or "'" in text or ("#" in text if lang == "python" else "-" in text or "[" in text):
        return _STRIP[lang].sub("", text)
    return text


def _isname(w):
    m = _NAME.match(w)
    return m is not None and m.group(0) == w


def _members_of(code, lang, out):
    """`code`'s names after a dot (Lua's colon too) into `out`."""
    for w in _DOTTED[lang].split(code):
        if "." not in w and ":" not in w:
            continue
        prev = None
        for part in w.replace(":", ".").split("."):
            if part and _ident0(part[0]):
                if prev is not None:
                    out.append((part, prev))
                prev = part
            else:
                prev = ""


def _split_top(text):
    """`text` split at its commas outside brackets."""
    if "(" not in text and "[" not in text and "{" not in text:
        return text.split(",")
    out = []
    depth = 0
    cur = 0
    for i in range(len(text)):
        c = text[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and not depth:
            out.append(text[cur:i])
            cur = i + 1
    out.append(text[cur:])
    return out


def _assigned(code, defs, kind):
    """The names an assignment in `code` binds: its left side's names
    (`a, b =`), a dotted one a field of its receiver (`self.x =`)."""
    eq = code.find("=")
    while eq > 0 and (code[eq + 1:eq + 2] == "=" or code[eq - 1] in "=<>!~"):
        eq = code.find("=", eq + 2)
    if eq <= 0:
        return
    left = code[:eq].rstrip().rstrip("+-*/%&|^@<>").strip()
    if left.startswith("local "):
        left = left[6:]
    for part in left.split(","):
        part = part.strip()
        if not part or "[" in part or "(" in part:
            continue
        if "." in part:
            dot = part.rfind(".")
            nm, rcv = part[dot + 1:], part[:dot]
            rcv = rcv[rcv.rfind(".") + 1:]
            if _isname(nm):
                defs.append((nm, FIELD, rcv if _isname(rcv) else "", None))
        elif _isname(part):
            defs.append((part, kind, None, None))


def _param_names(inner, defs):
    for p in _split_top(inner):
        p = p.split("=")[0].split(":")[0].strip().lstrip("*")
        if _isname(p) and p != "self":
            defs.append((p, PARAM, None, None))


def _sig_at(name, rest):
    """A definition's signature: `name` and its bracket as `rest` writes it."""
    z = rest.rfind(")")
    return name + (rest[:z + 1] if z >= 0 else rest.rstrip(": "))


def scan_python(text):
    code = _code(text, "python")
    defs = []
    members = []
    head = code.lstrip()
    t0 = head.split(None, 1)[0] if head else ""
    if t0 == "def":
        rest = text.lstrip()[4:].lstrip()
        p = rest.find("(")
        name = (rest[:p] if p >= 0 else rest.rstrip(":")).strip()
        if _isname(name):
            if p >= 0:
                body = rest[p:]
                defs.append((name, DEF, None, _sig_at(name, body)))
                _param_names(body[1:body.rfind(")")], defs)
            else:
                defs.append((name, DEF, None, None))
    elif t0 == "class":
        name = head[6:].split("(")[0].split(":")[0].strip()
        if _isname(name):
            defs.append((name, CLASS, None, None))
    elif t0 == "import":
        for part in head[7:].split(","):
            part = part.strip()
            nm = part.split(" as ")[-1].strip() if " as " in part else part.split(".")[0].strip()
            if _isname(nm):
                defs.append((nm, MODULE, None, None))
    elif t0 == "from" and " import " in head:
        for part in head[head.find(" import ") + 8:].strip().strip("()").split(","):
            nm = part.split(" as ")[-1].strip()
            if _isname(nm):
                defs.append((nm, VAR, None, None))
    elif t0 in ("global", "nonlocal"):
        for nm in head[len(t0):].split(","):
            nm = nm.strip()
            if _isname(nm):
                defs.append((nm, VAR, "global", None))
    elif t0 == "for" and " in " in head:
        for nm in head[4:head.find(" in ")].strip("() ").split(","):
            nm = nm.strip()
            if _isname(nm):
                defs.append((nm, VAR, None, None))
    elif t0 in ("with", "except") and " as " in head:
        nm = head[head.rfind(" as ") + 4:].strip().rstrip(":").strip()
        if _isname(nm):
            defs.append((nm, VAR, None, None))
    elif "=" in code:
        _assigned(code, defs, VAR)
    if "." in code:
        _members_of(code, "python", members)
    return (_indent(text), defs, _SPLIT.split(code), members, "", not head)


_LUA_BLOCK = {"function": "F", "do": "B", "then": "B", "repeat": "B", "end": "E",
              "until": "E", "elseif": "E"}


def scan_lua(text):
    code = _code(text, "lua")
    defs = []
    members = []
    words = _SPLIT.split(code)
    blocks = ""
    for w in words:
        b = _LUA_BLOCK.get(w)
        if b is not None:
            blocks += b
    head = code.lstrip()
    at = code.find("function")
    if at >= 0 and (at == 0 or not _ident(code[at - 1])):
        rest = code[at + 8:].lstrip()
        p = rest.find("(")
        if p >= 0:
            name = rest[:p].strip()
            body = rest[p:]
            if name:
                sep = max(name.rfind("."), name.rfind(":"))
                if sep > 0:
                    rcv = name[:sep]
                    rcv = rcv[max(rcv.rfind("."), rcv.rfind(":")) + 1:]
                    defs.append((name[sep + 1:], METHOD, rcv, _sig_at(name[sep + 1:], body)))
                elif _isname(name):
                    local = code[:at].rstrip().endswith("local")
                    defs.append((name, LOCAL if local else DEF, None, _sig_at(name, body)))
            _param_names(body[1:body.find(")")] if ")" in body else body[1:], defs)
    elif head.startswith("local "):
        for nm in head[6:].split("=")[0].split(","):
            nm = nm.split("<")[0].strip()
            if _isname(nm):
                defs.append((nm, LOCAL, None, None))
    elif head.startswith("for "):
        z = head.find(" in ")
        if z < 0:
            z = head.find("=")
        for nm in head[4:z if z > 0 else len(head)].split(","):
            nm = nm.strip()
            if _isname(nm):
                defs.append((nm, LOCAL, None, None))
    elif "=" in code:
        _assigned(code, defs, VAR)
    if "." in code or ":" in code:
        _members_of(code, "lua", members)
    return (_indent(text), defs, words, members, blocks, not head)


SCAN = {"python": scan_python, "lua": scan_lua}


def _py_seg(scans, a, n, skip):
    """A Python run's names (scans[a:a + n], its row `skip` left out, -1
    none): ({def row: the names its body binds, its parameters first}, the
    file's level's names), each (name, kind, sig, row), rows counted from
    `a`; a name the run declares `global` is the file's."""
    stack = []              # [(indent, def row)]
    groups = {}
    top = []
    declared = set()
    for i in range(n):
        if i == skip:
            continue
        sc = scans[a + i]
        ind, defs = sc[0], sc[1]
        if not sc[5]:
            while stack and stack[-1][0] >= ind:
                stack.pop()
        if not defs:
            continue
        o = stack[-1][1] if stack else None
        for name, kind, rcv, sig in defs:
            if kind == PARAM:
                groups.setdefault(i, []).append((name, PARAM, None, i))
            elif rcv == "global":
                declared.add(name)
            elif kind == FIELD:
                pass
            elif o is None or name in declared:
                top.append((name, kind, sig, i))
            else:
                groups.setdefault(o, []).append((name, LOCAL if kind == VAR else kind, sig, i))
        if defs[0][1] in (DEF, CLASS):
            stack.append((ind, i))
    return groups, top


class _Groups:
    """A Python file's names by the def whose body binds them, read from its
    runs [[first row, end, key, (groups by the run's own rows, top)]] as a
    def asks."""

    def __init__(self, runs):
        self._runs = runs

    def get(self, r, default=()):
        runs = self._runs
        lo, hi = 0, len(runs) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if runs[mid][0] <= r:
                lo = mid
            else:
                hi = mid - 1
        if not runs:
            return default
        a = runs[lo][0]
        got = runs[lo][3][0].get(r - a)
        if got is None:
            return default
        return [(nm, k, sg, a + at) for nm, k, sg, at in got]


_BLANK = (0, [], [], [], "", True)    # a line not read yet: no code
_UNREAD = 256           # the lines a list reads itself while a warm runs (~0.15 s on a T-Deck); more are the warm's


def _room(lines, buf, n):
    """A buffer for the keys of `n` lines (`_diff`): `buf` where it has the
    room and is the kind `lines` keys by, else a new one with room to grow
    (None: its keys are to be read afresh)."""
    doc = hasattr(lines, "diff")
    if buf is not None and (type(buf) is not list) == doc and len(buf) >= n:
        return buf, False
    if doc:
        from array import array
        return array("I", [0] * (n + 256)), True
    return [None] * (n + 256), True


def _diff(lines, old, nold, rows):
    """The lines that moved against keys `old` of `nold` lines, `old`
    brought to `lines`: a document's by its C (`lines.diff`, each line's
    hash, nothing allocated), a list's by its texts. Where the count held
    and at most len(`rows`) moved, their count, the rows in `rows`; else -2,
    with the lines alike at the start in rows[0] and at the end in rows[1]."""
    d = getattr(lines, "diff", None)
    if d is not None:
        return d(old, nold, rows)
    n = len(lines)
    if nold == n:
        ch = [r for r in range(n) if old[r] != lines[r]]
        for r in ch:
            old[r] = lines[r]
        if len(ch) <= len(rows):
            for i in range(len(ch)):
                rows[i] = ch[i]
            return len(ch)
        rows[0] = ch[0]
        rows[1] = n - 1 - ch[-1]
        return -2
    m = max(nold, 0)
    lo = min(n, m)
    p = 0
    while p < lo and lines[p] == old[p]:
        p += 1
    q = 0
    while q < lo - p and lines[n - 1 - q] == old[m - 1 - q]:
        q += 1
    old[n - q:n] = old[m - q:m]
    for r in range(p, n - q):
        old[r] = lines[r]
    rows[0] = p
    rows[1] = q
    return -2


def _seg(buf, a, b):
    """The keys of lines [a, b) as one hashable value (a run's, `_run`)."""
    return tuple(buf[a:b]) if type(buf) is list else bytes(buf[a:b])


def _ranked(got, pool, m, q, most, stands):
    """The list from scores `got` (`-score * m + place`, sorted): the best
    `most` names, a name once, a tie by name (and kind), the word as typed
    left out where it is only a word of the file, and so is a word that no
    longer `stands` in it."""
    out = []
    seen = set()
    i = 0
    n = len(got)
    while i < n and len(out) < most:
        key = got[i] // m
        j = i + 1
        while j < n and got[j] // m == key:
            j += 1
        if j - i == 1:
            tied = [(pool[got[i] % m][0], pool[got[i] % m][4])]
        else:
            tied = sorted((pool[got[t] % m][0], pool[got[t] % m][4]) for t in range(i, j))
        for nm, k in tied:
            if nm == q and k == WORD:
                continue            # the word as typed adds nothing
            if nm not in seen and (k != WORD or stands(nm)):
                seen.add(nm)
                out.append((nm, k))
                if len(out) >= most:
                    break
        i = j
    return out


def _count(n, scans, by):
    """The words of line scans `scans` counted into `n`, `by` 1 or -1 each."""
    for sc in scans:
        for w in sc[2]:
            if len(w) > 1:
                n[w] = n.get(w, 0) + by


def _keys_of(lines):
    """Each line's key: a document's hashes (`lines.hashes()`, no line made
    a string), a list's texts."""
    h = getattr(lines, "hashes", None)
    return h() if h is not None else tuple(lines)


# -- matching -------------------------------------------------------------------

_PLAIN = re.compile(r"[a-z_]*$")


def starts(name):
    """The word starts of `name`, lower case, and their columns: its first
    character, each after `_`, each capital after a small letter, each digit
    after a letter."""
    if _PLAIN.match(name):
        # small letters and underscores (most names): the starts follow each `_`
        s = name[0]
        at = [0]
        i = name.find("_")
        while 0 <= i < len(name) - 1:
            if name[i + 1] != "_":
                s += name[i + 1]
                at.append(i + 1)
            i = name.find("_", i + 1)
        return s, at
    s = name[0].lower()
    at = [0]
    for i in range(1, len(name)):
        c, p = name[i], name[i - 1]
        if (p == "_" and c != "_") or ("A" <= c <= "Z" and not "A" <= p <= "Z") or (
                "0" <= c <= "9" and not "0" <= p <= "9"):
            s += c.lower()
            at.append(i)
    return s, at


def walk(nl, bat, qc):
    """What a word's characters `qc`, all in the name `nl` in order, score
    there: 50 for one on a word start (`bat`, the first always), 30 for one
    that runs on from the last, 5 for one anywhere after, at most 1500;
    None where no such walk takes them all. A character is compared where
    it stands (`startswith(c, i)`), never indexed out: a board's
    MicroPython makes a string of each."""
    i = 0
    score = 0
    prev = -2
    nn = len(nl)
    for k in range(len(qc)):
        c = qc[k]
        took = -1
        if k and i < nn and prev == i - 1 and nl.startswith(c, i):
            took = i
            score += 30
        else:
            for b in bat:
                if b >= i and nl.startswith(c, b):
                    took = b
                    score += 50
                    break
            if took < 0:
                if not k:
                    return None
                took = nl.find(c, i)
                if took < 0:
                    return None
                score += 5
        prev = took
        i = took + 1
    return score if score < 1500 else 1500


def _index(entries):
    """Entries by each character a word of theirs starts with: a query's
    first character must start one (`walk`)."""
    idx = {}
    for e in entries:
        for c in e[2]:
            got = idx.get(c)
            if got is None:
                idx[c] = [e]
            elif got[-1] is not e:
                got.append(e)
    return idx


# -- the engine ---------------------------------------------------------------------

class Engine:
    """Completion over one document at a time: `complete` for the list at
    the caret, `call` for the call the caret is in, `accepted` for the
    names the ranking lifts."""

    MRU = 16

    def __init__(self, verbs=()):
        self._given = tuple(verbs)
        self._all_verbs = None
        self._scans = {}        # a line's key (`_keys_of`) -> its scan, in the language `_scans_lang`
        self._session = None    # (lang, row, word start, receiver) the names are for
        self._names = None      # (the scope's entries, the first character's pools)
        self._last = None       # (the last query, the entries it matched)
        self._scans_lang = None
        self._static_idx = {}   # lang -> its static entries by first character
        self._words_have = set()    # the words the words' index holds
        self._words_idx = {}        # the file's words' entries by first character
        self._mine = ()         # the caret line's words but the one typed,
        self._times = None      # and how often each word stands in `_fscans` (`_stands`; None: not counted),
        self._tally = None      # which the warm counts a slice at a time here
        self._file = None       # the file's names (`_file_of`), for the row `_runs_row` left out
        self._flip = True       # a `_read` since the last `_file_of` moved the runs' first rows
        self._dirty = True      # and the rows it read again (True: the count of lines moved)
        self._file_ents = None  # the top level's entries and their index, while the same
        self._file_idx = None
        self._segc = {}         # a run's lines' keys -> its names (`_file_of`)
        self._fbuf = None       # the lines the last gather read: each one's key (`_diff`), with room
        self._fn = -1           # for more, and their count (-1: none read)
        self._frows = None      # the rows `_diff` answers in
        self._fstale = []       # the rows whose scan is older than their key (the caret's, skipped)
        self._fscans = None     # each line's scan (the caret row's as last read, its text left to the session)
        self._fstarts = []      # and the rows a Python run starts at: a line of code at the margin
        self._runs = None       # the runs `_file_of` read: [first row, end, key, names], the caret's row
        self._runs_row = -1     # they leave out, and the top level they merge to
        self._top_defs = {}
        self._warm_at = 0       # the line `warm` goes on from
        self._warm_phase = 0    # 0 the lines, 1 the words' entries, 2 the model, 3 the runs, 4 the words' count, 5 done
        self._warming = False   # a warm runs (`rewarm` to its end): a list before it reads no line
        self._fpartial = False  # the model holds lines not read (a list asked while it warmed)
        self._warm_words = None     # the scans whose words' entries it makes next
        self._warm_keys = None      # the lines' keys the warm reads by, for `_warm_stamp`
        self._warm_stamp = None
        self._static = {}       # lang -> its keyword, builtin and verb entries
        self._defs = {}         # the session's own definitions: name -> (kind, sig, row)
        self._recent = []
        self._rank = {}         # a name taken lately -> its lift in the ranking (`accepted`)
        self._entries = {}      # (name, kind, sig) -> its entry, kept across sessions
        self._book = None
        self._verb_info = {}

    # -- the verb table ------------------------------------------------------

    def _handbook(self):
        if self._book is None:
            try:
                import handbook_book
                self._book = handbook_book.Book()
            except (ImportError, OSError, ValueError):
                self._book = False
        return self._book or None

    @property
    def verb_names(self):
        """The cart API's names: the ones given, then every name of the
        verb table's rows (`prefs.get` among them)."""
        if self._all_verbs is None:
            got = list(self._given)
            b = self._handbook()
            if b is not None and b.ok:
                seen = set(got)
                for nm in sorted(b.verb_names()):
                    if nm not in seen:
                        got.append(nm)
            self._all_verbs = tuple(got)
        return self._all_verbs

    def _verb(self, name):
        """A verb's (signatures, first line of words, argument words), from
        the verb table; None where it has no row."""
        got = self._verb_info.get(name, 0)
        if got != 0:
            return got
        info = None
        try:
            b = self._handbook()
            pid = b.verb(name) if b is not None and b.ok else None
            if pid is not None:
                step = b.body(pid)["s"][0]
                import handbook_book
                words = handbook_book._clean(step.get("p", "").split("\n\n")[0])
                dot = words.find(". ")
                if dot > 0:
                    words = words[:dot]
                words = words.rstrip(".")
                sigs = [s for s in step.get("h", "").split("\n") if s]
                mine = [s for s in sigs if s.split("(")[0] == name]
                info = (mine or sigs, words[:1].upper() + words[1:],
                        dict((a[0], a[1]) for a in step.get("args", ())))
        except (ImportError, OSError, ValueError, KeyError):
            info = None
        self._verb_info[name] = info
        return info

    def _static_entries(self, lang):
        got = self._static.get(lang)
        if got is None:
            got = []
            seen = set()
            for nm in self.verb_names:
                if nm not in seen and "." not in nm:
                    seen.add(nm)
                    got.append(self._entry(nm, VERB, None))
            for nm, sig in BUILTINS.get(lang, {}).items():
                if nm not in seen:
                    seen.add(nm)
                    got.append(self._entry(nm, MODULE if nm in LIBRARIES.get(lang, {}) else BUILTIN,
                                           sig))
            for nm in KEYWORDS.get(lang, ()):
                if nm not in seen:
                    seen.add(nm)
                    got.append(self._entry(nm, KEYWORD, None))
            self._static[lang] = got
        return got

    def _entry(self, name, kind, sig):
        key = (name, kind, sig)
        got = self._entries.get(key)
        if got is None:
            bs, bat = starts(name)
            got = self._entries[key] = (name, name.lower(), bs, bat, kind, sig,
                                        WEIGHT[kind] * 40 - len(name))
        return got

    # -- the session's names ---------------------------------------------------

    def _scan(self, lang, text):
        got = self._scans.get(text)
        if got is None:
            got = self._scans[text] = SCAN[lang](text)
        return got

    def warm(self, lines, lang, ms, stamp=None):
        """Do the first list's work ahead of it, about `ms` milliseconds of
        it at a time: the static names, each line's scan not kept yet, each
        word's entry, then the names of each run of the file (`_file_of`).
        True once none is left (until `rewarm`). A console calls it from a
        wake while the Code tab is open (`CodeLayer._warm`), so a board's
        first key of a file pays a list, not the file's every line. `stamp`
        moves whenever the lines do (a document's edits count): the lines
        are hashed again only then, not every slice."""
        if lang not in SCAN or self._warm_phase > 4:
            self._warming = False
            return True
        t0 = _ticks_ms()
        if self._warm_phase == 4:
            return self._warm_count(ms, t0)
        self._warming = True
        if lang not in self._static_idx:
            self._static_index(lang)
            return False
        if self._scans_lang != lang:
            self._scans = {}
            self._scans_lang = lang
            self._fn = -1
            self._segc = {}
        scans = self._scans
        if stamp is None or stamp != self._warm_stamp or self._warm_keys is None:
            self._warm_keys = _keys_of(lines)
            self._warm_stamp = stamp
        keys = self._warm_keys
        if not self._warm_phase:
            scan = SCAN[lang]
            r = self._warm_at
            n = len(keys)
            while r < n:
                k = keys[r]
                if k not in scans:
                    scans[k] = scan(lines[r])
                r += 1
                if not r & 15 and _ticks_diff(_ticks_ms(), t0) >= ms:
                    self._warm_at = r
                    return False
            self._warm_phase = 1
            self._warm_words = list(scans.values())
        if self._warm_phase == 1:
            todo = self._warm_words
            while todo:
                self._add_words(todo.pop())
                if _ticks_diff(_ticks_ms(), t0) >= ms:
                    return False
            self._warm_words = None
            self._warm_phase = 2
        if self._warm_phase == 2:
            n = len(lines)
            fb, _fresh = _room(lines, self._fbuf, n)
            if self._frows is None:
                from array import array
                self._frows = array("i", [0] * 16)
            _diff(lines, fb, -1, self._frows)
            fs = [scans.get(fb[r]) for r in range(n)]
            if None in fs:
                self._warm_phase = 0         # lines moved since: their scans first
                self._warm_at = 0
                return False
            self._fbuf = fb
            self._fn = n
            self._fstale = []
            self._fscans = fs
            self._times = self._tally = None
            self._fpartial = False
            self._fstarts = []
            self._warm_phase = 3
            self._warm_at = 0
            return False
        # each run's names, the runs as the file is now (the caret's row read
        # with them: the first list's own run is its own)
        rows = self._fscans
        fb = self._fbuf
        n = len(rows)
        lua = lang == "lua"
        r = self._warm_at
        segc = self._segc
        while r < n:
            a = r
            if lua:
                r = min(n, a + 32)
            else:
                if not rows[a][5] and not rows[a][0]:
                    self._fstarts.append(a)
                r += 1
                while r < n and (rows[r][5] or rows[r][0]):
                    r += 1
            k = _seg(fb, a, r)
            if k not in segc:
                segc[k] = (({}, [(name, kind, sig, j) for j in range(r - a)
                                 for name, kind, _r, sig in rows[a + j][1] if kind == DEF or kind == VAR])
                           if lua else _py_seg(rows, a, r - a, -1))
            if _ticks_diff(_ticks_ms(), t0) >= ms:
                self._warm_at = r
                return False
        self._dirty = True
        self._file = self._file_of(rows, -1, lang)   # the runs, the top level's index
        self._warm_phase = 4
        self._warming = False
        return False

    def _warm_count(self, ms, t0):
        """`warm`'s last: how often each word stands in the file, from the
        first line again where the file's lines moved since."""
        n = self._tally
        if n is None:
            n = self._tally = {}
            self._warm_at = 0
        rows = self._fscans
        r = self._warm_at
        while self._times is None and r < len(rows):
            _count(n, rows[r:r + 16], 1)
            r += 16
            if _ticks_diff(_ticks_ms(), t0) >= ms:
                self._warm_at = r
                return False
        if self._times is None:
            self._times = n
        self._tally = None
        self._warm_phase = 5
        return True

    def warmed(self):
        """Whether the warm reached its end."""
        return self._warm_phase > 4

    def rewarm(self):
        """A document `warm` has not seen: it starts again from its first
        line, and the words' index afresh."""
        self._warm_phase = 0
        self._warming = True
        self._warm_at = 0
        self._warm_words = None
        self._words_have = set()
        self._words_idx = {}
        self._fn = -1
        self._segc = {}
        self._file = None
        self._warm_keys = None

    def _gather(self, lines, lang, row, start, recv):
        """The session's names for the word at (row, start), after `recv` and
        a dot where it is not None: (the scope's entries, the pools the
        first character indexes: [{char: entries}])."""
        if self._scans_lang != lang:
            self._scans = {}
            self._scans_lang = lang
            self._fn = -1
            self._segc = {}
        text = lines[row]
        end = start
        while end < len(text) and _ident(text[end]):
            end += 1
        mine_row = SCAN[lang](text[:start] + text[end:])   # the word typed is no name the file has
        self._read(lines, lang, row)
        self._add_words(mine_row)
        self._mine = mine_row[2]
        if len(self._entries) > 4000:
            self._entries = {}      # a file's words come and go: the memo stays bounded
        # the file's scans with the caret row's as the session reads it, in
        # place (a copy of a long file's list is milliseconds on a board)
        scans = self._fscans
        kept = scans[row]
        scans[row] = mine_row
        try:
            if recv is not None:
                self._top_defs = {}
                return self._members(scans, lang, recv), ()
            if self._dirty or self._runs_row != row or self._file is None:
                self._file = self._file_of(scans, row, lang, kept)
            groups, top_idx, top_defs = self._file
            self._top_defs = top_defs
            if lang == "lua":
                mine = self._scopes_lua(scans, row)
            else:
                mine = self._scopes_python(scans, lines, row, start, groups)
        finally:
            scans[row] = kept
        out = []
        defs = {}
        for name, kind, sig, at in mine:
            if name not in defs:
                out.append(self._entry(name, kind, sig))
                defs[name] = (kind, sig, at)
        self._defs = defs
        return out, (self._static_index(lang), top_idx, self._words_idx)

    def _read(self, lines, lang, row):
        """The model of the file (`_fbuf`, `_fscans`, `_fstarts`) brought to
        `lines`, each line that moved read again but the caret's `row` (the
        session reads its text); the rows read join `_dirty` (True where the
        count of lines moved), for `_file_of`."""
        n = len(lines)
        fb, fresh = _room(lines, self._fbuf, n)
        nold = -1 if fresh or (self._fpartial and not self._warming) else self._fn
        self._fbuf = fb
        if self._frows is None:
            from array import array
            self._frows = array("i", [0] * 16)
        rows = self._frows
        k = _diff(lines, fb, nold, rows)
        self._fn = n
        got = self._scans
        scan = SCAN[lang]
        stale = []
        if k >= 0:
            ch = [rows[i] for i in range(k)]
            for r in self._fstale:
                if r not in ch:
                    ch.append(r)
            if not ch:
                return
            fs = self._fscans
            flip = False
            for r in ch:
                if r == row:
                    stale.append(r)     # its scan stays as last read
                    continue
                key = fb[r]
                sc = got.get(key)
                if sc is None:
                    sc = got[key] = scan(lines[r])
                    self._add_words(sc)
                was = fs[r]
                if (not was[5] and not was[0]) != (not sc[5] and not sc[0]):
                    flip = True
                fs[r] = sc
                self._moved((was,), (sc,))
            self._fstale = stale
            if flip:
                self._fstarts = [r for r in range(n) if not fs[r][5] and not fs[r][0]]
                self._flip = True
            if self._dirty is not True:
                self._dirty = (self._dirty or []) + ch
            return
        # the count of lines moved (or none were read): the rows between the
        # lines alike at the start and at the end read again
        p, q = rows[0], rows[1]
        m = max(nold, 0)
        new = []
        if nold < 0:
            self._fpartial = False
        unread = []
        for r in range(p, n - q):
            sc = got.get(fb[r])
            if sc is None:
                sc = _BLANK
                if r == row:
                    stale.append(r)         # the caret's: read once it is not
                else:
                    unread.append(r)
            new.append(sc)
        # while a warm runs and more than a few lines are still to read, they
        # stay unread (`_BLANK`): the list is the names read so far, made at
        # once, and the warm's end puts the whole model in its place
        if self._warming and len(unread) > _UNREAD:
            self._fpartial = True
        else:
            for r in unread:
                key = fb[r]
                sc = new[r - p] = got[key] = scan(lines[r])
                self._add_words(sc)
        d = n - m
        for r in self._fstale:
            if r < p:
                stale.append(r)
            elif r >= m - q:
                stale.append(r + d)
        self._fstale = stale
        fs = self._fscans if nold >= 0 else []
        if nold < 0:
            self._times = None
        self._moved(fs[p:m - q], new)
        self._fscans = fs[:p] + new + fs[m - q:]
        st = self._fstarts if nold >= 0 else []
        self._fstarts = ([t for t in st if t < p]
                         + [p + i for i, sc in enumerate(new) if not sc[5] and not sc[0]]
                         + [t + d for t in st if t >= m - q])
        if len(got) > 2 * n + 256:
            fs = self._fscans
            self._scans = dict((fb[r], fs[r]) for r in range(n)
                               if r not in stale and fs[r] is not _BLANK)
        self._flip = True
        self._dirty = True

    def _file_of(self, scans, row, lang, kept=None):
        """The file's names but the caret row's: (a Python file's names by
        the def whose body binds them, its top level's entries indexed, the
        top level's names -> (kind, sig, row)). A Python file is read by its
        runs (a line at the left margin to the next), a Lua file's top level
        (its globals) by runs of 32 lines. A run whose lines are the same
        lines is not read again; where the lines but a few are the ones the
        last call read (`_dirty`, the caret's row before and now: `kept`, its
        scan as last read), only the runs holding those are, and the top
        level merges again only where one of theirs moved."""
        moved = self._dirty
        flip = self._flip
        self._dirty = None
        self._flip = False
        runs = self._runs
        was = self._runs_row
        n = len(scans)
        lua = lang == "lua"
        if runs is not None and moved is not True and not flip and (lua or (
                (was < 0 or was >= n or was == row or scans[was][5] or scans[was][0]) and (
                    kept is None or kept[5] or kept[0]))):
            # the same runs (no line in or out, the caret's rows no run's
            # first): those holding a moved row read again
            rws = list(moved or ())
            if was >= 0:
                rws.append(was)
            rws.append(row)
            hit = []
            for r in rws:
                lo, hi = 0, len(runs) - 1
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if runs[mid][0] <= r:
                        lo = mid
                    else:
                        hi = mid - 1
                if lo not in hit:
                    hit.append(lo)
            same_top = True
            for i in hit:
                a, b, _k, res = runs[i]
                got = self._run(scans, a, b, row, lang)
                if got[1] != res[1]:
                    same_top = False
                runs[i] = [a, b, None, got]
            self._runs_row = row
            groups = None if lua else _Groups(runs)
            if same_top and self._file is not None:
                return groups, self._file[1], self._file[2]
            return (groups,) + self._merge(runs)
        if lua:
            starts = list(range(0, n, 32))
        else:
            starts = [0] + [t for t in self._fstarts if t and t != row]
        if len(self._segc) > 4 * len(starts) + 64:
            self._segc.clear()
        starts.append(n)
        runs = []
        for i in range(len(starts) - 1):
            a, b = starts[i], starts[i + 1]
            runs.append([a, b, None, self._run(scans, a, b, row, lang)])
        self._runs = runs
        self._runs_row = row
        return ((None if lua else _Groups(runs)),) + self._merge(runs)

    def _run(self, scans, a, b, row, lang):
        """A run's names, kept by its lines' keys (the caret's row left out)."""
        fb = self._fbuf
        if a <= row < b:
            skip = row - a
            k = (_seg(fb, a, row), skip, _seg(fb, row + 1, b))
        else:
            skip = -1
            k = _seg(fb, a, b)
        res = self._segc.get(k) if not self._fpartial else None
        if res is None:
            if lang == "lua":
                res = ({}, [(name, kind, sig, j) for j in range(b - a) if j != skip
                            for name, kind, _r, sig in scans[a + j][1] if kind == DEF or kind == VAR])
            else:
                res = _py_seg(scans, a, b - a, skip)
            if not self._fpartial:
                self._segc[k] = res     # a run with a line not read is not kept
        return res

    def _merge(self, runs):
        """The runs' top levels as one: (its entries indexed, name -> (kind,
        sig, row)), a name the first run's that has it."""
        defs = {}
        ents = []
        for a, _b, _k, res in runs:
            for name, kind, sig, at in res[1]:
                if name not in defs:
                    defs[name] = (kind, sig, a + at)
                    ents.append(self._entry(name, kind, sig))
        if self._file_ents != ents:
            self._file_ents = ents
            self._file_idx = _index(ents)
        return self._file_idx, defs

    def _static_index(self, lang):
        got = self._static_idx.get(lang)
        if got is None:
            got = self._static_idx[lang] = _index(self._static_entries(lang))
        return got

    def _add_words(self, sc):
        """Line scan `sc`'s words into the words' index. The index only
        grows while a document is open (`rewarm` starts it afresh): a word
        a line lost stays a word, ranked last, and a board never pays a
        file's every line for the words of one."""
        have = self._words_have
        idx = self._words_idx
        for w in sc[2]:
            if w not in have and len(w) > 1 and _ident0(w[0]):
                have.add(w)
                e = self._entry(w, WORD, None)
                for c in e[2]:
                    got = idx.get(c)
                    if got is None:
                        idx[c] = [e]
                    elif got[-1] is not e:
                        got.append(e)

    def _scopes_python(self, scans, lines, row, start, groups):
        """[(name, kind, sig, row)] the caret's functions' names, innermost
        first (`groups` the file's names by the def whose body binds them,
        `_file_of`): the defs the caret's indent is inside, upwards."""
        text = lines[row]
        caret_in = _indent(text) if text.strip() else start
        chain = []
        cur = caret_in
        for r in range(row - 1, -1, -1):
            if not cur:
                break
            sc = scans[r]
            if sc[5]:
                continue
            if sc[0] < cur:
                cur = sc[0]
                d = sc[1]
                if d and d[0][1] in (DEF, CLASS):
                    chain.append(r)
        mine = []
        own = scans[row][1]
        for i in range(len(chain)):
            if not i and own:
                mine.extend((n, LOCAL if k == VAR else k, sg, row) for n, k, _r, sg in own
                            if k not in (FIELD, PARAM))
            mine.extend(groups.get(chain[i], ()))
        if not chain and own:
            mine.extend((n, k, sg, row) for n, k, _r, sg in own if k not in (FIELD, PARAM))
        return mine

    def _scopes_lua(self, scans, row):
        """The caret's locals and parameters, by Lua's blocks: a local is
        seen from its line while its block is open (the globals are the
        file's, `_file_of`)."""
        stack = []              # [(kind, row, [(name, kind, sig, row)])]
        top = []
        for r in range(row + 1):
            defs, blocks = scans[r][1], scans[r][4]
            fn_at = 0
            # the line's names: a function's params belong to the block it opens
            pending_params = [d for d in defs if d[1] == PARAM]
            for d in defs:
                name, kind, rcv, sig = d
                if kind == PARAM:
                    continue
                if kind == LOCAL:
                    (stack[-1][2] if stack else top).append((name, LOCAL, sig, r))
            for b in blocks:
                if b == "F":
                    stack.append(("F", r, [(p[0], PARAM, None, r) for p in pending_params]
                                  if not fn_at else []))
                    fn_at += 1
                elif b == "B":
                    stack.append(("B", r, []))
                elif stack:
                    stack.pop()
        mine = []
        for _k, _r, names in reversed(stack):
            mine.extend(names)
        mine.extend(top)
        return mine

    def _members(self, scans, lang, recv):
        out = []
        seen = set()
        lib = LIBRARIES.get(lang, {}).get(recv)
        if lib:
            for nm, sig in lib.items():
                seen.add(nm)
                out.append(self._entry(nm, METHOD if "(" in sig else FIELD, sig))
        pre = recv + "."
        for v in self.verb_names:
            if v.startswith(pre) and v[len(pre):] not in seen:
                nm = v[len(pre):]
                seen.add(nm)
                out.append(self._entry(nm, VERB, None))
        defs = {}
        theirs = []
        for sc in scans:
            for name, kind, rcv, sig in sc[1]:
                if kind in (FIELD, METHOD) and rcv == recv and name not in seen:
                    seen.add(name)
                    out.append(self._entry(name, kind, sig))
                    defs[name] = (kind, sig, 0)
                elif kind == DEF and recv == "self" and sig and "(self" in sig and name not in seen:
                    seen.add(name)
                    out.append(self._entry(name, METHOD, sig))
                    defs[name] = (METHOD, sig, 0)
        for sc in scans:
            for name, rcv in sc[3]:
                if rcv == recv and name not in seen:
                    seen.add(name)
                    out.append(self._entry(name, FIELD, None))
        for sc in scans:
            for name, rcv in sc[3]:
                if name not in seen:
                    seen.add(name)
                    theirs.append(self._entry(name, WORD, None))
        self._defs = defs
        return out + theirs

    # -- the list at the caret ---------------------------------------------------

    @staticmethod
    def word_at(text, col, lang):
        """(prefix, its first column, receiver) at column `col`: the
        identifier left of the caret, and the name before a dot (Lua's colon
        too) that comes before it, "" where that is no name, None where
        there is no dot."""
        a = col
        while a > 0 and _ident(text[a - 1]):
            a -= 1
        recv = None
        if a > 0 and (text[a - 1] == "." or (lang == "lua" and text[a - 1] == ":")):
            z = a - 1
            b = z
            while b > 0 and _ident(text[b - 1]):
                b -= 1
            recv = text[b:z] if b < z and _ident0(text[b]) else ""
        return text[a:col], a, recv

    def complete(self, lines, row, col, lang, most=8, explicit=False):
        """The candidates at the caret, best first, at most `most`:
        [(name, kind)]. Empty where the caret is in a string or a comment,
        or (unless `explicit`) where no word or dot is before it, the word
        is a number, or it names what a definition is making."""
        if lang not in SCAN:
            return []
        text = lines[row]
        col = min(col, len(text))
        q, start, recv = self.word_at(text, col, lang)
        if in_text(text, start, lang):
            return []
        if not explicit:
            if not q and recv is None:
                return []
            if q and not _ident0(q[0]):
                return []
            if recv is None and _defining(text, start, lang):
                return []
        if recv == "":
            return []
        key = (lang, row, start, recv)
        if key != self._session or self._names is None:
            self._session = key
            self._names = self._gather(lines, lang, row, start, recv)
            self._last = None
        ql = q.lower()
        last = self._last
        if last is not None and ql.startswith(last[0]):
            pool = last[1]          # a longer query matches only what the shorter did
        else:
            mine, idx = self._names
            if not ql:
                pool = list(mine)
                for d in idx:
                    for ents in d.values():
                        pool.extend(ents)
            else:
                pool = list(mine)
                for d in idx:
                    pool.extend(d.get(ql[0], ()))
        rank = self._rank
        # each candidate's score as one int, -score * m + its place in the
        # pool: a board's MicroPython sorts ints in C, where a tuple each is
        # an allocation and a slow compare; names break a tie where the list
        # is made (`_ranked`)
        m = len(pool) + 1
        got = []
        keep = []
        add = got.append
        kept = keep.append
        one = len(ql) == 1
        exact = False
        fuzzy = []
        # the query's characters, made once: a board's MicroPython makes a
        # string of each character a str is indexed at
        qc = [ql[k] for k in range(len(ql))]
        q0 = ql[:1]
        qs = qc[1:]
        _walk = walk
        # a score: the match's (3000 a prefix, 100 more with its case; 1050
        # one character on a word start; 1000 and its `walk` the rest), the
        # kind's weight less the name's length (e[6]), then the names taken
        # lately
        for i in range(len(pool)):
            e = pool[i]
            nm = e[0]
            if not ql:
                s = e[6] + len(nm)          # no word: the kind's weight alone
            elif e[1].startswith(ql):
                s = (3100 if nm.startswith(q) else 3000) + e[6]
                if nm == q and e[4] != WORD:
                    exact = True
            elif one:
                if ql not in e[2]:
                    continue
                s = 1050 + e[6]
            else:
                nl = e[1]
                if q0 not in e[2]:
                    continue
                p = nl.find(q0)
                for c in qs:
                    p = nl.find(c, p + 1)
                    if p < 0:
                        break
                if p < 0:
                    continue            # its characters are not all there in order
                kept(e)
                # its place in the walk below: the most it could score first
                fuzzy.append(i - (e[6] + (rank[nm] if nm in rank else 0)) * m)
                continue
            kept(e)
            if nm in rank:
                s += rank[nm]
            add(i - s * m)
        self._last = (ql, keep)
        if exact and not explicit:
            return []               # the word is a name already: nothing to add
        got.sort()
        if fuzzy:
            # a fuzzy match scores 1000, at most 50 a character of the word
            # (`walk`), its kind's weight and lift: the candidates are walked
            # best bound first, and the walk ends where the list's last row
            # is better than any left could be
            cap = 1000 + min(50 * len(qc), 1500)
            tops = []               # the list's rows' scores so far, best first
            seen = set()
            for v in got:
                e = pool[v % m]
                n = e[0]
                if not (n == q and e[4] == WORD) and n not in seen:
                    seen.add(n)
                    tops.append(-(v // m))
                    if len(tops) >= most:
                        break
            fuzzy.sort()
            full = len(tops) >= most
            for v in fuzzy:
                lift = -(v // m)
                if full and cap + lift < tops[-1]:
                    break
                i = v % m
                e = pool[i]
                s = _walk(e[1], e[3], qc)
                if s is None:
                    continue
                s += 1000 + lift
                add(i - s * m)
                nm = e[0]
                if nm not in seen:
                    seen.add(nm)
                    k = len(tops)
                    while k and tops[k - 1] < s:
                        k -= 1
                    if k < most:
                        tops.insert(k, s)
                        if full:
                            tops.pop()
                        else:
                            full = len(tops) >= most
            got.sort()
        return _ranked(got, pool, m, q, most, self._stands)

    def _stands(self, w):
        """Whether word `w` of the index stands in the file but at the caret:
        the index keeps a word a line lost, and one the warm read half typed."""
        if self._fpartial or w in self._mine:
            return True
        if self._times is None:
            n = {}
            _count(n, self._fscans, 1)
            self._times = n
        return self._times.get(w, 0) > self._fscans[self._session[1]][2].count(w)

    def _moved(self, out, into):
        """Line scans `out` left the model and `into` came: the words' count follows."""
        if self._times is None:
            self._tally = None
        else:
            _count(self._times, out, -1)
            _count(self._times, into, 1)

    def active(self):
        """Whether a session is open (a word's names gathered)."""
        return self._session is not None

    def end(self):
        """The session is over: the next word gathers its names afresh."""
        self._session = None
        self._names = None
        self._last = None

    def accepted(self, name):
        """`name` was taken: it ranks higher in the sessions after."""
        r = self._recent
        if name in r:
            r.remove(name)
        r.append(name)
        if len(r) > self.MRU:
            del r[0]
        n = len(r)
        self._rank = dict((r[i], 200 + 20 * (n - i)) for i in range(n))

    # -- what a name is ---------------------------------------------------------

    def info(self, name, kind, lang):
        """(signature, its words) for a candidate: the verb table's for a
        verb, the definition's line for the cart's own."""
        if kind == VERB:
            v = self._verb(name)
            if v is None and self._session and self._session[3]:
                v = self._verb(self._session[3] + "." + name)
            if v is not None:
                sig = v[0][0] if v[0] else name
                return sig, v[1]
            return name, ""
        d = self._defs.get(name) or self._top_defs.get(name)
        if d is not None and d[1]:
            return d[1], "line %d" % (d[2] + 1) if d[2] else ""
        if kind in (BUILTIN, MODULE):
            return BUILTINS.get(lang, {}).get(name, name), ""
        if kind in (METHOD, FIELD) and self._session and self._session[3]:
            lib = LIBRARIES.get(lang, {}).get(self._session[3], {})
            if name in lib:
                return "%s.%s" % (self._session[3], lib[name]), ""
        if d is not None:
            return name, "line %d" % (d[2] + 1)
        return name, LABEL[kind] if kind != WORD else ""

    def callable(self, name, kind, lang):
        """Whether taking `name` writes a call: a verb with a bracket in its
        signature, a function of the cart's, a builtin or library function."""
        if kind == KEYWORD or kind == WORD:
            return False
        sig = self.info(name, kind, lang)[0]
        return "(" in sig and kind != CLASS and sig.split("(")[0].split(".")[-1] == name

    # -- the call under the caret -------------------------------------------------

    def call(self, lines, row, col, lang):
        """The call the caret is inside, as (signature, index of the argument
        being typed, that argument's name, its words), or None: the bracket
        left of the caret that is not closed before it, on its line, the
        name before it a verb, a library's or the cart's own function."""
        if lang not in SCAN:
            return None
        text = lines[row]
        toks = tokens(text, lang, min(col, len(text)))
        depth = 0
        commas = 0
        i = len(toks) - 1
        while i >= 0:
            t = toks[i][0]
            if t in ")]}":
                depth += 1
            elif t in "[{":
                if not depth:
                    return None
                depth -= 1
            elif t == "(":
                if not depth:
                    break
                depth -= 1
            elif t == "," and not depth:
                commas += 1
            i -= 1
        if i < 1 or not _ident0(toks[i - 1][0][0]):
            return None
        name = toks[i - 1][0]
        recv = toks[i - 3][0] if i >= 3 and toks[i - 2][0] in ".:" else None
        if name in KEYWORDS.get(lang, ()):
            return None
        sig, words = self._sig_of(name, recv, lines, lang)
        if sig is None or "(" not in sig:
            return None
        params = _split_params(sig)
        if not params:
            return (sig, -1, "", "")
        idx = commas
        if idx >= len(params):
            if params[-1].startswith("...") or params[-1].startswith("*"):
                idx = len(params) - 1
            else:
                return (sig, -1, "", "")
        p = params[idx]
        pname = p.split("=")[0].strip()
        return (sig, idx, pname, (words or {}).get(pname, ""))

    def _sig_of(self, name, recv, lines, lang):
        if recv is not None:
            lib = LIBRARIES.get(lang, {}).get(recv)
            if lib and name in lib:
                return "%s.%s" % (recv, lib[name]), None
            v = self._verb(recv + "." + name)
            if v is not None:
                return v[0][0], v[2]
        if name in self.verb_names:
            v = self._verb(name)
            if v is not None:
                return v[0][0], v[2]
        d = self._defs.get(name) or self._top_defs.get(name)
        if d is not None and d[1]:
            return d[1], None
        # the file's own definition, wherever the session has not looked
        scan = SCAN[lang]
        for text in lines:
            if name in text and ("def" in text or "function" in text):
                for dn, kind, _r, sig in scan(text)[1]:
                    if dn == name and sig and kind in (DEF, METHOD, LOCAL):
                        return sig, None
        if recv is None:
            b = BUILTINS.get(lang, {}).get(name)
            if b is not None:
                return b, None
        return None, None


def short_sig(sig):
    """`sig` with "..." for its optional parameters: what fits a handheld's
    one line. The hint inside the call still names them all."""
    if "=" not in sig:
        return sig
    must = [p for p in _split_params(sig) if "=" not in p]
    return sig[:sig.find("(") + 1] + ", ".join(must + ["..."]) + sig[sig.rfind(")"):]


def _split_params(sig):
    inner = sig[sig.find("(") + 1:sig.rfind(")")]
    out = []
    depth = 0
    cur = ""
    for c in inner:
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        if c == "," and not depth:
            out.append(cur.strip())
            cur = ""
        else:
            cur += c
    if cur.strip():
        out.append(cur.strip())
    return [p for p in out if p not in ("self",)]


def _defining(text, start, lang):
    """Whether the word at `start` is the name a definition is making
    (`def x`, `class x`, `function x`, `local x`, `for x`): no list then."""
    head = text[:start].rstrip()
    if not head:
        return False
    for kw in (("def", "class", "for", "global", "import", "as") if lang != "lua"
               else ("function", "local", "for")):
        if head == kw or head.endswith(" " + kw) or head.endswith("\t" + kw):
            return True
    if lang == "lua" and head.endswith(","):
        h = head.lstrip()
        if h.startswith("local ") or h.startswith("for "):
            return "=" not in h and " in " not in h
    return False

