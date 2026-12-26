# Map (grep -n a name to jump there):
#   _MusicOps                     the op codec: a before/after snapshot pair per edit
#   MusicEditor                   the tracker core over a cart's AudioBank: views and cursor
#   MusicEditor.set_name          a sound's optional name (SPEC.md 8.1), an undo step
#   MusicEditor.copy              copy and paste a step or a slot
#   MusicEditor.duplicate_sfx     a whole sound or track appended as a copy
#   MusicEditor.add_clip          a recording appended as a sound, and recut_clip one recorded over (SPEC.md 8.4)
#   MusicEditor.select_slot       the song's lanes: a slot picked, assign, add_row, the slot menu's verbs
#   MusicEditor.delete_sound      a sound emptied in place, its slots silent, the bank's last dropped
#   MusicEditor.asks              a shared sound's once-only ask, and the copy Just this one makes
#   MusicEditor.set_wave          a step's wave, volume and effect, a sound's Rate and loop, the song's Tempo
#   MusicEditor._snapshot         what one undo step records
"""MusicEditor (#50/#92) -- the tracker-style step editor over a cart's
AudioBank; undo/redo rides the
shared #111 op-history core (runtime/editors/op_history.py)."""

import json

from op_history import History, OpCodec, OpHistoryMixin, UNDO_BYTES


_ME_REST = -1
_ME_PITCH_MIN = 0
_ME_PITCH_MAX = 95
_ME_WAVE_MIN = 0
_ME_WAVE_MAX = 7            # 8 waveforms since #170 (audio.WAVE_*)
_ME_VOL_MIN = 0
_ME_VOL_MAX = 7
_ME_SPEED_MIN = 1
_ME_SPEED_MAX = 30          # steps/slots per second (kid-sane upper bound)
_ME_STEPS_MAX = 32          # most steps a single SFX may hold
_ME_PATTERN_MAX = 32        # most slots a music track may hold
_ME_BANK_MAX = 64           # most SFX/tracks duplicate_sfx/duplicate_track may grow the bank to
_ME_UNDO_MAX = 30           # bounded in-editor undo/redo depth (#92)
_ME_LANES = 4               # a song's lanes: the engine's channels (audio.CHANNELS)
_ME_NAME_MAX = 24           # a sound's name (audio.SFX_NAME_MAX)
_ME_CHORD_MAX = 15          # a chord step's widest interval (audio.CHORD_INTERVAL_MAX)


def _me_clamp(v, lo, hi):
    if v < lo:
        return lo
    if v > hi:
        return hi
    return v


def _me_copy_pattern(pattern):
    """Copy a track pattern. Rows may be multi-channel LISTS since #170 (a p8
    import); a shallow list() would alias them, so undo snapshots / duplicates
    would mutate together."""
    return [list(r) if isinstance(r, list) else r for r in pattern]


def _me_moved(pre, post):
    """Whether a snapshot pair records a change: the counts, or an object
    `pre` names as it stands in `post`, or one `post` appended."""
    if pre[2:4] != post[2:4]:
        return True
    for k in (4, 5):
        was = dict((it[0], it) for it in pre[k])
        for it in post[k]:
            if it != was.get(it[0], it):
                return True
    return False


def _me_row_id(row):
    """A pattern row's channel-0 SFX id -- what the (single-channel) editor
    surface shows and edits. Multi-channel rows (#170) keep their other
    channels untouched; -1 (silent) reads as -1."""
    if isinstance(row, list):
        return row[0] if row else _ME_REST
    return row


class _MusicOps(OpCodec):
    """OpCodec for MusicEditor (#111 phase 4): each op is `[old_snap, new_snap]`
    -- a full before/after pair of the ACTIVE object's editable fields, exactly
    the tuple MusicEditor._snapshot() already produces (kind, bank idx, steps/
    pattern, speed, loop, cursor, then an SFX's name or a track's row_secs). A mutation touches at most one bank object,
    so a whole-object snapshot pair stays small, as JSON text, and is trivially
    invertible: apply() replays doc._restore(new),
    invert() replays doc._restore(old). Both halves are captured AT RECORD
    TIME (right after the edit, in MusicEditor._commit_op), so undo/redo are
    correct even when the cursor has since wandered to a different SFX/track
    (the #92 object-switch case) -- no lazy re-snapshot needed, unlike the
    older UndoRedoMixin hooks this replaces."""

    def apply(self, doc, op):          # redo -> the recorded NEW state
        doc._restore(json.loads(op[1]))
        doc.dirty = True               # replay = content change (clean-tab guard)

    def invert(self, doc, op):         # undo -> the recorded OLD state
        doc._restore(json.loads(op[0]))
        doc.dirty = True

    def rev(self, doc):
        return doc.bank.rev


