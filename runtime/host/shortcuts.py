"""The console's keys, per input and per host: the one table the Handbook's
Shortcuts page is generated from (`runtime/host/handbook_source.py`), host-only
like the book's other sources. docs/history/input_review_2026-12.md §5 is the design;
`tests/test_shortcuts.py` fails a verb with no key on a host, and a browser
key that the browser keeps for itself.

Each row is a verb and its keys on each host, in the order the page lists
them. A host is an input as the console meets it: a desk keyboard on a board
or the simulator, the same keyboard in the browser page, the T-Deck's
keyboard and trackball, and a gamepad (the Gamepad3's chords are in its
board README). A key the browser keeps for itself (`BROWSER_KEEPS`) is never
the browser's: its column names the stand-in.
"""

HOSTS = (("keys", "Desk keyboard"), ("browser", "In a browser"), ("tdeck", "T-Deck"),
         ("pad", "Gamepad"))

ALL_HOSTS = HOSTS + (("touch", "Touch screen"),)

# The chords a browser keeps before a page sees them (a new window, a tab,
# the task manager, the tab strip) and the key its OS keeps (Super).
BROWSER_KEEPS = ("Ctrl+N", "Ctrl+T", "Ctrl+W", "Ctrl+Tab", "Ctrl+PgUp", "Ctrl+PgDn",
                 "Ctrl+Shift+Esc", "Super")

# (verb, {host: keys}); "browser" missing is the desk keyboard's keys
ROWS = (
    ("Back", {"keys": "Esc", "tdeck": "Backspace; in text Mic+Backspace", "pad": "B",
              "touch": "The back arrow"}),
    ("The system menu", {"keys": "Super", "browser": "Alt", "tdeck": "Mic", "pad": "Start",
                         "touch": "The Moy button"}),
    ("The task manager", {"keys": "Super held, Ctrl+Shift+Esc", "browser": "Alt held",
                          "tdeck": "Mic held", "pad": "Start held",
                          "touch": "Tasks in the Moy menu"}),
    ("Confirm", {"keys": "Enter", "tdeck": "Enter, the trackball's press", "pad": "A",
                 "touch": "A tap"}),
    ("The menu of a row or card", {"keys": "M, Shift+F10, the Menu key", "browser": "M",
                                   "tdeck": "M", "pad": "X", "touch": "A long press"}),
    ("The tabs", {"keys": "Q and E, Ctrl+Tab, Ctrl+PgUp and Ctrl+PgDn",
                  "browser": "Q and E; in the Editor Ctrl+[ and Ctrl+]", "tdeck": "Q and E",
                  "pad": "L and R", "touch": "The tab bar"}),
    ("The screens", {"keys": "Super+Left and Super+Right",
                     "browser": "the screens indicator, or Super+Left and Super+Right in full screen",
                     "tdeck": "Mic+Q and Mic+E", "pad": "Start+L and Start+R",
                     "touch": "The screens indicator"}),
    ("New", {"keys": "N, Ctrl+N", "browser": "N", "tdeck": "N", "pad": "X, the row's menu",
             "touch": "New"}),
    ("Rename", {"keys": "F2", "tdeck": "M, the row's menu", "pad": "X, the row's menu",
                "touch": "A long press, then Rename"}),
    ("Duplicate", {"keys": "Ctrl+D", "tdeck": "M, the row's menu", "pad": "X, the row's menu",
                   "touch": "A long press, then Duplicate"}),
    ("Delete", {"keys": "Del", "tdeck": "M, the row's menu", "pad": "X, the row's menu",
                "touch": "A long press, then Delete"}),
    ("Find", {"keys": "/, Ctrl+F", "tdeck": "/ (Sym+G)", "pad": "the page's Find",
              "touch": "The search field"}),
    ("Undo and redo", {"keys": "Ctrl+Z and Ctrl+Y", "browser": "Ctrl+Z and Ctrl+Y (Cmd on a Mac)",
                       "tdeck": "in text Mic+Z and Mic+Y", "pad": "the bar's Undo and Redo",
                       "touch": "The bar's Undo and Redo"}),
    ("Cut, copy, paste, select all", {"keys": "Ctrl+X, C, V and A (Super on a board too)",
                                      "browser": "Ctrl+X, C, V and A (Cmd on a Mac)",
                                      "tdeck": "in text Mic+X, C, V and A",
                                      "pad": "a long press's Cut, Copy and Paste",
                                      "touch": "A long press's Cut, Copy and Paste"}),
    ("Select text", {"keys": "Shift with the arrows", "tdeck": "Shift with the trackball",
                     "pad": "the editor's Select", "touch": "A long press and drag"}),
    ("Leave text", {"keys": "Esc: the popup, the selection, then the text", "tdeck": "Mic+Backspace",
                    "pad": "B", "touch": "Tap outside the text"}),
    ("The Terminal's copy and paste", {"keys": "Ctrl+Shift+C and Ctrl+Shift+V",
                                       "tdeck": "its key row", "pad": "its key row",
                                       "touch": "Its key row"}),
    ("Pause a game", {"keys": "Esc, or Esc held where the game reads Esc", "tdeck": "Mic",
                      "pad": "Start", "touch": "The pause button"}),
    ("The Handbook", {"keys": "F1", "tdeck": "the system menu's Handbook",
                      "pad": "the system menu's Handbook", "touch": "Handbook in the Moy menu"}),
)

