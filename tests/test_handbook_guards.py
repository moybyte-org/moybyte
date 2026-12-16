"""Drift guards and small-fixture parser tests for the Handbook (#356, #378).

Five drift guards:
  1. Every stored picture in docs/handbook/pictures/ equals its source
     re-rendered (`tools/handbook_pictures.py --check`, Moy from pixel_rig,
     chapter cards from first_game.md, recipe cards from example carts).
  2. Key hints in runtime/host/shortcuts.py agree with the real C bindings
     (`moy_ui.hint_keys`).
  3. Cheat sheets are generated from their canonical sources: chrome.NAMES
     (MOY64 palette), blocks_catalog.BUTTONS, and editor_part.CATS.
  4. Every Do recipe's `example_cart` exists in system_carts/ and contains
     the mechanism the recipe quotes.
  5. Every `Try:` claim on a coding step is applied to its step's code and
     checked on the host Player.
"""

import json
import sys
from pathlib import Path

import pytest

from runtime import blocks_catalog, chrome, editor_part, editor_ui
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

    # Real Moy pictures are size-matched: wide on S3, close on P4.
    assert s3_book.picture_size("moy_wide_tip") == (16, 16)
    assert s3_book.picture_size("moy_close_tip") is None
    assert p4_book.picture_size("moy_close_tip") == (32, 32)
    assert p4_book.picture_size("moy_wide_tip") is None

    # No island / guardian / hand-drawn Moy pictures remain anywhere.
    for old in ("island_hero", "card_doodle", "card_zip", "card_grim",
                "card_boom", "card_cog", "moy_smile", "moy_tip", "strip_hero"):
        assert s3_book.picture_size(old) is None
        assert p4_book.picture_size(old) is None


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
    for _cid, label in editor_part.CATS:
        assert label in blocks_p, label

    # Every editor_ui.TABS id has a label on both handheld and desk.
    tabs = handbook_source.tab_labels()
    for tid in editor_ui.TABS:
        assert tabs["handheld"].get(tid) and tabs["desk"].get(tid), tid


# -- Guard 4: every recipe's example cart exists and contains quoted code ------

_RECIPE_CART_CHECKS = {
    "walls": ("fget(", "mget("),
    "jump": ("vy",),
    "aabb": ("hit",),
    "damage": ("invuln",),
    "particles": ("spark",),
    "juice": ("shake",),
    "music": ("sfx(", "beep(", "music"),
    "title": ("state",),
    "camera": ("camera(",),
    "best": ("pmem(",),
}


def test_guard_every_recipe_example_cart_exists_and_contains_quoted_code():
    tricks = BOOK.pages("tricks")
    assert set(tricks) == set(_RECIPE_CART_CHECKS)
    for pid in tricks:
        b = BOOK.body(pid)
        cid = b.get("cart", "")
        cart_dir = ROOT / "system_carts" / (cid + ".moy")
        assert cart_dir.is_dir(), (pid, cid)
        manifest = json.loads((cart_dir / "manifest.json").read_text(encoding="utf-8"))
        assert manifest.get("title"), cid
        src = (cart_dir / "main.py").read_text(encoding="utf-8")
        for needle in _RECIPE_CART_CHECKS[pid]:
            assert needle in src, "%s: %s missing %r" % (pid, cid, needle)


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


