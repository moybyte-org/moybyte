"""The console API level (docs/app_api_v1.md section 2, "The API level").

The guard: tools/api_level.py's fingerprint of the app-facing tables is
pinned beside moy_store_base.API_LEVEL, and a table that changes while the
level stands is red, with the fix in the message. The gate: a cart whose
`"moybyte": {"api": N}` is above this console's level is refused at launch
and in every run path, and one that names none needs the lowest."""

import json
import os
import sys

import pytest

from runtime import app_perms, host_app, moy_store_base, player_fit
from ws_helpers import open_cart

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import api_level  # noqa: E402

NEWER_TITLE = "Needs a newer console."


def _level_text():
    with open(api_level.LEVEL_FILE, encoding="utf-8") as f:
        return f.read()


def _frozen_text():
    return _level_text().replace("API_FROZEN = False\n", "API_FROZEN = True\n")


def _unfrozen_text():
    return _level_text().replace("API_FROZEN = True\n", "API_FROZEN = False\n")


def _tables_with(name, value):
    return [[n, value if n == name else t] for n, t in api_level.tables()]


# -- the guard ---------------------------------------------------------------------


def test_the_pinned_fingerprint_is_the_tables_at_this_level():
    why = api_level.check(_level_text(), api_level.fingerprint())
    assert why is None, why
    level, pin = api_level.pinned(_level_text())
    assert level == moy_store_base.API_LEVEL and pin[0] == level


def test_a_table_that_changes_without_a_bump_is_red_once_frozen_and_names_the_fix():
    calls = api_level.os_calls_table()
    calls["rows"] = calls["rows"] + [{"name": "moybyte.new_verb", "in": [], "ret": "int"}]
    fp = api_level.fingerprint(_tables_with("os_calls", calls))
    why = api_level.check(_frozen_text(), fp)
    assert why is not None
    assert "bump the API level in runtime/carts/moy_store_base.py" in why
    assert "API_LEVEL = %d" % (moy_store_base.API_LEVEL + 1) in why
    assert "re-pin the fingerprint with tools/api_level.py" in why
    with pytest.raises(api_level.PinError, match="bump the API level"):
        api_level.repin(_frozen_text(), fp)


def test_unfrozen_a_table_change_re_pins_without_a_bump_and_a_stale_pin_fails_the_check():
    text = _unfrozen_text()
    assert api_level.frozen(_level_text()) is moy_store_base.API_FROZEN is True
    assert api_level.frozen(text) is False
    calls = api_level.os_calls_table()
    calls["rows"] = calls["rows"] + [{"name": "moybyte.new_verb", "in": [], "ret": "int"}]
    fp = api_level.fingerprint(_tables_with("os_calls", calls))
    why = api_level.check(text, fp)
    assert why == "re-pin the fingerprint with tools/api_level.py"
    new = api_level.repin(text, fp)
    assert api_level.check(new, fp) is None
    assert api_level.pinned(new) == (moy_store_base.API_LEVEL, (moy_store_base.API_LEVEL, fp))


def test_a_bump_re_pins_and_the_check_then_holds():
    fp = api_level.fingerprint(_tables_with("manifest", api_level.manifest_table() + ["x"]))
    level = moy_store_base.API_LEVEL
    bumped = _frozen_text().replace("API_LEVEL = %d\n" % level, "API_LEVEL = %d\n" % (level + 1))
    assert "re-pin" in api_level.check(bumped, api_level.fingerprint()), \
        "a bump alone is not pinned yet"
    new = api_level.repin(bumped, fp)
    assert api_level.check(new, fp) is None
    assert api_level.pinned(new) == (level + 1, (level + 1, fp))


