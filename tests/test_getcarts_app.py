"""Get Carts' `uitree` page: the shelf's cards and what they say, the cart's
page, Remove's question, the pages that say why there is no shelf and the
Wi-Fi page they open, the desk's pane, and a settled page painting nothing.
The fetching and installing under them are tests/test_cart_store.py's."""

import json
from pathlib import Path

import pytest

from cart_store_fixtures import MemNet, Repo
from runtime import getcarts_app as gc
from runtime import host_app, ticks
from ws_helpers import quiesce

_DT = 1 / 30


class _In:
    def __init__(self, *names):
        self.names = set(names)
        self.last_key = 0

    def steps(self, n):
        return int(bool(self.pressed(n)))

    def pressed(self, name):
        return name in self.names


def _shelf():
    repo = Repo("https://mit.example/carts", "Test carts")
    repo.add("jet", name="Jet Pot")
    repo.add("rock", name="Rock Run", runtime="lua", modules=())
    repo.add("zap", name="Zap", runtime="lua", modules=())
    return repo, MemNet(repo.routes())


def _ws(tmp_path, net, urls, **kw):
    import json
    from runtime import cart_index as ci
    ws = host_app.build_workstation(str(tmp_path / "carts"), **kw)
    ci.save_sources(str(tmp_path / "carts"), urls)
    ws.cart_net = net
    ws.pointer.visible = False
    return ws, ws.app("getcarts")


def _frames(ws, n=3):
    for _ in range(n):
        ws.mark_dirty()
        ws.frame(_DT)


def _open(ws, app):
    ws.spine.open_app(app)
    for _ in range(40):
        _frames(ws, 1)
        if app.phase != "checking":
            break
    _frames(ws, 2)


def _focus(app):
    """The focused stop: a card's "<folder>/open", a verb's action."""
    return app.engine.focus_key


def _press(ws, app, *names):
    app.handle_input(_In(*names))
    _frames(ws, 2)


def test_the_shelf_says_where_each_cart_stands(tmp_path):
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    assert app.phase == "list"
    rows = {r["cart"]["name"]: r for r in app.rows}
    rows["Rock Run"]["state"] = "installed"
    app._inst.runtimes = lambda: ("wasm",)
    app._build_rows()
    rows = {r["cart"]["name"]: r for r in app.rows}
    rows["Rock Run"]["state"] = "installed"
    assert app._shown(rows["Jet Pot"]) == "get"
    assert app._shown(rows["Rock Run"]) == "installed"
    assert app._shown(rows["Zap"]) == "noplay"
    app.free = (1000, 4096)                       # no room for anything
    assert app._shown(rows["Jet Pot"]) == "no_room"
    left, right = app._caption()
    assert left == "3 carts" and right.endswith(" free")
    app.unreached = 1
    assert app._caption()[0].endswith("1 shelf away")


def test_an_update_there_is_no_room_for_says_so_and_what_to_do(tmp_path):
    """An update that has no room, the old copy off or not: a dead UPDATE
    says why, names another cart only where removing the others is enough,
    and says so where the console's whole storage is not."""
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    jet = {r["cart"]["name"]: r for r in app.rows}["Jet Pot"]
    jet["state"] = "update"
    assert app._state_line(jet)[0].startswith("Update ready")
    app.free = (1000, 4096)
    app._other_carts = lambda row: 1 << 20
    text, icon, tone = app._state_line(jet)
    assert text.startswith("Not enough room: needs ") and text.endswith(" Remove another cart first.")
    assert (icon, tone) == ("warn", "")
    app._other_carts = lambda row: 4096
    assert app._state_line(jet)[0].endswith(" free.")
    app.free = (1000, 4096, 0, 8192)
    assert app._state_line(jet) == ("Too big for this console's storage.", "warn", "")
    assert app.blocker(jet)
    assert app._shown(jet) == "update"


@pytest.mark.parametrize("ends", ["there", "lost", "stopped"])
@pytest.mark.parametrize("desk", [False, True])
def test_an_update_that_takes_the_old_version_off_first_says_so(tmp_path, monkeypatch, ends, desk):
    """An update with no room beside the old copy and enough without it: the
    page says what happens before Update, and one that ends with the old copy
    off says that, offers the cart to get, and keeps its saves for it."""
    from test_cart_store import PartNet
    from runtime import cart_index as ci
    repo, net = _shelf()
    repo.add("jet", name="Jet Pot", version=2, modules=(), extra={"big.bin": b"2" * 200000})
    root = str(tmp_path / "carts").replace("\\", "/")
    ws, app = _ws(tmp_path, PartNet(repo.routes()), [repo.url("index.json")], **(
        {"sys_size": (1024, 600), "panel_diagonal_in": 7.0, "windowed": True} if desk else {}))
    if desk:
        ws.home.open_desk()
    old = Repo("https://mit.example/carts", "Test carts")
    old.add("jet", name="Jet Pot", modules=(), extra={"big.bin": b"1" * 200000})
    cart = ci.parse_index(old.index(), old.url("index.json"))[0]
    job = ci.Install(cart, ci.plan(cart), MemNet(old.routes()), root, lambda fn: fn())
    while job.step():
        pass
    (tmp_path / "carts" / "jet.moy" / "pmem.bin").write_bytes(b"saves")
    ws.carts.rescan()
    _open(ws, app)
    monkeypatch.setattr("os.statvfs", lambda path: (4096, 4096, 1504, 37, 37, 0, 0, 0, 0, 255))
    app._build_rows()
    i = app.index("jet.moy")
    assert app.rows[i]["state"] == "update" and app.rows[i]["plan"]["over"]
    app._tap_row(i)
    _frames(ws)
    said = app._state_line(app.cur)
    assert said == (ci.OFF_FIRST, "", "value")
    assert app.state().state == said[0] and app.state().get_ok
    app._press("UPDATE")
    for _ in range(400):
        _frames(ws, 1)
        if app.job is not None and app.job.took:
            if ends == "lost":
                app._inst.net().up = False
                app._inst.net().routes.clear()
            elif ends == "stopped" and not app.job.taking:
                app.back()
        if app.phase in ("done", "failed") or ends == "stopped" and app.phase == "cart":
            break
    here = tmp_path / "carts" / "jet.moy"
    if ends == "there":
        assert app.phase == "done" and (here / "pmem.bin").read_bytes() == b"saves"
        assert app.cur["had"] == 2
        return
    assert not here.exists() and app.cur["state"] == "get"
    if ends == "lost":
        assert app.phase == "failed" and app._empty_words()[2][1] == ci.OLD_OFF
    else:
        assert app.toast[0] == "Stopped. " + ci.OLD_OFF
    assert app._inst.find("jet.moy") is None
    assert (tmp_path / "install" / "jet.moy.kept" / "pmem.bin").read_bytes() == b"saves"


