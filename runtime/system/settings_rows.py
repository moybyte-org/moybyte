# Map (grep -n a name to jump there):
#   rows_read           what each row says, and which rows this console has
#   _front              ...the front page's
#   _kids               the kids desk's rows
#   _act                what a row's answer calls
#   rows_page           the rows themselves, by group
#   RowsPage            the page's host in `SettingsLayer`
"""Settings' rows page as a `uitree` build, which `SettingsLayer` hosts on
its rows' host (`RowsPage`): the captioned groups of rows, a row for each
setting this board has, then About.

A row a board lacks (the Bluetooth keyboard, the idle ladder's rungs, the
web console, the update flows, the C6, the USB drive, the last crash, a
gated toggle, the theme package's Layout) is a condition over a bool
`rows_read` takes from `SettingsLayer._settings_rows()`, which stays the
one place a capability decides a row. The host offers every value the rows
show to the page when one may have moved (`RowsPage.poll`), no handler
run; a row's answer calls into the layer (`uitree_app.env()`): its pages,
its level and action verbs, the console's setters.

The Name is a commit field: typed into a draft, stored by Enter (focus then
goes to the row above), by focus leaving it and by every way out of
Settings (`RowsPage.leave`). Where nothing can type it shows read-only,
with its note under the group.
"""

import uitree as ui
import uitree_app
from ticks import _ticks_ms, _ticks_diff
import ssh_service as _ssh
import wallclock as _wc
from idle_ladder import ROWS as IDLE_ROWS, STEPS as IDLE_STEPS, DIM, saver_now, savers
from settings_model import BACKS, OVER_APP, SETTINGS_TOGGLES, LEVELS, NAME_MAX, NAME_NO_KEYBOARD, update_words
from settings_layer import say, _capital, _idle_word, _SIZES, _HOME_WORDS, _STABLE_BETA

TOGGLES = tuple((t[0], say(t[1]), t[3]) for t in SETTINGS_TOGGLES)    # (state, label, verb)
GATED = tuple(t[0] for t in SETTINGS_TOGGLES if t[4] is not None)
LABELS = dict((t[0], t[1]) for t in TOGGLES)
OWN = ("crisp_pixels", "game_large", "pad_top")     # their rows, Game picture and Touch controls, have their own states
BACK_SECS = tuple(str(n) for n in BACKS)
SECS = ("screen", "look", "games", "phone", "storage", "access", "updates", "console", "dev")
PANES = ("quick",) + SECS
EVERYDAY = ("grown_up", "volume", "brightness", "wifi", "bluetooth")
HOMES = ("theme", "carousel", "grid", "icons")
CHANNELS = ("stable", "beta")
IDLE = tuple((key, say(text)) for key, _rung, text, _d in IDLE_ROWS)
STEP_WORDS = tuple(str(t) for t in IDLE_STEPS)

# the rows a console adds or lacks, by the row key `_settings_rows()` names them with
CAPS = ("wifi", "brightness", "bluetooth", "layout_theme", "crash", "usb_drive", "webhost", "update", "ota_channel",
        "update_c6", "idle_dim", "idle_blank", "offline", "password", "screen", "computers")
FRONT_FAILED = "%s is off: it failed twice at the start."
SCREENS = ("portrait", "landscape")
PICTURES = ("normal", "sharp", "large")
PICTURE_SAID = {"normal": "The usual size", "sharp": "The usual size, hard edges",
                "large": "As big as fits, a bit softer"}
PICTURE_WORD = {"normal": "Normal picture", "sharp": "Sharp picture", "large": "Large picture"}

s = ui.state(
    wifi_word="", wifi_sig=-1, wifi_tone="",
    bt_word="", theme_title="", tz_place="", saver_word="", has_savers=False, crash_word="", web_word="", web_why="", trial="",
    web_on=False, web_live=False, has_browser=False,
    usb_pad_word="", usb_pad_said=False,
    offline_word="", offline_why="",
    paired_words="", ach_words="", pw_word="", svc_word="", pc_word="",
    sizes=ui.model(key="v", v="", word=""),
    font_scale=ui.row_of("sizes"),
    has_sizes=False,
    zooms=ui.model(key="v", v="", word=""),
    zoom=ui.row_of("zooms"),
    has_zoom=False,
    has_home_style=True,
    kept_carts="",
    has_kept_carts=False,
    fast_word="", has_fast=False,
    layouts=ui.model(key="v", v="", word=""),
    layout_theme=ui.row_of("layouts"),
    home_style=ui.enum(*HOMES, init="theme"),
    fronts=ui.model(key="v", v="", word=""),
    front=ui.row_of("fronts"),
    front_back=ui.enum(*BACK_SECS, init="180"),
    front_back_said="",         # "" where it never comes back
    front_off="",               # why the page last picked is off
    has_front=False, has_start_in=False,        # an app that can be the front page; what the console starts in
    screen=ui.enum(*SCREENS, init="portrait"), screen_moved=False,
    game_picture=ui.enum(*PICTURES, init="normal"), picture_said="",
    pad_side=ui.enum("beside", "top", init="beside"),
    pad_over=ui.enum("off", "top", init="off"), pad_fills=False,    # where a game fills the glass
    volume=0, brightness=0,
    ota_channel=ui.enum(*CHANNELS, init="stable"),
    name="", name_shown="", name_hint="", can_type=True,
    about=ui.model(key="label", label="", value=""),
    battery=0, has_battery=False, has_backups=False,
    kids=False,                 # the kids desk: its harmless rows alone
    kids_on=False,              # mirrors `kids` for the Kids desk toggle
    has_glance=False,
    has_update_ready=False, update_ready_word="",
    storage_tone="",
    sec=ui.enum(*PANES, init="quick"), sec_name="Quick",    # the section shown in the right pane
    quick_row=ui.model(key="id", id="", name=""),
    quick_at=ui.row_of("quick_row"),
    secs=ui.model(key="id", id="", name="", sub="", word="", short="", mark="", count="", tone=""),
    sec_at=ui.row_of("secs"),   # ...the one marked, "" where Quick is open or it is a page of its own
    free_label="", free_word="",
    **dict([("has_" + k, False) for k in CAPS + GATED if k != "game_large"]
           + [(t[0], False) for t in TOGGLES if t[0] not in OWN]
           + [(k, ui.enum(*STEP_WORDS, init=STEP_WORDS[0])) for k, _l in IDLE]))


