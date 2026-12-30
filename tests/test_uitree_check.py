"""The checker (tools/uitree_check.py): every ported surface checks clean,
and one run reports every planted mistake with its code and file:line."""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests" / "uitree_fixtures"))

import uitree_check  # noqa: E402
from board_config import runtime_file  # noqa: E402

# Every module written against uitree. A port adds its module here.
PORTED = (
    "uitree_counter",
    "junior_list",
    "junior_small",
    "uitree_roles",
    "uitree_kinds",
    "uitree_foot",
    "perms_ui",
    "settings_ui",
    "saver_ui",
    "uitree_focus",
    "update_ui",
    "pair_home",
    "settings_rows",
    "backups_ui",
    "log_ui",
    "web_console_ui",
    "secret_page",
    "signin_ui",
    "about_ui",
    "confirm_ui",
    "pause_ui",
    "play_sheet_ui",
    "sysmenu_ui",
    "uitree_menu_button",
    "uitree_popover_at",
    "uitree_repeats",
    "uitree_row_kinds",
    "uitree_scroll_wrap",
    "uitree_split_cells",
    "tasks_ui",
    "achievements_ui",
    "wifi_ui",
    "setup_ui",
    "password_ui",
    "services_ui",
    "uitree_editor_app",
    "code_ui",
    "editor_settings",
    "editor_music",
    "editor_sound",
    "editor_blocks",
    "editor_sprite",
    "editor_map",
    "editor_scene",
    "editor_part",
    "editor_head",
    "uitree_placed_table",
    "uitree_placed_empty",
    "uitree_placed_parts",
    "uitree_placed_rows",
    "uitree_placed_label",
    "uitree_placed_between",
    "uitree_placed_swatches",
    "uitree_stepper",
    "uitree_pictures",
    "editor_ui",
    "uitree_bar_row",
    "uitree_bar_text_mark",
    "uitree_across",
    "uitree_across_bar",
    "uitree_bar_look",
    "bar_ui",
    "bar_shape_ui",
    "wm_strip_ui",
    "cc_ui",
    "month_ui",
    "uitree_two_pages",
    "uitree_placed",
    "uitree_text_editor",
    "uitree_grid",
    "uitree_model_row",
    "uitree_cards_pics",
    "uitree_card_gap",
    "uitree_group_gap",
    "uitree_carousel",
    "uitree_cards_drawn",
    "uitree_foot_grey",
    "uitree_foot_room",
    "uitree_band_status",
    "uitree_canvas_reads",
    "uitree_derive_sys",
    "handbook_app",
    "getcarts_app",
    "music_app",
    "music_card",
    "files_app",
    "myart_app",
    "drawing_pages",
    "paint_app",
    "storybook_app",
    "appearance_app",
    "terminal_app",
    "text_console",
    "uitree_wrap_row",
    "uitree_placed_wrap",
    "uitree_sizes",
    "home_ui",
    "home_bar_ui",
    "home_strip_ui",
    "popover_strip_ui",
    "banner_ui",
    "overlay_ui",
    "desk_ui",
)


@pytest.mark.parametrize("module", PORTED)
def test_every_ported_surface_checks_clean(module):
    r = uitree_check.check(module)
    assert not r.errors, r.text()
    assert r.pages and r.nodes


@pytest.mark.parametrize("cart", ["tests/uitree_conformance/counter/counter_py.moy",
                                  "tests/fixtures/apps/shopping.moy", "system_carts/moybyte.notes.moy",
                                  "system_carts/moybyte.calc.moy"])
def test_a_python_cart_checks_by_its_folder(cart):
    r = uitree_check.check(str(ROOT / cart))
    assert not r.errors, r.text()
    assert r.pages and r.nodes


def test_a_cart_s_mistake_is_reported_at_its_line(tmp_path):
    cart = tmp_path / "bad.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text('{"runtime": "python", "main": "main.py"}')
    (cart / "main.py").write_text('s = ui.state(n=0)\nui.app("Bad")\n\n\ndef build():\n'
                                  '    with ui.page("Bad"):\n        ui.link("nope")\n')
    r = uitree_check.check(str(cart))
    assert [(e.code, e.where[1]) for e in r.errors] == [("A01", 7)], r.text()


def test_one_run_reports_every_planted_mistake_at_its_line():
    path = ROOT / "tests" / "uitree_fixtures" / "uitree_mistakes.py"
    want = {}
    for n, line in enumerate(path.read_text().splitlines(), 1):
        m = re.search(r"# ([A-Z]\d\d)$", line)
        if m:
            want[(m.group(1), n)] = line.strip()
    r = uitree_check.check(str(path))
    got = {(e.code, e.where[1]) for e in r.errors if e.where[0] == path.name}
    assert set(want) <= got, "missed:\n%s\n\nreported:\n%s" % (
        "\n".join("%s:%d %s" % (c, n, want[(c, n)]) for c, n in sorted(set(want) - got)), r.text())
    for e in r.errors:
        assert e.fix, "an error without its fix:\n" + e.text()


def test_every_ported_module_is_listed():
    """A module that imports uitree is listed in PORTED, so the checker runs over it."""
    mods = set()
    for p in list((ROOT / "runtime").rglob("*.py")) + list((ROOT / "tests" / "uitree_fixtures").glob("*.py")):
        if p.parent.name == "uitree" or p.name == "uitree_mistakes.py":
            continue
        if re.search(r"^import uitree as ui$", p.read_text(encoding="utf-8"), re.M):
            mods.add(p.stem)
    assert mods == set(PORTED), sorted(mods ^ set(PORTED))


def test_every_error_the_layer_raises_carries_its_fix():
    """R3: an error says how to fix it. Each `UIError(...)` in the layer and
    the checker names `fix=`, and never a bare None."""
    import ast
    bad = []
    for p in sorted(runtime_file("uitree.py").parent.glob("*.py")) + [ROOT / "tools" / "uitree_check.py"]:
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "UIError":
                fix = [k.value for k in n.keywords if k.arg == "fix"]
                code = n.args[0].value if n.args and isinstance(n.args[0], ast.Constant) else "?"
                if not fix or isinstance(fix[0], ast.Constant) and fix[0].value is None or (
                        isinstance(fix[0], ast.IfExp) and isinstance(fix[0].orelse, ast.Constant)
                        and fix[0].orelse.value is None):
                    bad.append("%s:%d %s" % (p.name, n.lineno, code))
    assert not bad, bad
