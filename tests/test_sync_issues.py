"""`make sync-issues` mirrors GitLab's issues (2026-11-29; the GitHub ones are
frozen in docs/history/github_issues_2026-11-28.md). GitLab's shapes differ
from GitHub's where a mirror goes quietly wrong: the number is `iid`, an open
issue is "opened", the labels are names, and the notes carry GitLab's own
system notes beside the comments."""

import importlib.util
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "_moy_sync_issues", os.path.join(ROOT, "tools", "sync_issues.py"))
sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync)


def _issue(iid, state="opened", notes=0, labels=()):
    return {"id": 900000 + iid, "iid": iid, "title": "Issue %d" % iid, "state": state,
            "web_url": "https://gitlab.com/g/p/-/work_items/%d" % iid,
            "description": "body %d" % iid, "created_at": "2026-11-29T02:13:38.709Z",
            "updated_at": "2026-11-29T02:13:38.709Z",
            "closed_at": None if state == "opened" else "2026-11-30T01:00:00.000Z",
            "author": {"username": "someone"}, "labels": list(labels),
            "user_notes_count": notes}


def _note(body, system=False):
    return {"author": {"username": "someone"}, "created_at": "2026-11-29T03:00:00.000Z",
            "body": body, "system": system}


def test_paginated_pages_decode_as_one_list(monkeypatch):
    """`glab api --paginate` prints each page's array after the last."""
    pages = json.dumps([_issue(2)]) + json.dumps([_issue(1)]) + "\n"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, pages, ""))
    assert [i["iid"] for i in sync.glab_pages("projects/x/issues")] == [2, 1]


def test_an_issue_is_mirrored_under_its_project_number(monkeypatch):
    calls = []

    def run(cmd, **_k):
        calls.append(cmd[-1])
        if "/notes" in cmd[-1]:
            out = [_note("mentioned in commit abc", system=True), _note("a real comment")]
        else:
            out = [_issue(1, notes=1, labels=["area:editor", "maturity:host"]),
                   _issue(2, state="closed")]
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    monkeypatch.setattr(subprocess, "run", run)
    one, two = sync.fetch("group/name", want_comments=True)
    assert calls[0].startswith("projects/group%2Fname/issues?state=all")
    # Only the issue with comments costs a notes request.
    assert [c for c in calls if "/notes" in c] == ["projects/group%2Fname/issues/1/notes?sort=asc&order_by=created_at&per_page=100"]
    assert (one["number"], one["state"], two["state"]) == (1, "OPEN", "CLOSED")
    assert [c["body"] for c in one["_comments"]] == ["a real comment"]
    assert sync._split_labels(one)[:2] == (["editor"], "host")
    md = sync.issue_markdown(one, one["_comments"])
    assert md.startswith("# #1 — Issue 1\n") and "- **Author:** someone" in md
