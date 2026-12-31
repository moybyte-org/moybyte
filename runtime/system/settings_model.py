"""What the desk reads of Settings without building its screen
(settings_layer.py, built when Settings first opens): the row height the
chrome lays out by, the ON/OFF toggles' registry, the level rows and their
verbs (the quick settings' volume, the idle ladder's brightness), the Name's
limits, and About's words (the version, the board), which the About card
and the crash report say too. settings_layer imports each back."""

import ui_font as _ui_font
from audio_session import console_volume


# -- settings-screen geometry: the row height console's Layout scales ---------
_SET_ROW_H = 26

# (The panel colors are the selectable THEME tokens -- chrome.theme_colors,
# picked in Theme and wallpaper; the default is Moy's Day.)


# -- the front page's way back (runtime/shell/front_page.py) ------------------
BACKS = (60, 180, 600, 0)       # what "Back after" offers, seconds; 0: never
OVER_APP = 600                  # at least this long over anything but the home

# -- the settings-toggle registry (#209, console_architecture_2026-08.md 7) ---
#
# ONE declaration per persisted ON/OFF setting. Adding a toggle used to walk
# FIVE hand-kept sites -- the `ws.set_*` verb, the boot apply in load_system,
# the row list below plus its capability splice, the tap dispatch, and the dev
# channel's serial word -- and crisp_pixels walked every one of them in
# 2026-08. Four of the five are this table now, read by console.py (the flat
# defaults, the boot apply and the persistence tail) and dev_channel.py (the
# serial words). What is deliberately NOT here is what each toggle uniquely
# DOES: the phase reset, the canvas hook, the keyboard hand-over stay written
# out in the `set_*` method the entry NAMES. The registry declares; it does not
# absorb.
#
# Per entry:
#   key      the ONE name -- the system/settings key, the flat `ws.<key>` mirror,
#            and the Settings row's dispatch key. All six were already the same
#            string in three places; the registry is what pins that.
#   label    the row text. THIS ORDER IS THE ON-SCREEN ORDER (the block sits
#            below NAME, above the injected web/OTA rows).
#   default  the value before system/settings is read, and the fallback when the
#            store says nothing about this key.
#   setter   the `ws` verb every path goes through. Never a raw attribute
#            write -- a toggle that only set its mirror would skip its apply.
#   gate     None, or a predicate answering "can this BOARD serve it". The
#            gates are per-board / per-service and are EXPRESSED, not
#            flattened: a falsey gate hides the row (which is what keeps the
#            other tiers' frozen Settings pixels) and declines the serial word.
#            It never quietly turns the toggle into a no-op that still reports
#            ON -- `set_two_player` is the honest end of the same rule, and
#            reports OFF whatever it is told when no second keyboard exists.
#   dev      the dev-channel word, or None. `diag_live` has none ON PURPOSE:
#            `diag` is not a plain toggle over there (it drives perf_capture
#            and the FPS chip along with the gate), so it stays written out.
#
# Every entry renders as the "diag" row kind: a generic ON/OFF that reads the
# flat mirror by name. Which is the other half of the contract -- the mirrors
# stay FLAT ATTRIBUTES and this table never becomes a read path. Both WMs read
# `show_fps` on every painted game frame on all three boards, and a dict lookup
# there would buy a boot-time convenience at a per-frame price.


def _gate_crisp_scale(ws):
    """GAME PICTURE exists only where the hardware scaler is fixed bilinear
    (the P4's PPA, the one such tier); every other composite is nearest
    already, and the canvas hook is how a board says so."""
    return getattr(ws.sys_canvas, "set_crisp_scale", None) is not None


def _gate_pad_top(ws):
    """TOUCH CONTROLS where a finger plays."""
    return ws.tpad.available()


def _gate_front_bar(ws):
    """HIDE THE TOP BAR where an installed app can be the front page."""
    return ws.front_page.there()


def _gate_usb_pad(ws):
    """USB GAMEPAD where the USB host's port is the dev channel's
    (`ws.usb_gamepad`, device/wire_input.py); a P4 reads its pads from the
    start and has none."""
    return getattr(ws, "usb_gamepad", None) is not None


def _gate_phone_keys(ws):
    """PHONE KEYBOARD on a browser page a finger drives, which brings the
    phone's own keyboard (`PageLink.sys_keys`)."""
    page = getattr(ws, "page", None)
    return page is not None and page.sys_keys


def _gate_card(ws):
    """USE SD CARD where the board has a card slot and keeps the switch
    where its start reads it (`SettingsToggles.card_keep`)."""
    return ws.toggles.card_keep() is not None


