"""The Editor's head row as a `uitree` page, lent to the shell's bar
(`tools lend="bar"`, replayed into the bar's zone by
`uitree_editor.BarZone`), one lender shown at a time. On a handheld: the
cart's tabs, undo, redo and Play, Restart and Stop in Play's place while a
playtest runs, and before the tabs the way back to Editor Junior on a cart
it was left for (its Help, the Handbook on the tab's page, is the system
menu's HANDBOOK row: the bar has no room for it); in theme mode, Done, the
theme's name, undo and redo. On the desk: the cart's workspaces in their
place, Help, Restart marked while an edit waits for it; in theme mode, undo and redo (the desk's Done is its
window's).

`EditorApp` (editor_app.py) is the host: it offers the console's values
this row shows to the state (`head_sync`, `Engine.offer`) and does what each action
asks (`_activate_zone_tab`, `close_theme`).

On the desk each workspace is a page of its own (`SPACES`): its panes
(`ui.panes`), which the desk places and whose bodies it draws, each its
content's own page (`EditorDesk.pane_body`). Its shape and starting sizes follow the area and
the cart through state its host writes (`EditorDesk._sync`): `big` (the
1024 arrangement, a Run slot over a context pane; else one tabbed pane at
the right), the start sizes in desk units (`col_w`, `run_h`, `art_w`,
`set_w`, `song_h`, and an upright area's `low_h`, `art_h`, `pal_w` and `sheet_up`), the cart's tabs (`has_*`) and `game`;
the held sizes (`z_*`) are the dividers' and the board remembers them."""
import uitree as ui
from editor_panes import WORKSPACES, KEYS, THEME, JUNIOR, CONTENTS

# The host (an EditorApp), set by it once.
_host = [None]

TABS = ("cards", "blocks", "code", "paint", "map", "scene", "music")

# The desk's tabbed panes' tabs, an enum each: the contents they show.
TAB_SETS = {"t_side": ("sprites", "sounds", "maps", "log"),
            "t_side_n": ("game", "sprites", "sounds", "maps", "log"),
            "t_run": ("scene", "game"),
            "t_blocks_n": ("scene", "game", "palette", "made"),
            "t_map": ("map", "game"),
            "t_actors": ("actor", "stamps"),
            "t_actors_n": ("actor", "stamps", "game"),
            "t_blocks_up": ("scene", "game", "made")}

s = ui.state(
    tab=ui.enum(*TABS, init="cards"),
    theme=False, theme_name="",
    has_blocks=True, has_code=True, has_paint=True, has_map=True, has_scene=True,
    has_music=True,
    can_undo=False, can_redo=False, playing=False,
    from_junior=False,          # a cart Junior was left for: the way back to it
    desk=False, space=ui.enum(*KEYS, init="settings"),
    junior=False, words_on=False,
    has_space_settings=True, has_space_blocks=True, has_space_code=True, has_space_art=True,
    has_space_world=True, has_space_sound=True, restart_owed=False,
    # the desk's workspaces (`SPACES`): what the area and the cart make them
    big=True, game=True, has_cards=True, grown=ui.opt(""),
    col_w=340, run_h=282, art_w=400, set_w=360, song_h=214, low_h=282, art_h=400, pal_w=200,
    sheet_up=True,
    z_cards=ui.opt(0), z_right=ui.opt(0), z_run=ui.opt(0), z_palette=ui.opt(0),
    z_paint=ui.opt(0), z_sheet=ui.opt(0), z_sounds=ui.opt(0), z_song=ui.opt(0),
    z_low=ui.opt(0), z_art=ui.opt(0), z_game=ui.opt(0),
    **dict((k, ui.enum(*v, init=v[0])) for k, v in TAB_SETS.items())
)
HAS_SPACE = tuple((k, "has_space_" + k) for k in KEYS)     # (a workspace, the state that offers it)
ui.labels("TABS", {"cards": "Config", "blocks": "Blocks", "code": "Code", "paint": "Sprites",
                   "map": "Map", "scene": "Scene", "music": "Music"})
ui.labels("TAB_ICONS", {"cards": "edit", "blocks": "blocks", "code": "code", "paint": "paint",
                        "map": "map", "scene": "scene", "music": "music"})
ui.labels("SPACES", {k: label for k, label, _i in WORKSPACES})
ui.labels("PANES", {c: v[0] for c, v in CONTENTS.items()})
ui.labels("SPACE_ICONS", {k: icon for k, _l, icon in WORKSPACES})


def open_tab():
    """A tab taken on the bar (the open one again too: the Code tab's
    scripts)."""
    _host[0].open_zone_tab(s.tab)


def open_space():
    """A desk workspace taken on the bar."""
    _host[0].open_zone_tab("ws:" + s.space)