def test_every_public_table_moves_the_fingerprint_and_prose_does_not():
    base = api_level.fingerprint()
    calls = api_level.os_calls_table()
    calls["roles"][0] = dict(calls["roles"][0], grant="floor")
    assert api_level.fingerprint(_tables_with("os_calls", calls)) != base
    assert api_level.fingerprint(_tables_with("manifest", ["type"])) != base
    assert api_level.fingerprint(_tables_with("format", player_fit.FORMAT_LEVEL + 1)) != base
    with open(api_level.OS_CALLS, encoding="utf-8") as f:
        doc = json.load(f)
    doc["about"] = "other words"
    doc["rows"][0]["doc"] = "other words"
    doc["rows"][0]["server"] = "shell"
    same = api_level.os_calls_table(json.dumps(doc))
    assert api_level.fingerprint(_tables_with("os_calls", same)) == base


def test_a_name_of_python_alone_moves_the_fingerprint_and_stamps_its_cart(tmp_path, monkeypatch):
    """The names no OS row holds are read from the reference's own tables: a new one, another
    argument, language or permission is a change; what the page says of it is prose."""
    page = api_level._read(api_level.REFERENCE)
    base = api_level.own_table()
    row = next(x for x in page.split("\n") if x.startswith("| `moybyte.clock_synced()` |"))
    assert ["moybyte.clock_synced()", "Python", "\u2014"] in base and len(base) >= 16
    new = row + "\n| `moybyte.tide(at=0)` | the sea | Python | \u2014 | 7 | `moybyte.tide()` |"
    for change in (new, row.replace("synced()` |", "synced(x)` |"), row.replace("| Python |", "| Python, Lua |"),
                   row.replace("| \u2014 |", "| `alarms` |")):
        assert change != row
        moved = api_level.own_table(page.replace(row, change))
        assert api_level.fingerprint(_tables_with("own", moved)) != api_level.fingerprint()
    assert api_level.own_table(page.replace(row, row.replace("whether", "if"))) == base
    rows = api_level._own_rows(page.replace(row, new))
    monkeypatch.setattr(api_level, "_own_rows", lambda: rows)
    (tmp_path / "main.py").write_text("import moybyte\nh = moybyte.tide()\n")
    assert api_level.source_level(str(tmp_path)) == (7, "main.py uses moybyte.tide")
    (tmp_path / "main.py").write_text("tides = 1\n")
    assert api_level.source_level(str(tmp_path)) == (1, None)


def test_the_api_is_frozen_with_the_image_verbs():
    """Level 1 is the API before the image verbs; level 2 adds them, and
    the game table holds them, so neither moves without a bump; level 3
    adds the OS row moy_present_lut; level 4 the text editor's look="ring";
    level 5 a prose text view's links (links=, on=); level 6 add_actor, gone since level 24;
    level 7 sfx's offset and length (format level 3, the OS row
    moy_game_sfx); level 8 the UI tree's additions for the Blocks editor;
    level 9 the manifest's read_only; level 10 the reserved names; level 11 takes="cells"; level 12 the manifest's modules;
    level 13 a pad's other buttons (format level 4: x y l r select start,
    and the manifest's "buttons"); level 14 a slider's look="seek"; level 15
    the OS row moy_code_publish; level 16 a module's "wasm"; level 17 the OS
    row moy_present_size; level 18 a game's own rows on the pause card (the
    OS row moybyte.menuitem); level 19 a module's "match" and
    the OS row moybyte.match_digest; level 20 a module's "heap"; level 21
    menuitem (format level 5) and the 2D event world; level 22 a
    game's UI tree pages; level 23 a module's "heaps"; level 24 the world's after and within, list_files on
    every front (format level 6), cfg("wide_frames") and the names that went; level 25 pictures on buttons, toggles and
    wordless tabs, cells' colors= and h=, and cards' cols= and most=; level 26
    a module's "start"; level 27 the OS row moy_rows_convert; level 28 the OS
    row moy_present_hold; level 29 http.request, and an app's secrets; a group's size="large", pad= and align=, the
    swipe roles, a page's beside= and bar=, moybyte.lit and a look of the app's own; level 30
    moybyte.sign_in and signed_in, moybyte.depth and hour in a moving
    wallpaper, moybyte.media.announce and the OS row moy_code_entry; level 31
    moybyte.house and the screen's light, and a
    module's "buttons" and "faces"; level 32 the OS row moy_game_seal, a drawing's move records and 33 its ease records; level 34 what the review of 25 to 33 changed, which docs/app_api_v1.md §2 lists;
    level 35 a drawing's colour runs."""
    assert (moy_store_base.API_LEVEL, moy_store_base.API_FROZEN) == (35, True)
    assert "read_only" in moy_store_base.VENDOR_FIELDS
    assert "modules" in moy_store_base.VENDOR_FIELDS
    assert api_level.format_table() == 6
    game = api_level.game_table()
    assert "menuitem" in game["verbs"]
    assert game["image_draws"] == ["spr", "sspr"]
    assert ["image_sspr", "(iiiiiiiiiii)"] in game["extensions"]["moybyte.images"]
    before = dict(game, image_draws=[], extensions=dict(game["extensions"], **{
        "moybyte.images": [r for r in game["extensions"]["moybyte.images"] if r[0] != "image_sspr"]}))
    fp = api_level.fingerprint(_tables_with("game", before))
    assert fp != api_level.fingerprint()
    assert "bump the API level" in api_level.check(_level_text(), fp)


