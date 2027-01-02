# Map (grep -n a name to jump there):
#   op_bytes             what an op costs in memory
#   OpCodec              what a surface supplies: apply, and invert or snapshot
#   text_diff_op         two texts as one op
#   TextEditCodec        code and written text
#   SwapCodec            a document replaced whole
#   ConfigCodec          the config cards
#   History              one document's steps: record, undo, redo
#   History.saved        the place it stood at when a step was written
#   History.opened       where a reopened document stands in the card's history
#   OpHistoryMixin       undo and redo for an app with one History
#
# Universal op-history core (#111 Phase 1): ONE undo/redo primitive shared by
# every editor and Desk Lab app -- the in-RAM half of the keyframe+ops model.
#
# The console has two persistence layers that keep full-file SNAPSHOTS as the
# source of truth (the per-project journal, moy_journal; the user-file sidecars,
# moy_carts). This module is the fine-grained layer that lives BETWEEN snapshots:
# a `History` per open document accumulates the small, JSON-able ops a surface
# emits (a paint stroke, a sheet cell commit, a writer typing burst), gives the
# surface undo/redo over them WITHOUT any I/O, and hands the batch of ops since
# the last commit to a persistence adapter where one is wired (a user file's
# sidecar segment). A project's saves are the journal's steps instead, which the
# History marks at the places the document stood at (`saved`, `undone`).
#
# MicroPython-safe by construction (this freezes onto both device builds): plain
# classes, no dataclasses, no typing imports -- just lists and dicts. Ops must be
# JSON-able tuples/dicts of ints/strings so they survive the round-trip through
# the persistence layer unchanged.
#
# Two undo strategies, chosen per codec:
#   * INVERT (preferred): the codec knows how to reverse an op in place
#     (paint carries pre-image spans, sheets the old cell value, writer the
#     deleted/inserted text). undo() just calls codec.invert(doc, op) -- O(op).
#   * REPLAY-FROM-KEYFRAME (fallback): the codec can't cheaply invert, but it can
#     snapshot/restore the whole doc. undo() restores the session base snapshot
#     and re-applies every remaining op. Correct for any op, at O(n) per undo.
# A codec supplies apply(doc, op) always, plus EITHER invert(doc, op) OR the
# snapshot(doc)/restore(doc, snap) pair. History picks invert when present.
#
# Granularity + caps are the surface's job (chunk typing on pause, coalesce a
# drag into one stroke op); History only enforces the segment cap: once
# MAX_OPS_PER_SEGMENT ops have accumulated since the last persisted keyframe,
# needs_keyframe() goes True so the adapter writes a fresh full snapshot instead
# of an ever-growing op tail (bounding replay cost + sidecar size).

import json

MAX_OPS_PER_SEGMENT = 256   # >= this many ops since the last keyframe -> force one

# Block size text_diff_op strides its common-prefix/suffix scan in (#183). The
# trade is one slice allocation per block against one interpreted loop iteration
# per byte; 256 keeps both small on an 18KB doc (~72 blocks, ~18KB of temporary
# slices total) and the per-byte tail bounded to one block.
_DIFF_STEP = 256

# What an Editor tab's steps hold together, in RAM (`op_bytes`): past it the
# oldest go, and undo goes on in the journal from the state before the oldest left.
UNDO_BYTES = 64 * 1024


def op_bytes(op):
    """What `op` holds of a board's heap, near enough: a string's bytes, a
    list's or a dict's cells and what they hold. A long list is of one kind."""
    if isinstance(op, str):
        return 24 + len(op)
    if isinstance(op, dict):
        return 24 + sum([8 + op_bytes(k) + op_bytes(op[k]) for k in op])
    if not isinstance(op, (list, tuple)):
        return 0                        # a small int, a bool or None is its cell
    n = len(op)
    if n > 16:
        return 24 + n * (4 + op_bytes(op[0]))
    return 24 + sum([4 + op_bytes(x) for x in op])


