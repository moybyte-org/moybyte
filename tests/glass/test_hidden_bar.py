"""The top bar hidden over a front page (runtime/shell/hidden_bar.py), by an app of the test's own:
the whole glass, the swipe that brings the bar, the press that takes it away, a page over the first
with its bar, and on a desk what HOME leaves behind."""

from glass import needs
from on_glass import RESCAN
import board as tool

MANIFEST = ('{"format":"moy-1","id":"local.fronttrial","title":"Front Trial","runtime":"lua","main":"main.lua",'
            '"extensions":["moybyte.uitree"],"moybyte":{"type":"app","permissions":[],"start_page":true}}')
MAIN = '''ui.app("Front Trial", { icon = "home" })
s = ui.state({ n = 0 })
ui.action("on", "On", function(i) ui.push("hit") end, { takes = "arg" })
ui.page("wall", function()
  ui.group("", function() for i = 1, 60 do ui.button("on", { arg = i }) end end)
end, { title = "Wall" })
ui.page("hit", function() ui.group("", function() for i = 1, 60 do ui.label("Row " .. i) end end) end, { title = "Hit" })
'''
PUT = '''import os
d = str(ws.carts_root).rstrip("/") + "/local.fronttrial.moy"
try:
    os.mkdir(d)
except OSError:
    pass
for n, t in (("manifest.json", %r), ("main.lua", %r)):
    with open(d + "/" + n, "w") as f:
        f.write(t)
''' % (MANIFEST, MAIN)
TAKE = '''import os
d = str(ws.carts_root).rstrip("/") + "/local.fronttrial.moy"
for n in os.listdir(d):
    os.remove(d + "/" + n)
os.rmdir(d)
'''
SEEN = "(ws.hidden_bar.covers(), ws.hidden_bar.up, ws.bar_layer.page_named('tool'), ws.run.player.cart_error)"


@needs("console")
def test_a_front_page_has_the_glass_and_the_bar_comes_and_goes(board):
    w, h = board.pyval("(ws.sys_canvas.w, ws.sys_canvas.h)", strict=True)
    kept = board.pyval("(ws.front_bar, bool(ws.system.get('front_bar_told')))", strict=True)
    x, y = w // 2, h * 2 // 3

    def seen():
        return tuple(board.pyval(SEEN, strict=True))

    def top():
        """The glass's upper rows, the bar's among them."""
        px, _w, _h = tool.grab(board, rect=(0, 0, w, 60))
        return px

    def drawn_right():
        """...are what a frame drawn whole leaves there."""
        was = top()
        board.pyexec("ws.wm.glass_void(); ws.run.player.face.owe(); ws.mark_dirty()", strict=True)
        board.drain(1.0)
        now = top()
        apart = [(i % w, i // w) for i in range(len(was)) if was[i] != now[i]]
        assert not apart, "the glass's upper rows are another frame's: %d pixels, %r" % (len(apart), apart[:12])

    def swipe():
        board.swipe(x, 1, x, h // 5, frames=10)
        assert seen() == (False, True, "Wall", None)

    try:
        # the bar's clock holds its minute: one that turned is another picture
        board.pyexec("ws.bar_layer.clock_text(); ws.bar_layer._clock_hold = 600000", strict=True)
        board.pyexec(PUT, strict=True)
        board.pyval(RESCAN, timeout=60)
        board.pyexec("ws.toggles.set_front_bar(True); ws.system.set('front_bar_told', True)", strict=True)
        board.cmd("run front trial", wait_for="REMOTE run")
        board.drain(2.0)
        if board.pyval("ws.wm.has_desk and not ws.wm.windows['desktop'].full()", strict=True):
            board.pyexec("ws.wm.toggle_max(ws.wm.windows['desktop'])", strict=True)
            board.drain(1.0)
        assert seen() == (True, False, "Wall", None)
        assert list(board.pyval("tuple(ws.app_content_rect())", strict=True)) == [0, 0, w, h]
        swipe()
        board.tap(x, y)                                     # takes the bar away, and presses nothing
        assert seen() == (True, False, "Wall", None)
        swipe()
        board.drain(6.0)
        assert seen() == (True, False, "Wall", None), "the bar goes by itself"
        board.swipe(x, y, x, h // 4, frames=10)             # the page's own drags bring none
        board.swipe(x, h // 4, x, y, frames=10)
        board.swipe(x, h // 4, x, y, frames=10)
        board.swipe(w // 4, 1, w * 3 // 4, 1, frames=10)
        assert seen() == (True, False, "Wall", None)
        for _ in range(2):
            board.tap(x, y)
            board.drain(0.5)
            assert seen() == (False, False, "Hit", None) and not board.pyval("ws.run.whole", strict=True)
            drawn_right()                                   # (the page's first frame, laid out for no bar, is not shown)
            board.pyexec("ws.run.player.face.back()", strict=True)
            board.drain(0.5)
            assert seen() == (True, False, "Wall", None)
            drawn_right()
        if board.pyval("ws.wm.has_desk", strict=True):
            swipe()
            board.pyexec("ws.home.home_key()", strict=True)
            board.drain(1.0)
            assert board.pyval("(ws.hidden_bar.covers(), ws.hidden_bar.up)", strict=True) == (False, False)
    finally:
        board.pyexec("ws.bar_layer._clock_hold = 0", strict=True)
        board.leave_cart()
        board.pyexec(TAKE, strict=True)
        board.pyval(RESCAN, timeout=60)
        board.pyexec("ws.toggles.set_front_bar(%r); ws.system.set('front_bar_told', %r)" % tuple(kept), strict=True)
