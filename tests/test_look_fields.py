"""What a look's own fields change on a page (docs/media/look_2026-10/THEMES.md):
cells ruled apart, capitals; and the words of a large group
that go with them: a slot, a chip, a light line, a cell's picture."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir, "tools"))
import look_shots  # noqa: E402
from ws_helpers import no_unlock_banner, open_cart, quiesce  # noqa: E402

APP = '''ui.app("Fig", { icon = "calc" })
local s = ui.state { pic = ui.IMAGE }
ui.hook("opened", function()
  ui.pictures.put("sky", { data = "MSHP\\1" .. string.char(40, 90, 200) .. string.pack("<BBBBBBi2BBB", 0, 0, 0, 255, 1, 0, 0, 40, 90, 200) })
  s.pic = ui.image.own("sky")
end)
ui.action("shut", "Close", function() end)
ui.page("p", function()
  ui.split({ dir = "row", sizes = { "1*", "1*" }, gap = 8, pad = 8 }, function()
    ui.group("", { size = "large", %s }, function() %s end)
    ui.group("", { look = "card", size = "large" }, function() end)
  end)
  --over
end)
'''
LEFT = (30, 60, 300, 440)


def _page(tmp_path, props, body, over="", **look):
    ws = _open(tmp_path, (APP % (props, body)).replace("--over", over), **look)[0]
    return look_shots._image(ws).convert("RGB")


def _open(tmp_path, app, size=(640, 480), fs=2, desk=False, **look):
    from runtime import chrome, host_app, moy_ui
    root = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(root))
    d = root / "fig.moy"
    os.makedirs(d)
    (d / "main.lua").write_text(app)
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Fig", "runtime": "lua", "main": "main.lua", "sources": ["main.lua"],
        "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}))
    ws = no_unlock_banner(host_app.build_workstation(str(root), sys_size=size, font_scale=fs, windowed=desk,
                                                      **({"panel_diagonal_in": 10.1} if desk else {})))
    rc, notes = moy_ui.theme_install(json.dumps(
        {"format": 2, "name": "figlook", "inherits": "moy", "look": dict({"fam": "inter"}, **look)}).encode())
    assert (rc, notes) == (0, 0)
    chrome.forget_themes()
    ws.look.set_theme("figlook", persist=False, variant="light")
    drv = host_app.ConsoleDriver(ws)
    quiesce(ws)
    if desk:
        ws.wm.enter_console()
    open_cart(ws, "Fig")
    for _ in range(10):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    return ws, drv


def _ink(im, box=LEFT):
    """How dark the box is, over its ground."""
    px = im.convert("L").crop(box)
    ground = max(px.getcolors(1 << 16))[1]
    return sum(max(0, ground - v) * n for n, v in px.getcolors(1 << 16))


def test_a_tag_and_a_key_are_in_capitals_where_the_look_has_them(tmp_path):
    body = 'ui.label("%s", { tag = true })'
    low, asked, caps = (_page(tmp_path / n, 'look = "open"', body % t, caps=c).crop(LEFT).tobytes()
                        for n, t, c in (("a", "Kitchen é", False), ("b", "Kitchen é", True), ("c", "KITCHEN É", False)))
    assert asked == caps != low


def test_a_light_line_has_less_ink_than_the_same_words(tmp_path):
    plain = _ink(_page(tmp_path / "a", 'look = "open"', 'ui.label("Saturday")'))
    light = _ink(_page(tmp_path / "b", 'look = "open"', 'ui.label("Saturday", { look = "light" })'))
    assert 0.5 * plain < light < 0.9 * plain


def test_a_chip_is_a_ring_round_its_words(tmp_path):
    bare = _page(tmp_path / "a", 'look = "open"', 'ui.label("Away")')
    chip = _page(tmp_path / "b", 'look = "open"', 'ui.label("Away", { look = "chip" })')
    assert _ink(chip) > _ink(bare) * 1.15


def test_a_slot_is_a_dashed_outline_and_no_plate(tmp_path):
    slot, bare = (_page(tmp_path / w, 'look = "%s"' % w, "").convert("L") for w in ("slot", "open"))
    row = [min(slot.getpixel((x, y)) for y in range(190, 230)) for x in range(4, 60)]
    ground = bare.getpixel((150, 200))
    assert slot.getpixel((150, 200)) == ground and min(row) < ground - 20
    x = 4 + row.index(min(row))
    side = [slot.getpixel((x, y)) < ground - 20 for y in range(100, 400)]
    assert 0.3 < sum(side) / len(side) < 0.8 and sum(a != b for a, b in zip(side, side[1:])) > 8


def test_a_cells_picture_lies_under_it_and_no_look_dims_it(tmp_path):
    im = _page(tmp_path, 'look = "open", image = "pic"', 'ui.label("Out")', picture_dim=0.5)
    r, g, b = im.getpixel((150, 300))
    assert abs(r - 40) < 10 and abs(g - 90) < 10 and abs(b - 200) < 10
    assert _ink(im) > 1000


def test_a_look_of_rules_has_no_plate_and_a_line_between_cells(tmp_path):
    plates, rules = (_page(tmp_path / c, 'look = "card"', "", cards=c).convert("L") for c in ("plates", "rules"))
    y = 250
    mid = [rules.getpixel((x, y)) for x in range(300, 340)]
    assert len({rules.getpixel((x, y)) for x in (100, 200, 450, 550)}) == 1
    assert min(mid) < rules.getpixel((100, y)) - 8 and sum(v == min(mid) for v in mid) <= 3
    assert plates.tobytes() != rules.tobytes()


def test_a_looks_large_dialog_is_drawn_as_a_large_group(tmp_path):
    """Its title and its button from the outlines, a step up and with no row of doubled pixels; the
    look that says nothing keeps its dialog."""
    over = 'ui.dialog("Beside Rooms", { buttons = { "shut" } }, function() ui.label("Music") end)'
    box = (60, 60, 580, 440)
    plain, asked, large = (_page(tmp_path / n, 'look = "open"', "", over, **look).crop(box)
                           for n, look in (("a", {}), ("b", {"dialogs": "plain"}), ("c", {"dialogs": "large"})))

    def pairs(im):
        """Rows of ink that the next row repeats, of the rows with ink: letters drawn twice their size."""
        px = im.convert("L")
        rows = [px.crop((0, y, px.width, y + 1)).tobytes() for y in range(px.height)]
        inked = [i for i in range(0, len(rows) - 1) if len(set(rows[i])) > 4]
        return sum(rows[i] == rows[i + 1] for i in inked) / len(inked)
    assert plain.tobytes() == asked.tobytes() != large.tobytes()
    assert pairs(large) < 0.7 * pairs(plain)


def test_large_words_are_in_the_family_of_the_looks_figures(tmp_path):
    """A sentence with figures in it, one face for both: its figures are those the figures alone have."""
    def shot(name, text, figures):
        return _page(tmp_path / name, 'look = "open"', 'ui.label("%s", { face = "display", scale = 4 })' % text,
                     figures=figures).crop(LEFT)
    mixed = {f: shot("m" + f[0], "Whisk 200", f) for f in ("atkinson", "inter")}
    assert mixed["atkinson"].tobytes() != mixed["inter"].tobytes()
    odd = shot("o", "Whisk \u010d", "inter")          # a letter the family's face draws as nothing
    assert odd.getextrema() != ((255, 255),) * 3


def test_a_heading_is_in_capitals_where_the_look_has_them(tmp_path):
    """A group's title, and what a list's `group=` says over its rows and a cards list's over its cards."""
    state = 'ui.state { pic = ui.IMAGE, it = ui.model { key = "id", id = "", part = "" } }'
    fill = 'ui.action("pick", "Pick", function(row) end, { takes = "row" })\nui.hook("opened", function()\n  s.it:set({ { id = "a", part = "%s" } })'
    bodies = ('ui.group("%s", {}, function() ui.label("x") end)',
              'ui.rows("it", { group = "{.part}" }, function() ui.label("{.id}") end)  -- %s',
              'ui.cards("it", { group = "{.part}", cols = 2 }, function() ui.card("pick", { label = "{.id}" }) end)  -- %s')
    global APP
    was = APP
    try:
        for i, body in enumerate(bodies):
            shots = []
            for n, (word, caps) in enumerate((("Games", False), ("Games", True), ("GAMES", False))):
                APP = was.replace("ui.state { pic = ui.IMAGE }", state) \
                    .replace('ui.hook("opened", function()', fill.replace("%s", word))
                shots.append(_page(tmp_path / ("%d%d" % (i, n)), 'look = "open"', body % word + "\n", caps=caps)
                             .crop(LEFT).tobytes())
            assert shots[1] == shots[2] != shots[0], body
    finally:
        APP = was


