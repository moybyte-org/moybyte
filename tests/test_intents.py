"""Intents and MIME types (runtime/system/intents.py, docs/os_2026-11/
between_apps.md section 1): the one MIME table, the `handles` manifest field,
`moybyte.open_with` and `moybyte.share`, the "open with" menu the console
asks with, the last choice reused and changed from it, and the grant the
receiver holds for its run. Driven through the real input feeds: keys, a
pad and touch."""

import json
import os
import sys
import types

import pytest

import moybyte
from runtime import host_app, intents as I, ui_draw
from ws_helpers import build_ws, boot_on_fixture

_DT = 1 / 30

JOT = """
got = []
def moy_open(h):
    got.append(h)
def _draw():
    cls(1)
"""


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    boot_on_fixture(monkeypatch)
    I.INTENTS.reset()
    yield
    I.INTENTS.reset()
    ui_draw.input_kind("keys")


def _jot(carts_dir, handles, title="Jot"):
    """A user app cart whose manifest says it opens `handles`."""
    host_app.moy_carts.ensure_dirs(carts_dir)
    cart = host_app.moy_carts.create(title, carts_dir, src=JOT, type="app")
    path = os.path.join(cart["path"], "manifest.json")
    with open(path) as f:
        man = json.load(f)
    man["moybyte"]["handles"] = list(handles)
    with open(path, "w") as f:
        json.dump(man, f)


def _ws(tmp_path, handles=None):
    if handles is not None:
        _jot(str(tmp_path / "carts"), handles)
    ws = build_ws(tmp_path)
    drv = host_app.ConsoleDriver(ws)
    _frames(drv)
    ws.carts_store.save_file("docs", "todo", "# milk\n", ws.carts_root)
    return ws, drv


def _frames(drv, n=3):
    for _ in range(n):
        drv.frame(_DT)


def _press(drv, *names):
    for n in names:
        drv.press(n)
        _frames(drv, 1)
    _frames(drv, 2)


def _key(ws, title):
    return ws.spine.app_cart_id(next(c for c in ws.carts.all if c.get("title") == title))


def _menu(ws, drv):
    _frames(drv)
    c = ws.confirm
    assert c.open and c.title == "Open with"
    return c


def _jot_ns(ws):
    assert ws.cart is not None and ws.cart.get("title") == "Jot"
    return ws.run.player.ns


# -- the table ------------------------------------------------------------------


def test_the_table_types_each_item():
    assert I.mime_of("Documents/todo.md") == "text/markdown"
    assert I.mime_of("Documents/todo.txt") == "text/plain"
    assert I.mime_of("Documents/data.json") == "application/json"
    assert I.mime_of("Documents/hi.py") == "text/x-python"
    assert I.mime_of("Documents/hi.lua") == "text/x-lua"
    assert I.mime_of("Pictures/cat.moyimg") == "image/x-moyimg"
    assert I.mime_of("Music/tune.moysong") == "audio/x-moysong"
    assert I.mime_of("https://moybyte.org/a") == "x-scheme-handler/https"
    assert I.mime_of("Documents/Stories/tale") == I.OCTET
    assert I.matches("image/*", "image/x-moyimg") and I.matches("text/plain", "text/plain")
    assert not I.matches("image/*", "text/plain") and not I.matches("text", "text/plain")


def test_an_item_is_its_path_in_the_shared_folders():
    """A user file is named as USB and the Files app show it, and reads back
    as the layer's (kind, name): a note's `.md` dropped, a vault file's whole
    name kept, a subfolder's kind its own."""
    for item, kn in (("Documents/todo.md", ("docs", "todo")),
                     ("Documents/list.txt", ("docs", "list.txt")),
                     ("Pictures/cat.moyimg", ("drawings", "cat")),
                     ("Pictures/Sprites/hero.moygfx", ("sprites", "hero")),
                     ("Music/tune.moysong", ("music", "tune")),
                     ("Recordings/take_1", ("recordings", "take_1")),
                     ("Documents/Stories/tale", ("stories", "tale")),
                     ("Downloads/Trip Notes.md", ("downloads", "Trip Notes.md")),
                     ("Downloads/readme", ("downloads", "readme"))):
        assert I.split(item) == kn, item
        assert I.item_of(*kn) == item
    for bad in ("nowhere/x", "docs/todo", "Documents/todo", "Pictures/cat.md",
                "Pictures/Sprites", "Documents/", "/x.md", "https://a/b.md", 3):
        assert I.split(bad) is None, bad
    assert I.item_of("selfies", "x") is None


