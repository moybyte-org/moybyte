"""Stage 8 (docs/history/shell_ux_technical_plan_v1.md Section 3): blocks<->code
GRADUATION -- the MakeCode model with an honest one-way door (spec Section 8).

This module has three layers, matching the three implementation commits:

  1. the NORMALIZATION primitives in runtime/editors/blocks.py (the fuzzy heart -- what
     counts as a cosmetic vs a diverging edit),
  2. the STORE layer in runtime/carts/moy_carts.py (the stored `graduated` manifest
     fact + the journal `grad` rider that un-graduates on undo),
  3. the console WIRING (a code commit graduates a block cart; the blocks tab goes
     read-only + celebrates; an undo past the graduating commit restores both the
     source AND graduated:false).

The full §8 edge-case matrix lives across `test_normalization_matrix` and the
end-to-end `test_*` below.
"""

from pathlib import Path
from ws_helpers import shelf, select_on_home  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

import pytest  # noqa: E402
from runtime import host_app  # noqa: E402
from runtime import blocks  # noqa: E402
from runtime import moy_carts  # noqa: E402


# ----------------------------------------------------------------------------
# Layer 1: the normalization / round-trip oracle (blocks.py)
# ----------------------------------------------------------------------------

def _block_program():
    """A small but non-trivial block program: a variable + a draw that uses it, so
    the generated source has decls, a lifecycle fn, and real statements to diff."""
    return {
        "vars": ["score"],
        "scripts": [
            blocks.make_block("on_draw", children=[
                blocks.make_block("cls", {"color": "black"}),
                blocks.make_block("set_var", {"var": "score", "value": 7}),
            ]),
        ],
    }


def test_generated_source_roundtrips_with_itself():
    prog = _block_program()
    src = blocks.compile_blocks(prog)
    assert blocks.source_roundtrips(prog, src) is True


def test_inline_comment_scan_respects_strings():
    # a `#` inside a string literal is NOT a comment (must not be cut)
    assert blocks._strip_inline_comment('print("a # b")') == 'print("a # b")'
    assert blocks._strip_inline_comment("x = 1  # note") == "x = 1  "
    assert blocks._strip_inline_comment("# whole line") == ""
    assert blocks._strip_inline_comment("y = '\\''  # esc") == "y = '\\''  "


def test_normalization_matrix():
    """The §8 cosmetic-vs-divergent line, pinned. Each case is (label, mutate) ->
    whether the mutated source should still ROUND-TRIP (True = stays blockifiable)."""
    prog = _block_program()
    base = blocks.compile_blocks(prog)

    # --- cosmetic edits: must STILL round-trip (do NOT graduate) ---
    # trailing whitespace
    assert blocks.source_roundtrips(prog, base.replace("\n", "   \n"))
    # extra blank lines sprinkled in
    assert blocks.source_roundtrips(prog, base.replace("\n", "\n\n"))
    # a kid comment the generator would never emit (full line)
    assert blocks.source_roundtrips(prog, "# my own note\n" + base)
    # the BLOCK_MARKER deleted (content-based, not marker-based): still round-trips
    without_marker = "\n".join(base.split("\n")[1:])
    assert blocks.source_roundtrips(prog, without_marker)
    # an inline comment appended to a real line
    assert blocks.source_roundtrips(prog, base.replace("score = 7", "score = 7  # seven"))

    # --- divergent edits: must NOT round-trip (SHOULD graduate) ---
    # a changed literal (real semantic edit)
    assert not blocks.source_roundtrips(prog, base.replace("score = 7", "score = 999"))
    # a new statement blocks don't express
    assert not blocks.source_roundtrips(prog, base + "\nimport math\n")
    # a re-indent IS structural -> graduate
    assert not blocks.source_roundtrips(prog, base.replace("    score = 7", "        score = 7"))


def test_corrupt_program_never_graduates():
    # a tree that won't compile is treated as STILL round-tripping (conservative:
    # a transient compile error must never lock a kid out of blocks)
    bad = {"scripts": [{"t": "not_a_real_block"}]}
    assert blocks.source_roundtrips(bad, "anything at all") is True