class OpCodec(object):
    """The per-editor adapter `History` drives. Duck-typed, not enforced -- a
    codec is any object with these methods; subclassing is optional and only
    documents intent. Required:

        apply(doc, op)          re-apply `op` to `doc` (used by redo, and by the
                                replay-fallback undo). Mutates `doc` in place.

    Then EITHER (invert path, preferred):

        invert(doc, op)         reverse `op`'s effect on `doc` in place, using the
                                pre-image data carried in `op`.

    OR (replay-from-keyframe fallback):

        snapshot(doc) -> blob   a JSON-able, standalone copy of `doc`'s full state.
        restore(doc, blob)      reset `doc` to a snapshot() blob, in place.

    Supplying invert AND snapshot/restore is fine: invert drives undo (cheap),
    and snapshot() is still used to persist keyframes. `op` values must be small
    JSON-able tuples/dicts of ints/strings (MicroPython-safe, frozen on device).

    A document whose saved text may differ from the file it was read from (none,
    a sparse config) also answers `rev(doc)`, what moves with every change to
    it, recorded or not (`History.exact`)."""

    def apply(self, doc, op):
        raise NotImplementedError("OpCodec.apply")


def _has(codec, name):
    fn = getattr(codec, name, None)
    return callable(fn)


# -- shared text-burst codec (Code editor tab + Writer app, #111) -------------
# Both surfaces edit the SAME CodeEditor buffer core and want the SAME undo grain
# (one op per typing/delete BURST). The diff + codec live here so neither owns a
# private copy -- op_history is already the one shared module (the alternative is
# a grab-bag helper file the spec warns against).

def text_diff_op(before, after):
    """The smallest ("edit", pos, deleted, inserted) turning `before` into
    `after` -- a common-prefix/suffix diff over two text snapshots, so one op
    carries a whole typing/delete burst's net change. `pos` is a CHARACTER
    offset (TextEditCodec slices doc.text() with it) and the two strings make
    invert a trivial swap (ints/strings only -- MicroPython-safe, frozen on
    device). Returns None for a no-op pair.

    SCANNED IN BYTE SPACE ON PURPOSE. MicroPython stores str as UTF-8, so `s[i]`
    walks from the start of the string to find the i-th character -- a
    character-indexed prefix/suffix scan is therefore O(n^2) THERE while looking
    perfectly linear on CPython, where indexing is O(1). Measured on glass
    (#183): one autosave of Brick Siege's 18.5KB main.py sat in this function
    for 36 SECONDS with the whole console frozen, which read as a device hang
    and got blamed on the SD/panel bus (the SD write in that same commit was
    472ms). bytes indexing is O(1) on both runtimes, so scan the encoded forms
    and convert back once at the end."""
    bb = before.encode("utf-8")
    ba = after.encode("utf-8")
    lb = len(bb)
    la = len(ba)
    n = min(lb, la)
    # ...and SKIPPED IN CHUNKS. Byte space made the scan O(n), but it was still
    # one INTERPRETED iteration per byte: measured on glass after the first fix,
    # 18.5KB of main.py cost ~380ms per autosave (a visible hitch on every typing
    # pause, in the editor a kid lives in). A slice compare is one C-level memcmp,
    # so stride through in _DIFF_STEP blocks and let the per-byte loop run only
    # inside the single block that differs: ~n/256 + 256 iterations instead of n.
    i = 0
    step = _DIFF_STEP
    while i + step <= n and bb[i:i + step] == ba[i:i + step]:
        i += step
    while i < n and bb[i] == ba[i]:
        i += 1
    # Never cut a multi-byte character in half: back the boundary onto a lead
    # byte (continuation bytes are 0b10xxxxxx). A no-op for ASCII -- which is
    # every cart today -- but a diff that split a codepoint would hand the undo
    # journal an op whose slices don't decode.
    while i and i < n and (bb[i] & 0xC0) == 0x80:
        i -= 1
    max_suffix = n - i
    j = 0
    while j + step <= max_suffix and bb[lb - j - step:lb - j] == ba[la - j - step:la - j]:
        j += step
    while j < max_suffix and bb[lb - 1 - j] == ba[la - 1 - j]:
        j += 1
    while j and (bb[lb - j] & 0xC0) == 0x80:
        j -= 1
    deleted = bb[i:lb - j]
    inserted = ba[i:la - j]
    if not deleted and not inserted:
        return None
    # pos must be a CHARACTER offset. For pure ASCII (byte length == character
    # length) the byte offset already IS it, so the common path skips the
    # decode entirely; a non-ASCII doc pays one linear decode, not a quadratic
    # scan.
    pos = i if len(bb) == len(before) else len(bb[:i].decode("utf-8"))
    return ("edit", pos, deleted.decode("utf-8"), inserted.decode("utf-8"))


