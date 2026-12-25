# Map (grep -n a name to jump there):
#   MusicLayout        the Music tab's content rect
#   _Music             what both Music pages' hosts share: the edits and the ask, the menus, the presses, the keys
#   _Music.edit        every edit of a sound, through a shared sound's once-only ask
#   _Music.open_menu   the slot menu, the step menu, the effects, the waves, the chords, as the shell's menu
#   _Music.play_here   Hear: the song from the slot's row, a sound alone the sound (the pages' Hear, Space, X, H)
#   _Music.play_from   the song from a row, its rows started by `tick_song`
#   _Music.press       a press on a part (the lanes, the chips, the head, the step's row, the strip, the lanes under)
#   _Music.music_keys  the keys both pages take: the grid's cursor, the slots, the lanes, the loop's handle
#   MusicEditorUI      the handheld Music tab: hosts its page, the keys, the preview
#   MusicEditorUI.set_view  Sounds, the Song's lanes or a slot's notes
#   MusicEditorUI.lift  the keys from the grid or the lanes to the buttons (B)
#   SoundPane          the desk's Music pane under the Song pane: hosts its page and the desk's half
#   SoundPane.keys     the desk's keys: the piano rows, the steps' insert, delete, copy and paste
"""The full Music editor's UI layer (docs/media/editor_2026-12/README.md,
#171): the MusicEditor over the cart's AudioBank on one screen -- the
song's lanes of slots over one note grid across its rows, a sound alone
in the same grid -- its keys, and the live preview (played on the same
audio session the running cart uses). On the handheld the Music tab is
the `uitree` page of `runtime/editors/editor_music.py` (Sounds, the
Song's lanes and a slot's notes: docs/design/tdeck_music_ux_2026-12.md),
which `MusicEditorUI` hosts; on a desk the Sound workspace is the Sounds list,
the Song pane (its lanes, `editor_parts.py`'s) and under it the Music
pane, the page of `runtime/editors/editor_sound.py`, which `SoundPane`
hosts. Both draw with `music_view.MusicView`.

One instance lives on Workstation (`ws.music_ui`), with a back-reference to
it for the cart's audio session and `save_sounds`. Going home lets it go
(`Workstation.release_editor`), its preview stopped and its microphone
released; a windowed tier keeps it, musicedit and music_preview as they
were. Ctrl+Z/Ctrl+Y walk the editor's undo."""

from editors_music import MusicEditor
from audio import MusicTrack, SFX, note_to_freq, CLIP_RATE
import ui_draw as _ui_draw
import layout_base as _layout_base
from layout_base import LayoutBase
import uitree_editor
import uitree_app
import view_host
import editor_music      # declared at import, never inside another page's handler
import editor_sound
import music_view
import note_grid
from music_view import (MusicView, sound_word, page_key, FLASH_MS, FX_WORDS, WAVE_WORDS, CHORDS,
                        chord_word, sound_wave, tempo_word)
import clip_record
import audio_session
from ticks import _ticks_ms, _ticks_add, _ticks_diff


def sound_name(bank, n):
    """Sound `n` as a list names it: its number from 1 and its name where
    it has one, else "Sound n"."""
    s = bank.sfx[n] if 0 <= n < len(bank.sfx) else None
    name = getattr(s, "name", None)
    return "%d %s" % (n + 1, name) if name else "Sound %d" % (n + 1)


class _Damage:
    def __init__(self, ws):
        self.ws = ws

    def all(self):
        self.ws.mark_dirty()


class _Surface:
    """What the page's host reads of the tab's surface: the console's
    pointer, whether it is held."""

    def __init__(self, ws):
        self.ws = ws

    def pointer(self):
        return self.ws.pointer


class MusicLayout(LayoutBase):
    """The Music tab's geometry: the content rect, which the handheld page
    (`editor_music.music_page`) fills."""


def is_clip(s):
    """Whether sound `s` is a clip (SPEC.md 8.4), a recording with no steps."""
    return s is not None and getattr(s, "clip", None) is not None


def clip_secs(s):
    """A clip's length as its count shows it."""
    return "%.1f s" % (len(s.pcm) / (2.0 * CLIP_RATE)) if s.pcm else "No recording"


