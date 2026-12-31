"""What an on-glass suite takes off a console's store (tools/push_cart.py, WHAT
A TOOL MAY TAKE OFF A STORE): its own pushes and an earlier session's that
nobody worked on since, and never a cart a person made out of one. The board's
own code runs here over a folder, and the carts are copied, written and
journaled by the store's (runtime/carts)."""

import os
import shutil
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
import glass_over  # noqa: E402
import on_glass  # noqa: E402
import push_cart  # noqa: E402
from runtime import pkg, shell_servers  # noqa: E402
from runtime.carts import cart_index, moy_carts, moy_journal  # noqa: E402

FORM = ROOT / "tests" / "fixtures" / "uitree_lua" / "form.moy"
GAME = ROOT / "system_carts" / "moybyte.brick_siege_lua.moy"


class Console:
    """A board that runs what it is sent, over the carts folder `root`."""

    def __init__(self, root):
        self.root = root
        carts = types.SimpleNamespace(synced=lambda: [], all=[])
        self.ws = types.SimpleNamespace(carts_root=str(root), carts=carts, consent=None, _g={})
        self.ws._g["ws"] = self.ws

    def pyval(self, expr, timeout=0, strict=False):
        return eval(expr, {"ws": self.ws})

    def pyexec(self, code, timeout=0, strict=False):
        exec(code, self.ws._g)
        return True

    def carts(self):
        return sorted(p.name for p in self.root.iterdir())


@pytest.fixture
def console(tmp_path, monkeypatch):
    """A console with one cart of its owner's, its removal a plain one."""
    root = tmp_path / "moybyte" / "carts"
    (root / "doom.moy").mkdir(parents=True)

    def removed(_inst, *folders):
        for f in folders:
            shutil.rmtree(root / f)
        return ()
    monkeypatch.setattr(pkg, "removed", removed)
    monkeypatch.setattr(pkg, "through", lambda steps: steps)
    monkeypatch.setattr(shell_servers, "ShellInstall", lambda ws: None)
    recorded = {}
    monkeypatch.setattr(cart_index, "load_record", lambda r: recorded)
    for name, mod in (("pkg", pkg), ("shell_servers", shell_servers), ("cart_index", cart_index)):
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setattr(push_cart, "raw_link", lambda b, ser: None)

    def push_files(b, local, names, dest, link):
        for n in names:
            os.makedirs(os.path.dirname(os.path.join(dest, n)), exist_ok=True)
            shutil.copyfile(local[n], os.path.join(dest, n))
    monkeypatch.setattr(push_cart, "push_files", push_files)
    monkeypatch.setattr(push_cart, "TAKEN", [])
    monkeypatch.setattr(glass_over.RUN, "stored", [])
    b = Console(root)
    b.recorded = recorded
    b.session = lambda name: monkeypatch.setenv(push_cart.SUITE, name)
    b.session("first")
    return b


def _push(b, local, folder=None):
    folder = folder or local.name
    on_glass._push_folder(b, ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b", str(local),
                          str(b.root / folder))
    return moy_carts.load(str(b.root / folder))


def _next(b):
    """The next session opens: what it finds after its sweep."""
    b.session("next")
    b.before = on_glass.take_store(b)
    return b.before


def _said():
    return "\n".join(glass_over.RUN.stored)


def test_a_killed_sessions_push_goes_at_the_next_opening(console):
    _push(console, FORM)
    _push(console, GAME)
    moy_carts.save_pmem(moy_carts.load(str(console.root / GAME.name)), [7] * 256)
    (console.root / GAME.name / "thumbs").mkdir()
    (console.root / GAME.name / "thumbs" / "a.moyimg").write_text("played, not worked on")
    assert _next(console) == ["doom.moy"]
    assert _said() == "at the opening, taken off: form.moy, " + GAME.name


def test_a_copy_made_on_the_console_stays_at_the_opening_and_at_the_close(console):
    cart = _push(console, GAME)
    copy = moy_carts.duplicate(cart, str(console.root), "My Bricks")
    folder = os.path.basename(copy["path"])
    assert folder.startswith("local.")
    assert (console.root / folder / push_cart.MARK).exists(), "the console's copy carries the mark"
    on_glass.give_store_back(console, ["doom.moy"], push_cart.store_id(console))
    assert console.carts() == ["doom.moy", folder]
    assert "at the close, taken off: " + GAME.name in _said()
    assert "left for somebody to look at: %s (its mark names %s)" % (folder, GAME.name) in _said()
    assert _next(console) == ["doom.moy", folder] and console.carts() == ["doom.moy", folder]


def _typed(b, cart):
    moy_carts.save_code(cart, moy_carts.source_text(cart) + "\n-- mine")


def _journaled(b, cart):
    moy_journal.journal_append(cart["path"], cart["main"], moy_carts.source_text(cart))


def _drew(b, cart):
    moy_carts.save_sprites(cart, "1" * 64)


def _mapped(b, cart):
    moy_carts.save_map(cart, "01" * 32)


def _blocks(b, cart):
    (b.root / os.path.basename(cart["path"]) / "blocks.json").write_text("{}")


def _scene(b, cart):
    moy_carts.save_scene(cart, "mine", "moyscene 1\n")


def _sounds(b, cart):
    (b.root / os.path.basename(cart["path"]) / "sounds.json").write_text("{}")


def _titled(b, cart):
    man = Path(cart["path"]) / "manifest.json"
    man.write_text(man.read_text().replace("Brick", "Brock"))