def _place_text_offset(doc, off):
    """Land a text-buffer doc's caret at an absolute flat-text offset -- used
    after apply()/invert() rewrite the buffer via set_text() (which resets
    row/col to the top). Newline counting + the doc's own public goto_row(), no
    reach into private row/col-offset helpers."""
    text = doc.text()
    off = max(0, min(len(text), off))
    row = text.count("\n", 0, off)
    col = off - (text.rfind("\n", 0, off) + 1)
    doc.goto_row(row, col)


def _replace_text(doc, pos, cut, put):
    """`cut` at flat offset `pos` of a text-buffer doc's text replaced by
    `put`, the caret after it. set_text() takes a doc's view (its top/left,
    the CodeEditor's) to the first line; it goes back where it was and moves
    only as far as the caret needs to be in it, so an undo or a redo leaves
    the lines in view where they were."""
    text = doc.text()
    top = getattr(doc, "top", None)
    left = getattr(doc, "left", 0)
    doc.set_text(text[:pos] + put + text[pos + len(cut):])
    if top is not None:
        doc.top, doc.left = top, left
    _place_text_offset(doc, pos + len(put))
    doc.dirty = True                # set_text cleared it: the text goes to the next save


class TextEditCodec(OpCodec):
    """OpCodec over any text-buffer doc exposing text()/set_text()/goto_row()
    (the shared CodeEditor) -- one op is a whole typing/delete BURST's net effect
    ("edit", pos, deleted, inserted) as flat character offsets into the doc's
    joined text. apply() and invert() are the SAME shape with deleted/inserted
    swapped, so invert never needs a base snapshot -- History picks the (preferred)
    invert path automatically. snapshot() backs History.keyframe() only (the
    sidecar's full-text keyframe blob when the segment cap trips); undo itself
    never calls it. Used by the Code editor tab (#111 phase 4) and the Writer app
    (phase 3)."""

    def apply(self, doc, op):
        _, pos, deleted, inserted = op
        _replace_text(doc, pos, deleted, inserted)

    def invert(self, doc, op):
        _, pos, deleted, inserted = op
        _replace_text(doc, pos, inserted, deleted)

    def rev(self, doc):
        return getattr(doc, "edits", None)

    def snapshot(self, doc):
        return doc.text()


class SwapCodec(OpCodec):
    """Undo by snapshot: an op is a mutable list whose last item is a copy of
    the part of the doc an edit changes, taken before the edit. Undo and redo
    both swap it with what the doc holds there (`doc.swap(op)` puts op[-1]
    back and answers what it replaced), so the op always holds the other side
    of the step (a story's slides)."""

    def apply(self, doc, op):
        op[-1] = doc.swap(op)

    invert = apply


class ConfigCodec(OpCodec):
    """OpCodec for the CONFIG tab (#111 phase 4): an op is `{"k":key,"o":old,
    "n":new}` -- one field's old/new value, a single-cell codec shape
    (invert is O(1): write `o`/`n` straight back). The doc is the Project
    itself (config lives directly in `doc.config`, a plain dict -- there is no
    separate ConfigEditor instance the way paint/map/scene/music each have
    one, so no editor-identity guard is needed; `Project.reset_config_history`
    re-baselines whenever the live dict is replaced wholesale). `{"m":1,...}`
    is the manifest's title and author, which the same page edits."""

    def apply(self, doc, op):
        self._put(doc, op, op["n"])

    def invert(self, doc, op):
        self._put(doc, op, op["o"])

    def rev(self, doc):
        c = doc.cart
        return json.dumps([doc.config, c.get("title"), c.get("author")])

    def _put(self, doc, op, v):
        if "m" in op:
            doc.set_meta(v)
        else:
            doc.config[op["k"]] = v


