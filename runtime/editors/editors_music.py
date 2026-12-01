# Map (grep -n a name to jump there):
#   _MusicOps                     the op codec: a before/after snapshot pair per edit
#   MusicEditor                   the tracker core over a cart's AudioBank: views and cursor
#   MusicEditor.set_name          a sound's optional name (SPEC.md 8.1), an undo step
#   MusicEditor.copy              copy and paste a step or a slot
#   MusicEditor.duplicate_sfx     a whole sound or track appended as a copy
#   MusicEditor.add_clip          a recording appended as a sound, and recut_clip one recorded over (SPEC.md 8.4)
#   MusicEditor._snapshot         what one undo step records
"""MusicEditor (#50/#92) -- the tracker-style step editor over a cart's
AudioBank; undo/redo rides the
shared #111 op-history core (runtime/editors/op_history.py)."""

from op_history import History, OpCodec, OpHistoryMixin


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
    so a whole-object snapshot pair stays small (a handful of ints + one short
    list) and is trivially invertible: apply() replays doc._restore(new),
    invert() replays doc._restore(old). Both halves are captured AT RECORD
    TIME (right after the edit, in MusicEditor._commit_op), so undo/redo are
    correct even when the cursor has since wandered to a different SFX/track
    (the #92 object-switch case) -- no lazy re-snapshot needed, unlike the
    older UndoRedoMixin hooks this replaces."""

    def apply(self, doc, op):          # redo -> the recorded NEW state
        doc._restore(op[1])
        doc.dirty = True               # replay = content change (clean-tab guard)

    def invert(self, doc, op):         # undo -> the recorded OLD state
        doc._restore(op[0])
        doc.dirty = True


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
                    snapshot PAIRS of just the ACTIVE object's editable fields
                    (steps/pattern + speed + loop): `_push_undo()` stashes the
                    pre-edit snapshot, the content-mutating call runs, then
                    `_commit_op()` diffs against the post-edit state and records
                    one op if it actually changed. Switching which SFX/track is
                    active, or duplicating one, is navigation, not a tracked edit
                    (a recording added, `add_clip`, is one: an "sfxs" pair of
                    the bank's sounds' count) -- undo only walks back through what was DONE to the object
                    currently open, restoring the object + cursor + view the edit
                    happened in (so an undo after `select_sfx` still finds its way
                    back, and a subsequent redo can't land on the wrong object --
                    both halves are baked into the op at record time). A fresh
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
        self._hist = History(self, _MusicOps(), max_undo=_ME_UNDO_MAX)
        self._pre_op = None       # pending pre-edit snapshot from _push_undo(), #111
        self._takes = {}          # clip file -> its PCM, each recorded or recorded over (undo's)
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
        """A fresh music track with one slot pointing at SFX 0."""
        if self._track_factory is not None:
            t = self._track_factory()
        elif self.bank.music:
            t = type(self.bank.music[0])()
        else:
            return None
        if not t.pattern:
            t.pattern = [0]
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
                self.bank.sfx.append(s)
                self.dirty = True
        self.sfx_idx = _me_clamp(target, 0, max(0, len(self.bank.sfx) - 1))
        self.step = 0
        self._clamp()

    def select_track(self, d):
        """Step the edited-track index by d; past the end appends a fresh track."""
        target = self.track_idx + d
        if target >= len(self.bank.music):
            t = self._new_track()
            if t is not None:
                self.bank.music.append(t)
                self.dirty = True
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
        st[0] = _me_clamp(st[0] + d, _ME_PITCH_MIN, _ME_PITCH_MAX)
        self._commit_op()

    def set_pitch(self, pitch):
        """Set the current step to an explicit pitch (a semitone index, or <0 rest)."""
        st = self.cur_step()
        if st is None:
            return
        self._push_undo()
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
        span = _ME_WAVE_MAX - _ME_WAVE_MIN + 1
        st[1] = _ME_WAVE_MIN + (st[1] - _ME_WAVE_MIN + d) % span
        self._commit_op()

    def nudge_vol(self, d):
        """Raise/lower the current step's volume (0=silent .. 7=loud), clamped."""
        st = self.cur_step()
        if st is None:
            return
        self._push_undo()
        st[2] = _me_clamp(st[2] + d, _ME_VOL_MIN, _ME_VOL_MAX)
        self._commit_op()

    def cycle_vol(self, d=1):
        """Step the current step's volume with wraparound (7 -> 0), so a single
        tap-only button can cycle through every level (touch UI convenience)."""
        st = self.cur_step()
        if st is None:
            return
        self._push_undo()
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
        self._push_undo()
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
        self._push_undo()
        s.name = name
        self._commit_op()

    def toggle_loop(self):
        """Flip the loop flag of the active object (SFX in sfx view, track in song)."""
        obj = self.cur_sfx() if self.view == self.SFX_VIEW else self.cur_track()
        if obj is None:
            return
        self._push_undo()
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
        self._push_undo()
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
        self._push_undo()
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
        self._push_undo()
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
        self._push_undo()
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
        self._push_undo()
        t.pattern[self.slot], t.pattern[j] = t.pattern[j], t.pattern[self.slot]
        rs = getattr(t, "row_secs", None)
        if rs and self.slot < len(rs) and j < len(rs):
            rs[self.slot], rs[j] = rs[j], rs[self.slot]   # stay aligned (#170)
        self.slot = j
        self._commit_op()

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
            st[0], st[1], st[2] = val
            self._commit_op()
        elif self.view == self.SONG_VIEW and kind == "slot":
            t = self.cur_track()
            if t is None or not (0 <= self.slot < len(t.pattern)):
                return
            self._push_undo()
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
        self.dirty = True
        self._clamp()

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
        pre = ("sfxs", len(bank.sfx), self.sfx_idx, self.step, None)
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
        bank.touch()
        self._clamp()
        self._hist.record([pre, ("sfxs", len(bank.sfx), self.sfx_idx, 0, s.to_dict())])
        return True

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
        dup.pattern = _me_copy_pattern(t.pattern)
        dup.speed = t.speed
        dup.loop = t.loop
        rs = getattr(t, "row_secs", None)
        dup.row_secs = list(rs) if rs else None
        self.bank.music.append(dup)
        self.track_idx = len(self.bank.music) - 1
        self.slot = 0
        self.dirty = True
        self._clamp()

    # -- bounded in-editor undo/redo (#92, on the #111 op-history core) --------
    # Scoped to the ACTIVE object's own editable fields (steps/pattern + speed +
    # loop, and an SFX's name) -- a snapshot pair per content edit, depth _ME_UNDO_MAX. Navigation
    # (which SFX/track is selected) and whole-object duplicate are NOT tracked;
    # only what was actually done to an object is undoable, and undoing restores
    # the view + object + cursor the edit happened in.
    def _snapshot(self):
        """Capture the active object's mutable fields + the cursor pointing at it,
        or None if there is nothing to snapshot (an empty bank)."""
        if self.view == self.SFX_VIEW:
            obj = self.cur_sfx()
            if obj is None:
                return None
            return ("sfx", self.sfx_idx, [list(st) for st in obj.steps],
                    obj.speed, obj.loop, self.step, getattr(obj, "name", None),
                    getattr(obj, "clip", None))
        obj = self.cur_track()
        if obj is None:
            return None
        rs = getattr(obj, "row_secs", None)
        return ("song", self.track_idx, _me_copy_pattern(obj.pattern),
                obj.speed, obj.loop, self.slot, list(rs) if rs else None)

    def _snapshot_of(self, snap):
        """Snapshot the CURRENT state of the object a popped undo/redo entry names
        (its kind + bank idx) -- NOT whatever object the editor happens to be
        showing. undo/redo push this onto the opposite stack, so the pair is
        always a true before/after of the SAME object even when the kid walked
        the selection elsewhere between the edit and the undo. The cursor
        recorded is the live one when that object is still active, else the
        popped entry's (best available -- _restore clamps it anyway)."""
        kind, idx, _data, _speed, _loop, cursor = snap[:6]
        if kind == "sfx":
            if not (0 <= idx < len(self.bank.sfx)):
                return None
            obj = self.bank.sfx[idx]
            if self.view == self.SFX_VIEW and self.sfx_idx == idx:
                cursor = self.step
            return ("sfx", idx, [list(st) for st in obj.steps],
                    obj.speed, obj.loop, cursor, getattr(obj, "name", None),
                    getattr(obj, "clip", None))
        if not (0 <= idx < len(self.bank.music)):
            return None
        obj = self.bank.music[idx]
        if self.view == self.SONG_VIEW and self.track_idx == idx:
            cursor = self.slot
        rs = getattr(obj, "row_secs", None)
        return ("song", idx, _me_copy_pattern(obj.pattern), obj.speed,
                obj.loop, cursor, list(rs) if rs else None)

    def _restore(self, snap):
        """Write a _snapshot() tuple back over the bank + re-point the cursor;
        an "sfxs" one (add_clip's) is the bank's sounds' count, the one past
        the fewer appended (from its dict, its PCM the take's) or dropped."""
        if snap[0] == "sfxs":
            self._restore_count(snap)
            return
        kind, idx, data, speed, loop, cursor = snap[:6]
        if kind == "sfx":
            if not (0 <= idx < len(self.bank.sfx)):
                return
            obj = self.bank.sfx[idx]
            obj.steps = [list(st) for st in data]
            obj.speed = speed
            obj.loop = loop
            if len(snap) > 6:
                obj.name = snap[6]
            if len(snap) > 7 and snap[7] != getattr(obj, "clip", None):
                obj.clip = snap[7]
                if snap[7] in self._takes:
                    obj.pcm = self._takes[snap[7]]
                    self.bank.unsaved.add(snap[7])
            self.view = self.SFX_VIEW
            self.sfx_idx = idx
            self.step = cursor
        else:
            if not (0 <= idx < len(self.bank.music)):
                return
            obj = self.bank.music[idx]
            obj.pattern = _me_copy_pattern(data)
            obj.speed = speed
            obj.loop = loop
            obj.row_secs = list(snap[6]) if snap[6] else None
            self.view = self.SONG_VIEW
            self.track_idx = idx
            self.slot = cursor
        self._clamp()

    def _restore_count(self, snap):
        _kind, n, idx, cursor, entry = snap
        sfx = self.bank.sfx
        if len(sfx) == n + 1 and entry is None:
            sfx.pop()
        elif len(sfx) == n - 1 and entry is not None:
            s = self._new_sfx()
            if s is None:
                return
            s.steps = []
            s.loop = entry.get("loop", False)
            s.filters = entry.get("filters", 0)
            s.name = entry.get("name")
            s.clip = entry.get("clip")
            s.pcm = self._takes.get(s.clip)
            sfx.append(s)
            if s.clip in self._takes:
                self.bank.unsaved.add(s.clip)
        self.view = self.SFX_VIEW
        self.sfx_idx = idx
        self.step = cursor
        self._clamp()

    def _push_undo(self):
        """Stash the active object's pre-edit snapshot (#111). Called by every
        content-mutating method BEFORE it changes anything; `_commit_op()`
        (called AFTER the mutation) closes the pair out into one History op."""
        self._pre_op = self._snapshot()

    def _commit_op(self):
        """Close out a _push_undo()-opened edit: diff the active object's
        CURRENT state against the stashed pre-edit snapshot (via _snapshot_of,
        which re-derives the live cursor for that SAME object -- the pair is a
        true before/after even though nothing walked away in between) and
        record one #111 op iff it actually changed. Called at the end of every
        content-mutating method in place of a bare `self.dirty = True`; always
        marks dirty regardless (mirrors the old unconditional set)."""
        pre = self._pre_op
        self._pre_op = None
        self.dirty = True
        # Tell backends that hold a parsed copy of this bank (libmoy on the
        # device and the web runner) that it moved -- see AudioBank.rev.
        self.bank.touch()
        if pre is None:
            return
        post = self._snapshot_of(pre)
        if post is not None and post != pre:
            self._hist.record([pre, post])

    # undo/redo/can_* are OpHistoryMixin's over self._hist (#111).

    def _hist_after_step(self):
        self.bank.touch()           # undo/redo edit the bank too (AudioBank.rev)
