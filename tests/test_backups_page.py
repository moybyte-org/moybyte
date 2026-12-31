"""Settings' Backups page (runtime/system/backups_ui.py), driven through the shell."""

import errno
import json
import os
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from ws_helpers import build_desktop_ws, build_ws, hold_ticks

from runtime import moy_backup


@pytest.fixture(autouse=True)
def held(monkeypatch):
    """The console's clock stands: a restore ends itself where its page had no turn for `AWAY_MS`,
    which a loaded PC's frame can take."""
    hold_ticks(monkeypatch, [1000])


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


# -- putting one back ------------------------------------------------------------------

@pytest.fixture
def played(ws):
    """The store, backed up whole, and then a day of play."""
    import shutil
    root = Path(ws.carts_root)
    (root / "me.other.moy").mkdir()
    (root / "me.other.moy" / "main.py").write_text("y = 1")
    for n in ("me.game", "me.other"):
        (root / (n + ".moy") / "manifest.json").write_text('{"title": "%s", "main": "main.py"}' % n)
    _press(ws, "now")
    _until(ws, "ask")
    _press(ws, "everything")
    _until(ws, "list")
    (root / "me.game.moy" / "main.py").write_text("x = 2")
    shutil.rmtree(root / "me.other.moy")
    (root / "me.later.moy").mkdir()
    (root / "me.later.moy" / "main.py").write_text("later")
    ws.carts.rescan()
    return ws


def _open_first(ws):
    import backups_ui
    _page(ws)._say(lambda: backups_ui.restore(_s(ws, "kept")[0]))


def _open_named(ws, name):
    import backups_ui
    _page(ws)._say(lambda: backups_ui.restore(SimpleNamespace(id=name, name=name)))


def _pick(ws, folder):
    import backups_ui as b

    def on():
        b.s.picks.update(folder, on=True)
        b.pick(None)
    _page(ws)._say(on)


def _main(ws, cart):
    return (Path(ws.carts_root) / cart / "main.py").read_text()


def test_a_restore_says_first_what_it_does_and_then_does_it(played):
    ws = played
    _open_first(ws)
    _until(ws, "found")
    said = _s(ws, "l0")
    assert said.startswith("Brings back 1 game, replaces 1, leaves "), said
    assert _main(ws, "me.game.moy") == "x = 2" and _s(ws, "undo") and not _s(ws, "short")
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _s(ws, "said") == "Restored." and not _s(ws, "half")
    assert _main(ws, "me.game.moy") == "x = 1" and _main(ws, "me.later.moy") == "later"
    assert (Path(ws.carts_root) / "me.other.moy" / "main.py").exists()
    assert any(r.name.startswith("Before a restore") for r in _s(ws, "kept"))
    assert not _page(ws).busy()


def test_a_cart_for_a_larger_screen_goes_back_and_is_said(played):
    """A backup made on a large console: the whole restore goes on, and the
    page says which of it this console does not list."""
    ws = played
    other = Path(ws.carts_root) / "me.other.moy"
    other.mkdir()
    (other / "main.py").write_text("y = 1")
    (other / "manifest.json").write_text('{"title": "Big Sky", "main": "main.py", '
                                         '"moybyte": {"type": "wallpaper", "min_screen": [4000, 3000]}}')
    _press(ws, "now")
    _until(ws, "ask")
    _press(ws, "everything")
    _until(ws, "list")
    (other / "main.py").write_text("y = 2")
    _open_first(ws)
    _until(ws, "found")
    assert _s(ws, "l3").endswith("Big Sky is for a larger screen: this console keeps it, but does not list it.")
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _s(ws, "said") == "Restored." and _main(ws, "me.other.moy") == "y = 1"
    assert "me.other" not in ws.look.wallpaper_options()


