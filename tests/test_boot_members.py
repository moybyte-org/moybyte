"""The Workstation's members built at their first use (runtime/shell/console.py:
`editor_app`, `update_ui`, `web`, the Editor's Config and Code tabs, the task
manager): a booted desk has built none of them nor imported their modules,
and each is there the moment something reads it."""

import json
import os
import subprocess
import sys

from runtime.host_app import build_workstation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAZY = ("editor_app", "update_ui", "web", "cards_layer", "code_layer", "tasks_layer")
MODULES = ("editor_app", "editor_panes", "update_ui", "web_console", "web_console_ui",
           "cards_layer", "code_layer", "code_ui", "tasks_ui", "about_ui", "licences")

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


def test_the_task_manager_registers_as_it_is_built(tmp_path):
    ws = build_workstation(str(tmp_path / "carts"))
    assert ws.apps.find("tasks") == 0 and ws.layer_of("settings") is ws.settings_layer
    ws.open_tasks()
    assert ws.apps.find("tasks") and ws.layer_of("tasks") is ws.tasks_layer
    assert ws.wm.top_is("tasks")
    ws.close_tasks()
    assert not ws.wm.top_is("tasks")


def test_a_run_and_a_settings_visit_build_none_of_them(tmp_path):
    ws = build_workstation(str(tmp_path / "carts"))
    for _ in range(5):
        ws.frame(1 / 30)
    assert ws.home.launch_named("Star Catcher")
    for _ in range(10):
        ws.frame(1 / 30)
    ws.home.go_home()
    ws.open_settings()
    for _ in range(5):
        ws.frame(1 / 30)
    ws.home.go_home()
    ws.frame(1 / 30)
    assert [a for a in LAZY if ws.built(a) is not None] == []
