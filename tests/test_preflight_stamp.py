"""The green preflight stamp and the push guard that reads it
(tools/preflight_stamp.py, tools/githooks/pre-push), against throwaway
repositories: a push of dev or master to origin or gitlab goes only
with a stamp for the commit pushed, or with the logged override."""

import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import preflight_stamp  # noqa: E402


def git(cwd, *args, env=None):
    return subprocess.run(["git"] + list(args), cwd=cwd, check=True, env=env,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A checkout with the hooks installed, a remote `gitlab` and a
    worktree: {main, wt, remote, sha}."""
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = dev\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv(preflight_stamp.OVERRIDE, raising=False)
    main = tmp_path / "main"
    main.mkdir()
    git(main, "init", "-q")
    (main / "tools").mkdir()
    shutil.copytree(os.path.join(ROOT, "tools", "githooks"), main / "tools" / "githooks")
    for tool in ("preflight_stamp.py", "ship.py", "prune_branches.py", "worktree.py"):
        shutil.copy(os.path.join(ROOT, "tools", tool), main / "tools")
    git(main, "add", "tools")
    git(main, "commit", "-q", "-m", "tools")
    git(main, "config", "core.hooksPath", "tools/githooks")
    remote = tmp_path / "gitlab.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(main, "remote", "add", "gitlab", str(remote))
    wt = tmp_path / "wt"
    git(main, "worktree", "add", "-q", "-b", "work", str(wt))
    (wt / "a.txt").write_text("a\n")
    git(wt, "add", "a.txt")
    git(wt, "commit", "-q", "-m", "a")
    return {"main": main, "wt": wt, "remote": remote, "sha": git(wt, "rev-parse", "HEAD")}


def push(cwd, *args, env=None):
    return subprocess.run(["git", "push", "-q"] + list(args), cwd=cwd, env=env,
                          capture_output=True, text=True)


def test_a_stamp_lives_in_the_common_dir_every_worktree_reads(repo):
    path = preflight_stamp.write(repo["sha"], {"lane": "full", "web": "0"}, cwd=repo["wt"])
    assert path.startswith(str(repo["main"] / ".git"))
    assert preflight_stamp.read(repo["sha"], cwd=repo["main"])["flags"] == \
        {"lane": "full", "web": "0"}
    assert preflight_stamp.read("f" * 40, cwd=repo["wt"]) is None


@pytest.mark.parametrize("branch", ["dev", "master"])
def test_an_unstamped_guarded_branch_is_refused(repo, branch):
    p = push(repo["wt"], "gitlab", "HEAD:refs/heads/%s" % branch)
    assert p.returncode != 0
    assert "no green preflight stamp" in p.stderr and "tools/preflight.sh" in p.stderr
    assert git(repo["remote"], "for-each-ref") == ""


def test_next_takes_unstamped_merges(repo):
    """next gathers the day's finished branches; the nightly preflight runs on it."""
    p = push(repo["wt"], "gitlab", "HEAD:refs/heads/next")
    assert p.returncode == 0, p.stderr


def test_a_stamped_commit_goes(repo):
    preflight_stamp.write(repo["sha"], {"lane": "full"}, cwd=repo["wt"])
    assert push(repo["wt"], "gitlab", "HEAD:refs/heads/dev").returncode == 0
    assert git(repo["remote"], "rev-parse", "dev") == repo["sha"]


def test_a_work_branch_and_another_remote_are_not_guarded(repo, tmp_path):
    assert push(repo["wt"], "gitlab", "work").returncode == 0
    other = tmp_path / "other.git"
    git(tmp_path, "init", "-q", "--bare", str(other))
    assert push(repo["wt"], str(other), "HEAD:refs/heads/dev").returncode == 0


def test_a_guarded_remote_named_by_its_url_is_guarded(repo):
    p = push(repo["wt"], str(repo["remote"]), "HEAD:refs/heads/master")
    assert p.returncode != 0 and "no green preflight stamp" in p.stderr


def test_the_override_is_said_and_logged(repo):
    env = dict(os.environ, **{preflight_stamp.OVERRIDE: "hotfix, preflight after"})
    p = push(repo["wt"], "gitlab", "HEAD:refs/heads/dev", env=env)
    assert p.returncode == 0
    assert "WITHOUT a green preflight" in p.stderr
    log = (repo["main"] / ".git" / "moybyte-preflight" / "overrides.log").read_text()
    assert repo["sha"] in log and "hotfix, preflight after" in log and "\tdev\t" in log


def test_the_hook_reads_only_branch_updates():
    sha = "1" * 40
    lines = ["refs/heads/x %s refs/heads/dev %s" % (sha, "0" * 40),
             "refs/tags/v1 %s refs/tags/v1 %s" % (sha, "0" * 40),
             "(delete) %s refs/heads/next %s" % ("0" * 40, sha),
             "refs/heads/x %s refs/heads/feature %s" % (sha, "0" * 40)]
    assert preflight_stamp.guarded_updates(lines) == [("dev", sha)]


def _stamp_block():
    text = open(os.path.join(ROOT, "tools", "preflight.sh"), encoding="utf-8").read()
    start = text.index('STAMP_HEAD="$(git rev-parse HEAD')
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def _run_stamp(cwd, between=""):
    script = ('PY=%s WEB=1 FIRMWARE=0 NATIVE=0\n' % sys.executable + _stamp_block()
              + between + "\nstamp_green full\n")
    return subprocess.run(["bash", "-c", script], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


def test_preflight_stamps_the_clean_commit_it_checked(repo):
    out = _run_stamp(repo["wt"])
    assert "stamped" in out
    stamp = preflight_stamp.read(repo["sha"], cwd=repo["wt"])
    assert stamp["flags"] == {"lane": "full", "web": "1", "firmware": "0", "native": "0"}


@pytest.mark.parametrize("spoil", [
    "echo changed > a.txt",                                   # dirty at the end
    "git commit -q --allow-empty -m moved",                   # HEAD moved
])
def test_preflight_stamps_nothing_it_did_not_check(repo, spoil):
    out = _run_stamp(repo["wt"], "\n" + spoil)
    assert "NOT stamped" in out
    assert not os.path.isdir(repo["main"] / ".git" / "moybyte-preflight")


def test_preflight_stamps_nothing_on_a_tree_dirty_at_the_start(repo):
    (repo["wt"] / "a.txt").write_text("changed\n")
    script = ('PY=%s WEB=0 FIRMWARE=0 NATIVE=0\n' % sys.executable + _stamp_block()
              + "\ngit checkout -q a.txt\nstamp_green full\n")
    out = subprocess.run(["bash", "-c", script], cwd=repo["wt"], check=True,
                         capture_output=True, text=True).stdout
    assert "NOT stamped" in out


def test_both_green_ends_of_preflight_stamp():
    text = open(os.path.join(ROOT, "tools", "preflight.sh"), encoding="utf-8").read()
    for verdict, lane in (("(docs lane). A push", "docs"), ("green in %s. A push", "full")):
        at = text.index(verdict)
        assert "stamp_green %s" % lane in text[at - 200:at]


OUTPUT = """....F
E       AssertionError: a diff
%s
FAILED tests/test_a.py::test_x[one two] - AssertionError: a - b
FAILED tests/test_a.py::test_y
ERROR tests/test_b.py - ImportError
3 failed, 9 passed in 1.0s
""" % "\n".join("E   row %d" % i for i in range(60))


def _step_block():
    text = open(os.path.join(ROOT, "tools", "preflight.sh"), encoding="utf-8").read()
    start = text.index("now_ms() {")
    return text[start:text.index("\n}\n", text.index("\nstep() {")) + 3]


def test_a_failed_step_says_its_tests_first_and_keeps_them(repo):
    """The names ahead of the diff that would hide them, and a line beside
    the stamps with the commit and whether the tree was its own; all it said in a file it names."""
    (repo["wt"] / "out.txt").write_text(OUTPUT)
    (repo["wt"] / "a.txt").write_text("changed\n")
    script = ("PY=%s fails=0 failed=()\n" % sys.executable + _step_block()
              + "step suite bash -c 'cat out.txt; exit 1'\nstep docs bash -c 'echo stale; exit 1'\n"
              + "step fine true\necho fails=$fails\n")
    out = subprocess.run(["bash", "-c", script], cwd=repo["wt"], check=True,
                         capture_output=True, text=True).stdout
    said = [ln[5:] for ln in out.splitlines() if ln.startswith("   | ")]
    assert said[0].startswith("FAILED tests/test_a.py::test_x[one two] - ")
    assert said[1:3] == ["FAILED tests/test_a.py::test_y", "ERROR tests/test_b.py - ImportError"]
    assert "3 failed, 9 passed in 1.0s" in said and "E   row 59" in said and "E   row 0" not in said
    assert "fails=2" in out and "ok " in out.split("== fine")[1]
    kept = [json.loads(ln) for ln in
            (repo["main"] / ".git" / "moybyte-preflight" / "failed.jsonl").read_text().splitlines()]
    assert [(k["sha"], k["dirty"], k["step"]) for k in kept] == [
        (repo["sha"], True, "suite"), (repo["sha"], True, "docs")]
    assert kept[0]["failed"] == ["tests/test_a.py::test_x[one two]", "tests/test_a.py::test_y",
                                 "tests/test_b.py"]
    assert kept[1]["failed"] == [] and kept[1]["said"] == ["stale"]
    whole = [ln.split(": ", 1)[1] for ln in out.splitlines() if ln.startswith("   all of it: ")]
    assert [os.path.basename(p) for p in whole] == [k["output"] for k in kept]
    assert [open(p).read() for p in whole] == [OUTPUT, "stale\n"]


def _quick(repo, red=""):
    """preflight.sh --quick on a tree whose Python records what it is asked
    for: (exit code, its output, the pytest runs' files). The run whose
    arguments hold `red` fails."""
    wt = repo["wt"]
    for name in ("preflight.sh", "preflight_quick_suites.txt"):
        shutil.copy(os.path.join(ROOT, "tools", name), wt / "tools")
    fake = wt / ".venv" / "bin"
    fake.mkdir(parents=True, exist_ok=True)
    (fake / "python").write_text(
        '#!/bin/bash\ncase "$1" in\n  tools/preflight_stamp.py) exec %s "$@" ;;\nesac\n'
        'echo "$@" >> calls.txt\n%s' % (
            sys.executable, 'case "$*" in *%s*) exit 1 ;; esac\n' % red if red else ""))
    (fake / "python").chmod(0o755)
    (wt / "Makefile").write_text("unix-micropython:\n\t@true\n")
    (wt / "calls.txt").write_text("")
    p = subprocess.run(["bash", "tools/preflight.sh", "--quick", "--native"], cwd=wt,
                       capture_output=True, text=True)
    runs = [[w for w in ln.split() if w.startswith("tests/")]
            for ln in (wt / "calls.txt").read_text().splitlines() if "pytest" in ln]
    return p.returncode, p.stdout + p.stderr, runs


def test_the_quick_set_runs_the_readers_first_and_stamps_nothing(repo):
    listed = {"first": [], "then": []}
    with open(os.path.join(ROOT, "tools", "preflight_quick_suites.txt"), encoding="utf-8") as f:
        for ln in f:
            if not ln.startswith("#"):
                group, path = ln.split()
                listed[group].append(path)
                assert os.path.isfile(os.path.join(ROOT, path)), path
    code, out, runs = _quick(repo)
    assert code == 0, out
    assert runs == [listed["first"], listed["then"]] and all(runs)
    assert "Nothing is stamped" in out and preflight_stamp.read(repo["sha"], cwd=repo["wt"]) is None
    code, out, runs = _quick(repo, red="test_code_maps")
    assert code == 1 and "the tests that read the tree" in out.splitlines()[-1]
    assert runs == [listed["first"]], "a red reader ends the run"


def test_make_hooks_installs_the_hooks_path():
    mk = open(os.path.join(ROOT, "Makefile"), encoding="utf-8").read()
    assert "core.hooksPath tools/githooks" in mk
    assert "setup: hooks" in mk
    for hook in ("pre-push", "reference-transaction"):
        assert os.access(os.path.join(ROOT, "tools", "githooks", hook), os.X_OK)


def test_check_reads_a_short_sha(repo, capsys, monkeypatch):
    monkeypatch.chdir(repo["wt"])
    assert preflight_stamp.main(["check", repo["sha"][:9]]) == 1
    preflight_stamp.write(repo["sha"], {"lane": "docs"})
    assert preflight_stamp.main(["check", repo["sha"][:9]]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["sha"] == repo["sha"]


# -- the GitHub status --------------------------------------------------------

class _Ran:
    def __init__(self, *results):
        self.results, self.cmds = list(results), []

    def __call__(self, cmd, **kw):
        self.cmds.append(cmd)
        got = self.results.pop(0)
        if isinstance(got, Exception):
            raise got
        code, err = got
        return subprocess.CompletedProcess(cmd, code, "", err)


@pytest.mark.parametrize("url, repo", [
    ("git@github.com:moybyte-org/moybyte.git", "moybyte-org/moybyte"),
    ("https://github.com/moybyte-org/moybyte", "moybyte-org/moybyte"),
    ("https://gitlab.com/moybyte-group/moybyte.git", None),
    ("/tmp/x.git", None),
])
def test_only_a_github_remote_names_a_repository(url, repo):
    assert preflight_stamp.github_repo(url) == repo


def test_a_stamp_is_posted_to_origins_github_repository(repo):
    git(repo["main"], "remote", "add", "origin", "git@github.com:o/r.git")
    ran = _Ran((0, ""))
    assert preflight_stamp.post_status(repo["sha"], repo["wt"], run=ran) is True
    assert ran.cmds[0][:4] == ["gh", "api", "-X", "POST"]
    assert ran.cmds[0][4] == "repos/o/r/statuses/" + repo["sha"]
    assert "context=preflight" in ran.cmds[0] and "state=success" in ran.cmds[0]


def test_no_github_origin_posts_nothing(repo):
    ran = _Ran()
    assert preflight_stamp.post_status(repo["sha"], repo["wt"], run=ran) is None
    assert ran.cmds == []


@pytest.mark.parametrize("result", [FileNotFoundError("gh"), (1, "HTTP 401: Bad credentials")])
def test_a_failed_post_is_a_warning(repo, capsys, result):
    git(repo["main"], "remote", "add", "origin", "git@github.com:o/r.git")
    assert preflight_stamp.post_status(repo["sha"], repo["wt"], run=_Ran(result)) is False
    assert "WARNING" in capsys.readouterr().err


def test_a_commit_github_lacks_is_posted_once_the_push_lands(repo):
    git(repo["main"], "remote", "add", "origin", "git@github.com:o/r.git")
    ran = _Ran((1, "HTTP 422: No commit found for SHA"), (0, ""))
    slept = []
    assert preflight_stamp.post_status_when_pushed(
        repo["sha"], repo["wt"], run=ran, sleep=slept.append) is True
    assert len(ran.cmds) == 2 and len(slept) == 1


def test_a_push_to_github_leaves_a_poster_for_each_stamped_commit(repo):
    url = "git@github.com:o/r.git"
    git(repo["main"], "remote", "add", "origin", url)
    preflight_stamp.write(repo["sha"], {"lane": "full"}, cwd=repo["wt"])
    lines = ["refs/heads/dev %s refs/heads/dev %s" % (repo["sha"], "0" * 40),
             "refs/heads/work %s refs/heads/work %s" % ("1" * 40, "0" * 40)]
    spawned = []
    assert preflight_stamp.pre_push("origin", url, lines, {}, cwd=repo["wt"],
                                    spawn=lambda sha, cwd: spawned.append(sha)) == 0
    assert spawned == [repo["sha"]]
    spawned.clear()
    assert preflight_stamp.pre_push("gitlab", str(repo["remote"]), lines, {}, cwd=repo["wt"],
                                    spawn=lambda sha, cwd: spawned.append(sha)) == 0
    assert spawned == []