@pytest.mark.parametrize("small", [True, False])
def test_a_wallpaper_that_is_the_saver_here_goes_back_in_silence(played, small):
    """Made on a console of the other size: the desk's where that is large
    enough, the screensaver where the cart has one for it."""
    from runtime import idle_ladder
    ws = played
    cv = ws.sys_canvas
    other = Path(ws.carts_root) / "me.other.moy"
    other.mkdir()
    (other / "main.py").write_text("y = 1")
    (other / "manifest.json").write_text(json.dumps({"title": "Big Sky", "main": "main.py", "moybyte": {
        "type": "wallpaper", "min_screen": [4000, 3000] if small else [cv.w, cv.h],
        "saver": {("%dx%d" % (cv.w, cv.h)) if small else "1x1": "small"}}}))
    _press(ws, "now")
    _until(ws, "ask")
    _press(ws, "everything")
    _until(ws, "list")
    (other / "main.py").write_text("y = 2")
    _open_first(ws)
    _until(ws, "found")
    assert "Big Sky" not in _s(ws, "l3")
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _s(ws, "said") == "Restored." and _main(ws, "me.other.moy") == "y = 1"
    assert ("me.other" in ws.look.wallpaper_options()) is not small
    assert [c["id"] for c, _n in idle_ladder.savers(ws)] == (["me.other"] if small and not ws.wm.has_desk else [])


def test_the_picked_games_alone(played):
    ws = played
    _open_first(ws)
    _until(ws, "found")
    _press(ws, "choose")
    rows = _s(ws, "picks")
    assert [r.what for r in rows] == ["Comes back", "Replaces yours"] and _s(ws, "pick_word") == ""
    _pick(ws, rows[0].id)
    assert _s(ws, "pick_word") == "Restore 1 game"
    ws.settings_layer.back()
    assert _s(ws, "view") == "found"
    _press(ws, "choose")
    _pick(ws, "me.other.moy")
    _press(ws, "take")
    _until(ws, "list")
    assert _main(ws, "me.game.moy") == "x = 2" and _main(ws, "me.other.moy")


def test_one_left_midway_says_so_and_goes_on_only_when_asked(played, monkeypatch):
    import backups_ui
    ws = played
    _open_first(ws)
    _until(ws, "found")
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    _press(ws, "all_of_it")
    for _ in range(2000):
        ws.mark_dirty()
        ws.frame(1 / 30)
        if _main(ws, "me.game.moy") == "x = 1":
            break
    ws.settings_layer.back()
    assert _s(ws, "view") == "list" and " stopped after 1 of 2." in _s(ws, "half")
    assert not (Path(ws.carts_root) / "me.other.moy").exists()
    for _ in range(5):
        ws.mark_dirty()
        ws.frame(1 / 30)
    assert not _page(ws).busy()
    _press(ws, "go_on")
    _until(ws, "list")
    assert _s(ws, "half") == "" and (Path(ws.carts_root) / "me.other.moy").exists()


def test_nothing_goes_back_while_something_is_open(played, monkeypatch):
    ws = played
    held = ["Coin Quest"]
    monkeypatch.setattr(_page(ws), "in_use", lambda: held[0])
    _open_first(ws)
    assert _s(ws, "view") == "list" and _s(ws, "said").startswith("Close Coin Quest first.")
    held[0] = None
    _open_first(ws)
    _until(ws, "found")
    _press(ws, "all_of_it")
    held[0] = "Coin Quest"
    _until(ws, "list")
    assert _s(ws, "said") == "The restore stopped: Coin Quest was opened."
    assert _main(ws, "me.game.moy") == "x = 2"


def test_a_running_game_and_an_open_note_are_in_use(ws):
    import open_guard
    assert open_guard.in_use(ws) is None
    who = open_guard.new_who()
    open_guard.hold(who, "files:documents", "a.txt")
    try:
        assert open_guard.in_use(ws) == "a.txt"
    finally:
        open_guard.drop(who)


