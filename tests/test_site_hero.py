"""The site's hero is a click-to-start console (site/build.py).

Before the click the page holds a STILL of the real console and nothing else:
no iframe, no reference to the player in its markup, so the visitor's browser
never fetches the wasm. The stills are captured from the player the build ships
(`capture_stills`, run with node and Chrome by the Pages job; the browser
suites own the driver), so what is pinned here is the wiring: the build asks
for them against its own copy of the player, a failed capture stops the build,
and the page starts the console the way the stills were taken.
"""

import importlib.util
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_build():
    path = os.path.join(ROOT, "site", "build.py")
    spec = importlib.util.spec_from_file_location("_moy_site_build_hero", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


build = _load_build()


def _player(root):
    src = os.path.join(root, "dist")
    os.makedirs(src)
    with open(os.path.join(src, "index.html"), "w") as f:
        f.write("<!doctype html><script>\n%s\n</script>\n" % build.CHANNEL_LINE)
    return src


def _site(tmp_path, monkeypatch, capture):
    monkeypatch.setattr(build, "PLAYER_SRC", _player(str(tmp_path)))
    monkeypatch.setattr(build, "capture_stills", capture)
    out = str(tmp_path / "_site")
    monkeypatch.setattr(sys, "argv", ["build.py", "--out", out, "--firmware",
                                      str(tmp_path / "none")])
    build.main()
    return out, open(os.path.join(out, "index.html"), encoding="utf-8").read()


def _fake_capture(calls):
    def capture(player, media):
        calls.append(player)
        os.makedirs(media, exist_ok=True)
        for name, _scheme in build.STILLS:
            with open(os.path.join(media, "console-%s.png" % name), "wb") as f:
                f.write(b"png")
    return capture


def test_the_stills_are_captured_from_the_player_the_build_ships(tmp_path, monkeypatch):
    calls = []
    out, html = _site(tmp_path, monkeypatch, _fake_capture(calls))
    assert calls == [os.path.join(out, "player")]
    for name in ("night", "day"):
        assert os.path.exists(os.path.join(out, "media", "console-%s.png" % name))
    # Night under a dark scheme, Day (the <img>) otherwise.
    assert re.search(r'<source id="still-night" media="\(prefers-color-scheme: dark\)" '
                     r'srcset="media/console-night.png">', html)
    assert 'src="media/console-day.png"' in html


def test_no_player_is_loaded_before_the_click(tmp_path, monkeypatch):
    _, html = _site(tmp_path, monkeypatch, _fake_capture([]))
    markup, script = html.split("<body>", 1)[1].split("<script>", 1)
    assert "<iframe" not in markup and "player/" not in markup
    assert 'id="try"' not in html, "the Try it section is folded into the hero"
    # The start is a button (Enter works) and Expand waits for it.
    assert re.search(r'<button class="still" id="still"', markup)
    assert re.search(r'<button class="exp" id="expand" type="button" hidden', markup)
    # The iframe is only ever made by the start.
    assert script.index('createElement("iframe")') > script.index("function show(")


def test_nothing_is_drawn_over_the_stage_before_the_boot_animation(tmp_path, monkeypatch):
    """From the click to the player's first frame (the boot animation's, which
    the player says with moyLive) the still holds the place: no loader, no
    words over it."""
    _, html = _site(tmp_path, monkeypatch, _fake_capture([]))
    stage = html.split('id="stage"', 1)[1].split("</div>", 1)[0]
    assert re.sub(r"<[^>]*>|&#\d+;|\s", "", stage.split("</button>", 1)[1]) == "Close", stage
    assert "Starting the console" not in html and 'class="boot"' not in html
    assert '"loading"' not in html


def test_the_console_starts_as_the_stills_were_taken(tmp_path, monkeypatch):
    """One console, no tiers to pick: it lays itself out from its frame's
    room. Its start is the still's query: the Editor on Star Catcher's code
    with its game playing, which the console opens as a window on the desk
    (web_boot.start_edit), only there: in console mode, a frame without the
    desk's room, the visit lands on the home (`only=desk`)."""
    _, html = _site(tmp_path, monkeypatch, _fake_capture([]))
    assert 'return "?edit=moybyte.star_catcher.moy&tab=code&play=1&only=desk"' in html
    assert "handheld=1" not in html and 'class="tab' not in html and "data-tier" not in html
    assert build.STILL_QUERY == ("?desktop=1&edit=moybyte.star_catcher.moy"
                                 "&tab=code&play=1")
    # The capture fails unless the Editor is a window, its game plays and the
    # frame shot is clean (no catch flash): the frame the wait checked, copied
    # aside in the same call, not the canvas as it is by the shot.
    assert "s.wins.menu[2] < 1024" in build.STILL_STATE
    assert "'desktop' in s.wins" in build.STILL_STATE
    assert "__stillTake(s.wins.desktop)" in build.STILL_WAIT
    assert build.STILL_SHOT == {"shot": "still", "canvas": "window.__still"}
    assert "__stillClean(window.__still, window.__stillRect)" in build.STILL_STATE


def test_a_failed_capture_stops_the_build(tmp_path, monkeypatch):
    def broken(player, media):
        raise SystemExit("!! capturing the night still failed")
    with pytest.raises(SystemExit):
        _site(tmp_path, monkeypatch, broken)


def test_the_hero_gif_is_gone():
    assert not os.path.exists(os.path.join(ROOT, "site", "hero.gif"))


def test_one_scheme_drives_the_page_the_still_and_the_console(tmp_path, monkeypatch):
    """The page's scheme is <html data-scheme>, set before the first paint
    from the visitor's remembered switch or the system's scheme; the CSS, the
    still's night source and the console's ?scheme= all read it, and the
    switch's flip restarts a running console. Without script the CSS and the
    still follow the system's scheme alone."""
    _, html = _site(tmp_path, monkeypatch, _fake_capture([]))
    head = html.split("<style>", 1)[0]
    assert "documentElement.dataset.scheme = s" in head
    assert build.SCHEME_KEY in head
    assert ':root[data-scheme="light"]{' in html
    assert "@media (prefers-color-scheme: light){\n  :root:not([data-scheme]){" in html
    assert '<button class="scheme" id="scheme" type="button" hidden>' in html
    body = html.split("<body>", 1)[1]
    assert '"&scheme=" + document.documentElement.dataset.scheme' in body
    assert 'getElementById("still-night")' in body
    assert 'document.addEventListener("moyscheme"' in body
    # The system's scheme is read in one place, the scheme script's.
    assert body.count("matchMedia(\"(prefers-color-scheme") == 1
