"""The console's input policy: the ONE owner of what the keys mean on the
surface that holds them (docs/history/refactor_2026-11.md, phase 5).

Four policies, each decided in one place from what the surface answers
(the `Layer` input protocol, runtime/shell/layers.py) and, under that, from
what its page has focused (the toolkit's `api_typing`, `api_cancel` and
`api_back`, in C, for every tier):

- TEXT MODE is derived from the surface holding the keys (`sync`: before
  and after the frame's key routing, after its pointer routing and after
  its draw) and applied only when it changes (`apply`): on a T-Deck text
  mode types W A S D and presses no direction (native/moy_input/moy_kbd.c);
  a menu over a handheld's surface takes the keys as a list and is game
  mode.
  No surface sets it: a field taking focus, a prompt opening, a cart's
  `textmode()` all reach the keyboard through their answer here.
- BACK (`back`: B, Esc, the bar's chevron, the T-Deck's Backspace wherever
  no text is typed and Mic held with it inside text, a page's own way
  out) is one cascade: a menu, a fullscreen game's pause (over the game Editor
  Junior's Play put full screen, straight back to Junior instead), the
  toolkit's step, the surface's own page step, then leaving the surface.
- TABS (`tab_step`): Q and E and a desk keyboard's Ctrl+Tab and
  Ctrl+PgUp/PgDn step the holder's tabs, else the Editor's, wherever no
  text is typed; a gamepad's L and R (the `l` and `r` buttons, which type
  nothing) and Ctrl+PgUp/PgDn, which type none, where text is typed too.
- CONTEXT (`context`): a secondary press (a mouse's right button) or a
  finger held still `LONG_PRESS_MS` (`InputRouter`) asks the surface under
  it for the menu of what is there (`Layer.context`); on a text editor
  that is the word there and Cut, Copy and Paste (`text_menu`).
- THE TRACKBALL: whether it steps the holder as W A S D do (`ball_steps`),
  and where a caret takes its roll, its press (`ball_click`).
- SOUND (`sound`): the front run is heard, but for Editor Junior's live
  game: docked in Junior's frame, it plays on muted while the editor
  beside it holds the keys, and is heard again once a tap gives them to
  it (owner, 2026-12-01: "game needs to be muted while it's not in
  focus"). A game in a window of its own, or the full Editor's playtest,
  is heard whatever holds the keys (owner, 2026-12-01: "when windowed the
  sound stops playing"). The kernel plays one session
  (runtime/run/audio_session.py), so muting is taking the mix from the
  run's; a surface that plays a sound of its own focuses its own session
  and hands back with `sound(again=True)`.
- PASTE from outside the console (`paste`: a browser page's clipboard, its
  Ctrl+V's or the one a held finger's Paste row asked it to read):
  the console's clipboard holds its text, and the holder types it whole
  where it can (the Terminal), else the host presses the console's Paste.

THE SWITCH SWALLOWS THE BYTE THAT CAUSED IT. Every surface reads one
typed-key press, the table's `typed` (THE PRESS, native/moy_input/moy_input.h).
Taking the keyboard for a text surface is a screen change, and the key that
made it is still down when the surface's first frame reads it; `apply`
spends the press (`spend_key`), so it types nothing, and releasing it and
pressing it again still types. It runs on a change only: a per-frame spend
would swallow the keystroke of the frame it ran in.
"""

import moy_app as _moy_app
import ui_draw as _ui_draw
import audio_session as _audio_session

_FRONT = "desktop"                  # the front run's window key (procs.FRONT)
_EDITOR = "menu"                    # the Editor's process kind


# A finger held still this long where it went down is a long press: the
# menu of what is under it, as the right button opens (`InputPolicy.context`).
# The toolkit's one threshold, which a Music slot's held Enter reads too.
LONG_PRESS_MS = _ui_draw.LONG_PRESS_MS


# The text menu a long press or a right click on a text editor offers
# (`InputPolicy.text_menu`): each row the page's action of that name.
_TEXT_ROWS = (("cut", "Cut"), ("copy", "Copy"), ("paste", "Paste"))


class _TextVerb:
    """A text menu's row: `act(name)`, the surface running its page's
    action `name`."""

    def __init__(self, act, name):
        self.act = act
        self.name = name

    def __call__(self):
        self.act(self.name)


