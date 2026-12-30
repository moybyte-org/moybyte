"""Cutting a release: the version bump that rides the dev -> master merge.

`make release` (tools/release.py) is the only thing that touches
FIRMWARE_VERSION, so the transform is worth pinning: it is edited into a frozen
device module by regex, and a bad edit ships a firmware whose version is a
syntax error or -- worse, because nothing would notice -- unchanged.

The git sequence around it runs against throwaway repositories (`rel`
below): an `origin` and a `gitlab` remote, the main checkout on dev, and the
worktree a release is cut from.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import preflight_stamp  # noqa: E402
import release  # noqa: E402
import release_notes  # noqa: E402
import venv_guard  # noqa: E402


SRC = '''\
#   FIRMWARE_VERSION -- monotonic build number, bumped per stable release.
#       Standing guidance lives up here and must survive a bump.
FIRMWARE_VERSION = 2            # v2: the SD<->display boot fix (#56), Sky Run
                                # (#54), and the OTA online path (#53).
FIRMWARE_CHANNEL = "stable"
'''


def test_the_bump_increments_and_rewrites_the_note():
    out, new = release.bump_text(SRC, "the dev/master split")
    assert new == 3
    assert "FIRMWARE_VERSION = 3            # v3: the dev/master split\n" in out
    # The note described v2, so it goes with v2 -- all of it, including the
    # lines it ran onto.
    assert "Sky Run" not in out
    assert "(#54)" not in out
    # Standing guidance above the constant is not a release note; it stays.
    assert "Standing guidance lives up here" in out
    # Nothing below it moved.
    assert out.endswith('FIRMWARE_CHANNEL = "stable"\n')


def test_a_bump_without_notes_still_labels_the_version():
    out, new = release.bump_text(SRC)
    assert new == 3
    assert "FIRMWARE_VERSION = 3            # v3\n" in out


def test_bumps_compose():
    """Two releases in a row land on N+2, not on a mangled line."""
    once, _ = release.bump_text(SRC, "first")
    twice, new = release.bump_text(once, "second")
    assert new == 4
    assert "FIRMWARE_VERSION = 4            # v4: second\n" in twice
    assert "first" not in twice


def test_a_missing_constant_stops_the_release():
    with pytest.raises(release.Stop):
        release.bump_text("FIRMWARE_CHANNEL = 'stable'\n")


def test_the_real_module_is_still_shaped_the_way_the_bump_expects():
    """The regex edits a file this tool does not own. If moy_ota's declaration
    ever changes shape, fail here rather than in the middle of a release."""
    text = Path(release.MOY_OTA).read_text(encoding="utf-8")
    assert len(release.VERSION_RE.findall(text)) == 1
    out, new = release.bump_text(text, "smoke")
    assert new == release.read_version() + 1
    assert re.search(r"^FIRMWARE_VERSION = %d\b" % new, out, re.MULTILINE)


def test_it_releases_dev_into_master_and_not_the_other_way():
    assert release.DEV == "dev"
    assert release.MAIN == "master"


def test_make_release_is_wired_up():
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "tools/release.py" in mk
    assert re.search(r"^release:", mk, re.MULTILINE)
    assert "release" in re.search(r"^VENV_TARGETS :=(.+?)\n\n", mk,
                                  re.MULTILINE | re.DOTALL).group(1)


# -- the human name (the only version anyone outside the code reads) ---------

def test_the_name_is_a_pure_transform():
    src = 'FIRMWARE_NAME = "0.6"\nFIRMWARE_CHANNEL = "stable"\n'
    out = release.name_text(src, "0.7")
    assert 'FIRMWARE_NAME = "0.7"' in out
    assert 'FIRMWARE_CHANNEL = "stable"' in out      # nothing else disturbed


def test_the_name_keeps_its_trailing_comment():
    src = 'FIRMWARE_NAME = "0.6"   # what a human calls it\n'
    assert release.name_text(src, "1.0") == \
        'FIRMWARE_NAME = "1.0"   # what a human calls it\n'


def test_a_missing_name_constant_is_a_clear_stop():
    try:
        release.name_text("FIRMWARE_VERSION = 2\n", "0.7")
    except release.Stop as exc:
        assert "FIRMWARE_NAME" in str(exc)
    else:
        raise AssertionError("a missing constant passed silently")


def _load_moy_ota():
    import importlib.util
    spec = importlib.util.spec_from_file_location("moy_ota_rel", release.MOY_OTA)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_shipped_module_carries_a_well_shaped_name():
    name = release.read_name()
    assert release.NAME_SHAPE.match(name), name
    assert _load_moy_ota().FIRMWARE_NAME == name


def test_the_label_a_kid_reads_prefers_the_name_over_the_counter():
    """Precedence: the build's stamp, else the release name, else the counter.

    Asserted by setting the module globals rather than by reading whatever this
    machine last built -- moy_ota imports a gitignored `_ota_build` when one is
    lying around, so "what does version_label() say here" is a fact about the
    developer's last build, not about the source.
    """
    mod = _load_moy_ota()
    u = mod.OtaUpdater(lambda fn: fn())

    mod.FIRMWARE_LABEL, mod.FIRMWARE_NAME, mod.FIRMWARE_VERSION = None, "0.6", 3
    assert u.version_label() == "0.6", "the counter leaked out to the kid"

    # A beta stamps its own label, and it must win -- its VERSION is an epoch.
    mod.FIRMWARE_LABEL = "beta 2026-08-02 14:02"
    assert u.version_label() == "beta 2026-08-02 14:02"

    # And with neither, the raw counter is the honest last resort.
    mod.FIRMWARE_LABEL, mod.FIRMWARE_NAME = None, None
    assert u.version_label() == "v3"


def test_a_malformed_name_never_becomes_a_tag():
    # It ends up in a git tag and on the kid's update screen, so "v0.6" or "0,6"
    # has to fail here rather than halfway through a merge.
    for bad in ("v0.6", "0,6", "0.6-rc1", "0", "", "0.6.1.2"):
        assert not release.NAME_SHAPE.match(bad), bad
    for good in ("0.6", "1.0", "0.6.1", "12.34.56"):
        assert release.NAME_SHAPE.match(good), good


def test_the_gate_is_cis_host_lane_not_make_test():
    """`make test` is the part of CI that needs only the venv. Every step
    preflight adds compares a DERIVED ARTIFACT to its sources, which is exactly
    what a release must not ship stale."""
    src = open(release.__file__, encoding="utf-8").read()
    body = src.split("def gate(")[1].split("\ndef ")[0]
    assert "tools" in body and "preflight.sh" in body
    assert '"make", "test"' not in body
    assert (ROOT / "tools" / "preflight.sh").exists()


def test_the_bump_counts_up_from_masters_version_when_devs_side_won():
    out, new = release.bump_text(SRC, "x", floor=7)
    assert new == 8 and "FIRMWARE_VERSION = 8 " in out
    assert release.bump_text(SRC, floor=1)[1] == 3


# -- the cut, against throwaway repositories -----------------------------------

OTA = '''FIRMWARE_VERSION = %d            # v%d
FIRMWARE_NAME = "%s"
'''


def git(cwd, *args, check=True):
    p = subprocess.run(["git"] + list(args), cwd=cwd, capture_output=True, text=True)
    if check and p.returncode:
        raise AssertionError("git %s: %s" % (" ".join(args), p.stderr))
    return p.stdout.strip()


def write(tree, path, text, msg):
    full = os.path.join(str(tree), path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write(text)
    git(tree, "add", path)
    git(tree, "commit", "-q", "-m", msg)
    return git(tree, "rev-parse", "HEAD")


NOTES_010 = ("# Moybyte 0.10\n\ndate: 2026-12-18\nlead: A lead a family reads.\n\n"
             "- **A highlight.** What it means.\n")


@pytest.fixture
def rel(tmp_path, monkeypatch):
    """origin and gitlab hold master at release v0.9 (FIRMWARE_VERSION 6)
    and dev one commit past the merge base; the main checkout has dev
    checked out, the repository's hooks installed, and a worktree `rel` the
    release is cut from. The gate stamps HEAD as preflight would; the
    publish records that it ran."""
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = dev\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv(preflight_stamp.OVERRIDE, raising=False)
    remotes = {}
    for name in ("origin", "gitlab"):
        remotes[name] = tmp_path / (name + ".git")
        git(tmp_path, "init", "-q", "--bare", str(remotes[name]))
    main = tmp_path / "main"
    main.mkdir()
    git(main, "init", "-q")
    git(main, "config", "core.hooksPath", str(ROOT / "tools" / "githooks"))
    for name, url in remotes.items():
        git(main, "remote", "add", name, str(url))
    write(main, "device/moy_ota.py", OTA % (5, 5, "0.8"), "base")
    write(main, "docs/releases/0.10.md", NOTES_010, "the next release's notes")
    write(main, "a.txt", "a\n", "a")
    git(main, "checkout", "-q", "-b", "master")
    write(main, "device/moy_ota.py", OTA % (6, 6, "0.9"), "release: v0.9")
    git(main, "checkout", "-q", "dev")
    write(main, "b.txt", "b\n", "work on dev")
    env = dict(os.environ, **{preflight_stamp.OVERRIDE: "fixture"})
    for name in remotes:
        subprocess.run(["git", "push", "-q", name, "dev", "master"], cwd=main,
                       env=env, check=True, capture_output=True)
    wt = tmp_path / "rel"
    git(main, "worktree", "add", "-q", "-b", "rel", str(wt), "dev")
    monkeypatch.setattr(release, "ROOT", str(wt))
    monkeypatch.setattr(release, "MOY_OTA", str(wt / "device" / "moy_ota.py"))
    published = []
    monkeypatch.setattr(release, "gate", lambda skip: skip or preflight_stamp.write(
        git(wt, "rev-parse", "HEAD"), {"lane": "full", "firmware": "0"}, cwd=str(wt)))
    monkeypatch.setattr(release, "publish", lambda: published.append(True))
    return {"main": main, "wt": wt, "published": published, **remotes}


def _on(tree, path):
    return open(os.path.join(str(tree), path)).read()


def test_a_release_merges_origins_dev_into_its_master_and_pushes_both(rel, capsys):
    dev = git(rel["main"], "rev-parse", "dev")
    master = git(rel["origin"], "rev-parse", "master")
    assert release.cut("0.10", "the notes", push=True, skip_tests=False) == 0
    head = git(rel["wt"], "rev-parse", "HEAD")
    assert git(rel["wt"], "rev-parse", "HEAD^^1", "HEAD^^2").split() == [master, dev]
    assert "FIRMWARE_VERSION = 7            # v7: the notes" in _on(rel["wt"], "device/moy_ota.py")
    assert 'FIRMWARE_NAME = "0.10"' in _on(rel["wt"], "device/moy_ota.py")
    for remote in ("origin", "gitlab"):
        assert git(rel[remote], "rev-parse", "master") == head
        assert git(rel[remote], "rev-parse", "v0.10^{commit}") == head
    assert rel["published"] == [True]
    # the release commit carries its merge's stamp, and nothing local moved
    assert preflight_stamp.read(head, cwd=str(rel["wt"]))["flags"]["merge"] == \
        git(rel["wt"], "rev-parse", "HEAD^")
    assert git(rel["main"], "rev-parse", "dev") == dev
    assert git(rel["main"], "rev-parse", "master") == master
    assert git(rel["main"], "status", "--porcelain") == ""


def test_without_notes_the_constant_says_the_lead_of_the_releases_notes(rel):
    assert release.cut("0.10", None, push=False, skip_tests=False) == 0
    assert "# v7: A lead a family reads." in _on(rel["wt"], "device/moy_ota.py")


def test_a_release_whose_notes_dev_lacks_is_refused_before_the_merge(rel):
    head = git(rel["wt"], "rev-parse", "HEAD")
    with pytest.raises(release.Stop, match="no docs/releases/0.11.md"):
        release.cut("0.11", "why", push=True, skip_tests=False)
    assert git(rel["wt"], "rev-parse", "HEAD") == head
    assert rel["published"] == []


def test_the_draft_becomes_the_releases_notes_and_starts_again(tmp_path):
    draft = tmp_path / "next.md"
    (tmp_path / "media" / "next").mkdir(parents=True)
    (tmp_path / "media" / "next" / "a.png").write_bytes(b"")
    draft.write_text("# Moybyte next\n\nlead: In brief.\n\n- **One.** What it means,\n"
                     "  on two lines.\n  ![A picture](media/next/a.png)\n  try on: T-Deck\n- **Two.** More.\n\n"
                     "## Known limits\n\n- This is slow.\n- That is\n  missing.\n")
    assert release.take_draft("0.11", str(tmp_path)) == 0
    notes = release_notes.read("0.11", str(tmp_path))
    assert notes["lead"] == "In brief." and [i["text"] for i in notes["items"]] == [
        "**One.** What it means, on two lines.", "**Two.** More.",
        "**Known limits.** This is slow. That is missing."]
    assert draft.read_text() == release_notes.EMPTY_DRAFT
    assert "](media/0.11/a.png)" in (tmp_path / "0.11.md").read_text()
    assert [str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*.png")] == ["media/0.11/a.png"]
    with pytest.raises(release.Stop, match="there already"):
        release.take_draft("0.11", str(tmp_path))
    with pytest.raises(release.Stop, match="makes no notes"):       # an empty draft
        release.take_draft("0.12", str(tmp_path))


def test_the_draft_in_this_tree_can_become_notes():
    text = open(release_notes.path_of(release_notes.DRAFT)).read()
    if text != release_notes.EMPTY_DRAFT:
        release_notes.from_draft(text, "9.9", "2026-01-01", draft=True)


def test_an_unreachable_gitlab_warns_and_the_release_stands(rel, capsys):
    git(rel["main"], "remote", "set-url", "gitlab", str(rel["wt"].parent / "gone.git"))
    assert release.cut("0.10", None, push=True, skip_tests=False) == 0
    out = capsys.readouterr().out
    assert "gitlab is unreachable" in out and "WARNING: gitlab did not take the push" in out
    assert git(rel["origin"], "rev-parse", "master") == git(rel["wt"], "rev-parse", "HEAD")


def test_without_push_nothing_leaves_and_the_commands_are_named(rel, capsys):
    before = git(rel["origin"], "rev-parse", "master")
    assert release.cut("0.10", None, push=False, skip_tests=False) == 0
    assert git(rel["origin"], "rev-parse", "master") == before
    assert "git push origin HEAD:refs/heads/master refs/tags/v0.10" in capsys.readouterr().out


def _on_master(rel, path, text, msg):
    """A commit on origin's master that dev does not have."""
    tmp = rel["wt"].parent / "m"
    git(rel["main"], "worktree", "add", "-q", "--detach", str(tmp), "origin/master")
    write(tmp, path, text, msg)
    env = dict(os.environ, **{preflight_stamp.OVERRIDE: "fixture"})
    subprocess.run(["git", "push", "-q", "origin", "HEAD:master"], cwd=tmp, env=env,
                   check=True, capture_output=True)
    subprocess.run(["git", "push", "-q", "gitlab", "HEAD:master"], cwd=tmp, env=env,
                   check=True, capture_output=True)


