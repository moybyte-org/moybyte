"""The button bit order is libmoy's ABI, and BOTH InputStates must speak it.

This file exists because of a bug that shipped to both boards and was invisible
to everything else in the tree.

moycore hands libmoy one integer per player and `h_btn` reads it as
`(mask >> b) & 1`, where `b` is the `moy_button` enum value. So bit i means
button i of moy.h's enum -- LEFT, RIGHT, UP, DOWN, A, B, RUN -- and nothing
else. On 2026-08-13 the packing was "de-duplicated" to use `InputState.BUTTONS`
as the order. That reads as obviously-correct single-sourcing, and it is not:
there are TWO InputState classes, and their BUTTONS differ in order as well as
in length.

    host   (runtime/shell/input.py)        left right up down a b run home
    boards (modules/moybyte/input.py) up down left right a b x y run ...

The host's first seven happen to be libmoy's, so the host stayed right. The
boards' d-pad rotated a quarter turn -- press UP, the cart goes LEFT -- and
`run` landed on bit 8, which libmoy never looks at. Every Lua cart on both
boards, for a day.

What is worth noticing is how little could have caught it. No exception. No
failing test. The conformance goldens replay recorded verb TRACES, so they never
touch input. A per-cart fps number is unchanged -- the cart is doing the same
work, just the wrong direction. The semantic-trace suite drives scripted input
through the real glue, which is the nearest net, and it was passing: it builds
the HOST InputState, the one tier where the order was right.

So the net has to be this: read the enum out of the C header and check the
Python against it, on both classes, by behaviour.
"""

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MOY_H = (ROOT / "native"
         / "moy_gfx" / "libmoy" / "moy.h")


def _enum_from_header():
    """libmoy's moy_button order, parsed from the vendored header.

    Parsed rather than restated: a restatement is a fifth copy of the thing
    this file is about, and it would agree with the code by construction on
    exactly the day upstream changed the enum.
    """
    src = MOY_H.read_text(encoding="utf-8")
    m = re.search(r"typedef enum\s*\{(.*?)\}\s*moy_button\s*;", src, re.S)
    assert m, "moy_button enum not found in %s" % MOY_H
    names = re.findall(r"MOY_BTN_(\w+)", m.group(1))
    names = [n.lower() for n in names if n != "COUNT"]
    assert names, "moy_button parsed empty"
    return tuple(names)


def _device_input_module():
    """The boards' input table: native/moy_input, its InputTable the fifteen
    names a board's kernel table holds."""
    from runtime import moy_input

    class _Boards:
        InputState = moy_input.InputTable
        BUTTONS = moy_input.NAMES

    return _Boards


def test_moy_buttons_matches_the_vendored_enum():
    from runtime.lua_ext import MOY_BUTTONS
    assert MOY_BUTTONS == _enum_from_header()


@pytest.mark.parametrize("tier", ["host", "device"])
def test_both_input_classes_pack_bits_in_libmoy_order(tier):
    """The behavioural check, on the object each tier actually builds.

    Asserting the two BUTTONS tuples match would be wrong -- they legitimately
    differ (the boards have fifteen buttons, the host eight). What must match is
    the MASK, which is why button_masks takes the order as an argument.
    """
    from runtime.lua_ext import MOY_BUTTONS

    if tier == "host":
        from runtime.input import InputState
        press = lambda inp, n: inp.set_held(n, True)          # noqa: E731
    else:
        InputState = _device_input_module().InputState
        press = lambda inp, n: inp.set_button(n, True)        # noqa: E731

    from runtime.moy_input import HOST_NAMES
    for i, name in enumerate(MOY_BUTTONS):
        if tier == "host" and name not in HOST_NAMES:
            continue                # the simulator's table holds the first eight
        inp = InputState()
        press(inp, name)
        inp.begin_frame()                       # this frame: held AND pressed
        held, pressed = inp.button_masks(MOY_BUTTONS)
        assert held == 1 << i, \
            "%s: %r packed to bit %s, libmoy reads bit %d as %r" % (
                tier, name,
                [b for b in range(32) if held >> b & 1], i, name)
        assert pressed == 1 << i, (tier, name)