def test_the_game_table_reads_every_compiled_extension_row():
    header = """static const NativeSymbol MX_IMAGES[] = {
    { "image", (void *)mx_image, "(*~)i", NULL },
    { "image_sspr", (void *)mx_image_sspr, "(iiiiiiiiiii)", NULL },
};"""
    assert api_level.game_table(header)["extensions"] == {
        "moybyte.images": [["image", "(*~)i"], ["image_sspr", "(iiiiiiiiiii)"]]}


def _uitree_doc():
    with open(api_level.UITREE, encoding="utf-8") as f:
        return json.load(f)


def _uitree_moved(edit):
    """The fingerprint with the UI tree contract edited by `edit(doc)`."""
    doc = _uitree_doc()
    edit(doc)
    return api_level.fingerprint(_tables_with("uitree", api_level.uitree_table(json.dumps(doc))))


@pytest.mark.parametrize("what, edit", [
    ("a kind", lambda d: d["kinds"].__setitem__("knob", {"head": "state", "level": 2, "props": {}})),
    ("a kind's head", lambda d: d["kinds"]["label"].__setitem__("head", "state")),
    ("a prop", lambda d: d["kinds"]["label"]["props"].__setitem__("glow", {"type": "bool", "level": 2})),
    ("a prop's type", lambda d: d["kinds"]["label"]["props"]["lines"].__setitem__("type", "tpl")),
    ("a word", lambda d: d["kinds"]["button"]["props"]["look"].__setitem__("type", "word:hero,plain")),
    ("a prop's level", lambda d: d["kinds"]["label"]["props"]["lines"].__setitem__("level", 2)),
    ("an error code", lambda d: d["codes"].__setitem__("Z01", d["codes"]["A01"])),
    ("a reserved code", lambda d: d["reserved_codes"].append("Z02")),
    ("an action prop", lambda d: d["action_props"].__setitem__("glow", {"type": "bool", "level": 2})),
    ("a role", lambda d: d["roles"].__setitem__("zoom", {"owner": "app", "level": 2})),
    ("a takes value", lambda d: d["takes"].__setitem__("drop", {"level": 2, "params": 1})),
    ("a verb", lambda d: d["verbs"].__setitem__("glow", {"level": 2})),
    ("a retired name", lambda d: d["retired"]["props"].__setitem__("glow", "shine=")),
    ("a system value", lambda d: d["system_values"].__setitem__("dark", "bool")),
])
def test_the_ui_tree_contract_is_a_public_table_frozen_with_the_rest(what, edit):
    """What an app of any front can say moves the fingerprint, and once the API
    is frozen it is red without a bump."""
    fp = _uitree_moved(edit)
    assert fp != api_level.fingerprint(), what
    why = api_level.check(_frozen_text(), fp)
    assert why is not None and "bump the API level" in why, what


