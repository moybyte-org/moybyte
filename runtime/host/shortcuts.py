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

# The chords a browser keeps before a page sees them (a new window, a tab,
# the task manager, the tab strip) and the key its OS keeps (Super).
BROWSER_KEEPS = ("Ctrl+N", "Ctrl+T", "Ctrl+W", "Ctrl+Tab", "Ctrl+PgUp", "Ctrl+PgDn",
                 "Ctrl+Shift+Esc", "Super")

# (verb, {host: keys}); "browser" missing is the desk keyboard's keys
ROWS = (
    ("Back", {"keys": "Esc", "tdeck": "Backspace; in text Mic+Backspace", "pad": "B"}),
    ("The system menu", {"keys": "Super", "browser": "Alt", "tdeck": "Mic", "pad": "Start"}),
    ("The task manager", {"keys": "Super held, Ctrl+Shift+Esc", "browser": "Alt held",
                          "tdeck": "Mic held", "pad": "Start held"}),
    ("Confirm", {"keys": "Enter", "tdeck": "Enter, the trackball's press", "pad": "A"}),
    ("The menu of a row or card", {"keys": "M, Shift+F10, the Menu key", "browser": "M",
                                   "tdeck": "M", "pad": "X"}),
    ("The tabs", {"keys": "Q and E, Ctrl+Tab, Ctrl+PgUp and Ctrl+PgDn",
                  "browser": "Q and E; in the Editor Ctrl+[ and Ctrl+]", "tdeck": "Q and E",
                  "pad": "L and R"}),
    ("The screens", {"keys": "Super+Left and Super+Right",
                     "browser": "the screens indicator, or Super+Left and Super+Right in full screen",
                     "tdeck": "Mic+Q and Mic+E", "pad": "Start+L and Start+R"}),
    ("New", {"keys": "N, Ctrl+N", "browser": "N", "tdeck": "N", "pad": "X, the row's menu"}),
    ("Rename", {"keys": "F2", "tdeck": "M, the row's menu", "pad": "X, the row's menu"}),
    ("Duplicate", {"keys": "Ctrl+D", "tdeck": "M, the row's menu", "pad": "X, the row's menu"}),
    ("Delete", {"keys": "Del", "tdeck": "M, the row's menu", "pad": "X, the row's menu"}),
    ("Find", {"keys": "/, Ctrl+F", "tdeck": "/ (Sym+G)", "pad": "the page's Find"}),
    ("Undo and redo", {"keys": "Ctrl+Z and Ctrl+Y", "browser": "Ctrl+Z and Ctrl+Y (Cmd on a Mac)",
                       "tdeck": "in text Mic+Z and Mic+Y", "pad": "the bar's Undo and Redo"}),
    ("Cut, copy, paste, select all", {"keys": "Ctrl+X, C, V and A (Super on a board too)",
                                      "browser": "Ctrl+X, C, V and A (Cmd on a Mac)",
                                      "tdeck": "in text Mic+X, C, V and A",
                                      "pad": "a long press's Cut, Copy and Paste"}),
    ("Select text", {"keys": "Shift with the arrows", "tdeck": "Shift with the trackball",
                     "pad": "the editor's Select"}),
    ("Leave text", {"keys": "Esc: the popup, the selection, then the text", "tdeck": "Mic+Backspace",
                    "pad": "B"}),
    ("The Terminal's copy and paste", {"keys": "Ctrl+Shift+C and Ctrl+Shift+V",
                                       "tdeck": "its key row", "pad": "its key row"}),
    ("Pause a game", {"keys": "Esc, or Esc held where the game reads Esc", "tdeck": "Mic",
                      "pad": "Start"}),
    ("The Handbook", {"keys": "F1", "tdeck": "the system menu's Handbook",
                      "pad": "the system menu's Handbook"}),
)


def keys(verb_keys, host):
    """A row's keys on `host`: its own, else the desk keyboard's (a browser
    names its own only where it differs)."""
    return verb_keys.get(host) or verb_keys["keys"]


def page():
    """The Handbook's Shortcuts page: a step per host, a line per verb."""
    steps = []
    for host, title in HOSTS:
        lines = ["%s: %s." % (verb, keys(k, host)) for verb, k in ROWS]
        steps.append({"h": title, "p": "\n\n".join(lines)})
    return {"id": "shortcuts", "title": "Shortcuts", "tab": "", "steps": steps}
