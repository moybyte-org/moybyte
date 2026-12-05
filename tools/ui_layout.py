#!/usr/bin/env python3
"""The layout check: every UI tree page the console draws, laid out at every
board's glass and at every text scale its Appearance offers, and what the C
engine reports of each settled frame:

    tools/ui_layout.py [-k BOARD_OR_SCALE] [--shots DIR] [--top N]

The matrix is the boards' own: each board.toml whose `panel` check names a
glass (`check_canvas`), its `[panel]` diagonal, its `[board]` tier, the input its
console boots on (`input_kinds` in its moy_runtime.py), and each font scale
that glass offers (`layout_base.font_scales`). The pages are the shell
goldens' surfaces (`tests/test_shell_goldens.py`'s plans: the default one,
each plan a goldens row names, a desk board's console mode), reached as a
user reaches them, on one console a run (a glass and scale, a plan).

What a finding is comes from the engine, never re-measured here: the texts
its walk drew as the toolkit fitted them (`CEngine.fits`), and its stops
where the toolkit placed them (`ui_checks.stop_boxes`). A page no walk
draws is read where it is laid out: a desk Editor workspace's panes where
the engine placed them (`placed`), a row lent to the bar's zone in the
cells the bar's rule gives it (`lent`). The rules:

  cut       a text cut with no ellipsis
  dots      a text cut to its ellipsis alone
  ellipsis  a text cut with an ellipsis, on a kind whose words are the
            page's own (a label, a button, a title: `WORDS`), not a row's data
  clipped   a text drawn whole whose clip cuts it across: a container's edge
            cuts its words where no ellipsis says so
  past      a text fitted to no room drawn past the frame's columns
  offside   a stop past the frame's columns (a pane past its area, a lent
            cell past its zone)
  spill     a text fitted to no room that runs past its own stop's box
  crowd     two texts whose ink can meet (their boxes overlap)
  hidden    a stop drawn past its canvas's rows where no view cuts it: a
            control placed out of view, which no scroll brings back
  overlap   two stops of one layer overlapping (two panes, two lent cells)
  small     a stop under the board's tap floor, under touch
  band      a stop under the hints band

`tests/test_ui_layout.py` runs the matrix and holds it to
`tests/ui_layout/known.json`, the findings of the day it was made, each
group with why: a new finding fails, a fixed one must leave the list.
This tool runs that test with its findings written out, and prints them
ranked: per surface, the findings and how cramped its texts sit (`tight`,
the share of its fitted texts within `TIGHT_PX` of their room), and the
declared pages no plan reaches.
"""
import argparse
import ast
import json
import math
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
KNOWN = os.path.join(ROOT, "tests", "ui_layout", "known.json")
OUT_ENV = "MOYBYTE_UI_LAYOUT_OUT"
SHOTS_ENV = "MOYBYTE_UI_LAYOUT_SHOTS"

WHOLE, ELLIPSIS, CUT = 0, 1, 2          # moy_ui.h's MOY_UI_FIT_*

# The kinds whose words are the page's own: an ellipsis there cuts what the
# app wrote for the page, where a list's rows, a table's cells and a card's
# title are data a name of any length fills (a cart's, a file's, a station's).
WORDS = {"page", "label", "info", "button", "toggle", "seg", "slider", "field", "link", "item",
         "menu", "tabs", "group", "empty", "progress", "dialog", "stepper", "note", "status",
         "hints", "foot", "tools", "row"}

TAP_MIN = 16            # ui_checks.TAP_MIN: the smallest stop a finger takes, at the scale
# The kinds whose rows scroll across: a card's title or a cell cut at the
# view's edge is one scrolled half out, not a text its container cuts.
ACROSS = {"cards", "table"}
TIGHT_PX = 4            # a text within this many pixels of its room sits tight

# Stops that hold other stops (ui_checks.HOLDERS): one's box over another's
# is nesting, not overlap.
HOLDERS = {"rows", "scroll", "text_view", "cards", "table", "panes", "pane", "split", "group",
           "text_editor", "canvas", "lent"}


# -- the matrix ---------------------------------------------------------------