def test_the_manifest_field_reaches_the_shelf(tmp_path):
    ws, _drv = _ws(tmp_path, ["text/markdown"])
    by = {c.get("title"): c for c in ws.carts.all}
    assert by["Jot"]["handles"] == ["text/markdown"]
    assert "text/markdown" in by["Notes"]["handles"]
    assert by["Paint"]["handles"] == ["image/x-moyimg"]
    assert by["Star Catcher"]["handles"] == []


# -- one match ------------------------------------------------------------------


def test_one_match_opens_without_asking(tmp_path):
    ws, drv = _ws(tmp_path)
    assert moybyte.open_with("Documents/todo.md")
    _frames(drv)
    assert not ws.confirm.open
    assert ws.cart.get("title") == "Notes"
    assert ws.system.get(I.KEY, None) is None, "no choice was made"


def test_a_drawing_opens_paint(tmp_path):
    ws, drv = _ws(tmp_path)
    assert moybyte.open_with("Pictures/cat.moyimg")
    _frames(drv)
    assert not ws.confirm.open and ws.wm.top_kind() == "artwork"


def test_what_no_app_opens_goes_nowhere(tmp_path):
    ws, drv = _ws(tmp_path)
    assert not moybyte.open_with("https://moybyte.org")
    assert not moybyte.open_with("stories/tale")
    assert not moybyte.open_with("nowhere")
    assert not moybyte.share("x", "text/x-unknown")
    _frames(drv)
    assert not ws.confirm.open


# -- several: the menu, the last choice, changing it ------------------------------


def test_several_ask_and_the_choice_is_reused(tmp_path):
    ws, drv = _ws(tmp_path, ["text/markdown"])
    assert moybyte.open_with("Documents/todo.md")
    c = _menu(ws, drv)
    assert c.rows == ["Jot", "Notes"] and c.icons == ["app", "notes"]
    assert c.line == "todo.md"
    assert c.focused == "Jot", "the first row takes the focus"
    _press(drv, "down", "a")
    assert not c.open and ws.cart.get("title") == "Notes"
    assert ws.system.get(I.KEY, None) == {"text/markdown": _key(ws, "Notes")}
    ws.home.go_home()
    _frames(drv)
    assert moybyte.open_with("Documents/todo.md")
    _frames(drv)
    assert not ws.confirm.open, "the last choice is reused, unasked"
    assert ws.cart.get("title") == "Notes"


def test_the_menu_changes_the_choice(tmp_path):
    ws, drv = _ws(tmp_path, ["text/markdown"])
    ws.system.set(I.KEY, {"text/markdown": _key(ws, "Notes")})
    assert moybyte.open_with("Documents/todo.md", True)
    c = _menu(ws, drv)
    assert c.rows == ["Notes", "Jot"], "the last choice first"
    assert c.focused == "Notes"
    _press(drv, "down", "a")
    assert ws.system.get(I.KEY, None) == {"text/markdown": _key(ws, "Jot")}
    got = _jot_ns(ws)["got"]
    assert len(got) == 1
    ws.home.go_home()
    _frames(drv)
    assert moybyte.open_with("Documents/todo.md")
    _frames(drv)
    assert not ws.confirm.open and len(_jot_ns(ws)["got"]) == 1, "a fresh run, unasked"


def test_cancel_opens_nothing_and_keeps_the_choice(tmp_path):
    ws, drv = _ws(tmp_path, ["text/markdown"])
    for how in ("b", "home", "esc"):
        assert moybyte.open_with("Documents/todo.md")
        c = _menu(ws, drv)
        if how == "esc":
            drv.escape()
            _frames(drv, 1)
        else:
            _press(drv, how)
        assert not c.open and ws.cart is None, how
        assert ws.system.get(I.KEY, None) is None and I.INTENTS.asking is None


