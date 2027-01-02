"""The idle ladder's console half (runtime/shell/idle_ladder.py): the Settings rows
over the kernel's ladder, and the saver its SAVER rung shows. The ladder's
own decisions are tests/test_moy_loop.py's."""

import gc
import shutil
from pathlib import Path

import pytest

from runtime import idle_ladder, moy_carts, moy_mem
from runtime import moy_loop as L
from ws_helpers import build_desktop_ws, build_ws, open_cart

ROOT = Path(__file__).resolve().parent.parent


def _ladder(ws, can_dim=False, blank=300):
    L.trace_init(30, can_dim, 1000)
    lad = idle_ladder.IdleLadder(ws, L, blank)
    ws.idle_ladder = lad
    return lad


def test_the_rows_are_the_rungs_the_light_can_show(tmp_path):
    ws = build_ws(tmp_path)
    assert [r[0] for r in _ladder(ws, can_dim=False).rows()] == ["idle_saver", "idle_blank"]
    assert [r[0] for r in _ladder(ws, can_dim=True).rows()] == [
        "idle_dim", "idle_saver", "idle_blank"]


def test_a_rung_steps_through_its_values_and_off_is_one(tmp_path):
    ws = build_ws(tmp_path)
    lad = _ladder(ws)
    assert lad.label("idle_saver") == "OFF" and lad.label("idle_blank") == "5M"
    assert lad.step("idle_saver", 1) == 30
    assert L.idle()[2] == 30 and ws.system.get("idle_saver") == 30
    assert lad.step("idle_saver", 1) == 60 and lad.label("idle_saver") == "1M"
    lad.step("idle_saver", -1)
    lad.step("idle_saver", -1)
    assert lad.label("idle_saver") == "OFF" and L.idle()[2] == 0
    assert lad.step("idle_saver", -1) == 0              # OFF is the floor


def test_the_store_wins_over_the_boards_default(tmp_path):
    ws = build_ws(tmp_path)
    ws.system.set("idle_blank", 600)
    ws.system.set("idle_saver", 120)
    _ladder(ws, blank=300)
    assert L.idle()[2:] == (120, 600)


def test_brightness_is_the_lights_top_at_boot_and_on_a_change(tmp_path):
    ws = build_ws(tmp_path)
    _ladder(ws, can_dim=True)
    assert L.light_top() == 159                                # none stored: the default
    ws.system.set("brightness", 1)
    _ladder(ws, can_dim=True)
    assert L.light_top() == 63                                 # the stored level, at boot
    ws.settings_layer.set_level("brightness", 7)
    assert L.light_top() == 255 and ws.system.get("brightness") == 7
    ws.settings_layer.set_level("brightness", -3)
    assert L.light_top() == 31 and ws.system.get("brightness") == 0   # the lowest still lit


def test_a_light_that_cannot_dim_reports_no_brightness(tmp_path):
    ws = build_ws(tmp_path)
    lad = _ladder(ws, can_dim=False)
    assert lad.brightness() is None
    ws.settings_layer.set_level("brightness", 2)
    assert ws.system.get("brightness") == 2 and lad.brightness() is None


def test_settings_shows_the_rows_only_where_the_kernel_drives_frames(tmp_path):
    ws = build_ws(tmp_path)
    keys = [r[0] for r in ws.settings_layer._settings_rows()]
    assert "idle_blank" not in keys                       # a host console: frozen rows
    _ladder(ws)
    keys = [r[0] for r in ws.settings_layer._settings_rows()]
    assert "idle_saver" in keys and "idle_blank" in keys
    ws.open_settings()
    ws.frame(1 / 30)                                      # the rows draw


def test_the_saver_cycles_covers_on_a_fullscreen_console(tmp_path):
    ws = build_ws(tmp_path)
    ws.frame(1 / 30)
    n = ws.frame_state.frames_drawn
    ws.saver_state(True)
    assert ws.saver is not None and not ws.saver.wallpaper
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == n + 1                      # the first card drew
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == n + 1                      # held until its period ends
    ws.saver_state(False)
    assert ws.saver is None and ws.frame_state.dirty
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == n + 2                      # the console repaints