def test_the_ui_tree_contracts_prose_moves_nothing():
    def prose(d):
        d["about"] = "other words"
        d["codes"]["A01"]["meaning"] = "other words"
        d["codes"]["A01"]["fix"]["python"] = "other words"
        d["retired"]["props"]["ink"] = "other words"
    assert _uitree_moved(prose) == api_level.fingerprint()


def test_the_tables_are_the_ones_the_level_names():
    names = [n for n, _ in api_level.TABLES]
    assert names == ["os_calls", "manifest", "format", "uitree", "game", "reserved", "world", "own", "words"]
    from runtime import cart_modules
    assert api_level.manifest_table() == sorted(
        list(moy_store_base.VENDOR_FIELDS) + ["modules." + f for f in cart_modules.FIELDS])
    assert {"modules.wasm", "modules.heap", "modules.heaps"} <= set(api_level.manifest_table())
    assert api_level.format_table() == player_fit.FORMAT_LEVEL
    assert "api" in moy_store_base.VENDOR_FIELDS


def test_a_reserved_name_is_pinned_and_nothing_else_takes_it():
    """A verb kept for the level that binds it is no verb now, a custom block
    may not take it, and adding a reservation moves the fingerprint."""
    from runtime import blocks
    from runtime.cart_verbs import CART_VERBS, RESERVED_VERBS
    table = api_level.reserved_table()
    assert table == {"verbs": sorted(RESERVED_VERBS)}
    assert not set(table["verbs"]) & set(CART_VERBS)
    assert all(blocks.is_reserved_name(n) for n in RESERVED_VERBS)
    more = dict(table, verbs=table["verbs"] + ["later"])
    assert api_level.fingerprint(_tables_with("reserved", more)) != api_level.fingerprint()


def test_the_world_is_a_table_of_its_own():
    """A world cart's names are in no table a plain cart sees, and one more
    moves the fingerprint."""
    from runtime.cart_verbs import CART_VERBS
    from runtime.player import SUPPORTED_EXTENSIONS
    w = api_level.world_table()
    assert w["extension"] in SUPPORTED_EXTENSIONS
    assert "world" in moy_store_base.VENDOR_FIELDS
    assert not (set(w["verbs"]) - {"world"}) & set(CART_VERBS)
    assert {"x", "vx", "live"} < set(w["fields"]) and {"body", "leave"} < set(w["props"])
    assert w["events"] == ["bump", "land", "leave", "press", "receive", "start", "timer", "touch", "untouch"]
    assert api_level.fingerprint(_tables_with("world", dict(w, table=w["table"] + ["warp"]))) \
        != api_level.fingerprint()


# -- the gate ----------------------------------------------------------------------


def test_a_level_above_this_console_s_is_newer_and_none_is_the_lowest():
    top = moy_store_base.API_LEVEL
    assert moy_store_base.api_above(top + 1) == top + 1
    for v in (None, top, moy_store_base.API_LOWEST, 0, -3, True, "9", 2.5):
        assert moy_store_base.api_above(v) is None, v
    assert moy_store_base.api_of({}) is None
    assert moy_store_base.api_of({"api": top + 1}) is None, "a top-level field reads as absent"
    assert moy_store_base.api_of({"moybyte": {"api": top + 1}}) == top + 1
    assert player_fit._api_newer({"api": top + 1}) == "API level %d" % (top + 1)
    assert player_fit._api_newer({}) is None


def test_every_run_path_refuses_a_newer_level(tmp_path):
    top = moy_store_base.API_LEVEL
    man = {"title": "Future", "moybyte": {"type": "app", "api": top + 1}}
    cart = app_perms.manifest_cart(man, "future.moy")
    assert cart["api"] == top + 1
    granted, _absent, refusal = app_perms.check(cart, None, ())
    assert granted == [] and refusal == app_perms.NEWER_REFUSAL % (top + 1, top)
    now = app_perms.manifest_cart({"title": "Now", "moybyte": {"type": "app"}}, "now.moy")
    assert app_perms.check(now, None, ())[2] is None


