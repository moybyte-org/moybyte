"""The documents still describe this tree.

`tools/check_docs.py` is the whole check; this is the wrapper that puts it in
`make test`, so a rename that strands a path in CLAUDE.md fails on the same push
as the rename rather than at the next session that trusts it.

Why it exists: on 2026-08-08 a review found CLAUDE.md claiming six `moy_gfx`
verbs were libmoy's when nine were -- the reversal had been recorded in
`native/moy_gfx/libmoy/UPSTREAM.md` the same day -- and pointing at
`tools/command_canvas.py` four commits after that file was deleted. CLAUDE.md is
the first thing every session reads, so a stale sentence in it does not mislead
one reader; it misleads every future session until somebody happens to notice.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_docs_match_the_tree():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_docs.py")],
                       cwd=str(ROOT), capture_output=True, text=True)
    assert r.returncode == 0, "\n" + r.stdout + r.stderr


def test_archived_firmware_runtime_contract_names_the_lilygo_target():
    # (Merged from the one-test test_docs.py, 2026-08-18.)
    text = (ROOT / "docs" / "history" / "firmware_runtime_contract.md").read_text(
        encoding="utf-8")
    assert "LilyGO T-Deck Plus" in text
    assert "moybyte check-portable" in text
    assert "lilygo_t_deck_plus" in text


# The live documents under docs/ (not docs/history/, which is the archive,
# docs/future/, the designs meant for later (owner, 2026-12-05),
# docs/media/, which is pictures and the notes beside them, nor
# docs/handbook/, the Handbook app's own pages, which tools/handbook_build.py
# compiles into every image: what the console shows, not a doc of it) can only shrink
# (owner, 2026-12-05: "there is probably too many of them"). Lower the number
# when a file is archived or merged; a new document is a reason to fold or
# archive another, not to raise it.
LIVE_DOCS_CEILING = 45


def test_the_live_docs_only_shrink():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "docs"],
                         capture_output=True, text=True).stdout.split("\n")
    live = sorted(f for f in out
                  if f.endswith(".md") and not f.startswith(("docs/history/",
                                                             "docs/future/",
                                                             "docs/media/",
                                                             "docs/handbook/",
                                                             "docs/releases/"))
                  and (ROOT / f).is_file())
    assert len(live) <= LIVE_DOCS_CEILING, (
        "%d live docs under docs/, the ceiling is %d: archive or merge one "
        "(git mv to docs/history/) before adding another" % (len(live),
                                                         LIVE_DOCS_CEILING))
    assert len(live) >= LIVE_DOCS_CEILING, (
        "%d live docs under docs/ and the ceiling is %d: lower "
        "LIVE_DOCS_CEILING to %d" % (len(live), LIVE_DOCS_CEILING, len(live)))


def test_the_github_issue_archive_is_one_file():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "docs/history"],
                         capture_output=True, text=True).stdout.split("\n")
    assert not [f for f in out if "github_issues_2026-11-28/" in f]
    text = (ROOT / "docs/history/github_issues_2026-11-28.md").read_text(
        encoding="utf-8")
    assert text.count("\n## GitHub issue ") == 273


def test_the_gitlab_issue_archive_maps_every_issue_it_holds():
    """docs/history/gitlab_issues_2026-12.md: each GitLab issue once as a
    section and once as a row of the map to its GitHub number."""
    text = (ROOT / "docs/history/gitlab_issues_2026-12.md").read_text(encoding="utf-8")
    sections = re.findall(r"^## GitLab issue (\d+) — ", text, re.M)
    rows = re.findall(r"^\| (\d+) \| #(\d+) \| (?:new|continued) \|", text, re.M)
    assert sections == [r[0] for r in rows] == [str(n) for n in range(1, 115)]
    assert len({r[1] for r in rows}) == len(rows)


def _problems_for(monkeypatch, text, doc="docs/fixture.md"):
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import check_docs
    finally:
        sys.path.remove(str(ROOT / "tools"))
    monkeypatch.setattr(check_docs, "docs", lambda: [doc])
    monkeypatch.setattr(check_docs, "read", lambda rel: text)
    monkeypatch.setattr(check_docs, "PROBLEMS", [])
    check_docs.check_paths()
    return check_docs.PROBLEMS


def test_a_path_with_a_directory_must_exist_there(monkeypatch):
    # runtime/run/player.py is real; runtime/player.py is where it used to be,
    # and a file of that BASENAME exists elsewhere, which must not rescue it.
    assert _problems_for(monkeypatch, "see `runtime/run/player.py`.") == []
    stale = _problems_for(monkeypatch, "see `runtime/player.py`.")
    assert len(stale) == 1 and "runtime/player.py" in stale[0]


def test_a_doc_path_moved_to_history_must_say_so(monkeypatch):
    stale = _problems_for(monkeypatch, "see `docs/kernel_toolkit_2026-10.md`.")
    assert len(stale) == 1
    assert _problems_for(
        monkeypatch, "see `docs/history/kernel_toolkit_2026-10.md`.") == []


def test_a_vendored_doc_may_name_its_upstream_paths(monkeypatch):
    text = "compiled by `runtime/audio_binding.py`."
    assert _problems_for(monkeypatch, text) != []
    assert _problems_for(
        monkeypatch, text, "native/moy_audio/libmoy/UPSTREAM.md") == []