def _inputs_of(board_dir):
    """The input a board's console boots on (the first pair of the
    `input_kinds` its moy_runtime.py hands the desktop spine; a P4 board's
    spine hands `wire_input.TOUCH_BLE_INPUTS`), or None."""
    path = os.path.join(board_dir, "modules", "moy_runtime.py")
    if not os.path.exists(path):
        return None
    tree = ast.parse(open(path, encoding="utf-8").read())
    names = {t.id: n.value for n in tree.body if isinstance(n, ast.Assign)
             for t in n.targets if isinstance(t, ast.Name)}
    for n in ast.walk(tree):
        if isinstance(n, ast.keyword) and n.arg == "input_kinds":
            v = n.value
            if isinstance(v, ast.Name) and v.id in names:
                return ast.literal_eval(names[v.id])
            if isinstance(v, (ast.Name, ast.Attribute)):
                break
    import importlib
    sys.path.insert(0, os.path.join(ROOT, "device"))
    try:
        return importlib.import_module("wire_input").TOUCH_BLE_INPUTS
    finally:
        sys.path.pop(0)


def matrix():
    """[(name, config)]: one a board's glass and font scale, each config a
    shell goldens' config (`sys_size`, `font_scale`, `windowed`: a desk
    board whose glass holds the desk at the scale, `diagonal_in`) with the
    board's `inputs`, deduplicated where two boards lay out alike (the same
    glass, diagonal, tier and inputs)."""
    sys.path.insert(0, TOOLS)
    sys.path.insert(0, ROOT)
    import board_caps
    import board_config
    import runtime  # noqa: F401  -- the flat namespace: `import layout_base` resolves
    import layout_base
    out, seen = [], {}
    for ota, d in sorted(board_caps.board_dirs().items()):
        panel = board_caps.facts(d).get("panel", {})
        if "canvas" not in panel:
            continue
        w, h = panel["canvas"]
        toml = board_config.load(d)
        b = toml.get("board", {})
        diag = toml.get("panel", {}).get("diagonal_in")
        inputs = _inputs_of(str(d))
        for fs in layout_base.font_scales(w, h):
            key = (w, h, diag, b.get("tier"), inputs and inputs[0][1], fs)
            if key in seen:
                seen[key][1]["boards"].append(ota)
                continue
            desk = b.get("tier") == "desktop" and layout_base.desk_room(w, h, fs)
            cfg = dict(sys_size=None if (w, h, fs) == (320, 240, 1) else (w, h), font_scale=fs,
                       windowed=desk, variant="dark", diagonal_in=diag,
                       inputs=tuple(tuple(p) for p in inputs) if inputs else None,
                       boards=[ota], glass=(w, h))
            row = ("%s_%dx%d_fs%d" % (ota, w, h, fs), cfg)
            seen[key] = row
            out.append(row)
    return out


def tap_floor(cfg):
    """The smallest stop a finger takes on the config's glass, in pixels:
    `chrome.MIN_TAP_MM` across where the board declares its diagonal (the
    opt-in its chrome's floor stands on), else TAP_MIN at the font scale."""
    import chrome
    fs = cfg["font_scale"]
    if not cfg["diagonal_in"]:
        return TAP_MIN * fs
    w, h = cfg["glass"]
    ppmm = math.hypot(w, h) / float(cfg["diagonal_in"]) / 25.4
    return max(TAP_MIN * fs, int(math.ceil(chrome.MIN_TAP_MM * ppmm)))


# -- the findings of one frame ----------------------------------------------------