SETTINGS_TOGGLES = (
    # STEADY (#217): the tick model's one knob. A GAME's logic always runs at
    # its declared rate; its draw runs on an integer divisor the Player picks
    # from what draw frames cost. ON, the divisor is re-decided once every
    # couple of seconds with hysteresis, so a cadence holds through a hitch
    # and a heavy menu does not condemn the game; OFF (FREE) it follows load
    # on every draw frame and judders at transitions. Default ON.
    ("steady", "STEADY", True, "set_steady", None, "steady"),
    # GAME PICTURE's Sharp (#204): nearest-neighbour composite of the palette-based
    # game -- every cart drawn through the canvas, and a compiled cart's
    # palette frames -- instead of the PPA's fixed-bilinear scaler; a compiled
    # cart's direct-colour (blit565) frame keeps the bilinear scale either
    # way. Sits by STEADY -- both are play-time quality/perf trades. Default
    # OFF: smooth is the shipped behaviour, and the trade is sharp pixel art
    # against a real per-frame CPU cost the async PPA path does not pay.
    ("crisp_pixels", "GAME PICTURE", False, "set_crisp_pixels",
     _gate_crisp_scale, "crisp"),
    # ...and its Large: a full-screen game as large as fits with its shape kept, by
    # sixteenths, in place of the largest whole step
    # (`FullscreenStackWM.game_place`). Settings shows the two as one row,
    # Game picture: Normal (neither), Sharp (crisp_pixels), Large.
    ("game_large", "GAME PICTURE", False, "set_game_large",
     _gate_crisp_scale, "large"),
    # TOUCH CONTROLS (runtime/shell/touch_pad.py, ON TOP): the stick beside
    # the game, or over its picture at full size. None stored is the board's
    # own (`SettingsToggles.pad_top_default`).
    ("pad_top", "TOUCH CONTROLS", False, "set_pad_top", _gate_pad_top, "padtop"),
    # HIDE THE TOP BAR (runtime/shell/hidden_bar.py): over a front page at full screen.
    ("front_bar", "HIDE THE TOP BAR", True, "set_front_bar", _gate_front_bar, None),
    # SHOW FPS: the in-game FPS chip (default OFF: it costs
    # about 1.6 ms a frame on the T-Deck, #249). It rides the GAME canvas and
    # its composite scale, so on a small-canvas cart (celeste) it draws 2x big
    # -- which is what prompted the off switch. Purely cosmetic: the perf
    # fields keep updating and PERF DIAG is untouched.
    ("show_fps", "SHOW FPS", False, "set_show_fps", None, None),
    # PERF DIAG (#68 "kid mode" gate): OFF (the kid default) writes nothing
    # periodic on any board -- no PERF line, no T-Deck diag tick, no audio
    # rate lines, no deep capture meters, no periodic diag->SD write -- because
    # a player FEELS each of them on device, the lines as garbage the collector
    # stops the frame for (owner call 2026-09-30). The RAM ring still collects
    # EVENTS (boot, errors, hitches) and flushes on crash / cart exit, so "play
    # -> crash -> read diag.log" works either way. The board loop reads
    # ws.diag_live each cycle, so a flip lands within a frame; a tool that
    # reads PERF turns it on and puts it back. Host: nothing to gate.
    ("diag_live", "PERF DIAG", False, "set_diag_live", None, None),
    # DIAG SD LOG (#68 follow-up, owner call 2026-07-08): the periodic
    # diag->SD write is its OWN gate -- PERF DIAG ON + this OFF = serial-only
    # measurement with no 20s sdflush stutter. ON restores the offline
    # play-then-read-diag.log workflow. Crash/cart-exit flushes stay
    # unconditional either way (the safety net).
    ("diag_sd", "DIAG SD LOG", False, "set_diag_sd", None, None),
    # USB GAMEPAD (runtime/system/usb_gamepad.py): a pad on the USB port of a
    # board whose port is its dev channel (the S3 handhelds), the serial
    # console gone while it is on. Its setter keeps no copy, so every start
    # comes up OFF (the PHY is the dev channel's at a start) and the boot
    # apply and a page's sync turn nothing on. A row of General's, under
    # USB drive.
    ("usb_pad", "USB GAMEPAD", False, "set_usb_pad", _gate_usb_pad, None),
    # BOOT ANIMATION: the start's animation and its chime (native/moy_kernel/
    # moy_boot.h's THE BOOT ANIMATION; the browser page's too). Default ON;
    # OFF, first light draws the still logo. A row of General's, after its
    # others.
    ("boot_anim", "BOOT ANIMATION", True, "set_boot_anim", None, None),
    # PHONE KEYBOARD: a phone's browser page types on the phone's own
    # keyboard, which lies over the page's foot (console_osk.py, THE PHONE'S
    # OWN KEYBOARD; owner, 2026-12-22). Default ON; OFF, Moybyte's keys dock
    # there as on a touch board. A row of General's, on such a page.
    ("phone_keys", "PHONE KEYBOARD", True, "set_phone_keys", _gate_phone_keys, None),
    # USE SD CARD: whether a start mounts the card in the slot. Kept in the
    # board's own NVS, where the start reads it before any store opens, and
    # never in system/settings, which lives on the store it chooses. OFF, the
    # store is the internal flash's and the card is never brought up; a flip
    # takes effect at the next start, which the row says. A row of
    # General's, on a board with a card slot.
    ("use_card", "USE SD CARD", True, "set_use_card", _gate_card, None),
)


