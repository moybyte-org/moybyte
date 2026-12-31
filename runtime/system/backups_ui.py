# Map (grep -n a name to jump there):
#   name_words    how the page names an archive, from its file name
#   found         what a restore of one would do, as its page says it
#   build         the page: the list, the questions, the copying, what one lacks
#   BackupsPage   the page as Settings hosts it: the job, a slice a frame
"""Backups on the console (#480): Settings' Backups page, a `uitree` build,
loaded when the page is first opened. The archives are runtime/carts/
backup_job.py's, in the user files' Backups folder. One that a browser sent
(device/console_webhost.ConsoleBackup) opens the page on its restore, which
asks here as any other does.

* The list: Back up now, then a row per archive, the newest first, with its
  size, and what a partial one is short of. A row opens its restore.
* Back up now looks first (`Backup.scan`), then says how much there is and
  what is free, and asks: everything, or the games without the person's own
  files, which can be far more than the games. A choice with no room for it is
  not offered.
* The copying (`Backup.write`) runs while its page shows, SLICE_MS of a frame
  at a time; Cancel, Back or leaving the page ends it, and leaves nothing.
* A restore reads the archive whole and compares it first (`Restore.look`),
  then says what comes back, what is replaced and what is left alone, and
  offers all of it or the games picked. One this console did not make says so
  first: its games give up their permissions (`Restore`). It neither starts nor goes on while a
  game, an app or a file is open. One that ended midway is a line over the
  list, which goes on with it or leaves it: never by itself.
"""

import uitree as ui
import uitree_app
import wallclock as _wc
from backup_out import TOO_BIG, Changed, hold, let_go, size_words
from ticks import _ticks_diff, _ticks_ms

TITLE = "Backups"
SLICE_MS = 30
LONG_S = 300                    # a backup longer than this is not the choice in focus
LEAD = "Your games, their saves and your files. Wi-Fi and passwords are not in a backup."
CHANGED = "Something was saved meanwhile. Try again."
FULL = "There was no room left for the backup."
FAILED = "The backup was not written (%s)."
OPEN = "Close %s first. A restore needs everything closed."
OPENED = "The restore stopped: %s was opened."
AWAY = "The restore stopped while something else was on the screen."
AWAY_MS = 2000                  # so long with no turn, and it was
NO_ROOM = "There was no room left. What was put back stays, the rest is as it was."
STOPPED = "The restore stopped (%s). What was put back stays, the rest is as it was."
WITH_IT = "A game goes back with its saves and high scores as they were then."
FOREIGN = ("This console did not make this backup, so its games ask for permission again, and the "
           "passwords and settings kept here for them go.")
MINE = "Games you did not get from Get Carts ask for permission once more."
STAY = " Built-in games keep the program they have here."
SAFE = "The console started without your settings. Restart it, then restore."
APART = " Data of apps that are not in it stays out."
LEFT = " Games in it that cannot be read are left out."
LARGE = " %s for a larger screen: this console keeps %s, but does not list %s."
UNREAD = "The backup could not be read (%s). Nothing was changed."
NOTHING = "Everything in this backup is here already."
REFUSED = {"damaged": "This backup is damaged. Nothing was changed.",
           "strange": "This is not a backup a console wrote. Nothing was changed.",
           "newer": "This backup is from a newer Moybyte. Update this console first.",
           "big": "This backup has too many files for this console. A computer can unpack it.",
           "clash": "This backup has a file where this console has a folder of that name. Nothing was changed."}
SWAPPED = "The backup changed while it was read, so the restore stopped. What was put back stays, the rest is as it was."
MEANWHILE = "Something it replaces was saved meanwhile, so the restore stopped. Going on keeps that too."
AGAIN = "You allowed one of its games meanwhile, so the restore stopped. Start it again."
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")
BACKUP, RESTORE = 1, 2