def test_the_pad_alone_picks(tmp_path):
    ws, drv = _ws(tmp_path, ["text/markdown"])
    ui_draw.input_kind("pad")
    assert moybyte.open_with("Documents/todo.md")
    _menu(ws, drv)
    _press(drv, "a")
    assert len(_jot_ns(ws)["got"]) == 1


def test_touch_alone_picks(tmp_path):
    ws, drv = _ws(tmp_path, ["text/markdown"])
    ui_draw.input_kind("touch")
    assert moybyte.open_with("Documents/todo.md")
    c = _menu(ws, drv)
    x, y, w, h = c._host.box("Notes")
    drv.click(x + w // 2, y + h // 2)
    _frames(drv, 2)
    assert not c.open and ws.cart.get("title") == "Notes"
    assert ws.system.get(I.KEY, None) == {"text/markdown": _key(ws, "Notes")}


# -- the grant ------------------------------------------------------------------


def test_the_receiver_holds_one_file_read_write_for_its_run(tmp_path):
    ws, drv = _ws(tmp_path, ["text/markdown"])
    ws.system.set(I.KEY, {"text/markdown": _key(ws, "Jot")})
    assert moybyte.open_with("Documents/todo.md")
    _frames(drv)
    h = _jot_ns(ws)["got"][0]
    assert (h.name, h.mime, h.mode, h.url) == ("todo.md", "text/markdown", "rw", None)
    assert h.read() == "# milk\n"
    assert h.write("# eggs\n")
    assert ws.carts_store.load_file("docs", "todo", ws.carts_root) == "# eggs\n"
    ws.spine.exit()
    _frames(drv)
    assert h.read() is None and not h.write("x"), "the grant ended with the run"


def test_share_hands_its_data_read_only(tmp_path):
    ws, drv = _ws(tmp_path, ["text/*"])
    ws.system.set(I.KEY, {"text/x-greeting": _key(ws, "Jot")})
    assert moybyte.share("hello", "text/x-greeting")
    _frames(drv)
    h = _jot_ns(ws)["got"][0]
    assert (h.name, h.mime, h.mode) == (None, "text/x-greeting", "r")
    assert h.read() == "hello" and not h.write("bye")


def test_share_into_notes_keeps_a_new_note(tmp_path):
    ws, drv = _ws(tmp_path)
    assert moybyte.share("a shared line\n", "text/plain")
    _frames(drv)
    assert ws.cart.get("title") == "Notes"
    assert ws.carts_store.load_file("docs", "shared.txt", ws.carts_root) == "a shared line\n"


def test_a_url_goes_to_the_app_that_takes_its_scheme(tmp_path):
    ws, drv = _ws(tmp_path, ["x-scheme-handler/https"])
    assert moybyte.open_with("https://moybyte.org/a")
    _frames(drv)
    h = _jot_ns(ws)["got"][0]
    assert (h.url, h.mode, h.read()) == ("https://moybyte.org/a", "r", None)


# -- a Lua service's face -----------------------------------------------------------


def test_a_lua_service_opens_and_shares_through_the_same_verbs(tmp_path):
    from runtime import scheduler as S
    ws, drv = _ws(tmp_path, ["text/*"])
    ws.system.set(I.KEY, {"text/markdown": _key(ws, "Jot"), "text/plain": _key(ws, "Jot")})
    src = ('ok = {}\n'
           'moybyte.on("achieve", function() moybyte.open_with("Documents/todo.md") end)\n'
           'moybyte.on("award", function() moybyte.share("hi", "text/plain") end)\n')
    try:
        pid = S.SCHED.start({"id": "t.lua", "title": "t.lua", "type": "service",
                             "runtime": "lua", "src": src, "permissions": ["front"],
                             "required": [], "path": "/carts/t.lua.moy"})
        assert pid is not None
        S.SCHED.send(pid, "achieve", ())
        S.SCHED.mail()
        _frames(drv)
        h = _jot_ns(ws)["got"][-1]
        assert (h.mime, h.read()) == ("text/markdown", "# milk\n")
        S.SCHED.send(pid, "award", ())
        S.SCHED.mail()
        _frames(drv)
        h = _jot_ns(ws)["got"][-1]
        assert (h.mime, h.mode, h.read()) == ("text/plain", "r", "hi")
    finally:
        S.SCHED.reset()


def test_a_second_item_while_the_menu_is_up_replaces_the_question(tmp_path):
    ws, drv = _ws(tmp_path, ["text/markdown", "text/plain"])
    ws.carts_store.save_file("docs", "list.txt", "eggs\n", ws.carts_root)
    assert moybyte.open_with("Documents/todo.md")
    _menu(ws, drv)
    assert moybyte.open_with("Documents/list.txt")
    c = _menu(ws, drv)
    assert c.line == "list.txt" and I.INTENTS.asking is not None
    _press(drv, "a")
    h = _jot_ns(ws)["got"][0]
    assert h.read() == "eggs\n"
    assert ws.system.get(I.KEY, None) == {"text/plain": _key(ws, "Jot")}


# -- the picker -----------------------------------------------------------------


def _picker(tmp_path, n=9):
    """Jot running, the user's drawings, one sprite sheet and a note."""
    ws, drv = _ws(tmp_path, [])
    root = ws.carts_root
    for i in range(n):
        ws.carts_store.save_file("drawings", "sky_%d" % i, "%d," % i, root)
    ws.carts_store.save_file("sprites", "hero", "0,", root)
    ws.open(next(c for c in ws.carts.all if c.get("title") == "Jot"))
    _frames(drv)
    return ws, drv, ws.run.player.pid


def _picker_up(ws, drv, title="Choose a picture"):
    _frames(drv)
    c = ws.confirm
    assert c.open and c.title == title and c.line == "For Jot"
    return c


def test_the_picker_lists_the_files_of_the_type(tmp_path):
    ws, drv, pid = _picker(tmp_path, 2)
    assert I.INTENTS.files_of("image/*") == ["Pictures/sky_0.moyimg", "Pictures/sky_1.moyimg",
                                             "Pictures/Sprites/hero.moygfx"]
    assert I.INTENTS.files_of("image/x-moygfx") == ["Pictures/Sprites/hero.moygfx"]
    assert I.INTENTS.files_of("text/markdown") == ["Documents/todo.md"]
    assert not I.INTENTS.pick(pid, "audio/*"), "no file has the type"
    assert not I.INTENTS.pick(pid, "image/*", "w") and not ws.confirm.open
    assert I.INTENTS.pick(pid, "text/*")
    c = _picker_up(ws, drv, "Choose a document")
    assert c.rows == ["todo"] and c.icons == ["notes"]


def test_a_download_is_picked_by_its_whole_name(tmp_path):
    """Downloads is no grant's: a file there reaches an app one at a time, the
    picker listing it beside the folders' own by its whole name."""
    ws, drv, pid = _picker(tmp_path)
    d = os.path.join(ws.carts_store.files_root(ws.carts_root), "Downloads")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "Trip List.txt"), "w") as f:
        f.write("pack")
    assert I.INTENTS.files_of("text/plain") == ["Downloads/Trip List.txt"]
    assert I.INTENTS.pick(pid, "text/*")
    c = _picker_up(ws, drv, "Choose a document")
    assert c.rows == ["todo", "Trip List.txt"]
    _press(drv, "down")
    _press(drv, "a")
    h = _jot_ns(ws)["got"][-1]
    assert (h.name, h.mime, h.mode) == ("Trip List.txt", "text/plain", "r")
    assert h.read() == "pack"