@pytest.mark.parametrize("desk", [False, True])
@pytest.mark.parametrize("answer", ["OK", "KEEP BOTH", "no room", "no copy"])
def test_an_update_to_a_cart_somebody_changed_offers_to_keep_both(tmp_path, monkeypatch, desk, answer):
    """The person's copy stays; Keep both makes it a cart of its own and gets
    the new version where it was, its saves with it. With no room for that
    copy, or a copy that did not work, nothing changes."""
    import json
    from runtime import cart_index as ci
    files = lambda v: {"main.lua": b"-- version %d\n" % v, "manifest.json": json.dumps(
        {"format": "moy-1", "title": "Rock Run", "runtime": "lua", "main": "main.lua", "type": "game"}).encode()}
    new, old = (Repo("https://mit.example/carts", "Test carts") for _ in range(2))
    new.add("rock", name="Rock Run", version=2, runtime="lua", files=files(2))
    old.add("rock", name="Rock Run", version=1, runtime="lua", files=files(1))
    root = str(tmp_path / "carts").replace("\\", "/")
    ws, app = _ws(tmp_path, MemNet(new.routes()), [new.url("index.json")], **(
        {"sys_size": (1024, 600), "panel_diagonal_in": 7.0, "windowed": True} if desk else {}))
    if "lua" not in ws.runtimes:
        pytest.skip("no host Lua tier")
    if desk:
        ws.home.open_desk()
    cart = ci.parse_index(old.index(), old.url("index.json"))[0]
    job = ci.Install(cart, ci.plan(cart), MemNet(old.routes()), root, lambda fn: fn())
    while job.step():
        pass
    here = tmp_path / "carts" / "rock.moy"
    (here / "main.lua").write_text("-- mine\n")
    (here / "pmem.bin").write_bytes(b"saves")
    ws.carts.rescan()
    _open(ws, app)
    app._tap_row(app.index("rock.moy"))
    _frames(ws)

    def until(*phases):
        for _ in range(400):
            _frames(ws, 1)
            if app.phase in phases:
                return
        raise AssertionError(app.phase)
    app._press("UPDATE")
    until("done", "failed")
    assert app.phase == "failed" and app._current_verbs() == ("OK", "KEEP BOTH")
    assert _focus(app) == gc.vid("OK") and app._empty_words()[1] == "You changed this cart"
    assert (here / "main.lua").read_text() == "-- mine\n"
    if answer.startswith("no "):
        from runtime import moy_catalogue

        def refused(*_a, **_k):
            raise OSError(28 if answer == "no room" else 5)
        monkeypatch.setattr(moy_catalogue, "duplicate", refused)
    app._press("KEEP BOTH" if answer.startswith("no ") else answer)
    if answer.startswith("no "):
        until("failed")
        words = [ci.FULL, "Nothing changed."] if answer == "no room" else [ci.NOT_UPDATED]
        assert app._empty_words()[2][:-1] == words and app._current_verbs() == ("OK",)
        assert (here / "main.lua").read_text() == "-- mine\n"
        return
    until("done" if answer == "KEEP BOTH" else "cart")
    mine = [c for c in ws.carts.all if c["title"].startswith("Rock Run") and not c["path"].endswith("rock.moy")]
    if answer == "OK":
        assert mine == [] and (here / "main.lua").read_text() == "-- mine\n"
        return
    assert [(Path(c["path"]) / "main.lua").read_text() for c in mine] == ["-- mine\n"]
    assert (here / "main.lua").read_bytes() == b"-- version 2\n"
    assert (here / "pmem.bin").read_bytes() == b"saves"
    assert ci.load_record(root)["rock.moy"]["version"] == 2


@pytest.mark.parametrize("over", [False, True])
def test_keep_both_makes_one_copy_however_often_the_download_fails(tmp_path, monkeypatch, over):
    """A try that ends before the old copy goes changes nothing, as its page
    says; `over`, the store has no room for both and the old one goes first."""
    from runtime import cart_index as ci
    from test_cart_store import PartNet
    files = lambda v: {"main.lua": b"-- version %d\n" % v, "manifest.json": json.dumps(
        {"format": "moy-1", "title": "Rock Run", "runtime": "lua", "main": "main.lua", "type": "game"}).encode()}
    new, old = (Repo("https://mit.example/carts", "Test carts") for _ in range(2))
    new.add("rock", name="Rock Run", version=2, runtime="lua", files=files(2))
    old.add("rock", name="Rock Run", version=1, runtime="lua", files=files(1))
    root = str(tmp_path / "carts").replace("\\", "/")
    net = PartNet(new.routes())
    ws, app = _ws(tmp_path, net, [new.url("index.json")])
    cart = ci.parse_index(old.index(), old.url("index.json"))[0]
    job = ci.Install(cart, ci.plan(cart), MemNet(old.routes()), root, lambda fn: fn())
    while job.step():
        pass
    here = tmp_path / "carts" / "rock.moy"
    (here / "main.lua").write_text("-- mine\n")
    ws.carts.rescan()
    _open(ws, app)
    app._tap_row(app.index("rock.moy"))
    _frames(ws)

    def until(*phases):
        for _ in range(400):
            _frames(ws, 1)
            if app.phase in phases:
                return
        raise AssertionError(app.phase)

    def both():
        app.cur["plan"]["over"] = over
        app._press("KEEP BOTH")
        assert app.phase != "failed"

    def copies():
        return [(Path(c["path"]) / "main.lua").read_text() for c in ws.carts.all
                if c["title"].startswith("Rock Run") and not c["path"].endswith("rock.moy")]
    whole = dict(net.routes)
    for _ in range(2):
        app._press("UPDATE")
        until("failed")
        assert app._keeps()
        for url in list(net.routes):
            if url.endswith(".zip"):
                del net.routes[url]
        both()
        until("failed")
        assert not app._keeps() and "Nothing changed." in app._empty_words()[2]
        assert copies() == [] and (here / "main.lua").read_text() == "-- mine\n"
        net.routes.update(whole)
        app._press("OK")
        _frames(ws)
    app._press("UPDATE")
    until("failed")
    both()
    until("done")
    assert app.job.took == over
    assert copies() == ["-- mine\n"] and (here / "main.lua").read_bytes() == b"-- version 2\n"


