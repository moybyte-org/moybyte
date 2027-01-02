# Map (grep -n a name to jump there):
#   draw_splash                      paint the boot splash (splash_pal: its palette)
#   Workstation                      the console: canvases, the process stack, the store, every frame
#   Workstation._init_canvases       the system and game canvases
#   Workstation._init_components     the collaborators every surface reaches through ws
#   -- the layer stack               the compositor and router's layer list
#   _build_web                       the browser console switch (web_console.py)
#   _build_signin                    an app's sign-in to a person's home (signin.py)
#   -- top-bar system menu           the bar's menu groups
#   -- open-cart workspace forwards  Project forwards
#   -- cart-run forwards             Player forwards
#   -- run / exit                    open, run_script, open_in_editor (run and exit: console_spine)
#   -- the app bar contract          the bar every app gets
#   -- frame + drawing               frame: one console frame
#   -- two-domain composite          the game viewport and its coordinates
#   -- per-run cart canvas           the run's own game canvas
#   -- redraw-on-change              the redraw gate
#   -- content-layer draw bodies     what frame() routes each layer to
#   build_console                    the console every tier boots, in one order
"""The shared Moybyte v0.4 console UI -- launcher + desktop + cards/code/paint
editors + the trackball/touch Pointer. Backend-agnostic: it draws through an
injected `canvas` (host Canvas or device DeviceCanvas -- identical TIC-80 API +
petme128 font) and persists through an injected cart store + make_api, so the
host sim and the T-Deck render the SAME pixels from this one file.

Canonical home is runtime/; build.sh stages a copy into the firmware modules/
tree so the device freezes it (same pattern as the editor cores). Keep it dependency-
free apart from the shared editor cores below.
"""

# The sprite core the shell's bar icons are made of (editors_sheet.py); the
# Editor's cores load with the Editor.
from editors_sheet import _SheetSprite
# The code highlighter's words, installed into the text view's C highlight as
# the module is imported (code_words.py): every text view colours code.
import code_words as _code_words  # noqa: F401
# (the #111 op-history core is history_router.py's import now, not this file's --
# #209 landing E took the code tab's History and its typing-burst codec with it)
# The glass (native/moy_glass): the frame gate folds a dirty frame into the
# surface table's epoch and reads the kernel's own epoch as a dirty leg
# (docs/surface_model_v1.md §15). The host reaches the same C by ctypes.
try:
    import moy_glass as _glass
except ImportError:  # pragma: no cover - host: the ctypes binding
    from runtime import glass_binding as _glass
import moy_mem as _mem
import gc as _collector
_SINCE = getattr(_collector, "since", None)     # bytes given out since the last collection
#                                                 (tools/patch_gc_meters.py); None: no count
HEAP_STALE = 32 * 1024          # `heap_tidy` collects past this
HEAP_SPENT = 128 * 1024         # `heap_spent` past this
STILL_FRAMES = 3                # `when_still` waits so many drawn frames for a still pass
HEAP_QUIET = 12                 # the idle branch asks once in so many quiet frames

# THE EDITOR SURFACES ARE IMPORTED AT THEIR FIRST USE (docs/history/kernel_cartpath_2026-10.md
# section 5.5): the block, map, scene and music editors' UIs and the sprite/icon
# PAINT surface (paint_layer.py) and the theme mode's Config tab (theme_editor.py)
# are modules a start that never opens the Editor does not load.
# Each is a Workstation property (`block_ui`, `map_ui`, `scene_ui`, `music_ui`,
# `paint_layer`, `theme_config_layer`) that imports its
# module and builds the one
# instance when something first reads it; `built(attr)` answers without
# building. Going home lets the Editor's parts go (`release_editor`), and the
# next visit builds them again. Each module stays the single source of its geometry constants; the
# names tests reach as `console.X` resolve through the module's __getattr__
# below. block_editor_ui.py's docstring says why the UIs take NAMES/_err_text/
# _clamp_scroll as constructor args instead of importing them back from here.
_LAZY_MODULES = {
    "block_editor_ui": ("BlockEditorUI", "BlockLayout", "_BLK_MENU_ROWS", "_NEW_VAR_ITEM",
                        "_NEW_VAR_LABEL", "_NEW_LIST_ITEM", "_NEW_LIST_LABEL",
                        "_NUM_LITERAL_ITEM", "_NUM_LITERAL_LABEL"),
    "map_editor_ui": ("MapEditorUI", "_MV_ZOOMS"),
    "scene_editor_ui": ("SceneEditorUI",),
    "music_editor_ui": ("MusicEditorUI",),
    "paint_layer": ("PaintLayer",),
    "editor_app": ("EditorApp",),
    "update_ui": ("UpdateUI",),
    "web_console": ("WebConsole",),
    "signin": ("SignIn",),
    "pair_home": ("PairHome",),
    "secret_page": ("SecretPage",),
    "cards_layer": ("CardsLayer",),
    "code_layer": ("CodeLayer",),
    "editors_code": ("CodeEditor",),
    "tasks_ui": ("TasksLayer",),
    "settings_layer": ("SettingsLayer",),
    "history_router": ("HistoryRouter",),
}

# EditorApp.tab as an Editor is built: what `menu_view` reads before there is one.
EDITOR_FIRST_TAB = "cards"


def _lazy_module(name):
    return __import__(name)


def __getattr__(name):
    for mod, names in _LAZY_MODULES.items():
        if name in names:
            return getattr(_lazy_module(mod), name)
    raise AttributeError(name)


def _build_block_ui(ws):
    ui = _lazy_module("block_editor_ui").BlockEditorUI(ws, NAMES, _err_text,
                                                       _clamp_scroll)
    ui.relayout(ws.sys_canvas.w, ws.sys_canvas.h, ws.look.effective_font_scale(),
                ws.look.effective_chrome_scale())
    return ui


def _build_editor_app(ws):
    return _lazy_module("editor_app").EditorApp(ws, NAMES)


def _build_history(ws):
    return _lazy_module("history_router").HistoryRouter(ws, ws.store)


def _build_update_ui(ws):
    return _lazy_module("update_ui").UpdateUI(ws, _err_text)


def _build_web(ws):
    return _lazy_module("web_console").WebConsole(ws, NAMES)


def _signin_owed():
    """Whether the kernel holds a sign-in to give back (signin.py's `start`),
    asked with nothing imported for it."""
    try:
        from moy_http import signin_tick
    except ImportError:             # an image without the vault
        return False
    return bool(signin_tick())


def _build_pair_home(ws):
    return _lazy_module("pair_home").PairHome(ws)


def _build_secret_page(ws):
    return _lazy_module("secret_page").SecretPage(ws)


def _build_signin(ws):
    return _lazy_module("signin").SignIn(ws, NAMES)


def _build_map_ui(ws):
    return _lazy_module("map_editor_ui").MapEditorUI(ws, NAMES)


def _build_scene_ui(ws):
    return _lazy_module("scene_editor_ui").SceneEditorUI(ws, NAMES)


def _build_music_ui(ws):
    return _lazy_module("music_editor_ui").MusicEditorUI(ws, NAMES)


def _build_paint_layer(ws):
    return _lazy_module("paint_layer").PaintLayer(ws, NAMES)


def _build_cards_layer(ws):
    return _lazy_module("cards_layer").CardsLayer(ws, NAMES, _err_text)


def _build_junior_layer(ws):
    return _lazy_module("junior_small").Small(ws, NAMES)


def _build_code_layer(ws):
    return _lazy_module("code_layer").CodeLayer(ws, NAMES)


def _shell_app(ws, layer):
    """The shell's own app `layer` (the task manager, Settings), registered
    as no cart's at its first build: the one register_app call the console
    makes (every other app is declared in its manifest)."""
    ws.spine.register_app(layer, cart=False)
    return layer


def _build_tasks_layer(ws):
    return _shell_app(ws, _lazy_module("tasks_ui").TasksLayer(ws))


def _build_settings_layer(ws):
    return _shell_app(ws, _lazy_module("settings_layer").SettingsLayer(ws, _ui_draw.AppHost))


def _build_theme_config_layer(ws):
    return _lazy_module("theme_editor").ConfigLayer(ws, NAMES)


# Each `_first_use` part's slot by its name, so `Workstation.built` reads one
# with no string made: a frame draw reads it.
_SLOTS = {}


def _first_use(attr, build):
    """A Workstation property over `_<attr>`: built by `build(ws)` when first
    read, assignable like the attribute it replaces."""
    slot = _SLOTS[attr] = "_" + attr

    def get(self):
        obj = getattr(self, slot)
        if obj is None:
            obj = build(self)
            setattr(self, slot, obj)
        return obj

    def put(self, obj):
        setattr(self, slot, obj)

    return property(get, put)


# The perf HUD's rendering layer (#43/#44): the bottom-right FPS chip + optional
# frame-time breakdown + its tap target. The perf *query* API
# (perf_sample/perf_breakdown/...) is the Workstation's, in console_perf.py (the
# device diag's measurement contract). Same bare-or-package fallback as above.
import iconsets as _iconsets
import pointers as _pointers
from perf_hud import PerfHud

# The firmware-update (OTA) SCREEN's UI layer (#53): the
# confirm/download/install/done lifecycle + its pump + drawing. The update
# *queries* (update_available/online_update_available) stay below, and the
# channel choice (ota_channel/cycle_channel) is `ws.toggles`'
# (console_settings.py). Built at its first use (`update_ui`).

# The BROWSER CONSOLE switch (#197, #256, web_console.py): the background
# service's switch, the paired url and the connection screen
# (web_console_ui.py) it holds. The first Workstation collaborator (#209).
# Built at its first use (`web`).

# The OS's own names for a Python app (moybyte.py): its events read the rings
# of the input this Workstation is built over.
import moybyte as _moybyte

# The cooperative scheduler (scheduler.py): the services this console starts
# at its first drawn frame.
import scheduler as _scheduler

# The SSH server, served at the first frame where a password is set.
import ssh_service as _ssh
# SSH's and the browser console's status item, read on every frame.
from net_item import NET as _NET
import open_guard


try:
    import moy_log as _L
except ImportError:  # pragma: no cover - an image without the kernel
    _L = None


def _log_info(pid, text):
    if _L is not None:
        _L.write(_L.INFO, pid, text)


# The crontab's lines and the shell's at jobs (cron.py), read at the first frame.
import cron as _cron

# The hardware leases (leases.py): the `pins` verbs' local service, and the
# grants a lease and a device API (devices.py) check; devfs.py's process rows.
import leases as _hwleases
import devfs as _devfs
import devices as _devices

# CoverCache (cover_cache.py): ws.covers -- the shelf's cover + icon caches,
# their budgets, warmers and #186 frees, plus _CoverImage/_CoverJob.
from cover_cache import CoverCache

# CartManager (cart_manager.py): ws.carts -- the scanned roster `carts.all`, the
# store-writing verbs (new/dup/delete), the sync re-scan, the #66 live-set diet
# and the #105 favorites/recents. What a shelf CARD looks like (the pseudo
# tiles, the search filter, the app-claim hiding) stays kernel, below.
from cart_manager import CartManager

# system/settings' owner (#209 landing B, system_store.py): the settings rows
# `ws.system` aliases (written through one persisting setter), and the
# achievements list's store halves -- over a StoreHandle that reads the
# store/root/can_manage/with_sd guard through `ws` per call. What APPLIES the
# settings (load_system's cascade) stays kernel policy, below.
from system_store import (StoreHandle, SystemStore)

from input_policy import InputPolicy

# The ≡ system menu's rows and actions (#52); its drawing is the kernel's chrome
# (shell_cards.py has the class). The sysmenu Popup, about flag, reboot_hook
# and toggle_sysmenu() stay on Workstation (tested ws. surface + device).
from notifications import NOTES as _NOTES
from front import FRONT as _FRONT
# The media service's face once the console has booted its services: each
# frame starts with its check for a run a compiled program's handle started.
_MEDIA = [None]
_MIC_FACE = [None]
from procs import Procs, Run
from shell_cards import SystemMenuUI, PauseMenu, DeleteConfirm
from play_sheet import PlaySheet

# The Easter eggs (#21): the 3 hidden eggs and their trigger state. The
# badges are the achievements process's (`ach`, its link); starting it and the
# unlock's effects (load_achievements/achievement_unlocked) are on `ws.notices`
# (console_notices.py), and the banner's
# DEADLINE the unlock pushes into at event time is created in _init_overlays
# below (#209 landing B). Same bare-or-package fallback.
from achievements import Link as _AchLink, Eggs as _Eggs

# The Layer protocol + the self-contained surface adapters (extracted from this
# file -- see layers.py): the router builds the stack from these. layers.py is a
# dependency-free leaf (every class references only its self.ws back-ref), so there
# is no circular import back into console. Same bare-or-package fallback as above.
from layers import (_LegacyLayer, _PlayerLayer, _BlocksLayer, _UpdateLayer,
                    _MapLayer, _MusicLayer, _SceneLayer, _PerfLayer,
                    _SysMenuLayer, _AboutLayer, _WebConsoleLayer, _SignInLayer, _PairHomeLayer, _SecretLayer,
                    _PauseLayer, _ConfirmLayer, _PlaySheetLayer)

# The unified top bar surface (#46 -- see bar_layer.py). bar_layer.py is the
# SINGLE SOURCE of the bar geometry constants (_STATUS_H, _BAR_*); the ones
# tests reference as console._X are imported back here rather than
# duplicated. NAMES is injected into the one BarLayer a Workstation builds
# (circular-import dodge).
from bar_layer import BarLayer, _BAR_ICON, _STATUS_H
import bar_ui as _bar_ui
from status_items import ITEMS as _ITEMS
import chrome_ops as _ch_ops

from popover import component_for as _component_for

# The code tab's geometry (chrome.py's); the tests reach it as console._X.
from chrome import _CODE_X0, _CODE_Y0, _CODE_LH, _CODE_SYMBOLS

# Self-contained support widgets (see widgets.py): Pmem (cart persistent RAM)
# and the Popup, the one popover, and the Pointer cursor (moy_input.py).
# Leaves; imported back here so console.Pointer / console.Popup / ... resolve
# for Workstation + host_app + tests.
from widgets import (Pmem, Popup, _POPUP_X, _POPUP_Y, _POPUP_W)
from moy_input import Pointer, ball_coast as _ball_coast
from audio_session import console_volume

# The desktop wallpaper backdrop component (#28, extracted -- see wallpaper.py). The
# SHARED backdrop the launcher home + Settings both draw (ws.wallpaper.draw). It owns
# the rendering + the compiled-cart cache; the CHOICE is the theme's, and it and
# the picker/query API are ws.look's (appearance.py drives the component).
from wallpaper import Wallpaper

# The narrowed shell interface a SYSTEM APP is handed (ui_refactor_2026-08
# Phase 6). An app no longer holds `ws`; it holds an AppContext carrying only
# the roles its NEEDS tuple declares -- see runtime/shell/app_context.py.
from app_context import AppContext
import shell_servers as _shell_servers
import moy_app as _moy_app

# Crash isolation for content the shell runs on the kid's behalf (#160,
# ui_refactor_2026-08 Phase 8): three failed runs and an app cart, or the
# wallpaper, stops being run -- see runtime/shell/crash_guard.py for why an
# in-process except cannot do this job.
from crash_guard import Autorun, CrashGuard, WALLPAPER_KEY
from front_page import FrontPage
import app_perms as _app_perms
import cart_listing as _cl
import cart_uses as _uses
import moy_carts as _carts

# Appearance (appearance.py): `ws.look`, the LOOK collaborator (#209 landing D)
# -- theme + variant, the system font scale, the theme's wallpaper, `custom`
# (the theme a change makes) and the top-bar icon sheet. It also installs the theme's shape (`ui.use_shape`): the
# choice is a persisted setting and the installed shape is process-wide state
# inside `ui`. Every surface just draws through `ui`.
from appearance import Appearance
import layout_base as _layout_base
import shell_layout as _shell_layout

# USER APPS (#181, ui_refactor_2026-08 Phase 7): the permission-keyed filter
# over AppContext that a `type: "app"` CART is handed. The shell needs only its
# identity helper here; the Player is what builds the namespace.
import system_api


# The home's layers (docs/theme_and_shell_2026-11.md §8.10, see
# launcher_layer.py): LauncherHomeLayer (the "launcher" content Layer -- the
# tab row, the cards and their input) and HomeWindowLayer, the same home in a
# desk window. The card models and the home's verbs are console_home's.
from launcher_layer import LauncherHomeLayer, HomeWindowLayer
# The layers that draw a menu holding the keys (`Workstation._modal_layer`):
# the system menu's own, and a desk popover frame's that paints it alone.
_PAUSE_LAYERS = ("pause", "popover_over")
_CONFIRM_LAYERS = ("confirm",)
_PLAY_SHEET_LAYERS = ("play_sheet",)
_SYSMENU_LAYERS = ("sysmenu", "popover_over")
_ABOUT_LAYERS = ("about",)
# What a text field says where the input in use cannot type (`can_type`).
NO_KEYBOARD_TEXT = "Pair a keyboard to type"

import ui_draw as _ui_draw

# The loading pill's icon by the kind of cart being opened (GAPS 51).
_LOADING_ICON = {"game": "game", "app": "app", "tool": "app", "wallpaper": "wallpaper",
                 "theme": "palette"}


# Project (project.py): the open cart's DATA + commit_* verbs; its six data
# fields are forwarding properties here so the surface files + tests keep the
# ws.<X> spelling.
from project import Project

# Player (player.py): the run-loop black box; its cart-run fields
# (cart_error/crash_line/ns/...) are forwarding properties here for the same
# reason. A game is left through the pause menu (the console's key, `start`),
# a tool through the bar X; the #71 BACKSPACE pause is retired, do not
# reintroduce it.
from player import (Player, BAR_TYPES, SCRIPT_TYPE, _SIG_FPS)

SCRIPT_ID = "script:%s/%s"       # a script's app id: its file kind and name (`run_script`)

# The TEXT CONSOLE (text_console.py): the surface a `type: "script"` cart runs
# on -- scrollback + prompt, drawn by the shell as the run's `_draw` so a
# script cannot paint over the line it is reading from.
from text_console import TextConsole

# EditorApp (editor_app.py): the tab ladder + PLAY, built at its first use
# (`editor_app`, `_build_editor_app` below). ws.menu_view is a forwarding
# projection of EditorApp.tab; ws.text.set_menu_view/_open_*/leave_menu stay
# one-line forwards (tested surface).

# FullscreenStackWM (wm.py): viewport composite (#39), the back-stack `screen`
# projects onto, and the MEMOIZED visible/draw stack (rebuilt only on push/pop
# or overlay-gate change -- a static top-of-stack allocates no per-frame list).
# ws._composite_game/game_xy/_viewport stay one-line forwards (tested surface).
from wm import FullscreenStackWM, bezel as _wm_bezel

# The unified multiplayer input router (#65): PlayerRouter maps input SOURCES to
# player SLOTS behind btn(name, player)/players(). Slot 0 is the local console
# (untouched); extra slots stay empty until a transport (USB pad / phone / ESP-NOW
# peer) registers one. Attached to the InputState in build_console, so every tier
# shares it. Same bare-or-package fallback as the extracted modules above.
from players import PlayerRouter



# The console's stateless base layer -- the MOY64 palette (NAMES), the
# responsive Layout/CodeLayout geometry (#39), the themeable top-bar IconSheet slot map + art
# (_ICON), and the small pure helpers
# (_clamp_scroll/_cursor_delta/_ticks_*/_err_text) -- lives in chrome.py.
# Imported back so every bare reference below and every `console.X` a test
# still makes resolves (`_in` is one of those: nothing here calls it). chrome.py is a leaf (it imports only editors/widgets +
# surface geometry constants, none of which import back), so there is no cycle.
# Same bare-or-package fallback as the surfaces above.
from chrome import (_ticks_ms, _ticks_us, _ticks_diff, _err_text, NAMES, THEME_VARIANTS,
                    _CURSOR_BASE, _CURSOR_ACCEL, Layout, CodeLayout,
                    _ICON, SLOP_MM, chrome_scale_floor, finger_px,
                    chrome_scale_choices, _cursor_delta,
                    _clamp_scroll, _in, _SPLASH_MS)


# The Workstation's services -- each an object over the console with its own
# verbs, held as an attribute and built first in `__init__`: the input
# routers, pointer and trackball (`router`, console_input), the home's verbs
# and cards (`home`, console_home), typing and the Editor's tab landings
# (`text`, console_text), a run's own canvas bound and released (`binding`,
# console_canvas), the perf meters and query API (`perf`, console_perf), the
# Settings toggles and OTA channel (`toggles`, console_settings), the Editor's
# save and PLAY verbs (`saves`, console_saves), the notices and achievements
# wiring (`notices`, console_notices), the intents' hooks (`intents`,
# console_intents) and the run/exit spine (`spine`, console_spine), beside
# the input policy (`input_policy`). The state they touch is created on the
# class below; the frame loop reaches each service directly.
from console_input import InputRouter
from console_home import Everyone, Home, place_of
from console_text import Text
from console_osk import Osk
from hidden_bar import HiddenBar
from touch_pad import TouchPad
import game_boot as _game_boot
from two_fingers import TwoFingers
from screens import Screens
from console_canvas import CanvasBinding
from console_frame import FrameState
from console_perf import PerfMeters, _ema
from console_settings import SettingsToggles
from console_saves import Saves
from console_notices import Notices, LOADING as _LOADING
from console_intents import Intents
from console_spine import Spine
from moy_spine import AppRegistry, Returns
from moy_lease import Wifi, wifi_reset


def _kernel_tables():
    """(apps, back, returns) as views of the kernel's own tables where the
    console runs on a kernel (a board: `moy_kernel` is in the image), so a VM
    stop leaves its routes, like the radio's holders in the lease table, for
    the next VM (docs/history/kernel_cartpath_2026-10.md section 5.4); None
    elsewhere, where each console owns its own. A return start keeps them and
    the radio's holders as they were; every other start puts them back as they
    are made."""
    try:
        import moy_kernel
        import moy_spine
    except ImportError:
        return None
    kernel = getattr(moy_spine, "kernel", None)
    if kernel is None:
        return None
    start = getattr(moy_kernel, "start", None)
    returning = start is not None and start() == "return"
    tables = kernel(not returning)
    if not returning:
        wifi_reset()
    else:
        # The route the stop recorded: a run that stopped the VM was HOME's
        # (moy_play_launch refuses any other), so its exit is the launcher.
        tables[1].goto("launcher")
        tables[2].spend()
    return tables


def _app_abi(prefs):
    """The app ABI's state (native/moy_app): the kernel's where the console
    runs on a kernel (a board), so a VM stop leaves its grants and clipboard
    for the next VM, its prefs the kernel's apps' prefs; elsewhere this
    console's own, its prefs written into `prefs` (a moy_spine.Prefs). Every start ends the run
    grants, the stopped VM's runs' and Python services', but for a return
    start's services on tasks of their own, which ran on through the stop
    and keep theirs (scheduler.kept_pids, taken back at the first frame); a
    return start keeps the rest of the kernel's as it was, the clipboard
    among it."""
    try:
        import moy_kernel
    except ImportError:
        return _moy_app.App(prefs)
    start = getattr(moy_kernel, "start", None)
    returning = start is not None and start() == "return"
    app = _moy_app.kernel(not returning)
    if returning:
        # A compiled app's run that stopped the VM held its grant across the
        # stop (Player._stop_grant); that run is over now, and so is every
        # process the stopped VM ran but the services it kept running.
        app.stop_end(_scheduler.kept_pids())
    return app


def _mix565(a, b, k):
    """moy_scr_mix: a + (b - a) * k / 256 per channel of two RGB565 words."""
    out = 0
    for sh, m in ((11, 31), (5, 63), (0, 31)):
        x, y = (a >> sh) & m, (b >> sh) & m
        out |= (x + (((y - x) * k + 128) >> 8)) << sh
    return out


def _lum565(c):
    """An RGB565 word's relative luminance (WCAG's)."""
    out = 0.0
    for sh, m, wt in ((11, 31, 0.2126), (5, 63, 0.7152), (0, 31, 0.0722)):
        v = ((c >> sh) & m) / m
        out += wt * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
    return out


def splash_pal(th):
    """The boot splash's palette for theme roles `th` (a theme_colors dict),
    as moy_scr.h's six RGB565 words in bytes: the ground, the ink, the dim
    ink, the value, and ui.progress's track -- the border mixed a quarter
    toward the dim ink, or where the value would not keep 3:1 on it the
    ground edged in the dim ink (Contrast's)."""
    from array import array
    from chrome import rgb565_of
    bg, ink, dim = (rgb565_of(th[k]) for k in ("panel", "ink", "ink_dim"))
    value = rgb565_of(th.get("value", th["accent"]))
    rest = _mix565(rgb565_of(th["border"]), dim, 64)
    lo, hi = sorted((_lum565(value), _lum565(rest)))
    if (lo + 0.05) * 3 <= hi + 0.05:
        track = edge = rest
    else:
        track, edge = bg, dim
    return bytes(array("H", (bg, ink, dim, value, track, edge)))


def _kernel_splash():
    """The palette the kernel's first light drew with (moy_kernel.splash),
    or None off a console board."""
    try:
        import moy_kernel
    except ImportError:
        return None
    get = getattr(moy_kernel, "splash", None)
    return get() if get is not None else None


def keep_splash(th, page=None):
    """Keep theme roles `th`'s splash palette for the next start's first
    light, so it lights the glass on the stored theme's ground: the kernel's
    on a board (once, in NVS), else the browser page's (`page`, a PageLink:
    its first paint plays the boot animation on it); whether it wrote."""
    try:
        import moy_kernel
        keep = getattr(moy_kernel, "splash", None)
    except ImportError:
        keep = None
    if keep is None:
        if page is None:
            return False
        page.splash(splash_pal(th))
        return True
    try:
        return bool(keep(splash_pal(th)))
    except Exception:  # noqa: BLE001 -- a lost palette costs one boot's ground
        return False


def draw_splash(cv, frac=None, status=None, pal=None):
    """Paint the boot splash (docs/history/look_2026-10.md step 33): Moy at a whole
    scale over the `moybyte` wordmark on the theme's ground, and with
    `frac` (0..1) a track under it, with `status` a line in the dim ink.
    Drawn on the SYSTEM canvas so it fills the real panel.

    The picture is moy_scr's splash (native/moy_gfx/moy_scr.c), the C the
    kernel lights the glass with before any VM, so the two are one picture
    or the machine appears to start twice. `pal` (splash_pal's bytes)
    defaults to the one the kernel drew with -- the stored theme's, kept in
    NVS -- and to Moy Day's off a board. A free function over a canvas: the
    P4 spends most of a full-erase boot seeding carts, long before a
    Workstation exists.
    """
    if pal is None:
        pal = _kernel_splash()
    if pal is None:
        from chrome import theme_colors
        pal = splash_pal(theme_colors("moy", "light"))
    permille = -1 if frac is None else int(1000 * min(max(frac, 0.0), 1.0))
    cv.splash(pal, permille, status or "")


