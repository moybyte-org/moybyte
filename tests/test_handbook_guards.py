"""Drift guards and small-fixture parser tests for the Handbook (#356, #378).

Five drift guards:
  1. Every stored picture in docs/handbook/pictures/ equals its source
     re-rendered (`tools/handbook_pictures.py --check`, Moy from pixel_rig,
     chapter cards from first_game.md, recipe cards from example carts).
  2. Key hints in runtime/host/shortcuts.py agree with the real C bindings
     (`moy_ui.hint_keys`).
  3. Cheat sheets are generated from their canonical sources: chrome.NAMES
     (MOY64 palette), blocks_catalog.BUTTONS, and the blocks' categories.
  4. Every Do recipe's `example_cart` exists in system_carts/ and contains
     the mechanism the recipe quotes.
  5. Every `Try:` claim on a coding step is applied to its step's code and
     checked on the host Player.
"""

import json
import sys
from pathlib import Path

import pytest

from runtime import block_editor_ui, blocks_catalog, chrome, editor_ui
from runtime import handbook_book as hb
from runtime import handbook_source, host_canvas, shortcuts

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import handbook_pictures  # noqa: E402

BOOK = hb.Book()


# -- small-fixture parser tests for writer marks -------------------------------

def test_parser_handles_all_writer_marks_on_small_fixture():
    src = """# Sample

## My chapter
<!-- id=ch tab=paint card=ch1 example_cart=moybyte.star_catcher -->

A short hook before the first step.

Goal: draw a frog on {tab:paint}.

### First step
<!-- on=desk -->
On desk press {key:ok}.
<!-- /on -->
<!-- on=handheld -->
On handheld press {key:ok}.
<!-- /on -->

<!-- moy=cheer -->
Moy: Nice job! See [next](#ch).

Try: Change 1 to 2.
"""
    desk_prof = {"desk": True, "handheld": False, "touch": True, "keys": True,
                 "pad": False, "sd": True, "host": "keys", "moy_size": "close"}
    hh_prof = {"desk": False, "handheld": True, "touch": True, "keys": False,
               "pad": False, "sd": True, "host": "touch", "moy_size": "wide"}

    dp = handbook_source.pages(src, "fixture.md", profile=desk_prof)[0]
    hp = handbook_source.pages(src, "fixture.md", profile=hh_prof)[0]

    assert dp["id"] == "ch" and dp["card"] == "ch1" and dp["example_cart"] == "moybyte.star_catcher"
    assert len(dp["steps"]) == 2
    assert dp["steps"][0]["h"] == ""
    assert "short hook" in dp["steps"][0]["p"]
    assert dp["steps"][0]["goal"] == "draw a frog on Art."
    assert hp["steps"][0]["goal"] == "draw a frog on Sprites."
    assert "On desk press Enter." in dp["steps"][1]["p"]
    assert "On handheld" not in dp["steps"][1]["p"]
    assert "On handheld press A tap." in hp["steps"][1]["p"]
    assert "On desk" not in hp["steps"][1]["p"]
    assert dp["steps"][1]["moy"] == "cheer"
    assert "Nice job!" in dp["steps"][1]["moy_p"]
    assert dp["steps"][1]["ml"] == ["ch"]
    assert dp["steps"][1]["try"] == "Change 1 to 2."


