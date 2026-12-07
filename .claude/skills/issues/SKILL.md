---
name: issues
description: Read, open, close, comment on or edit Moybyte's GitLab issues, keep the local issue mirror (docs/issues/) true, and resolve an issue number to GitLab's or to the frozen GitHub archive. Use at the start of work that reasons about issue numbers, and around every glab issue command.
---

# Issues

GitLab (`moybyte-group/moybyte`) is the source of truth since 2026-11-29.
`docs/issues/` (gitignored) is a local snapshot of every issue — `open/`,
`closed/`, `INDEX.md`, and the `STATUS.md` dashboard — so an issue number in a
commit or a chat resolves with no network. `make sync-issues` (`glab`, signed
in) wipes and rewrites it, so a stale copy cannot survive; never hand-edit it.

- **Which issue a number means.** GitHub flagged moybyte-org on 2026-11-28,
  and its issues are frozen in the one file
  `docs/history/github_issues_2026-11-28.md` (its top says how it is laid
  out); GitLab numbers from #1 again. A bare `#N` written before
  2026-11-29 — most of the tree, CLAUDE.md's `#66`, `#77` and `#158`
  included — is GitHub's and resolves there: `grep -n "^## GitHub issue 77 "` finds its
  section. Text written since
  cites one as "GitHub issue N" and keeps `#N` for GitLab's. Work still
  open on a GitHub issue goes on as a new GitLab issue that names it; the
  archive is never edited.
- **Sync at the start of any session that reasons about issues, and after EVERY
  issue you open, close, comment on or edit.** An issue goes stale locally the
  moment it is edited on GitLab.
- **GitHub issue 66 keeps no current state in its body (2026-11-15).** The
  per-cart numbers are `docs/perf/ledger.md`, generated from the board pass's
  records, and the levers are `docs/perf/levers.md`; the body is pointers and
  an index of the sections moved out of it. A measurement's story (a bisect,
  an A/B, a deep dive) is a comment on the perf tracker, never a body edit.
- **An open issue is not evidence the problem still exists.** Grep the code
  before planning or reporting work on one.
- Labels: one or more `area:*` and exactly one maturity rung, bumped as the
  issue moves — `docs/issue_taxonomy.md`. Work items are linked under their
  umbrella tracker.
- `Closes #N` in a commit message closes the issue once the commit is pushed
  to the default branch;
  a summary of what landed goes in `glab issue note N -m`, not in the close.
- **A large issue carries a progress checklist** (owner, 2026-11-26): a
  tracker or a multi-part feature (GitHub issue 256) keeps a task list
  (`- [x]` / `- [ ]`) of its parts near the top of its body, ticked as each
  part lands, with the merge request that carries it.
- **Work in flight is said on its issue.** When a merge request or a worker
  takes on an issue's item, comment which one, so a contributor does not pick
  it up twice; when it lands, say so there and tick it. An item that cannot be
  reproduced asks its reporter for a screenshot rather than being closed.
- **A contributor's merge request** is reviewed before it lands. A fix found in
  review goes on top as its own commit rather than back to the author, and the
  merge request gets a comment saying where it landed and what changed in it,
  and why.
- `glab` takes the project as `-R moybyte-group/moybyte`; GitLab answers an
  issue's address as `/-/work_items/N`.
- **A new issue follows `.gitlab/issue_templates/`** (`Bug.md`, `Feedback.md`):
  its `###` questions are the description's headings, its title is prefixed
  `[Bug]` or `[Feedback]`, and its `/label` becomes `-l`, beside the
  taxonomy's labels (`glab issue create -R … -t … -l … -d "$(cat body.md)"`).
  GitLab offers a template, in the web form and to `--template`, only from the
  default branch, `master`, so one that is only on `dev` is offered by neither;
  write its headings by hand from `dev`'s file.
- `make sync-issues` needs the main checkout's venv (`make setup` there; a
  `tools/worktree.py` worktree links that one): `make` refuses without it.
