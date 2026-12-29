"""Moy Home's lights (tests/fixtures/apps/moyhome.moy/rooms.lua and the pages
that show them): which room a lamp is in, a room's key, its page, and what a
hand did while the home has not heard of it."""

import json
import time

import pytest

from runtime.toolkit import ui_draw
from test_moyhome_pages import Hand, _until

KITCHEN = ["light.kitchen_ceiling", "light.kitchen_island", "light.kitchen_window"]


@pytest.fixture
def hand(tmp_path):
    a = Hand(tmp_path)
    a.lua("""
local h = home_now()
function lights_now(i) return h.shown["l" .. i] end
function lights_press(i) h.lights.press(h.rooms[i]) end
function lights_slide(i, v, sent) h.lights.room_level(h.rooms[i], v, sent) end
function white_press(i, k) h.lights.white(h.rooms[i], k) end
local c = moybyte.clock                 -- asked on every beat, where the page's states may be written
moybyte.clock = function(z)
  local f = DO
  DO = nil
  if f then f() end
  return c(z)
end
""")
    _until(a, lambda: [_word(a, i) for i in (1, 2, 3)] == ["Off", "63%", "40%"])
    yield a
    a.ws.spine.exit()
    a.home.close()


def _word(a, i):
    return a.value("lights_now(%d)" % i)


def _do(a, what):
    """`what`, in Lua, as a handler of the page's does it."""
    a.lua("DO = function() %s end" % what)
    _until(a, lambda: a.value("DO") == "nil")


def _on(a):
    return sorted(k for k, v in a.home.states.items() if v["state"] == "on" and k in KITCHEN)


def _rooms(a, things):
    a.lua("local k = {}; local out = {}; for i, r in ipairs(rooms_of(JSON.read(%s), k)) do "
          "out[i] = { r.name, r.temp or '', #r.lamps } end; __R = JSON.text(out)" % json.dumps(json.dumps(things)), None)
    return json.loads(a.value("__R"))


def test_a_lamp_is_in_the_room_its_name_begins_with(hand):
    def temp(name):
        return {"id": "sensor.%s_temperature" % name.lower(), "name": name + " temperature", "kind": "temp"}

    def lamp(name, room=None):
        return {"id": "light." + name, "name": name, "kind": "lamp", **({"room": room} if room else {})}
    got = _rooms(hand, [temp("Living room"), temp("Bed"), lamp("living room shelf"), lamp("Bedside lamp"),
                        lamp("Hall light"), lamp("Hall lamp"), lamp("Spot 3", "Bed"),
                        {"id": "media_player.bath", "name": "Bath", "kind": "player"}, lamp("Bath mirror")])
    assert got == [["Living room", "sensor.living room_temperature", 1], ["Bed", "sensor.bed_temperature", 1],
                   ["Bedside", "", 1], ["Hall", "", 2], ["Bath", "", 1]]


def test_a_room_s_key_puts_its_lights_out_and_the_same_ones_on_again(hand):
    _do(hand, "lights_press(2)")                                 # the window's alone was dimmed
    assert _word(hand, 2) == "Off", "shown at once, before the home heard of it"
    _until(hand, lambda: _on(hand) == [])
    hand.home.states["light.kitchen_window"]["state"] = "off"
    _do(hand, "lights_press(2)")
    assert _word(hand, 2) == "63%", "as bright as each was"
    _until(hand, lambda: _on(hand) == KITCHEN)


def test_only_those_that_were_on_come_on_again(hand):
    _do(hand, "lights_press(3)")                                 # the living room: the floor lamp, not the shelf
    _until(hand, lambda: hand.home.states["light.living_room_floor_lamp"]["state"] == "off")
    _do(hand, "lights_press(3)")
    _until(hand, lambda: hand.home.states["light.living_room_floor_lamp"]["state"] == "on")
    assert hand.home.states["light.living_room_shelf"]["state"] == "off"


def test_the_home_s_old_word_does_not_undo_a_touch(hand):
    _do(hand, "lights_press(2); home_now().lights.heard({ id = 'light.kitchen_ceiling', there = true, on = true, level = 80 })")         # a poll that was on its way
    assert _word(hand, 2) == "Off"


def test_a_home_that_does_not_answer_puts_the_light_back_and_says_so(hand):
    hand.home.service = lambda *a: (500, {"message": "no"})
    _do(hand, "lights_press(2)")
    assert _word(hand, 2) == "Off"
    _until(hand, lambda: _word(hand, 2) == "63%")
    assert hand.value("home_now().word") == "The light didn't answer"


