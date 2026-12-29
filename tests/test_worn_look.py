"""An app's own look (runtime/shell/worn_look.py): worn while the app shows and
never kept; the person's theme is theirs again when it is left."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir, "tools"))
from ws_helpers import no_unlock_banner, open_cart, quiesce  # noqa: E402

LOOK = {"format": 2, "name": "figlook", "colors": {
    "dark": {"surface": "#203040"}, "light": {"surface": "#f0e0d0"}}, "look": {"fam": "inter"}}
APP = '''ui.app("Fig", { icon = "calc" })
ui.page("p", function() ui.label("Hello") end)
'''


@pytest.fixture
def desk(tmp_path):
    return _console(tmp_path, (640, 480))


def _console(tmp_path, size, **kw):
    from runtime import app_perms, host_app
    root = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(root))
    d = root / "fig.moy"
    os.makedirs(d / "looks")
    (d / "main.lua").write_text(APP)
    (d / "looks" / "a.json").write_text(json.dumps(LOOK))
    (d / "looks" / "bad.json").write_text('{"format": 2')
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Fig", "runtime": "lua", "main": "main.lua", "sources": ["main.lua"],
        "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": ["appearance"]}}))
    (tmp_path / "carts" / "secret.json").write_text(json.dumps(LOOK))
    ws = no_unlock_banner(host_app.build_workstation(str(root), sys_size=size, **dict({"font_scale": 2}, **kw)))
    ws.look.set_theme("blocks", variant="light")
    drv = host_app.ConsoleDriver(ws)
    quiesce(ws)
    app = app_perms.app_id(next(c for c in ws.carts.all if c["title"] == "Fig"))
    ws.consent.record(app, ["appearance"])
    open_cart(ws, "Fig")
    for _ in range(5):
        drv.frame(1 / 30)

    def lua(src):
        err = ws.run.player.lua.exec(src, "ask")
        assert err is None, err
        for _ in range(3):
            drv.frame(1 / 30)
        return ws.look.theme_name, ws.look.theme_variant
    ws.lua, ws.frames = lua, lambda: [drv.frame(1 / 30) for _ in range(3)]
    return ws


def test_a_look_is_worn_while_the_app_shows_and_never_kept(desk):
    ws = desk
    assert ws.lua("set_theme('looks/a.json', 'light')") == ("figlook", "light")
    assert ws.lua("set_theme('looks/a.json', 'dark')") == ("figlook", "dark")
    assert (ws.system.get("theme"), ws.system.get("theme_variant")) == ("blocks", "light")
    ws.spine.exit_to_caller()
    ws.frames()
    assert (ws.look.theme_name, ws.look.theme_variant) == ("blocks", "light")


def test_an_app_takes_its_look_off(desk):
    ws = desk
    ws.lua("set_theme('looks/a.json', 'light')")
    assert ws.lua("set_theme('')") == ("blocks", "light")


@pytest.mark.parametrize("name", ["looks/bad.json", "looks/none.json", "../secret.json", "/looks/a.json",
                                  "looks//a.json", "looks/../looks/a.json"])
def test_what_is_no_look_of_its_own_changes_nothing(desk, name):
    ws = desk
    assert ws.lua("set_theme('%s', 'light')" % name) == ("blocks", "light")
    ws.lua("set_theme('looks/a.json', 'light')")
    assert ws.lua("set_theme('%s', 'light')" % name) == ("figlook", "light")


def test_a_theme_chosen_meanwhile_is_the_persons_when_it_is_taken_off(desk):
    ws = desk
    ws.lua("set_theme('looks/a.json', 'light')")
    ws.look.set_theme("moy", variant="dark")
    ws.look.set_theme_variant("light")
    ws.frames()
    assert ws.look.theme_name == "figlook" and ws.system.get("theme") == "moy"
    assert ws.lua("set_theme('')") == ("moy", "light")


def test_it_goes_on_over_what_the_app_opened_until_the_home(desk):
    ws = desk
    ws.lua("set_theme('looks/a.json', 'light')")
    ws.open_settings()
    ws.frames()
    assert ws.look.theme_name == "figlook"
    assert ws.settings_layer._theme_title() == "Blocks Day"     # the row names the person's own
    ws.home.go_home()
    ws.frames()
    assert ws.look.theme_name == "blocks"
    ws.open_settings()                          # nothing the app opened: the person's
    ws.frames()
    assert ws.look.theme_name == "blocks"


def test_the_appearance_page_stands_in_the_theme_it_sets(desk):
    ws = desk
    ws.lua("set_theme('looks/a.json', 'light')")
    ws.open_settings()
    ws.frames()
    ws.spine.open_app(ws.app("appearance"))
    ws.frames()
    assert ws.look.theme_name == "blocks"
    ws.look.set_theme("contrast", variant="dark")
    ws.frames()
    assert (ws.look.theme_name, ws.look.theme_variant) == ("contrast", "dark")


def test_a_picture_made_the_wallpaper_from_there_changes_the_persons_theme(desk):
    """Paint's Wallpaper, opened from the app: custom is made of the theme the person has, and the
    look goes on over it."""
    ws = desk
    ws.lua("set_theme('looks/a.json', 'light')")
    ws.open_settings()
    ws.frames()
    assert ws.look.change("accent", 8) == 0
    ws.frames()
    assert ws.look.theme_name == "figlook" and ws.look.chosen() == ("custom", "light")
    ws.home.go_home()
    ws.frames()
    assert (ws.look.theme_name, ws.look.theme_variant) == ("custom", "light")
    assert ws.look.custom_look()["from"] == "blocks"
    assert (ws.system.get("theme"), ws.system.get("theme_variant")) == ("custom", "light")


def test_a_look_named_as_a_built_in_theme_is_the_consoles_own(desk):
    from runtime import moy_ui
    ws = desk
    d = os.path.join(ws.run.project.cart["path"], "looks", "w.json")
    with open(d, "w") as f:
        json.dump(dict(LOOK, name="window"), f)
    assert ws.lua("set_theme('looks/w.json', 'dark')") == ("window", "dark")
    assert moy_ui.theme_installed() != "window"
    assert ws.look.live.tokens["surface_light"] is False
    ws.home.go_home()
    ws.frames()
    assert (ws.look.theme_name, ws.look.theme_variant) == ("blocks", "light")


@pytest.mark.parametrize("name", ("window", "printed"))
def test_moy_homes_looks_are_the_built_in_themes(name):
    """Two copies while consoles without them are about: the page's own holds its margins and its
    scene beside the theme, and may differ in nothing else."""
    root = os.path.join(os.path.dirname(__file__), os.pardir)
    with open(os.path.join(root, "native", "moy_ui", "themes", name + ".json")) as f:
        ours = json.load(f)
    with open(os.path.join(root, "tests", "fixtures", "apps", "moyhome.moy", "looks", name + ".json")) as f:
        homes = json.load(f)
    assert ours.pop("modes") == ["light", "dark"]
    assert ours == {k: v for k, v in homes.items() if k not in ("home", "scene")}


def test_a_theme_of_the_same_name_in_the_store_is_itself_again(desk):
    """One package has the loader's slot: the person's own goes back into it from its folder."""
    import shutil
    ws, here = desk, os.path.dirname(os.path.abspath(__file__))
    d = os.path.join(os.path.dirname(ws.run.project.cart["path"]), "figlook.moy")
    shutil.copytree(os.path.join(here, "fixtures", "themes", "dusk.moy"), d)
    with open(os.path.join(d, "theme.json"), "w") as f:
        json.dump(dict(LOOK, look={"card_r": 3}), f)
    ws.carts.rescan()
    ws.look.set_theme("figlook", variant="light")
    assert ws.look.theme_name == "figlook"
    own = ws.look.live.look
    ws.lua("set_theme('looks/a.json', 'light')")
    assert ws.look.live.look != own
    assert ws.lua("set_theme('')") == ("figlook", "light")
    assert ws.look.live.look == own


def test_a_minimised_app_leaves_the_desk_its_own_look(tmp_path):
    ws = _console(tmp_path, (1280, 800), windowed=True, font_scale=1)
    ws.lua("set_theme('looks/a.json', 'light')")
    assert ws.look.theme_name == "figlook"
    for hidden, theme in ((True, "blocks"), (False, "figlook")):
        ws.wm.minimize(ws.wm.windows["desktop"], hidden)
        ws.mark_dirty()
        ws.frames()
        assert ws.look.theme_name == theme
        assert ws.wm.windows["desktop"].minimized is hidden     # through the relayout of other letters


def test_on_a_desk_the_window_in_front_says_whose_look_stands(tmp_path):
    ws = _console(tmp_path, (1280, 800), windowed=True, font_scale=1)
    ws.lua("set_theme('looks/a.json', 'light')")
    ws.spine.open_app(ws.app("files"))
    ws.frames()
    assert ws.look.theme_name == "blocks"
    for front, theme in (("desktop", "figlook"), ("files", "blocks"), ("desktop", "figlook"), (None, "figlook")):
        ws.wm.move_focus(front)
        ws.frames()
        assert ws.look.theme_name == theme, front
        assert ws.wm.focus_key == front and ws.wm.z_order[-1] == ("files" if front == "files" else "desktop")


def test_a_look_that_finds_no_memory_leaves_the_persons_theme_and_says_so(desk, monkeypatch):
    """moy_theme_install's NOMEM (7), with no look worn and with one."""
    from runtime import ui_draw
    ws, said = desk, []
    monkeypatch.setattr(ws.notices, "notice", lambda *a: said.append(a))
    install, full = ui_draw.theme_install, []
    monkeypatch.setattr(ui_draw, "theme_install", lambda src: (7, 0) if full else install(src))
    full.append(1)
    assert ws.lua("set_theme('looks/a.json', 'light')") == ("blocks", "light")
    assert len(said) == 1 and ws.look.theme_note == ("figlook", 7)
    full.clear()
    assert ws.lua("set_theme('looks/a.json', 'light')") == ("figlook", "light")
    with open(ws.carts.all[0]["path"] + "/../fig.moy/looks/b.json", "w") as f:
        f.write(json.dumps(dict(LOOK, name="otherlook")))
    full.append(1)
    assert ws.lua("set_theme('looks/b.json', 'light')") == ("blocks", "light")
    assert ws.look.theme_note == ("otherlook", 7) and len(said) == 2
