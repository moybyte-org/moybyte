"""Every app of the console's own rests: each key of its first page is pressed, then Back, and
after either no frame is drawn once what it had to show is shown."""
import json
import os
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
# A slide being written on, or shown, draws on: Storybook asks for the frames itself.
DRAWS_ON = {("storybook", "new/open pressed"), ("storybook", "present pressed")}
CARTS = os.path.join(os.path.dirname(HERE), "system_carts")


def _apps():
    """The shell's own by their ids, then the seed's app carts by their titles."""
    from app_decls import APPS
    shells = {d["folder"] + ".moy" for d in APPS}
    yield from (d["id"] for d in APPS)
    for name in sorted(os.listdir(CARTS)):
        with open(os.path.join(CARTS, name, "manifest.json"), encoding="utf-8") as f:
            m = json.load(f)
        if m.get("moybyte", {}).get("type") == "app" and name not in shells:
            yield m["title"]


def _engine(ws):
    """The UI engine of the page on top, None where an app draws its own."""
    pl = ws.run.player
    if pl.tree is not None and ws.wm.top_is_player():
        return pl.tree.engine
    top = ws.wm.top_kind()
    return getattr(ws.settings_layer if top == "settings" else ws.app(top), "engine", None)


@pytest.mark.parametrize("title", list(_apps()) + ["settings"])
def test_an_app_rests_after_each_page_it_opened(title, tmp_path):
    from runtime import host_app
    from ws_helpers import no_unlock_banner, open_cart, quiesce
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600), windowed=False, panel_diagonal_in=7.0)
    no_unlock_banner(ws)                # (its seconds are the wall's)
    ws.bar_layer.clock_text = lambda: "10:30"
    drv = host_app.ConsoleDriver(ws)

    def frames(n):
        f = ws.frame_state.frames_drawn
        for _ in range(n):
            drv.frame(1 / 30)
        return ws.frame_state.frames_drawn - f

    def opened():
        while len(ws.wm.stack.kinds()) > 1:
            ws.spine.exit()
        if title == "settings":
            ws.open_settings()
        elif ws.registered_app(title) is not None:
            ws.spine.open_app(ws.app(title), None)
        else:
            open_cart(ws, title)
        quiesce(ws)
        frames(20)
        return _engine(ws)

    def rests(what):
        """None where the page draws nothing once what it had to show is shown."""
        if (title, what) in DRAWS_ON:
            return
        t = time.time()
        while time.time() - t < 4:      # (an autosave's wait after an edit is the wall's seconds)
            if not frames(20):
                return
            time.sleep(0.02)
        restless.append(what)

    e, kind, restless, pressed = opened(), ws.wm.top_kind(), [], 0
    rests("opened")
    for key in list(e.stop_kinds()) if e is not None else ():
        if _engine(ws) is not e or key not in e.stop_kinds():
            e = opened()
        e.want_focus = key
        ws.mark_dirty()
        frames(4)
        if e.focused_id() != key:
            continue                    # not on this page's first sight: a shelf's, a list's further rows
        pressed += 1
        drv.press("a")
        rests("%s pressed" % key)
        if _engine(ws) is e and e._back():
            rests("%s, and back" % key)
    ws.spine.exit()
    assert not restless
    assert pressed or title in ("terminal", "settings")     # (they draw their own, or no page of the tree's on top)
