"""The engine's side of a `ui.doc`: today's text machinery under one object.

The buffer, caret, selection, find, completion and Go to are the Code tab's
`CodeEditor` (runtime/editors/editors_code.py); undo is the op journal the
cart editor handle keeps (runtime/editors/op_history.py). An undo step is
what an editor's user expects one to be (`DocBuf._open`): a run of typing
up to a word's end or an Enter, a run of deleting, and each paste, cut, completion,
indent or line verb whole; a caret moved between two edits ends the run,
as do Enter and an undo press. Nothing here is the app's: a handler
reaches it through `uitree.DocView`, a template through `uitree.DOC_FIELDS`,
and the text editor node feeds it typed keys and draws it.

A host that already owns a buffer and an undo journal (the Editor's Code
tab: the console's `CodeEditor` and its per-tab history) hands both in with
`adopt`; the document is then a view over them, and its bursts, undo and
edits go to the host's journal. A cart's editor handle (`open_editor`) is
one: a handler's `s.NAME.adopt(ed)` (`uitree.DocView.adopt`) hands in its
buffer, its journal (`EditorHandle.journal`), its syntax and its wrap.

Lines and columns cross the boundary from 1; `CodeEditor` counts from 0."""
from editors_code import CodeEditor
from op_history import History, TextEditCodec, text_diff_op

_BREAKS = ".,;:"


class Journal:
    """Where an adopted document's bursts, undo and edits go: the host's.
    Every method is the host's to override; this one keeps nothing."""

    def open(self):
        """A burst of typing begins (called again while it is open)."""

    def close(self):
        """The open burst ends: one undo step."""

    def undo(self):
        return False

    def redo(self):
        return False

    def can_undo(self):
        return False

    def can_redo(self):
        return False

    def edited(self):
        """The text changed (the host re-checks what it marks on it)."""