class History(object):
    """One per open document. In-RAM undo/redo over the ops a surface records,
    plus the pending batch a persistence adapter drains at commit time.

    The undo FLOOR is the session base (the doc as it was when History was
    constructed) -- walking past it is the persistence layer's job (load the
    previous keyframe + replay its segment), exactly as the journal already
    documents ("finer, in-session undo stays in the editor's RAM")."""

    def __init__(self, doc, codec, max_ops=MAX_OPS_PER_SEGMENT, max_undo=None,
                 persisted=True, max_cost=None):
        self.doc = doc
        self.codec = codec
        # False: no adapter drains flush(), so no op queues for it.
        self.persisted = persisted
        self.max_ops = int(max_ops) if max_ops else MAX_OPS_PER_SEGMENT
        # An OPTIONAL hard bound on the in-RAM undo stack DEPTH (device RAM is
        # scarce -- the paint/map editors keep a bounded ring, #90/#91): once more
        # than max_undo ops sit on the undo stack the OLDEST is dropped, so recent
        # edits stay undoable while older ones fall back to the persistence layer's
        # snapshots. Sound only with an INVERT codec (a replay codec re-applies
        # from the session base, so it must keep EVERY op); None (the default) =
        # unbounded -- the segment cap alone governs (keyframes bound what persists).
        self.max_undo = int(max_undo) if max_undo else None
        # ...and one on the bytes the ops held cost, `record`'s `cost` each.
        # An undone op is held as it was, so the two stacks are one budget.
        self.max_cost = max_cost
        self._costs = []                # each op's of `_undo`...
        self._ahead = []                # ...and of `_redo`
        # The document's state is its place among the edits made (`_pos`), and
        # `_marks` the journal's steps saved at them, (place, step, whether this
        # document made that step or was held against it) oldest first
        # (`saved`, `at`, `sure`).
        self._pos = 0
        self._marks = []
        # Whether its first place is another document than the store holds
        # (`ProjectStore.apart`): None till its first save asks.
        self.apart = None
        self._left = False              # edits were made over an undone step
        self.walked = False             # undone or redone since it was last saved
        self._rev = None                # the codec's `rev` as that left it
        self._out = []                  # places being saved (`saving`), oldest first
        self._undo = []                 # applied ops, oldest .. newest (the undo stack)
        self._redo = []                 # undone ops (newest first pop) -> redo
        self._pending = []              # ops recorded since the last flush()
        self._since_keyframe = 0        # ops persisted since the last keyframe (cap gate)
        self.gen = 0                    # moves with every record, undo, redo and clear
        self._invert = _has(codec, "invert")
        if not self._invert:
            if not (_has(codec, "snapshot") and _has(codec, "restore")):
                raise ValueError(
                    "OpCodec needs invert() or snapshot()+restore() for undo")
            # Replay fallback: capture the session-base snapshot up front. The doc
            # is at its committed/open state here (record() is called AFTER the
            # surface applies each op, so we must baseline before the first op).
            self._base = codec.snapshot(doc)
        else:
            self._base = None

    # -- recording -------------------------------------------------------------

    def record(self, op, cost=None):
        """Push `op` (the surface has ALREADY applied it to the doc): grow the
        undo stack, clear the redo stack (a new action forks the timeline --
        the Google-Docs rule), and queue it for the next flush(). No I/O.
        `cost`: the bytes it holds, where it shares some with the op before
        it (`op_bytes` for None)."""
        self.gen += 1
        self._move_on()
        self._undo.append(op)
        if self.max_cost:
            self._costs.append(op_bytes(op) if cost is None else cost)
        if self._redo:
            self._redo = []
            self._ahead = []
        self._cap_undo()
        if self.persisted:
            self._pending.append(op)
            self._since_keyframe += 1
        return op

    def _cap_undo(self):
        """Enforce the optional bounds: drop the OLDEST undo op(s) past max_undo
        of them (the paint/map RAM ring, #90/#91) or past max_cost bytes, never
        the newest. A no-op with neither -- the default unbounded History."""
        over = max(0, len(self._undo) - self.max_undo) if self.max_undo else 0
        if self.max_cost:
            held = sum(self._costs) + sum(self._ahead)
            for i in range(len(self._undo) - 1):
                if i >= over and held <= self.max_cost:
                    break
                held -= self._costs[i]
                over = max(over, i + 1)
            del self._costs[:over]
        del self._undo[:over]

    # -- the saved steps (the journal's, moy_journal.py) ------------------------

    def _move_on(self):
        """The document at a place of its own: the steps saved at places the
        edits before this one had undone are gone."""
        while self._marks and self._marks[-1][0] > self._pos:
            self._marks.pop()
            self._left = True
        for t in self._out:
            if t[0] > self._pos:
                t[1] = False
        self._pos += 1

    def saved(self, step):
        """The document as it stands is the journal's new `step`: what lay
        ahead of it there is gone."""
        m = self._marks
        while m and m[-1][0] >= self._pos:
            m.pop()
        m.append((self._pos, step, True))
        self._left = self.walked = False

    def saving(self):
        """The document as it stands is being saved by the store's saver: the
        token `took` takes once it says the step."""
        t = [self._pos, True, self.strayed()]
        self._out.append(t)
        self._left = self.walked = False
        return t

    def took(self, t, step):
        """What `saving` answered `t` for is the journal's new `step`, or with
        0 the step it stood at already. None: the save failed, and the
        document is saved over that step still."""
        self._out.remove(t)
        m = self._marks
        if step is None:
            self.walked = self.walked or t[2]
        elif t[1]:                      # no edit has left that place behind
            own = step != 0
            if step == 0 and m and m[-1][0] < t[0]:
                step = m[-1][1]
            if step:
                while m and m[-1][0] >= t[0]:
                    m.pop()
                m.append((t[0], step, own))

    def at(self):
        """The newest step saved at or before where the document stands, or
        None: a step the edits after it were undone back to, or past."""
        for i in range(len(self._marks) - 1, -1, -1):
            if self._marks[i][0] <= self._pos:
                return self._marks[i][1]
        return None

    def knows(self):
        """Whether the step its document was made from is known."""
        return bool(self._marks)

    def stands(self):
        """The document is what a step saved already: its place is that one's."""
        s = self.at()
        if s is not None and self._marks[-1][0] < self._pos:
            self._marks.append((self._pos, s, False))
        self._left = self.walked = False

    def opened(self, step):
        """The files are as the journal's `step` left them, and the document
        was made from them, unless a step is known already: its first place is
        that step's, or where the document was another than theirs (`apart`)
        one after it, an edit not saved yet."""
        if not self._marks:
            self._marks.append((-1 if self.apart else 0, step, False))

    def undone(self):
        """The step to save the document over: `at`, where an undo or a redo
        brought it there or edits went on from there; None where it goes on
        from the last one saved."""
        return self.at() if self.strayed() else None

    def strayed(self):
        """Whether it was undone or redone since it was last saved, edited on
        from there or not."""
        return self._left or self.walked

    def edited(self):
        """Whether it holds edits made since it was last saved."""
        return self._left or self._pos > (self._marks[-1][0] if self._marks else 0)

    def between(self):
        """Whether it stands at no saved step's place."""
        for m in self._marks:
            if m[0] == self._pos:
                return False
        return bool(self._marks) or self._pos != 0

    def exact(self):
        """Whether an undo or a redo left it at a saved step's place and
        nothing has touched it since: it is that step's to the edit, whatever
        its text says."""
        return self._rev is not None and not self.between() and self._untouched()

    def sure(self, held=None):
        """Whether the step of the place it stands at is its own: one it
        saved, or whose text it was held against (`held`: it is now)."""
        for i, m in enumerate(self._marks):
            if m[0] == self._pos:
                if held:
                    self._marks[i] = (m[0], m[1], True)
                return bool(held) or m[2]
        return False

    def back(self):
        """Whether it stands where undo and redo left it, edited no further:
        a walk of the journal goes on from `at`, and what it holds needs no
        save first."""
        return (self.walked and not self._left and bool(self._marks)
                and self._untouched() and (self.between() or self.sure()))

    def owed(self):
        """The undone edits ahead of it, where the newest of them is in RAM
        alone: a walk out of the History would lose it."""
        top = self._pos + len(self._redo)
        if (not self._left and self._marks and self._marks[-1][0] >= top
                or not self._untouched()):
            return 0
        return len(self._redo)

    def branched(self):
        """Whether the journal's steps ahead are another branch's, which its
        own newest edits, saved yet or not, have left: no redo goes on there."""
        return self._left or self.back() and self.between()

    def _untouched(self):
        """Nothing changed it past the History since the last undo or redo,
        where its codec can tell."""
        return self._rev is None or self._rev == self.codec.rev(self.doc)

    def _walked(self):
        self.walked = True
        self._rev = self.codec.rev(self.doc) if _has(self.codec, "rev") else None

    # -- undo / redo -----------------------------------------------------------

    def rewrite(self, fn):
        """Every op held replaced by `fn(op)`: the document's own addresses
        moved (a map grown wider)."""
        new = {}                        # an op waiting for flush is the undo stack's own
        for ops in (self._undo, self._redo, self._pending):
            for i in range(len(ops)):
                k = id(ops[i])
                if k not in new:
                    new[k] = (ops[i], fn(ops[i]))
                ops[i] = new[k][1]
        if self.max_cost:
            self._costs = [op_bytes(o) for o in self._undo]
            self._ahead = [op_bytes(o) for o in self._redo]
            self._cap_undo()

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo(self):
        """Reverse the newest op on the doc and move it to the redo stack.
        Returns the op, or None at the floor (nothing to undo)."""
        if not self._undo:
            return None
        self.gen += 1
        self._pos -= 1
        op = self._undo.pop()
        if self._invert:
            self.codec.invert(self.doc, op)
        else:
            # Replay: reset to the session base, re-apply everything still on the
            # undo stack (i.e. all ops EXCEPT the one just popped).
            self.codec.restore(self.doc, self._base)
            for o in self._undo:
                self.codec.apply(self.doc, o)
        self._walked()
        self._redo.append(op)
        if self.max_cost:
            self._ahead.append(self._costs.pop())
        # Net-cancel an op that hasn't been persisted yet, so a record-then-undo
        # inside one commit window never ships the cancelled op. Ops recorded
        # BEFORE the last flush are out of _pending's scope -- the adapter's
        # snapshot at each commit is their source of truth (as the spec says).
        if self._pending and self._pending[-1] is op:
            self._pending.pop()
            if self._since_keyframe > 0:
                self._since_keyframe -= 1
        return op

    def redo(self):
        """Re-apply the most recently undone op and move it back to the undo
        stack. Returns the op, or None (nothing to redo)."""
        if not self._redo:
            return None
        self.gen += 1
        self._pos += 1
        op = self._redo.pop()
        self.codec.apply(self.doc, op)
        self._walked()
        self._undo.append(op)
        if self.max_cost:
            self._costs.append(self._ahead.pop())
        self._cap_undo()
        if self.persisted:
            self._pending.append(op)
            self._since_keyframe += 1
        return op

    # -- persistence seam (drained by the adapter at commit time) --------------

    def flush(self):
        """Hand the batch of ops recorded since the last flush() to the caller
        and clear it. Returns a list (possibly empty). The adapter embeds this in
        a journal commit line's additive `ops` field, or appends it as a
        user-file sidecar segment. No I/O here -- the adapter owns the write."""
        batch = self._pending
        self._pending = []
        return batch

    def peek(self):
        """The pending batch WITHOUT draining it (for a can-commit check)."""
        return list(self._pending)

    def needs_keyframe(self):
        """True once >= max_ops ops have accumulated since the last persisted
        keyframe: the adapter should write a fresh full snapshot rather than
        appending yet another segment (bounds replay cost + on-disk size)."""
        return self._since_keyframe >= self.max_ops

    def mark_keyframe(self):
        """The adapter calls this right after it persists a full keyframe: the
        op-since-keyframe counter resets, so the cap gate reflects only the ops
        that will ride on TOP of the new snapshot."""
        self._since_keyframe = 0

    def keyframe(self):
        """A JSON-able full snapshot of the live doc for the adapter to persist
        as a keyframe, or None when the codec can't snapshot (invert-only codecs
        that never keyframe in RAM -- the persistence layer keeps its own
        full-file snapshots regardless)."""
        if _has(self.codec, "snapshot"):
            return self.codec.snapshot(self.doc)
        return None

    # -- reopen seam (rebuild undo depth from a persisted sidecar/journal) -----

    # -- lifecycle -------------------------------------------------------------

    def clear(self):
        """Drop all in-RAM history (a fresh open / a discard). Re-baselines the
        replay snapshot to the doc's current state."""
        self.gen += 1
        self._move_on()
        self._undo = []
        self._redo = []
        self._costs = []
        self._ahead = []
        self._pending = []
        self._since_keyframe = 0
        if not self._invert:
            self._base = self.codec.snapshot(self.doc)

    def afresh(self):
        """The document is as another editor saved it: no step of this one's,
        and no edit to save."""
        self.clear()
        self.apart = None
        self._marks = []
        self._pos = 0
        self._left = self.walked = False
        self._rev = None
        for t in self._out:
            t[1] = False                # a save on its way is of a place left behind

    def seed(self, ops):
        """Rebuild undo DEPTH from ops the persistence layer already has on disk
        (a reopened document's flattened sidecar/journal segments, oldest ..
        newest) -- NOT fresh edits: appends straight onto the undo stack and the
        keyframe-since counter, but never touches `_pending`/`_redo` (these ops
        are already committed; re-flushing them would double-write the sidecar,
        and there is nothing to redo into a session that just started). The doc
        itself is assumed already loaded at the state these ops produce (the
        adapter's normal load path), so seed() never calls apply() -- it only
        makes undo() able to walk back through them. Call once, right after
        construction, before any record(). A no-op for an empty/None list."""
        if not ops:
            return
        self.gen += 1
        self._undo.extend(ops)
        self._since_keyframe += len(ops)


