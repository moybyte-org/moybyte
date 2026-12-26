"""A Blocks save on a board: the blocks go to the store's saver at once and
main.py follows, a few statements a frame (runtime/carts/moy_carts.py, THE CODE
FOLLOWS). The saver is held here as a card holds a board's
(moy_store_binding.py's _save_hold)."""
import json
from pathlib import Path

import pytest

from runtime import blocks, host_app, moy_carts, moy_catalogue, moy_journal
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
    assert code == ws.cart["src"] == blocks.compile_blocks(prog) != src
    assert "owed" not in on_card and on_card["made"] == blocks.made_digest(code)
    assert moy_carts.program_of(on_card) == prog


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
    assert code == cart["src"] == blocks.compile_blocks(prog)
    assert "owed" not in on_card and not cart["graduated"]
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    assert not ws.cart.get("graduated") and moy_carts.program_of(ws.cart["blocks"]) == prog
    assert ws.history.can_both()[0] or ws.text.set_menu_view("blocks") is None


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
    path = Path(ws.cart["path"]) / "blocks.json"
    os.rename(path, path.with_name("away"))
    path.mkdir()                            # no file can be written there
    assert ws.history.settle(wait=False)
    prog = _saved(ws, "blue")
    hold(False)
    ws.run.project.saver_look()
    assert ws.run.project.save_failed and ws.block_ui.blocks_ed.dirty
    path.rmdir()
    os.rename(path.with_name("away"), path)
    assert _disk(ws) == before
    ws.editor_app.save_current()
    assert moy_carts.program_of(_disk(ws)[0]) == prog
    ws.history.active_history().clear()
    assert ws.history.undo() and _prog(ws) == first


def _full(monkeypatch, files=None):
    """The store with no room for `files` (None: any) as the saver writes: the
    first of them it meets stops its save."""
    save, steps, cut = moy_journal._native.save_step, moy_journal._native.save_steps, []

    def short(cart, group, rows, *a):
        k = next((i for i, f in enumerate(rows) if files is None or f[0] in files), None)
        if k != 0:
            save(cart, group, rows[:k], *a)
        if k is not None:
            cut.append(group)

    def said():
        got = [r for r in steps() if r[0] not in cut] + [(g, 0, 0, 28) for g in cut]
        del cut[:]
        return got
    monkeypatch.setattr(moy_journal._native, "save_step", short)
    monkeypatch.setattr(moy_journal._native, "save_steps", said)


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
    assert ws.cart["src"] == blocks.compile_blocks(prog)        # Play plays the edit
    monkeypatch.undo()
    ws.editor_app.save_current()
    assert not p.unsaved and _disk(ws)[1] == blocks.compile_blocks(prog)
    assert "owed" not in _disk(ws)[0]


def test_a_cart_opens_with_no_room_to_put_a_cut_save_right(tmp_path, monkeypatch):
    ws = _open(tmp_path, "blocks", "blocks")
    h = _cart(ws)["h"]

    def recover(rc):
        def fail(_path):
            raise OSError(rc)
        return fail
    monkeypatch.setattr(moy_journal, "journal_recover", recover(28))
    assert moy_catalogue.load(h)["blocks"]
    monkeypatch.setattr(moy_journal, "journal_recover", recover(5))
    with pytest.raises(OSError):
        moy_catalogue.load(h)


@pytest.mark.parametrize("board", ["tdeck", "p4"])
def test_junior_says_a_change_is_not_saved_and_so_does_leaving(tmp_path, monkeypatch, board):
    from runtime import junior_rules as R
    from tests.test_kids_desk import DT, _ws
    ws, drv = _ws(tmp_path, board)
    ws.home.new_kind("junior")
    for _ in range(6):
        drv.frame(DT)
    j = ws.editor_app.junior_host().junior
    assert (j.says() or ("",))[0] != "unsaved"
    _full(monkeypatch)
    j.edit(R.add_rule, "", "press:b")
    for _ in range(4):
        drv.frame(DT)
    first = j.says()
    assert first[0] == "unsaved" and ws.run.project.why(first[1][0]).startswith("No room left")
    j.edit(R.add_rule, "", "press:x")
    for _ in range(4):
        drv.frame(DT)
    assert j.says()[0] == "unsaved" and j.says() != first       # a banner closed comes back
    ws.home.go_home()
    assert ws.notice_up[0] == "Your last change isn't saved" and ws.notice_up[1].startswith("No room left")


def test_junior_is_quiet_again_once_the_change_is_written(tmp_path, monkeypatch):
    from runtime import junior_rules as R
    from tests.test_kids_desk import DT, _ws
    ws, drv = _ws(tmp_path, "tdeck")
    ws.home.new_kind("junior")
    for _ in range(6):
        drv.frame(DT)
    j = ws.editor_app.junior_host().junior
    _full(monkeypatch)
    j.edit(R.add_rule, "", "press:b")
    for _ in range(4):
        drv.frame(DT)
    assert j.says()[0] == "unsaved"
    monkeypatch.undo()
    ws.editor_app.save_current()
    drv.frame(DT)
    assert not ws.run.project.unsaved and (j.says() or ("",))[0] != "unsaved"
    ws.notice_up = None
    ws.home.go_home()
    assert ws.notice_up is None or "saved" not in ws.notice_up[0]