# ----------------------------------------------------------------------------
# Layer 2: the stored graduated fact + journal rider (moy_carts.py)
# ----------------------------------------------------------------------------

def test_load_reads_graduated_flag(tmp_path):
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("Grad", root, src="def _draw():\n    cls(1)\n")
    assert cart["graduated"] is False           # default: not graduated
    # flip it in the manifest and reload
    assert moy_carts.set_graduated(cart, True) is True
    assert cart["graduated"] is True            # the cart dict is synced in place
    reloaded = moy_carts.load(cart["path"])
    assert reloaded["graduated"] is True
    # the other manifest fields survive the flag write
    assert reloaded["title"] == "Grad"
    assert reloaded["src"] == "def _draw():\n    cls(1)\n"


def test_set_graduated_idempotent_and_reversible(tmp_path):
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("Grad2", root, src="def _draw():\n    cls(1)\n")
    assert moy_carts.set_graduated(cart, True) is True
    assert moy_carts.set_graduated(cart, True) is False    # idempotent: no rewrite
    assert moy_carts.load(cart["path"])["graduated"] is True
    assert moy_carts.set_graduated(cart, False) is True    # the journal back-door
    assert moy_carts.load(cart["path"])["graduated"] is False


def test_journal_grad_rider_flips_manifest_on_append_and_walk(tmp_path):
    # A main.py journal entry carries a `grad` rider; the append flips the manifest,
    # and undo/redo re-apply it so graduated rides the same one-way door as the source.
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("J", root, src="v1\n")
    path = cart["path"]
    moy_carts.journal_append(path, "main.py", "v1\n", grad=0)   # baseline, grad=0
    assert moy_carts.load(path)["graduated"] is False
    moy_carts.journal_append(path, "main.py", "v2\n", grad=1)   # graduating, grad=1
    assert moy_carts.load(path)["graduated"] is True            # the append flipped it
    # undo: source back to v1 AND graduated back to false
    assert moy_carts.journal_undo(path)["files"] == ["main.py"]
    assert (Path(path) / "main.py").read_text() == "v1\n"
    assert moy_carts.load(path)["graduated"] is False
    # redo: source to v2 AND graduated back to true
    assert moy_carts.journal_redo(path)["files"] == ["main.py"]
    assert (Path(path) / "main.py").read_text() == "v2\n"
    assert moy_carts.load(path)["graduated"] is True


def test_journal_entry_without_grad_leaves_flag_untouched(tmp_path):
    # a plain (non-main.py / pre-Stage-8) entry has no grad rider -> undo/redo never
    # guess at the graduated flag (they leave whatever the manifest holds).
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("K", root, src="a\n")
    path = cart["path"]
    moy_carts.set_graduated(cart, True)
    moy_carts.journal_append(path, "main.py", "a\n")            # no grad rider
    moy_carts.journal_append(path, "main.py", "b\n")            # no grad rider
    assert moy_carts.journal_undo(path)["files"] == ["main.py"]
    assert moy_carts.load(path)["graduated"] is True            # untouched


# ----------------------------------------------------------------------------
# Layer 3: the console WIRING -- a code commit graduates a block cart, and an
# undo past the graduating commit un-graduates it (the full §8 edge matrix,
# driven through the real Workstation).
# ----------------------------------------------------------------------------

def _select(ws, title):
    if select_on_home(ws, title) is not None:
        return


def _block_cart(tmp_path, title="Grad Cart"):
    """A workstation open on a genuine block-authored cart: blocks.json + a
    round-tripping main.py both on disk (a real program saved through the store),
    reopened so ws.cart['blocks'] is loaded."""
    from runtime import host_app
    root = str(tmp_path / "carts")
    ws = host_app.build_workstation(root)
    cart = moy_carts.create(title, root, type="game")
    prog = {
        "vars": ["score"],
        "scripts": [
            blocks.make_block("on_draw", children=[
                blocks.make_block("cls", {"color": "black"}),
                blocks.make_block("set_var", {"var": "score", "value": 7}),
            ]),
        ],
    }
    status, _ = moy_carts.save_blocks(cart, prog)
    assert status == moy_carts.SAVE_OK
    ws.launcher.items = shelf(root)
    _select(ws, title)
    ws.open()
    assert ws.cart["blocks"] is not None
    return ws, root


