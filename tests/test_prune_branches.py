"""`tools/prune_branches.py` against a throwaway pair of remotes: what goes
on each remote and here, and what stays."""

import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import prune_branches                                           # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git"] + list(args), cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def commit(cwd, name):
    (cwd / name).write_text(name + "\n")
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", name)


def branches(cwd, where="refs/heads/"):
    """Branch names under `where`, `refs/heads/` or `refs/remotes/R/`."""
    return set(git(cwd, "for-each-ref", "--format=%%(refname:lstrip=%d)"
                   % where.count("/"), where).split()) - {"HEAD"}


def on_remote(bare):
    return branches(bare)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A main checkout on dev with origin and gitlab, each holding:
    `landed` and `held` (merged into dev, `held` checked out in a worktree),
    `shipped` (on master only), `open` (a commit on neither), and
    dev, master and next. `gone` is merged and local only."""
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = dev\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    main = tmp_path / "main"
    main.mkdir()
    git(main, "init", "-q")
    commit(main, "first")
    git(main, "branch", "next")
    git(main, "branch", "master")
    for name in ("landed", "held", "gone"):
        git(main, "checkout", "-q", "-b", name, "dev")
        commit(main, name)
        git(main, "checkout", "-q", "dev")
        git(main, "merge", "-q", "--no-ff", "-m", "merge " + name, name)
    git(main, "checkout", "-q", "-b", "shipped", "master")
    commit(main, "shipped")
    git(main, "checkout", "-q", "master")
    git(main, "merge", "-q", "--ff-only", "shipped")
    git(main, "checkout", "-q", "-b", "open", "dev")
    commit(main, "open")
    git(main, "checkout", "-q", "dev")
    for remote in ("origin", "gitlab"):
        bare = tmp_path / (remote + ".git")
        git(tmp_path, "init", "-q", "--bare", str(bare))
        git(main, "remote", "add", remote, str(bare))
        git(main, "push", "-q", remote, "dev", "master", "next", "landed", "held",
            "shipped", "open")
    git(main, "worktree", "add", "-q", str(tmp_path / "wt"), "held")
    return main


def run(main, *args):
    return prune_branches.main(list(args), start=str(main))


KEPT = {"dev", "master", "next", "held", "open"}


def test_merged_branches_go_everywhere_and_the_rest_stay(repo, capsys):
    assert run(repo) == 0
    out = capsys.readouterr().out
    for remote in ("origin", "gitlab"):
        assert on_remote(repo.parent / (remote + ".git")) == KEPT
        assert "%s: deleted 2\n  landed\n  shipped\n" % remote in out
        assert branches(repo, "refs/remotes/%s/" % remote) == KEPT
    assert branches(repo) == KEPT
    assert "local: deleted 3\n  gone\n  landed\n  shipped\n" in out
    assert "kept 3 branch(es) with commits on neither origin/dev nor origin/master" in out


def test_dry_run_deletes_nothing_and_lists_the_open_ones(repo, capsys):
    before = branches(repo)
    assert run(repo, "--dry-run") == 0
    out = capsys.readouterr().out
    assert branches(repo) == before
    assert on_remote(repo.parent / "origin.git") == KEPT | {"landed", "shipped"}
    assert "origin: would delete 2\n  landed\n  shipped\n" in out
    assert "local: would delete 3\n  gone\n  landed\n  shipped\n" in out
    assert "origin: keeps 4 merged, protected or checked out: dev, held, master, next" in out
    row = [ln.split() for ln in out.splitlines() if ln.startswith("  open ")]
    assert len(row) == 3 and row[0][1:3] == ["1", "1"]


def test_a_rebased_branch_counts_its_landed_commits(repo, capsys):
    git(repo, "checkout", "-q", "-b", "picked", "open")
    git(repo, "checkout", "-q", "dev")
    commit(repo, "between")
    git(repo, "cherry-pick", "open")
    git(repo, "push", "-q", "origin", "dev")
    run(repo, "--dry-run")
    out = capsys.readouterr().out
    rows = {ln.split()[0]: ln.split()[1:3] for ln in out.splitlines()
            if ln.startswith("  picked ")}
    assert rows == {"picked": ["1", "0"]}, out
    assert "picked" in branches(repo)


def test_a_remote_that_does_not_answer_is_skipped(repo, capsys):
    git(repo, "remote", "set-url", "gitlab", str(repo.parent / "nowhere.git"))
    assert run(repo) == 0
    out = capsys.readouterr().out
    assert "gitlab: WARNING: fetch failed" in out
    assert on_remote(repo.parent / "gitlab.git") == KEPT | {"landed", "shipped"}
    assert on_remote(repo.parent / "origin.git") == KEPT
    assert branches(repo) == KEPT


def test_a_branch_pushed_again_since_the_fetch_is_kept(repo, capsys, monkeypatch):
    other = repo.parent / "other"
    git(repo.parent, "clone", "-q", "-b", "landed", str(repo.parent / "origin.git"), str(other))
    plan = prune_branches.plan

    def late(main, prefix, bases, keep):
        got = plan(main, prefix, bases, keep)
        if prefix == "refs/remotes/origin/":
            commit(other, "late")
            git(other, "push", "-q", "origin", "landed")
        return got
    monkeypatch.setattr(prune_branches, "plan", late)
    assert run(repo) == 0
    out = capsys.readouterr().out
    assert "origin: kept landed" in out
    assert on_remote(repo.parent / "origin.git") == KEPT | {"landed"}
