"""The verbs' roles (docs/history/input_review_2026-12.md §5.2, changes 9 and 13): an
app declares `role:rename`, `role:new`, `role:duplicate`, `role:delete`,
`role:search` and `role:menu`, and the engine binds each input's keys for
them, one rule on every front: F2, N or Ctrl+N, Ctrl+D, Del, / or Ctrl+F on
a desk keyboard; M, Shift+F10 and the Menu key the menu of what has focus,
else the page's More (`uit_role_keys`)."""

import pytest

from runtime import moy_input as mi
from test_app_field_typing import DT, _open, _value

LUA_ROLES = """
ui.app("Role App", { icon = "calc" })
S = ui.state { said = "" }
local function say(w) return function() S.said = w end end
ui.action("rename", "Rename", say("rename"), { keys = { "role:rename" } })
ui.action("new", "New", say("new"), { keys = { "role:new" } })
ui.action("dup", "Duplicate", say("duplicate"), { keys = { "role:duplicate" } })
ui.action("del", "Delete", say("delete"), { keys = { "role:delete" } })
ui.action("find", "Find", say("search"), { keys = { "role:search" } })
ui.action("more", "More", say("more"), { keys = { "role:more" } })
ui.page("p", function() ui.label("{said}") end, { title = "Roles" })
"""

PY_ROLES = """
s = ui.state(said="")
ui.app("Role App", icon="calc")


def say(w):
    def run():
        s.said = w
    run.__name__ = w
    return run


ui.action("rename", "Rename", say("rename"), keys=("role:rename",))
ui.action("new", "New", say("new"), keys=("role:new",))
ui.action("dup", "Duplicate", say("duplicate"), keys=("role:duplicate",))
ui.action("del", "Delete", say("delete"), keys=("role:delete",))
ui.action("find", "Find", say("search"), keys=("role:search",))
ui.action("more", "More", say("more"), keys=("role:more",))


def build():
    with ui.page("Roles"):
        ui.label("{said}")
"""

F2, F10 = mi.KEY_F1 + 1, mi.KEY_F1 + 9


@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_each_front_binds_the_roles_keys(tmp_path, runtime):
    ws, drv = _open(tmp_path, "Role App", LUA_ROLES if runtime == "lua" else PY_ROLES, runtime)
    for code, mods, said in ((F2, 0, "rename"), (ord("n"), mi.CTRL, "new"), (ord("x"), 0, "new"),
                             (ord("d"), mi.CTRL, "duplicate"), (0x7F, 0, "delete"),
                             (ord("f"), mi.CTRL, "search"), (ord("m"), 0, "more"),
                             (ord("/"), 0, "search"), (F10, mi.SHIFT, "more"),
                             (ord("n"), 0, "new"), (mi.KEY_MENU, 0, "more")):
        drv.key_down(code, mods)
        for _ in range(2):
            drv.frame(DT)
        drv.key_up(code, mods)
        for _ in range(2):
            drv.frame(DT)
        assert _value(ws, "said") == said, (hex(code), mods)