ui.derive("two", cond="@desk && @wide")
ui.derive("bar_hides", cond="has_front_bar && (has_front || has_start_in)")
ui.derive("has_sleep", cond="has_idle_dim || has_idle_blank")
ui.labels("homes", dict(zip(HOMES, _HOME_WORDS)))
ui.labels("screens", {"portrait": "Portrait", "landscape": "Landscape"})
ui.labels("pictures", {"normal": "Normal", "sharp": "Sharp", "large": "Large"})
ui.labels("sides", {"beside": "Beside", "top": "On top"})
ui.labels("overs", {"off": "Off", "top": "On top"})
ui.labels("channels", dict(zip(CHANNELS, _STABLE_BETA)))
ui.labels("backs", dict((str(n), _idle_word(n) if n else "Never") for n in BACKS))
ui.labels("idle", dict((str(t), _idle_word(t)) for t in IDLE_STEPS))


# -- what the rows show, offered to the page (`RowsPage.poll`) ---------------------

def _model(got, last, name, rows):
    """A model's rows offered as another list when they move (an equal
    model write is a new version: the page's gen would move)."""
    if last.get(name) != rows:
        last[name] = rows
        got[name] = [dict(r) for r in rows]


def _words(sl, kept, got):
    ws = sl.ws
    w = sl._wifi.station()
    ssid = None
    if w is not None:
        try:
            connected, ssid, _ip = w.status()
            ssid = ssid if connected else None
        except Exception:  # noqa: BLE001
            ssid = None
    if kept.get("ssid", ()) != ssid:
        kept["ssid"] = ssid
        kept["wifi_word"] = str(ssid)[:16] if ssid else "Not connected"
        kept["wifi_sig"] = 3 if ssid else -1
        kept["wifi_tone"] = "" if ssid else "danger"
    got["wifi_word"] = kept["wifi_word"]
    got["wifi_sig"] = kept["wifi_sig"]
    got["wifi_tone"] = kept["wifi_tone"]
    bt = sl._bt_service()
    if bt is not None:
        try:
            enabled, state, name, _preferred, _error = bt.settings_status()
        except Exception:  # noqa: BLE001 -- a radio hiccup reads Off
            enabled, state, name = False, "error", None
        if kept.get("bt_on", ()) != enabled or kept.get("bt_state") != state or kept.get("bt_name", ()) != name:
            kept["bt_on"], kept["bt_state"], kept["bt_name"] = enabled, state, name
            kept["bt_word"] = (str(name)[:12] if name else state[:1].upper() + state[1:]) if enabled else "Off"
        got["bt_word"] = kept["bt_word"]
    name, variant = ws.look.theme_name, ws.look.theme_variant
    if kept.get("theme") != name or kept.get("variant") != variant:
        kept["theme"], kept["variant"] = name, variant
        kept["theme_title"] = sl._theme_title()
    got["theme_title"] = kept["theme_title"]
    zone = _wc.zone()
    if kept.get("zone", ()) is not zone:
        kept["zone"] = zone
        kept["tz_place"] = _wc.place(zone)
    got["tz_place"] = kept["tz_place"]
    carts, gen = ws.carts, ws.system.gen()
    if kept.get("saver_gen", -1) != gen or kept.get("saver_carts", -1) != carts.gen \
            or kept.get("saver_titled", -1) != carts.titled:
        kept["saver_gen"], kept["saver_carts"], kept["saver_titled"] = gen, carts.gen, carts.titled
        now = saver_now(ws)
        kept["has_savers"] = bool(savers(ws))
        kept["saver_word"] = "Game covers" if now is None else str(now[0].get("title") or "?")
    got["has_savers"], got["saver_word"] = kept["has_savers"], kept["saver_word"]
    if got["has_crash"]:
        got["crash_word"] = sl.crash_word()
    if got["has_usb_pad"]:
        got["usb_pad_word"] = ws.usb_gamepad.word           # UsbGamepad's status line
        got["usb_pad_said"] = bool(got["usb_pad_word"])
    if got["has_webhost"]:
        web = ws.web
        got["web_live"] = web.serving()
        got["web_on"] = got["web_live"] or web.joining() or web.switched_on()
        got["web_word"] = web.label() if got["web_live"] else "Off"
        got["web_why"] = web.why()
    if got["has_offline"]:
        got["offline_word"] = ws.console_offline.word()
        got["offline_why"] = ws.console_offline.why()
    got["paired_words"] = sl._paired_words
    got["pw_word"] = sl._pw_word
    got["svc_word"] = sl._svc_word
    got["pc_word"] = sl._pc_word


def _page_gen(ws):
    page = ws.page
    return page.gen if page is not None else 0


GROWN = ("wifi", "bluetooth", "screen", "use_card")     # no row of the kids desk: `has_` them says so
_HAS = tuple(("has_" + k, k) for k in CAPS + GATED if k != "game_large")    # (the state, the row key it asks for)
_SWITCHES = tuple(t[0] for t in TOGGLES if t[0] not in OWN)
_SCALE_WORD = dict((f, str(f)) for f in _SIZES)
_STEP_WORD = dict((t, str(t)) for t in IDLE_STEPS)
_IDLE_RUNGS = tuple((key, rung) for key, rung, _text, _d in IDLE_ROWS)