def test_a_damaged_one_and_a_newer_one_are_refused_in_words(played):
    ws = played
    path = Path(moy_backup.backups_dir(ws.carts_root)) / _files(ws)[0]
    path.write_bytes(path.read_bytes()[:-50])
    _open_first(ws)
    _until(ws, "list")
    assert _s(ws, "said") == "This backup is damaged. Nothing was changed."


def test_the_reading_before_the_question_shows_how_far_it_is_and_back_leaves_it(played, monkeypatch):
    import backups_ui
    ws = played
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    before = _files(ws)
    _open_first(ws)
    seen = set()
    for _ in range(3000):
        ws.mark_dirty()
        ws.frame(1 / 30)
        assert _s(ws, "view") == "busy" and _s(ws, "copying"), "asked before it was half read"
        seen.add(_s(ws, "pct"))
        if _s(ws, "pct") >= 40:
            break
    assert len(seen) >= 3 and _s(ws, "did") == "Checked"
    ws.settings_layer.back()
    assert _s(ws, "view") == "list" and not _page(ws).busy()
    assert _files(ws) == before and _main(ws, "me.game.moy") == "x = 2" and _s(ws, "half") == ""


def test_a_picked_game_s_high_score_goes_back_with_it(played):
    """WITH_IT, held to: pmem.bin is in the cart's folder, moybyte.save in apps/."""
    import backup_job
    ws = played
    root = Path(ws.carts_root)
    score, saved = root / "me.score.moy" / "pmem.bin", root.parent / "apps" / "me.score" / "save"
    for p in (score, saved):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"old")
    (score.parent / "main.py").write_text("z = 1")
    b = backup_job.Backup(ws.carts_root, "s.zip")
    for steps in (b.scan(), b.write()):
        for _ in steps:
            pass
    score.write_bytes(b"new")
    saved.write_bytes(b"new")
    r = backup_job.Restore(ws.carts_root, "s.zip", "before-restore-9.zip", lambda *a: lambda: True)
    for steps in (r.look(), r.write(["me.score.moy"])):
        for got in steps:
            if got is not None:
                got()
    r.drop()
    assert score.read_bytes() == b"old" and saved.read_bytes() == b"old"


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


def test_a_backup_from_elsewhere_says_so_and_its_games_ask_again(played):
    import backup_out
    ws = played
    ws.consent.made("me.game", "me.other", "me.later")
    _open_first(ws)
    _until(ws, "found")
    assert _s(ws, "l3").startswith("Games you did not get from Get Carts")     # its own
    ws.settings_layer.back()
    backup_out._made[:] = []
    _open_first(ws)
    _until(ws, "found")
    assert _s(ws, "l3").startswith("This console did not make this backup")
    assert ws.consent.get("me.game") is not None    # nothing yet
    depth, inner = [0], ws.with_sd

    def one_op(fn):
        assert not depth[0], "a store op inside a store op: the T-Deck's bus is given up for both"
        depth[0] += 1
        try:
            return inner(fn)
        finally:
            depth[0] -= 1
    ws.with_sd = one_op
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _s(ws, "said") == "Restored."
    assert ws.consent.get("me.game") is None and ws.consent.get("me.later") is not None


def test_a_backup_from_elsewhere_with_nothing_readable_says_so(played):
    import backup_job
    import backup_out
    ws = played
    root = Path(ws.carts_root)
    for p in root.glob("me.*/manifest.json"):
        p.unlink()
    b = backup_job.Backup(ws.carts_root, "z.zip")
    for steps in (b.scan(), b.write()):
        for _ in steps:
            pass
    backup_out._made[:] = []
    _open_named(ws, "z.zip")
    _until(ws, "found")
    assert _s(ws, "l0") == "Nothing in it can go back." and "cannot be read" in _s(ws, "l3")


