"""Dev's nightly (owner, 2026-11-28): a push to dev runs no workflow.

Once a day the firmware workflow's schedule asks tools/nightly.py what dev's
night runs: the beta (firmware-build.yml dispatched on dev, which calls the
host suite and the browser suites as its gate and publishes behind them), the
tests alone, or nothing. Master's push runs everything at once, as before.
Pages redeploys after a run that published.
"""

import importlib.util
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "_moy_nightly", os.path.join(ROOT, "tools", "nightly.py"))
nightly = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nightly)

FIRMWARE = os.path.join(ROOT, ".github", "workflows", "firmware-build.yml")
PAGES = os.path.join(ROOT, ".github", "workflows", "pages.yml")
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _job(text, name):
    """One job's block of a workflow's text."""
    return re.search(r"^  %s:\n((?:    .*\n|\s*\n)+)" % name, text, re.M).group(1)


def _flat(text):
    return " ".join(text.split())


# -- the decision --------------------------------------------------------------

GLOBS = ["firmware/**", "device/**", "tools/board_config.py", "site/build.py"]


def test_the_filter_reads_the_workflows_own_push_paths():
    text = _read(FIRMWARE)
    push = text.split("\n  push:\n", 1)[1].split("\n  schedule:\n", 1)[0]
    want = re.findall(r'^      - "([^"]+)"', push, re.M)
    assert len(want) > 10 and nightly.push_paths(text) == want
    assert "device/**" in want and ".github/workflows/firmware-build.yml" in want


def test_globs_match_as_a_push_filter_does():
    assert nightly.built_from("firmware/p4/build.sh", GLOBS)
    assert nightly.built_from("device/moy_ota.py", GLOBS)
    assert nightly.built_from("tools/board_config.py", GLOBS)
    assert not nightly.built_from("tools/board_config.pyc", GLOBS)
    assert not nightly.built_from("docs/os.md", GLOBS)
    assert not nightly.built_from("site/index.html", GLOBS)
    assert nightly.built_from("runtime/a.py", ["runtime/*.py"])
    assert not nightly.built_from("runtime/sub/a.py", ["runtime/*.py"])


def test_the_last_publish_is_the_newest_stamp():
    """A board whose last build failed keeps an older stamp; it must not make
    every night publish again."""
    stamps = [{"board": "tdeck", "commit": "aaa", "built": "2026-11-27T03:40:00Z"},
              {"board": "p4", "commit": "bbb", "built": "2026-11-28T03:41:00Z"},
              {"board": "cores3", "commit": "", "built": "2026-11-29T00:00:00Z"}]
    assert nightly.last_published(stamps) == "bbb"
    assert nightly.last_published([]) is None


def test_due_when_dev_moved_an_image_tree():
    assert nightly.due("h", None, None, GLOBS)[0]
    assert not nightly.due("h", "h", [], GLOBS)[0]
    assert nightly.due("h", "old", None, GLOBS)[0]          # gone from history
    assert not nightly.due("h", "old", ["docs/a.md", "tests/x.py"], GLOBS)[0]
    yes, why = nightly.due("h", "old", ["docs/a.md", "device/moy_ota.py"], GLOBS)
    assert yes and "device/moy_ota.py" in why


def test_the_plan_runs_each_head_once():
    beta = ("h", "old", ["device/moy_ota.py"], GLOBS)
    tests = ("h", "old", ["tests/x.py"], GLOBS)
    assert nightly.plan(*beta, set())[0] == "beta"
    assert nightly.plan(*beta, {"CI"})[0] == "beta"           # a CI alone is no beta
    assert nightly.plan(*beta, {"Firmware build"})[0] == "none"  # red, or done
    assert nightly.plan(*tests, set())[0] == "tests"
    assert nightly.plan(*tests, {"CI"})[0] == "none"
    assert nightly.plan(*tests, {"Firmware build"})[0] == "none"
    assert nightly.plan("h", "h", [], GLOBS, set())[0] == "none"


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo)] + list(args), check=True,
                   capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()


