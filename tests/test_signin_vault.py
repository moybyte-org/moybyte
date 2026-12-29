"""What a sign-in gave the console (native/moy_net/moy_vault.h, A GRANT): a row
no app reads, writes or hears of, whose access token goes where a secret does."""

import ctypes
import json
from pathlib import Path

import pytest

from runtime import moy_http as N
from runtime import moybyte
from runtime.host import net_binding as nb

from test_app_secrets import _asks, app, wire, ws  # noqa: F401 -- fixtures

NONE, PENDING, ACTIVE = range(3)
REFRESH, ACCESS, CLIENT = "refresh-not-real", "access-not-real", "http://192.168.1.7/"


class Grant(ctypes.Structure):
    _fields_ = [("app", ctypes.c_char * 65), ("name", ctypes.c_char * 33), ("address", ctypes.c_char * 144),
                ("client", ctypes.c_char * 80), ("refresh", ctypes.c_char * 385)]


class Vault:
    def __getattr__(self, name):
        fn = getattr(nb._lib(), "moy_vault_" + name)
        return lambda *a: fn(*[x.encode() if isinstance(x, str) else x for x in a])

    def at(self, i):
        out = Grant()
        st = nb._lib().moy_vault_grant_at(i, ctypes.byref(out))
        return (st,) + tuple(getattr(out, f).decode() for f, _ in out._fields_)

    def line(self, app, name, url):
        out, lent = ctypes.create_string_buffer(515), ctypes.c_uint32()
        n = nb._lib().moy_vault_line(app.encode(), name.encode(), url.encode(), 1, out, ctypes.byref(lent))
        self.lent = lent.value
        assert len(out.value) == n
        return out.value.decode()


@pytest.fixture
def V(ws):  # noqa: F811
    return Vault()


def _signed_in(V, app="t.one", name="home", address="http://192.168.1.5:8123"):
    assert V.grant(app, name, address, CLIENT, REFRESH) == 0
    assert V.grant_yes(app, name) == 0
    assert V.access(app, name, ACCESS, 1800000) == 0


def _known(pid, app, script=b"n = 1"):
    """Process `pid` ran `script`, which the console holds for `app` (moy_proof.h)."""
    c = nb._lib()
    c.moy_proof_open.restype = ctypes.c_void_p
    assert N.proof_watch(pid) == 0
    r = ctypes.c_void_p(c.moy_proof_open(pid))
    c.moy_proof_add(r, script, ctypes.c_size_t(len(script)))
    c.moy_proof_close(r)
    assert N.code_put(app, 2, N.proof_sums(pid)) == 0


def test_nothing_of_it_is_used_before_the_yes(V):
    url = "http://192.168.1.5:8123/api/"
    assert V.grant("t.one", "home", url[:-4], CLIENT, REFRESH) == 0
    assert V.at(0) == (PENDING, "t.one", "home", "http://192.168.1.5:8123", CLIENT, REFRESH)
    assert V.access("t.one", "home", ACCESS, 1000) == -13 and V.line("t.one", "home", url) == ""
    assert V.grant("t.one", "home", url[:-4], CLIENT, "second-try") == 0, "a pending one is replaced"
    assert V.at(0)[0] == PENDING and V.at(0)[-1] == "second-try" and V.at(1)[0] == NONE
    assert V.grant_yes("t.one", "home") == 0 and V.line("t.one", "home", url) == ""
    assert V.access("t.one", "home", ACCESS, 1000) == 0
    assert V.line("t.one", "home", url) == "Authorization: Bearer %s\r\n" % ACCESS


def test_the_access_token_goes_to_its_address_for_its_app_and_its_time(V):
    _signed_in(V)
    good = "http://192.168.1.5:8123/api/states"
    assert ACCESS in V.line("t.one", "home", good)
    for who, name, url in (
            ("t.two", "home", good), ("t.one", "ha", good), ("t.one", "home", good.replace("http", "https")),
            ("t.one", "home", good.replace(":8123", "")), ("t.one", "home", good.replace("1.5", "1.6"))):
        assert V.line(who, name, url) == "", (who, name, url)
    nb._skew_clock(1799000)
    assert ACCESS in V.line("t.one", "home", good)
    nb._skew_clock(1001)
    assert V.line("t.one", "home", good) == ""
    assert V.access("t.one", "home", ACCESS, 1000) == 0 and V.access("t.one", "home", "", 0) == 0
    assert V.line("t.one", "home", good) == ""


