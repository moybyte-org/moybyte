"""tools/frame_steal.py reads the records native/moy_prof/modmoy_steal.c
writes and says which late frames were late for what other tasks took."""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import frame_steal as FS                                       # noqa: E402

C = os.path.join(ROOT, "native", "moy_prof", "modmoy_steal.c")


def test_the_tool_unpacks_the_record_the_meter_writes():
    text = open(C, encoding="utf-8").read()
    body = re.search(r"typedef struct \{([^}]*)\} frame_t;", text).group(1)
    size = {"uint32_t": 4, "uint16_t": 2, "uint8_t": 1}
    rows = [(kind, name.strip()) for kind, names in re.findall(r"(uint\d+_t) ([^;]+);", body)
            for name in names.split(",")]
    assert tuple(n for _k, n in rows) == FS.FIELDS
    assert sum(size[k] for k, _n in rows) == FS.FRAME.size


def _frame(us, stolen=0, drew=1, slot=16):
    return dict(dict.fromkeys(FS.FIELDS, 0), us=us, stolen=stolen, drew=drew, slot=slot,
                longest=stolen, switches=int(stolen > 0))


def test_a_late_frame_is_due_to_what_was_taken_only_where_it_would_have_met_its_slot():
    got = {"cycles": 240 * 5 * 4, "frames": [
        _frame(12000), _frame(17000, 1500), _frame(20000, 1500), _frame(30000, drew=0)]}
    s = FS.summary(got)
    assert (s["frames"], s["all"], s["late"], s["due"]) == (3, 4, 2, 1)
    assert s["taken_us"] == [1000, 1500, 1500] and s["meter_us"] == 5.0
