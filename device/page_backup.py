# Map (grep -n a name to jump there):
#   PageBackup          a backup of this board that its browser page keeps
#   PageBackup.answer   where it stands, as the page reads it
#   PageBackup.request  what the page asks for
#   PageBackup.piece    the archive's bytes, a piece a request
#   PageBackup.reply    one request's answer, for the webhost
"""A backup that goes to a browser: the webhost's sealed `/backup`
(`moy_webhost.WebHost.backup`) over runtime/carts/backup_out.py, whose archive
is the one a console writes to its card, made here a piece at a time as the
page takes it, so the board needs no room for it.

    GET  /backup            the document (`answer`): where it stands
    GET  /backup?job=N&at=B the archive's bytes from B, `piece` of them at most
                            and fewer at its end; none while the next piece is
                            being made, and at the end
    POST /backup            `{"action": ...}`, answered with the document:
        look                find what there is to back up
        write   job, files  make it, with the person's own files or without
        stop    job         end it

The document's `state` is idle, looking, ready (its sizes are known), copying,
done (its last piece is made) or error (`error`, a word the page has a
sentence for: firmware/web_runner/backup_link.py). A console with a screen
also takes an archive back (console_webhost.ConsoleBackup): `restore` says
whether this board does. A Zero does not: a restore is confirmed by a person
at the board's own screen, which it has none of.

One job at a time. Its page asks something every few seconds; QUIET_MS without
a word and another page may take over, GONE_MS and it ends by itself, as when
the board stops serving (`drop`).
"""

import json

import backup_out
from ticks import _ticks_diff, _ticks_ms

SLICE_MS = 20                   # the job's share of a poll
QUIET_MS = 15000
GONE_MS = 90000
NAMES = 12                      # what a backup lacks, by name, this many


