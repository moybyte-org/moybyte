"""The tier and glass a page's address boots (`web_boot.page_boot`): the desk
by default at the page's ?size=, ?handheld=1 the 320x240 console, and
?handheld=1&size=WxH the full-screen tier on that glass, as the Guition S3
runs it at 480x320. The browser check is tests/test_web_first_run_e2e.py."""

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def booted(monkeypatch):
    for p in ("firmware/web_runner", "device", "runtime"):
        d = os.path.join(ROOT, p)
        if d not in sys.path:
            sys.path.insert(0, d)
    try:
        import moy_sync
        import web_boot
    except Exception as exc:  # noqa: BLE001 -- a wasm-only dep would skip, not fail
        pytest.skip("web_boot not importable on the host: %s" % exc)
    saved = dict(web_boot._S)
    got = []
    monkeypatch.setattr(web_boot, "boot", lambda root, cart=None, width=320, height=240,
                        windowed=False, **kw: got.append((cart, width, height, windowed)))
    monkeypatch.setattr(moy_sync, "served_carts", lambda: ["a.moy", "b.moy"])

    def page(query):
        del got[:]
        web_boot.page_boot("/carts", json.dumps(query))
        web_boot._S.pop("page_start", None)
        return got[0]
    yield page
    web_boot._S.clear()
    web_boot._S.update(saved)


@pytest.mark.parametrize("query,want", [
    ({}, (None, 1024, 600, True)),
    ({"size": "1280x720", "zoom": "0"}, (None, 1280, 720, True)),
    ({"size": "480x320"}, (None, 480, 320, True)),
    ({"handheld": "1"}, (None, 320, 240, False)),
    ({"handheld": "1", "size": "480x320"}, (None, 480, 320, False)),
    ({"handheld": "1", "size": "1024x600"}, (None, 1024, 600, False)),
    ({"handheld": "1", "size": "480"}, (None, 320, 240, False)),
    ({"handheld": "1", "size": "axb"}, (None, 320, 240, False)),
    # The one-cart player stays the 320x240 console whatever glass the page
    # passes beside its ?cart=.
    ({"cart": "a.moy", "size": "844x390", "zoom": "0"}, ("a.moy", 320, 240, False)),
], ids=lambda v: json.dumps(v) if isinstance(v, dict) else "")
def test_the_address_picks_the_tier_and_its_glass(booted, query, want):
    assert booted(query) == want


@pytest.mark.parametrize("query,plays", [
    ({}, True),
    ({"start": "1"}, True),
    ({"dev": "1"}, False),
    ({"cart": "a.moy"}, False),
])
def test_the_boot_animation_plays_where_the_console_turns_on(booted, query, plays):
    """The boot animation (web_boot._BootPlay) plays where a console turns on,
    and not in the moy CLI's reload loop or the one-cart player."""
    import web_boot
    web_boot._S["boot"] = "made"
    booted(query)
    assert (web_boot._S["boot"] is not None) == plays