class Workstation:
    # The Editor, its surfaces (_LAZY_MODULES above), the update screen and
    # wasm mode's switch, built at their first use: `built(attr)` answers
    # without building one.
    editor_app = _first_use("editor_app", _build_editor_app)
    update_ui = _first_use("update_ui", _build_update_ui)
    web = _first_use("web", _build_web)
    signin = _first_use("signin", _build_signin)
    pair_home = _first_use("pair_home", _build_pair_home)
    secret_page = _first_use("secret_page", _build_secret_page)
    block_ui = _first_use("block_ui", _build_block_ui)
    map_ui = _first_use("map_ui", _build_map_ui)
    scene_ui = _first_use("scene_ui", _build_scene_ui)
    music_ui = _first_use("music_ui", _build_music_ui)
    paint_layer = _first_use("paint_layer", _build_paint_layer)
    # The Editor's Config tab ("Make it mine", cards_layer.py; its cart state
    # stays on ws.run.project.config / ws.saves.apply), the Code tab
    # (code_layer.py; the shared ws.editor handle, save_code/run_code and the
    # code error stay on ws) and the task manager (tasks_ui.py, registered as
    # an app when it is built).
    cards_layer = _first_use("cards_layer", _build_cards_layer)
    junior_layer = _first_use("junior_layer", _build_junior_layer)     # Editor Junior on a handheld
    code_layer = _first_use("code_layer", _build_code_layer)
    tasks_layer = _first_use("tasks_layer", _build_tasks_layer)
    _cards_layer = _code_layer = _tasks_layer = _junior_layer = None
    TASKS = "tasks"                 # the task manager's kind (tasks_ui.TasksLayer.id)
    # The Settings app (#28/#39/#53, settings_layer.py): the aggregator screen,
    # owning NO config -- it reads ws state and dispatches every mutation to
    # the ws setters. Built and registered as an app when Settings first
    # opens; what the desk reads of it without opening it (the toggles'
    # registry, the levels, About's words) is settings_model.py.
    settings_layer = _first_use("settings_layer", _build_settings_layer)
    _settings_layer = None
    SETTINGS = "settings"           # its kind (settings_layer.SettingsLayer.id)
    theme_config_layer = _first_use("theme_config_layer", _build_theme_config_layer)
    # The #111 undo ROUTER (history_router.py): the bar UNDO/REDO pair over
    # both undo mechanisms (each Editor tab's in-RAM op stack, then the
    # tab-scoped durable journal walk), the code tab's typing burst, and the
    # idle-typing autosave `frame()` ticks once it is built. It reaches the
    # project, the editor and the store (`ws.store`, the StoreHandle) through
    # `ws` per call. `history.edit_ms` is the ONE piece the kernel writes:
    # handle_input stores an Editor tab's keystroke tick straight onto it.
    history = _first_use("history", _build_history)
    _history = None
    # The board's inputs as the hints know them (`use_inputs`): None until a
    # board declares them, and then the source names' kinds.
    input_kinds = None
    # The windowed tier's class where the board has one (its boot names it
    # before `place_tier`), else None: every tier stands full-screen.
    windowed_wm = None
    # The battery's gauge (device/battery.py): None until a board that reads
    # one sets it.
    battery = None
    _news = None
    _cart_keys = False              # what the input table was told last
    pf_home = None                 # the home frame's split, under perf_capture (home_band)
    # A panel light Brightness sets: False where there is none to set (the
    # browser page), and the Brightness rows are not offered.
    panel_light = True
    no_keyboard_text = NO_KEYBOARD_TEXT

    def __init__(self, comp, canvas, input, carts=None, sys_canvas=None,
                 font_scale=1, panel_diagonal_in=None):
        # Built in five ordered stages (each a method so the constructor reads
        # as a table of contents). The ORDER is load-bearing: the WM must exist
        # before anything reads/writes `screen`, Project/Player/EditorApp before
        # anything sets their forwarded fields, and the layer stack last.
        self.shell_grants = set()      # the system apps' grants (app_context)
        self.frame_state = FrameState()
        self.router = InputRouter(self)
        self.home = Home(self)
        self.text = Text(self)
        self.binding = CanvasBinding(self)
        self.perf = PerfMeters(self)
        self.toggles = SettingsToggles(self)
        self.pause_hint = False         # the pause key is still to be named (`Notices.tell_pause`)
        self.who = Everyone             # who it is for (`toggles.set_kids_desk`)
        self.saves = Saves(self)
        self.notices = Notices(self)
        self.osk = Osk(self)
        self.hidden_bar = HiddenBar(self)
        self.front_bar = True           # Settings: the bar hidden over a front page
        self.tpad = TouchPad(self)
        self.fingers = TwoFingers(self)
        self.screens = Screens(self)
        self.intents = Intents(self)
        self.spine = Spine(self)
        self._init_canvases(comp, canvas, sys_canvas, font_scale,
                            panel_diagonal_in)
        self._init_components(input, carts)
        self._init_state()
        self.perf._init_perf()
        self._init_overlays()
        # The compositor/router layer stack (docs/history/shell_layers_refactor_v1.md). Built
        # once here; the WM's visible_stack()/draw_stack() z-order + gate them per frame.
        self._build_layers()

    def _init_canvases(self, comp, canvas, sys_canvas, font_scale,
                       panel_diagonal_in=None):
        """The two-domain canvas seam (#39), the WM, the theme and the responsive layouts."""
        self.comp = comp
        # The board's glass, in inches, or None when it did not say (#203). The
        # ONE fact behind the tap-target floor, and the reason the floor is an
        # opt-in: millimetres are the only unit that can answer "is this icon big
        # enough to hit", and only a board knows its own. Resolved to an integer
        # here, from the PANEL's size -- never from a window's, which is what
        # `chrome_floor` being a constructor-time field buys on the windowed tier.
        self.panel_diagonal_in = panel_diagonal_in
        _panel = sys_canvas if sys_canvas is not None else canvas
        # The metric class the glass lays out on (layout_base.class_of): a
        # declared glass of a desk's size that holds the desk at its font
        # scale is a desk, every other a handheld. One per process, as the
        # bars are: the boot's stored font scale settles it
        # (`place_metric_class`) before the tier is installed over it.
        self.panel_wh = (_panel.w, _panel.h)
        # The pointer's compositor plane (native/moy_glass/moy_cursor.h): a
        # compositor that stamps the pointer into the buffer it shows, over a
        # desk the glass's canvas covers, carries it for the console, which
        # then draws no cursor and repaints nothing for a hover.
        _size = getattr(comp, "size", None) if hasattr(comp, "cursor_on") else None
        self._plane = comp if _size is not None and tuple(_size()) == self.panel_wh else None
        self._plane_ptr = None        # the Pointer the plane follows, or None: off
        self._plane_at = [None] * 5   # (x, y, frames drawn, look, scale) the shape was read at
        self._plane_look = None       # (family, shape, px, fill) of the sprite it shows
        self._plane_sprites = {}      # ...each one's two renders, made once
        self.metric_class = _layout_base.class_of(panel_diagonal_in, _panel.w, _panel.h,
                                                  max(1, int(font_scale)))
        _layout_base.place_class(self.metric_class)
        _layout_base.place_desk_glass(
            _layout_base.class_of(panel_diagonal_in, _panel.w, _panel.h) == _layout_base.DESK)
        # The hints draw the desk keyboard's keys until the board declares its
        # inputs (`use_inputs`). One per process, as the metric class is.
        _ui_draw.input_kind("keys")
        # The glass's own canvas, and the half-size surface a `render.scale: 2`
        # desk theme draws on instead (`set_render_scale`); None at 1.
        self.glass = sys_canvas
        self.glass_moving = False       # a resize in progress (`resize_glass`)
        self._desk_held = False         # console mode a glass with no desk room holds
        self.render_scale = 1
        self._half = None
        self.chrome_floor = chrome_scale_floor(_panel.w, _panel.h,
                                               panel_diagonal_in)
        # What Settings' CHROME SIZE may pick on this panel, resolved with the
        # floor and for the same reason: from the panel, never a window.
        self.chrome_scales = chrome_scale_choices(
            _panel.w // _layout_base.CLASSES[self.metric_class]["unit"], self.chrome_floor)
        # Two rendering domains (#39). The GAME canvas is the fixed 320x240 indexed
        # surface the cart + cart API draw on -- carts are UNCHANGED. The SYSTEM
        # canvas is the panel/window surface the desktop/launcher/settings + status
        # strip render on, responsive to its size + the system font scale; a
        # running cart (and, for step 1, the editors) draw on the game canvas and are
        # composited as a fixed-aspect, integer-scaled, centered viewport into it.
        # When sys_canvas is None (or the same size, the T-Deck default) the system
        # canvas IS the game canvas -- one object, so everything is pixel-identical
        # to today (graceful degradation), and the composite step is a no-op.
        # The game canvas is the run's (`self.run.canvas`, procs.Run): the run
        # the shell serves holds everything the shell keeps of it.
        self.run = Run(canvas)
        # A distinct SYSTEM canvas, or None for the degradation case where the system
        # canvas IS the game canvas. Kept as a separate field (not a hard reference to
        # `canvas`) so the property tracks `self.run.canvas` even if a backend swap
        # reassigns it later (the web console does `ws.run.canvas = CommandCanvas(...)`).
        self.bound_sys_canvas = sys_canvas if (sys_canvas is not None
                                          and sys_canvas is not canvas) else None
        # Per-run cart canvas (SPEC.md 1/3.1): a cart declaring a smaller raster
        # plays on its own small canvas, bound by bind_run_canvas for the run and
        # restored at run death (Player.release_world). make_game_canvas is the
        # backend attach point (like make_api): a factory (w, h) -> canvas, or
        # None on a tier that can't build one yet -- Player then refuses cleanly.
        self.make_game_canvas = None
        # The LOOK (#209 landing D, appearance.py): theme + variant, the widget
        # skin, the requested system font scale, the theme's wallpaper and the
        # top-bar icon sheet. Built FIRST of the collaborators because the two
        # lines under it already need it -- the system canvas takes the font
        # scale and the responsive Layout takes the EFFECTIVE one.
        # `ws.theme_colors` is the one piece of that cluster's state that stays
        # HERE: ~70 surface sites read the token dict per draw (doc 3e's "token
        # reads stay flat"), and `look.set_theme` is its only author -- the
        # constructor on the next line writes it for the first time.
        self.look = Appearance(self, font_scale)
        if self.bound_sys_canvas is not None:
            self.bound_sys_canvas.set_font_scale(self.look.font_scale)
        # The window manager (Stage 6, wm.py): owns the game<->system viewport composite
        # (#39) + -- from Stage 6b/6c -- the process back-stack `screen` projects onto and
        # the memoized layer stack. Built here (before anything reads/writes screen or
        # composites) with a `ws` back-ref to the console's canvases + layer instances.
        self.kernel_tables = _kernel_tables()
        # The launcher's RUN in progress (open()): the run's route is HOME,
        # which the Player hands the kernel's stop verdict.
        self.home_launch = False
        self.launch_caller = None       # the app whose file a launch opens, while it loads
        self.wm = FullscreenStackWM(self)
        # windowed_chrome is a PROPERTY (mode-aware): it is True only in the
        # windowed WM's DESKTOP mode -- see the property below the screen
        # projection.
        # The bars start as the default theme's on this tier until the
        # theme's layout resolves (Appearance.apply_layout): they are one per
        # process, as the glass is.
        _layout_base.place_bars(self.look.boot_bars())
        self.layout = Layout(self.sys_canvas.w, self.sys_canvas.h,
                             self.look.effective_font_scale(),
                             self.look.effective_chrome_scale())
        # Responsive editor geometry (#39 step 2): the code + block editors now draw
        # on the SYSTEM canvas at native size, so their layout (visible cols/rows,
        # button rects, palette/menu) derives from (w, h, font_scale), as Layout's
        # does for the desktop. Rebuilt by relayout on a size/font change.
        self.code_layout = CodeLayout(self.sys_canvas.w, self.sys_canvas.h,
                                      self.look.effective_font_scale(),
                                      self.look.effective_chrome_scale(),
                                      symbols=_ui_draw.input_kind() == "touch")
        # The block editor's UI (issue #29 Part 2, extracted from this class -- see
        # block_editor_ui.py): one instance, built at its first use (`block_ui`)
        # and delegated to from handle_input/handle_pointer/frame's menu_view ==
        # "blocks" branches plus set_menu_view/relayout/leave_menu/go_home/open.
        self._block_ui = None

    def _init_components(self, input, carts):
        """Injected-service attach points + the shell processes (Project/Player/
        EditorApp) + the extracted editor/HUD UIs."""
        self.input = input
        if input is not None:
            _moybyte.bind(input)
        # The (store, root, can_manage, with_sd) guard 4-tuple as ONE object
        # (#209 landing B, system_store.py). FIRST, because everything that
        # touches storage takes it: both store-owning collaborators below AND
        # the storage roles' servers. It captures nothing; every field is read
        # through `self` at the moment of use, because none of them is wired yet.
        self.store = StoreHandle(self)
        # system/settings (#209 landing B): the store owns the rows and the hook
        # that writes them; `self.system` is a plain ALIAS of the rows and
        # neither name is ever rebound -- prefs.load() replaces them in place,
        # which keeps the launcher's per-paint favorites read, the prefs role
        # and the guards honest. Reads are `system.get`, writes are
        # `system.set`, and a write persists itself.
        self.prefs = SystemStore(self, self.store)
        self.system = self.prefs.rows
        # The apps' prefs, a store a namespace, each kept in its app's own
        # folder (system_store.SystemStore.apps): what the prefs role reads
        # and writes, loaded beside the settings.
        self.app_prefs = self.prefs.apps
        # The app ABI's state (native/moy_app): the grants every AppContext
        # holds, the damage flags the frame gate folds, the clipboard, and
        # prefs written into the apps' prefs above. The kernel's on a board, so
        # a VM stop leaves it; this console's own elsewhere.
        self.app_abi = _app_abi(self.app_prefs)
        self._damage_take = self.app_abi.damage_take
        self._files_end_all = self.app_abi.files_end_all
        self._damage_drop = self.app_abi.damage_drop
        # The servers of the roles' shell rows (runtime/shell/shell_servers.py), and
        # the live token table the look writes at every switch. The surface
        # rows' pointer is bound by `set_pointer`; until then they answer none.
        _shell_servers.serve_all(self)
        self.look.publish()
        # The system clipboard (#132): the one buffer every editor writes
        # through (the code tab, a cart's editor handle), so copy in one app
        # pastes in another; the code tab's lane over a grant of its own.
        # Console-side end-to-end: the console reads no host's clipboard. A
        # browser page meets it at its edge (firmware/web_runner/web_boot.py's
        # `_paste` and `_clip_out`): the page's paste lands here, and a copy
        # here goes on the browser's clipboard.
        self.clipboard = _moy_app.Clipboard(
            self.app_abi, self.app_abi.grant("editor", ("clipboard",)))
        # The console's Paste into an app's focused field reads it here, so
        # the app holds no clipboard grant (ui_draw.PASTE).
        _ui_draw.PASTE[0] = self._paste_text
        self.make_api = None       # injected: make_api(canvas, input, cfg, sheet, audio, tilemap, pmem)->ns
        # Paint's document model (runtime/apps/artwork.py's ArtworkService), which
        # Paint builds over its own grant: the backdrop's My Art, the image
        # door and the Paint cart's identity reach it here. None until the
        # apps register, and in a build that carries no Paint.
        self.artwork = None
        self.audio_out = None       # injected where no feeder task plays the mix: a PcmPump
        # WiFi (#38): a SYSTEM service shared across carts, not per-cart.
        # run_desktop/build_workstation injects the backend here; it's exposed
        # to a cart's namespace ONLY when the cart's manifest permissions
        # include "network" (capability-gated -- see _start). THE RADIO IS A
        # LEASE (console_spine's wifi_hold/wifi_release): the tags holding it,
        # and the last one out powers it down.
        self.wifi = None            # injected wifi backend (host FakeWifi / device WLAN)
        self.cc_at = "control"      # the status icon the control center opened from (`toggle_popover`)
        self.leases = Wifi()        # the radio's lease row (moy_lease.h, THE RADIO)
        if self.kernel_tables is None:
            wifi_reset()            # a console with no kernel starts with no holders
        # True where the console reaches others nearby: what the "multiplayer"
        # permission needs (app_perms.services).
        self.net = None
        # PHYSICAL PINS (#9): the transport-neutral gpio seam, a
        # capability service -- exposed to a cart's namespace
        # ONLY when its manifest permissions include "pins" (see player.start).
        #
        # Transport-neutral is the point, because there will be two backends. The
        # browser tier injects a `gpio_link.GpioLink`, which QUEUES writes and
        # answers reads from the last batch because a frame may not wait on a
        # network round trip; a board whose [hardware] has a gpio lease row
        # gets the lease table's direct driver (leases.LocalPins). The cart verbs
        # are the same two names either way.
        # The CONTRACT is written at the remote backend's level (a write is
        # queued, a read may be one round trip stale), so a native backend is a
        # strict improvement and no cart has to know which it got.
        self.gpio = _hwleases.local_pins()
        # #65 Phase 2: the live two-console LOCKSTEP session (players.LockstepSession,
        # a view of the kernel's moy_match), set by the link once two consoles have
        # agreed on a cart and a seed, and torn down with the run. None = solo, and
        # every cart behaves as it always has.
        self.netplay = None
        # The RADIO that forms those sessions (players.EspNowLink over the kernel's
        # link), injected by run_desktop on the boards that have one. None on the
        # host and the browser -- and absence is the whole interface: nothing here
        # probes for a radio, it is simply never armed. The kernel's loop polls the
        # link in C; the console's frame takes what it left for the console.
        self.link = None
        # The board's front (device/desktop_spine.py): hands the kernel's Player
        # the compositor a VM-free game's run is the loop's foreground on. None
        # on the host and the browser, which keep the console's frame.
        self.front_bind = None
        # Whether a frame of the run's own size, larger than that compositor's
        # copy, gave the run back (desktop_spine._front_binder); None where no
        # front scales such a frame.
        self.front_wider = None
        # The pads that come and go on a board (device/wire_input.PadWatch),
        # read once a frame; None on the host and the browser, whose pads
        # join through the page's events.
        self.pad_watch = None
        self.carts_store = None     # injected: cart store module (moy_carts API)
        # The cart-runtime seam (#67, native/moy_wasm/README.md): a
        # manifest's "runtime" name -> factory(ns, src) returning a running cart
        # handle (.init/.update/.draw callables + .close()). build_workstation
        # maps "lua" and "wasm" to moycore_glue's runs (over runtime/host/moycore.py
        # and runtime/host/moy_wasm.py), as a device does. A runtime this build lacks is an
        # ABSENT KEY, and a cart naming it opens the error panel.
        self.runtimes = {}
        # OTA firmware updater (#53): injected by the device (moy_ota.OtaUpdater); None
        # on the host. When present AND the build is OTA-capable, Settings grows an
        # "UPDATE FW" row that flashes a new image from /sd/update to the inactive slot.
        self._updater = None
        self.c6_updater = None   # P4 only: the radio co-processor's updater (#7/#58)
        # The browser console add-on (runtime/carts/web_addon.AddonStep): the
        # one an update's new image names, and the confirm's tidy; a board's.
        self.addon = None
        # USB mass storage (runtime/system/usb_drive.py): a board whose card a
        # computer can take over USB; None where the image has no driver.
        self.usb_drive = None
        # Settings' USB gamepad (runtime/system/usb_gamepad.py): a board whose
        # USB host's port is its dev channel; None everywhere else.
        self.usb_gamepad = None
        # The network Get Carts fetches carts through (#124, runtime/carts/cart_index.py):
        # `online()` and `open(url)`, injected by a board (device/cart_net.CartNet),
        # by the live simulator (host_app.HostCartNet) and by a browser page
        # that keeps its own carts (firmware/web_runner/carts_link.py). None
        # elsewhere -- the app then says this console has no way to fetch.
        self.cart_net = None
        # The rest of the browser's half of Get Carts, None everywhere else:
        # `cart_keep`, the keeper that makes an install durable in OPFS;
        # `cart_pick(name, size, host)`, the page's file picker for an external
        # file the page cannot fetch; `cart_home`, "board" or "headless" on a
        # page a console serves, whose carts that console gets itself.
        self.cart_keep = None
        self.cart_pick = None
        self.cart_home = None
        # `page`, the browser page around the console
        # (firmware/web_runner/page_link.PageLink): what its rows ask the
        # browser for (full screen, a file, a download) and the page's word
        # back. None everywhere else.
        self.page = None
        # `cart_board`, on a page a console that answers /official serves:
        # that console asked to install or remove carts in its own store
        # (firmware/web_runner/carts_link.BoardCarts), None everywhere else.
        self.cart_board = None
        # `console_offline`, on such a page and on a console whose browser
        # console is online: the Works offline row, whether that console keeps
        # its own copy of the browser console (firmware/web_runner/
        # offline_link.ConsoleOffline; device/console_webhost.OwnCopy). None
        # everywhere else.
        self.console_offline = None
        # `backup_link`, on a page a console that answers /backup serves: its
        # Settings' Backups page, which keeps that console's backup on the
        # browser's computer (firmware/web_runner/backup_link.BackupLink).
        self.backup_link = None
        # The index this console's own release publishes beside its firmware
        # (the browser console add-on's, runtime/carts/web_addon.py), set by a
        # board (device/wire_links.py); Get Carts and `pkg` read it last.
        self.cart_own = None
        # Serve the web console FROM this console (moycore plan 3.4 pull half):
        # injected by the device (moy_webhost.WebHost); None on the host and on a
        # build without it, which is what makes the Settings row appear only where
        # it can work. Contract, deliberately four members so the shell needs to
        # know nothing about sockets: `.serving` (bool), `.start()`, `.stop()`,
        # `.url()`.
        #
        # NOT the old web view. That one streamed PIXELS and was sunset (plan
        # 3.2); this hands the browser the wasm console once and then only cart
        # data crosses. The name differs for the same reason the sunset test
        # pins the old one's absence -- they are opposite designs, and a reader
        # who conflates them will re-derive the wrong bug list.
        self.webhost = None
        self._updater_ok = None     # cached updater.available() (cheap, but not per-frame)
        self._online_ok = None      # cached updater.online_available() (#53 Phase 3)
        # The firmware-update SCREEN (#53, extracted from this class -- see
        # update_ui.py): its confirm/download/install/done lifecycle + pump +
        # drawing, delegated to from handle_input/handle_pointer/frame's
        # screen == "update" branches and from _activate_settings_action. The
        # transient screen state (_upd_phase/_upd_msg/_upd_bin/...) lives on it;
        # the queries + channel config above/below stay here. Built at its
        # first use (`update_ui`).
        self._update_ui = None
        # The BROWSER CONSOLE (#197, #256): the switch, the paired url and the
        # connection screen, on one object (web_console.py). The webhost above
        # stays a flat Workstation attribute -- the kernel loop's service upcall
        # polls it at the frame tail while it serves -- and this reads it
        # through `self`. Built at its first use (`web`).
        self._web = None
        self._signin = None
        self._pair_home = None
        self._secret_page = None
        # The shelf's cover + icon pipeline (#209 landing C, cover_cache.py): the
        # bounded caches, the per-frame build budget, the idle warmers and the
        # #186 off-heap frees, all on one object. FRAME-HOT -- the grids below
        # take `covers.cover_for` as a bound method, and `frame()` calls exactly
        # `begin_frame` at its top and `take_deferred` at its tail. `covers.gen`
        # is the shelf's repaint key and has no `ws` mirror.
        self.covers = CoverCache(self)
        # The shelf's ROSTER (#209 landing C, cart_manager.py): the scanned cart
        # list plus everything that changes it -- new/duplicate/delete, the sync
        # re-scan, the #66 slim/rehydrate diet and the #105 favorites/recents.
        # `carts.all` is the single source both grids derive from and has no `ws`
        # mirror: a re-scan REBINDS the list, so an alias could not stay honest.
        self.carts = CartManager(self, self.store, carts)
        # Launcher search (#105): plain-text substring filter over the run-grid,
        # entered via the sysmenu SEARCH item (the keyboard is in clean ASCII
        # while a query is typed: the home's `typing`, runtime/shell/input_policy.py).
        # search_query persists once typing stops (so the filtered grid stays up
        # for d-pad/trackball browsing); search_typing is just the keystroke-
        # capture sub-state. See launcher_view_items/open_search/close_search.
        self.search_query = ""
        self.search_typing = False
        # The home's carousel over the Games tab; each tab remembers its card.
        self.launcher = self.home._home_grid("carousel",
                                        self.home.launcher_items(self.carts.all, "games"))
        # The home window's card model (the desk's PROJECTS, `open_projects`):
        # minted on its first open, so a console-only board never holds one.
        self.projects_grid = None
        # Screen states (#28): "launcher" is now the DESKTOP home (wallpaper + cart
        # icon grid); "desktop" is a running cart; "menu" is the cards/code/
        # paint/map editors; "settings" is the Settings app.
        # (Stage 6b) `screen` is now a read-only PROJECTION of the WM back-stack top
        # (self.wm.top_kind() -- see the property below), not a plain attribute: the
        # back-stack (built with the WM above, root "launcher") is the state of record.
        # Every `self.screen = X` / `ws.screen = X` still works -- the setter routes it
        # into the stack via wm.goto (the same read-write shim ws.menu_view is over
        # editor_app.tab). No initial assignment needed: the WM inits the stack to
        # ["launcher"], so the projection already reads "launcher" here.
        self.splash_until = None     # boot logo deadline (_ticks_ms); None = no splash
        # The open cart's live WORKSPACE (Stage 1, project.py): the DATA of the cart
        # currently open -- cart/config/sheet/tilemap/images/pmem. Those six are
        # forwarding properties (below) delegating to self.run.project, so every surface
        # file + test that reads/writes ws.cart/ws.sheet/... is unchanged. Constructed
        # idle here (all fields None -> the boot launcher state) BEFORE anything can set
        # ws.cart, and rebuilt per open() when a cart is opened.
        self.run.project = Project(self)
        # The cart PLAYER (Stage 2, player.py): the run-loop object. Built idle here
        # (BEFORE anything can set the forwarded cart-run fields below), reused across
        # runs (start() re-inits it). The fields it owns -- ns/_update/_draw,
        # cart_error/crash_line, _cart_start_ms + the Stage-5 exit-gesture
        # state -- live on it now and the cart-run ones are exposed back as forwarding
        # properties (below), so every surface file + test reading ws.cart_error/
        # ws.run.player.update/... is unchanged. (Stage 5 retired the #71 cart_paused/_bks_prev.)
        self.run.player = Player(self, NAMES, self.run)
        # The running set beyond the front run: the games stepped beside it
        # (runtime/shell/procs.py, docs/os_2026-11/processes.md §1).
        self.procs = Procs(self)
        _hwleases.LEASES.grants = self.procs.granted
        _hwleases.LEASES.settle = self.spine.wifi_settle
        _devices.grants = self.procs.granted
        _devices.cart_of = lambda pid: self.procs.who(pid)[1]
        _moybyte.WAKES.woke = self.alarm_woke
        _devices.console = self
        _devfs.RUNS = self.procs.runs
        # The TEXT CONSOLE (text_console.py): a script's screen, and #115's
        # terminal scrollback after it. One instance for the console's life
        # (its ring is preallocated, so a run costs no allocation); `run_script`
        # below is what starts a script on it.
        self.script_console = TextConsole(
            self.app_context("script_console", TextConsole.NEEDS), NAMES,
            lambda: self.input, lambda: self.run, self._restart_script)
        # The EDITOR app (Stage 3, editor_app.py): owns the tab ladder + the active-tab
        # state (EditorApp.tab). Built at its first use (`editor_app`); until then
        # menu_view, a forwarding projection of editor_app.tab, reads
        # EDITOR_FIRST_TAB -- see below. The tab
        # machine (set_menu_view/_open_*/leave_menu) moved onto it; ws keeps one-line
        # forwards so every surface file + test is unchanged. NAMES is injected
        # (Stage 4, docs/history/shell_ux_technical_plan_v1.md): the Editor lends the top
        # bar's left zone (draw_zone/zone_tap, bar_layer.py) so it needs the shared
        # draw toolkit, like the other zone-owning surfaces.
        self._editor_app = None
        # The registered system apps (filled by _init_apps) and the return
        # records: a run's caller kind, popped by exit_to_caller / exit(), and
        # the app an app-to-app jump left, popped by _go_home_or_back.
        kt = self.kernel_tables
        self.apps = kt[0] if kt is not None else AppRegistry()
        self.returns = kt[2] if kt is not None else Returns(self.apps)
        # (The cards menu's selection/scroll state -- msel/mtop -- lives on
        # self.cards_layer now, built in _build_layers with the rest of the stack.)
        # (The active menu sub-view -- "cards"|"code"|"paint"|"map"|"blocks"|"music"|
        # "theme" -- lives on self.editor_app.tab now (Stage 3); ws.menu_view is a
        # forwarding projection of it, so every reader/writer is unchanged.)
        self.editor = None            # CodeEditor while menu_view == "code"
        self.code_file = None         # WHICH script that editor holds (SPEC.md 4);
                                      # None = the cart's main file, which is every
                                      # cart that has one -- see code_sources().
                                      # Moved only as `editor` is let go: a save
                                      # writes that editor's text to this name
        # The document the console has been asked to open, parked for the text
        # cart's namespace build (take_text_request). One slot: it is set and
        # consumed inside a single launch.
        self._text_request = None
        # The project a text run must return INTO (open_project_file): set with
        # the request, popped by exit_to_caller, which re-reads the folder on
        # the way back so the loader sees what was written; HOME ends it.
        self._project_return = None
        # A RUN an editor handle asked for (`ask_run`): the handle, parked
        # until the frame that asked is drawn (`_run_asked`).
        self._editor_run = None
        # The cart a script run from its editor handle must return INTO
        # (`_return_to_runner`): (cart, kind, name, mode, where its view
        # stood, the cart's own caller kind), popped by exit_to_caller.
        self._script_return = None
        # Where an Editor the console-mode home handed to the desk goes back
        # to when its window closes (`open_in_editor`, `editor_closed`):
        # (tab, the card's path, the desk's windows then), or None.
        self._editor_from = None
        self.input_policy = InputPolicy(self)
        # (cart/config/sheet/tilemap/images/pmem live on self.run.project now -- Stage 1;
        # ns/_update/_draw/cart_error/crash_line/_cart_start_ms live on
        # self.run.player now -- Stage 2; both exposed as forwarding properties, so
        # ws.sheet/ws.cart_error/... are unchanged.)
        self.paint = None             # PaintEditor while menu_view == "paint"
        # The map (tilemap) editor's UI (#32, extracted from this class -- see
        # map_editor_ui.py): one instance, delegated to from handle_input/
        # handle_pointer/frame's menu_view == "map" branches plus set_menu_view/
        # open_map/open/go_home.
        self._map_ui = None             # built at its first use
        # The scene placement editor's UI (#85 Stage 2 -- see scene_editor_ui.py):
        # one instance, delegated to from the "scene" content layer plus
        # set_menu_view/open_scene/open/go_home, the exact map_ui lifecycle.
        self._scene_ui = None             # built at its first use
        # Block editor (#29 Part 2) state now lives on self.block_ui (built above).
        # The music/sound editor's UI (#50, extracted from this class -- see
        # music_editor_ui.py): one instance, delegated to from handle_input/
        # handle_pointer/frame's menu_view == "music" branches plus set_menu_view/
        # open_music/open (NOT go_home -- see music_editor_ui.py's docstring).
        self._music_ui = None             # built at its first use
        # The perf HUD's rendering (#43/#44, extracted from this class -- see
        # perf_hud.py): the FPS chip + frame-time breakdown drawn in frame() and
        # the tap target hit-tested in handle_pointer. Named perf_ui (NOT
        # perf_hud -- that stays the tested boolean flag for "breakdown shown?",
        # set in _init_perf). The perf query API (perf_sample/perf_breakdown/...)
        # is `ws.perf`'s (console_perf.py, the device diag contract).
        # Pure read-only consumer of the timing fields.
        self.perf_ui = PerfHud(self, NAMES)

    def _init_state(self):
        """Store/settings/wallpaper/cache/status fields (the mutable shell state)."""
        self.keyboard = None          # set by run_desktop (for raw/text mode toggle)
        # (The code editor's keyboard-edge tracker + drag-scroll origin
        # (_drag) + its text view (_tv) live on self.code_layer now.)
        # (The paint drag-stroke origin -- _paint_drag -- lives on self.paint_layer.)
        # (The launcher's cursor-hover state (_lhx, _lhy) lives on self.launcher_layer.)
        self.pointer = None           # set by run_desktop
        self.touch_panel = None       # the board's touch driver, its `max` read (player_fit.touches); set at boot
        # The trackball's steps where a surface takes the keys (`ball`): its
        # source, the pulses toward a step on each axis and when the last
        # came, the click's press held now, and the coast (BALL_COAST): its
        # direction, and its motion, a fling on the toolkit's scroller
        # (COAST_UNIT a step) with the steps it has delivered.
        self._ball_src = None
        self._ball_ax = self._ball_ay = 0
        self._ball_at = 0
        self._ball_axis = 0             # the axis a roll is stepping on: 1 x, 2 y
        self._ball_axis_at = 0          # its last pulse
        self._ball_down = None
        self._coast, self._coast_rate = _ball_coast()
        self._coast_dir = None
        self._coast_r = _ui_draw.ScrollRegion()
        self._coast_r.set((0, 0, 0, 0), 1 << 24)
        self._coast_got = 0
        self._coast_fed = False
        self._ball_rate_at = 0
        self.ball_owed = False        # a press is held or a coast moves: `ball` runs next frame
        self.ball_stepped = 0         # every step a roll delivered (the bench's count)
        # Crash isolation (#160 / Phase 8): the rows themselves, because they
        # stay the same object across a load. One ledger per role -- see
        # runtime/shell/crash_guard.py, "Two roles, two ledgers".
        self.app_guard = CrashGuard(self.system)
        have = _app_perms.Services(self)
        self.consent = _app_perms.Consent(self.system, lambda: have,
                                          saving=self.prefs.save_steps,
                                          changed=lambda aid: _app_perms.regrant(self, aid))
        self.wallpaper_guard = CrashGuard(self.system, key=WALLPAPER_KEY)
        self.autorun = Autorun(self.system)
        self.front_page = FrontPage(self)     # the app the console starts in
        # Desktop wallpaper (#28): a chosen wallpaper-type cart compiled into its
        # own namespace and run (its _draw, optionally _update) as the BACKDROP each
        # home/settings frame -- the Picotron "wallpaper is a cart" model. The
        # component owns the RENDERING + the compiled-cart cache; the CHOICE
        # (`ws.look.wallpaper_id`, the theme's, D6) and the picker verbs are
        # the look's.
        self.wallpaper = Wallpaper(self, NAMES)
        # The idle ladder's SAVER rung (idle_ladder.py): the screen it shows
        # while the kernel's ladder sits there, None otherwise.
        self.saver = None
        # Expensive-event counters (2026-07-26). See note_cost.
        self.costs = {}
        self._quiet_frames = 0        # consecutive frames the redraw gate skipped
        self._quiet_was = 0           # ...as they stood at the last that it did not
        self.heap_owed = False        # a run ended and its heap is not collected yet (`heap_tidy`)
        # The kernel's own draws (§15 of the surface model): the epoch this
        # console last painted under, and how many more frames repaint because
        # a buffer the backend retains may still hold the kernel's picture.
        self._kepoch = _glass.kernel_epoch()
        self._kframes = 0
        # The ledger's drops (moy_mem.epoch): a moved epoch is the kernel's
        # epoch's twin, and the WM forgets what a dropped cache held.
        self._mepoch = _mem.epoch()
        # The status items' generation the last painted frame showed: an item
        # that moved since (`status_items`) is the bar's and an open menu's.
        self._status_seen = _ITEMS.gen
        self._icons_seen = None       # the bar's status icons as it last saw them (`status_stamp`)
        self._clock_seen = None       # ...and its clock's text (`clock_text`)
        self._day_seen = None         # ...and the day it is of (`today`)
        self.clock_due = False        # the glass shows the minute before
        self._idle_warned = False     # the idle branch's backstop has spoken once
        # Unified top bar (Stage 1): bar_img_cache memoises tile_image(slot) per
        # kind so the SAME _SheetSprite is reused every frame -- on the device that
        # keeps its per-Image RGB565 blit cache alive (one cached blit per icon),
        # the whole point of moving the bar to sprites. It backs ws.icon (the
        # shared draw toolkit) and stays here; the SHEET itself is the look's
        # (`ws.look.icon_sheet`), and `look.set_icon_sheet` clears this.
        self.bar_img_cache = {}      # icon kind -> cached _SheetSprite (or None)
        # The unified top bar (#46) is its own surface now (BarLayer, Phase 2
        # of docs/history/shell_layers_refactor_v1.md): the running-cart strip cache (#43), the
        # per-second clock cache (#66) and the bar tap slices live
        # on self.bar_layer; a look change reaches its strips through ws.look.look_gen.
        self.bar_layer = BarLayer(self, NAMES)
        # (Settings' focus and page scroll live in self.settings_layer's UI
        # context, built in _build_layers with the rest of the stack.)
        self.carts_root = None        # SD carts dir (reads); set by run_desktop
        # (cart_error + crash_line live on self.run.player now -- Stage 2; forwarding
        # properties below, so ws.cart_error / ws.run.player.crash_line are unchanged.)
        self.code_err = None          # short inline syntax-error message (#24)
        self.code_err_row = None      # 0-based row the syntax error is on (#24)
        self.crash_popup = None       # full error text of the popup the code
                                      # editor shows after a crash-to-code throw
                                      # (owner ask 2026-07-23); dismissed by a
                                      # tap or the first edit
        # (The Stage-7 idle-typing debounce -- edit_ms + edit_debounce_ms -- lives
        # on self.history now; #209 landing E.)
        self.paint_status = None      # last sprite-reuse (GET/PUT) result text (#18)
        self.can_manage = True        # writes enabled? run_desktop sets this from
                                      # whether SD is the cart source (carts_root)
        # SD session wrapper: mounts SD for the duration of fn(), then releases it
        # so the render loop's flushes never collide on the shared bus. On device
        # run_desktop swaps in moybyte_sd.with_sd_live (native moy_sd attach). The
        # default is a host passthrough.
        self.with_sd = lambda fn: fn()

    def _init_overlays(self):
        """Achievements/eggs (#21), the system menu (#52), device hooks, and the
        #44 redraw gate."""
        # THE BANNER'S DEADLINE (#209 landing B, rev 3). An unlock PUSHES it
        # at event time, and the per-frame gates (`animating`, the WM's
        # `overlay_sig`) read this plain int and nothing else. Same shape as
        # `_notice_until` below; 0 means down, and `ach` keeps only the PAYLOAD
        # the banner draws, which is read only while its deadline is up.
        self.toast_until = 0          # _ticks_ms the unlock banner hides at
        self.toast_at = 0             # _ticks_ms it was armed (a secret's confetti bursts from it)
        # Achievements: the console's own badges and every game's, held by the
        # achievements process (runtime/system/achievements.py), which
        # load_achievements() starts.
        self.ach = _AchLink(self)
        # The three Easter eggs (#21, achievements.Eggs): their trigger state
        # (_konami_pos/_clock_taps/_secret_taps), reset on screen changes
        # (go_home/settings/desktop tap) so a stray sequence never carries
        # between contexts.
        self.ach_ui = _Eggs(self.app_context("eggs", _Eggs.NEEDS))
        # A transient SYSTEM banner (#53): something the machine did on its own and
        # the kid should hear about without going looking. Distinct from the
        # achievement toast, which celebrates something the KID did. First user is
        # the firmware-update verdict -- an update lands during a reboot, so there
        # is no screen it could otherwise report to.
        self.notice_up = None            # (title, sub, kind) while up
        self._notice_until = 0
        # An app's notifications (runtime/system/notifications.py): the
        # banner over whatever is up, and what acting on one does.
        self.notices._init_notes()
        self.notices._init_status()
        self.intents._init_intents()
        # The popover (#52, docs/theme_and_shell_2026-11.md §8.6): ONE Popup owns
        # its open/selected state and what it holds -- the system menu's rows
        # (the SYSTEM group always, a CART group prepended while a cart is
        # open) or a bar widget's component. `about` is a tiny dismissible
        # info modal the About row pops. `popover` names the same object.
        self.sysmenu = Popup()
        self.popover = self.sysmenu
        self.about = False
        # The ≡ dropdown / system menu's UI (#52, console_notices.SystemMenuUI):
        # the row builder + per-item actions; the drawing is the kernel's chrome.
        # toggle_sysmenu() + the sysmenu Popup + about flag stay here (tested ws.
        # surface); the menu just delegates item-building/drawing to this.
        self.menu_ui = SystemMenuUI(self)
        # The pause menu over a fullscreen game (docs/history/look_2026-10.md step 25a):
        # Super holds the run and shows it; Esc or Super again gives it back.
        self.pause = PauseMenu(self)
        # the layers a modal's hold keeps what is under it in, and their
        # holders (ui_draw.Hold, `held_layer`)
        self.held_pages = [None, None, None, None]
        self.confirm = DeleteConfirm(self)   # the question before a cart is deleted
        self.play_sheet = PlaySheet(self)    # #350: fullscreen OS Multiplayer Lobby
        _moybyte.WAKES.lobby = self.play_sheet.open_lobby
        _moybyte.WAKES.menu = self.procs.menu_item
        _moybyte.WAKES.shelf = self.home.shelf
        _moybyte.WAKES.digest = self.procs.match_digest
        self.last_input_src = None
        self.same_screen_armed = None
        self._marks_held = False      # a modal turned the focus marks off
        # Reboot hook: the device injects a callable (machine.reset via the OTA
        # updater); None on the host -> the Reboot row is a safe no-op (go_home).
        self.reboot_hook = None
        # The process the keyboard reaches (`wm.input_holder`), as the frame
        # last saw it.
        self._holder = None
        # The cart each registered app was opened on last (`open_app`): its
        # bar's title, whatever project the console holds open.
        self.app_carts = {}
        # Redraw-on-change (#44 step 1): a static UI screen costs ~0 -- frame() only
        # redraws + flushes when something visible changed (`frame_state.dirty`,
        # set by mark_dirty()).
        # `last_ptr` snapshots the pointer state actually drawn so a cursor move/hide/
        # click triggers exactly one redraw. A running cart and a live wallpaper /
        # overlay effect animate every frame -> always dirty -> unchanged full-redraw
        # behaviour for them. `frame_state.frames_drawn` counts the frames that
        # actually painted (idle frames are skipped) -- a host-testable witness
        # of the win.
        self.last_ptr = None         # [x, y, visible, down, click] last drawn, or None
        self._ptr_row = [0, 0, False, False, False]   # what last_ptr holds (`_ptr_snap`)
        self.ui_moving = False        # a verbs page the last painted frame drew moves on its own
        # what the last painted frame's change was, as its shift frames said:
        # "shift", "rows", None (whole, or nothing spoke); tools/input_bench.py
        self.frame_change = None
        self._press_owed = False      # a pointer press frame() marks dirty (handle_input)
        self._services_due = True     # the services start at the first drawn frame
        self._press_taken = False     # ...unless a popover's change took it (popover_touch)
        self.frame_requested = False # a draw asked for another frame (request_frame:
                                      # a coasting fling re-arms the gate the
                                      # covers.take_deferred way -- set DURING a draw,
                                      # consumed after the gate cleared the dirty flag)

    # -- the layer stack (compositor / router) -------------------------------

    def _build_layers(self):
        """Register the console's surfaces as Layers (Phase 0: `_LegacyLayer` shims
        over the existing `_draw_*`/input methods, so behavior + draw order are
        unchanged). `_content_layers` is keyed by screen/menu_view (the active content
        is a registry lookup, not a 12-arm branch); the overlays + cursor are separate
        instances gated by `_overlay_stack()`."""
        L = lambda id, domain, draw=None, kbd=None, ptr=None: _LegacyLayer(
            self, id, domain, draw=draw, kbd=kbd, ptr=ptr)
        # The cards ("Make it mine") surface is its own Layer now (#3/#15), owning its
        # selection/scroll state (msel/mtop) + draw + taps; cart config/apply stay on ws.
        # The PAINT editor surface (#4/#30) over the cart sheet ("paint"). It reads
        # ws.paint / ws.sheet + dispatches SAVE/GET/PUT/CLOSE to ws. The theme mode's
        # tab ("theme_config") is runtime/editors/theme_editor.py's.
        self._paint_layer = None      # built at its first use
        self.built_editor_desk = None      # the desk Editor, at its first use on a desk
        self._theme_config_layer = None
        # The task manager (runtime/system/tasks_ui.py): the running set and
        # the services, their CPU and memory, Switch to and Close.
        self._tasks_return = None     # the kind a task manager on top goes back to
        # The system APPS are constructed AND registered below, from the
        # declarations (`_init_apps`) -- Paint's indexed document + reflowing
        # chrome, Storybook's compiling decks, Files' user-files gallery and
        # Calc. Each is a `system_carts/<folder>/manifest.json` "app" block,
        # not a line here.
        # The Python code editor (#24/#39): the full-screen text view. Owns the drawing
        # + code-UI state (keyboard edge / drag / highlight memo); the shared ws.editor
        # handle + save_code/run_code + code-error state + code_layout stay on ws.
        # The desktop home / launcher (#28): the home composition + grid nav. The Launcher
        # GRID instance stays ws.launcher (the single source); this Layer draws it.
        self.launcher_layer = LauncherHomeLayer(self, NAMES)
        # The same home in a desktop-mode window (the desk's PROJECTS) over
        # ws.projects_grid.
        self.projects_layer = HomeWindowLayer(self, NAMES)
        # Content layers (exactly one active per frame, chosen by screen/menu_view). Every
        # surface is its own Layer/component -- the running-cart "desktop" is the
        # _PlayerLayer adapter over ws.run.player; the only _LegacyLayer entries are the four draw-only overlays
        # (splash / toast / notice / cursor, built by `L` above).
        # SYSTEM APPS (docs/app_api_v1.md) are NOT listed here -- register_app below
        # adds each one's kind to this table.
        self._content_layers = {
            "launcher": self.launcher_layer,
            "projects": self.projects_layer,
            "update": _UpdateLayer(self),
            "webconsole": _WebConsoleLayer(self),   # #197: the parked wasm mode
            "signin": _SignInLayer(self),
            "pairhome": _PairHomeLayer(self),
            "secret": _SecretLayer(self),
            "desktop": _PlayerLayer(self),   # Stage 2: the run loop is ws.run.player

            "blocks": _BlocksLayer(self),
            "music": _MusicLayer(self),
            "map": _MapLayer(self),
            "scene": _SceneLayer(self),
        }
        # -- SYSTEM APPS (docs/app_api_v1.md): a cartridge identity backed by a
        # responsive system process. ONE registration wires everything an app
        # needs -- the launcher dispatch (is_app claims the cart), the router
        # entry (kind -> layer), the back-stack/window kind, keyboard text mode,
        # the windowed resize minimum, and the relayout fan-out. Insertion order
        # is dispatch precedence.
        self.app_layers = []
        self._apps_by_id = {}
        self._app_hosts = {}            # id -> the AppHost of an app on the UI verbs
        # key -> the one host a surface made again per visit takes (ui_host.kept_host)
        self.kept_hosts = {}
        self.spine._init_apps()
        # The boot logo is a draw-time takeover of the screen content (input still
        # routes to the underlying screen), so it's not in _content_layers.
        self.splash_layer = L("splash", "system", draw=lambda dt: self._draw_splash())
        # Transient overlays (gated in _overlay_stack) + the cursor. The perf HUD is
        # a game-domain overlay (drawn before the composite, riding the viewport); the
        # rest are system-domain, on top of the composited screen.
        self.perf_layer = _PerfLayer(self)
        self.toast_layer = L("toast", "system", draw=lambda dt: self.notices._draw_toast())
        self.notice_layer = L("notice", "system", draw=lambda dt: self.notices._draw_notice())
        self.note_layer = L("note", "system", draw=lambda dt: self.notices._draw_note(),
                             ptr=self.notices._note_pointer)
        self.rec_layer = L("rec", "system", draw=lambda dt: self.notices._draw_rec())
        self.remote_layer = L("remote", "system", draw=lambda dt: self.notices._draw_remote())
        self.sysmenu_layer = _SysMenuLayer(self)
        self.pause_layer = _PauseLayer(self)
        self.confirm_layer = _ConfirmLayer(self)
        self.play_sheet_layer = _PlaySheetLayer(self)
        self.about_layer = _AboutLayer(self)
        self.osk_layer = L("osk", "system", draw=self.osk.draw, ptr=self.osk.handle_pointer)
        self.hidden_bar_layer = L("hidden_bar", "system", draw=self.hidden_bar.draw,
                                  ptr=self.hidden_bar.pointer)
        self.cursor_layer = L("cursor", "system", draw=lambda dt: self._draw_cursor())
        self._ptr_under = _pointers.Under()     # what lies under the pointer, per buffer
        self._keys_in = False       # the keyboard was over the front game, and its rows may be in the picture
        self._ptr_in = None         # the buffer of a game's picture the pointer is stamped in
        self._chip_under = _pointers.Under()    # the same of the FPS chip over such a picture
        self._chip_in = None
        self._ptr_drawn = [[0, 0, 0, 0] for _ in range(3)]  # its last stamps' boxes
        self._ptr_i = 0

    def content_layer(self):
        """The active content layer, keyed by the back-stack top / menu_view (never the
        splash -- the boot logo is a draw-time takeover, see draw_stack). This is the
        layer keyboard input routes to. Stage 6d: the router asks the WM stack top (the
        source of truth) directly rather than the `screen` projection string -- same
        answer, one fewer production reader of the string. Still ONE string-keyed
        registry lookup: the stack is a data structure it reads, not a second router."""
        kind = self.wm.top_kind()
        if kind == "menu":
            return self.editor_layer()
        return self.layer_of(kind) or self._content_layers["launcher"]

    def editor_layer(self):
        """The Editor's content layer: the desk Editor's workspaces where they
        show (runtime/editors/editor_desk.py), else the open tab's surface."""
        desk = self.editor_desk
        if desk is not None and desk.active():
            return desk
        if self.editor_app.junior and self.cart is not None:
            return self.junior_layer
        return self.layer_of(self.menu_view) or self.cards_layer

    @property
    def editor_desk(self):
        """The desk Editor (`EditorDesk`), built at its first use on a desk;
        None on a handheld, which never loads it (the S3 images do not carry
        it: their board.toml denies `editor_desk.py`)."""
        desk = self.built_editor_desk
        if desk is None and _layout_base.metric_class() == _layout_base.DESK:
            try:
                from editor_desk import EditorDesk
            except ImportError:  # an image without the desk tier
                return None
            desk = self.built_editor_desk = EditorDesk(self, _ui_draw.AppHost)
        return desk

    # The Editor's parts `release_editor` lets go: built at their first use
    # again on the next visit.
    EDITOR_PARTS = ("block_ui", "map_ui", "scene_ui", "music_ui", "paint_layer",
                    "cards_layer", "code_layer", "junior_layer")

    def release_editor(self):
        """The Editor was left with its workspace (`Home.go_home`): its parts
        are let go, and the heap they hold with them -- or reset where the WM
        keeps them (`KEEPS_EDITOR_PARTS`). What a part held of the project
        was written as it was left (`leave_surface`), so the next visit
        builds it again over the store, as a reset part rebuilds its editor.
        The Editor lets go of the workspace (`EditorApp.release`), and every
        page it made gives its drawing context back."""
        if self._editor_app is not None:
            self._editor_app.release()
        if self._history is not None:
            self._history.drop_code_history()       # of an editor no visit opens again
        self.text.code_home = (None, None)
        mu = self._music_ui
        if mu is not None:
            if mu.music_preview is not None:
                mu._stop_music_preview()
            mu.release_mic()
        if self.wm.KEEPS_EDITOR_PARTS:
            for attr in ("map_ui", "scene_ui", "music_ui", "block_ui", "paint_layer"):
                ui = self.built(attr)
                if ui is not None:
                    ui.reset()      # (it may ask its page, which lets go of its store after)
        hosts = [page._ui for page in self._editor_pages()]
        hosts.extend(self.kept_hosts[k] for k in self.kept_hosts if k[:7] in ("editor_", "junior_"))
        hosts = [host for host in hosts if host.keeps_ctx()]
        self.forget_editor_pages()
        if hosts:       # once the frame that leaves them is painted: they may have drawn the one before
            self.defer(lambda: [host.give_back() for host in hosts], toast=False, paints=False)
        if self.wm.KEEPS_EDITOR_PARTS:
            desk = self.built_editor_desk
            if desk is not None and desk.junior is not None:
                desk.junior.reset()
            return
        for key in ("paint", "cards", "code"):
            self._content_layers.pop(key, None)
        code = self._code_layer
        if code is not None:
            code.release()
        cards = self._cards_layer
        if cards is not None:
            cards.release()
        for attr in self.EDITOR_PARTS:
            # a part's host is the console's (`kept_hosts`): it lets go of the part
            host = getattr(self.built(attr), "_host", None)
            if host is not None:
                host.renew()
        for attr in self.EDITOR_PARTS:
            setattr(self, _SLOTS[attr], None)

    def forget_editor_pages(self):
        """The Editor is left, its window's X too, which keeps the workspace:
        each of its pages lets go of its store till it is drawn again."""
        if self._editor_app is not None:
            self._editor_app.forget_head()
        for page in self._editor_pages():
            page.forget()
        if self.built_editor_desk is not None:
            self.built_editor_desk.pages_gone()

    def _editor_pages(self):
        """The pages the Editor's tabs and its desk (`EditorDesk.pages`) have made."""
        out = [getattr(self.built(attr), "page", None)
               for attr in ("map_ui", "scene_ui", "music_ui", "paint_layer", "cards_layer",
                            "code_layer", "theme_config_layer")]
        if self._block_ui is not None:
            out.append(self._block_ui._page)
        if self._music_ui is not None and self._music_ui._sound is not None:
            out.append(self._music_ui._sound.page)
        if self.built_editor_desk is not None:
            out.extend(self.built_editor_desk.pages())
        return [page for page in out if page is not None]

    def built(self, attr):
        """The editor surface `attr` names (`block_ui`, `map_ui`, ...) when it
        has been built, else None: what a reset or a check reads without
        building one."""
        return getattr(self, _SLOTS[attr])

    def editor_layouts(self, ctx):
        """Layout context `ctx`'s layouts (wm_parts._LayoutCtx) into the
        editor surfaces, each built where it has not been. Run four times a
        painted frame of the desk, so it reads the slots, not the properties."""
        ui = self._block_ui
        (self.block_ui if ui is None else ui).block_layout = ctx.block_layout
        ui = self._paint_layer
        (self.paint_layer if ui is None else ui).layout = ctx.paint_layout
        ui = self._map_ui
        (self.map_ui if ui is None else ui).layout = ctx.map_layout
        ui = self._scene_ui
        (self.scene_ui if ui is None else ui).layout = ctx.scene_layout
        ui = self._music_ui
        (self.music_ui if ui is None else ui).layout = ctx.music_layout
        ui = self._cards_layer
        (self.cards_layer if ui is None else ui).layout = ctx.cards_layout

    # The router keys whose layers join the table at their first use.
    FIRST_USE_LAYERS = ("paint", "theme_config", "code", "cards", TASKS, SETTINGS)

    def layer_of(self, key):
        """The content layer for router key `key`, None for none. The paint,
        theme, Code and Config surfaces and the task manager join the table
        at their first use; a declared system
        app joins it when it is built (`Spine.built`), so an app that never
        ran has none to draw, route to or close."""
        layer = self._content_layers.get(key)
        if layer is None and key in self.FIRST_USE_LAYERS:
            layer = self._content_layers[key] = getattr(self, key + "_layer")
        return layer

    @property
    def windowed_chrome(self):
        """True in DESKTOP mode (the windowed WM's desk, docs/theme_and_shell_2026-11.md
        §8.1): in-window app bars suppress the OS widgets, and the bar's wifi
        icon deep-links to the Settings window. False in console mode -- on
        every board, a P4 included -- where the fullscreen chrome rules apply
        verbatim."""
        wm = getattr(self, "wm", None)
        return wm is not None and wm.desk_open()

    # The overlay/visible/draw stacks are now built + MEMOIZED by the WM (Stage 6c,
    # wm.py) -- rebuilt only on a back-stack push/pop, a menu_view tab switch, or an
    # overlay-gate/splash flip, so a static top-of-stack allocates no per-frame list
    # (the #66 perf-recovery win). frame() walks self.wm.draw_stack() and
    # handle_input/pointer walk the cached reversed visible stack
    # (wm.visible_stack_rev()) directly, so the hot path never allocates.
    def _overlay_stack(self):
        return self.wm.overlay_stack()

    @property
    def sys_canvas(self):
        """The SYSTEM canvas the desktop chrome + overlays render on (#39). A distinct
        SystemCanvas when one was supplied, else the GAME canvas itself (degradation:
        one surface, pixel-identical to today). Reading through `self.run.canvas` keeps it
        correct even if a backend swaps the game canvas (e.g. the web CommandCanvas)."""
        return self.bound_sys_canvas if self.bound_sys_canvas is not None else self.run.canvas

    @property
    def glass_canvas(self):
        """What the glass shows: the panel's canvas, which a `render.scale: 2`
        frame is doubled onto; the system canvas where the shell draws on the
        glass itself."""
        return self.glass if self.glass is not None else self.sys_canvas

    def place_metric_class(self):
        """The metric class for the font scale in force (`layout_base.class_of`
        over the panel), the theme applied again where it moved: its faces,
        bars and render scale are the class's. `place_tier` calls it, at the
        boot once the stored font scale is applied and before the tier goes
        in: the windowed tier stands only on a desk."""
        cls = _layout_base.class_of(self.panel_diagonal_in, self.panel_wh[0], self.panel_wh[1],
                                    self.look.effective_font_scale())
        if cls == self.metric_class:
            return
        self.metric_class = cls
        _layout_base.place_class(cls, self.render_scale)
        self.chrome_scales = chrome_scale_choices(
            self.panel_wh[0] // _layout_base.CLASSES[cls]["unit"], self.chrome_floor)
        look = self.look
        look.chrome_scale = look.valid_chrome_scale(look.chrome_scale)
        look.set_theme(look.theme_name, persist=False)
        self.relayout()

    def desk_fits(self):
        """Whether the windowed tier may stand here: a system canvas of its own
        whose glass holds the desk at the font scale in force
        (`layout_base.desk_room`), which `place_tier` asks."""
        return (self.bound_sys_canvas is not None
                and _layout_base.desk_room(self.panel_wh[0], self.panel_wh[1],
                                           self.look.effective_font_scale()))

    def tier_moved(self):
        """Whether the font scale in force asks another tier than the one
        standing: another metric class, or the windowed tier where the board
        has one (`windowed_wm`) and the desk's fit moved (`place_tier`)."""
        if _layout_base.class_of(self.panel_diagonal_in, self.panel_wh[0], self.panel_wh[1],
                                 self.look.effective_font_scale()) != self.metric_class:
            return True
        if self.windowed_wm is None:
            return False
        if self.look.zoom is not None:
            fits = self.desk_fits()
            return (not getattr(self.wm, "has_desk", False)
                    or (not fits and self.wm.mode != "console")
                    or (fits and self._desk_held))
        return self.desk_fits() != bool(getattr(self.wm, "has_desk", False))

    def place_tier(self):
        """Stand the tier the font scale in force asks for: its metric class
        (`place_metric_class`) and, where the board has a windowed tier
        (`windowed_wm`, the class its boot names), that tier where the desk
        fits (`desk_fits`) and the full-screen stack elsewhere. The boot
        calls it once the stored scale is applied; a frame calls it where a
        relayout found the tier moved (`tier_moved`: a text size, a theme's
        text floor), before it draws, so the frame after the change is
        already the other tier's. The swap closes what stood above the home,
        each surface persisted as the home key leaves it, and lands where a
        boot at the scale lands; Settings, open where the change was made,
        opens again on its Text size row."""
        self.frame_state.tier_due = False
        wm = self.wm
        zoomed = self.look.zoom is not None
        desk = self.windowed_wm is not None and (zoomed or self.desk_fits())
        if desk == bool(getattr(wm, "has_desk", False)):
            self.place_metric_class()
            if zoomed and desk:
                self._hold_desk()
            return
        settings = wm.stack.has(self.SETTINGS)
        glass = self.glass_canvas
        if not desk:
            if wm.mode == "console":
                wm.leave_console()          # the parked windows back...
            self.home.go_home()             # ...and closed with the rest, each persisted
            wm.enter_console()              # the route at the home
            wm.drop_windows()
            self.set_render_scale(1)
            glass.letterbox_composite = True
            self.wm = FullscreenStackWM(self, wm.stack)
            self.place_metric_class()
        else:
            if wm.stack.depth() > 1:
                self.home.go_home()
            self.place_metric_class()
            # A windowed composite must NOT letterbox: `blit_game` puts a
            # cart inside a WINDOW here, and the full-screen meaning of the
            # same verb would paint black over the desk and every other
            # window (DeviceCanvas.letterbox_composite).
            glass.letterbox_composite = False
            self.set_render_scale(self.look.render_scale())
            self.bound_sys_canvas.letterbox_composite = False
            self.wm = self.windowed_wm(self, wm.stack)
            self.home.open_desk()
        self.launcher.set_items(self.home.launcher_view_items())
        self.relayout()
        if zoomed and desk:
            self._hold_desk()
        self.mark_dirty()
        if settings:
            self.open_settings()
            self.settings_layer.focus_row("font_scale")

    def _hold_desk(self):
        """A zoomed glass (the page's, `Appearance.zoom`) stands the
        windowed tier at any size: where the desk has no room
        (`desk_fits`) it is held in console mode, its windows parked and
        their processes running, and room again gives back the desk that
        the glass took -- never one the user left for console mode."""
        wm = self.wm
        if not self.desk_fits():
            if wm.mode != "console":
                wm.enter_console()
                self._desk_held = True
        elif self._desk_held:
            self._desk_held = False
            if wm.mode == "console":
                wm.leave_console()

    def resize_glass(self, w, h, diagonal_in=None):
        """The glass at `w` x `h` pixels from now on, live: a glass that is a
        window (the browser page's; a board's never resizes), at least the
        handheld's smallest room. One operation over the one canvas class
        (`DeviceCanvas.resize`): the glass (a render scale's half surface
        made again over it), the panel's facts that the metric class, the
        floors and the tier read (`diagonal_in`: its declared glass, None
        the handheld's, which declares none), the
        pointer's bounds, the layouts (`relayout`), the WM's windows
        (`fit_glass`: kept and clamped) and the tier (`place_tier`). What
        runs keeps running. False where the size did not move."""
        glass = self.glass
        picked, self.look.zoom_picked = self.look.zoom_picked, False
        was = self.wm.mode
        mw, mh = _layout_base.HANDHELD_MIN_WH
        w, h = max(mw, int(w)), max(mh, int(h))
        if glass is None or (glass.w, glass.h) == (w, h):
            return False
        self.glass_moving = True
        try:
            n = self.render_scale
            if n != 1:
                self.set_render_scale(1)
            glass.resize(w, h)
            self.panel_wh = (w, h)
            self.panel_diagonal_in = diagonal_in
            _layout_base.place_desk_glass(_layout_base.class_of(
                self.panel_diagonal_in, w, h) == _layout_base.DESK)
            self.chrome_floor = chrome_scale_floor(w, h, self.panel_diagonal_in)
            self.chrome_scales = chrome_scale_choices(
                w // _layout_base.CLASSES[self.metric_class]["unit"], self.chrome_floor)
            self.look._scales = None
            p = self.pointer
            if p is not None:
                p.w, p.h = w, h
                p.x, p.y = min(p.x, w - 1), min(p.y, h - 1)
            bl = getattr(self, "bar_layer", None)
            if bl is not None:
                bl.invalidate()
            self.place_metric_class()
            self.relayout()
            fit = getattr(self.wm, "fit_glass", None)
            if fit is not None:
                fit()
            if n != 1:
                self.set_render_scale(n)
            self.place_tier()
        finally:
            self.glass_moving = False
        if picked and self.wm.mode != was:
            # a UI size at which the desk gives way to the handheld's home, or comes back:
            # Settings again on its row, so the next tap can take it back
            self.open_settings()
            self.settings_layer.show_row("zoom")
        self.frame_state.dirty = True
        self.mark_dirty()
        return True

    def set_render_scale(self, n):
        """Draw the shell on a surface 1/`n` of the glass, doubled onto it at
        the end of every drawn frame (`render.scale`, the 2026-10 look's
        GAPS 11). Only a desk with a system canvas of its own takes 2; every
        other glass draws at 1. The layouts keep the desk's glass metrics on
        the smaller surface (`layout_base.place_class`), the pointer lands in
        its pixels (`Pointer.div`), and the windows rebuild at its size."""
        glass = self.glass
        if (n not in _layout_base.RENDER_SCALES or glass is None
                or self.metric_class != _layout_base.DESK):
            n = 1
        if n == self.render_scale:
            return
        half = self._half
        wm = getattr(self, "wm", None)
        if n == 1:
            root = glass
            glass.set_font_scale(half.font_scale)
        else:
            root = glass.new_layer(glass.w // n, glass.h // n)
            root.set_font_scale(glass.font_scale)
            # the meaning of blit_game the tier chose for the glass (a desk's
            # composite fills no bezel: DeviceCanvas.letterbox_composite)
            root.letterbox_composite = glass.letterbox_composite
        self._half = None if n == 1 else root
        self.render_scale = n
        if wm is not None and getattr(wm, "root_canvas", None) is not None:
            wm.root_canvas = root
        self.bound_sys_canvas = root
        if half is not None:
            rel = getattr(half, "release", None)
            if rel is not None:
                rel()
        p = self.pointer
        if p is not None:
            was = p.div if p.div > 0 else 1
            p.w, p.h, p.div = root.w, root.h, n
            p.x = min(p.x * was // n, root.w - 1)
            p.y = min(p.y * was // n, root.h - 1)
        _layout_base.place_class(self.metric_class, n)
        look = self.look
        if look.place_floor() or look.font_scale not in look.font_scales():
            look.set_font_scale(look.font_scale, persist=False)     # its room moved
        bl = getattr(self, "bar_layer", None)
        if bl is not None:
            bl.invalidate()
            bl.publish_strips()
        if getattr(self, "layout", None) is not None:
            self.relayout()
        drop = getattr(wm, "drop_backdrop", None)
        if drop is not None:
            drop()
        if n == 1:
            glass.cls(0)
        self.frame_state.dirty = True

    def _present_half(self):
        """The half-size surface, doubled onto the glass: the frame's one
        present at `render.scale: 2`."""
        half = self._half
        half.flush_batch()
        self.glass.blit565(half._buf, half.w, half.h, 0, 0, self.render_scale)

    def cart_has_perm(self, name):
        """True iff the open cart's manifest permissions include `name` (#38).
        moy_carts.load() carries the manifest "permissions" list onto the cart;
        an embedded/legacy cart with none simply never matches, so it gets no
        gated APIs. One the run holds absent (runtime/shell/app_perms.py) is
        not held."""
        perms = self.cart.get("permissions") if self.cart else None
        return bool(perms) and name in perms and name not in self.run.player.absent

    def cart_editor_focus(self, handle):
        """A cart's editor handle takes (`handle`) or releases (None) the
        keyboard -- `editor_handle.EditorHandle.focus`.

        The keyboard's text mode follows it (`AppFace.typing`): the input
        policy puts the T-Deck keyboard into clean ASCII and seeds the
        typed-key edge with the byte already down, so the key that opened the
        note is not typed into it (`b2ff7de`)."""
        self.run.player.set_editor_focus(handle)

    def take_text_request(self):
        """POP the `(kind, name, mode)` document the console was asked to open,
        or None. Read once, by the namespace build of the run that answers it,
        so a re-run never re-opens what the person has since navigated away
        from."""
        req = self._text_request
        self._text_request = None
        return req

    def _paste_text(self):
        """What the console's Paste brings an app's field: the clipboard's
        text as UTF-8 bytes, None where it holds none."""
        clip = self.clipboard
        if clip.kind() != "text":
            return None
        return clip.text().encode("utf-8") or None

    def open_text_cart(self, name, kind=None, mode=None):
        """RUN the text app on one document -- the Files router's door for
        anything textual (docs/theme_and_shell_2026-11.md §10).

        The text app is a CART, claimed by the `editor` marker permission
        (`system_api.is_text_app`), so this is an ordinary launch with the
        request parked for its namespace. False when this build carries no
        such cart, which the router reports on its status line."""
        cart = None
        for c in self.carts.all:
            if system_api.is_text_app(c):
                cart = c
                break
        if cart is None:
            return False
        self._text_request = (kind or _moy_app.kinds()[0],
                              str(name), mode)
        # Back to whoever asked, not home: Files opened this, so its X returns
        # to the shelf the person was standing on, and the Editor's Config tab
        # (step 5's Files) gets back the tab it left, a playtest beside it
        # or not (the Editor holds the keys, not the stack's top).
        caller = (self.editor_app if self.wm.input_kind() == "menu"
                  else self._apps_by_id.get(self.wm.top_kind()))
        if not self.open_workspace(cart):
            self._text_request = None
            return False
        self.spine.play(caller or self.launcher_layer)
        return True

    def open_project_file(self, cart, name, mode=None):
        """Open one of a PROJECT's own files in the text app -- the Config tab's
        Files, and the Files router's door for a project file reached
        from the PROJECTS root (step 5 of docs/theme_and_shell_2026-11.md §10).

        It goes through the EDITOR, not straight into the handle, and that is
        the whole point of the door: the project is opened first and returned to
        on exit, so leaving re-READS the folder. That is what keeps the loader in
        the loop over a file JSON mode is allowed to write invalid -- a manifest
        the kid just broke comes back with its banner on the Config tab instead
        of quietly leaving the shelf."""
        cart = self.carts.one(cart)
        path = (cart or {}).get("path")
        if not path:
            return False
        if self.run.project is None or self.run.project.cart is not cart:
            self.open_in_editor(cart)
            if self.run.project is None or self.run.project.cart is not cart:
                return False
        self.editor_app.set_tab("cards")     # the tab the return lands back on
        if not self.open_text_cart(name, self.carts_store.project_kind(path),
                                   mode):
            return False
        self._project_return = cart
        return True

    def _return_to_project(self, cart):
        """Come back from a project-file edit to that project's Editor, THROUGH
        THE LOADER (`open_project_file`'s contract). Both WM tiers land here:
        the windowed one closes the playtest window first, exactly as the
        ordinary exit below does."""
        _cp = getattr(self.wm, "close_player", None)
        if _cp is not None and self.wm.desk_open():
            _cp()
        if cart.get("gone"):            # deleted meanwhile: nothing to come back to
            self.spine._go_home_or_back()
            return
        if self.editor_app.held(cart) is None:      # (a change the store refused is in RAM alone)
            cart = self.carts.reload(cart) or cart
        self.open_in_editor(cart)
        if self.run.project is not None and self.run.project.cart is cart:
            self.editor_app.set_tab("cards")
        self.frame_state.dirty = True

    def returns_to(self):
        """The project whose own file the text app or Paint has open, or None."""
        return getattr(self, "_project_return", None)

    def app_content_rect(self):
        """What the exitable "tool" strip leaves of a running app cart's
        surface, (x, y, w, h) -- what `content_rect()` reports to a USER APP
        so it lays out around the chrome instead of hardcoding 18."""
        return self.bar_layer.content_rect("tool")

    def app_bar_h(self):
        """`bar_h()`: the rows of `app_content_rect()` above the content."""
        return self.app_content_rect()[1]

    def place_bars(self, bars):
        """Put the host's bars on every surface and relayout the shell around
        them (layout_base.place_bars). The theme layout's resolver
        (`Appearance.apply_layout`) calls it."""
        _layout_base.place_bars(bars)
        self.bar_layer.invalidate()
        self.relayout()

    def place_bar(self, edge):
        """Today's one bar, moved to `edge` ("top" or "bottom")."""
        self.place_bars(((edge,) + _layout_base.DEFAULT_BARS[0][1:],))

    def set_pointer(self, pointer):
        """The console's pointer (a `moy_input.Pointer`, or None): what
        `ws.pointer` names and the app ABI's surface rows read, live. Every
        assignment comes through here, so `ctx.surface.pointer()` never reads a
        cursor the console dropped."""
        if pointer is not None and self._half is not None:
            pointer.w, pointer.h = self._half.w, self._half.h
            pointer.div = self.render_scale
        self.pointer = pointer
        _ui_draw.POINTER[0] = pointer
        self.app_abi.bind_pointer(pointer)

    def surface_write(self, ox=0, oy=0):
        """Write the surface being served into the row of each of the shell's
        own apps (native/moy_app): the system canvas, its size, the effective
        scales, the world's window flag, its content rect (the layout's in
        force) and the origin the pointer is offset by. Called wherever one of
        them changes: a relayout, a layout context's install (wm_parts,
        wm_paint), a new grant. A run's row is its own (`Player.place`)."""
        abi = getattr(self, "app_abi", None)
        if abi is None:
            return
        cv = self.sys_canvas
        look = self.look
        lay = getattr(self, "layout", None)
        content = (0, 0, cv.w, cv.h) if lay is None else lay.content
        fs = look.effective_font_scale()
        abi.surface_write(cv, cv.w, cv.h, fs, look.effective_chrome_scale(fs),
                          self.windowed_chrome, content, ox, oy)

    def relayout(self):
        """Rebuild the responsive layout from the live system-canvas size + the
        EFFECTIVE font scale and re-push it into the launcher (so its grid reflows).
        Called on a font-scale change (and could be called on a resize)."""
        _ui_draw.tap_floor(self.look.tap_floor())   # what every frame begins with
        _ui_draw.finger_slop(1, finger_px(self.panel_wh[0], self.panel_wh[1], self.panel_diagonal_in, SLOP_MM) // self.render_scale)
        self.surface_write()             # what the apps' relayouts read
        w, h, fs = self.sys_canvas.w, self.sys_canvas.h, self.look.effective_font_scale()
        cs = self.look.effective_chrome_scale()
        _layout_base.set_scale(cs)       # what a UI spacing at 1x is multiplied by
        self.layout = Layout(w, h, fs, cs)
        self.launcher.set_layout(self.layout)
        self.relayout_code()             # editor layouts reflow too (#39 step 2)
        # The step-3 responsive editors (#39): each converted layer owns its layout;
        # an editor surface not built yet takes the live one when it is.
        for _lyr in ("block_ui", "paint_layer", "map_ui", "scene_ui", "music_ui",
                     "cards_layer", "junior_layer"):
            _obj = self.built(_lyr)
            if _obj is not None:
                _obj.relayout(w, h, fs, cs)
        for _app in getattr(self, "app_layers", ()):   # registered system apps
            _relay = getattr(_app, "relayout", None)
            if _relay is not None:
                _relay(w, h, fs, cs)
        self.surface_write()             # the new layout's bar
        _bl = getattr(self, "bar_layer", None)
        if _bl is not None:
            _bl.publish_strips()          # the bar strips' rects, on a rotated root
        # The windowed WM (wm_windowed.py, big-screen tier) re-anchors its layout
        # contexts after any relayout; a no-op hook on the fullscreen-stack WM.
        _hook = getattr(self.wm, "on_relayout", None) if hasattr(self, "wm") else None
        if _hook is not None:
            _hook()
        if self.tier_moved():
            self.frame_state.tier_due = True        # the next frame stands it (place_tier)

    def relayout_code(self):
        """Rebuild the Code tab's geometry and let an open editor adopt it live (so a
        font/size change reflows without losing the buffer). The ONE author of
        `code_layout` after __init__ -- _relayout above and EditorApp._relayout_tab
        (entering the tab, #216) both come through here.

        Adopting is gated on the LAYOUT's window actually changing, and compares
        LAYOUTS, not the editor's live window, because the line-number gutter
        narrows that window itself (code_layer._apply_gutter). A real reflow
        shows the caret again; re-deriving the same layout, and the desk's panes
        setting theirs each frame (`set_view_size` alone), keep the view where
        it was scrolled to."""
        prev = getattr(self, "code_layout", None)
        lay = CodeLayout(self.sys_canvas.w, self.sys_canvas.h,
                         self.look.effective_font_scale(),
                         self.look.effective_chrome_scale(),
                         symbols=_ui_draw.input_kind() == "touch")
        self.code_layout = lay
        ed = self.editor
        if ed is not None and (prev is None
                               or (prev.cols, prev.rows) != (lay.cols, lay.rows)):
            ed.set_view_size(lay.cols, lay.rows)
            ed._scroll()


    def saver_state(self, on):
        """The kernel's ladder entered or left its SAVER rung. Never over a
        running cart: the game keeps the glass."""
        saver, self.saver = self.saver, None
        if saver is not None:
            saver.close()
        if on and not self.wm.top_is_player():
            from idle_ladder import Saver
            self.saver = Saver(self)
        else:
            self.frame_state.dirty = True

    # `updater` is a PROPERTY so that injecting one INVALIDATES the two cached
    # availability answers below. Four places inject an updater -- three boards
    # at boot and web_boot's update_enable -- and that last one binds LATE, from
    # the worker, once the /update probe has answered. Anything that asked
    # "is there an updater" before that moment cached False for the whole
    # session, and the Settings rows it gates could then never appear no matter
    # what bound afterwards. A setter cannot be forgotten by the next injector;
    # a `remember to clear the cache` comment can.
    @property
    def updater(self):
        return self._updater

    @updater.setter
    def updater(self, u):
        self._updater = u
        self._updater_ok = None
        self._online_ok = None

    def update_available(self):
        """True when an OTA updater is injected AND this build is OTA-capable (the
        running app is ota_0/ota_1, not a legacy single-`factory` image). Cached: the
        answer is fixed for a boot, and the check reads a partition (cheap, no SD)."""
        if self._updater_ok is None:
            u = self.updater
            try:
                self._updater_ok = bool(u is not None and u.available())
            except Exception:
                self._updater_ok = False
        return self._updater_ok

    def online_update_available(self):
        """True when the updater can also fetch firmware over WiFi (#53 Phase 3):
        OTA-capable build + an injected wifi service. Cached like _update_available."""
        if self._online_ok is None:
            u = self.updater
            try:
                self._online_ok = bool(u is not None and u.online_available())
            except Exception:
                self._online_ok = False
        return self._online_ok

    def usb_drive_refuses(self):
        """True, with a notice, while a computer has the card over USB: the
        store is closed, so nothing that reads it opens."""
        d = self.usb_drive
        if d is None or not d.on:
            return False
        self.notices.notice("USB drive is on", "Turn it off in Settings first")
        return True

    def open_settings(self):
        """Settings in front; whether it was not open before."""
        sid = self.settings_layer.id
        if self.wm.bring_forward(sid):
            return False               # the desk's Settings window, as it was
        fresh = not self.wm.top_is(sid)
        if fresh:
            self._settings_return = self.wm.top_kind()  # resume here on exit (cart vs home)
        self.frame_state.dirty = True             # screen change repaints (#44)
        self.settings_layer.reset()    # reset the selection + scroll window (#53)
        self.wm.goto(sid)              # Stage 6e: push Settings onto the back-stack
        self.ach_ui._secret_taps = 0              # fresh secret-door run each visit (#21)
        return fresh

    def setup_if_due(self):
        """A new console's setup (runtime/system/setup_ui.py), from the
        frame after its first: where the boot that seeded its new store
        wrote the `setup` row (`moy_docs.mark_setup`)."""
        if self.system.get("setup") == "due":
            self.open_settings()
            self.settings_layer.open_setup(True)

    def open_log(self, pid=None):
        """Settings' System log page (runtime/system/log_ui.py), on one
        process's records where `pid` names it: what a crash's "details"
        open."""
        self.open_settings()
        self.settings_layer.open_page("log", pid)

    def open_appearance(self):
        """Settings' Theme and wallpaper page (appearance_ui.AppearancePage)
        from outside Settings, Back leading where it was opened from."""
        by = self.wm.top_kind()
        fresh = self.open_settings()
        self.settings_layer.open_page("appearance")
        if fresh:
            self.settings_layer.back_to = by

    def open_tasks(self):
        """The task manager (runtime/system/tasks_ui.py): from the system
        menu and a held console key. Where no desk shows (a handheld, a desk
        board in console mode) it goes on top, holding a front game while it
        shows, and back where it was opened from; on the desk it is a
        window. Opened while
        a notification's banner is up, it takes the banner down and opens on
        the Notifications tab with that one current."""
        self.close_popover()
        if self.pause.open:
            self.pause.close()
        if self.confirm.open:
            self.confirm.cancel()
        if self.play_sheet.open:
            self.play_sheet.cancel()
        self.frame_state.dirty = True
        layer = self.tasks_layer
        note = _NOTES.up()
        if note is not None:
            _NOTES.dismiss()
        if self.wm.top_is(layer.id):
            if note is not None:
                layer.open(note)
            return
        if self.wm.bring_forward(layer.id):
            if note is not None:
                layer.open(note)
        else:
            layer.open(note)
            pl = self.run.player
            layer.held = False
            if not self.wm.desk_open():
                self._tasks_return = self.wm.top_kind()
                if self.wm.top_is_player() and not pl.pace.paused \
                        and self.cart_error is None:
                    pl.pace.pause()
                    layer.held = True
            self.wm.activate(layer.id)

    def close_tasks(self, home=False):
        """The task manager goes: back where it was opened from (a held
        game resumed), or `home`."""
        self.frame_state.dirty = True
        layer = self.tasks_layer
        layer.close()
        _ck = getattr(self.wm, "close_window_kind", None)
        if _ck is not None and self.wm.desk_open():
            _ck(layer.id)
            if home:
                self.home.home_key()
            return
        back = self._tasks_return
        self._tasks_return = None
        if layer.held:
            layer.held = False
            if back == "desktop" and not home:
                self.run.player.pace.resume()
        if home or back is None or back == layer.id or not self.wm.stack.has(back):
            if self.wm.stack.has("desktop") and self.procs._detachable():
                self.procs.detach()     # the run that played joins the running set
            self.home.go_home()
            return
        self.wm.goto(back)

    def tasks_switch(self, key):
        """The task manager's Switch to: run `key` (a Proc's, or the front
        run's) shown and given the keys."""
        procs = self.procs
        p = procs.by_key.get(key)
        if p is None and not self.wm.desk_open():
            self.close_tasks()          # the front run, under a task manager on top
            return
        if procs.handheld():
            layer = self.tasks_layer
            if layer.held:
                layer.held = False
                self.run.player.pace.resume()
            self._tasks_return = None
            procs.switch(p)
            return
        if key == "desktop":
            self.wm.bring_forward("desktop")
        elif p is not None:
            self.wm.bring_to_front(key)
        self.frame_state.dirty = True

    def tasks_close(self, key):
        """The task manager's Close on run `key`, the task manager staying."""
        procs = self.procs
        p = procs.by_key.get(key)
        if p is not None:
            procs.close(p)
            return
        if key != "desktop":
            return
        if procs.handheld():
            self.tasks_layer.held = False
            self.run.player.release_world()
            if self.wm.stack.remove("desktop"):
                self.wm.on_nav()
            if self._tasks_return == "desktop":
                self._tasks_return = self.wm.root_kind()
            procs.gen += 1
            return
        if not self.wm.desk_open():
            # console mode on a desk board: the game's exit goes back where
            # it was launched from, the task manager over it gone with it
            self.tasks_layer.held = False
            self._tasks_return = None
        _ck = getattr(self.wm, "close_window_kind", None)
        if _ck is not None:
            _ck("desktop")

    def exit_settings(self):
        # Windowed WM (#73): close JUST the Settings window -- whatever else is
        # open (a running game, the Make window) stays. Desktop mode only:
        # console-mode Settings is fullscreen and takes the resume-or-home rules.
        self.settings_layer.close()   # a Name being typed is kept; the Wi-Fi lease ends
        _ck = getattr(self.wm, "close_window_kind", None)
        if _ck is not None and self.wm.desk_open():
            self.frame_state.dirty = True
            _ck(self.settings_layer.id)
            return
        # Close Settings back to wherever it was opened from: resume the running cart
        # if we came from one (the gear on the in-cart/crash bar), else the launcher home.
        back = self.settings_layer.back_to
        self.settings_layer.back_to = None
        if back is not None and back in self._apps_by_id:
            self.wm.goto(back)         # the app that opened one of its pages, as it was
            self.frame_state.dirty = True
        elif getattr(self, "_settings_return", "launcher") == "desktop" and self.cart is not None:
            # Resume the running cart WITHOUT clobbering the run's caller (the Stage-3
            # review fix): Settings was opened OVER a cart the Editor may have launched via
            # PLAY, so the cart's exit must still return to that caller (the Editor tab),
            # not be reset to the launcher here. run() would overwrite it; popping
            # Settings off the stack reveals the cart below + preserves who it pops to.
            self.wm.goto("desktop")    # Stage 6e: pop Settings, resume the cart below
            self.frame_state.dirty = True
        else:
            self.home.go_home()

    # -- the input in use (the hints' keys) ---------------------------------

    def use_inputs(self, kinds):
        """The board's inputs: `kinds` pairs an input source's name (the
        input table's -- a board's "kbd", "touch" and "ble", the host's
        "local") with the input it is to the hints (`ui_draw.INPUTS`), and the
        first pair's is the input in use until another one is used. Every
        hint strip draws the keys of the last input with keys used
        (`ui_draw.hint_kind`): a touch after keys leaves them up, and a board
        whose first input is touch shows none until keys are used. A board
        that declares none (None) leaves them on the desk keyboard's."""
        self.input_kinds = None if kinds is None else dict(kinds)
        self._news = None if kinds is None else getattr(self.input, "news", None)
        if kinds:
            self._input_kind(kinds[0][1])
            self.frame_state.dirty = True
        self.tpad.sync()

    def _input_kind(self, kind):
        """The input in use becomes `kind` (`ui_draw.input_kind`), and a game's
        button order follows it (`Player.follow_buttons`)."""
        _ui_draw.input_kind(kind)
        p = self.run.player
        if p is not None and self.run.buttons is not None:
            p.follow_buttons()
            if p.front:                 # the kernel's front gave the frame back for this
                p._front_want = True

    def input_joined(self, source, kind):
        """An input that comes and goes (a gamepad at the browser) arrived:
        source `source` is an input of `kind` from now on, and the input in
        use, so its focus and its keys show before its first press."""
        kinds = dict(self.input_kinds or ())
        kinds[source] = kind
        self.input_kinds = kinds
        self._news = getattr(self.input, "news", None)
        self.input_used(source)

    def input_left(self, source, back=None):
        """Source `source` left: it holds nothing and is no input any more,
        or (`back`) an input of that kind again -- the BLE source a pad held,
        the keyboard's once the pad goes. Were its kind the input in use, the
        board's first input is in use again (`use_inputs`), until another one
        is used."""
        kinds = self.input_kinds
        if not kinds or source not in kinds:
            return
        self.input.source(source).release_all()
        kind = kinds.pop(source)
        if back is not None:
            kinds[source] = back
        if kind == _ui_draw.input_kind() and kinds:
            self._input_kind(next(iter(kinds.values())))
            self.frame_state.dirty = True
        self.tpad.sync()

    def input_used(self, source):
        """Input source `source` was used: the input in use becomes its kind
        (a source the board did not declare changes nothing), and a change
        repaints. A key's input is the hints' too; a touch keeps theirs, and
        takes the keys off the bar and the home's tab row, as it shows no
        focus: the strips then name the surface's own keys. A key or a pad
        puts the touch pad beside a game away, and a touch brings it back
        (`TouchPad.used`)."""
        if source and source != "dev":
            self.last_input_src = source
        kinds = self.input_kinds
        kind = kinds.get(source) if kinds is not None else None
        if kind == "keys" or kind == "tdeck":
            self.osk.keys_used()
        if kind is not None and kind != _ui_draw.input_kind():
            keys = _ui_draw.hint_kind()
            self._input_kind(kind)
            if kind == "touch":
                _ui_draw.hint_kind(keys)
                if self.bar_layer.focus is not None:
                    self.bar_layer.focus_leave()
            self.frame_state.dirty = True
        if kind is not None:
            self.tpad.used(kind)

    # -- top-bar system menu (#52) -------------------------------------------
    #
    # The ≡ dropdown built on the reusable Popup primitive. Contents are rebuilt each
    # open from the live state: a SYSTEM group always (Settings / About / Reboot), and
    # -- only when a cart is open -- a CART group PREPENDED (Restart / Delete). The
    # actions wire to the existing console flows (open_settings, apply = re-run, the SD
    # delete path). Selecting any row closes the menu (Popup.activate closes first).

    def modal_layer(self):
        """The ids of the layers that draw the menu holding the keys over
        the screen, the pause menu's, the delete confirm's or the system
        menu's (on the desk a popover frame paints it from its own layer),
        or None."""
        if self.pause.open and not self.sysmenu.open:
            return _PAUSE_LAYERS
        if self.confirm.open:
            return _CONFIRM_LAYERS
        if self.play_sheet.open:
            return _PLAY_SHEET_LAYERS
        if self.sysmenu.open:
            return _SYSMENU_LAYERS
        return None

    def system_key(self):
        """Super -- the `start` button (a keyboard's GUI key), the host's
        Super, the browser's Meta tap -- from every surface: over a fullscreen
        game it opens the pause menu, anywhere else the system menu; pressed
        again it closes the one it opened (Esc closes either and steps back).
        Over the delete confirm it is Cancel; over a popover the bar opened
        over the pause menu it closes that popover, the game still held."""
        p = self.pause
        m = self.sysmenu
        if self.confirm.open:
            self.confirm.cancel()
        elif self.play_sheet.open:
            self.play_sheet.cancel()         # the console's key answers Cancel
        elif p.open and m.open:
            m.close()
            self.popover_touch()
        elif p.open:
            p.close()
        elif m.open and m.widget == "menu":
            m.close()
            self.popover_touch()
        elif self.plays_fullscreen() or self.game_pauses():
            p.show()
        else:
            self.toggle_sysmenu()
        self.frame_state.dirty = True

    def full_key(self):
        """F11 -- the `full` button of a keyboard, the host's and the page's
        F11: the focused desk window full screen, and back
        (`WindowedWM.full_key`)."""
        if self.wm.full_key():
            self.frame_state.dirty = True

    def plays_fullscreen(self):
        """A game runs fullscreen, live: what Super pauses -- in console
        mode, or full screen on the desk (`WindowedWM.game_full`)."""
        return (self.wm.top_is_player() and self.cart_error is None
                and not self.run.player.is_app()
                and (not self.wm.desk_open() or self.wm.game_full()))

    def game_takes_start(self):
        """A game in play whose "buttons" lists start (SPEC.md 7.3), with no
        pause menu over it, played on an input that has a Select (a pad, the
        touch pad; the run's order follows the input, `Player.follow_buttons`):
        Start's tap is the game's, and Start with Select opens the pause menu
        (`console_input`). On the T-Deck's keys and a desk keyboard, which
        have none, Start (Mic, Super) stays the console's and the game's
        Start is Enter."""
        b = self.run.buttons
        return (b is not None and b[-1] == "start" and not self.pause.open
                and (self.plays_fullscreen() or self.game_pauses()))

    def say_start_select(self):
        """Start became the game's (a game whose "buttons" lists start began,
        or came back from the pause menu): a short notice of the way to the
        menu, where the input in use has a Select (`game_takes_start`); not on
        the touch pad, whose pause is on the glass."""
        b = self.run.buttons
        if b is not None and b[-1] == "start" and not self.tpad.on:
            self.notices.notice("Start + Select: menu", "", "ok", 2500)

    def game_pauses(self):
        """The desk's other play Super pauses: the game docked in the
        Editor's Run slot, holding the keys (`WindowedWM.game_pauses`)."""
        gp = getattr(self.wm, "game_pauses", None)
        return (gp is not None and self.wm.top_is_player() and self.cart_error is None
                and not self.run.player.is_app() and gp())

    def toggle_sysmenu(self):
        """≡ tapped (or its keyboard shortcut): open the dropdown if closed, close it
        if open. Rebuilds the item list so the cart group reflects the current state.
        The rows + their action callbacks live on self.menu_ui
        (console_notices.SystemMenuUI); this stays here as the tested ws. entry point."""
        m = self.sysmenu
        m.fs = self.look.effective_font_scale()   # rows hold fs-scaled text
        m.cs = self.layout.cs                     # ...and cs-scaled rows (#203)
        if m.open and m.widget == "menu":
            m.close()
        else:
            m.w = 0
            self._place_popover("menu", _POPUP_W * m.fs, 0)
            m.show(self.menu_ui._sysmenu_items())
        self.popover_touch()

    def _place_popover(self, widget, pw, ph):
        """Anchor the popover at `widget`'s cell, opening into the content side
        of its bar: down from a top bar, up from a bottom one, inward from a
        side bar. Across a horizontal bar the panel right-aligns to the cell
        so it hangs toward the glass's middle; every anchor is clamped to the
        canvas, a `ph`-tall panel kept on it (the control center's and the
        Wi-Fi panel's at their status icon, `cc_at`); a component's card keeps the
        popover's gap off its bar and the glass's edges, and on a handheld
        hangs at the bar's end. The popover draws on the SYSTEM canvas, so it
        anchors to the responsive Layout's packing."""
        m = self.sysmenu
        bars = self.layout.bars
        got = _shell_layout.cell_of(bars, self.cc_at if widget in ("control", "wifi") else widget)
        i, (bx, by, bw, bh) = got if got is not None else (0, self.layout.zone_left)
        edge, (rx, ry, rw, rh) = bars[i][0], bars[i][1]
        cw, ch = self.sys_canvas.w, self.sys_canvas.h
        e = 0 if widget == "menu" else (8 if self.metric_class == _layout_base.DESK
                                        else 4 * self.layout.fs)
        if edge == "left":
            ax = rx + rw + e
        elif edge == "right":
            ax = rx - pw - e
        elif self.metric_class == _layout_base.DESK or widget == "menu":
            ax = rx + bx + bw - pw
        else:
            ax = rx + rw - pw - e
        m.anchor_x = max(e, min(ax, cw - pw - e))
        m.up = edge == "bottom"
        if edge == "top":
            m.anchor_y = ry + rh + e
        elif edge == "bottom":
            m.anchor_y = ry - e
        else:
            m.anchor_y = ry + by
            if ph:
                m.anchor_y = max(e, min(m.anchor_y, ch - ph - e))

    def toggle_popover(self, widget, at=None):
        """A bar widget's popover: open its component anchored
        at the widget's cell -- one at a time, so another one closes -- or, on
        the anchor tapped again, close it. The control center and the Wi-Fi
        panel hang from a status icon (`cc_at`): `at`, the one tapped, else
        the one they hung from while the bar still lays it out, else the
        first it lays out; the bar marks it open while they show."""
        m = self.sysmenu
        if m.open and m.widget == widget:
            m.close()
            self.popover_touch()
            return
        comp = _component_for(self, widget)
        if comp is None:
            return
        if widget in ("control", "wifi"):
            self.cc_at = self._status_icon(at)
        m.fs = self.look.effective_font_scale()
        m.cs = self.layout.cs
        opened = getattr(comp, "opened", None)
        if opened is not None:
            opened()                  # first: its size counts what it found (a scan)
        w, h = comp.size()
        h += _ui_draw.modal_drop(self.sys_canvas)   # the card's drop
        w = min(max(w, _POPUP_W * m.fs), self.sys_canvas.w)
        self._place_popover(widget, w, h)
        m.show_component(comp, widget, (w, min(h, self.popover_room())))
        self.popover_touch()

    def popover_room(self):
        """The most height the placed popover's card takes: from its anchor to
        the glass's far edge, the popover's gap kept off that edge. A
        component given less than its size lays its rows out in what it
        gets: tighter, or in a scroll region."""
        m = self.sysmenu
        e = 8 if self.metric_class == _layout_base.DESK else 4 * self.layout.fs
        if m.up:
            return m.anchor_y - e
        return self.sys_canvas.h - m.anchor_y - e

    def close_popover(self):
        """Close the popover if one is open: its component's `closed` runs,
        so the Wi-Fi card's radio lease goes with it. Every surface switch
        calls it -- a switch made under an open popover lands under it."""
        if self.sysmenu.open:
            self.sysmenu.close()
            self.popover_touch()

    def popover_touch(self):
        """The popover's pixels changed (opened, navigated, closed): the WM
        paints its rect alone where it can, else the frame repaints. A
        pointer press this frame was the popover's (`_press_owed`)."""
        self.wm.popover_changed()
        self._press_taken = True

    def pause_touch(self):
        """The pause menu's pixels changed (opened, a row moved, its page,
        closed): the WM paints its card alone where it can, else the frame
        repaints. A pointer press this frame was the menu's."""
        self.wm.pause_changed()
        self._press_taken = True

    def keys_touch(self):
        """The on-screen keyboard's face changed and nothing beyond it: the
        WM draws its change alone where it can (`Osk.keys_frame`), else
        the frame repaints. A pointer press this frame, or the finger held
        on it, was the keyboard's."""
        self._press_taken = True

    def widget_tap(self, widget, at=None):
        """A bar widget's tap (docs/theme_and_shell_2026-11.md §8.6): the system
        menu is the popup it is; another widget opens its component in a
        popover hung from it, in both modes (docs/history/look_2026-10.md step 33);
        `at` the status icon tapped for the control center."""
        if widget == "menu":
            self.toggle_sysmenu()
        else:
            self.toggle_popover(widget, at)

    def _status_icon(self, at):
        """The status icon a control center or Wi-Fi panel hangs from
        (`toggle_popover`): `at`, else `cc_at`, where the bar lays it out,
        else the first of the cluster's it lays out."""
        bars = self.layout.bars
        for name in (at, self.cc_at) + _shell_layout.CLUSTER:
            if name is not None and _shell_layout.cell_of(bars, name) is not None:
                return name
        return "control"

    def open_wifi_panel(self):
        """An app's way to the Settings WIFI panel, the one wifi
        implementation (the `wifi` service): in desktop mode as the popover,
        in console mode as the Settings page opened at it. The bar's wifi
        widget opens the popover in both modes (`widget_tap`)."""
        if self.wm.desk_open():
            if not (self.sysmenu.open and self.sysmenu.widget == "wifi"):
                self.toggle_popover("wifi")
            return
        self.open_settings()
        self.settings_layer.open_page("wifi")

    def battery_level(self):
        """The battery's charge in percent, or None where the board reads none
        (no `battery` gauge: the glyph is the widget's whole value)."""
        return None if self.battery is None else self.battery.level()

    def battery_shown(self):
        """Whether the bar lays out a battery: where the board's gauge reads
        a cell, a level or a charge (`Appearance._status_bars`). A console
        with no gauge (`battery` None: the Guition boards, the browser, the
        simulator) draws no battery."""
        return self.battery is not None and (self.battery_level() is not None
                                             or self.battery_charging() is not None)

    def battery_charging(self):
        """Whether a charger feeds the board, or None where the board's
        gauge cannot tell (the T-Deck's has no charge-status line). Every
        frame asks it (`BarLayer.status_stamp`): whether the gauge can say is
        looked up once a gauge, so the call allocates nothing."""
        b = self.battery
        return None if b is None else b.charging()

    # -- firmware update screen (#53) -----------------------------------------
    #
    # OTA flow: Settings -> UPDATE FW finds a .bin on /sd/update, the kid confirms,
    # and the injected updater flashes it to the INACTIVE OTA slot one chunk per frame
    # (so the progress bar animates through the normal frame/flush loop), then reboots
    # into the new image. The running slot is never touched, and the bootloader rolls
    # back if the new app doesn't confirm itself healthy -- so a bad/aborted update is
    # safe. Pure UI here; all SD + flash work lives in the device-only updater backend.

    # The update SCREEN (open_update / open_update_online / _start_download /
    # _exit_update / _confirm_update / _update_input / _update_pointer /
    # _pump_update / _draw_update / _draw_progress_bar) now lives on
    # self.update_ui (update_ui.py, UpdateUI). The update queries +
    # channel config (update_available/online_update_available/ota_channel/
    # cycle_channel) stay here.

    def start(self, plan=None, chooser=None, playtest=False):
        # The cart-run body moved to Player.start (Stage 2, player.py); this stays as
        # the tested ws. entry point (tools + apply/run_code/leave_menu/open call it)
        # -- run() is the caller-recording wrapper around it (see below).
        if self.covers.diet:
            self.covers.diet_release()     # RAM-tight tier: the shelf's caches are
                                           # dead weight (and GC-pause fuel) mid-play
        self.run.project.finish_code()      # what its blocks make is what runs
        return self.run.player.start(self.run.project, plan=plan, chooser=chooser,
                                     playtest=playtest)

    def restart(self):
        """The front run's cart from the top, the same reader on it
        (`Player.watch`): the cards' Restart, and an undo's run of a playtest."""
        player = self.run.player
        player.watch_next = player.watch
        return self.start()

    # -- open-cart workspace forwards (Stage 1, project.py) -------------------
    #
    # The open cart lives on self.run.project; `cart` and `sheet` are read and
    # written through these two projections by outside callers and tests (a
    # getter returning the live object covers in-place mutation, the setter
    # assignment). Everything else on the Project is reached as `ws.run.project`.
    @property
    def cart(self):
        return self.run.project.cart

    @cart.setter
    def cart(self, value):
        self.run.project.cart = value

    @property
    def sheet(self):
        return self.run.project.sheet

    @sheet.setter
    def sheet(self, value):
        self.run.project.sheet = value

    # -- cart-run forwards (Stage 2, player.py) ------------------------------
    #
    # The Player owns the running cart's live state now; these forwarding properties
    # delegate reads AND writes to it, so every surface file + test that touches
    # ws.cart_error / ws.run.player.crash_line / ws.ns / ws.run.player.update / ws.run.player.draw
    # is byte-for-byte unchanged (the exact mirror of the Stage-1 project.* forwards
    # above). (_cart_start_ms + the Stage-5 exit-gesture state have no external reader --
    # they stay private on the Player, no forward. cart_paused was retired in Stage 5.)
    @property
    def cart_error(self):
        return self.run.player.cart_error

    @cart_error.setter
    def cart_error(self, value):
        self.run.player.cart_error = value

    @property
    def ns(self):
        return self.run.player.ns

    @ns.setter
    def ns(self, value):
        self.run.player.ns = value

    # -- active-tab forward (Stage 3, editor_app.py) --------------------------
    #
    # The active editor view lives on self.editor_app.tab now; menu_view is a
    # forwarding PROJECTION of it (read AND write, the same shim ws.sheet got in
    # Stage 1), so the string-keyed router keeps routing on ws.menu_view unchanged and
    # every writer (open()/set_menu_view set the cart tabs, open_theme the theme mode's)
    # keeps working. EditorApp.tab is the source of truth; menu_view stays a faithful
    # tested-surface projection of it (like ws.screen over the WM back-stack -- plan
    # Section 6 keeps these shims as tested surface, the future OS-arch capability track
    # is what finally removes them; the router still consults it as the "menu" tab key).
    @property
    def menu_view(self):
        ed = self._editor_app
        return ed.tab if ed is not None else EDITOR_FIRST_TAB

    @menu_view.setter
    def menu_view(self, value):
        if self._editor_app is not None or value != EDITOR_FIRST_TAB:
            self.editor_app.tab = value

    # -- screen projection over the WM back-stack (Stage 6b, wm.py) ------------
    #
    # `screen` is now a PROJECTION of the WM process back-stack top (self.wm.top_kind()),
    # not a plain attribute -- the back-stack is the state of record (plan Section 6). The
    # getter reads the stack top; the setter routes a `screen = X` write into the stack
    # via wm.goto (a RETURN to an already-open screen pops back to it, a new screen is
    # pushed), the same read-write projection shim ws.menu_view is over editor_app.tab.
    # This keeps the single string-keyed router dispatching unchanged (content_layer
    # still keys on ws.screen/ws.menu_view) -- the stack is a data structure it READS, not
    # a second dispatcher. Production readers migrate to wm queries over the next commits
    # (Stage 6d); the projection stays as tested surface (many tests assert ws.screen).
    @property
    def screen(self):
        return self.wm.top_kind()

    @screen.setter
    def screen(self, value):
        self.wm.goto(value)

    # -- run / exit (Stage 2: the run/return stack discipline) ----------------

    def defer(self, fn, toast=True, paints=True):
        """#184: schedule a heavy transition (cart start, editor open, PLAY)
        instead of running it inside the pointer walk. The tap frame paints its
        acknowledgment (selection highlight + the LOADING toast) and PRESENTS
        it (comp.flush() runs inside frame()); the queued `fn` then runs at
        that same frame's tail -- so the 1-2s a cart start costs happens
        behind a frame that already shows the tap landed, not behind a frozen
        stale shelf. defer() marks dirty so the acknowledgment frame always
        paints (the redraw gate can't skip it).

        `toast=False` queues work the kid is NOT waiting on -- the Editor's
        owed commit (#154), which rides the same tail because the frame has
        already painted the destination. It gets the same drain and the same
        DEFER line, and no pill: SAVE IS INVISIBLE (spec Section 7), and a
        'LOADING...' over a tab that has already finished switching would
        announce the one thing the shell promises never to show.

        `paints=False` is work whose result shows nothing (that same commit,
        which marks dirty itself when it writes): the drain then owes no
        frame for it, where a transition's result must paint."""
        self.deferred.append((fn, bool(toast), bool(paints)))
        self.frame_state.dirty = True             # the acknowledgment frame must paint

    def when_still(self, fn):
        """`fn` run in a pass of its own, the first with nothing to draw;
        behind a drawn frame where STILL_FRAMES came first; and before the
        next press is routed (`InputRouter`), whatever came."""
        self.still_work.append([fn, 0])

    def _still_step(self):
        """The first of `when_still`'s, or the collection before it: a save's
        writes to the flash slow the whole chip, and a collection beside them
        takes half as long again, so none is made beside an earlier save's."""
        if self.run.project.saver_busy() or not self.heap_spent(HEAP_STALE):
            self.still_work.pop(0)[0]()

    def still_now(self):
        q = self.still_work
        while q:
            q.pop(0)[0]()

    def toast_owed(self):
        """Does a queued transition want the LOADING pill? A loop, because a
        generator expression is three heap objects and frame() asks on every
        painted frame."""
        for _fn, toast, _paints in self.deferred:
            if toast:
                return True
        return False

    def run_deferred(self):
        """Run the deferred transitions queued BEFORE this drain started
        (frame()'s tail, after the flush presented the acknowledgment). A
        transition that defers another action leaves it for the next frame --
        its own result must paint first. Popped, one is not asked twice, and
        a lost one is a tap that did nothing."""
        q = self.deferred
        paint = False
        for _ in range(len(q)):
            fn, _toast, paints = q.pop(0)
            paint = paint or paints
            _t0 = _ticks_ms() if self.perf_capture else 0
            fn()
            if self.perf_capture:
                print("DEFER ms=%d fn=%s"
                      % (_ticks_diff(_ticks_ms(), _t0),
                         getattr(fn, "__name__", "?")))
        if paint and not self.frame_state.dirty:
            self.frame_state.dirty = True         # the transition's result must paint

    def crash_to_code(self):
        """The stop card's See why (docs/history/look_2026-10.md step 33): the code
        editor on the line that stopped the run, the popover saying what
        stopped it hung under the line (the crash-to-code throw,
        now a row of the card). Returns True when it navigated; False (no
        open project/cart -- nothing to edit; a compiled cart) keeps the
        card. The dead run's world is released exactly like a normal exit;
        cart_error/crash_line survive it (the editor's inline marker + the
        popover read them). A parked console (#197) goes home instead."""
        if self.run.project is None or self.cart is None:
            return False
        # The page this console serves holds the cart (open_guard.py): the
        # stop card stays, and the Editor opens on it once the page lets go.
        if open_guard.refuse(self, self.cart):
            return False
        # A compiled cart's trap has no line to open: it stays on the stop
        # card, which offers See the code instead (`see_code`).
        if _carts.is_compiled(self.cart):
            return False
        err = self.cart_error or "crashed"
        line = self.run.player.crash_line
        # THE FILE THAT RAISED, not the file the tab was left on (SPEC.md 4,
        # #89). On a ported cart the raise is as likely to be in p8.lua or one
        # of the PICO-8 tabs as in main.lua, and throwing the kid at main.lua's
        # line N is throwing them at somebody else's line N.
        # ...read straight off the player: the legacy ws-> player forwards are a
        # set that may only shrink (tests/test_console_facade.py), and this is a
        # new name with two readers.
        self._open_code(self.run.player.crash_file or None)
        if line is not None:
            # Land the caret on the line that raised (set_menu_view only marks
            # it when it BUILDS the editor -- an editor kept open across the
            # PLAY needs the explicit jump).
            self.saves.mark_code_error(line - 1, err[:32])
        self.crash_popup = err
        self.frame_state.dirty = True
        return True

    def see_code(self):
        """The stop card's See the code: a compiled cart's `src/` in the Code
        tab, to read (`EditorApp.code_read_only`), on no line, since a
        module's trap has none. True when it navigated; False (no project, a
        parked console, a cart with no `src/`, or not a compiled one) keeps
        the card."""
        if self.run.project is None or self.cart is None or open_guard.refuse(self, self.cart):
            return False
        if not _carts.is_compiled(self.cart) or not self.text.code_sources():
            return False
        self.cart_error = None
        self.run.player.crash_line = None
        self._open_code(None)
        return True

    def _open_code(self, name):
        """The stopped run's world released as a normal exit's is, and the
        Editor open on its Code tab over script `name` (None: main)."""
        self.run.player.release_world()
        # Windowed desk world (#73/#105): the crashed playtest window closes
        # like a normal exit (never truncating windows stacked above it);
        # the fullscreen tiers just re-route the back-stack below.
        _cp = getattr(self.wm, "close_player", None)
        if _cp is not None and self.wm.desk_open():
            _cp()
        self.run.project.read_only = self.looks_inside(self.cart)
        self.editor_app.open(self.run.project)
        if self.editor_app.junior:
            self.editor_app.leave_junior("code")    # the full Editor, its band the way back
        self.editor = None            # rebuild over the file that raised
        self.code_file = name
        self.text.set_menu_view("code")
        self.frame_state.dirty = True

    def running_cart_shows_bar(self):
        """True while a TOOL/APP cart is PLAYING (screen "desktop", not crashed): it runs
        WITH a minimal bar (back + title + status) so it's EXITABLE (Part 4), unlike a
        GAME which owns the full 320x240 with NO chrome and is left through the pause menu.
        This is the bar-visibility-by-type rule: game -> hide the bar; tool/app -> show it.
        The Player reads it to decide whether to draw/route the tool bar. False for
        games, the crash frame (the crash bar handles that), and every non-play screen.

        A GAME that reads text (textmode(True), e.g. the typing game Letter Blitz) does NOT
        get this bar -- forcing it over a game was rejected as a hack (it overlays the game's
        own top strip). The console's key (`start`) reaches it all the same and opens the
        pause menu, whose Quit leaves; a cart may also call quit() (make_api) from a
        key/affordance it draws."""
        return (self.wm.top_is_player() and self.cart_error is None  # Stage 6d
                and self.cart is not None
                and self.cart.get("type") in BAR_TYPES)

    def draw_tool_bar(self):
        """Draw the minimal TOOL bar over a running tool/app (Part 4). Shell-owned;
        the Player asks for it via this thin helper so
        player.py never reaches the bar surface directly. Where the bar is the
        compact band on the glass (`BarLayer.tool_band`) the frame draws it
        after the composite instead (`_draw_tool_band`). Under a page that has
        the bar off, its rows take the page's ground."""
        if self.run.whole:
            return
        if self.run.barless:
            cv = self.sys_canvas
            if self.run.canvas is cv:
                x, y, _w, _h = self.app_content_rect()
                ink = cv.pix(x, y)
                for r in self.bar_layer.bar_rects("tool"):
                    cv.rect(r[0], r[1], r[2], r[3], ink)
        elif self.bar_layer.tool_band() is None:
            self.bar_layer.draw_status_strip("tool")   # minimal bar: title + status + X

    def _draw_tool_band(self):
        """A running tool cart's compact bar, on the system canvas over the
        composited game's top rows: True where it drew."""
        p = self.run.player
        if not p.is_app() or p.cart_error is not None or self.run.app_window_canvas or self.run.barless \
                or self.run.whole \
                or not self.wm.top_is_player() or self.bar_layer.tool_band() is None:
            return False
        self.bar_layer.draw_status_strip("tool")
        return True

    def tool_bar_tap(self, px, py, sx=None, sy=None):
        """Route a running-TOOL tap (px, py in GAME coords, (sx, sy) on the
        system canvas) to the minimal bar: the bar's back exits the tool, the
        Moy tile opens the system menu, the clock its calendar. Returns True
        iff the bar consumed the tap (so the tool underneath doesn't also act
        on it). Reuses handle_bar_tap("tool") -- owner is None for "tool", so
        a non-button tap falls through to the tool. The compact band
        (`BarLayer.tool_band`) is on the system canvas, so it takes (sx, sy)."""
        if sx is not None and self.bar_layer.tool_band() is not None:
            px, py = sx, sy
        return self.bar_layer.handle_bar_tap("tool", px, py)

    def open_workspace(self, cart=None, plan=None, chooser=None, playtest=False):
        # Build a fresh Project for `cart` (default: the launcher selection) + start it,
        # shared by open() [RUN, from a launcher tap, uses the launcher selection] and
        # open_in_editor() [EDIT, from the project-picker, which passes the PICKED cart
        # and `playtest`: the author's run, Player.start].
        # Leaves the cart STARTED so PLAY can run it and the editors have live data.
        # Returns True iff the workspace opened; False leaves ws.cart None with
        # cart_error set (see the rehydrate guard below).
        # Deferred pmem (#66): persist the OUTGOING project's unsaved cells before
        # the fresh Project replaces it -- a re-open otherwise reloads pmem.bin
        # over progress that only ever reached RAM.
        _old = self.run.project
        _pm = _old.pmem_held() if _old is not None else None
        if _pm is not None:
            try:
                _pm.flush()
            except Exception:  # noqa: BLE001
                pass
        # A workspace swap is an exit path too (#111): what the Editor's tab
        # holds is written before its parts are dropped below, into the cart
        # the Editor has open, whichever run is in front. `put_by` leaves no
        # tab, so the new project's landing one (EditorApp.open -> set_tab)
        # commits nothing of the old.
        _editor_app = self._editor_app
        if _editor_app is not None and _editor_app.project is not None:
            _editor_app.put_by()
        if cart is None:
            cart = self.launcher.selected()
        # INVARIANT: a workspace only ever opens a REAL cart. The "+ New" pseudo card
        # is dispatched to new_cart_and_edit (launch_selected), never run -- but guard
        # the RUN/EDIT path anyway so a stray open() on it resolves to the first real
        # cart instead of crashing on a non-cart (path/cfg-less) tile.
        if cart is None or cart.get("path") is None:
            cart = next((c for c in self.launcher.items if c.get("path")), cart)
        # A fresh workspace for the cart being opened: the one going home left
        # (`go_home`'s), where no cart has been opened in it since and the
        # Editor does not hold it, else a new one. A game with a change the
        # store refused has the one that holds it (`EditorApp.held`).
        held = (_editor_app.held(cart) if _editor_app is not None and cart is not None
                and not cart.get("opened") else None)
        if held is not None:
            self.run.project, cart = held, held.cart
        elif _old is None or _old.cart is not None or (
                _editor_app is not None and _editor_app.project is _old):
            self.run.project = Project(self)
        prev = self.run.fat_cart
        if prev is not None and prev is not cart:
            self.carts.reslim(prev)            # at most ~one fat cart stays live (#66), and
                                               # one whose last change the store refused
        self.carts.rehydrate(cart)
        # FAIL CLOSED (#66): a cart whose SOURCE did not come back is not
        # openable, and the refusal belongs here -- everything below assumes
        # cart["src"], so a slim dict that got this far reached Player.start and
        # died on a KeyError two frames later, leaving ws.cart on the half-loaded
        # dict. rehydrate() leaves a cart slim when the store said no: a missing
        # folder, or (the case this was written from) a heap with no block big
        # enough for the source. The kid gets the panel a crashing cart gets --
        # open()/play() run() straight to it -- and the launcher stays usable.
        if cart is None or "src" not in cart:
            self.run.fat_cart = None
            self.run.player.release_world()    # the outgoing run's world is dead too,
                                           # and this is the heap that had no room
            self.cart_error = ("Couldn't open %.24s. Try again."
                               % ((cart or {}).get("title") or "that cart"))
            self.run.player.crash_line = None
            return False
        self.run.fat_cart = cart
        self.cart = cart
        if _editor_app is not None:
            _editor_app.reopened(self.run.project)
        if held is None:
            self.run.project.config = dict(self.cart["cfg"])
        cards = self._cards_layer
        if cards is not None:
            cards.reset()             # no file list or dialog carried to the new cart
        self.drop_tab_editors()
        self.code_file = None         # a new cart opens on ITS main file, never on
                                      # the name the last one was left showing
        self.code_err = None          # ...and with none of the last one's error:
        self.code_err_row = None      # its mark, its See why popover and the stop
        self.crash_popup = None       # card its run left go with that run
        self.pause.dismiss()
        self.cart_error = None
        # The sheet, the map, the flags, the scenes and the pmem are built at
        # their first read: a run in C reads its own from the cart's folder
        # (ProjectStore.defer_world), and a Python run's namespace or the
        # Editor's tabs build them through self.run.project.
        if held is None:
            self.run.project.defer_sheet()
            self.run.project.defer_world()
            self.run.project.images = self.cart.get("images") or {}   # paint-image assets (#63)
        self.run.textmode = False     # a fresh cart is a game until textmode(True)
        self.input.cart_quit = False  # clear any prior cart's quit() flag so it can't
                                      # immediately pop the freshly opened cart (make_api)
        self.menu_view = "cards"
        self.start(plan=plan, chooser=chooser, playtest=playtest)
        # First Steps, and Cart Explorer's distinct carts: keyed by the
        # cart's path or title, the identity the launcher uses.
        self.ach.played(self.cart.get("path") or self.cart.get("title"))
        return True

    def drop_tab_editors(self):
        """Every Editor tab's editor let go: the next one is built over the
        cart the Editor has open then (`EditorApp.build_tab`)."""
        self.editor = self.paint = None
        for name in ("map_ui", "scene_ui", "music_ui", "block_ui"):
            ui = self.built(name)       # one never built is fresh already
            if ui is not None:
                ui.reset()

    def app_context(self, app_id, needs=(), prefs_ns=None, run=False, kind=None,
                    owner=0):
        """Build the narrowed shell interface for one system app
        (docs/app_api_v1.md, runtime/shell/app_context.py).

        `needs` is the app class's own `NEEDS` tuple, and `AppContext` attaches
        ONLY those roles -- so an app reaching for something it did not declare
        raises here rather than growing an invisible dependency. That filter is
        the whole point: Phase 7's `make_system_api(ctx, cart)` is this same
        call with a cart's manifest permissions in place of a class constant,
        its grant a RUN grant (`run`) scoped to its files `kind`; a
        service's names its pid as the grant's `owner`. A system app's grant
        is the shell's (`shell_grants`): what it asks of the nav role is
        never gated (runtime/system/front.py)."""
        ctx = AppContext(self, app_id, needs, prefs_ns, run, kind, owner)
        if not run:
            self.shell_grants.add(ctx.grant)
        return ctx

    # -- the app bar contract: a HOST GUARANTEE, not a per-app ritual ---------
    #
    # On the fullscreen tiers a registered app shows the minimal exitable bar
    # (Moy, back, title and status, spec shell_ux_v1.md Section 9), the "app"
    # strip: the "tool" strip's drawing, on the SYSTEM canvas the app draws on
    # (bar_layer.zone_is_game). An app that drew or routed its own bar and
    # forgot either half became UNEXITABLE, silently, on device only.
    # The router already knows it is drawing a registered app, so it owns the
    # contract: frame()'s draw walk paints the strip AFTER the app's draw()
    # (chrome over content) and handle_pointer's walk routes the band BEFORE the
    # app's handle_pointer(). An app registered in future gets both for free,
    # including one that never heard of the bar -- pinned BEHAVIOURALLY (not by a
    # call-site count) in tests/test_app_api.py: a stub app that draws no strip
    # and routes no bar tap must still show the strip's pixels and still exit on
    # its back, and so must all seven shipped apps, parametrized.
    #
    # SCOPE, deliberately narrow: this owns the "app" strip for REGISTERED APPS
    # ONLY. The other strip kinds -- "menu" (the Editor surfaces), "settings",
    # "home"/"projects" (launcher_layer), "desk" (wm_windowed), "tool" (a running
    # TOOL CART's bar, draw_tool_bar above) and "desktop" (the running cart's
    # crash chrome) -- stay with their surfaces. Collapsing the kinds would pick one and
    # silently break the way back on the rest.
    def _app_bar_route(self, app, px, py):
        """Route a click at (px, py) against registered `app`'s bar band.

        Returns None when the tap is off the bar (the app sees it as usual),
        True when the bar consumed it, and False when it did not -- the band
        belongs to the bar either way, so a miss inside it is swallowed rather
        than handed down, which is what each app's `return bool(...)` did.
        The band is the bar's own rects (`bar_layer.bar_rects("app")`), never
        the app's layout."""
        if not self.bar_layer.bar_at("app", px, py):
            return None
        return bool(self.bar_layer.handle_bar_tap("app", px, py))

    def surface_of(self, kind):
        """The surface process `kind` presents, which its keys reach: the
        Editor's layer for "menu", the home for None (the desk itself), the
        content layer registered under it otherwise (None for none)."""
        if kind == "menu":
            return self.editor_layer()
        if kind is None:
            return self._content_layers["launcher"]
        return self.layer_of(kind)

    def app_has_page(self, kind):
        """Whether surface `kind` has a view of its own open, which its back
        steps out of (`InputPolicy.has_page`): a desk window shows the back
        chevron in its title strip then."""
        s = self.surface_of(kind)
        return s is not None and self.input_policy.has_page(s)

    def leave_surface(self, kind):
        """Surface `kind` is being left, by any route -- home, back, the
        window's X, a jump to another app, the hand-off to an update: its
        `close()` writes what it holds (docs/app_api_v1.md), change-gated.
        The Editor's is `EditorApp.close` (its tab, or the theme mode's
        icons). A change to the look still settling (Appearance's, a theme
        mode's) is written with it."""
        if kind == "menu":
            self.editor_app.close()
        else:
            s = self.surface_of(kind)
            if s is not None:
                s.close()
        self.look.commit()

    def leave_every_surface(self):
        """Every surface that can hold an edit is left (`leave_surface`): each
        registered app, Settings (a Name still typed, its radio lease), the
        task manager (its page's visit), the run (a cart app's editor handles) and the Editor where it holds the
        run's project or the theme's icons, and the update screen (what it
        started dropped, the radio let go). Going home and the hand-off to an
        update take it; each `close()` is change-gated, so a surface with
        nothing pending costs nothing."""
        for app in self.app_layers:
            self.leave_surface(app.id)
        if self._update_ui is not None:
            self.leave_surface("update")
        if self._settings_layer is not None:
            self.leave_surface(self.SETTINGS)
        if self._tasks_layer is not None:
            self.leave_surface(self.TASKS)
        self.leave_surface("desktop")
        ed = self._editor_app
        if ed is not None and (self.text.editing_theme or ed.project is not None):
            self.leave_surface("menu")

    def unsaved(self):
        """Whether any surface holds an edit that waits for its save."""
        if self.history.edit_ms is not None:
            return True
        for app in self.app_layers:
            if app.unsaved():
                return True
        for ed in self.run.player.editors:
            if ed.dirty():
                return True
        for p in self.procs.list:
            for ed in p.player.editors:
                if ed.dirty():
                    return True
        return False

    def keep_everything(self):
        """Every surface that can hold an edit writes it now and stays as it is
        (`Layer.keep`), and so do the look, a Name still typed, the
        launches' rows and the settings a write-behind holds: the titles of those whose storage
        refused, [] when nothing is at risk. A save a stopped game left on its
        way is waited for."""
        left = []
        ed = self._editor_app
        held = [(self.spine.app_title(app.id) or app.id, app.keep) for app in self.app_layers]
        held.append((self.procs.title_of("desktop"), self.run.player.flush_editors))
        held.extend((p.title(), p.player.flush_editors) for p in self.procs.list)
        if ed is not None and (ed.theme is not None or ed.project is not None or ed.waiting
                               or ed.theme_left is not None):
            held.append(("Editor", lambda: all((ed.keep(), ed.save_waiting()))))
        for title, keep in held:
            try:
                kept = keep()
            except Exception as exc:  # noqa: BLE001 -- one surface's fault costs the others nothing
                print("Moybyte save failed: %s: %s" % (title, exc))
                kept = False
            if not kept:
                left.append(title)
        try:
            if self._settings_layer is not None:
                self._settings_layer.commit_name()
            look = self.look.commit()
            self.carts.flush_recent()
            kept = self.prefs.write_now()
            if not self.app_prefs.flush() or not kept or look is False:
                left.append("Settings")
        except Exception as exc:  # noqa: BLE001
            print("Moybyte save failed: the settings: %s" % (exc,))
            left.append("Settings")
        if self.carts_store is not None:
            self.carts_store.saves_wait()
        return left

    def go_away(self, then, no=None):
        """THE ONE WAY THE CONSOLE GOES AWAY: `then()` restarts it, and
        everything unsaved is on its storage first. Where something is not,
        it asks: `then()` on Restart, `no()` on every other answer. True when
        it went."""
        left = self.keep_everything()
        if left:
            self.confirm.ask_close("Can't save " + " and ".join(left),
                                   "Restarting now loses the last change.", then, "restart", no=no)
            return False
        then()
        return True

    def open(self, cart=None, plan=None, chooser=None, caller=None, counted=False):
        # RUN landing (spec shell_ux_v1.md Section 2): build the workspace + run the
        # cart (`cart`, else the home's selected one) on the desktop, recording the
        # launcher home as the caller so QUIT pops home, or `caller`, the app
        # whose file the run opens (Files); `counted`, a launch the record has
        # already (Pace._again). Open to the desktop even if
        # the cart failed to start: frame() shows the error panel there so the kid
        # isn't stranded (a silent stay-on-launcher would be a dead end on the
        # device). Authoring is a separate app (the Editor), reached through the
        # home's Make tab or CHANGE, not a tap-mode on the played tabs.
        if self.usb_drive_refuses():
            return
        # One collect as a launch begins, off the play path as a run's end
        # is (Player.release_world): what the shell and the run keep from it
        # (the play record, the run's world and hosts, the bar's and the
        # window's answers for it) is then made at the foot of the gc heap's
        # free space, not wherever the desk's garbage had brought first fit,
        # where it splits the largest free run for as long as it lives
        # (native/moy_kernel/memory_lifetimes_2026-12.md, section 7). A desk
        # nobody touched for a moment has had it already.
        self.heap_tidy()
        self.close_popover()           # the run is not drawn under a bar popover
        selected = cart if cart is not None else self.launcher.selected()
        if not counted and not _uses.used(selected):
            self.carts.note_recent(selected)   # every launcher-tap run counts
        self.search_typing = False     # a RUN always ends any in-progress query typing
        # SYSTEM APPS (docs/app_api_v1.md): a cartridge identity backed by a
        # responsive system process. Deliberately NOT the Player: the Player is
        # the fixed 320x240 contract, while an app reflows to a P4/web window.
        _app = self.spine.app_of(selected)
        if _app is not None:
            self.spine.open_app(_app, selected)
            return
        if (selected or {}).get("runtime") == "web":
            # The browser console add-on (runtime/carts/web_addon.py): opening
            # it is turning it on, and its screen is the console's own.
            self.web.open_addon()
            return
        if not (selected or {}).get("broken") and _uses.use(self, selected):
            return                      # a wallpaper or a theme: put on, never run
        if (selected or {}).get("broken"):
            # A cart whose manifest will not parse cannot be RUN -- it has no
            # main, no fps and no permissions. A tap opens it where it can be
            # fixed instead (step 5 of docs/theme_and_shell_2026-11.md §10): the
            # Editor's Config tab, which shows the break and offers the file.
            self.open_in_editor(selected)
            return
        # A cart that arrived as files is asked for its permissions first
        # (app_perms.asks_first): Open records them and opens it again. The
        # question's callback and its arguments are made only when it asks,
        # so a launch boxes none of open's locals.
        if self.notices.asks(selected) and self.notices.ask_first(
                selected, self.open, selected, plan, chooser, caller):
            return
        # A module that asks for a start of its own (run/game_boot.py): what
        # that closes is asked first, once a console what it is.
        if (selected or {}).get("start") and _game_boot.asks_first(
                self, selected, self.open, selected, plan, chooser, caller):
            return
        # Several games at once (runtime/shell/procs.py): the front one joins
        # the running set, a game already running comes forward, or the
        # admission names what to close.
        if not self.procs.launch(selected):
            return
        # The run's route is HOME (the launcher is its caller): what lets the
        # kernel stop the VM for it (docs/history/kernel_cartpath_2026-10.md 5.1).
        self.home_launch = True
        self.launch_caller = caller
        self.run.player.declined = False
        try:
            self.open_workspace(selected, plan=plan, chooser=chooser)
        finally:
            self.home_launch = False
            self.launch_caller = None
        if self.run.player.declined:
            self.run.player.declined = False      # the shell asked first (ask_stop_music)
            if self.run.player.aside_holds:
                self.run.player.aside_holds = False
                if self.procs.make_room(selected):
                    self.open(selected, plan, chooser, caller, counted=True)
            return
        self.spine.play(caller or self.launcher_layer)   # activate desktop, record caller

    def run_script(self, kind, name, again=None):
        """RUN a SCRIPT: a bare `.py`/`.lua` file in the vault, which is a cart
        with NO FOLDER (step 6 of docs/theme_and_shell_2026-11.md §10).

        The file is read through the store, wrapped in a manifest synthesized
        HERE and written nowhere -- no folder is created, nothing is saved --
        and started down the ordinary Player path. `type: "script"` is
        tool-shaped (`player.BAR_TYPES`): one unpaced tick per loop frame, the
        minimal bar's X to leave. Its screen is `self.script_console`, and the
        SHELL keeps the pen: the console's draw becomes the run's `_draw` and
        its driver wraps the script's `_update`, so a script cannot paint over
        the prompt it is reading from, and a raise lands in the scrollback
        (there is no folder for crash-to-code to open).

        THE CAPABILITY GATE (#120) is that manifest and nothing more: `files`,
        `prefs`, `console`. `carts` is ungrantable to any cart at all (no
        permission maps to it, `moy_app.perms()`) and the network is gated on a `network`
        permission this manifest does not carry, so a script naming either has
        no such NAME -- and the console says which one it wanted.

        ASKED FIRST (`app_perms.script_own`), whoever runs it: a script the
        person neither typed in Notes nor said yes to, byte for byte. An app
        may write a script and run it from its editor handle, and Python
        reaches what the app may not. The yes is kept for the bytes read
        here; the run after it (`again()`, else this) reads the file anew and
        runs what it read, or asks again.

        `(True, "")` when the script is running; `(False, why)` -- a kid-facing
        line, "" while the question is up -- when there was nothing to run."""
        store = self.carts_store
        src = None
        if store is not None and self.store.ready():
            try:
                src = self.store.call(
                    lambda: store.load_file(kind, name, self.carts_root))
            except Exception as exc:  # noqa: BLE001 -- a bad card is not a crash
                print("Moybyte script read failed:", exc)
        if src is None:
            return (False, "CAN'T READ IT")
        # The editor MODE table (text_modes.py) says a vault file is a program
        # and which tier runs it.
        import text_modes
        runtime = text_modes.script_runtime(name)
        if not runtime:
            return (False, "NOT A SCRIPT")
        title = str(name)
        if not _app_perms.script_own(self, kind, name, src):
            def yes():
                _app_perms.script_known(self, kind, name, src)
                again() if again is not None else self.run_script(kind, name)
            self.confirm.offer("Run %s?" % title, _app_perms.SCRIPT_ROWS[runtime], yes, "run")
            return (False, "")
        cut = title.rfind(".")
        cart = {"title": title[:cut] if cut > 0 else title,
                # Its app id (consent, grant, prefs, crash strikes) is its
                # file's, in a namespace of scripts' own: a title slug never
                # holds a ":" and an id is `ns.name`, so a script titled like
                # a cart never reads that cart's record.
                "id": SCRIPT_ID % (kind, name),
                # The FILE is the path: a script has no folder, and the loader
                # never opens this -- it is the run's identity, and what keeps
                # `open_workspace`'s pathless-cart guard from substituting a
                # real cart for it.
                "path": store.file_path(kind, name, self.carts_root),
                "type": SCRIPT_TYPE,
                "runtime": runtime,
                "permissions": ["files", "prefs", "console"],
                "src": src,
                "cfg": {},
                "version": 0}
        con = self.script_console
        con.start(cart["title"], runtime)
        caller = self.content_layer()
        if not self.open_workspace(cart):
            return (False, "CAN'T RUN IT")
        player = self.run.player
        if player.cart_error is not None:
            # The body did not survive its own exec. The console IS this run's
            # error surface, so the traceback goes there and the run continues
            # as a readable, exitable screen instead of an error panel over a
            # cart with nothing to edit.
            con.crash(player.cart_error)
            player.cart_error = None
            player.crash_line = None
        player.draw = con.draw
        player.update = con.driver(player.update)
        self.run.textmode = True       # a script TYPES (`AppFace.typing`)
        self.input.spend_key()         # the key that ran it types nothing
        self.spine.play(caller)
        return (True, "")

    def _restart_script(self):
        """Enter on the script console after its script ended: the run
        again, on a canvas with its draw state reset."""
        self.reset_canvas_state()
        self.start()

    def ask_run(self, handle):
        """RUN the script an editor handle holds (`EditorHandle.run`), as a
        deferred transition (`defer`): the asking cart is mid-frame, and its
        window is still to be drawn from the world the run replaces."""
        self._editor_run = handle
        self.defer(self._run_asked)

    def _run_asked(self):
        """Start the run `ask_run` parked: the script runs down Files' path
        (`run_script`), and its exit comes back into the cart that asked, on
        the same document (`_return_to_runner`). A refusal before the world
        changed is the handle's badge; one after it (the workspace would not
        open) goes straight back. Nothing runs when the asking run is over."""
        ed = self._editor_run
        self._editor_run = None
        if ed is None or ed not in self.run.player.editors:
            return
        back = (self.cart, ed.kind, ed.name(), ed.mode(), ed._where(),
                self.returns.caller())
        ok, why = self.run_script(ed.kind, ed.name(), lambda: self.ask_run(ed))
        if ok:
            self._script_return = back
        elif ed in self.run.player.editors:
            if why:
                ed._refuse(why)
        else:
            self._return_to_runner(back)

    def _return_to_runner(self, back):
        """Come back from a script an editor handle ran to the cart that ran
        it: that cart started again with the document parked as its request
        (what its `open_editor()` answers), the caret and the view's top line
        and column put back (`EditorHandle._put`), and the cart's own caller
        restored, so leaving it still lands where it would have (Files' shelf,
        the Config tab, home). A list the cart keeps on the document's row
        shows that row: a placed table opens on its current row."""
        cart, kind, name, mode, where, caller = back
        self._text_request = (kind, name, mode)
        if not self.open_workspace(cart):
            self._text_request = None
            self.spine._go_home_or_back()
            return
        self.spine.play(caller)
        for ed in self.run.player.editors:
            if ed.kind == kind and ed.name() == name:
                ed._put(where)

    def open_image(self, name, kind=None, cart=None):
        """Open a PICTURE in Paint -- the ONE image door, taken by the Files
        router and by the Config tab's Files alike (#108).

        `cart` names a project whose OWN image this is (`images/<name>.moyimg`,
        or its `cover.png`): Paint then reads and writes it on that project's
        kind, in place, so an edited cover is the cover. Without one it is a gallery drawing. False
        when this build carries no Paint app, which each door reports on its
        own status line -- but a picture is never REFUSED for its shape: one
        Paint cannot edit opens read-only rather than not at all."""
        app = self._apps_by_id.get("artwork")
        if app is None:
            return False
        into_project = None
        if cart is not None:
            path = (cart or {}).get("path")
            if not path:
                return False
            kind = self.carts_store.project_kind(path)
            if self.run.project is not None and self.run.project.cart is cart:
                into_project = cart      # opened FROM this project's Editor
        self.artwork.open_named(name, kind)
        if not self.spine.open_app(app):
            return False
        # Leaving Paint comes back to the Config tab THROUGH the loader, the
        # same contract a project TEXT file has: the folder is re-read, so an
        # edited cover is the cover the shelf shows.
        self._project_return = into_project
        return True

    def open_in_editor(self, cart=None, read_only=None):
        """Open `cart` (default: the launcher selection) in the Editor,
        landing on Config (spec Section 6). The cart is started (ready for
        PLAY) but not shown; the Editor owns its screen until PLAY runs it.
        Fullscreen where the board has no desk; in a window of its own where
        it has one -- opened from the console-mode home, console mode gives
        way to the desk first (owner, 2026-10-20), and closing that window
        gives the glass back to the home (`editor_closed`, R5-05); opened
        from the desk's Projects full screen, the Editor takes its screen
        and its back gives it back (`WindowedWM.hand_screen`). A cart
        that arrived as files is asked first (`Notices.ask_first`), as its
        launch is: the Editor starts it. `read_only`: the project writes
        nothing and an edit is taken back (`ProjectStore.read_only`); None,
        every door's default, is `looks_inside`'s answer."""
        if cart is None:
            cart = self.launcher.selected()
        cart = self.carts.one(cart)
        if read_only is None:
            read_only = self.looks_inside(cart)
        if open_guard.refuse(self, cart):
            return                      # the page this console serves is editing it
        if self.notices.ask_first(cart, lambda: self.open_in_editor(cart, read_only)):
            return
        wm = self.wm
        back = None
        projects = wm.desk_open() and getattr(wm, "focus_key", None) == "projects"
        if wm.has_desk and wm.mode == "console" and self.home.shown():
            sel = self.launcher.selected()
            back = (self.launcher.tab, sel.get("path") if sel else None)
            self.home.open_desk()
        self._editor_from = None
        if not self.open_workspace(cart, playtest=True):
            # No source, nothing to edit: land on the same error panel a crashed
            # cart lands on rather than opening the Editor over an empty project.
            self.spine.play(self.launcher_layer)
            return
        self.run.project.read_only = read_only
        self.editor_app.open(self.run.project)
        if projects:
            # A full-screen Projects hands its screen to the Editor (owner,
            # 2026-12-06): one screen, and the Editor's back brings it again.
            wm.hand_screen("projects", "menu", self.home.open_projects)
        if back is not None:
            self._editor_from = back + (frozenset(wm.window_kinds()),)

    def looks_inside(self, cart):
        """Whether the Editor opens `cart` read-only (`ProjectStore.read_only`):
        a cart whose manifest says so (`"moybyte": {"read_only": true}`, the
        shell's apps), not the user's own (`CartManager.is_own`: a copy
        never carries the flag), on a store that manages projects, whatever
        door opens it -- Look inside, See why after a crash, a project
        file's return (owner, 2026-12-20, #452). The games are there to be
        changed and carry no flag."""
        return (bool(getattr(self, "can_manage", True))
                and (cart or {}).get("read_only") is True
                and not self.carts.is_own(cart))

    def editor_closed(self):
        """The Editor's window closed (its X): an Editor the console-mode
        home handed to the desk (`open_in_editor`) gives the glass back to
        that home, on the tab and the card it was opened from -- unless a
        window the desk did not have then is open on it now (a playtest
        included), which keeps the kid on the desk (owner, 2026-10-20)."""
        mu = self._music_ui
        if mu is not None:
            mu.release_mic()
        back, self._editor_from = self._editor_from, None
        wm = self.wm
        if back is None or not wm.desk_open():
            return
        tab, path, kinds = back
        if not set(wm.window_kinds()) <= kinds:
            return
        self.home.open_library()
        self.home.set_home_tab(tab)
        lw = self.launcher
        lw.sel = place_of(lw.items, path, lw.sel)

    # The four builders moved VERBATIM onto Project (Stage 1, project.py); these stay
    # as one-line forwards so ws.build_sheet(cart)/... keep working (the wallpaper
    # runner calls ws.build_sheet(cart), _start calls _build_audio, and open()
    # calls all four -- all through self.run.project now).
    def build_sheet(self, cart=None):
        return self.run.project._build_sheet(cart)

    def build_tilemap(self, cart=None):
        return self.run.project._build_tilemap(cart)

    def build_flags(self, cart=None):
        return self.run.project._build_flags(cart)

    def build_scenes(self, cart=None):
        return self.run.project._build_scenes(cart)

    def build_audio(self):
        return self.run.project._build_audio()

    # -- frame + drawing -----------------------------------------------------

    def reset_canvas_state(self):
        # Reset the canvas's TIC-80 draw state (camera/clip/pal/palt, #11) if the
        # backend supports it. Guarded so a backend without draw state (a test stub,
        # or a recording canvas) is a no-op. reset_state() also flushes any pending
        # auto-batch (#63), so cart sprites land before the console overlays draw.
        # The probe is cached by canvas identity: a `getattr` that finds a
        # method allocates a bound method, and this runs every cart frame.
        cv = self.run.canvas
        if cv is not self._rs_cv:
            self._rs_cv = cv
            self._rs_fn = getattr(cv, "reset_state", None)
        rs = self._rs_fn
        if rs is not None:
            rs()

    def _draw_loading_toast(self):
        """#184: the deferred-transition acknowledgment (GAPS 51) -- the
        flat toast's page (`banner_ui.loading`), painted once on the frame between a tap
        and its heavy transition, which the panel retains through the load:
        the cart's kind as an icon and what opens ("Opening Star Catcher..."),
        over the middle of the card being opened on a handheld and in the
        middle of the bar on the desk, the one band no window covers."""
        cv = self.sys_canvas
        lay = self.layout
        desk = self.metric_class == _layout_base.DESK
        cart = self.launcher.selected() if self.home.shown() else None
        title = str((cart or {}).get("title") or "").strip()
        label = ("Opening %s\u2026" % title) if title else "Opening\u2026"
        kind = (cart or {}).get("type")
        kind = _LOADING_ICON.get("game" if kind and _cl.is_game(kind, cart.get("genre")) else kind, "play")
        h = (30 if desk else 20 * lay.fs)
        if desk:
            bx, by, bw, bh = lay.bars[0][1] if lay.bars else (0, 0, cv.w, lay.cy)
            rect = (bx, by + (bh - h) // 2, bw, h)
        else:
            r = None
            if self.home.shown():
                grid = self.launcher_layer.grid
                r = grid.tile_rect(getattr(grid, "sel", 0))
            cy = r[1] + r[3] // 2 if r is not None else lay.cy + lay.ch // 2
            rect = (8 * lay.fs, cy - h // 2, cv.w - 16 * lay.fs, h)
            strip = self.menu_ui.about._strip()
            if strip is not None:         # a load cannot be cancelled: no keys
                cv.rect(strip[0], strip[1], strip[2], strip[3], self.theme_colors["panel"])
        self._loading_rect = self.notices.paint_banner(_LOADING, rect, label, "", kind)

    def _disarm_fn(self):
        """The compositor's disarm_scale_fold, or None: probed once per
        compositor, because a getattr that finds a method is a bound-method
        allocation and this is asked on every frame an overlay paints over the
        game."""
        comp = self.comp
        if comp is not self._dsf_comp:
            self._dsf_comp = comp
            self._dsf_fn = getattr(comp, "disarm_scale_fold", None)
        return self._dsf_fn

    def _run_ground(self, sc):
        """The front game's frame starts on its last picture, the pointer
        and the FPS chip taken off a copy of it (one the game draws on in
        place loses each as the next is drawn, `_draw_cursor`, `_chip_off`)."""
        was, chip = self._ptr_in, self._chip_in
        if was is None and chip is None:
            sc.run_frame()
            if self._keys_in and not self.osk.shown:
                self._keys_in = False
                sc.run_unkey(self.osk.highest)
            return
        self._ptr_in = self._chip_in = None
        under, below = self._ptr_under, self._chip_under
        y, h = under.rows(was)
        y1, h1 = below.rows(chip)
        if h1:
            end = max(y + h, y1 + h1)
            y = min(y, y1) if h else y1
            h = end - y
        if sc.run_frame(y, h):
            if was is not None:
                under.copied(was, sc._buf)
                under.put_back(sc)
            if chip is not None:
                below.copied(chip, sc._buf)
                below.put_back(sc)
        elif chip is not None and not self.show_fps:
            self._chip_off(sc)

    def _chip_off(self, sc):
        """The FPS chip off the picture in `sc`'s buffer, the pointer drawn
        over it first."""
        self._ptr_under.put_back(sc)
        self._chip_under.put_back(sc)

    def _chip_on(self, sc, at):
        """The FPS chip is about to be drawn on the front game's own picture,
        as the pointer is: what lies under it is taken first (`at`, the buffer
        the game's frame began in)."""
        below = self._chip_under
        if sc._buf is at:
            self._chip_off(sc)
        else:
            below.forget(sc)                    # the game painted it whole
            self._ptr_under.forget(sc)
        b = self.perf_ui.box()
        below.keep(sc, b[0], b[1], b[2], b[3])
        self._chip_in = sc._buf

    def keep_picture(self, to=None):
        """The front game leaves the glass it draws on for another screen:
        its last picture, where its next frame adds to it. One kept already
        stays: the page of another screen is on the glass by then. `to`: the
        canvas the next run draws on, which may be this one's, off the glass."""
        sc = self.sys_canvas
        run = self.run
        cv = run.canvas
        lost = getattr(sc, "keeps_ground", False) if cv is sc else to is cv
        if lost and run.picture is None and run.player.on_ground() and cv.run_adds():
            if cv is sc:
                self._run_ground(sc)
                self._chip_off(sc)
                if self._keys_in:
                    sc.run_unkey(self.osk.highest)
            run.picture = cv.run_keep()
        if to is cv and cv is not sc:
            sc.unlend(cv)

    def _over_run(self, player, at, keys=False):
        """The console is about to draw over the front game's own frame: from
        here this canvas is a copy of it, unless the game's next frame paints
        it all again, as it is taken to under the on-screen keyboard (`keys`)
        where its last ones did. A compiled game's frame is written there
        first, and the pointer comes off the picture where the game did not
        leave it (`at`, the buffer its frame began in)."""
        cf = self.run.cart_frame
        if cf is not None:
            cf.settle()
        sc = self.sys_canvas
        under = self._ptr_under
        if sc._buf is at:
            under.put_back(sc)
            if self._chip_in is None:
                self._chip_under.put_back(sc)
        sc.run_over(cf is None and player.covers_next(), keys)
        if keys:
            self._keys_in = True
        under.forget(sc)

    def _keys_apart(self, sc):
        """The on-screen keyboard over the front game's own picture goes to
        the glass from its own pixels (`Osk.strip`), where the panel takes
        them and nothing else is drawn over the game this frame."""
        foot = getattr(self.comp, "run_foot", None)
        p = self.pointer
        if (foot is None or self.run.cart_frame is not None or self.show_fps or self.perf_hud
                or p is not None and p.visible or self.deferred and self.toast_owed()):
            return False
        face = self.osk.strip(sc)
        if face is None:
            return False
        foot(face._buf, self.osk.rect[1], self.osk.moved)
        return True

    def _flush_batches(self):
        # Draw any sprites still pending in a canvas's auto-batch (Fold 1, #63) before
        # the frame is composited / flushed to the panel, so nothing queued by the last
        # spr() in a cart's _draw() (or the chrome) is left unpainted. Guarded + covers
        # both the game and system canvas -- one probe when they are the same object
        # (the 320x240 device case; #75: no per-frame tuple, no duplicate probe).
        # Both probes cached by canvas identity (a found method is a bound-method
        # allocation per probe, and this runs every painted frame).
        cv = self.run.canvas
        if cv is not self._fb_cv:
            self._fb_cv = cv
            self._fb_cv_fn = getattr(cv, "flush_batch", None)
        fb = self._fb_cv_fn
        if fb is not None:
            fb()
        sc = self.sys_canvas
        if sc is not cv:
            if sc is not self._fb_sc:
                self._fb_sc = sc
                self._fb_sc_fn = getattr(sc, "flush_batch", None)
            fb = self._fb_sc_fn
            if fb is not None:
                fb()

    # -- two-domain composite + viewport coords (#39) ------------------------
    #
    # The viewport composite moved to FullscreenStackWM (Stage 6, wm.py); these stay as
    # the tested ws. entry points -- ws.game_xy is called from many surfaces (layers/
    # cards/code/paint + the Player), ws._viewport from tests, ws._composite_game from
    # frame(). Thin forwards to the one ws.wm.

    def _viewport(self):
        return self.wm.viewport()

    @property
    def game_view(self):
        """The running cart's declared logical viewport (the additive
        `view(w, h)` cart verb): a centered (sx, sy, w, h) source rect of the
        game canvas, or None for the full canvas. The fullscreen composite
        scales the VIEW to the surface instead of the container -- celeste's
        128x128 cart canvas (SPEC.md 3.1) concedes 8 rows via view(128, 120)
        and fills a 4:3 screen's height (2x on the handheld, 5x on the P4)
        instead of letterboxing the square -- and game_xy maps taps back
        through it. The declaration is the run's (`Run.view`), which the
        verb sets and Player.start clears."""
        run = self.run
        v = run.view
        if not v:
            return None
        gc = run.canvas
        w = min(int(v[0]), gc.w)
        h = min(int(v[1]), gc.h)
        if w <= 0 or h <= 0 or (w == gc.w and h == gc.h):
            return None
        return ((gc.w - w) // 2, (gc.h - h) // 2, w, h)

    def game_xy(self, px, py, out=None):
        return self.wm.game_xy(px, py, out)

    def _composite_game(self):
        # A compiled cart's frame still in its own memory is shown from there
        # when the WM can; otherwise it lands in the game canvas and the
        # composite reads it as ever.
        cf = self.run.cart_frame
        if cf is not None:
            view = cf.take()
            if view is not None:
                if self.wm.present_frame(cf, view):
                    if self._probe_ground:
                        self.sys_canvas.run_shell()     # it is in no buffer
                    return None
                # A game's own picture keeps no chip: this frame goes without
                # it, and the next ones are written before it (`_over_run`).
                cf.rides = False
                gc = self.run.canvas
                cf.settle(None if self._probe_ground and gc is self.sys_canvas else gc)
            cf.nrects = 0
        return self.wm.composite_game()

    def patch_cart_frame(self, x, y, w, h):
        """Before painting an OPAQUE rect on the game canvas over a compiled
        cart's frame -- the FPS chip, the perf HUD line: the flush takes that
        rect from the canvas and the rest from the frame, so the frame need
        not be written first. A rect the frame cannot take settles it."""
        cf = self.run.cart_frame
        if cf is not None and not cf.patch(x, y, w, h):
            cf.settle(self.run.canvas)

    def settle_cart_frame(self):
        """Before anything draws on the game canvas over a compiled cart's
        frame: put the frame there first, the bytes its blit would have
        written."""
        cf = self.run.cart_frame
        if cf is not None:
            cf.settle()

    # -- per-run cart canvas (SPEC.md 1/3.1) ---------------------------------
    #
    # Binding and releasing the run's canvas are console_canvas's; the window
    # size stays here, read on every frame of a window-bound app cart.

    def app_window_size(self):
        """(w, h) of a window-bound app cart's content: its window's content
        rect, which its canvas holds from the top left."""
        return self.wm.app_window_content()

    # -- redraw-on-change (#44 step 1) ---------------------------------------

    def request_frame(self):
        """Ask for one more frame from WITHIN a draw (#113: a coasting fling).
        mark_dirty() would be lost here -- the gate clears the dirty flag right after
        the draw -- so this sets a flag consumed AFTER that clear (the
        covers.take_deferred pattern)."""
        self.frame_requested = True

    def app(self, app_id):
        """The registered system app `app_id` (app_decls.APPS), built at its
        first ask (`Spine.built`), or None."""
        app = self._apps_by_id.get(app_id)
        return None if app is None else self.spine.built(app)

    def registered_app(self, app_id):
        """The registered system app `app_id` as it stands, nothing built:
        its `AppSlot` until it first runs; None for none."""
        return self._apps_by_id.get(app_id)

    def mark_dirty(self):
        """Request a redraw on the next frame(). Called whenever a visible change
        could have happened (input that mutates state, scrolls, edits, screen/menu
        switches, selection moves). Cheap + idempotent -- the actual draw is
        coalesced to one in frame()."""
        self.frame_state.dirty = True

    def ptr_state(self):
        """The pointer state that affects what's drawn: position, visibility, the
        held/click flags. A change here (cursor moved, auto-hid, tapped, drag) means
        the picture differs, so frame() must repaint. None when there's no pointer.
        Where the compositor's plane carries the cursor, whether it shows is
        none of the picture's, and its place is only while it is held: a held
        pointer moves what it holds (a window's strip, a stroke, a scroll), a
        hover moves the plane alone."""
        p = self.pointer
        if p is None:
            return None
        if self._plane is not None:
            if not p.down:
                return (0, 0, False, False, bool(p.click))
            return (p.x, p.y, False, True, bool(p.click))
        return (p.x, p.y, bool(p.visible), bool(p.down), bool(p.click))

    def cursor_drawn(self):
        """Whether this frame's picture holds a cursor the console draws: a
        visible pointer, where no compositor plane carries it."""
        return self._plane is None and bool(getattr(self.pointer, "visible", False))

    def has_plane(self):
        """Whether a compositor plane lies over the desk the glass's canvas
        covers, so the console repaints nothing for what the plane carries."""
        return self._plane is not None

    def animating(self, dt, pages=True, docked=True):
        """True when SOMETHING on screen changes every frame on its own, so the UI
        must keep redrawing even without input (`pages` False: but a verbs
        page moving on its own, which changes nothing outside its content --
        the windowed WM's word for a frame whose only change is a window's;
        `docked` False: but a game docked in a window's slot, which draws in
        its own window over it -- the desk Editor's word for its Run slot):
          - a running cart (games animate -> unchanged full-redraw behaviour),
          - a live wallpaper on the home/settings backdrop (its _update advances it),
          - the achievement toast / Konami confetti / Easter-egg popup while active.
        A static launcher/editor/menu with a still wallpaper hits none of these."""
        # The boot logo animates the frame loop until it expires (frame() clears it),
        # so it keeps painting + flushing for its whole hold without any input.
        if self.splash_until is not None:
            return True
        # Stage 6d: the animation gates ask the WM stack top (the source of truth), not
        # the `screen` projection string -- same answers, hoisted once per call.
        kind = self.wm.top_kind()
        # A running cart on the desktop draws every frame, unless it crashed (the
        # error panel is static) or its run is held (the pause menu's card is
        # drawn on a change, over the frozen frame; a hidden window, the desk
        # Editor's paused Run slot). An app on the verbs, drawn on change,
        # changes its own content alone, as a verbs page does (`pages`).
        player = self.run.player
        # (The Player's own fields: ws.run.player.update/_draw are property forwards to
        # exactly these.) An app on the verbs draws on change.
        if kind == "desktop" and player.cart_error is None and not self.pause.open \
                and not player.pace.paused and (docked or not self.wm.docked("desktop")) and (
                    player.update is not None or player.draw is not None) \
                and (pages or not player.face.on_change) and player.face.animates():
            return True
        # Windowed WM (#73): a running cart's WINDOW keeps animating even when
        # another window sits above it on the stack (Settings over a game, the
        # editor beside a playtest). Called, never looked up: a getattr of a
        # method makes a bound method each frame.
        if self.wm.keeps_animating(dt, pages, docked):
            return True
        # A music-editor preview must keep ticking the mixer + redrawing the PLAY/STOP
        # button (and clearing the flag when the effect ends) without input (#50).
        if kind == "menu" and getattr(self._music_ui, "music_preview", None) is not None \
                and (self.menu_view == "music"
                     or (self.built_editor_desk is not None
                         and self.built_editor_desk.key == "sound")):
            return True
        # A live wallpaper animates the desk's backdrop and a surface's that
        # shows it (the home's, Settings').
        top = self._content_layers.get(kind)
        if (kind == "desk" or (top is not None and top.ON_WALLPAPER)) \
                and self.wallpaper.is_animating(dt):
            return True
        # A surface that follows an async state draws again when it moved
        # (`Layer.moved`): Settings' Bluetooth scan, System log and USB drive,
        # the task manager's rows. A static wallpaper would otherwise close the
        # redraw gate after the first frame and hide what moved. Only where
        # the glass shows it: a minimised or covered window is not drawn, so
        # the frame it owes would never come and the gate would never close.
        if top is not None and top.moved() and self.wm.glass_shows(kind):
            return True
        # A verbs page the last painted frame drew coasts on a fling or eases
        # on a glide (`api_moving`): its next frame is due with nothing dirty.
        if pages and self.ui_moving:
            return True
        # (Theme and wallpaper's monitor shows a COMPUTED still on every tier,
        # so it needs no live-wallpaper redraw exception -- the gate closes
        # like any static UI and the web view idles at ~0 KB/s there.)
        # A firmware install (#53) advances a chunk per frame; "done" runs a short
        # reboot countdown; "checking"/"downloading" (Phase 3) step the online flow.
        # All must keep redrawing so progress animates and the work proceeds without
        # input -- and the C6 radio flow (#7/#58) pumps from the same draw, so its
        # working phases join the list (its confirm/uptodate phases wait on input
        # like everything else and are deliberately absent: the first on-glass run
        # of the flow stalled at "downloading" forever because the gate closed).
        if kind == "update" and self.update_ui._upd_phase in (
                "install", "done", "checking", "downloading",
                "c6_checking", "c6_downloading", "c6_flashing", "c6_done") or (
                kind == "update" and self.update_ui.moved()):
            return True
        # The unlock banner redraws while it is up: a plain int read (#209
        # landing B) the unlock wrote at its event, so this gate never calls
        # into the achievements.
        now = _ticks_ms()
        if self.toast_until and _ticks_diff(self.toast_until, now) > 0:
            return True
        # A notice is still, and so is a notification's banner: its show, its
        # change and its withdrawal mark the frame dirty (`Notices.notice`,
        # `_note_shown`), so the gate opens for the one frame that takes it
        # down once its time is up.
        if self.notice_up is not None and not self.notices.notice_active(now):
            return True
        return _NOTES.banner is not None and _NOTES.up(now) is None

    def _needs_redraw(self, dt):
        """Decide whether frame() must repaint+flush this frame. True when something
        marked the UI dirty, an animation source is live, or the pointer state the
        last frame drew has changed (cursor move/hide, tap, drag) -- or the
        kernel drew a frame of its own since this console last painted, which
        reads as dirty for as many frames as the backend retains, so no buffer
        keeps the kernel's picture."""
        if self.pause_hint:
            self.notices.tell_pause()
        if self.toast_until or self.notices.badges:
            self.notices.badge_step()
        k = _glass.kernel_epoch()
        m = _mem.epoch()
        if k != self._kepoch or m != self._mepoch:
            if m != self._mepoch:
                self.wm.caches_moved()
            self._kepoch = k
            self._mepoch = m
            self._kframes = max(1, getattr(self.bound_sys_canvas or self.run.canvas,
                                           "RETAINED_FRAMES", 1))
        self.wm.hold_caches()
        if self._kframes:
            self._kframes -= 1
            self.frame_state.dirty = True
            return True
        if self._damage_take():
            # The app ABI's damage flags (native/moy_app): an app's `all` or
            # `again`, folded into the one dirty flag here.
            self.frame_state.dirty = True
        g = _ITEMS.gen
        if g != self._status_seen:
            # A status item moved -- its process's `changed()` or `show()`, or
            # a compiled program's row from its own task -- with no input: the
            # bar's icon and an open menu's card show it.
            self._status_seen = g
            self.frame_state.dirty = True
        st = self.frame_state.icons & self.bar_layer.STATUS_DRAWN
        if st != self._icons_seen:
            # the battery went low or on its charger, or the Wi-Fi glyph's
            # state moved, with no input: the bar shows it
            self._icons_seen = st
            self.frame_state.dirty = True
        t = self.bar_layer.clock_text()
        if t is not self._clock_seen:
            # the minute turned, with no input: a frame draws the clocks on
            # the glass, and nothing marked changes with it (no window of the
            # desk); none where the glass shows none
            self._clock_seen = t
            day = self.bar_layer.today()
            if day is not self._day_seen:
                # a new day, or the clock set: pages say Today and Yesterday
                self._day_seen = day
                self.frame_state.dirty = True
            elif self.wm.shows_clock():
                self.clock_due = True
        if self.frame_state.dirty or self.clock_due:
            return True
        if self.wm.popover_owed():
            return True               # the popover's rect, owed to a buffer
        if self.wm.debt_owed():
            return True               # a buffer behind the last change, paid while calm
        if self.osk.owed:
            return True               # the on-screen keyboard's face changed
        if self.animating(dt):
            return True
        if self.ptr_changed():
            return True
        return False

    def still_quiet(self):
        """The frame under way draws no more than a picture that lives: it ends no quiet, whose work a
        page that is never still would else wait for."""
        self._quiet_frames = max(self._quiet_frames, self._quiet_was)

    def _ptr_snap(self):
        """`ptr_state()` written into the list `last_ptr` keeps, in place:
        the frame's snapshot makes no tuple. None where there is no
        pointer."""
        p = self.pointer
        if p is None:
            return None
        s = self._ptr_row
        if self._plane is not None:
            down = bool(p.down)
            s[0] = p.x if down else 0
            s[1] = p.y if down else 0
            s[2] = False
            s[3] = down
        else:
            s[0] = p.x
            s[1] = p.y
            s[2] = bool(p.visible)
            s[3] = bool(p.down)
        s[4] = bool(p.click)
        return s

    def ptr_changed(self):
        """`_ptr_state() != _last_ptr`, field by field -- the same answer with
        no tuple built, because this and the tail's snapshot run every frame."""
        p = self.pointer
        last = self.last_ptr
        if p is None:
            return last is not None
        if last is None:
            return True
        if self._plane is not None:
            if last[3] != bool(p.down) or last[4] != bool(p.click):
                return True
            return bool(p.down) and (last[0] != p.x or last[1] != p.y)
        return (last[0] != p.x or last[1] != p.y
                or last[2] != bool(p.visible) or last[3] != bool(p.down)
                or last[4] != bool(p.click))

    # -- content-layer draw bodies (routed from the frame() stack loop) -------
    #
    # (The running-cart content body -- the cart tick -- is Player.tick
    # (player.py). It fills the DRAWBRK perf split ws._pf_* and opens the stop
    # card over a run that stopped. The "desktop" content layer routes to it
    # via _PlayerLayer.)

    # (_draw_menu_backdrop -- the frozen-cart backdrop under the cards/paint/map
    # panels -- was removed by the #39 step-3 conversions: every Editor tab is
    # system-domain now and always fully covered the backdrop anyway, so the tabs
    # just reset the game canvas's draw state and paint their own opaque body.)

    def alarm_woke(self, pid):
        """An alarm that wakes went off (moybyte.at): the idle ladder's
        sleep ends, the light back on, where the board has a ladder, and the
        log says so under the alarm's process where it was asleep."""
        lad = getattr(self, "idle_ladder", None)
        if lad is not None and lad.wake():
            _log_info(pid, "an alarm woke the screen")

    def boot_services(self):
        """The services that start with the console: every service cart
        holding `autostart`, those a VM stop paused (scheduler.boot), and the
        SSH server where a password is set and its switch is on
        (ssh_service.boot), what is left of a sign-in to somebody's home
        (signin.start), the browser console where its switch is on
        (web_console.boot), the crontab's lines (cron.boot), the status
        item of those two (net_item, read every frame after), and Music's
        card in the bar for every run
        of the media service, the one a VM stop left playing first
        (dev_media.listen, music_app.follow), and every frame after for one a
        compiled program's handle starts (dev_media.frame)."""
        try:
            _scheduler.boot(self)
        except Exception as exc:  # noqa: BLE001 -- a service never stops the desk
            print("Moybyte services: %s" % (exc,))
        _ssh.boot(self)
        _ssh.house_names(self)
        if self.webhost is not None and _lazy_module("web_console").wanted(self):
            try:
                self.web.boot()
            except Exception as exc:  # noqa: BLE001 -- a service never stops the desk
                print("Moybyte browser console: %s" % (exc,))
        if _signin_owed():
            _lazy_module("signin").start(self)
        _cron.boot(self)
        _NET.attach(self)
        _MIC_FACE[0] = _devices.api("mic")
        media = _devices.api("media")
        if media is not None:
            media.listen(self._music_follows)
            media.attach()
            _MEDIA[0] = media

    def _music_follows(self):
        """A run of the media service found, whoever played it: Music's card
        and its status item follow it (music_app.follow)."""
        import music_app
        music_app.follow(lambda: self.app_context(
            music_app.MusicAppLayer.id, ("nav",)).nav)

    def heap_tidy(self):
        """The gc heap collected, where a run's end owes it (`heap_owed`,
        Player.release_world) or it has given out more than HEAP_STALE since
        it last was. A collection stops the console for as long as the live
        heap takes to mark, so it is made while nobody waits: by the idle
        branch, each HEAP_QUIET frames the screen has stood still, and
        by what must not start on a stale heap, a launch and a run's start.
        Whether it was collected."""
        if not self.heap_owed and _SINCE is not None and _SINCE() <= HEAP_STALE:
            return False
        self.heap_owed = False
        _collector.collect()
        return True

    def heap_spent(self, most=HEAP_SPENT):
        """The heap collected where it has given out more than `most` since
        it last was, and under no playing game: True, and the pass is spent,
        so that no work that allocates much meets a collection in the middle."""
        if _SINCE is None or _SINCE() <= most or self.procs.ticking():
            return False
        _collector.collect()
        return True

    def _heap_idle(self):
        """Whether the idle branch may collect: a console that counts, no
        finger down, and no game whose ticks it would stop."""
        p = self.pointer
        return _SINCE is not None and not (p is not None and p.down) and not self.procs.ticking()

    def pressed(self):
        """Whether something was pressed, typed or tapped since the last
        frame, or a page took keys (`ui_draw.KEYS_WAIT`)."""
        i = self.input
        p = self.pointer
        return bool(_ui_draw.KEYS_WAIT[0] or i.any_pressed() or i.typed or (p is not None and p.click))

    def frame(self, dt):
        if self._plane is not None:
            self._plane_frame()
        if self.tpad.laid:
            self.tpad.unlay()
        # A slide between two screens owns the glass until it ends
        # (`screens.Slide`); the frame after it draws whole. A press ends it:
        # a page's keys act as it is drawn and a game's as it ticks.
        sl = self.screens.slide
        if sl.phase == 2:
            if self.pressed():
                sl.end()
            elif sl.frame():
                return
        # DEEP meters (the per-op canvas timers, the batch counters, the DRAWBRK
        # EMA tail) run ONLY under perf_capture -- the measurement-session mode,
        # which follows Settings -> PERF DIAG on device. perf_hud alone keeps
        # the LIGHT set (frame total, flush, fps): watching the fps chip must
        # not cost milliseconds.
        # A store session a role opened and left open (`files.begin`, the C
        # row's count; `carts.begin`, the handle's) ends here, at the next
        # frame: it holds no gate, so this is bookkeeping, never a flush held
        # off (native/moy_app/README.md).
        fs = self.frame_state
        if fs.tier_due:
            self.place_tier()
        if self._services_due and fs.frames_drawn:
            self._services_due = False
            self.boot_services()
            self.setup_if_due()
            self.front_page.boot()
        if self.front_page.state:
            self.front_page.frame()
        sp = self.spine
        if sp.release_owed:
            sp.release_closed()       # an app a route left, shown by nothing now
        sched = _scheduler.SCHED
        _NOTES.drain()                # what compiled programs posted on their own tasks
        self.notices.note_pressed()   # a press on the banner over a run in front
        if _FRONT.due:
            _FRONT.run_due()          # an app a process opened, outside its own call
        media = _MEDIA[0]
        if media is not None:
            media.frame()             # a stream a compiled program's handle started
        mic = _MIC_FACE[0]
        if mic is not None:
            mic.frame()               # a program holding the microphone by its handle
        _NET.frame()                  # SSH or the browser console moved: its status item
        if sched.mail_owed():
            sched.mail()              # messages the input sent: served before the draw
        if self._press_owed:
            self._press_owed = False
            if not self._press_taken:
                self.frame_state.dirty = True        # the press handle_input left owed
        # A store on the Workstation looks through all its classes for a
        # property (about 57 us on a T-Deck), so the frame path stores a
        # per-frame flag only when it changes, and what changes every frame
        # lives on `fs`, a plain object.
        if self._press_taken:
            self._press_taken = False
        st = self.store
        if st.open:
            st.end_all()
        else:
            self._files_end_all()
        lk = self.link
        if lk is not None and getattr(lk, "_m", None) is not None:
            lk.sync(self)             # the session the link formed, the cart it asked for
        if self.play_sheet.open:
            self.play_sheet.tick()
        look = self.look
        st = self.bar_layer.status_stamp()
        if st != fs.icons:
            fs.icons = st
            if look.status_laid is not None and self.status_shown() != look.status_laid:
                self.wm.status_relayout()   # a glyph came or went: the bar's cluster with it
        if dt > 0:
            fs.since_draw += dt
            # The loop tick in ms for the input phase (which runs BEFORE frame()
            # and has no dt of its own): feeds the kinetic scroll velocity
            # (#113). Clamped so a hitch can't spike the physics.
            ms = min(dt * 1000.0, 100.0)
            fs.frame_dt_ms = ms
            # ... and the verbs engine's clock, the scrolling pages' motion
            _ui_draw.frame_dt(ms)
        # The cover collaborator's two per-frame touches: this budget reset and
        # the deferred drain at the tail. Bound once, here, so both cost a call
        # and no second lookup (#209 landing C -- nothing else in the loop
        # reaches into covers, and neither goes through a forward).
        _ui_draw.begin_frame()          # the one-primary check's frame
        covers = self.covers
        covers.begin_frame()          # the per-frame cover-build budget, which is
                                      # a TIME slice, not a count
        if self.pf_home is not None:
            self.pf_home = None      # home-frame split (launcher_layer, perf_capture)
        # Undo journal (Stage 7): the idle-typing autosave debounce runs BEFORE the
        # redraw gate below, so it fires even on a static (redraw-skipped) editor
        # frame. The router is called DIRECTLY here (#209 landing E, doc 3b: the
        # frame loop never goes through a forward), once an Editor has built it.
        router = self._history
        spent = router is not None and router.idle_tick(self._editor_app)
        # The look's change, applied once a frame, and `custom`'s autosave
        # debounce (theming phase 6 step 5): one attribute read when idle.
        self.look.tick(dt)
        # A banner over the system canvas this frame (the unlock's, a notice):
        # its soft edges blend over what is under them, so an app that paints
        # a part of its page (Paint's stroke frame) paints it whole meanwhile.
        cv = self.sys_canvas
        if cv is not None:
            now = _ticks_ms()
            cv.covered = bool((self.toast_until and _ticks_diff(self.toast_until, now) > 0
                               and self.ach.toast is not None)
                              or (self.notice_up is not None and self.notices.notice_active(now))
                              or (_NOTES.banner is not None and _NOTES.up(now) is not None))
        # Input focus moved (a window clicked, a screen left): the surface it
        # left keeps what was typed (`Layer.blur`: Settings stores a Name).
        h = self.wm.input_holder()
        if h != self._holder:
            was = self._holder
            self._holder = h
            lyr = self._content_layers.get(was)
            if lyr is not None:
                lyr.blur()
            ed = self._editor_app if h == "menu" else None
            if ed is not None:
                hand = self.procs.handheld()
                if not ed.come_back(end=hand):      # the keys stay with the game
                    if hand:
                        self.screen = "desktop"
                    else:
                        self.wm.move_focus("desktop")
        # Boot logo: expire the splash before the redraw gate so THIS frame reveals the
        # launcher. While it's live it's an animating source, so the loop keeps flushing
        # it; marking dirty on expiry guarantees the launcher paints on the next frame.
        if self.splash_until is not None and _ticks_diff(self.splash_until, _ticks_ms()) <= 0:
            self.splash_until = None
            self.frame_state.dirty = True
        # The tick model (#217): while a GAME plays, the Player's scheduler
        # decides what this loop frame is -- which logic ticks run, and whether
        # it draws. A frame that does not draw ticks logic only and presents
        # nothing: the panel keeps the last frame, and the loop hands the time
        # back. Sits BEFORE the redraw gate so it never consumes dirty state. A
        # lockstep match (#65) owns its clock in there: the world moves only on
        # the shared tick, so a frame that tick is not due for holds the last
        # agreed frame instead of repainting it. A frame that a page over the
        # game took keys on draws all the same: they act as the page is drawn.
        waits = _ui_draw.KEYS_WAIT[0]
        if waits:
            _ui_draw.KEYS_WAIT[0] = False
        procs = self.procs
        procs.frame(dt)               # the running set's games, by their states
        # The front run, taken once for the frame's head: the running set
        # promoted any Proc the focus reached above. A layer's draw can open
        # another run, so the draw loop reads `self.run` again.
        run = self.run
        player = run.player
        plays = (self.wm.top_is_player() and player.cart_error is None and not self.pause.open
                 and not self.play_sheet.open
                 and not procs.front_minimised())
        procs.tell_game(plays and not player.is_app())
        if plays:
            if not player.frame_plan(dt) and not waits:
                player.tick(dt, render=False)
                return
        elif player.tick_ms:
            player.pace.park()
        # The kernel's idle ladder is on its SAVER rung (idle_ladder.Saver): the
        # saver owns the glass until the ladder wakes, which moves the kernel
        # epoch so the gate below repaints what it covered.
        self.prefs.tick(False)          # the settings' write-behind: its deadline
        saver = self.saver
        if saver is not None:
            if saver.frame(dt):
                self._flush_batches()
                if self._half is not None:
                    self._present_half()
                self.comp.flush()
                fs.frames_drawn += 1
            return
        # Redraw-on-change (#44): a static UI screen (no animation, no pointer change,
        # nothing marked dirty) is skipped entirely -- no draw, no flush. The panel /
        # host window simply retains the last frame, so an idle UI costs ~0 and the
        # device saves the SPI flush + power. A running cart / live wallpaper / active
        # overlay always reports animating, so it redraws every frame as before.
        # A picture a card in view waits for, one a frame, before the frame
        # paints: its damage paints it now, and the page is not quiet until
        # every picture it shows has come (uitree_pics). The Editor's pages
        # that show pictures are the Config tab's pickers and the Blocks
        # tab's object tabs, and Set up's theme cards Settings'. A handheld's
        # Junior gives an edit's press and its strips a pass each, and the next
        # paints them.
        try:
            jr = self._junior_layer
            if spent or jr is not None and not self.deferred and jr.ahead():
                return
            for app in self.app_layers:
                if getattr(app, "view_owed", False):
                    app.idle_step()
                    break
            else:
                cards, blocks, st = self._cards_layer, self._block_ui, self._settings_layer
                if cards is not None and cards.view_owed:
                    cards.idle_step()
                elif blocks is not None and blocks.view_owed:
                    blocks.idle_step()
                elif st is not None and st.view_owed:
                    st.idle_step()
        except Exception as exc:  # noqa: BLE001 -- a picture never ends a session
            if not self._idle_warned:
                self._idle_warned = True
                print("Moybyte idle work failed:", _err_text(exc))
        self.hidden_bar.due()
        need = self._needs_redraw(dt)
        if not need and not self.wm.picture_due():
            # Nothing to paint. Spend the frame bringing a window's buffer up
            # to the glass (the WM's `refill_step`, a copy), and warming the
            # next cover (#155) -- that after two quiet frames, so the gap
            # between two gestures is not spent on a 108ms flash read. That is
            # the idle branch's work. The warmers dirty nothing (the home's visible cards
            # are built by the draw path, the prefetch is for the ones
            # off-screen); an app's idle step asks for the frame that shows
            # what it made, through its own damage.
            self._quiet_frames += 1
            if (player.face.rests and player.cart_error is None and not self.pause.open
                    and self.wm.stack.has("desktop") and not procs.front_minimised()):
                player.tick(dt, render=False)   # its messages and timers, whose change asks for a frame
            elif player.app_new:
                player.stood()
            if self.still_work:
                self._still_step()
                return
            try:
                # The focused window's buffer, which direct render left
                # behind the glass, refilled from the last frame's buffer:
                # one copy, on a frame no input waits on.
                self.wm.refill_step()
            except Exception as exc:  # noqa: BLE001 -- an idle tick never ends a session
                if not self._idle_warned:
                    self._idle_warned = True
                    print("Moybyte idle work failed:", _err_text(exc))
            if self._quiet_frames > 2:
                # NOTHING HERE MAY RAISE. This branch runs on a frame with no
                # user waiting on it, which is exactly why it is the wrong place
                # to end a session: on 2026-09-07 both S3 boards reached the desk
                # after a flash and dropped to the REPL within minutes, because a
                # cover the prefetch was warming asked a fragmented heap for a
                # 76,800-byte raster and the MemoryError walked straight out of
                # the loop. Each warmer fences its own expected failures (a
                # cover it cannot build is skipped for the session); this is the
                # backstop for the unexpected one, and it says so once rather
                # than every idle frame forever.
                try:
                    if self.prefs.tick(True) or run.project.saver_busy():
                        return                  # the store is the saver's
                    if run.project.code_owed():
                        # These frames are main.py's (`idle_tick`); in the rest
                        # before them the flash is quiet too.
                        if router is not None and router.rests():
                            self.heap_spent(HEAP_STALE)
                        return
                    if not self._quiet_frames % HEAP_QUIET and self._heap_idle():
                        player.tidy()
                        if self.heap_tidy():
                            return              # a collection is a pass of its own
                    # The pmem log's quiet work (moy_carts.tidy_pmem: a
                    # logged save written back to its file, or a sector
                    # erased ahead), one flash step a quiet frame and
                    # nothing else on it.
                    tidy = getattr(self.carts_store, "tidy_pmem", None)
                    if tidy is not None and tidy():
                        return
                    covers.prefetch_tick()
                    # Mint the home retained-frame buffer off the paint path too
                    # (idempotent after the first call; the device new_layer
                    # pre-collects, ~150ms nobody should wait for).
                    self.launcher_layer.prealloc_retained()
                    self.pause.prealloc()       # ... and the pause card's frame
                    self.wm.prealloc()          # ... and a modal's scrim snapshot
                    desk = self.built_editor_desk
                    if desk is not None:
                        desk.warm_step()        # the desk Editor's next workspace
                    for app in self.app_layers:  # ... and an app's owed work (My Art's pictures)
                        if getattr(app, "idle_owed", False):
                            app.idle_step()
                            break
                    if getattr(self.launcher_layer, "_cap_owed", None) is not None:
                        self.launcher_layer.capture_due()
                    if getattr(self.launcher_layer, "_debt_owed", None) is not None:
                        self.launcher_layer.debt_due()   # (a step's buffer behind)
                    self.screens.slide.quiet(player)
                except Exception as exc:  # noqa: BLE001 -- an idle tick never ends a session
                    if not self._idle_warned:
                        self._idle_warned = True
                        print("Moybyte idle work failed:", _err_text(exc))
            return
        if need and self._quiet_frames:     # (a wallpaper's picture ends no quiet)
            self._quiet_was, self._quiet_frames = self._quiet_frames, 0
        # What only a drawn frame reads, brought up to date before it draws:
        # the bar's screens indicator (`Screens.tick`) and the T-Deck's back
        # hint (`InputPolicy.hints`). Whatever moves either marks the frame,
        # so an idle frame asks neither (tests/test_idle_frame_work.py).
        self.screens.tick()
        self.input_policy.hints()
        # The fps the chip shows is the DRAWN rate (#217): an EMA over the
        # frames that reach the glass, so a paced cart reads its draw rate and
        # not the loop's spin between ticks.
        if fs.since_draw > 0:
            fs.fps = _ema(fs.fps, 1.0 / fs.since_draw)
            fs.since_draw = 0.0
        # Perf HUD (#43/#44): mark the start of this frame's draw work. Cheap (one
        # ticks call); only meaningful for a frame we actually paint, so it's after
        # the redraw gate. flush_ms is filled around comp.flush() below; draw_ms
        # is the rest (total span - flush). Both EMA-smoothed at frame end. Also
        # fires when perf_capture is set (device diag sampling) -- not just the HUD.
        _perf = self.perf_hud or self.perf_capture
        _deep = self.perf_capture
        # MICROSECONDS: every DRAWBRK bracket is on this clock, converted to ms
        # once at the EMA (_frame_perf_end).
        _frame_t0 = _ticks_us() if _perf else 0
        if _deep:
            _bc = getattr(run.canvas, "batch_reset", None)
            if _bc is not None:
                _bc()                  # #63: zero this frame's auto-batch profiling counters
            # The DRAWBRK scratch (Player.tick fills it on the cart path, in
            # us). Zeroed ONLY under capture -- the writer fills it under
            # capture too and the reads are capture-gated, so a kid-mode play
            # frame skips the four stores. Zeroed HERE, on every captured
            # frame, never under "capture just went off": a frame whose writer
            # did not fire would otherwise report the previous writer's value
            # (launcher frames once carried the last cart frame's logic/render
            # in every line that read them).
            self.pf_upd = 0    # cart _update(dt) (game LOGIC); 0 off the cart path
            self.pf_cart = 0   # cart _draw() (RENDERING)
            self.pf_audio = 0  # audio.tick(dt) (mixer feed)
            self.pf_bg = 0     # the backdrop restore's share of _pf_cart
        elif getattr(run.canvas, "_prof", False):
            # Perf capture just went off: clear the device canvas's DRAW2 timing
            # gate so its hot verbs stop paying the per-op ticks_us pair (~6us a
            # fill, and chrome issues them by the hundred -- see _fill's note in
            # device_canvas.py). One attribute read per frame here; the host
            # canvas has no _prof, so getattr returns False and this never fires.
            run.canvas._prof = False
        # Compositor / router (docs/history/shell_layers_refactor_v1.md §3): draw the z-ordered
        # visible stack bottom -> top. The active content draws first (game-domain
        # content on the fixed 320x240 game canvas); at the game->system domain boundary
        # the router composites that viewport into the system canvas ONCE (#39; the
        # launcher/settings + responsive code/blocks content are system-domain and skip
        # it); the chrome/overlays + cursor then draw on top on the system canvas. The
        # cursor is always the top system layer, so a game-domain content is always
        # composited before it -- reproducing the pre-refactor single composite step.
        # A run that ends inside this frame's game layer (its exit from the
        # kernel's front, quit() in its draw) leaves the rest of this stack to
        # draw over a game that is gone: its canvas is no run's any more, and
        # compositing it would make again the fold's snapshot its end gave back
        # (DeviceCanvas.release_fold), a whole game canvas kept at the desk until
        # the next run.
        _run_pid = self.run.player.pid
        _prev_domain = None
        # The canvas probes below are re-taken only when a canvas object
        # changes (#66 lever 1): a probe answers for the object, so keying on
        # identity is the same answer at a compare's cost instead of a getattr
        # with a default (~30us each on the S3, four of them every play frame).
        _sc = self.sys_canvas
        if _sc is not self._probe_sc:
            self._probe_sc = _sc
            self._probe_view = getattr(_sc, "view", None)
            self._probe_ground = getattr(_sc, "keeps_ground", False)
        # FULLSCREEN GAME-DOMAIN PLACEMENT on a COMMAND-ONLY game canvas (#175).
        # There the cart's frame has no pixels for _composite_game to scale up,
        # so its draw span must be BRACKETED instead -- otherwise every
        # fullscreen cart (and console mode's Library, which is game-domain
        # content) lands 1:1 at the desktop origin: the owner's "play menu loads
        # all games in the upper left corner". The bracket uses the WM's own
        # viewport geometry, i.e. exactly what the pixel composite would have
        # applied. Two getattr probes on a raw canvas -> None (the S3/device path
        # is byte-identical, and a raster game canvas keeps the composite).
        _view = None
        if self.bound_sys_canvas is not None:
            _gc = run.canvas
            if _gc is not self._probe_gc:
                self._probe_gc = _gc
                self._probe_buf = getattr(_gc, "buf", None)
            if self._probe_buf is None:
                _view = self._probe_view
        # ...and only where the WM presents the game FULLSCREEN. In the windowed
        # desk world the player WINDOW brackets its own content, so letterboxing
        # here would black out the desktop -- and it would fire on the FPS
        # overlay too, which is a game-domain layer.
        _vp = None
        if _view is not None:
            _fs_game = getattr(self.wm, "game_is_fullscreen", None)
            if _fs_game is None or _fs_game():
                _vp = getattr(self.wm, "viewport", None)
        _game_open = False
        # RASTER TWIN of the letterbox above, for the tier where the system
        # canvas IS the game canvas: there composite_game short-circuits, so the
        # bezel it normally fills is never written at all and a cart-declared
        # view leaves stale pixels that FLASH on a double-buffered root (#58).
        # Same fix, same place in the order -- before the cart draws. The WM
        # decides whether it applies; a no-view cart pays one getattr.
        _lb = None
        if _vp is None:
            _wm = self.wm
            if _wm is not self._lb_wm:        # cached by WM identity: the probe
                self._lb_wm = _wm             # allocates a bound method a frame
                self._lb_fn = getattr(_wm, "letterbox_inplace", None)
            _lb = self._lb_fn
        _lb_done = False
        # #190: while a flush-bounce scale fold is armed (the device composite
        # SKIPPED writing the root fb -- the flush will synthesize it), any
        # layer that would paint the root ON TOP must first disarm, which makes
        # the comp perform the skipped composite. The cursor layer is always
        # stacked but only paints when the pointer is visible, so it disarms
        # only then. One compare per post-composite layer; None everywhere the
        # comp has no fold (host/P4/web).
        _fold_live = False
        # The strip over the content (`BarLayer.draw_surface`): its
        # surface's, and THE APP BAR CONTRACT's draw half (docs/app_api_v1.md):
        # a REGISTERED system app gets the minimal exitable "app" strip drawn
        # over its content by the router -- the app draws no bar of its own --
        # while the fullscreen chrome rules apply; in the windowed desk world
        # the WM's title strip carries the close instead. See `_app_bar_route`
        # for the input half and the scope note there. An app whose `glass` is
        # true holds the whole glass for now (Storybook presenting): no strip,
        # and the band's taps are the app's; its back is Esc and B, and the
        # console's key opens the system menu as ever.
        _bar = self.bar_layer
        # One focus mark a screen: while the pause menu, the system menu or
        # About holds the keys, what draws under it shows its current, not its
        # focus (ui.marks); the menu's own layer and those above it mark.
        _modal = self.modal_layer() or (_ABOUT_LAYERS if self.about else None)
        if _modal is not None or self._marks_held:
            self._marks_held = _modal is not None
            _ui_draw.marks(_modal is None)
        _stack = self.wm.draw_stack()               # memoized (Stage 6c) -- no per-frame alloc
        # The content's own ring vouches for its buffers where it is alone on
        # a full-screen tier (docs/history/scroll_and_text_2026-10.md §3.4), or alone
        # but for the FPS chip, which names where it drew (`overdrew`).
        _ring = self.wm.CONTENT_RING
        _alone = _ring and self.wm.content_alone()
        _ui_draw.paint_frame(fs.frames_drawn, _alone, self,
                             not _alone and _ring and self.show_fps
                             and self.wm.content_alone(_SIG_FPS))
        # A game on the glass's own canvas draws on its last picture, and what
        # the console draws over it goes on a copy (moy_present.h, THE RUN'S
        # GROUND): `_own` while the game is all the frame holds.
        # The pointer is stamped on that picture, and taken off its copy.
        _own = False
        _at = None
        if self._probe_ground:
            _own = (_sc is run.canvas and self.wm.top_is_player() and player.on_ground()
                    and not self.play_sheet.open and not procs.front_minimised()
                    and (not self.pause.open or self.pause.opens()))
            if _own:
                if run.picture is not None:     # back from the screen that was over it
                    _pic, run.picture = run.picture, None
                    _sc.run_put(_pic)
                self._run_ground(_sc)
                _at = _sc._buf
            else:
                self._ptr_in = self._chip_in = None
                _sc.run_shell()
        # A hidden cursor's last stamp in this buffer goes back before
        # anything paints: what the layers paint over its box then stays, as
        # a pixel the content repainted in the cursor's own colour would not
        # once the stamp went back over it (`pointers.Under`).
        _p = self.pointer
        if _p is None or not _p.visible:
            self._ptr_under.put_back(self.sys_canvas)
        for layer in _stack:
            if _modal is not None and layer.id in _modal:
                _ui_draw.marks(True)
            _chip = False
            if _own and layer.id != "desktop":
                _cf = run.cart_frame if layer is self.perf_layer else None
                if _cf is not None and _cf.rides and _cf.take() is not None:
                    pass        # shown from the cart's memory, the chip a patch over it
                elif layer is self.perf_layer and (_cf is None or _cf.rides):
                    self._chip_on(_sc, _at)
                    _chip = True
                elif layer is self.osk_layer and self._keys_apart(_sc):
                    continue
                elif layer is not self.cursor_layer:
                    self._over_run(player, _at, layer is self.osk_layer)
                    _own = False
                elif _sc._buf is not _at:
                    self._ptr_under.forget(_sc)     # the game painted it whole
            if _prev_domain == "game" and layer.domain == "system":
                if _game_open:                      # close the placement span
                    _view()
                    _game_open = False
                if _run_pid is None or self.run.player.pid == _run_pid:
                    self._composite_game()
                    _fold_live = True
                    if self.run.player.is_app() and self.bar_layer.tool_band() is not None:
                        _dsf = self._disarm_fn()    # #190: the band paints the root
                        if _dsf is not None:
                            _dsf()
                        self._draw_tool_band()
            if _fold_live and layer is self.osk_layer and self.wm.keys_kept:
                _prev_domain = layer.domain         # it stands in the glass the fold keeps
                continue
            if _fold_live and (layer is not self.cursor_layer or self.pointer_owes()):
                _dsf = self._disarm_fn()
                if _dsf is not None:
                    _dsf()
                _fold_live = False
            if _vp is not None and layer.domain == "game" and not _game_open:
                _ox, _oy, _sc = _vp()
                # LETTERBOX FIRST. The pixel composite fills the bezel AFTER the
                # cart draws (it owns the framebuffer); a command-only canvas
                # cannot -- that fill would wipe the frame already recorded, so
                # composite_game bails and console mode showed the LIBRARY
                # behind the game (owner, 2026-07-31). Painting it here, before
                # the bracket opens, is the same pixels in the right order.
                self.sys_canvas.cls(_wm_bezel(self))      # the letterbox (wm.bezel)
                _gc = self.run.canvas       # a draw above may have opened a run
                _view(_ox, _oy, _sc, _gc.w, _gc.h)
                _game_open = True
            if _lb is not None and layer.domain == "game" and not _lb_done:
                _lb()
                _lb_done = True
            _bar.draw_surface(layer, dt, True)
            if _chip:
                self._chip_under.drawn(_sc)
            _prev_domain = layer.domain
        if _game_open:                              # game was the TOP layer
            _view()
        if _own and self.deferred and self.toast_owed():
            self._over_run(player, _at)
        if self.deferred and self.toast_owed():
            # #184: the acknowledgment frame -- a transition queued this
            # iteration paints its LOADING toast on top of everything; the
            # flush below presents it, and the frame TAIL then runs the
            # transition. The panel retains this frame for the whole stall.
            # A `toast=False` entry (the Editor's owed commit, #154) takes the
            # same tail and no pill -- the kid is not waiting on it.
            if _fold_live:                          # #190: toast paints the root
                _dsf = self._disarm_fn()
                if _dsf is not None:
                    _dsf()
                _fold_live = False
            self._draw_loading_toast()
        # #63: nothing should be left in an auto-batch by the time we present. The cart
        # sprites were flushed at reset_canvas_state; the console's own chrome draws
        # Images immediately (never queued). This final flush is the last-line guard so
        # a queued run can never survive to the next frame's cls().
        self._flush_batches()
        self.wm.lay_picture()       # the moving wallpaper's part, the last write
        # A page that has just opened over a front page, or closed, has another
        # room than it was drawn in: the glass keeps the page before it for the
        # frame that lays it out right (hidden_bar.py).
        held = self.hidden_bar.due()
        if self._half is not None and not held:
            self._present_half()
        if held:
            drop = getattr(self.sys_canvas, "drop_frame", None)
            if drop is not None:
                drop()
        elif sl.phase == 1:
            sl.capture()                # the incoming screen's first frame: the slide's
        elif sl.phase >= 3 or player.face.pan[0]:
            sl.page(player, player.face.pan)    # an app's page and the one beside it
        # Perf HUD (#43/#44): time the panel DMA flush in isolation, then back out
        # the draw span (everything before it this frame). On the host _NullComp the
        # flush is a near-zero no-op (no real panel), so flush reads ~0 and draw ~=
        # total -- the real flush-vs-draw split only shows on device. The flush call
        # is unconditional + identical either way; the timing is two cheap ticks
        # calls gated on perf_hud OR perf_capture (device diag sampling), so the
        # render path itself is unchanged.
        if held:
            self.request_frame()
        elif _perf:
            self.perf._frame_perf_end(_frame_t0)
        else:
            self.comp.flush()
        # We painted this frame: clear the dirty flag and snapshot the pointer state
        # we just drew, so the NEXT frame only repaints if something changes again.
        if self.frame_state.dirty:
            self.frame_state.dirty = False
        if self.clock_due:
            self.clock_due = False
        self._damage_drop()          # an app's `all` from this draw is spent
        mv = _ui_draw.moving_take()
        if mv != self.ui_moving:
            self.ui_moving = mv
        if _ui_draw.again_take():
            self.frame_state.dirty = True        # a pass owes the frame after it (`AppHost.again`)
        ch = _ui_draw.change_take()
        if ch != self.frame_change:
            self.frame_change = ch
        if covers.take_deferred():
            # A shelf cover build was pushed past this frame's budget -- stay
            # dirty so the remaining covers land on the following frames (the
            # flag is set during the draw, AFTER the gate consumed the dirty flag).
            self.frame_state.dirty = True
        if self.frame_requested:
            # A draw asked for a follow-up frame (a coasting kinetic fling,
            # #113) -- same pattern as the covers re-arm above.
            self.frame_requested = False
            self.frame_state.dirty = True
        if self.ptr_changed():          # written only when it moved, in place
            self.last_ptr = self._ptr_snap()
        fs.frames_drawn += 1
        if self.deferred:
            # #184: the flush above PRESENTED this frame's LOADING
            # acknowledgment -- now run the queued transition(s) behind it.
            # Last thing in the frame so the stall sits outside every timing
            # bracket (the DEFER diag line names its cost instead).
            self.run_deferred()
        if self.still_work:
            w = self.still_work[0]
            w[1] += 1
            if w[1] >= STILL_FRAMES:
                self.still_now()
        # What the draw moved (a field focused, a popover gone) sets the
        # keyboard's mode before the next key is read in it.
        self.input_policy.sync()

    # -- boot logo ------------------------------------------------------------

    def arm_splash(self, ms=None):
        """Show the moybyte boot logo for the next `ms` (default _SPLASH_MS) before the
        launcher appears. Called by the boot entries (device run_desktop, interactive
        host), NOT by construction -- so unit tests that drive frame() see the launcher
        on the first frame."""
        self.splash_until = _ticks_ms() + (int(ms) if ms else _SPLASH_MS)
        self.frame_state.dirty = True

    def _draw_splash(self):
        """Paint the boot logo on the system canvas (see draw_splash)."""
        draw_splash(self.sys_canvas, pal=splash_pal(self.theme_colors))

    # -- desktop shell drawing (#28) -----------------------------------------

    def pointer_shape(self):
        """The pointer's shape where it stands: "busy" on the frame that shows
        the LOADING pill (the load runs after it, `toast_owed`), a resize's
        arrows over a window's edge or "move" while a window is dragged
        (`wm.cursor_shape`), else what the page under it says
        (`AppHost.cursor`: "hand" over what a press acts on, "text" over a
        text field), else None, the arrow."""
        if self.deferred and self.toast_owed():
            return "busy"
        shape = self.wm.cursor_shape()
        if shape is None:
            host = _ui_draw.UNDER[0]
            p = self.pointer
            shape = host.cursor(p.x, p.y) if host is not None and p is not None else None
        return shape

    def _plane_frame(self):
        """The compositor's plane follows the pointer every frame, drawn or
        not: it is bound while the console shows a pointer (none over the
        boot logo), and it wears the shape the pointer's place asks
        (`pointer_shape`), read again only where the pointer moved or a
        frame drew."""
        p = self.pointer
        pl = self._plane
        want = p if p is not None and self.splash_until is None else None
        if want is not self._plane_ptr:
            pl.cursor_on(want)
            self._plane_ptr = want
            self._plane_at[0] = None
        if want is None or not p.visible:
            return
        look = self.look
        scale = look.effective_chrome_scale()
        k = self._plane_at
        drawn = self.frame_state.frames_drawn
        if (k[0] == p.x and k[1] == p.y and k[2] == drawn and k[3] == look.look_gen
                and k[4] == scale):
            return
        k[0], k[1], k[2], k[3], k[4] = p.x, p.y, drawn, look.look_gen, scale
        fam, px = look.pointer_at(scale)
        key = (fam, self.pointer_shape() or "arrow", px, look.pointer_fill)
        if key == self._plane_look:
            return
        got = self._plane_sprites.get(key)
        if got is None:
            cv = self.sys_canvas.new_layer(_pointers.PLANE_SIDE, _pointers.PLANE_SIDE)
            try:
                got = _pointers.planes(cv, key[0], key[1], key[2], key[3])
            finally:
                cv.release()
            self._plane_sprites[key] = got
        self._plane_look = key
        if got is not None:
            pl.cursor_sprite(*got)

    def _draw_cursor(self):
        # The pointer lives in SYSTEM-canvas space (it ranges over the panel size),
        # so the cursor draws on the system canvas, on TOP of the composited viewport
        # (#39), in the look's pointer family at the size the chrome scale takes
        # (`Appearance.pointer_at`), its hotspot on the pointer.
        # Its stamp in this buffer goes back first, where nothing painted over it
        # (`pointers.Under`): drawn again over itself, its blended edges would
        # darken. Only a frame that draws it or puts it back writes there:
        # the frame disarms a board's deferred stamp for the cursor's layer
        # only then (`frame`, `pointer_owes`).
        # A hidden cursor still puts its last stamp back in each buffer a
        # frame draws, or it would stay where it hid: at the frame's start,
        # before the layers paint (`frame`), so a pixel they painted in the
        # stamp's colour is never taken for the stamp.
        if self.splash_until is not None or self._plane is not None:
            return                        # no cursor over the boot logo; the plane's own
        p = self.pointer
        cv = self.sys_canvas
        under = self._ptr_under
        under.put_back(cv)
        d = self._ptr_drawn[self._ptr_i]
        self._ptr_i = (self._ptr_i + 1) % len(self._ptr_drawn)
        d[2] = 0
        if p is not None and p.visible:
            fam, px = self.look.pointer_at(self.look.effective_chrome_scale())
            shape = self.pointer_shape() or "arrow"
            b = _pointers.box(fam, shape, p.x, p.y, px, under.box)
            if b is not None:
                under.keep(cv, b[0], b[1], b[2], b[3])
                _pointers.draw(cv, fam, shape, p.x, p.y, px, self.look.pointer_fill)
                under.drawn(cv)
                self._ptr_in = cv._buf
                d[0], d[1] = b[0], b[1]
                d[2], d[3] = b[2], b[3]

    def pointer_owes(self):
        """Whether the cursor changes pixels this frame: it is visible, or a
        stamp of the last frames is still to go back (`note_pointer`). Never,
        where the compositor's plane carries it."""
        if self._plane is not None:
            return False
        p = self.pointer
        if p is not None and p.visible:
            return True
        for d in self._ptr_drawn:
            if d[2]:
                return True
        return False

    def note_pointer(self, nd):
        """Hand `nd` (a compositor's `note_damage`) the boxes the cursor
        changes this frame: where it draws now, where it is visible, and
        where the last frames drew it, whose stamps the buffers put back
        (each retained buffer its own, so the last three cover every
        buffer's)."""
        b = self.pointer_box()
        if b is not None:
            nd(b[0], b[1], b[2], b[3])
        for d in self._ptr_drawn:
            if d[2]:
                nd(d[0], d[1], d[2], d[3])

    def pointer_box(self):
        """(x, y, w, h) the pointer covers on the system canvas this frame, or
        None where it draws nothing."""
        p = self.pointer
        if (p is None or not p.visible or self.splash_until is not None
                or self._plane is not None):
            return None
        fam, px = self.look.pointer_at(self.look.effective_chrome_scale())
        return _pointers.box(fam, self.pointer_shape() or "arrow", p.x, p.y, px)

    def wifi_state(self):
        """The bar's Wi-Fi glyph's state (`bar_ui.WIFI_*`): the wifi
        service's `link()` -- off while no lease holds the radio, up with no
        link yet (joining, or nothing asked), linked, or a network asked
        whose last try failed -- and WIFI_NONE with no radio. The bar draws
        no glyph off or with no radio, the glyph dimmed while up with no
        link, crossed on a failed join (`docs/theme_and_shell_2026-11.md`
        §1.5). A latched read that allocates nothing: every frame asks it
        (`status_shown`) and the bar's cache key folds it. A service that
        cannot say reads as off."""
        w = self.wifi
        if w is None:
            return _bar_ui.WIFI_NONE
        try:
            return w.link()
        except Exception:  # noqa: BLE001 -- a status hiccup must not break the bar
            return _bar_ui.WIFI_DOWN

    def status_shown(self):
        """What the bar's status cluster draws, as bits: 1 a Wi-Fi glyph
        (`wifi_state`), 2 a battery (`battery_shown`). With neither the bar
        lays out the control center's icon (`Appearance._status_bars`)."""
        return (_bar_ui.WIFI_SHOWN[self.wifi_state()]
                | (2 if self.battery_shown() else 0))

    def bar_image(self, kind):
        """The cached 16x16 _SheetSprite for top-bar icon `kind`, or None when the
        icon sheet/slot is missing. Memoised per (kind, light) so the SAME image
        object is blitted every frame -- the device caches its RGB565 copy on the
        image, so the bar costs one cached blit per icon (Stage 1's perf goal).

        LIGHT chrome (a light theme variant, `bar_light`): the sheet's untouched
        0 pixels -- invisible on the frozen black bar -- would read as a black
        PLATE on a light band, and white strokes would vanish on cream. So the
        light variant of every icon is derived at build time: the plate is
        remapped to a sentinel index (63 -- outside the 0-15 range icon art is
        authored in) and keyed transparent, white (7) strokes flip to ink-black
        and light-grey (6) detail to dim warm ink. The key CANNOT be 0 itself:
        strokes remapped to black would then erase themselves (the invisible-
        wifi bug, owner report 2026-07-23). The mascot ("moy") keeps its
        authored colors -- only its plate is keyed (via transparent=0, since
        its own outline must stay black and drawn)."""
        light = bool(self.theme_colors.get("bar_light", False))
        key = (kind, light)
        if key in self.bar_img_cache:
            return self.bar_img_cache[key]
        img = None
        sheet = self.look.icon_sheet
        if sheet is not None:
            slot = _ICON.get(kind)
            if slot is not None:
                if not light:
                    img = sheet.tile_image(slot)   # transparent -1
                else:
                    base = sheet.tile_image(slot, transparent=0)
                    if base is not None:
                        if kind == "moy":
                            img = _SheetSprite(base.w, base.h, base.pix, 0)
                        else:
                            pix = []
                            for p in base.pix:
                                if p == 0:
                                    pix.append(63)   # plate -> keyed sentinel
                                elif p == 7:
                                    pix.append(0)    # white strokes -> ink
                                elif p == 6:
                                    pix.append(53)   # grey detail -> dim ink
                                else:
                                    pix.append(p)
                            img = _SheetSprite(base.w, base.h, pix, 63)
        self.bar_img_cache[key] = img
        return img

    def icon_image_keyed(self, kind):
        """Like _bar_image but with palette index 0 keyed TRANSPARENT -- for drawing
        a bar icon over a non-black surface (the Library shelf's pseudo cards). The
        sheet's untouched pixels are 0: invisible on the black bar, a black plate
        anywhere else. tile_image memoises per (slot, transparent), so this shares
        the sheet's own cache. A slot the theme paints is its own tile."""
        img = self.look.pixel_image(kind)
        if img is not None:
            return img
        sp = self.icon_spec()
        if sp is not None and sp[0] == "pixel":
            img = _iconsets.pixel_image(kind, sp[2])
            if img is not None:
                return img
        sheet = self.look.icon_sheet
        if sheet is None:
            return None
        slot = _ICON.get(kind)
        if slot is None:
            return None
        return sheet.tile_image(slot, transparent=0)

    def icon_spec(self):
        """The live theme's icon set, (kind, set, swap), or None where it
        names none or the image carries none of it (runtime/toolkit/iconsets.py,
        `carried`): the look's, set when it publishes."""
        return self.look.icons

    def draw_icon(self, kind, rect, ink, cv=None):
        """Draw icon `kind` of the live theme centred in `rect` in colour index
        `ink` (a glyph_draw for ui.button and ui.tab): the theme's own tile
        where its look paints the slot (`Appearance.pixel_draw`), else its icon
        set's. False, drawing nothing, where the theme names no set or its set
        has no such icon on this image."""
        cv = cv if cv is not None else self.sys_canvas
        if self.look.pixel_draw(cv, kind, rect):
            return True
        sp = self.icon_spec()
        if sp is None:
            return False
        return _iconsets.draw(cv, kind, rect, ink, sp)

    def icon(self, kind, x, y, cv=None, scale=None, ink=None):
        """Draw the top-bar icon `kind` at (x, y), in a 16px box at the scale:
        from the live theme's icon set in `ink` (default `chrome_ink`) where it
        names one (draw_icon), else a 16x16 sprite of the bar's IconSheet. The
        sheet's is the themeable replacement for _glyph on the bar; falls back to _glyph (the 12x12
        bitmap, centered) when the icon sheet/slot is missing, so the bar never crashes
        on a half-wired theme. cv defaults to the system canvas (the bar lives there);
        the running-cart bar passes the game canvas explicitly. The icon scales with
        the canvas's system font scale (#39) so it grows on a larger panel -- the GAME
        canvas is always scale 1, so the cart bar is byte-identical. `scale` overrides
        that with the layout's CHROME scale (#203), which is what the responsive bar
        passes so the sprite fills the tap target the layout sized."""
        cv = cv if cv is not None else self.sys_canvas
        fs = int(scale) if scale else getattr(cv, "font_scale", 1)
        if fs < 1:
            fs = 1
        box = _BAR_ICON * fs
        if self.look.pixel_draw(cv, kind, (x, y, box, box)):
            return
        sp = self.look.icons
        if sp is not None and _iconsets.draw(
                cv, kind, (x, y, box, box),
                self.theme_colors.get("chrome_ink", 7) if ink is None else ink, sp):
            return
        img = self.bar_image(kind)
        if img is not None:
            cv.spr(img, x, y, fs)                        # 16px art upscaled by that scale
        else:
            _ch_ops.glyph(cv, kind, (x, y, _BAR_ICON * fs, _BAR_ICON * fs),
                          self.theme_colors.get("chrome_ink_dim", 6), fs)


def build_console(comp, game, inp, carts, store, carts_root, make_api, wifi,
                  sys_canvas=None, font_scale=1, panel_diagonal_in=None,
                  input_kinds=None, game_canvas=None, built=None, runtimes=None,
                  audio_out=None, can_manage=None, before_slim=None,
                  pointer=None, keyboard=None, first_variant=None,
                  services=None, windowed_wm=None):
    """The console every tier boots (a board's `desktop_spine.build_desktop`,
    the host's `host_app.build_workstation`, the browser's `web_boot.boot`),
    in ONE order; each tier hands in only what differs -- its canvases, its
    input table and the inputs it declares (`inputs`, `use_inputs`), its
    backends (api/audio/wifi), the run canvas factory (`game_canvas`) and its
    hooks:

      built(ws)      the Workstation exists, nothing is wired: what must land
                     before the stored settings apply (a page's zoom, the
                     touch panel a cart's `needs` is held to);
      runtimes(ws)   the cart runtimes by manifest name (an absent key is a
                     runtime this tier lacks);
      before_slim(ws) between the store hookup and the #66 cart diet (the
                     T-Deck's `_with_sd` + OTA updater);
      services(ws)   the tier's links, after the boot loads and before the
                     tier is placed (a board's radio, updaters and web
                     console; the host's loopback net; the browser's cart
                     seams and pin backend).

    `can_manage` defaults to "the store root is known". `first_variant`
    ("dark" or "light") is the theme variant a console with no saved
    `theme_variant` row boots in -- a page's colour scheme; None keeps
    `DEFAULT_VARIANT`, and a saved row always wins. The three boot loads
    (system settings, icon theme, achievements) come before the windowed tier
    (`windowed_wm`, placed where the desk fits: `Workstation.place_tier`), so
    the persisted font scale is applied before the root layout context is
    captured (#73/#58). The home's shelf is read last, over everything the
    tier wired. Returns the Workstation."""
    ws = Workstation(comp, game, inp, carts, sys_canvas=sys_canvas,
                     font_scale=font_scale, panel_diagonal_in=panel_diagonal_in)
    ws.use_inputs(input_kinds)
    if game_canvas is not None:
        ws.make_game_canvas = game_canvas
    if built is not None:
        built(ws)
    ws.make_api = make_api
    if audio_out is not None:
        ws.audio_out = audio_out
    if runtimes is not None:
        ws.runtimes = dict(runtimes(ws) or ())
    import app_perms
    app_perms.wire_tiers(getattr(ws, "runtimes", None))
    ws.carts_store = store
    ws.carts_root = carts_root
    ws.can_manage = (carts_root is not None) if can_manage is None else can_manage
    ws.store.bind()
    ws.wifi = wifi
    if before_slim is not None:
        before_slim(ws)
    ws.carts.slim()   # #66 live-set diet: heavy payloads reload from the store
    if pointer is not None:
        ws.set_pointer(pointer)
        inp.pointer = pointer       # touch-driven carts read it via the api touch()
    # Multiplayer (#65): attach the PlayerRouter to the InputState so btn(name,
    # player)/players() resolve extra controller slots. Slot 0 stays the console's
    # own InputState (zero regression); extra slots stay empty until a transport
    # registers one.
    if getattr(inp, "players", None) is None:
        inp.players = PlayerRouter(inp)
    if keyboard is not None:
        ws.keyboard = keyboard      # the input policy switches it to text (ASCII) mode
        ws.input_policy.attach_keyboard()
    if first_variant in THEME_VARIANTS:
        ws.look.theme_variant = first_variant   # load_system's absent-row default
    ws.spine.load_system()            # #28: system/settings, the theme and its wallpaper
    try:                            # the console's level, the Settings row
        console_volume(int(ws.system.get("volume", 7)))
    except (TypeError, ValueError):
        pass
    ws.look.load_icon_sheet()       # Stage 1: the 16x16 bar IconSheet (theme or baked)
    ws.notices.load_achievements()          # #21: unlocked badges survive reboots
    if services is not None:
        services(ws)
    if windowed_wm is not None:
        ws.windowed_wm = windowed_wm
        ws.place_tier()
    ws.launcher.set_items(ws.home.launcher_view_items())
    return ws