class PageBackup:
    """The `/backup` backend: `answer()`, `request(doc)`, `piece(job, at)`, and
    `step()` the poll's slice while `busy()`. `op(fn)` runs `fn` as one store
    op."""

    def __init__(self, root, op=None, piece=4096, noted=False):
        self.root = root
        self.op = op or (lambda fn: fn())
        self.size = piece
        self.noted = noted      # an archive made here counts as this console's own
        self.id = 0
        self.state = "idle"
        self.error = None
        self.job = self._steps = self._out = None
        self._found = None      # what the look found, for the page's question
        self._heard = 0

    def start(self):
        """The board begins to serve."""

    # -- the document -------------------------------------------------------

    def restores(self):
        return False

    def doc(self):
        d = {"state": self.state, "job": self.id, "piece": self.size, "restore": self.restores()}
        if self.error is not None:
            d["error"] = self.error
        b = self.job
        if b is not None and self.state in ("ready", "copying", "done"):
            d.update(self._found)
        if self.state == "done":
            d.update(size=self._out.at + self._out.n, short=len(b.unread),
                     lacks=[n.split("/", 1)[-1] for n in b.unread[:NAMES]])
        return d

    def answer(self, ok=None, why=None, **more):
        d = self.doc()
        if ok is not None:
            d["ok"] = ok
        if why is not None:
            d["why"] = why
        d.update(more)
        return json.dumps(d)

    # -- what the page asks for ---------------------------------------------

    def busy(self):
        return self.state in ("looking", "ready", "copying", "done")

    def request(self, doc):
        """(whether it is done, why not, more for the document)."""
        what = doc.get("action")
        if what == "look":
            why = self._taken()
            if why is not None:
                return False, why, {}
            self._begin()
            try:
                out = backup_out.Stream(self.size)
                self.job = backup_out.Backup(self.root, out=out, piece=self.size)
            except MemoryError:
                self.fail("memory")
                return False, "memory", {}
            self.job.noted = self.noted
            self._out = out
            self._steps = self.job.scan()
            self.state = "looking"
            return True, None, {}
        if doc.get("job") != self.id or not self.busy():
            return False, "gone", {}
        self._heard = _ticks_ms()
        if what == "write" and self.state == "ready":
            if not doc.get("files"):
                self.job.without_files()
            self._steps = self.job.write()
            self.state = "copying"
            return True, None, {}
        if what == "stop":
            self.drop()
            return True, None, {}
        return False, "gone", {}

    def _taken(self):
        """Who else has the one job there is: "console", "page" or None."""
        if backup_out.held() is self:
            return "page" if not self.quiet(QUIET_MS) else None
        return "console" if backup_out.held() is not None else None

    def _begin(self):
        self.drop()
        backup_out.hold(self)
        self.id += 1
        self._heard = _ticks_ms()

    def quiet(self, ms):
        """No word from its page for `ms`."""
        return _ticks_diff(_ticks_ms(), self._heard) > ms

    def heard(self, job):
        if job == self.id:
            self._heard = _ticks_ms()

    def piece(self, job, at):
        """The archive's bytes from `at`: b"" while there is no whole piece
        yet, or no more; None for no such place."""
        if job != self.id or self.state not in ("copying", "done"):
            return None
        self._heard = _ticks_ms()
        out = self._out
        if out.take(at) is not None and not out.full():
            self.step()             # made for this very answer: a round trip a piece, not three
            if self.state not in ("copying", "done"):
                return None
        got = out.take(at)
        return b"" if got and self.state == "copying" and not out.full() else got

    def put(self, job, at, b):
        """A piece of an archive a page sends; whether it was taken."""
        return False

    # -- the poll's slice ---------------------------------------------------

    def step(self):
        """One slice; True where it did any work."""
        if not self.busy():
            return False
        if self.quiet(GONE_MS):
            self.drop()
            return False
        if self._steps is None or self._out.full():
            return False
        t0 = _ticks_ms()
        try:
            while not self._out.full():
                if self.op(lambda: next(self._steps, self)) is self:
                    self._steps = None
                    if self.state == "looking":
                        b = self.job
                        self._found = {"games": b.games(), "all": b.size(), "few": b.size(False), "own": b.own,
                                       "many": [b.too_many(), b.too_many(False)]}
                    self.state = "ready" if self.state == "looking" else "done"
                    break
                if _ticks_diff(_ticks_ms(), t0) >= SLICE_MS:
                    break
        except Exception as exc:  # noqa: BLE001 -- said to the page, never the poll's end
            print("BACKUP ended:", type(exc).__name__, exc)
            self.fail("changed" if isinstance(exc, backup_out.Changed)
                      else "memory" if isinstance(exc, MemoryError) else "read")
        return True

    def fail(self, why):
        self.drop()
        self.state, self.error = "error", why
        self._heard = _ticks_ms()       # its page reads it from here on

    def gave_way(self):
        """A person at the console wants the one job there is."""
        self.fail("console")

    def drop(self):
        """The job ends, whatever stood: nothing of it stays."""
        steps, self._steps = self._steps, None
        job, self.job = self.job, None
        self._out = None
        self.state, self.error = "idle", None
        backup_out.let_go(self)
        if steps is not None:
            steps.close()
        if job is not None:
            self.op(job.drop)

    def reply(self, method, target, body, query):
        """(status, body, content type) of one request to `/backup`;
        `query(target, key)` reads the target's query."""
        job, at = query(target, "job"), query(target, "at")
        if method != "POST":
            if job and job.isdigit():
                self.heard(int(job))
            if not at:
                return 200, self.answer(), "application/json"
            got = self.piece(int(job), int(at)) if job and job.isdigit() and at.isdigit() else None
            if got is None:
                return 409, self.answer(False, "gone"), "application/json"
            return 200, got, "application/octet-stream"
        if at:
            ok = job and job.isdigit() and at.isdigit() and self.put(int(job), int(at), body or b"")
            return (200 if ok else 409), self.answer(bool(ok), None if ok else "gone"), "application/json"
        try:
            doc = json.loads(str(body, "utf-8") if isinstance(body, bytes) else body or "{}")
            doc.get("action")
        except (ValueError, AttributeError):
            return 400, '{"error":"bad json"}', "application/json"
        ok, why, more = self.request(doc)
        return (200 if ok else 409), self.answer(ok, why, **more), "application/json"
