"""Tests for the Letter Blitz cart (a letter-recognition shooting gallery for a
young kid): a stationary cannon pops wandering "letter tanks" that match a
FIND target, via either a touchscreen tap or the matching keyboard key. There
is no lose-state -- wrong picks just mute the sound and start a short input
cooldown. Mirrors the `_open_cart`/headless-run idiom in test_seed_carts.py.
A tank is the cart's `Tank`, its trace round a `Trace`: the helpers below
make them the way a test needs them.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SYSTEM_CARTS = ROOT / "system_carts"


from ws_helpers import open_cart as _open_cart


def _run(ws, frames, dt=1 / 30):
    for _ in range(frames):
        ws.input.begin_frame()
        ws.frame(dt)


def _bricks(ws):
    """The standing bricks as (row, col): the maze IS the cart's tilemap."""
    ns = ws.ns
    return [(r, c)
            for r in range(ns["ROWS"])
            for c in range(ns["COLS"])
            if ns["mget"](c, r) >= 0]


def _only_tank(ws, letter, x=104.0, y=104.0, wait=9.0):
    """One tank, standing still at (x, y) with `letter`, that turns no
    sooner than `wait` seconds: the only one on the field."""
    t = ws.ns["Tank"](letter)
    t.x, t.y = x, y
    t.speed = 0.0
    t.turn_wait = wait
    ws.ns["tanks"][:] = [t]
    return t


def _run_until_pop(ws, want, max_frames=40, dt=1 / 30):
    """Step frames until pops reaches `want` (the turret aims for a few
    frames, then the shot flies ~0.18s -- exact frame counts would be
    brittle). Returns at the pop frame so hitstop is still observable."""
    for _ in range(max_frames):
        ws.input.begin_frame()
        ws.frame(dt)
        if ws.ns["pops"] >= want:
            return
    raise AssertionError("no pop within %d frames" % max_frames)


def test_letter_blitz_folder_present_and_valid():
    import json

    d = SYSTEM_CARTS / "moybyte.letter_blitz.moy"
    assert (d / "manifest.json").is_file()
    assert (d / "main.py").is_file()
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    assert man["format"] == "moy-1"          # SPEC.md 3.1
    assert man["moybyte"]["type"] == "game"
    assert man["main"] == "main.py"
    assert man["moybyte"]["edit"], "no Make-it-mine cards"
    src = (d / "main.py").read_text(encoding="utf-8")
    compile(src, str(d / "main.py"), "exec")
    assert "_init" in src and "_update" in src and "_draw" in src
    # Its PROPS are sheet tiles (brick / turret / star / the two tank spans), so the
    # paint editor has something to show. Its 26 LETTERS deliberately are not: the
    # trace bonus reads which glyph pixels are ink and no verb reads a sheet back
    # (there is no sget), so a sheet copy would be a second source of truth.
    assert (d / "sprites.moygfx").is_file()
    assert 'LETTER_ART = """' in src


def test_letter_blitz_opens_and_runs_headless(tmp_path):
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    titles = {c["title"] for c in ws.launcher.items}
    assert "Letter Blitz" in titles

    _open_cart(ws, "Letter Blitz")
    assert ws.screen == "desktop"
    assert ws.ns is not None and ws.run.player.update and ws.run.player.draw
    _run(ws, 300)  # ~10s headless, tanks wandering, no input -- must not crash


def test_letter_blitz_correct_touch_tap_scores(tmp_path):
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    _only_tank(ws, "A", 100.0, 100.0, 5.0)
    ws.ns["wanted"] = "A"
    found0 = ws.ns["found"]
    pop0 = ws.ns["pops"]

    ws.pointer.place(100, 100)
    ws.pointer.click = True
    ws.input.begin_frame()
    ws.frame(1 / 30)
    ws.pointer.click = False  # a real tap is a one-frame edge, not a hold
    # the pick starts the turret SWIVELING toward the tank -- no instant shot
    assert ws.ns["aiming"] is not None
    assert ws.ns["shot"] is None

    _run_until_pop(ws, pop0 + 1)  # aim locks, the shot flies, the pop lands
    assert ws.ns["found"] == found0 + 1
    assert ws.ns["shot"] is None
    assert ws.ns["aiming"] is None


