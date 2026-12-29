"""My Art (runtime/apps/myart_app.py): the drawings' page, its cards, its menu
and its verbs, on the public UI API (docs/media/look_2026-10/APPS_RESTYLE.md,
My Art)."""

import os

from runtime import artwork, host_app, moy_carts
from ws_helpers import settle_badges  # noqa: E402

_DT = 1.0 / 30.0


def _ws(tmp_path, **kw):
    ws = host_app.build_workstation(str(tmp_path / "carts"), **kw)
    ws.pointer.visible = False
    return ws


def _draw(ws, name, w=320, h=240, c=8):
    _save(ws, name, w, h, bytes([c]) * (w * h))


def _save(ws, name, w, h, pix):
    moy_carts.save_file("drawings", name, moy_carts.encode_moyimg(w, h, pix), ws.carts_root)


def _frames(ws, n=3):
    for _ in range(n):
        ws.mark_dirty()
        ws.frame(_DT)


def _idle(ws, n=40):
    """Frames with nothing marked: each makes a picture a card in view
    owes, and the idle branch reads a drawing against its picture (an
    unlock banner on a wall clock would hold the frames painting)."""
    settle_badges(ws)
    ws.toast_until = 0
    for _ in range(n):
        ws.frame(_DT)


def _open(ws):
    app = ws.app("myart")
    assert ws.spine.open_app(app)
    _frames(ws)
    assert ws.wm.top_kind() == "myart"
    _idle(ws)
    return app


def _pic(app, name, w=88, h=66):
    """The picture the engine made of drawing `name` at w x h, or None: its
    (w, h, bytes, first pixel)."""
    return app.engine.pics.held("store:drawings/" + name, w, h)


def _ink(c):
    """MOY64 colour `c` as a picture's pixel holds it."""
    from device import device_canvas
    return device_canvas.PAL565_WIRE[c]


def _key(ws, k):
    """A typed key, through the host driver the browser and the keyboard use."""
    drv = host_app.ConsoleDriver(ws)
    drv.type_char(k)
    for _ in range(3):
        drv.frame(_DT)


def test_my_art_is_a_registered_app_the_desk_and_home_leave_out(tmp_path):
    ws = _ws(tmp_path)
    assert ws.app("myart") is not None
    assert "myart" in ws.wm.HIDDEN_APPS
    wall = [c for c in ws.carts.all if c.get("type") == "wallpaper"
            and c.get("title") == "Wallpaper"]
    assert len(wall) == 1, "the wallpaper slot is called Wallpaper"
    assert wall[0]["path"].endswith("moybyte.wallpaper.moy")


def test_the_drawings_are_cards_new_drawing_first_and_the_wallpapers_badge(tmp_path):
    ws = _ws(tmp_path)
    _draw(ws, "garden")
    _draw(ws, "rocket", c=1)
    assert ws.artwork.set_wallpaper("garden")
    ws.look.tick(0.0)
    app = _open(ws)
    assert sorted(app.drawings) == ["garden", "rocket"]
    assert app.wallpaper == "garden"
    stops = app.engine.stop_kinds()
    assert stops["+/open"] == "card", "New drawing is the first card"
    for name in ("garden", "rocket"):
        assert stops[name + "/open"] == "card"
    assert app.shown["wall"] == "Wallpaper: Garden"
    badges = dict((r["id"], r["badge"]) for r in app.shown["art"])
    assert badges == {"+": "", "garden": "wallpaper", "rocket": ""}
    # the cards' pictures are read at the card's size, never the drawing's
    pic = _pic(app, "garden")
    assert pic[:2] == (88, 66) and pic[3] == _ink(8)


def test_a_closed_my_art_lets_its_pictures_go_and_a_reopen_reads_each_once(tmp_path):
    ws = _ws(tmp_path)
    _draw(ws, "garden")
    _draw(ws, "rocket", c=1)
    app = _open(ws)
    assert app.engine.pics.stats["decoded"] == 2
    ws.home.go_home()
    _frames(ws)
    assert ws.registered_app("myart") is not app, "the closed app is let go"
    _draw(ws, "rocket", c=2)            # another app writes it meanwhile
    again = _open(ws)
    assert again is not app
    assert again.engine.pics.stats["decoded"] == 2
    assert _pic(again, "rocket")[3] == _ink(2)
    assert _pic(again, "garden")[3] == _ink(8)