def rows_read(sl, page):
    """Every value the rows show, into `page.got` (`RowsPage.poll`). A board
    pays for each string, tuple and list a read makes, so what is read from a
    source that has not moved (the rows the layer offers, the settings rows'
    gen, the look, the wifi's answer) is the value kept from the last read."""
    ws = sl.ws
    kept, got, last = page.kept, page.got, page.last
    rows = sl._settings_rows()                  # memoized by the layer: the same tuple until a row comes or goes
    if kept.get("rows") is not rows:
        kept["rows"] = rows
        kept["keys"] = tuple(r[0] for r in rows)
    keys = kept["keys"]
    kids = got["kids"] = ws.who.kids
    for name, k in _HAS:
        got[name] = k in keys and not (kids and k in GROWN)
    trial = getattr(ws.updater, "trial", None)
    got["trial"] = (trial.words() or "") if trial is not None else ""
    _words(sl, kept, got)
    for name in _SWITCHES:
        got[name] = bool(getattr(ws, name, False))
    got["game_picture"] = ws.toggles.game_picture()
    got["picture_said"] = PICTURE_SAID[got["game_picture"]]
    got["pad_side"] = "top" if ws.pad_top else "beside"
    got["pad_over"] = "top" if ws.pad_top else "off"
    got["pad_fills"] = ws.panel_wh[0] <= 320 and ws.panel_wh[1] <= 240
    look = ws.look
    offered = look.font_scales()                # the sizes this glass fits, one rule's
    if kept.get("sizes") is not offered:
        kept["sizes"] = offered
        _model(got, last, "sizes", tuple((("v", str(f)), ("word", _SIZES[f])) for f in offered))
        got["has_sizes"] = len(offered) > 1
    got["font_scale"] = _SCALE_WORD.get(look.font_scale, "1")
    # UI SIZE, a zoomed glass's (the browser page's, `Appearance.zoom_glass`):
    # Auto, then each percent of the CSS pixel the page's screen offers.
    got["has_zoom"] = look.zoom is not None
    if got["has_zoom"]:
        if kept.get("zooms") is not look.zooms:
            kept["zooms"] = look.zooms
            _model(got, last, "zooms", tuple((("v", str(z)), ("word", "%d%%" % z if z else "Auto"))
                                  for z in look.zooms))
        got["zoom"] = str(look.zoom)
    # Where the browser page keeps the carts (`Workstation.page`'s word).
    tab = getattr(ws, "page", None)
    got["kept_carts"] = tab.kept if tab is not None else ""
    got["has_kept_carts"] = bool(got["kept_carts"]) and not kids
    # The fast console (the board's https origin, loader.html): on where
    # this page is it, offered where its board has it and it is an iPhone's.
    fast = tab.fast if tab is not None else 0
    got["has_fast"] = not kids and (fast == 2 or fast == 1 and tab.ios)
    got["fast_word"] = "On" if fast == 2 else "Off"
    if got["has_layout_theme"]:
        pick = look.layout_theme()
        if kept.get("lgen", -1) != look.layout_gen or kept.get("lpick", ()) != pick:
            kept["lgen"], kept["lpick"] = look.layout_gen, pick
            vals = (None,) + tuple(look.layout_choices())
            if pick is not None and pick not in vals:
                vals = vals + (pick,)
            _model(got, last, "layouts", tuple((("v", "" if c is None else c),
                                     ("word", "Theme" if c is None else _capital(str(c)))) for c in vals))
        got["layout_theme"] = "" if pick is None else pick
    pick = look.home_style()
    got["home_style"] = "theme" if pick is None else pick
    # Home style arranges the full-screen home: the desk's has none (its
    # Projects window draws the console home's design whatever the style),
    # nor the kids desk's (its own arrangement, `Home.set_home_arrangement`)
    got["has_home_style"] = getattr(ws.wm, "mode", None) != "desktop" and not ws.who.arrangement
    _front(ws, kept, got, last)
    got["screen_moved"] = False
    if got["has_screen"]:
        now, nxt = ws.toggles.screen()
        got["screen"] = nxt
        got["screen_moved"] = nxt != now
    gen = ws.system.gen()
    if kept.get("gen", -1) != gen or kept.get("system") is not ws.system:
        kept["gen"], kept["system"] = gen, ws.system      # the settings rows moved: read again
        kept["volume"] = sl.level("volume")[0]
        kept["brightness"] = sl.level("brightness")[0]
        kept["front_back"] = str(ws.front_page.back_secs())
        kept["name"] = str(ws.system.get("name", "") or "")
        kept["name_shown"] = _ssh.name(ws)
    got["volume"] = kept["volume"]
    got["brightness"] = kept["brightness"]
    if got["has_idle_blank"]:
        now = ws.idle_ladder.rungs()            # one read a frame: each value() is a tuple of its own
        for key, rung in _IDLE_RUNGS:
            got[key] = _STEP_WORD.get(now[rung], STEP_WORDS[0])
    if got["has_ota_channel"]:
        got["ota_channel"] = "beta" if ws.toggles.ota_channel() == "unstable" else "stable"
    got["can_type"] = bool(ws.text.can_type())
    got["name"] = kept["name"]
    got["front_back"] = kept["front_back"]
    got["front_back_said"] = BACK_SAID if kept["front_back"] != "0" else ""
    got["name_shown"] = kept["name_shown"]
    lvl = ws.battery_level()
    got["has_battery"] = lvl is not None
    # the console's own store, or that of the one serving this page; a browser's
    # own carts leave it through its page
    got["has_backups"] = not kids and (ws.backup_link is not None or getattr(ws, "cart_keep", None) is None
                                       and getattr(ws, "cart_home", None) is None)
    got["battery"] = lvl or 0
    a, t = ws.ach.count(), ws.ach.total()
    if kept.get("ach", -1) != a or kept.get("ach_total", -1) != t:
        kept["ach"], kept["ach_total"] = a, t
        kept["ach_words"] = "%d of %d" % (a, t)
    got["ach_words"] = kept["ach_words"]
    if kept.get("about") is not sl._about:
        kept["about"] = sl._about
        free = sl._storage_word()               # its fact is Storage's, the rest This console's
        free_val = dict(sl._about).get(free, "")
        kept["free"] = free, free_val
        kept["storage_low"] = _is_low_storage(free_val)
        kept["ver_word"] = dict(sl._about).get("Version", "")
        about_rows = tuple((("label", k), ("value", v)) for k, v in sl._about if k != free)
        kept["has_about"] = bool(about_rows)
        _model(got, last, "about", about_rows)
    got["free_label"], got["free_word"] = kept["free"]
    got["storage_tone"] = "danger" if kept.get("storage_low") else ""
    got["kids_on"] = kids
    got["has_glance"] = not kids
    offered = getattr(ws.update_ui, "offered", None)
    got["has_update_ready"] = bool(offered) and not kids
    if kept.get("offered", ()) != offered:
        kept["offered"] = offered
        kept["update_ready_word"] = ("%s ready" % offered) if offered else ""
    got["update_ready_word"] = kept["update_ready_word"]
    _sections(sl, ws, page, page.two)


def _is_low_storage(free_word):
    """True when free_word reports less than 256 MB free."""
    if not free_word:
        return False
    if free_word.endswith(" KB free"):
        return True
    if free_word.endswith(" MB free"):
        try:
            return float(free_word[:-8]) < 256.0
        except ValueError:
            return False
    return False


def _join_sub(parts):
    """Join up to three non-empty item words with a capital first letter."""
    out = []
    for p in parts:
        if p:
            out.append(p)
            if len(out) == 3:
                break
    if not out:
        return ""
    s_ = ", ".join(out)
    return s_[:1].upper() + s_[1:]


