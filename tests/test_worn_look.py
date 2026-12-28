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
    ws = no_unlock_banner(host_app.build_workstation(str(root), sys_size=(640, 480), font_scale=2))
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


def test_a_look_for_the_whole_console_stays_until_its_own_home(desk, monkeypatch):
    from runtime import worn_look
    monkeypatch.setattr(worn_look, "EVERYWHERE", True)
    ws = desk
    ws.lua("set_theme('looks/a.json', 'light')")
    ws.spine.open_app("calc") if ws.app("calc") else ws.open_settings()
    ws.frames()
    assert ws.look.theme_name == "figlook"
    ws.home.go_home()
    ws.frames()
    assert ws.look.theme_name == "blocks"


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