def _on_dev(rel, path, text, msg):
    write(rel["main"], path, text, msg)
    env = dict(os.environ, **{preflight_stamp.OVERRIDE: "fixture"})
    subprocess.run(["git", "push", "-q", "origin", "dev"], cwd=rel["main"], env=env,
                   check=True, capture_output=True)
    git(rel["wt"], "checkout", "-q", "--detach", "dev")


def test_a_master_commit_dev_has_in_a_newer_form_takes_devs_side(rel):
    _on_master(rel, "a.txt", "a fixed on master\n", "fix on master")
    _on_dev(rel, "a.txt", "a fixed better on dev\n", "the same fix, newer, on dev")
    assert release.cut("0.10", None, push=False, skip_tests=False) == 0
    assert _on(rel["wt"], "a.txt") == "a fixed better on dev\n"
    assert git(rel["wt"], "diff", "--name-only", "dev", "HEAD") == "device/moy_ota.py"


def test_a_master_commit_dev_lacks_stops_the_release_named(rel):
    _on_master(rel, "pages.txt", "only on master\n", "a Pages change on master")
    with pytest.raises(release.Stop, match=r"(?s)master carries work.*pages\.txt"):
        release.cut("0.10", None, push=False, skip_tests=False)
    assert git(rel["origin"], "tag", "--list") == ""


