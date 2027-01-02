# Map (grep -n a name to jump there):
#   HistoryRouter                     the Editor's one UNDO/REDO pair over every tab
#   HistoryRouter.active_history      the active tab's in-RAM op history
#   HistoryRouter.code_burst_open     the Code tab's typing burst
#   HistoryRouter.bar_undo_bits       the bar cache key's RAM-only dims
#   HistoryRouter.undo                undo: the tab's op, else the journal
#   HistoryRouter.can_both            the two dims of one journal read
#   HistoryRouter.active_tab_files    the journal files a tab walks
#   HistoryRouter._journal_walk       a journal undo or redo, reloaded
#   HistoryRouter.take_step           one journal step of some files, shown first
#   HistoryRouter.settle              ...and its files written
#   HistoryRouter.reload_files        the open cart's files adopted again
#   HistoryRouter.idle_tick           the typing-idle autosave (a read-only project's refusal)
"""The #111 UNDO ROUTER (#209 landing E) -- `Workstation.history`.

One bar pair -- UNDO and REDO in the Editor's lent top-bar zone -- has to mean
the right thing on seven tabs, over two completely different undo mechanisms,
without the kid ever learning that there are two. That routing is what this
object is: the last collaborator the architecture doc carves out, and the one
it told to have its own design pass first.

## The two mechanisms, and the order they are asked in

  1. The FINE-GRAINED in-RAM ops (`op_history.History`): a paint stroke, a map
     drag, a typed burst, a block edit, a scene placement, a music pitch tweak,
     a config field. Each Editor tab keeps its own stack; `Project._HISTORY_TABS`
     is the registry that maps the active `menu_view` to it, so a stale editor
     from a tab the kid left is never consulted.
  2. The DURABLE journal (`moy_journal`): what every save made of its files,
     walked one save at a time.

`undo()` seals whatever edit is still open, unwinds (1) while it has anything,
and falls through to (2). A save leaves (1) as it is and marks the place the
document stood at (`History.saved`), so an undo past it still goes edit by edit,
and Redo with it. The edits are held to a budget of bytes (`UNDO_BYTES`), the
oldest going first. Where (1) ends (`_journal_walk`), the walk goes on from the
step the History says the document stands at (`History.at`), or to it where
the document is past it: each saved state once, none again that RAM went
through, and no entry of the undone states'. Edits no save has seen are saved
as they were first, so Redo comes back to them. A step is shown from its texts
(`take_step`, `reload_files`), its tabs with a fresh History, and its files are
written at the tab's quiet moment or before anything else is (`settle`): a card
takes longer to write one than a press may.

A change the store refused is in RAM alone, and (2) has no step of it: no walk
goes past one (`_held_back`), and the arrow is dark till it is saved. What
something else wrote into a file since the Editor read it is a step of (2)
before a save goes over it (`_Step._meet`, project_store.py).

## The walk is SCOPED to the active tab's files

`active_tab_files()` is the #111 owner decision: the journal walk sees only the
file(s) the tab in front of the kid owns, so an undo on Sprites never reverts
the Code tab's newest commit and REDO only lights up where something is
actually ahead. A step is taken whole, with every file its save wrote. The
Blocks tab walks a PAIR, `blocks.json` and the main file it makes, and so does
the Code tab of a cart with blocks: they go together, which is also how a
graduated cart's read-only Blocks tab reaches the graduating commit whose rider
un-graduates it.

## The Desk Lab apps and a cart's editor handle are NOT routed here

They keep their own `History` on their own object and their own persistence
(`files/.history/` op sidecars, a different mechanism from the per-project
journal). This object resolves the ACTIVE EDITOR surface only; the bar pair it
serves is unreachable outside the Editor. Nothing here should grow an app case
-- an app that wants undo implements it where its document lives.

## The typing burst is the document's; its ops are kept here

A code burst opens on the first edit and closes -- ONE net-diff op -- at the
edges the document draws (native/moy_uitree/moy_uitree_doc.h's runs: a word's
end, Enter, a caret moved between edits, and each paste, cut or line verb
whole), which hand the op here (`record_code_op`), and on the autosave
debounce and an undo press, which take it (`close_code_burst`). The pre-image
and the diff are the document's C; the History the op goes into is this
router's.

## The two warm paths, and why neither is a forward

`idle_tick()` runs every frame from `Workstation.frame`, BEFORE the redraw gate,
so the durable autosave-commit lands in a typing GAP on a frame the console was
going to skip anyway. It is one early-out on the common no-pending-edit path,
and `frame()` calls it directly on this object (doc 3b: the frame loop never
goes through a forward).

`bar_undo_bits()` runs once per bar-strip cache key, i.e. per painted bar frame.
It reads RAM ONLY, on purpose -- see its docstring; keying the strip cache on
the journal would put an SD read in the paint path. It allocates nothing
either: an int of two bits, and an open burst compared by its lines.

## Reading late-injected things through `ws`, per call

Same rule as the other five collaborators (doc 3c). This object is built in
`Workstation.__init__`, before the store is wired and before there is a project,
an editor or a layer stack -- so `project`, `editor`, `menu_view`, `cart`,
`bar_layer` and the store 4-tuple (through the shared `StoreHandle`) are all
reached through `ws` at the moment of use and never captured here.
"""

import json

from op_history import History, TextEditCodec, UNDO_BYTES
import moy_catalogue
import moy_carts
from chrome import _err_text
from ticks import _ticks_ms, _ticks_diff

# The Editor tabs a kid DRAWS on rather than types on: they take the long quiet
# window in `idle_tick`. Code/blocks/config are typed or tapped a field at a time,
# so a short gap there really is the end of an edit.
DRAW_TABS = ("paint", "map", "scene", "music")
# The open cart's assets a lean load leaves in the folder (moy_carts.load), each
# with the journal's file of it.
_ART = {"sprites": "sprites.moygfx", "flags": "flags.moyflags", "map": "map.moymap",
        "scenes": "scenes", "sounds": "sounds.json"}