_BY_VERB = dict(ROWS)

# The ten `{key:ACTION}` names a Handbook page may use, each derived from ROWS
# (or the console's directional controls for `move`) as a phrase that can start
# a sentence.
ACTIONS = ("ok", "back", "menu", "tasks", "more", "pause", "handbook", "select_all", "move", "step")

_ACTION_VERB = {
    "ok": "Confirm",
    "back": "Back",
    "menu": "The system menu",
    "tasks": "The task manager",
    "more": "The menu of a row or card",
    "pause": "Pause a game",
    "handbook": "The Handbook",
    "select_all": "Cut, copy, paste, select all",
    "step": "The tabs",
}

_MOVE_KEYS = {
    "keys": "The arrow keys",
    "browser": "The arrow keys",
    "tdeck": "The trackball or WASD",
    "pad": "The D-pad",
    "touch": "The touch stick",
}


def keys(verb_keys, host):
    """A row's keys on `host`: its own, else the desk keyboard's (a browser
    names its own only where it differs)."""
    return verb_keys.get(host) or verb_keys["keys"]


def _cap(text):
    return text[0].upper() + text[1:] if text else text


def action_phrase(action, host):
    """The `{key:ACTION}` phrase for `action` on `host`, suitable to start a
    sentence, derived from ROWS."""
    if action == "move":
        return _MOVE_KEYS.get(host, _MOVE_KEYS["keys"])
    verb = _ACTION_VERB.get(action)
    if verb is None:
        raise KeyError("unknown Handbook key action %r" % (action,))
    raw = keys(_BY_VERB[verb], host)
    if action == "select_all":
        if host in ("keys", "browser"):
            return "Ctrl+A"
        if host == "tdeck":
            return "Mic+A"
        return _cap(raw)
    if action == "pause" and host in ("keys", "browser"):
        return "Esc"
    if action == "step":
        return _cap(raw.split(",")[0].split(";")[0].strip())
    return _cap(raw)


def action_table():
    """Every `{key:ACTION}` phrase for every host, for runtime host resolution."""
    hosts = tuple(h for h, _t in ALL_HOSTS)
    return {h: {a: action_phrase(a, h) for a in ACTIONS} for h in hosts}


def page(host=None):
    """The Handbook's Shortcuts page: only `host`'s column when `host` is
    named, else a host-tagged step per host for runtime filtering."""
    steps = []
    hosts = [(h, t) for h, t in ALL_HOSTS if h == host] if host else list(ALL_HOSTS)
    for h, title in hosts:
        lines = ["%s: %s." % (verb, keys(k, h)) for verb, k in ROWS]
        st = {"h": title, "p": "\n\n".join(lines)}
        if not host:
            st["on"] = "host:" + h
        steps.append(st)
    return {"id": "shortcuts", "title": "Shortcuts", "tab": "", "steps": steps}