s = ui.state(kept=ui.model(key="id", id="", name="", size="", short="", bad=False), cur=ui.row_of("kept"),
             lost=ui.model(key="n", n=0, name=""),
             picks=ui.model(key="id", id="", name="", what="", on=False),
             view=ui.enum("list", "ask", "busy", "lost", "found", "pick", init="list"),
             said="", title="", l0="", l1="", l2="", l3="", all_word="", games_word="", pct=0, copying=False,
             did="Copied", half="", undo="", short="", pick_word="", some=False, whole=False)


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
    if n.startswith("moybyte-computer"):
        return "0" + n, "From a computer" + _day(at, year)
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


def _short(name, lacks):
    """What the row under an archive says of it: one that came through a
    browser names nothing of what it lacks."""
    if lacks:
        return "Not whole: %s missing" % _some(len(lacks), "thing")
    return "Not whole" if name.endswith("-partial.zip") else "Whole"


def fill(said=""):
    """The list, read again."""
    page = uitree_app.env()
    t = _wc.localtime()
    rows = []
    for name, size, lacks, at in page.read():
        order, words = name_words(name, t[0] if t is not None else 0, at)
        rows.append((order, {"id": name, "name": words, "size": size_words(size), "short": _short(name, lacks),
                             "bad": _short(name, lacks) != "Whole"}))
    rows.sort(key=lambda r: r[0], reverse=True)
    s.kept = [r for _o, r in rows]
    half = page.stopped()
    s.half = "" if half is None else "The restore of %s stopped %s." % (
        name_words(half["name"], t[0] if t is not None else 0)[1],
        "after %d of %d" % (half["done"], half["of"]) if half["done"] else "early. Nothing was changed")
    s.view, s.said = "list", said


def opened():
    fill()


def now():
    uitree_app.env().look()
    s.title, s.view, s.copying = "Looking at what there is", "busy", False


def restore(row):
    """One archive's restore: it is read whole first."""
    _open(row.id, row.name)


def came(name):
    """The archive `name`, just sent by a browser: its restore."""
    fill()
    _open(name, name_words(name)[1])


def go_on():
    page = uitree_app.env()
    half = page.stopped()
    if half is None:
        fill()
    else:
        _open(half["name"], name_words(half["name"])[1], half)


def leave_it():
    uitree_app.env().forget()
    fill()


def _open(name, words, half=None):
    page = uitree_app.env()
    held = page.in_use()
    if held is not None or page.safe():
        s.said = SAFE if held is None else OPEN % held
        return
    page.check(name, half)
    lacks = page.lacks(name)
    s.short = _some(len(lacks), "thing") if lacks else ""
    s.title, s.view, s.copying, s.did, s.pct = "Checking " + words, "busy", True, "Checked", 0


def _some(n, what):
    return "%d %s%s" % (n, what, "" if n == 1 else "s")


def _sentence(what, new, differs, same=0):
    """"Brings back 4 games, replaces 3, leaves 9 alone.", what is none of it
    left out; "" where nothing comes back or is replaced."""
    if not new and not differs:
        return ""
    out = []
    for verb, n, after in (("brings back", new, ""), ("replaces", differs, ""), ("leaves", same, " alone")):
        if n:
            out.append("%s %s%s" % (verb, n if out else _some(n, what), after))
    out = ", ".join(out) + "."
    return out[0].upper() + out[1:]


def large_words(names):
    """What to know of the carts `names`, which are for a larger screen."""
    if not names:
        return ""
    one = len(names) == 1
    return LARGE % (names[0] + " is" if one else "%s and %d more are" % (names[0], len(names) - 1),
                    "it" if one else "them", "it" if one else "them")


