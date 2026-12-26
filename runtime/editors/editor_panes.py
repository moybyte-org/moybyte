"""The desk Editor's workspaces (docs/media/look_2026-10/EDITOR_LAYOUT.md,
concept B, and MAXIMISE_VARIANTS.md's Resize, R-01): what a pane can show
and the sizes the panes keep. The workspaces' trees are pages
(runtime/editors/editor_ui.py's `SPACES`), laid out by the Editor engine's
panes (runtime/uitree/uitree_editor.py).

Each pane but one in a split starts at a fixed size (the pictures' pane
sizes at 1024 x 600 and 800 x 480) and the one that grows takes what is
left, so a bigger window gives the scrolling pane (Code, the Reference,
Art's Map) the difference and the canvas and the game keep their zoom. A
divider moves to any pixel and stops at its neighbour's minimum; the
minimums are the T-Deck's (docs/history/studio_2026-09.md §4.2): the game
at 1x under its header, a canvas the T-Deck's page under its bar plus the
header. A pane that scrolls has the floor that keeps its header.

A pane is a tuple of content keys (`CONTENTS`): one is a pane with a title,
several a tabbed pane. Sizes are in glass pixels at chrome size 1 and are
multiplied by `unit` (the desk's chrome size over the render scale)."""

GUTTER = 6                  # between panes and round the panes area
HEADER = 32                 # a pane's header row
EDGE = 3                    # the focused pane's `value` edge along its top
RADIUS = 8                  # a pane's card
HANDLE = (6, 36)            # a divider's handle, drawn
HANDLE_HIT = (16, 48)       # ...and the touch it takes
DRAG_SLOP = 8               # a touch drag's travel before it takes
KEY_STEP = 8                # Ctrl+Alt+arrow moves a divider this far

GAME_MIN = (320, 240 + HEADER)          # the game at 1x under its header
CANVAS_MIN = (320, 222 + HEADER)        # the T-Deck's page under its bar
FLOOR = (64, HEADER + 16)               # a scrolling pane keeps its header
# The Sound workspace's column: the Song pane over the Music pane. The Song
# pane is its header, the lanes' ruler and the pads round them
# (music_view.MusicView.lanes_geom, editor_parts.PartHost.draw_slots) and
# four lanes SONG_LANE tall at the least, a slot's notes legible on its chip.
# The Music pane is headless: its rows over and under the note grid
# (editor_sound.py) and the grid's rows at their least, GRID_ROW tall
# (note_grid.ROW_LEAST), two octaves where the area holds them beside
# the song (SOUND_ROOM, `song_start`), one at the least (the grid shows as
# many as its room holds, music_editor_ui.SoundPane).
SONG_LANE = 22
SONG_MIN = (64, HEADER + 34 + 4 * SONG_LANE)
SONG_START = 214
GRID_ROW = 4
SOUND_ROWS = 158
SOUND_MIN = (320, SOUND_ROWS + 12 * GRID_ROW)
SOUND_ROOM = SOUND_ROWS + 24 * GRID_ROW

# content -> (label, icon, Editor tab or None, minimum)
CONTENTS = {
    "cards": ("Settings", "sliders", "cards", FLOOR),
    "code": ("Code", "code", "code", FLOOR),
    "blocks": ("Blocks", "blocks", "blocks", FLOOR),
    "paint": ("Sprite", "sprite", "paint", CANVAS_MIN),
    "map": ("Map", "map", "map", CANVAS_MIN),
    "scene": ("Scene", "scene", "scene", CANVAS_MIN),
    "music": ("Sound", "music", "music", SOUND_MIN),
    "game": ("Game", "game", None, GAME_MIN),
    "sheet": ("Sheet", "sprite", None, FLOOR),
    "sprites": ("Sprites", "sprite", None, FLOOR),
    "sounds": ("Sounds", "music", None, FLOOR),
    "maps": ("Map", "map", None, FLOOR),
    "log": ("Log", "doc", None, FLOOR),
    "song": ("Song", "music", None, SONG_MIN),
    "actor": ("Actor", "scene", None, FLOOR),
    "stamps": ("Stamps", "stamp", None, FLOOR),
    "palette": ("Block palette", "blocks", None, FLOOR),
    "made": ("Code", "lock", None, FLOOR),
    # the Editor's theme mode (runtime/editors/theme_editor.py): its one tab
    "theme_config": ("Config", "sliders", "theme_config", FLOOR),
    # Editor Junior (runtime/editors/junior.py): its whole frame, drawn there
    "junior": ("Junior", "blocks", None, FLOOR),
}

# (key, label, icon) in the app's row's order, the handheld ladder's; Ctrl+1
# ... 6 is this order among the workspaces the cart has.
WORKSPACES = (
    ("settings", "Settings", "sliders"),
    ("blocks", "Blocks", "blocks"),
    ("code", "Code", "code"),
    ("art", "Art", "sprite"),
    ("world", "World", "scene"),
    ("sound", "Sound", "music"),
)
KEYS = tuple(k for k, _l, _i in WORKSPACES)
# The theme mode's one workspace: Config alone. Not on the app's row.
THEME = "theme"
# Editor Junior's one workspace (runtime/editors/junior.py). Not on the row.
JUNIOR = "junior"

# The Editor tab each workspace stands for where one tab is asked of it
# (the handheld ladder's, the history's): its first pane's.
HOME_TAB = {"settings": "cards", "blocks": "blocks", "code": "code", "art": "paint",
            "world": "scene", "sound": "music"}

# The panes that serve one Editor tab's work beside it, by that tab: where
# the open cart has not got the tab (`EditorApp._offers`), they go with it.
SERVES = {"sheet": "paint", "sprites": "paint", "maps": "map", "sounds": "music",
          "song": "music", "actor": "scene", "stamps": "scene"}


def tab_for(content):
    """The Editor tab whose work pane `content` is: its own, else the one it
    serves (SERVES), else None (the Game, the Log)."""
    return CONTENTS[content][2] or SERVES.get(content)


def song_start(h):
    """The Song pane's start in a panes area `h` desk units tall: SONG_START
    where the Music pane keeps its two octaves under it, else what leaves
    them, never under the song's least."""
    return max(SONG_MIN[1], min(SONG_START, h - 2 * GUTTER - SOUND_ROOM))


def tall(w, h, upright=False):
    """Whether a panes area `w` x `h` stacks its panes, the work over the Run
    slot (`editor_ui.UP`), where two columns would be slivers: one taller
    than wide by a quarter that holds two canvases, or any narrow one on an
    `upright` glass (the on-screen keyboard takes its foot, and the panes
    keep their places)."""
    return not wide(w) and (upright or (h * 4 >= w * 5 and h >= 2 * CANVAS_MIN[1] + 3 * GUTTER))


def low_start(w, h):
    """The Run slot's height under the work on an upright desk: the game at
    2x under its header where the work keeps as much over it, else at 1x."""
    two = 480 + HEADER + 2 * EDGE
    return two if w >= 640 + 2 * GUTTER and h >= 2 * two + 3 * GUTTER else 282


def wide(w):
    """Whether a panes area `w` wide takes the 1024 arrangement (a Run slot
    over a context pane); narrower, one tabbed pane at the right."""
    return w >= 960
