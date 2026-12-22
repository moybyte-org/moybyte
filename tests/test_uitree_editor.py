"""The Editor's half of `uitree`: the document a `ui.doc` declares
(native/moy_uitree/moy_uitree_doc.h, `moy_uitree.Doc`) under its verbs, and the C engine's placed
kinds (`uitree_c.CEditorEngine`) hosting an app built from tabs, a text
editor, a find strip, a popover hung from the caret and panes, on every
size the shell goldens draw."""

import gc
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))

import uitree_parity as P  # noqa: E402
import test_shell_goldens as G  # noqa: E402

SIZES = sorted({(c["sys_size"], c["font_scale"], c["windowed"]): name
                for name, c in sorted(G.CONFIGS.items(), reverse=True)}.values())


def _buf(text="a = 1\nb = 2\n", lang="python"):
    from moy_uitree import Doc
    return Doc(text, 80, 40, lang=lang)


def _at(d):
    return d.field("line"), d.field("col")


def test_typing_is_one_burst_that_one_undo_takes_back():
    d = _buf()
    assert _at(d) + (d.field("lines"),) == (1, 1, 3)
    assert not d.can_undo and not d.can_redo
    for c in b"xy":
        assert d.type(c)
    assert d.text().startswith("xya = 1") and d.can_undo
    assert d.undo() and d.text() == "a = 1\nb = 2\n"
    assert d.can_redo and d.redo() and d.text().startswith("xya")


def test_enter_and_punctuation_close_a_burst():
    d = _buf("")
    for c in b"ab.cd":
        d.type(c)
    assert d.text() == "ab.cd"
    d.undo()
    assert d.text() == "ab."
    d.undo()
    assert d.text() == ""


def test_find_counts_against_the_caret_and_moves_it():
    d = _buf("x\nx x\nx\n")
    d.find_q = "x"
    assert d.count() == (1, 4)
    assert d.seek("x", True)
    assert _at(d) == (2, 1) and d.field("match") == 2
    d.goto_row(2, 0)
    assert _at(d) + (d.field("match"),) == (3, 1, 4)


def test_go_place_select_and_the_word_before_the_caret():
    d = _buf("def spawn():\n    spa\n")
    d.goto_row(1, 7)
    assert _at(d) == (2, 8) and d.field("word") == "spa"
    d.step("complete", "spawn")
    assert d.text().splitlines()[1] == "    spawn"
    d.select(1, 1, 1, 4)
    assert d.field("sel") == 3
    d.place_at(1, 99)
    assert _at(d) + (d.field("sel"),) == (1, 13, 0)
    assert d.def_symbols() == [("spawn", 0)]


def test_set_text_clears_the_journal():
    d = _buf()
    d.type(ord("z"))
    d.step("set_text", "new\n")
    assert d.text() == "new\n" and not d.can_undo and d.field("lines") == 2


def test_a_handler_changes_a_document_only_through_its_verbs():
    import uitree as S
    import uitree_editor_app as E
    S._NOW.building = False
    with pytest.raises(S.UIError) as e:
        E.s.code.line = 3
    assert e.value.code == "S03"
    with pytest.raises(S.UIError) as e:
        E.s.code.no_such
    assert e.value.code == "S04"


def test_app_layer_takes_only_an_engine_class():
    import uitree as S
    import uitree_app
    import uitree_editor
    import uitree_editor_app as E
    cls = E.layer()
    assert cls.ENGINE == (uitree_editor.Engine,)
    with pytest.raises(S.UIError) as e:
        uitree_app.app_layer("x", "X", E.build, engine=object)
    assert e.value.code == "N01"


def _open(seen):
    import uitree_editor_app as E

    def opened(ws):
        seen["app"] = P.host(ws, E.layer())
    return opened


@pytest.mark.parametrize("config", SIZES)
def test_an_editor_app_types_finds_completes_and_plays(config, tmp_path):
    """The text editor takes typed keys and arrows with no app code, Ctrl+F
    opens the find strip whose field searches as it is typed and Back
    closes it, Ctrl+E hangs completion from the caret's word and A uses
    the row, and Play marks a syntax error's line."""
    import uitree_editor_app as E
    seen = {}
    script = ["k:down", "k:down", "k:right", "k:right", "k:right", "k:right",
              "t:\x06", "t:x", "back",
              "k:down", "k:down", "k:down", "k:down", "k:down", "k:down", "k:down",
              "t:\x0dsp", "t:\x05", "k:a",
              "t:(", "t:\x12"]
    fs = P.frames(config, _open(seen), script, str(tmp_path / "carts"))
    eng = seen["app"].engine
    trace = eng.trace_text()
    assert type(eng).__name__ == "CEditorEngine"
    assert "action  find " in trace and "action  find_close from back on row 'find_strip'" in trace, trace
    assert "action  complete_open" in trace and "action  complete" in trace, trace
    assert "action  play" in trace and E.s.played == 1, trace
    lines = E.s.code.text().splitlines()
    assert lines[9:] == ["", "spr(    spr(1, x, 110)"], (lines, trace)       # Enter, "sp", completed, "("
    assert len(E.s.marks) == 1 and E.s.marks[0].kind == "error", trace
    assert not E.s.finding and not E.s.completing
    for i in (1, 7, 8, 9, 17, 18, 19, 20, 21):      # each of these steps drew a new frame
        assert fs[i].buf != fs[i - 1].buf, (i, fs[i].step, trace)


