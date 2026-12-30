"""Taking the screen (docs/os_2026-11/processes.md §2; owner, 2026-11-08):
the one gate every way a process brings an app to the front goes through.

A process asks for the front by opening an item in the app that handles it
(`moybyte.open_with`, `moybyte.share`), by putting the console's picker up
(`moybyte.pick`; both runtime/system/intents.py), and by the nav role's
verbs (`open_app` and the rest, runtime/shell/shell_servers.py's
`NavServer`), from every tier that holds them. Each passes `take(pid,
summary, then)`, which answers `then()`'s answer where the request goes
through:

  the shell (pid 1)                     never gated: its own apps and the
                                        user's input, a notification's act
  the run on screen (`on_screen()`)     the app the user is in
  a process holding `front`             the permission (app_perms.TABLE)

and otherwise posts `summary` as a notification under the asking process's
title (notifications.py's `request`) whose act performs `then()`, and
answers False: nothing went anywhere yet, and it may never. A caller no run claims (pid None) is gated as one in the
background. An alarm lights the screen and takes nothing: what its
callback asks for passes here as any call of its process does.

A request that goes through for a process runs at the console's frame
boundary, never inside the process's own call: opening an app starts a run
in the console's one Player, and a cart that asks from its load, its init
or its frame would have its run replaced under it. `take` queues `then()`
and answers True, the request accepted; the console's frame starts with
`run_due()`, where the asking run is ended as any switch ends it and the
receiver gets its grant (`intents.Intents.held`). The shell's own requests
queue the same way: a shell app asks from inside its input handler, and a
run started there is that much deeper on the VM's stack (Files opening a
note in Notes overflowed the T-Deck's 16 KB; from the frame's start the
same open peaks near 10 KB). Every request runs at once while no console
frame drains the queue (`bind`'s `frames`). A run the kernel drives has no
console frame (native/moy_play/moy_play.h, THE KERNEL RUN AS THE LOOP'S
FOREGROUND), so `take` asks it for one (`bind`'s `ask`).

What the console supplies: `on_screen()`, the pid of the run the user is
in (None where they are in the shell), and `bring(pid)`, which brings
process `pid`'s run to the front and answers whether it is there (what a
deferred pick does before its picker goes up). Unbound, `on_screen` names
no run and `bring` brings nothing; the permission reads through
runtime/system/devices.py's `may`, which an unbound console lets pass."""

PERM = "front"
SHELL = 1


def _devices():
    import devices
    return devices


def _notes():
    from notifications import NOTES
    return NOTES


class Front:
    def __init__(self):
        self.on_screen = None       # fn() -> the pid of the run on screen, or None
        self.bring = None           # fn(pid) -> True where its run is now the front
        self.keeps = None           # fn() -> True where the run in front can be put aside
        self.due = None             # what processes asked, run at the frame's start
        self.ask = None             # fn(): the console's frame runs next, or None
        self.asked = {}             # pid: the run that was in front when it asked to come

    def bind(self, on_screen, bring, frames=False, ask=None, keeps=None):
        """The console's hooks; `frames`: its frame runs `run_due()`; `ask`
        brings that frame where the kernel drives the run in front; `keeps()`
        whether the run in front could be put aside and picked up again."""
        self.keeps = keeps
        self.on_screen, self.bring, self.ask = on_screen, bring, ask
        self.due = [] if frames else None

    def may(self, pid):
        """True where process `pid` may take the front now."""
        if pid == SHELL:
            return True
        if pid is None:
            return False
        if self.on_screen is not None and self.on_screen() == pid:
            return True
        return _devices().may(pid, PERM)

    def take(self, pid, summary, then):
        """`then()` for process `pid` where it may take the front, else a
        notification whose act runs it: `then()`'s answer where it ran,
        True where it runs at the frame's start, False where the person was
        only asked."""
        if self.may(pid):
            if self.due is None:
                return then()
            self.due.append(then)
            if self.ask is not None:
                self.ask()
            return True
        _notes().request(pid, summary, then)
        return False

    def run_due(self):
        """What processes asked since the last frame, in the order asked. A
        request one of these makes waits for the next frame."""
        due = self.due
        if due:
            self.due = []
            for then in due:
                then()

    def can_come(self, pid):
        """Whether process `pid`'s run may come over what is in front and
        nothing of that be lost."""
        return self.bring is not None and (self.keeps is None or self.keeps())

    def ask_to_come(self, pid):
        """The person asked whether process `pid`, which may not, comes to the
        front: once while the same run is there, however often it tries, and
        never over a notification that is up, which may be its warning."""
        over = self.on_screen() if self.on_screen is not None else None
        if self.asked.get(pid, self) == over or _notes().up() is not None:
            return
        self.asked[pid] = over
        _notes().request(pid, "Wants to come to the front", lambda: self.come(pid))

    def come(self, pid):
        """Process `pid`'s run comes to the front: True where it is there."""
        return bool(self.bring(pid)) if self.bring is not None else False


FRONT = Front()