def test_board_profile_excludes_other_boards_pages_and_shortcuts():
    s3 = handbook_source.profile_for_board("guition_s3")
    p4 = handbook_source.profile_for_board("guition_p4")

    s3_book = hb.Book(handbook_source.build(profile=s3))
    p4_book = hb.Book(handbook_source.build(profile=p4))

    assert not s3_book.has("desk") and not s3_book.has("junior")
    assert p4_book.has("desk") and p4_book.has("junior")

    # Shortcuts shows ONLY this board's column.
    s3_sc = s3_book.body("shortcuts")["s"]
    p4_sc = p4_book.body("shortcuts")["s"]
    assert len(s3_sc) == 1 and s3_sc[0]["h"] == "Touch screen"
    assert len(p4_sc) == 1 and p4_sc[0]["h"] == "Desk keyboard"

    # Real Moy pictures: every console carries the crisp 32x32 close set for
    # all 7 expressions (no cramped 16x16 wide set).
    for pose in handbook_source.MOY_POSES:
        assert s3_book.picture_size("moy_close_" + pose) == (32, 32)
        assert p4_book.picture_size("moy_close_" + pose) == (32, 32)
        assert s3_book.picture_size("moy_wide_" + pose) is None
        assert p4_book.picture_size("moy_wide_" + pose) is None

    # Every tip's moy expression in the Handbook is in MOY_POSES and has a picture.
    seen_poses = set()
    for pid in p4_book.ids:
        for st in p4_book.body(pid)["s"]:
            if st.get("moy_p"):
                pose = st.get("moy", "tip")
                assert pose in handbook_source.MOY_POSES, "%s: unknown moy pose %r" % (pid, pose)
                assert p4_book.picture_size("moy_close_" + pose) == (32, 32)
                seen_poses.add(pose)
    assert seen_poses == set(handbook_source.MOY_POSES)

    # An unknown <!-- moy=... --> mark fails the build loudly.
    with pytest.raises(ValueError, match="unknown moy pose"):
        handbook_source.pages("## X\n<!-- id=x -->\n### S\n<!-- moy=bogus -->\nMoy: hi\n", "bad.md")

    # No island / guardian / hand-drawn Moy pictures remain anywhere.
    for old in ("island_hero", "card_doodle", "card_zip", "card_grim",
                "card_boom", "card_cog", "moy_smile", "moy_tip", "strip_hero"):
        assert s3_book.picture_size(old) is None
        assert p4_book.picture_size(old) is None


# -- every console's book: it builds, and its keys are that console's ---------

def _console_boards():
    """The `[board] ota` id of every board whose image stages the Handbook
    (its board.toml keeps `handbook_data.py`), and the browser console."""
    import re
    out = []
    for toml in sorted((ROOT / "firmware").glob("*/board.toml")):
        txt = toml.read_text(encoding="utf-8")
        if '"handbook_data.py"' in txt:
            out.append(re.search(r'^ota\s*=\s*"([^"]+)"', txt, re.M).group(1))
    return out + ["web"]


# Words only one kind of console's keys use: a book for another names none.
_HOST_WORDS = {
    "keys": ("Super", "Ctrl+Shift", "Shift+F10"),
    "tdeck": ("Mic+", "trackball"),
    "pad": ("D-pad", "Start held"),
}


def _book_words(book):
    out = []
    for pid in book.ids:
        for st in book.body(pid)["s"]:
            out.extend(str(st.get(k, "")) for k in ("h", "p", "try", "moy_p", "goal", "py", "lua"))
    return "\n".join(out)


@pytest.mark.parametrize("board", _console_boards())
def test_each_consoles_book_builds_and_names_only_its_own_keys(board, capsys):
    """`tools/handbook_build.py check --board X` for every console: the book
    builds, its Shortcuts page is that console's one column, every {key:}
    reads as that console's keys, and no other console's key words show."""
    import handbook_build
    assert handbook_build.main(["handbook_build.py", "check", "--board", board]) == 0
    assert "handbook (%s):" % board in capsys.readouterr().out
    prof = handbook_source.profile_for_board(board)
    book = hb.Book(handbook_source.build(profile=prof))
    sc = book.body("shortcuts")["s"]
    assert [st["h"] for st in sc] == [dict(shortcuts.ALL_HOSTS)[prof["host"]]]
    words = _book_words(book)
    own = " ".join(st.get("p", "") for st in sc)        # this console's own keys
    assert "{key:" not in words and "{tab:" not in words
    for host, marks in _HOST_WORDS.items():
        for w in marks:
            if host != prof["host"] and w not in own:
                assert w not in words, "%s's book names %r, a %s key" % (board, w, host)


# -- Guard 1: stored pictures equal their re-rendered sources ------------------

def test_guard_every_stored_picture_matches_its_source():
    """Real Moy (from pixel_rig.py), chapter cards (ch1..ch5 from first_game.md),
    and recipe cards (do_* from example carts) match docs/handbook/pictures/
    byte-for-byte, with no stray pictures."""
    errs = handbook_pictures.check_pictures(include_console=False)
    assert not errs, "\n".join(errs)


# -- Guard 2: key hints come from the real bindings ----------------------------

