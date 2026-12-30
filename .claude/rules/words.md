---
paths:
  - "docs/releases/**"
  - "site/**"
  - "README.md"
  - "system_carts/**"
  - "runtime/**"
  - "firmware/web_runner/**"
---

<!-- Every text a user reads: how it sounds, and who reads it before them. -->

**Owner, 2026-12-30: every user-facing text gets an anti-AI review.** That is
release notes, the site, store descriptions, video titles, the Handbook,
labels, questions and errors on a console. It should sound like one person
telling a friend what they made.

- **Somebody else reviews it.** An agent that didn't write the text gets only
  the text and this file, marks what sounds like AI or could go, and the
  writer fixes it before it lands. The commit message says it was done.
- **Shorter first.** Say what you can do now and stop. How it works, edge
  cases, what it used to do wrong and why it was hard go in the commit or the
  issue. If nobody would miss a sentence, it goes. Release notes have a limit,
  `tools/release_notes.py`'s.
- **What gives it away:** a neat closing line; three things in a row every
  time; "not X, but Y"; every bullet built the same way; "whether you... or";
  seamless, effortless, powerful, enjoy, "comes to life"; a sentence that
  explains the one before it; a list of every board and every exception.
- **Plain is fine.** Normal words, contractions, a short sentence that just
  ends. No hype and no jokes written to be jokes.
- **No jargon.** A parent has to understand it. Name a board only where the
  answer differs between boards, and keep maker talk to its own line.
- **It must still be true**, which the writer checks after the review, and a
  warning a user needs (safety, lost work, something they have to do) stays, in
  one sentence.
