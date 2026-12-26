"""The dev deploy's refusals: tools/deploy_dev.py publishes the beta and
/dev/ from one commit, tools/release_publish.py builds only from a clean tree
at it, and tools/publish_firmware_release.py publishes only images whose
build names it with nothing on top. Each refuses before anything is built,
uploaded or deployed."""

import importlib.util
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


deploy_dev = _load("tools/deploy_dev.py", "_moy_deploy_dev")
release_publish = _load("tools/release_publish.py", "_moy_release_publish")
publish = _load("tools/publish_firmware_release.py", "_moy_publish_commit")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import web_pack  # noqa: E402

SHA = "4608bbe91c0ffee0000000000000000000000000"


def _git(cwd, *args):
    return subprocess.run(("git", "-C", str(cwd)) + args, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A main checkout pushed to a remote `origin` at dev and master, a
    worktree of it at dev's tip, and the stable checkout: a worktree on
    master holding the site's tools. {main, tree, tip, master, remote}."""
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    remote = tmp_path / "remote.git"
    main = tmp_path / "main"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "dev", str(main)], check=True)
    for k, v in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
        _git(main, "config", k, v)
    (main / "a.txt").write_text("a\n")
    _git(main, "add", "a.txt")
    _git(main, "commit", "-q", "-m", "a")
    _git(main, "branch", "master")
    _git(main, "remote", "add", "origin", str(remote))
    _git(main, "push", "-q", "origin", "dev", "master")
    tree = tmp_path / "tree"
    _git(main, "worktree", "add", "-q", "--detach", str(tree), "dev")
    master = tmp_path / "master"
    _git(main, "worktree", "add", "-q", str(master), "master")
    (master / "tools").mkdir(parents=True)
    for name in ("site_local.sh", "site_deploy_cf.sh"):
        (master / "tools" / name).write_text("#!/bin/sh\n")
    _git(master, "add", "tools")
    _git(master, "commit", "-q", "-m", "site tools")
    _git(master, "push", "-q", "origin", "master")
    return {"main": main, "tree": tree, "tip": _git(main, "rev-parse", "dev"),
            "master": master, "remote": remote}


# -- tools/deploy_dev.py -----------------------------------------------------

def test_a_clean_worktree_at_the_tip_passes(repo):
    assert deploy_dev.check_tree(str(repo["tree"]), repo["tip"]) == repo["tip"]


def test_the_main_checkout_is_refused(repo):
    with pytest.raises(deploy_dev.Refused, match="main checkout"):
        deploy_dev.check_tree(str(repo["main"]), repo["tip"])


def test_a_tree_with_tracked_changes_is_refused(repo):
    (repo["tree"] / "a.txt").write_text("changed\n")
    with pytest.raises(deploy_dev.Refused, match="tracked changes"):
        deploy_dev.check_tree(str(repo["tree"]), repo["tip"])


def test_an_untracked_file_is_no_change(repo):
    (repo["tree"] / "dist.bin").write_text("built\n")
    assert deploy_dev.check_tree(str(repo["tree"]), repo["tip"]) == repo["tip"]


def test_a_tree_off_the_tip_is_refused(repo):
    (repo["tree"] / "b.txt").write_text("b\n")
    _git(repo["tree"], "add", "b.txt")
    _git(repo["tree"], "commit", "-q", "-m", "b")
    with pytest.raises(deploy_dev.Refused, match="not dev's tip"):
        deploy_dev.check_tree(str(repo["tree"]), repo["tip"])


def test_a_dev_tree_with_local_changes_is_refused(repo):
    deploy_dev.check_dev_tree(str(repo["tree"] / "absent"))
    deploy_dev.check_dev_tree(str(repo["tree"]))
    (repo["tree"] / "a.txt").write_text("changed\n")
    with pytest.raises(deploy_dev.Refused, match="local changes"):
        deploy_dev.check_dev_tree(str(repo["tree"]))