@pytest.mark.parametrize("tab", ["code", "paint"])
def test_keep_both_keeps_what_was_done_just_before(tmp_path, tab):
    """The Editor open on the game beside Get Carts, a line or a stroke in it
    that no pause has saved yet, and Keep both pressed at once: the copy is what
    the person sees, and nothing is asked."""
    from runtime import cart_index as ci
    files = lambda v: {"main.lua": b"-- version %d\n" % v, "manifest.json": json.dumps(
        {"format": "moy-1", "title": "Rock Run", "runtime": "lua", "main": "main.lua", "type": "game"}).encode()}
    new = Repo("https://mit.example/carts", "Test carts")
    new.add("rock", name="Rock Run", version=2, runtime="lua", files=files(2))
    old = Repo("https://mit.example/carts", "Test carts")
    old.add("rock", name="Rock Run", version=1, runtime="lua", files=files(1))
    root = str(tmp_path / "carts").replace("\\", "/")
    ws, app = _ws(tmp_path, MemNet(new.routes()), [new.url("index.json")],
                  sys_size=(1024, 600), panel_diagonal_in=7.0, windowed=True)
    ws.home.open_desk()
    cart = ci.parse_index(old.index(), old.url("index.json"))[0]
    job = ci.Install(cart, ci.plan(cart), MemNet(old.routes()), root, lambda fn: fn())
    while job.step():
        pass
    here = tmp_path / "carts" / "rock.moy"
    (here / "main.lua").write_text("-- mine\n")
    ws.carts.rescan()
    ws.open_in_editor(next(c for c in ws.carts.all if c["path"].endswith("rock.moy")))
    _frames(ws)

    def until(*phases):
        for _ in range(400):
            _frames(ws, 1)
            if app.phase in phases:
                return
        raise AssertionError(app.phase)
    _open(ws, app)
    app._tap_row(app.index("rock.moy"))
    _frames(ws)
    app._press("UPDATE")
    until("failed")
    ws.wm.move_focus("menu")
    ws.editor_desk.switch({"code": "code", "paint": "art"}[tab])
    _frames(ws)
    if tab == "code":
        ws.editor.insert("-- new ")
    else:
        ws.paint.n, ws.paint.color = 3, 9
        ws.paint.begin_stroke()
        ws.paint.paint(2, 2)
        ws.paint.end_stroke()
    ws.history.edit_ms = ticks._ticks_ms()
    _frames(ws, 1)
    assert (here / "main.lua").read_text() == "-- mine\n" and not (here / "sprites.moygfx").exists()
    ws.wm.move_focus("getcarts")
    ws.history.pointer_down = True          # the finger on its button
    _frames(ws, 1)
    ws.history.pointer_down = False
    app._press("KEEP BOTH")
    until("done")
    _frames(ws)
    copy, = [c for c in ws.carts.all if c["title"].startswith("Rock Run") and not c["path"].endswith("rock.moy")]
    assert (Path(copy["path"]) / "main.lua").read_text() == ("-- new " if tab == "code" else "") + "-- mine\n"
    assert (Path(copy["path"]) / "sprites.moygfx").exists() == (tab == "paint")
    assert not ws.confirm.open and (here / "main.lua").read_text() == "-- version 2\n"


def _glasses():
    """Every board's glass and text size, held both ways, on the desk and full
    screen."""
    from tools import ui_layout
    return [pytest.param(size, cfg["font_scale"], cfg["diagonal_in"], windowed,
                         id="%dx%d_fs%d%s" % (size + (cfg["font_scale"], "_desk" * windowed)))
            for _name, cfg in ui_layout.matrix() for size in (cfg["glass"], cfg["glass"][::-1])
            for windowed in ((False, True) if cfg["windowed"] else (False,))]


@pytest.mark.parametrize("size,scale,diagonal,windowed", _glasses())
def test_what_an_update_takes_off_first_is_read_whole_on_every_glass(tmp_path, size, scale,
                                                                     diagonal, windowed):
    """Nobody presses Update without having read that the old copy goes: no
    glass, text size or font cuts the sentence."""
    from runtime import cart_index as ci
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")], sys_size=size, font_scale=scale,
                  panel_diagonal_in=diagonal, windowed=windowed)
    if windowed:
        ws.home.open_desk()
    _open(ws, app)
    row = app.rows[0]
    row["state"], row["had"], row["plan"]["over"] = "update", 1, True
    app._tap_row(0)
    for font in (None, "tiny5", "petme128"):
        if font:
            assert ws.look.change("font", ws.look.preset("font", font)) == 0
        _frames(ws)
        app.engine._x.fits_on(True)
        app._damage.all()
        _frames(ws)
        drawn = {}
        for key, _kind, how, _x, y, _w, _h, _clip, _room, text in app.engine.fits():
            drawn.setdefault(key, {})[y] = (text, how)
        lines = [v for v in drawn.values() if any(t.startswith("Removes") for t, _how in v.values())]
        assert len(lines) == 1, (font, drawn)
        assert " ".join(lines[0][y][0] for y in sorted(lines[0])) == ci.OFF_FIRST, (font, lines)
        assert not any(how for _text, how in lines[0].values()), (font, lines)


