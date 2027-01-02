"""What an attack on a restore and on a cart's update found."""

import os
import subprocess
import sys
from pathlib import Path

from test_backups_page import _page, _press, _s, _until, held  # noqa: F401
from ws_helpers import build_ws

from runtime import moy_fs

ROOT = Path(__file__).resolve().parent.parent


def _started_again(root):
    """The console's next start, as far as the store's first read goes."""
    subprocess.run([sys.executable, "-c", "import sys; from runtime import moy_store_base as b; "
                    "b.ensure_dirs(sys.argv[1])", root], cwd=ROOT, check=True)


def test_a_restored_note_stays_as_it_was_restored_at_the_next_start(tmp_path):
    """A note backed up, more written at its end as the last save, the note put
    back: the save's backup (`.zz.txt.moybak`) and the marker outlive the
    rename, and the start takes the restored text for a write the power cut."""
    ws = build_ws(tmp_path)
    docs = tmp_path / "files" / "Documents"
    docs.mkdir(parents=True, exist_ok=True)
    note = docs / "zz.txt"
    moy_fs._write_atomic(str(note), "Dear diary")
    ws.open_settings()
    ws.settings_layer.open_page("backups")
    ws.frame(1 / 30)
    _press(ws, "now")
    _until(ws, "ask")
    _press(ws, "everything")
    _until(ws, "list")
    moy_fs._write_atomic(str(note), "Dear diary, and then I spoiled it")
    import backups_ui
    _page(ws)._say(lambda: backups_ui.restore(_s(ws, "kept")[0]))
    _until(ws, "found")
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _s(ws, "said") == "Restored." and note.read_text() == "Dear diary"
    _started_again(ws.carts_root)
    assert note.read_text() == "Dear diary"
