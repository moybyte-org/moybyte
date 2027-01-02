"""A Blocks save on a board: the blocks go to the store's saver at once and
main.py follows, a few statements a frame (runtime/carts/moy_carts.py, THE CODE
FOLLOWS). The saver is held here as a card holds a board's
(moy_store_binding.py's _save_hold)."""
import json
import shutil
from pathlib import Path

import pytest

from runtime import blocks, host_app, moy_carts, moy_catalogue, moy_journal
from tests.test_full_store import _full
from tests.test_undo_everywhere import _block, _cart, _frames, _open


@pytest.fixture
def hold():
    fn = moy_journal._native._save_hold
    fn(True)
    yield fn
    fn(False)
    moy_journal.save_steps()


def _disk(ws):
    p = Path(_cart(ws)["path"])
    return json.loads((p / "blocks.json").read_text()), (p / "main.py").read_text()


def _saved(ws, color):
    """An edit and its idle save; what the blocks then say."""
    _block(color)(ws)
    ws.history._seal_active_local()
    ws.editor_app.save_current(finish=False)
    return _prog(ws)


def _prog(ws):
    return json.loads(json.dumps(moy_carts.program_of(ws.block_ui.blocks_ed.program)))


def _rested(ws, frames=2000):
    """Frames until main.py is made, as time passes; how many it took."""
    p = ws.run.project
    p.owed_ms -= 5000
    for n in range(frames):
        if not p.code_owed():
            return n
        ws.history.idle_tick()
    raise AssertionError("main.py was never made")


def test_an_edit_waits_for_no_file_and_no_compile(tmp_path, hold, monkeypatch):
    ws = _open(tmp_path, "blocks", "blocks")
    was = _disk(ws)
    monkeypatch.setattr(blocks, "compile_steps", None)
    prog = _saved(ws, "red")
    assert ws.run.project.saver_busy() and _disk(ws) == was
    _frames(ws, 5)
    assert ws.history.can_both() == (True, False)
    hold(False)
    on_card, code = _disk(ws)
    assert moy_carts.program_of(on_card) == prog and on_card["owed"] and code == was[1]
    _frames(ws)
    assert not ws.run.project.saver_busy() and not ws.block_ui.blocks_ed.dirty


def test_the_code_follows_a_few_statements_a_frame(tmp_path):
    ws = _open(tmp_path, "blocks", "blocks")
    prog = _saved(ws, "red")
    src = ws.cart["src"]
    ws.history.idle_tick()
    assert ws.run.project.code_owed() and ws.cart["src"] == src     # no rest yet
    from runtime import history_router
    history_router.CODE_FRAME_MS, ms = 0, history_router.CODE_FRAME_MS
    try:
        assert _rested(ws) > 100
    finally:
        history_router.CODE_FRAME_MS = ms
    on_card, code = _disk(ws)
    assert code == moy_carts.source_text(ws.cart) == blocks.compile_blocks(prog) != src
    assert "owed" not in on_card and on_card["made"] == blocks.made_digest(code)
    assert moy_carts.program_of(on_card) == prog


def test_the_code_is_no_string_till_it_is_asked_for(tmp_path, monkeypatch):
    """main.py is made in its pieces and written from a text outside Python's heap (moy_store.text_of): one
    long string would ask a heap of holes for a run, and collect in the middle of a step. A run, the Code tab
    and leaving have it as the string it is."""
    ws = _open(tmp_path, "blocks", "blocks")
    prog = _saved(ws, "red")
    did, real = [], ws.heap_spent
    monkeypatch.setattr(ws, "heap_spent", lambda *a: did.append(a) or real(*a))
    _rested(ws)
    from runtime import history_router
    assert did.count((history_router.HEAP_LAST,)) == 1          # before the last piece starts the saver
    cart, src = ws.cart, blocks.compile_blocks(prog)
    assert cart["src"] == _disk(ws)[1] == src
    asked, real_of = [], moy_carts.src_of
    monkeypatch.setattr(moy_carts, "src_of", lambda c: asked.append(c) or real_of(c))
    ws.run.project.world_owed = True
    ws.run.project.follow_world()
    assert not asked                                            # the manifest reads the text as it is
    ws.run.project.finish_code()
    assert asked == [cart] and cart["src"] == src