def test_no_room_a_restart_makes_says_to_restart(tmp_path):
    """A Python cart that ran holds its code until the restart: where that is
    the room a cart lacks, the page says so and names no cart to remove, and
    a row stopped by something else keeps its own words."""
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    jet = {r["cart"]["name"]: r for r in app.rows}["Jet Pot"]
    app.free = (1000, 4096, 1 << 20)
    assert app._state_line(jet)[0].endswith(" free. Restart the console, then get it.")
    jet["state"] = "update"
    app._other_carts = lambda row: 1 << 20
    assert app._state_line(jet)[0].endswith(" free. Restart the console, then update.")
    app.free = (1000, 4096, 4096)
    assert app._state_line(jet)[0].endswith(" free. Remove another cart first.")
    jet["fit"], app.free = "Needs more memory.", (1000, 4096, 1 << 20)
    assert app._state_line(jet)[0] == "Needs more memory."


def test_a_cart_for_a_newer_api_level_is_listed_as_needing_an_update(tmp_path):
    """#271: an entry whose `moybyte.api` is above this console's level is
    on the shelf, says so and cannot be got; one that names none needs the
    lowest and lists as any other."""
    from runtime import cart_index as ci, moy_store_base, pkg
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    level = moy_store_base.API_LEVEL + 1
    [c for c in app.carts if c["name"] == "Zap"][0]["moybyte"] = {"api": level}
    app._build_rows()
    rows = {r["cart"]["name"]: r for r in app.rows}
    zap, jet = rows["Zap"], rows["Jet Pot"]
    assert app._shown(zap) == "newer" and gc.STATE_WORD["newer"] == "Update Moybyte"
    why = ci.newer_why(zap["cart"])
    assert why == "Update Moybyte first, then get this cart."
    assert app._state_line(zap) == (why, "", "")
    assert app.blocker(zap) == why
    assert app._shown(jet) == "get" and ci.newer_why(jet["cart"]) is None
    zap["state"] = "update"
    assert app._shown(zap) == "newer", "an update that needs a newer firmware waits too"
    assert pkg.blocker(app._inst, zap["cart"], zap["plan"], None, True) == why
    assert not app.no_addon
    app.no_addon = True
    assert app._caption()[0].endswith(gc.NO_ADDON)


def test_a_cart_this_console_cannot_play_is_listed_with_the_reason_and_no_get(tmp_path):
    """A `needs` above this console's touches (install.touches, the host's
    mouse reads one): on the shelf, its reason the refusal's, and no Get."""
    from runtime import cart_index as ci
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    [c for c in app.carts if c["name"] == "Zap"][0]["needs"] = {"touch": 2}

    def zap_now():
        app._build_rows()
        return {r["cart"]["name"]: r for r in app.rows}["Zap"]
    zap = app.cur = zap_now()
    assert app._shown(zap) == "touch" and app._verbs() == ()
    why = "You need 2 fingers on the screen at once."
    assert app.blocker(zap) == why and app._state_line(zap) == (why, "", "")
    app._inst.touches = lambda: 5
    zap = app.cur = zap_now()
    assert app._shown(zap) == "get" and app._verbs() == ("GET",)


def test_a_card_opens_its_page_and_back_lands_on_it(tmp_path):
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    assert _focus(app) == app._card_id(app.rows[0])
    _press(ws, app, "right")
    _press(ws, app, "a")
    assert app.phase == "cart" and app.cur is app.rows[1]
    assert _focus(app) == gc.vid("GET")
    assert ws.bar_layer._title("app") == app.rows[1]["cart"]["name"]
    assert app.back() and app.phase == "list"
    _frames(ws)
    assert _focus(app) == app._card_id(app.rows[1])
    assert ws.bar_layer._title("app") == "Get Carts"


def test_wifi_off_offers_the_wifi_page_and_looks_again_on_the_way_back(tmp_path):
    repo, net = _shelf()
    net.up = False
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    assert app.phase == "nowifi"
    assert app._current_verbs() == ("TRY AGAIN", "WIFI")
    assert _focus(app) == gc.vid("WIFI"), "Wi-Fi is the verb that goes on"
    assert ws.wifi_state() != 3               # bar_ui.WIFI_LINKED: no link
    _press(ws, app, "a")
    assert app._away and app._inst.wifi_open()
    assert ws.settings_layer.showing("wifi")
    net.up = True                                 # a network joined there
    ws.settings_layer.back()                      # B on the panel: back to Get Carts
    assert ws.wm.top_is("getcarts")
    for _ in range(40):
        _frames(ws, 1)
        if app.phase not in ("nowifi", "checking"):
            break
    assert not app._away
    assert app.phase == "list", app.phase


@pytest.mark.parametrize("phase,title", [("unreached", "Can't reach the shelf"),
                                         ("nomemory", "Can't download now"),
                                         ("nonet", "No internet here")])
def test_a_shelf_out_of_reach_offers_try_again_alone(tmp_path, phase, title):
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    app._go(phase)
    _frames(ws)
    icon, got, _lines = app._empty_words()
    assert (icon, got) == ("moy", title)
    assert app._current_verbs() == ("TRY AGAIN",)
    assert _focus(app) == gc.vid("TRY AGAIN")


def test_a_shelf_that_did_not_answer_says_its_cause_exact(tmp_path):
    """A dead end says what happened, what to do and the cause exact
    (docs/os_voice_v1.md §5): the shelf's own failure is the page's
    Details line, whole."""
    from runtime import cart_index as ci
    ws, app = _ws(tmp_path, MemNet({}), ["https://mit.example/carts/index.json"])
    _open(ws, app)
    assert app.phase == "unreached", app.phase
    icon, title, lines = app._empty_words()
    assert (icon, title) == ("moy", "Can't reach the shelf")
    assert lines[:2] == ["The cart shelf didn't answer.", "Try again in a little while."]
    assert app.away_why and lines[2] == "Details: " + app.away_why
    assert "404" in app.away_why, app.away_why
    assert app.away_why != ci.UNREACHABLE, "the cause, not the kid's sentence again"