def _meets(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def finding(rule, page, node, kind, text="", worst=0, detail=""):
    """One finding: its key (rule, page, kind, node, text) is what the known
    list names; `worst` how bad it is (pixels cut, short or over); `detail`
    the frame's numbers."""
    return {"rule": rule, "page": page, "node": node, "kind": kind, "text": text,
            "worst": int(worst), "detail": detail}


def texts(eng, content, page, whole):
    """The fit findings of the frame `eng` drew last, and (fitted, tight):
    how many texts the toolkit fitted to a room, and how many of those sit
    within TIGHT_PX of it. `whole` gathers (page, id, text, x, w) of each text
    a frame drew whole under its clips; a text cut by its clips in one frame
    that another drew whole was cut by that frame's damage, not by its
    container (`clipped` findings carry `span` for that)."""
    out, fitted, tight = [], 0, 0
    shows = {}
    x0, x1 = content[0], content[0] + content[2]
    for key, kind, how, x, y, w, h, clip, room, text in set(eng.fits()):
        if how == WHOLE and (x, y) != (0, 0) and _shown(x, y, w, h, clip)[3] and kind not in ACROSS:
            shows.setdefault((key, kind, text, x, w), []).append((clip[0], clip[2]))
        if room >= 0:
            fitted += 1
            if how != WHOLE or room - w < TIGHT_PX:
                tight += 1
        if how == CUT:
            out.append(finding("cut", page, key, kind, text, w - room,
                               "%d px in a room of %d" % (w, room)))
        elif how == ELLIPSIS and x == 0 and y == 0:
            out.append(finding("dots", page, key, kind, text, w,
                               "%d px in a room of %d" % (w, room)))
        elif how == ELLIPSIS and kind in WORDS:
            out.append(finding("ellipsis", page, key, kind, text, w - room,
                               "%d px in a room of %d" % (w, room)))
        elif room < 0 and (x < x0 or x + w > x1):
            out.append(finding("past", page, key, kind, text, max(x0 - x, x + w - x1),
                               "drawn at x %d..%d, the frame %d..%d" % (x, x + w, x0, x1)))
    # A text a frame draws through several pieces (a shift frame's, a strip's)
    # is drawn once a piece, each under its own clip: what they show together.
    for (key, kind, text, x, w), clips in shows.items():
        a = x
        for c0, c1 in sorted(clips):
            if c0 <= a:
                a = max(a, c1)
        if a < x + w or min(c[0] for c in clips) > x:
            c0, c1 = min(c[0] for c in clips), max(c[1] for c in clips)
            f = finding("clipped", page, key, kind, text, max(c0 - x, x + w - c1, 0) or 1,
                        "drawn at x %d..%d, its clips %s" % (x, x + w, sorted(set(clips))))
            f["span"] = [page, key, text, x, w]
            out.append(f)
        else:
            whole.add((page, key, text, x, w))
    return out, fitted, tight


def stops(eng, content, glass, page, floor, ctx, C, own_hit=()):
    """The stop findings of the settled frame `eng` drew last into `content`,
    `glass` (w, h) the canvas it drew into; and {id: box} of the stops that
    show (a text's own stop, for `spill`).
    A page in `own_hit` resolves its taps by a hit of its own (ui_checks.OWN_HIT):
    its stops' boxes are no floor's business."""
    out, boxes = [], {}
    over = eng.over_stops()
    x0, x1 = content[0], content[0] + content[2]
    st = []
    for sid, kind in eng.stop_kinds().items():
        b = C.api_hit_box(ctx, sid)
        if b is not None and b[2] > 0 and b[3] > 0:
            st.append((sid, kind, b, b == C.api_box(ctx, sid)))
            boxes[sid] = b
    tap = floor if eng.input == "touch" and page.split(" ", 1)[0] not in own_hit else 0
    band = eng.band_rect()
    for i, (sid, k, b, whole) in enumerate(st):
        if b[0] < x0 or b[0] + b[2] > x1:
            out.append(finding("offside", page, sid, k, worst=max(x0 - b[0], b[0] + b[2] - x1),
                               detail="at %r, the frame's columns %d..%d" % (b, x0, x1)))
        if k in HOLDERS:
            continue
        if b[1] < 0 or b[1] + b[3] > glass[1]:
            out.append(finding("hidden", page, sid, k, worst=max(-b[1], b[1] + b[3] - glass[1]),
                               detail="at %r, past the canvas's rows 0..%d where no view cuts it"
                               % (b, glass[1])))
        if whole and (b[2] < tap or b[3] < tap):
            out.append(finding("small", page, sid, k, worst=tap - min(b[2], b[3]),
                               detail="%dx%d, the floor %d" % (b[2], b[3], tap)))
        if band is not None and _meets(b, band):
            out.append(finding("band", page, sid, k, detail="at %r, the band at %r" % (b, band)))
        for sid2, k2, b2, _w in st[i + 1:]:
            if k2 not in HOLDERS and (sid in over) == (sid2 in over) and _meets(b, b2):
                ov = min(min(b[0] + b[2], b2[0] + b2[2]) - max(b[0], b2[0]),
                         min(b[1] + b[3], b2[1] + b2[3]) - max(b[1], b2[1]))
                out.append(finding("overlap", page, "%s|%s" % (sid, sid2), "%s|%s" % (k, k2), worst=ov,
                                   detail="%r over %r" % (b, b2)))
    return out, boxes


def _shown(x, y, w, h, clip):
    """What of a text's ink box (x, y, w, h) shows under its clip, as a box."""
    x0, y0 = max(x, clip[0]), max(y, clip[1])
    x1, y1 = min(x + w, clip[2]), min(y + h, clip[3])
    return (x0, y0, max(0, x1 - x0), max(0, y1 - y0))


def crowds(eng, page):
    """Two texts of one page whose ink can meet: what shows of their boxes
    (where each drew, its width and the rows its font inks at the scale,
    under the clip it drew in) overlaps. A frame with a dialog or a popover
    over its page is not read: their texts lie over the page's on purpose.
    A text drawn again where it stands (a group's rounded foot drawing its
    last button once more, under the foot's key) is one ink."""
    x = eng._x
    if x.dialog() >= 0 or x.popover() is not None:
        return []
    t = set()
    for key, kind, how, px, py, w, h, clip, room, text in eng.fits():
        b = _shown(px, py, w, h, clip)
        if b[2] > 0 and b[3] > 0 and (px, py) != (0, 0):
            t.add(b + (key, kind, text))
    t = sorted(t)
    out = []
    for i, a in enumerate(t):
        for b in t[i + 1:]:
            if b[0] >= a[0] + a[2]:
                break
            if _meets(a, b) and a[4:6] != b[4:6] and (a[6], a[0], a[2]) != (b[6], b[0], b[2]):
                ov = min(min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]),
                         min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
                out.append(finding("crowd", page, "%s|%s" % (a[4], b[4]), "%s|%s" % (a[5], b[5]),
                                   "%s|%s" % (a[6], b[6]), ov, "%r over %r" % (a[:4], b[:4])))
    return out