AWAY = r"""
def away(loop):
    import junior_rules, moy_carts, time
    ws = loop.ws
    out = {}

    def steps(n):
        for _ in range(n):
            loop.step()

    def held(cart):
        return sorted(k for k, v in cart.items() if type(v).__name__ == "Text")

    def edited(key):
        ws.junior_layer.junior.edit(junior_rules.add_rule, "", key)
        steps(20)
        t = time.ticks_ms()
        while (p.code_owed() or p.saver_busy()) and time.ticks_diff(time.ticks_ms(), t) < 30000:
            loop.step()
        return held(cart)

    def changed():
        # the folder's code put back from elsewhere, its compiled copy beside it
        with open(cart["path"] + "/main.py", "w") as f:
            f.write(CODE)
        with open(cart["path"] + "/main.mpy", "wb") as f:
            f.write(COPY)

    ws.open_in_editor([c for c in ws.carts.all if c["title"] == "Moy's Jump"][0])
    steps(120)
    p, cart = ws.run.project, ws.cart
    out["made"] = edited("press:b")
    changed()
    ws.carts.reload(cart)
    out["reload"] = [held(cart), cart["src"] is None, moy_carts.source_text(cart) == CODE]
    out["again"] = edited("press:x")
    ws.carts.reslim(cart)
    out["away"] = [held(cart), "src" in cart]
    changed()
    ws.carts.rehydrate(cart)
    out["back"] = [held(cart), cart["src"] is None, moy_carts.source_text(cart) == CODE]
    print("RESULT " + json.dumps(out))
"""


def test_a_cart_put_away_or_read_again_keeps_no_code_made_before(tmp_path):
    """The text an edit made is the cart's `src`, so what drops or sets `src` ends it: on the boards' model,
    for only there is it a moy_store.Text."""
    from tests.test_frame_alloc import ROOT, _run
    from tools.mpy_cart import trailer
    import shutil
    code = '"""Put back."""\nx = 1\n'
    copy = b"M\x06\x00\x1f" + trailer(code.encode())
    jump = "moybyte.moys_jump.moy"
    got, text = _run(tmp_path, entry="away", more="CODE = %r\nCOPY = %r\n" % (code, copy) + AWAY,
                     stage=lambda d: shutil.copytree(ROOT / "system_carts" / jump, d / "carts" / jump))
    assert got["made"] == got["again"] == ["src"], text             # the edit's code is such a text
    assert got["away"] == [[], False], text
    assert got["reload"] == got["back"] == [[], True, True], text


def test_no_piece_of_the_code_is_long(tmp_path):
    """The code comes in texts of a line or a function, and its pieces are whole Python by themselves."""
    for name in ("moys_jump", "catch_the_stars", "coin_quest"):
        path = Path(__file__).resolve().parent.parent / "system_carts" / ("moybyte.%s.moy" % name)
        prog = json.loads((path / "blocks.json").read_text())
        texts = blocks.whole(blocks.compile_steps(prog))
        src = blocks.compile_blocks(prog)
        assert "\n".join(texts) == src and max(len(t) for t in texts) < 1600, name
        made, out = blocks.Digest(), []
        for piece in blocks.pieces(texts):
            compile(piece, name, "exec")
            made.add(piece)
            out.append(piece)
        assert made.text() == blocks.made_digest(src) == blocks.made_digest("\n".join(out)), name


def test_a_pass_whose_input_took_long_makes_no_code(tmp_path, monkeypatch):
    from runtime import history_router
    ws = _open(tmp_path, "blocks", "blocks")
    _saved(ws, "red")
    p, now = ws.run.project, [1000]
    p.owed_ms -= 5000
    made = []
    monkeypatch.setattr(p, "make_code", lambda ms=None: made.append(ms) or False)
    monkeypatch.setattr(ws.history, "rests", lambda p=None: False)
    monkeypatch.setattr(history_router, "_ticks_ms", lambda: now[0])
    ws.history.idle_tick()
    assert len(made) == 1 and ws.router.began == 0
    for ms, n in ((5, 2), (80, 2), (5, 3)):     # a pass of a collection in between
        ws.router.began = now[0]
        now[0] += ms
        ws.history.idle_tick()
        assert len(made) == n, ms