def test_no_refusal_on_a_carts_page_is_drawn_in_the_danger_tone(tmp_path):
    """Every state line a cart page shows for a cart that cannot be got is
    the plain ink: danger marks a button that loses something, never news."""
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    rows = {r["cart"]["name"]: r for r in app.rows}
    zap = rows["Zap"]
    for st in ("taken", "revoked"):
        zap["state"] = st
        assert app._state_line(zap)[2] != "danger", st
    zap["state"] = "get"
    zap["runs"] = False
    assert app._state_line(zap) is not None and app._state_line(zap)[2] != "danger"


def test_remove_asks_in_a_dialog_whose_first_stop_is_cancel(tmp_path):
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    app._tap_row(0)
    app._press("GET")
    for _ in range(40):
        _frames(ws, 1)
        if app.phase == "done":
            break
    assert app.phase == "done"
    _frames(ws)
    assert app.toast is not None and app.toast[0] == "Jet Pot is on your shelf"
    _press(ws, app, "left")                       # Remove
    assert _focus(app) == gc.vid("REMOVE")
    _press(ws, app, "a")
    _frames(ws)
    assert app.asking and _focus(app) == "Cancel"
    _press(ws, app, "a")                          # Cancel: nothing removed
    assert not app.asking and (tmp_path / "carts" / "jet.moy").exists()


def test_a_toast_goes_with_the_next_key(tmp_path):
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    app._say("Hello")
    _frames(ws)
    assert app.toast is not None
    _press(ws, app, "right")
    assert app.toast is None


def test_a_settled_shelf_paints_nothing(tmp_path):
    """With no input the redraw gate draws no frame, and a press that moves
    nothing draws one frame of the same pixels and asks for none after it."""
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    quiesce(ws)
    drv = host_app.ConsoleDriver(ws)
    for _ in range(4):
        drv.frame(_DT)
    quiesce(ws)                                   # the first open's achievement toast
    ws.mark_dirty()
    for _ in range(4):
        drv.frame(_DT)
    drawn = ws.frame_state.frames_drawn
    for _ in range(10):
        drv.frame(_DT)
    assert ws.frame_state.frames_drawn == drawn, "an idle shelf painted"
    before = bytes(ws.sys_canvas._buf)
    drv.press("left")                             # on a row with nothing beside it
    for _ in range(6):
        drv.frame(_DT)
    assert ws.frame_state.frames_drawn == drawn + 1, "one frame for the press, then none"
    assert bytes(ws.sys_canvas._buf) == before


def test_the_desk_shows_the_focused_card_in_the_pane(tmp_path):
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")], sys_size=(1024, 600),
                  panel_diagonal_in=7.0, windowed=True)
    ws.home.open_desk()
    _open(ws, app)
    win = ws.wm.windows["getcarts"]
    win.x, win.y = 112, 52
    ws.wm.resize_window(win, 900, 536)           # the target's window
    _frames(ws)
    assert app.desk and app.cur is app.rows[0] and app.phase == "cart"
    _press(ws, app, "right")
    assert app.cur is app.rows[1] and app.phase == "cart"
    assert not app.has_page(), "the pane is the shelf's: no back chevron"
    host = app.page_host()
    assert host.box(gc.vid("GET")) is not None, "the pane's verbs are in the foot"
    assert host.box("check") is not None


@pytest.mark.parametrize("desk", [False, True])
def test_an_open_lands_on_the_shelf_first_card(tmp_path, desk):
    """The first open after a boot (the check's way) and a later one (the
    shelf held) land alike: the shelf, the keys on its first card, no
    cart's page. On the desk the pane shows that card and its Get beside the
    shelf; an Enter there is only the step to that Get."""
    repo, net = _shelf()
    kw = dict(sys_size=(1024, 600), panel_diagonal_in=7.0, windowed=True) if desk else {}
    ws, app = _ws(tmp_path, net, [repo.url("index.json")], **kw)
    if desk:
        ws.home.open_desk()

    def landed():
        _frames(ws, 4)
        st = app.state()
        assert app.phase == ("cart" if desk else "list") and not app.has_page()
        assert st.view == ("desk" if desk else "shelf")
        assert _focus(app) == app._card_id(app.rows[0])
        assert st.v_get == desk and not (st.v_play or st.v_remove)
        if desk:
            assert app.cur is app.rows[0] and st.name == app.rows[0]["cart"]["name"]

    _open(ws, app)
    landed()
    _press(ws, app, "a")
    assert app.phase == "cart" and _focus(app) == "get", "one Enter gets nothing"
    app.back()
    _frames(ws)
    _press(ws, app, "right")
    if desk:
        assert app.phase == "cart" and app.cur is app.rows[1]
    ws.wm._close_window("getcarts") if desk else app.close()
    _open(ws, app)
    landed()


def test_a_needed_file_names_its_host_only_where_the_cart_does_not_say_it(tmp_path):
    """A Needs fact from the host the From fact names is the file alone; one
    from another host names that host too."""
    repo = Repo("https://mit.example/carts", "Test carts")
    for cid, name in (("dm", "Dungeon"), ("dx", "Dungeon X")):
        repo.add(cid, name=name, runtime="lua", modules=(),
                 external=[("game.wad", b"WAD!" * 3000, "pkg/game.wad")])
    other = [c for c in repo.carts if c["id"] == "dx"][0]["external"][0]
    other["archive"]["urls"] = ["https://files.example/game.tar.gz"]
    repo.files["index.json"] = repo.index()
    ws, app = _ws(tmp_path, MemNet(repo.routes()), [repo.url("index.json")])
    _open(ws, app)
    facts = {r["cart"]["id"]: dict(app._info(r, True)) for r in app.rows}
    assert facts["dm"]["From"] == "mit.example" and facts["dm"]["Needs"] == "game.wad"
    assert facts["dx"]["Needs"] == "game.wad from files.example"


