"""A console's backup kept on this computer and sent back (#480), in a REAL
browser against the board twin (serve.py `--carts D --backup FREE`: the board's
own /backup backend, device/console_webhost.ConsoleBackup, over D's store).

One page, driven as a person drives it -- the system menu, Settings' Backups
row, the page's keys and the browser's own file chooser -- through: a backup
(the file it saves is the archive the console would write, byte for byte), the
same file sent back (it lands in Backups/ whole, and the console alone asks
about it), a file that is no backup, and one that does not fit, whose sizes are
said and of which nothing is sent.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_backup_e2e.py
"""

import hashlib
import json
import os
import pathlib
import shutil
import zipfile

import pytest
import web_e2e
from test_web_persist_e2e import _serve

from runtime import backup_job, moy_backup

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome)")

ROOT = pathlib.Path(__file__).resolve().parent.parent
FREE = 40 << 20

# The blob the page hands the browser, kept where a step can hash it.
KEEP = ("(() => { const o = URL.createObjectURL; URL.createObjectURL = b => { window.__blob = b; "
        "return o.call(URL, b); }; return 'watching'; })()")
SUM = ("window.__blob.arrayBuffer().then(b => crypto.subtle.digest('SHA-256', b).then(h => 'SAVED ' + "
       "JSON.stringify({n: b.byteLength, name: window.__moySaved, sha: Array.from(new Uint8Array(h), "
       "x => x.toString(16).padStart(2, '0')).join('')})))")


def _page(cond, timeout=30000):
    return {"waitFor": "window.__moyState().then(s => { var p = s.backup; return p && (%s); })" % cond,
            "timeout": timeout}


def _say(tag):
    return {"js": "window.__moyState().then(s => '%s ' + JSON.stringify(s.backup))" % tag}


def _press(*keys):
    out = []
    for k in keys:
        out += [{"key": k}, {"wait": 300}]
    return out


def _store(tmp_path, own=5_000_000):
    carts = tmp_path / "store" / "carts"
    carts.mkdir(parents=True)
    shutil.copytree(ROOT / "system_carts" / "moybyte.star_catcher.moy", carts / "me.mine.moy")
    # a store of one cart is a page that is that game; this one is a built-in, in no backup
    shutil.copytree(ROOT / "system_carts" / "moybyte.sakura.moy", carts / "moybyte.sakura.moy")
    docs = tmp_path / "store" / "files" / "Documents"
    docs.mkdir(parents=True)
    (docs / "a.txt").write_text("note")
    (tmp_path / "store" / "files" / "Roms").mkdir()
    (tmp_path / "store" / "files" / "Roms" / "big.bin").write_bytes(os.urandom(own))
    return carts


def _files(carts):
    d = pathlib.Path(moy_backup.backups_dir(str(carts)))
    return sorted(os.listdir(d)) if d.is_dir() else []


def _said(js):
    said = {}
    for j in js:
        tag, _, doc = str(j).partition(" ")
        if doc[:1] == "{":
            said[tag] = json.loads(doc)
    return said


OPEN = ([web_e2e.DRAWN, {"wait": 2500}] + web_e2e.menu_pick("Settings") + web_e2e.settings_row("backups")
        + [_page("p.view == 'list'"), {"wait": 500}])