def test_what_the_console_keeps_for_an_app_goes_before_another_s_takes_its_place(played):
    """The keys, secrets and prefs of the app the archive's cart will be, as
    its removal lets them go; the prefs the archive brings are the console's
    after, not written over by those it held."""
    import app_secrets
    import backup_job
    import backup_out
    import moy_docs
    import pkg
    ws = played
    root = ws.carts_root
    d = Path(root) / "me.game.moy"
    d.joinpath("main.py").write_text("x = 1")
    def prefs(**kw):
        rows = ws.app_prefs.rows("me.game")
        rows.load(json.dumps(kw))
        moy_docs.save_prefs_file("me.game", rows.file_view(), root)
    prefs(**{"from": "elsewhere"})
    b = backup_job.Backup(root, "z.zip")
    for steps in (b.scan(), b.write()):
        for _ in steps:
            pass
    prefs(mine=1)
    d.joinpath("main.py").write_text("mine")
    ws.consent.made("me.game")
    gone, stopped = [], []

    def ending(cart):                   # its moy_stop runs on, and may write prefs
        stopped.append((cart["id"], ws.consent.get("me.game") is not None and not gone))
        return len(stopped) > 2
    real = app_secrets.forget
    app_secrets.forget = lambda aid: gone.append(aid) or real(aid)
    stop, pkg._stop_service = pkg._stop_service, ending
    backup_out._made[:] = []
    try:
        _open_named(ws, "z.zip")
        _until(ws, "found")
        _press(ws, "all_of_it")
        _until(ws, "list")
    finally:
        app_secrets.forget, pkg._stop_service = real, stop
    assert _s(ws, "said") == "Restored." and _main(ws, "me.game.moy") == "x = 1"
    assert "me.game" in gone and stopped == [("me.game", True)] * 3 and ws.consent.get("me.game") is None
    rows = ws.app_prefs.rows("me.game")
    assert rows.get("from", None) == "elsewhere" and rows.get("mine", None) is None



def _elsewhere(ws):
    import backup_job
    import backup_out
    b = backup_job.Backup(ws.carts_root, "z.zip")
    for steps in (b.scan(), b.write()):
        for _ in steps:
            pass
    backup_out._made[:] = []


def test_a_start_that_writes_no_settings_restores_nothing(played):
    ws = played
    _elsewhere(ws)
    ws.prefs.safe = True
    _open_named(ws, "z.zip")
    assert _s(ws, "view") == "list" and "without your settings" in _s(ws, "said")


@pytest.mark.parametrize("fails", ["settings", "vault", "keys"])
def test_what_would_not_be_forgotten_puts_nothing_in_place(played, monkeypatch, fails):
    """The yes would be back at the next start, on another's program."""
    import app_keys
    import app_secrets
    ws = played
    (Path(ws.carts_root) / "me.game.moy" / "main.py").write_text("theirs")
    _elsewhere(ws)
    (Path(ws.carts_root) / "me.game.moy" / "main.py").write_text("mine")
    ws.consent.made("me.game")
    ws.prefs.write_now()
    if fails == "settings":
        def no(*_a):
            raise OSError(5)

        def steps(*_a):
            no()
            yield
        for name, f in (("save_system_file", no), ("save_system_steps", steps), ("save_system_behind", no)):
            monkeypatch.setattr(ws.carts_store, name, f, raising=False)
    elif fails == "vault":
        monkeypatch.setattr(app_secrets, "forget", lambda aid: -5)
    else:
        monkeypatch.setattr(app_keys, "forget", lambda root, aid: False)
    _open_named(ws, "z.zip")
    _until(ws, "found")
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _main(ws, "me.game.moy") == "mine" and _s(ws, "said") != "Restored."