@pytest.mark.parametrize("tier", ["host", "device"])
def test_button_masks_requires_an_explicit_order(tier):
    """A caller that forgets the argument must fail LOUDLY.

    The old signature took none and packed in whatever order the class happened
    to hold -- so the failure mode of getting it wrong was silently-wrong bits.
    A TypeError is the entire improvement.
    """
    if tier == "host":
        from runtime.input import InputState
    else:
        InputState = _device_input_module().InputState
    inp = InputState()
    inp.begin_frame()
    with pytest.raises(TypeError):
        inp.button_masks()


def test_every_snapshot_filler_sources_the_order_from_lua_ext():
    """Both fillers must IMPORT the order, not restate it.

    Four hand-written copies of the tuple existed when this broke -- in
    lua_host, in moycore_glue's fast path (via BUTTONS), in its fallback path,
    and in the enum itself -- and the two that were right made the two that
    were wrong impossible to see. Behaviour is checked above; this pins the
    plumbing, because a future copy would pass those tests on the day it was
    written and diverge later, which is precisely what happened.
    """
    for rel in ("device/moycore_glue.py", "runtime/run/elf_run.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "NO_START" in src, rel
        assert '.run, "buttons"' in src, \
            "%s does not pack in the run's order (cart_api.cart_buttons)" % rel
        # ...and no local re-listing of the order beside it.
        assert '"left", "right", "up", "down"' not in src, \
            "%s restates the button order instead of importing it" % rel


def test_a_cart_reads_its_buttons_in_the_one_order():
    """A Python cart's names and the Lua and compiled tiers' order are one
    tuple's, and a run's order is that tuple, start blank but for a cart
    whose "buttons" lists it (the console's key is its own otherwise)."""
    from runtime.cart_api import CART_BUTTONS, NO_START, RUN_START, cart_buttons
    from runtime.lua_ext import MOY_BUTTONS, NO_START as LUA_NO_START
    assert CART_BUTTONS == MOY_BUTTONS
    assert NO_START == LUA_NO_START == MOY_BUTTONS[:12] + ("",)
    for pad in (True, False):
        assert cart_buttons(0, pad) is NO_START
        assert cart_buttons(1 << 11, pad) is NO_START        # select alone
    assert cart_buttons(1 << 12, True) is CART_BUTTONS       # a pad's Start is the game's
    assert cart_buttons(1 << 12, False) is RUN_START         # on keys Enter is
    assert RUN_START[-1] == "run"
    assert cart_buttons(1 << 12 | 1 << 6, False) is NO_START  # a cart that reads run itself


def test_the_kernels_front_reads_a_carts_start_from_the_input_in_use():
    """moy_play_cart_mask, the front's twin of the run's order: x y l r select
    at SPEC.md 7.3's indices always, and start only for a cart whose
    "buttons" lists it, from the table bit the console names as the input in
    use changes (`Player.follow_buttons`): a pad's start, Enter on keys."""
    from runtime import moy_play as mp
    from runtime.moy_input import NAMES
    bit = {n: 1 << NAMES.index(n) for n in NAMES}
    listed = 1 << 12 | 1 << 11
    try:
        mp.cart_start(NAMES.index("start"))
        for n, i in (("x", 7), ("y", 8), ("l", 9), ("r", 10), ("select", 11)):
            assert mp.cart_mask(bit[n], 0) == 1 << i, n
        assert mp.cart_mask(bit["start"], listed) == 1 << 12
        assert mp.cart_mask(bit["start"], 1 << 11) == 0, "unlisted: the console's key"
        assert mp.cart_mask(bit["run"], listed) == 1 << 6
        mp.cart_start(NAMES.index("run"))
        assert mp.cart_mask(bit["run"], listed) == 1 << 6 | 1 << 12, "on keys Enter is Start"
        assert mp.cart_mask(bit["start"], listed) == 0, "and Super stays the console's"
        mp.cart_start(-1)
        assert mp.cart_mask(bit["start"] | bit["run"], listed) == 1 << 6
    finally:
        mp.cart_start(-1)
