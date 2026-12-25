"""Retro's games run without Python (native/moy_play/moy_play_rule.c), on the
consoles that play it now and not on the next one alone: a permission the
rule does not list puts every one of its games back on the VM, a fifth
slower on a P4. So the manifest is held to the rule as v0.26 has it, copied
here, beside the rule of this tree."""

import json
import os

import pytest

CART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "experiments", "retro_go", "retro_go.moy")
# v0.26's NATIVE_PERMS and module_perm.
RULE_0_26 = {"graphics", "input", "audio", "multiplayer", "full_access"}


def test_retro_asks_for_nothing_that_keeps_python_on_0_26():
    with open(os.path.join(CART, "manifest.json")) as f:
        man = json.load(f)
    asked = set(man["moybyte"]["permissions"]) | set(man.get("permissions") or ())
    assert {p for p in asked if not p.startswith("files:")} <= RULE_0_26


def test_this_trees_rule_takes_retros_native_games():
    moy_play = pytest.importorskip("runtime.moy_play")
    try:
        got = moy_play.census(CART, tier="elf")
    except ImportError as exc:
        pytest.skip(str(exc))
    assert got == ("elf", False, "native")