def test_main_diffs_dev_against_the_beta(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "dev"
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".github" / "workflows" / "firmware-build.yml").write_text(
        'on:\n  push:\n    branches: [dev]\n    paths:\n      - "device/**"\n'
        '  workflow_dispatch:\n')
    (repo / "device").mkdir()
    (repo / "device" / "a.py").write_text("1\n")
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    published = _git(repo, "commit", "-qm", "one")
    stamps = [{"commit": published, "built": "2026-11-28T03:17:00Z"}]
    monkeypatch.setattr(nightly, "ROOT", str(repo))
    monkeypatch.setattr(nightly, "WORKFLOW",
                        str(repo / ".github" / "workflows" / "firmware-build.yml"))
    monkeypatch.setattr(nightly, "_stamps", lambda release: stamps)
    monkeypatch.setattr(nightly, "_ran", lambda head: set())
    monkeypatch.setattr("sys.argv", ["nightly"])

    def run():
        nightly.main()
        return capsys.readouterr().out.strip()

    assert run() == "run=none"                       # dev is at the beta
    (repo / "notes.md").write_text("docs\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "docs")
    assert run() == "run=tests"                      # moved, by docs only
    (repo / "device" / "a.py").write_text("2\n")
    _git(repo, "commit", "-qam", "firmware")
    assert run() == "run=beta"
    stamps[:] = [{"commit": "f" * 40, "built": "2026-11-28T03:17:00Z"}]
    assert run() == "run=beta"                       # not in dev's history


# -- the workflows -------------------------------------------------------------


def test_a_push_to_dev_runs_no_workflow():
    """Every workflow keeps a dispatch, so any of them runs on dev on demand."""
    for name in sorted(os.listdir(WORKFLOWS)):
        text = _read(os.path.join(WORKFLOWS, name))
        on = text.split("\non:\n", 1)[1]
        on = on[:re.search(r"^\S", on, re.M).start()]
        push = re.search(r"^  push:\n((?:    .*\n|\s*#.*\n)+)", on, re.M)
        if push:
            branches = re.search(r"branches: \[([^\]]*)\]", push.group(1)).group(1)
            assert "dev" not in branches, name
        # PR base checks a pull request against its base: it has no other run.
        trigger = "pull_request" if name == "pr-base.yml" else "workflow_dispatch"
        assert "\n  %s:" % trigger in "\n" + on, name


def test_the_nightly_dispatches_dev_and_the_beta_publishes_behind_its_gate():
    text = _read(FIRMWARE)
    on = text.split("\non:\n", 1)[1].split("\nconcurrency:", 1)[0]
    assert "  push:\n    branches: [master]\n" in on
    assert re.search(r'  schedule:\n    - cron: "[\d ]+\* \* \*"\n', on)
    assert "\n  workflow_dispatch:\n" in on and "      py310:\n" in on
    nightly_job = _job(text, "nightly")
    assert "    if: github.event_name == 'schedule'\n" in nightly_job
    assert "      actions: write\n" in nightly_job
    assert "ref: dev\n          fetch-depth: 0" in nightly_job
    assert "run=$(python3 tools/nightly.py)" in nightly_job
    assert ("run=beta)\n              gh workflow run firmware-build.yml --ref dev "
            "-f board=both -f py310=true") in nightly_job
    assert "gh workflow run ci.yml --ref dev -f py310=true" in nightly_job
    assert "gh workflow run web-e2e.yml --ref dev" in nightly_job
    dev_dispatch = "github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/dev'"
    ci, web = _job(text, "ci"), _job(text, "web")
    assert dev_dispatch in ci and "uses: ./.github/workflows/ci.yml" in ci
    assert "py310: ${{ inputs.py310 }}" in ci
    assert dev_dispatch in web and "uses: ./.github/workflows/web-e2e.yml" in web
    assert "    if: github.event_name != 'schedule'\n" in _job(text, "build")
    publish = _job(text, "publish")
    assert "    needs: [build, ci, web]\n" in publish
    publish = _flat(publish)
    assert "always() && github.event_name != 'schedule' &&" in publish
    assert ("(github.ref == 'refs/heads/dev' && github.event_name == 'workflow_dispatch' "
            "&& needs.ci.result == 'success' && needs.web.result == 'success')") in publish
    conc = text.split("\nconcurrency:\n", 1)[1].split("\njobs:", 1)[0]
    assert "'nightly'" in conc and "'beta'" in conc
    assert "cancel-in-progress: ${{ github.event_name == 'push' }}" in conc
    # The gates are callable, and 3.10 runs only when asked (the nightly asks).
    ci_wf = _read(os.path.join(WORKFLOWS, "ci.yml"))
    assert "\n  workflow_call:\n    inputs:\n      py310:" in ci_wf
    assert ("python-version: ${{ fromJSON(inputs.py310 && '[\"3.10\", \"3.11\"]' "
            "|| '[\"3.11\"]') }}") in ci_wf
    web_wf = _read(os.path.join(WORKFLOWS, "web-e2e.yml"))
    assert "\n  workflow_call:\n" in web_wf
    assert "group: web-e2e-${{ github.workflow }}-${{ github.ref }}" in web_wf


def test_the_floor_python_is_the_nightlys():
    with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
        assert 'requires-python = ">=3.10"' in f.read()


def test_pages_redeploys_after_a_publish_not_after_a_check():
    text = _read(PAGES)
    build = _job(text, "build")
    cond = _flat(build.split("    runs-on:", 1)[0])
    assert ("(github.event.workflow_run.head_branch == 'dev' && "
            "github.event.workflow_run.event == 'workflow_dispatch')") in cond
    assert "github.event.workflow_run.event != 'schedule'" in cond
    # A run that builds nothing must not displace a waiting deploy, so the
    # serialisation is per job.
    assert "\nconcurrency:" not in text
    assert "    concurrency:\n      group: pages\n      cancel-in-progress: false\n" in build
    assert "      group: pages-deploy\n      cancel-in-progress: false\n" in _job(text, "deploy")