def _commit_code(ws, text):
    """Drive a code-tab commit (the graduation trigger point) end to end."""
    ws.text.set_menu_view("code")
    ws.screen = "menu"
    ws.editor.set_text(text)
    return ws.saves.save_code()


def test_template_block_cart_does_not_graduate(tmp_path):
    """§8 template-only: a block cart whose main.py is the untouched generated source
    stays blockifiable -- committing it does NOT graduate."""
    ws, _ = _block_cart(tmp_path)
    gen = ws.cart["src"]
    assert _commit_code(ws, gen) is True
    assert not ws.cart.get("graduated")
    assert moy_carts.load(ws.cart["path"])["graduated"] is False


def test_code_edit_past_vocabulary_graduates(tmp_path):
    """§8 marker kept + code hand-edited past the vocabulary -> GRADUATES (content-
    based: the BLOCK_MARKER line is left intact, yet the divergence is detected)."""
    ws, _ = _block_cart(tmp_path)
    diverged = ws.cart["src"].replace("score = 7", "score = 999")
    assert "Made with Moybyte blocks" in diverged            # marker deliberately kept
    assert _commit_code(ws, diverged) is True
    assert ws.cart["graduated"] is True                      # RAM synced immediately
    assert moy_carts.load(ws.cart["path"])["graduated"] is True   # persisted
    # blocks.json is left FROZEN as the read-only render source (not deleted)
    assert moy_carts.load(ws.cart["path"])["blocks"] is not None


def test_cosmetic_then_reverted_never_graduates(tmp_path):
    """§8 cosmetic-only edit AND code-edited-then-reverted-byte-identical: neither
    graduates (aggressive normalization eats the cosmetics; a revert round-trips)."""
    ws, _ = _block_cart(tmp_path)
    gen = ws.cart["src"]
    cosmetic = gen.replace("\n\n", "\n\n\n", 1) + "# a comment the generator would not emit\n"
    assert _commit_code(ws, cosmetic) is True
    assert not ws.cart.get("graduated")
    # hand-revert to byte-identical generated source: still no graduation
    assert _commit_code(ws, gen) is True
    assert not ws.cart.get("graduated")
    assert moy_carts.load(ws.cart["path"])["graduated"] is False


def test_code_only_cart_never_graduates(tmp_path):
    """§8 a code-only cart (never had blocks) never 'graduates' -- it has no block
    program; today's protected mode, not a one-way door."""
    from runtime import host_app
    root = str(tmp_path / "carts")
    ws = host_app.build_workstation(root)
    cart = moy_carts.create("Plain", root, src="def _draw():\n    cls(1)\n")
    ws.launcher.items = shelf(root)
    _select(ws, "Plain")
    ws.open()
    assert ws.cart["blocks"] is None
    assert _commit_code(ws, "def _draw():\n    cls(2)  # edited freely\n") is True
    assert not ws.cart.get("graduated")
    assert moy_carts.load(cart["path"])["graduated"] is False


def test_undo_past_graduation_restores_source_and_flag(tmp_path):
    """§8 undo past a graduating commit -> source AND graduated:false BOTH restored;
    redo re-graduates (the one honest back-door, riding the Stage-7 journal)."""
    ws, _ = _block_cart(tmp_path)
    path = ws.cart["path"]
    diverged = ws.cart["src"].replace("score = 7", "score = 999")
    assert _commit_code(ws, diverged) is True
    assert ws.cart["graduated"] is True
    assert "score = 999" in (Path(path) / "main.py").read_text()

    # undo the graduating commit: source falls back to the block-generated baseline
    # AND graduated flips false, in ONE step
    assert ws.history.undo() is True
    restored = (Path(path) / "main.py").read_text()
    assert "score = 999" not in restored and "score = 7" in restored
    assert ws.cart["graduated"] is False
    assert moy_carts.load(path)["graduated"] is False

    # redo re-applies the divergence AND re-graduates
    assert ws.history.redo() is True
    assert "score = 999" in (Path(path) / "main.py").read_text()
    assert ws.cart["graduated"] is True
    assert moy_carts.load(path)["graduated"] is True


