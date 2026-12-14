"""The console's key table (`runtime/host/shortcuts.py`) and the Handbook's
Shortcuts page generated from it (docs/history/input_review_2026-12.md §5.3,
change 15): every verb has a key on every host, a browser's never one the
browser keeps, and F1 opens the Handbook from every surface."""

import pytest

from runtime import shortcuts
from runtime.handbook_source import collect
from ws_helpers import build_ws, make_drv
from runtime import moy_input as mi


def test_every_verb_has_a_key_on_every_host():
    for verb, keys in shortcuts.ROWS:
        assert keys.get("keys"), verb
        for host, _title in shortcuts.HOSTS:
            assert shortcuts.keys(keys, host).strip(), (verb, host)


def test_a_browser_never_names_a_key_the_browser_keeps():
    for verb, keys in shortcuts.ROWS:
        said = shortcuts.keys(keys, "browser")
        for kept in shortcuts.BROWSER_KEEPS:
            # Super only under the Keyboard Lock a full screen takes
            assert kept not in said or (kept == "Super" and "full screen" in said), (verb, said)


def test_the_handbook_has_the_shortcuts_page_a_step_per_host():
    page = [p for kind, p in collect() if p["id"] == "shortcuts"]
    assert len(page) == 1
    steps = page[0]["steps"]
    assert [s["h"] for s in steps] == [t for _h, t in shortcuts.HOSTS]
    for s in steps:
        for verb, _k in shortcuts.ROWS:
            assert verb + ": " in s["p"], (s["h"], verb)


@pytest.mark.parametrize("where", ["home", "settings"])
def test_f1_opens_the_handbook_from_every_surface(tmp_path, where):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    if where == "settings":
        ws.open_settings()
    for _ in range(2):
        drv.frame(1 / 30)
    drv.key_down(mi.KEY_F1)
    drv.frame(1 / 30)
    drv.key_up(mi.KEY_F1)
    for _ in range(3):
        drv.frame(1 / 30)
    assert ws.wm.input_kind() == "handbook"