def test_keys_reach_a_row_past_the_card_and_hand_it_over(tmp_path):
    ws, drv, pid = _picker(tmp_path)
    assert I.INTENTS.pick(pid, "image/*", "rw")
    c = _picker_up(ws, drv)
    assert c.rows[-1] == "hero" and c.icons[-1] == "sprite"
    for _ in range(9):
        _press(drv, "down")
    assert c.focused == "hero"
    x, y, w, h = c._host.box("hero")
    cx, cy, cw, ch = c._host.box(c.title)
    assert (ws.sys_canvas.w, ws.sys_canvas.h) == (320, 240)
    assert cy <= y and y + h <= cy + ch, "the card's body scrolled the row into view"
    _press(drv, "a")
    assert not c.open
    h = _jot_ns(ws)["got"][-1]
    assert (h.name, h.mime, h.mode) == ("hero.moygfx", "image/x-moygfx", "rw")
    assert h.read() == "0,"
    assert h.write("1,") and ws.carts_store.load_file("sprites", "hero", ws.carts_root) == "1,"


def test_the_pad_alone_picks_a_file(tmp_path):
    ws, drv, pid = _picker(tmp_path, 2)
    ui_draw.input_kind("pad")
    assert I.INTENTS.pick(pid, "image/x-moyimg")
    _picker_up(ws, drv)
    _press(drv, "down", "a")
    h = _jot_ns(ws)["got"][-1]
    assert (h.name, h.mode, h.read()) == ("sky_1.moyimg", "r", "1,")
    assert not h.write("x"), "a read grant writes nothing"