@pytest.mark.parametrize("device", [None, {"width": 390, "height": 844, "dpr": 2, "mobile": True}])
def test_a_backup_comes_to_this_computer_and_goes_back(tmp_path, device):
    web_e2e.require("store", "backup")
    carts = _store(tmp_path)
    b = backup_job.Backup(str(carts), "own.zip")
    for steps in (b.scan(), b.write()):
        for _ in steps:
            pass
    mine = tmp_path / "moybyte-2026-12-28-1207.zip"
    shutil.move(b.path, mine)
    other, huge = tmp_path / "holiday.zip", tmp_path / "huge.zip"
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("photo.jpg", b"x" * 99999)
    with open(huge, "wb") as f:
        f.truncate(FREE + 1)
    down = "ArrowDown"

    def back_with(path):
        return [{"key": down}, {"wait": 300}, {"key": "Enter"}, {"choose": str(path)}]
    steps = (OPEN + [{"js": KEEP}, _say("OPEN"), {"page": "list"}]
             + _press("Enter") + [_page("p.view == 'ask'"), {"wait": 400}, _say("ASK"), {"page": "ask"}]
             + _press("Enter") + [_page("p.view == 'end'", 60000), {"wait": 400}, _say("END"), {"page": "end"},
                                  {"js": SUM}]
             + _press("Enter") + [_page("p.view == 'list'")]
             + back_with(huge) + [_page("p.said"), {"wait": 300}, _say("HUGE"), {"page": "huge"}]
             + [{"key": "ArrowUp"}, {"wait": 300}] + back_with(other)
             + [_page("p.said.indexOf('not a backup') > 0"), _say("OTHER")]
             + [{"key": "ArrowUp"}, {"wait": 300}] + back_with(mine)
             + [_page("p.view == 'end'", 60000), {"wait": 400}, _say("BACK"), {"page": "back"}])
    p, base = _serve(web_e2e.free_port(), ("--carts", str(carts), "--backup", str(FREE)))
    try:
        out, js = web_e2e.run(tmp_path, "backup", "?dev=1" + ("" if device else ""), steps, base,
                              tmp_path / "chrome", boot_ms=30000, device=device)
    finally:
        p.terminate()
        p.wait(timeout=10)
    said, raw = _said(js), mine.read_bytes()
    assert said["OPEN"]["back_ok"] is True
    assert said["ASK"]["title"] == "Back up 1 game?" and said["ASK"]["l0"].startswith("With your files: 4.")
    assert said["END"]["title"] == "Saved on this computer" and said["END"]["l1"] == ""
    assert (said["SAVED"]["n"], said["SAVED"]["sha"]) == (len(raw), hashlib.sha256(raw).hexdigest()), \
        "the archive the console writes itself"
    assert said["SAVED"]["name"].startswith("moybyte-20") and said["SAVED"]["name"].endswith(".zip")
    assert said["HUGE"]["said"] == ("This backup does not fit: it is 40.0 MB, and the console has "
                                    "room for 39.7 MB.")
    assert said["OTHER"]["said"] == "This is not a backup a console made. Nothing was changed."
    assert said["BACK"]["title"] == "Look at the console"
    assert _files(carts) == [mine.name], "that one alone, and no half one"
    assert (pathlib.Path(moy_backup.backups_dir(str(carts))) / mine.name).read_bytes() == raw


def test_a_console_with_no_screen_gives_a_backup_and_takes_none(tmp_path):
    web_e2e.require("store", "backup")
    carts = _store(tmp_path)
    steps = (OPEN + [_say("OPEN"), {"page": "zero"}] + _press("Enter")
             + [_page("p.view == 'ask'"), {"wait": 400}] + _press("ArrowLeft", "Enter")
             + [_page("p.view == 'end'", 60000), _say("END")])
    p, base = _serve(web_e2e.free_port(), ("--carts", str(carts), "--backup", "0"))
    try:
        out, js = web_e2e.run(tmp_path, "backup_zero", "?dev=1&handheld=1", steps, base,
                              tmp_path / "chrome", boot_ms=30000)
    finally:
        p.terminate()
        p.wait(timeout=10)
    said = _said(js)
    assert said["OPEN"]["back_ok"] is False
    assert said["END"]["title"] == "Saved on this computer" and _files(carts) == []


def test_a_page_closed_midway_leaves_nothing(tmp_path):
    """Back during a sending, and the same page's next backup goes through."""
    web_e2e.require("store", "backup")
    carts = _store(tmp_path, 30_000_000)
    big = tmp_path / "moybyte-2026-12-28-1207.zip"
    b = backup_job.Backup(str(carts), "own.zip")
    for steps in (b.scan(), b.write()):
        for _ in steps:
            pass
    shutil.move(b.path, big)
    steps = (OPEN + [{"key": "ArrowDown"}, {"wait": 300}, {"key": "Enter"}, {"choose": str(big)},
                     _page("p.view == 'busy' && p.pct > 2 && p.pct < 90"), {"key": "Escape"},
                     _page("p.view == 'list'"), {"wait": 1000}, _say("LEFT")])
    p, base = _serve(web_e2e.free_port(), ("--carts", str(carts), "--backup", str(FREE), "--one-link"))
    try:
        out, js = web_e2e.run(tmp_path, "backup_left", "?dev=1", steps, base, tmp_path / "chrome", boot_ms=30000)
    finally:
        p.terminate()
        p.wait(timeout=10)
    assert _said(js)["LEFT"]["said"] == "" and _files(carts) == []