class DocBuf:
    def __init__(self, text, lang):
        self.lang = lang
        self.wrap = False         # the text editor wraps its lines (prose) rather than pans them
        self.ed = CodeEditor(text, 80, 40)
        self.history = History(self.ed, TextEditCodec())
        self.journal = None       # the host's, when adopted
        self._burst = None
        self._run = None          # the open run's kind and where its caret last stood
        self.find_q = ""          # the query the node's find= names, this frame
        self.find_ci = True       # ...matched in either case
        self._ck = None           # the last count and what it was counted for
        self.marks = ()           # (line from 1, kind, words), the node's marks= model
        self.gen = 0              # moves on every change the view draws

    def adopt(self, ed, journal, lang=None, wrap=None):
        """Show and edit the host's buffer `ed` (a CodeEditor), its bursts and
        undo the host's `journal` (a Journal), wrapped where `wrap`. Called
        again when the host's buffer is replaced (another script opened)."""
        if (ed is self.ed and journal is self.journal and (lang is None or lang == self.lang)
                and (wrap is None or wrap == self.wrap)):
            return
        self.ed = ed
        self.journal = journal
        self.history = None
        self._burst = None
        if lang is not None:
            self.lang = lang
        if wrap is not None:
            self.wrap = wrap
        self.gen += 1

    # -- what templates read ------------------------------------------------

    @property
    def line(self):
        return self.ed.row + 1

    @property
    def col(self):
        return self.ed.col + 1

    @property
    def lines(self):
        return len(self.ed.lines)

    @property
    def sel(self):
        return len(self.ed.selected_text()) if self.ed.has_selection() else 0

    @property
    def edits(self):
        return self.ed.edits

    @property
    def can_undo(self):
        if self.journal is not None:
            return self.journal.can_undo()
        return self.history.can_undo() or (self._burst is not None and self._burst != self.ed.text())

    @property
    def can_redo(self):
        if self.journal is not None:
            return self.journal.can_redo()
        return self.history.can_redo()

    @property
    def word(self):
        return self.ed.word_prefix()

    def _count(self):
        e = self.ed
        k = self._ck
        if (k is not None and k[0] is e and k[1] == e.edits and k[2] == self.find_q
                and k[3] == self.find_ci and k[4] == e.row and k[5] == e.col):
            return k[6]                 # nothing moved: the last answer, nothing made
        got = self._counted()
        self._ck = (e, e.edits, self.find_q, self.find_ci, e.row, e.col, got)
        return got

    def _counted(self):
        ci = self.find_ci
        q = self.find_q.lower() if ci else self.find_q
        if not q:
            return 0, 0
        cur = n = 0
        for r, ln in enumerate(self.ed.lines):
            if ci:
                ln = ln.lower()
            at = ln.find(q)
            while at >= 0:
                n += 1
                if (r, at) <= (self.ed.row, self.ed.col):
                    cur = n
                at = ln.find(q, at + 1)
        return (cur or (1 if n else 0)), n

    @property
    def match(self):
        return self._count()[0]

    @property
    def matches(self):
        return self._count()[1]

    def summary(self):
        """A write as the trace shows it: the caret, the selection, the lines."""
        e = self.ed
        return "L%d:%d%s %dl" % (e.row + 1, e.col + 1,
                                 " sel%d" % self.sel if e.has_selection() else "", len(e.lines))

    # -- what a handler reads -----------------------------------------------

    def text(self):
        return self.ed.text()

    def defs(self):
        """(name, line from 1) of each definition."""
        return [(n, r + 1) for n, r in self.ed.def_symbols()]

    def completions(self, names):
        return self.ed.completions(names)

    def count(self):
        return self._count()

    # -- the verbs (a handler's, through DocView; the node's keys) ----------

    def _open(self, kind=None):
        """An edit of `kind` begins ("type", "del"; None a verb that is a
        step of its own, closed by its caller): a run of another kind, or
        one whose caret moved since its last edit, is closed first."""
        e = self.ed
        r = self._run
        if r is not None and (kind is None or r[0] != kind or r[1] != e.row or r[2] != e.col):
            self.close_burst()
        if self.journal is not None:
            self.journal.open()
        elif self._burst is None:
            self._burst = self.ed.text()

    def _changed(self, got=True):
        if got and self.journal is not None:
            self.journal.edited()
        self.gen += 1
        return got

    def _ran(self, kind):
        """The run of `kind` goes on from the caret as it stands."""
        e = self.ed
        self._run = (kind, e.row, e.col)

    def _verb(self):
        """A verb that is an undo step of its own begins: the open run is
        closed before it (its caller closes it after)."""
        self.close_burst()
        self._open()

    def close_burst(self):
        self._run = None
        if self.journal is not None:
            self.journal.close()
            return
        before, self._burst = self._burst, None
        if before is not None and before != self.ed.text():
            op = text_diff_op(before, self.ed.text())
            if op is not None:
                self.history.record(op)

    def key(self, code):
        """One typed byte from the node: True where the text changed. A
        run of typing ends at a word's end (a space or a break after a
        word), and at an Enter or a Tab, which end the run they close."""
        kind = "del" if code in (0x08, 0x7F) else "type"
        e = self.ed
        self._open(None if e.has_selection() else kind)
        got = self.ed.key(code)
        self._changed(got)
        if code in (0x09, 0x0D, 0x0A) or not got:
            self.close_burst()
        elif kind == "type" and (code == 0x20 or chr(code) in _BREAKS):
            ln = e.lines[e.row]
            c = e.col - 2
            if c >= 0 and ln[c] not in " " + _BREAKS:
                self.close_burst()      # the word and the space after it: one step
            else:
                self._ran(kind)
        else:
            self._ran(kind)
        return got

    def move(self, dy, dx, select=None):
        self.ed.move(dy, dx, select)
        self.gen += 1

    def move_word(self, dc, select=None):
        """Ctrl+Left (`dc` < 0) or Ctrl+Right (`TextEditor.move_word`)."""
        self.ed.move_word(dc, select)
        self.gen += 1

    def delete_word(self, dc):
        """Ctrl+Backspace (`dc` < 0) or Ctrl+Delete (`TextEditor.delete_word`),
        one run with the deletes around it, as Backspace's: True where the
        text changed."""
        self._open(None if self.ed.has_selection() else "del")
        got = self.ed.delete_word(dc)
        self._changed(got)
        if got:
            self._ran("del")
        else:
            self.close_burst()
        return got

    def jump(self, code, whole=False, select=None):
        """Home, End, PgUp or PgDn (`TextEditor.jump`): True where it moved."""
        took = self.ed.jump(code, whole, select)
        if took:
            self.gen += 1
        return took

    def place(self, line, col, select=False):
        e = self.ed
        e.row = max(0, min(len(e.lines) - 1, line - 1))
        e.col = max(0, min(len(e.lines[e.row]), col - 1))
        if not select:
            e.sel = None
        e._scroll()
        self.gen += 1

    def take_word(self, line, col):
        """What a long press or a right click on the text takes: the word at
        (line, col) selected (an identifier's run, else the one character
        there), or the selection where (line, col) is inside it, which
        stays."""
        e = self.ed
        b = e.selection_bounds()
        r, c = line - 1, col - 1
        if b is not None and (b[0], b[1]) <= (r, c) < (b[2], b[3]):
            return
        e.select_word(r, c)
        e._scroll()
        self.gen += 1

    def set_text(self, text):
        self.close_burst()
        self.ed.set_text(text)
        if self.history is not None:
            self.history.clear()
        self._changed()

    def insert(self, text):
        self._verb()
        self.ed.insert_text(text)
        self._changed()
        self.close_burst()

    def go(self, line, col=1):
        self.ed.goto_row(line - 1, col - 1)
        self.gen += 1

    def select(self, line, col, line2, col2):
        self.ed.goto_row(line2 - 1, col2 - 1)
        self.ed.sel = (line - 1, col - 1)
        self.gen += 1

    def find(self, query, forward=True, here=False, case=None):
        """The next match of `query` from the caret (`here`: one starting at
        it taken); `case` True matches case, False ignores it, None keeps
        the last find's."""
        if case is not None:
            self.find_ci = not case
        if self.journal is None:
            self.close_burst()
        self.find_q = query
        got = self.ed.find(query, forward, self.find_ci, include_current=here)
        self.gen += 1
        return got

    def undo(self):
        self._run = None
        if self.journal is not None:
            got = self.journal.undo()
        else:
            self.close_burst()
            got = self.history.undo() is not None
        self.gen += 1
        return got

    def redo(self):
        self._run = None
        if self.journal is not None:
            got = self.journal.redo()
        else:
            got = self.history.redo() is not None
        self.gen += 1
        return got

    def complete(self, word):
        self._verb()
        self.ed.complete(word)
        self._changed()
        self.close_burst()

    def indent(self):
        self._verb()
        self.ed.indent_selection()
        self._changed()
        self.close_burst()

    def outdent(self):
        self._verb()
        got = self.ed.outdent_selection()
        self._changed(got)
        self.close_burst()
        return got

    def copy(self):
        return self.ed.copy()

    def cut(self):
        """The selection cut, or with none the caret's line whole."""
        self._verb()
        got = self.ed.cut() if self.ed.has_selection() else self.ed.cut_line()
        self._changed(got)
        self.close_burst()
        return got

    def paste(self):
        self._verb()
        got = self.ed.paste()
        self._changed(got)
        self.close_burst()
        return got

    def duplicate(self):
        """The caret's line, or the selection's lines, again below."""
        self._verb()
        got = self.ed.duplicate_lines()
        self._changed(got)
        self.close_burst()
        return got

    def select_all(self):
        self.ed.select_all()
        self.gen += 1