class _ClipHost(clip_record.RecordHost):
    """The recorder's host half both Music pages share: a kept take becomes
    a new sound, or after Record again the current clip's take; a take heard
    on the session's sample voice; a clip drawn as its waveform. A host
    defines `clip_editor()` (the MusicEditor a take goes to) and `run`, and
    its page a `close` action."""

    again = False               # the recorder records over the current clip
    _heard = 0                  # the take playing on the sample voice, its clip handle
    _wave = (None, ())          # the clip drawn last: its pcm and its bars

    def take(self, again):
        """The recorder, for a new sound or (again) over the current clip."""
        self.again = again
        self.rec_open()

    def rec_kept(self, pcm):
        me = self.clip_editor()
        if me is None:
            return
        if me.recut_clip(pcm) if self.again else me.add_clip(pcm, "Recording"):
            self.rec_close()
            self.run("close")
            self.ws.mark_dirty()
        elif not self.again:
            self.rec_error = "This cart holds 8 recordings"

    def rec_hear(self, pcm):
        """Play a take that is not a sound yet on the session's sample voice
        (None: stop it)."""
        na = audio_session.native()
        au = self.ws.run.audio
        if na is None or au is None or not au.h:
            return
        if self._heard:
            try:
                na.sample_free(self._heard)
            except ValueError:
                pass
            self._heard = 0
        if pcm:
            au.focus()
            self._heard = na.sample_load(pcm, CLIP_RATE)
            na.sample_play(au.h, self._heard, 0)

    def rec_hearing(self):
        na = audio_session.native()
        au = self.ws.run.audio
        if not self._heard or na is None or au is None or not au.h:
            return False
        return bool(na.active(au.h) & 0x80)

    def rec_ink(self):
        th = self.ws.theme_colors
        return th.get("danger", th["value"]), th["border"]

    _rec_shown = None           # what `rec_frame` handed the page last

    def rec_frame(self):
        """A frame while the recorder shows: its take read, and what it
        shows handed to the page's `rec_sync` where it moved."""
        if self.rec_tick():
            self.ws.request_frame()
        r = self.recorder
        if r is not None:
            vals = (self.rec_vals(), self.rec_error or ("Up to 2 seconds" if not r.levels else ""))
            if vals != self._rec_shown:
                self._rec_shown = vals
                self.run("rec_sync", vals)

    def draw_clip(self, cv, s, x, y, w, h, gap):
        """Clip `s` as its waveform's bars across (x, y, w, h); a clip whose
        file is missing a flat line."""
        th = self.ws.theme_colors
        if not s.pcm:
            cv.rect(x, y + h // 2, w, 1, th["border"])
            return
        n = clip_record.BARS
        if self._wave[0] is not s.pcm:
            self._wave = (s.pcm, clip_record.waveform(s.pcm, n))
        clip_record.draw_bars(cv, x, y, w, h, self._wave[1], n, th["value"], th["border"], gap)


# The key codes the hosts read: arrows, Enter, Escape, Delete, F2.
_LEFT, _RIGHT, _UP, _DOWN = 0x110, 0x111, 0x112, 0x113
_F2 = 0x101 + 1
_PGUP, _PGDN = 0x114, 0x115
# The keyboard's piano rows on the desk (tracker style): a key -> semitones
# over the C of the cursor's octave, Z to M that octave, Q to U the next.
PIANO = {"z": 0, "s": 1, "x": 2, "d": 3, "c": 4, "v": 5, "g": 6, "b": 7, "h": 8, "n": 9, "j": 10,
         "m": 11, "q": 12, "2": 13, "w": 14, "3": 15, "e": 16, "r": 17, "5": 18, "t": 19, "6": 20,
         "y": 21, "7": 22, "u": 23}
_CTRL, _SHIFT, _ALT = 1, 2, 4
_ENTERS = (10, 13)
# the handheld's hints with the buttons holding the keys, and on the Song's lanes
_STEP_CELLS = ("wave", "vol", "fx")     # the step row's cells the keys walk on the handheld
_HINTS_CTRL = (("confirm", "Choose"), ("back", "Leave"), ("tabs", "Tab"))
_HINTS_PICK = (("confirm", "Pick"), ("move", "Slot"), ("back", "Tools"), ("tabs", "Tab"))
_HINTS_EDIT = (("confirm", "Edit"), ("move", "Slot"), ("back", "Tools"), ("tabs", "Tab"))
_NO_CHIPS = ("", [], "", 32, 0)


def _page_unit(fs):
    """The page's unit at font scale `fs`: 1 on the desk, else the font
    scale (a canvas's h= and a button's w= are multiplied by it)."""
    return 1 if _layout_base.metric_class() == _layout_base.DESK else fs
HOLD_MS = _ui_draw.LONG_PRESS_MS     # Enter or a finger held this long on a slot opens its menu (the home's long press)

# The slot menu's rows: (key, icon); their words are the host's (`_menu_rows`).
_MENU_SONG = ("copy", "paste", "copies", "row", "tempo", "rate", "rename", "delete")
_MENU_ALONE = ("into", "rate", "loop", "rename", "new", "record", "delsound")


class _MenuPick:
    """A slot menu's row: verb `k` of host `host`, as its pick runs it."""

    def __init__(self, host, k):
        self.host = host
        self.k = k

    def __call__(self):
        self.host.menu_pick(self.k)


def _picked(k):
    """The number a pick's key ends in ("fx3": 3), None where it ends in
    none."""
    i = len(k)
    while i and k[i - 1].isdigit():
        i -= 1
    return int(k[i:]) if i < len(k) else None


class _Music(_ClipHost):
    """What both Music pages' hosts share over the one MusicEditor: every
    edit through a shared sound's once-only ask, the slot menu, a press on
    each part, the keys, hearing the row or the sound. A host has `ws`,
    `mu` (the MusicEditorUI), `run`, `editor()` and a page whose popovers
    are named as `editor_music.py`'s."""

    _pending = None             # the edit a shared sound's ask holds until it is answered
    _swipe = None               # a press on the lanes or the chips: [its part, x, y, whether it turned]
    _again = None               # the part a second press on the slot picked went down on
    _vol_y = None               # a press on the Vol lane: its cells' top, while it is held
    _menu_at = None             # where on the glass the last menu hung (a menu picked from it hangs there)
    _typed = None               # (sound, step) a typed note went on, the sound's last: the next one grows it

    def edit(self, fn):
        """Do edit `fn` of the open sound, asking first where it is shared
        and its ask was never answered (once a sound)."""
        me = self.editor()
        if me is None:
            return
        if me.asks():
            self._pending = fn
            sid = me.slot_sound()
            n = me.uses(sid)
            self.run("ask_open", ("%s plays in %d slots" % (sound_word(me, sid), n), "All %d" % n))
            return
        fn()
        self.done()

    def asked(self, every):
        """The ask answered (`every`: All, else Just this one; None: let go)."""
        fn = self._pending
        self._pending = None
        me = self.editor()
        if every is not None and me is not None and fn is not None:
            me.answer(every)
            fn()
        self.done()

    def done(self):
        """After a verb: a copy made flashes on its slot and its Sounds row."""
        me = self.editor()
        if me is not None and me.copied is not None:
            self.view.flash = (me.copied, _ticks_add(_ticks_ms(), FLASH_MS))
            me.copied = None
        self.ws.mark_dirty()

    def hear(self):
        """Hear the slot's row (every lane's sound, each on its channel) or
        the sound alone; again, stop."""
        mu = self.mu
        me = self.editor()
        au = self.ws.run.audio
        if mu.music_preview is not None:
            mu._stop_music_preview()
            return
        if me is None or au is None:
            return
        au.focus()
        au.sound_stop()
        if me.in_song():
            for c in range(me.width()):
                sid = me.lane_sound(me.slot, c)
                if 0 <= sid < len(me.bank.sfx):
                    au.sfx(sid, 3 - c)
            mu.music_preview = ("row", me.slot)
        else:
            au.sfx(me.sfx_idx)
            mu.music_preview = ("sfx", me.sfx_idx)
        self.ws.mark_dirty()

    def play_song(self):
        """Play the song from its first row, looping; again, stop."""
        mu = self.mu
        me = self.editor()
        au = self.ws.run.audio
        if mu.music_preview is not None:
            mu._stop_music_preview()
            return
        if me is None or au is None:
            return
        au.focus()
        au.sound_stop()
        au.music(me.track_idx)
        mu.music_preview = ("song", me.track_idx)
        self.ws.mark_dirty()

    def play_from(self, row):
        """Play the song from row `row` on, looping as it does; again,
        stop. The rows are started here, each as long as it lasts
        (`tick_song`), since the session's song plays from its first."""
        mu = self.mu
        me = self.editor()
        au = self.ws.run.audio
        if mu.music_preview is not None:
            mu._stop_music_preview()
            return
        if me is None or au is None or not me.slot_count():
            return
        au.focus()
        au.sound_stop()
        mu._seq_row(me, au, row, _ticks_ms())
        self.ws.mark_dirty()

    def play_here(self):
        """Hear, the editor's own play (the Music page's Hear button on
        every tier; Space on the desk, X or H on the handheld): the song
        from the slot's row in a song, a sound alone the sound; again,
        stop. The bar's Play runs the game."""
        me = self.editor()
        if me is not None and me.in_song() and self.mu.music_preview is None:
            self.play_from(me.slot)
        else:
            self.hear()

    def type_note(self, me, semis):
        """A piano key's note, `semis` over the C of the cursor's octave, on
        the cursor's step (heard), the cursor on to the next step; typed
        again on the sound's last step, it grows the sound by one."""
        g = self.view.grid
        p = min(me.PITCH_MAX, 12 * (g.pitch(me) // 12) + semis)

        def put():
            k = me.step
            if self._typed == (me.sfx_idx, k) and k == me.step_count() - 1 and k + 1 < me.STEPS_MAX:
                k += 1
            g.place(me, p, at=k)
            me.mark = None
            if k + 1 < me.step_count():
                me.select_step(k + 1)
                self._typed = None
            else:
                self._typed = (me.sfx_idx, k)
        self.edit(put)

    # -- the slot menu, the value, the name ---------------------------------------------

    def _menu_rows(self, me, note=False):
        """The slot menu's rows (a sound alone: the sound's), each its key,
        its words and its icon, with Steps (the step menu) where the slot
        has steps; `note`: opened on the grid's step, the step menu."""
        if note and not self._empty(me) and not self._clip_open(me):
            return self._step_rows(me, True)
        rows = self._verb_rows(me)
        if not self._empty(me) and not self._clip_open(me):
            at = next((i for i, r in enumerate(rows) if r["icon"] == "trash"), len(rows))
            rows.insert(at, dict(k="steps", label="Steps", icon="music"))
        return rows

    def _step_rows(self, me, note=False):
        """The step menu: insert a step, copy and paste a run of steps, the
        step's effect and chord, every step's wave, delete the run; `note`
        (opened on the grid) Delete note where the step has one."""
        a, b = me.run()
        n = b - a + 1
        st = me.cur_step()
        f = st[3] if st is not None and len(st) > 3 else 0
        lo, hi = me.chord()
        c = me.steps_copied()
        rows = [dict(k="ins", label="Insert a step", icon="plus"),
                dict(k="cps", label="Copy %d steps" % n if n > 1 else "Copy step", icon="copy")]
        if c:
            rows.append(dict(k="pss", label="Paste %d steps" % c if c > 1 else "Paste step", icon="paste"))
        rows += [dict(k="fx", label="Effect: " + FX_WORDS[f], icon="sliders"),
                 dict(k="chord", label="Chord: " + chord_word(lo, hi), icon="music"),
                 dict(k="waves", label="Sound's wave", icon="sliders"),
                 dict(k="dels", label="Delete %d steps" % n if n > 1 else "Delete step", icon="trash")]
        if note and st is not None and st[0] >= 0:
            rows.append(dict(k="note", label="Delete note", icon="trash"))
        return rows

    def _pick_rows(self, prefix, words, on):
        """A menu of one pick among `words`: key `prefix` and its index, the
        one now (`on`) checked."""
        return [dict(k="%s%d" % (prefix, i), label=w, icon="check" if i == on else "")
                for i, w in enumerate(words)]

    def _verb_rows(self, me):
        if me.in_song():
            m = len(me.selected())
            t = me.cur_track()
            s = me.cur_sfx()
            words = {"copy": "Copy %d slots" % m if m > 1 else "Copy",
                     "paste": "Paste", "copies": "Make %d copies" % m if m > 1 else "Make a copy",
                     "delete": "Delete %d slots" % m if m > 1 else "Delete",
                     "row": "Add a row", "tempo": "Tempo " + tempo_word(t.speed),
                     "rate": "Rate %d" % int(s.speed) if s is not None else "Rate",
                     "rename": "Rename"}
            icons = {"copy": "copy", "paste": "paste", "copies": "dup", "delete": "trash",
                     "row": "plus", "tempo": "sliders", "rate": "sliders", "rename": "pencil"}
            keys = [k for k in _MENU_SONG if k not in ("rate", "rename") or me.slot_sound() >= 0]
            if me.slot_sound() < 0:
                # a silent slot: the sounds it can play first
                for n in range(len(me.bank.sfx)):
                    k = "s%d" % n
                    keys.insert(n, k)
                    words[k] = "%d  %s" % (n + 1, sound_word(me, n))
                    icons[k] = "music"
        else:
            s = me.cur_sfx()
            words = {"into": "Into a slot", "rate": "Rate %d" % int(s.speed) if s is not None else "Rate",
                     "loop": "Loop off" if s is not None and s.loop else "Loop", "rename": "Rename",
                     "new": "New sound", "record": "Record", "delsound": "Delete sound"}
            icons = {"into": "plus", "rate": "sliders", "loop": "loop", "rename": "pencil",
                     "new": "new", "record": "mic", "delsound": "trash"}
            keys = [k for k in _MENU_ALONE if (k != "record" or clip_record.can_record())
                    and (k not in ("rate", "loop") or not is_clip(s))]
        return [dict(k=k, label=words[k], icon=icons[k]) for k in keys]

    def open_menu(self, at=None, note=False, which="slot"):
        """A menu as the shell's (`menu_ui.open_at`), hung at `at` on the
        glass: the pointer's where a press opened it, else the slot's
        (`_anchor`). `which`: "slot" the slot menu (a sound alone: the
        sound's; `note`: opened on the grid's step, the step menu), "steps"
        the step menu, "fx" the eight effects, "waves" the eight waves for
        the whole sound, "chord" the chord presets and Fine. Its deletes
        stand set apart under a rule, as every menu's verb that destroys
        does."""
        me = self.editor()
        if me is None:
            return
        st = me.cur_step()
        if which == "fx":
            got = self._pick_rows("fx", FX_WORDS, st[3] if st is not None and len(st) > 3 else 0)
        elif which == "waves":
            got = self._pick_rows("w", WAVE_WORDS, sound_wave(me.cur_sfx()))
        elif which == "chord":
            on = me.chord()
            got = self._pick_rows("c", [c[0] for c in CHORDS],
                                  next((i for i, c in enumerate(CHORDS) if c[1:] == on), -1))
            got.append(dict(k="fine", label="Fine: %+d %+d" % on if on != (0, 0) else "Fine", icon="sliders"))
        elif which == "steps":
            got = self._step_rows(me)
        elif which == "pick":
            got = self._pick_menu(me)
        else:
            got = self._menu_rows(me, note)
        rows = []
        for r in got:
            if r["icon"] == "trash" and ("sep",) not in rows:
                rows.append(("sep",))
            rows.append(("item", r["label"].upper(), _MenuPick(self, r["k"]), r["icon"], r["label"]))
        at = at if at is not None else self._anchor(me)
        self._menu_at = at
        self.ws.menu_ui.open_at(rows, at)
        self.ws.mark_dirty()

    def _pointer_at(self):
        """Where the pointer is on the glass."""
        p = self.ws.pointer
        return (p.x, p.y)

    def _glass(self, x, y):
        """Point (x, y) of the console's surface on the glass: in a desk
        window, its content's origin on."""
        ws = self.ws
        win = ws.wm.windows.get("menu") if ws.windowed_chrome else None
        if win is None:
            return (x, y)
        c = win.content_rect()
        return (x + c[0], y + c[1])

    def _slot_on(self, page, rows, me):
        """Under the slot picked (a sound alone: its chip) on the glass, as
        `page` laid the lanes' or the chips' rows out last (`rows`: their
        canvas's name, "slots" or "chips"), else None."""
        want = ("slot", (me.slot, me.lane)) if me.in_song() else ("sound", me.sfx_idx)
        base = "lanes:" if rows in ("slots", "lanes") else "chips:"
        for key, hs in self.view.hits.items():
            if not key.startswith(base):
                continue
            for hx, hy, hw, hh, verb, arg in hs:
                if (verb, arg) == want:
                    r = page.rect_of("%s/%s" % (key[len(base):], rows)) if page is not None else None
                    if r is not None:
                        return self._glass(r[0] + hx + hw // 2, r[1] + hy + hh)
        return None

    def menu_pick(self, k):
        me = self.editor()
        if me is None:
            return
        n = _picked(k)
        if k.startswith("s") and n is not None:
            me.assign(n)
        elif k.startswith("fx") and n is not None:
            self.edit(lambda: me.set_fx(n))
        elif k.startswith("w") and n is not None:
            self.edit(lambda: me.set_waves(n))
        elif k.startswith("c") and n is not None:
            self.edit(lambda: me.set_chord(CHORDS[n][1], CHORDS[n][2]))
        elif k == "fine":
            lo, hi = me.chord()
            self.run("chord_open", (lo, hi, self._pop_at(self._menu_at)))
        elif k in ("steps", "fx", "waves", "chord"):
            self.open_menu(self._menu_at, which=k)
            return
        elif k == "ins":
            self.edit(me.insert_step)
        elif k == "dels":
            self.edit(me.delete_steps)
        elif k == "cps":
            me.copy_steps()
        elif k == "pss":
            self.edit(me.paste_steps)
        elif k == "note":
            self.edit(lambda: self.view.grid.drop(me))
        elif k == "copy":
            me.copy_slots()
        elif k == "paste":
            me.paste_slots()
        elif k == "copies":
            me.make_copies()
        elif k == "delete":
            me.delete_slots()
        elif k == "row":
            me.add_row()
        elif k == "tempo":
            self.run("tempo_open", self._tempo_vals(me) + (self._pop_at(self._menu_at),))
        elif k == "rate":
            self.edit(lambda: self._open_rate(me))
        elif k == "rename":
            self.run("rename_open", (getattr(me.cur_sfx(), "name", None) or "", self._pop_at(self._menu_at)))
        elif k == "into":
            me.into_slot()
        elif k == "loop":
            self.edit(me.loop_sound)
        elif k == "new":
            self.new_sound()
        elif k == "delsound":
            self.delete_sound()
        elif k == "record":
            self.take(False)
            self.run("rec_open", self._pop_at(self._menu_at))
        self.done()

    def _open_rate(self, me):
        self.run("value_open", ("Rate, steps a second", int(me.cur_sfx().speed), self._pop_at(self._menu_at)))

    def set_chord(self, lo, hi):
        """The chord popover's sliders moved: the step's two voices."""
        me = self.editor()
        if me is not None:
            self.edit(lambda: me.set_chord(lo, hi))

    def _pop_at(self, at):
        """A popover's anchor on the page, "X Y 0 0", from point `at` on the
        glass (the menu it was picked from hung there; None: the slot's)."""
        me = self.editor()
        if at is None:
            at = self._anchor(me) if me is not None else (0, 0)
        x, y = self._page_xy(at[0], at[1])
        return "%d %d 0 0" % (x, y)

    def _page_xy(self, x, y):
        """Point (x, y) on the glass in the page's coordinates."""
        ws = self.ws
        win = ws.wm.windows.get("menu") if ws.windowed_chrome else None
        if win is not None:
            c = win.content_rect()
            x, y = x - c[0], y - c[1]
        return x, y

    def set_value(self, v):
        """The value popover's slider moved: the sound's Rate."""
        me = self.editor()
        if me is None:
            return
        me.set_rate(v)
        self.done()

    @staticmethod
    def _tempo_vals(me):
        """The Tempo popover's: the song's Tempo as the Song head words it,
        and whether slower and faster change it (`MusicEditor.tempo_nudged`)."""
        return (tempo_word(me.cur_track().speed), me.tempo_nudged(-1) is not None,
                me.tempo_nudged(1) is not None)

    def nudge_tempo(self, d):
        """The Tempo popover's slower (`d` < 0) or faster: the step the Song
        head's and T's take (`MusicEditor.nudge_tempo`)."""
        me = self.editor()
        if me is None or me.cur_track() is None:
            return
        me.nudge_tempo(d)
        self.run("tempo_sync", self._tempo_vals(me))
        self.done()

    def set_name(self, text):
        me = self.editor()
        if me is not None:
            me.set_name(text)
        self.ws.mark_dirty()

    def delete_sound(self, sure=False):
        """Delete sound: the open sound emptied and its slots silent
        (`MusicEditor.delete_sound`), asked first where a song plays it;
        `sure`: that ask answered Delete."""
        me = self.editor()
        if me is None:
            return
        n = me.plays(me.sfx_idx)
        if n and not sure:
            self.run("del_open", ("Delete %s?" % sound_word(me, me.sfx_idx),
                                  "Used in %d places" % n if n > 1 else "Used in 1 place",
                                  self._pop_at(self._menu_at)))
            return
        me.delete_sound()
        self.done()

    def new_sound(self):
        """A new sound at the end of the bank, alone."""
        me = self.editor()
        if me is not None:
            me.select_sfx(len(me.bank.sfx) - me.sfx_idx)
            me.pick_sound(len(me.bank.sfx) - 1)
            self.ws.mark_dirty()

    def clip_editor(self):
        return self.editor()

    # -- the presses -------------------------------------------------------------------

    def press(self, part, kind, x, y, extend=False):
        """A press on a part's canvas, in its coordinates: what it lands on
        (`MusicView.hit`). A second press on the slot picked opens the slot
        menu where it lets go, and a "menu" press (a right click, a long
        press: `Layer.context`) opens the menu of the slot under it; a
        vertical swipe on the lanes or the chips turns their page
        (`_paged`); `extend` (Shift held, or a drag across a lane) runs the
        selection to the slot."""
        me = self.editor()
        if me is None:
            return
        view = self.view
        verb, arg = view.hit(part, x, y)
        if kind == "menu":
            self._swipe = self._again = None    # the press it ends is no tap and no swipe
            if verb == "slot":
                if arg != (me.slot, me.lane):
                    me.select_slot(arg[0], arg[1])
                self.open_menu(self._pointer_at())
                self.done()
            return
        if kind != "down" and self._paged(part, kind, x, y):
            return
        if kind == "up" and self._again == part:
            self._again = None
            self.open_menu(self._pointer_at())  # a second tap on the slot picked, let go
            return
        if kind == "drag" and verb == "slot" and arg[1] == me.lane and arg[0] != me.slot:
            me.select_slot(arg[0], arg[1], extend=True)
            self.ws.mark_dirty()
            return
        if kind == "down" and (part.startswith("lanes:") or part.startswith("chips:")):
            self._swipe = [part, x, y, False]
        if kind != "down" and self._vol_y is not None:
            # a press on the Vol lane, dragged: the volume under the pointer, step by step
            got = view.hit_box(part, x, self._vol_y) if kind == "drag" else None
            if kind == "up":
                self._vol_y = None
            elif got is not None and got[0] == "vol_at" and self._pending is None:
                self._vol_at(me, got[1], got[2], y)
            return
        if kind != "down" or verb is None:
            return
        if verb == "slot":
            r, c = arg
            if me.in_song() and (r, c) == (me.slot, me.lane) and not extend:
                self._again = part              # its menu opens where it lets go without a swipe
                return
            me.select_slot(r, c, extend=extend)
        elif verb == "sound":
            me.pick_sound(arg)
        elif verb == "add_row":
            me.add_row()
        elif verb == "hear":
            self.play_here()
        elif verb == "copy":
            me.make_copy()
        elif verb == "into":
            me.into_slot()
        elif verb == "rate":
            s = me.cur_sfx()
            self.edit(lambda: me.set_rate(s.speed + arg))
        elif verb == "wave":
            self.edit(lambda: me.set_wave(arg))
        elif verb == "wave+":
            self.edit(lambda: me.cycle_wave(1))
        elif verb == "vol":
            self.edit(lambda: me.nudge_vol(arg))
        elif verb == "vol+":
            self.edit(lambda: me.cycle_vol(1))
        elif verb in ("fx_menu", "chord_menu", "waves"):
            # the effects, the chords or the sound's waves, at the pointer on the control
            self.open_menu(self._pointer_at(), which=verb.split("_")[0])
        elif verb == "row":
            me.select_slot(arg, me.lane)
        elif verb == "loop_handle":
            view.loop_focus = True
        elif verb == "loop_at":
            g = view.grid
            c = (x - g.at[0]) // g.at[2] if g.at is not None else -1
            if 0 <= c < len(g.cols):
                k = g.cols[c][1]
                self.edit(lambda: me.set_loop_start(k))
        elif verb == "vol_at":
            box = view.hit_box(part, x, y)[2]
            self._vol_y = box[1]
            self._vol_at(me, arg, box, y)
        elif verb == "fx_at":
            r, k = arg[0], arg[1]
            if r >= 0 and r != me.slot:
                me.select_slot(r, me.lane)
            me.select_step(k)
            self.open_menu(self._pointer_at(), which="fx")
        self.done()

    def _vol_at(self, me, arg, box, y):
        """A press at height `y` on a Vol lane cell (`arg`: its slot, its
        step, its bar's foot and height in the cell `box`): that step
        picked and its volume the bar's height there, 0 at the foot to 7
        at the top."""
        r, k, foot, tall = arg
        if r >= 0 and r != me.slot:
            me.select_slot(r, me.lane)
        me.select_step(k)
        v = max(0, min(7, ((box[1] + foot - y) * 7 + tall // 2) // max(1, tall)))
        self.edit(lambda: me.set_vol(v))

    def context(self, x, y):
        """A secondary press on the page, in its coordinates: the canvas's
        under it (`press`'s "menu": the slot's menu), else nothing."""
        self._sync()
        return self._page().context(x, y)

    def _paged(self, part, kind, x, y):
        """A press's drag and release on the lanes or the chips: a
        mostly-vertical swipe turns the page (`turn`) once a press. True
        where the swipe took it."""
        u = self.view.unit
        w = self._swipe
        if w is None or w[0] != part:
            return False
        if kind == "up":
            self._swipe = None
            return w[3]
        dy = y - w[2]
        if not w[3] and abs(dy) > 16 * u and abs(dy) > abs(x - w[1]):
            w[3] = True
            self._again = None
            self.turn(part[:5], 1 if dy < 0 else -1)
        return w[3]

    def turn(self, part, d):
        """The lanes' (or the chips') page `d` on, the slot going with it to
        its place on that page (a sound alone: the sound): the pages follow
        the slot and the grid with it, so the song and its notes stay in step."""
        me = self.editor()
        k = self.view.per_page.get(part, 1)
        if me is None:
            return
        if me.in_song():
            n = me.slot_count()
            if n:
                me.select_slot(max(0, min(n - 1, me.slot + d * k)), me.lane)
        else:
            me.pick_sound(max(0, min(len(me.bank.sfx) - 1, me.sfx_idx + d * k)))
        self.ws.mark_dirty()

    def grid_pointer(self, kind, row, x, y):
        """A press on row `row` of the note grid's table, in that row's
        coordinates: the grid's, its edits through `edit`; a "menu" press
        (a right click, a long press) picks the step under it and opens the
        slot menu there, with Delete note where the step has one; a press
        on a silent slot's span opens its menu there, the sounds it can
        play first, as Enter does; a press with Shift held marks the run of
        steps from the cursor's to the one under it."""
        me = self.editor()
        if me is None:
            return
        g = self.view.grid
        if kind == "down":
            if (getattr(self.ws.input, "mods", 0) or 0) & _SHIFT and not self._empty(me):
                # Shift held: the run of steps marked from the cursor's to the one pressed
                sid, k = me.sfx_idx, me.step
                if g.pick(me, row, x, y) and me.sfx_idx == sid:
                    if me.mark is None or me.mark[0] != sid:
                        me.mark = (sid, k)
                    self.done()
                return
            me.mark = None
        if kind == "menu":
            a, b = me.run()
            sid, at = me.sfx_idx, me.step
            if g.pick(me, row, x, y):
                if me.sfx_idx != sid or not a <= me.step <= b:
                    me.mark = None              # off the run marked: the step alone
                else:
                    me.step = at                # on it: the run stays as it was
                self.open_menu(self._pointer_at(), note=True)
                self.done()
        elif g.pointer(me, kind, row, x, y, self.edit):
            if kind == "down" and self._empty(me):
                self.open_menu(self._pointer_at())
            self.done()

    def draw_grid_row(self, cv, i, x, y, w, h):
        me = self.editor()
        if me is not None and not self._empty(me):
            g = self.view.grid
            g.draw_row(cv, self.ws.theme_colors, me, i, x, y, w, h,
                       cursor=(not self._touch() or g.picked(me)) and not self.view.loop_focus)

    def draw_wave(self, cv, x, y, w, h):
        """The clip's waveform in the grid's room."""
        me = self.editor()
        s = me.cur_sfx() if me is not None else None
        if is_clip(s):
            u = max(1, getattr(cv, "font_scale", 1))
            self.draw_clip(cv, s, x + 4 * u, y + 4 * u, w - 8 * u, h - 8 * u, u)

    @staticmethod
    def _touch():
        return _ui_draw.input_kind() == "touch"

    @staticmethod
    def _empty(me):
        """Whether the picked slot is silent: nothing to edit until it has a sound."""
        return me.in_song() and me.slot_sound() < 0

    def _clip_open(self, me):
        s = me.cur_sfx()
        return is_clip(s) and not self._empty(me)

    def act(self, verb):
        """A clip's tools: "hear", "loop", "again", "rename"."""
        me = self.editor()
        if me is None:
            return
        if verb == "hear":
            self.hear()
        elif verb == "loop":
            self.edit(me.loop_sound)
        elif verb == "again":
            if clip_record.can_record() and is_clip(me.cur_sfx()):
                self.mu._stop()
                self.take(True)
                self.run("rec_open", self._pop_at(self._here()))
        elif verb == "rename":
            self.run("rename_open", (getattr(me.cur_sfx(), "name", None) or "", self._pop_at(self._here())))
        self.ws.mark_dirty()

    def _here(self):
        """Where a popover a control opened hangs: the pointer, where it
        shows, else the slot's (None)."""
        p = self.ws.pointer
        return (p.x, p.y) if p.visible else None

    # -- the keys ------------------------------------------------------------------------

    def music_keys(self, code, ch, n=1, shift=False):
        """A key both pages take, by its code (an arrow's, Enter's) or the
        letter it types (`ch`, lower case): on the grid the arrows move its
        cursor (left and right the step, up and down the note, Shift an
        octave; Shift with left and right marks a run of steps) and Enter
        puts the step's note there or takes it off; A and
        D the slot before and after (a sound alone: the sound), W and S the
        lane above and below (a sound alone: W its loop's handle); on the
        loop's handle left and right move its start, Enter turns the loop
        off and K lets it go. True where one acted."""
        me = self.editor()
        if me is None:
            return False
        view = self.view
        g = view.grid
        if view.loop_focus:
            s = me.cur_sfx()
            if s is None or not s.loop or me.in_song():
                view.loop_focus = False
            elif code in (_LEFT, _RIGHT):
                d = -n if code == _LEFT else n
                self.edit(lambda: me.set_loop_start(max(0, getattr(s, "loop_start", 0) + d)))
            elif code in _ENTERS:
                self.edit(me.loop_sound)
                view.loop_focus = False
            elif ch in ("k", "w", "s") or code == 27:
                view.loop_focus = False
            else:
                return False
            self.done()
            return True
        if code in (_UP, _DOWN):
            g.move(me, (12 if shift else 1) * (n if code == _UP else -n))
        elif code in (_LEFT, _RIGHT) and shift and not self._empty(me) and not self._clip_open(me):
            me.mark_steps(-n if code == _LEFT else n)       # the run of steps grown
        elif code in (_LEFT, _RIGHT):
            d = -n if code == _LEFT else n
            me.mark = None
            if me.in_song() and not self._empty(me):
                k = me.step + d
                if k < 0 and me.slot > 0 and g.spans and len(g.spans) > 1:
                    me.select_slot(me.slot - 1, me.lane)
                    me.select_step(max(0, me.step_count() - 1))
                elif k >= me.step_count() and me.slot + 1 < me.slot_count() and len(g.spans) > 1:
                    me.select_slot(me.slot + 1, me.lane)
                else:
                    me.select_step(k)
            else:
                me.select_step(me.step + d)
        elif code in _ENTERS:
            if self._empty(me):
                self.open_menu()                # a silent slot: the sounds it can play
                return True
            if self._clip_open(me):
                return False
            self.edit(lambda: g.toggle(me))
        elif ch in ("a", "d"):
            d = -1 if ch == "a" else 1
            if me.in_song():
                me.select_slot(me.slot + d, me.lane)
            else:
                me.pick_sound(max(0, min(len(me.bank.sfx) - 1, me.sfx_idx + d)))
        elif ch in ("w", "s"):
            if me.in_song():
                me.select_slot(me.slot, me.lane + (-1 if ch == "w" else 1))
            elif ch == "w" and me.cur_sfx() is not None and me.cur_sfx().loop:
                view.loop_focus = True
            else:
                return False
        else:
            return False
        self.ws.mark_dirty()
        return True


class MusicEditorUI(_Music):
    """The music editor's UI: the host of the handheld page, the keys and
    the preview. One instance lives on Workstation (`self.music_ui`), built
    at its first use and let go as the Editor is left
    (`Workstation.release_editor`); `ws.music_ui.build()` is called lazily
    from `set_menu_view("music")` the first time a cart's music editor is
    opened."""

    hh = "sounds"               # the handheld's view: "sounds", "song" (its lanes) or "notes" (a slot's)
    ctrl = False                # the head's and the slot bar's buttons hold the keys, not the grid or the lanes
    _hh_shown = None            # what `_sync` handed `hh_sync` last

    def __init__(self, ws, names):
        self.ws = ws
        self.mu = self
        self._NAMES = names
        self.musicedit = None         # MusicEditor while menu_view == "music"
        self.music_preview = None     # ("sfx", n) | ("row", r) | ("song", t) | None (preview)
        self.page = None              # the handheld page's engine (editor_music.py), made at its first use
        self._host = _ui_draw.kept_host(ws.kept_hosts, "editor_music", "editor_music",
                                        _Surface(ws))
        self._shown = None            # what `_sync` wrote last
        self._sound = None            # the desk's Music pane, made at its first use
        self.view = MusicView(ws, self.hear_note)
        self._grid_wh = None          # the grid's table size its rows were made for
        self._parts = {}              # a part -> (what its sig was made from, its rows)
        sc = ws.sys_canvas
        self.layout = MusicLayout(sc.w, sc.h, getattr(sc, "font_scale", 1))

    @property
    def sound(self):
        """The desk Editor's Music pane (`SoundPane`)."""
        if self._sound is None:
            self._sound = SoundPane(self)
        return self._sound

    def editor(self):
        return self.musicedit

    def _page(self):
        """The page's engine, made and opened at its first use."""
        if self.page is None:
            self.page = uitree_editor.page(editor_music.music_page, self._host,
                                           _Damage(self.ws))
            self.page.env = self            # what its handlers reach (`uitree_app.env()`)
            self.page.band = False          # the keys are the host's: no hints band
            ws = self.ws                    # a canvas holds its press while the pointer is down
            self.page.pointer_down = lambda: bool(ws.pointer.down)
            self.page.open(hook="none")
        return self.page

    @property
    def s(self):
        """The page's state."""
        self._page()._bind()
        return editor_music.s

    def run(self, name, *args):
        """Run the page's action or hook `name` now."""
        pg = self._page()
        pg._bind()
        pg.run_action(pg.actions[name], args, "host")

    def popped(self):
        """Whether a popover is open."""
        return self.page is not None and self.s.asking != "none"

    def _anchor(self, me):
        """Where the slot menu the keys open hangs: under the slot's chip
        (a sound alone: the sound's), else at the page's top."""
        lay = self.layout
        if self.hh == "song":
            return self._slot_on(self.page, "lanes", me) or self._glass(lay.cx + 12, lay.cy + 12)
        return self._slot_on(self.page, "chips", me) or self._glass(lay.cx + 12, lay.cy + 12)

    def pointer(self, px, py, click):
        """A pointer sample on the tab (the layer's, after the bar's): the
        page's."""
        self._sync()
        self._page().point(px, py, click)

    def relayout(self, w, h, fs, cs=None):
        """Rebuild the responsive geometry (#39 step 3) -- called by ws.relayout on
        a font-scale change."""
        self.layout = MusicLayout(w, h, fs, chrome_scale=cs)

    def build(self):
        """Build the MusicEditor over the open cart's live AudioBank (#50): the
        SAME bank the running cart plays through, so an edit is heard immediately
        by the preview AND by the cart on resume. The bank is the run's audio
        session's (ws.run.audio.bank); SFX/MusicTrack are injected as
        factories so the editor core stays import-free. It opens on the
        song's first slot, or where no slot plays a sound and the bank has
        some, on its first sound alone. Called from
        Text.set_menu_view("music")."""
        ws = self.ws
        if self.musicedit is None and ws.run.audio is not None:
            bank = ws.run.audio.bank
            me = self.musicedit = MusicEditor(bank, sfx_factory=SFX, track_factory=MusicTrack)
            if me.slot_count() and (not bank.sfx or any(
                    me.first_slot(n) is not None for n in range(len(bank.sfx)))):
                me.select_slot(0, 0)
            elif bank.sfx:
                me.pick_sound(0)
            self.hh = "song" if me.in_song() else "sounds"
            self.ctrl = False

    def release_mic(self):
        """A take in progress lets the microphone go (the Editor closed)."""
        self.rec_close()
        if self._sound is not None:
            self._sound.rec_close()

    def reset(self):
        """Drop the active editor + preview flag -- called from Workstation.open()
        (switching carts)."""
        self.musicedit = None
        self.hh = "sounds"
        self.ctrl = False
        self.music_preview = None
        self._pending = None
        if self.page is not None and self.s.asking != "none":
            self.run("close")
        self.view.reset()
        self._parts = {}
        if self._sound is not None:
            self._sound.reset()

    # -- the page's state ------------------------------------------------------------

    def _part(self, key, made):
        """A part's canvas's sig (the state its draw reads), made again
        where `made` moved."""
        got = self._parts.get(key)
        if got is not None and got[0] == made:
            return got[1]
        sig = str(made)
        self._parts[key] = (made, sig)
        return sig

    def _hints(self, me):
        """The hint strip's rows: the buttons', the lanes', a slot's grid's,
        a sound alone's, the loop's. The tab keys keep the strip's end, and
        where the rows run into them Tools goes first. Hear is the head's
        button."""
        if self.ctrl:
            items = _HINTS_CTRL
        elif self.view.loop_focus:
            items = (("change", "Start"), ("confirm", "Loop off"), ("back", "Back"))
        elif self.hh == "song":
            items = _HINTS_PICK if me.slot_sound() < 0 else _HINTS_EDIT
        elif self.hh == "notes":
            items = (("confirm", "Note"), ("change", "Slot"), ("back", "Song"), ("tabs", "Tab"))
        else:
            items = (("confirm", "Note"), ("change", "Sound"), ("back", "Tools"), ("tabs", "Tab"))
        got = self._parts.get("hints")
        if got is None or got[0] is not items:
            got = (items, [dict(k=str(i), keys=k, words=wd, tail=k == "tabs", spare=wd == "Tools")
                           for i, (k, wd) in enumerate(items)])
            self._parts["hints"] = got
        return got[1]

    def _sync(self):
        """The core's state the page shows, handed to its `sync` hook where
        it moved."""
        me = self.musicedit
        fs = max(1, getattr(self.ws.sys_canvas, "font_scale", 1))
        # the canvases' h= in the page's unit, which the engine multiplies by
        pu = fs // _page_unit(fs)
        step_h = _ui_draw.TAP_CTL + 4 if _ui_draw.tap_floor() else 24 * pu
        if me is None:
            vals = (True, False, False, False, False, False, "", _NO_CHIPS, 36 * pu, "", step_h, [], "", 12,
                    [], "", 0)
        else:
            self._follow(me)
            th = self.ws.theme_colors
            s = me.cur_sfx()
            clip = self._clip_open(me)
            self.view.flashing(_ticks_ms())     # a copy's flash runs out
            chips = self._chips(me, fs, th)
            st = me.cur_step()
            ring = self._cell if self.ctrl and self.page._focus_key() == "step_row" else -1
            step = self._part("step", (me.bank.rev, me.view, me.sfx_idx, me.step, me.lane, me.slot,
                                       me.track_idx, tuple(st) if st is not None else None,
                                       th.get("surface_light", False), ring))
            if clip or self._empty(me):
                grid, grid_at, rh = [], "", 12
                self._grid_wh = None
            else:
                grid, grid_at, rh = self._grid_rows(me)
            hints = self._hints(me)
            vals = (False, self._empty(me), clip, clip_record.can_record(), self.music_preview is not None,
                    bool(s is not None and s.loop), clip_secs(s) if clip else "", chips, 36 * pu,
                    step, step_h, grid, grid_at, rh, hints) + self._names(me, grid)
        if vals != self._shown:
            self._shown = vals
            self.run("sync", vals)
        hv = self._hh_vals(me)
        if hv != self._hh_shown:
            self._hh_shown = hv
            self.run("hh_sync", hv)

    def _follow(self, me):
        """The handheld's view kept in step with the core's: a slot picked
        (a menu's Into a slot) shows the Song, a sound alone (its New sound)
        Sounds, a silent slot no notes."""
        if me.in_song() and self.hh == "sounds":
            self.hh = "song"
        elif not me.in_song() and self.hh != "sounds" and me.slot_count():
            self.hh = "sounds"
        if self.hh == "notes" and me.slot_sound() < 0:
            self.hh = "song"

    def _hh_vals(self, me):
        """The handheld's own values for `hh_sync`."""
        if me is None:
            return ("sounds", False, False, [], "0", 100, "", False, False, "")
        sid = me.slot_sound() if me.in_song() else -1
        lanes = self._lanes(me) if self.hh == "song" else ([], "0", 100)
        n = me.uses(sid) if sid >= 0 else 0
        if me.in_song():
            word = "R%d · %s" % (me.slot + 1, "silent" if sid < 0 else sound_word(me, sid) + (" ×%d" % n if n > 1 else ""))
        else:
            word = ""
        t = me.cur_track()
        return (self.hh, self.ctrl, self._touch()) + lanes + (word, sid < 0, n > 1,
                tempo_word(t.speed) if t is not None else "")

    def _chips(self, me, fs, th):
        """The Sounds chip row's values: (what its canvases draw, its pages
        (a key and that sig each), the sound's page, a page's height: its
        view's, so the sound's page shows whole, Hear's width: its wider
        word's, so Pause moves nothing in the head). Its pages are as many
        as the bank's sounds take at the chips a page holds, which the
        view's width sets."""
        u = fs
        view = self.view
        pitch, k = view.chips_geom(self.layout.cw, u)
        r = self.page.rect_of("cpages") if self.page is not None else None
        ph = 32 * fs
        if r is not None and r[2] > 0 and r[3] > 0:
            k = max(1, r[2] // pitch)
            ph = r[3]
        n = len(me.bank.sfx)
        at = me.sfx_idx // k
        # in the page's unit: a labelled button's natural width is its word's in the UI font and 28
        hw = -(-max(_ui_draw.text_width("Hear", fs, "ui"), _ui_draw.text_width("Pause", fs, "ui"))
               // _page_unit(fs)) + 28
        made = (me.bank.rev, me.view, me.sfx_idx, n, k, ph, th.get("surface_light", False), hw)
        got = self._parts.get("chips")
        if got is None or got[0] != made:
            sig = str(made)
            pages = [dict(k=str(p), sig=sig) for p in range(view.pages(n, k))]
            got = self._parts["chips"] = (made, (sig, pages, str(min(at, len(pages) - 1)), ph, hw))
        self.view.per_page["chips"] = k
        view.unit = u
        return got[1]

    def chips_pointer(self, page, kind, x, y):
        """A press on page `page` of the chips, in its coordinates."""
        self.press(page_key("chips", page), kind, x, y)

    # -- the handheld's views: Sounds, the Song's lanes, a slot's notes ----------------

    _lanes_key = None           # the hits' key of the lanes' page the slot is on

    def _lanes(self, me):
        """The lanes' table's values: (its pages, a key and that sig each,
        the slot's page, a page's height: its view's, so the slot's page
        shows whole). Its pages are as many as the song's rows take at the
        rows a page shows, which the view's size sets."""
        view = self.view
        fs = max(1, getattr(self.ws.sys_canvas, "font_scale", 1))
        r = self.page.rect_of("lpages") if self.page is not None else None
        if r is not None and r[2] > 0 and r[3] > 0:
            w, ph = r[2], r[3]
        else:
            lay = self.layout
            w, ph = lay.cw, max(40 * fs, lay.ch - (24 + 24 + 28) * fs)
        k = view.lanes_geom(me, w - 4 * fs, ph - 2 * fs, fs, True)[2]
        n = me.slot_count()
        at = me.slot // max(1, k)
        made = (me.bank.rev, me.view, me.slot, me.lane, me.sel, me.sfx_idx, me.track_idx, n, k, ph,
                view.flashing(_ticks_ms()), self.ws.theme_colors.get("surface_light", False))
        got = self._parts.get("lanes")
        if got is None or got[0] != made:
            sig = str(made)
            pages = [dict(k=str(p), sig=sig) for p in range(view.pages(n, k))]
            got = self._parts["lanes"] = (made, (pages, str(min(at, len(pages) - 1)), ph))
        view.per_page["lanes"] = k
        view.unit = fs
        self._lanes_key = page_key("lanes", int(got[1][1]))
        return got[1]

    def lanes_pointer(self, page, kind, x, y):
        """A press on page `page` of the lanes, in its coordinates."""
        self.press(page_key("lanes", page), kind, x, y)

    def set_view(self, v):
        """Show Sounds (the slot's sound alone), the Song's lanes (the slot
        last picked) or the picked slot's notes (the lanes where it is
        silent)."""
        me = self.musicedit
        if me is None:
            return
        if v == "sounds":
            sid = me.slot_sound() if me.in_song() else me.sfx_idx
            me.pick_sound(sid if sid >= 0 else me.sfx_idx)
        elif me.slot_count():
            if not me.in_song():
                me.select_slot(me.slot, me.lane)
            if v == "notes" and me.slot_sound() < 0:
                v = "song"
        self.hh = v
        self.view.loop_focus = False
        self.ws.mark_dirty()

    def _btn(self, key):
        """Under the page's button `key` on the glass, where a menu or a
        popover it opens hangs; None where it is not placed."""
        r = self.page.rect_of(key) if self.page is not None else None
        return self._glass(r[0] + r[2] // 2, r[1] + r[3]) if r is not None else None

    def lift(self):
        """The keys go up from the grid or the lanes to the head's
        buttons, its view's first verb focused."""
        self.ctrl = True
        self.view.loop_focus = False
        self.run("lift", {"sounds": "new_sound", "song": "add_row"}.get(self.hh, "to_song"))
        self.ws.mark_dirty()

    _cell = 0                   # the step row's cell the keys are on (`_STEP_CELLS`), while it holds them

    def step_keys(self, i):
        """The step row's keys while it holds focus among the buttons: left
        and right walk its cells (wave, volume, effect), A changes the one
        on (the next wave, the next volume, the effects at the cell). An
        arrow past its ends is the page's, which moves focus on."""
        me = self.musicedit
        if me is None or me.cur_step() is None:
            return False
        d = i.steps("right") - i.steps("left")
        took = False
        if d and 0 <= self._cell + d < len(_STEP_CELLS):
            self._cell += d
            took = True
        if i.pressed("a"):
            took = True
            c = _STEP_CELLS[self._cell]
            if c == "wave":
                self.edit(lambda: me.cycle_wave(1))
            elif c == "vol":
                self.edit(lambda: me.cycle_vol(1))
            else:
                r = self.page.rect_of("step_row")
                at = None
                for hx, hy, hw, hh, verb, _a in self.view.hits.get("step", ()):
                    if verb == "fx_menu" and r is not None:
                        at = self._glass(r[0] + hx + hw // 2, r[1] + hy + hh)
                self.open_menu(at, which="fx")
        if took:
            self.ws.mark_dirty()
        return took

    def act(self, verb):
        """The handheld's buttons (a clip's tools: `_Music.act`). A view's
        switch, a menu and a popover leave the keys with the buttons; the
        rest hand them back to the grid or the lanes."""
        me = self.musicedit
        if me is None:
            return
        keep = verb in ("to_sounds", "to_song", "tempo", "more", "swap", "pick", "pick_new", "record")
        if verb == "to_sounds":
            self.set_view("sounds")
        elif verb == "to_song":
            self.set_view("song")
        elif verb == "edit":
            self.set_view("notes")
        elif verb == "new_sound":
            self.new_sound()
        elif verb == "record":
            self.take(False)
            self.run("rec_open", self._pop_at(self._btn("record")))
        elif verb == "add_row":
            me.add_row()
        elif verb == "tempo":
            self.run("tempo_open", self._tempo_vals(me) + (self._pop_at(self._btn("tempo")),))
        elif verb == "copy":
            me.make_copy()
        elif verb == "more":
            self.open_menu(self._btn("more"))
        elif verb == "into_song":
            me.append_sound(me.sfx_idx)
            self.hh = "song"
        elif verb in ("pick", "pick_new", "swap"):
            self.open_menu(self._btn(verb), which="pick")
        elif verb == "clear":
            me.assign(-1)
        else:
            _Music.act(self, verb)
            return
        if not keep:
            self.ctrl = False
        self.done()

    def _pick_menu(self, me):
        """The sound picker of the slots selected: New sound, then the
        bank's sounds."""
        rows = [dict(k="newin", label="New sound", icon="plus")]
        for n in range(len(me.bank.sfx)):
            rows.append(dict(k="s%d" % n, label=sound_name(me.bank, n), icon="music"))
        return rows

    def menu_pick(self, k):
        """A menu's row picked; the picker's New sound gives the slots a new
        sound and opens its notes."""
        me = self.musicedit
        if me is not None and k == "newin":
            if me.new_into() is not None:
                self.hh = "notes"
            self.done()
            return
        _Music.menu_pick(self, k)

    def press(self, part, kind, x, y, extend=False):
        """A press on the handheld's lanes: a slot picked; on the slot
        picked, let go, its notes (a silent one: the sound picker); the
        dashed column, a row; a vertical swipe turns their page; a "menu"
        press (a right click, a long press) the slot's menu. A press lands
        within the page's paint, whose frame clears the dirty mark after
        it, so a menu or a view it opens asks for the next frame
        (`request_frame`). Every other part's: `_Music.press`."""
        if not part.startswith("lanes:"):
            _Music.press(self, part, kind, x, y, extend)
            return
        me = self.musicedit
        if me is None:
            return
        verb, arg = self.view.hit(part, x, y)
        if kind == "menu":
            self._swipe = self._again = None
            if verb == "slot":
                me.select_slot(arg[0], arg[1])
                self.open_menu(self._pointer_at())
                self.done()
                self.ws.request_frame()
            return
        if kind != "down" and self._paged(part, kind, x, y):
            return
        got = self._again
        if kind == "up" and got is not None and got[0] == "lanes":
            self._again = None
            if got[1] is not None:
                me.select_slot(got[1][0], got[1][1])
            elif me.slot_sound() < 0:
                self.open_menu(self._pointer_at(), which="pick")
            else:
                self.set_view("notes")
            self.done()
            self.ws.request_frame()
            return
        if kind != "down":
            return
        self._swipe = [part, x, y, False]
        self.ctrl = False
        if verb == "add_row":
            me.add_row()
        elif verb == "slot":
            # let go without a swipe: the slot picked, or on the slot picked its notes
            self._again = ("lanes", None if me.in_song() and arg == (me.slot, me.lane) else arg)
        self.done()

    def music_keys(self, code, ch, n=1, shift=False):
        """The handheld's keys over `_Music.music_keys`: on the Song's
        lanes the arrows step the slot (left and right) and the lane (up
        and down), Enter opens the slot's notes (a silent one: the sound
        picker); an up past the lanes' or the grid's top lifts the keys to
        the buttons (`lift`)."""
        me = self.musicedit
        if me is None:
            return False
        if self.hh == "song":
            if code in (_LEFT, _RIGHT):
                me.select_slot(me.slot + (-n if code == _LEFT else n), me.lane)
            elif code == _DOWN:
                me.select_slot(me.slot, me.lane + n)
            elif code == _UP and me.lane == 0:
                self.lift()
            elif code == _UP:
                me.select_slot(me.slot, me.lane - n)
            elif code in _ENTERS:
                if me.slot_sound() < 0:
                    self.open_menu(which="pick")
                else:
                    self.set_view("notes")
            else:
                return _Music.music_keys(self, code, ch, n, shift)
            self.ws.mark_dirty()
            return True
        if code == _UP and not self.view.loop_focus and self.view.grid.at_top(me):
            self.lift()
            return True
        return _Music.music_keys(self, code, ch, n, shift)

    def _over(self, key):
        """Whether the pointer rests on the page's node `key`."""
        r = self.page.rect_of(key) if self.page is not None else None
        p = self.ws.pointer
        return r is not None and r[0] <= p.x < r[0] + r[2] and r[1] <= p.y < r[1] + r[3]

    def _grid_rect(self):
        """The grid's table's room as the last frame laid it out, else the
        content rect less the names', the chips', the step's row's and the
        hints' (its first frame, which a second follows)."""
        r = self.page.rect_of("grid") if self.page is not None else None
        if r is not None and r[2] > 0 and r[3] > 0:
            return r[2], r[3]
        lay = self.layout
        fs = max(1, getattr(self.ws.sys_canvas, "font_scale", 1))
        return max(1, lay.cw - self.view.grid.names_w(fs)), max(12, lay.ch - (36 + 24 + 28) * fs)

    def _grid_rows(self, me):
        """The grid's rows for the page's table, the cursor's note's row (the
        table's current) and the rows' height: one page of the slot's steps
        over an octave."""
        w, h = self._grid_rect()
        self._grid_wh = (w, h)
        g = self.view.grid
        fs = max(1, getattr(self.ws.sys_canvas, "font_scale", 1))
        rows = g.rows(me, w + g.names_w(fs), h, fs, self.ws.theme_colors, rows=12, page=True)
        return rows, str(g.cursor_row(me)), g.at[1]

    def hear_note(self, p):
        """The note `p` sounds, a short tone on the cart's session; where
        that session is not heard (the run the Editor holds), what the run
        left sounding stays quiet under it."""
        au = self.ws.run.audio
        if au is not None and p >= 0:
            na = audio_session.native()
            if na is not None and na.focused() != au.h and self.music_preview is None:
                au.sound_stop()
            au.focus()
            au.beep(note_to_freq(p), 0.2)

    def draw_part(self, part, cv, x, y, w, h, page=0):
        """A one-row part of the handheld page: a page of the chips, the
        lane's badge or the slot's word beside them, the names or the
        step's row."""
        me = self.musicedit
        if me is None:
            return
        th = self.ws.theme_colors
        u = max(1, getattr(cv, "font_scale", 1))
        if part == "chips":
            self.view.draw_chips(cv, th, me, x, y, w, h, u, _ticks_ms(), page)
            self._origin(page_key("chips", page), x, y)
        elif part == "names":
            self.view.grid.draw_names(cv, th, me, x, y, w, h)
        elif part == "lanes":
            self.view.draw_lanes(cv, th, me, x + 2 * u, y + 2 * u, w - 4 * u, h - 2 * u, u, _ticks_ms(), page,
                                 True)
            self._origin(page_key("lanes", page), x, y)
        else:
            on = self.ctrl and self.page is not None and self.page._focus_key() == "step_row"
            self.view.draw_step(cv, th, me, x, y, w, h, u, False, _STEP_CELLS[self._cell] if on else None)
            self._origin("step", x, y)

    def _names(self, me, grid):
        """The names' column's (sig, width) beside the grid's rows, none
        without them."""
        g = self.view.grid
        if not grid or g.at is None:
            return ("", 0)
        return (g.names_sig(me), g.at[0])

    def _origin(self, part, x, y):
        """A part's hits as drawn, moved to its own coordinates (a press
        comes in the canvas's)."""
        hs = self.view.hits.get(part)
        if hs:
            self.view.hits[part] = [(hx - x, hy - y, hw, hh, v, a) for hx, hy, hw, hh, v, a in hs]

    def _stop(self):
        if self.music_preview is not None:
            self._stop_music_preview()

    # -- preview ---------------------------------------------------------------

    def _stop_music_preview(self):
        """Stop any music-editor preview + clear the preview flag."""
        ws = self.ws
        if ws.run.audio is not None:
            ws.run.audio.sound_stop()
            ws.run.audio.music_stop()
        self.music_preview = None
        ws.input_policy.sound(again=True)   # the game beside it muted again, if it was
        ws.mark_dirty()

    def _seq_row(self, me, au, row, now):
        """The song's row `row` started on its lanes' channels, the next due
        when it ends (`tick_song`)."""
        for c in range(me.width()):
            sid = me.lane_sound(row, c)
            if 0 <= sid < len(me.bank.sfx):
                au.sfx(sid, 3 - c)
        secs = me.row_secs(row)
        self._seq_due = _ticks_add(now, int(secs * 1000)) if secs > 0 else None
        self.music_preview = ("from", row)

    _seq_due = None             # when the song played from a row starts its next row (None: held)

    def tick_song(self):
        """The song played from a row: its next row started when the row
        playing ends, the first again after the last (where the song
        loops, else it stops)."""
        mp = self.music_preview
        me = self.musicedit
        au = self.ws.run.audio
        if mp is None or mp[0] != "from" or me is None or au is None:
            return
        self.ws.request_frame()
        now = _ticks_ms()
        if self._seq_due is None or _ticks_diff(now, self._seq_due) < 0:
            return
        row = mp[1] + 1
        if row >= me.slot_count():
            t = me.cur_track()
            if t is None or not t.loop:
                self._stop_music_preview()
                return
            row = 0
        au.sound_stop()
        self._seq_row(me, au, row, self._seq_due)

    def _music_preview_active(self):
        """True while a music-editor preview is still producing sound (so the frame
        loop keeps ticking the mixer + redrawing the PLAY/STOP button). The
        session answers from the kernel, which holds the sequencers."""
        if self.music_preview is None:
            return False
        if self.music_preview[0] == "from":
            return True
        au = self.ws.run.audio
        return au is not None and au.is_active()

    # -- input -------------------------------------------------------------------

    def at_top(self):
        """The cursor on the first lane (a sound alone: the grid's highest
        note), no popover open: an up goes on to the bar."""
        me = self.musicedit
        if me is None or self.popped():
            return False
        return self.ctrl and view_host.went_up(self.page)

    def _music_input(self):
        """The page's popover takes the keys while it is open (B closes it);
        otherwise the keys `music_keys` reads (the T-Deck's letters by the
        key typed), X or H hears or pauses (`play_here`), Y opens the slot
        menu, B leaves (Q and E step the Editor's tabs before it,
        `InputPolicy.tab_step`). A clip has no cursor: A, X and H play it
        or pause, Y records it again. Called from the Music layer's
        handle_input."""
        ws = self.ws
        i = ws.input
        me = self.musicedit
        if self.popped():
            if i.pressed("b"):
                self.run("close")
                ws.mark_dirty()
                return
            self._sync()
            self.page.keys(i)
            return
        if self.ctrl:
            # the buttons hold the keys: the page's focus; down past them hands the keys back
            self._sync()
            self.page.keys(i)
            if self.ctrl and (self.page.edge() & uitree_app.EDGE_DOWN
                              or self.page._focus_key() in ("grid", "lpages")):
                self.ctrl = False
                ws.mark_dirty()
            ws.home.leave_or_home(ws.spine.exit)
            return
        if i.pressed("b") and self.back():
            return
        key = i.last_key or 0
        ch = chr(key).lower() if 0x20 < key < 0x7F else ""
        shift = bool((getattr(i, "mods", 0) or 0) & _SHIFT)
        wy = getattr(i, "wheel_y", 0) or 0
        if wy and me is not None and self._over("cpages"):
            self.turn("chips", 1 if wy > 0 else -1)     # the wheel over the chips turns their page
        elif wy and me is not None and self.hh == "song" and self._over("lpages"):
            self.turn("lanes", 1 if wy > 0 else -1)
        if me is not None and self._clip_open(me) and self.hh != "song":
            if i.pressed("a") or i.pressed("x") or ch == "h":
                self.act("hear")
            elif i.pressed("y"):
                self.act("again")
            elif ch:
                self.music_keys(0, ch)
        elif me is not None:
            for name, code in (("up", _UP), ("down", _DOWN), ("left", _LEFT), ("right", _RIGHT)):
                n = i.steps(name)
                if n:
                    self.music_keys(code, "", n, shift)
            self._confirm(i)
            if ch:
                self.music_keys(0, ch)
            if i.pressed("x") or ch == "h":
                self.play_here()
            if i.pressed("y"):
                self.open_menu()
        ws.home.leave_or_home(ws.spine.exit)

    def back(self):
        """B's and the T-Deck's Backspace's step out (`InputPolicy.back`,
        the Music layer's `back`): the loop's handle let go, a slot's notes
        to the lanes, the grid or the lanes to the buttons. False from the
        buttons, which the Editor is left from."""
        if self.musicedit is None or self.ctrl or self.popped():
            return False
        if self.view.loop_focus:
            self.view.loop_focus = False
            self.ws.mark_dirty()
        elif self.hh == "notes":
            self.set_view("song")
        else:
            self.lift()
        return True

    _a_at = None                # when A (the T-Deck's Enter, `run`) went down, while it is held
    _a_held = False             # ...and whether its hold opened the slot menu

    def _confirm(self, i):
        """A: let go, the step's note put or taken off; held, the slot menu
        (`HOLD_MS`)."""
        now = _ticks_ms()
        if i.pressed("a") or i.pressed("run"):
            self._a_at, self._a_held = now, False
        if self._a_at is None:
            return
        if i.held("a") or i.held("run"):
            if not self._a_held and _ticks_diff(now, self._a_at) >= HOLD_MS:
                self._a_held = True
                if self.musicedit.in_song():
                    self.open_menu()
            elif not self._a_held:
                self.ws.request_frame()         # (the hold is timed on the frames it holds)
            return
        if not self._a_held:
            self.music_keys(13, "")
        self._a_at = None

    # -- drawing -------------------------------------------------------------------

    def _draw_music(self):
        """The Music tab: the handheld page in the content rect, no stop
        holding focus but the popover's."""
        ws = self.ws
        lay = self.layout
        r = (lay.cx, lay.cy, lay.cw, lay.ch)
        desk = _layout_base.metric_class() == _layout_base.DESK
        cv = ws.sys_canvas
        pg = self._page()
        self.rec_frame()
        self.tick_song()
        self._sync()
        was = pg._focus_key()
        self._host.begin(cv, ws.theme_colors, r, desk, False, elsewhere=not (self.popped() or self.ctrl))
        pg.paint(0, cv, ws.theme_colors, r, desk)
        self._host.end()
        if self.ctrl and pg._focus_key() != was:
            ws.request_frame()                # (the keys moved focus in the paint: the step row's cells show it)
        g = pg.rect_of("grid")
        if not self._host.still() or (g is not None and (g[2], g[3]) != self._grid_wh
                                      and self._grid_wh is not None):
            ws.request_frame()                # (the grid's rows, made for the size it now has)
        if self.view.flash is not None:
            ws.request_frame()                # (a copy's flash runs out)


# -- the desk's Music pane ----------------------------------------------------


class SoundPane(_Music):
    """The desk Editor's Music pane (under the Song pane) over the
    MusicEditor core: the host of its page (editor_sound.py), drawn in the
    pane's body through the desk's pane viewport, and the desk's half of
    it -- the Song pane's header tools, the keys, the title. One lives on
    the MusicEditorUI (`ws.music_ui.sound`), made at its first use."""

    def __init__(self, mu):
        self.mu = mu
        self.ws = mu.ws
        self.view = mu.view
        self._host = _ui_draw.AppHost("editor_sound", self)
        self.page = None
        self._shown = None
        self._u = 1
        self._parts = {}
        self._grid_wh = None          # the grid's room its rows were made for

    def _page(self):
        if self.page is None:
            self.page = uitree_editor.page(editor_sound.sound_page, self._host,
                                           _Damage(self.ws))
            self.page.env = self
            self.page.band = False          # the pane's keys are the desk's
            self.page.bare = True           # the pane's card is its ground
            ws = self.ws                    # a canvas holds its press while the pointer is down
            self.page.pointer_down = lambda: bool(ws.pointer.down)
            self.page.open(hook="none")
        return self.page

    @property
    def s(self):
        self._page()._bind()
        return editor_sound.s

    def run(self, name, *args):
        pg = self._page()
        pg._bind()
        pg.run_action(pg.actions[name], args, "host")
        self.ws.mark_dirty()

    def asking(self):
        """Whether a popover is up (the ask, a value, the name, the
        recorder)."""
        return self.page is not None and self.s.asking != "none"

    def _anchor(self, me):
        """Where the slot menu the keys open hangs: under the slot in the
        Song pane, else at the Music pane's top."""
        d = self.ws.editor_desk
        if me.in_song() and any(d.tab_of(p) == "song" for _n, p, _r in d._shown_panes()):
            at = self._slot_on(d.part("song"), "slots", me)
            if at is not None:
                return at
        got = d.laid_out("music")
        if got is None:
            return self._pointer_at()
        b = got[0]
        return self._glass(b[0] + 12 * self._u, b[1] + 12 * self._u)

    def _page_xy(self, x, y):
        """Point (x, y) on the glass in the pane's page's coordinates (its
        body's)."""
        x, y = _Music._page_xy(self, x, y)
        got = self.ws.editor_desk.laid_out("music")
        if got is not None:
            x, y = x - got[0][0], y - got[0][1]
        return x, y

    def reset(self):
        """A fresh cart: no popover."""
        self._shown = None
        self._parts = {}
        self._pending = None
        if self.asking():
            self.run("close")

    def editor(self):
        """The MusicEditor over the open cart's bank, built where it is not."""
        mu = self.mu
        if mu.musicedit is None:
            mu.build()
        return mu.musicedit

    def title(self):
        """The Song pane's name: "Song 1"."""
        me = self.editor()
        return "Song %d" % (me.track_idx + 1) if me is not None else "Song"

    def status(self):
        """The Song pane's dim status: the song's Tempo and its rows, or the
        sound alone in no slot."""
        me = self.editor()
        if me is None:
            return ""
        if not me.in_song():
            n = me.uses(me.sfx_idx)
            word = sound_word(me, me.sfx_idx)
            return "%s plays in no slot" % word if not n else "%s plays in %d slots" % (word, n)
        n = me.slot_count()
        return "Tempo %s rows a second  ·  %d row%s" % (tempo_word(me.cur_track().speed), n,
                                                       "" if n == 1 else "s")

    # -- the page ------------------------------------------------------------------------

    def _sync(self):
        me = self.mu.musicedit
        u = self._u
        touch = self._touch()
        if me is None:
            vals = (True, False, False, False, False, False, "", "", "", "", [], "", 8, "", touch, "", 0)
        else:
            th = self.ws.theme_colors
            s = me.cur_sfx()
            light = th.get("surface_light", False)
            empty = self._empty(me)
            clip = self._clip_open(me)
            st = me.cur_step()
            head = self.mu._part("d_head", (me.bank.rev, me.view, me.slot, me.lane, me.sfx_idx,
                                            self.mu.music_preview is not None, touch, light))
            step = self.mu._part("d_step", (me.bank.rev, me.view, me.sfx_idx, me.step, me.lane,
                                            me.slot, tuple(st) if st is not None else None, light))
            if empty or clip:
                grid, grid_at, rh = [], "", 8
                self._grid_wh = None
            else:
                grid, grid_at, rh = self._grid_rows(me, touch)
            g = self.mu.view.grid
            spans = self.mu._part("d_spans", (me.bank.rev, me.view, me.sfx_idx, me.lane, me.slot,
                                              tuple(g.spans), g.at, self.mu.view.loop_focus, light))
            hover = self.mu.view.hover_fx = self._fx_hover(me, touch)
            under = self.mu._part("d_under", (me.bank.rev, me.view, me.sfx_idx, me.lane, me.slot,
                                              tuple(g.spans), g.at, light, hover, me.step))
            vals = (False, empty, clip, clip_record.can_record(), self.mu.music_preview is not None,
                    bool(s is not None and s.loop), clip_secs(s) if clip else "", head, step,
                    spans, grid, grid_at, rh, under, touch) + self.mu._names(me, grid)
        if vals != self._shown:
            self._shown = vals
            self.run("sync", vals)

    def _fx_hover(self, me, touch):
        """The FX lane's column the pointer rests on (a mouse's, shown),
        -1 where it rests on none."""
        p = self.ws.pointer
        r = self.page.rect_of("under_row") if self.page is not None else None
        if touch or r is None or not (p.visible or getattr(p, "hovers", False)):
            return -1
        x, y = self._page_xy(p.x, p.y)
        got = self.mu.view.hit_box("under", x - r[0], y - r[1])
        if got is None or got[0] != "fx_at":
            return -1
        g = self.mu.view.grid
        for c in range(len(g.cols)):
            if g.cols[c][:2] == got[1]:
                return c
        return -1

    def _grid_rows(self, me, touch):
        """The grid's rows: two octaves across the rows the lanes mark (a
        sound alone, its steps), as many as the room holds at their least
        height down to one octave; under touch an octave and a bit over the
        slot's row alone, a finger's cells."""
        w, h = self._grid_room()
        g = self.mu.view.grid
        self._grid_wh = (w, h)
        n = 14 if touch else max(12, min(24, h // note_grid.ROW_LEAST))
        rows = g.rows(me, w + g.names_w(self._u), h, self._u, self.ws.theme_colors,
                      rows=n, page=touch and me.in_song(), least=36 if touch else 18)
        return rows, str(g.cursor_row(me)), g.at[1]

    def _grid_room(self):
        """The grid's table's room as the last frame laid it out, else the
        pane's content rect less the rows over and under it (its first
        frame, which a second follows)."""
        r = self.page.rect_of("grid") if self.page is not None else None
        if r is not None and r[2] > 0 and r[3] > 0:
            return r[2], r[3]
        lay = self.mu.layout
        u = self._u
        return (max(1, lay.cw - 24 * u - self.mu.view.grid.names_w(u)),
                max(24, lay.ch - 140 * u))

    def _grid_x(self, part):
        """How far into part `part`'s row the grid's columns start, as the
        page laid them out (the strip and the lanes under it stand over and
        under the columns)."""
        pg = self.page
        a = pg.rect_of(part + "_row") if pg is not None else None
        b = pg.rect_of("grid") if pg is not None else None
        if a is None or b is None or b[2] <= 0:
            return 12 * self._u + self.mu.view.grid.names_w(self._u)
        return b[0] - a[0]

    def draw_part(self, part, cv, x, y, w, h):
        """A one-row part of the Music pane: its head, the step's row, the
        strip over the grid or the lanes under it."""
        me = self.mu.musicedit
        if me is None:
            return
        th = self.ws.theme_colors
        u = self._u
        v = self.mu.view
        if part == "names":
            v.grid.draw_names(cv, th, me, x, y, w, h)
            return
        if part == "head":
            v.draw_head(cv, th, me, x, y, w, h, u, self.mu.music_preview is not None, self._touch())
        elif part == "step":
            v.draw_step(cv, th, me, x + 12 * u, y, w - 24 * u, h, u, True)
        elif part == "spans":
            # over the grid's columns, wherever the page put them
            gx = self._grid_x("spans") - v.grid.names_w(u)
            v.draw_spans(cv, th, me, x + gx, y, w - gx, h, u)
        else:
            gx = self._grid_x("under") - v.grid.names_w(u)
            v.draw_lanes_under(cv, th, me, x + gx, y, w - gx, h, u)
        self.mu._origin(part if part != "under" else "under", x, y)

    def draw(self, dt):
        """The pane's body: the page in the pane's content rect (the desk
        lays the music tab's layout out at the pane's body)."""
        ws = self.ws
        if ws.audio_out is not None:
            ws.audio_out.tick(dt)
        mu = self.mu
        mu.tick_song()
        if mu.music_preview is not None and not mu._music_preview_active():
            mu.music_preview = None
            ws.input_policy.sound(again=True)
            ws.mark_dirty()
        self.editor()
        lay = mu.layout
        r = (lay.cx, lay.cy, lay.cw, lay.ch)
        cv = ws.sys_canvas
        th = ws.theme_colors
        pg = self._page()
        # the pane's unit: the chrome's, or at Large text the text's, so its
        # rows' words keep their room
        fs = ws.look.effective_font_scale()
        self._u = max(1, _layout_base.chrome_size(fs) // _layout_base.render_scale(),
                      fs // _layout_base.render_scale())
        pg.unit = self._u
        self.rec_frame()
        self._sync()
        self._host.begin(cv, th, r, True, False, elsewhere=not self.asking())
        pg.paint(dt, cv, th, r, True)
        self._host.end()
        if not self._host.still() or mu.view.flash is not None or (
                self._grid_wh is not None and self._grid_room() != self._grid_wh):
            ws.request_frame()                # (the grid's rows, made for the room it now has)

    def pointer(self):
        """The pointer, where the page's host reads whether it is held."""
        return self.ws.pointer

    def handle_pointer(self, px, py, click):
        """A pointer sample on the body, in its coordinates: the page's."""
        self._sync()
        self._page().point(px, py, click)
        return True

    def page_keys(self, i):
        """The keys while a popover is up: the page's."""
        self._sync()
        return self._page().keys(i)

    def press_part(self, part, kind, x, y):
        """A press on one of the pane's parts: Shift held runs the selection."""
        mods = getattr(self.ws.input, "mods", 0) or 0
        self.press(part, kind, x, y, extend=bool(mods & _SHIFT))

    # -- the desk's half: the Song pane's header, the keys -----------------------------

    def head_vals(self, desk):
        """The Song pane's header tools (editor_head.py): whether there is a
        song, whether the editor plays anything (its play then stops it,
        `play_song`), its Tempo and whether slower and faster change it,
        whether the sounds menu stands in for a Sounds list the desk does
        not show."""
        me = self.editor()
        if me is None:
            return (False, False, "", False, False, False, False, False)
        word, slow, fast = self._tempo_vals(me)
        return (True, self.mu.music_preview is not None, word, slow, fast, False, not desk.shows("sounds"),
                False)

    def head_act(self, desk, op):
        """A Song pane header tool: play, faster, slower or the sounds menu."""
        me = self.editor()
        if me is None:
            return
        if op == "play":
            self.play_song()
        elif op in ("faster", "slower"):
            me.nudge_tempo(1 if op == "faster" else -1)
        elif op == "menu":
            self.open_menu()
        self.ws.mark_dirty()

    def open_record(self, desk, again=False):
        """The recorder popover (clip_record): a take becomes a new sound of
        the bank, or (again) the current clip's take."""
        if self.editor() is None:
            return
        self.take(again)
        self.run("rec_open", self._pop_at(self._here()))

    def keys(self, desk, i, ev):
        """The pane's keys while it (or the Song pane) is focused and no
        popover is up: `music_keys`' (the arrows held at the repeat rate),
        then Space plays the song from the slot's row (a sound alone: hears
        it), Shift+F10 the slot menu, PgUp and PgDn the slot before and
        after, Ctrl+Up and Ctrl+Down the lane, `,` and `.` the wave, + and
        - the volume, F the next effect, Del takes the step's note off
        (Shift+Del the step), L the loop, F2 renames. In the Music pane the keyboard's piano
        rows type notes (`PIANO`: Z to M an octave from the cursor's, Q to
        U the one over it) at the cursor's step, Shift+Enter inserts a
        step, Shift+Delete deletes the marked run of steps, Ctrl+C and
        Ctrl+V copy and paste it; in the Song pane M opens the slot menu,
        N adds a row, R a rest, T and Shift+T the Tempo, Ctrl+C/V copy and
        paste the slots, Delete silences them, Ctrl+D makes a copy. `i` is
        the input (an arrow alone is the d-pad, no key event), `ev` this
        frame's new key event or 0. True where one acted."""
        me = self.editor()
        if me is None or self.asking():
            return False
        code, mods = ev & 0xFFFF, ev >> 16
        n = 1
        if not ev:
            mods = getattr(i, "mods", 0) or 0
            for name, c in (("left", _LEFT), ("right", _RIGHT), ("up", _UP), ("down", _DOWN)):
                n = i.steps(name)
                if n:
                    code = c
                    break
            if not code:
                return False
        ctrl, shift, alt = mods & _CTRL, mods & _SHIFT, mods & _ALT
        ch = chr(code).lower() if 0x20 < code < 0x7F else ""
        notes = desk.tab_of(desk.focused()[0]) == "music" and not self._empty(me) and not self._clip_open(me)
        if ctrl and code in (_UP, _DOWN) and me.in_song():
            me.select_slot(me.slot, me.lane + (-1 if code == _UP else 1))
        elif ctrl and ch == "c":
            if notes:
                me.copy_steps()
            else:
                me.copy_slots()
        elif ctrl and ch == "v":
            if notes:
                self.edit(me.paste_steps)
            else:
                me.paste_slots()
        elif ctrl and ch == "d" and not notes:
            me.make_copy()
        elif ctrl or alt:
            return False
        elif notes and not shift and ch in PIANO:
            self.type_note(me, PIANO[ch])
        elif notes and shift and code in _ENTERS:
            self.edit(me.insert_step)
        elif notes and shift and code == 0x7F:
            self.edit(me.delete_steps)
        elif code in (_PGUP, _PGDN):
            d = -1 if code == _PGUP else 1
            if me.in_song():
                me.select_slot(me.slot + d, me.lane)
            else:
                me.pick_sound(max(0, min(len(me.bank.sfx) - 1, me.sfx_idx + d)))
        elif self.music_keys(code, ch, n, shift):
            pass
        elif code == ord(" "):
            self.play_here()
        elif (ch == "m" and not notes) or (code == 0x101 + 9 and shift):
            self.open_menu()
        elif ch == "n" and not notes:
            me.add_row()
        elif code == 0x7F and not notes:
            me.delete_slots()
        elif ch == "t" and not notes:
            me.nudge_tempo(-1 if shift else 1)
        elif self._empty(me):
            return False
        elif ch in (",", "."):
            st = me.cur_step()
            if st is not None:
                self.edit(lambda: me.set_wave((st[1] + (1 if ch == "." else 7)) % 8))
        elif code in (ord("+"), ord("=")):
            self.edit(lambda: me.nudge_vol(1))
        elif code in (ord("-"), ord("_")):
            self.edit(lambda: me.nudge_vol(-1))
        elif ch == "f":
            st = me.cur_step()
            f = st[3] if st is not None and len(st) > 3 else 0
            self.edit(lambda: me.set_fx((f + 1) % 8))
        elif ch == "r" and not notes:
            self.edit(me.toggle_rest)
        elif code == 0x7F:
            st = me.cur_step()
            if st is None or st[0] < 0:
                return False
            self.edit(lambda: self.view.grid.drop(me))
        elif ch == "l":
            if me.cur_sfx() is not None and me.cur_sfx().loop and not me.in_song():
                self.mu.view.loop_focus = True
            else:
                self.edit(me.loop_sound)
        elif code == _F2:
            self.run("rename_open", (getattr(me.cur_sfx(), "name", None) or "", self._pop_at(None)))
        else:
            return False
        self.done()
        return True
