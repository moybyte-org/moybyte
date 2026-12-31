"""The browser page around the console: `Workstation.page`, None on a board.

The page keeps no bar of its own (owner, 2026-11-25): what its top bar did
is the console's, in the console's rows -- Full screen where the browser
has it, Add to Home Screen and its card where it has none or is an
iPhone's or an iPad's (whose element full screen keeps the browser's strip),
and Add a file in
the system menu, Download in a cart's menu, Play on the console in a cart's
menu where a console serves the page,
where the carts are kept in Settings, About's Fast console on iPhone where
its board has one -- and the console says what happened
in its own notices and cards. The browser half of each runs in the page.

A console row asks (`toggle_fullscreen`, `add_files`, `save_cart`,
`play_on_console`, `open_link`, `paste`); the frame carries the asks to the page (`drain`,
web_boot.step's `ask`), and the page does them. A browser grants full
screen and a file chooser only inside a user's gesture, so the page does an
ask at once while the gesture that chose the row is still active, else arms
it and does it in its next pointerup or keydown (page_core.html, THE ASKS);
a new tab (`open_link`) is one of those.

What the page answers comes back as one event, `page` (web_input), heard
here: whether it is full screen, the sentence on where it keeps the carts,
and anything it has to say (an import's outcome, a lost link).

THE MICROPHONE (`MicLink`). The browser's microphone is the producer of the
`mic` device API's driver (native/moy_audio/moy_mic.h), as a board's I2S
task is, so `moybyte.mic` and the recorder over it (runtime/editors/
clip_record.py) are the boards' own. The page says whether it can record
(`mic`: getUserMedia in a secure context, an audio input listed, the
permission not denied), and the driver has a microphone at CLIP_RATE while
it can; while a process holds it the page streams (the ask `mic`), mono,
11,025 Hz, 16-bit, at most 2 s a take, its samples a `pcm` field of the same
event (base64), pushed into the driver's ring. A refusal at the browser's
prompt is the page saying it cannot: the driver lets the holder go, and its
next read says there is no microphone."""

import binascii

import wallclock as _wc

try:
    import moy_mic as _MIC
except ImportError:  # a console whose image has no audio: no microphone
    _MIC = None

MIC_RATE = 11025        # the clips' rate (runtime/run/audio.py CLIP_RATE)


class MicLink:
    """The page's microphone behind the driver: `heard(ev)` takes the page's
    word and samples, `tick()` once a frame asks the page to stream while a
    process holds the microphone and to stop once none does."""

    def __init__(self, ask):
        self._ask = ask
        self.can = False        # the page can record, by its word
        self.streaming = False  # the page was asked to stream

    def heard(self, ev):
        if "mic" in ev:
            self.can = bool(ev["mic"])
            if self.can:
                if not _MIC.present():
                    _MIC.sim(MIC_RATE)
            else:
                _MIC.reset()
        pcm = ev.get("pcm")
        if pcm and self.can and _MIC.owner():
            _MIC.push(binascii.a2b_base64(pcm))

    def tick(self):
        held = self.can and _MIC.owner() != 0
        if held != self.streaming:
            self.streaming = held
            self._ask("mic", on=held)