def test_an_app_asks_with_it_and_can_do_nothing_else_to_it(V, app, wire):  # noqa: F811
    one = app("t.one")
    one(moybyte.secret_set, "home", wire.url, "Authorization: Bearer typed")
    assert V.grant("t.one", "home", wire.url, CLIENT, REFRESH) == 0
    assert _asks(one, wire.url + "/a", "home")[0] == 200        # the typed one, until the yes
    assert V.grant_yes("t.one", "home") == 0
    assert not one(moybyte.secret_has, "home"), "the typed one is gone, and the grant is not told"
    with pytest.raises(OSError) as e:
        _asks(one, wire.url + "/a", "home")
    assert e.value.args[0] == 13
    assert V.access("t.one", "home", ACCESS, 1000) == 0
    with pytest.raises(OSError):
        _asks(one, wire.url + "/b", "home")                     # its scripts are nobody's
    _known(one.pid, "t.one")
    assert _asks(one, wire.url + "/b", "home")[0] == 200
    first, second = (head for head, _ in wire.asked)
    assert "Authorization: Bearer typed" in first and "Authorization: Bearer " + ACCESS in second
    assert REFRESH not in str(wire.asked)
    with pytest.raises(OSError) as e:
        one(moybyte.secret_set, "home", wire.url, "Authorization: Bearer mine")
    assert e.value.args[0] == 13
    one(moybyte.secret_set, "home", wire.url, "")
    assert V.at(0)[0] == ACTIVE and V.at(0)[-1] == REFRESH


def test_no_face_an_app_has_names_a_grant():
    root = Path(__file__).resolve().parents[1]
    rows = json.loads((root / "native/moy_net/face.json").read_text())
    said = json.dumps(rows)
    assert "moy_vault_set" in said
    for name in ("moy_vault_grant", "moy_vault_access", "moy_vault_line", "moy_vault_refused", "moy_signin_take"):
        assert name not in said and not hasattr(N, name[4:])


def test_a_new_refresh_token_takes_the_last_ones_place(V):
    _signed_in(V)
    assert V.grant_turn("t.one", "home", "another") == 0
    assert V.at(0)[0] == ACTIVE and V.at(0)[-1] == "another"
    for bad in ("", "a b", 'a"', "a\\", "a\r\nb", "x" * 385):
        assert V.grant_turn("t.one", "home", bad) == -22, bad
    assert V.at(0)[-1] == "another" and V.grant_turn("t.one", "no", "a") == -2


def test_a_removed_app_s_grant_waits_to_be_taken_back(V):
    _signed_in(V)
    assert V.forget("t.one") == 1
    assert V.at(0)[0] == PENDING and V.line("t.one", "home", "http://192.168.1.5:8123/") == ""
    assert V.access("t.one", "home", ACCESS, 1000) == -13
    assert V.grant_drop("t.one", "home") == 0 and V.at(0)[0] == NONE and V.grant_drop("t.one", "home") == -2


def _bad(writes):
    ctypes.c_uint32.in_dll(nb._lib(), "moy_vault_host_bad").value = writes


URL = "http://192.168.1.5:8123"


@pytest.mark.parametrize("bad, rc, left", [(0b0, 2, PENDING), (0b1, -5, PENDING), (0b10, -5, NONE), (0b110, -5, PENDING)])
def test_a_removed_app_leaves_nothing_a_cart_of_its_id_could_use(V, bad, rc, left):
    """The flash refuses the typed one's end, the pending, or that and the grant's end."""
    _signed_in(V)
    assert V.set("t.one", "other", URL, "Authorization: Bearer typed") == 0
    _bad(bad)
    assert V.forget("t.one") == rc and V.at(0)[0] == left
    _bad(0)
    assert V.line("t.one", "other", URL) == "" == V.line("t.one", "home", URL)
    assert V.access("t.one", "home", ACCESS, 1000) == (-13 if left else -2)


def test_a_typed_token_does_not_come_back_after_a_sign_out(V):
    assert V.set("t.one", "home", URL, "Authorization: Bearer typed") == 0
    assert V.grant("t.one", "home", URL, CLIENT, REFRESH) == 0
    _bad(0b10)
    assert V.grant_yes("t.one", "home") == 1, "said: the flash still has it"
    assert V.line("t.one", "home", URL) == ""
    _bad(0b1)
    assert V.grant_drop("t.one", "home") == -5 and V.at(0)[0] == ACTIVE and V.line("t.one", "home", URL) == ""
    assert V.grant_drop("t.one", "home") == 0 and V.at(0)[0] == NONE and V.line("t.one", "home", URL) == ""


def test_a_sign_in_given_up_leaves_the_typed_token(V):
    assert V.set("t.one", "home", URL, "Authorization: Bearer typed") == 0
    assert V.grant("t.one", "home", URL, CLIENT, REFRESH) == 0
    assert V.set("t.one", "home", URL, "Authorization: Bearer typed2") == 0, "a pending one is in nobody's way"
    assert V.grant_drop("t.one", "home") == 0
    assert "typed2" in V.line("t.one", "home", URL)


def test_what_is_no_grant_and_no_more_than_two(V):
    good = ["t.one", "home", "https://ha.example", CLIENT, REFRESH]
    for i, bad in ((0, ""), (0, "a" * 65), (1, ""), (1, "A"), (2, "ha.example"), (2, "http://a/b"), (2, "http://" + "h" * 128),
                   (3, ""), (3, "a b"), (4, ""), (4, "x" * 385)):
        row = good[:i] + [bad] + good[i + 1:]
        assert V.grant(*row) == -22, row
    assert V.at(0)[0] == NONE
    assert V.grant(*good) == 0 and V.at(0)[3] == "https://ha.example:443"
    assert V.grant("t.two", *good[1:]) == 0 and V.grant("t.three", *good[1:]) == -28
    assert V.at(2)[0] == NONE and V.at(-1)[0] == NONE
