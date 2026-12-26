"""A FILE THAT IS THERE AND WILL NOT READ IS NO EMPTY FILE.

What a person cannot get back is read, changed and written whole: the
settings with their consent records, an app's prefs and keys, the record of
installed carts and of removed ones. One read of each fails here (EACCES, as
a card's error or no memory for the open would), a change is asked meanwhile,
and the file still holds everything after. "No such file" alone starts one
anew. The paired browsers' file is tests/test_web_signin.py's, the Wi-Fi
networks' tests/test_wifi.py's and tests/test_page_wifi.py's, the store's
readers' tests/test_moy_store.py's.
"""

import contextlib
import os
from pathlib import Path

import pytest

from runtime import moy_carts, moy_docs
from ws_helpers import build_ws

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")


@contextlib.contextmanager
def unread(path):
    """`path` and its backup unreadable for the block."""
    path = Path(path)
    both = [p for p in (path, path.parent / (".%s.moybak" % path.name)) if p.exists()]
    for p in both:
        p.chmod(0)
    try:
        yield
    finally:
        for p in both:
            if p.exists():
                p.chmod(0o600)


@pytest.fixture
def root(tmp_path):
    r = str(tmp_path / "carts")
    moy_docs.ensure_dirs(r)
    return r


@pytest.mark.parametrize("save", ["now", "behind", "steps"])
def test_the_settings_keep_what_a_failed_read_did_not_give(root, save):
    kept = {"theme": "blocks", "consent": {"app": ["mic"]}, "volume": 3}
    moy_docs.save_system(kept, root)
    path = moy_docs.system_store_path(root)
    before = Path(path).read_bytes()

    def write(rows):
        text = moy_docs.settings_text(rows)
        if save == "now":
            moy_docs.save_system_file(text, root)
        elif save == "behind":
            moy_docs.save_system_behind(text, root)
            assert moy_docs.system_saved(root, True)
        else:
            for _ in moy_docs.save_system_steps(lambda: text, root):
                pass

    with unread(path):
        assert moy_docs.load_system(root) == {}
        moy_docs.mark_setup(root)
        with pytest.raises(OSError):
            write({"volume": 7})
    assert Path(path).read_bytes() == before
    write({"volume": 7})
    assert moy_docs.load_system(root) == dict(kept, volume=7)
    write({"volume": 7})
    assert moy_docs.load_system(root) == {"volume": 7}, "read again, a save is the whole file"


def test_a_console_started_on_unread_settings_saves_its_change_over_none_of_them(tmp_path):
    ws = build_ws(tmp_path)
    ws.system.set("theme", "blocks")
    assert ws.prefs._flush()
    root = ws.carts_root
    path = moy_docs.system_store_path(root)
    had = moy_docs.load_system(root)
    assert had["theme"] == "blocks"
    with unread(path):
        ws.prefs.load()
        assert ws.system.get("theme") is None
        ws.system.set("volume", 2)
        assert not ws.prefs._flush(), "kept to be saved later"
    assert moy_docs._read(path) == moy_docs.settings_text(had)
    ws.system.set("volume", 5)
    assert ws.prefs._flush()
    assert moy_docs.load_system(root) == dict(had, volume=5)


def test_an_app_s_prefs_keep_what_a_failed_read_did_not_give(root):
    moy_docs.save_prefs_file("app", moy_docs.settings_text({"best": 9, "name": "Moy"}), root)
    path = moy_docs.prefs_path("app", root)
    before = Path(path).read_bytes()
    with unread(path):
        assert moy_docs.load_prefs(root) == []
        for text in (moy_docs.settings_text({"name": "New"}), ""):
            with pytest.raises(OSError):
                moy_docs.save_prefs_file("app", text, root)
    assert Path(path).read_bytes() == before
    moy_docs.save_prefs_file("app", moy_docs.settings_text({"name": "New"}), root)
    (_ns, text), = moy_docs.load_prefs(root)
    assert moy_docs.parse_settings(text) == {"best": 9, "name": "New"}


def test_an_app_s_key_is_never_made_anew_over_one_that_will_not_read(root):
    from runtime import app_keys
    mine = app_keys.make(root, "mesh", "node")
    path = Path(app_keys._path(root, "mesh", "node"))
    with unread(path):
        with pytest.raises(OSError):
            app_keys.make(root, "mesh", "node")
    assert app_keys.make(root, "mesh", "node") == mine
    path.rename(str(path) + app_keys.PART)      # a cut between the remove and the rename
    assert app_keys.make(root, "mesh", "node") == mine


def test_the_shelf_s_records_are_never_begun_anew_over_ones_that_will_not_read(root):
    from runtime import cart_index, moy_seed
    cart_index.save_record(root, {"a.moy": {"id": "a"}})
    path = moy_docs._sibling_path(root, cart_index.RECORD_NAME)
    with unread(path):
        with pytest.raises(OSError):
            cart_index.load_record(root)
    assert cart_index.load_record(root) == {"a.moy": {"id": "a"}}
    moy_seed.note_removed(root, "moybyte.sakura_lua.moy")
    before = moy_seed.load_removed(root)
    assert before
    with unread(moy_docs._sibling_path(root, "system/removed")):
        with pytest.raises(OSError):
            moy_seed.note_removed(root, "moybyte.coin_quest.moy")
        assert moy_seed.unremoved([{"title": "Sakura Lua"}], root) == []
    assert moy_seed.load_removed(root) == before
    assert moy_carts.addon_removed(root) is False


def test_the_browser_s_error_numbers_become_the_store_s():
    """emscripten numbers its errors its own way (ENOENT is 44): each the
    store names is translated where it comes in (`px_err`), or a browser
    takes every file never written for one that will not read, and saves
    nothing."""
    import re
    root = Path(__file__).resolve().parents[1] / "native" / "moy_store"
    named = set(re.findall(r"^#define MOY_(E[A-Z]+) \d+$", (root / "moy_vol.h").read_text(), re.M))
    text = (root / "moy_vol.c").read_text()
    body = text[text.index("static int px_err(void) {"):]
    body = body[:body.index("\n}\n")]
    assert "ENOENT" in named
    assert set(re.findall(r"case (E[A-Z]+): return MOY_\1;", body)) == named
