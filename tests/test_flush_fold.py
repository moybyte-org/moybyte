"""The GAME FOLD, executed (`native/moy_flush/moy_fold.c`) and pinned.

THE FOLD. A cart with a small canvas (SPEC.md 1/3.1) is normally composited
into the root framebuffer -- black bezels plus one integer upscale -- and the
banded flush then reads that same root back out of PSRAM to fill its bounce
slots. Both passes move the whole screen. The fold deletes the first: the
canvas snapshots the game rectangle into a flush-private scratch and ARMS the
fold, and the core-0 feeder synthesizes every band straight from that snapshot.
Shipped on the T-Deck 2026-08-11 (#190, cmp 7.2 -> 1.8 ms on glass), dropped
when its flush moved to the shared feeder, and taken by BOTH boards over
`moy_fold` -- the Guition's scale-2 case included.

WHY THE C IS THE THING UNDER TEST. The synthesis runs on the FEEDER task: no MP
context, no GIL, no exceptions, reading a buffer that another core is about to
overwrite. None of that is reachable from Python, and a Python transcription of
it would be a second body that can agree with this file while the shipped C
disagrees with both -- the recorded 2026-08-06 `provisional_tline` failure. So
the REAL file is compiled unmodified against `tests/moy_flush_harness/`'s stub
ESP-IDF and driven by the scenarios named below; `tests/test_moy_flush_c.py`
owns the build and the engine's own scenarios, and this file owns the `fold_`
ones. There is no MicroPython and no board in any of it.

WHAT MAKES THE PIXEL CHECK REAL: the fold has an ORACLE. A folded band must
reassemble, byte for byte, into `moy_fold_composite` -- the very composite the
disarm path performs when an overlay lands on top -- so "the fold is
pixel-identical to the path it replaces" is an assertion and not a hope. On
glass the same claim is `moy_lcd.fold_test` / `moy_axs.fold_test`, which
compare against each board's shipped ROOT-copy gather.

The rest here is source-order routing: the frame walk must disarm before
anything paints the root above the game, the canvas must fence before it
overwrites the scratch, and a banded board WITHOUT the lever must carry no fold
attribute at all. `tests/test_banded_panel.py` owns the compositors' behaviour.
"""

import re
import subprocess
from pathlib import Path

import pytest

from test_moy_flush_c import SCENARIOS, require_harness
from tools.board_config import runtime_file

ROOT = Path(__file__).resolve().parent.parent
DEVICE = ROOT / "device"
TDECK = ROOT / "firmware" / "lilygo_t_deck_plus_mainline"
GUITION = ROOT / "firmware" / "guition_jc3248w535"

FOLD_SCENARIOS = [s for s in SCENARIOS if s.startswith("fold_")]


@pytest.mark.parametrize("scenario", FOLD_SCENARIOS)
def test_scenario(scenario):
    """One fold scenario, driven through the real C in its own process."""
    exe = require_harness()
    proc = subprocess.run([exe, scenario], capture_output=True, text=True,
                          timeout=120)
    assert proc.returncode == 0, "\n" + proc.stdout + proc.stderr
    assert proc.stdout.startswith("PASS "), proc.stdout