def test_guard_key_hints_match_real_ui_bindings():
    """shortcuts.py's ROWS and ACTIONS agree with native moy_ui.hint_keys."""
    from runtime import ui_draw

    checks = (
        ("keys", "ok", "confirm", "Enter"),
        ("keys", "back", "back", "Esc"),
        ("keys", "menu", "menu", "Super"),
        ("keys", "more", "more", "M"),
        ("tdeck", "ok", "confirm", "Enter"),
        ("tdeck", "back", "back", "Backspace"),
        ("tdeck", "menu", "menu", "Mic"),
        ("tdeck", "more", "more", "M"),
        ("pad", "ok", "confirm", "A"),
        ("pad", "back", "back", "B"),
        ("pad", "menu", "menu", "Start"),
    )
    for host, act, c_act, token in checks:
        idx = ui_draw.INPUTS.index(host)
        bound = ui_draw._C.hint_keys(idx, c_act)
        assert bound, (host, c_act)
        phrase = shortcuts.action_phrase(act, host)
        assert token.lower() in phrase.lower(), (host, act, phrase, bound)
        assert bound.split()[0].lower() in phrase.lower(), (host, act, phrase, bound)


# -- Guard 3: cheat sheets are generated from their canonical sources ----------

def test_guard_cheat_sheets_match_palette_buttons_and_blocks_sources():
    colours_p = "\n".join(st.get("p", "") for st in BOOK.body("cheat.colours")["s"])
    by_idx = {}
    for name, idx in chrome.NAMES.items():
        if idx < 16 and idx not in by_idx:
            by_idx[idx] = name.replace("_", " ")
    for idx, label in by_idx.items():
        assert "%d %s" % (idx, label) in colours_p, (idx, label)

    keys_p = "\n".join(st.get("p", "") for st in BOOK.body("cheat.keys")["s"])
    for btn in blocks_catalog.BUTTONS:
        assert "'%s'" % btn in keys_p, btn
    assert "#boards" not in (ROOT / "docs" / "handbook" / "cheats.md").read_text(encoding="utf-8")

    blocks_p = "\n".join(st.get("p", "") for st in BOOK.body("cheat.blocks")["s"])
    assert sorted(handbook_source._BLOCKS_PY) == sorted(blocks_catalog.categories())
    for cid in blocks_catalog.categories():
        assert block_editor_ui.cat_word(cid) in blocks_p, cid

    # Every editor_ui.TABS id has a label on both handheld and desk.
    tabs = handbook_source.tab_labels()
    for tid in editor_ui.TABS:
        assert tabs["handheld"].get(tid) and tabs["desk"].get(tid), tid


# -- Guard 4: every recipe's example cart does what its page says it does -----

# Each recipe ends on what its `example_cart` does ("*Harpoon Pop* keeps your
# best score in pmem."): the code in that cart that makes the claim true.
_RECIPE_CART_CHECKS = {
    "walls": (r"world\.solid\(",),                                    # stops at a tile with flag 0
    "jump": (r"vy \+= ", r"fall\("),                                # off a ledge, gravity pulls
    "aabb": (r"basket_x <= star\.x <= basket_x \+ BASKET_W",),      # every star against the catcher
    "damage": (r"hunter\.safe = SAFE_TIME", r"hunter\.safe > 0"),   # a blink after every hit
    "particles": (r"spark\.fly\(",),                                # sparks on every catch
    "juice": (r"shake = \d",),                                      # shakes the screen
    "music": (r"\bbeep\(", r"\bsfx\("),                               # a note per letter, sounds over
    "title": (r'mode = "title"', r'mode = "over"'),                 # a title, play and a game over
    "camera": (r"\bcamera\(",),                                     # follows Moy
    "best": (r"best = pmem\(",),                                    # the best score in pmem
}
@pytest.mark.parametrize("pid", sorted(_RECIPE_CART_CHECKS))
def test_guard_every_recipe_example_cart_does_what_its_page_says(pid):
    """The recipe's `example_cart` is a seeded cart, its page names it by its
    title, and its code holds what the page says it does."""
    import re
    assert set(BOOK.pages("tricks")) == set(_RECIPE_CART_CHECKS)
    b = BOOK.body(pid)
    cid = b.get("cart", "")
    cart_dir = ROOT / "system_carts" / (cid + ".moy")
    assert cart_dir.is_dir(), (pid, cid)
    title = json.loads((cart_dir / "manifest.json").read_text(encoding="utf-8"))["title"]
    words = " ".join(st.get("p", "") for st in b["s"])
    assert title in words, (pid, title)
    src = (cart_dir / "main.py").read_text(encoding="utf-8")
    for pat in _RECIPE_CART_CHECKS[pid]:
        assert re.search(pat, src), "%s: %s has no %r" % (pid, cid, pat)