def _sections(sl, ws, page, two):
    """The sections with a row here, each with its one-line summary of what
    is really inside it on this console (or its live alert when one waits)."""
    kept, got, kids = page.kept, page.got, page.got["kids"]
    offered = getattr(ws.update_ui, "offered", None)
    rows = []

    # 1. Screen
    if got["has_screen"] or got["has_idle_dim"] or got["has_idle_blank"]:
        sub = _join_sub((
            "rotation" if got["has_screen"] else "",
            "dim" if got["has_idle_dim"] else "",
            "screensaver" if got["has_idle_blank"] else "",
        ))
        rows.append((("id", "screen"), ("name", SEC_NAMES["screen"]), ("sub", sub),
                     ("word", ""), ("short", ""), ("mark", ""), ("count", ""), ("tone", "")))

    # 2. Home and look
    sub = _join_sub((
        "theme",
        "text size" if got["has_sizes"] else ("zoom" if got["has_zoom"] else ("home style" if got["has_home_style"] else "")),
        "startup",
    ))
    rows.append((("id", "look"), ("name", SEC_NAMES["look"]), ("sub", sub),
                 ("word", ""), ("short", ""), ("mark", ""), ("count", ""), ("tone", "")))

    # 3. Games
    g_parts = []
    if got["has_crisp_pixels"]:
        g_parts.append("picture")
    if got["has_pad_top"]:
        g_parts.append("controls")
    if got["has_usb_pad"]:
        g_parts.append("gamepad")
    if len(g_parts) < 3:
        g_parts.append("speed")
    if len(g_parts) < 3:
        g_parts.append("FPS")
    if len(g_parts) < 3:
        g_parts.append("achievements")
    rows.append((("id", "games"), ("name", SEC_NAMES["games"]), ("sub", _join_sub(g_parts)),
                 ("word", ""), ("short", ""), ("mark", ""), ("count", ""), ("tone", "")))

    # 4. Phone and PC
    has_phone = ((got["has_webhost"] or got["has_offline"] or got["has_usb_drive"]) and not kids
                 or got["has_phone_keys"] or got["has_fast"])
    if has_phone:
        if got["has_webhost"] and got["web_live"] and not kids:
            sub = "Browser console on"
        elif got["has_usb_drive"] and not kids and sl._usb_on():
            sub = "USB drive on"
        else:
            sub = _join_sub((
                "connect phone" if (got["has_webhost"] and not kids) else "",
                "browser" if (got["has_webhost"] and not kids) else "",
                "USB" if (got["has_usb_drive"] and not kids) else "",
                "offline" if (got["has_offline"] and not kids) else "",
                "iPhone" if got["has_fast"] else "",
                "keyboard" if got["has_phone_keys"] else "",
            ))
        rows.append((("id", "phone"), ("name", SEC_NAMES["phone"]), ("sub", sub),
                     ("word", ""), ("short", ""), ("mark", ""), ("count", ""), ("tone", "")))

    # 5. Storage and backups
    if got["free_word"] or got["has_kept_carts"] or got["has_use_card"] or got["has_backups"]:
        if kept.get("storage_low"):
            sub = "Almost full (%s)" % got["free_word"].replace(" free", "")
            mark, tone = "warn", "danger"
        else:
            sub = _join_sub((
                "SD card" if got["has_use_card"] else ("free space" if got["free_word"] else ""),
                "carts" if got["has_kept_carts"] else "",
                "backups" if got["has_backups"] else "",
            ))
            mark, tone = "", ""
        rows.append((("id", "storage"), ("name", SEC_NAMES["storage"]), ("sub", sub),
                     ("word", ""), ("short", ""), ("mark", mark), ("count", ""), ("tone", tone)))

    # 6. Kids and access
    if not kids:
        sub = _join_sub((
            "Kids desk",
            "password" if got["has_password"] else "",
            "apps",
            "SSH" if got["has_computers"] else "",
        ))
        rows.append((("id", "access"), ("name", SEC_NAMES["access"]), ("sub", sub),
                     ("word", ""), ("short", ""), ("mark", ""), ("count", ""), ("tone", "")))

    # 7. Updates
    if not kids and (got["has_update"] or got["has_ota_channel"] or got["has_update_c6"] or got["trial"]):
        if offered:
            sub = got["update_ready_word"]
            short = sub
            mark = "spark"
            tone = "accent"
        else:
            has_sys = got["has_ota_channel"] or got["has_update"]
            if has_sys and got["has_update_c6"]:
                sub = "System and Wi-Fi updates"
            elif has_sys:
                sub = "System updates"
            elif got["has_update_c6"]:
                sub = "Wi-Fi chip updates"
            else:
                sub = "System updates"
            short = ""
            mark = ""
            tone = ""
        rows.append((("id", "updates"), ("name", SEC_NAMES["updates"]), ("sub", sub),
                     ("word", ""), ("short", short), ("mark", mark), ("count", ""), ("tone", tone)))

    # 8. This console
    if not kids or got["has_battery"] or kept.get("has_about"):
        if not kids:
            sub = _join_sub((
                "name",
                "time zone",
                "battery" if got["has_battery"] else ("version" if kept.get("ver_word") else "licences"),
            ))
        else:
            sub = _join_sub((
                "battery" if got["has_battery"] else "",
                "version" if kept.get("ver_word") else "",
            ))
        rows.append((("id", "console"), ("name", SEC_NAMES["console"]), ("sub", sub),
                     ("word", ""), ("short", ""), ("mark", ""), ("count", ""), ("tone", "")))

    # 9. Developer
    if not kids:
        if got["diag_live"]:
            sub, mark, tone = "Logging on", "warn", "danger"
        else:
            sub = _join_sub(("logs", "performance", "crashes" if got["has_crash"] else ""))
            mark, tone = "", ""
        rows.append((("id", "dev"), ("name", SEC_NAMES["dev"]), ("sub", sub),
                     ("word", ""), ("short", ""), ("mark", mark), ("count", ""), ("tone", tone)))

    _model(got, page.last, "secs", tuple(rows))
    got.pop("sec", None)
    got.pop("sec_name", None)
    if two:
        sec_now = s.sec
        if sec_now != "quick" and not any(r[0][1] == sec_now for r in rows):
            sec_now = "quick"
            got["sec"] = "quick"
            got["sec_name"] = "Quick"
        got["quick_at"] = "quick" if sec_now == "quick" else ""
        got["sec_at"] = "" if sec_now == "quick" else sec_now
    else:
        got["quick_at"] = ""
        got["sec_at"] = ""