def test_letter_blitz_correct_keypress_scores(tmp_path):
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    _only_tank(ws, "B", 100.0, 100.0, 5.0)
    ws.ns["wanted"] = "B"
    found0 = ws.ns["found"]

    ws.input.last_key = ord("b")  # lowercase, as a real keypress would send
    ws.input.begin_frame()
    ws.frame(1 / 30)
    ws.input.last_key = 0

    _run(ws, 25)  # aim + shot + pop
    assert ws.ns["found"] == found0 + 1


def test_letter_blitz_wrong_pick_no_score_and_cooldown(tmp_path):
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    _only_tank(ws, "B", 150.0, 120.0, 5.0)
    ws.ns["wanted"] = "Z"
    ws.ns["reload"] = 0.0
    found0 = ws.ns["found"]

    ws.pointer.place(150, 120)
    ws.pointer.click = True
    ws.input.begin_frame()
    ws.frame(1 / 30)

    assert ws.ns["found"] == found0        # no score for a wrong pick
    assert ws.ns["shot"] is None                # no explosion
    assert ws.ns["aiming"] is None                # the turret doesn't even turn
    assert ws.ns["reload"] > 0.0               # mashing is blocked briefly

    # a second tap during the cooldown is a no-op even on the CORRECT tank
    ws.ns["tanks"][0].letter = "Z"
    ws.pointer.place(150, 120)
    ws.pointer.click = True
    ws.input.begin_frame()
    ws.frame(1 / 30)
    assert ws.ns["shot"] is None
    assert ws.ns["aiming"] is None
    assert ws.ns["found"] == found0


def test_letter_blitz_letters_unlocked_stepper_expands_pool(tmp_path):
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    assert ws.ns["unlocked_letters"]() == "ABCDEF"       # default starting batch

    ws.run.project.config["letters_unlocked"] = 26
    assert ws.ns["unlocked_letters"]() == "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

    # every glyph a tank could show must actually be drawable (one Image per
    # (letter, ink), so the play path never pal()-retints)
    white = ws.ns["col"]("white")
    for ch in ws.ns["ALPHABET"]:
        img = ws.ns["glyph"](ch, white)
        assert img.w == 5 and img.h == 7, ch


def test_letter_blitz_pop_celebration_fx(tmp_path):
    """A correct pop must FEEL like a jackpot: hitstop, rings, the letter
    floating up, and a queued arpeggio -- not just a lone beep."""
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    _only_tank(ws, "A", 104.0, 104.0, 5.0)
    ws.ns["wanted"] = "A"

    ws.pointer.place(104, 104)
    ws.pointer.click = True
    ws.input.begin_frame()
    ws.frame(1 / 30)
    ws.pointer.click = False
    _run_until_pop(ws, 1)  # aim locks, bullet travels, the pop lands

    def rings():
        return [r for r in ws.ns["rings"] if r.life > 0]

    def notes():
        return [n for n in ws.ns["melody"] if n.freq]

    assert ws.ns["pops"] == 1
    assert ws.ns["freeze"] > 0.0              # hitstop
    assert rings()                             # explosion + spawn rings
    assert ws.ns["rising"].life > 0            # the letter floats up
    assert ws.ns["rising"].what == "A"
    assert notes()                             # arpeggio notes still queued
    _run(ws, 60)                               # fx must all decay cleanly
    assert not rings() and ws.ns["rising"].life <= 0 and not notes()


def test_letter_blitz_milestone_every_ten_finds(tmp_path):
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    _only_tank(ws, "C", 104.0, 104.0, 5.0)
    ws.ns["wanted"] = "C"
    ws.ns["found"] = 9  # next find is the 10th

    ws.pointer.place(104, 104)
    ws.pointer.click = True
    ws.input.begin_frame()
    ws.frame(1 / 30)
    ws.pointer.click = False
    _run_until_pop(ws, 1)

    assert ws.ns["found"] == 10
    assert ws.ns["banner"].what == "10 FOUND!" and ws.ns["banner"].life > 0