def test_the_pictures_in_view_are_made_one_a_frame_before_it_paints_never_in_a_draw(
        tmp_path, monkeypatch):
    ws = _ws(tmp_path)
    for i, c in enumerate((1, 2, 3)):
        _draw(ws, "pic%d" % i, c=c)
    import uitree_pics
    made = []
    real = uitree_pics.PicEngine._source
    app = ws.app("myart")
    draw = app.draw

    def drawing(dt):
        app._in_draw = True
        try:
            return draw(dt)
        finally:
            app._in_draw = False

    def source(self, pic, w, h, lend):
        assert not getattr(app, "_in_draw", False), "a picture made inside the draw"
        made.append(ws.frame_state.frames_drawn)
        return real(self, pic, w, h, lend)
    monkeypatch.setattr(uitree_pics.PicEngine, "_source", source)
    monkeypatch.setattr(app, "draw", drawing)
    assert ws.spine.open_app(app)
    _frames(ws, 6)
    assert len(made) == 3 and not app.view_owed
    assert len(set(made)) == 3, "one picture a frame, each shown by a paint of its own"
    _idle(ws)
    assert len(made) == 3 and not app.idle_owed, "every card drew its picture"


def test_an_empty_page_offers_new_drawing(tmp_path):
    ws = _ws(tmp_path)
    app = _open(ws)
    assert app.drawings == []
    assert app.shown["none"]
    assert app.engine.stop_kinds() == {"first": "button"}
    assert app.engine.hints()[:2] == ("confirm", "New drawing")


def test_del_moves_a_drawing_to_the_trash_without_asking(tmp_path):
    ws = _ws(tmp_path)
    _draw(ws, "rocket")
    app = _open(ws)
    app.focus_card("rocket")
    _frames(ws)
    assert app.cur == "rocket"
    _key(ws, 0x08)
    assert app.drawings, "Backspace outside text is back, never Delete (owner, 2026-12-06)"
    app = _open(ws)
    app.focus_card("rocket")
    _frames(ws)
    _key(ws, 0x7F)
    assert app.drawings == []
    assert app.renaming is None and not app.menu, "no question"
    trash, _err = app._files.trash_list()
    assert any("rocket" in str(t) for t in trash)
    assert app.toast is not None and "Trash" in app.toast[0]


def test_ctrl_d_duplicates_and_r_renames_in_a_dialog(tmp_path):
    ws = _ws(tmp_path)
    _draw(ws, "rocket")
    app = _open(ws)
    app.focus_card("rocket")
    _frames(ws)
    _key(ws, 0x04)
    assert len(app.drawings) == 2
    app.focus_card("rocket")
    _frames(ws)
    _key(ws, ord("r"))
    assert app.renaming == "rocket" and app.shown["renaming"]
    app._rename("rocket", "Space ship")
    assert "space_ship" in app.drawings and "rocket" not in app.drawings


def test_the_card_menu_opens_on_m_and_washes(tmp_path):
    ws = _ws(tmp_path)
    _draw(ws, "rocket")
    app = _open(ws)
    app.focus_card("rocket")
    _frames(ws)
    _key(ws, ord("m"))
    assert app.menu and app.cur == "rocket"
    _frames(ws)
    assert app.shown["menu"] and app.shown["game_ok"], "Put in a game is on offer"
    items = [k.split("\t")[0] for k, v in app.engine.stop_kinds().items() if v == "item"]
    assert items == ["Open in Paint", "Use as wallpaper", "Put in a game\u2026", "Rename\u2026",
                     "Duplicate", "Move to Trash"]
    assert app.back() and not app.menu


def test_put_in_a_game_is_for_a_game_size_drawing_only(tmp_path):
    ws = _ws(tmp_path)
    _draw(ws, "rocket")
    _draw(ws, "wide", 1024, 600)
    app = _open(ws)
    app.focus_card("wide")
    _frames(ws)
    assert not app.shown["game_ok"]
    app._verb("game", "wide")
    assert app.game is None
    app._verb("game", "rocket")
    assert app.game is not None and app.game.carts
    _frames(ws)
    assert app.page_title() == "Put in a game"
    title = app.game.carts[0].get("title")
    drv = host_app.ConsoleDriver(ws)
    drv.press("a")                      # Enter on the first project's row
    for _ in range(3):
        drv.frame(_DT)
    assert app.game is None
    assert app.toast is not None and app.toast[0] == "Rocket is the background of " + title


