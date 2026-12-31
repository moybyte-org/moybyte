"""Moy Home on this computer, against a pretend home: opens the simulator with
the cart (tests/fixtures/apps/moyhome.moy) connected to tests/fake_home.py.

  python tools/try_moyhome.py                       1280x800, landscape
  python tools/try_moyhome.py --size 800x1280       upright
  python tools/try_moyhome.py --theme window:dark   a built-in theme, or one of
                                                    tests/fixtures/themes
  python tools/try_moyhome.py --setup               from its first setup, whose
                                                    address and token it prints

Nothing leaves this computer, and each start begins anew."""

import argparse
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "tests")]

import simulate_desktop as sim  # noqa: E402
from fake_home import Home, cover  # noqa: E402
from runtime import app_perms, chrome, host_app, moy_ui  # noqa: E402

CART = os.path.join(ROOT, "tests", "fixtures", "apps", "moyhome.moy")
KINDS = {"sensor": "temp", "weather": "sky", "media_player": "player", "light": "lamp",
         "binary_sensor": "warns"}


def things(home, guards=True):
    """What the app keeps after its setup: the things it found, and its lock, garage door and alarm
    picked, as only a person picks them."""
    out = []
    for e in home.states.values():
        kind, a = KINDS.get(e["entity_id"].split(".")[0]), e["attributes"]
        if kind == "temp":
            kind = {"temperature": "temp", "humidity": "damp"}.get(a.get("device_class"))
        if kind == "warns" and a.get("device_class") not in ("moisture", "smoke"):
            kind = None
        if e["entity_id"] in ("lock.front_door", "cover.garage", "alarm_control_panel.house"):
            out.append({"id": e["entity_id"], "name": a["friendly_name"], "kind": "guard", "off": not guards})
        if kind:
            out.append({"id": e["entity_id"], "name": a["friendly_name"], "kind": kind,
                        "off": "entity_id" in a})
    return sorted(out, key=lambda t: t["id"])


def source():
    """The part of its service that asks a home, to run by itself."""
    with open(os.path.join(CART, "service.lua")) as f:
        return f.read().split("-- THE SERVICE.")[0]


def console(size, theme="moy:light", setup=False, font_scale=2, save_dir=None, desk=False, inches=10.1, guards=True):
    """(the workstation with the app open, the pretend home)."""
    import moy_http
    home = Home()
    home.token = "pretend"
    home.picture = cover("jpeg")
    e = home.states["media_player.living_room"]
    e["state"] = "playing"
    e["attributes"].update(media_title="Paper Boats", media_artist="The Pretend Band")
    save = os.path.join(save_dir or tempfile.mkdtemp(prefix="moyhome_"), "carts")   # its settings beside it
    w, h = sim.parse_size(size)
    ws = host_app.build_workstation(save, sys_size=(w, h), font_scale=font_scale, windowed=True,
                                    kernel_input=save_dir is None, panel_diagonal_in=inches)
    name, _, variant = theme.partition(":")
    if name not in chrome.THEME_NAMES:
        with open(os.path.join(ROOT, "tests", "fixtures", "themes", name + ".moy", "theme.json"), "rb") as f:
            rc, notes = moy_ui.theme_install(f.read())
        if rc:
            raise SystemExit("the theme %s is refused: %d" % (name, rc))
        chrome.forget_themes()
    ws.look.set_theme(name, persist=False, variant=variant or "light")
    from runtime.scheduler import SCHED
    svc = SCHED.find("moyhome")         # another start of this process may have left its service
    if svc is not None:
        SCHED.stop(svc.pid)
        SCHED.poll()
    dst = sim._stage_named_cart(CART, save)
    ws.carts.rescan()
    app = app_perms.app_id(next(c for c in ws.carts.all if c["path"] == dst))
    ws.consent.record(app, ["http", "prefs", "signin", "launch", "installed", "front", "alarms", "notifications",
                            "autostart", "house", "screen", "media", "media:url"])
    moy_http.vault_reset()              # what another start of this process kept
    if not setup:
        assert moy_http.vault_set(app, "home", home.url, "Authorization: Bearer " + home.token) >= 0
        rows = ws.app_prefs.rows(app)
        rows.set("address", home.url)
        rows.set("things", things(home, guards))
        rows.set("talker", "conversation.kitchen_helper")
    if not desk:                        # the desk as a board has it, the app in a window
        ws.wm.enter_console()
    ws.use_inputs([("local", "touch")])
    ws.system.set("front_bar_told", True)       # how the hidden bar comes back, said once
    ws.home.launch_named("Moy Home")
    return ws, home


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--size", default="1280x800")
    ap.add_argument("--theme", default="moy:light", metavar="NAME[:light|dark]")
    ap.add_argument("--setup", action="store_true")
    ap.add_argument("--font-scale", type=int, default=2, choices=(1, 2, 3))
    a = ap.parse_args()
    ws, home = console(a.size, a.theme, a.setup, a.font_scale)
    if a.setup:
        print("address  %s\ntoken    %s" % (home.url, home.token), flush=True)
    sim.run_live(host_app.ConsoleDriver(ws), 1 / 30, 1)
    home.close()


if __name__ == "__main__":
    main()