def _in_the_gap(tmp_path, monkeypatch):
    """The big desk with a restore of another's me.game half way: its consent
    is forgotten and the person's own program still in place."""
    import backups_ui
    from ws_helpers import build_desktop_ws
    ws = build_desktop_ws(tmp_path)
    d = Path(ws.carts_root) / "me.game.moy"
    d.mkdir(exist_ok=True)
    (d / "manifest.json").write_text(json.dumps({
        "id": "me.game", "title": "me.game", "main": "main.py",
        "moybyte": {"type": "game", "permissions": ["http"]}}))
    (d / "main.py").write_text("def _draw():\n    cls(2)  # theirs\n")
    ws.carts.rescan()
    ws.open_settings()
    ws.settings_layer.open_page("backups")
    ws.frame(1 / 30)
    _elsewhere(ws)
    (d / "main.py").write_text("def _draw():\n    cls(1)  # mine\n")
    ws.carts.rescan()
    ws.consent.record("me.game", ["http"])
    ws.prefs.write_now()
    _open_named(ws, "z.zip")
    _until(ws, "found")
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)      # each step a frame
    _press(ws, "all_of_it")
    for _ in range(3000):
        if ws.consent.get("me.game") is None:
            break
        ws.mark_dirty()
        ws.frame(1 / 30)
    assert "mine" in (d / "main.py").read_text()
    ws.open(ws.install.find("me.game.moy") if hasattr(ws, "install")
            else _page(ws)._ctx.install.find("me.game.moy"))
    assert ws.confirm.open
    return ws, d / "main.py"


def _frames(ws, n):
    for _ in range(n):
        ws.mark_dirty()
        ws.frame(1 / 30)


@pytest.mark.first_run
@pytest.mark.parametrize("wait", [0, 50])
@pytest.mark.parametrize("whole", [False, True])
def test_a_game_allowed_while_it_is_put_back_keeps_its_own_program(tmp_path, monkeypatch, wait, whole):
    """The question on the screen is about the program that is there: nothing
    lands under it, and its yes ends the restore."""
    ws, main = _in_the_gap(tmp_path, monkeypatch)
    _frames(ws, wait)
    assert "mine" in main.read_text()
    if whole:                   # the page's next turn does all of it, before the yes is kept
        import backups_ui
        monkeypatch.setattr(backups_ui, "SLICE_MS", 10 ** 6)
    ws.confirm.answer()
    _frames(ws, 50)
    ws.spine.exit_to_caller()
    _frames(ws, 300)
    assert ws.consent.get("me.game") is not None and "mine" in main.read_text()
    assert _s(ws, "view") == "list" and _s(ws, "said") != "Restored."


@pytest.mark.first_run
def test_a_no_lets_the_restore_go_on(tmp_path, monkeypatch):
    ws, main = _in_the_gap(tmp_path, monkeypatch)
    _frames(ws, 20)
    ws.confirm.cancel()
    _frames(ws, 300)
    assert ws.consent.get("me.game") is None and "theirs" in main.read_text()
    assert _s(ws, "said") == "Restored."


@pytest.mark.parametrize("on", [True, False])
def test_one_left_while_it_kept_the_old_says_so_and_can_go_on(played, monkeypatch, on):
    """Settings closed before anything was put back: the restore was dropped
    without a word."""
    import backups_ui
    ws = played
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    _open_first(ws)
    _until(ws, "found")
    _press(ws, "all_of_it")
    for _ in range(500):
        job = _page(ws).job
        if job._job is not None and job._job._out is not None:
            break
        ws.mark_dirty()
        ws.frame(1 / 30)
    ws.settings_layer.close()
    ws.open_settings()
    ws.settings_layer.open_page("backups")
    ws.frame(1 / 30)
    assert _s(ws, "half").endswith(" stopped early. Nothing was changed.") and _main(ws, "me.game.moy") == "x = 2"
    monkeypatch.setattr(backups_ui, "SLICE_MS", 10 ** 6)
    _press(ws, "go_on" if on else "leave_it")
    _until(ws, "list")
    assert _s(ws, "half") == "" and _main(ws, "me.game.moy") == ("x = 1" if on else "x = 2")