def test_the_scenarios_cover_the_fold_as_a_whole():
    """A ratchet on the list: the latch, the fence, the disarm, the meter and
    BOTH gathers. A scenario deleted from the harness should turn this red
    rather than shrink the run silently -- the same rule the engine's own list
    carries, and for the same reason."""
    require_harness()
    for name in ("fold_arm_geometry", "fold_latch_is_one_shot",
                 "fold_disarm_performs_the_composite",
                 "fold_bands_match_the_composite",
                 "fold_rot_bands_match_the_composite",
                 "fold_game_bands_match_the_composite",
                 "fold_fence_waits_for_the_feed",
                 "fold_reset_keeps_the_meter",
                 # THE BEZEL: the theme's desktop around the game.
                 "fold_bezel_is_the_consoles",
                 # KEPT GLASS: a touch pad beside the kernel's front stays.
                 "fold_kept_glass_stands_around_the_game",
                 # THE GAME WINDOW: the rect a panel larger than the game ships.
                 "fold_window_ships_the_game_once_the_glass_holds_it",
                 # THE SNAPSHOT (2026-09-08): the DMA copy of the live canvas,
                 # the feeder's wait for it, the VM's fence, the decline to a
                 # memcpy, the one-shot timeout, and the crop geometry.
                 "fold_snap_arm_geometry", "fold_snap_lands_by_dma",
                 "fold_snap_the_feeder_waits",
                 "fold_snap_declines_to_a_memcpy",
                 "fold_snap_a_full_queue_is_one_memcpy",
                 "fold_snap_disarm_fence_and_reset_wait",
                 "fold_snap_timeout_retires_the_engine",
                 "fold_snap_release_gives_the_engine_back",
                 "fold_snap_timeout_on_the_feeder_is_bounded",
                 "fold_snap_crop_bands_match_the_raster",
                 # A COMPILED CART'S FRAME from its own memory: the arm, both
                 # layouts through both gathers at every alignment, and a
                 # board's flush with the copy still in flight.
                 "fold_frame_arm_geometry",
                 "fold_frame_idx_bands_match_the_frame",
                 "fold_frame_565_bands_match_the_frame",
                 "fold_frame_patches_come_from_the_canvas",
                 "fold_frame_shown_again_from_the_scratch",
                 "fold_frame_through_the_engine",
                 # THE FOOT: the on-screen keyboard from pixels of its own.
                 "fold_foot_stands_under_a_whole_frame",
                 # A HELD FRAME, read where its game drew it.
                 "fold_held_bands_read_the_frame",
                 "fold_held_let_go_waits_for_the_feed",
                 "fold_held_let_go_is_bounded"):
        assert name in FOLD_SCENARIOS, name


def test_the_harness_drives_the_shipped_fold_and_not_a_copy():
    """The whole value of the scenarios is that the SHIPPED file runs."""
    require_harness()
    fold = (ROOT / "native" / "moy_flush" / "moy_fold.c").read_text(
        encoding="utf-8")
    for symbol in ("moy_fold_arm", "moy_fold_arm_snap", "moy_fold_arm_frame",
                   "moy_fold_consume",
                   "moy_fold_fence", "moy_fold_snap_fence",
                   "moy_fold_composite", "moy_fold_band",
                   "moy_fold_band_rot", "esp_async_memcpy"):
        assert symbol in fold
    harness = ROOT / "tests" / "moy_flush_harness"
    for path in sorted(harness.rglob("*.c")) + sorted(harness.rglob("*.h")):
        src = path.read_text(encoding="utf-8")
        for symbol in ("void moy_fold_band", "void moy_fold_composite",
                       "bool moy_fold_arm"):
            assert symbol not in src, "%s re-implements %s" % (path.name,
                                                               symbol)


def test_both_banded_boards_link_the_shared_fold():
    """Neither panel module may grow its own copy of the synthesis. The C is
    staged by `[native.shared]`, so what a grep can pin is that each board
    INCLUDES it and calls it rather than hand-rolling a second gather."""
    axs = (GUITION / "native" / "moy_axs" / "modmoy_axs.c").read_text(
        encoding="utf-8")
    lcd = (ROOT / "native" / "moy_lcd" / "modmoy_lcd.c").read_text(
        encoding="utf-8")
    for src in (axs, lcd):
        assert '#include "moy_fold.h"' in src
        assert "moy_fold_arm(" in src          # the verb refuses geometry here
        assert "moy_fold_arm_snap(" in src     # ...and the DMA snapshot form
        assert "moy_fold_arm_frame(" in src    # ...and a compiled cart's frame
        assert "moy_fold_snap_fence()" in src  # the cart's next write fences it
        assert "moy_fold_consume()" in src     # the one-shot latch, feeder idle
        assert "moy_fold_end()" in src         # ...released at frame_end
        assert "moy_fold_composite(" in src    # the disarm's deferred composite
    # The gathers are the shared body's; the boards only choose which: the
    # AXS turns a landscape console or ships a portrait one straight.
    assert "moy_fold_band_rot(" in axs and "moy_fold_band(" in axs
    assert "moy_fold_band(" in lcd and "moy_fold_band_rot(" not in lcd


