"""Moy Home whole, its window and its service, against the pretend home (tests/fake_home.py), with a way into
what its keys do by their names."""

import json
import socket
import time
from pathlib import Path

from runtime import host_app
from test_moyhome_service import Room
from test_moyhome_words import SPY

SPY += """HOOKS = {}
local hook = ui.hook
ui.hook = function(name, run, ...) HOOKS[name] = run return hook(name, run, ...) end
"""

LAMP, LOCK, PLAYER = "light.kitchen_ceiling", "lock.front_door", "media_player.living_room"


class Glass(Room):
    def __init__(self, tmp_path, monkeypatch, home=None, service=lambda text: text, **kw):
        """`home(the pretend home)` runs before the app opens; `service`, what its source is made."""
        import simulate_desktop as sim
        import try_moyhome
        stage, made = sim._stage_named_cart, try_moyhome.Home

        def staged(*a):
            dst = Path(stage(*a))
            m = json.loads((dst / "manifest.json").read_text())
            m["sources"].insert(m["sources"].index("window.lua") + 1, "spy.lua")
            (dst / "manifest.json").write_text(json.dumps(m))
            (dst / "spy.lua").write_text(SPY)
            (dst / "service.lua").write_text(service((dst / "service.lua").read_text()))
            return str(dst)

        def ready():
            h = made()
            (home or (lambda h: None))(h)
            return h
        with monkeypatch.context() as mp:
            mp.setattr(sim, "_stage_named_cart", staged)
            mp.setattr(try_moyhome, "Home", ready)
            super().__init__(tmp_path, **kw)

    def do(self, src):
        """`src`, in Lua, as a key's own work is done."""
        err = self.window.lua.exec("DID = false SPY = function() %s DID = true end ui.post('spy')" % src, "ask")
        assert err is None, err
        self.until(lambda: self.window.cart_error is not None or self.lua("DID") == "true")
        self.whole()

    def whole(self):
        assert self.window.cart_error is None, self.window.cart_error
        svc = self.svc()
        assert svc is not None and not svc.strikes, self.stands()

    def s(self, name):
        return self.lua("home_now().shown.%s" % name)

    def say(self, id_, state=None, **attributes):
        e = self.home.states[id_]
        e["state"] = e["state"] if state is None else state
        e["attributes"].update(attributes)

    def sent(self):
        """What the home was asked to do, in its order."""
        return [(a[1].rpartition("/")[2], a[2]) for a in self.home.asked if "/services/" in a[1] and "forecast" not in a[1]]

    def tap(self, x, y):
        """A finger for two frames, `y` from the page's top, or under 0 from its foot."""
        _, top, _, h = self.ws.app_content_rect()
        self.drv.touch(x, top + (h + y if y < 0 else y))
        for _ in range(2):
            self.frame()
        self.drv.touch_up()
        for _ in range(6):
            self.frame()

    def cut(self):
        for c in list(self.home.lines):
            try:
                c.s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    answers = None

    def slowly(self, secs):
        """A request is answered every `secs` beside the console, as a board's own task does it; the host
        otherwise stands still for each."""
        host_app.dev_http.auto_run, self.answers, self.ran = secs is None, secs, time.time()

    def frame(self):
        if self.answers is not None and time.time() - self.ran >= self.answers:
            self.ran = time.time()
            host_app.moy_http.run()
        super().frame()

    def close(self):
        self.slowly(None)
        super().close()
