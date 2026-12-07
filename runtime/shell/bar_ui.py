"""The shell's bar as a placed page: the themes' bar (`menu chips zone`
from its start, the status cluster and the clock from its end) laid out by
the engine's rule along x in the bar's chrome scale, its unit, and drawn by
it onto the bar's strip (`bar_engine.draw`). What it shows is its host's to
write (`bar_engine`): which widgets the layout places, the system button's
and the clock's widths in pixels, the tray's gap, the Wi-Fi glyph and its
tone, the time, whether the battery is drawn by hand, the windows and the
status items, and the screens' indicator.

Wi-Fi, the battery, the control center's icon (`control`, the sliders,
which the console lays out where neither of the other two draws a glyph),
the clock, the chips (a row from a model: a window
each, `wins`, which the window manager writes, its focused one marked) and
the apps' status items (a row from a model: an item each, `items`, its icon
in its state's ink, the one whose menu is open marked) are bar items
(`button kind="bar"`; on the desk the status icon the control center or the
Wi-Fi panel hangs from is marked while it shows, and the clock while its
calendar does, `opened`), and so are the screens' (a row from a model, `scr`:
an icon a screen, the one that shows marked, ahead of the tray's cluster
while there are two screens or more: runtime/shell/screens.py), and so is the
system button (`menu`, Moy), whose
plate, the theme's own part (`ui_draw.bar_part`, pressed while the system
menu shows), the bar layer draws at its rect before the page paints. The
items, Wi-Fi, the battery and the control icon stand in one row, `cluster`: a handheld's
status cluster, one stop of the bar's keys, keeps its focus ring's room
round it (`ring`) and before the clock (`cg`), and the bar layer draws that
ring (`BarLayer._cluster_box`). The bar holds the zone, so the engine draws
every icon alone in it at the zone's and the chips' size, centred in cells
the chrome scale's row sizes. The canvases are drawn by the bar layer
(`PAINT`), each for its reason: the battery's low and charging states are
drawn by hand (no icon set has them); the zone is its owner's, drawn after
the page."""

import uitree as ui

s = ui.state(sys_w=16, sg=4, cw=40, ring=0, cg=4, wicon="wifi", wtone="", time="00:00",
             opened=ui.enum("none", "wifi", "battery", "control", "clock", init="none"),
             menu_on=True, cluster=True, chips=True, zone=True, tray=True, wifi_on=True,
             batt_icon=True, batt_glyph=False, batt_w=16, control_on=False, clock_on=True,
             wins=ui.model(key="k", k="", title="", icon="", on=False, tone=""),
             items=ui.model(key="k", k="", icon="", on=False, tone=""),
             screens_on=False, scr=ui.model(key="k", k="", icon="", on=False))

# The Wi-Fi glyph's states (`Workstation.wifi_state`), the station's link as
# its service reads it (`link()`: moy_net.h's MOY_WIFI_DOWN .. _REFUSED, in
# that order) and a console with no radio. The glyph says what the network
# is doing for a holder that needs it: none with the radio off (no lease
# holds it), up with no network asked (a scan) or no radio, and the console
# lays out no Wi-Fi cell then; dimmed while a join runs, the glyph once
# linked, crossed while a network asked cannot be joined.
WIFI_DOWN, WIFI_IDLE, WIFI_JOINING, WIFI_LINKED, WIFI_FAILED, WIFI_NONE = 0, 1, 2, 3, 4, 5
WIFI_ICON = ("wifi", "wifi", "wifi", "wifi", "wifi_off", "wifi")
WIFI_TONE = ("", "", "chrome_ink_dim", "", "", "")
WIFI_SHOWN = (False, False, True, True, True, False)

# The chips' look: their row's pad and the gap between chips, in units. The
# ON mark round the focused chip (and an open status item) is the bar item's:
# BAR_MARK_X units out from the content along x and BAR_MARK_Y half units
# across (moy_ui_bar_item, native/moy_ui/moy_ui_draw.c).
CHIP_PAD = 6
CHIP_GAP = 12

PAINT = [None]      # the bar layer's draw of a canvas: f(name, cv, x, y, w, h)
TAP = [None]        # the bar layer's open of an item: f(name)
CHIP = [None]       # the window manager's tap of a window's chip: f(kind)
ITEM = [None]       # the bar layer's open of status item k's menu: f(k)
SCREEN = [None]     # the screens' show of screen k (`Screens.go`): f(k)


def cell(cv, x, y, w, h):
    """The zone: its owner draws it after the page."""


def battery_cell(cv, x, y, w, h):
    PAINT[0]("battery", cv, x, y, w, h)


def _menu():
    if TAP[0] is not None:
        TAP[0]("menu")


def _wifi():
    if TAP[0] is not None:
        TAP[0]("wifi")


def _battery():
    if TAP[0] is not None:
        TAP[0]("battery")


def _control():
    if TAP[0] is not None:
        TAP[0]("control")


def _clock():
    if TAP[0] is not None:
        TAP[0]("clock")


def _chip(row):
    if CHIP[0] is not None:
        CHIP[0](row.k)


def _screen(row):
    if SCREEN[0] is not None:
        SCREEN[0](int(row.k))


def _item(row):
    if ITEM[0] is not None:
        ITEM[0](int(row.k))


ui.action("menu", "Moy", _menu, hint="Moy")
ui.action("wifi", "Wi-Fi", _wifi, hint="Wi-Fi")
ui.action("chip", "Window", _chip, takes="row")
ui.action("item", "Status", _item, takes="row")
ui.action("screen", "Screen", _screen, takes="row")
ui.action("battery", "Battery", _battery, hint="Battery")
ui.action("control", "Control center", _control, hint="Control center")
ui.action("clock", "Clock", _clock, hint="Clock")


def bar():
    with ui.page(""):
        with ui.row("bar", pad=2, gap=2, grow=True):
            ui.button("menu", icon="moy", alone=True, kind="bar", w="{sys_w}", shown="menu_on")
            with ui.row("chips", pad=CHIP_PAD, gap=CHIP_GAP, grow=True, shown="chips"):
                with ui.rows("wins", dir="row"):
                    ui.button("chip", label="{.title}", icon="{.icon}", kind="bar", marked=".on",
                              tone="{.tone}")
            ui.canvas("zone", cell, w=40, grow=True, shown="zone")
            with ui.row("tray", gap="{cg}", shown="tray"):
                with ui.row("screens", gap="{sg}", shown="screens_on"):
                    with ui.rows("scr", dir="row"):
                        ui.button("screen", icon="{.icon}", alone=True, kind="bar", marked=".on")
                with ui.row("cluster", pad="{ring}", gap="{sg}", shown="cluster"):
                    with ui.rows("items", dir="row"):
                        ui.button("item", icon="{.icon}", alone=True, kind="bar", marked=".on",
                                  tone="{.tone}")
                    ui.button("wifi", icon="{wicon}", alone=True, kind="bar", tone="{wtone}",
                              shown="wifi_on", marked="opened=wifi")
                    ui.button("battery", icon="battery", alone=True, kind="bar", shown="batt_icon",
                              marked="opened=battery")
                    ui.canvas("battery_st", battery_cell, w="{batt_w}", shown="batt_glyph")
                    ui.button("control", icon="sliders", alone=True, kind="bar", shown="control_on",
                              marked="opened=control")
                ui.button("clock", label="{time}", kind="bar", w="{cw}", shown="clock_on",
                          marked="opened=clock")