def test_letter_blitz_tanks_lane_snap_on_retarget(tmp_path):
    """Battle-City rule: when a tank picks a direction it snaps its
    perpendicular axis to the 16px lane center, so it never clips corners."""
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    # off-lane on both axes, retarget timer already expired
    _only_tank(ws, "A", 100.0, 100.0, 0.0)
    ws.input.begin_frame()
    ws.frame(1 / 30)

    t = ws.ns["tanks"][0]
    # whichever axis is now perpendicular to travel sits on a lane center
    # (x lanes: c*16+8; y lanes: 48+r*16+8 -- both are ==8 mod 16)
    assert t.x % 16 == 8.0 or t.y % 16 == 8.0


def test_letter_blitz_arena_refresh_without_trace(tmp_path):
    """With TRACE toggled off, the maze still rebuilds every TRACE_EVERY pops
    (minus any brick that would land on a tank) so the arena never decays."""
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")
    ws.run.project.config["trace_bonus"] = 0

    ws.ns["clear_maze"]()  # an empty arena
    ws.ns["pops"] = 3       # the next pop is the 4th
    _only_tank(ws, "A", 104.0, 104.0, 5.0)
    ws.ns["wanted"] = "A"

    ws.pointer.place(104, 104)
    ws.pointer.click = True
    ws.input.begin_frame()
    ws.frame(1 / 30)
    ws.pointer.click = False
    _run_until_pop(ws, 4)

    assert ws.ns["mode"] == "play"  # no trace screen when it's off
    assert _bricks(ws)                 # ...but the bricks came back
    # Battle-City generator invariant: the outer ring stays an open patrol
    # lane, whatever the random layout inside
    for (r, c) in _bricks(ws):
        assert 1 <= r <= 8 and 1 <= c <= 18, (r, c)


def _tap(ws, x, y):
    ws.pointer.place(x, y)
    ws.pointer.click = True
    ws.input.begin_frame()
    ws.frame(1 / 30)
    ws.pointer.click = False