def _clip_cut(text):
    """`text` cut to what the clipboard holds (MOY_APP_CLIP_MAX bytes), at a
    character's boundary."""
    cap = _moy_app.CLIP_MAX
    if len(text) * 4 <= cap:
        return text
    n = len(text[:cap].encode("utf-8"))
    out = text[:cap]
    while n > cap:
        n -= len(out[-1].encode("utf-8"))
        out = out[:-1]
    return out


class InputPolicy:

    def __init__(self, ws):
        self.ws = ws
        self._bksp_own = None       # what the hints were last told (`hints`)
        self._typing_told = None
        self._sound = None          # (heard, the run's session, held) as last applied
        self._text_rows = None      # the menu's rows while they are `text_menu`'s

    # -- who holds the keys ------------------------------------------------------

    def holder(self):
        """The surface the keyboard reaches (`Workstation.surface_of` the
        WM's `input_kind`), or None (a minimised window's)."""
        ws = self.ws
        return ws.surface_of(ws.wm.input_kind())

    def takes_backspace(self):
        """Whether the holder's page takes Backspace outside text, where it
        is back elsewhere (`Layer.takes_char`: an action's `chars="\\b"`,
        Calc's digit delete), no menu over it."""
        ws = self.ws
        if ws.modal_layer() is not None or ws.sysmenu.open:
            return False
        s = self.holder()
        return s is not None and s.takes_char(0x08)

    def _modal(self):
        """A menu holds a handheld's keys over the surface: the pause menu,
        the delete confirm, the system menu, About."""
        ws = self.ws
        return not ws.windowed_chrome and (ws.modal_layer() is not None or ws.about)

    def _typing_popover(self):
        """The popover component a field types in (the Wi-Fi panel's
        password), or None."""
        m = self.ws.sysmenu
        comp = m.comp if m.open else None
        return comp if comp is not None and comp.typing() else None

    def typing_surface(self):
        """What types now: the popover a field types in, else the holder
        (the on-screen keyboard asks it for the field's page)."""
        pop = self._typing_popover()
        return pop if pop is not None else self.holder()

    # -- text mode -------------------------------------------------------------

    def typing(self):
        """Whether the keyboard should be in text mode now."""
        if self._typing_popover() is not None:
            return True
        if self._modal():
            return False
        s = self.holder()
        return s is not None and bool(s.typing())

    def sync(self):
        """The mode the holder wants, applied on a change, and the on-screen
        keyboard shown or hidden for it (runtime/shell/console_osk.py)."""
        on = self.typing()
        if on != bool(self.ws.input.text_mode):
            self.apply(on)
        self.ws.osk.sync(on)
        self.sound()

    def hints(self):
        """The hints told whether Backspace is the surface's own (the
        T-Deck's back hint: Mic+Backspace in text and on a page that takes
        Backspace, `takes_backspace`) and whether the letters type (its
        directions there: the trackball, not W A S D), on a change. Once a
        drawn frame, before it draws (`Workstation.frame`): only a drawn
        hint reads it."""
        i = self.ws.input
        typing = bool(i.text_mode)
        # a game holding the keys reads Backspace as a key: nothing to ask
        own = typing or (not i.cart_keys and self.takes_backspace())
        if own != self._bksp_own:
            self._bksp_own = own
            _ui_draw.hint_text(own)
        if typing != self._typing_told:
            self._typing_told = typing
            _ui_draw.hint_typing(typing)

    # -- whose sound is heard ------------------------------------------------------

    def heard(self):
        """Whether the front run is heard: always, but for the run an Editor
        holds behind it until Play shows it (on a handheld while the Editor
        is the stack's top, on the desk while the run has no window: started
        for it, stopped, or come back to it), and Editor Junior's live game
        docked in its frame while its window does not hold the keys."""
        ws = self.ws
        wm = ws.wm
        if wm.mode == "console":
            return wm.top_kind() != _EDITOR
        if wm.focus_key == _FRONT:
            return True
        wins = getattr(wm, "windows", None)
        if wins is not None:
            win = wins.get(_FRONT)
            if win is None:
                return False
            if win.docked is None:
                return True
        ed = ws.built("editor_app")
        return ed is None or not ed.junior

    def sound(self, again=False):
        """The front run's session given the mix or taken from it as `heard`
        says, on a change (a new run's session is one, and so is a held run
        given back) or `again`; a paused run is left to its pause, which
        holds the mix itself, and given the mix once the pause lets it go
        where it is heard and the pause had none to give back (it was held
        while unheard: Junior's game hidden with its Editor). A run that has
        ended is not heard: its session stays open for the Music editor's
        bank while the Editor holds its project, out of the mix, where the
        speaker's feeder would render it on the VM's core at every frame
        (native/moy_audio/moy_aud_out.c), and closes at home (`Run.close_audio`)."""
        ws = self.ws
        run = ws.run
        au = run.audio
        pl = run.player
        on = self.heard() and (pl.update is not None or pl.draw is not None)
        held = bool(getattr(pl, "paused_at", 0))
        m = self._sound
        if not again and m is not None and m[0] == on and m[1] is au and m[2] == held:
            return
        self._sound = (on, au, held)
        na = _audio_session.native()
        if na is None or au is None or not au.h:
            return
        if on:
            if not held and na.focused() != au.h:
                au.focus()
        elif na.focused() == au.h:
            na.focus(0)

    def apply(self, on):
        """Put the keyboard in text mode (`on`) or game mode: the table's flag
        the drivers read, and the board keyboard's mode. A turn to text
        spends the typed-key press, so the key that brought the surface up
        types nothing into it."""
        ws = self.ws
        i = ws.input
        if on:
            i.spend_key()
        i.text_mode = on
        kb = ws.keyboard
        if kb is not None:
            kb.set_game_mode(not on)

    def attach_keyboard(self):
        """The board's keyboard takes the mode in force as it is attached:
        the console boots on the home, no text surface, so on the T-Deck the
        raw matrix from the first frame, where Mic and a held direction
        read; the C3 itself boots in ASCII, where a bare Mic sends nothing."""
        kb = self.ws.keyboard
        if kb is not None:
            kb.set_game_mode(not self.ws.input.text_mode)

    # -- back ------------------------------------------------------------------

    def back(self, leave=None):
        """Back one level: a menu closes (the pause menu steps back), a
        fullscreen game pauses, else the holder steps (`step`) and, on its
        first page, is left (`leave`) -- on the desk only where `leave` says
        (a desk window is left by its X; B on Settings' rows leaves it), or
        where it stands in the screen of the window that opened it
        (`WindowedWM.hand_back`: the Editor a full-screen Projects opened)."""
        ws = self.ws
        if leave is None:
            leave = not ws.windowed_chrome
        ws.mark_dirty()
        ed = ws.built("editor_app")
        if ws.pause.open and not ws.sysmenu.open:
            ws.pause.back()
        elif ws.confirm.open:
            ws.confirm.cancel()
        elif ws.play_sheet.open:
            ws.play_sheet.cancel()
        elif ws.sysmenu.open:
            ws.sysmenu.close()
            ws.popover_touch()
        elif ws.about:
            ws.menu_ui.about.close()
        elif ed is not None and ed.junior_keys_back():
            pass                            # Editor Junior: the game gives the keys back
        elif ed is not None and ed.junior_full_back():
            pass                            # Junior's Play: straight back to Junior
        elif ws.plays_fullscreen() or ws.game_pauses():
            ws.system_key()
        else:
            kind = ws.wm.input_kind()
            s = ws.surface_of(kind)
            if s is not None and not self.step(s):
                if leave:
                    self.leave(kind)
                else:
                    ws.wm.hand_back(kind)   # a desk window handed a screen gives it back

    def typed_escape(self, i):
        """Esc on a text surface arrives as the byte 27, not `stop` (a board
        keyboard types it there, native/moy_input/moy_hid.c): a fresh one
        over a surface with a view of its own open -- a field's edit, a
        dialog, an app's declared back on offer (Notes' open note) -- or
        one whose Esc leaves it (`ESC_LEAVES`: the Editor's Code tab, whose
        back closes its find strip or popups first) is its
        back, as `stop` is elsewhere. True where it took it; a run in text
        mode with no view open keeps the byte (a script's prompt, a cart's
        `textmode()`, a game's `key()`), as the Terminal does."""
        if i.typed != 27 or not i.text_mode:
            return False
        ws = self.ws
        if ws.modal_layer() is not None or ws.sysmenu.open:
            return False
        s = self.holder()
        if s is None:
            return False
        if s.dismiss():
            return True                 # in text Esc dismisses, and never navigates
        if not (self.has_page(s) or s.back_offered() or (s.ESC_LEAVES and s.id != "desktop")):
            return False
        self.back()
        return True

    def takes_b(self, s):
        """Whether B on surface `s` is the host's back: a surface whose B
        is its back (`B_BACK`), one with a page open, or an app offering its
        declared back (Notes' open note, which a gamepad's B closes as Esc
        does: `back_offered`)."""
        return s.B_BACK or self.has_page(s) or bool(s.back_offered())

    def takes_stop(self, s):
        """Whether Esc (`stop`) is the host's back over surface `s`: a
        fullscreen game's (its pause), one with a page open, and every
        surface whose Esc leaves it (`ESC_LEAVES`: an app run as a cart's
        too, a game's not), and a desk
        window handed a screen, whose back gives it back
        (`WindowedWM.hands_back`)."""
        ws = self.ws
        return (s is None or s.ESC_LEAVES or self.has_page(s)
                or ws.plays_fullscreen() or ws.game_pauses()
                or ws.wm.hands_back(ws.wm.input_kind()))

    def step(self, s):
        """One step back inside surface `s`, never out of it: the toolkit's
        (a field's edit cancelled, a popover dismissed, a lent page left),
        else its own page step. False on its first page."""
        h = s.ui_host()
        if h is not None and _ui_draw.app_back(h.ctx, True):
            h.owed = True
            self.ws.mark_dirty()
            return True
        return bool(s.back())

    def has_page(self, s):
        """Whether surface `s` has a view of its own open that `step` steps
        out of (the desk window's back chevron shows then)."""
        h = s.ui_host()
        return bool((h is not None and _ui_draw.app_back(h.ctx, False)) or s.has_page())

    def leave(self, kind):
        """Leave surface `kind`, past its first page: what it holds is
        written (`leave_surface`), and it goes back to whoever opened it --
        Settings to what it was opened over, the task manager to its
        caller, the Editor home or to the app that opened it, an app that
        minimises on the desk to its chip."""
        ws = self.ws
        s = ws.layer_of(kind)
        if s is not None and s.leave():
            return                        # its own way back (`Layer.leave`)
        if kind == "menu":
            ws.spine.exit()
        elif kind == "desktop" or ws.app(kind) is not None:
            ws.leave_surface(kind)
            app = ws.app(kind)
            if app is not None and app.BACK_MINIMISES and ws.wm.minimise_kind(kind):
                return
            ws.spine.exit_to_caller()

    # -- paste -------------------------------------------------------------------

    def paste(self, text):
        """A paste from outside the console: its text on the console's
        clipboard (as much as it holds, MOY_APP_CLIP_MAX bytes), then the
        holder's to type whole (`Layer.paste`). True where the holder took
        it; False where the host presses the console's Paste (Ctrl+V) for
        a field, an editor or a popover's field to take from the
        clipboard."""
        ws = self.ws
        clip = getattr(ws, "clipboard", None)
        if clip is not None:
            clip.put_text(_clip_cut(text))
        if self._typing_popover() is not None or self._modal():
            return False
        s = self.holder()
        if s is None or not s.paste(text):
            return False
        ws.mark_dirty()
        return True

    # -- context -------------------------------------------------------------------

    def context(self, px, py):
        """A secondary press at (px, py) on the glass -- a mouse's right
        button, the simulator's, the browser page's, a BLE mouse's, or a
        finger's long press (`InputRouter._long_press`): the menu of what is
        under it, the one M or a gamepad's X opens (`Layer.context`); the
        surface ends a press held there untapped where its menu opened. On the desk the window under it takes
        focus first and is asked in its own coordinates (`context_at`),
        else the surface holding the keys. Its `context_menu` (the menu of what
        it focused) runs at the frame's tail, once the frame made the row
        under the press current. Nothing while a menu or a popover is over
        the surfaces. True where a surface took it."""
        ws = self.ws
        if ws.modal_layer() is not None or ws.sysmenu.open or ws.about \
                or ws.wm.popover_takes_keys():
            return False
        at = getattr(ws.wm, "context_at", None)
        if ws.windowed_chrome and at is not None:
            s = at(px, py)
        else:
            s = self.holder()
            s = s if s is not None and s.context(px, py) else None
        if s is None:
            return False
        if s is not True:
            ws.defer(s.context_menu, toast=False)
        ws.mark_dirty()
        return True

    def ball_click(self):
        """The trackball pressed where its roll is no step (`ball_steps`):
        the surface holding the keys takes it where it has a use for it
        (`Layer.ball_click`: the Code tab's tools at the caret). True
        where it did."""
        ws = self.ws
        if ws.windowed_chrome or ws.sysmenu.open:
            return False
        s = self.holder()
        return s is not None and bool(s.ball_click())

    def text_menu(self, act, has):
        """Cut, Copy and Paste hung at the pointer in the console's menu, as
        a phone's text offers them under a held finger: what a long press or
        a right click on a text editor opens once its document took the word
        there (the document's `take_word`). Each row the surface's `act(name)`, the
        page's action of that name, where `has(name)` says the page declares
        one. On a browser page Paste asks the page for the browser's
        clipboard first (`PageLink.paste`), which answers as a paste from
        outside does (`paste`), or with the console's own Paste where the
        browser gives it nothing. True where a row was offered."""
        rows = []
        page = self.ws.page
        for name, word in _TEXT_ROWS:
            if has(name):
                verb = page.paste if name == "paste" and page is not None else _TextVerb(act, name)
                rows.append(("item", word.upper(), verb, name, word))
        p = self.ws.pointer
        if not rows or p is None:
            return False
        self.ws.menu_ui.open_at(rows, (p.x, p.y))
        self._text_rows = self.ws.sysmenu.items
        return True

    def text_row(self, word):
        """Where the open text menu (`text_menu`) drew its row that reads
        `word`, (x, y, w, h) on the glass, or None: no text menu is open,
        it offers no such row, or it has not drawn."""
        m = self.ws.sysmenu
        host = self.ws.menu_ui.host
        if not m.open or m.items is not self._text_rows or host is None:
            return None
        return host.box(word)

    # -- tabs --------------------------------------------------------------------

    def tab_step(self, d, chord=False):
        """Q (`d` -1) or E (1) -- a desk keyboard's, the T-Deck's -- or a
        `chord` that types nothing: a pad's shoulder L or R, Ctrl+Tab or
        Ctrl+PgUp/PgDn. The tab before or after on the surface holding the
        keys, where no menu is over it and, for Q and E, it types no text.
        Its own tabs (`Layer.step_tab`: Editor Junior's rail), else, on the
        Editor, the Editor's (`EditorApp.step_tab`), but where Q and E are
        the tab's own keys (`OWN_QE`), which a chord never is. True where a
        tab stepped; False and the key keeps its meaning (the home's and an
        app page's tabs read Q, E and the shoulders themselves)."""
        ws = self.ws
        if ws.modal_layer() is not None or ws.sysmenu.open or ws.about \
                or ws.wm.popover_takes_keys() or (ws.input.text_mode and not chord):
            return False
        s = self.holder()
        if s is None:
            return False
        if s.step_tab(d):
            pass
        elif ws.wm.input_kind() == "menu" and (not s.OWN_QE or chord):
            ws.editor_app.step_tab(d)
        else:
            return False
        ws.mark_dirty()
        return True

    # -- the trackball ---------------------------------------------------------

    def ball_steps(self):
        """Whether the trackball is the W A S D of the surface that holds
        the keys: every popover and menu, About, and every fullscreen
        surface -- the home, the apps (a cart's page too), the Editor's tabs --
        but one whose `ball_steps` says otherwise: a running game, a canvas
        whose cursor it moves (the sprite tab and Paint until a popover
        opens, the map, the scene) and a caret, which takes it as arrows
        (`InputRouter.nav`). The desk's windows are pointed at."""
        ws = self.ws
        if ws.modal_layer() is not None or ws.about:
            return True
        if ws.windowed_chrome:
            return False
        if ws.bar_layer.focus is not None:
            return True
        s = self.holder()
        return s is None or bool(s.ball_steps())