def undo():
    _host[0].open_zone_tab("undo")


def redo():
    _host[0].open_zone_tab("redo")


def play():
    _host[0].open_zone_tab("play")


def restart():
    _host[0].open_zone_tab("restart")


def stop():
    _host[0].open_zone_tab("stop")


def help_():
    """The Handbook on the page for the tab in front (`EditorApp.help`)."""
    _host[0].open_zone_tab("help")


def to_junior():
    _host[0].open_zone_tab("to_junior")


def theme_done():
    h = _host[0]
    h.ws.defer(h.close_theme)


ui.action("open_tab", "Open", open_tab)
ui.action("open_space", "Open", open_space)
ui.action("undo", "Undo", undo, when="can_undo", off="grey")
ui.action("redo", "Redo", redo, when="can_redo", off="grey")
ui.action("play", "Play", play)
ui.action("restart", "Restart", restart)
ui.action("stop", "Stop", stop)
ui.action("help", "Help", help_, hint="")
ui.action("theme_done", "Done", theme_done)
ui.action("to_junior", "Back to Junior", to_junior)


def words():
    _host[0].open_zone_tab("words")


def grow():
    _host[0].open_zone_tab("grow")


ui.action("words", "Aa", words)
ui.action("words_off", "Aa", words)
ui.action("grow", "Grow", grow)


def head():
    with ui.page("Editor"):
        with ui.tools("head", lend="bar", shown="!theme && !desk"):
            ui.button("to_junior", icon="back", alone=True, shown="from_junior")
            ui.tabs("tab", "TABS", icons="TAB_ICONS", on="open_tab",
                    offered={"blocks": "has_blocks", "code": "has_code", "paint": "has_paint",
                             "map": "has_map", "scene": "has_scene", "music": "has_music"})
            ui.button("undo", icon="undo", alone=True)
            ui.button("redo", icon="redo", alone=True)
            ui.button("play", icon="run", kind="primary", shown="!playing")
            ui.button("restart", icon="rotate", kind="primary", shown="playing")
            ui.button("stop", icon="stop", kind="primary", shown="playing")
        with ui.tools("theme_head", lend="bar", shown="theme && !desk"):
            ui.button("theme_done", icon="back", alone=True)
            ui.label("{theme_name}")
            ui.button("undo", icon="undo", alone=True)
            ui.button("redo", icon="redo", alone=True)
        with ui.tools("desk_head", lend="bar", shown="desk && !theme && !junior"):
            ui.tabs("space", "SPACES", icons="SPACE_ICONS", on="open_space",
                    offered={k: "has_space_" + k for k in KEYS})
            ui.button("help", icon="doc", alone=True)
            ui.button("undo", icon="undo", alone=True)
            ui.button("redo", icon="redo", alone=True)
            ui.button("play", icon="run", kind="primary", shown="!playing")
            ui.button("restart", icon="rotate", kind="primary", shown="playing",
                      marked="restart_owed")
            ui.button("stop", icon="stop", kind="primary", shown="playing")
        with ui.tools("desk_theme", lend="bar", shown="desk && theme"):
            ui.button("undo", icon="undo", alone=True)
            ui.button("redo", icon="redo", alone=True)
        # Editor Junior's: the grown-ups' two, Words and Grow (the full Editor)
        with ui.tools("desk_junior", lend="bar", shown="desk && junior && !theme"):
            ui.button("words", icon="edit", shown="!words_on")
            ui.button("words_off", icon="edit", kind="tonal", shown="words_on")
            ui.button("grow", icon="code")


# -- the desk's workspaces --------------------------------------------------

# The condition each content shows under: the cart offers its Editor tab
# (or the tab it serves), the Game while no window of its own holds it.
_WHEN = {"cards": "has_cards", "code": "has_code", "blocks": "has_blocks",
         "paint": "has_paint", "sheet": "has_paint", "sprites": "has_paint",
         "map": "has_map", "maps": "has_map", "scene": "has_scene", "actor": "has_scene",
         "stamps": "has_scene", "music": "has_music", "sounds": "has_music",
         "song": "has_music", "game": "game"}


def _one(c, also=None, **p):
    """A pane of one content, keyed by it, shown where its content is and
    `also` holds."""
    label, icon, _tab, least = CONTENTS[c]
    when = " && ".join(w for w in (_WHEN.get(c), also) if w) or None
    ui.pane(c, title=label, icon=icon, min=least, shown=when, **p)


def _tabbed(key, tabs, **p):
    """A pane of several contents, its tabs `tabs`' values."""
    vals = TAB_SETS[tabs]
    off = dict((c, _WHEN[c]) for c in vals if c in _WHEN)
    ui.pane(key, tabs=tabs, labels="PANES", offered=off or None,
            min=dict((c, CONTENTS[c][3]) for c in vals), **p)