# -- Guard 5: every Try: claim on a coding step is applied and checked ---------

def _first_game_final_code():
    steps = BOOK.body("play")["s"]
    return [st["c"] for st in steps if st.get("c")][-1]


def _swap_lines(code, a, b):
    lines = code.splitlines()
    ia = next(i for i, l in enumerate(lines) if a in l)
    ib = next(i for i, l in enumerate(lines) if b in l)
    lines[ia], lines[ib] = lines[ib], lines[ia]
    return "\n".join(lines) + "\n"


def _sub(code, *pairs):
    """`code` with each (old, new) replaced: every old the Try names must be
    in the code, or the Try talks about code its step does not show."""
    for old, new in pairs:
        assert old in code, "the Try names %r, which its code does not hold" % old
        code = code.replace(old, new)
    return code


def _block(code, head):
    """The lines of `code` from the one that opens with `head` to the end of
    its indented body."""
    lines = code.splitlines()
    i = next(i for i, l in enumerate(lines) if l.strip().startswith(head))
    ind = len(lines[i]) - len(lines[i].lstrip())
    j = i + 1
    while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > ind):
        j += 1
    return "\n".join(l[ind:] for l in lines[i:j]).rstrip() + "\n"


def _indent(text, n):
    return "".join(" " * n + l + "\n" if l else "\n" for l in text.splitlines())


def _apply_try(pid, code):
    """The `Try:` of page `pid` done to `code`, or to the finished first game
    where it says so: `(the code after, whether the step's picture must
    change)`."""
    import re
    fg = _first_game_final_code()
    if pid == "hero":
        return _sub(code, (", 0, 2)", ", 0, 4)"), ("cls(12)", "cls(14)")), True
    if pid == "room":
        return _swap_lines(code, "map(", "spr("), True
    if pid == "move":
        twos = re.findall(r"(?<![\w.])2(?![\w.])", code)
        assert len(twos) == 4, twos
        return re.sub(r"(?<![\w.])2(?![\w.])", "4", code), False
    if pid == "sound":
        return _sub(code, ("range(5)", "range(20)")), True
    if pid == "play":
        return _sub(code, ("walk(ghost, 1, 0)", "walk(ghost, 2, 0)"),
                    ("walk(ghost, -1, 0)", "walk(ghost, -2, 0)"),
                    ("walk(ghost, 0, 1)", "walk(ghost, 0, 2)"),
                    ("walk(ghost, 0, -1)", "walk(ghost, 0, -2)"),
                    ("range(10)", "range(5)")), True
    if pid == "walls":
        # "its walk() is this check": the first game's walk() steps back off
        # the same four corners hits_wall() looks at
        walk = _block(fg, "def walk(")
        for corner in ("solid(a.x, a.y)", "solid(a.x + 7, a.y)", "solid(a.x, a.y + 7)",
                       "solid(a.x + 7, a.y + 7)"):
            assert corner in walk, corner
        return fg, False
    if pid == "jump":
        return _sub(code, ("0.4", "0.1"), ("-5", "-8")), True
    if pid == "aabb":
        return _sub(code, ("hero.y, 8, 8", "hero.y, 6, 6")), False
    if pid == "damage":
        return _sub(code, ("hero.safe = 45", "hero.safe = 90")), False
    if pid == "particles":
        # burst(), the spark lines of _update and _draw, and the call before
        # remove_actor(coin), copied into the first game
        upd = _block(code, "for s in actors('spark'):")
        drw = _block(code.split("def _draw")[1], "for s in actors('spark'):")
        c = _block(code, "def burst(") + "\n\n" + fg
        c = _sub(c, ("def _update(dt):\n", "def _update(dt):\n" + _indent(upd, 4)),
                 ("    draw_scene()\n", "    draw_scene()\n" + _indent(drw, 4)),
                 ("            remove_actor(coin)\n",
                  "            burst(coin.x, coin.y)\n            remove_actor(coin)\n"))
        return c + "\n\nburst(80, 60)\n", False
    if pid == "music":
        return _sub(fg, ("sfx(0)", "beep(730 - len(actors('coin')) * 40, 0.1)")), False
    if pid == "title":
        return _sub(code, ("        print('GAME OVER', 44, 56, 8)\n",
                           "        print('GAME OVER', 44, 56, 8)\n"
                           "        print('SCORE ' + str(score), 44, 72, 7)\n")), False
    if pid == "camera":
        return _sub(code, ("move_actor(actors('hero')[0], 2, 0)", "move_actor(actors('hero')[0], 4, 0)"),
                    ("i % 6", "i % 3")), True
    if pid == "best":
        return _sub(code, ("    print('BEST  ' + str(best), 40, 64, 10)\n",
                           "    print('BEST  ' + str(best), 40, 64, 10)\n"
                           "    if best == score:\n"
                           "        print('NEW BEST!', 40, 80, 10)\n")), True
    if pid == "v.line":
        return code + "".join("line(80, 60, %d, %d, 10)\n" % xy
                              for xy in ((80, 10), (150, 60), (80, 110), (10, 60))), True
    if pid == "v.circ":
        return code + "circ(80, 32, 18, 7)\ncirc(80, 14, 10, 7)\n", True
    if pid == "v.add_actor":
        return _sub(code, ("add_actor('hero', 1, 24, 56)\n",
                           "add_actor('hero', 1, 24, 56)\nadd_actor('ghost', 5, 130, 56)\n")), True
    if pid == "v.beep":
        return _sub(code, ("beep(440, 0.2)", "beep(262, 0.2)\nbeep(330, 0.2)\nbeep(392, 0.2)")), False
    return None, False


