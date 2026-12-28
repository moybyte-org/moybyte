"""The phone's way through a sign-in (native/moy_net/moy_signin.h): one phone,
one way back, one code, each in its time."""

import base64
import ctypes
import hashlib
from urllib.parse import parse_qs, urlsplit

import pytest

from runtime import moy_http  # noqa: F401 -- the part that carries it
from runtime.host import net_binding as nb

HOME, HERE = "http://192.168.1.5:8123", "192.168.1.7"
OFF, SHOWN, CLAIMED, BACK, ENDED = range(5)
TIME, DENIED, STOPPED = 1, 2, 3
SHOW_MS, BACK_MS = 300000, 600000


class Code(ctypes.Structure):
    _fields_ = [("home", ctypes.c_char * 144), ("client", ctypes.c_char * 73), ("code", ctypes.c_char * 129),
                ("verifier", ctypes.c_char * 44)]


@pytest.fixture
def lib():
    c = nb._lib()
    c.moy_signin_answer.restype = ctypes.c_size_t
    c.moy_signin_answer.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
    yield c
    c.moy_signin_stop()


def start(c, home=HOME, here=HERE, s256=1):
    assert c.moy_signin_start(home.encode(), here.encode(), s256) == 0
    return address(c)


def address(c):
    out = ctypes.create_string_buffer(128)
    return out.value.decode() if c.moy_signin_url(out) else ""


def state(c):
    why = ctypes.c_int()
    return c.moy_signin_state(ctypes.byref(why)), why.value


def take(c):
    got = Code()
    return got if c.moy_signin_take(ctypes.byref(got)) else None


def ask(c, target, host=HERE, cookie=None, method="GET", more=""):
    head = "%s %s HTTP/1.1\r\nHost: %s\r\n%s%s\r\n" % (
        method, target, host, "Cookie: x=1; moy_s=%s; y=2\r\n" % cookie if cookie is not None else "", more)
    out = ctypes.create_string_buffer(2048)
    n = c.moy_signin_answer(head.encode(), len(head), out)
    head, body = out.raw[:n].decode().split("\r\n\r\n", 1)
    rows = [r.split(": ", 1) for r in head.split("\r\n")[1:]]
    got = {k: v for k, v in rows}
    assert len(got) == len(rows) and int(got["Content-Length"]) == len(body)
    assert got["Cache-Control"] == "no-store" and got["Referrer-Policy"] == "no-referrer"
    assert got["X-Frame-Options"] == "DENY" and "frame-ancestors 'none'" in got["Content-Security-Policy"]
    assert not [k for k in got if k.startswith("Access-Control")]
    return int(head.split(" ")[1]), got, body


def claim(c, url):
    st, head, _ = ask(c, urlsplit(url).path + "/go")
    assert st == 302
    return head["Set-Cookie"].split(";")[0].split("=")[1], head["Location"]


def test_a_phone_is_sent_to_the_server_and_back_with_a_code_taken_once(lib):
    url = start(lib)
    path = urlsplit(url).path
    assert url.startswith("http://192.168.1.7/s/") and len(path) == 35 and state(lib) == (SHOWN, 0)
    for _ in range(3):                          # a phone that loads the link by itself claims nothing
        st, head, body = ask(lib, path)
        assert st == 200 and "Set-Cookie" not in head and HOME in body and 'href="%s/go"' % path in body
    assert state(lib) == (SHOWN, 0)
    cookie, to = claim(lib, url)
    head = ask(lib, path + "/go", cookie=cookie)[1]
    assert "Path=%s;" % path in head["Set-Cookie"] and "HttpOnly" in head["Set-Cookie"] and "SameSite=Lax" in head["Set-Cookie"]
    q = {k: v[0] for k, v in parse_qs(urlsplit(to).query).items()}
    assert to.startswith(HOME + "/auth/authorize?") and state(lib) == (CLAIMED, 0) and address(lib) == ""
    assert q["client_id"] == "http://192.168.1.7/" and q["redirect_uri"] == url + "/back" and q["response_type"] == "code"
    assert len({cookie, q["state"], path[3:]}) == 3 and q["code_challenge_method"] == "S256"
    assert take(lib) is None
    st, _, body = ask(lib, path + "/back?code=abc-123&state=" + q["state"], cookie=cookie)
    assert st == 200 and "look at the console" in body and state(lib) == (BACK, 0)
    got = take(lib)
    assert (got.home.decode(), got.client.decode(), got.code) == (HOME, q["client_id"], b"abc-123")
    digest = base64.urlsafe_b64encode(hashlib.sha256(got.verifier).digest()).rstrip(b"=").decode()
    assert digest == q["code_challenge"] and len(got.verifier) == 43
    assert take(lib) is None
    assert ask(lib, path + "/back?code=other&state=" + q["state"], cookie=cookie)[0] == 200
    assert take(lib) is None, "a second way back brings no code"
    assert ask(lib, path, cookie=cookie)[0] == 200


