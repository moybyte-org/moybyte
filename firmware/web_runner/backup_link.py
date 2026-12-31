# Map (grep -n a name to jump there):
#   WHY          why the console refused or ended it, in the page's words
#   build        the page: its two verbs, the question, the copying, the end
#   BackupLink   the page as Settings hosts it, and the worker's half of it
"""Settings' Backups page on a page a console serves (#480): a backup of that
console kept on this computer, and one sent back to it, over its sealed
`/backup` (device/page_backup.py has the document and the verbs).

The worker does the moving (worker.js, THE BACKUP): it fetches the archive a
piece at a time and hands the browser one file, or sends the file the person
chose. `poll_json` is what this page asks of it, `event_json` what it answers.
Leaving the page ends either, as on a console's own Backups page
(runtime/system/backups_ui.py).

NOTHING HERE PUTS ANYTHING BACK. A backup that arrived is the console's to ask
about, on its own screen; this page only says to look there. A console with no
screen has nowhere to ask, so the page of one offers the backup alone."""

import json

import uitree as ui
import uitree_app
from backup_out import size_words

LEAD = ("A copy of the console's games, their saves and your files, kept on this computer. "
        "Wi-Fi and passwords are not in it.")
NO_SCREEN = ("This console has no screen to ask you on, so nothing can be put back here. "
             "A console with a screen can take the backup.")
STAY = "Keep this page open until it is done."
LOOK = ("The backup is on the console now, and nothing has changed yet. Its screen says what "
        "comes back and what is replaced, and asks you there.")
WHY = {
    "page": "Another browser is making or sending a backup. Try again when it is done.",
    "console": "Somebody is making a backup or restoring on the console itself. Try again when that is done.",
    "open": "Close %(name)s first. A restore needs everything closed on the console.",
    "kids": "The console shows the kids desk, which restores nothing. Switch it to the grown-up desk first.",
    "safe": "The console started without its settings. Restart it, then restore.",
    "room": "This backup does not fit: it is %(size)s, and the console has room for %(free)s.",
    "size": "This file cannot be a backup: it is empty or far too big.",
    "strange": "This is not a backup a console made. Nothing was changed.",
    "write": "The console could not store the backup. Nothing was changed.",
    "changed": "Something was saved on the console meanwhile. Try again.",
    "memory": "There are too many files on this console to back it up from here.",
    "later": ("Something was opened on the console meanwhile. The backup waits there, in Settings, "
              "Storage and backups, Backups."),
    "read": "The console could not read everything it has. Try again.",
    "file": "This file could not be read. Nothing was changed.",
    "gone": "The console did not answer. Try again.",
}

s = ui.state(view=ui.enum("list", "ask", "busy", "end", init="list"), said="", title="", l0="", l1="",
             l2="", all_word="", games_word="", pct=0, moving=False, did="Copied", back_ok=True)


def fill(said=""):
    """The two verbs, the one pressed last in focus."""
    s.view, s.said = "list", said
    ui.focus(uitree_app.env().verb)


def now():
    page = uitree_app.env()
    page.verb = "now"
    s.title, s.view, s.moving, s.pct = "Looking at what there is", "busy", False, 0
    page.ask({"do": "look"})


def choose():
    s.said = ""
    page = uitree_app.env()
    page.verb = "choose"
    page.choose()


def asked(doc):
    """What the console found, as the question."""
    games, own = doc["games"], doc["own"]
    s.title = "Back up %d game%s?" % (games, "" if games == 1 else "s")
    many = "%s: more files than a backup holds."
    s.l0 = many % "All of it" if doc["many"][0] else "%s %s." % (
        "With your files:" if own else "It takes", size_words(doc["all"]))
    s.l2 = "" if not own else many % "Only the games" if doc["many"][1] else \
        "Only the games: %s." % size_words(doc["few"])
    s.all_word = "" if doc["many"][0] else "With my files" if own else "Back up"
    s.games_word = "Only the games" if own and not doc["many"][1] else ""
    s.view = "ask"
    ui.focus("everything" if s.all_word else "games" if s.games_word else "back")


def everything():
    _write(True)


def games():
    _write(False)


def _write(files):
    s.title, s.view, s.moving, s.did, s.pct = "Backing up", "busy", True, "Copied", 0
    uitree_app.env().ask({"do": "write", "files": files})


def sending(size):
    s.title, s.view, s.moving, s.did, s.pct = "Sending %s to the console" % size_words(size), "busy", True, "Sent", 0