def test_touch_alone_picks_a_file(tmp_path):
    ws, drv, pid = _picker(tmp_path, 2)
    ui_draw.input_kind("touch")
    assert I.INTENTS.pick(pid, "image/*")
    c = _picker_up(ws, drv)
    x, y, w, h = c._host.box("sky_1")
    drv.click(x + w // 2, y + h // 2)
    _frames(drv, 2)
    assert _jot_ns(ws)["got"][-1].name == "sky_1.moyimg"


def test_a_cancelled_picker_hands_none_and_the_grant_ends_with_the_run(tmp_path):
    ws, drv, pid = _picker(tmp_path, 1)
    assert I.INTENTS.pick(pid, "image/*")
    _picker_up(ws, drv)
    _press(drv, "b")
    assert _jot_ns(ws)["got"] == [None] and I.INTENTS.picking is None
    assert I.INTENTS.pick(pid, "image/*")
    _picker_up(ws, drv)
    _press(drv, "a")
    h = _jot_ns(ws)["got"][-1]
    assert h.read() == "0,"
    ws.home.go_home()
    _frames(drv)
    assert h.read() is None and not h.live


# -- Files' "Open with" ---------------------------------------------------------


def test_files_open_with_asks_and_the_pick_becomes_the_choice(tmp_path):
    ws, drv = _ws(tmp_path, ["text/markdown"])
    files = next(c for c in ws.carts.all if c.get("title") == "Files")
    ws.open(files)
    _frames(drv)
    app = ws.app("files")
    from runtime import files_app
    app.open_place(files_app.DOCUMENTS, keep="todo")
    assert "WITH" in app._action_labels()
    app._act("WITH")
    c = _menu(ws, drv)
    assert c.line == "todo.md" and c.rows == ["Jot", "Notes"]
    _press(drv, "a")
    assert _jot_ns(ws)["got"][-1].name == "todo.md"
    assert ws.system.get(I.KEY, None) == {"text/markdown": _key(ws, "Jot")}


def test_files_open_with_says_so_where_no_app_opens_it(tmp_path):
    ws, drv = _ws(tmp_path, [])
    ws.carts_store.save_file("music", "tune", "{}", ws.carts_root)
    ws.open(next(c for c in ws.carts.all if c.get("title") == "Files"))
    _frames(drv)
    app = ws.app("files")
    from runtime import files_app
    app.open_place(files_app.MUSIC, keep="tune")
    app._act("WITH")
    _frames(drv)
    assert not ws.confirm.open and app.status == "No app opens it"


def test_a_rom_runs_the_module_its_type_names(tmp_path, monkeypatch):
    """A compiled cart's `modules` (runtime/system/cart_modules.py): a file
    of a type one opens runs that module as the cart's main, on the chips it
    names, the file its `opened`; a type none opens runs nothing."""
    from runtime import cart_modules
    assert I.mime_of("Roms/x.gbc") == "application/x-gameboy-color-rom"
    assert I.mime_of("Roms/x.gb") == "application/x-gameboy-rom"
    assert I.mime_of("Roms/x.nes") == "application/x-nes-rom"
    # A Mega Drive ROM's names: two of its own, and two it shares with a note
    # and with any raw file, which are ROMs in the Roms folder alone.
    assert I.mime_of("Roms/x.gen") == I.mime_of("Roms/x.smd") == "application/x-genesis-rom"
    assert I.mime_of("Roms/Mega Drive/x.md") == I.mime_of("/f/Roms/x.BIN") == "application/x-genesis-rom"
    assert I.mime_of("Documents/x.md") == "text/markdown"
    assert I.mime_of("Downloads/x.bin") == I.OCTET
    assert I.folder_for("x.gen") == "Roms" and I.folder_for("x.md") == "Documents"
    cart = tmp_path / "emu.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text(json.dumps({"moybyte": {"modules": {
        "gbc": {"types": ["application/x-gameboy-rom", "application/x-gameboy-color-rom"],
                "native": ["esp32s3"], "memory": 64},
        "nes": {"types": ["application/x-nes-rom"], "heap": [2000, 900]},
        "gen": {"types": ["application/x-genesis-rom"], "heap": [2100, 2048, 8192]},
        "pce": {"types": ["application/x-pc-engine-rom"], "heap": "all"}}}}))
    c = {"path": str(cart), "main": "main.wasm", "native": None, "title": "Emu"}
    run = cart_modules.run_of(c, "application/x-gameboy-color-rom", "/f/Roms/x.gbc")
    assert run == dict(c, main="gbc.wasm", native=["esp32s3"], opened="/f/Roms/x.gbc",
                       memory=64)
    assert c["main"] == "main.wasm", "the catalogue's cart changed"
    nes = cart_modules.run_of(c, "application/x-nes-rom", "/f/x.nes")
    assert nes["native"] == [] and "memory" not in nes
    assert nes["heap"] == (2000 * 1024, 900 * 1024, 0, 0, 0)
    assert cart_modules.run_of(c, "application/x-genesis-rom", "/f/x.gen")["heap"] == (
        2100 * 1024, 2048 * 1024, 8192 * 1024, 8192 * 1024, 0)
    assert cart_modules.run_of(c, "application/x-pc-engine-rom", "/f/x.pce")["heap"] is None
    assert cart_modules.run_of(c, "text/plain", "/f/a.txt") is None
    # A chip's own figure, on that chip alone.
    (cart / "manifest.json").write_text(json.dumps({"moybyte": {"modules": {"gba": {
        "types": ["application/x-gba-rom"], "heap": [9000, 4000], "heaps": {"esp32s3": [2600, 1500]}}}}}))
    for chip, kb in (("esp32s3", 2600), ("esp32p4", 9000)):
        monkeypatch.setitem(sys.modules, "moy_elf", types.SimpleNamespace(CHIP=chip))
        assert cart_modules.run_of(c, "application/x-gba-rom", "/f/x.gba")["heap"][0] == kb * 1024
    assert cart_modules.run_of({"path": str(tmp_path / "none.moy")}, "application/x-nes-rom",
                               "/f/x.nes") is None