def test_a_lost_link_shows_no_light_as_if_it_were_now(hand):
    hand.home.close()
    _until(hand, lambda: _word(hand, 2) == "--", 40.0)


def test_a_white_is_no_reason_for_another_lamp_to_come_on(hand):
    hand.home.states["light.kitchen_island"]["state"] = "off"
    _until(hand, lambda: _word(hand, 2) == "55%")
    _do(hand, "white_press(2, 5500)")
    _until(hand, lambda: hand.home.states["light.kitchen_ceiling"]["attributes"]["color_temp_kelvin"] == 5500)
    assert _on(hand) == ["light.kitchen_ceiling", "light.kitchen_window"]


def test_a_room_s_slider_goes_down_to_nothing_and_up_again_with_the_same_lamps(hand):
    for v in (40, 0, 55):
        _do(hand, "lights_slide(3, %d, false)" % v)
    _do(hand, "lights_slide(3, 55, true)")
    _until(hand, lambda: hand.home.states["light.living_room_floor_lamp"]["attributes"]["brightness"] == 140)
    assert hand.home.states["light.living_room_shelf"]["state"] == "off"


def test_upright_a_room_s_key_and_its_page_are_under_a_finger(tmp_path):
    import try_moyhome
    from runtime import host_app
    from ws_helpers import no_unlock_banner
    ws, home = try_moyhome.console("800x1280", theme="window:light", font_scale=1, save_dir=str(tmp_path), desk=True)
    a = Hand.__new__(Hand)
    a.ws, a.home, a.drv = no_unlock_banner(ws), home, host_app.ConsoleDriver(ws)
    try:
        a.frames(3)
        ws.wm.toggle_max(ws.wm.windows["desktop"])
        a.frames(20)
        _until(a, lambda: a.value("home_now().shown.l2") == "63%")
        beat = time.time() + 1                          # the page is laid out at the size it now has
        _until(a, lambda: time.time() > beat)
        a.tap(400, 800)                                 # the kitchen's key
        _until(a, lambda: _on(a) == [])
        a.tap(400, 800)
        _until(a, lambda: _on(a) == KITCHEN)
        a.tap(480, 800)                                 # the way to its page, beside it
        assert ui_draw.page_title(ui_draw.RUN_UI) == "Kitchen"
        a.tap(713, 538)                                 # the window lamp's key, the last
        _until(a, lambda: _on(a) == KITCHEN[:2])
        a.swipe(560, 380, a.y(338))                          # the ceiling's slider
        _until(a, lambda: home.states[KITCHEN[0]]["attributes"]["brightness"] < 120)
        a.tap(700, 1100)                                # Cool
        _until(a, lambda: home.states[KITCHEN[0]]["attributes"]["color_temp_kelvin"] == 5500)
    finally:
        ws.spine.exit()
        home.close()


def test_an_arrangement_from_before_the_lights_has_room_for_their_keys(tmp_path):
    import try_moyhome
    from runtime import app_perms, host_app
    from ws_helpers import no_unlock_banner
    ws, home = try_moyhome.console("800x1280", theme="window:light", font_scale=1, save_dir=str(tmp_path), desk=True)
    a = Hand.__new__(Hand)
    a.ws, a.home, a.drv = no_unlock_banner(ws), home, host_app.ConsoleDriver(ws)
    try:
        a.frames(3)
        ws.app_prefs.rows(app_perms.app_id(ws.cart)).set(
            "tree_up", ["col", [40, 5, 45, 10], "clock", "temps", "music", ["row", [1, 1], "ask", "app:artwork"]])
        ws.spine.exit_to_caller()
        a.frames(4)
        ws.home.launch_named("Moy Home")
        a.frames(20)
        a.lua("local shown = rooms_shown; function rooms_shown(w, h, have) HIGH = h; return shown(w, h, have) end")
        ws.wm.toggle_max(ws.wm.windows["desktop"])
        _until(a, lambda: a.value("home_now().shown.l2") == "63%" and a.value("STEP") == "2"
               and a.value("HIGH and HIGH >= KEY + ROW + 20 * STEP + 2 * PAD") == "true")
        beat = time.time() + 0.6
        _until(a, lambda: time.time() > beat)
        assert a.value("HIGH >= KEY + ROW + 20 * STEP + 2 * PAD") == "true", a.value("HIGH")
    finally:
        ws.spine.exit()
        home.close()
