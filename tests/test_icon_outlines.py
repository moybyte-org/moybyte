"""A display label's icon (moy_ui_parts.c's icon_outline): its line art
as filled shapes, near the rasteriser's own render of the same source at the
same size, in a theme with masks and in one with none."""

import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir, "tools"))
import icon_outlines  # noqa: E402
import look_shots  # noqa: E402
from ws_helpers import no_unlock_banner, open_cart, quiesce  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), os.pardir)
SCALE = 6
SIDE = 11 * SCALE * 3 // 2          # moy_ui_parts.c's display: an icon as tall as its line


def _draw(tmp_path, theme, name):
    from runtime import host_app
    root = tmp_path / "carts"
    host_app.moy_carts.ensure_dirs(str(root))
    d = root / "fig.moy"
    os.makedirs(d)
    (d / "main.lua").write_text('''ui.app("Fig", { icon = "calc" })
ui.page("p", function() ui.label("", { face = "display", scale = %d, icon = "%s" }) end)
''' % (SCALE, name))
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Fig", "runtime": "lua", "main": "main.lua", "sources": ["main.lua"],
        "extensions": ["moybyte.uitree"], "moybyte": {"type": "app", "permissions": []}}))
    ws = no_unlock_banner(host_app.build_workstation(str(root), sys_size=(640, 480)))
    ws.look.set_theme(theme, persist=False, variant="light")
    drv = host_app.ConsoleDriver(ws)
    quiesce(ws)
    open_cart(ws, "Fig")
    for _ in range(6):
        ws.mark_dirty()
        drv.frame(1 / 30)
    assert ws.run.player.cart_error is None, ws.run.player.cart_error
    im = look_shots._image(ws).convert("L")
    px = im.load()
    ground = px[600, 400]
    ink = [[abs(px[x, y] - ground) for x in range(0, 200)] for y in range(26, 260)]
    most = max(map(max, ink))
    assert most > 60, "nothing is drawn"
    return [[v / most for v in r] for r in ink]


def _box(a):
    ys = [y for y, r in enumerate(a) if max(r) > 0.4]
    xs = [x for x in range(len(a[0])) if max(r[x] for r in a) > 0.4]
    return xs[0], ys[0], xs[-1], ys[-1]


@pytest.mark.parametrize("theme", ["moy", "blocks"])
@pytest.mark.parametrize("name", icon_outlines.OUTLINED)
def test_an_outlined_icon_draws_its_source_s_shape(tmp_path, theme, name):
    resvg = pytest.importorskip("resvg_py")
    from PIL import Image
    a = _draw(tmp_path, theme, name)
    svg = open(os.path.join(ROOT, "native/moy_ui/icons/smooth/default/%s.svg" % name)).read()
    im = Image.open(io.BytesIO(bytes(resvg.svg_to_bytes(svg_string=svg, width=SIDE, height=SIDE))))
    al = im.convert("RGBA").getchannel("A").load()
    b = [[al[x, y] / 255 for x in range(SIDE)] for y in range(SIDE)]
    (ax, ay, ax1, ay1), (bx, by, bx1, by1) = _box(a), _box(b)
    # an end that covers half a row is in the box of one and not of the other
    assert abs((ax1 - ax) - (bx1 - bx)) <= 2 and abs((ay1 - ay) - (by1 - by)) <= 2
    ax, ay = ax - round((bx1 - bx - ax1 + ax) / 2), ay - round((by1 - by - ay1 + ay) / 2)
    off = sum(abs(a[ay - by + y][ax - bx + x] - b[y][x]) for y in range(SIDE - 1)
              for x in range(SIDE) if 0 <= ax - bx + x < 200)
    assert off / (sum(map(sum, b))) < 0.06, off / sum(map(sum, b))


def test_a_step_past_a_byte_is_walked_whole():
    p = icon_outlines.program('<svg viewBox="0 0 24 24"><path d="M1 12h22" fill="none" '
                              'stroke="#000" stroke-width="2"/></svg>')
    assert p[:2] == [1, 1] and all(-127 <= v <= 127 for v in p)
    x = p[3] * 64 + p[4]
    xs = [x]
    for i in range(p[2] - 1):
        x += p[7 + 2 * i]
        xs.append(x)
    assert 0 <= min(xs) <= 1 and 24 * icon_outlines.UNIT - 1 <= max(xs) <= 24 * icon_outlines.UNIT