def settings_space():
    with ui.page("Editor"):
        with ui.panes("row", "root", grown="grown"):
            _one("cards", size="z_cards", start="set_w")
            _one("game", grow=True, head=False)


def blocks_space():
    with ui.page("Editor"):
        with ui.panes("row", "root", grown="grown"):
            # the palette, the blocks, the run and the code they make
            _one("palette", size="z_palette", start=200, also="big")
            _one("blocks", grow=True)
            with ui.panes("col", "bright", size="z_right", start="col_w", shown="big"):
                _tabbed("run", "t_run", size="z_run", start="run_h")
                _one("made", grow=True)
            _tabbed("bside_n", "t_blocks_n", size="z_right", start="col_w", shown="!big")


def code_space():
    with ui.page("Editor"):
        with ui.panes("row", "root", grown="grown"):
            _one("code", grow=True)
            with ui.panes("col", "right", size="z_right", start="col_w", shown="big"):
                _one("game", size="z_run", start="run_h")
                _tabbed("side", "t_side", grow=True)
            _tabbed("side_n", "t_side_n", size="z_right", start="col_w", shown="!big")


def art_space():
    with ui.page("Editor"):
        with ui.panes("row", "root", grown="grown"):
            _one("paint", size="z_paint", start="art_w")
            with ui.panes("col", "right", grow=True, shown="big"):
                _tabbed("mapgame", "t_map", grow=True)
                _one("sheet", size="z_sheet", start=162)
            _tabbed("mapgame_n", "t_map", grow=True, shown="!big")


def world_space():
    with ui.page("Editor"):
        with ui.panes("row", "root", grown="grown"):
            _one("scene", grow=True)
            with ui.panes("col", "right", size="z_right", start="col_w", shown="big"):
                _one("game", size="z_run", start="run_h")
                _tabbed("actors", "t_actors", grow=True)
            _tabbed("actors_n", "t_actors_n", size="z_right", start="col_w", shown="!big")


def sound_space():
    with ui.page("Editor"):
        with ui.panes("row", "root", grown="grown"):
            _one("sounds", size="z_sounds", start=200, also="big")
            with ui.panes("col", "right", grow=True):
                _one("song", size="z_song", start="song_h")
                _one("music", grow=True, head=False)


def theme_space():
    with ui.page("Editor"):
        with ui.panes("row", "root", grown="grown"):
            _one("theme_config", grow=True)


# An upright area's (`editor_panes.tall`): the work over the Run slot, each as wide as the area.

def settings_up():
    with ui.page("Editor"):
        with ui.panes("col", "root", grown="grown"):
            _one("cards", grow=True)
            _one("game", size="z_low", start="low_h", head=False)


def blocks_up():
    with ui.page("Editor"):
        with ui.panes("col", "root", grown="grown"):
            with ui.panes("row", "work", grow=True):
                _one("palette", size="z_palette", start="pal_w")
                _one("blocks", grow=True)
            _tabbed("low", "t_blocks_up", size="z_low", start="low_h")


def code_up():
    with ui.page("Editor"):
        with ui.panes("col", "root", grown="grown"):
            _one("code", grow=True)
            _tabbed("low", "t_side_n", size="z_low", start="low_h")


def art_up():
    with ui.page("Editor"):
        with ui.panes("col", "root", grown="grown"):
            _one("paint", size="z_art", start="art_h")
            _one("sheet", size="z_sheet", start=162, also="sheet_up")
            _tabbed("mapgame", "t_map", grow=True)


def world_up():
    with ui.page("Editor"):
        with ui.panes("col", "root", grown="grown"):
            _one("scene", grow=True)
            with ui.panes("row", "low", size="z_low", start=282):
                _tabbed("actors", "t_actors", grow=True)
                _one("game", size="z_game", start=332)


SIZES = ("z_cards", "z_right", "z_run", "z_palette", "z_paint", "z_sheet", "z_sounds", "z_song",
         "z_low", "z_art", "z_game")
def junior_space():
    with ui.page("Editor"):
        with ui.panes("row", "root", grown="grown"):
            _one("junior", grow=True, head=False)


SPACES = {"settings": settings_space, "blocks": blocks_space, "code": code_space, "art": art_space,
          "world": world_space, "sound": sound_space, THEME: theme_space,
          JUNIOR: junior_space}
# ...and an upright area's, where a workspace has one of its own (Sound stacks at any size).
UP = {"settings": settings_up, "blocks": blocks_up, "code": code_up, "art": art_up, "world": world_up}
# The pages only a desk opens: a board with no desk carries none compiled (tools/uitree_compile.py).
DESK_PAGES = tuple(SPACES.values()) + tuple(UP.values())
