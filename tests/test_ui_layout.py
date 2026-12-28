"""The layout check (tools/ui_layout.py): the surfaces of the shell goldens'
plans, a run a plan on one console at a board's glass and font scale, each
settled frame's findings from the C engine held to tests/ui_layout/known.json.

A finding the list does not name fails its run; a listed one its run no
longer finds fails too, so the list shrinks as pages are fixed. With
MOYBYTE_UI_LAYOUT_OUT set, each run writes its findings there
(`tools/ui_layout.py` ranks them), and with MOYBYTE_UI_LAYOUT_SHOTS each
surface's settled glass as a PNG.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ui_layout  # noqa: E402

MATRIX = dict(ui_layout.matrix())


def _plans():
    """The plans each run draws, and the tiers each is drawn on: the goldens'
    default plan with the surfaces only some rows add (Appearance's pages,
    the card's verdicts), the desk boards' console mode (the row naming
    `console`), and each plan a goldens row names with the keys that row adds
    (a plan two rows name with other keys, the home's looks, once each), on
    the tiers some row runs it on: (plans, {plan: {windowed}})."""
    import test_shell_goldens as tsg
    axes = {"sys_size", "font_scale", "windowed", "variant", "diagonal_in", "theme", "render"}
    plans = {"default": {"appearance": True, "card": True}}
    tiers = {"default": {True, False}}
    for name, cfg in sorted(tsg.CONFIGS.items()):
        extra = {k: v for k, v in cfg.items() if k not in axes}
        if cfg.get("console"):
            plans["console"], tiers["console"] = dict(plans["default"], console=True), {True}
            continue
        plan = cfg.get("plan")
        if plan is None:
            continue
        if plan in plans and plans[plan].get("home") != extra.get("home"):
            plan = "%s_%s" % (plan, cfg.get("home") or name)
        if "layout" in extra:
            extra["layout_name"] = name.rsplit("_", 1)[-1]
        plans.setdefault(plan, extra)
        tiers.setdefault(plan, set()).add(bool(cfg["windowed"]))
    return plans, tiers


PLANS, _TIERS = _plans()
# The plans a board's inputs decide: the touch pad's opens on a console whose
# first input is touch (`TouchPad.shows`), which no keyboard's or pad's is.
TOUCH_FIRST = {"touchpad"}


def _runs():
    out = []
    for c, cfg in MATRIX.items():
        touch = bool(cfg["inputs"]) and cfg["inputs"][0][1] == "touch"
        out += ["%s/%s" % (c, p) for p in PLANS
                if cfg["windowed"] in _TIERS[p] and (touch or p not in TOUCH_FIRST)]
    return sorted(out)


RUNS = _runs()


def _settle(ws, tsg):
    """Draw the surface entered until two frames are byte-identical (the
    goldens' `_render`): whether they did."""
    prev = None
    for _ in range(tsg._MAX_FRAMES):
        tsg._quiesce(ws)
        ws.mark_dirty()
        ws.frame(tsg._DT)
        cur = bytes(ws.glass_canvas._buf)
        if cur == prev:
            return True
        prev = cur
    return False


def _shot(ws, path):
    import pixel_goldens
    import pngwrite
    cv = ws.glass_canvas
    pngwrite.write_png(path, pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h), cv.w, cv.h)


def run_combo(combo, cfg, carts_dir, shots=None):
    """{"surfaces": [...]} of run `combo` on config `cfg`: each surface's
    findings (each engine's of the last frame it painted), and how many
    texts its engines fitted and how many sit tight."""
    import test_shell_goldens as tsg
    import ui_checks
    import uitree_c
    import uitree_editor
    import wallclock
    from runtime import ui_draw
    floor = ui_layout.tap_floor(cfg)
    seen, laid, whole = {}, {}, set()   # laid: the pages placed or lent, kept from the surface's entry on
    paint = uitree_c.CEngine.paint

    new = uitree_c._New

    def armed(*args):
        x = new(*args)                       # every store records its texts from its first frame
        x.fits_on(True)
        x.fits_armed = True
        return x

    def checked(self, dt, cv, th, content, desk):
        x = self._x
        r = paint(self, dt, cv, th, content, desk)
        if x is None or self._x is not x:
            return r
        page = ui_checks.name(self)
        found, fitted, tight = ui_layout.texts(self, content, page, whole)
        if ui_checks.settled(self):
            more, boxes = ui_layout.stops(self, content, (cv.w, cv.h), page, floor,
                                          ui_draw.UI_TARGET[0], ui_draw._C, ui_checks.OWN_HIT)
            found += more + ui_layout.spills(self, page, boxes) + ui_layout.crowds(self, page)
        seen[page] = (found, fitted, tight)
        return r

    place = uitree_c.CEditorEngine.place
    zone_draw = uitree_editor.BarZone.draw_zone

    def placed(self, area, desk=True):
        place(self, area, desk)
        page = ui_checks.name(self)
        laid[page] = (ui_layout.placed(self, page, area), 0, 0)

    def lent(self, cv, zone):
        zone_draw(self, cv, zone)
        page = ui_checks.name(self.engine)
        laid[page] = (ui_layout.lent(self, page, zone), 0, 0)

    now = wallclock._now
    wallclock._now = lambda: tsg._NOW
    uitree_c.CEngine.paint = checked
    uitree_c.CEditorEngine.place = placed
    uitree_editor.BarZone.draw_zone = lent
    uitree_c._New = armed
    surfaces = []
    try:
        ws = tsg._build(cfg, carts_dir)
        if cfg["inputs"]:
            ws.use_inputs(cfg["inputs"])
        kind = ui_draw.input_kind(), ui_draw.hint_kind()
        try:
            for name, enter in tsg._surface_plan(ws, cfg):
                laid.clear()                # a placement the entry made stands while it is cached
                enter()
                seen.clear()
                settled = _settle(ws, tsg)
                shown = dict(laid)
                shown.update(seen)
                found = [f for v in shown.values() for f in v[0]]
                uniq = {ui_layout.key(f, combo): f for f in found}
                surfaces.append({"surface": name, "settled": settled, "pages": sorted(shown),
                                 "fitted": sum(v[1] for v in shown.values()),
                                 "tight": sum(v[2] for v in shown.values()),
                                 "findings": [uniq[k] for k in sorted(uniq)]})
                if shots:
                    _shot(ws, os.path.join(shots, "%s__%s.png" % (combo.replace("/", "__"), name)))
        finally:
            tsg._leave(ws, kind)
    finally:
        uitree_c.CEngine.paint = paint
        uitree_c.CEditorEngine.place = place
        uitree_editor.BarZone.draw_zone = zone_draw
        uitree_c._New = new
        wallclock._now = now
    for sf in surfaces:                 # cut by a frame's damage: another frame drew it whole
        sf["findings"] = [f for f in sf["findings"] if tuple(f.pop("span", ())) not in whole]
    return {"combo": combo, "floor": floor, "input": cfg["inputs"] and cfg["inputs"][0][1],
            "boards": cfg["boards"], "surfaces": surfaces}


@pytest.mark.parametrize("run", RUNS)
def test_layout(run, tmp_path):
    combo, plan = run.split("/")
    shots = os.environ.get(ui_layout.SHOTS_ENV)
    if shots:
        os.makedirs(shots, exist_ok=True)
    cfg = dict(MATRIX[combo], **PLANS[plan])
    r = run_combo(run, cfg, tmp_path / "carts", shots)
    import conftest
    del conftest._UI_FOUND[:]           # this test's subject: held to the known list below
    out = os.environ.get(ui_layout.OUT_ENV)
    if out:
        with open(os.path.join(out, run.replace("/", "__") + ".json"), "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, sort_keys=True)
    known = ui_layout.load_known()
    found = [f for s in r["surfaces"] for f in s["findings"]]
    new = [f for f in found if ui_layout.key(f, run) not in known]
    have = {ui_layout.key(f, run) for f in found}
    gone = sorted(k for k in known if k.endswith(" @" + run) and k not in have)
    assert not new and not gone, (
        "the layout check (tools/ui_layout.py) at %s:\n  new: %s\n  fixed, still listed in "
        "tests/ui_layout/known.json: %s" % (run, "\n    ".join([""] + [
            ui_layout.key(f, run) + "  -- " + f["detail"] for f in new[:30]]), gone))


def test_every_known_finding_names_a_run():
    """A key names a run of the matrix, or no run would ever find it gone."""
    known = ui_layout.load_known()
    assert not [k for k in known if k.rpartition(" @")[2] not in RUNS]


def _fits_at(config, monkeypatch):
    """The fit report of the last frame a test page drew whole at golden
    config `config` (a page at rest draws nothing again, and reports none)."""
    sys.path.insert(0, os.path.join(ROOT, "tests", "uitree_fixtures"))
    import uitree_band_status as F
    import uitree_c
    import uitree_parity as P
    got = []
    paint = uitree_c.CEngine.paint

    def rec(self, *a):
        r = paint(self, *a)
        if getattr(self.decl, "module", None) == F.__name__:
            got[:] = self.fits() or got
        return r
    monkeypatch.setattr(uitree_c.CEngine, "paint", rec)
    P.frames(config, P.Surface(lambda ws: P.host(ws, F.layer(uitree_c.CEngine))), ["idle:4"])
    return {t: (w, h) for _k, _kind, _how, _x, _y, w, h, _clip, _room, t in got}


def test_the_fit_report_gives_each_line_the_rows_its_ink_reaches(monkeypatch):
    """`uit_fits`' h: the font's ink rows at the scale the text drew at, so
    two texts' boxes say whether their ink can meet (ui_layout's `crowd`)."""
    one = _fits_at("tdeck_320x240_fs1_dark", monkeypatch)
    two = _fits_at("p4_1024x600_fs2_dark", monkeypatch)
    assert one["View only"][1] > 6, one
    assert two["View only"] == (2 * one["View only"][0], 2 * one["View only"][1]), (one, two)