def test_a_module_names_its_own_buttons_and_what_they_print(tmp_path):
    """`"buttons"` and `"faces"` (cart_modules.py): the run's mask is the
    module's list, and the touch pad's four print its characters. What is no
    list or not four characters is left out, and the module opens all the same."""
    from runtime import cart_api, cart_modules
    assert cart_modules.BUTTONS == cart_api.CART_BUTTONS[6:]
    cart = tmp_path / "emu.moy"
    cart.mkdir()
    c = {"path": str(cart), "main": "main.wasm", "native": None, "title": "Emu", "buttons": 0x1F80}

    def run(**words):
        (cart / "manifest.json").write_text(json.dumps({"moybyte": {"modules": {
            "gbc": dict({"types": ["application/x-gameboy-rom"]}, **words)}}}))
        return cart_modules.run_of(c, "application/x-gameboy-rom", "/f/Roms/x.gb")

    assert run()["buttons"] == 0x1F80 and "faces" not in run()
    assert run(buttons=["select", "start"])["buttons"] == 0x1800
    assert run(buttons=["y", "run", "up", "turbo", 7])["buttons"] == 1 << 8 | 1 << 6
    assert run(buttons=[])["buttons"] == 0
    assert run(faces="\u25cb\u2715\u25b3\u25a1")["faces"] == "\u25cb\u2715\u25b3\u25a1"
    for bad in ("AB", "", 7, None, ["A", "B", "X", "Y"], {"a": "circle"}):
        assert "faces" not in run(faces=bad), bad
        assert run(buttons=bad if not isinstance(bad, list) else "x")["buttons"] == 0x1F80, bad


