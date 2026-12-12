"""The Workstation's members built at their first use (runtime/shell/console.py:
`editor_app`, `update_ui`, `web`): a booted desk has built none of them nor
imported their modules, and each is there the moment something reads it."""

import json
import os
import subprocess
import sys

from runtime.host_app import build_workstation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAZY = ("editor_app", "update_ui", "web")
MODULES = ("editor_app", "editor_panes", "update_ui", "web_console", "web_console_ui")

# A fresh interpreter, so no other test's imports are counted.
BOOT = """
import json, sys, tempfile
from runtime.host_app import build_workstation
ws = build_workstation(tempfile.mkdtemp())
for _ in range(10):
    ws.frame(1 / 30)
print(json.dumps({
    "built": [a for a in %r if ws.built(a) is not None],
    "loaded": [m for m in %r if m in sys.modules or "runtime." + m in sys.modules],
    "tab": ws.menu_view, "parked": ws.web_parked}))
""" % (LAZY, MODULES)


def test_a_booted_desk_has_built_none_of_them(tmp_path):
    out = subprocess.run([sys.executable, "-c", BOOT], cwd=ROOT, capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got == {"built": [], "loaded": [], "tab": "cards", "parked": False}


def test_each_is_built_where_it_is_read(tmp_path):
    ws = build_workstation(str(tmp_path / "carts"))
    import console
    for attr in LAZY:
        assert getattr(ws, attr) is ws.built(attr) is not None
    # menu_view reads EDITOR_FIRST_TAB before the Editor is built: the tab
    # a new Editor starts on.
    assert ws.editor_app.tab == console.EDITOR_FIRST_TAB
