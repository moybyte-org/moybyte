"""preflight.sh's browser lane runs tools/preflight_web_suites.txt's suites
with teeth, that list names every suite gated on MOYBYTE_WEB_E2E (nothing else
runs them), and a change to the list turns the lane on."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITES = ROOT / "tools" / "preflight_web_suites.txt"


def _listed():
    return [line.strip() for line in SUITES.read_text().splitlines()
            if line.strip() and not line.startswith("#")]


def test_the_browser_lane_runs_the_listed_suites():
    script = (ROOT / "tools" / "preflight.sh").read_text()
    fn = script[script.index("web_suites() {"):]
    fn = fn[:fn.index("\n}\n") + 3]
    got = subprocess.run(["bash", "-c", fn + "web_suites"], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout.split()
    assert got == _listed() and len(got) > 5
    lane = script[script.index("browser_suites() {"):]
    lane = lane[:lane.index("\n}\n")]
    assert "< <(web_suites)" in lane and '"${suites[@]}"' in lane
    assert "MOYBYTE_REQUIRE_WEB_E2E=1" in lane and "skipped" in lane
    assert 'step "browser suites in real Chrome, none skipped" browser_suites' in script


def test_every_browser_suite_is_listed():
    """A suite gated on MOYBYTE_WEB_E2E runs nowhere else: one left off the
    list rots unseen (first_run and desk_input did)."""
    named = {Path(p).name for p in _listed()}
    assert all((ROOT / p).is_file() for p in _listed())
    gated = {p.name for p in (ROOT / "tests").glob("test_*.py")
             if p.name != Path(__file__).name
             and "MOYBYTE_WEB_E2E" in p.read_text(encoding="utf-8")}
    assert gated - named == set(), "add them to tools/preflight_web_suites.txt"
    assert {p.name for p in (ROOT / "tests").glob("test_web_*_e2e.py")} <= named


def test_a_change_to_the_list_turns_the_lane_on():
    script = (ROOT / "tools" / "preflight.sh").read_text()
    body = script[script.index("web_touched() {"):]
    body = body[:body.index("\n}\n")]
    assert re.search(r"^\s+tools/preflight_web_suites\.txt\) return 0 ;;$", body, re.M)