def test_an_edit_as_the_code_is_made_starts_it_again(tmp_path):
    ws = _open(tmp_path, "blocks", "blocks")
    _saved(ws, "red")
    p = ws.run.project
    p.make_code(0)
    prog = _saved(ws, "blue")
    p.finish_code()
    assert _disk(ws)[1] == blocks.compile_blocks(prog)


def test_play_and_leaving_have_the_files_whole(tmp_path, hold):
    for i, leave in enumerate((lambda ws: ws.editor_app.leave(),
                               lambda ws: ws.home.go_home(),
                               lambda ws: ws.text.set_menu_view("code"))):
        ws = _open(tmp_path / str(i), "blocks", "blocks")
        hold(True)
        prog = _saved(ws, "red")
        leave(ws)
        on_card, code = _disk(ws)
        assert code == blocks.compile_blocks(prog) and "owed" not in on_card, i
        assert not ws.run.project.saver_busy()


def test_the_power_gone_before_the_code_keeps_the_edit(tmp_path):
    """blocks.json is written and main.py is not: the cart opened next, by the
    Editor or by the shelf, has the edit in its game, and no graduation."""
    ws = _open(tmp_path, "blocks", "blocks")
    prog = _saved(ws, "red")
    assert _disk(ws)[0]["owed"]
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    cart = moy_catalogue.load(_cart(ws)["h"])
    on_card, code = _disk(ws)
    assert code == moy_carts.source_text(cart) == blocks.compile_blocks(prog)
    assert "owed" not in on_card and not cart["graduated"]
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    assert not ws.cart.get("graduated") and moy_carts.program_of(ws.cart["blocks"]) == prog
    assert ws.history.can_both()[0] or ws.text.set_menu_view("blocks") is None


def test_the_shelf_plays_the_edit_whose_code_the_power_took(tmp_path):
    """Play on the shelf, not the Editor, is the first to open the cart after
    the power went: it runs what the blocks say, though it ran the code of
    before and the old main.py stands beside them."""
    ws = _open(tmp_path, "blocks", "blocks")
    ws.open(_cart(ws))
    _frames(ws)
    old = _disk(ws)[1]
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    ws.text.set_menu_view("blocks")
    prog = _saved(ws, "red")
    on_card, code = _disk(ws)
    assert on_card["owed"] and code == old
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ran = []
    real = ws.run.player._compile_python
    ws.run.player._compile_python = lambda project, src, ns: (ran.append(src), real(project, src, ns))[1]
    ws.open(_cart(ws))
    _frames(ws)
    assert ws.run.player.cart_error is None and ran == [blocks.compile_blocks(prog)] != [old]
    on_card, code = _disk(ws)
    assert code == ran[0] and "owed" not in on_card


def test_undo_after_the_power_was_gone_makes_the_code_again(tmp_path):
    """An undone step's files are written, and the code was still to come."""
    ws = _open(tmp_path, "blocks", "blocks")
    first = _prog(ws)
    _saved(ws, "red")
    ws.run.project.finish_code()
    ws.history.active_history().clear()
    assert ws.history.undo() and ws.history.settle()
    assert _disk(ws)[0]["owed"]
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    cart = moy_catalogue.load(_cart(ws)["h"])
    assert cart["src"] == blocks.compile_blocks(first) and not cart["graduated"]


