"""Retro's games run without Python (native/moy_play/moy_play_rule.c), on the
consoles that play it now and not on the next one alone: a permission the
rule does not list puts every one of its games back on the VM, a fifth
slower on a P4. So the manifest is held to the rule as v0.26 has it, copied
here, beside the rule of this tree."""

import json
import os
import shutil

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


def _census(cart, asks=()):
    """This tree's verdict on a run of Retro's native module, its manifest in
    `cart` with a stand-in for the library, which a checkout does not hold."""
    moy_play = pytest.importorskip("runtime.moy_play")
    cart.mkdir()
    shutil.copy(os.path.join(CART, "manifest.json"), cart)
    (cart / "main.wasm").write_bytes(b"\0asm\1\0\0\0")
    man = json.loads((cart / "manifest.json").read_text())
    man["moybyte"]["permissions"] += list(asks)
    (cart / "manifest.json").write_text(json.dumps(man))
    try:
        return moy_play.census(str(cart), tier="elf")
    except ImportError as exc:
        pytest.skip(str(exc))


def test_this_trees_rule_takes_retros_native_games(tmp_path):
    assert _census(tmp_path / "retro.moy") == ("elf", False, "native")
    assert _census(tmp_path / "asks.moy", asks=["launch"]) == ("elf", False, "permission launch")