def _gorge(ws, monkeypatch, tmp_path, size=(320, 240)):
    """Emerald Gorge in `ws`, a clock that says 13:24 and the ticks' hand."""
    folder = tmp_path / "moybyte.emerald_gorge.moy"
    shutil.copytree(ROOT / "system_carts" / "moybyte.emerald_gorge.moy", folder)
    cart = moy_carts.load(str(folder))
    cart["saver"] = {"%dx%d" % size: "gorge_saver"}
    ws.carts.all.append(cart)
    ws.carts.gen += 1
    ws.system.set("saver", "moybyte.emerald_gorge")
    monkeypatch.setattr(ws.bar_layer, "clock_hm", lambda: (13, 24))
    monkeypatch.setattr(ws.bar_layer, "clock_text", lambda: "13:24")
    now = [1000]
    monkeypatch.setattr(idle_ladder, "_ticks_ms", lambda: now[0])
    return folder, now


def test_a_wallpapers_saver_moves_under_the_clock_and_gives_its_picture_back(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    _folder, now = _gorge(ws, monkeypatch, tmp_path)
    for _ in range(3):
        ws.frame(1 / 30)
    cv = ws.sys_canvas
    desk = bytes(cv._buf)
    gc.collect()                        # what earlier tests left goes now, not midway
    held = moy_mem.bufs()
    ws.saver_state(True)
    assert ws.saver.moving is not None
    assert len(moy_mem.bufs()) == len(held) + 1
    shots = []
    for _ in range(3):
        n = ws.frame_state.frames_drawn
        ws.frame(1 / 30)
        ws.frame(1 / 30)
        assert ws.frame_state.frames_drawn == n + 1         # held until its time
        shots.append(bytes(cv._buf))
        now[0] += ws.saver.moving.PERIOD_MS
    row = cv.w * 2
    sky = 56 * row
    assert len({s[:sky] for s in shots}) == 1 and len(set(shots)) == 3, "the water moves, the sky stands"
    white = [i for i in range(0, 50 * row, 2) if shots[0][i:i + 2] == b"\xff\xff"]
    assert min(i % row // 2 for i in white) >= 16 and max(i // row for i in white) <= 48
    ws.saver_state(False)
    assert moy_mem.bufs() == held
    for _ in range(3):
        ws.frame(1 / 30)
    assert bytes(cv._buf) == desk


@pytest.mark.parametrize("why", ["another size", "no file", "no colours", "no memory", "a game runs"])
def test_without_its_picture_the_saver_is_the_covers(tmp_path, monkeypatch, why):
    ws = build_ws(tmp_path)
    ws.frame(1 / 30)
    folder, _now = _gorge(ws, monkeypatch, tmp_path, (480, 320) if why == "another size" else (320, 240))
    if why == "no file":
        (folder / "images" / "gorge_saver.moyimg").unlink()
    if why == "no colours":
        (folder / "living.json").write_text("{}")
    if why == "no memory":
        def none(n):
            raise MemoryError("moy_mem.buf(%d)" % n)
        monkeypatch.setattr(idle_ladder._mem, "buf", none)
    if why == "a game runs":
        open_cart(ws, "Star Catcher")
    gc.collect()                    # an earlier test's console may still hold its own
    held = moy_mem.bufs()
    ws.saver_state(True)
    if why == "a game runs":
        assert ws.saver is None
        return
    assert ws.saver.moving is None and moy_mem.bufs() == held
    n = ws.frame_state.frames_drawn
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == n + 1


def _read(ws, name):
    e = ws.settings_layer.rows.engine
    e._bind()
    return e.s._v[name]


def test_settings_names_the_saver_and_the_covers_can_be_chosen(tmp_path, monkeypatch):
    from runtime import saver_ui
    ws = build_ws(tmp_path)
    ws.idle_ladder = _ladder(ws)

    def settle():
        ws.settings_layer.rows.due = True       # (they are read once a second)
        for _ in range(3):
            ws.mark_dirty()
            ws.frame(1 / 30)

    ws.open_settings()
    settle()
    assert _read(ws, "has_savers") is False            # no wallpaper with a saver: no row
    _gorge(ws, monkeypatch, tmp_path)
    ws.system.set("saver", None)
    settle()
    assert _read(ws, "has_savers") is True and _read(ws, "saver_word") == "Game covers", "none is chosen by itself"
    ws.saver_state(True)
    assert ws.saver.moving is None, "the covers stay when a wallpaper with a saver is installed"
    ws.saver_state(False)
    ws.system.set("saver", "moybyte.emerald_gorge")
    settle()
    assert _read(ws, "saver_word") == "Emerald Gorge"
    sl, lad = ws.settings_layer, ws.idle_ladder
    off, late = saver_ui.OFF, saver_ui.LATE
    gorge = "moybyte.emerald_gorge"
    for pick, was, dark, before, secs, line in (
            ("covers", 0, 300, off, 60, "Comes after 1 minute"),
            (gorge, 0, 300, off, 60, "Comes after 1 minute"),
            (gorge, 0, 0, off, 60, "Comes after 1 minute"),
            (gorge, 0, 60, off, 30, "Comes after 30 seconds"),
            ("covers", 120, 300, "Comes after 2 minutes", 120, "Comes after 2 minutes"),    # a time set is kept
            (gorge, 30, 300, "Comes after 30 seconds", 30, "Comes after 30 seconds"),
            (gorge, 300, 60, late, 300, late)):
        lad.set("idle_saver", was)
        lad.set("idle_blank", dark)
        sl.open_page("saver")
        settle()
        page = sl.pages.pages["saver"]
        page._bind()
        assert [r.id for r in page.s._v["rows"]] == ["covers", gorge]
        assert page.s._v["when"] == before
        page.run(saver_ui.show_saver, type("Row", (), {"id": pick}))
        settle()
        page._bind()
        assert sl.showing("saver") and page.s._v["when"] == line and page.s._v["now"] == pick
        assert lad.value("idle_saver") == secs == ws.system.get("idle_saver")
        assert sl.back()
        settle()
        assert _read(ws, "saver_word") == ("Game covers" if pick == "covers" else "Emerald Gorge")
        ws.saver_state(True)
        assert (ws.saver.moving is not None) is (pick == gorge)
        ws.saver_state(False)


def test_opening_a_wallpaper_too_large_here_chooses_it_and_shows_where(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    ws.idle_ladder = _ladder(ws)
    _gorge(ws, monkeypatch, tmp_path)
    ws.frame(1 / 30)
    ws.system.set("saver", "covers")
    ws.open(ws.carts.all[-1])
    for _ in range(3):
        ws.mark_dirty()
        ws.frame(1 / 30)
    assert not ws.wm.top_is_player() and ws.settings_layer.showing("saver")
    assert ws.system.get("saver") == "moybyte.emerald_gorge" and ws.idle_ladder.value("idle_saver") == 60


@pytest.mark.parametrize("size", [(320, 240), (320, 480), (480, 320)])
def test_the_gorge_moves_on_each_small_screen_with_a_still_sky(tmp_path, monkeypatch, size):
    ws = build_ws(tmp_path, sys_size=size)
    folder, _now = _gorge(ws, monkeypatch, tmp_path)
    cart = ws.carts.all[-1]
    cart["saver"] = moy_carts.load(str(folder))["saver"]
    ws.saver_state(True)
    assert ws.saver.moving is not None and ws.saver.moving._under is not None
    ws.saver_state(False)


def test_a_wallpaper_with_no_saver_for_the_glass_is_none(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    _gorge(ws, monkeypatch, tmp_path)
    cart = ws.carts.all[-1]
    assert [n for _c, n in idle_ladder.savers(ws)] == ["gorge_saver"]
    for none in (None, {}, [], {"320x240": ""}, {"320x240": "../gorge"}, {"320x240": 3}, {"240x320": "gorge"}, "gorge"):
        cart["saver"] = none
        assert idle_ladder.savers(ws) == [], none


def test_the_savers_moon_has_colours_no_other_picture_of_the_gorge_has():
    from runtime import moyimg
    images = ROOT / "system_carts" / "moybyte.emerald_gorge.moy" / "images"
    small = {"gorge_saver", "gorge_saver_up", "gorge_saver_wide"}
    has = {p.stem: {11, 12, 13, 42} & set(moyimg.decode_moyimg(p.read_text())[2]) for p in images.glob("gorge*")}
    assert len(has) == 6 and all(v == ({11, 12, 13, 42} if k in small else set()) for k, v in has.items())


def test_colours_that_make_no_table_leave_the_covers(tmp_path, monkeypatch):
    from runtime import living
    ws = build_ws(tmp_path)
    ws.frame(1 / 30)
    _gorge(ws, monkeypatch, tmp_path)

    def none(self, gfx):
        raise ValueError("living table")
    monkeypatch.setattr(living.Living, "make", none)
    gc.collect()                    # an earlier test's console may still hold its own
    held = moy_mem.bufs()
    ws.saver_state(True)
    assert ws.saver.moving is None and moy_mem.bufs() == held


def test_the_saver_is_the_wallpaper_on_a_desk(tmp_path):
    ws = build_desktop_ws(tmp_path)
    ws.saver_state(True)
    assert ws.saver is not None and ws.saver.wallpaper
    n = ws.frame_state.frames_drawn
    ws.frame(1 / 30)
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == n + 2


def test_the_saver_never_covers_a_running_cart(tmp_path):
    ws = build_ws(tmp_path)
    open_cart(ws, "Star Catcher")
    ws.saver_state(True)
    assert ws.saver is None


def test_an_app_asks_whether_the_light_is_full(monkeypatch):
    """`moybyte.lit()`: a picture that moves by itself moves while it says so, and not on a rung of
    the ladder (dimmed, the saver, off)."""
    from runtime import moybyte
    for state in (0, 1, 2, 3):
        monkeypatch.setattr(L, "idle_state", lambda: state)
        assert moybyte.lit() == (state == 0)


def test_a_page_that_waits_for_its_person_keeps_the_glass_lit(tmp_path):
    """The sign-in's (runtime/system/signin.py): its beat counts as a touch,
    and a screen the person put out stays out."""
    from runtime import signin
    ws = build_ws(tmp_path)
    lad = _ladder(ws, blank=30)
    L.idle(L.BLANK, 30)
    L.register(lambda: None, lambda *a: None, lambda dt: 0)
    now = [1000]

    def pass_(s, waits):
        now[0] += s * 1000
        L.trace_clock(now[0])
        if waits:
            lad.stay()
        L.step()
        return L.idle_state()

    assert [pass_(20, True) for _ in range(6)] == [0] * 6
    assert pass_(20, False) == 0 and pass_(20, False) == L.BLANK
    lad.wake()
    assert pass_(1, True) == 0
    L.power(False)
    assert pass_(1, False) == L.BLANK and pass_(1, True) == L.BLANK
    page = ws.signin
    asked = []
    ws.idle_ladder.stay = lambda: asked.append(page.step)
    page.poll = lambda: False
    ws.wm.goto("signin")
    for page.step in ("look", "phone", "asking", "yes", "over"):
        page._on_beat()
    assert asked == ["look", "phone", "asking", "yes"]


def test_the_house_puts_the_screen_out_and_lights_it(tmp_path, monkeypatch):
    """`moybyte.screen_light`: out until something lights it, the brightness Settings' own."""
    from runtime import devices, moybyte
    ws = build_ws(tmp_path)
    monkeypatch.setattr(devices, "console", ws)
    ws.idle_ladder = None
    assert moybyte.screen_light() is None           # a console with no light of its own
    lad = _ladder(ws, can_dim=True)
    assert moybyte.screen_light() == 62                   # the default, the fifth of eight steps
    assert moybyte.screen_light(level=100) == 100 and ws.system.get("brightness") == 7
    assert moybyte.screen_light(level=1) == 12 and ws.system.get("brightness") == 0
    L.register(lambda: None, lambda *a: None, lambda dt: 0)
    assert moybyte.screen_light(False) == 0
    L.step()
    assert lad.out() and moybyte.lit() == 0 and moybyte.screen_light() == 0
    assert moybyte.screen_light(level=50) == 0 and ws.system.get("brightness") == 3   # set in the dark
    assert moybyte.screen_light(True) == 50
    L.step()
    assert not lad.out() and moybyte.lit() == 1 and moybyte.screen_light() == 50


def test_the_saver_shows_a_game_typed_as_an_app(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    shown = []
    ws.saver_state(True)
    monkeypatch.setattr(ws.saver, "_cover", lambda cv, cart: shown.append(cart["title"]))
    ws.carts.all[:] = [{"title": "Calc", "type": "app"}, {"title": "Puzzles", "type": "app", "genre": "puzzle"}]
    for _ in range(3):
        ws.saver._next = None
        ws.saver.frame(1 / 30)
    assert shown == ["Puzzles"] * 3
    ws.saver_state(False)
