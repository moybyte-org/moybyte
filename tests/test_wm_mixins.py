"""A window manager built of mixins (`WindowedWM(WindowPaint, WindowChrome,
WindowOverlays, WindowRoute, FullscreenStackWM)`) resolves a name to the
FIRST class that defines it: a method the class and one of its mixins both
define, or two mixins both define, leaves one of them dead without a word.
A repack helper named `_refill` on WindowedWM once shadowed
`WindowPaint._refill` and broke the shown ring (#96). The last base is the
one the class specialises, and overriding it is the point; every other pair
must not share a name."""

import importlib
import inspect
import os

from runtime import host_canvas

host_canvas.install()

WM_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "runtime", "wm")


def _classes():
    out = []
    for f in sorted(os.listdir(WM_DIR)):
        if not f.endswith(".py"):
            continue
        mod = importlib.import_module("runtime." + f[:-3])
        for cls in vars(mod).values():
            if inspect.isclass(cls) and cls.__module__ == mod.__name__:
                out.append(cls)
    return out


def _shadowed(cls):
    """Names that more than one of `cls` and its bases but the last define."""
    owners = {}
    for part in (cls,) + cls.__bases__[:-1]:
        for name in vars(part):
            if not (name.startswith("__") and name.endswith("__")):
                owners.setdefault(name, []).append(part.__name__)
    return {n: o for n, o in owners.items() if len(o) > 1}


def test_no_wm_class_shadows_a_mixin_s_name():
    mixed = [c for c in _classes() if len(c.__bases__) > 1]
    assert any(c.__name__ == "WindowedWM" for c in mixed)
    bad = {c.__name__: _shadowed(c) for c in mixed if _shadowed(c)}
    assert not bad, "a name defined twice, one copy dead: %r" % bad


def test_the_guard_sees_a_shadowed_mixin_method():
    from runtime.wm_windowed import WindowedWM
    probe = type("Probe", WindowedWM.__bases__, {"_refill": lambda self, win: None})
    assert _shadowed(probe) == {"_refill": ["Probe", "WindowPaint"]}


def _clashes(stack, windowed):
    """The fields the stack WM `stack` and the windowed WM `windowed` both
    keep, each holding another kind of thing (None aside)."""
    mine = vars(windowed)
    return sorted(k for k, v in vars(stack).items()
                  if k in mine and v is not None and mine[k] is not None
                  and type(v) is not type(mine[k]))


def test_the_windowed_wm_keeps_no_field_of_the_stack_wm_as_another_kind(tmp_path):
    """The windowed WM is a stack WM too, so a field the two both name is
    ONE field: a stack WM body the windowed WM runs (the slide's
    `glass_void`) writes it as its own kind, and the windowed WM's reader of
    it then raises (a drag's restore, which leaves the window where it
    stopped and its trail on the desk)."""
    from ws_helpers import build_desktop_ws, build_ws
    stack = build_ws(tmp_path / "stack").wm
    windowed = build_desktop_ws(tmp_path / "desk").wm
    assert type(stack).__name__ == "FullscreenStackWM"
    assert type(windowed).__name__ == "WindowedWM"
    assert _clashes(stack, windowed) == []


def test_the_guard_sees_a_field_kept_as_another_kind(tmp_path):
    from ws_helpers import build_desktop_ws, build_ws
    stack = build_ws(tmp_path / "stack").wm
    windowed = build_desktop_ws(tmp_path / "desk").wm
    stack._probe = -1
    windowed._probe = []
    assert _clashes(stack, windowed) == ["_probe"]
