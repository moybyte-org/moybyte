"""`make sync-issues` mirrors GitHub's issues over GraphQL, 50 a page with
their comments; an issue with more comments than a page holds is topped up
on its own, and every page past the first asks from the last one's cursor."""

import importlib.util
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "_moy_sync_issues", os.path.join(ROOT, "tools", "sync_issues.py"))
sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync)


def _node(number, state="OPEN", comments=(), total=None, labels=()):
    return {"number": number, "title": "Issue %d" % number, "state": state,
            "url": "https://github.com/o/r/issues/%d" % number,
            "body": "body %d" % number, "createdAt": "2026-12-15T02:13:38Z",
            "updatedAt": "2026-12-15T02:13:38Z",
            "closedAt": None if state == "OPEN" else "2026-12-15T03:00:00Z",
            "author": {"login": "someone"},
            "labels": {"nodes": [{"name": n} for n in labels]},
            "comments": {"totalCount": len(comments) if total is None else total,
                         "nodes": [{"author": {"login": "someone"}, "body": c,
                                    "createdAt": "2026-12-15T04:00:00Z"} for c in comments]}}


def _page(nodes, cursor=None):
    return {"data": {"repository": {"issues": {
        "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor},
        "nodes": nodes}}}}


def test_every_page_is_fetched_and_a_long_thread_topped_up(monkeypatch):
    calls = []

    def run(cmd, **_k):
        calls.append(cmd)
        if cmd[1:3] == ["issue", "view"]:
            out = {"comments": [{"author": {"login": "x"}, "body": "c%d" % i,
                                 "createdAt": "2026-12-15T04:00:00Z"} for i in range(101)]}
        elif not any(a.startswith("cursor=") for a in cmd):
            out = _page([_node(1, comments=["a real comment"],
                               labels=["area:editor", "maturity:host"])], cursor="C1")
        else:
            out = _page([_node(2, state="CLOSED", comments=["c"] * 100, total=101)])
        return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")

    monkeypatch.setattr(subprocess, "run", run)
    one, two = sync.fetch("owner/name", want_comments=True)
    assert "owner=owner" in calls[0] and "name=name" in calls[0]
    assert "cursor=C1" in calls[1]
    assert calls[2][1:4] == ["issue", "view", "2"]
    assert (one["number"], one["state"], two["state"]) == (1, "OPEN", "CLOSED")
    assert [c["body"] for c in one["_comments"]] == ["a real comment"]
    assert len(two["_comments"]) == 101
    assert sync._split_labels(one)[:2] == (["editor"], "host")
    md = sync.issue_markdown(one, one["_comments"])
    assert md.startswith("# #1 — Issue 1\n") and "- **Author:** someone" in md


def test_no_comments_asks_for_none(monkeypatch):
    calls = []

    def run(cmd, **_k):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(_page([_node(1)])), "")

    monkeypatch.setattr(subprocess, "run", run)
    (one,) = sync.fetch("owner/name", want_comments=False)
    assert "ncom=0" in calls[0] and len(calls) == 1 and one["_comments"] == []


def _open(number, *labels, state="OPEN"):
    return {"number": number, "title": "Issue %d" % number, "state": state,
            "url": "", "labels": [{"name": n} for n in labels]}


def test_the_priority_rule_names_each_issue_that_breaks_it():
    issues = [_open(1, "priority:must"), _open(2), _open(3, "priority:must", "priority:nice"),
              _open(4, "deferred", "priority:nice", state="CLOSED"),
              _open(5, state="CLOSED"), _open(6, "deferred", state="CLOSED")]
    assert sync.label_problems(issues) == [
        (2, "no priority label"),
        (3, "priority:must and priority:nice"),
        (4, "deferred, yet labelled priority:nice")]


def test_every_table_lists_the_musts_first(tmp_path):
    issues = [_open(1, "area:editor", "maturity:hardened", "priority:nice", "build:host"),
              _open(2, "area:editor", "maturity:idea", "priority:must", "build:host"),
              _open(3, "area:editor", "maturity:device")]
    sync.write_status(tmp_path, "o/r", issues)
    text = (tmp_path / "STATUS.md").read_text(encoding="utf-8")
    assert "## Label problems (1)" in text and "- #3: no priority label" in text
    must = text.split("## Must have (1)")[1].split("\n---\n")[0]
    assert "#2]" in must and "#1]" not in must
    for section in ("### area:editor", "## Ready to work", "## Buildable on host"):
        rows = text.split(section)[1].split("\n---\n")[0].split("\n### ")[0]
        assert rows.index("#2]") < rows.index("#1]"), section
