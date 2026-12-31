"""A site-mode browser keeps its theme, its Settings and its badges across a
reload, as a board keeps them across a reboot (owner, 2026-10-20: "Why do they
reset? They should use the store, achievements as well").

Two page loads of the REAL console (dist/worker.js and its wasm, through
`system_persist_test.mjs`) on a static host, sharing one fake OPFS the way two
loads share an origin's: the first boots on a stored theme and SHOW FPS off,
opens a cart -- which earns First Steps and records the run in system/settings --
and the sweep carries both documents into the store; the second boots from
that store alone. The store's own crash-safety and path rules are
`store_test.mjs`'s (tests/test_web_store.py runs it); the watcher's are
tests/test_moy_sync.py's.

Needs a built dist/ (firmware/web_runner/build.sh) and node; skipped without
them, like the worker protocol suite.
"""

import base64
import json
import os
import shutil
import subprocess

import pytest

from runtime.moy_carts import parse_settings, settings_text

_HERE = os.path.dirname(os.path.abspath(__file__))
_RUNNER = os.path.abspath(os.path.join(_HERE, os.pardir, "firmware", "web_runner"))
_CART = "moybyte.star_catcher.moy"


def _have_dist():
    return all(os.path.isfile(os.path.join(_RUNNER, "dist", n))
               for n in ("worker.js", "carts.json", "micropython.mjs"))


pytestmark = [
    pytest.mark.skipif(shutil.which("node") is None, reason="node not installed"),
    pytest.mark.skipif(not _have_dist(), reason="web_runner dist/ not built"),
]