def test_the_signing_keys_must_be_named(tmp_path):
    key = tmp_path / "k.pem"
    key.write_text("-")
    named = {deploy_dev.KEY_ENV: str(key),
             deploy_dev.LUA_KEY_ENV: "-----BEGIN PRIVATE KEY-----\n..."}
    deploy_dev.check_key(named)
    for name in named:
        with pytest.raises(deploy_dev.Refused, match=r"\$%s is not set" % name):
            deploy_dev.check_key({k: v for k, v in named.items() if k != name})
        with pytest.raises(deploy_dev.Refused, match=r"\$%s names no file" % name):
            deploy_dev.check_key(dict(named, **{name: str(tmp_path / "none.pem")}))


def _args(repo, tmp_path, **kw):
    carts = tmp_path / "carts"
    carts.mkdir(exist_ok=True)
    (carts / "index.json").write_text("{}")
    argv = ["--from", str(kw.pop("tree", repo["tree"])), "--master", str(repo["master"]),
            "--carts", str(carts), "--out", str(tmp_path / "site"), "--dry-run"]
    return argv + kw.pop("extra", [])


@pytest.mark.parametrize("spoil, why", [
    ("dirty", "tracked changes"),
    ("behind", "not dev's tip"),
    ("main", "main checkout"),
    ("commit", "is not dev's tip"),
    ("master dirty", "has local changes"),
    ("master diverged", "has diverged"),
])
def test_a_refused_deploy_runs_nothing(repo, tmp_path, monkeypatch, capsys, spoil, why):
    ran = []
    monkeypatch.setattr(deploy_dev, "run", lambda cmd, cwd, env=None: ran.append(cmd))
    which = deploy_dev.shutil.which   # the site's tools, absent from CI's container
    monkeypatch.setattr(deploy_dev.shutil, "which",
                        lambda t: "/bin/true" if t in deploy_dev.SITE_TOOLS else which(t))
    key = tmp_path / "k.pem"
    key.write_text("-")
    monkeypatch.setenv(deploy_dev.KEY_ENV, str(key))
    monkeypatch.setenv(deploy_dev.LUA_KEY_ENV, str(key))
    kw = {}
    if spoil == "dirty":
        (repo["tree"] / "a.txt").write_text("changed\n")
    elif spoil == "behind":
        (repo["main"] / "c.txt").write_text("c\n")
        _git(repo["main"], "add", "c.txt")
        _git(repo["main"], "commit", "-q", "-m", "c")
        _git(repo["main"], "push", "-q", "origin", "dev")
    elif spoil == "main":
        kw["tree"] = repo["main"]
    elif spoil == "master dirty":
        _master_moves(repo)
        (repo["master"] / "a.txt").write_text("changed\n")
    elif spoil == "master diverged":
        _master_moves(repo)
        (repo["master"] / "c.txt").write_text("c\n")
        _git(repo["master"], "add", "c.txt")
        _git(repo["master"], "commit", "-q", "-m", "only here")
    else:
        kw["extra"] = ["--commit", "HEAD~0^{tree}"]
    master = _git(repo["master"], "rev-parse", "HEAD")
    assert deploy_dev.main(_args(repo, tmp_path, **kw)) == 1
    assert ran == []
    err = capsys.readouterr().err
    assert "!! deploy_dev:" in err and why in err
    assert _git(repo["master"], "rev-parse", "HEAD") == master


def _master_moves(repo):
    """A commit on the remote's master the stable checkout does not have."""
    other = repo["main"].parent / "other"
    _git(repo["main"], "worktree", "add", "-q", "--detach", str(other), "origin/master")
    (other / "d.txt").write_text("d\n")
    _git(other, "add", "d.txt")
    _git(other, "commit", "-q", "-m", "master moved")
    _git(other, "push", "-q", "origin", "HEAD:master")
    return _git(other, "rev-parse", "HEAD")