def test_open_takes_the_drawing_to_paint(tmp_path):
    ws = _ws(tmp_path)
    _draw(ws, "rocket", c=3)
    app = _open(ws)
    app._verb("open", "rocket")
    _frames(ws)
    assert ws.wm.top_kind() == "artwork"
    assert ws.artwork.doc_name() == "rocket"
    assert ws.app("artwork").doc.pix[0] == 3


def test_new_drawing_opens_paint_on_a_fresh_drawing(tmp_path):
    ws = _ws(tmp_path)
    _draw(ws, "rocket")
    app = _open(ws)
    app._verb("new")
    _frames(ws)
    assert ws.wm.top_kind() == "artwork"
    assert ws.artwork.doc_name() not in (None, "rocket")
    assert (ws.app("artwork").doc.W, ws.app("artwork").doc.H) == (320, 240)


def test_the_desk_window_opens_at_its_designed_size(tmp_path):
    from runtime import wm_windowed
    assert wm_windowed.DESK_SIZES["myart"] == (900, 536)
    assert wm_windowed.DESK_SIZES["artwork"] == (900, 536)


def test_a_page_taller_than_wide_shows_three_larger_drawings_across(tmp_path):
    ws = _ws(tmp_path, sys_size=(800, 1280), font_scale=1, windowed=True, panel_diagonal_in=10.1)
    _draw(ws, "one")
    ws.home.open_desk()
    app = _open(ws)
    assert app.shown["card_w"] == 152
    ws.wm.toggle_max(ws.wm.windows["myart"])
    _frames(ws)
    _idle(ws)
    assert app.shown["card_w"] == 216
    assert _pic(app, "one", 216, 152) is not None


def test_a_settled_page_paints_nothing(tmp_path):
    from ws_helpers import quiesce
    ws = _ws(tmp_path)
    _draw(ws, "rocket")
    _open(ws)
    drv = host_app.ConsoleDriver(ws)
    quiesce(ws)
    for _ in range(4):
        drv.frame(_DT)
    quiesce(ws)
    ws.mark_dirty()
    for _ in range(4):
        drv.frame(_DT)
    drawn = ws.frame_state.frames_drawn
    for _ in range(10):
        drv.frame(_DT)
    assert ws.frame_state.frames_drawn == drawn, "an idle page painted"


def _noise(seed):
    """A 1024 x 600 drawing's indices that pack badly: the slowest to read."""
    import random
    rng = random.Random(seed)
    return bytes(rng.randrange(64) for _ in range(1024 * 600))


def _steps(app):
    """The picture steps from here on: whether each landed one."""
    pics, landed = app.engine.pics, []
    step = pics.x.pics_step

    def counted():
        landed.append(step())
        return landed[-1]
    pics.x.pics_step = counted
    return landed


def test_a_large_drawings_picture_is_made_over_several_frames(tmp_path):
    from device import device_canvas
    from runtime.file_widgets import cover_indices
    ws = _ws(tmp_path)
    _draw(ws, "rocket")
    app = _open(ws)
    pix = _noise(1)
    _save(ws, "noise", 1024, 600, pix)
    app._refresh()
    app.owe()
    landed = _steps(app)
    ws.frame(_DT)                           # the frame that draws its card owes it
    ws.frame(_DT)                           # its first step
    assert landed == [False] and app.view_owed, "a slice of it a frame"
    _idle(ws)
    n = landed.index(True) + 1
    assert 8 < n < 60, n
    assert app.engine.pics.stats["decoded"] == 2 and not app.view_owed
    w, h, _bytes, first = _pic(app, "noise")
    want = cover_indices(pix, 1024, 600, w, h)
    assert first == device_canvas.PAL565_WIRE[want[0]]


def test_a_drawing_written_while_its_picture_is_made_begins_again(tmp_path):
    ws = _ws(tmp_path)
    _save(ws, "noise", 1024, 600, _noise(1))
    app = ws.app("myart")
    assert ws.spine.open_app(app)
    _frames(ws, 4)
    assert app.view_owed, "its picture is under way"
    _draw(ws, "noise", c=4)
    app.engine.pics.forget_store("drawings/noise")
    _idle(ws)
    assert _pic(app, "noise")[3] == _ink(4)
    assert app.engine.pics.stats["decoded"] == 1


