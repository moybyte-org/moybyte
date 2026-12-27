"""`tools/worktree.py` against a throwaway repository: what `new` links and
what it makes its own, and the work `rm` refuses to throw away."""

import os
import re
import subprocess
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import worktree                                                 # noqa: E402

MPY = "firmware/b/.build/micropython"


def git(cwd, *args):
    return subprocess.run(["git", "-c", "protocol.file.allow=always"] + list(args),
                          cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


def commit(cwd, path, text, msg):
    p = os.path.join(cwd, path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)
    git(cwd, "add", path)
    git(cwd, "commit", "-q", "-m", msg)
    return git(cwd, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A main checkout on `dev` with a venv, a host cache, an IDF, and a
    MicroPython tree that has a submodule and a patched (dirty) file."""
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = dev\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    main = tmp_path / "main"
    main.mkdir()
    git(main, "init", "-q")
    commit(main, ".gitignore", ".venv\n.build\nfirmware/*/.build\n", "ignores")
    commit(main, "README", "hi\n", "first")
    (main / ".venv" / "bin").mkdir(parents=True)
    (main / ".venv" / "bin" / "python").write_text("venv")
    (main / ".build" / "host").mkdir(parents=True)
    (main / ".build" / "host" / "x.so").write_text("so")
    (main / "firmware" / "a" / ".build" / "esp-idf").mkdir(parents=True)
    (main / "firmware" / "a" / ".build" / "esp-idf" / "export.sh").write_text("")
    sub = tmp_path / "sublib"
    sub.mkdir()
    git(sub, "init", "-q")
    commit(sub, "lib.c", "int x;\n", "lib")
    mpy = main / MPY
    mpy.mkdir(parents=True)
    git(mpy, "init", "-q")
    commit(mpy, "py/main.c", "stock\n", "v1.28")
    git(mpy, "submodule", "add", "-q", str(sub), "lib/sub")
    git(mpy, "commit", "-q", "-m", "submodule")
    (mpy / "py" / "main.c").write_text("patched\n")
    return main


def new(main, name="wt", *more):
    return worktree.main(["new", name] + list(more), start=str(main))


def rm(main, name="wt", *more):
    return worktree.main(["rm", name] + list(more), start=str(main))


def wt_path(main, name="wt"):
    return main / ".claude" / "worktrees" / name


def test_new_links_the_toolchains_and_caches(repo):
    assert new(repo) == 0
    wt = wt_path(repo)
    for rel in (".venv", ".build/host", "firmware/a/.build/esp-idf"):
        assert os.path.islink(wt / rel)
        assert os.path.realpath(wt / rel) == os.path.realpath(repo / rel)
    assert git(wt, "rev-parse", "--abbrev-ref", "HEAD") == "wt"


def test_new_gives_each_micropython_tree_its_own_stock_checkout(repo):
    new(repo)
    mine = wt_path(repo) / MPY
    assert not os.path.islink(mine) and os.path.isdir(mine / ".git")
    assert git(mine, "rev-parse", "HEAD") == git(repo / MPY, "rev-parse", "HEAD")
    assert (mine / "py" / "main.c").read_text() == "stock\n"
    assert (mine / "lib" / "sub" / "lib.c").read_text() == "int x;\n"
    (mine / "py" / "main.c").write_text("mine\n")
    assert (repo / MPY / "py" / "main.c").read_text() == "patched\n"


def test_new_refuses_a_name_in_use(repo, capsys):
    assert new(repo) == 0
    assert new(repo) == 2
    assert "already exists" in capsys.readouterr().err
    assert worktree.main(["new", "a/b"], start=str(repo)) == 2


def test_rm_refuses_changed_tracked_files_unless_forced(repo, capsys):
    new(repo)
    (wt_path(repo) / "README").write_text("changed\n")
    assert rm(repo) == 2
    assert "tracked file(s) changed" in capsys.readouterr().err
    assert os.path.isdir(wt_path(repo))
    assert rm(repo, "wt", "--force") == 0
    assert not os.path.lexists(wt_path(repo))


def test_rm_refuses_unmerged_commits_and_force_keeps_the_branch(repo, capsys):
    new(repo)
    commit(wt_path(repo), "new.txt", "work\n", "work")
    assert rm(repo) == 2
    assert "1 commit(s) not on dev" in capsys.readouterr().err
    assert rm(repo, "wt", "--force") == 0
    assert "branch wt kept" in capsys.readouterr().out
    assert git(repo, "branch", "--list", "wt")


def test_rm_counts_a_cherry_picked_landing_as_merged(repo, capsys):
    new(repo)
    sha = commit(wt_path(repo), "new.txt", "work\n", "work")
    commit(repo, "other.txt", "x\n", "other")
    git(repo, "cherry-pick", sha)
    assert rm(repo) == 0
    out = capsys.readouterr().out
    assert "freed" in out and "branch wt deleted" in out
    assert not git(repo, "branch", "--list", "wt")


def test_rm_leaves_what_the_links_point_at(repo):
    new(repo)
    os.makedirs(wt_path(repo) / MPY / "ports" / "build-X")
    assert rm(repo) == 0
    assert (repo / ".venv" / "bin" / "python").read_text() == "venv"
    assert (repo / ".build" / "host" / "x.so").read_text() == "so"
    assert (repo / "firmware" / "a" / ".build" / "esp-idf" / "export.sh").exists()
    assert (repo / MPY / "py" / "main.c").read_text() == "patched\n"


def test_rm_refuses_what_is_not_one_of_its_worktrees(repo, capsys):
    assert rm(repo, "nothing") == 2
    assert "is not a worktree" in capsys.readouterr().err


def prune(main, *more):
    return worktree.main(["prune", "--min-age", "0"] + list(more),
                         start=str(main))


def test_rm_counts_a_landing_rebased_through_a_conflict_as_merged(repo, capsys):
    new(repo)
    commit(wt_path(repo), "README", "theirs\n", "the change")
    commit(repo, "README", "ours\n", "dev moved")
    commit(repo, "README", "ours and theirs\n", "the change")
    assert rm(repo) == 0
    assert "branch wt deleted" in capsys.readouterr().out


def test_rm_reads_dev_as_the_remote_branch_when_there_is_one(repo, capsys):
    """A worktree pushes dev without moving the main checkout's dev."""
    remote = repo.parent / "remote.git"
    git(repo.parent, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", "dev")
    new(repo)
    commit(wt_path(repo), "new.txt", "work\n", "work")
    git(wt_path(repo), "push", "-q", "origin", "HEAD:dev")
    assert rm(repo) == 0
    assert "branch wt deleted" in capsys.readouterr().out


def test_rm_reads_dev_as_the_local_branch_when_a_remote_is_stale(repo, capsys):
    """A remote nobody pushes any more trails the local dev: work landed on
    the local dev is landed."""
    remote = repo.parent / "stale.git"
    git(repo.parent, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", "dev")
    new(repo)
    commit(wt_path(repo), "new.txt", "work\n", "work")
    git(repo, "merge", "-q", "--ff-only", "wt")
    assert rm(repo) == 0
    assert "branch wt deleted" in capsys.readouterr().out


def test_rm_counts_a_tree_at_a_release_on_master_as_landed(repo, capsys):
    git(repo, "checkout", "-q", "-b", "master")
    release = commit(repo, "VERSION", "1\n", "release 1")
    git(repo, "checkout", "-q", "dev")
    new(repo, "wt", "--from", release)
    assert rm(repo) == 0
    assert "branch wt deleted" in capsys.readouterr().out


def test_rm_names_dev_and_master_for_work_on_neither(repo, capsys):
    git(repo, "branch", "master")
    new(repo)
    commit(wt_path(repo), "new.txt", "work\n", "work")
    assert rm(repo) == 2
    assert "1 commit(s) not on dev or master" in capsys.readouterr().err


def test_prune_removes_landed_worktrees_and_keeps_the_rest(repo, capsys):
    for name in ("landed", "changed", "ahead"):
        new(repo, name)
    (wt_path(repo, "changed") / "README").write_text("changed\n")
    commit(wt_path(repo, "ahead"), "new.txt", "work\n", "work")
    capsys.readouterr()
    assert prune(repo, "--dry-run") == 0
    out = capsys.readouterr().out
    assert "would remove landed" in out
    assert "kept changed: 1 tracked file(s) changed" in out
    assert "kept ahead: 1 commit(s) not on dev" in out
    assert os.path.isdir(wt_path(repo, "landed"))
    assert prune(repo) == 0
    assert not os.path.lexists(wt_path(repo, "landed"))
    assert os.path.isdir(wt_path(repo, "changed"))
    assert os.path.isdir(wt_path(repo, "ahead"))


def test_prune_keeps_a_worktree_a_process_works_in(repo, capsys):
    new(repo, "live")
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                         cwd=str(wt_path(repo, "live")))
    try:
        capsys.readouterr()
        assert prune(repo) == 0
        assert "kept live: in use by pid %d" % p.pid in capsys.readouterr().out
        assert os.path.isdir(wt_path(repo, "live"))
    finally:
        p.kill()
        p.wait()


def test_prune_keeps_a_worktree_whose_tools_a_process_runs(repo, capsys):
    new(repo, "tools")
    script = wt_path(repo, "tools") / "wait.py"
    script.write_text("import time; time.sleep(30)\n")
    p = subprocess.Popen([sys.executable, str(script)], cwd=str(repo))
    try:
        capsys.readouterr()
        assert prune(repo) == 0
        assert "in use by pid %d" % p.pid in capsys.readouterr().out
        assert os.path.isdir(wt_path(repo, "tools"))
    finally:
        p.kill()
        p.wait()


def test_prune_keeps_a_worktree_a_running_script_names(repo, tmp_path, capsys):
    """A script kept elsewhere, whose command line names no worktree."""
    new(repo, "named")
    new(repo, "named-2")
    script = tmp_path / "steps.sh"
    script.write_text("sleep 30; cd %s\n" % wt_path(repo, "named-2"))
    p = subprocess.Popen(["bash", "steps.sh"], cwd=str(tmp_path), start_new_session=True)
    try:
        capsys.readouterr()
        assert prune(repo) == 0
        out = capsys.readouterr().out
        assert "kept named-2: in use by pid" in out and "removed named:" in out
    finally:
        os.killpg(p.pid, 9)
        p.wait()


@pytest.mark.parametrize("mark", ["dist/p4/ota_build.json", ".build/board_used"])
def test_prune_keeps_a_worktree_that_built_an_image_or_drove_a_board(repo, capsys, mark):
    new(repo, "used")
    wt = wt_path(repo, "used")
    head = os.path.join(git(wt, "rev-parse", "--absolute-git-dir"), "logs", "HEAD")
    text = open(head).read()
    with open(head, "w") as f:              # made a day ago
        f.write(re.sub(r"> \d+ ", "> %d " % (time.time() - 86400), text))
    (wt / mark).parent.mkdir(parents=True, exist_ok=True)
    (wt / mark).write_text("{}")
    git(repo, "config", "core.excludesFile", str(repo / "ignored"))
    (repo / "ignored").write_text("dist/\n.build/\n.venv\n")
    capsys.readouterr()
    assert worktree.main(["prune"], start=str(repo)) == 0
    assert "kept used: used 0 min ago" in capsys.readouterr().out
    os.utime(wt / mark, (0, 0))
    assert worktree.main(["prune"], start=str(repo)) == 0
    assert not wt.exists()


def test_prune_keeps_a_worktree_made_moments_ago(repo, capsys):
    new(repo, "fresh")
    capsys.readouterr()
    assert worktree.main(["prune"], start=str(repo)) == 0
    assert "kept fresh: used 0 min ago" in capsys.readouterr().out
    assert os.path.isdir(wt_path(repo, "fresh"))


def test_prune_keeps_a_worktree_with_untracked_files(repo, capsys):
    new(repo, "notes")
    (wt_path(repo, "notes") / "notes.txt").write_text("a finding\n")
    capsys.readouterr()
    assert prune(repo) == 0
    assert "kept notes: 1 untracked file(s)" in capsys.readouterr().out
    assert os.path.isdir(wt_path(repo, "notes"))


def test_new_starts_at_the_furthest_dev_and_tracks_nothing(repo, tmp_path):
    """A worker starts at what has landed: of the main checkout's dev and the
    remotes', the one that contains the others, whichever remote that is.
    Its branch never pushes to dev by default."""
    for name in ("origin", "gitlab"):
        remote = tmp_path / (name + ".git")
        git(repo, "clone", "-q", "--bare", str(repo), str(remote))
        git(repo, "remote", "add", name, str(remote))
    git(repo, "fetch", "-q", "origin")
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(tmp_path / "gitlab.git"), str(other))
    landed = commit(other, "LANDED", "x\n", "landed elsewhere")
    git(other, "push", "-q", "origin", "dev")
    assert new(repo) == 0
    wt = wt_path(repo)
    assert git(wt, "rev-parse", "HEAD") == landed
    r = subprocess.run(["git", "rev-parse", "--abbrev-ref", "@{upstream}"],
                       cwd=wt, capture_output=True, text=True)
    assert r.returncode != 0


def test_furthest_prints_the_remote_dev_that_contains_the_others(repo, tmp_path,
                                                                  capsys):
    """`furthest dev` is the ref the other tools take their base from."""
    for name in ("origin", "gitlab"):
        remote = tmp_path / (name + ".git")
        git(repo, "clone", "-q", "--bare", str(repo), str(remote))
        git(repo, "remote", "add", name, str(remote))
    other = tmp_path / "other"
    git(tmp_path, "clone", "-q", str(tmp_path / "gitlab.git"), str(other))
    commit(other, "LANDED", "x\n", "landed elsewhere")
    git(other, "push", "-q", "origin", "dev")
    assert worktree.main(["furthest", "dev"], start=str(repo)) == 0
    assert capsys.readouterr().out.strip() == "gitlab/dev"
    assert worktree.main(["furthest", "nope"], start=str(repo)) == 2


@pytest.mark.parametrize("script", ["tools/preflight.sh", "tools/site_local.sh"])
def test_the_tools_read_dev_through_furthest(script):
    """Routing: a tool that takes dev as a base reads it the way `new` does,
    never as one remote's copy, which can go stale."""
    with open(os.path.join(ROOT, script)) as f:
        src = f.read()
    assert "worktree.py\" furthest" in src or "worktree.py furthest" in src
    assert "origin/dev" not in src and "origin dev" not in src


def test_rm_counts_a_landing_on_a_remote_dev_the_local_one_diverged_from(
        repo, tmp_path, capsys):
    """The main checkout's dev holds a commit the remotes have only as a
    cherry-pick, so it diverged from theirs: a tree landed on the remotes'
    dev is still landed."""
    for name in ("origin", "gitlab"):
        remote = tmp_path / (name + ".git")
        git(repo, "clone", "-q", "--bare", str(repo), str(remote))
        git(repo, "remote", "add", name, str(remote))
    new(repo)
    commit(wt_path(repo), "new.txt", "work\n", "work")
    git(wt_path(repo), "push", "-q", "gitlab", "HEAD:dev")
    git(wt_path(repo), "push", "-q", "origin", "HEAD:dev")
    commit(repo, "local.txt", "x\n", "kept on the local dev only")
    assert rm(repo) == 0
    assert "freed" in capsys.readouterr().out


def test_new_installs_the_hooks_when_the_tree_has_them_and_none_are_set(repo):
    commit(repo, "tools/githooks/pre-push", "#!/bin/sh\n", "hooks")
    assert new(repo) == 0
    assert git(repo, "config", "core.hooksPath") == worktree.HOOKS
    git(repo, "config", "core.hooksPath", "elsewhere")
    assert new(repo, "two") == 0
    assert git(repo, "config", "core.hooksPath") == "elsewhere"


def test_new_installs_no_hooks_a_tree_does_not_carry(repo):
    assert new(repo) == 0
    assert subprocess.run(["git", "config", "core.hooksPath"], cwd=repo,
                          capture_output=True).returncode == 1


# -- tools/githooks/reference-transaction --------------------------------------

def _hooked(main):
    git(main, "config", "core.hooksPath", os.path.join(ROOT, "tools", "githooks"))
    other = main.parent / "other"
    git(main, "worktree", "add", "-q", "-b", "side", str(other), "HEAD~1")
    commit(other, "side.txt", "s\n", "side")
    return other


@pytest.mark.parametrize("cmd", [
    ["branch", "-f", "dev", "HEAD"],
    ["update-ref", "refs/heads/dev", "HEAD"],
    ["fetch", "-q", ".", "+HEAD:dev"],
])
def test_a_branch_checked_out_elsewhere_does_not_move(repo, cmd):
    other = _hooked(repo)
    before = git(repo, "rev-parse", "dev")
    p = subprocess.run(["git"] + cmd, cwd=other, capture_output=True, text=True)
    assert p.returncode != 0
    # The hook refuses it; a newer git refuses `branch -f` and `fetch` itself
    # first (2.42 on CI's ubuntu), and either refusal leaves dev where it was.
    assert ("dev is checked out in" in p.stderr and "merge --ff-only" in p.stderr) \
        or "used by worktree" in p.stderr or "checked out at" in p.stderr
    assert git(repo, "rev-parse", "dev") == before
    assert git(repo, "status", "--porcelain", "--untracked-files=no") == ""


def test_a_branch_moves_where_it_is_checked_out_and_free_ones_anywhere(repo):
    other = _hooked(repo)
    commit(repo, "more.txt", "m\n", "a commit on dev, in dev's tree")
    commit(other, "more2.txt", "m\n", "a commit on side, in side's tree")
    git(other, "branch", "loose", "HEAD")
    git(other, "branch", "-f", "loose", "HEAD~1")
    git(other, "branch", "-D", "loose")
    git(other, "checkout", "-q", "--detach")
    git(repo, "branch", "-f", "side", "dev")     # side is checked out nowhere now


def test_the_override_moves_it_anyway(repo):
    other = _hooked(repo)
    env = dict(os.environ, MOYBYTE_MOVE_CHECKED_OUT="1")
    # update-ref: the one move no git refuses on its own, so only the hook stands in it
    subprocess.run(["git", "update-ref", "refs/heads/dev", "HEAD"], cwd=other, env=env,
                   check=True, capture_output=True)
    assert git(repo, "rev-parse", "dev") == git(other, "rev-parse", "HEAD")


def test_new_builds_the_host_mpy_cross_beside_its_own_unix_tree(repo):
    """The code area's carts compile with the host mpy-cross
    (tools/mpy_cart.py's MPY_CROSS), which a new tree's own unix clone does
    not have until it is built: `new` runs `make host-mpy-cross` in it."""
    unix = repo / worktree.UNIX_MPY
    unix.mkdir(parents=True)
    git(unix, "init", "-q")
    commit(unix, "py/main.c", "stock\n", "v1.28")
    commit(repo, "Makefile", "host-mpy-cross:\n\tmkdir -p %s/mpy-cross/build && "
           "touch %s/mpy-cross/build/mpy-cross\n" % (worktree.UNIX_MPY, worktree.UNIX_MPY),
           "make")
    assert new(repo) == 0
    assert (wt_path(repo) / worktree.UNIX_MPY / "mpy-cross" / "build" / "mpy-cross").is_file()
    assert not (repo / worktree.UNIX_MPY / "mpy-cross").exists()