def test_a_version_for_a_later_console_is_said_on_the_cart_s_page_alone(tmp_path):
    """The index's `newer`: the card and the page's state line stay as they
    are for the version this console runs; the page's facts name the other."""
    import json
    from runtime.moy_store_base import API_LEVEL
    repo = Repo("https://mit.example/carts", "Test carts")
    older = {}
    for v, level in ((3, API_LEVEL + 1), (2, API_LEVEL), (1, 1)):
        repo.add("jet", name="Jet Pot", version=v, moybyte={"api": level})
        older[v] = repo.carts[0]
    doc = json.loads(repo.index())
    said = "A newer one needs a newer Moybyte"
    for newer, version, later in (([], 1, False), ([older[3], older[2]], 2, True)):
        repo.files["index.json"] = json.dumps(dict(doc, newer=newer)).encode()
        ws, app = _ws(tmp_path / str(version), MemNet(repo.routes()), [repo.url("index.json")])
        _open(ws, app)
        row, = app.rows
        assert row["cart"]["version"] == version and row["state"] == "get"
        assert app._shown(row) == "get" and app._state_line(row) is None
        for desk in (True, False):
            assert (said in dict(app._info(row, desk))) is later


def test_enter_never_cancels_a_download_and_b_does(tmp_path):
    """A kid presses A at anything, and twice after Get: while the download
    runs no key but B (Esc) reaches Cancel, and the hint strip says so."""
    import os
    repo = Repo("https://mit.example/carts", "Test carts")
    repo.add("jet", name="Jet Pot", extra={"big.bin": os.urandom(400000)})
    net = MemNet(repo.routes())
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    app._tap_row(0)
    _frames(ws, 1)
    _press(ws, app, "a")                          # Get
    for _ in range(4):
        if app.phase == "getting":
            break
        _frames(ws, 1)
    assert app.phase == "getting"
    app.job.step_ms = 0                           # a slice a frame, never the whole
    _press(ws, app, "a")                          # the second press of Get's
    _press(ws, app, "down")
    _press(ws, app, "a")
    assert app.phase == "getting", "A cancelled the download"
    app.handle_input(_In("b"))
    assert app.phase == "cart" and app.toast[0] == "Stopped. Nothing changed."
    assert not (tmp_path / "carts" / "jet.moy").exists()


@pytest.mark.parametrize("what", ["the consent", "a built-in's record"])
def test_a_cart_that_landed_is_on_the_shelf_whatever_fails_after(tmp_path, monkeypatch, what):
    """The store full or the card pulled for a step behind the landing: the
    page tells of the cart, not of a download that stopped."""
    from runtime.shell import pkg
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    app._tap_row(app.index("jet.moy"))
    _frames(ws)

    def no(*_a, **_k):
        raise OSError(28, "no space")
    if what == "the consent":
        monkeypatch.setattr(pkg, "consent_steps", no)
    else:
        monkeypatch.setattr(pkg._store, "recorded", no)
    app._press("GET")
    for _ in range(400):
        _frames(ws, 1)
        if app.phase in ("done", "failed"):
            break
    assert (tmp_path / "carts" / "jet.moy" / "manifest.json").exists()
    assert app.phase == "done", app._empty_words()
    assert app.toast[0] == "Jet Pot is on your shelf" and "PLAY" in app._current_verbs()
    assert any(c["path"].endswith("jet.moy") for c in ws.carts.all)


def test_the_browsers_taps_are_buttons_the_page_draws(tmp_path):
    """The browser suites tap Get and I agree where the page draws them
    (`web_e2e.get_carts_taps`)."""
    repo = Repo("https://mit.example/carts", "Test carts")
    repo.add("dm", name="Dungeon", runtime="lua", modules=(),
             external=[("game.wad", b"WAD!" * 3000, "pkg/game.wad")])
    ws, app = _ws(tmp_path, MemNet(repo.routes()), [repo.url("index.json")])
    _open(ws, app)
    _press(ws, app, "a")
    assert app.phase == "cart" and app.page_host().box(gc.vid("GET")) is not None
    _press(ws, app, "a")
    for _ in range(40):
        _frames(ws, 1)
        if app.phase == "licence":
            break
    assert app.phase == "licence"
    assert _focus(app) == gc.vid("NO"), "No has the focus on a licence"
    assert app.page_host().box(gc.vid("I AGREE")) is not None
    assert "fun" in app.state().licence


def test_a_press_owes_the_next_frame_a_repaint(tmp_path):
    """Get is pressed in the cart page's frame: the page it opens is owed
    to the frame after, which the console paints with no input."""
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    _press(ws, app, "a")
    assert app.phase == "cart"
    app.handle_input(_In("a"))
    ws.mark_dirty()
    ws.frame(_DT)
    assert app.phase != "cart" and app.moved()
    drawn = ws.frame_state.frames_drawn
    ws.frame(_DT)
    assert ws.frame_state.frames_drawn == drawn + 1


def test_play_on_an_installed_app_opens_the_app_not_its_stub(tmp_path):
    """An app's folder carries a stub main.py for an older console; Play on
    its page opens the app, as the home's tap does."""
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    app.cur = {"cart": {"folder": "moybyte.files.moy", "runtime": "python"},
               "state": "installed"}
    app._go("cart")
    app._press("PLAY")
    _frames(ws)
    assert ws.wm.top_kind() == "files", "the stub ran: " + str(ws.wm.top_kind())