# Try: claims that are no one edit to code: a nudge to the console, the
# Paint tab or the map, a design brief, or an idea for the reader's own
# game. Named, so a new Try on code can never be skipped silently.
NON_CODE_TRIES = {
    "hello", "home", "playing", "paint",   # the console and its apps
    "hero", "room",                         # the Paint and Map tabs (their code Trys are checked)
    "play",                                 # pick a recipe
    "juice",                                # use all three in your first game
    "v.pal",                                # flash a hero red when it gets hit
}
TRIED_ON_CODE = {"hero", "room"}            # pages with a Paint or Map Try and a code Try


def _plays(tmp_path, code):
    """`code` as a whole cart on the host Player: ten frames, no error."""
    from ws_helpers import build_ws_with_cart
    ws = build_ws_with_cart(tmp_path, code, title="Try", type="game")
    for _ in range(10):
        ws.frame(1 / 30)
    assert ws.cart_error is None, ws.cart_error


def test_guard_every_try_claim_on_code_is_applied_and_runs_on_player(tmp_path):
    """Every `Try:` on a page with code is done to its step's code (or to the
    first game, where it says so): the edit finds what the Try names, the
    step's picture changes where the Try says it shows, and the code after
    plays on the host Player as a cart."""
    cv = host_canvas.make_canvas(320, 240)
    checked = 0
    for pid in BOOK.ids:
        steps = BOOK.body(pid)["s"]
        code_steps = [st for st in steps if st.get("c")]
        for i, st in enumerate(steps):
            if not st.get("try"):
                continue
            if pid in NON_CODE_TRIES and pid not in TRIED_ON_CODE:
                continue
            base = st.get("c") or (code_steps[-1]["c"] if code_steps and pid not in NON_CODE_TRIES else "")
            if not base:
                assert pid in NON_CODE_TRIES, "unaccounted Try on %s[%d]: %s" % (pid, i, st["try"])
                continue
            after, shows = _apply_try(pid, base)
            assert after is not None, "no check for the Try on %s[%d]: %s" % (pid, i, st["try"])
            frames = st.get("f") or (code_steps[-1].get("f", 1) if code_steps else 1)
            before_px = host_canvas.indices_of(hb.run(cv, base, frames, BOOK))
            after_px = host_canvas.indices_of(hb.run(cv, after, frames, BOOK))
            assert len(after_px) == hb.STAGE_W * hb.STAGE_H, (pid, i)
            if shows:
                assert after_px != before_px, "the Try on %s[%d] changes nothing on its stage" % (pid, i)
            if "def _" in after:
                _plays(tmp_path / ("%s_%d" % (pid, i)), after)
            checked += 1
    assert checked >= 17, checked