def _front(ws, kept, got, last):
    """The front page's rows: the home, and each app that can be it."""
    fp = ws.front_page
    carts, pick = ws.carts, fp.picked()
    key, off = kept.get("front"), ws.autorun.failed_front() if pick is None else None
    if key is None or key[0] != carts.gen or key[1] != carts.titled or key[2] != pick or key[3] != off:
        kept["front"] = (carts.gen, carts.titled, pick, off)
        kept["front_off"] = "" if off is None else FRONT_FAILED % next(
            (c.get("title") for c in fp.choices() if c["id"][:23] == off), off.split(".", 1)[-1])
        vals = [("", "Desk" if hasattr(ws.wm, "windows") else "Home")]
        vals += [(c["id"], str(c.get("title") or c["id"])) for c in fp.choices()]
        kept["fronts"] = len(vals) > 1
        if pick is not None and pick not in [v for v, _w in vals]:
            vals.append((pick, pick.split(".", 1)[-1]))     # not here (any more)
        _model(got, last, "fronts", tuple((("v", v), ("word", w)) for v, w in vals))
        kept["front_pick"] = pick or ""
        kept["starts"] = len(vals) > 1
        kept["start_word"] = dict(vals).get(pick or "", "")
    got["has_front"] = kept["fronts"] and ws.who.front_page
    got["has_start_in"] = kept["starts"] and ws.who.front_page and fp.offered()
    got["front"] = kept["front_pick"]
    if not got["has_start_in"]:
        kept["start_word"] = ""
    got["front_off"] = kept["front_off"]


def rows_opened():
    if not s.name_hint:
        s.name_hint = _ssh.default_name()
    if not len(s.quick_row):
        s.quick_row = [{"id": "quick", "name": "Quick"}]
    s.sec = "quick"
    s.sec_name = "Quick"
    s.quick_at = "quick"
    s.sec_at = ""


# -- a row's answer --------------------------------------------------------------

def _page(name):
    def open_():
        uitree_app.env().open_page(name)
    return open_


def _act(key):
    def act():
        uitree_app.env()._activate_settings_action(key)
    return act


def web_set():
    """The Browser console switch: on serves the console's page in the
    background (and shows how to pair), off stops it."""
    uitree_app.env().ws.web.turn(bool(s.web_on))


def web_pair():
    uitree_app.env().ws.web.show()


def fast_again():
    uitree_app.env().ws.page.fast_again()


def ach_open():
    uitree_app.env().ws.ach_ui._secret_taps = 0
    uitree_app.env().open_page("achievements")


def font_set():
    look = uitree_app.env().ws.look
    look.set_font_scale(int(s.font_scale))


def zoom_set():
    uitree_app.env().ws.look.set_zoom(int(s.zoom))


def layout_set():
    look = uitree_app.env().ws.look
    keys = [r.v for r in s.layouts]
    pick = look.layout_theme()
    cur = keys.index("" if pick is None else pick)
    look.cycle_layout_theme(keys.index(s.layout_theme or "") - cur)


def home_set():
    look = uitree_app.env().ws.look
    pick = look.home_style()
    look.cycle_home_style(HOMES.index(s.home_style) - (0 if pick is None else HOMES.index(pick)))


def front_set():
    uitree_app.env().ws.front_page.pick(s.front or None)


def front_back_set():
    uitree_app.env().ws.front_page.set_back(int(s.front_back))


def pad_side_set():
    uitree_app.env().ws.toggles.set_pad_top(s.pad_side == "top")


def game_picture_set():
    uitree_app.env().ws.toggles.set_game_picture(s.game_picture)


def pad_over_set():
    uitree_app.env().ws.toggles.set_pad_top(s.pad_over == "top")


def screen_set():
    uitree_app.env().ws.toggles.set_screen(s.screen)


def restart():
    uitree_app.env().ws.menu_ui.reboot()


def channel_set():
    ws = uitree_app.env().ws
    cur = 1 if ws.toggles.ota_channel() == "unstable" else 0
    ws.toggles.cycle_channel(CHANNELS.index(s.ota_channel) - cur)


def volume_set():
    uitree_app.env().set_level("volume", s.volume)


def brightness_set():
    uitree_app.env().set_level("brightness", s.brightness)


def name_set():
    """The Name, stored once an edit (Enter, focus leaving, Settings left)."""
    uitree_app.env().set_name(s.name)


def name_done():
    ui.focus("tz")


def _toggled(name, verb):
    def set_():
        getattr(uitree_app.env().ws.toggles, verb)(getattr(s, name))
    return set_


def _idle_set(key):
    def set_():
        uitree_app.env().ws.idle_ladder.set(key, int(getattr(s, key)))
    return set_


ui.hook("rows_opened", rows_opened)
for _key, _label, _does in (
        ("wifi", "WIFI", _page("wifi")), ("bluetooth", "BLUETOOTH", _page("bt")),
        ("appearance", "Theme and wallpaper", _act("appearance")), ("tz", "TIME ZONE", _page("tz")),
        ("saver", "SCREENSAVER", _page("saver")),
        ("usb_drive", "USB DRIVE", _act("usb_drive")), ("webhost", "Connect a phone or PC", web_pair),
        ("paired", "Connected browsers", _page("paired")), ("update", "UPDATE FW", _act("update")),
        ("password", "Console password", _page("password")), ("services", "Running in the background", _page("services")),
        ("computers", "Computers with SSH access", _page("computers")),
        ("update_online", "Check for updates", _act("update_online")),
        ("update_c6", "Update the Wi-Fi chip", _act("update_c6")), ("crash", "LAST CRASH", _page("crash")),
        ("permissions", "App permissions", _page("permissions")), ("backups", "Backups", _page("backups")),
        ("fast", "Fast console on iPhone", fast_again),
        ("achievements", "Achievements", ach_open), ("licences", "Licences", _page("licences")),
        ("log", "System log", _page("log"))):
    ui.action(_key, say(_label) if _label.isupper() else _label, _does, hint="Open")
def setup_again():
    uitree_app.env().open_setup(False)


ui.action("setup", "Run setup again", setup_again, hint="Open")


def _kids(on):
    def set_():
        uitree_app.env().ws.toggles.set_kids_desk(on)
    return set_


def kids_set():
    uitree_app.env().ws.toggles.set_kids_desk(bool(s.kids_on))


