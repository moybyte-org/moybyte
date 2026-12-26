"""Stage 7 wiring (docs/history/shell_ux_technical_plan_v1.md Section 3): a Project commit
PERSISTS and JOURNALS. Drives the real console (host_app + Workstation) so the
Project.commit_* verbs run, and checks each one leaves a durable undo-journal entry
whose snapshot is byte-identical to what landed on disk.
"""

import json
from tests import journal_files as jf
from pathlib import Path

from ws_helpers import build_ws_with_cart

ROOT = Path(__file__).resolve().parent.parent


def _make_ws_with_cart(tmp_path, src, title="Journaled", **kw):
    return build_ws_with_cart(tmp_path, src, title, **kw)


def _entries(cart_path):
    from runtime import moy_carts
    return jf.entries(cart_path + "/journal/journal.jsonl")


def _snap(cart_path, entry):
    # Through the journal's own reader: a snapshot that CLAIMED the publish
    # backup keeps moy_fs's stamp line, so the bytes an undo would restore are
    # what this asserts on, not the file's layout (#154).
    from runtime import moy_journal
    return jf.read_snap(cart_path + "/journal", entry)


def test_commit_code_journals_the_saved_source(tmp_path):
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    path = ws.cart["path"]
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    new = "def _draw():\n    cls(2)  # edited\n"
    ws.editor.set_text(new)
    assert ws.saves.save_code() is True                      # persists AND journals

    ents = _entries(path)
    assert [e["file"] for e in ents] == ["main.py"] * 2      # what it held, and the save
    assert _snap(path, ents[0]) == "def _draw():\n    cls(1)\n"
    assert _snap(path, ents[-1]) == new                # snapshot == the on-disk source
    assert (Path(path) / "main.py").read_text() == new


def test_commit_sprites_journals(tmp_path):
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    path = ws.cart["path"]
    ws.sheet.pset(0, 0, 5)                              # dirty the sheet
    ws.saves.save_sprites()

    ents = [e for e in _entries(path) if e["file"] == "sprites.moygfx"]
    assert ents, "a sprite commit must journal"
    assert _snap(path, ents[-1]) == (Path(path) / "sprites.moygfx").read_text()


def test_commit_config_journals(tmp_path):
    ws = _make_ws_with_cart(
        tmp_path, "def _draw():\n    cls(cfg('bg', 1))\n",
        edit=[{"key": "bg", "type": "int", "min": 0, "max": 15}])
    path = ws.cart["path"]
    ws.run.project.config["bg"] = 7
    ws.saves.save_config()

    ents = [e for e in _entries(path) if e["file"] == "config.json"]
    assert ents, "a config commit must journal"
    assert json.loads(_snap(path, ents[-1]))["bg"] == 7


def test_commit_dedup_no_duplicate_journal_entry(tmp_path):
    # Saving the SAME source twice journals ONCE (the snapshot ceiling): the second
    # commit is content-identical, so nothing is written.
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    path = ws.cart["path"]
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    same = "def _draw():\n    cls(9)\n"
    ws.editor.set_text(same)
    ws.saves.save_code()
    ws.editor.dirty = True                             # force the store write to re-run
    ws.saves.save_code()                                     # identical content

    ents = [e for e in _entries(path) if e["file"] == "main.py"]
    assert len(ents) == 2                              # deduped -- what it held, one step


def test_journal_failure_never_breaks_the_save(tmp_path, monkeypatch):
    # If journaling raises, the save it shadows still succeeds (best-effort undo).
    from runtime import moy_carts
    ws = _make_ws_with_cart(tmp_path, "def _draw():\n    cls(1)\n")
    path = ws.cart["path"]
    monkeypatch.setattr(moy_carts, "journal_append",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("journal disk full")))
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    ws.editor.set_text("def _draw():\n    cls(3)\n")
    assert ws.saves.save_code() is True                      # save still reports success
    assert "cls(3)" in (Path(path) / "main.py").read_text()