def test_a_server_without_s256_is_sent_none(lib):
    cookie, to = claim(lib, start(lib, "https://ha.example/", s256=0))
    assert "code_challenge" not in to and to.startswith("https://ha.example/auth/authorize?")
    path, said = to.split("%2Fs%2F")[1][:32], to.split("&state=")[1]
    ask(lib, "/s/%s/back?state=%s&code=a" % (path, said), cookie=cookie)
    assert take(lib).verifier == b""


def test_whoever_is_not_the_first_phone_changes_nothing(lib):
    url = start(lib)
    path = urlsplit(url).path
    cookie, to = claim(lib, url)
    said = to.split("&state=")[1].split("&")[0]
    back = path + "/back?code=x&state="
    wrong = cookie[:-1] + ("0" if cookie[-1] != "0" else "1")
    for target, kw, st in (
            (path, {}, 403), (path, {"cookie": wrong}, 403), (path + "/go", {"cookie": ""}, 403), (path + "/go", {}, 403),
            (back + said, {}, 403), (back + said, {"cookie": wrong}, 403),
            (back + wrong, {"cookie": cookie}, 403), (back, {"cookie": cookie}, 403),
            (path + "/back?error=access_denied", {"cookie": cookie}, 403),
            (path + "/back?error=access_denied&state=" + said, {}, 403),
            (back.replace("=x", "=") + said, {"cookie": cookie}, 400),
            (back.replace("=x", "=%0d%0a") + said, {"cookie": cookie}, 400),
            (back.replace("=x", "=" + "x" * 129) + said, {"cookie": cookie}, 400)):
        assert ask(lib, target, **kw)[0] == st, (target, kw)
        assert state(lib) == (CLAIMED, 0) and take(lib) is None
    assert ask(lib, back + said, cookie=cookie)[0] == 200 and take(lib) is not None


def test_only_its_address_answers_and_only_a_get_claims_it(lib):
    url = start(lib)
    path = urlsplit(url).path
    for target, kw, st in (
            ("/", {}, 404), ("/index.html", {}, 404), ("/sync", {}, 404), ("/auth", {"method": "POST"}, 405),
            ("/s/", {}, 404), ("/s/" + "0" * 32, {}, 404), (path + "/", {}, 404), (path + "?a", {}, 404), (path[:-1], {}, 404),
            (path + "/other", {}, 404), (path + "/go?a", {}, 404), (path + "/go", {"method": "HEAD"}, 405),
            (path, {"method": "HEAD"}, 405), (path, {"method": "POST"}, 405),
            (path, {"host": "evil.example"}, 404), (path, {"host": HERE + ":80"}, 404), (path, {"host": ""}, 404),
            (path, {"more": "Host: %s\r\n" % HERE}, 404)):
        assert ask(lib, target, **kw)[0] == st, (target, kw)
        assert state(lib) == (SHOWN, 0)
    assert ask(lib, path + "/go")[0] == 302


def test_cancelled_at_the_server(lib):
    url = start(lib)
    cookie, to = claim(lib, url)
    said = to.split("&state=")[1].split("&")[0]
    assert ask(lib, urlsplit(url).path + "/back?error=access_denied&state=" + said, cookie=cookie)[0] == 200
    assert state(lib) == (ENDED, DENIED) and not lib.moy_signin_on()


@pytest.mark.parametrize("step", ["shown", "claimed", "back"])
def test_each_step_has_its_time_and_a_stop_wipes(lib, step):
    url = start(lib)
    path = urlsplit(url).path
    if step != "shown":
        cookie, to = claim(lib, url)
        said = to.split("&state=")[1].split("&")[0]
        back = path + "/back?code=x&state=" + said
    if step == "back":
        ask(lib, back, cookie=cookie)
    nb._skew_clock((SHOW_MS if step == "shown" else BACK_MS) - 1000)
    assert lib.moy_signin_on()
    nb._skew_clock(1000)
    assert not lib.moy_signin_on() and state(lib) == (ENDED, TIME) and take(lib) is None
    assert ask(lib, path)[0] == 404
    if step != "shown":
        assert ask(lib, back, cookie=cookie)[0] == 404
    again = start(lib)
    assert again != url and state(lib) == (SHOWN, 0) and ask(lib, path)[0] == 404
    lib.moy_signin_stop()
    assert state(lib) == (ENDED, STOPPED) and address(lib) == ""


def test_what_is_no_address_is_refused(lib):
    for home, here in (("ftp://a", HERE), ("http://a/b", HERE), ("http://u:p@a", HERE), ("http://a b", HERE),
                       ("http://a\r\nX: y", HERE), ("http://a", ""), ("http://a", "1.2.3.4/x"),
                       ("http://a", "a\r\nb"), ("http://a", "1" * 64), ("a", HERE), ("http://" + "h" * 128, HERE)):
        assert lib.moy_signin_start(home.encode(), here.encode(), 1) == -22, (home, here)


def test_the_longest_address_fits_its_answer(lib):
    url = start(lib, "https://%s:65535" % ("h" * 127), "a" * 63)
    assert ask(lib, urlsplit(url).path, host="a" * 63)[2].endswith("Continue</a>")
    st, head, _ = ask(lib, urlsplit(url).path + "/go", host="a" * 63)
    assert st == 302 and "code_challenge=" in head["Location"] and len(head["Location"].split("code_challenge=")[1]) == 43
