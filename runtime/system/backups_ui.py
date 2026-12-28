# Map (grep -n a name to jump there):
#   name_words    how the page names an archive, from its file name
#   build         the page: the list, the question, the copying, what one lacks
#   BackupsPage   the page as Settings hosts it: the job, a slice a frame
"""Backups on the console (#480): Settings' Backups page, a `uitree` build,
loaded when the page is first opened. The archives are runtime/carts/
backup_job.py's, in the user files' Backups folder.

* The list: Back up now, then a row per archive, the newest first, with its
  size, and what a partial one is short of. A row of a partial one opens the
  names of what it lacks.
* Back up now looks first (`Backup.scan`), then says how much there is and
  what is free, and asks: everything, or the games without the person's own
  files, which can be far more than the games. A choice with no room for it is
  not offered.
* The copying (`Backup.write`) runs while its page shows, SLICE_MS of a frame
  at a time; Cancel, Back or leaving the page ends it, and leaves nothing.
"""

import uitree as ui
import uitree_app
import wallclock as _wc
from ticks import _ticks_diff, _ticks_ms

TITLE = "Backups"
SLICE_MS = 30
LONG_S = 300                    # a backup longer than this is not the choice in focus
LEAD = "Your games, their saves and your files. Wi-Fi and passwords are not in a backup."
CHANGED = "Something was saved meanwhile. Try again."
FULL = "There was no room left for the backup."
FAILED = "The backup was not written (%s)."
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")
MOST = 4000 * 1048576           # what the archive's own numbers hold

s = ui.state(kept=ui.model(key="id", id="", name="", size="", short="", bad=False), cur=ui.row_of("kept"),
             lost=ui.model(key="n", n=0, name=""),
             view=ui.enum("list", "ask", "busy", "lost", init="list"),
             said="", title="", l0="", l1="", l2="", all_word="", games_word="", pct=0, copying=False, whole=False)