# The level rows, by system/settings key: (lowest, highest, the value with none
# stored). Volume is the console's level (`audio_session.console_volume`,
# the one the boot applies and the dev channel's `vol` sets); Brightness is
# the panel light's, which the idle ladder applies at boot and on a change.
LEVELS = {"volume": (0, 7, 7), "brightness": (0, 7, 4)}
NAME_MAX = 16                 # the Name row's bytes
# The caption under the read-only Name where nothing can type (D-24's
# interim words, `Text.can_type`).
NAME_NO_KEYBOARD = "Pair a keyboard to change"

def level(ws, key):
    """A level row's (value, lowest, highest): the stored value, else the
    row's default, held in its range."""
    lo, hi, dflt = LEVELS[key]
    try:
        v = int(ws.system.get(key, dflt))
    except (TypeError, ValueError):
        v = dflt
    return max(lo, min(hi, v)), lo, hi


def set_level(ws, key, v):
    """Store a level row's value, held in its range; VOLUME also sets the
    console's level, which every audio session mixes at (a board's kernel
    keeps it for its boot chime, a browser page for its next start's:
    `PageLink.volume`), and BRIGHTNESS the panel's light where the board's
    dims (the idle ladder's)."""
    lo, hi, _dflt = LEVELS[key]
    v = max(lo, min(hi, int(v)))
    ws.system.set(key, v)
    if key == "volume":
        console_volume(v)
        page = getattr(ws, "page", None)
        if page is not None:
            page.volume(v)
    elif key == "brightness":
        lad = getattr(ws, "idle_ladder", None)
        if lad is not None:
            lad.brightness(v)


def set_toggle(ws, key, on):
    """Flip the switch of a SETTINGS_TOGGLES row to `on`, as its row does."""
    for row in SETTINGS_TOGGLES:
        if row[0] == key:
            getattr(ws.toggles, row[3])(on)


# About's words (the version, the board), which the About card and the
# crash report say too.
_CHANNELS = {"stable": "Stable", "unstable": "Beta"}


def version_words(updater, channel):
    """The firmware's version and its update `channel` as About says them
    ("0.8 · Stable"), None where the console has no `updater` (the host)."""
    if updater is None:
        return None
    try:
        v = str(updater.version_label())
    except Exception:  # noqa: BLE001
        return None
    ch = _CHANNELS.get(channel)
    return v + " · " + ch if ch else v


def update_words(updater, offered):
    """About's Updates row: the version a check found ready (`offered`),
    else up to date; on a board whose next image goes on by cable (one app
    slot, moy_ota's `site`) it says so, either way."""
    site = getattr(updater, "site", None)
    if site is not None and site():
        return ("%s is out, by cable" % offered) if offered else "Updates by cable"
    return ("%s is ready" % offered) if offered else "Up to date"


def board_words(name):
    """A board's name as the ui face can draw it: its inch mark (″) a
    straight quote where the face has none."""
    if name and "″" in name and not _ui_font.face_draws("ui", name):
        return name.replace("″", '"')
    return name


def board_of():
    """This image's board (`[board] ota`), None off a board."""
    try:
        import moy_ota
    except ImportError:
        return None
    return getattr(moy_ota, "BOARD", None)


def board_name():
    """This board's name as About says it, None off a board (the host)."""
    try:
        import moy_ota
    except ImportError:
        return None
    board = getattr(moy_ota, "BOARD", None)
    names = getattr(moy_ota, "BOARD_NAMES", None) or {}
    return board_words(names.get(board, str(board))) if board else None
