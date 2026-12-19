---
name: issues
description: Read, open, close, comment on or edit Moybyte's GitHub issues, keep the local issue mirror (docs/issues/) true, and resolve an issue number cited from the GitLab interval (2026-11-29 to 2026-12-15). Use at the start of work that reasons about issue numbers, and around every gh issue command.
---

# Issues

GitHub (`moybyte-org/moybyte`) is the source of truth (owner, 2026-12-15;
GitLab, `moybyte-group`, is a private backup of the code and holds no
issues anyone works). `docs/issues/` (gitignored) is a local snapshot of
every issue — `open/`, `closed/`, `INDEX.md`, and the `STATUS.md` dashboard —
so an issue number in a commit or a chat resolves with no network.
`make sync-issues` (`gh`, signed in) wipes and rewrites it, so a stale copy
cannot survive; never hand-edit it.

- **Which issue a number means.** A `#N` in the tree is GitHub's. From
  2026-11-29 to 2026-12-15 the issues lived on GitLab, which numbered from
  #1 again; on 2026-12-15 they came back, and
  `docs/history/gitlab_issues_2026-12.md` maps each GitLab number to its
  GitHub one (an issue that had come from GitHub continues on its old
  number; one born on GitLab got a new one) and keeps the frozen GitLab
  dump. The tree's citations were rewritten through that map, so only text
  outside it — a commit message or a merge request of that interval, a
  `GitLab #N` in a chat — still means GitLab's: resolve it through the map.
  "GitHub issue N" (that interval's spelling) is `#N`.
  `docs/history/github_issues_2026-11-28.md` is the frozen GitHub snapshot of
  2026-11-28; the live issue is the truth.
- **Sync at the start of any session that reasons about issues, and after EVERY
  issue you open, close, comment on or edit.** An issue goes stale locally the
  moment it is edited on GitHub.
- **#66 keeps no current state in its body (2026-11-15).** The
  per-cart numbers are `docs/perf/ledger.md`, generated from the board pass's
  records, and the levers are `docs/perf/levers.md`; the body is pointers and
  an index of the sections moved out of it. A measurement's story (a bisect,
  an A/B, a deep dive) is a comment on the perf tracker, never a body edit.
- **An open issue is not evidence the problem still exists.** Grep the code
  before planning or reporting work on one.
- Labels: one or more `area:*`, exactly one maturity rung, bumped as the
  issue moves, and `priority:must` on what the trial or a release waits on
  (no label is nice to have; never on a `deferred` one) — `docs/issue_taxonomy.md`. Work items are linked under their
  umbrella tracker.
- `Closes #N` in a commit message closes the issue once the commit is pushed
  to the default branch;
  a summary of what landed goes in `gh issue comment N`, not in the close.
- **A large issue carries a progress checklist** (owner, 2026-11-26): a
  tracker or a multi-part feature (#256) keeps a task list
  (`- [x]` / `- [ ]`) of its parts near the top of its body, ticked as each
  part lands, with the pull request that carries it.
- **Work in flight is said on its issue.** When a pull request or a worker
  takes on an issue's item, comment which one, so a contributor does not pick
  it up twice; when it lands, say so there and tick it. An item that cannot be
  reproduced asks its reporter for a screenshot rather than being closed.
- **A contributor's pull request** is reviewed before it lands. A fix found in
  review goes on top as its own commit rather than back to the author, and the
  pull request gets a comment saying where it landed and what changed in it,
  and why.
- `gh` takes the repository as `-R moybyte-org/moybyte`.
- **A user's report follows `.github/ISSUE_TEMPLATE/`** (`bug_report.yml`,
  `feedback.yml`), the forms GitHub offers; a blank issue stays open for
  planned work. An issue opened from here (`gh issue create -R … -t … -l …
  --body-file body.md`) writes a form's questions as the body's `###`
  headings and takes the form's label beside the taxonomy's.
- `make sync-issues` needs the main checkout's venv (`make setup` there; a
  `tools/worktree.py` worktree links that one): `make` refuses without it.
