"""What a person's home gave the console is nowhere but in the console's own
flash (native/moy_net/moy_vault.h): not in the store, so not on a card and in
no backup of it, not in what a browser that is signed in may ask for, not in
the log and not on the cable."""

import binascii
import os
import urllib.parse
import zipfile

import seal_client
import test_web_signin as W
from runtime import backup_job, moy_log, signin
from test_app_secrets import ws  # noqa: F401 -- a fixture
from test_moy_webhost import free_port, wh
from test_signin import lib  # noqa: F401 -- a fixture
from test_signin_page import P  # noqa: F401 -- a fixture
from test_signin_token import T, srv  # noqa: F401 -- fixtures
from test_signin_vault import ACTIVE

GAVE = ("access-1", "refresh/+&=1")


def _written(text):
    """The ways a text may stand in another."""
    b = text.encode()
    return (b, urllib.parse.quote(text, safe="").encode(), binascii.hexlify(b), binascii.b2a_base64(b).rstrip(b"=\n")[:-1],
            b.replace(b"/", b"\\/"))


def _clean(where, got):
    b = got.encode() if isinstance(got, str) else bytes(got)
    for text in GAVE:
        for form in _written(text):
            assert form not in b, (where, text)


def _tree(top):
    for folder, _dirs, files in os.walk(top):
        for name in files:
            yield os.path.join(folder, name)


def test_a_sign_in_is_nowhere_a_card_a_backup_a_browser_or_a_log_has(P, T, srv, tmp_path, capfd):  # noqa: F811
    import console_webhost
    root = P.ws.carts_root
    P.h.stop()
    P.h = P.ws.webhost = wh.WebHost(root, auth=str(W._system(tmp_path)), port=free_port(),
                                    system=console_webhost.ConsoleSystem(P.ws),
                                    backup=console_webhost.ConsoleBackup(P.ws, root))
    P.h.start(ip="127.0.0.1")
    page = W._paired(P.h)
    P.open()
    P.go()
    P.phone()
    P.back()
    P.go()
    P.press("yes")
    P.press("leave")
    T.go()
    assert T.at(0)[0] == ACTIVE and T.used() == "access-1"
    page.sign_in()

    P.ws.prefs._flush()
    for path in _tree(os.path.dirname(root)):
        with open(path, "rb") as f:
            _clean(path, f.read())
    job = backup_job.Backup(root, "all.zip")
    for steps in (job.scan(), job.write()):
        for _ in steps:
            pass
    with zipfile.ZipFile(job.path) as z:
        for name in z.namelist():
            _clean(name, z.read(name))

    asked = 0
    for path in ("/", "/carts.json", "/files.json", "/trash.json", "/apps.json", "/console.json", "/store.json",
                 "/open", "/gpio", "/sync", "/update", "/official", "/wifi", "/backup", "/s/", "/auth"):
        try:
            st, got = page.call("GET", path)
        except seal_client.Refused as no:           # answered in the clear, or no such page
            st, got = no.status, repr(no.args) + repr(no.doc)
        asked += st == 200
        _clean(path, got)
    assert asked >= 5

    _clean("the log", repr(moy_log.read(0, 512)))
    _clean("Settings", repr(signin.rows()))
    out, err = capfd.readouterr()
    _clean("the cable", out + err)