def _store(tmp_path, api):
    carts = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(carts))
    d = carts / "future_py.moy"
    d.mkdir()
    man = {"format": "moybyte-cart-v1", "title": "Future Py", "runtime": "python",
           "main": "main.py", "moybyte": {"type": "game"}}
    if api is not None:
        man["moybyte"]["api"] = api
    (d / "manifest.json").write_text(json.dumps(man))
    (d / "main.py").write_text("raise RuntimeError('ran')\n")
    return str(carts), str(d)


def test_the_catalogue_carries_the_level(tmp_path):
    top = moy_store_base.API_LEVEL
    _carts, d = _store(tmp_path, top + 1)
    assert host_app.moy_carts.load(d)["api"] == top + 1
    _carts, d = _store(tmp_path / "none", None)
    assert host_app.moy_carts.load(d)["api"] is None


def test_the_launcher_refuses_a_cart_from_a_newer_console_before_it_runs(tmp_path):
    top = moy_store_base.API_LEVEL
    carts, _d = _store(tmp_path, top + 1)
    ws = host_app.build_workstation(carts)
    open_cart(ws, "Future Py")
    p = ws.run.player
    assert p.notice_title == NEWER_TITLE, p.cart_error
    assert "API level %d" % (top + 1) in p.notice
    assert p.update is None and p.draw is None
    assert "ran" not in (p.cart_error or "")


# -- the level a cart needs (api_level.cart_level, the official carts' stamp)

def _wasm_importing(*imports):
    """A wasm module's bytes importing each (module, name) as a function, and a memory."""
    def leb(n):
        out = bytearray()
        while True:
            b = n & 0x7F
            n >>= 7
            out.append(b | (0x80 if n else 0))
            if not n:
                return bytes(out)

    def name(s):
        return leb(len(s)) + s.encode()

    def section(sid, body):
        return bytes([sid]) + leb(len(body)) + body
    rows = [name(m) + name(n) + b"\x00\x00" for m, n in imports]
    rows.append(name("env") + name("memory") + b"\x02\x01\x01\x10")
    return (b"\0asm\x01\0\0\0" + section(1, b"\x01\x60\x00\x00")
            + section(2, leb(len(rows)) + b"".join(rows)))


def _cart(tmp_path, files, api=None):
    d = tmp_path / ("c%d.moy" % len(list(tmp_path.iterdir())))
    d.mkdir()
    man = {"format": "moy-1", "title": "C", "moybyte": {"type": "game"}}
    if api is not None:
        man["moybyte"]["api"] = api
    for n, body in files.items():
        p = d / n
        p.parent.mkdir(parents=True, exist_ok=True)
        (p.write_bytes if isinstance(body, bytes) else p.write_text)(body)
    return str(d), man