def test_a_first_check_is_the_first_page_and_a_recheck_cancels_to_the_shelf(tmp_path):
    """The first check of a session has no shelf under it: no Cancel, and
    back is the host's (the app is left), never an empty shelf. A check from
    the shelf's Check cancels back to the shelf it had."""
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    app._pump_check = lambda: None                # the indexes never answer
    ws.spine.open_app(app)
    _frames(ws, 2)
    assert app.phase == "checking" and not app.rows
    assert not app.has_page() and app._current_verbs() == ()
    assert gc.s.v_cancel is False
    assert app.back() is False and app.phase == "checking"
    del app._pump_check
    _open(ws, app)
    assert app.phase == "list" and app.rows
    app._check()
    app._pump_check = lambda: None
    _frames(ws, 2)
    assert app.has_page() and app._current_verbs() == ("CANCEL",)
    assert app.back() is True and app.phase == "list" and len(app.rows) == 3


def test_the_busy_line_steps_its_dots(tmp_path, monkeypatch):
    """A wait says it is still running: the busy page's line ends in one to
    three dots, a step each 400 ms."""
    import ticks
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    app._pump_check = lambda: None
    ws.spine.open_app(app)
    lines = []
    for ms in (0, 400, 800, 1200):
        monkeypatch.setattr(ticks, "_ticks_ms", lambda ms=ms: ms)
        _frames(ws, 1)
        lines.append(gc.s.line)
    assert lines == ["Looking for carts" + "." * n for n in (1, 2, 3, 1)]


def test_an_app_that_lost_its_sign_in_is_got_again_and_keeps_its_saves(tmp_path):
    """The flash knows nothing of an app on the card: Get again puts the same
    version there anew, its saves carried, and the sign-in works again."""
    import json

    import moy_http

    man = {"format": "moy-1", "title": "House", "id": "house", "runtime": "lua", "main": "main.lua",
           "moybyte": {"type": "app", "permissions": ["signin", "http"]}}
    repo = Repo("https://mit.example/carts", "Test carts")
    repo.add("house", name="House", runtime="lua",
             files={"manifest.json": json.dumps(man).encode(), "main.lua": b"function _update() end\n"})
    ws, app = _ws(tmp_path, MemNet(repo.routes()), [repo.url("index.json")])
    if "lua" not in ws.runtimes:
        pytest.skip("no host Lua tier")
    moy_http.vault_reset()

    def get(verb):
        app._press(verb)
        for _ in range(400):
            _frames(ws, 1)
            if app.phase == "consent":
                app._answer(True)
            if app.phase == "done":
                return
        raise AssertionError((app.phase, app.toast))
    try:
        _open(ws, app)
        app.rows[0]["cart"]["reviewed"] = True          # what a signed index's cart is
        app._tap_row(0)
        get("GET")
        assert app._verbs() == ("REMOVE", "PLAY") and moy_http.code_kind("house") == 2
        here = tmp_path / "carts" / "house.moy"
        (here / "pmem.bin").write_bytes(b"kept")
        (here / "main.lua").write_text("-- somebody's own\n")
        moy_http.vault_reset()                          # a new flash
        assert app._verbs() == ("REMOVE", "AGAIN", "PLAY")
        assert app._state_line(app.cur)[0] == "Get it again to sign it in. What it saved stays."
        _frames(ws, 2)
        get("AGAIN")
        assert moy_http.code_kind("house") == 2 and app._verbs() == ("REMOVE", "PLAY")
        assert (here / "main.lua").read_text() == "function _update() end\n"
        assert (here / "pmem.bin").read_bytes() == b"kept"
        app.rows[0]["cart"]["reviewed"] = False
        moy_http.vault_reset()
        assert app._verbs() == ("REMOVE", "PLAY"), "nobody checked it, so another copy helps nothing"
    finally:
        moy_http.vault_reset()


def _grouped(tmp_path, **kw):
    """Games a..d and one that can't run (Aaa), Apps e f, Wallpapers g: the
    types in the index's `moybyte`, a game where it gives none."""
    repo = Repo("https://mit.example/carts", "Test carts")
    kinds = {"e": "app", "f": "app", "g": "wallpaper", "a": "game"}
    for cid in ("g", "e", "d", "c", "aaa", "b", "a", "f"):
        repo.add(cid, name=cid.capitalize(), runtime="lua", modules=())
    index = json.loads(repo.index())
    for c in index["carts"]:
        if c["id"] in kinds:
            c["moybyte"] = {"api": 1, "type": kinds[c["id"]]}
        if c["id"] == "aaa":
            c["needs"] = {"touch": 5}
    routes = repo.routes()
    routes[repo.url("index.json")] = json.dumps(index).encode()
    ws, app = _ws(tmp_path, MemNet(routes), [repo.url("index.json")], **kw)
    _open(ws, app)
    return ws, app


def test_the_shelf_stands_in_three_groups(tmp_path):
    """Games, Apps, Wallpapers: each under its heading, a cart that can't run
    here at the end of its own group. A cart whose index gives no type counts
    by its copy here, else as a game."""
    ws, app = _grouped(tmp_path)
    assert [(r["name"], r["group"]) for r in app.models["carts"]] == [
        ("A", "Games"), ("B", "Games"), ("C", "Games"), ("D", "Games"), ("Aaa", "Games"),
        ("E", "Apps"), ("F", "Apps"), ("G", "Wallpapers")]
    assert gc.group_of({"runtime": "lua"}) == 0
    assert gc.group_of({"runtime": "lua"}, "app") == 1
    assert gc.group_of({"runtime": "lua", "moybyte": {"api": 3}}, "wallpaper") == 2
    assert gc.group_of({"runtime": "theme"}) == 2
    assert gc.group_of({"runtime": "lua", "genre": "puzzle", "moybyte": {"type": "app"}}) == 0, "an app that is a game"


def test_the_keys_walk_past_the_headings(tmp_path):
    """Down and Up step from group to group, a short row giving its nearest
    cart, and every cart is a few steps away."""
    ws, app = _grouped(tmp_path)

    def walk(keys):
        out = []
        for k in keys.split():
            _press(ws, app, k)
            out.append(_focus(app).split(".")[0])
        return out
    assert _focus(app) == "a.moy/open"
    assert walk("right right") == ["b", "c"]            # three to a row
    assert walk("down down down") == ["aaa", "f", "g"]
    assert walk("up up up") == ["e", "d", "a"]
    assert walk("down down right up up") == ["d", "e", "f", "aaa", "b"]