def test_devs_side_of_the_version_line_never_lowers_the_version(rel):
    _on_dev(rel, "device/moy_ota.py", OTA % (5, 5, "0.8") + "# dev's note\n",
            "dev touches the module")
    _on_master(rel, "device/moy_ota.py", OTA % (6, 6, "0.9") + "# master's note\n",
               "master touches it too")
    assert release.cut("0.10", None, push=False, skip_tests=False) == 0
    assert "FIRMWARE_VERSION = 7 " in _on(rel["wt"], "device/moy_ota.py")


@pytest.mark.parametrize("spoil, why", [
    ("main", "main checkout"),
    ("dirty", "working tree has changes"),
    ("local master ahead", "master has 1 commit"),
    ("gitlab ahead", "gitlab/master has 1 commit"),
    ("nothing", "nothing to release"),
    ("tagged", "tag v0.10 already exists"),
])
def test_a_refused_release_moves_nothing(rel, monkeypatch, spoil, why):
    env = dict(os.environ, **{preflight_stamp.OVERRIDE: "fixture"})
    if spoil == "main":
        monkeypatch.setattr(release, "ROOT", str(rel["main"]))
    elif spoil == "dirty":
        (rel["wt"] / "a.txt").write_text("changed\n")
    elif spoil == "local master ahead":
        git(rel["main"], "branch", "-f", "master", "dev")
    elif spoil == "gitlab ahead":
        subprocess.run(["git", "push", "-q", "-f", "gitlab", "dev:master"],
                       cwd=rel["main"], env=env, check=True, capture_output=True)
    elif spoil == "nothing":
        for remote in ("origin", "gitlab"):
            subprocess.run(["git", "push", "-q", "-f", remote, "dev:master"],
                           cwd=rel["main"], env=env, check=True, capture_output=True)
        git(rel["main"], "branch", "-f", "master", "dev")
    else:
        git(rel["main"], "tag", "v0.10", "dev")
        subprocess.run(["git", "push", "-q", "origin", "v0.10"], cwd=rel["main"],
                       check=True, capture_output=True)
        git(rel["main"], "tag", "-d", "v0.10")
    head = git(rel["wt"], "rev-parse", "HEAD")
    with pytest.raises(release.Stop, match=why):
        release.cut("0.10", None, push=True, skip_tests=False)
    assert git(rel["wt"], "rev-parse", "HEAD") == head
    assert rel["published"] == []


