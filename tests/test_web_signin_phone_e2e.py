"""A person's phone at a console's sign-in, in real Chrome: the code's page, the
home's own sign-in page and the way back (runtime/system/signin.py,
native/moy_net/moy_signin.h), from Moy Home's Setup at a pretend home.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_signin_phone_e2e.py

What only a browser can show: that it takes the console's cookie over the
redirect to another address and brings it back, that no script of a page sees
it, and that the home's page is told no address it was reached from.

Gated like its siblings (`tests/web_e2e.py`)."""

import json
import os

import pytest

import web_e2e
from test_moyhome_signin import a  # noqa: F401 -- a fixture
from test_moyhome_pages import _title, _until
from ws_helpers import no_unlock_banner  # noqa: F401 -- a fixture

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome for ~10 s)")

PHONE = {"width": 390, "height": 844, "dpr": 2, "mobile": True}
SEES = "JSON.stringify([location.origin, document.cookie, document.referrer, document.body.innerText])"
WAIT = 15000


def _browser(a, tmp_path, name, *steps):  # noqa: F811
    """A phone's browser, the console's frames going on: what its `js` steps saw."""
    _out, seen = a.beside(web_e2e.run, tmp_path, name, "", list(steps), a.home.url, tmp_path / ("chrome_" + name),
                          device=PHONE, boot_ms=1)
    return [json.loads(x) for x in seen]


def test_a_phone_signs_an_app_in_and_another_one_can_not(a, tmp_path):  # noqa: F811
    web_e2e.require()
    a.to_the_code()
    url = a.ws.signin.url()
    code, home, back = _browser(
        a, tmp_path, "phone",
        {"open": url}, {"waitFor": "document.querySelector('a[href$=\"/go\"]')", "timeout": WAIT}, {"js": SEES},
        {"press": "a[href$=\"/go\"]"}, {"waitFor": "document.querySelector('#in')", "timeout": WAIT}, {"js": SEES},
        {"press": "#in"}, {"waitFor": "location.pathname.endsWith('/back') && document.body.innerText", "timeout": WAIT},
        {"js": SEES})
    here = "http://127.0.0.1:%d" % a.host.port
    assert code[0] == back[0] == here and home[0] == a.home.url
    assert [p[1] for p in (code, home, back)] == ["", "", ""], "a script saw the console's cookie"
    assert home[2] == "", "the home was told the console's address"
    assert "Home Assistant" in code[3] and "Admin accounts don't work" in code[3]
    assert "screen" in back[3] or "console" in back[3], back[3]
    a.step("yes")

    other, = _browser(a, tmp_path, "other", {"open": url}, {"wait": 1500}, {"js": SEES})
    assert "/go" not in other[3] and "Sign in with" not in other[3], other
    assert a.ws.signin.step == "yes"
    a.press("yes")
    a.step("over")
    a.press("leave")
    _until(a, lambda: _title() == "Your home")
