"""`tools/ship.py` and the pre-push hook's half of it, against throwaway
remotes and a stub `gh`: what ship refuses, what it pushes and opens, and
whose bare push the hook refuses."""

import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import ship                                                     # noqa: E402

REPORT = """\
The widget now redraws only its damaged rows, because the full redraw cost a
frame on the smallest board whenever the clock ticked over. The change sits in
the one canvas class, so every tier takes it at once and no board keeps its own
copy of the old loop.

Tested with pytest tests/test_widget.py: 12 passed, and the goldens are
unchanged on every theme.
"""

GH = """#!/bin/sh
echo "$*" >> "{log}"
case "$*" in
  *"pr list"*) [ -f "{log}.open" ] && echo https://github.com/x/y/pull/7 ;;
  *"pr create"*) touch "{log}.open"; echo https://github.com/x/y/pull/7 ;;
esac
exit 0
"""


def git(cwd, *args, env=None):
    return subprocess.run(["git"] + list(args), cwd=cwd, check=True, env=env,
                          capture_output=True, text=True).stdout.strip()


def on_remote(bare):
    return set(git(bare, "for-each-ref", "--format=%(refname:lstrip=2)",
                   "refs/heads/").split())


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A checkout on branch `work` (one commit off dev and next) with the
    hooks installed, origin and gitlab, and a `gh` that logs its calls."""
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = dev\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in (ship.AGENT, ship.SHIPPING, ship.OVERRIDE):
        monkeypatch.delenv(name, raising=False)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "gh").write_text(GH.format(log=tmp_path / "gh.log"))
    (bin_ / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", "%s%s%s" % (bin_, os.pathsep, os.environ["PATH"]))
    main = tmp_path / "main"
    main.mkdir()
    git(main, "init", "-q")
    (main / "README").write_text("hi\n")
    git(main, "add", "README")
    git(main, "commit", "-q", "-m", "first")
    git(main, "branch", "next")
    for remote in ("origin", "gitlab"):
        bare = tmp_path / (remote + ".git")
        git(tmp_path, "init", "-q", "--bare", str(bare))
        git(main, "remote", "add", remote, str(bare))
        git(main, "push", "-q", remote, "dev", "next")
    git(main, "config", "core.hooksPath", os.path.join(ROOT, "tools", "githooks"))
    git(main, "checkout", "-q", "-b", "work")
    (main / "widget").write_text("w\n")
    git(main, "add", "widget")
    git(main, "commit", "-q", "-m", "The widget redraws its damaged rows")
    return main


def gh_log(repo):
    path = repo.parent / "gh.log"
    return path.read_text() if path.exists() else ""


def run(repo, body, capsys):
    path = repo.parent / "body.md"
    path.write_text(body)
    got = ship.main(["--body", str(path)], start=str(repo))
    return got, capsys.readouterr()


@pytest.mark.parametrize("body", [
    "",
    "Small fix, tested.",
    "- The widget redraws its damaged rows\n" * 30,
    REPORT.split("\n\n")[0] + "\nIt reads better as well, and the old loop is gone for good.\n",
])
def test_ship_refuses_a_description_that_says_nothing(repo, capsys, body):
    got, out = run(repo, body, capsys)
    assert got == 2 and "the description is refused" in out.err
    assert "work" not in on_remote(repo.parent / "origin.git")
    assert gh_log(repo) == ""


def test_ship_pushes_both_remotes_and_opens_the_pull_request(repo, capsys, monkeypatch):
    monkeypatch.setenv(ship.AGENT, "1")
    got, out = run(repo, REPORT, capsys)
    assert got == 0, out.err
    assert out.out.strip() == "https://github.com/x/y/pull/7"
    assert "work" in on_remote(repo.parent / "origin.git")
    assert "work" in on_remote(repo.parent / "gitlab.git")
    log = gh_log(repo)
    assert "pr create --base dev --head work --title The widget redraws its damaged rows" in log
    got, out = run(repo, REPORT + "\nAnd one more line.\n", capsys)
    assert got == 0 and "pr edit https://github.com/x/y/pull/7" in gh_log(repo)


def test_ship_refuses_the_branches_with_their_own_rules(repo, capsys):
    git(repo, "checkout", "-q", "dev")
    got, out = run(repo, REPORT, capsys)
    assert got == 2 and "keep their own push rules" in out.err


def test_the_hook_refuses_an_agents_bare_push(repo, monkeypatch):
    monkeypatch.setenv(ship.AGENT, "1")
    p = subprocess.run(["git", "push", "-q", "origin", "work"], cwd=repo,
                       capture_output=True, text=True)
    assert p.returncode != 0 and "tools/ship.py --body" in p.stderr
    assert "work" not in on_remote(repo.parent / "origin.git")
    git(repo, "push", "-q", "gitlab", "work")
    git(repo, "push", "-q", "origin", "work", env=dict(os.environ, **{ship.SHIPPING: "1"}))
    git(repo, "push", "-q", "origin", "--delete", "work")
    assert "work" not in on_remote(repo.parent / "origin.git")


def test_the_hook_lets_a_person_push(repo):
    git(repo, "push", "-q", "origin", "work")
    assert "work" in on_remote(repo.parent / "origin.git")


def test_the_override_is_logged(repo, monkeypatch):
    monkeypatch.setenv(ship.AGENT, "1")
    monkeypatch.setenv(ship.OVERRIDE, "gh is down")
    git(repo, "push", "-q", "origin", "work")
    log = repo / ".git" / "moybyte-preflight" / "overrides.log"
    assert "\twork\tunshipped\tgh is down" in log.read_text()


def test_ship_keeps_the_branches_prune_protects():
    import prune_branches
    assert set(prune_branches.PROTECTED) <= set(ship.OWN_RULES)
    assert all(ship.own_rules(b) for b in ("dev", "master", "next", "deploy-1a2b3c"))
    assert not ship.own_rules("deployer")