class OpHistoryMixin:
    """The undo/redo FACADE shared by the History-keeping editor cores
    (Paint/Map #90/#91, Scene #85, Music #92, Blocks #93): the can_undo/
    can_redo delegates, the `_undo`/`_redo` op-stack proxies tests inspect,
    and the one undo()/redo() skeleton -- each returns True iff a step was
    taken. Five hand-copies of these dozen lines lived in the core modules
    (and had begun to vary in whether redo closed an open gesture).

    A core sets `self._hist` (a History) in __init__ and overrides:
      * _hist_before()     -- close/seal any open gesture so a just-made edit
                              is the step's target (Map's open batch, Scene's
                              open drag, Blocks' pending seal); default no-op.
      * _hist_after_step() -- runs after a TAKEN step (Music re-stamps
                              AudioBank.rev so parsed copies reload).
    """

    @property
    def _undo(self):
        return self._hist._undo

    @property
    def _redo(self):
        return self._hist._redo

    def can_undo(self):
        return self._hist.can_undo()

    def can_redo(self):
        return self._hist.can_redo()

    def _hist_before(self):
        pass

    def _hist_after_step(self):
        pass

    def undo(self):
        """Revert the last recorded edit; True iff a step was taken."""
        self._hist_before()
        took = self._hist.undo() is not None
        if took:
            self._hist_after_step()
        return took

    def redo(self):
        """Re-apply the last undone edit; True iff a step was taken."""
        self._hist_before()
        took = self._hist.redo() is not None
        if took:
            self._hist_after_step()
        return took
