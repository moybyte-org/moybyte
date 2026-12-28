"""Settings' Backups page (runtime/system/backups_ui.py), driven through the shell."""

import errno
import os
import zipfile
from pathlib import Path

import pytest
from ws_helpers import build_ws

from runtime import moy_backup


@pytest.fixture
def ws(tmp_path):
    ws = build_ws(tmp_path)
    docs = tmp_path / "files" / "Documents"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "a.txt").write_text("note")
    (Path(ws.carts_root) / "me.game.moy").mkdir()
    (Path(ws.carts_root) / "me.game.moy" / "main.py").write_text("x = 1")
    ws.open_settings()
    ws.settings_layer.open_page("backups")
    ws.frame(1 / 30)
    return ws


def _page(ws):
    return ws.settings_layer._page("backups")


def _s(ws, name):
    return _page(ws).page.s._v[name]


def _press(ws, fn):
    import backups_ui
    _page(ws)._say(getattr(backups_ui, fn))


def _until(ws, view, most=3000):
    for _ in range(most):
        ws.mark_dirty()
        ws.frame(1 / 30)
        if _s(ws, "view") == view:
            return
    raise AssertionError("still at %r" % _s(ws, "view"))


def _files(ws):
    d = moy_backup.backups_dir(ws.carts_root)
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def test_back_up_now_looks_asks_and_copies(ws):
    assert _s(ws, "view") == "list" and not _s(ws, "kept")
    _press(ws, "now")
    _until(ws, "ask")
    assert _s(ws, "title").startswith("Back up ") and _s(ws, "l0").startswith("With your files: ") and _s(ws, "l2").startswith("Only the games: ")
    assert _s(ws, "all_word") and _s(ws, "games_word") and _files(ws) == []
    assert ws.settings_layer._sub.focused() == "verbs/everything" or ws.settings_layer._sub.focused() == "everything"
    _press(ws, "games")
    _until(ws, "list")
    (name,) = _files(ws)
    rows = _s(ws, "kept")
    assert [r.id for r in rows] == [name] and rows[0].short == "Whole" and _s(ws, "said") == ""
    with zipfile.ZipFile(moy_backup.backups_dir(ws.carts_root) + "/" + name) as z:
        assert z.testzip() is None
        assert "moybyte/carts/me.game.moy/main.py" in z.namelist()
        assert not any("/files/" in n for n in z.namelist())
    assert not _page(ws).busy()


@pytest.mark.parametrize("how", ["back", "leave", "close"])
def test_leaving_the_copying_ends_it_and_leaves_nothing(ws, how, monkeypatch):
    import backups_ui
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    _press(ws, "now")
    _until(ws, "ask")
    _press(ws, "everything")
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert _page(ws).busy()
    sl = ws.settings_layer
    if how == "close":
        sl.close()
    else:
        sl.back()
        assert _s(ws, "view") == "list" and sl.page == "backups"
        if how == "leave":
            sl.back()
            assert sl.page is None
    assert not _page(ws).busy() and _files(ws) == []


def test_a_choice_with_no_room_is_not_offered(ws, monkeypatch):
    page = _page(ws)
    monkeypatch.setattr(type(page._ctx.install), "free", lambda self: (1000, 512, 0), raising=False)
    _press(ws, "now")
    _until(ws, "ask")
    assert not _s(ws, "all_word") and not _s(ws, "games_word")
    assert _s(ws, "l1").startswith("Not enough room:")


@pytest.mark.parametrize("how, words", [(errno.ENOSPC, "There was no room left"),
                                        (errno.EIO, "The backup was not written")])
def test_a_write_that_fails_is_said_and_leaves_nothing(ws, monkeypatch, how, words):
    _press(ws, "now")
    _until(ws, "ask")

    def full(self):
        yield
        raise OSError(how, "no")
    import backup_job
    monkeypatch.setattr(backup_job.Backup, "write", full)
    _press(ws, "everything")
    _until(ws, "list")
    assert _s(ws, "said").startswith(words) and _files(ws) == []


def test_the_names_a_person_reads():
    import backups_ui as b
    assert b.name_words("moybyte-2026-12-28-1207.zip", 2026)[1] == "28 December, 12:07"
    assert b.name_words("moybyte-2025-01-02-0905-partial.zip", 2026)[1] == "2 January 2025, 09:05"
    assert b.name_words("moybyte-format-1.zip")[1] == "Before an update"
    noon = 1793620800                    # 2 November 2026, 12:00 UTC
    assert b.name_words("moybyte-format-1.zip", 2026, noon)[1] == "Before an update, 2 November"
    assert b.name_words("moybyte-format-1.zip", 2026, 86400)[1] == "Before an update"
    assert b.name_words("before-restore-2026-12-28-1311.zip", 2026)[1] == "Before a restore, 28 December, 13:11"
    assert b.name_words("moybyte-backup-3.zip")[1] == "Backup 3"
    assert b.name_words("mine.zip")[1] == "mine.zip"
    assert [b.size_words(n) for n in (0, 1500, 8600000, 3300000000)] == ["1 KB", "2 KB", "8.2 MB", "3.0 GB"]


def _focused(ws):
    return ws.settings_layer._sub.focused().split("/")[-1]


@pytest.mark.parametrize("secs, first, words", [
    ((120, 20), "everything", ("about 2 minutes", "less than a minute")),
    ((300, 20), "everything", ("about 5 minutes", "less than a minute")),
    ((301, 80), "games", ("about 5 minutes", "about 1 minute")),
    ((4000, 80), "games", ("about an hour", "about 1 minute")),
    ((0, 0), "everything", ("", ""))])
def test_the_choice_in_focus_is_never_an_hour(ws, secs, first, words):
    import backups_ui
    _page(ws)._say(lambda: backups_ui.asked(4, 600 << 20, 590 << 20, 3 << 30, secs))
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert _focused(ws) == first and _s(ws, "whole") == (first == "everything")
    for name, w in zip(("l0", "l2"), words):
        assert _s(ws, name).endswith(", %s." % w if w else "MB."), _s(ws, name)


@pytest.mark.parametrize("own, many, words, choice", [
    (590 << 20, (True, False), ("With your files: more files than a backup holds.", "Only the games: 10.0 MB."), "games"),
    (590 << 20, (True, True), ("With your files: more files than a backup holds.",
                               "Only the games: more files than a backup holds."), "back"),
    (0, (True, True), ("These are more files than a backup holds.", ""), "back")])
def test_more_than_a_backup_holds_is_said_and_not_offered(ws, own, many, words, choice):
    import backups_ui
    _page(ws)._say(lambda: backups_ui.asked(4, 600 << 20, own, 3 << 30, (0, 0), many))
    ws.mark_dirty()
    ws.frame(1 / 30)
    assert (_s(ws, "l0"), _s(ws, "l2")) == words and _s(ws, "l1") == "Free: 3.0 GB."
    assert _s(ws, "all_word") == "" and _focused(ws) == choice


def test_the_look_times_the_store_and_leaves_nothing(ws):
    _press(ws, "now")
    _until(ws, "ask")
    job = _page(ws).job
    assert job.rate > 0 and _files(ws) == []
    job.rate = 1000
    assert job.seconds() == sum(n // 8192 + 1 for _r, n in job.items) > job.seconds(False)