# ----------------------------------------------------------------------------
# Layer 4: the Blocks tab renders a graduated cart read-only + celebrates.
# ----------------------------------------------------------------------------

def _graduate(ws):
    diverged = ws.cart["src"].replace("score = 7", "score = 999")
    assert _commit_code(ws, diverged) is True
    assert ws.cart["graduated"] is True
    return diverged


def test_graduated_blocks_tab_is_read_only_and_celebrates(tmp_path):
    """§8 on graduation: the Blocks tab still opens on the FROZEN program (the read-
    only render source), refuses SAVE (won't overwrite the diverged main.py), and
    renders the celebration banner without error."""
    ws, _ = _block_cart(tmp_path)
    _graduate(ws)
    ws.text.open_blocks()
    assert ws.menu_view == "blocks"
    assert ws.block_ui.blk_graduated is True
    assert ws.block_ui.blocks_ed is not None            # frozen program still renders
    # SAVE refuses -- the one-way door
    assert ws.block_ui.save_blocks() is False
    assert ws.block_ui.blk_status == "LEVELED UP TO CODE"
    # the diverged main.py is untouched by the refused save
    assert "score = 999" in (Path(ws.cart["path"]) / "main.py").read_text()
    # renders cleanly (the celebration banner draws)
    for _ in range(2):
        ws.frame(1 / 30)
    assert ws.cart_error is None


def test_graduated_graduate_button_opens_diverged_code(tmp_path):
    """§8 the CODE rung on a graduated cart opens the kid's DIVERGED source (never
    recompiles the frozen blocks over it)."""
    ws, _ = _block_cart(tmp_path)
    _graduate(ws)
    ws.text.open_blocks()
    assert ws.block_ui.blk_graduated is True
    ws.block_ui.graduate_to_code()
    assert ws.menu_view == "code" and ws.editor is not None
    assert "score = 999" in ws.editor.text()            # the kid's code, not a re-gen


def test_non_graduated_block_cart_stays_editable(tmp_path):
    """Regression: a block cart that has NOT graduated is neither protected nor
    graduated -- blocks stay fully editable + saveable (the round trip is intact)."""
    ws, _ = _block_cart(tmp_path)
    ws.text.open_blocks()
    assert ws.block_ui.blk_graduated is False
    assert ws.block_ui.blk_protect is False
    assert ws.block_ui.save_blocks() is True


# ----------------------------------------------------------------------------
# Layer 5: a main.py that is not today's compile of its blocks is never written
# on open. Code an older compiler made is the baseline a code commit is measured
# against; code changed outside the Editor graduates as the Editor opens it.
# ----------------------------------------------------------------------------

# What the compiler before the 2026-12 readable-code pass made of _old_prog().
_OLD_MADE = (
    "# Made with Moybyte blocks. Edit in the block editor (or graduate to code).\n"
    "\n"
    "score = 0\n"
    "\n"
    "\n"
    "def _draw():\n"
    "    global score\n"
    "    cls(col(\"black\"))\n"
    "    score = score + (1)\n")


def _old_prog():
    return {
        "vars": ["score"],
        "scripts": [
            blocks.make_block("on_draw", children=[
                blocks.make_block("cls", {"color": "black"}),
                blocks.make_block("change_var", {"var": "score", "value": 1}),
            ]),
        ],
    }