@pytest.mark.parametrize("work", [_typed, _journaled, _drew, _mapped, _blocks, _scene, _sounds, _titled])
def test_a_pushed_cart_a_person_worked_on_stays_and_is_named(console, work):
    work(console, _push(console, GAME))
    kept = {p: p.read_bytes() for p in (console.root / GAME.name).rglob("*") if p.is_file()}
    assert _next(console) == ["doom.moy", GAME.name]
    assert "at the opening, left for somebody to look at: %s (" % GAME.name in _said()
    # ...nor does anything the session does after reach it: a check's removal, a push, the close.
    push_cart.remove_folders(console, [GAME.name])
    with pytest.raises(push_cart.KeptFolder, match="somebody may have worked on it"):
        _push(console, GAME)
    on_glass.give_store_back(console, console.before, push_cart.store_id(console))
    assert "taken off" not in _said()
    assert {p: p.read_bytes() for p in (console.root / GAME.name).rglob("*") if p.is_file()} == kept


def test_the_session_takes_back_all_it_pushed_itself_worked_on_or_not(console):
    _typed(console, _push(console, GAME))
    _push(console, FORM)
    push_cart.remove_folders(console, [FORM.name])          # by the check
    on_glass.give_store_back(console, ["doom.moy"], push_cart.store_id(console))
    assert console.carts() == ["doom.moy"]
    assert glass_over.RUN.stored == ["by the checks, taken off: form.moy",
                                     "at the close, taken off: " + GAME.name]


def test_a_name_the_console_gives_goes_only_in_the_session_that_made_it(console):
    """The journey's: the check makes the game on the console and says so."""
    push_cart.install(console, push_cart.HELPERS + push_cart.STORE)
    for title in ("One", "Two"):
        moy_carts.new_from_template(str(console.root), title)
    on_glass.mark_pushed(console, str(console.root / "local.one.moy"))
    push_cart.remove_folders(console, ["local.one.moy", "local.two.moy"])
    assert console.carts() == ["doom.moy", "local.two.moy"], "the one nobody marked stays"
    on_glass.mark_pushed(console, str(console.root / "local.two.moy"))
    assert _next(console) == ["doom.moy", "local.two.moy"], "an earlier session's is not taken"
    assert "local.two.moy (a name the console gives)" in _said()


@pytest.mark.parametrize("text", ["1", "", "{", "[]", '{"by": "first"}'])
def test_a_mark_that_names_no_folder_proves_nothing(console, text):
    _push(console, FORM)
    (console.root / FORM.name / push_cart.MARK).write_text(text)
    for _ in range(2):
        assert _next(console) == ["doom.moy", FORM.name]
    assert "form.moy (its mark names no folder)" in _said()
    push_cart.remove_folders(console, [FORM.name], named=True)
    assert console.carts() == ["doom.moy"], "a person named it"


def test_a_push_cut_short_and_an_install_stay(console):
    push_cart.make_folder(console, str(console.root / "half.moy"))
    _push(console, FORM)
    console.recorded[FORM.name] = {}
    assert _next(console) == ["doom.moy", FORM.name, "half.moy"]
    assert "form.moy (an install), half.moy (nothing says what was pushed)" in _said()


def test_a_bench_name_goes_unmarked_but_not_once_it_was_edited(console):
    import glass_leftovers as gl
    for f in gl.BENCH[:2]:
        shutil.copytree(FORM, console.root / f)
    _journaled(console, moy_carts.load(str(console.root / gl.BENCH[1])))
    assert _next(console) == ["doom.moy", gl.BENCH[1]]
    assert "taken off: " + gl.BENCH[0] in _said() and gl.BENCH[1] + " (edited)" in _said()


def test_a_script_takes_what_it_names_and_not_a_copy_of_it(console, monkeypatch):
    monkeypatch.delenv(push_cart.SUITE)
    cart = _push(console, GAME)
    assert (console.root / GAME.name / push_cart.HAND).exists()
    copy = os.path.basename(moy_carts.duplicate(cart, str(console.root), "My Bricks")["path"])
    _typed(console, cart)
    assert push_cart.remove_folders(console, [GAME.name, copy]) == []
    assert console.carts() == ["doom.moy", copy]


def test_the_digest_of_a_push_is_the_boards_of_the_folder(console):
    push_cart.install(console, push_cart.HELPERS + push_cart.STORE)
    for local in (FORM, GAME, ROOT / "system_carts" / "moybyte.star_catcher.moy"):
        _push(console, local)
        files = {n: str(local / n) for n in push_cart.cart_files(str(local))}
        assert console.ws._g["_holds"](str(console.root / local.name)) == push_cart.holds(files)


def test_the_run_says_what_became_of_the_store(tmp_path):
    """At its end, in the log, and in its XML for the pass's table."""
    import subprocess
    import suite_counts
    (tmp_path / "conftest.py").write_text(
        "import sys\nsys.path.insert(0, %r)\nimport glass_over, pytest\n"
        "def pytest_configure(config): config.pluginmanager.register(glass_over)\n"
        "@pytest.fixture(scope='session', autouse=True)\n"
        "def store():\n    glass_over.stored('at the opening, taken off: a.moy')\n    yield\n"
        "    glass_over.stored('at the close, taken off: b.moy')\n" % str(ROOT / "tests"))
    (tmp_path / "test_one.py").write_text("def test_one(): pass\n")
    xml = tmp_path / "x.xml"
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml",
                          str(xml), str(tmp_path)], capture_output=True, text=True, cwd=str(tmp_path))
    lines = ["at the opening, taken off: a.moy", "at the close, taken off: b.moy"]
    assert run.returncode == 0 and all("\nthe store " + ln in run.stdout for ln in lines), run.stdout
    assert suite_counts.junit_counts(str(xml)).store == lines