def moved(done, of):
    s.pct = min(100, done * 100 // of) if of else 0


def saved(name, size, short, lacks):
    s.title, s.l0 = "Saved on this computer", "%s, %s" % (name, size_words(size))
    s.l1 = "" if not short else "The console could not read %d thing%s, so %s not in it: %s%s." % (
        short, "" if short == 1 else "s", "it is" if short == 1 else "they are", ", ".join(lacks[:3]),
        " and %d more" % (short - 3) if short > 3 else "")
    s.view = "end"
    ui.focus("done")


def arrived():
    s.title, s.l0, s.l1 = "Look at the console", LOOK, ""
    s.view = "end"
    ui.focus("done")


def why(doc):
    said = WHY.get(doc.get("why"), WHY["gone"])
    fill(said % {"name": doc.get("name") or "what is open", "size": size_words(doc.get("size") or 0),
                 "free": size_words(doc.get("free") or 0)})


def back():
    uitree_app.env().stop()
    fill()


ui.action("now", "Back up to this computer", now, hint="Back up")
ui.action("choose", "Restore from this computer", choose, hint="Choose a file")
ui.action("everything", "Back up", everything)
ui.action("games", "Only the games", games)
ui.action("back", "Cancel", back)
ui.action("done", "OK", back)


def _list():
    ui.label(LEAD, tone="dim", wrap="word", lines=4)
    with ui.group(""):
        ui.link("now")
        ui.link("choose", shown="back_ok")
    ui.label("{said}", wrap="word", lines=4, shown="said")
    ui.label(NO_SCREEN, tone="dim", wrap="word", lines=4, shown="!back_ok")


def _ask():
    with ui.empty("{title}", icon="download", lines=["{l0}", "{l2}"]):
        with ui.row("verbs"):
            ui.button("back")
            ui.button("games", "{all_word?normal:primary}", label="{games_word}", shown="games_word")
            ui.button("everything", "primary", label="{all_word}", shown="all_word")


def _busy():
    with ui.empty("{title}", icon="download", lines=["{moving?" + STAY + ":}"]):
        ui.progress("pct", max=100, label="{did}", shown="moving")
        with ui.row("verbs"):
            ui.button("back")


def _end():
    with ui.empty("{title}", icon="download", lines=["{l0}", "{l1}"]):
        with ui.row("verbs"):
            ui.button("done", "primary")


def build():
    with ui.page(""):
        ui.switch("view", {"list": _list, "ask": _ask, "busy": _busy, "end": _end})


class BackupLink:
    """`ws.backup_link`: the page as Settings hosts it (`hosted`, then as its
    own BackupsPage) and what the worker is asked (`poll_json`) and answers
    (`event_json`). `restores`: the console takes one back."""

    def __init__(self, ws, restores):
        self.ws = ws
        self.restores = bool(restores)
        self.page = None
        self.verb = "now"           # what was pressed last
        self._damage = None
        self._asks = []
        self._open = False
        self._waits = False         # the worker is at something this page wants

    # -- as Settings hosts it

    def hosted(self, host, damage):
        self._damage = damage
        self.page = uitree_app.hosted_page(build, host, damage, env=self)
        return self

    def open(self):
        self._open = True
        self.verb = "now"
        self.page.open()
        self._say(self._fresh)

    def _fresh(self):
        s.back_ok = self.restores
        fill()

    def close(self):
        self._open = False
        self.stop()
        self.page.close()

    def busy(self):
        return False                # the worker's answers ask for their frames

    def back(self):
        if self.page.s._v["view"] == "list":
            return False
        self._say(back)
        return True

    def draw(self, cv, th, rect, desk, dt):
        self.page.paint(dt, cv, th, rect, desk)

    def _say(self, fn):
        self.page.run(fn, action="now")
        ui.commit(self.page)
        self._damage.all()
        self.ws.mark_dirty()

    # -- what the handlers reach

    def ask(self, doc):
        self._waits = True
        self._asks.append(doc)

    def choose(self):
        if self.ws.page is not None:
            self.ws.page.pick_backup()

    def stop(self):
        if self._waits:
            self._waits = False
            self._asks = [{"do": "stop"}]

    # -- the worker's half

    def poll_json(self):
        return json.dumps(self._asks.pop(0)) if self._asks else ""

    def event_json(self, text):
        ev = json.loads(text)
        on = ev.get("on")
        if on == "sending":             # the person chose a file
            if not self._open:
                self._asks = [{"do": "stop"}]
                return
            self._waits = True
            self._say(lambda: sending(ev["size"]))
        elif not self._waits:
            return                      # of one that was left
        elif on == "at":
            self._say(lambda: moved(ev["done"], ev["of"]))
        else:
            if on != "ready":
                self._waits = False
            self._say({"ready": lambda: asked(ev), "arrived": arrived,
                       "saved": lambda: saved(ev["name"], ev["size"], ev["short"], ev["lacks"])}.get(
                           on, lambda: why(ev)))
