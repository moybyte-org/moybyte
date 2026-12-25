"""Editor Junior's colours (docs/design/junior_colour_2026-12.md): each theme's
look answers `junior`, a theme that names an entry badly or not at all has it
derived from its own surface and ink, and every set reads: its ink on its fill,
and the six kinds of tile apart, on the panel's RGB565 and to the three kinds
of colour blindness."""

import json
from pathlib import Path

import pytest

import runtime  # noqa: F401  (registers the host's moy_ui)
import moy_ui
from runtime import chrome

ROOT = Path(__file__).resolve().parents[1]
TILES = ("when", "move", "sound", "look", "world", "time")
KINDS = TILES + ("play", "plate")
# Viénot's three, over linear RGB: protanopia, deuteranopia, tritanopia.
BLIND = {
    None: ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    "protan": ((0.11238, 0.88762, 0), (0.11238, 0.88762, 0), (0.00401, -0.00401, 1)),
    "deutan": ((0.29275, 0.70725, 0), (0.29275, 0.70725, 0), (-0.02234, 0.02234, 1)),
    "tritan": ((1, 0.14461, -0.14461), (0, 0.85924, 0.14076), (0, 0.85924, 0.14076)),
}


def _rgb(live, v):
    """What the panel shows of a placed colour, 0-255 a channel."""
    w = live.block[v - 64] if v >= 64 else moy_ui.theme_rgb(v)[0]
    r, g, b = w >> 11, w >> 5 & 63, w & 31
    return r * 255 / 31, g * 255 / 63, b * 255 / 31


def _seen(c, m):
    lin = [(v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for v in c]
    out = []
    for row in m:
        v = min(1.0, max(0.0, sum(k * x for k, x in zip(row, lin))))
        out.append(255 * (12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055))
    return out


def _apart(a, b):
    """How far apart two colours look (redmean)."""
    r = (a[0] + b[0]) / 2
    d = [x - y for x, y in zip(a, b)]
    return ((2 + r / 256) * d[0] ** 2 + 4 * d[1] ** 2 + (2 + (255 - r) / 256) * d[2] ** 2) ** 0.5


def _lum(c):
    lin = [(v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for v in c]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a, b):
    a, b = sorted((_lum(a), _lum(b)))
    return (b + 0.05) / (a + 0.05)


def _closest(live, m):
    """The nearest two of the six tiles come, their fill and edge together."""
    j = live.junior
    c = {k: [_seen(_rgb(live, v), m) for v in j[k][:2]] for k in TILES}
    return min((_apart(c[a][0], c[b][0]) + _apart(c[a][1], c[b][1]), a, b)
               for i, a in enumerate(TILES) for b in TILES[i + 1:])


def _modes(name):
    return [(name, v) for v in chrome.theme_modes(name)]


def _install(name):
    assert moy_ui.theme_install((ROOT / "tests/fixtures/themes" / (name + ".moy") / "theme.json").read_bytes())[0] == 0


def _reads(live):
    for k, (fill, _edge, ink) in live.junior.items():
        assert _contrast(_rgb(live, ink), _rgb(live, fill)) >= 4.5, k
    assert live.used < 64
    assert _closest(live, BLIND[None])[0] >= 45
    for kind in ("protan", "deutan", "tritan"):
        assert _closest(live, BLIND[kind])[0] >= 13.5, kind


@pytest.mark.parametrize("name,mode", [m for n in moy_ui.themes() for m in _modes(n)])
def test_our_themes_name_all_eight_and_they_read(name, mode):
    raw = moy_ui.theme_look(name, mode == "light")[0]
    names = moy_ui.theme_look_fields()[0]
    leaf = dict(zip(names, raw))
    live = chrome.live_colors(name, mode)
    for k in KINDS:
        own = [leaf["junior.%s.%s" % (k, f)] for f in ("fill", "edge", "ink")]
        assert min(own) >= chrome.RGB, k
        assert [live.block[v - 64] for v in live.junior[k]] == [moy_ui.theme_rgb(v)[0] for v in own]
    _reads(live)


@pytest.mark.parametrize("name", ["forest", "win95"])
def test_a_theme_that_says_nothing_gets_a_set_that_reads(name):
    _install(name)
    for _n, mode in _modes(name):
        _reads(chrome.live_colors(name, mode))


def test_an_entry_a_theme_gives_badly_is_derived_and_the_others_stay():
    def sets(junior):
        d = {"format": 2, "name": "half", "colors": {"dark": {"surface": "#203040", "ink": "#ffffff"}},
             "look": {"dark": {"junior": junior}}}
        rc, notes = moy_ui.theme_install(json.dumps(d).encode())
        assert rc == 0
        names = moy_ui.theme_look_fields()[0]
        leaf = dict(zip(names, moy_ui.theme_look("half", False)[0]))
        return notes, dict(chrome.junior_colors(leaf, moy_ui.theme("half", False)[0]))
    clean, base = sets({})
    notes, got = sets({"when": ["#102030", "#405060"], "move": "#102030", "look": ["#102030", "red", "#ffffff"],
                       "time": [None, "#405060", "#ffffff"], "sound": ["#102030", "#405060", "#ffffff"],
                       "nothing": ["#102030", "#405060", "#ffffff"]})
    assert notes & 4 and not clean                     # what was dropped is noted
    assert got["sound"] == (0x102030, 0x405060, 0xffffff) != base["sound"]
    assert {k: v for k, v in got.items() if "sound" not in k} == {k: v for k, v in base.items() if "sound" not in k}


def test_a_picked_accent_takes_the_plate_and_leaves_the_tiles():
    kept, picked = [json.loads(moy_ui.theme_custom("moy", a, None)[1])["look"]["dark"]["junior"]
                    for a in (None, moy_ui.theme_accents()[3][1])]
    assert set(kept) - set(picked) == {"plate"}
    assert all(picked[k] == kept[k] for k in picked)
