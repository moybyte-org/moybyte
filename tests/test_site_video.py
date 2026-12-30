"""A video on the site's What's new (site/film.js, site/build.py's notes_body)
in a real Chrome: the page asks no other host for anything until somebody
presses a still, then youtube-nocookie.com alone. Chrome's way out is a proxy
here that writes down the hosts it is asked for and answers none of them.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_site_video.py
"""

import functools
import json
import os
import socketserver
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

import test_release_notes as notes_test
import web_e2e

pytestmark = pytest.mark.skipif(not os.environ.get("MOYBYTE_WEB_E2E"),
                                reason="set MOYBYTE_WEB_E2E=1: it drives a real Chrome")

IDS = ("aB3_-xYz901", "bB3_-xYz902")
NOTES = """# Moybyte 0.24

date: 2026-01-01
lead: x

- **One.** a
  [![The first video, a river](media/0.24/a.webp "Recorded on a PC")](https://youtu.be/%s)
- **Two.** b
  [![The second video, a town](media/0.24/a.webp)](https://youtu.be/%s)
""" % IDS


class Refuses(socketserver.StreamRequestHandler):
    def handle(self):
        asked = self.rfile.readline().split()
        if len(asked) < 2:              # a connection Chrome opened ahead and left
            return
        self.server.asked.append(asked[1].decode())
        self.wfile.write(b"HTTP/1.1 502 no\r\nConnection: close\r\n\r\n")


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture
def up(tmp_path):
    from PIL import Image
    notes = tmp_path / "notes"
    (notes / "media" / "0.24").mkdir(parents=True)
    Image.new("RGB", (640, 360), (40, 90, 60)).save(notes / "media" / "0.24" / "a.webp")
    (notes / "0.24.md").write_text(NOTES)
    build = notes_test.build
    build.write_whats_new(str(tmp_path / "site"), build.palette(), notes_dir=str(notes))
    proxy = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Refuses)
    proxy.asked = []
    site = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(
        Quiet, directory=str(tmp_path / "site")))
    for s in (proxy, site):
        s.daemon_threads = True
        threading.Thread(target=s.serve_forever, daemon=True).start()
    yield "http://localhost:%d/" % site.server_address[1], proxy
    proxy.shutdown()
    site.shutdown()


FRAMES = "[...document.querySelectorAll('iframe')].map((f) => [f.src.split('?')[0], f.title, " \
         "f.referrerPolicy, document.activeElement === f])"
HIDDEN = "[...document.querySelectorAll('.film button')].map((b) => ['still', b.hidden])"
LOADED = "performance.getEntriesByType('resource').map((r) => new URL(r.name).host)"


def _youtube(asked):
    """What of `asked` is a player's. Chrome asks its own hosts whatever page it shows
    (www.gstatic.com for one), so what the page asks is read in the page too (LOADED)."""
    return sorted({a.split(":")[0] for a in asked if any(
        w in a for w in ("youtu", "ytimg", "doubleclick", "googlevideo"))})


def test_nothing_is_asked_of_youtube_until_a_press(tmp_path, up):
    web_e2e.require()
    base, proxy = up
    env = {"MOY_CHROME_ARGS": json.dumps([
        "--proxy-server=http://127.0.0.1:%d" % proxy.server_address[1],
        "--disable-background-networking", "--disable-component-update", "--disable-sync"])}

    def js(code):
        return {"js": "JSON.stringify(%s)" % code}

    look = [{"waitFor": "document.querySelectorAll('.film img').length == 2 && "
                        "[...document.querySelectorAll('.film img')].every((i) => i.complete)",
             "timeout": 15000},
            {"js": "window.scrollTo(0, document.body.scrollHeight), 1"},
            {"hover": ".film button"}, {"wait": 1500},
            js(LOADED), js(FRAMES), js(HIDDEN)]
    out, got = web_e2e.run(tmp_path, "look", "whats-new/", look, base, tmp_path / "c1", env, 500)
    before = list(proxy.asked)
    got = [json.loads(g) if isinstance(g, str) else g for g in got][1:]
    host = base.split("/")[2]
    assert set(got[0]) == {host} and len(got[0]) >= 3, out[-2000:]
    assert got[1] == [] and [h for _l, h in got[2]] == [False, False]
    assert _youtube(before) == [], "the page asked for them before a press"

    press = [{"waitFor": "document.querySelectorAll('.film button').length == 2", "timeout": 15000},
             {"press": ".film button"}, {"waitFor": "document.querySelector('iframe')", "timeout": 5000},
             {"wait": 1500}, js(FRAMES), js(HIDDEN),
             {"js": "document.querySelectorAll('.film button')[1].focus(), 1"},
             {"js": "document.activeElement.click(), 1"}, js(FRAMES), js(HIDDEN)]
    out, got = web_e2e.run(tmp_path, "press", "whats-new/", press, base, tmp_path / "c2", env, 500)
    got = [json.loads(g) if isinstance(g, str) else g for g in got]
    player = "https://www.youtube-nocookie.com/embed/"
    first, second = [g for g in got if isinstance(g, list) and g and g[0][0].startswith(player)]
    assert first == [[player + IDS[0], "The first video, a river",
                      "strict-origin-when-cross-origin", True]], out[-2000:]
    assert second == [[player + IDS[1], "The second video, a town",
                       "strict-origin-when-cross-origin", True]], "one plays at a time"
    hidden = [[h for _l, h in g] for g in got if isinstance(g, list) and g and g[0][0] == "still"]
    assert hidden == [[True, False], [False, True]]
    assert _youtube(proxy.asked) == ["www.youtube-nocookie.com"]