def test_the_arm_is_consumed_with_the_feeder_idle():
    """THE one ordering rule outside moy_fold.c: `moy_fold_consume` latches
    `armed` into `inflight`, and a band reads `inflight`. Both boards must
    therefore drain BEFORE they consume, or the feeder can see the latch move
    under it -- the class of race moy_flush.h says every clause of the handoff
    was."""
    for path in (GUITION / "native" / "moy_axs" / "modmoy_axs.c",
                 ROOT / "native" / "moy_lcd" / "modmoy_lcd.c"):
        src = path.read_text(encoding="utf-8")
        for verb in ("kkick", "kship"):
            head = src.index("int moy_%s_%s(int n) {"
                             % ("axs" if "axs" in path.name else "lcd", verb))
            body = src[head:src.index("\n}\n", head)]
            # moy_lcd's kick waits for a card op on its bus (kick_off_bus)
            kick = "moy_flush_kick(" if "axs" in path.name else "kick_off_bus("
            assert "moy_flush_drain()" in body, (path.name, verb)
            assert body.index("moy_flush_drain()") < body.index(kick), (path.name, verb)
            assert body.index(kick) \
                > body.index("_decide_window()" if "axs" in path.name
                             else "moy_fold_consume()"), (path.name, verb)


def test_frame_walk_disarms_above_the_game():
    """Source-order pins for the shared console hooks: the composite arms
    (device-side), and the walk disarms before any layer that can paint the
    root above it -- including the deferred-transition loading toast. Without
    this the overlay lands on a root the flush is about to ignore, i.e. it is
    invisible."""
    src = runtime_file("console.py").read_text(encoding="utf-8")
    walk = src[src.index("_fold_live = False"):]
    assert walk.index("self._composite_game()") \
        < walk.index("self._disarm_fn()") \
        < walk.index("self._draw_loading_toast()")
    # ...and the helper is the compositor's disarm (bound once per compositor).
    helper = src[src.index("    def _disarm_fn("):]
    helper = helper[:helper.index("\n    def ", 1)]
    assert '"disarm_scale_fold"' in helper


def test_blit_game_fences_before_it_overwrites_the_scratch():
    """The canvas rewrites the flush-private scratch every play frame, and the
    previous frame's bands may still be reading it. The fence is normally two
    compares in C; being cheap is not the same as being optional.

    THE SECOND RULE (2026-09-08): the snapshot is a DMA still reading the LIVE
    canvas after blit_game returns, so the sys canvas must `snap_fence` before
    the cart's next write -- in `sync_back`, which both boards' first upcall
    hooks run before every Player tick, and BEFORE it re-points the draw
    target. The lever is probed by the snapshot verb's absence, never by a
    flag a base class could inherit. The snapshot fence runs on the host
    (tests/test_fold_canvas.py); the feed fence needs a feeder reading the
    scratch beside the VM, which only the harness's scenarios have, so its
    place in blit_game is pinned here, as is the boards' routing."""
    dc = (DEVICE / "device_canvas.py").read_text(encoding="utf-8")
    body = dc[dc.index("def blit_game"):]
    assert body.index("comp.fold_fence()") < body.index("if snap(")
    from board_source import runtime_text
    for path in (GUITION / "modules" / "moy_runtime.py",
                 TDECK / "modules" / "moy_runtime.py"):
        # The canvases re-point in the console's first upcall of every
        # frame (the spine's handle_input), after the kernel's present stage
        # and before the Player's tick.
        src = runtime_text(path)
        at = src.index("        def handle_input():")
        present = src[at:]
        present = present[:present.index("ws.router.handle_input()")]
        assert "sys_canvas.sync_back()" in present, path


# -- the twin verbs: two panel modules, one body ------------------------------


