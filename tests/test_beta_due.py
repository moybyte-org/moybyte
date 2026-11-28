"""The beta publishes once a day, not on every push to dev (owner, 2026-11-28).

A dev push builds every board as a check and publishes nothing; the firmware
workflow's schedule asks tools/beta_due.py whether dev has moved since the
beta's last publish and, if so, dispatches the workflow on dev, which is the
run that publishes. Pages redeploys after a run that published, so a dev
push's check redeploys nothing.
"""

import importlib.util
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "_moy_beta_due", os.path.join(ROOT, "tools", "beta_due.py"))
beta_due = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(beta_due)

FIRMWARE = os.path.join(ROOT, ".github", "workflows", "firmware-build.yml")
PAGES = os.path.join(ROOT, ".github", "workflows", "pages.yml")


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
    assert len(want) > 10 and beta_due.push_paths(text) == want
    assert "device/**" in want and ".github/workflows/firmware-build.yml" in want


def test_globs_match_as_a_push_filter_does():
    assert beta_due.built_from("firmware/p4/build.sh", GLOBS)
    assert beta_due.built_from("device/moy_ota.py", GLOBS)
    assert beta_due.built_from("tools/board_config.py", GLOBS)
    assert not beta_due.built_from("tools/board_config.pyc", GLOBS)
    assert not beta_due.built_from("docs/os.md", GLOBS)
    assert not beta_due.built_from("site/index.html", GLOBS)
    assert beta_due.built_from("runtime/a.py", ["runtime/*.py"])
    assert not beta_due.built_from("runtime/sub/a.py", ["runtime/*.py"])


def test_the_last_publish_is_the_newest_stamp():
    """A board whose last build failed keeps an older stamp; it must not make
    every night publish again."""
    stamps = [{"board": "tdeck", "commit": "aaa", "built": "2026-11-27T03:40:00Z"},
              {"board": "p4", "commit": "bbb", "built": "2026-11-28T03:41:00Z"},
              {"board": "cores3", "commit": "", "built": "2026-11-29T00:00:00Z"}]
    assert beta_due.last_published(stamps) == "bbb"
    assert beta_due.last_published([]) is None


def test_due_when_dev_moved_an_image_tree():
    assert beta_due.due("h", None, None, GLOBS)[0]
    assert not beta_due.due("h", "h", [], GLOBS)[0]
    assert beta_due.due("h", "old", None, GLOBS)[0]          # gone from history
    assert not beta_due.due("h", "old", ["docs/a.md", "tests/x.py"], GLOBS)[0]
    yes, why = beta_due.due("h", "old", ["docs/a.md", "device/moy_ota.py"], GLOBS)
    assert yes and "device/moy_ota.py" in why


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
    monkeypatch.setattr(beta_due, "ROOT", str(repo))
    monkeypatch.setattr(beta_due, "WORKFLOW",
                        str(repo / ".github" / "workflows" / "firmware-build.yml"))
    monkeypatch.setattr(beta_due, "_stamps", lambda release: stamps)
    monkeypatch.setattr("sys.argv", ["beta_due"])

    def run():
        beta_due.main()
        return capsys.readouterr().out.strip()

    assert run() == "due=false"                      # dev is at the beta
    (repo / "notes.md").write_text("docs\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "docs")
    assert run() == "due=false"                      # moved, by docs only
    (repo / "device" / "a.py").write_text("2\n")
    _git(repo, "commit", "-qam", "firmware")
    assert run() == "due=true"
    stamps[:] = [{"commit": "f" * 40, "built": "2026-11-28T03:17:00Z"}]
    assert run() == "due=true"                       # not in dev's history


# -- the workflows -------------------------------------------------------------


def test_a_dev_push_publishes_no_beta_and_the_schedule_does():
    text = _read(FIRMWARE)
    on = text.split("\non:\n", 1)[1].split("\nconcurrency:", 1)[0]
    assert "  push:\n    branches: [master, dev]\n" in on   # both still build
    assert re.search(r'  schedule:\n    - cron: "[\d ]+\* \* \*"\n', on)
    assert "\n  workflow_dispatch:\n" in on
    # The schedule's run dispatches dev's own copy of the workflow, and only
    # when tools/beta_due.py says dev moved.
    nightly = _job(text, "nightly")
    assert "    if: github.event_name == 'schedule'\n" in nightly
    assert "      actions: write\n" in nightly
    assert "ref: dev\n          fetch-depth: 0" in nightly
    assert "due=$(python3 tools/beta_due.py)" in nightly
    assert "gh workflow run firmware-build.yml --ref dev -f board=both" in nightly
    assert "    if: github.event_name != 'schedule'\n" in _job(text, "build")
    # The publish: master on any run, dev only on a dispatch, never the
    # schedule's own run (whose ref is master's).
    publish = _flat(_job(text, "publish"))
    assert "always() && github.event_name != 'schedule' &&" in publish
    assert ("(github.ref == 'refs/heads/master' || (github.ref == 'refs/heads/dev' "
            "&& github.event_name == 'workflow_dispatch'))") in publish
    # No push cancels a beta's publish, and the schedule's run cancels no
    # release build: three groups.
    conc = text.split("\nconcurrency:\n", 1)[1].split("\njobs:", 1)[0]
    assert "'nightly'" in conc and "'beta'" in conc
    assert "cancel-in-progress: ${{ github.event_name == 'push' }}" in conc


def test_pages_redeploys_after_a_publish_not_after_a_check():
    text = _read(PAGES)
    build = _job(text, "build")
    cond = _flat(build.split("    runs-on:", 1)[0])
    assert ("(github.event.workflow_run.head_branch == 'dev' && "
            "github.event.workflow_run.event == 'workflow_dispatch')") in cond
    assert "github.event.workflow_run.event != 'schedule'" in cond
    assert "needs.gate.outputs.site == 'true'" in cond
    # A run that builds nothing must not displace a waiting deploy, so the
    # serialisation is per job.
    assert "\nconcurrency:" not in text
    assert "    concurrency:\n      group: pages\n      cancel-in-progress: false\n" in build
    assert "      group: pages-deploy\n      cancel-in-progress: false\n" in _job(text, "deploy")


def test_a_dev_push_redeploys_only_for_the_sites_own_sources():
    """Every path that triggers Pages is either the site's own source, which a
    dev push redeploys, or one an image is built from, which reaches /dev/
    with the nightly beta's publish. A path that is neither would reach the
    dev site only with the next release."""
    text = _read(PAGES)
    site = re.compile(re.search(r"^          SITE: '([^']+)'$", text, re.M).group(1))
    firmware = beta_due.push_paths(_read(FIRMWARE))
    assert site.search("site/index.html") and site.search("README.md")
    assert not site.search("runtime/shell/x.py")
    paths = beta_due.push_paths(text)
    assert "site/**" in paths and "runtime/**" in paths
    for path in paths:
        sample = path.replace("**", "x/y.py")
        assert site.search(sample) or beta_due.built_from(sample, firmware), path