def found(words, counts, carts, need, free, secs=0, other="", left=0, large=()):
    """What restoring the archive `words` names would do: `counts` and
    `carts` as `Restore`'s, `need` bytes with `free` in the store (None: not
    known), about `secs` long (0: not known); `other`, what to know of one from
    elsewhere; `left` carts of it cannot be read, and `large` are for a larger
    screen."""
    new, differs, same, fnew, fdiffers = counts
    s.title = words
    games = _sentence("game", new, differs, same)
    files = _sentence("file", fnew, fdiffers)
    lines = games or files
    s.l0 = games or ("No game changes." if files else NOTHING if not left else "Nothing in it can go back.")
    s.l2 = files and "Saves and your files: " + files[0].lower() + files[1:]
    fits = free is None or need <= free
    s.l1 = "" if fits or not lines else "All of it needs %s, and %s is free." % (
        size_words(need), size_words(max(0, free)))
    s.l3 = ((other if lines else "") + (LEFT if left else "") + large_words(large)).lstrip()
    s.undo = "What it replaces is first kept as a backup of its own." if differs or fdiffers else ""
    s.all_word = (time_words(secs) or size_words(need)) if lines and fits else ""
    picks = [{"id": f, "name": name, "what": "Comes back" if state == "new" else "Replaces yours", "on": False}
             for f, name, state in sorted(carts, key=lambda c: (c[2] != "new", c[1])) if state != "same"]
    s.picks, s.some = picks, bool(picks)
    s.view = "found"
    ui.focus("all" if s.all_word else "choose")


def all_of_it():
    _put(None)


def choose():
    s.view = "pick"
    _count()


def _count():
    page, on = uitree_app.env(), [r.id for r in s.picks if r.on]
    fits = page.fits(on)
    s.pick_word = "Restore " + _some(len(on), "game") if on and fits else ""
    s.l1 = "" if fits else "Not enough room for all of these."


def pick(_row):
    _count()


def take():
    _put([r.id for r in s.picks if r.on])


def _put(only):
    page = uitree_app.env()
    held = page.in_use()
    if held is not None:
        page.stop()
        fill(OPEN % held)
        return
    if page.was_opened():                   # a game since the look: its save is no part of it
        page.stop()
        _open(page.name, s.title)
        return
    page.put(only)
    s.title, s.view, s.copying, s.did, s.pct = "Restoring", "busy", True, "Restored", 0


def asked(games, everything, own, free, secs=(0, 0), many=(False, False)):
    """What was found, as the question: `everything` and `own` bytes, the
    person's files among them, with `free` in the store (None: not known),
    and `secs`, about how long all of it and the games alone take (0: not
    known) and whether each is more files than a backup holds (`many`). The
    choice in focus is all of it, up to LONG_S."""
    s.title = "Back up %d game%s?" % (games, "" if games == 1 else "s")
    room = lambda n: n < TOO_BIG and (free is None or n <= free)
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
    s.title, s.view, s.copying, s.did, s.pct = "Backing up", "busy", True, "Copied", 0


def everything():
    _write(True)


def games():
    _write(False)


def back():
    """The question or the copying left, or what one lacks: the list."""
    uitree_app.env().stop()
    fill()


def show():
    """What the partial archive on the page lacks, by name."""
    s.lost = [{"n": i, "name": n} for i, n in enumerate(uitree_app.env().lacks())]
    s.view = "lost"


def step(pct):
    s.pct = pct


ui.hook("opened", opened)
ui.action("now", "Back up now", now)
ui.action("everything", "Back up", everything)
ui.action("games", "Only the games", games)
ui.action("back", "Cancel", back)
ui.action("restore", "Restore", restore, takes="row")
ui.action("go_on", "Go on with it", go_on)
ui.action("leave_it", "Leave it as it is", leave_it)
ui.action("all", "Restore everything", all_of_it)
ui.action("choose", "Choose games", choose)
ui.action("take", "Restore", take, when="pick_word", off="grey")
ui.action("show", "What is missing", show)
ui.hook("pick", pick, takes="row")


def _list():
    ui.label(LEAD, tone="dim", wrap="word", lines=3)
    with ui.group(""):
        ui.link("now")
    ui.label("{said}", wrap="word", lines=3, shown="said")
    with ui.group("", shown="half"):
        ui.label("{half}", wrap="word", lines=3)
        ui.link("go_on")
        ui.link("leave_it")
    with ui.group("Backups", shown="kept"):
        with ui.rows("kept", cur="cur"):
            ui.link("restore", "{.size}", label="{.name}", sub="{.short}")