# Every MicroPython verb whose body is the SAME on both panel modules once the
# module prefix is normalised. Not a wish -- measured over the shipped files,
# and the list is a ratchet: a pair that legitimately diverges comes off it
# with the reason, which is the review a silent edit never gets. park_pin is
# off it: moy_lcd's is the one the installer shares (moy_card_power.c).
TWIN_VERBS = ("arm_fold", "arm_fold_snap", "arm_fold_frame", "frame_arms",
              "disarm_fold", "fold_fence",
              "fold_snap_fence", "snap_stats", "fb", "fb_index", "nfbs",
              "pending", "stats", "check", "backlight", "madctl")


def _c_function(src, prefix, name):
    """`moy_<prefix>_<name>`, from its `static` line to the closing brace in
    column 0 -- the shape every function in both files is written in."""
    m = re.search(r"^static [^\n]*\bmoy_%s_%s\(" % (prefix, name), src, re.M)
    assert m, "no moy_%s_%s in the module" % (prefix, name)
    return src[m.start():src.index("\n}\n", m.start()) + 3]


def _normalised(src, prefix, name):
    body = _c_function(src, prefix, name)
    return (body.replace("moy_" + prefix, "moy_PANEL")
                .replace("MOY_" + prefix.upper(), "MOY_PANEL"))


@pytest.mark.parametrize("verb", TWIN_VERBS)
def test_the_twin_panel_verbs_stay_byte_identical(verb):
    """`moy_lcd` and `moy_axs` stand alone by decision (the transport differs:
    one esp_lcd frame per band against one CS assertion for the whole frame,
    docs/board_ports_2026-08.md), and most of the two files earns that. These
    fifteen do not: they are the same body under two prefixes, and a fix to one
    is a fix owed to the other.

    The drift is not hypothetical. `set_madctl`'s drain was missing from
    modmoy_lcd.c until 2026-08-21 while the axs twin had it from the start --
    a command raced into a frame the feeder was still shipping, with the rule
    written down two paragraphs above the verb that broke it. Nothing could
    see it, because nothing compared the two.

    NOT merged into a shared header: the value here is the REVIEW, and a
    parameterised body over two transports is what the board-ports doc already
    declined."""
    lcd = (ROOT / "native" / "moy_lcd" / "modmoy_lcd.c").read_text(
        encoding="utf-8")
    axs = (GUITION / "native" / "moy_axs" / "modmoy_axs.c").read_text(
        encoding="utf-8")
    assert _normalised(lcd, "lcd", verb) == _normalised(axs, "axs", verb), (
        "moy_lcd_%s and moy_axs_%s have drifted apart" % (verb, verb))


def test_a_runs_end_gives_the_fold_scratch_back_behind_its_fences():
    """The fold's snapshot is a game-sized PSRAM buffer (150 KB for 320x240)
    only a play frame uses, so Player.release_world gives it back through
    DeviceCanvas.release_fold -- and only after every reader is waited out,
    as the compiled cart's frame scratch closes (moycore_glue's close). The
    snapshot engine goes at every run's end, scratch or not (`fold_release`):
    one kept for the session left its GDMA channels and descriptor lists in
    the middle of the internal heap."""
    from types import SimpleNamespace
    from device import device_canvas as dc
    log = []

    class Comp:
        def __getattr__(self, name):
            if name in ("fold_release", "fold_fence", "snap_fence",
                        "disarm_scale_fold"):
                return lambda: log.append(name)
            raise AttributeError(name)

    def scratch(tag):
        return SimpleNamespace(release=lambda: log.append("release " + tag))

    game = SimpleNamespace(lent=object())
    cv = SimpleNamespace(_comp=Comp(), _snap_scratch=scratch("snap"), _bg_gc=game,
                         _view_scratch=scratch("view"), _snap_live=True)
    dc.DeviceCanvas.release_fold(cv)
    assert log == ["fold_release", "fold_fence", "snap_fence", "disarm_scale_fold",
                   "release snap", "release view"]
    assert cv._snap_scratch is None and cv._view_scratch is None
    assert cv._snap_live is False and game.lent is None
    log.clear()
    dc.DeviceCanvas.release_fold(cv)        # nothing held: only the engine goes
    assert log == ["fold_release"]
    player = runtime_file("player.py").read_text(encoding="utf-8")
    world = player[player.index("def release_world"):]
    assert world.index("release_run_canvas()") < world.index('"release_fold"')