def _stale_cart(tmp_path, src=_OLD_MADE, graduated=False, record=False):
    """A Blocks cart whose main.py on disk is `src`, not today's compile of its
    blocks.json, opened in the Editor. `record` keeps the "made" digest
    save_blocks writes; without it blocks.json is as the older compiler left
    it, with no record."""
    import json
    from runtime import host_app
    root = str(tmp_path / "carts")
    ws = host_app.build_workstation(root)
    cart = moy_carts.create("Old Cart", root, type="game")
    assert moy_carts.save_blocks(cart, _old_prog())[0] == moy_carts.SAVE_OK
    folder = Path(cart["path"])
    if not record:
        prog = json.loads((folder / "blocks.json").read_text())
        del prog["made"]
        (folder / "blocks.json").write_text(json.dumps(prog))
    (folder / "main.py").write_text(src)
    if graduated:
        assert moy_carts.set_graduated(cart, True) is True
    ws.launcher.items = shelf(root)
    _select(ws, "Old Cart")
    ws.open_in_editor()
    assert ws.cart["path"] == cart["path"]
    return ws


def test_save_blocks_records_the_code_it_made(tmp_path):
    import json
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("Rec", root, type="game")
    assert moy_carts.save_blocks(cart, _old_prog())[0] == moy_carts.SAVE_OK
    rec = json.loads((Path(cart["path"]) / "blocks.json").read_text())
    made = (Path(cart["path"]) / "main.py").read_text()
    assert rec["made"] == blocks.made_digest(made)
    assert rec["made"] == blocks.made_digest(made + "# a note\n")


def test_the_power_gone_between_the_blocks_and_their_code_keeps_the_blocks(tmp_path, monkeypatch):
    """blocks.json written and main.py not: the cart opens in Blocks on the edit, its code made
    again; it is no change made outside the Editor."""
    import json
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("Old Cart", root, type="game")
    assert moy_carts.save_blocks(cart, _old_prog())[0] == moy_carts.SAVE_OK
    more = _old_prog()
    more["vars"] = more["vars"] + ["lives"]
    write = moy_carts._write_atomic

    def cut(path, *a):
        if path.endswith("/main.py"):
            raise KeyboardInterrupt
        return write(path, *a)
    with monkeypatch.context() as m:
        m.setattr(moy_carts, "_write_atomic", cut)
        with pytest.raises(KeyboardInterrupt):
            moy_carts.save_blocks(cart, more)
    main = Path(cart["path"]) / "main.py"
    assert not blocks.source_roundtrips(more, main.read_text())
    ws = host_app.build_workstation(root)
    ws.launcher.items = shelf(root)
    _select(ws, "Old Cart")
    ws.open_in_editor()
    assert ws.menu_view == "blocks" and not moy_carts.load(cart["path"])["graduated"]
    assert main.read_text() == blocks.compile_blocks(more)
    rec = json.loads((Path(cart["path"]) / "blocks.json").read_text())
    assert rec["vars"] == more["vars"]


@pytest.mark.parametrize("edit", ["# my note\n", "print(1)\n"])
def test_code_changed_by_hand_from_the_code_a_save_replaced_graduates(tmp_path, edit):
    """Only the replaced code to the letter is an unfinished save."""
    root = str(tmp_path / "carts")
    moy_carts.ensure_dirs(root)
    cart = moy_carts.create("Old Cart", root, type="game")
    assert moy_carts.save_blocks(cart, _old_prog())[0] == moy_carts.SAVE_OK
    mine = cart["src"] + edit
    more = _old_prog()
    more["vars"] = more["vars"] + ["lives"]
    assert moy_carts.save_blocks(cart, more)[0] == moy_carts.SAVE_OK
    main = Path(cart["path"]) / "main.py"
    main.write_text(mine)
    ws = host_app.build_workstation(root)
    ws.launcher.items = shelf(root)
    _select(ws, "Old Cart")
    ws.open_in_editor()
    assert moy_carts.load(cart["path"])["graduated"] and main.read_text() == mine


def test_old_compiler_code_opens_untouched_and_stays_blocks(tmp_path):
    assert not blocks.source_roundtrips(_old_prog(), _OLD_MADE)
    ws = _stale_cart(tmp_path)
    main = Path(ws.cart["path"]) / "main.py"
    assert main.read_text() == _OLD_MADE and ws.cart["src"] == _OLD_MADE
    assert not ws.cart.get("graduated")
    assert moy_carts.load(ws.cart["path"])["graduated"] is False
    assert ws.menu_view == "blocks"
    # The next blocks edit makes main.py again, as it always does.
    assert ws.block_ui.save_blocks() is True
    assert main.read_text() == blocks.compile_blocks(_old_prog())