def _found():
    ui.label("{title}", face="title")
    ui.label("{l0}", wrap="word", lines=3)
    ui.label("{l2}", wrap="word", lines=3, shown="l2")
    ui.label("{l1}", wrap="word", lines=3, shown="l1")
    ui.label("{l3}", wrap="word", lines=4, shown="l3")
    ui.label("{undo}", tone="dim", wrap="word", lines=3, shown="undo")
    with ui.group(""):
        ui.link("all", "{all_word}", shown="all_word")
        ui.link("choose", shown="some")
        ui.link("show", "{short}", shown="short")


def _pick():
    ui.label("{title}", face="title")
    ui.label(WITH_IT, tone="dim", wrap="word", lines=3)
    with ui.rows("picks", group="{.what}"):
        ui.toggle("{.name}", ".on", on="pick", hint="{.on?Leave out:Choose}")
    with ui.foot():
        ui.label("{l1}", shown="l1")
        ui.button("take", "primary", label="{pick_word?{pick_word}:Restore}")


def _ask():
    with ui.empty("{title}", icon="download", lines=["{l0}", "{l2}", "{l1}"]):
        with ui.row("verbs"):
            ui.button("back")
            ui.button("games", "{whole?normal:primary}", label="{games_word}", shown="games_word")
            ui.button("everything", "{whole?primary:normal}", label="{all_word}", shown="all_word")


def _busy():
    with ui.empty("{title}", icon="download", lines=["{copying?Stay on this page until it is done.:}"]):
        ui.progress("pct", max=100, label="{did}", shown="copying")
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
        ui.switch("view", {"list": _list, "ask": _ask, "busy": _busy, "lost": _lost, "found": _found,
                           "pick": _pick})


