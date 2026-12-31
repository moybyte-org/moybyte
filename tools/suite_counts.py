"""What a suite's junit XML says it did, in the words the on-glass suite writes
it (tests/glass_over.py) and the board pass counts it (tools/board_pass.py)."""

import collections
import xml.etree.ElementTree as ET

NOT_RUN = "not run: "               # heads the reason of a check the run did not reach
BROUGHT = "brought_back"            # the property of a check its console was brought back for
STORE = "store"                     # the run's property: folders taken off a store, or left there
ENDED = 3                           # pytest's exit code of a run that ended before its last check

Counts = collections.namedtuple("Counts", "passed skipped failed failing not_run brought ended store")


def junit_counts(path):
    """Counts from pytest's junit XML: the checks that passed, skipped, failed
    (`failing` their names), those not run because the run or their fixture had
    ended (tests/glass_over.py), where the console was brought back to its desk,
    why the first check not run was not (""), and what became of the folders on
    its console's store. None when there is no XML
    (the run never got that far). A check that failed and whose fixtures' end
    failed too is two entries there and one here."""
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError):
        return None
    got, brought, ended = {}, [], ""
    rank = ("passed", "skipped", "not_run", "failed")
    for tc in tree.iter("testcase"):
        tags = {c.tag for c in tc}
        said = "passed"
        if tags & {"failure", "error"}:
            said = "failed"
        elif any((c.get("message") or "").startswith(NOT_RUN) for c in tc.iter("skipped")):
            said = "not_run"
            ended = ended or tc.find("skipped").get("message")[len(NOT_RUN):]
        elif "skipped" in tags:
            said = "skipped"
        key = (tc.get("classname"), tc.get("name") or "?")
        got[key] = max(got.get(key, said), said, key=rank.index)
        brought += ["before %s: %s" % (key[1], p.get("value")) for p in tc.iter("property")
                    if p.get("name") == BROUGHT]
    n = collections.Counter(got.values())
    failing = [name for (_c, name), said in got.items() if said == "failed"]
    return Counts(n["passed"], n["skipped"], n["failed"], failing, n["not_run"], brought, ended,
                  [p.get("value") for p in tree.iter("property") if p.get("name") == STORE])