class PageLink:
    """The page's asks and its word back. `served`: a console serves this
    page, so a cart open here can play on its glass. `play(folder)` plays a
    cart (web_boot.open_cart), for an import's card."""

    def __init__(self, served=False, play=None):
        self.served = bool(served)
        self._play = play
        self.fullscreen = False     # the page is full screen, by its word
        self.can_fullscreen = False  # ...and its browser has full screen
        self.app = False            # it runs as a home-screen app
        self.ios = False            # ...on an iPhone or an iPad
        self.installs = False       # its browser adds it to the Home Screen itself, asked now
        self.host = ""              # the host it was opened at
        self.zone = None            # its browser's minutes east of UTC now, by its word
        self.sys_keys = False       # it brings the phone's own keyboard for a finger's typing
        self.keys_h = -1            # ...which covers so many of the glass's rows now (-1: not up)
        self.keys_miss = False      # ...or could not be brought: the console's keys show meanwhile
        self._typed = []            # what the phone's keyboard typed, a byte a frame still to go
        self._keys = None           # the frame's `keys` as the page last had it
        self.fast = 0               # 1 its board has the fast console (https), 2 this page is it
        self.kept = ""              # where the page keeps the carts, its sentence
        self.gen = 0                # moves with each word above: Settings reads them again
        self._asks = []
        self.mic = MicLink(self._ask) if _MIC is not None else None

    def _ask(self, do, **kw):
        kw["do"] = do
        self._asks.append(kw)

    def boot_anim(self, on):
        """Settings' Boot animation kept for this page's next start, in the
        page's own storage (page_core.html's THE START), as a board keeps it
        in NVS (console_settings.SettingsToggles.boot_anim_keep)."""
        self._ask("keep", key="anim", v=bool(on))

    def volume(self, level):
        """The console's volume (0..7) kept for this page's next start, whose
        chime plays at it (page_core.html's THE CHIME), as a board keeps it
        for its boot's (moy_kernel_volume_keep)."""
        self._ask("keep", key="vol", v=int(level))

    def splash(self, pal):
        """The splash palette (console.splash_pal's bytes) kept for this
        page's next start, whose first paint plays the boot animation on it
        (console.keep_splash)."""
        self._ask("keep", key="pal", v=[pal[i] | pal[i + 1] << 8 for i in range(0, len(pal), 2)])

    def toggle_fullscreen(self):
        """Full screen, or out of it."""
        self._ask("fullscreen", on=not self.fullscreen)

    def add_files(self):
        """The browser's file chooser, for carts, PICO-8 carts and songs:
        what is chosen imports as a drop on the page does."""
        self._ask("open")

    def pick_backup(self):
        """The browser's file chooser, for a console's backup: what is chosen
        goes to the worker, which sends it (worker.js, THE BACKUP)."""
        self._ask("backup")

    def save_cart(self, cart):
        """`cart` (a cart dict) downloaded as a .moy zip. False where it has
        no folder."""
        folder = folder_of(cart)
        if folder is not None:
            self._ask("save", cart=folder)
        return folder is not None

    def play_on_console(self, cart):
        """`cart` (a cart dict) played on the glass of the console serving
        the page."""
        folder = folder_of(cart)
        if folder is not None:
            self._ask("pod", cart=folder)

    def home_screen(self, ws):
        """Add to Home Screen: the browser's own prompt where it has one
        (`installs`), else the card that says how: the page saved
        to the Home Screen, which opens with no browser bars (an iPhone's
        element full screen keeps the browser's strip and Close). A board's page opened at a number is
        saved from the board's .local name, which stays; the app keeps its
        own storage, so it pairs with the board once."""
        if self.installs:
            self._ask("install")
            return
        rows = [("True full screen, no browser bars:", "plain"),
                ("1. Tap Share in Safari's bar.", "plain"),
                ("2. Choose Add to Home Screen.", "plain"),
                ("3. Open Moybyte from there.", "plain")]
        if self.served:
            if _is_number(self.host):
                rows.append(("Open the board by its .local", "dim"))
                rows.append(("name first: %s can change." % self.host, "dim"))
            rows.append(("The app pairs with it once.", "dim"))
        ws.confirm.tell("Full screen", tuple(rows))

    def open_link(self, url):
        """`url` opened in a new tab of the browser (an http or https
        address): a page the console sends its owner to, as the update
        screen sends a board with no OTA slot to the install page."""
        self._ask("link", url=url)

    def paste(self):
        """The console's Paste from a row a finger chose (a held finger's
        Cut, Copy, Paste: `InputPolicy.text_menu`): the page answers with
        its `paste` event, carrying the browser's clipboard as the tap on
        the row read it (the frame's `paste_at` told the page where the row
        is), or as it reads it now where no tap did; or carrying none where
        the browser gave it none, and then the console's own clipboard is
        pasted (web_boot's `_paste`)."""
        self._ask("paste")

    def fast_again(self):
        """The board's loader at its http address, which forgets the fast
        console's remembered choice and asks again (loader.html)."""
        self._ask("go", url="http://%s/?fast" % self.host)

    def drain(self):
        """The asks since the last frame, for the page, or None; the
        microphone's among them."""
        if self.mic is not None:
            self.mic.tick()
        if not self._asks:
            return None
        asks, self._asks = self._asks, []
        return asks

    def keys(self, ws):
        """What the page needs to bring the phone's keyboard (a frame's
        `keys`, sent where it changed; console_osk.py, THE PHONE'S OWN
        KEYBOARD): None while nothing types by a finger, else [ask, kind,
        enter, x, y, w, h] -- `ask` 1 while the keys are wanted (0: the
        person closed them and a tap brings them back); `kind` what is
        typed ("code" no correction, capitals or suggestions, "text" prose,
        "number", "secret"); `enter` what Enter does ("enter" a new line,
        "done" the field's submit); the rect where a tap means typing, the
        glass above the console's own keys. A browser opens its keyboard
        from a tap's own handler, so the page must know before the tap."""
        osk = ws.osk
        policy = ws.input_policy
        if not osk.offered() or osk.keys_seen or not policy.typing():
            return None
        field, bits = osk._typed()
        if bits & 1:
            kind = "secret"
        elif bits & 2:
            kind = "number"
        elif field[2] is not None:
            kind = "text"
        else:
            kind = getattr(field[0], "keys_kind", "code")
        cv = ws.sys_canvas
        h = osk.rect[1] if osk.shown else cv.h
        return [1 if osk.asks else 0, kind, "done" if field[2] is not None else "enter",
                0, 0, cv.w, h]

    def keys_turned(self, ws):
        """`keys` where it differs from what the page has, as its frame
        carries it (0 for none); else None."""
        k = self.keys(ws)
        if k == self._keys:
            return None
        self._keys = k
        if k is None:
            self.keys_miss = False      # the next typing asks the page afresh
        return k or 0

    def type_step(self, ws):
        """One byte of what the phone's keyboard typed, into the console's
        keyboard's source (`Osk.typed`): a source takes a key a frame, and
        one it has no room for waits."""
        q = self._typed
        if q:
            if ws.osk.typed(q[0]):
                q.pop(0)
            ws.request_frame()

    def keep_time(self, ws):
        """The console's clock in the browser's time zone, as the page last
        said it (`tz`: minutes east of UTC now, said again when its summer
        time turns), where no zone was chosen in Settings (`tz` kept: that
        choice is the console's, and a board's page shows the board's)."""
        if self.zone is not None and ws.system.get("tz") is None:
            ws.toggles.set_time_zone(_wc.fixed(self.zone), persist=False)

    def heard(self, ws, ev):
        """The page's `page` event: `fs` whether it is full screen, `canfs`
        whether its browser has full screen (an iPhone's Safari's has
        none), `app` whether it runs as a home-screen app, `ios` whether on
        an iPhone or an iPad, `inst` whether its browser offers to add it to
        the Home Screen, `host` the host it was opened at, `tz` its
        browser's minutes east of UTC now (`keep_time`), `fast`
        whether its board has the fast console (2: this page is it), `kept`
        where it keeps the carts, `say` a notice ([title, sub, kind, ms]:
        ms how long it stays up, the notice's own time where absent; 0 takes
        the notice titled `title` down, where it is the one up: a
        conversion's progress, said each second, ends so), `tell`
        a card ([title, [line, tone], ...]), whose Open goes to `go` where it
        names an address (where a Zero that moved went), `offer` one whose
        Open plays a cart ([title, folder, [line, tone], ...]): an import's
        report, and the microphone's `mic` and `pcm` (MicLink). The phone's
        keyboard (console_osk.py): `keys` whether the page brings it, `kb`
        what it covers of the glass, in its rows (-1: the person closed it,
        which is the console's keyboard's Hide; -2: the page could not
        bring it), `typed` what it typed ([characters taken back, text])."""
        if "keys" in ev:
            self.sys_keys = bool(ev["keys"])
            self.gen += 1
            ws.mark_dirty()
        if "kb" in ev:
            h = int(ev["kb"])
            was = self.keys_h
            self.keys_h = h if h >= 0 else -1
            if h >= 0:
                self.keys_miss = False
            elif h == -2:
                self.keys_miss = True
            elif was >= 0:
                ws.osk.hide()
            ws.mark_dirty()
        if "typed" in ev:
            bs, text = ev["typed"]
            q = self._typed
            if len(q) < 512:
                q.extend([8] * min(64, int(bs)))
                for ch in str(text)[:256]:
                    c = ord(ch)
                    if c == 10 or c == 13 or 32 <= c <= 126:
                        q.append(13 if c == 10 else c)
        if "fs" in ev:
            self.fullscreen = bool(ev["fs"])
        if "canfs" in ev:
            self.can_fullscreen = bool(ev["canfs"])
        if "app" in ev:
            self.app = bool(ev["app"])
        if "ios" in ev:
            self.ios = bool(ev["ios"])
        if "inst" in ev:
            self.installs = bool(ev["inst"])
        if "host" in ev:
            self.host = str(ev["host"] or "")
        if "tz" in ev:
            self.zone = int(ev["tz"])
            self.keep_time(ws)
        if "fast" in ev:
            self.fast = int(ev["fast"] or 0)
        if "kept" in ev:
            self.kept = str(ev["kept"] or "")
        if _WORDS.intersection(ev):
            self.gen += 1
        if self.mic is not None and ("mic" in ev or "pcm" in ev):
            self.mic.heard(ev)
            if "pcm" in ev and len(ev) == 2:
                return              # samples only: nothing on the glass changed
        say = ev.get("say")
        if say:
            title = str(say[0])
            sub = str(say[1]) if len(say) > 1 else ""
            kind = str(say[2]) if len(say) > 2 else "ok"
            ms = int(say[3]) if len(say) > 3 else None
            if ms == 0:
                ws.notices.withdraw(title)
            elif ms:
                ws.notices.notice(title, sub, kind, ms)
            else:
                ws.notices.notice(title, sub, kind)
        tell = ev.get("tell")
        go = str(ev.get("go") or "")
        if tell and go:
            rows = tuple((str(r[0]), str(r[1]) if len(r) > 1 else "plain") for r in tell[1:])
            ws.confirm.offer(str(tell[0]), rows, lambda: self._ask("go", url=go))
        elif tell:
            rows = tuple((str(r[0]), str(r[1]) if len(r) > 1 else "plain") for r in tell[1:])
            ws.confirm.tell(str(tell[0]), rows)
        offer = ev.get("offer")
        if offer and self._play is not None:
            folder = str(offer[1])
            rows = tuple((str(r[0]), str(r[1]) if len(r) > 1 else "plain") for r in offer[2:])
            ws.confirm.offer(str(offer[0]), rows, lambda: self._play(folder))
        ws.mark_dirty()


_WORDS = frozenset(("fs", "canfs", "app", "ios", "inst", "host", "fast", "kept"))


def _is_number(host):
    """Whether `host` is an address by number (IPv4 or IPv6), not a name."""
    if ":" in host:
        return True
    parts = host.split(".")
    return len(parts) == 4 and all(p.isdigit() for p in parts)


def folder_of(cart):
    """A cart dict's folder name (its path's last part), or None."""
    path = (cart or {}).get("path")
    if not path:
        return None
    return str(path).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