def test_letter_blitz_streak_and_record_board(tmp_path):
    """Correct picks build a streak; a wrong pick that ends a record run flips
    into the arcade initials screen (celebration, not punishment) and persists
    best + initials via pmem."""
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    _only_tank(ws, "A", 104.0, 104.0, 9.0)
    ws.ns["wanted"] = "A"
    _tap(ws, 104, 104)
    _run_until_pop(ws, 1)
    assert ws.ns["streak"] == 1

    # a wrong pick below the record threshold just resets the streak
    _only_tank(ws, "B", 104.0, 104.0, 9.0)
    ws.ns["wanted"] = "Z"
    _run(ws, 10)  # let the pop's hitstop fully elapse first
    _tap(ws, 104, 104)
    assert ws.ns["streak"] == 0
    assert ws.ns["mode"] == "play"

    # a record-worthy streak opens the initials screen instead
    ws.ns["streak"] = 5
    ws.ns["best_streak"] = 0
    ws.ns["reload"] = 0.0
    _tap(ws, 104, 104)
    assert ws.ns["mode"] == "record"

    # tap A, B, C on the grid, then OK (grid cell centers, _update_record math)
    for k in (0, 1, 2, 27):
        cx = 41 + (k % 7) * 34 + 17
        cy = 118 + (k // 7) * 26 + 13
        _tap(ws, cx, cy)
    assert ws.ns["mode"] == "play"
    assert ws.ns["best_streak"] == 5
    assert ws.ns["initials"] == "ABC"
    assert ws.ns["pmem"](1) == 5
    assert ws.ns["streak"] == 0


def test_letter_blitz_boss_every_26_finds(tmp_path):
    """The 26th find drops the walls and rolls in a 3-hp double-size boss; the
    kill rebuilds the maze in the next mood and counts as a find."""
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    ws.ns["found"] = 25
    _only_tank(ws, "A", 104.0, 104.0, 9.0)
    ws.ns["wanted"] = "A"
    _tap(ws, 104, 104)
    _run_until_pop(ws, 1)

    boss = ws.ns["boss"]
    assert boss is not None                  # lifetime hit 26 -> boss time
    assert not _bricks(ws)                   # the walls came down for it
    assert ws.ns["wanted"] == boss.letter    # the boss letter is the target
    assert boss.hp == 3

    mood0 = ws.ns["mood"]
    for hp_left in (2, 1, 0):
        _run(ws, 12)                         # hitstop + entrance fanfare settle
        boss = ws.ns["boss"]
        boss.speed = 0.0                     # pin it for a deterministic tap
        boss.turn_wait = 99.0
        _tap(ws, boss.x, boss.y)
        assert ws.ns["aiming"] is boss
        _run(ws, 25)                         # aim, shot, hit
        if hp_left:
            assert ws.ns["boss"].hp == hp_left
        else:
            assert ws.ns["boss"] is None     # third hit pops it

    assert ws.ns["found"] == 27              # the boss counts as a find
    assert _bricks(ws)                       # fresh maze...
    assert ws.ns["mood"] == mood0 + 1        # ...in the next arena mood


def test_letter_blitz_trace_bonus_every_fourth_pop(tmp_path):
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    # pop 4 tanks in a row. Pin a single stationary tank showing the wanted
    # letter each round -- with the full wandering pack, another tank can
    # drift into the 10px tap radius and steal the hit as a wrong pick.
    # Real taps are a one-frame event (the driver clears its edge each frame,
    # host_app.py:753/761) -- ws.pointer.click must be reset the same way here,
    # or it reads as a stuck "held" tap for every frame that follows.
    for i in range(4):
        wanted = ws.ns["wanted"]
        _only_tank(ws, wanted)
        ws.pointer.place(104, 104)
        ws.pointer.click = True
        ws.input.begin_frame()
        ws.frame(1 / 30)
        ws.pointer.click = False
        _run_until_pop(ws, i + 1)  # aim + travel + hitstop, then the pop
        _run(ws, 6)                # let the hitstop fully elapse
        ws.ns["reload"] = 0.0

    assert ws.ns["pops"] == 4
    assert ws.ns["mode"] == "trace"

    # drawing during the bonus: a HELD drag lays one continuous crayon stroke
    # (touch()'s 4th `held` element), not gallery hits and not one-dot stamps
    ws.pointer.place(120, 120)
    ws.pointer.click = True
    ws.pointer.down = True
    ws.input.begin_frame()
    ws.frame(1 / 30)
    ws.pointer.click = False
    for x in range(126, 181, 6):  # drag right across the glyph's middle band
        ws.pointer.place(x, 120)
        ws.input.begin_frame()
        ws.frame(1 / 30)
    ws.pointer.down = False
    strokes = ws.ns["trace"].strokes
    assert len(strokes) == 1                 # one stroke, following the drag
    assert len(strokes[0]) >= 5
    assert ws.ns["trace"].covered            # it crossed the letter's ink

    _run(ws, 340)  # TRACE_DURATION (10s) at 1/30 -- must return to gallery on its own
    assert ws.ns["mode"] == "play"


def test_letter_blitz_trace_completes_early_when_letter_drawn(tmp_path):
    """Tracing (nearly) every ink cell of the guide letter ends the bonus with
    the GREAT! cheer early -- the reward for actually drawing the letter."""
    from runtime import host_app

    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")

    # force a trace round directly with a deterministic letter
    ws.ns["mode"] = "trace"
    ws.ns["trace"] = trace = ws.ns["Trace"]("L")

    gx, gy = ws.ns["GUIDE_X"], ws.ns["GUIDE_Y"]
    sc = ws.ns["TRACE_SCALE"]
    rows = ws.ns["GLYPHS"]["L"]
    ws.pointer.down = True                   # finger stays on the glass
    for r in range(7):
        for c in range(5):
            if rows[r][c] == "#":
                ws.pointer.place(gx + c * sc + sc // 2, gy + r * sc + sc // 2)
                ws.input.begin_frame()
                ws.frame(1 / 30)
    ws.pointer.down = False

    assert trace.time <= ws.ns["CHEER_TIME"]   # cheer triggered early
    ws.input.begin_frame()
    ws.frame(1 / 30)
    assert trace.cheered
    _run(ws, 45)                              # the cheer plays out...
    assert ws.ns["mode"] == "play"         # ...and we're back in the gallery


def _pad(ws, *names):
    """A gamepad's buttons pressed together for a frame, then let go."""
    src = ws.input.source("pad")
    for down in (True, False):
        for n in names:
            src.set_button(n, down)
        _run(ws, 1)


def _field(ws, *tanks):
    """The tanks (letter, x, y), standing still."""
    out = []
    for letter, x, y in tanks:
        t = ws.ns["Tank"](letter)
        t.x, t.y, t.speed, t.turn_wait = x, y, 0.0, 99.0
        out.append(t)
    ws.ns["tanks"][:] = out
    return out


def test_letter_blitz_a_pad_chooses_a_tank_and_shoots_it(tmp_path):
    """The arrows choose the nearest tank that way, and nothing else moves
    the choice while the tanks drive; a popped tank's goes to the nearest.
    A finger or a key puts the ring away."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")
    ns = ws.ns
    a, b, c, d = _field(ws, ("A", 60.0, 180.0), ("B", 150.0, 150.0), ("C", 240.0, 140.0),
                        ("D", 150.0, 70.0))
    ns["clear_maze"]()               # no brick to turn at
    ns["wanted"] = "C"
    _run(ws, 2)
    assert ns["chosen"] is None and not ns["on_pad"], "no ring before a pad is used"
    _pad(ws, "a")
    assert ns["chosen"] is b and ns["aiming"] is None, "A chooses first"
    for name, want in (("up", d), ("up", d), ("down", b), ("left", a), ("right", b), ("right", c)):
        _pad(ws, name)
        assert ns["chosen"] is want, (name, ns["chosen"].letter)
    c.x, c.y = 20.0, 60.0
    _run(ws, 5)
    assert ns["chosen"] is c, "a tank that drives keeps the ring"
    found = ns["found"]
    _pad(ws, "a")
    _run_until_pop(ws, 1)
    assert ns["found"] == found + 1 and ns["chosen"] in ns["tanks"]
    _pad(ws, "right")
    ws.input.last_key = ord("z")
    _run(ws, 1)
    ws.input.last_key = 0
    for _ in range(40):
        _run(ws, 1)
        if not ns["on_pad"]:
            break
        ws.input.last_key = ord("z")
    ws.input.last_key = 0
    assert ns["chosen"] is None and not ns["on_pad"], "a key plays now"


def test_letter_blitz_the_letter_draws_itself_for_a_pad(tmp_path):
    """A pad cannot draw: the crayon covers every dot of the letter, inside
    the round's time, and it ends in the same cheer."""
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")
    ns = ws.ns
    for letter in ns["ALPHABET"]:
        ns["on_pad"] = True
        ns["start_trace"](letter)
        for _ in range(int(ns["TRACE_TIME"] * 30)):
            _run(ws, 1)
            if ns["trace"].cheered:
                break
        dots = sum(row.count("#") for row in ns["GLYPHS"][letter])
        assert len(ns["trace"].covered) == dots, letter
        assert ns["trace"].time > 0
        _run(ws, 45)
        assert ns["mode"] == "play"


def test_letter_blitz_a_pad_signs_the_record_board(tmp_path):
    from runtime import host_app
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    _open_cart(ws, "Letter Blitz")
    ns = ws.ns
    ns["streak"] = 5
    ns["initials"] = ""
    ns["start_record"]()
    _pad(ws, "right")               # B
    _pad(ws, "a")
    _pad(ws, "down")                # I
    _pad(ws, "a")
    for name in ("down", "down", "right", "right", "right", "right", "right", "a"):
        _pad(ws, name)              # to OK
    assert ns["mode"] == "play" and ns["initials"] == "BI" and ns["best_streak"] == 5