def spills(eng, page, boxes):
    """A text the toolkit fitted to no room that runs past its own stop's box."""
    out = []
    for key, kind, how, x, y, w, _h, _clip, room, text in set(eng.fits()):
        b = boxes.get(key)
        if room < 0 and b is not None and (x < b[0] or x + w > b[0] + b[2]) and b[1] <= y < b[1] + b[3]:
            out.append(finding("spill", page, key, kind, text, max(b[0] - x, x + w - b[0] - b[2]),
                               "drawn at x %d..%d, its stop %d..%d" % (x, x + w, b[0], b[0] + b[2])))
    return out


def _boxed(rule, page, boxes, x0, x1):
    """`offside` for each (key, kind, box) past columns x0..x1, `overlap`
    for each two that meet."""
    out = []
    for i, (key, kind, b) in enumerate(boxes):
        if b[0] < x0 or b[0] + b[2] > x1:
            out.append(finding("offside", page, key, kind, worst=max(x0 - b[0], b[0] + b[2] - x1),
                               detail="at %r, the %s's columns %d..%d" % (b, rule, x0, x1)))
        for key2, kind2, b2 in boxes[i + 1:]:
            if _meets(b, b2):
                out.append(finding("overlap", page, "%s|%s" % (key, key2), "%s|%s" % (kind, kind2),
                                   detail="%r over %r" % (b, b2)))
    return out


def placed(eng, page, area):
    """The findings of a page laid out and drawn by no walk of its own (a
    desk Editor workspace, `CEngine.place`): its panes, whose bodies are
    pages of their own, each checked where it draws."""
    boxes = [(n.key, "pane", tuple(r)) for n, r, _p in eng.arranged[0]]
    return _boxed("area", page, boxes, area[0], area[0] + area[2])


def lent(zone, page, rect):
    """The findings of a row lent to the bar (`uitree_editor.BarZone`),
    whose cells the bar lays out and taps by its own rule: each cell in
    the zone `rect`."""
    boxes = [(c[2] or c[1], c[1], c[0]) for c in zone._layout(rect)[0]]
    return _boxed("zone", page, boxes, rect[0], rect[0] + rect[2])


# -- the known list and the report ------------------------------------------------

def key(f, run):
    """A finding's key in the known list: its rule, page, kind and node, its
    text where it has one, and the run (`combination/plan`) that found it."""
    return "%s %s %s %s%s @%s" % (f["rule"], f["page"], f["kind"], f["node"],
                                  (" " + json.dumps(f["text"])) if f["text"] else "", run)


def load_known(path=KNOWN):
    """{key: why} of the known list: each group's `why` over its `keys`."""
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    out = {}
    for g in doc["groups"]:
        for k in g["keys"]:
            out[k] = g["why"]
    return out


def rank(reports):
    """The surfaces worst first: [(score, surface, runs, counts, tight, findings)],
    a surface's score its findings weighted by rule, plus its tight share
    weighed by how many fitted texts it stands on (40 or more: in full)."""
    weight = {"cut": 6, "dots": 6, "hidden": 6, "offside": 5, "crowd": 5, "clipped": 5, "past": 4,
              "spill": 4, "overlap": 4, "band": 4, "ellipsis": 3, "small": 1}
    pages = {}
    for combo, r in reports.items():
        for s in r["surfaces"]:
            p = pages.setdefault(s["surface"], {"combos": {}, "counts": {}, "fitted": 0, "tight": 0,
                                                "findings": []})
            p["fitted"] += s["fitted"]
            p["tight"] += s["tight"]
            if s["findings"]:
                p["combos"][combo] = len(s["findings"])
            for f in s["findings"]:
                p["counts"][f["rule"]] = p["counts"].get(f["rule"], 0) + 1
                p["findings"].append(dict(f, combo=combo))
    out = []
    for name, p in pages.items():
        tight = p["tight"] / float(p["fitted"]) if p["fitted"] else 0.0
        score = sum(weight[r] * n for r, n in p["counts"].items()) + 10 * tight * min(1.0, p["fitted"] / 40.0)
        out.append((score, name, p["combos"], p["counts"], tight, p["findings"]))
    out.sort(key=lambda t: -t[0])
    return out