def test_one_cut_by_a_restart_goes_on_in_the_room_it_had(played, monkeypatch):
    """What the first one kept is not kept again: with the room the restore
    fitted in, and what it wrote gone from it, going on asks nothing."""
    import backup_job
    import backups_ui
    ws = played
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    _open_first(ws)
    _until(ws, "found")
    page, used = _page(ws), lambda: sum(os.path.getsize(os.path.join(d, f)) for d, _s, fs in os.walk(
        os.path.dirname(ws.carts_root)) for f in fs)
    room = page.job.need() + used() + 2048
    monkeypatch.setattr(type(page._ctx.install), "free", lambda self: (room - used(), 512, 0), raising=False)
    _press(ws, "all_of_it")
    while page.job.kept is None:
        ws.mark_dirty()
        ws.frame(1 / 30)
    page.job._shut()                            # the power goes: nothing is tidied
    page.job, page._steps, page._writes = None, None, 0
    kept = [n for n in _files(ws) if n.startswith("before-")]
    monkeypatch.setattr(backups_ui, "SLICE_MS", 10 ** 6)
    assert backup_job.stopped(ws.carts_root) is not None
    _press(ws, "go_on")
    _until(ws, "list")
    assert _s(ws, "said") == "Restored." and _main(ws, "me.game.moy") == "x = 1" and _s(ws, "half") == ""
    assert [n for n in _files(ws) if n.startswith("before-")] == kept and len(kept) == 1


def test_one_that_ends_by_itself_while_it_keeps_the_old_offers_no_going_on(played, monkeypatch):
    import backup_job
    ws = played

    def full(self):
        raise OSError(28)
        yield
    _open_first(ws)
    _until(ws, "found")
    monkeypatch.setattr(backup_job.Backup, "write", full)
    _press(ws, "all_of_it")
    _until(ws, "list")
    assert _s(ws, "half") == "" and _s(ws, "said")


def test_a_game_played_over_the_desk_s_page_stops_the_restore(tmp_path, monkeypatch):
    """The desk's Settings window draws nothing under a full-screen game, so
    its page sees none running once it draws again, and what was played would
    go with no copy kept. Going on is the person's, and keeps the save as it
    is by then."""
    import backups_ui
    import moy_backup
    ws = build_desktop_ws(tmp_path)
    game = Path(ws.carts_root) / "me.game.moy"
    game.mkdir()
    (game / "manifest.json").write_text('{"id": "me.game", "title": "Mine", "main": "main.py", "runtime": "python"}')
    (game / "main.py").write_text("def _draw():\n    cls(1)\n")
    ws.carts.rescan()
    ws.open_settings()
    ws.settings_layer.open_page("backups")
    ws.frame(1 / 30)
    _elsewhere(ws)
    (game / "main.py").write_text("def _draw():\n    cls(2)\n")
    ws.carts.rescan()
    _open_named(ws, "z.zip")
    _until(ws, "found")
    monkeypatch.setattr(backups_ui, "SLICE_MS", 0)
    _press(ws, "all_of_it")
    _frames(ws, 3)
    page = _page(ws)
    ws.open(next(c for c in ws.carts.all if c.get("id") == "me.game"))
    _frames(ws, 5)
    assert page.busy(), "it saw the game, and nothing is tried here"
    (game / "pmem.bin").write_bytes(b"\x07" * 64)       # the evening's progress
    ws.spine.exit_to_caller()
    _frames(ws, 1)
    assert not page.busy() and _s(ws, "said") == "The restore stopped: Mine was opened."
    assert _s(ws, "half").endswith(" stopped early. Nothing was changed.")
    assert "cls(2)" in (game / "main.py").read_text()
    monkeypatch.setattr(backups_ui, "SLICE_MS", 10 ** 6)
    _press(ws, "go_on")
    _until(ws, "list")
    assert "cls(1)" in (game / "main.py").read_text()
    kept = sorted(Path(moy_backup.backups_dir(ws.carts_root)).glob("before-restore-*.zip"))[-1]
    with zipfile.ZipFile(kept) as z:
        assert z.read("moybyte/carts/me.game.moy/pmem.bin") == b"\x07" * 64