ui.hook("kids_set", kids_set)
ui.action("grown_up", "Grown-up desk", _kids(False), hint="Change")


def _jump_section(sec_id):
    def go():
        s.sec = sec_id
        s.sec_name = SEC_NAMES[sec_id]
        if uitree_app.env().rows.two:
            s.quick_at = ""
            s.sec_at = sec_id
        else:
            ui.push(PAGES[sec_id])
            uitree_app.env().rows.fresh_page()
    return go


ui.action("glance_updates", "Updates", _jump_section("updates"), hint="Open")
ui.action("glance_storage", "Storage", _jump_section("storage"), hint="Open")


def open_quick(row):
    s.sec = "quick"
    s.sec_name = "Quick"
    s.quick_at = "quick"
    s.sec_at = ""


ui.action("open_quick", "Quick", open_quick, takes="row", hint="Open")


def offline_press():
    uitree_app.env().ws.console_offline.press()


ui.action("offline", "Use it without internet", offline_press, hint="Change")
ui.action("restart", "Restart now", restart, hint="Restart")
ui.hook("font_set", font_set)
ui.hook("zoom_set", zoom_set)
ui.hook("layout_set", layout_set)
ui.hook("home_set", home_set)
ui.hook("front_set", front_set)
ui.hook("front_back_set", front_back_set)
ui.hook("pad_side_set", pad_side_set)
ui.hook("pad_over_set", pad_over_set)
ui.hook("game_picture_set", game_picture_set)
ui.hook("screen_set", screen_set)
ui.hook("channel_set", channel_set)
ui.hook("volume_set", volume_set)
ui.hook("brightness_set", brightness_set)
ui.hook("name_set", name_set)
ui.hook("web_set", web_set)
ui.hook("name_done", name_done)
for _name, _label, _verb in TOGGLES:
    if _name not in OWN:
        ui.hook(_name + "_set", _toggled(_name, _verb))
for _key, _label in IDLE:
    ui.hook(_key + "_set", _idle_set(_key))


# -- the page -------------------------------------------------------------------