def declared_pages():
    """Every page function the console's modules (`uitree_compile.SYSTEM`) and
    the seed carts declare, named as the check names a page ("runtime.MODULE
    FUNCTION", "cart:ID FUNCTION")."""
    sys.path.insert(0, TOOLS)
    sys.path.insert(0, ROOT)
    import glob
    import importlib.util
    import uitree_check
    from uitree_compile import SYSTEM
    out = set()
    for m in SYSTEM:
        path = importlib.util.find_spec("runtime." + m).origin
        tree = ast.parse(open(path, encoding="utf-8").read())
        out.update("runtime.%s %s" % (m, f) for f in uitree_check.page_functions(tree))
    for main in sorted(glob.glob(os.path.join(ROOT, "system_carts", "*.moy", "main.py"))):
        tree = ast.parse(open(main, encoding="utf-8").read())
        cart = os.path.basename(os.path.dirname(main))[:-4]
        out.update("cart:%s %s" % (cart, f) for f in uitree_check.page_functions(tree))
    return out


def report(reports, top=25):
    lines = []
    total = sum(len(s["findings"]) for r in reports.values() for s in r["surfaces"])
    lines.append("%d findings over %d runs (a board's glass and font scale, a goldens plan)"
                 % (total, len(reports)))
    combos = {}
    for run, r in reports.items():
        c = combos.setdefault(run.split("/")[0], [0, 0, r["floor"], r["input"]])
        c[0] += len(r["surfaces"])
        c[1] += sum(len(s["findings"]) for s in r["surfaces"])
    for combo, (n, found, floor, inp) in sorted(combos.items()):
        lines.append("  %-26s %4d surfaces  %4d findings  floor %d px  input %s" % (combo, n, found, floor, inp))
    drawn = {p for r in reports.values() for sf in r["surfaces"] for p in sf["pages"]}
    unseen = sorted(declared_pages() - drawn)
    lines.append("")
    lines.append("%d declared pages no run drew (no goldens plan reaches them):" % len(unseen))
    lines += ["  " + p for p in unseen]
    lines.append("")
    lines.append("surfaces, worst first (score: findings by rule's weight + 10 x tight share):")
    for score, name, combos, counts, tight, found in rank(reports)[:top]:
        lines.append("  %6.1f  %-28s tight %3d%%  %s" % (
            score, name, round(100 * tight), " ".join("%s:%d" % kv for kv in sorted(counts.items()))))
        for f in sorted(found, key=lambda f: -f["worst"])[:4]:
            lines.append("            %-8s %-32s %s %s %s" % (
                f["rule"], f["combo"], f["kind"], f["node"] or "-",
                (repr(f["text"]) + " ") if f["text"] else "") + f["detail"])
    return "\n".join(lines)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-k", default=None, help="the combinations to run (pytest -k)")
    ap.add_argument("--shots", default=None, help="write each surface's settled glass here as PNG")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--out", default=None, help="the directory the findings are written to")
    ap.add_argument("--matrix", action="store_true", help="print the matrix and stop")
    a = ap.parse_args(argv)
    if a.matrix:
        for name, cfg in matrix():
            print("%-34s boards %s floor %s inputs %s" % (name, ",".join(cfg["boards"]), tap_floor(cfg),
                                                          cfg["inputs"]))
        return 0
    import tempfile
    out = a.out or tempfile.mkdtemp(prefix="ui-layout-")
    env = dict(os.environ, **{OUT_ENV: out})
    if a.shots:
        env[SHOTS_ENV] = os.path.abspath(a.shots)
    cmd = [sys.executable, "-m", "pytest", "-q", "-n", "4", "-p", "no:cacheprovider",
           os.path.join(ROOT, "tests", "test_ui_layout.py")]
    if a.k:
        cmd += ["-k", a.k]
    rc = subprocess.call(cmd, cwd=ROOT, env=env)
    reports = {}
    for n in sorted(os.listdir(out)):
        if n.endswith(".json"):
            with open(os.path.join(out, n), encoding="utf-8") as f:
                r = json.load(f)
            reports[r["combo"]] = r
    print(report(reports, a.top))
    print("findings: %s" % out)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
