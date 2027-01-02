"""The import direction between the runtime's packages.

runtime/ is one flat module namespace kept in folders (runtime/README.md),
and device/ is the boards' own tier beside it. A folder is a layer here: a
module imports its own folder and the layers below it, never a layer above
and never a sibling in its own layer. Every crossing that stays is named in
CROSSINGS by the module it reaches, with the reason and the modules that may
make it; any other crossing fails, and so does a named one no module makes
any more.

The order, from the bottom:

  host      the host's stand-ins for the boards' C modules (never staged),
            and the simulator's runners, named where they reach up
  carts     the store and the cart formats
  toolkit   the draw toolkit, which reads the picture and sheet formats
  uitree    the UI tree API (`import uitree as ui`) and its replay into
            the toolkit's verbs
  system    the system's own surfaces and services
  run       running a cart
  editors   the Editor and its cores
  shell     the console kernel and its services, which build what is above
  wm, home, apps   what the console builds, siblings
  device    the boards' tier: the desk spine (desktop_spine, wire_input)
            builds the console
  boot      the boot spine and the dev channel

Imports are read with `ast`, wherever they sit (a function's lazy import
counts), as the bare names a board resolves them by.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

LAYERS = (
    ("host",),
    ("carts",),
    ("toolkit",),
    ("uitree",),
    ("system",),
    ("run",),
    ("editors",),
    ("shell",),
    ("wm", "home", "apps"),
    ("device",),
    ("boot",),
)

# module reached: (why it may be reached from below, the modules that may)
CROSSINGS = {
    "ticks": ("the clock shim: it imports only `time`",
              ("backup_job", "backup_out", "cart_index", "cart_unpack", "face_ctypes", "moy_input", "moy_usb")),
    "moy_store_base": ("the host's seeding reads a built-in where the store keeps it (`cart_path`)",
                       ("moy_store_binding",)),
    "moy_index": ("the C index's host binding raises the Python twin's errors and keeps its limits",
                  ("native_parts",)),
    "moybyte": ("a pref holds bytes as a message does: the app binding calls `_pack` and `_unpack`, as "
                "native/moy_app/modmoy_app.c does on a board",
                ("moy_app_binding",)),
    "elf_run": ("the simulator runs a native cart's ELF as a board does",
                ("host_app",)),
    "wm_windowed": ("the simulator builds the desk's window manager",
                    ("host_app",)),
    "device_canvas": ("the one canvas class every tier runs (docs/surface_model_v1.md §4)",
                      ("cover_png", "wallpaper", "host_canvas")),
    "moy_ota": ("the firmware's version and its update state, which About, Settings, the backup, the permission table and a crash-guard proof read",
                ("moy_backup", "app_perms", "settings_model", "crash_guard")),
    "device_wifi": ("the kernel's WLAN handle a netplay session joins over",
                    ("players",)),
    "moycore_glue": ("the Lua and compiled tiers' frame glue, which the host's runners drive as a board does; "
                     "a native game's frame goes to the glass as a compiled cart's does (SlotFrame)",
                     ("host_app", "elf_run")),
    "blocks": ("a blocks cart's code is compiled from its blocks as the store reads it",
               ("moy_carts",)),
    "moyimg": ("the Handbook's build reads its pictures with the picture format's one decoder",
               ("handbook_source",)),
    "face_errors": ("the faces' error mapping is staged with the system, where a board's faces read it",
                    ("moy_app_binding", "moy_app_face")),
    "audio_session": ("Settings' volume row is the console volume",
                      ("settings_model",)),
    "picture_copies": ("a drawing's sizes and paper are the copies' (the desk's artwork service reads them without the model)",
                       ("paint_doc",)),
    "text_modes": ("an intent opens text in the editor mode its kind names",
                   ("intents",)),
    "editor_handle": ("the cart-facing text editor is a leaf over the Files role and the cart's canvas",
                      ("player",)),
    "pkg": ("a restore lets go of what the console keeps for an app as its removal does",
            ("backups_ui",)),
    "app_perms": ("the permission table every tier checks a cart against, and the tier a "
                  "cart runs on, which the Player and the wallpaper route alike",
                  ("elf_run", "player", "player_pace", "achievements", "console_services", "perms_ui",
                   "sched_python", "scheduler", "wallpaper")),
    "layers": ("the Layer base every surface subclasses",
               ("cards_layer", "code_layer", "editor_desk", "junior_small", "paint_layer",
                "settings_layer", "tasks_ui", "uitree_app")),
    "bar_layer": ("the bar a surface lays its verbs on",
                  ("editor_app", "update_ui")),
    "chrome": ("the console's stateless base: the palette and the responsive layout",
               ("theme_editor", "cart_api", "web_console", "setup_ui", "appearance_ui", "code_layer",
                "handbook_source", "game_card")),
    "handbook_book": ("the Handbook's verb pages are the verb table's words: completion shows a "
                      "verb's signatures and first line from them, as the Handbook does",
                      ("code_complete",)),
    "cover_cache": ("a cart's cover as the home decoded it: Set up's last step shows one (`image.cart`), "
                    "and a game's own start stands under its",
                    ("setup_ui", "game_boot")),
    "chrome_ops": ("the kernel's chrome as the shell draws it, over a cart too, and its glyphs",
                   ("player", "player_fit", "cards_layer")),
    "system_api": ("the globals a user app cart gets, which the Player and the scheduler hand it",
                   ("player", "player_face", "scheduler")),
    "idle_ladder": ("Settings' idle rungs step through the ladder's values, and its Screensaver page the savers",
                    ("settings_rows", "saver_ui")),
    "crash_guard": ("three strikes for an app, a service or a wallpaper alike, and the proof each arms with",
                    ("player", "scheduler", "settings_layer", "wallpaper")),
    "wm": ("the console builds its window manager; a game's own start has the letterbox's colour",
           ("console", "game_boot")),
    "launcher_layer": ("the console builds the home",
                       ("console",)),
    "home_carousel": ("the home service builds the home's arrangements",
                      ("console_home",)),
    "home_grid": ("the home service builds the home's arrangements",
                  ("console_home",)),
    "home_icons": ("the home service draws the shelf's icons",
                   ("console_home",)),
    "text_console": ("the console builds the surface a script cart runs on",
                     ("console",)),
    "music_app": ("a media run found, the console has Music's card and status item follow it",
                  ("console",)),
    "device_boot": ("the desk spine runs the boot spine's steps",
                    ("desktop_spine",)),
    "dev_channel": ("the desk spine opens the dev channel",
                    ("desktop_spine",)),
    "touch_pad": ("a hint and a button trigger's face name a game button by the letter "
                  "the touch pad's button wears", ("junior", "junior_pics", "junior_small")),
    "junior_sign": ("a run's start writes the input's own name on a Junior game's button, in the "
                    "pictures the Map and Paint share with it", ("player",)),
    "editor_ui": ("the Handbook's build names the Editor's tabs as the Editor does",
                  ("handbook_source",)),
    "editor_panes": ("the Handbook's build names the desk Editor's workspaces as the Editor does",
                     ("handbook_source",)),
    "block_editor_ui": ("the Handbook's build names the blocks' categories as the Editor does",
                        ("handbook_source",)),
    "blocks_catalog": ("the Handbook's build lists the game buttons the blocks know",
                       ("handbook_source",)),
}


def _modules():
    """Every module's basename and its folder."""
    out = {}
    for path in sorted((ROOT / "runtime").glob("*/*.py")) + sorted((ROOT / "device").glob("*.py")):
        folder = path.parent.name if path.parent.parent.name == "runtime" else "device"
        assert path.stem not in out, "two modules named %s" % path.stem
        out[path.stem] = (folder, path)
    return out