_MINE = "# hand written\ndef _draw():\n    cls(2)\n"
_OLDEST = _OLD_MADE + "mine = 1\n"


def _again(tmp_path):
    """The console of the next day, on the same cart."""
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.launcher.items = shelf(str(tmp_path / "carts"))
    _select(ws, "Old Cart")
    ws.open_in_editor()
    return ws


@pytest.mark.parametrize("src", [_MINE, _OLDEST], ids=["no mark", "changed under the mark"])
@pytest.mark.parametrize("later", [False, True], ids=["at once", "the next day"])
def test_code_beside_blocks_that_did_not_make_it_stays_until_they_change(tmp_path, src, later):
    """A cart that came with both and no word of who made the code: a look
    writes nothing, and what a changed block put over the code Undo takes back."""
    ws = _stale_cart(tmp_path, src=src)
    main = Path(ws.cart["path"]) / "main.py"
    ws.home.go_home()
    assert main.read_text() == src and not (main.parent / "journal").exists()
    ws = _again(tmp_path)
    ws.text.open_blocks()
    be = ws.block_ui.blocks_ed
    be.program["vars"].append("lives")
    be.dirty = True
    assert ws.block_ui.save_blocks() is True
    new = main.read_text()
    assert "lives" in new and blocks.is_block_authored_source(new)
    if later:
        ws.home.go_home()
        ws = _again(tmp_path)
        ws.text.open_blocks()
    assert ws.history.undo() is True                 # the block...
    assert "lives" not in ws.cart["blocks"]["vars"] and not ws.cart.get("graduated")
    assert ws.history.undo() is True                 # ...and what the blocks put over the code
    ws.home.go_home()
    assert main.read_text() == src
    ws = _again(tmp_path)
    assert ws.cart["graduated"] is True and ws.cart["src"] == src
    ws.text.open_blocks()
    assert ws.history.redo() is True and ws.history.redo() is True
    ws.home.go_home()
    assert main.read_text() == new


def test_a_restyle_of_old_code_stays_blocks_and_a_real_edit_graduates(tmp_path):
    ws = _stale_cart(tmp_path)
    path = ws.cart["path"]
    restyled = _OLD_MADE.replace("\n\n\n", "\n\n") + "# my note\n"
    assert _commit_code(ws, restyled) is True
    assert not ws.cart.get("graduated")
    mine = _OLD_MADE.replace("score + (1)", "score + (5)")
    assert _commit_code(ws, mine) is True
    assert ws.cart["graduated"] is True
    assert moy_carts.load(path)["graduated"] is True
    # Undo past the graduating commit gives back the code it opened with.
    assert ws.history.undo() is True
    assert "score + (5)" not in (Path(path) / "main.py").read_text()
    assert ws.cart["graduated"] is False


def test_code_changed_outside_survives_the_open_and_graduates(tmp_path):
    # An SSH-style write: the file changed with no Editor in between.
    made = blocks.compile_blocks(_old_prog())
    mine = made.replace("score += 1", "score += 2") + "print(score)\n"
    ws = _stale_cart(tmp_path, src=mine, record=True)
    path = ws.cart["path"]
    assert (Path(path) / "main.py").read_text() == mine
    assert ws.cart["src"] == mine
    assert ws.cart["graduated"] is True
    assert moy_carts.load(path)["graduated"] is True
    assert ws.menu_view == "code"
    ws.text.open_blocks()
    assert ws.block_ui.save_blocks() is False            # blocks never write over it
    assert (Path(path) / "main.py").read_text() == mine


def test_a_graduated_cart_is_left_as_it_is(tmp_path):
    mine = _OLD_MADE.replace("score + (1)", "score + (3)")
    ws = _stale_cart(tmp_path, src=mine, graduated=True)
    assert (Path(ws.cart["path"]) / "main.py").read_text() == mine
    assert ws.cart["src"] == mine and ws.cart["graduated"] is True
