"""system/settings stays under one declared ceiling however long a console
lives: a board reads the file whole (its boot's load), and a file that only
grows ends as a run the Python heap cannot find (a Moy Mesh frame's
MemoryError on a T-Deck whose file had reached 30 KB).

Every row that grows with use is driven far past its own bound here, the
way a console's life drives it: carts installed and removed, a cable push
of each release's browser console add-on (whose tidy removes the one before
with no removal), and runs of more carts than the play records keep. The
file must end under SETTINGS_CEILING. An app's prefs are no rows of it
(each app keeps its own file, native/moy_spine/moy_settings.h's THE APPS'
PREFS): tests/test_app_prefs.py holds a prefs write away from it."""

from ws_helpers import build_ws

# The most system/settings may hold, in bytes, after any amount of use: the
# rows that grow with use at their bounds, and the rest of a console's.
SETTINGS_CEILING = 48 * 1024

ROUNDS = 500            # carts installed and removed, add-ons, runs


def _churn_carts(ws):
    consent = ws.consent
    for i in range(ROUNDS):
        aid = "local.cart_%03d" % i
        consent.record(aid, ["graphics", "input", "prefs"])
        consent.forget(aid)                         # its removal (pkg.removed)
        consent.made("web_console_%012x" % i)       # a release's add-on, pushed
    carts = ws.carts
    for i in range(ROUNDS):
        carts._note_play("/sd/moybyte/carts/a_cart_with_a_long_folder_name_%03d.moy" % i)


def test_the_settings_file_stays_under_its_ceiling(tmp_path):
    ws = build_ws(tmp_path)
    _churn_carts(ws)
    ws.system.flush()
    size = len(ws.system.file().encode())
    assert size <= SETTINGS_CEILING, (size, sorted(
        ((len(ws.system.text(k)), k) for k in ws.system.keys()), reverse=True)[:6])