def _apply_try(pid, code):
    """Apply the `Try:` edit for page `pid` to `code` (or to the finished first
    game where the Try says 'in your first game'). Returns `(mutated_code, expect_diff)`."""
    if pid == "hero":
        c = code.replace(", 2)", ", 4)").replace("cls(12)", "cls(14)")
        assert c != code
        return c, True
    if pid == "room":
        return _swap_lines(code, "map(", "spr("), True
    if pid == "move":
        c = code.replace("-= 2", "-= 4").replace("+= 2", "+= 4")
        assert c != code
        return c, False
    if pid == "sound":
        c = code.replace("score += 1", "score += 10")
        assert c != code
        return c, False
    if pid == "play":
        c = code.replace("0.5", "1").replace(">= 10", ">= 5")
        assert c != code
        return c, True
    if pid == "walls":
        fg = _first_game_final_code()
        # Put solid() and hits_wall() at the top of the first game.
        defs = code.split("def _update")[0].split("def solid")[1]
        c = "def solid" + defs + "\n" + fg
        return c, False
    if pid == "jump":
        c = code.replace("0.4", "0.1").replace("-5", "-8")
        assert c != code
        return c, True
    if pid == "aabb":
        c = code.replace("8, 8", "6, 6")
        assert c != code
        return c, False
    if pid == "damage":
        c = code.replace("45", "90")
        assert c != code
        return c, False
    if pid == "particles":
        fg = _first_game_final_code()
        c = "sparks = []\ndef burst(x, y):\n    for _ in range(8):\n        sparks.append([x, y, rnd(4)-2, rnd(4)-2, 10])\n" + fg
        return c, False
    if pid == "juice":
        fg = _first_game_final_code()
        c = "shake = 0\n" + fg
        return c, False
    if pid == "music":
        fg = _first_game_final_code()
        c = fg.replace("sfx(0)", "beep(330 + score * 40, 0.1)")
        assert c != fg
        return c, False
    if pid == "title":
        c = code.replace("print('GAME OVER',", "print('SCORE ' + str(score), 48, 72, 7)\n        print('GAME OVER',")
        assert c != code
        return c, False
    if pid == "camera":
        c = code.replace("x += 2", "x += 4").replace("% 6", "% 3")
        assert c != code
        return c, True
    if pid == "best":
        c = code.replace("pmem(0, best)", "pmem(0, best)\n        print('NEW BEST!', 40, 80, 10)")
        assert c != code
        return c, False
    if pid == "v.rect":
        return code + "rect(45, 55, 70, 50, 10)\n", True
    if pid == "v.circ":
        return code + "circ(80, 32, 18, 7)\ncirc(80, 14, 10, 7)\n", True
    if pid == "v.camera":
        c = code.replace("camera(-40, -20)", "camera(-40 + rnd(5) - 2, -20 + rnd(5) - 2)")
        assert c != code
        return c, True
    if pid == "v.spr":
        c = code.replace(", 2,", ", 3,").replace(", 1)", ", 2)")
        assert c != code
        return c, True
    if pid == "v.map":
        return code + "spr(1, 64, 56, 0)\n", True
    if pid == "v.btn":
        c = code.replace("-= 2", "-= 4").replace("+= 2", "+= 4")
        assert c != code
        return c, False
    if pid == "v.pmem":
        return code + "if 10 > best:\n    pmem(0, 10)\n", False
    return None, False


# Try: claims that are non-code UI/drawing nudges or cross-references (explicitly
# accounted for so a new code-step Try: can never be silently skipped).
NON_CODE_TRIES = {
    "hello", "home", "playing", "paint",   # Start here UI/art nudges
    "v.sfx",                                # cross-reference to Coins and a sound
}


def test_guard_every_try_claim_on_code_is_applied_and_runs_on_player():
    """Every `Try:` claim on a coding step is applied to its step's code and
    executed through the cart runtime (`hb.run`) on the host."""
    cv = host_canvas.make_canvas(320, 240)
    checked = 0
    for pid in BOOK.ids:
        steps = BOOK.body(pid)["s"]
        code_steps = [st for st in steps if st.get("c")]
        for i, st in enumerate(steps):
            if not st.get("try"):
                continue
            # Steps without code on a page with no code (or art-only steps before code)
            base_code = st.get("c") or (code_steps[-1]["c"] if pid == "damage" and code_steps else "")
            if not base_code:
                assert pid in NON_CODE_TRIES or pid in ("hero", "room", "play"), (
                    "unaccounted non-code Try: on %s[%d]: %s" % (pid, i, st["try"]))
                continue
            if pid in NON_CODE_TRIES:
                continue
            mutated, expect_diff = _apply_try(pid, base_code)
            assert mutated is not None, "no Try: check implemented for %s[%d]: %s" % (pid, i, st["try"])
            frames = st.get("f", 1)
            before = host_canvas.indices_of(hb.run(cv, base_code, frames, BOOK))
            after = host_canvas.indices_of(hb.run(cv, mutated, frames, BOOK))
            assert after is not None and len(after) == hb.STAGE_W * hb.STAGE_H, (pid, i)
            if expect_diff:
                assert after != before, "Try: edit for %s[%d] did not change the rendered frame" % (pid, i)
            checked += 1
    assert checked >= 20, checked