@pytest.mark.parametrize("files, level", [
    ({"main.lua": "local im = image('a')\nfunction _draw() sspr(im, 0, 0, 8, 8, 0, 0) end\n"}, 2),
    ({"main.lua": "local A = {}\nA[1] = image('a')\nlocal f = P.sspr\n"}, 2),
    ({"main.lua": "local im = image('a')\nfunction _draw() spr(im, 0, 0) end\n"}, 2),
    ({"main.lua": "function _draw() spr(image('a'), 0, 0) end\n"}, 2),
    ({"main.lua": "local im = image('a')\nfunction _draw() lay:spr(im, 0, 0) spr(3, 0, 0) end\n"}, 1),
    ({"main.lua": "function _draw() sspr(0, 0, 8, 8, 0, 0, 16, 16) end\n"}, 1),
    ({"main.py": "im = image('a')\ndef draw():\n    sspr(im, 0, 0, 8, 8, 0, 0, 16, 16)\n"}, 2),
    ({"main.py": "im = image('a')\ndef draw():\n    spr(im, 0, 0)\n"}, 1),
    ({"src/main.c": "void draw(void) { image_sspr(h, 0, 0, 8, 8, 0, 0, 8, 8, -1, 0); }\n"}, 2),
    ({"src/main.c": "void draw(void) { image_spr(h, 0, 0); }\n"}, 1),
    ({"src/main.c": "void init(void) { image_background(image(\"a\", 1)); }\n"}, 24),
    ({"main.lua": "function _update() moybyte.mic.read(64) end\n"}, 24),
    ({"main.lua": "local r = moybyte.http.request('http://a/', 'POST')\n"}, 29),
    ({"main.py": "import moybyte\nr = moybyte.http.request('http://a/')\n"}, 29),
    ({"main.lua": "moybyte.secret_set('k', 'http://a', 'A: b')\nmoybyte.http.request('http://a/')\n"}, 29),
    ({"src/main.c": "void init(void) { moy_secret_has(\"k\"); }\n"}, 29),
    ({"main.py": "ui.label('Rain', tone='pale')\n"}, 30),
    ({"main.py": "ui.label('7:42', face='display')\n"}, 34),
    ({"main.lua": "ui.group('', { look = 'open' })\n"}, 34),
    ({"main.lua": "ui.label('Vol', { caps = true })\n"}, 34),
    ({"main.lua": "ui.label('Rain', { tone = '{dark?pale:}' })\n"}, 30),
    ({"main.lua": "ui.label('A pale moon', { tone = 'dim' })\n"}, 1),
    ({"main.lua": "moybyte.sign_in('home', a)\nmoybyte.http.request(a)\n"}, 30),
    ({"main.lua": "moybyte.media.announce('bell.mp3', 80)\n"}, 30),
    ({"main.lua": "moybyte.house.open(true)\n"}, 31),
    ({"main.lua": "moybyte.screen_light(true)\n"}, 34),
    ({"main.lua": "ui.action('right', 'House', go, {keys={'role:swipe_left'}})\n"}, 29),
    ({"src/main.c": "void init(void) { moy_http_request(u, \"GET\", \"\", 0, 0, 9); }\n"}, 29),
    ({"main.wasm": _wasm_importing(("moybyte.images", "image_sspr"))}, 2),
    ({"main.py": "def _init():\n    menuitem(1, 'Reset', _init)\n"}, 21),
    ({"p8.lua": "function menuitem(i, l, f) end\n", "main.lua": "menuitem(1, 'x')\n"}, 1),
    ({"main.wasm": _wasm_importing(("moybyte.images", "image_spr")),
      "src/main.c": "image_sspr\n"}, 1),
    ({"main.wasm": _wasm_importing(("moy", "sfx_part"))}, 7),
    ({"main.wasm": _wasm_importing(("moy", "sfx"))}, 1),
    ({"src/main.c": "void _init(void) { moy_sfx_part(1, -1, 2, 3); }\n"}, 7),
    ({"src/main.c": "void _init(void) { moy_sfx(1, -1); }\n"}, 1),
    ({"main.lua": "function _init() sfx(1, 0, 4, 2) end\n"}, 1),
    ({"main.py": "def _init():\n    list_files()\n    world.every(stage, 1, 'x')\n"}, 1),
    ({"main.lua": "function _init() list_files('saves/') end\n"}, 24),
    ({"main.py": "import moybyte\nh = moybyte.dev_open('net', 'port=7')\n"}, 24),
    ({"main.lua": "h = moybyte.dev_open('net', 'port=7')\n"}, 1),
    ({"main.py": "def _init():\n    world.after(stage, 1, 'x')\n"}, 24),
    ({"main.lua": "for a in world.within(b, 'coin', 9) do end\n"}, 24),
    ({"src/main.c": "int n = moy_list_files(p, 6, 0, b, 64);\n"}, 24),
    ({"src/main.c": "int n = moy_list(p, 6, 0, b, 64);\n"}, 1),
    ({"main.wasm": _wasm_importing(("moybyte.world", "world_after"))}, 24),
])
def test_a_cart_is_stamped_with_the_level_its_files_use_and_a_level_2_verb_is_never_stamped_1(
        tmp_path, files, level):
    folder, man = _cart(tmp_path, files, api=1)
    assert api_level.cart_level(folder, man) == level, api_level.source_level(folder)
    folder, man = _cart(tmp_path, files, api=3)
    assert api_level.cart_level(folder, man) == max(3, level)   # the higher of the two stands