def _load(search, tree):
    """One page load over the store in `tree`: (its state, its persist lines)."""
    p = subprocess.run(["node", "system_persist_test.mjs", search, str(tree)],
                       cwd=_RUNNER, capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, "the load %s failed:\n%s\n%s" % (
        search, p.stdout[-3000:], p.stderr[-2000:])
    tagged = {}
    for line in p.stdout.splitlines():
        tag, _, rest = line.partition(" ")
        if tag in ("STATE", "PERSIST", "BATCHES"):
            tagged[tag] = json.loads(rest)
    return tagged


SETTINGS = "system/system/settings"       # the OPFS store "system", its system/settings


def _doc(tree, rel):
    raw = json.loads(tree.read_text()).get(rel)
    if raw is None:
        return None
    text = base64.b64decode(raw).decode()
    return parse_settings(text) if rel == SETTINGS else json.loads(text)


def test_theme_settings_and_badges_survive_a_reload(tmp_path):
    tree = tmp_path / "opfs.json"
    stored = {"theme": "blocks", "theme_variant": "dark", "show_fps": False}
    tree.write_text(json.dumps({SETTINGS: base64.b64encode(
        settings_text(stored).encode()).decode()}))

    first = _load("?desktop=1&cart=" + _CART, tree)
    st = first["STATE"]
    assert st["theme"]["name"] == "blocks" and st["theme"]["variant"] == "dark", \
        "the stored theme was not the one the console booted on: %r" % st["theme"]
    assert st["show_fps"] is False, "the stored SHOW FPS was overridden at boot"
    assert "first_open" in st["ach"], st["ach"]

    # The first load's own writes reached the store, the stored rows with them.
    sysdoc = _doc(tree, SETTINGS)
    assert sysdoc["theme"] == "blocks" and sysdoc["show_fps"] is False, sysdoc
    assert sysdoc.get("plays"), \
        "the run this load recorded never reached the store: %r\n%r" % (
            sysdoc, first["BATCHES"])
    names = json.loads(tree.read_text())
    prefs = [n for n in names if n.endswith("/moybyte.achievements/%prefs")]
    assert prefs, "the badges' prefs file never reached the store: %r" % sorted(names)
    badges = parse_settings(base64.b64decode(names[prefs[0]]).decode())["badges"]
    assert "first_open" in badges["system"]["found"], badges
    assert not [n for n in names if n.startswith("system/") and "~" in n], \
        "a committed write left its staging behind: %r" % sorted(names)
    assert not [n for n in names if n.startswith("carts/") and n.count("/") == 1], \
        "a console document landed in the carts store: %r" % sorted(names)

    second = _load("?desktop=1", tree)
    assert second["PERSIST"]["d"].startswith("loaded"), second["PERSIST"]
    st = second["STATE"]
    assert st["theme"]["name"] == "blocks" and st["theme"]["variant"] == "dark", st["theme"]
    assert st["show_fps"] is False
    assert "first_open" in st["ach"], st["ach"]
    assert st["system"].get("plays") == sysdoc["plays"]


def test_a_stored_console_from_before_the_apps_prefs_steps_through_the_door(tmp_path):
    """A browser's store from before format 2: its settings hold the apps'
    prefs rows (a badge found, Paint's open drawing) and no stamp. Its first
    load steps it as a board's door does (moy_seed.site_door): the export in
    its user files first, each app's rows into its own prefs file, the
    settings without them and the stamp, all in the store; the badge found
    before is still found, on that load and the next."""
    tree = tmp_path / "opfs.json"
    stored = {"theme": "blocks",
              "moybyte.achievements_badges": {"system": {"name": "Moybyte", "found": {
                  "decorator": [20261115, "Home Decorator", "heart", "Pick a wallpaper"]}}},
              "paint_doc": "sun", "paint_doc_kind": "drawings"}
    tree.write_text(json.dumps({SETTINGS: base64.b64encode(
        settings_text(stored).encode()).decode()}))
    first = _load("?desktop=1", tree)
    assert "decorator" in first["STATE"]["ach"], first["STATE"]["ach"]
    names = json.loads(tree.read_text())
    sysdoc = _doc(tree, SETTINGS)
    assert sysdoc["theme"] == "blocks" and not [k for k in sysdoc if "_doc" in k or "badges" in k], \
        sysdoc
    stamp = [n for n in names if n.endswith("/store.ver")]
    assert stamp and base64.b64decode(names[stamp[0]]).decode().startswith("moystore 2 "), \
        sorted(names)
    assert [n for n in names if n.endswith("Backups/moybyte-format-1.zip")], sorted(names)
    paint = [n for n in names if n.endswith("/paint/%prefs")]
    assert paint and parse_settings(base64.b64decode(names[paint[0]]).decode()) == {
        "doc": "sun", "doc_kind": "drawings"}, sorted(names)
    second = _load("?desktop=1", tree)
    assert "decorator" in second["STATE"]["ach"], second["STATE"]["ach"]


def test_a_retired_seed_leaves_the_browser_s_store_for_good(tmp_path):
    """A returning browser holds a built-in that ships no more: its folder is
    gone from the storage after one load, and the cart beside it is not."""
    tree = tmp_path / "opfs.json"
    cart = {"manifest.json": json.dumps({"format": "moy-1", "title": "Old", "version": 1,
                                         "runtime": "python", "main": "main.py"}),
            "main.py": "def _draw():\n    cls(0)\n"}
    old, mine = "carts/moybyte.moy_night.moy/", "carts/kenny.night.moy/"
    held = {d + n: base64.b64encode(t.encode()).decode() for d in (old, mine) for n, t in cart.items()}
    held[SETTINGS] = base64.b64encode(settings_text({"theme": "blocks"}).encode()).decode()
    held["system/store.ver"] = base64.b64encode(b"moystore 2 10\n").decode()
    tree.write_text(json.dumps(held))
    _load("?desktop=1", tree)
    names = json.loads(tree.read_text())
    assert not [n for n in names if n.startswith(old)], sorted(names)
    assert {mine + n for n in cart} <= set(names), sorted(names)
    _load("?desktop=1", tree)
    assert not [n for n in json.loads(tree.read_text()) if n.startswith(old)]