@pytest.mark.parametrize("seed", range(12))
def test_undo_walks_every_state_whatever_the_saver_has_written(tmp_path, hold, seed):
    """Edits, idle saves, undos and redos in RAM with the saver now ahead, now
    behind: from the end Undo goes through the document's own states to the
    first, and Redo back, and the card holds what is shown."""
    import random
    rnd = random.Random(seed)
    ws = _open(tmp_path, "blocks", "blocks")

    def doc():
        return json.dumps(moy_carts.program_of(ws.block_ui.blocks_ed.program), sort_keys=True)
    ws.history.active_history().max_cost = 1 << 30
    line, at = [doc()], 0               # the states on the timeline, and the one shown
    for i in range(40):
        k = rnd.random()
        if k < 0.45:
            _block(("red", "blue", "green")[i % 3])(ws)
            ws.history._seal_active_local()
            line = line[:at + 1] + [doc()]
            at += 1
        elif k < 0.6 and at:
            assert ws.history.undo()
            at -= 1
        elif k < 0.7 and at + 1 < len(line):
            assert ws.history.redo()
            at += 1
        elif k < 0.85:
            ws.editor_app.save_current(finish=False)
        else:
            hold(False)
            hold(True)
        assert doc() == line[at], i
        ws.history.idle_tick()
    ws.editor_app.save_current()
    assert json.dumps(moy_carts.program_of(_disk(ws)[0]), sort_keys=True) == line[at]
    seen = []
    while ws.history.undo():
        seen.append(doc())
    assert seen == line[:at][::-1]
    while ws.history.redo():
        pass
    ws.editor_app.save_current()
    assert json.dumps(moy_carts.program_of(_disk(ws)[0]), sort_keys=True) == doc()


def test_a_save_the_card_refused_is_made_again(tmp_path, monkeypatch):
    ws = _open(tmp_path, "blocks", "blocks")
    real, was = moy_journal._native.save_steps, _disk(ws)
    monkeypatch.setattr(moy_journal._native, "save_steps",
                        lambda: [(g, o, 0, 5) for g, o, _s, _r in real()])
    prog = _saved(ws, "red")
    assert ws.run.project.save_failed and ws.cart_error and ws.block_ui.blocks_ed.dirty
    monkeypatch.undo()
    ws.editor_app.save_current()
    assert _disk(ws)[1] == blocks.compile_blocks(prog) != was[1]
    assert not ws.block_ui.blocks_ed.dirty


def test_a_code_the_card_refused_is_owed_still(tmp_path, monkeypatch):
    """main.py's write fails: the blocks stay owed, and the next try makes it."""
    ws = _open(tmp_path, "blocks", "blocks")
    prog = _saved(ws, "red")
    real = moy_journal._native.save_steps
    monkeypatch.setattr(moy_journal._native, "save_steps",
                        lambda: [(g, o, s, 28) for g, o, s, _r in real()])
    p = ws.run.project
    assert not p.make_code() and p.code_owed() and p.code_bad
    monkeypatch.undo()
    p.finish_code()
    on_card, code = _disk(ws)
    assert code == blocks.compile_blocks(prog) and "owed" not in on_card
    assert not p.code_owed() and p.code_bad is None


def test_two_carts_share_the_saver(tmp_path, hold):
    """One is left as its saves still wait, another is opened and saved: each
    keeps its own."""
    ws = _open(tmp_path, "blocks", "blocks")
    first = ws.run.project
    step = first.step(None)
    with step as st:
        st.save("the blocks", [("blocks.json", json.dumps(dict(ws.cart["blocks"], owed=1)), True)],
                None, None)
    from runtime.project_store import ProjectStore
    other = ProjectStore(ws)
    assert first.saver_busy() and not other.saver_busy()
    hold(False)
    other.saver_look()
    assert not first.saver_busy()


def test_a_saves_files_are_never_the_new_code_with_the_old_blocks(tmp_path, monkeypatch):
    """The store's own save (moy_carts.save_blocks, what opening an owed cart
    and a new game use), the power gone before each of its writes."""
    class Cut(BaseException):
        pass
    write = moy_carts._write_atomic
    for k in range(4):
        ws = _open(tmp_path / str(k), "blocks", "blocks")
        cart = moy_catalogue.load(_cart(ws)["h"])
        new = json.loads(json.dumps(moy_carts.program_of(cart["blocks"])))
        new["vars"].append("one_more")
        done = []

        def until(path, *a):
            if len(done) == k:
                raise Cut
            done.append(path)
            return write(path, *a)
        with monkeypatch.context() as m:
            m.setattr(moy_carts, "_write_atomic", until)
            if k < 3:
                with pytest.raises(Cut):
                    moy_carts.save_blocks(cart, new)
            else:
                assert moy_carts.save_blocks(cart, new) == (moy_carts.SAVE_OK, "")
        ws = host_app.build_workstation(str(tmp_path / str(k) / "carts"))
        ws.open_in_editor(_cart(ws))
        ws.text.open_blocks()
        _frames(ws)
        now = moy_carts.program_of(ws.cart["blocks"])
        assert not ws.cart.get("graduated"), k
        assert ("one_more" in now["vars"]) == (k > 0)
        assert _disk(ws)[1] == blocks.compile_blocks(now)


