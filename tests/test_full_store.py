"""A store with no room left: a cart opens on it all the same, and Junior
says what is not saved."""
import pytest

from runtime import moy_catalogue, moy_journal
from tests.test_undo_everywhere import _cart, _open


def _recover(monkeypatch, rc):
    """A save was cut, and putting it right meets errno `rc`."""
    def fail(_path):
        raise OSError(rc, "refused")
    monkeypatch.setattr(moy_journal, "journal_recover", fail)


def test_a_cart_opens_with_no_room_to_put_a_cut_save_right(tmp_path, monkeypatch):
    ws = _open(tmp_path, "blocks", "blocks")
    h = _cart(ws)["h"]
    _recover(monkeypatch, 28)
    assert moy_catalogue.load(h)["blocks"]
    _recover(monkeypatch, 5)
    with pytest.raises(OSError):
        moy_catalogue.load(h)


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
    assert ws.history.edit_ms is not None
    ws.history.edit_ms -= 120000        # the tab's quiet moment
    drv.frame(DT)
    drv.frame(DT)
    assert not ws.run.project.unsaved and (j.says() or ("",))[0] != "unsaved"
    ws.notice_up = None
    ws.home.go_home()
    assert ws.notice_up is None or "saved" not in ws.notice_up[0]


@pytest.mark.parametrize("font", [None, "petme128"])
@pytest.mark.parametrize("rc", [28, 5])
def test_junior_s_bubble_holds_its_words_on_a_desk(tmp_path, monkeypatch, font, rc):
    from runtime import junior, ui_draw
    from tests.test_kids_desk import DT, _ws
    ws, drv = _ws(tmp_path, "p4")
    if font is not None:
        assert ws.look.change("font", ws.look.preset("font", font)) == 0
    ws.home.new_kind("junior")
    for _ in range(6):
        drv.frame(DT)
    drew, label = {}, junior._ui.label

    def told(cv, rect, text, *a, **k):
        drew[text] = rect[2]
        return label(cv, rect, text, *a, **k)
    monkeypatch.setattr(junior._ui, "label", told)
    ws.run.project.unsaved["x"] = rc
    ws.mark_dirty()
    for _ in range(3):
        drv.frame(DT)
    for line in ("Your last change isn't saved", ws.run.project.why(rc)):
        assert ui_draw.text_width(line, 1, "ui") <= drew[line], line
