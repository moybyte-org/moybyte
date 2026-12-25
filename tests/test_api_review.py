"""docs/api_review_2026-12.md marks every name of the frozen tables, once.

The page's rows are read as they stand: the first cell's code spans are the
entries, the second the mark. Each section is held to its table
(tools/api_level.py, and moy-spec's verbs as vendored), so a name added to a
table fails here until the review has a mark for it.
"""

import fnmatch
import re
from pathlib import Path

import pytest

import spec_table
from tools import api_level

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "docs" / "api_review_2026-12.md").read_text(encoding="utf-8")
T = dict(api_level.tables())


def rows(title):
    """[(entry, mark)] of the section `title`'s tables."""
    text = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(title), PAGE, re.M | re.S).group(1)
    out = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        if not line.startswith("| `"):
            continue
        mark = cells[1].split()[0]
        assert mark in ("keep", "rename", "drop", "preview"), line
        out += [(e, mark) for e in re.findall(r"`([^`]+)`", cells[0])]
    return out


def _spec():
    return spec_table.verbs() | spec_table.VALUES


def _game():
    g = T["game"]
    return (set(g["verbs"]) - (_spec() - {"list"})) | set(g["extensions"])


def _os_calls():
    t = T["os_calls"]
    return {r["name"] for r in t["rows"]} | {p["perm"] for p in t["permissions"]}


def _uitree():
    u = T["uitree"]
    new = {"%s.%s" % (k, p) for k, row in u["kinds"].items() for p, x in row["props"].items()
           if x["level"] > 2 and row["level"] < 3}
    return (set(u["kinds"]) | set(u["verbs"]) | set(u["queries"]) | {"takes." + t for t in u["takes"]}
            | set(u["roles"]) | set(u["app_fields"]) | set(u["system_values"]) | set(u["offs"]) | new)


SECTIONS = {
    "moy-spec's verbs": _spec,
    "Moybyte's game verbs": _game,
    "The manifest": lambda: set(T["manifest"]),
    "The OS calls": _os_calls,
    "The UI tree": _uitree,
}


@pytest.mark.parametrize("title", SECTIONS)
def test_every_name_has_one_mark(title):
    want = SECTIONS[title]()
    got = [(e, m) for e, m in rows(title) if "(" not in e]          # an argument's own mark
    patterns = {e: m for e, m in got if "*" in e}
    names = [e for e, m in got if "*" not in e]
    assert set(patterns.values()) <= {"preview"}, "a pattern marks names nobody has seen"
    marks = {}
    for e, m in got:
        marks.setdefault(e, set()).add(m)       # an OS row and a permission may share a name
    twice = sorted(e for e, m in marks.items() if len(m) > 1)
    covered = {w for w in want for p in patterns if fnmatch.fnmatchcase(w, p)}
    assert not twice, "two marks: %s" % twice
    assert not covered & set(names), "marked by name and by pattern: %s" % sorted(covered & set(names))
    missing, extra = sorted(want - covered - set(names)), sorted(set(names) - want)
    assert not missing, "no mark in docs/api_review_2026-12.md: %s" % missing
    assert not extra, "marked, and in no table: %s" % extra