@pytest.mark.parametrize("config", [c for c in SIZES if G.CONFIGS[c]["windowed"]])
def test_a_desk_editor_lays_its_panes_and_keeps_the_held_size(config, tmp_path):
    import uitree_editor_app as E
    seen = {}
    P.frames(config, _open(seen), ["f:1"], str(tmp_path / "carts"))
    eng = seen["app"].engine
    assert "code_pane" in [p.key for p, _r in eng.pane_order] and eng.view("code") is not None
    (sid, divs), = eng.dividers.items()
    assert sid == "split:code_pane/side" and len(divs) == 1
    assert E.s.side_w is None


# -- a burst keeps one line, and the whole text only when a change reaches past it ---------------

def _applied(pre, op):
    _kind, pos, cut, put = op
    assert pre[pos:pos + len(cut)] == cut, (pos, cut, pre[pos:pos + len(cut) + 8])
    return pre[:pos] + put + pre[pos + len(cut):]


def _an_edit(rnd, d):
    """One edit of the buffer's own verbs (no runs), in a line or across
    several."""
    n = len(d.text().split("\n"))
    pick = rnd.randrange(16)
    if pick < 5:
        d.insert(rnd.choice("xyz_ (é☃"))
    elif pick == 5:
        d.backspace()
    elif pick == 6:
        d.delete()
    elif pick == 7:
        d.newline()
    elif pick == 8:
        d.delete_word(rnd.choice((-1, 1)))
    elif pick == 9:
        d.insert_text(rnd.choice(("one", "two\nthree", "\n", "é\n\n☃")))
    elif pick == 10:
        d.place(rnd.randrange(6), rnd.randrange(n), False)
        d.move(rnd.randrange(-2, 3), rnd.randrange(-3, 4), True)
        d.delete_selection()
    elif pick == 11:
        d.set_line(rnd.randrange(n), rnd.choice(("", "set = 1", "é")))
    elif pick == 12:
        rnd.choice((d.indent_selection, d.outdent_selection, d.duplicate_lines, d.cut_line))()
    elif pick == 13:
        d.place(0, rnd.randrange(n), False)
        d.move(rnd.randrange(0, 3), 0, True)
        rnd.choice((d.indent_selection, d.outdent_selection))()
        d.clear_select()
    elif pick == 14:
        d.complete("word")
    else:
        d.place(rnd.randrange(8), rnd.randrange(n), False)


@pytest.mark.parametrize("seed", range(40))
def test_a_bursts_op_is_the_texts_change_whatever_it_reached(seed):
    """A burst opened anywhere and closed after any edits hands the one op
    that turns the text it found into the text that stands, and undo puts
    that text back: in the line it began on, and past it."""
    import random
    rnd = random.Random(seed)
    text = "\n".join(rnd.choice(("", "a = 1", "  if b:", "é = '☃'", "    x.y(z)")) for _ in range(rnd.randrange(1, 9)))
    d = _buf(text)
    for _ in range(30):
        d.place(rnd.randrange(8), rnd.randrange(len(d.text().split("\n"))), False)
        pre = d.text()
        assert d.burst_open() and not d.pending()
        for _ in range(rnd.randrange(1, 6)):
            _an_edit(rnd, d)
            assert d.pending() == (d.text() != pre)
        now = d.text()
        op = d.take_burst()
        if op is None:
            assert now == pre
        else:
            assert _applied(pre, op) == now
            assert op[2][:1] != op[3][:1] and op[2][-1:] != op[3][-1:] or not (op[2] and op[3]), op
    # the document's own runs and undo, over the same edits
    d = _buf(text)
    texts = [d.text()]
    for _ in range(40):
        pick = rnd.randrange(10)
        if pick < 6:
            d.type(ord(rnd.choice("ab c.\r\b\x7f")))
        elif pick == 6:
            d.word_delete(rnd.choice((-1, 1)))
        elif pick == 7:
            d.step(rnd.choice(("indent", "outdent", "duplicate", "cut")))
        elif pick == 8:
            d.step("insert", rnd.choice(("q", "r\ns")))
        else:
            d.place(rnd.randrange(8), rnd.randrange(len(d.text().split("\n"))), False)
        if d.text() != texts[-1]:
            texts.append(d.text())
    while d.undo():
        assert d.text() in texts
    assert d.text() == text


def test_a_word_typed_in_a_long_file_copies_its_line_never_the_file():
    """The first key of a burst and the burst's end, on a long file: what
    they hold is the caret's line, so no key pays for the file's size. An
    Enter in the burst takes the whole text once."""
    import moy_uitree
    line = "value = compute(alpha, beta)  # a line of code as long as most\n"
    d = _buf(line * 600)
    d.goto_row(300, 4)
    gc.collect()                        # no earlier test's buffer is freed inside the reading
    live = moy_uitree.mem()[0]
    moy_uitree.peak_reset()
    for ch in "word":
        assert d.type(ord(ch))
    d.close_burst()
    assert moy_uitree.mem()[1] - live < 8 * len(line), "a typed word held more than its line"
    assert d.can_undo and d.undo() and d.text() == line * 600
    d.goto_row(300, 4)
    assert d.burst_open()
    d.insert("x")
    moy_uitree.peak_reset()
    d.newline()                         # the change reaches past the line: the whole text is kept
    assert moy_uitree.mem()[1] - live > 600 * len(line)
    op = d.take_burst()
    assert op[2:] == ("", "x\n") and op[1] == 300 * len(line) + 4