def _tree(text):
    """The mapping the file's `text` is, None where it is none: as `moy_carts.load`
    reads an empty or broken file."""
    try:
        tree = json.loads(text or "")
    except ValueError:
        return None
    return tree if isinstance(tree, dict) else None


def _art_of(files, main):
    """What the journal's `files` are of the cart: `_ART`'s keys, and "text" for
    the rest, which the cart's load reads. All of it for None."""
    out = {"text"} if files is None else set()
    if files is None:
        out.update(_ART)
    for f in files or ():
        for k, name in _ART.items():
            if f == name or k == "scenes" and f.startswith("scenes/") \
                    or k == "sounds" and f.endswith(".pcm"):
                out.add(k)
                break
        else:
            out.add("text")
        if f == "scenes":
            out.add("text")             # the manifest's list, the load's scene_names
    return out


CODE_UNDO_MAX = 64              # the code tab's undo steps in RAM
CODE_REST_MS = 700              # no edit for this long: the blocks' main.py is made...
CODE_FRAME_MS = 12              # ...this much of it a frame (ProjectStore.make_code)
CODE_LATE_MS = 20               # ...and none in one whose input took this long
HEAP_CODE = 96 * 1024           # ...on a heap that gave out no more than this: a full one has some 110 KB after a collection
HEAP_LAST = 32 * 1024           # ...and one that gave out this is collected before a step that asks (blocks.FRESH)
RETRY_MAX_MS = 60000                # the longest wait between two tries of a refused commit