def size_words(n):
    """A size as the page says it: KB, MB with a decimal, GB with one."""
    for unit, one in (("GB", 1 << 30), ("MB", 1 << 20)):
        if n >= one:
            return "%d.%d %s" % (n // one, n % one * 10 // one, unit)
    return "%d KB" % max(1, (n + 1023) // 1024)


def time_words(secs):
    """About how long `secs` are; "" for none known."""
    if secs <= 0:
        return ""
    if secs < 60:
        return "less than a minute"
    m = (secs + 30) // 60
    if m < 45:
        return "about %d minute%s" % (m, "" if m == 1 else "s")
    h = (m + 30) // 60
    return "about an hour" if h <= 1 else "about %d hours" % h


def _date(text, year):
    """"2026-12-28-1207" as "28 December, 12:07", its year where it is not
    `year`; None for any other text."""
    p = text.split("-")
    if len(p) < 4 or not all(x.isdigit() for x in p[:4]) or len(p[3]) != 4 or not 1 <= int(p[1]) <= 12:
        return None
    return "%d %s%s, %s:%s" % (int(p[2]), _MONTHS[int(p[1]) - 1], "" if int(p[0]) == year else " " + p[0],
                               p[3][:2], p[3][2:])


def _day(at, year):
    """The day of the file time `at` (time.time's), "" where the clock had
    none when it was written."""
    t = _wc.localtime(_wc.of_file(at)) if at and _wc.of_file(at) is not None else None
    return "" if t is None else ", %d %s%s" % (t[2], _MONTHS[t[1] - 1], "" if t[0] == year else " %d" % t[0])


def name_words(name, year=0, at=0):
    """(the order it lists in, its words) of the archive file `name`, written
    at the file time `at`."""
    n = name[:-4]
    if n.endswith("-partial"):
        n = n[:-8]
    if n.startswith("moybyte-backup-"):
        return "0" + n, "Backup " + n[15:]
    if n.startswith("moybyte-format-"):
        return "0", "Before an update" + _day(at, year)
    if n.startswith("before-restore-"):
        d = _date(n[15:], year)
        return ("1" + n[15:], "Before a restore, " + d) if d is not None else ("0" + n, "Before a restore")
    if n.startswith("moybyte-"):
        d = _date(n[8:], year)
        if d is not None:
            return "1" + n[8:], d
    return "", name


def new_name(names):
    """The next archive's name: the date's, or with no clock a number."""
    t = _wc.localtime()
    if t is not None:
        return "moybyte-%04d-%02d-%02d-%02d%02d" % t[:5]
    k = 1
    while any(n.startswith("moybyte-backup-%d" % k) for n in names):
        k += 1
    return "moybyte-backup-%d" % k


def _short(lacks):
    return "Not whole: %s missing" % _some(len(lacks), "thing") if lacks else "Whole"


def fill(said=""):
    """The list, read again."""
    page = uitree_app.env()
    t = _wc.localtime()
    rows = []
    for name, size, lacks, at in page.read():
        order, words = name_words(name, t[0] if t is not None else 0, at)
        rows.append((order, {"id": name, "name": words, "size": size_words(size), "short": _short(lacks),
                             "bad": bool(lacks)}))
    rows.sort(key=lambda r: r[0], reverse=True)
    s.kept = [r for _o, r in rows]
    s.view, s.said = "list", said


def opened():
    fill()


def now():
    uitree_app.env().look()
    s.title, s.view, s.copying = "Looking at what there is", "busy", False


def _some(n, what):
    return "%d %s%s" % (n, what, "" if n == 1 else "s")


def asked(games, everything, own, free, secs=(0, 0), many=(False, False)):
    """What was found, as the question: `everything` and `own` bytes, the
    person's files among them, with `free` in the store (None: not known),
    and `secs`, about how long all of it and the games alone take (0: not
    known) and whether each is more files than a backup holds (`many`). The
    choice in focus is all of it, up to LONG_S."""
    s.title = "Back up %d game%s?" % (games, "" if games == 1 else "s")
    room = lambda n: n < MOST and (free is None or n <= free)
    whole, part = room(everything) and not many[0], room(everything - own) and not many[1]
    few = everything - own
    line = lambda what, n, t, over: "%s %s." % (what, "more files than a backup holds" if over else
                                                size_words(n) + (", " + time_words(t) if t > 0 else ""))
    s.l0 = line("With your files:" if own else "It takes" if not many[0] else "These are", everything,
                secs[0], many[0])
    s.l2 = line("Only the games:", few, secs[1], many[1]) if own else ""
    s.l1 = "" if free is None else "Free: %s." % size_words(max(0, free))
    s.all_word = ("With my files" if own else "Back up") if whole else ""
    s.games_word = "Only the games" if own and part else ""
    if not s.all_word and not s.games_word and not (many[0] and many[1]):
        s.l1 = "Not enough room: %s free." % size_words(max(0, free or 0))
    s.whole = whole = whole and (not own or secs[0] <= LONG_S)
    s.view = "ask"
    ui.focus("everything" if whole else "games" if s.games_word else "back")


def _write(files):
    uitree_app.env().start(files)
    s.title, s.view, s.copying, s.pct = "Backing up", "busy", True, 0


def everything():
    _write(True)


def games():
    _write(False)


def back():
    """The question or the copying left, or what one lacks: the list."""
    uitree_app.env().stop()
    fill()


def show(row):
    """What a partial archive lacks, by name."""
    if not row.bad:
        return
    s.title = row.name
    s.lost = [{"n": i, "name": n} for i, n in enumerate(uitree_app.env().lacks(row.id))]
    s.view = "lost"


def step(pct):
    s.pct = pct


ui.hook("opened", opened)
ui.action("now", "Back up now", now)
ui.action("everything", "Back up", everything)
ui.action("games", "Only the games", games)
ui.action("back", "Cancel", back)
ui.action("show", "Show", show, takes="row")


def _list():
    ui.label(LEAD, tone="dim", wrap="word", lines=3)
    with ui.group(""):
        ui.link("now")
    ui.label("{said}", wrap="word", lines=3, shown="said")
    with ui.group("Backups", shown="kept"):
        with ui.rows("kept", cur="cur"):
            ui.link("show", "{.size}", label="{.name}", sub="{.short}")


def _ask():
    with ui.empty("{title}", icon="download", lines=["{l0}", "{l2}", "{l1}"]):
        with ui.row("verbs"):
            ui.button("back")
            ui.button("games", "{whole?normal:primary}", label="{games_word}", shown="games_word")
            ui.button("everything", "{whole?primary:normal}", label="{all_word}", shown="all_word")


def _busy():
    with ui.empty("{title}", icon="download", lines=["{copying?Stay on this page until it is done.:}"]):
        ui.progress("pct", max=100, label="Copied", shown="copying")
        with ui.row("verbs"):
            ui.button("back")


def _lost():
    ui.label("{title}", face="title")
    ui.label("The card would not read these, so the backup does not have them.", tone="dim", wrap="word", lines=3)
    with ui.group("Missing"):
        with ui.rows("lost"):
            ui.info("{.name}", "")


def build():
    with ui.page(""):
        ui.switch("view", {"list": _list, "ask": _ask, "busy": _busy, "lost": _lost})


class BackupsPage:
    """The page as Settings hosts it (`SettingsLayer`), and what its handlers
    reach: the archives, and the one job (`draw` steps it)."""

    NEEDS = ("install", "damage")

    def __init__(self, ctx, host):
        self._ctx = ctx
        self._writes = False                # the job writes, or it only looks
        self.job = self._steps = None
        self.page = uitree_app.hosted_page(build, host, ctx.damage, env=self)

    # -- what the handlers reach

    def _op(self, fn):
        return self._ctx.install.op(fn)

    def read(self):
        import backup_job
        try:
            return self._op(lambda: backup_job.backups(self._ctx.install.root()))
        except OSError:
            return []

    def lacks(self, name):
        import backup_job
        import moy_backup
        root = self._ctx.install.root()
        return self._op(lambda: backup_job.lacks(moy_backup.backups_dir(root) + "/" + name))

    def look(self):
        import backup_job
        root, name = self._ctx.install.root(), new_name([r.id for r in s.kept])
        self.job = backup_job.Backup(root, self._op(lambda: backup_job.free_name(root, name)))
        self._steps = self._look()

    def _look(self):
        yield from self.job.scan()
        yield from self.job.time()

    def start(self, files):
        if not files:
            self.job.without_files()
        self._steps = self.job.write()
        self._writes = True

    def stop(self):
        job, self.job = self.job, None
        steps, self._steps = self._steps, None
        self._writes = False
        if steps is not None:
            steps.close()
        if job is not None:
            self._op(job.drop)

    # -- the job, a slice a frame

    def _found(self):
        free = self._ctx.install.free()
        job = self.job
        asked(job.games(), job.need(), job.own, None if free is None else free[0],
              (job.seconds(), job.seconds(False)), (job.too_many(), job.too_many(False)))

    def _pump(self):
        """SLICE_MS of the job; its end is the question's words or the list."""
        t0 = _ticks_ms()
        writing = self._writes
        try:
            while True:
                if self._op(lambda: next(self._steps, self)) is self:
                    self._steps = None
                    if writing:
                        self.stop()
                        self._say(fill)
                    else:
                        self._say(self._found)
                    return
                if _ticks_diff(_ticks_ms(), t0) >= SLICE_MS:
                    break
        except Exception as exc:  # noqa: BLE001 -- a card's error, no room: said, never the shell's end
            import backup_job
            from moy_fs import store_full
            self.stop()
            said = (CHANGED if isinstance(exc, backup_job.Changed) else FULL if store_full(exc)
                    else FAILED % (exc,))
            self._say(lambda: fill(said))
            return
        if self.page.s._v["copying"] and self.job.percent() != self.page.s._v["pct"]:
            self._say(lambda: step(self.job.percent()))

    def _say(self, fn):
        self.page.run(fn, action="now")
        ui.commit(self.page)
        self._ctx.damage.all()

    # -- as Settings hosts it

    def open(self):
        self.page.open()

    def close(self):
        self.stop()
        self.page.close()

    def busy(self):
        """A job is under way: the page wants its next frame."""
        return self._steps is not None

    def back(self):
        """Back from the question, the copying or a partial one's names is the
        list; from the list, Settings'."""
        if self.page.s._v["view"] == "list":
            return False
        self._say(back)
        return True

    def draw(self, cv, th, rect, desk, dt):
        if self._steps is not None:
            self._pump()
        self.page.paint(dt, cv, th, rect, desk)