def test_a_look_s_private_fields_are_in_no_document():
    """style.json's `private`: fields one installable cart's looks set, which THEMES.md promises to no
    theme, so they may still change."""
    import json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "native", "moy_ui", "style.json"), encoding="utf-8") as f:
        look = json.load(f)["theme"]["look"]
    with open(os.path.join(root, "docs", "media", "look_2026-10", "THEMES.md"), encoding="utf-8") as f:
        rows = [r.split("|")[2] for r in f if r.startswith("| ")]
    assert look["private"]
    assert not [p for p in look["private"] for r in rows if "`%s`" % p in r]


def test_a_look_with_square_keys_has_square_corners_and_hairlines():
    from runtime import ui_draw
    try:
        for theme, corner, rim in (("moy", 10, 4), ("printed", 1, 2)):
            ui_draw.use_depth(theme, True)
            assert (ui_draw.corner(10), ui_draw.rim(4)) == (corner, rim)
        assert (ui_draw.corner(0), ui_draw.rim(1)) == (0, 1)
    finally:
        ui_draw.use_depth("moy", False)


def test_the_terminals_typed_line_reads_on_a_light_ground(tmp_path):
    """The shell types in the palette's blue: that blue on a dark ground, a darker shade of it on a
    light one (style.json's theme.code contrast)."""
    from runtime import host_app, moy_ui
    ws = no_unlock_banner(host_app.build_workstation(str(tmp_path / "carts"), sys_size=(640, 480), font_scale=2))
    drv = host_app.ConsoleDriver(ws)
    quiesce(ws)
    app = ws.app("terminal")
    ws.spine.open_app(app)
    blue = moy_ui.theme_rgb(12)[0]
    seen = {}
    for mode in ("dark", "light"):
        ws.look.set_theme("moy", persist=False, variant=mode)
        app.face.set_line("ls MMMM")
        app._damage.all()
        for _ in range(4):
            ws.mark_dirty()
            drv.frame(1 / 30)
        im = look_shots._image(ws).convert("RGB")
        seen[mode] = [c for n, c in im.getcolors(1 << 20) if n > 20 and c[2] > c[0] + 90 and c[1] > c[0] + 40]
    r, g, b = (blue >> 11) * 255 // 31, (blue >> 5 & 63) * 255 // 63, (blue & 31) * 255 // 31
    near = {m: any(abs(c[0] - r) + abs(c[1] - g) + abs(c[2] - b) < 24 for c in cs) for m, cs in seen.items()}
    assert near == {"dark": True, "light": False} and seen["light"], seen


ASK = '''ui.app("Fig", { icon = "calc" })
local s = ui.state { open = true }
ui.action("yes", "Install", function() end)
ui.action("no", "Keep", function() end)
ui.page("p", function()
  ui.label("Under it")
  ui.dialog("Install it?", { shown = "open", buttons = { "no", "yes" } }, function()
    ui.label("It can talk.")
  end)
end)
'''


def test_the_hint_strip_names_the_button_enter_presses(tmp_path):
    ws, drv = _open(tmp_path, ASK, size=(320, 240), fs=1)

    def strip():
        for _ in range(3):
            ws.mark_dirty()
            drv.frame(1 / 30)
        return look_shots._image(ws).crop((0, 218, 90, 240)).tobytes()
    seen = [strip()]
    for key in ("right", "left"):
        drv.press(key)
        seen.append(strip())
    assert seen[0] == seen[2] != seen[1]


def test_a_rule_between_cells_stands_still(tmp_path):
    """A frame drawn again reaches no further than the one before."""
    app = (APP % ('look = "open"', 'ui.label("A")')).replace("--over", "")
    ws, drv = _open(tmp_path, app, cards="rules")
    first = look_shots._image(ws).tobytes()
    for _ in range(12):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert look_shots._image(ws).tobytes() == first
