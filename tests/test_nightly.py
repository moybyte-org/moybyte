"""Dev's nightly (owner, 2026-11-28): a push to dev runs no workflow, and
nothing on GitHub publishes.

Once a day nightly.yml asks tools/nightly.py whether dev's head is untested
and, if so, dispatches the host suite and the browser suites on dev: a test
signal. The channels publish from the owner's machine (`make publish-beta`,
`make release`), so no workflow gates a publish. Master's push runs every
workflow at once, as before.
"""

import importlib.util
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "_moy_nightly", os.path.join(ROOT, "tools", "nightly.py"))
nightly = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nightly)

WORKFLOWS = os.path.join(ROOT, ".github", "workflows")


def _read(name):
    with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as f:
        return f.read()


def _on(text):
    on = text.split("\non:\n", 1)[1]
    return on[:re.search(r"^\S", on, re.M).start()]


def test_the_plan_tests_each_head_once():
    assert nightly.plan("h", set()) == ("tests", "dev's head h is untested")
    assert nightly.plan("h", {"Web console E2E"})[0] == "tests"
    assert nightly.plan("h", {"CI"})[0] == "none"            # red, or done


def test_main_prints_the_plan_for_the_checkout(monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(nightly, "_ran", lambda head: seen.append(head) or {"CI"})
    monkeypatch.setattr("sys.argv", ["nightly"])
    nightly.main()
    assert capsys.readouterr().out == "run=none\n"
    assert len(seen) == 1 and re.fullmatch(r"[0-9a-f]{40}", seen[0])


def test_a_push_to_dev_runs_no_workflow():
    """Every workflow keeps a dispatch, so any of them runs on dev on demand."""
    for name in sorted(os.listdir(WORKFLOWS)):
        on = _on(_read(name))
        push = re.search(r"^  push:\n((?:    .*\n|\s*#.*\n)+)", on, re.M)
        if push:
            branches = re.search(r"branches: \[([^\]]*)\]", push.group(1)).group(1)
            assert "dev" not in branches, name
        # PR base checks a pull request against its base: it has no other run.
        trigger = "pull_request" if name == "pr-base.yml" else "workflow_dispatch"
        assert "\n  %s:" % trigger in "\n" + on, name


def test_the_nightly_dispatches_the_suites_on_dev_and_publishes_nothing():
    text = _read("nightly.yml")
    on = _on(text)
    assert re.search(r'  schedule:\n    - cron: "[\d ]+\* \* \*"\n', on)
    assert "      actions: write\n" in text
    assert "          ref: dev\n" in text
    assert "run=$(python3 tools/nightly.py)" in text
    assert "gh workflow run ci.yml --ref dev -f py310=true" in text
    assert "gh workflow run web-e2e.yml --ref dev" in text
    # The only schedule that runs dev's suites, and no workflow publishes:
    # no GitHub job holds the bucket's token or the signing key.
    for name in sorted(os.listdir(WORKFLOWS)):
        wf = _read(name)
        assert "MOYBYTE_OTA_SIGNING_KEY" not in wf, name
        assert "python3 tools/publish_firmware_release.py" not in wf, name
        assert "workflow_call:" not in wf, name
        assert "workflow_run:" not in wf, name
    assert "schedule:" not in _read("firmware-build.yml")
    # 3.10 runs only when asked (the nightly asks).
    ci = _read("ci.yml")
    assert "\n  workflow_dispatch:\n    inputs:\n      py310:" in ci
    assert ("python-version: ${{ fromJSON(inputs.py310 && '[\"3.10\", \"3.11\"]' "
            "|| '[\"3.11\"]') }}") in ci


def test_the_floor_python_is_the_nightlys():
    with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
        assert 'requires-python = ">=3.10"' in f.read()