def test_esc_goes_from_the_pane_back_to_the_card(tmp_path):
    """On the desk the pane is the shelf's own: Esc on one of its verbs is one
    step, back to the card it is about, and Esc there leaves nothing."""
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")], sys_size=(1280, 800),
                  panel_diagonal_in=10.1, windowed=True)
    ws.home.open_desk()
    _open(ws, app)
    _press(ws, app, "right")
    card = _focus(app)
    assert card == "rock.moy/open"
    _press(ws, app, "a")
    assert _focus(app) == "get"
    for _ in range(2):
        ws.input_policy.back()
        _frames(ws)
        assert _focus(app) == card and "getcarts" in ws.wm.windows


@pytest.mark.parametrize("glass", [(1024, 600), (1280, 800), (1900, 1260)])
@pytest.mark.parametrize("wide", [False, True])
def test_the_screen_is_the_glass_s_and_not_the_window_s(tmp_path, glass, wide):
    """A windowed app draws on a canvas of its own, a maximised one too: what
    a cart asks of the screen is held to the glass from in there."""
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")], sys_size=glass,
                  panel_diagonal_in=10.1, windowed=True)
    ws.home.open_desk()
    _open(ws, app)
    if wide:
        ws.wm._set_full(ws.wm.windows["getcarts"])
        _frames(ws)
    seen = {}

    def ask(*a):
        seen["canvas"] = (ws.sys_canvas.w, ws.sys_canvas.h)
        seen["screen"] = tuple(app._inst.screen())
        seen["home"] = ws.home.cannot_play({"min_screen": list(glass)})
        return pump()
    pump, app._pump = app._pump, ask
    ws.mark_dirty()
    app._damage.all()
    _frames(ws)
    assert seen["canvas"] != glass, "the app is asked in its window"
    assert seen["screen"] == glass and seen["home"] is None


def test_the_shelf_leaves_nothing_out_and_says_why(tmp_path):
    """Every cart an index lists is on the shelf. One that is nothing for this
    console says why on its card and in a sentence on its page, has no Get,
    and comes after those that run in its group; its cover is fetched like any other's."""
    from runtime import moy_store_base
    repo = Repo("https://mit.example/carts", "Test carts")
    for cid in ("ant", "bee", "cat", "dog", "elk", "fox"):
        repo.add(cid, name=cid.capitalize(), runtime="lua", modules=())
    net = MemNet(repo.routes())
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    glass = tuple(ws.panel_wh)
    asks = {"Ant": {"moybyte": {"min_screen": [1024, 600]}},
            "Bee": {"moybyte": {"api": moy_store_base.API_LEVEL + 1}},
            "Cat": {"needs": {"touch": 2}},
            "Dog": {"runtime": "wasm"},
            "Elk": {"moybyte": {"type": "wallpaper", "min_screen": [1024, 600],
                                "saver": {"%dx%d" % glass: "small"}}}}
    for c in app.carts:
        c.update(asks.get(c["name"], {}))
    app._inst.runtimes = lambda: ("lua",)
    app._build_rows()
    app.fill_owed = True
    _frames(ws)
    cards = {r["name"]: (r["tone"], r["badge"]) for r in app.models["carts"]}
    assert cards == {"Elk": ("", ""), "Fox": ("", ""), "Bee": ("value", ""),
                     "Ant": ("dim", ""), "Cat": ("dim", ""), "Dog": ("dim", "")}, "nothing is broken: no red, no triangle"
    got = []
    for row in app.rows:
        app.cur = row
        st = app._state_line(row)
        got.append((row["cart"]["name"], gc.state_word(row, app._shown(row)), st and st[0], app._verbs()))
    assert got == [
        ("Fox", None, None, ("GET",)),
        ("Ant", "Needs a bigger screen", "Needs a bigger screen.", ()),
        ("Bee", "Update Moybyte", "Update Moybyte first, then get this cart.", ()),
        ("Cat", "Needs 2 fingers", "You need 2 fingers on the screen at once.", ()),
        ("Dog", "Won't run here", "This cart doesn't run on this console.", ()),
        ("Elk", None, None, ("GET",))]          # a wallpaper, here its screensaver
    for c in app.carts:
        c["cover"] = {"url": "x.png", "sha256": c["id"], "size": 1}
    assert len(app._covers_to_fetch(app.carts)) == 6
    ant = app.cur = app.rows[1]
    ant["state"] = "update"                     # here already, its new version for a bigger screen
    assert app._shown(ant) == "installed" and "UPDATE" not in app._verbs()
    assert app._state_line(ant) == ("Needs a bigger screen.", "", "")
    bee = app.rows[2]
    bee["state"] = "update"
    assert app._shown(bee) == "newer" and app._state_line(bee)[0] == "Update Moybyte first, then update this cart."
    ant["state"] = "get"
    app._start()
    assert app.phase != "getting", "nothing starts it"


def test_a_cart_the_board_removes_takes_its_services_settings_here_too(tmp_path):
    """The console with no screen takes it off its store; this page's copy of
    the settings would put its service's choice back there."""
    from types import SimpleNamespace as NS
    repo, net = _shelf()
    ws, app = _ws(tmp_path, net, [repo.url("index.json")])
    _open(ws, app)
    app._tap_row(0)
    app._press("GET")
    for _ in range(40):
        _frames(ws, 1)
        if app.phase == "done":
            break
    row = app.cur
    cid = app._inst.find(row["cart"]["folder"])["id"]
    ws.system.set("service_run", {cid: True, "other": True})
    asked = []
    board = NS(remove=lambda folder: asked.append(folder) or NS(step=lambda: False, error=None))
    for _ in app._board_removed(board, row):
        pass
    assert asked == [row["cart"]["folder"]]
    assert ws.system.get("service_run") == {"other": True}