@pytest.mark.parametrize("tier", ["tdeck", "p4"])
def test_leaving_junior_has_the_files_whole(tmp_path, tier):
    """An edit in Editor Junior, and home at once: no code is left owed."""
    from tests.test_kids_desk import DT, _ws
    ws, drv = _ws(tmp_path, tier)
    ws.home.new_kind("junior")
    for _ in range(6):
        drv.frame(DT)
    assert ws.editor_app.junior_for()
    path = Path(ws.cart["path"])
    be = ws.block_ui.blocks_ed
    be._record()
    be.program["vars"].append("one_more")
    be.dirty = True
    be.reflow()
    ws.editor_app.save_current(finish=False)
    ws.home.go_home()
    prog = json.loads((path / "blocks.json").read_text())
    assert "one_more" in prog["vars"] and "owed" not in prog
    assert (path / "main.py").read_text() == blocks.compile_blocks(moy_carts.program_of(prog))


def test_a_walk_the_card_refused_holds_back_the_saves_behind_it(tmp_path, hold, monkeypatch):
    """An undone step's files cannot be written: the edit queued after it is not
    either, and the next try writes both, the step first."""
    import os
    ws = _open(tmp_path, "blocks", "blocks")
    first = _prog(ws)
    _saved(ws, "red")
    ws.run.project.finish_code()
    before = _disk(ws)
    ws.history.active_history().clear()
    assert ws.history.undo() and _prog(ws) == first
    path = Path(ws.cart["path"]) / ".blocks.json.moybak"
    if path.exists():
        os.rename(path, path.with_name("away"))
    (path / "x").mkdir(parents=True)        # no backup can be written there, so no blocks.json
    assert ws.history.settle(wait=False)
    prog = _saved(ws, "blue")
    hold(False)
    ws.run.project.saver_look()
    assert ws.run.project.save_failed and ws.block_ui.blocks_ed.dirty
    shutil.rmtree(path)
    if path.with_name("away").exists():
        os.rename(path.with_name("away"), path)
    assert _disk(ws) == before
    ws.editor_app.save_current()
    assert moy_carts.program_of(_disk(ws)[0]) == prog
    ws.history.active_history().clear()
    assert ws.history.undo() and _prog(ws) == first


def test_no_code_is_written_past_blocks_the_store_refused(tmp_path, monkeypatch):
    """The new main.py beside the old blocks.json is what a hand's change
    looks like, and would take the game from its blocks at the next open."""
    ws = _open(tmp_path, "blocks", "blocks")
    was = _disk(ws)
    _full(monkeypatch, ("blocks.json",))
    prog = _saved(ws, "red")
    p = ws.run.project
    assert p.unsaved == {"blocks.json": 28}
    assert not p.make_code()
    assert _disk(ws) == was
    p.finish_code()
    assert ws.cart["src"] == blocks.compile_blocks(prog)        # Play plays the edit
    monkeypatch.undo()
    ws.editor_app.save_current()
    assert not p.unsaved and _disk(ws)[1] == blocks.compile_blocks(prog)
    assert "owed" not in _disk(ws)[0]


def test_a_quiet_frame_leaves_the_store_to_a_save(tmp_path, hold, monkeypatch):
    """The idle desk's own store work would wait for the saver's op in hand."""
    ws = _open(tmp_path, "blocks", "blocks")
    hold(False)
    _frames(ws, 60)
    seen = []
    monkeypatch.setattr(ws.carts_store, "tidy_pmem", lambda: seen.append(1) or False)
    _frames(ws, 5)
    assert seen
    hold(True)
    _saved(ws, "red")
    _frames(ws, 4)
    del seen[:]
    _frames(ws, 5)
    assert ws.run.project.saver_busy() and not seen