def test_an_ungated_release_is_cut_but_the_push_guard_refuses_it(rel, capfd):
    with pytest.raises(release.Stop, match="origin refused the push"):
        release.cut("0.10", None, push=True, skip_tests=True)
    assert "no green preflight stamp" in capfd.readouterr().err
    assert git(rel["origin"], "tag", "--list") == ""


# -- the venv -----------------------------------------------------------------

def test_a_tree_without_a_venv_is_refused_up_front(tmp_path):
    with pytest.raises(venv_guard.NoVenv, match="has no .venv"):
        venv_guard.ensure(str(tmp_path), "x.py", [], environ={})


def test_another_python_runs_the_tool_again_under_the_venv(tmp_path, monkeypatch):
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")
    ran = []
    venv_guard.ensure(str(tmp_path), "/t/release.py", ["--name", "1.0"], environ={},
                      execv=lambda py, argv, env: ran.append((py, argv, env)))
    py = str(tmp_path / ".venv" / "bin" / "python")
    assert ran == [(py, [py, "/t/release.py", "--name", "1.0"], {venv_guard.REEXEC: "1"})]
    with pytest.raises(venv_guard.NoVenv, match="did not take"):
        venv_guard.ensure(str(tmp_path), "x.py", [], environ={venv_guard.REEXEC: "1"})


def test_the_venv_this_suite_runs_under_passes_and_names_a_missing_module(monkeypatch):
    venv_guard.ensure(str(ROOT), "x.py", [], environ={},
                      execv=lambda *a: pytest.fail("re-exec under its own venv"))
    monkeypatch.setattr(venv_guard, "MODULES", ("littlefs", "no_such_module_here"))
    with pytest.raises(venv_guard.NoVenv, match="cannot import no_such_module_here"):
        venv_guard.ensure(str(ROOT), "x.py", [], environ={}, execv=lambda *a: None)


def test_the_publish_runs_under_the_venv_not_this_python():
    src = open(release.__file__, encoding="utf-8").read()
    body = src.split("def publish(")[1].split("\ndef ")[0]
    assert "venv_guard.python(ROOT)" in body and "sys.executable" not in body