def test_a_module_whose_wasm_is_the_browsers_alone_plays_natively_or_in_the_browser(tmp_path):
    """`"wasm": "browser"` (cart_modules.py): a Game Boy Advance ROM runs its
    native module on a P4 and on the host, its wasm module in the browser
    (no native tier: no chip), and an S3 refuses it before it loads
    (app_perms.plays_here, the Player's notice)."""
    from runtime import cart_modules
    import app_perms
    assert I.mime_of("Roms/x.gba") == "application/x-gba-rom"
    cart = tmp_path / "emu.moy"
    cart.mkdir()
    (cart / "manifest.json").write_text(json.dumps({"moybyte": {"modules": {
        "gba": {"types": ["application/x-gba-rom"], "native": ["host", "esp32p4"],
                "wasm": "browser"},
        "nes": {"types": ["application/x-nes-rom"], "native": ["esp32s3"]}}}}))
    c = {"path": str(cart), "main": "main.wasm", "native": None, "title": "Emu"}
    gba = cart_modules.run_of(c, "application/x-gba-rom", "/f/Roms/x.gba")
    nes = cart_modules.run_of(c, "application/x-nes-rom", "/f/Roms/x.nes")
    assert gba["wasm"] == "browser" and "wasm" not in nes
    here = dict(app_perms._HERE)
    try:
        for chip, plays in (("esp32p4", True), ("host", True), (None, True),
                            ("esp32s3", False), ("esp32c3", False)):
            app_perms._HERE["chip"] = chip
            assert app_perms.plays_here(gba) is plays, chip
            assert app_perms.plays_here(nes), chip
        assert app_perms.plays_here(None) and app_perms.plays_here(c)
    finally:
        app_perms._HERE.update(here)


def test_a_run_reads_the_name_of_the_file_it_was_opened_with(tmp_path):
    """A module's run (cart_modules.run_of's `opened`) reads the name of its
    file, without the folder, as `cfg("opened")`: Retro names a game's save
    by it. A run from the launcher reads none."""
    ws, drv = _ws(tmp_path, handles=["text/markdown"])
    jot = next(c for c in ws.carts.all if c.get("title") == "Jot")
    ws.open(dict(jot, opened="/f/Roms/Game Boy/My Game (v2).gb"))
    _frames(drv)
    assert _jot_ns(ws)["cfg"]("opened") == "My Game (v2).gb"
    ws.spine.exit()
    ws.open(jot)
    _frames(drv)
    assert _jot_ns(ws)["cfg"]("opened") is None


def test_a_rom_in_a_folder_of_its_own_names_its_file():
    """A collection kept a folder per system opens as it is: a file in
    subfolders of a folder a cart's grant reads (Roms) names its path
    there, and nowhere else does a path go below a kind's folder."""
    assert I.split("Roms/Game Boy Color/ZELDA.GBC") == ("roms", "Game Boy Color/ZELDA.GBC")
    assert I.split("Roms/nes/a/thwaite.nes") == ("roms", "nes/a/thwaite.nes")
    assert I.split("Roms/x.gbc") == ("roms", "x.gbc")
    for bad in ("Roms/a/../b.gb", "Roms/.hidden/x.gb", "Roms//x.gb", "Documents/a/b.md"):
        assert I.split(bad) is None, bad


def test_a_file_goes_to_the_folder_of_its_type():
    assert [I.folder_for(n) for n in ("a.gbc", "b.NES", "c.png", "d.md", "e.json", "f",
                                      "g.cue", "h.chd", "i.iso")] == [
        "Roms", "Roms", "Pictures", "Documents", "Documents", "Downloads", "Roms", "Roms", "Roms"]