class HistoryRouter:
    """The kid-facing UNDO/REDO verbs, the code tab's typing burst, and the
    journal walk they fall through to.

    UI TRIGGER, resolved by owner decision (#88, 2026-07-18): shared UNDO/REDO
    icons in the Editor's lent top-bar zone (`EditorApp.bar_zone`), reachable
    from every tab, on top of the code editor's Ctrl+Z / Ctrl+Y host shortcut
    (`code_layer`). Both drive the SAME `undo()`/`redo()` below, so neither
    affordance can drift from the other."""

    def __init__(self, ws, handle):
        self.ws = ws
        self.store = handle
        # #111 phase 4: the code editor's in-RAM op-history (a typing-burst
        # codec over the live CodeEditor). Created/rebound lazily by
        # code_op_history() over whatever editor is live, so a rebuilt editor
        # (fresh cart / reopen) starts a fresh, empty History.
        self._code_hist = None
        self._burst_ed = None               # the editor the open code burst began on
        self._new = None                    # the newest step, till another (`stepped`)
        self._going = False                 # ...is on its way to its files
        self._stand = None                  # (cart, its files, the step they stand at, those it changed) not written
        self._why = 0                       # ...the errno the store refused it with, if it did
        self._jb = [None, None, -1, None, None, None]   # _journal_both's: cart, files, journal_gen,
                                                        # step, answer, the files refused
        # The idle-typing debounce (Stage 7 of
        # docs/history/shell_ux_technical_plan_v1.md). `edit_ms` is the ticks of
        # the last keystroke in the code editor (None = no pending edit) and is
        # a PLAIN PUBLIC ATTRIBUTE because `InputRouter.handle_input` stores to
        # it on every keypress that reaches the code tab -- one attribute store,
        # never a call, never a forward (doc 3e). `idle_tick()` below fires a
        # durable, INVISIBLE autosave-commit once the tab's quiet window of no
        # keystroke elapses, so the SD write lands in a typing GAP (never
        # mid-burst, where it would stall the keystroke echo) -- the soft
        # trigger alongside the hard SAVE/PLAY/tab-leave commits.
        self.edit_ms = None
        # The two quiet windows, and why they differ (owner, T-Deck 2026-09-06).
        # CODE is a TYPING gap. v1.1 pinned 1.5s, which fires mid-sentence on a
        # slow typist -- and a code commit is two SD sessions (#154), so the gap
        # has to outlast the pause inside a thought, not just between words.
        self.edit_debounce_ms = 3000
        # The DRAWING tabs wait far longer. A kid paints in strokes and pauses
        # between them constantly, and a sprite commit is a whole-sheet to_hex
        # plus an SD write -- on the typing window that is a freeze at every
        # pause, which is what made the paint tab feel slower than the commit-on-
        # leave it replaced. Five seconds is a pause that means "done", not
        # "thinking"; every hard exit path still commits immediately.
        self.draw_debounce_ms = 5000
        # A commit the store refused is tried again after the window, twice as
        # long each time (`_window`): what it is asked for, how often it failed
        # and the error it left up.
        self._again_ms = None
        self._fails = 0
        self._said = None
        # True while a finger is on the glass -- stored by Workstation.
        # handle_pointer every pointer frame (one attribute store, doc 3e, the
        # same contract as `edit_ms`). A commit under a held finger is a freeze
        # in the middle of a stroke, so `idle_tick` stays armed instead.
        self.pointer_down = False

    # -- which History is in front of the kid --------------------------------

    def _theme(self):
        """The theme open in the Editor's theme mode (runtime/editors/theme_editor.py),
        or None: its typing keeps its own undo, and no journal."""
        app = self.ws.built("editor_app")
        return getattr(app, "theme", None) if app is not None else None

    def drop_code_history(self):
        """The code buffer was read afresh: its History starts empty."""
        self._code_hist = None
        self._burst_ed = None

    def active_history(self):
        """The FINE-GRAINED op-history (#111) of the active Editor tab --
        paint/map (phase 2) + code/blocks/scene/music/config (phase 4): every tab
        keeps an in-RAM op stack now, or None with no live editor. Resolved
        through the project's per-tab registry keyed on `menu_view`
        (`Project.history_for`), so a stale editor from an earlier tab is never
        consulted; the caller (the bar UNDO/REDO icons, only reachable inside the
        Editor) guarantees the Editor is the focused surface, so no back-stack
        check is needed."""
        ws = self.ws
        doc = self._theme()
        if doc is not None:
            return self.code_op_history()
        return ws.run.project.history_for(ws.menu_view)

    # -- code editor op-history + typing burst (#111 phase 4) ----------------

    def code_op_history(self):
        """The code editor's History, created lazily over the live CodeEditor and
        rebound when a fresh editor is built (a new cart / reopen). None with no
        editor open."""
        ed = self.ws.editor
        if ed is None:
            return None
        h = self._code_hist
        if h is None or h.doc is not ed:
            self._code_hist = History(ed, TextEditCodec(), max_undo=CODE_UNDO_MAX,
                                      max_cost=UNDO_BYTES, persisted=False)
        return self._code_hist

    def code_burst_open(self):
        """Mark a code typing/delete burst's start: the document keeps the text
        as it stands (idempotent while a burst is open), so the net change since
        it began becomes one undo op when it closes. No-op with no code editor."""
        ed = self.ws.editor
        if ed is not None:
            self.code_op_history()      # ensure the History is bound to this editor
            ed.burst_open()
            self._burst_ed = ed

    def record_code_op(self, op):
        """A burst the document closed, its op (the document's journal)."""
        hist = self.code_op_history()
        if hist is not None:
            hist.record(op)

    def close_code_burst(self):
        """Close the live code burst into ONE op = the net text diff since it
        began. A no-op when nothing is pending or the burst net-cancelled back to
        its start (typed then fully backspaced). Called on the burst edges: the
        autosave debounce (commit_code) and an undo press (below)."""
        ed = self.ws.editor
        hist = self.code_op_history()
        if ed is None or hist is None:
            return
        b = self._burst()
        self._burst_ed = None
        op = b.take_burst() if b is not None else None
        if op is not None:
            hist.record(op)

    def _burst(self):
        """The document whose open burst is the Code tab's: the editor's own,
        or the one it began on where the editor was rebuilt over the same
        text since (a crash's way back to the Code tab reads the saved file
        again); a rebuild over another text lets the burst die."""
        ed = self.ws.editor
        old = self._burst_ed
        if old is None or old is ed or ed is None:
            return ed
        if old.pending() and old.text() == ed.text():
            return old
        self._burst_ed = None
        return ed

    def _code_burst_pending(self):
        """True iff a live code burst holds an un-recorded net change -- so
        can_undo() reports it WITHOUT the side effect of closing the burst (the
        dim-state read). The bar asks on every painted frame: the document
        compares in place, nothing joined."""
        b = self._burst()
        return b is not None and b.pending()

    def _seal_active_local(self):
        """Close any in-progress edit on the active tab BEFORE an undo/redo, so a
        just-made, not-yet-recorded edit is undo's first target: a live code
        typing burst, an un-sealed block edit, the stroke, tile or actor a
        finger still holds as a key asks for the undo."""
        v = self.ws.menu_view
        if v == "code" or v == "theme_config":
            self.close_code_burst()
            return
        hist = self.active_history()
        seal = getattr(hist.doc, "_hist_before", None) if hist is not None else None
        if seal is not None:
            seal()

    def _active_local_pending(self):
        """True iff the active tab has an in-progress edit not yet on its History
        (a live code burst / an un-sealed block edit), so can_undo() dims
        correctly without sealing it."""
        ws = self.ws
        v = ws.menu_view
        if v == "code" or v == "theme_config":
            return self._code_burst_pending()
        if v == "blocks":
            be = getattr(ws.block_ui, "blocks_ed", None)
            return be is not None and be._pending_changed()
        return False

    def bar_undo_bits(self):
        """RAM-only dim-state bits for the bar cache key: the active tab's local
        op-history depth + its live-burst/edit flag, so a stroke/typing burst
        un-dims the bar UNDO icon on the very next frame (a stroke records into a
        History without any journal commit, and the strip cache otherwise only
        rebuilds on a clock tick or zone change). Deliberately EXCLUDES the
        SD-backed journal check (`_journal_both` reads the journal log -- keying
        the per-frame cache on it would cost a disk read per frame); journal-level
        dim flips already invalidate the bar explicitly (`Project._journal`,
        `_journal_walk`). 1 is undo, 2 is redo."""
        hist = self.active_history()
        bits = 0
        if (hist is not None and hist.can_undo()) or self._active_local_pending():
            bits = 1
        if hist is not None and hist.can_redo():
            bits |= 2
        return bits

    def _after_local_history(self):
        """After a fine-grained (paint/map/code/blocks) undo/redo: the editor
        mutated its LIVE doc in place (sheet/tilemap gen bumped for a running
        preview; the code buffer rewritten), so there's no cart reload -- just
        repaint and re-check the bar's dimmed state (#111). The one exception is
        SCENE: its rows are a separate in-editor list that only reaches the
        running cart's `scene()` via an explicit sync (the same one every
        committed gesture calls, `scene_editor_ui._sync_live`), so a bar-driven
        undo/redo must call it too."""
        ws = self.ws
        ws.mark_dirty()
        ws.bar_layer.invalidate()
        if ws.menu_view == "code" and ws.editor is not None:
            # An undo/redo rewrote the buffer: RE-CHECK the marked error (owner
            # 2026-07-23) -- it retires only if the restored code actually
            # parses again; a still-broken restore keeps a live marker.
            ws.code_layer._recheck_err()
        elif ws.menu_view == "scene":
            ws.scene_ui._sync_live()

    # -- the bar pair --------------------------------------------------------

    def undo(self):
        """`_undo` on the cart the Editor has open, where it has the keys."""
        app = self.ws.built("editor_app")
        if app is None or self.ws.wm.input_kind() != "menu":
            return self._undo()
        return app.served(self._undo)

    def _undo(self):
        """Undo one step for the active Editor tab (#111). A tab with an in-RAM
        op-history (paint/map strokes, code typing bursts, block edits) UNWINDS it
        FIRST (one stroke/gesture/burst/edit/field tweak), and only once that's
        exhausted falls through to the durable journal walk (one whole commit) --
        so the SAME bar icon crosses the local->commit boundary; every Editor tab
        keeps an in-RAM op stack now (#111 phase 4). Returns True iff a step was
        taken."""
        doc = self._theme()
        if doc is not None:
            return doc.step(self, False)
        self._seal_active_local()         # a live burst/edit is undo's first target
        hist = self.active_history()
        if hist is not None and hist.can_undo() and hist.undo() is not None:
            self._after_local_history()
            return True
        return self._journal_walk(False)

    def redo(self):
        """`_redo` on the cart the Editor has open, where it has the keys."""
        app = self.ws.built("editor_app")
        if app is None or self.ws.wm.input_kind() != "menu":
            return self._redo()
        return app.served(self._redo)

    def _redo(self):
        """Re-apply one step (the inverse of undo): local op-history redo first,
        then the durable journal redo. Returns True iff a step was taken."""
        doc = self._theme()
        if doc is not None:
            return doc.step(self, True)
        self._seal_active_local()         # close a stray open edit before walking redo
        hist = self.active_history()
        if hist is not None and hist.can_redo() and hist.redo() is not None:
            self._after_local_history()
            return True
        return self._journal_walk(True)

    def can_undo(self):
        """Read-only: True iff undo() would restore something (#88/#111, the bar
        icon's dimmed state). Consults the active tab's op-history FIRST (a cheap
        in-RAM check, no I/O) -- including a live-but-unrecorded code burst / block
        edit -- then the journal (a journal.jsonl parse -- an SD read, so only ask
        when about to REPAINT, never on a per-frame hot path)."""
        doc = self._theme()
        if doc is not None:
            return doc.can(self, False)
        return self.can_both()[0]

    def can_redo(self):
        """Read-only counterpart to can_undo() for redo()."""
        doc = self._theme()
        if doc is not None:
            return doc.can(self, True)
        return self.can_both()[1]

    def can_both(self):
        """(can_undo(), can_redo()) with the journal read once at most: what
        a repaint of the bar's two icons asks."""
        doc = self._theme()
        if doc is not None:
            return (doc.can(self, False), doc.can(self, True))
        hist = self.active_history()
        u = hist is not None and (hist.can_undo() or self._active_local_pending())
        r = hist is not None and hist.can_redo()
        if u and r:
            return (True, True)
        ju, jr = self._journal_both(hist)
        return (u or ju, r or jr)

    # -- the durable journal walk --------------------------------------------

    def active_tab_files(self):
        """The journal file set the bar UNDO/REDO should walk for the ACTIVE
        Editor tab (#111 owner decision): the fallback journal walk is scoped to
        the tab's own file(s), so an undo on one tab never reverts another's
        newest commit and REDO only lights on the tab that has something ahead. A
        tuple of journal file names, or None (the legacy whole-project walk) for a
        tab with no defined set / outside the Editor. `main` is the cart's actual
        main file (#67: main.lua for a lua cart), matching how commits name it
        (`_journal_code`)."""
        return self.tab_files(self.ws.menu_view)

    def tab_files(self, v):
        """`active_tab_files`, of tab `v`."""
        ws = self.ws
        cart = ws.cart or {}
        mainf = cart.get("main", "main.py")
        if v == "code":
            # The tab's own FILE, which is main on every cart that has one
            # (SPEC.md 4, #89). Scoping to the OPEN file is the same rule the
            # rest of this table follows -- an undo on p8.lua must not revert
            # the newest commit to main.lua any more than the Map tab's should.
            return ws.run.project.code_walk(ws.text.code_file_name())
        if v == "blocks":
            # The program and the code it makes go together, so they can't
            # differ, and a GRADUATED cart's read-only Blocks tab reaches the
            # main.py graduating commit (its grad rider un-graduates on the
            # same press).
            return ("blocks.json", mainf)
        if v == "cards":
            return ws.run.project.CARDS_FILES
        if v == "paint":
            return ws.run.project.PAINT_FILES
        if v == "map":
            return ("map.moymap",)
        if v == "music":
            return ("sounds.json",)
        if v == "scene":
            name = getattr(ws.scene_ui, "scene_name", None)
            store = ws.carts_store
            if name and store is not None:
                sd = getattr(store, "SCENES_DIR", "scenes")
                ext = getattr(store, "SCENE_EXT", ".moyscene")
                return (sd + "/" + name + ext,)
            return None
        return None

    def _journal_both(self, hist=None):
        return self.journal_both(self.active_tab_files(), hist)

    def journal_both(self, files, hist=None):
        """Is there a step behind (or ahead of) where `files` stand,
        (undo, redo) of one read, kept while the cart, its files, the step and
        the journals hold. A document undone in RAM and not saved yet stands
        at the step of its History's place (`History.undone`), or past it with
        that step behind it; one with edits not saved has nothing ahead, and
        one the store refused neither (`ProjectStore.waits`). The
        shared `StoreHandle` is the guard: no store, no root or no writes means
        there is no journal to walk, and a read-only project
        (`ProjectStore.read_only`) walks none."""
        ws = self.ws
        if not self.store.writable() or not ws.cart or ws.run.project.read_only:
            return (False, False)
        h = ws.cart.get("h")
        if not h:
            return (False, False)
        p = ws.run.project
        if p.waits(files) or self._why and self._stand is not None and hist is not None and (
                hist.edited() or hist.walked):
            return (False, False)
        if p.saver_busy():
            return (True, False)        # a step on its way: the last one
        p.journal_follow(h)
        at = hist.undone() if hist is not None else None
        if at is None:
            at = self.stands(h, files)
        # the answer while the cart, its files and the journals hold: the bar
        # asks it at every pass of its row, and each read parses the journal
        jb = self._jb
        g = moy_catalogue.journal_gen()
        new = self._new
        if at is None and new is not None and new[0] == h and new[1] == g:
            for f in new[2]:            # one of them has the step: which, only the journal says
                if files is not None and f not in files:
                    break
            else:
                return (True, False)
        held = tuple(p.unsaved)
        if not (jb[0] == h and jb[1] == files and jb[2] == g and jb[3] == at and jb[5] == held):
            try:
                got = self.store.call(lambda: moy_catalogue.journal_can_both(h, files, at))
                if held:
                    got = tuple([can and not self._held_back(files, self.store.call(
                        lambda redo=redo: moy_catalogue.journal_look(h, redo, files, at)))
                        for redo, can in enumerate(got)])
            except Exception as exc:  # noqa: BLE001 -- a check failure must never crash the shell
                print("Moybyte journal check failed:", _err_text(exc))
                return (False, False)
            jb[0], jb[1], jb[2], jb[3], jb[4], jb[5] = h, files, g, at, got, held
        u, r = jb[4]
        if hist is not None and hist.undone() is not None and hist.between():
            u = not self._held_back(files, go=True)
        if hist is not None and hist.edited():
            r = False
        return (u, r)

    def _held_back(self, files, moved=None, go=False):
        """Whether a step of `files` has to wait for what the store refused,
        which is in RAM alone (`ProjectStore.waits`): it moves one of those
        files, or is read from the card and not from `moved`, what
        `journal_look` said of it. `go`: it is the one saved behind their
        document's place, which is always read (`journal_go`)."""
        p = self.ws.run.project
        if not p.unsaved or p.waits(files):
            return bool(p.unsaved)
        if go:
            return self.readable(set(files), p.unsaved) != set(files)
        return moved is None or p.waits(moved["files"]) or not self._in_ram(moved["texts"])

    def stepped(self, h, files):
        """A save put a new step of `files` in the cart `h`'s journal: what
        `journal_both` answers with no read till the journal moves again."""
        self._new = (h, moy_catalogue.journal_gen(), files)

    def _journal_walk(self, redo):
        ws = self.ws
        if not self.store.writable() or not ws.cart or ws.run.project.read_only:
            return False
        h = ws.cart.get("h")
        if not h:
            return False
        files = self.active_tab_files()
        hist = self.active_history()
        app = ws.built("editor_app")
        if app is None or app.project is not ws.run.project:
            app = None
        if redo and hist is not None and hist.branched():
            return False
        n = hist.owed() if hist is not None and app is not None else 0
        if n:                       # the newest edits, undone, are Redo's from here on
            for _ in range(n):
                hist.redo()
            app.save_current(finish=False)
            for _ in range(n):
                hist.undo()
        at = None
        if hist is not None and hist.back():
            at = hist.at()
        elif app is not None:       # edits of its own: the walk goes from their save
            if self.stands(h, files) is None or not app._tab_is_clean(app.tab):
                app.save_current(finish=False)
                ws.run.project.saver_wait()
                if not app._tab_is_clean(app.tab):
                    return False        # not taken, as over an undone step that has no room
        go = at is not None and not redo and hist.between()  # the state saved behind its place
        moved = self.take_step(files, redo, at, go)
        if moved is None:
            return False           # at a floor/ceiling -- nothing to restore
        self._rerun()
        if moved["gone"]:
            ws.notices.notice("The recording is gone",
                              "Newer ones took its room.", "warn")
        ws.mark_dirty()
        # The walk just moved the journal cursor, flipping can_undo()/can_redo() --
        # invalidate so the bar's UNDO/REDO icons re-check + repaint their dimmed
        # state on the NEXT frame (#88) instead of showing a stale enabled/disabled
        # look until some unrelated zone_gen bump happens to force a re-render.
        ws.bar_layer.invalidate()
        return True

    def take_step(self, files, redo, at=None, go=False):
        """The step behind (`redo`: ahead of) where `files` stand in the open
        cart, taken in RAM and on the screen: what `moy_catalogue.journal_undo`
        answers, or None, as where it has to wait for a refused change
        (`_held_back`). `at` and `go` as `journal_undo` and `journal_go` take
        them. A step its files' texts tell whole is written by `settle`, the
        files standing at it till then (`stands`); any other is written now."""
        h = self.ws.cart["h"]
        p = self.ws.run.project
        p.saver_wait()
        p.journal_follow(h)
        if at is None:
            at = self.stands(h, files)
        try:
            moved = None if go else self.store.call(
                lambda: moy_catalogue.journal_look(h, redo, files, at))
            if self._held_back(files, moved, go):
                return None
            if moved is not None and self._in_ram(moved["texts"]):
                self.reload_files(moved["files"], moved["texts"])
                was = self._stand
                if was is not None and was[1] != files:
                    self.keep_step(p)   # another tab's, which the store refused
                    was = None
                self._stand = (h, files, moved["at"], set(moved["files"]).union(was[3] if was else ()))
                self._why = 0
                self.edit_ms = _ticks_ms()
                return moved
            if p.moved():               # by something else: neither written over nor walked from
                self.ws.editor_app.files_moved()
                return None
            self.settle()
            fn = moy_catalogue.journal_go if go else (
                moy_catalogue.journal_redo if redo else moy_catalogue.journal_undo)
            moved = self.store.call(lambda: fn(h, files, at))
            if moved is not None and moved["marked"]:
                self.store.call(lambda: moy_catalogue.journal_done(h))
        except Exception as exc:  # noqa: BLE001 -- a walk failure must never crash the shell
            print("Moybyte journal walk failed:", _err_text(exc))
            return None
        if moved is not None:
            self.drop_step(set(files))      # one the store refused lies behind what it wrote now
            self.ws.run.project.look(moved["files"])
            self.reload_files(moved["files"])
        return moved

    def stands(self, h, files):
        """The step `files` of the cart `h` stand at in RAM, its files not
        written yet, or None: the files say. Other files than the last
        step's have it written first."""
        s = self._stand
        if s is not None and (s[0] != h or s[1] != files):
            self.settle()
            s = self._stand
        return None if s is None or s[0] != h or s[1] != files else s[2]

    def owed_files(self):
        """The files of a step taken in RAM and not written yet."""
        return self._stand[1] or () if self._stand is not None else ()

    def drop_step(self, files):
        """A step taken in RAM, where it is one of `files`, is not written."""
        if not files.isdisjoint(self.owed_files()):
            self._stand = None

    def rehandled(self, was, h):
        """The open cart's handle `was` is `h` now (`CartManager._settle`): the
        step taken back in RAM is written there."""
        s = self._stand
        if s is not None and s[0] == was:
            self._stand = (h,) + tuple(s[1:])

    def settle(self, wait=True):
        """The files a walk took in RAM (`take_step`) written as it left them:
        before any save, Play or leaving, and at the tab's quiet moment. Without
        `wait` they are the saver's from here on, before every save that
        follows. False when the store refused: they wait on, and no save may
        go before them."""
        p = self.ws.run.project
        p.saver_look()
        s = self._stand
        if (s is not None and not self._going and (p.cart or {}).get("h") == s[0]
                and p.foreign(s[3].union(s[1] or ()))):
            self._stand = None          # never over what something else wrote since:
            for f in s[3]:              # a save as any other, which keeps theirs a step
                p.owe_held(f, 5)
            self.retry()
            s = None
        if s is not None and not self._going:
            def said(rc):
                self._going = False
                if self._stand is not s:
                    return
                if not rc:
                    self._stand = None
                elif (self.ws.cart or {}).get("h") == s[0]:
                    self._why = rc
                    p.refused("Can't write the undone step", rc)
                else:
                    self._stand = None
            self._going = True
            try:
                p.saver_go(s[0], s[1], s[2], said)
            except Exception as exc:  # noqa: BLE001 -- no room for it: the next quiet moment
                print("Moybyte journal walk failed:", _err_text(exc))
                said(getattr(exc, "errno", 0) or 5)
        if wait:
            p.saver_wait()
        return self._stand is None or self._going

    def keep_step(self, p):
        """Before project `p`, or the tab, is left: a step taken in RAM that
        the store refuses waits with the project, as its edits do."""
        if p.cart is not None:
            self.settle()
        s, self._stand = self._stand, None
        if s is not None and not p.read_only and (p.cart or {}).get("h") == s[0]:
            for f in s[3]:
                p.owe_held(f, self._why)

    def _in_ram(self, texts):
        """Whether `reload_files` can take all of `texts`, {file: its text or
        None where it is not there}."""
        mainf = self.ws.cart.get("main", "main.py")
        for f, text in texts.items():
            if text is None and f in ("blocks.json", mainf):
                return False
            if not (f in ("blocks.json", "config.json", "sounds.json", "map.moymap")
                    or f in self.ws.run.project.PAINT_FILES
                    or f == mainf and f.endswith(".py")
                    or f == "scenes" or f.startswith(("scenes/", "images/"))):
                return False
        return True

    def _follow_blocks(self, cart):
        """The files brought back may hold code the blocks made before the event
        world was, or after: the manifest follows it (moy_carts.follow_blocks).
        Code of blocks undone since is made of the ones there are."""
        p = self.ws.run.project
        if (cart.get("blocks") is None or cart.get("graduated")
                or p.read_only or not self.ws.carts.writable(cart)):
            return
        if p.code_strayed(cart):
            cart["blocks"]["owed"] = 1
            return
        try:
            if self.store.call(lambda: moy_carts.follow_blocks(cart)):
                p.look(("manifest.json",))
        except Exception as exc:  # noqa: BLE001 -- the code is back; it says what it lacks as it runs
            print("Moybyte manifest write failed:", _err_text(exc))

    def readable(self, files, unsaved):
        """Those of `files` that can be read again while the store has not
        taken the files `unsaved`, which are in RAM alone: none of them, and no
        text where one is a text, for the cart reads its texts as one."""
        main = self.ws.cart.get("main", "main.py")
        if "text" in _art_of(unsaved, main):
            files = {f for f in files if "text" not in _art_of((f,), main)}
        return files.difference(unsaved)

    def reload_files(self, files=None, texts=None):
        """Re-adopt the open cart's files into the OPEN workspace and rebuild the
        active editor so the kid SEES them: `files`, those a journal step
        rewrote (journal names, `moy_catalogue.journal_undo`), or None for all
        of them, as a read-only project takes an edit back
        (`EditorApp.refuse_edit`). What none of them is stays as it stands in
        RAM, its editor and undo steps with it. `texts`, {file: its text}, is
        what they hold where they are not written yet (`_in_ram`). The run is
        the caller's (`_rerun`)."""
        ws = self.ws
        p = ws.run.project
        h = ws.cart.get("h")
        if not h:
            return
        art = _art_of(files, ws.cart.get("main", "main.py"))
        fresh = ws.cart
        if texts is not None:
            for f, text in texts.items():
                if f == "blocks.json":
                    fresh["blocks"] = prog = _tree(text)
                    if prog is not None:
                        prog["owed"] = 1            # main.py is made of it again
                elif f == "config.json":
                    fresh["cfg"] = self.store.call(
                        lambda text=text: moy_carts.read_config(fresh["path"], text))
                elif f == "sounds.json":
                    fresh["sounds"] = _tree(text)
                elif f == fresh.get("main", "main.py"):
                    fresh["src"] = text
                    fresh["mpy"] = None
                elif f == "scenes":
                    fresh["scene_names"] = json.loads(text)
                elif f.startswith("images/"):
                    name = f[7:f.rindex(".")]
                    if text is None:
                        p.images.pop(name, None)
                    else:
                        p.images[name] = text
            for k in ("sprites", "flags", "map"):
                if k in art:
                    fresh[k] = texts[_ART[k]]
            if "scenes" in art:
                fresh.pop("scenes", None)
            if fresh.get("main", "main.py") in texts and not moy_carts.owed_code(fresh):
                self._follow_blocks(fresh)
        elif files is None or "text" in art:
            was = fresh
            # an asset a lean load leaves out is read from its file by its builder
            fresh = ws.carts.reload(was, files is not None, [k for k in _ART if k not in art], code=False)
            if fresh is None:
                return
            if fresh is not was:        # the shelf was read again under the Editor (`CartManager.one`)
                ws.cart = fresh
                if ws.run.fat_cart is was:
                    ws.run.fat_cart = fresh
            if not moy_carts.owed_code(fresh):
                self._follow_blocks(fresh)
            p.images = fresh.get("images") or {}
        else:
            for k in art:
                fresh.pop(k, None)
        if files is None or "config.json" in files or "manifest.json" in files:
            p.config = dict(fresh.get("cfg", {}))
            if files is None or "config.json" in files:
                p.config_owed = False
            if files is None or "manifest.json" in files:
                p.meta_owed = False
            p.reset_config_history()    # #111 phase 4: fresh baseline post-walk
        if "sprites" in art:
            p.take_sheet(ws.build_sheet())
        if "flags" in art:
            p.flags = ws.build_flags()
            p.flags_dirty = False
        if "map" in art:
            p.tilemap = ws.build_tilemap()
        if "scenes" in art:
            p.scenes = ws.build_scenes()   # a scene undo must reach the live rows (#85)
            for f, text in (texts or {}).items():
                if f.startswith("scenes/"):
                    name = f[7:f.rindex(".")]
                    if text is None:
                        p.scenes.drop(name)     # back to before its first actor
                    else:
                        p.scenes.put(name, text)
            p.scenes.order(ws.cart.get("scene_names") or ())
        if "sounds" in art:
            p.bank_afresh()
            ws.build_audio()
        if texts is not None:           # built from: a lean cart holds them no longer
            for k in ("sprites", "flags", "map"):
                fresh.pop(k, None)
        ws.cart_error = None
        ws.run.player.crash_line = None
        ws.crash_popup = None        # the popup is transient -- any walk ends it
        # Keep the kid's place in the code, the caret and the lines in view:
        # the rebuild below resets the fresh CodeEditor's caret and view to
        # the top, which read as "undo threw me to the start of the file"
        # (owner report 2026-07-23). The view is the old one's, not one
        # scrolled afresh to the caret: the fresh editor's window is the
        # tab's layout, not the desk pane's. goto_row clamps, so a shrunken
        # restore lands on the nearest surviving line.
        caret = None
        if ws.menu_view == "code" and ws.editor is not None:
            ed = ws.editor
            caret = (ed.row, ed.col, ed.top, ed.left)
        # Drop the editor cores of what moved + rebuild the ACTIVE tab's over the
        # fresh data.
        if "text" in art:
            ws.editor = None
        if "sprites" in art or "flags" in art:
            ws.paint = None
        for name, k in (("map_ui", "map"), ("scene_ui", "scenes"), ("music_ui", "sounds"),
                        ("block_ui", "text")):
            ui = ws.built(name) if k in art else None   # one never built is fresh already
            if ui is not None:
                ui.reset()
        app = ws.built("editor_app")
        j = app and app._junior()
        if files is None and j is not None:
            j.let_go()
        view = ws.menu_view
        # the Editor holds the keys (a playtest beside it is the stack's top)
        if ws.wm.input_kind() == "menu" and view in ("code", "paint", "map", "scene",
                                                     "blocks", "music"):
            ws.text.set_menu_view(view)     # rebuild the active editor from fresh data
            if caret is not None and ws.editor is not None:
                ed = ws.editor
                ed.top, ed.left = caret[2], caret[3]
                ed.goto_row(caret[0], caret[1])
            if view == "code":
                # Re-check the restored text (owner 2026-07-23): a marker only
                # retires when the code actually parses again.
                ws.code_layer._recheck_err()

    def _rerun(self):
        """The cart runs what the files hold now: a playtest beside the Editor
        at once, else the next Play from its start."""
        app = self.ws.built("editor_app")
        if app is None or app.playing():
            self.settle()
            self.ws.restart()
        elif "code" not in app.start_owed:
            app.start_owed = app.start_owed + ("code",)

    # -- the idle-typing autosave (Stage 7 soft trigger) ---------------------

    def _autosave_code(self):
        """The idle-debounce autosave-COMMIT (Stage 7): persist + journal the code
        editor's buffer once the kid has stopped typing, WITHOUT the SAVE UI (save
        is invisible, spec Section 7). Only commits what the cart's RUNTIME gate
        passes -- a mid-edit Python syntax error just waits (no nag); a Lua cart
        has no parse gate on either tier, so it commits (#154/#67) rather than
        never committing -- and only a real, writable edit.
        commit_code does the persist + the durable journal append + clears
        editor.dirty."""
        ws = self.ws
        ed = ws.editor
        if ed is None or not ed.dirty and not ws.run.project.unsaved:
            return                       # (a script read again holds what was refused, and no key)
        if (ws.carts_store is None or not ws.cart
                or not ws.cart.get("path") or not ws.can_manage):
            ed.dirty = False              # nothing persistable (embedded/non-SD) -> disarm
            return
        src = ed.text()
        try:
            ok, _msg = ws.carts_store.runtime_compile_check(ws.cart, src)
        except MemoryError:
            ws.run.project.save_failed = True     # the heap's: the next window asks again
            return
        if not ok:
            return                        # don't autosave/journal un-parseable source
        # quiet=True keeps the autosave invisible (spec Section 7): it suppresses
        # the "Code Wizard" achievement toast. A failed store write still
        # surfaces via cart_error, as it must.
        if ws.run.project.commit_code(src, ws.text.code_file_name(), quiet=True):   # persists + journals; clears ed.dirty
            ws.editor_app.code_committed()

    def idle_tick(self, app=None):
        """Fire the idle autosave-commit, of every tab that holds an edit
        (`EditorApp.unsaved`), once the ACTIVE one has sat quiet for its window. Called every frame by `Workstation.frame` BEFORE the
        redraw gate so it runs even while a static editor screen is skipping its
        redraw -- the exact idle moment the between-frames store write should land.
        Cheap: one early-out on the common no-pending-edit path.

        Every tab, not just code (#154). A commit is the dearest thing the Editor
        does, and on the other six tabs it used to fall on a TAB SWITCH or PLAY --
        i.e. inside the interaction, where the kid feels all of it. Riding the
        debounce moves it into the gap the kid already left, and it also lands
        SOONER: a paint edit was durable only once the tab was left.

        The window is the TAB's, not one number: a drawing tab's pause between
        strokes is not the end of the work (see the constants), and a finger still
        on the glass is not a pause at all -- under one the tick stays ARMED, so
        the commit lands after the release instead of inside the stroke. Where
        another window took the keys there is nothing to wait for: what is done
        there may be to this very cart.

        `app` is the Editor where one has been built, handed over and not
        asked for: every frame comes by.

        True where the pass is spent, by a collection or main.py's last piece."""
        ws = self.ws
        p = ws.run.project
        if app is not None and app.asked is not None:
            return                        # whose change stays: no save before the answer
        away = app is not None and app.owes and app.strayed()
        while True:                     # the front cart's, then the Editor's behind it
            p.saver_look()
            if p.code_owed() and not self.pointer_down and not p.saver_busy():
                if not self.rests(p) and not self._full():
                    # collected before a long text is made, and before the last piece starts
                    # the saver's writes
                    if ws.heap_spent(HEAP_LAST if p.fresh_next else HEAP_CODE):
                        return True
                    if p.make_code(CODE_FRAME_MS):
                        return True
            if p.world_owed and not p.saver_busy() and _ticks_diff(_ticks_ms(), p.owed_ms) >= 0:
                p.follow_world()
            if not away:
                break
            if p is app.project:
                return self._save_behind(app)
            p = app.project
        if self.edit_ms is None:
            return
        ro = self.ws.run.project.read_only
        if ro and app is not None and app.project is p and app.unsaved():
            app.refuse_edit()             # a read-only project: the edit taken back
        view = self.ws.menu_view
        quiet = (self.draw_debounce_ms if view in DRAW_TABS
                 else self.edit_debounce_ms)
        if _ticks_diff(_ticks_ms(), self.edit_ms) < self._window(quiet):
            return                        # not idle long enough -- still editing
        if self.pointer_down and not self._away():
            return                        # mid-stroke: stay armed, commit on release
        self.edit_ms = None
        self.settle(wait=False)
        doc = self._theme()
        if ro or doc is None and self.ws.wm.input_kind() != "menu" and (app is None or app.project is not p):
            return                        # nothing to commit, or no Editor open
        out = doc if doc is not None else self.ws.run.project
        out.save_failed = False
        if doc is not None:
            doc.save(soft=True)  # a theme's: the look's gate refuses
        else:
            app = self.ws.built("editor_app")
            if app is not None:
                app.save_current(finish=False, soft=True)
        if out.save_failed:
            if self.edit_ms is None:        # the saver's answer has said so already
                self.retry()
        elif not p.saver_busy():
            self.landed()

    def _save_behind(self, app):
        """Another cart's run is in front of the Editor's: its cart was saved
        as that came, and only what the store refused then is tried again.
        With nothing owed, no frame looks again."""
        p = app.project
        busy = p.saver_busy()
        if not p.unsaved:
            self.edit_ms = None
            app.owes = bool(busy or p.world_owed or p.code_owed())
            return
        if self.edit_ms is None and not busy:
            self.retry()
        if (self.edit_ms is None or self.pointer_down
                or _ticks_diff(_ticks_ms(), self.edit_ms) < self._window(self.edit_debounce_ms)):
            return
        self.edit_ms = None
        p.save_failed = False
        app.save_current(finish=False)
        if p.save_failed:
            if self.edit_ms is None:
                self.retry()
        elif not p.saver_busy():
            self.landed()

    def _full(self):
        """Whether this pass's input took its time already: a press that did much, or met a
        collection."""
        r = self.ws.router
        was, r.began = r.began, 0
        return bool(was) and _ticks_diff(_ticks_ms(), was) > CODE_LATE_MS

    def rests(self, p=None):
        """Whether the making of `p`'s main.py (None: the front run's) waits
        for the edits to rest."""
        p = p or self.ws.run.project
        t = _ticks_ms()
        return (_ticks_diff(t, p.owed_ms) < CODE_REST_MS
                or self.edit_ms is not None and _ticks_diff(t, self.edit_ms) < CODE_REST_MS)

    def landed(self):
        """A save is on the store: the wait and the error of those that were not go."""
        if self._fails:
            self._fails = 0
            if self._said is not None and self.ws.cart_error == self._said:
                self.ws.cart_error = None

    def retry(self):
        """A save failed: the tab's next quiet moment tries it again, each
        time after twice the wait (`_window`)."""
        self._fails += 1
        self._said = self.ws.cart_error
        self.edit_ms = self._again_ms = _ticks_ms()

    def again(self):
        """A game was opened with a change the store refused before: the tab's
        next quiet moment tries it."""
        self._fails = 0
        self.edit_ms = _ticks_ms()

    def _away(self):
        """Another window than the Editor's has the keys."""
        return self.ws.wm.input_kind() not in ("menu", None)

    def _window(self, quiet):
        """The wait before a commit: the tab's own, none where another window
        has the keys, and for one the store refused twice as long for each
        time, a minute at the most. A key after it is a wait of the tab's
        again."""
        if not self._fails or self.edit_ms != self._again_ms:
            return 0 if self._away() else quiet
        return min(quiet << min(self._fails, 5), RETRY_MAX_MS)