class MusicEditor(OpHistoryMixin):
    """Tracker/step-editor state over a cart's AudioBank (#50) -- the sound analogue
    of MapEditor/PaintEditor. Pure logic: no canvas, no synth, no I/O, so the *same*
    file backs the host console and the frozen device console. The console wraps it
    with rendering + input + live preview (it plays on the cart's audio session; this
    core never makes sound itself).

    It edits the bank IN PLACE through two views the kid flips between:

      view == "sfx"  -- a column of STEPS for one SFX. Each step is [pitch, wave,
                        vol]; the cursor picks a step, and nudge_pitch/cycle_wave/
                        nudge_vol/toggle_rest edit it. select_sfx walks the bank's
                        SFX list (creating a fresh empty SFX past the end so the kid
                        can author new effects), and nudge_speed sets playback speed.

      view == "song" -- the looping PHRASE: a row of SLOTS, each an SFX id. The
                        cursor picks a slot; set_slot / nudge_slot point it at an SFX
                        (which becomes the picked sound, `sfx_idx`), add_slot
                        grows the phrase by the picked sound, del_slot shrinks
                        it, nudge_speed sets the phrase tempo. select_track
                        walks the bank's music tracks.

    The bank is guaranteed non-empty on construction (a default SFX + track are
    created if missing) so the grid is never blank. `dirty` tracks unsaved edits so
    the console can show a `*` and SAVE; the bank's own to_dict drives sounds.json.

    #92 adds copy/paste, whole-object duplicate, step/slot reorder, and a bounded
    in-editor undo/redo, all pure in-RAM state (no OS clipboard, no disk journal --
    that's moy_carts' separate durable per-project journal for code):

      copy/paste -- `copy()` snapshots the item under the cursor (a step in the sfx
                    view, a slot's SFX id in the song view) into `self._clip`;
                    `paste()` writes it back at the (possibly moved) cursor. A
                    mismatched clipboard kind for the active view is a no-op.

      duplicate  -- `duplicate_sfx`/`duplicate_track` deep-copy the WHOLE active
                    object into a fresh bank slot APPENDED at the end and select
                    the copy -- appended because bank indices are cross-referenced
                    ids (song slots + cart sfx(n)/music(n) calls), so a mid-bank
                    insert would retarget every later reference (the per-item
                    "duplicate" -- a new step seeded from the current one --
                    already exists as add_step).

      reorder    -- `move_step`/`move_slot` swap the cursor item with its neighbor
                    (d = +-1) and move the cursor along with it; a no-op at either
                    edge (mirrors add/del's "keep at least one" edge behavior).

      undo/redo  -- a bounded op-history (depth _ME_UNDO_MAX, #111) of before/after
                    snapshot PAIRS (`_snapshot`): the cursor, the bank's counts
                    and the objects an edit may touch (the open sound and song,
                    any sound it appended). `_push_undo()` (or `_begin()` for a
                    verb of several edits) stashes the pre-edit snapshot, the
                    content-mutating call runs, then `_commit_op()` (`_end()`)
                    records one op if it actually changed. Switching which
                    SFX/track or slot is active is navigation, not a tracked
                    edit; undo restores the objects and the cursor the edit
                    happened in (so an undo after `select_sfx` still finds its
                    way back, and a redo can't land on the wrong object). A fresh
                    edit after an undo drops the redo tail, same rule as
                    moy_carts' durable journal."""

    SFX_VIEW = "sfx"
    SONG_VIEW = "song"
    PITCH_MAX = _ME_PITCH_MAX
    STEPS_MAX = _ME_STEPS_MAX

    def __init__(self, bank, sfx_factory=None, track_factory=None):
        # `bank` is an audio.AudioBank. The factories build a fresh SFX / MusicTrack
        # WITHOUT importing audio here (dependency-free): the console passes them, or
        # we fall back to cloning the type of an existing entry. They take no args and
        # return an empty-ish SFX / MusicTrack.
        self.bank = bank
        self._sfx_factory = sfx_factory
        self._track_factory = track_factory
        self.view = self.SFX_VIEW
        self.sfx_idx = 0          # which SFX is being edited (sfx view)
        self.step = 0             # selected step within that SFX (sfx view)
        self.track_idx = 0        # which music track is being edited (song view)
        self.slot = 0             # selected slot within that track (song view)
        self.dirty = False
        self._clip = None         # internal clipboard: ("step", [p, w, v]) | ("slot", id)
        # bounded op-history (#111) over the shared core -- see docstring
        self._hist = History(self, _MusicOps(), max_undo=_ME_UNDO_MAX,
                             max_cost=UNDO_BYTES, persisted=False)
        self._pre_op = None       # pending pre-edit snapshot from _push_undo(), #111
        self._takes = {}          # clip file -> its PCM, each recorded or recorded over (undo's)
        self._batch = 0           # open batches (`_begin`): their edits one undo step
        self.lane = 0             # the song's lane (a channel) the slot is in
        self.sel = None           # a selection of slots: (lane, first row, last row), or None
        self._anchor = None       # the row a selection runs from
        self.shared = {}          # a shared sound -> what its once-only ask answered: "all" | "one"
        self.copied = None        # the sound `make_copy` made last (the UI's flash)
        self.mark = None          # a run of steps' other end: (sound, step), or None
        self._ensure_nonempty()

    # -- bank bootstrapping --------------------------------------------------
    def _new_sfx(self):
        """A fresh, single-rest SFX (so a new effect has one editable step)."""
        if self._sfx_factory is not None:
            s = self._sfx_factory()
        elif self.bank.sfx:
            s = type(self.bank.sfx[0])()      # clone the concrete SFX class, empty
        else:
            return None
        if not s.steps:
            s.steps = [[_ME_REST, _ME_WAVE_MIN, _ME_VOL_MAX - 1]]
        return s

    def _new_track(self):
        """A fresh music track: one row, every lane silent."""
        if self._track_factory is not None:
            t = self._track_factory()
        elif self.bank.music:
            t = type(self.bank.music[0])()
        else:
            return None
        if not t.pattern:
            t.pattern = [_ME_REST]
        return t

    def _ensure_nonempty(self):
        """The editor must never face an empty bank/SFX/track -- seed minimal ones."""
        if not self.bank.sfx:
            s = self._new_sfx()
            if s is not None:
                self.bank.sfx.append(s)
        if not self.bank.music:
            t = self._new_track()
            if t is not None:
                self.bank.music.append(t)
        self._clamp()
        # A loaded SFX could carry zero steps; give the cursor a real step to land on.
        s = self.cur_sfx()
        if s is not None and not s.steps and getattr(s, "clip", None) is None:
            s.steps.append([_ME_REST, _ME_WAVE_MIN, _ME_VOL_MAX - 1])

    # -- current selection ---------------------------------------------------
    def cur_sfx(self):
        if 0 <= self.sfx_idx < len(self.bank.sfx):
            return self.bank.sfx[self.sfx_idx]
        return None

    def cur_track(self):
        if 0 <= self.track_idx < len(self.bank.music):
            return self.bank.music[self.track_idx]
        return None

    def cur_step(self):
        """The [pitch, wave, vol] list under the cursor in the sfx view, or None."""
        s = self.cur_sfx()
        if s is not None and 0 <= self.step < len(s.steps):
            return s.steps[self.step]
        return None

    def step_count(self):
        s = self.cur_sfx()
        return len(s.steps) if s is not None else 0

    def slot_count(self):
        t = self.cur_track()
        return len(t.pattern) if t is not None else 0

    def _clamp(self):
        self.sfx_idx = _me_clamp(self.sfx_idx, 0, max(0, len(self.bank.sfx) - 1))
        self.track_idx = _me_clamp(self.track_idx, 0, max(0, len(self.bank.music) - 1))
        n = self.step_count()
        self.step = _me_clamp(self.step, 0, max(0, n - 1)) if n else 0
        m = self.slot_count()
        self.slot = _me_clamp(self.slot, 0, max(0, m - 1)) if m else 0

    # -- view + cursor -------------------------------------------------------
    def toggle_view(self):
        """Flip between the SFX step grid and the SONG phrase."""
        self.view = self.SONG_VIEW if self.view == self.SFX_VIEW else self.SFX_VIEW

    def select_cursor(self, i):
        """Place the cursor on step / slot index `i` (clamped) for the active view."""
        if self.view == self.SFX_VIEW:
            n = self.step_count()
            if n:
                self.step = _me_clamp(int(i), 0, n - 1)
        else:
            m = self.slot_count()
            if m:
                self.slot = _me_clamp(int(i), 0, m - 1)

    def select_step(self, k):
        """Put the step cursor on step `k` of the open sound (clamped), in
        either view."""
        n = self.step_count()
        if n:
            self.step = _me_clamp(int(k), 0, n - 1)

    def move_cursor(self, d):
        """Move the step/slot cursor by d (honors magnitude, clamped to the ends)."""
        if self.view == self.SFX_VIEW:
            self.select_cursor(self.step + d)
        else:
            self.select_cursor(self.slot + d)

    # -- SFX selection -------------------------------------------------------
    def select_sfx(self, d):
        """Step the edited-SFX index by d. Walking PAST the last SFX appends a fresh
        empty one (so the kid grows the bank just by pressing >), then clamps. Going
        before 0 clamps at 0. Resets the step cursor to the start of the new SFX."""
        target = self.sfx_idx + d
        if target >= len(self.bank.sfx):
            s = self._new_sfx()
            if s is not None:
                self._begin()
                self.bank.sfx.append(s)
                self._end()
        self.sfx_idx = _me_clamp(target, 0, max(0, len(self.bank.sfx) - 1))
        self.step = 0
        self._clamp()

    def select_track(self, d):
        """Step the edited-track index by d; past the end appends a fresh track."""
        target = self.track_idx + d
        if target >= len(self.bank.music):
            t = self._new_track()
            if t is not None:
                self._begin()
                self.bank.music.append(t)
                self._end()
        self.track_idx = _me_clamp(target, 0, max(0, len(self.bank.music) - 1))
        self.slot = 0
        self._clamp()

    # -- SFX step edits ------------------------------------------------------
    def nudge_pitch(self, d):
        """Raise/lower the current step's pitch by d semitones. A rest stays a rest
        until toggle_rest gives it a real pitch (so nudging a rest is a no-op)."""
        st = self.cur_step()
        if st is None or st[0] < 0:
            return
        self._push_undo()
        st = self.cur_step()
        st[0] = _me_clamp(st[0] + d, _ME_PITCH_MIN, _ME_PITCH_MAX)
        self._commit_op()

    def set_pitch(self, pitch):
        """Set the current step to an explicit pitch (a semitone index, or <0 rest)."""
        st = self.cur_step()
        if st is None:
            return
        self._push_undo()
        st = self.cur_step()
        st[0] = _ME_REST if pitch < 0 else _me_clamp(int(pitch), _ME_PITCH_MIN, _ME_PITCH_MAX)
        self._commit_op()

    def place_note(self, pitch, vol=5, at=None):
        """Put a note at `pitch` on the current step, or on step `at`, one
        undo step: a step `at` past the sound's end grows it by rests to
        there (up to _ME_STEPS_MAX), and a rest or a silent step takes `vol`
        too, so the placed note is heard."""
        s = self.cur_sfx()
        if s is None or (at is not None and not 0 <= at < _ME_STEPS_MAX):
            return
        self._push_undo()
        s = self.cur_sfx()
        if at is not None:
            last = s.steps[-1] if s.steps else [_ME_REST, _ME_WAVE_MIN, _ME_VOL_MAX - 1]
            while len(s.steps) <= at:
                s.steps.append([_ME_REST, last[1], last[2]])
            self.step = at
        st = self.cur_step()
        st[0] = _me_clamp(int(pitch), _ME_PITCH_MIN, _ME_PITCH_MAX)
        if st[2] <= _ME_VOL_MIN:
            st[2] = _me_clamp(int(vol), _ME_VOL_MIN + 1, _ME_VOL_MAX)
        self._commit_op()

    def toggle_rest(self, default_pitch=57):
        """Toggle the current step between a rest and a real note. Leaving a rest
        restores `default_pitch` (A4=57 by default) so the kid hears something."""
        st = self.cur_step()
        if st is None:
            return
        self._push_undo()
        st = self.cur_step()
        if st[0] < 0:
            st[0] = _me_clamp(int(default_pitch), _ME_PITCH_MIN, _ME_PITCH_MAX)
        else:
            st[0] = _ME_REST
        self._commit_op()

    def cycle_wave(self, d=1):
        """Step the current step's waveform (square/triangle/saw/noise), wrapping."""
        st = self.cur_step()
        if st is None:
            return
        self._push_undo()
        st = self.cur_step()
        span = _ME_WAVE_MAX - _ME_WAVE_MIN + 1
        st[1] = _ME_WAVE_MIN + (st[1] - _ME_WAVE_MIN + d) % span
        self._commit_op()

    def nudge_vol(self, d):
        """Raise/lower the current step's volume (0=silent .. 7=loud), clamped."""
        st = self.cur_step()
        if st is None:
            return
        self._push_undo()
        st = self.cur_step()
        st[2] = _me_clamp(st[2] + d, _ME_VOL_MIN, _ME_VOL_MAX)
        self._commit_op()

    def cycle_vol(self, d=1):
        """Step the current step's volume with wraparound (7 -> 0), so a single
        tap-only button can cycle through every level (touch UI convenience)."""
        st = self.cur_step()
        if st is None:
            return
        self._push_undo()
        st = self.cur_step()
        span = _ME_VOL_MAX - _ME_VOL_MIN + 1
        st[2] = _ME_VOL_MIN + (st[2] - _ME_VOL_MIN + d) % span
        self._commit_op()

    def add_step(self):
        """Append a step (a copy of the current one, or a default) to the current SFX
        and move the cursor to it. Capped at _ME_STEPS_MAX."""
        s = self.cur_sfx()
        if s is None or len(s.steps) >= _ME_STEPS_MAX:
            return
        self._push_undo()
        s = self.cur_sfx()
        src = self.cur_step()
        new = list(src) if src is not None else [_ME_REST, _ME_WAVE_MIN, _ME_VOL_MAX - 1]
        s.steps.insert(self.step + 1, new)
        self.step += 1
        self._commit_op()

    def del_step(self):
        """Remove the current step (keeps at least one step so the grid never empties)."""
        s = self.cur_sfx()
        if s is None or len(s.steps) <= 1:
            return
        self._push_undo()
        s = self.cur_sfx()
        del s.steps[self.step]
        if self.step >= len(s.steps):
            self.step = len(s.steps) - 1
        self._commit_op()

    def move_step(self, d):
        """Reorder (#92): swap the current step with its neighbor d away (+1 right/
        later, -1 left/earlier) and move the cursor along with it. A no-op past
        either edge, mirroring add/del's "keep at least one" boundary style."""
        s = self.cur_sfx()
        if s is None:
            return
        j = self.step + d
        if not (0 <= j < len(s.steps)):
            return
        self._push_undo()
        s = self.cur_sfx()
        s.steps[self.step], s.steps[j] = s.steps[j], s.steps[self.step]
        self.step = j
        self._commit_op()

    # -- tempo / length ------------------------------------------------------
    def nudge_speed(self, d):
        """Change the playback speed of the ACTIVE object: the current SFX in the sfx
        view (steps/sec), the current track in the song view (slots/sec). Clamped."""
        obj = self.cur_sfx() if self.view == self.SFX_VIEW else self.cur_track()
        if obj is None:
            return
        self._push_undo(own=self.view == self.SFX_VIEW)
        obj = self.cur_sfx() if self.view == self.SFX_VIEW else self.cur_track()
        obj.speed = _me_clamp(obj.speed + d, _ME_SPEED_MIN, _ME_SPEED_MAX)
        self._commit_op()

    def set_name(self, name):
        """Name the current SFX (SPEC.md 8.1's optional label, cut to
        `audio.SFX_NAME_MAX`); an empty or blank name takes it off."""
        s = self.cur_sfx()
        if s is None:
            return
        name = str(name).strip()[:24] if name is not None else ""
        name = name or None
        if getattr(s, "name", None) == name:
            return
        self._push_undo(own=False)
        s.name = name
        self._commit_op()

    def toggle_loop(self):
        """Flip the loop flag of the active object (SFX in sfx view, track in song)."""
        obj = self.cur_sfx() if self.view == self.SFX_VIEW else self.cur_track()
        if obj is None:
            return
        self._push_undo(own=self.view == self.SFX_VIEW)
        obj = self.cur_sfx() if self.view == self.SFX_VIEW else self.cur_track()
        obj.loop = not obj.loop
        self._commit_op()

    # -- song (phrase) edits -------------------------------------------------
    def cur_slot_value(self):
        """The channel-0 SFX id at the cursor slot in the song view, or None.
        (Multi-channel rows show/edit channel 0 here; #170.)"""
        t = self.cur_track()
        if t is not None and 0 <= self.slot < len(t.pattern):
            return _me_row_id(t.pattern[self.slot])
        return None

    def _write_slot(self, t, i, val):
        """Write a slot's channel-0 SFX id, preserving a multi-channel row's
        other channels."""
        row = t.pattern[i]
        if isinstance(row, list) and row:
            row[0] = val
        else:
            t.pattern[i] = val

    def nudge_slot(self, d):
        """Point the current phrase slot at the next/previous SFX id, clamped to the
        bank's SFX range (you can only sequence effects that exist)."""
        t = self.cur_track()
        if t is None or not (0 <= self.slot < len(t.pattern)):
            return
        self._push_undo(own=False)
        hi = max(0, len(self.bank.sfx) - 1)
        cur = _me_row_id(t.pattern[self.slot])
        self._write_slot(t, self.slot, _me_clamp(cur + d, 0, hi))
        self._commit_op()
        self._picked(_me_row_id(t.pattern[self.slot]))

    def set_slot(self, sfx_id):
        """Set the current phrase slot to a specific SFX id (clamped to the bank)."""
        t = self.cur_track()
        if t is None or not (0 <= self.slot < len(t.pattern)):
            return
        self._push_undo(own=False)
        hi = max(0, len(self.bank.sfx) - 1)
        self._write_slot(t, self.slot, _me_clamp(int(sfx_id), 0, hi))
        self._commit_op()
        self._picked(_me_row_id(t.pattern[self.slot]))

    def _picked(self, sfx_id):
        """A slot set to `sfx_id`: that sound is the one picked, the sound
        view's and the next `add_slot`'s."""
        if sfx_id != self.sfx_idx and 0 <= sfx_id < len(self.bank.sfx):
            self.sfx_idx = sfx_id
            self.step = 0

    def slot_ends(self):
        """Whether the current slot's sound can go back and forward: the
        first sound has none before it, the last none after it."""
        v = self.cur_slot_value()
        if v is None:
            return (False, False)
        return (v > 0, v < len(self.bank.sfx) - 1)

    def add_slot(self):
        """A phrase slot after the cursor playing the picked sound (`sfx_idx`,
        the sound view's, or the last one a slot was set to), and move to it.
        A multi-channel row's slot is a row as wide, its other channels silent."""
        t = self.cur_track()
        if t is None or len(t.pattern) >= _ME_PATTERN_MAX:
            return
        self._push_undo(own=False)
        val = _me_clamp(self.sfx_idx, 0, max(0, len(self.bank.sfx) - 1))
        row = t.pattern[self.slot] if 0 <= self.slot < len(t.pattern) else None
        if isinstance(row, list) and len(row) > 1:
            val = [val] + [-1] * (len(row) - 1)
        t.pattern.insert(self.slot + 1, val)
        rs = getattr(t, "row_secs", None)
        if rs and self.slot < len(rs):   # keep per-row durations aligned (#170)
            rs.insert(self.slot + 1, rs[self.slot])
        self.slot += 1
        self._commit_op()

    def del_slot(self):
        """Remove the current phrase slot (keeps at least one so a track always plays)."""
        t = self.cur_track()
        if t is None or len(t.pattern) <= 1:
            return
        self._push_undo(own=False)
        del t.pattern[self.slot]
        rs = getattr(t, "row_secs", None)
        if rs and self.slot < len(rs):   # keep per-row durations aligned (#170)
            del rs[self.slot]
        if self.slot >= len(t.pattern):
            self.slot = len(t.pattern) - 1
        self._commit_op()

    def move_slot(self, d):
        """Reorder (#92): swap the current phrase slot with its neighbor d away
        (+1 later, -1 earlier), moving the cursor along. Mirrors move_step."""
        t = self.cur_track()
        if t is None:
            return
        j = self.slot + d
        if not (0 <= j < len(t.pattern)):
            return
        self._push_undo(own=False)
        t.pattern[self.slot], t.pattern[j] = t.pattern[j], t.pattern[self.slot]
        rs = getattr(t, "row_secs", None)
        if rs and self.slot < len(rs) and j < len(rs):
            rs[self.slot], rs[j] = rs[j], rs[self.slot]   # stay aligned (#170)
        self.slot = j
        self._commit_op()

    # -- the song's lanes (the full Music editor, docs/media/editor_2026-12) ----
    # A row of the song holds one sound a lane (a channel, `audio.CHANNELS`);
    # a slot is a lane's sound at a row. The song open is the view's song: a
    # slot picked (`select_slot`) makes its sound the one the step edits act
    # on, and a sound no slot is picked for stands alone (the sound view).
    def width(self, t=None):
        """The lanes the song holds: its widest row (music claims as many
        channels, from the top)."""
        t = t if t is not None else self.cur_track()
        if t is None:
            return 0
        w = 1
        for r in t.pattern:
            if isinstance(r, list) and len(r) > w:
                w = len(r)
        return w

    def lane_sound(self, i, lane, t=None):
        """Row `i`'s sound in lane `lane`, -1 where the slot is silent."""
        t = t if t is not None else self.cur_track()
        if t is None or not 0 <= i < len(t.pattern):
            return _ME_REST
        r = t.pattern[i]
        if isinstance(r, list):
            return r[lane] if lane < len(r) else _ME_REST
        return r if lane == 0 else _ME_REST

    def slot_sound(self):
        """The picked slot's sound, -1 where it is silent."""
        return self.lane_sound(self.slot, self.lane)

    def in_song(self):
        """Whether a slot is picked (the song view), not a sound alone."""
        return self.view == self.SONG_VIEW

    def _put(self, t, i, lane, sid):
        """Row `i`'s lane `lane` set to `sid`: the rows as wide as the
        widest lane that sounds, a one-lane song's rows plain ids."""
        w = max(self.width(t), lane + 1)
        if w > 1:
            for k in range(len(t.pattern)):
                r = t.pattern[k]
                r = list(r) if isinstance(r, list) else [r]
                while len(r) < w:
                    r.append(_ME_REST)
                t.pattern[k] = r
            t.pattern[i][lane] = sid
        else:
            t.pattern[i] = sid
        top = 0
        for r in t.pattern:
            if isinstance(r, list):
                for k in range(len(r) - 1, top, -1):
                    if r[k] >= 0:
                        top = k
                        break
        for k in range(len(t.pattern)):
            r = t.pattern[k]
            if isinstance(r, list):
                t.pattern[k] = r[0] if top == 0 else r[:top + 1]

    def uses(self, sid, t=None):
        """How many slots of the song play sound `sid`."""
        t = t if t is not None else self.cur_track()
        if t is None or sid < 0:
            return 0
        n = 0
        for r in t.pattern:
            if isinstance(r, list):
                for v in r:
                    if v == sid:
                        n += 1
            elif r == sid:
                n += 1
        return n

    def first_slot(self, sid):
        """The first slot playing `sid`: (row, lane), or None."""
        t = self.cur_track()
        if t is None or sid < 0:
            return None
        for i in range(len(t.pattern)):
            for lane in range(self.width(t)):
                if self.lane_sound(i, lane, t) == sid:
                    return (i, lane)
        return None

    def select_slot(self, i, lane, extend=False):
        """Pick row `i`'s slot in lane `lane` (the song view): its sound is
        the one the step edits act on. `extend`: the selection runs from
        the slot picked before to this one, in that lane."""
        m = self.slot_count()
        if not m:
            return
        i = _me_clamp(int(i), 0, m - 1)
        lane = _me_clamp(int(lane), 0, _ME_LANES - 1)
        if extend and self.view == self.SONG_VIEW and lane == self.lane:
            a = self._anchor if self._anchor is not None else self.slot
            self.sel = (lane, min(a, i), max(a, i)) if a != i else None
        else:
            self._anchor = i
            self.sel = None
        self.view = self.SONG_VIEW
        if (i, lane) != (self.slot, self.lane):
            self.step = 0
        self.slot = i
        self.lane = lane
        sid = self.lane_sound(i, lane)
        if sid >= 0 and sid != self.sfx_idx and sid < len(self.bank.sfx):
            self.sfx_idx = sid
            self.step = 0
        self._clamp()

    def pick_sound(self, sid):
        """A sound picked alone (the sound view): no slot."""
        if not 0 <= sid < len(self.bank.sfx):
            return
        if sid != self.sfx_idx or self.view != self.SFX_VIEW:
            self.step = 0
        self.view = self.SFX_VIEW
        self.sfx_idx = sid
        self.sel = None
        self._clamp()

    def selected(self):
        """The rows of the selection in the slot's lane (the slot's alone
        where none is made)."""
        if self.sel is not None and self.sel[0] == self.lane:
            return list(range(self.sel[1], self.sel[2] + 1))
        return [self.slot] if self.slot_count() else []

    def assign(self, sid):
        """The selected slots play sound `sid` (-1: silent), one undo step."""
        t = self.cur_track()
        if t is None or not -1 <= sid < len(self.bank.sfx):
            return
        self._begin()
        for i in self.selected():
            self._put(t, i, self.lane, sid)
        self.view = self.SONG_VIEW
        if sid >= 0:
            self.sfx_idx = sid
            self.step = 0
        self._end()

    def into_slot(self):
        """The sound alone into the slot last picked, a row added where the
        song has none."""
        sid = self.sfx_idx
        if self.cur_track() is None:
            return
        self._begin()
        if not self.slot_count():
            self.cur_track().pattern.append(_ME_REST)
        self.sel = None
        self.assign(sid)
        self._end()

    def add_row(self):
        """A row after the last, every lane silent, its slot in the lane
        picked; one undo step."""
        t = self.cur_track()
        if t is None or len(t.pattern) >= _ME_PATTERN_MAX:
            return
        self._begin()
        w = self.width(t)
        t.pattern.append([_ME_REST] * w if w > 1 else _ME_REST)
        rs = getattr(t, "row_secs", None)
        if rs:
            rs.append(rs[-1])
        self.view = self.SONG_VIEW
        self.slot = len(t.pattern) - 1
        self.sel = None
        self._anchor = self.slot
        self._end()

    def append_sound(self, sid):
        """A row after the last playing sound `sid` in the lane picked, its
        other lanes silent, its slot picked; one undo step."""
        if self.cur_track() is None or not 0 <= sid < len(self.bank.sfx):
            return
        self._begin()
        self.add_row()
        self.assign(sid)
        self._end()

    def new_into(self):
        """A new sound of one rest step, appended to the bank and played by
        the selected slots, picked to edit; one undo step. Its index, or
        None where the bank is full."""
        if self.cur_track() is None or len(self.bank.sfx) >= _ME_BANK_MAX:
            return None
        s = self._new_sfx()
        if s is None:
            return None
        self._begin()
        self.bank.sfx.append(s)
        n = len(self.bank.sfx) - 1
        self.assign(n)
        self._end()
        return n

    def _dup(self, sid):
        """A copy of sound `sid` appended to the bank, named after it ("Lead
        2"): its index, or None where the bank is full."""
        if not 0 <= sid < len(self.bank.sfx) or len(self.bank.sfx) >= _ME_BANK_MAX:
            return None
        s = self.bank.sfx[sid]
        dup = self._new_sfx()
        if dup is None:
            return None
        dup.steps = [list(st) for st in s.steps]
        dup.speed = s.speed
        dup.loop = s.loop
        dup.loop_start = getattr(s, "loop_start", 0)
        dup.filters = getattr(s, "filters", 0)
        dup.clip = getattr(s, "clip", None)
        if dup.clip is not None:
            dup.steps = []
            dup.pcm = s.pcm
        dup.name = self._copy_name(s, sid)
        self.bank.sfx.append(dup)
        return len(self.bank.sfx) - 1

    def _copy_name(self, s, sid):
        base = getattr(s, "name", None)
        if base:
            head, _sp, tail = base.rpartition(" ")
            if head and tail.isdigit():
                base = head
        else:
            base = "Sound %d" % (sid + 1)
        names = [getattr(x, "name", None) for x in self.bank.sfx]
        n = 2
        while ("%s %d" % (base, n))[:_ME_NAME_MAX] in names:
            n += 1
        return ("%s %d" % (base, n))[:_ME_NAME_MAX]

    def make_copy(self):
        """The slot's own copy of its sound: appended, named after it, the
        slot playing it and it picked (`copied`, which the UI flashes); one
        undo step. The copy's index, or None."""
        sid = self.slot_sound()
        if self.view != self.SONG_VIEW or sid < 0:
            return None
        self._begin()
        n = self._dup(sid)
        if n is not None:
            self._put(self.cur_track(), self.slot, self.lane, n)
            self.sfx_idx = n
            self.step = 0
            self.copied = n
        self._end()
        return n

    def make_copies(self):
        """Each sound of the selected slots copied once, those slots playing
        the copy; one undo step."""
        t = self.cur_track()
        if t is None or self.view != self.SONG_VIEW:
            return
        rows = self.selected()
        self._begin()
        made = {}
        for i in rows:
            sid = self.lane_sound(i, self.lane, t)
            if sid < 0:
                continue
            if sid not in made:
                made[sid] = self._dup(sid)
            if made[sid] is not None:
                self._put(t, i, self.lane, made[sid])
        n = self.slot_sound()
        if n >= 0:
            self.sfx_idx = n
            self.step = 0
            self.copied = n
        self._end()

    def copy_slots(self):
        """The selected slots' sounds to the clipboard."""
        rows = self.selected()
        if rows:
            self._clip = ("slots", [self.lane_sound(i, self.lane) for i in rows])

    def paste_slots(self):
        """The copied slots from the picked one on, in its lane, rows added
        where they run past the song's end; one undo step."""
        t = self.cur_track()
        if t is None or self._clip is None or self._clip[0] != "slots":
            return
        self._begin()
        for k, sid in enumerate(self._clip[1]):
            i = self.slot + k
            if i >= len(t.pattern):
                if len(t.pattern) >= _ME_PATTERN_MAX:
                    break
                w = self.width(t)
                t.pattern.append([_ME_REST] * w if w > 1 else _ME_REST)
                rs = getattr(t, "row_secs", None)
                if rs:
                    rs.append(rs[-1])
            if sid < len(self.bank.sfx):
                self._put(t, i, self.lane, sid)
        self.view = self.SONG_VIEW
        self._end()

    def delete_slots(self):
        """The selected slots silent; one undo step."""
        self.assign(_ME_REST)

    # -- a sound deleted -------------------------------------------------------
    def plays(self, sid):
        """How many slots of every song play sound `sid`."""
        n = 0
        for t in self.bank.music:
            n += self.uses(sid, t)
        return n

    def _blank(self, i):
        """Whether sound `i` holds nothing and no slot plays it: no name, no
        recording, every step a rest."""
        s = self.bank.sfx[i]
        if getattr(s, "name", None) or getattr(s, "clip", None) is not None or self.plays(i):
            return False
        for st in s.steps:
            if st[0] >= 0:
                return False
        return True

    def delete_sound(self, sid=None):
        """Sound `sid` (the open one by default) emptied in place, as a new
        sound is, and every song's slot that plays it silent; every other
        sound keeps its number, since a cart's code and its songs name
        sounds by it. The bank's last sound goes instead, and with it the
        empty ones before it that no slot plays (the first always stays).
        One undo step."""
        bank = self.bank
        sid = self.sfx_idx if sid is None else sid
        n = len(bank.sfx)
        fresh = self._new_sfx() if 0 <= sid < n else None
        if fresh is None:
            return
        drop = sid if sid == n - 1 and sid > 0 else n
        while drop < n and drop > 1 and self._blank(drop - 1):
            drop -= 1
        s = bank.sfx[sid]
        clip = getattr(s, "clip", None)
        if clip and clip not in self._takes:
            self._takes[clip] = s.pcm
        tracks = [k for k in range(len(bank.music)) if self.uses(sid, bank.music[k])]
        self._push_undo(list(range(drop, n)) if drop < n else [sid], tracks, own=False)
        for t in bank.music:
            for i in range(len(t.pattern)):
                for lane in range(self.width(t)):
                    if self.lane_sound(i, lane, t) == sid:
                        self._put(t, i, lane, _ME_REST)
        s.steps = fresh.steps
        s.speed = fresh.speed
        s.loop = fresh.loop
        s.loop_start = 0
        s.filters = 0
        s.name = None
        s.clip = None
        s.pcm = None
        while len(bank.sfx) > drop:
            bank.sfx.pop()
        for k in [sid] + list(range(drop, n)):
            self.shared.pop(k, None)
        if self.mark is not None and self.mark[0] == sid:
            self.mark = None
        self.step = 0
        self._clamp()
        self._commit_op()

    # -- a shared sound's once-only ask ---------------------------------------
    def asks(self):
        """Whether an edit of the slot's sound must ask first: it plays in
        more than one slot and its ask was never answered."""
        if self.view != self.SONG_VIEW or self._batch:
            return False
        sid = self.slot_sound()
        return sid >= 0 and sid == self.sfx_idx and sid not in self.shared and self.uses(sid) > 1

    def answer(self, every):
        """The ask answered for the slot's sound: All (`every`) edits it in
        every slot, Just this one gives the slot its own copy at each edit."""
        sid = self.slot_sound()
        if sid >= 0:
            self.shared[sid] = "all" if every else "one"

    def _own_copy(self):
        """Inside an edit's undo step: where the slot's shared sound was
        answered Just this one, the slot takes its own copy first."""
        if self.view != self.SONG_VIEW:
            return
        sid = self.slot_sound()
        if sid < 0 or sid != self.sfx_idx or self.shared.get(sid) != "one" or self.uses(sid) < 2:
            return
        n = self._dup(sid)
        if n is not None:
            self._put(self.cur_track(), self.slot, self.lane, n)
            self.sfx_idx = n
            self.copied = n

    # -- a step's values, a sound's rate and loop, the song's tempo ----------
    def set_wave(self, wv):
        """The step's wave."""
        st = self.cur_step()
        if st is None or st[1] == wv:
            return
        self._push_undo()
        st = self.cur_step()
        st[1] = _me_clamp(int(wv), _ME_WAVE_MIN, _ME_WAVE_MAX)
        self._commit_op()

    def set_vol(self, v):
        """The step's volume, 0 (silent) to 7."""
        st = self.cur_step()
        v = _me_clamp(int(v), _ME_VOL_MIN, _ME_VOL_MAX)
        if st is None or st[2] == v:
            return
        self._push_undo()
        self.cur_step()[2] = v
        self._commit_op()

    def set_fx(self, f):
        """The step's effect (`audio.FX_*`, 0 none)."""
        st = self.cur_step()
        f = _me_clamp(int(f), 0, 7)
        if st is None or (st[3] if len(st) > 3 else 0) == f:
            return
        self._push_undo()
        st = self.cur_step()
        chord = st[4:]              # a chord step's intervals stay (SPEC.md 8.1)
        del st[3:]
        if f or chord:
            st.append(f)
        st += chord
        self._commit_op()

    def set_chord(self, lo, hi):
        """The step a chord step (SPEC.md 8.1): voices `lo` and `hi`
        semitones over its note (0 none, at most 15); none and none, a plain
        step again."""
        st = self.cur_step()
        lo = _me_clamp(int(lo), 0, _ME_CHORD_MAX)
        hi = _me_clamp(int(hi), 0, _ME_CHORD_MAX)
        if st is None or self.chord() == (lo, hi):
            return
        self._push_undo()
        st = self.cur_step()
        f = st[3] if len(st) > 3 else 0
        del st[3:]
        chord = [lo, hi] if hi else [lo] if lo else []
        if f or chord:
            st.append(f)
        st += chord
        self._commit_op()

    def chord(self):
        """The step's chord: its two voices' intervals, (0, 0) for none."""
        st = self.cur_step()
        if st is None:
            return (0, 0)
        return (st[4] if len(st) > 4 else 0, st[5] if len(st) > 5 else 0)

    def set_waves(self, wv):
        """Every step of the sound on wave `wv`, one undo step."""
        s = self.cur_sfx()
        wv = _me_clamp(int(wv), _ME_WAVE_MIN, _ME_WAVE_MAX)
        if s is None or not s.steps or all(st[1] == wv for st in s.steps):
            return
        self._push_undo()
        for st in self.cur_sfx().steps:
            st[1] = wv
        self._commit_op()

    # -- a run of steps: the mark, insert, delete, copy, paste -----------------
    def mark_steps(self, d):
        """The run of steps grown `d` steps on from the cursor (the cursor
        moving, the run's other end staying where it was first marked)."""
        n = self.step_count()
        if not n:
            return
        if self.mark is None or self.mark[0] != self.sfx_idx:
            self.mark = (self.sfx_idx, self.step)
        self.step = _me_clamp(self.step + d, 0, n - 1)

    def run(self):
        """The marked run of steps (first, last), the cursor's step alone
        where no run is marked."""
        m = self.mark
        if m is None or m[0] != self.sfx_idx or not self.step_count():
            return (self.step, self.step)
        a = _me_clamp(m[1], 0, self.step_count() - 1)
        return (min(a, self.step), max(a, self.step))

    def insert_step(self):
        """A rest at the cursor, the steps from it on one later (up to
        _ME_STEPS_MAX); the loop's start moves with its step."""
        s = self.cur_sfx()
        if s is None or len(s.steps) >= _ME_STEPS_MAX or getattr(s, "clip", None) is not None:
            return
        self._push_undo()
        s = self.cur_sfx()
        k = _me_clamp(self.step, 0, len(s.steps))
        src = s.steps[k] if k < len(s.steps) else s.steps[-1] if s.steps else None
        s.steps.insert(k, [_ME_REST, src[1] if src else _ME_WAVE_MIN, src[2] if src else _ME_VOL_MAX - 1])
        if s.loop and getattr(s, "loop_start", 0) > k:
            s.loop_start += 1
        self.mark = None
        self.step = k
        self._commit_op()

    def delete_steps(self):
        """The marked run of steps (the cursor's alone) taken out, the steps
        after it one run earlier; a sound keeps at least one step."""
        s = self.cur_sfx()
        if s is None or len(s.steps) <= 1:
            return
        a, b = self.run()
        b = min(b, a + len(s.steps) - 2)
        self._push_undo()
        s = self.cur_sfx()
        del s.steps[a:b + 1]
        ls = getattr(s, "loop_start", 0)
        if s.loop and ls > a:
            s.loop_start = max(a, ls - (b + 1 - a))
        self.mark = None
        self.step = _me_clamp(a, 0, len(s.steps) - 1)
        self._commit_op()

    def copy_steps(self):
        """The marked run of steps (the cursor's alone) to the clipboard."""
        s = self.cur_sfx()
        if s is None or not s.steps:
            return
        a, b = self.run()
        self._clip = ("steps", [list(st) for st in s.steps[a:b + 1]])

    def steps_copied(self):
        """How many steps the clipboard holds, 0 for none."""
        return len(self._clip[1]) if self._clip is not None and self._clip[0] == "steps" else 0

    def paste_steps(self):
        """The copied steps over the sound's from the cursor on, the sound
        grown where they run past its end (up to _ME_STEPS_MAX); one undo
        step."""
        s = self.cur_sfx()
        if s is None or not self.steps_copied() or getattr(s, "clip", None) is not None:
            return
        self._push_undo()
        s = self.cur_sfx()
        k = self.step
        for st in self._clip[1]:
            if k >= _ME_STEPS_MAX:
                break
            if k < len(s.steps):
                s.steps[k] = list(st)
            else:
                s.steps.append(list(st))
            k += 1
        self.mark = (self.sfx_idx, self.step) if k - 1 > self.step else None
        self.step = k - 1
        self._commit_op()

    # -- a pointer's stroke: its notes one undo step ---------------------------
    def begin_stroke(self):
        """Open a stroke: the edits until `end_stroke` are one undo step,
        the slot's own copy made first where its ask said Just this one."""
        self._begin()
        self._own_copy()

    def end_stroke(self):
        self._end()

    def set_rate(self, v):
        """The sound's Rate: its steps a second."""
        s = self.cur_sfx()
        v = _me_clamp(int(v), _ME_SPEED_MIN, _ME_SPEED_MAX)
        if s is None or s.speed == v:
            return
        self._push_undo()
        self.cur_sfx().speed = v
        self._commit_op()

    def nudge_tempo(self, d):
        """The song's Tempo a row a second faster (`d` > 0) or slower
        (`tempo_nudged`)."""
        v = self.tempo_nudged(d)
        if v is not None:
            self.set_tempo(v)

    def tempo_nudged(self, d):
        """The Tempo a nudge faster (`d` > 0) or slower sets, None where it
        changes nothing: one that is not a whole number (Editor Junior's
        song plays a row in more than a second) steps to the whole number
        past it, one under the slowest stays as it stands when slowed, and
        the fastest stays when sped up."""
        t = self.cur_track()
        if t is None:
            return None
        s = t.speed
        v = min(_ME_SPEED_MAX, int(s) + 1 if d > 0 else int(s) - (1 if s == int(s) else 0))
        return v if v >= _ME_SPEED_MIN and v != s else None

    def set_tempo(self, v):
        """The song's Tempo: its rows a second."""
        t = self.cur_track()
        v = _me_clamp(int(v), _ME_SPEED_MIN, _ME_SPEED_MAX)
        if t is None or t.speed == v:
            return
        self._begin()
        t.speed = v
        self._end()

    def set_loop_start(self, n):
        """The sound loops from step `n` (0 the whole)."""
        s = self.cur_sfx()
        if s is None or not s.steps:
            return
        n = _me_clamp(int(n), 0, len(s.steps) - 1)
        if s.loop and getattr(s, "loop_start", 0) == n:
            return
        self._push_undo()
        s = self.cur_sfx()
        s.loop = True
        s.loop_start = n
        self._commit_op()

    def loop_sound(self):
        """The sound's loop on (the whole sound) or off."""
        s = self.cur_sfx()
        if s is None:
            return
        self._push_undo()
        s = self.cur_sfx()
        s.loop = not s.loop
        if s.loop:
            s.loop_start = 0
        self._commit_op()

    def row_secs(self, i):
        """How long row `i` lasts in seconds (0: held until it is stopped)."""
        t = self.cur_track()
        if t is None:
            return 0.25
        rs = getattr(t, "row_secs", None)
        if rs and 0 <= i < len(rs):
            return rs[i]
        return 1.0 / t.speed

    def heard(self, i, s=None):
        """The steps row `i` hears of sound `s` (the open one): the row's
        time at the sound's Rate, every step where the row is held."""
        s = s if s is not None else self.cur_sfx()
        if s is None:
            return 0
        secs = self.row_secs(i)
        if secs <= 0:
            return len(s.steps)
        return max(1, int(secs * s.speed + 0.5))

    def no_channel(self):
        """The rows (first and last, from 0) a game sound finds no channel
        free at: where the song fills all four lanes."""
        t = self.cur_track()
        if t is None or self.width(t) < _ME_LANES:
            return []
        out = []
        for i in range(len(t.pattern)):
            if self.lane_sound(i, _ME_LANES - 1, t) >= 0:
                if out and out[-1][1] == i - 1:
                    out[-1][1] = i
                else:
                    out.append([i, i])
        return out

    # -- copy / paste (#92) ---------------------------------------------------
    def copy(self):
        """Copy the item under the cursor to the internal clipboard: the current
        step (a [pitch, wave, vol] list) in the sfx view, the current slot's SFX id
        in the song view. In-RAM only, device-identical -- no OS clipboard."""
        if self.view == self.SFX_VIEW:
            st = self.cur_step()
            if st is not None:
                self._clip = ("step", list(st))
        else:
            v = self.cur_slot_value()
            if v is not None:
                self._clip = ("slot", v)

    def paste(self):
        """Paste the clipboard over the item under the cursor. A no-op if nothing
        was copied yet, or the clipboard holds the other view's kind of item
        (a copied step can't paste into a song slot and vice versa)."""
        if self._clip is None:
            return
        kind, val = self._clip
        if self.view == self.SFX_VIEW and kind == "step":
            st = self.cur_step()
            if st is None:
                return
            self._push_undo()
            st = self.cur_step()
            st[0], st[1], st[2] = val
            self._commit_op()
        elif self.view == self.SONG_VIEW and kind == "slot":
            t = self.cur_track()
            if t is None or not (0 <= self.slot < len(t.pattern)):
                return
            self._push_undo(own=False)
            hi = max(0, len(self.bank.sfx) - 1)
            t.pattern[self.slot] = _me_clamp(int(val), 0, hi)
            self._commit_op()

    # -- whole-object duplicate (#92) ------------------------------------------
    def duplicate_sfx(self):
        """Duplicate the WHOLE current SFX (steps/speed/loop) into a fresh bank
        slot APPENDED at the end, and select the copy. Appended -- never inserted
        mid-bank -- because a bank index is a cross-referenced id: song pattern
        slots store raw SFX indices and cart code calls sfx(n) by the same
        integer, so an insert would silently retarget every later reference
        (every other grow path here appends for the same reason). The per-item
        duplicate (a new step seeded from the current one) already exists as
        add_step; this is the bank-level "clone this effect"."""
        s = self.cur_sfx()
        if s is None or len(self.bank.sfx) >= _ME_BANK_MAX:
            return
        dup = self._new_sfx()
        if dup is None:
            return
        self._begin()
        dup.steps = [list(st) for st in s.steps]
        dup.speed = s.speed
        dup.loop = s.loop
        dup.loop_start = getattr(s, "loop_start", 0)
        dup.name = getattr(s, "name", None)
        dup.clip = getattr(s, "clip", None)
        if dup.clip is not None:
            dup.steps = []
            dup.pcm = s.pcm
        self.bank.sfx.append(dup)
        self.sfx_idx = len(self.bank.sfx) - 1
        self.step = 0
        self._clamp()
        self._end()

    def add_clip(self, pcm, name=None):
        """A recording as a new sound (SPEC.md 8.4): a clip SFX APPENDED (the
        duplicate_sfx rule) under a clip file no sound names, its PCM marked
        for the next save, and selected; one undo step. False where the bank
        is full or already names its eight clip files."""
        bank = self.bank
        if len(bank.sfx) >= _ME_BANK_MAX or len(bank.clip_files()) >= 8:
            return False
        s = self._new_sfx()
        if s is None:
            return False
        self._begin()
        s.steps = []
        s.clip = bank.free_clip(self._takes)
        s.pcm = pcm
        s.name = name
        self._takes[s.clip] = pcm
        bank.sfx.append(s)
        bank.unsaved.add(s.clip)
        self.view = self.SFX_VIEW
        self.sfx_idx = len(bank.sfx) - 1
        self.step = 0
        self.dirty = True
        self._clamp()
        self._end()
        return True

    def change(self, sfx, tracks, fn):
        """`fn()` changes the sounds `sfx` and the songs `tracks` (by index)
        and may append sounds: one undo step (Editor Junior's Music page)."""
        self._push_undo(sfx, tracks, own=False)
        fn()
        self._commit_op()

    def recut_clip(self, pcm):
        """Record over the current clip: its sound keeps its place in the
        bank, so sfx(n) and every song row still play it, and takes a clip
        file no sound names (the one it leaves still holds what a journal
        undo brings back); one undo step. False where it is not a clip."""
        s = self.cur_sfx()
        if s is None or getattr(s, "clip", None) is None or self.view != self.SFX_VIEW:
            return False
        if s.clip and s.clip not in self._takes:
            self._takes[s.clip] = s.pcm
        self._push_undo()
        s.clip = self.bank.free_clip(self._takes)
        s.pcm = pcm
        self._takes[s.clip] = pcm
        self.bank.unsaved.add(s.clip)
        self._commit_op()
        return True

    def duplicate_track(self):
        """Duplicate the WHOLE current SONG (track: pattern/speed/loop) into a
        fresh bank slot APPENDED at the end, and select the copy. Mirrors
        duplicate_sfx (same append-only rule: music(n) calls index the bank)."""
        t = self.cur_track()
        if t is None or len(self.bank.music) >= _ME_BANK_MAX:
            return
        dup = self._new_track()
        if dup is None:
            return
        self._begin()
        dup.pattern = _me_copy_pattern(t.pattern)
        dup.speed = t.speed
        dup.loop = t.loop
        rs = getattr(t, "row_secs", None)
        dup.row_secs = list(rs) if rs else None
        self.bank.music.append(dup)
        self.track_idx = len(self.bank.music) - 1
        self.slot = 0
        self._clamp()
        self._end()

    # -- bounded in-editor undo/redo (#92, on the #111 op-history core) --------
    # An op is a before/after pair of snapshots ("m"): the cursor (the view,
    # the sound, the step, the song, the row and the lane), the bank's counts
    # and the objects the edit may touch -- the sound and the song open, and
    # any sound the edit appended. Undo writes the before back (dropping what
    # was appended), redo the after; both put the cursor back where the edit
    # was made. Navigation is not tracked.
    def _cursor(self):
        return [self.view, self.sfx_idx, self.step, self.track_idx, self.slot, self.lane]

    def _snap_sfx(self, i):
        s = self.bank.sfx[i]
        return [i, [list(st) for st in s.steps], s.speed, s.loop, getattr(s, "loop_start", 0),
                getattr(s, "name", None), getattr(s, "clip", None), getattr(s, "filters", 0)]

    def _snap_track(self, i):
        t = self.bank.music[i]
        rs = getattr(t, "row_secs", None)
        return [i, _me_copy_pattern(t.pattern), t.speed, t.loop, list(rs) if rs else None]

    def _snapshot(self, sfx=None, tracks=None):
        """The cursor, the bank's counts and the objects named (by default
        the open sound and the open song), JSON as the journal keeps it."""
        bank = self.bank
        if sfx is None:
            sfx = (self.sfx_idx,)
        if tracks is None:
            tracks = (self.track_idx,)
        return ["m", self._cursor(), len(bank.sfx), len(bank.music),
                [self._snap_sfx(i) for i in sfx if 0 <= i < len(bank.sfx)],
                [self._snap_track(i) for i in tracks if 0 <= i < len(bank.music)]]

    def _snapshot_of(self, pre):
        """The objects `pre` names as they stand now, with every sound and
        song appended since and the open ones."""
        bank = self.bank
        sfx = [it[0] for it in pre[4]]
        for i in list(range(pre[2], len(bank.sfx))) + [self.sfx_idx]:
            if i not in sfx:
                sfx.append(i)
        tracks = [it[0] for it in pre[5]]
        for i in list(range(pre[3], len(bank.music))) + [self.track_idx]:
            if i not in tracks:
                tracks.append(i)
        return self._snapshot(sfx, tracks)

    def _restore(self, snap):
        """Write a snapshot back over the bank: its counts (what was appended
        since dropped, what it holds appended again), its objects, and the
        cursor where the edit was made."""
        bank = self.bank
        _m, cur, n_sfx, n_tracks, sfx, tracks = snap
        while len(bank.sfx) > n_sfx:
            bank.sfx.pop()
        while len(bank.sfx) < n_sfx:
            s = self._new_sfx()
            if s is None:
                return
            s.steps = []
            bank.sfx.append(s)
        while len(bank.music) > n_tracks:
            bank.music.pop()
        while len(bank.music) < n_tracks:
            t = self._new_track()
            if t is None:
                return
            bank.music.append(t)
        for i, steps, speed, loop, loop_start, name, clip, filters in sfx:
            if not 0 <= i < len(bank.sfx):
                continue
            obj = bank.sfx[i]
            obj.steps = [list(st) for st in steps]
            obj.speed = speed
            obj.loop = loop
            obj.loop_start = loop_start
            obj.name = name
            obj.filters = filters
            if clip != getattr(obj, "clip", None) or (clip is not None and obj.pcm is None):
                obj.clip = clip
                if clip in self._takes:
                    obj.pcm = self._takes[clip]
                    bank.unsaved.add(clip)
        for i, pattern, speed, loop, rs in tracks:
            if not 0 <= i < len(bank.music):
                continue
            obj = bank.music[i]
            obj.pattern = _me_copy_pattern(pattern)
            obj.speed = speed
            obj.loop = loop
            obj.row_secs = list(rs) if rs else None
        (self.view, self.sfx_idx, self.step, self.track_idx, self.slot, self.lane) = cur
        self._clamp()

    def _push_undo(self, sfx=None, tracks=None, own=True):
        """Stash the pre-edit snapshot (#111). Called by every
        content-mutating method BEFORE it changes anything; `_commit_op()`
        (called AFTER the mutation) closes the pair out into one History op.
        Inside a batch (`_begin`) the batch's own pair records it."""
        if self._batch:
            return
        self._pre_op = self._snapshot(sfx, tracks)
        if own:
            self._own_copy()

    def _commit_op(self):
        """Close out a _push_undo()-opened edit: the objects' state now
        against the stashed pre-edit snapshot, one #111 op where it changed.
        Always marks dirty and tells the bank it moved (AudioBank.rev)."""
        self.dirty = True
        self.bank.touch()
        if self._batch:
            return
        pre = self._pre_op
        self._pre_op = None
        if pre is None:
            return
        post = self._snapshot_of(pre)
        if _me_moved(pre, post):
            self._hist.record([json.dumps(pre), json.dumps(post)])

    def _begin(self):
        """Open a batch: the edits until `_end` are one undo step."""
        if not self._batch:
            self._pre_op = self._snapshot()
        self._batch += 1

    def _end(self):
        self._batch -= 1
        if not self._batch:
            self._commit_op()

    # undo/redo/can_* are OpHistoryMixin's over self._hist (#111).

    def _hist_after_step(self):
        self.bank.touch()           # undo/redo edit the bank too (AudioBank.rev)