def test_a_game_with_ui_tree_pages_needs_the_level_that_hosts_them(tmp_path):
    folder, man = _cart(tmp_path, {"main.py": "ui.push(1)\n"})
    man["extensions"] = ["moybyte.uitree"]
    assert api_level.cart_level(folder, man) == 22
    man["moybyte"]["type"] = "app"
    assert api_level.cart_level(folder, man) == 1


def test_no_name_reaches_an_app_without_a_review():
    """docs/app_api_v1.md §2, "A new name": the line is written by hand once the owner has agreed."""
    new, gone = api_level.unreviewed()
    assert not new, "not reviewed (docs/app_api_v1.md §2, A new name): " + "; ".join(new)
    assert not gone, "take these out of tools/api_reviewed.txt: " + "; ".join(gone)


def test_a_name_that_was_not_there_is_told():
    with open(api_level.REVIEWED, encoding="utf-8") as f:
        text = f.read()
    for line in ("call moybyte.idle()", "ui label.tone", "word tones pale", "word drawing EASE", "word cfg on_card"):
        assert api_level.unreviewed(text.replace(line + "\n", "")) == ([line], []), line
    assert api_level.unreviewed(text + "call moybyte.once()\n") == ([], ["call moybyte.once()"])


APPS = os.path.join(ROOT, "tests", "fixtures", "apps")


@pytest.mark.parametrize("folder", sorted(os.listdir(APPS)))
def test_an_app_of_ours_names_the_level_it_needs(folder):
    """An app that reaches a console as its folder stands, no release's index
    beside it to say its level (a seed cart's says it: the test below), names
    the level itself, so an older console says it needs a newer Moybyte and
    never stops in the middle of it."""
    path = os.path.join(APPS, folder)
    with open(os.path.join(path, "manifest.json"), encoding="utf-8") as f:
        man = json.load(f)
    level, why = api_level.cart_level(path, man), api_level.source_level(path)[1]
    named = moy_store_base.api_of(man) or moy_store_base.API_LOWEST
    assert level <= named <= moy_store_base.API_LEVEL, (
        "its manifest names level %d and it needs %d (%s): set moybyte.api" % (named, level, why))


def test_each_official_cart_is_published_at_the_level_it_needs(tmp_path):
    """The film plays parts of its shared sounds (sfx's offset and length) and
    needs level 7, a game of the event world 21, one that calls world.after
    24, a cart with a least screen 34; a cart that uses nothing level 2 added is published at 1, so a level-1
    console lists it."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import web_pack
    seeds = os.path.join(ROOT, "system_carts")
    levels = {}
    for d in sorted(os.listdir(seeds)):
        with open(os.path.join(seeds, d, "manifest.json"), encoding="utf-8") as f:
            levels[d] = api_level.cart_level(os.path.join(seeds, d), json.load(f))
    assert levels.pop("moybyte.moybyte_island.moy") == 7
    assert levels.pop("moybyte.harpoon_pop.moy") == 24
    assert {levels.pop("moybyte.%s.moy" % n) for n in ("emerald_gorge", "firefly_meadow", "harbour_town",
                                                          "the_hour_town")} == {34}
    world = {d for d, n in levels.items() if n == 21}
    assert world >= {"moybyte.star_catcher.moy", "moybyte.coin_quest.moy", "moybyte.moys_jump.moy"}
    assert {n for d, n in levels.items() if d not in world} == {1}, levels
    (tmp_path / web_pack.LICENCE_NAME).write_text("licence")
    for d, level in (("moybyte.moybyte_island.moy", 7), ("moybyte.two_paddles.moy", 1)):
        assert web_pack.seed_entry(os.path.join(seeds, d), str(tmp_path))["moybyte"]["api"] == level