def test_a_fill_makes_the_cards_rows_again_only_where_the_drawings_moved(tmp_path):
    ws = _ws(tmp_path)
    _draw(ws, "rocket")
    app = _open(ws)
    rows = app.shown["art"]
    app.owe()
    _frames(ws)
    assert app.shown["art"] is rows
    _draw(ws, "garden")
    app._refresh()
    _frames(ws)
    assert [r["label"] for r in app.shown["art"]] == ["New drawing", "Garden", "Rocket"]


def test_only_the_drawings_the_page_pictures_are_read(tmp_path, monkeypatch):
    """A page of many drawings reads those its cards in view show and no
    others, and opened again beside Paint reads those again alone."""
    ws = _ws(tmp_path)
    for i in range(60):
        _draw(ws, "pic%02d" % i, w=32, h=24)
    app = ws.app("myart")
    read = []
    load = app._files.load

    def loaded(kind, name):
        read.append(name)
        return load(kind, name)
    monkeypatch.setattr(app._files, "load", loaded, raising=False)
    assert ws.spine.open_app(app)
    _frames(ws)
    _idle(ws, 80)
    pictured = set(app.engine.pics.read)
    assert len(pictured) == app.engine.pics.stats["decoded"] < 20
    assert {"drawings/" + n for n in read} <= pictured | {"drawings/" + app.drawings[0]}
    del read[:]
    app.open()
    _frames(ws)
    _idle(ws, 80)
    assert not app.idle_owed
    assert {"drawings/" + n for n in read} <= pictured | {"drawings/" + app.drawings[0]}


def test_a_drawing_written_meanwhile_is_made_again_on_an_idle_frame(tmp_path):
    """A picture made of bytes another app has since written goes: the idle
    frame reads the drawing again, and the card's picture is made anew."""
    ws = _ws(tmp_path)
    _draw(ws, "rocket", c=1)
    app = _open(ws)
    assert _pic(app, "rocket")[3] == _ink(1)
    _draw(ws, "rocket", c=4)            # Paint in a window beside it saves
    app._unchecked = ["rocket"]
    _idle(ws)
    assert _pic(app, "rocket")[3] == _ink(4)


def test_a_scrolled_cards_picture_stays_inside_its_region(tmp_path):
    """The cards scroll in a region under the caption: a card scrolled past
    the region's top shows none of its picture over the caption."""
    from runtime.layout_base import bar_rows, content_of
    ws = _ws(tmp_path)
    for i in range(9):
        _draw(ws, "pic%d" % i, c=12)
    app = _open(ws)
    app.focus_card("pic8")
    _frames(ws)
    _idle(ws)
    _frames(ws)
    cv = ws.sys_canvas
    from device_canvas import PAL565
    blue = PAL565[12]
    top = content_of(cv.w, cv.h, bar_rows(max(1, cv.font_scale)))[1]
    b = bytes(cv._buf)
    for y in range(top, top + 12):
        row = [b[2 * (y * cv.w + x)] << 8 | b[2 * (y * cv.w + x) + 1] for x in range(cv.w)]
        assert blue not in row, "a picture drawn over the caption at y=%d" % y


def test_opening_lands_focus_on_the_first_card_and_runs_no_action(tmp_path, monkeypatch):
    """The first card is named with the focus asked for it, so focus landing
    there moves nothing: no `moved` runs, which would owe the whole page
    another paint. A key's move still runs it."""
    ws = _ws(tmp_path)
    for i in range(3):
        _draw(ws, "drawing %d" % i)
    app = ws.app("myart")
    ran, action = [], app.engine.run_action
    monkeypatch.setattr(app.engine, "run_action", lambda act, *a: (ran.append(act.name), action(act, *a))[1])
    settle_badges(ws)
    assert ws.spine.open_app(app)
    for _ in range(8):
        ws.frame(_DT)
    assert ran == []
    assert app.engine._ui.focused() == app.drawings[0] + "/open" and app.cur == app.drawings[0]
    drv = host_app.ConsoleDriver(ws)
    drv.press("right")
    drv.frame(_DT)
    _frames(ws, 2)
    assert ran == ["moved"] and app.cur == app.drawings[1]