def test_the_stable_checkout_moves_only_by_fast_forward(repo):
    master = str(repo["master"])
    here = _git(master, "rev-parse", "HEAD")
    assert deploy_dev.check_master(master, here, "origin") is False
    tip = _master_moves(repo)
    assert deploy_dev.check_master(master, tip, "origin") is True
    _git(master, "checkout", "-q", "--detach")
    with pytest.raises(deploy_dev.Refused, match="not on master"):
        deploy_dev.check_master(master, tip, "origin")


def test_without_from_it_makes_its_own_worktree_at_the_tip(repo, monkeypatch):
    ran = []
    monkeypatch.setattr(deploy_dev, "ROOT", str(repo["main"]))
    monkeypatch.setattr(deploy_dev, "run", lambda cmd, cwd, env=None: ran.append(cmd))
    want = repo["main"] / ".claude" / "worktrees" / ("deploy-" + repo["tip"][:9])
    assert deploy_dev.own_tree(repo["tip"], "origin") == str(want)
    assert ran[0][-4:] == ["new", "deploy-" + repo["tip"][:9], "--from", repo["tip"]]
    assert ran[0][1].endswith("tools/worktree.py")
    want.mkdir(parents=True)
    assert deploy_dev.own_tree(repo["tip"], "origin") == str(want)
    assert len(ran) == 1, "an earlier run's tree is taken, not made again"


def test_a_dry_run_without_from_moves_the_stable_checkout_then_builds(
        repo, tmp_path, monkeypatch, capsys):
    ran = []

    def run(cmd, cwd, env=None):
        ran.append(cmd)
        if cmd[0] == "git":
            subprocess.run(cmd, cwd=cwd, check=True, capture_output=True)
    monkeypatch.setattr(deploy_dev, "run", run)
    monkeypatch.setattr(deploy_dev, "ROOT", str(repo["main"]))
    monkeypatch.setattr(deploy_dev.venv_guard, "ensure", lambda *a, **k: None)
    monkeypatch.setattr(deploy_dev, "SITE_TOOLS", ())
    monkeypatch.setattr(deploy_dev, "own_tree", lambda tip, remote: str(repo["tree"]))
    (repo["tree"] / ".venv" / "bin").mkdir(parents=True)
    (repo["tree"] / ".venv" / "bin" / "python").write_text("")
    key = tmp_path / "k.pem"
    key.write_text("-")
    monkeypatch.setenv(deploy_dev.KEY_ENV, str(key))
    monkeypatch.setenv(deploy_dev.LUA_KEY_ENV, str(key))
    tip = _master_moves(repo)
    argv = [a for a in _args(repo, tmp_path) if a not in ("--from", str(repo["tree"]))]
    assert deploy_dev.main(argv) == 0, capsys.readouterr().err
    assert _git(repo["master"], "rev-parse", "HEAD") == tip
    firsts = [c[1] if c[0] == "make" else c[3] if c[0] == "git" else c[0] for c in ran]
    assert firsts.index("merge") < firsts.index("publish-beta")
    assert deploy_dev.QUESTION not in capsys.readouterr().out    # nothing went out


def test_the_flasher_images_must_name_the_commit(tmp_path):
    beta = tmp_path / "beta"
    for board, commit in (("p4", SHA), ("tdeck", SHA), ("c3_zero", "13d2d9899" + "0" * 31)):
        (beta / board).mkdir(parents=True)
        (beta / board / "source.json").write_text(json.dumps({"commit": commit}))
    commits = deploy_dev.beta_commits(str(beta))
    assert deploy_dev.stale_images(commits, SHA) == ["c3_zero"]
    assert deploy_dev.stale_images({b: SHA for b in commits}, SHA) == []
    assert deploy_dev.stale_images({}, SHA) == ["(no beta image fetched)"]


# -- tools/release_publish.py --commit ---------------------------------------

def test_release_publish_builds_only_a_clean_tree_at_the_commit(repo):
    tree, tip = str(repo["tree"]), repo["tip"]
    assert release_publish.tree_at(tree, tip) is None
    assert "no commit" in release_publish.tree_at(tree, "f" * 40)
    (repo["tree"] / "a.txt").write_text("changed\n")
    assert "tracked changes" in release_publish.tree_at(tree, tip)


