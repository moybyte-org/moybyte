"""The manifest's `input` list of a cart made of blocks: what its blocks read,
written with its code (moy_carts.follow_blocks), so the touch controls know
which game has buttons to press (runtime/shell/touch_pad.py)."""

import json
from pathlib import Path

import pytest

from runtime import host_app
from runtime.editors import blocks as B
from runtime.editors.blocks_catalog import CATALOG, CAT_INPUT

ROOT = Path(__file__).resolve().parent.parent
store = host_app.moy_carts
WHO = {"btn": "buttons", "btnp": "buttons", "on_key": "buttons",
       "touched": "touch", "touch_x": "touch", "touch_y": "touch", "on_tap": "touch"}


def walked(prog):
    """What the program's own tree says it reads."""
    got = set()
    B.walk_tree(B.all_roots(prog), lambda n: got.add(WHO.get(n.get("t"))))
    return got - {None}


def reading(*kinds):
    """A program whose blocks read `kinds`."""
    prog = {"scripts": [B.make_block("on_draw", children=[B.make_block("draw_scene")])],
            "objects": [{"tag": "hero", "scripts": []}]}
    for k in kinds:
        if k == "on_key":
            prog["scripts"].append(B.make_block("on_key", children=[B.make_block("cls")]))
        elif k == "on_tap":
            prog["objects"][0]["scripts"].append(B.make_block("on_tap", children=[B.make_block("cls")]))
        else:
            prog["scripts"].append(B.make_block(
                "on_update", children=[B.make_block("if", {"cond": {"t": k, "p": {}}},
                                                    children=[B.make_block("cls")])]))
    return prog


def test_the_table_names_every_block_that_reads_input():
    for k, b in CATALOG.items():
        code = b.get("expr") or ""
        if b["category"] == CAT_INPUT and ("btn" in code or "touch" in code):
            assert k in WHO, k
    assert not [k for k in CATALOG if k.startswith("on_") and ("tap" in k or "key" in k) and k not in WHO]


@pytest.mark.parametrize("kinds", [(), *[(k,) for k in WHO], ("btn", "touched"), ("on_key", "on_tap")])
def test_the_code_says_what_the_blocks_read(kinds):
    prog = reading(*kinds)
    want = {WHO[k] for k in kinds}
    assert walked(prog) == want
    assert set(B.inputs_of(B.compile_blocks(prog))) == want


@pytest.mark.parametrize("path", sorted(ROOT.glob("system_carts/*.moy/blocks.json")),
                         ids=lambda p: p.parent.name)
def test_the_seeds_made_of_blocks_list_what_they_read(path):
    man = json.loads((path.parent / "manifest.json").read_text())
    src = (path.parent / "main.py").read_text()
    assert set(man["input"]) == set(B.inputs_of(src)) == walked(json.loads(path.read_text()))


def _new(tmp_path, **more):
    carts = str(tmp_path / "carts")
    store.ensure_dirs(carts)
    return store.create("Mine", carts, src="", type="game", **more)


def _listed(path):
    return json.loads((Path(path) / "manifest.json").read_text()).get("input")


def test_each_save_writes_the_list_and_a_load_has_it(tmp_path):
    cart = _new(tmp_path)
    path = cart["path"]
    for kinds, want in ((("btn",), ("buttons",)), (("btn", "touched"), ("buttons", "touch")),
                        (("on_tap",), ("touch",)), ((), None), (("on_key",), ("buttons",))):
        assert store.save_blocks(cart, reading(*kinds)) == (store.SAVE_OK, "")
        assert cart["input"] == want == store.load(path)["input"]
        assert _listed(path) == (list(want) if want else None)
        held = dict(cart, input="stale")
        store.load(path, True, held)
        assert held["input"] == want, "the shelf's entry reads it again"


def test_the_list_keeps_what_the_blocks_cannot_say(tmp_path):
    cart = _new(tmp_path)
    man = Path(cart["path"]) / "manifest.json"
    man.write_text(json.dumps(dict(json.loads(man.read_text()), input=["keyboard"])))
    cart = store.load(cart["path"])
    assert store.save_blocks(cart, reading("btn")) == (store.SAVE_OK, "")
    assert _listed(cart["path"]) == ["buttons", "keyboard"]


def test_a_save_that_changes_nothing_it_reads_writes_no_manifest(tmp_path):
    cart = _new(tmp_path)
    store.save_blocks(cart, reading("btn"))
    man = Path(cart["path"]) / "manifest.json"
    man.write_text(man.read_text() + "\n")
    was = man.read_bytes()
    assert store.save_blocks(cart, reading("btnp")) == (store.SAVE_OK, "")
    assert man.read_bytes() == was


def test_hand_written_code_keeps_its_owner_s_list(tmp_path):
    cart = _new(tmp_path)
    store.save_blocks(cart, reading("btn"))
    cart["graduated"] = True
    store.follow_blocks(cart, "def _update():\n    touch()\n")
    assert cart["input"] == ("buttons",) and _listed(cart["path"]) == ["buttons"]


def test_undo_takes_buttons_out_again_and_redo_puts_them_back(tmp_path):
    cart = _new(tmp_path)
    assert store.save_blocks(cart, reading("touched")) == (store.SAVE_OK, "")
    path = cart["path"]
    ws = host_app.build_workstation(str(Path(path).parent))
    ws.launcher.items = [next(c for c in ws.carts.all if c.get("path") == path)]
    ws.launcher.sel = 0
    ws.open_in_editor()
    ws.text.open_blocks()
    ws.frame(1 / 30)

    def says(want):
        ws.run.project.finish_code()
        for _ in range(200):
            ws.frame(1 / 30)
        assert ws.cart["input"] == want and _listed(path) == list(want)
        assert ws.tpad.buttons() is ("buttons" in want)
    says(("touch",))
    be = ws.block_ui.blocks_ed
    be.program["scripts"] += reading("btn")["scripts"][1:]
    assert ws.block_ui.save_blocks() is True, ws.block_ui.blk_status
    says(("buttons", "touch"))
    assert ws.history.undo() is True
    says(("touch",))
    assert ws.history.redo() is True
    says(("buttons", "touch"))
