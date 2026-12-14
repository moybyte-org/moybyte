"""The Workstation's members built at their first use (runtime/shell/console.py:
`editor_app`, `update_ui`, `web`, the Editor's Config and Code tabs, the task
manager, Settings, the undo router): a booted desk has built none of them nor
imported their modules, and each is there the moment something reads it.

The boot's module set is pinned by directory (#112 box 3, an app's modules
load when it opens): of the Editor stack (runtime/editors) only the open
cart's workspace (`project`, `project_store`: the Player runs every cart
through it), and of the system app screens (runtime/system/*_ui.py) none,
with the named modules the screens and the Editor reach besides. The three
of them the desk keeps say why in their docstrings (`RESIDENT`)."""

import json
import os
import subprocess
import sys

from runtime.host_app import build_workstation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAZY = ("editor_app", "update_ui", "web", "cards_layer", "code_layer", "tasks_layer",
        "settings_layer", "history")
MODULES = ("web_console", "about_ui", "licences", "settings_layer", "settings_rows",
           "achievements_ui", "history_router", "paint_doc", "lua_code", "text_modes")
# The modules of the Editor's and the apps' stack a booted desk keeps, each
# with its reason in its docstring ("Resident at the idle desk").
RESIDENT = ("editors_sheet", "uitree_editor", "lua_ext")
# The runtime/editors modules a booted desk holds.
EDITORS_AT_BOOT = ["project", "project_store"]

# A fresh interpreter, so no other test's imports are counted.
BOOT = """
import json, os, sys, tempfile
from runtime.host_app import build_workstation
ws = build_workstation(tempfile.mkdtemp())
for _ in range(10):
    ws.frame(1 / 30)
dirs = {}
for m in list(sys.modules.values()):
    f = getattr(m, "__file__", None) or ""
    d = os.path.basename(os.path.dirname(f))
    if d in ("editors", "system") and os.path.dirname(os.path.dirname(f)).endswith("runtime"):
        dirs.setdefault(d, set()).add(os.path.basename(f)[:-3])
print(json.dumps({
    "built": [a for a in %r if ws.built(a) is not None],
    "loaded": [m for m in %r if m in sys.modules or "runtime." + m in sys.modules],
    "resident": [m for m in %r if m in sys.modules or "runtime." + m in sys.modules],
    "editors": sorted(dirs.get("editors", ())),
    "screens": sorted(m for m in dirs.get("system", ()) if m.endswith("_ui")),
    "tab": ws.menu_view, "parked": ws.web_parked}))
""" % (LAZY, MODULES, RESIDENT)


def test_a_booted_desk_has_built_none_of_them(tmp_path):
    out = subprocess.run([sys.executable, "-c", BOOT], cwd=ROOT, capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got == {"built": [], "loaded": [], "resident": list(RESIDENT),
                   "editors": EDITORS_AT_BOOT, "screens": [], "tab": "cards", "parked": False}


def test_each_resident_module_says_why():
    import importlib
    for m in RESIDENT:
        doc = importlib.import_module("runtime." + m).__doc__
        assert "Resident at the idle desk" in " ".join(doc.split()), m


def test_lua_ext_keeps_no_joined_prelude():
    """The handles prelude is run piece by piece at a run's start: lua_ext
    keeps only its pieces as written, which a board freezes into flash, no
    text of them joined, and a run makes none of them."""
    from runtime import lua_ext
    chunks = lua_ext.prelude_handles()
    joined = "".join(chunks)
    assert all(c.lstrip().startswith("do") and c.rstrip().endswith("end") for c in chunks)
    assert all(v != joined for v in vars(lua_ext).values())
    assert all(any(c is v for v in vars(lua_ext).values()) for c in chunks)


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
    assert ws.apps.find("tasks") == 0 and ws.apps.find("settings") == 0
    assert ws.layer_of("settings") is ws.settings_layer and ws.apps.find("settings")
    ws.open_tasks()
    assert ws.apps.find("tasks") and ws.layer_of("tasks") is ws.tasks_layer
    assert ws.wm.top_is("tasks")
    ws.close_tasks()
    assert not ws.wm.top_is("tasks")


def test_a_run_and_a_settings_visit_build_only_settings(tmp_path):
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
    assert [a for a in LAZY if ws.built(a) is not None] == ["settings_layer"]
