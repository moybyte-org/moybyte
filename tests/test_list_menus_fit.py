"""The menu of a list's row (`ui.popover(anchor="LIST.cur")`: Notes, Files,
My Art, Storybook) lies on the glass whole with every one of its rows, for
the first row of a long list and for its last, at the handhelds' 320x240 and
320x480. Notes' page is a placed one (a text editor in it), the others flow:
each looks the current row up. A popover whose anchor fills the glass opens
over it, never past the edge."""

import pytest

from runtime import moy_carts
from runtime.host import host_app
from ws_helpers import build_ws, select_on_home, settle_badges

GLASSES = [(320, 240), (320, 480)]
ROWS = 24
_DT = 1 / 30
_MENU = {"notes": "row_menu", "files": "row_menu", "myart": "card_menu", "storybook": "story_menu"}


def _frames(drv, n=4):
    for _ in range(n):
        drv.ws.mark_dirty()
        drv.frame(_DT)


def _press(drv, key, n=1):
    for _ in range(n):
        drv.press(key)
        _frames(drv, 1)


def _seed(ws, app):
    import story_doc
    for i in range(ROWS):
        name = "row%02d" % i
        if app == "myart":
            moy_carts.save_file("drawings", name, moy_carts.encode_moyimg(32, 24, bytes(32 * 24)),
                                ws.carts_root)
        elif app == "storybook":
            moy_carts.save_file("stories", name + "/story.json",
                                story_doc.write(story_doc.new_doc(name)), ws.carts_root)
        else:
            moy_carts.save_file("docs", name, "x", ws.carts_root)


def _open(tmp_path, app, glass):
    """`app` at its long list: its driver, its page's engine and host."""
    ws = build_ws(tmp_path, sys_size=glass)
    _seed(ws, app)
    if app == "notes":
        assert select_on_home(ws, "Notes") is not None
        ws.open()
        drv = host_app.ConsoleDriver(ws)
        _frames(drv)
        return drv, ws.run.player.tree.engine, ws.run.player.face.host()
    lay = ws.app(app)
    assert ws.spine.open_app(lay)
    drv = host_app.ConsoleDriver(ws)
    _frames(drv)
    settle_badges(ws)
    if app == "files":
        import files_app
        lay.open_place(files_app.DOCUMENTS, show=True)
        _frames(drv)
    return drv, lay.engine, lay.engine._ui


@pytest.mark.parametrize("last", [False, True], ids=["first", "last"])
@pytest.mark.parametrize("glass", GLASSES, ids=lambda g: "%dx%d" % g)
@pytest.mark.parametrize("app", sorted(_MENU))
def test_a_row_s_menu_is_on_the_glass_whole(tmp_path, app, glass, last):
    drv, eng, host = _open(tmp_path, app, glass)
    _press(drv, "down", ROWS + 2 if last else 1)
    _frames(drv, 12)                                # the scroll has come to rest
    if app == "storybook":
        lay = drv.ws.app(app)
        lay.story_menu(lay.entry(eng.s.cur))        # its row's ... button
    else:
        drv.type_char(ord("m"))
    _frames(drv, 6)
    card = host.box(_MENU[app])
    assert card is not None, "no menu opened"
    items = [k for k, kind in eng.stop_kinds().items() if kind == "item"]
    assert len(items) >= 2
    for k in [_MENU[app]] + items:
        x, y, w, h = host.box(k)
        assert x >= 0 and y >= 0 and x + w <= glass[0] and y + h <= glass[1], (k, (x, y, w, h))
        assert card[1] <= y and y + h <= card[1] + card[3], "%s is outside its card" % k