def test_release_publish_refuses_before_building(repo, monkeypatch):
    built = []
    monkeypatch.setattr(release_publish, "ROOT", str(repo["tree"]))
    monkeypatch.setattr(release_publish, "run", lambda cmd, env=None: built.append(cmd))
    (repo["tree"] / "a.txt").write_text("changed\n")
    with pytest.raises(SystemExit, match="nothing built or published"):
        release_publish.main(["--channel", "unstable", "--commit", repo["tip"], "--dry-run"])
    assert built == []


# -- tools/publish_firmware_release.py --commit -------------------------------

def _stamp(artifacts, board, commit):
    folder = artifacts / ("moybyte-firmware-%s" % board)
    folder.mkdir(parents=True)
    if commit is not None:
        (folder / publish.OTA_STAMP).write_text(json.dumps(
            {"channel": "unstable", "version": 1, "label": "beta", "board": board,
             "commit": commit, "dev": False}))


def test_an_image_of_the_commit_is_published():
    publish.refuse_commit({"commit": SHA[:8]}, "p4", SHA)
    publish.refuse_commit({"commit": SHA[:10]}, "p4", SHA)


@pytest.mark.parametrize("commit, why", [
    (SHA[:8] + "+", "tracked changes"),
    ("13d2d989", "not 4608bbe9"),
    ("unknown", "not 4608bbe9"),
    ("", "unrecorded"),
    (SHA[:4], "not 4608bbe9"),
])
def test_an_image_of_another_tree_is_refused(commit, why):
    with pytest.raises(web_pack.PageError, match=why):
        publish.refuse_commit({"commit": commit}, "p4", SHA)


def test_the_publish_stages_nothing_when_one_image_is_refused(tmp_path, monkeypatch, capsys):
    artifacts = tmp_path / "artifacts"
    _stamp(artifacts, "p4", SHA[:8])
    _stamp(artifacts, "tdeck", SHA[:8] + "+")
    _stamp(artifacts, "c3_zero", None)
    assert [b for b, _ in publish.check_commit(str(artifacts), SHA)] == ["c3_zero", "tdeck"]

    def no_store(*a, **k):
        raise AssertionError("the release was opened")
    monkeypatch.setattr(publish.release_store, "Release", no_store)
    monkeypatch.setattr(sys, "argv", ["publish", "--artifacts", str(artifacts),
                                      "--channel", "unstable", "--commit", SHA, "--dry-run"])
    assert publish.main() == 1
    assert "nothing published" in capsys.readouterr().err


def test_the_tip_is_the_remotes(repo):
    assert deploy_dev.remote_tip(str(repo["tree"]), "origin") == repo["tip"]
    assert deploy_dev.remote_tip(str(repo["tree"]), str(repo["remote"])) == repo["tip"]
    with pytest.raises(deploy_dev.Refused, match="cannot read"):
        deploy_dev.remote_tip(str(repo["tree"]), str(repo["main"] / "nowhere"))


def test_release_publish_refuses_a_board_left_unbuilt(repo, monkeypatch):
    published = []
    monkeypatch.setattr(release_publish, "ROOT", str(repo["tree"]))
    monkeypatch.setattr(release_publish, "run", lambda cmd, env=None: published.append(cmd))
    monkeypatch.setattr(release_publish.board_caps, "board_dirs",
                        lambda: {"p4": "p4dir", "c3_zero": "c3dir"})
    monkeypatch.setattr(release_publish, "dist_dir", lambda d: str(repo["tree"] / "nodist"))
    monkeypatch.setattr(release_publish, "collect", lambda boards, out: ["p4"])
    with pytest.raises(SystemExit, match="no images of c3_zero"):
        release_publish.main(["--channel", "unstable", "--commit", repo["tip"],
                              "--skip-build", "--dry-run"])
    assert published == []