def _imported(tree):
    """(line, name) for every module the tree imports, by its bare name."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                yield node.lineno, parts[1] if parts[0] == "runtime" and len(parts) > 1 else parts[0]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            parts = node.module.split(".")
            if parts == ["runtime"]:
                for alias in node.names:
                    yield node.lineno, alias.name
            elif parts[0] == "runtime":
                yield node.lineno, parts[1]
            else:
                yield node.lineno, parts[0]


def _rank():
    return {folder: i for i, layer in enumerate(LAYERS) for folder in layer}


def _crossings():
    """(importer, imported, where) for every import that leaves its folder for
    a layer that is not below it."""
    mods = _modules()
    rank = _rank()
    out = []
    for name, (folder, path) in mods.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for line, other in _imported(tree):
            if other not in mods or mods[other][0] == folder:
                continue
            if rank[mods[other][0]] >= rank[folder]:
                out.append((name, other, "%s:%d" % (path.relative_to(ROOT), line)))
    return out


def test_every_folder_has_a_layer():
    folders = {folder for folder, _path in _modules().values()}
    assert folders == set(_rank()), sorted(folders ^ set(_rank()))


def test_no_import_crosses_up_a_layer_undeclared():
    bad = sorted("%s imports %s (%s)" % (where, other, name)
                 for name, other, where in _crossings()
                 if name not in CROSSINGS.get(other, ("", ()))[1])
    assert not bad, (
        "an import goes up a layer or across to a sibling (tests/test_layers.py "
        "has the order); import the other way, or name the crossing and its "
        "reason in CROSSINGS:\n  " + "\n  ".join(bad))


def test_every_declared_crossing_is_made():
    made = {(name, other) for name, other, _where in _crossings()}
    stale = sorted("%s -> %s" % (name, other)
                   for other, (_why, names) in CROSSINGS.items()
                   for name in names if (name, other) not in made)
    assert not stale, "declared crossings no module makes: " + ", ".join(stale)


def test_every_crossing_has_a_reason():
    assert all(why.strip() and names for why, names in CROSSINGS.values())
