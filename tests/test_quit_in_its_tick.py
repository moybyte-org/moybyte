"""A run that ends itself while the desk draws: `quit()` in an app's or a
game's tick takes its window out of the desk in the middle of the frame, and
the rest of that frame draws the windows left, never the one gone or the
canvas it gave back (#456)."""

import pytest

from ws_helpers import build_desktop_ws, make_drv

GAME = '''
go = [0]
def _update(dt):
    if go[0]:
        quit()
def _draw():
    cls(3)
'''
KINDS = {"app": (GAME + "def _layout(w, h, fs):\n    pass\n", {"type": "app"}),
         "game": (GAME, {"type": "game"}),
         "small game": (GAME, {"type": "game", "canvas": "128x128"})}


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("over", [0, 2], ids=["on top", "under two windows"])
@pytest.mark.parametrize("beside", [False, True], ids=["alone", "beside a game"])
def test_the_frame_goes_on_with_the_windows_left(tmp_path, kind, over, beside):
    from runtime import host_app
    root = str(tmp_path / "carts")
    store = host_app.moy_carts
    store.ensure_dirs(root)
    src, more = KINDS[kind]
    store.create("Quits", root, src=src, **more)
    store.create("Beside", root, src=GAME, type="game")
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    drv = make_drv(ws)

    def frames(n):
        for _ in range(n):
            drv.frame(1 / 30)

    def opened(title):
        ws.open(next(c for c in ws.carts.all if c["title"] == title))
        frames(4)
        if ws.wm.windows["desktop"].full():
            ws.wm.toggle_max(ws.wm.windows["desktop"])
            frames(3)
    ws.home.open_desk()
    frames(8)
    if beside:
        opened("Beside")
    opened("Quits")
    if over:
        ws.open_settings()
        frames(4)
        ws.spine.open_app(ws.app("files"))
        frames(4)
    ran = ws.run.player
    left = [k for k in ws.wm.z_order if k != "desktop"]
    ran.ns["go"][0] = 1
    ws.mark_dirty()
    frames(4)
    assert ran.ns is None and ws.cart_error is None
    assert len(ws.wm.z_order) == len(left)
    for key in ("settings", "files")[:over]:
        assert key in ws.wm.windows