# What Use SD card and Screen say beside them: a change is the next start's.
NEXT_START = "Takes effect at the next start"
BACK_SAID = "With nobody there. Over another app after %d minutes at least" % (OVER_APP // 60)


def _toggle_row(name, shown=None):
    shown = shown or (("has_" + name) if name in GATED else None)
    ui.toggle(LABELS[name], name, on=name + "_set", hint="{%s?Turn off:Turn on}" % name,
              shown=shown)


# The kids desk's Settings (owner, 2026-12-04: "it still needs non destructive
# settings eg appearance"): the rows a kid can change nothing lasting with,
# Grown-up desk first. `kids` hides the others in each section, and a
# section left with none is not shown (`_sections`).

def _everyday_rows():
    ui.link("grown_up", shown="kids")
    ui.slider("Volume", "volume", LEVELS["volume"][0], LEVELS["volume"][1], look="blocks",
              icon="{volume?:mute}", on="volume_set")
    ui.slider("Brightness", "brightness", LEVELS["brightness"][0], LEVELS["brightness"][1],
              look="blocks", on="brightness_set", shown="has_brightness")
    ui.link("wifi", "{wifi_word}", signal="wifi_sig", tone="{wifi_tone}", shown="has_wifi")
    ui.link("bluetooth", "{bt_word}", shown="has_bluetooth")


def _quick():
    with ui.group("Everyday"):
        _everyday_rows()
    with ui.group("At a glance", shown="has_glance"):
        ui.link("glance_updates", "{update_ready_word}", tone="accent",
                shown="has_update_ready && !kids")
        ui.toggle("Kids desk", "kids_on", on="kids_set", hint="Turn on", shown="!kids")
        ui.link("glance_storage", "{free_word}", tone="{storage_tone}",
                shown="free_word && !kids")


def _screen():
    with ui.group("Orientation", shown="has_screen"):
        ui.seg("Which way up", "screen", labels="screens", look="cycle", on="screen_set")
        ui.label(NEXT_START, face="caption", tone="dim", shown="screen_moved")
        ui.link("restart", shown="screen_moved")
    with ui.group("Sleep and saver", shown="has_sleep"):
        ui.seg(IDLE[0][1], IDLE[0][0], labels="idle", look="cycle", on=IDLE[0][0] + "_set",
               shown="has_idle_dim" if IDLE_ROWS[0][1] == DIM else "has_idle_blank")
        ui.link("saver", "{saver_word}", shown="has_savers && has_idle_blank")
        for key, label in IDLE[1:]:
            ui.seg(label, key, labels="idle", look="cycle", on=key + "_set", shown="has_idle_blank")


def _look():
    with ui.group("Look"):
        ui.link("appearance", "{theme_title}")
        ui.seg("Home style", "home_style", labels="homes", look="cycle", on="home_set",
               shown="has_home_style")
        ui.seg("Bar and home from", "layout_theme", text="{.word}", look="cycle", on="layout_set",
               shown="has_layout_theme")
        ui.seg("Text size", "font_scale", text="{.word}", look="cycle", on="font_set",
               shown="has_sizes")
        ui.seg("Size of everything", "zoom", text="{.word}", look="cycle", on="zoom_set",
               shown="has_zoom")
    with ui.group("Starting up"):
        ui.seg("Start in", "front", text="{.word}", look="cycle", on="front_set",
               shown="has_start_in")
        ui.info("", "{front_off}", shown="has_start_in && front_off")
        _toggle_row("front_bar", "bar_hides")
        ui.seg("Go back to it after", "front_back", labels="backs", look="cycle", on="front_back_set",
               shown="has_start_in && front")
        ui.label("{front_back_said}", face="caption", tone="dim", wrap="word", lines=2,
                 shown="has_start_in && front && front_back_said")
        _toggle_row("boot_anim")


def _games():
    ui.seg(LABELS["crisp_pixels"], "game_picture", labels="pictures", look="cycle",
           on="game_picture_set", shown="has_crisp_pixels")
    ui.label("{picture_said}", face="caption", tone="dim", shown="has_crisp_pixels")
    ui.seg(LABELS["pad_top"], "pad_side", labels="sides", look="cycle", on="pad_side_set",
           shown="has_pad_top && !pad_fills")
    ui.seg(LABELS["pad_top"], "pad_over", labels="overs", look="cycle", on="pad_over_set",
           shown="has_pad_top && pad_fills")
    _toggle_row("steady")
    _toggle_row("show_fps")
    _toggle_row("usb_pad")
    ui.info("", "{usb_pad_word}", shown="has_usb_pad && usb_pad_said")
    ui.link("achievements", "{ach_words}")


def _phone():
    ui.toggle("Browser console", "web_on", on="web_set",
              hint="{web_on?Turn off:Turn on}", shown="has_webhost && !kids")
    ui.label("{web_why}", face="caption", tone="dim", wrap="word", lines=3,
             shown="has_webhost && web_why && !kids")
    ui.link("webhost", "{web_word}", shown="has_webhost && web_live && !kids")
    ui.link("paired", "{paired_words}", shown="has_webhost && !kids")
    ui.label("{offline_why}", face="caption", tone="dim", wrap="word", lines=3,
             shown="has_offline && offline_why && !kids")
    ui.link("offline", "{offline_word}", shown="has_offline && !kids")
    ui.link("fast", "{fast_word}", shown="has_fast")
    _toggle_row("phone_keys")
    ui.link("usb_drive", shown="has_usb_drive && !kids")


def _storage():
    ui.info("{free_label}", "{free_word}", shown="free_word")
    ui.info("Carts", "{kept_carts}", shown="has_kept_carts")
    _toggle_row("use_card")
    ui.label(NEXT_START, face="caption", tone="dim", shown="has_use_card")
    ui.link("backups", shown="has_backups")


def _access():
    with ui.group("Family"):
        ui.toggle("Kids desk", "kids_on", on="kids_set", hint="Turn on", shown="!kids")
        ui.label("Shows only safe apps and settings.", face="caption", tone="dim", shown="!kids")
        ui.link("password", "{pw_word}", shown="has_password")
    with ui.group("Apps and remote"):
        ui.link("permissions")
        ui.link("services", "{svc_word}")
        ui.link("computers", "{pc_word}", shown="has_computers")


def _updates():
    ui.label("{trial}", wrap="word", lines=3, shown="trial")
    ui.link("update_online", shown="has_ota_channel")
    ui.seg("Which updates", "ota_channel", labels="channels", on="channel_set", shown="has_ota_channel")
    ui.link("update", shown="has_update")
    ui.link("update_c6", shown="has_update_c6")


def _console():
    ui.field("Name", "name", NAME_MAX, commit=True, hint="{name_hint}", on="name_done",
             changed="name_set", shown="can_type && !kids")
    ui.info("Name", "{name_shown}", shown="!can_type && !kids")
    ui.label(NAME_NO_KEYBOARD, face="caption", tone="dim", shown="!can_type && !kids")
    ui.link("tz", "{tz_place}", shown="!kids")
    ui.info("Battery", "{battery}%", shown="has_battery")
    with ui.rows("about"):
        ui.info("{.label}", "{.value}")
    ui.link("setup", shown="!kids")
    ui.link("licences", shown="!kids")


def _dev():
    _toggle_row("diag_live")
    _toggle_row("diag_sd")
    ui.link("log")
    ui.link("crash", "{crash_word}", shown="has_crash")


# The sections: key -> (its name, its rows, the keys of the rows a way in names).
SECTIONS = {
    "screen": ("Screen", _screen, ("screen", "restart", "saver") + tuple(k for k, _l in IDLE)),
    "look": ("Home and look", _look, ("appearance", "home_style", "layout_theme", "font_scale", "zoom",
                                      "front", "front_bar", "front_back", "boot_anim")),
    "games": ("Games", _games, ("game_picture", "crisp_pixels", "pad_side", "pad_over", "pad_top", "steady",
                                "show_fps", "usb_pad", "achievements")),
    "phone": ("Phone and PC", _phone, ("web_on", "webhost", "paired", "offline", "fast", "phone_keys", "usb_drive")),
    "storage": ("Storage and backups", _storage, ("use_card", "backups")),
    "access": ("Kids and access", _access, ("kids_on", "permissions", "services", "password", "computers")),
    "updates": ("Updates", _updates, ("update_online", "ota_channel", "update", "update_c6")),
    "console": ("This console", _console, ("name", "tz", "setup", "licences")),
    "dev": ("Developer", _dev, ("diag_live", "diag_sd", "log", "crash"))}
SEC_OF = dict((row, k) for k in SECS for row in SECTIONS[k][2])
SEC_NAMES = dict((k, SECTIONS[k][0]) for k in SECS)


def _open_section(row):
    """Section `row` shown: beside the list where that is two columns
    wide, else as a page over the first."""
    s.sec = row.id
    s.sec_name = row.name
    if uitree_app.env().rows.two:
        s.quick_at = ""
        s.sec_at = row.id
    else:
        ui.push(PAGES[row.id])
        uitree_app.env().rows.fresh_page()


ui.action("section", "Section", _open_section, takes="row", hint="Open")


def _first_upright():
    """Everyday controls on top, then the sections with their one-line summary."""
    with ui.group("Everyday"):
        _everyday_rows()
    ui.rule()
    with ui.group(""):
        with ui.rows("secs"):
            ui.link("section", "{.word}", label="{.name}", sub="{.sub}",
                    mark="{.mark}", count="{.count}")


def _first_handheld():
    """320x240: Everyday controls on top, then compact one-line section rows."""
    with ui.group(""):
        _everyday_rows()
    ui.rule()
    with ui.group(""):
        with ui.rows("secs"):
            ui.link("section", "{.short}", label="{.name}", tone="{.tone}")


def _section():
    cases = {"quick": _quick}
    for k in SECS:
        cases[k] = SECTIONS[k][1]
    ui.switch("sec", cases)


def _column(rows, desk):
    """One column of rows: to the glass's edge on a handheld, with room
    round it in a desk's window (shown while `desk`)."""
    with ui.group("", shown="!@desk"):
        rows()
    with ui.group("", pad=4, shown=desk):
        rows()


def rows_page():
    with ui.page(""):
        with ui.group("", shown="!@desk"):
            _first_handheld()
        with ui.group("", pad=4, shown="@desk && !two"):
            _first_upright()
        with ui.split("row", (38, 62), rule=True, pad=4, shown="two"):
            with ui.scroll("side"):
                with ui.rows("quick_row", current="quick_at"):
                    ui.link("open_quick", label="{.name}")
                ui.rule()
                with ui.rows("secs", current="sec_at"):
                    ui.link("section", "{.word}", label="{.name}", sub="{.sub}",
                            mark="{.mark}", count="{.count}")
            with ui.scroll("detail"):
                ui.label("{sec_name}", face="title")
                _section()


def _page_of(key):
    """Section `key` as a page of its own, which keeps its focus."""
    name, rows, _keys = SECTIONS[key]

    def page():
        with ui.page(name):
            _column(rows, "@desk")
    page.__name__ = "section_" + key
    return page


PAGES = dict((k, _page_of(k)) for k in SECS)


class RowsPage:
    """The rows page on Settings' rows host: opened at each visit, drawn on
    the frames Settings draws, its draft Name written on every way out.

    What the rows show is offered to the page by the host (`poll`: read by
    `rows_read`, diffed in the engine, no handler run), never on a frame of
    the page's own press, its hold, its release or its glide (#352), and
    otherwise when a value may have moved: the frame after an answer (the
    page's damage, `all`) and the one back on the rows from one of their
    pages (`due`), a frame where the console's settings rows, look, text
    size or the browser page's words moved (`_gens_moved`), and once a second for the sources that keep
    no gen (the radios, the battery, the toggles), from the console's
    animation gate too (`moved`), so a value that moves on an idle console
    draws a frame."""

    TICK_MS = 1000              # the read of the sources that keep no gen

    def __init__(self, layer, host):
        self.engine = uitree_app.hosted_page(rows_page, host, self, gen=True, env=layer)
        self.engine.lasting = True      # the layer keeps this page for the board's life
        self._layer = layer
        self._ws = layer.ws
        self._host = host
        self.got = {}                   # each value the rows show, as the last read offered it
        self.last = {}                  # each model's rows as this page last offered them
        self.kept = {}                  # what rows_read read from a source that has not moved since
        self.due = False                # a value may have moved: the next frame drawn reads them
        self.two = False                # the first page and a section stand side by side
        self.fresh = False              # a read between frames moved a value: the gate draws one
        self._read_at = 0               # the last read's tick
        self._sys_gen = -1              # the settings rows' gen, the look's and the text size
        self._look_gen = -1             # the last read saw
        self._scale = -1
        self._page_gen = -1             # the browser page's words' (`ws.page`, PageLink.gen)

    def all(self):
        """The page's damage: Settings draws another frame, which reads the
        values its answer may have moved."""
        self.due = True
        self._ws.request_frame()

    def open(self):
        own = getattr(self._ws, "console_offline", None)
        if own is not None:
            own.look()
        self.engine.open(hook="rows_opened")
        self.poll()

    def poll(self):
        """Every value the rows show, read and offered to the page; answers
        whether any moved."""
        rows_read(self._layer, self)
        ws = self._ws
        self._sys_gen = ws.system.gen()
        self._look_gen = ws.look.look_gen
        self._scale = ws.look.font_scale
        self._page_gen = _page_gen(ws)
        self._read_at = _ticks_ms()
        self.due = False
        return self.engine.offer(self.got) > 0

    def _gens_moved(self):
        ws = self._ws
        look = ws.look
        return (ws.system.gen() != self._sys_gen or look.look_gen != self._look_gen
                or look.font_scale != self._scale or _page_gen(ws) != self._page_gen)

    def _ticked(self):
        return _ticks_diff(_ticks_ms(), self._read_at) >= self.TICK_MS

    def moved(self):
        """The console's animation gate: a read due by a gen, or by the tick
        while no finger or button is down (a window's drag reads after it),
        made now; whether a value moved that no frame has drawn yet."""
        if (not self.pressed() and (self._gens_moved() or self._ticked() and not self._ws.pointer.down)
                and self.poll()):
            self.fresh = True
        return self.fresh

    def pressed(self):
        """Whether the frame begun next is the page's own press, its hold,
        its release or its scroll's glide."""
        h = self._host
        return bool(h.tap or h.hold or h.moving)

    def place(self, rect, desk):
        """Before the frame: how its rows stand in `rect`."""
        # The kids desk's rows are a finger's (owner, 2026-12-04: larger touch
        # targets), as a tap floor's are (moy_ui.h's MOY_UI_TAP_ROW)
        self._host.finger = self._ws.who.kids
        two = desk and rect[2] * 3 > rect[3] * 4       # (`two`: the page's own words for it)
        self._host.column = not two
        if two != self.two:
            self.two, self.due = two, True

    def draw(self, cv, th, rect, desk, dt, pressed=False):
        if self.due or self._gens_moved() or not pressed and self._ticked():
            self.poll()
        self.fresh = False
        self.engine.paint(dt, cv, th, rect, desk)

    def keys(self, i):
        self.engine.keys(i, damage=False)

    def focus(self, key):
        """Focus to row `key`, its section shown."""
        e = self.engine
        sec = SEC_OF.get(key)
        if sec is None:
            if self.two and s.sec != "quick":
                row = next((row for row in s.quick_row if row.id == "quick"), None)
                if row is not None:
                    e.run(open_quick, row, action="open_quick")
                    ui.commit(e)
            else:
                self.back()
        else:
            if self.over() and s.sec != sec:
                self.back()
            if s.sec != sec or not self.over() and not self.two:
                row = next((row for row in s.secs if row.id == sec), None)
                if row is None:
                    return              # no row of it here
                e.run(_open_section, row, action="section")
                ui.commit(e)
        e.want_focus = key

    def fresh_page(self):
        """The page opened begins at its first row, not where focus stood."""
        self._host.reset()

    def over(self):
        """Whether a section is a page over the first."""
        return len(self.engine.pages) > 1

    def back(self):
        """Back from a section's page to its row on the first; False on the first."""
        if not self.over():
            return False
        self.engine.back()
        self.engine.want_focus = s.sec + "/section"     # a link opened it from anywhere
        self.all()
        return True

    def title(self):
        """The section's name where one is a page over the first, else None."""
        return s.sec_name if self.over() else None

    def focused(self):
        return self.engine.focus_key

    def leave(self):
        self.engine.leave()

    def close(self):
        self.engine.close()

    def draft(self, key):
        """A commit field's text typed and not yet written, or None."""
        return self.engine.draft(key)

    def kinds(self):
        """Each stop the last frame drew, by node key: link, toggle, cycle,
        seg, slider or field."""
        out = {}
        for key, kind in self.engine.stop_kinds().items():
            if kind in ("link", "toggle", "cycle", "seg", "slider", "field"):
                out[key] = kind
        return out

    def drawn(self, key):
        """The kind of node `key` the last frame drew, or None."""
        kind = self.engine.stop_kinds().get(key)
        return "seg" if kind == "cycle" else kind