class BackupsPage:
    """The page as Settings hosts it (`SettingsLayer`), and what its handlers
    reach: the archives, and the one job (`draw` steps it)."""

    NEEDS = ("install", "damage")

    def __init__(self, ctx, host, in_use, was_opened):
        self._ctx = ctx
        self.in_use = in_use                # what runs or is held open, by name, or None
        self.was_opened = was_opened        # ...or was, since a restore began (open_guard.was_opened)
        self._writes = 0                    # what the job writes: BACKUP, RESTORE, or it only looks
        self._turn = 0                      # when its last turn ended, ms
        self.job = self._steps = None
        self.name = None                    # the archive whose restore the page shows
        self._half = None                   # the stopped one it goes on with, once looked at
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

    def lacks(self, name=None):
        import backup_job
        import moy_backup
        name = name or self.name
        root = self._ctx.install.root()
        return self._op(lambda: backup_job.lacks(moy_backup.backups_dir(root) + "/" + name))

    def look(self):
        import backup_job
        hold(self)
        root, name = self._ctx.install.root(), new_name([r.id for r in s.kept])
        self.job = backup_job.Backup(root, self._op(lambda: backup_job.free_name(root, name)))
        self.name = None
        self._steps = self._look()

    def _look(self):
        yield from self.job.scan()
        yield from self.job.time()

    def stopped(self):
        import backup_job
        return self._op(lambda: backup_job.stopped(self._ctx.install.root()))

    def forget(self):
        import backup_job
        self._op(lambda: backup_job.forget(self._ctx.install.root()))

    def check(self, name, half=None):
        import backup_job
        hold(self)
        root = self._ctx.install.root()
        before = "before-restore-" + new_name([])[8:]
        self.name, self._half = name, half
        self.job = backup_job.Restore(root, name, self._op(lambda: backup_job.free_name(root, before)),
                                      self._let_go, self._ctx.install.screen())
        self._steps = self.job.look()
        self.was_opened(True)

    def _let_go(self, folder, ids, gone):
        import pkg
        return pkg.let_go(self._ctx.install, folder, ids, gone)

    def safe(self):
        """A SAFE start writes no settings, so it can take back no yes."""
        import pkg
        return pkg.safe_start()

    def fits(self, only):
        free = self._ctx.install.free()
        return free is None or self.job.need(only) <= free[0]

    def put(self, only):
        self._steps = self.job.write(only)
        self._writes = RESTORE
        self._turn = _ticks_ms()

    def start(self, files):
        if not files:
            self.job.without_files()
        self._steps = self.job.write()
        self._writes = BACKUP

    def stop(self):
        job, self.job = self.job, None
        steps, self._steps = self._steps, None
        self._writes = 0
        let_go(self)
        if steps is not None:
            steps.close()
        if job is not None:
            self._op(job.drop)
            self._shelve(job)

    def gave_way(self):
        """Another took the one job there is (backup_out.hold)."""
        self.stop()

    def _shelve(self, job):
        """The carts a restore put in place, read by the shelf."""
        landed = getattr(job, "landed", ())
        while landed:
            self._ctx.install.rescan(landed.pop())
        prefs = getattr(job, "prefs", None)
        if prefs:
            import pkg
            pkg.prefs_landed(self._ctx.install, prefs)
            del prefs[:]

    # -- the job, a slice a frame

    def _found(self):
        if self.name is not None:
            job, free = self.job, self._ctx.install.free()
            half, self._half = self._half, None
            if half is not None and self.fits(half["only"]):
                _put(half["only"])
                return
            t = _wc.localtime()
            found(name_words(self.name, t[0] if t is not None else 0)[1], job.counts(), job.carts(), job.need(),
                  None if free is None else free[0], job.seconds(),
                  (MINE if job.asks else "") if job.ours else FOREIGN + (STAY if job.elsewhere else "") + (APART if job.apart else ""), job.left, job.large)
            return
        free = self._ctx.install.free()
        job = self.job
        asked(job.games(), job.need(), job.own, None if free is None else free[0],
              (job.seconds(), job.seconds(False)), (job.too_many(), job.too_many(False)))

    def _pump(self):
        """SLICE_MS of the job; its end is the question's words or the list."""
        t0 = _ticks_ms()
        writing = self._writes
        if writing == RESTORE:
            held = self.in_use() or self.was_opened()
            if held is not None or _ticks_diff(t0, self._turn) > AWAY_MS:
                self.stop()
                self._say(lambda: fill(AWAY if held is None else OPENED % held))
                return
            self._shelve(self.job)
            import pkg
            if pkg.question_open():
                return
        try:
            while True:
                got = self._op(lambda: next(self._steps, self))
                if got is self:
                    self._steps = None
                    if writing:
                        said = "Restored." if writing == RESTORE else ""
                        self.stop()
                        self._say(lambda: fill(said))
                    else:
                        self._say(self._found)
                    return
                if got is not None:
                    got()               # what wants no store op around it
                if _ticks_diff(_ticks_ms(), t0) >= SLICE_MS:
                    break
        except Exception as exc:  # noqa: BLE001 -- a card's error, no room: said, never the shell's end
            import backup_job
            from moy_fs import store_full
            putting, reading = writing == RESTORE, not writing and self.name is not None
            self.stop()
            said = (({backup_job.SAID: AGAIN, backup_job.SAVED: MEANWHILE}.get(exc.args[1], SWAPPED) if putting else REFUSED[exc.args[1]]) if isinstance(exc, backup_job.Refused)
                    else CHANGED if isinstance(exc, Changed)
                    else (NO_ROOM if putting else FULL) if store_full(exc)
                    else (STOPPED if putting else UNREAD if reading else FAILED) % (exc,))
            self._say(lambda: fill(said))
            return
        if self.page.s._v["copying"] and self.job.percent() != self.page.s._v["pct"]:
            self._say(lambda: step(self.job.percent()))

    def _say(self, fn):
        self.page.run(fn, action="now")
        ui.commit(self.page)
        self._ctx.damage.all()

    def came(self, name):
        self._say(lambda: came(name))

    # -- as Settings hosts it

    def open(self):
        self.page.open()

    def close(self):
        self.stop()
        self.page.forget()

    def busy(self):
        """A job is under way: the page wants its next frame."""
        return self._steps is not None

    def back(self):
        """Back from the names or the picking is the restore's page, from any
        other the list; from the list, Settings'."""
        view = self.page.s._v["view"]
        if view == "list":
            return False
        if view in ("pick", "lost"):
            self._say(self._found)
            return True
        self._say(back)
        return True

    def draw(self, cv, th, rect, desk, dt):
        if self._steps is not None:
            self._pump()
            self._turn = _ticks_ms()
        self.page.paint(dt, cv, th, rect, desk)
