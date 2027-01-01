"""Which pages the console goes on holding once a person has been everywhere,
on the desk and on a handheld, each page loaded from its blob as a board loads
it: the ones that are on the glass (the bar, the home's, the desk's tiles, a
window's strip, a banner) and Settings' first page. Any other page's store is
let go when it is left (`Engine.forget`): kept, each page ever opened held its
blocks of the kernel's region until the restart, and elecrow_p4's filled.
"""

import gc
import sys
import weakref
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import uitree_aot  # noqa: E402
import uitree_c  # noqa: E402
from editor_app import _OPENS  # noqa: E402
from test_uitree_aot import compiled  # noqa: E402,F401
from ws_helpers import boot_on_fixture, build_desktop_ws, build_ws, make_drv, open_cart  # noqa: E402

STAY = {"bar_ui.bar", "bar_shape_ui.strip", "home_ui.band", "home_ui.page", "home_ui.hero", "home_ui.strip",
        "home_bar_ui.head", "home_strip_ui.strip", "desk_ui.tiles", "wm_strip_ui.strip", "banner_ui.badge",
        "settings_rows.rows_page", "settings_rows.wide_page"}

# Settings' pages that open on this console (the USB drive's and the saver's
# need a board's own).
PAGES = ("wifi", "bt", "crash", "tz", "paired", "computers", "achievements", "licences", "log", "permissions",
         "password", "services", "appearance")


def _editor(ws, frames, left, leaves):
    """Every tab of the Editor on a game, once for each of `leaves`, the ways
    out of it: a tab opened again shows what it did, its store loaded again."""
    cart = next(c for c in ws.carts.all if c.get("title") == "Star Catcher")
    first = None
    for leave in leaves:
        ws.open_in_editor(cart)
        shown = []
        for tab in _OPENS:
            ws.editor_app.set_tab(tab)
            frames(3)
            if ws.editor_app.tab == tab:
                shown.append((tab, bytes(ws.sys_canvas._buf)))
        leave()
        frames(3)
        left()
        first = first or shown
        assert len(first) >= 6 and [t for t, _b in shown] == [t for t, _b in first]
        assert [t for (t, a), (_t, b) in zip(first, shown) if a != b] == []


@pytest.mark.parametrize("desk", (True, False), ids=("desk", "handheld"))
def test_only_the_pages_on_the_glass_and_settings_first_keep_a_store(tmp_path, monkeypatch, compiled,  # noqa: F811
                                                                    desk):
    monkeypatch.setattr(uitree_aot, "BLOBS", compiled.pages)
    engines = []
    made = uitree_c.CEngine._made

    def store(self):
        if self._x is None:
            engines.append(weakref.ref(self))
        return made(self)
    monkeypatch.setattr(uitree_c.CEngine, "_made", store)
    boot_on_fixture(monkeypatch)
    ws = (build_desktop_ws if desk else build_ws)(tmp_path)
    drv = make_drv(ws)

    def frames(n):
        for _ in range(n):
            drv.frame(1 / 30)

    def visit(surface):
        surface()
        frames(3)
        ws.home.go_home()
        frames(3)
    ws.home.go_home()
    frames(3)
    sl = ws.settings_layer
    opened = []
    for page in PAGES:
        def go(page=page):
            ws.open_settings()
            frames(2)
            sl.open_page(page)
            opened.append(sl.page)
        visit(go)
    assert set(opened) == set(PAGES), opened
    visit(ws.open_tasks)
    for app in list(ws.app_layers):
        visit(lambda k=app.id: ws.spine.open_app(ws._apps_by_id[k]))
    open_cart(ws, "Star Catcher")
    frames(3)
    ws.pause.show()
    frames(3)
    ws.pause.chosen("Quit")
    frames(4)

    def left():
        gc.collect()
        held = {e.pages[0].__module__.rpartition(".")[2] + "." + e.pages[0].__name__
                for e in (r() for r in engines) if e is not None and e._x is not None}
        assert "settings_rows.rows_page" in held or "settings_rows.wide_page" in held
        assert held <= STAY, "pages left that keep a store: %s" % sorted(held - STAY)
        assert uitree_c._BARE == {}, "a page that was left was written to"
    left()
    _editor(ws, frames, left, (ws.home.go_home,
                               (lambda: ws.wm.close_window_kind("menu")) if desk else ws.home.go_home))
