"""A tree app cart's root page compiled ahead of time (tools/uitree_compile.py
`compile_carts`): the image holds the page of each it is seeded with, filed
under its main's text (`uitree_aot.cart_key`), and a run finds it by the text
it runs (`player_tree.CartTree._compiled`), from source or from a compiled
copy, whose trailer names it.

On the boards' model (`test_frame_alloc._run`) each such cart is opened with
its page built and then loaded, and draws the same frame; a copy whose main a
person edited, and one whose old compiled copy lies beside the edited main,
build the page they have.
"""

import json
import shutil

import pytest

from test_frame_alloc import ROOT, _run
import test_uitree_aot  # noqa: F401  -- puts tools/ on the path

import uitree_aot
import uitree_compile as UC
from tools.mpy_cart import compile_cart

CARTS = [f.name for f in sorted((ROOT / "system_carts").glob("*.moy")) if UC.tree_cart(str(f))]

DRIVER = r'''
def pages(loop):
    import app_perms, moy_lcd, uitree_aot
    ws = loop.ws
    step = loop.step

    def steps(n):
        for _ in range(n):
            step()
    used = []
    real = uitree_aot.load

    def load(eng, x, blob):
        used.append(eng.compiled is not None)
        return real(eng, x, blob)
    uitree_aot.load = load
    steps(40)
    out = {}
    by = {}
    for c in ws.carts.all:
        by[c.get("title")] = c
        if c.get("title") in TITLES:
            app_perms.made_here(ws, c)          # a made cart's consent: its launch runs, not asks
    shots = {}
    for arm in ("warm", "built", "loaded"):
        for title in TITLES:
            uitree_aot.BLOBS = BLOBS if arm == "loaded" else {}
            del used[:]
            ws.open(by[title])
            steps(8)
            eng = ws.run.player.tree.engine
            got = {"used": list(used), "error": str(ws.cart_error), "mpy": ws.run.player.code is not None}
            for _ in range(2 * moy_lcd.nfbs()):     # every buffer holds the last picture, whichever came first
                ws.mark_dirty()
                step()
            shot = b"".join(sorted(bytes(moy_lcd.fb(i)) for i in range(moy_lcd.nfbs())))
            if arm == "built":
                shots[title] = shot
            elif arm == "loaded":
                a, row = shots[title], moy_lcd.WIDTH * 2
                got["moved"] = [y for y in range(len(a) // row)
                                if a[y * row:(y + 1) * row] != shot[y * row:(y + 1) * row]][:20]
                out[title] = got
            else:
                out["warm " + title] = got
            uitree_aot.BLOBS = {}
            ws.home.go_home()
            steps(6)
    print("RESULT " + json.dumps(out))
'''


def _twin(src, dst, title, edit=None, copy=False):
    """Cart `src` as another cart, `dst`, its main edited by `edit`, its
    compiled copy beside it (made before the edit) with `copy`."""
    if copy:
        compile_cart(src, dst)
    else:
        shutil.copytree(src, dst)
    man = json.loads((dst / "manifest.json").read_text())
    man.update(title=title, id="test." + title.lower().replace(" ", "_"))
    for key in ("system", "order"):
        man["moybyte"].pop(key, None)
    (dst / "manifest.json").write_text(json.dumps(man))
    if edit is not None:
        text = (dst / "main.py").read_text()
        assert edit[0] in text
        (dst / "main.py").write_text(text.replace(*edit))


EDIT = ('ui.label("{result}", face="result"', 'ui.label("= {result}", face="result"')


@pytest.fixture(scope="module")
def ran(tmp_path_factory, once):
    pages = UC.compile_carts("device").pages
    entries = dict((k, uitree_aot.entry(b)) for k, b in pages.items())
    titles = []

    def stage(dest):
        for name in CARTS:
            src = ROOT / "system_carts" / name
            title = json.loads((src / "manifest.json").read_text())["title"]
            _twin(src, dest / "carts" / ("test.%s.moy" % title.lower()), title + " src")
            _twin(src, dest / "carts" / ("test.%s_mpy.moy" % title.lower()), title + " mpy", copy=True)
        calc = ROOT / "system_carts" / "moybyte.calc.moy"
        _twin(calc, dest / "carts" / "test.mine.moy", "Mine", EDIT)
        _twin(calc, dest / "carts" / "test.mine_mpy.moy", "Mine mpy", EDIT, copy=True)
    for name in CARTS:
        title = json.loads((ROOT / "system_carts" / name / "manifest.json").read_text())["title"]
        titles += [title + " src", title + " mpy"]
    titles += ["Mine", "Mine mpy"]
    return once("cart_pages", lambda: _run(
        tmp_path_factory.mktemp("cart_pages"), entry="pages", stage=stage,
        more="import json\nTITLES = %r\nBLOBS = %r\n" % (titles, entries) + DRIVER,
        why="A cart's compiled page on the boards' MicroPython: this is its check there."))


def test_every_tree_app_an_image_is_seeded_with_has_its_page():
    got = UC.compile_carts("device")
    assert not got.skipped, got.skipped
    assert CARTS and len(got.pages) == len(CARTS)


def test_a_seeded_carts_page_loads_and_draws_its_built_frame(ran):
    info, text = ran
    assert "refused" not in text, text[-2000:]
    for title, got in info.items():
        if title.startswith("warm "):
            assert not got["used"], (title, got)
        elif not title.startswith("Mine"):
            assert got == {"used": [True], "error": "None", "mpy": title.endswith("mpy"), "moved": []}, (title, got)


def test_a_main_a_person_edited_builds_its_own_page(ran):
    info, _text = ran
    for title in ("Mine", "Mine mpy"):
        assert info[title] == {"used": [], "error": "None", "mpy": False, "moved": []}, info[title]


def test_a_cart_whose_page_asks_the_console_is_refused(tmp_path):
    """The names a console hands a cart are no part of its main's text."""
    cart = tmp_path / "asks.moy"
    _twin(ROOT / "system_carts" / "moybyte.calc.moy", cart, "Asks",
          ("            with ui.group(\"\"):\n", "            with ui.group(config[\"title\"]):\n"))
    with pytest.raises(NameError):
        UC.compile_cart(str(cart), UC.Compiled())
